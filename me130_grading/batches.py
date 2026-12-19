"""Build alphabetical, header-paged grading batches from matched exports."""

from __future__ import annotations

import csv
import io
import json
import os
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Iterable

from pypdf import PdfReader, PdfWriter

from .export import GRADING_SHEET_FIELDS, write_grading_sheet
from .grades import load_grade_store, save_grade_store
from .identity import parse_identity
from .matching import (
    MatchItem,
    list_student_dirs,
    match_edrawings,
    match_pdfs,
    student_has_any_cad,
    student_has_native_cad,
)
from .unpack import UNSORTED_DIR_NAME


def sanitize_latin1(text: str) -> str:
    return str(text).encode("latin-1", errors="replace").decode("latin-1")


def _one_line(text: str) -> str:
    return " ".join(str(text).splitlines())


def make_header_page(
    *,
    student: str,
    cad_folder_path: Path,
    export_dir: Path,
    matched_pdfs: list[str],
    matched_edrawings: list[str],
    status: str,
    batch_label: str,
    source_type: str,
    canvas_username: str = "",
    canvas_user_id: str = "",
    page_w: float = 612.0,
    page_h: float = 792.0,
):
    """Return one PDF page with the student/batch information."""
    from fpdf import FPDF

    student_s = sanitize_latin1(student)
    path_s = sanitize_latin1(str(cad_folder_path))
    export_s = sanitize_latin1(str(export_dir))
    status_s = sanitize_latin1(_one_line(status))
    batch_s = sanitize_latin1(_one_line(batch_label))
    source_s = sanitize_latin1(source_type or "unknown")
    username_s = sanitize_latin1(canvas_username or "(not parsed)")
    userid_s = sanitize_latin1(canvas_user_id or "")
    pdf_items = [sanitize_latin1(_one_line(x)) for x in matched_pdfs]
    ed_items = [sanitize_latin1(_one_line(x)) for x in matched_edrawings]

    pdf = FPDF(unit="pt", format=(page_w, page_h))
    pdf.set_auto_page_break(auto=False)
    pdf.set_margins(42, 42, 42)
    pdf.add_page()

    # Top banner
    pdf.set_fill_color(30, 58, 95)
    pdf.rect(0, 0, page_w, 78, style="F")
    pdf.set_text_color(255, 255, 255)
    pdf.set_font("Helvetica", "B", 15)
    pdf.set_xy(36, 14)
    pdf.cell(page_w - 72, 22, f"STUDENT: {student_s[:68]}")
    pdf.set_font("Helvetica", "", 8.5)
    pdf.set_xy(36, 44)
    canvas_label = username_s + (f" ({userid_s})" if userid_s else "")
    pdf.cell(page_w - 72, 12, f"Canvas: {canvas_label}    |    Source: {source_s}")

    pdf.set_text_color(20, 20, 20)
    y = 90.0
    pdf.set_font("Helvetica", "B", 10.5)
    pdf.set_xy(42, y)
    pdf.cell(page_w - 84, 15, f"Batch: {batch_s}    |    Status: {status_s}")
    y += 21

    pdf.set_font("Helvetica", "", 8.5)
    pdf.set_xy(42, y)
    pdf.multi_cell(page_w - 84, 11, f"CAD path: {path_s}")
    y = pdf.get_y() + 2
    pdf.set_xy(42, y)
    pdf.multi_cell(page_w - 84, 11, f"Export root: {export_s}")
    y = pdf.get_y() + 10

    body_limit = page_h - 112 - 14

    def render_list(title: str, items: list[str], start_y: float, limit: float) -> float:
        current = start_y
        if current + 11 > limit:
            return current
        pdf.set_font("Helvetica", "B", 9.5)
        pdf.set_xy(42, current)
        pdf.cell(page_w - 84, 13, f"{title} ({len(items)}):")
        current += 14
        pdf.set_font("Helvetica", "", 8.2)
        if not items:
            if current + 10 <= limit:
                pdf.set_xy(54, current)
                pdf.cell(page_w - 96, 11, "None")
                current += 11
            return current
        shown = 0
        for item in items:
            if current + 10 > limit:
                break
            pdf.set_xy(54, current)
            pdf.cell(page_w - 96, 10, item[:112])
            current += 10.5
            shown += 1
        if shown < len(items) and current + 10 <= limit:
            pdf.set_xy(54, current)
            pdf.cell(page_w - 96, 10, f"... and {len(items) - shown} more")
            current += 10.5
        return current

    # Reserve at least a heading and a few eDrawing lines if any exist.
    reserve = (16 + min(len(ed_items), 4) * 10.5) if ed_items else 0
    y = render_list("Matched drawing PDFs", pdf_items, y, body_limit - reserve)
    if ed_items:
        y = render_list("Matched eDrawings", ed_items, y + 4, body_limit)

    strip_y = page_h - 112
    pdf.set_draw_color(120, 120, 120)
    pdf.rect(42, strip_y, page_w - 84, 68)
    pdf.set_font("Helvetica", "B", 10)
    pdf.set_xy(52, strip_y + 10)
    pdf.cell(
        page_w - 104,
        14,
        "SCORE: ____ / ____    FLAGS: [ ] Missing  [ ] Blank  [ ] Ref",
    )
    pdf.set_font("Helvetica", "", 9.5)
    pdf.set_xy(52, strip_y + 34)
    pdf.cell(page_w - 104, 14, "Notes: _______________________________________________________")

    raw = pdf.output()
    data = bytes(raw) if isinstance(raw, (bytes, bytearray)) else raw.encode("latin-1")
    return PdfReader(io.BytesIO(data)).pages[0]


