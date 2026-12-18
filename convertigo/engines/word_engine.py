"""Word tools engine: Word to PDF, Word to TXT, DOC to DOCX, and image extraction."""

from __future__ import annotations

from pathlib import Path
import shutil
import tempfile
import zipfile

import docx

from convertigo.config.constants import FileCategory
from convertigo.core.dependency_checker import check_word_com_available, find_libreoffice_executable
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

logger = get_logger("word_engine")

_WD_FORMAT_PDF = 17
_WD_FORMAT_DOCX = 16
_WD_FORMAT_TEXT = 7


class WordEngine(BaseEngine):
    """Handles Word conversions and embedded image extraction offline."""

    supported_operations = (
        "word_to_pdf",
        "word_to_txt",
        "doc_to_docx",
        "word_extract_images",
    )

    def execute(self, request: ConversionRequest) -> ConversionResult:
        docs = [p for p in request.input_files if classify_extension(p) == FileCategory.WORD]
        if not docs:
            raise ConversionError("No Word (.doc or .docx) files provided.")

        if request.operation_id == "word_to_pdf":
            return self._word_to_pdf(docs, request)
        if request.operation_id == "word_to_txt":
            return self._word_to_txt(docs, request)
        if request.operation_id == "doc_to_docx":
            return self._doc_to_docx(docs, request)
        if request.operation_id == "word_extract_images":
            return self._extract_images(docs, request)

        raise ConversionError(f"Unsupported Word operation: {request.operation_id}")

    def _word_to_pdf(self, docs: list[Path], request: ConversionRequest) -> ConversionResult:
        soffice = find_libreoffice_executable()
        if soffice:
            outputs = convert_batch_via_libreoffice(
                soffice, docs, "pdf", request.output_dir, request
            )
            return ConversionResult(
                True, outputs, f"Converted {len(outputs)} Word document(s) to PDF via LibreOffice."
            )

        if check_word_com_available():
            outputs = self._convert_via_word_com(docs, request, _WD_FORMAT_PDF, ".pdf")
            return ConversionResult(
                True, outputs, f"Converted {len(outputs)} Word document(s) to PDF via Microsoft Word."
            )

        raise ConversionError(
            "Word-to-PDF requires LibreOffice CLI (soffice.exe) or Microsoft Word installed locally."
        )

    def _word_to_txt(self, docs: list[Path], request: ConversionRequest) -> ConversionResult:
        output_files: list[Path] = []
        legacy_docs: list[Path] = []

        for idx, doc_path in enumerate(docs, start=1):
            request.check_cancelled()
            request.report_progress(
                int(((idx - 1) / len(docs)) * 85), f"Extracting text from {doc_path.name}..."
            )
            if doc_path.suffix.lower() == ".docx":
                loaded = docx.Document(str(doc_path))
                lines: list[str] = [p.text for p in loaded.paragraphs if p.text]
                for table in loaded.tables:
                    for row in table.rows:
                        row_text = "\t".join(cell.text.strip() for cell in row.cells)
                        if row_text.strip():
                            lines.append(row_text)
                out_path = build_safe_output_path(request.output_dir, doc_path.stem, ".txt")
                out_path.write_text("\n".join(lines), encoding="utf-8")
                output_files.append(out_path)
            else:
                legacy_docs.append(doc_path)

        if legacy_docs:
            soffice = find_libreoffice_executable()
            if soffice:
                output_files.extend(
                    convert_batch_via_libreoffice(
                        soffice, legacy_docs, "txt:Text", request.output_dir, request
                    )
                )
            elif check_word_com_available():
                output_files.extend(
                    self._convert_via_word_com(legacy_docs, request, _WD_FORMAT_TEXT, ".txt")
                )
            else:
                raise ConversionError(
                    "Legacy .doc text extraction requires LibreOffice CLI or Microsoft Word."
                )

        request.report_progress(100, "Done")
        return ConversionResult(
            True, output_files, f"Extracted text from {len(output_files)} Word document(s)."
        )

    def _doc_to_docx(self, docs: list[Path], request: ConversionRequest) -> ConversionResult:
        legacy = [p for p in docs if p.suffix.lower() == ".doc"]
        if not legacy:
            raise ConversionError("DOC to DOCX requires at least one legacy .doc file.")

        soffice = find_libreoffice_executable()
        if soffice:
            outputs = convert_batch_via_libreoffice(
                soffice, legacy, "docx", request.output_dir, request
            )
            return ConversionResult(
                True, outputs, f"Converted {len(outputs)} DOC file(s) to DOCX via LibreOffice."
            )

        if check_word_com_available():
            outputs = self._convert_via_word_com(legacy, request, _WD_FORMAT_DOCX, ".docx")
            return ConversionResult(
                True, outputs, f"Converted {len(outputs)} DOC file(s) to DOCX via Microsoft Word."
            )

        raise ConversionError(
            "DOC to DOCX requires LibreOffice CLI (soffice.exe) or Microsoft Word installed locally."
        )

    def _extract_images(self, docs: list[Path], request: ConversionRequest) -> ConversionResult:
        output_files: list[Path] = []

        with tempfile.TemporaryDirectory(prefix="convertigo_wimg_") as tmp_dir:
            tmp_path = Path(tmp_dir)
            for idx, doc_path in enumerate(docs, start=1):
                request.check_cancelled()
                request.report_progress(
                    int(((idx - 1) / len(docs)) * 90), f"Extracting images from {doc_path.name}..."
                )
                docx_source = doc_path
                if doc_path.suffix.lower() == ".doc":
                    soffice = find_libreoffice_executable()
                    if soffice:
                        converted = convert_batch_via_libreoffice(
                            soffice, [doc_path], "docx", tmp_path, request
                        )
                        docx_source = converted[0]
                    elif check_word_com_available():
                        converted = self._convert_via_word_com(
                            [doc_path],
                            ConversionRequest("doc_to_docx", [doc_path], tmp_path, cancel_event=request.cancel_event),
                            _WD_FORMAT_DOCX,
                            ".docx",
                        )
                        docx_source = converted[0]
                    else:
                        raise ConversionError(
                            f"Extracting images from legacy .doc '{doc_path.name}' requires LibreOffice CLI or Word."
                        )

                try:
                    with zipfile.ZipFile(docx_source, "r") as zf:
                        media_entries = sorted(
                            name
                            for name in zf.namelist()
                            if name.startswith("word/media/") and not name.endswith("/")
                        )
                        for img_idx, entry in enumerate(media_entries, start=1):
                            request.check_cancelled()
                            suffix = Path(entry).suffix.lower() or ".png"
                            out_path = build_safe_output_path(
                                request.output_dir,
                                doc_path.stem,
                                suffix,
                                suffix_tag=f"_img_{img_idx:02d}",
                            )
                            with zf.open(entry) as src_stream, out_path.open("wb") as dst_stream:
                                shutil.copyfileobj(src_stream, dst_stream)
                            output_files.append(out_path)
                except zipfile.BadZipFile as exc:
                    raise ConversionError(f"Corrupted DOCX archive '{docx_source.name}': {exc}") from exc

        if not output_files:
            raise ConversionError("No embedded images were found in the selected Word document(s).")

        request.report_progress(100, "Done")
        return ConversionResult(
            True, output_files, f"Extracted {len(output_files)} embedded image(s)."
        )

    def _convert_via_word_com(
        self,
        docs: list[Path],
        request: ConversionRequest,
        wd_format: int,
        extension: str,
    ) -> list[Path]:
        import pythoncom
        import win32com.client

        pythoncom.CoInitialize()
        word_app = None
        output_files: list[Path] = []
        try:
            word_app = win32com.client.DispatchEx("Word.Application")
            word_app.Visible = False
            word_app.DisplayAlerts = 0

            for idx, doc_path in enumerate(docs, start=1):
                request.check_cancelled()
                request.report_progress(
                    int(((idx - 1) / len(docs)) * 90), f"Converting {doc_path.name} via Word..."
                )
                safe_dest = build_safe_output_path(request.output_dir, doc_path.stem, extension)
                document = None
                try:
                    document = word_app.Documents.Open(
                        str(doc_path.resolve()),
                        ConfirmConversions=False,
                        ReadOnly=True,
                        AddToRecentFiles=False,
                    )
                    document.SaveAs2(str(safe_dest.resolve()), FileFormat=wd_format)
                    output_files.append(safe_dest)
                finally:
                    if document is not None:
                        document.Close(SaveChanges=False)
        except Exception as exc:
            logger.exception("Word COM conversion failed")
            raise ConversionError(f"Microsoft Word conversion failed: {exc}") from exc
        finally:
            if word_app is not None:
                try:
                    word_app.Quit(SaveChanges=False)
                except Exception:
                    pass
            pythoncom.CoUninitialize()

        request.report_progress(100, "Done")
        return output_files
