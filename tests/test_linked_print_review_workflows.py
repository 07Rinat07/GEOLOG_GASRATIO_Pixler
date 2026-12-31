from copy import deepcopy
from dataclasses import replace

import pytest
from PySide6.QtCore import QEvent
from PySide6.QtWidgets import QApplication, QDialog
from shiboken6 import delete, isValid

from geoworkbench.domain.models import CanvasObject
from geoworkbench.forms.apply import FormApplyEngine
from geoworkbench.forms.models import (
    FormAxisKind,
    FormColumn,
    FormDocument,
    FormPageOrientation,
    FormTrack,
    ParameterBinding,
)
from geoworkbench.forms.print_variants import factory_print_variants
from geoworkbench.forms.repository import FormRepository
from geoworkbench.printing.header_catalog import resolve_catalog_header
from geoworkbench.printing.page_settings import PrintOrientation, PrintPageSettings
from geoworkbench.printing.print_job import (
    PrintExportPreferences,
    PrintJobSettings,
    PrintOutputFormat,
    PrintTrackOption,
)
from geoworkbench.printing.print_variant_handoff import (
    HeaderPrintSelection,
    PrintVariantError,
    choose_header_variant,
    describe_variant_print,
    prepare_variant_print,
)
from geoworkbench.project.annotation_schema import annotation_from_canvas
from geoworkbench.project.masterlog_template_controller import MasterlogTemplateController
from geoworkbench.services.localization import AppLanguage
from geoworkbench.tablet.models import TrackKind
from geoworkbench.tablet.tablet_view import TabletView
from geoworkbench.ui.main_window import MainWindow
from geoworkbench.ui.print_center_dialog import PrintCenterDialog
from test_interpretation_report import _session
from test_main_window import bind_session, make_session


def _form(name, mnemonic, language, orientation, header_id=None):
    form = FormDocument.create(
        name,
        FormAxisKind.DEPTH,
        authored_language=language.value,
        preferred_page_orientation=orientation,
    )
    form.family_id = "review-local-family"
    form.add_column(FormColumn.create("Depth", tracks=[FormTrack.create("Depth", TrackKind.DEPTH)]))
    form.add_column(
        FormColumn.create(
            mnemonic,
            tracks=[
                FormTrack.create(
                    mnemonic,
                    TrackKind.CURVE,
                    bindings=[
                        ParameterBinding.create(mnemonic, mnemonic, source_mnemonic=mnemonic)
                    ],
                )
            ],
        )
    )
    if header_id:
        form.print_header_template_ids[orientation.value] = header_id
        form.print_header_template_id = header_id
    return form


@pytest.mark.parametrize("language", list(AppLanguage))
@pytest.mark.parametrize("persisted", [True, False])
def test_unmapped_value_obeys_explicit_job_filter_without_mutating_source(
    qapp, language, persisted
):
    dataset = _session().current_dataset
    assert dataset is not None
    source_form = _form("Source", "C1", AppLanguage.EN, FormPageOrientation.PORTRAIT)
    target_form = _form("Target", "C2", language, FormPageOrientation.LANDSCAPE, "new-header")
    source = TabletView(language=AppLanguage.EN)
    prepared = None
    try:
        source.resize(900, 700)
        source.set_layout_and_dataset(
            FormApplyEngine().build_layout(source_form, dataset).layout, dataset
        )
        source.show()
        qapp.processEvents()
        track = next(
            item.definition for item in source.printable_tracks() if item.definition.curve_mnemonics
        )
        axis = source.vertical_index_id
        depth = sum(source.visible_depth_range) / 2
        note = CanvasObject(
            "old-value",
            "annotation",
            "depth",
            0.3,
            depth,
            150.0,
            60.0,
            top_depth=depth,
            track_id=track.track_id,
            parameter_mnemonic="C1",
            properties={
                "kind": "value",
                "text": "Flag",
                "axis_id": axis,
                "axis_value": depth,
                "parameter_value": 2.0,
                "visible": True,
                "print_enabled": persisted,
            },
        )
        source.set_canvas_objects([note])
        qapp.processEvents()
        before = deepcopy(note)
        assert source.rendered_annotation_ids(track.track_id) == ("old-value",)
        selection = HeaderPrintSelection(
            target_form, "new-header", language, FormPageOrientation.LANDSCAPE
        )
        base = PrintJobSettings(
            output_format=PrintOutputFormat.PRINTER,
            header_template_id="new-header",
            page=PrintPageSettings(),
        )
        prepared = prepare_variant_print(
            source,
            dataset=dataset,
            selection=selection,
            job=replace(base, included_value_annotation_ids=()),
        )
        assert all(
            "old-value" not in prepared.widget.rendered_annotation_ids(t.definition.track_id)
            for t in prepared.widget.printable_tracks()
        )
        prepared.close()
        if isValid(prepared.widget):
            delete(prepared.widget)
        prepared = None
        with pytest.raises(PrintVariantError):
            prepare_variant_print(
                source,
                dataset=dataset,
                selection=selection,
                job=replace(base, included_value_annotation_ids=("old-value",)),
            )
        if persisted:
            with pytest.raises(PrintVariantError):
                prepare_variant_print(source, dataset=dataset, selection=selection, job=base)
        else:
            prepared = prepare_variant_print(source, dataset=dataset, selection=selection, job=base)
        assert note == before and annotation_from_canvas(note).print_enabled is persisted
        assert source.rendered_annotation_ids(track.track_id) == ("old-value",)
    finally:
        if prepared is not None:
            prepared.close()
            if isValid(prepared.widget):
                delete(prepared.widget)
        source.close()
        if isValid(source):
            delete(source)
        qapp.processEvents()


