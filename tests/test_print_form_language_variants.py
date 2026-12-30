from __future__ import annotations

from copy import deepcopy

import pytest

from geoworkbench.forms.catalog import resolve_form_family_member, visible_factory_forms
from geoworkbench.forms.codec import form_from_dict, form_to_dict
from geoworkbench.forms.models import FormAxisKind, FormDocument, FormPageOrientation
from geoworkbench.forms.print_variants import factory_print_variants, resolve_print_variant
from geoworkbench.forms.repository import FormRepository
from geoworkbench.printing.header_catalog import resolve_catalog_header
from geoworkbench.services.localization import AppLanguage


def test_every_visible_factory_family_has_six_authored_print_variants():
    variants = factory_print_variants()
    expected_families = {form.family_id for form in visible_factory_forms(None, "ru")}
    assert len(expected_families) >= 5
    assert len(variants) == 6 * len(expected_families)
    assert len({v.form.form_id for v in variants}) == len(variants)
    assert len({v.header_catalog_id for v in variants}) == len(variants)
    for family in expected_families:
        for language in AppLanguage:
            canonical = {form.preferred_page_orientation: form for form in visible_factory_forms(None, language.value)
                         if form.family_id == family}
            for orientation in FormPageOrientation:
                matching = [v for v in variants if (v.family_id, v.language, v.orientation)
                            == (family, language, orientation)]
                assert len(matching) == 1
                v = matching[0]
                assert v.form.authored_language == language.value
                assert v.form.read_only
                assert v.form.columns == canonical[orientation].columns
                assert v.form.form_id != canonical[orientation].form_id
                header = resolve_catalog_header({}, v.header_catalog_id)
                assert header.properties["preferred_language"] == language.value
                assert header.properties["preferred_orientation"] == orientation.value
                assert header.properties["form_family_id"] == family
                assert v.form.print_header_for_orientation(orientation.value) == v.header_catalog_id
                assert resolve_print_variant(
                    [x.form for x in variants], family_id=family,
                    language=language, orientation=orientation, header_catalog_id=v.header_catalog_id,
                ) == v.form
    # Canonical legacy IDs and columns remain untouched.
    assert len(visible_factory_forms(None, "ru")) == len(expected_families)*2


def test_language_metadata_roundtrip_and_safe_legacy_migration(tmp_path):
    factory = next(v.form for v in factory_print_variants()
                   if v.language is AppLanguage.KK and v.orientation is FormPageOrientation.LANDSCAPE)
    before = deepcopy(factory)
    custom = factory.editable_variant_copy(
        name="Customer", family_id="custom-family", authored_language="kk",
    )
    assert custom.read_only is False
    assert custom.family_id == "custom-family"
    assert custom.authored_language == "kk"
    assert custom.form_id != factory.form_id
    custom.columns[0].title = "Custom column"
    assert factory == before
    repo = FormRepository(tmp_path)
    repo.save(custom)
    restored = repo.load(custom.form_id)
    assert restored.authored_language == "kk" and restored.columns[0].title == "Custom column"
    raw = form_to_dict(custom)
    raw["schema_version"] = 20
    raw.pop("authored_language")
    migrated = form_from_dict(raw)
    assert migrated.authored_language is None
    assert migrated.family_id == custom.family_id
    assert migrated.columns == custom.columns
    assert resolve_form_family_member([migrated], family_id=custom.family_id,
                                      orientation=custom.preferred_page_orientation,
                                      language=AppLanguage.KK) is None


