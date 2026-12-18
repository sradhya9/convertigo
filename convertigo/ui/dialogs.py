"""Modern glassmorphic popups, progress card, Settings, and History dialogs matching RadialMenu."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QRadioButton,
    QSlider,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)
from pypdf import PdfReader

from convertigo.config.constants import OperationSpec
from convertigo.config.settings import AppPreferences, HistoryStore, PreferencesManager
from convertigo.core.dependency_checker import check_dependencies
from convertigo.ui.modern_widgets import (
    FloatingCardDialog,
    PasswordField,
    PillSelector,
    build_modern_stylesheet,
)
from convertigo.ui.theme import resolve_palette
from convertigo.windows.win32_utils import (
    is_autostart_enabled,
    reveal_in_explorer,
    set_autostart_enabled,
)


def apply_dialog_theme(widget: QWidget, theme_mode: str, accent_hex: str | None = None) -> None:
    """Apply clean modern light or dark stylesheet matching the active theme."""
    pal = resolve_palette(theme_mode)
    widget.setStyleSheet(build_modern_stylesheet(pal, accent_hex))


def _file_context_subtitle(files: list[Path]) -> str:
    if not files:
        return ""
    if len(files) == 1:
        return files[0].name
    return f"{files[0].name} +{len(files) - 1} more ({len(files)} files)"


def _get_pdf_page_count(pdf_path: Path) -> int | None:
    try:
        return len(PdfReader(str(pdf_path)).pages)
    except Exception:
        return None


class ConversionProgressWidget(QWidget):
    """Floating bottom-right glassmorphic conversion progress card with cancel button."""

    cancel_requested = Signal()

    def __init__(self, theme_mode: str = "system", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._palette = resolve_palette(theme_mode)
        self._accent_hex = self._palette.accent_hex

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFixedWidth(360)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 12, 12, 12)

        self.card = QWidget(self)
        self.card.setObjectName("CardSurface")
        self.card.setStyleSheet(build_modern_stylesheet(self._palette, self._accent_hex))
        outer.addWidget(self.card)

        layout = QVBoxLayout(self.card)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(8)

        top_row = QHBoxLayout()
        top_row.setSpacing(8)

        self.dot = QLabel()
        self.dot.setFixedSize(9, 9)
        self.dot.setStyleSheet(f"background-color: {self._accent_hex}; border-radius: 4px;")
        top_row.addWidget(self.dot)

        self.title_label = QLabel("Converting...")
        self.title_label.setStyleSheet("font-weight: 700; font-size: 10pt;")
        top_row.addWidget(self.title_label, 1)

        self.percent_badge = QLabel("0%")
        self.percent_badge.setProperty("badge", True)
        top_row.addWidget(self.percent_badge)

        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.setProperty("pill", True)
        self.cancel_btn.setFixedHeight(28)
        self.cancel_btn.clicked.connect(self.cancel_requested.emit)
        top_row.addWidget(self.cancel_btn)
        layout.addLayout(top_row)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setTextVisible(False)
        layout.addWidget(self.progress_bar)

        self.status_label = QLabel("Starting...")
        self.status_label.setProperty("muted", True)
        self.status_label.setStyleSheet("font-size: 8.5pt;")
        layout.addWidget(self.status_label)

    def start(self, title: str, theme_mode: str = "system", accent_hex: str | None = None) -> None:
        self._palette = resolve_palette(theme_mode)
        self._accent_hex = accent_hex or self._palette.accent_hex
        self.card.setStyleSheet(build_modern_stylesheet(self._palette, self._accent_hex))
        self.dot.setStyleSheet(f"background-color: {self._accent_hex}; border-radius: 4px;")
        self.title_label.setText(title)
        self.progress_bar.setValue(0)
        self.percent_badge.setText("0%")
        self.status_label.setText("Preparing...")
        self.cancel_btn.setEnabled(True)

        screen = QGuiApplication.primaryScreen()
        if screen is not None:
            avail = screen.availableGeometry()
            self.adjustSize()
            self.move(avail.right() - self.width() - 18, avail.bottom() - self.height() - 18)
        self.show()
        self.raise_()

    def update_progress(self, percent: int, status_text: str) -> None:
        self.progress_bar.setValue(percent)
        self.percent_badge.setText(f"{percent}%")
        self.status_label.setText(status_text)

    def paintEvent(self, _event: object) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(9, 9, -9, -9)
        for spread, alpha in ((7, 16), (4, 24), (1, 36)):
            shadow = QColor(self._palette.shadow_color)
            shadow.setAlpha(alpha)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(shadow)
            p.drawRoundedRect(rect.adjusted(-spread, -spread + 2, spread, spread + 2), 16, 16)
        path = QPainterPath()
        path.addRoundedRect(rect, 14, 14)
        p.setBrush(self._palette.ring_bg)
        p.setPen(QPen(self._palette.ring_border, 1.3))
        p.drawPath(path)
        p.end()


class SplitPdfDialog(FloatingCardDialog):
    """Modern floating Split PDF configuration card."""

    def __init__(
        self,
        file_count: int,
        theme_mode: str = "system",
        files: list[Path] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        subtitle = _file_context_subtitle(files or []) or (
            f"{file_count} PDF file{'s' if file_count != 1 else ''}"
        )
        super().__init__(
            title="Split PDF",
            subtitle=subtitle,
            accent_hex="#FB8C00",
            theme_mode=theme_mode,
            near_cursor=True,
            parent=parent,
        )

        self.mode_pills = PillSelector(
            [("Split every page", "all_pages"), ("Extract page range", "extract_range")],
            default_index=0,
        )
        self.body_layout.addWidget(self.mode_pills)

        # Keep radio attributes for seamless API compatibility
        self.radio_all = QRadioButton()
        self.radio_all.setChecked(True)
        self.radio_all.hide()
        self.radio_range = QRadioButton()
        self.radio_range.hide()

        self.range_container = QWidget()
        rc_layout = QVBoxLayout(self.range_container)
        rc_layout.setContentsMargins(0, 2, 0, 0)
        rc_layout.setSpacing(6)
        hint = QLabel("Pages or ranges (1-based):")
        hint.setProperty("muted", True)
        self.range_input = QLineEdit()
        self.range_input.setPlaceholderText("e.g. 1-3, 5")
        rc_layout.addWidget(hint)
        rc_layout.addWidget(self.range_input)
        self.range_container.setVisible(False)
        self.body_layout.addWidget(self.range_container)

        def on_mode_change(val: object) -> None:
            is_range = val == "extract_range"
            self.radio_all.setChecked(not is_range)
            self.radio_range.setChecked(is_range)
            self.range_container.setVisible(is_range)
            if is_range:
                self.range_input.setFocus()
            self.adjustSize()

        self.mode_pills.changed.connect(on_mode_change)
        self.add_action_buttons("Split PDF")

    def get_options(self) -> dict[str, str]:
        if self.radio_range.isChecked() and self.range_input.text().strip():
            return {
                "split_mode": "extract_range",
                "page_range": self.range_input.text().strip(),
            }
        return {"split_mode": "all_pages", "page_range": ""}


def _make_section_label(text: str) -> QLabel:
    lbl = QLabel(text)
    lbl.setProperty("muted", True)
    lbl.setStyleSheet("font-size: 8.5pt; font-weight: 600;")
    return lbl


def prompt_operation_options(
    op: OperationSpec,
    files: list[Path],
    theme_mode: str = "system",
) -> dict[str, Any] | None:
    """Show sleek floating configuration card matching RadialMenu only when user input is needed."""
    if not op.requires_config:
        return {}

    subtitle = _file_context_subtitle(files)

    if op.id == "pdf_split":
        dlg = SplitPdfDialog(len(files), theme_mode=theme_mode, files=files)
        return dlg.get_options() if dlg.exec() == QDialog.DialogCode.Accepted else None

    if op.id == "pdf_compress":
        dlg = FloatingCardDialog("Compress PDF", subtitle, op.accent_hex, theme_mode)
        dlg.body_layout.addWidget(_make_section_label("Compression level"))
        pills = PillSelector(
            [("Low", "low"), ("Medium", "medium"), ("High", "high")],
            default_index=1,
        )
        desc_map = {
            "low": "Light optimization — preserves maximum image fidelity.",
            "medium": "Balanced — downsamples >150 DPI images cleanly.",
            "high": "Maximum reduction — aggressive 85 DPI compression.",
        }
        desc_lbl = QLabel(desc_map["medium"])
        desc_lbl.setProperty("muted", True)
        desc_lbl.setWordWrap(True)
        pills.changed.connect(lambda v: desc_lbl.setText(desc_map.get(str(v), "")))
        dlg.body_layout.addWidget(pills)
        dlg.body_layout.addWidget(desc_lbl)
        dlg.add_action_buttons("Compress")
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return None
        return {"compression_level": str(pills.current_value())}

    if op.id in ("pdf_to_images", "slides_to_images"):
        dlg = FloatingCardDialog(op.label, subtitle, op.accent_hex, theme_mode)
        dlg.body_layout.addWidget(_make_section_label("Image format"))
        fmt_pills = PillSelector([("PNG (Lossless)", "PNG"), ("JPG (Compact)", "JPG")], default_index=0)
        dlg.body_layout.addWidget(fmt_pills)

        dlg.body_layout.addWidget(_make_section_label("Resolution"))
        dpi_pills = PillSelector([("100 DPI", 100), ("150 DPI", 150), ("220 DPI", 220)], default_index=1)
        dlg.body_layout.addWidget(dpi_pills)
        dlg.add_action_buttons("Export Images")
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return None
        return {"image_format": str(fmt_pills.current_value()), "dpi": int(dpi_pills.current_value())}

    if op.id == "pdf_ocr":
        dlg = FloatingCardDialog("OCR PDF", subtitle, op.accent_hex, theme_mode)
        dlg.body_layout.addWidget(_make_section_label("Output format"))
        out_pills = PillSelector(
            [("Searchable PDF", "searchable_pdf"), ("Plain Text (.txt)", "txt")],
            default_index=0,
        )
        dlg.body_layout.addWidget(out_pills)
        dlg.body_layout.addWidget(_make_section_label("Tesseract language code"))
        lang_edit = QLineEdit("eng")
        lang_edit.setPlaceholderText("e.g. eng, fra, deu")
        dlg.body_layout.addWidget(lang_edit)
        dlg.add_action_buttons("Run OCR")
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return None
        return {"ocr_output": str(out_pills.current_value()), "ocr_lang": lang_edit.text().strip() or "eng"}

    if op.id == "pdf_rotate":
        dlg = FloatingCardDialog("Rotate Pages", subtitle, op.accent_hex, theme_mode)
        dlg.body_layout.addWidget(_make_section_label("Rotation angle"))
        angle_pills = PillSelector(
            [("↻ 90° CW", 90), ("↻ 180°", 180), ("↺ 270° CCW", 270)],
            default_index=0,
        )
        dlg.body_layout.addWidget(angle_pills)
        dlg.body_layout.addWidget(_make_section_label("Pages (leave blank for all)"))
        range_edit = QLineEdit()
        range_edit.setPlaceholderText("All pages (or e.g. 1-3, 5)")
        dlg.body_layout.addWidget(range_edit)
        dlg.add_action_buttons("Rotate")
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return None
        return {"angle": int(angle_pills.current_value()), "page_range": range_edit.text().strip()}

    if op.id == "pdf_reorder":
        total = _get_pdf_page_count(files[0]) if files else None
        badge_info = f"{subtitle} • {total} pages" if total else subtitle
        dlg = FloatingCardDialog("Reorder Pages", badge_info, op.accent_hex, theme_mode)
        dlg.body_layout.addWidget(_make_section_label("New 1-based page order"))
        default_order = "reverse" if not total else ", ".join(str(i) for i in range(total, 0, -1))
        order_edit = QLineEdit(default_order)
        order_edit.setPlaceholderText("e.g. 3, 1, 2 or reverse")
        dlg.body_layout.addWidget(order_edit)

        preset_row = QHBoxLayout()
        rev_btn = QPushButton("Reverse Order")
        rev_btn.setProperty("pill", True)
        rev_btn.clicked.connect(lambda: order_edit.setText(default_order))
        preset_row.addWidget(rev_btn)
        preset_row.addStretch(1)
        dlg.body_layout.addLayout(preset_row)

        dlg.add_action_buttons("Apply Order")
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return None
        return {"order_expr": order_edit.text().strip()}

    if op.id in ("pdf_remove_pages", "pdf_extract_pages"):
        total = _get_pdf_page_count(files[0]) if files else None
        badge_info = f"{subtitle} • {total} pages" if total else subtitle
        dlg = FloatingCardDialog(op.label, badge_info, op.accent_hex, theme_mode)
        dlg.body_layout.addWidget(_make_section_label("Pages or ranges (1-based)"))
        range_edit = QLineEdit("1")
        range_edit.setPlaceholderText("e.g. 1-3, 5")
        dlg.body_layout.addWidget(range_edit)

        if total and total >= 2:
            presets = QHBoxLayout()
            for lbl, val in (
                ("First", "1"),
                ("Last", str(total)),
                ("Odd", ", ".join(str(i) for i in range(1, total + 1, 2))),
                ("Even", ", ".join(str(i) for i in range(2, total + 1, 2))),
            ):
                b = QPushButton(lbl)
                b.setProperty("pill", True)
                b.clicked.connect(lambda _c=False, v=val: range_edit.setText(v))
                presets.addWidget(b)
            dlg.body_layout.addLayout(presets)

        run_btn, _ = dlg.add_action_buttons(op.label)
        range_edit.textChanged.connect(lambda txt: run_btn.setEnabled(bool(txt.strip())))
        range_edit.setFocus()
        range_edit.selectAll()
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return None
        return {"page_range": range_edit.text().strip()}

    if op.id == "pdf_watermark":
        dlg = FloatingCardDialog("Add Watermark", subtitle, op.accent_hex, theme_mode)
        dlg.body_layout.addWidget(_make_section_label("Watermark text"))
        text_edit = QLineEdit("CONFIDENTIAL")
        dlg.body_layout.addWidget(text_edit)

        dlg.body_layout.addWidget(_make_section_label("Opacity"))
        op_row = QHBoxLayout()
        op_slider = QSlider(Qt.Orientation.Horizontal)
        op_slider.setRange(10, 85)
        op_slider.setValue(25)
        op_badge = QLabel("25%")
        op_badge.setProperty("badge", True)
        op_slider.valueChanged.connect(lambda v: op_badge.setText(f"{v}%"))
        op_row.addWidget(op_slider, 1)
        op_row.addWidget(op_badge)
        dlg.body_layout.addLayout(op_row)

        dlg.body_layout.addWidget(_make_section_label("Orientation"))
        ang_pills = PillSelector([("Diagonal 45°", 45), ("Horizontal 0°", 0)], default_index=0)
        dlg.body_layout.addWidget(ang_pills)

        run_btn, _ = dlg.add_action_buttons("Apply Watermark")
        text_edit.textChanged.connect(lambda txt: run_btn.setEnabled(bool(txt.strip())))
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return None
        return {
            "watermark_text": text_edit.text().strip(),
            "opacity": op_slider.value() / 100.0,
            "angle": int(ang_pills.current_value()),
        }

    if op.id == "pdf_page_numbers":
        dlg = FloatingCardDialog("Add Page Numbers", subtitle, op.accent_hex, theme_mode)
        dlg.body_layout.addWidget(_make_section_label("Position"))
        pos_pills = PillSelector(
            [("Bottom Center", "bottom_center"), ("Bottom Right", "bottom_right"), ("Top Right", "top_right")],
            default_index=0,
        )
        dlg.body_layout.addWidget(pos_pills)

        dlg.body_layout.addWidget(_make_section_label("Format"))
        fmt_pills = PillSelector([("1 / N", "1 / N"), ("1", "1"), ("Page 1", "Page 1")], default_index=0)
        dlg.body_layout.addWidget(fmt_pills)

        start_row = QHBoxLayout()
        start_row.addWidget(_make_section_label("Start numbering at:"))
        start_spin = QSpinBox()
        start_spin.setRange(1, 9999)
        start_spin.setValue(1)
        start_row.addWidget(start_spin)
        start_row.addStretch(1)
        dlg.body_layout.addLayout(start_row)

        dlg.add_action_buttons("Add Numbers")
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return None
        return {
            "position": str(pos_pills.current_value()),
            "format_style": str(fmt_pills.current_value()),
            "start_number": start_spin.value(),
        }

    if op.id == "pdf_protect":
        dlg = FloatingCardDialog("Protect PDF", subtitle, op.accent_hex, theme_mode)
        dlg.body_layout.addWidget(_make_section_label("New password (AES-256)"))
        pw1 = PasswordField("Enter password")
        pw2 = PasswordField("Confirm password")
        dlg.body_layout.addWidget(pw1)
        dlg.body_layout.addWidget(pw2)

        status_lbl = QLabel("Enter and confirm a password")
        status_lbl.setProperty("muted", True)
        dlg.body_layout.addWidget(status_lbl)

        run_btn, _ = dlg.add_action_buttons("Protect PDF")
        run_btn.setEnabled(False)

        def validate_pws(_txt: str = "") -> None:
            p1, p2 = pw1.text(), pw2.text()
            if not p1:
                status_lbl.setText("Enter a password")
                status_lbl.setStyleSheet("")
                run_btn.setEnabled(False)
            elif p1 != p2:
                status_lbl.setText("Passwords do not match")
                status_lbl.setStyleSheet("color: #EF4444; font-weight: 600;")
                run_btn.setEnabled(False)
            else:
                status_lbl.setText("Passwords match")
                status_lbl.setStyleSheet("color: #10B981; font-weight: 600;")
                run_btn.setEnabled(True)

        pw1.textChanged.connect(validate_pws)
        pw2.textChanged.connect(validate_pws)
        pw1.edit.setFocus()
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return None
        return {"user_password": pw1.text()}

    if op.id == "pdf_unlock":
        dlg = FloatingCardDialog("Unlock PDF", subtitle, op.accent_hex, theme_mode)
        dlg.body_layout.addWidget(_make_section_label("Current PDF password"))
        pw = PasswordField("Enter existing password")
        dlg.body_layout.addWidget(pw)
        run_btn, _ = dlg.add_action_buttons("Unlock PDF")
        run_btn.setEnabled(False)
        pw.textChanged.connect(lambda txt: run_btn.setEnabled(bool(txt)))
        pw.edit.setFocus()
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return None
        return {"password": pw.text()}

    if op.id == "image_compress":
        dlg = FloatingCardDialog("Compress Image(s)", subtitle, op.accent_hex, theme_mode)
        dlg.body_layout.addWidget(_make_section_label("Compression quality"))
        row = QHBoxLayout()
        slider = QSlider(Qt.Orientation.Horizontal)
        slider.setRange(15, 95)
        slider.setValue(65)
        val_badge = QLabel("65%")
        val_badge.setProperty("badge", True)
        slider.valueChanged.connect(lambda v: val_badge.setText(f"{v}%"))
        row.addWidget(slider, 1)
        row.addWidget(val_badge)
        dlg.body_layout.addLayout(row)

        presets = QHBoxLayout()
        for lbl, qval in (("Web 55%", 55), ("Balanced 75%", 75), ("High 90%", 90)):
            b = QPushButton(lbl)
            b.setProperty("pill", True)
            b.clicked.connect(lambda _c=False, v=qval: slider.setValue(v))
            presets.addWidget(b)
        dlg.body_layout.addLayout(presets)

        dlg.add_action_buttons("Compress")
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return None
        return {"quality": slider.value()}

    if op.id == "image_resize":
        dlg = FloatingCardDialog("Resize Image(s)", subtitle, op.accent_hex, theme_mode)
        mode_pills = PillSelector(
            [("By Percentage", "percent"), ("By Pixels", "dimensions")],
            default_index=0,
        )
        dlg.body_layout.addWidget(mode_pills)

        # Percentage panel
        pct_panel = QWidget()
        pct_layout = QVBoxLayout(pct_panel)
        pct_layout.setContentsMargins(0, 0, 0, 0)
        pct_layout.setSpacing(6)
        pct_spin = QSpinBox()
        pct_spin.setRange(5, 400)
        pct_spin.setValue(50)
        pct_spin.setSuffix(" %")
        pct_layout.addWidget(pct_spin)
        pct_presets = QHBoxLayout()
        for val in (25, 50, 75, 150, 200):
            b = QPushButton(f"{val}%")
            b.setProperty("pill", True)
            b.clicked.connect(lambda _c=False, v=val: pct_spin.setValue(v))
            pct_presets.addWidget(b)
        pct_layout.addLayout(pct_presets)
        dlg.body_layout.addWidget(pct_panel)

        # Dimensions panel
        dim_panel = QWidget()
        dim_form = QFormLayout(dim_panel)
        dim_form.setContentsMargins(0, 0, 0, 0)
        w_spin = QSpinBox()
        w_spin.setRange(0, 10000)
        w_spin.setValue(1280)
        w_spin.setSpecialValueText("Auto")
        h_spin = QSpinBox()
        h_spin.setRange(0, 10000)
        h_spin.setValue(0)
        h_spin.setSpecialValueText("Auto")
        aspect_cb = QCheckBox("Preserve aspect ratio")
        aspect_cb.setChecked(True)
        dim_form.addRow("Width (px):", w_spin)
        dim_form.addRow("Height (px):", h_spin)
        dim_form.addRow(aspect_cb)
        dim_panel.setVisible(False)
        dlg.body_layout.addWidget(dim_panel)

        def on_resize_mode(val: object) -> None:
            is_dim = val == "dimensions"
            pct_panel.setVisible(not is_dim)
            dim_panel.setVisible(is_dim)
            dlg.adjustSize()

        mode_pills.changed.connect(on_resize_mode)
        dlg.add_action_buttons("Resize")
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return None
        return {
            "resize_mode": str(mode_pills.current_value()),
            "percent": pct_spin.value(),
            "width": w_spin.value(),
            "height": h_spin.value(),
            "keep_aspect": aspect_cb.isChecked(),
        }

    if op.id == "image_crop":
        dlg = FloatingCardDialog("Crop Image(s)", subtitle, op.accent_hex, theme_mode)
        mode_pills = PillSelector(
            [("Aspect Ratio", "aspect"), ("Trim Margins", "margins")],
            default_index=0,
        )
        dlg.body_layout.addWidget(mode_pills)

        aspect_pills = PillSelector(
            [("1:1", "1:1"), ("16:9", "16:9"), ("4:3", "4:3"), ("3:2", "3:2")],
            default_index=0,
        )
        dlg.body_layout.addWidget(aspect_pills)

        margin_panel = QWidget()
        m_row = QHBoxLayout(margin_panel)
        m_row.setContentsMargins(0, 0, 0, 0)
        m_row.addWidget(_make_section_label("Trim each edge:"))
        margin_spin = QSpinBox()
        margin_spin.setRange(1, 45)
        margin_spin.setValue(10)
        margin_spin.setSuffix(" %")
        m_row.addWidget(margin_spin)
        margin_panel.setVisible(False)
        dlg.body_layout.addWidget(margin_panel)

        def on_crop_mode(val: object) -> None:
            is_margins = val == "margins"
            aspect_pills.setVisible(not is_margins)
            margin_panel.setVisible(is_margins)
            dlg.adjustSize()

        mode_pills.changed.connect(on_crop_mode)
        dlg.add_action_buttons("Crop")
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return None
        return {
            "crop_mode": str(mode_pills.current_value()),
            "aspect": str(aspect_pills.current_value()),
            "margin_percent": margin_spin.value(),
        }

    return {}


class SettingsDialog(FloatingCardDialog):
    """Modern glassmorphic Preferences dialog matching RadialMenu."""

    def __init__(self, prefs_manager: PreferencesManager, parent: QWidget | None = None) -> None:
        self.prefs_manager = prefs_manager
        prefs = prefs_manager.preferences

        super().__init__(
            title="Convertigo Settings",
            subtitle="100% offline • Preferences saved locally",
            theme_mode=prefs.theme,
            near_cursor=False,
            parent=parent,
        )
        self.setMinimumWidth(520)

        # General card
        gen_group = QGroupBox("General & Explorer Trigger")
        gen_layout = QVBoxLayout(gen_group)
        gen_layout.setSpacing(10)

        self.enabled_cb = QCheckBox("Enable background Explorer drag detection")
        self.enabled_cb.setChecked(prefs.enabled)
        gen_layout.addWidget(self.enabled_cb)

        gen_layout.addWidget(_make_section_label("Activation mode"))
        act_options = [
            ("Hold Ctrl + Drag", "ctrl_drag"),
            ("Manual / Test Only", "manual_only"),
        ]
        act_idx = next((i for i, (_, v) in enumerate(act_options) if v == prefs.activation_mode), 0)
        self.activation_pills = PillSelector(act_options, default_index=act_idx)
        gen_layout.addWidget(self.activation_pills)

        gen_layout.addWidget(_make_section_label("Appearance"))
        theme_options = [("System", "system"), ("Light", "light"), ("Dark", "dark")]
        t_idx = next((i for i, (_, v) in enumerate(theme_options) if v == prefs.theme), 0)
        self.theme_pills = PillSelector(theme_options, default_index=t_idx)
        gen_layout.addWidget(self.theme_pills)

        self.notify_cb = QCheckBox("Show desktop notification when conversion finishes")
        self.notify_cb.setChecked(prefs.show_notifications)
        gen_layout.addWidget(self.notify_cb)

        self.autostart_cb = QCheckBox("Start Convertigo automatically when signing in to Windows")
        self.autostart_cb.setChecked(is_autostart_enabled())
        gen_layout.addWidget(self.autostart_cb)
        self.body_layout.addWidget(gen_group)

        # Output card
        out_group = QGroupBox("Output & Image Quality")
        out_layout = QVBoxLayout(out_group)
        out_layout.setSpacing(8)

        out_options = [
            ("Same folder as source", "same_folder"),
            ("Custom output folder", "custom_folder"),
        ]
        o_idx = next((i for i, (_, v) in enumerate(out_options) if v == prefs.output_mode), 0)
        self.output_pills = PillSelector(out_options, default_index=o_idx)
        out_layout.addWidget(self.output_pills)

        folder_row = QHBoxLayout()
        self.custom_dir_edit = QLineEdit(prefs.custom_output_dir)
        self.custom_dir_edit.setPlaceholderText("Select custom output folder...")
        self.browse_btn = QPushButton("Browse...")
        self.browse_btn.clicked.connect(self._browse_folder)
        folder_row.addWidget(self.custom_dir_edit, 1)
        folder_row.addWidget(self.browse_btn)
        self.folder_row_widget = QWidget()
        self.folder_row_widget.setLayout(folder_row)
        out_layout.addWidget(self.folder_row_widget)

        self.output_pills.changed.connect(self._sync_folder_enabled)
        self._sync_folder_enabled()

        q_row = QHBoxLayout()
        q_row.addWidget(_make_section_label("Default JPG/WEBP quality:"))
        self.quality_slider = QSlider(Qt.Orientation.Horizontal)
        self.quality_slider.setRange(50, 100)
        self.quality_slider.setValue(prefs.image_quality)
        self.quality_badge = QLabel(f"{prefs.image_quality}%")
        self.quality_badge.setProperty("badge", True)
        self.quality_slider.valueChanged.connect(lambda v: self.quality_badge.setText(f"{v}%"))
        q_row.addWidget(self.quality_slider, 1)
        q_row.addWidget(self.quality_badge)
        out_layout.addLayout(q_row)
        self.body_layout.addWidget(out_group)

        # Local engines info
        dep_group = QGroupBox("Local Engine Status")
        dep_layout = QVBoxLayout(dep_group)
        status = check_dependencies()
        dep_label = QLabel("\n".join(status.summary_lines()))
        dep_label.setProperty("muted", True)
        dep_label.setStyleSheet("font-size: 8.5pt;")
        dep_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        dep_layout.addWidget(dep_label)
        self.body_layout.addWidget(dep_group)

        save_btn, _ = self.add_action_buttons("Save Settings", "Cancel")
        save_btn.clicked.disconnect()
        save_btn.clicked.connect(self._save_and_accept)

    def _sync_folder_enabled(self, _val: object = None) -> None:
        is_custom = self.output_pills.current_value() == "custom_folder"
        self.folder_row_widget.setVisible(is_custom)
        self.adjustSize()

    def _browse_folder(self) -> None:
        chosen = QFileDialog.getExistingDirectory(self, "Choose Output Folder")
        if chosen:
            self.custom_dir_edit.setText(chosen)

    def _save_and_accept(self) -> None:
        updated = AppPreferences(
            enabled=self.enabled_cb.isChecked(),
            theme=str(self.theme_pills.current_value()),
            activation_mode=str(self.activation_pills.current_value()),
            output_mode=str(self.output_pills.current_value()),
            custom_output_dir=self.custom_dir_edit.text().strip(),
            show_notifications=self.notify_cb.isChecked(),
            image_quality=self.quality_slider.value(),
            open_output_folder=self.prefs_manager.preferences.open_output_folder,
            radial_radius=self.prefs_manager.preferences.radial_radius,
        )
        self.prefs_manager.save(updated)
        set_autostart_enabled(self.autostart_cb.isChecked())
        self.accept()


class HistoryDialog(FloatingCardDialog):
    """Modern glassmorphic local SQLite conversion history viewer."""

    def __init__(
        self,
        history_store: HistoryStore,
        theme_mode: str = "system",
        parent: QWidget | None = None,
    ) -> None:
        self.history_store = history_store
        super().__init__(
            title="Conversion History",
            subtitle="Local SQLite log • Original files always preserved",
            theme_mode=theme_mode,
            near_cursor=False,
            parent=parent,
        )
        self.resize(760, 440)

        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Time (UTC)", "Operation", "Inputs", "Output", "Status"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(False)
        self.body_layout.addWidget(self.table)

        open_btn = QPushButton("Reveal Output")
        open_btn.setProperty("primary", True)
        open_btn.clicked.connect(self._reveal_selected)
        clear_btn = QPushButton("Clear History")
        clear_btn.clicked.connect(self._clear_history)
        close_btn = QPushButton("Close")
        close_btn.clicked.connect(self.accept)

        self.footer_layout.addWidget(clear_btn)
        self.footer_layout.addStretch(1)
        self.footer_layout.addWidget(close_btn)
        self.footer_layout.addWidget(open_btn)

        self._records = []
        self._reload()

    def _reload(self) -> None:
        self._records = self.history_store.list_recent(100)
        self.table.setRowCount(len(self._records))
        for row_idx, rec in enumerate(self._records):
            out_text = (
                Path(rec.output_files[0]).name
                if len(rec.output_files) == 1
                else (f"{len(rec.output_files)} files" if rec.output_files else rec.error_message)
            )
            self.table.setItem(row_idx, 0, QTableWidgetItem(rec.created_at.replace("T", " ").replace("+00:00", "")))
            self.table.setItem(row_idx, 1, QTableWidgetItem(rec.operation_label))
            self.table.setItem(row_idx, 2, QTableWidgetItem(f"{len(rec.input_files)} file(s)"))
            self.table.setItem(row_idx, 3, QTableWidgetItem(out_text))
            status_item = QTableWidgetItem(f"{rec.status} ({rec.duration_ms} ms)")
            if rec.status == "success":
                status_item.setForeground(QColor("#10B981"))
            elif rec.status == "failed":
                status_item.setForeground(QColor("#EF4444"))
            else:
                status_item.setForeground(QColor("#F59E0B"))
            self.table.setItem(row_idx, 4, status_item)

    def _reveal_selected(self) -> None:
        row = self.table.currentRow()
        if 0 <= row < len(self._records):
            outputs = self._records[row].output_files
            if outputs:
                reveal_in_explorer(Path(outputs[0]))

    def _clear_history(self) -> None:
        self.history_store.clear()
        self._reload()
