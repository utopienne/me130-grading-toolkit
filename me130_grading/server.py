"""Local browser front-end for the ME-130 grading toolkit.

Runs a threaded HTTP server on 127.0.0.1 only.  No files are uploaded to a
remote service; the browser is just the UI for the local Python process.
"""

from __future__ import annotations

import csv
import http.client
import json
import mimetypes
import re
import subprocess
import sys
import threading
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from .batches import build_batches
from .config import Config
from .desktop import find_task_scheduler, open_path
from .export import GRADING_SHEET_FIELDS, export_csvs, write_grading_sheet
from .grades import (
    FLAG_OPTIONS,
    load_grade_store,
    read_sheet_rows,
    save_grade_store,
    sync_store_from_sheet,
    update_grade,
    validate_score,
)
from .matching import list_student_dirs
from .roster import get_student_pdf_bytes, load_students, summarize_students
from .unpack import is_junk_name, unpack_submissions

APP_NAME = "me130-grading-toolkit"
VERSION = "0.1.0"
WEB_DIR = Path(__file__).resolve().parent / "web"
DEFAULT_PORT = 8765


class AppState:
    def __init__(self, config_path: str | Path):
        self.config_path = Path(config_path).resolve()
        self.config = Config.load(self.config_path)
        self.lock = threading.RLock()
        self.last_log: list[str] = []

    def save_config(self) -> None:
        self.config.save(self.config_path)

    def _count_exports(self, directory: Path) -> tuple[int, int]:
        if not directory.is_dir():
            return 0, 0
        pdf = 0
        easm = 0
        for path in directory.rglob("*"):
            if not path.is_file() or is_junk_name(path.name):
                continue
            suffix = path.suffix.lower()
            if suffix == ".pdf":
                pdf += 1
            elif suffix == ".easm":
                easm += 1
        return pdf, easm

    def _manifest_stats(self, cad_root: Path) -> dict[str, Any]:
        path = cad_root / "manifest_audit.csv"
        if not path.exists():
            return {}
        try:
            with path.open("r", encoding="utf-8-sig", newline="") as handle:
                rows = list(csv.DictReader(handle))
        except Exception:  # noqa: BLE001
            return {}
        return {
            "manifest_rows": len(rows),
            "no_cad": sum(
                1
                for row in rows
                if str(row.get("no_cad", "")).lower() in {"true", "1", "yes"}
            ),
            "no_sw_cad": sum(
                1
                for row in rows
                if str(row.get("no_sw_cad", "")).lower() in {"true", "1", "yes"}
            ),
            "unmatched_loose_files": sum(
                int(float(row.get("total_files") or 0))
                for row in rows
                if row.get("student_folder") == "_Unsorted_Uploads"
            ),
        }

    def setup_snapshot(self) -> dict[str, Any]:
        cfg = self.config
        snapshot: dict[str, Any] = {
            "config_path": str(self.config_path),
            "task_scheduler": (
                str(find_task_scheduler()) if find_task_scheduler() else None
            ),
            "zip": {"path": str(cfg.zip_path) if cfg.submissions_zip else "", "exists": False},
            "cad": {"path": str(cfg.cad_path) if cfg.cad_root else "", "exists": False},
            "export": {"path": str(cfg.export_path) if cfg.export_dir else "", "exists": False},
            "batch": {"path": str(cfg.batch_path) if cfg.batch_dir else "", "exists": False},
        }
        if cfg.submissions_zip:
            zpath = cfg.zip_path
            snapshot["zip"].update(
                {
                    "exists": zpath.is_file(),
                    "size": zpath.stat().st_size if zpath.is_file() else 0,
                }
            )
        if cfg.cad_root:
            cpath = cfg.cad_path
            snapshot["cad"].update(
                {
                    "exists": cpath.is_dir(),
                    "student_count": len(list_student_dirs(cpath)),
                    "manifest_exists": (cpath / "manifest_audit.csv").is_file(),
                    "stats": self._manifest_stats(cpath),
                }
            )
        if cfg.export_dir:
            epath = cfg.export_path
            exists = epath.is_dir()
            pdf_count, easm_count = self._count_exports(epath) if exists else (0, 0)
            snapshot["export"].update(
                {
                    "exists": exists,
                    "pdf_count": pdf_count,
                    "easm_count": easm_count,
                }
            )
        if cfg.batch_dir:
            bpath = cfg.batch_path
            batch_count = 0
            sheet_rows: list[dict[str, str]] = []
            if bpath.is_dir():
                manifest = bpath / "batch_manifest.json"
                if manifest.is_file():
                    try:
                        with manifest.open("r", encoding="utf-8") as handle:
                            data = json.load(handle)
                        batch_count = int(data.get("batch_count", 0))
                    except Exception:  # noqa: BLE001
                        batch_count = len(list(bpath.glob("Batch_*.pdf")))
                else:
                    batch_count = len(list(bpath.glob("Batch_*.pdf")))
                sheet_rows = read_sheet_rows(bpath / "grading_sheet.csv")
            snapshot["batch"].update(
                {
                    "exists": bpath.is_dir(),
                    "batch_count": batch_count,
                    "student_count": len(sheet_rows),
                    "sheet_exists": (bpath / "grading_sheet.csv").is_file(),
                    "grades_json": (bpath / "grades.json").is_file(),
                }
            )
        return snapshot

    def students_payload(self) -> dict[str, Any]:
        if not self.config.batch_dir:
            return {
                "students": [],
                "summary": summarize_students([]),
            }
        students = load_students(self.config.batch_path)
        return {
            "students": students,
            "summary": summarize_students(students),
        }

    def payload(self) -> dict[str, Any]:
        students_payload = self.students_payload()
        return {
            "app": APP_NAME,
            "version": VERSION,
            "config": self.config.to_dict(),
            "setup": self.setup_snapshot(),
            "students": students_payload["students"],
            "summary": students_payload["summary"],
            "last_log": self.last_log,
        }


