from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QTabWidget,
    QToolButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from geoworkbench.printing.page_settings import (
    PrintOrientation,
    PrintPageFormat,
    PrintPageSettings,
)
from geoworkbench.printing.pagination import PrintPaginationSettings, PrintRangeMode
from geoworkbench.printing.print_layout import PrintScaleMode
from geoworkbench.printing.print_variant_handoff import (
    PrintVariantPresentation, transfer_explicit_variant_track_options,
)
from geoworkbench.printing.print_job import (
    PrintExportPreferences,
    PrintHeaderPlacement,
    PrintJobSettings,
    PrintOutputFormat,
    PrintTrackOption,
    available_output_formats,
)
from geoworkbench.services.localization import AppLanguage, Localizer
from geoworkbench.ui.window_geometry import fit_window_to_screen


PreviewCallback = Callable[[PrintJobSettings], None]
HeaderCatalogCallback = Callable[[], tuple[tuple[str, str], ...]]
HeaderPreviewCallback = Callable[[str], QPixmap | None]
HeaderEditCallback = Callable[[str], str | None]
HeaderCatalogStateCallback = Callable[[], tuple[tuple[tuple[str, str], ...], dict[str, str]]]
LinkedVariantCallback = Callable[[str, AppLanguage, PrintOrientation], PrintVariantPresentation | None]
PrinterCatalogCallback = Callable[[], tuple[tuple[str, bool], ...]]
PrinterValidationCallback = Callable[[PrintJobSettings], None]


