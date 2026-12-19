"""Write the grading sheet and Canvas-friendly exports."""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Any, Iterable

from .grades import (
    FLAG_OPTIONS,
    flags_to_text,
    load_grade_store,
    parse_flags,
    read_sheet_rows,
    save_grade_store,
    update_grade,
    validate_score,
)
from .identity import parse_identity

# The first nine columns intentionally match the original Fall 2026 sheet.
GRADING_SHEET_FIELDS = [
    "batch_file",
    "student_folder",
    "cad_folder_path",
    "start_page",
    "matched_pdfs",
    "ambiguous_flags",
    "blank_suspects",
    "score",
    "comments",
    "end_page",
    "page_count",
    "matched_edrawings",
    "edrawing_ambiguous_flags",
    "edrawing_files",
    "read_errors",
    "canvas_username",
    "canvas_user_id",
    "canvas_submission_id",
    "source_type",
    "status",
    "flags",
    "grader",
]


def ensure_row_defaults(row: dict[str, Any]) -> dict[str, Any]:
    normalized = {field: row.get(field, "") for field in GRADING_SHEET_FIELDS}
    # Keep any extra columns a future version may have added.
    for key, value in row.items():
        if key not in normalized:
            normalized[key] = value
    return normalized


def apply_store_to_rows(
    rows: Iterable[dict[str, Any]], store: dict[str, dict[str, Any]]
) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for row in rows:
        normalized = ensure_row_defaults(row)
        grade = store.get(str(normalized.get("student_folder", "")))
        if grade:
            normalized["score"] = grade.get("score", "")
            normalized["comments"] = grade.get("comments", "")
            normalized["flags"] = flags_to_text(grade.get("flags", []))
            normalized["grader"] = grade.get("grader", "")
        else:
            normalized["score"] = normalized.get("score", "")
            normalized["comments"] = normalized.get("comments", "")
            normalized["flags"] = normalized.get("flags", "")
            normalized["grader"] = normalized.get("grader", "")
        result.append(normalized)
    return result


