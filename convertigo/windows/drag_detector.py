"""Coordinates Windows Explorer drag detection using the native C# helper with Python fallback."""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import sys

from PySide6.QtCore import QObject, QProcess, QTimer, Signal

from convertigo.config.constants import LOCAL_DATA_DIR
from convertigo.core.dependency_checker import find_native_drag_helper
from convertigo.utils.logger import get_logger
from convertigo.windows.win32_utils import (
    get_cursor_pos,
    is_ctrl_pressed,
    is_explorer_drag_active,
    is_mouse_button_down,
)

logger = get_logger("drag_detector")


class ExplorerDragDetector(QObject):
    """Detects active Windows File Explorer drags and emits lifecycle signals."""

    drag_started = Signal(int, int, list, bool)  # x, y, detected_files, ctrl_pressed
    drag_ended = Signal(int, int)  # x, y

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._running = False
        self._drag_active = False
        self._fallback_ctrl_emitted = False
        self._process: QProcess | None = None

        # Python Win32 polling fallback (active only when native helper isn't running)
        self._fallback_timer = QTimer(self)
        self._fallback_timer.setInterval(55)
        self._fallback_timer.timeout.connect(self._poll_win32_fallback)

    @property
    def is_running(self) -> bool:
        return self._running

    @property
    def using_native_helper(self) -> bool:
        return self._process is not None and self._process.state() == QProcess.ProcessState.Running

    def start(self) -> None:
        if self._running or sys.platform != "win32":
            return
        self._running = True

        helper_path = find_native_drag_helper()
        if helper_path and Path(helper_path).exists():
            if self._start_native_helper(helper_path):
                logger.info("Started native C# DragWatcher helper: %s", helper_path)
                return

        logger.info("Starting Python Win32 fallback Explorer drag detector.")
        self._fallback_timer.start()

    def stop(self) -> None:
        self._running = False
        self._drag_active = False
        self._fallback_timer.stop()

        if self._process is not None:
            try:
                if self._process.state() == QProcess.ProcessState.Running:
                    self._process.write(b"quit\n")
                    self._process.waitForBytesWritten(300)
                    if not self._process.waitForFinished(500):
                        self._process.kill()
                        self._process.waitForFinished(500)
            except Exception:
                pass
            self._process.deleteLater()
            self._process = None

    def _start_native_helper(self, helper_path: str) -> bool:
        launch_path = helper_path
        try:
            shadow_dir = LOCAL_DATA_DIR / "bin"
            shadow_dir.mkdir(parents=True, exist_ok=True)
            shadow_exe = shadow_dir / "DragWatcher_runtime.exe"
            shutil.copy2(helper_path, shadow_exe)
            launch_path = str(shadow_exe)
        except OSError:
            pass

        proc = QProcess(self)
        proc.setProcessChannelMode(QProcess.ProcessChannelMode.SeparateChannels)
        proc.readyReadStandardOutput.connect(self._on_helper_stdout)
        proc.errorOccurred.connect(self._on_helper_error)
        proc.finished.connect(self._on_helper_finished)

        # DragWatcher.exe is compiled with /target:winexe so it spawns without a console window
        proc.start(launch_path, [])
        if not proc.waitForStarted(1500):
            proc.deleteLater()
            return False
        self._process = proc
        return True

    def _on_helper_stdout(self) -> None:
        if self._process is None:
            return
        while self._process.canReadLine():
            raw = bytes(self._process.readLine()).decode("utf-8", errors="replace").strip()
            if not raw:
                continue
            try:
                payload = json.loads(raw)
            except json.JSONDecodeError:
                continue

            event = payload.get("event")
            if event == "drag_started":
                x = int(payload.get("x", 0))
                y = int(payload.get("y", 0))
                files = [str(p) for p in payload.get("files", []) if p]
                ctrl = bool(payload.get("ctrl", False))
                self._drag_active = True
                self.drag_started.emit(x, y, files, ctrl)
            elif event == "drag_ended":
                x = int(payload.get("x", 0))
                y = int(payload.get("y", 0))
                self._drag_active = False
                self.drag_ended.emit(x, y)

    def _on_helper_error(self) -> None:
        if self._running and not self._fallback_timer.isActive():
            logger.warning("Native DragWatcher failed; switching to Python Win32 fallback.")
            self._fallback_timer.start()

    def _on_helper_finished(self) -> None:
        if self._running and not self._fallback_timer.isActive():
            logger.warning("Native DragWatcher exited unexpectedly; enabling Python fallback.")
            self._fallback_timer.start()

    def _poll_win32_fallback(self) -> None:
        if not self._running:
            return

        if not self._drag_active:
            if is_explorer_drag_active():
                self._drag_active = True
                ctrl = is_ctrl_pressed()
                self._fallback_ctrl_emitted = ctrl
                x, y = get_cursor_pos()
                self.drag_started.emit(x, y, [], ctrl)
        else:
            if not is_mouse_button_down():
                self._drag_active = False
                self._fallback_ctrl_emitted = False
                x, y = get_cursor_pos()
                self.drag_ended.emit(x, y)
            elif not self._fallback_ctrl_emitted and is_ctrl_pressed():
                self._fallback_ctrl_emitted = True
                x, y = get_cursor_pos()
                self.drag_started.emit(x, y, [], True)
