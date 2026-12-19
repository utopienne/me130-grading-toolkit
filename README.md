# ME-130 Grading Toolkit

A self-contained replacement for the Fall 2026 Colab unzip script and the
header/batch PDF script. It turns a Canvas submissions archive plus a flat
SOLIDWORKS Task Scheduler export folder into:

- per-student CAD folders (never flattened),
- alphabetized batch PDFs with a student/CAD-path header page,
- a grading sheet that survives rebuilds,
- a local browser grading UI (optional but recommended),
- `grading_sheet.csv`, `canvas_grades.csv`, and `feedback.csv`.

```text
Canvas submissions.zip
        │  Unpack
        ▼
per-student CAD folders ──► SOLIDWORKS Task Scheduler ──► flat PDFs + EASMs
        │                                                       │
        └──────────────────── Build batches ◄──────────────────┘
                                  │
                                  ▼
                Batch_XX_*.pdf + grading_sheet.csv
                                  │
                                  ▼
                    Browser grading UI / Excel
                                  │
                                  ▼
             Canvas gradebook CSV + comments CSV
```

## Quick start (Windows)

1. Clone or download this folder.
2. Double-click **`run_grading_tool.bat`**.
   - It uses your existing Python if it already has `pypdf` and `fpdf2`.
   - Otherwise it creates a local `.venv` and installs `requirements.txt`.
3. In the **Setup** tab, choose:
   - the Canvas `submissions.zip`,
   - a destination CAD folder,
   - the SOLIDWORKS Task Scheduler export folder,
   - a batch output folder.
4. Click **Unpack submissions**.
5. Run SOLIDWORKS Task Scheduler to export `.slddrw` files to PDF and
   `.sldasm` files to eDrawings into the export folder. The **Open Task
   Scheduler** button launches the installed SOLIDWORKS tool; see
   [docs/SOLIDWORKS_TASK_SCHEDULER.md](docs/SOLIDWORKS_TASK_SCHEDULER.md).
6. Click **Build grading batches**.
7. Grade in the **Grade** tab, then click **Export**.

The browser window is a UI for a local Python process only. It listens on
`127.0.0.1`; student files never leave the machine.

## What changed from the two original scripts

| Old behavior | New behavior |
|---|---|
| Colab-only `google.colab` import and hardcoded `/content/drive/...` paths | Runs locally; paths come from the Setup screen, CLI arguments, or `config.json` |
| All loose Canvas files became one `_Unsorted_Uploads` pseudo-student | Loose files are grouped by Canvas username/user-id and attached to that student (or kept in `_Unsorted_Uploads` only if unparseable) |
| Usernames like `..._LATE_...` broke identity parsing | Underscores in usernames are supported (`student_LATE_123456_...`) |
| Only drawing PDFs were matched | Drawing PDFs and assembly eDrawings are both matched and audited |
| `grading_sheet.csv` was overwritten on rebuild | Scores/comments/flags are preserved in `grades.json` and carried into the rebuilt sheet |
| Expected counts were hardcoded as 6 parts / 6 drawings / 1 assembly | Expected minimums are configurable (defaults: 6 parts / 7 drawings / 1 assembly) |
| No browser grading interface | Local browser app with PDF viewer, score/comment/flags, CAD/eDrawing open buttons, filters, autosave on navigation |
| Canvas CSV not generated | `canvas_grades.csv` is generated in Canvas's importable gradebook format, plus `feedback.csv` for comments |
| No multi-grader merge helper | `batch_slices/*.csv` are generated; `merge` CLI joins returned slices on `student_folder` without blank rows wiping grades |
| `reportlab` fallback dependency | `fpdf2` is required; `pypdf` reads/assembles PDFs |

Full details: [docs/CHANGES_FROM_ORIGINAL.md](docs/CHANGES_FROM_ORIGINAL.md).

## Requirements

- Python 3.10+ (tested with Python 3.14).
- `pypdf` and `fpdf2` (installed automatically by the launcher or with
  `pip install -r requirements.txt`).
- SOLIDWORKS with Task Scheduler for the export step. The grading UI and CSV
  exports work without SOLIDWORKS.
- Windows for the SOLIDWORKS step; the Python app also runs on macOS/Linux
  for grading already-exported files.

## Outputs

In the batch output folder:

