"""Temporary Drop-Zone & Test Window to validate radial menu, submenus, and all engines."""

from __future__ import annotations

import io
from pathlib import Path

from PySide6.QtCore import QMimeData, QPoint, Qt, QUrl, Signal
from PySide6.QtGui import QDrag, QDragEnterEvent, QDropEvent
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QProgressBar,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from convertigo.config.constants import LOCAL_DATA_DIR, OperationSpec
from convertigo.core.conversion_manager import ConversionManager
from convertigo.core.dependency_checker import check_dependencies
from convertigo.core.file_detector import detect_files
from convertigo.core.operation_mapper import get_operations_for_files
from convertigo.engines.base import ConversionResult
from convertigo.ui.dialogs import apply_dialog_theme
from convertigo.ui.radial_menu import RadialMenu
from convertigo.windows.win32_utils import reveal_in_explorer


class _DraggableSampleList(QListWidget):
    """File list supporting native Qt/OLE file drags so samples can be dragged onto RadialMenu."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection)
        self.setDragEnabled(True)

    def startDrag(self, _supported_actions: Qt.DropAction) -> None:
        items = self.selectedItems()
        if not items:
            return
        urls = [QUrl.fromLocalFile(item.data(Qt.ItemDataRole.UserRole)) for item in items]
        mime = QMimeData()
        mime.setUrls(urls)
        drag = QDrag(self)
        drag.setMimeData(mime)
        drag.exec(Qt.DropAction.CopyAction)


class _DropZoneFrame(QFrame):
    """Drop target that inspects dropped files and launches the floating RadialMenu."""

    files_dropped = Signal(list, QPoint)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAcceptDrops(True)
        self.setMinimumHeight(120)
        self.setFrameShape(QFrame.Shape.StyledPanel)

        layout = QVBoxLayout(self)
        self.label = QLabel(
            "Drop files here from Explorer or the Sample List above\n"
            "to open the Floating Radial Menu at the cursor"
        )
        self.label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.label)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        urls = [u for u in event.mimeData().urls() if u.isLocalFile()]
        if urls:
            event.acceptProposedAction()
            self.label.setText("Release to inspect & open Radial Menu!")
            return
        event.ignore()

    def dragLeaveEvent(self, _event: object) -> None:
        self.label.setText(
            "Drop files here from Explorer or the Sample List above\n"
            "to open the Floating Radial Menu at the cursor"
        )

    def dropEvent(self, event: QDropEvent) -> None:
        paths = [Path(u.toLocalFile()) for u in event.mimeData().urls() if u.isLocalFile()]
        self.dragLeaveEvent(event)
        if paths:
            event.acceptProposedAction()
            global_pos = self.mapToGlobal(event.position().toPoint())
            self.files_dropped.emit(paths, global_pos)
            return
        event.ignore()


class TestDropZoneWindow(QMainWindow):
    """Independent validation harness for the radial menu, submenus, and conversion engines."""

    def __init__(
        self,
        conversion_manager: ConversionManager,
        radial_menu: RadialMenu,
        theme_mode: str = "system",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.conversion_manager = conversion_manager
        self.radial_menu = radial_menu
        self.theme_mode = theme_mode
        self.sample_dir = LOCAL_DATA_DIR / "test_samples"

        self.setWindowTitle("Convertigo — Test Drop-Zone & Engine Harness")
        self.resize(740, 680)

        central = QWidget(self)
        central.setObjectName("ThemedRoot")
        self.setCentralWidget(central)
        apply_dialog_theme(central, theme_mode)

        layout = QVBoxLayout(central)
        layout.setSpacing(10)

        header = QLabel("Drop-Zone, Submenu & Conversion Engine Test Harness")
        header.setStyleSheet("font-size: 12pt; font-weight: 700;")
        layout.addWidget(header)

        btn_row = QHBoxLayout()
        gen_btn = QPushButton("Create Sample Test Files")
        gen_btn.setProperty("primary", True)
        gen_btn.clicked.connect(self._create_sample_files)

        spawn_btn = QPushButton("Open Radial Menu for Selected")
        spawn_btn.clicked.connect(self._open_radial_for_selected)

        open_samples_btn = QPushButton("Open Samples in Explorer")
        open_samples_btn.clicked.connect(lambda: reveal_in_explorer(self.sample_dir))

        btn_row.addWidget(gen_btn)
        btn_row.addWidget(spawn_btn)
        btn_row.addWidget(open_samples_btn)
        layout.addLayout(btn_row)

        self.sample_list = _DraggableSampleList()
        self.sample_list.setMaximumHeight(150)
        layout.addWidget(QLabel("Draggable Sample Files (PDF, Word, Excel, CSV, Images):"))
        layout.addWidget(self.sample_list)

        self.drop_zone = _DropZoneFrame()
        self.drop_zone.setStyleSheet("border: 2px dashed #3B82F6; border-radius: 10px;")
        self.drop_zone.files_dropped.connect(self._on_files_dropped)
        layout.addWidget(self.drop_zone)

        # Progress bar + Cancel row
        prog_row = QHBoxLayout()
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.cancel_btn = QPushButton("Cancel Active")
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.clicked.connect(self.conversion_manager.cancel_active)
        prog_row.addWidget(self.progress_bar, 1)
        prog_row.addWidget(self.cancel_btn)
        layout.addLayout(prog_row)

        dep_status = check_dependencies()
        dep_label = QLabel("Dependencies: " + " | ".join(dep_status.summary_lines()))
        dep_label.setWordWrap(True)
        dep_label.setProperty("muted", True)
        layout.addWidget(dep_label)

        self.log_box = QTextEdit()
        self.log_box.setReadOnly(True)
        layout.addWidget(QLabel("Validation Log:"))
        layout.addWidget(self.log_box)

        self.conversion_manager.conversion_started.connect(self._on_started)
        self.conversion_manager.conversion_progress.connect(
            lambda _op, pct, _msg: self.progress_bar.setValue(pct)
        )
        self.conversion_manager.conversion_completed.connect(self._on_conversion_done)
        self.conversion_manager.conversion_failed.connect(self._on_failed)
        self.conversion_manager.conversion_cancelled.connect(self._on_cancelled)

        self._refresh_sample_list()

    def _log(self, message: str) -> None:
        self.log_box.append(message)

    def _on_started(self, _op_id: str, lbl: str) -> None:
        self.progress_bar.setValue(0)
        self.cancel_btn.setEnabled(True)
        self._log(f"[STARTED] {lbl}")

    def _on_conversion_done(self, _op_id: str, result: ConversionResult) -> None:
        self.progress_bar.setValue(100)
        self.cancel_btn.setEnabled(False)
        names = ", ".join(p.name for p in result.output_files)
        self._log(f"[SUCCESS] {result.message} -> {names}")

    def _on_failed(self, op_id: str, err: str) -> None:
        self.cancel_btn.setEnabled(False)
        self._log(f"[FAILED] {op_id}: {err}")

    def _on_cancelled(self, op_id: str, msg: str) -> None:
        self.cancel_btn.setEnabled(False)
        self._log(f"[CANCELLED] {op_id}: {msg}")

    def _on_files_dropped(self, paths: list[Path], global_pos: QPoint) -> None:
        detected = detect_files(paths)
        ops = get_operations_for_files(detected)
        if not ops:
            self._log("Skipped: dropped file(s) are not a supported format.")
            return
        self._log(
            f"Detected {detected.count} file(s) ({[c.value for c in detected.unique_categories]}), "
            f"mapped top-level slices: {[op.label for op in ops]}"
        )
        self.radial_menu.show_near_cursor(global_pos, detected.files, theme_mode=self.theme_mode)

    def _open_radial_for_selected(self) -> None:
        selected = [
            Path(item.data(Qt.ItemDataRole.UserRole))
            for item in self.sample_list.selectedItems()
        ]
        if not selected:
            self._log("Select one or more sample files first (or click Create Sample Test Files).")
            return
        ops = get_operations_for_files(detect_files(selected))
        if not ops:
            self._log("Skipped: selected file(s) are not a supported format.")
            return
        center_global = self.mapToGlobal(self.rect().center())
        self.radial_menu.show_near_cursor(center_global, selected, theme_mode=self.theme_mode)

    def _refresh_sample_list(self) -> None:
        self.sample_list.clear()
        if not self.sample_dir.exists():
            return
        for path in sorted(self.sample_dir.iterdir()):
            if path.is_file():
                item = QListWidgetItem(path.name)
                item.setData(Qt.ItemDataRole.UserRole, str(path))
                self.sample_list.addItem(item)

    def _create_sample_files(self) -> None:
        self.sample_dir.mkdir(parents=True, exist_ok=True)
        created: list[str] = []

        from PIL import Image, ImageDraw

        for name, color in (("sample_photo_1.png", (52, 152, 219)), ("sample_photo_2.jpg", (46, 204, 113))):
            p = self.sample_dir / name
            img = Image.new("RGB", (480, 320), color)
            draw = ImageDraw.Draw(img)
            draw.text((24, 24), f"Convertigo {name}", fill=(255, 255, 255))
            img.save(p)
            created.append(p.name)

        import pymupdf

        pdf1 = self.sample_dir / "sample_doc_a.pdf"
        doc1 = pymupdf.open()
        for page_num in (1, 2, 3):
            page = doc1.new_page(width=400, height=300)
            page.insert_text((40, 60), f"Convertigo Sample PDF A - Page {page_num}", fontsize=14)
        doc1.save(pdf1)
        doc1.close()
        created.append(pdf1.name)

        pdf2 = self.sample_dir / "sample_doc_b.pdf"
        doc2 = pymupdf.open()
        page = doc2.new_page(width=400, height=300)
        page.insert_text((40, 60), "Convertigo Sample PDF B - Page 1", fontsize=14)
        doc2.save(pdf2)
        doc2.close()
        created.append(pdf2.name)

        import docx
        from docx.shared import Inches

        docx_path = self.sample_dir / "sample_letter.docx"
        word_doc = docx.Document()
        word_doc.add_heading("Convertigo Sample Word Document", level=1)
        word_doc.add_paragraph("Generated offline for local Word tools validation.")
        embedded_buf = io.BytesIO()
        Image.new("RGB", (100, 60), (231, 76, 60)).save(embedded_buf, format="PNG")
        embedded_buf.seek(0)
        word_doc.add_picture(embedded_buf, width=Inches(1.2))
        word_doc.save(docx_path)
        created.append(docx_path.name)

        import openpyxl

        xlsx_path = self.sample_dir / "sample_budget.xlsx"
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Summary"
        ws.append(["Item", "Qty", "Amount"])
        ws.append(["Paper", 10, 45.50])
        ws.append(["Ink", 2, 80.00])
        wb.save(xlsx_path)
        wb.close()
        created.append(xlsx_path.name)

        csv_path = self.sample_dir / "sample_contacts.csv"
        csv_path.write_text("Name,Role,City\nAlice,Engineer,Seattle\nBob,Designer,Austin\n", encoding="utf-8")
        created.append(csv_path.name)

        self._refresh_sample_list()
        self._log(f"Created sample files in {self.sample_dir}: {', '.join(created)}")

    def handle_operation_preview(self, op: OperationSpec, files: list[Path]) -> None:
        self._log(f"Radial selection: {op.label} on {len(files)} file(s)")
