"""Small desktop integrations (Windows-first, with macOS/Linux fallbacks)."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


def find_task_scheduler() -> Path | None:
    """Locate SOLIDWORKS Task Scheduler if it is installed."""
    candidates: list[Path] = []
    for env_name in ("ProgramFiles", "ProgramFiles(x86)"):
        base = os.environ.get(env_name)
        if not base:
            continue
        candidates.append(
            Path(base)
            / "SOLIDWORKS Corp"
            / "SOLIDWORKS"
            / "swScheduler"
            / "swScheduler.exe"
        )
        candidates.append(
            Path(base)
            / "SOLIDWORKS Corp"
            / "SOLIDWORKS (2)"
            / "swScheduler"
            / "swScheduler.exe"
        )
    for base in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)")):
        if not base:
            continue
        solidworks_root = Path(base) / "SOLIDWORKS Corp"
        if solidworks_root.is_dir():
            candidates.extend(
                sorted(solidworks_root.glob("*/swScheduler/swScheduler.exe"))
            )
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None


def open_path(path: str | Path) -> None:
    """Open a file or folder with the operating system's default handler."""
    target = Path(path).expanduser().resolve()
    if not target.exists():
        raise FileNotFoundError(f"Path not found: {target}")
    if sys.platform.startswith("win"):
        os.startfile(str(target))  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(target)])
    else:
        subprocess.Popen(["xdg-open", str(target)])
