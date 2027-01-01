## №1130 — проверка буровых расчётов

Семь расчётов отклоняют неконечные числа и переполнение. Ошибки отображаются
на выбранном языке RU, KK или EN. Минимальный расход составляет 0,001 л/с,
минимальная TVD для ECD — 0,001 м. Для гидростатики допустима нулевая TVD.

## GEOMECH-04 — изменение давления между соседними датами (31.12.2026, на проверке)

В окне проверки серии и в CLI можно сравнить направления изменения двух давлений
с учётом пределов погрешности. Пропуски и граница периода разрывают сравнение.

## SEC-RASTER-01 — удаление уязвимой зависимости Pillow (26.12.2026, на проверке)

Растровые операции и логотипы переведены на Qt/NumPy; TIFF поддерживается
через tifffile и MuPDF. Сохранены PNG, JPEG, BMP, TIFF, поворот по EXIF,
коррекция, прозрачность, отмена/повтор. Проверки PNG в тестах используют MuPDF.
Убрана устаревшая команда установки Pillow. Числовые подписи шкал газовой смеси
отображаются полужирным шрифтом для читаемости при растровом выводе.
Обязательный аудит и CI не ослаблены.

## Предпросмотр PDF — отложенная отрисовка (21.12.2026, на проверке)

Исправлена ошибка при уничтожении окна до отрисовки страниц. Она могла возникать
при открытии отчёта, изменении масштаба или удалении пометки.

## INTERP-GIS-01 — диапазоны в длинном списке кривых (21.12.2026, PR #1051)

Инвентаризация и сравнение кривых показывают полные диапазоны глубин в конце
длинного списка. В сравнении исправлено обрезание диапазона измерений и устранена
задержка при повторном создании неизменившихся ячеек.

## INTERP-GIS-01 — длинные таблицы профилей ГИС (21.12.2026, PR #1050)

Исправлено обрезание глубины MD и исходных значений в таблицах IGR, плотностной
пористости, Vsh и Archie, когда первые строки содержали только короткие числа.
Расчёты и исходные данные не менялись.

## GEOMECH-04 — проверка на отложенных датах (21.12.2026, PR #1049)

