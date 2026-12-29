"""Final PPTX bytes, provenance and transaction recovery are one contract."""
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
from zipfile import ZipFile

import pytest

from geoworkbench.printing import interpretation_presentation_pptx_publication as publication
from geoworkbench.printing.interpretation_presentation_pptx_chart import prepare_presentation_pptx_charts
from geoworkbench.printing.interpretation_presentation_pptx_export import export_linked_presentation_pptx
from geoworkbench.printing.interpretation_presentation_pptx_package import PptxHighlight, PptxSlide, PptxText
from geoworkbench.services.interpretation_presentation_chart_placement import PlacementRect
from geoworkbench.services.interpretation_presentation_page_map import PresentationCardPagination
from geoworkbench.services.report_output_transaction import execute_report_output_transaction
from geoworkbench.services.report_passport import (
    ReportKind, ReportPassportBuilder, ReportPassportRequest, ReportRenderSettings,
    load_report_passport, passport_sidecar_path,
)
from test_interpretation_presentation_chart_pages import _build
from test_interpretation_presentation_chart_selection import _context


def _render_slides(layout):
    chart_slides = prepare_presentation_pptx_charts(layout)
    targets = {entry.object_id: entry.first_card_index for entry in layout.navigation}
    slides = []
    for page, slide in zip(layout.pages, chart_slides.slides, strict=True):
        controls = [PptxText("title", PlacementRect(520, 20, 930, 60), "Interpretation")]
        if page.page.kind == "overview":
            controls.extend(
                PptxText(f"row:{key}", PlacementRect(520, 100 + i * 35, 930, 130 + i * 35),
                         key, jump_to=targets[key])
                for i, key in enumerate(page.page.object_ids)
            )
        elif page.page.kind == "card":
            controls.append(PptxText("return", PlacementRect(520, 460, 930, 500),
                                     "Back to overview", jump_to=page.page.return_overview_index))
        slides.append(PptxSlide((*slide.shapes, *controls)))
    return tuple(slides)


def _prepared(selected=("candidate:1", "candidate:0"), *, renderer=publication.LINKED_PPTX_RENDERER, overview_rows_per_page=1):
    session, _, source, approval = _context("pptx", selected)
    layout = _build(session, source, approval, tuple(
        PresentationCardPagination(key, 2 if i == 0 else 1) for i, key in enumerate(selected)
    ), overview_rows_per_page=overview_rows_per_page)
    slides = _render_slides(layout)
    capture = layout.capture
    geo = capture.geometry
    passport = ReportPassportBuilder().build(session, ReportPassportRequest(
        ReportKind.INTERPRETATION, "Interpretation", capture.language,
        ReportRenderSettings(renderer, "pptx",
                             options=publication.presentation_pptx_render_options(capture)),
        interval=(geo.top_depth, geo.bottom_depth),
    ))
    return layout, tuple(slides), passport


def _publish(path, prepared, check=lambda: None, **kwargs):
    return publication.publish_linked_presentation_pptx(path, *prepared,
                                                        validate_current_review=check, **kwargs)


@pytest.mark.parametrize("selected", ((), ("candidate:1", "candidate:0")))
def test_final_bytes_and_passport_publish_together(qapp, tmp_path, selected):
    path = tmp_path / "report.pptx"
    layout, slides, passport = _prepared(selected)
    calls = []

    def check():
        assert not path.exists()
        staged, = tmp_path.glob(".*.report-txn-*/*.pptx")
        assert passport_sidecar_path(staged).is_file()
        calls.append(staged.read_bytes())

    result = _publish(path, (layout, slides, passport), check)
    assert calls == [path.read_bytes()]
    with ZipFile(BytesIO(path.read_bytes())) as archive:
        assert archive.testzip() is None
    payload = load_report_passport(result.passport_path)
    assert payload["render"]["output_format"] == "pptx"
    assert payload["artifacts"][0]["sha256"] == sha256(path.read_bytes()).hexdigest()
    assert payload["artifacts"][0]["file_name"] == path.name


