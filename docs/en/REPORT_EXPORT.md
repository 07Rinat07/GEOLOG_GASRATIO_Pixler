# Report export and interval summary

The Balance/Character plots show the displayed and total paired-point counts
and the median X across all pairs. When outliers compress the data, the X axis
is labelled `log(1+x)` while tick labels retain original values. Up to 1200
points are drawn; statistics use all pairs.

## Purpose

The subsystem creates a reproducible report for a selected well and depth range. It complements
rather than replaces the printable Masterlog by adding structured interval tables, statistics, and
appendices. Every value must come from persisted project data; missing values must never be turned
into zero or an invented geological description.

## Spreadsheet export safety

For CSV, TSV, and XLSX exports, text whose first meaningful character is `=`, `+`, `-`, or `@`
receives a leading apostrophe and cannot execute as a spreadsheet formula. Numbers and dates remain
typed values. The protection covers data, metadata, headers, and user-authored descriptions.

## Report types

1. **Interval geology report** — stratigraphy, lithology, cuttings composition, manually entered
   rock description, LBA, calcimetry, core and depth events.
2. **Gas geochemistry report** — component gases, total gas, Gas Ratio, relative composition,
   normalized curves, H₂S/CO₂ when available, coverage and quality diagnostics.
3. **Drilling-technology report** — ROP, WOB, RPM, flow, pressure, torque, mud properties and any
   other available engineering channels.
4. **Combined well report** — selected sections, interval table, plots, header, legends and
   Masterlog appendices.

## Mandatory fields in an interval row

- well, asset, field/area and report profile;
- top, bottom, thickness and depth unit;
- stratigraphic rank, code and name;
- lithotype, cuttings fractions and sample identifier;
- only a manually saved rock description or a template explicitly inserted by the user;
- LBA intensity/score, colour, bitumen, cut, residue, odour, observation and manual conclusion;
- calcite CaCO₃, dolomite CaMg(CO₃)₂ and insoluble residue;
- C1–C5, total gas, absolute and relative Gas Ratio/Pixler outputs, H₂S/CO₂ and other available gases;
- drilling and mud parameters;
- events such as shows, losses, gains, core, casing shoe and cementing;
- source, formula/version, units, coverage and quality warnings.

## Interval construction

The user may select a custom top–bottom range, cuttings intervals, lithology intervals,
stratigraphic intervals, the union of all interval/event boundaries, or a fixed depth step.
Numeric channels support real-point count, coverage, minimum, maximum, mean, median and extremum
depths, with optional percentiles. Gaps and `NULL/NaN` values must not be bridged without an
explicit interpolation policy. A measured zero remains distinct from a missing measurement.

## Implemented mud-gas interpretation report

The full cuttings-based geological report is available from the interpretation window in three
formats: PDF for printing, XLSX for analysis, and DOCX for editing. Each retains one-metre geology,
actual sampling intervals, rock percentages and descriptions, stratigraphy,
calcite/dolomite/insoluble residue, complete LBA observations, and gas minimum/mean/maximum with a
separate component sum.

The main workspace now includes a dedicated **Interpretation reports** tab. It produces
a whole-well report, keeps automatic relative gas-anomaly candidates separate from
geologist-confirmed intervals, and exports XLSX, DOCX, PDF, or system print. The XLSX
contains a summary, candidates, manual intervals, methods/sources, and the complete
`Whole well` depth table.

After confirming the GIS observations specifically for Excel, find them on the
`Source GIS MD` sheet. The MD bounds and measured-value ranges are stored as text
with every digit and minus sign preserved.

The polished DOCX uses the same printable `ReportVisualProfile` as the other report adapters: the canonical wordmark, semantic colours, typography, table fills, and borders are not duplicated in a Word-only palette.

In the standard PDF, prospective intervals no longer rely on band colour alone: the final chart column also shows the preliminary fluid type with a marker shape and short code (`G`, `L/GC`, `LO`, `L`, `?`). The meaning therefore survives monochrome/grayscale printing while the full wording remains in the report tables.

Masterlog uses the same printable `ReportVisualProfile` for neutral page framing, grid, headings, ordinary text, placeholders, and service fills. Lithology, stratigraphy, LBA, user curve styles, and annotation colours remain domain/content semantics and are not recoloured by the profile.
Geological XLSX table sheets print on A4 landscape at a physical 100% scale: wide engineering tables continue horizontally instead of being shrunk onto one unreadable page. The header row and first interval column repeat on every printed continuation page; long headings wrap within a reserved minimum row height, while numeric cells remain typed and right-aligned.

This specialized report adds a preliminary interpretation: probable gas,
probable liquid hydrocarbons, or mixed/indeterminate. It does not assign
a definitive fluid type or productivity and does not infer water from absent
mud gas. See [Mud-gas interpretation](MUD_GAS_INTERPRETATION.md).

## Extensible report designer

