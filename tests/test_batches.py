from __future__ import annotations

import csv
import unittest
from pathlib import Path

from pypdf import PdfReader

from me130_grading.roster import get_student_pdf_bytes, load_students

from tests._helpers import make_mini_batches, workspace_tmp


class BatchTests(unittest.TestCase):
    def test_batches_headers_audits_and_page_ranges(self) -> None:
        with workspace_tmp("batches") as root:
            cad, export, batches, summary = make_mini_batches(root)

            self.assertEqual(summary["student_count"], 3)
            self.assertEqual(summary["batch_count"], 2)
            self.assertEqual(summary["total_pages"], 7)
            self.assertEqual(summary["pdf_audit_counts"], {"EXACT_OK": 2, "AMBIGUOUS_SHARED": 1, "UNMATCHED": 1})
            self.assertEqual(summary["edrawings_audit_counts"], {"AMBIGUOUS_SHARED": 1})

            batch_files = sorted(batches.glob("Batch_*.pdf"))
            self.assertEqual([p.name for p in batch_files], [
                "Batch_01_alice1-bob222.pdf",
                "Batch_02_carol3-carol3.pdf",
            ])
            self.assertEqual(len(PdfReader(str(batch_files[0])).pages), 6)
            self.assertEqual(len(PdfReader(str(batch_files[1])).pages), 1)

            first_text = PdfReader(str(batch_files[0])).pages[0].extract_text()
            self.assertIn("STUDENT: alice_1_111_project", first_text)
            self.assertIn("COLLISION(1)", first_text)
            self.assertIn("ED_COLLISION(1)", first_text)
            self.assertIn("CAD path:", first_text)

            with (batches / "grading_sheet.csv").open(encoding="utf-8-sig") as handle:
                rows = list(csv.DictReader(handle))
            by_folder = {row["student_folder"]: row for row in rows}
            alice = by_folder["alice_1_111_project"]
            self.assertEqual((alice["start_page"], alice["end_page"]), ("1", "3"))
            self.assertEqual(alice["matched_pdfs"], "2")
            self.assertEqual(alice["ambiguous_flags"], "1")
            self.assertEqual(alice["matched_edrawings"], "1")
            self.assertEqual(alice["edrawing_ambiguous_flags"], "1")
            self.assertEqual(by_folder["carol_3_333_project"]["status"], "NO_CAD")
            self.assertEqual(by_folder["carol_3_333_project"]["page_count"], "1")

            students = load_students(batches)
            self.assertEqual(students[0]["page_count"], 3)
            pdf_bytes, filename = get_student_pdf_bytes(batches, 0)
            self.assertTrue(filename.endswith(".pdf"))
            self.assertEqual(len(PdfReader(__import__("io").BytesIO(pdf_bytes)).pages), 3)


if __name__ == "__main__":
    unittest.main()
