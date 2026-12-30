"""Markdown -> DOCX conversion helpers."""

from __future__ import annotations

import re
from pathlib import Path

from docx import Document
from docx.shared import Inches, Pt, RGBColor
from lxml import html as lxml_html

_SKIP_TAGS = {"script", "style", "head", "meta", "link", "noscript", "template"}
_HEADING_TAGS = {"h1": 1, "h2": 2, "h3": 3, "h4": 4, "h5": 5, "h6": 6}
_BLOCK_CONTAINERS = {
    "html",
    "body",
    "div",
    "section",
    "article",
    "main",
    "header",
    "footer",
    "aside",
    "nav",
    "figure",
    "figcaption",
    "form",
    "fieldset",
}


def _tag_name(element) -> str:
    tag = element.tag
    if not isinstance(tag, str):
        return ""
    return tag.rsplit("}", 1)[-1].lower()


def _clean_inline_text(text: str) -> str:
    return re.sub(r"\s+", " ", text or "")


def _append_run(
    paragraph,
    text: str,
    *,
    bold: bool = False,
    italic: bool = False,
    code: bool = False,
    underline: bool = False,
):
    if not text:
        return None
    run = paragraph.add_run(text)
    if bold:
        run.bold = True
    if italic:
        run.italic = True
    if underline:
        run.underline = True
        run.font.color.rgb = RGBColor(0x05, 0x63, 0xC1)
    if code:
        run.font.name = "Consolas"
        run.font.size = Pt(9.5)
    return run


def _add_inline(
    paragraph,
    element,
    *,
    bold: bool = False,
    italic: bool = False,
    code: bool = False,
    underline: bool = False,
    skip: tuple[str, ...] = (),
) -> None:
    if element.text:
        _append_run(
            paragraph,
            _clean_inline_text(element.text),
            bold=bold,
            italic=italic,
            code=code,
            underline=underline,
        )
    for child in element:
        tag = _tag_name(child)
        if tag in _SKIP_TAGS:
            pass
        elif tag in skip:
            pass
        elif tag in ("strong", "b"):
            _add_inline(paragraph, child, bold=True, italic=italic, code=code, underline=underline, skip=skip)
        elif tag in ("em", "i"):
            _add_inline(paragraph, child, bold=bold, italic=True, code=code, underline=underline, skip=skip)
        elif tag in ("u",):
            _add_inline(paragraph, child, bold=bold, italic=italic, code=code, underline=True, skip=skip)
        elif tag == "code":
            _append_run(
                paragraph,
                child.text_content(),
                bold=bold,
                italic=italic,
                code=True,
                underline=underline,
            )
        elif tag == "a":
            _add_inline(paragraph, child, bold=bold, italic=italic, code=code, underline=True, skip=skip)
        elif tag == "br":
            paragraph.add_run().add_break()
        elif tag == "img":
            alt = (child.get("alt") or "").strip()
            if alt:
                _append_run(paragraph, alt, bold=bold, italic=italic, code=code, underline=underline)
        else:
            _add_inline(paragraph, child, bold=bold, italic=italic, code=code, underline=underline, skip=skip)
        if child.tail:
            _append_run(
                paragraph,
                _clean_inline_text(child.tail),
                bold=bold,
                italic=italic,
                code=code,
                underline=underline,
            )


def _add_list(doc, list_element, *, ordered: bool, level: int = 0) -> None:
    style = "List Number" if ordered else "List Bullet"
    for child in list_element:
        if _tag_name(child) != "li":
            continue
        paragraph = doc.add_paragraph(style=style)
        if level:
            paragraph.paragraph_format.left_indent = Inches(0.25 * level)
        _add_inline(paragraph, child, skip=("ul", "ol"))
        nested = [c for c in child if _tag_name(c) in ("ul", "ol")]
        for sub in nested:
            _add_list(doc, sub, ordered=_tag_name(sub) == "ol", level=level + 1)


def _add_table(doc, table_element) -> None:
    rows = []
    for row in table_element.iter("tr"):
        cells = [cell for cell in row if _tag_name(cell) in ("td", "th")]
        if cells:
            rows.append(cells)
    if not rows:
        return
    width = max(len(row) for row in rows)
    table = doc.add_table(rows=len(rows), cols=width)
    try:
        table.style = "Table Grid"
    except Exception:
        pass
    for row_index, row in enumerate(rows):
        for col_index, cell_element in enumerate(row):
            cell = table.cell(row_index, col_index)
            paragraph = cell.paragraphs[0]
            _add_inline(paragraph, cell_element)
            if _tag_name(cell_element) == "th":
                for run in paragraph.runs:
                    run.bold = True


def _add_pre(doc, element) -> None:
    code = element.text_content().rstrip("\n")
    if not code:
        return
    paragraph = doc.add_paragraph()
    paragraph.paragraph_format.left_indent = Inches(0.2)
    run = paragraph.add_run(code)
    run.font.name = "Consolas"
    run.font.size = Pt(9.5)


def _add_blockquote(doc, element) -> None:
    children = [child for child in element if _tag_name(child) not in _SKIP_TAGS]
    if not children:
        paragraph = doc.add_paragraph()
        paragraph.paragraph_format.left_indent = Inches(0.5)
        _add_inline(paragraph, element, italic=True)
        return
    for child in children:
        tag = _tag_name(child)
        if tag == "p":
            paragraph = doc.add_paragraph()
            paragraph.paragraph_format.left_indent = Inches(0.5)
            _add_inline(paragraph, child, italic=True)
        else:
            _add_block(doc, child)


def _add_block(doc, element) -> None:
    tag = _tag_name(element)
    if not tag or tag in _SKIP_TAGS:
        return

    if tag in _HEADING_TAGS:
        paragraph = doc.add_paragraph(style=f"Heading {_HEADING_TAGS[tag]}")
        _add_inline(paragraph, element)
        return

    if tag == "p":
        paragraph = doc.add_paragraph()
        _add_inline(paragraph, element)
        return

    if tag == "ul":
        _add_list(doc, element, ordered=False)
        return

    if tag == "ol":
        _add_list(doc, element, ordered=True)
        return

    if tag == "pre":
        _add_pre(doc, element)
        return

    if tag == "blockquote":
        _add_blockquote(doc, element)
        return

    if tag == "table":
        _add_table(doc, element)
        return

    if tag == "hr":
        doc.add_paragraph("────────")
        return

    if tag in ("img", "a", "code", "strong", "b", "em", "i", "u", "br", "span", "del", "s", "strike"):
        paragraph = doc.add_paragraph()
        _add_inline(paragraph, element)
        return

    if tag in _BLOCK_CONTAINERS or tag in ("dl", "dt", "dd"):
        if element.text and element.text.strip():
            paragraph = doc.add_paragraph()
            _append_run(paragraph, _clean_inline_text(element.text))
        for child in element:
            _add_block(doc, child)
        return

    paragraph = doc.add_paragraph()
    _add_inline(paragraph, element)


def markdown_to_docx(source: str, dst: str) -> None:
    """Convert Markdown text to a DOCX document."""
    import markdown

    html_body = markdown.markdown(source, extensions=["extra", "sane_lists"]) if source.strip() else ""
    doc = Document()
    if Path(dst).stem:
        doc.core_properties.title = Path(dst).stem
    if html_body.strip():
        container = lxml_html.fragment_fromstring(html_body, create_parent="div")
        _add_block(doc, container)
    doc.save(dst)
