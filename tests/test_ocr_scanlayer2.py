"""scanlayer 2.0 integration regressions: languages, status reporting, TIFF/GIF."""

import logging
import sys
import types
from pathlib import Path
from types import SimpleNamespace

import fitz
import pytest
from PIL import Image

import app.mixins.image_to_pdf as image_module
import tasks.ocr_helpers as ocr_helpers
from app.mixins.image_to_pdf import ImageToPdfMixin
from tasks import scheduler, watcher
from translations import TranslationManager


class TesseractEnvironmentError(Exception):
    pass


def _png(tmp_path, name="img.png"):
    path = tmp_path / name
    Image.new("RGB", (40, 30), "white").save(path)
    return str(path)


def _animated_gif(tmp_path, name="anim.gif"):
    path = tmp_path / name
    Image.new("RGB", (40, 30), "white").save(
        path, save_all=True, append_images=[Image.new("RGB", (40, 30), "red")], duration=100, loop=0
    )
    return str(path)


def _multipage_tiff(tmp_path, name="multi.tiff"):
    path = tmp_path / name
    Image.new("RGB", (40, 30), "white").save(
        path, save_all=True, append_images=[Image.new("RGB", (40, 30), "gray")], duration=100, loop=0
    )
    return str(path)


def _write_pdf(path, pages=1, text=""):
    doc = fitz.open()
    for _ in range(pages):
        page = doc.new_page()
        if text:
            page.insert_text((72, 72), text)
    doc.save(str(path))
    doc.close()


def _page_count(path):
    with fitz.open(str(path)) as doc:
        return doc.page_count


def _install_scanlayer(monkeypatch, *, languages=("fra", "eng"), convert=None, convert_merge=None):
    calls = {"convert": [], "convert_merge": [], "configure": []}

    class Result:
        def __init__(self, words=1):
            self.words_count = words

    def default_convert(**kwargs):
        calls["convert"].append(kwargs)
        _write_pdf(kwargs["output_path"], 1, "OCR TEXT")
        return Result()

    def default_merge(paths, output_path, **kwargs):
        calls["convert_merge"].append({"paths": list(paths), **kwargs})
        _write_pdf(output_path, len(paths), "OCR TEXT")
        return Result()

    module = types.SimpleNamespace(
        convert=convert or default_convert,
        convert_merge=convert_merge or default_merge,
        configure=lambda **kwargs: calls["configure"].append(kwargs),
    )
    monkeypatch.setitem(sys.modules, "scanlayer", module)
    monkeypatch.setattr(ocr_helpers, "_scanlayer_tesseract_languages", lambda: set(languages))
    monkeypatch.setattr(ocr_helpers, "resolve_orientation", lambda raw=None: None)
    monkeypatch.setattr("external_binaries.resolve_binary", lambda name: None)
    ocr_helpers.begin_ocr_operation()
    return calls


def _messages(monkeypatch):
    information, warning, critical = [], [], []
    monkeypatch.setattr(
        image_module.QMessageBox, "information", staticmethod(lambda *args: information.append(args))
    )
    monkeypatch.setattr(image_module.QMessageBox, "warning", staticmethod(lambda *args: warning.append(args)))
    monkeypatch.setattr(
        image_module.QMessageBox, "critical", staticmethod(lambda *args: critical.append(args))
    )
    return information, warning, critical


class _GuiHarness(ImageToPdfMixin):
    def __init__(self, output_dir):
        self.output_dir = output_dir
        self.config = {"enable_system_notifications": False, "backup_before_conversion": False}
        self.notifications = []
        self.db_manager = SimpleNamespace(add_conversion_record=lambda **_kwargs: None)
        self.achievement_system = SimpleNamespace(
            record_conversion=lambda *_a, **_k: None, record_ocr_usage=lambda *_a, **_k: None
        )
        self.progress_bar = SimpleNamespace(setValue=lambda _v: None, setRange=lambda *_a: None)
        self.system_notifier = SimpleNamespace(send=lambda *_a, **_k: None)
        self._tm = TranslationManager()
        self._tm.set_language("en")

    def get_output_directory(self, filename=None):
        return str(Path(self.output_dir) / filename) if filename else str(self.output_dir)

    def translate_text(self, text):
        return self._tm.translate_text(text)

    def show_progress(self, *_args, **_kwargs):
        return None

    def record_config_usage(self, *_args, **_kwargs):
        return None

    def _prepare_image_source_backups(self, *_args):
        return True

    def _set_ui_enabled(self, _enabled):
        return None


