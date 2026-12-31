# User guide

STRATOVEY STUDIO is an editor for drilling, mud-logging, LAS, and GeoScape2/GS2 data.

The Files workspace handles images and logos with Qt and NumPy; TIFF uses tifffile and PyMuPDF. Pillow is no longer required. [Formats and operations](../FILE_WORKSPACE.md).

## Implemented features and planned stages

Reports already support author conclusions, summaries, remarks and text callouts/arrows.
Built-in catalog symbols can be inserted into the tablet and saved with the project.
Value flags are available on depth and time graphs; PDF proof supports gas channel
and MD selection. Direct clicks on PDF curves and XY/WITS extensions remain separate
stages. [Annotations and flags](ANNOTATIONS.md).
Universal formats and petrophysics will be implemented in stages; full LAS 3.x support
and DLIS/LIS79/SEG-Y binary previews are not yet claimed. `quick_pp` is an evaluation
candidate, not an installed dependency. See the [canonical project plan](../PROJECT_PLAN.md)
for status and acceptance criteria.

In gas/geology comparison, saved LBA, cuttings, calcimetry and stratigraphy field names follow the selected report language in HTML, PDF, Word, Excel and printing. Measured composition is labelled in percent; source values, IDs and user descriptions remain unchanged.

Comparison also includes separately recorded LBA cut speed/color, residue type/color, odour and stain. Empty fields are not measurements; changing these observations requires renewed approval for report output.

The coverage table lists MD intervals without observations for each geological data type. With no records, the entire gas interval is listed; full coverage is marked separately. A gap means no observation, not a negative assay result.

Auto tracks and geological legends include only samples with positive depth overlap with the selected range. Touching an edge does not create an empty track; Show retains the column with its no-data indication. Actual intervals crossing page boundaries remain visible.

A sample recorded only through additional LBA details (cut, residue, odour or stain) is retained in the graphical track. Missing type or intensity uses the existing neutral unknown symbol; empty text does not create an observation.

Saved MD samples are overlaid and compared with gas only on a verified metre MD axis. TVD/TVDSS, time, feet and unconfirmed corrected lag coordinates do not inherit that alignment automatically. A lag profile’s explicitly preserved source MD axis remains available; depths are not converted.

## Installation and startup

Python 3.11 or newer is required. Run every command from the project root.

### Windows 10/11 — PowerShell

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
python -m geoworkbench.app.main
```

### Linux

Confirm that `python3 --version` reports Python 3.11 or newer:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
python -m geoworkbench.app.main
```

### macOS

If Python 3.11+ is not installed yet, install it with `brew install python@3.11`, then run:

```bash
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
python -m geoworkbench.app.main
```

After installation, the `stratovey-studio` command is also available. The canonical tested startup command is `python -m geoworkbench.app.main`. The same command is
used by the README, regression tests, and the release gate. Run it from the activated virtual
environment. To run the application without development tools, replace `-e ".[dev]"` with
`-e .`. The primary release gate runs on Windows; on Linux and macOS, validate the GUI, printing,
and field connections on the target machine before operational use. See the
[root README](../../README.md) for optional dependencies and Qt troubleshooting.

The welcome window remains visible for at least **3 seconds** so the logo, drilling animation, and
loading status can be seen. If initialization takes longer, it closes after the application is ready.

## Language

Choose Русский, Қазақша, or English on first launch. You can later change the language from
“Language / Язык / Тіл”. The selected language is applied immediately to the entire open interface; no application restart is required.

## Saving the project and user changes

The primary portable working document is the `*.geologpkg` well project. It stores curves, the
tablet form, cuttings, LBA, calcimetry, descriptions, intervals, and symbols. Source LAS/GS2/DB
files remain immutable inputs, while LAS/PDF/CSV/Excel/DOCX/HTML export creates a separate output.
Legacy `*.geolog.json` remains readable and writable for compatibility.

The permanent lower panel shows **Source → Project file → Export**: the selected read-only input,
**Not saved** or the full active `.geologpkg` path, and a separate LAS copy.
Changes first exist in the current session. Press **Ctrl+S** or choose **File → Save** to write
manual edits to disk; individual objects do not need separate save buttons. Successful daily
growth saves `.geologpkg` automatically and creates a recovery copy of the previous revision.
Closing a dirty session offers to save the project, export a LAS copy, close without saving, or cancel. A
`*.geologpkg` is moved as
one file. If a `<project>.geolog.json.assets` directory is created beside a legacy JSON project,
move it together with the JSON file. See
[Well project workflow](PROJECT_WORKFLOW.md) for the first-day and daily process and
[Features and instructions](FEATURES.md) for the feature map.

## Import

Use “File → Import data...” (`Ctrl+I`) and select a LAS, CSV/TXT, Excel, GeoScape/Paradox DB, or GS2 file directly; the application detects its type from the extension. Regular LAS uses compatible mode, while strict and manual policies remain under “File → Advanced LAS import...”. Import Review shows the summary and channels immediately; index/NULL, manual mapping, technical columns, and the full warning list expand on demand. Paradox also has a dedicated command and `.db` drag-and-drop. The application validates the binary format, discovers same-name `.PX/.TV/.FAM` files, presents channels and depth/time candidates, and never applies an ambiguous index without confirmation. Source files are opened read-only. A dataset is committed to the project only after successful reading, policy evaluation, and any required user confirmation; cancelled or rejected files cannot create a partial well. For a direct Paradox or GS2 import, **Save LAS** opens the shared standard exporter only after successful Dataset registration; cancellation or failure exports nothing. See [PARADOX_IMPORT.md](PARADOX_IMPORT.md).

Legacy Delphi SKF forms can be imported from “Forms → Form Library → Import and export → Import SKF” or “Constructor → Tablet forms”. See [SKF_IMPORT.md](SKF_IMPORT.md).

To continue the same well on the following day, open the saved project first and then use
**File → Daily LAS growth…**. Ordinary LAS import creates another Dataset/working well and is not
a continuation of yesterday's manual work.

