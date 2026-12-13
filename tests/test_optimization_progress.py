"""Optimization dispatcher feeds progress into the shared bar."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import QMessageBox

from app.mixins.optimization import OptimizationMixin


class _Bar:
    def __init__(self):
        self.values = []

    def setValue(self, value):
        self.values.append(value)


class _Label:
    def setText(self, text):
        pass


class _Status:
    def showMessage(self, message):
        pass


class _DB:
    def add_conversion_record(self, **kwargs):
        pass


class _Harness(OptimizationMixin):
    def __init__(self, output_dir: Path):
        self.output_dir = output_dir
        self.progress_bar = _Bar()
        self.progress_pct_label = _Label()
        self.status_bar = _Status()
        self.config = {}
        self.active_templates = {}
        self.db_manager = _DB()
        self.ui_states = []
        self.calls = []

    def get_output_directory(self, *_args):
        return str(self.output_dir)

    def translate_text(self, text):
        return text

    def show_progress(self, show, message=""):
        pass

    def _set_ui_enabled(self, enabled):
        self.ui_states.append(enabled)

    def record_config_usage(self, *_args, **_kwargs):
        pass

    def optimize_av_file(self, src, dst, quality, media_type, progress_callback=None):
        self.calls.append((Path(src).name, media_type))
        for percent in (10, 50, 90):
            if progress_callback:
                progress_callback(percent)
        Path(dst).write_bytes(b"optimized")
        return True


def test_video_optimization_reports_intermediate_progress(tmp_path, monkeypatch):
    monkeypatch.setattr(QMessageBox, "information", staticmethod(lambda *args, **kwargs: None))
    source = tmp_path / "clip.mp4"
    source.write_bytes(b"source")
    output_dir = tmp_path / "out"
    output_dir.mkdir()
    harness = _Harness(output_dir)

    harness.optimize_office_files([str(source)], 2, 2, False, False, True)

    values = harness.progress_bar.values
    assert values[0] == 0
    assert values[-1] == 100
    assert any(0 < value < 100 for value in values)
    assert harness.calls == [("clip.mp4", "video")]
    assert harness.ui_states == [False, True]
