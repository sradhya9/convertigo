"""File type detection and batch classification."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from convertigo.config.constants import EXTENSION_TO_CATEGORY, FileCategory


@dataclass(frozen=True)
class DetectedFiles:
    """Normalized summary of a dragged file batch."""

    files: list[Path]
    categories: dict[Path, FileCategory]
    unique_categories: set[FileCategory]
    extensions: set[str]

    @property
    def count(self) -> int:
        return len(self.files)

    @property
    def is_empty(self) -> bool:
        return len(self.files) == 0

    @property
    def is_homogeneous(self) -> bool:
        return len(self.unique_categories) == 1

    @property
    def primary_category(self) -> FileCategory:
        if len(self.unique_categories) == 1:
            return next(iter(self.unique_categories))
        return FileCategory.UNKNOWN

    def files_of(self, category: FileCategory) -> list[Path]:
        return [p for p in self.files if self.categories.get(p) == category]


def classify_extension(path: Path) -> FileCategory:
    """Map a file suffix to a known FileCategory."""
    return EXTENSION_TO_CATEGORY.get(path.suffix.lower(), FileCategory.UNKNOWN)


def detect_files(paths: Iterable[str | Path], require_exists: bool = True) -> DetectedFiles:
    """Filter valid files and classify them into FileCategory values."""
    normalized: list[Path] = []
    seen: set[Path] = set()
    categories: dict[Path, FileCategory] = {}
    unique_categories: set[FileCategory] = set()
    extensions: set[str] = set()

    for raw in paths:
        path = Path(raw)
        if require_exists and not (path.exists() and path.is_file()):
            continue
        if not require_exists and path.suffix == "":
            continue
        resolved = path.resolve() if path.exists() else path
        if resolved in seen:
            continue
        seen.add(resolved)
        cat = classify_extension(resolved)
        normalized.append(resolved)
        categories[resolved] = cat
        unique_categories.add(cat)
        if resolved.suffix:
            extensions.add(resolved.suffix.lower())

    return DetectedFiles(
        files=normalized,
        categories=categories,
        unique_categories=unique_categories,
        extensions=extensions,
    )
