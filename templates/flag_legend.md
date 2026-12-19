# Grading flags and shorthand

These flags are workflow markers. They are kept in `grading_sheet.csv` and
`grades.json`, but Canvas's native gradebook import does not import them.

| Flag | Meaning |
|---|---|
| `Missing` | The student has no drawing/assembly for the item being graded. |
| `Blank` | The PDF looks blank or stub-like, or `pypdf` could not read it. Open the CAD to verify. |
| `Ref` | Reference-only / the file does not correspond to the submitted CAD, or needs instructor review. |

## Submission status values in the batch header

| Status | Meaning |
|---|---|
| `OK` | Matched drawings exist and no collision/blank/read issue was flagged. |
| `NO_CAD` | No CAD found in the student folder. |
| `NO_SW_CAD` | Neutral CAD (for example STEP) exists, but no SOLIDWORKS-native CAD. |
| `NO_MATCH` | SOLIDWORKS CAD exists, but no Task Scheduler PDF matched a drawing. |
| `COLLISION(n)` | PDF name matches drawings in multiple student folders. |
| `ED_COLLISION(n)` | eDrawing name matches assemblies in multiple student folders. |
| `BLANK(n)` | PDF is below the byte threshold (default 4,096 bytes). |
| `READ_ERROR(n)` | The matched PDF could not be read by `pypdf`. |
| `UNSORTED_LOOSE_FILES` | Unparseable loose Canvas files landed in `_Unsorted_Uploads`. |

The **score** column should remain a number or blank. Put explanations in
**comments**.
