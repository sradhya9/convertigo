"""Safe output path resolution that never overwrites existing or original files."""

from __future__ import annotations

from pathlib import Path


def resolve_output_dir(
    source_files: list[Path],
    output_mode: str = "same_folder",
    custom_output_dir: str | Path | None = None,
) -> Path:
    """Determine target directory for converted files."""
    if output_mode == "custom_folder" and custom_output_dir:
        target = Path(custom_output_dir)
        target.mkdir(parents=True, exist_ok=True)
        return target

    if source_files:
        return source_files[0].parent
    return Path.home() / "Documents"


def ensure_unique_path(candidate: Path) -> Path:
    """Return a non-colliding file path by appending (1), (2), ... if needed."""
    if not candidate.exists():
        return candidate

    stem = candidate.stem
    suffix = candidate.suffix
    parent = candidate.parent
    index = 1
    while True:
        next_candidate = parent / f"{stem} ({index}){suffix}"
        if not next_candidate.exists():
            return next_candidate
        index += 1


def build_safe_output_path(
    output_dir: Path,
    stem: str,
    extension: str,
    suffix_tag: str = "",
) -> Path:
    """Construct a safe, non-overwriting file path inside output_dir."""
    output_dir.mkdir(parents=True, exist_ok=True)
    clean_ext = extension if extension.startswith(".") else f".{extension}"
    filename = f"{stem}{suffix_tag}{clean_ext}"
    return ensure_unique_path(output_dir / filename)