Version 0.7.57 continuously reports whether the current form width fits portrait or landscape A4 in both Form Library and the structure editor. While columns are resized it shows physical/logical width, expected reduction, and concrete advice: shrink widths, hide secondary tracks, use landscape A4, A3/roll media, or split the form. The same state is visible in the tablet status bar. Interval statistics opens as a screen-constrained overlay over the tablet right edge, does not consume form width, and is cleared with the old interval selection when forms change. Logs and diagnostics ZIP remain available from Help.

## Table editing

The LAS table supports direct values, constant or noise interval fills, copy/paste, and
Undo/Redo. Every command and selection validation message uses the selected language.
Small values are displayed and opened for editing in plain decimal notation, for example
`0.000052` instead of `5.2e-05`. To format particular columns, select cells in them and click
“Number format...”. Adaptive decimal, fixed decimal places, and scientific modes include a
live preview. The mnemonic-based setting is stored separately for the active engineer profile.
It changes display only: editing opens the full decimal value, CSV keeps full precision, and
Excel keeps both the numeric type and its cell format.

## Automatic LAS parameter mapping

LAS column order does not carry semantic meaning. The application resolves base parameters from
the original and canonical mnemonic, the Sensors catalog, description, chemical formula, and
unit. Common variants such as `C1/С1/CH4/METHANE`, `C2/C2H6/ETHANE`, and
`C3/C3H8/PROPANE`, C4–C5 components, Total Gas, drilling, mud, and basic petrophysical curves
are supported. Equally confident duplicate channels are reported as ambiguous rather than chosen
at random. Gas Ratio converts `%`, `ppm`, `ppb`, and fractions to a compatible scale. See
[LAS parameter recognition](LAS_PARAMETER_RESOLUTION.md).



## Semantic channel dictionary

CSV/Excel, LAS, and Paradox imports now retain the source mnemonic together with canonical kind,
quantity class, source/canonical UOM, sensor/source, confidence, and match evidence. An unknown
vendor channel or UOM remains explicit instead of being guessed. The binding is persisted in the
project and does not change when the catalog is updated. Before CSV/TXT, Excel, LAS, or Paradox
is registered, Import Review lets the user verify the index and QC, set NULL, exclude channels,
and correct canonical mapping or UOM. Cancellation leaves the project unchanged. See
[IMPORT_REVIEW.md](IMPORT_REVIEW.md) and [SEMANTIC_CHANNEL_DICTIONARY.md](SEMANTIC_CHANNEL_DICTIONARY.md).

## Operational events

Project format v19 stores typed drilling, gas, show, sample, casing, and formation-top events.
Every event has a depth and/or time anchor, source, revision, and QC flags. Duplicate,
out-of-order, gap, stale, and calibration issues are calculated deterministically. EVENTS and
DRILLING report sections reuse the same already-resolved interval as the curves. See
[OPERATIONAL_EVENTS.md](OPERATIONAL_EVENTS.md).

## Append-only acquisition and replay

Project format v19 stores recorded acquisition sessions. The growing dataset and operational
events are verified projections of an append-only journal. The bounded buffer never drops a
record, checkpoints sign dataset/event fingerprints, and replay from zero or a verified checkpoint
reproduces the same rows, QC, and reports. See [ACQUISITION_REPLAY.md](ACQUISITION_REPLAY.md).

## Report Passport

Print Center, direct PNG/SVG/PDF, Masterlog PDF, and interpretation PDF exports create a
`*.passport.json` file next to the result. It records source and exact interval-data fingerprints,
semantic bindings/UOM, formula versions, form revision, language, and render settings. Repeating
the report from an unchanged project produces the same SHA-256. Absolute paths and generation
time are excluded. Physical printing displays the digest without a sidecar. See
[REPORT_PASSPORT.md](REPORT_PASSPORT.md).

## GeoData depth workspace

The form manager includes one coherent depth workspace grouped into Geology, Technology, and Gas
data. Every track uses one depth coordinate and one parameter-header height. Lithology is created
with `Shift + left drag` and reopened by double-clicking. Cuttings, LBA, Calcimetry, and rich
description are stored as one shared sample and refresh together. The gas section separates
absolute composition `TG_CALC`, `C1`, `C2` from relative component composition
`C1_REL`–`C5_REL`; a fully missing sample remains `NULL/NaN`. See
[GeoData depth workspace](GEODATA_DEPTH_WORKSPACE.md).

## Ready forms promoted from the local library

The application does not add a separate duplicate factory MASTERLOG template. When Form Library is
opened for the first time, four confirmed user forms from the existing profile are parsed, migrated
to the current schema, and moved to the protected **Ready forms** section:

- **Геология, технология и газ — A4, альбомная**;
- **Геолого-технологический газовый каротаж — A4, альбомная**;
- **Геология Plus — A4, книжная**;
- **Мастерлог — A4, книжная**.

In the current factory **MASTERLOG — A4 portrait/landscape** forms, the system
`INTERPRETATION` column is displayed as **Rock description**. The compact portrait widths keep the
whole form on one A4 sheet without hidden downscaling.

The complete built-in form catalog and ready A4 headers have been checked in RU/KK/EN: form,
column, parameter, and header-field names follow the selected language. International mnemonics,
formulas, and units are not translated; existing user copies preserve their custom text.

The migration preserves the actual columns, tracks, parameter bindings, scales, styles, and widths
from the existing JSON files; it does not create empty placeholders. Ready forms are protected from
accidental overwrite and are edited through a user copy. On a new computer without the old profile,
transfer the JSON files for these forms. See [Form Engine](FORM_ENGINE.md).

## LAS export

The export dialog configures LAS 1.2/2.0, WRAP, NULL, precision, and custom-section
preservation. Settings, warnings, and overwrite confirmation use the selected language. Export
writes numeric curves from the current Dataset, but it does not replace project saving and cannot
carry the project form, symbols, cuttings, LBA, or formatted descriptions in standard LAS.

## Calculation formulas

Formula Profiles displays the passport, expression, output, source, and input-curve mapping.
DEXP names and descriptions are available in RU/KK/EN; formulas and units are not translated.

## Top toolbar on a laptop and external monitor

