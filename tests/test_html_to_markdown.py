"""Tests for HTML -> Markdown conversion and dynamic advanced achievement counts."""

import sqlite3

from converter.registry import CATEGORY_MAP, DISPATCH
from utils.advanced_conversion_catalog import (
    ADVANCED_CONVERSION_MAP,
    ADVANCED_STAT_KEYS,
    advanced_type_count,
)


def _make_ach(tmp_path):
    import achievements.achievements_system as mod

    instance = mod.AchievementSystem.__new__(mod.AchievementSystem)
    instance.db_path = str(tmp_path / "achievements.db")
    instance.achievements_data = {}
    instance.stats = {}
    instance.load_achievements_data()
    instance.init_database()
    instance.initialize_achievements()
    instance.load_stats()
    return instance


def test_html_to_markdown_engine_conversion(tmp_path):
    from converter.converters import AdvancedConverterEngine

    src = tmp_path / "page.html"
    src.write_text(
        "<html><head><title>T</title><style>p{color:red}</style></head><body>"
        "<h1>Heading</h1><p>Some <strong>bold</strong> and <em>italic</em> "
        '<a href="https://example.com">link</a>.</p>'
        "<ul><li>One</li><li>Two</li></ul>"
        "<blockquote><p>Quoted</p></blockquote>"
        '<pre><code class="language-python">print(1)</code></pre>'
        "<table><tr><th>A</th><th>B</th></tr><tr><td>1</td><td>2</td></tr></table>"
        '<img src="pic.png" alt="Pic">'
        "<script>alert(1)</script>"
        "</body></html>",
        encoding="utf-8",
    )

    result = AdvancedConverterEngine().convert("html_to_markdown", str(src), str(tmp_path))

    assert result.success is True
    assert result.target == str(tmp_path / "page.md")
    assert result.engine_used == "_html_to_markdown"
    markdown = (tmp_path / "page.md").read_text(encoding="utf-8")
    assert "# Heading" in markdown
    assert "**bold**" in markdown
    assert "*italic*" in markdown
    assert "[link](https://example.com)" in markdown
    assert "- One" in markdown and "- Two" in markdown
    assert "> Quoted" in markdown
    assert "```python\nprint(1)\n```" in markdown
    assert "| A | B |" in markdown and "| --- | --- |" in markdown
    assert "![Pic](pic.png)" in markdown
    assert "color:red" not in markdown
    assert "alert(1)" not in markdown


def test_html_to_markdown_fragment_and_entities(tmp_path):
    from converter.mixins.document_converters import DocumentConverters

    src = tmp_path / "fragment.htm"
    src.write_text("<h2>Caf&eacute;</h2><p>Tom &amp; Jerry</p>", encoding="utf-8")
    dst = tmp_path / "fragment.md"

    assert DocumentConverters()._html_to_markdown(str(src), str(dst)) is True
    text = dst.read_text(encoding="utf-8")
    assert "## Café" in text
    assert "Tom & Jerry" in text


def test_markdown_to_pdf_engine_conversion(tmp_path):
    from converter.converters import AdvancedConverterEngine

    src = tmp_path / "doc.md"
    src.write_text(
        "# Report\n\nSome **bold** text and a list:\n\n- One\n- Two\n\n"
        "| A | B |\n|---|---|\n| 1 | 2 |\n",
        encoding="utf-8",
    )

    result = AdvancedConverterEngine().convert("markdown_to_pdf", str(src), str(tmp_path))

    assert result.success is True
    assert result.target == str(tmp_path / "doc.pdf")
    assert result.engine_used == "_markdown_to_pdf"
    assert (tmp_path / "doc.pdf").stat().st_size > 0


def test_markdown_to_docx_engine_conversion(tmp_path):
    from docx import Document

    from converter.converters import AdvancedConverterEngine

    src = tmp_path / "doc.md"
    src.write_text(
        "# Heading\n\nA **bold** and *italic* paragraph with a [link](https://example.com).\n\n"
        "- One\n- Two\n\n"
        "```python\nprint(1)\n```\n\n"
        "| A | B |\n|---|---|\n| 1 | 2 |\n",
        encoding="utf-8",
    )

    result = AdvancedConverterEngine().convert("markdown_to_docx", str(src), str(tmp_path))

    assert result.success is True
    assert result.target == str(tmp_path / "doc.docx")
    assert result.engine_used == "_markdown_to_docx"
    document = Document(str(tmp_path / "doc.docx"))
    texts = [paragraph.text for paragraph in document.paragraphs]
    assert "Heading" in texts
    assert any("bold" in text and "italic" in text for text in texts)
    assert "One" in texts and "Two" in texts
    assert "print(1)" in texts
    assert document.tables
    assert document.tables[0].cell(0, 0).text == "A"
    assert document.tables[0].cell(1, 1).text == "2"


