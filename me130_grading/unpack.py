"""Unpack a Canvas submissions archive and audit the per-student folders.

This replaces the Colab-only ``Submission_unzip.py``.  It runs on Windows/macOS/
Linux, takes paths as arguments, never deletes an inner archive unless it was
extracted successfully, and groups loose Canvas files by student when their
names contain the Canvas username/user-id prefix.
"""

from __future__ import annotations

import csv
import shutil
import uuid
import zipfile
from collections import Counter
from contextlib import contextmanager
from pathlib import Path, PurePosixPath
from typing import Any, Callable, Iterator

from .identity import (
    identity_key,
    parse_identity,
    safe_folder_name,
    student_dir_name,
)

# Extensions that SOLIDWORKS Task Scheduler can work with, plus the legacy
# drawing formats already present in the Fall 2026 submissions.
CAD_EXTS = {".dwg", ".sldprt", ".sldasm", ".slddrw", ".drw"}
DRAWING_EXTS = {".slddrw", ".drw", ".dwg"}
PART_EXTS = {".sldprt"}
ASSEMBLY_EXTS = {".sldasm"}

# CAD that is useful to keep/flag but cannot be handed directly to SOLIDWORKS
# Task Scheduler in the same way (and is not counted as SW-native CAD).
OTHER_CAD_EXTS = {
    ".step",
    ".stp",
    ".iges",
    ".igs",
    ".x_t",
    ".x_b",
    ".xmt_txt",
    ".xmt_bin",
    ".sat",
    ".stl",
    ".3mf",
    ".obj",
}

UNSORTED_DIR_NAME = "_Unsorted_Uploads"


@contextmanager
def _staging_directory(parent: Path) -> Iterator[Path]:
    """Create a normal-ACL staging folder next to the CAD root.

    ``tempfile.TemporaryDirectory`` creates a restrictive ACL on Windows in
    some environments.  A plain mkdir in the workspace is easier to inspect
    and works with the same local-SSD staging rule as the rest of the
    pipeline.
    """
    staging = parent / f".me130_unpack_{uuid.uuid4().hex}"
    staging.mkdir(parents=True, exist_ok=False)
    try:
        yield staging
    finally:
        shutil.rmtree(staging, ignore_errors=True)


def is_junk_name(name: str) -> bool:
    """Return True for macOS metadata and SOLIDWORKS lock files."""
    path = PurePosixPath(name.replace("\\", "/"))
    if "__MACOSX" in path.parts:
        return True
    return any(part.startswith("._") for part in path.parts) or path.name.startswith("~$")


def _unique_dir(parent: Path, name: str) -> Path:
    candidate = parent / name
    suffix = 2
    while candidate.exists():
        candidate = parent / f"{name}_{suffix}"
        suffix += 1
    return candidate


def _safe_extract_member(zf: zipfile.ZipFile, member: zipfile.ZipInfo, dest_dir: Path) -> bool:
    """Extract one member. Return False if it was skipped as unsafe."""
    if member.is_dir() or is_junk_name(member.filename):
        return True
    relative = PurePosixPath(member.filename.replace("\\", "/"))
    if relative.is_absolute() or ".." in relative.parts:
        return False
    target = (dest_dir / Path(*relative.parts)).resolve()
    dest_resolved = dest_dir.resolve()
    if not target.is_relative_to(dest_resolved):
        return False
    target.parent.mkdir(parents=True, exist_ok=True)
    with zf.open(member, "r") as source, target.open("wb") as sink:
        shutil.copyfileobj(source, sink)
    return True


def extract_zip(
    zip_path: Path,
    dest_dir: Path,
) -> tuple[int, list[dict[str, str]]]:
    """Safely extract ``zip_path`` into ``dest_dir``.

    Returns ``(extracted_file_count, errors)``.  An error row has ``problem``
    and ``message`` keys so callers can decide whether to keep the source zip.
    """
    dest_dir.mkdir(parents=True, exist_ok=True)
    count = 0
    errors: list[dict[str, str]] = []
    try:
        with zipfile.ZipFile(zip_path, "r") as zf:
            for member in zf.infolist():
                if member.is_dir():
                    continue
                if is_junk_name(member.filename):
                    continue
                try:
                    if not _safe_extract_member(zf, member, dest_dir):
                        errors.append(
                            {
                                "problem": "unsafe_path",
                                "message": f"Skipped unsafe member: {member.filename}",
                            }
                        )
                    else:
                        count += 1
                except Exception as exc:  # noqa: BLE001 - report and keep going
                    errors.append(
                        {
                            "problem": "extract_error",
                            "message": f"{member.filename}: {exc}",
                        }
                    )
    except Exception as exc:  # noqa: BLE001
        errors.append({"problem": "open_error", "message": str(exc)})
    return count, errors


