from __future__ import annotations

from copy import deepcopy
from dataclasses import replace

import fitz
import numpy as np
import pytest
from PySide6.QtCore import QRectF
from PySide6.QtGui import QPageLayout, QPainter, QPdfWriter
from shiboken6 import delete, isValid

from geoworkbench.domain.models import Dataset, DatasetKind, DepthDomain
from geoworkbench.forms.apply import FormApplyEngine
from geoworkbench.forms.models import FormAxisKind, FormPageOrientation
from geoworkbench.forms.print_variants import factory_print_variants
from geoworkbench.printing.document_renderer import (
    PrintDocumentContext, build_document_plan, paint_document_pages,
)
from geoworkbench.printing.header_catalog import resolve_catalog_header
from geoworkbench.printing.page_renderer import PageDepthCoordinateProbe
from geoworkbench.printing.page_settings import PrintOrientation, PrintPageSettings, PrintPageFormat
from geoworkbench.printing.pagination import PrintPaginationSettings, PrintRangeMode
from geoworkbench.printing.print_job import PrintJobSettings, PrintOutputFormat, PrintHeaderPlacement
from geoworkbench.printing.print_layout import PrintScaleMode
from geoworkbench.printing.print_variant_handoff import choose_header_variant, prepare_variant_print
from geoworkbench.project.session import ProjectSession
from geoworkbench.services.localization import AppLanguage
from geoworkbench.tablet.tablet_view import TabletView
from test_interpretation_report import _session


# Each Windows child owns only 30 variants. Keep every geometry assertion
# in the shared helper, with explicit media/placement entry points.
@pytest.mark.parametrize("chosen", factory_print_variants(),
                         ids=lambda v: f"{v.family_id}-{v.language.value}-{v.orientation.value}")
def test_linked_fit_density_a4_first_page(qapp, tmp_path, monkeypatch, chosen):
    _assert_linked_fit_density(qapp, tmp_path, monkeypatch, chosen, False, PrintPageFormat.A4)


@pytest.mark.parametrize("chosen", factory_print_variants(),
                         ids=lambda v: f"{v.family_id}-{v.language.value}-{v.orientation.value}")
def test_linked_fit_density_a4_every_page(qapp, tmp_path, monkeypatch, chosen):
    _assert_linked_fit_density(qapp, tmp_path, monkeypatch, chosen, True, PrintPageFormat.A4)


@pytest.mark.parametrize("chosen", factory_print_variants(),
                         ids=lambda v: f"{v.family_id}-{v.language.value}-{v.orientation.value}")
def test_linked_fit_density_a3_first_page(qapp, tmp_path, monkeypatch, chosen):
    _assert_linked_fit_density(qapp, tmp_path, monkeypatch, chosen, False, PrintPageFormat.A3)


@pytest.mark.parametrize("chosen", factory_print_variants(),
                         ids=lambda v: f"{v.family_id}-{v.language.value}-{v.orientation.value}")
def test_linked_fit_density_a3_every_page(qapp, tmp_path, monkeypatch, chosen):
    _assert_linked_fit_density(qapp, tmp_path, monkeypatch, chosen, True, PrintPageFormat.A3)


