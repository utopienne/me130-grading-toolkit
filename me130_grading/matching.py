"""Match flat Task Scheduler exports back to each student's CAD files."""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from .unpack import CAD_EXTS, UNSORTED_DIR_NAME, is_junk_name


@dataclass(frozen=True)
class MatchItem:
    path: Path
    tier: str
    blank: bool = False


def norm_stem(name: str) -> str:
    """Normalize a drawing/export stem for fuzzy matching.

    Removes repeated trailing words such as ``- drawing``, ``_sheet`` and
    ``Rev2``, then strips every non-alphanumeric character.  This is what
    makes ``Final Assembly - Sheet1.pdf`` match ``Final Assembly.SLDDRW``.
    """
    text = name.lower().strip()
    previous = None
    while text != previous:
        previous = text
        text = re.sub(
            r"[_\-\s]+(?:sheet|drawing|dwg|pdf|rev\d*)$",
            "",
            text,
        )
    return re.sub(r"[^a-z0-9]+", "", text)


def list_student_dirs(cad_root: Path) -> list[Path]:
    """Return immediate student folders, including the unmatched bucket."""
    if not cad_root.exists():
        return []
    return sorted(
        p
        for p in cad_root.iterdir()
        if p.is_dir() and (not p.name.startswith("_") or p.name == UNSORTED_DIR_NAME)
    )


def _index_sources(
    cad_root: Path, source_exts: Iterable[str]
) -> tuple[dict[str, set[str]], dict[str, set[str]]]:
    exact: dict[str, set[str]] = {}
    fuzzy: dict[str, set[str]] = {}
    wanted = {e.lower() for e in source_exts}
    for student_dir in list_student_dirs(cad_root):
        for path in student_dir.rglob("*"):
            if not path.is_file() or path.suffix.lower() not in wanted:
                continue
            if is_junk_name(path.name):
                continue
            exact.setdefault(path.stem.lower(), set()).add(student_dir.name)
            normalized = norm_stem(path.stem)
            if normalized:
                fuzzy.setdefault(normalized, set()).add(student_dir.name)
    return exact, fuzzy


def _export_files(export_dir: Path, export_ext: str) -> list[Path]:
    if not export_dir.exists():
        raise FileNotFoundError(f"Export folder not found: {export_dir}")
    wanted = export_ext.lower()
    files = [
        p
        for p in export_dir.rglob("*")
        if p.is_file()
        and p.suffix.lower() == wanted
        and not is_junk_name(p.name)
    ]
    return sorted(files, key=lambda p: p.relative_to(export_dir).as_posix().lower())


def match_exports(
    cad_root: str | Path,
    export_dir: str | Path,
    export_ext: str,
    source_exts: Iterable[str],
    audit_path: str | Path,
    *,
    file_column: str,
    blank_threshold: int | None = None,
) -> dict[str, list[MatchItem]]:
    """Match all exports of one type to student source files.

    Ambiguous exports are deliberately attached to **every** candidate and
    flagged.  A human must decide which student owns the file; the grading
    header and audit CSV expose the collision.  Unmatched exports are not
    silently dropped.
    """
    cad_path = Path(cad_root)
    export_path = Path(export_dir)
    audit_path = Path(audit_path)
    exact, fuzzy = _index_sources(cad_path, source_exts)
    assignments: dict[str, list[MatchItem]] = {
        student.name: [] for student in list_student_dirs(cad_path)
    }
    audit_rows: list[dict[str, object]] = []

    for export_file in _export_files(export_path, export_ext):
        size = export_file.stat().st_size
        blank = blank_threshold is not None and size < blank_threshold
        candidates = sorted(exact.get(export_file.stem.lower(), set()))
        tier = "EXACT"
        if not candidates:
            candidates = sorted(fuzzy.get(norm_stem(export_file.stem), set()))
            tier = "FUZZY" if candidates else "UNMATCHED"

        if len(candidates) == 1:
            assignments[candidates[0]].append(
                MatchItem(export_file, tier, blank)
            )
            status = f"{tier}_OK"
        elif len(candidates) > 1:
            for student in candidates:
                assignments[student].append(
                    MatchItem(export_file, "AMBIGUOUS", blank)
                )
            status = "AMBIGUOUS_SHARED"
        else:
            status = "UNMATCHED"

        row: dict[str, object] = {
            file_column: export_file.relative_to(export_path).as_posix(),
            "bytes": size,
        }
        if blank_threshold is not None:
            row["blank_suspect"] = blank
        row["status"] = status
        row["candidates"] = "; ".join(candidates)
        audit_rows.append(row)

    fieldnames = [file_column, "bytes"]
    if blank_threshold is not None:
        fieldnames.append("blank_suspect")
    fieldnames.extend(["status", "candidates"])
    audit_path.parent.mkdir(parents=True, exist_ok=True)
    with audit_path.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(audit_rows)
    return assignments


def match_pdfs(
    cad_root: str | Path,
    export_dir: str | Path,
    audit_path: str | Path,
    *,
    min_good_bytes: int = 4096,
) -> dict[str, list[MatchItem]]:
    return match_exports(
        cad_root,
        export_dir,
        ".pdf",
        [".slddrw"],
        audit_path,
        file_column="pdf_file",
        blank_threshold=min_good_bytes,
    )


def match_edrawings(
    cad_root: str | Path,
    export_dir: str | Path,
    audit_path: str | Path,
) -> dict[str, list[MatchItem]]:
    return match_exports(
        cad_root,
        export_dir,
        ".easm",
        [".sldasm"],
        audit_path,
        file_column="edrawing_file",
        blank_threshold=None,
    )


def student_has_native_cad(student_dir: Path) -> bool:
    """True if the student has any SOLIDWORKS/DWG file we can grade."""
    if not student_dir.exists():
        return False
    return any(
        path.is_file()
        and path.suffix.lower() in CAD_EXTS
        and not is_junk_name(path.name)
        for path in student_dir.rglob("*")
    )


def student_has_any_cad(student_dir: Path) -> bool:
    """True for native CAD or common neutral formats (STEP, IGES, ...)."""
    if student_has_native_cad(student_dir):
        return True
    other = {
        ".step",
        ".stp",
        ".iges",
        ".igs",
        ".x_t",
        ".x_b",
        ".sat",
        ".stl",
        ".3mf",
        ".obj",
    }
    return any(
        path.is_file()
        and path.suffix.lower() in other
        and not is_junk_name(path.name)
        for path in student_dir.rglob("*")
    )