Main-toolbar captions automatically switch to icons when their measured width does not fit the
window. The calculation uses logical pixels and repeats after resize, monitor transfer, DPI, system
font, or work-area changes. If even the ultra-compact row does not fit, secondary commands move into
the **“⋯”** menu while the right-side **Form editing** toggle remains inside the window. Full names
remain available in tooltips, the overflow menu, and the corresponding application menus. See
[UI_WORKSPACE.md](UI_WORKSPACE.md).

## Interval statistics

On any numeric tablet track, hold `Shift`, press the left mouse button, and drag from the start
to the end of the required interval. Releasing the button highlights the band across every plot
in the form and opens a right-side panel containing all visible parameters. Each row reports the
valid point count, interval coverage, minimum, maximum, and mean; missing values are never
replaced with zero.

**Copy** places an Excel-compatible table on the clipboard. **Excel** and **CSV** save a separate
report with the dataset name and the selected depth or time-axis boundaries. **Clear** removes
the highlight and closes the result. In lithology, stratigraphy, and sample-entry columns,
`Shift + left drag` retains its geological interval-entry role; select statistics on an adjacent
numeric track.

## Annotation layer

**F4** exposes callouts, comments, images, symbols and saved curve values. **Insert symbol** opens the built-in localized catalog with search and lets the user choose a transparent cutout or original background, track, parameter, depth, and initial size. The inserted object is moved with the left mouse button. Side handles stretch width or height independently, corner handles freely resize both dimensions, and **Shift** preserves the aspect ratio. Annotations are stored with the well, survive LAS merging and render consistently on screen, in PDF and on a printer. See [ANNOTATIONS.md](ANNOTATIONS.md).

## Lithology intervals

The editor sets interval top, bottom, lithotype, and description. The template language can be
selected independently from the UI language (RU/KK/EN), and choosing a lithotype suggests its
matching ready-made text. Lithotype IDs and existing user descriptions are not translated.

## Description templates

The built-in catalog provides 18 standardized rock descriptions in Russian, Kazakh, and English,
plus the common description formula and a warning about drilling contamination. Project-specific
user templates remain separate and are not translated automatically.

## Lithology legend

The legend lists symbols, codes, names, and lithotype IDs used in the current well. Its UI is
available in RU/KK/EN; codes, IDs, colors, and patterns remain identical across languages.

## Lithotype catalog

The catalog lists system and project rocks and creates project records with a code, RU/EN names,
category, color, and pattern. System records are protected from modification. The Dunham
classification tab presents source PDF pages 12-16 unchanged, including the identification scheme,
descriptions, six photo examples, additional classes, practical note, and sources. Pages can be
scrolled and zoomed.

## Track Inspector

The inspector displays dataset, curve, or track details and configures width, linear or
logarithmic scale, and the X range. Labels are available in RU/KK/EN; model values are stable
and are not translated.

## Data and index information

Data Inspector provides the summary, indexes, curves, import diagnostics, LAS source profile,
and LAS header editor. All tabs and commands are available in RU/KK/EN; source diagnostics,
mnemonics, and values are not translated.

## Log display management

The log-display menu builds the default tracks, adds user-selected curves, and controls track
width, scale, range, order, and visibility. All commands are available in RU/KK/EN.

When a mixed LAS is opened, the general chart prioritizes a compatible gas-channel group
(`TG/TGAS`, `C1–C5`), so numeric lithology and zone codes do not compress the gas curves. Curves
use distinct colors and a legend. The log display shows one depth scale in metres in the Depth
track; adjacent tracks follow it synchronously without repeated axes. The default gas track uses
a logarithmic scale so Total Gas and minor components remain visible together; it can be changed
in the Track Inspector.

A vertical-navigation bar is shown above the tablet. The “Vertical axis” list can select a
recognized MD/TVD/TVDSS depth index or a TIME/DATETIME index. Every track switches together:
curves, lithology, stratigraphy, interpretation intervals, and cuttings remain aligned through the
row-wise TIME↔DEPTH relationship.

The wheel scrolls the selected axis, `Ctrl+wheel` changes vertical zoom, and dragging pans. An
explicit vertical scrollbar is available on the right; `+` and `−` change zoom and “Full range”
restores the complete interval. “Go to” accepts a depth/numeric time value or an ISO timestamp such
as `2026-07-18 12:30:00` for DATETIME indexes. Navigation is clamped to the actual bounds of the
selected index.

Each column supports an automatic X range or manually entered minimum and maximum values in the
Track Inspector. Switching to manual mode starts from the actual data range for that column. A newly opened depth form starts with an exact **50 m** window; a range already saved in the project is restored without reset. The
“Visible interval” control defines how many vertical-axis units are shown at once: `1`, `5`, `10`,
`20`, `30`, `40`, `50`, `60`, `70`, `80`, `90`, `100`, or a custom value. A selection is applied
immediately to every track. A manually typed number applies automatically without Enter. The label
shows the current boundaries and actual span, for example `100–150 · span 50 m`. Time forms use the
unit of the selected TIME index. “Full range” restores the complete interval.

## Correcting depth order

The editor reports the depth direction and can safely create a new dataset with ascending depth.
The source LAS and source dataset are never modified.

## Basic Gas Ratios

The command calculates the unambiguous arithmetic ratios C1/C2, C1/C3, C2/C3, C1/(C2+C3),
and the `TG_CALC` sum of available components. The command and statuses are available in
RU/KK/EN; calculated-curve mnemonics are not translated.

## Normalized gas

In Formula Profiles, select “Drilling-normalized methane C1” and map C1, mud flow in gpm, ROP
in ft/h, and bit size in inches. The resulting `C1_NORM` curve is added to the dataset and shown
immediately; source curves are unchanged. See `docs/NORMALIZED_GAS.md` for the method passport.
Separate reference profiles create normalized C1–C5/isomer curves and `TG_NORM`; the engineer
must enter reference ROP, flow, bit diameter, and gas-system efficiency.

## DEXP, NCT, and overpressure indicators

