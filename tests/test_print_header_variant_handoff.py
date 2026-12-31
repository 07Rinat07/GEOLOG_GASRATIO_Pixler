from __future__ import annotations

from copy import deepcopy
from dataclasses import replace

import fitz
import pytest

from geoworkbench.domain.models import CanvasObject
from geoworkbench.forms.models import FormPageOrientation
from geoworkbench.forms.print_variants import factory_print_variants
from geoworkbench.printing.header_catalog import resolve_catalog_header
from geoworkbench.printing.page_settings import PrintPageFormat
from geoworkbench.printing.print_variant_handoff import (
    PrintVariantError, choose_header_variant, prepare_variant_print,
)
from geoworkbench.services.localization import AppLanguage


@pytest.mark.parametrize("variant", factory_print_variants(),
                         ids=lambda v: f"{v.family_id}-{v.language.value}-{v.orientation.value}")
def test_selected_header_resolves_exact_authored_family_language_orientation(variant):
    variants = factory_print_variants()
    forms = [v.form for v in variants]
    header = resolve_catalog_header({}, variant.header_catalog_id)
    # The current UI/output preferences may be the opposite language and
    # orientation. The explicit selected header determines both.
    chosen = choose_header_variant(
        forms, header=header, header_id=variant.header_catalog_id,
        active_family_id=variant.family_id,
        language=AppLanguage.EN if variant.language is not AppLanguage.EN else AppLanguage.RU,
        orientation=FormPageOrientation.LANDSCAPE if variant.orientation is FormPageOrientation.PORTRAIT
        else FormPageOrientation.PORTRAIT,
    )
    assert chosen.form.form_id == variant.form.form_id
    assert chosen.language is variant.language
    assert chosen.orientation is variant.orientation
    assert chosen.form.columns == variant.form.columns
    assert chosen.form is not next(f for f in forms if f.form_id == chosen.form.form_id)


@pytest.mark.parametrize("language", list(AppLanguage))
def test_ambiguous_sharing_requires_explicit_family_and_never_substitutes(language):
    variants = factory_print_variants()
    source = next(v for v in variants if v.language is language)
    header = resolve_catalog_header({}, source.header_catalog_id)
    custom = source.form.editable_variant_copy(
        name="Another linked family", family_id="custom-family", authored_language=language.value,
    )
    # Simulate a legacy or manually imported invalid foreign-family link.
    # Normal copying now clears it. The resolver must still never trust it.
    custom.print_header_template_id = source.header_catalog_id
    custom.print_header_template_ids[source.orientation.value] = source.header_catalog_id
    selected = choose_header_variant([source.form, custom], header=header, header_id=source.header_catalog_id,
                                     active_family_id=custom.family_id, language=language,
                                     orientation=source.orientation)
    assert selected.form.form_id == source.form.form_id
    # Legacy universal headers without an explicit family can legitimately
    # be shared; then an explicit current family is necessary.
    legacy = deepcopy(header)
    legacy.properties.pop("form_family_id")
    with pytest.raises(PrintVariantError):
        choose_header_variant([source.form, custom], header=legacy, header_id=source.header_catalog_id,
                              active_family_id=None, language=language, orientation=source.orientation)
    selected = choose_header_variant([source.form, custom], header=legacy, header_id=source.header_catalog_id,
                                     active_family_id=custom.family_id, language=language,
                                     orientation=source.orientation)
    assert selected.form.form_id == custom.form_id
    duplicate = custom.editable_variant_copy(name="Duplicate", family_id=custom.family_id,
                                             authored_language=language.value)
    with pytest.raises(PrintVariantError):
        choose_header_variant([source.form, custom, duplicate], header=legacy,
                              header_id=source.header_catalog_id, active_family_id=custom.family_id,
                              language=language, orientation=source.orientation)
    source_duplicate = source.form.editable_variant_copy(
        name="Duplicate original family", family_id=source.family_id, authored_language=language.value,
    )
    with pytest.raises(PrintVariantError):
        choose_header_variant([source.form, source_duplicate], header=header,
                              header_id=source.header_catalog_id, active_family_id=source.family_id,
                              language=language, orientation=source.orientation)
    wrong = deepcopy(header)
    wrong.template_id = "other"
    with pytest.raises(PrintVariantError):
        choose_header_variant([source.form], header=wrong, header_id=source.header_catalog_id,
                              active_family_id=source.family_id, language=language, orientation=source.orientation)


