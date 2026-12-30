import re
from pathlib import Path

import pytest

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QImageReader
from PySide6.QtWidgets import QDialog, QLabel

from geoworkbench.data.visualization_export import export_widget_page_image
from geoworkbench.printing.page_settings import PrintOrientation, PrintPageSettings
from geoworkbench.printing.print_job import (
    PrintExportPreferences,
    PrintHeaderPlacement,
    PrintJobSettings,
    PrintOutputFormat,
    PrintTrackOption,
    available_output_formats,
)
from geoworkbench.services.localization import AppLanguage
from geoworkbench.ui.print_center_dialog import PrintCenterDialog



def test_print_center_uses_shared_palette_aware_presentation_contract(qapp) -> None:
    source = Path("src/geoworkbench/ui/print_center_dialog.py").read_text(
        encoding="utf-8"
    )

    assert ".setStyleSheet(" not in source
    assert re.search(r"#[0-9a-fA-F]{3,8}\b", source) is None
    assert 'self.ok_button.setProperty("uiRole", "primary")' in source
    assert (
        'column_header_title.setObjectName("print-center-column-header-title")'
        in source
    )
    assert 'depth_standard.setObjectName("print-center-depth-standard")' in source

    dialog = PrintCenterDialog(language=AppLanguage.EN)
    assert dialog.ok_button.property("uiRole") == "primary"
    assert dialog.header_preview.objectName() == "print-center-header-preview"
    assert dialog.action_summary.objectName() == "print-center-action-summary"
    dialog.close()

def test_universal_output_formats_include_printer_pdf_and_common_images(qapp) -> None:
    formats = set(available_output_formats())

    assert PrintOutputFormat.PRINTER in formats
    assert PrintOutputFormat.PDF in formats
    assert PrintOutputFormat.PNG in formats
    assert PrintOutputFormat.JPEG in formats
    assert PrintOutputFormat.BMP in formats
    assert PrintOutputFormat.SVG in formats


def test_print_center_builds_a4_landscape_jpeg_job(qapp, tmp_path) -> None:
    dialog = PrintCenterDialog(
        initial_page=PrintPageSettings(
            orientation=PrintOrientation.LANDSCAPE,
            margin_left_mm=8.0,
            margin_top_mm=9.0,
            margin_right_mm=10.0,
            margin_bottom_mm=11.0,
        ),
        initial_preferences=PrintExportPreferences(
            output_format=PrintOutputFormat.JPEG,
            dpi=300,
            image_quality=88,
        ),
        language=AppLanguage.EN,
        source_name="Gas Ratio form",
    )
    dialog.path_input.setText(str(tmp_path / "gas-ratio.jpeg"))

    job = dialog.job_settings()

    assert job.output_format is PrintOutputFormat.JPEG
    assert job.target == tmp_path / "gas-ratio.jpeg"
    assert job.page.orientation is PrintOrientation.LANDSCAPE
    assert job.page.fit_form_columns is True
    assert job.page.margin_left_mm == 8.0
    assert job.page.margin_bottom_mm == 11.0
    assert job.dpi == 300
    assert job.image_quality == 88
    assert dialog.ok_button.text() == "Export"
    dialog.close()


def test_print_center_switches_to_physical_printer_without_file(qapp) -> None:
    dialog = PrintCenterDialog(
        language=AppLanguage.RU,
        initial_preferences=PrintExportPreferences(
            printer_name="Engineering Plotter",
            copy_count=3,
        ),
        printer_choices=(
            ("Office Printer", False),
            ("Engineering Plotter", True),
        ),
    )
    dialog.destination_tabs.setCurrentIndex(0)

    job = dialog.job_settings()
    preferences = dialog.preferences()

    assert job.output_format is PrintOutputFormat.PRINTER
    assert job.target is None
    assert job.printer_name == "Engineering Plotter"
    assert job.copy_count == 3
    assert not dialog.path_input.isEnabled()
    assert dialog.ok_button.text() == "Печатать"
    assert preferences.output_format is PrintOutputFormat.PRINTER
    assert preferences.printer_name == "Engineering Plotter"
    assert preferences.copy_count == 3
    assert "Engineering Plotter" in dialog.action_summary.text()
    assert "3 экз." in dialog.action_summary.text()
    dialog.close()


def test_print_center_disables_direct_print_when_no_printer_is_available(qapp) -> None:
    dialog = PrintCenterDialog(
        language=AppLanguage.RU,
        printer_choices=(),
    )

    assert not dialog.printer_combo.isEnabled()
    assert not dialog.ok_button.isEnabled()
    assert "драйвер" in dialog.printer_status.text()
    dialog.close()


