from __future__ import annotations

from copy import deepcopy
from dataclasses import replace

import fitz
import pytest
from PySide6.QtCore import Qt
from shiboken6 import delete, isValid

from geoworkbench.forms.apply import FormApplyEngine
from geoworkbench.forms.models import FormPageOrientation
from geoworkbench.forms.print_variants import factory_print_variants
from geoworkbench.printing.document_export import export_document_pdf
from geoworkbench.printing.document_renderer import PrintDocumentContext, build_document_plan
from geoworkbench.printing.header_catalog import resolve_catalog_header
from geoworkbench.printing.page_settings import PrintOrientation, PrintPageSettings
from geoworkbench.printing.print_job import PrintExportPreferences, PrintOutputFormat, PrintTrackOption
from geoworkbench.printing.print_variant_handoff import choose_header_variant, describe_variant_print, prepare_variant_print
from geoworkbench.services.localization import AppLanguage
from geoworkbench.tablet.models import TrackKind
from geoworkbench.tablet.tablet_view import TabletView
from geoworkbench.ui.print_center_dialog import PrintCenterDialog
from test_interpretation_report import _session


@pytest.mark.parametrize("language", list(AppLanguage))
@pytest.mark.parametrize("switch_language", [False, True])
@pytest.mark.parametrize("initial_linked", [False, True])
def test_linked_same_family_orientation_preserves_explicit_track_and_grid_choices(
    qapp, tmp_path, language, switch_language, initial_linked,
):
    variants = factory_print_variants()
    portrait = next(v for v in variants if "masterlog" in v.family_id and v.language is language
                    and v.orientation is FormPageOrientation.PORTRAIT)
    target_language = ({AppLanguage.RU: AppLanguage.KK, AppLanguage.KK: AppLanguage.EN,
                        AppLanguage.EN: AppLanguage.RU}[language] if switch_language else language)
    landscape = next(v for v in variants if v.family_id == portrait.family_id and v.language is target_language
                     and v.orientation is FormPageOrientation.LANDSCAPE)
    session = _session()
    dataset = session.current_dataset
    assert dataset is not None
    source = TabletView(language=language)
    source.resize(900, 700)
    source.set_layout_and_dataset(FormApplyEngine().build_layout(portrait.form, dataset).layout, dataset)
    source.show()
    qapp.processEvents()
    before = deepcopy(source.layout_model)
    source_tracks = tuple(source.layout_model.visible_tracks())
    target_tracks = tuple(FormApplyEngine().build_layout(landscape.form, dataset).layout.visible_tracks())
    equivalent_curves = []
    for track in source_tracks:
        matches = [item for item in target_tracks
                   if item.kind is track.kind and item.curve_mnemonics == track.curve_mnemonics]
        if track.kind is TrackKind.CURVE and len(matches) == 1 and (track.grid_x or track.grid_y):
            equivalent_curves.append((track, matches[0]))
    assert len(equivalent_curves) >= 2
    excluded, corresponding_excluded = equivalent_curves[0]
    grid, corresponding_grid = equivalent_curves[1]

    def selected(header_id, out_language, orientation):
        header = resolve_catalog_header({}, header_id)
        selection = choose_header_variant([v.form for v in variants], header=header, header_id=header_id,
                                          active_family_id=portrait.family_id, language=out_language,
                                          orientation=FormPageOrientation(orientation.value))
        return describe_variant_print(source, dataset=dataset, selection=selection, source_family_id=portrait.family_id)

    dialog = PrintCenterDialog(
        language=language, initial_page=PrintPageSettings(orientation=PrintOrientation.PORTRAIT),
        initial_preferences=PrintExportPreferences(output_language=language, header_selection_explicit=not initial_linked),
        header_choices=((portrait.header_catalog_id, portrait.form.name),
                        (landscape.header_catalog_id, landscape.form.name)),
        initial_header_template_id=portrait.header_catalog_id,
        paired_header_template_ids=portrait.form.print_header_template_ids,
        header_orientation_by_id={portrait.header_catalog_id: "portrait", landscape.header_catalog_id: "landscape"},
        supports_pagination=True, current_vertical_range=source.visible_depth_range,
        full_vertical_range=source.printable_vertical_range(),
        track_print_options=tuple(PrintTrackOption(t.track_id, t.title, grid_print=t.grid_print,
                                                   grid_x=t.grid_x, grid_y=t.grid_y) for t in source_tracks),
        linked_variant_callback=selected,
    )
    try:
        if initial_linked:
            assert dialog.linked_variant.selection.form.form_id == portrait.form.form_id
        else:
            assert dialog.linked_variant is None
        items = {str(dialog.track_print_tree.topLevelItem(i).data(0, Qt.ItemDataRole.UserRole)):
                 dialog.track_print_tree.topLevelItem(i)
                 for i in range(dialog.track_print_tree.topLevelItemCount())}
        items[excluded.track_id].setCheckState(1, Qt.CheckState.Unchecked)
        grid_state = items[grid.track_id].checkState(2) is Qt.CheckState.Checked
        items[grid.track_id].setCheckState(2, Qt.CheckState.Unchecked if grid_state else Qt.CheckState.Checked)
        dialog.header_combo.setCurrentIndex(dialog.header_combo.findData(landscape.header_catalog_id))
        assert dialog.linked_variant.selection.form.form_id == landscape.form.form_id
        job=dialog.job_settings(allow_missing_target=True)
        assert corresponding_excluded.track_id not in job.included_track_ids
        assert dict(job.grid_print_overrides)[corresponding_grid.track_id] is not grid_state
        assert job.output_language is target_language
        if initial_linked and not switch_language:
            output_job = replace(job, output_format=PrintOutputFormat.PDF, target=tmp_path / "selected-tracks.pdf")
            prepared = prepare_variant_print(
                source, dataset=dataset, selection=dialog.linked_variant.selection,
                job=output_job, selection_is_target=True,
            )
            try:
                context = PrintDocumentContext(
                    landscape.form.name, language=target_language,
                    header_template=resolve_catalog_header({}, landscape.header_catalog_id), session=session,
                )
                plan = build_document_plan(prepared.widget, prepared.job, context=context)
                export_document_pdf(prepared.widget, prepared.job.target, prepared.job, context=context, overwrite=True)
                with fitz.open(prepared.job.target) as pdf:
                    assert len(pdf) == plan.page_count
                    for page, rendered in zip(plan.pages, pdf, strict=True):
                        if page.has_vertical_range:
                            assert len(rendered.get_image_info()) == len(job.included_track_ids)
            finally:
                prepared.close()
                if isValid(prepared.widget):
                    delete(prepared.widget)
        dialog.header_combo.setCurrentIndex(dialog.header_combo.findData(portrait.header_catalog_id))
        previous = dialog.job_settings(allow_missing_target=True)
        assert excluded.track_id not in previous.included_track_ids
        assert dict(previous.grid_print_overrides)[grid.track_id] is not grid_state
        dialog.header_combo.setCurrentIndex(dialog.header_combo.findData(landscape.header_catalog_id))
        landscape_items = {
            str(dialog.track_print_tree.topLevelItem(i).data(0, Qt.ItemDataRole.UserRole)):
            dialog.track_print_tree.topLevelItem(i)
            for i in range(dialog.track_print_tree.topLevelItemCount())
        }
        landscape_items[corresponding_excluded.track_id].setCheckState(1, Qt.CheckState.Checked)
        dialog._sync_linked_variant()  # Catalog refresh while the same header remains selected.
        dialog.header_combo.setCurrentIndex(dialog.header_combo.findData(portrait.header_catalog_id))
        restored = dialog.job_settings(allow_missing_target=True)
        assert excluded.track_id in restored.included_track_ids
        assert source.layout_model == before
    finally:
        dialog.close()
        if isValid(dialog):
            delete(dialog)
        source.close()
        if isValid(source):
            delete(source)
        qapp.processEvents()



