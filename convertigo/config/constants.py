"""Constants, file category definitions, and operation descriptors."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import os
from pathlib import Path


APP_NAME = "Convertigo"
APP_VERSION = "0.2.0"
APP_MUTEX_NAME = "Global\\ConvertigoSingleInstanceMutex_v1"

LOCAL_DATA_DIR = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / APP_NAME
PREFERENCES_FILE = LOCAL_DATA_DIR / "preferences.json"
HISTORY_DB_FILE = LOCAL_DATA_DIR / "history.db"
LOG_FILE = LOCAL_DATA_DIR / "logs" / "convertigo.log"


class FileCategory(str, Enum):
    PDF = "pdf"
    WORD = "word"
    EXCEL = "excel"
    POWERPOINT = "powerpoint"
    IMAGE = "image"
    CSV = "csv"
    UNKNOWN = "unknown"


EXTENSION_TO_CATEGORY: dict[str, FileCategory] = {
    ".pdf": FileCategory.PDF,
    ".doc": FileCategory.WORD,
    ".docx": FileCategory.WORD,
    ".xls": FileCategory.EXCEL,
    ".xlsx": FileCategory.EXCEL,
    ".csv": FileCategory.CSV,
    ".ppt": FileCategory.POWERPOINT,
    ".pptx": FileCategory.POWERPOINT,
    ".jpg": FileCategory.IMAGE,
    ".jpeg": FileCategory.IMAGE,
    ".png": FileCategory.IMAGE,
    ".webp": FileCategory.IMAGE,
    ".bmp": FileCategory.IMAGE,
    ".tif": FileCategory.IMAGE,
    ".tiff": FileCategory.IMAGE,
}


@dataclass(frozen=True)
class OperationSpec:
    """Metadata describing a conversion operation or submenu group shown in the radial menu."""

    id: str
    label: str
    short_desc: str
    icon_name: str
    accent_hex: str
    requires_config: bool = False
    implemented: bool = True
    is_submenu: bool = False
    children: tuple[str, ...] = ()


OPERATIONS: dict[str, OperationSpec] = {
    # ------------------------------------------------------------------
    # PDF Operations
    # ------------------------------------------------------------------
    "pdf_merge": OperationSpec(
        id="pdf_merge",
        label="Merge PDF",
        short_desc="Combine PDFs into one file",
        icon_name="merge",
        accent_hex="#E53935",
    ),
    "pdf_split": OperationSpec(
        id="pdf_split",
        label="Split PDF",
        short_desc="Split pages into separate PDFs",
        icon_name="split",
        accent_hex="#FB8C00",
        requires_config=True,
    ),
    "pdf_compress": OperationSpec(
        id="pdf_compress",
        label="Compress PDF",
        short_desc="Reduce PDF size (low/med/high)",
        icon_name="compress",
        accent_hex="#5E35B1",
        requires_config=True,
    ),
    "pdf_to_word": OperationSpec(
        id="pdf_to_word",
        label="PDF to Word",
        short_desc="Convert PDF to DOCX",
        icon_name="word",
        accent_hex="#1565C0",
    ),
    "pdf_to_images": OperationSpec(
        id="pdf_to_images",
        label="PDF to Images",
        short_desc="Export pages as JPG or PNG",
        icon_name="image",
        accent_hex="#D81B60",
        requires_config=True,
    ),
    "pdf_to_txt": OperationSpec(
        id="pdf_to_txt",
        label="PDF to TXT",
        short_desc="Extract plain text from PDF",
        icon_name="text",
        accent_hex="#00897B",
    ),
    "pdf_ocr": OperationSpec(
        id="pdf_ocr",
        label="OCR PDF",
        short_desc="Recognize scanned PDF text",
        icon_name="ocr",
        accent_hex="#00ACC1",
        requires_config=True,
    ),
    "pdf_rotate": OperationSpec(
        id="pdf_rotate",
        label="Rotate Pages",
        short_desc="Rotate PDF pages 90/180/270 deg",
        icon_name="rotate",
        accent_hex="#F4511E",
        requires_config=True,
    ),
    "pdf_reorder": OperationSpec(
        id="pdf_reorder",
        label="Reorder Pages",
        short_desc="Arrange PDF pages in custom order",
        icon_name="reorder",
        accent_hex="#6D4C41",
        requires_config=True,
    ),
    "pdf_remove_pages": OperationSpec(
        id="pdf_remove_pages",
        label="Remove Pages",
        short_desc="Delete selected pages from PDF",
        icon_name="remove",
        accent_hex="#C62828",
        requires_config=True,
    ),
    "pdf_extract_pages": OperationSpec(
        id="pdf_extract_pages",
        label="Extract Pages",
        short_desc="Save selected pages as new PDF",
        icon_name="extract",
        accent_hex="#2E7D32",
        requires_config=True,
    ),
    "pdf_watermark": OperationSpec(
        id="pdf_watermark",
        label="Watermark",
        short_desc="Stamp text watermark on pages",
        icon_name="watermark",
        accent_hex="#3949AB",
        requires_config=True,
    ),
    "pdf_page_numbers": OperationSpec(
        id="pdf_page_numbers",
        label="Page Numbers",
        short_desc="Add page numbers to PDF",
        icon_name="numbers",
        accent_hex="#039BE5",
        requires_config=True,
    ),
    "pdf_protect": OperationSpec(
        id="pdf_protect",
        label="Protect PDF",
        short_desc="Encrypt PDF with a password",
        icon_name="lock",
        accent_hex="#37474F",
        requires_config=True,
    ),
    "pdf_unlock": OperationSpec(
        id="pdf_unlock",
        label="Unlock PDF",
        short_desc="Remove password with key",
        icon_name="unlock",
        accent_hex="#43A047",
        requires_config=True,
    ),
    "pdf_repair": OperationSpec(
        id="pdf_repair",
        label="Repair PDF",
        short_desc="Rebuild damaged PDF structure",
        icon_name="repair",
        accent_hex="#7CB342",
    ),
    # PDF Submenu Groups
    "menu_pdf_convert": OperationSpec(
        id="menu_pdf_convert",
        label="Convert",
        short_desc="PDF to Word, Images, TXT, OCR",
        icon_name="submenu",
        accent_hex="#1E88E5",
        is_submenu=True,
        children=("pdf_to_word", "pdf_to_images", "pdf_to_txt", "pdf_ocr"),
    ),
    "menu_pdf_pages": OperationSpec(
        id="menu_pdf_pages",
        label="Pages",
        short_desc="Rotate, reorder, remove, extract",
        icon_name="submenu",
        accent_hex="#FB8C00",
        is_submenu=True,
        children=("pdf_rotate", "pdf_reorder", "pdf_remove_pages", "pdf_extract_pages"),
    ),
    "menu_pdf_edit": OperationSpec(
        id="menu_pdf_edit",
        label="Edit & Fix",
        short_desc="Compress, watermark, numbers, repair",
        icon_name="submenu",
        accent_hex="#5E35B1",
        is_submenu=True,
        children=("pdf_compress", "pdf_watermark", "pdf_page_numbers", "pdf_repair"),
    ),
    "menu_pdf_security": OperationSpec(
        id="menu_pdf_security",
        label="Security",
        short_desc="Protect or unlock PDF",
        icon_name="lock",
        accent_hex="#455A64",
        is_submenu=True,
        children=("pdf_protect", "pdf_unlock"),
    ),
    # ------------------------------------------------------------------
    # Word Operations
    # ------------------------------------------------------------------
    "word_to_pdf": OperationSpec(
        id="word_to_pdf",
        label="Word to PDF",
        short_desc="Convert DOC/DOCX to PDF",
        icon_name="pdf",
        accent_hex="#1E88E5",
    ),
    "word_to_txt": OperationSpec(
        id="word_to_txt",
        label="Word to TXT",
        short_desc="Extract plain text from Word",
        icon_name="text",
        accent_hex="#00897B",
    ),
    "doc_to_docx": OperationSpec(
        id="doc_to_docx",
        label="DOC to DOCX",
        short_desc="Upgrade legacy DOC to DOCX",
        icon_name="word",
        accent_hex="#1565C0",
    ),
    "word_extract_images": OperationSpec(
        id="word_extract_images",
        label="Extract Images",
        short_desc="Save embedded images from Word",
        icon_name="image",
        accent_hex="#8E24AA",
    ),
    # ------------------------------------------------------------------
    # Excel / CSV Operations
    # ------------------------------------------------------------------
    "excel_to_pdf": OperationSpec(
        id="excel_to_pdf",
        label="Excel to PDF",
        short_desc="Export spreadsheet to PDF",
        icon_name="pdf",
        accent_hex="#2E7D32",
    ),
    "excel_to_csv": OperationSpec(
        id="excel_to_csv",
        label="Excel to CSV",
        short_desc="Export sheets as CSV files",
        icon_name="table",
        accent_hex="#00897B",
    ),
    "csv_to_excel": OperationSpec(
        id="csv_to_excel",
        label="CSV to Excel",
        short_desc="Convert CSV to XLSX workbook",
        icon_name="table",
        accent_hex="#1B5E20",
    ),
    # ------------------------------------------------------------------
    # PowerPoint Operations
    # ------------------------------------------------------------------
    "ppt_to_pdf": OperationSpec(
        id="ppt_to_pdf",
        label="PPT to PDF",
        short_desc="Convert presentation to PDF",
        icon_name="pdf",
        accent_hex="#D84315",
    ),
    "ppt_to_pptx": OperationSpec(
        id="ppt_to_pptx",
        label="PPT to PPTX",
        short_desc="Upgrade legacy PPT to PPTX",
        icon_name="slides",
        accent_hex="#E65100",
    ),
    "slides_to_images": OperationSpec(
        id="slides_to_images",
        label="Slides to Img",
        short_desc="Export presentation slides as images",
        icon_name="image",
        accent_hex="#AD1457",
        requires_config=True,
    ),
    # ------------------------------------------------------------------
    # Image Operations
    # ------------------------------------------------------------------
    "images_to_pdf": OperationSpec(
        id="images_to_pdf",
        label="Images to PDF",
        short_desc="Combine image(s) into a PDF",
        icon_name="pdf",
        accent_hex="#8E24AA",
    ),
    "image_to_jpg": OperationSpec(
        id="image_to_jpg",
        label="To JPG",
        short_desc="Convert image(s) to JPG",
        icon_name="image",
        accent_hex="#43A047",
    ),
    "image_to_png": OperationSpec(
        id="image_to_png",
        label="To PNG",
        short_desc="Convert image(s) to PNG",
        icon_name="image",
        accent_hex="#00897B",
    ),
    "image_to_webp": OperationSpec(
        id="image_to_webp",
        label="To WEBP",
        short_desc="Convert image(s) to WEBP",
        icon_name="image",
        accent_hex="#00ACC1",
    ),
    "image_to_bmp": OperationSpec(
        id="image_to_bmp",
        label="To BMP",
        short_desc="Convert image(s) to BMP",
        icon_name="image",
        accent_hex="#3949AB",
    ),
    "image_to_tiff": OperationSpec(
        id="image_to_tiff",
        label="To TIFF",
        short_desc="Convert image(s) to TIFF",
        icon_name="image",
        accent_hex="#5E35B1",
    ),
    "image_compress": OperationSpec(
        id="image_compress",
        label="Compress Img",
        short_desc="Reduce image file size",
        icon_name="compress",
        accent_hex="#FB8C00",
        requires_config=True,
    ),
    "image_resize": OperationSpec(
        id="image_resize",
        label="Resize Img",
        short_desc="Resize dimensions or percentage",
        icon_name="resize",
        accent_hex="#1E88E5",
        requires_config=True,
    ),
    "image_crop": OperationSpec(
        id="image_crop",
        label="Crop Img",
        short_desc="Crop image margins or ratio",
        icon_name="crop",
        accent_hex="#D81B60",
        requires_config=True,
    ),
    "image_ocr": OperationSpec(
        id="image_ocr",
        label="Image OCR",
        short_desc="Extract text from image via OCR",
        icon_name="ocr",
        accent_hex="#00838F",
    ),
    # Image Submenu Groups
    "menu_img_convert": OperationSpec(
        id="menu_img_convert",
        label="Convert",
        short_desc="JPG, PNG, WEBP, BMP, TIFF",
        icon_name="submenu",
        accent_hex="#43A047",
        is_submenu=True,
        children=(
            "image_to_jpg",
            "image_to_png",
            "image_to_webp",
            "image_to_bmp",
            "image_to_tiff",
        ),
    ),
    "menu_img_edit": OperationSpec(
        id="menu_img_edit",
        label="Edit & Size",
        short_desc="Compress, resize, or crop",
        icon_name="submenu",
        accent_hex="#FB8C00",
        is_submenu=True,
        children=("image_compress", "image_resize", "image_crop"),
    ),
}
