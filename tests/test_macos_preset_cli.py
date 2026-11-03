"""The automatic game preset goes through asm-cli (game_preset_runner): on
macOS that has to reach the soft EQ, from the app bundle too."""
import json
import sys

import pytest

from arctis_sound_manager import game_preset_runner as gpr
from arctis_sound_manager import remote_control as rc
from arctis_sound_manager.gui import sonar_page


def test_in_the_app_the_bundled_cli_is_run_not_the_gui(monkeypatch, tmp_path):
    (tmp_path / "asm-cli").touch()
    monkeypatch.setattr(gpr, "IS_APP_BUNDLE", True)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "asm-gui"))
    assert gpr._cli_command() == [str(tmp_path / "asm-cli")]


def test_from_source_it_is_python_dash_m(monkeypatch):
    monkeypatch.setattr(gpr, "IS_APP_BUNDLE", False)
    assert gpr._cli_command() == [sys.executable, "-m", "arctis_sound_manager.scripts.cli"]


@pytest.fixture
def preset(monkeypatch, tmp_path):
    calls = []
    path = tmp_path / "p.json"
    path.write_text(json.dumps({}))
    monkeypatch.setattr(rc, "IS_MACOS", True)
    monkeypatch.setattr(rc, "_eq_mode", lambda: "sonar")
    monkeypatch.setattr(sonar_page, "_list_presets", lambda ch: {"Flat": path})
    monkeypatch.setattr(sonar_page, "_parse_preset", lambda p: ["bands"])
    monkeypatch.setattr(sonar_page, "_load_macro", lambda ch: {"basses": 1.0})
    monkeypatch.setattr(sonar_page, "_set_active_preset", lambda ch, n: calls.append(("active", ch, n)))
    monkeypatch.setattr(sonar_page, "apply_preset_spatial_tuning", lambda ch, n: calls.append(("spatial", ch)))
    monkeypatch.setattr(sonar_page, "_apply_soft_eq", lambda *a: calls.append(("eq", *a)))
    monkeypatch.setattr(sonar_page, "_apply_soft_mic", lambda *a: calls.append(("mic", *a)))

    def no_filter_chain(*_a, **_k):
        raise AssertionError("no filter-chain on macOS")
    monkeypatch.setattr(sonar_page, "_ApplyWorker", no_filter_chain)
    return calls


def test_a_game_preset_reaches_the_soft_eq(preset):
    rc.apply_preset("game", "Flat")
    assert preset == [("active", "game", "Flat"), ("spatial", "game"),
                      ("eq", ["bands"], 1.0, 0.0, 0.0)]


def test_a_micro_preset_reaches_the_soft_mic(preset):
    rc.apply_preset("micro", "Flat")
    assert preset == [("active", "micro", "Flat"), ("mic", ["bands"], 1.0, 0.0, 0.0)]


def test_routing_an_app_says_there_are_no_channels(monkeypatch):
    monkeypatch.setattr(rc, "AUDIO_SUPPORTED", False)
    with pytest.raises(rc.RemoteError):
        rc.route("Firefox", "media")
    with pytest.raises(rc.RemoteError):
        rc.list_streams()
