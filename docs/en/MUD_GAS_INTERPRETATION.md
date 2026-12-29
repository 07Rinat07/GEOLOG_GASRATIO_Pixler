# Mud-gas interpretation and whole-well report

## What the workspace does

The **Interpretation reports** tab works with the active well and the complete current
depth dataset. It can:

1. calculate the standard Gas Ratio, Haworth, Pixler, normalized C1–C5 and
   `TG_NORM`, `DEXP`, and optional `DEXPC` suite;
2. add the calculated curves to the dataset and display separate
   **Gas Ratio / Pixler**, **Normalized gas**, and **DEXP / NCT** tracks;
3. scan the whole well for relative gas-anomaly intervals;
4. keep automatically detected prospective intervals separate from geologist-confirmed intervals;
5. export XLSX, DOCX, PDF, or print through the system dialog.

Use **Geologist intervals…** to edit the project's intervals before export; the
preview refreshes after the editor closes. Empty sections are omitted from the report.

The source LAS is never overwritten. Calculated curves, manual intervals, and the
layout are persisted in the primary `*.geologpkg` project with **Ctrl+S**. Report files are
separate outputs and do not save the project.

## Workflow

1. Open LAS/GS2 and review the C1–C5, ROP, RPM, WOB, BIT, FLOW, and mud-density mappings.
2. Open **Interpretation reports**.
3. Review the visible ROP/BIT/FLOW/E gas-normalization references. The initial
   50 ft/h, 10 in, 500 gpm, and 1.0 values are editable conditions, not measurements.
4. Enter normal mud density in ppg only when `DEXPC` is required. Zero means “not set”;
   no regional default is silently injected.
5. Select **Calculate standard methods**.
6. Review the new tablet curves, gas lag, units, and source-channel quality.
7. Refresh the analysis and inspect the prospective intervals.
8. Confirm accepted intervals through **Edit → Interpretation intervals…**, including a
   type, label, and comment.
9. Refresh and export XLSX, DOCX, or PDF.
10. Save the project with **Ctrl+S**.

A repeated calculation updates only curves whose provenance starts with `calculation:`.
An existing source curve with the same mnemonic is protected and reported as an issue.

## Calculated curves

| Group | Outputs |
|---|---|
| Basic ratios | `C2_C3`, `C1_C2C3`, `TG_CALC`, component-relative percentages |
| Haworth | `WH`, `BH`, `CH` |
| Pixler | `C1_C2`, `C1_C3`, `C1_C4`, `C1_C5` |
| Normalized gas | `C1_NORM`, `C1_NORM_REF`, `C2_NORM`, `C3_NORM`, available i/n-C4/C5_NORM, and `TG_NORM` |
| Drilling context | `DEXP`, optional `DEXPC`; existing `NCT` and `DEXPC_NCT` are shown with them |

Total C4/C5 channels and split `iC4/nC4`, `iC5/nC5` channels are both supported.
A total channel is used as the sum without inventing an isomer split. Percent, ppm,
ppb, and fractional gas concentrations are converted to a compatible scale.

ROP, bit size, flow, WOB, and mud density are converted to the explicit formula-profile
units. WOB reported in kg or tonnes is converted to force only in the semantic WOB
context using standard gravity. An unknown or ambiguous unit blocks that calculation.

## Separate OPUS C1-C5 report

Choose **OPUS C1-C5 — separate whole-well report** under **Report type**, then select
**Calculate OPUS**. This path neither runs nor changes the standard methods. It creates
separate `OPUS_*` curves at every depth sample; 0–5000 m at 0.2 m spacing contains
25,001 data rows.

C1–C5 inputs may use `ppm`, `ppb`, fractions, or percent. Compatible units are converted
to the working unit, percent by volume; `1 vol% = 10,000 ppm`. Source LAS curves are
not overwritten. `OPUS_C1_PCT…C5_PCT` and `OPUS_TG_PCT` are absolute vol%, whereas
`OPUS_P1…P5` are relative percentages of the C1–C5 sum used only in OPUS formulas.

