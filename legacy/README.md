# Legacy scripts

The Fall 2026 scripts live in the parent workspace (not inside this repository)
as `Submission_unzip.py` and `HeadersPDFafterMatch2.py`.

They are intentionally not copied into the repository because they contain:

- a `google.colab` import,
- hardcoded personal paths,
- the old loose-file bucket behavior.

The new code in `me130_grading/` replaces them. See
`docs/CHANGES_FROM_ORIGINAL.md` for a line-by-line summary of the behavioral
changes.
