# Changes from the Fall 2026 scripts

This project replaces two scripts that were developed during the Fall 2026
ME-130 final-project grading run:

- `Submission_unzip.py` (Colab, hardcoded `/content/drive/...` paths)
- `HeadersPDFafterMatch2.py` (hardcoded `C:\Users\...` paths)

The old behavior is preserved where it matters (per-student isolation, header
pages with CAD paths, alphabetical batch PDFs, audit CSVs), but the runnable
pipeline is now a reusable Python package.

## Paths and portability

- No `google.colab` import. The archive can be anywhere on disk.
- Paths are input from:

  1. the Setup screen in the browser app,
  2. CLI arguments, or
  3. `config.json`.

- No source-file edits are needed between semesters.
- An outer Canvas zip is extracted to a normal staging folder next to the CAD
  root, then moved into place. Failed inner zips are kept so nothing is lost.

## Student isolation and loose files

The old unpack script put every top-level loose file into one
`_Unsorted_Uploads` pseudo-student. That made the grading sheet contain one
row for an entire bucket of unrelated students.

The new unpacker:

- parses `username_userid_submissionid_title` names,
- allows underscores in the username (`student_LATE_123456_...`),
- attaches loose files to the matching student's `_loose_uploads` folder,
- creates a `username_userid` folder for a student who submitted only loose
  files,
- keeps `_Unsorted_Uploads` only for names that cannot be parsed,
- records `source_type` (`zip`, `loose`, `mixed`, `unmatched`) and
  `no_cad` / `no_sw_cad` flags in `manifest_audit.csv`.

## Matching and audits

- Drawing PDFs are matched to `.slddrw` files exactly first, then by a
  normalized stem (strips trailing `drawing`, `sheet`, `dwg`, `pdf`, `revN`).
- eDrawings are matched to `.sldasm` files the same way.
- Ambiguous matches are attached to every candidate and flagged
  `AMBIGUOUS_SHARED`; the batch header and grading sheet show the collision.
- Unmatched files are recorded in `reassoc_audit.csv` /
  `edrawings_audit.csv`; they are not silently discarded.
- `~$*.SLDPRT` SOLIDWORKS lock files are ignored in counts and matching.

## Batch PDFs

- Header page includes: student folder, Canvas username/id, source type,
  batch/status, CAD path, export root, matched PDFs, matched eDrawings,
  and grading strip.
- eDrawings are listed in the header and exported in the grading sheet so the
  browser can open the matching `.EASM`; eDrawings cannot be embedded in a
  PDF batch.
- PDF bookmarks are added per student.
- Batch names use the same `Batch_NN_first-last.pdf` convention.
- Stale batch PDFs from an earlier run (according to `batch_manifest.json`)
  are removed when the batch count changes.

## Grading data

- `grades.json` is the app's durable store.
- Rebuilding batches preserves scores, comments, flags, and grader name.
- `grading_sheet.csv` keeps the first nine columns of the original sheet and
  adds page-range, eDrawing, Canvas-identity, source, status, flags, and
  grader columns.
- `canvas_grades.csv` uses Canvas's importable gradebook format. Only scored
  rows are exported, because a blank cell in a gradebook import can clear an
  existing grade.
- Canvas's native gradebook import does not update comments; `feedback.csv`
  is generated separately for bulk-comment workflows.
- `batch_slices/` contains one CSV slice per batch for distributing to
  multiple graders.
- `python -m me130_grading merge` joins returned slices on `student_folder`;
  only non-empty score/comment/flag rows are applied, so a grader's blank
  rows do not erase another grader's work.

## Expected-completeness hint

The old script hardcoded `6 parts, 6 drawings, 1 assembly`. The new defaults
are `6 parts, 7 drawings, 1 assembly` because the Fall 2026 submissions
typically contain six part drawings plus an assembly drawing. All three
minimums are configurable in the Setup screen; this value is an audit hint,
not a grade.

## SolidWorks Task Scheduler

The export step is intentionally still a human-triggered SOLIDWORKS step. The
app opens the installed `swScheduler.exe` and explains the two tasks
(Export Files → PDF for `.slddrw`; Create eDrawings → `.easm` for `.sldasm`),
but it does not automate the SOLIDWORKS GUI or the Task Scheduler task file.
That keeps the workflow reliable across SOLIDWORKS service packs and license
levels.

## Fall 2026 validation

Running the new unpacker on the same `submissions.zip` produced:

- 72 student rows: 59 zip students + 13 loose-only students
- 12 rows with no CAD (`NO_CAD`); 1 row with only neutral CAD (`NO_SW_CAD`)
- 7 zip students with extra loose files attached (`mixed`)
- 0 unparseable loose files (`_Unsorted_Uploads` empty)

Building batches against the existing flat Task Scheduler export produced:

- 12 batch PDFs, 492 pages
- 401 exact PDF matches, 8 ambiguous PDF matches, 1 unmatched PDF
- 56 exact eDrawing matches, 1 ambiguous eDrawing match

The old run had 60 rows because its `_Unsorted_Uploads` bucket represented
many different students. The increased row count is the intended fix, not a
new set of submissions.
