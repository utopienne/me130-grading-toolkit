"""Command-line entry point.

With no subcommand the local browser app starts.  The same pipeline is also
available as explicit CLI commands for scripted or headless grading runs.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__
from .batches import build_batches
from .config import Config
from .dialog import dialog_main
from .export import export_csvs, merge_grade_slices
from .server import DEFAULT_PORT, run_web
from .unpack import unpack_submissions


def _load_config(path: str) -> Config:
    return Config.load(path)


def _apply_override(cfg: Config, attr: str, value) -> None:
    if value is not None:
        setattr(cfg, attr, value)


def _cmd_unpack(args, cfg: Config) -> int:
    _apply_override(cfg, "submissions_zip", args.zip)
    _apply_override(cfg, "cad_root", args.cad_root)
    if not cfg.submissions_zip or not cfg.cad_root:
        raise ValueError("Set --zip and --cad-root (or the fields in config.json).")
    summary = unpack_submissions(
        cfg.zip_path,
        cfg.cad_path,
        overwrite=args.overwrite,
        min_parts=cfg.min_parts,
        min_drawings=cfg.min_drawings,
        min_assemblies=cfg.min_assemblies,
    )
    for line in summary["log"]:
        print(line)
    print()
    print(
        f"Students: {summary['student_count']}  "
        f"No CAD: {summary['no_cad_count']}  "
        f"Warnings: {summary['extraction_warnings']}"
    )
    print(f"Manifest: {summary['manifest_audit']}")
    return 0


def _cmd_build(args, cfg: Config) -> int:
    _apply_override(cfg, "cad_root", args.cad_root)
    _apply_override(cfg, "export_dir", args.export_dir)
    _apply_override(cfg, "batch_dir", args.batch_dir)
    _apply_override(cfg, "batch_size", args.batch_size)
    _apply_override(cfg, "min_good_bytes", args.min_good_bytes)
    if not cfg.cad_root or not cfg.export_dir or not cfg.batch_dir:
        raise ValueError(
            "Set --cad-root, --export-dir and --batch-dir (or config.json)."
        )
    summary = build_batches(
        cfg.cad_path,
        cfg.export_path,
        cfg.batch_path,
        batch_size=cfg.batch_size,
        min_good_bytes=cfg.min_good_bytes,
    )
    for line in summary["log"]:
        print(line)
    print()
    print(
        f"Batches: {summary['batch_count']}  "
        f"Students: {summary['student_count']}  "
        f"Pages: {summary['total_pages']}"
    )
    print(f"Grading sheet: {summary['grading_sheet']}")
    return 0


def _cmd_export(args, cfg: Config) -> int:
    _apply_override(cfg, "batch_dir", args.batch_dir)
    _apply_override(cfg, "assignment_name", args.assignment_name)
    _apply_override(cfg, "points_possible", args.points_possible)
    if not cfg.batch_dir:
        raise ValueError("Set --batch-dir (or the field in config.json).")
    result = export_csvs(
        cfg.batch_path,
        assignment_name=cfg.assignment_name,
        points_possible=cfg.points_possible,
    )
    print(f"Grading sheet: {result['grading_sheet']}")
    print(f"Canvas CSV:    {result['canvas_grades']}")
    print(f"Comments CSV:  {result['feedback']}")
    print(f"Batch slices:  {len(result['batch_slices'])} files")
    for warning in result.get("warnings", []):
        print(f"Warning: {warning}", file=sys.stderr)
    return 0


def _cmd_merge(args, cfg: Config) -> int:
    _apply_override(cfg, "batch_dir", args.batch_dir)
    _apply_override(cfg, "points_possible", args.points_possible)
    if not cfg.batch_dir:
        raise ValueError("Set --batch-dir (or the field in config.json).")
    result = merge_grade_slices(
        cfg.batch_path,
        args.slices,
        points_possible=cfg.points_possible,
    )
    print(f"Merged rows: {result['merged_rows']}")
    for slice_path in result["slices"]:
        print(f"  from {slice_path}")
    for warning in result["warnings"]:
        print(f"Warning: {warning}", file=sys.stderr)
    return 0


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument(
        "--config",
        default=argparse.SUPPRESS,
        help="Path to config.json (default: ./config.json)",
    )

    parser = argparse.ArgumentParser(
        prog="me130-grading",
        description="ME-130 Canvas/SOLIDWORKS grading workflow.",
    )
    parser.add_argument("--config", default="config.json", help="Path to config.json")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("--port", type=int, default=None, help="Local web port")
    parser.add_argument(
        "--no-browser",
        action="store_true",
        help="Do not automatically open the browser",
    )
    sub = parser.add_subparsers(dest="command")

    web = sub.add_parser(
        "web",
        parents=[common],
        help="Launch the local browser app (default when no command is given).",
    )
    web.add_argument("--port", type=int, default=argparse.SUPPRESS)
    web.add_argument("--no-browser", action="store_true", default=argparse.SUPPRESS)

    unpack = sub.add_parser(
        "unpack",
        parents=[common],
        help="Unpack a Canvas submissions zip into per-student folders.",
    )
    unpack.add_argument("--zip", dest="zip", default=None, help="Canvas submissions zip")
    unpack.add_argument("--cad-root", default=None, help="Destination CAD folder root")
    unpack.add_argument("--overwrite", action="store_true", help="Replace an existing CAD root")

    build = sub.add_parser(
        "build",
        parents=[common],
        help="Match Task Scheduler exports and build batch PDFs + grading sheet.",
    )
    build.add_argument("--cad-root", default=None)
    build.add_argument("--export-dir", default=None)
    build.add_argument("--batch-dir", default=None)
    build.add_argument("--batch-size", type=int, default=None)
    build.add_argument("--min-good-bytes", type=int, default=None)

    export = sub.add_parser(
        "export",
        parents=[common],
        help="Write grading_sheet.csv, canvas_grades.csv and feedback.csv.",
    )
    export.add_argument("--batch-dir", default=None)
    export.add_argument("--assignment-name", default=None)
    export.add_argument("--points-possible", type=float, default=None)

    merge = sub.add_parser(
        "merge",
        parents=[common],
        help="Merge grader-returned batch slice CSVs into the master sheet.",
    )
    merge.add_argument("--batch-dir", default=None)
    merge.add_argument("--points-possible", type=float, default=None)
    merge.add_argument(
        "slices",
        nargs="+",
        help="Returned slice CSV files (matching on student_folder)",
    )

    return parser


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)

    # Internal picker mode.  The local server launches this child process; it
    # is not part of the user-facing CLI.
    if "--dialog" in argv:
        index = argv.index("--dialog")
        payload = argv[index + 1] if index + 1 < len(argv) else "{}"
        return dialog_main(payload)

    parser = build_parser()
    args = parser.parse_args(argv)
    command = args.command or "web"
    try:
        cfg = _load_config(args.config)
        if command == "web":
            run_web(
                args.config,
                port=args.port if args.port is not None else DEFAULT_PORT,
                open_browser=not getattr(args, "no_browser", False),
            )
            return 0
        if command == "unpack":
            return _cmd_unpack(args, cfg)
        if command == "build":
            return _cmd_build(args, cfg)
        if command == "export":
            return _cmd_export(args, cfg)
        if command == "merge":
            return _cmd_merge(args, cfg)
        parser.error(f"Unknown command: {command}")
        return 2
    except (FileNotFoundError, FileExistsError, ValueError, PermissionError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