Calculate `DEXP` and then `DEXPC` through Formula Profiles. Open the **Build NCT and DEXPC
deviation...** command in the Calculations menu. Verify the axis and source in the dialog, select
depth intervals of normally compacted shale, and confirm their suitability. Exclude intervals
with a bit change, drilling-mode change, or another known disturbance.

The command creates `NCT`, the `DEXPC_NCT` deviation, and `NCT_QC`. Code `1` marks calibration
samples, `2` samples between the outermost fitted points, `3` extrapolation, `4` exclusions,
and `5` missing or nonfinite `DEXPC`. Check negative deviations against lithology, drilling conditions,
sensor quality, and independent pressure evidence. [Geomechanics methods](../GEOMECHANICS.md)

## Calculated geomechanics profiles

Open **Calculations → Geomechanics…** in a depth-indexed dataset and choose
one method.

- **Vertical stress.** Select `TVD` and `RHOB`, enter the datum, an upper anchor at a `TVD` sample,
  the stress there, and the maximum integration step. `GEO_SV` is in MPa.
- **Hydrostatics.** Select `TVD` and enter the datum, reference depth and pressure, and formation-fluid
  density in kg/m³. `GEO_PH` is in MPa.
- **Dynamic moduli.** Select `RHOB` and separate compressional and shear acoustic curves.
  `GEO_EDYN`, `GEO_GDYN`, and `GEO_KDYN` are in GPa and `GEO_NUDYN` is dimensionless.

The command writes derived curves to the current dataset. If needed, select the tablet option before
calculating and save the project. Rerun the calculation after changing its inputs.
[Formulas, inputs, and quality checks](../GEOMECHANICS.md)

