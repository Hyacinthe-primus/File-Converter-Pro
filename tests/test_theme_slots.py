"""Tests for mapping custom themes to the menu light/dark cycle."""

from __future__ import annotations

import theme_manager


def _config(light=None, dark=None):
    return {
        "theme_light_custom": light,
        "theme_dark_custom": dark,
    }


def test_get_theme_slot():
    config = _config("Light Theme", "Dark Theme")

    assert theme_manager.get_theme_slot(config, "Light Theme") is False
    assert theme_manager.get_theme_slot(config, "Dark Theme") is True
    assert theme_manager.get_theme_slot(config, "Other Theme") is None
    assert theme_manager.get_theme_slot(config, None) is None


def test_same_theme_in_both_slots_is_not_forced():
    config = _config("Same Theme", "Same Theme")

    assert theme_manager.get_theme_slot(config, "Same Theme") is None


def test_resolve_theme_for_mode_uses_installed_slots(tmp_path, monkeypatch):
    monkeypatch.setattr(theme_manager, "CUSTOM_THEMES_DIR", tmp_path)
    (tmp_path / "Light Theme").mkdir()
    (tmp_path / "Dark Theme").mkdir()

    config = _config("Light Theme", "Dark Theme")

    assert theme_manager.resolve_theme_for_mode(config, False) == "Light Theme"
    assert theme_manager.resolve_theme_for_mode(config, True) == "Dark Theme"


def test_resolve_theme_for_mode_falls_back_for_missing_theme(tmp_path, monkeypatch):
    monkeypatch.setattr(theme_manager, "CUSTOM_THEMES_DIR", tmp_path)

    config = _config("Missing Light", "Missing Dark")

    assert theme_manager.resolve_theme_for_mode(config, False) == "light"
    assert theme_manager.resolve_theme_for_mode(config, True) == "dark"


def test_resolve_theme_for_mode_falls_back_for_partial_slot(tmp_path, monkeypatch):
    monkeypatch.setattr(theme_manager, "CUSTOM_THEMES_DIR", tmp_path)
    (tmp_path / "Dark Theme").mkdir()

    config = _config(None, "Dark Theme")

    assert theme_manager.resolve_theme_for_mode(config, False) == "light"
    assert theme_manager.resolve_theme_for_mode(config, True) == "Dark Theme"

def test_toggle_theme_uses_assigned_slots(tmp_path, monkeypatch):
    monkeypatch.setattr(theme_manager, "CUSTOM_THEMES_DIR", tmp_path)
    (tmp_path / "Light Theme").mkdir()
    (tmp_path / "Dark Theme").mkdir()

    from app.mixins.theme_language import ThemeLanguageMixin

    class FakeAction:
        def setText(self, text):
            self.text = text

    class FakeAchievements:
        def add_dark_mode_time(self, minutes):
            pass

    class FakeConfigManager:
        def save_config(self, config):
            pass

    class FakeApp(ThemeLanguageMixin):
        def __init__(self):
            self.config = _config("Light Theme", "Dark Theme")
            self.config.update({"dark_mode": False, "use_system_theme": False})
            self.config_manager = FakeConfigManager()
            self.current_theme = "light"
            self.dark_mode = False
            self.dark_mode_timer_start = None
            self.achievement_system = FakeAchievements()
            self.theme_action = FakeAction()
            self.applied = []
            self.theme_changed = type("Signal", (), {"emit": lambda self, value: None})()

        def translate_text(self, key):
            return key

        def apply_theme(self, dark):
            self.applied.append((dark, self.current_theme))

        def _update_logo_label(self, theme_name):
            pass

    app = FakeApp()

    app.toggle_theme()
    assert app.dark_mode is True
    assert app.current_theme == "Dark Theme"
    assert app.config["custom_theme"] == "Dark Theme"
    assert app.config["dark_mode"] is True
    assert app.config["use_system_theme"] is False
    assert app.applied == [(True, "Dark Theme")]

    app.toggle_theme()
    assert app.dark_mode is False
    assert app.current_theme == "Light Theme"
    assert app.config["custom_theme"] == "Light Theme"
    assert app.applied[-1] == (False, "Light Theme")