@pytest.mark.parametrize("header_language", ["all", None, "ru"])
def test_universal_linked_header_remains_language_selectable(qapp, header_language):
    fixed = header_language == "ru"
    session = _session()
    dataset = session.current_dataset
    assert dataset is not None
    controller = MasterlogTemplateController(session)
    header = controller.create_header_template("Shared", preferred_orientation="landscape")
    controller.set_header_variant_metadata(
        header.template_id, language=header_language, family_id="review-local-family"
    )
    forms = [
        _form(lang.value, "C1", lang, FormPageOrientation.LANDSCAPE, header.template_id)
        for lang in AppLanguage
    ]
    source = TabletView(language=AppLanguage.EN)
    dialog = None
    try:
        source.resize(900, 700)
        source.set_layout_and_dataset(
            FormApplyEngine().build_layout(forms[0], dataset).layout, dataset
        )
        source.show()
        qapp.processEvents()

        def select(ident, lang, ori):
            selected = choose_header_variant(
                forms,
                header=resolve_catalog_header(session.project.masterlog_templates, ident),
                header_id=ident,
                active_family_id="review-local-family",
                language=lang,
                orientation=FormPageOrientation(ori.value),
            )
            return describe_variant_print(
                source, dataset=dataset, selection=selected, source_family_id="review-local-family"
            )

        dialog = PrintCenterDialog(
            language=AppLanguage.EN,
            initial_page=PrintPageSettings(orientation=PrintOrientation.LANDSCAPE),
            initial_preferences=PrintExportPreferences(output_language=AppLanguage.RU),
            initial_header_template_id=header.template_id,
            header_choices=((header.template_id, "Shared"),),
            header_orientation_by_id={header.template_id: "landscape"},
            linked_variant_callback=select,
            track_print_options=tuple(
                PrintTrackOption(t.definition.track_id, t.definition.title)
                for t in source.printable_tracks()
            ),
        )
        assert dialog.linked_variant.selection.language is AppLanguage.RU
        assert dialog.report_output_language.isEnabled() is not fixed
        if not fixed:
            for language in [AppLanguage.KK, AppLanguage.EN, AppLanguage.RU]:
                dialog.report_output_language.setCurrentIndex(
                    dialog.report_output_language.findData(language)
                )
                assert dialog.linked_variant.selection.language is language
                assert dialog.header_combo.currentData() == header.template_id
                assert dialog.job_settings(allow_missing_target=True).output_language is language
    finally:
        if dialog is not None:
            dialog.close()
            if isValid(dialog):
                delete(dialog)
        source.close()
        if isValid(source):
            delete(source)
        qapp.processEvents()


