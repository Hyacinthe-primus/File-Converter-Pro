"""HTML -> Markdown conversion helpers."""

from __future__ import annotations

import re
from html import escape

_SKIP_TAGS = {"script", "style", "head", "meta", "link", "noscript", "template"}
_BLOCK_TAGS = {
    "address",
    "article",
    "aside",
    "div",
    "figcaption",
    "figure",
    "footer",
    "form",
    "header",
    "main",
    "nav",
    "section",
}
_INLINE_WRAP = {
    "strong": ("**", "**"),
    "b": ("**", "**"),
    "em": ("*", "*"),
    "i": ("*", "*"),
    "del": ("~~", "~~"),
    "s": ("~~", "~~"),
    "strike": ("~~", "~~"),
}
_HEADING_TAGS = {"h1": 1, "h2": 2, "h3": 3, "h4": 4, "h5": 5, "h6": 6}


def _tag_name(element) -> str:
    tag = element.tag
    if not isinstance(tag, str):
        return ""
    return tag.rsplit("}", 1)[-1].lower()


def _collapse_text(text: str) -> str:
    return re.sub(r"\s+", " ", text)


def _render_text(text: str, in_pre: bool = False) -> str:
    if not text:
        return ""
    if in_pre:
        return text
    return _collapse_text(text)


def _cleanup_markdown(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _render_children(element, in_pre: bool = False) -> str:
    parts = []
    if element.text:
        parts.append(_render_text(element.text, in_pre))
    for child in element:
        parts.append(_render_element(child))
        if child.tail:
            parts.append(_render_text(child.tail, in_pre))
    return "".join(parts)


def _render_list(element, ordered: bool) -> str:
    try:
        start = int(element.get("start", "1"))
    except (TypeError, ValueError):
        start = 1
    lines = []
    index = start
    for child in element:
        if _tag_name(child) != "li":
            continue
        marker = f"{index}. " if ordered else "- "
        content = _render_children(child).strip()
        content = re.sub(r"\n{2,}", "\n", content)
        content_lines = content.splitlines() or [""]
        first = marker + content_lines[0].strip()
        rest = [" " * len(marker) + line.strip() for line in content_lines[1:] if line.strip()]
        lines.append("\n".join([first, *rest]))
        index += 1
    if not lines:
        return ""
    return "\n\n" + "\n".join(lines) + "\n\n"


def _render_table(element) -> str:
    rows = []
    for row in element.iter():
        if _tag_name(row) not in ("tr",):
            continue
        cells = []
        for cell in row:
            if _tag_name(cell) not in ("td", "th"):
                continue
            content = _render_children(cell).strip()
            content = re.sub(r"\s*\n\s*", "<br>", content) or " "
            content = content.replace("|", "\\|")
            cells.append(content)
        if cells:
            rows.append(cells)
    if not rows:
        return _render_children(element)
    width = max(len(row) for row in rows)
    rows = [row + [" "] * (width - len(row)) for row in rows]
    lines = [
        "| " + " | ".join(rows[0]) + " |",
        "| " + " | ".join(["---"] * width) + " |",
    ]
    for row in rows[1:]:
        lines.append("| " + " | ".join(row) + " |")
    return "\n\n" + "\n".join(lines) + "\n\n"


def _render_element(element) -> str:
    tag = _tag_name(element)
    if not tag or tag in _SKIP_TAGS:
        return ""

    if tag in _HEADING_TAGS:
        content = _render_children(element).strip()
        if not content:
            return ""
        return "\n\n" + ("#" * _HEADING_TAGS[tag]) + " " + content + "\n\n"

    if tag in ("html", "body"):
        return _render_children(element)

    if tag == "p":
        content = _render_children(element).strip()
        return f"\n\n{content}\n\n" if content else ""

    if tag == "br":
        return "  \n"

    if tag == "hr":
        return "\n\n---\n\n"

    if tag in _INLINE_WRAP:
        opening, closing = _INLINE_WRAP[tag]
        content = _render_children(element).strip()
        return f"{opening}{content}{closing}" if content else ""

    if tag == "code":
        content = element.text_content().strip()
        return f"`{content}`" if content else ""

    if tag == "pre":
        code = element.text_content().rstrip("\n")
        language = ""
        for child in element:
            if _tag_name(child) == "code":
                classes = (child.get("class") or "").split()
                for cls in classes:
                    if cls.startswith(("language-", "lang-")):
                        language = cls.split("-", 1)[1]
                        break
                break
        return f"\n\n```{language}\n{code}\n```\n\n"

    if tag == "blockquote":
        content = _render_children(element).strip()
        if not content:
            return ""
        quoted = "\n".join(("> " + line) if line else ">" for line in content.splitlines())
        return f"\n\n{quoted}\n\n"

    if tag == "ul":
        return _render_list(element, ordered=False)

    if tag == "ol":
        return _render_list(element, ordered=True)

    if tag == "li":
        content = _render_children(element).strip()
        return "\n" + content + "\n" if content else ""

    if tag == "a":
        href = (element.get("href") or "").strip()
        content = _render_children(element).strip() or href
        if not href:
            return content
        title = (element.get("title") or "").strip()
        title_part = f' "{title}"' if title else ""
        return f"[{content}]({href}{title_part})"

    if tag == "img":
        src = (element.get("src") or "").strip()
        alt = (element.get("alt") or "").strip()
        if not src:
            return alt
        title = (element.get("title") or "").strip()
        title_part = f' "{title}"' if title else ""
        return f"![{alt}]({src}{title_part})"

    if tag == "table":
        return _render_table(element)

    if tag in ("dt",):
        content = _render_children(element).strip()
        return f"\n\n**{content}**\n" if content else ""

    if tag in ("dd",):
        content = _render_children(element).strip()
        return f"\n: {content}\n" if content else ""

    if tag in _BLOCK_TAGS:
        content = _render_children(element).strip()
        return f"\n\n{content}\n\n" if content else ""

    return _render_children(element)


def html_to_markdown(source: str) -> str:
    """Convert an HTML document/fragment into Markdown text."""
    if not source or not source.strip():
        return ""
    from lxml import etree
    from lxml import html as lxml_html

    try:
        root = lxml_html.document_fromstring(source)
    except (etree.ParserError, etree.XMLSyntaxError, ValueError):
        try:
            root = lxml_html.fromstring(source)
        except (etree.ParserError, etree.XMLSyntaxError, ValueError):
            return escape(re.sub(r"<[^>]+>", "", source)).strip()
    body = root.find(".//body")
    node = body if body is not None else root
    return _cleanup_markdown(_render_children(node))
