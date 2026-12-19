from __future__ import annotations

import csv
import unittest
from pathlib import Path

from me130_grading.matching import match_pdfs, norm_stem

from tests._helpers import workspace_tmp


class MatchingTests(unittest.TestCase):
    def test_norm_stem_strips_repeated_suffixes(self) -> None:
        self.assertEqual(norm_stem("Gear - Drawing"), "gear")
        self.assertEqual(norm_stem("Gear_drawing_sheet"), "gear")
        self.assertEqual(norm_stem("Final Assembly - Sheet1"), "finalassemblysheet1")

    def test_exact_fuzzy_ambiguous_unmatched(self) -> None:
        with workspace_tmp("matching") as root:
            cad = root / "cad"
            alice = cad / "alice_1_111_project"
            bob = cad / "bob_2_222_project"
            alice.mkdir(parents=True)
            bob.mkdir(parents=True)
            (alice / "Gear.SLDDRW").write_bytes(b"x")
            (alice / "Shared.SLDDRW").write_bytes(b"x")
            (bob / "Shaft - Drawing.SLDDRW").write_bytes(b"x")
            (bob / "Shared.SLDDRW").write_bytes(b"x")

            export = root / "export"
            export.mkdir()
            # Matching only looks at names/sizes; it does not parse PDFs.
            (export / "gear.pdf").write_bytes(b"x" * 10)
            (export / "shaft.pdf").write_bytes(b"x" * 10)
            (export / "shared.pdf").write_bytes(b"x" * 10)
            (export / "orphan.pdf").write_bytes(b"x" * 10)

            audit = root / "audit.csv"
            assignments = match_pdfs(cad, export, audit, min_good_bytes=100)
            alice_items = {
                item.path.name: item.tier
                for item in assignments["alice_1_111_project"]
            }
            bob_items = {
                item.path.name: item.tier
                for item in assignments["bob_2_222_project"]
            }
            self.assertEqual(alice_items["gear.pdf"], "EXACT")
            self.assertEqual(alice_items["shared.pdf"], "AMBIGUOUS")
            self.assertEqual(bob_items["shaft.pdf"], "FUZZY")
            self.assertEqual(bob_items["shared.pdf"], "AMBIGUOUS")

            with audit.open(encoding="utf-8-sig") as handle:
                rows = list(csv.DictReader(handle))
            by_name = {row["pdf_file"]: row for row in rows}
            self.assertEqual(by_name["gear.pdf"]["status"], "EXACT_OK")
            self.assertEqual(by_name["shaft.pdf"]["status"], "FUZZY_OK")
            self.assertEqual(by_name["shared.pdf"]["status"], "AMBIGUOUS_SHARED")
            self.assertEqual(by_name["shared.pdf"]["candidates"], "alice_1_111_project; bob_2_222_project")
            self.assertEqual(by_name["orphan.pdf"]["status"], "UNMATCHED")
            self.assertEqual(len(by_name["orphan.pdf"]["candidates"]), 0)
            # Every small PDF was flagged as a blank suspect.
            self.assertEqual(by_name["gear.pdf"]["blank_suspect"], "True")


if __name__ == "__main__":
    unittest.main()
