"""Transparent, always-on-top QPainter radial menu with submenus, drag-and-drop, and animations."""

from __future__ import annotations

import math
from pathlib import Path

from PySide6.QtCore import (
    QEasingCurve,
    QPoint,
    QPointF,
    QRectF,
    Qt,
    QTimer,
    QVariantAnimation,
    Signal,
)
from PySide6.QtGui import (
    QBrush,
    QColor,
    QDragEnterEvent,
    QDragLeaveEvent,
    QDragMoveEvent,
    QDropEvent,
    QFont,
    QGuiApplication,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
)
from PySide6.QtWidgets import QWidget

from convertigo.config.constants import FileCategory, OPERATIONS, OperationSpec
from convertigo.core.file_detector import DetectedFiles, detect_files
from convertigo.core.operation_mapper import get_operations_for_files, get_submenu_operations
from convertigo.ui.theme import ThemePalette, resolve_palette


class RadialMenu(QWidget):
    """Floating radial conversion menu with submenu navigation rendered with QPainter."""

    operation_selected = Signal(object, list)  # OperationSpec, list[Path]
    dismissed = Signal()

    def __init__(self, outer_radius: int = 160, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._outer_radius = max(130, min(220, outer_radius))
        self._inner_radius = int(self._outer_radius * 0.35)
        self._padding = 34
        self._canvas_size = (self._outer_radius + self._padding) * 2

        self._palette: ThemePalette = resolve_palette("system")
        self._detected: DetectedFiles | None = None
        self._files: list[Path] = []
        self._operations: list[OperationSpec] = []
        self._active_submenu: OperationSpec | None = None
        self._hovered_index: int = -1
        self._anim_progress: float = 0.0
        self._closing: bool = False
        self._is_drag_over: bool = False
        self._allow_click_select: bool = True
        self._summary_text: str = "Drop files"

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAcceptDrops(True)
        self.setMouseTracking(True)
        self.setFixedSize(self._canvas_size, self._canvas_size)

        self._anim = QVariantAnimation(self)
        self._anim.valueChanged.connect(self._on_anim_value)
        self._anim.finished.connect(self._on_anim_finished)

        self._submenu_dwell_timer = QTimer(self)
        self._submenu_dwell_timer.setSingleShot(True)
        self._submenu_dwell_timer.setInterval(360)
        self._submenu_dwell_timer.timeout.connect(self._on_submenu_dwell)
        self._pending_submenu_idx: int = -1

        self._back_dwell_timer = QTimer(self)
        self._back_dwell_timer.setSingleShot(True)
        self._back_dwell_timer.setInterval(340)
        self._back_dwell_timer.timeout.connect(self.exit_submenu)

    @property
    def operations(self) -> list[OperationSpec]:
        return list(self._operations)

    @property
    def active_submenu(self) -> OperationSpec | None:
        return self._active_submenu

    @property
    def hovered_index(self) -> int:
        return self._hovered_index

    @property
    def is_drag_over(self) -> bool:
        return self._is_drag_over

    def set_theme(self, theme_mode: str) -> None:
        self._palette = resolve_palette(theme_mode)
        self.update()

    def set_files(self, files: list[Path]) -> None:
        """Update dragged files and reset to the context-aware top-level radial ring."""
        detected = detect_files(files, require_exists=True)
        self._detected = detected
        self._files = detected.files
        self._active_submenu = None
        self._submenu_dwell_timer.stop()
        self._back_dwell_timer.stop()

        mapped = get_operations_for_files(detected)
        if mapped:
            self._operations = mapped
            self._summary_text = self._build_summary(detected)
        elif detected.is_empty:
            self._operations = [
                OPERATIONS["images_to_pdf"],
                OPERATIONS["pdf_merge"],
                OPERATIONS["pdf_split"],
                OPERATIONS["word_to_pdf"],
                OPERATIONS["excel_to_pdf"],
                OPERATIONS["ppt_to_pdf"],
            ]
            self._summary_text = "Drop files"
        else:
            self._operations = []
            self._summary_text = "Unsupported"
        self._hovered_index = -1
        self.update()

    def enter_submenu(self, index: int) -> bool:
        """Expand a submenu slice at index into its child radial operations."""
        if not (0 <= index < len(self._operations)):
            return False
        spec = self._operations[index]
        if not spec.is_submenu:
            return False
        children = get_submenu_operations(spec.id, self._detected)
        if not children:
            return False
        self._active_submenu = spec
        self._operations = children
        self._hovered_index = -1
        self._submenu_dwell_timer.stop()
        self.update()
        return True

    def exit_submenu(self) -> bool:
        """Return from an open submenu to the top-level operations."""
        if self._active_submenu is None:
            return False
        self._active_submenu = None
        self._back_dwell_timer.stop()
        self._submenu_dwell_timer.stop()
        if self._detected is not None:
            self._operations = get_operations_for_files(self._detected)
        self._hovered_index = -1
        self.update()
        return True

    def show_near_cursor(
        self,
        cursor_pos: QPoint | tuple[int, int],
        files: list[Path] | None = None,
        theme_mode: str = "system",
        offset_xy: tuple[int, int] = (0, 0),
    ) -> None:
        """Open the floating radial menu near the given global screen coordinate."""
        self.set_theme(theme_mode)
        self.set_files(files or [])

        # Check if mapped operations exist when files are provided; never open for unsupported files
        if files and not self._operations:
            self.dismiss(immediate=True)
            return

        cx, cy = (cursor_pos.x(), cursor_pos.y()) if isinstance(cursor_pos, QPoint) else cursor_pos
        target_x = cx + offset_xy[0] - self._canvas_size // 2
        target_y = cy + offset_xy[1] - self._canvas_size // 2

        screen = QGuiApplication.screenAt(QPoint(cx, cy)) or QGuiApplication.primaryScreen()
        if screen is not None:
            avail = screen.availableGeometry()
            target_x = max(avail.left() + 8, min(target_x, avail.right() - self._canvas_size - 8))
            target_y = max(avail.top() + 8, min(target_y, avail.bottom() - self._canvas_size - 8))

        self.move(target_x, target_y)
        self._closing = False
        self._is_drag_over = False
        self._anim.stop()
        self._anim_progress = 0.35
        self._anim.setDuration(160)
        self._anim.setStartValue(0.35)
        self._anim.setEndValue(1.0)
        self._anim.setEasingCurve(QEasingCurve.Type.OutBack)
        self.show()
        self.raise_()
        self._anim.start()

    def dismiss(self, immediate: bool = False) -> None:
        """Animate closing and hide the radial menu."""
        self._submenu_dwell_timer.stop()
        self._back_dwell_timer.stop()
        if not self.isVisible() and not self._closing:
            return
        if immediate:
            self._anim.stop()
            self._closing = False
            self.hide()
            self.dismissed.emit()
            return
        if self._closing:
            return
        self._closing = True
        self._anim.stop()
        self._anim.setDuration(120)
        self._anim.setStartValue(max(0.05, self._anim_progress))
        self._anim.setEndValue(0.0)
        self._anim.setEasingCurve(QEasingCurve.Type.InQuad)
        self._anim.start()

    def _on_anim_value(self, value: object) -> None:
        self._anim_progress = float(value)  # type: ignore[arg-type]
        self.update()

    def _on_anim_finished(self) -> None:
        if self._closing:
            self._closing = False
            self.hide()
            self.dismissed.emit()

    @staticmethod
    def _build_summary(detected: DetectedFiles) -> str:
        n = detected.count
        if detected.primary_category == FileCategory.PDF:
            return f"{n} PDF" if n == 1 else f"{n} PDFs"
        if detected.primary_category == FileCategory.WORD:
            return f"{n} Word"
        if detected.primary_category == FileCategory.EXCEL:
            return f"{n} Excel"
        if detected.primary_category == FileCategory.CSV:
            return f"{n} CSV"
        if detected.primary_category == FileCategory.POWERPOINT:
            return f"{n} PPT"
        if detected.primary_category == FileCategory.IMAGE:
            return f"{n} Image" if n == 1 else f"{n} Images"
        return f"{n} Files"

    def _center(self) -> QPointF:
        return QPointF(self._canvas_size / 2.0, self._canvas_size / 2.0)

    def _is_in_center_hub(self, local_pos: QPointF) -> bool:
        center = self._center()
        return math.hypot(local_pos.x() - center.x(), local_pos.y() - center.y()) < self._inner_radius

    def hit_test_slice(self, local_pos: QPointF) -> int:
        """Return index of the operation slice under local_pos, or -1 if outside ring."""
        if not self._operations:
            return -1
        center = self._center()
        dx = local_pos.x() - center.x()
        dy = local_pos.y() - center.y()
        dist = math.hypot(dx, dy)
        if dist < self._inner_radius or dist > self._outer_radius + 14:
            return -1

        count = len(self._operations)
        if count == 1:
            return 0

        angle_deg = (math.degrees(math.atan2(dy, dx)) + 90.0) % 360.0
        span = 360.0 / count
        return int(angle_deg // span) % count

    def _update_drag_dwell(self, local_pos: QPointF, new_idx: int) -> None:
        if 0 <= new_idx < len(self._operations) and self._operations[new_idx].is_submenu:
            self._back_dwell_timer.stop()
            if self._pending_submenu_idx != new_idx or not self._submenu_dwell_timer.isActive():
                self._pending_submenu_idx = new_idx
                self._submenu_dwell_timer.start()
        else:
            self._pending_submenu_idx = -1
            self._submenu_dwell_timer.stop()
            if self._active_submenu is not None and self._is_in_center_hub(local_pos):
                if not self._back_dwell_timer.isActive():
                    self._back_dwell_timer.start()
            else:
                self._back_dwell_timer.stop()

    def _on_submenu_dwell(self) -> None:
        if 0 <= self._pending_submenu_idx < len(self._operations):
            self.enter_submenu(self._pending_submenu_idx)

    # ------------------------------------------------------------------
    # Drag-and-drop & Mouse / Key events
    # ------------------------------------------------------------------

    @staticmethod
    def _extract_local_paths(event: object) -> list[Path]:
        mime = event.mimeData()  # type: ignore[attr-defined]
        urls = mime.urls()
        return [Path(u.toLocalFile()) for u in urls if u.isLocalFile() and u.toLocalFile()]

    @staticmethod
    def _accept_copy_action(event: object) -> None:
        if event.possibleActions() & Qt.DropAction.CopyAction:  # type: ignore[attr-defined]
            event.setDropAction(Qt.DropAction.CopyAction)  # type: ignore[attr-defined]
            event.accept()  # type: ignore[attr-defined]
        else:
            event.acceptProposedAction()  # type: ignore[attr-defined]

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        local_paths = self._extract_local_paths(event)
        if local_paths:
            detected = detect_files(local_paths, require_exists=True)
            if not get_operations_for_files(detected):
                self._is_drag_over = False
                event.ignore()
                self.dismiss()
                return
            self._is_drag_over = True
            resolved = [p.resolve() if p.exists() else p for p in local_paths]
            if resolved != self._files:
                self.set_files(local_paths)
            self._hovered_index = self.hit_test_slice(event.position())
            self._update_drag_dwell(event.position(), self._hovered_index)
            self._accept_copy_action(event)
            self.update()
            return
        if self._files:
            self._is_drag_over = True
            self._accept_copy_action(event)
            return
        event.ignore()

    def dragMoveEvent(self, event: QDragMoveEvent) -> None:
        self._is_drag_over = True
        if not self._files:
            local_paths = self._extract_local_paths(event)
            if local_paths:
                detected = detect_files(local_paths, require_exists=True)
                if not get_operations_for_files(detected):
                    self._is_drag_over = False
                    event.ignore()
                    self.dismiss()
                    return
                self.set_files(local_paths)
        new_idx = self.hit_test_slice(event.position())
        self._update_drag_dwell(event.position(), new_idx)
        if new_idx != self._hovered_index:
            self._hovered_index = new_idx
            self.update()
        self._accept_copy_action(event)

    def dragLeaveEvent(self, event: QDragLeaveEvent) -> None:
        self._is_drag_over = False
        self._hovered_index = -1
        self._submenu_dwell_timer.stop()
        self._back_dwell_timer.stop()
        self.update()
        event.accept()

    def dropEvent(self, event: QDropEvent) -> None:
        self._is_drag_over = False
        self._submenu_dwell_timer.stop()
        self._back_dwell_timer.stop()
        dropped_paths = self._extract_local_paths(event)
        if dropped_paths and not self._files:
            self.set_files(dropped_paths)
        active_files = (
            [p.resolve() if p.exists() else p for p in dropped_paths]
            if dropped_paths
            else list(self._files)
        )

        idx = self.hit_test_slice(event.position())
        if 0 <= idx < len(self._operations) and active_files:
            op = self._operations[idx]
            if op.is_submenu:
                self._accept_copy_action(event)
                self.enter_submenu(idx)
                return
            self._accept_copy_action(event)
            self.dismiss()
            self.operation_selected.emit(op, active_files)
            return
        event.ignore()
        self.dismiss()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        idx = self.hit_test_slice(event.position())
        if idx != self._hovered_index:
            self._hovered_index = idx
            self.update()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.RightButton:
            if not self.exit_submenu():
                self.dismiss()
            return
        if not self._allow_click_select or event.button() != Qt.MouseButton.LeftButton:
            return

        if self._active_submenu is not None and self._is_in_center_hub(event.position()):
            self.exit_submenu()
            return

        idx = self.hit_test_slice(event.position())
        if 0 <= idx < len(self._operations) and self._files:
            op = self._operations[idx]
            if op.is_submenu:
                self.enter_submenu(idx)
                return
            files = list(self._files)
            self.dismiss()
            self.operation_selected.emit(op, files)
        else:
            self.dismiss()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape:
            if not self.exit_submenu():
                self.dismiss()

    # ------------------------------------------------------------------
    # QPainter Rendering
    # ------------------------------------------------------------------

    def paintEvent(self, _event: object) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

        scale = max(0.01, min(1.08, self._anim_progress))
        alpha_factor = max(0.0, min(1.0, self._anim_progress))
        center = self._center()

        p.save()
        p.setOpacity(alpha_factor)
        p.translate(center)
        p.scale(scale, scale)
        p.translate(-center)

        self._paint_ring_and_slices(p, center)
        self._paint_center_hub(p, center)
        p.restore()
        p.end()

    def _paint_ring_and_slices(self, p: QPainter, center: QPointF) -> None:
        r_out = float(self._outer_radius)
        r_in = float(self._inner_radius)

        # Continuous minimal-alpha backing inside outer circle prevents hit-test holes between hub and ring
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, 2))
        p.drawEllipse(center, r_out, r_out)

        for step, alpha in ((10, 16), (6, 24), (2, 34)):
            shadow = QColor(self._palette.shadow_color)
            shadow.setAlpha(alpha)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(shadow)
            halo_path = QPainterPath()
            halo_path.addEllipse(center, r_out + step, r_out + step)
            hole_path = QPainterPath()
            hole_path.addEllipse(center, max(4.0, r_in - 2), max(4.0, r_in - 2))
            p.drawPath(halo_path.subtracted(hole_path))

        donut = QPainterPath()
        donut.addEllipse(center, r_out, r_out)
        inner_hole = QPainterPath()
        inner_hole.addEllipse(center, r_in, r_in)
        donut = donut.subtracted(inner_hole)
        p.setBrush(self._palette.ring_bg)
        p.setPen(QPen(self._palette.ring_border, 1.5))
        p.drawPath(donut)

        if not self._operations:
            font = QFont("Segoe UI", 9, QFont.Weight.DemiBold)
            p.setFont(font)
            p.setPen(self._palette.text_secondary)
            p.drawText(
                QRectF(center.x() - r_out, center.y() - 18, r_out * 2, 36),
                Qt.AlignmentFlag.AlignCenter,
                "No supported actions",
            )
            return

        count = len(self._operations)
        span_deg = 360.0 / count
        gap_deg = 2.5 if count > 1 else 0.0

        for idx, op in enumerate(self._operations):
            hovered = idx == self._hovered_index
            slice_r_out = r_out + (8.0 if hovered else -3.0)
            slice_r_in = r_in + (2.0 if hovered else 3.0)

            start_cw = idx * span_deg + gap_deg / 2.0
            sweep_cw = span_deg - gap_deg
            qt_start = 90.0 - start_cw
            qt_sweep = -sweep_cw

            slice_path = self._build_annular_sector(
                center, slice_r_in, slice_r_out, qt_start, qt_sweep
            )

            accent = QColor(op.accent_hex)
            if hovered:
                fill = QColor(accent)
                fill.setAlpha(235)
                border = QColor(255, 255, 255, 210)
            else:
                fill = QColor(self._palette.slice_bg)
                border = QColor(accent)
                border.setAlpha(95)

            p.setBrush(QBrush(fill))
            p.setPen(QPen(border, 1.6 if hovered else 1.0))
            p.drawPath(slice_path)

            mid_cw = start_cw + sweep_cw / 2.0
            mid_rad = math.radians(mid_cw - 90.0)
            label_r = (slice_r_in + slice_r_out) * 0.52
            mx = center.x() + label_r * math.cos(mid_rad)
            my = center.y() + label_r * math.sin(mid_rad)

            icon_color = QColor(255, 255, 255) if hovered else accent
            text_color = QColor(255, 255, 255) if hovered else self._palette.text_primary

            self._draw_vector_icon(p, QPointF(mx, my - 10), op.icon_name, icon_color)

            label_font = QFont("Segoe UI", 8, QFont.Weight.DemiBold)
            p.setFont(label_font)
            p.setPen(text_color)
            display_label = f"{op.label} ▸" if op.is_submenu else op.label
            text_rect = QRectF(mx - 46, my + 2, 92, 24)
            p.drawText(
                text_rect, Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, display_label
            )

    def _paint_center_hub(self, p: QPainter, center: QPointF) -> None:
        hub_r = float(self._inner_radius) - 5.0
        p.setPen(QPen(self._palette.center_badge_border, 1.2))
        p.setBrush(self._palette.center_badge_bg)
        p.drawEllipse(center, hub_r, hub_r)

        hovered_op = (
            self._operations[self._hovered_index]
            if 0 <= self._hovered_index < len(self._operations)
            else None
        )

        title_font = QFont("Segoe UI", 8, QFont.Weight.Bold)
        p.setFont(title_font)
        p.setPen(self._palette.text_primary)
        hub_rect = QRectF(center.x() - hub_r + 4, center.y() - 18, (hub_r - 4) * 2, 20)
        if hovered_op:
            title_text = hovered_op.label
        elif self._active_submenu:
            title_text = f"◂ {self._active_submenu.label}"
        else:
            title_text = self._summary_text
        p.drawText(hub_rect, Qt.AlignmentFlag.AlignCenter, title_text)

        sub_font = QFont("Segoe UI", 7)
        p.setFont(sub_font)
        p.setPen(self._palette.text_secondary)
        sub_rect = QRectF(center.x() - hub_r + 6, center.y() + 1, (hub_r - 6) * 2, 18)
        if hovered_op and hovered_op.is_submenu:
            sub_label = "Hold to open"
        elif hovered_op:
            sub_label = "Drop to run"
        elif self._active_submenu:
            sub_label = "Center = Back"
        else:
            sub_label = "Drag to slice"
        p.drawText(sub_rect, Qt.AlignmentFlag.AlignCenter, sub_label)

    @staticmethod
    def _build_annular_sector(
        center: QPointF,
        r_in: float,
        r_out: float,
        qt_start_deg: float,
        qt_sweep_deg: float,
    ) -> QPainterPath:
        if abs(qt_sweep_deg) >= 359.0:
            outer = QPainterPath()
            outer.addEllipse(center, r_out, r_out)
            inner = QPainterPath()
            inner.addEllipse(center, r_in, r_in)
            return outer.subtracted(inner)

        outer_rect = QRectF(center.x() - r_out, center.y() - r_out, r_out * 2, r_out * 2)
        inner_rect = QRectF(center.x() - r_in, center.y() - r_in, r_in * 2, r_in * 2)

        end_rad = math.radians(qt_start_deg + qt_sweep_deg)
        inner_end_x = center.x() + r_in * math.cos(end_rad)
        inner_end_y = center.y() - r_in * math.sin(end_rad)

        path = QPainterPath()
        path.arcMoveTo(outer_rect, qt_start_deg)
        path.arcTo(outer_rect, qt_start_deg, qt_sweep_deg)
        path.lineTo(inner_end_x, inner_end_y)
        path.arcTo(inner_rect, qt_start_deg + qt_sweep_deg, -qt_sweep_deg)
        path.closeSubpath()
        return path

    @staticmethod
    def _draw_vector_icon(p: QPainter, pos: QPointF, icon_name: str, color: QColor) -> None:
        p.save()
        pen = QPen(color, 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)

        cx, cy = pos.x(), pos.y()
        if icon_name == "merge":
            p.drawLine(QPointF(cx - 7, cy - 5), QPointF(cx - 1, cy))
            p.drawLine(QPointF(cx - 7, cy + 5), QPointF(cx - 1, cy))
            p.drawLine(QPointF(cx - 1, cy), QPointF(cx + 8, cy))
            p.drawLine(QPointF(cx + 4, cy - 4), QPointF(cx + 8, cy))
            p.drawLine(QPointF(cx + 4, cy + 4), QPointF(cx + 8, cy))
        elif icon_name == "split":
            p.drawLine(QPointF(cx - 8, cy), QPointF(cx - 1, cy))
            p.drawLine(QPointF(cx - 1, cy), QPointF(cx + 7, cy - 5))
            p.drawLine(QPointF(cx - 1, cy), QPointF(cx + 7, cy + 5))
            p.drawRect(QRectF(cx + 3, cy - 7, 5, 4))
            p.drawRect(QRectF(cx + 3, cy + 3, 5, 4))
        elif icon_name == "image":
            p.drawRoundedRect(QRectF(cx - 8, cy - 7, 16, 14), 2.5, 2.5)
            p.drawEllipse(QPointF(cx - 3.5, cy - 2.5), 1.8, 1.8)
            p.drawLine(QPointF(cx - 6, cy + 5), QPointF(cx - 1, cy))
            p.drawLine(QPointF(cx - 1, cy), QPointF(cx + 2, cy + 3))
            p.drawLine(QPointF(cx + 2, cy + 3), QPointF(cx + 6, cy - 1))
        elif icon_name in ("lock", "unlock"):
            p.drawRoundedRect(QRectF(cx - 6, cy - 1, 12, 9), 2.0, 2.0)
            if icon_name == "lock":
                p.drawArc(QRectF(cx - 4, cy - 8, 8, 10), 0, 180 * 16)
            else:
                p.drawArc(QRectF(cx - 2, cy - 9, 8, 10), 0, 150 * 16)
        elif icon_name == "rotate":
            p.drawArc(QRectF(cx - 7, cy - 7, 14, 14), 30 * 16, 270 * 16)
            p.drawLine(QPointF(cx + 4, cy - 7), QPointF(cx + 7, cy - 3))
            p.drawLine(QPointF(cx + 7, cy - 3), QPointF(cx + 2, cy - 2))
        elif icon_name == "compress":
            p.drawLine(QPointF(cx - 7, cy), QPointF(cx - 2, cy))
            p.drawLine(QPointF(cx + 7, cy), QPointF(cx + 2, cy))
            p.drawLine(QPointF(cx, cy - 7), QPointF(cx, cy - 2))
            p.drawLine(QPointF(cx, cy + 7), QPointF(cx, cy + 2))
        elif icon_name in ("resize", "crop"):
            p.drawRect(QRectF(cx - 7, cy - 6, 14, 12))
            p.drawLine(QPointF(cx - 4, cy + 3), QPointF(cx + 4, cy - 3))
        elif icon_name == "table":
            p.drawRoundedRect(QRectF(cx - 8, cy - 6, 16, 12), 1.5, 1.5)
            p.drawLine(QPointF(cx - 8, cy - 1), QPointF(cx + 8, cy - 1))
            p.drawLine(QPointF(cx - 1, cy - 6), QPointF(cx - 1, cy + 6))
        elif icon_name == "submenu":
            p.drawEllipse(QPointF(cx - 5, cy), 1.6, 1.6)
            p.drawEllipse(QPointF(cx, cy), 1.6, 1.6)
            p.drawEllipse(QPointF(cx + 5, cy), 1.6, 1.6)
        else:
            p.drawRoundedRect(QRectF(cx - 6.5, cy - 8, 13, 16), 2.0, 2.0)
            p.drawLine(QPointF(cx - 3.5, cy - 2), QPointF(cx + 3.5, cy - 2))
            p.drawLine(QPointF(cx - 3.5, cy + 2), QPointF(cx + 3.5, cy + 2))
            p.drawLine(QPointF(cx - 3.5, cy + 5), QPointF(cx + 1.0, cy + 5))

        p.restore()
