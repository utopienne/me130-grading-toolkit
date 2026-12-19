"""Persistent grade values for the grading UI.

The browser app stores edits in ``grades.json`` inside the batch directory and
also keeps ``grading_sheet.csv`` in sync so the sheet remains useful to someone
who prefers Excel.  The JSON file survives a rebuild of the batch PDFs.
"""

from __future__ import annotations

import csv
import io
import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable

FLAG_OPTIONS = ("Missing", "Blank", "Ref")


def empty_grade() -> dict[str, Any]:
    return {
        "score": "",
        "comments": "",
        "flags": [],
        "grader": "",
        "updated_at": "",
    }


def normalize_grade(record: dict[str, Any] | None) -> dict[str, Any]:
    record = record or {}
    flags = record.get("flags", [])
    if isinstance(flags, str):
        flags = [part.strip() for part in flags.split(";") if part.strip()]
    elif not isinstance(flags, list):
        flags = []
    return {
        "score": "" if record.get("score") is None else str(record.get("score")).strip(),
        "comments": "" if record.get("comments") is None else str(record.get("comments")),
        "flags": [str(flag).strip() for flag in flags if str(flag).strip()],
        "grader": str(record.get("grader") or ""),
        "updated_at": str(record.get("updated_at") or ""),
    }


def parse_flags(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(v).strip() for v in value if str(v).strip()]
    if isinstance(value, str):
        return [part.strip() for part in value.split(";") if part.strip()]
    return []


def flags_to_text(flags: Iterable[str]) -> str:
    return "; ".join(parse_flags(list(flags)))


def _atomic_json_write(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_name(path.name + ".tmp")
    with temp_path.open("w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2, ensure_ascii=False)
        handle.write("\n")
    os.replace(temp_path, path)


def grade_store_path(batch_dir: str | Path) -> Path:
    return Path(batch_dir) / "grades.json"


def sheet_path(batch_dir: str | Path) -> Path:
    return Path(batch_dir) / "grading_sheet.csv"


def decode_text_file(path: str | Path) -> str:
    """Decode a CSV that may have been re-saved by Excel on Windows.

    The app writes UTF-8 with BOM.  Excel's plain "CSV (Comma delimited)"
    format writes the Windows ANSI code page instead, which often shows up as
    a ``0xA0`` non-breaking-space byte.  Read that rather than failing startup.
    """
    data = Path(path).read_bytes()
    for encoding in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1", errors="replace")


def read_sheet_rows(path: str | Path) -> list[dict[str, str]]:
    sheet = Path(path)
    if not sheet.exists():
        return []
    return list(csv.DictReader(io.StringIO(decode_text_file(sheet))))


def grades_from_sheet(rows: Iterable[dict[str, str]]) -> dict[str, dict[str, Any]]:
    grades: dict[str, dict[str, Any]] = {}
    for row in rows:
        folder = (row.get("student_folder") or "").strip()
        if not folder:
            continue
        grade = normalize_grade(
            {
                "score": row.get("score", ""),
                "comments": row.get("comments", ""),
                "flags": row.get("flags", ""),
                "grader": row.get("grader", ""),
            }
        )
        if grade["score"] or grade["comments"] or grade["flags"]:
            grades[folder] = grade
    return grades


def load_grade_store(batch_dir: str | Path) -> dict[str, dict[str, Any]]:
    """Load grades.json, seeding from grading_sheet.csv if needed."""
    directory = Path(batch_dir)
    store_file = grade_store_path(directory)
    store: dict[str, dict[str, Any]] = {}
    if store_file.exists():
        with store_file.open("r", encoding="utf-8") as handle:
            raw = json.load(handle)
        if isinstance(raw, dict):
            raw_students = raw.get("students", raw)
            if isinstance(raw_students, dict):
                store = {
                    str(folder): normalize_grade(record)
                    for folder, record in raw_students.items()
                    if isinstance(record, dict)
                }

    # Seed any student that only exists in the CSV.  Never overwrite a value
    # already present in grades.json.
    for folder, grade in grades_from_sheet(read_sheet_rows(sheet_path(directory))).items():
        if folder not in store:
            store[folder] = grade
    return store


def save_grade_store(batch_dir: str | Path, store: dict[str, dict[str, Any]]) -> None:
    cleaned = {
        str(folder): normalize_grade(record)
        for folder, record in store.items()
    }
    _atomic_json_write(
        grade_store_path(batch_dir),
        {"version": 1, "students": cleaned},
    )


def sync_store_from_sheet(batch_dir: str | Path) -> dict[str, dict[str, Any]]:
    """Overwrite grades.json with values from grading_sheet.csv."""
    store = grades_from_sheet(read_sheet_rows(sheet_path(batch_dir)))
    save_grade_store(batch_dir, store)
    return store


def update_grade(
    store: dict[str, dict[str, Any]],
    student_folder: str,
    *,
    score: str,
    comments: str,
    flags: list[str] | str,
    grader: str = "",
) -> dict[str, Any]:
    grade = normalize_grade(
        {
            "score": score,
            "comments": comments,
            "flags": flags,
            "grader": grader,
            "updated_at": datetime.now().isoformat(timespec="seconds"),
        }
    )
    store[student_folder] = grade
    return grade


def validate_score(score: str, points_possible: float) -> tuple[str, str | None]:
    """Return ``(normalized_score, warning)``.

    Blank is allowed.  Non-numeric values are rejected with a warning; scores
    above the configured points possible are kept but flagged, since graders
    occasionally award bonus credit.
    """
    value = (score or "").strip()
    if not value:
        return "", None
    try:
        number = float(value)
    except ValueError:
        return value, "Score must be numeric or blank."
    if number < 0:
        return value, "Score cannot be negative."
    if number > points_possible:
        return value, (
            f"Score {number:g} is above the configured "
            f"{points_possible:g} points possible."
        )
    return value, None