def test_stale_confirmation_preserves_prior_pair(qapp, tmp_path):
    path = tmp_path / "report.pptx"
    prepared = _prepared()
    result = _publish(path, prepared)
    previous = path.read_bytes(), result.passport_path.read_bytes()

    def stale():
        raise ValueError("approval changed")

    with pytest.raises(ValueError, match="approval changed"):
        _publish(path, prepared, stale, overwrite=True)
    assert (path.read_bytes(), result.passport_path.read_bytes()) == previous
    assert set(tmp_path.iterdir()) == {path, result.passport_path}
    second = _publish(path, prepared, overwrite=True)
    assert load_report_passport(second.passport_path)["artifacts"][0]["file_name"] == path.name


def test_corrupt_final_package_never_published(qapp, tmp_path, monkeypatch):
    path = tmp_path / "report.pptx"
    prepared = _prepared()
    result = _publish(path, prepared)
    previous = path.read_bytes(), result.passport_path.read_bytes()
    monkeypatch.setattr(publication, "render_presentation_pptx_package", lambda *_: b"bad zip")
    with pytest.raises(ValueError):
        _publish(path, prepared, overwrite=True)
    assert (path.read_bytes(), result.passport_path.read_bytes()) == previous
    assert set(tmp_path.iterdir()) == {path, result.passport_path}


@pytest.mark.parametrize("case", ("chart", "overview_link", "return_link", "count", "overlap", "blank"))
def test_incomplete_or_altered_slide_plan_is_rejected(qapp, tmp_path, case):
    layout, slides, passport = _prepared()
    modified = list(slides)
    if case == "count":
        modified.pop()
    elif case == "chart":
        modified[1] = PptxSlide(modified[1].shapes[1:])
    elif case == "overview_link":
        modified[1] = PptxSlide(modified[1].shapes[:-1])
    elif case == "return_link":
        modified[3] = PptxSlide((*modified[3].shapes[:-1], replace(modified[3].shapes[-1], jump_to=2)))
    elif case == "overlap":
        modified[1] = PptxSlide((*modified[1].shapes[:-1], replace(
            modified[1].shapes[-1], rect=modified[1].shapes[0].rect,
        )))
    else:
        modified[0] = PptxSlide(())
    with pytest.raises(ValueError):
        _publish(tmp_path / "report.pptx", (layout, tuple(modified), passport))
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("change", ("well", "dataset", "format", "options", "renderer"))
def test_mismatched_passport_rejected(qapp, tmp_path, change):
    layout, slides, passport = _prepared()
    if change == "well":
        passport = replace(passport, well_id="other")
    elif change == "dataset":
        passport = replace(passport, dataset_id="other")
    elif change == "format":
        passport = replace(passport, render=replace(passport.render, output_format="pdf"))
    elif change == "options":
        passport = replace(passport, render=replace(passport.render, options=()))
    else:
        passport = replace(passport, render=replace(passport.render, renderer="unrelated"))
    with pytest.raises(ValueError, match="passport does not match"):
        _publish(tmp_path / "report.pptx", (layout, slides, passport))
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("signed", (False, True))
def test_existing_unrelated_file_is_not_replaced(qapp, tmp_path, signed):
    path = tmp_path / "report.pptx"
    prepared = _prepared()
    if signed:
        foreign = _prepared(renderer="unrelated")[2]
        assert foreign.verify()

        def produce(staged):
            staged.write_bytes(b"unrelated")
            return staged

        # Build a genuine foreign passport through the same output transaction.
        result = execute_report_output_transaction(path, produce, foreign)
        original_passport = result.passport_path.read_bytes()
    else:
        path.write_bytes(b"unrelated")
    with pytest.raises(ValueError, match="Choose a new name"):
        _publish(path, prepared, overwrite=True)
    assert path.read_bytes() == b"unrelated"
    if signed:
        assert passport_sidecar_path(path).read_bytes() == original_passport
    else:
        assert not passport_sidecar_path(path).exists()