The report includes `OPUS3`, `OPUS4`, `OPUS_K1_3`, `OPUS_1_5`, the complete depth
series, and interval means. For every detected interval, the application intersects the
published overlapping ranges of the four indicators. It emits a gas, oil,
gas-condensate/gas-oil, or oxidized/residual-oil label only when one compatible class
remains; otherwise it explicitly reports ambiguity and shows the independent
Haworth/Pixler working hypothesis as an automatic fallback. Only samples that exceed the anomaly
threshold are used for interval composition, so
zero-valued gaps between peaks cannot change the fluid label. `OPUS5_REF` and forced voting from
the Integration Kit are excluded because the profile requires an independent TotalGas
channel and domain validation, and no open primary source for the formula and thresholds
was found. The basis of every automatic label is recorded in the interval evidence.
The publication presents 0.1 vol% background and contrast 3 as recommended quality
conditions, not as a universal calculation ban: mud properties, degassing, and drilling
conditions may produce a lower background while a real HC show is drilled. Missing those
recommendations qualifies OPUS classification confidence but no
longer deletes already detected gas anomalies. The label remains preliminary and does
not prove productivity. Wireline/LWD
or test confirmation is still required.

### Reading the automatic OPUS label

| Report label | What the application did |
|---|---|
| `HC show; preliminary OPUS: …` | Exactly one common class remained after intersecting the ranges of all available OPUS indicators. |
| `HC show; Haworth/Pixler fallback: … (OPUS ambiguous)` | The OPUS intersection was empty or contained multiple classes, so the application automatically displayed the independent fallback hypothesis. |
| `HC show; fluid type indeterminate` | The data were insufficient for both unique OPUS classification and a supported Haworth/Pixler fallback. |

`low/medium/high` describes statistical anomaly strength, not reservoir productivity.
The automatic label is refreshed only by **Calculate OPUS**. Run it again after replacing
source gas curves, changing units, or changing channel mappings, and then regenerate the
report. Interval evidence records the method, indicators, and applicability limits, so a
direct OPUS result cannot be confused with a fallback result.

A separate practical **OPUS Gasomer** profile is implemented as an additional OPUS report
section and does not replace the historical profile described above. Its local detector
requires synchronous C1–C5, a separate TotalGas curve, and a positive LOD in the source
TotalGas unit; a zero or missing LOD is never replaced by a hidden value, so the detector is
not run. Five indicators are calculated on synchronous rows and accept only a unique modal
vote. The result remains preliminary screening until independent `OPUS-08` field validation.
Engineering contract:
[OPUS_GASOMER_IMPLEMENTATION.md](../OPUS_GASOMER_IMPLEMENTATION.md).

## Prospective interval detection

The primary gas curve is selected in this order:
`TG_NORM` → `C1_NORM_REF` → `C1_NORM` → `TG_CALC` → source Total Gas.

With at least 20 valid samples, the detector:

- applies `log1p` to limit the leverage of isolated large peaks;
- estimates a robust whole-well baseline with median and MAD, falling back to IQR
  or standard deviation when necessary;
- flags points above the selected robust-z threshold;
- joins adjacent points using the median depth step;
- attaches available Haworth/Pixler/DEXP interval medians as context.

The report window starts with an editable threshold of `5.0`. It is a starting point,
not a universal geological cutoff; a higher threshold may miss weak shows.
`low/medium/high` describes only relative anomaly strength and continuity; it is not
a probability of hydrocarbon saturation.

Each prospective interval also receives a **preliminary fluid interpretation**. Components are
integrated over the interval, so sparse non-zero C2–C5 values are not hidden by a
pointwise median. Interval, background, and robust z are printed with five decimal
places; the count column is named **Points above threshold**.

PDF and graphical preview tracks do not print long fluid callouts. The interval keeps its
colored band at the true depth and receives a compact marker with a short code
(`G`, `GC`, `DG`, `GO`, `LO`, `O`, `HO`, `LHC`, `?`) and a distinct shape.
The page legend decodes only types present on that page. On dense pages the symbol remains
without long text; full depths and full preliminary wording stay in the table. Standard
and OPUS reports use the same physical-fluid dictionary; ambiguous/no-consensus results
are never forced to oil or gas and use the `?` marker.

For sparse or segmented acquisition, report curves are not connected across real depth gaps. The renderer estimates the typical spacing of the displayed sample and starts a new segment after a large physical depth gap, preventing false long horizontal or diagonal bridges between non-adjacent measurements.

The primary palette uses:

```text
Wh = 100 × (C2 + C3 + iC4 + nC4 + iC5 + nC5) /
           (C1 + C2 + C3 + iC4 + nC4 + iC5 + nC5)
Bh = (C1 + C2) / (C3 + iC4 + nC4 + iC5 + nC5)
Ch = (iC4 + nC4 + iC5 + nC5) / C3
```

`Bh > 100` and `Wh < 0.5` identify very light/dry-gas screening regions;
`Wh = 0.5–17.5` is the gas-to-condensate/light-oil transition; `Wh = 17.5–40`
is the oil region; and `Wh > 40` is heavy/residual oil. Bh supplies the light/heavy
balance. Ch confirms the transition: `Ch < 0.5` supports a productive gas phase,
whereas `Ch > 0.5` supports an associated liquid phase or light oil. The opposite
unattributed Ch scale found in working notes is deliberately not mixed into this profile.

