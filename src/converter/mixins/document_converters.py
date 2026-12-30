"""Document converters: txt, rtf, csv, json, xlsx, pptx, odt, ods, odp."""

from __future__ import annotations

import csv
import functools
import io
import json
import os
import re
import subprocess
import zipfile
from html import escape
from pathlib import Path

from external_binaries import resolve_binary

_NO_WINDOW = subprocess.CREATE_NO_WINDOW if hasattr(subprocess, "CREATE_NO_WINDOW") else 0


def _read_text_file(path: str) -> str:
    """Read text written by Windows editors: UTF-8 (with BOM) or the ANSI code page."""
    raw = Path(path).read_bytes()
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            pass
    return raw.decode("latin-1")


# TrueType fonts that cover Latin, Greek and Cyrillic. reportlab's built-in
# Helvetica only has Latin-1, so anything else prints as black boxes.
_UNICODE_FONT_CANDIDATES = (
    Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts" / "arial.ttf",
    Path("/System/Library/Fonts/Supplemental/Arial.ttf"),
    Path("/Library/Fonts/Arial.ttf"),
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
    Path("/usr/share/fonts/TTF/DejaVuSans.ttf"),
    Path("/usr/share/fonts/dejavu/DejaVuSans.ttf"),
)


@functools.cache
def _pdf_text_font() -> str:
    """Register a system TrueType font with reportlab once; fall back to Helvetica."""
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    for path in _UNICODE_FONT_CANDIDATES:
        if path.is_file():
            try:
                pdfmetrics.registerFont(TTFont("FCPText", str(path)))
                return "FCPText"
            except Exception as e:
                print(f"[pdf font] {path}: {e}")
    return "Helvetica"


_MD_HTML_STYLE = """
  <style>
    :root {
      color-scheme: light;
      --fg: #1c1e21;
      --bg: #ffffff;
      --muted: #6b7280;
      --border: #e5e7eb;
      --code-bg: #f4f5f7;
      --link: #2563eb;
      --accent: #f0f4ff;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      padding: 3rem 1.5rem;
      background: var(--bg);
      color: var(--fg);
      font-family: -apple-system, "Segoe UI", "Inter", "Helvetica Neue",
        Arial, "Noto Sans", sans-serif;
      font-size: 17px;
      line-height: 1.65;
      -webkit-font-smoothing: antialiased;
    }
    .doc {
      max-width: 780px;
      margin: 0 auto;
    }
    h1, h2, h3, h4, h5, h6 {
      font-weight: 650;
      line-height: 1.3;
      margin: 1.8em 0 0.6em;
    }
    h1 { font-size: 2em; border-bottom: 1px solid var(--border); padding-bottom: 0.3em; }
    h2 { font-size: 1.5em; border-bottom: 1px solid var(--border); padding-bottom: 0.25em; }
    h3 { font-size: 1.2em; }
    p { margin: 0.9em 0; }
    a { color: var(--link); text-decoration: none; }
    a:hover { text-decoration: underline; }
    blockquote {
      margin: 1em 0;
      padding: 0.2em 1em;
      border-left: 4px solid var(--link);
      background: var(--accent);
      color: var(--muted);
      border-radius: 0 6px 6px 0;
    }
    code {
      font-family: "SF Mono", "Cascadia Code", Consolas, Menlo, monospace;
      font-size: 0.88em;
      background: var(--code-bg);
      padding: 0.15em 0.4em;
      border-radius: 4px;
    }
    pre {
      background: var(--code-bg);
      padding: 1em 1.2em;
      border-radius: 8px;
      overflow-x: auto;
      border: 1px solid var(--border);
    }
    pre code { background: none; padding: 0; }
    table {
      border-collapse: collapse;
      width: 100%;
      margin: 1.4em 0;
      font-size: 0.95em;
    }
    th, td {
      border: 1px solid var(--border);
      padding: 0.55em 0.9em;
      text-align: left;
    }
    th {
      background: var(--accent);
      font-weight: 600;
    }
    tr:nth-child(even) td { background: color-mix(in srgb, var(--accent) 40%, transparent); }
    ul, ol { padding-left: 1.4em; }
    li { margin: 0.3em 0; }
    hr {
      border: none;
      border-top: 1px solid var(--border);
      margin: 2em 0;
    }
    img { max-width: 100%; border-radius: 6px; }
  </style>"""