def _extract_nested_zips(
    student_dir: Path,
    extraction_log: list[dict[str, str]],
    student_name: str,
) -> None:
    """Recursively extract zips that arrived inside a student's submission."""
    processed: set[Path] = set()
    while True:
        pending = [
            p
            for p in sorted(student_dir.rglob("*.zip"))
            if p.resolve() not in processed and not is_junk_name(p.name)
        ]
        if not pending:
            break
        for zip_path in pending:
            processed.add(zip_path.resolve())
            target_dir = zip_path.with_suffix("")
            count, errors = extract_zip(zip_path, target_dir)
            if errors:
                extraction_log.append(
                    {
                        "student": student_name,
                        "source": str(zip_path),
                        "target": str(target_dir),
                        "status": "error",
                        "message": "; ".join(e["message"] for e in errors),
                    }
                )
                # Keep the original archive when extraction was incomplete so
                # a later run can recover the files.
                continue
            extraction_log.append(
                {
                    "student": student_name,
                    "source": str(zip_path),
                    "target": str(target_dir),
                    "status": "ok",
                    "message": f"Extracted {count} files",
                }
            )
            try:
                zip_path.unlink()
            except OSError as exc:  # noqa: BLE001
                extraction_log.append(
                    {
                        "student": student_name,
                        "source": str(zip_path),
                        "target": str(target_dir),
                        "status": "warning",
                        "message": f"Extracted, but could not remove archive: {exc}",
                    }
                )


def _count_files(folder: Path) -> list[Path]:
    files: list[Path] = []
    for path in folder.rglob("*"):
        if not path.is_file():
            continue
        if is_junk_name(path.name):
            continue
        files.append(path)
    return files