В окне проверки серии и в командной строке можно заранее выбрать
[начало контрольного периода](GEOMECHANICS.md#проверка-на-отложенных-датах).
Обе оценки используют одну опору и одни даты. Ранние замеры учитываются отдельно
от пропусков внутри периода.

## GEOMECH-04 — истощение газовой залежи и погрешности приборов (21.12.2026, PR #1048)

В межскважинной сверке можно задать неопределённость каждого манометра и корреляцию
двух наблюдений. Добавлен [расчёт P/Z](GEOMECHANICS.md#истощение-газовой-залежи-по-pz)
с границами по приборам и отдельной оценкой объёма по контрольной точке.
Проверены [гидравлическая связь и ограничения модели](GEOMECHANICS_PRESSURE_SCREENING.md#связь-участков-и-истощение).

## GEOMECH-04 — проверка серии пластовых давлений (21.12.2026, PR #1047)

В межскважинной сверке появился расчёт ошибок по датам с независимым наблюдением.
Доступны сравнение с неизменной опорой и подсчёт попаданий в заданный допуск.
Замеры без синхронного наблюдения остаются видны. Добавлены
[учебный пример](GEOMECHANICS.md#проверка-серии-пластовых-давлений) и
[полевые ограничения](GEOMECHANICS_PRESSURE_VALIDATION.md).

## BRAND-01 — STRATOVEY STUDIO (18.12.2026, на проверке)

- Новое название для приложения, отчётов, локализаций и документации; комплект новых
  векторных логотипов и печатный PNG. Совместимость сохранённых проектов и настроек сохранена.
- Добавлена команда запуска `stratovey-studio`; отдельные корпоративные логотипы и уже
  экспортированные файлы не переписываются. [Фирменный стиль](BRANDING.md).

## GEOMECH-03 — проверка данных перед полевым пилотом (10.12.2026, на проверке)

Команда «Проверка данных геомеханики…» показывает доступность глубинной оси, каротажа, замеров и
сохранённых профилей для одного набора выбранной скважины. Сверка отпечатков выявляет изменения
источников. В таблице видны число принятых записей испытаний и покрытие измеренных точек давления
профилем `Sv` при общей `TVD` и общей отметке отсчёта.
[Порядок проверки](GEOMECHANICS.md#подготовка-к-полевой-проверке)

## GEOMECH-03 — журнал испытаний FIT, LOT и XLOT (09.12.2026, на проверке)

В меню расчётов доступен отдельный журнал по выбранной скважине. Импорт CSV проверяет тип и
стадию, глубину, datum, источник, качество, вид и место измерения давления. В проекте сохраняются
исходное значение и пересчёт в МПа. Повторный импорт пропускает одинаковые записи, конфликт
отменяет пакет. Журнал регистрирует фактические значения испытаний для дальнейшей проверки.
[Формат CSV](GEOMECHANICS.md#журнал-испытаний-fit-lot-и-xlot)

## GEOMECH-03 — фактические замеры пластового давления (09.12.2026, на проверке)

На вкладке «Замеры давления» можно загрузить CSV с `MDT/RFT/DST` и привязать принятые замеры
к отсчётам подтверждённой `TVD`. Принятые значения отображаются точками, а исходные записи,
статус качества и параметры привязки сохраняются в проекте. Импорт проверяет единицы, datum,
вид давления, однозначность привязки и конфликт с уже сохранённой серией.
[Схема CSV и проверка результата](GEOMECHANICS.md#импорт-пластовых-замеров-давления)

## GEOMECH-01/02 — тренд уплотнения и расчётные геомеханические профили (09.12.2026, на проверке)

Калибровка `DEXPC/NCT` учитывает несколько подтверждённых интервалов и исключения. Кривая
`NCT_QC` отмечает калибровку, экстраполяцию, пропуски и исключённые отсчёты. Через меню расчётов
доступны профили `Sv`, гидростатики и динамических модулей с явно выбранными входами. Исходные
кривые сохраняются, у производных фиксируется происхождение. Полевую проверку и этапы работы
с измерениями давления задаёт [план проекта](PROJECT_PLAN.md#geomech-01--p1--геомеханика-скважины).

## INTERP-PETRO-01 — precise Archie source values (28.11.2026, under review)

The Archie profile table shows the original porosity φ (v/v) and resistivity
Rt (ohm·m) at their stored precision. Missing or nonfinite inputs appear as an
em dash. Scroll the table horizontally or hover over a cell to read a long value.

## INTERP-OUTPUT-01 — exact GIS ranges in Excel (28.11.2026, under review)

The approved Excel export writes MD bounds and measured-value ranges on the
`Source GIS MD` sheet as text, preserving their exact digits and minus signs.
Including the observations requires a separate confirmation for Excel.

## INTERP-GIS-01 — precise GIS source measurements (28.11.2026, under review)

Both interval reviews and the curve comparison show the minimum and maximum finite
measurements at their stored precision in the original unit. One finite measurement
gives equal bounds. The range is absent when no finite measurements are available.
In a compact comparison window, scroll horizontally to read both ends of a long
range. The scalar source preview and calculation result show the original measurement
at the same precision.

## INTERP-GIS-01 — precise MD limits on GIS profile tracks (28.11.2026, under review)

The IGR, density porosity, Vsh and Archie tracks display the exact upper and lower
MD limits. Previews show the profile interval. The temporary tablet panel shows the
current viewport. Equal interval limits use one label. The labels are above and
below the plot, so long depths leave the full estimate scale visible.

## INTERP-GIS-01 — precise measured MD bounds in the GIS inventory (28.11.2026, under review)

The GIS source inventory shows the shallowest and deepest finite paired samples
at their stored MD precision, in ascending depth order. A single sample gives equal
bounds. An em dash indicates that bounds are unavailable. In a compact window the
table keeps a data row visible and supports horizontal scrolling for the full range.

## INTERP-GIS-01 — precise MD for a selected GIS sample (28.11.2026, under review)

The GIS source preview and sample evaluation result show the selected row's MD at the
stored axis precision. The calculation uses the measurement from that source row directly.
The result can be scrolled when it does not fit in a small window.

## INTERP-GIS-01 — precise observed MD extents (27.11.2026, under review)

GIS curve comparison and reference interval review show the shallowest and deepest
depths of finite observations at their stored MD precision. A single observation has equal
bounds. Missing samples have a separate count and depth list.

## INTERP-GIS-01 — precise missing sample depths (27.11.2026, under review)

GIS curve comparison and reference interval review display missing sample depths at their
stored MD precision. Each preview shows up to ten actual source points in source row order
and reports the total missing count. The comparison list scrolls when the window is small.

## WELL-04 — editing saved samples in the shared editor after switching datasets (27.11.2026, under review)

On the tablet, you can edit a saved sample in the shared editor when the active dataset of the
same well covers only part of the sample interval. Saving on the same boundaries keeps the exact
stored depths and sample ID. New intervals and boundary changes are checked against the active
dataset's depth range, and saves are checked for overlap with other samples with rock composition.

## WELL-04 — editing saved sample analysis after switching datasets (27.11.2026, under review)

You can edit calcimetry measurements and LBA fields in a saved sample's analysis in Masterlog or
on the tablet when the active dataset of the same well covers only part of the sample interval.
The edit uses the sample's exact stored depths and ID. New intervals and boundary changes use
the active dataset's depth range.

## WELL-04 — editing saved descriptions after switching datasets (27.11.2026, under review)

You can edit a saved rock description in Masterlog or on the tablet when the active dataset of
the same well covers only part of the sample interval. The edit uses the sample's exact stored
depths and ID. New intervals and changes to the boundaries use the active dataset's depth range.

## WELL-04 — localized interval warnings on the tablet (27.11.2026, under review)

The tablet editors for cuttings composition, sample analysis and rock descriptions show warnings
about occupied intervals and overlapping samples in the interface language. The warning shows
both stored depths of the conflicting sample at their original precision.

## WELL-04 — localized interval warnings in Masterlog (27.11.2026, under review)

Masterlog shows warnings about samples that already have composition, overlapping samples,
and occupied destinations in the interface language. Each warning shows both stored depths
of the conflicting sample, including submillimeter precision.

## WELL-04 — retrying a cuttings composition save in Masterlog (27.11.2026, under review)

In Masterlog **Fill cuttings**, the same composition dialog reopens after a warning if the
interval overlaps another sample with composition, already has composition, or matches several
saved samples. The dialog retains the exact depths and rock percentages so you can correct the
boundaries and save again. Cancelling leaves the project unchanged.

## WELL-04 — retrying an analysis save in Masterlog (27.11.2026, under review)

In Masterlog Calcimetry / LBA, an occupied interval or multiple matching samples shows a warning
and returns to the same dialog with the entered analysis. You can correct the depths and retry.
The loaded sample keeps its ID, and cancelling after a rejected save leaves the project unchanged.

## WELL-04 — unambiguous sample matching by depth (26.11.2026, under review)

A single exact match on both depths takes priority when filling analysis, descriptions or
cuttings by interval. If several saved samples match at the first stage that finds any, a
warning stops the operation. Open the intended saved sample directly when several records
share both depths.

## WELL-04 — saved sample depths when adding a tablet rock description (26.11.2026, under review)

When the original tablet selection matches a sample within tolerance, the description is saved at
the sample's recorded depths. The sample keeps its ID and the review status of its analysis
translations. Edited boundaries still require an exact match to reuse a sample.

## WELL-04 — saved sample depths when filling cuttings in Masterlog (26.11.2026, under review)

When the original selection matches a sample within tolerance, Masterlog adds composition at the
saved depths. The sample keeps its ID and the review status of its analysis translations.
The composition change can mark dependent rock description translations as needing an update.

## WELL-04 — deleting and clearing rock descriptions (25.11.2026, under review)

On the tablet, **Delete description** is available when a description is saved for the interface
language. Text displayed from another language remains available for reference. Clearing the last
saved version and confirming removes a description-only interval and preserves samples with
composition or analysis.

## WELL-04 — zero calcimetry after description deletion (24.11.2026, under review)

Deleting a rock description keeps a recorded result of 0% calcite or dolomite, even in a sample
without rock composition. If the interval contains only a description, deleting its last language
version removes the interval.

## WELL-04 — preserving separate legacy and Russian sample texts (24.11.2026, under review)

The shared cuttings editor preserves separately stored legacy and Russian text for the rock
description, LBA description and conclusion when you add composition or edit unrelated fields.
An explicit edit on a Russian tab updates its language version and the corresponding legacy field.

## WELL-04 — precise tablet analysis selections and sample lookup (24.11.2026, under review)

Shift-drag in Calcimetry or LBA on the tablet uses the Masterlog sample lookup. It checks exact
boundaries first, then looks within `0.000001 m` per boundary and falls back to the existing save
tolerance. A matching sample opens with its recorded values and depths and saves by its ID. For
a new selection, each untouched boundary keeps its original precision. Edited boundaries reuse
an existing record only if both match exactly.

## WELL-04 — clearing legacy analysis text (24.11.2026, under review)

In Sample analysis on the tablet and in Masterlog, clearing a legacy LBA description or
conclusion on the Russian tab removes that text on save. Other language entries, including
`und`, and unrelated data are preserved. Confirming without edits keeps the original text.
The dialog saves by the loaded sample ID and removes the record if no sample data remains.
An empty selected source is rejected before any changes are saved.

## WELL-04 — assigning a source language to legacy conclusions (24.11.2026, under review)

In Sample analysis on the tablet and in Masterlog, choosing Russian as the source language
for an unchanged legacy conclusion starts translation tracking with the original stored text.
Other language entries, including `und`, are preserved. Confirming without changes leaves the
legacy conclusion as stored. Source assignment still requires text in the chosen language.

## WELL-04 — loading existing analysis in Masterlog (23.11.2026, under review)

Masterlog Calcimetry / LBA matches exact depths first, then checks the `0.000001 m` lookup
tolerance and the existing save tolerance before opening the dialog. A matching sample opens
with its recorded depths, analysis and saved conclusion source language. Saving measurements
or another language preserves legacy LBA descriptions and conclusions when their Russian
versions stay the same. Changes to the Russian version update the corresponding legacy field.

## WELL-04 — language versions in Masterlog Cuttings description (23.11.2026, under review)

The Cuttings description dialog shows the interface-language version when available and uses
fallback text for reference. An explicit edit updates that language only. Confirming unchanged
text preserves the stored text, formatting and translation revisions. The dialog saves the sample
it loaded at its recorded depths, including when the match used tolerance. New descriptions use
the exact selected depths.

## WELL-04 — unchanged text in the tablet rock description editor (23.11.2026, under review)

Editing only the depths or word wrapping of a saved rock description preserves the original
text, formatting and language versions, including legacy or fallback text shown in the editor.
Text and formatting edits apply to the interface language. Clearing a language version follows
the existing authoring rules. A depth change updates the existing translation dependencies.
Word wrapping alone preserves translation states and language revisions, and saving without
changes leaves the project clean.

## WELL-04 — depth edits for rock descriptions on the tablet (23.11.2026, under review)

When adding a rock description on the tablet, editing either boundary requires an exact match
of both depths to reuse a saved sample. Each unedited boundary retains the precision of the
selection. Confirming both selected depths still allows matching within the existing tolerance.

## WELL-04 — completing an existing cuttings sample on the tablet (23.11.2026, under review)

Selecting the exact interval of a single sample without rock composition in Cuttings opens the
shared editor with that sample loaded. Adding composition keeps its `sample_id` and existing data.
Translation states follow the existing rules for changes to a sample. New samples retain the
precision of each unedited boundary and cannot be saved on an occupied pair of depths.

## WELL-04 — occupied intervals when moving saved samples (23.11.2026, under review)

Moving a saved sample with its ID checks for an exact match with another record's top and bottom
depths, including records containing only analysis or description. The shared sample editor, rock
description editor, composition updates and Sample analysis use the same check. A rejected move
leaves both records intact. Nearby intervals remain subject to the existing composition overlap rules.

## WELL-04 — depth edits in tablet Sample analysis (23.11.2026, under review)

Editing the depths of a sample loaded from a tablet selection moves that sample by its ID.
After a rejected move, the operator can correct the boundaries and retry in the same dialog.
For a new analysis, editing the boundaries uses exact interval matching. Confirming the initial
displayed boundaries allows matching within tolerance.

## WELL-04 — depth edits in Masterlog Calcimetry / LBA (23.11.2026, under review)

Calcimetry / LBA saves the confirmed boundaries and keeps the exact depths of unchanged boundaries.
The dialog uses saved depths for a loaded sample. A move keeps the sample ID and is rejected when
another record occupies the exact destination. With no sample loaded, editing the selection requires
an exact interval match to reuse a record. Confirming the original selection allows matching within tolerance.

## WELL-04 — depth edits when filling cuttings in Masterlog (23.11.2026, under review)

Fill cuttings saves the boundaries confirmed in the dialog and keeps the original precision of
each boundary left as selected. Editing either boundary requires an exact match of both depths
to use an existing record. Confirming the original selection allows matching within tolerance.

## WELL-04 — overlap checks when filling cuttings in Masterlog (23.11.2026, under review)

Adding rock composition to an existing analysis or description record checks for overlap with
other samples with composition. Adjacent intervals can share a boundary. A successful fill keeps
the sample identifier and its saved analysis and description.

## WELL-04 — interval moves in Sample analysis (23.11.2026, under review)

Moving a saved sample with rock composition now checks for overlap with other composition samples
on every depth change. Shared endpoints and overlaps with an analysis-only interval are allowed
when the new pair of depths is distinct. An exact pair already used by another record blocks the move.

## WELL-04 — exact cuttings interval matching (23.11.2026, under review)

The controller, tablet editors and Masterlog prefer a cuttings sample whose top and bottom depths
both match the requested interval exactly. When an exact pair is unavailable, each lookup uses its
existing tolerance.

## WELL-04 — rock percentage precision in the unified cuttings editor (22.11.2026, under review)

Rock percentage inputs show one decimal and preserve stored precision while the displayed value
stays the same. The editor uses the values to be saved to calculate and validate the total.
Remainder fills the selected rock's share up to 100% using the exact shares of the other rocks.

## WELL-04 — depth precision in cuttings editors (22.11.2026, under review)

The unified sample editor, Sample analysis and the rock description editor display depths to
three decimal places. When editing a saved sample, each boundary keeps its stored precision
while its displayed value stays the same. Editing one boundary preserves the precision of the other.

## WELL-04 — calcimetry precision in Sample analysis (22.11.2026, under review)

Sample analysis preserves the stored precision of each percentage while its displayed value stays
the same. Editing one measurement keeps the precision of the other, including when validating
the total.

## WELL-04 — calcimetry precision in the unified cuttings editor (22.11.2026, under review)

The unified editor preserves the stored precision of calcite and dolomite while their displayed
values stay the same. Editing one percentage keeps the stored precision of the other.
Residue and the total check use the values to be saved.

## WELL-04 — LBA classification in the unified cuttings editor (22.11.2026, under review)

Saving other sample fields preserves the recorded bitumoid type code and LBA group. The editor
displays recognized legacy codes using the existing catalog. Selecting a type updates the pair,
and choosing No result clears it.

## WELL-04 — LBA details in the unified cuttings editor (22.11.2026, under review)

The unified editor preserves the form or distribution, solvent-cut details, residue details,
odour, and stain previously entered in Sample analysis.

## WELL-04 — legacy text in the unified cuttings editor (22.11.2026, under review)

Saving depth or unrelated changes in the unified editor preserves the legacy rock description,
LBA description, and geologist's conclusion. Language tabs record explicit text edits. Clearing
the Russian tab removes its legacy text, and choosing Russian as the original records the text
and its source language together.

## WELL-04 — description editor translation dependencies (21.11.2026)

Moving sample depths through the description editor now invalidates dependent
LBA/conclusion translations, matching the composition editor. Text, depths and
word-wrap are validated before writing; failed validation leaves the sample and
revision counters intact. Unchanged tracked edits stay clean. Text-only edits
preserve analysis reviews; legacy text and explicit source-language behavior remain.

## WELL-04 — sample depth edits preserve translation validity (21.11.2026)

Moving a cuttings interval through the composition editor now marks dependent
LBA and geologist-conclusion translations stale as well as the rock description.
The existing composed tracking plan is validated before any sample mutation.
Unchanged edits remain clean, neighboring samples retain review status, and
composition-only changes preserve LBA/conclusion reviews. Project format unchanged.

## Qt replay evidence — JSON exponent overflow (20.11.2026)

Reject JSON numbers that overflow to infinity, including nested extra fields in
both replay artifacts. Finite exponents remain accepted and source files stay
unchanged. This closes a validation gap; Qt issue #544 remains open.

## CI/Qt #544 — replay evidence reconciliation (10.11.2026)

The first CDB-instrumented repeat of the exact 54-file failed-main shard passed
576 tests in 31.13 s; a second plain Windows child repeat also passed 576
tests in 23.45 s. Neither yielded a native dump. Both are diagnostic evidence,
not a resolution of the seven repeated main Quality failures (`0xC0000374`).
Updated `QT_NATIVE_REPLAY_ACCEPTANCE.md` to distinguish the original manual
replay and new PR #857 CDB diagnostic, and to reference the exact successful
PR head and failing main attempt. All three Windows gates remain required.

## CI/Qt #544 — native debugger evidence (09.11.2026)

Record the failed post-merge Windows gate and the separately captured CDB/Python
stacks. The diagnostic debugger stopped the target at an access violation; its
workflow success is not a completed test pass. The root cause and relationship
between the observed native error codes remain unproven.

## Windows Qt Release Gate — fail-closed collection for forced native modules (10.11.2026)

The Windows test sharder previously excluded explicitly native-isolated test modules
from shared shards but silently produced zero native jobs if its AST scanner found
no top-level test functions. Pytest can still discover unittest.TestCase methods
in other class names or dynamically generated test objects, so those modules
must not be discarded before pytest collection.

The forced-native fallback now invokes the module as a single subprocess. If
the module has no tests, pytest's nonzero no-collection exit is preserved.
Added regression coverage for both a unittest.TestCase under a non-Test class
name and an empty module. No existing assertions are skipped, no mandatory
Release Gate condition is relaxed, and the unresolved Qt #544 native crash is
not considered fixed. Exact-head Windows jobs and main gating remain required.

## INTERP-GIS-01 — missing sample depths in comparison (08.11.2026)

The GIS interval comparison shows up to ten missing sample depths for the selected
reviewed curve, in source row order, along with the total missing count. Empty
intervals and rows without missing values are distinguished. These are individual
observations and do not establish continuous coverage or geological interpretation.

## INTERP-GIS-01 — detached, source-checked parameter records (06.11.2026)

The single-sample GIS dialog can save explicit IGR/density parameters to a separate
versioned JSON and reopen them only for the same verified source. Dataset/axis/curve
identity, metadata, units, axis evidence and exact numeric representation/samples are
checked; reopening the same saved project is supported without restoring old runtime
calibrations. Loading only fills the editor. Evaluation requires an explicit action
and checks the loaded source again; manual field changes start a new draft.

The reader is bounded and rejects malformed records, duplicate keys, nonfinite or
incorrectly typed numbers and foreign/stale sources. Export rechecks the live calibration
before atomic publication and protects the source and existing output on failure.
RU/KK/EN controls, operator guidance, security boundaries and regression coverage are
included. Project schema v38, raw LAS arrays and calculation methods are unchanged.
Full interval profiles/correlation, geological approval and physical Windows acceptance
remain separate; a matching fingerprint is not authentication and Qt #544 remains open.

## Project status and external LAS operator guidance (06.11.2026)

Reconciled the active project queue with merged PRs #831–837 and the current implementation.
The old October snapshot is explicitly historical; GIS inventory, single-sample IGR/density
UI and data-only fusion are recorded as implemented parts, while full GIS correlation,
persisted calibration records, interval profiles and field acceptance remain open.
The current project format is v38. RU/KK/EN LAS Editor 2 guides now describe the existing
copy-and-save workflow, its activity stages and final success message, without promising
in-place Undo or uninterrupted responsiveness during the final tablet refresh.

The integrated changes covered by this status update are:

- [#831](https://github.com/07Rinat07/GEOLOG_GASRATIO_Pixler/pull/831): shared visual profile for the Excel document-control sheet.
- [#832](https://github.com/07Rinat07/GEOLOG_GASRATIO_Pixler/pull/832) and [#833](https://github.com/07Rinat07/GEOLOG_GASRATIO_Pixler/pull/833): visible external-LAS read/prepare/save stages, background recalculation of the prepared copy and explicit successful-save feedback.
- [#834](https://github.com/07Rinat07/GEOLOG_GASRATIO_Pixler/pull/834) and [#835](https://github.com/07Rinat07/GEOLOG_GASRATIO_Pixler/pull/835): rollback limited to the operation-owned copy and preserved formula identity/provenance. Previously lost formula identifiers are not reconstructed automatically.
- [#836](https://github.com/07Rinat07/GEOLOG_GASRATIO_Pixler/pull/836) and [#837](https://github.com/07Rinat07/GEOLOG_GASRATIO_Pixler/pull/837): newly available GIS curve keys and refreshed unit labels after inventory, preserving the selected source and revalidating calibration.

This documentation update changes no runtime behavior or release checks. Native Qt #544,
real large-LAS Windows acceptance and geological validation remain open.

## CI/Qt #544 — bounded replay of confirmed en→ru export crash (03.11.2026, PR review) 

Follow-up: fixed the **manual** `.github/workflows/qt-native-replay.yml` input choices to `1/2/3/4`, matching `MAX_REPETITIONS=4`, and aligned the workflow-contract regression test to derive its budget from that constant. The initial PR #826 Windows Quality Gate exposed the obsolete `5`/`40` expectation; the mandatory Release Gate configuration remains untouched.

The manual Windows native diagnostic replay allowlist now includes the exact `tests/test_tabular_export_output_language.py::test_all_six_outputs_share_language_without_relocalizing_operator_ui[en-ru]` selector observed in post-merge run #41568388158. It is tested both as an isolated child and in the combined sequence, alongside all prior known crash selectors. To maintain a strict workflow time budget with eight isolated scenarios plus the combined child (nine per iteration), maximum repetitions decrease from five to four: 36 children × 150 seconds = 90 minutes, leaving time for setup and artifact collection in a 120-minute run. No mandatory Windows CI step, Qt GUI, geological processing or source data is changed. A green rerun does not prove Qt #544 fixed; real Windows manual replay and native diagnostics are still required.

## BACKUP-01 — no-follow ancestor checks for staging candidate audit (03.11.2026, PR review)

Read-only staging inventory now checks every parent ancestor for symlinks/Windows reparse points and stores ancestor filesystem identities in candidate snapshots. Recheck compares those identities both before and after checking the candidate. Rejects ambiguous input containing `..`. Tests cover symlink/junction ancestors, changes between reads and preserved candidate data. This is not an atomic directory-handle walk, a proof of ownership, a permission to clean orphan staging, or physical Windows acceptance. Existing restore/GUI, LAS/WITS/GTI, geology algorithms, native Qt #544 and mandatory Windows Release Gate are unchanged.

## BACKUP-01 — read-only staging candidate audit (02.11.2026, PR review)

Added `list_staging_candidates(parent)` as an independent, read-only diagnostic inventory for direct child directories bearing the restore staging prefix. Uses no-follow filesystem metadata, rejects symlinked/non-directory parents, excludes symlink candidates and captures only path/device/inode/mtime. Regression tests cover matching/unrelated entries, nested folders, symlinks, missing parents, foreign content preservation and concurrent parent replacement. **No path prefix or inode proves ownership**; the API never removes, authenticates or opens candidate contents and is not integrated into current restore or UI. Windows physical acceptance, orphan lifecycle resolution, native Qt #544 and crash durability remain separate; LAS/WITS/GTI and geological computations unchanged.

## BACKUP-01 — opt-in staged restore orchestration (02.11.2026, PR review)

Added `ManualBackupService.restore_staged` as an independent headless opt-in path integrating ZIP preflight, prepared staging, identity-guarded in-process cleanup and atomic no-replace publication. On handled failure with a valid ownership receipt, only unchanged staged objects are removed; a failed receipt capture deliberately preserves the stage. New regressions cover project/settings and settings-only success, occupied and racing destinations, modified archive, altered staging, failed publication and byte budget. The existing `restore` and restore UI remain unchanged and can still leave partial output on crash. Not a crash-durability guarantee or external-writer lock. Native Qt #544 and physical Windows field acceptance remain separate, original LAS/WITS/GTI and geological calculations unchanged.

## BACKUP-01 — identity-guarded owned staging cleanup (02.11.2026, PR review)

Added explicit in-process receipts for already prepared and verified restore staging and a cleanup helper that unlinks only unchanged recorded output files and removes only empty, matching directories. Foreign additions, replaced files (including same-byte replacements), changed files, replaced folders and symlinks are preserved. Tests exercise clean and partial cleanup, symlink substitution and rejection of unverified staging. A receipt is **not a durable proof of stage ownership** and must never be used to auto-delete orphan stages after a crash; identity checks and unlink still have TOCTOU races. This helper does not change current `ManualBackupService.restore`, UI, LAS/WITS/GTI, geological formulas or release workflows. Stage lifecycle integration, actual Windows field acceptance and native Qt #544 remain separate work.

## BACKUP-01 — revalidated no-replace staging publication (02.11.2026, PR review)

Introduced an independent, opt-in headless `publish_verified_staged_restore` API: re-inspect the source ZIP, compare the exact restore plan, verify staged bytes and filesystem identities, then invoke the existing atomic no-replace directory publication primitive. On handled failure, staging stays caller-owned; an occupied destination and concurrent collision are not overwritten. Regression coverage includes success, settings-only, stale plan, changed ZIP, altered/extra staged data, occupied and racing destination, unsupported publication and wrong staging directory. **The existing `ManualBackupService.restore` and its UI are unchanged.** No crash-durability guarantee or external-writer lock; orphan cleanup, integration with restore, native Windows field acceptance and Qt #544 remain separate. LAS/WITS/GTI and geological calculations unchanged.

## BACKUP-01 — atomic no-replace publication primitive (01.11.2026, PR review)

Added a standalone, fail-closed helper to publish a previously validated staging directory to a new sibling destination. Windows uses the existing-target-refusing `os.rename`; Linux uses `renameat2(RENAME_NOREPLACE)` with no unsafe fallback; other platforms and filesystems without verified support are rejected. Added focused collision, racing destination, successful rename and unsupported-operation tests. **The helper is not yet wired into `ManualBackupService.restore`.** Current restore and its crash-related partial-directory limitation remain unchanged; staged writing, identity-guarded cleanup, crash durability and physical Windows validation are separate work. No changes to geological computations, LAS/WITS data, Qt #544, UI or mandatory release gates.

## BACKUP-01 — preserve externally replaced files during restore cleanup (01.11.2026, PR review)

Hardened the existing new-directory ZIP restoration to record filesystem identities (device, inode and object type) of the destination, subdirectories and exclusively created output files. Before each write and on completion, verify identities; on handled failure, clean up only objects still matching those created by this call. Focused tests simulate a project file replaced after writing, a project directory replaced before writing and a removed output path. Foreign replacements must remain intact. This is **not** an atomic isolation barrier against another process changing a path between identity check and filesystem operation, and does not deliver crash-safe directory publication. Operator workflows, original LAS/WITS, geological formulas and Release Gates are unchanged; native Qt #544 and physical Windows acceptance remain open.

## BACKUP-01 — operator-confirmed manual ZIP restore (01.11.2026, PR review)

The archive preview dialog now offers a separate restore action only after a verified plan and an explicit Yes/No confirmation. A background worker compares a fresh preflight with the operator-reviewed file mapping before invoking the headless service, which independently rechecks and exclusively creates a new destination. Stale ZIPs, claimed destinations and changed selections fail closed; while the worker runs, controls and closing are disabled. RU/KK/EN text and Qt regression coverage were added. The restored project is **not opened** and saved settings are **not applied**. Crash-safe atomic publication, native Windows acceptance and root-cause diagnosis of Qt #544 remain outstanding; no LAS/WITS, geological formulas or mandatory Release Gates were changed.

## BACKUP-01 — operator-selected read-only restore preview (01.11.2026, PR review)

Added a File-menu action and a localized RU/KK/EN dialog to select a manual backup ZIP, an existing parent directory and a new recovery folder name. A user-triggered background `plan_restore` check verifies the archive and previews only validated paths/sizes. Changing any selection invalidates the result, and invalid/corrupt archives display errors without creating files. Focused Qt tests cover all languages, selection invalidation, corrupted ZIP and main-window action wiring. **This dialog never restores files or applies settings.** Explicit operator confirmation and actual restoration in the UI are separate increments; atomic publication and native Windows acceptance remain outstanding. LAS/WITS, geology calculations, Release Gates and Qt #544 remain unchanged.

## BACKUP-01 — exclusive new-directory manual ZIP restore (01.11.2026, PR review)

Added a headless `ManualBackupService.restore` that repeats the verified archive preflight, claims a previously nonexistent output directory exclusively, writes only allowlisted members with exclusive file creation, and checks actual streamed bytes against each manifest digest and length. It checks archive identity before/after reading and cleans up its own output on handled failures. Regression tests cover real project/settings recovery, existing and concurrently claimed destinations, post-preflight archive tampering, partial-write rollback, byte cap and settings-only archives. It never overwrites an existing target, opens an active project or updates application settings. **A process crash may leave a partial restore** because writing is streamed inside the newly created directory; atomic publication and UI remain future work. No source LAS/WITS, geology formulas, Release Gates or native Qt #544 change.

## BACKUP-01 — read-only restore destination preflight (01.11.2026, PR review)

Added `ManualBackupService.plan_restore` to re-inspect a manual v1 ZIP and return an immutable, bounded mapping of verified members to original project filenames under a **new** output directory, with Windows-unsafe/reserved name rejection, case-insensitive/NFC collision checks and refusal when the destination already exists. Regression tests cover valid mapping, no writes, tampered archives, size limits, existing targets and unsafe names. This is not extraction, restoration, path reservation, independent archive authentication, operator UI or physical Windows acceptance. A future writer must revalidate the source and exclusively create a new target. LAS/WITS, geological calculations, release gates and Qt #544 are unchanged.

## BACKUP-01 — read-only integrity inspection of manual ZIP archives (01.11.2026, PR review)

Added a bounded, streaming verification API for existing v1 manual backup ZIPs: manifest schema and timestamp, allowlisted member paths, uniqueness, per-file size/SHA-256, and detection of tampered, compressed, encrypted or link-like entries. Returns an immutable verified inventory without extracting, restoring, modifying source projects/settings or changing automatic backup policy. Added tamper/format/size regressions. This does not authenticate externally supplied archives, provide an atomic source lock, enable UI restore or complete physical Windows acceptance. Three exact-head Windows gates and separate post-merge verification remain required; Qt #544 is not fixed.

## WITS-INTERP-01 — immutable acquisition receipt-time provenance (01.11.2026, PR review)

WITS0 source-bound screening points now retain the exact original acquisition receipt timestamp. Current-row verification, ordered snapshots and audit inspection reject retimestamped rows even when the ID, raw digest, source audit and measured coordinate are unchanged. Indexed raw-capture verification rechecks the bound timestamp after lookup and rejects source changes during the scan. Added regressions for stale points, stale audit and in-flight retimestamping. No WITS/LAS inputs, fluid calculations, UI, interval boundaries or release gates changed. Native Qt #544 and physical Windows acceptance remain unverified.

## WITS-ALARM-01 — operator global audio mute (31.10.2026, CI pending)

Added a RU/KK/EN runtime-only mute checkbox to the WITS alarm panel. It suppresses only new system beeps, without altering factual threshold events, visual markers, acknowledgement, saved per-channel alarm rules, or source data. Unmuting does not replay already consumed activations. Added localized Qt and audio/visual regression coverage; physical Windows audio acceptance and native Qt #544 diagnosis remain separate.

## INTERP-GEO-01 — explicit measured field for system printing (30.10.2026, CI pending)

Added independent RU/KK/EN print-only opt-in for one operator-confirmed LBA/calcimetry measurement. A source-bound verification gates temporary print PDF generation and the native printer handoff, with checked revocation during spooling; unchanged observations-only and plain print behavior remains available. New native Qt regression cases exercise real temporary PDF rendering and simulated spooler, source changes during output dialogs, candidate/field revocation and cross-output permission isolation. Physical printing and Qt #544 root cause remain unverified.

## INTERP-GEO-01 — operator-selected measured fields to Word (30.10.2026, CI pending)

Added a separate operator approval control for one measured LBA/calcimetry field in the gas/geology dialog and source-bound handoff to the polished Word exporter. Explicit Word field approval is rechecked after UI dialogs; the Word service verifies the current report, geological snapshot and MD observations before committing output. Changed candidate, field, source or report identity revokes the approval; HTML/PDF and old Word observation approval do not silently opt into field coverage. New RU/KK/EN UI and real DOCX regressions; legacy documents unaffected without selection. Excel and physical printing remain separate.

## INTERP-GEO-01 — operator selected-field confirmation to Excel (30.10.2026, CI pending)

Added a distinct RU/KK/EN operator control for choosing one measured LBA/calcimetry field for the existing Excel export. The Qt handler forwards only an explicitly confirmed source-bound selection and verifies its geological fingerprint before and throughout workbook preparation. Field, candidate, report or source changes revoke consent; HTML/PDF and unfiltered Excel observation approvals do not implicitly opt in. Added end-to-end real XLSX UI tests, legacy output isolation and stale-source protection. Physical printer and native Windows field acceptance remain separate work.

## INTERP-GEO-01 — explicit measured fields in source-bound Excel exports (30.10.2026, CI pending)

Added opt-in verified selected-field coverage to the two existing Excel export entry points. LBA/calcimetry measurements are tied to live report identity and geological fingerprint, validated before output and again after progress callbacks and immediately before replacing files. Only approved measurement fields receive localized MD coverage rows; missing fields are not zeros. The legacy workbook layout is unchanged when no field is confirmed. Added regression tests for all languages, validation and preservation of existing files. Qt Excel operator approval and real-world Windows acceptance remain separate.

## INTERP-GEO-01 — operator-confirmed measured field for signed PDF (30.10.2026, pending CI)

Proposed separate operator action for one measured LBA/calcimetry field in the gas/geology dialog. The exact confirmed report/source/fingerprint is revalidated after export dialogs and handed to the existing signed PDF + Report Passport service. Candidate/field changes and stale geology revoke approval. Added UI-to-signed-PDF regression coverage for real field output, Passport provenance, revocation and unchanged HTML-only export. This is not Word/Excel/physical printer support; Windows CI and field acceptance remain required, and Qt #544 stays open.

## INTERP-GEO-01 — optional source-bound measured fields for signed PDF (30.10.2026)

Extended the signed PDF service with an opt-in confirmed LBA/calcimetry field selection tied to the existing source key and geological fingerprint. The renderer includes the localized selected-field MD coverage and measured gaps; Report Passport records validated field identifiers. Source and report identity are checked before writing and again before staged rendering; stale selections fail without modifying existing outputs. Added regression tests. Default exports stay unchanged, and no PDF UI approval wiring, Word/Excel or physical print support is claimed.

## INTERP-GEO-01 — source-bound measured-field HTML confirmation (30.10.2026)

Added an explicit RU/KK/EN operator confirmation for a selected LBA/calcimetry field and a fail-closed, in-memory report-HTML handoff bound to the report identity, source key, SHA-256 geology snapshot and reverified measured MD evidence. Candidate/field/source changes revoke confirmation; zero remains measured and missing assays remain unknown. Added service and Qt regression coverage. This does not enable field-specific PDF/Word/Excel/print export or modify LAS/WITS.

## INTERP-GEO-01 — operator's field-level MD preview (30.10.2026)

Added a localized Qt combo box for explicitly previewing the coverage and unmeasured MD gaps of one recorded LBA or calcimetry field in the existing gas/geology dialog. Defaults and legacy unselected HTML remain unchanged; switching field invalidates existing output approvals. A clear RU/KK/EN notice distinguishes preview-only field details from confirmed export selections. Added Qt regression tests. No automatic hydrocarbon interpretation or edits to source LAS/WITS and no new PDF/Office field-specific output.

## INTERP-GEO-01 — explicit measured-field selection in report HTML (30.10.2026)

The report HTML service now accepts optional `geology_fields` and forwards it only to verified geology evidence sections. The default report HTML is unchanged. Requests without selected evidence and unknown/duplicate fields fail closed; measured zero and missing sibling assays remain distinct. Added RU/KK/EN, default-compatibility and rejection regressions. This does not enable UI selection, signed PDF, Office exports or printing, and does not alter LAS/WITS or geology calculations.

## INTERP-GEO-01 — optional field-level coverage in localized evidence HTML (29.10.2026)

Added an explicit `fields` selection to the measured geology evidence HTML/table projection. Localized RU/KK/EN field coverage reports measured MD percentages and uncovered intervals independently for LBA and calcimetry, distinguishing recorded zero from a missing sibling assay. Unknown and duplicate field requests fail closed. Legacy output is unchanged without selection; source LAS/WITS, interpretation formulas and measured observations are not modified. Added regression coverage. Operator-facing selection and Office/PDF handoff remain separate scope.


## CI — safe cleanup for merged feat-prefixed PR branches (29.10.2026)

Trusted post-merge green-main cleanup accepts feat/ alongside codex/ and fix/ while retaining exact SHA, protected ref, active PR and merge-ancestry safety checks. Added regression tests for eligible and blocked prefixes. This allows safe removal of the temporary INTERP-GEO-01 PR branch after a verified green main, not before.

## INTERP-GEO-01 — data-only field-specific MD observation gaps (29.10.2026)

Added read-only GasGeologyIntervalEvidence.attribute_uncovered_intervals for missing intervals of an individual measured field. Recorded zeros remain data; overlapping samples contribute union coverage; unrelated calcimetry or LBA measurements cannot fill absent sibling fields. Fail-closed validated MD bounds, preserved source IDs and data; added regressions. No changes to imported LAS/WITS, UI or geological interpretations.

## CI/Qt #544 — replay lithology undo native crash (29.10.2026)

Windows Quality #40892588760 encountered 0xC0000005 in pyqtgraph ViewBoxMenu upon MainWindow lithology undo. Manual native replay now includes the exact test as isolated and combined selector; 30 child processes at 180s maximum reserve 30m for setup/artifacts within the existing 120m workflow. All original tests and failure propagation are retained. Native Qt root cause remains unconfirmed; this does not make failed PR CI eligible for merge.

## CI/Qt #544 — sanitized Qt test platform in native runtime snapshot (29.10.2026)

Native runtime evidence now records the test-runner QPA platform under an allowlist (offscreen, windows, minimal, otherwise other) instead of persisting raw environment data that could include private paths. With no override the runner uses offscreen; snapshot schema v2 distinguishes intended runner configuration from actual loaded Qt plugin. Added regression coverage; the mandatory gates, native crash failure handling and WITS/LAS/geological calculations are unchanged. This is diagnostic evidence only, not a root-cause fix.

## WITS — validated observation boundary (29.10.2026)

Classifier assess requires Wits0GasContextObservation before reading fields or updating baseline. A duck-typed object carrying string Total Gas previously bypassed observation validation and entered the baseline. Regression rejects that object, preserves sample count and verifies the next valid background sample. Run pytest tests/test_wits0_gas_context.py tests/test_wits0_gas_context_projection.py; require three exact-HEAD Windows gates and post-merge main. Formulas and thresholds are unchanged; Qt #544 and field acceptance remain open.

## CI/Qt #544 — distinguish observed Windows native crashes (29.10.2026)

Manual Qt replay classifies observed Windows 0xC0000005 and 0xC0000374 exit codes (including signed results) as native_crash while preserving the raw status, normalized hex and failure semantics. Standard pytest nonzero exits stay failed; timeout, launch_error and interruption paths are unaffected. Added regression matrix, no mandatory Windows Gate/Qt UI/geological calculation changes. This aids investigation but does not resolve native root cause #544.

## CI/Qt #544 — machine-readable child launch failures (29.10.2026)

Manual Qt replay records `OSError` while launching a child as `launch_error` with a diagnostic log and no exit status, continues bounded selectors, and retains `all_passed=false`. This distinguishes a launch/environment failure from native `0xC0000005`; required Release Gate, interpretation formulas, and UI stay unchanged. Native root cause remains open.

## CI branch cleanup — required User-Agent (29.10.2026)

GitHub rejected cleanup requests with HTTP 403 because the HTTP client omitted User-Agent. All requests now identify geolog-branch-cleanup. A read-only live comparison returned 403 without the header and 200 with it. Transport regressions cover GET JSON and DELETE empty responses; existing exact-main and merged-branch guards remain in force. Run `python -m pytest tests/test_prune_merged_branches.py -q`; require all three Windows gates before merge.

## WITS-GASCTX-01 — типизированный источник итоговой классификации (29.10.2026, PR-проверка)

- `Wits0ResolvedGasContext.source` не принимает строки и другие нетипизированные значения вместо enum: ручное подтверждение нельзя молча представить как автоматическое.
- Добавлены положительные и отрицательные регрессии для исходного источника; газовые вычисления, исходные WITS/LAS и приоритеты не менялись.
- Требуются три Windows Release Gate точного PR HEAD и успешные проверки после слияния с `main`.

## WITS-GASCTX-01 — текстовый комментарий оператора (29.10.2026, PR-проверка)

- `Wits0ManualGasContextInterval.comment` требует текст; bytes, число, Boolean, массивы и None отклоняются до передачи интервала в операционный контекст/отчёт.
- Допустимый Unicode, пробелы и пустой комментарий сохраняются без изменений. Добавлены регрессии.
- Приоритеты, исходные LAS/WITS, пороги и расчётная часть не затрагиваются; три Windows Release Gate и post-merge main обязательны.

## WITS — явная конфигурация классификатора (29.10.2026)

Конструктор Wits0GasContextClassifier принимает только Wits0GasContextClassifierConfig или None. False, 0 и пустые контейнеры ранее молча выбирали стандартные параметры через truthiness. Проверка типа исключает такую подмену; None сохраняет стандартные настройки, явно переданный объект и размер окна сохраняются. Регрессии: неверные объекты конфигурации, None и ограничение baseline заданным окном. Формулы не меняются; Qt #544 и полевая приёмка остаются открытыми.

## WITS-GASCTX-01 — контракт настройки фона газа (29.10.2026, PR-проверка)

- Окно baseline и минимум проб принимают только Python `int`: NumPy int не подходит для `deque(maxlen=...)`, Boolean/text/float запрещены.
- Пороги отклоняют неподтверждённые типы, NaN/Inf, complex, массивы и переполняющие числа; допустимые real scalars Python/NumPy сохраняются.
- Добавлены positive/negative/boundary regression-тесты; формулы, пороги, ручные приоритеты, исходные WITS/LAS и Qt без изменений. Требуются три Windows Gate и проверка main после слияния.

## WITS-GASCTX-01 — проверка типов наблюдений (29.10.2026, PR-проверка)

- WITS gas-origin observation требует typed operation, bool/None для состояний насосов и долота, конечные неотрицательные числовые Total Gas и lag fraction без преобразования строк или Boolean.
- Недопустимое наблюдение отклоняется до изменения baseline. Допустимые Python/NumPy значения и отсутствие измерений сохраняются.
- Добавлены регрессии. Исходные LAS/WITS, геологические расчёты, пороги и ручные приоритеты не затронуты; необходимы три Windows Release Gate и post-merge main. Native Qt #544 открыт.

## WITS — атомарная установка ручных интервалов (29.10.2026)

Проекция проверяет тип каждого ручного интервала при создании и замене списка. Некорректный элемент отклоняется до изменения подтверждённого контекста и до обработки наблюдений, способной обновить автоматический фон. Регрессии проверяют отказ конструктора, сохранение прежних интервалов и baseline при отказе замены, а также последующую классификацию. Формулы и приоритеты сохранены. Qt #544 и полевая приёмка остаются открытыми.

## WITS-GASCTX-01 — проверка координаты при несовпадении оси (29.10.2026, PR-проверка)

- `contains` отклоняет некорректную координату MD/времени даже при запросе по другой оси; раньше такой запрос молча возвращал `False`.
- Для корректной координаты несовпадающая ось по-прежнему не даёт ручного совпадения. Добавлены data-only регрессии для обеих осей.
- Исходные LAS/WITS, формулы и приоритеты классификации не изменены. Нужны три Windows Release Gate; Qt #544 и полевая приёмка отдельно.

## WITS — текстовые метаданные ручного контекста (28.10.2026)

Ручной газовый контекст: interval_id и source требуют непустой текст, event_unit — непустой текст либо None. Некорректные типы отклоняются ValueError на входе вместо позднего сбоя при выборе интервала. Допустимый текст не преобразуется.

## WITS-GASCTX-01 — запрет неявной оси при поиске ручного газа (28.10.2026, PR-проверка)

- Поиск подтверждённых газовых интервалов требует `Wits0GasContextAxis`,
  не принимает текстовую `"depth"`/ `"elapsed_time"` или другие типы.
- Неверный тип оси отклоняется даже при отсутствии интервалов, чтобы не
  выдавать ошибочный автоматический газовый контекст за измерение.
- Правильные оси MD и прошедшего времени, сравнения интервалов,
  источники WITS/LAS и расчёты сохранены; добавлены data-only регрессии.
- Нативная проблема Qt #544 и полевые проверки остаются открытыми.

## WITS-GASCTX-01 — строгий поиск по координатам ручного газа (28.10.2026, PR-проверка)

- Запросы по MD/времени теперь принимают только конечные
  неотрицательные числовые скаляры Python/NumPy; Boolean, строки,
  complex, массивы и переполнения не преобразуются в координаты.
- Проверка выполняется даже без подтверждённых интервалов, чтобы
  недопустимый запрос не создавал ложную автоматическую интерпретацию.
- Корректные значения, выбор ручного события и приоритет классификации
  сохранены; исходные LAS/WITS, расчёты, UI и три обязательных CI gates
  не менялись. Добавлены data-only регрессии; Qt #544 отдельно.

## Qt #544 — диагностика второго native-сбоя планшета (28.10.2026, PR-проверка)

- Добавлен в ручной Windows replay тест открытия нормализованного газа
  на планшете — новый подтверждённый сценарий сбоя `0xC0000005`.
- В `mode=both` проверяется 4 отдельных сценария и их совместное
  выполнение; 5 повторений — максимум 25 дочерних запусков.
- Лимит одного запуска 210 секунд, суммарный максимум 87,5 минут
  при 120-минутном workflow. Любой timeout/крах остаётся отказом.
- Тесты и документация диагностики обновлены. Причина Qt #544
  пока не установлена; обязательный Release Gate не изменён,
  исходные LAS/ГТИ, геологические формулы и интерфейс не затронуты.

## WITS-GASCTX-01 — строгая проверка координат ручного события (28.10.2026, PR-проверка)

- Координаты start/end и необязательное event_value ручного газового
  интервала принимают только конечные числовые скаляры Python/NumPy.
- Исключено неявное приведение строк, Boolean, complex, массивов и
  недопустимых чисел к координате подтверждённого газового контекста.
- Допустимые исходные координаты, приоритеты газовых классов,
  WITS/LAS и расчёты не меняются. Добавлены регрессионные тесты;
  обязательный Release Gate не изменялся.

## WITS-GASCTX-01 — явное подтверждение ручного интервала (28.10.2026, PR-проверка)

- Ручной газовый интервал принимает `confirmed` только как Python `bool`.
  Строка `"false"` и другие truthy/небулевы значения больше не могут
  ошибочно переопределить автоматическую классификацию газа.
- `False` остаётся draft, `True` — подтверждённым оператором.
  Координаты, приоритеты классов, исходные WITS/LAS и расчёты не менялись.
- Добавлены регрессии на типы и выбор интервала; реальная полевая
  приёмка и причина Qt #544 остаются открытыми.

## WITS-CALC-01 — provenance исходных записей WITS0 (28.10.2026, PR-проверка)

- Derived formula `source-records` формируется только при
  каноническом четырёхзначном WITS0 ID, а не по произвольным первым
  двум цифрам повреждённого идентификатора.
- Для некорректного идентификатора фактические значения не меняются,
  неподтверждённый номер записи не добавляется в provenance.
- Добавлены регрессии на реальные и повреждённые ID, сохранность
  WITS и расчетных данных. CI, Qt и печать без изменений.

## WITS-CALC-01 — типизированная нормальная плотность для DEXPC (28.10.2026, PR-проверка)

- Конфигурация DEXPC больше не принимает текстовую или логическую
  «плотность» через неявное `float(...)`; проверяются конечность,
  положительность и скалярность Python/NumPy значения.
- Единица обязана быть непустой строкой; её физическая допустимость
  по-прежнему проверяется существующим UOM/QC без подстановки defaults.
- Добавлены граничные regression tests; формулы, WITS/LAS источники,
  интерфейс, обязательные Windows gates и печать не менялись.

## Qt #544 — воспроизведение сбоя при изменении масштаба дорожки (27.10.2026, PR-проверка)

- В ручной Windows Qt replay включён подтверждённый ранее аварийный
  тест смены масштаба дорожки; проверяется отдельно и совместно.
- Максимум 20 дочерних процессов × 270 с = 90 мин, резерв 30 мин
  до лимита ручного workflow; таймаут остаётся ошибкой.
- Актуализированы регрессионные тесты планирования, отчётности и бюджета.
  Обязательный Windows Release Gate, LAS, ГТИ и печать не менялись.
  Причина нативного падения Qt #544 не установлена.

## Qt #544 — атомарная запись промежуточных результатов (27.10.2026, PR-проверка)

- Файл `results.json` теперь заменяется атомарно после записи и `fsync`;
  прерывание записи не обрезает предыдущий корректный результат.
- При ошибке замены временный файл очищается, сама ошибка не скрывается.
- Добавлены два теста сохранения и отказа Windows replace; обязательный
  Release Gate, LAS и геологические расчёты не изменены.

## Qt #544 — корректное состояние промежуточного replay (27.10.2026, PR-проверка)

- Поле `all_passed` в промежуточном `results.json` теперь всегда `false`,
  пока не выполнены все запланированные дочерние тесты.
- Добавлены два регрессионных теста на частичное выполнение и аварийное
  прерывание диагностики. Три Windows Release Gate не изменялись.

## Qt #544 — ограничение времени ручной диагностики (27.10.2026, PR-проверка)

- Лимит одного дочернего Qt-прогона уменьшен с 600 до 360 с: при 15 запусках
  верхняя граница — 90 мин в пределах 120-минутного Windows workflow.
- Добавлен тест бюджета с резервом 30 мин для установки и артефактов.
- Ошибки и таймауты остаются ошибками; Release Gate не затронут.

## Qt #544 — отдельный ручной Windows replay (27.10.2026, PR-проверка)

- Добавлена ручная проверка изолированных и совместных запусков двух
  проблемных Qt-тестов с ограничением 1–5 повторов.
- По каждому запуску сохраняются журналы, коды завершения в hex,
  результаты timeout и машинно-читаемый JSON; ошибки завершают job.
- Доступны штатные версии среды и WER minidumps с коротким сроком хранения.
  Обязательные Release Gate не менялись; #544 остаётся открытым.

## Qt #544 — полный откат дорожек при ошибке построения (27.10.2026, PR-проверка)

- Применён единый путь `dispose_entries` для отката частично построенного
  планшета: каждая ранее созданная дорожка освобождается даже при ошибке
  удаления или settlement другой дорожки.
- Первоначальная ошибка построения сохраняется; ошибки отката
  диагностируются событием `tablet.track.rollback.failed`.
- Добавлены два теста аварийного отката без изменений LAS, ГТИ или печати.
  Native #544 остаётся открытым.

## Qt #544 — завершение DeferredDelete при ошибке очистки (27.10.2026, PR-проверка)

- При ошибке удаления дорожки вызов settlement больше не пропускается:
  ранее отложенный Qt DeferredDelete мог остаться незавершённым перед
  созданием очередного графика pyqtgraph.
- Ошибка самого settlement также сообщается через штатный `on_error`;
  остальные дорожки освобождаются по прежнему обратному порядку.
- Добавлены два теста на обработку исключений; коренная причина
  периодического `0xC0000005` в Qt #544 ещё не установлена.

## CI/Qt #544 — версии нативного окружения Windows (27.10.2026, PR-проверка)

- В артефакт Windows Quality добавлен `native-runtime.json` с версиями
  Python, Qt, PySide6, shiboken6, pyqtgraph и NumPy, параметрами ОС и SHA.
- Отчёт собирается отдельным процессом до тестов, не содержит путей и
  персональных данных; его ошибки не маскируются.
- Дополнены контракт CI и регрессионные тесты; #544 остаётся открытым.

## PRINT-STYLE-01 — направление заголовка при смене типа колонки (27.10.2026, PR-проверка)

- До ручного выбора ориентации новая колонка получает направление согласно
  типу: геологическая — снизу вверх, текстовая — горизонтально.
- После ручного выбора дальнейшая смена типа не перезаписывает направление.
- Добавлены RU/KK/EN Qt-тесты; LAS, стратиграфия, PDF и расчёты без изменений.
- Native Qt #544 и physical header acceptance остаются открытыми.

## PRINT-STYLE-01 — колонки Masterlog, направления и доступность настроек (26.10.2026, PR-проверка)

- Заводские узкие геологические дорожки получают направление названия снизу
  вверх, центр по вертикали; направление и пользовательский заголовок формы
  не перезаписываются при применении.
- Названия дорожек без кривых используют пустую синхронизированную зону
  параметров как общую высоту ячейки, с сохранением выравнивания глубины.
- В редакторе треков и параметров колонок доступна явная вертикальная
  прокрутка при коротком окне/масштабировании Windows.
- Runtime импорты PDF переведены с устаревающего `fitz` на `pymupdf`.
- Полный замер пользовательской печатной шапки и отдельный native Qt
  crash #544 остаются задачами приёмки. Ни один source LAS не изменён.

## PRINT-STYLE-01 — оптимальный масштаб Masterlog (26.10.2026, PR-проверка)

- Автоматическая плотность страниц выбрана по умолчанию в новых
  настройках экспорта и заводском Masterlog A4, включая прежние общие
  настройки с фиксированными 50 м (при отсутствии ручной настройки формы).
- В Auto скрыт неиспользуемый ручной интервал, при отключении Auto он
  снова доступен; параметры 100% и рулонной печати не подменяются.
- RU/KK/EN Qt и per-form persistence regression; защитный лимит 200
  страниц, источники и расчёты без изменений.

## INTERP-GEO-01 — идентификаторы исходных интервалов и проб (26.10.2026, PR-проверка)

- Корреляция газа с геологическими записями проверяет непустой текстовый
  source ID для литологии, шлама и стратиграфии до снимка. Некорректные
  значения не становятся фиктивными идентификаторами наблюдений.
- Добавлены проверки вне выбранной MD-глубины, кириллических ID,
  происхождения, покрытия и неизменности well/MD/C1; исходный LAS не меняется.
- Требуются три Windows Release Gate на точном PR HEAD и post-merge main;
  полевая приёмка и Qt #544 отдельно.

## INTERP-GEO-01 — типы идентификаторов литотипов (26.10.2026, PR-проверка)

- Интервальная корреляция газа и геологии отклоняет нетекстовые ID литотипов
  литологических интервалов и компонентов шлама до приведения `str(...)`
  и формирования снимка. Проверка охватывает записи вне выбранной глубины.
- Сохранены исходные текстовые коды, доли породы, traceable source IDs,
  расчёт покрытия, исходные MD/C1 и данные скважины; добавлены граничные
  и регрессионные тесты. Qt #544 и физическая приёмка отдельно.
- Merge только после всех трёх exact-HEAD Windows Release Gates и post-merge main.

## PRINT-STYLE-01 — переносы строк и табуляции Word (26.10.2026, PR-проверка)

- Для основного Word и polished титульного листа перевод строк (`CR/LF/CRLF`)
  теперь сериализуется Word-элементом `w:br`, табуляция — `w:tab`,
  остальной текст — `w:t xml:space=preserve`.
- Граничные и реальные DOCX-тесты защищают содержание RU/KK/EN,
  исходный отчёт, реквизиты, XML 1.0 фильтрацию, ориентацию страниц.
- До слияния требуются три успешные Windows gate на точном SHA;
  физическая печать остаётся отдельной приёмкой.

## PRINT-STYLE-01 — изоляция шести вариантов Word UI (26.10.2026, PR-проверка)

- После Windows 0xC0000005 во время последнего варианта UI-теста
  Word RU/KK/EN × portrait/landscape представлены шестью отдельными
  функциями вместо одной параметризованной. Сценарии и проверки сохранены.
- Windows native runner создаёт отдельный процесс для каждой функции;
  новый контракт проверяет полный набор шести селекторов.
- Блокирующие ошибки не маскируются, Qt #544 остаётся открытой;
  для merge необходимы три успешных exact-head Windows Gates.

## PRINT-STYLE-01 — целостность XML-текста Word (26.10.2026, PR-проверка)

- Фильтрация символов XML 1.0 вынесена в общую функцию для текста
  основного Word-отчёта, титульной части, колонтитула и XML-аудита.
  Недопустимые управляющие символы, Unicode surrogate и U+FFFE/U+FFFF
  удаляются только из экспортируемого XML, без изменения исходных записей.
- Сохраняются RU/KK/EN, спецсимволы Word/XML, emoji и ранее допустимое
  содержание отчётов; добавлены граничные тесты и проверка ZIP/XML Word.
- Требуются три Windows Gate на точном HEAD и зелёная main после merge;
  физическая приёмка печати отдельно.

## PRINT-STYLE-01 — Windows Qt/Office regression isolation (26.10.2026)

- Exposed PR #741 Word page orientation in the responsive export footer.
- After observed native 0xC0000005 in the mixed Windows test shard, both
  orientation/UI and generic Office regression functions run in fresh
  native test processes. Tests, checks and crash failures remain mandatory.
- Added a runner contract assertion. This is containment for CI, not
  evidence that underlying native Qt #544 has been repaired.

## PRINT-STYLE-01 — граничные ширины Word-таблиц (25.10.2026, PR-проверка)

## PRINT-STYLE-01 — книжная ориентация Word по умолчанию (25.10.2026, PR-проверка)

- Для газовых Word-отчётов A4 книжная ориентация установлена по умолчанию.
  Пользователь может явно выбрать альбомную в окне интерпретации.
- Титульная и остальные страницы теперь имеют одну выбранную ориентацию.
  В книжном режиме уменьшены ширины таблиц и общего колонтитула до
  9600 twips; численные расчёты и геологические исходники не меняются.
- Добавлена регрессия на RU/KK/EN, standard/ОПУС, DOCX XML и UI handoff.
  Выпуск требует трёх Windows Release jobs; физическая печать отдельно.


- Исправлено распределение положительных ширин колонок в экспорте УВ-отчёта:
  таблицы с резко различающимися весами не выходят за предел 14 000 twips.
  Word tblW, tblGrid и tcW имеют одинаковую сумму; исходные значения уже
  помещающихся таблиц не меняются. Невозможное количество колонок отклоняется.
- Добавлены граничные XML-регрессии. Геологические данные и формулы не изменены.
  Требуются Windows Release Gate и самостоятельная физическая приёмка.

## INTERP-GEO-01 — дополнительные поля стратиграфии (25.10.2026, PR-проверка)

- Необязательные поля `name` и `rank` требуют текстового значения или
  `None` при формировании фактического пересечения газа и стратиграфии.
  Повреждённые boolean, числа, списки, массивы и словари отклоняются
  явно вместо исключений при вызове `.strip()` или молчаливого пропуска.
- Проверяются даже записи за выбранным интервалом и с пустым кодом.
  Исходные геологические записи и MD/кривые неизменны; текстовые
  названия и ранги сохраняют прежнюю семантику.
- Регрессии включают сохранность существующих и новых PDF/паспортов
  при отказе на RU/KK/EN. Это software integrity, не полевая приёмка;
  Qt #544 остаётся открытой.

## INTERP-GEO-01 — исходные проценты кальциметрии (25.10.2026, на проверке)

- Корреляция и повторная проверка подписанного PDF отклоняют некорректные
  проценты кальцита, доломита и суммарной карбонатности до преобразования
  общим снимком. None и измеренный ноль остаются различными состояниями.
- Проверки долей шлама используют тот же валидатор; данные не изменяются.

## INTERP-GEO-01 — проверка процентного состава шлама (25.10.2026, на проверке)

- Для фактической корреляции с газовым интервалом отклоняются NaN/±Inf,
  отрицательные доли, значения выше 100 %, текст, boolean, массивы и
  отсутствующий процент компонента. Ранее некорректный компонент мог
  молча исчезнуть из геологического снимка или из измеренного покрытия.
- Сохраняются явные 0 и 100 %, числовые Python/NumPy скаляры и исходная
  неполная сумма компонентов без автоматической нормализации.
- Проверяются исходные MD/кривые и RU/KK/EN × новый/существующий PDF
  и паспорт при отказе. Исходные LAS/ГИС/ГТИ/ЛБА не изменяются;
  геологическая приёмка и Qt #544 остаются открытыми.

## INTERP-GEO-01 — проверка кода стратиграфии (25.10.2026, на проверке)

- Нетекстовые коды больше не преобразуются в фиктивные наблюдения через
  `str(...)`. Корреляция и подписанный экспорт требуют текстовый код.
- Пустые строки и обычные коды сохраняют прежнее поведение; исходные
  записи не изменяются. Qt #544 и полевая приёмка остаются открытыми.

## INTERP-GEO-01 — переполнение длины MD-интервала (25.10.2026, на проверке)

- Корреляция газа и расчёт непокрытых/атрибутивных интервалов явно отклоняют
  конечные MD-границы, разность которых не представима конечным float.
  Это исключает ложное нулевое измеренное покрытие при переполнении знаменателя.
- Регрессии: отказ для -1e308 / 1e308 без изменения исходных данных;
  корректное покрытие 0.5 для большого представимого диапазона.
- Исходные LAS/ГИС/ГТИ/ЛБА, MD/UOM и научная модель не изменены.
  Требуются три exact-head Windows Release gates и post-merge main;
  геологическая/физическая приёмка и Qt #544 остаются открытыми.

## INTERP-GEO-01 — тип границ запрашиваемого интервала MD (25.10.2026, на проверке)

- Для корреляции газа с литологией, шламом, ЛБА, кальциметрией и
  стратиграфией обе границы выбранного интервала должны быть конечными
  числовыми скалярами MD. Строки вида "1002.0", boolean, object/массив
  и отсутствие значения не преобразуются неявно в глубину.
- Проверены обе границы, допустимые NumPy/Python числовые скаляры,
  исходная привязка, кривые и покрытие. Формулы и source LAS/GIS/GTI/ЛБА
  не изменены; полевая приёмка и Qt #544 остаются открытыми.

## INTERP-GEO-01 — повреждённые MD-границы исходной геологии (25.10.2026, на проверке)

- При фактической корреляции газа с геологией NaN/±Inf, текстовые и
  логические границы интервалов литологии, шлама и стратиграфии теперь
  вызывают явный отказ вместо молчаливого исключения записи из покрытия.
- Подписанный PDF/паспорт не создаётся и не заменяется при повреждении
  исходной границы после выбора наблюдения; RU/KK/EN и новый/существующий
  файл проверяются регрессиями.
- Исходные LAS, MD, UOM, ГТИ/ЛБА, геологические записи и формулы не меняются.
  Геологическая и физическая приёмка отдельно; Qt #544 не закрыт.

## INTERP-GEO-01 — проверка всех координат MD при корреляции (25.10.2026, на проверке)

- Фактическое пересечение газа с геологическими наблюдениями отклоняет
  одномерную MD-ось с NaN/Inf, текстовыми/object значениями или неверной формой,
  вместо неявного пропуска некорректных строк и использования оставшихся min/max.
- Ранее выбранные наблюдения также повторно проверяются перед подписанным
  экспортом. Убывающий MD и повторения глубины сохраняются без сортировки.
- Добавлены data-only регрессии; LAS, GTI, ЛБА, вычислительные методики и
  операторские записи не меняются.

## INTERP-GIS-01 — ревизия оснований оси MD (25.10.2026, на проверке)

- Сессионная ГИС-калибровка дополнительно связана с mnemonic, типом,
  ролью, единицей, confidence и evidence выбранной оси MD.
- Изменение оснований оси при прежних байтах MD/ГИС и прежнем QC
  снимает допуск к использованию старой калибровки.
- GR/RHOB и RU/KK/EN modal-inventory регрессии подтверждают отказ
  без изменения исходных LAS, расчётных методик и параметров оператора.

## INTERP-GIS-01 — dtype исходных ГИС-отсчётов (24.10.2026, на проверке)

- Проверка целостности сессионной калибровки включает NumPy dtype и форму
  оси/кривой наряду с байтами, версией и идентичностью массива.
- GR и RHOB: изменение трактовки float64 на int64 при тех же байтах,
  sample count и QC не допускает использование прежней калибровки.
- Методики, исходные LAS и расчётные параметры не меняются.

## INTERP-GIS-01 — актуальность предварительного просмотра ГИС (24.10.2026, на проверке)

- После выхода из инвентаризации предварительное значение ГИС и его MD
  перечитываются по выбранной исходной строке даже без созданной калибровки.
- Изменение отсчёта/глубины обновляет просмотр; NULL, stale и удаление кривой
  показываются как недоступный источник, без устаревших значений.
- RU/KK/EN регрессии сохраняют введённые параметры и проверяют отсутствие
  фоновой калибровки, записи LAS и автоматического восстановления данных.


## INTERP-FUSION-01 — подборка архивных проверок (22.10.2026, на проверке)

- Добавлен bounded all-or-error просмотр 1–16 записей одного источника в порядке
  записанного UTC; одинаковое время не создаёт фиктивного порядка редакций.
- Read-only таблица RU/KK/EN и открытие подробностей без активации или мутаций
  проекта. При открытии записи source state перепроверяется.
- Подписанная история, авторизация утверждения и автоматическое применение
  отдельно не реализованы; прежние JSON schema/export/reader не меняются.


## INTERP-FUSION-01 — просмотр сохранённой JSON-проверки (22.10.2026, на проверке)

- Добавлен bounded strict reader schema v1 и отдельный неизменяемый архивный
  record, не являющийся active mapping.
- Read-only просмотр RU/KK/EN показывает provenance и состояние источника
  при чтении. Авторство/применимость не выводятся из совпадения fingerprints.
- Загрузка не меняет поля, review, проект и исходные данные. Импорт с применением,
  подтверждение геолога и история записей отдельно не реализованы.


## INTERP-FUSION-01 — JSON-запись сопоставления (22.10.2026, на проверке)

- Добавлен отдельный versioned JSON-файл review с автором, основанием, качеством,
  source/axis fingerprints и явным статусом без геологического утверждения.
- Кнопка доступна после успешной проверки; источник перепроверяется после
  выбора пути и перед атомарной публикацией. Отмена/ошибки не меняют проект.
- Проектная schema прежняя; импорт и автоматическое применение записи не добавлены.


## Qt CI — изоляция lithology/localization (22.10.2026, на проверке)

- После native 0xC0000005 в общем shard main39734481784 два Qt-файла переведены
  в существующие свежие процессы по функции; все тесты остаются обязательными.
- Добавлен контракт отсутствия этих файлов в общих shards и полного покрытия
  selectors. Production Qt-код, assertions и распространение ошибок не менялись.


## INTERP-FUSION-01 — окно сопоставления литологии (22.10.2026, на проверке)

- Добавлено read-only окно из меню «Расчёты» с явными источником, семейством,
  качеством, автором и основанием. RU/KK/EN, без геологических defaults.
- Изменения полей сбрасывают результат, смена источника очищает семейство/качество;
  устаревший source review отклоняется до обновления списка и нового выбора.
- Сервис #700 интегрирован; schema проекта, исходные данные и screening не меняются.


## INTERP-FUSION-01 — явный mapping источника (22.10.2026, на проверке)

- Добавлен session-local review фактического сохранённого литологического
  интервала с явным экспертным выбором семейства/качества и provenance review.
- Проверка актуальности источника, каталога и MD-оси повторяется при использовании.
- UI, сохранение проекта, исходные интервалы и правила screening не меняются.

## INTERP-FUSION-01 — литологическое покрытие MD (22.10.2026, на проверке)

- Добавлены явные LithologyObservation и data-only общий обзор литологии/
  evidence по фактическим MD-ячейкам с source IDs и локальными QC.
- Отсутствующая, сомнительная и противоречивая литология не подменяется
  выбранной породой; независимые испытания сохраняют прежний приоритет.
- Общий boundary sweep используется новым и прежним partition API. Raw LAS,
  project schema, UI и физические правила не меняются.

## INTERP-FUSION-01 — разбиение evidence по MD (21.10.2026, интегрировано #698)

- Добавлен data-only обзор фактических MD-ячеек с постоянным набором evidence,
  сохранением неизвестных промежутков и локальных QC/конфликтов испытаний.
- Признаки на непересекающихся глубинах не объединяются в общий кандидат;
  source IDs, существующие правила и одиночный API не меняются.
- Нет raw LAS correlation, UI, геологических defaults и подсчёта продуктивных
  пластов. Контракт описан синхронно в RU/KK/EN.

## INTERP-PETRO-01 — операторское окно отсчёта (21.10.2026, интегрировано #696)

- В меню расчётов добавлена RU/KK/EN проверка одного фактического отсчёта
  активного ГИС с явными параметрами и основанием применимости.
- UI использует существующие source/calibration API, показывает исходное
  значение и необрезанный результат/QC, сбрасывает результат при правке формы.
- Проект, raw LAS, derived-кривые и dirty/history не изменяются.

## INTERP-PETRO-01 — явный профиль и фактический отсчёт (21.10.2026, интегрировано #695)

- Добавлены session-local калибровка IGR/density с явными параметрами,
  основанием применимости, reviewer/tool ID и MD-областью и расчёт одной строки.
- Устаревший source review, версия кривой, заменённые массивы и изменённая MD
  блокируют расчёт. NaN/вне области/некорректный индекс не подменяются.
- Существующие scalar-формулы и raw quality сохраняются; UI, persistence,
  исходные LAS, batch и флюидные выводы не меняются.

## INTERP-GIS-01 — вход reference-метода перед калибровкой (21.10.2026, интегрировано #694)

- Добавлен data-only review явного выбора кривой для IGR/API и
  density porosity/g/cm3 с повторной инвентаризацией и причинами отказа.
- Совместимость quantity class не заменяет проверку конкретной шкалы;
  исходные массивы, LAS и проект не изменяются, расчёты не запускаются.
- Приёмка включает реальные LAS 1.2/2.0 с неизвестным K/M3 без догадок
  о единицах и синхронное описание контракта RU/KK/EN.

## INTERP-OUTPUT-01 — доработка Excel handoff (21.10.2026, интегрировано #693)

- Историческая ветка #662 обновлена актуальной main: сохранены последующие
  PDF/print/geology проверки и все Qt-сценарии, исходный Excel workflow уже
  интегрирован через #663.
- Ключ актуальности сравнения теперь включает версии/состояния кривых и
  идентичность массивов кривых/оси. Изменение источника без замены Dataset
  сбрасывает устаревший snapshot; хеширование больших LAS-массивов не требуется.
- Добавлена проверка реального XLSX: изменение версии кривой на стадии
  сохранения отменяет экспорт и сохраняет существующий файл побайтно.

## INTERP-OUTPUT-01 — история зависимого draft #662

- Следующий **отдельный** и зависимый от Word UI-handoff (#661) инкремент: в читаемый Excel передаётся только явно рассчитанный и проверенный операторский `MethodComparisonInterval v1`, используя `_method_comparisons_for_export` и ранее реализованный `export_readable_hydrocarbon_interpretation_xlsx(..., method_comparisons=())`. Повторные газовые расчёты не выполняются.
- При отсутствии выбранного сравнения вызов экспортёра остаётся с исходным набором keyword-аргументов и прежним паспортом/оформлением. Устаревший dataset/report/threshold сбрасывает snapshot и не добавляет лист сравнения.
- Тесты на живом Qt-окне создают настоящий RU/KK/EN Excel и проверяют равенство локализованных колонок/строк общей проекции, скрытые reason_code и reason_version; дополнительно проверяется старый API и отказ от протухших данных.
- Исторический draft #662 закрыт без merge; его рабочая реализация интегрирована
  через #663. Доработка этой ветки описана выше. Source LAS и формулы не меняются.

## INTERP-GIS-01 — инвентаризация источников (21.10.2026, на проверке)

- Добавлен read-only snapshot сохранённых семантики/UOM, MD-оси, provenance,
  версии и фактических конечных отсчётов кривых GIS; неоднозначности не скрываются.
- Реальные LAS 1.2/2.0 и WRAP=YES проверяют неизменность source bytes/массивов,
  неизвестные единицы остаются неизвестными. Расчёты, UI и fusion не подключены.



## DATALOG-SHOW-02 — редактор независимых нефтепроявлений, v38 (PR #689, на проверке, 20.10.2026)

- Независимый `OilShowObservation`, QC, раздельные наблюдения DataLog
  UV−/UV+, покрытие/цвет/яркость/распределение/скорость/примечание.
- Общий редактор и специализированный Sample Analysis используют
  общий виджет RU/KK/EN, сохраняют только заполненные методы.
- Исправлено восстановление enum качества из строковых данных Qt;
  выбранный QC сохраняется на RU/KK/EN, неизвестные коды отклоняются.
- Project JSON v38 с защитой от испорченных/дублирующихся данных
  и повторным открытием v37 без подмены старой ЛБА Флоровской.
- Тесты проектного round-trip, UI, контроллера и шкалы.
  Пока не определяет нефть/газ/воду и не подключает GIS/GTI fusion.


## INTERP-FUSION-01 — первичный data-only GIS+GTI+литология (на проверке, 20.10.2026)

- Добавлена чистая `review_gis_gti_interval` для проверенных MD-интервальных признаков
  ГИС (эффективная пористость, трещины, ЯМК, калиброванная Sw, gas-effect),
  ГТИ, ЛБА и результатов испытаний нефти/газа/воды. Однозначные источники,
  QC, ось MD и параметры GIS-калибровки обязательны; подозрительные
  измерения не влияют на вывод.
- Плотные аргиллиты, глины, соль, сульфатные, вулканогенные и углистые
  породы вызывают независимую проверку ёмкости и трещиноватости,
  но не отбрасываются навсегда. Высокое сопротивление плотной породы
  не является доказательством нефти; газ ГТИ или ЛБА без ёмкости
  не подтверждают продуктивный коллектор.
- Фазовая категория различает только проверенные результаты испытаний
  и явно названные предварительные ГИС+ГТИ признаки. `Sw` не различает
  нефть/газ; разнофазные испытания вызывают обзор, а не автоматическое
  определение контакта/пластового дебита.
- Регрессии для условного «газ без коллектора», трещинных вулканитов,
  водяных испытаний, конфликтующих моделей, QC и раздельных осей.
  Руководства `NORMALIZED_GAS_INTERPRETATION.md` обновлены в RU/KK/EN.
  Реальные LAS, UI, выделение числа/толщины пластов и полевая калибровка
  ещё **не подключены**; не считать feature завершённой до тестов и merge.


## DATALOG-SHOW-01 — контроль полноты DataLog/MOL (на проверке, 20.10.2026)

- Проведён аудит операторского `Нефтепроявления_оценки.xls` и
  опубликованного DATALOG Hydrocarbon Evaluation and Interpretation v2.
  Установлены раздельные методы stain UV−, DIF UV+, cut UV−/UV+,
  residue UV−/UV+, odour и капиллярная ЛБА Флоровской.
- Новый `datalog_oil_show_evidence.py` только **читает** существующие
  `CuttingsSample`; показывает сохранённые наблюдения, отсутствующие
  методы/поля и риски загрязнения, без фазового диагноза.
- Ключевое ограничение: legacy поля cut/residue в проекте не разделяют
  оба режима освещения; новые значения не выдумываются. Полная
  миграция схемы, редактор, LAS/UI/PDF и ГИС-фьюжн — в backlog.
- Безопасность документации: ацетон смешивается с водой;
  запах H₂S не использовать как подтверждение; QFT2 требует
  действительного прибора и калибровки. Справочник и краткие
  инструкции RU/KK/EN добавлены, реплики исходного XLS нет.


## SEC-PILLOW-13 — устранение уязвимостей Pillow (21.10.2026, на проверке)

Quality job больше не переустанавливает Pillow 12.3.0 поверх хешированного
runtime lock: все jobs используют проверяемую версию из lock. Регрессия запрещает
повторное закрепление runtime-зависимостей в установке инструментов CI.

В обязательном post-merge `main` security gate #39552423129 обнаружены **8 подтверждённых уязвимостей Pillow 12.3.0**. Аудитор указывает исправление в версии 13.0.0. Отдельная security-ветка обновляет `pyproject.toml` и хешированный `requirements/release.lock`: Windows CPython 3.11 x64 wheel имеет официальный SHA-256 `d7710eb676e9bb68965cb045be0d333b4c0d7f9dfbaa7fbf121385b1588683d3`, сверенный по PyPI. Шифрованный lock/встроенные тесты и аудит **не отключаются**.

Pillow 13 удаляет поддержку Python 3.10 (приложение требует Python >=3.11); выпуск содержит несовместимые изменения обработки отдельных форматов, поэтому обязательны full Windows quality, GUI/HiDPI/PDF и security gate на точном HEAD. До этих проверок безопасность main **не восстановлена**. Ссылки:
[PyPI Pillow 13.0.0](https://pypi.org/project/pillow/13.0.0/),
[Pillow 13.0.0 release notes](https://pillow.readthedocs.io/en/latest/releasenotes/13.0.0.html).


## Уточнение полуколичественного балла ЛБА (PR #685, на проверке, 20.10.2026)

- При сверке с табл. 4.2 пособия ТПУ исправлена избыточная трактовка
  «остаточное кольцо, не интенсивность». Баллы 1–5 характеризуют
  **УФ-люминесцирующий отпечаток капиллярной вытяжки** после испарения
  растворителя: морфологию пятна и визуальное свечение.
- Подписи и регрессии RU/KK/EN приведены к полевой шкале по фотографии
  оператора. Историческое поле `lba_intensity` и значения LAS/проекта
  остаются без изменений. Не определяет количественную насыщенность пласта.
- ГОСТ Р 53375-2016 допускает термин «интенсивность свечения 0–5 баллов»,
  а Чекалин и соавт. (1993) описывают региональную 15-балльную схему —
  без указания метода переносить такие баллы в профиль 1–5 нельзя.

## Экспертные сочетания ЛБА (data-only) — на проверке (20.10.2026)

- PR #685: отдельная чистая функция `screen_lba_operator_pattern` по
  шести полевым сочетаниям кольцо/цвет/группа (1-БГ-ЛБ, 2-БГ-ЛБ,
  2/3-БЖ-МБ, 3-ГЖ-МБ, 3-ОЖ-МСБ), предупреждения о реагентах, углях,
  органике, контрольном фоне и лаге. Результат не подтверждает
  фазовый состав или нефтенасыщенность и не применяется автоматически
  в отчётах/ГИС. Независимые регрессии и инструкции RU/KK/EN.
- Полевое обоснование вероятностей и ввод в рабочие Gas Ratio/Pixler/
  ОПУС и ГИС остаются открытой задачей.

## INTERP-GEO / ЛБА по эталону Флоровской — на проверке (20.10.2026)

- PR #683 интегрировал read-only учёт измеренного MD-покрытия отдельных
  полей ЛБА и кальциметрии; post-merge main gate проверяется отдельно.
- PR #685 (на проверке): классификация группы/цвета, оценка 1–5 по форме
  **УФ-люминесцирующего пятна капиллярной вытяжки** — по морфологии и наблюдаемому свечению. Не является абсолютным измерением яркости. Исторический сериализованный `lba_intensity` сохранён; словарь
  и выводы RU/KK/EN исправлены вместе с практическими инструкциями в
  `LATE_ANALYSIS_UPDATE.md` и `NORMALIZED_GAS_INTERPRETATION.md`.
- PR #684 (на проверке): методические источники Флоровской, Pixler/Haworth и ГИС;
  PR #686 (на проверке): базовые data-only IGR, плотностная пористость, Archie.
  Эти методы ещё не означают готовую автоматическую интерпретацию ГИС + ГТИ.


## INTERP-GEO-01 — покрытие по измеряемому полю (на проверке, 2026-10-20)

- В неизменяемый GasGeologyIntervalEvidence добавлен read-only расчёт `attribute_coverage(kind, attribute)`. Доля покрытой глубины рассчитывается по объединению фактических интервалов, в которых записано именно это поле; пересекающиеся пробы не суммируются повторно.
- Частично заполненная кальциметрия больше не позволяет потребителям API принимать покрытие `calcite_percent` за покрытие `dolomite_percent` или `total_carbonate_percent`. Аналогично отдельные признаки ЛБА не наследуют наличие соседнего признака.
- Измеренное значение 0 сохраняется как наблюдение, отсутствие записи остаётся отсутствием данных. Существующее общее `coverage(kind)` и экспорты не меняются.
- Добавлены регрессионные тесты на нулевое измерение, отсутствующие поля, пересечения проб, source immutability и проверку допустимой MD-оси. Результаты полного Windows gate должны подтверждаться отдельно.

## CI/Qt — изоляция приёмки языка табличных экспортов (на проверке, 2026-10-20)

- В #682 run 39321437752 диагностирован native access violation 0xC0000005 при повторном открытии MainWindow в pyqtgraph ViewBoxMenu после общих tablet/dialog tests. Assertions координатного контракта не падали; UI/PDF и security gates успешны.
- Локальный replay точного 58-file shard воспроизвёл тот же 0xC0000005 на EN/RU reopen. Модуль отдельно прошёл 8 cases, ограниченная проверка шести свежих процессов прошла 18 language cases, регрессии runner — 21 passed.
- Модуль языка табличных экспортов переведён в существующие single-function native batches. Сохраняются три пары UI/output language, шесть реальных выходов, повторное открытие и все assertions. Добавлена проверка полного расписания и исключения из regular shards; ошибки дочернего процесса не подавляются.
- Production lifecycle, расчёты и исходные данные не меняются. Это исправление границы тестового процесса, а не заявление о закрытии общего native issue #544. Успех предыдущего HEAD не переносится на новый; полный gate обязателен.

## INTERP-PETRO-01 — reference-расчёты ГИС (PR #686, на проверке, 2026-10-20)

- В открытом PR #686 добавлен **только data-only** модуль `petrophysical_reference_models.py`: IGR с локальными GRclean/GRshale, плотностная пористость с заданными плотностями и Archie Sw с явными a/Rw/m/n/Rt/φ. Версии методов, raw-значение, исходные параметры и QC доступны вызывающему коду; результат не ограничивается искусственно диапазоном 0–1.
- Регрессионные тесты проверяют контрольные формулы, NaN/Inf, неверные параметры, выход за физические границы и неизменяемость результата. Мнемоники/UOM и MD-ось вызывающий код должен проверить самостоятельно; подключения к UI, LAS, расчётному pipeline или вывода нефтенасыщенного пласта **нет**. Полевой/петрофизический методический gate не закрыт.
- Документация и RU/KK/EN руководство добавлены в тот же PR. Предыдущий зелёный CI относится к старому HEAD: новый точный HEAD требует полного документационного и трёх Windows gates. До merge это не внедрение в `main`.

## INTERP-GEO-01 / CHART-01 — проверенная координата геологических наблюдений (на проверке, 2026-10-20)

- Таблицы и графики используют общий допуск сохранённых проб: явная MD-ось в метрах. TVD/TVDSS, время, футы и неизвестные единицы не получают автоматического наложения MD-геологии; числовое совпадение глубин не считается подтверждённой привязкой.
- Session-built immutable snapshot хранит ID dataset и оси; PNG preview и общий PDF/print renderer проверяют их повторно. Снимок чужого набора/оси исключается. Старые caller-built снимки без ID совместимы на подтверждённой MD в метрах; сериализуемая схема проекта не меняется.
- Скорректированная ось известных lag-выходов не наследует исходную привязку автоматически. Явно сохранённая исходная ось распознаётся по metadata существующего lag-controller и остаётся доступной. Формулы лага/газа и исходные массивы не меняются, пересчёт TVD/lag не добавлен.
- Прямые PDF и оба Excel API с переданным dataset используют тот же допуск для выбранных MD-наблюдений и отказывают до создания каталога/перезаписи существующего файла. API без dataset сохраняют прежний контракт уже подготовленного снимка.
- Реальные PNG/PDF RU/KK/EN проверяют MD, TVD/TVDSS, время, футы/неизвестную единицу, чужой dataset/ось и lag; отдельно проверяется реальная lag-проекция SOURCE/CORRECTED. Auto исключает неподходящую геологию вместе с легендой; существующее поведение Show сохраняется.

## INTERP-CHART-01 — полные фактические ЛБА-панели и положительное пересечение проб (на проверке, 2026-10-19)

- Общий отбор проб используется в Auto/Show дорожках, геологической легенде и painter страниц. Проба, только касающаяся верхней/нижней границы, больше не включает пустую Auto-дорожку и лишний символ легенды. Пробы с положительным пересечением, включая пересечение границы страниц, сохранены.
- Нулевая длина, перевёрнутые и нечисловые/бесконечные границы не считаются видимым наблюдением. Show сохраняет колонку и существующую локализованную подпись отсутствия данных; Hide и глобальная композиция многостраничного отчёта сохранены. Исходные пробы и схема проекта не меняются.
- Проверяются RU/KK/EN, обе границы диапазона, Auto/Show, согласованность легенды и payload painter, реальный PNG preview и многостраничный PDF. Два font-layout теста теперь явно запрашивают QApplication вместо зависимости от порядка соседних тестов.

- Расширен тот же пакет #681: все шесть дополнительных признаков ЛБА сохраняются в immutable снимке графиков. Общее правило наличия наблюдений используется в snapshot, Auto/Show, легенде, painter и списке полей интервальной корреляции; исчезновение пробы только с запахом/пятном/вытяжкой/остатком устранено.
- При отсутствии группы, типа и интенсивности используется существующее нейтральное неизвестное обозначение; тип/интенсивность ЛБА не вычисляются из текста. None, пустые и пробельные строки остаются отсутствием наблюдения, числовой ноль сохраняется. Старые positional-конструкторы FrozenCuttingsSample совместимы, схема проекта не меняется.

## INTERP-GEO-01 — явные интервалы без наблюдений (на проверке, 2026-10-19)

- Таблица покрытия показывает реальные непокрытые MD-интервалы для литологии, шлама, ЛБА, кальциметрии и стратиграфии. Пустые участки вычисляются как дополнение объединения сохранённых пересечений; перекрытия и соприкасающиеся записи не создают ложных пробелов.
- При отсутствии данных непокрыт весь газовый интервал, при полном покрытии выводится отдельная RU/KK/EN подпись. Это доступность наблюдений, а не отрицательный анализ или интерпретация флюида. Исходные записи, массивы, схема проекта и подтверждения форматов сохранены.
- HTML/PDF/Word/Excel/print используют одну проекцию с дополнительной колонкой; Word-таблица имеет три ширины колонок. Проверяются границы, union/gap conservation, независимость типов, недопустимые границы/единицы и реальная RU/KK/EN межформатная приёмка.

## INTERP-GEO-01 — полные сохранённые признаки ЛБА (на проверке, 2026-10-19)

- Корреляция газовых интервалов теперь учитывает сохранённые скорость/цвет вытяжки, тип/цвет остатка, запах и пятно. Ранее эти поля были в исходном снимке скважины, но пропускались при формировании интервалов наблюдений; проба только с такими полями ошибочно считалась отсутствием ЛБА.
- Показатели входят в общую immutable проекцию HTML/PDF/Word/Excel/print с RU/KK/EN названиями. Значения не интерпретируются как флюид или продуктивность; пустые строки не становятся наблюдениями. Изменение любого признака делает прежний выбор неактуальным.
- Проверяются каждое независимое поле, None/пустые/пробельные значения, покрытие/ID, запрет устаревшего подтверждения, реальная пятиформатная RU/KK/EN приёмка и сохранность существующего Excel при изменении ЛБА во время экспорта. Схемы проекта и исходные данные не меняются.

## INTERP-I18N-01 — общие названия геологических показателей (на проверке, 2026-10-19)

- HTML, PDF, Word, Excel и системная печать используют RU/KK/EN названия полей ЛБА, литологии, шлама, кальциметрии и стратиграфии вместо технических ключей. Для измеренных долей явно указаны проценты; коды ЛБА не выдаются за проценты.
- Значения, ID литотипов и источников, пользовательские описания и неизвестные поля сохраняются без перевода. Нулевое измерение остаётся нулём, отсутствие анализа — отсутствием. Формулы, схемы проекта и подтверждение включения в отчёт не менялись.
- Приёмка проверяет общий снимок на RU/KK/EN в реальных HTML/PDF/Word/Excel/print, сохранность исходных массивов, экранирование и неизвестные атрибуты.

## INTERP-GEO-01 — законченная системная печать MD-наблюдений (на проверке, 2026-10-19)

- В диалоге газ/геология доступно отдельное подтверждение наблюдений для системной печати на RU/KK/EN; выбор PDF/Word/Excel не включает их автоматически в печать. Изменения кандидата, настроек и refresh отзывают выбор.
- Production print формирует временный PDF с выбранным immutable snapshot только после проверки текущих источников и геологии. После диалога драйвера и непосредственно перед первой страницей актуальность проверяется снова. В процессе передачи смена источника/настроек останавливает оставшиеся страницы. Уже переданные Windows страницы отозвать нельзя; используется существующее сообщение об остановке. Наблюдения фиксируются для одного задания, полная геологическая корреляция не повторяется на каждой странице.
- Проверяются реальные временные PDF RU/KK/EN, ID источников, независимость подтверждений, stale данные в реквизитах/layout/driver и queued callbacks, отмена драйвера/очистка временных файлов, остановка после первой страницы. Общая сквозная матрица дополнена системной печатью наряду с HTML/PDF/Word/Excel. Реальный физический принтер не задействован в автоматической приёмке.
- Общий выбор формата использует явный pdf/word/excel/print вместо сочетания логических флагов; исходные данные и формулы не меняются.

## CI/Qt — удержание корневых окон до выхода тестового процесса (на проверке, 2026-10-19)

- Диагностировано native-падение main CI39180284242 после четырёх успешных Word tests. Локальный stress воспроизвёл heap corruption в принудительном GC на этапе pytest_unconfigure.
- Test harness удерживает Python-обёртки оставшихся корневых Qt-окон только в pytest_sessionfinish, после последнего теста и до выхода изолированного процесса. Очистка между тестами не меняется; новые удерживаемые окна не переносятся в следующий тест. Раньше hide() не обеспечивал владение, и финальный Python GC мог разрушить ещё живой Qt-граф.
- Добавлена поведенческая регрессия с удалением ссылки вызывающего кода и явным gc.collect(). После исправления исходный selector прошёл 12 свежих процессов / 48 cases. Assertions, коды native-ошибок, GC и обязательные gates сохранены. Production-код не менялся; общее закрытие #544 не заявляется.

## INTERP-GEO-01 — полный операторский Excel workflow и межформатная приёмка (на проверке, 2026-10-19)

- В диалоге газ/геология добавлено отдельное RU/KK/EN подтверждение для Excel. PDF/Word/Excel выбираются независимо; просмотр, смена кандидата, настроек и refresh не подтверждают новый состав отчёта.
- Production Excel фиксирует выбранный immutable MD snapshot до выбора файла; проверяет source/well/report и текущие наблюдения после диалога, при обновлениях прогресса и на этапе 95% перед сохранением. Устаревшие/отозванные наблюдения отменяют экспорт без перезаписи существующего XLSX.
- Сквозная приёмка реальных UI-экспортов RU/KK/EN проверяет один snapshot в HTML/PDF/Word/Excel, ID источников и общую проекцию, сохранность исходных массивов. Отдельно проверяются независимость подтверждений, переключения и изменения геологии/threshold/языка/dataset в file dialog/15%/95%, а также отказ на слишком длинной пробе без обрезания.
- Это один законченный пользовательский инкремент поверх #674; поддержка TVD/GIS/lag, физическая печать и полевая геологическая приёмка не объявляются завершёнными.

## INTERP-GEO-01 — опциональные MD-наблюдения в Excel API (на проверке, 2026-10-19)

- Оба публичных XLSX API принимают явно переданный `geology_evidence`; отдельный локализованный лист появляется только при непустом выборе. Содержимое существующих листов сохраняется.
- Используется общая HTML/Word проекция: ID источников, границы источника и пересечения, покрытие и сохранённые показатели. Нет новых геологических расчётов. Перед подготовкой файла проверяются source/candidate, дубликаты, текущая ось dataset (MD в метрах) и число строк нового листа; строки защищены существующим spreadsheet-safety helper.
- Исправления ревью #674: до создания каталога/файла проверяется предел 32 767 символов каждой сохраняемой ячейки с учётом защитного апострофа. Слишком длинное наблюдение вызывает отказ без обрезания и без перезаписи существующего файла. Составной лист геологии не имеет общего автофильтра: заголовки и наблюдения нескольких интервалов нельзя случайно отсортировать вместе; фильтры остальных листов сохранены.
- Регрессии RU/KK/EN для обоих API, сохранность существующих листов и исходных массивов, отказ при чужом источнике/оси/кандидате, duplicate/row-limit и формульные префиксы. Это API-slice; session-проверка текущей геологии и отдельное подтверждение в Excel UI остаются следующим шагом.

## INTERP-GEO-01 — подтверждение геологических наблюдений для Word в UI (на проверке, 2026-10-19)

- Диалог сопоставления газа с геологией получил отдельное действие включения наблюдений в Word на RU/KK/EN. Просмотр и подтверждение PDF не включают геологию в Word. Смена кандидата, настроек или перерасчёт отзывают подтверждение.
- Production polished Word экспорт фиксирует выбор до модальных окон и проверяет report/well/dataset, настройки и текущие геологические наблюдения после диалогов и запуска прогресса. При изменениях экспорт отменяется до записи; существующий файл сохраняется.
- Регрессии: реальные DOCX RU/KK/EN, opt-out, независимость PDF, смена кандидата, refresh, изменённая проба/язык/dataset и queued threshold. Native Qt функции изолированы согласно существующему runner (#544); это не устранение native lifecycle причины.

## INTERP-GEO-01 — опциональные MD-наблюдения в Word API (на проверке, 2026-10-19)

- Базовый и polished DOCX API принимают явно переданный `geology_evidence`; до подготовки файла проверяются dataset/MD axis/кандидат и дубликаты. Обычный экспорт сохраняет прежний вызов.
- HTML/PDF и Word используют одну immutable локализованную проекцию таблиц с ID источников, фактическими границами, покрытием и сохранёнными показателями. Нет новых расчётов и изменений исходных данных.
- Это API-slice: проверка текущей геологии по session, отдельное подтверждение в UI Word, XLSX и полевая приёмка остаются последующими задачами.

## INTERP-GEO-01 — подтверждённые оператором MD-данные геологии в production signed PDF (на проверке, 2026-10-19)

- После data service #667, read-only RU/KK/EN HTML #668, действия просмотра оператора #669 и verified signed-PDF API #670 (`e0855ae6`) добавлено отдельное действие в диалоге газ/геология — **«Включить выбранные наблюдения в PDF»**. Простое открытие окна, просмотр и переключение газовых интервалов не подтверждают состав будущего PDF. Подтверждён только один выбранный интервал; смена выбора отменяет подтверждение.
- В production `InterpretationReportWorkspace._export_pdf` начальное согласие оператора фиксируется **до** окон реквизитов/композиции/файла и передаётся в signed PDF через существующий `geology_evidence` API только после повторной проверки well/dataset/MD axis/газового кандидата/порогов/языка и фактических измерений шлама/ЛБА/кальциметрии. Если источник или наблюдения изменены во время работы диалогов, PDF не записывается. При отсутствии подтверждения используется старый вызов без новых keyword-аргументов.
- Полученный PDF и sidecar Report Passport подписываются одной транзакцией. Ни исходный LAS, ни стандартные/ОПУС формулы, ни вычисление фазы флюида, ни содержание геологических проб этим slice не редактируются. Появление сохранённых наблюдений в PDF **не является геологическим заключением о продуктивности**.
- Изолированные native Qt acceptance: реальные PDF RU/KK/EN, подписанный Passport, opt-out, смена кандидата, устаревшая геология между окнами, queued изменение threshold, сброс после нового расчёта. Физический принтер и полноценная полевая геологическая приёмка остаются отдельно. Известная native Qt lifecycle issue #544 не считается устранённой.

## INTERP-GEO-01 — opt-in измеренные наблюдения в подписанном PDF (на проверке, 2026-10-18)

- После интеграции operator UI #669 (`1e5c6186`) отдельным software slice существующий HTML/PDF renderer принимает только **явно переданный** `GasGeologyIntervalEvidence` по текущему кандидатному газовому интервалу. Без параметра `geology_evidence` прежние сигнатуры вызовов HTML/PDF сохраняются, блок шлама/ЛБА/кальциметрии не появляется.
- Новый `verified_report_geology_evidence` проверяет принадлежность выбранного snapshot текущему отчёту, dataset, идентификатору MD-оси и существующему газовому кандидату. **Signed PDF boundary** дополнительно `verified_session_geology_evidence` повторно запрашивает сохранённые геологические наблюдения выбранной скважины; любое изменение sample ID, содержания, интервала, оси, well или отчёта вызывает fail-closed отказ **до создания PDF и паспорта**.
- Отдельный `render.options.measured_geology_intervals` в Report Passport появляется только при включении снимка; PDF с данным блоком и sidecar подписываются обычной атомарной транзакцией. Численные газовые формулы, шламы, исходный LAS, профили ОПУС и расчёт продуктивности не модифицируются.
- Реальные RU/KK/EN signed PDF проверки, отсутствие секции без явного выбора, stale source, нулевое измерение против отсутствующего анализа. **UI PDF-handoff** — следующий независимый slice, вместе с проверками Qt событий; Word/Excel/физический принтер/геологический field signoff остаются отдельно.

## INTERP-GEO-01 — просмотр геологических пересечений по выбору оператора (на проверке, 2026-10-18)

- После integration data service [#667](https://github.com/07Rinat07/GEOLOG_GASRATIO_Pixler/pull/667) и отдельного read-only HTML RU/KK/EN [#668](https://github.com/07Rinat07/GEOLOG_GASRATIO_Pixler/pull/668), в production `InterpretationReportWorkspace` добавлена **явная команда** «Сопоставить газ с геологией…». Обычные расчёты/refresh/экспорт без команды не создают геологической корреляции и не меняют исходные LAS.
- По команде актуализируется отчёт, а оператор выбирает кандидатный газовый интервал в выпадающем списке. Для выбранного интервала отображаются реальные MD-пересечения, ID исходных проб, интервалы, фактически сохранённые наблюдения и покрытие по литологии, шламу, ЛБА, кальциметрии и стратиграфии. Подтверждённые нулевые измерения остаются нулём; отсутствие пробы обозначается отсутствием данных, не отрицательным результатом.
- Окно привязано к точным well/dataset/depth-axis/report/threshold/LOD/output-language и digest геологических записей. При расчёте заново, изменении входа, языка или редакции геологии окно аннулируется. Без выбранного кандидата и при неподходящей оси MD/TVD/time никаких ложных сопоставлений не создаётся.
- Отдельные native Qt acceptance проверки RU/KK/EN и смены интервалов/входов/снимка; известная проблема native Qt lifecycle #544 остаётся открытой. Вопросы физической печати, геологического утверждения и добавления этой аналитики в Word/PDF/Excel выносятся в отдельные slices.

## INTERP-OUTPUT-01 — ограниченная сквозная матрица семантики HTML/PDF/Word/Excel (на проверке, 2026-10-18)

- После интеграции print UI #665 (`fe98e68e`, три Windows Release Gates успешно на точном PR HEAD) отдельный acceptance slice проверяет **одну и ту же** неизменённую пару standard/ОПУС одновременно в реальном HTML, подписанном PDF + Report Passport, polished DOCX и readable XLSX. Это проверка renderer parity, а не новый расчёт или изменение пользовательских форм.
- Для RU/KK/EN сравниваются канонические пять значений по строке общего локализованного источника (интервалы, результат, объяснение, измеренные основания) в HTML, Word и Excel; PDF проверяется по видимому тексту с учётом переносов. Для XLSX дополнительно проверяются скрытые `reason_code` и `reason_schema_version`, а для PDF+Passport — подпись наличия одного comparison snapshot. Подлинный dataset и расчётный report не изменяются.
- Отдельная регрессия без явного snapshot требует полного отсутствия comparison-раздела в HTML/DOCX/PDF и отдельного листа в Excel, а также отсутствия флага в PDF Passport.
- System print уже проверен отдельным Qt→temporary PDF→spool mock в #665; реальная печать, полная ширина UI-матрицы, внутренние редактируемые заключения и геологическая приёмка остаются за отдельными gates; native Qt lifecycle #544 не закрывается.

## INTERP-GEO-01 — подтверждённые MD-пересечения газа и геологии (data-only, на проверке, 2026-10-18)

- Первый независимый P0-срез геологической корреляции строит immutable записи **строго измеренных** пересечений заданного газового интервала с существующими интервалами литологии, шламовых проб, признаков ЛБА, кальциметрии и стратиграфии из выбранной скважины. Каждая запись хранит вид наблюдения, неизменяемый исходный source ID, фактические границы пробы, границы перекрытия, долю перекрытия и сохранённые значения.
- На каждый вид наблюдения возвращается объединённая доля **фактически покрытой** глубины, исключая двойной счёт перекрывающихся проб и контакт без мощности. Отдельно фиксируются отсутствующие типы: «нет анализа» не превращается в 0 или отрицательную реакцию; измеренное нулевое содержание кальцита сохраняется как число 0, а не пропуск. Не вычисляются отсутствующий общий карбонат, УВ-фаза, пористость или продуктивность.
- Без явно активной **MD оси в метрах** корреляция запрещена (TVD/TVDSS, время, футы без утверждённого преобразования); диапазон газового интервала проверяется на соответствие наблюдаемой MD оси. Данные скважины фиксируются через существующий геологический snapshot и дополнительно сохраняется ID глубинной оси. Сервис не импортирует и не переписывает LAS.
- Это чистый вычислительный контракт **без автоматически публикуемого заключения или UI**. Следующие slices: подтверждённая привязка с учётом газового лага, анализ проб с provenance по времени/источникам, интерфейс и печать; реальная полевая геологическая приёмка необходима отдельно.

## INTERP-OUTPUT-01 — явное standard/ОПУС сопоставление в системной печати (на проверке, 2026-10-18)

- После PDF UI #664 (`d8f80de8`, три Windows gates успешно на точном PR HEAD) отдельным программным slice расширена **системная печать**. Выбранное оператором сравнение передаётся через существующий `method_comparisons` API в подготовительный временный PDF, из которого уже создаются страницы принтера. Обычный PDF для печати, без действия «Сопоставить», вызывается без нового kwarg; контролируемые настройки плотности/полей/порядка страниц и preview marks не меняются.
- После окон реквизитов/макета проверяются well/dataset/отчёт, при подготовке временного PDF проверяется валидность парного source-key. Если источник сменился до начала рендера — печать старого отчёта запрещена. Если открытый драйверный диалог изменил активный отчёт/well/dataset или выбранную сравниваемую пару, **никакие страницы не отправляются** в принтер.
- 10 независимых native Qt acceptance cases: RU/KK/EN реальные временные PDF и принтерный handoff с локализованным текстом; RU/KK/EN старые kwargs без сравнения; отмена stale report/threshold; изменение отчёта в окне макета; изменение threshold после формирования PDF в окне драйвера. Физический Windows принтер в CI **не вызывается**; аппаратная/полевая приёмка остаётся отдельным `REL-03/FIELD-*` gate.
- Не меняются газовые формулы, исходные LAS, core PDF-рендерер и реализация растеризации/спулера. Windows native Qt issue #544 этим не объявляется решённой.

## INTERP-OUTPUT-01 — подтверждённое standard/ОПУС из интерфейса в PDF с паспортом (на проверке, 2026-10-18)

- Word UI #661 и Excel UI #663 объединены с `main` после трёх Windows gates на точных PR HEAD; Excel merge `d61a7629`. Следующий независимый PDF UI-increment создаётся от этого `main`.
- Производственный `InterpretationReportWorkspace._export_pdf` передаёт в существующий подписанный PDF+passport API `method_comparisons` только если оператор уже выполнил действие «Сопоставить» и source-key остаётся валидным. Источник проверяется после модальных окон и первой очереди Qt events; изменение well/dataset/активного отчёта приводит к отказу, изменение threshold/LOD/языка отбрасывает старое сопоставление. Без snapshot передаётся прежний набор аргументов без нового kwarg.
- Реальные RU/KK/EN PDF-проверки удостоверяют локализованную причину согласия методов и маркер количества сравнений в подписанном паспорте; Qt регрессии дополнительно проверяют обычный экспорт, stale dataset/report/threshold и изменения из очереди.
- Газовые формулы, source LAS, исходный PDF renderer и API, Word/XLSX, системная печать и независимый native Qt crash #544 не исправляются этим slice; физическая/geology acceptance остаётся отдельной.

## INTERP-OUTPUT-01 — операторский snapshot standard/ОПУС в Excel (на проверке, 2026-10-18)

- После успешного merge Word UI-handoff #661 (`201cd39a`, все три Windows gates успешны) восстановлен **отдельный** Excel UI-slice от актуального `main`: закрытый без merge PR #662 не считается внедрением.
- Только после нажатия оператором «Сопоставить» production `_export_xlsx` проверяет `_method_comparisons_for_export(report)` и передаёт подтверждённый `MethodComparisonInterval v1` в уже существующий readable XLSX exporter. Без сравнения сохраняются прежние keyword-аргументы, паспорт/identity и набор листов.
- Источник дополнительно проверяется на текущий экземпляр `report`; проверка и захват происходят **после** первого `QApplication.processEvents()` контекста прогресса. Если между выбором файла и началом экспорта изменились объект отчёта, текущий dataset или well, запись старого XLSX отменяется с явной ошибкой. Паспорт и язык Excel вычисляются в одном актуальном состоянии, не смешивая старые RU-реквизиты с новым KK/EN выводом. Пока Excel формируется, callback прогресса повторно проверяет выбранное сопоставление после Qt events и отменяет запись **до атомарной замены файла** при смене доказательств; пустой/default экспорт по-прежнему использует прежний progress callback. Живые Qt регрессии: RU/KK/EN real XLSX, скрытые коды причин, default kwargs, stale dataset/report/threshold, queued threshold/report/language events и mid-export invalidation.
- Это software-slice, **не** завершённая мультиформатная/геологическая приёмка. Формулы газа/ОПУС, исходные LAS, PDF UI-handoff, системная печать, физическая печать и проблема native Qt #544 не изменяются.

## INTERP-OUTPUT-01 — передача выбранного в UI сравнения методов в Word (на проверке)

- После интеграции #660 вручную подтверждённый snapshot сравнения standard/ОПУС передаётся **только в DOCX** через уже реализованный `method_comparisons` API (#659), без повторного расчёта или изменения методик. Пользователь, который не нажимал «Сопоставить», получает прежний Word-отчёт без дополнительного аргумента.
- Перед экспортом сравниваются текущие исходные сведения: ID скважины и dataset, идентификатор активной оси глубины, объект набора и оси, конкретная ревизия экземпляра отчёта, выбранный режим, порог, LOD, интервал анализа и язык отчёта. При расхождении старый snapshot и диалог аннулируются, экспорт продолжается по обычному пути **без** сомнительного сравнения.
- Регрессии через реальный Qt workspace, явное действие оператора и реальный Word DOCX проверяют канонические строки таблицы на RU/KK/EN; отдельно проверяют отсутствие нового kwarg без сопоставления и отказ при изменении dataset, отчёта и порога, даже если UI-сигнал об изменении был заблокирован.
- Не меняются PDF, Excel, системная печать, source LAS, формулы Haworth/Pixler/ОПУС или клиентские предупреждения; полная cross-format UX-доставка останется отдельными задачами.

## INTERP-OUTPUT-01 — явный просмотр сопоставления standard/ОПУС (draft)

- В существующем экране интерпретации появилась отдельная кнопка «Сопоставить стандартный метод и ОПУС» (RU/KK/EN). Только после нажатия формируется совместимый парный расчёт для текущего dataset и контролируемого интервала и вызывается существующий `compare_standard_opus_reports`. Проверка исходного набора/идентификатора оси глубины выполняется **до** показа аналитики; несопоставимые оси дают отказ, а не ложное согласие.
- Результат выводится в немодальном окне через общую RU/KK/EN аналитику `method_comparison_html`. При обновлении, смене режима/языка или набора ранее подготовленные записи аннулируются, окно закрывается. По умолчанию никакого скрытого пересчёта ОПУС при refresh/открытии отчёта нет.
- UI-регрессии проверяют действие только по запросу, три языка, сброс и невозможность сравнения на чужой оси. **Этот slice только для интерактивного просмотра**: экспортные маршруты PDF/Office, native print и авторское заключение не изменены; их связывание с пользовательским выбором требует отдельной приёмки после #659.

## INTERP-OUTPUT-01 — локализованная аналитика standard/ОПУС в DOCX (на проверке)

- После #655 (HTML), #656 (PDF с паспортом) и #657 (Excel + общая проекция) добавлена **опциональная** передача `MethodComparisonInterval v1` в `export_hydrocarbon_interpretation_docx(..., method_comparisons=())`. Только при непустом snapshot в Word появляется заголовок аналитики, пояснение статусов и таблица из пяти человекочитаемых колонок (две глубины, результат, причина, подтверждающие измерения); терминология и числа берутся **из того же** `method_comparison_table` для RU/KK/EN.
- Старый вызов внутреннего DOCX writer с четырьмя аргументами сохранён, если snapshot не передан. Нет автоматического сравнения, изменения исходных формул, сырых LAS, класса ОПУС, клиентских предупреждений и версий документов.
- Тесты проверяют настоящий DOCX с XML-парсингом и паритетом значений на трёх языках, отсутствие аналитики по умолчанию, корректное экранирование единицы глубины и «—» вместо отсутствующих измерений, обратную совместимость старой сигнатуры и неизменность исходного снимка. UI-подключение, обычная системная печать и end-to-end матрица всех форматов остаются следующими отдельными задачами.

## INTERP-OUTPUT-01 — общий HTML/Excel слой сравнения standard и ОПУС (на проверке)

- После срезов #655 (HTML с графиками) и #656 (контролируемый PDF и паспорт) выделен `method_comparison_table`: неизменяемые локализованные строки и заголовки, один источник отображаемых чисел, недоступных измерений и 14 причин RU/KK/EN. `method_comparison_html` использует тот же слой; структура `MethodComparisonInterval v1`, расчёты и границы интервалов не меняются.
- `export_hydrocarbon_interpretation_xlsx(..., method_comparisons=())` и `export_readable_hydrocarbon_interpretation_xlsx(..., method_comparisons=())` добавляют видимый Excel-лист только при явной передаче snapshot; иначе набор листов и прежняя сигнатура внутреннего экспортера остаются неизменными. В листе пять человекочитаемых колонок; внутренние reason_code/schema_version остаются в скрытых столбцах для аудита, ввод Excel-формул экранируется.
- Регрессии: RU/KK/EN содержимое реального XLSX сверяется с каноническим HTML; отсутствующий snapshot не создаёт листа; неизвестный reason_code с префиксом формулы не исполняется; исходный report/depth не меняется. UI, DOCX, print и автоматическое вычисление сравнения не входят в этот slice.

## INTERP-OUTPUT-01 — сравнение standard/ОПУС в контролируемом PDF (на проверке)

- После #655 первый opt-in срез уже поддерживает оба HTML-layout с графиками. Следующий срез переносит **тот же неизменяемый** `MethodComparisonInterval v1` в `export_hydrocarbon_interpretation_pdf` и `render_hydrocarbon_interpretation_report`, а также в паспортный экспорт `export_hydrocarbon_interpretation_pdf_with_passport`.
- Если comparison snapshot явно не передан, остаются старые вызовы HTML renderer и PDF exporter без нового keyword. Если передан, единая локализованная HTML-аналитика попадает и в проверку Unicode, и в фактический печатный PDF. Паспорт фиксирует число включённых сравнений отдельным render option, но не утверждает подтверждённую фазу/продуктивность.
- Regression: RU/KK/EN PDF-текст, отсутствие сравнения по умолчанию, обратная совместимость старых двухаргументных HTML renderers, паспортная передача opt-in / default, сохранность источника. Никакой автоматической доставки в UI, Office, обычную системную печать; формулы, классификация, LOD, лаг и исходные LAS не изменяются.

## INTERP-EXPLAIN-01 — причины сопоставления ОПУС/стандартного метода на RU/KK/EN (на проверке)

- После интеграции структурированного сравнения через PR #651 добавлена общая функция `method_comparison_html(comparisons, language, depth_unit)`, формирующая отдельную **аналитическую**, а не предупреждающую HTML-секцию. 14 подтверждённых reason-кодов `v1` имеют отдельные термины на русском, казахском и английском языках. Не используются сырой английский `reason_code` вместо перевода или выдуманные разъяснения о LOD, лаге, ГИС и испытаниях, если в сравнении нет такого доказательства.
- Строка сравнения показывает обе фактические глубины, перекрытие и процент покрытия обеих методик, стандартные wetness robust-z/Pixler C1/C2, класс/поддержку/количество валидных строк ОПУС. Отсутствующее или неконечное измерение остаётся «—», доля поддержки **не трактуется как вероятность флюида**. Числа и внешние атрибуты HTML экранируются; оригинальные коды/версия сохранены в `data-reason-code` и `data-reason-version` для аудита.
- `hydrocarbon_interpretation_html(..., method_comparisons=...)` может по явной передаче уже проверенного snapshot добавить локализованную таблицу **в основную аналитическую часть**. У существующих вызовов без аргумента HTML/PDF-представление остаётся прежним. Клиентский блок общих предупреждений не возвращается; в Office-экспорт аналитический раздел пока **не подключён** — parity решается отдельным этапом INTERP-OUTPUT-01, без второй модели пересчёта.
- Тесты: все reason-коды и все три языка, согласие/неоднозначность класса 4, полный набор числовых аргументов, отсутствие ложного нуля вместо отсутствующего значения, экранирование потенциально недоверенных значений, неизменяемость snapshot, opt-in при формировании report HTML и пустая таблица при отсутствии интервалов.

## INTERP-EXPLAIN-01 — структурированное сопоставление standard и ОПУС, первый slice (на проверке)

- Добавлен отдельный **опциональный** интерфейс `compare_standard_opus_reports(standard, opus)` и `build_interpretation_method_comparison(session, ...)`; он не изменяет ни один существующий отчёт и не запускается автоматически при экспорте PDF/Office. Результат: неизменяемые интервальные записи `agreement / disagreement / insufficient` со стабильным `reason_code`, фактическим перекрытием, C1/C2 Pixler, wetness robust-z, классом/долей поддержки и числом валидных строк ОПУС. Доля поддержки — **не вероятность** флюида.
- Сравнение разрешается только для одного dataset, **одного идентификатора активной оси глубины** и одной единицы оси; добавлено advisory поле `depth_axis_id` в snapshot модели интерпретации, автоматически заполненное исходным `active_index_id`. Нельзя незаметно сопоставить результаты source MD и lag-corrected MD по совпадению численных глубин.
- Статус согласия/расхождения формируется только для **однозначно** пересекающихся интервалов с покрытием не менее 50% *каждого* интервала, существующим Pixler и wetness robust-z стандартного метода, фактическими пятью индикаторами ОПУС, определённой фазой из ограниченного liquid/gas контракта и ненулевой валидной поддержкой. Множественные перекрытия, отсутствие интервала второго метода, неполное покрытие, отсутствие данных, класс 7, спорный класс 4, сочетание нефтяных и газовых голосов или смешанная фаза → `insufficient` с конкретной причиной. Порог перекрытия 50% — только геометрический контракт сопоставления, **не геологическая шкала достоверности**.
- Регрессии охватывают согласие и расхождение двух строго определённых фаз, отсутствие Pixler, классы 4/7, смешанную фазу и голоса, пропущенные интервалы, частичное и множественное перекрытие, недоступную осевую идентичность, разный dataset/UOM и исходную неизменяемость.
- Версии формул/палеток, клиентские выводы ОПУС, исходные LAS, газовый лаг и алгоритмы robust-z/фона **не изменялись**. Отдельные последующие slices: представление причин на RU/KK/EN в основной аналитической части без нового warning-box, измеренные QC-причины LOD/фон/лаг/граничных палеток и интеграция единого semantic snapshot в preview/Office/PDF.

## INTERP-QC-01 — событийная глубина MD после коррекции лага: явная осевая неопределённость (на проверке)

- Найден риск смешения **разных осей с одинаковым DepthDomain**: исходный dataset и скорректированная lag-проекция используют тип `MD`, но для одной и той же строки показывают разные глубины. Существующие `GasContextEvent` содержат только `depth_domain=MD/TVD` и не хранят `index_id` и версию коррекции лага. В интерпретации эти события ранее подбирались только по `DepthDomain` и могли исключать фон/кандидатные интервалы **по неверной числовой глубине**.
- В стандартной и дополнительной ОПУС интерпретации обнаружение lag-проекции по метаданным `LAG_PROFILE_ID` и активной оси `*_LAG_CORR` переводит такие события в безопасный режим: они остаются в проекте без модификации, но **не применяются к скорректированной оси**, пока отсутствует явно подтверждённая привязка события к оси/ревизии. В структуре отчёта фиксируется внутренний QC-пункт; новый обязательный блок предупреждений в клиентский PDF не добавляется.
- Исходная ось `*_SOURCE` по-прежнему использует существующий контекст MD. Регрессии используют настоящую materialized lag-проекцию: исходное событие 1041–1043 м и пик газа, который после подтверждённой коррекции 10 с имеет исправленную глубину 1041–1043 м, но относится к другим исходным строкам. Проверяются standard/OPUS, scoped-report, сохранность source LAS и исходных событий.
- Алгоритм коррекции лага, версии профиля, формулы/классы ОПУС и Haworth/Pixler, источники LAS, исходные измерения не меняются. Перепроекция событий/авторских геологических меток требует отдельного контракта `axis-id + lag-revision` и проверки геологом на реальных измерениях.

## INTERP-QC-01 — изоляция локального фона ОПУС от исключённого технологического газа (на проверке)

- Выявлено прохождение технологического газа из подтверждённого `background_exclusion_intervals` в фон **на соседней достоверной глубине**: ранее исключался центр фонового отсчёта, но предварительная медиана этого центра всё ещё могла использовать исходные показания внутри технологического интервала. На соседстве с пропущенным показанием это искажало локальный фон.
- В режиме подтверждённых фоновых исключений детектор теперь строит отдельную рабочую медиану **только для локального фона**, используя `background_usable` на всём окне сглаживания. Оригинальная сглаженная газовая кривая, robust-z policy, допуск интервалов и подавление технологических кандидатов остаются без изменения; дополнительный проход выполняется только при наличии фактически исключённых исходных строк.
- Граничная проверка: базовый газ 0,01 %vol, подтверждённый технический газ 0,20 %vol на 10,0–10,6 м, пропуск 9,6 м. Без исключения медиана соседней глубины 9,8 м достигает 0,105 %vol; с подтверждённым исключением фоновая оценка на 9,8 м должна быть 0,01 %vol. Проверить ppm/%vol и возрастающую/убывающую глубину; отсутствие модификации исходных массивов, QC-состояний и сглаженного сигнала.
- Версионный профиль политики, пять формул ОПУС, палетки/классы, Raw LAS, Haworth/Pixler и текст клиентских PDF-предупреждений не меняются. Реальный лаг и фоновая калибровка на скважине требуют отдельной инженерной приёмки.

## INTERP-QC-01 — границы ОПУС между цензурированными или некорректными отсчётами (на проверке)

- После исправления LOD-кандидатов (#647) оставался отдельный дефект границ: две реальные группы высоких значений ОПУС по обе стороны source-row `BELOW_LOD`, `MISSING` или `INVALID` могли объединяться в один интервал, потому что расстояние между соседними кандидатами укладывалось в `maximum_candidate_separation`. Отсутствие достоверного наблюдения внутри такого разрыва нельзя представлять как непрерывное газопроявление.
- Внутренняя группировка кандидатов учитывает исходные QC-состояния TotalGas и разрывает интервал, если между двумя flagged samples присутствует цензурированная или недействительная строка. Для исходного достоверного нуля или низкого значения прежняя политика коротких геометрических разрывов не меняется. Префиксные суммы позволяют искать QC-границы без сканирования всей скважины на каждом шаге.
- Регрессии проверяют `NaN`, `Inf`, отрицательный TotalGas, положительное значение строго ниже LOD; обе оси глубины, %vol/ppm, сохранность исходных массивов, минимум отсчётов в каждом найденном интервале и отсутствие ложного разделения при реально измеренных 0/низком газе.
- Не меняются пять формул ОПУС, голосование/палетки/классы 4/7, пороги `robust_z`, сглаживание, фон, заявленный LOD, source LAS и существующие клиентские PDF-предупреждения. Вопросы лага, локального фона и независимой геологической проверки остаются открытыми.

## INTERP-QC-01 — ОПУС Газомер: LOD-состояние не становится аномалией при сглаживании (на проверке)

- В локальном детекторе TotalGas для ОПУС при медианном сглаживании положительный исходный отсчёт ниже явно заданного предела обнаружения (`BELOW_LOD`) мог получать большое сглаженное значение от соседей и попадать в raw candidate по robust-z/контрасту. Такой отсчёт не является наблюдаемой высокой концентрацией.
- В маску кандидатов добавлена проверка **исходного QC-состояния**: строка с `BELOW_LOD` никогда не получает метку газового проявления, даже при высоком сглаженном уровне. Исходное значение остаётся в неизменном массиве, а фоновый расчёт не перекалибровывается; условие `value == LOD` по-прежнему считается `AVAILABLE`.
- Тесты: %vol и эквивалентный ppm при прямом/обратном направлении глубин, высокая локальная медиана и robust-z при LOD-censored значении, отсутствие флага аномалии для такого отсчёта, наличие флагов на соседних достоверных пиках; проверка равенства границе LOD и исходных массивов.
- Пять формул, голоса/классы ОПУС 4/7, Haworth/Pixler, исходные LAS, пороги политики, provenance, пользовательский PDF и текст общих предупреждений не меняются. Газовый лаг, сложные правила LOD и локальный фон — отдельные будущие QC-инкременты.

## INTERP-QC-01 — граница газовой аномалии при пропущенном отсчёте (PR на проверке)

- В стандартном robust-z детекторе два газовых пика в соседних отсчётах могли попадать в один геологический интервал, даже если промежуточный исходный газовый отсчёт был NaN/Inf/отрицательным (невалидный), поскольку действовало только ограничение на максимальное расстояние 2,5 шага.
- После фильтрации исходных значений вычисляется отсортированный индекс физических глубин **некорректных** отсчётов. При объединении обнаруженных пиков проверяется наличие такой глубины строго между ними. Если пробел есть, формируются отдельные кандидатные интервалы; для реально измеренного низкого или нулевого газа прежнее правило короткого провала сохраняется.
- Не меняются robust-z формулы, threshold, LOD, класс/голоса ОПУС, оценки Pixler/Haworth, первичные массивы LAS, имена газовых каналов и source provenance.
- Регрессии: NaN/Inf/отрицательный газ между двумя высокими отсчётами при возрастающей/убывающей глубине и единицах %vol/ppm; отсутствие ложного split на 0 и валидном низком газе; сохранность оригинальных source values. Физическая/геологическая интерпретация требует отдельной полевой проверки.

## INTERP-QC-01 — нормализация единиц до поиска газовых аномалий (на проверке)

- Выявлено различие robust-z/log1p на физически одинаковом TotalGas, представленном в `%vol`, `ppm`, `ppb` или `fraction`. Логарифмический детектор сравнивал численные значения без предварительного согласования единиц, из-за чего порог robust-z зависел от единицы записи.
- Перед применением `log1p` значения **только во временном массиве детектора** преобразуются к % объёма через существующий `concentration_scale_to_percent` с проверенным соответствием единиц. Для неизвестных vendor/normalized единиц прежняя обработка сохраняется, физическая единица не угадывается.
- Исходные значения, LAS-метаданные, max gas/мнемоники, графики и сохранённые файлы не переписываются. Haworth/Pixler/ОПУС формулы, порог и классы не изменяются.
- Regression: физически эквивалентные `%vol`/`ppm`/`ppb`/`fraction` ряды → одинаковые интервалы и robust-z; разные исходные пиковые значения и неизменные source arrays, включая NaN и 0; неизвестные единицы сохраняют поведение. Остальные QC-темы (LOD, лаг, локальный фон) остаются в `PROJECT_PLAN.md` отдельными slices.

## INTERP-I18N-01 — корректные RU/KK/EN подписи в интерпретационных отчётах (PR #644, на проверке)

- Названия известных расчётных каналов ОПУС «Газомер» и алиасов нормализованного общего газа доступны на RU/KK/EN; исходные мнемоники, числовые значения и формулы остаются без изменений.
- Для глубинных графиков устранено прямое копирование русского source-описания в казахский/английский отчёт. Авторские подписи на казахском сохраняются; неизвестные каналы не получают выдуманного физического названия.
- Методики Haworth/Pixler и подписи расчётов в Word/Excel используют тот же выбранный язык, что предпросмотр; Excel показывает читаемые названия Pixler вместо внутренних кодов, а ОПУС отображает локализованные QC-состояния.
- Windows quality regression включает RU/KK/EN Excel/Word/QC и английский PDF. Исправлен устаревший тест, ожидавший английское `available:` в русскоязычном листе; теперь проверяется `доступно:` с отдельными тестами `қолжетімді:` и `available:`. Слияние только после трёх успешных Windows gates на точном head PR.

## Print regression: 100% graph viewport and table borders

- Report author editor can include/exclude all current composition annotations
  from printing as one validated Undo command; Apply/Cancel and persisted
  individual print flags remain in use. Screen visibility and source data stay intact.

- VALUE curve anchors resolve the sample on their saved current axis, preserving
  distinct time samples at repeated MD in screen and print. Legacy depth-only
  anchors retain their existing fallback; no source/calculation/schema changes.

- Paper graph height at 100% no longer inherits the short screen viewport.
- Automatic tablet tab title is omitted from printed document headers.
- Report HTML table frames reserve border/spacing inside printable width.
- RU/KK/EN PDF regression checks every graph page in both A4 orientations.

## PLOT-FLAG-01 — подтверждённый выбор в проекте (на проверке)

- Подтверждение Print Center сохраняет индивидуальные VALUE.print_enabled текущей
  области одной Undo-командой; Cancel/preview остаются draft. Ранее исключённые
  флажки доступны для повторного выбора. Общий выключатель остаётся per-job и
  не стирает подборку. Existing JSON/package schema и source arrays сохраняются.

## DATA-PETRO-01 — перенос legacy LAS3 provenance без второго импортёра (на проверке)

- В существующий скалярный LAS3 Dataset adapter добавлены source revision и source provenance кривых; DEPT не дублируется как отдельная кривая, тип набора — GIS, индексная ось MD хранится отдельно. Новые регрессии проверяют JSON/package reopen, unit FT rejection, index-only rejection и сохранность исходных байтов. PR #594 остаётся закрытым как устаревшая реализация, не переносится целиком.
## DATA-PETRO-01 — реальный планшет LAS3 scalar pilot (на проверке)

- Qt-приёмка RU/KK/EN × JSON/package проверяет, что после сохранения и открытия проекта оригинальные LAS3 DT/ILD выводятся в реальных PlotDataItem с исходными MD и единицами, а print mode не меняет числовые данные. CDES/NMR не превращаются в псевдокривые; source bytes и SHA-256 сохраняются. Это не LAS3 multi-set/writer/PDF acceptance.

## PLOT-FLAG-01 — выбор печати существующих VALUE-флажков (на проверке)

- Print Center RU/KK/EN позволяет включить/исключить отдельные видимые и print-enabled VALUE-выноски для конкретного запуска, выбрать все или убрать все. Shared page renderer переносит выбор в preview/PDF/printer. Печатный overlay фильтрует только VALUE-спрайты, а после захвата восстанавливает экранную видимость и не редактирует persisted объекты. Qt tests проверяют per-item selection, пустое множество, сохранение других аннотаций и исходных данных. Сохранение выбора между печатями, time/XY/WITS и физическая приёмка — отдельно.

# История изменений

- Флажок значения планшета сохраняет фактическую координату ближайшего отсчёта вместо координаты клика; nonfinite pointer/value не создаёт ложного значения.

- Windows CI: report document-control и symbol-editor cases перенесены в существующие отдельные процессы после native heap corruption shared Qt shard; тесты обязательны и assertions сохранены.

- В редактор отчётных аннотаций подключён каталог авторских значков с подписью и print/export checkbox; Undo/Redo/Cancel и JSON/package reopen проверены на RU/KK/EN.

- Author symbols: добавлена persisted SYMBOL schema2 с legacy schema1 compatibility, existing history/controller и vector report renderer; UI catalog selection ещё не подключён.

- Windows CI: обязательный MainWindow close-order lifecycle тест запускается в отдельном процессе после native ViewBoxMenu constructor crash в shared shard; assertions не изменены.

## DATA-PETRO-01 — LAS 3.0 scalar Log_Data proof (на проверке)

- На одном upstream LAS 3.0 читаются три строки явного `Log_Data` по связанному `Log_Definition`: только float/exponential scalar channels с точными mnemonic/unit/depth, SHA-256 и source NULL. CDES и массивы NMR перечисляются как исключённые. Для других LAS3 диалектов, неверного WRAP/DLM, неправильной ширины строки и row/size overflow preview закрывается ошибкой. Это read-only pilot вне production import UI/exports.

## DATA-PETRO-01 — безопасный обзор структуры LAS 3.0 (на проверке)

- Добавлен read-only bounded section inventory для 3 реальных LAS 3.0: определяется VERS, byte-accurate секции, связи Data/Definition и multi-set без обработки sample values. Тесты проверяют SHA-256, защиту от неподходящих версий/размера и неизменность источников. Полный LAS 3.x importer, writer и проектный save/reopen — отдельные этапы.

# История изменений

- LAS3 scalar pilot: добавлена настоящая modal Apply/Cancel и production JSON/package reopen acceptance на RU/KK/EN. Runtime не изменён.

- Добавлена отдельная команда LAS3 scalar pilot в меню LAS; worker/policy/review и сохранение source/report переиспользованы, обычный LAS import не изменён.

- LAS3 pilot: явный bounded scalar Dataset adapter с exclusion report и JSON/package reopen; без изменения общего LAS import dispatch и writer.

- Windows CI: обязательный MainWindow close-order lifecycle тест запускается в отдельном процессе после native ViewBoxMenu constructor crash в shared shard; assertions не изменены.

## DATA-PETRO-01 — импорт реальных LAS fixtures (на проверке)

- Приёмочные тесты открывают через производственный импортёр реальные upstream LAS 1.2/2.0 normal/wrapped/TAB, проверяют VERS/WRAP, MD depth, DT, sample grid и неизменность файла; LAS 3.0 дополнительно проверяются в audit-only режиме без обещания поддержки чтения.

# История изменений

- Import Review: показаны фактическая версия и capabilities LAS/CSV/Excel на RU/KK/EN; редактирование проекта отделено от записи в исходный файл.

- Загрузка эталонных fixtures ограничена HTTPS и raw.githubusercontent.com без перенаправлений; Git SHA-1 явно используется только как идентификатор blob. Bandit checks сохранены.

## DATA-PETRO-01 — внешние образцы LAS/DLIS/LIS79/SEG-Y (на проверке)

- В `tests/fixtures/external_formats` добавлены 16 компактных открытых тестовых файлов с pinned upstream commit/blob, точной проверкой исходных байт и сохранением CRLF LAS 3.0. Набор включает негативные DLIS/SEG-Y cases; есть офлайн-валидатор, скачивание с ограничениями и регрессионные тесты. DLIS/LIS79/SEG-Y parser/write support от этого не появляется.




## DATA-PETRO-01 — audit форматов (первый инкремент, на проверке)

- Добавлена типизированная read-only матрица возможностей LAS/CSV/Excel: просмотр metadata, чтение, проектное редактирование, source write и derived export. Несертифицированные LAS версии не получают статус verified. LAS import report публикует матрицу и предупреждает об ограниченных LAS 2.x диалектах. Raw sources не изменяются. Полная поддержка LAS 3.x/DLIS, capability UI и field fixtures остаются следующими этапами.


- Документация: README и руководства RU/KK/EN уточняют готовые авторские элементы отчётов, будущие флажки значений и этапы универсальной петрофизической платформы; quick_pp обозначен кандидатом, а не подключённой зависимостью. В плане исправлены статусы интегрированных инкрементов.


## Windows CI: обязательная изоляция interval statistics overlay cases

- Три существующих GUI cases запускаются каждый в свежем native Qt процессе после access violation общего shard. Тесты/assertions не пропускаются и не ослабляются; runner contract проверяет полное покрытие.


## Авторские обозначения: общий векторный каталог

- Добавлен первый слой circle/square/diamond/triangle/cross с RU/KK/EN labels и существующим AnnotationStyle. Векторная геометрия и physical PDF размеры проверены; UI/persistence/print-selection ещё не подключены.


## Qt: явное завершение pyqtgraph plot lifecycle перед track rebuild

- Track disposal вызывает PlotWidget.close до удаления native parent tree, сохраняя cleanup pyqtgraph для PySide. Добавлена regression порядка и идемпотентности. Native CI crash требует подтверждения новым Windows gate.


## Gas Context: сквозная production workspace/editor приёмка

- Реальные RU/KK/EN controls Add/Save/Cancel и JSON/package project reopen сохраняют registry, signed depths и source arrays. Runtime не изменён.


## Печать: общий профиль нейтрального оформления geology tracks

- Рамки, разделители и текст cuttings/LBA tracks получают semantic neutral colors из общего visual profile. Авторские lithology и standard LBA colors сохранены.


## WITS: автоматическое TCP переподключение в настоящем dialog

- Добавлена RU/KK/EN loopback acceptance одного Start, разрыва соединения, автоматического reconnect того же engine и точной сохранности raw bytes. Runtime не изменён.


## WITS: сквозная TCP приёмка Start/Stop/restart

- Добавлена RU/KK/EN приёмка настоящих controls с локальным TCP server, завершением worker и точной сохранностью raw bytes каждого запуска. Runtime не изменён; полевая сеть и длительный soak остаются отдельно.


## WITS: сохранение операторской формы после подключения runtime

- Включена кнопка «Сохранить форму» после empty → bound runtime; ручные X-диапазоны сохраняются существующим механизмом.
- Добавлена реальная RU/KK/EN Qt приёмка save form/rebind/reopen/next frame без изменения acquisition данных.

- WITS-UX-01: production capture reopen acceptance now restores open acquisition sessions and persisted view state through the real Qt dialog after RU/KK/EN JSON/package project reopen, then continues acquisition sequence while preserving previous numeric samples. Runtime unchanged; real TCP reconnect/soak remains separate. PR #578 finite-range validation and subsequent main CI succeeded.
- WITS-UX-01: workspace history boundaries now reject NaN and infinities before graph range restoration. Invalid saved payloads fall back without rewriting settings; finite negative boundaries and raw/source data remain supported. Workspace key isolation PR #577 and subsequent main CI succeeded.
- WITS-UX-01: workspace IDs requiring lossy character substitution now use isolated hash keys, preventing well/1 and well_1 settings overwrite. Safe legacy IDs/default retain their keys. Ambiguous old payloads remain preserved without automatic ownership migration; affected view settings must be selected again. PR #576 numeric-overflow fix and main CI succeeded.
- WITS-UX-01: saved workspace view ranges now fall back safely when oversized JSON integers overflow float conversion. The malformed payload is preserved without settings rewrite; raw acquisition and numerical contracts are unchanged. RPT-ANN batch persistence PR #575 and subsequent main CI succeeded.
- RPT-ANN-01: batch-delete acceptance covers two wells, real selection/Undo/Redo/Apply/Cancel and production JSON/package reopen in RU/KK/EN. Persisted retained records, clean state, source arrays and session ownership remain intact. Runtime unchanged; batch UI PR #574 integrated after all three gates.
- RPT-ANN-01: localized Delete group dialog supports multi-selection and validated deletion through one compound command. Selection Cancel is mutation-free; Undo/Redo and editor Cancel reuse shared history/checkpoints. Controller integration PR #573 passed all three gates and merged.
- RPT-ANN-01: controller batch deletion validates the complete bounded ID selection and records one CompoundCommand with ordered rollback. Recursive child ownership and checkpoint flags preserve scope and Redo semantics; batch UI remains separate. PR #572 compound foundation integrated after all three gates.
- ARCH-07 / RPT-ANN-01: shared CompoundCommand foundation records ordered same-domain children as one history entry and compensates completed steps on execute/undo failure. Compensation errors remain visible; report batch/checkpoint integration is separate. PR #571 XLSX output-language fix and subsequent main CI succeeded.
- REPORT-I18N-01: geology XLSX gas-statistics unit heading now follows the selected RU/KK/EN output language instead of a fixed English label. Source unit tokens and calculated statistics are unchanged. Shared geology DOCX footer integrated through PR #570 after all three gates.
- PRINT-STYLE-01: generic DOCX title/section headings now stay with the following content using Word keepNext/keepLines, matching interpretation DOCX pagination. RU/KK/EN export regression checks section/table adjacency and unchanged source arrays; table data rows retain normal pagination. Full Windows Release gate required before merge.


Здесь фиксируются только крупные продуктовые изменения. Подробная история отдельных исправлений
доступна в Git; отдельные release notes, build manifests и AI-отчёты не создаются.


- PDF-DENSITY-02: выбранная оператором плотность графиков 100/250/500 единиц глубины на лист сохраняется в composition конкретного набора LAS и восстанавливается после открытия JSON/package-проекта. Режим старого проекта остаётся 100; некорректные значения отклоняются, рабочие геологические данные не изменяются. [PR #533](https://github.com/07Rinat07/GEOLOG_GASRATIO_Pixler/pull/533) (до успешного CI и merge — на проверке).

- PRINT-STYLE-01: geology DOCX now includes the shared application footer with localized PAGE/NUMPAGES fields and reserved footer space. Existing report tables/values are preserved; physical Word/print acceptance remains separate. PR #569 Apply/reopen acceptance integrated after all three gates.
- RPT-ANN-01: repeated Apply/Cancel acceptance now covers real JSON/package save/open in RU/KK/EN, preserving the latest applied annotations, clean reopened state and source arrays while blocking old-session runtime commands. Runtime behavior is unchanged. PR #568 retained history integrated after all three gates.
- RPT-ANN-01: reopening the editor retains shared bounded history. Undo/Redo checks current session/dataset/composition ownership of the top command, preserving foreign commands and chronology. Cancel restores the current opening checkpoint; runtime history is not serialized. Apply was integrated via PR #567 after all three gates.
- RPT-ANN-01: localized Apply advances the editor rollback checkpoint without closing the dialog or clearing Undo/Redo. Cancel restores the applied annotation draft after earlier Undo or replacement edits. Add/Save record editing and project file saving retain their existing semantics. PR #566 branch rollback is integrated after all three gates.
- RPT-ANN-01: rollback now supports Undo across the checkpoint and replacement Redo branches through bounded stack-delta ownership validation. Tracked composition-creation Undo is recoverable; external deletion, foreign-domain Undo and foreign report scope remain fail-closed. PR #565 command-state restoration is integrated after all three gates.
- RPT-ANN-01: checkpoint rollback now restores mutable execution flags of retained Redo commands. Add/update/remove regressions verify Redo after Cancel and subsequent Undo without copying source arrays or clearing history. Save/Apply and divergent-history support remain separate.
- RPT-ANN-01: Composer output acceptance was integrated via PR #563 after all three Release gates succeeded on a4243b2d (run 38171561005). The canonical queue now separates completed preview/PDF/system-print, reopen/history/memory checks from the remaining Save/Apply checkpoint contract and physical acceptance; runtime behavior is unchanged.
- RPT-ANN-01: редактор аннотаций сбрасывает прежние колонки и глубины при выборе «Новая», а для заметок без колонки не подставляет колонку последней выбранной записи. Qt-регрессии покрывают сохранение и повторное открытие JSON/package-проектов. [PR #535](https://github.com/07Rinat07/GEOLOG_GASRATIO_Pixler/pull/535) (на проверке).

- RPT-ANN-01: многоязычные RU/KK/EN подписи геологических аннотаций измеряются по границам собственной рамки и при необходимости уменьшают шрифт; слишком длинный текст не рисуется за пределами рамки. Исходные строки, координаты и расчёты УВ неизменны. [PR #537](https://github.com/07Rinat07/GEOLOG_GASRATIO_Pixler/pull/537), на проверке.
## Unreleased
- RPT-ANN-01: Composer output acceptance now verifies real editor commits in two wells, JSON/package reopen, identical annotation snapshots in preview/signed PDF/prepared system printing, Unicode note ownership, missing-track suppression and actual QPrinter PDF pages in RU/KK/EN. Source arrays remain unchanged; physical printing is separate. Editor history shortcuts were integrated via PR #562 after all three gates passed.
- RPT-ANN-01: final-report editor now supports dialog-scoped Ctrl+Z/Ctrl+Shift+Z through existing Undo/Redo controls and shared CommandHistory. Empty-history keys are inert; native text-field typing undo remains independent. Real Qt keyboard RU/KK/EN JSON/package regressions cover 20 transitions, commit/reopen and draft Cancel. Large-LAS memory/linear scanner acceptance was integrated through PR #561 after all three gates passed.
- PERF-07: large-LAS acceptance exposed quadratic repeated searches for absent CR/LF in numeric rows. A single forward newline scan preserves LF/CRLF/CR, mixed endings and ASCII-section boundaries without changing source bytes, null handling or parser fallback; deterministic work-budget regressions reject the former LF/CR path.
- RPT-ANN-01: large-LAS Qt editor acceptance now imports 100k/1M rows and eight curves, checks 20 Undo/Redo and Cancel, bounds Python allocation peak and native RSS growth, and verifies unchanged source hashes/array identities. Import and Composer-preview budgets remain separate. Composer history/reopen acceptance was integrated via PR #560 after all three gates passed.
- RPT-ANN-01: Composer entry-point acceptance now drives 20 sequential Undo/Redo transitions, multiwell Cancel/commit and JSON/package save/reopen through the real annotation controls in RU/KK/EN. Source depth/C1, stable report ownership and reopened clean state are preserved. Workspace availability was integrated via PR #559 after all three gates passed; large-LAS RSS and physical print acceptance remain separate.
- RPT-ANN-01: report workspace disables the final-report annotation button in gas-mixture modes and without a selected dataset. The button and editor handler share the same availability guard; returning to standard/OPUS restores access. RU/KK/EN JSON/package-reopen regressions verify real button/dialog routing and unchanged source arrays. Shared Office heading pagination was integrated through PR #558 after all three gates passed.
- PRINT-STYLE-01: shared Office DOCX Title/Heading1 paragraphs now use keepNext/keepLines in geology, standard/OPUS and polished interpretation reports. Ordinary paragraphs, independently paginating table rows, footer/grid geometry and source data are unchanged. Generic row pagination was integrated via PR #557 after all three gates passed.
- PRINT-STYLE-01: generic DOCX metadata, coverage and sample rows now use Word cantSplit so one row stays together across page boundaries. Repeated headers and pagination between rows remain; RU/KK/EN values and source arrays are unchanged. Heading pagination was integrated via PR #556 after all three Release gates passed.
- RPT-ANN-01: final-report annotation Qt depth/top/bottom inputs now retain nine decimal positions instead of silently rounding to six. Regression tests cover RU/KK/EN, single-depth and interval anchors, JSON/package save-reopen and re-save, and source LAS/GTI immutability.
- RPT-ANN-01: end-to-end Qt annotation editor acceptance now verifies RU/KK/EN add/commit/reject, two-well scope separation and project JSON/package reopen. Draft rollback cannot erase another well's annotation; original GTI depth and gas curves remain untouched.
- PRINT-STYLE-01: shared DOCX document-control footer uses consistent fixed Word twips for table width, two-column grid and cells, fitting A4 landscape margins; localized PAGE/NUMPAGES and bounded report references unchanged. XML regression covers RU/KK/EN with/without references.
- WITS-UX-01: a stop requested during CONNECTING notification or a delayed successful TCP connect is checked before creating a new socket/starting capture. A late connection closes without CONNECTED, raw segments or frame counts; deterministic tests cover both cancellation windows. Original WITS and LAS data unchanged.
- PRINT-STYLE-01: generic DOCX metadata, coverage and data tables now use one fixed landscape-A4 printable Word grid with matching per-cell widths; long labels no longer request Word auto-fit outside the page. Regression covers 1–13 columns, header repeat and invalid geometry. Data and translation values remain unchanged.
- WITS-UX-01: TCP capture cancellation is now signaled before potentially slow status/diagnostic observers run, preventing late reconnect while Stop is being reported. A race where the worker finishes before the STOPPING notification is reconciled to STOPPED; deterministic regression covers the order and bounded join. Original WITS frames and raw data remain immutable.
- PRINT-STYLE-01: Masterlog document-control rejects non-finite, negative and oversized print widths and invalid depth labels with explicit validation errors before Qt/PDF layout; valid localized layouts and source curves remain unchanged. Full Windows Release gate pending.
- RPT-COMP-01 / PRINT-STYLE-01: geological cuttings/LBA legend defaults to first chart sheet; optional every-chart-sheet mode in RU/KK/EN print layout, persisted across project v37 and applied identically to PDF and system printing. Continuation sheets reclaim the catalog height for physical-scale depth curves; first legend remains intact and source LAS/gas interpretations unchanged.
- PRINT-STYLE-01: oversized JSON/Python integer fields in shared report typography and physical layout now fail with ValueError instead of leaking OverflowError; all dimensions regression-tested without changing valid profiles.
- RPT-ANN-01: persisted report annotations корректно отклоняют чрезмерные JSON integer значения глубин и геометрии через ValueError/ProjectFormatError, без необработанного OverflowError. Расчёты, schema v1, проект v37 и исходные LAS/ГТИ не меняются; добавлены отрицательные и round-trip регрессии.
- PRINT-STYLE-01: устранены пересечения названий осей Balance/Character с легендой глубин, нулевых меток двух осей и нижней подписи Пикслера с логарифмической шкалой; плотность меток log-axis ограничена с проверкой расстояния после округления, крайние подписи остаются на своих координатах; данные и профили неизменны. Qt/PDF tests проверяют реальные координаты текста на 72/300 DPI, RU/KK/EN.
- PRINT-STYLE-01 CI correction: restore six monochrome depth markers to established positions, preserve fractional depth-bin boundaries and reserve measured phase-key space on landscape PDF pages; Windows exact-head acceptance pending.
- PRINT-STYLE-01: масштабы подписей Haworth/Pixler на A4 PDF теперь учитывают физическое уменьшение диаграммы, компактные подписи шкал и увеличенные области текста; под диаграммой выводятся только фактические предварительные фазы и глубины кандидатных интервалов, с указанием что цвет = глубина, а непродуктивность и нефтенасыщение не доказаны. Word-таблицы ограничены печатным полем A4 landscape с одинаковыми grid/cell/tblW и полями безопасности.
- PRINT-STYLE-01: enhanced interpretation PDF теперь рисует Wh/Bh/Ch как фактические scatter-точки без соединяющих линий; используется общий extrema-aware point budget, log invalid values не отображаются. Проверяются PDF/Qt primitive, dense/invalid cases и неизменность исходных массивов.
- PRINT-STYLE-01: standard/OPUS PDF и PNG preview отображают обычные непрерывные кривые и их легенды с одинаковыми solid/dash/dot/dash-dot/dash-dot-dot штрихами; цвет не является единственным кодом. Ratio-series сохраняют точечную семантику. Проверяется векторный PDF, Qt отрисовка и source immutability.

- GASCTX-RPT-01: точечные газовые события нулевой длительности теперь имеют векторную глубинную засечку в печатной колонке с monochrome-safe solid/dash/dot, вместо нулевой высоты; в легенде сохранены точная глубина и ID, данные не изменены. Засечки остаются на точной глубине, принадлежат только одной странице и печатаются поверх интервальных заливок. Регрессии включают Qt, seam ownership и векторный PDF с проверкой относительно фактической рамки.

- PRINT-STYLE-01: единый visual profile проверяет конечность числовых значений типографики и размеров печатного макета до QPainter/Office; NaN, ±Infinity, bool и строковые значения отклоняются, существующая геометрия и исходные данные не меняются. На проверке в отдельной ветке.
- RPT-ANN-01: двухскважинные интеграционные тесты проверяют изоляцию аннотаций при сохранении и повторном открытии JSON/GEolog Package, смене tablet layout и подписанном PDF-экспорте. Исходные кривые и глубины остаются неизменными. [PR #538](https://github.com/07Rinat07/GEOLOG_GASRATIO_Pixler/pull/538), на проверке.
- RPT-ANN-01: глубинная аннотация точно на внутреннем стыке PDF-страниц рисуется только на следующем листе; последняя глубина остаётся на финальном листе. Подсветка интервала без положительного пересечения с листом не рисуется. Preview и исходные LAS/GTI данные неизменны. [PR #536](https://github.com/07Rinat07/GEOLOG_GASRATIO_Pixler/pull/536), на проверке.
- RPT-ANN-01: API интерпретационного PDF с паспортом отклоняет аннотации чужой скважины, набора LAS или report composition **до начала export transaction**. Неизменные принадлежащие текущей композиции аннотации проходят без изменения геологических данных или формата. PR #534 (до CI и merge — на проверке).

- REPORT-I18N-01: Print Center сохраняет независимый RU/KK/EN для инженера и формы и применяет его к preview, принтеру, PDF, изображениям, SVG и Passport планшета/кривых. Рабочий вид и авторские подписи сохраняются. Unicode preflight проверяет печатаемые колонки; SVG освобождает файл перед атомарной заменой на Windows. Старые настройки используют язык UI.

- Геологический отчёт: независимый язык RU/KK/EN для preview/PDF/DOCX/XLSX со снимками сохранённых переводов описаний, ЛБА и стратиграфии.

- REPORT-I18N-01/PRINT-STYLE-01: общий независимый от UI selector обслуживает standard/ОПУС/C1–C5 preview, PDF/system print, DOCX/XLSX и PDF Passport. Реквизиты читаются и сохраняются по output-language key с существующей проверкой report profile; другие языковые шапки сохраняются. Диалоги остаются на языке UI, выбор перерисовывает готовый report без пересчёта. 18 production save/reopen scenarios проверяют реальные exports, языковые поля и source invariants; ramp regressions сохранены.

- REPORT-I18N-01/PRINT-STYLE-01: единый языковой пакет разгонки C1–C5 добавляет независимый от UI RU/KK/EN selector для preview/PDF/system print; component heading, quality warnings и built-in time-axis labels локализованы. Выбор перерисовывает текущий результат без пересчёта. Canonical audit strings, unknown client text, vendor axes и числовые результаты сохраняются. 144 actual exports и 18 production workspace cases после save/reopen проверяют полный output и все пары языков.

- PRINT-STYLE-01: Разгонка C1–C5: HTML, PDF и системная печать используют общие реквизиты и paginator, повторяемый локализованный подвал и profile thin/strong rules. Полные значения, пустая дата, расчёты, component dash keys и исходные массивы сохраняются; добавлена многостраничная PDF/QPrinter приёмка RU/KK/EN при 72–600 DPI.

- PRINT-STYLE-01: единый Masterlog rules package подключает thin/strong weights к геологическим колонкам, описаниям и swatch frames; inspection callouts используют critical/page/text palette с прежним alpha. Смысловые цвета пород, кальциметрии и интенсивности ЛБА сохраняются. 495 actual PDF cases, 27 production reopen exports и девять saved override cases проверяют physical DPI, геометрию и source invariants.

- PRINT-STYLE-01: единый Office package подключает table/caption typography к универсальному DOCX, thin/strong rules к общим Word-таблицам, body/title typography к Excel-сводке и footer typography/colour ко всем листам геологического XLSX. Цвет подвала нормализуется для корректного reopen. 54 production RU/KK/EN exports проверяют default/custom/large и colour/grayscale profiles; значения, геометрия колонок и print scale сохраняются.

- PRINT-STYLE-01: единый пакет типографики Masterlog подключает table/caption/body roles к заголовкам колонок, легендам кривых, стратиграфии, ЛБА, описаниям, интерпретациям, выноскам и SVG-подписям. Bounded fitting сохраняет прежние области и mm font quantization; явные стили и source data не меняются. 360 real PDF scenarios и 18 A4/A3/roll exports после reopen покрывают общий профиль.
- PRINT-STYLE-01: оставшаяся типографика standard/OPUS interpretation PDF объединена в общий профиль — title/subtitle, пустые панели и candidate codes. Shared physical-point fitting сохраняет полный текст внутри прежних областей при увеличенных размерах и 72–600 DPI, восстанавливая painter state. Standard depth heading использует caption role; source arrays, candidate identity, marker geometry и пагинация сохраняются.
- PRINT-STYLE-01: оставшееся оформление preview интерпретационного отчёта объединено в общий visual profile. Заголовки панелей/геологии, шкалы Wh/Bh/Ch и Pixler, легенды кривых, пустые состояния и коды маркеров используют semantic typography и измеряемый fitting; фоны, сетки, рамки и halos используют neutral palette. Полные RU/KK/EN подписи, фактические шкалы, цвета кривых/фаз, marker geometry и source arrays сохраняются; package reopen и увеличенные профили покрыты регрессиями.
- PRINT-STYLE-01: легенда типов флюида в preview интерпретационного отчёта использует caption typography и text palette общего профиля. Unicode font выбирается по полному коду и локализованной подписи вместо фиксированной английской строки; измеряемый fitting сохраняет полный текст. Все пять phase keys, формы, цвета и позиции маркеров, результаты и исходные данные сохраняются.
- PRINT-STYLE-01: шкалы глубины preview интерпретационного отчёта используют section/table typography и semantic palette общего профиля. Полные локализованные заголовки и signed/long numeric labels подгоняются по измеренным bounds; координаты всех major/minor ticks, выбранные глубины и исходные данные сохраняются. RU/KK/EN default/custom/large и production reopen покрыты регрессиями.
- PRINT-STYLE-01: заголовок и поясняющий подвал preview интерпретационного отчёта используют title/footer typography и text/text_secondary общего visual profile. Измеряемая подгонка сохраняет полный RU/KK/EN текст в прежних областях при увеличенных шрифтах; production previews после reopen сохраняют исходные массивы и результаты интерпретации.
- PRINT-STYLE-01: заголовок дорожки газового контекста использует table typography общего профиля. Standard, OPUS и preview измеряют тем же шрифтом, которым рисуют полный локализованный текст; PDF physical-point adapter сохраняет размеры при 72–600 DPI. Коды событий, глубины, registry и source data сохраняются.
- PRINT-STYLE-01: легенда газового контекста использует section/caption typography общего профиля. Измеренная высота локализованного заголовка применяется к PNG layout и PDF pagination; полные ID, глубины и подписи событий сохраняются. RU/KK/EN PDF при 72–600 DPI, PNG и dense multi-page regressions покрывают default/custom/large typography без изменения registry и source data.
- PRINT-STYLE-01: обычный подвал Masterlog и подвал с реквизитами используют footer typography общего профиля вместо fixed/table размеров. Шапка сохраняет table typography; номер страницы измеряется тем же footer font. RU/KK/EN PDF при 72–600 DPI и controlled/legacy A4/A3/roll после reopen покрыты регрессиями; существующая Qt quantization и геометрия сохраняются.
- PRINT-STYLE-01: автоматическая зона реквизитов и подвал Masterlog выбирают общий Unicode font stack по фактическому полному тексту до измерения и сокращения. Сохранены размеры, жирный wordmark, геометрия и compact footer contract; RU/KK/EN PDF при 72–600 DPI и A4/A3/roll после reopen покрыты регрессиями.
- PRINT-STYLE-01: depth groups диаграммы Haworth/Pixler различаются формой заполненного маркера и стилем линии, включая обе легенды. Цвета глубин и координаты измерений сохранены; Pixler profiles используют единый vector path и маркеры исходных ratios. RU/KK/EN grayscale PNG/vector PDF regressions проверяют все шесть keys, исходные координаты и восстановление painter brush/pen.
- PRINT-STYLE-01: диаграмма Haworth/Pixler использует title/section/body/caption/footer typography общего профиля. Измеряемый fitting сохраняет полный текст внутри существующей геометрии; physical-point adapter сохраняет размеры при изменении DPI. RU/KK/EN PNG/PDF default/custom/max-size и пустые состояния покрыты регрессиями, измерения и исходные данные не меняются.
- PRINT-STYLE-01: фон, текст, сетка и рамки корреляционной диаграммы Haworth/Pixler используют общую палитру visual profile. Цвета глубин, точки парных измерений, профили Pixler, геометрия и physical typography сохраняются. Реальные PNG/PDF RU/KK/EN с default/grayscale/custom palette покрыты регрессиями.
- PRINT-STYLE-01: корреляционная диаграмма Haworth/Pixler использует общий physical-point font adapter в PDF/system print. Устранено повторное увеличение текста с DPI; прежние размеры, PNG preview, парные измерения, профили глубин и исходные массивы сохранены. RU/KK/EN QPdfWriter/QPrinter при 72–600 DPI покрыты реальными PDF-регрессиями.
- PRINT-STYLE-01: растровая диаграмма C1–C5 отчёта газовой смеси использует общий типографический профиль для заголовка, шкал, легенды и оси времени. Unicode stack выбирается по фактическому label; измеряемый fitting сохраняет полный текст при увеличенных размерах. RU/KK/EN default/custom/max-size regressions сохраняют геометрию диаграммы, line patterns, числовые результаты и исходные данные.
- PRINT-STYLE-01: временные кривые C1–C5 отчёта газовой смеси различаются стилем линий и при чёрно-белой печати. Легенда использует те же цвета, толщины и line patterns; QPainterPath сохраняет координаты отсчётов и непрерывный рисунок штрихов. RU/KK/EN PNG и existing PDF regressions проверяют совместимость; числовые результаты не меняются.
- PRINT-STYLE-01: геологический PDF сохраняет явные размеры заголовков из общего visual profile вместо Qt relative heading adjustment. Default body font также использует профиль. Реальные PDF RU/KK/EN с default/custom typography проверяют title/section/body/table размеры, полный текст заключений и сохранность исходных массивов; Office-контракт сохраняется.
- PRINT-STYLE-01: обычные tablet header/footer используют общий physical-point font adapter и profile card_padding_pt. Диапазон измеряется своим body font, подвал выбирает Unicode stack по brand и localized page text. Исправлена DPI-зависимость reserved gaps/метрик; QPdfWriter/QPrinter PDF RU/KK/EN при 72–600 DPI покрыты регрессиями, pixel preview/pagination/source data сохраняются.
- PRINT-STYLE-01: шкала глубин, текст шапки, пустые слоты изображений, образцы литологии и простой подвал Masterlog используют общий Unicode print font stack. Сохранены profile typography, явные размеры/bold, numeric tick geometry, searchable brand и пользовательские font family/style аннотаций. PDF DPI 72–600 и RU/KK/EN reopen exports покрыты регрессиями.
- PRINT-STYLE-01: инспекционные выноски и подписи глубинных SVG-символов Masterlog используют общий Unicode print font stack по фактическому сохранённому тексту. Сохранены 5.5/6.0 pt, point/interval anchors, scope формы/колонки/глубины, геометрия и assets. PDF RU/KK/EN, DPI 72–600 и A4/A3/roll после reopen покрыты регрессиями.
- PRINT-STYLE-01: подписи стратиграфии и ЛБА Masterlog используют общий Unicode print font stack по фактическим code/name/color/type labels. Сохранены 5.5/5.0 pt, повороты, геологические интервалы, rank lanes, палитра и символы интенсивности. PDF RU/KK/EN, DPI 72–600 и A4/A3/roll после reopen покрыты регрессиями.
- PRINT-STYLE-01: заголовки колонок и labels легенд кривых Masterlog используют общий Unicode print font stack по фактическому тексту, включая диапазон и UOM привязанного канала. Сохранены 6.5/4.6 pt, повороты, выравнивание, line/point keys, единицы и source metadata. RU/KK/EN, DPI 72–600 и A4/A3/roll после reopen покрыты регрессиями.
- PRINT-STYLE-01: описания пород, описания проб и заключения по пробам Masterlog выбирают общий Unicode print font stack по фактически выводимому локализованному тексту. Сохранены размеры 6.5/6.0 pt, rich-text alignment, переносы, fitting/clipping и геологические записи; PDF RU/KK/EN и project reopen покрыты регрессиями.
- PRINT-STYLE-01: литологическая легенда и ЛБА Masterlog используют общий Unicode font resolver для фактически выводимых заголовков, названий и пустого состояния. Смена экранного шрифта не подменяет печатный стек; сохранённый размер в миллиметрах, цвета и геологические условные обозначения сохраняются.
- PRINT-STYLE-01: C1–C5 отчёт газовой смеси получает shared palette/typography и canonical wordmark; служебный generation timestamp остаётся только в audit. Neutral raster chrome использует общий профиль, component colours и временные линии сохраняются. Общий rich-text font adapter сохраняет явные CSS размеры заголовков в PDF без потери inline formatting.
- PRINT-STYLE-01: титульный лист interpretation PDF/system print использует shared title/subtitle/body/caption typography вместо отдельных фиксированных portrait/landscape размеров. Control cells, title/subtitle и approvals резервируют измеренную высоту; context labels переносятся. Explicit measured line pitch устраняет Windows overlap; context rows получают индивидуальную высоту. Реквизиты, подписи и данные сохраняются, physical DPI contract остаётся общим.
- PRINT-STYLE-01: текстовая часть interpretation PDF/system print измеряется в физических пунктах на 72-DPI layout device вместо screen DPI. Заголовки, основной текст и таблицы используют shared typography; повторяемые table headers, полный текст и compact oversized-row fallback сохранены. Inline bold/italic, links и superscript/subscript не теряются.
- Windows quality gate: четыре MainWindow navigation сценария запускаются по одному на процесс после наблюдённого Qt/pyqtgraph access violation в длинном общем shard. Ни один тест не пропускается; любой assertion/native failure по-прежнему останавливает gate.
- PRINT-STYLE-01: все шрифты титульного листа interpretation PDF/system print используют общий physical-point adapter. На 300/600 DPI заголовки и реквизиты больше не увеличиваются повторно; физические размеры и положение текста сохраняют baseline 72 DPI. Компактный/широкий макет, ручные поля, явная дата и выбранный интервал сохраняются.
- PRINT-STYLE-01: легенды кривых standard/OPUS PDF используют readable caption size и переносы полных labels/units/p5/p95. Максимальная высота page-local легенд учитывается при разбиении глубины; glyphs выровнены с первой строкой. Значения, source metadata, цвета и существующая point/line policy сохраняются.
- PRINT-STYLE-01: легенда типов флюида и её пояснение в enhanced/OPUS PDF используют caption typography, переносы и измеренную высоту. Все пять кодов, названия и glyphs сохраняются; место резервируется до пагинации. Пояснение различает p5–p95 обычных дорожек и фиксированные шкалы газовых отношений; source/classification не меняются.
- PRINT-STYLE-01: пояснения standard PDF и OPUS PDF без fluid markers, а также сообщения пустых cuttings/LBA дорожек используют общий caption size. Высота пояснения измеряется до построения страниц, сохраняя полный текст над подвалом при изменении типографики. Candidate marker micro-text и curve legend layout остаются отдельными этапами.
- PRINT-STYLE-01: внутренние подписи ratio шкал PDF используют readable caption typography. Endpoint labels сохраняются и при тесной дорожке размещаются в двух строках; промежуточная подпись выводится только без перекрытия. Общая шапка Wh/Bh больше не рисуется дважды. Шкалы, grid ticks и source/reference curves сохраняются.
- PRINT-STYLE-01: все оставшиеся font calls standard/enhanced interpretation PDF используют DPI-compensated point fonts. Размер title/legend/marker text стабилен относительно 72 DPI; depth/percentage axes получают table/caption profile roles. Source/reference lines сохраняют физическую толщину при 300/600 DPI; числа, цвета, dash style и source semantics сохраняются.
- PRINT-STYLE-01: PDF track headings используют shared typography и DPI-correct point fonts; neutral structural rules получают thin/minor/strong hierarchy. Ratio headings резервируют место над внутренней шкалой; curve/classification и legacy PNG sizing сохранены.
- PRINT-STYLE-01: neutral palette standard/OPUS PDF chart adapters переведена на shared visual profile; series/candidate semantics и geometry сохранены. Real PDF regressions покрывают RU/KK/EN, A4 portrait/landscape и colour/grayscale profile substitution.
- PRINT-STYLE-01/geology legends: рамки, фон, подписи и caption/table typography геологических легенд interpretation PDF/PNG используют общий visual profile. PDF/system-print font sizes больше не масштабируются повторно при высоком DPI; измерение и рисование согласованы. Каталожные lithology/LBA цвета, штриховки и интенсивности сохраняются; физическая приёмка остаётся отдельной.
- GASCTX signed-depth acceptance: регрессии подтверждают transactional editor → JSON/package reopen → выбранные standard/OPUS → HTML/PDF, оба Word и Excel для отрицательных MD/TVD/TVDSS на RU/KK/EN. Границы, ID, измеренный TG и ручной QC сохраняются; неверные analysis bounds/axis отклоняются без мутации. Production validation/classification не менялись; физическая приёмка остаётся отдельно.
- GASCTX/REPORT-I18N client identities: HTML/PDF и оба Word-экспорта теперь показывают ID события рядом с общим short code и локализованным названием. XLSX и все остальные клиентские таблицы используют те же RU/KK/EN type/impact labels; числовые depth/TG/QC ячейки, registry и internal audit не меняются.
- PRINT-STYLE-01/gas context: standard/enhanced PDF и PNG/HTML preview получили общую дорожку эффективного газового контекста с registry priority, текстовыми кодами и чёрными рамками. RU/KK/EN легенда сохраняет тип, ID и глубины события, переносит длинные ID и пагинирует большие списки; source curves и политика классификации не меняются.
- PRINT-STYLE-01/Masterlog grid: рамки колонок, основные/второстепенные линии сетки и подписи глубин используют общие semantic colours, physical rule weights и table typography. Сохранённые visibility/alpha/divisions и физическая шкала глубины не меняются.
- PRINT-STYLE-01/standard PDF grayscale candidates: standard interpretation charts now preserve full candidate objects to the painter boundary and add shared fluid shape + short code beside prospective bands. Fluid type therefore remains readable in monochrome/grayscale output instead of depending on amber band colour alone; classification/source data are unchanged.
- PRINT-STYLE-01/Masterlog chrome: renderer-owned фон страницы, рамки, сетка, заголовки, нейтральный текст, placeholders и служебные заливки Masterlog теперь получают semantic roles из общего `ReportVisualProfile`. Явные цвета шаблона, литология/стратиграфия, LBA, пользовательские стили кривых и annotation/callout semantics не переопределяются. Regression подменяет профиль и проверяет реальные QPainter pen/fill paths.
- PRINT-STYLE-01/Masterlog curve legends: рядом с mnemonic/range теперь печатается образец фактической линии (solid/dash/dot/dash-dot) или point glyph по общему renderer predicate; подпись включает unit привязанного канала. Vendor mapping и saved curve styles сохраняются, отсутствующим каналам key/unit не выдумывается. Отдельная зона образца ограничена своей ячейкой и различима при чёрно-белой печати.
- PRINT-STYLE-01/Masterlog header defaults: фон и рамки страницы/шапки, default text, линии, пустой слот логотипа и оформление легенд литологии/ЛБА используют общий visual profile. Сохранённые цвета, размеры шрифта и толщина линии имеют приоритет; формы, исходные данные и условные обозначения не переписываются.
- PRINT-STYLE-01/table print contract: geology interpretation XLSX table sheets now repeat the header row and interval column, use A4 landscape at physical 100% with horizontal pagination instead of shrinking wide engineering tables to one page, reserve a readable wrapped header height, and carry the canonical wordmark/page footer. Existing shared profile fills/fonts, alternating rows, numeric alignment and typed cell values remain unchanged.
- PRINT-STYLE-01/header-footer asset contract: паспорт скважины теперь предлагает customer/contractor logos только из project Logo Catalog; новый raw image asset нельзя назначить напрямую даже через controller API. Существующая legacy raw-logo ссылка допускается неизменённой для backward compatibility, пока оператор явно не перевыберет логотип. Канонические footer/page/document/status/confidentiality и bounded long-text contracts остаются общими для уже интегрированных export paths.
- PRINT-STYLE-01/document-control acceptance: канонический план сверен с уже интегрированными interpretation, generic и Masterlog путями. Один `ReportDocumentControl` contract покрывает project/well, фактический output interval, document/revision/status и approvals при наличии данных; report date остаётся строго explicit-only, а acquisition/vendor/passport dates и generation timestamp не подменяют клиентские реквизиты. Новая renderer-логика не добавлялась: closure опирается на существующие RU/KK/EN save/reopen/export regressions.
- PRINT-STYLE-01/wordmark contract: полный canonical wordmark приложения закреплён за единым source-of-truth в `geoworkbench.brand`; regression запрещает повторный hard-code полного названия в production Python вне `brand.py`, сохраняя общий профиль для PDF/Masterlog/DOCX/XLSX.
- PRINT-STYLE-01/polished Word profile: обложка, narrative blocks и таблицы оформленного interpretation DOCX теперь берут canonical wordmark, semantic colours, typography, borders и fills из общего `ReportVisualProfile` вместо локальной OOXML-палитры. Добавлен production regression с подменённым профилем, проверяющий фактические цвета, размеры, заливки и границы внутри DOCX.
- PRINT-STYLE-01/Word footer: ordinary interpretation, polished interpretation и generic DOCX используют один footer adapter с canonical wordmark и локализованными PAGE/NUMPAGES. Polished/generic повторяют сохранённые реквизиты документа; обе секции polished явно подключают общий подвал без сброса нумерации. Длинная строка ограничена 96 символами и отдельной высотой при сохранении полного текста в body; нижние поля резервируют место. В interpretation package восстановлена явная связь с styles.xml для применения общих стилей. Дата и generation audit не выводятся в подвал.
- PRINT-STYLE-01/interpretation footer: PDF и системная печать standard/OPUS повторяют номер документа, ревизию, статус и конфиденциальность из общего snapshot на каждой странице. Дополнительная строка резервируется вне графиков и таблиц только при наличии реквизитов; длинный текст сокращается по ширине, номер страницы сохраняет отдельное место. Шрифт подвала имеет стабильный физический размер при 72–600 DPI; дата и generation timestamp в подвал не выводятся. Если геологическая легенда не помещается рядом с графиками, все символы переносятся на отдельные страницы после графиков вместо молчаливого удаления; режим HIDE сохраняется.
- PRINT-STYLE-01/Masterlog layout: формы с заполненными реквизитами документа автоматически получают отдельную зону под пользовательской шапкой и компактный подвал. Выбранный интервал повторяется на каждой странице A4/A3/roll, дата выводится только явно введённая; pagination резервирует обе зоны, а последняя неполная страница сохраняет масштаб глубины. Длинный текст ограничен зоной; legacy формы без реквизитов сохраняют прежнюю геометрию.
- PRINT-STYLE-01/generic XLSX: добавлен печатный лист реквизитов проекта/скважины, выбранного интервала и явно привязанной формы Masterlog. Generic и interpretation используют единый Excel adapter; дата остаётся только явно введённой, formula-like тексты защищены. Data/Parameters используют shared visual profile, alternating fills, numeric alignment, повторяемый print header и canonical footer с номерами страниц; числовые данные и состояния каналов сохраняются.
- PRINT-STYLE-01/generic HTML/DOCX: добавлена общая зона реквизитов проекта/скважины и выбранного интервала. Явно привязанная форма Masterlog передаёт сохранённые номер, ревизию, статус, согласования, конфиденциальность и дату после reopen; смена ревизии требует повторного разрешения отчёта. Shared visual profile и canonical wordmark применяются в обоих форматах; Word получает footer PAGE/NUMPAGES и повтор табличного header, длинные footer values ограничены при сохранении полного текста в body. Исправлено XML-экранирование названия приложения в DOCX metadata.
- PRINT-STYLE-01/Masterlog: в данные формы и динамические поля шапки добавлены номер документа, ревизия, статус, явная дата отчёта, подготовил/проверил/утвердил и конфиденциальность. Реквизиты сохраняются отдельно для каждой формы, доступны при принятом паспорте скважины и выводятся в PDF после reopen; пустые значения не создают технических placeholders и не наследуют даты LAS.
- PRINT-STYLE-01/document-control: PDF и Word cover используют общий immutable локализованный snapshot реквизитов. Excel получает печатный лист «Реквизиты», включая сохранённую шапку Composer текущего языка/профиля после reopen. Выбранный интервал приоритетнее устаревшей подписи; дата выводится только после явного ввода, generation timestamp не попадает в клиентскую шапку. Formula-like тексты остаются literal cells.
- PRINT-STYLE-01: геологические HTML/PDF и XLSX, общие DOCX helpers и простая планшетная шапка/подвал используют общую палитру и типографику печатного visual profile. Геологический PDF и планшетный подвал показывают канонический wordmark; подвал сохраняет место для номера страницы. XLSX получает чередующийся фон и числовое выравнивание без изменения данных.
- RPT-COMP-01: Final Report Composer сохраняет порядок и видимость разрешённых глубинных графических колонок. Флажки и «Выше/Ниже» управляют одним snapshot в preview/PDF/system print, скрытая колонка сохраняет позицию при reopen; legacy v37 получает прежний стандартный/OPUS порядок. Settings входят в Report Passport без изменения dataset fingerprint, исходных кривых и расчётов. Заметки скрытых колонок не переносятся на соседние. Диалог макета прокручивается на небольшом экране.
- PERF/diagnostics: POSIX snapshot учитывает текущий наблюдаемый RSS как нижнюю границу пикового RSS. Независимое чтение OS counters при росте памяти больше не выдаёт `peak < current`; Windows API и значения импортируемых данных не меняются. Исправление выявлено полным локальным прогоном и проверяется детерминированными counter fixtures.
- RPT-ANN-01/storage: версия схемы сохранённой report annotation проверяется как строгое целое число; `true` и `1.0` больше не принимаются за v1. Повреждённый проект получает `ProjectFormatError`; валидные v37 JSON/package остаются совместимыми. Каноническая очередь сверена с main: narrative controls интегрированы, annotation renderer/editor уже реализованы и требуют остаточной сквозной приёмки.
- RPT-COMP-02 narrative controls: Final Report Composer теперь сохраняет отдельные Include/Hide-флаги для Executive summary и Conclusion в renderer-neutral composition. Выбор переживает save/reopen, старые project v37 без новых ключей остаются совместимыми с visible=true, а preview/PDF/system print используют один и тот же resolved identity без удаления сохранённого текста.
- RPT-PRINT-PAGE-01 / RPT-GAS-VIS refinement: полная геологическая легенда, методика «Пояснения к графикам» и depth-графики теперь разделены на самостоятельные page zones в PDF/system print; FULL-режим печатает отдельную полную legend section и использует только компактное повторение на chart pages. Gas-ratio/Haworth/Pixler/OPUS scatter стал плотнее и мельче при сохранении marker-only geometry, без коротких отрезков/тире и без длинных overlap-цепочек; source curves, расчёты и classification не меняются.
- RPT-COMP-01 foundation: выбранные orientation, print order и Auto/Show/Hide для шламограммы/ЛБА теперь образуют renderer-neutral `InterpretationReportComposition`, сохраняются по `dataset_id` в project format v37, переживают JSON/`.geologpkg` save/reopen и восстанавливаются в PDF/system-print dialog и preview. Старые v36 проекты мигрируют с пустой composition без догадок; source LAS, расчёты и geology не изменяются.
- REPORT-I18N-01 Office/PDF-print slices: выбранный RU/KK/EN теперь явно проходит из interpretation workspace в XLSX/DOCX и PDF/system-print boundaries. Polished Word cover, export progress/validation, report depth-range validation, PDF runtime failures, physical-print validation и Unicode preflight используют выбранный язык без скрытого русского fallback; численные series, source LAS и classification не меняются.
- RPT-GAS-VIS-02: gas ratio/Haworth/Pixler/OPUS presentation переведён на настоящий marker-only scatter во всех основных renderer paths. Уменьшен круглый marker, убран outline/connect geometry, добавлен отдельный finite-observation LOD и density-bounded sampling для TabletView, whole-well preview, PDF/print и Masterlog, чтобы плотные 0.1–0.2 м измерения образовывали облака точек, а не вертикальные «червяки»/отрезки.
- PERF-07 numeric LAS fast path: gate #2347 локализовал 4.635 s из 4.636 s parse-времени внутри lasio.read. Для обычного unwrapped LAS 1.2/2.x с одной whitespace ASCII-секцией importer теперь пробует строгий numpy.loadtxt matrix path после lasio header parsing; column count и NULL semantics проверяются, а wrapped/comma/malformed/unsupported layouts автоматически возвращаются к прежнему полному lasio.read.
- PERF-07 parse profiling: post-merge Release gate #2304 подтвердил падение Dataset materialization с ~14.09 s до 184 ms после one-shot `LASFile.data`; новым доминирующим этапом стал `lasio parse` ~5.16 s из ~6.15 s import. `las.import.performance` и M-1 benchmark теперь отдельно измеряют подготовку decoded stream, `lasio.read` и извлечение depth index без изменения parser options, source LAS или Dataset semantics.
- RPT-GAS-VIS-01: Haworth/WH-BH-CH, C1/C2…C1/C5, изомерные отношения, Pixler и OPUS ratio-series теперь отображаются как дискретные точки без соединяющей линии в TabletView, tablet print/PDF, Masterlog и интерпретационных HTML/PNG/PDF-графиках. Обычные глубинные TG/C1–C5/normalized gas и C1–C5 ramp сохраняют линии, `*_REL` — специализированный 100%-stack. Это presentation-only изменение: исходные LAS, расчётные значения, p5–p95 и интерпретационные алгоритмы не изменяются.
- PERF-07 LAS matrix reuse: Release gate #2301 показал, что 13.89 s из 14.09 s Dataset materialization уходят на извлечение curve values; field diagnostics Maksat M-1 подтвердил 18.73 s materialization из 24.84 s import. Importer теперь материализует computed lasio positional data matrix один раз на весь импорт вместо повторной пересборки для каждой кривой, сохраняя positional duplicate-mnemonic access и mnemonic fallback.
- PERF-07 materialization profiling: после Release gate #2299 Dataset materialization подтверждена как крупнейшая LAS import-фаза (14.26 s против 5.96 s lasio parse). Production `las.import.performance` и end-to-end benchmark теперь разделяют materialization на setup, curve values, canonical inference, semantic resolution, CurveData/store и headers, чтобы следующий оптимизационный slice адресовал измеренный bottleneck без изменения импортных данных.
- PERF-07 import phase baseline: Windows Release gate #2297 подтвердил доминирование LAS import (12.48 s против 0.63 s первого render; scroll/zoom 60/110 ms). End-to-end runner теперь переносит в JSON существующие production checkpoints source/lasio parse/Dataset/report и RSS по каждой фазе, чтобы следующий оптимизационный slice выбирался по измеренному bottleneck без нового parser/storage abstraction.
- PERF-07: добавлен изолированный end-to-end benchmark формы Maksat M-1 (27 500 строк, 351 data curve, 16 видимых дорожек) для production LAS import → первого TabletView render → scroll/zoom. Structural gate требует один initial full rebuild и запрещает full rebuild при viewport navigation; Windows quality сохраняет JSON artifact. Существующий `tablet.render.full.finished` расширен duration и RSS checkpoints, чтобы synthetic baseline и field diagnostics измеряли одну production boundary без изменения LAS, расчётов или renderer semantics.
- GASCTX-RPT-01: интервалы Gas Context теперь принимают конечные отрицательные глубины, необходимые для TVDSS, сохраняя проверку порядка кровля/подошва и отдельную неотрицательную валидацию TG/QC. Редактор использует симметричный bounded engineering range; project format v36 не меняется. Добавлены regressions для registry/editor, save/reopen, standard report + XLSX и отдельного OPUS path на отрицательной TVDSS.
- RPT-GEO readability: легенда интерпретационных графиков теперь повторяет расшифровки над каждой страницей в одном месте и разделяет литологию, тип, интенсивность и цвет ЛБА. СЖ/О получили явные legacy-расшифровки без изменения классификации. Газовые и геологические заголовки переносятся с расчётом высоты общей шапки, включая шламограмму + ЛБА; шкалы и кривые не перекрываются. Перед графиками добавлены пояснения к используемым параметрам и формулы Haworth/Pixler/DEXP/OPUS; OPUS screening сохраняет свой компонентный базис. Большие каталоги продолжают использовать отдельные страницы.
- RPT-QA: итоговые fluid-phase headlines и графические markers теперь используют единый bounded RU/KK/EN contract из пяти формулировок: неопределённый УВ-флюид, жидкая УВ-фаза, признаки лёгкой нефтяной фазы, жидкая фаза с альтернативой лёгкая нефть/газоконденсат и газовая УВ-фаза. Каждая фаза имеет один shape/color/code; легенда объединяет нефтяные подтипы. Только явно известные hypothesis codes получают определённую фазу; mixed oil/gas, water-dissolved gas и неизвестные коды остаются неопределёнными. Исходные hypothesis codes, evidence и область расчёта сохраняются отдельно от видимого текста в HTML metadata, DOCX custom XML и скрытом XLSX audit sheet, включая подавленных кандидатов; длинные Unicode evidence не обрезаются и не превращаются в Excel formulas. Детальные OPUS/Газомер class codes, votes и source labels остаются в evidence/audit.
- RPT-DEPTH precision: автоматически подставленные верхняя и нижняя границы сохраняют точные глубины LAS при округлении полей ввода. Граничные измерения остаются в выбранном диапазоне; print preview использует исходные границы расчёта вместо повторного чтения округлённого текста титула.
- RPT-DEPTH-01: в интерпретации добавлен выбор всей скважины или интервала глубин до GasRatio/Pixler/OPUS. Фон, кандидаты, классификация и статистика используют выбранные строки; preview, PDF/печать, HTML, DOCX и XLSX показывают ту же область с соответствующей литологией и ЛБА. Источник LAS сохраняется; новые расчётные кривые пусты вне области, существующие значения вне неё остаются. Неверный/пустой интервал и временная ось отклоняются; смена скважины/dataset/оси сбрасывает выбор.
- RPT-GEO preview: PNG canvas увеличивается под динамическую легенду, сохраняя прежнюю высоту depth plot даже для большого каталога длинных обозначений; устранено сжатие/отрицательная высота графика при переполнении легенды.
- RPT-GEO legend overflow: метрики легенды привязаны к реальному Unicode font и PDF/print device; отдельная строка ограничена с явным многоточием, большие каталоги переносятся на дополнительные страницы без потери обозначений и без вытеснения depth plot. Windows animation/calcimetry GUI regressions запускаются в отдельных процессах после native crash на границе общего shard.
- RPT-GEO legend acceptance: полная геологическая легенда теперь измеряет высоту строк по фактическому word-wrap длинных RU/KK/EN labels; добавлены grayscale-safe и first/continuation multi-page regressions, чтобы легенда не обрезалась и не резервировалась дважды.
- RPT-GEO dynamic legends: interpretation screen preview и PDF/system print теперь строят legend snapshot только из реально используемых lithology/LBA symbols выбранного report interval. Базовый first/full и continuation/compact layout заменён расшифрованными секциями над каждой chart-page; используются существующие Masterlog lithology patterns и LBA intensity/type contracts с RU/KK/EN labels и grayscale-safe code/pattern/shape fallback.
- RPT-GEO preview acceptance: экранный whole-well preview теперь использует тот же immutable geology snapshot, shared cuttings/LBA painters и Auto/Show/Hide composition, что PDF/system print. Выбор geology visibility перед экспортом/печатью немедленно синхронизирует preview; добавлена regression-матрица для multi-page partial/empty geology без ложных page-local empty-state.
- RPT-GEO visibility: для колонок «Шламограмма» и «ЛБА» в interpretation PDF/system print добавлены независимые режимы Auto/Show/Hide. `Show` резервирует и рисует колонку даже при полном отсутствии geology и выводит локализованное «Нет данных»; при частичной geology пустые depth-gaps остаются пустыми без ложного empty-state. Выбранные presentation-настройки входят в Report Passport render options и не меняют GasRatio/Pixler/OPUS series или classification.
- RPT-GEO provenance: interpretation PDF export теперь атомарно пишет Report Passport с отдельным depth-scoped `geology-snapshot`/`geology_sha256`; geology edit меняет этот fingerprint, но не `dataset_sha256` и gas-series fingerprints. Time/relative-time indexes не выдаются за depth geology provenance.
- RPT-GEO: GasRatio/Pixler/OPUS interpretation PDF/system print теперь могут автоматически получать immutable snapshot текущих проб шлама и ЛБА из `Well.cuttings` (включая материализованные из LAS) и рисовать синхронизированные по глубине узкие колонки «Шламограмма»/«ЛБА» только при наличии данных; расчётные series и классификация не изменяются.
- RPT-DATE: в GasRatio/Pixler/OPUS interpretation report блок даты по умолчанию теперь не выводится вообще; автоматический `generated_at` и часы/минуты удалены из client-facing HTML, PDF/system print, обычного и polished DOCX, readable XLSX, но timestamp сохраняется в report model для audit/provenance. После явного ввода пользователем блок даты появляется в document-control зоне.
- Tablet/UI: изменение, resize, Undo/Redo и переключение интерпретаций теперь обновляют interval graphics внутри существующего interpretation `PlotWidget`; полный TabletView rebuild выполняется только при структурном изменении набора interpretation-треков. Incremental path синхронизирует высоту заголовков, перестраивает cuttings-description frames при изменении lane topology и обновляет geometry/anchors canvas-аннотаций, поэтому зависимые overlay/layout-слои остаются согласованными без лишнего native Qt/pyqtgraph пересоздания.
- RPT-QA: generic HTML/DOCX report headers больше не показывают `technical_name` рядом с пользовательским названием; физические RU/KK/EN labels и unit остаются видимыми, а source mnemonic сохраняется только в `ReportDocumentColumn.technical_name` для audit/provenance. H2S/CO2/N2 получили физические локализованные названия; неизвестные available/unavailable-каналы — нейтральный placeholder; совпадающие физические headers, включая collision index↔curve, различаются локализованным `source N`; generic index получает не-технический `Index N`.
- RPT-QA: газовые подписи геологического interpretation report в HTML/PDF/DOCX/XLSX теперь используют физические RU/KK/EN названия параметров через единый presentation resolver; raw `TG/C1…C5` сохраняются в `GeologicalGasStatistics` для audit/provenance, но XLSX больше не выводит отдельную пользовательскую колонку `Mnemonic`.
- LAS/Geology: plain legacy DIGITAL GEOLOG `~Other` теперь сохраняет явную dialect-маркировку; историческая нумерация `1..5` применяется только к исходному кириллическому каналу `ЛБА_ТИП` без отдельного type-code словаря. Английские aliases и description-matched vendor CODE-каналы даже при наличии legacy metadata не переинтерпретируются.
- PERF/UI: ручная смена видимого диапазона глубины больше не запускает полный TabletView rebuild после уже выполненного incremental viewport update; reset диапазона выполняет один full rebuild вместо двух. Project Tree для этих действий не перестраивается, поскольку viewport depth в дереве не отображается. Curve-metadata Undo/Redo также переведён с полного `_show_current_dataset()` на in-place refresh существующих track widgets: metadata headers/data обновляются через STYLE invalidation, а mnemonic rename reconciles curve membership без повторного создания `PlotWidget`.
- PERF/UI: drag resize/reorder треков больше не перестраивает Project Tree и window title на каждый промежуточный сигнал. Новый typed presentation-refresh accumulator объединяет только эти вторичные chrome refresh в bounded 75-ms окна; layout mutation и partial TabletView update остаются синхронными, а imports/Undo/Redo/full dataset refresh не переводятся на debounce.
- PERF/LAS: расширена observability больших LAS без новых runtime-зависимостей: существующий `las.import.performance` теперь содержит RSS snapshots после source/parse/dataset/report и peak RSS; application-level импорт логирует `job_load/policy/review/register/total`, failure фиксирует точную stage, а Qt presentation — duration/RSS/success. В логах остаются basename, counts и технические метрики без LAS values и полного пути.
- WITS/ALARM: WITS-ALARM-01 получил Qt-независимый state machine для min/max тревог с валидацией порогов, последовательным sample-count debounce, hysteresis при снятии, acknowledgement без очистки active alarm и безопасным поведением на отсутствующих/нечисловых live-отсчётах. Live-form settings подняты до schema v4: per-channel alarm rules сохраняют mnemonic, min/max, hysteresis, debounce, visual-enabled и audio-enabled, а schema v1–v3 безопасно мигрируют с пустым alarm set. В Parameters добавлен отдельный редактор alarm rules: выбор канала, optional min/max, hysteresis, debounce и visual/audio policy; правила загружаются/сбрасываются вместе с формой и сохраняются только через существующий schema-v4 persistence. Runtime подключён через отдельный `Wits0LiveAlarmController`: debounce проигрывает каждый новый append-only DATA_ROW из session и поэтому не зависит от частоты UI refresh, размера drain batch или Pause; явный `None` для канала считается missing input, а unrelated record row не разрывает его debounce; active alarm подсвечивается в current-values и indicator cards, acknowledgement меняет только состояние внимания и не очищает тревогу. Runtime state изолирован по `curve_id`, поэтому дубли canonical mnemonic не объединяют debounce между разными каналами. Тот же catch-up применяется к отображаемым virtual Haworth/Pixler/DEXP/DEXPC: relevant WITS record определяется из существующего `source-records` provenance, а unrelated record не считается derived sample. Runtime теперь сохраняет bounded factual `ACTIVATED/CLEARED` event history с dataset row/acquisition sequence, включая отдельные clear+activate события при прямом переходе между сторонами. Audio-enabled активации дают один системный cue на новый factual batch без повторения при refresh; visual-enabled события отображаются на live history как красные activation и зелёные clear threshold markers, привязанные к выбранной time/depth оси. Pause не отключает звук и мониторинг, а markers строк, пришедших во время Pause, появляются после Resume. Следующим остаётся полевой acceptance и решение по global mute/escalation policy.
- OPUS/REPORT: OPUS-графики, HTML и видимый XLSX-раздел приведены к общему presentation contract: `OPUS_TG_PCT` и индикаторы показываются читаемыми локализованными именами, class code 1–7 сохраняется как методический код, а пользовательская подпись использует фазовую терминологию (`газовая УВ-фаза`, `газоконденсатная УВ-фаза`, `признаки нефтяной/газированной нефтяной фазы`, `УВ-флюид неопределённого типа`) на RU/KK/EN.
- INTERPRETATION/I18N: автоматическая типизация флюида стала консервативной без изменения сырых Haworth/Pixler расчётов. Конкретные нефтяные подтипы требуют устойчивого обогащения C2–C5 относительно локального фона (`wetness robust z >= 2.0`) и согласованного Pixler oil-band. Пользовательская терминология унифицирована как «УВ-флюид неопределённого типа», «жидкая УВ-фаза», «признаки лёгкой нефтяной фазы», «жидкая УВ-фаза; возможны лёгкая нефть или газоконденсат» и «газовая УВ-фаза» с семантически эквивалентными RU/KK/EN вариантами; Ch не трактуется как самостоятельное подтверждение нефти.
- REPORT/PDF: устранён реальный межстраничный washout графиков интерпретации: fluid-marker overlay полностью восстанавливает `QPainter` state, рамки depth/panel рисуются с `NoBrush`. Видимые графики, HTML/PDF/DOCX/XLSX используют читаемые физические названия параметров из semantic metadata/Sensors-каталога и method hints; source mnemonics вроде `S224` не выводятся при однозначном разрешении и сохраняются только в audit/source data.
- EDIT/UNDO: Lithology Add/Update/Delete подключены к общему ARCH-07 `CommandHistory`: каждый интервал сохраняет object identity через Undo/Redo, история хранит только изменяемый interval и связанные translation-tracking sidecars вместо копии всей скважины, overlap и внешние изменения provenance проверяются fail-closed, а глобальный Ctrl+Z/Ctrl+Shift+Z маршрутизирует литологию в общем chronological stack.
- EDIT/UNDO: in-place External LAS Insert переведён на общий ARCH-07 `CommandHistory`: несколько последовательных вставок образуют единый chronological stack с Curve Pencil/Header/metadata/transfer/merge, глобальный Ctrl+Z/Ctrl+Shift+Z маршрутизирует фактически последнюю команду, локальные External LAS Undo/Redo остаются domain-safe, а conflict guard сравнивает фактические metadata+values вместо монотонного `curve.version`. `create_copy()` остаётся отдельным derived-dataset workflow.\n- EDIT/UNDO: введена общая bounded application history для обратимых project edits. Curve Pencil, LAS Header Editor, Curve Metadata/Data Inspector, Curve Transfer и Dataset Merge теперь делят один хронологический стек; metadata rename/unit/description, создание/удаление пользовательских кривых, атомарный перенос набора кривых и несколько последовательных сращиваний сохраняют собственные dataset/conflict guards. Creation/transfer/merge undo сверяют фактический baseline вместо монотонного version counter, поэтому полностью отменённая последующая правка не блокирует дальнейший шаг назад, а реально изменённые metadata/values/dataset content остаются fail-closed. Merge Undo/Redo вместе с dataset восстанавливает layout и source/import sidecars; неуспешный
  export откатывает также history и сохраняет существовавшую redo-ветку. Глобальные Ctrl+Z/Ctrl+Shift+Z отменяют/повторяют фактически последнее изменение между доменами, новый edit очищает общую redo-ветку, а conflict/error не сдвигает стек. Локальные Undo/Redo остаются domain-safe. ARCH-07 продолжается для остальных mutation controllers.
- REPORT/PRINT: исправлена читаемость интерпретационных OPUS/GasRatio PDF и физической печати: авто-разбиение больше не сжимает километровые интервалы максимум в 12 листов, целевая плотность ~100 м/лист с адаптивным честно подписанным вертикальным масштабом и равномерной высотой страниц; печатное прореживание сохраняет локальные extrema вместо равномерного `linspace`, кривые/сетка усилены для бумаги, интервальные заливки ослаблены, почти постоянные каналы получают ненулевой диапазон. Системная печать использует raster spool до 600 DPI по драйверу, а Masterlog рисуется в реальный `paintRectPixels()` принтера, чтобы шапка и графики не масштабировались по непечатаемой области.
- PERF/LAS: large-file responsiveness снижает пиковые аллокации импорта (bounded 128 KiB encoding scan и streaming `TextIOWrapper`), использует cached `searchsorted` O(log N) для монотонных осей, убирает двойные TabletView rebuild и переводит rename на partial refresh. Импорт теперь пишет одно безопасное событие `las.import.performance` с фазами source read/encoding, `lasio` parse, Dataset materialization, import-report и total, а также bytes/rows/curves/warnings/encoding без LAS-значений и полного пути. По diagnostics Maksat M-1 исходный baseline — ~94 с на большой LAS и ~1.1–1.2 с на один full rebuild 16 дорожек; новые фазовые метрики позволят локализовать оставшееся время.
- WITS0/PLOT: form-level state schema v3 сохраняет порядок/видимость панелей и независимые manual X-ranges по ключу `semantic panel + normalized unit`, с миграцией schema v1/v2. В Parameters доступны checkable visibility, «Выше/Ниже», выбор unit-scale, Auto X и Min/Max; `%`, `ppm` и другие несовместимые единицы не делят диапазон. Manual X переживает live redraw, Auto→Manual стартует с текущего ViewBox, Reset возвращает factory layout/Auto X; sidebar вертикально прокручивается без горизонтального overflow.
- WITS0/UI: запуск нового захвата, старт persistent acquisition и восстановление открытой WITS-сессии теперь автоматически возвращают оператора на вкладку Live/Monitor; технические Raw/Parsed/Events остаются доступны, но поток не начинает работу скрыто на вторичной вкладке.
- Планшет: большой LAS разбирается с работающим интерфейсом, шлам и лабораторные интервалы рисуются только около видимой глубины; добавлены кнопки прокрутки по странице, заметная шкала прокрутки и заполнение ширины окна заводской формой. В кальциметрии формы MASTERLOG больше не появляется отсутствующий в форме общий показатель. Печатные графики интерпретации показывают читаемые физические названия параметров, сохраняя исходные LAS-мнемоники только в audit/source data, и масштабируются для каждого листа; постоянный газовый канал остаётся видимым с фактическим значением.
- Импорт/экспорт проверен на исходном Maksat M-1 LAS (27 491 глубина, 351 кривая): занятые компоненты шлама сохраняются при пустых NULL-слотах; повторный экспорт и импорт сохраняет 230 интервалов литологии, 5 194 интервала шлама, 7 стратиграфических интервалов и текстовые описания. Поддержаны короткая секция ASCII и исходные названия каналов, сохранены раздельные описания пород и проб. Общая карбонатность видна в планшете, мастерлоге, Excel и Word без выдумывания кальцита или доломита; исключённые газовые интервалы убраны из пересекающегося аудита. Прореживание графиков соблюдает общий лимит точек и разрывает линии на реальных пропусках.
- Field acceptance/Maksat M-1: legacy geology LAS now recognizes Cyrillic `КАРБОНАТНОСТЬ`, `ЛБА_ГРУППА`, `СТРАТ_КОД`, `ОПИСАНИЕ_ID` plus bounded `# STRAT/# DESC`; aggregate carbonate is preserved separately from calcite/dolomite, startup branding no longer clips on constrained screens, report curves stop at real depth gaps, and gas intervals excluded from geological interpretation remain internal audit only instead of reappearing as client candidates.
- Geology report: фактические интервалы отбора теперь являются основным разделом PDF/XLSX/DOCX без смешивания соседних проб; производная 1-метровая length-weighted агрегация перенесена в явно помеченное аналитическое приложение «не фактическая шламограмма» и в Excel размещается последним листом.
- Reports/Gas context: `exclude_geological` теперь является hard exclusion: подтверждённый интервал исключается из robust background, автоматического candidate detection (standard/normalized/OPUS) и печатной геологической интерпретации; `technological_gas` сохраняет отдельный audit-контекст без изменения source curves.
- Reports/Charts: whole-well preview и многостраничный PDF больше не соединяют кривые через реальные пропуски глубины; gap-aware renderer начинает новый сегмент после большого физического depth gap.
- Startup/UI: splash резервирует достаточную ширину для прежнего двухстрочного названия приложения; декоративная буровая уменьшена и раньше скрывается на узких/HiDPI экранах.
- LAS/Geology: добавлен единый conservative geology dialect resolver для canonical/localized/common vendor aliases и однозначного description+UOM fallback; legacy DIGITAL GEOLOG `~Other` (`# STRAT/# DESC`) и русские геологические мнемоники теперь материализуют шлам, кальциметрию, ЛБА, стратиграфию и описания без well-specific special-case.
- LAS/Geology: portable geology import расширен до кальциметрии (`CACO3`/`CAMG_CO3_2`), ЛБА (`LBA_GROUP`/`INTENSITY_LBA`/`LBA_TYPE`/`ZVET_LBA`), описаний и стратиграфии; bounded `GEOWORKBENCH_GEOLOGY_METADATA` в `~Other` является необязательным и повреждённый payload не блокирует обычное открытие LAS. Encoding detection крупных custom headers ограничен 128 KiB.
- LAS/UI: исправлен crash до начала импорта (`KeyError: 'files'`) при открытии любого LAS: имя файла теперь передаётся непосредственно в `Localizer.text(...)`, а progress/status сообщения покрыты regression-тестом.
- WITS0/UI: Live workspace получил responsive parameter navigation: при ширине <820 px и в fullscreen Monitor и sidebar больше не ужимаются рядом — параметры открываются отдельным view с действием «Назад к монитору», wide sidebar preference сохраняется; current-values table растягивает колонки по доступной ширине без horizontal overflow.
- WITS0/UI: capture workspace переведён на live-first operator flow: Monitor открывается первым, quick connection и compact health остаются на виду, network/storage параметры скрыты в collapsible Advanced, длинные counters и flush/reset — в Diagnostics, внешний horizontal scroll отключён, а form/axis/follow/window/points/actions внутри Live разложены в адаптивный многострочный control grid; текущая industrial-blue айдентика и WITS transport/acquisition semantics не менялись.
- UI: предупреждение Masterlog Header inspector о выходе элемента за границы переведено с inline fixed-red HTML на shared palette-aware `validationRole="warning"`; геометрия шапки, preview/painter и пользовательские document colors не менялись.
- Startup/Home: устранено зависание белого окна на широком/разворачиваемом окне: декоративный geology background больше не синхронно SVG-рендерится на каждый Resize; рендер откладывается до стабилизации размера и повторный одинаковый target size переиспользуется без изменения изображения или industrial-blue дизайна.
- UI: Logo Catalog preview больше не фиксирует белый фон и hex-border локальным QSS; preview использует shared palette-aware selector, сохраняя рендеринг и масштабирование самих logo assets без изменений.
- Branding/Print: прежний заводской логотип больше не устанавливает embedded-raster SVG в project assets; печатный каталог нормализует отдельный bundled JPEG source в валидированный PNG, поэтому выбор/копирование логотипа и сохранение/reopen Masterlog не конфликтуют со строгой SVG security policy.
- Gas context/Reports: общий report DTO теперь хранит измеренные TG/C1–C5 min/mean/max отдельно от ручного TG/QC reference; QC delta считается как manual reference − measured interval mean только при сопоставимых единицах, а preview/PDF/XLSX/DOCX используют один и тот же audit-контракт без изменения source curves.
- Gas context/UI: добавлен транзакционный редактор повторяющихся gas-context строк перед Gas Ratio/Haworth/Pixler/OPUS: Add/Update/Duplicate/Delete, глубины, тип газа, TG/QC, confirmed/draft и `InterpretationImpact`; Cancel не меняет `Well`, Save атомарно заменяет registry и помечает session dirty.
- Gas context/Reports: добавлен generic `GasContextEvent`/`GasContextRegistry` для повторяющихся технологических газовых интервалов и project-format v35 persistence на уровне скважины; depth-domain-aware события сохраняются через явную v36 migration boundary; ручной Total Gas хранится как QC reference и не изменяет source curves.
- Reports/LAS: interpretation PDF charts no longer connect percentile-clipped outliers across the full track and use lighter overlapping candidate bands; Excel hidden audit data is bounded to report-relevant channels and skips whole-sheet styling; Word export exposes progress; LAS import shows an explicit busy state before synchronous parsing.
- Tablet/UI: curve-pencil toolbar стал palette-aware и компактным в выключенном состоянии; вторичные mode/apply/clear/Undo/Redo controls скрываются, а single-curve track title использует локализованное имя параметра с mnemonic в скобках вместо сырого технического заголовка.
- WITS/Gas context: добавлен stateful `Wits0GasContextProjection`, объединяющий rolling baseline, automatic classification, manual precedence и localized presentation в одном reusable live/report contract; обновление manual intervals не сбрасывает baseline.
- WITS/Gas context: добавлен единый localized presentation boundary для operator/report слоёв: effective class, исходная automatic assessment, source решения и manual interval ID выводятся без дублирования классификатора в Qt/PDF.
- WITS/Gas context: confirmed manual QC/operational intervals теперь детерминированно перекрывают automatic gas-origin screening через отдельный effective-context resolver; исходная automatic assessment сохраняется для аудита, draft/unconfirmed интервалы не влияют на итоговый класс.
- WITS/Calculations: добавлен end-to-end live↔batch parity regression: WH, DEXP и DEXPC из live semantic/UOM projection сравниваются с реальным offline FormulaExecutionController, включая одинаковые sourced profile ID/version и численные результаты.
- WITS0/UI: оператор получил явный opt-in для DEXPC normal mud density с выбором ppg/kg/m3/g/cm3; пока настройка не включена, corrected DEXP остаётся недоступен и типовая плотность не подставляется.
- WITS/Calculations: corrected DEXP (`DEXPC`) теперь требует явную normal mud density конфигурацию с UOM; actual MW_IN/MW_OUT и normal density приводятся к ppg через общий UOM dictionary, а отсутствие конфигурации даёт `missing_configuration` вместо скрытого типового значения.
- WITS/Calculations: available virtual Haworth/Pixler/DEXP каналы подключены к операторскому channel list и form/workspace selection по canonical mnemonic; source WITS Dataset и source-only selection state остаются неизменяемыми.
- WITS/Calculations: `AcquisitionLiveView` получил read-only virtual-curve projection boundary; ephemeral derived curves используют тот же window/downsampling/current-value pipeline, не мутируют source Dataset и не создают ложные source-quality markers.
- WITS/Calculations: sourced DEXP теперь вычисляется read-only через профиль `dexp.jorden_shirley`; ROP/RPM/WOB/BIT проходят semantic resolution и проверенные UOM conversions, provenance фиксирует преобразования, а полностью невалидный интервал возвращает `no_valid_samples` вместо NaN-only канала.
- WITS/Calculations: добавлен read-only сервис виртуальных Haworth/Pixler каналов на базе существующего sourced FormulaProfileRegistry; source WITS Dataset не мутируется, profile/version попадают в provenance, а missing/ambiguous/unsupported-unit входы имеют явный unavailable reason.
- WITS0/UI: LIVE PREVIEW → persistent-runtime handoff теперь переносит текущие несохранённые axis/window/channel edits вместе с выбранной формой; переход к reviewed runtime больше не сбрасывает их к factory template.
- WITS0/UI: workspace selection теперь сохраняется по canonical mnemonic вместо session-local curve ID; schema-v1 читается как migration fallback и переписывается без нестабильных ID, поэтому reconnect/новый Dataset не ломают восстановление выбора каналов.
- WITS0/UI: live monitor теперь отдельно показывает режим представления и explainable health текущей read-only проекции (waiting/data-flowing/stale/degraded); no-data/stale/gap guidance локализован, а ошибка refresh не выдаётся за остановку TCP/acquisition.
- Diagnostics/WITS0: diagnostic bundle получил allowlisted WITS snapshot с profile SHA-256/version, encoding/mode, discovery fingerprint, агрегированными capture/acquisition counters, стабильным кодом последнего rejected frame и числом реально переданных в live plot точек; network identity, raw paths/values, source/session identifiers и свободный last-error text в snapshot не включаются.
- Diagnostics: добавлены build/commit identity с явным `unknown` fallback, startup session ID, UTC timestamps в application log и START/STOP границы запусков в crash log; release wheel получает immutable SHA stamp, а Windows gate устанавливает его вне Git checkout и проверяет diagnostic bundle, поэтому сборки одной версии с разными SHA остаются различимы после установки без автоматического включения raw/project данных.
- UI: Lithology actions получили semantic `uiRole`: Add — primary, Remove — destructive, Update остаётся default; CRUD callbacks и lithology data semantics не менялись.
- UI: Lithology description-template formula/warning переведены с локальных fixed-hex QSS на semantic `guidanceRole="info"|"warning"` и общий palette-aware presentation без изменения template selection, RU/KK/EN контента или lithology CRUD.
- UI: LAS Editor title/summary/safety note переведены с локальных presentation-QSS на shared palette-aware selectors; логика выбора операций, dataset summary и responsive geometry не менялась.
- UI: Depth Annotations actions получили semantic `uiRole`: Add/Save — primary, Remove/Delete — destructive, Undo/Redo — quiet; CRUD callbacks и history behavior не менялись.
- UI: Depth Annotations editor/drag hints, layer title и axis display переведены с локальных presentation-QSS на shared palette-aware selectors; info-подсказки используют semantic `guidanceRole="info"`, а пользовательские annotation colors и `_ColorButton` сохранены как document-data.
- UI: Form Structure A4 width advice переведён с локальных neutral/success/warning/error hex-QSS на общий semantic `hintRole`; расчёт ширины, fit-to-A4 и painter/editor colors preview не менялись.
- UI: Description Templates formula/catalog warning переведены с локальных fixed-hex QSS на semantic `guidanceRole="info"|"warning"` и общий palette-aware presentation без изменения каталога, локализации или CRUD-логики.
- UI: Form Manager переведён с локальной light-only темы и динамического hex-QSS на общий palette-aware application style; primary actions используют semantic `uiRole`, а A4 width guidance — `hintRole` neutral/success/warning/error без изменения логики выбора/печати/paired layouts.
- Reports/OPUS: длинные fluid callouts на графиках заменены единым marker+code+legend contract для стандартного Haworth/Pixler и ОПУС: интервалы сохраняют цветную полосу на фактической глубине, разные типы имеют разные shape/color/code, dense pages переходят в marker-only horizontal lanes, а полные глубины и формулировки остаются в таблицах.
- UI: Form Create освобождён от локальной light-only темы: controls используют общий palette-aware application style, tree-item metrics централизованы, а Create/Save action помечен semantic `uiRole="primary"`.
- UI: состояния валидации создания/сохранения формы переведены с локальных warning/error/success hex-QSS на semantic `validationRole` и общий palette-aware contract без изменения duplicate/protected/revision логики.
- UI: сообщение валидации состава шлама переведено с локального красного QSS на semantic `validationRole="error"` и общий palette-aware presentation; правила интервала/≤4 пород/100% не менялись.
- UI: Print Job Status переведён с локальных success/error hex-QSS на semantic `statusRole` и общий palette-aware presentation; состояние остаётся явно подписанным текстом и не кодируется только цветом.
- UI: Print Center переведён с локальных light-only presentation-QSS на общий palette-aware contract: primary action использует semantic `uiRole`, а preview/подписи используют Qt palette roles без фиксированных hex-цветов.
- UI: main/form-edit toolbars больше не задают light-only QSS в `MainWindow`; геометрия/overflow остаются локальными, а цвета/hover/checked/caption берутся из общего palette-aware application style.
- UI: application-level стиль больше не переопределяет глобальную `QPalette` ради tooltip; tooltip и read-only поля используют активные palette roles, а `secondary` закреплён как явная semantic button role.
- WITS0: добавлен изолированный RSS benchmark для 1×/10× preview window; проверяется прирост памяти и размеры retained Dataset/session, результат выводится в JSON для сравнения на одном runner.
- WITS0: добавлен regression-сценарий на 10 окон preview (200 кадров): после вытеснения и compaction сравниваются SHA-256 числовых рядов live и indexed raw replay. RSS масштабирование проверяется отдельным Windows gate с сохранённым baseline.
- WITS0: усечённый LIVE PREVIEW теперь разрешается явным операторским выбором: полный indexed raw replay либо accepted retained boundary; выбранная стратегия/start/end сохраняются в record provenance, а live handoff подавляет уже replay-покрытые queued frames без дублей.
- WITS0: добавлен потоковый raw replay для явной acquisition boundary: `.wits`/`.chunks.jsonl` проверяются fail-closed по offset/timestamp/connection ID, replay использует тот же `Wits0StreamProcessor`, поддерживает parser warm-up до более поздней принятой границы и сохраняет raw SHA-256/source segment provenance в persistent records.
- Reports/UI: добавлен shared adaptive application style и единый professional Report Visual System; печатный wordmark приложения стандартизирован для PDF, Masterlog и Office-экспорта.
- Формулы/методики: введён tiered audit manifest с source/version/rights disclosure; Haworth/Pixler/DEXP остаются strict, ОПУС разрешён как secondary/workbook screening, detector thresholds явно pending field calibration.
- Печатные графики УВ: перспективные интервалы получили цветные fluid bands; прежние длинные адаптивные выноски заменены компактным marker+legend contract, ambiguous/no-consensus остаётся неопределённым.
- WITS0 operator workspace: текущий инкремент добавляет основу адаптивного/fullscreen live monitor, редактируемые формы с Save/Reset по canonical mnemonic, presentation metadata для интерпретационных/threshold markers и отдельный headless classifier происхождения газа (background/formation/connection/trip/circulated/elevated-unclassified).
- WITS0 plan/docs: Gas Ratio/Pixler/DEXP real-time, fluid-screening badges, gas-origin markers и min/max visual/audio alarms выделены в независимые контракты WITS-CALC/GASCTX/INTERP/ALARM; происхождение газового пика больше не смешивается с предварительным типом флюида.
- WITS0: persistent backfill теперь fail-closed при усечённом LIVE PREVIEW — если RAM-окно уже вытеснило кадры, AcquisitionSession не создаётся, оператор видит evicted/retained counters и доступный временной диапазон; raw replay остаётся следующим WITS-MEM-01 инкрементом.
- WITS0: transient LIVE PREVIEW теперь ограничивает не только frame deque, но и производный Dataset/session runtime; при верхнем пороге projection пересобирается из retained-окна со стабильными curve IDs, а настройки live monitor сохраняются при rebind. Полный raw/backfill boundary для вытесненной истории остаётся открытым WITS-MEM-01 scope.
- ARCH-06: conditioned Gas Ratio получил immutable versioned calculation profile и conditioning policy; UI выбирает DTO, controller сохраняет profile/policy identity, а формулы/interpolation остаются в calculations.
- Формы GeoSight/GeoScape: legacy SD2/SF2/GSF/GRC и текстовые GS2 теперь импортируются в
  библиотеку форм через безопасный Delphi-parser; конфликт расширения .gs2 разрешается по
  содержимому, поэтому ZIP-контейнер GeoScape II остаётся в штатном импорте данных.
- План проекта актуализирован по `main` на 21.09.2026: устранены устаревшие статусы
  WELL/PROJ/ARCH и PR #76; приоритет отдан ограничению всей памяти WITS preview, диагностике
  сборки/времени, понятным состояниям монитора и полевой приёмке. Новые задачи имеют зависимости,
  ответственных по роли и критерии завершения; реализация этих задач пока не заявляется.
- WITS0: параметры теперь появляются в bounded LIVE PREVIEW сразу после получения кадров, ещё до
  создания постоянной сессии; после Import Review накопленные кадры переносятся в Dataset.
- WITS0: профиль GeoScape GSWITS переведён на CP1251, поэтому кириллический идентификатор скважины
  больше не помечает каждый принятый кадр ошибкой декодирования.
- UI: устранено дублирование верхнего меню WITS; его единственным владельцем остаётся navigation
  controller.
- UI: устранён Qt use-after-free при сохранении элемента печатной шапки после двойного щелчка; обработчик больше не обращается к graphics item после rebuild сцены.
- WITS: восстановлено отдельное меню WITS для WITS0/WITSML/ETP и добавлена явная обработка ошибок запуска WITS0 capture.
- ARCH-05: recursive AST/import-contract закрепляет `domain` и `calculations` как Qt-независимые слои и запрещает зависимости на PySide/PyQt, PyQtGraph/qtpy, UI и printing.
- ARCH-04: финальный production-wide AST/source-contract запрещает legacy `SemanticChannelDictionary.resolve()` у production consumers; compatibility shim сохранён только внутри semantic dictionary.
- ARCH-04: ETP 1.2 Import Review переведён на `SemanticContext`; binding фиксирует channel URI/id и automatic/reviewed/commit mapping state.
- ARCH-04: общий post-import Import Review переведён на `SemanticContext`; manual override сохраняет исходное semantic provenance и добавляет curve/review evidence.
- ARCH-04: общий WITSML Import Review переведён на `SemanticContext`; binding фиксирует channel position/key/uuid и automatic/reviewed/commit mapping state.
- ARCH-04: WITS0 Import Review переведён на `SemanticContext`; binding фиксирует record/item/source-id, automatic/reviewed mapping state и catalog version.
- ARCH-04: GeoScape/Paradox import переведён на `SemanticContext`; binding сохраняет field ordinal/name/type и mapped mnemonic evidence, включая raw-time projection.
- Отчёты: служебная errata исходной книги ОПУС Газомер больше не выводится пользователю в HTML/PDF, DOCX и XLSX; расчётный audit snapshot сохраняется.
- UI отчётов: на странице интерпретационного отчёта добавлена кнопка «Назад» для возврата к главному экрану и выбора другого отчёта для печати.
- ARCH-04: CSV/TXT import переведён на `SemanticContext`; binding сохраняет column/header mapping evidence.
- ARCH-04 начат: введён immutable `SemanticContext` с source/mapped mnemonic, source UOM,
  canonical hint, mapping evidence и deterministic Sensors catalog version; LAS переведён на новый boundary.
- ARCH-03 завершён: final AST/source-contract закрепляет state ownership за
  Qt-независимыми Curve Pencil/navigation/interval/selection/render/lifecycle components.
- ARCH-03: geometry/static caches, dirty registry и overlay manager объединены под
  Qt-независимым `TabletRenderState`; `TabletView` больше не владеет этими mutable state напрямую.
- ARCH-03: interpretation/interval selection boundary консолидирован: выбранный interval теперь
  хранится только в `SelectionManager`, а `InterpretationSelectionState` владеет active interpretation.
- ARCH-03: interval editing-session state вынесено из `TabletView` в Qt-независимый
  `IntervalEditingState`; mode/default type/gesture lifecycle покрыты transition tests.
- ARCH-03: scrollbar/control projection вертикальной навигации вынесена из `TabletView` в
  `TabletNavigationCoordinator`; диапазон, page/single step и обратное преобразование покрыты headless tests.
- ARCH-03 начат: состояние Curve Pencil вынесено из `TabletView` в Qt-независимый
  `CurvePencilState`; target/mode/gesture/commit/history/dirty flags имеют отдельные transition tests.
- ARCH-02 завершён: общий AST/source-contract запрещает Qt-shell напрямую изменять
  `ProjectSession`, project collections, `Dataset` и `Well`, а ключевые WITSML/GS2,
  Gas Ratio, lag correction, canvas transfer и late-analysis workflows закреплены за
  application coordinators/controllers.
- ARCH-02: WELL-02 late-analysis import теперь проходит через session-bound
  `LateAnalysisCoordinator`; загрузка source, controller/workflow, baseline review и completion
  находятся вне Qt-shell, а старый reviewed plan инвалидируется при project rebinding.
- ARCH-02: перенос пользовательских canvas-объектов теперь собирается через session-bound
  `CanvasObjectTransferCoordinator`; production UI больше не создаёт controller/workflow
  внутри обработчика диалога, а project rebinding централизован через `SessionBindingController`.
- ARCH-02: GS2 import теперь имеет один UI-flow: базовый `MainWindow` использует
  `Gs2ImportCoordinator` для Dataset enrichment/registration, а production subclass больше
  не дублирует `open_gs2()`. Прямые GS2-записи в Dataset запрещены source-contract тестом.
- ARCH-02: базовый conditioned Gas Ratio/Haworth/Pixler workflow теперь проходит через
  `GasRatioProjectController`; MainWindow не вызывает mutating-метод ProjectSession напрямую,
  а получает immutable outcome с dataset и созданными мнемониками. Старый session API сохранён
  как совместимый shim.
- ARCH-02: lag-correction dialog selection теперь проходит через
  `LagCorrectionProjectController`: Qt-shell не переключает `current_dataset_id` напрямую,
  source/projection restore policy и typed missing-source error находятся в project layer.
- ARCH-02: WITSML 2.x file import и WITSML 1.4.1.1 Store теперь используют общий
  `WitsmlImportCoordinator`; решение о создании новой скважины и атомарная project registration
  находятся вне Qt-shell. Source-contract не допускает возврат прямого
  `WitsmlProjectImportController(self.session)` в MainWindow.
- ARCH-01 завершён: production `ApplicationContext` теперь реально собирает MainWindow —
  отдельный project storage scope, semantic mnemonic registry, import jobs, общий report passport
  builder, WITSML/ETP credential stores и audit sinks. WITSML/ETP dialogs принимают эти ports
  через DI; добавлены regression tests на identity/wiring и отсутствие скрытых вторых экземпляров.
- UI-ADAPT-01 завершён: расширенный GeoScape/Paradox Import переведён на общий
  `fit_window_to_screen`; profile/dictionary-действия прокручиваются отдельно от закреплённых
  Cancel/Save/Open. Новый contract-test контролирует все top-level dialog modules и адаптивную
  реализацию unified cuttings, чтобы desktop-only размеры не возвращались.
- UI-ADAPT-01: вставка условных обозначений, расширенный предпросмотр печатной шапки,
  статус печати/экспорта, SKF import options и печатные выноски переведены на единый work-area
  контракт; жёсткие desktop-only размеры больше не могут увести нижние действия под taskbar.
- UI-ADAPT-01: состав шлама, библиотека Masterlog, пакетный Paradox-конвертер и Import Review
  переведены на общий work-area контракт; длинные вторичные панели действий прокручиваются, а
  основные кнопки запуска/подтверждения/закрытия остаются видимыми на laptop/HiDPI.
- UI-ADAPT-01: анализ пробы, описание пород, стратиграфический справочник/редактор и NCT
  переведены на общий screen-fit контракт; длинные стратиграфические формы получили отдельную
  прокрутку при закреплённых нижних кнопках, чтобы действия оставались доступны на laptop/HiDPI.
- WELL-02: диалог поздних анализов теперь разрешает применение только после явного выбора
  хотя бы одной fill-строки; конфликтные строки и пустой выбор не закрывают окно как успешный
  no-op.
- WELL-06 завершён: команда подготовки комплекта документов прошла полный PR Release gate
  #1362, слита в `main` через PR #228 и подтверждена зелёным main Release gate #1363
  после повторного запуска нестабильного Windows quality job.
- WELL-06: команда «Подготовить комплект документов» подключена к MainWindow через тонкий UI-
  адаптер: пункт меню открывает RU/KK/EN selection dialog, выбирает существующую папку выдачи,
  запускает command-controller и показывает complete/partial manifest summary без прямой
  зависимости окна от snapshot/exporter/runtime слоёв.
- WELL-06: MainWindow получил отдельную команду повтора неудачных документов; она активируется
  только после partial run и через command-controller повторяет failed outputs той же snapshot-
  ревизии, перезаписывая тот же manifest без нового capture проекта.
- WELL-06: добавлен Qt-независимый command-controller: current well/dataset/options/depth-range, clean verified saved-project guard и безопасный output-directory guard собраны перед вызовом production runtime без зависимости application слоя от UI.
- WELL-06: добавлен адаптивный RU/KK/EN диалог «Подготовить комплект документов» с выбором saved outputs, scope, языков, orientation и draft policy; roll-формы блокируют landscape до запуска, а окно проходит laptop/HiDPI containment.
- WELL-06: добавлен production Composition Root, который собирает selection → snapshot → shared verified reader → preflight → exporter factory → application service → signed manifest поверх одного ProjectFileSafetyService.
- WELL-06: добавлен Qt-независимый selection controller команды комплекта: каталог сохранённых Masterlog-форм, safe stable target names, dataset binding, допустимые orientation и сборка immutable request для whole/new-section/interval.
- WELL-06: application service теперь fail-closed запускает persisted preflight до exporter factory; draft Masterlog получает отдельную видимую RU/KK/EN полосу о непроверенном переводе и соответствующую отметку Report Passport без мутации сохранённого шаблона.
- WELL-06: добавлен persisted preflight: Masterlog проверяет dataset/template/depth/scope/curve dependencies и calculation state, а WELL-04 translation readiness блокирует missing/draft/stale final translations; draft policy ослабляет только translation issues и требует явной отметки.
- WELL-06: application service получил recording Decorator: каждый run атомарно записывает signed bundle manifest, а retry обновляет тот же snapshot manifest без recapture и смены save/content revisions.
- WELL-06: добавлен signed bundle manifest с complete/partial status, snapshot/save/content revisions и SHA-256 всех output artifacts; symlink/outside-root/duplicate paths отклоняются fail-closed.
- WELL-06: добавлен единый application service `request → verified snapshot → exporter factory → orchestrator`; retry не recapture-ит проект и продолжает ту же ревизию.
- WELL-06: Masterlog PDF artifacts теперь выпускаются через штатный Report Passport transaction; sidecar фиксирует bundle snapshot/save/content revisions, project SHA-256, artifact ID, язык/ориентацию и fingerprints финальных файлов.
- WELL-06: добавлен первый concrete adapter — Masterlog PDF из verified persisted snapshot; он переиспользует существующий renderer, строго связывает template/dataset/scope/language/orientation и не читает mutable live-session.
- WELL-06: logical outputs детерминированно разворачиваются в RU/KK/EN × portrait/landscape artifact matrix с уникальными artifact IDs и безопасными variant-именами.
- WELL-06: immutable bundle request теперь может хранить per-output exporter/source/dataset/format/target specs; unsafe paths, неверное расширение и несовпадение порядка output IDs отклоняются до экспорта.
- WELL-06: exporter-адаптеры получили verified snapshot reader: persisted ProjectDocument повторно открывается через storage safety boundary и сверяется по SHA-256/save/content revisions, поэтому live-session после capture не используется как источник выдачи.
- WELL-06: добавлен Strategy-based orchestrator комплекта: все outputs используют один snapshot binding, частичные ошибки фиксируются отдельно, а retry повторяет только failed outputs той же ревизии.
- WELL-06: запрос комплекта теперь может быть привязан только к проверенной сохранённой ревизии; binding фиксирует save/content revisions и SHA-256 persisted проекта и fail-closed отклоняет dirty/external-change/mismatched state.
- WELL-06: добавлен чистый immutable-контракт запроса комплекта документов с fail-closed валидацией скважины, результатов, диапазона, RU/KK/EN, portrait/landscape и явной политики черновиков.

- UI: крупные диалоги и отчётный workspace теперь ограничиваются рабочей областью текущего монитора с учётом taskbar/HiDPI; на ноутбучной высоте preview сжимается, а нижние кнопки PDF/DOCX/XLSX/печати остаются доступными. Общий `fit_window_to_screen()` применён к отчётам, паспорту скважины, библиотеке форм, конструктору, каталогам и другим высоким окнам.

- WELL-05: form schema v18 сохраняет явный `family_id` для семейства макетов; заводские A4
  portrait/landscape формы получают общую family identity, legacy v0–v17 безопасно мигрируют
  как одиночные семьи, а fail-closed resolver не подменяет отсутствующую или неоднозначную пару.
- WELL-05: библиотека форм синхронизирует A4-ориентацию с portrait/landscape sibling того же
  семейства; явный выбор формы задаёт ориентацию листа перед применением/печатью, а missing или
  ambiguous pair оставляет текущую конфигурацию и предлагает настроить парный макет.
- WELL-05: Print Center больше не угадывает парную шапку по ID и не выбирает первую подходящую
  чужую шапку; допускаются только явная pair mapping, универсальная текущая шапка и «без шапки».
  Fixed header без пары сохраняет собственную ориентацию и сообщает о необходимости настройки.
- WELL-05: последний успешно применённый/напечатанный `form_id` сохраняется отдельно для каждого
  инженерного профиля и восстанавливается при следующем открытии библиотеки форм; stale ID
  безопасно откатывается к макету текущей ориентации.
- WELL-05: добавлена acceptance matrix RU/KK/EN × portrait/landscape для family/header contract;
  длинные локализованные labels curated A4-шапок теперь переносятся вместо принудительного clip.
- WELL-05: шесть language/orientation режимов прогоняются через общий preview/PDF renderer с explicit
  paired header и Unicode rich text; preview и PDF обязаны сохранять одну конфигурацию и page count.
- WELL-05: выбор печатной шапки сохраняется per engineer profile как tri-state: legacy не настроено,
  конкретный template ID или явное «без шапки»; v1/v2 настройки не получают ложный explicit state.

- WELL-04: project v32 сохраняет по полю и языку состояния `missing`, `draft`, `reviewed`,
  `stale`, язык и ревизию исходника, ревизию перевода и ревизии зависимостей; проекты v31
  открываются с пустым реестром и не получают ложную отметку проверки.
- WELL-04: атомарный workflow начинает новую ревизию черновика, проверяет только актуальный
  перевод и точечно помечает `stale` при изменении связанного исходного поля или зависимости.
- WELL-04: контроллер проектной сессии применяет статусы с content revision, dirty и
  защищённой историей undo/redo; ошибочные и пустые изменения не создают команду.
- WELL-04: project v33 сохраняет независимые ревизии конкретных авторских полей; изменение
  одного исходника атомарно делает stale только связанные с ним переводы и поддерживает undo.
- WELL-04: добавлена read-only сводка готовности переводов по языкам и выбранному диапазону
  глубин; она отдельно считает missing/draft/reviewed/stale, не включает соседние интервалы и
  fail-safe выявляет расхождение текущих ревизий без мутации сохранённого статуса.
- WELL-04: из окна готовности можно явно подтвердить выбранный актуальный draft. Перед записью
  application-controller повторно сверяет текущую ревизию/язык исходника и сохранённые
  зависимости; missing/stale не подтверждаются, а успешный review проходит через штатную
  content-revision/dirty/undo границу и сразу обновляет сводку.

- WELL-03: менеджер интерпретаций получил вкладки RU/KK/EN для name/description набора и
  label/comment интервала. Глубины, тип и цвет вводятся один раз; таблица и список показывают
  язык приложения с fallback, не записывая legacy-текст как перевод.

- WELL-03: project v31 сохраняет RU/KK/EN для названия и описания набора интерпретации, а
  также подписи и комментария каждого интервала. Миграция v30 добавляет пустые словари без
  изменения legacy-текста; контроллер валидирует все языки до мутации и сохраняет undo/redo.

- WELL-03: быстрый редактор стратиграфического интервала из планшета/Masterlog теперь
  возвращает название и описание RU/KK/EN вместе с единственным набором глубин, ранга, кода,
  цвета и параметров подписи; выбор справочника заполняет все доступные языки.

- WELL-03: редактор кальциметрии и ЛБА получил независимые вкладки RU/KK/EN для описания
  свечения и заключения геолога. Общие числовые результаты и стандартизованные признаки
  вводятся один раз, оба языковых словаря проверяются до изменения пробы, а legacy-fallback
  не записывается как русский перевод.

- WELL-03: редактор стратиграфических интервалов получил общие вкладки RU/KK/EN для названия
  и описания. Глубины, код, ранг, цвет и параметры подписи задаются один раз; справочник
  заполняет все доступные названия, а add/update сохраняет языковые версии атомарно без
  превращения legacy-fallback в русский перевод.

- WELL-03: единый редактор пробы шлама получил вкладки описания RU/KK/EN. Черновики каждого
  языка сохраняются при переключении, один готовый шаблон добавляет согласованные тексты во
  все три версии, а подтверждение записывает многоязычное описание одной операцией. Формат
  project v30 хранит порядок вставок, уникальный ID блока, ID/версию шаблона и точный снимок
  RU/KK/EN, поэтому обновление каталога не переписывает сохранённые описания. Редактор
  показывает список вставок; выбранный маркированный блок удаляется сразу из всех трёх языков,
  сохраняя ручные дополнения, а неоднозначные старые записи остаются защищёнными.

- WELL-03: редактор литологических интервалов получил независимые вкладки RU/KK/EN. Выбор
  заводского шаблона заполняет три согласованные версии, а add/update передаёт их контроллеру
  одной атомарной операцией. Редактирование прочих полей legacy-интервала не записывает fallback
  как русский перевод.

- WELL-02 завершён: числовые обновления, геология, отдельные анализы, сохранённые профили
  поставщиков с явным подтверждением перепривязки и перенос пользовательских рисунков прошли
  обязательные Release gates и интегрированы в `main`.

- WELL-02: добавлен project v28 для well-level истории поздних/отдельных анализов шлама.
  `analysis_update_history` сохраняет источник и SHA-256, выбранные поля, точный fill-only diff
  и hashes состояния скважины до/после. Миграция v27 → v28 добавляет пустой ledger без
  изменения существующих данных; повреждённые, неизвестные и не-fill-only audit записи
  отклоняются. Проверки покрывают round-trip, migration и malformed payload.

- WELL-02: дополнение свободных интервалов литологии и состава шлама по явно выбранному
  JSON-профилю поставщика; ручные интервалы, описания и переводы сохраняются. Коллизии
  кодов разделяются по профилям с показом экспортных кодов. Общий откат чисел и геологии,
  исходный LAS и снимок профиля в истории project v27; миграция v26 сохраняет прежние данные.

- WELL-02: числовое обновление подключено к окну ежедневного LAS на RU/KK/EN.
  Новый суффикс добавляется отдельным выбором; пропуски и исправления применяются только
  по отмеченным ячейкам «было → стало». Неизменённые данные и исходные LAS сохраняются,
  сбой подготовки/регистрации источника откатывается. История изменений сохраняется
  в project v26 с миграцией v25; автосохранение и backup используют штатный workflow.
  Ошибка записи оставляет полный результат dirty в памяти и не сообщает об успешном сохранении.
  Геологическое дополнение и профили поставщиков остаются следующими частями WELL-02.

- WELL-02: добавлена повторная проверка числового плана без записи данных. Изменение
  Dataset, имени/хэша источника, счётчиков или отображённого diff требует нового анализа.
  Проверка сокращённого preview не разрешает применение исправлений.

- WELL-02: добавлен внутренний анализ числовых обновлений с раздельными счётчиками
  новой глубины, заполнения пропусков и исправлений и ограниченным immutable diff.
  Анализ сохраняет исходные данные; NaN не очищает проект, ноль не считается пропуском.
  Общая проверка LAS отклоняет несовместимые depth domains.

- 6 сентября 2026, локальный инкремент WELL-02: предварительный анализ суточного LAS
  привязан к состоянию исходного и целевого Dataset, включая значения вне перекрытия,
  единицы и происхождение кривых. Изменённые данные нельзя применить по старому preview;
  неудачная повторная проверка и отмена окна сбрасывают подтверждение. Старые audit SHA-256
  сохранены, временная память хэширования массивов ограничена. Добавлены regression tests
  отказа без мутации, повторного анализа, совместимости хэшей и benchmark 100k/1M.
  WELL-02 остаётся открытым для трёх режимов обновления и геологии с профилями поставщиков.
- 6 сентября 2026 реализован общий паспорт скважины (WELL-01): реквизиты, числовые
  значения, даты, координаты, пять строк конструкции A4 и логотипы общие для шапок;
  переводимые тексты вводятся отдельно на RU/KK/EN. Окно доступно из «Файл», «Печать»
  и редактора шапки. Миграция project v24 → v25 сохраняет старые значения и ID;
  перенос в паспорт выполняется явным выбором источника. Пустые поля активного паспорта
  не заполняются данными образца или текущего LAS. JSON/пакет сохраняют паспорт и assets.
  При проверке PDF исправлено исчезновение десятичных точек в мелком масштабируемом тексте;
  headless-печать регистрирует также настоящие полужирные шрифты Windows.

- 5 сентября 2026 утверждена модель ежедневного ведения одной скважины: один `.geologpkg`,
  общие данные и паспорт, языковые тексты RU/KK/EN, два связанных макета A4 и комплект выдачи
  из одной сохранённой ревизии. В едином плане открыты WELL-01…06 с зависимостями и критериями
  приёмки; синхронизированы требования, архитектура, политика переводов и инструкции RU/KK/EN.
  Это документирование принятого решения, а не выпуск функций: общий паспорт, дополнение
  кодовой геологии заполненных слоёв, языковые вкладки/статусы и пакетный выпуск ещё открыты.
- Для REL-03 числовая шкала X отделена от вертикальной сетки: `show_x_scale` управляет диапазоном
  и инженерной линейкой в шапке графической колонки, а `grid_x` — только линиями сетки. Флаг
  проходит через factory form, `FormTrack`, `TabletLayout`, controller-backed переключатель
  инспектора, screen/PDF/printer renderer и сохранение пользовательской формы. Form schema
  обновлена v16→v17, tablet layout v24→v25; старые документы мигрируют с
  `show_x_scale=True` и сохраняют прежний вид. В секции **«Компоненты C1–C5»** встроенной формы
  **«Интегрированный газовый каротаж C1–C5»** шкала скрыта по умолчанию, при этом C1–C5 остаются
  линейными с индивидуальным auto-range. Последний проверенный release-gate #943 был зелёным,
  но exact-final-head Windows quality/security/GUI/HiDPI/PDF gate, повторный осмотр реального PDF
  и физическая A4/A3-печать ещё обязательны; PR #76 до них не сливается. Эти defaults теперь
  определены в canonical factory source, а скрытую повторную depth-колонку можно включить в
  редактируемой копии формы без снятия защиты с её depth-track.
- В рамках `REL-03/CUT-03` клиентские отчёты интерпретации больше не выводят отдельный блок
  «Ограничения методики» / `Әдістеме шектеулері` / `Method limitations`: правило применяется к
  HTML/PDF и независимым DOCX/XLSX экспортам. Structured warnings, interval QC и диагностические
  данные сохраняются во внутренней модели для проверки и аудита; формулы, provenance, SHA-256
  исходной книги и errata остаются доступными в отчёте. HTML-sanitizer ограничен только этими
  локализованными заголовками и не удаляет обычные полезные `.notice`-примечания. PR #76 остаётся
  draft до exact-head Windows gates и физической печати.
- `PERF-04` ограничивает revision-based tablet geometry cache hard NumPy payload budget `64 MiB`
  поверх LRU entry limit: byte accounting освобождается при clear/invalidate, а единичная
  oversize geometry возвращается renderer'у без retention сверх бюджета. Добавлены regression
  tests byte/LRU/MRU/revision semantics и обязательный isolated Windows benchmark cold/hit/zoom
  на 1M/5M/10M samples с peak RSS. Release-gate #894 на code head `ac6c60d7` полностью прошёл:
  cold `43.049/161.581/289.547 ms`, hit около `0.004 ms`, zoom
  `27.797/106.746/197.813 ms`, peak RSS `84.5/302.1/574.2 MiB`; две cached geometry во всех
  сценариях занимают `131 072 B` из `67 108 864 B`.
- `PERF-03` добавляет обязательный deterministic acquisition benchmark на 50k/100k/1M с
  production `enqueue_many()+drain()` batch64, отдельными worker-процессами и retained JSON.
  Enforcing gate фиксирует `T(2N)/T(N) <= 2.5`, p95 batch64 `<= 50 ms` и last/first 10k `<= 2`;
  peak RSS сохраняется как наблюдаемая метрика. Windows release-gate #886 на code head
  `112d4bb4` прошёл без violations: 50k/100k/1M — `3.504/7.027/70.605 s`, p95 —
  `4.684/4.663/4.640 ms`, last/first — `1.017/1.008/0.988`, peak RSS —
  `69.6/107.9/784.5 MiB`; `T(100k)/T(50k)=2.005`.
- `PERF-02` завершён merge PR #68 после release-gate #882: acquisition replay больше не
  `deepcopy`-ит всю `Well`; fresh staging не копирует unrelated datasets, checkpoint resume
  копирует только изменяемый acquisition Dataset, а immutable journal/checkpoints/events
  переиспользуются через новые контейнеры с сохранением transactional fail-closed поведения.
- `PROJ-04` завершён merge PR #67 после release-gate #880: GS2 включён в единый source registry
  вместе с LAS, а отдельный daily append получил транзакционный rollback Dataset/source registry
  при ошибке без частичной регистрации source.
- Для `GAS-08` добавлен детерминированный release-gate производительности conditioning/Gas Ratio
  на 100k и 1M строк с тремя повторениями, median wall time, отдельными worker-процессами,
  OS-level peak RSS, SHA-256 проверкой неизменности входов и absolute/scaling guardrails.
  Первый enforcing Windows baseline принят в release-gate #844: 100k — `3.080 s / 155.2 MiB`,
  1M — `30.248 s / 1230.2 MiB`; при росте данных `10×` время выросло `9.82×`, RSS — `7.93×`.
  Полный JSON сохраняется в quality artifact, а reference point зафиксирована в
  `PERFORMANCE.md`.
- `GAS-07` завершён merge PR #60: обезличенный golden dataset `1703.28–1753.28 м` проверяет
  source/conditioned/derived данные, screen segmentation, scale bounds и PDF pagination через
  production pipeline; применимые Windows quality/GUI/PDF/security gates прошли.
- Data Inspector получил read-only QC кондиционирования газа: оператор видит номинальный шаг,
  число затронутых depth rows, суммарное количество восстановленных компонентных значений и
  по каждому C1–C5 каналу — число точек, фактический max-gap и сохранённые диапазоны глубин.
  Отображение читает typed `Dataset.gas_conditioning_qc` и ничего не пересчитывает; отсутствие
  исторического provenance показывается явно. Подписи синхронизированы для RU/KK/EN.
- Завершён PROJ-02: перед заменой `.geologpkg` приложение проверяет открытую ревизию по SHA-256,
  готовит и повторно открывает staging, сохраняет прежний проект как self-contained recovery-
  пакет и только затем выполняет atomic replace. Для каждого пути остаются пять последних
  проверенных копий; команда **«Восстановить recovery-копию...»** создаёт новый файл и никогда не
  перезаписывает canonical. Ежедневный append теперь требует рабочий `.geologpkg` и автоматически
  сохраняется; duplicate остаётся no-op, а внешний конфликт сохраняет изменения в памяти как
  dirty без ложного сообщения об успехе. Legacy JSON сохраняется через изолированный staging и
  остаётся совместимым для ручного `Ctrl+S`.
- Завершена единая пользовательская цепочка «Источник → Файл проекта → Экспорт». Постоянная
  панель показывает исходный файл, полный путь активного проекта либо «не сохранён» и отделяет
  LAS-результат от `Ctrl+S`. Кнопка **«Сохранить LAS»** после прямого Paradox- и GS2-импорта
  открывает один штатный экспорт только после успешной регистрации Dataset; отмена и ошибка
  ничего не экспортируют. Инструкции RU/KK/EN также уточняют действующую защиту dirty-сессии при
  закрытии, не выдавая её за общий autosave последующих ручных правок.
- Усилен ежедневный append: контроллер корректно перепривязывается после открытия проекта,
  повторно проверяет SHA-256 перед commit и отклоняет несовпадающие `WELL/UWI/API`. Локальные,
  перенесённые и расчётные кривые больше не блокируют новый исходный LAS: старые значения
  сохраняются, новый суффикс заполняется `NaN`, а расчётные кривые помечаются для пересчёта.
  Начальный raw LAS снова используется как export template, паспорт включает все LAS-ревизии.
- В приложение добавлен трёхъязычный помощник безопасного проекта и ежедневного наращивания,
  контекстные подсказки выбора dataset/sync-folder/preview и явное напоминание сохранить
  `.geologpkg`. Основные RU/KK/EN инструкции теперь описывают один активный проект, версии,
  duplicate/conflict, печать трёх языков, перенос и обращение с диагностикой.
- Инкрементальное обновление планшета после вставки кривой теперь синхронизирует график и шапку
  при add/undo/redo, учитывает original/canonical mnemonic, очищает stale render cache и безопасно
  отключает карандаш при удалении его последней цели, не перестраивая виджеты дорожек.
- Добавлен переносимый `.geologpkg`: versioned project JSON, исходный первый и суточные LAS,
  изображения, manifest размеров/SHA-256, bounded безопасное открытие и атомарное сохранение.
  Legacy `.geolog.json` остаётся совместимым; project format обновлён до v23.
- Ежедневный LAS можно выбирать из локальной папки, синхронизируемой серверным клиентом.
  Провайдер read-only повторно проверяет size/mtime/SHA-256; duplicate source не меняет проект,
  конфликт перекрытия отклоняется до мутации, а append хранит provider и before/after hash.
- Литология, стратиграфия, описания шлама, тексты ЛБА, заключения и аннотации сохраняют отдельные
  RU/KK/EN версии. Планшет и Masterlog/PDF выбирают язык из одного проекта. Сквозной тест покрывает
  reopen, append, duplicate, conflict, три печати и перенос пакета на другой компьютер.

- Во всех редакторах форм и дорожек добавлены сохраняемые настройки направления текста для
  ЛБА («Цвет / Битум») и кальциметрии («Кальцит / Дол. / Н.О.»), а также включаемые по
  умолчанию границы интервалов описания пород, которые можно скрыть перед печатью. Все
  заводские кальциметрические формы теперь содержат кальцит, доломит и нерастворимый остаток.
  Схемы формы и планшета обновлены до v16/v24 с обратной миграцией.
- Полный геологический отчёт теперь экспортируется в PDF, XLSX и DOCX. Офисные варианты
  включают метровую сводку, фактические пробы, состав пород, описание, стратиграфию,
  кальциметрию, все поля ЛБА и min/mean/max для Total Gas, компонентов и их суммы.
- В заводской каталог добавлены локализованные A4 Composite Log в книжной и альбомной
  ориентации с GR/SP/CALI/BS, логарифмическими ILD/ILM/MSFL, RHOB/NPHI/PEF/DRHO, DT,
  литологией, стратиграфией и описанием пород. Начальные масштабы редактируются.
- В каталог описаний пород добавлен трёхъязычный шаблон доломитов светло-серых с
  желтоватым оттенком, скрытокристаллических, массивных и микротрещиноватых.
- При близких голосах нефтяной и газовой групп ОПУС Газомер отчёт больше не выдаёт
  безусловно один тип флюида: показывает альтернативу «нефть или горючий газ», а при
  поддержке ниже 75% — «возможно, нефть или горючий газ». Точный класс, голоса формул и
  исходные показатели сохраняются в таблице для проверки.
- Устранено повторяющееся падение Windows quality gate на GitHub: вычисление допуска
  регулярного окна ОПУС теперь явно приводит машинную точность NumPy к встроенному `float`,
  поэтому `mypy 1.19.1` из release workflow больше не выводит ошибку сложения несовместимых
  типов. Проверка не отключена и её строгость не снижена.
- Профиль «ОПУС Газомер» обновлён до `1.1.0` и стал первичным источником подписи каждого
  интервала: в заголовке показывается точный класс 1–6 по пяти формулам и голосам книги,
  Haworth/Pixler остаётся только отдельным сравнением. Измеренный ноль компонента теперь
  участвует в формулах как число; деление на ноль блокирует только затронутый показатель,
  поэтому остальные валидные голоса могут дать класс. При классе 7 отчёт показывает точную
  причину и распределение голосов, а не размытый резерв. Если TotalGas отсутствует или
  разрешён неоднозначно, применяется запрошенная синхронная сумма C1–C5 с явной подписью
  `Σ(C1–C5)` и предупреждением. На контрольном проекте исправление дало прямой результат для
  всех 64 интервалов: 63 — класс 3 «Горючий газ», один — класс 2 «Нефть».
- Для узкой колонки ЛБА добавлена отдельная настройка направления подписей «Цвет / Битум»:
  горизонтально, вертикально снизу вверх или вертикально сверху вниз. Вертикальное направление
  используется по умолчанию, балл остаётся горизонтальным, выбранный вариант сохраняется в
  проекте и восстанавливается при следующем открытии. Настройка включена во все заводские
  формы с ЛБА, переносится между планшетом и пользовательской формой и сохраняется в form
  schema v15; формы v1–v14 мигрируют к вертикальному направлению снизу вверх.
- Отчёт «Интерпретация кальциметрии и ЛБА» расширен до полного геологического отчёта:
  добавлены производная метровая таблица пород с фактическим покрытием отбора, состав и
  описание каждой пробы шлама, стратиграфия по пробам и по всей скважине, полная кальциметрия
  и все поля ЛБА. Для каждого фактического интервала выводятся минимум, среднее и максимум
  отдельной кривой `Total Gas`, всех найденных компонентов и отдельной суммы компонентов.
  Отсутствующий `Total Gas` не подменяется: сумма всё равно рассчитывается независимо по
  доступным компонентам.
- Предпросмотр полного геологического отчёта получил независимую вертикальную и горизонтальную
  прокрутку с постоянно видимыми полосами: длинный разрез можно просматривать по всем
  интервалам, а широкие таблицы — без сжатия столбцов и потери содержимого. Из газовой строки
  убрано служебное количество отсчётов — остаются только минимум, среднее и максимум.
  Экспортируемый PDF не изменяет ширину из-за настроек окна.
- Исправлена читаемость окна «Интерпретация кальциметрии и ЛБА» в тёмной теме: canvas
  предварительного просмотра, HTML-страница, заголовки и ячейки теперь явно используют белый
  фон и тёмный текст, поэтому системная тёмно-серая палитра больше не перекрывает содержимое.
- Завершены `OPUS-06/07`: regression matrix теперь проверяет совпадение готового Gasomer
  snapshot в HTML, XLSX, DOCX, PDF и print HTML вместе с формулами, классом, пятью голосами,
  QC, provenance и явной errata `AB2>AB5=250000` → `AB2>=250000`. Gasomer HTML разбит на
  пагинируемые блоки, поэтому provenance/errata/QC больше не обрезаются на границе PDF-страницы.
  Для регулярной depth-оси detector получил bounded chunked rolling
  median/MAD fast path, нерегулярная ось сохраняет physical-window fallback. Benchmark
  25k/100k/1M подтвердил близкое к линейному масштабирование: на 1M строк batch занял 0,381 с,
  detector 8,168 с, additional traced peak — 185/119 MiB. Export/print по-прежнему не
  пересчитывают формулы. До production-калибровки остаётся полевая задача `OPUS-08`.
- Завершён `OPUS-05`: immutable report snapshot теперь хранит профиль/статус, точные пять
  формул, source curves и units, явный LOD независимого TotalGas, detector evidence, прямой
  класс и support интервала, пять медианных значений/голосов, valid rows, QC distributions и
  SHA-256/provenance книги. UI принимает LOD в исходной единице TotalGas; ноль означает
  «не задан», поэтому detector не получает скрытый порог. HTML и общий PDF/print path, XLSX и
  DOCX отображают один готовый snapshot без повторного расчёта; исторический ОПУС и независимый
  Haworth/Pixler остаются отдельными результатами.
- Завершён `OPUS-04`: versioned detector выделяет проявления по локальному robust-фону
  TotalGas, `ΔTG`, robust z-score и контрасту с обязательным приборным LOD-floor. Параметры
  помечены как engineering defaults до полевой калибровки. Порог `0,1 % об.` не является hard
  gate: контрастное событие на фоне `0,0001 %` сохраняется с warning, ровный низкий фон не даёт
  ложного интервала, а смена фона по стволу не скрывает последующий пик. ppm/% и прямой/обратный
  порядок глубин дают одинаковый результат; missing/invalid TotalGas не маскируются.
- Завершён `OPUS-03`: интервал агрегирует только уникальные классы синхронных строк, сохраняя
  support, распределения классов/голосов, число валидных строк и QC каждого показателя; ничья
  остаётся неопределённой. Workbook-compatible независимые MAX вынесены в отдельный режим с
  обязательным maximum span, compatibility marker и глубиной происхождения каждого максимума.
  Тест доказывает и явно предупреждает, когда legacy MAX создаёт состав, отсутствующий на любой
  реальной глубине. Никакой глобальный MAX по всей скважине в основной расчёт не добавлен.
- Завершён расчётный этап `OPUS-02`: добавлено чистое vectorized-ядро профиля `OPUS Gasomer`
  по синхронным C1–C5 и независимому TotalGas. Поддержаны точное ppm↔`% об.`, пять показателей,
  data-driven палетки, уникальная мода без случайного разрешения ничьей и раздельные QC states
  для пропуска, измеренного нуля, below LOD и некорректного значения. Значение на LOD доступно,
  отсутствие LOD даёт warning, source arrays не изменяются. Старый ОПУС и Gas Ratio остались
  численно неизменными; detector, интервалы и пользовательский отчёт будут подключены отдельно.
- Завершён `OPUS-01`: первичная книга `Газомер.xls` прочитана только для чтения и сверена по
  SHA-256; пять формул, все границы `Y4:AC4`, контрольная строка и `MODE(Y4:AC4)` перенесены в
  versioned JSON-профиль и неизменяемый golden fixture. Добавлено чистое scalar-ядро и проверки
  каждой границы ниже/на/выше. Ошибка `AB2>AB5=250000` оформлена как явная errata и исправлена
  на включительное `AB2>=250000`. Интернет-фактчекинг разделил происхождение формул:
  `OPUS_GM_1/2` имеют открытую проверку, `GM_3/4` — вторичную, `GM_5` остаётся
  workbook-derived. Whole-well runtime и пользовательский отчёт пока не подключены.
- Создан утверждённый инженерный контракт
  [OPUS_GASOMER_IMPLEMENTATION.md](OPUS_GASOMER_IMPLEMENTATION.md) для будущего отдельного
  профиля **«ОПУС Газомер»**. В нём зафиксированы транскрипция пяти формул предоставленной
  книги, отличие нормализации на независимый TotalGas от исторического ОПУС, запрет глобальных
  независимых MAX по многокилометровому LAS, построчный/интервальный алгоритм, LOD, явная ничья
  голосов, локальный адаптивный фон и решение не использовать `0,1 % об.` как hard gate.
  Единый план дополнен задачами `OPUS-01…08`; архитектура, требования, формулы, тестовая матрица,
  навигация и каталоги источников синхронизированы. Изменение документирует будущую реализацию и
  не меняет работающие Gas Ratio/Haworth/Pixler и текущий исторический профиль ОПУС.
- Обновлено окно **«Справка → О программе»**: установлен новый встроенный логотип
  GEOLOG_GASRATIO_Pixler, добавлен презентационный обзор назначения продукта и полная
  RU/KK/EN-локализация версии, описания и контактного блока.
- Добавлен отдельный, не изменяющий стандартный расчет, вариант отчёта ОПУС с
  безопасным приведением исходных ppm/% к рабочим `% об.`. Четыре фактчекингом
  подтвержденные скрининговые кривые по
  относительному составу C1-C5: `OPUS3`, `OPUS4`, `OPUS_K1_3`, `OPUS_1_5`.
  Они рассчитываются на всей глубинной сетке только по команде «Рассчитать ОПУС».
  В PDF/DOCX/XLSX добавлен паспорт методики с формулами, единицами, правилом
  интерпретации, источником и степенью его подтверждения. Предварительная подпись
  флюида выдаётся только при единственном пересечении опубликованных диапазонов по
  отсчётам выше порога аномалии; иначе автоматически выводится явно помеченный
  резерв Haworth/Pixler или неопределённый тип.
  `OPUS5_REF` и принудительное голосование Integration Kit не выполняются без
  независимого TotalGas и доменной валидации. Исправлена потеря всех
  найденных интервалов при нулевой медиане по скважине: ограничения фона и контраста
  теперь квалифицируют применимость ОПУС, но не удаляют газовые аномалии. Графики
  дополнительного PDF теперь показывают `OPUS_TG_PCT` и показатели ОПУС, а не только
  стандартный `TG_CALC`. Для каждого выделенного интервала добавлена консервативная
  подпись «газ», «нефть», «газоконденсатная/газонефтяная залежь» или
  «окисленная/остаточная нефть»; неоднозначные пересечения так и помечаются.
  Haworth/Pixler сохранён как независимая проверка. В источниках отдельно отмечено,
  что `OPUS3/OPUS4` имеют открытую сверку формул, а `OPUS_K1_3/OPUS_1_5` и диапазоны
  — проверяемую вторичную; ОПУС не выдаётся за ГОСТ/ISO-стандарт.
- Полностью проверена локализация всех 19 встроенных планшетных форм, десяти готовых A4
  Masterlog-форм и десяти парных шапок. В RU/KK/EN теперь переключаются названия форм, колонок,
  параметров, газовых шкал и служебных полей печатной шапки; устранены английские подписи параметров в
  русских и казахских A4-формах и русские заголовки в английской печати. Международные
  мнемоники, химические формулы и единицы измерения сохранены без перевода. Пользовательская
  копия готовой Masterlog-формы создаётся сразу на выбранном языке. Существующая русская
  подпись «Абсолютные газы C1–C5» теперь также переводится на лету как
  «C1–C5 абсолюттік газдары» / «Absolute gas C1–C5» без пересоздания формы. Тот же runtime-
  механизм теперь использует полный каталог видимых A4-форм: составные заголовки, группы,
  параметры и газовые подписи глубинных/временных, книжных/альбомных форм переводятся сразу
  после смены языка; произвольные пользовательские названия не изменяются.
- В заводской форме **MASTERLOG — A4, альбомная** системная колонка `INTERPRETATION`
  отображается как «Описание пород». В **MASTERLOG — A4, книжная** добавлена такая же колонка;
  остальные колонки сжаты до проверенных безопасных ширин, и вся форма занимает `714 px` при
  доступных `718 px`, поэтому помещается на книжный A4 без скрытого масштабирования. Для
  четырёхзначных отметок глубинная колонка расширена до `64 px` за счёт газовой колонки `144 px`.
- Универсальный импорт сокращён до одного выбора файла: LAS, CSV/TXT, Excel, Paradox DB и GS2
  определяются по расширению. Обычный LAS использует совместимый режим, а строгая и ручная
  политики сохранены в отдельной команде расширенного импорта. Import Review стал компактным:
  итог и каналы видны сразу; индекс/NULL, ручное сопоставление, технические столбцы и подробные
  предупреждения раскрываются по запросу, а критические ошибки автоматически открывают детали.
- Колонка системного типа `INTERPRETATION` теперь показывает сохранённые описания пород на
  планшете и в Masterlog/PDF/печати, сохраняя пользовательское отображаемое название. В режиме
  выбора `Shift + левая кнопка` создаёт произвольный интервал описания, после чего можно точно
  исправить кровлю и подошву, выбрать готовый шаблон RU/KZ/EN либо ввести свободный rich text.
  Двойной щелчок повторно открывает описание. Удаление описания не удаляет состав пробы, ЛБА и
  кальциметрию; существующие интервалы интерпретации сохраняются. Для коротких интервалов
  добавлены автоматический перенос слов, уменьшение шрифта, безопасное сокращение с многоточием
  и выравнивание слева/по центру/справа. Экранный и печатный текст ограничен границами интервала;
  после увеличения масштаба полный экранный текст восстанавливается автоматически. Изменение
  ширины колонки теперь запускает повторную адаптацию по фактической ширине viewport. Добавлен
  сохраняемый флажок переноса слов, включённый по умолчанию; без переноса строка уменьшается и
  безопасно сокращается по ширине.
- Устранено накопление скрытых PDF при предпросмотре и физической печати: эти режимы теперь
  рендерят документ напрямую и не создают бессрочную копию при каждом `paintRequested`.
  При запуске безопасно удаляются старые timestamp-копии и их аварийные `.tmp` только из
  выделенного каталога приложения; каталог с посторонними файлами не принимается во владение.
  Новые атомарные export-времянки имеют явный префикс `geolog-export-`, а остатки старше суток
  удаляются перед повторным экспортом того же итогового файла.
- Проверен архив GeoScape2: встроенный каталог покрывает все 317 `GID` из `Sensors.DB`, включая
  `iC4/nC4/iC5/nC5`. Добавлены контролируемые международные варианты изомерных, ROP- и
  bit-size-мнемоник.
- Эквивалентные числовые дубли после объединения LAS больше не создают ложную неоднозначность;
  реально отличающиеся каналы по-прежнему требуют выбора оператора.
- По руководству GeoScape II подтверждён семикомпонентный выход хроматографа. Старые
  `C4/C5` рядом с `iC4/iC5` теперь распознаются как контекстные алиасы `nC4/nC5` без
  вычитания, изменения source-кривых или выдуманных значений; явные total-каналы и идентичные
  iso-дубли остаются неподставленными. Канонический семикомпонентный набор и состав базового
  mud log дополнительно сверены с официальными материалами Schlumberger/SLB.
- Комплексная газовая A4-форма приведена к отраслевому порядку integrated gas log:
  `Depth/ROP → C1–C5 → Total Gas → normalized C1–C5 → relative composition →
  Wetness/Balance/Character и изомеры → Pixler`. Полные `iC4/nC4/iC5/nC5` сохраняются,
  если присутствуют в источнике; единицы исходных ROP и газовых каналов не подменяются.
- Повторная шапка колонок теперь всегда печатается на отдельной финальной странице, а не внутри
  последней страницы планшета. Поэтому ограничение по высоте больше не уменьшает её ширину:
  шапка использует тот же масштаб по ширине, что и график. Все семь строк C1–nC5 входят в обе
  шапки; проверка выполнена на реальном LAS, GS2 time, BLData, старой DB и synthetic
  seven-component regression.
- Off-scale значения больше не превращаются в `NaN`-острова: непрерывный сегмент проходит через
  ограниченную off-screen область и обрезается viewport/PDF, а реальные `NaN` и недопустимые
  logarithmic values остаются разрывами. Экстремальные выбросы ограничены безопасным overscan.
- Экран интерпретации получил явный сценарий `1. входы → 2. расчёт → 3. проверка →
  4. печать/экспорт`; шаг 4 открывает готовый отчёт и переводит фокус к печатным действиям.
- Объединены calculation и render continuity rules: C1–C5 и производные газовые кривые кондиционируются на полном общем depth basis, короткие sparse updates образуют линии через явный segment mask, а длинные остановки и реальные нули сохраняются как разрывы.
- Добавлен общий Qt-независимый контракт вертикальной шкалы, tablet layout v22 и form schema v14: общий шаг задаётся один раз, а каждая графическая колонка может выбрать автоматический режим, цифры и риски, только риски или отключение и настроить частоту. Настройка доступна и в редакторе живой колонки, и в редакторе структуры формы на RU/KK/EN, сохраняется в пользовательском шаблоне и переносится на экран/PDF; колонка не может создать собственные значения глубины или Y-координаты. Формы v1–v13 мигрируют к безопасному видимому автоматическому режиму.
- Введён Qt-независимый контур conditioning газовых данных: C1–C5 обрабатываются на неизменяемой
  рабочей копии до расчёта `TG_CALC`, относительных компонентов, Haworth, изомерных отношений и
  Pixler. Интерполируются только короткие bounded gaps; длинные остановки, края диапазона и
  измеренные нули сохраняются. Поддерживаются возрастающая/убывающая глубина и монотонные
  duplicate-depth rows, возвращаются interpolation masks и фактический max-gap по компоненту.
- `ProjectSession.calculate_basic_gas_ratios()` переведён на conditioned calculation profile
  `2.0`: исходные LAS-кривые не изменяются, повторный расчёт обновляет существующие derived curves,
  а provenance явно отличает новый workflow. Добавлены domain, session и rendering regression
  tests; обновлены единый план, архитектурный контракт, тестовая матрица и документация формы.
- Стандартный расчёт интерпретации создаёт видимые `C1_NORM`, reference-нормализованные C1–C5 и
  `TG_NORM` по явно показанным ROP/BIT/FLOW/E. Для разреженных тяжёлых компонентов доля C2–C5
  считается интегрально по интервалу. Готовые нормализованные кривые из LAS/GS2 распознаются и
  защищены от перезаписи.
- Интерпретация перспективных интервалов использует версионированную палетку Wh/Bh/Ch
  Haworth/DATALOG и диапазоны Pixler. Газ и ЛБА сопоставляются как согласованные, частично
  согласованные, расходящиеся или смешанные признаки без подмены заключения геолога.
- Каталог планшетных форм сокращён до недублирующих рабочих профилей. Для них добавлены A4-шапки
  portrait/landscape, автоматический выбор пары и опциональный повтор заголовков колонок.
- Добавлена комплексная газовая A4-форма C1–C5: абсолютные, суммарные, нормализованные и
  относительные газы, Haworth, изомеры и Pixler. В A4 виден один общий depth track, внутренние
  синхронные depth tracks сохранены.
- Во вкладке отчётов добавлена «Разгонка газовой смеси»: временная диаграмма C1–C5, фон, состав
  пробы, Wh/Bh/Ch, Pixler, предварительная категория, PDF/печать и компактный режим.
- Исправлена читаемость отчётов при тёмной системной теме.
- Добавлена вкладка «Отчёты по интерпретации»: безопасные Gas Ratio/Haworth/Pixler, `C1_NORM`,
  `DEXP/DEXPC`, поиск аномалий, предварительная интерпретация и XLSX/DOCX/PDF/print export.
- Отсутствие PyMuPDF/`fitz` в устаревшем `.venv` больше не блокирует запуск всего приложения;
  вкладка файлов показывает команду обновления зависимостей.
- Добавлена независимая вкладка «Файлы»: PDF/изображения, merge/split, DOCX, логотипы,
  безопасные архивы, инженерный калькулятор и расчёт datum/GL/wellhead/DF/RT/KB-RKB.
- Добавлен полноэкранный визуальный редактор шапок и форм с WYSIWYG, инспектором геометрии,
  адаптивными toolbar/overflow и исправленным SKF import.
- Добавлены раздельные каталоги печатных шапок и логотипов, factory Masterlog/суточные/
  технологические/аварийные шапки и выбор любой шапки для любой формы A4/A3.
- Исправлены разрывы временных кривых GeoScape2/GS2 и GeoScape/Paradox: sparse updates
  соединяются только в экранной геометрии, source NaN не изменяются, реальные time gaps остаются.
- Закрыт PERF-01: acquisition использует атомарный `append_many()` batch 64, геометрические
  buffers, logical rollback и incremental record/dataset/events hash chains.
- Исправлен временной планшет после импорта GS2: ширина DATETIME-оси, canvas и групповые заголовки
  согласованы, dataset/form/geology устанавливаются одним render pass.
- Закрыт SEC-04: WITS0 retention ограничен каталогом с application marker; non-loopback bind
  требует подтверждения и CIDR allowlist.
- Закрыт SEC-03: LAS/XML читаются bounded streaming-потоком; DTD/entity/external entity/notation
  блокируются до materialization.
- Стабилизирован Windows Release gate: line endings, MIME DOCX без Registry, secret scan,
  headless Qt matrix, thumbnails/resources, mypy, QPdfDocument и platform lock hashes.
- Закрыт SEC-02: ETP multipart ограничен размером, количеством частей и временем сборки.
- Подготовлена автоматическая часть REL-03: Windows GUI/HiDPI/PDF matrix для 100/125/150/200%;
  physical-printer gate остаётся ручным до фактического отпечатка.
- Закрыт REL-02: hash-pinned Windows x86-64/Python 3.11 runtime, CycloneDX SBOM,
  dependency/secret/Bandit gate и отдельные CI artifacts.
- Закрыт REL-01: mypy backlog сокращён до нуля, усилены runtime-контракты acquisition/ETP/WITS/
  WITSML/UI и стабилизирован Qt lifecycle полного Windows test gate.
- Проведён аудит поддерживаемости, производительности и безопасности; усилены TLS/redirect,
  XML/SVG, Paradox allocations, sidecar integrity и spreadsheet formula neutralization.
- Factory localization больше не перезаписывает пользовательские подписи; документация сокращена
  до одного канонического плана, changelog и синхронных инструкций RU/KK/EN.
- Пользовательские project/LAS assets исключены из новых коммитов; GS2/Paradox fixtures и
  regression tests обезличены.

## 0.7.93

- Runtime-переключение RU/KK/EN для стандартных форм, секций, технологических параметров и
  каталожных пород.
- Пользовательские подписи и свободные описания сохраняются без перевода.
- Project `v22`, form `v13`, tablet layout `v21`.

## Крупные этапы

- **0.7.80–0.7.93:** WITSML/ETP foundation, security/release gates, report pipeline, complex gas
  forms, print headers, HiDPI/PDF acceptance и архитектурная стабилизация.
- **0.7.73–0.7.79:** WITS0 raw capture, parser, Import Review, append-only acquisition,
  live view, recovery/soak tooling и offline WITSML import.
- **0.7.60–0.7.72:** compact tablet headers, form catalog, diagnostics, responsive toolbars
  и graph symbols.
- **0.7.31–0.7.59:** command/mutation boundaries, semantic dictionary, report pipeline,
  acquisition replay и editing stability.
- **0.7.16–0.7.30:** Paradox/GeoScape import, annotations, dataset workflows и tablet
  interaction architecture.
- **0.7.0–0.7.15:** universal workspace, LAS Editor, constructor, printing, form engine,
  stratigraphy и curve editing.

## CI — автоматическое удаление завершённых временных веток (29.10.2026, PR-проверка)

- Отдельный `workflow_run` запускает проверяемую очистку только после успешного Release Gate актуальной `main`; три обязательных Windows Gate не меняются.
- Удаляются только подтверждённо объединённые, неизменённые и незащищённые `codex/*`/`fix/*` ветки без активных PR. Сомнительные/рабочие ветки сохраняются.
- Добавлены отрицательные и положительные offline-regressions на выполнение и отказ удаления. Отдельные исходные WITS/LAS и расчётное ядро не затронуты.



## INTERP-GEO-01 — optional source-bound measured-field Word evidence (30.10.2026)

Standard and polished DOCX services now support opt-in source-bound measured LBA/calcimetry field selection. Localized Word tables show exact MD coverage and gaps for approved fields, keep recorded zero distinct from absent assay, and revalidate geological identity before overwriting output. Invalid and stale confirmations fail without changing existing documents. Original unselected Word output remains unchanged. Added regression tests; Qt Word UI integration, signed Passport and field/printer acceptance are separate work.