class DocumentConverters:
    """Document conversion methods for AdvancedConverterEngine."""

    def _markdown_to_html(self, src: str, dst: str) -> bool:
        """Convert Markdown to a standalone UTF-8 HTML document."""
        try:
            import markdown

            source = _read_text_file(src)
            body = markdown.markdown(source, extensions=["extra", "sane_lists"])
            title = escape(Path(src).stem)
            document = (
                "<!DOCTYPE html>\n"
                "<html>\n"
                "<head>\n"
                '  <meta charset="utf-8">\n'
                '  <meta name="viewport" content="width=device-width, initial-scale=1">\n'
                f"  <title>{title}</title>\n"
                f"{_MD_HTML_STYLE}\n"
                "</head>\n"
                f"<body>\n  <div class=\"doc\">\n{body}\n  </div>\n</body>\n"
                "</html>\n"
            )
            Path(dst).write_text(document, encoding="utf-8")
            return True
        except Exception as e:
            print(f"[markdown->html] {e}")
            return False

    def _html_to_markdown(self, src: str, dst: str) -> bool:
        """Convert an HTML document or fragment to Markdown text."""
        try:
            from converter.html_to_markdown import html_to_markdown

            source = _read_text_file(src)
            Path(dst).write_text(html_to_markdown(source), encoding="utf-8")
            return True
        except Exception as e:
            print(f"[html->markdown] {e}")
            return False

    def _markdown_to_pdf(self, src: str, dst: str) -> bool:
        """Convert Markdown to PDF through the themed HTML-to-PDF pipeline."""
        try:
            import tempfile

            with tempfile.TemporaryDirectory(prefix="~fcp_md_pdf_") as tmp_dir:
                tmp_html = os.path.join(tmp_dir, f"{Path(src).stem}.html")
                if not self._markdown_to_html(src, tmp_html):
                    return False
                html_to_pdf = getattr(self, "_html_to_pdf", None)
                if html_to_pdf is None:
                    from converter.mixins.html_renderers import HtmlRenderers

                    renderer = HtmlRenderers()
                    renderer.allow_local_html_resources = bool(
                        getattr(self, "allow_local_html_resources", False)
                    )
                    html_to_pdf = renderer._html_to_pdf
                result = html_to_pdf(tmp_html, dst)
                if result is False:
                    return False
                return Path(dst).is_file() and Path(dst).stat().st_size > 0
        except Exception as e:
            print(f"[markdown->pdf] {e}")
            return False

    def _markdown_to_docx(self, src: str, dst: str) -> bool:
        """Convert Markdown to a DOCX document."""
        try:
            from converter.markdown_to_docx import markdown_to_docx

            source = _read_text_file(src)
            markdown_to_docx(source, dst)
            return Path(dst).is_file() and Path(dst).stat().st_size > 0
        except Exception as e:
            print(f"[markdown->docx] {e}")
            return False

    def _txt_to_pdf(self, src: str, dst: str) -> bool:
        """Convert plain text to PDF with word wrapping."""
        try:
            from reportlab.lib.pagesizes import A4
            from reportlab.lib.utils import simpleSplit
            from reportlab.pdfgen import canvas as rl_canvas

            c = rl_canvas.Canvas(dst, pagesize=A4)
            width, height = A4
            margin = 40
            y = height - margin
            font = _pdf_text_font()
            c.setFont(font, 11)

            with io.StringIO(_read_text_file(src)) as text_stream:
                for line in text_stream:
                    wrapped = simpleSplit(line.rstrip(), font, 11, width - 2 * margin)
                    for wl in wrapped:
                        if y < margin:
                            c.showPage()
                            c.setFont(font, 11)
                            y = height - margin
                        c.drawString(margin, y, wl)
                        y -= 14
            c.save()
            return True
        except Exception as e:
            print(f"[txt->pdf] {e}")
            return False

    def _rtf_to_pdf(self, src: str, dst: str) -> bool:
        """Convert RTF to PDF via internal parser + reportlab."""
        try:
            raw = _read_text_file(src)
            spans = self._rtf_to_spans(raw)
            return self._rtf_spans_to_pdf(spans, dst)
        except Exception as e:
            print(f"[rtf->pdf] {e}")
            return False

    def _rtf_to_spans(self, raw: str) -> list:
        color_table = self._rtf_parse_colortbl(raw)
        tokens = self._rtf_tokenize(raw)
        return self._rtf_parse_spans(tokens, color_table)

    def _rtf_parse_colortbl(self, raw: str) -> list:
        m = re.search(r"\{\\colortbl;([^}]*)\}", raw, re.DOTALL)
        if not m:
            return []
        colors = []
        for part in m.group(1).split(";"):
            nums = re.findall(r"(\d+)", part)
            if len(nums) >= 3:
                colors.append((int(nums[0]), int(nums[1]), int(nums[2])))
        return colors

    def _rtf_tokenize(self, raw: str) -> list:
        tokens = []
        i = 0
        while i < len(raw):
            if raw[i] == "{":
                tokens.append(("{", ""))
                i += 1
            elif raw[i] == "}":
                tokens.append(("}", ""))
                i += 1
            elif raw[i] == "\\":
                m = re.match(r"\\([a-zA-Z]+)(-?\d+)?\s?", raw[i:])
                if m:
                    tokens.append(("cmd", m.group(1), m.group(2)))
                    i += m.end()
                elif raw[i : i + 2] == "\\'":
                    tokens.append(("char", chr(int(raw[i + 2 : i + 4], 16))))
                    i += 4
                else:
                    tokens.append(("char", raw[i + 1]))
                    i += 2
            elif raw[i] == "\r\n" or raw[i] == "\n":
                tokens.append(("char", "\n"))
                i += 1
            else:
                tokens.append(("char", raw[i]))
                i += 1
        return tokens

    def _rtf_parse_spans(self, tokens: list, color_table: list) -> list:
        class State:
            def __init__(self):
                self.bold = False
                self.italic = False
                self.underline = False
                self.font_size = 11
                self.color = None

            def copy(self):
                s = State()
                s.bold = self.bold
                s.italic = self.italic
                s.underline = self.underline
                s.font_size = self.font_size
                s.color = self.color
                return s

        def _span(text="", par=False, cell_end=False, row_end=False, in_table=False):
            return {
                "text": text,
                "bold": state.bold,
                "italic": state.italic,
                "underline": state.underline,
                "fontsize": state.font_size,
                "size": state.font_size,
                "color": state.color,
                "par": par,
                "cell_end": cell_end,
                "row_end": row_end,
                "in_table": in_table,
            }

        state = State()
        spans = []
        buf = []
        stack = []
        in_table = False

        for tok in tokens:
            if tok[0] == "{":
                stack.append(state)
                state = state.copy()
            elif tok[0] == "}":
                if stack:
                    state = stack.pop()
                if buf:
                    spans.append(_span("".join(buf), in_table=in_table))
                    buf = []
            elif tok[0] == "cmd":
                cmd = tok[1]
                val = tok[2]
                if cmd == "b":
                    state.bold = val != "0" if val else True
                elif cmd == "i":
                    state.italic = val != "0" if val else True
                elif cmd == "ul":
                    state.underline = val != "0" if val else True
                elif cmd == "fs":
                    if val:
                        state.font_size = max(6, int(val) // 2)
                elif cmd == "cf":
                    if val:
                        try:
                            idx = int(val) - 1
                            state.color = color_table[idx] if 0 <= idx < len(color_table) else None
                        except Exception:
                            state.color = None
                elif cmd == "trowd":
                    in_table = True
                elif cmd in ("par", "pard"):
                    if buf:
                        spans.append(_span("".join(buf), par=True, in_table=in_table))
                        buf = []
                    else:
                        spans.append(_span("", par=True, in_table=in_table))
                elif cmd in ("cell", "cellx"):
                    if buf:
                        spans.append(_span("".join(buf), cell_end=True, in_table=in_table))
                        buf = []
                    else:
                        spans.append(_span("", cell_end=True, in_table=in_table))
                elif cmd in ("row", "rowend"):
                    if buf:
                        spans.append(_span("".join(buf), row_end=True, in_table=in_table))
                        buf = []
                    else:
                        spans.append(_span("", row_end=True, in_table=in_table))
                    in_table = False
            elif tok[0] == "char":
                if tok[1] != "\n":
                    buf.append(tok[1])

        if buf:
            spans.append(_span("".join(buf), in_table=in_table))
        return spans

    def _rtf_spans_to_pdf(self, spans: list, dst: str) -> bool:
        try:
            from reportlab.lib.pagesizes import A4
            from reportlab.lib.utils import simpleSplit
            from reportlab.pdfgen import canvas as rl_canvas

            c = rl_canvas.Canvas(dst, pagesize=A4)
            width, height = A4
            margin = 40
            y = height - margin

            for span in spans:
                if span.get("par"):
                    y -= 14
                    continue
                text = span.get("text", "")
                if not text:
                    continue
                size = span.get("size", 11)
                font = (
                    "Helvetica-Bold" if span.get("bold") else "Helvetica-Oblique" if span.get("italic") else "Helvetica"
                )
                try:
                    c.setFont(font, size)
                except Exception:
                    c.setFont("Helvetica", size)
                lines = simpleSplit(text, font, size, width - 2 * margin)
                for line in lines:
                    if y < margin:
                        c.showPage()
                        c.setFont(font, size)
                        y = height - margin
                    c.drawString(margin, y, line)
                    y -= size + 2

            c.save()
            return True
        except Exception as e:
            print(f"[rtf->pdf reportlab] {e}")
            return False

    def _txt_to_docx(self, src: str, dst: str) -> bool:
        try:
            from docx import Document

            doc = Document()
            with io.StringIO(_read_text_file(src)) as text_stream:
                for line in text_stream:
                    doc.add_paragraph(line.rstrip())
            doc.save(dst)
            return True
        except Exception as e:
            print(f"[txt->docx] {e}")
            return False

    def _rtf_to_docx(self, src: str, dst: str) -> bool:
        try:
            from docx import Document

            raw = _read_text_file(src)
            spans = self._rtf_to_spans(raw)
            doc = Document()
            para = doc.add_paragraph()
            for span in spans:
                if span.get("par"):
                    para = doc.add_paragraph()
                    continue
                text = span.get("text", "")
                if not text:
                    continue
                run = para.add_run(text)
                run.bold = span.get("bold", False)
                run.italic = span.get("italic", False)
            doc.save(dst)
            return True
        except Exception as e:
            print(f"[rtf->docx] {e}")
            return False

    def _csv_to_json(self, src: str, dst: str) -> bool:
        try:
            # Excel writes "CSV UTF-8" with a BOM and plain "CSV" in the ANSI code page.
            text = _read_text_file(src)
            # Excel uses ";" in locales where "," is the decimal separator.
            try:
                dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
            except csv.Error:
                dialect = csv.excel
            data = list(csv.DictReader(io.StringIO(text, newline=""), dialect=dialect))
            with open(dst, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            return True
        except Exception as e:
            print(f"[csv->json] {e}")
            return False

    def _json_to_csv(self, src: str, dst: str) -> bool:
        try:
            with open(src, "r", encoding="utf-8-sig") as f:
                data = json.load(f)
            if not isinstance(data, list) or not data:
                return False
            # Records may have different fields; use every key, in first-seen order.
            keys = list(dict.fromkeys(k for row in data for k in row))
            with open(dst, "w", encoding="utf-8", newline="") as f:
                writer = csv.DictWriter(f, fieldnames=keys)
                writer.writeheader()
                writer.writerows(data)
            return True
        except Exception as e:
            print(f"[json->csv] {e}")
            return False

    def _xlsx_to_pdf(self, src: str, dst: str) -> bool:
        try:
            import openpyxl
            from reportlab.lib import colors
            from reportlab.lib.pagesizes import A4, landscape
            from reportlab.lib.styles import ParagraphStyle
            from reportlab.platypus import Paragraph, SimpleDocTemplate, Table, TableStyle

            wb = openpyxl.load_workbook(src, data_only=True)
            doc = SimpleDocTemplate(dst, pagesize=landscape(A4))
            cell_style = ParagraphStyle("cell", fontSize=8, leading=9)
            header_style = ParagraphStyle("header", parent=cell_style, textColor=colors.whitesmoke)
            elements = []
            for sheet_name in wb.sheetnames:
                ws = wb[sheet_name]
                rows = []
                for row in ws.iter_rows(values_only=True):
                    rows.append([str(c) if c is not None else "" for c in row])
                if rows:
                    t = Table(rows)
                    # A sheet wider than the page would be drawn past both edges:
                    # wrap its cells into columns that fit the page instead
                    if t.wrap(doc.width, doc.height)[0] > doc.width:
                        n = max(len(r) for r in rows)
                        t = Table(
                            [
                                [Paragraph(escape(c), header_style if i == 0 else cell_style) for c in r]
                                for i, r in enumerate(rows)
                            ],
                            colWidths=[doc.width / n] * n,
                            repeatRows=1,
                        )
                    t.setStyle(
                        TableStyle(
                            [
                                ("BACKGROUND", (0, 0), (-1, 0), colors.grey),
                                ("TEXTCOLOR", (0, 0), (-1, 0), colors.whitesmoke),
                                ("GRID", (0, 0), (-1, -1), 1, colors.black),
                                ("FONTSIZE", (0, 0), (-1, -1), 8),
                            ]
                        )
                    )
                    elements.append(t)

            if elements:
                doc.build(elements)
            wb.close()
            return True
        except Exception as e:
            print(f"[xlsx->pdf] {e}")
            return False

    def _xlsx_to_json(self, src: str, dst: str) -> bool:
        try:
            import openpyxl

            wb = openpyxl.load_workbook(src, data_only=True)
            result = {}
            for sheet_name in wb.sheetnames:
                ws = wb[sheet_name]
                rows = []
                for row in ws.iter_rows(values_only=True):
                    rows.append([str(c) if c is not None else "" for c in row])
                result[sheet_name] = rows
            wb.close()
            with open(dst, "w", encoding="utf-8") as f:
                json.dump(result, f, ensure_ascii=False, indent=2)
            return True
        except Exception as e:
            print(f"[xlsx->json] {e}")
            return False

    def _xlsx_to_csv(self, src: str, dst: str) -> bool:
        try:
            import openpyxl

            wb = openpyxl.load_workbook(src, data_only=True)
            ws = wb.active
            with open(dst, "w", encoding="utf-8", newline="") as f:
                writer = csv.writer(f)
                for row in ws.iter_rows(values_only=True):
                    writer.writerow([str(c) if c is not None else "" for c in row])
            wb.close()
            return True
        except Exception as e:
            print(f"[xlsx->csv] {e}")
            return False

    def _pptx_to_pdf(self, src: str, dst: str) -> bool:
        try:
            from pptx import Presentation
            from reportlab.lib.pagesizes import A4, landscape
            from reportlab.pdfgen import canvas as rl_canvas

            prs = Presentation(src)
            c = rl_canvas.Canvas(dst, pagesize=landscape(A4))
            width, height = landscape(A4)

            for slide in prs.slides:
                for shape in slide.shapes:
                    if shape.has_text_frame:
                        for para in shape.text_frame.paragraphs:
                            text = para.text.strip()
                            if text:
                                c.setFont("Helvetica", 12)
                                c.drawString(50, height - 100, text[:100])
                c.showPage()
            c.save()
            return True
        except Exception as e:
            print(f"[pptx->pdf] {e}")
            return False

    def _soffice_convert(self, src: str, dst: str, out_format: str) -> bool:
        soffice = resolve_binary("libreoffice")
        if not soffice:
            return False
        try:
            output_dir = str(Path(dst).parent)
            subprocess.run(
                [soffice, "--headless", "--convert-to", out_format, "--outdir", output_dir, src],
                capture_output=True,
                text=True,
                timeout=120,
                creationflags=_NO_WINDOW,
            )
            expected = str(Path(output_dir) / f"{Path(src).stem}.{out_format}")
            if Path(expected).exists():
                if str(Path(expected).resolve()) != str(Path(dst).resolve()):
                    import shutil

                    shutil.move(expected, dst)
                return True
            return False
        except Exception as e:
            print(f"[soffice] {e}")
            return False

    def _odt_to_docx(self, src: str, dst: str) -> bool:
        if self._soffice_convert(src, dst, "docx"):
            return True
        try:
            from docx import Document

            doc = Document()
            with zipfile.ZipFile(src, "r") as zf:
                with zf.open("content.xml") as f:
                    content = f.read().decode("utf-8", errors="replace")
            text = re.sub(r"<[^>]+>", "", content)
            text = re.sub(r"\s+", " ", text).strip()
            for para in text.split("\n"):
                para = para.strip()
                if para:
                    doc.add_paragraph(para)
            doc.save(dst)
            return True
        except Exception as e:
            print(f"[odt->docx] {e}")
            return False

    def _ods_to_xlsx(self, src: str, dst: str) -> bool:
        if self._soffice_convert(src, dst, "xlsx"):
            return True
        try:
            import openpyxl

            wb = openpyxl.Workbook()
            ws = wb.active
            with zipfile.ZipFile(src, "r") as zf:
                with zf.open("content.xml") as f:
                    content = f.read().decode("utf-8", errors="replace")
            rows = re.findall(r"<table:table-row[^>]*>(.*?)</table:table-row>", content, re.DOTALL)
            # An empty cell is a self-closing <table:table-cell/>, and a run of equal
            # cells is one cell with number-columns-repeated: both keep their columns
            cell_re = re.compile(r"<table:table-cell([^>]*?)(?:/>|>(.*?)</table:table-cell>)", re.DOTALL)
            for row in rows:
                values = []
                for attrs, inner in cell_re.findall(row):
                    number = re.search(r'office:value="([^"]+)"', attrs)
                    if number and re.search(r'office:value-type="(?:float|percentage|currency)"', attrs):
                        value = float(number.group(1))
                    else:
                        value = re.sub(r"<[^>]+>", "", inner).strip() or None
                    repeat = re.search(r'table:number-columns-repeated="(\d+)"', attrs)
                    values.extend([value] * (int(repeat.group(1)) if repeat else 1))
                while values and values[-1] is None:
                    values.pop()
                ws.append(values)
            wb.save(dst)
            return True
        except Exception as e:
            print(f"[ods->xlsx] {e}")
            return False

    def _odp_to_pptx(self, src: str, dst: str) -> bool:
        if self._soffice_convert(src, dst, "pptx"):
            return True
        try:
            from pptx import Presentation

            prs = Presentation()
            with zipfile.ZipFile(src, "r") as zf:
                with zf.open("content.xml") as f:
                    content = f.read().decode("utf-8", errors="replace")
            slides = re.findall(r"<draw:page[^>]*>(.*?)</draw:page>", content, re.DOTALL)
            for slide_content in slides:
                slide = prs.slides.add_slide(prs.slide_layouts[1])
                texts = re.findall(r"<text:p[^>]*>(.*?)</text:p>", slide_content, re.DOTALL)
                for i, t in enumerate(texts):
                    clean = re.sub(r"<[^>]+>", "", t).strip()
                    if clean and i < len(slide.placeholders):
                        slide.placeholders[i].text = clean
            prs.save(dst)
            return True
        except Exception as e:
            print(f"[odp->pptx] {e}")
            return False

    def _odt_to_pdf(self, src: str, dst: str) -> bool:
        return self._soffice_convert(src, dst, "pdf")

    def _ods_to_pdf(self, src: str, dst: str) -> bool:
        return self._soffice_convert(src, dst, "pdf")

    def _odp_to_pdf(self, src: str, dst: str) -> bool:
        return self._soffice_convert(src, dst, "pdf")
