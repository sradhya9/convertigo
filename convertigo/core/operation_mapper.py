"""Maps detected file batches to context-aware radial operations and submenus."""

from __future__ import annotations

from convertigo.config.constants import FileCategory, OPERATIONS, OperationSpec
from convertigo.core.file_detector import DetectedFiles


def get_operations_for_files(detected: DetectedFiles) -> list[OperationSpec]:
    """Return compact top-level radial operations/submenus compatible with the dragged files."""
    if detected.is_empty:
        return []

    cats = detected.unique_categories
    count = detected.count
    exts = detected.extensions

    if cats == {FileCategory.PDF}:
        ops: list[OperationSpec] = []
        if count >= 2:
            ops.append(OPERATIONS["pdf_merge"])
        ops.append(OPERATIONS["pdf_split"])
        ops.append(OPERATIONS["menu_pdf_convert"])
        ops.append(OPERATIONS["menu_pdf_pages"])
        ops.append(OPERATIONS["menu_pdf_edit"])
        ops.append(OPERATIONS["menu_pdf_security"])
        return ops

    if cats == {FileCategory.WORD}:
        ops = [
            OPERATIONS["word_to_pdf"],
            OPERATIONS["word_to_txt"],
            OPERATIONS["word_extract_images"],
        ]
        if ".doc" in exts:
            ops.append(OPERATIONS["doc_to_docx"])
        return ops

    if cats == {FileCategory.EXCEL}:
        return [OPERATIONS["excel_to_pdf"], OPERATIONS["excel_to_csv"]]

    if cats == {FileCategory.CSV}:
        return [OPERATIONS["csv_to_excel"]]

    if cats == {FileCategory.POWERPOINT}:
        ops = [OPERATIONS["ppt_to_pdf"], OPERATIONS["slides_to_images"]]
        if ".ppt" in exts:
            ops.append(OPERATIONS["ppt_to_pptx"])
        return ops

    if cats == {FileCategory.IMAGE}:
        return [
            OPERATIONS["images_to_pdf"],
            OPERATIONS["menu_img_convert"],
            OPERATIONS["menu_img_edit"],
            OPERATIONS["image_ocr"],
        ]

    # Mixed file batches: expose applicable direct operations without unsupported clutter
    ops = []
    pdfs = detected.files_of(FileCategory.PDF)
    words = detected.files_of(FileCategory.WORD)
    excels = detected.files_of(FileCategory.EXCEL)
    csvs = detected.files_of(FileCategory.CSV)
    ppts = detected.files_of(FileCategory.POWERPOINT)
    images = detected.files_of(FileCategory.IMAGE)

    if len(pdfs) >= 2:
        ops.append(OPERATIONS["pdf_merge"])
    if pdfs:
        ops.append(OPERATIONS["menu_pdf_convert"])
    if words:
        ops.append(OPERATIONS["word_to_pdf"])
    if excels:
        ops.append(OPERATIONS["excel_to_pdf"])
    if csvs:
        ops.append(OPERATIONS["csv_to_excel"])
    if ppts:
        ops.append(OPERATIONS["ppt_to_pdf"])
    if images:
        ops.append(OPERATIONS["images_to_pdf"])
        ops.append(OPERATIONS["menu_img_convert"])

    return ops[:6]


def get_submenu_operations(
    submenu_id: str,
    detected: DetectedFiles | None = None,
) -> list[OperationSpec]:
    """Resolve child OperationSpecs for a submenu, filtering redundant image formats if applicable."""
    parent = OPERATIONS.get(submenu_id)
    if parent is None or not parent.is_submenu:
        return []

    children: list[OperationSpec] = []
    exts = detected.extensions if detected is not None else set()

    for child_id in parent.children:
        spec = OPERATIONS.get(child_id)
        if spec is None:
            continue
        if submenu_id == "menu_img_convert" and detected and detected.is_homogeneous:
            if child_id == "image_to_jpg" and exts <= {".jpg", ".jpeg"}:
                continue
            if child_id == "image_to_png" and exts == {".png"}:
                continue
            if child_id == "image_to_webp" and exts == {".webp"}:
                continue
            if child_id == "image_to_bmp" and exts == {".bmp"}:
                continue
            if child_id == "image_to_tiff" and exts <= {".tif", ".tiff"}:
                continue
        if child_id == "pdf_reorder" and detected and detected.count > 1:
            # Reorder stays available in single or multi-PDF (applies per file)
            pass
        children.append(spec)
    return children
