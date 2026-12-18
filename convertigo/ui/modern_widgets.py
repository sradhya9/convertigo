"""Reusable modern glassmorphic popup components matching Convertigo's radial menu."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QEasingCurve, QPoint, QRectF, Qt, QVariantAnimation, Signal
from PySide6.QtGui import (
    QColor,
    QCursor,
    QGuiApplication,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
)
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from convertigo.ui.theme import ThemePalette, adjust_hex_color, resolve_palette


def build_modern_stylesheet(pal: ThemePalette, accent_hex: str | None = None) -> str:
    """Generate unified QSS styling matching the radial ring's palette."""
    accent = accent_hex or pal.accent_hex
    accent_hover = adjust_hex_color(accent, 1.12)
    return f"""
    QDialog, QWidget#ThemedRoot {{
        background-color: {pal.window_bg_hex};
        color: {pal.text_hex};
        font-family: "Segoe UI";
        font-size: 9.5pt;
    }}
    QWidget#CardSurface {{
        background-color: transparent;
        color: {pal.text_hex};
        font-family: "Segoe UI";
        font-size: 9.5pt;
    }}
    QGroupBox {{
        background-color: {pal.surface_subtle_hex};
        border: 1px solid {pal.border_hex};
        border-radius: 12px;
        margin-top: 14px;
        padding: 14px 12px 12px 12px;
        font-weight: 600;
    }}
    QGroupBox::title {{
        subcontrol-origin: margin;
        left: 12px;
        padding: 0 6px;
        color: {pal.text_hex};
    }}
    QLabel {{
        color: {pal.text_hex};
        background: transparent;
    }}
    QLabel[muted="true"] {{
        color: {pal.muted_text_hex};
    }}
    QLabel[badge="true"] {{
        background-color: {pal.surface_subtle_hex};
        color: {pal.muted_text_hex};
        border: 1px solid {pal.border_hex};
        border-radius: 9px;
        padding: 2px 8px;
        font-size: 8.5pt;
        font-weight: 600;
    }}
    QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {{
        background-color: {pal.input_bg_hex};
        color: {pal.text_hex};
        border: 1px solid {pal.border_hex};
        border-radius: 9px;
        padding: 7px 10px;
        min-height: 18px;
    }}
    QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {{
        border: 1.5px solid {accent};
    }}
    QComboBox::drop-down {{
        border: none;
        width: 24px;
    }}
    QComboBox QAbstractItemView {{
        background-color: {pal.card_bg_hex};
        color: {pal.text_hex};
        border: 1px solid {pal.border_hex};
        selection-background-color: {accent};
        selection-color: #FFFFFF;
    }}
    QTableWidget {{
        background-color: {pal.input_bg_hex};
        color: {pal.text_hex};
        border: 1px solid {pal.border_hex};
        border-radius: 10px;
        gridline-color: {pal.border_hex};
    }}
    QHeaderView::section {{
        background-color: {pal.surface_subtle_hex};
        color: {pal.muted_text_hex};
        border: none;
        border-bottom: 1px solid {pal.border_hex};
        padding: 7px 8px;
        font-weight: 600;
    }}
    QPushButton {{
        background-color: {pal.surface_subtle_hex};
        color: {pal.text_hex};
        border: 1px solid {pal.border_hex};
        border-radius: 9px;
        padding: 7px 14px;
        font-weight: 600;
    }}
    QPushButton:hover {{
        background-color: {pal.hover_bg_hex};
        border-color: {accent};
    }}
    QPushButton:disabled {{
        opacity: 0.5;
    }}
    QPushButton[primary="true"] {{
        background-color: {accent};
        color: #FFFFFF;
        border: none;
        font-weight: 700;
    }}
    QPushButton[primary="true"]:hover {{
        background-color: {accent_hover};
    }}
    QPushButton[pill="true"] {{
        background-color: {pal.surface_subtle_hex};
        color: {pal.text_hex};
        border: 1px solid {pal.border_hex};
        border-radius: 10px;
        padding: 7px 12px;
        font-weight: 600;
    }}
    QPushButton[pill="true"]:hover {{
        background-color: {pal.hover_bg_hex};
        border-color: {accent};
    }}
    QPushButton[pill="true"]:checked {{
        background-color: {accent};
        color: #FFFFFF;
        border: 1px solid {accent};
    }}
    QPushButton[iconClose="true"] {{
        background-color: transparent;
        color: {pal.muted_text_hex};
        border: none;
        border-radius: 12px;
        padding: 2px;
        font-size: 11pt;
        font-weight: 700;
    }}
    QPushButton[iconClose="true"]:hover {{
        background-color: {pal.hover_bg_hex};
        color: {pal.text_hex};
    }}
    QSlider::groove:horizontal {{
        height: 6px;
        background: {pal.surface_subtle_hex};
        border-radius: 3px;
    }}
    QSlider::handle:horizontal {{
        background: {accent};
        width: 16px;
        height: 16px;
        margin: -5px 0;
        border-radius: 8px;
    }}
    QProgressBar {{
        background-color: {pal.surface_subtle_hex};
        border: none;
        border-radius: 4px;
        height: 8px;
        text-align: center;
    }}
    QProgressBar::chunk {{
        background-color: {accent};
        border-radius: 4px;
    }}
    QCheckBox, QRadioButton {{
        spacing: 8px;
        color: {pal.text_hex};
    }}
    """