@pytest.mark.parametrize("language", list(AppLanguage))
def test_selected_header_builds_detached_actual_print_variant_preserving_live_tablet(qapp, tmp_path, language):
    from geoworkbench.forms.apply import FormApplyEngine
    from geoworkbench.printing.document_export import export_document_pdf
    from geoworkbench.printing.document_renderer import PrintDocumentContext, build_document_plan
    from geoworkbench.printing.page_settings import PrintPageSettings, PrintOrientation
    from geoworkbench.printing.pagination import PrintPaginationSettings, PrintRangeMode
    from geoworkbench.printing.print_job import PrintJobSettings, PrintOutputFormat
    from geoworkbench.tablet.tablet_view import TabletView
    from test_interpretation_report import _session

    variants = factory_print_variants()
    current = next(v for v in variants if "composite-log" in v.family_id and v.language is AppLanguage.EN
                   and v.orientation is FormPageOrientation.PORTRAIT)
    target = next(v for v in variants if v.family_id == current.family_id and v.language is language
                  and v.orientation is FormPageOrientation.LANDSCAPE)
    session = _session()
    dataset = session.current_dataset
    assert dataset is not None
    # Original tablet deliberately uses portrait layout and English UI.
    view = TabletView(language=AppLanguage.EN)
    view.resize(900, 700)
    view.set_layout_and_dataset(FormApplyEngine().build_layout(current.form, dataset).layout, dataset)
    view.show()
    qapp.processEvents()
    layout_before = deepcopy(view.layout_model)
    range_before = view.visible_depth_range
    header = resolve_catalog_header({}, target.header_catalog_id)
    job = PrintJobSettings(output_format=PrintOutputFormat.PDF, target=tmp_path/"variant.pdf",
                           output_language=AppLanguage.EN, page=PrintPageSettings(orientation=PrintOrientation.PORTRAIT),
                           pagination=PrintPaginationSettings(range_mode=PrintRangeMode.FULL, units_per_page=20.),
                           strict_unicode=False, dpi=150, header_template_id=target.header_catalog_id)
    prepared = None
    try:
        chosen = choose_header_variant([v.form for v in variants], header=header,
                                       header_id=target.header_catalog_id, active_family_id=current.family_id,
                                       language=AppLanguage.EN, orientation=FormPageOrientation.PORTRAIT)
        prepared = prepare_variant_print(view, dataset=dataset, selection=chosen, job=job)
        assert prepared.widget is not view
        assert prepared.job.output_language == language
        assert prepared.job.page.orientation is PrintOrientation.LANDSCAPE
        assert prepared.widget.visible_depth_range == range_before
        assert [t.definition.track_id for t in prepared.widget.printable_tracks()] == [
            t.track_id for t in FormApplyEngine().build_layout(target.form, dataset).layout.visible_tracks()
        ]
        assert view.layout_model == layout_before
        context = PrintDocumentContext("Variant", language=language, header_template=header, session=session)
        plan = build_document_plan(prepared.widget, prepared.job, context=context)
        output = export_document_pdf(prepared.widget, prepared.job.target, prepared.job,
                                     context=context, overwrite=True)
        assert output.page_count == plan.page_count
        with fitz.open(prepared.job.target) as pdf:
            assert all(p.rect.width > p.rect.height for p in pdf)
            for page, rendered in zip(plan.pages, pdf, strict=True):
                if page.has_vertical_range:
                    assert len(rendered.get_image_info()) == len(prepared.widget.printable_tracks())
        assert view.layout_model == layout_before and view.visible_depth_range == range_before
    finally:
        if prepared is not None:
            prepared.close()
        view.close()
        qapp.processEvents()


@pytest.mark.parametrize("language", list(AppLanguage))
def test_variant_copy_maps_explicit_track_controls_and_annotations_or_refuses(qapp, language):
    from geoworkbench.forms.apply import FormApplyEngine
    from geoworkbench.forms.models import FormAxisKind, FormColumn, FormDocument, FormTrack, ParameterBinding
    from geoworkbench.printing.page_settings import PrintPageSettings, PrintOrientation
    from geoworkbench.printing.print_job import PrintJobSettings, PrintOutputFormat
    from geoworkbench.printing.print_variant_handoff import HeaderPrintSelection
    from geoworkbench.tablet.models import TrackKind
    from geoworkbench.tablet.tablet_view import TabletView
    from test_interpretation_report import _session

    session = _session()
    dataset = session.current_dataset
    assert dataset is not None

    def form(name, mnemonic, orientation, authored):
        value = FormDocument.create(name, FormAxisKind.DEPTH,
                                    authored_language=authored,
                                    preferred_page_orientation=orientation)
        value.family_id = "synthetic-user-family"
        value.add_column(FormColumn.create("Depth", tracks=[FormTrack.create("Depth", TrackKind.DEPTH)]))
        value.add_column(FormColumn.create(mnemonic, tracks=[FormTrack.create(
            mnemonic, TrackKind.CURVE, bindings=[ParameterBinding.create(mnemonic, mnemonic)],
        )]))
        return value

    source_form = form("Source", "C1", FormPageOrientation.PORTRAIT, "en")
    chosen = form("Selected variant", "C1", FormPageOrientation.LANDSCAPE, language.value)
    chosen.print_header_template_id = "selected-header"
    view = TabletView(language=AppLanguage.EN)
    view.resize(800, 600)
    view.set_layout_and_dataset(FormApplyEngine().build_layout(source_form, dataset).layout, dataset)
    view.show()
    qapp.processEvents()
    source_track = next(t for t in view.printable_tracks() if t.definition.curve_mnemonics)
    old_id = source_track.definition.track_id
    new_id = chosen.columns[1].tracks[0].track_id
    note = CanvasObject("note", "depth_annotation", "depth", .2, 505., 140., 50.,
                        top_depth=505., track_id=old_id, properties={"text": "Keep this annotation"})
    view.set_canvas_objects([note])
    old_layout = deepcopy(view.layout_model)
    old_range = view.visible_depth_range
    job = PrintJobSettings(output_format=PrintOutputFormat.PRINTER, header_template_id="selected-header",
                           page=PrintPageSettings(orientation=PrintOrientation.PORTRAIT),
                           included_track_ids=(old_id,), grid_print_overrides=((old_id, False),))
    selection = HeaderPrintSelection(chosen, "selected-header", language, FormPageOrientation.LANDSCAPE)
    prepared = None
    try:
        prepared = prepare_variant_print(view, dataset=dataset, selection=selection, job=job)
        assert prepared.job.included_track_ids == (new_id,)
        assert prepared.job.grid_print_overrides == ((new_id, False),)
        assert prepared.widget.rendered_annotation_ids(new_id) == ("note",)
        assert view.rendered_annotation_ids(old_id) == ("note",)
        assert note.track_id == old_id
        assert view.layout_model == old_layout and view.visible_depth_range == old_range
        assert {sample.track_id for sample in prepared.widget.print_density_samples()} == {
            item.definition.track_id for item in prepared.widget.printable_tracks()
        }
        incompatible = form("Different curves", "C2", FormPageOrientation.LANDSCAPE, language.value)
        incompatible.print_header_template_id = "selected-header"
        bad = HeaderPrintSelection(incompatible, "selected-header", language, FormPageOrientation.LANDSCAPE)
        with pytest.raises(PrintVariantError):
            prepare_variant_print(view, dataset=dataset, selection=bad, job=job)
        with pytest.raises(PrintVariantError):
            prepare_variant_print(view, dataset=dataset, selection=bad,
                                  job=replace(job, included_track_ids=None, grid_print_overrides=()))
        assert view.rendered_annotation_ids(old_id) == ("note",)
        assert note.track_id == old_id
        assert view.layout_model == old_layout and view.visible_depth_range == old_range
    finally:
        if prepared is not None:
            prepared.close()
        view.close()
        qapp.processEvents()