The future Constructor extension may add a profile-based Reports editor for sections, well, depth range,
interval policy, parameters, statistics, RU/KK/EN language, units, number formats, page profile,
orientation, header, plots, legends, images, Masterlog appendices, preview and preflight.

## Export formats

PDF for final printing, DOCX for editing, XLSX for interval/detail tables, CSV/TSV for exchange,
HTML for local interactive viewing, and PNG/SVG/PDF appendices for plots and Masterlog pages.

## Quality rules

- report values must match the tablet at the same depth;
- units, formulas and calculation versions are retained as metadata;
- automatic rock-description fallback is forbidden;
- missing data is reported as missing, never as zero;
- identical inputs produce deterministic outputs;
- preflight blocks invalid intervals, unknown units, missing assets and broken bindings;
- PDF/DOCX/XLSX are tested for pagination, Cyrillic text, RU/KK/EN and long depth ranges.

## Implementation order

1. `ReportDefinition`, `IntervalReportRow` and interval-boundary union service.
2. Geology, cuttings, LBA, calcimetry, stratigraphy and manual-description summaries.
3. Gas and drilling-channel aggregation with quality metrics.
4. Reports tab, preview and preflight in the Constructor.
5. PDF/XLSX/CSV/TSV/DOCX/HTML through shared ReportDefinition, Coverage, and output transaction contracts.
6. Regression tests, tablet parity and physical Windows print verification.

## Implemented passport for current exports

Since 0.7.34, Print Center, direct PNG/SVG/PDF, Masterlog PDF, and interpretation PDF create a
deterministic JSON sidecar containing exact interval/channel values, source fingerprints,
semantic bindings/UOM, formula versions, form revision, language, and render settings. The shared
`ReportDefinition` reuses this contract. See [REPORT_PASSPORT.md](REPORT_PASSPORT.md).

## Shared ReportDefinition in 0.7.36

Print Center, Masterlog, and selected-interval CSV/XLSX now create and resolve one
`ReportDefinition` first. Dataset, index, curve IDs, form revision, language, and interval are not
recalculated between preview and the final artifact. See [REPORT_DEFINITION.md](REPORT_DEFINITION.md).

## Coverage in 0.7.37

CSV distinguishes `0`, an empty missing sample, and `#N/A` for an unavailable channel. XLSX exposes availability, observed, zeros, missing, and coverage on the `Parameters` sheet. See [Coverage model](COVERAGE_MODEL.md).

## Print model in 0.7.38

A4/A3/custom/roll, Fit, and 100% share one plan. At 100%, a wide form creates continuations while PDF and the printer remain one multi-page job. See [PRINT_MEDIA_MODEL.md](PRINT_MEDIA_MODEL.md).


## Recoverable output commit in 0.7.39

PDF, paged images/SVG, CSV/XLSX, Masterlog, and interpretation PDF render into staging and commit with the schema-v4 passport. Output bytes are fingerprinted before install; rollback restores the previous pair. See [Report output transaction](REPORT_OUTPUT_TRANSACTION.md).

## DOCX and HTML in 0.7.40

Selected-interval DOCX and HTML use the same `ResolvedReportDefinition` as CSV/XLSX. DOCX is
deterministic OOXML with no macros or external embedded objects; HTML is one UTF-8 file with
inline CSS and no scripts or network resources. Coverage keeps `0`, `—`, and `#N/A` distinct.
Output and Passport v4 are written in one recoverable transaction. See
[DOCX_HTML_EXPORT.md](DOCX_HTML_EXPORT.md).

## Print header and logo catalogs

Print Center selects the header independently from the current depth or time form. Factory-ready
options cover Masterlog, daily technology control, technology research, emergency, and compact
printing. User headers can be added, imported from SKF, edited, duplicated, and deleted. The
header-only importer excludes the graph body. In an Image element editor, a logo is selected from
a separate catalog supporting add, rename, image replacement, duplicate, and delete operations.
After selection, the header remains editable or can be saved as a new template. Full guide:
[PRINT_HEADER_AND_LOGO_CATALOGS.md](../PRINT_HEADER_AND_LOGO_CATALOGS.md).


## Excel/Word performance

The hidden Excel source-data sheet contains only channels used by the current interpretation
report. Unrelated LAS channels are not copied into that audit sheet, and hidden data cells are
not styled one by one. This reduces time and memory for large LAS exports. Word export reports
its preparation and save stages.

Gas interpretation reports use a separate technological gas-context layer. Known gas-test,
gas-line, connection/build-up, trip, swab, circulated/recycled, calibration and lag-tracer
intervals preserve measured TG/C1–C5 and calculated Gas Ratio/Haworth/Pixler/OPUS values, while
confirmed context can prevent automatic classification of those intervals as productive
hydrocarbon formations.

PDF charts and PNG/HTML previews show effective gas context in a separate track. Overlaps follow the existing registry priority; text codes and dark border styles retain meaning in monochrome printing. The complete legend gives each event type, ID and original depths, wraps long IDs and paginates large lists. Tiny events remain at their true depth without long labels overlapping neighbouring intervals. Draft and excluded QC events are not reintroduced into customer charts.