def _build_manifest(
    cad_root: Path,
    source_types: dict[str, str],
    loose_counts: dict[str, int],
    extraction_log: list[dict[str, str]],
    *,
    min_parts: int,
    min_drawings: int,
    min_assemblies: int,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    errors_by_student: Counter[str] = Counter()
    for entry in extraction_log:
        if entry.get("status") in {"error", "warning"}:
            errors_by_student[entry.get("student", "")] += 1

    student_dirs = sorted(
        p
        for p in cad_root.iterdir()
        if p.is_dir() and (not p.name.startswith("_") or p.name == UNSORTED_DIR_NAME)
    )
    for student_dir in student_dirs:
        name = student_dir.name
        files = _count_files(student_dir)
        cad_files = [p for p in files if p.suffix.lower() in CAD_EXTS]
        parts = [p for p in cad_files if p.suffix.lower() in PART_EXTS]
        drawings = [p for p in cad_files if p.suffix.lower() in DRAWING_EXTS]
        assemblies = [p for p in cad_files if p.suffix.lower() in ASSEMBLY_EXTS]
        other_cad = [p for p in files if p.suffix.lower() in OTHER_CAD_EXTS]

        lower_names = [p.name.lower() for p in cad_files]
        counts = Counter(lower_names)
        duplicates = sorted(name for name, count in counts.items() if count > 1)

        no_sw_cad = not cad_files
        no_cad = no_sw_cad and not other_cad
        expected_ok = (
            len(parts) >= min_parts
            and len(drawings) >= min_drawings
            and len(assemblies) >= min_assemblies
        )
        notes: list[str] = []
        if name == UNSORTED_DIR_NAME:
            notes.append("Loose files that could not be assigned to a student")
        if no_cad:
            notes.append("No CAD found")
        elif no_sw_cad:
            notes.append("No SOLIDWORKS-native CAD (other CAD formats present)")
        if errors_by_student.get(name):
            notes.append(f"Extraction warnings: {errors_by_student[name]}")
        if source_types.get(name) == "mixed":
            notes.append("Loose Canvas uploads attached")

        rows.append(
            {
                "student_folder": name,
                # Original columns, kept first for compatibility with the
                # existing Google-Sheets/Excel workflow.
                "total_cad": len(cad_files),
                "parts_sldprt": len(parts),
                "drawings": len(drawings),
                "assemblies_sldasm": len(assemblies),
                "expected_ok": expected_ok,
                "duplicate_filenames": "; ".join(duplicates),
                # Additional useful columns.
                "source_type": source_types.get(name, "unknown"),
                "total_files": len(files),
                "other_cad": len(other_cad),
                "loose_files_attached": loose_counts.get(name, 0),
                "no_cad": no_cad,
                "no_sw_cad": no_sw_cad,
                "note": "; ".join(notes),
            }
        )

    summary = {
        "student_count": len(rows),
        "no_cad_count": sum(1 for r in rows if r["no_cad"]),
        "no_sw_cad_count": sum(1 for r in rows if r["no_sw_cad"]),
        "with_loose_attachments": sum(
            1 for r in rows if r["source_type"] == "mixed"
        ),
        "unmatched_loose_files": sum(
            1
            for student in student_dirs
            if student.name == UNSORTED_DIR_NAME
            for _ in _count_files(student)
        ),
        "extraction_warnings": sum(
            1 for e in extraction_log if e.get("status") in {"error", "warning"}
        ),
    }
    return rows, summary


def unpack_submissions(
    submissions_zip: str | Path,
    cad_root: str | Path,
    *,
    overwrite: bool = False,
    min_parts: int = 6,
    min_drawings: int = 7,
    min_assemblies: int = 1,
    log: list[str] | None = None,
    progress: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Unpack ``submissions_zip`` into ``cad_root``.

    The outer zip is extracted to a temporary sibling directory first, so an
    interrupted run cannot leave a half-written student folder in the final
    output directory.  Top-level Canvas ``*.zip`` files become one student
    folder each.  Top-level loose files are grouped by their
    ``username_userid`` prefix and attached under ``_loose_uploads``.
    """
    messages = log if log is not None else []

    def say(text: str) -> None:
        messages.append(text)
        if progress:
            progress(text)

    zip_path = Path(submissions_zip).expanduser().resolve()
    cad_path = Path(cad_root).expanduser().resolve()
    if not zip_path.is_file():
        raise FileNotFoundError(f"Submissions zip not found: {zip_path}")
    if cad_path.exists() and not cad_path.is_dir():
        raise NotADirectoryError(f"CAD root is not a directory: {cad_path}")
    if cad_path.exists() and any(cad_path.iterdir()) and not overwrite:
        raise FileExistsError(
            f"{cad_path} already exists and is not empty. "
            "Choose an empty folder or enable overwrite."
        )
    if overwrite and cad_path.exists():
        if cad_path == Path(cad_path.anchor) or len(cad_path.parts) <= 1:
            raise ValueError(f"Refusing to overwrite a drive/root path: {cad_path}")
        say(f"Removing existing CAD root contents: {cad_path}")
        shutil.rmtree(cad_path)
    cad_path.mkdir(parents=True, exist_ok=True)

    source_types: dict[str, str] = {}
    loose_counts: dict[str, int] = {}
    extraction_log: list[dict[str, str]] = []

    say(f"Reading Canvas archive: {zip_path}")
    with _staging_directory(cad_path.parent) as temp_dir:
        outer_count, outer_errors = extract_zip(zip_path, temp_dir)
        for error in outer_errors:
            extraction_log.append(
                {
                    "student": "",
                    "source": str(zip_path),
                    "target": str(temp_dir),
                    "status": "error",
                    "message": error["message"],
                }
            )
        say(f"Extracted {outer_count} archive entries to staging")

        top_items = sorted(
            temp_dir.iterdir(), key=lambda p: (p.is_dir(), p.name.lower())
        )
        for item in top_items:
            if is_junk_name(item.name):
                continue
            if item.is_dir():
                target = cad_path / safe_folder_name(item.name)
                shutil.copytree(item, target, dirs_exist_ok=True)
                folder = target
                source_types[folder.name] = "folder"
                _extract_nested_zips(folder, extraction_log, folder.name)
                say(f"Folder: {item.name} -> {folder.name}")
            elif item.suffix.lower() == ".zip":
                folder = _unique_dir(cad_path, safe_folder_name(item.stem))
                count, errors = extract_zip(item, folder)
                extraction_log.append(
                    {
                        "student": folder.name,
                        "source": str(item),
                        "target": str(folder),
                        "status": "ok" if not errors else "error",
                        "message": (
                            f"Extracted {count} files"
                            if not errors
                            else f"Extracted {count} files; "
                            + "; ".join(e["message"] for e in errors)
                        ),
                    }
                )
                source_types[folder.name] = "zip"
                _extract_nested_zips(folder, extraction_log, folder.name)
                say(f"Student zip: {item.name} -> {folder.name}")
            else:
                # Handled after top-level zips/folders are known, so loose
                # files can be attached to an existing student folder.
                continue

        # Map an identity prefix to the student folder(s) that came from zips
        # or top-level directories.  If the same student has two folders we
        # leave their loose files in _Unsorted_Uploads rather than guessing.
        key_to_folders: dict[tuple[str, str], list[str]] = {}
        for folder_name in list(source_types):
            key = identity_key(folder_name, is_filename=False)
            if key:
                key_to_folders.setdefault(key, []).append(folder_name)

        def attach_loose(file_path: Path) -> None:
            key = identity_key(file_path.name, is_filename=True)
            if key and key in key_to_folders:
                folders = key_to_folders[key]
                if len(folders) != 1:
                    destination = cad_path / UNSORTED_DIR_NAME / file_path.name
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(file_path), destination)
                    extraction_log.append(
                        {
                            "student": "",
                            "source": str(file_path),
                            "target": str(destination),
                            "status": "warning",
                            "message": "Loose file matches multiple student folders",
                        }
                    )
                    return
                target_folder = cad_path / folders[0]
                destination = target_folder / "_loose_uploads" / file_path.name
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(file_path), destination)
                loose_counts[target_folder.name] = (
                    loose_counts.get(target_folder.name, 0) + 1
                )
                source_types[target_folder.name] = "mixed"
                return

            if key:
                folder_name = student_dir_name(file_path.name, is_filename=True)
                target_folder = cad_path / folder_name
                if target_folder.exists():
                    if identity_key(folder_name, is_filename=False) != key:
                        # Extremely unlikely; keep the data visible.
                        target_folder = cad_path / UNSORTED_DIR_NAME
                        destination = target_folder / file_path.name
                        destination.parent.mkdir(parents=True, exist_ok=True)
                        shutil.move(str(file_path), destination)
                        return
                else:
                    target_folder.mkdir(parents=True, exist_ok=True)
                    source_types[folder_name] = "loose"
                    key_to_folders[key] = [folder_name]
                    say(f"Loose-only student folder: {folder_name}")
                destination = target_folder / "_loose_uploads" / file_path.name
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(file_path), destination)
                loose_counts[folder_name] = loose_counts.get(folder_name, 0) + 1
                return

            destination = cad_path / UNSORTED_DIR_NAME / file_path.name
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(file_path), destination)

        loose_files = [
            item for item in top_items if item.is_file() and item.suffix.lower() != ".zip"
        ]
        for loose_file in loose_files:
            if is_junk_name(loose_file.name):
                continue
            attach_loose(loose_file)

        if (cad_path / UNSORTED_DIR_NAME).exists():
            source_types[UNSORTED_DIR_NAME] = "unmatched"

    # Any student folder that arrived with a loose upload now has a mixed
    # source; everything else keeps its original source type.
    rows, summary = _build_manifest(
        cad_path,
        source_types,
        loose_counts,
        extraction_log,
        min_parts=min_parts,
        min_drawings=min_drawings,
        min_assemblies=min_assemblies,
    )

    fieldnames = [
        "student_folder",
        "total_cad",
        "parts_sldprt",
        "drawings",
        "assemblies_sldasm",
        "expected_ok",
        "duplicate_filenames",
        "source_type",
        "total_files",
        "other_cad",
        "loose_files_attached",
        "no_cad",
        "no_sw_cad",
        "note",
    ]
    manifest_path = cad_path / "manifest_audit.csv"
    with manifest_path.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    extraction_path = cad_path / "extraction_log.csv"
    with extraction_path.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(
            handle, fieldnames=["student", "source", "target", "status", "message"]
        )
        writer.writeheader()
        writer.writerows(extraction_log)

    summary.update(
        {
            "cad_root": str(cad_path),
            "manifest_audit": str(manifest_path),
            "extraction_log": str(extraction_path),
            "log": messages,
        }
    )
    say(
        f"Done: {summary['student_count']} student folders, "
        f"{summary['no_cad_count']} with no CAD, "
        f"{summary['unmatched_loose_files']} unmatched loose files."
    )
    return summary
