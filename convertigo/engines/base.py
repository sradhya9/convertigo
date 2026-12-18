"""Base abstractions, cancellation, progress reporting, and shared LibreOffice runner."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from typing import Any, Callable

from convertigo.utils.paths import build_safe_output_path


class ConversionError(Exception):
    """Raised when a conversion fails validation or execution."""


class ConversionCancelled(ConversionError):
    """Raised when an in-progress conversion is cancelled by the user."""


ProgressCallback = Callable[[int, str], None]


@dataclass(frozen=True)
class ConversionRequest:
    """Parameters passed to a conversion engine."""

    operation_id: str
    input_files: list[Path]
    output_dir: Path
    options: dict[str, Any] = field(default_factory=dict)
    cancel_event: threading.Event | None = None
    progress_callback: ProgressCallback | None = None

    def check_cancelled(self) -> None:
        if self.cancel_event is not None and self.cancel_event.is_set():
            raise ConversionCancelled("Conversion cancelled by user.")

    def report_progress(self, percent: int, message: str) -> None:
        if self.progress_callback is not None:
            clamped = max(0, min(100, int(percent)))
            self.progress_callback(clamped, message)


@dataclass(frozen=True)
class ConversionResult:
    """Outcome of a completed conversion operation."""

    success: bool
    output_files: list[Path]
    message: str
    error: str = ""


class BaseEngine(ABC):
    """Abstract base class for format-specific conversion engines."""

    supported_operations: tuple[str, ...] = ()

    @abstractmethod
    def execute(self, request: ConversionRequest) -> ConversionResult:
        """Perform the requested conversion synchronously on a worker thread."""


def run_cancellable_subprocess(
    cmd: list[str],
    request: ConversionRequest,
    timeout: int = 180,
) -> subprocess.CompletedProcess[str]:
    """Execute a CLI command while polling request.cancel_event for cooperative cancellation."""
    creation_flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        creationflags=creation_flags,
    )
    deadline = time.monotonic() + timeout
    while proc.poll() is None:
        if request.cancel_event is not None and request.cancel_event.is_set():
            proc.terminate()
            try:
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                proc.kill()
            raise ConversionCancelled("Conversion cancelled by user.")
        if time.monotonic() > deadline:
            proc.kill()
            raise ConversionError(f"Command timed out after {timeout}s: {cmd[0]}")
        time.sleep(0.08)

    stdout, stderr = proc.communicate()
    return subprocess.CompletedProcess(cmd, proc.returncode, stdout=stdout, stderr=stderr)


def convert_batch_via_libreoffice(
    soffice_path: str,
    files: list[Path],
    target_format: str,
    output_dir: Path,
    request: ConversionRequest,
    suffix_tag: str = "",
) -> list[Path]:
    """Convert one or more files using isolated headless LibreOffice CLI into unique outputs."""
    ext = f".{target_format.lower().lstrip('.')}"
    output_files: list[Path] = []
    total = len(files)

    with tempfile.TemporaryDirectory(prefix="convertigo_lo_") as tmp_dir:
        tmp_path = Path(tmp_dir)
        profile_uri = (tmp_path / "lo_profile").as_uri()
        for idx, src_path in enumerate(files, start=1):
            request.check_cancelled()
            request.report_progress(
                int(((idx - 1) / max(1, total)) * 90),
                f"Converting {src_path.name} ({idx}/{total})...",
            )
            cmd = [
                soffice_path,
                "--headless",
                "--norestore",
                f"-env:UserInstallation={profile_uri}",
                "--convert-to",
                target_format,
                "--outdir",
                str(tmp_path),
                str(src_path),
            ]
            proc = run_cancellable_subprocess(cmd, request, timeout=180)
            produced = tmp_path / f"{src_path.stem}{ext}"
            if proc.returncode != 0 or not produced.exists():
                detail = (proc.stderr or proc.stdout or "").strip()
                raise ConversionError(
                    f"LibreOffice failed for {src_path.name}: {detail or 'unknown error'}"
                )

            safe_dest = build_safe_output_path(
                output_dir, src_path.stem, ext, suffix_tag=suffix_tag
            )
            shutil.move(str(produced), str(safe_dest))
            output_files.append(safe_dest)

    request.report_progress(100, "Done")
    return output_files