# Each test entry point runs all thirty variants in a separate Windows child.
# The shared helper retains the complete real PDF / digital-printer comparison.
@pytest.mark.parametrize("chosen", factory_print_variants(),
                         ids=lambda v: f"{v.family_id}-{v.language.value}-{v.orientation.value}")
def test_print_center_linked_pdf_a4_fit(qapp, tmp_path, chosen):
    _assert_print_center_linked_pdf(qapp, tmp_path, chosen, False, PrintPageFormat.A4)


@pytest.mark.parametrize("chosen", factory_print_variants(),
                         ids=lambda v: f"{v.family_id}-{v.language.value}-{v.orientation.value}")
def test_print_center_linked_pdf_a4_actual_every_page(qapp, tmp_path, chosen):
    _assert_print_center_linked_pdf(qapp, tmp_path, chosen, True, PrintPageFormat.A4)


@pytest.mark.parametrize("chosen", factory_print_variants(),
                         ids=lambda v: f"{v.family_id}-{v.language.value}-{v.orientation.value}")
def test_print_center_linked_pdf_a3_fit(qapp, tmp_path, chosen):
    _assert_print_center_linked_pdf(qapp, tmp_path, chosen, False, PrintPageFormat.A3)


@pytest.mark.parametrize("chosen", factory_print_variants(),
                         ids=lambda v: f"{v.family_id}-{v.language.value}-{v.orientation.value}")
def test_print_center_linked_pdf_a3_actual_every_page(qapp, tmp_path, chosen):
    _assert_print_center_linked_pdf(qapp, tmp_path, chosen, True, PrintPageFormat.A3)


