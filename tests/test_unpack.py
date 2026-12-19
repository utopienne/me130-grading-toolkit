from __future__ import annotations

import csv
import io
import zipfile
import unittest
from pathlib import Path

from me130_grading.unpack import unpack_submissions

from tests._helpers import workspace_tmp


def _zip_bytes(files: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    return buffer.getvalue()


class UnpackTests(unittest.TestCase):
    def test_grouping_nested_zips_and_loose_files(self) -> None:
        inner = _zip_bytes(
            {
                "part.SLDPRT": b"part",
                "drawing.SLDDRW": b"drawing",
                "assembly.SLDASM": b"assembly",
                "nested.zip": _zip_bytes({"notes.txt": b"notes"}),
            }
        )
        outer = _zip_bytes(
            {
                "alice_1_111_project.zip": inner,
                "alice_1_222_extra.txt": b"extra",
                "bob_2_333_notes.pdf": b"notes",
                "weirdfile.txt": b"unknown",
                "../escape.txt": b"nope",
            }
        )
        with workspace_tmp("unpack") as root:
            zip_path = root / "submissions.zip"
            zip_path.write_bytes(outer)
            cad_root = root / "cad"
            summary = unpack_submissions(zip_path, cad_root, log=[])

            self.assertEqual(summary["student_count"], 3)
            self.assertEqual(summary["with_loose_attachments"], 1)
            self.assertEqual(summary["unmatched_loose_files"], 1)
            self.assertTrue((cad_root / "alice_1_111_project" / "part.SLDPRT").is_file())
            self.assertTrue(
                (cad_root / "alice_1_111_project" / "_loose_uploads" / "alice_1_222_extra.txt").is_file()
            )
            self.assertTrue((cad_root / "alice_1_111_project" / "nested" / "notes.txt").is_file())
            self.assertFalse((cad_root / "alice_1_111_project" / "nested.zip").exists())
            self.assertTrue((cad_root / "bob_2" / "_loose_uploads" / "bob_2_333_notes.pdf").is_file())
            self.assertTrue((cad_root / "_Unsorted_Uploads" / "weirdfile.txt").is_file())
            self.assertFalse((root / "escape.txt").exists())

            with (cad_root / "manifest_audit.csv").open(encoding="utf-8-sig") as handle:
                manifest = list(csv.DictReader(handle))
            by_folder = {row["student_folder"]: row for row in manifest}
            self.assertEqual(by_folder["alice_1_111_project"]["source_type"], "mixed")
            self.assertEqual(by_folder["alice_1_111_project"]["total_cad"], "3")
            self.assertEqual(by_folder["alice_1_111_project"]["loose_files_attached"], "1")
            self.assertEqual(by_folder["bob_2"]["no_cad"], "True")
            self.assertEqual(by_folder["bob_2"]["source_type"], "loose")
            self.assertEqual(by_folder["_Unsorted_Uploads"]["source_type"], "unmatched")

    def test_refuses_nonempty_root_without_overwrite(self) -> None:
        outer = _zip_bytes({"alice_1_111_project.zip": _zip_bytes({"part.SLDPRT": b"x"})})
        with workspace_tmp("overwrite") as root:
            zip_path = root / "submissions.zip"
            zip_path.write_bytes(outer)
            cad_root = root / "cad"
            cad_root.mkdir()
            (cad_root / "keep.txt").write_text("keep", encoding="utf-8")
            with self.assertRaises(FileExistsError):
                unpack_submissions(zip_path, cad_root, log=[])
            self.assertTrue((cad_root / "keep.txt").is_file())
            unpack_submissions(zip_path, cad_root, overwrite=True, log=[])
            self.assertFalse((cad_root / "keep.txt").exists())
            self.assertTrue((cad_root / "alice_1_111_project" / "part.SLDPRT").is_file())


if __name__ == "__main__":
    unittest.main()