def _assert_linked_fit_density(qapp, tmp_path, monkeypatch, chosen, every_page, paper_format, overlap=0.):
    variants = factory_print_variants()
    source = next(v for v in variants if (
        v.family_id == chosen.family_id if chosen.form.axis_kind is FormAxisKind.TIME
        else "masterlog" in v.family_id
    ) and v.language is AppLanguage.EN and v.orientation is FormPageOrientation.PORTRAIT)
    session = _session()
    dataset = session.current_dataset
    assert dataset is not None
    if chosen.form.axis_kind is FormAxisKind.TIME:
        dataset = Dataset("linked-time", "Synthetic time", DatasetKind.GTI, DepthDomain.TIME,
                          np.linspace(0., 20., 21))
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
    view.set_layout_and_dataset(FormApplyEngine().build_layout(source.form, dataset).layout, dataset)
    view.show()
    qapp.processEvents()
    original = deepcopy(view.layout_model)
    actual_range = view.visible_depth_range
    assert actual_range is not None
    header = resolve_catalog_header({}, chosen.header_catalog_id)
    selected = choose_header_variant([v.form for v in variants], header=header,
                                     header_id=chosen.header_catalog_id, active_family_id=source.family_id,
                                     language=AppLanguage.EN, orientation=FormPageOrientation.PORTRAIT)
    job = PrintJobSettings(
        output_format=PrintOutputFormat.PDF, target=tmp_path/"density.pdf", dpi=150,
        output_language=AppLanguage.EN, header_template_id=chosen.header_catalog_id,
        page=PrintPageSettings(page_format=paper_format, orientation=PrintOrientation.PORTRAIT),
        pagination=(PrintPaginationSettings(range_mode=PrintRangeMode.FULL, units_per_page=10.0, overlap=overlap)
                    if every_page else
                    PrintPaginationSettings(range_mode=PrintRangeMode.CURRENT, auto_units_per_page=True)),
        header_placement=(PrintHeaderPlacement.EVERY_PAGE if every_page else PrintHeaderPlacement.FIRST_PAGE),
        strict_unicode=False,
    )
    prepared = None
    writer = None
    painter = None
    try:
        prepared = prepare_variant_print(view, dataset=dataset, selection=selected, job=job)
        job = prepared.job
        tablet = prepared.widget
        context = PrintDocumentContext(chosen.form.name, language=chosen.language,
                                       header_template=header, session=session)
        if overlap:
            zero = build_document_plan(tablet, replace(job, pagination=replace(job.pagination, overlap=0.)),
                                       context=context)
            capacity = min(zero.first_page_units_per_page, zero.resolved_units_per_page)
            if overlap >= capacity:
                # The very short first sheet cannot contain the requested
                # overlap and advance. Require explicit refusal, then model
                # the user choosing a feasible smaller overlap.
                with pytest.raises(ValueError, match=_overlap_error(chosen.language)):
                    build_document_plan(tablet, job, context=context)
                overlap = capacity / 2
                job = replace(job, pagination=replace(job.pagination, overlap=overlap))
        plan = build_document_plan(tablet, job, context=context)
        graph_pages = [p for p in plan.pages if p.has_vertical_range]
        expected_range = view.printable_vertical_range() if every_page else actual_range
        assert graph_pages and (graph_pages[0].start, graph_pages[-1].end) == expected_range
        if every_page:
            assert len(graph_pages) >= 2
        if overlap:
            assert all(a.end - b.start == pytest.approx(overlap)
                       for a, b in zip(graph_pages, graph_pages[1:]))
        else:
            assert all(a.end == b.start for a, b in zip(graph_pages, graph_pages[1:]))
        ratios = []
        writer = QPdfWriter(str(job.target))
        writer.setResolution(job.dpi)
        writer.setPageSize(job.page.qt_page_size)
        writer.setPageOrientation(
            QPageLayout.Orientation.Landscape if chosen.orientation is FormPageOrientation.LANDSCAPE
            else QPageLayout.Orientation.Portrait)
        writer.setPageMargins(job.page.qt_margins, QPageLayout.Unit.Millimeter)

        def sample_values(page):
            return tuple(page.start + (page.end - page.start) * fraction for fraction in (.2, .5, .8))

        def receive_samples(page, values, samples):
            assert len(samples) == len(tablet.printable_tracks())
            for item in samples:
                ys = [y for _, y in item]
                assert ys[0] < ys[1] < ys[2]
                assert ys[1] - ys[0] == pytest.approx(ys[2] - ys[1], abs=1e-5)
                ratios.append((page.index, (ys[2] - ys[0]) / (values[-1] - values[0])))

        def probe(page, _document_plan):
            values = sample_values(page)
            return PageDepthCoordinateProbe(
                values, writer.logicalDpiY(),
                lambda coords: receive_samples(page, values, [item.samples_mm for item in coords]),
            )

        depth_probe = probe
        if tablet.vertical_axis_is_time:
            from geoworkbench.printing import document_renderer, page_renderer
            from geoworkbench.printing.tablet_print import physical_depth_samples_from_placement

            # The production physical-depth probe must continue to reject
            # time axes. Measure ordinary time-renderer pixel placements
            # independently, without enabling depth verification for time.
            with pytest.raises(ValueError, match="depth range"):
                document_renderer._require_depth_probe_widget(tablet)
            depth_probe = None
            active_page = None
            original_page = document_renderer.paint_document_page
            original_capture = page_renderer.capture_tablet_print_snapshot
            original_paint = page_renderer.paint_tablet_snapshot

            def observe_page(*args, **kwargs):
                nonlocal active_page
                active_page = kwargs["page"]
                try:
                    return original_page(*args, **kwargs)
                finally:
                    active_page = None

            def observe_capture(*args, **kwargs):
                if active_page is not None and active_page.has_vertical_range:
                    kwargs["depth_sample_values"] = sample_values(active_page)
                return original_capture(*args, **kwargs)

            def observe_paint(painter, rect, snapshot, **kwargs):
                if active_page is None or not active_page.has_vertical_range:
                    return original_paint(painter, rect, snapshot, **kwargs)
                placements = []
                kwargs["on_raster_placement"] = placements.append
                result = original_paint(painter, rect, snapshot, **kwargs)
                by_track = {item.track_index: item for item in placements}
                assert len(by_track) == len(snapshot.depth_raster_samples)
                mapped = [
                    physical_depth_samples_from_placement(
                        item, by_track[item.track_index], device_dpi_y=writer.logicalDpiY(),
                    ) for item in snapshot.depth_raster_samples
                ]
                receive_samples(active_page, sample_values(active_page), mapped)
                return result

            monkeypatch.setattr(document_renderer, "paint_document_page", observe_page)
            monkeypatch.setattr(page_renderer, "capture_tablet_print_snapshot", observe_capture)
            monkeypatch.setattr(page_renderer, "paint_tablet_snapshot", observe_paint)

        painter = QPainter(writer)
        actual_plan = paint_document_pages(
            tablet, painter, writer, QRectF(0., 0., writer.width(), writer.height()),
            job=job, context=context, depth_probe_factory=depth_probe,
        )
        painter.end()
        painter = None
        delete(writer)
        writer = None
        assert actual_plan == plan
        assert {p for p, _ in ratios} == {p.index for p in graph_pages}
        assert ratios and min(r for _, r in ratios) > 0.
        # Digital Fit is not a calibrated physical 1:N scale. However a
        # border or frame must not distort the relative vertical plot density
        # on the first sheet compared with continuation sheets.
        assert max(r for _, r in ratios) <= 1.02 * min(r for _, r in ratios), ratios
        with fitz.open(job.target) as pdf:
            assert len(pdf) == plan.page_count
            assert all((p.rect.width > p.rect.height) == (chosen.orientation is FormPageOrientation.LANDSCAPE)
                       for p in pdf)
        assert view.layout_model == original and view.visible_depth_range == actual_range
    finally:
        if painter is not None:
            painter.end()
        if writer is not None:
            delete(writer)
        if prepared is not None:
            prepared.close()
            if isValid(prepared.widget):
                delete(prepared.widget)
        view.close()
        if isValid(view):
            delete(view)
        qapp.processEvents()


