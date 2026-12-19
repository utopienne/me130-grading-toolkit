from __future__ import annotations

import csv
import unittest
from pathlib import Path

from me130_grading.export import export_csvs, merge_grade_slices, write_grading_sheet
from me130_grading.grades import (
    load_grade_store,
    read_sheet_rows,
    save_grade_store,
    update_grade,
)

from tests._helpers import make_mini_batches, workspace_tmp


class GradeExportTests(unittest.TestCase):
    def test_excel_cp1252_sheet_is_readable(self) -> None:
        with workspace_tmp("cp1252") as root:
            sheet = root / "grading_sheet.csv"
            sheet.write_bytes(
                "student_folder,score,comments\n"
                "bob_2_222_project,95,Nice\u00a0job\n".encode("cp1252")
            )
            rows = read_sheet_rows(sheet)
            self.assertEqual(rows[0]["score"], "95")
            self.assertIn("\u00a0", rows[0]["comments"])

    def test_grade_store_sheet_and_canvas_exports(self) -> None:
        with workspace_tmp("grades") as root:
            _cad, _export, batches, _summary = make_mini_batches(root)
            rows = read_sheet_rows(batches / "grading_sheet.csv")
            store = load_grade_store(batches)
            update_grade(
                store,
                "alice_1_111_project",
                score="95",
                comments="Nice work",
                flags=["Ref"],
                grader="Test TA",
            )
            save_grade_store(batches, store)
            write_grading_sheet(batches / "grading_sheet.csv", rows, store)

            result = export_csvs(
                batches,
                assignment_name="Final Project",
                points_possible=100,
            )
            self.assertTrue(Path(result["canvas_grades"]).is_file())
            self.assertTrue(Path(result["feedback"]).is_file())
            self.assertEqual(len(result["batch_slices"]), 2)

            with (batches / "grading_sheet.csv").open(encoding="utf-8-sig") as handle:
                sheet_rows = list(csv.DictReader(handle))
            by_folder = {row["student_folder"]: row for row in sheet_rows}
            self.assertEqual(by_folder["alice_1_111_project"]["score"], "95")
            self.assertEqual(by_folder["alice_1_111_project"]["comments"], "Nice work")
            self.assertEqual(by_folder["alice_1_111_project"]["flags"], "Ref")
            self.assertEqual(by_folder["alice_1_111_project"]["grader"], "Test TA")

            with (batches / "canvas_grades.csv").open(encoding="utf-8") as handle:
                canvas_rows = list(csv.reader(handle))
            self.assertEqual(
                canvas_rows[0],
                ["Student", "ID", "SIS User ID", "SIS Login ID", "Section", "Final Project"],
            )
            # Only the scored row should be sent to Canvas.
            self.assertEqual(canvas_rows[1], ["alice", "1", "", "", "", "95"])
            self.assertEqual(canvas_rows[2], ["Points Possible", "", "", "", "", "100"])
            self.assertEqual(len(canvas_rows), 3)

            with (batches / "feedback.csv").open(encoding="utf-8") as handle:
                feedback_rows = list(csv.reader(handle))
            self.assertEqual(feedback_rows, [["ID", "Comments"], ["1", "Nice work"]])

            # The app's source of truth survives a rebuild of the grading sheet.
            self.assertEqual(load_grade_store(batches)["alice_1_111_project"]["score"], "95")

    def test_merge_returned_slice_ignores_blank_rows(self) -> None:
        with workspace_tmp("merge") as root:
            _cad, _export, batches, _summary = make_mini_batches(root)
            returned = root / "returned_slice.csv"
            returned.write_text(
                "student_folder,score,comments,flags,grader\n"
                "bob_2_222_project,80,Merged note,Ref,TA Two\n"
                "carol_3_333_project,,,,TA Two\n",
                encoding="utf-8-sig",
            )
            result = merge_grade_slices(batches, [returned], points_possible=100)
            self.assertEqual(result["merged_rows"], 1)
            store = load_grade_store(batches)
            self.assertEqual(store["bob_2_222_project"]["score"], "80")
            self.assertEqual(store["bob_2_222_project"]["grader"], "TA Two")
            self.assertEqual(store["bob_2_222_project"]["flags"], ["Ref"])
            self.assertNotIn("carol_3_333_project", store)


if __name__ == "__main__":
    unittest.main()
