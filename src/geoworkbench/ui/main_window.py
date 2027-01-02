from __future__ import annotations

from geoworkbench.ui.manual_backup_dialog import ManualBackupDialog
from geoworkbench.ui.manual_backup_restore_preview_dialog import ManualBackupRestorePreviewDialog

from copy import deepcopy
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from datetime import datetime
from functools import partial
from pathlib import Path
from time import perf_counter
from typing import TypedDict, cast
from weakref import ref

import numpy as np
from shiboken6 import delete, isValid
from PySide6.QtCore import QEvent, QEventLoop, QTimer, QUrl, QSize, QStandardPaths, Qt, Signal
from PySide6.QtGui import (
    QAction,
    QActionGroup,
    QCursor,
    QCloseEvent,
    QDesktopServices,
    QDragEnterEvent,
    QDropEvent,
    QColor,
    QFont,
    QIcon,
    QPainter,
    QPalette,
    QPen,
    QPixmap,
    QShowEvent,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QDialog,
    QDialogButtonBox,
    QColorDialog,
    QDockWidget,
    QFrame,
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QProgressDialog,
    QStatusBar,
    QStyle,
    QSizePolicy,
    QStackedWidget,
    QTabWidget,
    QTextEdit,
    QToolBar,
    QToolButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from geoworkbench import __version__
from geoworkbench.brand import (
    APPLICATION_DISPLAY_NAME,
    DIAGNOSTIC_BUNDLE_PREFIX,
    PROJECT_OPEN_FILTER,
    PROJECT_PACKAGE_FILTER,
)
from geoworkbench.app.context import ApplicationContext
from geoworkbench.calculations.calculation_profiles import (
    GasRatioCalculationProfile,
    available_gas_ratio_profiles,
)
from geoworkbench.calculations.controller import FormulaExecutionController
from geoworkbench.catalogs.sensors import SensorCatalog, set_active_sensor_catalog
from geoworkbench.calculations.custom_formula import formula_inputs
from geoworkbench.calculations.interval_statistics import calculate_interval_statistics
from geoworkbench.calculations.pixler import build_all_sourced_formula_registry
from geoworkbench.importers.gs2 import (
    Gs2ContainerError,
    extract_gs2_table,
)
from geoworkbench.importers.gs2.multipart import read_gs2_multipart
from geoworkbench.importers.gs2.metadata import channel_dictionary_for_table
from geoworkbench.importers.legacy_geosight_forms import import_legacy_geosight_file
from geoworkbench.importers.skf_importer import import_skf_file
from geoworkbench.domain.models import CurveData, Dataset, DatasetKind, IndexRole, IndexType
from geoworkbench.domain.localized_content import localized_text
from geoworkbench.data.las_adapter import LasExportError, LasImportResult, import_las_with_report
from geoworkbench.data.las_import_policy import LasImportMode
from geoworkbench.data.las_import_report import LasImportIssue, LasImportReport
from geoworkbench.data.las3_dataset_adapter import import_las3_scalar_dataset
from geoworkbench.data.lossless_las import LosslessLasDocument
from geoworkbench.data.las_export_plan import ExportIssueSeverity
from geoworkbench.data.selection_export import SelectionExportError
from geoworkbench.data.report_document_export import ReportDocumentExportError
from geoworkbench.data.visualization_export import (
    VisualizationExportError,
    export_widget_pdf,
    export_widget_png,
    export_widget_svg,
)
from geoworkbench.data.dataset_json_export import DatasetJsonExportError
from geoworkbench.data.dataset_parquet_export import DatasetParquetExportError
from geoworkbench.data.interval_statistics_export import (
    export_interval_statistics_csv,
    export_interval_statistics_xlsx,
)
from geoworkbench.forms import (
    FormApplyEngine,
    FormAxisKind,
    FormRepository,
    form_from_tablet_layout,
)
from geoworkbench.forms.catalog import complete_form_catalog
from geoworkbench.forms.layout_transaction import (
    ReversibleApplyError,
    apply_reversibly,
)
from geoworkbench.project.controller import ProjectController
from geoworkbench.project.data_inspector_controller import DataInspectorController
from geoworkbench.project.curve_metadata_controller import CurveMetadataController
from geoworkbench.project.curve_transfer_controller import CurveTransferController
from geoworkbench.project.external_las_insert_controller import ExternalLasInsertController
from geoworkbench.project.gas_ratio_controller import GasRatioProjectController
from geoworkbench.ui.gas_ratio_result import gas_ratio_result_text
from geoworkbench.project.gs2_import_coordinator import Gs2ImportCoordinator
from geoworkbench.project.custom_formula_controller import CustomFormulaController
from geoworkbench.project.header_editing_controller import HeaderEditingController
from geoworkbench.project.description_template_controller import DescriptionTemplateController
from geoworkbench.project.depth_axis_controller import DepthAxisController
from geoworkbench.project.curve_editing_controller import (
    CurveEditingController,
    CurveEditOutcome,
)
from geoworkbench.project.annotation_controller import DepthAnnotationController
from geoworkbench.project.annotation_schema import (
    AnnotationAnchor,
    AnnotationKind,
    AnnotationStyle,
    annotation_from_canvas,
    is_annotation_object,
)
from geoworkbench.project.lithology_controller import LithologyController
from geoworkbench.project.cuttings_controller import (
    AmbiguousCuttingsIntervalError,
    CuttingsController,
)
from geoworkbench.project.interpretation_controller import InterpretationController
from geoworkbench.project.interpretation_calculation_controller import (
    InterpretationCalculationController,
    InterpretationCalculationResult,
)
from geoworkbench.project.lithotype_catalog_controller import LithotypeCatalogController
from geoworkbench.project.stratigraphy_controller import StratigraphyController
from geoworkbench.project.stratigraphy_catalog_controller import StratigraphyCatalogController
from geoworkbench.project.geomechanics_controller import GeomechanicsController
from geoworkbench.project.integrity_test_journal import IntegrityTestJournal
from geoworkbench.project.nct_controller import NctCalculationController
from geoworkbench.project.new_las_controller import NewLasController
from geoworkbench.services.well_update_plan import WellNumericalUpdatePlan
from geoworkbench.services.well_update_apply import WellNumericalUpdateOutcome
from geoworkbench.services.daily_las_growth import DailyLasGrowthOutcome
from geoworkbench.project.daily_las_growth_controller import DailyLasGrowthController
from geoworkbench.project.las_range_editor import LasRangeEditingController
from geoworkbench.project.dataset_export_controller import DatasetExportController
from geoworkbench.project.dataset_merge_controller import DatasetMergeController
from geoworkbench.project.derived_dataset_controller import DerivedDatasetController
from geoworkbench.project.document_bundle_command import (
    DocumentBundleCommandController,
    DocumentBundleCommandError,
)
from geoworkbench.project.document_bundle_recording_service import (
    RecordedDocumentBundleExecution,
)
from geoworkbench.project.masterlog_template_controller import MasterlogTemplateController
from geoworkbench.project.logo_catalog_controller import LogoCatalogController
from geoworkbench.project.session import ProjectSession
from geoworkbench.form_constructor.asset_install import install_symbol_into_project
from geoworkbench.project.lag_correction_controller import (
    LagCorrectionProjectController,
    LagCorrectionSourceDatasetMissingError,
)
from geoworkbench.project.time_depth_mapping_controller import TimeDepthMappingController
from geoworkbench.project.time_to_depth_controller import TimeToDepthController
from geoworkbench.project.witsml_import_coordinator import WitsmlImportCoordinator
from geoworkbench.printing.print_job import (
    PrintJobSettings,
    PrintOutputFormat,
    PrintTrackOption,
)
from geoworkbench.printing.header_catalog import (
    catalog_items, header_preferred_orientation, is_user_header_template, resolve_catalog_header,
)
from geoworkbench.ui.header_preview_widget import render_header_preview_pixmap
from geoworkbench.ui.print_job_status_dialog import PrintJobStatusDialog
from geoworkbench.ui.stable_print_preview_dialog import StablePrintPreviewDialog
from geoworkbench.ui.file_workspace_widget import FileWorkspaceWidget
from geoworkbench.printing.pagination import PrintRangeMode
from geoworkbench.printing.page_settings import PrintOrientation
from geoworkbench.forms.print_variants import factory_print_variants
from geoworkbench.forms.models import FormPageOrientation
from geoworkbench.printing.print_variant_handoff import (
    PrintVariantPresentation, choose_header_variant, describe_variant_print, prepare_variant_print,
)
from geoworkbench.printing.form_width_advisor import FormWidthLevel, audit_form_width
from geoworkbench.storage.project_codec import ProjectFormatError
from geoworkbench.storage.project_file_safety import (
    ProjectChangedExternallyError,
    ProjectFileSafetyError,
    SaveMode,
)
from geoworkbench.tablet import TabletLayout, TrackDefinition, TrackKind, XScale
from geoworkbench.tablet.render_invalidation import DirtyReason
from geoworkbench.tablet.models import (
    CurveLineStyle,
    CurveStyle,
)
from geoworkbench.tablet.controller import TabletController
from geoworkbench.tablet.interval_interaction import IntervalEditMode
from geoworkbench.tablet.lithology_legend import build_lithology_legend
from geoworkbench.tablet.tablet_view import GeologicalInputMode, TabletView
from geoworkbench.ui.track_inspector import TrackInspector
from geoworkbench.ui.lag_correction_dialog import LagCorrectionDialog
from geoworkbench.ui.time_depth_mapping_dialog import TimeDepthMappingDialog
from geoworkbench.ui.time_to_depth_dialog import TimeToDepthDialog
from geoworkbench.ui.toolbar_adaptation import (
    choose_toolbar_adaptation,
    overflow_item_count,
)
from geoworkbench.ui.branding import application_icon, about_program_logo_pixmap
from geoworkbench.ui.home_page import HomeAction, HomePage
from geoworkbench.services.import_jobs import (
    DatasetImportJobExecutor,
    ImportJobController,
    ImportSourceKind,
)
from geoworkbench.services.application_logging import (
    current_application_log_manager,
    log_event,
    log_exception,
)
from geoworkbench.services.import_diagnostics import (
    ImportDiagnostic,
    ImportDiagnosticReport,
    persist_import_diagnostic_report,
    presentation_diagnostic,
)
from geoworkbench.services.process_metrics import process_memory_snapshot
from geoworkbench.services.presentation_refresh import (
    PresentationRefreshAccumulator,
    PresentationRefreshIntent,
)
from geoworkbench.services.session_binding import SessionBindingController
from geoworkbench.services.edit_history import CommandHistory
from geoworkbench.services.print_jobs import PrintJobExecutor, report_render_settings
from geoworkbench.services.workspace_commands import WorkspaceCommandController
from geoworkbench.services.datetime_boundary import datetime_boundary_unix_seconds
from geoworkbench.services.report_definition import (
    ReportDefinition,
    ReportDefinitionError,
    ReportIntervalContext,
    ReportIntervalMode,
    ReportIntervalSelection,
    ReportProfile,
    ReportSectionDefinition,
    ReportSectionKind,
    ResolvedReportDefinition,
)
from geoworkbench.services.report_passport import (
    ReportKind,
    ReportPassportBuilder,
    ReportPassportError,
    ReportPassportRequest,
    ReportRenderSettings,
    form_document_snapshot,
    report_definition_snapshot,
    tablet_layout_form_snapshot,
)
from geoworkbench.services.report_output_transaction import (
    ReportOverwriteConsent,
    execute_report_output_transaction,
)
from geoworkbench.ui.report_overwrite_dialog import confirm_report_overwrite, report_overwrite_error_text
from geoworkbench.ui.workspace_controller import (
    WorkspaceController,
    WorkspaceSurface,
)
from geoworkbench.ui.window_geometry import (
    adaptive_minimum_size,
    adaptive_window_geometry,
    constrain_window_geometry,
    fit_window_to_screen,
)
from geoworkbench.ui.csv_import_dialog import CsvImportDialog
from geoworkbench.ui.curve_transfer_dialog import CurveTransferDialog
from geoworkbench.ui.external_las_insert_dialog import ExternalLasInsertDialog
from geoworkbench.ui.las_growth_analysis_task import run_las_growth_analysis
from geoworkbench.ui.curve_settings_dialog import CurveSettingsDialog
from geoworkbench.ui.excel_import_dialog import ExcelImportDialog
from geoworkbench.ui.import_review_dialog import ImportReviewDialog
from geoworkbench.ui.import_diagnostics_dialog import ImportDiagnosticsDialog
from geoworkbench.ui.paradox_import_dialog import ParadoxImportDialog
from geoworkbench.ui.paradox_batch_dialog import ParadoxBatchDialog
from geoworkbench.ui.gs2_import_dialog import Gs2ImportDialog
from geoworkbench.ui.witsml_inventory_dialog import WitsmlInventoryDialog
from geoworkbench.ui.witsml_import_dialog import WitsmlImportDialog
from geoworkbench.ui.witsml1411_dialog import Witsml1411Dialog
from geoworkbench.ui.etp12_dialog import Etp12Dialog
from geoworkbench.ui.wits0_capture_dialog import Wits0CaptureDialog
from geoworkbench.ui.form_manager_dialog import FormManagerDialog
from geoworkbench.ui.form_create_dialog import FormCreateDialog
from geoworkbench.ui.form_header_link_confirmation import confirm_compatible_header_links
from geoworkbench.ui.constructor_dialog import UniversalConstructorDialog
from geoworkbench.ui.formula_dialog import FormulaExecutionDialog
from geoworkbench.ui.directional_survey_dialog import DirectionalSurveyDialog
from geoworkbench.ui.geomechanics_dialog import GeomechanicsDialog
from geoworkbench.ui.geomechanics_pilot_dialog import GeomechanicsPilotDialog
from geoworkbench.ui.integrity_test_journal_dialog import IntegrityTestJournalDialog
from geoworkbench.ui.interwell_pressure_dialog import InterwellPressureDialog
from geoworkbench.ui.gis_reference_dialog import GisReferenceDialog
from geoworkbench.ui.gis_reference_profile_dialog import GisProfileTabletRequest
from geoworkbench.services.gis_archie_handoff import ArchieTabletSourceSeal
from geoworkbench.services.gis_reference_calibration import validate_gis_reference_calibration
from geoworkbench.services.gis_vsh_profile import GisVshProfile, LINEAR_VSH_METHOD_ID
from geoworkbench.ui.lithology_mapping_dialog import LithologyMappingDialog
from geoworkbench.ui.custom_formula_dialog import CustomFormulaDialog
from geoworkbench.ui.depth_annotations_dialog import DepthAnnotationsDialog
from geoworkbench.ui.symbol_insertion_dialog import SymbolInsertionDialog
from geoworkbench.ui.depth_resample_dialog import DepthResampleDialog
from geoworkbench.ui.description_templates_dialog import DescriptionTemplatesDialog
from geoworkbench.ui.data_inspector_dialog import DataInspectorDialog
from geoworkbench.ui.dataset_merge_dialog import DatasetMergeDialog
from geoworkbench.ui.interval_statistics_dialog import IntervalStatisticsDialog
from geoworkbench.ui.interval_statistics_panel import IntervalStatisticsPanel
from geoworkbench.ui.interval_statistics_overlay import IntervalStatisticsOverlay
from geoworkbench.ui.interpretation_report_dialog import InterpretationReportDialog
from geoworkbench.ui.interpretation_report_workspace import (
    InterpretationReportWorkspace,
)
from geoworkbench.ui.interpretation_intervals_dialog import InterpretationIntervalsDialog
from geoworkbench.ui.interpretation_properties import InterpretationPropertiesPanel
from geoworkbench.ui.lithology_dialog import LithologyDialog
from geoworkbench.ui.lithology_interval_dialog import LithologyIntervalDialog
from geoworkbench.ui.cuttings_interval_messages import cuttings_interval_error_message
from geoworkbench.ui.unified_cuttings_sample_dialog import UnifiedCuttingsSampleDialog
from geoworkbench.ui.sample_analysis_dialog import SampleAnalysisDialog
from geoworkbench.ui.rock_description_dialog import RockDescriptionDialog
from geoworkbench.ui.lithology_legend_dialog import LithologyLegendDialog
from geoworkbench.ui.lithotype_catalog_dialog import LithotypeCatalogDialog
from geoworkbench.ui.sensor_catalog_dialog import SensorCatalogDialog
from geoworkbench.ui.stratigraphy_dialog import (
    StratigraphyCatalogDialog,
    StratigraphyDialog,
    StratigraphyIntervalDialog,
)
from geoworkbench.ui.tablet_track_editor_dialog import TabletTrackEditorDialog
from geoworkbench.ui.nct_dialog import NctCalculationDialog
from geoworkbench.ui.new_las_dialog import NewLasDialog
from geoworkbench.ui.daily_las_growth_dialog import DailyLasGrowthDialog
from geoworkbench.ui.daily_las_growth_result import daily_las_growth_result_text
from geoworkbench.ui.las_table_editor import LasTableEditor
from geoworkbench.ui.las_export_dialog import LasExportPlanDialog
from geoworkbench.ui.las_editor_dialog import LasEditorDialog, LasEditorOperation
from geoworkbench.ui.las_curve_browser import LasCurveBrowser
from geoworkbench.ui.print_center_dialog import PrintCenterDialog
from geoworkbench.ui.print_page_dialog import PrintPageDialog
from geoworkbench.ui.document_bundle_selection_dialog import DocumentBundleSelectionDialog
from geoworkbench.ui.masterlog_templates_dialog import MasterlogTemplatesDialog
from geoworkbench.ui.header_catalog_dialog import HeaderCatalogDialog
from geoworkbench.ui.logo_catalog_dialog import LogoCatalogDialog
from geoworkbench.ui.skf_import_options_dialog import (
    SkfImportMode,
    SkfImportOptionsDialog,
)
from geoworkbench.services.curve_editing import editable_source
from geoworkbench.visualization.curve_view import CurveView
from geoworkbench.services.depth_axis import DepthDirection
from geoworkbench.services.las_parameter_resolver import ParameterResolutionError
from geoworkbench.services.localization import (
    LANGUAGE_NAMES,
    AppLanguage,
    LanguageSettings,
    Localizer,
    TabularExportLanguageSettings,
)
from geoworkbench.services.parameter_labels import localized_curve_name
from geoworkbench.services.text_normalization import clean_display_text, clean_mnemonic
from geoworkbench.services.dataset_selection import DatasetIntervalSelection
from geoworkbench.services.user_profiles import CursorLineSettings, UserProfileSettings
from geoworkbench.services.mnemonic_registry import UserMnemonicRegistry
from geoworkbench.services.time_display import format_elapsed_time, format_unix_seconds


class _MainWindowPort:
    def __init__(self, window: MainWindow) -> None:
        self._window_ref = ref(window)

    @property
    def _window(self) -> MainWindow:
        window = self._window_ref()
        if window is None:
            raise RuntimeError("Main window is no longer available")
        return window


class _MainWindowWorkspacePort(_MainWindowPort):
    """Thin Qt adapter for headless workspace navigation rules."""

    def set_workspace_available(
        self,
        available: bool,
        dataset_name: str | None,
    ) -> None:
        self._window.workspace_action.setEnabled(available)
        self._window.home_page.set_workspace_dataset(dataset_name)

    def show_home(self) -> None:
        self._window.central_stack.setCurrentWidget(self._window.home_page)

    def show_workspace(self, target: object | None) -> None:
        if isinstance(target, QWidget):
            self._window.tabs.setCurrentWidget(target)
        self._window.central_stack.setCurrentWidget(self._window.tabs)

    def show_navigation_status(self, surface: WorkspaceSurface) -> None:
        key = "home.status" if surface is WorkspaceSurface.HOME else "home.workspace_status"
        self._window.statusBar().showMessage(self._window._t(key))


class _MainWindowWorkspaceCommandPort(_MainWindowPort):
    """Render workspace commands after the headless controller selects context."""

    def show_dataset(self, dataset: Dataset) -> None:
        self._window._selected_track_id = None
        self._window._show_current_dataset()

    def show_curve(self, dataset: Dataset, curve: CurveData) -> None:
        mnemonic = curve.metadata.original_mnemonic
        self._window.curve_view.show_dataset(dataset, [mnemonic])
        self._window._show_workspace(self._window.curve_view)
        if self._window.pencil_action.isChecked():
            self._window.curve_view.set_edit_mode(True)
            self._window.statusBar().showMessage(
                self._window._t("shell.curve_pencil_active_status", mnemonic=mnemonic)
            )
        self._window.inspector.setPlainText(
            f"{self._window._t('inspector.curve')}: {mnemonic}\n"
            f"{self._window._t('inspector.unit')}: "
            f"{curve.metadata.unit or self._window._t('common.unset')}\n"
            f"{self._window._t('inspector.description')}: "
            f"{curve.metadata.description or self._window._t('common.none')}\n"
            f"{self._window._t('inspector.version')}: {curve.version}\n"
            f"{self._window._t('inspector.provenance')}: {curve.metadata.provenance}"
        )

    def show_track(self, track_id: str) -> None:
        self._window._show_current_dataset()
        self._window._show_track_in_inspector(track_id)
        self._window._show_workspace(self._window.tablet_view)

    def show_lithology(self) -> None:
        self._window.show_lithology_editor()

    def show_stratigraphy(self) -> None:
        self._window.show_stratigraphy_editor()

    def show_interpretations(self, interpretation_id: str | None) -> None:
        if interpretation_id is not None:
            self._window.interpretation_controller.select_interpretation(interpretation_id)
            self._window.tablet_view.set_selected_interpretation(interpretation_id)
        self._window.show_interpretation_intervals()

    def show_interpretation_interval(
        self,
        interpretation_id: str,
        interval_id: str,
    ) -> None:
        self._window._show_current_dataset()
        self._window._select_interpretation_interval(interpretation_id, interval_id)
        self._window._show_workspace(self._window.tablet_view)

    def show_annotations(self) -> None:
        self._window.show_depth_annotations()

    def show_description_templates(self) -> None:
        self._window.show_description_templates()


class _MainWindowImportJobPort(_MainWindowPort):
    """Map stable import kinds to the existing format-specific UI jobs."""

    def execute_import(
        self, kind: ImportSourceKind, source: Path | None = None
    ) -> None:
        if kind is ImportSourceKind.LAS:
            self._window.open_las(source)
        elif kind is ImportSourceKind.CSV:
            self._window.open_csv(source)
        elif kind is ImportSourceKind.EXCEL:
            self._window.open_excel(source)
        elif kind is ImportSourceKind.PARADOX:
            self._window.open_paradox(source)
        elif kind is ImportSourceKind.GEOSIGHT_FORM:
            self._window.open_legacy_geosight_form(source)
        elif kind is ImportSourceKind.GS2:
            self._window.open_gs2(source)
        else:
            raise ValueError(f"Unsupported import source kind: {kind}")

    def report_unknown_source(self, selected_label: str) -> None:
        QMessageBox.warning(
            self._window,
            self._window._t("import.title"),
            self._window._t("import.unknown_source", source=selected_label),
        )


class _MainWindowDatasetImportPort(_MainWindowPort):
    """Commit imported datasets through the project-session boundary."""

    def add_imported_dataset(
        self,
        dataset: Dataset,
        *,
        source_document: LosslessLasDocument | None = None,
        import_report: LasImportReport | None = None,
        create_new_well: bool = False,
    ) -> str:
        well = self._window.session.add_dataset(
            dataset,
            source_document=source_document,
            import_report=import_report,
            create_new_well=create_new_well,
        )
        return well.name


class _ResponsiveCommandBar(QFrame):
    """Application-owned command bar with no native toolbar overflow.

    This widget deliberately does not inherit ``QToolBar``.  Even when a
    QToolBar is inserted into the central widget, its private extension action
    can be recalculated after a click, F4 toggle or DPI transition and feed a
    desktop-wide minimum width back into the layout.  A plain frame has no
    extension button and no docking geometry, so only our explicit ``⋯`` menu
    controls overflow.
    """

    visibilityChanged = Signal(bool)

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        margins: tuple[int, int, int, int] = (0, 0, 0, 0),
    ) -> None:
        super().__init__(parent)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self._content_layout = QVBoxLayout(self)
        self._content_layout.setContentsMargins(*margins)
        self._content_layout.setSpacing(0)

    def set_content_widget(self, widget: QWidget) -> None:
        self._content_layout.addWidget(widget)

    def minimumSizeHint(self) -> QSize:  # noqa: N802 - Qt API
        hint = super().minimumSizeHint()
        return QSize(0, max(1, hint.height()))

    def sizeHint(self) -> QSize:  # noqa: N802 - Qt API
        hint = super().sizeHint()
        return QSize(0, max(1, hint.height()))

    def showEvent(self, event: QShowEvent) -> None:  # noqa: N802 - Qt API
        super().showEvent(event)
        self.visibilityChanged.emit(True)

    def hideEvent(self, event) -> None:  # noqa: N802 - Qt API
        super().hideEvent(event)
        self.visibilityChanged.emit(False)


class _ResponsiveToolbarRow(QWidget):
    """Single toolbar item whose width is always constrained by the window.

    QToolBar normally creates a private extension button when several native
    actions do not fit. On Windows that extension button can be inserted after
    our own adaptation pass and push the pinned right-side command outside the
    viewport. Keeping the complete row inside one expanding QWidget removes
    that native overflow path; visibility is controlled only by our explicit
    ``⋯`` menu.
    """

    def minimumSizeHint(self) -> QSize:  # noqa: N802 - Qt API
        hint = super().minimumSizeHint()
        return QSize(0, max(1, hint.height()))

    def sizeHint(self) -> QSize:  # noqa: N802 - Qt API
        hint = super().sizeHint()
        return QSize(0, max(1, hint.height()))


class _SymbolAnnotationValues(TypedDict):
    kind: AnnotationKind
    anchor: AnnotationAnchor
    text: str
    track_id: str
    depth: float
    parameter_mnemonic: str | None
    x_fraction: float
    offset_x: float
    offset_y: float
    width: float
    height: float
    style: AnnotationStyle
    asset_ref: str
    symbol_id: str
    transparent_background: bool
    visible: bool
    locked: bool
    print_enabled: bool


class _ResponsiveToolbarHost(QWidget):
    """Central-widget host for application-owned command rows.

    The rows intentionally live outside ``QMainWindow``'s native toolbar area.
    On Windows a docked ``QToolBar`` may raise the top-level minimum width after
    a checked action, DPI transition or second toolbar visibility change.  The
    window can then become wider than the monitor even while maximized.  A
    central host clips and adapts its children instead of changing the native
    window constraints.
    """

    def minimumSizeHint(self) -> QSize:  # noqa: N802 - Qt API
        hint = super().minimumSizeHint()
        return QSize(0, max(1, hint.height()))

    def sizeHint(self) -> QSize:  # noqa: N802 - Qt API
        hint = super().sizeHint()
        return QSize(0, max(1, hint.height()))


@dataclass(frozen=True, slots=True)
class _TabletFormSnapshot:
    """Last known-good tablet state used for form preview/apply rollback."""

    layout: TabletLayout
    session_dirty: bool
    selected_track_id: str | None


_PRESENTATION_REFRESH_COALESCE_MS = 75


class MainWindow(QMainWindow):
    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802 - Qt API
        """Release pyqtgraph scenes before Qt deletes the parent QWidget tree.

        PlotItem.close() contains required PySide cleanup for proxy widgets,
        ViewBox and axes. Native parent destruction does not call that method.
        Keep the original main-window close acceptance contract intact.
        """
        super().closeEvent(event)
        if not event.isAccepted():
            return
        if hasattr(self, "tablet_view") and isValid(self.tablet_view):
            self.tablet_view.clear()
        if hasattr(self, "curve_view") and isValid(self.curve_view):
            plot = self.curve_view._plot
            if isValid(plot) and plot.plotItem is not None:
                plot.close()
                # pyqtgraph's PlotWidget.close() detaches its QWidget parent.
                # Restore ownership until the main-window subtree is destroyed.
                if isValid(plot):
                    plot.setParent(self.curve_view)

    def __init__(
        self,
        *,
        language: AppLanguage = AppLanguage.RU,
        language_settings: LanguageSettings | None = None,
        user_profile_settings: UserProfileSettings | None = None,
        application_context: ApplicationContext | None = None,
    ) -> None:
        super().__init__()
        self.setObjectName("mainWindow")
        self.application_context = application_context
        self.language = language
        self.localizer = Localizer.create(language)
        self.language_settings = language_settings or LanguageSettings.system()
        self.tabular_export_language_settings = TabularExportLanguageSettings(
            self.language_settings.settings
        )
        self.tabular_export_language = self.tabular_export_language_settings.current(language)
        self.user_profile_settings = user_profile_settings or UserProfileSettings.system()
        self.mnemonic_registry = (
            application_context.mnemonic_registry
            if application_context is not None
            else UserMnemonicRegistry()
        )
        forms_root = (
            Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppDataLocation))
            / "forms"
        )
        self.form_repository = FormRepository(forms_root)
        self.form_apply_engine = FormApplyEngine()
        set_active_sensor_catalog(self.mnemonic_registry.catalog())
        self.project_controller = (
            application_context.create_project_scope().project_controller
            if application_context is not None
            else ProjectController()
        )
        self.report_passport_builder = (
            application_context.report_passport_builder
            if application_context is not None
            else ReportPassportBuilder()
        )
        self.tablet_controller = TabletController(self.session)
        self.edit_history = CommandHistory()
        self.curve_editing_controller = CurveEditingController(
            self.session,
            history=self.edit_history,
        )
        self.dataset_export_controller = DatasetExportController(self.session)
        self.dataset_merge_controller = DatasetMergeController(
            self.session,
            shared_history=self.edit_history,
        )
        self.derived_dataset_controller = DerivedDatasetController(self.session)
        self.data_inspector_controller = DataInspectorController(self.session)
        self.header_editing_controller = HeaderEditingController(
            self.session,
            shared_history=self.edit_history,
        )
        self.curve_metadata_controller = CurveMetadataController(
            self.session,
            shared_history=self.edit_history,
        )
        self.curve_transfer_controller = CurveTransferController(
            self.session,
            shared_history=self.edit_history,
        )
        self.external_las_insert_controller = ExternalLasInsertController(
            self.session,
            shared_history=self.edit_history,
        )
        self.gas_ratio_project_controller = GasRatioProjectController(self.session)
        self.formula_registry = build_all_sourced_formula_registry()
        self.external_las_insert_controller.formula_registry = self.formula_registry
        self.formula_execution_controller = FormulaExecutionController(
            self.session, self.formula_registry
        )
        self.custom_formula_controller = CustomFormulaController(self.session)
        self.lag_correction_controller = LagCorrectionProjectController(self.session)
        self.time_depth_mapping_controller = TimeDepthMappingController(self.session)
        self.time_to_depth_controller = TimeToDepthController(self.session)
        self.depth_annotation_controller = DepthAnnotationController(self.session)
        self._selected_annotation_id: str | None = None
        self.lithology_controller = LithologyController(
            self.session,
            shared_history=self.edit_history,
        )
        self.cuttings_controller = CuttingsController(self.session)
        self.interpretation_controller = InterpretationController(self.session)
        self.interpretation_calculation_controller = InterpretationCalculationController(
            self.session
        )
        self.stratigraphy_controller = StratigraphyController(self.session)
        self.stratigraphy_catalog_controller = StratigraphyCatalogController(self.session)
        self.lithotype_catalog_controller = LithotypeCatalogController(self.session)
        self.description_template_controller = DescriptionTemplateController(self.session)
        self.depth_axis_controller = DepthAxisController(self.session)
        self.nct_calculation_controller = NctCalculationController(self.session)
        self.new_las_controller = NewLasController(self.session)
        self.daily_las_growth_controller = DailyLasGrowthController(self.session)
        self.witsml_import_coordinator = WitsmlImportCoordinator(self.session)
        self.las_range_editing_controller = LasRangeEditingController(self.session)
        self._configure_edit_dependencies()
        self.masterlog_template_controller = MasterlogTemplateController(self.session)
        self.logo_catalog_controller = LogoCatalogController(self.session)
        self._session_bindings = self._create_session_binding_controller()
        self.dataset_selection = DatasetIntervalSelection()
        self._selected_track_id: str | None = None
        self._form_layout_transaction_active = False
        self._interpretation_dialog: InterpretationIntervalsDialog | None = None
        self.print_page_settings = self.user_profile_settings.print_page_settings()
        self.print_export_preferences = self.user_profile_settings.print_export_preferences()
        self._active_print_status_dialog: PrintJobStatusDialog | None = None
        self._last_document_bundle_execution: RecordedDocumentBundleExecution | None = None
        self.cursor_line_settings = self.user_profile_settings.cursor_line_settings()
        self.setWindowIcon(application_icon())
        self.setWindowTitle(f"{APPLICATION_DISPLAY_NAME} {__version__}")
        self.setAcceptDrops(True)
        self._initial_geometry_checked = False
        self._toolbar_screen_signal_connected = False
        self._toolbar_observed_screens: list[object] = []
        self._toolbar_adaptation_in_progress = False
        self._main_toolbar_overflow_signature: tuple[str, ...] = ()
        self._form_toolbar_overflow_signature: tuple[str, ...] = ()
        self._presentation_refresh = PresentationRefreshAccumulator()
        self._presentation_refresh_timer = QTimer(self)
        self._presentation_refresh_timer.setSingleShot(True)
        self._presentation_refresh_timer.setInterval(_PRESENTATION_REFRESH_COALESCE_MS)
        self._presentation_refresh_timer.timeout.connect(
            self._flush_presentation_refresh
        )
        self._apply_adaptive_initial_geometry()
        # Explicitly override child-layout minimum propagation.  The workspace
        # is scrollable; a desktop-only 640×480 minimum must never exceed the
        # logical work area at Windows HiDPI scaling.
        self._apply_adaptive_minimum_size()

        self.tabs = QTabWidget()
        self.tabs.setObjectName("workspaceTabs")
        self.tabs.setDocumentMode(True)
        self.file_workspace = FileWorkspaceWidget(language=self.language.value)
        self.curve_view = CurveView(self.dataset_selection, language=self.language)
        self.curve_view.edit_requested.connect(self._apply_curve_draw_edit)
        self.curve_view.interval_analysis_requested.connect(
            self._show_interval_analysis_from_gesture
        )
        self.tablet_view = TabletView(language=self.language)
        self.tablet_view.set_cursor_style(
            self.cursor_line_settings.color, self.cursor_line_settings.width
        )
        self.tablet_view.track_selected.connect(self._show_track_in_inspector)
        self.tablet_view.curve_selected.connect(self._show_tablet_curve_in_inspector)
        self.tablet_view.track_hide_requested.connect(self._hide_track_from_context)
        self.tablet_view.track_remove_requested.connect(self._remove_track_from_context)
        self.tablet_view.track_add_curves_requested.connect(self._add_curves_to_track_from_context)
        self.tablet_view.track_replace_curves_requested.connect(
            self._replace_track_curves_from_context
        )
        self.tablet_view.track_properties_requested.connect(
            self._show_track_properties_from_context
        )
        self.tablet_view.track_full_edit_requested.connect(self._edit_live_track)
        self.tablet_view.curve_pencil_requested.connect(self._start_curve_pencil_from_tablet)
        self.tablet_view.curve_edit_requested.connect(self._apply_curve_draw_edit)
        self.tablet_view.curve_pencil_mode_changed.connect(self._sync_pencil_action_from_tablet)
        self.tablet_view.curve_pencil_undo_requested.connect(self.undo_curve_edit)
        self.tablet_view.curve_pencil_redo_requested.connect(self.redo_curve_edit)
        self.tablet_view.track_rename_requested.connect(self._rename_live_track)
        self.tablet_view.track_group_rename_requested.connect(self._rename_live_track_group)
        self.tablet_view.track_curve_settings_requested.connect(
            self._show_curve_settings_from_context
        )
        self.tablet_view.track_curve_range_requested.connect(self._set_curve_range_from_header)
        self.tablet_view.track_curve_auto_range_requested.connect(
            self._set_curve_auto_range_from_header
        )
        self.tablet_view.track_curve_unit_requested.connect(self._set_curve_unit_from_header)
        self.tablet_view.track_curve_scale_requested.connect(self._set_curve_scale_from_header)
        self.tablet_view.save_layout_requested.connect(self.save_tablet_preset)
        self.tablet_view.track_width_change_requested.connect(self._change_track_width_from_drag)
        self.tablet_view.track_order_change_requested.connect(self._track_order_changed_from_drag)
        self.tablet_view.visible_depth_changed.connect(self._show_visible_depth)
        self.tablet_view.vertical_index_changed.connect(self._change_vertical_index_from_tablet)
        self.tablet_view.cursor_changed.connect(self._show_cursor_values)
        self.tablet_view.interpretation_selected.connect(self._select_interpretation_from_tablet)
        self.tablet_view.interval_selected.connect(self._select_interpretation_interval)
        self.tablet_view.interval_selection_cleared.connect(
            self._clear_interpretation_interval_selection
        )
        self.tablet_view.interval_create_requested.connect(self._create_interval_from_tablet)
        self.tablet_view.interval_resize_requested.connect(self._resize_interval_from_tablet)
        self.tablet_view.lithology_interval_requested.connect(
            self._create_lithology_interval_from_tablet
        )
        self.tablet_view.lithology_interval_edit_requested.connect(
            self._edit_lithology_interval_from_tablet
        )
        self.tablet_view.cuttings_interval_requested.connect(
            self._create_cuttings_sample_from_tablet
        )
        self.tablet_view.analysis_interval_requested.connect(
            self._create_analysis_interval_from_tablet
        )
        self.tablet_view.analysis_sample_edit_requested.connect(
            self._edit_analysis_interval_from_tablet
        )
        self.tablet_view.cuttings_sample_edit_requested.connect(
            self._edit_cuttings_sample_from_tablet
        )
        self.tablet_view.description_interval_requested.connect(
            self._create_rock_description_from_tablet
        )
        self.tablet_view.description_edit_requested.connect(
            self._edit_rock_description_from_tablet
        )
        self.tablet_view.stratigraphy_interval_requested.connect(
            self._create_stratigraphy_interval_from_tablet
        )
        self.tablet_view.stratigraphy_interval_edit_requested.connect(
            self._edit_stratigraphy_interval_from_tablet
        )
        self.tablet_view.annotation_add_requested.connect(self._create_annotation_from_tablet)
        self.tablet_view.annotation_edit_requested.connect(self._edit_annotation_from_tablet)
        self.tablet_view.annotation_delete_requested.connect(self._delete_annotation_from_tablet)
        self.tablet_view.annotation_duplicate_requested.connect(
            self._duplicate_annotation_from_tablet
        )
        self.tablet_view.annotation_geometry_changed.connect(
            self._update_annotation_geometry_from_tablet
        )
        self.tablet_view.annotation_selection_changed.connect(self._annotation_selection_changed)
        self.tablet_view.annotation_tool_changed.connect(self._sync_annotation_tool_actions)
        self.tablet_view.curve_value_save_requested.connect(self._save_curve_value_annotation)
        self.tablet_view.interval_analysis_requested.connect(
            self._show_interval_analysis_from_gesture
        )
        self.tablet_view.interval_analysis_cleared.connect(self._clear_interval_statistics_panel)
        self.las_table_editor = LasTableEditor(
            self.las_range_editing_controller,
            language=self.language,
            selection=self.dataset_selection,
            number_formats=self.user_profile_settings.table_number_formats(),
        )
        self.las_table_editor.dataset_edited.connect(self._after_table_edit)
        self.las_table_editor.number_formats_changed.connect(self._save_table_number_formats)
        self.las_table_editor.edit_failed.connect(
            lambda message: QMessageBox.warning(self, "LAS Editor", message)
        )
        self.interpretation_report_workspace = InterpretationReportWorkspace(
            self.interpretation_calculation_controller,
            language=self.language,
        )
        self.interpretation_report_workspace.calculation_completed.connect(
            self._after_interpretation_calculation
        )
        self.interpretation_report_workspace.edit_manual_intervals_requested.connect(
            self.show_interpretation_intervals
        )
        self.interpretation_report_workspace.back_requested.connect(
            self._show_home_from_interpretation_report
        )
        self.tabs.addTab(self.curve_view, self._t("tab.curves"))
        self.tabs.addTab(self.las_table_editor, self._t("tab.table"))
        self.tabs.addTab(self.tablet_view, self._t("tab.tablet"))
        self.tabs.addTab(
            self.file_workspace,
            FileWorkspaceWidget.tab_title(self.language.value),
        )
        self.tabs.addTab(
            self.interpretation_report_workspace,
            InterpretationReportWorkspace.tab_title(self.language),
        )

        self._create_project_explorer()
        self._create_curve_browser()
        self._create_inspector()
        self._create_interpretation_properties_panel()
        self._create_interval_statistics_panel()
        self._create_issues_panel()
        self._create_cursor_panel()
        self._create_panel_rails()
        self._create_actions()
        self.edit_history.add_listener(self._update_curve_edit_actions)
        self.edit_history.add_listener(self._update_transfer_actions)
        self.edit_history.add_listener(self._update_merge_actions)
        self.edit_history.add_listener(self._update_external_las_insert_actions)
        self._create_home_page()
        self._create_toolbar()
        self.tablet_view.set_workspace_focus_action(self.tablet_workspace_focus_action)
        self.tabs.currentChanged.connect(self._sync_tablet_workspace_focus)
        self.central_stack.currentChanged.connect(self._sync_tablet_workspace_focus)
        self._sync_tablet_workspace_focus()
        status_bar = QStatusBar()
        status_bar.setObjectName("mainStatusBar")
        self.setStatusBar(status_bar)
        self.form_width_indicator = QLabel()
        self.form_width_indicator.setObjectName("formWidthIndicator")
        self.form_width_indicator.setMinimumWidth(180)
        self.form_width_indicator.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.statusBar().addPermanentWidget(self.form_width_indicator)
        self._workspace_controller = WorkspaceController(_MainWindowWorkspacePort(self))
        self._workspace_commands = WorkspaceCommandController(
            self.session, _MainWindowWorkspaceCommandPort(self)
        )
        self._session_bindings.register(self._workspace_commands, name="workspace_commands")
        import_port = _MainWindowImportJobPort(self)
        self._import_job_controller = (
            application_context.create_import_job_controller(import_port)
            if application_context is not None
            else ImportJobController(import_port)
        )
        self._dataset_import_jobs = DatasetImportJobExecutor(
            _MainWindowDatasetImportPort(self), las_loader=self._load_las_responsive
        )
        self.gs2_import_coordinator = Gs2ImportCoordinator(self._dataset_import_jobs)
        self._print_jobs = PrintJobExecutor()
        self._workspace_controller.set_dataset(None)
        self._set_tablet_edit_mode(False)
        self.cursor_line_action.blockSignals(True)
        self.cursor_line_action.setChecked(self.cursor_line_settings.enabled)
        self.cursor_line_action.blockSignals(False)
        self.tablet_view.set_cursor_enabled(self.cursor_line_settings.enabled)
        self.cursor_dock.hide()
        self.statusBar().showMessage(self._t("app.ready"))
        self._update_title()

    def minimumSizeHint(self) -> QSize:  # noqa: N802 - Qt API
        """Never advertise a size larger than the active monitor work area."""

        hint = super().minimumSizeHint()
        screen = self.screen() or QApplication.primaryScreen()
        if screen is None:
            return QSize(min(max(1, hint.width()), 640), min(max(1, hint.height()), 480))
        available = screen.availableGeometry()
        requested = QSize(max(640, hint.width()), max(480, hint.height()))
        return adaptive_minimum_size(available, requested=requested, margin=12)

    def _apply_adaptive_minimum_size(self) -> None:
        screen = self.screen() or QApplication.screenAt(QCursor.pos()) or QApplication.primaryScreen()
        if screen is None:
            self.setMinimumSize(640, 480)
            return
        minimum = adaptive_minimum_size(
            screen.availableGeometry(),
            requested=QSize(640, 480),
            margin=12,
        )
        self.setMinimumSize(minimum)

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt API
        super().resizeEvent(event)
        if hasattr(self, "main_toolbar"):
            self._schedule_toolbar_adaptation()
        if hasattr(self, "interval_statistics_dock") and self.interval_statistics_dock.isVisible():
            QTimer.singleShot(0, self, self._adapt_interval_statistics_dock)

    def changeEvent(self, event) -> None:  # noqa: N802 - Qt API
        """Recalculate responsive chrome after font, style or DPI changes."""

        super().changeEvent(event)
        if event.type() in {
            QEvent.Type.FontChange,
            QEvent.Type.ApplicationFontChange,
            QEvent.Type.StyleChange,
            QEvent.Type.ScreenChangeInternal,
        } and hasattr(self, "main_toolbar"):
            QTimer.singleShot(0, self, self._update_toolbar_adaptation)
            QTimer.singleShot(120, self, self._update_toolbar_adaptation)

    def _apply_adaptive_initial_geometry(self) -> None:
        """Fit the first window inside the active laptop/desktop work area."""

        screen = QApplication.screenAt(QCursor.pos()) or QApplication.primaryScreen()
        if screen is None:
            self.resize(1280, 800)
            return
        self.setGeometry(adaptive_window_geometry(screen.availableGeometry()))

    def showEvent(self, event: QShowEvent) -> None:  # noqa: N802
        super().showEvent(event)
        handle = self.windowHandle()
        if handle is not None and not self._toolbar_screen_signal_connected:
            handle.screenChanged.connect(self._on_window_screen_changed)
            self._toolbar_screen_signal_connected = True
        self._observe_toolbar_screen(self.screen())
        # The first pass sees the final native toolbar geometry.  The delayed
        # pass covers a Windows DPI/font-metric update that can arrive just
        # after a window is moved to another monitor.
        QTimer.singleShot(0, self, self._update_toolbar_adaptation)
        QTimer.singleShot(120, self, self._update_toolbar_adaptation)
        if self._initial_geometry_checked or self.isMaximized() or self.isFullScreen():
            return
        self._initial_geometry_checked = True
        screen = (
            self.screen() or QApplication.screenAt(QCursor.pos()) or QApplication.primaryScreen()
        )
        if screen is not None:
            self.setGeometry(
                constrain_window_geometry(self.geometry(), screen.availableGeometry(), margin=12)
            )

    def _observe_toolbar_screen(self, screen) -> None:
        """Watch one QScreen for same-monitor DPI and work-area changes."""

        if screen is None or any(item is screen for item in self._toolbar_observed_screens):
            return
        self._toolbar_observed_screens.append(screen)

        screen.logicalDotsPerInchChanged.connect(self._on_toolbar_metrics_changed)
        screen.geometryChanged.connect(self._on_toolbar_metrics_changed)
        screen.availableGeometryChanged.connect(self._on_toolbar_metrics_changed)

    def _on_toolbar_metrics_changed(self, *_args: object) -> None:
        self._apply_adaptive_minimum_size()
        QTimer.singleShot(0, self, self._update_toolbar_adaptation)
        QTimer.singleShot(120, self, self._update_toolbar_adaptation)

    def _on_window_screen_changed(self, screen=None) -> None:
        """Recalculate toolbars after moving between monitors or DPI scales."""

        self._observe_toolbar_screen(screen)
        self._on_toolbar_metrics_changed()

    def _t(self, key: str, **values: object) -> str:
        return self.localizer.text(key, **values)

    def _localized_action(self, key: str, *, checkable: bool = False) -> QAction:
        action = QAction(self._t(key), self)
        action.setCheckable(checkable)
        action.setProperty("i18n_key", key)
        return action

    def _set_action_help(self, action: QAction, tooltip_key: str) -> QAction:
        """Attach one localized tooltip/status message to an action."""

        action.setProperty("i18n_tooltip_key", tooltip_key)
        text = self._t(tooltip_key)
        action.setToolTip(text)
        action.setStatusTip(text)
        return action

    def _localized_menu(self, key: str) -> QMenu:
        menu = QMenu(self._t(key), self)
        menu.menuAction().setProperty("i18n_key", key)
        return menu

    def _add_localized_menu(self, key: str) -> QMenu:
        menu = self._localized_menu(key)
        self.menuBar().addMenu(menu)
        return menu

    def _retranslate_registered_actions(self) -> None:
        for action in self.findChildren(QAction):
            text_key = action.property("i18n_key")
            if isinstance(text_key, str) and text_key:
                action.setText(self._t(text_key))
            tooltip_key = action.property("i18n_tooltip_key")
            if isinstance(tooltip_key, str) and tooltip_key:
                translated = self._t(tooltip_key)
                action.setToolTip(translated)
                action.setStatusTip(translated)
            elif not action.isSeparator() and action.text().strip():
                shortcut = action.shortcut().toString()
                translated = action.text().replace("&", "")
                if shortcut:
                    translated = f"{translated} ({shortcut})"
                action.setToolTip(translated)
                action.setStatusTip(translated)

    def _save_table_number_formats(self, formats: object) -> None:
        if not isinstance(formats, dict):
            return
        self.user_profile_settings.save_table_number_formats(formats)

    @property
    def session(self) -> ProjectSession:
        return self.project_controller.session

    @property
    def project_path(self) -> Path | None:
        return self.project_controller.project_path

    def _create_project_explorer(self) -> None:
        self.project_dock = QDockWidget(self._t("dock.project"), self)
        self.project_dock.setObjectName("projectDock")
        self.tree = QTreeWidget()
        self.tree.setHeaderLabel(self._t("explorer.title"))
        self.tree.itemDoubleClicked.connect(self._activate_tree_item)
        self.project_dock.setWidget(self.tree)
        self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, self.project_dock)
        self.project_dock.hide()
        self._refresh_tree()

    def _create_curve_browser(self) -> None:
        self.curve_browser_dock = QDockWidget(self._t("curve_browser.title"), self)
        self.curve_browser_dock.setObjectName("curveBrowserDock")
        self.curve_browser = LasCurveBrowser(language=self.language)
        self.curve_browser.set_sensor_catalog(self.mnemonic_registry.catalog())
        self.curve_browser.setMinimumWidth(320)
        self.curve_browser.build_requested.connect(self._build_tablet_from_curve_selection)
        self.curve_browser.add_requested.connect(self._add_curves_from_browser)
        self.curve_browser.replace_requested.connect(self._replace_selected_track_curves)
        self.curve_browser_dock.setWidget(self.curve_browser)
        self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, self.curve_browser_dock)
        self.tabifyDockWidget(self.project_dock, self.curve_browser_dock)
        self.curve_browser_dock.hide()

    def _create_inspector(self) -> None:
        self.inspector_dock = QDockWidget(self._t("dock.inspector"), self)
        self.inspector_dock.setObjectName("inspectorDock")
        self.inspector = TrackInspector(language=self.language)
        self.inspector.collapse_requested.connect(self.inspector_dock.hide)
        self.inspector.settings_requested.connect(self._apply_inspector_track_settings)
        self.inspector.curve_style_requested.connect(self._apply_inspector_curve_style)
        self.inspector.grid_requested.connect(self._apply_inspector_grid)
        self.inspector.x_scale_visibility_requested.connect(
            self._apply_inspector_x_scale_visibility
        )
        self.inspector.x_axis_label_requested.connect(self._apply_inspector_x_axis_label)
        self.inspector_dock.setWidget(self.inspector)
        self.inspector_dock.setMinimumWidth(260)
        self.inspector_dock.setMaximumWidth(420)
        self.inspector_dock.setFeatures(
            QDockWidget.DockWidgetFeature.DockWidgetClosable
            | QDockWidget.DockWidgetFeature.DockWidgetMovable
            | QDockWidget.DockWidgetFeature.DockWidgetFloatable
        )
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.inspector_dock)
        self.inspector_dock.hide()

    def _create_interpretation_properties_panel(self) -> None:
        self.interpretation_properties_dock = QDockWidget(
            self._t("interpretations.properties_title"), self
        )
        self.interpretation_properties_dock.setObjectName("interpretationPropertiesDock")
        self.interpretation_properties = InterpretationPropertiesPanel(language=self.language)
        self.interpretation_properties.update_requested.connect(
            self._update_interval_from_properties
        )
        self.interpretation_properties.manager_requested.connect(self.show_interpretation_intervals)
        self.interpretation_properties_dock.setWidget(self.interpretation_properties)
        self.addDockWidget(
            Qt.DockWidgetArea.RightDockWidgetArea, self.interpretation_properties_dock
        )
        self.interpretation_properties_dock.hide()

    def _create_interval_statistics_panel(self) -> None:
        self.interval_statistics_panel = IntervalStatisticsPanel(language=self.language)
        self.interval_statistics_panel.export_requested.connect(self._export_interval_statistics)
        self.interval_statistics_panel.clear_requested.connect(self._clear_interval_analysis)
        # Keep statistics inside the tab workspace.  A child overlay may cover
        # the right edge of a wide form, but it cannot enlarge the QMainWindow,
        # cross a monitor boundary, or snap back after the user drags it.
        self.interval_statistics_dock = IntervalStatisticsOverlay(
            self._t("statistics.panel_title"),
            self.interval_statistics_panel,
            self.tablet_view,
        )
        self.interval_statistics_dock.closeRequested.connect(self._clear_interval_analysis)
        self.interval_statistics_dock.movedByUser.connect(
            lambda: log_event(
                "statistics.overlay.moved",
                x=self.interval_statistics_dock.x(),
                y=self.interval_statistics_dock.y(),
                width=self.interval_statistics_dock.width(),
                height=self.interval_statistics_dock.height(),
            )
        )
        self.interval_statistics_dock.setMinimumSize(260, 220)
        self.interval_statistics_dock.setMaximumSize(430, 16777215)
        self.interval_statistics_dock.hide()

    def _adapt_interval_statistics_dock(self, *, force: bool = False) -> None:
        """Clamp the in-window statistics overlay without overriding a drag."""

        overlay = getattr(self, "interval_statistics_dock", None)
        if overlay is None:
            return
        if not force and not overlay.isVisible():
            return
        overlay.constrain_to_parent(anchor_right=False)
        overlay.raise_()

    def _create_issues_panel(self) -> None:
        self.issues_dock = QDockWidget(self._t("dock.log"), self)
        self.issues_dock.setObjectName("issuesDock")
        self.issues = QTextEdit()
        self.issues.setReadOnly(True)
        self.issues_dock.setWidget(self.issues)
        self.addDockWidget(Qt.DockWidgetArea.BottomDockWidgetArea, self.issues_dock)
        self.issues_dock.hide()

    def _create_cursor_panel(self) -> None:
        self.cursor_dock = QDockWidget(self._t("cursor.panel_title"), self)
        self.cursor_dock.setObjectName("cursorDock")
        self.cursor_values = QTextEdit()
        self.cursor_values.setReadOnly(True)
        self.cursor_dock.setWidget(self.cursor_values)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.cursor_dock)
        self.cursor_dock.hide()

    def _create_panel_rails(self) -> None:
        self.tabifyDockWidget(self.project_dock, self.curve_browser_dock)
        self.tabifyDockWidget(self.inspector_dock, self.interpretation_properties_dock)
        self.tabifyDockWidget(self.inspector_dock, self.cursor_dock)

        self.left_panel_rail = QToolBar(self._t("panel.left_rail"), self)
        self.left_panel_rail.setObjectName("leftPanelRail")
        self.left_panel_rail.setMovable(False)
        self.left_panel_rail.setFloatable(False)
        self.left_panel_rail.setIconSize(QSize(20, 20))
        self.left_panel_rail.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        self.left_panel_rail.setMinimumWidth(40)
        self.left_panel_rail.setMaximumWidth(44)
        self.addToolBar(Qt.ToolBarArea.LeftToolBarArea, self.left_panel_rail)

        self.right_panel_rail = QToolBar(self._t("panel.right_rail"), self)
        self.right_panel_rail.setObjectName("rightPanelRail")
        self.right_panel_rail.setMovable(False)
        self.right_panel_rail.setFloatable(False)
        self.right_panel_rail.setIconSize(QSize(20, 20))
        self.right_panel_rail.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        self.right_panel_rail.setMinimumWidth(40)
        self.right_panel_rail.setMaximumWidth(44)
        self.addToolBar(Qt.ToolBarArea.RightToolBarArea, self.right_panel_rail)

        self.project_panel_action = self._panel_toggle_action(
            self.project_dock,
            "panel.project",
            "panel.project_tooltip",
            QStyle.StandardPixmap.SP_DirHomeIcon,
            "Ctrl+Alt+P",
        )
        self.curve_browser_action = self._panel_toggle_action(
            self.curve_browser_dock,
            "panel.curves",
            "panel.curves_tooltip",
            QStyle.StandardPixmap.SP_FileDialogListView,
            "Ctrl+Alt+C",
        )
        self.inspector_panel_action = self._panel_toggle_action(
            self.inspector_dock,
            "panel.inspector",
            "panel.inspector_tooltip",
            QStyle.StandardPixmap.SP_FileDialogDetailedView,
            "Ctrl+Alt+I",
        )
        self.interpretation_panel_action = self._panel_toggle_action(
            self.interpretation_properties_dock,
            "panel.interpretation",
            "panel.interpretation_tooltip",
            QStyle.StandardPixmap.SP_MessageBoxInformation,
            "Ctrl+Alt+N",
        )
        self.cursor_panel_action = self._panel_toggle_action(
            self.cursor_dock,
            "panel.cursor",
            "panel.cursor_tooltip",
            QStyle.StandardPixmap.SP_ArrowRight,
            "Ctrl+Alt+V",
        )
        self.interval_statistics_panel_action = self._panel_toggle_action(
            self.interval_statistics_dock,
            "panel.interval_statistics",
            "panel.interval_statistics_tooltip",
            QStyle.StandardPixmap.SP_FileDialogContentsView,
            "Ctrl+Alt+M",
        )

        self.left_panel_rail.addAction(self.project_panel_action)
        self.left_panel_rail.addAction(self.curve_browser_action)
        self.right_panel_rail.addAction(self.inspector_panel_action)
        self.right_panel_rail.addAction(self.interpretation_panel_action)
        self.right_panel_rail.addAction(self.cursor_panel_action)
        self.right_panel_rail.addAction(self.interval_statistics_panel_action)

        self.project_dock.visibilityChanged.connect(
            lambda visible: self._enforce_single_side_panel(
                visible, self.project_dock, (self.curve_browser_dock,)
            )
        )
        self.curve_browser_dock.visibilityChanged.connect(
            lambda visible: self._enforce_single_side_panel(
                visible, self.curve_browser_dock, (self.project_dock,)
            )
        )
        self.inspector_dock.visibilityChanged.connect(
            lambda visible: self._enforce_single_side_panel(
                visible,
                self.inspector_dock,
                (
                    self.interpretation_properties_dock,
                    self.cursor_dock,
                    self.interval_statistics_dock,
                ),
            )
        )
        self.interpretation_properties_dock.visibilityChanged.connect(
            lambda visible: self._enforce_single_side_panel(
                visible,
                self.interpretation_properties_dock,
                (self.inspector_dock, self.cursor_dock, self.interval_statistics_dock),
            )
        )
        self.cursor_dock.visibilityChanged.connect(
            lambda visible: self._enforce_single_side_panel(
                visible,
                self.cursor_dock,
                (
                    self.inspector_dock,
                    self.interpretation_properties_dock,
                    self.interval_statistics_dock,
                ),
            )
        )
        self.interval_statistics_dock.visibilityChanged.connect(
            lambda visible: self._enforce_single_side_panel(
                visible,
                self.interval_statistics_dock,
                (self.inspector_dock, self.interpretation_properties_dock, self.cursor_dock),
            )
        )

    def _panel_toggle_action(
        self,
        dock: QDockWidget | IntervalStatisticsOverlay,
        text_key: str,
        tooltip_key: str,
        icon: QStyle.StandardPixmap,
        shortcut: str,
    ) -> QAction:
        action = dock.toggleViewAction()
        action.setProperty("i18n_key", text_key)
        action.setProperty("i18n_tooltip_key", tooltip_key)
        action.setText(self._t(text_key))
        action.setToolTip(self._t(tooltip_key))
        action.setStatusTip(self._t(tooltip_key))
        action.setIcon(self.style().standardIcon(icon))
        action.setShortcut(shortcut)
        return action

    @staticmethod
    def _enforce_single_side_panel(
        visible: bool,
        active: QDockWidget | IntervalStatisticsOverlay,
        siblings: tuple[QDockWidget | IntervalStatisticsOverlay, ...],
    ) -> None:
        if not visible or active.isFloating():
            return
        for sibling in siblings:
            if sibling.isVisible() and not sibling.isFloating():
                sibling.hide()

    def _hide_side_panels(self) -> None:
        for dock in (
            self.project_dock,
            self.curve_browser_dock,
            self.inspector_dock,
            self.interpretation_properties_dock,
            self.cursor_dock,
            self.interval_statistics_dock,
        ):
            dock.hide()

    def _create_actions(self) -> None:
        file_menu = self._add_localized_menu("menu.file")
        edit_menu = self._add_localized_menu("menu.edit")
        tools_menu = self._add_localized_menu("menu.tools")
        las_editor_menu = self._add_localized_menu("menu.las_editor")
        calc_menu = self._add_localized_menu("menu.calculations")
        tablet_menu = self._add_localized_menu("menu.tablet")
        view_menu = self._add_localized_menu("menu.view")
        forms_menu = self._add_localized_menu("forms.menu")
        constructor_menu = self._add_localized_menu("menu.constructor")
        print_menu = self._add_localized_menu("menu.print")
        language_menu = self._add_localized_menu("menu.language")
        help_menu = self._add_localized_menu("menu.help")

        self.home_action = self._localized_action("home.action")
        self.home_action.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_DirHomeIcon))
        self.home_action.setShortcut("Ctrl+Home")
        self._set_action_help(self.home_action, "home.action_tooltip")
        self.home_action.triggered.connect(self._show_home)
        view_menu.addAction(self.home_action)

        self.workspace_action = self._localized_action("home.workspace_action")
        self.workspace_action.setIcon(
            self.style().standardIcon(QStyle.StandardPixmap.SP_FileDialogDetailedView)
        )
        self.workspace_action.setShortcut("Ctrl+Shift+Home")
        self._set_action_help(self.workspace_action, "home.workspace_action_tooltip")
        self.workspace_action.triggered.connect(lambda: self._show_workspace())
        self.workspace_action.setEnabled(False)
        view_menu.addAction(self.workspace_action)

        self.file_workspace_action = QAction(
            FileWorkspaceWidget.tab_title(self.language.value), self
        )
        self.file_workspace_action.setObjectName("fileWorkspaceAction")
        self.file_workspace_action.setShortcut("Ctrl+Alt+F")
        self.file_workspace_action.setIcon(
            self.style().standardIcon(QStyle.StandardPixmap.SP_FileDialogListView)
        )
        self.file_workspace_action.triggered.connect(self.show_file_workspace)
        file_menu.addAction(self.file_workspace_action)
        view_menu.addAction(self.file_workspace_action)
        view_menu.addSeparator()

        self.las_editor_action = self._localized_action("las_editor.action")
        self.las_editor_action.setIcon(
            self.style().standardIcon(QStyle.StandardPixmap.SP_FileDialogDetailedView)
        )
        self.las_editor_action.setShortcut("Ctrl+Alt+E")
        self._set_action_help(self.las_editor_action, "ui.help.las_editor")
        self.las_editor_action.triggered.connect(self.show_las_editor)
        las_editor_menu.addAction(self.las_editor_action)
        las_editor_menu.addSeparator()

        self.open_project_action = self._localized_action("shell.open_project")
        self.open_project_action.setShortcut("Ctrl+O")
        self.open_project_action.setIcon(
            self.style().standardIcon(QStyle.StandardPixmap.SP_DirOpenIcon)
        )
        self._set_action_help(self.open_project_action, "ui.help.open_project")
        self.open_project_action.triggered.connect(self.open_project)
        file_menu.addAction(self.open_project_action)

        self.new_las_action = self._localized_action("new_las.action")
        self.new_las_action.setShortcut("Ctrl+N")
        self.new_las_action.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_FileIcon))
        self._set_action_help(self.new_las_action, "home.new_las_description")
        self.new_las_action.triggered.connect(self.create_new_las)
        file_menu.addAction(self.new_las_action)
        las_editor_menu.addAction(self.new_las_action)

        self.daily_las_growth_action = self._localized_action("daily_las_growth.action")
        self.daily_las_growth_action.setIcon(
            self.style().standardIcon(QStyle.StandardPixmap.SP_ArrowDown)
        )
        self.daily_las_growth_action.triggered.connect(self.show_daily_las_growth)
        file_menu.addAction(self.daily_las_growth_action)
        las_editor_menu.addAction(self.daily_las_growth_action)

        self.open_data_action = self._localized_action("import.universal")
        self.open_data_action.setShortcut("Ctrl+I")
        self.open_data_action.setIcon(
            self.style().standardIcon(QStyle.StandardPixmap.SP_DialogOpenButton)
        )
        self._set_action_help(self.open_data_action, "ui.help.import_data")
        self.open_data_action.triggered.connect(self.open_data)
        file_menu.addAction(self.open_data_action)
        file_menu.addSeparator()

        self.open_action = self._localized_action("shell.import_las")
        self.open_action.setShortcut("Ctrl+L")
        self.open_action.triggered.connect(lambda _checked=False: self.open_las())
        file_menu.addAction(self.open_action)
        las_editor_menu.addAction(self.open_action)

        self.open_las_advanced_action = self._localized_action(
            "import.las_advanced"
        )
        self.open_las_advanced_action.triggered.connect(
            lambda _checked=False: self.open_las_advanced()
        )
        file_menu.addAction(self.open_las_advanced_action)
        las_editor_menu.addAction(self.open_las_advanced_action)

        self.open_las3_pilot_action = self._localized_action("import.las3_pilot")
        self.open_las3_pilot_action.triggered.connect(
            lambda _checked=False: self.open_las3_pilot()
        )
        file_menu.addAction(self.open_las3_pilot_action)
        las_editor_menu.addAction(self.open_las3_pilot_action)

        self.open_csv_action = self._localized_action("shell.import_csv")
        self.open_csv_action.triggered.connect(lambda _checked=False: self.open_csv())
        file_menu.addAction(self.open_csv_action)

        self.open_excel_action = self._localized_action("shell.import_excel")
        self.open_excel_action.triggered.connect(
            lambda _checked=False: self.open_excel()
        )
        file_menu.addAction(self.open_excel_action)

        self.open_paradox_action = self._localized_action("shell.import_paradox")
        self.open_paradox_action.triggered.connect(lambda: self.open_paradox())
        file_menu.addAction(self.open_paradox_action)

        self.open_gs2_action = self._localized_action("shell.import_gs2")
        self.open_gs2_action.triggered.connect(lambda: self.open_gs2())
        file_menu.addAction(self.open_gs2_action)

        self.inspect_witsml_action = self._localized_action("shell.inspect_witsml")
        self.inspect_witsml_action.triggered.connect(lambda: self.open_witsml_inventory())
        file_menu.addAction(self.inspect_witsml_action)

        self.import_witsml_data_action = self._localized_action("shell.import_witsml_data")
        self.import_witsml_data_action.triggered.connect(lambda: self.open_witsml_data_import())
        file_menu.addAction(self.import_witsml_data_action)

        self.open_witsml1411_action = self._localized_action("shell.open_witsml1411")
        self.open_witsml1411_action.triggered.connect(self.open_witsml1411_store)
        file_menu.addAction(self.open_witsml1411_action)

        self.open_etp12_action = self._localized_action("shell.open_etp12")
        self.open_etp12_action.triggered.connect(self.open_etp12_session)
        file_menu.addAction(self.open_etp12_action)

        self.capture_wits0_action = self._localized_action("shell.capture_wits0")
        self.capture_wits0_action.triggered.connect(self.open_wits0_capture)
        file_menu.addAction(self.capture_wits0_action)

        self.paradox_batch_action = self._localized_action("paradox.batch_action")
        self.paradox_batch_action.setIcon(
            self.style().standardIcon(QStyle.StandardPixmap.SP_FileDialogListView)
        )
        self._set_action_help(self.paradox_batch_action, "home.batch_description")
        self.paradox_batch_action.triggered.connect(self.open_paradox_batch)
        tools_menu.addAction(self.paradox_batch_action)

        self.language_group = QActionGroup(self)
        self.language_group.setExclusive(True)
        self.language_actions: dict[AppLanguage, QAction] = {}
        for language, name in LANGUAGE_NAMES.items():
            action = QAction(name, self)
            action.setCheckable(True)
            action.setChecked(language is self.language)
            action.triggered.connect(
                lambda checked=False, value=language: self.change_language(value)
            )
            self.language_group.addAction(action)
            self.language_actions[language] = action
            language_menu.addAction(action)
        language_menu.addSeparator()
        self.user_profile_action = self._localized_action("profile.action")
        self.user_profile_action.triggered.connect(self.select_user_profile)
        language_menu.addAction(self.user_profile_action)

        self.save_action = self._localized_action("shell.save_project")
        self.save_action.setIcon(
            self.style().standardIcon(QStyle.StandardPixmap.SP_DialogSaveButton)
        )
        self.save_action.setShortcut("Ctrl+S")
        self._set_action_help(self.save_action, "ui.help.save_project")
        self.save_action.triggered.connect(self.save_project)
        file_menu.addAction(self.save_action)

        self.save_as_action = self._localized_action("shell.save_project_as")
        self.save_as_action.setShortcut("Ctrl+Shift+S")
        self.save_as_action.triggered.connect(self.save_project_as)
        file_menu.addAction(self.save_as_action)

        self.create_manual_backup_action = self._localized_action("backup.manual.title")
        self.create_manual_backup_action.triggered.connect(self.create_manual_backup)
        file_menu.addAction(self.create_manual_backup_action)

        self.preview_manual_restore_action = self._localized_action(
            "backup.restore_review.title"
        )
        self.preview_manual_restore_action.triggered.connect(
            self.preview_manual_restore
        )
        file_menu.addAction(self.preview_manual_restore_action)

        self.restore_project_backup_action = self._localized_action(
            "shell.restore_project_backup"
        )
        self.restore_project_backup_action.triggered.connect(self.restore_project_backup)
        file_menu.addAction(self.restore_project_backup_action)

        self.export_las_action = self._localized_action("shell.export_las")
        self.export_las_action.triggered.connect(self.export_current_las)
        file_menu.addAction(self.export_las_action)
        las_editor_menu.addAction(self.export_las_action)

        export_csv_action = self._localized_action("selection_export.csv_action")
        export_csv_action.triggered.connect(self.export_selected_csv)
        file_menu.addAction(export_csv_action)
        export_excel_action = self._localized_action("selection_export.excel_action")
        export_excel_action.triggered.connect(self.export_selected_excel)
        file_menu.addAction(export_excel_action)
        export_docx_action = self._localized_action("selection_export.docx_action")
        export_docx_action.triggered.connect(self.export_selected_docx)
        file_menu.addAction(export_docx_action)
        export_html_action = self._localized_action("selection_export.html_action")
        export_html_action.triggered.connect(self.export_selected_html)
        file_menu.addAction(export_html_action)
        self.tabular_export_language_menu = file_menu.addMenu(
            self._t("selection_export.output_language")
        )
        self.tabular_export_language_group = QActionGroup(self)
        self.tabular_export_language_group.setExclusive(True)
        self.tabular_export_language_actions: dict[AppLanguage, QAction] = {}
        for output_language, name in LANGUAGE_NAMES.items():
            action = QAction(name, self)
            action.setCheckable(True)
            action.setChecked(output_language is self.tabular_export_language)
            action.triggered.connect(
                lambda checked=False, value=output_language: self.change_tabular_export_language(value)
            )
            self.tabular_export_language_group.addAction(action)
            self.tabular_export_language_actions[output_language] = action
            self.tabular_export_language_menu.addAction(action)
        self.print_center_action = self._localized_action("print_center.action")
        self.print_center_action.setShortcut("Ctrl+P")
        self.print_center_action.triggered.connect(self.open_print_center)
        file_menu.addAction(self.print_center_action)
        print_menu.addAction(self.print_center_action)
        export_png_action = self._localized_action("visual_export.png_action")
        export_png_action.triggered.connect(lambda: self.export_active_visualization("png"))
        file_menu.addAction(export_png_action)
        export_svg_action = self._localized_action("visual_export.svg_action")
        export_svg_action.triggered.connect(lambda: self.export_active_visualization("svg"))
        file_menu.addAction(export_svg_action)
        export_pdf_action = self._localized_action("visual_export.pdf_action")
        export_pdf_action.triggered.connect(lambda: self.export_active_visualization("pdf"))
        file_menu.addAction(export_pdf_action)
        print_preview_action = self._localized_action("print.preview_action")
        print_preview_action.triggered.connect(self.preview_active_visualization)
        file_menu.addAction(print_preview_action)
        page_setup_action = self._localized_action("print.page_setup_action")
        page_setup_action.triggered.connect(self.configure_print_page)
        file_menu.addAction(page_setup_action)
        templates_action = self._localized_action("masterlog_templates.action")
        templates_action.triggered.connect(self.show_masterlog_templates)
        print_menu.addAction(templates_action)
        self.document_bundle_action = self._localized_action("document_bundle.action")
        self.document_bundle_action.setIcon(
            self.style().standardIcon(QStyle.StandardPixmap.SP_DialogSaveButton)
        )
        self.document_bundle_action.triggered.connect(self.prepare_document_bundle)
        file_menu.addAction(self.document_bundle_action)
        print_menu.addAction(self.document_bundle_action)
        self.retry_document_bundle_action = self._localized_action(
            "document_bundle.retry_failed"
        )
        self.retry_document_bundle_action.setEnabled(False)
        self.retry_document_bundle_action.triggered.connect(
            self.retry_document_bundle_failed_outputs
        )
        file_menu.addAction(self.retry_document_bundle_action)
        print_menu.addAction(self.retry_document_bundle_action)
        passport_action = QAction(
            {
                AppLanguage.RU: "Паспорт скважины…",
                AppLanguage.KK: "Ұңғыма паспорты…",
                AppLanguage.EN: "Well passport…",
            }[self.language], self,
        )
        passport_action.triggered.connect(self.show_well_passport)
        file_menu.addAction(passport_action)
        print_menu.addAction(passport_action)
        header_catalog_action = QAction(
            {
                AppLanguage.RU: "Каталог печатных шапок...",
                AppLanguage.KK: "Баспа тақырыптарының каталогы...",
                AppLanguage.EN: "Print header catalog...",
            }[self.language],
            self,
        )
        header_catalog_action.triggered.connect(self.show_header_catalog)
        print_menu.addAction(header_catalog_action)
        logo_catalog_action = QAction(
            {
                AppLanguage.RU: "Каталог логотипов...",
                AppLanguage.KK: "Логотиптар каталогы...",
                AppLanguage.EN: "Logo catalog...",
            }[self.language],
            self,
        )
        logo_catalog_action.triggered.connect(self.show_logo_catalog)
        print_menu.addAction(logo_catalog_action)
        self.interpretation_report_action = self._localized_action("interpretation_report.action")
        self.interpretation_report_action.triggered.connect(self.show_interpretation_report)
        print_menu.addAction(self.interpretation_report_action)
        file_menu.addSeparator()
        save_export_profile_action = self._localized_action("export_profile.save")
        save_export_profile_action.triggered.connect(self.save_export_profile)
        file_menu.addAction(save_export_profile_action)
        apply_export_profile_action = self._localized_action("export_profile.apply")
        apply_export_profile_action.triggered.connect(self.apply_export_profile)
        file_menu.addAction(apply_export_profile_action)
        delete_export_profile_action = self._localized_action("export_profile.delete")
        delete_export_profile_action.triggered.connect(self.delete_export_profile)
        file_menu.addAction(delete_export_profile_action)
        export_json_action = self._localized_action("json_export.action")
        export_json_action.triggered.connect(self.export_current_json)
        file_menu.addAction(export_json_action)
        export_parquet_action = self._localized_action("parquet_export.action")
        export_parquet_action.triggered.connect(self.export_current_parquet)
        file_menu.addAction(export_parquet_action)

        self.data_inspector_action = self._localized_action("data.action")
        self.data_inspector_action.triggered.connect(self.show_data_inspector)
        file_menu.addAction(self.data_inspector_action)

        self.pencil_action = self._localized_action("shell.curve_pencil")
        pencil_pixmap = QPixmap(24, 24)
        pencil_pixmap.fill(Qt.GlobalColor.transparent)
        pencil_painter = QPainter(pencil_pixmap)
        pencil_painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pencil_painter.setPen(
            QPen(
                Qt.GlobalColor.darkGray,
                3,
                Qt.PenStyle.SolidLine,
                Qt.PenCapStyle.RoundCap,
            )
        )
        pencil_painter.drawLine(4, 20, 19, 5)
        pencil_painter.setPen(
            QPen(
                Qt.GlobalColor.darkYellow,
                5,
                Qt.PenStyle.SolidLine,
                Qt.PenCapStyle.RoundCap,
            )
        )
        pencil_painter.drawLine(7, 18, 18, 7)
        pencil_painter.end()
        self.pencil_action.setIcon(QIcon(pencil_pixmap))
        self.pencil_action.setCheckable(True)
        self.pencil_action.setShortcut("E")
        self.pencil_action.setToolTip(self._t("shell.curve_pencil_tooltip"))
        self.pencil_action.setStatusTip(self._t("shell.curve_pencil_tooltip"))
        self.pencil_action.toggled.connect(self.toggle_curve_edit_mode)
        edit_menu.addAction(self.pencil_action)

        self.cursor_line_action = self._localized_action("cursor.line_action")
        cursor_icon = QPixmap(24, 24)
        cursor_icon.fill(Qt.GlobalColor.transparent)
        icon_painter = QPainter(cursor_icon)
        icon_painter.setPen(QPen(Qt.GlobalColor.red, 3))
        icon_painter.drawLine(2, 12, 22, 12)
        icon_painter.end()
        self.cursor_line_action.setIcon(QIcon(cursor_icon))
        self.cursor_line_action.setCheckable(True)
        self.cursor_line_action.setShortcut("V")
        self.cursor_line_action.toggled.connect(self.toggle_cursor_line)
        edit_menu.addAction(self.cursor_line_action)
        self.cursor_style_action = self._localized_action("cursor.configure_action")
        self.cursor_style_action.triggered.connect(self.configure_cursor_line)
        edit_menu.addAction(self.cursor_style_action)

        self.undo_action = self._localized_action("shell.undo_curve_edit")
        self.undo_action.setShortcut("Ctrl+Z")
        self.undo_action.setShortcutContext(Qt.ShortcutContext.ApplicationShortcut)
        self.undo_action.triggered.connect(self.undo_project_edit)
        self.undo_action.setEnabled(False)
        edit_menu.addAction(self.undo_action)

        self.redo_action = self._localized_action("shell.redo_curve_edit")
        self.redo_action.setShortcut("Ctrl+Shift+Z")
        self.redo_action.setShortcutContext(Qt.ShortcutContext.ApplicationShortcut)
        self.redo_action.triggered.connect(self.redo_project_edit)
        self.redo_action.setEnabled(False)
        edit_menu.addAction(self.redo_action)

        self.annotations_action = self._localized_action("annotations.action")
        self.annotations_action.triggered.connect(self.show_depth_annotations)
        edit_menu.addAction(self.annotations_action)
        self.annotation_manager_toolbar_action = self._localized_action(
            "annotations.toolbar_manage"
        )
        self._set_action_help(self.annotation_manager_toolbar_action, "annotations.action")
        self.annotation_manager_toolbar_action.setIcon(
            self.style().standardIcon(QStyle.StandardPixmap.SP_FileDialogDetailedView)
        )
        self.annotation_manager_toolbar_action.triggered.connect(self.show_depth_annotations)
        self.annotation_edit_selected_action = self._localized_action(
            "annotations.toolbar_edit_selected"
        )
        self._set_action_help(
            self.annotation_edit_selected_action, "annotations.edit_selected_hint"
        )
        self.annotation_edit_selected_action.setIcon(
            self.style().standardIcon(QStyle.StandardPixmap.SP_FileDialogContentsView)
        )
        self.annotation_edit_selected_action.setEnabled(False)
        self.annotation_edit_selected_action.triggered.connect(self._edit_selected_annotation)
        self.annotation_delete_selected_action = self._localized_action(
            "annotations.toolbar_delete_selected"
        )
        self._set_action_help(
            self.annotation_delete_selected_action, "annotations.delete_selected_hint"
        )
        self.annotation_delete_selected_action.setIcon(
            self.style().standardIcon(QStyle.StandardPixmap.SP_TrashIcon)
        )
        self.annotation_delete_selected_action.setEnabled(False)
        self.annotation_delete_selected_action.triggered.connect(self._delete_selected_annotation)
        self.annotation_callout_action = self._localized_action("annotations.toolbar_callout")
        self._set_action_help(self.annotation_callout_action, "annotations.tool_callout_hint")
        self.annotation_callout_action.setIcon(
            self.style().standardIcon(QStyle.StandardPixmap.SP_MessageBoxInformation)
        )
        self.annotation_callout_action.setEnabled(False)
        self.annotation_callout_action.setCheckable(True)
        self.annotation_callout_action.toggled.connect(
            lambda checked: self._toggle_annotation_tool(AnnotationKind.CALLOUT, checked)
        )
        edit_menu.addAction(self.annotation_callout_action)
        self.annotation_comment_action = self._localized_action("annotations.toolbar_comment")
        self._set_action_help(self.annotation_comment_action, "annotations.tool_comment_hint")
        self.annotation_comment_action.setIcon(
            self.style().standardIcon(QStyle.StandardPixmap.SP_FileDialogContentsView)
        )
        self.annotation_comment_action.setEnabled(False)
        self.annotation_comment_action.setCheckable(True)
        self.annotation_comment_action.toggled.connect(
            lambda checked: self._toggle_annotation_tool(AnnotationKind.COMMENT, checked)
        )
        edit_menu.addAction(self.annotation_comment_action)
        self.annotation_image_action = self._localized_action("annotations.toolbar_image")
        self._set_action_help(self.annotation_image_action, "annotations.tool_image_hint")
        self.annotation_image_action.setIcon(
            self.style().standardIcon(QStyle.StandardPixmap.SP_FileIcon)
        )
        self.annotation_image_action.setEnabled(False)
        self.annotation_image_action.setCheckable(True)
        self.annotation_image_action.toggled.connect(
            lambda checked: self._toggle_annotation_tool(AnnotationKind.IMAGE, checked)
        )
        edit_menu.addAction(self.annotation_image_action)
        self.annotation_symbol_action = self._localized_action("annotations.toolbar_symbol")
        self._set_action_help(self.annotation_symbol_action, "annotations.tool_symbol_hint")
        self.annotation_symbol_action.setIcon(
            self.style().standardIcon(QStyle.StandardPixmap.SP_DialogApplyButton)
        )
        self.annotation_symbol_action.setEnabled(False)
        self.annotation_symbol_action.triggered.connect(
            lambda: self._create_annotation_at_view_center(AnnotationKind.SYMBOL)
        )
        edit_menu.addAction(self.annotation_symbol_action)

        self.lithology_action = self._localized_action("lithology.action")
        self.lithology_action.triggered.connect(self.show_lithology_editor)
        edit_menu.addAction(self.lithology_action)

        self.stratigraphy_action = self._localized_action("stratigraphy.action")
        self.stratigraphy_action.setIcon(
            self.style().standardIcon(QStyle.StandardPixmap.SP_FileDialogListView)
        )
        self.stratigraphy_action.triggered.connect(self.show_stratigraphy_editor)
        edit_menu.addAction(self.stratigraphy_action)
        self.stratigraphy_catalog_action = self._localized_action("stratigraphy.catalog_action")
        self.stratigraphy_catalog_action.triggered.connect(self.show_stratigraphy_catalog)
        edit_menu.addAction(self.stratigraphy_catalog_action)
        self.stratigraphy_mode_action = self._localized_action("stratigraphy.mode")
        self.stratigraphy_mode_action.setIcon(
            self.style().standardIcon(QStyle.StandardPixmap.SP_ArrowDown)
        )
        self.stratigraphy_mode_action.setCheckable(True)
        self.stratigraphy_mode_action.toggled.connect(self.toggle_stratigraphy_input_mode)
        edit_menu.addAction(self.stratigraphy_mode_action)
        self.edit_selected_track_action = self._localized_action("tablet.edit_current_track")
        self.edit_selected_track_action.setIcon(
            self.style().standardIcon(QStyle.StandardPixmap.SP_FileDialogDetailedView)
        )
        self._set_action_help(self.edit_selected_track_action, "ui.help.edit_track")
        self.edit_selected_track_action.triggered.connect(self.edit_selected_track)
        edit_menu.addAction(self.edit_selected_track_action)

        self.interpretation_intervals_action = self._localized_action("interpretations.action")
        self.interpretation_intervals_action.triggered.connect(self.show_interpretation_intervals)
        edit_menu.addAction(self.interpretation_intervals_action)

        self.lithotype_catalog_action = self._localized_action("catalog.action")
        self.lithotype_catalog_action.triggered.connect(self.show_lithotype_catalog)
        edit_menu.addAction(self.lithotype_catalog_action)

        self.sensor_catalog_action = self._localized_action("sensors.action")
        self.sensor_catalog_action.triggered.connect(self.show_sensor_catalog)
        edit_menu.addAction(self.sensor_catalog_action)

        self.description_templates_action = self._localized_action("templates.action")
        self.description_templates_action.triggered.connect(self.show_description_templates)
        edit_menu.addAction(self.description_templates_action)

        self.normalize_depth_action = self._localized_action("depth.create_copy_action")
        self.normalize_depth_action.triggered.connect(self.create_ascending_depth_copy)
        edit_menu.addAction(self.normalize_depth_action)
        las_editor_menu.addAction(self.normalize_depth_action)
        self.undo_normalize_depth_action = self._localized_action("depth.undo")
        self.undo_normalize_depth_action.triggered.connect(self.undo_ascending_depth_copy)
        self.undo_normalize_depth_action.setEnabled(False)
        edit_menu.addAction(self.undo_normalize_depth_action)
        self.redo_normalize_depth_action = self._localized_action("depth.redo")
        self.redo_normalize_depth_action.triggered.connect(self.redo_ascending_depth_copy)
        self.redo_normalize_depth_action.setEnabled(False)
        edit_menu.addAction(self.redo_normalize_depth_action)

        self.resample_depth_action = self._localized_action("resample.action")
        self.resample_depth_action.triggered.connect(self.create_resampled_depth_copy)
        edit_menu.addAction(self.resample_depth_action)
        las_editor_menu.addAction(self.resample_depth_action)
        self.undo_resample_action = self._localized_action("resample.undo")
        self.undo_resample_action.triggered.connect(self.undo_depth_resample)
        self.undo_resample_action.setEnabled(False)
        edit_menu.addAction(self.undo_resample_action)
        self.redo_resample_action = self._localized_action("resample.redo")
        self.redo_resample_action.triggered.connect(self.redo_depth_resample)
        self.redo_resample_action.setEnabled(False)
        edit_menu.addAction(self.redo_resample_action)

        self.transfer_curves_action = self._localized_action("transfer.action")
        self.transfer_curves_action.triggered.connect(self.show_curve_transfer)
        edit_menu.addAction(self.transfer_curves_action)
        self.undo_transfer_action = self._localized_action("transfer.undo")
        self.undo_transfer_action.triggered.connect(self.undo_curve_transfer)
        self.undo_transfer_action.setEnabled(False)
        edit_menu.addAction(self.undo_transfer_action)
        self.redo_transfer_action = self._localized_action("transfer.redo")
        self.redo_transfer_action.triggered.connect(self.redo_curve_transfer)
        self.redo_transfer_action.setEnabled(False)
        edit_menu.addAction(self.redo_transfer_action)

        self.external_las_insert_action = self._localized_action("external_las.action")
        self.external_las_insert_action.triggered.connect(self.show_external_las_insert)
        edit_menu.addAction(self.external_las_insert_action)
        las_editor_menu.addAction(self.external_las_insert_action)
        self.undo_external_las_insert_action = self._localized_action("external_las.undo")
        self.undo_external_las_insert_action.triggered.connect(self.undo_external_las_insert)
        self.undo_external_las_insert_action.setEnabled(False)
        edit_menu.addAction(self.undo_external_las_insert_action)
        self.redo_external_las_insert_action = self._localized_action("external_las.redo")
        self.redo_external_las_insert_action.triggered.connect(self.redo_external_las_insert)
        self.redo_external_las_insert_action.setEnabled(False)
        edit_menu.addAction(self.redo_external_las_insert_action)

        self.merge_datasets_action = self._localized_action("merge.action")
        self.merge_datasets_action.triggered.connect(self.show_dataset_merge)
        edit_menu.addAction(self.merge_datasets_action)
        las_editor_menu.addAction(self.merge_datasets_action)
        self.undo_merge_action = self._localized_action("merge.undo")
        self.undo_merge_action.triggered.connect(self.undo_dataset_merge)
        self.undo_merge_action.setEnabled(False)
        edit_menu.addAction(self.undo_merge_action)
        self.redo_merge_action = self._localized_action("merge.redo")
        self.redo_merge_action.triggered.connect(self.redo_dataset_merge)
        self.redo_merge_action.setEnabled(False)
        edit_menu.addAction(self.redo_merge_action)

        self.ratio_action = self._localized_action("ratio.action")
        self.ratio_action.triggered.connect(self.calculate_ratios)
        calc_menu.addAction(self.ratio_action)

        self.formula_action = self._localized_action("formula.action")
        self.formula_action.triggered.connect(self.show_formula_profiles)
        calc_menu.addAction(self.formula_action)

        self.gis_reference_action = self._localized_action("petro_reference.action")
        self.gis_reference_action.triggered.connect(self.show_gis_reference_dialog)
        calc_menu.addAction(self.gis_reference_action)
        self.lithology_mapping_action = self._localized_action("lithology_mapping.action")
        self.lithology_mapping_action.triggered.connect(self.show_lithology_mapping_dialog)
        calc_menu.addAction(self.lithology_mapping_action)

        self.custom_formula_action = self._localized_action("shell.custom_formulas")
        self.custom_formula_action.triggered.connect(self.show_custom_formulas)
        calc_menu.addAction(self.custom_formula_action)

        self.lag_correction_action = self._localized_action("lag_correction.action")
        self.lag_correction_action.triggered.connect(self.show_lag_correction)
        calc_menu.addAction(self.lag_correction_action)

        self.time_depth_mapping_action = self._localized_action("time_depth.action")
        self.time_depth_mapping_action.triggered.connect(self.show_time_depth_mapping)
        calc_menu.addAction(self.time_depth_mapping_action)

        self.time_to_depth_action = self._localized_action("time_to_depth.action")
        self.time_to_depth_action.triggered.connect(self.show_time_to_depth_conversion)
        calc_menu.addAction(self.time_to_depth_action)
        self.undo_time_to_depth_action = self._localized_action("time_to_depth.undo")
        self.undo_time_to_depth_action.triggered.connect(self.undo_time_to_depth_conversion)
        self.undo_time_to_depth_action.setEnabled(False)
        edit_menu.addAction(self.undo_time_to_depth_action)
        self.redo_time_to_depth_action = self._localized_action("time_to_depth.redo")
        self.redo_time_to_depth_action.triggered.connect(self.redo_time_to_depth_conversion)
        self.redo_time_to_depth_action.setEnabled(False)
        edit_menu.addAction(self.redo_time_to_depth_action)

        self.nct_action = self._localized_action("nct.action")
        self.nct_action.triggered.connect(self.calculate_nct)
        calc_menu.addAction(self.nct_action)

        self.directional_survey_action = self._localized_action("directional_survey.menu")
        self.directional_survey_action.triggered.connect(self.show_directional_survey)
        calc_menu.addAction(self.directional_survey_action)

        self.geomechanics_action = self._localized_action("geomechanics.action")
        self.geomechanics_action.triggered.connect(self.show_geomechanics_dialog)
        calc_menu.addAction(self.geomechanics_action)

        self.geomechanics_pilot_action = self._localized_action("geomechanics_pilot.action")
        self.geomechanics_pilot_action.triggered.connect(self.show_geomechanics_pilot)
        calc_menu.addAction(self.geomechanics_pilot_action)

        self.interwell_pressure_action = self._localized_action("interwell.action")
        self.interwell_pressure_action.triggered.connect(self.show_interwell_pressure)
        calc_menu.addAction(self.interwell_pressure_action)

        self.integrity_tests_action = self._localized_action("integrity_tests.action")
        self.integrity_tests_action.triggered.connect(self.show_integrity_test_journal)
        calc_menu.addAction(self.integrity_tests_action)

        self.interval_statistics_action = self._localized_action("statistics.action")
        self.interval_statistics_action.triggered.connect(self.show_interval_statistics)
        calc_menu.addAction(self.interval_statistics_action)

        view_menu.addAction(self.project_panel_action)
        view_menu.addAction(self.curve_browser_action)
        view_menu.addAction(self.inspector_panel_action)
        view_menu.addAction(self.interpretation_panel_action)
        view_menu.addAction(self.cursor_panel_action)
        view_menu.addAction(self.interval_statistics_panel_action)
        view_menu.addSeparator()
        self.hide_side_panels_action = QAction(
            self.style().standardIcon(QStyle.StandardPixmap.SP_DialogCloseButton),
            self._t("panel.hide_all"),
            self,
        )
        self.hide_side_panels_action.setProperty("i18n_key", "panel.hide_all")
        self.hide_side_panels_action.setProperty("i18n_tooltip_key", "panel.hide_all_tooltip")
        self.hide_side_panels_action.setToolTip(self._t("panel.hide_all_tooltip"))
        self.hide_side_panels_action.setStatusTip(self._t("panel.hide_all_tooltip"))
        self.hide_side_panels_action.setShortcut("Ctrl+Alt+0")
        self.hide_side_panels_action.triggered.connect(self._hide_side_panels)
        view_menu.addAction(self.hide_side_panels_action)

        self.tablet_workspace_focus_action = self._localized_action(
            "tablet.workspace_focus", checkable=True
        )
        self.tablet_workspace_focus_action.setObjectName("tabletWorkspaceFocusAction")
        self.tablet_workspace_focus_action.setShortcut("F11")
        self.tablet_workspace_focus_action.setIcon(
            self.style().standardIcon(QStyle.StandardPixmap.SP_TitleBarMaxButton)
        )
        self._set_action_help(self.tablet_workspace_focus_action, "tablet.workspace_focus_hint")
        self.tablet_workspace_focus_action.toggled.connect(self._set_tablet_workspace_focus)
        view_menu.addAction(self.tablet_workspace_focus_action)

        self.default_tablet_action = self._localized_action("tablet.build_default")
        self.default_tablet_action.triggered.connect(self.build_default_tablet)
        tablet_menu.addAction(self.default_tablet_action)

        tablet_menu.addAction(self.curve_browser_action)

        tablet_menu.addSeparator()
        self.interval_mode_group = QActionGroup(self)
        self.interval_mode_group.setExclusive(True)
        self.interval_select_action = self._localized_action(
            "interpretations.mode_select", checkable=True
        )
        self.interval_select_action.setChecked(True)
        self.interval_select_action.setShortcut("Alt+1")
        self.interval_select_action.triggered.connect(
            lambda: self.set_interval_interaction_mode(IntervalEditMode.SELECT)
        )
        self.interval_mode_group.addAction(self.interval_select_action)
        tablet_menu.addAction(self.interval_select_action)

        self.interval_create_action = self._localized_action(
            "interpretations.mode_create", checkable=True
        )
        self.interval_create_action.setShortcut("Alt+2")
        self.interval_create_action.triggered.connect(
            lambda: self.set_interval_interaction_mode(IntervalEditMode.CREATE)
        )
        self.interval_mode_group.addAction(self.interval_create_action)
        tablet_menu.addAction(self.interval_create_action)

        self.interval_resize_action = self._localized_action(
            "interpretations.mode_resize", checkable=True
        )
        self.interval_resize_action.setShortcut("Alt+3")
        self.interval_resize_action.triggered.connect(
            lambda: self.set_interval_interaction_mode(IntervalEditMode.RESIZE)
        )
        self.interval_mode_group.addAction(self.interval_resize_action)
        tablet_menu.addAction(self.interval_resize_action)

        self.undo_interpretation_action = self._localized_action("interpretations.undo")
        self.undo_interpretation_action.setShortcut("Ctrl+Alt+Z")
        self.undo_interpretation_action.triggered.connect(self.undo_interpretation_edit)
        tablet_menu.addAction(self.undo_interpretation_action)
        self.redo_interpretation_action = self._localized_action("interpretations.redo")
        self.redo_interpretation_action.setShortcut("Ctrl+Alt+Shift+Z")
        self.redo_interpretation_action.triggered.connect(self.redo_interpretation_edit)
        tablet_menu.addAction(self.redo_interpretation_action)
        self._update_interpretation_history_actions()

        self.tablet_edit_mode_action = self._localized_action("ui.tablet_edit_mode", checkable=True)
        self.tablet_edit_mode_action.setShortcut("F4")
        self.tablet_edit_mode_action.setIcon(
            self.style().standardIcon(QStyle.StandardPixmap.SP_FileDialogDetailedView)
        )
        self._set_action_help(self.tablet_edit_mode_action, "ui.help.tablet_edit_mode")
        self.tablet_edit_mode_action.toggled.connect(self._set_tablet_edit_mode)
        tablet_menu.addAction(self.tablet_edit_mode_action)
        tablet_menu.addSeparator()

        self.save_user_form_action = self._localized_action("ui.save_user_form")
        self.save_user_form_action.setIcon(
            self.style().standardIcon(QStyle.StandardPixmap.SP_DialogSaveButton)
        )
        self._set_action_help(self.save_user_form_action, "ui.help.save_user_form")
        self.save_user_form_action.triggered.connect(self.save_current_tablet_as_user_form)
        tablet_menu.addAction(self.save_user_form_action)

        self.save_preset_action = self._localized_action("tablet.preset_save")
        self.save_preset_action.triggered.connect(self.save_tablet_preset)
        tablet_menu.addAction(self.save_preset_action)
        self.apply_preset_action = self._localized_action("tablet.preset_apply")
        self.apply_preset_action.triggered.connect(self.apply_tablet_preset)
        tablet_menu.addAction(self.apply_preset_action)
        self.delete_preset_action = self._localized_action("tablet.preset_delete")
        self.delete_preset_action.triggered.connect(self.delete_tablet_preset)
        tablet_menu.addAction(self.delete_preset_action)

        self.form_manager_action = self._localized_action("forms.manager_action")
        self.form_manager_action.setIcon(
            self.style().standardIcon(QStyle.StandardPixmap.SP_FileDialogListView)
        )
        self._set_action_help(self.form_manager_action, "ui.help.form_manager")
        self.form_manager_action.triggered.connect(self.show_form_manager)
        forms_menu.addAction(self.form_manager_action)

        self.constructor_action = self._localized_action("constructor.open")
        self.constructor_action.setShortcut("Ctrl+Shift+K")
        self.constructor_action.setIcon(
            self.style().standardIcon(QStyle.StandardPixmap.SP_ComputerIcon)
        )
        self._set_action_help(self.constructor_action, "ui.help.constructor")
        self.constructor_action.triggered.connect(self.show_constructor)
        constructor_menu.addAction(self.constructor_action)
        constructor_menu.addAction(self.form_manager_action)
        constructor_templates_action = self._localized_action("masterlog_templates.action")
        constructor_templates_action.triggered.connect(self.show_masterlog_templates)
        constructor_menu.addAction(constructor_templates_action)
        constructor_header_catalog_action = QAction(
            {
                AppLanguage.RU: "Каталог печатных шапок...",
                AppLanguage.KK: "Баспа тақырыптарының каталогы...",
                AppLanguage.EN: "Print header catalog...",
            }[self.language],
            self,
        )
        constructor_header_catalog_action.triggered.connect(self.show_header_catalog)
        constructor_menu.addAction(constructor_header_catalog_action)
        constructor_logo_catalog_action = QAction(
            {
                AppLanguage.RU: "Каталог логотипов...",
                AppLanguage.KK: "Логотиптар каталогы...",
                AppLanguage.EN: "Logo catalog...",
            }[self.language],
            self,
        )
        constructor_logo_catalog_action.triggered.connect(self.show_logo_catalog)
        constructor_menu.addAction(constructor_logo_catalog_action)

        self.lithology_legend_action = self._localized_action("legend.action")
        self.lithology_legend_action.triggered.connect(self.show_lithology_legend)
        tablet_menu.addAction(self.lithology_legend_action)

        add_track_menu = self._localized_menu("tablet.add_track")
        tablet_menu.addMenu(add_track_menu)
        for title_key, kind in (
            ("tablet.track.depth", TrackKind.DEPTH),
            ("tablet.track.gas", TrackKind.GAS),
            ("tablet.track.dexp_nct", TrackKind.DEXP),
            ("tablet.track.lithology", TrackKind.LITHOLOGY),
            ("tablet.track.stratigraphy", TrackKind.STRATIGRAPHY),
            ("tablet.track.interpretation", TrackKind.INTERPRETATION),
            ("tablet.track.cuttings", TrackKind.CUTTINGS),
            ("tablet.track.calcimetry", TrackKind.CALCIMETRY),
            ("tablet.track.lba", TrackKind.LBA),
            ("tablet.track.description", TrackKind.TEXT),
            ("tablet.track.curve", TrackKind.CURVE),
        ):
            action = self._localized_action(title_key)
            action.triggered.connect(lambda _checked=False, value=kind: self.add_track(value))
            add_track_menu.addAction(action)
            if kind is TrackKind.CURVE:
                self.add_curve_track_action = action
                action.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_FileIcon))
                self._set_action_help(action, "ui.help.add_curve_track")

        tablet_menu.addSeparator()
        width_action = self._localized_action("tablet.change_width")
        width_action.triggered.connect(self.change_selected_track_width)
        tablet_menu.addAction(width_action)

        linear_scale_action = self._localized_action("tablet.linear_scale")
        linear_scale_action.triggered.connect(
            lambda: self.set_selected_track_x_scale(XScale.LINEAR)
        )
        tablet_menu.addAction(linear_scale_action)

        log_scale_action = self._localized_action("tablet.log_scale")
        log_scale_action.triggered.connect(
            lambda: self.set_selected_track_x_scale(XScale.LOGARITHMIC)
        )
        tablet_menu.addAction(log_scale_action)

        range_action = self._localized_action("tablet.set_range")
        range_action.triggered.connect(self.change_selected_track_x_range)
        tablet_menu.addAction(range_action)

        auto_range_action = self._localized_action("tablet.auto_range")
        auto_range_action.triggered.connect(self.reset_selected_track_x_range)
        tablet_menu.addAction(auto_range_action)

        depth_range_action = self._localized_action("tablet.set_depth_range")
        depth_range_action.triggered.connect(self.change_visible_depth_range)
        tablet_menu.addAction(depth_range_action)

        full_depth_action = self._localized_action("tablet.full_depth_range")
        full_depth_action.triggered.connect(self.reset_visible_depth_range)
        tablet_menu.addAction(full_depth_action)

        self.move_left_action = self._localized_action("tablet.move_left")
        self.move_left_action.triggered.connect(lambda: self.move_selected_track(-1))
        self._set_action_help(self.move_left_action, "ui.help.move_left")
        tablet_menu.addAction(self.move_left_action)

        self.move_right_action = self._localized_action("tablet.move_right")
        self.move_right_action.triggered.connect(lambda: self.move_selected_track(1))
        self._set_action_help(self.move_right_action, "ui.help.move_right")
        tablet_menu.addAction(self.move_right_action)

        hide_action = self._localized_action("tablet.hide")
        hide_action.triggered.connect(self.hide_selected_track)
        tablet_menu.addAction(hide_action)

        show_all_action = self._localized_action("tablet.show_all")
        show_all_action.triggered.connect(self.show_all_tracks)
        tablet_menu.addAction(show_all_action)

        self.remove_track_action = self._localized_action("tablet.remove")
        self.remove_track_action.setIcon(
            self.style().standardIcon(QStyle.StandardPixmap.SP_TrashIcon)
        )
        self._set_action_help(self.remove_track_action, "ui.help.remove_track")
        self.remove_track_action.triggered.connect(self.remove_selected_track)
        tablet_menu.addAction(self.remove_track_action)

        self.open_logs_action = self._localized_action("diagnostics.open_logs")
        self.open_logs_action.setIcon(
            self.style().standardIcon(QStyle.StandardPixmap.SP_DirOpenIcon)
        )
        self.open_logs_action.triggered.connect(self.open_log_folder)
        help_menu.addAction(self.open_logs_action)

        self.copy_log_path_action = self._localized_action("diagnostics.copy_log_path")
        self.copy_log_path_action.triggered.connect(self.copy_current_log_path)
        help_menu.addAction(self.copy_log_path_action)

        self.build_diagnostics_action = self._localized_action("diagnostics.build_bundle")
        self.build_diagnostics_action.setIcon(
            self.style().standardIcon(QStyle.StandardPixmap.SP_DialogSaveButton)
        )
        self.build_diagnostics_action.triggered.connect(self.build_diagnostic_bundle)
        help_menu.addAction(self.build_diagnostics_action)

        self.clear_diagnostics_action = self._localized_action("diagnostics.clear_data")
        self.clear_diagnostics_action.setIcon(
            self.style().standardIcon(QStyle.StandardPixmap.SP_TrashIcon)
        )
        self.clear_diagnostics_action.triggered.connect(self.clear_diagnostic_data)
        help_menu.addAction(self.clear_diagnostics_action)
        help_menu.addSeparator()

        about_action = self._localized_action("shell.about")
        about_action.triggered.connect(self.show_about)
        help_menu.addAction(about_action)

    def _toolbar_button(
        self,
        toolbar: QWidget,
        action: QAction,
        *,
        text_beside_icon: bool = True,
        icon_size: int = 22,
    ) -> QToolButton:
        button = QToolButton(toolbar)
        button.setDefaultAction(action)
        button.setIconSize(QSize(icon_size, icon_size))
        button.setPopupMode(QToolButton.ToolButtonPopupMode.DelayedPopup)
        button.setToolButtonStyle(
            Qt.ToolButtonStyle.ToolButtonTextBesideIcon
            if text_beside_icon
            else Qt.ToolButtonStyle.ToolButtonIconOnly
        )
        button.setAutoRaise(False)
        button.setMinimumWidth(0)
        return button

    @staticmethod
    def _toolbar_separator_widget(parent: QWidget) -> QFrame:
        separator = QFrame(parent)
        separator.setObjectName("toolbarSeparator")
        separator.setFrameShape(QFrame.Shape.VLine)
        separator.setFrameShadow(QFrame.Shadow.Sunken)
        separator.setFixedWidth(8)
        separator.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)
        return separator

    def _create_home_page(self) -> None:
        self.home_page = HomePage(
            (
                HomeAction(
                    self.open_data_action,
                    "home.import_description",
                    "homeImportButton",
                    primary=True,
                ),
                HomeAction(
                    self.open_project_action,
                    "home.open_project_description",
                    "homeOpenProjectButton",
                    primary=True,
                ),
                HomeAction(
                    self.new_las_action,
                    "home.new_las_description",
                    "homeNewLasButton",
                ),
                HomeAction(
                    self.paradox_batch_action,
                    "home.batch_description",
                    "homeBatchButton",
                ),
                HomeAction(
                    self.form_manager_action,
                    "home.forms_description",
                    "homeFormsButton",
                ),
                HomeAction(
                    self.constructor_action,
                    "home.constructor_description",
                    "homeConstructorButton",
                ),
            ),
            self.workspace_action,
            language=self.language,
        )
        self.central_stack = QStackedWidget(self)
        self.central_stack.setObjectName("centralWorkspaceStack")
        self.central_stack.addWidget(self.home_page)
        self.central_stack.addWidget(self.tabs)
        self.central_stack.setCurrentWidget(self.home_page)
        self.setCentralWidget(self.central_stack)

    def _show_home(self) -> None:
        self._workspace_controller.show_home()

    def _show_home_from_interpretation_report(self) -> None:
        report_dialog = getattr(self, "interpretation_report_dialog", None)
        if report_dialog is not None and report_dialog.isVisible():
            report_dialog.hide()
        self._show_home()

    def _show_workspace(self, widget: QWidget | None = None) -> None:
        self._workspace_controller.show_workspace(widget)

    def show_file_workspace(self) -> None:
        self.tabs.setCurrentWidget(self.file_workspace)
        self.central_stack.setCurrentWidget(self.tabs)
        self.statusBar().showMessage(FileWorkspaceWidget.tab_title(self.language.value))

    def _create_toolbar(self) -> None:
        self.main_toolbar = _ResponsiveCommandBar(self, margins=(10, 7, 10, 7))
        self.main_toolbar.setObjectName("mainToolbar")
        # Keep the complete main row inside one QWidget. This deliberately
        # bypasses QToolBar's private extension button, which may be inserted
        # asynchronously by the Windows style after a DPI or monitor change.
        self.main_toolbar_row = _ResponsiveToolbarRow(self.main_toolbar)
        self.main_toolbar_row.setObjectName("mainToolbarRow")
        self.main_toolbar_row.setMinimumWidth(0)
        self.main_toolbar_row.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        self.main_toolbar_layout = QHBoxLayout(self.main_toolbar_row)
        self.main_toolbar_layout.setContentsMargins(0, 0, 0, 0)
        self.main_toolbar_layout.setSpacing(7)

        self.home_button = self._toolbar_button(self.main_toolbar_row, self.home_action)
        self.las_editor_button = self._toolbar_button(self.main_toolbar_row, self.las_editor_action)
        self.form_manager_button = self._toolbar_button(
            self.main_toolbar_row, self.form_manager_action
        )
        self.constructor_button = self._toolbar_button(
            self.main_toolbar_row, self.constructor_action
        )
        self.open_project_button = self._toolbar_button(
            self.main_toolbar_row, self.open_project_action
        )
        self.open_data_button = self._toolbar_button(self.main_toolbar_row, self.open_data_action)
        self.save_button = self._toolbar_button(self.main_toolbar_row, self.save_action)
        self.pencil_button = self._toolbar_button(self.main_toolbar_row, self.pencil_action)
        self.cursor_line_button = self._toolbar_button(
            self.main_toolbar_row, self.cursor_line_action
        )

        self._main_toolbar_separator_home = self._toolbar_separator_widget(self.main_toolbar_row)
        self._main_toolbar_separator_files = self._toolbar_separator_widget(self.main_toolbar_row)
        self._main_toolbar_separator_tools = self._toolbar_separator_widget(self.main_toolbar_row)

        self.main_toolbar_layout.addWidget(self.home_button)
        self.main_toolbar_layout.addWidget(self._main_toolbar_separator_home)
        self.main_toolbar_layout.addWidget(self.las_editor_button)
        self.main_toolbar_layout.addWidget(self.form_manager_button)
        self.main_toolbar_layout.addWidget(self.constructor_button)
        self.main_toolbar_layout.addWidget(self._main_toolbar_separator_files)
        self.main_toolbar_layout.addWidget(self.open_project_button)
        self.main_toolbar_layout.addWidget(self.open_data_button)
        self.main_toolbar_layout.addWidget(self.save_button)
        self.main_toolbar_layout.addWidget(self._main_toolbar_separator_tools)
        self.main_toolbar_layout.addWidget(self.pencil_button)
        self.main_toolbar_layout.addWidget(self.cursor_line_button)

        self.main_toolbar_overflow_menu = QMenu(self.main_toolbar_row)
        for action in (
            self.home_action,
            self.las_editor_action,
            self.form_manager_action,
            self.constructor_action,
            self.open_project_action,
            self.open_data_action,
            self.save_action,
            self.pencil_action,
            self.cursor_line_action,
        ):
            self.main_toolbar_overflow_menu.addAction(action)
        self.main_toolbar_overflow_button = QToolButton(self.main_toolbar_row)
        self.main_toolbar_overflow_button.setObjectName("mainToolbarOverflowButton")
        self.main_toolbar_overflow_button.setText("⋯")
        self.main_toolbar_overflow_button.setToolTip(self._t("toolbar.more_actions"))
        self.main_toolbar_overflow_button.setMenu(self.main_toolbar_overflow_menu)
        self.main_toolbar_overflow_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.main_toolbar_overflow_button.setAutoRaise(False)
        self.main_toolbar_overflow_button.setFixedWidth(38)
        self.main_toolbar_layout.addWidget(self.main_toolbar_overflow_button)
        self.main_toolbar_overflow_button.hide()

        self.main_toolbar_spacer = QWidget(self.main_toolbar_row)
        self.main_toolbar_spacer.setMinimumWidth(0)
        self.main_toolbar_spacer.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred
        )
        self.main_toolbar_layout.addWidget(self.main_toolbar_spacer, 1)
        self.edit_mode_button = self._toolbar_button(
            self.main_toolbar_row, self.tablet_edit_mode_action
        )
        self.edit_mode_button.setObjectName("tabletEditModeToolbarButton")
        self.edit_mode_button.setMinimumWidth(34)
        self.edit_mode_button.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Preferred)
        self.main_toolbar_layout.addWidget(self.edit_mode_button)

        self.main_toolbar.set_content_widget(self.main_toolbar_row)

        self.form_edit_toolbar = _ResponsiveCommandBar(self, margins=(7, 4, 7, 4))
        self.form_edit_toolbar.setObjectName("formEditToolbar")
        self.form_edit_row = _ResponsiveToolbarRow(self.form_edit_toolbar)
        self.form_edit_row.setObjectName("formEditToolbarRow")
        self.form_edit_row.setMinimumWidth(0)
        self.form_edit_row.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.form_edit_layout = QHBoxLayout(self.form_edit_row)
        self.form_edit_layout.setContentsMargins(0, 0, 0, 0)
        self.form_edit_layout.setSpacing(4)

        self.form_edit_caption = QLabel(self._t("ui.form_edit_toolbar"), self.form_edit_row)
        self.form_edit_caption.setObjectName("formEditToolbarCaption")
        self.form_edit_caption.setToolTip(self._t("ui.help.tablet_edit_mode"))
        self.form_edit_layout.addWidget(self.form_edit_caption)

        form_actions = (
            self.annotation_callout_action,
            self.annotation_comment_action,
            self.annotation_image_action,
            self.annotation_symbol_action,
            self.annotation_manager_toolbar_action,
            self.annotation_edit_selected_action,
            self.annotation_delete_selected_action,
            self.add_curve_track_action,
            self.edit_selected_track_action,
            self.move_left_action,
            self.move_right_action,
            self.remove_track_action,
            self.save_user_form_action,
        )
        self._form_toolbar_buttons = {
            action: self._toolbar_button(self.form_edit_row, action, icon_size=18)
            for action in form_actions
        }
        for action in form_actions[:7]:
            self.form_edit_layout.addWidget(self._form_toolbar_buttons[action])
        self._form_toolbar_separator_annotations = self._toolbar_separator_widget(
            self.form_edit_row
        )
        self.form_edit_layout.addWidget(self._form_toolbar_separator_annotations)
        for action in form_actions[7:12]:
            self.form_edit_layout.addWidget(self._form_toolbar_buttons[action])
        self._form_toolbar_separator_tracks = self._toolbar_separator_widget(self.form_edit_row)
        self.form_edit_layout.addWidget(self._form_toolbar_separator_tracks)
        self.form_edit_layout.addWidget(self._form_toolbar_buttons[self.save_user_form_action])

        self.form_edit_overflow_menu = QMenu(self.form_edit_row)
        for action in form_actions:
            self.form_edit_overflow_menu.addAction(action)
        self.form_edit_overflow_button = QToolButton(self.form_edit_row)
        self.form_edit_overflow_button.setObjectName("formEditToolbarOverflowButton")
        self.form_edit_overflow_button.setText("⋯")
        self.form_edit_overflow_button.setToolTip(self._t("toolbar.more_actions"))
        self.form_edit_overflow_button.setMenu(self.form_edit_overflow_menu)
        self.form_edit_overflow_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.form_edit_overflow_button.setAutoRaise(False)
        self.form_edit_overflow_button.setFixedWidth(34)
        self.form_edit_layout.addWidget(self.form_edit_overflow_button)
        self.form_edit_overflow_button.hide()
        self.form_edit_layout.addStretch(1)

        self.form_edit_toolbar.set_content_widget(self.form_edit_row)
        self.form_edit_toolbar.hide()

        # The two command rows are regular central widgets, not native docked
        # QMainWindow toolbars.  This prevents Windows/Qt from increasing the
        # native minimum width after F4, action state or monitor/DPI changes.
        workspace = self.takeCentralWidget()
        if workspace is None:
            raise RuntimeError("Central workspace must exist before toolbars")
        self.toolbar_host = _ResponsiveToolbarHost(self)
        self.toolbar_host.setObjectName("responsiveToolbarHost")
        self.toolbar_host.setMinimumWidth(0)
        self.toolbar_host.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.toolbar_host_layout = QVBoxLayout(self.toolbar_host)
        self.toolbar_host_layout.setContentsMargins(0, 0, 0, 0)
        self.toolbar_host_layout.setSpacing(0)
        self.toolbar_host_layout.addWidget(self.main_toolbar)
        self.toolbar_host_layout.addWidget(self.form_edit_toolbar)

        self.workspace_shell = QWidget(self)
        self.workspace_shell.setObjectName("workspaceShell")
        self.workspace_shell.setMinimumWidth(0)
        self.workspace_shell.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Expanding)
        self.workspace_shell_layout = QVBoxLayout(self.workspace_shell)
        self.workspace_shell_layout.setContentsMargins(0, 0, 0, 0)
        self.workspace_shell_layout.setSpacing(0)
        self.workspace_shell_layout.addWidget(self.toolbar_host)
        self.workspace_shell_layout.addWidget(workspace, 1)
        self.setCentralWidget(self.workspace_shell)

        # Toolbars must never impose a desktop-sized minimum width on the main
        # window.  Their labels are reduced adaptively when the available width
        # is insufficient; full commands remain available through tooltips and
        # the application menus.
        self.main_toolbar.setMinimumWidth(0)
        self.form_edit_toolbar.setMinimumWidth(0)
        self.main_toolbar.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.form_edit_toolbar.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._main_toolbar_compact_buttons = (
            self.home_button,
            self.las_editor_button,
            self.form_manager_button,
            self.constructor_button,
            self.open_project_button,
            self.open_data_button,
            self.save_button,
            self.pencil_button,
            self.cursor_line_button,
        )
        self._main_toolbar_compact_actions: tuple[QAction, ...] = ()
        self._main_toolbar_overflow_candidates = (
            ("home", self.home_button),
            ("constructor", self.constructor_button),
            ("pencil", self.pencil_button),
            ("cursor", self.cursor_line_button),
            ("las_editor", self.las_editor_button),
            ("forms", self.form_manager_button),
            ("open_project", self.open_project_button),
            ("open_data", self.open_data_button),
            ("save", self.save_button),
        )
        self._main_toolbar_separators = (
            self._main_toolbar_separator_home,
            self._main_toolbar_separator_files,
            self._main_toolbar_separator_tools,
        )
        self._form_toolbar_overflow_candidates = (
            ("move_right", self._form_toolbar_buttons[self.move_right_action]),
            ("move_left", self._form_toolbar_buttons[self.move_left_action]),
            ("remove_track", self._form_toolbar_buttons[self.remove_track_action]),
            ("edit_track", self._form_toolbar_buttons[self.edit_selected_track_action]),
            ("add_track", self._form_toolbar_buttons[self.add_curve_track_action]),
            (
                "delete_annotation",
                self._form_toolbar_buttons[self.annotation_delete_selected_action],
            ),
            ("edit_annotation", self._form_toolbar_buttons[self.annotation_edit_selected_action]),
            (
                "manage_annotations",
                self._form_toolbar_buttons[self.annotation_manager_toolbar_action],
            ),
            ("image", self._form_toolbar_buttons[self.annotation_image_action]),
            ("comment", self._form_toolbar_buttons[self.annotation_comment_action]),
            ("callout", self._form_toolbar_buttons[self.annotation_callout_action]),
            ("symbol", self._form_toolbar_buttons[self.annotation_symbol_action]),
            ("save_form", self._form_toolbar_buttons[self.save_user_form_action]),
        )
        self._form_toolbar_separators = (
            self._form_toolbar_separator_annotations,
            self._form_toolbar_separator_tracks,
        )
        self._main_toolbar_is_compact = False
        self._main_toolbar_is_ultra_compact = False
        self._form_toolbar_is_compact = False
        self._form_toolbar_is_ultra_compact = False

        # Every action receives at least a localized caption/shortcut tooltip;
        # high-value actions keep their more detailed help text above.
        self._retranslate_registered_actions()
        self.form_edit_toolbar.visibilityChanged.connect(
            lambda _visible: self._schedule_toolbar_adaptation()
        )
        for action in (
            self.home_action,
            self.las_editor_action,
            self.form_manager_action,
            self.constructor_action,
            self.open_project_action,
            self.open_data_action,
            self.save_action,
            self.pencil_action,
            self.cursor_line_action,
            self.tablet_edit_mode_action,
            *form_actions,
        ):
            action.changed.connect(self._schedule_toolbar_adaptation)
        self._schedule_toolbar_adaptation()

    @staticmethod
    def _set_toolbar_action_style(
        toolbar: QWidget, action: QAction, style: Qt.ToolButtonStyle
    ) -> None:
        widget_for_action = getattr(toolbar, "widgetForAction", None)
        button = widget_for_action(action) if callable(widget_for_action) else None
        if isinstance(button, QToolButton):
            button.setToolButtonStyle(style)

    def _set_main_toolbar_visual_mode(self, compact: bool, ultra_compact: bool) -> None:
        style = (
            Qt.ToolButtonStyle.ToolButtonIconOnly
            if compact
            else Qt.ToolButtonStyle.ToolButtonTextBesideIcon
        )
        for button in self._main_toolbar_compact_buttons:
            button.setToolButtonStyle(style)
        for action in self._main_toolbar_compact_actions:
            self._set_toolbar_action_style(self.main_toolbar, action, style)
        self.edit_mode_button.setToolButtonStyle(
            Qt.ToolButtonStyle.ToolButtonIconOnly
            if ultra_compact
            else Qt.ToolButtonStyle.ToolButtonTextBesideIcon
        )

    def _set_form_toolbar_visual_mode(self, compact: bool, ultra_compact: bool) -> None:
        style = (
            Qt.ToolButtonStyle.ToolButtonIconOnly
            if compact
            else Qt.ToolButtonStyle.ToolButtonTextBesideIcon
        )
        for button in self._form_toolbar_buttons.values():
            button.setToolButtonStyle(style)
        self.form_edit_caption.setText("F4" if ultra_compact else self._t("ui.form_edit_toolbar"))
        self.form_edit_caption.setMinimumWidth(0)
        self.form_edit_caption.setMaximumWidth(32 if ultra_compact else 240)

    @staticmethod
    def _responsive_row_required_width(
        layout: QHBoxLayout,
        *,
        expanding_widget: QWidget | None = None,
        hidden_widget_ids: set[int] | None = None,
        chrome_width: int = 24,
    ) -> int:
        """Measure one custom toolbar row without native QToolBar state.

        The row contains every visible button inside one constrained QWidget,
        so the private Qt extension button is never part of this calculation.
        Explicit overflow membership is used instead of QWidget visibility,
        which can lag behind a Windows DPI/monitor transition.
        """

        from geoworkbench.ui.toolbar_adaptation import required_toolbar_width

        hidden = hidden_widget_ids or set()
        widths: list[int] = []
        for index in range(layout.count()):
            item = layout.itemAt(index)
            if item is None:
                continue
            widget = item.widget()
            if widget is None or widget is expanding_widget or id(widget) in hidden:
                continue
            widget.ensurePolished()
            widths.append(
                max(
                    1,
                    widget.sizeHint().width(),
                    widget.minimumSizeHint().width(),
                    widget.minimumWidth(),
                )
            )
        margins = layout.contentsMargins()
        chrome = max(0, int(chrome_width)) + margins.left() + margins.right()
        return required_toolbar_width(widths, spacing=max(0, layout.spacing()), chrome_width=chrome)

    def _toolbar_required_width(
        self, toolbar: QWidget, *, expanding_widget: QWidget | None = None
    ) -> int:
        if toolbar is self.main_toolbar:
            hidden_keys = set(self._main_toolbar_overflow_signature)
            hidden_ids = {
                id(widget)
                for key, widget in self._main_toolbar_overflow_candidates
                if key in hidden_keys
            }
            if not hidden_keys:
                hidden_ids.add(id(self.main_toolbar_overflow_button))
            else:
                hidden_ids.update(id(item) for item in self._main_toolbar_separators)
            return self._responsive_row_required_width(
                self.main_toolbar_layout,
                expanding_widget=self.main_toolbar_spacer,
                hidden_widget_ids=hidden_ids,
                chrome_width=28,
            )

        if toolbar is self.form_edit_toolbar:
            hidden_keys = set(self._form_toolbar_overflow_signature)
            hidden_ids = {
                id(widget)
                for key, widget in self._form_toolbar_overflow_candidates
                if key in hidden_keys
            }
            if not hidden_keys:
                hidden_ids.add(id(self.form_edit_overflow_button))
            else:
                hidden_ids.update(id(item) for item in self._form_toolbar_separators)
            return self._responsive_row_required_width(
                self.form_edit_layout,
                hidden_widget_ids=hidden_ids,
                chrome_width=24,
            )

        return max(1, toolbar.sizeHint().width())

    def _measure_main_toolbar_mode(self, compact: bool, ultra_compact: bool) -> int:
        self._set_main_toolbar_visual_mode(compact, ultra_compact)
        return self._toolbar_required_width(
            self.main_toolbar, expanding_widget=self.main_toolbar_spacer
        )

    def _measure_form_toolbar_mode(self, compact: bool, ultra_compact: bool) -> int:
        self._set_form_toolbar_visual_mode(compact, ultra_compact)
        return self._toolbar_required_width(self.form_edit_toolbar)

    def _set_main_toolbar_overflow(self, hidden_keys: tuple[str, ...]) -> None:
        """Move low-priority commands to our menu inside the fixed row."""

        normalized = tuple(hidden_keys)
        if normalized == self._main_toolbar_overflow_signature:
            return
        self._main_toolbar_overflow_signature = normalized
        hidden = set(normalized)
        for key, widget in self._main_toolbar_overflow_candidates:
            widget.setVisible(key not in hidden)
        self.main_toolbar_overflow_button.setVisible(bool(hidden))
        for separator in self._main_toolbar_separators:
            separator.setVisible(not bool(hidden))
        self.main_toolbar_layout.activate()
        self.main_toolbar_row.updateGeometry()

    def _set_form_toolbar_overflow(self, hidden_keys: tuple[str, ...]) -> None:
        normalized = tuple(hidden_keys)
        if normalized == self._form_toolbar_overflow_signature:
            return
        self._form_toolbar_overflow_signature = normalized
        hidden = set(normalized)
        for key, widget in self._form_toolbar_overflow_candidates:
            widget.setVisible(key not in hidden)
        self.form_edit_overflow_button.setVisible(bool(hidden))
        for separator in self._form_toolbar_separators:
            separator.setVisible(not bool(hidden))
        self.form_edit_layout.activate()
        self.form_edit_row.updateGeometry()

    @staticmethod
    def _overflow_candidate_widths(
        candidates: tuple[tuple[str, QWidget], ...], spacing: int
    ) -> list[int]:
        widths: list[int] = []
        for _key, widget in candidates:
            widget.ensurePolished()
            widths.append(
                max(1, widget.sizeHint().width(), widget.minimumSizeHint().width())
                + max(0, int(spacing))
            )
        return widths

    def _fit_main_toolbar_overflow(self, available: int) -> None:
        """Guarantee that the pinned edit button remains inside the row."""

        self._set_main_toolbar_overflow(())
        required = self._toolbar_required_width(
            self.main_toolbar, expanding_widget=self.main_toolbar_spacer
        )
        candidate_widths = self._overflow_candidate_widths(
            self._main_toolbar_overflow_candidates, self.main_toolbar_layout.spacing()
        )
        count = overflow_item_count(
            available,
            required,
            candidate_widths,
            overflow_button_width=max(38, self.main_toolbar_overflow_button.sizeHint().width()),
            safety_margin=28,
        )
        hidden = [key for key, _widget in self._main_toolbar_overflow_candidates[:count]]
        self._set_main_toolbar_overflow(tuple(hidden))
        for key, _widget in self._main_toolbar_overflow_candidates[count:]:
            required = self._toolbar_required_width(
                self.main_toolbar, expanding_widget=self.main_toolbar_spacer
            )
            if required <= max(0, available - 28):
                break
            hidden.append(key)
            self._set_main_toolbar_overflow(tuple(hidden))

    def _fit_form_toolbar_overflow(self, available: int) -> None:
        self._set_form_toolbar_overflow(())
        required = self._toolbar_required_width(self.form_edit_toolbar)
        candidate_widths = self._overflow_candidate_widths(
            self._form_toolbar_overflow_candidates, self.form_edit_layout.spacing()
        )
        count = overflow_item_count(
            available,
            required,
            candidate_widths,
            overflow_button_width=max(34, self.form_edit_overflow_button.sizeHint().width()),
            safety_margin=24,
        )
        hidden = [key for key, _widget in self._form_toolbar_overflow_candidates[:count]]
        self._set_form_toolbar_overflow(tuple(hidden))
        for key, _widget in self._form_toolbar_overflow_candidates[count:]:
            required = self._toolbar_required_width(self.form_edit_toolbar)
            if required <= max(0, available - 24):
                break
            hidden.append(key)
            self._set_form_toolbar_overflow(tuple(hidden))

    def _cap_toolbar_rows_to_window(self) -> int:
        """Hard-limit custom rows to the current logical window width.

        This is intentionally independent of QToolBar.sizeHint().  The native
        toolbar can briefly keep an obsolete DPI-dependent width after F4 is
        toggled or the window is moved between screens.  A fixed row cap makes
        it geometrically impossible for either row to enlarge the main window
        or place the pinned right-side command outside the viewport.
        """

        window_width = max(1, int(self.contentsRect().width() or self.width()))
        toolbar_host = getattr(self, "toolbar_host", None)
        host_widget = toolbar_host if isinstance(toolbar_host, QWidget) else self
        host_width = int(host_widget.contentsRect().width())
        if host_width <= 0:
            host_width = window_width
        available_width = max(1, min(window_width, host_width))

        # As ordinary central widgets the toolbar shells fill the host.  Cap
        # both command bars and their single custom rows, leaving space for the
        # QToolBar frame/padding.  The cap is derived only from current geometry
        # and can never feed a wider minimum back to the native window.
        self.main_toolbar.setMaximumWidth(available_width)
        self.form_edit_toolbar.setMaximumWidth(available_width)
        # Use the host width directly. The command frame's current geometry may
        # still contain the previous narrow maximum during the first layout
        # pass after a window expansion.
        main_cap = max(80, available_width - 18)
        self.main_toolbar_row.setFixedWidth(main_cap)

        form_cap = max(80, available_width - 16)
        self.form_edit_row.setFixedWidth(form_cap)
        return main_cap

    def _schedule_toolbar_adaptation(self) -> None:
        """Run immediate and delayed passes after action/visibility changes."""

        if not hasattr(self, "main_toolbar"):
            return
        QTimer.singleShot(0, self, self._update_toolbar_adaptation)
        QTimer.singleShot(60, self, self._update_toolbar_adaptation)
        QTimer.singleShot(180, self, self._update_toolbar_adaptation)

    def _update_toolbar_adaptation(self) -> None:
        """Keep both top toolbars inside the actual logical window width."""

        if not hasattr(self, "main_toolbar") or self._toolbar_adaptation_in_progress:
            return
        self._toolbar_adaptation_in_progress = True
        try:
            row_cap = self._cap_toolbar_rows_to_window()
            available = max(120, row_cap - 4)
            self._set_main_toolbar_overflow(())
            self._set_form_toolbar_overflow(())

            main_expanded = self._measure_main_toolbar_mode(False, False)
            main_compact = self._measure_main_toolbar_mode(True, False)
            main_ultra = self._measure_main_toolbar_mode(True, True)
            main_mode = choose_toolbar_adaptation(
                available,
                main_expanded,
                main_compact,
                main_ultra,
                currently_compact=self._main_toolbar_is_compact,
                currently_ultra_compact=self._main_toolbar_is_ultra_compact,
            )

            form_expanded = self._measure_form_toolbar_mode(False, False)
            form_compact = self._measure_form_toolbar_mode(True, False)
            form_ultra = self._measure_form_toolbar_mode(True, True)
            form_mode = choose_toolbar_adaptation(
                available,
                form_expanded,
                form_compact,
                form_ultra,
                currently_compact=self._form_toolbar_is_compact,
                currently_ultra_compact=self._form_toolbar_is_ultra_compact,
            )

            self._apply_main_toolbar_mode(main_mode.compact, main_mode.ultra_compact)
            self._fit_main_toolbar_overflow(available)
            self._apply_form_toolbar_mode(form_mode.compact, form_mode.ultra_compact)
            self._fit_form_toolbar_overflow(available)
        finally:
            self._toolbar_adaptation_in_progress = False

    def _apply_main_toolbar_mode(self, compact: bool, ultra_compact: bool) -> None:
        self._set_main_toolbar_visual_mode(compact, ultra_compact)
        self._main_toolbar_is_compact = compact
        self._main_toolbar_is_ultra_compact = ultra_compact

    def _apply_form_toolbar_mode(self, compact: bool, ultra_compact: bool) -> None:
        self._set_form_toolbar_visual_mode(compact, ultra_compact)
        self._form_toolbar_is_compact = compact
        self._form_toolbar_is_ultra_compact = ultra_compact

    def toggle_cursor_line(self, enabled: bool) -> None:
        self.tablet_view.set_cursor_enabled(enabled)
        self.cursor_line_settings = CursorLineSettings(
            self.cursor_line_settings.color, self.cursor_line_settings.width, enabled
        )
        self.user_profile_settings.save_cursor_line_settings(self.cursor_line_settings)
        if enabled:
            self._show_workspace(self.tablet_view)
        else:
            self.statusBar().clearMessage()

    def _show_cursor_values(self, depth: float, summary: str) -> None:
        if self.session.current_tablet_layout is not None:
            self.tablet_controller.set_cursor_depth(depth)
        if self.cursor_line_action.isChecked():
            self.statusBar().showMessage(summary)
            self.cursor_values.setPlainText(summary.replace(" | ", "\n"))

    def configure_cursor_line(self) -> None:
        color = QColorDialog.getColor(parent=self, title=self._t("cursor.color_title"))
        if not color.isValid():
            return
        width, accepted = QInputDialog.getDouble(
            self,
            self._t("cursor.width_title"),
            self._t("cursor.width_prompt"),
            2.0,
            0.5,
            10.0,
            1,
        )
        if accepted:
            self.tablet_view.set_cursor_style(color.name(), width)
            self.cursor_line_settings = CursorLineSettings(
                color.name(), width, self.cursor_line_action.isChecked()
            )
            self.user_profile_settings.save_cursor_line_settings(self.cursor_line_settings)

    def open_data(self) -> None:
        filename, _selected_filter = QFileDialog.getOpenFileName(
            self,
            self._t("import.select_file"),
            "",
            self._t("import.supported_filter"),
        )
        if filename:
            self._import_job_controller.dispatch_path(Path(filename))

    def change_language(self, language: AppLanguage) -> None:
        if language is self.language:
            action = self.language_actions.get(language)
            if action is not None:
                action.setChecked(True)
            return

        self.language = language
        self.localizer = Localizer.create(language)
        self.language_settings.save(language)
        self._retranslate_ui()
        self.statusBar().showMessage(
            self._t(
                "language.changed.message",
                language=LANGUAGE_NAMES[language],
            ),
            5000,
        )

    def change_tabular_export_language(self, language: AppLanguage) -> None:
        """Keep the operator UI language independent of file exports."""
        self.tabular_export_language = language
        self.tabular_export_language_settings.save(language)
        for value, action in self.tabular_export_language_actions.items():
            action.setChecked(value is language)
        self.statusBar().showMessage(
            self._t("selection_export.output_language_changed", language=LANGUAGE_NAMES[language]),
            5000,
        )

    def _retranslate_ui(self) -> None:
        self.tabular_export_language_menu.setTitle(
            self._t("selection_export.output_language")
        )
        self.tabs.setTabText(0, self._t("tab.curves"))
        self.tabs.setTabText(1, self._t("tab.table"))
        self.tabs.setTabText(2, self._t("tab.tablet"))
        self.tabs.setTabText(3, FileWorkspaceWidget.tab_title(self.language.value))
        self.tabs.setTabText(4, InterpretationReportWorkspace.tab_title(self.language))
        self.file_workspace_action.setText(FileWorkspaceWidget.tab_title(self.language.value))

        self.project_dock.setWindowTitle(self._t("dock.project"))
        self.curve_browser_dock.setWindowTitle(self._t("curve_browser.title"))
        self.inspector_dock.setWindowTitle(self._t("dock.inspector"))
        self.interpretation_properties_dock.setWindowTitle(
            self._t("interpretations.properties_title")
        )
        self.issues_dock.setWindowTitle(self._t("dock.log"))
        self.cursor_dock.setWindowTitle(self._t("cursor.panel_title"))
        self.interval_statistics_dock.setWindowTitle(self._t("statistics.panel_title"))
        self.tree.setHeaderLabel(self._t("explorer.title"))
        self.left_panel_rail.setWindowTitle(self._t("panel.left_rail"))
        self.right_panel_rail.setWindowTitle(self._t("panel.right_rail"))
        self.main_toolbar.setWindowTitle(self._t("toolbar.main"))
        self.form_edit_toolbar.setWindowTitle(self._t("ui.form_edit_toolbar"))
        self.form_edit_caption.setText(self._t("ui.form_edit_toolbar"))
        self.form_edit_caption.setToolTip(self._t("ui.help.tablet_edit_mode"))
        if hasattr(self, "main_toolbar_overflow_button"):
            self.main_toolbar_overflow_button.setToolTip(self._t("toolbar.more_actions"))
        self.home_page.retranslate(self.language)

        self._retranslate_registered_actions()
        for current_language, action in self.language_actions.items():
            action.setChecked(current_language is self.language)

        for widget in (
            self.curve_view,
            self.las_table_editor,
            self.tablet_view,
            self.curve_browser,
            self.inspector,
            self.interpretation_properties,
            self.interval_statistics_panel,
            self.interpretation_report_workspace,
        ):
            setter = getattr(widget, "set_language", None)
            if callable(setter):
                setter(self.language)

        if self._interpretation_dialog is not None:
            setter = getattr(self._interpretation_dialog, "set_language", None)
            if callable(setter):
                setter(self.language)

        self._refresh_tree()
        self._update_title()
        QTimer.singleShot(0, self, self._update_toolbar_adaptation)

    def select_user_profile(self) -> None:
        profiles = self.user_profile_settings.profiles()
        create_label = self._t("profile.create")
        labels = [f"{item.display_name} — {item.organization}" for item in profiles]
        selected, accepted = QInputDialog.getItem(
            self,
            self._t("profile.title"),
            self._t("profile.select"),
            [*labels, create_label],
            0,
            False,
        )
        if not accepted:
            return
        if selected == create_label:
            name, accepted = QInputDialog.getText(
                self, self._t("profile.title"), self._t("profile.name")
            )
            if not accepted:
                return
            organization, accepted = QInputDialog.getText(
                self, self._t("profile.title"), self._t("profile.organization")
            )
            if not accepted:
                return
            try:
                profile = self.user_profile_settings.create(name, organization)
            except ValueError as exc:
                QMessageBox.warning(self, self._t("profile.title"), str(exc))
                return
        else:
            index = labels.index(selected)
            profile = self.user_profile_settings.select(profiles[index].profile_id)
        self.statusBar().showMessage(self._t("profile.active", name=profile.display_name))
        self.print_page_settings = self.user_profile_settings.print_page_settings()
        self.print_export_preferences = self.user_profile_settings.print_export_preferences()
        self.las_table_editor.set_number_formats(self.user_profile_settings.table_number_formats())

    def _select_las_import_mode(self) -> LasImportMode | None:
        mode_labels = {
            self._t("import.las_mode.compatible"): LasImportMode.COMPATIBLE,
            self._t("import.las_mode.strict"): LasImportMode.STRICT,
            self._t("import.las_mode.manual"): LasImportMode.MANUAL,
        }
        selected_mode, accepted = QInputDialog.getItem(
            self,
            self._t("import.las_mode.title"),
            self._t("import.las_mode.prompt"),
            list(mode_labels),
            0,
            False,
        )
        if not accepted:
            return None
        return mode_labels[selected_mode]

    def open_las_advanced(self) -> None:
        import_mode = self._select_las_import_mode()
        if import_mode is not None:
            self.open_las(import_mode=import_mode)

    def open_las(
        self,
        source: str | Path | None = None,
        *,
        import_mode: LasImportMode = LasImportMode.COMPATIBLE,
    ) -> None:
        if source is None:
            filenames, _ = QFileDialog.getOpenFileNames(
                self,
                self._t("import.select_las"),
                "",
                "LAS (*.las)",
            )
        else:
            filenames = [str(source)]
        if not filenames:
            return
        self._open_las_files(tuple(Path(filename) for filename in filenames), import_mode)

    def _open_generated_las(self, payload: object) -> None:
        paths = tuple(
            Path(item).expanduser().resolve()
            for item in (payload if isinstance(payload, (tuple, list)) else (payload,))
            if item
        )
        if paths:
            self._open_las_files(paths, LasImportMode.COMPATIBLE)

    def _confirm_las_review(
        self,
        source: Path,
        issues: tuple[LasImportIssue, ...],
    ) -> bool:
        messages = "\n".join(f"• {issue.message}" for issue in issues)
        answer = QMessageBox.question(
            self,
            f"Ручная проверка: {source.name}",
            messages + "\n\nОткрыть файл без автоматического исправления?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return answer == QMessageBox.StandardButton.Yes

    def _review_imported_dataset(
        self,
        dataset: Dataset,
        source_kind: ImportSourceKind,
        source: Path,
    ) -> Dataset | None:
        dialog = ImportReviewDialog(
            dataset,
            source,
            source_kind,
            self,
            language=self.language,
        )
        result = dialog.exec()
        if dialog.failure is not None:
            raise dialog.failure
        if result != QDialog.DialogCode.Accepted:
            self._log(
                self._t(
                    "import_review.cancelled_log",
                    file=source.name,
                )
            )
            return None
        return dialog.accepted_dataset

    def open_las3_pilot(self, source: str | Path | None = None) -> None:
        if source is None:
            filename, _ = QFileDialog.getOpenFileName(
                self, self._t("import.las3_pilot"), "", "LAS (*.las)"
            )
        else:
            filename = str(source)
        if not filename:
            return
        self._open_las_files((Path(filename),), LasImportMode.MANUAL, scalar_pilot=True)

    def _load_las_responsive(
        self, source: str | Path, *, scalar_pilot: bool = False,
    ) -> LasImportResult:
        """Parse the LAS off the GUI thread; commit and review stay on the GUI thread."""

        with ThreadPoolExecutor(max_workers=1, thread_name_prefix="las-import") as worker:
            loader = import_las3_scalar_dataset if scalar_pilot else import_las_with_report
            pending = worker.submit(loader, source)
            loop = QEventLoop(self)
            timer = QTimer(loop)
            timer.setInterval(30)
            timer.timeout.connect(lambda: loop.quit() if pending.done() else None)
            timer.start()
            try:
                if not pending.done():
                    loop.exec()
            finally:
                # Destroy the timer and its callback so the completed future
                # and its imported data do not outlive this invocation.
                delete(loop)
            return pending.result()

    def _open_las_files(
        self,
        filenames: tuple[Path, ...],
        import_mode: LasImportMode,
        *,
        scalar_pilot: bool = False,
    ) -> None:
        names = ", ".join(path.name for path in filenames[:3])
        if len(filenames) > 3:
            names += f" (+{len(filenames) - 3})"
        progress = QProgressDialog(
            self._t("import.las_loading", files=names),
            "",
            0,
            0,
            self,
        )
        progress.setWindowTitle(self._t("import.select_las"))
        progress.setWindowModality(Qt.WindowModality.WindowModal)
        progress.setCancelButton(None)
        progress.setMinimumDuration(0)
        progress.setAutoClose(False)
        progress.setAutoReset(False)
        progress.show()
        self.statusBar().showMessage(self._t("import.las_loading", files=names))
        self._log(f"Начата загрузка LAS: {names}")
        QApplication.processEvents()
        try:
            if scalar_pilot:
                jobs = DatasetImportJobExecutor(
                    _MainWindowDatasetImportPort(self),
                    las_loader=lambda source: self._load_las_responsive(source, scalar_pilot=True),
                )
                outcome = jobs.execute_las(
                    filenames,
                    import_mode,
                    confirm_review=self._confirm_las_review,
                    review_dataset=self._review_imported_dataset,
                )
            else:
                outcome = self._dataset_import_jobs.execute_las(
                    filenames,
                    import_mode,
                    confirm_review=self._confirm_las_review,
                    review_dataset=self._review_imported_dataset,
                )
        finally:
            # Closing a parent-owned progress dialog only hides it. Release
            # the native dialog after this import, including error/cancel paths.
            try:
                if isValid(progress):
                    progress.close()
            finally:
                if isValid(progress):
                    delete(progress)
            QApplication.processEvents()
        self._log(
            f"Загрузка LAS завершена: успешно {len(outcome.successful)}, "
            f"ошибок {len(outcome.failed)}, пропущено {len(outcome.skipped)}"
        )
        for item in outcome.files:
            filename = str(item.source)
            if item.succeeded:
                self._log(f"Загружен LAS: {filename}")
            elif item.review_skipped:
                self._log(f"LAS пропущен после ручной проверки: {filename}")
            elif item.error:
                self._log(f"ОШИБКА: {filename}: {item.error}")

        last = outcome.last_successful
        errors = [f"{item.source.name}: {item.error}" for item in outcome.failed]
        if last is None or last.result is None or last.well_name is None:
            if outcome.skipped and not errors:
                self.statusBar().showMessage(self._t("import_review.batch_cancelled_status"))
                return
            QMessageBox.critical(
                self,
                "Ошибка LAS",
                "\n".join(errors) or "Файлы не загружены",
            )
            diagnostics = outcome.diagnostic_report
            if diagnostics.has_items:
                self._persist_import_diagnostics(diagnostics)
                ImportDiagnosticsDialog(diagnostics, self, language=self.language).exec()
            return

        last_dataset = last.result.dataset
        presentation_items = self._present_imported_dataset_safely(last_dataset, last.source)
        self.inspector.setPlainText(
            f"{self._t('inspector.well')}: {last.well_name}\n"
            f"{self._t('inspector.dataset')}: {last_dataset.name}\n"
            f"{self._t('inspector.curves')}: {len(last_dataset.curves)}\n"
            f"{self._t('inspector.samples')}: {len(last_dataset.depth)}\n"
            f"{self._t('inspector.range')}: "
            f"{last_dataset.depth[0]:.2f}–{last_dataset.depth[-1]:.2f}"
        )
        diagnostics = outcome.diagnostic_report.extend(*presentation_items)
        if errors:
            QMessageBox.warning(self, "Часть LAS не загружена", "\n".join(errors))

        if diagnostics.error_count:
            self._persist_import_diagnostics(diagnostics)
            ImportDiagnosticsDialog(diagnostics, self, language=self.language).exec()

        import_warnings = [
            f"{item.source.name}:\n  " + "\n  ".join(item.warning_messages)
            for item in outcome.successful
            if item.warning_messages
        ]
        if import_warnings:
            QMessageBox.warning(
                self,
                "Диагностика LAS",
                "\n\n".join(import_warnings),
            )

        descending_files = [
            item.source.name for item in outcome.successful if item.descending_depth
        ]
        if descending_files:
            QMessageBox.warning(
                self,
                "Обратный порядок глубины",
                "Глубина записана по убыванию:\n"
                + "\n".join(descending_files)
                + "\n\nОригинал не изменён. Для исправления используйте: "
                "Правка → Создать копию с глубиной по возрастанию.",
            )
        self._refresh_tree()
        self._update_title()
        self._show_workspace(self.las_table_editor if presentation_items else self.tablet_view)
        self.statusBar().showMessage(f"Загружено LAS-файлов: {len(outcome.successful)}")

    def _persist_import_diagnostics(self, report: ImportDiagnosticReport) -> Path | None:
        root = (
            Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppDataLocation))
            / "diagnostics"
        )
        try:
            target = persist_import_diagnostic_report(report, root, prefix="las_import")
        except OSError as exc:
            self._log(f"ОШИБКА СОХРАНЕНИЯ ДИАГНОСТИКИ: {exc}")
            return None
        self._log(f"Диагностический отчёт сохранён: {target}")
        return target

    def _present_imported_dataset_safely(
        self, dataset: Dataset, source: Path
    ) -> tuple[ImportDiagnostic, ...]:
        """Render an imported dataset without allowing a Qt presentation bug to lose it.

        Registration is already complete when this method runs.  If a plot/grid/form
        widget raises, the table editor becomes the recovery workspace and a complete
        diagnostic is returned to the caller.
        """

        presentation_started = perf_counter()
        try:
            self._show_current_dataset()
            memory = process_memory_snapshot()
            log_event(
                "las.import.presentation",
                file=source.name,
                duration_ms=round(
                    max(0.0, perf_counter() - presentation_started) * 1000.0,
                    3,
                ),
                rss_bytes=memory.rss_bytes,
                peak_rss_bytes=memory.peak_rss_bytes,
                rows=len(dataset.depth),
                curves=len(dataset.curves),
                success=True,
            )
            return ()
        except Exception as exc:  # noqa: BLE001 - keep imported data accessible
            memory = process_memory_snapshot()
            log_event(
                "las.import.presentation",
                file=source.name,
                duration_ms=round(
                    max(0.0, perf_counter() - presentation_started) * 1000.0,
                    3,
                ),
                rss_bytes=memory.rss_bytes,
                peak_rss_bytes=memory.peak_rss_bytes,
                rows=len(dataset.depth),
                curves=len(dataset.curves),
                success=False,
                exception_type=type(exc).__name__,
            )
            diagnostic = presentation_diagnostic(
                source,
                exc,
                dataset_id=dataset.dataset_id,
                dataset_name=dataset.name,
            )
            self._log(
                f"ОШИБКА ОТОБРАЖЕНИЯ: {source.name}: "
                f"{diagnostic.exception_type}: {diagnostic.details}"
            )
            recovery_diagnostics = self._show_import_recovery_workspace(dataset, source)
            return (diagnostic, *recovery_diagnostics)

    def _show_import_recovery_workspace(
        self, dataset: Dataset, source: Path
    ) -> tuple[ImportDiagnostic, ...]:
        """Expose at least the LAS table when optional graphical rendering fails."""

        diagnostics: list[ImportDiagnostic] = []
        self._workspace_controller.set_dataset(dataset.name)
        try:
            self.las_table_editor.set_dataset(dataset)
        except Exception as exc:  # noqa: BLE001 - secondary UI fallback
            self._log(f"ОШИБКА ТАБЛИЦЫ LAS: {type(exc).__name__}: {exc}")
            diagnostics.append(
                self._recovery_component_diagnostic(source, dataset, exc, component="las_table")
            )
        try:
            self.curve_browser.set_dataset(dataset)
            self.curve_browser.select_recommended()
        except Exception as exc:  # noqa: BLE001 - secondary UI fallback
            self._log(f"ОШИБКА СПИСКА КРИВЫХ: {type(exc).__name__}: {exc}")
            diagnostics.append(
                self._recovery_component_diagnostic(source, dataset, exc, component="curve_browser")
            )
        try:
            self.tablet_view.set_layout_and_dataset(TabletLayout(), None)
        except Exception as exc:  # noqa: BLE001 - broken tablet must stay isolated
            self._log(f"ОШИБКА СБРОСА ПЛАНШЕТА: {type(exc).__name__}: {exc}")
            diagnostics.append(
                self._recovery_component_diagnostic(source, dataset, exc, component="tablet_reset")
            )
        self._show_workspace(self.las_table_editor)
        self.statusBar().showMessage(
            self._t("import_diagnostics.recovery_table", dataset=dataset.name)
        )
        return tuple(diagnostics)

    @staticmethod
    def _recovery_component_diagnostic(
        source: Path,
        dataset: Dataset,
        exc: BaseException,
        *,
        component: str,
    ) -> ImportDiagnostic:
        diagnostic = presentation_diagnostic(
            source,
            exc,
            dataset_id=dataset.dataset_id,
            dataset_name=dataset.name,
        )
        return replace(
            diagnostic,
            code=f"{component}-presentation-failed",
            context=(*diagnostic.context, ("component", component)),
        )

    def open_csv(self, source: str | Path | None = None) -> None:
        if source is None:
            filename, _ = QFileDialog.getOpenFileName(
                self,
                "Импортировать CSV/TXT",
                "",
                "Табличные данные (*.csv *.txt);;CSV (*.csv);;TXT (*.txt)",
            )
        else:
            filename = str(source)
        if not filename:
            return
        dialog = CsvImportDialog(Path(filename), self, language=self.language)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        outcome = self._dataset_import_jobs.execute_csv(
            Path(filename),
            dialog.import_plan,
            review_dataset=self._review_imported_dataset,
        )
        if outcome.review_skipped:
            self.statusBar().showMessage(
                self._t("import_review.cancelled_status", file=Path(filename).name)
            )
            return
        if outcome.result is None:
            QMessageBox.critical(self, "Импорт CSV", outcome.error)
            self._log(f"CSV не импортирован: {outcome.error}")
            return
        result = outcome.result
        self._refresh_tree()
        self._show_current_dataset()
        self._update_title()
        self._log(
            f"Импортирован CSV: {filename}; строк: {result.row_count}; "
            f"разделитель: {result.delimiter!r}; кодировка: {result.encoding}"
        )
        self.statusBar().showMessage(f"CSV импортирован: {Path(filename).name}")

    def open_excel(self, source: str | Path | None = None) -> None:
        if source is None:
            filename, _ = QFileDialog.getOpenFileName(
                self,
                "Импортировать Excel",
                "",
                "Excel (*.xls *.xlsx *.xlsm)",
            )
        else:
            filename = str(source)
        if not filename:
            return
        dialog = ExcelImportDialog(Path(filename), self, language=self.language)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        outcome = self._dataset_import_jobs.execute_excel(
            Path(filename),
            dialog.import_plan,
            review_dataset=self._review_imported_dataset,
        )
        if outcome.review_skipped:
            self.statusBar().showMessage(
                self._t("import_review.cancelled_status", file=Path(filename).name)
            )
            return
        if outcome.result is None:
            QMessageBox.critical(self, "Импорт Excel", outcome.error)
            self._log(f"Excel не импортирован: {outcome.error}")
            return
        result = outcome.result
        self._refresh_tree()
        self._show_current_dataset()
        self._update_title()
        self._log(f"Импортирован Excel: {filename}; строк: {result.row_count}")
        self.statusBar().showMessage(f"Excel импортирован: {Path(filename).name}")

    def open_paradox(self, source: str | Path | None = None) -> None:
        if source is None:
            filename, _ = QFileDialog.getOpenFileName(
                self,
                self._t("paradox.title"),
                "",
                "Paradox DB (*.db *.DB);;All files (*)",
            )
            if not filename:
                return
            selected = Path(filename)
        else:
            selected = Path(source)
        dialog = ParadoxImportDialog(selected, self, language=self.language)
        if dialog.exec() != QDialog.DialogCode.Accepted or dialog.import_result is None:
            return
        registration = self._dataset_import_jobs.register_paradox(
            selected,
            dialog.import_result,
            review_dataset=self._review_imported_dataset,
        )
        if registration.review_skipped:
            self.statusBar().showMessage(
                self._t("import_review.cancelled_status", file=selected.name)
            )
            return
        if registration.result is None:
            QMessageBox.critical(self, self._t("paradox.title"), registration.error)
            self._log(f"Paradox не импортирован: {selected}: {registration.error}")
            return
        result = registration.result
        self._refresh_tree()
        self._show_current_dataset()
        self._update_title()
        self._log(
            self._t(
                "paradox.import_log",
                file=selected.name,
                rows=result.table.rows_read,
                channels=result.imported_channels,
                warnings=len(result.quality.issues),
            )
        )
        self.statusBar().showMessage(
            self._t("paradox.imported", file=selected.name, rows=result.table.rows_read)
        )
        self._dispatch_registered_import_action(dialog.requested_action)

    def open_gs2(self, source: str | Path | None = None) -> None:
        if source is None:
            filename, _ = QFileDialog.getOpenFileName(
                self,
                self._t("gs2.title"),
                "",
                "GeoScape II (*.gs2 *.GS2);;All files (*)",
            )
            if not filename:
                return
            selected = Path(filename)
        else:
            selected = Path(source)
        container_dialog = Gs2ImportDialog(selected, self, language=self.language)
        if container_dialog.exec() != QDialog.DialogCode.Accepted:
            return
        member_names = container_dialog.selected_table_members
        if not member_names:
            return
        manifest = container_dialog.manifest
        metadata = container_dialog.metadata
        selected_summary = (
            next(
                (
                    table
                    for table in manifest.tables
                    if table.member_name.casefold() == member_names[0].casefold()
                ),
                None,
            )
            if manifest is not None
            else None
        )
        channel_dictionary = None
        matched_metadata_channels = 0
        matched_sensor_channels = 0
        if metadata is not None and selected_summary is not None:
            (
                channel_dictionary,
                matched_metadata_channels,
                matched_sensor_channels,
            ) = channel_dictionary_for_table(
                metadata,
                selected_summary.field_names,
                member_names[0],
            )
        result = None
        requested_action = "open"
        if len(member_names) == 1:
            member_name = member_names[0]
            try:
                with extract_gs2_table(selected, member_name) as (table_path, _manifest):
                    dialog = ParadoxImportDialog(
                        table_path,
                        self,
                        language=self.language,
                        channel_dictionary=channel_dictionary,
                    )
                    if dialog.exec() != QDialog.DialogCode.Accepted or dialog.import_result is None:
                        return
                    result = dialog.import_result
                    requested_action = dialog.requested_action
            except Gs2ContainerError as exc:
                QMessageBox.critical(self, self._t("gs2.title"), str(exc))
                return
            table_label = Path(member_name).stem
        else:
            dialog = ParadoxImportDialog(
                selected,
                self,
                language=self.language,
                table_loader=partial(
                    read_gs2_multipart,
                    member_names=member_names,
                ),
                channel_dictionary=channel_dictionary,
            )
            if dialog.exec() != QDialog.DialogCode.Accepted or dialog.import_result is None:
                return
            result = dialog.import_result
            requested_action = dialog.requested_action
            table_label = f"{Path(member_names[0]).stem} ({len(member_names)} parts)"

        if result is None:
            return
        registration = self.gs2_import_coordinator.enrich_and_register(
            selected,
            result,
            member_names=member_names,
            table_label=table_label,
            metadata=metadata,
            matched_metadata_channels=matched_metadata_channels,
            matched_sensor_channels=matched_sensor_channels,
            review_dataset=self._review_imported_dataset,
        )
        if registration.review_skipped:
            self.statusBar().showMessage(
                self._t("import_review.cancelled_status", file=selected.name)
            )
            return
        if registration.result is None:
            QMessageBox.critical(self, self._t("gs2.title"), registration.error)
            return
        self._refresh_tree()
        self._show_current_dataset()
        self._update_title()
        self.statusBar().showMessage(
            self._t(
                "gs2.imported",
                file=selected.name,
                table=table_label,
                rows=registration.result.table.rows_read,
            )
        )
        self._dispatch_registered_import_action(requested_action)

    def _dispatch_registered_import_action(self, requested_action: str) -> None:
        """Run post-registration actions through the normal application workflow."""

        if requested_action == "save_las":
            self.export_current_las()

    def open_paradox_batch(self) -> None:
        filenames, _ = QFileDialog.getOpenFileNames(
            self,
            self._t("paradox.batch_title"),
            "",
            "Paradox DB (*.db *.DB)",
        )
        if not filenames:
            return
        dialog = ParadoxBatchDialog(
            tuple(Path(filename) for filename in filenames),
            self,
            language=self.language,
        )
        dialog.open_las_requested.connect(self._open_generated_las)
        dialog.exec()

    def open_wits0_capture(self) -> None:
        """Open the modeless WITS0 TCP raw-capture monitor."""

        existing = getattr(self, "_wits0_capture_dialog", None)
        if existing is not None and existing.isVisible():
            existing.raise_()
            existing.activateWindow()
            return
        try:
            dialog = Wits0CaptureDialog(
                self,
                language=self.language,
                well_provider=lambda: self.session.current_well,
                on_dataset_changed=self._on_wits0_dataset_changed,
            )
        except Exception as exc:
            log_exception("wits0.capture.open_failed", exc)
            QMessageBox.critical(
                self,
                self._t("wits0.title"),
                self._t("wits0.open_error", error=str(exc)),
            )
            return
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        dialog.destroyed.connect(lambda: setattr(self, "_wits0_capture_dialog", None))
        self._wits0_capture_dialog = dialog
        dialog.show()

    def _on_wits0_dataset_changed(self, dataset_id: str) -> None:
        well = self.session.current_well
        if well is None or dataset_id not in well.datasets:
            return
        self.project_controller.select_existing_dataset(dataset_id, mark_dirty=True)
        self._refresh_tree()
        self._show_current_dataset()
        self._update_title()

    def open_witsml_inventory(self, source: str | Path | None = None) -> None:
        """Inspect WITSML 2.x metadata without importing or changing the project."""

        if source is None:
            filename, _ = QFileDialog.getOpenFileName(
                self,
                self._t("witsml.title"),
                "",
                self._t("witsml.file_filter"),
            )
            if not filename:
                return
            selected = Path(filename)
        else:
            selected = Path(source)

        dialog = WitsmlInventoryDialog(selected, self, language=self.language)
        dialog.exec()

    def open_witsml_data_import(self, source: str | Path | None = None) -> None:
        """Review and atomically import one WITSML 2.x ChannelSet Dataset."""

        if source is None:
            filename, _ = QFileDialog.getOpenFileName(
                self,
                self._t("witsml_import.title"),
                "",
                self._t("witsml.file_filter"),
            )
            if not filename:
                return
            selected = Path(filename)
        else:
            selected = Path(source)

        dialog = WitsmlImportDialog(selected, self, language=self.language)
        dialog_result = dialog.exec()
        if dialog_result != QDialog.DialogCode.Accepted or dialog.accepted_commit is None:
            if dialog.failure is not None:
                self._log(f"WITSML IMPORT ERROR: {selected.name}: {dialog.failure}")
            return
        commit = dialog.accepted_commit
        # The exact immutable Dataset reviewed by the operator is registered once.
        # No parsing or mapping is repeated after the dialog is accepted.
        try:
            import_result = self.witsml_import_coordinator.register_reviewed_commit(commit)
        except Exception as exc:  # noqa: BLE001 - controller has already rolled project state back
            self._log(f"WITSML PROJECT IMPORT ERROR: {selected.name}: {exc}")
            QMessageBox.critical(
                self,
                self._t("witsml_import.title"),
                self._t("witsml_import.failed", error=str(exc)),
            )
            return
        commit = import_result.commit
        dataset = commit.dataset
        self._refresh_tree()
        self._update_title()
        self._show_current_dataset()
        self.statusBar().showMessage(
            self._t(
                "witsml_import.imported",
                dataset=dataset.name,
                rows=len(dataset.active_index.values),
                channels=len(dataset.curves),
            )
        )
        self._log(
            f"WITSML IMPORTED: {selected.name}: dataset={dataset.dataset_id}; "
            f"rows={len(dataset.active_index.values)}; curves={len(dataset.curves)}; "
            f"digest={commit.dataset_digest}"
        )

    def open_witsml1411_store(self) -> None:
        """Browse a WITSML 1.4.1.1 SOAP store in read-only mode and import one log."""

        dialog = Witsml1411Dialog(
            self,
            language=self.language,
            credential_store=(
                self.application_context.witsml_credentials
                if self.application_context is not None
                else None
            ),
            audit_sink=(
                self.application_context.witsml_audit
                if self.application_context is not None
                else None
            ),
        )
        result = dialog.exec()
        if result != QDialog.DialogCode.Accepted or dialog.accepted_commit is None:
            return
        commit = dialog.accepted_commit
        try:
            registration = self.witsml_import_coordinator.register_reviewed_commit(commit)
        except Exception as exc:  # noqa: BLE001 - controller rolls back project state
            self._log(f"WITSML 1.4.1.1 PROJECT IMPORT ERROR: {exc}")
            QMessageBox.critical(
                self,
                self._t("witsml1411.title"),
                self._t("witsml_import.failed", error=str(exc)),
            )
            return
        dataset = registration.commit.dataset
        self._refresh_tree()
        self._update_title()
        self._show_current_dataset()
        self.statusBar().showMessage(
            self._t(
                "witsml_import.imported",
                dataset=dataset.name,
                rows=len(dataset.active_index.values),
                channels=len(dataset.curves),
            )
        )
        self._log(
            f"WITSML 1.4.1.1 IMPORTED: dataset={dataset.dataset_id}; "
            f"rows={len(dataset.active_index.values)}; curves={len(dataset.curves)}; "
            f"digest={registration.commit.dataset_digest}"
        )

    def open_etp12_session(self) -> None:
        """Open a secure WITSML 2.x / ETP 1.2 browser and channel subscriber."""

        existing = getattr(self, "_etp12_dialog", None)
        if existing is not None and existing.isVisible():
            existing.raise_()
            existing.activateWindow()
            return
        dialog = Etp12Dialog(
            self,
            language=self.language,
            credential_store=(
                self.application_context.etp12_credentials
                if self.application_context is not None
                else None
            ),
            audit_sink=(
                self.application_context.etp12_audit
                if self.application_context is not None
                else None
            ),
            well_provider=lambda: self.session.current_well,
            on_dataset_changed=self._on_etp12_dataset_changed,
        )
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        dialog.destroyed.connect(lambda: setattr(self, "_etp12_dialog", None))
        self._etp12_dialog = dialog
        dialog.show()

    def _on_etp12_dataset_changed(self, dataset_id: str) -> None:
        well = self.session.current_well
        if well is None or dataset_id not in well.datasets:
            return
        self.project_controller.select_existing_dataset(dataset_id, mark_dirty=True)
        self._refresh_tree()
        self._show_current_dataset()
        self._update_title()

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        urls = event.mimeData().urls() if event.mimeData().hasUrls() else []
        supported_suffixes = {".db", ".gs2", ".xml", ".witsml", ".epc", ".zip"}
        if any(Path(url.toLocalFile()).suffix.casefold() in supported_suffixes for url in urls):
            event.acceptProposedAction()
            return
        super().dragEnterEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:
        gs2_paths = [
            Path(url.toLocalFile())
            for url in event.mimeData().urls()
            if Path(url.toLocalFile()).suffix.casefold() == ".gs2"
        ]
        if gs2_paths:
            event.acceptProposedAction()
            for path in gs2_paths:
                self.open_gs2(path)
            return

        witsml_suffixes = {".xml", ".witsml", ".epc", ".zip"}
        witsml_paths = [
            Path(url.toLocalFile())
            for url in event.mimeData().urls()
            if Path(url.toLocalFile()).suffix.casefold() in witsml_suffixes
        ]
        if witsml_paths:
            event.acceptProposedAction()
            for path in witsml_paths:
                self.open_witsml_inventory(path)
            return

        paths = [
            Path(url.toLocalFile())
            for url in event.mimeData().urls()
            if Path(url.toLocalFile()).suffix.casefold() == ".db"
        ]
        if not paths:
            super().dropEvent(event)
            return
        event.acceptProposedAction()
        if len(paths) == 1:
            self.open_paradox(paths[0])
        else:
            dialog = ParadoxBatchDialog(tuple(paths), self, language=self.language)
            dialog.open_las_requested.connect(self._open_generated_las)
            dialog.exec()

    def open_project(self) -> None:
        if self.session.dirty:
            answer = QMessageBox.question(
                self,
                "Открытие проекта",
                "Несохранённые изменения будут потеряны. Продолжить?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return

        filename, _ = QFileDialog.getOpenFileName(
            self,
            "Открыть проект",
            str(self.project_path or Path.cwd()),
            PROJECT_OPEN_FILTER,
        )
        if not filename:
            return

        source = Path(filename)
        try:
            self.project_controller.open_project(source)
        except (OSError, ProjectFormatError) as exc:
            QMessageBox.critical(self, "Открытие проекта", str(exc))
            self._log(f"Проект не открыт: {source.name}: {exc}")
            return

        self._bind_project_session()
        self._remember_document_bundle_execution(None)
        well = self.session.current_well
        saved_layout = self.session.current_tablet_layout
        annotation_scope_migration_required = bool(
            well is not None
            and any(
                is_annotation_object(item) and annotation_from_canvas(item).scope_id is None
                for item in well.canvas_objects
            )
        ) or bool(
            saved_layout is not None
            and saved_layout.annotation_scope_id is None
            and well is not None
            and any(is_annotation_object(item) for item in well.canvas_objects)
        )
        self._refresh_tree()
        self._show_current_dataset()
        # A legacy annotation-scope migration must be saved. Normal project
        # opening remains clean when no migration was necessary.
        self.project_controller.mark_open_migration_required(annotation_scope_migration_required)
        self._update_title()
        self._log(f"Проект открыт: {source}")
        self.statusBar().showMessage(f"Проект открыт: {source.name}")

    def _show_current_dataset(self) -> None:
        if hasattr(self, "pencil_action"):
            self.pencil_action.setChecked(False)
        if hasattr(self, "interval_statistics_panel"):
            self._clear_interval_analysis()
        dataset = self.session.current_dataset
        self._update_external_las_insert_actions()
        if dataset is None:
            self.curve_view.clear()
            self.las_table_editor.set_dataset(None)
            self.tablet_view.set_lithology(
                [], self.lithotype_catalog_controller.available(), refresh=False
            )
            self.tablet_view.set_cuttings([], refresh=False)
            self.tablet_view.set_stratigraphy([], refresh=False)
            self.tablet_view.set_interpretations([], refresh=False)
            self.tablet_view.set_layout_and_dataset(
                TabletLayout(), None, preserve_current_range=False
            )
            self.tablet_view.set_image_assets(self.session.image_assets)
            self.tablet_view.set_canvas_objects([])
            self.curve_browser.set_dataset(None)
            self.curve_browser_dock.hide()
            self.interpretation_properties.clear()
            self.interpretation_properties_dock.hide()
            self._workspace_controller.set_dataset(None)
            self.interpretation_report_workspace.refresh()
            return
        self._workspace_controller.set_dataset(dataset.name)
        self.curve_view.show_dataset(dataset)
        self.las_table_editor.set_dataset(dataset)
        self.tablet_view.set_image_assets(self.session.image_assets)
        self.curve_browser.set_dataset(dataset)
        self.curve_browser.select_recommended()
        self.curve_browser_dock.hide()
        well = self.session.current_well
        # Do not expose well-global annotation objects before the saved form is
        # restored. The scoped layer is populated after the layout is known.
        self.tablet_view.set_canvas_objects([])
        self.tablet_view.set_lithology(
            well.lithology if well is not None else [],
            self.lithotype_catalog_controller.available(),
            refresh=False,
        )
        self.tablet_view.set_cuttings(well.cuttings if well is not None else [], refresh=False)
        self.tablet_view.set_stratigraphy(
            well.stratigraphy if well is not None else [], refresh=False
        )
        self.interpretation_controller.normalize_selection()
        self.tablet_view.set_interpretations(
            list(well.interpretations.values()) if well is not None else [],
            self.interpretation_controller.selected_interpretation_id,
            refresh=False,
        )
        saved_layout = self.session.current_tablet_layout
        layout = saved_layout or self.tablet_controller.build_default_layout()
        # Install the GS2 dataset, its final form and all geological overlays in
        # one render pass.  Rendering the previous dataset's compact depth form
        # first left several deleteLater() widget trees alive in the same event
        # loop turn, producing clipped headers and stale grey plot fragments.
        self.tablet_view.set_layout_and_dataset(layout, dataset)
        selected_interpretation_id = self.interpretation_controller.selected_interpretation_id
        selected_interval_id = self.interpretation_controller.selected_interval_id
        if selected_interpretation_id and selected_interval_id:
            self._select_interpretation_interval(selected_interpretation_id, selected_interval_id)
        else:
            self._clear_interpretation_interval_selection()
        self._refresh_annotation_layer()
        self.interpretation_report_workspace.refresh()
        self._show_workspace(self.tablet_view)

    def show_las_editor(self) -> None:
        dialog = LasEditorDialog(
            self.session.current_dataset,
            self,
            language=self.language,
        )
        if dialog.exec() != QDialog.DialogCode.Accepted or dialog.operation is None:
            return
        operation = dialog.operation
        if operation is LasEditorOperation.CREATE:
            self.create_new_las()
        elif operation is LasEditorOperation.OPEN:
            self.open_las()
        elif operation is LasEditorOperation.TABLE:
            self._show_workspace(self.las_table_editor)
        elif operation is LasEditorOperation.REVERSE_DEPTH:
            self.create_ascending_depth_copy(save_as_las=True)
        elif operation is LasEditorOperation.RESAMPLE:
            self.create_resampled_depth_copy(save_as_las=True)
        elif operation is LasEditorOperation.INSERT_CURVES:
            self.show_external_las_insert()
        elif operation is LasEditorOperation.MERGE:
            self.show_dataset_merge()
        elif operation is LasEditorOperation.EXPORT_COPY:
            self.export_current_las()

    def create_new_las(self) -> None:
        dialog = NewLasDialog(self, language=self.language)
        if dialog.exec() != QDialog.DialogCode.Accepted or dialog.plan is None:
            return
        try:
            dataset = self.new_las_controller.create(dialog.plan)
        except ValueError as exc:
            QMessageBox.warning(self, self._t("new_las.title"), str(exc))
            return
        self._show_current_dataset()
        self._refresh_tree()
        self._update_title()
        self._log(self._t("new_las.created", name=dataset.name))

    def show_daily_las_growth(self) -> None:
        if self.session.current_well is None:
            QMessageBox.information(
                self, self._t("daily_las_growth.action"), self._t("export.select_dataset")
            )
            return
        dialog = DailyLasGrowthDialog(
            self.daily_las_growth_controller, self, language=self.language
        )
        if dialog.exec() != QDialog.DialogCode.Accepted or dialog.plan is None:
            return
        if not self._ensure_daily_las_project_target():
            self.daily_las_growth_controller.reset_state()
            return
        try:
            self.project_controller.assert_project_storage_current()
        except ProjectChangedExternallyError as exc:
            self.daily_las_growth_controller.reset_state()
            log_exception(
                "daily_las_growth.project_changed_before_append",
                exc,
                project_path=self.project_path,
            )
            QMessageBox.critical(
                self,
                self._t("daily_las_growth.action"),
                self._t("project.external_change"),
            )
            return
        except (OSError, ProjectFileSafetyError, RuntimeError, ValueError) as exc:
            self.daily_las_growth_controller.reset_state()
            log_exception(
                "daily_las_growth.project_preflight_failed",
                exc,
                project_path=self.project_path,
            )
            QMessageBox.critical(
                self,
                self._t("daily_las_growth.action"),
                self._t("project.save_failed"),
            )
            return
        outcome: WellNumericalUpdateOutcome | DailyLasGrowthOutcome
        try:
            if isinstance(dialog.plan, WellNumericalUpdatePlan):
                outcome = self.daily_las_growth_controller.apply_numerical(
                    dialog.plan, append_rows=dialog.append_rows.isChecked(),
                    selected_changes=dialog.selected_numerical_changes(),
                    geology_plan=getattr(dialog, "geology_plan", None),
                )
            else:
                outcome = self.daily_las_growth_controller.apply(dialog.plan)
        except (OSError, RuntimeError, ValueError) as exc:
            log_exception(
                "daily_las_growth.apply_failed",
                exc,
                target_dataset_id=dialog.plan.target_dataset_id,
                numerical_mode=isinstance(dialog.plan, WellNumericalUpdatePlan),
            )
            QMessageBox.warning(self, self._t("daily_las_growth.action"), str(exc))
            return
        self.project_controller.select_existing_dataset(dialog.plan.target_dataset_id)
        if outcome.record is None and not (isinstance(outcome, WellNumericalUpdateOutcome) and outcome.geology_record is not None):
            message = self._t("daily_las_growth.numerical_no_changes" if isinstance(outcome.plan, WellNumericalUpdatePlan) else "daily_las_growth.no_changes")
            self._refresh_after_daily_las_growth()
            self.statusBar().showMessage(message)
            self._log(message)
            return
        try:
            saved_path = self.project_controller.save_project(
                mode=SaveMode.MATERIAL_AUTOSAVE,
            )
        except ProjectChangedExternallyError as exc:
            self._handle_daily_las_persist_failure(
                exc,
                reason_key="project.external_change",
                numerical=isinstance(outcome.plan, WellNumericalUpdatePlan),
            )
            return
        except (OSError, ProjectFileSafetyError, RuntimeError, ValueError) as exc:
            self._handle_daily_las_persist_failure(
                exc,
                reason_key="project.save_failed",
                numerical=isinstance(outcome.plan, WellNumericalUpdatePlan),
            )
            return

        self._acknowledge_background_project_save()
        self._refresh_after_daily_las_growth()
        save_result = self.project_controller.last_save_result
        backup = getattr(save_result, "backup", None)
        backup_path = getattr(backup, "backup_path", None)
        if isinstance(outcome, WellNumericalUpdateOutcome):
            message = self._t(
                "daily_las_growth.numerical_success", added=outcome.record.rows_added if outcome.record else 0,
                changed=len(outcome.record.changes) if outcome.record else 0, project=saved_path, backup=backup_path or "—",
            )
            if outcome.geology_record is not None:
                message += " " + self._t(
                    "daily_las_growth.geology_success",
                    lithology=len(outcome.geology_record.lithology_ids),
                    cuttings=len(outcome.geology_record.cuttings_ids),
                )
        else:
            message = self._t(
                "daily_las_growth.success",
                added=outcome.plan.rows_added,
                skipped=outcome.plan.rows_skipped,
                project=saved_path,
                backup=backup_path or "—",
            )
        self.statusBar().showMessage(message)
        self._log(message)
        updated_dataset = self.session.current_dataset
        if updated_dataset is not None:
            QMessageBox.information(
                self, self._t("daily_las_growth.action"),
                daily_las_growth_result_text(
                    updated_dataset, saved_path, self.language,
                    cells_filled=getattr(outcome.plan, "cells_filled", 0),
                ),
            )

        warnings = tuple(getattr(save_result, "warnings", ()))
        if warnings:
            log_event(
                "daily_las_growth.recovery_warning",
                project_path=saved_path,
                warning_count=len(warnings),
            )
            QMessageBox.warning(
                self,
                self._t("daily_las_growth.action"),
                self._t("project.recovery_warning"),
            )

    def _ensure_daily_las_project_target(self) -> bool:
        current = self.project_path
        if current is not None and current.suffix.casefold() == ".geologpkg":
            return True

        target = self._automatic_project_target()
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            self.project_controller.save_project(
                target,
                mode=SaveMode.EXPLICIT,
                allow_existing_target=False,
            )
        except ProjectChangedExternallyError as exc:
            log_exception(
                "daily_las_growth.project_target_changed",
                exc,
                project_path=target,
            )
            QMessageBox.critical(
                self,
                self._t("daily_las_growth.action"),
                self._t("project.external_change"),
            )
            return False
        except (OSError, ProjectFileSafetyError, RuntimeError, ValueError) as exc:
            log_exception(
                "daily_las_growth.project_target_save_failed",
                exc,
                project_path=target,
            )
            QMessageBox.critical(
                self,
                self._t("daily_las_growth.action"),
                self._t("project.save_failed"),
            )
            return False
        self._acknowledge_background_project_save()
        self._update_title()
        return True

    @staticmethod
    def _daily_las_package_path(path: Path) -> Path:
        if path.suffix.casefold() == ".geologpkg":
            return path
        if path.name.casefold().endswith(".geolog.json"):
            return path.with_name(path.name[: -len(".geolog.json")] + ".geologpkg")
        return path.with_suffix(".geologpkg")

    def _daily_las_project_target_hint(self, current: Path | None) -> Path:
        if current is not None:
            return self._daily_las_package_path(current)
        return Path.cwd() / "project.geologpkg"

    def _automatic_project_target(self) -> Path:
        """Choose a stable private target without overwriting another project."""
        import hashlib
        import re

        project = self.session.project
        name = re.sub(r'[^\w .-]', '_', project.name).strip(' .')[:80] or "Project"
        identity = hashlib.sha256(str(project.project_id).encode("utf-8")).hexdigest()[:16]
        location = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppDataLocation)
        root = Path(location) if location else Path.home() / ".digital_geolog"
        return root / "Projects" / f"{name}-{identity}.geologpkg"

    def _handle_daily_las_persist_failure(
        self,
        exc: BaseException,
        *,
        reason_key: str,
        numerical: bool = False,
    ) -> None:
        self._refresh_after_daily_las_growth()
        message = self._t(
            "daily_las_growth.numerical_persist_failed" if numerical else "daily_las_growth.persist_failed",
            reason=self._t(reason_key),
        )
        log_exception(
            "daily_las_growth.project_save_failed",
            exc,
            project_path=self.project_path,
        )
        self.statusBar().showMessage(message)
        self._log(message)
        QMessageBox.critical(
            self,
            self._t("daily_las_growth.action"),
            message,
        )

    def _refresh_after_daily_las_growth(self) -> None:
        self._show_current_dataset()
        self._refresh_tree()
        self._update_title()

    def _acknowledge_background_project_save(self) -> None:
        safety = getattr(self, "_session_safety_controller", None)
        if safety is None:
            return
        refresh = getattr(safety, "refresh", None)
        if not callable(refresh):
            return
        prompt_enabled = bool(getattr(safety, "prompt_enabled", False))
        try:
            safety.prompt_enabled = False
            refresh()
        finally:
            safety.prompt_enabled = prompt_enabled

    def export_current_las(self) -> None:
        if not self._resolve_pending_pencil():
            return
        dataset = self.session.current_dataset
        if dataset is None:
            QMessageBox.information(self, self._t("export.title"), self._t("export.select_dataset"))
            return
        plan_dialog = LasExportPlanDialog(
            self,
            initial=self.dataset_export_controller.default_las_plan(),
            language=self.language,
        )
        if plan_dialog.exec() != QDialog.DialogCode.Accepted:
            return
        plan = plan_dialog.export_plan()
        analysis = self.dataset_export_controller.analyze_current_las_export(plan)
        errors = [
            issue.message
            for issue in analysis.issues
            if issue.severity is ExportIssueSeverity.ERROR
        ]
        if errors:
            QMessageBox.critical(self, self._t("export.blocked"), "\n".join(errors))
            return
        warnings = [
            issue.message
            for issue in analysis.issues
            if issue.severity is ExportIssueSeverity.WARNING
        ]
        if warnings:
            answer = QMessageBox.question(
                self,
                self._t("export.warnings"),
                "\n".join(warnings) + "\n\n" + self._t("export.continue_question"),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer is not QMessageBox.StandardButton.Yes:
                return
        initial = Path.cwd() / f"{dataset.name}_edited.las"
        filename, _ = QFileDialog.getSaveFileName(
            self,
            self._t("export.save_title"),
            str(initial),
            "LAS (*.las)",
        )
        if not filename:
            return
        target = Path(filename)
        overwrite = False
        if target.exists():
            answer = QMessageBox.question(
                self,
                self._t("export.title"),
                self._t("export.overwrite_question", name=target.name),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
            overwrite = True
        try:
            exported = self.dataset_export_controller.export_current_las(
                target,
                overwrite=overwrite,
                plan=plan,
            )
        except FileExistsError:
            message = self._t("export.destination_exists", name=target.name)
            QMessageBox.critical(self, self._t("export.title"), message)
            self._log(message)
            return
        except (LasExportError, OSError, RuntimeError) as exc:
            QMessageBox.critical(self, self._t("export.title"), str(exc))
            self._log(f"LAS не экспортирован: {exc}")
            return
        self._log(f"LAS экспортирован: {exported}")
        self.statusBar().showMessage(self._t("export.success", name=exported.name))

    def _export_current_dataset_to_path(self, target: Path, *, show_progress: bool = False) -> Path:
        destination = target if target.suffix.casefold() == ".las" else target.with_suffix(".las")
        overwrite = False
        if destination.exists():
            answer = QMessageBox.question(
                self,
                self._t("export.title"),
                self._t("export.overwrite_question", name=destination.name),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer is not QMessageBox.StandardButton.Yes:
                raise RuntimeError(self._t("las_editor.save_cancelled"))
            overwrite = True
        plan = self.dataset_export_controller.default_las_plan()
        def export() -> Path:
            return self.dataset_export_controller.export_current_las(
                destination, overwrite=overwrite, plan=plan,
            )

        if show_progress:
            return run_las_growth_analysis(
                self, self._t("external_las.saving"), export, activity="external_las.saving",
            )
        return export()

    def export_selected_csv(self) -> None:
        self._export_selected_table("csv")

    def export_selected_excel(self) -> None:
        self._export_selected_table("xlsx")

    def export_selected_docx(self) -> None:
        self._export_selected_table("docx")

    def export_selected_html(self) -> None:
        self._export_selected_table("html")

    def _export_selected_table(self, export_format: str) -> None:
        dataset = self.session.current_dataset
        selection = self.dataset_selection
        if dataset is None:
            QMessageBox.information(
                self, self._t("selection_export.title"), self._t("export.select_dataset")
            )
            return
        if selection.dataset_id != dataset.dataset_id or selection.interval is None:
            QMessageBox.information(
                self,
                self._t("selection_export.title"),
                self._t("selection_export.select_interval"),
            )
            return
        if not selection.curve_ids:
            QMessageBox.information(
                self,
                self._t("selection_export.title"),
                self._t("selection_export.select_curves"),
            )
            return

        report_definition = ReportDefinition(
            definition_id=f"selection:{dataset.dataset_id}",
            name=f"{dataset.name} selection",
            profile=ReportProfile.COMBINED,
            dataset_id=dataset.dataset_id,
            index_id=dataset.active_index_id or "",
            interval=ReportIntervalSelection(ReportIntervalMode.SELECTION),
            language=self.tabular_export_language.value,
            curve_ids=tuple(selection.curve_ids),
            channel_mnemonics=tuple(
                dataset.curves[curve_id].metadata.original_mnemonic
                for curve_id in selection.curve_ids
                if curve_id in dataset.curves
            ),
            sections=(ReportSectionDefinition(ReportSectionKind.CURVES),),
            form_kind="dataset-selection",
            form_id=dataset.dataset_id,
            form_revision="schema:1",
        )
        try:
            resolved_report = self.dataset_export_controller.resolve_report(
                report_definition,
                context=ReportIntervalContext(selection_range=selection.interval),
                require_curves=True,
            )
        except (ReportDefinitionError, RuntimeError, ValueError) as exc:
            QMessageBox.critical(self, self._t("selection_export.title"), str(exc))
            return

        formats = {
            "csv": (".csv", "CSV (*.csv)"),
            "xlsx": (".xlsx", "Excel (*.xlsx)"),
            "docx": (".docx", "Word (*.docx)"),
            "html": (".html", "HTML (*.html)"),
        }
        try:
            suffix, file_filter = formats[export_format]
        except KeyError:
            QMessageBox.critical(
                self,
                self._t("selection_export.title"),
                self._t("selection_export.unsupported_format", format=export_format),
            )
            return
        initial = Path.cwd() / f"{dataset.name}_selection{suffix}"
        filename, _ = QFileDialog.getSaveFileName(
            self,
            self._t("selection_export.save_title"),
            str(initial),
            file_filter,
        )
        if not filename:
            return
        target = Path(filename)
        if target.suffix.casefold() != suffix:
            target = target.with_suffix(suffix)
        try:
            consent = confirm_report_overwrite(
                self, target, language=self.language, title=self._t("selection_export.title"),
                single_file_only=True,
            )
            if consent is None:
                return
            passport = self._build_tabular_report_passport(
                resolved_report, output_format=export_format
            )

            def produce(staged_target: Path) -> Path:
                if export_format == "xlsx":
                    return self.dataset_export_controller.export_resolved_report_excel(
                        staged_target,
                        resolved_report,
                        overwrite=False,
                        language=self.tabular_export_language,
                    )
                if export_format == "docx":
                    return self.dataset_export_controller.export_resolved_report_docx(
                        staged_target,
                        resolved_report,
                        overwrite=False,
                        language=self.tabular_export_language,
                    )
                if export_format == "html":
                    return self.dataset_export_controller.export_resolved_report_html(
                        staged_target,
                        resolved_report,
                        overwrite=False,
                        language=self.tabular_export_language,
                    )
                return self.dataset_export_controller.export_resolved_report_text(
                    staged_target,
                    resolved_report,
                    delimiter=",",
                    overwrite=False,
                    language=self.tabular_export_language,
                )

            transaction = execute_report_output_transaction(
                target, produce, passport, overwrite=bool(consent.existing_paths), consent=consent, single_file_only=True
            )
            exported = transaction.primary_path
            passport_path = transaction.passport_path
        except (
            FileExistsError,
            KeyError,
            OSError,
            RuntimeError,
            ValueError,
            SelectionExportError,
            ReportDocumentExportError,
            ReportDefinitionError,
            ReportPassportError,
        ) as exc:
            error = report_overwrite_error_text(exc, self.language)
            QMessageBox.critical(self, self._t("selection_export.title"), error)
            self._log(self._t("selection_export.failed", error=error))
            return
        message = self._t("selection_export.success", name=exported.name)
        message += " · " + self._t("report_passport.saved", name=passport_path.name)
        self._log(message)
        self.statusBar().showMessage(message)

    def _build_tabular_report_passport(
        self,
        report: ResolvedReportDefinition,
        *,
        output_format: str,
    ):
        dataset = self.session.current_dataset
        if dataset is None:
            raise ReportDefinitionError("Сначала выберите dataset")
        curve_mnemonics = report.requested_channel_mnemonics or tuple(
            dataset.curves[curve_id].metadata.original_mnemonic for curve_id in report.curve_ids
        )
        definition = report.definition
        request = ReportPassportRequest(
            report_kind=ReportKind.INTERVAL,
            report_name=definition.name,
            language=definition.language,
            render=ReportRenderSettings(
                renderer=(
                    "report-document-export:1"
                    if output_format in {"docx", "html"}
                    else "report-table-export:2"
                ),
                output_format=output_format,
                range_mode="custom",
                strict_unicode=True,
                options=(("index_id", report.interval.index_id),),
            ),
            interval=report.interval.bounds,
            curve_mnemonics=curve_mnemonics,
            form=report_definition_snapshot(
                definition.definition_id,
                definition.name,
                definition.payload(),
                schema_version=definition.schema_version,
            ),
        )
        return self.report_passport_builder.build(self.session, request)

    def _confirm_export_overwrite(self, target: Path) -> bool | None:
        if not target.exists():
            return False
        answer = QMessageBox.question(
            self,
            self._t("selection_export.title"),
            self._t("export.overwrite_question", name=target.name),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return True if answer == QMessageBox.StandardButton.Yes else None

    def open_print_center(
        self,
        _checked: bool = False,
        *,
        widget=None,
        source_name: str | None = None,
        report_form=None,
    ) -> None:
        current = widget or self.tabs.currentWidget()
        if current not in (self.curve_view, self.tablet_view):
            QMessageBox.information(
                self,
                self._t("print_center.title"),
                self._t("visual_export.select_view"),
            )
            return
        resolved_name = source_name or (
            self._t("print_center.tablet_source")
            if current is self.tablet_view
            else self._t("print_center.curves_source")
        )
        paged_tablet = current if isinstance(current, TabletView) else None
        current_range = paged_tablet.visible_depth_range if paged_tablet is not None else None
        full_range = paged_tablet.printable_vertical_range() if paged_tablet is not None else None
        selected_range = (
            self.dataset_selection.interval
            if self.session.current_dataset is not None
            and self.dataset_selection.dataset_id == self.session.current_dataset.dataset_id
            and (
                paged_tablet is None
                or paged_tablet.vertical_index_id == self.session.current_dataset.active_index_id
            )
            else None
        )
        report_context = ReportIntervalContext(
            current_range=current_range,
            full_range=full_range,
            selection_range=selected_range,
        )
        explicit_form_id = str(getattr(report_form, "form_id", "") or "").strip()
        layout_form_id = ""
        if paged_tablet is not None:
            scope_id = str(
                getattr(paged_tablet.layout_model, "annotation_scope_id", "") or ""
            )
            if ":form:" in scope_id:
                layout_form_id = scope_id.rsplit(":form:", 1)[1].strip()
        form_id = (
            explicit_form_id
            or layout_form_id
            or self.user_profile_settings.selected_form_id()
        )
        initial_preferences = (
            self.user_profile_settings.print_export_preferences_for_form(form_id)
            if form_id
            else self.print_export_preferences
        )

        dialog_ref: ref[PrintCenterDialog] | None = None

        def current_linked_variant() -> PrintVariantPresentation | None:
            current_dialog = dialog_ref() if dialog_ref is not None else None
            return current_dialog.linked_variant if current_dialog is not None else None

        def preview_header(catalog_id: str) -> QPixmap | None:
            current_dialog = dialog_ref() if dialog_ref is not None else None
            language = (
                current_dialog._report_output_language()
                if current_dialog is not None else initial_preferences.output_language
            )
            return self._print_header_preview_pixmap(catalog_id, language)

        dialog = PrintCenterDialog(
            self,
            initial_page=self.print_page_settings,
            initial_preferences=initial_preferences,
            language=self.language,
            source_name=resolved_name,
            preview_callback=lambda job: self._preview_linked_print_job(
                current, job, resolved_name, report_context=report_context,
                report_form=report_form, linked=current_linked_variant(),
            ),
            supports_pagination=paged_tablet is not None,
            current_vertical_range=current_range,
            full_vertical_range=full_range,
            selected_vertical_range=selected_range,
            vertical_unit=(
                paged_tablet.printable_vertical_unit if paged_tablet is not None else ""
            ),
            header_choices=self._print_header_choices(include_linked=paged_tablet is not None),
            initial_header_template_id=(
                report_form.print_header_for_orientation(self.print_page_settings.orientation.value)
                if report_form is not None and hasattr(report_form, "print_header_for_orientation")
                else getattr(report_form, "print_header_template_id", None)
            ),
            paired_header_template_ids=(
                dict(getattr(report_form, "print_header_template_ids", {}))
                if report_form is not None
                else {}
            ),
            header_orientation_by_id=self._print_header_orientation_by_id(),
            manage_headers_callback=lambda: self._manage_print_headers(include_linked=paged_tablet is not None),
            header_preview_callback=preview_header,
            edit_header_callback=lambda catalog_id: self._open_print_header_from_center(
                catalog_id, include_linked=paged_tablet is not None,
            ),
            edit_header_data_callback=self._edit_print_header_data_from_center,
            edit_well_passport_callback=(self.show_well_passport if self.session.current_well is not None else None),
            header_catalog_state_callback=lambda: (
                self._print_header_choices(include_linked=paged_tablet is not None),
                self._print_header_orientation_by_id(),
            ),
            printer_choices=self._print_jobs.available_printers(),
            refresh_printers_callback=self._print_jobs.available_printers,
            validate_printer_callback=lambda job: self._validate_linked_print_printer(
                current, job, current_linked_variant(),
            ),
            linked_variant_callback=(
                lambda header_id, language, orientation: self._linked_print_presentation(
                    paged_tablet, report_form, form_id, header_id, language, orientation,
                )
            ) if paged_tablet is not None else None,
            track_print_options=(
                tuple(
                    PrintTrackOption(
                        item.definition.track_id,
                        item.definition.title,
                        grid_print=item.definition.grid_print,
                        grid_x=item.definition.grid_x,
                        grid_y=item.definition.grid_y,
                    )
                    for item in paged_tablet.printable_tracks()
                )
                if paged_tablet is not None
                else ()
            ),
            # The live tablet's overlay already applies well/dataset/form
            # scope. Previously excluded values remain available for reselection;
            # only confirmation changes their persisted print preference.
            value_flag_options=(
                tuple(
                    (
                        flag_id,
                        f"{record.parameter_mnemonic or 'VALUE'}: "
                        f"{record.parameter_value:g} {record.unit} · "
                        f"{record.axis_value:g}"
                        if record.parameter_value is not None
                        and record.axis_value is not None
                        else (record.text or flag_id),
                    )
                    for flag_id in paged_tablet._annotation_overlay.annotation_ids
                    if (helper := paged_tablet._annotation_overlay.annotation_item(flag_id))
                    is not None
                    if (record := helper.record).kind is AnnotationKind.VALUE
                    and record.visible
                )
                if paged_tablet is not None
                else ()
            ),
            initial_value_flag_ids=(
                tuple(
                    flag_id for flag_id in paged_tablet._annotation_overlay.annotation_ids
                    if (helper := paged_tablet._annotation_overlay.annotation_item(flag_id))
                    is not None
                    if helper.record.kind is AnnotationKind.VALUE
                    and helper.record.visible and helper.record.print_enabled
                ) if paged_tablet is not None else None
            ),
        )
        dialog_ref = ref(dialog)
        try:
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return
            job = dialog.job_settings()
            if dialog.value_flag_options:
                self.depth_annotation_controller.set_value_print_selection(
                    tuple(ident for ident, _ in dialog.value_flag_options),
                    dialog.selected_value_annotation_ids(),
                )
                self._refresh_annotation_layer()
            self.print_page_settings = job.page
            accepted_preferences = dialog.preferences()
            self.user_profile_settings.save_print_page_settings(job.page)
            selected_form_id = (
                dialog.linked_variant.selection.form.form_id
                if dialog.linked_variant is not None else form_id
            )
            if selected_form_id:
                self.user_profile_settings.save_print_export_preferences_for_form(
                    selected_form_id,
                    accepted_preferences,
                )
            if form_id and form_id != selected_form_id:
                self.user_profile_settings.save_print_export_preferences_for_form(
                    form_id, accepted_preferences,
                )
            elif not form_id:
                self.print_export_preferences = accepted_preferences
                self.user_profile_settings.save_print_export_preferences(
                    self.print_export_preferences
                )
            self._execute_linked_print_job(
                current, job, resolved_name, report_form=report_form,
                report_context=report_context, linked=dialog.linked_variant,
            )
        finally:
            dialog.deleteLater()

    def _linked_print_presentation(
        self, widget: TabletView, report_form, form_id: str | None,
        header_id: str, language: AppLanguage, orientation: PrintOrientation,
    ) -> PrintVariantPresentation | None:
        dataset = self.session.current_dataset
        if dataset is None:
            return None
        header = resolve_catalog_header(self.session.project.masterlog_templates, header_id)
        variants = factory_print_variants()
        user_forms = self.form_repository.list_forms()
        forms = [variant.form for variant in variants] + user_forms
        explicit = (
            header.properties.get("form_family_id") is not None
            or header.properties.get("preferred_language") in ("ru", "kk", "en")
            or any(form.authored_language is not None
                   and form.print_header_for_orientation(orientation.value) == header_id
                   for form in user_forms)
        )
        if not explicit:
            # Keep the existing universal/legacy header workflow. Only an
            # explicit variant activates automatic form replacement.
            return None
        active_family = getattr(report_form, "family_id", None)
        source_form_id = getattr(report_form, "form_id", None) or form_id
        source_scope_verified = (
            isinstance(source_form_id, str)
            and widget.layout_model.annotation_scope_id == f"dataset:{dataset.dataset_id}:form:{source_form_id}"
        )
        # A remembered profile selection may refer to another tablet. Only
        # the actual layout scope (or an explicitly supplied report form)
        # can disambiguate a header or carry its track preferences.
        if active_family is None and form_id and source_scope_verified:
            active = next((form for form in forms if form.form_id == form_id), None)
            if active is None:
                active = next((form for form in complete_form_catalog(
                    self.form_repository, dataset, self.language.value,
                ) if form.form_id == form_id), None)
            active_family = active.family_id if active is not None else None
        chosen = choose_header_variant(
            forms, header=header, header_id=header_id, active_family_id=active_family,
            language=language, orientation=FormPageOrientation(orientation.value),
        )
        return describe_variant_print(
            widget, dataset=dataset, selection=chosen,
            source_family_id=active_family if source_scope_verified else None,
        )

    def _preview_linked_print_job(
        self, widget, job: PrintJobSettings, source_name: str, *,
        report_context: ReportIntervalContext, report_form=None,
        linked: PrintVariantPresentation | None = None,
    ) -> None:
        if linked is None:
            self._preview_print_job(widget, job, source_name, report_context=report_context,
                                    report_form=report_form)
            return
        dataset = self.session.current_dataset
        if not isinstance(widget, TabletView) or dataset is None:
            raise ValueError(self._t("visual_export.select_view"))
        prepared = prepare_variant_print(
            widget, dataset=dataset, selection=linked.selection, job=job, selection_is_target=True,
        )
        try:
            self._preview_print_job(
                prepared.widget, prepared.job, prepared.form.name,
                report_context=report_context, report_form=prepared.form,
            )
        finally:
            prepared.close()

    def _validate_linked_print_printer(
        self, widget, job: PrintJobSettings, linked: PrintVariantPresentation | None,
    ) -> None:
        if linked is None:
            self._validate_print_center_printer(widget, job)
            return
        dataset = self.session.current_dataset
        if not isinstance(widget, TabletView) or dataset is None:
            raise ValueError(self._t("visual_export.select_view"))
        prepared = prepare_variant_print(
            widget, dataset=dataset, selection=linked.selection, job=job, selection_is_target=True,
        )
        try:
            self._validate_print_center_printer(prepared.widget, prepared.job)
        finally:
            prepared.close()

    def _execute_linked_print_job(
        self, widget, job: PrintJobSettings, source_name: str, *,
        report_context: ReportIntervalContext, report_form=None,
        linked: PrintVariantPresentation | None = None,
    ) -> None:
        if linked is None:
            self._execute_print_job(widget, job, source_name, report_context=report_context,
                                    report_form=report_form)
            return
        dataset = self.session.current_dataset
        if not isinstance(widget, TabletView) or dataset is None:
            QMessageBox.warning(self, self._t("print_center.title"), self._t("visual_export.select_view"))
            return
        try:
            prepared = prepare_variant_print(
                widget, dataset=dataset, selection=linked.selection, job=job, selection_is_target=True,
            )
        except (KeyError, RuntimeError, ValueError) as exc:
            QMessageBox.warning(self, self._t("print_center.title"), str(exc))
            return
        try:
            self._execute_print_job(
                prepared.widget, prepared.job, prepared.form.name,
                report_context=report_context, report_form=prepared.form,
            )
        finally:
            prepared.close()

    def _validate_print_center_printer(
        self,
        widget,
        job: PrintJobSettings,
    ) -> None:
        printer = self._print_jobs.create_printer(widget, job)
        gate = self._print_jobs.physical_printer_gate(printer, widget, job)
        if gate.ok:
            return
        details = "\n".join(
            self._t("print_center.gate_" + issue.code.replace("-", "_"))
            for issue in gate.errors
        )
        raise ValueError(details)

    def _preview_print_job(
        self,
        widget,
        job: PrintJobSettings,
        source_name: str,
        *,
        report_context: ReportIntervalContext,
        report_form=None,
    ) -> None:
        try:
            report, normalized_job = self._resolve_print_report(
                widget,
                job,
                source_name,
                report_context=report_context,
                report_form=report_form,
            )
            del report
            header_template = self._resolve_print_header(normalized_job)
            printer = self._print_jobs.create_printer(widget, normalized_job)
        except (ReportDefinitionError, RuntimeError, ValueError) as exc:
            QMessageBox.critical(self, self._t("print_center.title"), str(exc))
            return
        preview = StablePrintPreviewDialog(
            printer,
            self,
            title=self._t("print.preview_title"),
        )
        preview_error: list[str] = []

        def render_preview_safely(requested) -> None:
            if preview_error:
                return
            try:
                self._print_jobs.render_preview(
                    widget,
                    requested,
                    normalized_job,
                    source_name=source_name,
                    language=self.language,
                    header_template=header_template,
                    session=self.session,
                )
            except (RuntimeError, ValueError) as exc:
                # Preview painting runs inside an application-owned widget rather
                # than QPrintPreviewDialog's native Windows dialog path.  Keep
                # Python failures contained as well and close the preview safely.
                # Keep the chained renderer failure in the rotating log, not
                # in a traceback retained by the preview closure.
                log_exception(
                    "print.preview.render_failed",
                    exc,
                    dpi=normalized_job.dpi,
                    page_format=normalized_job.page.page_format.value,
                    scale_mode=normalized_job.page.scale_mode.value,
                    range_mode=normalized_job.pagination.range_mode.value,
                )
                preview_error.append(str(exc))
                self._log(f"Ошибка предварительного просмотра печати: {exc}")
                QTimer.singleShot(0, preview, preview.reject)

        preview.preview_widget.paintRequested.connect(render_preview_safely)
        QTimer.singleShot(0, preview, preview.preview_widget.updatePreview)
        preview.exec_and_dispose()
        if preview_error:
            QMessageBox.critical(
                self,
                self._t("print_center.title"),
                preview_error[0],
            )

    def _execute_print_job(
        self,
        widget,
        job: PrintJobSettings,
        source_name: str,
        *,
        report_form=None,
        report_context: ReportIntervalContext,
    ) -> None:
        status_dialog: PrintJobStatusDialog | None = None
        printer_name = ""
        try:
            report, normalized_job = self._resolve_print_report(
                widget,
                job,
                source_name,
                report_context=report_context,
                report_form=report_form,
            )
            passport = self._build_print_passport(report, normalized_job, source_name)
            header_template = self._resolve_print_header(normalized_job)
            target = normalized_job.normalized_target()
            consent: ReportOverwriteConsent | None = None
            if normalized_job.output_format is not PrintOutputFormat.PRINTER:
                if target is None:
                    raise ValueError(self._t("print_center.choose_file_error"))
                consent = self._confirm_print_overwrite(
                    target, single_file_only=normalized_job.output_format is PrintOutputFormat.PDF,
                )
                if consent is None:
                    return

            status_dialog = PrintJobStatusDialog(
                self,
                language=self.language,
                output_format=normalized_job.output_format,
                target=target,
            )
            self._active_print_status_dialog = status_dialog
            status_dialog.finished.connect(
                lambda _result, dialog=status_dialog: self._release_print_status_dialog(
                    dialog
                )
            )
            status_dialog.open()
            QApplication.processEvents()
            if normalized_job.output_format is PrintOutputFormat.PRINTER:
                status_dialog.show_sending()
                QApplication.processEvents()
                printer = self._print_jobs.create_printer(widget, normalized_job)
                printer_name = printer.printerName()
                result = self._print_jobs.render_to_printer(
                    widget,
                    printer,
                    normalized_job,
                    source_name=source_name,
                    language=self.language,
                    passport=passport,
                    require_physical_gate=True,
                    header_template=header_template,
                    session=self.session,
                )
                message = self._t("print_center.print_success_pages", count=result.page_count)
                if result.passport_sha256:
                    message += " · " + self._t(
                        "report_passport.id", digest=result.passport_sha256[:12]
                    )
                if result.printer_gate is not None and result.printer_gate.warnings:
                    message += " · " + self._t(
                        "print_center.gate_warnings",
                        count=len(result.printer_gate.warnings),
                    )
                    for issue in result.printer_gate.warnings:
                        self._log(self._t("print_center.gate_" + issue.code.replace("-", "_")))
            else:
                assert target is not None
                status_dialog.show_rendering()
                QApplication.processEvents()
                result = self._print_jobs.execute_file(
                    widget,
                    normalized_job,
                    source_name=source_name,
                    language=self.language,
                    overwrite=bool(consent and consent.existing_paths),
                    consent=consent,
                    passport=passport,
                    header_template=header_template,
                    session=self.session,
                )
                primary = result.primary_path
                name = primary.name if primary is not None else target.name
                message = self._t(
                    "print_center.export_success_pages",
                    name=name,
                    count=result.page_count,
                )
                if result.passport_path is not None:
                    message += " · " + self._t(
                        "report_passport.saved", name=result.passport_path.name
                    )
        except (
            FileExistsError,
            OSError,
            ReportDefinitionError,
            ReportPassportError,
            RuntimeError,
            ValueError,
        ) as exc:
            error = report_overwrite_error_text(exc, self.language)
            if status_dialog is None:
                QMessageBox.critical(self, self._t("print_center.title"), error)
            else:
                status_dialog.mark_failed(error)
            self._log(self._t("print_center.failed", error=error))
            return
        status_dialog.mark_ready(
            page_count=result.page_count, paths=result.paths, printer_name=printer_name,
        )
        self._log(message)
        self.statusBar().showMessage(message)

    def _release_print_status_dialog(self, dialog: PrintJobStatusDialog) -> None:
        if self._active_print_status_dialog is dialog:
            self._active_print_status_dialog = None
        dialog.deleteLater()

    def _resolve_print_report(
        self,
        widget,
        job: PrintJobSettings,
        source_name: str,
        *,
        report_context: ReportIntervalContext,
        report_form=None,
    ) -> tuple[ResolvedReportDefinition, PrintJobSettings]:
        dataset = self.session.current_dataset
        if dataset is None:
            raise ReportDefinitionError("Сначала выберите dataset")
        pagination = job.pagination
        if pagination.range_mode is PrintRangeMode.CUSTOM:
            interval = ReportIntervalSelection(
                ReportIntervalMode.CUSTOM,
                pagination.custom_start,
                pagination.custom_end,
            )
        elif pagination.range_mode is PrintRangeMode.FULL:
            interval = ReportIntervalSelection(ReportIntervalMode.FULL)
        elif pagination.range_mode is PrintRangeMode.SELECTION:
            interval = ReportIntervalSelection(ReportIntervalMode.SELECTION)
        else:
            interval = ReportIntervalSelection(ReportIntervalMode.CURRENT)

        curve_ids = self._print_report_curve_ids(widget, dataset, job)
        underlying_form = (
            form_document_snapshot(report_form)
            if report_form is not None
            else tablet_layout_form_snapshot(
                self._print_report_tablet_layout(widget, dataset) if isinstance(widget, TabletView) else None,
                dataset_id=dataset.dataset_id,
                name=source_name,
            )
        )
        index_id = (
            widget.vertical_index_id
            if isinstance(widget, TabletView) and widget.vertical_index_id is not None
            else dataset.active_index_id
        )
        definition = ReportDefinition(
            definition_id=(
                f"view:{dataset.dataset_id}:{underlying_form.form_kind}:{underlying_form.form_id}"
            ),
            name=source_name,
            profile=ReportProfile.VIEW,
            dataset_id=dataset.dataset_id,
            index_id=index_id or "",
            interval=interval,
            language=(job.output_language or self.language).value,
            curve_ids=curve_ids,
            channel_mnemonics=self._print_report_channel_mnemonics(
                widget, dataset, job
            ),
            sections=(ReportSectionDefinition(ReportSectionKind.CURVES),),
            form_kind=underlying_form.form_kind,
            form_id=underlying_form.form_id,
            form_revision=underlying_form.revision,
        )
        resolved = self.dataset_export_controller.resolve_report(definition, context=report_context)
        resolved_index = dataset.indexes.get(resolved.interval.index_id)
        if resolved_index is None:
            raise ReportDefinitionError(
                f"Индекс печатного интервала не найден: {resolved.interval.index_id}"
            )
        try:
            if resolved_index.index_type is IndexType.DATETIME:
                start = datetime_boundary_unix_seconds(resolved.interval.start)
                end = datetime_boundary_unix_seconds(resolved.interval.end)
            else:
                start = float(resolved.interval.start)
                end = float(resolved.interval.end)
        except (TypeError, ValueError) as exc:
            raise ReportDefinitionError(
                "Границы вертикального интервала печати имеют неверный формат"
            ) from exc
        normalized_pagination = replace(
            pagination,
            range_mode=PrintRangeMode.CUSTOM,
            custom_start=start,
            custom_end=end,
        )
        return resolved, replace(job, pagination=normalized_pagination)

    def _print_report_tablet_layout(
        self, widget: TabletView, dataset: Dataset,
    ) -> TabletLayout | None:
        """Use the actual bound print layout; preserve the live pre-bind model."""
        if widget._dataset is dataset:
            return widget.layout_model
        if (
            widget._dataset is None
            and widget is getattr(self, "tablet_view", None)
            and self.session.current_dataset is dataset
        ):
            # Session binding and Qt tablet rendering are separate steps.
            # An unrendered live tablet may still have the current authored
            # project layout; never substitute it for a detached print copy.
            return self.session.current_tablet_layout
        raise ReportDefinitionError({
            AppLanguage.RU: "Печатный планшет не связан с выбранным набором данных.",
            AppLanguage.KK: "Баспа планшеті таңдалған деректер жинағына байланыспаған.",
            AppLanguage.EN: "The print tablet is not bound to the selected dataset.",
        }[self.language])

    def _print_report_curve_ids(
        self,
        widget,
        dataset: Dataset,
        job: PrintJobSettings,
    ) -> tuple[str, ...]:
        if isinstance(widget, TabletView):
            layout = self._print_report_tablet_layout(widget, dataset)
            included = (
                None
                if job.included_track_ids is None
                else frozenset(job.included_track_ids)
            )
            resolved: list[str] = []
            tracks = layout.tracks if layout is not None else ()
            for track in tracks:
                if not track.visible:
                    continue
                if included is not None and track.track_id not in included:
                    continue
                for mnemonic in track.curve_mnemonics:
                    curve = dataset.curve_by_mnemonic(mnemonic)
                    if curve is not None:
                        resolved.append(curve.metadata.curve_id)
            if resolved or included is not None:
                return tuple(dict.fromkeys(resolved))
        return tuple(sorted(dataset.curves))

    def _print_report_channel_mnemonics(
        self,
        widget,
        dataset: Dataset,
        job: PrintJobSettings,
    ) -> tuple[str, ...]:
        if isinstance(widget, TabletView):
            layout = self._print_report_tablet_layout(widget, dataset)
            included = (
                None
                if job.included_track_ids is None
                else frozenset(job.included_track_ids)
            )
            values = [
                mnemonic
                for track in (layout.tracks if layout is not None else ())
                if track.visible and (included is None or track.track_id in included)
                for mnemonic in track.curve_mnemonics
            ]
            if values or included is not None:
                return tuple(dict.fromkeys(values))
        return tuple(
            dataset.curves[curve_id].metadata.original_mnemonic
            for curve_id in sorted(dataset.curves)
        )

    def _build_print_passport(
        self,
        report: ResolvedReportDefinition,
        job: PrintJobSettings,
        source_name: str,
    ):
        dataset = self.session.current_dataset
        if dataset is None:
            raise ReportDefinitionError("Сначала выберите dataset")
        curve_mnemonics = report.requested_channel_mnemonics or tuple(
            dataset.curves[curve_id].metadata.original_mnemonic for curve_id in report.curve_ids
        )
        definition = report.definition
        request = ReportPassportRequest(
            report_kind=ReportKind.VIEW,
            report_name=source_name,
            language=definition.language,
            render=report_render_settings(job),
            interval=report.interval.bounds,
            curve_mnemonics=curve_mnemonics,
            form=report_definition_snapshot(
                definition.definition_id,
                definition.name,
                definition.payload(),
                schema_version=definition.schema_version,
            ),
        )
        return self.report_passport_builder.build(self.session, request)

    def _confirm_print_overwrite(
        self, target: Path, *, single_file_only: bool,
    ) -> ReportOverwriteConsent | None:
        return confirm_report_overwrite(
            self, target, language=self.language, title=self._t("print_center.title"),
            single_file_only=single_file_only,
        )

    def _print_form_from_manager(self, form) -> None:
        if not self.apply_form_to_tablet(form, mark_dirty=False, notify=False):
            return
        self.user_profile_settings.save_selected_form_id(form.form_id)
        self.open_print_center(
            widget=self.tablet_view,
            source_name=form.name,
            report_form=form,
        )

    def export_active_visualization(self, export_format: str) -> None:
        current = self.tabs.currentWidget()
        if current not in (self.curve_view, self.tablet_view):
            QMessageBox.information(
                self,
                self._t("visual_export.title"),
                self._t("visual_export.select_view"),
            )
            return
        formats = {
            "png": (".png", "PNG (*.png)"),
            "svg": (".svg", "SVG (*.svg)"),
            "pdf": (".pdf", "PDF (*.pdf)"),
        }
        try:
            suffix, file_filter = formats[export_format]
        except KeyError as exc:
            raise ValueError(f"Неподдерживаемый формат визуализации: {export_format}") from exc
        view_name = "tablet" if current is self.tablet_view else "curves"
        target_name = f"{view_name}{suffix}"
        filename, _ = QFileDialog.getSaveFileName(
            self,
            self._t("visual_export.save_title"),
            str(Path.cwd() / target_name),
            file_filter,
        )
        if not filename:
            return
        target = Path(filename)
        if target.suffix.casefold() != suffix:
            target = target.with_suffix(suffix)
        try:
            consent = confirm_report_overwrite(
                self, target, language=self.language, title=self._t("visual_export.title"),
                single_file_only=True,
            )
            if consent is None:
                return
            passport = self._build_visualization_passport(current, export_format, view_name)

            def produce(staged_target: Path) -> Path:
                if export_format == "pdf":
                    return export_widget_pdf(
                        current,
                        staged_target,
                        overwrite=False,
                        page_settings=self.print_page_settings,
                    )
                if export_format == "png":
                    return export_widget_png(current, staged_target, overwrite=False)
                if export_format == "svg":
                    return export_widget_svg(current, staged_target, overwrite=False)
                raise ValueError(f"Неподдерживаемый формат визуализации: {export_format}")

            transaction = execute_report_output_transaction(
                target, produce, passport, overwrite=bool(consent.existing_paths), consent=consent, single_file_only=True
            )
            exported = transaction.primary_path
            passport_path = transaction.passport_path
        except (
            FileExistsError,
            OSError,
            ReportPassportError,
            RuntimeError,
            VisualizationExportError,
            ValueError,
        ) as exc:
            error = report_overwrite_error_text(exc, self.language)
            QMessageBox.critical(self, self._t("visual_export.title"), error)
            self._log(self._t("visual_export.failed", error=error))
            return
        message = self._t("visual_export.success", name=exported.name)
        message += " · " + self._t("report_passport.saved", name=passport_path.name)
        self._log(message)
        self.statusBar().showMessage(message)

    def _build_visualization_passport(self, widget, export_format: str, view_name: str):
        interval = None
        curve_mnemonics = None
        range_mode = "full"
        if isinstance(widget, TabletView):
            interval = widget.visible_depth_range or widget.printable_vertical_range()
            range_mode = "current"
            layout = self.session.current_tablet_layout
            if layout is not None:
                curve_mnemonics = tuple(
                    mnemonic
                    for track in layout.tracks
                    if track.visible
                    for mnemonic in track.curve_mnemonics
                )
        page = self.print_page_settings
        is_pdf = export_format == "pdf"
        render = ReportRenderSettings(
            renderer="visualization-export:1",
            output_format=export_format,
            page_format=page.page_format.value if is_pdf else "screen",
            orientation=page.orientation.value if is_pdf else None,
            dpi=300 if is_pdf else 96,
            fit_form_columns=page.effective_fit_form_columns if is_pdf else False,
            scale_mode=page.scale_mode.value if is_pdf else None,
            continuation_overlap_mm=(page.continuation_overlap_mm if is_pdf else None),
            margins_mm=(
                page.margin_left_mm,
                page.margin_top_mm,
                page.margin_right_mm,
                page.margin_bottom_mm,
            )
            if is_pdf
            else None,
            range_mode=range_mode,
            options=(
                ("view", view_name),
                ("width_px", str(widget.width())),
                ("height_px", str(widget.height())),
            ),
        )
        request = ReportPassportRequest(
            report_kind=ReportKind.VIEW,
            report_name=view_name,
            language=self.language,
            render=render,
            interval=interval,
            curve_mnemonics=curve_mnemonics,
        )
        return self.report_passport_builder.build(self.session, request)

    def preview_active_visualization(self) -> None:
        current = self.tabs.currentWidget()
        if current not in (self.curve_view, self.tablet_view):
            QMessageBox.information(
                self,
                self._t("print.preview_title"),
                self._t("visual_export.select_view"),
            )
            return
        self._preview_print_job(
            current,
            PrintJobSettings(
                output_format=PrintOutputFormat.PRINTER,
                page=self.print_page_settings,
                dpi=self.print_export_preferences.dpi,
                image_quality=self.print_export_preferences.image_quality,
                printer_name=self.print_export_preferences.printer_name,
                copy_count=self.print_export_preferences.copy_count,
            ),
            self.tabs.tabText(self.tabs.currentIndex()),
            report_context=ReportIntervalContext(
                current_range=(
                    current.visible_depth_range if isinstance(current, TabletView) else None
                )
            ),
        )

    def configure_print_page(self) -> None:
        dialog = PrintPageDialog(
            self,
            initial=self.print_page_settings,
            language=self.language,
        )
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        self.print_page_settings = dialog.page_settings()
        self.user_profile_settings.save_print_page_settings(self.print_page_settings)
        self.statusBar().showMessage(
            self._t(
                "print.page_updated",
                format=self.print_page_settings.page_format.value.upper(),
                orientation=self._t(f"print.{self.print_page_settings.orientation.value}"),
            )
        )

    def show_masterlog_templates(self) -> None:
        MasterlogTemplatesDialog(
            self.masterlog_template_controller,
            self,
            language=self.language,
        ).exec()
        well = self.session.current_well
        self.tablet_view.set_lithology(
            well.lithology if well is not None else [],
            self.lithotype_catalog_controller.available(),
        )
        self.tablet_view.set_cuttings(well.cuttings if well is not None else [])
        self.tablet_view.set_stratigraphy(well.stratigraphy if well is not None else [])
        self._update_title()

    def prepare_document_bundle(self) -> None:
        command = DocumentBundleCommandController(self.project_controller)
        try:
            context = command.context()
        except DocumentBundleCommandError as exc:
            QMessageBox.information(self, self._t("document_bundle.title"), str(exc))
            return

        dialog = DocumentBundleSelectionDialog(
            context.options,
            language=self.language,
            available_depth_range=context.available_depth_range,
            parent=self,
        )
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        selection = dialog.selection()

        default_directory = self._document_bundle_default_directory()
        directory = QFileDialog.getExistingDirectory(
            self,
            self._t("document_bundle.output_directory_title"),
            str(default_directory),
            QFileDialog.Option.ShowDirsOnly,
        )
        if not directory:
            return

        try:
            execution = command.execute(
                selected_outputs=selection.outputs,
                languages=selection.languages,
                orientations=selection.orientations,
                scope_kind=selection.scope_kind,
                top_depth=selection.top_depth,
                bottom_depth=selection.bottom_depth,
                allow_drafts=selection.allow_drafts,
                output_directory=Path(directory),
            )
        except DocumentBundleCommandError as exc:
            QMessageBox.warning(
                self,
                self._t("document_bundle.title"),
                self._t("document_bundle.failed", error=str(exc)),
            )
            return
        except Exception as exc:
            log_exception("document_bundle.failed", exc, destination=directory)
            QMessageBox.critical(
                self,
                self._t("document_bundle.title"),
                self._t("document_bundle.failed", error=str(exc)),
            )
            return

        self._present_document_bundle_execution(execution)

    def retry_document_bundle_failed_outputs(self) -> None:
        previous = self._last_document_bundle_execution
        if previous is None or previous.run.is_complete:
            self._remember_document_bundle_execution(None)
            QMessageBox.information(
                self,
                self._t("document_bundle.title"),
                self._t("document_bundle.retry_not_required"),
            )
            return

        command = DocumentBundleCommandController(self.project_controller)
        try:
            execution = command.retry_failed(previous)
        except DocumentBundleCommandError as exc:
            QMessageBox.warning(
                self,
                self._t("document_bundle.title"),
                self._t("document_bundle.failed", error=str(exc)),
            )
            return
        except Exception as exc:
            log_exception(
                "document_bundle.retry_failed",
                exc,
                manifest=previous.manifest_path,
            )
            QMessageBox.critical(
                self,
                self._t("document_bundle.title"),
                self._t("document_bundle.failed", error=str(exc)),
            )
            return

        self._present_document_bundle_execution(execution)

    def _present_document_bundle_execution(
        self,
        execution: RecordedDocumentBundleExecution,
    ) -> None:
        produced_files = sum(len(result.paths) for result in execution.run.results)
        failed_outputs = execution.run.failed_output_ids
        if failed_outputs:
            message = self._t(
                "document_bundle.partial",
                files=produced_files,
                failed=", ".join(failed_outputs),
                manifest=execution.manifest_path,
            )
            status_message = self._t(
                "document_bundle.status_partial",
                failed=len(failed_outputs),
            )
        else:
            message = self._t(
                "document_bundle.complete",
                files=produced_files,
                manifest=execution.manifest_path,
            )
            status_message = self._t(
                "document_bundle.status_complete",
                files=produced_files,
            )
        QMessageBox.information(self, self._t("document_bundle.title"), message)
        self.statusBar().showMessage(status_message, 7000)
        self._remember_document_bundle_execution(execution)

    def _remember_document_bundle_execution(
        self,
        execution: RecordedDocumentBundleExecution | None,
    ) -> None:
        self._last_document_bundle_execution = (
            execution if execution is not None and not execution.run.is_complete else None
        )
        self.retry_document_bundle_action.setEnabled(
            self._last_document_bundle_execution is not None
        )

    def _document_bundle_default_directory(self) -> Path:
        if self.project_controller.project_path is not None:
            return self.project_controller.project_path.parent
        desktop = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DesktopLocation)
        return Path(desktop or Path.home())

    def show_well_passport(self) -> None:
        from geoworkbench.ui.well_passport_dialog import WellPassportDialog

        if self.session.current_well is None:
            QMessageBox.information(self, self.windowTitle(), {
                AppLanguage.RU: "Сначала выберите скважину в проекте.",
                AppLanguage.KK: "Алдымен жобадан ұңғыманы таңдаңыз.",
                AppLanguage.EN: "Select a well in the project first.",
            }[self.language])
            return
        if WellPassportDialog(self.session, self, language=self.language).exec() == QDialog.DialogCode.Accepted:
            self._update_title()

    def _user_header_family_choices(self) -> tuple[tuple[str, str], ...]:
        families: dict[str, str] = {}
        for form in self.form_repository.list_forms():
            families.setdefault(form.family_id, form.name)
        return tuple(families.items())

    def show_header_catalog(self) -> None:
        HeaderCatalogDialog(
            self.masterlog_template_controller,
            self,
            language=self.language, family_choices=self._user_header_family_choices(),
        ).exec()
        self._update_title()

    def show_logo_catalog(self) -> None:
        LogoCatalogDialog(
            self.logo_catalog_controller,
            self,
            language=self.language,
        ).exec()
        self._update_title()

    def _print_header_choices(self, *, include_linked: bool = True) -> tuple[tuple[str, str], ...]:
        choices: list[tuple[str, str]] = []
        known: set[str] = set()
        for item in catalog_items(self.session.project.masterlog_templates, self.language, include_language_variants=True):
            if not include_linked and item.form_family_id:
                known.add(item.catalog_id)
                continue
            label = item.name
            orientation_label = {
                "portrait": self._t("print.portrait"),
                "landscape": self._t("print.landscape"),
            }.get(item.preferred_orientation)
            if orientation_label:
                label += f" · {orientation_label}"
            if item.factory:
                label += {
                    AppLanguage.RU: " — заводская",
                    AppLanguage.KK: " — зауыттық",
                    AppLanguage.EN: " — factory",
                }[self.language]
            choices.append((item.catalog_id, label))
            known.add(item.catalog_id)
        for template in sorted(
            self.session.project.masterlog_templates.values(),
            key=lambda value: value.name.casefold(),
        ):
            if (template.template_id in known or not template.header_elements
                    or (not include_linked and template.properties.get("form_family_id"))):
                continue
            suffix = {
                AppLanguage.RU: " — из Masterlog",
                AppLanguage.KK: " — Masterlog үлгісінен",
                AppLanguage.EN: " — from Masterlog",
            }[self.language]
            choices.append((template.template_id, template.name + suffix))
        return tuple(choices)

    def _print_header_orientation_by_id(self) -> dict[str, str]:
        """Return the persisted orientation contract for every print header."""

        result = {
            item.catalog_id: item.preferred_orientation
            for item in catalog_items(self.session.project.masterlog_templates, self.language, include_language_variants=True)
        }
        for template in self.session.project.masterlog_templates.values():
            if template.header_elements:
                result.setdefault(
                    template.template_id,
                    header_preferred_orientation(template),
                )
        return result

    def _manage_print_headers(self, *, include_linked: bool = True) -> tuple[tuple[str, str], ...]:
        self.show_header_catalog()
        return self._print_header_choices(include_linked=include_linked)

    def _print_header_preview_pixmap(
        self, catalog_id: str, output_language: AppLanguage | None = None,
    ) -> QPixmap | None:
        try:
            template = resolve_catalog_header(self.session.project.masterlog_templates, catalog_id)
        except KeyError:
            return None
        # The shared renderer gives a fixed header language precedence.
        return render_header_preview_pixmap(
            template, self.session, QSize(1200, 320), language=output_language or self.language, mode="header"
        )

    def _open_print_header_from_center(self, catalog_id: str, *, include_linked: bool = True) -> str | None:
        dialog = HeaderCatalogDialog(
            self.masterlog_template_controller, self, language=self.language,
            selection_mode=True, family_choices=self._user_header_family_choices(),
            include_linked=include_linked,
        )
        dialog.refresh(catalog_id)
        accepted = dialog.exec() == QDialog.DialogCode.Accepted
        self._update_title()
        return dialog.selected_catalog_id if accepted else None

    def _edit_print_header_data_from_center(self, catalog_id: str) -> str | None:
        from geoworkbench.printing.header_fields import PASSPORT_HEADER_FIELDS, template_header_values
        from geoworkbench.ui.masterlog_header_dialog import HeaderDataDialog

        controller = self.masterlog_template_controller
        templates = self.session.project.masterlog_templates
        source = resolve_catalog_header(templates, catalog_id)
        dialog = HeaderDataDialog(
            controller, catalog_id, self, language=self.language, source_template=source,
        )
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return None
        values = dialog.values()
        well = self.session.current_well
        if well is not None and well.passport is not None:
            values = {
                **{key: value for key, value in template_header_values(source).items()
                   if key in PASSPORT_HEADER_FIELDS},
                **values,
            }
        if catalog_id in templates and is_user_header_template(source):
            controller.update_header_fields(catalog_id, values)
            result_id = catalog_id
        else:
            # A factory or complete Masterlog must not be overwritten from
            # the print center. Ask for an independent reusable copy.
            language = self.language
            title = {
                AppLanguage.RU: "Сохранить шапку для печати",
                AppLanguage.KK: "Баспа тақырыбын сақтау",
                AppLanguage.EN: "Save print header",
            }[language]
            label = {
                AppLanguage.RU: "Название самостоятельной шапки",
                AppLanguage.KK: "Жеке тақырыптың атауы",
                AppLanguage.EN: "Independent header name",
            }[language]
            suffix = {
                AppLanguage.RU: " — шапка",
                AppLanguage.KK: " — тақырып",
                AppLanguage.EN: " — header",
            }[language]
            display_name = next(
                (item.name for item in catalog_items(templates, language, include_language_variants=True)
                 if item.catalog_id == catalog_id),
                source.name,
            )
            name, accepted = QInputDialog.getText(self, title, label, text=display_name + suffix)
            if not accepted:
                return None
            clean_name = name.strip()
            if not clean_name or len(clean_name) > 200:
                raise ValueError({
                    AppLanguage.RU: "Название шапки должно содержать от 1 до 200 символов.",
                    AppLanguage.KK: "Тақырып атауында 1–200 таңба болуы керек.",
                    AppLanguage.EN: "A header name must contain 1–200 characters.",
                }[language])
            if any(item.name.casefold() == clean_name.casefold() for item in templates.values()):
                raise ValueError({
                    AppLanguage.RU: "Шапка с таким названием уже существует.",
                    AppLanguage.KK: "Осындай атауы бар тақырып бұрыннан бар.",
                    AppLanguage.EN: "A header with that name already exists.",
                }[language])
            saved = controller.copy_header_catalog_item(catalog_id, clean_name, header_fields=values)
            result_id = saved.template_id
        self._update_title()
        return result_id

    def _resolve_print_header(self, job: PrintJobSettings):
        catalog_id = job.header_template_id
        if catalog_id is None:
            return None
        try:
            return resolve_catalog_header(self.session.project.masterlog_templates, catalog_id)
        except KeyError as exc:
            raise ValueError(f"Печатная шапка не найдена: {catalog_id}") from exc

    def save_export_profile(self) -> None:
        dataset = self.session.current_dataset
        selection = self.dataset_selection
        if dataset is None or selection.dataset_id != dataset.dataset_id:
            QMessageBox.information(
                self, self._t("export_profile.title"), self._t("export_profile.select_curves")
            )
            return
        if not selection.curve_ids:
            QMessageBox.information(
                self, self._t("export_profile.title"), self._t("export_profile.select_curves")
            )
            return
        name, accepted = QInputDialog.getText(
            self, self._t("export_profile.save"), self._t("export_profile.name")
        )
        if not accepted:
            return
        try:
            profile = self.dataset_export_controller.save_selection_profile(
                name, list(selection.curve_ids)
            )
        except (KeyError, RuntimeError, ValueError) as exc:
            QMessageBox.warning(self, self._t("export_profile.title"), str(exc))
            return
        self._update_title()
        self._log(self._t("export_profile.saved", name=profile.name))

    def apply_export_profile(self) -> None:
        profile_id = self._select_export_profile(self._t("export_profile.apply"))
        if profile_id is None:
            return
        dataset = self.session.current_dataset
        if dataset is None:
            return
        try:
            curve_ids = self.dataset_export_controller.resolve_profile_curve_ids(profile_id)
            interval = (
                self.dataset_selection.interval
                if self.dataset_selection.dataset_id == dataset.dataset_id
                else None
            )
            if interval is None:
                finite_depth = dataset.depth[np.isfinite(dataset.depth)]
                if finite_depth.size == 0:
                    raise ValueError("В наборе нет конечных значений глубины")
                interval = (float(np.min(finite_depth)), float(np.max(finite_depth)))
            self.dataset_selection.select(dataset, *interval, curve_ids)
        except (KeyError, RuntimeError, ValueError) as exc:
            QMessageBox.warning(self, self._t("export_profile.title"), str(exc))
            return
        profile = self.session.project.export_profiles[profile_id]
        self._log(self._t("export_profile.applied", name=profile.name))

    def delete_export_profile(self) -> None:
        profile_id = self._select_export_profile(self._t("export_profile.delete"))
        if profile_id is None:
            return
        profile = self.session.project.export_profiles[profile_id]
        try:
            self.dataset_export_controller.delete_selection_profile(profile_id)
        except KeyError as exc:
            QMessageBox.warning(self, self._t("export_profile.title"), str(exc))
            return
        self._update_title()
        self._log(self._t("export_profile.deleted", name=profile.name))

    def _select_export_profile(self, title: str) -> str | None:
        profiles = sorted(
            self.session.project.export_profiles.values(),
            key=lambda profile: profile.name.casefold(),
        )
        if not profiles:
            QMessageBox.information(
                self, self._t("export_profile.title"), self._t("export_profile.empty")
            )
            return None
        labels = [profile.name for profile in profiles]
        selected, accepted = QInputDialog.getItem(
            self, title, self._t("export_profile.name"), labels, 0, False
        )
        if not accepted:
            return None
        return next(profile.profile_id for profile in profiles if profile.name == selected)

    def export_current_json(self) -> None:
        dataset = self.session.current_dataset
        if dataset is None:
            QMessageBox.information(
                self, self._t("json_export.title"), self._t("export.select_dataset")
            )
            return
        filename, _ = QFileDialog.getSaveFileName(
            self,
            self._t("json_export.save_title"),
            str(Path.cwd() / f"{dataset.name}.json"),
            "JSON (*.json)",
        )
        if not filename:
            return
        target = Path(filename)
        if target.suffix.casefold() != ".json":
            target = target.with_suffix(".json")
        overwrite = self._confirm_export_overwrite(target)
        if overwrite is None:
            return
        try:
            exported = self.dataset_export_controller.export_current_json(
                target, overwrite=overwrite
            )
        except FileExistsError:
            message = self._t("export.destination_exists", name=target.name)
            QMessageBox.critical(self, self._t("json_export.title"), message)
            self._log(message)
            return
        except (DatasetJsonExportError, OSError, RuntimeError) as exc:
            QMessageBox.critical(self, self._t("json_export.title"), str(exc))
            self._log(self._t("json_export.failed", error=str(exc)))
            return
        message = self._t("json_export.success", name=exported.name)
        self._log(message)
        self.statusBar().showMessage(message)

    def export_current_parquet(self) -> None:
        dataset = self.session.current_dataset
        if dataset is None:
            QMessageBox.information(
                self, self._t("parquet_export.title"), self._t("export.select_dataset")
            )
            return
        filename, _ = QFileDialog.getSaveFileName(
            self,
            self._t("parquet_export.save_title"),
            str(Path.cwd() / f"{dataset.name}.parquet"),
            "Parquet (*.parquet)",
        )
        if not filename:
            return
        target = Path(filename)
        if target.suffix.casefold() != ".parquet":
            target = target.with_suffix(".parquet")
        overwrite = self._confirm_export_overwrite(target)
        if overwrite is None:
            return
        try:
            exported = self.dataset_export_controller.export_current_parquet(
                target, overwrite=overwrite
            )
        except FileExistsError:
            message = self._t("export.destination_exists", name=target.name)
            QMessageBox.critical(self, self._t("parquet_export.title"), message)
            self._log(message)
            return
        except (DatasetParquetExportError, OSError, RuntimeError) as exc:
            QMessageBox.critical(self, self._t("parquet_export.title"), str(exc))
            self._log(self._t("parquet_export.failed", error=str(exc)))
            return
        message = self._t("parquet_export.success", name=exported.name)
        self._log(message)
        self.statusBar().showMessage(message)

    def show_interpretation_report(self) -> None:
        if self.session.current_well is None:
            QMessageBox.information(
                self,
                self._t("interpretation_report.title"),
                self._t("interpretation_report.select_well"),
            )
            return
        InterpretationReportDialog(
            self.session,
            self,
            language=self.language,
        ).exec()

    def show_data_inspector(self) -> None:
        if self.session.current_dataset is None:
            QMessageBox.information(self, self._t("data.title"), self._t("data.select_dataset"))
            return
        DataInspectorDialog(
            self.data_inspector_controller,
            self.header_editing_controller,
            self.curve_metadata_controller,
            self,
            language=self.language,
        ).exec()
        self._show_current_dataset()
        self._refresh_tree()
        self._update_title()

    def _create_session_binding_controller(self) -> SessionBindingController:
        bindings = SessionBindingController()
        bindings.register(self.tablet_controller, name="tablet")
        bindings.register(
            self.curve_editing_controller,
            reset_hooks=(self.curve_editing_controller.clear_history,),
            name="curve_editing",
        )
        bindings.register(self.dataset_export_controller, name="dataset_export")
        bindings.register(
            self.dataset_merge_controller,
            reset_hooks=(self.dataset_merge_controller.clear_history,),
            name="dataset_merge",
        )
        bindings.register(self.derived_dataset_controller, name="derived_dataset")
        bindings.register(self.data_inspector_controller, name="data_inspector")
        bindings.register(
            self.header_editing_controller,
            reset_hooks=(self.header_editing_controller.clear_history,),
            name="header_editing",
        )
        bindings.register(
            self.curve_metadata_controller,
            reset_hooks=(self.curve_metadata_controller.clear_history,),
            name="curve_metadata",
        )
        bindings.register(
            self.curve_transfer_controller,
            reset_hooks=(self.curve_transfer_controller.clear_history,),
            name="curve_transfer",
        )
        bindings.register(
            self.external_las_insert_controller,
            reset_hooks=(self.external_las_insert_controller.clear_history,),
            name="external_las_insert",
        )
        bindings.register(self.gas_ratio_project_controller, name="gas_ratio")
        bindings.register(self.formula_execution_controller, name="formula_execution")
        bindings.register(
            self.custom_formula_controller,
            reset_hooks=(self.custom_formula_controller.clear_history,),
            name="custom_formula",
        )
        bindings.register(self.lag_correction_controller, name="lag_correction")
        bindings.register(self.time_depth_mapping_controller, name="time_depth_mapping")
        bindings.register(
            self.time_to_depth_controller,
            reset_hooks=(self.time_to_depth_controller.clear_history,),
            name="time_to_depth",
        )
        bindings.register(
            self.depth_annotation_controller,
            reset_hooks=(self.depth_annotation_controller.clear_history,),
            name="depth_annotation",
        )
        bindings.register(self.lithology_controller, name="lithology")
        bindings.register(self.cuttings_controller, name="cuttings")
        bindings.register(
            self.interpretation_controller,
            reset_hooks=(self.interpretation_controller.reset_state,),
            name="interpretation",
        )
        bindings.register(
            self.interpretation_calculation_controller,
            name="interpretation_calculation",
        )
        bindings.register(self.stratigraphy_controller, name="stratigraphy")
        bindings.register(self.stratigraphy_catalog_controller, name="stratigraphy_catalog")
        bindings.register(self.lithotype_catalog_controller, name="lithotype_catalog")
        bindings.register(self.description_template_controller, name="description_template")
        bindings.register(
            self.depth_axis_controller,
            reset_hooks=(self.depth_axis_controller.clear_history,),
            name="depth_axis",
        )
        bindings.register(self.nct_calculation_controller, name="nct_calculation")
        bindings.register(self.new_las_controller, name="new_las")
        bindings.register(
            self.daily_las_growth_controller,
            reset_hooks=(self.daily_las_growth_controller.reset_state,),
            name="daily_las_growth",
        )
        bindings.register(self.witsml_import_coordinator, name="witsml_import")
        bindings.register(
            self.las_range_editing_controller,
            reset_hooks=(self.las_range_editing_controller.clear_history,),
            name="las_range_editing",
        )
        bindings.register(self.masterlog_template_controller, name="masterlog_template")
        return bindings

    def _bind_project_session(self) -> None:
        self._session_bindings.bind(self.session)
        self._selected_track_id = None
        self._selected_annotation_id = None
        self.external_las_insert_controller.formula_registry = self.formula_registry
        self._configure_edit_dependencies()
        self._update_merge_actions()
        self._update_transfer_actions()
        self._update_external_las_insert_actions()
        self._update_depth_axis_actions()
        self._update_curve_edit_actions()

    def _configure_edit_dependencies(self) -> None:
        graph = self.formula_registry.build_dependency_graph()
        basic_inputs = ("C1", "C2", "C3", "IC4", "NC4", "C4", "IC5", "NC5", "C5")
        basic_outputs = (
            "C1_C2",
            "C1_C3",
            "C2_C3",
            "C1_C2C3",
            "TG_CALC",
            "C1_REL",
            "C2_REL",
            "C3_REL",
            "IC4_REL",
            "NC4_REL",
            "C4_REL",
            "IC5_REL",
            "NC5_REL",
            "C5_REL",
        )
        for source in basic_inputs:
            for target in basic_outputs:
                try:
                    graph.add_dependency(source, target)
                except ValueError:
                    pass
        self.curve_editing_controller.dependency_graph = graph
        self.curve_editing_controller.formula_registry = self.formula_registry
        self.las_range_editing_controller.formula_registry = self.formula_registry

    def _editable_curve_choices(self) -> list[tuple[str, str]]:
        dataset = self.session.current_dataset
        if dataset is None:
            return []
        choices: list[tuple[str, str]] = []
        for curve in sorted(
            dataset.curves.values(),
            key=lambda item: item.metadata.original_mnemonic.casefold(),
        ):
            if not editable_source(curve):
                continue
            mnemonic = curve.metadata.original_mnemonic
            unit = (curve.metadata.unit or "").strip()
            description = (curve.metadata.description or "").strip()
            label = mnemonic
            if unit:
                label += f" [{unit}]"
            if description and description.casefold() != mnemonic.casefold():
                label += f" — {description}"
            choices.append((label, mnemonic))
        return choices

    def _choose_curve_for_pencil(self, preferred: str = "") -> str | None:
        choices = self._editable_curve_choices()
        if not choices:
            QMessageBox.information(
                self,
                self._t("shell.curve_pencil"),
                self._t("shell.curve_pencil_no_curves"),
            )
            return None
        labels = [label for label, _ in choices]
        initial = 0
        for index, (_, mnemonic) in enumerate(choices):
            if mnemonic.casefold() == preferred.casefold():
                initial = index
                break
        selected, accepted = QInputDialog.getItem(
            self,
            self._t("shell.curve_pencil_choose_title"),
            self._t("shell.curve_pencil_choose_prompt"),
            labels,
            initial,
            False,
        )
        if not accepted:
            return None
        for label, mnemonic in choices:
            if label == selected:
                return mnemonic
        return None

    def _activate_curve_pencil(self, mnemonic: str) -> bool:
        dataset = self.session.current_dataset
        if dataset is None:
            return False
        self.tablet_view.set_curve_pencil_mode(False)
        self.curve_view.show_dataset(dataset, [mnemonic])
        self._show_workspace(self.curve_view)
        if not self.curve_view.set_edit_mode(True):
            return False
        self.statusBar().showMessage(self._t("shell.curve_pencil_active_status", mnemonic=mnemonic))
        return True

    def _activate_tablet_curve_pencil(
        self, mnemonic: str = "", *, track_id: str | None = None
    ) -> bool:
        self.curve_view.set_edit_mode(False)
        activated = (
            self.tablet_view.set_curve_pencil_mode(True, track_id=track_id, mnemonic=mnemonic)
            if track_id and mnemonic
            else self.tablet_view.activate_curve_pencil_for_mnemonic(mnemonic)
            if mnemonic
            else self.tablet_view.set_curve_pencil_mode(True)
        )
        if not activated:
            return False
        target = self.tablet_view.curve_pencil_target
        active_mnemonic = target[1] if target is not None else mnemonic
        self._show_workspace(self.tablet_view)
        self.statusBar().showMessage(
            self._t("shell.curve_pencil_active_status", mnemonic=active_mnemonic)
        )
        return True

    def _sync_pencil_action_from_tablet(self, enabled: bool, mnemonic: str) -> None:
        self.pencil_action.blockSignals(True)
        self.pencil_action.setChecked(enabled)
        self.pencil_action.blockSignals(False)
        if enabled:
            self.statusBar().showMessage(
                self._t("shell.curve_pencil_active_status", mnemonic=mnemonic)
            )
        else:
            self.statusBar().showMessage(self._t("shell.curve_pencil_inactive_status"), 3000)

    def _deactivate_curve_pencil_for_layout_change(self, reason: str) -> None:
        """End curve editing before a form replaces the Qt widget tree."""

        target = self.tablet_view.curve_pencil_target
        was_active = self.tablet_view.curve_pencil_enabled or self.pencil_action.isChecked()
        self.curve_view.set_edit_mode(False)
        self.tablet_view.set_curve_pencil_mode(False)
        self.pencil_action.blockSignals(True)
        self.pencil_action.setChecked(False)
        self.pencil_action.blockSignals(False)
        if was_active:
            log_event(
                "forms.pencil.deactivated_for_layout_change",
                reason=reason,
                track_id=target[0] if target is not None else "",
                mnemonic=target[1] if target is not None else "",
            )

    def _start_curve_pencil_from_tablet(self, track_id: str, mnemonic: str) -> None:
        editable = {item_mnemonic for _, item_mnemonic in self._editable_curve_choices()}
        target = mnemonic if mnemonic in editable else self._choose_curve_for_pencil(mnemonic)
        if not target:
            return
        if self._activate_tablet_curve_pencil(target, track_id=track_id):
            self.pencil_action.blockSignals(True)
            self.pencil_action.setChecked(True)
            self.pencil_action.blockSignals(False)

    def toggle_curve_edit_mode(self, enabled: bool) -> None:
        if enabled:
            if self.session.current_dataset is None:
                self.pencil_action.setChecked(False)
                QMessageBox.information(
                    self,
                    self._t("shell.curve_pencil"),
                    self._t("shell.curve_pencil_no_dataset"),
                )
                return
            if self.tabs.currentWidget() is self.tablet_view:
                selected_target = self.tablet_view.selected_curve_pencil_target()
                activated = (
                    self._activate_tablet_curve_pencil(
                        selected_target[1], track_id=selected_target[0]
                    )
                    if selected_target is not None
                    else self._activate_tablet_curve_pencil()
                )
                if not activated:
                    # A form may contain only depth, geology or calculated tracks.
                    # Allow editing an original LAS channel in the single-curve view.
                    mnemonic = self._choose_curve_for_pencil()
                    if mnemonic and self._activate_curve_pencil(mnemonic):
                        return
                    self.pencil_action.blockSignals(True)
                    self.pencil_action.setChecked(False)
                    self.pencil_action.blockSignals(False)
                return
            if self.curve_view.can_edit:
                mnemonic = self.curve_view.editable_mnemonic
            else:
                mnemonic = self._choose_curve_for_pencil()
            if not mnemonic or not self._activate_curve_pencil(mnemonic):
                self.pencil_action.blockSignals(True)
                self.pencil_action.setChecked(False)
                self.pencil_action.blockSignals(False)
                return
        else:
            self.curve_view.set_edit_mode(False)
            self.tablet_view.set_curve_pencil_mode(False)
            self.statusBar().showMessage(self._t("shell.curve_pencil_inactive_status"), 3000)

    def _apply_curve_draw_edit(
        self,
        curve_id: str,
        indices: object,
        new_values: object,
    ) -> None:
        sample_count = int(np.asarray(indices).size)
        log_event(
            "curve_edit.requested",
            curve_id=curve_id,
            samples=sample_count,
            tablet_pencil=self.tablet_view.curve_pencil_enabled,
        )
        try:
            outcome = self.curve_editing_controller.edit_curve(
                curve_id,
                np.asarray(indices, dtype=np.int64),
                np.asarray(new_values, dtype=np.float64),
                description="Карандаш",
            )
        except (IndexError, KeyError, RuntimeError, ValueError) as exc:
            log_exception(
                "curve_edit.failed",
                exc,
                curve_id=curve_id,
                samples=sample_count,
            )
            self.tablet_view.acknowledge_curve_pencil_commit(False, str(exc))
            QMessageBox.warning(self, "Редактор кривой", str(exc))
            return
        self.tablet_view.acknowledge_curve_pencil_commit(True)
        self._after_curve_edit(outcome)

    def undo_project_edit(self) -> None:
        command = self.edit_history.next_undo
        if command is None:
            QMessageBox.warning(self, "Отмена редактирования", "Нет команд для отмены")
            return
        if command.history_domain == "curve":
            self.undo_curve_edit()
            return
        if command.history_domain == "header":
            try:
                description = self.header_editing_controller.undo()
            except RuntimeError as exc:
                QMessageBox.warning(self, "Отмена редактирования", str(exc))
                return
            self._after_header_history_change(description)
            return
        if command.history_domain == "curve_metadata":
            try:
                description = self.curve_metadata_controller.undo()
            except RuntimeError as exc:
                QMessageBox.warning(self, "Отмена редактирования", str(exc))
                return
            self._after_curve_metadata_history_change(description)
            return
        if command.history_domain == "curve_transfer":
            self.undo_curve_transfer()
            return
        if command.history_domain == "dataset_merge":
            self.undo_dataset_merge()
            return
        if command.history_domain == "external_las_insert":
            self.undo_external_las_insert()
            return
        if command.history_domain == "lithology":
            try:
                description = self.lithology_controller.undo()
            except RuntimeError as exc:
                QMessageBox.warning(self, "Отмена редактирования", str(exc))
                return
            self._after_lithology_history_change(description)
            return
        QMessageBox.warning(
            self,
            "Отмена редактирования",
            f"Неподдерживаемый тип команды: {command.history_domain}",
        )

    def redo_project_edit(self) -> None:
        command = self.edit_history.next_redo
        if command is None:
            QMessageBox.warning(self, "Повтор редактирования", "Нет команд для повтора")
            return
        if command.history_domain == "curve":
            self.redo_curve_edit()
            return
        if command.history_domain == "header":
            try:
                description = self.header_editing_controller.redo()
            except RuntimeError as exc:
                QMessageBox.warning(self, "Повтор редактирования", str(exc))
                return
            self._after_header_history_change(description)
            return
        if command.history_domain == "curve_metadata":
            try:
                description = self.curve_metadata_controller.redo()
            except RuntimeError as exc:
                QMessageBox.warning(self, "Повтор редактирования", str(exc))
                return
            self._after_curve_metadata_history_change(description)
            return
        if command.history_domain == "curve_transfer":
            self.redo_curve_transfer()
            return
        if command.history_domain == "dataset_merge":
            self.redo_dataset_merge()
            return
        if command.history_domain == "external_las_insert":
            self.redo_external_las_insert()
            return
        if command.history_domain == "lithology":
            try:
                description = self.lithology_controller.redo()
            except RuntimeError as exc:
                QMessageBox.warning(self, "Повтор редактирования", str(exc))
                return
            self._after_lithology_history_change(description)
            return
        QMessageBox.warning(
            self,
            "Повтор редактирования",
            f"Неподдерживаемый тип команды: {command.history_domain}",
        )

    def undo_curve_edit(self) -> None:
        try:
            outcome = self.curve_editing_controller.undo()
        except RuntimeError as exc:
            QMessageBox.warning(self, "Отмена редактирования", str(exc))
            return
        self._after_curve_edit(outcome)

    def redo_curve_edit(self) -> None:
        try:
            outcome = self.curve_editing_controller.redo()
        except RuntimeError as exc:
            QMessageBox.warning(self, "Повтор редактирования", str(exc))
            return
        self._after_curve_edit(outcome)

    def _after_header_history_change(self, description: str) -> None:
        dataset = self.session.current_dataset
        if dataset is None or self.tablet_view._dataset is not dataset:
            # A newly bound session may not have installed its view yet.
            self._show_current_dataset()
        else:
            # Header commands change only header dictionaries and the well name.
            # Keep the current plot tree, depth window, and active editing tools.
            # The LAS editor and report workspace read the updated dataset.
            self.las_table_editor.set_dataset(dataset)
            self.interpretation_report_workspace.refresh()
        self._refresh_tree()
        self._update_title()
        self.statusBar().showMessage(description)

    def _after_curve_metadata_history_change(self, description: str) -> None:
        dataset = self.session.current_dataset
        if dataset is not None:
            # Metadata undo/redo does not replace the Dataset or TabletLayout.
            # Refresh the existing presentation surfaces in place instead of
            # recreating every PlotWidget through _show_current_dataset().
            self.curve_view.show_dataset(dataset)
            self.las_table_editor.set_dataset(dataset)
            self.curve_browser.set_dataset(dataset)
            self.curve_browser.select_recommended()
            self.tablet_view.refresh_dataset_metadata(dataset)
            self.interpretation_report_workspace.refresh()
        self._refresh_tree()
        self._update_title()
        self.statusBar().showMessage(description)

    def _after_lithology_history_change(self, description: str) -> None:
        dataset = self.session.current_dataset
        well = self.session.current_well
        if (
            dataset is None
            or well is None
            or self.tablet_view._dataset is not dataset
            or self.tablet_view.layout_model is not self.session.current_tablet_layout
        ):
            self._show_current_dataset()
        else:
            self.tablet_view.refresh_lithology_history(
                well.lithology, self.lithotype_catalog_controller.available()
            )
            self.interpretation_report_workspace.refresh()
        self._refresh_tree()
        self._update_title()
        self.statusBar().showMessage(description)

    def _after_curve_edit(self, outcome: CurveEditOutcome) -> None:
        dataset = self.session.current_dataset
        if dataset is not None and dataset.dataset_id == outcome.dataset_id:
            tablet_pencil_active = self.tablet_view.curve_pencil_enabled
            self.curve_view.show_dataset(dataset, [outcome.mnemonic])
            self.curve_view.set_edit_mode(
                self.pencil_action.isChecked() and not tablet_pencil_active
            )
            changed_mnemonics = tuple(
                dict.fromkeys(
                    (
                        outcome.mnemonic,
                        *outcome.affected_mnemonics,
                        *outcome.recalculated_mnemonics,
                    )
                )
            )
            self.tablet_view.refresh_dataset_curves(dataset, changed_mnemonics)
            self.las_table_editor.set_dataset(dataset)
        self._update_curve_edit_actions()
        self._update_title()
        self.tablet_view.mark_curve_pencil_unsaved()
        recalculated_status = ", ".join(outcome.recalculated_mnemonics) or "—"
        self.statusBar().showMessage(
            self._t(
                "curve_edit.unsaved_status",
                mnemonic=outcome.mnemonic,
                recalculated=recalculated_status,
            )
        )
        affected = ", ".join(outcome.affected_mnemonics) or "нет"
        recalculated = ", ".join(outcome.recalculated_mnemonics) or "нет"
        failed = ", ".join(outcome.failed_mnemonics) or "нет"
        self._log(
            f"{outcome.operation}: {outcome.mnemonic}; зависимые: {affected}; "
            f"пересчитано: {recalculated}; ошибки: {failed}"
        )
        log_event(
            "curve_edit.completed",
            operation=outcome.operation,
            dataset_id=outcome.dataset_id,
            mnemonic=outcome.mnemonic,
            affected=",".join(outcome.affected_mnemonics),
            recalculated=",".join(outcome.recalculated_mnemonics),
            failed=",".join(outcome.failed_mnemonics),
            incremental_tablet_refresh=True,
        )

    def _after_table_edit(self) -> None:
        dataset = self.session.current_dataset
        if dataset is None:
            return
        self.curve_view.show_dataset(dataset)
        self.tablet_view.set_dataset(dataset)
        self._refresh_tree()
        self._update_title()
        self.statusBar().showMessage("Значение изменено; газовые производные пересчитаны")

    def _update_curve_edit_actions(self) -> None:
        self.undo_action.setEnabled(self.edit_history.can_undo)
        self.redo_action.setEnabled(self.edit_history.can_redo)
        self.tablet_view.set_curve_pencil_history_state(
            self.curve_editing_controller.can_undo,
            self.curve_editing_controller.can_redo,
        )

    def _build_tablet_from_curve_selection(self, mnemonics: object) -> None:
        selected = [str(item) for item in mnemonics] if isinstance(mnemonics, list) else []
        if not selected:
            return
        try:
            layout = self.tablet_controller.build_layout_for_curves(selected)
        except (RuntimeError, ValueError) as exc:
            QMessageBox.warning(self, self._t("curve_browser.title"), str(exc))
            return
        self._selected_track_id = None
        self.curve_browser.set_replace_enabled(False)
        self.tablet_view.set_layout_and_dataset(
            layout,
            self.session.current_dataset,
        )
        self._show_workspace(self.tablet_view)
        self.curve_browser_dock.hide()
        self._refresh_tree()
        self._update_title()
        self.statusBar().showMessage(self._t("curve_browser.built_status", count=len(selected)))

    def _add_curves_from_browser(self, mnemonics: object) -> None:
        selected = [str(item) for item in mnemonics] if isinstance(mnemonics, list) else []
        if not selected:
            return
        try:
            track = self.tablet_controller.add_track(TrackKind.CURVE, selected)
        except (RuntimeError, ValueError) as exc:
            QMessageBox.warning(self, self._t("curve_browser.title"), str(exc))
            return
        self.tablet_view.refresh_view()
        self._show_track_in_inspector(track.track_id)
        self._show_workspace(self.tablet_view)
        self._refresh_tree()
        self._update_title()

    def _replace_selected_track_curves(self, mnemonics: object) -> None:
        selected = [str(item) for item in mnemonics] if isinstance(mnemonics, list) else []
        if not selected or self._selected_track_id is None:
            return
        try:
            track = self.tablet_controller.replace_track_curves(self._selected_track_id, selected)
        except (KeyError, RuntimeError, ValueError) as exc:
            QMessageBox.warning(self, self._t("curve_browser.title"), str(exc))
            return
        self.tablet_view.refresh_view()
        self.inspector.show_track(track, suggested_range=self._track_data_range(track))
        self._refresh_tree()
        self._update_title()

    def show_constructor(self) -> None:
        dialog = UniversalConstructorDialog(
            self.masterlog_template_controller,
            self,
            language=self.language,
            open_form_manager=self.show_form_manager,
            open_template_manager=self.show_masterlog_templates,
            import_skf=self._choose_and_import_skf,
        )
        dialog.exec()
        self._refresh_tree()
        self._update_title()

    def show_form_manager(self) -> None:
        snapshot = self._capture_tablet_form_snapshot()
        preview_applied = False
        log_event(
            "forms.manager.opened",
            dataset_id=(
                self.session.current_dataset.dataset_id
                if self.session.current_dataset is not None
                else ""
            ),
            pencil_active=self.tablet_view.curve_pencil_enabled,
        )

        def preview(form) -> None:
            nonlocal preview_applied
            preview_applied = (
                self.apply_form_to_tablet(form, mark_dirty=False, notify=False) or preview_applied
            )

        dialog = FormManagerDialog(
            self.form_repository,
            self,
            language=self.language.value,
            dataset=self.session.current_dataset,
            preview_callback=preview,
            print_page_settings=self.print_page_settings,
            print_page_settings_changed=self._set_form_print_page_settings,
            print_form_callback=self._print_form_from_manager,
            initial_form_id=self.user_profile_settings.selected_form_id(),
            skf_import_callback=self._import_skf_form_and_header,
            geosight_import_callback=self._import_legacy_geosight_forms,
            header_choices=catalog_items(
                self.session.project.masterlog_templates, self.language, include_language_variants=True,
            ),
        )
        accepted = dialog.exec() == QDialog.DialogCode.Accepted
        if not accepted or dialog.selected_form is None:
            if preview_applied and snapshot is not None:
                try:
                    self._restore_tablet_form_snapshot(snapshot)
                except Exception as exc:
                    log_exception(
                        "forms.manager.cancel_restore_failed",
                        exc,
                    )
                    QMessageBox.warning(
                        self,
                        self._t("forms.title"),
                        self._t("forms.rollback_failed", error=str(exc)),
                    )
            log_event(
                "forms.manager.closed",
                accepted=False,
                preview_applied=preview_applied,
            )
            return
        applied = self.apply_form_to_tablet(
            dialog.selected_form, rollback_snapshot=snapshot
        )
        if applied:
            self.user_profile_settings.save_selected_form_id(dialog.selected_form.form_id)
        log_event(
            "forms.manager.closed",
            accepted=True,
            form_id=getattr(dialog.selected_form, "form_id", ""),
            form_name=getattr(dialog.selected_form, "name", ""),
        )

    def open_legacy_geosight_form(
        self,
        source: str | Path | None = None,
    ) -> None:
        title = {
            AppLanguage.RU: "Импорт формы GeoSight",
            AppLanguage.KK: "GeoSight пішінін импорттау",
            AppLanguage.EN: "Import GeoSight form",
        }.get(self.language, "Импорт формы GeoSight")
        if source is None:
            filename, _ = QFileDialog.getOpenFileName(
                self,
                title,
                "",
                "GeoSight / GeoScape (*.sd2 *.sf2 *.gsf *.gs2 *.grc);;All files (*)",
            )
            if not filename:
                return
            selected = Path(filename)
        else:
            selected = Path(source)

        try:
            _form, summary = self._import_legacy_geosight_forms(selected)
        except (OSError, RuntimeError, ValueError) as exc:
            QMessageBox.warning(self, title, str(exc))
            return

        QMessageBox.information(self, title, summary)
        self._refresh_tree()
        self._update_title()
        self.show_form_manager()

    def _import_legacy_geosight_forms(self, source: Path):
        bundle = import_legacy_geosight_file(source)
        existing_names = {
            item.name.casefold() for item in self.form_repository.list_forms()
        }
        saved_forms = []
        active_form = None
        warnings: list[str] = []

        for result in bundle.results:
            form = result.form
            original_name = form.name
            candidate = original_name
            suffix = 2
            while candidate.casefold() in existing_names:
                candidate = f"{original_name} ({suffix})"
                suffix += 1
            form.name = candidate
            existing_names.add(candidate.casefold())
            form.description = (
                "Imported from legacy GeoSight/GeoScape Delphi form "
                f"({result.report.root_class}); source: {source.name}."
            )[:2000]
            form.style_id = "imported-geosight"
            form.validate()
            self.form_repository.save(form)
            saved_forms.append(form)
            warnings.extend(result.report.warnings)
            if result is bundle.active_result:
                active_form = form

        if not saved_forms:
            raise ValueError("GeoSight import did not produce any editable forms")
        if active_form is None:
            active_form = saved_forms[0]

        if self.language is AppLanguage.EN:
            lines = [
                f"GeoSight imported: {source.name}",
                f"Forms saved: {len(saved_forms)}",
                f"Active form: {active_form.name}",
            ]
            warning_title = "Warnings"
        elif self.language is AppLanguage.KK:
            lines = [
                f"GeoSight импортталды: {source.name}",
                f"Сақталған пішіндер: {len(saved_forms)}",
                f"Белсенді пішін: {active_form.name}",
            ]
            warning_title = "Ескертулер"
        else:
            lines = [
                f"GeoSight импортирован: {source.name}",
                f"Сохранено форм: {len(saved_forms)}",
                f"Активная форма: {active_form.name}",
            ]
            warning_title = "Предупреждения"

        if warnings:
            lines.extend(("", f"{warning_title}:", *[f"- {item}" for item in warnings]))
        return active_form, "\n".join(lines)

    def _choose_and_import_skf(self) -> bool:
        title = {
            AppLanguage.RU: "Импорт формы SKF",
            AppLanguage.KK: "SKF пішінін импорттау",
            AppLanguage.EN: "Import SKF form",
        }.get(self.language, "Импорт формы SKF")
        filename, _ = QFileDialog.getOpenFileName(
            self,
            title,
            "",
            "Delphi SKF (*.skf);;All files (*)",
        )
        if not filename:
            return False
        options = SkfImportOptionsDialog(self, language=self.language)
        if options.exec() != QDialog.DialogCode.Accepted:
            return False
        try:
            _form, summary = self._import_skf_form_and_header(Path(filename), mode=options.mode)
        except (OSError, RuntimeError, ValueError) as exc:
            QMessageBox.warning(self, title, str(exc))
            return False
        QMessageBox.information(self, title, summary)
        self._refresh_tree()
        self._update_title()
        return True

    def _import_skf_form_and_header(
        self,
        source: Path,
        *,
        mode: SkfImportMode = SkfImportMode.FORM_AND_HEADER,
    ):
        result = import_skf_file(source)
        form = None
        template = None
        header_template = None

        existing_template_names = {
            item.name.casefold() for item in self.session.project.masterlog_templates.values()
        }
        template_name = result.header_template.name
        suffix = 2
        while template_name.casefold() in existing_template_names:
            template_name = f"{result.header_template.name} ({suffix})"
            suffix += 1

        if mode is SkfImportMode.FORM_AND_HEADER:
            template = self.masterlog_template_controller.import_template(
                result.header_template, result.image_assets, template_name
            )
            header_name = f"{template.name} — печатная шапка"
            header_template = self.masterlog_template_controller.save_header_to_catalog(
                template.template_id, header_name
            )
        elif mode is SkfImportMode.HEADER_ONLY:
            header_template = self.masterlog_template_controller.import_header_template(
                result.header_template,
                result.image_assets,
                f"{template_name} — печатная шапка",
            )

        if mode in {SkfImportMode.FORM_AND_HEADER, SkfImportMode.FORM_ONLY}:
            form = result.form
            if header_template is not None:
                form.print_header_template_id = header_template.template_id
            existing_form_names = {
                item.name.casefold() for item in self.form_repository.list_forms()
            }
            original_name = form.name
            suffix = 2
            while form.name.casefold() in existing_form_names:
                form.name = f"{original_name} ({suffix})"
                suffix += 1
            self.form_repository.save(form)

        warning_text = ""
        if result.report.warnings:
            warning_text = "\n\nПредупреждения:\n- " + "\n- ".join(result.report.warnings)
        lines = [
            f"SKF импортирован: {result.report.source_name}",
            f"Компонентов Delphi: {result.report.component_count}",
            f"Колонок формы: {result.report.column_count}",
            f"Элементов шапки: {result.report.header_element_count}",
            f"Изображений: {result.report.image_asset_count}",
        ]
        if form is not None:
            lines.append(f"Форма сохранена: {form.name}")
        if template is not None:
            lines.append(f"Шаблон Masterlog сохранён: {template.name}")
        if header_template is not None:
            lines.append(f"Печатная шапка сохранена в каталог: {header_template.name}")
        summary = "\n".join(lines) + warning_text
        return form, summary

    def _set_form_print_page_settings(self, settings) -> None:
        self.print_page_settings = settings
        self.user_profile_settings.save_print_page_settings(settings)
        self.statusBar().showMessage(
            self._t(
                "print.page_updated",
                format=settings.page_format.value.upper(),
                orientation=self._t(f"print.{settings.orientation.value}"),
            )
        )

    def _capture_tablet_form_snapshot(self) -> _TabletFormSnapshot | None:
        if self.session.current_dataset is None:
            return None
        return _TabletFormSnapshot(
            layout=deepcopy(self.tablet_view.layout_model),
            session_dirty=bool(self.session.dirty),
            selected_track_id=self._selected_track_id,
        )

    def _restore_tablet_form_snapshot(self, snapshot: _TabletFormSnapshot) -> None:
        dataset = self.session.current_dataset
        if dataset is None:
            raise RuntimeError(self._t("forms.rollback_dataset_missing"))
        restored = deepcopy(snapshot.layout)
        # Session and TabletView must share the same fresh model object.  Qt
        # widgets from the failed candidate are never reused: the view disposes
        # them and rebuilds the previous form solely from this serialized model.
        previous_transaction_state = self._form_layout_transaction_active
        self._form_layout_transaction_active = True
        log_event(
            "forms.rollback.started",
            tracks=len(restored.tracks),
            selected_track=snapshot.selected_track_id or "",
        )
        try:
            self.tablet_controller.restore_layout(restored, dirty=snapshot.session_dirty)
            self.tablet_view.set_layout_and_dataset(restored, dataset, preserve_current_range=False)
            self._selected_track_id = snapshot.selected_track_id
            self._refresh_annotation_layer()
            self._refresh_tree()
            self._update_title()
            log_event(
                "forms.rollback.finished",
                tracks=len(restored.tracks),
            )
        except BaseException as exc:
            log_exception(
                "forms.rollback.failed",
                exc,
                tracks=len(restored.tracks),
            )
            raise
        finally:
            self._form_layout_transaction_active = previous_transaction_state

    def apply_form_to_tablet(
        self,
        form,
        *,
        mark_dirty: bool = True,
        notify: bool = True,
        rollback_snapshot: _TabletFormSnapshot | None = None,
    ) -> bool:
        dataset = self.session.current_dataset
        if dataset is None:
            QMessageBox.information(self, self._t("forms.title"), self._t("forms.open_first"))
            return False
        log_event(
            "forms.apply.requested",
            form_id=getattr(form, "form_id", ""),
            form_name=getattr(form, "name", ""),
            dataset_id=dataset.dataset_id,
            preview=not mark_dirty,
            pencil_active=self.tablet_view.curve_pencil_enabled,
        )
        try:
            result = self.form_apply_engine.build_layout(form, dataset)
        except (KeyError, RuntimeError, TypeError, ValueError) as exc:
            log_exception(
                "forms.apply.build_failed",
                exc,
                form_id=getattr(form, "form_id", ""),
                form_name=getattr(form, "name", ""),
                dataset_id=dataset.dataset_id,
            )
            if notify:
                QMessageBox.warning(self, self._t("forms.title"), str(exc))
            else:
                self.statusBar().showMessage(str(exc), 5000)
                self._log(str(exc))
            return False

        # Interval selection belongs to the previous visual form.  Keeping it
        # after a form switch leaves stale shading and an orphan statistics
        # panel, so clear it before replacing the track/header widget tree.
        self._clear_interval_analysis()

        # A form replaces the whole track/header widget tree.  The active pencil
        # must be ended only after the candidate model is known to be valid, and
        # before any existing Qt object is disposed.
        self._deactivate_curve_pencil_for_layout_change("form-apply")
        snapshot = rollback_snapshot or self._capture_tablet_form_snapshot()
        assert snapshot is not None

        def render_candidate(layout: TabletLayout) -> None:
            log_event(
                "forms.apply.render_started",
                tracks=len(layout.tracks),
                form_id=getattr(form, "form_id", ""),
            )
            self.tablet_view.set_layout_and_dataset(layout, dataset, preserve_current_range=True)
            log_event(
                "forms.apply.render_finished",
                tracks=len(layout.tracks),
                form_id=getattr(form, "form_id", ""),
            )

        def commit_candidate(layout: TabletLayout) -> None:
            self.tablet_controller.install_layout(layout, mark_dirty=mark_dirty)
            self._refresh_annotation_layer()
            self._show_workspace(self.tablet_view)

        try:
            self._form_layout_transaction_active = True
            apply_reversibly(
                candidate=result.layout,
                snapshot=snapshot,
                render_candidate=render_candidate,
                commit_candidate=commit_candidate,
                restore_snapshot=self._restore_tablet_form_snapshot,
            )
        except ReversibleApplyError as exc:
            log_exception(
                "forms.apply.failed",
                exc.operation_error,
                form_id=getattr(form, "form_id", ""),
                form_name=getattr(form, "name", ""),
                rollback_failed=exc.rollback_error is not None,
            )
            if exc.rollback_error is not None:
                log_exception(
                    "forms.apply.rollback_failed",
                    exc.rollback_error,
                    form_id=getattr(form, "form_id", ""),
                )
            message = self._t("forms.apply_failed_restored", error=str(exc.operation_error))
            if exc.rollback_error is not None:
                message += "\n" + self._t("forms.rollback_failed", error=str(exc.rollback_error))
            if notify:
                QMessageBox.warning(self, self._t("forms.title"), message)
            else:
                self.statusBar().showMessage(message, 7000)
            self._log(message)
            return False
        finally:
            self._form_layout_transaction_active = False

        self._selected_track_id = None
        self._refresh_tree()
        self._update_title()
        missing_names = ", ".join(item.canonical_parameter_id for item in result.missing)
        message = self._t(
            "forms.applied_status",
            name=form.name,
            resolved=result.resolved_count,
            total=len(result.resolutions),
        )
        if missing_names:
            message += " " + self._t("forms.missing_status", names=missing_names)
        if notify:
            self.statusBar().showMessage(message)
            self._log(message)
        width_audit = audit_form_width(track.width for track in result.layout.visible_tracks())
        log_event(
            "forms.apply.completed",
            form_id=getattr(form, "form_id", ""),
            form_name=getattr(form, "name", ""),
            tracks=len(result.layout.tracks),
            missing=len(result.missing),
            mark_dirty=mark_dirty,
            form_width_px=width_audit.total_width_px,
            a4_portrait_percent=f"{width_audit.portrait_scale_percent:.1f}",
            a4_landscape_percent=f"{width_audit.landscape_scale_percent:.1f}",
            a4_width_level=width_audit.level.value,
        )
        return True

    def build_default_tablet(self) -> None:
        dataset = self.session.current_dataset
        if dataset is None:
            QMessageBox.information(self, self._t("tablet.title"), self._t("tablet.open_first"))
            return

        layout = self.tablet_controller.build_default_layout()
        self.tablet_view.set_layout_and_dataset(layout, dataset)
        self._refresh_annotation_layer()
        self._refresh_tree()
        self._update_title()
        self._log(self._t("tablet.default_built", count=len(layout.tracks)))

    def _sync_tablet_workspace_focus(self, *_args: object) -> None:
        """Restore normal navigation immediately when leaving the tablet."""
        available = (
            self.central_stack.currentWidget() is self.tabs
            and self.tabs.currentWidget() is self.tablet_view
        )
        action = self.tablet_workspace_focus_action
        if not available and action.isChecked():
            action.setChecked(False)
        action.setEnabled(available)

    def _set_tablet_workspace_focus(self, enabled: bool) -> None:
        """Collapse only redundant workspace chrome; preserve edit operations."""
        self.main_toolbar.setVisible(not enabled)
        self.tabs.tabBar().setVisible(not enabled)
        # Keep menus, side-panel access, status, and the actual F4 editing row.
        # Do not toggle form editing or discard the user's pending pencil points.
        self.toolbar_host.setVisible(not enabled or self.tablet_edit_mode_action.isChecked())
        self.tablet_view.set_workspace_focus_active(enabled)
        self._schedule_toolbar_adaptation()

    def _set_tablet_edit_mode(self, enabled: bool) -> None:
        """Show or hide form-structure tools without affecting data navigation."""

        enabled = bool(enabled)
        self.form_edit_toolbar.setVisible(enabled)
        self.toolbar_host.setVisible(
            enabled or not self.tablet_workspace_focus_action.isChecked()
        )
        self.tablet_view.set_form_edit_mode(enabled)
        self.save_user_form_action.setEnabled(enabled)
        self.add_curve_track_action.setEnabled(enabled)
        self.edit_selected_track_action.setEnabled(enabled)
        self.move_left_action.setEnabled(enabled)
        self.move_right_action.setEnabled(enabled)
        self.remove_track_action.setEnabled(enabled)
        self.annotation_callout_action.setEnabled(enabled)
        self.annotation_comment_action.setEnabled(enabled)
        self.annotation_image_action.setEnabled(enabled)
        self.annotation_symbol_action.setEnabled(enabled)
        if not enabled:
            self.tablet_view.set_annotation_tool(None)
        selected_enabled = enabled and self._selected_annotation_id is not None
        self.annotation_edit_selected_action.setEnabled(selected_enabled)
        self.annotation_delete_selected_action.setEnabled(selected_enabled)
        if not enabled:
            self._selected_annotation_id = None
        self.statusBar().showMessage(
            self._t("ui.form_edit_enabled") if enabled else self._t("ui.form_edit_disabled")
        )
        self._schedule_toolbar_adaptation()

    def save_current_tablet_as_user_form(self) -> None:
        layout = self.session.current_tablet_layout
        dataset = self.session.current_dataset
        if layout is None or dataset is None:
            QMessageBox.information(self, self._t("forms.title"), self._t("tablet.build_first"))
            return
        index = (
            dataset.indexes.get(layout.vertical_index_id)
            if layout.vertical_index_id is not None
            else dataset.active_index
        )
        axis_word = self._t(
            "ui.axis_time"
            if index is not None and index.role is IndexRole.TIME
            else "ui.axis_depth"
        )
        suggested = f"{dataset.name} — {axis_word}"
        catalog = complete_form_catalog(self.form_repository, dataset, str(self.language))
        dialog = FormCreateDialog(
            catalog,
            self,
            language=str(self.language),
            mode="save",
            initial_name=suggested,
            initial_axis_kind=(
                FormAxisKind.TIME
                if index is not None and index.role is IndexRole.TIME
                else FormAxisKind.DEPTH
            ),
            axis_editable=False,
        )
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        normalized = dialog.form_name
        existing = dialog.existing_form
        try:
            form = form_from_tablet_layout(
                layout,
                dataset,
                normalized,
                description=self._t("ui.saved_from_tablet_description"),
                language=self.language,
            )
            form.authored_language = dialog.authored_language
            if existing is not None:
                form.form_id = existing.form_id
                form.family_id = existing.family_id
                form.authored_language = dialog.authored_language or existing.authored_language
                form.preferred_page_orientation = existing.preferred_page_orientation
                form.style_id = existing.style_id
                form.print_header_template_id = existing.print_header_template_id
                form.print_header_template_ids = dict(existing.print_header_template_ids)
                if form.authored_language != existing.authored_language:
                    if not confirm_compatible_header_links(
                        self, form, catalog_items(
                            self.session.project.masterlog_templates,
                            self.language,
                            include_language_variants=True,
                        ),
                        language=self.language, title=self._t("ui.save_user_form"),
                    ):
                        return
                form.revision = existing.revision + 1
                form.validate()
            target = self.form_repository.save(form)
            self.depth_annotation_controller.rebind_current_scope(
                f"dataset:{dataset.dataset_id}:form:{form.form_id}"
            )
        except (OSError, RuntimeError, ValueError) as exc:
            QMessageBox.warning(self, self._t("ui.save_user_form"), str(exc))
            return
        self._refresh_annotation_layer()
        folder_name = self._t(
            "ui.user_time_forms" if form.axis_kind is FormAxisKind.TIME else "ui.user_depth_forms"
        )
        message = self._t(
            "ui.user_form_saved",
            name=form.name,
            folder=folder_name,
            path=str(target),
        )
        self.statusBar().showMessage(message)
        self._log(message)

    def save_tablet_preset(self) -> None:
        if self.session.current_tablet_layout is None:
            QMessageBox.information(self, self._t("tablet.title"), self._t("tablet.build_first"))
            return
        name, accepted = QInputDialog.getText(
            self, self._t("tablet.preset_save"), self._t("tablet.preset_name")
        )
        if not accepted:
            return
        try:
            self.tablet_controller.save_preset(name)
        except (RuntimeError, ValueError) as exc:
            QMessageBox.warning(self, self._t("tablet.title"), str(exc))
            return
        normalized = name.strip()
        self._update_title()
        self._log(self._t("tablet.preset_saved", name=normalized))

    def apply_tablet_preset(self) -> None:
        name = self._select_tablet_preset(self._t("tablet.preset_apply"))
        if name is None:
            return
        try:
            layout = self.tablet_controller.apply_preset(name)
        except (KeyError, RuntimeError) as exc:
            QMessageBox.warning(self, self._t("tablet.title"), str(exc))
            return
        self._selected_track_id = None
        self.tablet_view.set_layout_and_dataset(
            layout,
            self.session.current_dataset,
        )
        self._refresh_tree()
        self._update_title()
        self._log(self._t("tablet.preset_applied", name=name))

    def delete_tablet_preset(self) -> None:
        name = self._select_tablet_preset(self._t("tablet.preset_delete"))
        if name is None:
            return
        try:
            self.tablet_controller.delete_preset(name)
        except KeyError as exc:
            QMessageBox.warning(self, self._t("tablet.title"), str(exc))
            return
        self._update_title()
        self._log(self._t("tablet.preset_deleted", name=name))

    def _select_tablet_preset(self, title: str) -> str | None:
        names = sorted(self.session.tablet_presets, key=str.casefold)
        if not names:
            QMessageBox.information(self, self._t("tablet.title"), self._t("tablet.preset_empty"))
            return None
        name, accepted = QInputDialog.getItem(
            self, title, self._t("tablet.preset_name"), names, 0, False
        )
        return name if accepted else None

    def add_track(self, kind: TrackKind) -> None:
        dataset = self.session.current_dataset
        if dataset is None:
            QMessageBox.information(self, self._t("tablet.title"), self._t("tablet.open_first"))
            return

        mnemonics = self._select_curve_mnemonics() if kind is TrackKind.CURVE else []
        if kind is TrackKind.CURVE and not mnemonics:
            return

        try:
            track = self.tablet_controller.add_track(kind, mnemonics)
        except (RuntimeError, ValueError) as exc:
            QMessageBox.warning(self, self._t("tablet.title"), str(exc))
            return
        self.tablet_view.refresh_view()
        self._refresh_tree()
        self._show_workspace(self.tablet_view)
        self._log(self._t("tablet.track_added", title=track.title))
        self._update_title()

    def change_selected_track_width(self) -> None:
        track = self._selected_track()
        if track is None:
            return
        width, accepted = QInputDialog.getInt(
            self,
            self._t("tablet.width_title"),
            self._t("tablet.width_prompt"),
            track.width,
            80,
            2000,
            10,
        )
        if accepted:
            self.tablet_controller.set_track_width(track.track_id, width)
            self._layout_changed(self._t("tablet.width_changed", title=track.title, width=width))

    def _change_track_width_from_drag(self, track_id: str, width: int) -> None:
        try:
            track = self.tablet_view.layout_model.track_by_id(track_id)
            self.tablet_controller.set_track_width(track_id, width)
            self.tablet_view.refresh_track(track_id, DirtyReason.STATIC)
        except (KeyError, ValueError) as exc:
            QMessageBox.warning(self, self._t("tablet.width_title"), str(exc))
            self.tablet_view.refresh_view()
            return
        self._schedule_presentation_refresh(
            PresentationRefreshIntent.PROJECT_TREE
            | PresentationRefreshIntent.WINDOW_TITLE
        )
        self._log(self._t("tablet.width_changed", title=track.title, width=width))

    def _track_order_changed_from_drag(self, track_id: str, target_index: int) -> None:
        try:
            track = self.tablet_view.layout_model.track_by_id(track_id)
            self.tablet_controller.move_track_to_index(track_id, target_index)
        except (KeyError, ValueError):
            return
        self._schedule_presentation_refresh(
            PresentationRefreshIntent.PROJECT_TREE
            | PresentationRefreshIntent.WINDOW_TITLE
        )
        self._log(self._t("tablet.track_moved", title=track.title))

    def move_selected_track(self, offset: int) -> None:
        track = self._selected_track()
        if track is None:
            return
        if self.tablet_controller.move_track(track.track_id, offset):
            self._layout_changed(self._t("tablet.track_moved", title=track.title))

    def set_selected_track_x_scale(self, scale: XScale) -> None:
        track = self._selected_track()
        if track is None:
            return
        try:
            self.tablet_controller.set_track_x_scale(track.track_id, scale)
        except ValueError as exc:
            QMessageBox.warning(self, self._t("tablet.scale_title"), str(exc))
            return
        scale_name = (
            self._t("inspector.logarithmic")
            if scale is XScale.LOGARITHMIC
            else self._t("inspector.linear")
        )
        self._layout_changed(self._t("tablet.scale_changed", title=track.title, scale=scale_name))

    def change_selected_track_x_range(self) -> None:
        track = self._selected_track()
        if track is None:
            return
        default_minimum = track.x_min if track.x_min is not None else 0.1
        default_maximum = track.x_max if track.x_max is not None else 100.0
        minimum, accepted = QInputDialog.getDouble(
            self,
            self._t("tablet.range_title"),
            self._t("tablet.minimum"),
            default_minimum,
            -1e300,
            1e300,
            6,
        )
        if not accepted:
            return
        maximum, accepted = QInputDialog.getDouble(
            self,
            self._t("tablet.range_title"),
            self._t("tablet.maximum"),
            default_maximum,
            -1e300,
            1e300,
            6,
        )
        if not accepted:
            return
        try:
            self.tablet_controller.set_track_x_range(track.track_id, minimum, maximum)
        except ValueError as exc:
            QMessageBox.warning(self, self._t("tablet.range_error_title"), str(exc))
            return
        self._layout_changed(
            self._t(
                "tablet.range_changed",
                title=track.title,
                minimum=f"{minimum:g}",
                maximum=f"{maximum:g}",
            )
        )

    def reset_selected_track_x_range(self) -> None:
        track = self._selected_track()
        if track is None:
            return
        self.tablet_controller.set_track_x_range(track.track_id, None, None)
        self._layout_changed(self._t("tablet.auto_range_set", title=track.title))

    def change_visible_depth_range(self) -> None:
        dataset = self.session.current_dataset
        if dataset is None:
            QMessageBox.information(self, self._t("tablet.title"), self._t("tablet.open_first"))
            return
        finite_depth = dataset.depth[np.isfinite(dataset.depth)]
        if finite_depth.size < 2:
            QMessageBox.information(self, self._t("tablet.title"), self._t("statistics.no_depth"))
            return
        current = self.tablet_view.visible_depth_range
        default_top = current[0] if current is not None else float(np.min(finite_depth))
        default_bottom = current[1] if current is not None else float(np.max(finite_depth))
        top, accepted = QInputDialog.getDouble(
            self,
            self._t("tablet.depth_range_title"),
            self._t("tablet.depth_top"),
            default_top,
            float(np.min(finite_depth)),
            float(np.max(finite_depth)),
            3,
        )
        if not accepted:
            return
        bottom, accepted = QInputDialog.getDouble(
            self,
            self._t("tablet.depth_range_title"),
            self._t("tablet.depth_bottom"),
            default_bottom,
            float(np.min(finite_depth)),
            float(np.max(finite_depth)),
            3,
        )
        if not accepted:
            return
        try:
            changed = self.tablet_controller.set_visible_depth(top, bottom)
        except ValueError as exc:
            QMessageBox.warning(self, self._t("tablet.depth_range_title"), str(exc))
            return
        self.tablet_view.set_visible_depth(top, bottom)
        if changed:
            self._update_title()
            self._log(
                self._t(
                    "tablet.depth_range_changed",
                    top=f"{top:g}",
                    bottom=f"{bottom:g}",
                )
            )

    def reset_visible_depth_range(self) -> None:
        if self.session.current_tablet_layout is None:
            QMessageBox.information(self, self._t("tablet.title"), self._t("tablet.build_first"))
            return
        if not self.tablet_controller.reset_visible_depth():
            return
        self.tablet_view.refresh_view()
        self._update_title()
        self._log(self._t("tablet.full_depth_restored"))

    def hide_selected_track(self) -> None:
        track = self._selected_track()
        if track is None:
            return
        self.tablet_controller.hide_track(track.track_id)
        self._selected_track_id = None
        self._layout_changed(self._t("tablet.track_hidden", title=track.title))

    def show_all_tracks(self) -> None:
        restored_count = self.tablet_controller.show_all_tracks()
        if restored_count == 0:
            self.statusBar().showMessage(self._t("tablet.no_hidden"))
            return
        self._layout_changed(self._t("tablet.hidden_shown", count=restored_count))

    def remove_selected_track(self) -> None:
        track = self._selected_track()
        if track is None:
            return
        self.tablet_controller.remove_track(track.track_id)
        self._selected_track_id = None
        self._layout_changed(self._t("tablet.track_removed", title=track.title))

    def _selected_track(self) -> TrackDefinition | None:
        if self._selected_track_id is None:
            QMessageBox.information(self, self._t("tablet.title"), self._t("tablet.select_track"))
            return None
        try:
            return self.tablet_view.layout_model.track_by_id(self._selected_track_id)
        except KeyError:
            self._selected_track_id = None
            return None

    def _layout_changed(self, message: str) -> None:
        self.tablet_view.refresh_view()
        self._refresh_tree()
        self._update_title()
        self._log(message)

    def _select_curve_mnemonics(self, *, preselected: tuple[str, ...] = ()) -> list[str]:
        dataset = self.session.current_dataset
        if dataset is None:
            return []
        dialog = QDialog(self)
        dialog.setWindowTitle(self._t("tablet.select_curves_title"))
        fit_window_to_screen(
            dialog,
            preferred=QSize(720, 640),
            minimum=QSize(520, 400),
        )
        layout = QVBoxLayout(dialog)
        layout.addWidget(QLabel(self._t("tablet.select_curves_prompt")))
        curve_list = QListWidget()
        # Check boxes are the source of truth. A normal click anywhere on a row
        # toggles it, so users do not need Ctrl and do not have to hit the tiny box.
        curve_list.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        curve_list.setAlternatingRowColors(True)
        # Keep both scrollbars available for a large LAS catalog (hundreds
        # of curves) and for long GIS captions. QListWidget owns the wheel,
        # keyboard and touchpad navigation; do not nest a QScrollArea.
        curve_list.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        curve_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        curve_list.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        curve_list.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        curve_list.setTextElideMode(Qt.TextElideMode.ElideNone)
        selected_set = set(preselected)
        curve_by_id = {curve.metadata.curve_id: curve for curve in dataset.curves.values()}

        def refresh_item(item: QListWidgetItem) -> None:
            curve_id = str(item.data(int(Qt.ItemDataRole.UserRole) + 1))
            curve = curve_by_id[curve_id]
            mnemonic = clean_mnemonic(curve.metadata.original_mnemonic)
            unit = clean_display_text(curve.metadata.unit)
            description = clean_display_text(curve.metadata.description)
            readable = localized_curve_name(
                mnemonic,
                description=description,
                unit=unit,
                language=self.language,
            )
            details = f"{readable}  [{mnemonic}]"
            if unit:
                details += f"  ·  {unit}"
            item.setText(details)
            item.setData(Qt.ItemDataRole.UserRole, mnemonic)
            item.setToolTip(
                "\n".join(
                    value
                    for value in (
                        readable,
                        f"{mnemonic}{f' [{unit}]' if unit else ''}",
                        description,
                    )
                    if value
                )
            )

        for curve in dataset.curves.values():
            mnemonic = clean_mnemonic(curve.metadata.original_mnemonic)
            item = QListWidgetItem()
            item.setData(int(Qt.ItemDataRole.UserRole) + 1, curve.metadata.curve_id)
            item.setFlags(
                item.flags() | Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled
            )
            item.setCheckState(
                Qt.CheckState.Checked if mnemonic in selected_set else Qt.CheckState.Unchecked
            )
            refresh_item(item)
            curve_list.addItem(item)

        pressed_state: dict[int, Qt.CheckState] = {}
        active_item: list[QListWidgetItem | None] = [None]

        rename_button = QPushButton(self._t("tablet.rename_curve"))
        rename_button.setEnabled(False)

        def remember_state(item: QListWidgetItem) -> None:
            active_item[0] = item
            rename_button.setEnabled(True)
            pressed_state[id(item)] = item.checkState()

        def toggle_full_row(item: QListWidgetItem) -> None:
            before = pressed_state.pop(id(item), item.checkState())
            # Qt already toggles the checkbox when its indicator was clicked.
            # When the text area was clicked, toggle it here as well.
            if item.checkState() == before:
                item.setCheckState(
                    Qt.CheckState.Unchecked
                    if before is Qt.CheckState.Checked
                    else Qt.CheckState.Checked
                )

        def rename_curve(item: QListWidgetItem | None = None) -> None:
            target = item or active_item[0]
            if target is None:
                return
            curve_id = str(target.data(int(Qt.ItemDataRole.UserRole) + 1))
            curve = curve_by_id[curve_id]
            mnemonic = clean_mnemonic(curve.metadata.original_mnemonic)
            unit = clean_display_text(curve.metadata.unit)
            description = clean_display_text(curve.metadata.description)
            current_name = localized_curve_name(
                mnemonic,
                description=description,
                unit=unit,
                language=self.language,
            )
            name, accepted = QInputDialog.getText(
                dialog,
                self._t("tablet.rename_curve_title"),
                self._t("tablet.rename_curve_prompt", mnemonic=mnemonic),
                text=(description or current_name),
            )
            name = clean_display_text(name)
            if not accepted or not name:
                return
            try:
                self.curve_metadata_controller.update(
                    curve_id,
                    mnemonic=mnemonic,
                    unit=unit,
                    description=name,
                )
            except (RuntimeError, ValueError) as exc:
                QMessageBox.warning(dialog, self._t("tablet.rename_curve_title"), str(exc))
                return
            refresh_item(target)
            self._refresh_tree()
            self._update_title()

        curve_list.itemPressed.connect(remember_state)
        curve_list.itemClicked.connect(toggle_full_row)
        # QListWidget.itemDoubleClicked sends only the clicked QListWidgetItem.
        curve_list.itemDoubleClicked.connect(rename_curve)
        rename_button.clicked.connect(lambda: rename_curve())
        layout.addWidget(curve_list)

        action_row = QHBoxLayout()
        action_row.addWidget(rename_button)
        action_row.addStretch(1)
        layout.addLayout(action_row)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText(self._t("common.ok"))
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(self._t("common.cancel"))
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return []
        result: list[str] = []
        for index in range(curve_list.count()):
            item = curve_list.item(index)
            if item is not None and item.checkState() is Qt.CheckState.Checked:
                result.append(str(item.data(Qt.ItemDataRole.UserRole)))
        return result

    def _select_gas_ratio_profile(self) -> GasRatioCalculationProfile | None:
        profiles = available_gas_ratio_profiles()
        if not profiles:
            raise RuntimeError(self._t("ratio.no_profiles"))
        if len(profiles) == 1:
            return profiles[0]

        labels = [
            f"{profile.display_name} ({profile.version})"
            for profile in profiles
        ]
        selected, accepted = QInputDialog.getItem(
            self,
            self._t("ratio.title"),
            self._t("ratio.profile_prompt"),
            labels,
            0,
            False,
        )
        if not accepted:
            return None
        return profiles[labels.index(selected)]

    def calculate_ratios(self) -> None:
        try:
            profile = self._select_gas_ratio_profile()
        except RuntimeError as exc:
            QMessageBox.warning(self, self._t("ratio.title"), str(exc))
            return
        if profile is None:
            return

        try:
            outcome = self.gas_ratio_project_controller.calculate_basic_ratios(profile)
        except ParameterResolutionError as exc:
            key = f"ratio.parameter_{exc.code}"
            error = self._t(key, **exc.values) if key in self.localizer.catalog else str(exc)
            QMessageBox.warning(self, self._t("ratio.title"), error)
            self._log(self._t("ratio.failed", error=error))
            return
        except (RuntimeError, KeyError, ValueError) as exc:
            QMessageBox.warning(self, self._t("ratio.title"), str(exc))
            self._log(self._t("ratio.failed", error=str(exc)))
            return

        self.curve_view.show_dataset(outcome.dataset, list(outcome.created_mnemonics))
        self.tablet_view.set_dataset(outcome.dataset)
        self._log(
            self._t("ratio.curves_updated", curves=", ".join(outcome.created_mnemonics))
        )
        self._refresh_tree()
        self._update_title()
        self.statusBar().showMessage(self._t("ratio.completed"))
        summary = gas_ratio_result_text(outcome.dataset, self.language)
        self._log(summary)
        QMessageBox.information(self, self._t("ratio.title"), summary)

    def _after_interpretation_calculation(
        self,
        result: InterpretationCalculationResult,
    ) -> None:
        dataset = self.session.current_dataset
        if dataset is None:
            return
        layout = self.session.current_tablet_layout
        if layout is None:
            layout = self.tablet_controller.build_default_layout()

        track_specs = (
            (
                "gas_ratio_pixler",
                "Gas Ratio / Pixler",
                TrackKind.CURVE,
            ),
            (
                "normalized_gas",
                "Normalized gas",
                TrackKind.CURVE,
            ),
            (
                "dexp",
                "DEXP / NCT",
                TrackKind.DEXP,
            ),
        )
        for group_name, title, kind in track_specs:
            mnemonics = list(result.track_curves.get(group_name, ()))
            if not mnemonics:
                continue
            track = next(
                (
                    item
                    for item in layout.tracks
                    if item.kind in {TrackKind.CURVE, TrackKind.GAS, TrackKind.DEXP}
                    and item.title.casefold() == title.casefold()
                ),
                None,
            )
            if track is not None:
                self.tablet_controller.replace_track_curves(track.track_id, mnemonics)
                continue
            # A user may have renamed a previously created track. If its curve
            # composition already intersects this method, keep that custom track
            # and avoid silently adding a duplicate.
            if any(
                item.kind in {TrackKind.CURVE, TrackKind.GAS, TrackKind.DEXP}
                and set(item.curve_mnemonics).intersection(mnemonics)
                for item in layout.tracks
            ):
                continue
            track = self.tablet_controller.add_track(kind, mnemonics)
            self.tablet_controller.rename_track(track.track_id, title)

        visible = list(
            dict.fromkeys(
                (
                    *result.track_curves.get("gas_ratio_pixler", ()),
                    *result.track_curves.get("normalized_gas", ()),
                    *result.track_curves.get("dexp", ()),
                )
            )
        )
        self.curve_view.show_dataset(dataset, visible or None)
        self.las_table_editor.set_dataset(dataset)
        self.tablet_view.refresh_interpretation_tracks(
            layout, dataset, tuple(dict.fromkeys((*visible, *result.changed))),
        )
        self._refresh_tree()
        self._update_title()
        changed = ", ".join(result.changed) or "—"
        self._log(f"Интерпретационные кривые рассчитаны: {changed}")
        self.statusBar().showMessage(f"Интерпретационные кривые созданы/обновлены: {changed}")

    def show_lithology_mapping_dialog(self) -> None:
        if self.session.current_dataset is None or self.session.current_well is None:
            QMessageBox.information(
                self, self._t("lithology_mapping.action"),
                self._t("lithology_mapping.select_dataset"),
            )
            return
        LithologyMappingDialog(self.session, self, language=self.language).exec()

    def show_gis_reference_dialog(self) -> None:
        dataset = self.session.current_dataset
        from geoworkbench.services.gis_input_inventory import exact_external_gis_curve_ids

        if dataset is None or (
            dataset.kind is not DatasetKind.GIS and not exact_external_gis_curve_ids(dataset)
        ):
            has_external_import = dataset is not None and any(
                key.startswith("EXTERNAL_LAS_IMPORT_") for key in dataset.parameters
            )
            message_key = (
                "petro_reference.external_unavailable" if has_external_import
                else "petro_reference.select_gis"
            )
            QMessageBox.information(
                self, self._t("petro_reference.action"), self._t(message_key),
            )
            return
        well = self.session.current_well
        dialog = GisReferenceDialog(
            dataset, self, language=self.language, allow_tablet_navigation=True,
        )
        try:
            accepted = dialog.exec() == QDialog.DialogCode.Accepted
            request = dialog.tablet_request if accepted else None
        finally:
            dialog.deleteLater()
        if request is not None:
            if self.session.current_well is not well:
                navigated = False
            elif isinstance(request, ArchieTabletSourceSeal):
                navigated = self._navigate_gis_archie(dataset, request)
            else:
                navigated = self._navigate_gis_profile(dataset, request)
            if not navigated:
                QMessageBox.information(
                    self, self._t("petro_reference.action"), self._t("petro_reference.profile_tablet_unavailable"),
                )

    def _navigate_gis_archie(self, dataset: Dataset, seal: ArchieTabletSourceSeal) -> bool:
        """Only an explicit current GIS seal can open a transient Archie track.

        Check project, well, dataset, layout and MD axis at the UI boundary.
        No LAS or persistent tablet track/curve is created.
        """
        view = self.tablet_view
        session = self.session
        well = session.current_well
        layout = session.current_tablet_layout
        if (
            well is None or session.current_dataset is not dataset
            or view._dataset is not dataset or layout is None
            or view.layout_model is not layout or view.vertical_index_id != seal.axis_id
            or not seal.is_current(dataset)
        ):
            return False
        bounds = view.visible_depth_range
        if bounds is None or not bounds[0] < bounds[1]:
            return False
        if not view.printable_vertical_range() or not view.printable_tracks():
            return False
        row = seal.profile.rows[seal.row_index]
        top, bottom = seal.profile.md_bounds
        if top == bottom:
            if bounds[0] <= row.md_m <= bounds[1]:
                top, bottom = bounds
            else:
                half_span = (bounds[1] - bounds[0]) / 2
                top, bottom = row.md_m - half_span, row.md_m + half_span
        top, bottom = view._normalize_depth_window(top, bottom)
        if not top < bottom or not seal.is_current(dataset):
            return False
        def context_valid() -> bool:
            return (
                self.session is session and session.current_well is well
                and session.current_dataset is dataset
                and session.current_tablet_layout is layout
                and view._dataset is dataset and view.layout_model is layout
                and view.vertical_index_id == seal.axis_id and seal.is_current(dataset)
            )
        if not context_valid():
            return False
        self._show_workspace(view)
        changed = self.tablet_controller.set_visible_depth(top, bottom)
        view.set_visible_depth(top, bottom)
        if not context_valid():
            return False
        self.cursor_line_action.setChecked(True)
        view.set_cursor_depth(row.md_m)
        if changed:
            self._update_title()
        return view.show_archie_profile(seal, context_valid)

    def _navigate_gis_profile(self, dataset: Dataset, request: GisProfileTabletRequest) -> bool:
        """Navigate only the same verified MD axis; no curve/layout track insertion."""
        view = self.tablet_view
        layout = self.session.current_tablet_layout
        profile = request.profile
        if isinstance(profile, GisVshProfile) and (
            not request.show_profile or profile.method_id != LINEAR_VSH_METHOD_ID
            or not profile.reviewer.strip() or not profile.applicability_reference.strip()
        ):
            return False
        if (
            self.session.current_dataset is not dataset or view._dataset is not dataset
            or layout is None or view.layout_model is not layout
            or view.vertical_index_id != profile.calibration.source.axis_id
            or not 0 <= request.row_index < len(profile.rows)
        ):
            return False
        row = profile.rows[request.row_index]
        try:
            validate_gis_reference_calibration(dataset, profile.calibration)
            depths = dataset.active_index.values
            if (
                not 0 <= row.sample_index < len(depths)
                or float(depths[row.sample_index]) != row.md_m
                or not profile.md_bounds[0] <= row.md_m <= profile.md_bounds[1]
            ):
                return False
        except (ValueError, TypeError, OverflowError):
            return False
        visible = view.visible_depth_range
        if visible is None or not view.printable_vertical_range() or not view.printable_tracks():
            return False
        top, bottom = profile.md_bounds
        if top == bottom:
            # A single row has no interval thickness. Keep the current scale,
            # moving it only when the selected MD is outside the viewport.
            if visible[0] <= row.md_m <= visible[1]:
                top, bottom = visible
            else:
                half_span = (visible[1] - visible[0]) / 2
                top, bottom = row.md_m - half_span, row.md_m + half_span
        top, bottom = view._normalize_depth_window(top, bottom)
        if not top < bottom:
            return False
        self._show_workspace(view)
        changed = self.tablet_controller.set_visible_depth(top, bottom)
        view.set_visible_depth(top, bottom)
        # This explicit command shows the same existing cursor used by the
        # tablet, including when the selected source value is missing.
        self.cursor_line_action.setChecked(True)
        view.set_cursor_depth(row.md_m)
        if changed:
            self._update_title()
        if request.show_profile:
            session = self.session
            well = session.current_well
            return view.show_gis_profile(
                profile,
                lambda: (self.session is session and session.current_well is well
                         and session.current_dataset is dataset
                         and session.current_tablet_layout is layout),
            )
        return True

    def show_formula_profiles(self) -> None:
        dataset = self.session.current_dataset
        if dataset is None:
            QMessageBox.information(
                self, self._t("formula.calculation"), self._t("formula.select_dataset")
            )
            return
        dialog = FormulaExecutionDialog(
            dataset,
            self.formula_registry,
            self.formula_execution_controller,
            self,
            language=self.language,
        )
        if dialog.exec() != QDialog.DialogCode.Accepted or dialog.execution_result is None:
            return
        result = dialog.execution_result
        passport = self.formula_registry.passport(result.profile_id)
        mapping = dialog.selected_mapping()
        gas_inputs = [
            mapping[name]
            for name in passport.required_inputs
            if passport.input_units[name] == "same concentration unit"
        ]
        visible_curves = list(dict.fromkeys([*gas_inputs, result.output_mnemonic]))
        self.curve_view.show_dataset(dataset, visible_curves)
        self.tablet_view.set_dataset(dataset)
        self._refresh_tree()
        self._update_title()
        self._log(f"Рассчитана кривая {result.output_mnemonic}: {result.profile_id}")
        self.statusBar().showMessage(f"Рассчитана кривая {result.output_mnemonic}")

    def show_lag_correction(self) -> None:
        dataset = self.session.current_dataset
        well = self.session.current_well
        if dataset is None or well is None:
            QMessageBox.information(
                self, self._t("lag_correction.action"), self._t("formula.select_dataset")
            )
            return
        try:
            selection = self.lag_correction_controller.prepare_dialog_selection()
        except LagCorrectionSourceDatasetMissingError:
            QMessageBox.warning(
                self,
                self._t("lag_correction.action"),
                self._t("lag_correction.source_missing"),
            )
            return
        dialog = LagCorrectionDialog(
            selection.dataset,
            self.lag_correction_controller,
            self,
            language=self.language,
        )
        dialog.exec()
        self.lag_correction_controller.restore_dialog_selection(selection)
        self._refresh_tree()
        self._show_current_dataset()
        self._update_title()

    def show_time_depth_mapping(self) -> None:
        dataset = self.session.current_dataset
        if dataset is None:
            QMessageBox.information(
                self, self._t("time_depth.action"), self._t("formula.select_dataset")
            )
            return
        TimeDepthMappingDialog(
            dataset,
            self.time_depth_mapping_controller,
            self,
            language=self.language,
        ).exec()
        self._update_title()

    def show_time_to_depth_conversion(self) -> None:
        dataset = self.session.current_dataset
        if dataset is None:
            QMessageBox.information(
                self, self._t("time_to_depth.action"), self._t("formula.select_dataset")
            )
            return
        has_depth = any(index.role is IndexRole.DEPTH for index in dataset.indexes.values())
        has_time = any(index.role is IndexRole.TIME for index in dataset.indexes.values())
        if not has_depth or not has_time:
            QMessageBox.warning(
                self,
                self._t("time_to_depth.action"),
                self._t("time_to_depth.requires_indexes"),
            )
            return
        dialog = TimeToDepthDialog(dataset, self, language=self.language)
        if dialog.exec() != QDialog.DialogCode.Accepted or dialog.plan is None:
            return
        try:
            result = self.time_to_depth_controller.create_copy(dialog.plan)
        except (RuntimeError, ValueError) as exc:
            QMessageBox.critical(self, self._t("time_to_depth.action"), str(exc))
            return
        self.undo_time_to_depth_action.setEnabled(True)
        self.redo_time_to_depth_action.setEnabled(False)
        self._refresh_tree()
        self._show_current_dataset()
        self._update_title()
        self._log(
            self._t(
                "time_to_depth.created_log",
                rows=len(result.dataset.depth),
                empty=result.empty_bin_count,
            )
        )
        self.statusBar().showMessage(
            self._t("time_to_depth.created", rows=len(result.dataset.depth))
        )

    def undo_time_to_depth_conversion(self) -> None:
        try:
            self.time_to_depth_controller.undo()
        except RuntimeError as exc:
            QMessageBox.warning(self, self._t("time_to_depth.action"), str(exc))
            return
        self.undo_time_to_depth_action.setEnabled(False)
        self.redo_time_to_depth_action.setEnabled(True)
        self._refresh_tree()
        self._show_current_dataset()
        self._update_title()

    def redo_time_to_depth_conversion(self) -> None:
        try:
            self.time_to_depth_controller.redo()
        except RuntimeError as exc:
            QMessageBox.warning(self, self._t("time_to_depth.action"), str(exc))
            return
        self.undo_time_to_depth_action.setEnabled(True)
        self.redo_time_to_depth_action.setEnabled(False)
        self._refresh_tree()
        self._show_current_dataset()
        self._update_title()

    def show_custom_formulas(self) -> None:
        dialog = CustomFormulaDialog(self.custom_formula_controller, self, language=self.language)
        dialog.exec()
        if not dialog.dataset_changed or self.session.current_dataset is None:
            return
        definition = next(
            (
                item
                for item in self.session.project.custom_formulas.values()
                if item.output_mnemonic == dialog.calculated_mnemonic
            ),
            None,
        )
        inputs = formula_inputs(definition.expression) if definition else ()
        self.curve_view.show_dataset(
            self.session.current_dataset,
            [*inputs, dialog.calculated_mnemonic]
            if dialog.calculated_mnemonic is not None
            else None,
        )
        self.tablet_view.set_dataset(self.session.current_dataset)
        self._refresh_tree()
        self._update_title()

    def _show_interval_analysis_from_gesture(self, payload: object) -> None:
        dataset = self.session.current_dataset
        if dataset is None or not isinstance(payload, dict):
            return
        raw_top = payload.get("top")
        raw_bottom = payload.get("bottom")
        if raw_top is None or raw_bottom is None:
            return
        try:
            top = float(raw_top)
            bottom = float(raw_bottom)
        except (TypeError, ValueError):
            return
        if not np.isfinite(top) or not np.isfinite(bottom) or top >= bottom:
            return
        axis_id = str(payload.get("axis_id") or dataset.active_index_id or "")
        index = dataset.indexes.get(axis_id)
        if index is None:
            return
        raw_axis = np.asarray(index.values)
        if np.issubdtype(raw_axis.dtype, np.datetime64):
            dates = raw_axis.astype("datetime64[ns]")
            axis_values = dates.astype(np.int64).astype(np.float64) / 1_000_000_000.0
            axis_values[np.isnat(dates)] = np.nan
        else:
            try:
                axis_values = raw_axis.astype(np.float64)
            except (TypeError, ValueError):
                return
        raw_mnemonics = payload.get("mnemonics", ())
        mnemonics = (
            tuple(str(value) for value in raw_mnemonics if isinstance(value, str) and value.strip())
            if isinstance(raw_mnemonics, (tuple, list))
            else ()
        )
        try:
            statistics = calculate_interval_statistics(
                dataset,
                top,
                bottom,
                mnemonics,
                axis_values=axis_values,
            )
        except ValueError as exc:
            QMessageBox.warning(self, self._t("statistics.title"), str(exc))
            return
        if not statistics:
            QMessageBox.information(
                self, self._t("statistics.title"), self._t("statistics.no_curves")
            )
            return

        display_names: dict[str, str] = {}
        curve_ids: list[str] = []
        for item in statistics:
            curve = dataset.curve_by_mnemonic(item.mnemonic)
            if curve is None:
                continue
            curve_ids.append(curve.metadata.curve_id)
            configured = ""
            for definition in self.tablet_view.layout_model.tracks:
                matching_mnemonic = next(
                    (
                        mnemonic
                        for mnemonic in definition.curve_mnemonics
                        if mnemonic.casefold() == item.mnemonic.casefold()
                    ),
                    None,
                )
                if matching_mnemonic is not None:
                    configured = definition.curve_display_settings(matching_mnemonic).display_name
                    break
            display_names[item.mnemonic] = localized_curve_name(
                curve.metadata.original_mnemonic,
                description=curve.metadata.description or "",
                unit=curve.metadata.unit or "",
                language=self.language,
                configured=configured,
            )
        if index.role is IndexRole.DEPTH and curve_ids:
            try:
                self.dataset_selection.select(dataset, top, bottom, tuple(curve_ids))
            except (KeyError, ValueError):
                pass
        axis_label = str(payload.get("axis_label") or index.mnemonic)
        unit = str(payload.get("axis_unit") or index.unit or "")
        is_datetime = bool(payload.get("axis_is_datetime"))
        if is_datetime:
            rendered_top = format_unix_seconds(top)
            rendered_bottom = format_unix_seconds(bottom)
        elif index.role is IndexRole.TIME:
            rendered_top = format_elapsed_time(top, unit)
            rendered_bottom = format_elapsed_time(bottom, unit)
        else:
            suffix = f" {unit}" if unit else ""
            rendered_top = f"{top:g}{suffix}"
            rendered_bottom = f"{bottom:g}{suffix}"
        interval_label = f"{axis_label}: {rendered_top} – {rendered_bottom}"
        self.interval_statistics_panel.set_report(
            dataset_name=dataset.name,
            interval_label=interval_label,
            statistics=statistics,
            display_names=display_names,
        )
        self.interval_statistics_dock.show_preserving_position()

    def _interval_statistics_export_display_names(
        self, language: AppLanguage
    ) -> dict[str, str]:
        # Localize only the export view: the UI table and numeric snapshot remain intact.
        display_names = self.interval_statistics_panel.display_names
        if language is self.language:
            return display_names
        dataset = self.session.current_dataset
        if dataset is None or dataset.name != self.interval_statistics_panel.dataset_name:
            return display_names
        for item in self.interval_statistics_panel.statistics:
            curve = dataset.curve_by_mnemonic(item.mnemonic)
            if curve is None:
                continue
            configured = ""
            for track in self.tablet_view.layout_model.tracks:
                matching_mnemonic = next(
                    (
                        mnemonic
                        for mnemonic in track.curve_mnemonics
                        if mnemonic.casefold() == item.mnemonic.casefold()
                    ),
                    None,
                )
                if matching_mnemonic is not None:
                    configured = track.curve_display_settings(matching_mnemonic).display_name
                    break
            display_names[item.mnemonic] = localized_curve_name(
                curve.metadata.original_mnemonic,
                description=curve.metadata.description or "",
                unit=curve.metadata.unit or "",
                language=language,
                configured=configured,
            )
        return display_names

    def _export_interval_statistics(self, export_format: str) -> None:
        statistics = self.interval_statistics_panel.statistics
        if not statistics:
            return
        is_excel = export_format == "xlsx"
        suffix = ".xlsx" if is_excel else ".csv"
        file_filter = "Excel (*.xlsx)" if is_excel else "CSV (*.csv)"
        safe_name = self.interval_statistics_panel.dataset_name or "dataset"
        filename, _ = QFileDialog.getSaveFileName(
            self,
            self._t("statistics.export_title"),
            str(Path.cwd() / f"{safe_name}_interval_statistics{suffix}"),
            file_filter,
        )
        if not filename:
            return
        target = Path(filename)
        if target.suffix.casefold() != suffix:
            target = target.with_suffix(suffix)
        overwrite = self._confirm_export_overwrite(target)
        if overwrite is None:
            return
        try:
            if is_excel:
                exported = export_interval_statistics_xlsx(
                    target,
                    statistics,
                    interval_label=self.interval_statistics_panel.interval_label,
                    dataset_name=self.interval_statistics_panel.dataset_name,
                    display_names=self._interval_statistics_export_display_names(
                        self.tabular_export_language
                    ),
                    language=self.tabular_export_language,
                )
            else:
                exported = export_interval_statistics_csv(
                    target,
                    statistics,
                    interval_label=self.interval_statistics_panel.interval_label,
                    dataset_name=self.interval_statistics_panel.dataset_name,
                    display_names=self._interval_statistics_export_display_names(
                        self.tabular_export_language
                    ),
                    language=self.tabular_export_language,
                )
        except OSError as exc:
            QMessageBox.critical(self, self._t("statistics.title"), str(exc))
            return
        self.statusBar().showMessage(self._t("statistics.export_success", name=exported.name), 5000)

    def _clear_interval_statistics_panel(self) -> None:
        self.interval_statistics_panel.clear_report()
        self.interval_statistics_dock.hide()

    def _clear_interval_analysis(self) -> None:
        self.tablet_view.clear_interval_analysis(emit_signal=False)
        self.dataset_selection.clear()
        self._clear_interval_statistics_panel()

    def show_interval_statistics(self) -> None:
        dataset = self.session.current_dataset
        if dataset is None:
            QMessageBox.information(
                self, self._t("statistics.title"), self._t("statistics.select_dataset")
            )
            return
        visible_range = self.tablet_view.visible_depth_range
        if visible_range is None:
            finite_depth = dataset.depth[np.isfinite(dataset.depth)]
            if finite_depth.size == 0:
                QMessageBox.warning(
                    self, self._t("statistics.title"), self._t("statistics.no_depth")
                )
                return
            depth_top, depth_bottom = float(np.min(finite_depth)), float(np.max(finite_depth))
        else:
            depth_top, depth_bottom = visible_range
        try:
            statistics = calculate_interval_statistics(dataset, depth_top, depth_bottom)
        except ValueError as exc:
            QMessageBox.warning(self, self._t("statistics.title"), str(exc))
            return
        if not statistics:
            QMessageBox.information(
                self, self._t("statistics.title"), self._t("statistics.no_curves")
            )
            return
        IntervalStatisticsDialog(
            depth_top, depth_bottom, statistics, self, language=self.language
        ).exec()

    def calculate_nct(self) -> None:
        dataset = self.session.current_dataset
        if dataset is None:
            QMessageBox.information(self, self._t("nct.title"), self._t("formula.select_dataset"))
            return
        if dataset.active_index.role is not IndexRole.DEPTH or dataset.active_index.index_type not in {
            IndexType.MD, IndexType.TVD, IndexType.TVDSS,
        }:
            QMessageBox.information(self, self._t("nct.title"), self._t("geomechanics.depth_only"))
            return
        finite_depth = dataset.depth[np.isfinite(dataset.depth)]
        if finite_depth.size < 2:
            QMessageBox.information(self, self._t("nct.title"), self._t("statistics.no_depth"))
            return
        dialog = NctCalculationDialog(
            self.nct_calculation_controller,
            float(np.min(finite_depth)),
            float(np.max(finite_depth)),
            self,
            language=self.language,
        )
        if dialog.exec() != QDialog.DialogCode.Accepted or dialog.calculation_result is None:
            return
        result = dialog.calculation_result
        source = dialog.source_input.currentData() or "DEXPC"
        self.curve_view.show_dataset(dataset, [source, "NCT", "DEXPC_NCT"])
        self.tablet_view.set_dataset(dataset)
        self._refresh_tree()
        self._update_title()
        self.statusBar().showMessage(
            self._t(
                "nct.completed_qc", points=result.calibration_points,
                excluded=result.excluded_points, extrapolated=result.extrapolated_points,
            )
        )

    def show_directional_survey(self) -> None:
        dataset = self.session.current_dataset
        title = self._t("directional_survey.title")
        if dataset is None:
            QMessageBox.information(self, title, self._t("directional_survey.select_dataset"))
            return
        if dataset.active_index.role is not IndexRole.DEPTH or dataset.active_index.index_type is not IndexType.MD:
            QMessageBox.information(self, title, self._t("directional_survey.survey_md_only"))
            return
        dialog = DirectionalSurveyDialog(
            GeomechanicsController(self.session, dataset), self, language=self.language,
        )
        try:
            if dialog.exec() != QDialog.DialogCode.Accepted or dialog.result_profile is None:
                return
            result = dialog.result_profile
        finally:
            dialog.deleteLater()
        self.curve_view.show_dataset(dataset, list(result.mnemonics))
        self.tablet_view.set_dataset(dataset)
        self._show_workspace(self.curve_view)
        self._refresh_tree()
        self._update_title()
        self.statusBar().showMessage(self._t(
            "directional_survey.completed", count=result.valid_samples, total=result.total_samples,
        ))

    def show_geomechanics_dialog(self) -> None:
        dataset = self.session.current_dataset
        title = self._t("geomechanics.title")
        if dataset is None:
            QMessageBox.information(self, title, self._t("formula.select_dataset"))
            return
        if dataset.active_index.role is not IndexRole.DEPTH:
            QMessageBox.information(self, title, self._t("geomechanics.depth_only"))
            return
        dialog = GeomechanicsDialog(GeomechanicsController(self.session, dataset), self, language=self.language)
        try:
            if dialog.exec() != QDialog.DialogCode.Accepted or dialog.result_profile is None:
                return
            result = dialog.result_profile
            append_track = dialog.add_to_tablet.isChecked()
        finally:
            dialog.deleteLater()
        self.curve_view.show_dataset(dataset, list(result.mnemonics))
        self.tablet_view.set_dataset(dataset)
        if append_track:
            self._add_curves_from_browser(list(result.mnemonics))
        else:
            self._show_workspace(self.curve_view)
        self._refresh_tree()
        self._update_title()
        self.statusBar().showMessage(self._t(
            "geomechanics.completed", count=result.valid_samples, total=result.total_samples,
        ))

    def show_geomechanics_pilot(self) -> None:
        well = self.session.current_well
        if well is None:
            QMessageBox.information(
                self, self._t("geomechanics_pilot.title"), self._t("geomechanics_pilot.select_well"),
            )
            return
        dialog = GeomechanicsPilotDialog(well, self.session.current_dataset, self, language=self.language)
        try:
            dialog.exec()
        finally:
            dialog.deleteLater()

    def show_interwell_pressure(self) -> None:
        well = self.session.current_well
        dialog = InterwellPressureDialog(
            self,
            language=self.language,
            well_names=tuple(item.name for item in self.session.project.wells.values()),
            reference_name=well.name if well else "",
        )
        try:
            dialog.exec()
        finally:
            dialog.deleteLater()

    def show_integrity_test_journal(self) -> None:
        well = self.session.current_well
        if well is None:
            QMessageBox.information(
                self, self._t("integrity_tests.title"), self._t("integrity_tests.select_well"),
            )
            return
        dialog = IntegrityTestJournalDialog(
            IntegrityTestJournal(self.session, well), self, language=self.language,
        )
        try:
            dialog.exec()
        finally:
            dialog.deleteLater()
        self._update_title()

    def show_depth_annotations(self) -> None:
        if self.session.current_well is None:
            QMessageBox.information(
                self, self._t("annotations.title"), self._t("annotations.select_well")
            )
            return
        self._open_annotation_dialog()

    def _open_annotation_dialog(
        self,
        *,
        initial_values: dict[str, object] | None = None,
        annotation_id: str | None = None,
    ) -> bool:
        """Open the annotation UI and never leave an F4 action silently dead.

        Qt signal callbacks can otherwise print a constructor exception only to
        the console.  The user then sees a toolbar button that appears to do
        nothing.  This UI boundary reports the failure visibly while preserving
        the project and source data.
        """

        try:
            dialog = DepthAnnotationsDialog(
                self.depth_annotation_controller,
                self,
                language=self.language,
                initial_values=initial_values,
                annotation_id=annotation_id,
            )
            dialog.annotations_changed.connect(self._refresh_annotation_layer)
            dialog.exec()
        except Exception as exc:  # UI boundary: show unexpected plugin/Qt failures.
            QMessageBox.critical(
                self,
                self._t("annotations.title"),
                self._t("annotations.open_failed", error=str(exc)),
            )
            return False
        self._refresh_annotation_layer()
        return True

    def _open_symbol_insertion_dialog(
        self,
        *,
        initial_values: dict[str, object] | None = None,
    ) -> bool:
        if self.session.current_well is None:
            return False
        try:
            dialog = SymbolInsertionDialog(
                self.depth_annotation_controller,
                self,
                language=self.language,
                initial_values=initial_values,
            )
            if dialog.exec() != QDialog.DialogCode.Accepted or dialog.selection is None:
                return False
            selection = dialog.selection
            image_asset = install_symbol_into_project(
                self.session,
                selection.symbol,
                transparent_background=selection.transparent_background,
                language=self.language.value,
            )
            annotation_values = cast(
                _SymbolAnnotationValues,
                selection.annotation_values(asset_ref=image_asset.asset_id),
            )
            record = self.depth_annotation_controller.add_annotation(**annotation_values)
        except (KeyError, OSError, RuntimeError, TypeError, ValueError) as exc:
            QMessageBox.warning(self, self._t("symbol_insert.title"), str(exc))
            return False
        self._refresh_annotation_layer()
        self.tablet_view.select_annotation(record.annotation_id)
        self._annotation_selection_changed(record.annotation_id)
        self.statusBar().showMessage(self._t("symbol_insert.inserted_status"))
        return True

    def _refresh_annotation_layer(self) -> None:
        """Refresh annotations only, preserving the rendered tablet.

        Annotations intentionally do not live in the project/tree column. There
        is therefore no reason to rebuild the tree or every graph track after an
        annotation CRUD operation. The lightweight TabletView setters reuse the
        existing overlay helpers and selection.
        """

        well = self.session.current_well
        self.tablet_view.set_image_assets(self.session.image_assets)
        if well is None:
            visible_objects = []
        else:
            self.depth_annotation_controller.adopt_unscoped_annotations()
            visible_objects = self.depth_annotation_controller.canvas_objects_for_current_scope()
        self.tablet_view.set_canvas_objects(visible_objects)
        if self._selected_annotation_id is not None and all(
            item.object_id != self._selected_annotation_id for item in visible_objects
        ):
            self._selected_annotation_id = None
            self.tablet_view.select_annotation(None)
            self._annotation_selection_changed(None)
        self._update_title()

    def _toggle_annotation_tool(self, kind: AnnotationKind, checked: bool) -> None:
        if checked:
            actions = {
                AnnotationKind.CALLOUT: self.annotation_callout_action,
                AnnotationKind.COMMENT: self.annotation_comment_action,
                AnnotationKind.IMAGE: self.annotation_image_action,
            }
            for other_kind, action in actions.items():
                if other_kind is not kind and action.isChecked():
                    action.blockSignals(True)
                    action.setChecked(False)
                    action.blockSignals(False)
            self.tablet_view.set_annotation_tool(kind)
            self.statusBar().showMessage(self._t("annotations.tool_click_hint"))
        elif self.tablet_view.annotation_tool is kind:
            self.tablet_view.set_annotation_tool(None)

    def _sync_annotation_tool_actions(self, value: object) -> None:
        active = str(value) if value is not None else ""
        mapping = {
            AnnotationKind.CALLOUT.value: self.annotation_callout_action,
            AnnotationKind.COMMENT.value: self.annotation_comment_action,
            AnnotationKind.IMAGE.value: self.annotation_image_action,
        }
        for kind_value, action in mapping.items():
            should_check = kind_value == active
            if action.isChecked() != should_check:
                action.blockSignals(True)
                action.setChecked(should_check)
                action.blockSignals(False)

    def _create_annotation_at_view_center(self, kind: AnnotationKind) -> None:
        payload = self.tablet_view.annotation_request_at_view_center(
            kind,
            track_id=self._selected_track_id,
        )
        if payload is None:
            QMessageBox.information(
                self, self._t("annotations.title"), self._t("tablet.build_first")
            )
            return
        self._create_annotation_from_tablet(payload)

    def _create_annotation_from_tablet(self, payload: object) -> None:
        if self.session.current_well is None or not isinstance(payload, dict):
            return
        values = dict(payload)
        direct_create = bool(values.pop("direct_create", False))
        if str(values.get("kind", "")) == AnnotationKind.SYMBOL.value:
            self._open_symbol_insertion_dialog(initial_values=values)
            return
        if not direct_create:
            self._open_annotation_dialog(initial_values=values)
            return
        try:
            record = self.depth_annotation_controller.add_annotation(**values)
        except (KeyError, RuntimeError, TypeError, ValueError) as exc:
            QMessageBox.warning(self, self._t("annotations.title"), str(exc))
            return
        self._refresh_annotation_layer()
        self.tablet_view.select_annotation(record.annotation_id)
        self._annotation_selection_changed(record.annotation_id)
        self.statusBar().showMessage(self._t("annotations.direct_created_status"))

    def _edit_annotation_from_tablet(self, annotation_id: str) -> None:
        if self.session.current_well is None:
            return
        self._open_annotation_dialog(annotation_id=annotation_id)

    def _delete_annotation_from_tablet(self, annotation_id: str) -> None:
        answer = QMessageBox.question(
            self,
            self._t("annotations.title"),
            self._t("annotations.delete_confirm"),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            self.depth_annotation_controller.remove(annotation_id)
        except (KeyError, RuntimeError, ValueError) as exc:
            QMessageBox.warning(self, self._t("annotations.title"), str(exc))
            return
        if self._selected_annotation_id == annotation_id:
            self._selected_annotation_id = None
            self.tablet_view.select_annotation(None)
            self._annotation_selection_changed(None)
        self._refresh_annotation_layer()
        self.statusBar().showMessage(self._t("annotations.deleted_status"))

    def _duplicate_annotation_from_tablet(self, annotation_id: str) -> None:
        try:
            self.depth_annotation_controller.duplicate(annotation_id)
        except (KeyError, RuntimeError, ValueError) as exc:
            QMessageBox.warning(self, self._t("annotations.title"), str(exc))
            return
        self._refresh_annotation_layer()

    def _update_annotation_geometry_from_tablet(
        self,
        annotation_id: str,
        offset_x: float,
        offset_y: float,
        width: float,
        height: float,
    ) -> None:
        try:
            self.depth_annotation_controller.set_geometry(
                annotation_id,
                offset_x=offset_x,
                offset_y=offset_y,
                width=width,
                height=height,
            )
        except (KeyError, RuntimeError, ValueError) as exc:
            QMessageBox.warning(self, self._t("annotations.title"), str(exc))
            self._refresh_annotation_layer()
            return
        # The overlay already contains the final drag/resize geometry. Commit
        # one history entry and dirty marker on release, but do not rebuild the
        # tablet or replace the overlay item. This removes the release flash and
        # keeps selection/focus stable.
        self._update_title()

    def _annotation_selection_changed(self, annotation_id: object) -> None:
        selected = annotation_id if isinstance(annotation_id, str) else None
        self._selected_annotation_id = selected
        enabled = selected is not None and self.tablet_view.form_edit_mode
        self.annotation_edit_selected_action.setEnabled(enabled)
        self.annotation_delete_selected_action.setEnabled(enabled)
        if selected is not None:
            self.statusBar().showMessage(self._t("annotations.selected_status"))

    def _edit_selected_annotation(self) -> None:
        annotation_id = self._selected_annotation_id
        if annotation_id is None:
            QMessageBox.information(
                self,
                self._t("annotations.title"),
                self._t("annotations.select_existing"),
            )
            return
        self._edit_annotation_from_tablet(annotation_id)

    def _delete_selected_annotation(self) -> None:
        annotation_id = self._selected_annotation_id
        if annotation_id is None:
            QMessageBox.information(
                self,
                self._t("annotations.title"),
                self._t("annotations.select_existing"),
            )
            return
        self._delete_annotation_from_tablet(annotation_id)

    def _save_curve_value_annotation(self, payload: object) -> None:
        if not isinstance(payload, dict):
            return
        try:
            self.depth_annotation_controller.add_curve_value(
                track_id=str(payload["track_id"]),
                depth=float(payload["depth"]),
                axis_value=float(payload["axis_value"]),
                axis_id=str(payload["axis_id"]) if payload.get("axis_id") else None,
                mnemonic=str(payload["mnemonic"]),
                value=float(payload["value"]),
                unit=str(payload.get("unit", "")),
                x_fraction=float(payload.get("x_fraction", 0.5)),
                display_text=(
                    str(payload.get("display_value")) if payload.get("display_value") else None
                ),
            )
        except (KeyError, RuntimeError, TypeError, ValueError) as exc:
            QMessageBox.warning(self, self._t("annotations.title"), str(exc))
            return
        self._refresh_annotation_layer()
        self.statusBar().showMessage(self._t("annotations.value_saved"))

    def show_lithology_editor(self) -> None:
        if self.session.current_well is None:
            QMessageBox.information(
                self, self._t("lithology.title"), self._t("lithology.select_well")
            )
            return
        LithologyDialog(
            self.lithology_controller,
            self,
            catalog=self.lithotype_catalog_controller.available(),
            description_templates=self.description_template_controller.available(),
            language=self.language,
        ).exec()
        well = self.session.current_well
        self.tablet_view.set_lithology(
            well.lithology if well is not None else [],
            self.lithotype_catalog_controller.available(),
        )
        self._refresh_tree()
        self._update_title()

    def _create_lithology_interval_from_tablet(self, top_depth: float, bottom_depth: float) -> None:
        if self.session.current_well is None or self.session.current_dataset is None:
            QMessageBox.information(
                self, self._t("lithology.title"), self._t("lithology.select_well")
            )
            return
        catalog = self.lithotype_catalog_controller.available()
        if not catalog:
            QMessageBox.warning(
                self, self._t("lithology.title"), self._t("lithology.quick_no_catalog")
            )
            return
        dialog = LithologyIntervalDialog(
            top_depth,
            bottom_depth,
            catalog,
            language=self.language,
            parent=self,
        )
        while dialog.exec() == QDialog.DialogCode.Accepted:
            try:
                interval = self.lithology_controller.add(
                    dialog.top_depth,
                    dialog.bottom_depth,
                    dialog.lithotype_id,
                    description=dialog.description,
                    content_language=self.language.value,
                )
            except (RuntimeError, ValueError) as exc:
                QMessageBox.warning(self, self._t("lithology.title"), str(exc))
                continue
            well = self.session.current_well
            self.tablet_view.set_lithology(
                well.lithology if well is not None else [],
                catalog,
            )
            self._refresh_tree()
            self._update_title()
            self.statusBar().showMessage(
                self._t(
                    "lithology.quick_created",
                    top=f"{interval.top_depth:g}",
                    bottom=f"{interval.bottom_depth:g}",
                )
            )
            break

    def _edit_lithology_interval_from_tablet(self, interval_id: str) -> None:
        if self.session.current_well is None:
            return
        try:
            interval = self.lithology_controller.get(interval_id)
        except (KeyError, RuntimeError) as exc:
            QMessageBox.warning(self, self._t("lithology.title"), str(exc))
            return
        catalog = self.lithotype_catalog_controller.available()
        if not catalog:
            QMessageBox.warning(
                self, self._t("lithology.title"), self._t("lithology.quick_no_catalog")
            )
            return
        dialog = LithologyIntervalDialog(
            interval.top_depth,
            interval.bottom_depth,
            catalog,
            language=self.language,
            lithotype_id=interval.lithotype_id,
            description=localized_text(
                interval.description_i18n,
                self.language,
                legacy=interval.description,
            ),
            parent=self,
        )
        while dialog.exec() == QDialog.DialogCode.Accepted:
            if dialog.delete_requested:
                try:
                    deleted = self.lithology_controller.remove(interval_id)
                except (KeyError, RuntimeError, ValueError) as exc:
                    QMessageBox.warning(self, self._t("lithology.title"), str(exc))
                    continue
                well = self.session.current_well
                self.tablet_view.set_lithology(
                    well.lithology if well is not None else [],
                    catalog,
                )
                self._refresh_tree()
                self._update_title()
                self.statusBar().showMessage(
                    self._t(
                        "lithology.quick_deleted",
                        top=f"{deleted.top_depth:g}",
                        bottom=f"{deleted.bottom_depth:g}",
                    )
                )
                break
            try:
                updated = self.lithology_controller.update(
                    interval_id,
                    top_depth=dialog.top_depth,
                    bottom_depth=dialog.bottom_depth,
                    lithotype_id=dialog.lithotype_id,
                    description=dialog.description,
                    content_language=self.language.value,
                )
            except (KeyError, RuntimeError, ValueError) as exc:
                QMessageBox.warning(self, self._t("lithology.title"), str(exc))
                continue
            well = self.session.current_well
            self.tablet_view.set_lithology(
                well.lithology if well is not None else [],
                catalog,
            )
            self._refresh_tree()
            self._update_title()
            self.statusBar().showMessage(
                self._t(
                    "lithology.quick_updated",
                    top=f"{updated.top_depth:g}",
                    bottom=f"{updated.bottom_depth:g}",
                )
            )
            break

    def _create_cuttings_sample_from_tablet(self, top_depth: float, bottom_depth: float) -> None:
        """Fill a shared sample from a Shift+drag interval.

        The same object feeds cuttings, LBA, calcimetry and rich description
        tracks.  This prevents the four columns from drifting into unrelated
        intervals.
        """
        well = self.session.current_well
        if well is None:
            return
        matching_samples = [
            sample
            for sample in well.cuttings
            if (sample.top_depth, sample.bottom_depth) == (top_depth, bottom_depth)
        ]
        if len(matching_samples) == 1 and not matching_samples[0].components:
            self._edit_cuttings_sample_from_tablet(
                matching_samples[0].sample_id, allow_delete=False
            )
            return
        catalog = self.lithotype_catalog_controller.available()
        if not catalog:
            QMessageBox.warning(
                self, self._t("cuttings.create_title"), self._t("lithology.quick_no_catalog")
            )
            return
        dialog = UnifiedCuttingsSampleDialog(
            top_depth,
            bottom_depth,
            catalog,
            language=self.language,
            parent=self,
        )
        dialog.top_input.load_stored_value(top_depth)
        dialog.bottom_input.load_stored_value(bottom_depth)
        while dialog.exec() == QDialog.DialogCode.Accepted:
            try:
                created = self.cuttings_controller.create_full_sample(
                    dialog.top_depth,
                    dialog.bottom_depth,
                    dialog.components(),
                    **dialog.values(),
                    content_language=self.language.value,
                )
            except (RuntimeError, ValueError) as exc:
                message = cuttings_interval_error_message(exc, self._t)
                QMessageBox.warning(self, self._t("cuttings.create_title"), message)
                continue
            self._refresh_cuttings_after_edit()
            self.statusBar().showMessage(
                self._t(
                    "cuttings.created",
                    top=f"{created.top_depth:g}",
                    bottom=f"{created.bottom_depth:g}",
                )
            )
            break

    def _create_analysis_interval_from_tablet(
        self, top_depth: float, bottom_depth: float
    ) -> None:
        """Enter calcimetry/LBA for an interval independent of LAS cuttings."""
        if self.session.current_well is None:
            return
        try:
            sample = self.cuttings_controller.find_sample_for_analysis_selection(
                top_depth, bottom_depth
            )
        except AmbiguousCuttingsIntervalError:
            QMessageBox.warning(
                self, self._t("cuttings.create_title"), self._t("cuttings.ambiguous_interval")
            )
            return
        dialog = SampleAnalysisDialog(
            top_depth,
            bottom_depth,
            language=self.language,
            sample=sample,
            parent=self,
        )
        try:
            if sample is None:
                dialog.top_input.load_stored_value(top_depth)
                dialog.bottom_input.load_stored_value(bottom_depth)
            opened_interval = (dialog.top_depth, dialog.bottom_depth)
            while dialog.exec() == QDialog.DialogCode.Accepted:
                try:
                    saved = self.cuttings_controller.save_selected_analysis(
                        opened_interval,
                        (dialog.top_depth, dialog.bottom_depth),
                        sample_id=sample.sample_id if sample is not None else None,
                        **dialog.values(),
                        content_language=self.language.value,
                    )
                except (KeyError, RuntimeError, ValueError) as exc:
                    message = cuttings_interval_error_message(exc, self._t)
                    QMessageBox.warning(self, self._t("cuttings.create_title"), message)
                    continue
                self._refresh_cuttings_after_edit()
                self.statusBar().showMessage(
                    self._t(
                        "analysis.created",
                        top=f"{saved.top_depth:g}",
                        bottom=f"{saved.bottom_depth:g}",
                    )
                )
                break
        finally:
            dialog.deleteLater()

    def _edit_analysis_interval_from_tablet(self, sample_id: str) -> None:
        """Reopen saved calcimetry/LBA and persist corrections on the same sample."""

        if self.session.current_well is None:
            return
        try:
            sample = self.cuttings_controller.get(sample_id)
        except (KeyError, RuntimeError) as exc:
            QMessageBox.warning(self, self._t("analysis.edit_title"), str(exc))
            return

        dialog = SampleAnalysisDialog(
            sample.top_depth,
            sample.bottom_depth,
            language=self.language,
            sample=sample,
            parent=self,
        )
        try:
            while dialog.exec() == QDialog.DialogCode.Accepted:
                try:
                    updated = self.cuttings_controller.update_analysis(
                        sample_id,
                        top_depth=dialog.top_depth,
                        bottom_depth=dialog.bottom_depth,
                        **dialog.values(),
                        content_language=self.language.value,
                    )
                except (KeyError, RuntimeError, ValueError) as exc:
                    message = cuttings_interval_error_message(exc, self._t)
                    QMessageBox.warning(self, self._t("analysis.edit_title"), message)
                    continue
                self._refresh_cuttings_after_edit()
                self.statusBar().showMessage(
                    self._t(
                        "analysis.updated",
                        top=f"{updated.top_depth:g}",
                        bottom=f"{updated.bottom_depth:g}",
                    )
                )
                break
        finally:
            dialog.deleteLater()

    def _edit_cuttings_sample_from_tablet(
        self, sample_id: str, *, allow_delete: bool = True
    ) -> None:
        """Reopen and atomically edit one existing geological sample."""
        if self.session.current_well is None:
            return
        try:
            sample = self.cuttings_controller.get(sample_id)
        except (KeyError, RuntimeError) as exc:
            QMessageBox.warning(self, self._t("cuttings.edit_title"), str(exc))
            return
        catalog = self.lithotype_catalog_controller.available()
        if not catalog:
            QMessageBox.warning(
                self, self._t("cuttings.edit_title"), self._t("lithology.quick_no_catalog")
            )
            return
        dialog = UnifiedCuttingsSampleDialog(
            sample.top_depth,
            sample.bottom_depth,
            catalog,
            language=self.language,
            sample=sample,
            allow_delete=allow_delete,
            parent=self,
        )
        while dialog.exec() == QDialog.DialogCode.Accepted:
            try:
                if dialog.delete_requested:
                    deleted = self.cuttings_controller.remove(sample_id)
                    self._refresh_cuttings_after_edit()
                    self.statusBar().showMessage(
                        self._t(
                            "cuttings.deleted",
                            top=f"{deleted.top_depth:g}",
                            bottom=f"{deleted.bottom_depth:g}",
                        )
                    )
                    break
                updated = self.cuttings_controller.update_full_sample(
                    sample_id,
                    top_depth=dialog.top_depth,
                    bottom_depth=dialog.bottom_depth,
                    components=dialog.components(),
                    **dialog.values(),
                    content_language=self.language.value,
                )
            except (KeyError, RuntimeError, ValueError) as exc:
                message = cuttings_interval_error_message(exc, self._t)
                QMessageBox.warning(self, self._t("cuttings.edit_title"), message)
                continue
            self._refresh_cuttings_after_edit()
            self.statusBar().showMessage(
                self._t(
                    "cuttings.edit_updated",
                    top=f"{updated.top_depth:g}",
                    bottom=f"{updated.bottom_depth:g}",
                )
            )
            break

    def _create_rock_description_from_tablet(
        self, top_depth: float, bottom_depth: float
    ) -> None:
        """Create free text for a Shift+dragged Interpretation interval."""
        if self.session.current_well is None:
            return
        dialog = RockDescriptionDialog(
            top_depth,
            bottom_depth,
            language=self.language,
            parent=self,
        )
        dialog.top_input.load_stored_value(top_depth)
        dialog.bottom_input.load_stored_value(bottom_depth)
        opened_interval = (dialog.top_depth, dialog.bottom_depth)
        while dialog.exec() == QDialog.DialogCode.Accepted:
            try:
                top, bottom = dialog.top_depth, dialog.bottom_depth
                created = self.cuttings_controller.set_description(
                    top,
                    bottom,
                    dialog.description_html,
                    description_word_wrap=dialog.description_word_wrap,
                    language=self.language,
                    absolute_tolerance=0.0 if (top, bottom) != opened_interval else None,
                )
            except (RuntimeError, ValueError) as exc:
                message = cuttings_interval_error_message(exc, self._t)
                QMessageBox.warning(self, self._t("description.create_title"), message)
                continue
            self._refresh_cuttings_after_edit()
            self.statusBar().showMessage(
                self._t(
                    "description.created",
                    top=f"{created.top_depth:g}",
                    bottom=f"{created.bottom_depth:g}",
                )
            )
            break

    def _edit_rock_description_from_tablet(self, sample_id: str) -> None:
        """Edit description text or its exact interval without changing analyses."""
        if self.session.current_well is None:
            return
        try:
            sample = self.cuttings_controller.get(sample_id)
        except (KeyError, RuntimeError) as exc:
            QMessageBox.warning(self, self._t("description.edit_title"), str(exc))
            return
        dialog = RockDescriptionDialog(
            sample.top_depth,
            sample.bottom_depth,
            language=self.language,
            sample=sample,
            parent=self,
        )
        while dialog.exec() == QDialog.DialogCode.Accepted:
            try:
                if dialog.delete_requested:
                    deleted = self.cuttings_controller.delete_description(
                        sample_id, language=self.language
                    )
                    self._refresh_cuttings_after_edit()
                    self.statusBar().showMessage(
                        self._t(
                            "description.deleted",
                            top=f"{deleted.top_depth:g}",
                            bottom=f"{deleted.bottom_depth:g}",
                        )
                    )
                    break
                description_changed = dialog.description_changed
                updated = self.cuttings_controller.update_description(
                    sample_id,
                    top_depth=dialog.top_depth,
                    bottom_depth=dialog.bottom_depth,
                    description=dialog.description_html if description_changed else None,
                    description_word_wrap=dialog.description_word_wrap,
                    language=self.language,
                    preserve_description=not description_changed,
                )
            except (KeyError, RuntimeError, ValueError) as exc:
                message = cuttings_interval_error_message(exc, self._t)
                QMessageBox.warning(self, self._t("description.edit_title"), message)
                continue
            self._refresh_cuttings_after_edit()
            self.statusBar().showMessage(
                self._t(
                    "description.updated",
                    top=f"{updated.top_depth:g}",
                    bottom=f"{updated.bottom_depth:g}",
                )
            )
            break

    def _refresh_cuttings_after_edit(self) -> None:
        well = self.session.current_well
        self.tablet_view.set_cuttings(well.cuttings if well is not None else [])
        self._refresh_tree()
        self._update_title()

    def show_lithotype_catalog(self) -> None:
        LithotypeCatalogDialog(
            self.lithotype_catalog_controller, self, language=self.language
        ).exec()
        well = self.session.current_well
        self.tablet_view.set_lithology(
            well.lithology if well is not None else [],
            self.lithotype_catalog_controller.available(),
        )
        self.tablet_view.set_cuttings(well.cuttings if well is not None else [])
        self._update_title()

    def show_stratigraphy_editor(self) -> None:
        if self.session.current_well is None:
            QMessageBox.information(
                self, self._t("stratigraphy.title"), self._t("stratigraphy.select_well")
            )
            return
        StratigraphyDialog(
            self.stratigraphy_controller,
            self,
            language=self.language,
            catalog_controller=self.stratigraphy_catalog_controller,
        ).exec()
        well = self.session.current_well
        self.tablet_view.set_stratigraphy(well.stratigraphy if well is not None else [])
        self._refresh_tree()
        self._update_title()

    def show_stratigraphy_catalog(self) -> None:
        StratigraphyCatalogDialog(
            self.stratigraphy_catalog_controller, self, language=self.language
        ).exec()
        self._update_title()

    def toggle_stratigraphy_input_mode(self, enabled: bool) -> None:
        mode = GeologicalInputMode.STRATIGRAPHY if enabled else GeologicalInputMode.SELECT
        self.tablet_view.set_geological_input_mode(mode)
        if enabled:
            self._show_workspace(self.tablet_view)
            self.statusBar().showMessage(self._t("stratigraphy.mode_hint"))

    def _create_stratigraphy_interval_from_tablet(self, top: float, bottom: float) -> None:
        if self.session.current_well is None:
            return
        while True:
            dialog = StratigraphyIntervalDialog(
                top,
                bottom,
                self,
                language=self.language,
                catalog_controller=self.stratigraphy_catalog_controller,
            )
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return
            try:
                self.stratigraphy_controller.add(**dialog.values())
            except (RuntimeError, ValueError) as exc:
                QMessageBox.warning(self, self._t("stratigraphy.title"), str(exc))
                top, bottom = dialog.top_depth, dialog.bottom_depth
                continue
            self._refresh_stratigraphy_after_edit()
            return

    def _edit_stratigraphy_interval_from_tablet(self, interval_id: str) -> None:
        try:
            interval = self.stratigraphy_controller.get(interval_id)
        except (KeyError, RuntimeError) as exc:
            QMessageBox.warning(self, self._t("stratigraphy.title"), str(exc))
            return
        edit_top = interval.top_depth
        edit_bottom = interval.bottom_depth
        while True:
            dialog = StratigraphyIntervalDialog(
                edit_top,
                edit_bottom,
                self,
                language=self.language,
                catalog_controller=self.stratigraphy_catalog_controller,
            )
            dialog.rank_input.setCurrentText(interval.rank or "")
            dialog.code_input.setText(interval.code)
            for language_code, editor in dialog.name_inputs.items():
                editor.setText(
                    interval.name_i18n.get(
                        language_code,
                        interval.name or "" if language_code == "ru" else "",
                    )
                )
            dialog.color_input.setText(interval.color)
            for language_code, editor in dialog.description_inputs.items():
                editor.setText(
                    interval.description_i18n.get(
                        language_code,
                        interval.description or "" if language_code == "ru" else "",
                    )
                )
            dialog.set_text_presentation(interval.text_orientation, interval.text_position)
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return
            try:
                self.stratigraphy_controller.update(interval_id, **dialog.values())
            except (KeyError, RuntimeError, ValueError) as exc:
                QMessageBox.warning(self, self._t("stratigraphy.title"), str(exc))
                edit_top = dialog.top_depth
                edit_bottom = dialog.bottom_depth
                continue
            self._refresh_stratigraphy_after_edit()
            return

    def _refresh_stratigraphy_after_edit(self) -> None:
        well = self.session.current_well
        self.tablet_view.set_stratigraphy(well.stratigraphy if well is not None else [])
        self._refresh_tree()
        self._update_title()

    def set_interval_interaction_mode(self, mode: IntervalEditMode) -> None:
        if mode is not IntervalEditMode.SELECT and not self._ensure_interpretation_for_drawing():
            self.interval_select_action.setChecked(True)
            self.tablet_view.set_interval_edit_mode(IntervalEditMode.SELECT)
            return
        selected = self.interpretation_controller.selected_interval()
        if selected is not None:
            self.tablet_view.set_interval_creation_type(selected.interval_type)
        self.tablet_view.set_interval_edit_mode(mode)
        self._show_workspace(self.tablet_view)
        action_by_mode = {
            IntervalEditMode.SELECT: self.interval_select_action,
            IntervalEditMode.CREATE: self.interval_create_action,
            IntervalEditMode.RESIZE: self.interval_resize_action,
        }
        action_by_mode[mode].setChecked(True)
        self.statusBar().showMessage(self._t(f"interpretations.mode_{mode.value}_hint"))

    def _ensure_interpretation_for_drawing(self) -> bool:
        if self.session.current_well is None or self.session.current_dataset is None:
            QMessageBox.information(
                self,
                self._t("interpretations.title"),
                self._t("interpretations.drawing_requires_data"),
            )
            return False
        well = self.session.current_well
        if not well.interpretations:
            try:
                self.interpretation_controller.add_interpretation(
                    self._t("interpretations.default_name")
                )
            except (RuntimeError, ValueError) as exc:
                QMessageBox.warning(self, self._t("interpretations.title"), str(exc))
                return False
            self._after_interpretation_change()
        else:
            self.interpretation_controller.normalize_selection()
            self._after_interpretation_change()
        return True

    def _create_interval_from_tablet(
        self, interpretation_id: str, top_depth: float, bottom_depth: float, interval_type: str
    ) -> None:
        try:
            interpretation = self.interpretation_controller.select_interpretation(interpretation_id)
            interval_number = len(interpretation.intervals) + 1
            interval = self.interpretation_controller.add_interval(
                top_depth,
                bottom_depth,
                interval_type or self._t("interpretations.default_type"),
                self._t("interpretations.default_label", number=interval_number),
                color=self._interval_default_color(interval_number),
            )
        except (KeyError, RuntimeError, ValueError) as exc:
            QMessageBox.warning(self, self._t("interpretations.title"), str(exc))
            self._after_interpretation_change()
            return
        self._after_interpretation_change()
        self._select_interpretation_interval(interpretation_id, interval.interval_id)
        self._update_interpretation_history_actions()
        self.statusBar().showMessage(
            self._t(
                "interpretations.created_from_tablet",
                top=f"{interval.top_depth:g}",
                bottom=f"{interval.bottom_depth:g}",
            )
        )

    def _resize_interval_from_tablet(
        self,
        interpretation_id: str,
        interval_id: str,
        top_depth: float,
        bottom_depth: float,
    ) -> None:
        try:
            interval = self.interpretation_controller.select_interval(
                interpretation_id, interval_id
            )
            updated = self.interpretation_controller.update_interval(
                interval_id,
                top_depth=top_depth,
                bottom_depth=bottom_depth,
                interval_type=interval.interval_type,
                label=interval.label,
                color=interval.color,
                comment=interval.comment,
            )
        except (KeyError, RuntimeError, ValueError) as exc:
            QMessageBox.warning(self, self._t("interpretations.title"), str(exc))
            self._after_interpretation_change()
            return
        self._after_interpretation_change()
        self._select_interpretation_interval(interpretation_id, updated.interval_id)
        self._update_interpretation_history_actions()
        self.statusBar().showMessage(
            self._t(
                "interpretations.resized_from_tablet",
                top=f"{updated.top_depth:g}",
                bottom=f"{updated.bottom_depth:g}",
            )
        )

    @staticmethod
    def _interval_default_color(index: int) -> str:
        palette = ("#fde68a", "#bfdbfe", "#bbf7d0", "#fecaca", "#ddd6fe", "#fed7aa")
        return palette[(max(1, index) - 1) % len(palette)]

    def undo_interpretation_edit(self) -> None:
        if not self.interpretation_controller.can_undo:
            return
        try:
            description = self.interpretation_controller.undo()
        except (IndexError, RuntimeError) as exc:
            QMessageBox.warning(self, self._t("interpretations.title"), str(exc))
            return
        self._after_interpretation_change()
        self._update_interpretation_history_actions()
        self.statusBar().showMessage(self._t("interpretations.undo_done", description=description))

    def redo_interpretation_edit(self) -> None:
        if not self.interpretation_controller.can_redo:
            return
        try:
            description = self.interpretation_controller.redo()
        except (IndexError, RuntimeError) as exc:
            QMessageBox.warning(self, self._t("interpretations.title"), str(exc))
            return
        self._after_interpretation_change()
        self._update_interpretation_history_actions()
        self.statusBar().showMessage(self._t("interpretations.redo_done", description=description))

    def _update_interpretation_history_actions(self) -> None:
        if not hasattr(self, "undo_interpretation_action"):
            return
        self.undo_interpretation_action.setEnabled(self.interpretation_controller.can_undo)
        self.redo_interpretation_action.setEnabled(self.interpretation_controller.can_redo)

    def show_interpretation_intervals(self) -> None:
        if self.session.current_well is None:
            QMessageBox.information(
                self,
                self._t("interpretations.title"),
                self._t("interpretations.select_well"),
            )
            return
        dialog = InterpretationIntervalsDialog(
            self.interpretation_controller,
            self,
            language=self.language,
        )
        self._interpretation_dialog = dialog
        dialog.interpretation_selected.connect(self._select_interpretation_from_manager)
        dialog.interval_selected.connect(self._select_interpretation_interval)
        dialog.intervals_changed.connect(self._after_interpretation_change)
        selected_interpretation_id = self.interpretation_controller.selected_interpretation_id
        selected_interval_id = self.interpretation_controller.selected_interval_id
        if selected_interpretation_id and selected_interval_id:
            dialog.select_interval(selected_interpretation_id, selected_interval_id)
        elif selected_interpretation_id:
            dialog.select_interpretation(selected_interpretation_id)
        try:
            dialog.exec()
        finally:
            self._interpretation_dialog = None
        self._after_interpretation_change()

    def _select_interpretation_from_manager(self, interpretation_id: str) -> None:
        try:
            self.interpretation_controller.select_interpretation(interpretation_id)
        except (KeyError, RuntimeError):
            return
        self.tablet_view.set_selected_interpretation(interpretation_id)
        self.interpretation_properties.clear()
        self.interpretation_properties_dock.hide()

    def _select_interpretation_from_tablet(self, interpretation_id: str) -> None:
        self._select_interpretation_from_manager(interpretation_id)
        if self._interpretation_dialog is not None:
            self._interpretation_dialog.select_interpretation(interpretation_id)

    def _select_interpretation_interval(self, interpretation_id: str, interval_id: str) -> None:
        try:
            interval = self.interpretation_controller.select_interval(
                interpretation_id, interval_id
            )
            interpretation = self.interpretation_controller.current_interpretation()
        except (KeyError, RuntimeError):
            self._clear_interpretation_interval_selection()
            return
        self.tablet_view.set_selected_interval(interpretation_id, interval_id)
        self.interpretation_properties.show_interval(interpretation, interval)
        self.interpretation_properties_dock.show()
        self.interpretation_properties_dock.raise_()
        if self._interpretation_dialog is not None:
            self._interpretation_dialog.select_interval(interpretation_id, interval_id)

    def _clear_interpretation_interval_selection(self) -> None:
        self.interpretation_controller.selected_interval_id = None
        self.tablet_view.clear_interval_selection()
        self.interpretation_properties.clear()
        self.interpretation_properties_dock.hide()

    def _update_interval_from_properties(
        self, interpretation_id: str, interval_id: str, values: object
    ) -> None:
        if not isinstance(values, dict):
            return
        try:
            self.interpretation_controller.select_interpretation(interpretation_id)
            interval = self.interpretation_controller.update_interval(
                interval_id,
                top_depth=float(values["top_depth"]),
                bottom_depth=float(values["bottom_depth"]),
                interval_type=str(values["interval_type"]),
                label=str(values["label"]),
                color=str(values["color"]),
                comment=str(values["comment"]),
            )
        except (KeyError, RuntimeError, TypeError, ValueError) as exc:
            QMessageBox.warning(self, self._t("interpretations.title"), str(exc))
            return
        self._after_interpretation_change()
        self._select_interpretation_interval(interpretation_id, interval.interval_id)
        self.statusBar().showMessage(self._t("interpretations.properties_updated"))

    def _after_interpretation_change(self) -> None:
        well = self.session.current_well
        self.interpretation_controller.normalize_selection()
        layout = self.session.current_tablet_layout
        if (
            well is not None
            and well.interpretations
            and layout is not None
            and not any(track.kind is TrackKind.INTERPRETATION for track in layout.tracks)
        ):
            try:
                self.tablet_controller.add_track(TrackKind.INTERPRETATION)
            except (RuntimeError, ValueError):
                pass
        self.tablet_view.set_interpretations(
            list(well.interpretations.values()) if well is not None else [],
            self.interpretation_controller.selected_interpretation_id,
        )
        selected_interpretation_id = self.interpretation_controller.selected_interpretation_id
        selected_interval_id = self.interpretation_controller.selected_interval_id
        if selected_interpretation_id and selected_interval_id:
            self._select_interpretation_interval(selected_interpretation_id, selected_interval_id)
        else:
            self._clear_interpretation_interval_selection()
        self._refresh_tree()
        self._update_title()
        self._update_interpretation_history_actions()

    def show_sensor_catalog(self) -> None:
        dialog = SensorCatalogDialog(
            self.curve_browser.sensor_catalog,
            self,
            language=self.language,
            registry=self.mnemonic_registry,
        )
        dialog.catalog_changed.connect(self._apply_sensor_catalog)
        dialog.exec()

    def _apply_sensor_catalog(self, catalog: object) -> None:
        if not isinstance(catalog, SensorCatalog):
            return
        set_active_sensor_catalog(catalog)
        self.curve_browser.set_sensor_catalog(catalog)
        self.statusBar().showMessage(self._t("sensors.applied", count=len(catalog.sensors)))

    def show_description_templates(self) -> None:
        DescriptionTemplatesDialog(
            self.description_template_controller, self, language=self.language
        ).exec()
        self._refresh_tree()
        self._update_title()

    def create_ascending_depth_copy(self, *, save_as_las: bool = False) -> None:
        try:
            report = self.depth_axis_controller.analyze_current()
        except RuntimeError as exc:
            QMessageBox.information(self, self._t("depth.title"), str(exc))
            return
        if report.direction is not DepthDirection.DESCENDING:
            QMessageBox.information(
                self,
                self._t("depth.title"),
                self._t(
                    "depth.no_reversal",
                    direction=self._t(f"depth.direction.{report.direction.value}"),
                ),
            )
            return
        answer = QMessageBox.question(
            self,
            self._t("depth.confirm_title"),
            self._t("depth.confirm_message"),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
        )
        if answer is not QMessageBox.StandardButton.Yes:
            return
        if not self._resolve_pending_pencil():
            return
        try:
            result = self.depth_axis_controller.create_ascending_copy()
        except (RuntimeError, ValueError) as exc:
            QMessageBox.warning(self, self._t("depth.title"), str(exc))
            return
        self._show_current_dataset()
        self._refresh_tree()
        self._update_title()
        self._update_depth_axis_actions()
        self._log(self._t("depth.copy_created", name=result.name))
        if save_as_las:
            self._save_derived_dataset_copy(result, suffix="_ascending")

    def undo_ascending_depth_copy(self) -> None:
        answer = QMessageBox.question(
            self,
            self._t("depth.undo_title"),
            self._t("depth.undo_confirm"),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer is not QMessageBox.StandardButton.Yes:
            return
        try:
            self.depth_axis_controller.undo_ascending_copy()
        except RuntimeError as exc:
            QMessageBox.warning(self, self._t("depth.title"), str(exc))
            return
        self._after_depth_axis_history(self._t("depth.undone"))

    def redo_ascending_depth_copy(self) -> None:
        try:
            result = self.depth_axis_controller.redo_ascending_copy()
        except RuntimeError as exc:
            QMessageBox.warning(self, self._t("depth.title"), str(exc))
            return
        self._after_depth_axis_history(self._t("depth.redone", name=result.name))

    def create_resampled_depth_copy(self, *, save_as_las: bool = False) -> None:
        if not self._resolve_pending_pencil():
            return
        try:
            dialog = DepthResampleDialog(self.depth_axis_controller, self, language=self.language)
        except (RuntimeError, ValueError) as exc:
            QMessageBox.warning(self, self._t("resample.title"), str(exc))
            return
        if dialog.exec() != QDialog.DialogCode.Accepted or dialog.plan is None:
            return
        try:
            result = self.depth_axis_controller.create_resampled_copy(dialog.plan)
        except (RuntimeError, ValueError) as exc:
            QMessageBox.warning(self, self._t("resample.title"), str(exc))
            return
        self._show_current_dataset()
        self._refresh_tree()
        self._update_title()
        self._update_depth_axis_actions()
        self._log(self._t("resample.created", name=result.name))
        if save_as_las:
            self._save_derived_dataset_copy(result, suffix=f"_step_{dialog.plan.step:g}")

    def _save_derived_dataset_copy(self, dataset: object, *, suffix: str) -> None:
        current = self.session.current_dataset
        if current is None or current is not dataset:
            return
        initial = Path.cwd() / f"{current.name}{suffix}.las"
        filename, _ = QFileDialog.getSaveFileName(
            self,
            self._t("las_editor.choose_output_title"),
            str(initial),
            "LAS (*.las)",
        )
        if not filename:
            return
        try:
            exported = self._export_current_dataset_to_path(Path(filename))
        except (OSError, RuntimeError, LasExportError) as exc:
            QMessageBox.warning(self, self._t("las_editor.title"), str(exc))
            return
        self.statusBar().showMessage(self._t("las_editor.saved_copy", name=exported.name))

    def show_curve_transfer(self) -> None:
        if self.session.current_dataset is None:
            QMessageBox.information(self, self._t("transfer.title"), self._t("data.select_dataset"))
            return
        dialog = CurveTransferDialog(self.curve_transfer_controller, self, language=self.language)
        if (
            dialog.exec() != QDialog.DialogCode.Accepted
            or dialog.analysis is None
            or dialog.source_dataset_id is None
        ):
            return
        try:
            curves = self.curve_transfer_controller.apply(
                dialog.source_dataset_id,
                dialog.selected_curve_ids,
                dialog.analysis,
            )
        except (KeyError, RuntimeError, ValueError) as exc:
            QMessageBox.warning(self, self._t("transfer.title"), str(exc))
            return
        self._after_curve_transfer(
            self._t("transfer.completed", count=len(curves)),
            curves,
        )

    def show_external_las_insert(self) -> None:
        target = self.session.current_dataset
        if target is None:
            QMessageBox.information(
                self, self._t("external_las.title"), self._t("data.select_dataset")
            )
            return
        if not self._resolve_pending_pencil():
            return
        dialog = ExternalLasInsertDialog(
            self.external_las_insert_controller,
            self,
            language=self.language,
        )
        if (
            dialog.exec() != QDialog.DialogCode.Accepted
            or dialog.analysis is None
            or dialog.output_path is None
        ):
            return
        checkpoint = self.derived_dataset_controller.checkpoint()
        outcome = None
        try:
            outcome = self.external_las_insert_controller.create_copy(
                dialog.analysis,
                dialog.selections,
                name=dialog.output_path.stem,
                prepare=lambda operation: run_las_growth_analysis(
                    self, self._t("external_las.preparing"), operation,
                    activity="external_las.preparing",
                ),
            )
            exported = self._export_current_dataset_to_path(dialog.output_path, show_progress=True)
        except (KeyError, OSError, RuntimeError, ValueError, LasExportError) as exc:
            if outcome is not None:
                self.derived_dataset_controller.rollback_owned(checkpoint, outcome.dataset.dataset_id)
            QMessageBox.warning(self, self._t("external_las.title"), str(exc))
            return
        self._after_external_las_insert(
            self._t(
                "external_las.copy_completed",
                count=len(outcome.inserted_mnemonics),
                name=exported.name,
            ),
            outcome.inserted_mnemonics,
        )
        QMessageBox.information(
            self, self._t("external_las.title"),
            self._t("external_las.copy_completed", count=len(outcome.inserted_mnemonics),
                    name=str(exported)),
        )

    def undo_external_las_insert(self) -> None:
        try:
            outcome = self.external_las_insert_controller.undo()
        except RuntimeError as exc:
            QMessageBox.warning(self, self._t("external_las.title"), str(exc))
            return
        self._after_external_las_insert(self._t("external_las.undone"), outcome.inserted_mnemonics)

    def redo_external_las_insert(self) -> None:
        try:
            outcome = self.external_las_insert_controller.redo()
        except RuntimeError as exc:
            QMessageBox.warning(self, self._t("external_las.title"), str(exc))
            return
        self._after_external_las_insert(self._t("external_las.redone"), outcome.inserted_mnemonics)

    def _after_external_las_insert(self, message: str, mnemonics: tuple[str, ...]) -> None:
        dataset = self.session.current_dataset
        if dataset is not None:
            existing = [
                mnemonic
                for mnemonic in mnemonics
                if dataset.curve_by_mnemonic(mnemonic) is not None
            ]
            self.curve_view.show_dataset(dataset, existing or None)
            self.tablet_view.set_dataset(dataset)
            self.las_table_editor.set_dataset(dataset)
        self._refresh_tree()
        self._update_title()
        self._update_external_las_insert_actions()
        self._log(message)
        self.statusBar().showMessage(message)

    def _update_external_las_insert_actions(self) -> None:
        if hasattr(self, "undo_external_las_insert_action"):
            self.undo_external_las_insert_action.setEnabled(
                self.external_las_insert_controller.can_undo
            )
            self.redo_external_las_insert_action.setEnabled(
                self.external_las_insert_controller.can_redo
            )

    def show_dataset_merge(self) -> None:
        target = self.session.current_dataset
        if target is None:
            QMessageBox.information(self, self._t("merge.title"), self._t("data.select_dataset"))
            return
        if not self._resolve_pending_pencil():
            return
        dialog = DatasetMergeDialog(self.dataset_merge_controller, self, language=self.language)
        if (
            dialog.exec() != QDialog.DialogCode.Accepted
            or dialog.analysis is None
            or dialog.source_dataset_id is None
            or dialog.output_path is None
        ):
            return
        checkpoint = self.derived_dataset_controller.checkpoint()
        history_checkpoint = self.edit_history.checkpoint()
        try:
            self.dataset_merge_controller.create(
                dialog.source_dataset_id,
                dialog.analysis,
                overlap_policy=dialog.overlap_policy,
                name=dialog.output_path.stem,
            )
            exported = self._export_current_dataset_to_path(dialog.output_path)
        except (KeyError, RuntimeError, ValueError, OSError, LasExportError) as exc:
            self.derived_dataset_controller.rollback(checkpoint)
            self.edit_history.restore(history_checkpoint)
            QMessageBox.warning(self, self._t("merge.title"), str(exc))
            return
        self._after_dataset_merge(self._t("merge.copy_completed", name=exported.name))

    def undo_dataset_merge(self) -> None:
        try:
            self.dataset_merge_controller.undo()
        except RuntimeError as exc:
            QMessageBox.warning(self, self._t("merge.title"), str(exc))
            return
        self._after_dataset_merge(self._t("merge.undone"))

    def redo_dataset_merge(self) -> None:
        try:
            result = self.dataset_merge_controller.redo()
        except RuntimeError as exc:
            QMessageBox.warning(self, self._t("merge.title"), str(exc))
            return
        self._after_dataset_merge(self._t("merge.redone", name=result.name))

    def _after_dataset_merge(self, message: str) -> None:
        self._show_current_dataset()
        self._refresh_tree()
        self._update_title()
        self._update_merge_actions()
        self._log(message)

    def _update_merge_actions(self) -> None:
        if hasattr(self, "undo_merge_action"):
            self.undo_merge_action.setEnabled(self.dataset_merge_controller.can_undo)
            self.redo_merge_action.setEnabled(self.dataset_merge_controller.can_redo)

    def undo_curve_transfer(self) -> None:
        try:
            curves = self.curve_transfer_controller.undo()
        except RuntimeError as exc:
            QMessageBox.warning(self, self._t("transfer.title"), str(exc))
            return
        self._after_curve_transfer(self._t("transfer.undone"), curves)

    def redo_curve_transfer(self) -> None:
        try:
            curves = self.curve_transfer_controller.redo()
        except RuntimeError as exc:
            QMessageBox.warning(self, self._t("transfer.title"), str(exc))
            return
        self._after_curve_transfer(self._t("transfer.redone"), curves)

    def _after_curve_transfer(
        self,
        message: str,
        curves: tuple[CurveData, ...],
    ) -> None:
        dataset = self.session.current_dataset
        if dataset is not None:
            mnemonics = tuple(
                dict.fromkeys(
                    mnemonic
                    for curve in curves
                    for mnemonic in (
                        curve.metadata.original_mnemonic,
                        curve.metadata.canonical_mnemonic,
                    )
                    if mnemonic
                )
            )
            self.curve_view.show_dataset(dataset)
            self.las_table_editor.set_dataset(dataset)
            self.curve_browser.set_dataset(dataset)
            self.tablet_view.refresh_dataset_curves(dataset, mnemonics)
        self._refresh_tree()
        self._update_title()
        self._update_transfer_actions()
        self._log(message)

    def _update_transfer_actions(self) -> None:
        if hasattr(self, "undo_transfer_action"):
            self.undo_transfer_action.setEnabled(self.curve_transfer_controller.can_undo)
            self.redo_transfer_action.setEnabled(self.curve_transfer_controller.can_redo)

    def undo_depth_resample(self) -> None:
        answer = QMessageBox.question(
            self,
            self._t("resample.undo_title"),
            self._t("resample.undo_confirm"),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer is not QMessageBox.StandardButton.Yes:
            return
        try:
            self.depth_axis_controller.undo_resample()
        except RuntimeError as exc:
            QMessageBox.warning(self, self._t("resample.title"), str(exc))
            return
        self._after_resample_history(self._t("resample.undone"))

    def redo_depth_resample(self) -> None:
        try:
            result = self.depth_axis_controller.redo_resample()
        except RuntimeError as exc:
            QMessageBox.warning(self, self._t("resample.title"), str(exc))
            return
        self._after_resample_history(self._t("resample.redone", name=result.name))

    def _after_resample_history(self, message: str) -> None:
        self._show_current_dataset()
        self._refresh_tree()
        self._update_title()
        self._update_depth_axis_actions()
        self._log(message)

    def _after_depth_axis_history(self, message: str) -> None:
        self._show_current_dataset()
        self._refresh_tree()
        self._update_title()
        self._update_depth_axis_actions()
        self._log(message)

    def _update_depth_axis_actions(self) -> None:
        if hasattr(self, "undo_normalize_depth_action"):
            self.undo_normalize_depth_action.setEnabled(
                self.depth_axis_controller.can_undo_ascending_copy
            )
            self.redo_normalize_depth_action.setEnabled(
                self.depth_axis_controller.can_redo_ascending_copy
            )
        if hasattr(self, "undo_resample_action"):
            self.undo_resample_action.setEnabled(self.depth_axis_controller.can_undo_resample)
            self.redo_resample_action.setEnabled(self.depth_axis_controller.can_redo_resample)

    def show_lithology_legend(self) -> None:
        well = self.session.current_well
        intervals = well.lithology if well is not None else []
        entries = build_lithology_legend(
            intervals,
            self.lithotype_catalog_controller.available(),
            name_resolver=lambda item: item.localized_name(self.language.value),
            unknown_name=self._t("legend.unknown"),
        )
        LithologyLegendDialog(entries, self, language=self.language).exec()

    def _resolve_pending_pencil(self) -> bool:
        if not self.tablet_view.has_pending_curve_pencil_points:
            return True
        button = QMessageBox.StandardButton
        answer = QMessageBox.question(
            self, self._t("shell.curve_pencil"), self._t("tablet.pencil_before_save"),
            button.Yes | button.No | button.Cancel, button.Cancel,
        )
        if answer == button.No:
            return True
        if answer != button.Yes:
            return False
        if self.tablet_view.apply_pending_curve_pencil_points():
            return True
        QMessageBox.warning(self, self._t("shell.curve_pencil"), self._t("tablet.pencil_retry"))
        return False

    def save_project(self) -> Path | None:
        if not self._resolve_pending_pencil():
            return None
        try:
            target = self._automatic_project_target() if self.project_path is None else None
            if target is not None:
                target.parent.mkdir(parents=True, exist_ok=True)
            saved_path = self.project_controller.save_project(target)
        except ProjectChangedExternallyError as exc:
            log_exception("project.save.external_change", exc, project_path=self.project_path)
            QMessageBox.critical(
                self,
                self._t("shell.save_project"),
                self._t("project.external_change"),
            )
            return None
        except (OSError, RuntimeError, ValueError) as exc:
            log_exception("project.save.failed", exc, project_path=self.project_path)
            QMessageBox.critical(
                self,
                self._t("shell.save_project"),
                self._t("project.save_failed"),
            )
            return None
        self.tablet_view.clear_curve_pencil_unsaved()
        self._remember_document_bundle_execution(None)
        self._update_title()
        self._log(f"Проект сохранён: {saved_path}")
        self._show_project_recovery_warnings()
        return saved_path

    def save_project_as(self) -> Path | None:
        if not self._resolve_pending_pencil():
            return None
        filename, _ = QFileDialog.getSaveFileName(
            self,
            self._t("shell.save_project_as"),
            str(self.project_path or Path("project.geologpkg")),
            PROJECT_OPEN_FILTER,
        )
        if not filename:
            return None
        try:
            saved_path = self.project_controller.save_project(
                Path(filename),
                allow_existing_target=True,
            )
        except ProjectChangedExternallyError as exc:
            log_exception("project.save_as.external_change", exc, project_path=filename)
            QMessageBox.critical(
                self,
                self._t("shell.save_project_as"),
                self._t("project.external_change"),
            )
            return None
        except (OSError, RuntimeError, ValueError) as exc:
            log_exception("project.save_as.failed", exc, project_path=filename)
            QMessageBox.critical(
                self,
                self._t("shell.save_project_as"),
                self._t("project.save_failed"),
            )
            return None
        self.tablet_view.clear_curve_pencil_unsaved()
        self._remember_document_bundle_execution(None)
        self._update_title()
        self._log(f"Проект сохранён: {saved_path}")
        self._show_project_recovery_warnings()
        return saved_path

    def _show_project_recovery_warnings(self) -> None:
        result = self.project_controller.last_save_result
        warnings = tuple(getattr(result, "warnings", ()))
        if not warnings:
            return
        log_event(
            "project.save.recovery_warning",
            project_path=self.project_path,
            warning_count=len(warnings),
        )
        QMessageBox.warning(
            self,
            self._t("shell.save_project"),
            self._t("project.recovery_warning"),
        )

    def create_manual_backup(self) -> None:
        ManualBackupDialog(self.project_path, self, language=self.language).exec()

    def preview_manual_restore(self) -> None:
        ManualBackupRestorePreviewDialog(
            self, language=self.language
        ).exec()

    def restore_project_backup(self) -> None:
        source = self.project_path
        if source is None:
            QMessageBox.information(
                self,
                self._t("project.recovery_title"),
                self._t("project.recovery_open_first"),
            )
            return
        try:
            candidates = self.project_controller.recovery_candidates()
        except (OSError, RuntimeError, ValueError) as exc:
            log_exception("project.recovery.list_failed", exc, project_path=source)
            QMessageBox.critical(
                self,
                self._t("project.recovery_title"),
                self._t("project.recovery_failed"),
            )
            return
        if not candidates:
            QMessageBox.information(
                self,
                self._t("project.recovery_title"),
                self._t("project.recovery_empty"),
            )
            return
        labels = [
            self._t(
                "project.recovery_item",
                revision=record.save_revision,
                created=record.created_at,
                filename=record.backup_path.name,
            )
            for record in candidates
        ]
        selected, accepted = QInputDialog.getItem(
            self,
            self._t("project.recovery_title"),
            self._t("project.recovery_choose"),
            labels,
            0,
            False,
        )
        if not accepted:
            return
        record = candidates[labels.index(selected)]
        default_name = source.with_name(
            f"{source.stem}_recovered_r{record.save_revision}.geologpkg"
        )
        filename, _ = QFileDialog.getSaveFileName(
            self,
            self._t("project.recovery_target_title"),
            str(default_name),
            PROJECT_PACKAGE_FILTER,
        )
        if not filename:
            return
        target = self._daily_las_package_path(Path(filename))
        try:
            self.project_controller.restore_backup_as_copy(record, target)
        except (OSError, RuntimeError, ValueError) as exc:
            log_exception(
                "project.recovery.restore_failed",
                exc,
                project_path=source,
                target=target,
            )
            QMessageBox.critical(
                self,
                self._t("project.recovery_title"),
                self._t("project.recovery_failed"),
            )
            return
        QMessageBox.information(
            self,
            self._t("project.recovery_title"),
            self._t("project.recovery_done", path=target),
        )
        self._log(self._t("project.recovery_done", path=target))

    def _schedule_presentation_refresh(
        self,
        intents: PresentationRefreshIntent,
    ) -> None:
        if not self._presentation_refresh.request(intents):
            return
        if not self._presentation_refresh_timer.isActive():
            self._presentation_refresh_timer.start()

    def _flush_presentation_refresh(self) -> None:
        batch = self._presentation_refresh.consume()
        if batch.is_empty:
            return
        if batch.intents & PresentationRefreshIntent.PROJECT_TREE:
            self._refresh_tree()
        if batch.intents & PresentationRefreshIntent.WINDOW_TITLE:
            self._update_title()
        log_event(
            "ui.presentation_refresh.flushed",
            request_count=batch.request_count,
            project_tree=bool(
                batch.intents & PresentationRefreshIntent.PROJECT_TREE
            ),
            window_title=bool(
                batch.intents & PresentationRefreshIntent.WINDOW_TITLE
            ),
        )

    def _refresh_tree(self) -> None:
        self.tree.clear()
        root = QTreeWidgetItem([self.session.project.name])
        root.setData(0, Qt.ItemDataRole.UserRole, ("project", self.session.project.project_id))
        self.tree.addTopLevelItem(root)
        if self.session.project.description_templates:
            templates_item = QTreeWidgetItem(
                [
                    self._t(
                        "templates.tree",
                        count=len(self.session.project.description_templates),
                    )
                ]
            )
            templates_item.setData(0, Qt.ItemDataRole.UserRole, ("description_templates",))
            root.addChild(templates_item)
            for name in sorted(self.session.project.description_templates, key=str.casefold):
                templates_item.addChild(QTreeWidgetItem([name]))
        for well in self.session.project.wells.values():
            well_item = QTreeWidgetItem([well.name])
            well_item.setData(0, Qt.ItemDataRole.UserRole, ("well", well.well_id))
            root.addChild(well_item)
            for dataset in well.datasets.values():
                dataset_item = QTreeWidgetItem([f"{dataset.name} ({dataset.kind.value})"])
                dataset_item.setData(
                    0, Qt.ItemDataRole.UserRole, ("dataset", well.well_id, dataset.dataset_id)
                )
                well_item.addChild(dataset_item)
                for curve in dataset.curves.values():
                    curve_item = QTreeWidgetItem([curve.metadata.original_mnemonic])
                    curve_item.setData(
                        0,
                        Qt.ItemDataRole.UserRole,
                        ("curve", well.well_id, dataset.dataset_id, curve.metadata.curve_id),
                    )
                    dataset_item.addChild(curve_item)
                layout = self.session.tablet_layouts.get(dataset.dataset_id)
                if layout is not None and layout.tracks:
                    tracks_item = QTreeWidgetItem([f"Слои планшета ({len(layout.tracks)})"])
                    dataset_item.addChild(tracks_item)
                    for position, track in enumerate(layout.tracks, start=1):
                        state = "" if track.visible else " [скрыт]"
                        track_item = QTreeWidgetItem([f"{position}. {track.title}{state}"])
                        track_item.setData(
                            0,
                            Qt.ItemDataRole.UserRole,
                            ("track", well.well_id, dataset.dataset_id, track.track_id),
                        )
                        tracks_item.addChild(track_item)
            if well.lithology:
                lithology_item = QTreeWidgetItem(
                    [self._t("lithology.tree", count=len(well.lithology))]
                )
                lithology_item.setData(0, Qt.ItemDataRole.UserRole, ("lithology", well.well_id))
                well_item.addChild(lithology_item)
                for interval in well.lithology:
                    child = QTreeWidgetItem(
                        [
                            f"{interval.top_depth:g}–{interval.bottom_depth:g} м: "
                            f"{interval.lithotype_id}"
                        ]
                    )
                    child.setData(
                        0,
                        Qt.ItemDataRole.UserRole,
                        ("lithology_interval", well.well_id, interval.interval_id),
                    )
                    lithology_item.addChild(child)
            if well.interpretations:
                interpretations_item = QTreeWidgetItem(
                    [self._t("interpretations.tree", count=len(well.interpretations))]
                )
                interpretations_item.setData(
                    0, Qt.ItemDataRole.UserRole, ("interpretations", well.well_id)
                )
                well_item.addChild(interpretations_item)
                for interpretation in sorted(
                    well.interpretations.values(), key=lambda item: item.name.casefold()
                ):
                    child = QTreeWidgetItem(
                        [
                            self._t(
                                "interpretations.tree_item",
                                name=interpretation.name,
                                count=len(interpretation.intervals),
                            )
                        ]
                    )
                    child.setData(
                        0,
                        Qt.ItemDataRole.UserRole,
                        (
                            "interpretation",
                            well.well_id,
                            interpretation.interpretation_id,
                        ),
                    )
                    interpretations_item.addChild(child)
                    for interpretation_interval in sorted(
                        interpretation.intervals,
                        key=lambda item: (
                            item.top_depth,
                            item.bottom_depth,
                            item.label.casefold(),
                        ),
                    ):
                        interval_child = QTreeWidgetItem(
                            [
                                self._t(
                                    "interpretations.tree_interval",
                                    top=f"{interpretation_interval.top_depth:g}",
                                    bottom=f"{interpretation_interval.bottom_depth:g}",
                                    type=interpretation_interval.interval_type,
                                    label=interpretation_interval.label,
                                )
                            ]
                        )
                        interval_child.setData(
                            0,
                            Qt.ItemDataRole.UserRole,
                            (
                                "interpretation_interval",
                                well.well_id,
                                interpretation.interpretation_id,
                                interpretation_interval.interval_id,
                            ),
                        )
                        child.addChild(interval_child)
            if well.stratigraphy:
                stratigraphy_item = QTreeWidgetItem(
                    [self._t("stratigraphy.tree", count=len(well.stratigraphy))]
                )
                stratigraphy_item.setData(
                    0, Qt.ItemDataRole.UserRole, ("stratigraphy", well.well_id)
                )
                well_item.addChild(stratigraphy_item)
                for stratigraphy_interval in sorted(
                    well.stratigraphy,
                    key=lambda item: ((item.rank or "").casefold(), item.top_depth),
                ):
                    child = QTreeWidgetItem(
                        [
                            f"{stratigraphy_interval.top_depth:g}–"
                            f"{stratigraphy_interval.bottom_depth:g} м: "
                            f"{stratigraphy_interval.code}"
                        ]
                    )
                    child.setData(
                        0,
                        Qt.ItemDataRole.UserRole,
                        (
                            "stratigraphy_interval",
                            well.well_id,
                            stratigraphy_interval.interval_id,
                        ),
                    )
                    stratigraphy_item.addChild(child)
            # Annotations are managed by the dedicated F4 layer and the
            # “All…” manager. They are deliberately omitted from the project
            # navigation tree so dozens of comments do not clutter the settings
            # column.
        root.setExpanded(True)

    def _activate_tree_item(self, item: QTreeWidgetItem) -> None:
        payload = item.data(0, Qt.ItemDataRole.UserRole)
        self._workspace_commands.activate(payload)

    def _show_tablet_curve_in_inspector(self, track_id: str, mnemonic: str) -> None:
        dataset = self.session.current_dataset
        if dataset is None:
            return
        curve = dataset.curves.get(mnemonic)
        if curve is None:
            curve = next(
                (
                    item
                    for item in dataset.curves.values()
                    if item.metadata.original_mnemonic == mnemonic
                ),
                None,
            )
        if curve is None:
            self._show_track_in_inspector(track_id)
            return
        self._selected_track_id = track_id
        try:
            definition = self.tablet_view.layout_model.track_by_id(track_id)
            configured = definition.curve_display_settings(mnemonic).display_name
        except KeyError:
            configured = ""
        readable_name = localized_curve_name(
            curve.metadata.original_mnemonic,
            description=curve.metadata.description or "",
            unit=curve.metadata.unit or "",
            language=self.language,
            configured=configured,
        )
        self.inspector.setPlainText(
            f"{self._t('inspector.curve')}: {readable_name} [{curve.metadata.original_mnemonic}]\n"
            f"{self._t('inspector.unit')}: {curve.metadata.unit or self._t('common.unset')}\n"
            f"{self._t('inspector.description')}: "
            f"{curve.metadata.description or self._t('common.none')}\n"
            f"{self._t('inspector.version')}: {curve.version}\n"
            f"{self._t('inspector.provenance')}: {curve.metadata.provenance}"
        )

    def _graphical_track(self, track_id: str) -> TrackDefinition | None:
        try:
            track = self.tablet_view.layout_model.track_by_id(track_id)
        except KeyError:
            return None
        if track.kind not in {TrackKind.CURVE, TrackKind.GAS, TrackKind.DEXP}:
            return None
        return track

    def _apply_context_curve_selection(self, track_id: str, mnemonics: list[str]) -> None:
        if not mnemonics:
            return
        self._selected_track_id = track_id
        try:
            track = self.tablet_controller.replace_track_curves(track_id, mnemonics)
        except (KeyError, RuntimeError, ValueError) as exc:
            QMessageBox.warning(self, self._t("curve_browser.title"), str(exc))
            return
        self.tablet_view.refresh_view()
        self.tablet_view.select_track(track_id, emit_signal=False)
        self.inspector.show_track(track, suggested_range=self._track_data_range(track))
        self._refresh_tree()
        self._update_title()

    def _add_curves_to_track_from_context(self, track_id: str) -> None:
        track = self._graphical_track(track_id)
        if track is None:
            return
        selected = self._select_curve_mnemonics()
        if not selected:
            return
        combined = list(dict.fromkeys([*track.curve_mnemonics, *selected]))
        self._apply_context_curve_selection(track_id, combined)

    def _replace_track_curves_from_context(self, track_id: str) -> None:
        track = self._graphical_track(track_id)
        if track is None:
            return
        selected = self._select_curve_mnemonics(preselected=tuple(track.curve_mnemonics))
        self._apply_context_curve_selection(track_id, selected)

    def _show_curve_settings_from_context(self, track_id: str, mnemonic: str) -> None:
        dataset = self.session.current_dataset
        if dataset is None:
            return
        try:
            track = self.tablet_view.layout_model.track_by_id(track_id)
        except KeyError:
            return
        dialog = CurveSettingsDialog(track, dataset, self, language=self.language)
        if mnemonic:
            for row in range(dialog.curves.count()):
                item = dialog.curves.item(row)
                if item is not None and item.data(Qt.ItemDataRole.UserRole) == mnemonic:
                    dialog.curves.setCurrentRow(row)
                    break
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            for curve_mnemonic, style in dialog.curve_styles.items():
                self.tablet_controller.set_curve_style(track_id, curve_mnemonic, style)
            for curve_mnemonic, settings in dialog.curve_display.items():
                self.tablet_controller.set_curve_display_settings(
                    track_id, curve_mnemonic, settings
                )
        except (KeyError, TypeError, ValueError) as exc:
            QMessageBox.warning(self, self._t("curve_settings.title"), str(exc))
            return
        self.tablet_view.refresh_track(
            track_id, DirtyReason.STYLE | DirtyReason.DATA | DirtyReason.STATIC
        )
        self._refresh_tree()
        self._update_title()

    def _set_curve_range_from_header(
        self, track_id: str, mnemonic: str, minimum: float, maximum: float
    ) -> None:
        if self._form_layout_transaction_active or self.tablet_view.is_rebuilding_layout:
            return
        try:
            track = self.tablet_view.layout_model.track_by_id(track_id)
            current = track.curve_display_settings(mnemonic)
            if current.x_scale is XScale.LOGARITHMIC and minimum <= 0:
                raise ValueError(self._t("curve_settings.log_range_positive"))
            updated = replace(current, x_min=float(minimum), x_max=float(maximum))
            self.tablet_controller.set_curve_display_settings(track_id, mnemonic, updated)
        except (KeyError, TypeError, ValueError) as exc:
            QMessageBox.warning(self, self._t("curve_settings.title"), str(exc))
            self.tablet_view.refresh_track(
                track_id, DirtyReason.STYLE | DirtyReason.DATA | DirtyReason.STATIC
            )
            return
        self.tablet_view.refresh_track(
            track_id, DirtyReason.STYLE | DirtyReason.DATA | DirtyReason.STATIC
        )
        self.statusBar().showMessage(
            self._t(
                "curve_settings.header_range_saved",
                curve=mnemonic,
                minimum=f"{minimum:g}",
                maximum=f"{maximum:g}",
            ),
            4000,
        )
        self._update_title()

    def _set_curve_auto_range_from_header(self, track_id: str, mnemonic: str) -> None:
        if self._form_layout_transaction_active or self.tablet_view.is_rebuilding_layout:
            return
        try:
            track = self.tablet_view.layout_model.track_by_id(track_id)
            current = track.curve_display_settings(mnemonic)
            updated = replace(current, x_min=None, x_max=None)
            self.tablet_controller.set_curve_display_settings(track_id, mnemonic, updated)
        except (KeyError, TypeError, ValueError) as exc:
            QMessageBox.warning(self, self._t("curve_settings.title"), str(exc))
            return
        self.tablet_view.refresh_track(
            track_id, DirtyReason.STYLE | DirtyReason.DATA | DirtyReason.STATIC
        )
        self.statusBar().showMessage(
            self._t("curve_settings.header_auto_saved", curve=mnemonic), 4000
        )
        self._update_title()

    def _set_curve_unit_from_header(self, track_id: str, mnemonic: str, unit: str) -> None:
        if self._form_layout_transaction_active or self.tablet_view.is_rebuilding_layout:
            return
        try:
            track = self.tablet_view.layout_model.track_by_id(track_id)
            current = track.curve_display_settings(mnemonic)
            updated = replace(current, unit_override=unit.strip())
            self.tablet_controller.set_curve_display_settings(track_id, mnemonic, updated)
        except (KeyError, TypeError, ValueError) as exc:
            QMessageBox.warning(self, self._t("curve_settings.title"), str(exc))
            return
        self.statusBar().showMessage(
            self._t("curve_settings.header_unit_saved", curve=mnemonic, unit=unit.strip() or "—"),
            4000,
        )
        self._update_title()

    def _set_curve_scale_from_header(self, track_id: str, mnemonic: str, scale_value: str) -> None:
        if self._form_layout_transaction_active or self.tablet_view.is_rebuilding_layout:
            return
        try:
            scale = XScale(scale_value)
            track = self.tablet_view.layout_model.track_by_id(track_id)
            current = track.curve_display_settings(mnemonic)
            minimum, maximum = current.x_min, current.x_max
            if scale is XScale.LOGARITHMIC and minimum is not None and minimum <= 0:
                minimum = maximum = None
            updated = replace(current, x_scale=scale, x_min=minimum, x_max=maximum)
            self.tablet_controller.set_curve_display_settings(track_id, mnemonic, updated)
        except (KeyError, TypeError, ValueError) as exc:
            QMessageBox.warning(self, self._t("curve_settings.title"), str(exc))
            self.tablet_view.refresh_track(
                track_id, DirtyReason.STYLE | DirtyReason.DATA | DirtyReason.STATIC
            )
            return
        self.tablet_view.refresh_track(
            track_id, DirtyReason.STYLE | DirtyReason.DATA | DirtyReason.STATIC
        )
        self.statusBar().showMessage(
            self._t(
                "curve_settings.header_scale_saved",
                curve=mnemonic,
                scale=self._t(
                    "curve_settings.logarithmic"
                    if scale is XScale.LOGARITHMIC
                    else "curve_settings.linear"
                ),
            ),
            4000,
        )
        self._update_title()

    def edit_selected_track(self) -> None:
        if not self._selected_track_id:
            QMessageBox.information(
                self, self._t("tablet.edit_current_track"), self._t("tablet.select_track_first")
            )
            return
        self._edit_live_track(self._selected_track_id)

    def _edit_live_track(self, track_id: str) -> None:
        try:
            track = self.tablet_view.layout_model.track_by_id(track_id)
        except KeyError:
            return
        dialog = TabletTrackEditorDialog(track, self, language=self.language.value)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            updated = self.tablet_controller.update_track_definition(track_id, dialog.track)
        except (KeyError, PermissionError, ValueError) as exc:
            QMessageBox.warning(self, self._t("tablet.edit_current_track"), str(exc))
            return
        self.tablet_view.refresh_view()
        self.tablet_view.select_track(track_id, emit_signal=False)
        self.inspector.show_track(updated, suggested_range=self._track_data_range(updated))
        self._refresh_tree()
        self._update_title()

    def _rename_live_track(self, track_id: str) -> None:
        try:
            track = self.tablet_view.layout_model.track_by_id(track_id)
        except KeyError:
            return
        title, accepted = QInputDialog.getText(
            self,
            self._t("tablet.rename_track"),
            self._t("tablet.track_title_prompt"),
            text=track.title,
        )
        if not accepted:
            return
        try:
            self.tablet_controller.rename_track(track_id, title)
        except (KeyError, ValueError) as exc:
            QMessageBox.warning(self, self._t("tablet.rename_track"), str(exc))
            return
        if not self.tablet_view.refresh_track(
            track_id,
            DirtyReason.STATIC,
        ):
            self.tablet_view.refresh_view()
        self._refresh_tree()
        self._update_title()

    def _rename_live_track_group(self, track_id: str) -> None:
        try:
            track = self.tablet_view.layout_model.track_by_id(track_id)
        except KeyError:
            return
        title, accepted = QInputDialog.getText(
            self,
            self._t("tablet.rename_group"),
            self._t("tablet.group_title_prompt"),
            text=track.group_title,
        )
        if not accepted:
            return
        try:
            self.tablet_controller.rename_track_group(track_id, title)
        except (KeyError, ValueError) as exc:
            QMessageBox.warning(self, self._t("tablet.rename_group"), str(exc))
            return
        self.tablet_view.refresh_group_headers()
        self._refresh_tree()
        self._update_title()

    def _show_track_properties_from_context(self, track_id: str) -> None:
        self._show_track_in_inspector(track_id)
        self.inspector_dock.show()
        self.inspector_dock.raise_()

    def _hide_track_from_context(self, track_id: str) -> None:
        self._selected_track_id = track_id
        self.hide_selected_track()

    def _remove_track_from_context(self, track_id: str) -> None:
        self._selected_track_id = track_id
        self.remove_selected_track()

    def _show_track_in_inspector(self, track_id: str) -> None:
        self._selected_track_id = track_id
        track = next(
            (item for item in self.tablet_view.layout_model.tracks if item.track_id == track_id),
            None,
        )
        if track is None:
            self.curve_browser.set_replace_enabled(False)
            return
        self.curve_browser.set_replace_enabled(
            track.kind in {TrackKind.CURVE, TrackKind.GAS, TrackKind.DEXP}
        )
        self.inspector.show_track(track, suggested_range=self._track_data_range(track))

    def _track_data_range(self, track: TrackDefinition) -> tuple[float, float] | None:
        dataset = self.session.current_dataset
        if dataset is None:
            return None
        finite_parts = []
        for mnemonic in track.curve_mnemonics:
            curve = dataset.curve_by_mnemonic(mnemonic)
            if curve is None:
                continue
            values = curve.values[np.isfinite(curve.values)]
            if track.x_scale is XScale.LOGARITHMIC:
                values = values[values > 0.0]
            if values.size:
                finite_parts.append(values)
        if not finite_parts:
            return None
        values = np.concatenate(finite_parts)
        minimum, maximum = float(np.min(values)), float(np.max(values))
        if minimum == maximum:
            if track.x_scale is XScale.LOGARITHMIC:
                return minimum / 1.05, maximum * 1.05
            padding = max(abs(minimum) * 0.05, 1.0)
            return minimum - padding, maximum + padding
        return minimum, maximum

    def _apply_inspector_track_settings(
        self,
        track_id: str,
        width: int,
        scale: str,
        minimum: float | None,
        maximum: float | None,
    ) -> None:
        try:
            self.tablet_controller.update_track_view_settings(
                track_id,
                width=width,
                x_scale=XScale(scale),
                x_min=minimum,
                x_max=maximum,
            )
            track = self.tablet_view.layout_model.track_by_id(track_id)
        except (KeyError, TypeError, ValueError) as exc:
            QMessageBox.warning(self, self._t("inspector.title"), str(exc))
            return
        self._layout_changed(f"Обновлены свойства трека: {track.title}")
        self.inspector.show_track(track, suggested_range=self._track_data_range(track))

    def _change_vertical_index_from_tablet(self, index_id: str) -> None:
        try:
            changed = self.tablet_controller.set_vertical_index(index_id)
        except (KeyError, ValueError) as exc:
            QMessageBox.warning(self, self._t("tablet.title"), str(exc))
            return
        if changed:
            layout = self.session.current_tablet_layout
            if layout is not None:
                self.tablet_view.set_layout_model(layout)
            self._update_title()

    def _show_visible_depth(self, top: float, bottom: float) -> None:
        # A newly derived LAS can render before a persisted tablet layout
        # exists for its dataset id. The view still emits viewport changes;
        # persist them only when the session has a layout to update.
        if (self.session.current_tablet_layout is not None
                and self.tablet_controller.set_visible_depth(top, bottom)):
            self._update_title()
        top_text = self.tablet_view.format_vertical_value(top)
        bottom_text = self.tablet_view.format_vertical_value(bottom)
        self.statusBar().showMessage(
            self._t("tablet.visible_interval_status", top=top_text, bottom=bottom_text)
        )

    def _apply_inspector_curve_style(
        self,
        track_id: str,
        mnemonic: str,
        color: str,
        width: float,
        line_style: str,
    ) -> None:
        try:
            style = CurveStyle(
                color=color,
                width=width,
                line_style=CurveLineStyle(line_style),
            )
            self.tablet_controller.set_curve_style(track_id, mnemonic, style)
            track = self.tablet_view.layout_model.track_by_id(track_id)
        except (KeyError, TypeError, ValueError) as exc:
            QMessageBox.warning(self, self._t("inspector.title"), str(exc))
            return
        self.tablet_view.refresh_track(
            track_id, DirtyReason.STYLE | DirtyReason.DATA | DirtyReason.STATIC
        )
        self._refresh_tree()
        self._update_title()
        self._log(self._t("inspector.style_updated", mnemonic=mnemonic))
        self.inspector.show_track(track, suggested_range=self._track_data_range(track))

    def _apply_inspector_grid(
        self,
        track_id: str,
        show_x: bool,
        show_y: bool,
        alpha: float,
        major_divisions: int = 5,
        minor_divisions: int = 5,
        print_grid: bool = True,
    ) -> None:
        try:
            self.tablet_controller.set_track_grid(
                track_id,
                show_x,
                show_y,
                alpha,
                major_divisions,
                minor_divisions,
                print_grid,
            )
            track = self.tablet_view.layout_model.track_by_id(track_id)
        except (KeyError, TypeError, ValueError) as exc:
            QMessageBox.warning(self, self._t("inspector.title"), str(exc))
            return
        self.tablet_view.refresh_track(track_id, DirtyReason.STATIC | DirtyReason.STYLE)
        self._refresh_tree()
        self._update_title()
        self._log(self._t("inspector.grid_updated"))
        self.inspector.show_track(track, suggested_range=self._track_data_range(track))

    def _apply_inspector_x_scale_visibility(
        self, track_id: str, visible: bool
    ) -> None:
        try:
            self.tablet_controller.set_track_x_scale_visible(track_id, visible)
            track = self.tablet_view.layout_model.track_by_id(track_id)
        except (KeyError, TypeError, ValueError) as exc:
            QMessageBox.warning(self, self._t("inspector.title"), str(exc))
            return
        self.tablet_view.refresh_track(track_id, DirtyReason.STYLE)
        self._refresh_tree()
        self._update_title()
        self._log(self._t("inspector.x_scale_visibility_updated"))
        self.inspector.show_track(track, suggested_range=self._track_data_range(track))

    def _apply_inspector_x_axis_label(self, track_id: str, label: str) -> None:
        try:
            self.tablet_controller.set_track_x_axis_label(track_id, label)
            track = self.tablet_view.layout_model.track_by_id(track_id)
        except (KeyError, TypeError, ValueError) as exc:
            QMessageBox.warning(self, self._t("inspector.title"), str(exc))
            return
        self.tablet_view.refresh_track(track_id, DirtyReason.STATIC)
        self._refresh_tree()
        self._update_title()
        self._log(self._t("inspector.axis_label_updated"))
        self.inspector.show_track(track, suggested_range=self._track_data_range(track))

    def _update_title(self) -> None:
        marker = " *" if self.session.dirty else ""
        self.setWindowTitle(
            f"{APPLICATION_DISPLAY_NAME} {__version__} — {self.session.project.name}{marker}"
        )
        self._update_form_width_indicator()

    def _update_form_width_indicator(self) -> None:
        indicator = getattr(self, "form_width_indicator", None)
        if indicator is None:
            return
        visible = self.tablet_view.layout_model.visible_tracks()
        if not visible:
            indicator.setText(self._t("forms.width_no_form"))
            indicator.setToolTip(self._t("forms.width_no_form_tooltip"))
            indicator.setStyleSheet(
                "QLabel#formWidthIndicator {padding:2px 8px; border-radius:4px; "
                "background:#e2e8f0; color:#475569;}"
            )
            return
        audit = audit_form_width(track.width for track in visible)
        if audit.level is FormWidthLevel.FITS_PORTRAIT:
            caption = self._t("forms.width_portrait", percent=f"{audit.portrait_scale_percent:.0f}")
            color, background = "#166534", "#dcfce7"
        elif audit.level is FormWidthLevel.FITS_LANDSCAPE:
            caption = self._t(
                "forms.width_landscape", percent=f"{audit.portrait_scale_percent:.0f}"
            )
            color, background = "#92400e", "#fef3c7"
        elif audit.level is FormWidthLevel.NEEDS_FIT:
            caption = self._t("forms.width_fit", percent=f"{audit.landscape_scale_percent:.0f}")
            color, background = "#9a3412", "#ffedd5"
        else:
            caption = self._t("forms.width_split", pages=audit.portrait_pages_at_actual_size)
            color, background = "#991b1b", "#fee2e2"
        indicator.setText(caption)
        indicator.setStyleSheet(
            f"QLabel#formWidthIndicator {{padding:2px 8px; border:1px solid {color}; "
            f"border-radius:4px; background:{background}; color:{color}; font-weight:600;}}"
        )
        indicator.setToolTip(
            self._t(
                "forms.width_tooltip",
                columns=audit.visible_columns,
                width=audit.total_width_px,
                width_mm=f"{audit.total_width_mm:.0f}",
                portrait=f"{audit.portrait_scale_percent:.0f}",
                landscape=f"{audit.landscape_scale_percent:.0f}",
            )
        )

    def _log(self, text: str) -> None:
        self.issues.append(text)
        log_event("ui.issue", text=text)
        normalized = text.casefold()
        if "ошибка" in normalized or "error" in normalized or "failed" in normalized:
            self.issues_dock.show()

    def _diagnostic_runtime_context(self) -> dict[str, object]:
        dataset = self.session.current_dataset
        target = self.tablet_view.curve_pencil_target
        width_audit = audit_form_width(
            track.width for track in self.tablet_view.layout_model.visible_tracks()
        )
        context: dict[str, object] = {
            "language": self.language.value,
            "project_name": self.session.project.name,
            "project_dirty": self.session.dirty,
            "dataset_id": dataset.dataset_id if dataset is not None else "",
            "dataset_name": dataset.name if dataset is not None else "",
            "tablet_track_count": len(self.tablet_view.layout_model.tracks),
            "tablet_visible_track_count": len(self.tablet_view.layout_model.visible_tracks()),
            "tablet_form_width_px": width_audit.total_width_px,
            "tablet_a4_portrait_percent": round(width_audit.portrait_scale_percent, 1),
            "tablet_a4_landscape_percent": round(width_audit.landscape_scale_percent, 1),
            "tablet_a4_width_level": width_audit.level.value,
            "selected_track_id": self._selected_track_id or "",
            "pencil_active": self.tablet_view.curve_pencil_enabled,
            "pencil_track_id": target[0] if target is not None else "",
            "pencil_mnemonic": target[1] if target is not None else "",
            "form_transaction_active": self._form_layout_transaction_active,
            "wits0": None,
        }
        wits0_dialog = getattr(self, "_wits0_capture_dialog", None)
        if wits0_dialog is not None:
            try:
                context["wits0"] = wits0_dialog.diagnostic_context()
            except RuntimeError:
                # A Qt object may be destroyed between action dispatch and context capture.
                context["wits0"] = None
        return context

    def open_log_folder(self) -> None:
        manager = current_application_log_manager()
        if manager is None:
            QMessageBox.warning(
                self, self._t("diagnostics.title"), self._t("diagnostics.unavailable")
            )
            return
        manager.flush()
        opened = QDesktopServices.openUrl(QUrl.fromLocalFile(str(manager.log_directory)))
        log_event(
            "diagnostics.log_folder.opened",
            path=manager.log_directory,
            opened=opened,
        )
        if not opened:
            QMessageBox.information(
                self,
                self._t("diagnostics.title"),
                self._t("diagnostics.log_folder_path", path=manager.log_directory),
            )

    def copy_current_log_path(self) -> None:
        manager = current_application_log_manager()
        if manager is None:
            QMessageBox.warning(
                self, self._t("diagnostics.title"), self._t("diagnostics.unavailable")
            )
            return
        manager.flush()
        QApplication.clipboard().setText(str(manager.current_log_path))
        self.statusBar().showMessage(
            self._t("diagnostics.path_copied", path=manager.current_log_path), 5000
        )
        log_event(
            "diagnostics.log_path.copied",
            path=manager.current_log_path,
        )

    def build_diagnostic_bundle(self) -> None:
        manager = current_application_log_manager()
        if manager is None:
            QMessageBox.warning(
                self, self._t("diagnostics.title"), self._t("diagnostics.unavailable")
            )
            return
        timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        default_directory = Path(
            QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DesktopLocation)
        )
        default_path = default_directory / f"{DIAGNOSTIC_BUNDLE_PREFIX}_{timestamp}.zip"
        filename, _ = QFileDialog.getSaveFileName(
            self,
            self._t("diagnostics.save_title"),
            str(default_path),
            "ZIP (*.zip)",
        )
        if not filename:
            return
        target = Path(filename)
        if target.suffix.lower() != ".zip":
            target = target.with_suffix(".zip")
        try:
            result = manager.build_diagnostic_bundle(
                target, runtime_context=self._diagnostic_runtime_context()
            )
        except (OSError, RuntimeError, ValueError) as exc:
            log_exception("diagnostics.bundle.failed", exc, destination=target)
            QMessageBox.critical(
                self,
                self._t("diagnostics.title"),
                self._t("diagnostics.save_failed", error=str(exc)),
            )
            return
        QMessageBox.information(
            self,
            self._t("diagnostics.title"),
            self._t(
                "diagnostics.bundle_saved",
                path=result.path,
                count=len(result.included_files),
            ),
        )

    def clear_diagnostic_data(self) -> None:
        manager = current_application_log_manager()
        if manager is None:
            QMessageBox.warning(
                self, self._t("diagnostics.title"), self._t("diagnostics.unavailable")
            )
            return
        answer = QMessageBox.question(
            self,
            self._t("diagnostics.clear_title"),
            self._t("diagnostics.clear_confirm"),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        app_data_root = Path(
            QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppDataLocation)
        )
        try:
            result = manager.clear_diagnostic_data(
                extra_directories=(app_data_root / "diagnostics",)
            )
        except (OSError, RuntimeError, ValueError) as exc:
            log_exception("diagnostics.data.reset_failed", exc)
            QMessageBox.critical(
                self,
                self._t("diagnostics.clear_title"),
                self._t("diagnostics.clear_failed", error=str(exc)),
            )
            return
        freed = self._format_diagnostic_size(result.freed_bytes)
        if result.failed_paths:
            QMessageBox.warning(
                self,
                self._t("diagnostics.clear_title"),
                self._t(
                    "diagnostics.clear_partial",
                    count=result.deleted_files,
                    size=freed,
                    failed=len(result.failed_paths),
                ),
            )
        else:
            QMessageBox.information(
                self,
                self._t("diagnostics.clear_title"),
                self._t(
                    "diagnostics.clear_done",
                    count=result.deleted_files,
                    size=freed,
                ),
            )

    @staticmethod
    def _format_diagnostic_size(size_bytes: int) -> str:
        size = max(0, int(size_bytes))
        if size < 1024:
            return f"{size} B"
        if size < 1024 * 1024:
            return f"{size / 1024:.1f} KB"
        return f"{size / (1024 * 1024):.1f} MB"

    def show_about(self) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle(APPLICATION_DISPLAY_NAME)
        dialog.setWindowIcon(application_icon())
        dialog.setModal(True)
        target_geometry = fit_window_to_screen(
            dialog,
            preferred=QSize(1020, 610),
            minimum=QSize(680, 460),
        )

        root_layout = QVBoxLayout(dialog)
        root_layout.setContentsMargins(28, 28, 28, 20)
        root_layout.setSpacing(18)

        content_layout = QHBoxLayout()
        content_layout.setSpacing(34)

        image_label = QLabel(dialog)
        image_label.setObjectName("aboutProgramLogo")
        image_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        logo_side = min(
            430,
            max(220, int(target_geometry.height() * 0.68)),
            max(220, int(target_geometry.width() * 0.40)),
        )
        image_label.setFixedSize(logo_side, logo_side)
        image_label.setPixmap(about_program_logo_pixmap(logo_side, logo_side))
        content_layout.addWidget(image_label, 1, Qt.AlignmentFlag.AlignCenter)

        # The information column deliberately has no forced background.  It follows
        # the active Qt palette, so dark and light themes remain readable.
        info_panel = QWidget(dialog)
        info_panel.setObjectName("aboutInfoPanel")
        info_panel.setMinimumWidth(min(390, max(260, int(target_geometry.width() * 0.36))))
        info_layout = QVBoxLayout(info_panel)
        info_layout.setContentsMargins(0, 12, 0, 12)
        info_layout.setSpacing(7)
        info_layout.addStretch(1)

        palette = dialog.palette()
        window_color = palette.color(QPalette.ColorRole.Window)
        text_color = palette.color(QPalette.ColorRole.WindowText)
        dark_theme = window_color.lightness() < 128
        muted_color = QColor("#B8C0CC" if dark_theme else "#5B6470")
        separator_color = QColor("#4B5563" if dark_theme else "#C4CAD2")

        def configure_label(
            label: QLabel,
            *,
            point_size: int,
            weight: QFont.Weight = QFont.Weight.Normal,
            color: QColor = text_color,
        ) -> None:
            font = label.font()
            font.setPointSize(point_size)
            font.setWeight(weight)
            label.setFont(font)
            label_palette = label.palette()
            label_palette.setColor(QPalette.ColorRole.WindowText, color)
            label.setPalette(label_palette)
            label.setStyleSheet(f"color: {color.name()}; background: transparent; border: none;")

        title_label = QLabel(APPLICATION_DISPLAY_NAME, info_panel)
        title_label.setWordWrap(True)
        configure_label(
            title_label,
            point_size=18,
            weight=QFont.Weight.Bold,
        )
        info_layout.addWidget(title_label)

        tagline_label = QLabel(self._t("shell.about_tagline"), info_panel)
        tagline_label.setWordWrap(True)
        configure_label(
            tagline_label,
            point_size=11,
            weight=QFont.Weight.DemiBold,
            color=QColor("#E28A00" if dark_theme else "#A85F00"),
        )
        info_layout.addWidget(tagline_label)

        version_label = QLabel(self._t("shell.about_version", version=__version__), info_panel)
        configure_label(version_label, point_size=10, color=muted_color)
        info_layout.addWidget(version_label)

        overview_label = QLabel(self._t("shell.about_overview"), info_panel)
        overview_label.setObjectName("aboutOverview")
        overview_label.setWordWrap(True)
        overview_label.setTextFormat(Qt.TextFormat.PlainText)
        configure_label(overview_label, point_size=10)
        info_layout.addSpacing(7)
        info_layout.addWidget(overview_label)

        separator = QFrame(info_panel)
        separator.setObjectName("aboutSeparator")
        separator.setFixedHeight(1)
        separator.setStyleSheet(
            f"QFrame#aboutSeparator {{ background-color: {separator_color.name()}; border: none; }}"
        )
        info_layout.addSpacing(12)
        info_layout.addWidget(separator)
        info_layout.addSpacing(12)

        author_caption = QLabel(self._t("shell.about_author"), info_panel)
        configure_label(author_caption, point_size=10, color=muted_color)
        info_layout.addWidget(author_caption)

        author_name = QLabel("Rinat Sarmuldin", info_panel)
        configure_label(
            author_name,
            point_size=14,
            weight=QFont.Weight.DemiBold,
        )
        info_layout.addWidget(author_name)

        email_caption = QLabel(self._t("shell.about_email"), info_panel)
        configure_label(email_caption, point_size=10, color=muted_color)
        info_layout.addSpacing(9)
        info_layout.addWidget(email_caption)

        email_label = QLabel("ura07srr@gmail.com", info_panel)
        email_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        email_label.setOpenExternalLinks(False)
        configure_label(email_label, point_size=11)
        info_layout.addWidget(email_label)
        info_layout.addStretch(1)

        content_layout.addWidget(info_panel, 0, Qt.AlignmentFlag.AlignVCenter)
        root_layout.addLayout(content_layout, 1)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok, parent=dialog)
        buttons.accepted.connect(dialog.accept)
        root_layout.addWidget(buttons)

        dialog.exec()
