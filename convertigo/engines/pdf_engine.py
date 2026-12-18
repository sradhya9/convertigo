"""Comprehensive PDF conversion and manipulation engine powered by pypdf, PyMuPDF, pdf2docx, and Tesseract OCR."""

from __future__ import annotations

from pathlib import Path
import tempfile

from pdf2docx import Converter as Pdf2DocxConverter
import pymupdf
from pypdf import PdfReader, PdfWriter

from convertigo.core.dependency_checker import find_tesseract_executable
from convertigo.engines.base import (
    BaseEngine,
    ConversionError,
    ConversionRequest,
    ConversionResult,
    run_cancellable_subprocess,
)
from convertigo.utils.paths import build_safe_output_path


def parse_page_ranges(range_expr: str, total_pages: int) -> list[int]:
    """Parse 1-based page range string like '1-3, 5' into ordered unique 0-based page indices."""
    if total_pages <= 0:
        raise ConversionError("PDF has no pages.")

    indices: list[int] = []
    seen: set[int] = set()
    tokens = [part.strip() for part in range_expr.split(",") if part.strip()]
    if not tokens:
        raise ConversionError("Page range cannot be empty.")

    for token in tokens:
        if "-" in token:
            bounds = [b.strip() for b in token.split("-", maxsplit=1)]
            if len(bounds) != 2 or not bounds[0].isdigit() or not bounds[1].isdigit():
                raise ConversionError(f"Invalid page range segment: '{token}'")
            start_1, end_1 = int(bounds[0]), int(bounds[1])
            if start_1 < 1 or end_1 < start_1 or end_1 > total_pages:
                raise ConversionError(f"Page range '{token}' is out of bounds (1-{total_pages}).")
            for p in range(start_1 - 1, end_1):
                if p not in seen:
                    seen.add(p)
                    indices.append(p)
        else:
            if not token.isdigit():
                raise ConversionError(f"Invalid page number: '{token}'")
            page_1 = int(token)
            if page_1 < 1 or page_1 > total_pages:
                raise ConversionError(f"Page {page_1} is out of bounds (1-{total_pages}).")
            idx = page_1 - 1
            if idx not in seen:
                seen.add(idx)
                indices.append(idx)

    return indices


def parse_order_expression(order_expr: str, total_pages: int) -> list[int]:
    """Parse 1-based page order expression ('3, 1, 2' or 'reverse') into 0-based indices."""
    cleaned = order_expr.strip().lower()
    if cleaned == "reverse":
        return list(reversed(range(total_pages)))

    indices: list[int] = []
    for token in [p.strip() for p in order_expr.split(",") if p.strip()]:
        if not token.isdigit():
            raise ConversionError(f"Invalid page number in order: '{token}'")
        page_1 = int(token)
        if page_1 < 1 or page_1 > total_pages:
            raise ConversionError(f"Page {page_1} out of bounds (1-{total_pages}).")
        indices.append(page_1 - 1)

    if not indices:
        raise ConversionError("Page order cannot be empty.")
    return indices