class TestLanguages:
    @pytest.mark.parametrize(
        ("installed", "expected_lang", "missing"),
        [
            ({"fra", "eng"}, "fra+eng", None),
            ({"eng"}, "eng", "fra"),
            ({"fra"}, "fra", "eng"),
        ],
    )
    def test_selects_installed_language(self, monkeypatch, installed, expected_lang, missing):
        monkeypatch.setattr(ocr_helpers, "_scanlayer_tesseract_languages", lambda: set(installed))
        assert ocr_helpers.resolve_ocr_language() == (expected_lang, missing, None)
        ocr_helpers.begin_ocr_operation()
        assert ocr_helpers.get_ocr_language() == expected_lang
        warnings = ocr_helpers.get_ocr_warnings()
        if missing:
            assert warnings == [{"code": "language_missing", "missing": missing, "lang": expected_lang}]
        else:
            assert warnings == []

    def test_neither_language_reports_ocr_unavailable_without_calling_convert(self, monkeypatch, tmp_path):
        calls = _install_scanlayer(monkeypatch, languages=())
        src = _png(tmp_path)
        out = tmp_path / "out.pdf"
        assert ocr_helpers.get_ocr_language() is None
        assert ocr_helpers.image_to_pdf(src, str(out), None) is False
        assert calls["convert"] == []
        assert ocr_helpers.get_ocr_issues()[0]["code"] == "unavailable"
        assert _page_count(out) == 1

    def test_lang_passed_explicitly_to_convert_and_convert_merge(self, monkeypatch, tmp_path):
        calls = _install_scanlayer(monkeypatch, languages=("eng",))
        src1, src2 = _png(tmp_path, "a.png"), _png(tmp_path, "b.png")
        assert ocr_helpers.image_to_pdf(src1, str(tmp_path / "a.pdf"), None) is True
        assert calls["convert"][0]["lang"] == "eng"
        assert calls["convert"][0]["force"] is True

        ocr_helpers.begin_ocr_operation()
        assert ocr_helpers.merge_images_with_ocr([src1, src2], str(tmp_path / "m.pdf"), None) is True
        assert calls["convert_merge"][0]["lang"] == "eng"
        assert calls["convert_merge"][0]["force"] is True

    def test_tesseract_environment_error_does_not_retry_each_image(self, monkeypatch, tmp_path):
        attempts = []

        def failing_convert(**kwargs):
            attempts.append(kwargs)
            raise TesseractEnvironmentError("Tesseract not found on the system PATH.")

        _install_scanlayer(monkeypatch, languages=("eng",), convert=failing_convert)
        src1, src2 = _png(tmp_path, "a.png"), _png(tmp_path, "b.png")
        ocr_helpers.begin_ocr_operation()
        assert ocr_helpers.image_to_pdf(src1, str(tmp_path / "a.pdf"), None) is False
        assert ocr_helpers.image_to_pdf(src2, str(tmp_path / "b.pdf"), None) is False
        assert len(attempts) == 1
        assert ocr_helpers.get_ocr_issues() == [
            {"code": "unavailable", "reason": "Tesseract not found on the system PATH."}
        ]
        assert _page_count(tmp_path / "a.pdf") == 1
        assert _page_count(tmp_path / "b.pdf") == 1


