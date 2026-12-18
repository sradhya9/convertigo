"""PowerPoint conversion engine: PPT/PPTX to PDF, PPT to PPTX, and Slides to Images."""

from __future__ import annotations

from pathlib import Path
import tempfile

import pymupdf

from convertigo.config.constants import FileCategory
from convertigo.core.dependency_checker import (
    check_powerpoint_com_available,
    find_libreoffice_executable,
)
from convertigo.core.file_detector import classify_extension
from convertigo.engines.base import (
    BaseEngine,
    ConversionError,
    ConversionRequest,
    ConversionResult,
    convert_batch_via_libreoffice,
)
from convertigo.utils.logger import get_logger
from convertigo.utils.paths import build_safe_output_path

logger = get_logger("powerpoint_engine")

_PP_SAVE_AS_PDF = 32
_PP_SAVE_AS_PPTX = 24


class PowerPointEngine(BaseEngine):
    """Handles PPT/PPTX to PDF, PPT to PPTX, and Slides to Images offline."""

    supported_operations = ("ppt_to_pdf", "ppt_to_pptx", "slides_to_images")

    def execute(self, request: ConversionRequest) -> ConversionResult:
        ppts = [p for p in request.input_files if classify_extension(p) == FileCategory.POWERPOINT]
        if not ppts:
            raise ConversionError("No PowerPoint (.ppt or .pptx) files provided.")

        if request.operation_id == "ppt_to_pdf":
            return self._ppt_to_pdf(ppts, request)
        if request.operation_id == "ppt_to_pptx":
            return self._ppt_to_pptx(ppts, request)
        if request.operation_id == "slides_to_images":
            return self._slides_to_images(ppts, request)

        raise ConversionError(f"Unsupported PowerPoint operation: {request.operation_id}")

    def _ppt_to_pdf(self, ppts: list[Path], request: ConversionRequest) -> ConversionResult:
        soffice = find_libreoffice_executable()
        if soffice:
            outputs = convert_batch_via_libreoffice(
                soffice, ppts, "pdf", request.output_dir, request
            )
            return ConversionResult(
                True, outputs, f"Converted {len(outputs)} presentation(s) to PDF via LibreOffice."
            )

        if check_powerpoint_com_available():
            outputs = self._convert_via_powerpoint_com(ppts, request, _PP_SAVE_AS_PDF, ".pdf")
            return ConversionResult(
                True, outputs, f"Converted {len(outputs)} presentation(s) to PDF via PowerPoint."
            )

        raise ConversionError(
            "PPT/PPTX to PDF requires LibreOffice CLI (soffice.exe) or Microsoft PowerPoint installed locally."
        )

    def _ppt_to_pptx(self, ppts: list[Path], request: ConversionRequest) -> ConversionResult:
        legacy = [p for p in ppts if p.suffix.lower() == ".ppt"]
        if not legacy:
            raise ConversionError("PPT to PPTX requires at least one legacy .ppt file.")

        soffice = find_libreoffice_executable()
        if soffice:
            outputs = convert_batch_via_libreoffice(
                soffice, legacy, "pptx", request.output_dir, request
            )
            return ConversionResult(
                True, outputs, f"Converted {len(outputs)} PPT file(s) to PPTX via LibreOffice."
            )

        if check_powerpoint_com_available():
            outputs = self._convert_via_powerpoint_com(legacy, request, _PP_SAVE_AS_PPTX, ".pptx")
            return ConversionResult(
                True, outputs, f"Converted {len(outputs)} PPT file(s) to PPTX via PowerPoint."
            )

        raise ConversionError(
            "PPT to PPTX requires LibreOffice CLI (soffice.exe) or Microsoft PowerPoint installed locally."
        )

    def _slides_to_images(self, ppts: list[Path], request: ConversionRequest) -> ConversionResult:
        fmt = str(request.options.get("image_format", "PNG")).upper()
        if fmt not in ("PNG", "JPG"):
            fmt = "PNG"
        ext = ".png" if fmt == "PNG" else ".jpg"
        dpi = max(72, min(300, int(request.options.get("dpi", 150))))

        output_files: list[Path] = []
        with tempfile.TemporaryDirectory(prefix="convertigo_slides_") as tmp_dir:
            tmp_path = Path(tmp_dir)
            soffice = find_libreoffice_executable()
            if soffice:
                temp_pdfs = convert_batch_via_libreoffice(
                    soffice, ppts, "pdf", tmp_path, request
                )
            elif check_powerpoint_com_available():
                temp_pdfs = self._convert_via_powerpoint_com(
                    ppts,
                    ConversionRequest(
                        "ppt_to_pdf", ppts, tmp_path, cancel_event=request.cancel_event
                    ),
                    _PP_SAVE_AS_PDF,
                    ".pdf",
                )
            else:
                raise ConversionError(
                    "Slides to Images requires LibreOffice CLI (soffice.exe) or Microsoft PowerPoint installed locally."
                )

            for file_idx, (src_ppt, pdf_path) in enumerate(zip(ppts, temp_pdfs), start=1):
                doc = pymupdf.open(str(pdf_path))
                try:
                    total = len(doc)
                    width = max(2, len(str(total)))
                    for slide_idx, page in enumerate(doc, start=1):
                        request.check_cancelled()
                        pct = int(
                            50 + (((file_idx - 1) + slide_idx / max(1, total)) / len(ppts)) * 45
                        )
                        request.report_progress(
                            pct, f"Rendering {src_ppt.name} slide {slide_idx}/{total}..."
                        )
                        out_img = build_safe_output_path(
                            request.output_dir,
                            src_ppt.stem,
                            ext,
                            suffix_tag=f"_slide_{slide_idx:0{width}d}",
                        )
                        page.get_pixmap(dpi=dpi, alpha=False).save(str(out_img))
                        output_files.append(out_img)
                finally:
                    doc.close()

        request.report_progress(100, "Done")
        return ConversionResult(
            True, output_files, f"Exported {len(output_files)} slide image(s) ({fmt})."
        )

    def _convert_via_powerpoint_com(
        self,
        ppts: list[Path],
        request: ConversionRequest,
        pp_format: int,
        extension: str,
    ) -> list[Path]:
        import pythoncom
        import win32com.client

        pythoncom.CoInitialize()
        ppt_app = None
        output_files: list[Path] = []
        try:
            ppt_app = win32com.client.DispatchEx("PowerPoint.Application")
            for idx, ppt_path in enumerate(ppts, start=1):
                request.check_cancelled()
                request.report_progress(
                    int(((idx - 1) / len(ppts)) * 90), f"Converting {ppt_path.name} via PowerPoint..."
                )
                safe_dest = build_safe_output_path(request.output_dir, ppt_path.stem, extension)
                pres = None
                try:
                    pres = ppt_app.Presentations.Open(
                        str(ppt_path.resolve()), ReadOnly=True, WithWindow=False
                    )
                    pres.SaveAs(str(safe_dest.resolve()), pp_format)
                    output_files.append(safe_dest)
                finally:
                    if pres is not None:
                        pres.Close()
        except Exception as exc:
            logger.exception("PowerPoint COM conversion failed")
            raise ConversionError(f"Microsoft PowerPoint conversion failed: {exc}") from exc
        finally:
            if ppt_app is not None:
                try:
                    ppt_app.Quit()
                except Exception:
                    pass
            pythoncom.CoUninitialize()

        request.report_progress(100, "Done")
        return output_files