def test_print_center_refreshes_printer_list_and_keeps_direct_flow(qapp) -> None:
    dialog = PrintCenterDialog(
        language=AppLanguage.RU,
        printer_choices=(("Old Printer", True),),
        refresh_printers_callback=lambda: (("Engineering Plotter", True),),
    )

    dialog.refresh_printers_button.click()

    assert dialog.selected_printer_name() == "Engineering Plotter"
    assert dialog.ok_button.isEnabled()
    assert "Engineering Plotter" in dialog.action_summary.text()
    dialog.close()


def test_print_center_validates_selected_printer_before_accepting(qapp) -> None:
    captured: list[PrintJobSettings] = []
    dialog = PrintCenterDialog(
        language=AppLanguage.RU,
        printer_choices=(("Engineering Plotter", True),),
        validate_printer_callback=captured.append,
    )

    dialog._accept_checked()

    assert dialog.result() == QDialog.DialogCode.Accepted
    assert len(captured) == 1
    assert captured[0].printer_name == "Engineering Plotter"
    dialog.close()


def test_print_center_separates_printer_and_file_destinations(qapp) -> None:
    dialog = PrintCenterDialog(language=AppLanguage.RU)

    assert dialog.destination_tabs.currentIndex() == 0
    assert dialog.selected_output() is PrintOutputFormat.PRINTER
    dialog.destination_tabs.setCurrentIndex(1)

    assert dialog.selected_output() is PrintOutputFormat.PDF
    assert dialog.path_input.isEnabled()
    assert dialog.ok_button.text() == "Экспортировать"
    dialog.close()


def test_print_center_keeps_primary_action_visible_in_short_window(qapp) -> None:
    dialog = PrintCenterDialog(language=AppLanguage.RU, source_name="Планшет")
    dialog.resize(640, 480)
    dialog.show()
    qapp.processEvents()

    button_bottom = dialog.ok_button.mapTo(
        dialog, QPoint(0, dialog.ok_button.height())
    ).y()

    assert dialog.settings_scroll.verticalScrollBar().maximum() > 0
    assert dialog.ok_button.isVisibleTo(dialog)
    assert button_bottom <= dialog.contentsRect().bottom() + 1
    assert dialog.settings_scroll.geometry().bottom() < dialog.action_bar.geometry().top()
    assert dialog.ok_button.objectName() == "print-center-primary-action"
    assert "Системный принтер" in dialog.action_summary.text()
    assert "1 экз." in dialog.action_summary.text()
    assert dialog.ok_button.text() == "Печатать"
    assert dialog.header_preview.maximumHeight() == 68
    screen = dialog.screen()
    assert screen is not None
    available = screen.availableGeometry()
    assert dialog.minimumWidth() <= dialog.width() <= available.width()
    assert dialog.minimumHeight() <= dialog.height() <= available.height()
    dialog.close()


def test_print_center_switches_paired_header_with_a4_orientation(qapp) -> None:
    portrait = "factory-header:a4_technology_portrait"
    landscape = "factory-header:a4_technology_landscape"
    dialog = PrintCenterDialog(
        language=AppLanguage.RU,
        header_choices=((portrait, "Portrait"), (landscape, "Landscape")),
        paired_header_template_ids={
            "portrait": portrait,
            "landscape": landscape,
        },
    )

    assert dialog.header_combo.currentData() == portrait
    dialog.orientation_combo.setCurrentIndex(
        dialog.orientation_combo.findData(PrintOrientation.LANDSCAPE.value)
    )

    assert dialog.header_combo.currentData() == landscape
    dialog.header_placement_combo.setCurrentIndex(
        dialog.header_placement_combo.findData(PrintHeaderPlacement.FIRST_PAGE.value)
    )

    assert dialog.job_settings().header_placement is PrintHeaderPlacement.FIRST_PAGE
    dialog.close()


