from __future__ import annotations

from geoworkbench.printing.hydrocarbon_interpretation_curve_selection import chart_panel_render_options

from dataclasses import replace
from functools import partial
import logging
from pathlib import Path
import tempfile
from typing import Callable

import pymupdf as fitz
import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtGui import QPageLayout
from PySide6.QtPrintSupport import QAbstractPrintDialog, QPrintDialog, QPrinter
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QProgressDialog,
    QWidget,
    QVBoxLayout,
    QFormLayout,
    QComboBox,
    QDoubleSpinBox,
    QPushButton,
    QLabel,
)

from geoworkbench.domain.depth_interval import DepthInterval, DepthIntervalError
from geoworkbench.domain.models import IndexRole
from geoworkbench.project.report_annotation_controller import ReportAnnotationController
from geoworkbench.ui.interpretation_gas_value_flag_dialog import ReportGasValueFlagDialog
from geoworkbench.services.localization import AppLanguage
from geoworkbench.services.interpretation_geology_interval_evidence import (
    GasGeologyIntervalEvidence,
)
from geoworkbench.services.interpretation_gis_evidence_handoff import verified_gis_geology_handoff
from geoworkbench.services.report_output_transaction import (
    ReportOutputTransactionResult,
)
from geoworkbench.services.report_preview_marks import PreviewMark
from geoworkbench.services.edit_history import CommandHistory
from geoworkbench.project.interpretation_calculation_controller import (
    InterpretationCalculationController,
)

from geoworkbench.data.hydrocarbon_interpretation_export import (
    HydrocarbonInterpretationExportError,
)
from geoworkbench.printing.gas_mixture_ramp_report import GasMixtureRampReport
from geoworkbench.printing.hydrocarbon_interpretation_chart_front import (
    hydrocarbon_interpretation_html_with_front_chart,
)
from geoworkbench.printing.hydrocarbon_interpretation_report import (
    HydrocarbonInterpretationPdfError,
    export_hydrocarbon_interpretation_pdf,
    export_hydrocarbon_interpretation_pdf_with_passport,
)
from geoworkbench.printing.hydrocarbon_interpretation_geology import (
    interpretation_geology_snapshot,
)
from geoworkbench.printing.hydrocarbon_interpretation_geology_settings import (
    DEFAULT_INTERPRETATION_GEOLOGY_TRACK_SETTINGS,
    InterpretationGeologyTrackSettings,
    geology_track_settings_from_composition,
)
from geoworkbench.printing.hydrocarbon_interpretation_report_identity import (
    InterpretationReportIdentity,
    default_interpretation_report_identity,
    identity_with_report_header_fields,
    report_header_fields_from_identity,
)
from geoworkbench.domain.report_composition import (
    DEFAULT_INTERPRETATION_REPORT_COMPOSITION,
    InterpretationReportComposition,
    ensure_report_composition_id,
    report_header_fields,
    with_report_header_fields,
)
from geoworkbench.printing.hydrocarbon_interpretation_report_range import (
    ReportDepthRangeError,
    resolve_report_depth_range,
)
from geoworkbench.printing.hydrocarbon_interpretation_system_print import (
    configure_interpretation_printer,
    print_pdf_page_selection,
    selected_report_pages,
)
from geoworkbench.printing.hydrocarbon_report_print_i18n import (
    hydrocarbon_report_print_labels,
)
from geoworkbench.services.hydrocarbon_interpretation import (
    HydrocarbonInterpretationReport,
)
from geoworkbench.ui.interpretation_print_layout_dialog import (
    InterpretationPrintLayoutDialog,
    InterpretationPrintOrder,
)
from geoworkbench.ui.interpretation_report_details_dialog import (
    InterpretationReportDetailsDialog,
)
from geoworkbench.ui.interpretation_report_annotation_dialog import (
    InterpretationReportAnnotationDialog,
)
from geoworkbench.ui.interpretation_full_report_preview import FullReportPreviewDialog
from geoworkbench.printing.report_preview_overlays import write_annotated_preview_pdf
from geoworkbench.services.report_preview_marks import PreviewOverlay
from geoworkbench.ui.interpretation_report_workspace_expert import (
    InterpretationReportWorkspace as _ExpertInterpretationReportWorkspace,
)


LOGGER = logging.getLogger(__name__)