Gas-context client tables use the same codes and localized event types as the chart track. HTML/PDF and both Word variants show the event ID beside its type; Excel retains the existing ID column and numeric depth/TG/QC cells. Impact names and the ID header follow the selected report language. Source data and technical audit are unchanged.

Negative depths are supported on MD/TVD/TVDSS depth axes. Events retain their sign, exact bounds and ID after JSON/package reopen; selected standard/OPUS and HTML/PDF/Word/Excel use the same context. The analysis interval must be within the data range; NaN/inf, reversed bounds and time axes are rejected. Events on another axis are not transferred automatically. The event registry belongs to the whole well and is not limited to one dataset.

Geological legends in PDF and PNG previews use shared print fonts, backgrounds and borders. Full legends use table text size; compact legends use caption size. PDF retains physical point sizes at high DPI. Lithology colours/patterns and LBA type/intensity symbols remain unchanged. Long labels wrap or use an explicit ellipsis; the full legend moves to separate pages when needed.

Standard/OPUS PDF chart backgrounds, grids, frames and neutral labels use the shared visual profile. Source curve colours and semantic interval markers are retained.

PDF track headings use shared typography and retain physical size at 72–600 DPI. Major/minor grids and frames use a common line-weight hierarchy; ratio headings reserve space above internal scales. Other chart labels and physical-printer acceptance remain separate scopes.

Interpretation PDF titles/subtitles, numeric scales, legends and marker text retain physical size at 72–600 DPI. Depth numbers and normalized-panel percentages use shared table/caption sizes; narrow ratio/marker labels retain their current size pending separate readability acceptance.

Source curves and reference traces use physical 1.25/0.7 pt widths instead of cosmetic pens, preventing washout at higher DPI while retaining values, colours and line styles.

Gas Ratio scale labels use the shared print caption size. Endpoint values are retained on two rows when space is tight; a middle label is omitted if it would overlap. The shared Wh/Bh heading is printed once. Scale values, grid ticks and curves are unchanged.



Standard and OPUS PDF curve legends use the shared caption font and wrap labels, units and page-local p5/p95 ranges. Their measured height is reserved before depth pagination and checked again if page boundaries change. Colour and point/line samples stay aligned with the first text line; source values are preserved.

Interpretation PDF and system-print cover fonts retain their physical 72-DPI sizes at 300/600 DPI. Titles, document details, context rows and signature blocks use the same paged-device font adapter as charts. Manual identity, explicit report date and selected analysis interval are preserved.

Geology DOCX includes the shared STRATOVEY STUDIO footer and localized current/total page fields. Space is reserved below body tables. Word updates page fields; physical printing requires separate acceptance.

The geology XLSX gas-statistics unit heading follows the report output language. Unit tokens from source data are preserved.

Report pages show the brand and page number without repeated document number, revision, status or confidentiality text. These edited values remain in the document passport. Default reports no longer add Working/For internal use. Explanatory p5–p95/marker paragraphs are omitted from PDF and chart previews; their reserved height is returned to the chart budget. Curve/phase legends, units and scale labels remain. PDF tables fill the available width and retain their left border at physical 72-DPI layout. Source values are unchanged.

The whole Word report uses A4 landscape, including the cover. Cover details use two field/value pairs across the page; approval signatures remain on the cover and the body starts in a new section with the same orientation.


### Full PDF preview markup (RPT-PREVIEW-01)

You can close the preview immediately after zooming or removing a mark.
Qt cancels pending page rendering when the window is destroyed.

The Full report preview provides Text, Comment, Symbol, Pencil, Move, Edit text and Remove tools. Select a tool and click the page; drag with the left mouse button to draw strokes. Undo and Redo affect preview marks only. Save PDF and Print include these page overlays without changing the original PDF, LAS/WITS or calculations. The existing Annotations button continues to edit the project's persistent report annotations.

**Persistence:** preview marks are saved to the active dataset's report composition as soon as they change, marking the project dirty. Save Project writes them to both `.geolog.json` and `.geologpkg`; reopening the project restores the marks in Full report preview. Undo/Redo history remains local to an open dialog. Reflow, page-count or page-order changes may alter placements: verify them before export; marks on removed pages block export. Saved page marks are also included in normal PDF export from the report workspace; overlays are added before the output transaction signs and fingerprints the resulting PDF. Full report preview still applies its marks only once. Direct system printing from the report workspace now also includes persisted marks belonging to the active dataset: they are placed on a temporary PDF before page selection and spool submission. A mark referring to a missing page prevents printing before the printer dialog opens.


**Editing existing marks (RPT-PREVIEW-05):** select Move, press a mark or any point along a drawn stroke, then release at its new location. Whole strokes translate without changing shape and stay within the page. Edit text changes existing text, comments or symbols, including multiline content, without changing page ownership. Cancel leaves the mark unchanged; Undo/Redo treats each move or text edit as one action. Edits remain dataset-scoped, even if the selected well changes.
