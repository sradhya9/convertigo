"""System tray controller coordinating drag detection, radial menu, progress, and conversions."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QObject, QPoint, QRectF, QTimer, Qt
from PySide6.QtGui import QAction, QColor, QCursor, QIcon, QLinearGradient, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from convertigo.config.constants import APP_NAME, OPERATIONS, OperationSpec
from convertigo.config.settings import HistoryStore, PreferencesManager
from convertigo.core.conversion_manager import ConversionManager
from convertigo.core.file_detector import detect_files
from convertigo.core.operation_mapper import get_operations_for_files
from convertigo.engines.base import ConversionResult
from convertigo.ui.dialogs import (
    ConversionProgressWidget,
    HistoryDialog,
    SettingsDialog,
    prompt_operation_options,
)
from convertigo.ui.radial_menu import RadialMenu
from convertigo.ui.test_window import TestDropZoneWindow
from convertigo.ui.theme import resolve_palette
from convertigo.utils.logger import get_logger
from convertigo.windows.drag_detector import ExplorerDragDetector
from convertigo.windows.win32_utils import is_ctrl_pressed, reveal_in_explorer

logger = get_logger("tray_app")


def create_tray_icon(active: bool = True) -> QIcon:
    """Render a crisp vector tray icon using QPainter."""
    size = 64
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)

    p = QPainter(pixmap)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    grad = QLinearGradient(0, 0, size, size)
    if active:
        grad.setColorAt(0.0, QColor("#2563EB"))
        grad.setColorAt(1.0, QColor("#7C3AED"))
    else:
        grad.setColorAt(0.0, QColor("#64748B"))
        grad.setColorAt(1.0, QColor("#475569"))

    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(grad)
    p.drawRoundedRect(QRectF(4, 4, 56, 56), 16, 16)

    p.setPen(QPen(QColor("#FFFFFF"), 5.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawArc(QRectF(16, 16, 32, 32), 35 * 16, 290 * 16)

    p.setBrush(QColor("#FFFFFF"))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawEllipse(QPoint(32, 32), 5, 5)
    p.end()

    return QIcon(pixmap)


class ConvertigoTrayApp(QObject):
    """Main background controller living in the Windows system tray."""

    def __init__(self, app: QApplication, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.app = app
        self.prefs_manager = PreferencesManager()
        self.history_store = HistoryStore()
        self.conversion_manager = ConversionManager(self.prefs_manager, self.history_store, self)
        self.drag_detector = ExplorerDragDetector(self)
        self.radial_menu = RadialMenu(outer_radius=self.prefs_manager.preferences.radial_radius)
        self.progress_widget = ConversionProgressWidget(self.prefs_manager.preferences.theme)

        self._last_output_path: Path | None = None
        self._test_window: TestDropZoneWindow | None = None

        self._dismiss_timer = QTimer(self)
        self._dismiss_timer.setSingleShot(True)
        self._dismiss_timer.setInterval(240)
        self._dismiss_timer.timeout.connect(self._auto_dismiss_if_idle)

        self._init_tray()
        self._connect_signals()
        self._sync_detector_state()

    def _init_tray(self) -> None:
        enabled = self.prefs_manager.preferences.enabled
        self.tray = QSystemTrayIcon(create_tray_icon(active=enabled), self)
        self.tray.setToolTip(f"{APP_NAME} — {'Active' if enabled else 'Paused'}")

        self.menu = QMenu()
        self.status_action = QAction(f"{APP_NAME} ({'Active' if enabled else 'Paused'})", self.menu)
        self.status_action.setEnabled(False)
        self.menu.addAction(self.status_action)
        self.menu.addSeparator()

        self.toggle_action = QAction("Enable Drag Detection", self.menu)
        self.toggle_action.setCheckable(True)
        self.toggle_action.setChecked(enabled)
        self.toggle_action.triggered.connect(self._on_toggle_enabled)
        self.menu.addAction(self.toggle_action)

        self.test_zone_action = QAction("Open Test Drop-Zone...", self.menu)
        self.test_zone_action.triggered.connect(self.open_test_window)
        self.menu.addAction(self.test_zone_action)

        self.history_action = QAction("History...", self.menu)
        self.history_action.triggered.connect(self.open_history)
        self.menu.addAction(self.history_action)

        self.settings_action = QAction("Settings...", self.menu)
        self.settings_action.triggered.connect(self.open_settings)
        self.menu.addAction(self.settings_action)

        self.menu.addSeparator()
        self.exit_action = QAction("Exit", self.menu)
        self.exit_action.triggered.connect(self.shutdown)
        self.menu.addAction(self.exit_action)

        self.tray.setContextMenu(self.menu)
        self._apply_tray_menu_theme()
        self.tray.messageClicked.connect(self._on_notification_clicked)
        self.tray.activated.connect(self._on_tray_activated)
        self.tray.show()

    def _connect_signals(self) -> None:
        self.drag_detector.drag_started.connect(self._on_explorer_drag_started)
        self.drag_detector.drag_ended.connect(self._on_explorer_drag_ended)
        self.radial_menu.operation_selected.connect(self._on_operation_selected)
        self.progress_widget.cancel_requested.connect(self.conversion_manager.cancel_active)
        self.conversion_manager.conversion_started.connect(self._on_conversion_started)
        self.conversion_manager.conversion_progress.connect(self._on_conversion_progress)
        self.conversion_manager.conversion_completed.connect(self._on_conversion_completed)
        self.conversion_manager.conversion_failed.connect(self._on_conversion_failed)
        self.conversion_manager.conversion_cancelled.connect(self._on_conversion_cancelled)

    def _apply_tray_menu_theme(self) -> None:
        pal = resolve_palette(self.prefs_manager.preferences.theme)
        self.menu.setStyleSheet(
            f"""
            QMenu {{
                background-color: {pal.card_bg_hex};
                color: {pal.text_hex};
                border: 1px solid {pal.border_hex};
                border-radius: 10px;
                padding: 6px;
                font-family: "Segoe UI";
                font-size: 9.5pt;
            }}
            QMenu::item {{
                padding: 6px 18px 6px 12px;
                border-radius: 6px;
            }}
            QMenu::item:selected {{
                background-color: {pal.hover_bg_hex};
            }}
            QMenu::separator {{
                height: 1px;
                background: {pal.border_hex};
                margin: 4px 8px;
            }}
            """
        )

    def _sync_detector_state(self) -> None:
        prefs = self.prefs_manager.preferences
        active = prefs.enabled and prefs.activation_mode != "manual_only"
        if active:
            self.drag_detector.start()
        else:
            self.drag_detector.stop()

        self.tray.setIcon(create_tray_icon(active=prefs.enabled))
        state_text = "Active" if prefs.enabled else "Paused"
        self.tray.setToolTip(f"{APP_NAME} — {state_text}")
        self.status_action.setText(f"{APP_NAME} ({state_text})")
        self.toggle_action.setChecked(prefs.enabled)

    def _on_toggle_enabled(self, checked: bool) -> None:
        self.prefs_manager.update(enabled=checked)
        self._sync_detector_state()

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            self.open_test_window()

    def _on_explorer_drag_started(
        self, _x: int, _y: int, files: list[str], ctrl_pressed: bool
    ) -> None:
        prefs = self.prefs_manager.preferences
        if not prefs.enabled or prefs.activation_mode == "manual_only":
            return

        # Radial menu activates strictly on Ctrl + Drag
        if not (ctrl_pressed or is_ctrl_pressed()):
            return

        path_list = [Path(f) for f in files]
        if path_list:
            detected = detect_files(path_list, require_exists=True)
            if not get_operations_for_files(detected):
                logger.info("Ignoring Explorer drag: no supported files in selection.")
                return

        self._dismiss_timer.stop()
        cursor_pos = QCursor.pos()
        self.radial_menu.show_near_cursor(
            cursor_pos,
            files=path_list,
            theme_mode=prefs.theme,
            offset_xy=(0, 0),
        )

    def _on_explorer_drag_ended(self, _x: int, _y: int) -> None:
        if self.radial_menu.isVisible():
            self._dismiss_timer.start()

    def _auto_dismiss_if_idle(self) -> None:
        if self.radial_menu.isVisible() and not self.radial_menu.is_drag_over:
            self.radial_menu.dismiss()

    def _on_operation_selected(self, op: OperationSpec, files: list[Path]) -> None:
        self._dismiss_timer.stop()
        if self._test_window is not None and self._test_window.isVisible():
            self._test_window.handle_operation_preview(op, files)

        options = prompt_operation_options(
            op, files, theme_mode=self.prefs_manager.preferences.theme
        )
        if options is None:
            return

        self.conversion_manager.submit(op.id, files, options=options)

    def _on_conversion_started(self, op_id: str, op_label: str) -> None:
        spec = OPERATIONS.get(op_id)
        accent = spec.accent_hex if spec else None
        self.progress_widget.start(
            op_label,
            theme_mode=self.prefs_manager.preferences.theme,
            accent_hex=accent,
        )

    def _on_conversion_progress(self, _op_id: str, percent: int, status_text: str) -> None:
        self.progress_widget.update_progress(percent, status_text)

    def _on_conversion_completed(self, _op_id: str, result: ConversionResult) -> None:
        self.progress_widget.hide()
        self._last_output_path = result.output_files[0] if result.output_files else None
        if self.prefs_manager.preferences.show_notifications:
            self.tray.showMessage(
                f"{APP_NAME} — Done",
                result.message,
                QSystemTrayIcon.MessageIcon.Information,
                4000,
            )

    def _on_conversion_failed(self, _op_id: str, error_msg: str) -> None:
        self.progress_widget.hide()
        if self.prefs_manager.preferences.show_notifications:
            self.tray.showMessage(
                f"{APP_NAME} — Conversion Failed",
                error_msg,
                QSystemTrayIcon.MessageIcon.Warning,
                5000,
            )

    def _on_conversion_cancelled(self, _op_id: str, msg: str) -> None:
        self.progress_widget.hide()
        if self.prefs_manager.preferences.show_notifications:
            self.tray.showMessage(
                f"{APP_NAME} — Cancelled",
                msg,
                QSystemTrayIcon.MessageIcon.Information,
                3000,
            )

    def _on_notification_clicked(self) -> None:
        if self._last_output_path and self._last_output_path.exists():
            reveal_in_explorer(self._last_output_path)

    def open_test_window(self) -> None:
        if self._test_window is None:
            self._test_window = TestDropZoneWindow(
                self.conversion_manager,
                self.radial_menu,
                theme_mode=self.prefs_manager.preferences.theme,
            )
        self._test_window.show()
        self._test_window.raise_()
        self._test_window.activateWindow()

    def open_settings(self) -> None:
        dlg = SettingsDialog(self.prefs_manager)
        if dlg.exec() == SettingsDialog.DialogCode.Accepted:
            self._sync_detector_state()
            self._apply_tray_menu_theme()
            self.radial_menu.set_theme(self.prefs_manager.preferences.theme)

    def open_history(self) -> None:
        dlg = HistoryDialog(
            self.history_store,
            theme_mode=self.prefs_manager.preferences.theme,
        )
        dlg.exec()

    def shutdown(self) -> None:
        logger.info("Shutting down Convertigo.")
        self.conversion_manager.cancel_active()
        self.drag_detector.stop()
        self.progress_widget.hide()
        self.radial_menu.dismiss(immediate=True)
        self.tray.hide()
        self.app.quit()
