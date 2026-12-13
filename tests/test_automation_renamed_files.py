"""Watcher picks up files that arrive by rename (browser downloads, atomic saves)."""

from pathlib import Path

from PIL import Image
from watchdog.events import FileMovedEvent

from tasks import watcher


def _handler(watched: Path, output_dir: Path, calls: list) -> watcher._FolderEventHandler:
    handler = watcher._FolderEventHandler(
        {
            "name": "test",
            "path": str(watched),
            "output_dir": str(output_dir),
            "rules": {"png": [{"kind": "convert", "fmt": "jpg"}]},
            "recursive": False,
            "convert_existing": False,
            "ocr": False,
        }
    )
    handler._dispatch_convert = lambda src, ext, fmt, out: calls.append((Path(src).name, fmt))
    return handler


def test_file_renamed_into_place_is_converted(tmp_path):
    watched = tmp_path / "in"
    watched.mkdir()
    calls = []
    handler = _handler(watched, tmp_path / "out", calls)
    final = watched / "photo.png"
    Image.new("RGB", (8, 8)).save(final)

    handler.on_moved(FileMovedEvent(str(watched / "photo.png.crdownload"), str(final)))

    assert calls == [("photo.png", "jpg")]


def test_file_moved_out_of_the_folder_is_ignored(tmp_path):
    watched = tmp_path / "in"
    elsewhere = tmp_path / "elsewhere"
    watched.mkdir()
    elsewhere.mkdir()
    calls = []
    handler = _handler(watched, tmp_path / "out", calls)
    final = elsewhere / "photo.png"
    Image.new("RGB", (8, 8)).save(final)

    handler.on_moved(FileMovedEvent(str(watched / "photo.png"), str(final)))

    assert calls == []

def test_load_all_toml_creates_the_automation_directory(tmp_path, monkeypatch):
    import app_paths

    monkeypatch.setattr(app_paths, "get_data_dir", lambda: tmp_path)

    from tasks.watcher import _load_all_toml

    assert _load_all_toml() == {}
    assert (tmp_path / "automation").is_dir()