def _assert_print_center_linked_pdf(qapp, tmp_path, chosen, actual_size_every_page, paper_format):
    from types import SimpleNamespace
    from PySide6.QtPrintSupport import QPrinter
    from shiboken6 import delete, isValid
    from geoworkbench.forms.apply import FormApplyEngine
    from geoworkbench.forms.models import FormAxisKind
    from geoworkbench.forms.repository import FormRepository
    from geoworkbench.printing.document_export import export_document_pdf, render_document_to_printer
    from geoworkbench.printing.document_renderer import PrintDocumentContext
    from geoworkbench.printing.page_settings import PrintPageSettings, PrintOrientation
    from geoworkbench.printing.print_job import PrintExportPreferences, PrintOutputFormat, PrintTrackOption
    from geoworkbench.services.report_definition import ReportIntervalContext
    from geoworkbench.services.print_jobs import PrintJobExecutor
    from geoworkbench.tablet.tablet_view import TabletView
    from geoworkbench.ui.main_window import MainWindow
    from geoworkbench.ui.print_center_dialog import PrintCenterDialog
    from test_interpretation_report import _session

    variants = factory_print_variants()
    language, orientation = chosen.language, chosen.orientation
    source_variant = next(v for v in variants if (
        v.family_id == chosen.family_id if chosen.form.axis_kind is FormAxisKind.TIME
        else "masterlog" in v.family_id
    ) and v.language is AppLanguage.EN and v.orientation is FormPageOrientation.PORTRAIT)
    session = _session()
    dataset = session.current_dataset
    assert dataset is not None
    import numpy as np
    if chosen.form.axis_kind is FormAxisKind.TIME:
        from geoworkbench.domain.models import Dataset, DatasetKind, DepthDomain
        from geoworkbench.project.session import ProjectSession

        dataset = Dataset("daily-linked", "Synthetic time log", DatasetKind.GTI,
                          DepthDomain.TIME, np.linspace(0., 20., 21))
        dataset.active_index.unit = "s"
        session = ProjectSession()
        session.add_dataset(dataset, "Synthetic time well")
    for col in chosen.form.columns:
        for track in col.tracks:
            for binding in track.bindings:
                mnemonic = binding.source_mnemonic or binding.canonical_parameter_id
                if dataset.curve_by_mnemonic(mnemonic) is None:
                    dataset.upsert_curve(mnemonic, np.linspace(1., 2., len(dataset.depth)), unit=binding.unit)
    view = TabletView(language=AppLanguage.EN)
    view.resize(1000, 760)
    view.set_layout_and_dataset(FormApplyEngine().build_layout(source_variant.form, dataset).layout, dataset)
    view.show()
    qapp.processEvents()
    original = deepcopy(view.layout_model)
    original_range = view.visible_depth_range
    session.tablet_layouts[dataset.dataset_id] = view.layout_model
    harness = SimpleNamespace(session=session, language=AppLanguage.EN,
                              form_repository=FormRepository(tmp_path/"forms"))
    for method in (
        "_linked_print_presentation", "_execute_linked_print_job", "_print_report_tablet_layout", "_print_report_curve_ids",
        "_print_report_channel_mnemonics", "_print_header_choices", "_print_header_orientation_by_id",
    ):
        setattr(harness, method, getattr(MainWindow, method).__get__(harness))
    harness._t = lambda key, **kwargs: key
    reports = []
    detached_widgets = []
    printer_target = tmp_path / "printer-route.pdf"

    def execute(widget, job, source_name, *, report_form, report_context):
        detached_widgets.append(widget)
        assert widget is not view
        assert report_form.form_id == chosen.form.form_id
        assert job.header_template_id == chosen.header_catalog_id
        assert job.output_language is language
        assert job.page.orientation.value == orientation.value
        assert [t.definition.track_id for t in widget.printable_tracks()] == [
            t.track_id for t in FormApplyEngine().build_layout(chosen.form, dataset).layout.visible_tracks()
        ]
        mnemonics = tuple(dict.fromkeys(
            m for track in widget.layout_model.visible_tracks() for m in track.curve_mnemonics
        ))
        assert harness._print_report_channel_mnemonics(widget, dataset, job) == mnemonics
        assert harness._print_report_curve_ids(widget, dataset, job) == tuple(dict.fromkeys(
            curve.metadata.curve_id for mnemonic in mnemonics
            if (curve := dataset.curve_by_mnemonic(mnemonic)) is not None
        ))
        selected_header = resolve_catalog_header({}, job.header_template_id)
        context = PrintDocumentContext(
            source_name, language=job.output_language, header_template=selected_header, session=session,
        )
        report = export_document_pdf(widget, job.target, job, context=context, overwrite=True)
        reports.append(report)
        # Exercise the real printer renderer against the very same detached
        # tablet. Qt PdfFormat is a digital comparison, not a physical driver.
        printer_job = replace(job, output_format=PrintOutputFormat.PRINTER, target=None)
        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        try:
            printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
            printer.setOutputFileName(str(printer_target))
            PrintJobExecutor().configure_printer(printer, widget, printer_job)
            assert render_document_to_printer(
                widget, printer, printer_job, context=context,
            ) == report.page_count
        finally:
            delete(printer)

    harness._execute_print_job = execute
    dialog = PrintCenterDialog(
        language=AppLanguage.EN,
        initial_preferences=PrintExportPreferences(output_format=PrintOutputFormat.PDF,
                                                   output_language=AppLanguage.EN),
        initial_page=PrintPageSettings(page_format=paper_format, orientation=PrintOrientation.PORTRAIT),
        header_choices=harness._print_header_choices(),
        header_orientation_by_id=harness._print_header_orientation_by_id(),
        initial_header_template_id=source_variant.header_catalog_id,
        paired_header_template_ids=source_variant.form.print_header_template_ids,
        supports_pagination=True, current_vertical_range=original_range,
        full_vertical_range=view.printable_vertical_range(),
        track_print_options=tuple(PrintTrackOption(item.definition.track_id, item.definition.title)
                                  for item in view.printable_tracks()),
        linked_variant_callback=lambda header_id, lang, orient: harness._linked_print_presentation(
            view, source_variant.form, source_variant.form.form_id, header_id, lang, orient,
        ),
    )
    try:
        dialog.header_combo.setCurrentIndex(dialog.header_combo.findData(chosen.header_catalog_id))
        assert dialog.linked_variant is not None
        assert dialog.linked_variant.selection.form.form_id == chosen.form.form_id
        assert dialog.header_combo.currentData() == chosen.header_catalog_id
        assert dialog.report_output_language.currentData() == language
        assert not dialog.report_output_language.isEnabled()
        assert dialog.linked_variant.selection.form.name in dialog.linked_form_label.text()
        dialog.path_input.setText(str(tmp_path/"linked.pdf"))
        if actual_size_every_page:
            from geoworkbench.printing.pagination import PrintRangeMode
            from geoworkbench.printing.print_job import PrintHeaderPlacement
            from geoworkbench.printing.print_layout import PrintScaleMode

            dialog.scale_combo.setCurrentIndex(dialog.scale_combo.findData(PrintScaleMode.ACTUAL_SIZE.value))
            dialog.header_placement_combo.setCurrentIndex(
                dialog.header_placement_combo.findData(PrintHeaderPlacement.EVERY_PAGE.value))
            dialog.range_combo.setCurrentIndex(dialog.range_combo.findData(PrintRangeMode.FULL.value))
            dialog.auto_units_per_page_check.setChecked(False)
            dialog.units_per_page_input.setValue(10.0)
            dialog.dpi_combo.setCurrentIndex(dialog.dpi_combo.findData(150))
        job = dialog.job_settings()
        if actual_size_every_page:
            assert job.page.scale_mode is PrintScaleMode.ACTUAL_SIZE
            assert job.header_placement is PrintHeaderPlacement.EVERY_PAGE
            assert job.pagination.range_mode is PrintRangeMode.FULL
            assert not job.pagination.auto_units_per_page and job.pagination.units_per_page == 10.0
            assert job.dpi == 150
        assert job.included_track_ids == tuple(option.track_id for option in dialog.linked_variant.track_options)
        harness._execute_linked_print_job(view, job, "Original", report_form=source_variant.form,
                                         report_context=ReportIntervalContext(current_range=original_range,
                                                                              full_range=view.printable_vertical_range()),
                                         linked=dialog.linked_variant)
        assert len(reports) == 1
        with fitz.open(job.target) as pdf, fitz.open(printer_target) as printer_pdf:
            assert len(pdf) == len(printer_pdf) == reports[0].page_count
            for exported, printed in zip(pdf, printer_pdf, strict=True):
                assert tuple(printed.rect) == pytest.approx(tuple(exported.rect), abs=2)
                assert " ".join(printed.get_text().split()) == " ".join(exported.get_text().split())
                export_rasters = exported.get_image_info(hashes=True)
                print_rasters = printed.get_image_info(hashes=True)
                assert len(export_rasters) == len(print_rasters)
                for export_image, print_image in zip(export_rasters, print_rasters, strict=True):
                    assert print_image["bbox"] == pytest.approx(export_image["bbox"], abs=2)
                    assert (print_image["width"], print_image["height"]) == (
                        export_image["width"], export_image["height"],
                    )
                    assert print_image["digest"] == export_image["digest"]
            if actual_size_every_page:
                assert len(pdf) >= 2
                # Digital PDF placement check, not a physical depth-scale calibration.
                for sheet in pdf:
                    assert sheet.get_text().strip()
                    rasters = sheet.get_image_info()
                    assert rasters
                    # Allow two points for Qt's integer device-pixel rounding.
                    left, top, right, bottom = (m * 72 / 25.4 for m in job.page.margins_mm)
                    printable = fitz.Rect(left - 2, top - 2,
                                          sheet.rect.width - right + 2,
                                          sheet.rect.height - bottom + 2)
                    assert all(printable.contains(fitz.Rect(item["bbox"])) for item in rasters)
            assert all((p.rect.width > p.rect.height) == (orientation is FormPageOrientation.LANDSCAPE)
                       for p in pdf)
            if "composite" in chosen.family_id:
                expected_title = {
                    AppLanguage.RU: "КОМПОЗИТНЫЙ КАРОТАЖ",
                    AppLanguage.KK: "КОМПОЗИТТІК КАРОТАЖ",
                    AppLanguage.EN: "COMPOSITE LOG",
                }[language]
                assert expected_title in " ".join(" ".join(p.get_text().split()) for p in pdf)
        assert view.layout_model == original and view.visible_depth_range == original_range
        assert session.current_tablet_layout == original
    finally:
        # These synthetic roots are owned by the test, not the application
        # event loop. Closing only hides them in a long single-shard run.
        # Production already calls close/deleteLater on the detached tablet;
        # complete just its targeted teardown without draining unrelated Qt
        # DeferredDelete events or changing application lifecycle semantics.
        dialog.close()
        if isValid(dialog):
            delete(dialog)
        for detached in detached_widgets:
            if isValid(detached):
                delete(detached)
        view.close()
        if isValid(view):
            delete(view)
        qapp.processEvents()
        assert not isValid(dialog) and not isValid(view)
        assert all(not isValid(detached) for detached in detached_widgets)


