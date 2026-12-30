from __future__ import annotations

from copy import deepcopy
from dataclasses import replace

import fitz
import pytest

from geoworkbench.domain.models import CanvasObject
from geoworkbench.forms.models import FormPageOrientation
from geoworkbench.forms.print_variants import factory_print_variants
from geoworkbench.printing.header_catalog import resolve_catalog_header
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
    # The explicit factory header family stays authoritative even when a
    # different user family happens to reference that factory header.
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