def test_variant_resolution_rejects_wrong_header_language_family_or_duplicate():
    variants = factory_print_variants()
    ru = next(v for v in variants if v.language is AppLanguage.RU)
    kk = next(v for v in variants if v.family_id == ru.family_id and v.language is AppLanguage.KK
              and v.orientation == ru.orientation)
    forms = [v.form for v in variants]
    assert resolve_print_variant(forms, family_id=ru.family_id, language=AppLanguage.RU,
                                 orientation=ru.orientation, header_catalog_id=kk.header_catalog_id) is None
    wrong_family = next(v for v in variants if v.family_id != ru.family_id
                        and v.header_catalog_id != ru.header_catalog_id)
    assert resolve_print_variant(forms, family_id=ru.family_id, language=AppLanguage.RU,
                                 orientation=ru.orientation, header_catalog_id=wrong_family.header_catalog_id) is None
    extra = ru.form.editable_variant_copy(name="Duplicate", family_id=ru.family_id, authored_language="ru")
    with pytest.raises(ValueError, match="Ambiguous"):
        resolve_print_variant([*forms, extra], family_id=ru.family_id, language=AppLanguage.RU,
                              orientation=ru.orientation, header_catalog_id=ru.header_catalog_id)
    with pytest.raises(ValueError):
        FormDocument("bad", "Bad", FormAxisKind.DEPTH, authored_language="de")


@pytest.mark.parametrize("language", list(AppLanguage))
def test_user_can_create_and_edit_language_family_metadata(qapp, tmp_path, monkeypatch, language):
    from PySide6.QtWidgets import QMessageBox
    from geoworkbench.ui.form_create_dialog import FormCreateDialog
    from geoworkbench.ui.form_structure_editor_dialog import FormStructureEditorDialog

    repository = FormRepository(tmp_path)
    create = FormCreateDialog([], language=language.value)
    try:
        create.name_input.setText("User family")
        create.form_language_combo.setCurrentIndex(create.form_language_combo.findData("kk"))
        create._accept()
        assert create.authored_language == "kk"
        first = FormDocument.create(create.form_name, create.axis_kind,
                                    authored_language=create.authored_language,
                                    preferred_page_orientation=create.page_orientation)
        repository.save(first)
    finally:
        create.close()
    source = first.editable_copy(name="Another variant")
    repository.save(source)
    editor = FormStructureEditorDialog(source, repository, language=language.value)
    original = deepcopy(source)
    messages = []
    monkeypatch.setattr(QMessageBox, "warning", lambda _p, _t, msg: messages.append(msg))
    try:
        editor.variant_family_combo.setCurrentIndex(editor.variant_family_combo.findData(first.family_id))
        editor.variant_language_combo.setCurrentIndex(editor.variant_language_combo.findData("kk"))
        editor._save()
        assert messages and editor.saved_form is None  # duplicate key rejected
        assert repository.load(source.form_id) == original
        editor.variant_language_combo.setCurrentIndex(editor.variant_language_combo.findData("en"))
        editor._save()
        restored = repository.load(source.form_id)
        assert restored.family_id == first.family_id
        assert restored.authored_language == "en"
        assert repository.load(first.form_id) == first
        # Revert draft metadata restores the saved selection, not a different family.
        editor.variant_language_combo.setCurrentIndex(editor.variant_language_combo.findData("ru"))
        editor._revert()
        assert editor.variant_language_combo.currentData() == "en"
        assert editor.variant_family_combo.currentData() == first.family_id
    finally:
        editor.close()


@pytest.mark.parametrize("variant", factory_print_variants(),
                         ids=lambda v: f"{v.family_id}-{v.language.value}-{v.orientation.value}")
