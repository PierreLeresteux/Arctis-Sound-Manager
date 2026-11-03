# Copyright (C) 2026 loteran
# SPDX-License-Identifier: GPL-3.0-or-later

"""The daemon running older code than the disk: detection and the GUI banner (macOS)."""

from __future__ import annotations

import json
import logging
import os
import sys
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from arctis_sound_manager import runtime_staleness as rs


def _touch(path, mtime):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("")
    os.utime(path, (mtime, mtime))


@pytest.fixture
def tree(tmp_path, monkeypatch):
    monkeypatch.setattr(rs, "code_root", lambda: str(tmp_path))
    monkeypatch.delattr(sys, "frozen", raising=False)
    _touch(tmp_path / "core.py", 1000)
    _touch(tmp_path / "gui" / "page.py", 2000)
    return tmp_path


# ── The stamp ─────────────────────────────────────────────────────────────────

def test_the_stamp_is_the_newest_source_file_in_any_folder(tree):
    """An edit in a sub-package leaves the top folder's time alone."""
    assert rs.code_stamp() == 2000


def test_bytecode_and_data_files_do_not_count(tree):
    _touch(tree / "gui" / "__pycache__" / "page.cpython-313.pyc", 9000)
    _touch(tree / "lang" / "en.ini", 9000)
    assert rs.code_stamp() == 2000


def test_in_the_app_the_stamp_is_its_executables(tmp_path, monkeypatch):
    """ASM.app has no .py on disk: a new copy of the app replaces the executables."""
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(rs, "code_root", lambda: str(tmp_path))
    _touch(tmp_path / "asm-gui", 1000)
    _touch(tmp_path / "asm-daemon", 3000)
    _touch(tmp_path / "sub" / "lib.dylib", 9000)    # Contents/MacOS only
    assert rs.code_stamp() == 3000


def test_code_changed_since(tree):
    assert rs.code_changed_since(1500)
    assert not rs.code_changed_since(2000)
    assert not rs.code_changed_since(None)


# ── Comparing the daemon with the disk ────────────────────────────────────────

def _settings(tree, **runtime):
    base = {"version": "1.7.12", "code_root": str(tree), "code_stamp": 2000, "pid": 42}
    return {"general": {}, "runtime": {**base, **runtime}}


@pytest.fixture
def installed(monkeypatch):
    monkeypatch.setattr(rs, "installed_version", lambda: "1.7.12")


def test_a_daemon_on_the_current_code_is_not_stale(tree, installed):
    assert not rs.daemon_is_stale(_settings(tree))


def test_a_daemon_started_before_an_edit_is_stale(tree, installed):
    """The reported case: the GUI on new code, the daemon still on the old one."""
    assert rs.daemon_is_stale(_settings(tree, code_stamp=1500))


def test_a_daemon_on_another_version_is_stale(tree, installed):
    assert rs.daemon_is_stale(_settings(tree, version="1.7.11"))


def test_an_unknown_version_falls_back_to_the_files(tree, monkeypatch):
    monkeypatch.setattr(rs, "installed_version", lambda: "dev")
    assert not rs.daemon_is_stale(_settings(tree, version="1.7.11"))
    assert rs.daemon_is_stale(_settings(tree, version="1.7.11", code_stamp=1500))


def test_a_daemon_from_another_install_is_not_compared_file_by_file(tree, installed):
    """The app's daemon and a checkout's GUI are different code: no false alarm."""
    assert not rs.daemon_is_stale(_settings(tree, code_root="/Applications/ASM.app", code_stamp=1))


def test_a_daemon_that_does_not_say_what_it_runs_predates_this_gui(tree, installed):
    assert rs.daemon_is_stale({"general": {}})


def test_no_answer_is_not_a_stale_daemon(tree, installed):
    assert not rs.daemon_is_stale({})
    assert not rs.daemon_is_stale(None)


def test_get_settings_says_what_the_daemon_runs(tmp_path):
    from arctis_sound_manager.dbus_service import ArctisManagerDbusSettingsService
    from arctis_sound_manager.settings import GeneralSettings

    with patch("arctis_sound_manager.settings.SETTINGS_FOLDER", tmp_path):
        general = GeneralSettings()
    svc = ArctisManagerDbusSettingsService.__new__(ArctisManagerDbusSettingsService)
    svc.core_engine = SimpleNamespace(general_settings=general, device_config=None,
                                      device_settings=None, permission_error=False)
    svc.logger = logging.getLogger(__name__)
    get_settings = ArctisManagerDbusSettingsService.get_settings.__dict__["__DBUS_METHOD"].fn

    settings = json.loads(get_settings(svc))

    assert settings["runtime"] == rs.runtime_info()
    assert settings["runtime"]["pid"] == os.getpid()


# ── The banner ────────────────────────────────────────────────────────────────

@pytest.fixture
def banner(monkeypatch):
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from arctis_sound_manager.gui import daemon_stale_banner as mod
    widget = mod.DaemonStaleBanner()
    stale = {"value": True}
    monkeypatch.setattr(mod.runtime_staleness, "daemon_is_stale", lambda s: stale["value"])
    yield widget, mod, stale
    widget.deleteLater()


class _RunNow:
    """threading.Thread stand-in that runs the target at start()."""

    def __init__(self, target, **_):
        self._target = target

    def start(self):
        self._target()


def _payload(pid=42):
    return {"general": {}, "runtime": {"pid": pid}}


def test_the_banner_shows_for_a_stale_daemon_and_hides_after(banner):
    widget, mod, stale = banner
    assert widget.isHidden()
    widget.update_from_settings(_payload())
    assert not widget.isHidden()

    stale["value"] = False
    widget.update_from_settings(_payload(pid=43))   # a new daemon is checked at once
    assert widget.isHidden()


def test_the_disk_is_read_at_most_every_few_seconds(banner, monkeypatch):
    widget, mod, stale = banner
    now = {"t": 100.0}
    monkeypatch.setattr(mod.time, "monotonic", lambda: now["t"])
    widget.update_from_settings(_payload())
    assert not widget.isHidden()

    stale["value"] = False
    now["t"] += 1
    widget.update_from_settings(_payload())
    assert not widget.isHidden()                    # not read again yet
    now["t"] += mod.CHECK_INTERVAL_S
    widget.update_from_settings(_payload())
    assert widget.isHidden()


def test_restart_restarts_the_daemon_and_reports_it(banner, monkeypatch):
    widget, mod, stale = banner
    widget.update_from_settings(_payload())
    calls, results = [], []
    monkeypatch.setattr("arctis_sound_manager.platform_support.restart_daemon",
                        lambda: calls.append(True) or True)
    monkeypatch.setattr(mod.threading, "Thread", _RunNow)
    widget.restarted.connect(results.append)
    widget._button.click()

    assert calls == [True]
    assert results == [True]
    assert widget.isHidden()
    assert widget._button.isEnabled()


def test_a_failed_restart_keeps_the_banner_and_says_so(banner, monkeypatch):
    widget, mod, stale = banner
    widget.update_from_settings(_payload())
    monkeypatch.setattr("arctis_sound_manager.platform_support.restart_daemon", lambda: False)
    monkeypatch.setattr(mod.threading, "Thread", _RunNow)
    widget._button.click()

    assert not widget.isHidden()
    assert widget._label.text() == mod._t("restart_daemon_failed")