def test_user_header_and_form_link_can_be_created_edited_saved_and_reopened(qapp, tmp_path):
    from geoworkbench.forms.models import FormAxisKind, FormDocument
    from geoworkbench.forms.repository import FormRepository
    from geoworkbench.project.masterlog_template_controller import MasterlogTemplateController
    from geoworkbench.project.session import ProjectSession
    from geoworkbench.printing.header_catalog import catalog_items
    from geoworkbench.ui.form_structure_editor_dialog import FormStructureEditorDialog
    from geoworkbench.ui.header_catalog_dialog import HeaderCatalogDialog
    from geoworkbench.project.controller import ProjectController

    session = ProjectSession()
    controller = MasterlogTemplateController(session)
    repository = FormRepository(tmp_path/"forms")
    form = FormDocument.create("Customer composite", FormAxisKind.DEPTH, authored_language="kk",
                               preferred_page_orientation=FormPageOrientation.LANDSCAPE)
    repository.save(form)
    custom = controller.create_header_template("Customer header", preferred_orientation="landscape")
    unrelated = controller.create_header_template("Another family", preferred_orientation="landscape")
    controller.set_header_variant_metadata(unrelated.template_id, language="kk", family_id="different-family")
    catalog = HeaderCatalogDialog(controller, language=AppLanguage.KK,
                                  family_choices=((form.family_id, form.name),))
    try:
        catalog.refresh(custom.template_id)
        catalog.header_language_combo.setCurrentIndex(catalog.header_language_combo.findData("kk"))
        catalog.header_family_combo.setCurrentIndex(catalog.header_family_combo.findData(form.family_id))
        assert custom.properties["preferred_language"] == "kk"
        assert custom.properties["form_family_id"] == form.family_id
    finally:
        catalog.close()
    editor = FormStructureEditorDialog(form, repository, language="kk",
                                       header_choices=catalog_items(session.project.masterlog_templates,
                                                                    AppLanguage.KK, include_language_variants=True))
    try:
        assert editor.linked_header_combo.findData(unrelated.template_id) == -1
        editor.linked_header_combo.setCurrentIndex(editor.linked_header_combo.findData(custom.template_id))
        editor._save()
        saved = repository.load(form.form_id)
        assert saved.print_header_for_orientation("landscape") == custom.template_id
        assert saved.authored_language == "kk"
    finally:
        editor.close()
    path = tmp_path/"linked-header.geologpkg"
    ProjectController(session=session).save_project(path)
    reopened = ProjectController().open_project(path)
    header = resolve_catalog_header(reopened.project.masterlog_templates, custom.template_id)
    chosen = choose_header_variant(repository.list_forms(), header=header, header_id=custom.template_id,
                                   active_family_id=form.family_id, language=AppLanguage.RU,
                                   orientation=FormPageOrientation.PORTRAIT)
    assert chosen.form.form_id == form.form_id
    assert chosen.language is AppLanguage.KK
    assert chosen.orientation is FormPageOrientation.LANDSCAPE


def test_form_library_can_show_all_distinct_language_variants(qapp, tmp_path):
    from geoworkbench.forms.repository import FormRepository
    from geoworkbench.ui.form_manager_dialog import FormManagerDialog

    dialog = FormManagerDialog(FormRepository(tmp_path/"forms"), language="en")
    try:
        assert len(dialog._factory_forms()) == 10  # legacy/current interface catalog stays compatible
        dialog.factory_language_combo.setCurrentIndex(dialog.factory_language_combo.findData("all"))
        forms = dialog._factory_forms()
        assert len(forms) == 30
        assert len({f.form_id for f in forms}) == 30
        dialog.factory_language_combo.setCurrentIndex(dialog.factory_language_combo.findData("kk"))
        forms = dialog._factory_forms()
        assert len(forms) == 10
        assert {f.authored_language for f in forms} == {"kk"}
    finally:
        dialog.close()