To plot observed pressures, open **Pressure measurements** in the same window. Select the
`MDT/RFT/DST` CSV, a confirmed `TVD` source, datum, and matching tolerance in metres. A zero
tolerance requires a matching depth sample. Enable the tablet option to add a track and select
**Import measurements**. Accepted measurements appear as points. Save the project to keep the
original records and depth ties. [CSV fields and example](../GEOMECHANICS.md#импорт-пластовых-замеров-давления)

For integrity tests, select the well, open **Calculations → FIT/LOT/XLOT tests…**, and choose
**Import CSV…**. The journal shows saved stages with their original units and pressure in MPa. Check
the pressure basis and measurement location. Identical records are skipped. A conflict stops the
whole file import. Save the project after importing.
[Journal fields and example](../GEOMECHANICS.md#журнал-испытаний-fit-lot-и-xlot)

Before the field pilot, open **Calculations → Check geomechanics data…** and choose one dataset
from the well. Check the depth axis, channel availability, and whether saved results match their
current inputs. The table shows accepted test records and pressure measurements covered by `Sv`
on the same `TVD` reference. The check is read-only.
[Statuses and worked example](../GEOMECHANICS.md#подготовка-к-полевой-проверке)

### Check a reservoir pressure series

Open **Calculations → Interwell pressure comparison… → Check series…**. Choose one CSV
with absolute pressures in kPa already adjusted to a common TVDSS in metres for one
reservoir. Use the header
`role,well,date,reservoir,reservoir_state,tvdss_m,pressure_abs_kpa,source`.

Assign three different wells. Provide one reference reading (`reference`), an independent
monitoring series (`monitor`) and later measurements from the control well (`control`).
Use `YYYY-MM-DD` dates and a unique `source` identifier for each reading. The reference
date and every date being checked need a monitor reading with a matching reservoir state.
Before inspecting errors, enter a positive **Tolerance, kPa** and click **Check**.

To reserve a later period, set **Check from date inclusive** in advance. Use a date
after the reference in `YYYY-MM-DD` format. Both scores keep the original reference
and exclude earlier controls. Scoring stops if the period has no matched dates.
Leave the field blank to check the full series.

The calculation adds the change in monitor pressure since the reference date to the
reference pressure. Error equals observed minus predicted pressure. Both sets of statistics
use only matched dates. In the [synthetic sample](../../resources/samples/geomechanics/pressure-series.synthetic.csv),
2 of 3 dates matched. After correction, 1 of 2 measurements fell within ±25 kPa
and the root mean square error (RMSE) fell from 183.44 to 25.50 kPa.
The example tolerance does not apply to [field data](../GEOMECHANICS_PRESSURE_VALIDATION.md).
Field acceptance requires separate justification.

In **Check series…**, optionally enter absolute error limits per reading in kPa for
the monitor and control. In the CLI use, for example, `--response-limits-kpa 5 10`.
Leave both blank if unknown. Missing readings break the sequence. If either change
is no larger in magnitude than twice its limit, direction is unresolved.
The [worked example](../GEOMECHANICS.md#направление-изменения-давления) shows opposite
directions followed by matching directions. This does not prove connectivity.

### Gas depletion and gauge errors

Open **Calculations → Interwell pressure comparison… → Gas depletion…**. This P/Z
scenario estimates average pressure in one compartment at constant temperature and
pore volume without influx or injection. Use absolute pressures at one datum and gas
volumes at the same standard conditions. The project stays unchanged.

Try 20 MPa initially, 100 million m³ of connected gas and 25 million m³ produced
since the start. Paste three PVT lines `2 0.9`, `12 0.9`, `22 0.9` (absolute MPa
and Z). Use 2–500 rows with increasing P and P/Z. Set the control to 14 MPa and
the initial and control gauge limits to 100 and 50 kPa. Click **Calculate**.
Pressure is 15 MPa with bounds of 14.925–15.075 MPa. Control minus model is
−1 MPa with bounds of −1.125 to −0.875 MPa. Bounds cover gauge errors only.
Leave unknown limits blank. The implied 83.33 million m³ is fitted to the control
and needs a separate observation for validation. PVT is never extrapolated.

In the comparison window, enable the uncertainty estimate and enter standard
uncertainties (k = 1) in kPa. Blank control and monitor fields use the reference
value. Monitor error correlation ranges from −1 to 1 and defaults to 0.
It describes gauge errors. Check [hydraulic connectivity](../GEOMECHANICS_PRESSURE_SCREENING.md#связь-участков-и-истощение)
separately.

## Mud-gas interpretation reports

The standard report has separate **Interactive PDF…** and **PowerPoint (.pptx)…**
presentation commands: a reviewed overview, selected cards, and internal links.
This mode is unavailable for OPUS and gas-mixture ramp reports.
[Export steps, scales, and limitations](MUD_GAS_INTERPRETATION.md).

The dedicated **Interpretation reports** tab calculates `WH/BH/CH`, Pixler ratios,
`C1_NORM`, reference-normalized C1–C5, `TG_NORM`, `DEXP`, and optional `DEXPC`,
creates separate tracks, and scans the whole
current well for relative gas anomalies. Its output is a candidate interval that still
requires a geologist's confirmation. The tab exports a whole-well XLSX, DOCX, PDF, and
supports system printing. It also provides **Gas mixture ramp**: a C1–C5 sample response
versus time, baseline-corrected composition, Wh/Bh/Ch, Pixler ratios, and a preliminary
gas/condensate/liquid-or-heavy-hydrocarbon result. A separate compact mode omits the chart.
Depth candidates are correlated with overlapping LBA samples while the geologist's
source conclusion remains separate.
See [Mud-gas interpretation](MUD_GAS_INTERPRETATION.md) for
the workflow, formulas, and limitations.

For the independent OPUS workflow, select **OPUS C1-C5 — separate whole-well report**,
choose **Calculate OPUS**, and then generate the report. Percent, ppm, ppb, and fractional
inputs are converted to vol% without changing the source LAS. The application detects HC
shows from `OPUS_TG_PCT` dynamics and assigns an automatic interval label: a unique
intersection of the published OPUS ranges takes priority; an explicitly identified
Haworth/Pixler fallback is shown when OPUS is ambiguous. Recalculate after replacing or
editing source gas curves. The label is preliminary, and anomaly strength is not proof of
commercial productivity.

## Custom formulas

“Calculations → Custom formulas” creates and stores project formulas using curve mnemonics, for
example `100 * (C2 + C3) / (C1 + C2 + C3)`. Supported operations are `+`, `-`, `*`, `/`, power,
and `abs`, `sqrt`, `log10`, `minimum`, `maximum`. Source LAS curves cannot be overwritten.

## Engineer profile

Select “Engineer profile...” from the language menu. Multiple local profiles can store an
engineer name and organization; the active profile persists between application runs.

The complete engineering documentation currently lives in the parent `docs` directory and
is being migrated into synchronized RU/KK/EN user guides.

## Masterlog forms and symbols

In the form manager, select all language variants or RU/KK/EN: five factory
families offer 30 separate portrait/landscape combinations. Selecting a linked
print header in Print Center selects the matching family, language and
orientation without changing the working tablet. Create independent header and
form copies, assign their family and authored language, and link the header in
the form editor. User-authored captions are not automatically translated.

The project format stores named forms with editable headers and column sets. The image manager now
provides built-in vector symbols, safe PNG/SVG import, thumbnails, renaming, and protected removal.
The depth-symbol editor selects a form column, point depth or interval, dimensions, and label with
Undo/Redo support. Points and stretched intervals print in the correct track and are clipped across
page segments by the independent millimetre renderer. Parameter anchors derive their X position
from the selected curve and the column's linear/log scale. Time anchors use a unique TIME/DEPTH
index pair and reject ambiguous depth matches. Page and free anchors will follow.

### Forms and independent headers

Open “Print → Masterlog forms” and select “From preset...”. Choose a field, gas-evaluation, or
geological preset and save it under a project-specific name. The application creates an independent
copy, so column, scale, or LAS mapping changes do not modify the built-in preset or another form.
Use “Header” and “Apply header preset...” to install an independently editable header copy.

“Columns...” adds, edits, reorders, and removes form columns. In preview, double-click a column
header to change that column's title, type, width, scale, range, and plotted curve set directly.
“Choose from LAS...” lists parameters from the active file. When the form keeps standard parameter
names but an external LAS uses vendor names, use “Map LAS curves...”; the mapping belongs to that
form and dataset and does not alter the source LAS. Form edits are included in the next project save,
and package export transfers an individual form.
The built-in Field Masterlog follows the reference field order: drilling, depth, core/slide,
cuttings, direct/cut fluorescence, ILM/ILD, C1–C5 gas, calcimetry, lithology, interpretation,
and free-text description. Every column remains editable or removable for a project.
Select “Curve styles...” in a graphical column to configure each mnemonic's `#RRGGBB` color,
width, solid/dash/dot line, and optional individual X range. Without an individual range, the
column range remains the fallback. The printed header shows each mnemonic and range in its curve
color.
The same dialog independently enables vertical and horizontal engineering grids and configures
major divisions, minor subdivisions within each major interval, and line opacity. Graphical columns
in the built-in field presets include a grid by default. Existing forms keep it disabled until it is
enabled in column properties; the settings are stored with the form and applied to PDF output.
The Header editor also offers a dynamic `lithology_legend` element. It prints each rock's color,
pattern, code, and localized name automatically. Select either the full catalog or only lithotypes
used by lithology and cuttings within the printed interval, configure the column count, and optionally
hide codes. New Field Masterlog and Geological Description presets include the expanded full-catalog
header. System and project lithotypes use the same rendering without modifying the source catalog.

### Mouse interval filling

In Masterlog preview, select “Fill lithology” or “Fill cuttings”. Hold the left mouse button and
drag from interval top to bottom. Choose one rock for lithology, or enter multiple cuttings
percentages whose total is exactly 100%. Overlapping intervals are rejected.

“Cuttings description” selects an interval in the same way and opens a normal multiline text field.
The text is stored with the cuttings sample and prints in a `cuttings_description` column. Composition
and description may be entered in either order.

The saved composition is also available on the interactive log display. Use “Log display → Add
track → Cuttings” to add a 0–100% track. Component widths follow their percentages and use the
lithotype catalog color and pattern. The default layout adds this track automatically when samples
exist, and the synchronized cursor reports the sample composition.

### Interval calcimetry and LBA

In Masterlog preview, select “Calcimetry / LBA” and drag an interval with the left mouse button.
On the Calcimetry tab, enter the measured calcite `CaCO₃` and dolomite `CaMg(CO₃)₂`
fractions from 0 to 100%; their sum cannot exceed 100%. Once both are entered, insoluble residue
is calculated as `100 − Ca − Dol` and shown as the third part of the percentage bar. A blank field
means not measured, while an entered zero is a measured result.

On the LBA tab, record the bitumoid group/type and, separately, intensity from 1 to 5
plus fluorescence colour/form.
When available, add solvent-cut type, speed and color, residue type/color, odour, stain and a
free-text description. On the Interpretation tab, the geologist records an interval conclusion;
it is stored separately from source observations. Lists remain editable for project-specific
classifications. Selecting exactly the same interval again loads the saved values for correction.

The sample results are stored in the project and included in Masterlog/PDF, point inspection and
the depth cursor. Add Calcimetry and LBA from “Log display → Add track”; the default layout adds
them automatically when data exists. The application records field/laboratory observations; it
does not replace instrument calibration or infer hydrocarbon saturation from fluorescence alone.
See [`docs/CALCIMETRY_LBA.md`](../CALCIMETRY_LBA.md) for method notes and sources.

In the LBA track editor, “Colour / bitumen label direction” switches interval labels between
`0°`, `90° bottom to top`, and `90° top to bottom`. Vertical text is the default so codes fit
narrow subcolumns; the score remains horizontal.
The same control is available for an LBA track in the form-structure editor, and every factory
form containing LBA uses the vertical default.

“Print → Interpretation reports → Full geological report...” opens the active-well summary and
exports a PDF. It includes one-metre rock descriptions with actual sampling coverage, source
sample intervals and rock percentages, sample and whole-well stratigraphy, Ca/Dol/insoluble
residue, every LBA field, the standard assessment, and the manual geologist interpretation.
Each sample interval lists minimum, mean, and maximum for a dedicated `Total Gas` curve, every
resolved gas component, and their separate component sum. Missing `Total Gas` is not substituted;
the component sum is still calculated independently. The report uses the current interface language.
The report window scrolls vertically through every interval and horizontally across the full table
width without squeezing its columns.

### Stratigraphic intervals

Open “Edit → Stratigraphic intervals...”. For each interval, enter top, bottom, an editable rank,
required code, name, `#RRGGBB` color, and description. Intervals of the same rank cannot overlap;
different ranks may be nested, for example `System / Period → Series / Epoch → Stage / Age`.

You can also create an interval with the mouse: enable “Stratigraphy” in Masterlog preview and
drag from top to bottom. “Log display → Add track → Stratigraphy” adds one parallel lane per rank.
Point inspection and the synchronized cursor report every unit at the selected depth, and the
inspection can be pinned into PDF. See [`docs/STRATIGRAPHY.md`](../STRATIGRAPHY.md).

### Point inspection and PDF callouts

In “Inspect” mode, click a curve to see its column, nearest real sample, depth, value, unit, and
description. Lithology, cuttings, calcimetry and LBA clicks report interval top, bottom, results,
and description.
“Pin for PDF” adds the callout to preview, system printing, and PDF. “Callouts...” lists pinned
items and removes obsolete ones.

## Synchronized depth cursor

Select the red “Визирная линия” toolbar action or press `V`. A left click places one synchronized
horizontal line across every track; drag the line to move it. The “Cursor values” dock lists the
nearest actual sample depth and every unique curve value from visible tracks.

Use “Edit → Настроить визирную линию...” to select color and width. Color, width, and enabled state
are stored separately for the active engineer profile. Press the action or `V` again to restore
normal plot navigation.

The last cursor depth is stored in each dataset layout. Returning to a well restores that depth;
if the data range changed, it is safely clamped to the new limits. The values dock also reports
the current lithotype, interval top and bottom, and layer description.

## Interpretation intervals

Open “Edit → Interpretation intervals...”. Each well may contain multiple named interpretations,
such as “Primary”, “Alternative”, or “Post-log review”. Every interval stores top, bottom, type,
label, `#RRGGBB` color, and comment. Intervals of the same type cannot overlap, while different
types may intentionally overlay the same depth, for example “Reservoir” and “Risk”. Bounds are
validated against the active dataset.

Creating, updating, and deleting interpretations or intervals supports Undo/Redo. Data is persisted
inside the project as `Project → Well → Interpretation → Intervals`; the source LAS is never
modified. The active interpretation can be exported to JSON, CSV, or Excel. JSON retains
interpretation metadata and the well name, CSV contains a flat interval table, and Excel adds a
separate Metadata sheet.

The active interpretation is rendered as a dedicated tablet track. Each interval type receives its
own lane, so overlapping intervals of different types remain distinguishable. Clicking a painted
interval performs lane-and-depth hit testing, selects the same row in the manager, and opens the
property panel. The panel edits top, bottom, type, label, color, and a multiline comment through the
same validation and Undo/Redo history. Double-clicking an interval in the project tree opens the
corresponding tablet selection. Active intervals are also included in the cursor summary. Switching
wells automatically clears stale selection so properties cannot leak across wells.

## LAS curve selection and tablet building

After a LAS file is loaded, the dockable “LAS curves” panel opens. It lists each curve's mnemonic,
unit, parameter group, finite-value coverage, actual range, and description. Search covers all of
those fields. Channels without numeric data are disabled and clearly marked.

“Select recommended” chooses a practical working set, while “Build tablet from selected” creates a
readable layout based on physically compatible parameter families. Gas components and `DEXP/NCT`
are compared together, while `ROP`, `RPM`, `WOB`, torque, pressure, flow, mud density, temperature,
GR, resistivity, and other incompatible quantities receive independent scales. Selected curves can
also be added as a new track or assigned to the currently selected graph track. The tablet uses a
light plotting surface, units in legends, and a robust automatic X range that is not stretched by a
single outlier.

## Sensors reference and direct interval editing

After LAS import, the “LAS curves” panel shows the original and canonical mnemonic, unit,
parameter group, finite-value coverage, actual range, catalog reference range, and description.
The normalized Sensors reference recognizes common aliases such as `TGAS → TG`, `CH4 → C1`, and
`BIT_RPM → RPM`. It does not rename the source LAS curve or alter its values.

“Edit → Sensors and mnemonic reference...” opens the complete searchable catalog. “Connect
external JSON...” activates another schema-v1 reference for the current run. Invalid schemas,
categories, colors, or ranges are rejected before activation.

Use the Tablet toolbar or menu to edit interpretation intervals directly:

- `Alt+1` — select an existing interval;
- `Alt+2` — draw by dragging from top to bottom;
- `Alt+3` — drag the top or bottom boundary.

Depths snap to the nearest sample in the active LAS dataset. A translucent dashed preview is shown
while dragging, and `Esc` cancels an unfinished gesture. On release, dataset bounds and same-type
overlap rules are validated. Use `Ctrl+Alt+Z` to undo and `Ctrl+Alt+Shift+Z` to redo a completed
change. Edit the exact label, type, color, and comment in the property panel.

## Trainable user mnemonic dictionary

Use “Edit → Sensors and mnemonic reference...” to create mapping rules for LAS files received from other vendors. A rule stores the foreign mnemonic, the application's canonical mnemonic, parameter name, unit, category, compatible track family, aliases, and recommended range. User rules persist between application runs, override the built-in Sensors catalog, and are applied automatically to subsequent LAS files. The dictionary can be imported from or exported to JSON.


## Tablet controls

See `TABLET_ENGINE_2.md`.

- [Form Engine](FORM_ENGINE.md)
- [Print and Export Center](UNIVERSAL_PRINT_CENTER.md)

## Specialized Gas Ratio & Pixler forms

The form manager includes factory templates for depth interpretation, time monitoring,
normalized-gas QC, and detailed C1–C5 review. Column and parameter captions are created in
English; a factory template is edited through an independent user copy.

Basic LAS forms are populated automatically from the current file and can be saved as editable user templates.

## LAS text recovery

Import now detects UTF-8, Windows-1251, and DOS CP866 automatically. Mojibake such as
`‘Є®а®бвм` is repaired before curve lists, tablet headers, and form editors are rendered. The
original LAS bytes remain unchanged.

## Print and Export Center

Use “File → Print and export center...” (`Ctrl+P`) for the active chart or tablet. In Form Manager, use “Print / export” for the selected form. The center supports the native Windows/Linux printer, PDF, PNG, JPEG/JPG, TIFF, BMP, WebP, and SVG.

Choose A4, A3, custom or roll media, portrait/landscape orientation, four page margins, 72–600 DPI, and JPEG/WebP quality. Raster files are generated at the full paper pixel dimensions for the selected DPI. “Auto-fit columns” includes every visible column, including tracks outside the horizontal viewport, without clipping. Preview and final output share one renderer and do not alter working tablet widths.

## Human-readable LAS table headers

The LAS table now defaults to a friendly parameter name plus the original mnemonic and canonical
mapping, for example `Methane content / S800 → C1 / [%]`. A header mode selector can show friendly
names only or original LAS mnemonics only. Hovering over a header shows the complete recognition
audit.

## Quick lithology interval creation

In a Lithology column, hold `Shift` and left-drag from the interval top to its bottom. Releasing the
mouse opens a compact dialog where both depths can be corrected and exactly one rock type is
selected. `OK` renders the interval immediately. Cuttings composition, LBA, calcimetry, and rich
text descriptions remain separate sample-editor fields. A track title can be changed from its
context menu without the localized factory caption replacing it; the standard `Шламограмма`
caption is shown as `Cuttings log` in English and has RU/KK defaults. In a Cuttings track,
`Shift + left drag` creates an independent sample: the sample editor allows exact boundary
correction, up to four rock types, and a ready RU/KK/EN description. The saved description is also
rendered in the on-screen and printed Interpretation column. In the Interpretation or Rock
description track, `Shift + left drag` creates a description interval without requiring rock
percentages: correct its boundaries, choose a RU/KZ/EN template, or enter arbitrary text.
Choose left, centre, or right alignment; screen and print wrap words, shrink the font, and keep
text inside its interval. Wrapping is enabled by default and can be cleared; changing the track width
immediately recalculates the fit. Double-click reopens the saved description. Save the project with the diskette toolbar
action or `Ctrl+S`.

## Forms, stratigraphy, and LAS editing

Every track is fully editable from its right-click menu: title, section, width, X axis, parameters,
captions, styles, scales, and ranges. Stratigraphy now has a project catalog, `Shift + left drag`,
a dedicated toolbar mode, double-click editing, and project persistence. See [Editable form captions
and stratigraphy](FORM_CAPTIONS_AND_STRATIGRAPHY.md).

Added an ascending copy for descending LAS, progressive merging, external-curve insertion,
pencil edits with synchronous recalculation, an Excel-like table, and XLSX/TSV/CSV exports.
See [LAS Editor 2](LAS_EDITOR_2.md).

- The graphical pencil can now be started from the toolbar or track context menu, explicitly selects a source curve and shows a preview stroke.

## Form and print Constructor

Open **Constructor** or press `Ctrl+Shift+K`. Guide: [CONSTRUCTOR.md](CONSTRUCTOR.md).

### Text and lithotypes

Stratigraphy, form structure, and WYSIWYG header editors can use horizontal text, 90°
bottom-to-top, or 90° top-to-bottom, positioned near the upper edge, centred, or near the lower
edge. For stratigraphy these positions correspond to top, interval centre, and base.

All 117 standard rock patterns are immediately available in lithology and cuttings with real
thumbnails. Headers can contain a dynamic legend or an individual lithotype swatch. The catalog
supports project rocks, factory overrides, and reset. See the [Constructor guide](CONSTRUCTOR.md).

### Lithotype patterns

The standard rocks use the original BMP files from both supplied catalogs. Patterns are tiled
without smoothing and do not stretch while depth is zoomed. Labels over lithology and cuttings
are hidden by default and can be enabled in the track or form-structure editor. The same images
are used by header legends, preview, PDF and print.

## Plot grids and printing

The track editor can independently enable major and minor X/Y lines and set the subdivision
count, colour, and opacity. These settings are stored in the form. Review them in Print Center:
the grid can be retained, softened, or disabled without changing data. Preview, PDF, and the
printer use the same form model.

The numeric X scale in a curve header is configured separately from the vertical grid:
**Show numeric X scale** does not change `grid_x`, and **Vertical grid** does not enable the
scale. The scale is hidden by default in the **C1–C5 components** section of the factory
**Integrated C1–C5 gas log**; the components remain linear with independent automatic ranges.
Change the setting in Track Inspector, save it in a user form, and verify the same result on
screen, in preview, in PDF, and on the printer.

## Rendering golden fixtures

Screen and print grids, legend ordering, lithotype patterns, and annotation geometry are fixed by
signed JSON contracts and composite SVG references. Verification is automatic; update the fixtures
only after an intentional rendering-contract change by running `python tools/update_render_goldens.py`.
See [Rendering golden fixtures](GOLDEN_RENDERING.md).

## Status and future work

Verified limitations and priorities are maintained in the
[single project plan](../PROJECT_PLAN.md). Safe imports, networking,
credentials, diagnostics, and incident reporting are covered by the
[security guide](SECURITY.md).

## Shared report definition

Preview, PDF/printing, and selected-interval export use one `ReportDefinition` and one resolved
interval. See [Shared ReportDefinition](REPORT_DEFINITION.md).

## Coverage model 0.7.37

Zero, a missing sample, and an unavailable channel are distinct in the preview/report/export contract. CSV uses `0`, an empty cell, and `#N/A`; XLSX and Report Passport preserve coverage metadata. See [Coverage model](COVERAGE_MODEL.md).

## Print model 0.7.38

Print Center supports A4/A3/custom/roll, Fit, and 100%. At 100%, source form widths are preserved and wide forms become numbered continuations with overlap. After the native dialog, the physical printer gate validates media, bounds, margins, printable area, and DPI. See [Print media and scale model](PRINT_MEDIA_MODEL.md).

## Report-file transaction 0.7.39

PDF, images/SVG, CSV/XLSX, Masterlog, and interpretation PDF are written to staging and then
installed together with Report Passport schema v4. The passport records SHA-256 and byte size of
the completed file; failures restore the previous pair from the journal. Manual recovery uses
`python tools/recover_report_transactions.py <directory>`. See
[Recoverable report transaction](REPORT_OUTPUT_TRANSACTION.md).

## DOCX and HTML 0.7.40

A selected interval can now be exported as editable DOCX or self-contained HTML. Both files use
the same ReportDefinition and Coverage as CSV/XLSX: `0` remains zero, missing is `—`, and an
unavailable channel is `#N/A`. A verifiable Report Passport schema v4 is written next to the
artifact. [Guide](DOCX_HTML_EXPORT.md).

## Versioned lag/depth correction

“Calculations → Lag/depth correction...” creates a separate derived dataset and never rewrites the
recorded acquisition dataset or append-only journal. Constant delay, annular-volume/flow, pump
stroke, and manual control-point methods are supported. Every change creates a new immutable
revision. An older revision can be activated, previewed, and opened on either the source or corrected
depth axis for the workspace and report. See [LAG_DEPTH_CORRECTION.md](LAG_DEPTH_CORRECTION.md).

## Geological form column widths

Stratigraphy, lithology, cuttings, calcimetry, LBA, and depth are reduced once by **50%** while
migrating to form schema **v8** and tablet layout **v18**. They remain manually adjustable from
**48 px**. Ordinary graph and text columns keep an **80 px** safety minimum. The migration covers
factory, ready, and user forms as well as the saved tablet layout. A width selected by the user
after migration is not reduced again. See [Form Engine](FORM_ENGINE.md).

## Create and save a form while reviewing the library

Both **Create form** and **Save user form** open a large window that shows **all ready**, factory,
and user forms before a name is entered. The selected item displays axis, type, description,
revision, columns, widths, tracks, and parameters. Search covers names, descriptions, columns, and
mnemonics.

A new name is checked case-insensitively after whitespace normalization, and any duplicate is
blocked. When saving the current tablet, an available name creates a new user form; matching an
editable user form explicitly offers to save the next revision. Ready and factory template names
cannot be reused. See [FORM_ENGINE.md](FORM_ENGINE.md).

## Compact parameter scale header — 0.7.67

The generic **Scale** caption is no longer repeated in every numeric track. The ruler is labelled
directly with the parameter name and unit, for example **Weight on bit · t**. One compact edit row
remains above the ruler: minimum, unit, and maximum. Two small controls remain on the ruler's right:
`A` restores the automatic range and `⚙` opens the complete curve settings.

One parameter block is reduced from 58 to 44 px, so more parameters remain visible and more vertical
space is available for the graph. The shared renderer applies this automatically to every factory,
ready, and user form. Forms do not need to be resaved or migrated; saved ranges, units, colours,
widths, and bindings remain unchanged. When a track contains more than six parameters, internal
scrolling still advances by complete rows and never clips the bottom block.

## Files tab and dependency updates

The **Files** tab is visible in the main workspace and can also be opened through **File → Files**
or `Ctrl+Alt+F`. After `git pull`, update the active environment with
`python -m pip install -e ".[dev]"`. PyMuPDF is imported as `fitz`; when it is missing, the
application now starts in a safe fallback mode and displays recovery instructions in the tab.


In Compare gas with geology, select an interval and click Include selected observations in Word, then export Word. PDF approval is separate. Confirm again after changing the interval or settings; source or sample changes during preparation cancel the export.

For Excel, separately click Include selected observations in Excel in the same dialog, then export Excel. PDF, Word and Excel approvals are independent. Source, sample or setting changes during preparation cancel export and preserve the existing file. Descriptions exceeding the Excel cell limit are rejected without truncation; use Word/PDF for the complete text.

For system printing, separately click Include selected observations in printing, then print the report. The job uses the confirmed observation snapshot; changes before its first page cancel submission. Source or setting changes during printing stop remaining pages, but pages already submitted to Windows may remain queued. Cancelling the printer dialog removes the temporary PDF.