class FloatingCardDialog(QDialog):
    """Frameless translucent rounded popup dialog matching RadialMenu's aesthetic."""

    def __init__(
        self,
        title: str,
        subtitle: str = "",
        accent_hex: str | None = None,
        theme_mode: str = "system",
        near_cursor: bool = True,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._palette = resolve_palette(theme_mode)
        self._accent_hex = accent_hex or self._palette.accent_hex
        self._near_cursor = near_cursor
        self._drag_offset: QPoint | None = None
        self._fade_anim: QVariantAnimation | None = None
        self._positioned = False

        self.setWindowTitle(title)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Dialog
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setMinimumWidth(380)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 14, 14, 14)

        self.card = QWidget(self)
        self.card.setObjectName("CardSurface")
        self.card.setStyleSheet(build_modern_stylesheet(self._palette, self._accent_hex))
        outer.addWidget(self.card)

        self.card_layout = QVBoxLayout(self.card)
        self.card_layout.setContentsMargins(18, 16, 18, 16)
        self.card_layout.setSpacing(12)

        # Header with colored accent dot + title + optional subtitle pill + close button
        header_row = QHBoxLayout()
        header_row.setSpacing(10)

        accent_dot = QLabel()
        accent_dot.setFixedSize(10, 10)
        accent_dot.setStyleSheet(
            f"background-color: {self._accent_hex}; border-radius: 5px;"
        )
        header_row.addWidget(accent_dot)

        title_col = QVBoxLayout()
        title_col.setSpacing(1)
        self.title_label = QLabel(title)
        self.title_label.setStyleSheet("font-size: 11pt; font-weight: 700;")
        title_col.addWidget(self.title_label)
        if subtitle:
            self.subtitle_label = QLabel(subtitle)
            self.subtitle_label.setProperty("muted", True)
            self.subtitle_label.setStyleSheet("font-size: 8.5pt;")
            title_col.addWidget(self.subtitle_label)
        header_row.addLayout(title_col, 1)

        close_btn = QPushButton("✕")
        close_btn.setProperty("iconClose", True)
        close_btn.setFixedSize(26, 26)
        close_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        close_btn.setToolTip("Close (Esc)")
        close_btn.clicked.connect(self.reject)
        header_row.addWidget(close_btn, 0, Qt.AlignmentFlag.AlignTop)

        self.card_layout.addLayout(header_row)

        self.body_layout = QVBoxLayout()
        self.body_layout.setSpacing(10)
        self.card_layout.addLayout(self.body_layout)

        self.footer_layout = QHBoxLayout()
        self.footer_layout.setSpacing(8)
        self.card_layout.addLayout(self.footer_layout)

    def add_action_buttons(self, primary_label: str = "Run", cancel_label: str = "Cancel") -> tuple[QPushButton, QPushButton]:
        cancel_btn = QPushButton(cancel_label)
        cancel_btn.clicked.connect(self.reject)
        run_btn = QPushButton(primary_label)
        run_btn.setProperty("primary", True)
        run_btn.setDefault(True)
        run_btn.clicked.connect(self.accept)
        self.footer_layout.addStretch(1)
        self.footer_layout.addWidget(cancel_btn)
        self.footer_layout.addWidget(run_btn)
        return run_btn, cancel_btn

    def showEvent(self, event: object) -> None:
        super().showEvent(event)  # type: ignore[arg-type]
        if not self._positioned:
            self._positioned = True
            self.adjustSize()
            self._position_smartly()
        self._start_fade_in()

    def _position_smartly(self) -> None:
        if self._near_cursor:
            cursor = QCursor.pos()
            screen = QGuiApplication.screenAt(cursor) or QGuiApplication.primaryScreen()
            x = cursor.x() - self.width() // 2
            y = cursor.y() - self.height() // 2
        else:
            screen = QGuiApplication.primaryScreen()
            if screen is None:
                return
            avail = screen.availableGeometry()
            x = avail.center().x() - self.width() // 2
            y = avail.center().y() - self.height() // 2

        if screen is not None:
            avail = screen.availableGeometry()
            x = max(avail.left() + 10, min(x, avail.right() - self.width() - 10))
            y = max(avail.top() + 10, min(y, avail.bottom() - self.height() - 10))
        self.move(x, y)

    def _start_fade_in(self) -> None:
        self.setWindowOpacity(0.15)
        self._fade_anim = QVariantAnimation(self)
        self._fade_anim.setDuration(140)
        self._fade_anim.setStartValue(0.15)
        self._fade_anim.setEndValue(1.0)
        self._fade_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._fade_anim.valueChanged.connect(lambda v: self.setWindowOpacity(float(v)))
        self._fade_anim.start()

    def paintEvent(self, _event: object) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(10, 10, -10, -10)

        # Soft outer shadow matching RadialMenu
        for spread, alpha in ((8, 18), (5, 28), (2, 42)):
            shadow = QColor(self._palette.shadow_color)
            shadow.setAlpha(alpha)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(shadow)
            p.drawRoundedRect(rect.adjusted(-spread, -spread + 2, spread, spread + 2), 18 + spread * 0.4, 18 + spread * 0.4)

        path = QPainterPath()
        path.addRoundedRect(rect, 16, 16)
        p.setBrush(self._palette.ring_bg)
        p.setPen(QPen(self._palette.ring_border, 1.4))
        p.drawPath(path)
        p.end()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and event.position().y() < 64:
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._drag_offset is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        self._drag_offset = None
        super().mouseReleaseEvent(event)


