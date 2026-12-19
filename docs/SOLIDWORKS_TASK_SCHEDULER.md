# SOLIDWORKS Task Scheduler export step

This is the one step the Python app does not automate. SOLIDWORKS Task
Scheduler is a SOLIDWORKS desktop/COM workflow, and driving its GUI from a
script is brittle across service packs and license levels. The app instead
opens the installed scheduler and checks the export folder it produces.

The Fall 2026 run used the installed `swScheduler.exe` under:

```text
C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS\swScheduler\swScheduler.exe
```

The handoff notes list the SOLIDWORKS version as **2026 SP5.4**; the installed
scheduler reports file version **33.5.0.0053**.

## What the app needs

The export folder must contain:

- one **PDF** for each `.slddrw` drawing,
- one **EASM** for each `.sldasm` assembly (optional but recommended).

The app matches by file stem, so do not rename student files. The export
folder can be flat (the Fall 2026 layout) or have subfolders; the app scans
recursively. The Task Scheduler output should be the *only* thing in that
folder.

## Task 1: drawings → PDF

1. Open **SOLIDWORKS Task Scheduler**:
   - from SOLIDWORKS: **Tools → SOLIDWORKS Task Scheduler**, or
   - from the app's Setup screen: **Open Task Scheduler**.
2. Choose **Export Files** (some versions label the task “Convert Files”).
3. Add the CAD root (or the individual student folders). Include subfolders
   so every student's `.slddrw` is found.
4. File type: **SLDDRW**.
5. Output format: **PDF**.
6. Output folder: the same folder you put in the app's
   **SOLIDWORKS export folder** field.
7. Save the task so it can be reused next term, then run it.
8. Wait for the report to finish. Verify the count of new PDFs looks like the
   number of drawings in the CAD root.

Do not flatten the CAD root in this step. Task Scheduler writes PDFs to the
export folder; the source `.slddrw` files stay where they are.

## Task 2: assemblies → eDrawings

1. In Task Scheduler, choose **Create eDrawings**.
2. Add the same CAD root / student folders, including subfolders.
3. File type: **SLDASM**.
4. Output folder: the same export folder as the PDF task.
5. Use the default eDrawing options unless the course asks for a specific view
   or measurement setting.
6. Save and run the task.

The resulting `.EASM` files are listed on each student's batch header and are
opened by the grading UI's **Open eDrawing** button. They cannot be embedded
into the batch PDF; they are separate files.

## Check counts in the app

Back in Setup, click **Refresh counts**. The export card should show the
number of PDFs and eDrawings. Then click **Build grading batches**.

The app writes:

- `reassoc_audit.csv` — which PDF matched which student drawing,
- `edrawings_audit.csv` — which EASM matched which assembly.

Look for:

- `UNMATCHED`: a PDF/EASM that no student drawing/assembly matched.
- `AMBIGUOUS_SHARED`: the same name exists in multiple student folders.
- `FUZZY_OK`: matched after stripping a suffix such as `_drawing`, `_sheet`,
  or `Rev2`. Spot-check these if the name looks unrelated.

## Why not automate it?

A Task Scheduler task can be saved and reused, but its file format and the
available task types are SOLIDWORKS-version dependent. The instructor already
has a working task from Fall 2026. Keeping the step human-triggered preserves
the ability to inspect a failed export and avoids silently running a
multi-hour batch conversion against the wrong folder.

## Reference

- SOLIDWORKS Task Scheduler — Create eDrawings:
  <https://help.solidworks.com/2026/english/SolidWorks/sldworks/HIDD_TASK_EDRW.htm>
- SOLIDWORKS Task Scheduler tasks overview:
  <https://help.solidworks.com/2026/english/SolidWorks/sldworks/c_task_scheduler_tasks_top.htm>