def test_all_factory_variants_render_actual_localized_tablet_pdf(qapp, tmp_path, monkeypatch, variant):
    import fitz
    import numpy as np
    from geoworkbench.forms.apply import FormApplyEngine
    from geoworkbench.forms.templates import localized_factory_label
    from geoworkbench.printing.document_export import export_document_pdf
    from geoworkbench.printing.document_renderer import PrintDocumentContext, build_document_plan
    from geoworkbench.printing.page_settings import PrintOrientation, PrintPageSettings
    from geoworkbench.printing.pagination import PrintPaginationSettings, PrintRangeMode
    from geoworkbench.printing.print_job import PrintJobSettings, PrintOutputFormat
    from geoworkbench.tablet.tablet_view import TabletTrackWidget, TabletView
    from test_interpretation_report import _session

    session = _session()
    dataset = session.current_dataset
    assert dataset is not None
    expected_range = (500., 520.)
    if variant.form.axis_kind is FormAxisKind.TIME:
        from geoworkbench.domain.models import Dataset, DatasetKind, DepthDomain
        from geoworkbench.project.session import ProjectSession

        expected_range = (0., 20.)
        dataset = Dataset("daily-variant", "Synthetic time log", DatasetKind.GTI,
                          DepthDomain.TIME, np.linspace(*expected_range, 21))
        dataset.active_index.unit = "s"
        for index, mnemonic in enumerate(("TG", "ROP", "WOB", "RPM", "SPP"), 1):
            dataset.upsert_curve(mnemonic, np.linspace(index, index+10., 21), unit="")
        session = ProjectSession()
        session.add_dataset(dataset, "Synthetic time well")
    for column in variant.form.columns:
        for track in column.tracks:
            for binding in track.bindings:
                mnemonic = binding.source_mnemonic or binding.canonical_parameter_id
                if dataset.curve_by_mnemonic(mnemonic) is None:
                    dataset.upsert_curve(mnemonic, np.linspace(1., 2., len(dataset.depth)),
                                         unit=binding.unit)
    result = FormApplyEngine().build_layout(variant.form, dataset)
    assert result.resolved_count > 0
    # Deliberately use another UI language; the print variant's authored
    # language, not the active interface, must control rendered titles.
    ui_language = AppLanguage.EN if variant.language is not AppLanguage.EN else AppLanguage.RU
    view = TabletView(language=ui_language)
    view.resize(1000, 760)
    view.set_layout_and_dataset(result.layout, dataset)
    view.show()
    qapp.processEvents()
    before = view.visible_depth_range
    target = tmp_path / "variant.pdf"
    header = resolve_catalog_header({}, variant.header_catalog_id)
    job = PrintJobSettings(
        output_format=PrintOutputFormat.PDF, output_language=variant.language,
        target=target, dpi=96, strict_unicode=False,
        page=PrintPageSettings(orientation=PrintOrientation(variant.orientation.value)),
        pagination=PrintPaginationSettings(range_mode=PrintRangeMode.FULL, units_per_page=20.),
        header_template_id=variant.header_catalog_id,
    )
    context = PrintDocumentContext(variant.form.name, language=variant.language,
                                   header_template=header, session=session)
    captured_names = {}
    original_render = TabletTrackWidget.render

    def observe(widget, *args, **kwargs):
        captured_names.setdefault(widget.definition.track_id, set()).add(widget.title.text())
        return original_render(widget, *args, **kwargs)

    monkeypatch.setattr(TabletTrackWidget, "render", observe)
    try:
        plan = build_document_plan(view, job, context=context)
        graphs = [p for p in plan.pages if p.has_vertical_range]
        assert graphs and (graphs[0].start, graphs[-1].end) == expected_range
        assert all(a.end == b.start for a, b in zip(graphs, graphs[1:]))
        printed = export_document_pdf(view, target, job, context=context, overwrite=True)
        assert printed.page_count == plan.page_count
        assert view.visible_depth_range == before
        for track in result.layout.tracks:
            expected = localized_factory_label(track.title, variant.language)
            assert track.track_id in captured_names
            assert all(expected in title for title in captured_names[track.track_id]), (
                expected, captured_names[track.track_id],
            )
        with fitz.open(target) as pdf:
            for p, rendered in zip(plan.pages, pdf, strict=True):
                assert (rendered.rect.width > rendered.rect.height) == (
                    variant.orientation is FormPageOrientation.LANDSCAPE
                )
                if p.has_vertical_range:
                    images = [fitz.Rect(x["bbox"]) for x in rendered.get_image_info()]
                    assert len(images) == len(view.printable_tracks())
                    assert all(rendered.rect.contains(b) for b in images)
                    assert all(b.height > 1. for b in images)
    finally:
        view.close()
        qapp.processEvents()