def write_grading_sheet(
    sheet_path: str | Path,
    rows: Iterable[dict[str, Any]],
    store: dict[str, dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    path = Path(sheet_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    materialized = [ensure_row_defaults(row) for row in rows]
    if store is not None:
        materialized = apply_store_to_rows(materialized, store)
    fieldnames = list(GRADING_SHEET_FIELDS)
    for row in materialized:
        for key in row:
            if key not in fieldnames:
                fieldnames.append(key)
    with path.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(materialized)
    return materialized


def update_sheet_from_grades(
    batch_dir: str | Path, store: dict[str, dict[str, Any]]
) -> list[dict[str, Any]]:
    directory = Path(batch_dir)
    rows = read_sheet_rows(directory / "grading_sheet.csv")
    return write_grading_sheet(directory / "grading_sheet.csv", rows, store)


def _score_as_canvas_value(score: str) -> str:
    value = (score or "").strip()
    if not value:
        return ""
    try:
        float(value)
    except ValueError:
        return ""
    return value


def _canvas_identity(
    row: dict[str, Any],
    assignment_name: str,
) -> tuple[str, str] | None:
    user_id = str(row.get("canvas_user_id") or "").strip()
    username = str(row.get("canvas_username") or "").strip()
    if not user_id:
        parsed = parse_identity(str(row.get("student_folder", "")), is_filename=False)
        if parsed:
            user_id = parsed["user_id"]
            username = username or parsed["username"]
    if not user_id:
        return None
    student = username or str(row.get("student_folder", "")).strip()
    return student, user_id


def export_csvs(
    batch_dir: str | Path,
    *,
    assignment_name: str = "Final Project",
    points_possible: float = 100.0,
) -> dict[str, Any]:
    """Write grading_sheet.csv, Canvas gradebook CSV, feedback CSV and slices.

    Canvas's native CSV gradebook import updates grades; it does not update
    comments/flags.  ``feedback.csv`` is separate for a bulk-comment tool.
    """
    directory = Path(batch_dir)
    store = load_grade_store(directory)
    rows = apply_store_to_rows(
        read_sheet_rows(directory / "grading_sheet.csv"), store
    )
    write_grading_sheet(directory / "grading_sheet.csv", rows)

    warnings: list[str] = []
    canvas_rows: list[list[str]] = []
    feedback_rows: list[list[str]] = []
    groups: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        identity = _canvas_identity(row, assignment_name)
        if not identity:
            if str(row.get("student_folder", "")).strip() and row.get("student_folder") != "_Unsorted_Uploads":
                warnings.append(
                    f"No Canvas user id in folder name: {row.get('student_folder')}"
                )
            continue
        student, user_id = identity
        groups.setdefault(user_id, []).append({"student": student, "row": row})

    for user_id in sorted(groups):
        entries = groups[user_id]
        if len(entries) > 1:
            warnings.append(
                f"Canvas user id {user_id} appears in {len(entries)} rows; "
                "the first scored row is used for the grade import."
            )
        chosen = next(
            (
                entry
                for entry in entries
                if _score_as_canvas_value(str(entry["row"].get("score", "")))
            ),
            entries[0],
        )
        row = chosen["row"]
        score = _score_as_canvas_value(str(row.get("score", "")))
        if row.get("score") and not score:
            warnings.append(
                f"Non-numeric score skipped for Canvas export: "
                f"{row.get('student_folder')} ({row.get('score')})"
            )
        if parse_flags(row.get("flags", "")):
            warnings.append(
                f"Flags are not imported by Canvas: {row.get('student_folder')}"
            )
        comments = str(row.get("comments", "") or "").strip()
        if comments:
            feedback_rows.append([user_id, comments])
        # Only send scored rows to Canvas.  A blank cell in a gradebook import
        # can clear an existing grade for an ungraded student.
        if score:
            canvas_rows.append(
                [
                    chosen["student"],
                    user_id,
                    "",
                    "",
                    "",
                    score,
                ]
            )

    if not canvas_rows:
        warnings.append(
            "No numeric scores to export to Canvas yet; the Canvas CSV contains "
            "only its header and Points Possible row."
        )
    canvas_path = directory / "canvas_grades.csv"
    with canvas_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(
            ["Student", "ID", "SIS User ID", "SIS Login ID", "Section", assignment_name]
        )
        writer.writerows(canvas_rows)
        writer.writerow(
            ["Points Possible", "", "", "", "", f"{points_possible:g}"]
        )

    feedback_path = directory / "feedback.csv"
    with feedback_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(["ID", "Comments"])
        writer.writerows(feedback_rows)

    slices_dir = directory / "batch_slices"
    slices_dir.mkdir(parents=True, exist_ok=True)
    batch_names = sorted(
        {
            str(row.get("batch_file", "")).strip()
            for row in rows
            if str(row.get("batch_file", "")).strip()
        }
    )
    slice_paths: list[str] = []
    for batch_name in batch_names:
        batch_rows = [
            row for row in rows if str(row.get("batch_file", "")).strip() == batch_name
        ]
        slice_path = slices_dir / f"{Path(batch_name).stem}.csv"
        with slice_path.open("w", newline="", encoding="utf-8-sig") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(GRADING_SHEET_FIELDS))
            writer.writeheader()
            writer.writerows(batch_rows)
        slice_paths.append(str(slice_path))

    return {
        "grading_sheet": str(directory / "grading_sheet.csv"),
        "canvas_grades": str(canvas_path),
        "feedback": str(feedback_path),
        "batch_slices": slice_paths,
        "warnings": warnings,
    }


def merge_grade_slices(
    batch_dir: str | Path,
    slice_paths: Iterable[str | Path],
    *,
    points_possible: float = 100.0,
) -> dict[str, Any]:
    """Merge grader-returned batch slice CSVs into the master sheet/store.

    Only rows with a non-empty score, comment, or flag are merged.  This keeps
    a grader's blank rows from clearing another grader's work.  The merge key
    is ``student_folder``.
    """
    directory = Path(batch_dir)
    master_rows = read_sheet_rows(directory / "grading_sheet.csv")
    if not master_rows:
        raise FileNotFoundError(
            "No master grading_sheet.csv found in the batch folder."
        )
    by_folder = {
        str(row.get("student_folder", "")).strip(): row
        for row in master_rows
        if str(row.get("student_folder", "")).strip()
    }
    store = load_grade_store(directory)
    warnings: list[str] = []
    merged_rows = 0
    seen: set[str] = set()
    paths = [Path(path) for path in slice_paths]
    for slice_path in paths:
        if not slice_path.is_file():
            warnings.append(f"Slice not found: {slice_path}")
            continue
        with slice_path.open("r", encoding="utf-8-sig", newline="") as handle:
            for row in csv.DictReader(handle):
                folder = str(row.get("student_folder", "")).strip()
                if not folder:
                    continue
                if folder not in by_folder:
                    warnings.append(
                        f"{slice_path.name}: student not in master sheet: {folder}"
                    )
                    continue
                score = str(row.get("score", "") or "").strip()
                comments = str(row.get("comments", "") or "")
                flags = [
                    flag
                    for flag in parse_flags(row.get("flags", ""))
                    if flag in FLAG_OPTIONS
                ]
                grader = str(row.get("grader", "") or "").strip()
                # Blank rows are almost always "I did not grade this one";
                # never let them erase an existing value.
                if not score and not comments and not flags:
                    continue
                if score:
                    _, warning = validate_score(score, points_possible)
                    if warning and warning.startswith("Score must be numeric"):
                        warnings.append(f"{slice_path.name}: {folder}: {warning}")
                        continue
                    if warning and warning.startswith("Score cannot be negative"):
                        warnings.append(f"{slice_path.name}: {folder}: {warning}")
                        continue
                    if warning:
                        warnings.append(f"{slice_path.name}: {folder}: {warning}")
                if folder in seen:
                    warnings.append(
                        f"{folder} appears in more than one returned slice; "
                        "the last non-empty row wins."
                    )
                update_grade(
                    store,
                    folder,
                    score=score,
                    comments=comments,
                    flags=flags,
                    grader=grader,
                )
                by_folder[folder]["score"] = score
                by_folder[folder]["comments"] = comments
                by_folder[folder]["flags"] = flags_to_text(flags)
                by_folder[folder]["grader"] = grader
                seen.add(folder)
                merged_rows += 1

    save_grade_store(directory, store)
    write_grading_sheet(directory / "grading_sheet.csv", master_rows, store)
    return {
        "merged_rows": merged_rows,
        "slices": [str(path) for path in paths],
        "warnings": warnings,
    }