def test_print_center_fixed_header_controls_initial_orientation_without_guessing(
    qapp,
) -> None:
    portrait = "customer-header-portrait"
    unrelated_landscape = "unrelated-landscape"
    dialog = PrintCenterDialog(
        language=AppLanguage.RU,
        initial_page=PrintPageSettings(orientation=PrintOrientation.LANDSCAPE),
        header_choices=(
            (portrait, "Customer portrait"),
            (unrelated_landscape, "Unrelated landscape"),
        ),
        initial_header_template_id=portrait,
        header_orientation_by_id={
            portrait: "portrait",
            unrelated_landscape: "landscape",
        },
    )

    assert dialog.header_combo.currentData() == portrait
    assert dialog.orientation_combo.currentData() == PrintOrientation.PORTRAIT.value
    assert dialog.header_combo.currentData() != unrelated_landscape

    dialog.header_combo.setCurrentIndex(0)
    dialog.orientation_combo.setCurrentIndex(
        dialog.orientation_combo.findData(PrintOrientation.LANDSCAPE.value)
    )

    assert dialog.header_combo.currentData() is None
    assert dialog.orientation_combo.currentData() == PrintOrientation.LANDSCAPE.value
    dialog.close()


def test_print_center_can_repeat_column_header_at_bottom(qapp, tmp_path) -> None:
    dialog = PrintCenterDialog(
        initial_preferences=PrintExportPreferences(repeat_column_header_at_bottom=True)
    )
    dialog.path_input.setText(str(tmp_path / "repeat.pdf"))

    job = dialog.job_settings()
    preferences = dialog.preferences()

    assert job.repeat_column_header_at_bottom is True
    assert preferences.repeat_column_header_at_bottom is True
    dialog.close()


def test_print_center_controls_tablet_columns_and_print_grids(qapp, tmp_path) -> None:
    dialog = PrintCenterDialog(
        language=AppLanguage.RU,
        track_print_options=(
            PrintTrackOption("depth", "Глубина", grid_print=False, grid_x=False),
            PrintTrackOption("gas", "Газ", grid_print=True),
        ),
    )
    dialog.destination_tabs.setCurrentIndex(1)
    dialog.path_input.setText(str(tmp_path / "tablet.pdf"))

    depth_item = dialog.track_print_tree.topLevelItem(0)
    gas_item = dialog.track_print_tree.topLevelItem(1)
    assert depth_item is not None
    assert gas_item is not None
    depth_item.setCheckState(1, Qt.CheckState.Unchecked)
    gas_item.setCheckState(2, Qt.CheckState.Unchecked)

    job = dialog.job_settings()

    assert job.included_track_ids == ("gas",)
    assert job.grid_print_overrides == (("depth", False), ("gas", False))
    assert "колонок: 1" in dialog.action_summary.text()
    assert "сеток: 0" in dialog.action_summary.text()
    dialog.show()
    qapp.processEvents()
    assert dialog.composition_group.isVisibleTo(dialog) is True
    dialog.close()


def test_print_center_requires_one_tablet_column(qapp, tmp_path) -> None:
    dialog = PrintCenterDialog(
        track_print_options=(PrintTrackOption("gas", "Gas"),),
    )
    dialog.destination_tabs.setCurrentIndex(1)
    dialog.path_input.setText(str(tmp_path / "tablet.pdf"))
    item = dialog.track_print_tree.topLevelItem(0)
    assert item is not None
    item.setCheckState(1, Qt.CheckState.Unchecked)

    try:
        dialog.job_settings()
    except ValueError as exc:
        assert "at least one" in str(exc).casefold() or "хотя бы" in str(exc).casefold()
    else:
        raise AssertionError("Empty tablet print composition must be rejected")
    dialog.close()


def test_page_raster_export_writes_a4_png_and_jpeg(qapp, tmp_path) -> None:
    widget = QLabel("Universal print center")
    widget.resize(640, 360)
    widget.show()
    qapp.processEvents()
    settings = PrintPageSettings(
        orientation=PrintOrientation.PORTRAIT,
        margin_left_mm=10.0,
        margin_top_mm=10.0,
        margin_right_mm=10.0,
        margin_bottom_mm=10.0,
    )

    png = export_widget_page_image(
        widget,
        tmp_path / "page.png",
        output_format=PrintOutputFormat.PNG,
        page_settings=settings,
        dpi=96,
    )
    jpg = export_widget_page_image(
        widget,
        tmp_path / "page.jpg",
        output_format=PrintOutputFormat.JPEG,
        page_settings=settings,
        dpi=96,
        quality=85,
    )

    expected = settings.page_pixel_size(widget.width(), widget.height(), 96)
    for path in (png, jpg):
        reader = QImageReader(str(path))
        assert reader.canRead()
        assert reader.size() == expected
        assert path.stat().st_size > 100
    widget.close()


