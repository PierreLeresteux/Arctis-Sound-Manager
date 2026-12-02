# Copyright (C) 2026 loteran
# SPDX-License-Identifier: GPL-3.0-or-later

"""ASM's own D-Bus session bus on macOS, for a Mac without Homebrew's."""

from __future__ import annotations

import asyncio
import os
import shutil
import signal
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

from arctis_sound_manager import platform_support as ps

_BUILT = Path(__file__).resolve().parents[1] / 'build' / 'dbus' / 'dbus-daemon'


@pytest.fixture
def runtime(monkeypatch):
    # A unix socket path must stay under 104 bytes: pytest's tmp_path is too deep.
    folder = tempfile.mkdtemp(prefix='asm-', dir='/tmp')
    monkeypatch.setattr(ps, 'runtime_dir', lambda: folder)
    yield folder
    shutil.rmtree(folder, ignore_errors=True)


def _stop_bus(folder: str) -> None:
    out = subprocess.run(['/usr/sbin/lsof', '-t', os.path.join(folder, 'dbus-session')],
                         capture_output=True, text=True).stdout
    for pid in out.split():
        try:
            os.kill(int(pid), signal.SIGTERM)
        except (ProcessLookupError, ValueError):
            pass


# ── Which dbus-daemon ─────────────────────────────────────────────────────────

def test_the_app_uses_the_dbus_daemon_it_ships(tmp_path, monkeypatch):
    shipped = tmp_path / 'dbus-daemon'
    shipped.write_text('')
    shipped.chmod(0o755)
    monkeypatch.setattr(ps, 'IS_APP_BUNDLE', True)
    monkeypatch.setattr(sys, '_MEIPASS', str(tmp_path), raising=False)
    assert ps.dbus_daemon_path() == str(shipped)


def test_a_checkout_uses_an_installed_one(monkeypatch):
    monkeypatch.setattr(ps, 'IS_APP_BUNDLE', False)
    monkeypatch.setattr(ps.shutil, 'which', lambda name: '/somewhere/dbus-daemon')
    monkeypatch.setattr(ps.os, 'access', lambda path, mode: path == '/somewhere/dbus-daemon')
    assert ps.dbus_daemon_path() == '/somewhere/dbus-daemon'


def test_no_dbus_daemon_no_bus(runtime, monkeypatch):
    monkeypatch.setattr(ps, 'dbus_daemon_path', lambda: None)
    assert ps.private_session_bus() is None


# ── Choosing the bus ──────────────────────────────────────────────────────────

@pytest.fixture
def macos(monkeypatch):
    monkeypatch.setattr(ps, 'IS_MACOS', True)
    monkeypatch.setattr(ps, '_patch_dbus_next_partial_writes', lambda: None)
    monkeypatch.delenv('DBUS_SESSION_BUS_ADDRESS', raising=False)
    monkeypatch.delenv(ps._LAUNCHD_SOCKET_VAR, raising=False)


def test_homebrews_bus_wins_when_it_runs(macos, monkeypatch):
    """The GUI and the daemon must land on the same bus: both look for this one first."""
    monkeypatch.setattr(ps, '_launchctl_getenv', lambda name: '/private/tmp/launchd/bus')
    monkeypatch.setattr(ps, 'private_session_bus',
                        lambda: pytest.fail('started a bus next to the launchd one'))
    ps.prepare_session_bus_env()
    assert os.environ['DBUS_SESSION_BUS_ADDRESS'] == 'unix:path=/private/tmp/launchd/bus'


def test_without_it_asm_starts_its_own(macos, monkeypatch):
    monkeypatch.setattr(ps, '_launchctl_getenv', lambda name: None)
    monkeypatch.setattr(ps, 'private_session_bus', lambda: 'unix:path=/tmp/arctis-1/dbus-session')
    ps.prepare_session_bus_env()
    assert os.environ['DBUS_SESSION_BUS_ADDRESS'] == 'unix:path=/tmp/arctis-1/dbus-session'


def test_an_address_already_given_is_kept(macos, monkeypatch):
    monkeypatch.setenv('DBUS_SESSION_BUS_ADDRESS', 'unix:path=/elsewhere')
    monkeypatch.setattr(ps, 'private_session_bus', lambda: pytest.fail('not asked'))
    ps.prepare_session_bus_env()
    assert os.environ['DBUS_SESSION_BUS_ADDRESS'] == 'unix:path=/elsewhere'


# ── The real dbus-daemon (macos/build-dbus.sh) ────────────────────────────────

needs_built_bus = pytest.mark.skipif(
    sys.platform != 'darwin' or not _BUILT.exists(),
    reason='needs the dbus-daemon macos/build-dbus.sh builds')


@needs_built_bus
def test_the_bus_starts_once_and_is_shared(runtime, monkeypatch):
    monkeypatch.setattr(ps, 'dbus_daemon_path', lambda: str(_BUILT))
    try:
        first = ps.private_session_bus()
        assert first == f'unix:path={runtime}/dbus-session'
        # A second process asking finds it running rather than starting another.
        monkeypatch.setattr(ps, 'dbus_daemon_path', lambda: pytest.fail('started twice'))
        assert ps.private_session_bus() == first

        from dbus_next.aio import MessageBus
        from dbus_next.constants import RequestNameReply

        async def own_a_name():
            bus = await MessageBus(bus_address=first).connect()
            try:
                return await bus.request_name('test.asm.PrivateBus')
            finally:
                bus.disconnect()

        assert asyncio.run(own_a_name()) == RequestNameReply.PRIMARY_OWNER
    finally:
        _stop_bus(runtime)


@needs_built_bus
def test_a_socket_left_by_a_dead_bus_is_replaced(runtime, monkeypatch):
    import socket
    stale = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    stale.bind(os.path.join(runtime, 'dbus-session'))
    stale.close()                                   # the file stays, nobody listens
    monkeypatch.setattr(ps, 'dbus_daemon_path', lambda: str(_BUILT))
    try:
        assert ps.private_session_bus() == f'unix:path={runtime}/dbus-session'
        assert ps._socket_answers(os.path.join(runtime, 'dbus-session'))
    finally:
        _stop_bus(runtime)
