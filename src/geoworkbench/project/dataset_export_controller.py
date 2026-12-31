from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from math import isfinite
from pathlib import Path
from typing import Any

from geoworkbench.brand import APPLICATION_DISPLAY_NAME
from geoworkbench.data.dataset_json_export import export_dataset_json
from geoworkbench.data.dataset_parquet_export import export_dataset_parquet
from geoworkbench.data.las_export_plan import (
    LasExportAnalysis,
    LasExportPlan,
    LasExportVersion,
    analyze_las_export,
)
from geoworkbench.data.selection_export import (
    export_selection_excel,
    export_selection_text,
)
from geoworkbench.data.report_document_export import (
    export_report_docx,
    export_report_html,
)
from geoworkbench.domain.models import Dataset, ExportProfile, new_id
from geoworkbench.project.session import ProjectSession
from geoworkbench.printing.form_report_document_control import form_report_document_control
from geoworkbench.printing.report_document_control import ReportDocumentControl
from geoworkbench.services.localization import AppLanguage
from geoworkbench.services.las_geology import dataset_with_well_geology
from geoworkbench.services.las_geology_metadata import (
    append_las_geology_metadata,
    geology_metadata_from_las_bytes,
    geology_export_plan_from_well,
    render_las_geology_metadata_section,
)
from geoworkbench.services.rock_code_dictionary import (
    RockCodeDictionary,
    apply_dictionary,
    append_las_dictionary,
    dictionary_from_las_bytes,
    dictionary_from_session,
    load_dictionary,
    save_dictionary,
)
from geoworkbench.services.report_definition import (
    ReportDefinition,
    ReportDefinitionError,
    ReportIntervalContext,
    ResolvedReportDefinition,
    resolve_report_definition,
)


def export_las(
    dataset: Dataset,
    target: Path,
    *,
    overwrite: bool = False,
    source_document: Any = None,
    plan: LasExportPlan | None = None,
    finalize: Callable[[Path], None] | None = None,
) -> Path:
    """Lazy LAS adapter boundary kept patchable for headless controller tests."""

    from geoworkbench.data.las_adapter import export_las as adapter_export_las

    return adapter_export_las(
        dataset,
        target,
        overwrite=overwrite,
        source_document=source_document,
        plan=plan,
        finalize=finalize,
    )