def test_registry_and_ui_expose_html_to_markdown():
    from context_menu.formats import CONVERSION_MAP, LABELS
    from translations import TranslationManager

    assert CATEGORY_MAP["html_to_markdown"] == "document"
    assert DISPATCH["html_to_markdown"] == ("_html_to_markdown", "md")
    assert CATEGORY_MAP["markdown_to_pdf"] == "document"
    assert DISPATCH["markdown_to_pdf"] == ("_markdown_to_pdf", "pdf")
    assert CATEGORY_MAP["markdown_to_docx"] == "document"
    assert DISPATCH["markdown_to_docx"] == ("_markdown_to_docx", "docx")
    assert "html_to_markdown" in CONVERSION_MAP["html"]
    assert "html_to_markdown" in CONVERSION_MAP["htm"]
    assert "markdown_to_pdf" in CONVERSION_MAP["md"]
    assert "markdown_to_docx" in CONVERSION_MAP["md"]
    assert "markdown_to_pdf" in CONVERSION_MAP["markdown"]
    assert "markdown_to_docx" in CONVERSION_MAP["markdown"]
    assert LABELS["html_to_markdown"] == "HTML → Markdown"
    assert LABELS["markdown_to_pdf"] == "Markdown → PDF"
    assert LABELS["markdown_to_docx"] == "Markdown → DOCX"

    tm = TranslationManager()
    tm.set_language("en")
    assert tm.translate_operation_type("html_to_markdown") == "HTML → Markdown"
    assert tm.translate_operation_type("markdown_to_pdf") == "Markdown → PDF"
    assert tm.translate_operation_type("markdown_to_docx") == "Markdown → DOCX"


def test_advanced_dialog_html_section_contains_html_to_markdown(qapp, tmp_path):
    from PySide6.QtWidgets import QPushButton

    from converter import AdvancedDatabaseManager
    from dialogs.advanced_conversions import AdvancedConversionsDialog

    dlg = AdvancedConversionsDialog(None, "en", AdvancedDatabaseManager(str(tmp_path / "adv.db")))
    try:
        labels = [btn.text() for btn in dlg.findChildren(QPushButton)]
        assert any("HTML → Markdown" in label for label in labels)
        assert any("Markdown → PDF" in label for label in labels)
        assert any("Markdown → DOCX" in label for label in labels)
    finally:
        dlg.close()
        dlg.deleteLater()


def test_advanced_achievement_numbers_follow_catalog(tmp_path):
    system = _make_ach(tmp_path)
    achievements = system.achievements_data["achievements"]

    assert advanced_type_count() == len(ADVANCED_CONVERSION_MAP) == 51
    assert advanced_type_count("image_to_") == 13
    assert advanced_type_count("video_to_") == 9
    assert advanced_type_count("markdown_to_") == 3
    assert achievements["adv_format_nomade"]["requirement"]["value"] == 13
    assert achievements["adv_codec_master"]["requirement"]["value"] == 9
    assert achievements["adv_collectionneur"]["requirement"]["value"] == 51
    assert "13 image conversion types" in achievements["adv_format_nomade"]["description"]
    assert "9 video conversion types" in achievements["adv_codec_master"]["description"]
    assert "51" in achievements["adv_collectionneur"]["description"]

    conn = sqlite3.connect(system.db_path)
    try:
        row = conn.execute(
            "SELECT requirement_value, description FROM achievements WHERE id = 'adv_collectionneur'"
        ).fetchone()
    finally:
        conn.close()
    assert row[0] == 51
    assert "51" in row[1]


def test_advanced_achievement_counts_update_when_catalog_entry_added(tmp_path, monkeypatch):
    import achievements.achievements_system as mod

    extended = dict(mod.AchievementSystem._ADV_TYPE_MAP)
    extended["dummy_to_pdf"] = ("adv_doc_conversions", None, "adv_dummy_to_pdf")
    monkeypatch.setattr(mod.AchievementSystem, "_ADV_TYPE_MAP", extended)

    system = _make_ach(tmp_path)
    ach = system.achievements_data["achievements"]["adv_collectionneur"]
    assert ach["requirement"]["value"] == len(extended)
    assert str(len(extended)) in ach["description"]


def test_html_to_markdown_records_advanced_conversion_stats(tmp_path):
    system = _make_ach(tmp_path)
    system.unlock_achievement = lambda *args, **kwargs: None
    assert "adv_html_to_markdown" in system.stats
    assert set(ADVANCED_STAT_KEYS) <= set(system.stats)

    system.record_advanced_conversion("html_to_markdown", success=True)

    assert system.stats["adv_total_conversions"] == 1
    assert system.stats["adv_doc_conversions"] == 1
    assert system.stats["adv_html_to_markdown"] == 1
    assert system.stats["adv_markdown_to_html"] == 0
    assert "adv_html_to_markdown" in ADVANCED_STAT_KEYS


def test_achievements_manager_default_stats_include_catalog_keys():
    from achievements.achievements_manager import _default_stats

    values = dict(_default_stats())
    assert "adv_html_to_markdown" in values
    assert set(ADVANCED_STAT_KEYS) <= set(values)