class InterpretationReportWorkspace(_ExpertInterpretationReportWorkspace):
    """Final compatibility layer for the chart-enabled interpretation workspace."""

    def _retranslate_expert_controls(self) -> None:
        super()._retranslate_expert_controls()
        self.calculate_normalized_gas_button.setText(
            self._text(
                "Рассчитать локальный нормализованный газ",
                "Жергілікті нормаланған газды есептеу",
                "Calculate local normalized gas",
            )
        )
        self.show_normalized_gas_button.setText(
            self._text(
                "Показать кривые нормализованного газа на планшете",
                "Нормаланған газ қисықтарын планшетте көрсету",
                "Show normalized-gas curves on tablet",
            )
        )
        self.xlsx_button.setText(
            self._text(
                "Excel — сводная интерпретация (.xlsx)",
                "Excel — жиынтық интерпретация (.xlsx)",
                "Excel — consolidated interpretation (.xlsx)",
            )
        )
        self.xlsx_button.setToolTip(
            self._text(
                "Создаёт один основной лист с УВ-интервалами и абсолютными компонентами "
                "газа C1, C2, C3, iC4, nC4, iC5, nC5. Для каждой кривой приводятся "
                "минимум, среднее и максимум. Исходные данные сохраняются на скрытом листе.",
                "Көмірсутек аралықтары және C1, C2, C3, iC4, nC4, iC5, nC5 абсолюттік газ "
                "компоненттері бар негізгі парақ жасайды. Әр қисық үшін ең аз, орташа және "
                "ең көп мән беріледі. Бастапқы деректер жасырын парақта сақталады.",
                "Creates one main sheet with hydrocarbon intervals and absolute C1, C2, C3, "
                "iC4, nC4, iC5, and nC5 gas components. Each curve includes minimum, mean, "
                "and maximum values. Source data remain on a hidden audit sheet.",
            )
        )

    def __init__(
        self,
        controller: InterpretationCalculationController,
        parent: QWidget | None = None,
        *,
        language: AppLanguage = AppLanguage.RU,
    ) -> None:
        super().__init__(controller, parent, language=language)
        self.depth_interval_panel = QWidget(self)
        self.depth_interval_panel.setObjectName("interpretation-depth-interval")
        form = QFormLayout(self.depth_interval_panel)
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self.depth_interval_mode = QComboBox()
        self.depth_interval_mode.addItems(["", ""])
        self.depth_interval_top = QDoubleSpinBox()
        self.depth_interval_bottom = QDoubleSpinBox()
        self.depth_interval_mode.setObjectName("analysis-depth-mode")
        self.depth_interval_top.setObjectName("analysis-depth-top")
        self.depth_interval_bottom.setObjectName("analysis-depth-bottom")
        for spin in (self.depth_interval_top, self.depth_interval_bottom):
            spin.setDecimals(6)
            spin.setRange(-1.0e12, 1.0e12)
        self.depth_interval_apply = QPushButton()
        self.depth_interval_apply.setObjectName("apply-analysis-depth-interval")
        self.depth_interval_note = QLabel()
        self.depth_interval_note.setWordWrap(True)
        self.depth_interval_mode_label = QLabel()
        self.depth_interval_top_label = QLabel()
        self.depth_interval_bottom_label = QLabel()
        form.addRow(self.depth_interval_mode_label, self.depth_interval_mode)
        form.addRow(self.depth_interval_top_label, self.depth_interval_top)
        form.addRow(self.depth_interval_bottom_label, self.depth_interval_bottom)
        form.addRow(self.depth_interval_apply)
        form.addRow(self.depth_interval_note)
        root = self.layout()
        if not isinstance(root, QVBoxLayout):
            raise RuntimeError("Не найден layout отчёта интерпретации")
        root.addWidget(self.depth_interval_panel)
        self.report_annotations_button = QPushButton(self)
        self.report_annotations_button.setObjectName("edit-report-annotations")
        root.addWidget(self.report_annotations_button)
        self.full_report_preview_button = QPushButton(self)
        self.full_report_preview_button.setObjectName("open-full-report-preview")
        root.addWidget(self.full_report_preview_button)
        self._report_annotation_history = CommandHistory(max_commands=100)
        self._depth_interval_dataset_key: tuple[object, ...] | None = None
        self._depth_interval_endpoints: tuple[tuple[float, float], tuple[float, float]] | None = None
        self._preview_geology_report_key: tuple[object, ...] | None = None
        self._preview_depth_range: DepthInterval | None = None
        self.depth_interval_apply.clicked.connect(self._apply_depth_interval)
        self.depth_interval_mode.currentIndexChanged.connect(self._update_depth_interval_controls)
        self.report_annotations_button.clicked.connect(self._edit_report_annotations)
        self.full_report_preview_button.clicked.connect(self._open_full_report_preview)
        self.refresh()

    def refresh(self) -> None:
        if hasattr(self, "depth_interval_panel"):
            self._sync_depth_interval_dataset()
            self._retranslate_depth_interval()
            self._update_depth_interval_controls()
        if hasattr(self, "report_annotations_button"):
            self._retranslate_report_annotations()
        super().refresh()
        if hasattr(self, "full_report_preview_button"):
            self._retranslate_full_report_preview()

    def set_language(self, language: AppLanguage) -> None:
        super().set_language(language)
        if hasattr(self, "depth_interval_panel"):
            self._retranslate_depth_interval()
        if hasattr(self, "report_annotations_button"):
            self._retranslate_report_annotations()
        if hasattr(self, "full_report_preview_button"):
            self._retranslate_full_report_preview()

    def _sync_depth_interval_dataset(self) -> None:
        session = self.controller.session
        dataset = session.current_dataset
        key = (
            None
            if dataset is None
            else (session.current_well_id, dataset.dataset_id, dataset.active_index_id, id(dataset))
        )
        if key == self._depth_interval_dataset_key:
            return
        self._depth_interval_dataset_key = key
        self._preview_geology_report_key = None
        self.controller.depth_interval = None
        self.depth_interval_mode.setCurrentIndex(0)
        self._preview_depth_range = None
        self._depth_interval_endpoints = None
        if dataset is not None and dataset.active_index.role is IndexRole.DEPTH:
            finite = dataset.depth[np.isfinite(dataset.depth)]
            if finite.size:
                top, bottom = float(finite.min()), float(finite.max())
                self.depth_interval_top.setValue(top)
                self.depth_interval_bottom.setValue(bottom)
                # Keep exact LAS endpoints behind their rounded control values.
                # Both outward rounding and inward rounding must retain the
                # first and last measurements of an unchanged full interval.
                self._depth_interval_endpoints = (
                    (self.depth_interval_top.value(), top),
                    (self.depth_interval_bottom.value(), bottom),
                )
                for spin in (self.depth_interval_top, self.depth_interval_bottom):
                    spin.setSuffix(f" {dataset.active_index.unit or ''}")

    def _retranslate_depth_interval(self) -> None:
        self.depth_interval_mode_label.setText(
            self._text("Область расчёта", "Есептеу аумағы", "Analysis scope")
        )
        self.depth_interval_mode.setItemText(
            0, self._text("Вся скважина", "Бүкіл ұңғыма", "Whole well")
        )
        self.depth_interval_mode.setItemText(
            1, self._text("Интервал глубин", "Тереңдік аралығы", "Depth interval")
        )
        self.depth_interval_top_label.setText(self._text("Кровля", "Жоғарғы шекара", "Top depth"))
        self.depth_interval_bottom_label.setText(
            self._text("Подошва", "Төменгі шекара", "Bottom depth")
        )
        self.depth_interval_apply.setText(
            self._text("Применить интервал", "Аралықты қолдану", "Apply interval")
        )
        interval = self.controller.depth_interval
        value = (
            interval.formatted() if interval is not None else self.depth_interval_mode.itemText(0)
        )
        self.depth_interval_note.setText(
            self._text(
                f"Применено: {value}. Расчёты, фон, интерпретация, графики, литология и ЛБА используют эту область.",
                f"Қолданылды: {value}. Есептеу, фон, интерпретация, графиктер, литология және ЛБА осы аумақты қолданады.",
                f"Applied: {value}. Calculations, background, interpretation, charts, lithology and LBA use this scope.",
            )
        )

    def _can_edit_report_annotations(self) -> bool:
        return self.controller.session.current_dataset is not None and not self._is_mixture_mode()

    def _retranslate_report_annotations(self) -> None:
        self.report_annotations_button.setEnabled(self._can_edit_report_annotations())
        count = len(self._report_composition().annotations)
        self.report_annotations_button.setText(
            self._text(
                f"Аннотации итогового отчёта… ({count})",
                f"Қорытынды есеп аннотациялары… ({count})",
                f"Final report annotations… ({count})",
            )
        )

    def _retranslate_full_report_preview(self) -> None:
        self.full_report_preview_button.setEnabled(self._can_edit_report_annotations())
        self.full_report_preview_button.setText(
            self._text(
                "Полный предпросмотр и редактор PDF…",
                "PDF толық қарау және өңдеу…",
                "Full PDF preview and editing…",
            )
        )

    def _update_depth_interval_controls(self) -> None:
        dataset = self.controller.session.current_dataset
        enabled = (
            dataset is not None
            and dataset.active_index.role is IndexRole.DEPTH
            and not self._is_mixture_mode()
        )
        self.depth_interval_panel.setEnabled(enabled)
        selected = self.depth_interval_mode.currentIndex() == 1
        self.depth_interval_top.setEnabled(selected)
        self.depth_interval_bottom.setEnabled(selected)

    def _apply_depth_interval(self) -> None:
        dataset = self.controller.session.current_dataset
        if dataset is None:
            return
        try:
            interval = None
            if self.depth_interval_mode.currentIndex() == 1:
                top, bottom = self.depth_interval_top.value(), self.depth_interval_bottom.value()
                endpoints = self._depth_interval_endpoints
                if endpoints is not None:
                    if top == endpoints[0][0]:
                        top = endpoints[0][1]
                    if bottom == endpoints[1][0]:
                        bottom = endpoints[1][1]
                interval = DepthInterval(top, bottom)
                interval.row_mask(dataset)
        except DepthIntervalError as exc:
            self.depth_interval_note.setText(str(exc))
            return
        self.controller.depth_interval = interval
        self._preview_geology_report_key = None
        self.refresh()

    def _edit_report_annotations(self) -> None:
        if not self._can_edit_report_annotations():
            return
        dialog = InterpretationReportAnnotationDialog(
            self.controller.session,
            self,
            language=self.language,
            shared_history=self._report_annotation_history,
            on_changed=self._report_annotations_changed,
        )
        dialog.exec()
        self._report_annotations_changed()

    def _report_annotations_changed(self) -> None:
        self._preview_geology_report_key = None
        self._retranslate_report_annotations()
        self._apply_chart_preview()

    def _add_report_gas_value_flag(self) -> None:
        session = self.controller.session
        dataset = session.current_dataset
        if dataset is None or self.report is None or self._is_mixture_mode():
            return
        picker = ReportGasValueFlagDialog(dataset, self, language=self.language)
        if picker.exec() != QDialog.DialogCode.Accepted:
            return
        sample = picker.selected_sample()
        if sample is None or session.current_dataset is not dataset:
            return
        ReportAnnotationController(
            session, shared_history=self._report_annotation_history,
        ).add(
            kind="callout",
            anchor="depth",
            text=sample.caption,
            depth=sample.depth,
            # A gas component not shown as a curve in the standard report must
            # not be silently attached to a different plotted channel.
            track_key=None,
            x_fraction=0.5,
            offset_x=14.0,
            offset_y=-22.0,
            width=150.0,
            height=56.0,
        )
        self._report_annotations_changed()

    def _open_full_report_preview(self) -> None:
        """Proof every final PDF page and edit report-owned notes before output."""
        report = self.report
        dataset = self.controller.session.current_dataset
        if report is None or dataset is None or self._is_mixture_mode():
            return
        language = self._report_output_language()
        defaults = default_interpretation_report_identity(
            report, language, interval=self._report_interval(report),
        )
        identity = identity_with_report_header_fields(
            defaults,
            report_header_fields(
                self._report_composition(), language.value, report.report_profile,
            ),
        )
        well_id = self.controller.session.current_well_id

        def render_pdf(target: Path) -> None:
            # Never silently export another well or a replacement dataset.
            session = self.controller.session
            if session.current_dataset is not dataset or session.current_well_id != well_id:
                raise RuntimeError("Report source changed during full PDF preview")
            composition = self._report_composition()
            render_identity = self._identity_with_narrative_visibility(
                identity, composition,
            )
            geology = interpretation_geology_snapshot(session)
            export_hydrocarbon_interpretation_pdf_with_passport(
                session,
                report,
                target,
                language=language,
                include_chart=True,
                orientation=(
                    QPageLayout.Orientation.Landscape
                    if composition.orientation.value == "landscape"
                    else QPageLayout.Orientation.Portrait
                ),
                identity=render_identity,
                geology=geology,
                geology_track_settings=geology_track_settings_from_composition(composition),
                legend_mode=composition.legend_mode,
                geology_legend_pages=composition.geology_legend_pages,
                layout_profile=composition.layout_profile,
                annotations=composition.annotations,
                target_depth_per_page=composition.target_depth_per_page,
                **chart_panel_render_options(composition.chart_panels),
                overwrite=True,
            )

        def save_preview_marks(marks: tuple[PreviewMark, ...]) -> None:
            # A detached dialog must never write into the next well or dataset.
            session = self.controller.session
            if session.current_dataset is not dataset or session.current_well_id != well_id:
                raise RuntimeError("Report source changed during preview mark editing")
            self._store_report_composition(
                replace(self._report_composition(), preview_marks=marks),
            )

        with tempfile.TemporaryDirectory(prefix="geolog-full-report-proof-") as folder:
            preview_path = Path(folder) / "report-proof.pdf"
            try:
                render_pdf(preview_path)
                dialog = FullReportPreviewDialog(
                    preview_path,
                    parent=self,
                    language=self.language,
                    refresh_document=lambda: render_pdf(preview_path),
                    edit_annotations=self._edit_report_annotations,
                    export_document=render_pdf,
                    add_gas_value_flag=self._add_report_gas_value_flag,
                    initial_marks=self._report_composition().preview_marks,
                    on_marks_changed=save_preview_marks,
                )
            except (OSError, RuntimeError, ValueError) as exc:
                self._show_export_error(exc)
                return
            dialog.exec()

    def _open_tablet(self) -> None:
        super()._open_tablet()
        interval = self.controller.depth_interval
        tablet = getattr(self.window(), "tablet_view", None)
        set_depth = getattr(tablet, "set_visible_depth", None)
        if interval is not None and callable(set_depth):
            set_depth(interval.top_depth, interval.bottom_depth)

    def _apply_chart_preview(self) -> None:
        dataset = self.controller.session.current_dataset
        report = self.report
        if report is None or dataset is None or self._is_mixture_mode():
            return
        geology = interpretation_geology_snapshot(self.controller.session)
        composition = self._report_composition()
        key = self._preview_report_key(report)
        if getattr(self, "_preview_geology_report_key", None) == key:
            geology_track_settings = getattr(
                self,
                "_preview_geology_track_settings",
                DEFAULT_INTERPRETATION_GEOLOGY_TRACK_SETTINGS,
            )
            depth_range = getattr(self, "_preview_depth_range", None)
        else:
            geology_track_settings = geology_track_settings_from_composition(composition)
            depth_range = None
        depth_range = getattr(report, "analysis_depth_interval", None) or depth_range
        persisted_header = report_header_fields(
            composition,
            self._report_output_language().value,
            report.report_profile,
        )
        preview_identity = (
            identity_with_report_header_fields(
                default_interpretation_report_identity(
                    report,
                    self._report_output_language(),
                    interval=self._report_interval(report),
                ),
                persisted_header,
            )
            if persisted_header is not None
            else None
        )
        if preview_identity is not None:
            preview_identity = self._identity_with_narrative_visibility(
                preview_identity,
                composition,
            )
        self.preview.setHtml(
            hydrocarbon_interpretation_html_with_front_chart(
                report,
                dataset,
                self._report_output_language(),
                geology=geology,
                geology_track_settings=geology_track_settings,
                depth_range=depth_range,
                legend_mode=composition.legend_mode,
                layout_profile=composition.layout_profile,
                identity=preview_identity,
                annotations=composition.annotations,
                **chart_panel_render_options(composition.chart_panels),
            )
        )

    @staticmethod
    def _identity_with_narrative_visibility(
        identity: InterpretationReportIdentity,
        composition: InterpretationReportComposition,
    ) -> InterpretationReportIdentity:
        return replace(
            identity,
            summary=identity.summary if composition.show_summary else "",
            conclusion=identity.conclusion if composition.show_conclusion else "",
        )

    def _report_composition(self) -> InterpretationReportComposition:
        dataset = self.controller.session.current_dataset
        if dataset is None:
            return DEFAULT_INTERPRETATION_REPORT_COMPOSITION
        return self.controller.session.report_compositions.get(
            dataset.dataset_id,
            DEFAULT_INTERPRETATION_REPORT_COMPOSITION,
        )

    def _store_report_composition(
        self,
        composition: InterpretationReportComposition,
    ) -> None:
        dataset = self.controller.session.current_dataset
        if dataset is None:
            return
        composition = ensure_report_composition_id(composition, dataset.dataset_id)
        current = self.controller.session.report_compositions.get(dataset.dataset_id)
        if current == composition:
            return
        self.controller.session.report_compositions[dataset.dataset_id] = composition
        self.controller.session.dirty = True
        self._preview_geology_report_key = None

    @staticmethod
    def _preview_report_key(
        report: HydrocarbonInterpretationReport,
    ) -> tuple[object, ...]:
        return (
            report.project_name,
            report.well_name,
            report.dataset_id,
            report.report_profile,
            getattr(report, "analysis_depth_interval", None),
        )

    def _sync_preview_geology_composition(
        self,
        report: HydrocarbonInterpretationReport,
        identity: InterpretationReportIdentity,
        settings: InterpretationGeologyTrackSettings,
    ) -> bool:
        dataset = self.controller.session.current_dataset
        if dataset is None:
            return False
        try:
            depth_range = report.analysis_depth_interval or resolve_report_depth_range(
                identity.interval,
                dataset,
                language=self._report_output_language(),
            )
        except ReportDepthRangeError as exc:
            self._show_export_error(exc)
            return False
        self._preview_geology_report_key = self._preview_report_key(report)
        self._preview_geology_track_settings = settings
        self._preview_depth_range = depth_range
        self._apply_chart_preview()
        return True

    def _export_pdf(self) -> None:
        report = self._require_any_report()
        if report is None:
            return
        if isinstance(report, GasMixtureRampReport):
            super()._export_pdf()
            return
        dataset = self.controller.session.current_dataset
        if dataset is None:
            return
        original_well_id = self.controller.session.current_well_id
        original_active_report = self.report
        # Capture operator consent before any dialogs can dispatch Qt events.
        confirmed_geology = self._geology_pdf_evidence
        confirmed_field_selection = self._geology_pdf_field_selection
        confirmed_gis = self._gis_pdf_selection
        geology = interpretation_geology_snapshot(self.controller.session)

        identity = self._select_report_identity(report)
        if identity is None:
            return
        layout_dialog = InterpretationPrintLayoutDialog(
            self,
            language=self.language,
            include_order=False,
            initial=self._report_composition(),
            report_profile=report.report_profile,
        )
        if layout_dialog.exec() != QDialog.DialogCode.Accepted:
            return
        layout = layout_dialog.selected_layout()
        composition = with_report_header_fields(
            layout_dialog.selected_composition(),
            self._report_output_language().value,
            report_header_fields_from_identity(identity, report.report_profile),
        )
        self._store_report_composition(composition)
        render_identity = self._identity_with_narrative_visibility(
            identity,
            composition,
        )
        if not self._sync_preview_geology_composition(
            report,
            identity,
            layout.geology_tracks,
        ):
            return
        try:
            selection = self._choose_signed_target(".pdf", "PDF (*.pdf)")
            if selection is None:
                return
            target, consent = selection
            with self._report_export_progress(
                self._text(
                    "Формируется PDF-отчёт с графиками…",
                    "Графиктері бар PDF есебі құрылуда…",
                    "Building PDF report with charts…",
                )
            ):
                # File/identity/layout dialogs and progress startup can dispatch
                # queued Qt changes. Never render an old report for a new well.
                if (
                    self.controller.session.current_dataset is not dataset
                    or self.controller.session.current_well_id != original_well_id
                    or self.report is not original_active_report
                ):
                    self._clear_method_comparison()
                    raise HydrocarbonInterpretationPdfError(
                        "PDF report source changed during export preparation"
                    )
                comparisons = self._method_comparisons_for_export(report)
                selected_geology: tuple[GasGeologyIntervalEvidence, ...] = ()
                if confirmed_geology:
                    try:
                        selected_geology = self._geology_evidence_for_export(report)
                    except ValueError as exc:
                        raise HydrocarbonInterpretationPdfError(
                            "Operator-confirmed geology changed during PDF preparation"
                        ) from exc
                    if selected_geology != confirmed_geology:
                        raise HydrocarbonInterpretationPdfError(
                            "Operator-confirmed geology was revoked during PDF preparation"
                        )
                # The default path passes no new kwargs; selected geology only
                # travels after the operator explicitly pressed Include in PDF.
                pdf_exporter: Callable[..., ReportOutputTransactionResult]
                if comparisons and selected_geology:
                    pdf_exporter = partial(
                        export_hydrocarbon_interpretation_pdf_with_passport,
                        method_comparisons=comparisons,
                        geology_evidence=selected_geology,
                    )
                elif comparisons:
                    pdf_exporter = partial(
                        export_hydrocarbon_interpretation_pdf_with_passport,
                        method_comparisons=comparisons,
                    )
                elif selected_geology:
                    pdf_exporter = partial(
                        export_hydrocarbon_interpretation_pdf_with_passport,
                        geology_evidence=selected_geology,
                    )
                else:
                    pdf_exporter = export_hydrocarbon_interpretation_pdf_with_passport
                if confirmed_field_selection is not None:
                    if selected_geology:
                        raise HydrocarbonInterpretationPdfError(
                            "PDF field and observation approvals must be separate"
                        )
                    try:
                        approved_fields, field_source_key = (
                            self._confirmed_geology_field_pdf_for_handoff(
                                report, confirmed_field_selection,
                            )
                        )
                    except ValueError as exc:
                        raise HydrocarbonInterpretationPdfError(
                            "Operator-confirmed PDF measured fields changed during preparation"
                        ) from exc
                    pdf_exporter = partial(
                        pdf_exporter,
                        geology_field_selection=approved_fields,
                        geology_source_key=field_source_key,
                    )
                if confirmed_gis is not None:
                    if selected_geology or confirmed_field_selection is not None:
                        raise HydrocarbonInterpretationPdfError(
                            "Combined PDF GIS and separate geology approvals must not be mixed"
                        )
                    gis_source_key = self._method_comparison_source_key(report)
                    if (
                        self._gis_pdf_selection is not confirmed_gis
                        or gis_source_key is None or gis_source_key != confirmed_gis.source_key
                    ):
                        raise HydrocarbonInterpretationPdfError(
                            "Confirmed PDF GIS evidence was revoked during preparation"
                        )

                    def current_gis_report() -> HydrocarbonInterpretationReport:
                        if (
                            self._gis_pdf_selection is not confirmed_gis
                            or self._method_comparison_source_key(report) != gis_source_key
                            or self.controller.session.current_dataset is not dataset
                        ):
                            raise ValueError("Confirmed PDF GIS source or approval changed")
                        return self._build_current_gis_gas_report()

                    pdf_exporter = partial(
                        pdf_exporter, gis_selection=confirmed_gis,
                        gis_source_key=gis_source_key, current_gis_report=current_gis_report,
                    )
                export_result = pdf_exporter(
                    self.controller.session,
                    report,
                    target,
                    language=self._report_output_language(),
                    include_chart=True,
                    orientation=layout.orientation,
                    identity=render_identity,
                    geology=geology,
                    geology_track_settings=layout.geology_tracks,
                    legend_mode=layout.legend_mode,
                    geology_legend_pages=layout.geology_legend_pages,
                    layout_profile=layout.layout_profile,
                    annotations=composition.annotations,
                    include_preview_marks=True,
                    target_depth_per_page=layout.target_depth_per_page,
                    **chart_panel_render_options(composition.chart_panels),
                    overwrite=bool(consent.existing_paths), consent=consent,
                )
                exported = export_result.primary_path
        except (OSError, FileExistsError, HydrocarbonInterpretationPdfError) as exc:
            if confirmed_gis is not None:
                self._clear_geology_evidence()
            self._show_export_error(exc)
            return
        self._show_export_success(exported)

    def _print_report(self) -> None:
        report = self._require_any_report()
        if report is None:
            return
        if isinstance(report, GasMixtureRampReport):
            super()._print_report()
            return
        dataset = self.controller.session.current_dataset
        if dataset is None:
            return
        original_well_id = self.controller.session.current_well_id
        original_active_report = self.report
        confirmed_geology = self._geology_print_evidence
        confirmed_field_selection = self._geology_print_field_selection
        confirmed_gis = self._gis_print_selection
        output_language = self._report_output_language()
        geology = interpretation_geology_snapshot(self.controller.session)

        def verify_print_gis():
            if confirmed_gis is None:
                return None
            try:
                source_key = self._method_comparison_source_key(report)
                if (
                    confirmed_geology or confirmed_field_selection is not None
                    or self._gis_print_selection is not confirmed_gis
                    or source_key is None or source_key != confirmed_gis.source_key
                    or self.controller.session.current_dataset is not dataset
                    or self.controller.session.current_well_id != original_well_id
                    or self.report is not original_active_report
                    or self._report_output_language() != output_language
                ):
                    raise ValueError("Confirmed print GIS source or approval changed")
                return verified_gis_geology_handoff(
                    self.controller.session, report, self._build_current_gis_gas_report(),
                    confirmed_gis, source_key=source_key, target="print",
                )
            except (ValueError, RuntimeError, TypeError, OverflowError) as exc:
                self._clear_geology_evidence()
                raise ValueError("Confirmed print GIS evidence changed") from exc

        def verify_print_geology() -> None:
            verify_print_gis()
            if confirmed_geology:
                selected = self._geology_evidence_for_export(report, output="print")
                if selected != confirmed_geology:
                    raise ValueError("Confirmed geology was revoked during print preparation")
            if confirmed_field_selection is not None:
                self._confirmed_geology_field_print_for_handoff(
                    report, confirmed_field_selection,
                )

        identity = self._select_report_identity(report)
        if identity is None:
            return
        layout_dialog = InterpretationPrintLayoutDialog(
            self,
            language=self.language,
            initial=self._report_composition(),
            report_profile=report.report_profile,
        )
        if layout_dialog.exec() != QDialog.DialogCode.Accepted:
            return
        if (
            self.controller.session.current_dataset is not dataset
            or self.controller.session.current_well_id != original_well_id
            or self.report is not original_active_report
            or report.dataset_id != dataset.dataset_id
        ):
            self._clear_geology_evidence()
            self._show_export_error(
                RuntimeError("Report source changed during system print preparation"),
            )
            return
        layout = layout_dialog.selected_layout()
        composition = with_report_header_fields(
            layout_dialog.selected_composition(),
            self._report_output_language().value,
            report_header_fields_from_identity(identity, report.report_profile),
        )
        self._store_report_composition(composition)
        render_identity = self._identity_with_narrative_visibility(
            identity,
            composition,
        )
        if not self._sync_preview_geology_composition(
            report,
            identity,
            layout.geology_tracks,
        ):
            return

        with tempfile.TemporaryDirectory(prefix="geolog-interpretation-print-") as folder:
            prepared_pdf = Path(folder) / "interpretation-report.pdf"
            try:
                session = self.controller.session
                if (
                    session.current_dataset is not dataset
                    or session.current_well_id != original_well_id
                    or self.report is not original_active_report
                    or report.dataset_id != dataset.dataset_id
                ):
                    self._clear_geology_evidence()
                    raise RuntimeError(
                        "Report source changed during system print preparation"
                    )
                # Only the verified operator-selected comparison can enter the
                # temporary document that is subsequently sent to the printer.
                # Keep the legacy renderer invocation unchanged otherwise.
                comparisons = self._method_comparisons_for_export(report)
                verify_print_geology()
                print_pdf_exporter: Callable[..., Path] = (
                    partial(
                        export_hydrocarbon_interpretation_pdf,
                        method_comparisons=comparisons,
                    )
                    if comparisons else export_hydrocarbon_interpretation_pdf
                )
                if confirmed_geology:
                    print_pdf_exporter = partial(print_pdf_exporter, geology_evidence=confirmed_geology)
                if confirmed_field_selection is not None:
                    if confirmed_geology:
                        raise ValueError("Separate print field and observation approvals required")
                    print_pdf_exporter = partial(
                        print_pdf_exporter,
                        geology_evidence=confirmed_field_selection.evidence,
                        geology_fields=confirmed_field_selection.fields,
                    )
                combined = verify_print_gis()
                if combined is not None:
                    print_pdf_exporter = partial(
                        print_pdf_exporter, geology_evidence=(combined.geology,),
                        gis_evidence=combined,
                    )
                print_pdf_exporter(
                    report,
                    prepared_pdf,
                    language=self._report_output_language(),
                    dataset=dataset,
                    include_chart=True,
                    orientation=layout.orientation,
                    identity=render_identity,
                    geology=geology,
                    geology_track_settings=layout.geology_tracks,
                    legend_mode=layout.legend_mode,
                    geology_legend_pages=layout.geology_legend_pages,
                    layout_profile=layout.layout_profile,
                    annotations=composition.annotations,
                    target_depth_per_page=layout.target_depth_per_page,
                    **chart_panel_render_options(composition.chart_panels),
                    overwrite=True,
                )
                # Rendering Qt pages may deliver queued edits. Never spool a
                # measured field that changed after preparing the temporary PDF.
                verify_print_geology()
                if composition.preview_marks:
                    marked_pdf = Path(folder) / "interpretation-report-marked.pdf"
                    # Only the selected dataset's composition is permitted;
                    # its source PDF is never edited in place. Stamp before
                    # any pages are submitted to the Windows print spooler.
                    write_annotated_preview_pdf(
                        prepared_pdf, marked_pdf, PreviewOverlay(composition.preview_marks),
                    )
                    prepared_pdf = marked_pdf
                with fitz.open(prepared_pdf) as document:
                    total_pages = document.page_count
            except (OSError, HydrocarbonInterpretationPdfError, RuntimeError, ValueError) as exc:
                self._show_export_error(exc)
                return
            if total_pages < 1:
                self._show_export_error(
                    RuntimeError(
                        hydrocarbon_report_print_labels(self.language).print_report_no_pages
                    )
                )
                return

            printer = QPrinter(QPrinter.PrinterMode.HighResolution)
            configure_interpretation_printer(printer, layout.orientation)
            printer.setDocName(identity.report_title)
            dialog = QPrintDialog(printer, self)
            dialog.setWindowTitle(identity.report_title)
            dialog.setOption(
                QAbstractPrintDialog.PrintDialogOption.PrintPageRange,
                True,
            )
            dialog.setOption(
                QAbstractPrintDialog.PrintDialogOption.PrintSelection,
                False,
            )
            dialog.setOption(
                QAbstractPrintDialog.PrintDialogOption.PrintCurrentPage,
                False,
            )
            dialog.setMinMax(1, total_pages)
            dialog.setFromTo(1, total_pages)
            dialog.setPrintRange(QAbstractPrintDialog.PrintRange.AllPages)
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return

            # A native driver dialog may pump events after the temporary PDF
            # was rendered. Never spool another well's or an invalidated
            # comparison snapshot, even if the file was internally valid.
            if (
                self.controller.session.current_dataset is not dataset
                or self.controller.session.current_well_id != original_well_id
                or self.report is not original_active_report
                or (comparisons and self._method_comparisons_for_export(report) != comparisons)
            ):
                self._clear_method_comparison()
                self._clear_geology_evidence()
                self._show_export_error(
                    RuntimeError("Report source changed before system print spooling"),
                )
                return

            try:
                verify_print_geology()
            except ValueError as exc:
                self._show_export_error(exc)
                return

            range_selected = (
                dialog.printRange() == QAbstractPrintDialog.PrintRange.PageRange
                or printer.printRange() == QPrinter.PrintRange.PageRange
            )
            print_range = (
                QAbstractPrintDialog.PrintRange.PageRange
                if range_selected
                else QAbstractPrintDialog.PrintRange.AllPages
            )
            from_page = dialog.fromPage() or printer.fromPage()
            to_page = dialog.toPage() or printer.toPage()
            reverse = layout.order == InterpretationPrintOrder.LAST_TO_FIRST
            page_numbers = selected_report_pages(
                total_pages,
                print_range,
                from_page,
                to_page,
                reverse=reverse,
            )
            if not page_numbers:
                self._show_export_error(
                    RuntimeError(
                        hydrocarbon_report_print_labels(self.language).print_page_range_missing
                    )
                )
                return

            # Driver dialogs may change these values. Reapply the selected report
            # layout after acceptance so the prepared PDF and physical paper match.
            configure_interpretation_printer(printer, layout.orientation)
            LOGGER.info(
                "interpretation print start printer=%r orientation=%s range=%s-%s "
                "pages=%s order=%s copies=%s document=%r revision=%r well=%r",
                printer.printerName(),
                layout.orientation.name,
                page_numbers[0],
                page_numbers[-1],
                len(page_numbers),
                layout.order.value,
                printer.copyCount(),
                identity.document_number,
                identity.revision,
                identity.well_name,
            )

            progress = QProgressDialog(
                self._text(
                    "Подготовка страниц для принтера…",
                    "Принтерге арналған беттер дайындалуда…",
                    "Preparing pages for the printer…",
                ),
                self._text("Остановить", "Тоқтату", "Stop"),
                0,
                len(page_numbers),
                self,
            )
            progress.setWindowTitle(identity.report_title)
            progress.setWindowModality(Qt.WindowModality.WindowModal)
            progress.setMinimumDuration(0)
            progress.setValue(0)

            print_source_key = self._method_comparison_source_key(report)
            # Freeze one verified immutable observation set for the print job.
            # Full geology validation is bounded per job, not repeated per page.
            first_page_pending = True

            def cancel_requested() -> bool:
                nonlocal first_page_pending
                QApplication.processEvents()
                if confirmed_geology or confirmed_field_selection is not None or comparisons or confirmed_gis is not None:
                    if (
                        self._method_comparison_source_key(report) != print_source_key
                        or (confirmed_geology and self._geology_print_evidence != confirmed_geology)
                        or (
                            confirmed_field_selection is not None
                            and self._geology_print_field_selection is not confirmed_field_selection
                        )
                        or (comparisons and self._method_comparisons_for_export(report) != comparisons)
                    ):
                        self._clear_geology_evidence()
                        self._clear_method_comparison()
                        return True
                    if confirmed_gis is not None or confirmed_field_selection is not None or (confirmed_geology and first_page_pending):
                        try:
                            verify_print_geology()
                        except ValueError:
                            return True
                        first_page_pending = False
                return progress.wasCanceled()

            def update_progress(current: int, total: int, page_number: int) -> None:
                progress.setLabelText(
                    self._text(
                        f"Отправляется страница {page_number} ({current} из {total})…",
                        f"{page_number}-бет жіберілуде ({current}/{total})…",
                        f"Sending page {page_number} ({current} of {total})…",
                    )
                )
                progress.setValue(current)
                QApplication.processEvents()

            try:
                QApplication.processEvents()
                if (
                    self.controller.session.current_dataset is not dataset
                    or self.controller.session.current_well_id != original_well_id
                    or self.report is not original_active_report
                    or (comparisons and self._method_comparisons_for_export(report) != comparisons)
                ):
                    self._clear_geology_evidence()
                    self._clear_method_comparison()
                    raise ValueError("Report source changed before the first printed page")
                verify_print_geology()
                completed = print_pdf_page_selection(
                    prepared_pdf,
                    printer,
                    page_numbers,
                    language=self.language,
                    cancel_requested=cancel_requested,
                    progress=update_progress,
                )
            except (OSError, RuntimeError, ValueError) as exc:
                LOGGER.exception("interpretation print failed")
                self._show_export_error(exc)
                return
            finally:
                progress.close()

            if not completed:
                LOGGER.warning(
                    "interpretation print cancelled printer=%r state=%s",
                    printer.printerName(),
                    printer.printerState().name,
                )
                self.status.setText(
                    self._text(
                        "Печать остановлена. Уже переданные в Windows страницы "
                        "могут остаться в очереди принтера.",
                        "Басып шығару тоқтатылды. Windows жүйесіне жіберілген "
                        "беттер принтер кезегінде қалуы мүмкін.",
                        "Printing was stopped. Pages already sent to Windows may "
                        "remain in the printer queue.",
                    )
                )
                return

            LOGGER.info(
                "interpretation print completed printer=%r pages=%s state=%s",
                printer.printerName(),
                len(page_numbers),
                printer.printerState().name,
            )
            self.status.setText(
                self._text(
                    f"В очередь печати отправлено страниц: {len(page_numbers)}.",
                    f"Басып шығару кезегіне {len(page_numbers)} бет жіберілді.",
                    f"Pages sent to the print queue: {len(page_numbers)}.",
                )
            )

    def _select_report_identity(
        self,
        report: HydrocarbonInterpretationReport,
    ) -> InterpretationReportIdentity | None:
        dataset = self.controller.session.current_dataset
        if dataset is None:
            return None
        defaults = default_interpretation_report_identity(
            report,
            self._report_output_language(),
            interval=self._report_interval(report),
        )
        initial = identity_with_report_header_fields(
            defaults,
            report_header_fields(
                self._report_composition(),
                self._report_output_language().value,
                report.report_profile,
            ),
        )

        dialog = InterpretationReportDetailsDialog(
            defaults,
            self,
            language=self.language,
            initial=initial,
        )
        if hasattr(dialog, "interval"):
            dialog.interval.setReadOnly(True)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return None
        selected = replace(dialog.selected_identity(), interval=defaults.interval)
        if not selected.report_title:
            selected = replace(selected, report_title=defaults.report_title)
        return selected

    def _report_interval(self, report: HydrocarbonInterpretationReport) -> str:
        if report.analysis_depth_interval is not None:
            return report.analysis_depth_interval.formatted(report.depth_unit)
        dataset = self.controller.session.current_dataset
        if dataset is None:
            return ""
        depth = np.asarray(dataset.depth, dtype=np.float64)
        finite = depth[np.isfinite(depth)]
        if finite.size < 1:
            return ""
        low = float(np.nanmin(finite))
        high = float(np.nanmax(finite))
        unit = report.depth_unit.strip()
        suffix = f" {unit}" if unit else ""
        return f"{low:.2f}–{high:.2f}{suffix}"

    def _export_xlsx(self) -> None:
        report = self._require_report()
        if report is None:
            return
        dataset = self.controller.session.current_dataset
        if dataset is None:
            return
        original_well_id = self.controller.session.current_well_id
        original_active_report = self.report
        confirmed_geology = self._geology_excel_evidence
        confirmed_field_selection = self._geology_excel_field_selection
        confirmed_gis = self._gis_excel_selection
        target = self._choose_target(".xlsx", "Excel (*.xlsx)")
        if target is None:
            return
        try:
            from geoworkbench.data.hydrocarbon_interpretation_export_readable import (
                export_readable_hydrocarbon_interpretation_xlsx,
            )

            with self._report_export_progress(
                self._text(
                    "Формируется Excel-отчёт…",
                    "Excel есебі құрылуда…",
                    "Building Excel report…",
                )
            ):
                # Target selection and progress startup can deliver queued Qt
                # events. Never write an old report for a newly selected well.
                if (
                    self.report is not original_active_report
                    or self.controller.session.current_dataset is not dataset
                    or self.controller.session.current_well_id != original_well_id
                ):
                    self._clear_method_comparison()
                    self._clear_geology_evidence()
                    raise HydrocarbonInterpretationExportError(
                        "Excel report source changed during export preparation"
                    )
                # Capture one output language and matching passport only after
                # draining queued events. Never combine stale RU identity with
                # newly selected KK/EN report labels.
                output_language = self._report_output_language()
                composition = self._report_composition()
                header = report_header_fields(
                    composition, output_language.value, report.report_profile,
                )
                saved_identity = self._identity_with_narrative_visibility(
                    identity_with_report_header_fields(
                        default_interpretation_report_identity(
                            report, output_language, interval=self._report_interval(report),
                        ),
                        header,
                    ),
                    composition,
                )
                comparisons = self._method_comparisons_for_export(report)
                selected_geology: tuple[GasGeologyIntervalEvidence, ...] = ()

                def verify_geology() -> tuple[GasGeologyIntervalEvidence, ...]:
                    try:
                        selected = self._geology_evidence_for_export(report, output="excel")
                    except ValueError as exc:
                        raise HydrocarbonInterpretationExportError(
                            "Confirmed geology changed during Excel export"
                        ) from exc
                    if selected != confirmed_geology:
                        raise HydrocarbonInterpretationExportError(
                            "Confirmed geology was revoked during Excel export"
                        )
                    return selected

                if confirmed_geology:
                    selected_geology = verify_geology()
                field_source_key: tuple[object, ...] | None = None
                if confirmed_field_selection is not None:
                    if selected_geology:
                        raise HydrocarbonInterpretationExportError(
                            "Excel field and observation approvals must be separate"
                        )
                    try:
                        _, field_source_key = self._confirmed_geology_field_excel_for_handoff(
                            report, confirmed_field_selection,
                        )
                    except ValueError as exc:
                        raise HydrocarbonInterpretationExportError(
                            "Operator-confirmed Excel measured fields changed"
                        ) from exc
                progress_callback = self._update_report_export_progress
                if comparisons or selected_geology or confirmed_field_selection is not None or confirmed_gis is not None:
                    # A large XLSX export also pumps Qt events between stages.
                    # Fail before the atomic file replacement when the operator
                    # changes the verified source mid-export.
                    def checked_progress(stage: str, current: int, total: int) -> None:
                        self._update_report_export_progress(stage, current, total)
                        if current >= total:
                            # The final 100% notification occurs after os.replace;
                            # the workbook was already consistent at commit time.
                            return
                        if (
                            self.report is not report
                            or self.controller.session.current_dataset is not dataset
                            or self.controller.session.current_well_id != original_well_id
                            or self._method_comparisons_for_export(report) != comparisons
                        ):
                            self._clear_method_comparison()
                            self._clear_geology_evidence()
                            raise HydrocarbonInterpretationExportError(
                                "Verified method comparison changed during Excel export"
                            )

                        if selected_geology:
                            verify_geology()
                        if confirmed_field_selection is not None:
                            try:
                                self._confirmed_geology_field_excel_for_handoff(
                                    report, confirmed_field_selection,
                                )
                            except ValueError as exc:
                                raise HydrocarbonInterpretationExportError(
                                    "Excel measured fields changed during export"
                                ) from exc

                    progress_callback = checked_progress
                workbook_exporter: Callable[..., Path] = (
                    partial(
                        export_readable_hydrocarbon_interpretation_xlsx,
                        method_comparisons=comparisons,
                    )
                    if comparisons else export_readable_hydrocarbon_interpretation_xlsx
                )
                if selected_geology:
                    workbook_exporter = partial(workbook_exporter, geology_evidence=selected_geology)
                if confirmed_field_selection is not None:
                    workbook_exporter = partial(
                        workbook_exporter, session=self.controller.session,
                        geology_field_selection=confirmed_field_selection,
                        geology_source_key=field_source_key,
                    )
                if confirmed_gis is not None:
                    if selected_geology or confirmed_field_selection is not None:
                        raise HydrocarbonInterpretationExportError(
                            "Combined Excel GIS and separate geology approvals must not be mixed"
                        )
                    gis_source_key = self._method_comparison_source_key(report)
                    if (
                        self._gis_excel_selection is not confirmed_gis
                        or gis_source_key is None or gis_source_key != confirmed_gis.source_key
                    ):
                        raise HydrocarbonInterpretationExportError(
                            "Confirmed Excel GIS evidence was revoked during preparation"
                        )

                    def current_gis_report() -> HydrocarbonInterpretationReport:
                        if (
                            self._gis_excel_selection is not confirmed_gis
                            or self._method_comparison_source_key(report) != gis_source_key
                            or self.controller.session.current_dataset is not dataset
                            or self.controller.session.current_well_id != original_well_id
                            or self.report is not original_active_report
                            or self._report_output_language() != output_language
                        ):
                            raise ValueError("Confirmed Excel GIS source or approval changed")
                        return self._build_current_gis_gas_report()

                    workbook_exporter = partial(
                        workbook_exporter, session=self.controller.session,
                        gis_selection=confirmed_gis, gis_source_key=gis_source_key,
                        current_gis_report=current_gis_report,
                    )
                exported = workbook_exporter(
                    report,
                    dataset,
                    target,
                    language=output_language,
                    overwrite=target.exists(),
                    progress=progress_callback,
                    identity=saved_identity,
                )
        except (OSError, FileExistsError, ValueError, HydrocarbonInterpretationExportError) as exc:
            if confirmed_gis is not None:
                self._clear_geology_evidence()
            self._show_export_error(exc)
            return
        self._show_export_success(exported)


__all__ = ["InterpretationReportWorkspace"]