class TestTiffAndGif:
    def test_multipage_tiff_uses_convert_merge_in_single_mode(self, monkeypatch, tmp_path):
        calls = _install_scanlayer(monkeypatch, languages=("eng",))

        def merge(paths, output_path, **kwargs):
            calls["convert_merge"].append({"paths": list(paths), **kwargs})
            _write_pdf(output_path, 2, "TIFF TEXT")
            return SimpleNamespace(words_count=2)

        monkeypatch.setitem(
            sys.modules,
            "scanlayer",
            types.SimpleNamespace(
                convert=lambda **kw: (_ for _ in ()).throw(AssertionError("convert used for TIFF")),
                convert_merge=merge,
                configure=lambda **kw: None,
            ),
        )
        tiff = _multipage_tiff(tmp_path)
        out = tmp_path / "tiff.pdf"
        assert ocr_helpers.image_to_pdf(tiff, str(out), None) is True
        assert calls["convert_merge"][0]["paths"] == [tiff]
        assert calls["convert_merge"][0]["lang"] == "eng"
        assert _page_count(out) == 2

    def test_multipage_tiff_uses_convert_merge_in_sequential_merge_fallback(self, monkeypatch, tmp_path):
        calls = _install_scanlayer(monkeypatch, languages=("eng",))

        def merge(paths, output_path, **kwargs):
            calls["convert_merge"].append({"paths": list(paths), **kwargs})
            _write_pdf(output_path, 2, "TIFF TEXT")
            return SimpleNamespace(words_count=2)

        monkeypatch.setitem(
            sys.modules,
            "scanlayer",
            types.SimpleNamespace(
                convert=lambda **kw: (_ for _ in ()).throw(AssertionError("convert used for TIFF")),
                convert_merge=merge,
                configure=lambda **kw: None,
            ),
        )
        monkeypatch.setattr(ocr_helpers, "_merge_parallel", lambda *_a: False)
        tiff = _multipage_tiff(tmp_path)
        out = tmp_path / "merged_tiff.pdf"
        assert ocr_helpers.merge_images_with_ocr([tiff], str(out), None) is True
        assert calls["convert_merge"][0]["paths"] == [tiff]
        assert _page_count(out) == 2

    def test_blank_multipage_tiff_keeps_all_pages(self, monkeypatch, tmp_path):
        def merge(paths, output_path, **kwargs):
            _write_pdf(output_path, 2, "")
            return SimpleNamespace(words_count=0)

        _install_scanlayer(monkeypatch, languages=("eng",), convert_merge=merge)
        tiff = _multipage_tiff(tmp_path)
        out = tmp_path / "blank_tiff.pdf"
        assert ocr_helpers.image_to_pdf(tiff, str(out), None) is False
        assert _page_count(out) == 2
        assert ocr_helpers.get_ocr_issues() == [{"code": "no_text", "filename": "multi.tiff"}]

    def test_animated_gif_falls_back_and_records_reason(self, monkeypatch, tmp_path):
        calls = _install_scanlayer(monkeypatch, languages=("eng",))
        gif = _animated_gif(tmp_path)
        out = tmp_path / "gif.pdf"
        assert ocr_helpers.image_to_pdf(gif, str(out), None) is False
        assert calls["convert"] == []
        assert ocr_helpers.get_ocr_issues() == [{"code": "animated_gif", "filename": "anim.gif"}]
        assert _page_count(out) == 1
        assert ocr_helpers.describe_ocr_item(ocr_helpers.get_ocr_issues()[0]).endswith(
            "only the first frame was included."
        )


class TestGuiReportingAndConfigureTry:
    def test_separate_gui_warns_for_animated_gif_in_dialog(self, qapp, monkeypatch, tmp_path):
        _install_scanlayer(monkeypatch, languages=("eng",))
        monkeypatch.setattr(ImageToPdfMixin, "_configure_scanlayer", lambda self: (None, None))
        information, warning, critical = _messages(monkeypatch)
        gif = _animated_gif(tmp_path)
        app = _GuiHarness(tmp_path)
        app.ocr_convert_images_to_separate_pdfs([gif], [])
        assert information == [] and critical == []
        assert len(warning) == 1
        assert "animated GIF" in warning[0][2]
        assert "only the first frame" in warning[0][2]

    def test_merged_gui_no_retry_on_environment_error_and_warns_reason(
        self, qapp, monkeypatch, tmp_path
    ):
        calls = _install_scanlayer(monkeypatch, languages=("eng",))

        def fail_merge(*args, **kwargs):
            calls["convert_merge"].append(kwargs)
            raise TesseractEnvironmentError("Tesseract not found on the system PATH.")

        monkeypatch.setitem(
            sys.modules,
            "scanlayer",
            types.SimpleNamespace(
                convert=lambda **kw: (_ for _ in ()).throw(AssertionError("convert retried")),
                convert_merge=fail_merge,
                configure=lambda **kw: None,
            ),
        )
        monkeypatch.setattr(ImageToPdfMixin, "_configure_scanlayer", lambda self: (None, None))
        information, warning, critical = _messages(monkeypatch)
        images = [_png(tmp_path, "a.png"), _png(tmp_path, "b.png")]
        app = _GuiHarness(tmp_path)
        app.ocr_convert_images_to_merged_pdf(images, [])
        # _merge_parallel fails once; sequential plain fallback must not OCR each page.
        assert len(calls["convert_merge"]) == 1
        assert calls["convert"] == []
        assert information == [] and critical == []
        assert len(warning) == 1
        assert "OCR is unavailable" in warning[0][2]
        assert "Tesseract not found on the system PATH." in warning[0][2]

    def test_configure_scanlayer_error_is_caught_in_both_gui_modes(
        self, qapp, monkeypatch, tmp_path
    ):
        monkeypatch.setattr(
            ImageToPdfMixin,
            "_configure_scanlayer",
            lambda self: (_ for _ in ()).throw(RuntimeError("configure boom")),
        )
        information, warning, critical = _messages(monkeypatch)
        src = _png(tmp_path)
        app = _GuiHarness(tmp_path)
        app.ocr_convert_images_to_separate_pdfs([src], [])
        app.ocr_convert_images_to_merged_pdf([src], [])
        assert information == [] and warning == []
        assert len(critical) == 2
        assert all("configure boom" in call[2] for call in critical)


