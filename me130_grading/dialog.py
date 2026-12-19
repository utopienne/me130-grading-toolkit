"""Native file/folder picker process used by the local web app.

The browser cannot give a web app a real Windows path.  The server launches
this module as a short-lived child process; the child shows a normal OS dialog
and prints the selected path on stdout.
"""

from __future__ import annotations

import json
import sys
from typing import Any


def show_dialog(options: dict[str, Any]) -> str:
    try:
        import tkinter as tk
        from tkinter import filedialog
    except Exception as exc:  # noqa: BLE001
        print(f"Tkinter is unavailable: {exc}", file=sys.stderr)
        return ""

    kind = str(options.get("kind") or "file").lower()
    title = str(options.get("title") or "Select a path")
    initialdir = str(options.get("initialdir") or "")
    initialfile = str(options.get("initialfile") or "")

    root = tk.Tk()
    root.withdraw()
    try:
        root.attributes("-topmost", True)
        root.update()
        if kind == "dir":
            selected = filedialog.askdirectory(
                parent=root,
                title=title,
                initialdir=initialdir or None,
                mustexist=True,
            )
        else:
            filetypes = options.get("filetypes") or [
                ("All files", "*.*"),
                ("Zip archives", "*.zip"),
            ]
            selected = filedialog.askopenfilename(
                parent=root,
                title=title,
                initialdir=initialdir or None,
                initialfile=initialfile or None,
                filetypes=filetypes,
            )
    finally:
        try:
            root.destroy()
        except Exception:  # noqa: BLE001
            pass
    return str(selected or "")


def dialog_main(payload: str) -> int:
    try:
        options = json.loads(payload)
    except json.JSONDecodeError as exc:
        print(f"Invalid dialog payload: {exc}", file=sys.stderr)
        return 2
    selected = show_dialog(options)
    print(selected)
    return 0


if __name__ == "__main__":
    payload = sys.argv[1] if len(sys.argv) > 1 else "{}"
    raise SystemExit(dialog_main(payload))