@dataclass(slots=True)
class DatasetExportController:
    session: ProjectSession

    def save_selection_profile(self, name: str, curve_ids: list[str]) -> ExportProfile:
        dataset = self._require_current_dataset()
        normalized_name = name.strip()
        if not normalized_name:
            raise ValueError("Имя профиля экспорта не может быть пустым")
        if any(
            profile.name.casefold() == normalized_name.casefold()
            for profile in self.session.project.export_profiles.values()
        ):
            raise ValueError(f"Профиль экспорта уже существует: {normalized_name}")
        missing = [curve_id for curve_id in curve_ids if curve_id not in dataset.curves]
        if missing:
            raise KeyError(f"Кривые не найдены: {', '.join(missing)}")
        mnemonics = tuple(
            dict.fromkeys(
                dataset.curves[curve_id].metadata.original_mnemonic for curve_id in curve_ids
            )
        )
        profile = ExportProfile(new_id(), normalized_name, mnemonics)
        self.session.project.export_profiles[profile.profile_id] = profile
        self.session.dirty = True
        return profile

    def resolve_profile_curve_ids(self, profile_id: str) -> tuple[str, ...]:
        try:
            profile = self.session.project.export_profiles[profile_id]
        except KeyError as exc:
            raise KeyError(f"Профиль экспорта не найден: {profile_id}") from exc
        dataset = self._require_current_dataset()
        resolved: list[str] = []
        missing: list[str] = []
        for mnemonic in profile.curve_mnemonics:
            curve = dataset.curve_by_mnemonic(mnemonic)
            if curve is None:
                missing.append(mnemonic)
            else:
                resolved.append(curve.metadata.curve_id)
        if missing:
            raise ValueError("В текущем наборе отсутствуют кривые: " + ", ".join(missing))
        return tuple(resolved)

    def delete_selection_profile(self, profile_id: str) -> None:
        if profile_id not in self.session.project.export_profiles:
            raise KeyError(f"Профиль экспорта не найден: {profile_id}")
        del self.session.project.export_profiles[profile_id]
        self.session.dirty = True

    def default_las_plan(self) -> LasExportPlan:
        dataset = self.session.current_dataset
        if dataset is None:
            raise RuntimeError("Сначала выберите набор данных")
        null_value: float | None = None
        raw_null = dataset.headers.get("NULL")
        if raw_null is not None:
            try:
                candidate = float(raw_null.strip().replace(",", "."))
                if isfinite(candidate):
                    null_value = candidate
            except ValueError:
                pass
        report = self.session.import_reports.get(dataset.dataset_id)
        if null_value is None and report is not None:
            null_value = report.source.null_value
        version = LasExportVersion.V2_0
        wrap = False
        declared_version = dataset.version_headers.get("VERS", "").strip()
        if declared_version.startswith("1.2"):
            version = LasExportVersion.V1_2
        elif declared_version.startswith("2"):
            version = LasExportVersion.V2_0
        wrap = dataset.version_headers.get("WRAP", "").strip().casefold() in {
            "yes",
            "y",
            "true",
            "1",
        }
        if report is not None:
            source_version = (report.source.las_version or "").strip()
            if source_version.startswith("1.2"):
                version = LasExportVersion.V1_2
            elif source_version.startswith("2"):
                version = LasExportVersion.V2_0
            wrap = (report.source.wrap or "").strip().casefold() in {"yes", "y", "true", "1"}
        return LasExportPlan(
            version=version,
            wrap=wrap,
            null_value=null_value if null_value is not None else -9999.25,
        )

    def analyze_current_las_export(
        self,
        plan: LasExportPlan,
    ) -> LasExportAnalysis:
        dataset = self.session.current_dataset
        if dataset is None:
            raise RuntimeError("Сначала выберите набор данных")
        dataset = dataset_with_well_geology(self.session)
        return analyze_las_export(
            dataset,
            plan,
            self._source_document(dataset),
        )

    def export_current_las(
        self,
        target: Path,
        *,
        overwrite: bool = False,
        plan: LasExportPlan | None = None,
    ) -> Path:
        dataset = self.session.current_dataset
        if dataset is None:
            raise RuntimeError("Сначала выберите набор данных")
        export_dataset = dataset_with_well_geology(self.session)
        dictionary = dictionary_from_session(self.session)
        well = self.session.current_well
        geology_plan = (
            geology_export_plan_from_well(well)
            if well is not None and (well.lithology or well.cuttings or well.stratigraphy)
            else None
        )
        expected_geology = None
        if geology_plan is not None:
            # Reject an unreadable metadata payload before creating the LAS file.
            expected_geology = geology_metadata_from_las_bytes(
                render_las_geology_metadata_section(geology_plan.metadata)
            )
            if expected_geology is None:
                raise ValueError("Portable geology metadata cannot be read back")

        def finalize(staged: Path) -> None:
            # Work only on the adapter's temporary file, never on the user's
            # destination. Both optional blocks must be readable before commit.
            if dictionary.entries:
                append_las_dictionary(staged, dictionary)
            if geology_plan is not None:
                append_las_geology_metadata(staged, geology_plan.metadata)
            raw = staged.read_bytes()
            if dictionary.entries and dictionary_from_las_bytes(raw) != dictionary:
                raise ValueError("Portable LAS rock dictionary cannot be read back")
            if expected_geology is not None and geology_metadata_from_las_bytes(raw) != expected_geology:
                raise ValueError("Portable LAS geology metadata cannot be read back")

        return export_las(
            export_dataset,
            target,
            overwrite=overwrite,
            source_document=self._source_document(dataset),
            plan=plan,
            finalize=finalize if dictionary.entries or geology_plan is not None else None,
        )

    def export_current_rock_dictionary(
        self,
        target: Path,
        *,
        name: str | None = None,
        source: str = f"{APPLICATION_DISPLAY_NAME} project",
    ) -> Path:
        """Export the active project's numeric LAS mappings as a sidecar JSON."""

        dictionary = dictionary_from_session(self.session, name=name, source=source)
        if not dictionary.entries:
            raise ValueError("В проекте нет числовых кодов пород для экспорта")
        return save_dictionary(target, dictionary)

    def import_rock_dictionary(self, source: Path) -> tuple[RockCodeDictionary, int, int]:
        """Merge a portable dictionary into the current project."""

        dictionary = load_dictionary(source)
        created, updated = apply_dictionary(self.session, dictionary)
        return dictionary, created, updated

    def _source_document(self, dataset: Dataset) -> Any:
        """Use the initial LAS as the header template for a composite dataset."""

        direct = self.session.source_documents.get(dataset.dataset_id)
        if direct is not None:
            return direct
        revisions = sorted(
            dataset.source_revisions,
            key=lambda item: item.provider_kind != "initial_import",
        )
        for revision in revisions:
            document = self.session.source_documents.get(revision.artifact_id)
            if document is not None:
                return document
        return None

    def resolve_report(
        self,
        definition: ReportDefinition,
        *,
        context: ReportIntervalContext | None = None,
        require_curves: bool = False,
    ) -> ResolvedReportDefinition:
        dataset = self._require_current_dataset()
        return resolve_report_definition(
            dataset,
            definition,
            context=context,
            require_curves=require_curves,
        )

    def export_resolved_report_text(
        self,
        target: Path,
        report: ResolvedReportDefinition,
        *,
        delimiter: str = ",",
        overwrite: bool = False,
        language: AppLanguage | str | None = None,
    ) -> Path:
        dataset = self._dataset_for_resolved_report(report)
        start, end = self._numeric_interval_bounds(report)
        return export_selection_text(
            dataset,
            target,
            list(report.curve_ids),
            start,
            end,
            delimiter=delimiter,
            overwrite=overwrite,
            language=language,
            unavailable_mnemonics=report.unavailable_channel_mnemonics,
            row_indices=report.interval.indices,
        )

    def export_resolved_report_excel(
        self,
        target: Path,
        report: ResolvedReportDefinition,
        *,
        overwrite: bool = False,
        language: AppLanguage | str = AppLanguage.RU,
    ) -> Path:
        dataset = self._dataset_for_resolved_report(report)
        start, end = self._numeric_interval_bounds(report)
        return export_selection_excel(
            dataset,
            target,
            list(report.curve_ids),
            start,
            end,
            overwrite=overwrite,
            language=language,
            unavailable_mnemonics=report.unavailable_channel_mnemonics,
            row_indices=report.interval.indices,
            document_control=self._document_control_for_report(report, language),
        )

    def export_resolved_report_docx(
        self,
        target: Path,
        report: ResolvedReportDefinition,
        *,
        overwrite: bool = False,
        language: AppLanguage | str | None = None,
    ) -> Path:
        dataset = self._dataset_for_report_document(report)
        return export_report_docx(
            dataset,
            target,
            report,
            overwrite=overwrite,
            language=language,
            document_control=self._document_control_for_report(report, language),
        )

    def export_resolved_report_html(
        self,
        target: Path,
        report: ResolvedReportDefinition,
        *,
        overwrite: bool = False,
        language: AppLanguage | str | None = None,
    ) -> Path:
        dataset = self._dataset_for_report_document(report)
        return export_report_html(
            dataset,
            target,
            report,
            overwrite=overwrite,
            language=language,
            document_control=self._document_control_for_report(report, language),
        )

    def _document_control_for_report(
        self, report: ResolvedReportDefinition, language: AppLanguage | str | None,
    ) -> ReportDocumentControl:
        export_language = AppLanguage(language or report.definition.language)
        template = None
        if report.definition.form_kind == "masterlog-template":
            template = self.session.project.masterlog_templates.get(report.definition.form_id or "")
            if template is None or report.definition.form_revision != f"version:{template.version}":
                raise ReportDefinitionError("Ревизия формы Masterlog изменилась; разрешите отчёт повторно")

        dataset = self._dataset_for_report_document(report)
        unit = (dataset.indexes[report.interval.index_id].unit or "").strip()
        interval = f"{report.interval.start} — {report.interval.end} {unit}".strip()
        return form_report_document_control(
            self.session, template, export_language, title=report.definition.name, interval=interval,
        )

    def _dataset_for_resolved_report(self, report: ResolvedReportDefinition) -> Dataset:
        dataset = self._require_current_dataset()
        if report.definition.dataset_id != dataset.dataset_id:
            raise ReportDefinitionError("Разрешённый отчёт относится к другому dataset")
        if report.interval.index_id != dataset.active_index_id:
            raise ReportDefinitionError(
                "Табличный экспорт поддерживает только активный индекс ReportDefinition"
            )
        return dataset

    def _dataset_for_report_document(self, report: ResolvedReportDefinition) -> Dataset:
        dataset = self._require_current_dataset()
        if report.definition.dataset_id != dataset.dataset_id:
            raise ReportDefinitionError("Разрешённый отчёт относится к другому dataset")
        if report.interval.index_id not in dataset.indexes:
            raise ReportDefinitionError("Индекс ReportDefinition отсутствует в dataset")
        return dataset

    def _numeric_interval_bounds(
        self, report: ResolvedReportDefinition
    ) -> tuple[float, float]:
        try:
            return float(report.interval.start), float(report.interval.end)
        except (TypeError, ValueError) as exc:
            raise ReportDefinitionError(
                "Табличный интервальный экспорт требует числовые границы"
            ) from exc

    def export_current_selection_text(
        self,
        target: Path,
        curve_ids: list[str],
        depth_top: float,
        depth_bottom: float,
        *,
        delimiter: str = ",",
        overwrite: bool = False,
        language: AppLanguage | str | None = None,
    ) -> Path:
        dataset = self._require_current_dataset()
        return export_selection_text(
            dataset,
            target,
            curve_ids,
            depth_top,
            depth_bottom,
            delimiter=delimiter,
            overwrite=overwrite,
            language=language,
        )

    def export_current_selection_excel(
        self,
        target: Path,
        curve_ids: list[str],
        depth_top: float,
        depth_bottom: float,
        *,
        overwrite: bool = False,
        language: AppLanguage | str = AppLanguage.RU,
    ) -> Path:
        dataset = self._require_current_dataset()
        return export_selection_excel(
            dataset,
            target,
            curve_ids,
            depth_top,
            depth_bottom,
            overwrite=overwrite,
            language=language,
        )

    def export_current_json(self, target: Path, *, overwrite: bool = False) -> Path:
        return export_dataset_json(self._require_current_dataset(), target, overwrite=overwrite)

    def export_current_parquet(self, target: Path, *, overwrite: bool = False) -> Path:
        return export_dataset_parquet(self._require_current_dataset(), target, overwrite=overwrite)

    def _require_current_dataset(self) -> Dataset:
        dataset = self.session.current_dataset
        if dataset is None:
            raise RuntimeError("Сначала выберите набор данных")
        return dataset
