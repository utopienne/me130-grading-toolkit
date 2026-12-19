from __future__ import annotations

import shutil
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from fpdf import FPDF

from me130_grading.batches import build_batches


@contextmanager
def workspace_tmp(prefix: str) -> Iterator[Path]:
    base = Path(__file__).resolve().parent / "_tmp"
    base.mkdir(parents=True, exist_ok=True)
    directory = base / f"{prefix}_{uuid.uuid4().hex[:8]}"
    directory.mkdir()
    try:
        yield directory
    finally:
        shutil.rmtree(directory, ignore_errors=True)


def write_pdf(path: Path, text: str = "test") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("helvetica", size=12)
    pdf.cell(40, 10, text)
    pdf.output(str(path))


def make_mini_batches(root: Path):
    """Create a tiny two-student + no-CAD dataset and build batches."""
    cad = root / "cad"
    alice = cad / "alice_1_111_project"
    bob = cad / "bob_2_222_project"
    carol = cad / "carol_3_333_project"
    for folder in (alice, bob, carol):
        folder.mkdir(parents=True)
    for folder in (alice, bob):
        (folder / "shared.SLDDRW").write_bytes(b"x")
        (folder / "assembly.SLDASM").write_bytes(b"x")
    (alice / "gear.SLDDRW").write_bytes(b"x")
    (alice / "gear.SLDPRT").write_bytes(b"x")
    (bob / "shaft.SLDDRW").write_bytes(b"x")
    (bob / "shaft.SLDPRT").write_bytes(b"x")

    export = root / "export"
    export.mkdir()
    write_pdf(export / "gear.pdf", "gear")
    write_pdf(export / "shaft.pdf", "shaft")
    write_pdf(export / "shared.pdf", "shared")
    write_pdf(export / "unmatched.pdf", "unmatched")
    (export / "assembly.EASM").write_bytes(b"easm")

    batches = root / "batches"
    summary = build_batches(
        cad,
        export,
        batches,
        batch_size=2,
        min_good_bytes=100,
    )
    return cad, export, batches, summary