class PillSelector(QWidget):
    """Horizontal segmented pill selector replacing clunky dropdowns for 2-4 choices."""

    changed = Signal(object)  # emits selected option data

    def __init__(
        self,
        options: list[tuple[str, Any]],
        default_index: int = 0,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._buttons: list[tuple[QPushButton, Any]] = []
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        for idx, (label, value) in enumerate(options):
            btn = QPushButton(label)
            btn.setCheckable(True)
            btn.setProperty("pill", True)
            btn.setChecked(idx == default_index)
            btn.clicked.connect(lambda _checked=False, i=idx: self._select(i))
            layout.addWidget(btn)
            self._buttons.append((btn, value))

    def _select(self, index: int) -> None:
        for i, (btn, _) in enumerate(self._buttons):
            btn.setChecked(i == index)
        self.changed.emit(self._buttons[index][1])

    def current_value(self) -> Any:
        for btn, val in self._buttons:
            if btn.isChecked():
                return val
        return self._buttons[0][1] if self._buttons else None

    def set_value(self, value: Any) -> None:
        for btn, val in self._buttons:
            btn.setChecked(val == value)


class PasswordField(QWidget):
    """Password input with inline visibility toggle button."""

    textChanged = Signal(str)

    def __init__(self, placeholder: str = "Enter password", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)

        self.edit = QLineEdit()
        self.edit.setPlaceholderText(placeholder)
        self.edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.edit.textChanged.connect(self.textChanged.emit)

        self.toggle_btn = QPushButton("Show")
        self.toggle_btn.setCheckable(True)
        self.toggle_btn.setProperty("pill", True)
        self.toggle_btn.setFixedWidth(60)
        self.toggle_btn.toggled.connect(self._on_toggle)

        row.addWidget(self.edit, 1)
        row.addWidget(self.toggle_btn)

    def _on_toggle(self, visible: bool) -> None:
        self.edit.setEchoMode(QLineEdit.EchoMode.Normal if visible else QLineEdit.EchoMode.Password)
        self.toggle_btn.setText("Hide" if visible else "Show")

    def text(self) -> str:
        return self.edit.text()