Pixler uses interval-integrated `C1/C2`, `C1/C3`, `C1/C4`, and `C1/C5`.
Overlapping C1/C2 bands are reported explicitly. A fall from C1/C3 to C1/C4 is only
flagged as **possible formation-water influence**; it is not an automatic “water”
classification. Productivity and permeability require locally calibrated boundary lines.

## Gas/LBA correlation

Every gas anomaly is matched to depth-overlapping cuttings samples. The LBA reference
keeps two independent scales:

- groups 1–5 describe fluorescence colour, composition, and bitumoid type
  (`LB`, `MB`, `MSB`, `SB`, `SAB`);
- intensity 1–5 describes the fluorescence pattern, from isolated points to a solid spot.

The report keeps Wh/Bh/Ch, Pixler, source LBA observations, the standard LBA assessment,
the geologist’s conclusion, and the correlation result separate. Correlation is reported
as **concordant / partly concordant / divergent / mixed evidence**. Groups 1–3 generally
support a light or transitional hydrocarbon phase, whereas groups 4–5 support a
resinous/heavier liquid phase. Intensity strengthens an observation but does not set
the fluid type by itself, and conflicting observations are never overwritten.

## Gas mixture ramp report

The **Report type** selector provides two modes for a delivered sample:

- **Gas mixture ramp — time chart**: raw C1–C5 detector response versus time,
  composition table, Wh/Bh/Ch, Pixler ratios, and a preliminary result;
- **Gas mixture ramp — interpretation only**: the same calculations and result
  without the chart for compact printing.

The input must be a time dataset with consistent C1, C2, C3, C4, and C5 curves;
split i/n-C4 and i/n-C5 are summed automatically. A component baseline is estimated
from the lower part of its time response. Composition uses the median baseline-corrected
values where total response is at least 50% of its peak. A constant signal with no rise
above baseline is reported as **background response or insufficient hydrocarbons**.

The screening result uses the same Wh/Bh/Ch palette as the interval report: dry gas,
gas with increasing heavy hydrocarbons, wet gas/gas condensate, light oil, oil, or
heavy/residual oil. The working Wh bands are `<0.5%`, `0.5–17.5%`, `17.5–40%`,
and `>40%`; Bh and Ch refine the transition regions. The report always labels this
as preliminary interpretation, not a
quantitative chromatographic certificate. Mole fractions require calibration,
reference gas, zero checks, and uncertainty assessment under ISO 6974-1. Water is
not inferred from C1–C5.

## Real-time WITS: fluid screening versus gas origin

The live WITS monitor keeps two different questions separate.

**Fluid screening** uses eligible Haworth/Pixler evidence and is reported only as a preliminary
indicator: gas, gas/condensate, light oil, oil/heavy oil, or an indeterminate/mixed result.

**Gas origin/context** asks why the gas signal increased. Working classes are background gas,
formation show, connection gas, trip gas, circulated gas, elevated-unclassified and
insufficient-context. The rolling background learns only from stable eligible drilling samples.
Connection, trip and circulation transients do not train that baseline and are not automatically
reported as formation gas.

Formation-show classification requires both an excursion above the robust background and suitable
drilling context. Missing activity/lag/pump/on-bottom evidence produces elevated-unclassified
instead of a guessed origin.

The plot keeps the colored line/band anchored to the actual depth/time. A compact horizontal badge
contains the label and can be staggered visually to avoid overlap. Fluid and gas-origin markers are
independent and may be displayed together.

## Interpretation boundary

The automatic output is a **prospective hydrocarbon-show interval**, and fluid
character is stated as a preliminary interpretation. It does not establish
commercial reservoir quality, a definitive fluid type, permeability, saturation,
pore pressure, or a mud-weight recommendation.

Before confirmation, correlate Total Gas and C1–C5, Haworth/Pixler, lithology, cuttings,
LBA/fluorescence, calcimetry, ROP and drilling conditions, gas lag, extractor and
chromatograph stability, wireline/LWD logs, and test results. `DEXP/DEXPC` is drilling
and pressure context, not direct hydrocarbon evidence.

## Report contents

- **XLSX**: summary, prospective intervals, manual intervals, methods/sources, and a
  whole-well data sheet. Text is neutralized against spreadsheet formula injection.
