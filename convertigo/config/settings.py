"""Local JSON preferences and SQLite conversion history."""

from __future__ import annotations

from contextlib import closing
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
from typing import Any, Iterator
from contextlib import contextmanager

from convertigo.config.constants import HISTORY_DB_FILE, PREFERENCES_FILE


@dataclass
class AppPreferences:
    """User-configurable settings stored locally in JSON."""

    enabled: bool = True
    theme: str = "system"  # "system" | "light" | "dark"
    activation_mode: str = "ctrl_drag"  # "ctrl_drag" | "manual_only"
    output_mode: str = "same_folder"  # "same_folder" | "custom_folder"
    custom_output_dir: str = ""
    show_notifications: bool = True
    image_quality: int = 90
    open_output_folder: bool = False
    radial_radius: int = 155


class PreferencesManager:
    """Loads and saves AppPreferences to a local JSON file."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or PREFERENCES_FILE
        self._prefs = self.load()

    @property
    def preferences(self) -> AppPreferences:
        return self._prefs

    def load(self) -> AppPreferences:
        if not self.path.exists():
            return AppPreferences()
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            valid_fields = {k: raw[k] for k in AppPreferences.__dataclass_fields__ if k in raw}
            if valid_fields.get("activation_mode") == "auto":
                valid_fields["activation_mode"] = "ctrl_drag"
            return AppPreferences(**valid_fields)
        except (OSError, json.JSONDecodeError, TypeError):
            return AppPreferences()

    def save(self, prefs: AppPreferences | None = None) -> AppPreferences:
        if prefs is not None:
            self._prefs = prefs
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(asdict(self._prefs), indent=2), encoding="utf-8")
        return self._prefs

    def update(self, **kwargs: Any) -> AppPreferences:
        data = asdict(self._prefs)
        for key, value in kwargs.items():
            if key in data:
                data[key] = value
        self._prefs = AppPreferences(**data)
        return self.save()


@dataclass(frozen=True)
class HistoryRecord:
    """Represents one completed or failed conversion entry."""

    id: int
    created_at: str
    operation_id: str
    operation_label: str
    input_files: list[str]
    output_files: list[str]
    status: str
    error_message: str
    duration_ms: int


class HistoryStore:
    """SQLite-backed local store for conversion history."""

    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = db_path or HISTORY_DB_FILE
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        with closing(sqlite3.connect(self.db_path)) as conn:
            yield conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS conversions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_at TEXT NOT NULL,
                    operation_id TEXT NOT NULL,
                    operation_label TEXT NOT NULL,
                    input_files TEXT NOT NULL,
                    output_files TEXT NOT NULL,
                    status TEXT NOT NULL,
                    error_message TEXT NOT NULL DEFAULT '',
                    duration_ms INTEGER NOT NULL DEFAULT 0
                )
                """
            )
            conn.commit()

    def add_record(
        self,
        operation_id: str,
        operation_label: str,
        input_files: list[Path | str],
        output_files: list[Path | str],
        status: str,
        error_message: str = "",
        duration_ms: int = 0,
    ) -> int:
        created_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        inputs_json = json.dumps([str(p) for p in input_files])
        outputs_json = json.dumps([str(p) for p in output_files])

        with self._connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO conversions (
                    created_at, operation_id, operation_label,
                    input_files, output_files, status, error_message, duration_ms
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    created_at,
                    operation_id,
                    operation_label,
                    inputs_json,
                    outputs_json,
                    status,
                    error_message,
                    duration_ms,
                ),
            )
            conn.commit()
            return int(cursor.lastrowid or 0)

    def list_recent(self, limit: int = 50) -> list[HistoryRecord]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, created_at, operation_id, operation_label,
                       input_files, output_files, status, error_message, duration_ms
                FROM conversions
                ORDER BY id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()

        records: list[HistoryRecord] = []
        for row in rows:
            records.append(
                HistoryRecord(
                    id=row[0],
                    created_at=row[1],
                    operation_id=row[2],
                    operation_label=row[3],
                    input_files=json.loads(row[4]),
                    output_files=json.loads(row[5]),
                    status=row[6],
                    error_message=row[7],
                    duration_ms=row[8],
                )
            )
        return records

    def clear(self) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM conversions")
            conn.commit()