def test_print_job_normalizes_jpeg_and_tiff_extensions(tmp_path) -> None:
    jpeg = PrintJobSettings(
        output_format=PrintOutputFormat.JPEG,
        target=tmp_path / "report.png",
    )
    tiff = PrintJobSettings(
        output_format=PrintOutputFormat.TIFF,
        target=tmp_path / "report",
    )

    assert jpeg.normalized_target() == tmp_path / "report.jpg"
    assert tiff.normalized_target() == tmp_path / "report.tiff"


def test_every_available_raster_format_can_be_written(qapp, tmp_path) -> None:
    widget = QLabel("All raster formats")
    widget.resize(320, 180)
    widget.show()
    qapp.processEvents()
    settings = PrintPageSettings()

    raster_formats = [item for item in available_output_formats() if item.is_raster]
    assert PrintOutputFormat.PNG in raster_formats
    assert PrintOutputFormat.JPEG in raster_formats
    for output in raster_formats:
        target = tmp_path / f"page{output.suffix}"
        export_widget_page_image(
            widget,
            target,
            output_format=output,
            page_settings=settings,
            dpi=72,
            quality=80,
        )
        reader = QImageReader(str(target))
        assert reader.canRead(), f"{output.value}: {reader.errorString()}"
        assert reader.size() == settings.page_pixel_size(widget.width(), widget.height(), 72)
    widget.close()


def test_print_center_auto_interval_disables_manual_span_and_overlap(qapp) -> None:
    from geoworkbench.printing.pagination import PrintRangeMode

    dialog = PrintCenterDialog(
        initial_page=PrintPageSettings(orientation=PrintOrientation.LANDSCAPE),
        initial_preferences=PrintExportPreferences(
            range_mode=PrintRangeMode.FULL,
            units_per_page=50.0,
            auto_units_per_page=True,
            overlap=5.0,
        ),
        supports_pagination=True,
        current_vertical_range=(0.0, 50.0),
        full_vertical_range=(0.0, 2000.0),
        vertical_unit="m",
    )

    assert dialog.auto_units_per_page_check.isChecked()
    assert not dialog.units_per_page_input.isEnabled()
    assert not dialog.overlap_input.isEnabled()
    pagination = dialog.pagination_settings()
    assert pagination.auto_units_per_page is True
    assert pagination.units_per_page == 50.0
    assert pagination.overlap == 0.0
    assert dialog.preferences().auto_units_per_page is True
    dialog.close()



@pytest.mark.parametrize("language", list(AppLanguage))
def test_long_masterlog_defaults_to_auto_without_showing_stale_50_m(qapp, language) -> None:
    from geoworkbench.printing.pagination import PrintRangeMode

    dialog = PrintCenterDialog(
        language=language,
        supports_pagination=True,
        full_vertical_range=(0.0, 28750.0),
        current_vertical_range=(0.0, 100.0),
        vertical_unit="m",
    )
    dialog.range_combo.setCurrentIndex(
        dialog.range_combo.findData(PrintRangeMode.FULL.value)
    )
    dialog.show()
    qapp.processEvents()
    assert dialog.auto_units_per_page_check.isChecked()
    assert dialog.pagination_settings().auto_units_per_page is True
    assert dialog.units_per_page_input.isHidden()
    assert dialog.page_settings().effective_fit_form_columns is True

    dialog.auto_units_per_page_check.setChecked(False)
    assert dialog.units_per_page_input.isVisibleTo(dialog)
    assert dialog.units_per_page_input.value() == 50.0
    assert dialog.pagination_settings().auto_units_per_page is False
    dialog.close()


def test_roll_media_never_serializes_unavailable_automatic_pagination(qapp) -> None:
    from geoworkbench.printing.page_settings import PrintPageFormat
    from geoworkbench.printing.pagination import PrintRangeMode

    dialog = PrintCenterDialog(
        supports_pagination=True,
        full_vertical_range=(0.0, 1000.0),
    )
    dialog.range_combo.setCurrentIndex(
        dialog.range_combo.findData(PrintRangeMode.FULL.value)
    )
    dialog.format_combo.setCurrentIndex(
        dialog.format_combo.findData(PrintPageFormat.ROLL.value)
    )
    assert dialog.auto_units_per_page_check.isEnabled() is False
    assert dialog.pagination_settings().auto_units_per_page is False
    dialog.close()



