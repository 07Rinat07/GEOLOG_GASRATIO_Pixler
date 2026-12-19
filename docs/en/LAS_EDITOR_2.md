# LAS Editor 2 — safe merging, external LAS insertion, and batch editing

Updated: 6 November 2026

## Purpose

LAS Editor 2 combines depth normalization, progressive LAS merging, insertion of
external curves, mouse-based curve editing, spreadsheet operations, and exports.

Source LAS files on disk are never overwritten automatically. Transformations create a new
project copy or modify only the current working dataset. Disk output is explicit through LAS
export, project save, or choosing an output LAS in the external insertion command.

## Ascending-depth copy

**Create ascending-depth copy** handles LAS files whose depth runs from high to low. The new
copy reverses the active depth index, every curve, additional indexes, and STRT/STOP/STEP
consistently. The original dataset and source file remain unchanged.

## Progressive depth merge

**Merge datasets by depth…** creates a new derived copy from two previously imported LAS
files. Overlap policies are:

1. Preserve the old LAS and fill missing values from the new LAS.
2. Prefer the new LAS on overlap.
3. Keep both curve versions separately.

Curves, additional indexes, headers, and parameters are retained. Incompatible duplicate
mnemonics are preserved under a unique name. `MERGE_MANIFEST` records parents, policy, header
conflicts, and overlap differences. Missing samples are not interpolated.

## Portable geology in LAS

On normal LAS open, the application materializes geology only from explicit portable channels.
The compatible baseline contract is:

- `КОД_ПОРОДЫ` plus `ПОРОДА1..5_КОД / ПОРОДА1..5_КОЛИЧ` for lithology and cuttings composition;
- `CACO3` and `CAMG_CO3_2` for measured calcite and dolomite percentages;
- `LBA_GROUP`, `INTENSITY_LBA`, `LBA_TYPE`, and `ZVET_LBA` for LBA;
- `STRAT_CODE` for a numeric stratigraphic interval code;
- `GEO_DESC_ID` for a portable description reference.

Earlier DIGITAL GEOLOG field LAS files are also accepted through Cyrillic aliases
`ЛБА_ГРУППА`, `СТРАТ_КОД`, `ОПИСАНИЕ_ID`, and `КАРБОНАТНОСТЬ`, plus bounded
`# STRAT` / `# DESC` records in `~Other`. `КАРБОНАТНОСТЬ` is preserved as **total
carbonate** and is never silently relabelled as `CACO3`; when only the aggregate exists,
separate calcite and dolomite remain unknown.

Localized descriptions, LBA code dictionaries, and stratigraphic labels may be carried in the
optional bounded `GEOWORKBENCH_GEOLOGY_METADATA` block inside `~Other`. It is stored as
validated zlib+base64 JSON with hard size limits. A malformed or unknown metadata payload
**must never block the LAS itself from opening**; it is ignored and ordinary curves remain
available. The source LAS stays immutable.

A single conservative geology-channel resolver is also used. It recognizes canonical,
localized and common vendor aliases for lithology/cuttings, calcimetry, LBA, stratigraphy and
description IDs. A description+UOM fallback is accepted only when the evidence is specific;
ambiguous unknown curves remain ordinary LAS curves rather than being guessed.

Legacy DIGITAL GEOLOG compatibility includes `КАРБОНАТНОСТЬ`, `ЛБА_ГРУППА`,
`ЛБА_ИНТЕНСИВНОСТЬ`, `ЛБА_ТИП`, `ЛБА_ЦВЕТ`, `СТРАТ_КОД`, `ОПИСАНИЕ_ID`
and bounded plain `# GEOLOGY_SOURCE` / `# STRAT` / `# DESC` records in `~Other`.
This is a reusable dialect boundary, not a well-specific special case.

Large vendor/custom header sections do not participate unboundedly in encoding detection: the
encoding sample is capped at the first 128 KiB of header content before `~ASCII`.

## Insert data from an external LAS

**Insert data from external LAS…** reads a disk file, creates a copy of the current dataset
with the selected external curves, and saves it to an explicitly chosen output LAS.
The original dataset remains unchanged. Choose a new output file distinct from both source
LAS files; overwriting an existing output requires explicit confirmation. This is intended for wireline
data, directional surveys, well trajectory channels, laboratory measurements, and third-party
engineering curves.