@pytest.mark.parametrize("language", list(AppLanguage))
def test_saved_factory_header_copy_retains_explicit_variant_until_metadata_changes(language):
    from geoworkbench.project.masterlog_template_controller import MasterlogTemplateController
    from geoworkbench.project.session import ProjectSession

    variants = factory_print_variants()
    chosen = next(v for v in variants if "composite" in v.family_id and v.language is language)
    controller = MasterlogTemplateController(ProjectSession())
    copied = controller.copy_header_catalog_item(chosen.header_catalog_id, "User header")
    assert copied.properties["print_variant_header_origin"] == chosen.header_catalog_id
    assert copied.properties["form_family_id"] == chosen.family_id
    selection = choose_header_variant([v.form for v in variants], header=copied,
                                      header_id=copied.template_id, active_family_id=None,
                                      language=AppLanguage.EN, orientation=FormPageOrientation.PORTRAIT)
    assert selection.form.form_id == chosen.form.form_id
    assert selection.header_id == copied.template_id
    assert selection.linked_header_id == chosen.header_catalog_id
    # Explicit metadata changes cannot retain a stale automatic factory link.
    controller.set_header_variant_metadata(copied.template_id, language=language.value,
                                          family_id="different-user-family")
    assert "print_variant_header_origin" not in copied.properties
    with pytest.raises(PrintVariantError):
        choose_header_variant([v.form for v in variants], header=copied,
                              header_id=copied.template_id, active_family_id=None,
                              language=language, orientation=chosen.orientation)


def test_linked_header_renderer_rejects_mixed_language_and_orientation(qapp):
    from PySide6.QtWidgets import QLabel
    from geoworkbench.printing.document_renderer import PrintDocumentContext, build_document_plan
    from geoworkbench.printing.page_settings import PrintPageSettings, PrintOrientation
    from geoworkbench.printing.print_job import PrintJobSettings, PrintOutputFormat

    chosen = next(v for v in factory_print_variants() if v.language is AppLanguage.KK
                  and v.orientation is FormPageOrientation.LANDSCAPE)
    source = QLabel("Synthetic")
    source.resize(800, 600)
    header = resolve_catalog_header({}, chosen.header_catalog_id)
    context = PrintDocumentContext("Test", language=AppLanguage.KK, header_template=header)
    correct = PrintJobSettings(output_format=PrintOutputFormat.PRINTER, output_language=AppLanguage.KK,
                               page=PrintPageSettings(orientation=PrintOrientation.LANDSCAPE))
    try:
        assert build_document_plan(source, correct, context=context).page_count == 1
        with pytest.raises(ValueError, match="сәйкес келмейді"):
            build_document_plan(source, replace(correct, page=PrintPageSettings(
                orientation=PrintOrientation.PORTRAIT)), context=context)
        with pytest.raises(ValueError, match="does not match"):
            build_document_plan(source, replace(correct, output_language=AppLanguage.EN), context=context)
    finally:
        source.close()

def test_curve_only_print_catalog_does_not_offer_linked_tablet_headers(qapp):
    from types import SimpleNamespace
    from geoworkbench.project.masterlog_template_controller import MasterlogTemplateController
    from geoworkbench.project.session import ProjectSession
    from geoworkbench.ui.header_catalog_dialog import HeaderCatalogDialog
    from geoworkbench.ui.main_window import MainWindow

    session = ProjectSession()
    controller = MasterlogTemplateController(session)
    chosen = factory_print_variants()[0]
    copied = controller.copy_header_catalog_item(chosen.header_catalog_id, "Linked copy")
    ordinary = controller.create_header_template("Ordinary header")
    harness = SimpleNamespace(session=session, language=AppLanguage.EN, _t=lambda key: key)
    choices = dict(MainWindow._print_header_choices(harness, include_linked=False))
    assert chosen.header_catalog_id not in choices
    assert copied.template_id not in choices
    assert ordinary.template_id in choices
    dialog = HeaderCatalogDialog(controller, language=AppLanguage.EN, selection_mode=True,
                                  include_linked=False)
    try:
        ids = {item.catalog_id for item in dialog._available_items()}
        assert chosen.header_catalog_id not in ids
        assert copied.template_id not in ids
        assert ordinary.template_id in ids
    finally:
        dialog.close()


def test_full_print_center_saves_selected_variant_preferences_and_releases_dialog(qapp, tmp_path, monkeypatch):
    from PySide6.QtCore import QEvent
    from PySide6.QtWidgets import QApplication, QDialog
    from shiboken6 import delete, isValid
    from geoworkbench.forms.apply import FormApplyEngine
    from geoworkbench.forms.repository import FormRepository
    from geoworkbench.printing.print_job import PrintExportPreferences, PrintOutputFormat
    from geoworkbench.ui.main_window import MainWindow
    from geoworkbench.ui.print_center_dialog import PrintCenterDialog
    from test_main_window import bind_session, make_session

    variants = factory_print_variants()
    source = next(v for v in variants if "masterlog" in v.family_id
                  and v.language is AppLanguage.EN and v.orientation is FormPageOrientation.PORTRAIT)
    target = next(v for v in variants if "composite" in v.family_id
                  and v.language is AppLanguage.KK and v.orientation is FormPageOrientation.LANDSCAPE)
    session, _ = make_session()
    dataset = session.current_dataset
    assert dataset is not None
    window = MainWindow()
    dialogs = []
    saved = []
    previews = []
    executed = []
    profile_type = type(window.user_profile_settings)

    def run(dialog):
        dialogs.append(dialog)
        dialog.header_combo.setCurrentIndex(dialog.header_combo.findData(target.header_catalog_id))
        assert dialog.linked_variant is not None
        dialog.path_input.setText(str(tmp_path/"linked-output.pdf"))
        assert dialog.preview_callback is not None
        dialog.preview_callback(dialog.job_settings())
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(PrintCenterDialog, "exec", run)
    monkeypatch.setattr(MainWindow, "_preview_linked_print_job",
                        lambda self, widget, job, name, **kwargs: previews.append(kwargs["linked"].selection.form.form_id))
    monkeypatch.setattr(MainWindow, "_execute_linked_print_job",
                        lambda self, widget, job, name, **kwargs: executed.append(kwargs["linked"].selection.form.form_id))
    monkeypatch.setattr(profile_type, "print_export_preferences_for_form",
                        lambda self, form_id: PrintExportPreferences(output_format=PrintOutputFormat.PDF))
    monkeypatch.setattr(profile_type, "save_print_export_preferences_for_form",
                        lambda self, form_id, prefs: saved.append((form_id, prefs.output_language)))
    monkeypatch.setattr(profile_type, "save_print_page_settings", lambda *args: None)
    try:
        bind_session(window, session)
        window.form_repository = FormRepository(tmp_path/"forms")
        window.tablet_view.set_layout_and_dataset(FormApplyEngine().build_layout(source.form, dataset).layout, dataset)
        before = deepcopy(window.tablet_view.layout_model)
        window.open_print_center(widget=window.tablet_view, report_form=source.form)
        assert saved == [(target.form.form_id, AppLanguage.KK), (source.form.form_id, AppLanguage.KK)]
        assert previews == executed == [target.form.form_id]
        assert window.tablet_view.layout_model == before
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        assert len(dialogs) == 1 and not isValid(dialogs[0])
    finally:
        session.dirty = False
        window.close()
        if isValid(window):
            delete(window)


