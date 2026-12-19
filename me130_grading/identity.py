"""Parse Canvas/student identifiers out of folder and file names.

Canvas exports use names like::

    student_LATE_123456_789012_final project

The username is the prefix before the numeric Canvas user id (the second
numeric token), the Canvas user id is the 5-7 digit number, and the next
numeric token (when present) is the Canvas submission id.  The same pattern is
used for loose files, e.g. ``student_LATE_123456_789013_Project Proposal.txt``.
The username may contain underscores.
"""

from __future__ import annotations

import re
from pathlib import PurePath

_IDENTITY_RE = re.compile(
    # Canvas usernames can contain underscores (e.g. ``..._LATE_...``), so the
    # username is the shortest prefix before the numeric Canvas user id.
    r"^(?P<username>.+?)_(?P<user_id>\d+)"
    r"(?:_(?P<submission_id>\d+))?(?:_(?P<title>.*))?$"
)

_INVALID_FOLDER_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def cleanup_stem(name: str) -> str:
    """Remove one extension from a file name, or return the name unchanged."""
    return PurePath(name).stem if PurePath(name).suffix else name


def parse_identity(name: str, *, is_filename: bool = True) -> dict[str, str] | None:
    """Return ``username``, ``user_id``, ``submission_id`` and ``title``.

    ``is_filename`` strips the last extension first.  Folder names should pass
    ``False``.  Returns ``None`` when the name is not in the expected Canvas
    pattern.
    """
    stem = cleanup_stem(name) if is_filename else name
    match = _IDENTITY_RE.match(stem)
    if not match:
        return None
    return {
        "username": match.group("username"),
        "user_id": match.group("user_id"),
        "submission_id": match.group("submission_id") or "",
        "title": match.group("title") or "",
    }


def identity_key(name: str, *, is_filename: bool = True) -> tuple[str, str] | None:
    """Return ``(lowercase username, canvas user id)`` or ``None``."""
    parsed = parse_identity(name, is_filename=is_filename)
    if not parsed:
        return None
    return parsed["username"].lower(), parsed["user_id"]


def safe_folder_name(name: str) -> str:
    """Make a string usable as a Windows folder name."""
    cleaned = _INVALID_FOLDER_CHARS.sub("_", name).strip().rstrip(". ")
    return cleaned or "student"


def student_dir_name(name: str, *, is_filename: bool = True) -> str:
    """Create the folder name for a loose-only student submission."""
    parsed = parse_identity(name, is_filename=is_filename)
    if not parsed:
        return "_Unsorted_Uploads"
    return safe_folder_name(f"{parsed['username']}_{parsed['user_id']}")