- **DOCX**: editable methods, prospective intervals, manual confirmations, and limitations.
- **PDF/print**: the current preview rendered for distribution; a ramp report can
  include its time chart or use the separate compact interpretation-only mode.

### Gas-report readability

- Each gas component has its own interval-summary row with its unit and
  minimum, mean, and maximum. When these values agree for every displayed
  component, a single value column is shown. A measured zero is not a missing
  measurement, and a missing measurement is not a zero.
- Selected WH, BH, and CH have separate gas-ratio tracks. Chart settings offer
  Wh/Bh Auto, 0.1–100 (log), and 0.01–1000 (log) scales. These change the
  display, not the ratio calculation.
- Ordinary preview and printed PDF tracks use a relative 0–100 scale, not
  measured gas concentration in percent. Each curve uses its p5–p95 range;
  essentially constant ranges are expanded for drawing only. The legend
  retains the measured units and factual p5/p95. Gas-ratio tracks retain
  their own scales.
- Calculated OPUS evidence and gas ratios remain in the interval detail
  section; removal of a duplicate table does not remove the calculation.

### Presentation export for standard interpretation

1. Build the current standard report and review the document scope, language,
   and range. Choose **Interactive PDF…** or **PowerPoint (.pptx)…** from the
   export panel. Standard PDF, Word, and Excel remain separate commands.
2. Select intervals, authored annotations, and the channels for each point.
   Explicitly confirm the current axis for legacy authored depths. An empty
   selection exports the overview without cards.
3. Check the reviewed scope and save to a separate filename. A passport with
   the SHA-256 of the final bytes is created alongside the file. A source
   or reviewed-scope change requires new confirmation.
4. In PDF, select an overview row or a number beside the right edge of the
   chart to open its card. Numbers for coincident depths are spaced apart;
   the line's contact with the chart indicates the actual depth. If an
   object lies outside the visible range, use its overview row. Back to
   overview returns to the originating list. PPTX text and highlights are
   editable; the chart is an embedded image.

**Limitations:** presentation commands are unavailable for OPUS and gas-mixture
ramp reports. PDF uses ordinary internal links, without JavaScript or OCG.
Static pages are available for normal paging and printing. Automated tests
verify file structure, navigation and integrity; manual acceptance in
PowerPoint 2016, Acrobat Reader, browsers, mobile viewers, and on physical
paper is still outstanding. Animation and on-page interactive selection
are not accepted features.
[Technical description](../REPORT_EXPORT.md).

## References

1. Haworth J. H., Sellens M., Whittaker A. (1985). *Interpretation of Hydrocarbon
   Shows Using Light (C1–C5) Hydrocarbon Gases from Mud-Log Data*. AAPG Bulletin
   69(8), 1305–1310.
2. Pixler B. O. (1969). *Formation Evaluation by Analysis of Hydrocarbon Ratios*.
   Journal of Petroleum Technology 21(6), 665–670. DOI `10.2118/2254-PA`.
3. Jorden J. R., Shirley O. J. (1966). *Application of Drilling Performance Data
   to Overpressure Detection*. DOI `10.2118/1407-PA`.
4. Rehm W. A., McClendon R. (1971). *Measurement of Formation Pressure from
   Drilling Data*. DOI `10.2118/3601-MS`.
5. Lukyanov E. E., Strelchenko V. V. (1997). *Geological and technological
   investigations while drilling*. Moscow: Neft i Gaz. ISBN `5-7246-0042-0`.
6. Normalization profiles: US20140379265A1/EP2772775A1 and US20150060054A1.
7. SLB (2012). *Mud Logging: Looking Beyond the Formation*. Oilfield Review:
   C1–C5, balance/wetness, and additional components are used for preliminary
   fluid-facies characterization.
8. Hawker D. P. (1997). *Hydrocarbon Evaluation and Interpretation*. DATALOG
   Training Department. Source for the working GWR/Wh, LHR/Bh, and OCQ/Ch palette.
9. Trubetskoy K. N., Kaplunov D. R. (eds.) (2016). *Mining: Terminological
   Dictionary*. Moscow: Gornaya Kniga, pp. 91–92. ISBN `978-5-04-119548-9`.
10. Krasnoshchekov V. V. (1971). “Gas analysis.” *Great Soviet Encyclopedia*,
    vol. 6, pp. 15–16.
11. The supplied legacy translations *Gas-factor analysis* and *Pixler
    interpretation* are working explanatory material. Detected formula/range
    typographical errors are not copied into the calculation core.

Historical palettes and thresholds from legacy working spreadsheets remain reference
material only. They require local calibration against the region, instrumentation,
gas extractor, and confirmed well results.