def test_print_center_missing_fixed_header_pair_reverts_orientation_and_informs(
    qapp, monkeypatch
) -> None:
    portrait = "customer-header-portrait"
    unrelated_landscape = "unrelated-landscape"
    messages: list[str] = []
    monkeypatch.setattr(
        "geoworkbench.ui.print_center_dialog.QMessageBox.information",
        lambda _parent, _title, message: messages.append(message),
    )
    dialog = PrintCenterDialog(
        language=AppLanguage.EN,
        initial_page=PrintPageSettings(orientation=PrintOrientation.PORTRAIT),
        header_choices=(
            (portrait, "Customer portrait"),
            (unrelated_landscape, "Unrelated landscape"),
        ),
        initial_header_template_id=portrait,
        header_orientation_by_id={
            portrait: "portrait",
            unrelated_landscape: "landscape",
        },
    )

    dialog.orientation_combo.setCurrentIndex(
        dialog.orientation_combo.findData(PrintOrientation.LANDSCAPE.value)
    )

    assert dialog.orientation_combo.currentData() == PrintOrientation.PORTRAIT.value
    assert dialog.header_combo.currentData() == portrait
    assert dialog.header_combo.currentData() != unrelated_landscape
    assert messages
    assert "explicitly paired" in messages[-1]
    dialog.close()


def test_print_center_universal_header_survives_orientation_change(qapp) -> None:
    universal = "customer-header-universal"
    dialog = PrintCenterDialog(
        language=AppLanguage.EN,
        initial_page=PrintPageSettings(orientation=PrintOrientation.PORTRAIT),
        header_choices=((universal, "Universal"),),
        initial_header_template_id=universal,
        header_orientation_by_id={universal: "both"},
    )

    dialog.orientation_combo.setCurrentIndex(
        dialog.orientation_combo.findData(PrintOrientation.LANDSCAPE.value)
    )

    assert dialog.orientation_combo.currentData() == PrintOrientation.LANDSCAPE.value
    assert dialog.header_combo.currentData() == universal
    dialog.close()



def test_print_center_restores_explicit_header_preference_over_form_default(qapp) -> None:
    form_header = "factory-header:a4_technology_portrait"
    explicit_header = "customer-header"
    dialog = PrintCenterDialog(
        language=AppLanguage.EN,
        initial_preferences=PrintExportPreferences(
            header_template_id=explicit_header,
            header_selection_explicit=True,
        ),
        header_choices=(
            (form_header, "Form default"),
            (explicit_header, "Customer header"),
        ),
        initial_header_template_id=form_header,
        header_orientation_by_id={
            form_header: "portrait",
            explicit_header: "both",
        },
    )

    assert dialog.header_combo.currentData() == explicit_header
    preferences = dialog.preferences()
    assert preferences.header_selection_explicit is True
    assert preferences.header_template_id == explicit_header
    dialog.close()


def test_print_center_explicit_no_header_survives_form_default_and_orientation(qapp) -> None:
    portrait = "factory-header:a4_technology_portrait"
    landscape = "factory-header:a4_technology_landscape"
    dialog = PrintCenterDialog(
        language=AppLanguage.RU,
        initial_page=PrintPageSettings(orientation=PrintOrientation.PORTRAIT),
        initial_preferences=PrintExportPreferences(
            header_selection_explicit=True,
        ),
        header_choices=((portrait, "Portrait"), (landscape, "Landscape")),
        initial_header_template_id=portrait,
        paired_header_template_ids={
            "portrait": portrait,
            "landscape": landscape,
        },
    )

    assert dialog.header_combo.currentData() is None
    dialog.orientation_combo.setCurrentIndex(
        dialog.orientation_combo.findData(PrintOrientation.LANDSCAPE.value)
    )

    assert dialog.header_combo.currentData() is None
    preferences = dialog.preferences()
    assert preferences.header_selection_explicit is True
    assert preferences.header_template_id is None
    dialog.close()


def test_print_center_manual_no_header_choice_becomes_explicit(qapp) -> None:
    header = "factory-header:a4_technology_portrait"
    dialog = PrintCenterDialog(
        language=AppLanguage.EN,
        header_choices=((header, "Portrait"),),
        initial_header_template_id=header,
    )

    assert dialog.header_combo.currentData() == header
    assert dialog.preferences().header_selection_explicit is False

    dialog.header_combo.setCurrentIndex(0)

    preferences = dialog.preferences()
    assert preferences.header_selection_explicit is True
    assert preferences.header_template_id is None
    dialog.close()


