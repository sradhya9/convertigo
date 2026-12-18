"""Background conversion execution, progress reporting, cancellation, and history logging."""

from __future__ import annotations

from pathlib import Path
import threading
import time
from typing import Any

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal

from convertigo.config.constants import OPERATIONS
from convertigo.config.settings import HistoryStore, PreferencesManager
from convertigo.engines.base import (
    BaseEngine,
    ConversionCancelled,
    ConversionError,
    ConversionRequest,
    ConversionResult,
)
from convertigo.engines.excel_engine import ExcelEngine
from convertigo.engines.image_engine import ImageEngine
from convertigo.engines.pdf_engine import PdfEngine
from convertigo.engines.powerpoint_engine import PowerPointEngine
from convertigo.engines.word_engine import WordEngine
from convertigo.utils.logger import get_logger
from convertigo.utils.paths import resolve_output_dir

logger = get_logger("conversion_manager")


class _WorkerSignals(QObject):
    progress = Signal(str, int, str)  # operation_id, percent, status_text
    finished = Signal(str, object)  # operation_id, ConversionResult
    failed = Signal(str, str)  # operation_id, error_message
    cancelled = Signal(str, str)  # operation_id, message


class ConversionWorker(QRunnable):
    """QRunnable executing a single ConversionRequest off the UI thread."""

    def __init__(self, engine: BaseEngine, request: ConversionRequest) -> None:
        super().__init__()
        self.engine = engine
        self.signals = _WorkerSignals()
        self.request = ConversionRequest(
            operation_id=request.operation_id,
            input_files=request.input_files,
            output_dir=request.output_dir,
            options=request.options,
            cancel_event=request.cancel_event,
            progress_callback=lambda pct, msg: self.signals.progress.emit(
                request.operation_id, pct, msg
            ),
        )

    def run(self) -> None:
        try:
            result = self.engine.execute(self.request)
            self.signals.finished.emit(self.request.operation_id, result)
        except ConversionCancelled as exc:
            self.signals.cancelled.emit(self.request.operation_id, str(exc))
        except ConversionError as exc:
            self.signals.failed.emit(self.request.operation_id, str(exc))
        except Exception as exc:  # pragma: no cover - defensive guard
            logger.exception("Unhandled error in conversion worker")
            self.signals.failed.emit(self.request.operation_id, f"Unexpected error: {exc}")


class ConversionManager(QObject):
    """Routes conversion requests to engines, tracks progress/cancel, and records history."""

    conversion_started = Signal(str, str)  # operation_id, operation_label
    conversion_progress = Signal(str, int, str)  # operation_id, percent, status_text
    conversion_completed = Signal(str, object)  # operation_id, ConversionResult
    conversion_failed = Signal(str, str)  # operation_id, error_message
    conversion_cancelled = Signal(str, str)  # operation_id, message

    def __init__(
        self,
        prefs_manager: PreferencesManager,
        history_store: HistoryStore,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.prefs_manager = prefs_manager
        self.history_store = history_store
        self.thread_pool = QThreadPool.globalInstance()
        self._active_workers: dict[ConversionWorker, threading.Event] = {}

        self._engines: dict[str, BaseEngine] = {}
        for engine in (
            PdfEngine(),
            ImageEngine(),
            WordEngine(),
            ExcelEngine(),
            PowerPointEngine(),
        ):
            for op_id in engine.supported_operations:
                self._engines[op_id] = engine

    def supports(self, operation_id: str) -> bool:
        return operation_id in self._engines

    def cancel_active(self) -> None:
        """Request cooperative cancellation of all active conversions."""
        for cancel_event in list(self._active_workers.values()):
            cancel_event.set()

    def submit(
        self,
        operation_id: str,
        input_files: list[Path],
        options: dict[str, Any] | None = None,
    ) -> bool:
        """Schedule a conversion on the background thread pool."""
        engine = self._engines.get(operation_id)
        if engine is None:
            msg = f"Operation '{operation_id}' is not supported."
            self.conversion_failed.emit(operation_id, msg)
            return False

        if not input_files:
            self.conversion_failed.emit(operation_id, "No valid input files provided.")
            return False

        prefs = self.prefs_manager.preferences
        output_dir = resolve_output_dir(
            input_files,
            output_mode=prefs.output_mode,
            custom_output_dir=prefs.custom_output_dir,
        )
        merged_options = {"image_quality": prefs.image_quality}
        if options:
            merged_options.update(options)

        cancel_event = threading.Event()
        request = ConversionRequest(
            operation_id=operation_id,
            input_files=list(input_files),
            output_dir=output_dir,
            options=merged_options,
            cancel_event=cancel_event,
        )
        op_spec = OPERATIONS.get(operation_id)
        op_label = op_spec.label if op_spec else operation_id

        start_ts = time.perf_counter()
        worker = ConversionWorker(engine, request)
        self._active_workers[worker] = cancel_event

        def on_progress(op_id: str, pct: int, text: str) -> None:
            self.conversion_progress.emit(op_id, pct, text)

        def on_finished(op_id: str, result: ConversionResult) -> None:
            self._active_workers.pop(worker, None)
            duration_ms = int((time.perf_counter() - start_ts) * 1000)
            self.history_store.add_record(
                operation_id=op_id,
                operation_label=op_label,
                input_files=request.input_files,
                output_files=result.output_files,
                status="success",
                duration_ms=duration_ms,
            )
            self.conversion_completed.emit(op_id, result)

        def on_failed(op_id: str, error_msg: str) -> None:
            self._active_workers.pop(worker, None)
            duration_ms = int((time.perf_counter() - start_ts) * 1000)
            self.history_store.add_record(
                operation_id=op_id,
                operation_label=op_label,
                input_files=request.input_files,
                output_files=[],
                status="failed",
                error_message=error_msg,
                duration_ms=duration_ms,
            )
            self.conversion_failed.emit(op_id, error_msg)

        def on_cancelled(op_id: str, msg: str) -> None:
            self._active_workers.pop(worker, None)
            duration_ms = int((time.perf_counter() - start_ts) * 1000)
            self.history_store.add_record(
                operation_id=op_id,
                operation_label=op_label,
                input_files=request.input_files,
                output_files=[],
                status="cancelled",
                error_message=msg,
                duration_ms=duration_ms,
            )
            self.conversion_cancelled.emit(op_id, msg)

        worker.signals.progress.connect(on_progress)
        worker.signals.finished.connect(on_finished)
        worker.signals.failed.connect(on_failed)
        worker.signals.cancelled.connect(on_cancelled)
        self.conversion_started.emit(operation_id, op_label)
        self.thread_pool.start(worker)
        return True