def _batch_label(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9]", "", name)[:6] or "???"


def _read_manifest(cad_root: Path) -> dict[str, dict[str, str]]:
    path = cad_root / "manifest_audit.csv"
    if not path.exists():
        return {}
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return {
            row.get("student_folder", ""): row
            for row in csv.DictReader(handle)
            if row.get("student_folder")
        }


def _is_truthy(value: str | bool | None) -> bool:
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"true", "1", "yes", "y"}


def _audit_counts(path: Path) -> dict[str, int]:
    if not path.exists():
        return {}
    counts: dict[str, int] = {}
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            status = row.get("status", "")
            counts[status] = counts.get(status, 0) + 1
    return counts


def build_batches(
    cad_root: str | Path,
    export_dir: str | Path,
    batch_dir: str | Path,
    *,
    batch_size: int = 6,
    min_good_bytes: int = 4096,
    log: list[str] | None = None,
    progress: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Match exports and build the batch PDFs + grading sheet.

    Existing grades are preserved: values are read from ``grades.json`` (or,
    on the first run, from an existing ``grading_sheet.csv``) and written back
    into the rebuilt sheet.
    """
    messages = log if log is not None else []

    def say(text: str) -> None:
        messages.append(text)
        if progress:
            progress(text)

    cad_path = Path(cad_root).expanduser().resolve()
    export_path = Path(export_dir).expanduser().resolve()
    batch_path = Path(batch_dir).expanduser().resolve()
    if not cad_path.is_dir():
        raise FileNotFoundError(f"CAD root not found: {cad_path}")
    if not export_path.is_dir():
        raise FileNotFoundError(f"Export folder not found: {export_path}")
    batch_size = max(1, int(batch_size))
    batch_path.mkdir(parents=True, exist_ok=True)

    say("Matching drawing PDFs to student .slddrw files...")
    pdf_assignments = match_pdfs(
        cad_path,
        export_path,
        batch_path / "reassoc_audit.csv",
        min_good_bytes=min_good_bytes,
    )
    say("Matching eDrawings to student .sldasm files...")
    edrawings_assignments = match_edrawings(
        cad_path,
        export_path,
        batch_path / "edrawings_audit.csv",
    )

    students = list_student_dirs(cad_path)
    manifest = _read_manifest(cad_path)
    bank = load_grade_store(batch_path)

    old_batch_files: list[str] = []
    old_manifest_path = batch_path / "batch_manifest.json"
    if old_manifest_path.exists():
        try:
            with old_manifest_path.open("r", encoding="utf-8") as handle:
                old = json.load(handle)
            old_batch_files = [
                entry.get("file", "")
                for entry in old.get("batches", [])
                if entry.get("file")
            ]
        except Exception:  # noqa: BLE001 - a corrupt manifest is not fatal
            old_batch_files = []

    grading_rows: list[dict[str, Any]] = []
    batch_entries: list[dict[str, Any]] = []
    total_pages = 0
    new_batch_files: set[str] = set()

    for batch_index in range(0, len(students), batch_size):
        chunk = students[batch_index : batch_index + batch_size]
        first_label = _batch_label(chunk[0].name)
        last_label = _batch_label(chunk[-1].name)
        batch_num = (batch_index // batch_size) + 1
        batch_name = f"Batch_{batch_num:02d}_{first_label}-{last_label}.pdf"
        batch_file = batch_path / batch_name
        writer = PdfWriter()
        page_cursor = 0
        batch_students: list[str] = []

        for student_dir in chunk:
            student = student_dir.name
            batch_students.append(student)
            pdf_items = sorted(
                pdf_assignments.get(student, []),
                key=lambda item: item.path.name.lower(),
            )
            ed_items = sorted(
                edrawings_assignments.get(student, []),
                key=lambda item: item.path.name.lower(),
            )
            ambiguous_count = sum(1 for item in pdf_items if item.tier == "AMBIGUOUS")
            blank_count = sum(1 for item in pdf_items if item.blank)
            ed_ambiguous_count = sum(1 for item in ed_items if item.tier == "AMBIGUOUS")

            manifest_row = manifest.get(student, {})
            if manifest_row and "no_cad" in manifest_row:
                no_cad = _is_truthy(manifest_row.get("no_cad"))
            else:
                no_cad = not student_has_any_cad(student_dir)
            if manifest_row and "no_sw_cad" in manifest_row:
                no_sw_cad = _is_truthy(manifest_row.get("no_sw_cad"))
            else:
                no_sw_cad = not student_has_native_cad(student_dir)
            source_type = manifest_row.get("source_type", "unknown") or "unknown"

            # Open the matched PDFs first so "read error" can appear in the
            # header itself, before deciding page ranges.
            readers: list[tuple[MatchItem, PdfReader]] = []
            read_errors = 0
            for item in pdf_items:
                try:
                    reader = PdfReader(str(item.path))
                    if len(reader.pages) == 0:
                        raise ValueError("PDF has no pages")
                    readers.append((item, reader))
                except Exception as exc:  # noqa: BLE001
                    read_errors += 1
                    say(f"  [WARN] Could not read {item.path.name}: {exc}")

            issues: list[str] = []
            if student == UNSORTED_DIR_NAME:
                issues.append("UNSORTED_LOOSE_FILES")
            elif no_cad:
                issues.append("NO_CAD")
            elif no_sw_cad:
                issues.append("NO_SW_CAD")
            if not pdf_items and not issues:
                issues.append("NO_MATCH")
            if ambiguous_count:
                issues.append(f"COLLISION({ambiguous_count})")
            if ed_ambiguous_count:
                issues.append(f"ED_COLLISION({ed_ambiguous_count})")
            if blank_count:
                issues.append(f"BLANK({blank_count})")
            if read_errors:
                issues.append(f"READ_ERROR({read_errors})")
            status = "OK" if not issues else "; ".join(issues)

            pdf_labels = [
                f"{item.path.relative_to(export_path).as_posix()} "
                f"[{item.tier}]{' [BLANK?]' if item.blank else ''}"
                for item in pdf_items
            ]
            ed_labels = [
                f"{item.path.relative_to(export_path).as_posix()} [{item.tier}]"
                for item in ed_items
            ]
            identity = parse_identity(student, is_filename=False) or {}

            header_page = make_header_page(
                student=student,
                cad_folder_path=student_dir,
                export_dir=export_path,
                matched_pdfs=pdf_labels,
                matched_edrawings=ed_labels,
                status=status,
                batch_label=batch_name,
                source_type=source_type,
                canvas_username=identity.get("username", ""),
                canvas_user_id=identity.get("user_id", ""),
            )
            start_page = page_cursor + 1
            writer.add_page(header_page)
            page_cursor += 1

            for _, reader in readers:
                writer.append(reader)
                page_cursor += len(reader.pages)

            end_page = page_cursor
            page_count = end_page - start_page + 1
            writer.add_outline_item(f"{student} ({status})", start_page - 1)

            grading_rows.append(
                {
                    "batch_file": batch_name,
                    "student_folder": student,
                    "cad_folder_path": str(student_dir),
                    "start_page": start_page,
                    "matched_pdfs": len(pdf_items),
                    "ambiguous_flags": ambiguous_count,
                    "blank_suspects": blank_count,
                    "score": "",
                    "comments": "",
                    "end_page": end_page,
                    "page_count": page_count,
                    "matched_edrawings": len(ed_items),
                    "edrawing_ambiguous_flags": ed_ambiguous_count,
                    "edrawing_files": "; ".join(str(item.path) for item in ed_items),
                    "read_errors": read_errors,
                    "canvas_username": identity.get("username", ""),
                    "canvas_user_id": identity.get("user_id", ""),
                    "canvas_submission_id": identity.get("submission_id", ""),
                    "source_type": source_type,
                    "status": status,
                    "flags": "",
                }
            )

        writer.add_metadata(
            {"/Title": f"ME-130 grading batch {batch_name}", "/Creator": "me130-grading-toolkit"}
        )
        temp_file = batch_file.with_name(batch_file.name + ".tmp")
        with temp_file.open("wb") as handle:
            writer.write(handle)
        os.replace(temp_file, batch_file)
        new_batch_files.add(batch_name)
        total_pages += page_cursor
        batch_entries.append(
            {
                "file": batch_name,
                "pages": page_cursor,
                "students": batch_students,
            }
        )
        say(f"Wrote {batch_file} ({page_cursor} pages, {len(batch_students)} students)")

    # Preserve grades from the store into the newly rebuilt sheet.
    write_grading_sheet(batch_path / "grading_sheet.csv", grading_rows, bank)
    save_grade_store(batch_path, bank)

    # Remove batch PDFs that were generated by an older run but no longer
    # exist in this run (e.g. after changing batch size).  Only files listed
    # in our own previous manifest are candidates.
    for old_name in old_batch_files:
        if old_name in new_batch_files:
            continue
        old_file = batch_path / old_name
        if old_file.is_file():
            old_file.unlink()
            say(f"Removed stale batch PDF: {old_name}")

    pdf_audit_counts = _audit_counts(batch_path / "reassoc_audit.csv")
    ed_audit_counts = _audit_counts(batch_path / "edrawings_audit.csv")
    manifest_payload = {
        "version": 1,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "cad_root": str(cad_path),
        "export_dir": str(export_path),
        "batch_size": batch_size,
        "student_count": len(students),
        "batch_count": len(batch_entries),
        "total_pages": total_pages,
        "batches": batch_entries,
        "pdf_audit": pdf_audit_counts,
        "edrawings_audit": ed_audit_counts,
    }
    manifest_path = batch_path / "batch_manifest.json"
    with manifest_path.open("w", encoding="utf-8") as handle:
        json.dump(manifest_payload, handle, indent=2, ensure_ascii=False)
        handle.write("\n")

    summary = {
        "batch_dir": str(batch_path),
        "batch_count": len(batch_entries),
        "student_count": len(students),
        "total_pages": total_pages,
        "batches": batch_entries,
        "grading_sheet": str(batch_path / "grading_sheet.csv"),
        "batch_manifest": str(manifest_path),
        "reassoc_audit": str(batch_path / "reassoc_audit.csv"),
        "edrawings_audit": str(batch_path / "edrawings_audit.csv"),
        "pdf_audit_counts": pdf_audit_counts,
        "edrawings_audit_counts": ed_audit_counts,
        "log": messages,
    }
    say(
        f"Done: {summary['batch_count']} batch PDFs, "
        f"{summary['student_count']} students, {summary['total_pages']} pages."
    )
    return summary