def test_linked_print_center_reopens_origin_with_saved_header_and_pagination(
    qapp, tmp_path, monkeypatch
):
    variants = factory_print_variants()
    source = next(
        v
        for v in variants
        if "masterlog" in v.family_id
        and v.language is AppLanguage.EN
        and v.orientation is FormPageOrientation.PORTRAIT
    )
    target = next(
        v
        for v in variants
        if "composite" in v.family_id
        and v.language is AppLanguage.KK
        and v.orientation is FormPageOrientation.LANDSCAPE
    )
    session, _ = make_session()
    dataset = session.current_dataset
    assert dataset is not None
    window = MainWindow()
    prefs = {}
    calls = []
    profile = type(window.user_profile_settings)
    monkeypatch.setattr(
        profile,
        "print_export_preferences_for_form",
        lambda self, ident: prefs.get(
            ident, PrintExportPreferences(output_format=PrintOutputFormat.PDF)
        ),
    )
    monkeypatch.setattr(
        profile,
        "save_print_export_preferences_for_form",
        lambda self, ident, pref: prefs.__setitem__(ident, pref),
    )
    monkeypatch.setattr(profile, "save_print_page_settings", lambda *args: None)
    monkeypatch.setattr(MainWindow, "_execute_linked_print_job", lambda *args, **kw: None)

    def exec_dialog(dialog):
        calls.append(dialog)
        dialog.path_input.setText(str(tmp_path / "saved.pdf"))
        if len(calls) == 1:
            dialog.header_combo.setCurrentIndex(
                dialog.header_combo.findData(target.header_catalog_id)
            )
            dialog.auto_units_per_page_check.setChecked(False)
            dialog.units_per_page_input.setValue(17.0)
            assert dialog.preferences().units_per_page == 17.0
            return QDialog.DialogCode.Accepted
        assert dialog.header_combo.currentData() == target.header_catalog_id
        assert dialog.linked_variant.selection.form.form_id == target.form.form_id
        assert dialog.preferences().output_language is AppLanguage.KK
        assert not dialog.preferences().auto_units_per_page
        assert dialog.preferences().units_per_page == 17.0
        return QDialog.DialogCode.Rejected

    monkeypatch.setattr(PrintCenterDialog, "exec", exec_dialog)
    try:
        bind_session(window, session)
        window.form_repository = FormRepository(tmp_path / "forms")
        window.tablet_view.set_layout_and_dataset(
            FormApplyEngine().build_layout(source.form, dataset).layout, dataset
        )
        before = deepcopy(window.tablet_view.layout_model)
        window.open_print_center(widget=window.tablet_view, report_form=source.form)
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        window.open_print_center(widget=window.tablet_view, report_form=source.form)
        assert window.tablet_view.layout_model == before
        assert source.form.form_id in prefs and target.form.form_id in prefs
    finally:
        session.dirty = False
        window.close()
        if isValid(window):
            delete(window)
        qapp.processEvents()


def test_universal_header_thumbnail_follows_report_language(qapp, tmp_path, monkeypatch):
    from geoworkbench.domain.models import MasterlogHeaderElement
    from geoworkbench.printing import masterlog_renderer

    session, _ = make_session()
    controller = MasterlogTemplateController(session)
    header = controller.create_header_template("Shared", preferred_orientation="portrait")
    controller.set_header_variant_metadata(
        header.template_id, language="all", family_id="review-local-family",
    )
    labels = {AppLanguage.RU: "Скважина", AppLanguage.KK: "Ұңғыма", AppLanguage.EN: "Well"}
    header.header_elements = [
        MasterlogHeaderElement(
            "language-probe", "text", 4., 4., 120., 10.,
            {"text": "Fallback", **{f"text_{lang.value}": value for lang, value in labels.items()}},
        ),
    ]
    forms = [
        _form(f"Shared {lang.value}", "ROP", lang, FormPageOrientation.PORTRAIT, header.template_id)
        for lang in labels
    ]
    repository = FormRepository(tmp_path / "forms")
    for form in forms:
        repository.save(form)
    painted = []
    original_text = masterlog_renderer._header_text

    def record_text(element, session, template, language):
        value = original_text(element, session, template, language)
        if element.element_id == "language-probe":
            painted.append(value)
        return value

    def inspect(dialog):
        assert dialog.header_combo.currentData() == header.template_id
        dialog.header_preview_toggle.setChecked(True)
        for language in (AppLanguage.RU, AppLanguage.KK, AppLanguage.EN, AppLanguage.RU):
            combo = dialog.report_output_language
            combo.setCurrentIndex(combo.findData(language))
            assert dialog.linked_variant.selection.language is language
            assert dialog.job_settings(allow_missing_target=True).output_language is language
            assert painted and painted[-1] == labels[language]
            painted.clear()
        return QDialog.DialogCode.Rejected

    window = MainWindow(language=AppLanguage.EN)
    try:
        bind_session(window, session)
        window.form_repository = repository
        window.print_page_settings = PrintPageSettings(orientation=PrintOrientation.PORTRAIT)
        window.tablet_view.set_layout_and_dataset(
            FormApplyEngine().build_layout(forms[0], session.current_dataset).layout,
            session.current_dataset,
        )
        monkeypatch.setattr(
            type(window.user_profile_settings), "print_export_preferences_for_form",
            lambda self, ident: PrintExportPreferences(
                output_format=PrintOutputFormat.PDF, output_language=AppLanguage.RU,
                header_selection_explicit=True, header_template_id=header.template_id,
            ),
        )
        monkeypatch.setattr(masterlog_renderer, "_header_text", record_text)
        monkeypatch.setattr(PrintCenterDialog, "exec", inspect)
        window.open_print_center(widget=window.tablet_view, report_form=forms[0])
    finally:
        session.dirty = False
        window.close()
        if isValid(window):
            delete(window)
        qapp.processEvents()