@pytest.mark.parametrize("language", list(AppLanguage))
def test_unmappable_custom_track_override_requires_explicit_new_composition(qapp, language):
    from geoworkbench.forms.models import FormAxisKind, FormColumn, FormDocument, FormTrack, ParameterBinding
    from geoworkbench.printing.print_variant_handoff import HeaderPrintSelection

    dataset = _session().current_dataset
    assert dataset is not None

    def user_form(name, mnemonic, orientation, header_id):
        form = FormDocument.create(name, FormAxisKind.DEPTH, authored_language=language.value,
                                   preferred_page_orientation=orientation)
        form.family_id = "user-linked-family"
        form.add_column(FormColumn.create("Depth", tracks=[FormTrack.create("Depth", TrackKind.DEPTH)]))
        form.add_column(FormColumn.create(mnemonic, tracks=[FormTrack.create(
            mnemonic, TrackKind.CURVE,
            bindings=[ParameterBinding.create(mnemonic, mnemonic, source_mnemonic=mnemonic)],
        )]))
        form.print_header_template_ids[orientation.value] = header_id
        form.print_header_template_id = header_id
        return form

    old = user_form("Portrait", "C1", FormPageOrientation.PORTRAIT, "old-header")
    new = user_form("Landscape", "C2", FormPageOrientation.LANDSCAPE, "new-header")
    source = TabletView(language=language)
    source.resize(900, 700)
    source.set_layout_and_dataset(FormApplyEngine().build_layout(old, dataset).layout, dataset)
    source.show()
    qapp.processEvents()
    original = deepcopy(source.layout_model)

    def selected(header_id, _language, _orientation):
        form = old if header_id == "old-header" else new
        return describe_variant_print(
            source, dataset=dataset,
            selection=HeaderPrintSelection(form, header_id, language, form.preferred_page_orientation),
            source_family_id=old.family_id,
        )

    dialog = PrintCenterDialog(
        language=language, initial_page=PrintPageSettings(orientation=PrintOrientation.PORTRAIT),
        initial_preferences=PrintExportPreferences(output_language=language),
        header_choices=(("old-header", "Portrait"), ("new-header", "Landscape")),
        initial_header_template_id="old-header",
        header_orientation_by_id={"old-header": "portrait", "new-header": "landscape"},
        supports_pagination=True, linked_variant_callback=selected,
        current_vertical_range=source.visible_depth_range,
        full_vertical_range=source.printable_vertical_range(),
        track_print_options=tuple(PrintTrackOption(t.track_id, t.title, grid_print=t.grid_print,
                                                   grid_x=t.grid_x, grid_y=t.grid_y)
                                  for t in source.layout_model.visible_tracks()),
    )
    try:
        old_track = old.columns[1].tracks[0].track_id
        new_track = new.columns[1].tracks[0].track_id
        item = next(dialog.track_print_tree.topLevelItem(i)
                    for i in range(dialog.track_print_tree.topLevelItemCount())
                    if dialog.track_print_tree.topLevelItem(i).data(0, Qt.ItemDataRole.UserRole) == old_track)
        item.setCheckState(1, Qt.CheckState.Unchecked)
        dialog.header_combo.setCurrentIndex(dialog.header_combo.findData("new-header"))
        assert dialog.linked_variant.selection.form.form_id == new.form_id
        assert not dialog.accept_variant_composition_button.isHidden()
        with pytest.raises(ValueError):
            dialog.job_settings(allow_missing_target=True)
        dialog.accept_variant_composition_button.click()
        job = dialog.job_settings(allow_missing_target=True)
        assert new_track in job.included_track_ids
        assert dialog.accept_variant_composition_button.isHidden()
        assert source.layout_model == original
        dialog.header_combo.setCurrentIndex(dialog.header_combo.findData("old-header"))
        assert old_track not in dialog.job_settings(allow_missing_target=True).included_track_ids
    finally:
        dialog.close()
        if isValid(dialog):
            delete(dialog)
        source.close()
        if isValid(source):
            delete(source)
        qapp.processEvents()


