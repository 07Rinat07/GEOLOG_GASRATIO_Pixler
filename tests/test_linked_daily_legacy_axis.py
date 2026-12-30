from copy import deepcopy

import fitz
import numpy as np
import pytest
from shiboken6 import delete, isValid

from geoworkbench.forms.apply import FormApplyEngine
from geoworkbench.forms.models import FormPageOrientation
from geoworkbench.forms.print_variants import factory_print_variants
from geoworkbench.printing.document_export import export_document_pdf
from geoworkbench.printing.document_renderer import PrintDocumentContext, build_document_plan
from geoworkbench.printing.header_catalog import resolve_catalog_header
from geoworkbench.printing.page_settings import PrintOrientation, PrintPageSettings
from geoworkbench.printing.pagination import PrintPaginationSettings, PrintRangeMode
from geoworkbench.printing.print_job import PrintJobSettings, PrintOutputFormat
from geoworkbench.printing.print_variant_handoff import (
    choose_header_variant,
    describe_variant_print,
    prepare_variant_print,
    PrintVariantError,
)
from geoworkbench.services.localization import AppLanguage
from geoworkbench.tablet.tablet_view import TabletView
from test_gs2_form_axis_hotfix_0789 import _geoscape_dataset


@pytest.mark.parametrize("language", list(AppLanguage))
@pytest.mark.parametrize("absolute", [True, False])
def test_linked_daily_legacy_axis_preserves_original_and_exports(
    qapp, tmp_path, language, absolute
):
    dataset = _geoscape_dataset(active_index_id="relative")
    if not absolute:
        dataset.parameters.clear()
    variants = factory_print_variants()
    source_variant = next(
        v
        for v in variants
        if "daily" in v.family_id
        and v.language is AppLanguage.EN
        and v.orientation is FormPageOrientation.PORTRAIT
    )
    target = next(
        v
        for v in variants
        if v.family_id == source_variant.family_id
        and v.language is language
        and v.orientation is FormPageOrientation.LANDSCAPE
    )
    for column in target.form.columns:
        for track in column.tracks:
            for binding in track.bindings:
                mnemonic = binding.source_mnemonic or binding.canonical_parameter_id
                if dataset.curve_by_mnemonic(mnemonic) is None:
                    dataset.upsert_curve(mnemonic, np.array([1.0, 2.0, 3.0]), unit=binding.unit)
    source = TabletView(language=AppLanguage.EN)
    prepared = None
    clone = None
    try:
        source.resize(1000, 760)
        source.set_layout_and_dataset(
            FormApplyEngine().build_layout(source_variant.form, dataset).layout, dataset
        )
        source.show()
        qapp.processEvents()
        expected_axis = "calendar" if absolute else "relative"
        assert source.vertical_index_id == expected_axis
        original = deepcopy(source.layout_model)
        visible = source.visible_depth_range
        header = resolve_catalog_header({}, target.header_catalog_id)
        selected = choose_header_variant(
            [item.form for item in variants],
            header=header,
            header_id=target.header_catalog_id,
            active_family_id=target.family_id,
            language=language,
            orientation=target.orientation,
        )
        candidate = FormApplyEngine().build_layout(selected.form, dataset).layout
        assert candidate.vertical_index_id == "relative"
        # Direct clone API must reconcile without mutating caller-owned layout.
        clone = source.create_variant_print_clone(
            candidate, dataset=dataset, track_mapping={}, language=language
        )
        assert clone.vertical_index_id == expected_axis
        assert candidate.vertical_index_id == "relative"
        assert clone.visible_depth_range == visible
        clone.close()
        if isValid(clone):
            delete(clone)
        clone = None
        presentation = describe_variant_print(
            source, dataset=dataset, selection=selected, source_family_id=target.family_id
        )
        assert presentation.selection.form.form_id == target.form.form_id
        job = PrintJobSettings(
            output_format=PrintOutputFormat.PDF,
            target=tmp_path / "daily.pdf",
            header_template_id=target.header_catalog_id,
            output_language=language,
            page=PrintPageSettings(orientation=PrintOrientation.LANDSCAPE),
            pagination=PrintPaginationSettings(
                range_mode=PrintRangeMode.CURRENT, units_per_page=2.0
            ),
            dpi=150,
        )
        prepared = prepare_variant_print(source, dataset=dataset, selection=selected, job=job)
        assert prepared.widget.vertical_index_id == expected_axis
        assert prepared.widget.visible_depth_range == visible
        context = PrintDocumentContext(target.form.name, language=language, header_template=header)
        plan = build_document_plan(prepared.widget, prepared.job, context=context)
        result = export_document_pdf(
            prepared.widget, prepared.job.target, prepared.job, context=context, overwrite=True
        )
        with fitz.open(prepared.job.target) as pdf:
            assert len(pdf) == result.page_count == plan.page_count
            assert all(p.rect.width > p.rect.height for p in pdf)
            assert any(p.get_image_info() for p in pdf)
        assert dataset.active_index_id == "relative"
        assert source.layout_model == original
        assert source.visible_depth_range == visible
        depth_variant = next(
            v for v in variants if "masterlog" in v.family_id and v.language is language
        )
        depth_header = resolve_catalog_header({}, depth_variant.header_catalog_id)
        depth_selection = choose_header_variant(
            [item.form for item in variants],
            header=depth_header,
            header_id=depth_variant.header_catalog_id,
            active_family_id=depth_variant.family_id,
            language=language,
            orientation=depth_variant.orientation,
        )
        with pytest.raises(PrintVariantError):
            describe_variant_print(source, dataset=dataset, selection=depth_selection)
    finally:
        if clone is not None and isValid(clone):
            clone.close()
            delete(clone)
        if prepared is not None:
            prepared.close()
            if isValid(prepared.widget):
                delete(prepared.widget)
        source.close()
        if isValid(source):
            delete(source)
        qapp.processEvents()
