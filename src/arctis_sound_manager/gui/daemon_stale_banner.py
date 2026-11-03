# Copyright (C) 2026 loteran
# SPDX-License-Identifier: GPL-3.0-or-later

"""Banner over every page: the daemon runs older code than the one on disk (macOS).

Nothing restarts the daemon after an update on macOS, so a new app next to
the old daemon sends it settings it does not know, and they flip back. The
daemon says what it runs in GetSettings (runtime_staleness.runtime_info);
this compares it with the disk and offers the restart.
"""

from __future__ import annotations

import logging
import threading
import time

from PySide6.QtCore import Signal, Slot
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QWidget

import arctis_sound_manager.gui.theme as _theme
from arctis_sound_manager import runtime_staleness
from arctis_sound_manager.i18n import I18n

log = logging.getLogger(__name__)

#: The settings arrive every second; the disk is read at most this often.
CHECK_INTERVAL_S = 10.0


def _t(key: str) -> str:
    return I18n.translate("ui", key)


class DaemonStaleBanner(QFrame):
    #: Emitted on the GUI thread once the daemon was restarted (True) or not.
    restarted = Signal(bool)
    _sig_done = Signal(bool)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("daemonStaleBanner")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 10, 16, 10)
        layout.setSpacing(12)
        self._label = QLabel(_t("daemon_stale"))
        self._label.setWordWrap(True)
        layout.addWidget(self._label, 1)
        self._button = QPushButton(_t("restart_daemon_button"))
        self._button.setFixedHeight(32)
        self._button.clicked.connect(self._on_restart)
        layout.addWidget(self._button)
        self._sig_done.connect(self._on_done)
        self._checked_at: float | None = None
        self._pid = None
        self._restarting = False
        self.hide()
        self.apply_theme()

    def update_from_settings(self, settings: dict) -> None:
        """Show or hide from a GetSettings payload, reading the disk now and then."""
        if self._restarting:
            return
        now = time.monotonic()
        runtime = settings.get("runtime") if isinstance(settings, dict) else None
        # A new daemon (another pid) is checked at once, the same one every
        # CHECK_INTERVAL_S.
        pid = runtime.get("pid") if isinstance(runtime, dict) else None
        if (self._checked_at is not None and pid == self._pid
                and now - self._checked_at < CHECK_INTERVAL_S):
            return
        self._checked_at, self._pid = now, pid
        try:
            stale = runtime_staleness.daemon_is_stale(settings)
        except Exception:  # noqa: BLE001 - a banner is not worth a crash
            log.debug("staleness check failed", exc_info=True)
            stale = False
        if stale and self.isHidden():
            log.info("The daemon runs older code than the one on disk")
        self.setVisible(stale)

    def _on_restart(self) -> None:
        from arctis_sound_manager.platform_support import restart_daemon

        self._restarting = True
        self._button.setEnabled(False)
        self._label.setText(_t("restart_daemon_progress"))

        def run() -> None:
            try:
                ok = restart_daemon()
            except Exception:  # noqa: BLE001
                log.exception("restarting the daemon failed")
                ok = False
            self._sig_done.emit(ok)

        threading.Thread(target=run, name="restart-stale-daemon", daemon=True).start()

    @Slot(bool)
    def _on_done(self, ok: bool) -> None:
        self._restarting = False
        self._button.setEnabled(True)
        self._checked_at = None
        if ok:
            self._label.setText(_t("daemon_stale"))
            self.hide()
        else:
            self._label.setText(_t("restart_daemon_failed"))
        self.restarted.emit(ok)

    def apply_theme(self, t=None) -> None:
        self.setStyleSheet(f"""
            QFrame#daemonStaleBanner {{
                background-color: {_theme.c('BG_CARD')};
                border: none;
                border-bottom: 2px solid {_theme.c('ACCENT')};
            }}
        """)
        self._label.setStyleSheet(
            f"color: {_theme.c('TEXT_PRIMARY')}; font-size: 10pt; background: transparent;")
        self._button.setStyleSheet(f"""
            QPushButton {{
                background-color: {_theme.c('ACCENT')};
                color: #FFFFFF;
                border: none;
                border-radius: 6px;
                font-size: 10pt;
                font-weight: bold;
                padding: 0 16px;
            }}
            QPushButton:disabled {{ background-color: {_theme.c('BG_BUTTON')}; }}
        """)