@pytest.mark.parametrize("language", (AppLanguage.RU, AppLanguage.KK, AppLanguage.EN))
def test_selected_fixed_header_wins_over_unrelated_form_pair(qapp, language):
    pair = {"portrait": "form-portrait", "landscape": "form-landscape"}
    custom = "customer-landscape"
    choices = tuple((item, item) for item in (*pair.values(), custom))
    orientations = {pair["portrait"]: "portrait", pair["landscape"]: "landscape",
                    custom: "landscape"}
    dialog = PrintCenterDialog(language=language, header_choices=choices,
                               paired_header_template_ids=pair,
                               header_orientation_by_id=orientations)
    try:
        dialog.header_combo.setCurrentIndex(dialog.header_combo.findData(custom))
        assert dialog.header_combo.currentData() == custom
        assert dialog.job_settings(allow_missing_target=True).page.orientation is PrintOrientation.LANDSCAPE
    finally:
        dialog.close()
    explicit = PrintExportPreferences(header_template_id=custom, header_selection_explicit=True)
    dialog = PrintCenterDialog(language=language, initial_preferences=explicit,
                               header_choices=choices, paired_header_template_ids=pair,
                               header_orientation_by_id=orientations)
    try:
        assert dialog.header_combo.currentData() == custom
        assert dialog.job_settings(allow_missing_target=True).page.orientation is PrintOrientation.LANDSCAPE
    finally:
        dialog.close()


@pytest.mark.parametrize("language", (AppLanguage.RU, AppLanguage.KK, AppLanguage.EN))
def test_print_center_refreshes_orientation_contract_after_catalog_and_editor(qapp, language):
    current = "customer"
    new = "new-portrait"
    state = {"choices": ((current, "Customer"),), "orientations": {current: "portrait"}}

    def open_catalog():
        state["choices"] = ((current, "Customer edited"), (new, "New portrait"))
        state["orientations"] = {current: "landscape", new: "portrait"}
        return state["choices"]

    def edit_header(catalog_id):
        assert catalog_id == current
        return new

    dialog = PrintCenterDialog(
        language=language, header_choices=state["choices"],
        initial_header_template_id=current, header_orientation_by_id=state["orientations"],
        manage_headers_callback=open_catalog,
        edit_header_callback=edit_header,
        header_catalog_state_callback=lambda: (state["choices"], state["orientations"]),
    )
    try:
        assert dialog.page_settings().orientation is PrintOrientation.PORTRAIT
        dialog._manage_headers()
        assert dialog.header_combo.currentData() == current
        assert dialog.header_combo.currentText() == "Customer edited"
        assert dialog.page_settings().orientation is PrintOrientation.LANDSCAPE
        dialog._open_header_editor()
        assert dialog.header_combo.currentData() == new
        assert dialog.page_settings().orientation is PrintOrientation.PORTRAIT
        assert dialog.job_settings(allow_missing_target=True).header_template_id == new
        assert dialog.preferences().header_template_id == new
    finally:
        dialog.close()


@pytest.mark.parametrize("language", list(AppLanguage))
def test_print_center_has_direct_data_and_passport_actions(qapp, language):
    selected = []
    passports = []
    header = "factory"
    copy = "saved"
    state = {"choices": ((header, "Factory"),), "orientations": {header: "portrait"}}

    def edit_data(catalog_id):
        selected.append(catalog_id)
        state["choices"] = ((header, "Factory"), (copy, "Saved"))
        state["orientations"][copy] = "portrait"
        return copy

    dialog = PrintCenterDialog(
        language=language, header_choices=state["choices"],
        header_orientation_by_id=state["orientations"], initial_header_template_id=header,
        header_catalog_state_callback=lambda: (state["choices"], state["orientations"]),
        edit_header_data_callback=edit_data, edit_well_passport_callback=lambda: passports.append(True),
    )
    try:
        assert dialog.header_data_button.isEnabled() and dialog.well_passport_button.isEnabled()
        expected = {
            AppLanguage.RU: ("Данные шапки...", "Паспорт скважины..."),
            AppLanguage.KK: ("Тақырып деректері...", "Ұңғыма паспорты..."),
            AppLanguage.EN: ("Header data...", "Well passport..."),
        }[language]
        assert (dialog.header_data_button.text(), dialog.well_passport_button.text()) == expected
        dialog.header_data_button.click()
        assert selected == [header]
        assert dialog.job_settings(allow_missing_target=True).header_template_id == copy
        assert dialog.preferences().header_template_id == copy
        dialog.well_passport_button.click()
        assert passports == [True]
        dialog.header_combo.setCurrentIndex(0)
        assert not dialog.header_data_button.isEnabled()
    finally:
        dialog.close()