| File | Purpose |
|---|---|
| `Batch_01_*.pdf` … | Alphabetical grading packets; each student starts with a header page containing the CAD path, matched files, and flags |
| `grading_sheet.csv` | Master sheet: one row per student; the first nine columns match the original sheet |
| `grades.json` | App's durable grade store; survives batch rebuilds |
| `reassoc_audit.csv` | PDF → drawing matching audit (EXACT_OK, FUZZY_OK, AMBIGUOUS_SHARED, UNMATCHED) |
| `edrawings_audit.csv` | EASM → assembly matching audit |
| `canvas_grades.csv` | Canvas gradebook-import CSV; only scored rows are included so blanks do not clear ungraded grades |
| `feedback.csv` | `ID, Comments` for a Canvas/bulk-comment workflow |
| `batch_slices/*.csv` | One sheet slice per batch, for distributing to multiple graders |
| `batch_manifest.json` | Machine-readable record of the run |

In the CAD root:

- `manifest_audit.csv`: per-student CAD counts, duplicates, source type,
  no-CAD flags, and expected-completeness hint.
- `extraction_log.csv`: nested-zip extraction results and warnings.

## Grading and Canvas

- **Scores:** `canvas_grades.csv` uses Canvas's required columns
  (`Student`, `ID`, `SIS User ID`, `SIS Login ID`, `Section`, assignment) and
  a `Points Possible` row. It matches students by the Canvas user id parsed
  from the folder name. Import it through Canvas's Gradebook import.
- **Comments/flags:** Canvas's built-in gradebook CSV import does not update
  comments. Use `feedback.csv` with a bulk-comment tool, or paste comments
  from `grading_sheet.csv`. The app's flags (`Missing`, `Blank`, `Ref`) stay in
  the sheet and are listed in the export dialog.
- **Excel:** `grading_sheet.csv` opens in Excel. If you edit it there, use
  **Export → Reload grades from grading_sheet.csv** in the app to bring those
  edits back into `grades.json`. The app's Save button also updates the CSV;
  close Excel before saving if you want the CSV refreshed immediately.
  Excel's plain **CSV (Comma delimited)** format writes Windows-1252 rather
  than UTF-8; the app accepts both, but **CSV UTF-8 (Comma delimited)** is the
  cleaner choice when Excel offers it.

## CLI

The same pipeline works without the browser:

```powershell
python -m me130_grading unpack --zip C:\Grading\submissions.zip --cad-root C:\Grading\CAD
python -m me130_grading build --cad-root C:\Grading\CAD --export-dir C:\Grading\TaskScheduler_Exports --batch-dir C:\Grading\Batches
python -m me130_grading export --batch-dir C:\Grading\Batches --assignment-name "Final Project" --points-possible 100
python -m me130_grading merge --batch-dir C:\Grading\Batches C:\Grading\returned\Batch_01.csv C:\Grading\returned\Batch_02.csv
python -m me130_grading web
```

`merge` combines grader-returned `batch_slices/*.csv` files into the master
`grading_sheet.csv`/`grades.json` by `student_folder`; blank rows in a returned
slice do not erase existing grades.

With no subcommand, `python -m me130_grading` launches the browser app. Paths
can be stored in `config.json` (copy `config.example.json`).

## Safety and privacy

- The tool never flattens student CAD. Batch PDFs are flattened exports by
  design; the original CAD folders remain isolated under the CAD root.
- Use a local SSD staging folder, not a synced OneDrive/Google Drive folder,
  especially while SOLIDWORKS or Task Scheduler is touching the files.
- **Do not commit student submissions, CAD files, or grading data to GitHub.**
  `.gitignore` excludes the common patterns, but verify before publishing.
- Existing CAD root contents are replaced only after explicit confirmation
  (`--overwrite` in the CLI).
- The Canvas zip is parsed defensively: path traversal and macOS metadata are
  skipped, failed inner zips are kept for recovery, and `~$` SOLIDWORKS lock
  files are ignored in counts.

## Repository layout

```text
me130_grading/          Python package
  config.py             config.json handling
  identity.py           Canvas name/id parsing
  unpack.py             Canvas zip extraction + grouping + manifest
  matching.py           PDF/EASM matching
  batches.py            header pages + batch PDFs + grading sheet
  grades.py             grades.json store
  export.py             CSV/Canvas exports
  roster.py             student/page-range view for the UI
  server.py             local HTTP server
  web/                  HTML/CSS/JS UI
tests/                  unittest suite
docs/                   runbook, SOLIDWORKS export guide, change notes
templates/              blank sheet and flag legend
scripts/launch.ps1      Windows bootstrap launcher
run_grading_tool.bat    double-click launcher
legacy/                 provenance note for the original scripts
```

## Development

```powershell
python -m pip install -r requirements.txt
python -m unittest discover -s tests -t . -v
```

See [docs/RUNBOOK.md](docs/RUNBOOK.md) for the semester handoff SOP and
[docs/SOLIDWORKS_TASK_SCHEDULER.md](docs/SOLIDWORKS_TASK_SCHEDULER.md) for
the exact export step.