def test_remembered_profile_cannot_disambiguate_header_or_claim_source_family(qapp, tmp_path):
    from types import SimpleNamespace
    from geoworkbench.forms.models import FormAxisKind, FormColumn, FormDocument, FormTrack, ParameterBinding
    from geoworkbench.forms.repository import FormRepository
    from geoworkbench.printing.print_variant_handoff import PrintVariantError
    from geoworkbench.project.masterlog_template_controller import MasterlogTemplateController
    from geoworkbench.ui.main_window import MainWindow

    session = _session()
    dataset = session.current_dataset
    assert dataset is not None
    repo = FormRepository(tmp_path / "forms")
    controller = MasterlogTemplateController(session)
    header = controller.create_header_template("Shared", preferred_orientation="portrait")
    controller.set_header_variant_metadata(header.template_id, language="en", family_id=None)

    def create(name):
        form = FormDocument.create(name, FormAxisKind.DEPTH, authored_language="en",
                                   preferred_page_orientation=FormPageOrientation.PORTRAIT)
        form.add_column(FormColumn.create(name, tracks=[FormTrack.create(
            name, TrackKind.CURVE, bindings=[ParameterBinding.create("C1", "C1", source_mnemonic="C1")],
        )]))
        form.print_header_template_id = header.template_id
        form.print_header_template_ids["portrait"] = header.template_id
        return form

    a, b = create("Family A"), create("Family B")
    repo.save(a)
    repo.save(b)
    unrelated = next(v.form for v in factory_print_variants() if "masterlog" in v.family_id
                     and v.language is AppLanguage.EN and v.orientation is FormPageOrientation.PORTRAIT)
    tablet = TabletView(language=AppLanguage.EN)
    tablet.resize(900, 700)
    tablet.set_layout_and_dataset(FormApplyEngine().build_layout(unrelated, dataset).layout, dataset)
    harness = SimpleNamespace(session=session, form_repository=repo, language=AppLanguage.EN)
    resolve = MainWindow._linked_print_presentation.__get__(harness)
    try:
        with pytest.raises(PrintVariantError, match="Multiple variants"):
            resolve(tablet, None, a.form_id, header.template_id, AppLanguage.EN, PrintOrientation.PORTRAIT)
        tablet.set_layout_and_dataset(FormApplyEngine().build_layout(a, dataset).layout, dataset)
        valid = resolve(tablet, None, a.form_id, header.template_id, AppLanguage.EN, PrintOrientation.PORTRAIT)
        assert valid.selection.form.form_id == a.form_id
        assert valid.source_family_id == a.family_id
    finally:
        tablet.close()
        if isValid(tablet):
            delete(tablet)
        qapp.processEvents()