class TestAutomationStatus:
    def test_watcher_logs_and_returns_failure_status_for_ocr_error(
        self, monkeypatch, tmp_path, caplog
    ):
        def failing_convert(**kwargs):
            raise TesseractEnvironmentError("Tesseract not found on the system PATH.")

        _install_scanlayer(monkeypatch, languages=("eng",), convert=failing_convert)
        monkeypatch.setattr(watcher, "_load_runtime_config", lambda: {"backup_before_conversion": False})
        src = _png(tmp_path)
        out_dir = tmp_path / "out"
        caplog.set_level(logging.ERROR, logger="tasks.watcher")
        result = watcher._run_conversion("image_to_pdf", src, str(out_dir), ocr=True)
        assert isinstance(result, dict) and result["success"] is False
        assert "OCR is unavailable" in result["error"]
        assert "Tesseract not found" in result["error"]
        assert "Tesseract not found" in caplog.text
        assert _page_count(out_dir / "img.pdf") == 1

    def test_watcher_merge_logs_and_returns_failure_status_for_ocr_error(
        self, monkeypatch, tmp_path, caplog
    ):
        def failing_merge(*args, **kwargs):
            raise TesseractEnvironmentError("Tesseract not found on the system PATH.")

        _install_scanlayer(monkeypatch, languages=("eng",), convert_merge=failing_merge)
        monkeypatch.setattr(watcher, "_load_runtime_config", lambda: {"backup_before_conversion": False})
        images = [_png(tmp_path, "a.png"), _png(tmp_path, "b.png")]
        out_dir = tmp_path / "out"
        caplog.set_level(logging.ERROR, logger="tasks.watcher")
        result = watcher._run_merge("images_to_pdf_merged", images, str(out_dir), ocr=True)
        assert isinstance(result, dict) and result["success"] is False
        assert "OCR is unavailable" in result["error"]
        assert "Tesseract not found" in caplog.text
        assert result["output_path"] and Path(result["output_path"]).is_file()

    def test_scheduler_marks_ocr_failure_as_failed_and_keeps_one_time_task(
        self, monkeypatch, tmp_path, caplog
    ):
        src_dir = tmp_path / "in"
        src_dir.mkdir()
        _png(src_dir, "source.png")
        out_dir = tmp_path / "out"
        toml_path = tmp_path / "automation.toml"
        toml_path.write_text(
            "[scheduled_tasks.once]\nenabled = true\n", encoding="utf-8"
        )
        task = {
            "name": "once",
            "path": str(src_dir),
            "output_dir": str(out_dir),
            "rules": {"png": [{"kind": "convert", "fmt": "pdf"}]},
            "recursive": False,
            "trigger": {"type": "date"},
            "toml_file": toml_path,
            "ocr": True,
        }
        monkeypatch.setattr(
            scheduler,
            "_run_conversion",
            lambda *a, **k: {"success": False, "error": "OCR is unavailable: missing Tesseract"},
        )
        caplog.set_level(logging.WARNING, logger="tasks.scheduler")
        scheduler._run_task(task)
        assert "OCR is unavailable: missing Tesseract" in caplog.text
        assert "keeping it enabled for retry" in caplog.text
        assert "enabled = true" in toml_path.read_text(encoding="utf-8")


def test_dependency_and_spec_pin_scanlayer_2():
    root = Path(__file__).resolve().parent.parent
    requirements = (root / "requirements.txt").read_text(encoding="utf-8")
    pyproject = (root / "pyproject.toml").read_text(encoding="utf-8")
    spec = (root / "packaging" / "build.spec").read_text(encoding="utf-8")
    assert "scanlayer>=2.0.0,<3" in requirements
    assert '"scanlayer>=2.0.0,<3"' in pyproject
    assert '_cs("scanlayer")' in spec and "*_scanlayer_hidden" in spec
