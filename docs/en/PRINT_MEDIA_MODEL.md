# Print media and scale model

Version 0.7.38 uses one model for preview, PDF, paged file export, and the physical printer.

## Media

- A0, A1, A2, A3, A4, Letter and Legal;
- custom sheets from 25 to 5000 mm;
- roll media with a user-defined width and content-derived segment length capped at 5000 mm.

## Fit and 100%

**Fit** places the form on one horizontal page. **100%** preserves source column widths at
96 logical pixels per inch and creates continuation pages when the form is wider than the
printable medium. Continuation overlap is configured in millimetres.

The vertical interval is selected independently as current, full, custom, or selection. One
vertical interval may therefore contain several horizontal continuations.
The 100% mode does not guarantee a physical 1:N depth scale. Verification requires
vertical graph coordinates in millimetres and separate physical printer acceptance.

The internal diagnostic mechanism can measure the submitted vertical coordinates of graph
columns during rendering. It excludes separate legend sheets and does not certify the
physical scale; a user-selectable 1:N mode is not yet enabled.
Measurements retain the original document numbers and intervals of selected graph pages;
passport sheets and text appendices are also excluded. Time axes are not measured.
Diagnostic verification of one sheet compares measured columns with an independent 1:N plan,
including axis type, units, boundaries and alignment. It does not certify the entire document.
Full-document diagnostic verification requires evidence for every graph sheet, including horizontal
continuations. Missing, duplicate or misaligned measurements fail verification. It does not change
layout or replace output finalization and physical device calibration.

The optional `export_document_pdf(..., physical_plan=..., tolerance_mm=...)` uses the PDF
writer's actual DPI. It returns `verified_depth` only after complete graph verification, writer
finalization, reopening the PDF and checking its sheet count. Failure preserves the previous PDF.
The file-structure check is not a second measurement of the saved raster or printer calibration.
Ordinary export and layout are unchanged.

Before rendering, the independent plan is reconstructed from its axis, units, denominator,
depth interval and graph capacities. Inconsistent page numbering, gaps, overlaps or derived
heights are rejected. All graph sheets, DPI, axis and tolerances (including the short final
interval) are checked before painting the first sheet. Actual measurements still run during
rendering; ordinary printing and layout are unchanged.

## Physical printer

After the native system dialog, the application validates media support, custom/roll bounds,
minimum margins, printable area, DPI, and the selected page range. Errors block output; nearest-DPI
and multi-page feed warnings are logged.

Use `tools/physical_print_gate.py` to inspect a device. A real test job is sent only with the
explicit `--print-test` flag.

Full engineering contract: [Unified print model](../PRINT_MEDIA_MODEL.md).