class PrintCenterDialog(QDialog):
    def __init__(
        self,
        parent=None,
        *,
        initial_page: PrintPageSettings | None = None,
        initial_preferences: PrintExportPreferences | None = None,
        language: AppLanguage = AppLanguage.RU,
        source_name: str = "visualization",
        preview_callback: PreviewCallback | None = None,
        supports_pagination: bool = False,
        current_vertical_range: tuple[float, float] | None = None,
        full_vertical_range: tuple[float, float] | None = None,
        selected_vertical_range: tuple[float, float] | None = None,
        vertical_unit: str = "",
        header_choices: tuple[tuple[str, str], ...] = (),
        initial_header_template_id: str | None = None,
        paired_header_template_ids: dict[str, str] | None = None,
        header_orientation_by_id: dict[str, str] | None = None,
        manage_headers_callback: HeaderCatalogCallback | None = None,
        header_preview_callback: HeaderPreviewCallback | None = None,
        edit_header_callback: HeaderEditCallback | None = None,
        header_catalog_state_callback: HeaderCatalogStateCallback | None = None,
        edit_header_data_callback: HeaderEditCallback | None = None,
        edit_well_passport_callback: Callable[[], None] | None = None,
        linked_variant_callback: LinkedVariantCallback | None = None,
        printer_choices: tuple[tuple[str, bool], ...] | None = None,
        refresh_printers_callback: PrinterCatalogCallback | None = None,
        validate_printer_callback: PrinterValidationCallback | None = None,
        track_print_options: tuple[PrintTrackOption, ...] = (),
        value_flag_options: tuple[tuple[str, str], ...] = (),
        initial_value_flag_ids: tuple[str, ...] | None = None,
    ) -> None:
        super().__init__(parent)
        self.localizer = Localizer.create(language)
        self.preview_callback = preview_callback
        self.supports_pagination = supports_pagination
        self.current_vertical_range = current_vertical_range
        self.full_vertical_range = full_vertical_range
        self.selected_vertical_range = selected_vertical_range
        self.vertical_unit = vertical_unit.strip()
        self.header_choices = tuple(header_choices)
        self.paired_header_template_ids = {
            str(orientation).strip().casefold(): str(template_id).strip()
            for orientation, template_id in (paired_header_template_ids or {}).items()
            if str(orientation).strip().casefold() in {"portrait", "landscape"}
            and str(template_id).strip()
        }
        self.header_orientation_by_id = {
            str(template_id).strip(): str(orientation).strip().casefold()
            for template_id, orientation in (header_orientation_by_id or {}).items()
            if str(template_id).strip()
        }
        self.manage_headers_callback = manage_headers_callback
        self.header_preview_callback = header_preview_callback
        self.edit_header_callback = edit_header_callback
        self.header_catalog_state_callback = header_catalog_state_callback
        self.edit_header_data_callback = edit_header_data_callback
        self.edit_well_passport_callback = edit_well_passport_callback
        self.refresh_printers_callback = refresh_printers_callback
        self.validate_printer_callback = validate_printer_callback
        self.track_print_options = tuple(track_print_options)
        self.linked_variant_callback = linked_variant_callback
        self.linked_variant: PrintVariantPresentation | None = None
        self._linked_variant_error = ""
        self._base_track_options = self.track_print_options
        self._base_track_defaults = self.track_print_options
        self._entry_track_options = self.track_print_options
        self._variant_composition_error = ""
        self._base_header_pairs = dict(self.paired_header_template_ids)
        self._variant_track_choices: dict[str, tuple[PrintTrackOption, ...]] = {}
        self._syncing_variant = False
        ids = [item[0] for item in value_flag_options]
        if any(not ident.strip() or not label.strip() for ident, label in value_flag_options):
            raise ValueError("Print flag ID and label must be nonempty")
        if len(ids) != len(set(ids)):
            raise ValueError("Duplicate print flag IDs")
        self.value_flag_options = tuple(value_flag_options)
        preferences = initial_preferences or PrintExportPreferences()
        self._header_selection_explicit = preferences.header_selection_explicit
        effective_initial_header = (
            preferences.header_template_id
            if preferences.header_selection_explicit
            else initial_header_template_id
        )
        page = initial_page or PrintPageSettings()
        if (
            isinstance(effective_initial_header, str)
            and effective_initial_header.strip()
            and (preferences.header_selection_explicit
                 or page.orientation.value not in self.paired_header_template_ids)
        ):
            header_orientation = self.header_orientation_by_id.get(
                effective_initial_header.strip(),
                "both",
            )
            if header_orientation in {"portrait", "landscape"}:
                page = replace(page, orientation=PrintOrientation(header_orientation))
        self.source_name = _safe_file_stem(source_name)
        self.setWindowTitle(self._t("print_center.title"))

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(8)
        source_label = QLabel(self._t("print_center.source", name=source_name))
        source_label.setObjectName("print-center-source")
        source_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        root.addWidget(source_label)

        content = QWidget()
        content.setObjectName("print-center-settings")
        content.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(4, 4, 4, 4)
        content_layout.setSpacing(10)

        self.report_output_language = QComboBox()
        self.report_output_language.setObjectName("print-center-output-language")
        for label, value in (("Русский", AppLanguage.RU), ("Қазақша", AppLanguage.KK), ("English", AppLanguage.EN)):
            self.report_output_language.addItem(label, value)
        self.report_output_language.setCurrentIndex(
            self.report_output_language.findData(preferences.output_language or language)
        )
        self.report_output_language_label = QLabel({
            AppLanguage.RU: "Язык отчёта:", AppLanguage.KK: "Есеп тілі:", AppLanguage.EN: "Report language:",
        }[language])
        self.report_output_language_label.setBuddy(self.report_output_language)
        self.report_output_language_label.setWordWrap(True)
        language_form = QFormLayout()
        language_form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        language_form.addRow(self.report_output_language_label, self.report_output_language)
        content_layout.addLayout(language_form)

        header_group = QGroupBox(self._t("print_center.headers_group"))
        header_group.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum
        )
        header_layout = QVBoxLayout(header_group)
        header_form = QFormLayout()
        self.header_combo = QComboBox()
        self.header_combo.setObjectName("print-header-template-combo")
        self.header_combo.currentIndexChanged.connect(
            self._mark_header_selection_explicit
        )
        self.header_combo.currentIndexChanged.connect(self._refresh_header_preview)
        self.header_combo.currentIndexChanged.connect(self._sync_orientation_to_header)
        header_form.addRow(self._t("print_center.document_header"), self.header_combo)

        self.header_placement_combo = QComboBox()
        self.header_placement_combo.addItem(
            self._t("print_center.header_first_page"),
            PrintHeaderPlacement.FIRST_PAGE.value,
        )
        self.header_placement_combo.addItem(
            self._t("print_center.header_every_page"),
            PrintHeaderPlacement.EVERY_PAGE.value,
        )
        placement_index = self.header_placement_combo.findData(
            preferences.header_placement.value
        )
        self.header_placement_combo.setCurrentIndex(max(0, placement_index))
        header_form.addRow(
            self._t("print_center.header_pages"), self.header_placement_combo
        )
        header_layout.addLayout(header_form)

        header_separator = QFrame()
        header_separator.setFrameShape(QFrame.Shape.HLine)
        header_separator.setFrameShadow(QFrame.Shadow.Sunken)
        header_layout.addWidget(header_separator)
        column_header_title = QLabel(self._t("print_center.column_header_title"))
        column_header_title.setObjectName("print-center-column-header-title")
        header_layout.addWidget(column_header_title)
        self.repeat_column_header_check = QCheckBox(
            self._t("print_center.repeat_column_header_bottom")
        )
        self.repeat_column_header_check.setChecked(
            preferences.repeat_column_header_at_bottom
        )
        self.repeat_column_header_check.setToolTip(
            self._t("print_center.repeat_column_header_bottom_tooltip")
        )
        header_layout.addWidget(self.repeat_column_header_check)

        header_actions = QHBoxLayout()
        header_actions.addStretch(1)
        self.manage_headers_button = QPushButton(
            {
                AppLanguage.RU: "Каталог...",
                AppLanguage.KK: "Каталог...",
                AppLanguage.EN: "Catalog...",
            }[language]
        )
        self.manage_headers_button.clicked.connect(self._manage_headers)
        self.manage_headers_button.setEnabled(manage_headers_callback is not None)
        self.edit_header_button = QPushButton(
            {
                AppLanguage.RU: "Изменить...",
                AppLanguage.KK: "Өңдеу...",
                AppLanguage.EN: "Edit...",
            }[language]
        )
        self.edit_header_button.clicked.connect(self._open_header_editor)
        self.edit_header_button.setEnabled(False)
        self.header_preview_toggle = QPushButton(
            self._t("print_center.header_preview_show")
        )
        self.header_preview_toggle.setCheckable(True)
        self.header_preview_toggle.setEnabled(False)
        self.header_preview_toggle.toggled.connect(self._toggle_header_preview)
        header_actions.addWidget(self.manage_headers_button)
        header_actions.addWidget(self.edit_header_button)
        header_actions.addWidget(self.header_preview_toggle)
        header_layout.addLayout(header_actions)
        data_actions = QHBoxLayout()
        self.header_data_button = QPushButton({
            AppLanguage.RU: "Данные шапки...",
            AppLanguage.KK: "Тақырып деректері...",
            AppLanguage.EN: "Header data...",
        }[language])
        self.header_data_button.setObjectName("print-center-header-data")
        self.header_data_button.clicked.connect(self._open_header_data_editor)
        self.header_data_button.setEnabled(False)
        self.well_passport_button = QPushButton({
            AppLanguage.RU: "Паспорт скважины...",
            AppLanguage.KK: "Ұңғыма паспорты...",
            AppLanguage.EN: "Well passport...",
        }[language])
        self.well_passport_button.setObjectName("print-center-well-passport")
        self.well_passport_button.setToolTip({
            AppLanguage.RU: "Общие данные скважины, используются всеми шапками",
            AppLanguage.KK: "Барлық тақырыптарда қолданылатын ұңғыманың ортақ деректері",
            AppLanguage.EN: "Shared well data used by all headers",
        }[language])
        self.well_passport_button.clicked.connect(self._open_well_passport)
        self.well_passport_button.setEnabled(edit_well_passport_callback is not None)
        if edit_header_data_callback is None:
            self.header_data_button.hide()
        if edit_well_passport_callback is None:
            self.well_passport_button.hide()
        data_actions.addStretch(1)
        data_actions.addWidget(self.header_data_button)
        data_actions.addWidget(self.well_passport_button)
        header_layout.addLayout(data_actions)
        self.linked_form_label = QLabel()
        self.linked_form_label.setObjectName("print-center-linked-form")
        self.linked_form_label.setTextFormat(Qt.TextFormat.PlainText)
        self.linked_form_label.setWordWrap(True)
        self.linked_form_label.setVisible(False)
        header_layout.addWidget(self.linked_form_label)

        self.header_preview = QLabel()
        self.header_preview.setObjectName("print-center-header-preview")
        self.header_preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.header_preview.setMinimumHeight(68)
        self.header_preview.setMaximumHeight(180)
        self.header_preview.setVisible(False)
        header_layout.addWidget(self.header_preview)
        if preferences.header_selection_explicit:
            selected_header = preferences.header_template_id
        else:
            selected_header = self.paired_header_template_ids.get(page.orientation.value)
            if selected_header is None:
                selected_header = self._orientation_header_candidate(
                    initial_header_template_id,
                    page.orientation.value,
                )
        self._set_header_choices(self.header_choices, selected_header)
        self._refresh_header_preview()

        output_group = QGroupBox(self._t("print_center.destination_group"))
        output_group.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum
        )
        output_layout = QVBoxLayout(output_group)
        self.destination_tabs = QTabWidget()
        self.destination_tabs.setObjectName("print-center-destination-tabs")
        self.destination_tabs.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum
        )

        printer_tab = QWidget()
        printer_layout = QFormLayout(printer_tab)
        printer_layout.setContentsMargins(10, 10, 10, 10)

        printer_selector = QWidget()
        printer_selector_layout = QHBoxLayout(printer_selector)
        printer_selector_layout.setContentsMargins(0, 0, 0, 0)
        self.printer_combo = QComboBox()
        self.printer_combo.setObjectName("print-center-printer-combo")
        self.refresh_printers_button = QPushButton(
            self._t("print_center.refresh_printers")
        )
        self.refresh_printers_button.clicked.connect(self._refresh_printers)
        self.refresh_printers_button.setEnabled(refresh_printers_callback is not None)
        printer_selector_layout.addWidget(self.printer_combo, 1)
        printer_selector_layout.addWidget(self.refresh_printers_button)
        printer_layout.addRow(
            self._t("print_center.printer_label"), printer_selector
        )

        self.copy_count_input = QSpinBox()
        self.copy_count_input.setRange(1, 999)
        self.copy_count_input.setValue(preferences.copy_count)
        printer_layout.addRow(
            self._t("print_center.copy_count"), self.copy_count_input
        )

        self.printer_status = QLabel()
        self.printer_status.setObjectName("print-center-printer-status")
        self.printer_status.setWordWrap(True)
        printer_layout.addRow(self.printer_status)

        printer_hint = QLabel(self._t("print_center.printer_hint"))
        printer_hint.setObjectName("print-center-printer-hint")
        printer_hint.setWordWrap(True)
        printer_layout.addRow(printer_hint)

        self._set_printer_choices(
            printer_choices or (),
            preferences.printer_name,
            use_default_placeholder=printer_choices is None,
        )
        self.printer_combo.currentIndexChanged.connect(self._printer_changed)
        self.copy_count_input.valueChanged.connect(self._printer_changed)

        file_tab = QWidget()
        self.file_output_layout = QFormLayout(file_tab)
        self.output_combo = QComboBox()
        for output in available_output_formats():
            if not output.is_file:
                continue
            self.output_combo.addItem(self._output_name(output), output.value)
        requested_file_output = (
            preferences.output_format
            if preferences.output_format.is_file
            else PrintOutputFormat.PDF
        )
        index = self.output_combo.findData(requested_file_output.value)
        if index < 0:
            index = self.output_combo.findData(PrintOutputFormat.PDF.value)
        self.output_combo.setCurrentIndex(max(0, index))
        self.output_combo.currentIndexChanged.connect(self._output_changed)
        self.file_output_layout.addRow(
            self._t("print_center.file_format"), self.output_combo
        )

        path_widget = QHBoxLayout()
        self.path_input = QLineEdit()
        self.browse_button = QPushButton(self._t("print_center.browse"))
        self.browse_button.clicked.connect(self._browse)
        path_widget.addWidget(self.path_input, 1)
        path_widget.addWidget(self.browse_button)
        self.file_output_layout.addRow(self._t("print_center.file"), path_widget)

        self.dpi_combo = QComboBox()
        self.dpi_combo.setEditable(True)
        for dpi in (96, 150, 200, 300, 600):
            self.dpi_combo.addItem(f"{dpi} DPI", dpi)
        dpi_index = self.dpi_combo.findData(preferences.dpi)
        self.dpi_combo.setCurrentIndex(max(0, dpi_index))
        self.file_output_layout.addRow(
            self._t("print_center.resolution"), self.dpi_combo
        )

        self.quality_input = QSpinBox()
        self.quality_input.setRange(1, 100)
        self.quality_input.setSuffix(" %")
        self.quality_input.setValue(preferences.image_quality)
        self.file_output_layout.addRow(
            self._t("print_center.image_quality"), self.quality_input
        )

        self.destination_tabs.addTab(
            printer_tab, self._t("print_center.printer_tab")
        )
        self.destination_tabs.addTab(file_tab, self._t("print_center.file_tab"))
        self.destination_tabs.setCurrentIndex(
            1 if preferences.output_format.is_file else 0
        )
        self.destination_tabs.currentChanged.connect(self._output_changed)
        output_layout.addWidget(self.destination_tabs)
        content_layout.addWidget(output_group)

        paper_group = QGroupBox(self._t("print_center.paper_group"))
        paper_group.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum
        )
        self.paper_layout = QFormLayout(paper_group)
        self.format_combo = QComboBox()
        self.format_combo.addItem("A4", PrintPageFormat.A4.value)
        self.format_combo.addItem("A3", PrintPageFormat.A3.value)
        self.format_combo.addItem(self._t("print.custom"), PrintPageFormat.CUSTOM.value)
        self.format_combo.addItem(self._t("print.roll"), PrintPageFormat.ROLL.value)
        self.format_combo.setCurrentIndex(self.format_combo.findData(page.page_format.value))
        self.format_combo.currentIndexChanged.connect(self._update_enabled)
        self.format_combo.currentIndexChanged.connect(self._refresh_action_summary)
        self.paper_layout.addRow(self._t("print.page_format"), self.format_combo)

        self.orientation_combo = QComboBox()
        self.orientation_combo.addItem(self._t("print.portrait"), PrintOrientation.PORTRAIT.value)
        self.orientation_combo.addItem(self._t("print.landscape"), PrintOrientation.LANDSCAPE.value)
        self.orientation_combo.setCurrentIndex(
            self.orientation_combo.findData(page.orientation.value)
        )
        self.orientation_combo.currentIndexChanged.connect(self._sync_paired_header_to_orientation)
        self.orientation_combo.currentIndexChanged.connect(self._refresh_action_summary)
        self.paper_layout.addRow(self._t("print.orientation"), self.orientation_combo)

        self.dimensions_widget = QWidget()
        dimensions = QHBoxLayout(self.dimensions_widget)
        dimensions.setContentsMargins(0, 0, 0, 0)
        self.width_input = self._dimension_input(page.custom_width_mm)
        self.height_input = self._dimension_input(page.custom_height_mm)
        dimensions.addWidget(QLabel(self._t("print.width_mm")))
        dimensions.addWidget(self.width_input)
        dimensions.addWidget(QLabel(self._t("print.height_mm")))
        dimensions.addWidget(self.height_input)
        self.paper_layout.addRow(
            self._t("print_center.custom_size"), self.dimensions_widget
        )

        self.scale_combo = QComboBox()
        self.scale_combo.addItem(self._t("print_center.scale_fit"), PrintScaleMode.FIT.value)
        self.scale_combo.addItem(
            self._t("print_center.scale_actual"), PrintScaleMode.ACTUAL_SIZE.value
        )
        scale_index = self.scale_combo.findData(page.scale_mode.value)
        self.scale_combo.setCurrentIndex(max(0, scale_index))
        self.scale_combo.currentIndexChanged.connect(self._update_enabled)
        self.paper_layout.addRow(self._t("print_center.scale_mode"), self.scale_combo)

        self.fit_columns_check = QCheckBox(self._t("print.fit_form_columns"))
        self.fit_columns_check.setChecked(page.fit_form_columns)
        self.fit_columns_check.setToolTip(self._t("print.fit_form_columns_tooltip"))
        self.paper_layout.addRow(self.fit_columns_check)

        self.continuation_overlap_input = self._continuation_input(page.continuation_overlap_mm)
        self.continuation_overlap_input.setToolTip(
            self._t("print_center.continuation_overlap_tooltip")
        )
        self.paper_layout.addRow(
            self._t("print_center.continuation_overlap"),
            self.continuation_overlap_input,
        )

        pagination_group = QGroupBox(self._t("print_center.pagination_group"))
        pagination_group.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum
        )
        self.pagination_layout = QFormLayout(pagination_group)
        self.range_combo = QComboBox()
        self.range_combo.addItem(
            self._t("print_center.range_current"), PrintRangeMode.CURRENT.value
        )
        self.range_combo.addItem(self._t("print_center.range_full"), PrintRangeMode.FULL.value)
        if selected_vertical_range is not None:
            self.range_combo.addItem(
                self._t("print_center.range_selection"),
                PrintRangeMode.SELECTION.value,
            )
        self.range_combo.addItem(self._t("print_center.range_custom"), PrintRangeMode.CUSTOM.value)
        requested_range = preferences.range_mode if supports_pagination else PrintRangeMode.CURRENT
        if requested_range is PrintRangeMode.SELECTION and selected_vertical_range is None:
            requested_range = PrintRangeMode.CURRENT
        range_index = self.range_combo.findData(requested_range.value)
        self.range_combo.setCurrentIndex(max(0, range_index))
        self.range_combo.setEnabled(supports_pagination)
        self.range_combo.currentIndexChanged.connect(self._update_pagination_enabled)
        self.pagination_layout.addRow(
            self._t("print_center.range_mode"), self.range_combo
        )

        default_span = preferences.units_per_page
        if default_span <= 0 and current_vertical_range is not None:
            default_span = abs(current_vertical_range[1] - current_vertical_range[0])
        self.units_per_page_input = self._axis_value_input(max(default_span, 1e-6))
        self.units_per_page_input.setSuffix(f" {self.vertical_unit}" if self.vertical_unit else "")
        self.auto_units_per_page_check = QCheckBox(self._t("common.auto"))
        self.auto_units_per_page_check.setChecked(preferences.auto_units_per_page)
        self.auto_units_per_page_check.toggled.connect(self._update_pagination_enabled)
        self.units_per_page_widget = QWidget()
        units_row = QHBoxLayout(self.units_per_page_widget)
        units_row.setContentsMargins(0, 0, 0, 0)
        units_row.setSpacing(10)
        units_row.addWidget(self.units_per_page_input, 1)
        units_row.addWidget(self.auto_units_per_page_check)
        self.pagination_layout.addRow(
            self._t("print_center.units_per_page"), self.units_per_page_widget
        )

        self.overlap_input = self._axis_value_input(preferences.overlap, allow_zero=True)
        self.overlap_input.setSuffix(f" {self.vertical_unit}" if self.vertical_unit else "")

        self.custom_range_widget = QWidget()
        custom_row = QHBoxLayout(self.custom_range_widget)
        custom_row.setContentsMargins(0, 0, 0, 0)
        custom_start_default = preferences.custom_start
        custom_end_default = preferences.custom_end
        if custom_start_default is None or custom_end_default is None:
            fallback = current_vertical_range or full_vertical_range or (0.0, 1.0)
            custom_start_default, custom_end_default = fallback
        self.custom_start_input = self._axis_value_input(custom_start_default, signed=True)
        self.custom_end_input = self._axis_value_input(custom_end_default, signed=True)
        custom_row.addWidget(QLabel(self._t("print_center.range_start")))
        custom_row.addWidget(self.custom_start_input)
        custom_row.addWidget(QLabel(self._t("print_center.range_end")))
        custom_row.addWidget(self.custom_end_input)
        self.pagination_layout.addRow(
            self._t("print_center.custom_range"), self.custom_range_widget
        )

        self.page_numbers_check = QCheckBox(self._t("print_center.show_page_numbers"))
        self.page_numbers_check.setChecked(preferences.show_page_numbers)
        self.page_range_check = QCheckBox(self._t("print_center.show_page_range"))
        self.page_range_check.setChecked(preferences.show_page_range)
        content_layout.addWidget(pagination_group)
        content_layout.addWidget(paper_group)
        content_layout.addWidget(header_group)

        self.composition_group = QGroupBox(
            self._t("print_center.composition_group")
        )
        composition_layout = QVBoxLayout(self.composition_group)
        composition_hint = QLabel(self._t("print_center.composition_hint"))
        composition_hint.setWordWrap(True)
        composition_layout.addWidget(composition_hint)
        self.track_print_tree = QTreeWidget()
        self.track_print_tree.setObjectName("print-center-track-composition")
        self.track_print_tree.setHeaderLabels(
            [
                self._t("print_center.composition_column"),
                self._t("print_center.composition_include"),
                self._t("print_center.composition_grid"),
                self._t("print_center.composition_screen"),
            ]
        )
        self.track_print_tree.setRootIsDecorated(False)
        self.track_print_tree.setAlternatingRowColors(True)
        self.track_print_tree.setMinimumHeight(116)
        self.track_print_tree.setAccessibleName(
            self._t("print_center.composition_group")
        )
        self.track_print_tree.itemChanged.connect(self._track_composition_changed)
        composition_layout.addWidget(self.track_print_tree)
        composition_actions = QHBoxLayout()
        self.include_all_tracks_button = QPushButton(
            self._t("print_center.composition_all")
        )
        self.include_all_tracks_button.clicked.connect(self._include_all_tracks)
        self.disable_all_grids_button = QPushButton(
            self._t("print_center.composition_no_grids")
        )
        self.disable_all_grids_button.clicked.connect(self._disable_all_grids)
        composition_actions.addWidget(self.include_all_tracks_button)
        composition_actions.addWidget(self.disable_all_grids_button)
        self.accept_variant_composition_button = QPushButton({
            AppLanguage.RU: "Принять состав",
            AppLanguage.KK: "Құрамды қабылдау",
            AppLanguage.EN: "Accept composition",
        }[language])
        self.accept_variant_composition_button.setObjectName("accept-variant-composition")
        self.accept_variant_composition_button.setToolTip({
            AppLanguage.RU: "Подтвердить текущие настройки дорожек выбранной печатной формы",
            AppLanguage.KK: "Таңдалған баспа пішімінің ағымдағы жол параметрлерін растау",
            AppLanguage.EN: "Confirm the current track settings of the selected print form",
        }[language])
        self.accept_variant_composition_button.setVisible(False)
        self.accept_variant_composition_button.clicked.connect(self._accept_variant_composition)
        composition_actions.addWidget(self.accept_variant_composition_button)
        composition_actions.addStretch(1)
        composition_layout.addLayout(composition_actions)
        depth_standard = QLabel(self._t("print_center.composition_depth_standard"))
        depth_standard.setObjectName("print-center-depth-standard")
        depth_standard.setWordWrap(True)
        composition_layout.addWidget(depth_standard)
        self._populate_track_composition()
        self.composition_group.setVisible(bool(self.track_print_options))
        content_layout.addWidget(self.composition_group)

        flag_labels = {
            AppLanguage.RU: ("Флажки со значениями", "Печатать выбранные флажки", "Выбрать все", "Снять все"),
            AppLanguage.KK: ("Мәндері бар белгілер", "Таңдалған белгілерді басып шығару", "Барлығын таңдау", "Барлығын алып тастау"),
            AppLanguage.EN: ("Value flags", "Print selected value flags", "Select all", "Clear all"),
        }[language]
        self.value_flags_group = QGroupBox(flag_labels[0])
        value_flags_layout = QVBoxLayout(self.value_flags_group)
        self.print_value_flags_check = QCheckBox(flag_labels[1])
        self.print_value_flags_check.setObjectName("print-center-value-flags-enabled")
        self.print_value_flags_check.setChecked(preferences.print_value_flags_enabled)
        self.print_value_flags_check.toggled.connect(self._refresh_action_summary)
        value_flags_layout.addWidget(self.print_value_flags_check)
        self.value_flags_tree = QTreeWidget()
        self.value_flags_tree.setObjectName("print-center-value-flags")
        self.value_flags_tree.setHeaderLabels([flag_labels[0]])
        self.value_flags_tree.setRootIsDecorated(False)
        self.value_flags_tree.setMinimumHeight(100)
        for flag_id, flag_label in self.value_flag_options:
            item = QTreeWidgetItem([flag_label])
            item.setData(0, Qt.ItemDataRole.UserRole, flag_id)
            item.setCheckState(0, Qt.CheckState.Checked if initial_value_flag_ids is None
                              or flag_id in initial_value_flag_ids else Qt.CheckState.Unchecked)
            self.value_flags_tree.addTopLevelItem(item)
        self.value_flags_tree.itemChanged.connect(self._track_composition_changed)
        value_flags_layout.addWidget(self.value_flags_tree)
        flag_actions = QHBoxLayout()
        self.select_all_value_flags_button = QPushButton(flag_labels[2])
        self.clear_value_flags_button = QPushButton(flag_labels[3])
        self.select_all_value_flags_button.clicked.connect(
            lambda: self._set_value_flags_checked(True)
        )
        self.clear_value_flags_button.clicked.connect(
            lambda: self._set_value_flags_checked(False)
        )
        flag_actions.addWidget(self.select_all_value_flags_button)
        flag_actions.addWidget(self.clear_value_flags_button)
        flag_actions.addStretch(1)
        value_flags_layout.addLayout(flag_actions)
        value_flags_layout.addWidget(QLabel({
            AppLanguage.RU: "После подтверждения индивидуальный выбор сохраняется в проекте.",
            AppLanguage.KK: "Растағаннан кейін жеке таңдау жобада сақталады.",
            AppLanguage.EN: "Confirming saves the individual selection in the project.",
        }[language]))
        self.value_flags_group.setVisible(bool(self.value_flag_options))
        content_layout.addWidget(self.value_flags_group)

        margins_group = QGroupBox(self._t("print_center.margins_group"))
        margins_layout = QGridLayout(margins_group)
        self.margin_left_input = self._margin_input(page.margin_left_mm)
        self.margin_top_input = self._margin_input(page.margin_top_mm)
        self.margin_right_input = self._margin_input(page.margin_right_mm)
        self.margin_bottom_input = self._margin_input(page.margin_bottom_mm)
        margin_controls = (
            (self._t("print_center.margin_left"), self.margin_left_input, 0, 0),
            (self._t("print_center.margin_top"), self.margin_top_input, 0, 2),
            (self._t("print_center.margin_right"), self.margin_right_input, 1, 0),
            (self._t("print_center.margin_bottom"), self.margin_bottom_input, 1, 2),
        )
        for label, control, row, column in margin_controls:
            margins_layout.addWidget(QLabel(label), row, column)
            margins_layout.addWidget(control, row, column + 1)

        page_details_group = QGroupBox(self._t("print_center.page_details_group"))
        page_details_layout = QFormLayout(page_details_group)
        page_details_layout.addRow(
            self._t("print_center.page_overlap"), self.overlap_input
        )
        page_details_layout.addRow(self.page_numbers_check)
        page_details_layout.addRow(self.page_range_check)

        self.unicode_status = QLabel(self._t("print_center.unicode_preflight_hint"))
        self.unicode_status.setWordWrap(True)
        self.unicode_status.setObjectName("print-center-unicode-status")

        hint = QLabel(self._t("print_center.hint"))
        hint.setWordWrap(True)
        hint.setObjectName("print-center-hint")

        self.advanced_content = QWidget()
        advanced_layout = QVBoxLayout(self.advanced_content)
        advanced_layout.setContentsMargins(0, 0, 0, 0)
        advanced_layout.setSpacing(10)
        advanced_layout.addWidget(page_details_group)
        advanced_layout.addWidget(margins_group)
        advanced_layout.addWidget(self.unicode_status)
        advanced_layout.addWidget(hint)
        self.advanced_content.setVisible(False)

        self.advanced_toggle = QToolButton()
        self.advanced_toggle.setObjectName("print-center-advanced-toggle")
        self.advanced_toggle.setText(self._t("print_center.advanced_group"))
        self.advanced_toggle.setToolButtonStyle(
            Qt.ToolButtonStyle.ToolButtonTextBesideIcon
        )
        self.advanced_toggle.setArrowType(Qt.ArrowType.RightArrow)
        self.advanced_toggle.setCheckable(True)
        self.advanced_toggle.toggled.connect(self._toggle_advanced)
        content_layout.addWidget(self.advanced_toggle)
        content_layout.addWidget(self.advanced_content)

        self.settings_scroll = QScrollArea()
        self.settings_scroll.setObjectName("print-center-settings-scroll")
        self.settings_scroll.setWidgetResizable(True)
        self.settings_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.settings_scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.settings_scroll.setWidget(content)
        root.addWidget(self.settings_scroll, 1)

        separator = QFrame()
        separator.setFrameShape(QFrame.Shape.HLine)
        separator.setFrameShadow(QFrame.Shadow.Sunken)
        root.addWidget(separator)

        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.preview_button = self.buttons.addButton(
            self._t("print_center.preview"), QDialogButtonBox.ButtonRole.ActionRole
        )
        self.preview_button.clicked.connect(self._preview)
        self.preview_button.setEnabled(preview_callback is not None)
        self.buttons.accepted.connect(self._accept_checked)
        self.buttons.rejected.connect(self.reject)
        self.ok_button = self.buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.cancel_button = self.buttons.button(QDialogButtonBox.StandardButton.Cancel)
        self.cancel_button.setText(self._t("common.cancel"))

        for button in (self.preview_button, self.ok_button, self.cancel_button):
            button.setMinimumHeight(36)
        self.ok_button.setObjectName("print-center-primary-action")
        self.ok_button.setProperty("uiRole", "primary")
        self.ok_button.setMinimumWidth(160)
        self.ok_button.setDefault(True)

        self.action_summary = QLabel()
        self.action_summary.setObjectName("print-center-action-summary")
        self.action_summary.setWordWrap(True)

        self.action_bar = QFrame()
        self.action_bar.setObjectName("print-center-action-bar")
        action_layout = QHBoxLayout(self.action_bar)
        action_layout.setContentsMargins(0, 0, 0, 0)
        action_layout.setSpacing(12)
        action_layout.addWidget(self.action_summary, 1)
        action_layout.addWidget(self.buttons)
        root.addWidget(self.action_bar)

        self._output_changed()
        self._update_enabled()
        self._update_pagination_enabled()
        if self.linked_variant_callback is not None:
            self.header_combo.currentIndexChanged.connect(self._sync_linked_variant)
            self.report_output_language.currentIndexChanged.connect(self._sync_linked_variant)
            self.orientation_combo.currentIndexChanged.connect(self._sync_linked_variant)
            self._sync_linked_variant()
        self.report_output_language.currentIndexChanged.connect(self._refresh_header_preview)
        self._apply_adaptive_size()

    def _t(self, key: str, **values: object) -> str:
        return self.localizer.text(key, **values)

    def _output_name(self, output: PrintOutputFormat) -> str:
        return self._t(f"print_center.output_{output.value}")

    def selected_output(self) -> PrintOutputFormat:
        if self.destination_tabs.currentIndex() == 0:
            return PrintOutputFormat.PRINTER
        return PrintOutputFormat(str(self.output_combo.currentData()))

    def page_settings(self) -> PrintPageSettings:
        return PrintPageSettings(
            page_format=PrintPageFormat(str(self.format_combo.currentData())),
            orientation=PrintOrientation(str(self.orientation_combo.currentData())),
            custom_width_mm=self.width_input.value(),
            custom_height_mm=self.height_input.value(),
            fit_form_columns=self.fit_columns_check.isChecked(),
            margin_left_mm=self.margin_left_input.value(),
            margin_top_mm=self.margin_top_input.value(),
            margin_right_mm=self.margin_right_input.value(),
            margin_bottom_mm=self.margin_bottom_input.value(),
            scale_mode=PrintScaleMode(str(self.scale_combo.currentData())),
            continuation_overlap_mm=self.continuation_overlap_input.value(),
        )

    def pagination_settings(self) -> PrintPaginationSettings:
        mode = PrintRangeMode(str(self.range_combo.currentData()))
        if not self.supports_pagination:
            mode = PrintRangeMode.CURRENT
        automatic = (
            self.auto_units_per_page_check.isChecked()
            and mode is not PrintRangeMode.CURRENT
            and PrintScaleMode(str(self.scale_combo.currentData())) is PrintScaleMode.FIT
            and PrintPageFormat(str(self.format_combo.currentData())) is not PrintPageFormat.ROLL
        )
        return PrintPaginationSettings(
            range_mode=mode,
            units_per_page=self.units_per_page_input.value(),
            auto_units_per_page=automatic,
            overlap=0.0 if automatic else self.overlap_input.value(),
            custom_start=self.custom_start_input.value() if mode is PrintRangeMode.CUSTOM else None,
            custom_end=self.custom_end_input.value() if mode is PrintRangeMode.CUSTOM else None,
            show_page_numbers=self.page_numbers_check.isChecked(),
            show_page_range=self.page_range_check.isChecked(),
        )

    def _report_output_language(self) -> AppLanguage:
        try:
            return AppLanguage(self.report_output_language.currentData())
        except (TypeError, ValueError):
            return self.localizer.language

    def preferences(self) -> PrintExportPreferences:
        output = self.selected_output()
        pagination = self.pagination_settings()
        return PrintExportPreferences(
            print_value_flags_enabled=self.print_value_flags_check.isChecked(),
            output_language=self._report_output_language(),
            output_format=output,
            dpi=self._dpi(),
            image_quality=self.quality_input.value(),
            range_mode=pagination.range_mode,
            units_per_page=pagination.units_per_page,
            auto_units_per_page=pagination.auto_units_per_page,
            overlap=pagination.overlap,
            custom_start=pagination.custom_start,
            custom_end=pagination.custom_end,
            show_page_numbers=pagination.show_page_numbers,
            show_page_range=pagination.show_page_range,
            header_placement=PrintHeaderPlacement(
                str(self.header_placement_combo.currentData())
            ),
            repeat_column_header_at_bottom=(self.repeat_column_header_check.isChecked()),
            header_template_id=(
                self._selected_header_template_id()
                if self._header_selection_explicit
                else None
            ),
            header_selection_explicit=self._header_selection_explicit,
            printer_name=self.selected_printer_name(),
            copy_count=self.copy_count_input.value(),
        )

    def job_settings(self, *, allow_missing_target: bool = False) -> PrintJobSettings:
        if self._linked_variant_error:
            raise ValueError(self._linked_variant_error)
        if self._variant_composition_error:
            raise ValueError(self._variant_composition_error)
        output = self.selected_output()
        target: Path | None = None
        if output.is_file:
            raw = self.path_input.text().strip()
            if not raw and not allow_missing_target:
                raise ValueError(self._t("print_center.choose_file_error"))
            if raw:
                target = Path(raw)
            elif allow_missing_target:
                target = Path.cwd() / f"{self.source_name}{output.suffix}"
            if target is not None and target.suffix.casefold() not in output.accepted_suffixes:
                target = target.with_suffix(output.suffix)
        return PrintJobSettings(
            output_language=self._report_output_language(),
            output_format=output,
            page=self.page_settings(),
            dpi=self._dpi(),
            image_quality=self.quality_input.value(),
            target=target,
            pagination=self.pagination_settings(),
            strict_unicode=True,
            header_template_id=self._selected_header_template_id(),
            header_placement=PrintHeaderPlacement(
                str(self.header_placement_combo.currentData())
            ),
            repeat_column_header_at_bottom=(self.repeat_column_header_check.isChecked()),
            printer_name=self.selected_printer_name(),
            copy_count=self.copy_count_input.value(),
            included_track_ids=self._included_track_ids(),
            grid_print_overrides=self._grid_print_overrides(),
            included_value_annotation_ids=self._included_value_annotation_ids(),
        )

    def _included_value_annotation_ids(self) -> tuple[str, ...] | None:
        if not self.value_flag_options:
            return None
        if not self.print_value_flags_check.isChecked():
            return ()
        return self.selected_value_annotation_ids()

    def selected_value_annotation_ids(self) -> tuple[str, ...]:
        return tuple(
            str(item.data(0, Qt.ItemDataRole.UserRole))
            for row in range(self.value_flags_tree.topLevelItemCount())
            if (item := self.value_flags_tree.topLevelItem(row)) is not None
            and item.checkState(0) is Qt.CheckState.Checked
        )

    def _set_value_flags_checked(self, checked: bool) -> None:
        self.value_flags_tree.blockSignals(True)
        try:
            for row in range(self.value_flags_tree.topLevelItemCount()):
                item = self.value_flags_tree.topLevelItem(row)
                if item is not None:
                    item.setCheckState(
                        0, Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked
                    )
        finally:
            self.value_flags_tree.blockSignals(False)
        self._refresh_action_summary()

    def _populate_track_composition(self) -> None:
        self.track_print_tree.blockSignals(True)
        try:
            self.track_print_tree.clear()
            for option in self.track_print_options:
                axes = " + ".join(
                    axis
                    for axis, enabled in (("X", option.grid_x), ("Y", option.grid_y))
                    if enabled
                ) or "—"
                item = QTreeWidgetItem([option.title, "", "", axes])
                item.setData(0, Qt.ItemDataRole.UserRole, option.track_id)
                item.setCheckState(
                    1,
                    Qt.CheckState.Checked if option.include else Qt.CheckState.Unchecked,
                )
                item.setCheckState(
                    2,
                    Qt.CheckState.Checked
                    if option.grid_print and (option.grid_x or option.grid_y)
                    else Qt.CheckState.Unchecked,
                )
                item.setToolTip(0, option.title)
                item.setToolTip(2, self._t("print_center.composition_grid_tooltip"))
                self.track_print_tree.addTopLevelItem(item)
            for column in range(self.track_print_tree.columnCount()):
                self.track_print_tree.resizeColumnToContents(column)
        finally:
            self.track_print_tree.blockSignals(False)

    def _included_track_ids(self) -> tuple[str, ...] | None:
        if not self.track_print_options:
            return None
        included = tuple(
            str(item.data(0, Qt.ItemDataRole.UserRole))
            for row in range(self.track_print_tree.topLevelItemCount())
            if (item := self.track_print_tree.topLevelItem(row)) is not None
            and item.checkState(1) == Qt.CheckState.Checked
        )
        if not included:
            raise ValueError(self._t("print_center.composition_empty_error"))
        return included

    def _grid_print_overrides(self) -> tuple[tuple[str, bool], ...]:
        if not self.track_print_options:
            return ()
        return tuple(
            (
                str(item.data(0, Qt.ItemDataRole.UserRole)),
                item.checkState(2) == Qt.CheckState.Checked,
            )
            for row in range(self.track_print_tree.topLevelItemCount())
            if (item := self.track_print_tree.topLevelItem(row)) is not None
        )

    def _track_composition_changed(
        self, _item: QTreeWidgetItem, _column: int
    ) -> None:
        self._refresh_action_summary()

    def _include_all_tracks(self) -> None:
        self.track_print_tree.blockSignals(True)
        try:
            for row in range(self.track_print_tree.topLevelItemCount()):
                item = self.track_print_tree.topLevelItem(row)
                if item is not None:
                    item.setCheckState(1, Qt.CheckState.Checked)
        finally:
            self.track_print_tree.blockSignals(False)
        self._refresh_action_summary()

    def _disable_all_grids(self) -> None:
        self.track_print_tree.blockSignals(True)
        try:
            for row in range(self.track_print_tree.topLevelItemCount()):
                item = self.track_print_tree.topLevelItem(row)
                if item is not None:
                    item.setCheckState(2, Qt.CheckState.Unchecked)
        finally:
            self.track_print_tree.blockSignals(False)
        self._refresh_action_summary()

    def selected_printer_name(self) -> str | None:
        raw = self.printer_combo.currentData()
        if not isinstance(raw, str) or not raw.strip():
            return None
        return raw.strip()

    def _set_printer_choices(
        self,
        choices: tuple[tuple[str, bool], ...],
        selected_name: str | None = None,
        *,
        use_default_placeholder: bool = False,
    ) -> None:
        current = selected_name or self.selected_printer_name()
        normalized = tuple(
            (str(name).strip(), bool(is_default))
            for name, is_default in choices
            if str(name).strip()
        )
        self.printer_combo.blockSignals(True)
        self.printer_combo.clear()
        if not normalized and use_default_placeholder:
            self.printer_combo.addItem(
                self._t("print_center.system_default_printer"), ""
            )
        elif not normalized:
            self.printer_combo.addItem(self._t("print_center.no_printers"), None)
        else:
            for name, is_default in normalized:
                label = (
                    self._t("print_center.default_printer", name=name)
                    if is_default
                    else name
                )
                self.printer_combo.addItem(label, name)
        selected_index = self.printer_combo.findData(current) if current else -1
        if selected_index < 0 and normalized:
            selected_index = next(
                (
                    index
                    for index, (_name, is_default) in enumerate(normalized)
                    if is_default
                ),
                0,
            )
        self.printer_combo.setCurrentIndex(max(0, selected_index))
        self.printer_combo.setEnabled(bool(normalized) or use_default_placeholder)
        self.printer_combo.blockSignals(False)
        self._printer_changed()

    def _set_header_choices(
        self,
        choices: tuple[tuple[str, str], ...],
        selected_id: str | None = None,
    ) -> None:
        current = selected_id
        if current is None:
            data = self.header_combo.currentData() if hasattr(self, "header_combo") else None
            current = str(data) if isinstance(data, str) else None
        self.header_combo.blockSignals(True)
        self.header_combo.clear()
        self.header_combo.addItem(
            {
                AppLanguage.RU: "Без печатной шапки",
                AppLanguage.KK: "Баспа тақырыбынсыз",
                AppLanguage.EN: "No print header",
            }[self.localizer.language],
            None,
        )
        for catalog_id, label in choices:
            self.header_combo.addItem(label, catalog_id)
        index = self.header_combo.findData(current) if current else 0
        self.header_combo.setCurrentIndex(max(0, index))
        self.header_combo.blockSignals(False)

    def _selected_header_template_id(self) -> str | None:
        raw = self.header_combo.currentData()
        return str(raw).strip() if isinstance(raw, str) and raw.strip() else None

    def _mark_header_selection_explicit(self, _index: int = -1) -> None:
        self._header_selection_explicit = True

    def _sync_paired_header_to_orientation(self, _index: int = -1) -> None:
        orientation = str(self.orientation_combo.currentData()).strip().casefold()
        current = self.header_combo.currentData()
        if not isinstance(current, str) or not current.strip():
            return
        # A form pair is only applicable while a member of that pair is
        # selected. It must never replace an unrelated custom header.
        paired_id = (
            self.paired_header_template_ids.get(orientation)
            if current in self.paired_header_template_ids.values()
            else None
        )
        if paired_id is None:
            paired_id = self._orientation_header_candidate(current, orientation)
        if paired_id is not None:
            index = self.header_combo.findData(paired_id)
            if index >= 0:
                self.header_combo.setCurrentIndex(index)
                return

        current_orientation = self.header_orientation_by_id.get(current.strip(), "both")
        if current_orientation not in {"portrait", "landscape"}:
            return
        restore_index = self.orientation_combo.findData(current_orientation)
        if restore_index >= 0:
            self.orientation_combo.blockSignals(True)
            self.orientation_combo.setCurrentIndex(restore_index)
            self.orientation_combo.blockSignals(False)
            self._refresh_action_summary()
        QMessageBox.information(
            self,
            self.windowTitle(),
            {
                AppLanguage.RU: (
                    "Для выбранной шапки нет явно связанной пары этой ориентации. "
                    "Текущая ориентация сохранена. Настройте парную шапку в каталоге."
                ),
                AppLanguage.KK: (
                    "Таңдалған тақырып үшін осы бағытта нақты байланыстырылған жұп жоқ. "
                    "Ағымдағы бағыт сақталды. Жұп тақырыпты каталогта баптаңыз."
                ),
                AppLanguage.EN: (
                    "The selected header has no explicitly paired layout for this orientation. "
                    "The current orientation was kept. Configure the paired header in the catalog."
                ),
            }[self.localizer.language],
        )

    def _sync_orientation_to_header(self, _index: int = -1) -> None:
        """Keep the A4 sheet and a fixed-orientation header on one contract."""

        catalog_id = self.header_combo.currentData()
        if not isinstance(catalog_id, str) or not catalog_id.strip():
            return
        orientation = self.header_orientation_by_id.get(catalog_id.strip(), "both")
        if orientation not in {"portrait", "landscape"}:
            return
        if self.orientation_combo.currentData() == orientation:
            return
        index = self.orientation_combo.findData(orientation)
        if index >= 0:
            # A header-driven orientation change must not call the inverse
            # page-driven pair selector and replace the user's chosen header.
            self.orientation_combo.blockSignals(True)
            try:
                self.orientation_combo.setCurrentIndex(index)
            finally:
                self.orientation_combo.blockSignals(False)
            self._refresh_action_summary()

    def _orientation_header_candidate(
        self,
        selected_id: str | None,
        orientation: str,
    ) -> str | None:
        """Return the current header only when its orientation contract permits it.

        Header pairing is explicit. Runtime code never infers siblings from IDs
        and never substitutes an unrelated header merely because its orientation
        happens to match the requested page.
        """

        if not isinstance(selected_id, str) or not selected_id.strip():
            return selected_id
        normalized_orientation = str(orientation).strip().casefold()
        if normalized_orientation not in {"portrait", "landscape"}:
            return None
        normalized_id = selected_id.strip()
        current_orientation = self.header_orientation_by_id.get(normalized_id, "both")
        if current_orientation in {normalized_orientation, "both", ""}:
            return normalized_id
        return None

    def _manage_headers(self) -> None:
        if self.manage_headers_callback is None:
            return
        current = self.header_combo.currentData()
        try:
            choices = self.manage_headers_callback()
        except (KeyError, RuntimeError, ValueError) as exc:
            QMessageBox.warning(self, self.windowTitle(), str(exc))
            return
        self._reload_header_catalog(
            str(current) if isinstance(current, str) else None, tuple(choices),
        )

    def _reload_header_catalog(
        self, selected_id: str | None, choices: tuple[tuple[str, str], ...] | None = None,
    ) -> None:
        # Catalog edits can add templates, change their orientation, or
        # remove the selected item. Refresh choices AND contracts together.
        if self.header_catalog_state_callback is not None:
            refreshed_choices, orientations = self.header_catalog_state_callback()
            choices = refreshed_choices
            self.header_orientation_by_id = {
                str(template_id).strip(): str(orientation).strip().casefold()
                for template_id, orientation in orientations.items()
                if str(template_id).strip()
            }
        if choices is not None:
            self.header_choices = tuple(choices)
        self._set_header_choices(self.header_choices, selected_id)
        self._sync_orientation_to_header()
        self._sync_linked_variant()
        self._refresh_header_preview()
        self._refresh_action_summary()

    def _snapshot_track_options(self) -> tuple[PrintTrackOption, ...]:
        options = {option.track_id: option for option in self.track_print_options}
        snapshot = []
        for row in range(self.track_print_tree.topLevelItemCount()):
            item = self.track_print_tree.topLevelItem(row)
            if item is None:
                continue
            option = options.get(str(item.data(0, Qt.ItemDataRole.UserRole)))
            if option is not None:
                snapshot.append(replace(
                    option, include=item.checkState(1) is Qt.CheckState.Checked,
                    grid_print=item.checkState(2) is Qt.CheckState.Checked,
                ))
        return tuple(snapshot)

    def _sync_linked_variant(self, _index: int | None = None) -> None:
        if self.linked_variant_callback is None or self._syncing_variant:
            return
        self._syncing_variant = True
        previous = self.linked_variant
        try:
            snapshot = self._snapshot_track_options()
            entry_choices = self._entry_track_options
            if previous is None:
                self._base_track_options = snapshot
            elif not self._variant_composition_error:
                self._variant_track_choices[previous.selection.form.form_id] = snapshot
            previous_review = self._variant_composition_error
            self._variant_composition_error = ""
            self._linked_variant_error = ""
            catalog_id = self._selected_header_template_id()
            try:
                linked = (
                    self.linked_variant_callback(
                        catalog_id, self._report_output_language(),
                        PrintOrientation(str(self.orientation_combo.currentData())),
                    ) if catalog_id else None
                )
            except (KeyError, RuntimeError, ValueError) as exc:
                linked = None
                self._linked_variant_error = str(exc)
            self.linked_variant = linked
            self.paired_header_template_ids = dict(
                linked.selection.form.print_header_template_ids
                if linked is not None else self._base_header_pairs
            )
            if linked is not None:
                selection = linked.selection
                cached = self._variant_track_choices.get(selection.form.form_id)
                self.track_print_options = cached if cached is not None else linked.track_options
                try:
                    if (
                        previous is not None
                        and previous.selection.form.form_id == selection.form.form_id
                        and previous_review
                    ):
                        self.track_print_options = snapshot
                        self._variant_composition_error = previous_review
                    elif (
                        previous is not None and not previous_review
                        and previous.selection.form.family_id == selection.form.family_id
                        and previous.selection.form.form_id != selection.form.form_id
                    ):
                        self.track_print_options = transfer_explicit_variant_track_options(
                            previous.track_definitions,
                            previous.track_options if cached is None else entry_choices,
                            snapshot, linked, language=self.localizer.language,
                            target_preferences=cached,
                        )
                    elif previous is None and linked.source_family_id == selection.form.family_id:
                        self.track_print_options = transfer_explicit_variant_track_options(
                            linked.source_track_definitions,
                            self._base_track_defaults if cached is None else entry_choices,
                            snapshot, linked, language=self.localizer.language,
                            target_preferences=cached,
                        )
                except ValueError as exc:
                    self._variant_composition_error = str(exc)
                for combo, value in (
                    (self.report_output_language, selection.language),
                    (self.orientation_combo, selection.orientation.value),
                ):
                    combo.blockSignals(True)
                    try:
                        combo.setCurrentIndex(combo.findData(value))
                    finally:
                        combo.blockSignals(False)
                self.report_output_language.setEnabled(not selection.header_language_fixed)
                self._refresh_linked_form_label()
            else:
                self.track_print_options = self._base_track_options
                self.report_output_language.setEnabled(True)
                self.linked_form_label.setText(self._linked_variant_error)
                self.linked_form_label.setVisible(bool(self._linked_variant_error))
            self.accept_variant_composition_button.setVisible(bool(self._variant_composition_error))
            same_form = (
                previous is None and linked is None
                or previous is not None and linked is not None
                and previous.selection.form.form_id == linked.selection.form.form_id
            )
            # Reopening/reloading the header catalog for the same form must
            # not make recent manual track edits look like entry defaults.
            if not same_form:
                self._entry_track_options = self.track_print_options
            self._populate_track_composition()
            self.composition_group.setVisible(bool(self.track_print_options))
            self._refresh_action_summary()
        finally:
            self._syncing_variant = False

    def _refresh_linked_form_label(self) -> None:
        if self.linked_variant is None:
            return
        text = {
            AppLanguage.RU: "Печатная форма: {name}",
            AppLanguage.KK: "Баспа пішіні: {name}",
            AppLanguage.EN: "Print form: {name}",
        }[self.localizer.language].format(name=self.linked_variant.selection.form.name)
        if self._variant_composition_error:
            text += "\n" + self._variant_composition_error
        self.linked_form_label.setText(text)
        self.linked_form_label.setVisible(True)

    def _accept_variant_composition(self) -> None:
        if self.linked_variant is None or not self._variant_composition_error:
            return
        self._variant_composition_error = ""
        self.accept_variant_composition_button.setVisible(False)
        self._refresh_linked_form_label()
        self._refresh_action_summary()

    def _refresh_header_preview(self, _index: int | None = None) -> None:
        raw = self.header_combo.currentData()
        catalog_id = str(raw) if isinstance(raw, str) and raw.strip() else None
        has_header = catalog_id is not None
        self.header_placement_combo.setEnabled(has_header)
        self.edit_header_button.setEnabled(
            has_header and self.edit_header_callback is not None
        )
        self.header_data_button.setEnabled(
            has_header and self.edit_header_data_callback is not None
        )
        preview_callback = self.header_preview_callback
        preview_available = catalog_id is not None and preview_callback is not None
        self.header_preview_toggle.setEnabled(preview_available)
        if catalog_id is None or preview_callback is None:
            self.header_preview_toggle.blockSignals(True)
            self.header_preview_toggle.setChecked(False)
            self.header_preview_toggle.blockSignals(False)
            self.header_preview_toggle.setText(
                self._t("print_center.header_preview_show")
            )
            self._set_header_preview_expanded(False)
            self.header_preview.setVisible(False)
            self.header_preview.clear()
            self.header_preview.setText(
                {
                    AppLanguage.RU: "Шапка не выбрана",
                    AppLanguage.KK: "Тақырып таңдалмады",
                    AppLanguage.EN: "No header selected",
                }[self.localizer.language]
            )
            return
        if not self.header_preview_toggle.isChecked():
            self.header_preview.setVisible(False)
            return
        self.header_preview.setVisible(True)
        try:
            pixmap = preview_callback(catalog_id)
        except (KeyError, RuntimeError, ValueError):
            pixmap = None
        if pixmap is None or pixmap.isNull():
            self._set_header_preview_expanded(False)
            self.header_preview.clear()
            self.header_preview.setText(
                {
                    AppLanguage.RU: "Предпросмотр недоступен",
                    AppLanguage.KK: "Алдын ала қарау қолжетімсіз",
                    AppLanguage.EN: "Preview unavailable",
                }[self.localizer.language]
            )
            return
        self._set_header_preview_expanded(True)
        target = QSize(max(240, self.header_preview.width() - 12), 152)
        self.header_preview.setPixmap(
            pixmap.scaled(
                target,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        )

    def _toggle_header_preview(self, expanded: bool) -> None:
        self.header_preview_toggle.setText(
            self._t(
                "print_center.header_preview_hide"
                if expanded
                else "print_center.header_preview_show"
            )
        )
        self.header_preview.setVisible(expanded)
        if expanded:
            self._refresh_header_preview()

    def _set_header_preview_expanded(self, expanded: bool) -> None:
        minimum = 132 if expanded else 68
        maximum = 180 if expanded else 68
        self.header_preview.setMinimumHeight(minimum)
        self.header_preview.setMaximumHeight(maximum)

    def _open_header_editor(self) -> None:
        self._edit_selected_header(self.edit_header_callback)

    def _open_header_data_editor(self) -> None:
        self._edit_selected_header(self.edit_header_data_callback)

    def _open_well_passport(self) -> None:
        if self.edit_well_passport_callback is None:
            return
        try:
            self.edit_well_passport_callback()
            self._refresh_header_preview()
        except (KeyError, RuntimeError, ValueError) as exc:
            QMessageBox.warning(self, self.windowTitle(), str(exc))

    def _edit_selected_header(self, callback: HeaderEditCallback | None) -> None:
        raw = self.header_combo.currentData()
        if not isinstance(raw, str) or not raw.strip() or callback is None:
            return
        try:
            selected = callback(raw)
            if selected is not None:
                self._header_selection_explicit = True
            self._reload_header_catalog(selected or raw)
        except (KeyError, RuntimeError, ValueError) as exc:
            QMessageBox.warning(self, self.windowTitle(), str(exc))

    def _dpi(self) -> int:
        data = self.dpi_combo.currentData()
        if isinstance(data, int) and self.dpi_combo.currentText().startswith(str(data)):
            return data
        text = self.dpi_combo.currentText().upper().replace("DPI", "").strip()
        try:
            return int(text)
        except ValueError as exc:
            raise ValueError(self._t("print_center.dpi_error")) from exc

    def _refresh_printers(self) -> None:
        if self.refresh_printers_callback is None:
            return
        current = self.selected_printer_name()
        try:
            choices = self.refresh_printers_callback()
        except (OSError, RuntimeError, ValueError) as exc:
            QMessageBox.warning(self, self.windowTitle(), str(exc))
            return
        self._set_printer_choices(tuple(choices), current)

    def _printer_changed(self, _value: int | None = None) -> None:
        if self.printer_combo.isEnabled():
            self.printer_status.setText(
                self._t("print_center.printer_ready")
            )
        else:
            self.printer_status.setText(self._t("print_center.no_printers_hint"))
        self._refresh_action_summary()

    def _refresh_action_summary(self, _value: int | None = None) -> None:
        if not hasattr(self, "action_summary"):
            return
        output = self.selected_output()
        if output is PrintOutputFormat.PRINTER:
            printer = self.printer_combo.currentText().strip()
            page_format = str(self.format_combo.currentText()).strip()
            orientation = str(self.orientation_combo.currentText()).strip()
            summary = self._t(
                    "print_center.printer_action_summary",
                    printer=printer,
                    copies=self.copy_count_input.value(),
                    format=page_format,
                    orientation=orientation,
                )
            composition = self._composition_summary()
            self.action_summary.setText(
                " · ".join(part for part in (summary, composition) if part)
            )
            return
        summary = f"{self._t('print_center.output')}: {self._output_name(output)}"
        composition = self._composition_summary()
        self.action_summary.setText(
            " · ".join(part for part in (summary, composition) if part)
        )

    def _composition_summary(self) -> str:
        if not self.track_print_options:
            return ""
        included = 0
        grids = 0
        for row in range(self.track_print_tree.topLevelItemCount()):
            item = self.track_print_tree.topLevelItem(row)
            if item is None or item.checkState(1) != Qt.CheckState.Checked:
                continue
            included += 1
            if item.checkState(2) == Qt.CheckState.Checked:
                grids += 1
        return self._t(
            "print_center.composition_summary",
            columns=included,
            grids=grids,
        )

    def _output_changed(self, _index: int | None = None) -> None:
        output = self.selected_output()
        file_enabled = output.is_file
        self.path_input.setEnabled(file_enabled)
        self.browse_button.setEnabled(file_enabled)
        file_output = PrintOutputFormat(str(self.output_combo.currentData()))
        dpi_visible = file_output is not PrintOutputFormat.SVG
        quality_visible = file_output in {
            PrintOutputFormat.JPEG,
            PrintOutputFormat.WEBP,
        }
        self.dpi_combo.setEnabled(dpi_visible)
        self.quality_input.setEnabled(quality_visible)
        self.file_output_layout.setRowVisible(self.dpi_combo, dpi_visible)
        self.file_output_layout.setRowVisible(self.quality_input, quality_visible)
        self.ok_button.setText(
            self._t("print_center.print")
            if output is PrintOutputFormat.PRINTER
            else self._t("print_center.export")
        )
        self.ok_button.setEnabled(file_enabled or self.printer_combo.isEnabled())
        self._refresh_action_summary()
        if file_enabled:
            current = Path(self.path_input.text()) if self.path_input.text().strip() else None
            if current is None:
                current = Path.cwd() / f"{self.source_name}{output.suffix}"
            elif current.suffix.casefold() not in output.accepted_suffixes:
                current = current.with_suffix(output.suffix)
            self.path_input.setText(str(current))

    def _apply_adaptive_size(self) -> None:
        screen = self.screen()
        if screen is None:
            preferred = QSize(900, 760)
        else:
            available = screen.availableGeometry()
            preferred = QSize(
                min(960, max(600, int(available.width() * 0.72))),
                min(860, max(480, int(available.height() * 0.82))),
            )
        fit_window_to_screen(
            self,
            preferred=preferred,
            minimum=QSize(600, 480),
        )

    def _update_enabled(self, _index: int | None = None) -> None:
        selected = PrintPageFormat(str(self.format_combo.currentData()))
        scale_mode = PrintScaleMode(str(self.scale_combo.currentData()))
        custom_size = selected in {PrintPageFormat.CUSTOM, PrintPageFormat.ROLL}
        self.width_input.setEnabled(custom_size)
        self.height_input.setEnabled(selected is PrintPageFormat.CUSTOM)
        self.orientation_combo.setEnabled(selected is not PrintPageFormat.ROLL)
        self.fit_columns_check.setEnabled(scale_mode is PrintScaleMode.FIT)
        self.continuation_overlap_input.setEnabled(scale_mode is PrintScaleMode.ACTUAL_SIZE)
        self.paper_layout.setRowVisible(self.dimensions_widget, custom_size)
        self.paper_layout.setRowVisible(
            self.continuation_overlap_input,
            scale_mode is PrintScaleMode.ACTUAL_SIZE,
        )
        if hasattr(self, "range_combo"):
            self._update_pagination_enabled()

    def _update_pagination_enabled(self, _index: int | None = None) -> None:
        mode = PrintRangeMode(str(self.range_combo.currentData()))
        multipage = self.supports_pagination and mode is not PrintRangeMode.CURRENT
        custom = self.supports_pagination and mode is PrintRangeMode.CUSTOM
        scale_mode = PrintScaleMode(str(self.scale_combo.currentData()))
        page_format = PrintPageFormat(str(self.format_combo.currentData()))
        auto_available = (
            multipage
            and scale_mode is PrintScaleMode.FIT
            and page_format is not PrintPageFormat.ROLL
        )
        automatic = auto_available and self.auto_units_per_page_check.isChecked()
        self.auto_units_per_page_check.setEnabled(auto_available)
        self.units_per_page_input.setEnabled(multipage and not automatic)
        # The disabled 50 m input is not the calculated automatic interval.
        self.units_per_page_input.setVisible(not automatic)
        self.overlap_input.setEnabled(multipage and not automatic)
        self.custom_start_input.setEnabled(custom)
        self.custom_end_input.setEnabled(custom)
        self.page_range_check.setEnabled(self.supports_pagination)
        self.pagination_layout.setRowVisible(self.units_per_page_widget, multipage)
        self.pagination_layout.setRowVisible(self.custom_range_widget, custom)

    def _toggle_advanced(self, expanded: bool) -> None:
        self.advanced_toggle.setArrowType(
            Qt.ArrowType.DownArrow if expanded else Qt.ArrowType.RightArrow
        )
        self.advanced_content.setVisible(expanded)

    def _browse(self) -> None:
        output = self.selected_output()
        if not output.is_file:
            return
        filename, _ = QFileDialog.getSaveFileName(
            self,
            self._t("print_center.choose_file"),
            self.path_input.text(),
            output.file_filter,
        )
        if filename:
            target = Path(filename)
            if target.suffix.casefold() not in output.accepted_suffixes:
                target = target.with_suffix(output.suffix)
            self.path_input.setText(str(target))

    def _preview(self) -> None:
        if self.preview_callback is None:
            return
        try:
            self.preview_callback(self.job_settings(allow_missing_target=True))
        except (OSError, RuntimeError, ValueError) as exc:
            QMessageBox.warning(self, self.windowTitle(), str(exc))

    def _accept_checked(self) -> None:
        try:
            if (
                self.selected_output() is PrintOutputFormat.PRINTER
                and not self.printer_combo.isEnabled()
            ):
                raise ValueError(self._t("print_center.no_printers_error"))
            job = self.job_settings()
            if (
                job.output_format is PrintOutputFormat.PRINTER
                and self.validate_printer_callback is not None
            ):
                self.validate_printer_callback(job)
        except (OSError, RuntimeError, ValueError) as exc:
            QMessageBox.warning(self, self.windowTitle(), str(exc))
            return
        self.accept()

    @staticmethod
    def _dimension_input(value: float) -> QDoubleSpinBox:
        control = QDoubleSpinBox()
        control.setRange(25.0, 5000.0)
        control.setDecimals(1)
        control.setSuffix(" mm")
        control.setValue(value)
        return control

    @staticmethod
    def _continuation_input(value: float) -> QDoubleSpinBox:
        control = QDoubleSpinBox()
        control.setRange(0.0, 50.0)
        control.setDecimals(1)
        control.setSuffix(" mm")
        control.setValue(value)
        return control

    @staticmethod
    def _margin_input(value: float) -> QDoubleSpinBox:
        control = QDoubleSpinBox()
        control.setRange(0.0, 100.0)
        control.setDecimals(1)
        control.setSuffix(" mm")
        control.setValue(value)
        return control

    @staticmethod
    def _axis_value_input(
        value: float,
        *,
        allow_zero: bool = False,
        signed: bool = False,
    ) -> QDoubleSpinBox:
        control = QDoubleSpinBox()
        minimum = -1e12 if signed else (0.0 if allow_zero else 1e-6)
        control.setRange(minimum, 1e12)
        control.setDecimals(6)
        control.setValue(float(value))
        return control


def _safe_file_stem(value: str) -> str:
    cleaned = "".join(
        character if character.isalnum() or character in "-_" else "_" for character in value
    )
    return cleaned.strip("_-")[:120] or "visualization"