@pytest.mark.parametrize("chosen", factory_print_variants(),
                         ids=lambda v: f"{v.family_id}-{v.language.value}-{v.orientation.value}")
def test_linked_vertical_overlap_a4_fit(qapp, tmp_path, chosen):
    _assert_linked_vertical_overlap(qapp, tmp_path, chosen, PrintPageFormat.A4, PrintScaleMode.FIT)


@pytest.mark.parametrize("chosen", factory_print_variants(),
                         ids=lambda v: f"{v.family_id}-{v.language.value}-{v.orientation.value}")
def test_linked_vertical_overlap_a4_actual_size(qapp, tmp_path, chosen):
    _assert_linked_vertical_overlap(qapp, tmp_path, chosen, PrintPageFormat.A4, PrintScaleMode.ACTUAL_SIZE)


@pytest.mark.parametrize("chosen", factory_print_variants(),
                         ids=lambda v: f"{v.family_id}-{v.language.value}-{v.orientation.value}")
def test_linked_vertical_overlap_a3_fit(qapp, tmp_path, chosen):
    _assert_linked_vertical_overlap(qapp, tmp_path, chosen, PrintPageFormat.A3, PrintScaleMode.FIT)


@pytest.mark.parametrize("chosen", factory_print_variants(),
                         ids=lambda v: f"{v.family_id}-{v.language.value}-{v.orientation.value}")
def test_linked_vertical_overlap_a3_actual_size(qapp, tmp_path, chosen):
    _assert_linked_vertical_overlap(qapp, tmp_path, chosen, PrintPageFormat.A3, PrintScaleMode.ACTUAL_SIZE)

