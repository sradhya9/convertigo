"""Excel and CSV conversion engine powered by openpyxl, PyMuPDF, and LibreOffice CLI."""

from __future__ import annotations

import csv
import html
from pathlib import Path

import openpyxl
from openpyxl.styles import Font
import pymupdf

from convertigo.config.constants import FileCategory
from convertigo.core.dependency_checker import find_libreoffice_executable
from convertigo.core.file_detector import classify_extension
from convertigo.engines.base import (
    BaseEngine,
    ConversionError,
    ConversionRequest,
    ConversionResult,
    convert_batch_via_libreoffice,
)
from convertigo.utils.paths import build_safe_output_path


class ExcelEngine(BaseEngine):
    """Handles Excel to PDF, Excel to CSV, and CSV to Excel conversions."""

    supported_operations = ("excel_to_pdf", "excel_to_csv", "csv_to_excel")

    def execute(self, request: ConversionRequest) -> ConversionResult:
        if request.operation_id == "excel_to_pdf":
            sheets = [p for p in request.input_files if classify_extension(p) == FileCategory.EXCEL]
            if not sheets:
                raise ConversionError("No Excel (.xls or .xlsx) files provided.")
            return self._excel_to_pdf(sheets, request)

        if request.operation_id == "excel_to_csv":
            sheets = [p for p in request.input_files if classify_extension(p) == FileCategory.EXCEL]
            if not sheets:
                raise ConversionError("No Excel (.xls or .xlsx) files provided.")
            return self._excel_to_csv(sheets, request)

        if request.operation_id == "csv_to_excel":
            csvs = [p for p in request.input_files if classify_extension(p) == FileCategory.CSV]
            if not csvs:
                raise ConversionError("No CSV files provided.")
            return self._csv_to_excel(csvs, request)

        raise ConversionError(f"Unsupported Excel/CSV operation: {request.operation_id}")

    def _excel_to_pdf(self, sheets: list[Path], request: ConversionRequest) -> ConversionResult:
        soffice = find_libreoffice_executable()
        if soffice:
            outputs = convert_batch_via_libreoffice(
                soffice, sheets, "pdf", request.output_dir, request
            )
            return ConversionResult(
                True, outputs, f"Converted {len(outputs)} Excel file(s) to PDF via LibreOffice."
            )

        # Pure-Python fallback for .xlsx using openpyxl + PyMuPDF Story HTML renderer
        output_files: list[Path] = []
        for idx, sheet_path in enumerate(sheets, start=1):
            request.check_cancelled()
            request.report_progress(
                int(((idx - 1) / len(sheets)) * 90), f"Rendering {sheet_path.name} to PDF..."
            )
            if sheet_path.suffix.lower() != ".xlsx":
                raise ConversionError(
                    f"Legacy '{sheet_path.name}' (.xls) requires LibreOffice CLI installed locally."
                )
            output_files.append(self._render_xlsx_to_pdf_fallback(sheet_path, request))

        request.report_progress(100, "Done")
        return ConversionResult(
            True, output_files, f"Exported {len(output_files)} Excel workbook(s) to PDF."
        )

    @staticmethod
    def _render_xlsx_to_pdf_fallback(xlsx_path: Path, request: ConversionRequest) -> Path:
        try:
            wb = openpyxl.load_workbook(xlsx_path, data_only=True, read_only=True)
        except Exception as exc:
            raise ConversionError(f"Unable to read workbook '{xlsx_path.name}': {exc}") from exc

        try:
            html_parts = [
                "<html><head><style>",
                "body { font-family: sans-serif; font-size: 9pt; }",
                "h2 { margin: 10px 0 6px 0; color: #1e293b; font-size: 11pt; }",
                "table { border-collapse: collapse; width: 100%; margin-bottom: 14px; }",
                "th, td { border: 1px solid #cbd5e1; padding: 4px 6px; text-align: left; }",
                "tr:first-child td { background-color: #f1f5f9; font-weight: bold; }",
                "</style></head><body>",
            ]
            for sheet_name in wb.sheetnames:
                request.check_cancelled()
                ws = wb[sheet_name]
                html_parts.append(f"<h2>{html.escape(sheet_name)}</h2><table>")
                has_rows = False
                for row in ws.iter_rows(values_only=True):
                    if all(cell is None for cell in row):
                        continue
                    has_rows = True
                    html_parts.append("<tr>")
                    for cell in row:
                        val = "" if cell is None else html.escape(str(cell))
                        html_parts.append(f"<td>{val}</td>")
                    html_parts.append("</tr>")
                if not has_rows:
                    html_parts.append("<tr><td><i>(Empty sheet)</i></td></tr>")
                html_parts.append("</table>")
            html_parts.append("</body></html>")
        finally:
            wb.close()

        out_path = build_safe_output_path(request.output_dir, xlsx_path.stem, ".pdf")
        story = pymupdf.Story(html="".join(html_parts))
        mediabox = pymupdf.paper_rect("a4-l")
        where = mediabox + (28, 28, -28, -28)
        writer = pymupdf.DocumentWriter(str(out_path))
        try:
            more = 1
            while more:
                request.check_cancelled()
                dev = writer.begin_page(mediabox)
                more, _ = story.place(where)
                story.draw(dev, None)
                writer.end_page()
        finally:
            writer.close()
        return out_path

    def _excel_to_csv(self, sheets: list[Path], request: ConversionRequest) -> ConversionResult:
        output_files: list[Path] = []
        legacy_xls: list[Path] = []

        for idx, sheet_path in enumerate(sheets, start=1):
            request.check_cancelled()
            request.report_progress(
                int(((idx - 1) / len(sheets)) * 85), f"Exporting {sheet_path.name} to CSV..."
            )
            if sheet_path.suffix.lower() != ".xlsx":
                legacy_xls.append(sheet_path)
                continue

            try:
                wb = openpyxl.load_workbook(sheet_path, data_only=True, read_only=True)
            except Exception as exc:
                raise ConversionError(f"Unable to read workbook '{sheet_path.name}': {exc}") from exc

            try:
                sheet_names = wb.sheetnames
                multi = len(sheet_names) > 1
                for s_name in sheet_names:
                    request.check_cancelled()
                    ws = wb[s_name]
                    safe_sheet = "".join(c if c.isalnum() or c in "-_" else "_" for c in s_name)
                    suffix_tag = f"_{safe_sheet}" if multi else ""
                    out_csv = build_safe_output_path(
                        request.output_dir, sheet_path.stem, ".csv", suffix_tag=suffix_tag
                    )
                    with out_csv.open("w", newline="", encoding="utf-8-sig") as handle:
                        csv_writer = csv.writer(handle)
                        for row in ws.iter_rows(values_only=True):
                            csv_writer.writerow(["" if v is None else v for v in row])
                    output_files.append(out_csv)
            finally:
                wb.close()

        if legacy_xls:
            soffice = find_libreoffice_executable()
            if not soffice:
                raise ConversionError("Legacy .xls to CSV conversion requires LibreOffice CLI.")
            output_files.extend(
                convert_batch_via_libreoffice(
                    soffice, legacy_xls, "csv", request.output_dir, request
                )
            )

        request.report_progress(100, "Done")
        return ConversionResult(
            True, output_files, f"Exported {len(output_files)} CSV file(s)."
        )

    def _csv_to_excel(self, csvs: list[Path], request: ConversionRequest) -> ConversionResult:
        output_files: list[Path] = []

        for idx, csv_path in enumerate(csvs, start=1):
            request.check_cancelled()
            request.report_progress(
                int(((idx - 1) / len(csvs)) * 90), f"Converting {csv_path.name} to XLSX..."
            )
            raw_text = csv_path.read_text(encoding="utf-8-sig", errors="replace")
            sample = raw_text[:4096]
            try:
                dialect = csv.Sniffer().sniff(sample) if sample.strip() else csv.excel
            except csv.Error:
                dialect = csv.excel

            wb = openpyxl.Workbook()
            ws = wb.active
            ws.title = csv_path.stem[:31] or "Sheet1"

            reader = csv.reader(raw_text.splitlines(), dialect)
            col_widths: dict[int, int] = {}
            for row_idx, row in enumerate(reader, start=1):
                request.check_cancelled()
                for col_idx, value in enumerate(row, start=1):
                    cell = ws.cell(row=row_idx, column=col_idx, value=value)
                    if row_idx == 1:
                        cell.font = Font(bold=True)
                    col_widths[col_idx] = max(col_widths.get(col_idx, 8), min(48, len(value) + 3))

            for col_idx, width in col_widths.items():
                col_letter = openpyxl.utils.get_column_letter(col_idx)
                ws.column_dimensions[col_letter].width = width

            out_xlsx = build_safe_output_path(request.output_dir, csv_path.stem, ".xlsx")
            wb.save(out_xlsx)
            wb.close()
            output_files.append(out_xlsx)

        request.report_progress(100, "Done")
        return ConversionResult(
            True, output_files, f"Converted {len(output_files)} CSV file(s) to Excel (.xlsx)."
        )
