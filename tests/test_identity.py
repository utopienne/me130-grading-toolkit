from __future__ import annotations

import unittest

from me130_grading.identity import (
    identity_key,
    parse_identity,
    safe_folder_name,
    student_dir_name,
)


class IdentityTests(unittest.TestCase):
    def test_zip_student_name(self) -> None:
        parsed = parse_identity("studentname_123456_789012_final solidworks-1")
        self.assertIsNotNone(parsed)
        assert parsed is not None
        self.assertEqual(parsed["username"], "studentname")
        self.assertEqual(parsed["user_id"], "123456")
        self.assertEqual(parsed["submission_id"], "789012")
        self.assertEqual(parsed["title"], "final solidworks-1")

    def test_loose_file_name(self) -> None:
        parsed = parse_identity("studentname_234567_890123_Project Proposal.txt")
        self.assertIsNotNone(parsed)
        assert parsed is not None
        self.assertEqual(parsed["username"], "studentname")
        self.assertEqual(parsed["user_id"], "234567")

    def test_username_with_underscore(self) -> None:
        parsed = parse_identity(
            "studentname_LATE_123456_789012_FINAL COMPLETE",
            is_filename=False,
        )
        self.assertIsNotNone(parsed)
        assert parsed is not None
        self.assertEqual(parsed["username"], "studentname_LATE")
        self.assertEqual(parsed["user_id"], "123456")
        self.assertEqual(parsed["submission_id"], "789012")

    def test_loose_only_folder_name(self) -> None:
        parsed = parse_identity("bob_2", is_filename=False)
        self.assertEqual(parsed, {
            "username": "bob",
            "user_id": "2",
            "submission_id": "",
            "title": "",
        })

    def test_identity_key_and_loose_folder(self) -> None:
        self.assertEqual(identity_key("alice_1_111_project.zip"), ("alice", "1"))
        self.assertEqual(student_dir_name("alice_1_111_project.zip"), "alice_1")

    def test_unrecognized_name(self) -> None:
        self.assertIsNone(parse_identity("weirdfile.txt"))
        self.assertEqual(student_dir_name("weirdfile.txt"), "_Unsorted_Uploads")

    def test_safe_folder_name(self) -> None:
        self.assertEqual(safe_folder_name("a:b?c"), "a_b_c")


if __name__ == "__main__":
    unittest.main()