def _assert_linked_vertical_overlap(qapp, tmp_path, chosen, media, scale):
    variants = factory_print_variants()
    source = next(v for v in variants if (
        v.family_id == chosen.family_id if chosen.form.axis_kind is FormAxisKind.TIME
        else "masterlog" in v.family_id
    ) and v.language is AppLanguage.EN and v.orientation is FormPageOrientation.PORTRAIT)
    session = _session()
    dataset = session.current_dataset
    assert dataset is not None
    if chosen.form.axis_kind is FormAxisKind.TIME:
        dataset = Dataset("overlap-time", "Synthetic time", DatasetKind.GTI, DepthDomain.TIME,
                          np.linspace(0., 20., 21))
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
    view.set_layout_and_dataset(FormApplyEngine().build_layout(source.form, dataset).layout, dataset)
    view.show()
    qapp.processEvents()
    original = deepcopy(view.layout_model)
    natural_range = view.printable_vertical_range()
    assert natural_range is not None
    header = resolve_catalog_header({}, chosen.header_catalog_id)
    selected = choose_header_variant([v.form for v in variants], header=header,
                                     header_id=chosen.header_catalog_id, active_family_id=source.family_id,
                                     language=AppLanguage.EN, orientation=FormPageOrientation.PORTRAIT)
    job = PrintJobSettings(
        output_format=PrintOutputFormat.PDF, target=tmp_path/"overlap-matrix.pdf", dpi=96,
        output_language=AppLanguage.EN, header_template_id=chosen.header_catalog_id,
        page=PrintPageSettings(page_format=media, scale_mode=scale, orientation=PrintOrientation.PORTRAIT),
        pagination=PrintPaginationSettings(range_mode=PrintRangeMode.FULL,
                                           units_per_page=10., overlap=1.),
        header_placement=PrintHeaderPlacement.EVERY_PAGE,
    )
    prepared = None
    try:
        prepared = prepare_variant_print(view, dataset=dataset, selection=selected, job=job)
        job = prepared.job
        tablet = prepared.widget
        context = PrintDocumentContext(chosen.form.name, language=chosen.language,
                                       header_template=header, session=session)
        zero = build_document_plan(tablet, replace(job, pagination=replace(job.pagination, overlap=0.)),
                                   context=context)
        capacity = min(zero.first_page_units_per_page, zero.resolved_units_per_page)
        overlap = 1.
        if overlap >= capacity:
            with pytest.raises(ValueError, match=_overlap_error(chosen.language)):
                build_document_plan(tablet, job, context=context)
            overlap = capacity / 2
        for overlap in (overlap, 0.):
            plan = build_document_plan(tablet, replace(job, pagination=replace(job.pagination, overlap=overlap)),
                                       context=context)
            groups = {}
            for page in plan.pages:
                if page.has_vertical_range:
                    groups.setdefault(page.vertical.index, []).append(page)
            slices = [group[0].vertical for group in groups.values()]
            assert len(slices) >= 2
            assert (slices[0].start, slices[-1].end) == pytest.approx(natural_range)
            assert all(before.end - after.start == pytest.approx(overlap)
                       for before, after in zip(slices, slices[1:]))
            assert all(before.end < after.end for before, after in zip(slices, slices[1:]))
            for group in groups.values():
                assert all(page.vertical == group[0].vertical for page in group)
                assert [page.continuation.index for page in group] == list(range(1, len(group)+1))
            horizontal = tuple(page.continuation for page in next(iter(groups.values())))
            if overlap:
                expected_horizontal = horizontal
            else:
                assert horizontal == expected_horizontal
        assert view.layout_model == original
    finally:
        if prepared is not None:
            prepared.close()
            if isValid(prepared.widget):
                delete(prepared.widget)
        view.close()
        if isValid(view):
            delete(view)
        qapp.processEvents()

@pytest.mark.parametrize("chosen", factory_print_variants(),
                         ids=lambda v: f"{v.family_id}-{v.language.value}-{v.orientation.value}")
def test_linked_fit_overlap_density_a4_every_page(qapp, tmp_path, monkeypatch, chosen):
    _assert_linked_fit_density(qapp, tmp_path, monkeypatch, chosen, True, PrintPageFormat.A4, overlap=1.)

def _overlap_error(language):
    return {
        AppLanguage.RU: "Заданное вертикальное перекрытие",
        AppLanguage.KK: "Берілген тік қабаттасу",
        AppLanguage.EN: "The requested vertical overlap",
    }[language]