def test_legacy_header_geometry_import_cannot_strip_linked_form_contract(qapp):
    from geoworkbench.project.masterlog_template_controller import MasterlogTemplateController
    from geoworkbench.project.session import ProjectSession
    from geoworkbench.ui.header_catalog_dialog import HeaderCatalogDialog

    session = ProjectSession()
    controller = MasterlogTemplateController(session)
    target = controller.create_header_template("Geometry only")
    chosen = factory_print_variants()[0]
    copied = controller.copy_header_catalog_item(chosen.header_catalog_id, "Linked copy")
    original = deepcopy(target)
    for header_id in (chosen.header_catalog_id, copied.template_id):
        with pytest.raises(ValueError, match="linked print header"):
            controller.apply_header_catalog_item(target.template_id, header_id)
        assert target == original
    dialog = HeaderCatalogDialog(controller, language=AppLanguage.EN, selection_mode=True,
                                  target_template_id=target.template_id, include_linked=False)
    try:
        offered = {item.catalog_id for item in dialog._available_items()}
        assert chosen.header_catalog_id not in offered
        assert copied.template_id not in offered
        assert target.template_id in offered
    finally:
        dialog.close()


@pytest.mark.parametrize("language", list(AppLanguage))
@pytest.mark.parametrize("orientation", list(FormPageOrientation))
def test_created_custom_form_and_header_reopen_and_print_authored_data(
    qapp, tmp_path, language, orientation,
):
    from geoworkbench.domain.models import MasterlogHeaderElement
    from geoworkbench.forms.apply import FormApplyEngine
    from geoworkbench.forms.models import FormAxisKind, FormColumn, FormDocument, FormTrack, ParameterBinding
    from geoworkbench.forms.repository import FormRepository
    from geoworkbench.printing.document_export import export_document_pdf
    from geoworkbench.printing.document_renderer import PrintDocumentContext
    from geoworkbench.printing.page_settings import PrintPageSettings, PrintOrientation
    from geoworkbench.printing.pagination import PrintPaginationSettings, PrintRangeMode
    from geoworkbench.printing.print_job import PrintJobSettings, PrintOutputFormat
    from geoworkbench.project.controller import ProjectController
    from geoworkbench.project.masterlog_template_controller import MasterlogTemplateController
    from geoworkbench.tablet.models import TrackKind
    from geoworkbench.tablet.tablet_view import TabletView
    from test_interpretation_report import _session

    session = _session()
    controller = MasterlogTemplateController(session)
    repository = FormRepository(tmp_path/"forms")
    authored = {AppLanguage.RU: "Мой метан", AppLanguage.KK: "Менің метаным", AppLanguage.EN: "My methane"}[language]
    value = {AppLanguage.RU: "Инженер Ринат", AppLanguage.KK: "Геолог Ринат", AppLanguage.EN: "Geologist Rinat"}[language]
    form = FormDocument.create("User variant", FormAxisKind.DEPTH, authored_language=language.value,
                               preferred_page_orientation=orientation)
    form.add_column(FormColumn.create("Depth", tracks=[FormTrack.create("Depth", TrackKind.DEPTH)]))
    form.add_column(FormColumn.create(authored, tracks=[FormTrack.create(
        authored, TrackKind.CURVE, bindings=[ParameterBinding.create("C1", "C1", source_mnemonic="C1")],
    )]))
    header = controller.create_header_template("User variant header", preferred_orientation=orientation.value)
    header.header_elements = [MasterlogHeaderElement("author", "field", 5., 4., 150., 12.,
                                                     {"field": "header.prepared_by", "font_size_mm": 4.})]
    controller.update_header_fields(header.template_id, {"header.prepared_by": "Original"})
    controller.set_header_variant_metadata(header.template_id, language=language.value, family_id=form.family_id)
    controller.update_header_fields(header.template_id, {"header.prepared_by": value})
    form.print_header_template_ids[orientation.value] = header.template_id
    form.print_header_template_id = header.template_id
    repository.save(form)
    project_path = tmp_path/"user-variant.geologpkg"
    ProjectController(session=session).save_project(project_path)
    reopened = ProjectController().open_project(project_path)
    dataset = reopened.current_dataset
    assert dataset is not None
    restored = repository.load(form.form_id)
    selected_header = resolve_catalog_header(reopened.project.masterlog_templates, header.template_id)
    chosen = choose_header_variant(repository.list_forms(), header=selected_header, header_id=header.template_id,
                                   active_family_id=None, language=AppLanguage.EN,
                                   orientation=FormPageOrientation.PORTRAIT)
    assert chosen.form == restored
    assert chosen.form.columns[1].title == authored
    # Deliberately open a different legacy working form; export the custom
    # data and graph template after reopening, not the source tablet.
    source = next(v.form for v in factory_print_variants() if "masterlog" in v.family_id
                  and v.orientation is FormPageOrientation.PORTRAIT and v.language is AppLanguage.EN)
    view = TabletView(language=AppLanguage.EN)
    view.resize(900, 700)
    view.set_layout_and_dataset(FormApplyEngine().build_layout(source, dataset).layout, dataset)
    view.show()
    qapp.processEvents()
    previous = deepcopy(view.layout_model)
    visible = view.visible_depth_range
    prepared = None
    job = PrintJobSettings(output_format=PrintOutputFormat.PDF, target=tmp_path/"user-variant.pdf",
                           output_language=AppLanguage.EN, header_template_id=header.template_id,
                           page=PrintPageSettings(orientation=PrintOrientation.PORTRAIT),
                           pagination=PrintPaginationSettings(range_mode=PrintRangeMode.FULL, units_per_page=20.),
                           strict_unicode=False)
    try:
        prepared = prepare_variant_print(view, dataset=dataset, selection=chosen, job=job)
        assert prepared.job.output_language is language
        assert prepared.job.page.orientation.value == orientation.value
        assert prepared.widget.layout_model.tracks[1].title == authored
        export_document_pdf(prepared.widget, prepared.job.target, prepared.job,
                            context=PrintDocumentContext(restored.name, language=language,
                                                         header_template=selected_header, session=reopened),
                            overwrite=True)
        with fitz.open(job.target) as pdf:
            text = " ".join(" ".join(p.get_text().split()) for p in pdf)
            assert value in text
            assert "Original" not in text
            assert all((p.rect.width > p.rect.height) == (orientation is FormPageOrientation.LANDSCAPE)
                       for p in pdf)
            assert any(len(p.get_image_info()) == 2 for p in pdf)
        assert view.layout_model == previous and view.visible_depth_range == visible
    finally:
        if prepared is not None:
            prepared.close()
        view.close()
        qapp.processEvents()