@pytest.mark.parametrize("stale", (False, True))
def test_export_seam_rechecks_live_approval_after_renderer(qapp, tmp_path, stale):
    session, _, source, approval = _context("pptx", ("candidate:1",))
    active = approval
    path = tmp_path / "export.pptx"

    def render(layout):
        nonlocal active
        result = _render_slides(layout)
        if stale:
            active = None
        return result

    def export():
        return export_linked_presentation_pptx(
            path, session, source.report, approval, get_active_confirmation=lambda: active,
            report_source=source, report_name="Interpretation", overview_rows_per_page=1,
            card_paginations=(PresentationCardPagination("candidate:1", 1),),
            overview_viewport=PlacementRect(20, 20, 500, 500),
            card_viewport=PlacementRect(36, 40, 320, 360), render_slides=render,
        )

    if stale:
        with pytest.raises(ValueError, match="active"):
            export()
        assert not list(tmp_path.iterdir())
    else:
        result = export()
        assert path.is_file()
        assert load_report_passport(result.passport_path)["render"]["output_format"] == "pptx"


@pytest.mark.parametrize("existing_pair", (False, True))
def test_overwrite_preserves_unrelated_numbered_pptx_and_passport(qapp, tmp_path, existing_pair):
    path = tmp_path / "report.pptx"
    neighbor = tmp_path / "report_page_001.pptx"
    prepared = _prepared()
    neighbor_result = _publish(neighbor, prepared)
    prior = neighbor.read_bytes(), neighbor_result.passport_path.read_bytes()
    if existing_pair:
        _publish(path, prepared)
    result = _publish(path, prepared, overwrite=True)
    assert result.primary_path == path
    assert load_report_passport(result.passport_path)["artifacts"][0]["file_name"] == path.name
    assert (neighbor.read_bytes(), neighbor_result.passport_path.read_bytes()) == prior
    assert load_report_passport(neighbor_result.passport_path)["artifacts"][0]["file_name"] == neighbor.name
    assert set(tmp_path.iterdir()) == {path, result.passport_path, neighbor, neighbor_result.passport_path}



@pytest.mark.parametrize("case", ("swapped", "coincident", "partial", "covered", "duplicate", "return_covered", "unlabeled", "wrong_name"))
def test_linked_navigation_rows_remain_independent_and_reachable(qapp, tmp_path, case):
    layout, slides, passport = _prepared(overview_rows_per_page=2)
    modified = list(slides)
    page_index = 2 if case == "return_covered" else 1
    shapes = list(modified[page_index].shapes)
    last = shapes[-1]
    first = shapes[-2]
    assert isinstance(last, PptxText)
    if case == "swapped":
        shapes[-2] = replace(first, jump_to=last.jump_to)
        shapes[-1] = replace(last, jump_to=first.jump_to)
    elif case == "coincident":
        shapes[-1] = replace(last, rect=first.rect)
    elif case == "partial":
        shapes[-1] = replace(last, rect=PlacementRect(520, 125, 930, 155))
    elif case in {"covered", "return_covered"}:
        shapes.append(PptxHighlight("cover", last.rect, "FFFFFF", opacity=100))
    elif case == "unlabeled":
        shapes[-1] = PptxHighlight(last.name, last.rect, "4080A0", opacity=80, jump_to=last.jump_to)
    elif case == "wrong_name":
        shapes[-1] = replace(last, name="wrong-id")
    elif case == "duplicate":
        shapes.append(replace(last, name="extra-link", rect=PlacementRect(520, 200, 930, 230)))
    modified[page_index] = PptxSlide(tuple(shapes))
    path = tmp_path / "report.pptx"
    original = _publish(path, (layout, slides, passport))
    before = path.read_bytes(), original.passport_path.read_bytes()
    with pytest.raises(ValueError):
        _publish(path, (layout, tuple(modified), passport), overwrite=True)
    assert (path.read_bytes(), original.passport_path.read_bytes()) == before



def test_nonlinked_background_behind_navigation_text_is_allowed(qapp, tmp_path):
    layout, slides, passport = _prepared(overview_rows_per_page=2)
    shapes = list(slides[1].shapes)
    row = shapes[-1]
    shapes.insert(len(shapes) - 1, PptxHighlight("row-background", row.rect, "DDEEFF", opacity=100))
    modified = list(slides)
    modified[1] = PptxSlide(tuple(shapes))
    result = _publish(tmp_path / "report.pptx", (layout, tuple(modified), passport))
    assert result.primary_path.is_file()