def _json_bytes(data: Any) -> bytes:
    return json.dumps(data, ensure_ascii=False).encode("utf-8")


def _open_dialog(options: dict[str, Any]) -> str:
    """Run the native picker in a child process and return its selection."""
    initial = str(options.get("initialdir") or "")
    if initial:
        try:
            candidate = Path(initial).expanduser()
            if candidate.is_file():
                initial = str(candidate.parent)
            elif not candidate.exists():
                initial = str(candidate.parent) if candidate.parent.exists() else str(Path.cwd())
        except OSError:
            initial = str(Path.cwd())
    else:
        initial = str(Path.cwd())
    payload = dict(options)
    payload["initialdir"] = initial
    command = [sys.executable]
    if not getattr(sys, "frozen", False):
        command += ["-m", "me130_grading"]
    command += ["--dialog", json.dumps(payload, ensure_ascii=False)]
    creationflags = 0x08000000 if sys.platform.startswith("win") else 0  # CREATE_NO_WINDOW
    try:
        completed = subprocess.run(
            command,
            cwd=str(Path(__file__).resolve().parent.parent),
            capture_output=True,
            text=True,
            timeout=600,
            creationflags=creationflags,
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("The file dialog timed out.") from exc
    if completed.returncode != 0 and not completed.stdout.strip():
        raise RuntimeError(
            completed.stderr.strip() or f"File dialog exited with {completed.returncode}"
        )
    return completed.stdout.strip()


class GradeServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    state: AppState


class GradeHandler(BaseHTTPRequestHandler):
    server_version = "ME130GradingToolkit"

    # -- helpers ---------------------------------------------------------
    @property
    def state(self) -> AppState:
        return self.server.state  # type: ignore[attr-defined]

    def log_message(self, fmt: str, *args: Any) -> None:
        # Keep the console readable; the UI has its own activity log.
        return

    def _send(self, status: int, body: bytes, content_type: str, extra_headers: dict[str, str] | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        if extra_headers:
            for key, value in extra_headers.items():
                self.send_header(key, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _send_json(self, status: int, data: Any) -> None:
        self._send(status, _json_bytes(data), "application/json; charset=utf-8")

    def _error(self, status: int, message: str, *, extra: dict[str, Any] | None = None) -> None:
        payload: dict[str, Any] = {"ok": False, "error": message}
        if extra:
            payload.update(extra)
        self._send_json(status, payload)

    def _read_json(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0") or 0)
        if length <= 0:
            return {}
        if length > 5_000_000:
            raise ValueError("Request body is too large")
        raw = self.rfile.read(length)
        data = json.loads(raw.decode("utf-8"))
        if not isinstance(data, dict):
            raise ValueError("JSON body must be an object")
        return data

    def _serve_file(self, path: Path, *, download: bool = False) -> None:
        if not path.is_file():
            self._error(404, "File not found")
            return
        content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        body = path.read_bytes()
        headers: dict[str, str] = {}
        if download:
            headers["Content-Disposition"] = f'attachment; filename="{path.name}"'
        self._send(200, body, content_type, headers)

    def _route_index(self) -> None:
        self._serve_file(WEB_DIR / "index.html")

    def _route_static(self, relative: str) -> None:
        target = (WEB_DIR / relative).resolve()
        if not target.is_relative_to(WEB_DIR.resolve()) or not target.is_file():
            self._error(404, "Static file not found")
            return
        self._serve_file(target)

    # -- GET -------------------------------------------------------------
    def do_GET(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlparse(self.path)
        path = urllib.parse.unquote(parsed.path)
        try:
            if path in ("/", "/index.html"):
                self._route_index()
                return
            if path.startswith("/static/"):
                self._route_static(path[len("/static/"):])
                return
            if path == "/api/health":
                self._send_json(
                    200, {"ok": True, "app": APP_NAME, "version": VERSION}
                )
                return
            if path == "/api/state":
                self._send_json(200, self.state.payload())
                return
            if path == "/api/students":
                payload = self.state.students_payload()
                self._send_json(
                    200,
                    {
                        "ok": True,
                        "students": payload["students"],
                        "summary": payload["summary"],
                        "setup": self.state.setup_snapshot(),
                    },
                )
                return
            match = re.match(r"^/api/student/(\d+)/pdf$", path)
            if match:
                index = int(match.group(1))
                try:
                    pdf_bytes, filename = get_student_pdf_bytes(
                        self.state.config.batch_path, index
                    )
                except (IndexError, FileNotFoundError) as exc:
                    self._error(404, str(exc))
                    return
                self._send(
                    200,
                    pdf_bytes,
                    "application/pdf",
                    {
                        "Content-Disposition": f'inline; filename="{filename}"',
                    },
                )
                return
            if path.startswith("/files/"):
                relative = path[len("/files/"):]
                self._serve_batch_file(relative)
                return
            self._error(404, "Not found")
        except Exception as exc:  # noqa: BLE001
            self._error(500, f"Server error: {exc}")

    # -- POST ------------------------------------------------------------
    def do_POST(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlparse(self.path)
        path = urllib.parse.unquote(parsed.path)
        try:
            body = self._read_json()
        except Exception as exc:  # noqa: BLE001
            self._error(400, f"Invalid JSON: {exc}")
            return
        try:
            if path == "/api/config":
                self._handle_config(body)
            elif path == "/api/browse":
                self._handle_browse(body)
            elif path == "/api/unpack":
                self._handle_unpack(body)
            elif path == "/api/build":
                self._handle_build(body)
            elif path == "/api/grade":
                self._handle_grade(body)
            elif path == "/api/export":
                self._handle_export(body)
            elif path == "/api/sync-from-csv":
                self._handle_sync_from_csv(body)
            elif path == "/api/open":
                self._handle_open(body)
            else:
                self._error(404, "Not found")
        except FileExistsError as exc:
            self._error(409, str(exc))
        except (ValueError, FileNotFoundError, NotADirectoryError, PermissionError) as exc:
            self._error(400, str(exc))
        except Exception as exc:  # noqa: BLE001
            self._error(500, f"Server error: {exc}")

    # -- API implementations --------------------------------------------
    def _handle_config(self, body: dict[str, Any]) -> None:
        with self.state.lock:
            merged = self.state.config.to_dict()
            for key, value in body.items():
                if key in merged:
                    merged[key] = value
            self.state.config = Config.from_dict(merged)
            self.state.save_config()
            self._send_json(200, self.state.payload())

    def _handle_browse(self, body: dict[str, Any]) -> None:
        try:
            selected = _open_dialog(body)
        except Exception as exc:  # noqa: BLE001
            self._error(500, f"Could not open file picker: {exc}")
            return
        self._send_json(200, {"ok": True, "path": selected})

    def _handle_unpack(self, body: dict[str, Any]) -> None:
        with self.state.lock:
            cfg = self.state.config
            if not cfg.submissions_zip or not cfg.cad_root:
                raise ValueError("Set the Canvas zip and CAD root paths first.")
            log: list[str] = []
            summary = unpack_submissions(
                cfg.zip_path,
                cfg.cad_path,
                overwrite=bool(body.get("overwrite")),
                min_parts=cfg.min_parts,
                min_drawings=cfg.min_drawings,
                min_assemblies=cfg.min_assemblies,
                log=log,
            )
            self.state.last_log = log
            self._send_json(200, {"ok": True, "result": summary})

    def _handle_build(self, body: dict[str, Any]) -> None:
        with self.state.lock:
            cfg = self.state.config
            if not cfg.cad_root or not cfg.export_dir or not cfg.batch_dir:
                raise ValueError("Set the CAD root, export folder and batch folder first.")
            log: list[str] = []
            summary = build_batches(
                cfg.cad_path,
                cfg.export_path,
                cfg.batch_path,
                batch_size=cfg.batch_size,
                min_good_bytes=cfg.min_good_bytes,
                log=log,
            )
            self.state.last_log = log
            self._send_json(200, {"ok": True, "result": summary})

    def _handle_grade(self, body: dict[str, Any]) -> None:
        with self.state.lock:
            cfg = self.state.config
            batch_dir = cfg.batch_path
            sheet_path = batch_dir / "grading_sheet.csv"
            rows = read_sheet_rows(sheet_path)
            if not rows:
                raise FileNotFoundError("No grading_sheet.csv found. Build batches first.")
            index = int(body.get("index", -1))
            if index < 0 or index >= len(rows):
                raise ValueError("Student index out of range.")
            score, warning = validate_score(
                str(body.get("score", "")), cfg.points_possible
            )
            if warning and warning.startswith("Score must be numeric"):
                raise ValueError(warning)
            if warning and warning.startswith("Score cannot be negative"):
                raise ValueError(warning)
            flags = [
                str(flag)
                for flag in body.get("flags", [])
                if str(flag) in FLAG_OPTIONS
            ]
            grader = str(body.get("grader", "") or "").strip()
            comments = str(body.get("comments", "") or "")
            store = load_grade_store(batch_dir)
            folder = rows[index].get("student_folder", "")
            update_grade(
                store,
                folder,
                score=score,
                comments=comments,
                flags=flags,
                grader=grader,
            )
            save_grade_store(batch_dir, store)
            csv_warning = ""
            try:
                write_grading_sheet(sheet_path, rows, store)
            except PermissionError:
                csv_warning = (
                    "grades.json was saved, but grading_sheet.csv is open in "
                    "another program (probably Excel). Close it to refresh the CSV."
                )
            students = load_students(batch_dir, store)
            self._send_json(
                200,
                {
                    "ok": True,
                    "student": students[index],
                    "summary": summarize_students(students),
                    "warning": " ".join(part for part in (warning or "", csv_warning) if part),
                    "log": [
                        f"Saved grade for {folder}"
                        + (f" ({score})" if score else "")
                    ],
                },
            )

    def _handle_export(self, body: dict[str, Any]) -> None:
        with self.state.lock:
            cfg = self.state.config
            if not cfg.batch_dir:
                raise ValueError("Set the batch output folder first.")
            result = export_csvs(
                cfg.batch_path,
                assignment_name=cfg.assignment_name,
                points_possible=cfg.points_possible,
            )
            self._send_json(
                200,
                {
                    "ok": True,
                    "result": result,
                    "downloads": [
                        {"label": "Grading sheet CSV", "url": "/files/grading_sheet.csv"},
                        {"label": "Canvas gradebook CSV", "url": "/files/canvas_grades.csv"},
                        {"label": "Comments CSV", "url": "/files/feedback.csv"},
                    ],
                },
            )

    def _handle_sync_from_csv(self, body: dict[str, Any]) -> None:
        with self.state.lock:
            cfg = self.state.config
            if not cfg.batch_dir:
                raise ValueError("Set the batch output folder first.")
            sync_store_from_sheet(cfg.batch_path)
            self._send_json(200, self.state.payload())

    def _handle_open(self, body: dict[str, Any]) -> None:
        kind = str(body.get("kind", "")).strip()
        cfg = self.state.config
        target: Path
        if kind == "task_scheduler":
            found = find_task_scheduler()
            if not found:
                raise FileNotFoundError(
                    "SOLIDWORKS Task Scheduler was not found. Open it from the "
                    "SOLIDWORKS Tools menu on the machine running SOLIDWORKS."
                )
            target = found
        elif kind == "export_dir":
            target = cfg.export_path
        elif kind == "batch_dir":
            target = cfg.batch_path
        elif kind == "cad_root":
            target = cfg.cad_path
        elif kind in {"student_cad", "student_edrawing"}:
            index = int(body.get("index", -1))
            students = load_students(cfg.batch_path)
            if index < 0 or index >= len(students):
                raise ValueError("Student index out of range.")
            student = students[index]
            if kind == "student_cad":
                target = Path(student["cad_folder_path"])
            else:
                edrawings = student.get("edrawing_files") or []
                if not edrawings:
                    raise FileNotFoundError("No matching eDrawing for this student.")
                target = Path(edrawings[0])
        else:
            raise ValueError(f"Unknown open target: {kind}")
        open_path(target)
        self._send_json(200, {"ok": True, "path": str(target)})

    # -- files -----------------------------------------------------------
    def _serve_batch_file(self, relative: str) -> None:
        batch_dir = self.state.config.batch_path.resolve()
        relative_path = Path(relative)
        if relative_path.is_absolute() or ".." in relative_path.parts:
            self._error(404, "File not found")
            return
        target = (batch_dir / relative_path).resolve()
        if not target.is_relative_to(batch_dir) or not target.is_file():
            self._error(404, "File not found")
            return
        name = target.name
        allowed_names = {
            "grading_sheet.csv",
            "canvas_grades.csv",
            "feedback.csv",
            "reassoc_audit.csv",
            "edrawings_audit.csv",
            "batch_manifest.json",
        }
        allowed = (
            name in allowed_names
            or (target.parent == batch_dir and name.startswith("Batch_") and name.endswith(".pdf"))
            or (
                target.parent.parent == batch_dir
                and target.parent.name == "batch_slices"
                and name.endswith(".csv")
            )
        )
        if not allowed:
            self._error(404, "File not found")
            return
        download = not name.endswith(".pdf")
        self._serve_file(target, download=download)


def _existing_instance(host: str, port: int) -> bool:
    try:
        connection = http.client.HTTPConnection(host, port, timeout=1.5)
        connection.request("GET", "/api/health")
        response = connection.getresponse()
        body = response.read()
        connection.close()
        data = json.loads(body.decode("utf-8"))
        return bool(data.get("ok") and data.get("app") == APP_NAME)
    except Exception:  # noqa: BLE001
        return False


def run_web(
    config_path: str | Path,
    *,
    port: int = DEFAULT_PORT,
    host: str = "127.0.0.1",
    open_browser: bool = True,
) -> None:
    state = AppState(config_path)
    if _existing_instance(host, port):
        url = f"http://{host}:{port}/"
        print(f"ME-130 Grading Toolkit is already running at {url}")
        if open_browser:
            webbrowser.open(url)
        return

    server: GradeServer | None = None
    for candidate in range(port, port + 20):
        try:
            server = GradeServer((host, candidate), GradeHandler)
            break
        except OSError:
            continue
    if server is None:
        raise RuntimeError("Could not find a free local port.")
    server.state = state
    actual_port = server.server_address[1]
    url = f"http://{host}:{actual_port}/"
    print("ME-130 Grading Toolkit")
    print(f"Open: {url}")
    print("Close this window (or press Ctrl+C) to stop the local server.")
    if open_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping...")
    finally:
        server.server_close()
