from __future__ import annotations

from contextlib import contextmanager
from functools import partial
from html import escape
from math import isfinite
from pathlib import Path
from typing import Iterator, Literal

from PySide6.QtCore import QMetaObject, QObject, QUrl, Qt, Signal
from PySide6.QtGui import QDesktopServices, QPageLayout, QTextDocument
from PySide6.QtPrintSupport import QPrintDialog, QPrinter
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from geoworkbench.domain.depth_interval import DepthInterval
from geoworkbench.domain.report_annotations import ReportAnnotationAnchor
from geoworkbench.printing.hydrocarbon_interpretation_report_range import resolve_report_depth_range
from geoworkbench.printing.interpretation_presentation_pdf_static_pages import export_static_presentation_pdf
from geoworkbench.printing.interpretation_presentation_pptx_static_slides import export_static_presentation_pptx
from geoworkbench.services.interpretation_presentation_candidate_source import build_presentation_candidate_report
from geoworkbench.services.interpretation_presentation_annotation_handoff import (
    PresentationTarget, prepare_presentation_annotation_catalog_review, validate_presentation_annotation_catalog_review,
)
from geoworkbench.services.interpretation_presentation_content import (
    ConfirmedPresentationContent, PresentationPointRequest, confirm_presentation_content, prepare_presentation_content_review,
)
from geoworkbench.services.interpretation_presentation_intervals import build_presentation_interval_catalog
from geoworkbench.services.interpretation_presentation_legacy_alignment import (
    ConfirmedPresentationLegacyAlignment, confirm_presentation_legacy_alignment,
    prepare_presentation_legacy_alignment,
)
from geoworkbench.services.interpretation_presentation_points import presentation_point_curve_choices
from geoworkbench.services.interpretation_presentation_source import (
    capture_presentation_measurement_source, validate_presentation_measurement_source,
)
from geoworkbench.ui.interpretation_presentation_selection_dialog import (
    PresentationLegacyAlignmentDialog, PresentationPointChannelsDialog, PresentationSelectionDialog,
)

from geoworkbench.data.hydrocarbon_interpretation_export import (
    HydrocarbonInterpretationExportError,
    export_hydrocarbon_interpretation_docx,
    export_hydrocarbon_interpretation_xlsx,
)
from geoworkbench.printing.hydrocarbon_interpretation_report import (
    HydrocarbonInterpretationPdfError,
    export_hydrocarbon_interpretation_pdf,
)
from geoworkbench.printing.gas_mixture_ramp_report import (
    GasMixtureRampReport,
    GasMixtureRampReportError,
    build_gas_mixture_ramp_report,
    export_gas_mixture_ramp_pdf,
    gas_mixture_ramp_html,
    render_gas_mixture_ramp_report,
)
from geoworkbench.project.interpretation_calculation_controller import (
    InterpretationCalculationController,
    NormalizedGasReference,
)
from geoworkbench.services.hydrocarbon_interpretation import (
    HydrocarbonInterpretationReport,
    build_hydrocarbon_interpretation_report,
    build_opus_interpretation_report,
    hydrocarbon_interpretation_html,
)
from geoworkbench.services.localization import AppLanguage
from geoworkbench.services.report_output_transaction import ReportOverwriteConsent
from geoworkbench.ui.report_overwrite_dialog import confirm_report_overwrite, report_overwrite_error_text
from geoworkbench.services.interpretation_method_comparison import (
    MethodComparisonInterval,
    compare_standard_opus_reports,
)
from geoworkbench.services.interpretation_method_comparison_html import method_comparison_html
from geoworkbench.services.interpretation_geology_interval_evidence import (
    GasGeologyIntervalEvidence,
    correlate_gas_interval_with_well_geology,
)
from geoworkbench.services.interpretation_geology_evidence_export import (
    verified_session_geology_evidence,
)
from geoworkbench.services.interpretation_geology_field_handoff import (
    ConfirmedGeologyFieldSelection,
    confirm_geology_field_selection,
    confirmed_geology_field_report_html,
    verified_geology_field_html_handoff,
)
from geoworkbench.services.gis_interval_snapshot import GisIntervalSnapshot
from geoworkbench.services.interpretation_gis_interval_evidence import GasGeologyGisIntervalEvidence
from geoworkbench.services.interpretation_gis_evidence_handoff import (
    ConfirmedGisGeologySelection,
    confirm_gis_geology_selection,
    confirmed_gis_geology_evidence_html,
    verified_gis_geology_handoff,
)
from geoworkbench.services.interpretation_geology_interval_evidence_html import (
    geology_interval_evidence_html,
    selectable_geology_evidence_fields,
)
from geoworkbench.services.report_geology_snapshot import build_report_geology_snapshot


