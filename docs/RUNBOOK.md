# ME-130 Final Project Grading Runbook

This is the handoff SOP for Dr. King, a co-grader, or a future TA. It assumes
the tool and the Fall 2026 export workflow.

## Golden rules

1. **Never flatten student CAD.** Keep each student isolated under the CAD
   root. The flat export folder contains only Task Scheduler outputs.
2. **Stage on a local SSD.** Avoid running Task Scheduler or the unzip step
   directly inside OneDrive/Google Drive sync folders.
3. **Do not commit student data.** Student CAD, PDFs, gradebooks, and names
   must stay out of GitHub. `.gitignore` covers common patterns, but verify.
4. **Keep the original `submissions.zip`.** The tool can always reconstruct
   the CAD folders, and a failed inner zip is kept for recovery.
5. **Run the five-student smoke test** before distributing a full batch.

## Prerequisites

- Windows machine with Python 3.10+ (tested on Python 3.14).
- `pypdf` and `fpdf2` (the launcher installs them automatically if needed).
- SOLIDWORKS with Task Scheduler for the export step. The Fall 2026 run used
  SOLIDWORKS 2026 SP5.4 per the handoff notes; record the current service pack
  here when it changes:
  `____________________________________`.
- The course's Canvas export of final-project submissions.

## 1. Start the tool

Double-click `run_grading_tool.bat`, or from a terminal:

```powershell
cd C:\path\to\me130-grading-toolkit
python -m me130_grading
```

The browser opens `http://127.0.0.1:8765/`. Closing the console window stops
the local server.

## 2. Set up the run

In **Setup**, choose:

| Field | Meaning |
|---|---|
| Canvas submissions zip | The archive downloaded from Canvas |
| Student CAD folders | A new/empty folder for per-student CAD |
| SOLIDWORKS export folder | Flat folder where Task Scheduler will put PDFs + EASMs |
| Batch output folder | Folder for `Batch_XX_*.pdf`, grading sheets, audits |

Click **Save settings**, then **Unpack submissions**.

### After unpacking, verify

Open `manifest_audit.csv` in the CAD root and check:

- `student_folder`: one folder per student; no giant `_Unsorted_Uploads` row
  unless there are truly unparseable loose files.
- `source_type`: `zip`, `loose`, `mixed`, or `unmatched`.
- `no_cad` / `no_sw_cad`: students with no CAD should be visible, not hidden
  inside an unsorted bucket.
- `duplicate_filenames`: repeated CAD names within one student folder.
- `expected_ok`: a completeness hint using the configured minimums, not a grade.
- `extraction_log.csv`: inner-zip warnings. A failed inner zip is kept.

The old script's shorthand:

- `NO_CAD`: no CAD at all.
- `NO_SW_CAD`: neutral CAD (for example STEP) but nothing SOLIDWORKS-native.
- `NO_MATCH`: has SOLIDWORKS CAD, but no Task Scheduler PDF matched it.
- `COLLISION(n)`: PDF name matches drawings in multiple student folders.
- `ED_COLLISION(n)`: eDrawing matches assemblies in multiple student folders.
- `BLANK(n)`: PDF is below the byte threshold (default 4,096 bytes).
- `READ_ERROR(n)`: `pypdf` could not open the matched PDF.

## 3. Export with SOLIDWORKS Task Scheduler

See [SOLIDWORKS_TASK_SCHEDULER.md](SOLIDWORKS_TASK_SCHEDULER.md).

Short version:

1. **Export Files** → format **PDF** → file type `.slddrw` → output folder =
   the export folder.
2. **Create eDrawings** → file type `.sldasm` → same output folder.
3. Return to the app, click **Refresh counts**, and confirm the PDF/eDrawing
   counts look plausible.

## 4. Build batches

Click **Build grading batches**. Expected outputs in the batch folder:

- `Batch_01_*.pdf` etc.
- `grading_sheet.csv`
- `reassoc_audit.csv`
- `edrawings_audit.csv`
- `batch_manifest.json`

### Smoke test before distribution

Pick five students who span the batch list and check:

1. Header page shows the right student and CAD path.
2. Matched PDFs on the header match the files in `reassoc_audit.csv`.
3. Any `COLLISION` / `AMBIGUOUS_SHARED` row is resolved by a human.
4. Any `UNMATCHED` PDF is inspected; it may be a part export or a misnamed
   file.
5. Open the CAD folder and one eDrawing from the grading UI.

## 5. Grade

### Option A: browser app (recommended)

- Use the sidebar search and filters (ungraded, flagged, issues, no CAD,
  batch).
- View the student PDF, enter score/comments, check flags if needed.
- **Save** (or `Ctrl+S`) saves to `grades.json` and refreshes the CSV.
- **Save & Next** saves before moving.
- **Open CAD folder** / **Open eDrawing** launch the local files.
- **Export** writes `grading_sheet.csv`, `canvas_grades.csv`, `feedback.csv`,
  and `batch_slices/`.

### Option B: Excel or multiple graders

The batch PDFs and `batch_slices/<Batch>.csv` can be distributed separately.

- A grader opens their batch PDF and matching CSV slice.
- Do not run the browser app against the same batch folder on two machines at
  once; `grades.json` is a single local store.
- When slices come back, merge them with the CLI:

  ```powershell
  python -m me130_grading merge --batch-dir C:\Grading\Batches `
      C:\Grading\returned\Batch_01.csv C:\Grading\returned\Batch_02.csv
  ```

  Rows are joined on `student_folder`. Only rows with a non-empty score,
  comment, or flag are merged, so a grader's blank rows cannot wipe another
  grader's work. Then open the app and use **Export**.
- Alternatively, keep all grading in the app and distribute only the batch
  PDFs + one shared `grading_sheet.csv`; export per-batch slices from the app
  afterward.

## 6. Upload to Canvas

1. Open `canvas_grades.csv`; it has the columns Canvas expects:
   `Student, ID, SIS User ID, SIS Login ID, Section, <assignment>` and a
   `Points Possible` row.
2. In Canvas, use Gradebook → **Import** and select the CSV. Map by **ID**
   (Canvas user id), which is parsed from the student folder name.
3. Remember:
   - Only scored rows are in `canvas_grades.csv`; ungraded students are left
     unchanged.
   - Canvas's native gradebook import does **not** accept comments/flags.
   - `feedback.csv` (`ID, Comments`) is separate for a bulk-comment workflow.
4. Keep `grading_sheet.csv` as the instructor's master record.

## 7. End-of-term handoff checklist

- [ ] Original `submissions.zip` saved on the course drive.
- [ ] CAD root + `manifest_audit.csv` saved.
- [ ] Task Scheduler export folder saved.
- [ ] Batch output folder + audits + `grading_sheet.csv` saved.
- [ ] Canvas grades uploaded and spot-checked in the Gradebook.
- [ ] Any new SOLIDWORKS/Canvas quirk appended to the log below.
- [ ] No student data committed to GitHub.

## Gotchas log (append after finals while it is fresh)

- Fall 2026: eDrawings are generated for `.sldasm` files and cannot be
  embedded in the PDF batch; the header lists them and the grading UI opens
  them.
- Fall 2026: `student_LATE_...` and other `_LATE_` usernames require
  underscore-aware identity parsing; the old regex broke on these.
- Fall 2026: loose certificates/proposals/STEP files belong to individual
  students; grouping them into one bucket created a fake grading row.
- Fall 2026: Excel's plain "CSV (Comma delimited)" save can write Windows-1252
  (for example a `0xA0` non-breaking space) instead of UTF-8. The app reads both
  encodings; prefer "CSV UTF-8 (Comma delimited)" when Excel offers it.
- Add the next term's quirks here.