class PdfEngine(BaseEngine):
    """Handles all offline PDF manipulation and conversion operations."""

    supported_operations = (
        "pdf_merge",
        "pdf_split",
        "pdf_compress",
        "pdf_to_word",
        "pdf_to_images",
        "pdf_to_txt",
        "pdf_ocr",
        "pdf_rotate",
        "pdf_reorder",
        "pdf_remove_pages",
        "pdf_extract_pages",
        "pdf_watermark",
        "pdf_page_numbers",
        "pdf_protect",
        "pdf_unlock",
        "pdf_repair",
    )

    def execute(self, request: ConversionRequest) -> ConversionResult:
        pdf_files = [p for p in request.input_files if p.suffix.lower() == ".pdf"]
        if not pdf_files:
            raise ConversionError("No PDF files provided.")

        handlers = {
            "pdf_merge": self._merge,
            "pdf_split": self._split,
            "pdf_compress": self._compress,
            "pdf_to_word": self._to_word,
            "pdf_to_images": self._to_images,
            "pdf_to_txt": self._to_txt,
            "pdf_ocr": self._ocr_pdf,
            "pdf_rotate": self._rotate,
            "pdf_reorder": self._reorder,
            "pdf_remove_pages": self._remove_pages,
            "pdf_extract_pages": self._extract_pages,
            "pdf_watermark": self._watermark,
            "pdf_page_numbers": self._page_numbers,
            "pdf_protect": self._protect,
            "pdf_unlock": self._unlock,
            "pdf_repair": self._repair,
        }
        handler = handlers.get(request.operation_id)
        if handler is None:
            raise ConversionError(f"Unsupported PDF operation: {request.operation_id}")
        return handler(pdf_files, request)

    @staticmethod
    def _open_unencrypted_pymupdf(pdf_path: Path) -> pymupdf.Document:
        try:
            doc = pymupdf.open(str(pdf_path))
        except Exception as exc:
            raise ConversionError(f"Unable to open PDF '{pdf_path.name}': {exc}") from exc
        if doc.needs_pass:
            doc.close()
            raise ConversionError(f"PDF is password-protected: {pdf_path.name}")
        return doc

    def _merge(self, pdf_files: list[Path], request: ConversionRequest) -> ConversionResult:
        if len(pdf_files) < 2:
            raise ConversionError("Merge PDF requires at least 2 PDF files.")

        writer = PdfWriter()
        total_pages = 0
        for idx, pdf_path in enumerate(pdf_files, start=1):
            request.check_cancelled()
            request.report_progress(int(((idx - 1) / len(pdf_files)) * 90), f"Reading {pdf_path.name}...")
            self._open_unencrypted_pymupdf(pdf_path).close()
            reader = PdfReader(str(pdf_path))
            if reader.is_encrypted:
                raise ConversionError(f"Encrypted PDF cannot be merged directly: {pdf_path.name}")
            for page in reader.pages:
                writer.add_page(page)
                total_pages += 1

        output_path = build_safe_output_path(
            request.output_dir, stem=pdf_files[0].stem, extension=".pdf", suffix_tag="_merged"
        )
        with output_path.open("wb") as handle:
            writer.write(handle)

        request.report_progress(100, "Done")
        return ConversionResult(
            True,
            [output_path],
            f"Merged {len(pdf_files)} PDFs ({total_pages} pages) -> {output_path.name}",
        )

    def _split(self, pdf_files: list[Path], request: ConversionRequest) -> ConversionResult:
        mode = str(request.options.get("split_mode", "all_pages"))
        page_range = str(request.options.get("page_range", "")).strip()
        output_files: list[Path] = []

        for file_idx, pdf_path in enumerate(pdf_files, start=1):
            request.check_cancelled()
            request.report_progress(
                int(((file_idx - 1) / len(pdf_files)) * 90), f"Splitting {pdf_path.name}..."
            )
            self._open_unencrypted_pymupdf(pdf_path).close()
            reader = PdfReader(str(pdf_path))
            if reader.is_encrypted:
                raise ConversionError(f"Encrypted PDF cannot be split directly: {pdf_path.name}")
            total_pages = len(reader.pages)
            if total_pages == 0:
                raise ConversionError(f"PDF has 0 pages: {pdf_path.name}")

            if mode == "extract_range" and page_range:
                selected_indices = parse_page_ranges(page_range, total_pages)
                writer = PdfWriter()
                for idx in selected_indices:
                    writer.add_page(reader.pages[idx])
                safe_tag = page_range.replace(",", "_").replace(" ", "")
                out_path = build_safe_output_path(
                    request.output_dir, pdf_path.stem, ".pdf", suffix_tag=f"_pages_{safe_tag}"
                )
                with out_path.open("wb") as handle:
                    writer.write(handle)
                output_files.append(out_path)
            else:
                width = max(3, len(str(total_pages)))
                for idx, page in enumerate(reader.pages, start=1):
                    request.check_cancelled()
                    writer = PdfWriter()
                    writer.add_page(page)
                    out_path = build_safe_output_path(
                        request.output_dir, pdf_path.stem, ".pdf", suffix_tag=f"_page_{idx:0{width}d}"
                    )
                    with out_path.open("wb") as handle:
                        writer.write(handle)
                    output_files.append(out_path)

        request.report_progress(100, "Done")
        return ConversionResult(True, output_files, f"Created {len(output_files)} split PDF file(s).")

    def _compress(self, pdf_files: list[Path], request: ConversionRequest) -> ConversionResult:
        level = str(request.options.get("compression_level", "medium")).lower()
        output_files: list[Path] = []

        for idx, pdf_path in enumerate(pdf_files, start=1):
            request.check_cancelled()
            request.report_progress(
                int(((idx - 1) / len(pdf_files)) * 90), f"Compressing {pdf_path.name} ({level})..."
            )
            doc = self._open_unencrypted_pymupdf(pdf_path)
            try:
                if level == "high":
                    doc.rewrite_images(dpi_threshold=110, dpi_target=85, quality=50)
                    garbage = 4
                elif level == "medium":
                    doc.rewrite_images(dpi_threshold=150, dpi_target=120, quality=75)
                    garbage = 4
                else:
                    garbage = 2

                out_path = build_safe_output_path(
                    request.output_dir, pdf_path.stem, ".pdf", suffix_tag=f"_compressed_{level}"
                )
                doc.save(str(out_path), garbage=garbage, deflate=True, clean=(garbage == 4))
                output_files.append(out_path)
            finally:
                doc.close()

        request.report_progress(100, "Done")
        return ConversionResult(
            True, output_files, f"Compressed {len(output_files)} PDF(s) ({level})."
        )

    def _to_word(self, pdf_files: list[Path], request: ConversionRequest) -> ConversionResult:
        output_files: list[Path] = []
        for idx, pdf_path in enumerate(pdf_files, start=1):
            request.check_cancelled()
            request.report_progress(
                int(((idx - 1) / len(pdf_files)) * 90), f"Converting {pdf_path.name} to DOCX..."
            )
            doc_check = self._open_unencrypted_pymupdf(pdf_path)
            doc_check.close()

            out_path = build_safe_output_path(request.output_dir, pdf_path.stem, ".docx")
            cv = Pdf2DocxConverter(str(pdf_path))
            try:
                cv.convert(str(out_path))
            finally:
                cv.close()
            output_files.append(out_path)

        request.report_progress(100, "Done")
        return ConversionResult(
            True, output_files, f"Converted {len(output_files)} PDF(s) to Word (.docx)."
        )

    def _to_images(self, pdf_files: list[Path], request: ConversionRequest) -> ConversionResult:
        fmt = str(request.options.get("image_format", "PNG")).upper()
        if fmt not in ("PNG", "JPG"):
            fmt = "PNG"
        ext = ".png" if fmt == "PNG" else ".jpg"
        dpi = max(72, min(300, int(request.options.get("dpi", 150))))
        output_files: list[Path] = []

        for file_idx, pdf_path in enumerate(pdf_files, start=1):
            doc = self._open_unencrypted_pymupdf(pdf_path)
            try:
                total = len(doc)
                width = max(3, len(str(total)))
                for page_idx, page in enumerate(doc, start=1):
                    request.check_cancelled()
                    pct = int((((file_idx - 1) + page_idx / max(1, total)) / len(pdf_files)) * 95)
                    request.report_progress(pct, f"Rendering {pdf_path.name} page {page_idx}/{total}...")
                    pix = page.get_pixmap(dpi=dpi, alpha=False)
                    out_path = build_safe_output_path(
                        request.output_dir,
                        pdf_path.stem,
                        ext,
                        suffix_tag=f"_page_{page_idx:0{width}d}",
                    )
                    pix.save(str(out_path))
                    output_files.append(out_path)
            finally:
                doc.close()

        request.report_progress(100, "Done")
        return ConversionResult(
            True, output_files, f"Exported {len(output_files)} PDF page image(s) ({fmt})."
        )

    def _to_txt(self, pdf_files: list[Path], request: ConversionRequest) -> ConversionResult:
        output_files: list[Path] = []
        for idx, pdf_path in enumerate(pdf_files, start=1):
            request.check_cancelled()
            request.report_progress(
                int(((idx - 1) / len(pdf_files)) * 90), f"Extracting text from {pdf_path.name}..."
            )
            doc = self._open_unencrypted_pymupdf(pdf_path)
            try:
                chunks: list[str] = []
                for page_num, page in enumerate(doc, start=1):
                    request.check_cancelled()
                    text = page.get_text("text").strip()
                    chunks.append(f"--- Page {page_num} ---\n{text}")
                out_path = build_safe_output_path(request.output_dir, pdf_path.stem, ".txt")
                out_path.write_text("\n\n".join(chunks), encoding="utf-8")
                output_files.append(out_path)
            finally:
                doc.close()

        request.report_progress(100, "Done")
        return ConversionResult(
            True, output_files, f"Extracted text from {len(output_files)} PDF(s)."
        )

    def _ocr_pdf(self, pdf_files: list[Path], request: ConversionRequest) -> ConversionResult:
        tesseract = find_tesseract_executable()
        if not tesseract:
            raise ConversionError(
                "PDF OCR requires Tesseract OCR installed locally (tesseract.exe not found on PATH or Program Files)."
            )

        ocr_output = str(request.options.get("ocr_output", "searchable_pdf")).lower()
        lang = str(request.options.get("ocr_lang", "eng")).strip() or "eng"
        output_files: list[Path] = []

        with tempfile.TemporaryDirectory(prefix="convertigo_ocr_") as tmp_dir:
            tmp_path = Path(tmp_dir)
            for file_idx, pdf_path in enumerate(pdf_files, start=1):
                doc = self._open_unencrypted_pymupdf(pdf_path)
                try:
                    total = len(doc)
                    if ocr_output == "txt":
                        page_texts: list[str] = []
                        for p_idx, page in enumerate(doc, start=1):
                            request.check_cancelled()
                            pct = int((((file_idx - 1) + p_idx / max(1, total)) / len(pdf_files)) * 95)
                            request.report_progress(pct, f"OCR {pdf_path.name} page {p_idx}/{total}...")
                            img_path = tmp_path / f"f{file_idx}_p{p_idx}.png"
                            page.get_pixmap(dpi=220, alpha=False).save(str(img_path))
                            proc = run_cancellable_subprocess(
                                [tesseract, str(img_path), "stdout", "-l", lang],
                                request,
                            )
                            if proc.returncode != 0:
                                raise ConversionError(f"Tesseract OCR failed: {proc.stderr.strip()}")
                            page_texts.append(f"--- Page {p_idx} ---\n{proc.stdout.strip()}")

                        out_txt = build_safe_output_path(
                            request.output_dir, pdf_path.stem, ".txt", suffix_tag="_ocr"
                        )
                        out_txt.write_text("\n\n".join(page_texts), encoding="utf-8")
                        output_files.append(out_txt)
                    else:
                        writer = PdfWriter()
                        for p_idx, page in enumerate(doc, start=1):
                            request.check_cancelled()
                            pct = int((((file_idx - 1) + p_idx / max(1, total)) / len(pdf_files)) * 95)
                            request.report_progress(pct, f"OCR {pdf_path.name} page {p_idx}/{total}...")
                            img_path = tmp_path / f"f{file_idx}_p{p_idx}.png"
                            out_base = tmp_path / f"f{file_idx}_p{p_idx}_ocr"
                            page.get_pixmap(dpi=220, alpha=False).save(str(img_path))
                            proc = run_cancellable_subprocess(
                                [tesseract, str(img_path), str(out_base), "-l", lang, "pdf"],
                                request,
                            )
                            ocr_page_pdf = out_base.with_suffix(".pdf")
                            if proc.returncode != 0 or not ocr_page_pdf.exists():
                                raise ConversionError(f"Tesseract OCR failed: {proc.stderr.strip()}")
                            page_reader = PdfReader(str(ocr_page_pdf))
                            for ocr_page in page_reader.pages:
                                writer.add_page(ocr_page)

                        out_pdf = build_safe_output_path(
                            request.output_dir, pdf_path.stem, ".pdf", suffix_tag="_ocr"
                        )
                        with out_pdf.open("wb") as handle:
                            writer.write(handle)
                        output_files.append(out_pdf)
                finally:
                    doc.close()

        request.report_progress(100, "Done")
        return ConversionResult(
            True, output_files, f"Completed OCR on {len(output_files)} PDF file(s)."
        )

    def _rotate(self, pdf_files: list[Path], request: ConversionRequest) -> ConversionResult:
        angle = int(request.options.get("angle", 90)) % 360
        if angle not in (90, 180, 270):
            raise ConversionError("Rotation angle must be 90, 180, or 270 degrees.")
        page_range = str(request.options.get("page_range", "")).strip()
        output_files: list[Path] = []

        for idx, pdf_path in enumerate(pdf_files, start=1):
            request.check_cancelled()
            request.report_progress(int(((idx - 1) / len(pdf_files)) * 90), f"Rotating {pdf_path.name}...")
            doc = self._open_unencrypted_pymupdf(pdf_path)
            try:
                target_indices = (
                    set(parse_page_ranges(page_range, len(doc)))
                    if page_range
                    else set(range(len(doc)))
                )
                for p_idx in target_indices:
                    page = doc[p_idx]
                    page.set_rotation((page.rotation + angle) % 360)
                out_path = build_safe_output_path(
                    request.output_dir, pdf_path.stem, ".pdf", suffix_tag=f"_rotated_{angle}"
                )
                doc.save(str(out_path))
                output_files.append(out_path)
            finally:
                doc.close()

        request.report_progress(100, "Done")
        return ConversionResult(True, output_files, f"Rotated {len(output_files)} PDF(s) by {angle} deg.")

    def _reorder(self, pdf_files: list[Path], request: ConversionRequest) -> ConversionResult:
        order_expr = str(request.options.get("order_expr", "reverse")).strip()
        output_files: list[Path] = []

        for idx, pdf_path in enumerate(pdf_files, start=1):
            request.check_cancelled()
            request.report_progress(int(((idx - 1) / len(pdf_files)) * 90), f"Reordering {pdf_path.name}...")
            self._open_unencrypted_pymupdf(pdf_path).close()
            reader = PdfReader(str(pdf_path))
            if reader.is_encrypted:
                raise ConversionError(f"Encrypted PDF cannot be reordered: {pdf_path.name}")
            new_order = parse_order_expression(order_expr, len(reader.pages))
            writer = PdfWriter()
            for page_idx in new_order:
                writer.add_page(reader.pages[page_idx])

            out_path = build_safe_output_path(
                request.output_dir, pdf_path.stem, ".pdf", suffix_tag="_reordered"
            )
            with out_path.open("wb") as handle:
                writer.write(handle)
            output_files.append(out_path)

        request.report_progress(100, "Done")
        return ConversionResult(True, output_files, f"Reordered pages for {len(output_files)} PDF(s).")

    def _remove_pages(self, pdf_files: list[Path], request: ConversionRequest) -> ConversionResult:
        page_range = str(request.options.get("page_range", "")).strip()
        if not page_range:
            raise ConversionError("Specify pages to remove (e.g. '1, 3-4').")
        output_files: list[Path] = []

        for idx, pdf_path in enumerate(pdf_files, start=1):
            request.check_cancelled()
            request.report_progress(int(((idx - 1) / len(pdf_files)) * 90), f"Updating {pdf_path.name}...")
            self._open_unencrypted_pymupdf(pdf_path).close()
            reader = PdfReader(str(pdf_path))
            if reader.is_encrypted:
                raise ConversionError(f"Encrypted PDF cannot be modified: {pdf_path.name}")
            total = len(reader.pages)
            to_remove = set(parse_page_ranges(page_range, total))
            kept = [i for i in range(total) if i not in to_remove]
            if not kept:
                raise ConversionError(f"Cannot remove all pages from {pdf_path.name}.")

            writer = PdfWriter()
            for page_idx in kept:
                writer.add_page(reader.pages[page_idx])
            out_path = build_safe_output_path(
                request.output_dir, pdf_path.stem, ".pdf", suffix_tag="_trimmed"
            )
            with out_path.open("wb") as handle:
                writer.write(handle)
            output_files.append(out_path)

        request.report_progress(100, "Done")
        return ConversionResult(True, output_files, f"Removed pages from {len(output_files)} PDF(s).")

    def _extract_pages(self, pdf_files: list[Path], request: ConversionRequest) -> ConversionResult:
        page_range = str(request.options.get("page_range", "")).strip()
        if not page_range:
            raise ConversionError("Specify pages to extract (e.g. '1-3, 5').")
        output_files: list[Path] = []

        for idx, pdf_path in enumerate(pdf_files, start=1):
            request.check_cancelled()
            request.report_progress(int(((idx - 1) / len(pdf_files)) * 90), f"Extracting from {pdf_path.name}...")
            self._open_unencrypted_pymupdf(pdf_path).close()
            reader = PdfReader(str(pdf_path))
            if reader.is_encrypted:
                raise ConversionError(f"Encrypted PDF cannot be extracted: {pdf_path.name}")
            indices = parse_page_ranges(page_range, len(reader.pages))
            writer = PdfWriter()
            for page_idx in indices:
                writer.add_page(reader.pages[page_idx])

            out_path = build_safe_output_path(
                request.output_dir, pdf_path.stem, ".pdf", suffix_tag="_extracted"
            )
            with out_path.open("wb") as handle:
                writer.write(handle)
            output_files.append(out_path)

        request.report_progress(100, "Done")
        return ConversionResult(True, output_files, f"Extracted pages from {len(output_files)} PDF(s).")

    def _watermark(self, pdf_files: list[Path], request: ConversionRequest) -> ConversionResult:
        text = str(request.options.get("watermark_text", "CONFIDENTIAL")).strip()
        if not text:
            raise ConversionError("Watermark text cannot be empty.")
        opacity = max(0.05, min(0.9, float(request.options.get("opacity", 0.25))))
        angle = float(request.options.get("angle", 45.0))
        font_size = max(12.0, min(120.0, float(request.options.get("font_size", 42.0))))
        output_files: list[Path] = []

        for idx, pdf_path in enumerate(pdf_files, start=1):
            request.check_cancelled()
            request.report_progress(int(((idx - 1) / len(pdf_files)) * 90), f"Watermarking {pdf_path.name}...")
            doc = self._open_unencrypted_pymupdf(pdf_path)
            try:
                for page in doc:
                    request.check_cancelled()
                    rect = page.rect
                    text_width = pymupdf.get_text_length(text, fontname="helv", fontsize=font_size)
                    center = pymupdf.Point(rect.width / 2.0, rect.height / 2.0)
                    origin = pymupdf.Point(center.x - text_width / 2.0, center.y + font_size * 0.35)
                    page.insert_text(
                        origin,
                        text,
                        fontname="helv",
                        fontsize=font_size,
                        color=(0.45, 0.45, 0.45),
                        fill_opacity=opacity,
                        morph=(center, pymupdf.Matrix(angle)),
                    )
                out_path = build_safe_output_path(
                    request.output_dir, pdf_path.stem, ".pdf", suffix_tag="_watermarked"
                )
                doc.save(str(out_path))
                output_files.append(out_path)
            finally:
                doc.close()

        request.report_progress(100, "Done")
        return ConversionResult(True, output_files, f"Watermarked {len(output_files)} PDF(s).")

    def _page_numbers(self, pdf_files: list[Path], request: ConversionRequest) -> ConversionResult:
        position = str(request.options.get("position", "bottom_center"))
        fmt_style = str(request.options.get("format_style", "1 / N"))
        start_num = int(request.options.get("start_number", 1))
        output_files: list[Path] = []

        for idx, pdf_path in enumerate(pdf_files, start=1):
            request.check_cancelled()
            request.report_progress(
                int(((idx - 1) / len(pdf_files)) * 90), f"Numbering {pdf_path.name}..."
            )
            doc = self._open_unencrypted_pymupdf(pdf_path)
            try:
                total = len(doc)
                for p_idx, page in enumerate(doc):
                    request.check_cancelled()
                    num = start_num + p_idx
                    if fmt_style == "Page 1":
                        label = f"Page {num}"
                    elif fmt_style == "1":
                        label = str(num)
                    else:
                        label = f"{num} / {total + start_num - 1}"

                    rect = page.rect
                    margin = 24.0
                    if position == "bottom_right":
                        box = pymupdf.Rect(rect.width - 140, rect.height - 36, rect.width - margin, rect.height - 12)
                        align = pymupdf.TEXT_ALIGN_RIGHT
                    elif position == "top_right":
                        box = pymupdf.Rect(rect.width - 140, 12, rect.width - margin, 36)
                        align = pymupdf.TEXT_ALIGN_RIGHT
                    else:
                        box = pymupdf.Rect(margin, rect.height - 36, rect.width - margin, rect.height - 12)
                        align = pymupdf.TEXT_ALIGN_CENTER

                    page.insert_textbox(
                        box, label, fontname="helv", fontsize=10, color=(0.25, 0.25, 0.25), align=align
                    )

                out_path = build_safe_output_path(
                    request.output_dir, pdf_path.stem, ".pdf", suffix_tag="_numbered"
                )
                doc.save(str(out_path))
                output_files.append(out_path)
            finally:
                doc.close()

        request.report_progress(100, "Done")
        return ConversionResult(True, output_files, f"Added page numbers to {len(output_files)} PDF(s).")

    def _protect(self, pdf_files: list[Path], request: ConversionRequest) -> ConversionResult:
        user_pw = str(request.options.get("user_password", ""))
        owner_pw = str(request.options.get("owner_password", "")) or user_pw
        if not user_pw:
            raise ConversionError("Password cannot be empty.")

        output_files: list[Path] = []
        perms = (
            pymupdf.PDF_PERM_PRINT
            | pymupdf.PDF_PERM_COPY
            | pymupdf.PDF_PERM_ACCESSIBILITY
        )
        for idx, pdf_path in enumerate(pdf_files, start=1):
            request.check_cancelled()
            request.report_progress(int(((idx - 1) / len(pdf_files)) * 90), f"Protecting {pdf_path.name}...")
            doc = self._open_unencrypted_pymupdf(pdf_path)
            try:
                out_path = build_safe_output_path(
                    request.output_dir, pdf_path.stem, ".pdf", suffix_tag="_protected"
                )
                doc.save(
                    str(out_path),
                    encryption=pymupdf.PDF_ENCRYPT_AES_256,
                    user_pw=user_pw,
                    owner_pw=owner_pw,
                    permissions=perms,
                )
                output_files.append(out_path)
            finally:
                doc.close()

        request.report_progress(100, "Done")
        return ConversionResult(True, output_files, f"Password-protected {len(output_files)} PDF(s).")

    def _unlock(self, pdf_files: list[Path], request: ConversionRequest) -> ConversionResult:
        password = str(request.options.get("password", ""))
        output_files: list[Path] = []

        for idx, pdf_path in enumerate(pdf_files, start=1):
            request.check_cancelled()
            request.report_progress(int(((idx - 1) / len(pdf_files)) * 90), f"Unlocking {pdf_path.name}...")
            doc = pymupdf.open(str(pdf_path))
            try:
                if doc.needs_pass:
                    if not password or doc.authenticate(password) == 0:
                        raise ConversionError(f"Incorrect password for {pdf_path.name}.")
                out_path = build_safe_output_path(
                    request.output_dir, pdf_path.stem, ".pdf", suffix_tag="_unlocked"
                )
                doc.save(str(out_path), encryption=pymupdf.PDF_ENCRYPT_NONE)
                output_files.append(out_path)
            finally:
                doc.close()

        request.report_progress(100, "Done")
        return ConversionResult(True, output_files, f"Unlocked {len(output_files)} PDF(s).")

    def _repair(self, pdf_files: list[Path], request: ConversionRequest) -> ConversionResult:
        output_files: list[Path] = []
        for idx, pdf_path in enumerate(pdf_files, start=1):
            request.check_cancelled()
            request.report_progress(int(((idx - 1) / len(pdf_files)) * 90), f"Repairing {pdf_path.name}...")
            out_path = build_safe_output_path(
                request.output_dir, pdf_path.stem, ".pdf", suffix_tag="_repaired"
            )
            repaired = False
            try:
                doc = pymupdf.open(str(pdf_path))
                try:
                    if doc.needs_pass:
                        raise ConversionError(f"Encrypted PDF cannot be repaired without password: {pdf_path.name}")
                    if len(doc) == 0:
                        raise ConversionError(f"PDF contains 0 recoverable pages: {pdf_path.name}")
                    doc.save(str(out_path), garbage=4, clean=True, deflate=True)
                    repaired = True
                finally:
                    doc.close()
            except ConversionError:
                raise
            except Exception:
                pass

            if not repaired:
                try:
                    reader = PdfReader(str(pdf_path), strict=False)
                    if reader.is_encrypted or len(reader.pages) == 0:
                        raise ConversionError(f"Could not salvage pages from {pdf_path.name}.")
                    writer = PdfWriter()
                    for page in reader.pages:
                        writer.add_page(page)
                    with out_path.open("wb") as handle:
                        writer.write(handle)
                except ConversionError:
                    raise
                except Exception as exc:
                    raise ConversionError(f"Unable to repair '{pdf_path.name}': {exc}") from exc

            output_files.append(out_path)

        request.report_progress(100, "Done")
        return ConversionResult(True, output_files, f"Repaired {len(output_files)} PDF(s).")