class InterpretationReportWorkspace(QWidget):
    calculation_completed = Signal(object)
    edit_manual_intervals_requested = Signal()

    def __init__(
        self,
        controller: InterpretationCalculationController,
        parent: QWidget | None = None,
        *,
        language: AppLanguage = AppLanguage.RU,
    ) -> None:
        super().__init__(parent)
        self.controller = controller
        self.language = language
        # Follow the UI language until the operator explicitly selects a report language.
        self._report_output_language_explicit = False
        self.report: HydrocarbonInterpretationReport | None = None
        self.gas_mixture_report: GasMixtureRampReport | None = None
        self._method_comparisons: tuple[MethodComparisonInterval, ...] = ()
        self._comparison_source_key: tuple[object, ...] | None = None
        self._comparison_dialog: QDialog | None = None
        self._geology_evidence_dialog: QDialog | None = None
        self._geology_evidence_connections: list[QMetaObject.Connection] = []
        self._geology_html_field_selection: ConfirmedGeologyFieldSelection | None = None
        self._geology_pdf_field_selection: ConfirmedGeologyFieldSelection | None = None
        self._geology_print_field_selection: ConfirmedGeologyFieldSelection | None = None
        self._geology_word_field_selection: ConfirmedGeologyFieldSelection | None = None
        self._gis_word_selection: ConfirmedGisGeologySelection | None = None
        self._gis_pdf_selection: ConfirmedGisGeologySelection | None = None
        self._gis_excel_selection: ConfirmedGisGeologySelection | None = None
        self._gis_print_selection: ConfirmedGisGeologySelection | None = None
        self._geology_excel_field_selection: ConfirmedGeologyFieldSelection | None = None
        self._geology_pdf_evidence: tuple[GasGeologyIntervalEvidence, ...] = ()
        self._geology_pdf_source_key: tuple[object, ...] | None = None
        self._geology_word_evidence: tuple[GasGeologyIntervalEvidence, ...] = ()
        self._geology_word_source_key: tuple[object, ...] | None = None
        self._geology_excel_evidence: tuple[GasGeologyIntervalEvidence, ...] = ()
        self._geology_excel_source_key: tuple[object, ...] | None = None
        self._geology_print_evidence: tuple[GasGeologyIntervalEvidence, ...] = ()
        self._geology_print_source_key: tuple[object, ...] | None = None
        self._export_in_progress = False
        self.setObjectName("interpretation-report-workspace")
        self.setStyleSheet(
            """
            QWidget#interpretation-report-workspace {
                background: #f4f7fb;
                color: #172033;
            }
            QWidget#interpretation-report-workspace QLabel {
                color: #172033;
                background: transparent;
            }
            QLabel#calculation-input-help {
                padding: 8px 10px;
                color: #22364d;
                background: #e8f0f8;
                border: 1px solid #b8c8d8;
                border-radius: 6px;
            }
            QWidget#interpretation-report-workspace QDoubleSpinBox,
            QWidget#interpretation-report-workspace QComboBox {
                min-height: 28px;
                padding: 2px 8px;
                color: #172033;
                background: #ffffff;
                border: 1px solid #aeb8c6;
                border-radius: 5px;
                selection-color: #ffffff;
                selection-background-color: #315a7d;
            }
            QWidget#interpretation-report-workspace QPushButton {
                min-height: 30px;
                padding: 3px 12px;
                color: #172033;
                background: #ffffff;
                border: 1px solid #aeb8c6;
                border-radius: 5px;
            }
            QWidget#interpretation-report-workspace QPushButton:hover {
                background: #e8f0f8;
                border-color: #547a9f;
            }
            QWidget#interpretation-report-workspace QPushButton:pressed {
                background: #d8e6f3;
            }
            QWidget#interpretation-report-workspace QPushButton:disabled {
                color: #7a8492;
                background: #e9edf2;
                border-color: #c9d0d9;
            }
            QTextBrowser#hydrocarbon-interpretation-preview {
                color: #172033;
                background: #ffffff;
                border: 1px solid #b7c1ce;
                border-radius: 6px;
                selection-color: #ffffff;
                selection-background-color: #315a7d;
            }
            QProgressBar#interpretation-report-export-progress {
                min-height: 22px;
                color: #172033;
                background: #ffffff;
                border: 1px solid #9fb2c5;
                border-radius: 5px;
                text-align: center;
            }
            QProgressBar#interpretation-report-export-progress::chunk {
                background: #4f7da8;
                border-radius: 4px;
            }
            """
        )

        root = QVBoxLayout(self)
        self.explanation = QLabel(
            self._text(
                "Расчёт стандартных кривых, поиск относительных газовых аномалий и выпуск "
                "отчёта. Кандидаты не заменяют заключение геолога.",
                "Стандартты қисықтарды есептеу, салыстырмалы газ ауытқуларын іздеу және "
                "есеп шығару. Кандидаттар геолог қорытындысын алмастырмайды.",
                "Calculate standard curves, find relative gas anomalies, and issue a report. "
                "Candidates do not replace the geologist's interpretation.",
            )
        )
        self.explanation.setWordWrap(True)
        root.addWidget(self.explanation)
        self.calculation_inputs_help = QLabel()
        self.calculation_inputs_help.setObjectName("calculation-input-help")
        self.calculation_inputs_help.setWordWrap(True)
        root.addWidget(self.calculation_inputs_help)

        form = QFormLayout()
        self.report_mode = QComboBox()
        self.report_mode.currentIndexChanged.connect(self.refresh)
        self.report_mode_label = QLabel()
        form.addRow(self.report_mode_label, self.report_mode)
        self.report_output_language = QComboBox()
        self.report_output_language.setObjectName("report-output-language")
        for label, value in (("Русский", AppLanguage.RU), ("Қазақша", AppLanguage.KK), ("English", AppLanguage.EN)):
            self.report_output_language.addItem(label, value)
        self.report_output_language.setCurrentIndex(self.report_output_language.findData(language))
        self.report_output_language.currentIndexChanged.connect(self._apply_output_language)
        # `activated` also captures choosing the already-selected language.
        self.report_output_language.activated.connect(self._mark_report_output_language_explicit)
        self.report_output_language_label = QLabel()
        self.report_output_language_label.setBuddy(self.report_output_language)
        form.addRow(self.report_output_language_label, self.report_output_language)
        self.normal_density = QDoubleSpinBox()
        self.normal_density.setRange(0.0, 30.0)
        self.normal_density.setDecimals(2)
        self.normal_density.setSingleStep(0.1)
        self.normal_density.setSpecialValueText(self._text("не задана", "берілмеген", "not set"))
        self.normal_density.setSuffix(" ppg")
        self.normal_density.setToolTip(
            self._text(
                "Нужна только для DEXPC. Значение 0 не подставляет скрытое допущение.",
                "Тек DEXPC үшін қажет. 0 мәні жасырын болжам қоспайды.",
                "Used only for DEXPC. Zero does not inject a hidden assumption.",
            )
        )
        self.normal_density_label = QLabel()
        form.addRow(self.normal_density_label, self.normal_density)
        self.normalized_gas_reference_note = QLabel(
            self._text(
                "Эталонные условия для кривых C1–C5_NORM и TG_NORM:",
                "C1–C5_NORM және TG_NORM қисықтарының эталондық шарттары:",
                "Reference conditions for C1–C5_NORM and TG_NORM curves:",
            )
        )
        self.normalized_gas_reference_note.setWordWrap(True)
        form.addRow(self.normalized_gas_reference_note)

        self.rop_reference = QDoubleSpinBox()
        self.rop_reference.setRange(0.01, 10_000.0)
        self.rop_reference.setDecimals(2)
        self.rop_reference.setValue(50.0)
        self.rop_reference.setSuffix(" ft/h")
        self.rop_reference_label = QLabel()
        form.addRow(self.rop_reference_label, self.rop_reference)

        self.bit_reference = QDoubleSpinBox()
        self.bit_reference.setRange(0.01, 100.0)
        self.bit_reference.setDecimals(2)
        self.bit_reference.setValue(10.0)
        self.bit_reference.setSuffix(" in")
        self.bit_reference_label = QLabel()
        form.addRow(self.bit_reference_label, self.bit_reference)

        self.flow_reference = QDoubleSpinBox()
        self.flow_reference.setRange(0.01, 100_000.0)
        self.flow_reference.setDecimals(2)
        self.flow_reference.setValue(500.0)
        self.flow_reference.setSuffix(" gpm")
        self.flow_reference_label = QLabel()
        form.addRow(self.flow_reference_label, self.flow_reference)

        self.gas_efficiency = QDoubleSpinBox()
        self.gas_efficiency.setRange(0.01, 1.0)
        self.gas_efficiency.setDecimals(3)
        self.gas_efficiency.setSingleStep(0.05)
        self.gas_efficiency.setValue(1.0)
        self.gas_efficiency_label = QLabel()
        form.addRow(self.gas_efficiency_label, self.gas_efficiency)
        self.threshold = QDoubleSpinBox()
        self.threshold.setRange(2.0, 10.0)
        self.threshold.setDecimals(1)
        self.threshold.setSingleStep(0.5)
        self.threshold.setValue(5.0)
        self.threshold.setToolTip(
            self._text(
                "Порог относительно устойчивого фона всей текущей скважины.",
                "Ағымдағы ұңғыманың тұрақты фонына қатысты шек.",
                "Threshold relative to the robust baseline of the current well dataset.",
            )
        )
        self.threshold_label = QLabel()
        form.addRow(self.threshold_label, self.threshold)
        self.total_gas_lod = QDoubleSpinBox()
        self.total_gas_lod.setRange(0.0, 1_000_000_000.0)
        self.total_gas_lod.setDecimals(8)
        self.total_gas_lod.setSingleStep(0.0001)
        self.total_gas_lod.setSpecialValueText(
            self._text("не задан", "берілмеген", "not set")
        )
        self.total_gas_lod_label = QLabel()
        form.addRow(self.total_gas_lod_label, self.total_gas_lod)
        root.addLayout(form)

        actions = QHBoxLayout()
        self.calculate_button = QPushButton(
            self._text(
                "Рассчитать стандартные методы",
                "Стандартты әдістерді есептеу",
                "Calculate standard methods",
            )
        )
        self.calculate_button.clicked.connect(self.calculate_standard_methods)
        actions.addWidget(self.calculate_button)
        self.refresh_button = QPushButton(
            self._text("Обновить анализ", "Талдауды жаңарту", "Refresh analysis")
        )
        self.refresh_button.clicked.connect(self.refresh)
        actions.addWidget(self.refresh_button)
        self.edit_manual_intervals_button = QPushButton(
            self._text("Интервалы геолога…", "Геолог аралықтары…", "Geologist intervals…")
        )
        self.edit_manual_intervals_button.setObjectName("edit-geologist-intervals")
        self.edit_manual_intervals_button.clicked.connect(self._edit_manual_intervals)
        actions.addWidget(self.edit_manual_intervals_button)
        self.compare_methods_button = QPushButton(
            self._text(
                "Сопоставить стандартный метод и ОПУС",
                "Стандартты әдіс пен ОПУС-ты салыстыру",
                "Compare standard method and OPUS",
            )
        )
        self.compare_methods_button.setObjectName("interpretation-compare-standard-opus")
        self.compare_methods_button.setToolTip(
            self._text(
                "Только по запросу: новый парный расчёт с проверкой исходного набора и оси глубины.",
                "Тек сұрау бойынша: деректер жиыны мен тереңдік осін тексеретін жұп есеп.",
                "On request only: calculate both reports and validate their dataset and depth axis.",
            )
        )
        self.compare_methods_button.clicked.connect(self._show_method_comparison)
        self.threshold.valueChanged.connect(self._clear_method_comparison)
        self.total_gas_lod.valueChanged.connect(self._clear_method_comparison)
        actions.addWidget(self.compare_methods_button)
        self.geology_evidence_button = QPushButton(
            self._text(
                "Сопоставить газ с геологией…",
                "Газды геологиямен салыстыру…",
                "Compare gas with geology…",
            )
        )
        self.geology_evidence_button.setObjectName("interpretation-geology-evidence-action")
        self.geology_evidence_button.setToolTip(self._text(
            "Только по запросу: MD-пересечения сохранённых шлама, ЛБА, "
            "кальциметрии, литологии и стратиграфии. Без определения фазы.",
            "Тек сұрау бойынша: MD бойымен сақталған геологиялық деректер. "
            "Флюид фазасы анықталмайды.",
            "On request: measured-depth intersections with saved geology; "
            "no fluid phase determination.",
        ))
        self.geology_evidence_button.clicked.connect(self._show_geology_evidence)
        self.threshold.valueChanged.connect(self._clear_geology_evidence)
        self.total_gas_lod.valueChanged.connect(self._clear_geology_evidence)
        actions.addWidget(self.geology_evidence_button)
        actions.addStretch(1)
        root.addLayout(actions)

        self.status = QLabel()
        self.status.setWordWrap(True)
        root.addWidget(self.status)

        self.preview = QTextBrowser()
        self.preview.setObjectName("hydrocarbon-interpretation-preview")
        root.addWidget(self.preview, 1)

        export_row = QHBoxLayout()
        self.xlsx_button = QPushButton("Excel (.xlsx)")
        self.xlsx_button.clicked.connect(self._export_xlsx)
        export_row.addWidget(self.xlsx_button)
        self.word_orientation_label = QLabel()
        self.word_orientation = QComboBox()
        self.word_orientation.setObjectName("interpretation-word-page-orientation")
        export_row.addWidget(self.word_orientation_label)
        export_row.addWidget(self.word_orientation)
        self.docx_button = QPushButton("Word (.docx)")
        self.docx_button.clicked.connect(self._export_docx)
        export_row.addWidget(self.docx_button)
        self.pdf_button = QPushButton("PDF")
        self.pdf_button.clicked.connect(self._export_pdf)
        export_row.addWidget(self.pdf_button)
        self.presentation_pdf_button = QPushButton()
        self.presentation_pdf_button.setObjectName("interpretation-interactive-pdf-action")
        self.presentation_pdf_button.clicked.connect(self._export_presentation_pdf)
        export_row.addWidget(self.presentation_pdf_button)
        self.presentation_pptx_button = QPushButton()
        self.presentation_pptx_button.setObjectName("interpretation-linked-pptx-action")
        self.presentation_pptx_button.clicked.connect(self._export_presentation_pptx)
        export_row.addWidget(self.presentation_pptx_button)
        self.print_button = QPushButton(self._text("Печать…", "Басып шығару…", "Print…"))
        self.print_button.clicked.connect(self._print_report)
        export_row.addWidget(self.print_button)
        export_row.addStretch(1)
        root.addLayout(export_row)

        self.export_progress = QProgressBar()
        self.export_progress.setObjectName("interpretation-report-export-progress")
        self.export_progress.setRange(0, 0)
        self.export_progress.setTextVisible(True)
        self.export_progress.hide()
        root.addWidget(self.export_progress)
        self._retranslate()
        self._set_exports_enabled(False)
        self.refresh()

    @staticmethod
    def tab_title(language: AppLanguage) -> str:
        return {
            AppLanguage.RU: "Отчёты по интерпретации",
            AppLanguage.KK: "Интерпретация есептері",
            AppLanguage.EN: "Interpretation reports",
        }[language]

    def _edit_manual_intervals(self) -> None:
        if self._export_in_progress:
            return
        self.edit_manual_intervals_requested.emit()
        self.refresh()

    def refresh(self) -> None:
        # A recalculation, mode change or well change invalidates paired evidence.
        self._clear_method_comparison()
        self._clear_geology_evidence()
        mixture_mode = self._is_mixture_mode()
        opus_mode = self._is_opus_mode()
        has_dataset = self.controller.session.current_dataset is not None
        self.edit_manual_intervals_button.setEnabled(
            self.controller.session.current_well is not None and not mixture_mode
        )
        self.calculate_button.setEnabled(has_dataset and not mixture_mode)
        self.compare_methods_button.setEnabled(has_dataset and not mixture_mode)
        self.geology_evidence_button.setEnabled(has_dataset and not mixture_mode)
        self.calculate_button.setText(
            self._text("Рассчитать ОПУС", "ОПУС есептеу", "Calculate OPUS")
            if opus_mode
            else self._text(
                "Рассчитать стандартные методы",
                "Стандартты әдістерді есептеу",
                "Calculate standard methods",
            )
        )
        standard_inputs = not mixture_mode and not opus_mode
        self._update_calculation_inputs_help()
        self.normal_density.setEnabled(standard_inputs)
        self.calculation_inputs_help.setEnabled(not mixture_mode)
        self.normalized_gas_reference_note.setEnabled(standard_inputs)
        self.rop_reference.setEnabled(standard_inputs)
        self.bit_reference.setEnabled(standard_inputs)
        self.flow_reference.setEnabled(standard_inputs)
        self.gas_efficiency.setEnabled(standard_inputs)
        self.threshold.setEnabled(not mixture_mode)
        self.total_gas_lod.setEnabled(opus_mode)
        self.gas_mixture_report = None
        if mixture_mode:
            try:
                self.gas_mixture_report = build_gas_mixture_ramp_report(self.controller.session)
            except (RuntimeError, GasMixtureRampReportError):
                self.report = None
                self.preview.setHtml(
                    "<p>"
                    + self._text(
                        "Для разгонки откройте временной набор с согласованными C1–C5.",
                        "Айдау үшін C1–C5 келісілген уақыттық деректер жинағын ашыңыз.",
                        "Open a time dataset with consistent C1–C5 curves for ramp analysis.",
                    )
                    + "</p>"
                )
                self.status.clear()
                self._set_exports_enabled(False)
                return
            self.report = None
            self._apply_ramp_preview()
            self.status.setText(
                self._text(
                    "Разгонка рассчитана по временному отклику C1–C5.",
                    "Айдау C1–C5 уақыттық жауабы бойынша есептелді.",
                    "Ramp analysis was calculated from the C1–C5 time response.",
                )
            )
            self._set_exports_enabled(True)
            return

        try:
            if opus_mode:
                lod = self.total_gas_lod.value()
                self.report = build_opus_interpretation_report(
                    self.controller.session,
                    threshold=self.threshold.value(),
                    total_gas_lod=lod if lod > 0.0 else None,
                    depth_interval=getattr(self.controller, "depth_interval", None),
                )
            else:
                self.report = build_hydrocarbon_interpretation_report(
                    self.controller.session,
                    threshold=self.threshold.value(),
                    depth_interval=getattr(self.controller, "depth_interval", None),
                )
        except (RuntimeError, ValueError):
            self.report = None
            self.preview.setHtml(
                "<p>"
                + self._text(
                    "Откройте LAS/GS2 и выберите скважину.",
                    "LAS/GS2 ашып, ұңғыманы таңдаңыз.",
                    "Open a LAS/GS2 dataset and select a well.",
                )
                + "</p>"
            )
            self.status.clear()
            self._set_exports_enabled(False)
            return
        self.preview.setHtml(hydrocarbon_interpretation_html(self.report, self._report_output_language()))
        self.status.setText(
            self._text(
                f"Кандидатных интервалов: {len(self.report.candidates)}; "
                f"подтверждённых геологом: {len(self.report.manual_intervals)}.",
                f"Кандидат аралықтар: {len(self.report.candidates)}; "
                f"геолог растаған: {len(self.report.manual_intervals)}.",
                f"Candidate intervals: {len(self.report.candidates)}; "
                f"geologist-confirmed: {len(self.report.manual_intervals)}.",
            )
        )
        self._set_exports_enabled(True)

    def calculate_standard_methods(self) -> None:
        if self._is_opus_mode():
            try:
                result = self.controller.calculate_opus_curves()
            except (RuntimeError, ValueError, KeyError) as exc:
                QMessageBox.critical(self, self.tab_title(self.language), str(exc))
                return
            self.calculation_completed.emit(result)
            self.refresh()
            issue_text = "\n".join(f"• {issue.message}" for issue in result.issues)
            changed = ", ".join(result.changed) or self._text("нет", "жоқ", "none")
            self.status.setText(
                self._text(
                    f"Кривые ОПУС созданы/обновлены: {changed}.",
                    f"ОПУС қисықтары құрылды/жаңартылды: {changed}.",
                    f"OPUS curves created/updated: {changed}.",
                )
                + (f"\n{issue_text}" if issue_text else "")
            )
            return
        density = self.normal_density.value()
        try:
            result = self.controller.calculate_standard_curves(
                normal_mud_density_ppg=density if density > 0.0 else None,
                normalized_gas_reference=NormalizedGasReference(
                    rop_ref_fph=self.rop_reference.value(),
                    bit_ref_in=self.bit_reference.value(),
                    flow_ref_gpm=self.flow_reference.value(),
                    gas_system_efficiency=self.gas_efficiency.value(),
                ),
            )
        except (RuntimeError, ValueError, KeyError) as exc:
            QMessageBox.critical(
                self,
                self.tab_title(self.language),
                str(exc),
            )
            return
        self.calculation_completed.emit(result)
        self.refresh()
        issue_text = "\n".join(f"• {issue.message}" for issue in result.issues)
        changed = ", ".join(result.changed) or self._text("нет", "жоқ", "none")
        self.status.setText(
            self._text(
                f"Созданы/обновлены: {changed}.",
                f"Құрылған/жаңартылған: {changed}.",
                f"Created/updated: {changed}.",
            )
            + (f"\n{issue_text}" if issue_text else "")
        )

    def _clear_method_comparison(self) -> None:
        """Never reuse a comparison after any input or output language change."""

        self._method_comparisons = ()
        self._comparison_source_key = None
        dialog = self._comparison_dialog
        self._comparison_dialog = None
        if dialog is not None:
            dialog.close()
            dialog.deleteLater()

    def _clear_geology_evidence(self) -> None:
        """Revoke every output approval and the dialog whenever inputs change."""

        self._geology_pdf_evidence = ()
        self._geology_pdf_source_key = None
        self._geology_html_field_selection = None
        self._geology_pdf_field_selection = None
        self._geology_word_field_selection = None
        self._gis_word_selection = None
        self._gis_pdf_selection = None
        self._gis_excel_selection = None
        self._gis_print_selection = None
        self._geology_excel_field_selection = None
        self._geology_print_field_selection = None
        self._geology_word_evidence = ()
        self._geology_word_source_key = None
        self._geology_excel_evidence = ()
        self._geology_excel_source_key = None
        self._geology_print_evidence = ()
        self._geology_print_source_key = None
        dialog = self._geology_evidence_dialog
        self._geology_evidence_dialog = None
        connections, self._geology_evidence_connections = self._geology_evidence_connections, []
        # The dialog can be retired from one of its own child signals. Keep
        # deferred native deletion, but first release every callback that
        # captured the old dialog, its controls and this workspace. A signal
        # delivered before deletion must not change the next dialog's approval.
        for connection in connections:
            QObject.disconnect(connection)
        if dialog is not None:
            dialog.close()
            dialog.deleteLater()

    def _geology_evidence_for_export(
        self, report: HydrocarbonInterpretationReport, *,
        output: Literal["pdf", "word", "excel", "print"] = "pdf",
    ) -> tuple[GasGeologyIntervalEvidence, ...]:
        """Fail closed on edits to the operator-confirmed MD source snapshot."""

        selected, confirmed_key = {
            "pdf": (self._geology_pdf_evidence, self._geology_pdf_source_key),
            "word": (self._geology_word_evidence, self._geology_word_source_key),
            "excel": (self._geology_excel_evidence, self._geology_excel_source_key),
            "print": (self._geology_print_evidence, self._geology_print_source_key),
        }[output]
        if not selected:
            return ()
        source_key = self._method_comparison_source_key(report)
        if source_key is None or source_key != confirmed_key:
            self._clear_geology_evidence()
            raise ValueError("Selected geology source changed after confirmation")
        try:
            verified_session_geology_evidence(
                self.controller.session, report, selected,
            )
        except ValueError:
            self._clear_geology_evidence()
            raise
        return selected

    def _confirmed_geology_field_html_for_handoff(
        self, report: HydrocarbonInterpretationReport,
    ) -> str:
        """Validate source identity again before any selected-field HTML handoff."""

        selection = self._geology_html_field_selection
        if selection is None:
            raise ValueError("No confirmed measured geology fields for HTML")
        source_key = self._method_comparison_source_key(report)
        if source_key is None:
            self._clear_geology_evidence()
            raise ValueError("Confirmed measured geology source changed")
        try:
            return confirmed_geology_field_report_html(
                self.controller.session,
                report,
                selection,
                self._report_output_language(),
                source_key=source_key,
            )
        except ValueError:
            self._clear_geology_evidence()
            raise

    def _confirmed_geology_field_pdf_for_handoff(
        self,
        report: HydrocarbonInterpretationReport,
        expected: ConfirmedGeologyFieldSelection,
    ) -> tuple[ConfirmedGeologyFieldSelection, tuple[object, ...]]:
        """Recheck the exact operator approval before a signed PDF export."""

        source_key = self._method_comparison_source_key(report)
        if (
            self._geology_pdf_field_selection is not expected
            or source_key is None
        ):
            self._clear_geology_evidence()
            raise ValueError("Confirmed PDF measured-field selection was revoked")
        try:
            verified_geology_field_html_handoff(
                self.controller.session, report, expected, source_key=source_key,
            )
        except ValueError:
            self._clear_geology_evidence()
            raise
        return expected, source_key

    def _confirmed_geology_field_word_for_handoff(
        self,
        report: HydrocarbonInterpretationReport,
        expected: ConfirmedGeologyFieldSelection,
    ) -> tuple[ConfirmedGeologyFieldSelection, tuple[object, ...]]:
        """Revalidate the exact separately confirmed Word field before export."""

        source_key = self._method_comparison_source_key(report)
        if (
            self._geology_word_field_selection is not expected
            or source_key is None
        ):
            self._clear_geology_evidence()
            raise ValueError("Confirmed Word measured-field selection was revoked")
        try:
            verified_geology_field_html_handoff(
                self.controller.session, report, expected, source_key=source_key,
            )
        except ValueError:
            self._clear_geology_evidence()
            raise
        return expected, source_key

    def _confirmed_geology_field_excel_for_handoff(
        self,
        report: HydrocarbonInterpretationReport,
        expected: ConfirmedGeologyFieldSelection,
    ) -> tuple[ConfirmedGeologyFieldSelection, tuple[object, ...]]:
        """Recheck the exact Excel field confirmation before any output."""

        source_key = self._method_comparison_source_key(report)
        if self._geology_excel_field_selection is not expected or source_key is None:
            self._clear_geology_evidence()
            raise ValueError("Confirmed Excel measured-field selection was revoked")
        try:
            verified_geology_field_html_handoff(
                self.controller.session, report, expected, source_key=source_key,
            )
        except ValueError:
            self._clear_geology_evidence()
            raise
        return expected, source_key

    def _confirmed_geology_field_print_for_handoff(
        self,
        report: HydrocarbonInterpretationReport,
        expected: ConfirmedGeologyFieldSelection,
    ) -> tuple[ConfirmedGeologyFieldSelection, tuple[object, ...]]:
        """Fail closed if the operator's print-only measured field became stale."""

        source_key = self._method_comparison_source_key(report)
        if self._geology_print_field_selection is not expected or source_key is None:
            self._clear_geology_evidence()
            raise ValueError("Confirmed print measured-field selection was revoked")
        try:
            verified_geology_field_html_handoff(
                self.controller.session, report, expected, source_key=source_key,
            )
        except ValueError:
            self._clear_geology_evidence()
            raise
        return expected, source_key

    def _method_comparison_source_key(
        self, report: HydrocarbonInterpretationReport,
    ) -> tuple[object, ...] | None:
        """Identity of the explicit source, not just a matching well name."""

        session = self.controller.session
        dataset = session.current_dataset
        if (
            dataset is None
            or report is not self.report
            or report.dataset_id != dataset.dataset_id
            or not report.depth_axis_id
            or report.depth_axis_id != dataset.active_index_id
        ):
            return None
        return (
            session.current_well_id,
            id(dataset),
            dataset.dataset_id,
            dataset.active_index_id,
            id(dataset.active_index),
            # Controllers can revise data without replacing the Dataset/axis.
            # Track versioned edits and replaced arrays without hashing large LAS data.
            id(dataset.active_index.values),
            tuple(
                (key, id(curve), id(curve.values), curve.version, curve.state)
                for key, curve in sorted(dataset.curves.items())
            ),
            id(report),
            self._report_mode(),
            self.threshold.value(),
            self.total_gas_lod.value(),
            getattr(self.controller, "depth_interval", None),
            self._report_output_language(),
        )

    def _method_comparisons_for_export(
        self, report: HydrocarbonInterpretationReport,
    ) -> tuple[MethodComparisonInterval, ...]:
        """Fail closed if the operator's paired report is no longer current."""

        if not self._method_comparisons:
            return ()
        key = self._method_comparison_source_key(report)
        if key is None or key != self._comparison_source_key:
            self._clear_method_comparison()
            return ()
        return self._method_comparisons

    def _show_method_comparison(self) -> None:
        """Build both reports only after an explicit operator action."""

        if self._is_mixture_mode() or self.controller.session.current_dataset is None:
            return
        # Always rebuild the active report after any changed input controls;
        # the export/print paths do not recalculate method comparisons.
        self.refresh()
        active = self.report
        if active is None:
            return
        try:
            threshold = self.threshold.value()
            depth_interval = getattr(self.controller, "depth_interval", None)
            if self._is_opus_mode():
                standard = build_hydrocarbon_interpretation_report(
                    self.controller.session,
                    threshold=threshold,
                    depth_interval=depth_interval,
                )
                opus = active
            else:
                lod = self.total_gas_lod.value()
                opus = build_opus_interpretation_report(
                    self.controller.session,
                    threshold=threshold,
                    total_gas_lod=lod if lod > 0.0 else None,
                    depth_interval=depth_interval,
                )
                standard = active
            comparisons = compare_standard_opus_reports(standard, opus)
        except (RuntimeError, ValueError) as exc:
            self._method_comparisons = ()
            QMessageBox.warning(
                self,
                self._text("Сопоставление методов", "Әдістерді салыстыру", "Method comparison"),
                self._text(
                    "Сопоставление недоступно для текущих данных: ",
                    "Ағымдағы деректер үшін салыстыру мүмкін емес: ",
                    "Comparison is unavailable for the current data: ",
                ) + str(exc),
            )
            return
        self._method_comparisons = comparisons
        self._comparison_source_key = (
            self._method_comparison_source_key(active) if comparisons else None
        )
        dialog = QDialog(self)
        dialog.setObjectName("interpretation-method-comparison-dialog")
        dialog.setWindowTitle(
            self._text("Сопоставление методов", "Әдістерді салыстыру", "Method comparison")
        )
        layout = QVBoxLayout(dialog)
        content = QTextBrowser(dialog)
        content.setObjectName("interpretation-method-comparison-content")
        content.setHtml(method_comparison_html(
            comparisons, self._report_output_language(), depth_unit=active.depth_unit,
        ))
        layout.addWidget(content)
        dialog.resize(900, 540)
        self._comparison_dialog = dialog
        dialog.show()

    def _build_current_gis_gas_report(self) -> HydrocarbonInterpretationReport:
        """Recompute the live gas candidate using the explicit report controls."""
        session = self.controller.session
        if self._is_opus_mode():
            lod = self.total_gas_lod.value()
            return build_opus_interpretation_report(
                session, threshold=self.threshold.value(),
                depth_interval=getattr(self.controller, "depth_interval", None),
                total_gas_lod=lod if lod > 0.0 else None,
            )
        return build_hydrocarbon_interpretation_report(
            session, threshold=self.threshold.value(),
            depth_interval=getattr(self.controller, "depth_interval", None),
        )

    def _show_geology_evidence(self) -> None:
        """Expose measured MD intersections only after an operator click.

        A single candidate is selected at a time; no thousands-row inference,
        chart rewrites, automatic annotations or export-side effect occurs.
        """

        if self._is_mixture_mode() or self.controller.session.current_dataset is None:
            return
        # Rebuild against current settings exactly as the explicit method-comparison
        # workflow does; never pair old candidate intervals with changed controls.
        self.refresh()
        report = self.report
        if report is None:
            return
        if not report.candidates:
            QMessageBox.information(
                self,
                self._text("Газ и геология", "Газ және геология", "Gas and geology"),
                self._text(
                    "В текущем отчёте нет кандидатных газовых интервалов.",
                    "Ағымдағы есепте газдың кандидат аралықтары жоқ.",
                    "The current report has no candidate gas intervals.",
                ),
            )
            return
        session = self.controller.session
        well = session.current_well
        dataset = session.current_dataset
        source_key = self._method_comparison_source_key(report)
        if well is None or dataset is None or source_key is None:
            return
        # Well geology is mutable in the editor. The digest guards a dialog's
        # later selection against silently mixing multiple geological revisions.
        geology_digest = build_report_geology_snapshot(session).geology_sha256
        dialog = QDialog(self)
        dialog.setObjectName("interpretation-geology-evidence-dialog")
        dialog.setWindowTitle(
            self._text("Газ и геология", "Газ және геология", "Gas and geology")
        )
        layout = QVBoxLayout(dialog)
        selector = QComboBox(dialog)
        selector.setObjectName("interpretation-geology-evidence-select")
        for index, candidate in enumerate(report.candidates):
            selector.addItem(
                f"{candidate.top_depth:.2f}–{candidate.bottom_depth:.2f} "
                f"{report.depth_unit} · {candidate.primary_mnemonic}",
                index,
            )
        layout.addWidget(selector)
        from geoworkbench.domain.models import DatasetKind
        from geoworkbench.services.gis_input_inventory import (
            GIS_SAMPLE_FAMILIES, exact_external_gis_curve_ids,
        )

        def has_reviewable_gis() -> bool:
            external_ids = (
                exact_external_gis_curve_ids(dataset)
                if dataset.kind is not DatasetKind.GIS else frozenset()
            )
            return any(
                curve.metadata.semantic is not None
                and curve.metadata.semantic.family in GIS_SAMPLE_FAMILIES
                and (dataset.kind is DatasetKind.GIS or curve.metadata.curve_id in external_ids)
                for curve in dataset.curves.values()
            )

        # Only a source that can pass the existing GIS entry guard exposes this
        # optional operator action; the source is checked again when clicked.
        gis_button = QPushButton(self._text(
            "Проверить ГИС в выбранном интервале…",
            "Таңдалған аралықтағы ГИС-ті тексеру…",
            "Review GIS in selected interval…",
        ), dialog)
        gis_button.setObjectName("interpretation-geology-review-gis")
        gis_button.setVisible(has_reviewable_gis())
        layout.addWidget(gis_button)

        def validated_gis_bounds(*, notify: bool = True) -> tuple[float, float] | None:
            from geoworkbench.services.geology_depth_alignment import supports_saved_md_geology

            index = selector.currentData()
            geology_current = False
            if session.current_well is well and session.current_dataset is dataset:
                try:
                    geology_current = build_report_geology_snapshot(session).geology_sha256 == geology_digest
                except (RuntimeError, ValueError, TypeError):
                    pass
            if (
                self._geology_evidence_dialog is not dialog
                or session.current_well is not well or session.current_dataset is not dataset
                or self._method_comparison_source_key(report) != source_key
                or not isinstance(index, int) or not 0 <= index < len(report.candidates)
                or not supports_saved_md_geology(dataset)
                or not has_reviewable_gis()
                or not geology_current
            ):
                if notify:
                    QMessageBox.information(self, gis_button.text(), self._text(
                        "Источник или интервал изменился. Обновите отчёт и выберите интервал заново.",
                        "Дереккөз немесе аралық өзгерді. Есепті жаңартып, аралықты қайта таңдаңыз.",
                        "The source or interval changed. Refresh the report and select the interval again.",
                    ))
                return None
            # Report identities do not catch in-place edits to array contents.
            # Rebuild only on this explicit click and require the same candidate.
            try:
                QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
                try:
                    current = self._build_current_gis_gas_report()
                finally:
                    QApplication.restoreOverrideCursor()
                candidate = report.candidates[index]
                if (
                    session.current_well is not well or session.current_dataset is not dataset
                    or self._method_comparison_source_key(report) != source_key
                    or current.dataset_id != dataset.dataset_id
                    or current.depth_axis_id != dataset.active_index_id
                    or index >= len(current.candidates) or current.candidates[index] != candidate
                    or not (isfinite(candidate.top_depth) and isfinite(candidate.bottom_depth)
                            and candidate.top_depth < candidate.bottom_depth
                            and isfinite(candidate.bottom_depth - candidate.top_depth))
                ):
                    raise ValueError("The selected interval is stale or invalid")
            except (RuntimeError, ValueError, TypeError, OverflowError):
                if notify:
                    QMessageBox.information(self, gis_button.text(), self._text(
                        "Газовый интервал изменился или недоступен. Обновите отчёт и выберите его заново.",
                        "Газ аралығы өзгерді немесе қолжетімсіз. Есепті жаңартып, қайта таңдаңыз.",
                        "The gas interval changed or is unavailable. Refresh the report and select it again.",
                    ))
                return None
            return candidate.top_depth, candidate.bottom_depth

        def review_gis() -> None:
            from geoworkbench.ui.gis_reference_dialog import GisReferenceDialog

            bounds = validated_gis_bounds()
            if bounds is None:
                return
            review = GisReferenceDialog(dataset, self, language=self.language)
            review.fields["top"].setText(f"{bounds[0]:.17g}")
            review.fields["base"].setText(f"{bounds[1]:.17g}")
            review.exec()

        combined_button = QPushButton(self._text(
            "Газ, геология и ГИС: совместный просмотр…",
            "Газ, геология және ГИС: бірлескен қарау…",
            "Gas, geology and GIS: combined preview…",
        ), dialog)
        combined_button.setObjectName("interpretation-geology-combined-gis")
        combined_button.setVisible(has_reviewable_gis())
        layout.addWidget(combined_button)
        word_gis_status = QLabel(dialog)
        word_gis_status.setObjectName("interpretation-geology-word-gis-status")
        word_gis_status.setWordWrap(True)
        layout.addWidget(word_gis_status)
        pdf_gis_status = QLabel(dialog)
        pdf_gis_status.setObjectName("interpretation-geology-pdf-gis-status")
        pdf_gis_status.setWordWrap(True)
        layout.addWidget(pdf_gis_status)
        excel_gis_status = QLabel(dialog)
        excel_gis_status.setObjectName("interpretation-geology-excel-gis-status")
        excel_gis_status.setWordWrap(True)
        layout.addWidget(excel_gis_status)
        print_gis_status = QLabel(dialog)
        print_gis_status.setObjectName("interpretation-geology-print-gis-status")
        print_gis_status.setWordWrap(True)
        layout.addWidget(print_gis_status)

        def review_combined() -> None:
            from geoworkbench.ui.gis_geology_evidence_dialog import GisGeologyEvidenceDialog

            bounds = validated_gis_bounds()
            if bounds is None:
                return
            def confirm_html(
                evidence: GasGeologyGisIntervalEvidence, snapshot: GisIntervalSnapshot,
            ) -> ConfirmedGisGeologySelection:
                if validated_gis_bounds(notify=False) != bounds:
                    raise ValueError("Selected gas interval changed")
                return confirm_gis_geology_selection(
                    session, report, self._build_current_gis_gas_report(), evidence, snapshot,
                    source_key=source_key,
                )

            def confirm_word(
                evidence: GasGeologyGisIntervalEvidence, snapshot: GisIntervalSnapshot,
            ) -> ConfirmedGisGeologySelection:
                if validated_gis_bounds(notify=False) != bounds:
                    raise ValueError("Selected gas interval changed")
                return confirm_gis_geology_selection(
                    session, report, self._build_current_gis_gas_report(), evidence, snapshot,
                    source_key=source_key, target="word",
                )

            def confirm_pdf(
                evidence: GasGeologyGisIntervalEvidence, snapshot: GisIntervalSnapshot,
            ) -> ConfirmedGisGeologySelection:
                if validated_gis_bounds(notify=False) != bounds:
                    raise ValueError("Selected gas interval changed")
                return confirm_gis_geology_selection(
                    session, report, self._build_current_gis_gas_report(), evidence, snapshot,
                    source_key=source_key, target="pdf",
                )

            def confirm_excel(
                evidence: GasGeologyGisIntervalEvidence, snapshot: GisIntervalSnapshot,
            ) -> ConfirmedGisGeologySelection:
                if validated_gis_bounds(notify=False) != bounds:
                    raise ValueError("Selected gas interval changed")
                return confirm_gis_geology_selection(
                    session, report, self._build_current_gis_gas_report(), evidence, snapshot,
                    source_key=source_key, target="excel",
                )

            def confirm_print(
                evidence: GasGeologyGisIntervalEvidence, snapshot: GisIntervalSnapshot,
            ) -> ConfirmedGisGeologySelection:
                if validated_gis_bounds(notify=False) != bounds:
                    raise ValueError("Selected gas interval changed")
                return confirm_gis_geology_selection(
                    session, report, self._build_current_gis_gas_report(), evidence, snapshot,
                    source_key=source_key, target="print",
                )

            preview = GisGeologyEvidenceDialog(
                session, dataset, bounds, lambda: validated_gis_bounds(notify=False), dialog,
                language=self._report_output_language(), confirm_html=confirm_html,
                confirm_word=confirm_word, confirm_pdf=confirm_pdf, confirm_excel=confirm_excel,
                confirm_print=confirm_print,
            )
            try:
                result = preview.exec()
                selection = preview.confirmed_html_selection
                word_selection = preview.confirmed_word_selection
                pdf_selection = preview.confirmed_pdf_selection
                excel_selection = preview.confirmed_excel_selection
                print_selection = preview.confirmed_print_selection
                if result != QDialog.DialogCode.Accepted:
                    return
                if print_selection is not None:
                    if validated_gis_bounds(notify=False) != bounds:
                        raise ValueError("Selected gas interval changed before print handoff")
                    verified_gis_geology_handoff(
                        session, report, self._build_current_gis_gas_report(), print_selection,
                        source_key=source_key, target="print",
                    )
                    self._geology_print_field_selection = None
                    self._geology_print_evidence = ()
                    self._geology_print_source_key = None
                    self._gis_print_selection = print_selection
                    include_print.setText(print_caption)
                    confirm_print_field.setText(print_field_caption)
                    print_gis_status.setText(self._text(
                        "Совместные наблюдения ГИС и геологии подтверждены для печати.",
                        "ГИС және геология бақылаулары басып шығару үшін расталды.",
                        "Combined GIS and geology observations confirmed for printing.",
                    ))
                    return
                if excel_selection is not None:
                    if validated_gis_bounds(notify=False) != bounds:
                        raise ValueError("Selected gas interval changed before Excel handoff")
                    verified_gis_geology_handoff(
                        session, report, self._build_current_gis_gas_report(), excel_selection,
                        source_key=source_key, target="excel",
                    )
                    self._geology_excel_field_selection = None
                    self._geology_excel_evidence = ()
                    self._geology_excel_source_key = None
                    self._gis_excel_selection = excel_selection
                    include_excel.setText(excel_caption)
                    confirm_excel_field.setText(excel_field_caption)
                    excel_gis_status.setText(self._text(
                        "Совместные наблюдения ГИС и геологии подтверждены для Excel.",
                        "ГИС және геология бақылаулары Excel үшін расталды.",
                        "Combined GIS and geology observations confirmed for Excel.",
                    ))
                    return
                if pdf_selection is not None:
                    if validated_gis_bounds(notify=False) != bounds:
                        raise ValueError("Selected gas interval changed before PDF handoff")
                    verified_gis_geology_handoff(
                        session, report, self._build_current_gis_gas_report(), pdf_selection,
                        source_key=source_key, target="pdf",
                    )
                    self._geology_pdf_field_selection = None
                    self._geology_pdf_evidence = ()
                    self._geology_pdf_source_key = None
                    self._gis_pdf_selection = pdf_selection
                    include_pdf.setText(self._text(
                        "Включить выбранные наблюдения в PDF",
                        "Таңдалған бақылауларды PDF-ке енгізу",
                        "Include selected observations in PDF",
                    ))
                    confirm_pdf_field.setText(pdf_field_caption)
                    pdf_gis_status.setText(self._text(
                        "Совместные наблюдения ГИС и геологии подтверждены для PDF.",
                        "ГИС және геология бақылаулары PDF үшін расталды.",
                        "Combined GIS and geology observations confirmed for PDF.",
                    ))
                    return
                if word_selection is not None:
                    if validated_gis_bounds(notify=False) != bounds:
                        raise ValueError("Selected gas interval changed before Word handoff")
                    verified_gis_geology_handoff(
                        session, report, self._build_current_gis_gas_report(), word_selection,
                        source_key=source_key, target="word",
                    )
                    self._geology_word_field_selection = None
                    self._geology_word_evidence = ()
                    self._geology_word_source_key = None
                    self._gis_word_selection = word_selection
                    include_word.setText(word_caption)
                    confirm_word_field.setText(word_field_caption)
                    word_gis_status.setText(self._text(
                        "Совместные наблюдения ГИС и геологии подтверждены для Word.",
                        "ГИС және геология бақылаулары Word үшін расталды.",
                        "Combined GIS and geology observations confirmed for Word.",
                    ))
                    return
                if selection is None:
                    return
                if validated_gis_bounds(notify=False) != bounds:
                    raise ValueError("Selected gas interval changed before HTML handoff")
                html = confirmed_gis_geology_evidence_html(
                    session, report, self._build_current_gis_gas_report(), selection,
                    self._report_output_language(), source_key=source_key,
                )
                if self._geology_evidence_dialog is dialog:
                    viewer.setHtml(html)
            except (ValueError, RuntimeError, TypeError, OverflowError):
                if preview.confirmed_word_selection is not None:
                    self._gis_word_selection = None
                    word_gis_status.clear()
                if preview.confirmed_pdf_selection is not None:
                    self._gis_pdf_selection = None
                    pdf_gis_status.clear()
                if preview.confirmed_excel_selection is not None:
                    self._gis_excel_selection = None
                    excel_gis_status.clear()
                if preview.confirmed_print_selection is not None:
                    self._gis_print_selection = None
                    print_gis_status.clear()
                if self._geology_evidence_dialog is dialog:
                    viewer.setPlainText(self._text(
                        "Источник изменился. Подтвердите наблюдения заново.",
                        "Дереккөз өзгерді. Бақылауларды қайта растаңыз.",
                        "Source changed. Confirm the observations again.",
                    ))
            finally:
                preview.deleteLater()

        # Field-by-field MD detail is an explicitly chosen read-only preview.
        # Export approvals still refer to the complete verified evidence snapshot.
        field_choice = QComboBox(dialog)
        field_choice.setObjectName("interpretation-geology-measured-field-preview")
        field_choice.addItem(self._text(
            "Без детализации по отдельным измерениям",
            "Жеке өлшемдер бойынша егжей-тегжейсіз",
            "No individual field details",
        ), None)
        for title, field in selectable_geology_evidence_fields(self._report_output_language()):
            field_choice.addItem(title, field)
        layout.addWidget(field_choice)
        layout.addWidget(QLabel(self._text(
            "Детализация — предпросмотр; для подписанного PDF поле подтверждается отдельно.",
            "Өлшемдер — алдын ала қарау; қол қойылған PDF үшін өріс бөлек расталады.",
            "Field details are preview-only until separately confirmed for signed PDF.",
        ), dialog))
        viewer = QTextBrowser(dialog)
        viewer.setObjectName("interpretation-geology-evidence-content")
        layout.addWidget(viewer)
        confirm_field_caption = self._text(
            "Подтвердить поле для HTML-отчёта",
            "Өлшемді HTML есебі үшін растау",
            "Confirm field for report HTML",
        )
        confirm_field = QPushButton(confirm_field_caption, dialog)
        confirm_field.setObjectName("interpretation-geology-confirm-field-html")
        confirm_field.setEnabled(False)
        layout.addWidget(confirm_field)
        include_pdf = QPushButton(
            self._text(
                "Включить выбранные наблюдения в PDF",
                "Таңдалған бақылауларды PDF-ке енгізу",
                "Include selected observations in PDF",
            ),
            dialog,
        )
        include_pdf.setObjectName("interpretation-geology-include-in-pdf")
        layout.addWidget(include_pdf)
        pdf_field_caption = self._text(
            "Подтвердить измеренное поле для подписанного PDF",
            "Қол қойылған PDF үшін өлшенген өрісті растау",
            "Confirm measured field for signed PDF",
        )
        confirm_pdf_field = QPushButton(pdf_field_caption, dialog)
        confirm_pdf_field.setObjectName("interpretation-geology-confirm-field-pdf")
        confirm_pdf_field.setEnabled(False)
        layout.addWidget(confirm_pdf_field)
        word_caption = self._text(
            "Включить выбранные наблюдения в Word",
            "Таңдалған бақылауларды Word-қа енгізу",
            "Include selected observations in Word",
        )
        include_word = QPushButton(word_caption, dialog)
        include_word.setObjectName("interpretation-geology-include-in-word")
        layout.addWidget(include_word)
        word_field_caption = self._text(
            "Подтвердить измеренное поле для Word",
            "Word үшін өлшенген өрісті растау",
            "Confirm measured field for Word",
        )
        confirm_word_field = QPushButton(word_field_caption, dialog)
        confirm_word_field.setObjectName("interpretation-geology-confirm-field-word")
        confirm_word_field.setEnabled(False)
        layout.addWidget(confirm_word_field)
        excel_caption = self._text(
            "Включить выбранные наблюдения в Excel",
            "Таңдалған бақылауларды Excel-ге енгізу",
            "Include selected observations in Excel",
        )
        include_excel = QPushButton(excel_caption, dialog)
        include_excel.setObjectName("interpretation-geology-include-in-excel")
        layout.addWidget(include_excel)
        excel_field_caption = self._text(
            "Подтвердить измеренное поле для Excel",
            "Excel үшін өлшенген өрісті растау",
            "Confirm measured field for Excel",
        )
        confirm_excel_field = QPushButton(excel_field_caption, dialog)
        confirm_excel_field.setObjectName("interpretation-geology-confirm-field-excel")
        confirm_excel_field.setEnabled(False)
        layout.addWidget(confirm_excel_field)
        print_caption = self._text(
            "Включить выбранные наблюдения в печать",
            "Таңдалған бақылауларды басып шығаруға енгізу",
            "Include selected observations in printing",
        )
        include_print = QPushButton(print_caption, dialog)
        include_print.setObjectName("interpretation-geology-include-in-print")
        layout.addWidget(include_print)
        print_field_caption = self._text(
            "Подтвердить измеренное поле для печати",
            "Басып шығару үшін өлшенген өрісті растау",
            "Confirm measured field for printing",
        )
        confirm_print_field = QPushButton(print_field_caption, dialog)
        confirm_print_field.setObjectName("interpretation-geology-confirm-field-print")
        confirm_print_field.setEnabled(False)
        layout.addWidget(confirm_print_field)
        self._geology_evidence_dialog = dialog

        def update_candidate(index: int) -> None:
            if self._geology_evidence_dialog is not dialog:
                return
            # Each output requires its own approval of this exact interval.
            self._geology_html_field_selection = None
            self._geology_pdf_field_selection = None
            self._geology_word_field_selection = None
            self._gis_word_selection = None
            word_gis_status.clear()
            self._gis_pdf_selection = None
            pdf_gis_status.clear()
            self._gis_excel_selection = None
            excel_gis_status.clear()
            self._gis_print_selection = None
            print_gis_status.clear()
            self._geology_excel_field_selection = None
            self._geology_print_field_selection = None
            confirm_field.setText(confirm_field_caption)
            confirm_field.setEnabled(field_choice.currentData() is not None)
            confirm_pdf_field.setText(pdf_field_caption)
            confirm_pdf_field.setEnabled(field_choice.currentData() is not None)
            self._geology_word_evidence = ()
            self._geology_word_source_key = None
            include_word.setText(word_caption)
            confirm_word_field.setText(word_field_caption)
            confirm_word_field.setEnabled(field_choice.currentData() is not None)
            self._geology_excel_evidence = ()
            self._geology_excel_source_key = None
            include_excel.setText(excel_caption)
            confirm_excel_field.setText(excel_field_caption)
            confirm_excel_field.setEnabled(field_choice.currentData() is not None)
            self._geology_print_evidence = ()
            self._geology_print_source_key = None
            include_print.setText(print_caption)
            confirm_print_field.setText(print_field_caption)
            confirm_print_field.setEnabled(field_choice.currentData() is not None)
            self._geology_pdf_evidence = ()
            self._geology_pdf_source_key = None
            include_pdf.setText(self._text(
                "Включить выбранные наблюдения в PDF",
                "Таңдалған бақылауларды PDF-ке енгізу",
                "Include selected observations in PDF",
            ))
            if not 0 <= index < len(report.candidates):
                return
            if (
                session.current_well is not well
                or session.current_dataset is not dataset
                or self._method_comparison_source_key(report) != source_key
                or build_report_geology_snapshot(session).geology_sha256 != geology_digest
            ):
                self._clear_geology_evidence()
                return
            candidate = report.candidates[index]
            try:
                evidence = correlate_gas_interval_with_well_geology(
                    session,
                    top_depth=candidate.top_depth,
                    bottom_depth=candidate.bottom_depth,
                )
                selected_field = field_choice.currentData()
                preview_fields = () if selected_field is None else (selected_field,)
                html = geology_interval_evidence_html(
                    evidence, self._report_output_language(), fields=preview_fields,
                )
            except ValueError as exc:
                html = f"<p>{escape(str(exc))}</p>"
            viewer.setHtml(html)

        def approve_observations(output: Literal["pdf", "word", "excel", "print"] = "pdf") -> None:
            if self._geology_evidence_dialog is not dialog:
                return
            if (
                session.current_well is not well
                or session.current_dataset is not dataset
                or self._method_comparison_source_key(report) != source_key
                or build_report_geology_snapshot(session).geology_sha256 != geology_digest
            ):
                self._clear_geology_evidence()
                return
            index = selector.currentIndex()
            if not 0 <= index < len(report.candidates):
                return
            candidate = report.candidates[index]
            try:
                observed = correlate_gas_interval_with_well_geology(
                    session,
                    top_depth=candidate.top_depth,
                    bottom_depth=candidate.bottom_depth,
                )
                verified_session_geology_evidence(
                    session, report, (observed,),
                )
            except ValueError as exc:
                viewer.setHtml(f"<p>{escape(str(exc))}</p>")
                self._geology_pdf_evidence = ()
                self._geology_pdf_source_key = None
                self._geology_pdf_field_selection = None
                self._geology_word_field_selection = None
                self._gis_word_selection = None
                word_gis_status.clear()
                self._gis_pdf_selection = None
                pdf_gis_status.clear()
                self._gis_excel_selection = None
                excel_gis_status.clear()
                self._gis_print_selection = None
                print_gis_status.clear()
                self._geology_word_evidence = ()
                self._geology_word_source_key = None
                self._geology_excel_field_selection = None
                self._geology_excel_evidence = ()
                self._geology_excel_source_key = None
                self._geology_print_field_selection = None
                self._geology_print_evidence = ()
                self._geology_print_source_key = None
                return
            if output == "print":
                self._gis_print_selection = None
                print_gis_status.clear()
                self._geology_print_field_selection = None
                confirm_print_field.setText(print_field_caption)
                self._geology_print_evidence = (observed,)
                self._geology_print_source_key = source_key
                include_print.setText(self._text(
                    "Наблюдения выбраны для печати",
                    "Бақылаулар басып шығару үшін таңдалды",
                    "Observations selected for printing",
                ))
                return
            if output == "excel":
                self._gis_excel_selection = None
                excel_gis_status.clear()
                self._geology_excel_field_selection = None
                confirm_excel_field.setText(excel_field_caption)
                self._geology_excel_evidence = (observed,)
                self._geology_excel_source_key = source_key
                include_excel.setText(self._text(
                    "Наблюдения выбраны для Excel",
                    "Бақылаулар Excel үшін таңдалды",
                    "Observations selected for Excel",
                ))
                return
            if output == "word":
                self._gis_word_selection = None
                word_gis_status.clear()
                self._geology_word_field_selection = None
                confirm_word_field.setText(word_field_caption)
                self._geology_word_evidence = (observed,)
                self._geology_word_source_key = source_key
                include_word.setText(self._text(
                    "Наблюдения выбраны для Word",
                    "Бақылаулар Word үшін таңдалды",
                    "Observations selected for Word",
                ))
                return
            self._gis_pdf_selection = None
            pdf_gis_status.clear()
            self._geology_pdf_field_selection = None
            confirm_pdf_field.setText(pdf_field_caption)
            self._geology_pdf_evidence = (observed,)
            self._geology_pdf_source_key = source_key
            include_pdf.setText(self._text(
                "Наблюдения выбраны для следующего PDF",
                "Бақылаулар келесі PDF үшін таңдалды",
                "Observations selected for next PDF",
            ))

        def confirm_field_html() -> None:
            # This only confirms the field for source-bound report HTML preview.
            # PDF/Word/Excel/print approvals remain separate and unchanged.
            if self._geology_evidence_dialog is not dialog:
                return
            field = field_choice.currentData()
            index = selector.currentIndex()
            if field is None or not 0 <= index < len(report.candidates):
                return
            if (
                session.current_well is not well
                or session.current_dataset is not dataset
                or self._method_comparison_source_key(report) != source_key
                or build_report_geology_snapshot(session).geology_sha256 != geology_digest
            ):
                self._clear_geology_evidence()
                return
            candidate = report.candidates[index]
            try:
                observed = correlate_gas_interval_with_well_geology(
                    session,
                    top_depth=candidate.top_depth,
                    bottom_depth=candidate.bottom_depth,
                )
                self._geology_html_field_selection = confirm_geology_field_selection(
                    session,
                    report,
                    (observed,),
                    (field,),
                    source_key=source_key,
                )
                html = self._confirmed_geology_field_html_for_handoff(report)
            except ValueError as exc:
                self._geology_html_field_selection = None
                if self._geology_evidence_dialog is dialog:
                    viewer.setHtml(f"<p>{escape(str(exc))}</p>")
                return
            viewer.setHtml(html)
            confirm_field.setText(self._text(
                "Поле подтверждено для HTML-предпросмотра",
                "Өлшем HTML алдын ала қарау үшін расталды",
                "Field confirmed for HTML preview",
            ))

        def confirm_field_pdf() -> None:
            # Separate opt-in from observation-only PDF and HTML approval.
            if self._geology_evidence_dialog is not dialog:
                return
            field = field_choice.currentData()
            index = selector.currentIndex()
            if field is None or not 0 <= index < len(report.candidates):
                return
            if (
                session.current_well is not well
                or session.current_dataset is not dataset
                or self._method_comparison_source_key(report) != source_key
                or build_report_geology_snapshot(session).geology_sha256 != geology_digest
            ):
                self._clear_geology_evidence()
                return
            candidate = report.candidates[index]
            try:
                observed = correlate_gas_interval_with_well_geology(
                    session,
                    top_depth=candidate.top_depth,
                    bottom_depth=candidate.bottom_depth,
                )
                approved = confirm_geology_field_selection(
                    session, report, (observed,), (field,), source_key=source_key,
                )
                verified_geology_field_html_handoff(
                    session, report, approved, source_key=source_key,
                )
            except ValueError as exc:
                self._geology_pdf_field_selection = None
                if self._geology_evidence_dialog is dialog:
                    viewer.setHtml(f"<p>{escape(str(exc))}</p>")
                return
            self._geology_pdf_evidence = ()
            self._geology_pdf_source_key = None
            include_pdf.setText(self._text(
                "Включить выбранные наблюдения в PDF",
                "Таңдалған бақылауларды PDF-ке енгізу",
                "Include selected observations in PDF",
            ))
            self._gis_pdf_selection = None
            pdf_gis_status.clear()
            self._geology_pdf_field_selection = approved
            confirm_pdf_field.setText(self._text(
                "Поле подтверждено для следующего подписанного PDF",
                "Өріс келесі қол қойылған PDF үшін расталды",
                "Field confirmed for next signed PDF",
            ))

        def confirm_field_word() -> None:
            # The Word field opt-in is independent of PDF/HTML/observation approvals.
            if self._geology_evidence_dialog is not dialog:
                return
            field = field_choice.currentData()
            index = selector.currentIndex()
            if field is None or not 0 <= index < len(report.candidates):
                return
            if (
                session.current_well is not well
                or session.current_dataset is not dataset
                or self._method_comparison_source_key(report) != source_key
                or build_report_geology_snapshot(session).geology_sha256 != geology_digest
            ):
                self._clear_geology_evidence()
                return
            candidate = report.candidates[index]
            try:
                observed = correlate_gas_interval_with_well_geology(
                    session,
                    top_depth=candidate.top_depth,
                    bottom_depth=candidate.bottom_depth,
                )
                approved = confirm_geology_field_selection(
                    session, report, (observed,), (field,), source_key=source_key,
                )
                verified_geology_field_html_handoff(
                    session, report, approved, source_key=source_key,
                )
            except ValueError as exc:
                self._geology_word_field_selection = None
                if self._geology_evidence_dialog is dialog:
                    viewer.setHtml(f"<p>{escape(str(exc))}</p>")
                return
            self._gis_word_selection = None
            word_gis_status.clear()
            self._geology_word_evidence = ()
            self._geology_word_source_key = None
            include_word.setText(word_caption)
            self._geology_word_field_selection = approved
            confirm_word_field.setText(self._text(
                "Поле подтверждено для следующего Word",
                "Өріс келесі Word үшін расталды",
                "Field confirmed for next Word",
            ))

        def confirm_field_excel() -> None:
            # Excel field opt-in is separate from PDF, Word and observations.
            if self._geology_evidence_dialog is not dialog:
                return
            field = field_choice.currentData()
            index = selector.currentIndex()
            if field is None or not 0 <= index < len(report.candidates):
                return
            if (
                session.current_well is not well
                or session.current_dataset is not dataset
                or self._method_comparison_source_key(report) != source_key
                or build_report_geology_snapshot(session).geology_sha256 != geology_digest
            ):
                self._clear_geology_evidence()
                return
            candidate = report.candidates[index]
            try:
                observed = correlate_gas_interval_with_well_geology(
                    session,
                    top_depth=candidate.top_depth,
                    bottom_depth=candidate.bottom_depth,
                )
                approved = confirm_geology_field_selection(
                    session, report, (observed,), (field,), source_key=source_key,
                )
                verified_geology_field_html_handoff(
                    session, report, approved, source_key=source_key,
                )
            except ValueError as exc:
                self._geology_excel_field_selection = None
                if self._geology_evidence_dialog is dialog:
                    viewer.setHtml(f"<p>{escape(str(exc))}</p>")
                return
            self._gis_excel_selection = None
            excel_gis_status.clear()
            self._geology_excel_evidence = ()
            self._geology_excel_source_key = None
            include_excel.setText(excel_caption)
            self._geology_excel_field_selection = approved
            confirm_excel_field.setText(self._text(
                "Поле подтверждено для следующего Excel",
                "Өріс келесі Excel үшін расталды",
                "Field confirmed for next Excel",
            ))

        def confirm_field_print() -> None:
            # Physical printing is an independent explicit approval.
            if self._geology_evidence_dialog is not dialog:
                return
            field = field_choice.currentData()
            index = selector.currentIndex()
            if field is None or not 0 <= index < len(report.candidates):
                return
            if (
                session.current_well is not well
                or session.current_dataset is not dataset
                or self._method_comparison_source_key(report) != source_key
                or build_report_geology_snapshot(session).geology_sha256 != geology_digest
            ):
                self._clear_geology_evidence()
                return
            candidate = report.candidates[index]
            try:
                observed = correlate_gas_interval_with_well_geology(
                    session,
                    top_depth=candidate.top_depth,
                    bottom_depth=candidate.bottom_depth,
                )
                approved = confirm_geology_field_selection(
                    session, report, (observed,), (field,), source_key=source_key,
                )
                verified_geology_field_html_handoff(
                    session, report, approved, source_key=source_key,
                )
            except ValueError as exc:
                self._geology_print_field_selection = None
                if self._geology_evidence_dialog is dialog:
                    viewer.setHtml(f"<p>{escape(str(exc))}</p>")
                return
            self._gis_print_selection = None
            print_gis_status.clear()
            self._geology_print_evidence = ()
            self._geology_print_source_key = None
            include_print.setText(print_caption)
            self._geology_print_field_selection = approved
            confirm_print_field.setText(self._text(
                "Поле подтверждено для следующей печати",
                "Өріс келесі басып шығару үшін расталды",
                "Field confirmed for next print",
            ))

        self._geology_evidence_connections = [
            gis_button.clicked.connect(review_gis),
            combined_button.clicked.connect(review_combined),
            confirm_field.clicked.connect(confirm_field_html),
            confirm_pdf_field.clicked.connect(confirm_field_pdf),
            confirm_word_field.clicked.connect(confirm_field_word),
            confirm_excel_field.clicked.connect(confirm_field_excel),
            confirm_print_field.clicked.connect(confirm_field_print),
            include_pdf.clicked.connect(lambda: approve_observations()),
            include_word.clicked.connect(lambda: approve_observations("word")),
            include_excel.clicked.connect(lambda: approve_observations("excel")),
            include_print.clicked.connect(lambda: approve_observations("print")),
            selector.currentIndexChanged.connect(update_candidate),
            field_choice.currentIndexChanged.connect(
                lambda _index: update_candidate(selector.currentIndex())
            ),
        ]
        update_candidate(0)
        if self._geology_evidence_dialog is dialog:
            dialog.resize(960, 580)
            dialog.show()

    def _export_xlsx(self) -> None:
        report = self._require_report()
        if report is None:
            return
        dataset = self.controller.session.current_dataset
        if dataset is None:
            return
        target = self._choose_target(".xlsx", "Excel (*.xlsx)")
        if target is None:
            return
        try:
            with self._report_export_progress(
                self._text(
                    "Формируется Excel-отчёт…",
                    "Excel есебі құрылуда…",
                    "Building Excel report…",
                )
            ):
                exported = export_hydrocarbon_interpretation_xlsx(
                    report,
                    dataset,
                    target,
                    language=self._report_output_language(),
                    overwrite=target.exists(),
                    progress=self._update_report_export_progress,
                )
        except (OSError, FileExistsError, HydrocarbonInterpretationExportError) as exc:
            self._show_export_error(exc)
            return
        self._show_export_success(exported)

    def _export_docx(self) -> None:
        report = self._require_report()
        if report is None:
            return
        dataset = self.controller.session.current_dataset
        if dataset is None:
            return
        target = self._choose_target(".docx", "Word (*.docx)")
        if target is None:
            return
        comparisons = self._method_comparisons_for_export(report)
        # Keep legacy exporter kwargs bit-for-bit when the user never compared.
        word_exporter = (
            partial(export_hydrocarbon_interpretation_docx, method_comparisons=comparisons)
            if comparisons else export_hydrocarbon_interpretation_docx
        )
        try:
            with self._report_export_progress(
                self._text(
                    "Формируется Word-отчёт…",
                    "Word есебі құрылуда…",
                    "Building Word report…",
                )
            ):
                exported = word_exporter(
                    report,
                    target,
                    dataset=dataset,
                    language=self._report_output_language(),
                    overwrite=target.exists(),
                    progress=self._update_report_export_progress,
                    orientation=self.word_orientation.currentData() or "portrait",
                )
        except (OSError, FileExistsError, HydrocarbonInterpretationExportError) as exc:
            self._show_export_error(exc)
            return
        self._show_export_success(exported)

    def _export_presentation_pdf(self) -> None:
        self._export_presentation("interactive_pdf")

    def _export_presentation_pptx(self) -> None:
        self._export_presentation("pptx")

    def _export_presentation(self, presentation_target: PresentationTarget) -> None:
        """Share the explicit selection and live-review flow; never reuse consent across formats."""
        original = self.report
        if (
            self._export_in_progress or original is None
            or self._is_mixture_mode() or original.report_profile != "standard"
        ):
            return
        session = self.controller.session
        dataset = session.current_dataset
        if dataset is None:
            return
        language = self._report_output_language()
        mode = self._report_mode()
        threshold = self.threshold.value()
        analysis = self.controller.depth_interval

        def current() -> bool:
            return (
                self.report is original and self.controller.session is session
                and self._report_mode() == mode and self.threshold.value() == threshold
                and self.controller.depth_interval == analysis
                and self._report_output_language() == language
            )

        try:
            source = build_presentation_candidate_report(session, threshold=threshold, depth_interval=analysis)
            report = source.report
            if (
                report.candidates != original.candidates or report.dataset_id != original.dataset_id
                or report.manual_intervals != original.manual_intervals
                or report.analysis_depth_interval != original.analysis_depth_interval
                or report.threshold != original.threshold
                or report.depth_axis_id != original.depth_axis_id
            ):
                raise ValueError("Refresh the interpretation report before exporting")
            full_range = resolve_report_depth_range("", dataset, language=language)
            depth_range = analysis or DepthInterval(full_range.top_depth, full_range.bottom_depth)
            catalog = build_presentation_interval_catalog(report, depth_range)
            composition = session.report_compositions.get(dataset.dataset_id)
            annotation_review = (
                prepare_presentation_annotation_catalog_review(
                    session, report, target=presentation_target, depth_range=depth_range,
                    language=language.value,
                ) if composition is not None and composition.annotations else None
            )
            annotations = annotation_review.selection.objects if annotation_review is not None else ()
            dialog = PresentationSelectionDialog(
                self, catalog, self.language, annotations, target=presentation_target,
            )
            selected = dialog.exec_and_select()
            if selected is None:
                return
            if not current():
                raise ValueError("The active report changed during presentation selection")
            annotation_ids = tuple(
                item.removeprefix("annotation:") for item in selected if item.startswith("annotation:")
            )
            interval_ids = tuple(item for item in selected if not item.startswith("annotation:"))
            if annotation_ids:
                offered_ids = {annotation.annotation_id for annotation in annotations}
                if annotation_review is None or not set(annotation_ids) <= offered_ids:
                    raise ValueError("Selected annotation was not offered for review")
                validate_presentation_annotation_catalog_review(session, report, annotation_review)
            point_requests: tuple[PresentationPointRequest, ...] = ()
            points = tuple(
                item for item in annotations
                if item.annotation_id in annotation_ids and item.anchor is ReportAnnotationAnchor.DEPTH
            )
            if points:
                measurement_source = capture_presentation_measurement_source(session, report)
                choices = presentation_point_curve_choices(session, report, measurement_source)
                if choices:
                    channel_dialog = PresentationPointChannelsDialog(
                        self, points, choices, catalog.depth_unit, self.language,
                    )
                    requests = channel_dialog.exec_and_select()
                    if requests is None:
                        return
                    point_requests = requests
                    if not current():
                        raise ValueError("The active report changed during point channel selection")
                    validate_presentation_measurement_source(session, report, measurement_source)
                    if annotation_review is None:
                        raise ValueError("Point annotation review is missing")
                    validate_presentation_annotation_catalog_review(session, report, annotation_review)
            review = prepare_presentation_content_review(
                session, report, target=presentation_target, depth_range=depth_range,
                language=language.value, interval_ids=interval_ids, annotation_ids=annotation_ids,
                point_requests=point_requests, candidate_report=source,
            )
            approved = confirm_presentation_content(session, report, review)

            def active_approval() -> ConfirmedPresentationContent | None:
                return approved if current() else None

            alignment: ConfirmedPresentationLegacyAlignment | None = None
            alignment_review = prepare_presentation_legacy_alignment(
                session, report, approved, active_content=active_approval(), target=presentation_target,
            )
            if alignment_review.data.rows:
                alignment_dialog = PresentationLegacyAlignmentDialog(
                    self, alignment_review.data, review.data, self.language,
                )
                if not alignment_dialog.exec_and_confirm():
                    return
                alignment = confirm_presentation_legacy_alignment(
                    session, report, alignment_review, active_content=active_approval(),
                    target=presentation_target,
                    accepted_object_ids=tuple(row.object_id for row in alignment_review.data.rows),
                )

            def active_alignment() -> ConfirmedPresentationLegacyAlignment | None:
                return alignment if current() else None

            pptx = presentation_target == "pptx"
            selection = self._choose_signed_target(
                ".pptx" if pptx else ".pdf",
                "PowerPoint (*.pptx)" if pptx else "PDF (*.pdf)",
                report_stem="interpretation_presentation" if pptx else "interpretation_interactive",
            )
            if selection is None:
                return
            target, consent = selection
            title = ("PowerPoint" if pptx else {
                AppLanguage.RU: "Интерактивный PDF",
                AppLanguage.KK: "Интерактивті PDF",
                AppLanguage.EN: "Interactive PDF",
            }[language])
            progress_title = (self._text("Формируется презентация PPTX…", "PPTX презентациясы құрылуда…",
                                         "Building PPTX presentation…") if pptx else self.presentation_pdf_button.text())
            exporter = export_static_presentation_pptx if pptx else export_static_presentation_pdf
            with self._report_export_progress(progress_title):
                result = exporter(
                    target, session, report, approved, get_active_confirmation=active_approval,
                    report_source=source, report_name=f"{title} — {report.well_name}",
                    legacy_alignment=alignment, get_active_legacy_alignment=active_alignment,
                    overwrite=bool(consent.existing_paths), consent=consent,
                )
        except (OSError, RuntimeError, ValueError) as exc:
            self._show_export_error(exc)
            return
        self._show_export_success(result.output_paths[0])

    def _export_pdf(self) -> None:
        report = self._require_any_report()
        if report is None:
            return
        target = self._choose_target(".pdf", "PDF (*.pdf)")
        if target is None:
            return
        try:
            with self._report_export_progress(
                self._text(
                    "Формируется PDF-отчёт…",
                    "PDF есебі құрылуда…",
                    "Building PDF report…",
                )
            ):
                if isinstance(report, GasMixtureRampReport):
                    exported = export_gas_mixture_ramp_pdf(
                        report,
                        target,
                        language=self._report_output_language(),
                        include_chart=self._report_mode() == "mixture_chart",
                        overwrite=target.exists(),
                    )
                else:
                    exported = export_hydrocarbon_interpretation_pdf(
                        report,
                        target,
                        language=self._report_output_language(),
                        dataset=self.controller.session.current_dataset,
                        overwrite=target.exists(),
                    )
        except (
            OSError,
            FileExistsError,
            GasMixtureRampReportError,
            HydrocarbonInterpretationPdfError,
        ) as exc:
            self._show_export_error(exc)
            return
        self._show_export_success(exported)

    def _report_output_language(self) -> AppLanguage:
        value = self.report_output_language.currentData()
        try:
            return AppLanguage(value)
        except (ValueError, TypeError):
            return self.language

    def _mark_report_output_language_explicit(self, _index: int) -> None:
        self._report_output_language_explicit = True

    def _apply_output_language(self) -> None:
        self._clear_method_comparison()
        self._clear_geology_evidence()
        self._report_output_language_explicit = True
        if self._is_mixture_mode():
            self._apply_ramp_preview()
        elif self.report is not None:
            chart_preview = getattr(self, "_apply_chart_preview", None)
            if callable(chart_preview):
                chart_preview()
            else:
                self.preview.setHtml(hydrocarbon_interpretation_html(
                    self.report, self._report_output_language(),
                ))

    def _apply_ramp_preview(self) -> None:
        if self.gas_mixture_report is not None and self._is_mixture_mode():
            self.preview.setHtml(gas_mixture_ramp_html(
                self.gas_mixture_report, self._report_output_language(),
                include_chart=self._report_mode() == "mixture_chart",
            ))

    def _print_report(self) -> None:
        report = self._require_any_report()
        if report is None:
            return
        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        if isinstance(report, GasMixtureRampReport) and self._report_mode() == "mixture_chart":
            printer.setPageOrientation(QPageLayout.Orientation.Landscape)
        dialog = QPrintDialog(printer, self)
        dialog.setWindowTitle(self.tab_title(self.language))
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        if isinstance(report, GasMixtureRampReport):
            try:
                render_gas_mixture_ramp_report(
                    printer, report, language=self._report_output_language(),
                    include_chart=self._report_mode() == "mixture_chart",
                )
            except (RuntimeError, GasMixtureRampReportError) as exc:
                self._show_export_error(exc)
            return
        document = QTextDocument()
        document.setHtml(self._hydrocarbon_print_html(report))
        document.print_(printer)

    def _choose_target(
        self, suffix: str, file_filter: str, *, report_stem: str | None = None,
    ) -> Path | None:
        selection = self._choose_target_with_overwrite(suffix, file_filter, report_stem=report_stem)
        return selection[0] if selection is not None else None

    def _choose_output_path(
        self, suffix: str, file_filter: str, *, report_stem: str | None = None,
    ) -> Path | None:
        report = self._require_any_report()
        if report is None:
            return None
        safe_well = "".join(
            character if character.isalnum() or character in "-_" else "_"
            for character in report.well_name
        ).strip("_")
        report_stem = report_stem or (
            "gas-mixture-ramp"
            if isinstance(report, GasMixtureRampReport)
            else "mud-gas-interpretation"
        )
        filename, _ = QFileDialog.getSaveFileName(
            self,
            self._text(
                "Сохранить готовый отчёт",
                "Дайын есепті сақтау",
                "Save completed report",
            ),
            str(Path.cwd() / f"{safe_well or 'well'}-{report_stem}{suffix}"),
            file_filter,
        )
        if not filename:
            return None
        target = Path(filename)
        if target.suffix.casefold() != suffix:
            target = target.with_suffix(suffix)
        return target

    def _choose_signed_target(
        self, suffix: str, file_filter: str, *, report_stem: str | None = None,
    ) -> tuple[Path, ReportOverwriteConsent] | None:
        target = self._choose_output_path(suffix, file_filter, report_stem=report_stem)
        if target is None:
            return None
        consent = confirm_report_overwrite(
            self, target, language=self.language, title=self.tab_title(self.language),
            single_file_only=True,
        )
        return (target, consent) if consent is not None else None

    def _choose_target_with_overwrite(
        self, suffix: str, file_filter: str, *, report_stem: str | None = None,
    ) -> tuple[Path, bool] | None:
        """Keep the actual overwrite decision; a newly appearing file is not consent."""
        target = self._choose_output_path(suffix, file_filter, report_stem=report_stem)
        if target is None:
            return None
        overwrite = target.exists()
        if overwrite:
            answer = QMessageBox.question(
                self,
                self.tab_title(self.language),
                self._text(
                    f"Файл {target.name} существует. Заменить?",
                    f"{target.name} файлы бар. Ауыстыру керек пе?",
                    f"{target.name} already exists. Replace it?",
                ),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return None
        return target, overwrite

    def _hydrocarbon_print_html(
        self,
        report: HydrocarbonInterpretationReport,
    ) -> str:
        dataset = self.controller.session.current_dataset
        if dataset is None:
            return hydrocarbon_interpretation_html(report, self._report_output_language())
        from geoworkbench.printing.hydrocarbon_interpretation_chart_front import (
            hydrocarbon_interpretation_html_with_front_chart,
        )

        return hydrocarbon_interpretation_html_with_front_chart(
            report,
            dataset,
            self._report_output_language(),
        )

    @contextmanager
    def _report_export_progress(self, message: str) -> Iterator[None]:
        self._export_in_progress = True
        self.export_progress.setRange(0, 0)
        self.export_progress.setFormat(message)
        self.export_progress.show()
        self.status.setText(message)
        self._set_exports_enabled(False)
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        QApplication.processEvents()
        try:
            yield
        finally:
            QApplication.restoreOverrideCursor()
            self.export_progress.hide()
            self.export_progress.setRange(0, 0)
            self._export_in_progress = False
            self._set_exports_enabled((self.gas_mixture_report if self._is_mixture_mode() else self.report) is not None)
            QApplication.processEvents()

    def _update_report_export_progress(
        self,
        stage: str,
        current: int,
        total: int,
    ) -> None:
        safe_total = max(1, int(total))
        safe_current = min(safe_total, max(0, int(current)))
        self.export_progress.setRange(0, safe_total)
        self.export_progress.setValue(safe_current)
        self.export_progress.setFormat(f"{stage} — %p%")
        self.status.setText(stage)
        QApplication.processEvents()

    def _require_report(self) -> HydrocarbonInterpretationReport | None:
        if self.report is None:
            QMessageBox.information(
                self,
                self.tab_title(self.language),
                self._text(
                    "Сначала откройте набор данных.",
                    "Алдымен деректер жинағын ашыңыз.",
                    "Open a dataset first.",
                ),
            )
        return self.report

    def _set_exports_enabled(self, enabled: bool) -> None:
        if self._export_in_progress:
            enabled = False
        tabular = enabled and self.report is not None
        self.xlsx_button.setEnabled(tabular)
        self.docx_button.setEnabled(tabular)
        self.pdf_button.setEnabled(enabled)
        presentation_enabled = (
            enabled and not self._is_mixture_mode()
            and self.report is not None and self.report.report_profile == "standard"
        )
        self.presentation_pdf_button.setEnabled(presentation_enabled)
        self.presentation_pptx_button.setEnabled(presentation_enabled)
        self.print_button.setEnabled(enabled)

    def _show_export_error(self, error: Exception) -> None:
        message = report_overwrite_error_text(error, self.language)
        self.status.setText(
            self._text(
                f"Ошибка формирования отчёта: {message}",
                f"Есепті құру қатесі: {message}",
                f"Report generation failed: {message}",
            )
        )
        QMessageBox.critical(self, self.tab_title(self.language), message)

    def _show_export_success(self, path: Path) -> None:
        self.status.setText(
            self._text(
                f"Отчёт готов: {path}",
                f"Есеп дайын: {path}",
                f"Report ready: {path}",
            )
        )
        answer = QMessageBox.question(
            self,
            self.tab_title(self.language),
            self._text(
                f"Отчёт готов и сохранён:\n{path}\n\nОткрыть сейчас?",
                f"Есеп дайын және сақталды:\n{path}\n\nҚазір ашу керек пе?",
                f"The report is ready and saved:\n{path}\n\nOpen it now?",
            ),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
        )
        if answer == QMessageBox.StandardButton.Yes:
            opened = QDesktopServices.openUrl(QUrl.fromLocalFile(str(path.resolve())))
            if not opened:
                QMessageBox.warning(
                    self,
                    self.tab_title(self.language),
                    self._text(
                        "Не удалось открыть файл автоматически.",
                        "Файлды автоматты түрде ашу мүмкін болмады.",
                        "The file could not be opened automatically.",
                    ),
                )

    def _text(self, ru: str, kk: str, en: str) -> str:
        return {AppLanguage.RU: ru, AppLanguage.KK: kk, AppLanguage.EN: en}[self.language]

    def set_language(self, language: AppLanguage) -> None:
        self.language = language
        if not self._report_output_language_explicit:
            index = self.report_output_language.findData(language)
            if index >= 0:
                # An application-language change is not a manual output-language choice.
                signals_were_blocked = self.report_output_language.blockSignals(True)
                try:
                    self.report_output_language.setCurrentIndex(index)
                finally:
                    self.report_output_language.blockSignals(signals_were_blocked)
        self._retranslate()
        self.refresh()

    def _retranslate(self) -> None:
        self.presentation_pdf_button.setText(self._text("Интерактивный PDF…", "Интерактивті PDF…", "Interactive PDF…"))
        self.presentation_pdf_button.setToolTip(self._text(
            "Выбрать кандидатные интервалы стандартного отчёта для PDF с переходами.",
            "Сілтемелері бар PDF үшін стандартты есептің кандидат аралықтарын таңдау.",
            "Select candidate intervals from the standard report for a PDF with navigation.",
        ))
        self.presentation_pptx_button.setText("PowerPoint (.pptx)…")
        self.presentation_pptx_button.setAccessibleName(self._text(
            "Экспорт презентации PowerPoint с переходами",
            "Сілтемелері бар PowerPoint презентациясын экспорттау",
            "Export linked PowerPoint presentation",
        ))
        self.presentation_pptx_button.setToolTip(self._text(
            "Выбрать интервалы и отметки для редактируемой презентации PowerPoint с переходами. Без анимации.",
            "Сілтемелері бар өңделетін PowerPoint презентациясына аралықтар мен белгілерді таңдау. Анимациясыз.",
            "Select intervals and annotations for an editable linked PowerPoint presentation. No animation.",
        ))
        self.geology_evidence_button.setText(self._text(
            "Сопоставить газ с геологией…",
            "Газды геологиямен салыстыру…",
            "Compare gas with geology…",
        ))
        self.compare_methods_button.setText(self._text(
            "Сопоставить стандартный метод и ОПУС",
            "Стандартты әдіс пен ОПУС-ты салыстыру",
            "Compare standard method and OPUS",
        ))
        self.report_output_language_label.setText(self._text(
            "Язык отчёта:", "Есеп тілі:", "Report language:",
        ))
        current_mode = self._report_mode()
        self.report_mode.blockSignals(True)
        self.report_mode.clear()
        self.report_mode.addItem(
            self._text(
                "Интерпретация скважины — без графика",
                "Ұңғыманы интерпретациялау — графиксіз",
                "Well interpretation — no chart",
            ),
            "well_text",
        )
        self.report_mode.addItem(
            self._text(
                "ОПУС C1-C5 — отдельный отчёт по всей скважине",
                "ОПУС C1-C5 — бүкіл ұңғыма бойынша жеке есеп",
                "OPUS C1-C5 — separate whole-well report",
            ),
            "opus_text",
        )
        self.report_mode.addItem(
            self._text(
                "Разгонка газовой смеси — временной график",
                "Газ қоспасын айдау — уақыт графигі",
                "Gas mixture ramp — time chart",
            ),
            "mixture_chart",
        )
        self.report_mode.addItem(
            self._text(
                "Разгонка газовой смеси — только интерпретация",
                "Газ қоспасын айдау — тек интерпретация",
                "Gas mixture ramp — interpretation only",
            ),
            "mixture_text",
        )
        index = self.report_mode.findData(current_mode)
        self.report_mode.setCurrentIndex(max(0, index))
        self.report_mode.blockSignals(False)
        self.report_mode_label.setText(self._text("Вид отчёта:", "Есеп түрі:", "Report type:"))
        self.explanation.setText(
            self._text(
                "Расчёт стандартных кривых, поиск относительных газовых аномалий и выпуск "
                "отчёта. Кандидаты не заменяют заключение геолога.",
                "Стандартты қисықтарды есептеу, салыстырмалы газ ауытқуларын іздеу және "
                "есеп шығару. Кандидаттар геолог қорытындысын алмастырмайды.",
                "Calculate standard curves, find relative gas anomalies, and issue a report. "
                "Candidates do not replace the geologist's interpretation.",
            )
        )
        self._update_calculation_inputs_help()
        self.normal_density_label.setText(
            self._text(
                "Нормальная плотность раствора:",
                "Қалыпты ерітінді тығыздығы:",
                "Normal mud density:",
            )
        )
        self.normal_density.setSpecialValueText(self._text("не задана", "берілмеген", "not set"))
        self.normal_density.setToolTip(
            self._text(
                "Нужна только для DEXPC. Значение 0 не подставляет скрытое допущение.",
                "Тек DEXPC үшін қажет. 0 мәні жасырын болжам қоспайды.",
                "Used only for DEXPC. Zero does not inject a hidden assumption.",
            )
        )
        self.normalized_gas_reference_note.setText(
            self._text(
                "Эталонные условия для C1–C5_NORM и TG_NORM — проверьте по методике "
                "заказчика или принятому опорному режиму:",
                "C1–C5_NORM және TG_NORM үшін эталондық шарттар — тапсырыс беруші "
                "әдістемесі немесе қабылданған тірек режимі бойынша тексеріңіз:",
                "Reference conditions for C1–C5_NORM and TG_NORM — verify against the "
                "client method or the accepted reference drilling regime:",
            )
        )
        self.rop_reference_label.setText(
            self._text(
                "Эталонная ROP_REF:",
                "Эталондық ROP_REF:",
                "Reference ROP_REF:",
            )
        )
        self.rop_reference.setToolTip(
            self._text(
                "Скорость проходки эталонного режима, ft/h. Фактическая ROP берётся из "
                "кривой LAS. Значение по умолчанию 50 ft/h нужно подтвердить для проекта.",
                "Эталондық өту жылдамдығы, ft/h. Нақты ROP LAS қисығынан алынады. "
                "Әдепкі 50 ft/h мәнін жоба үшін растаңыз.",
                "Reference-regime rate of penetration in ft/h. Actual ROP comes from the "
                "LAS curve. Confirm the default 50 ft/h for the project.",
            )
        )
        self.bit_reference_label.setText(
            self._text(
                "Эталонный диаметр BIT_REF:",
                "Эталондық BIT_REF диаметрі:",
                "Reference bit diameter BIT_REF:",
            )
        )
        self.bit_reference.setToolTip(
            self._text(
                "Эталонный диаметр долота, in. Это не текущий диаметр: фактический "
                "BIT/BS должен быть кривой по глубине в LAS/GS2.",
                "Эталондық қашау диаметрі, in. Бұл ағымдағы диаметр емес: нақты BIT/BS "
                "LAS/GS2 ішінде тереңдік бойынша қисық болуы керек.",
                "Reference bit diameter in inches. This is not the current diameter: "
                "actual BIT/BS must be a depth curve in LAS/GS2.",
            )
        )
        self.flow_reference_label.setText(
            self._text(
                "Эталонный расход FLOW_REF:",
                "Эталондық FLOW_REF шығыны:",
                "Reference flow FLOW_REF:",
            )
        )
        self.flow_reference.setToolTip(
            self._text(
                "Расход эталонного режима, gpm. Фактический расход берётся из "
                "FLOW_IN или FLOW_OUT открытого набора.",
                "Эталондық режим шығыны, gpm. Нақты шығын ашық деректердегі "
                "FLOW_IN немесе FLOW_OUT қисығынан алынады.",
                "Reference-regime flow in gpm. Actual flow comes from FLOW_IN or "
                "FLOW_OUT in the open dataset.",
            )
        )
        self.gas_efficiency_label.setText(
            self._text(
                "Эффективность газовой системы E:",
                "Газ жүйесінің тиімділігі E:",
                "Gas-system efficiency E:",
            )
        )
        self.gas_efficiency.setToolTip(
            self._text(
                "Коэффициент 0–1 для эффективности дегазатора и газоаналитической "
                "системы. Если калибровки нет, 1.000 означает отсутствие поправки; "
                "это допущение укажите в отчёте.",
                "Дегазатор мен газ талдау жүйесінің тиімділігі үшін 0–1 коэффициенті. "
                "Калибрлеу болмаса, 1.000 түзету жоқ екенін білдіреді; бұл болжамды "
                "есепте көрсетіңіз.",
                "Efficiency coefficient from 0 to 1 for the degasser and gas-analysis "
                "system. If no calibration is available, 1.000 means no correction; "
                "record that assumption in the report.",
            )
        )
        self.threshold_label.setText(
            self._text(
                "Порог газовой аномалии:",
                "Газ ауытқуының шегі:",
                "Gas anomaly threshold:",
            )
        )
        self.threshold.setToolTip(
            self._text(
                "Порог относительно устойчивого фона всей текущей скважины.",
                "Ағымдағы ұңғыманың тұрақты фонына қатысты шек.",
                "Threshold relative to the robust baseline of the current well dataset.",
            )
        )
        self.total_gas_lod_label.setText(
            self._text(
                "LOD независимого TotalGas:",
                "Тәуелсіз TotalGas LOD:",
                "Independent TotalGas LOD:",
            )
        )
        self.total_gas_lod.setSpecialValueText(
            self._text("не задан", "берілмеген", "not set")
        )
        self.total_gas_lod.setToolTip(
            self._text(
                "Положительный предел обнаружения в исходной единице кривой TotalGas. "
                "При нуле локальный детектор ОПУС Газомер не запускается и скрытое "
                "значение не подставляется.",
                "TotalGas қисығының бастапқы бірлігіндегі оң анықтау шегі. Нөл болса, "
                "ОПУС Газомер жергілікті детекторы іске қосылмайды және жасырын мән "
                "қойылмайды.",
                "Positive detection limit in the source TotalGas curve unit. At zero, "
                "the local OPUS Gasomer detector is not run and no hidden value is used.",
            )
        )
        self.calculate_button.setText(
            self._text(
                "Рассчитать стандартные методы",
                "Стандартты әдістерді есептеу",
                "Calculate standard methods",
            )
        )
        self.refresh_button.setText(
            self._text("Обновить анализ", "Талдауды жаңарту", "Refresh analysis")
        )
        self.edit_manual_intervals_button.setText(
            self._text("Интервалы геолога…", "Геолог аралықтары…", "Geologist intervals…")
        )
        self.word_orientation_label.setText(self._text("Страницы Word:", "Word беттері:", "Word pages:"))
        current_orientation = self.word_orientation.currentData()
        self.word_orientation.blockSignals(True)
        self.word_orientation.clear()
        self.word_orientation.addItem(self._text("Книжная", "Кітаптық", "Portrait"), "portrait")
        self.word_orientation.addItem(self._text("Альбомная", "Альбомдық", "Landscape"), "landscape")
        self.word_orientation.setCurrentIndex(max(0, self.word_orientation.findData(current_orientation)))
        self.word_orientation.blockSignals(False)
        self.word_orientation.setToolTip(self._text(
            "Только Word. PDF и печать через приложение не изменяются.",
            "Тек Word. PDF және қолданба арқылы басып шығару өзгермейді.",
            "Word only; PDF and application printer output are unchanged.",
        ))
        self.print_button.setText(self._text("Печать…", "Басып шығару…", "Print…"))

    def _report_mode(self) -> str:
        value = self.report_mode.currentData()
        return str(value) if isinstance(value, str) and value else "well_text"

    def _is_mixture_mode(self) -> bool:
        return self._report_mode().startswith("mixture_")

    def _is_opus_mode(self) -> bool:
        return self._report_mode() == "opus_text"

    def _update_calculation_inputs_help(self) -> None:
        if self._is_opus_mode():
            self.calculation_inputs_help.setText(
                self._text(
                    "Для исторического ОПУС нужны согласованные C1–C5. Раздел «ОПУС "
                    "Газомер» дополнительно требует отдельный синхронный TotalGas и для "
                    "локального детектора — положительный LOD TotalGas в его исходной единице. "
                    "Исходные ppm и % сохраняются; рабочие копии приводятся к % об. "
                    "по правилу 1 % = 10 000 ppm. ROP/BIT/FLOW для ОПУС не требуются.",
                    "Тарихи ОПУС үшін келісілген C1–C5 керек. «ОПУС Газомер» бөліміне "
                    "қосымша жеке синхронды TotalGas, ал жергілікті детектор үшін оның "
                    "бастапқы бірлігіндегі оң TotalGas LOD керек. Бастапқы ppm және % "
                    "сақталады; жұмыс көшірмелері 1 % = 10 000 ppm ережесімен көлемдік "
                    "% бірлігіне келтіріледі. ОПУС үшін ROP/BIT/FLOW қажет емес.",
                    "Historical OPUS requires consistent C1–C5. The OPUS Gasomer section "
                    "also requires a separate synchronous TotalGas channel and, for local "
                    "detection, a positive TotalGas LOD in its source unit. Source ppm "
                    "and percent curves are preserved; working copies use vol% with "
                    "1% = 10,000 ppm. OPUS does not require ROP, BIT, or FLOW.",
                )
            )
            return
        self.calculation_inputs_help.setText(
            self._text(
                "Что нужно для расчётов: C1–C5 и фактические кривые ROP, BIT/BS "
                "(диаметр долота) и FLOW_IN/FLOW_OUT. Программа берёт их из открытого "
                "LAS/GS2 и приводит совместимые единицы автоматически. Если BIT отсутствует: "
                "откройте «Инспектор данных → Кривые», добавьте кривую BIT с единицей in, "
                "затем в таблице заполните её значением по соответствующему интервалу. "
                "Поля *_REF ниже — эталонные условия нормализации, а не фактические кривые.",
                "Есептеу үшін C1–C5 және нақты ROP, BIT/BS (қашау диаметрі), "
                "FLOW_IN/FLOW_OUT қисықтары қажет. Бағдарлама оларды ашық LAS/GS2 "
                "деректерінен алып, үйлесімді бірліктерді автоматты түрлендіреді. BIT жоқ "
                "болса, «Деректер инспекторы → Қисықтар» арқылы in бірлігіндегі BIT "
                "қисығын қосып, кестеде тиісті аралықтарды толтырыңыз. Төмендегі *_REF "
                "өрістері нақты қисықтар емес, нормалаудың эталондық шарттары.",
                "Required inputs: C1–C5 plus actual ROP, BIT/BS (bit diameter), and "
                "FLOW_IN/FLOW_OUT curves. They are read from the open LAS/GS2 dataset and "
                "compatible units are converted automatically. If BIT is missing, use "
                "Data Inspector → Curves to add BIT in inches, then fill its values over "
                "the relevant intervals in the table. The *_REF fields below are reference "
                "normalization conditions, not the actual curves.",
            )
        )

    def _require_any_report(
        self,
    ) -> HydrocarbonInterpretationReport | GasMixtureRampReport | None:
        report = self.gas_mixture_report if self._is_mixture_mode() else self.report
        if report is None:
            QMessageBox.information(
                self,
                self.tab_title(self.language),
                self._text(
                    "Сначала откройте подходящий набор данных.",
                    "Алдымен қолайлы деректер жинағын ашыңыз.",
                    "Open a suitable dataset first.",
                ),
            )
        return report