Check the copy's output LAS before confirming insertion. Separate indicators show file reading and
analysis, copy preparation including dependent-curve recalculation, and saving. They identify
the current stage without a completion percentage or a cancel button. After saving and view
updates succeed, a message shows the output LAS path and the number of added curves. Reading,
preparation, or saving errors are shown separately and do not produce a success message.

Reading, preparation with recalculation, and writing run in the background. The final tablet
update can still delay the interface; acceptance with real large LAS files on Windows remains
open.

- identical depth grids are copied without interpolation;
- partial overlap is interpolated only inside the common interval;
- `NULL/NaN` samples and large gaps are never bridged;
- values outside the overlap remain missing;
- depth units `m`, `ft`, `cm`, and `mm` are converted to the current LAS depth unit;
- a descending external source is reversed only in a temporary in-memory copy;
- the external file is not modified when the output LAS is saved to a separate path.

The created copy contains an `EXTERNAL_LAS_IMPORT_*` manifest with source SHA-256, path,
encoding, depth mapping details, and inserted curves. Creating a copy with this command is
not an Undo/Redo operation. Use `Ctrl+S` to retain the copy as part of the project.

The physical source unit is preserved. Display names and display units for forms/PDF are
edited at track-binding level; changing a caption does not convert numeric values.

## Pencil editing

Open one source curve, enable **Pencil** or press `E`, hold the left mouse button, and draw the
replacement segment. Samples are snapped to the depth index and committed as one Undo/Redo
command. Existing dependent Gas Ratio outputs, `TG_CALC`, Pixler profiles, and recorded custom
formulas are recalculated synchronously. Calculated curves remain read-only.

## Excel-like LAS table

The table supports rectangular and sparse selection, `Ctrl+C`, `Ctrl+V` from Excel, one-value
fill over multiple selected cells, blank cells as `NaN`, `Delete`, range operations, atomic
Undo/Redo, and synchronous dependent recalculation. Depth and calculated columns are read-only.

## Export

Selected cells or all parameters can be exported to Excel `.xlsx`, TSV `.txt`, or CSV `.csv`.
Exports include depth, selected curves, units, and values and do not modify the LAS source.

## Graphical curve editing with the pencil

1. Open a LAS dataset and press **Curve pencil** on the main toolbar or press `E`.
2. Select a source curve in the pencil toolbar. Calculated curves are protected.
3. If the form has no editable tracks, choose a LAS channel to open its single-curve graph.
4. Hold the left mouse button and draw the required curve shape. An orange preview line follows the pointer.
5. Releasing the button snaps the edit to real depth samples and records it as one Undo/Redo command.
6. Dependent calculated parameters are recalculated synchronously. Save the project with the diskette button or `Ctrl+S`; export an updated LAS separately when required.

A short stroke between adjacent samples snaps to the sample nearest its midpoint. Large gaps are excluded. If points remain pending on the tablet, choose Yes to apply them before saving or exporting. Use File to export LAS under a new name.

The pencil can also be started from the tablet: right-click a graphical track or a specific curve caption and choose **Edit curve with pencil…**.

## Excel export 0.7.4

The `Data` header shows a readable name, mnemonic and unit. The `Parameters` sheet records the full mapping, LAS description, confidence and match method. Unresolved fields are explicitly marked.

## Curve checks and Excel paste

Open **Curve and checks** in the table and select a channel. Up to 11 samples appear in row order with depth labels, keeping duplicate depths separate. Click the plot and choose **Edit value**. **Next issue** locates missing values, repeated depths, direction changes and unusually large steps. These are review hints. Calculated outputs are read-only.

Copy DEPT and channel headers such as C1 and ROP along with their rows in the dataset units. Use **Excel by depth** or Ctrl+V with headers. For TVD or TVDSS use the active index mnemonic. Blue shows original values and orange shows proposed values. Double-click red cells to correct them or exclude a row. Decimal commas and points are supported. Empty cells are skipped. Unknown or ambiguous depths block the edit. Up to 50,000 cells apply as one command without changing the grid. Positional Ctrl+V without headers treats blanks as NULL. Ctrl+S saves the project. Export a separate LAS copy.
