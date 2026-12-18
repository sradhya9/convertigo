"""Runtime dependency validation for local conversion engines."""

from __future__ import annotations

from dataclasses import dataclass
import importlib.util
from pathlib import Path
import shutil
import sys


@dataclass(frozen=True)
class DependencyStatus:
    """Availability status of external and Python dependencies."""

    libreoffice_path: str | None
    tesseract_path: str | None
    word_com_available: bool
    powerpoint_com_available: bool
    pymupdf_available: bool
    pypdf_available: bool
    pdf2docx_available: bool
    pillow_available: bool
    python_docx_available: bool
    openpyxl_available: bool
    pywin32_available: bool
    native_drag_helper_path: str | None

    @property
    def word_to_pdf_ready(self) -> bool:
        return bool(self.libreoffice_path or self.word_com_available)

    def summary_lines(self) -> list[str]:
        return [
            f"LibreOffice CLI: {self.libreoffice_path or 'Not found'}",
            f"Tesseract OCR: {self.tesseract_path or 'Not found'}",
            f"MS Office COM fallback: Word={'Yes' if self.word_com_available else 'No'}, PPT={'Yes' if self.powerpoint_com_available else 'No'}",
            f"PyMuPDF: {'OK' if self.pymupdf_available else 'Missing'} | pypdf: {'OK' if self.pypdf_available else 'Missing'} | pdf2docx: {'OK' if self.pdf2docx_available else 'Missing'}",
            f"Pillow: {'OK' if self.pillow_available else 'Missing'} | python-docx: {'OK' if self.python_docx_available else 'Missing'} | openpyxl: {'OK' if self.openpyxl_available else 'Missing'}",
            f"pywin32: {'OK' if self.pywin32_available else 'Missing'} | DragWatcher: {self.native_drag_helper_path or 'Python fallback'}",
        ]


def find_libreoffice_executable() -> str | None:
    """Locate soffice.exe / soffice on PATH or standard Windows install directories."""
    on_path = shutil.which("soffice") or shutil.which("libreoffice")
    if on_path:
        return on_path

    candidates = [
        Path(r"C:\Program Files\LibreOffice\program\soffice.exe"),
        Path(r"C:\Program Files (x86)\LibreOffice\program\soffice.exe"),
    ]
    for candidate in candidates:
        if candidate.exists():
            return str(candidate)
    return None


def find_tesseract_executable() -> str | None:
    """Locate tesseract.exe on PATH or standard Windows install directories."""
    on_path = shutil.which("tesseract")
    if on_path:
        return on_path

    candidates = [
        Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe"),
        Path(r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe"),
        Path.home() / "AppData" / "Local" / "Programs" / "Tesseract-OCR" / "tesseract.exe",
    ]
    for candidate in candidates:
        if candidate.exists():
            return str(candidate)
    return None


def check_com_progid_available(prog_id: str) -> bool:
    """Check whether a Windows COM ProgID is registered locally."""
    if sys.platform != "win32":
        return False
    if importlib.util.find_spec("win32com") is None:
        return False
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, f"{prog_id}\\CLSID"):
            return True
    except OSError:
        return False


def check_word_com_available() -> bool:
    return check_com_progid_available("Word.Application")


def check_powerpoint_com_available() -> bool:
    return check_com_progid_available("PowerPoint.Application")


def find_native_drag_helper() -> str | None:
    """Locate compiled DragWatcher.exe across PyInstaller frozen bundles and dev tree."""
    candidates: list[Path] = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        mp = Path(meipass)
        candidates.append(mp / "DragWatcher.exe")
        candidates.append(mp / "convertigo" / "windows" / "native_helper" / "DragWatcher.exe")
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        candidates.append(exe_dir / "DragWatcher.exe")
        candidates.append(exe_dir / "_internal" / "DragWatcher.exe")
        candidates.append(
            exe_dir / "_internal" / "convertigo" / "windows" / "native_helper" / "DragWatcher.exe"
        )

    candidates.append(
        Path(__file__).resolve().parent.parent
        / "windows"
        / "native_helper"
        / "DragWatcher.exe"
    )
    for helper in candidates:
        if helper.exists():
            return str(helper)
    return None


def check_dependencies() -> DependencyStatus:
    """Inspect all required and optional runtime dependencies."""
    return DependencyStatus(
        libreoffice_path=find_libreoffice_executable(),
        tesseract_path=find_tesseract_executable(),
        word_com_available=check_word_com_available(),
        powerpoint_com_available=check_powerpoint_com_available(),
        pymupdf_available=importlib.util.find_spec("pymupdf") is not None,
        pypdf_available=importlib.util.find_spec("pypdf") is not None,
        pdf2docx_available=importlib.util.find_spec("pdf2docx") is not None,
        pillow_available=importlib.util.find_spec("PIL") is not None,
        python_docx_available=importlib.util.find_spec("docx") is not None,
        openpyxl_available=importlib.util.find_spec("openpyxl") is not None,
        pywin32_available=importlib.util.find_spec("win32gui") is not None,
        native_drag_helper_path=find_native_drag_helper(),
    )