def test_report_channels_use_bound_view_and_refuse_foreign_detached_dataset(qapp):
    from types import SimpleNamespace
    from geoworkbench.printing.print_job import PrintJobSettings, PrintOutputFormat
    from geoworkbench.services.report_definition import ReportDefinitionError
    from geoworkbench.tablet.models import TabletLayout, TrackDefinition, TrackKind
    from geoworkbench.tablet.tablet_view import TabletView
    from geoworkbench.ui.main_window import MainWindow
    from test_main_window import make_session
    from test_interpretation_report import _session

    session, _ = make_session()
    dataset = session.current_dataset
    other = _session().current_dataset
    assert dataset is not None and other is not None
    live = TabletView(language=AppLanguage.EN)
    detached = TabletView(language=AppLanguage.EN)
    harness = SimpleNamespace(session=session, language=AppLanguage.EN, tablet_view=live)
    for method in ("_print_report_tablet_layout", "_print_report_curve_ids", "_print_report_channel_mnemonics"):
        setattr(harness, method, getattr(MainWindow, method).__get__(harness))
    job = PrintJobSettings(output_format=PrintOutputFormat.PRINTER, included_track_ids=("actual",))
    try:
        # The bound view is authoritative over the different persisted layout.
        live.set_layout_and_dataset(TabletLayout(tracks=[
            TrackDefinition("actual", "Actual ROP", TrackKind.CURVE, curve_mnemonics=["ROP"]),
        ]), dataset)
        assert harness._print_report_curve_ids(live, dataset, job) == ("curve-1",)
        assert harness._print_report_channel_mnemonics(live, dataset, job) == ("ROP",)
        # A detached, unbound or foreign view cannot borrow session data.
        with pytest.raises(ReportDefinitionError, match="not bound"):
            harness._print_report_curve_ids(detached, dataset, job)
        detached.set_layout_and_dataset(TabletLayout(tracks=[
            TrackDefinition("actual", "Foreign C1", TrackKind.CURVE, curve_mnemonics=["C1"]),
        ]), other)
        with pytest.raises(ReportDefinitionError, match="not bound"):
            harness._print_report_channel_mnemonics(detached, dataset, job)
    finally:
        live.close()
        detached.close()
        qapp.processEvents()



@pytest.mark.parametrize("language", list(AppLanguage))
@pytest.mark.parametrize("orientation", list(FormPageOrientation))
def test_composite_header_identity_is_distinct_without_changing_legacy_geometry(language, orientation):
    variants = factory_print_variants()
    composite = next(v for v in variants if "composite" in v.family_id
                     and v.language is language and v.orientation is orientation)
    masterlog = next(v for v in variants if "masterlog" in v.family_id
                     and v.language is language and v.orientation is orientation)
    original = resolve_catalog_header({}, f"factory-header:a4_geology_technology_gas_{orientation.value}")
    linked_masterlog = resolve_catalog_header({}, masterlog.header_catalog_id)
    linked_composite = resolve_catalog_header({}, composite.header_catalog_id)
    assert linked_masterlog.header_elements == original.header_elements
    assert linked_composite.header_elements[1:] == original.header_elements[1:]
    a, b = linked_composite.header_elements[0], original.header_elements[0]
    assert (a.x_mm, a.y_mm, a.width_mm, a.height_mm) == (b.x_mm, b.y_mm, b.width_mm, b.height_mm)
    assert a.properties[f"text_{language.value}"] != b.properties[f"text_{language.value}"]
    assert linked_composite.template_id != linked_masterlog.template_id