def test_independent_copies_do_not_point_back_to_factory_family():
    for variant in factory_print_variants():
        source = variant.form
        before = deepcopy(source)
        independent = source.editable_copy()
        assert independent.print_header_template_id is None
        assert independent.print_header_template_ids == {}
        assert independent.columns == source.columns
        assert independent.authored_language == source.authored_language
        assert source == before
        same = source.editable_variant_copy(
            name="Same", family_id=source.family_id, authored_language=variant.language.value,
        )
        assert same.print_header_template_ids == source.print_header_template_ids
        assert same.print_header_template_id == variant.header_catalog_id
        changed = source.editable_variant_copy(
            name="Other", family_id="customer", authored_language=variant.language.value,
        )
        assert changed.print_header_template_id is None
        assert not changed.print_header_template_ids


def test_independent_copy_keeps_unscoped_header_links():
    source = visible_factory_forms(None, "ru")[0]
    before = deepcopy(source)
    clone = source.editable_copy()
    assert clone.print_header_template_ids == before.print_header_template_ids
    assert clone.print_header_template_id == before.print_header_template_id


@pytest.mark.parametrize("language", list(AppLanguage))
def test_changed_form_language_keeps_only_compatible_headers(language):
    from geoworkbench.forms.print_variants import retain_compatible_headers
    from geoworkbench.printing.header_catalog import catalog_items

    from geoworkbench.project.masterlog_template_controller import MasterlogTemplateController
    from geoworkbench.project.session import ProjectSession

    source = next(v.form for v in factory_print_variants() if v.language != language)
    form = deepcopy(source)
    session = ProjectSession()
    MasterlogTemplateController(session).create_header_template("Universal", preferred_orientation="both")
    choices = catalog_items(session.project.masterlog_templates, language, include_language_variants=True)
    form.authored_language = language.value
    retain_compatible_headers(form, choices)
    assert form.print_header_template_ids == {}
    assert form.print_header_template_id is None
    assert source.print_header_template_ids
    universal = next(item for item in choices if item.preferred_orientation == "both"
                     and item.preferred_language is None and item.form_family_id is None)
    form.print_header_template_ids = dict(source.print_header_template_ids)
    form.print_header_template_ids["landscape"] = universal.catalog_id
    form.print_header_template_id = universal.catalog_id
    retain_compatible_headers(form, choices)
    assert form.print_header_template_ids == {"landscape": universal.catalog_id}
    assert form.print_header_template_id == universal.catalog_id


@pytest.mark.parametrize("language", list(AppLanguage))
def test_add_header_does_not_inherit_selected_factory_family(qapp, monkeypatch, language):
    from PySide6.QtWidgets import QDialog

    from geoworkbench.project.masterlog_template_controller import MasterlogTemplateController
    from geoworkbench.project.session import ProjectSession
    from geoworkbench.ui.header_catalog_dialog import HeaderCatalogDialog
    from geoworkbench.ui.masterlog_header_dialog import MasterlogHeaderDialog

    session = ProjectSession()
    dialog = HeaderCatalogDialog(MasterlogTemplateController(session), language=language)
    try:
        linked = next(v for v in factory_print_variants() if v.language == language)
        dialog.refresh(linked.header_catalog_id)
        assert dialog.header_family_combo.currentData() == linked.family_id
        monkeypatch.setattr(dialog, "_ask_name", lambda *args: "Independent")
        monkeypatch.setattr(MasterlogHeaderDialog, "exec", lambda self: QDialog.DialogCode.Accepted)
        dialog._add()
        result = session.project.masterlog_templates[dialog._selected_id()]
        assert not result.properties.get("form_family_id")
        assert not result.properties.get("preferred_language")
    finally:
        dialog.close()
        dialog.deleteLater()
