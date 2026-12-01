"""History retention keeps daily aggregates and prunes old detail rows."""

from __future__ import annotations

import pytest

import database
from converter.advanced_db import AdvancedDatabaseManager


@pytest.fixture
def stats_db(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "ensure_data_dir", lambda: tmp_path)
    manager = database.DatabaseManager()
    yield manager
    manager.close()


def test_prune_history_removes_only_old_rows(stats_db):
    stats_db.add_conversion_record("old.pdf", "PDF", "old.docx", "DOCX", "pdf_to_word", 100, 1.0)
    stats_db.add_conversion_record("new.pdf", "PDF", "new.docx", "DOCX", "pdf_to_word", 100, 1.0)
    stats_db._conn.execute(
        "UPDATE conversion_history SET timestamp = datetime('now', '-400 days') WHERE source_file = 'old.pdf'"
    )
    stats_db._conn.commit()

    deleted = stats_db.prune_history(365)

    assert deleted == 1
    rows = stats_db.get_conversion_history(limit=10)
    assert [row[2] for row in rows] == ["new.pdf"]

    daily_count = stats_db._conn.execute("SELECT COUNT(*) FROM daily_stats").fetchone()[0]
    assert daily_count == 1


def test_prune_history_keeps_recent_rows(stats_db):
    stats_db.add_conversion_record("new.pdf", "PDF", "new.docx", "DOCX", "pdf_to_word", 100, 1.0)

    assert stats_db.prune_history(365) == 0
    assert len(stats_db.get_conversion_history(limit=10)) == 1


def test_advanced_prune_history_removes_only_old_rows(tmp_path):
    manager = AdvancedDatabaseManager(str(tmp_path / "advanced.db"))
    manager.add_record("old.docx", "DOCX", "old.pdf", "PDF", "docx_to_pdf", "document")
    manager.add_record("new.docx", "DOCX", "new.pdf", "PDF", "docx_to_pdf", "document")
    with manager._connect() as conn:
        conn.execute(
            "UPDATE adv_conversion_history SET timestamp = datetime('now', '-400 days') "
            "WHERE source_file = 'old.docx'"
        )
        conn.commit()

    deleted = manager.prune_history(365)

    assert deleted == 1
    rows = manager.get_history(limit=10)
    assert [row[2] for row in rows] == ["new.docx"]

    with manager._connect() as conn:
        daily_count = conn.execute("SELECT COUNT(*) FROM adv_daily_stats").fetchone()[0]
    assert daily_count == 1

def test_app_prune_history_reads_config_and_clamps():
    from app.logic import AppLogicMixin

    class FakeManager:
        def __init__(self):
            self.days = None

        def prune_history(self, days):
            self.days = days
            return 0

    app = AppLogicMixin.__new__(AppLogicMixin)
    app.config = {"keep_history_days": 30}
    app.db_manager = FakeManager()
    app.adv_db_manager = FakeManager()

    app.prune_history()
    assert app.db_manager.days == 30
    assert app.adv_db_manager.days == 30

    app.config["keep_history_days"] = 0
    app.prune_history()
    assert app.db_manager.days == 1

