"""A combined review is explicit, target-bound and tied to the live source."""
from dataclasses import FrozenInstanceError, replace
from unittest.mock import patch

import numpy as np
import pytest

from geoworkbench.domain.depth_interval import DepthInterval
from geoworkbench.domain.models import (
    CurveData, CurveMetadata, Dataset, DatasetKind, DepthDomain, InterpretationInterval,
    Project, Well, WellInterpretation,
)
from geoworkbench.domain.report_annotations import (
    ReportAnnotationAnchor, ReportAnnotationKind, ReportAnnotationRecord,
    report_annotation_scope_id,
)
from geoworkbench.domain.report_author_symbols import AuthorSymbolId
from geoworkbench.domain.report_composition import InterpretationReportComposition
from geoworkbench.project.session import ProjectSession
from geoworkbench.services import interpretation_presentation_candidate_source
from geoworkbench.services.hydrocarbon_interpretation import (
    build_hydrocarbon_interpretation_report,
)
from geoworkbench.services.hydrocarbon_interpretation_legacy import (
    HydrocarbonCandidateInterval,
)
from geoworkbench.services.interpretation_presentation_content import (
    PresentationAnnotationCard, PresentationPointRequest,
    confirm_presentation_content, prepare_presentation_content_review,
    verified_presentation_content_handoff,
)
from geoworkbench.services.interpretation_presentation_intervals import (
    PresentationReportInterval,
)


def _context():
    dataset = Dataset("data", "GTI", DatasetKind.GTI, DepthDomain.MD,
                      np.array([100., 101., 102., 110.]))
    dataset.curves["TG"] = CurveData(
        CurveMetadata("TG", "TG", "TG", "%", "Total gas", "data"),
        np.array([2., 0., np.nan, 3.]),
    )
    well = Well("well", "Well A", {"data": dataset})
    session = ProjectSession(Project("project", "Project", wells={"well": well}),
                             "well", "data")
    well.interpretations["authored"] = WellInterpretation(
        "authored", "Author", intervals=[InterpretationInterval(
            "interval-1", 101., 102., "reservoir", "Label", comment="Comment",
        )],
    )
    scope = report_annotation_scope_id("well", "data", "composition")
    point = ReportAnnotationRecord(
        "point", scope, ReportAnnotationKind.CALLOUT, ReportAnnotationAnchor.DEPTH,
        text="Original", depth=101., text_i18n={"en": "Reviewed", "ru": "Примечание"},
    )
    gap = replace(point, annotation_id="gap", depth=105.)
    span = ReportAnnotationRecord(
        "span", scope, ReportAnnotationKind.INTERVAL_HIGHLIGHT,
        ReportAnnotationAnchor.INTERVAL, text="Span", top_depth=99., bottom_depth=102.,
    )
    hidden = replace(point, annotation_id="hidden", visible=False)
    symbol = ReportAnnotationRecord(
        "symbol", scope, ReportAnnotationKind.SYMBOL, ReportAnnotationAnchor.DEPTH,
        depth=101., symbol_id=AuthorSymbolId.CIRCLE,
    )
    session.report_compositions["data"] = InterpretationReportComposition(
        composition_id="composition", annotations=(point, gap, span, hidden, symbol),
    )
    base = build_hydrocarbon_interpretation_report(session)
    candidate = HydrocarbonCandidateInterval(
        top_depth=100., bottom_depth=102., sample_count=3,
        anomaly_strength="strong", primary_mnemonic="TG",
        max_robust_z=5., max_primary_value=2.,
        fluid_hypothesis="probable_gas", interval_wetness=None,
        background_wetness=None, wetness_robust_z=None, interval_balance=None,
        interval_character=None, pixler_assessment=None, lba_assessments=(),
        gas_lba_correlation="", metrics=(), evidence=(),
    )
    report = replace(
        base, candidates=(candidate,),
        suppressed_candidates=(candidate,),
    )
    return session, dataset, report


def _review(session, report, **changes):
    options = dict(
        target="pptx", depth_range=DepthInterval(100., 110.), language="en",
        interval_ids=("manual:0", "candidate:0"), annotation_ids=("span", "point", "gap"),
        point_requests=(PresentationPointRequest("point", ("TG",)),
                        PresentationPointRequest("gap", ("TG",))),
    )
    options.update(changes)
    if "candidate:0" in options["interval_ids"]:
        # Fixed synthetic cards; real provenance timing is exercised separately.
        with patch.object(
            interpretation_presentation_candidate_source,
            "build_hydrocarbon_interpretation_report", return_value=report,
        ):
            source = interpretation_presentation_candidate_source.build_presentation_candidate_report(
                session,
            )
        options["candidate_report"] = source
    return prepare_presentation_content_review(session, report, **options)


def _handoff(session, report, approval, **changes):
    options = dict(active_confirmation=approval, target=approval.review.data.target)
    options.update(changes)
    return verified_presentation_content_handoff(session, report, approval, **options)


@pytest.mark.parametrize("target", ("pptx", "interactive_pdf"))
def test_combined_review_preserves_distinct_objects_and_missing_samples(target):
    session, dataset, report = _context()
    composition = session.report_compositions["data"]
    review = _review(session, report, target=target)
    approval = confirm_presentation_content(session, report, review)
    data = _handoff(session, report, approval)
    assert data is review.data
    assert data.target == target
    assert data.axis_id == dataset.active_index_id
    assert data.language == "en"
    assert data.well_id == "well"
    assert [obj.object_id for obj in data.objects] == [
        "manual:0", "candidate:0", "annotation:span", "annotation:point", "annotation:gap",
    ]
    manual, candidate, span, point, gap = data.objects
    assert isinstance(manual, PresentationReportInterval)
    assert isinstance(candidate, PresentationReportInterval)
    assert manual.source == "authored_interval"
    assert candidate.source == "method_candidate"
    assert isinstance(span, PresentationAnnotationCard)
    assert isinstance(point, PresentationAnnotationCard)
    assert isinstance(gap, PresentationAnnotationCard)
    assert span.annotation.top_depth == 99.
    assert span.measurements is None
    assert point.annotation.text == "Reviewed"
    assert point.measurements is not None
    assert point.measurements.values[0].value == 0.
    assert gap.requested_curve_keys == ("TG",)
    assert gap.measurements is not None
    assert gap.measurements.status == "no_exact_row"
    assert gap.measurements.values == ()
    assert session.report_compositions["data"] is composition
    assert not session.dirty
    with pytest.raises(FrozenInstanceError):
        data.language = "ru"


@pytest.mark.parametrize("after_confirmation", (False, True))
@pytest.mark.parametrize("changed", (
    "header", "summary", "conclusion", "legend", "cuttings", "lba", "panels",
))
def test_document_scope_change_requires_new_combined_review(after_confirmation, changed):
    from geoworkbench.domain.report_composition import (
        ReportHeaderFields, ReportLegendMode, ReportTrackVisibility,
        ReportChartPanel, ReportChartPanelSettings,
    )

    session, _, report = _context()
    composition = session.report_compositions["data"]
    session.report_compositions["data"] = replace(
        composition,
        header_en=ReportHeaderFields(well_name="Well A", summary="Summary", conclusion="Conclusion"),
    )
    composition = session.report_compositions["data"]
    review = _review(session, report)
    approval = confirm_presentation_content(session, report, review) if after_confirmation else None
    changes = {
        "header": {"header_en": replace(composition.header_en, document_number="New revision")},
        "summary": {"show_summary": False},
        "conclusion": {"show_conclusion": False},
        "legend": {"legend_mode": ReportLegendMode.HIDE},
        "cuttings": {"cuttings": ReportTrackVisibility.HIDE},
        "lba": {"lba": ReportTrackVisibility.HIDE},
        "panels": {"chart_panels": ReportChartPanelSettings(hidden=(ReportChartPanel.TOTAL,))},
    }[changed]
    session.report_compositions["data"] = replace(composition, **changes)
    with pytest.raises(ValueError, match="Reviewed presentation content changed"):
        if after_confirmation:
            _handoff(session, report, approval)
        else:
            confirm_presentation_content(session, report, review)


@pytest.mark.parametrize("target", ("pptx", "interactive_pdf"))
@pytest.mark.parametrize("language", ("ru", "kk", "en"))
def test_document_scope_only_contains_visible_selected_language_header(target, language):
    from geoworkbench.domain.report_composition import (
        ReportHeaderFields, ReportLegendMode, ReportTrackVisibility,
        ReportChartPanel, ReportChartPanelSettings,
    )

    session, _, report = _context()
    composition = session.report_compositions["data"]
    headers = {
        f"header_{code}": ReportHeaderFields(
            document_number=f"{code}-document", well_name=f"{code}-well",
            summary=f"{code}-hidden-summary", conclusion=f"{code}-visible-conclusion",
        )
        for code in ("ru", "kk", "en")
    }
    composition = replace(
        composition, show_summary=False, legend_mode=ReportLegendMode.COMPACT,
        cuttings=ReportTrackVisibility.HIDE,
        chart_panels=ReportChartPanelSettings(hidden=(ReportChartPanel.DRILLING,)),
        **headers,
    )
    session.report_compositions["data"] = composition
    review = _review(session, report, target=target, language=language)
    approval = confirm_presentation_content(session, report, review)
    data = _handoff(session, report, approval)
    scope = data.document_scope
    assert scope.identity.document_number == f"{language}-document"
    assert scope.identity.well_name == f"{language}-well"
    assert scope.identity.summary == ""
    assert scope.identity.conclusion == f"{language}-visible-conclusion"
    assert not scope.show_summary and scope.show_conclusion
    assert scope.legend_mode is ReportLegendMode.COMPACT
    assert scope.cuttings is ReportTrackVisibility.HIDE
    assert scope.chart_panels.hidden == (ReportChartPanel.DRILLING,)
    assert scope.identity.interval == ""  # exact range remains in data.depth_range
    for code in ("ru", "kk", "en"):
        assert f"{code}-hidden-summary" not in repr(data)
        if code != language:
            assert f"{code}-document" not in repr(data)
            assert f"{code}-visible-conclusion" not in repr(data)
    assert session.report_compositions["data"] is composition and not session.dirty
    # Editing an excluded narrative or another language cannot leak it into
    # the accepted payload and does not change the actual reviewed content.
    other = "en" if language != "en" else "ru"
    changed = {
        f"header_{language}": replace(headers[f"header_{language}"], summary="New hidden text"),
        f"header_{other}": replace(headers[f"header_{other}"], document_number="Other language"),
    }
    session.report_compositions["data"] = replace(composition, **changed)
    assert _handoff(session, report, approval) is data


def test_document_scope_ignores_foreign_profile_header_and_print_only_settings():
    from geoworkbench.domain.report_composition import (
        ReportHeaderFields, ReportPageOrientation, ReportPrintOrder,
    )

    session, _, report = _context()
    composition = replace(
        session.report_compositions["data"],
        header_en=ReportHeaderFields(report_profile="opus", document_number="foreign-profile"),
    )
    session.report_compositions["data"] = composition
    review = _review(session, report, interval_ids=(), annotation_ids=(), point_requests=())
    approval = confirm_presentation_content(session, report, review)
    scope = review.data.document_scope
    assert scope.report_profile == "standard"
    assert scope.identity.project_name == report.project_name
    assert scope.identity.well_name == report.well_name
    assert scope.identity.document_number == ""
    assert "foreign-profile" not in repr(review.data)
    session.report_compositions["data"] = replace(
        composition, orientation=ReportPageOrientation.LANDSCAPE,
        print_order=ReportPrintOrder.LAST_TO_FIRST, target_depth_per_page=500.,
    )
    assert _handoff(session, report, approval) is review.data

def test_empty_selection_and_only_points_are_supported():
    session, _, report = _context()
    empty = _review(session, report, interval_ids=(), annotation_ids=(), point_requests=())
    assert empty.data.objects == ()
    point = _review(session, report, interval_ids=(), annotation_ids=("point",),
                    point_requests=())
    assert len(point.data.objects) == 1
    assert point.data.objects[0].object_id == "annotation:point"


@pytest.mark.parametrize("changes", (
    {"interval_ids": ("candidate:0", "candidate:0")},
    {"interval_ids": ("suppressed:0",)},
    {"annotation_ids": ("hidden",), "point_requests": ()},
    {"annotation_ids": ("missing_symbol",), "point_requests": ()},
    {"annotation_ids": ("point",)},
    {"point_requests": (PresentationPointRequest("span", ("TG",)),)},
    {"point_requests": (PresentationPointRequest("point", ()),)},
    {"point_requests": (PresentationPointRequest("point", ("TG",)),
                        PresentationPointRequest("point", ("TG",)))},
    {"point_requests": (PresentationPointRequest("point", ("absent",)),)},
    {"target": "pdf"},
    {"depth_range": DepthInterval(np.array(100.), 110.)},
))
def test_ineligible_or_ambiguous_selection_is_rejected(changes):
    session, _, report = _context()
    with pytest.raises(ValueError):
        _review(session, report, **changes)


def test_numpy_scalar_bounds_are_copied_to_immutable_floats():
    session, _, report = _context()
    review = _review(session, report,
                     depth_range=DepthInterval(np.float64(100.), np.float64(110.)))
    assert type(review.data.depth_range.top_depth) is float
    assert type(review.data.depth_range.bottom_depth) is float


def test_combined_confirmation_is_target_and_identity_bound():
    session, _, report = _context()
    review = _review(session, report)
    approval = confirm_presentation_content(session, report, review)
    replacement = confirm_presentation_content(session, report, review)
    with pytest.raises(ValueError, match="different output"):
        _handoff(session, report, approval, target="interactive_pdf")
    with pytest.raises(ValueError, match="not active"):
        _handoff(session, report, approval, active_confirmation=None)
    with pytest.raises(ValueError, match="not active"):
        _handoff(session, report, approval, active_confirmation=replacement)
    assert _handoff(session, report, replacement) is review.data


@pytest.mark.parametrize("after_confirmation", (False, True))
@pytest.mark.parametrize("change", ("annotation", "curve", "report"))
def test_live_changes_invalidate_combined_review(after_confirmation, change):
    session, dataset, report = _context()
    review = _review(session, report)
    approval = confirm_presentation_content(session, report, review) if after_confirmation else None
    if change == "annotation":
        session.report_compositions["data"].annotations[0].text_i18n["ru"] = "Изменено"
    elif change == "curve":
        dataset.curves["TG"].values[1] = 99.
    else:
        report = replace(report, candidates=())
    with pytest.raises(ValueError):
        if after_confirmation:
            _handoff(session, report, approval)
        else:
            confirm_presentation_content(session, report, review)


@pytest.mark.parametrize("target", ("pptx", "interactive_pdf"))
def test_combined_symbol_review_and_handoff_preserve_shape_and_optional_measurement(target):
    session, _, report = _context()
    review = _review(
        session, report, target=target, interval_ids=(), annotation_ids=("symbol",),
        point_requests=(PresentationPointRequest("symbol", ("TG",)),),
    )
    approval = confirm_presentation_content(session, report, review)
    data = _handoff(session, report, approval)
    assert len(data.objects) == 1
    card = data.objects[0]
    assert isinstance(card, PresentationAnnotationCard)
    assert card.annotation.kind is ReportAnnotationKind.SYMBOL
    assert card.annotation.symbol_id is AuthorSymbolId.CIRCLE
    assert card.annotation.text == ""
    assert card.annotation.top_depth == card.annotation.bottom_depth == 101.
    assert card.measurements is not None
    assert card.measurements.values[0].value == 0.
    assert card.measurements.values[0].unit == "%"


@pytest.mark.parametrize("after_confirmation", (False, True))
@pytest.mark.parametrize("change", (
    {"symbol_id": AuthorSymbolId.TRIANGLE}, {"visible": False},
    {"print_enabled": False}, {"depth": 102.},
))
def test_symbol_edits_invalidate_review_and_confirmation(after_confirmation, change):
    session, _, report = _context()
    review = _review(session, report, interval_ids=(), annotation_ids=("symbol",),
                     point_requests=())
    approval = confirm_presentation_content(session, report, review) if after_confirmation else None
    composition = session.report_compositions["data"]
    session.report_compositions["data"] = replace(
        composition, annotations=tuple(
            replace(item, **change) if item.annotation_id == "symbol" else item
            for item in composition.annotations
        ),
    )
    with pytest.raises(ValueError):
        if after_confirmation:
            _handoff(session, report, approval)
        else:
            confirm_presentation_content(session, report, review)



@pytest.mark.parametrize("target", ("pptx", "interactive_pdf"))
def test_prepared_report_cannot_export_an_authored_interval_removed_before_review(target):
    session, _, report = _context()
    assert session.current_well is not None
    session.current_well.interpretations["authored"].intervals.clear()
    with pytest.raises(ValueError, match="Authored interpretation intervals changed"):
        _review(session, report, target=target)
    point_only = _review(session, report, target=target, interval_ids=(),
                         annotation_ids=("point",), point_requests=())
    assert len(point_only.data.objects) == 1


@pytest.mark.parametrize("phase", ("confirmation", "handoff"))
def test_authored_edits_require_a_fresh_report_even_after_review(phase):
    session, _, report = _context()
    review = _review(session, report)
    approval = confirm_presentation_content(session, report, review)
    assert session.current_well is not None
    session.current_well.interpretations["authored"].intervals[0].comment = "Updated"
    with pytest.raises(ValueError, match="Authored interpretation intervals changed"):
        if phase == "confirmation":
            confirm_presentation_content(session, report, review)
        else:
            _handoff(session, report, approval)


def test_authored_review_preserves_the_report_analysis_scope():
    session, _, _ = _context()
    analysis = DepthInterval(101.5, 110.)
    report = build_hydrocarbon_interpretation_report(session, depth_interval=analysis)
    review = _review(session, report, depth_range=analysis, interval_ids=("manual:0",),
                     annotation_ids=(), point_requests=())
    interval = review.data.objects[0]
    assert isinstance(interval, PresentationReportInterval)
    assert interval.top_depth == pytest.approx(101.5)
    assert interval.bottom_depth == pytest.approx(102.)
    assert session.current_well is not None
    assert session.current_well.interpretations["authored"].intervals[0].top_depth == 101.


def test_shared_page_map_keeps_links_and_continuations_for_both_formats():
    from geoworkbench.services.interpretation_presentation_page_map import (
        PresentationCardPagination, build_presentation_page_map,
    )

    maps = []
    for target in ("pptx", "interactive_pdf"):
        session, _, report = _context()
        review = _review(session, report, target=target)
        data = _handoff(session, report, confirm_presentation_content(session, report, review))
        specs = tuple(
            PresentationCardPagination(obj.object_id, count)
            for obj, count in zip(data.objects, (2, 1, 3, 1, 2), strict=True)
        )
        page_map = build_presentation_page_map(
            data, overview_rows_per_page=2, card_paginations=specs,
        )
        maps.append(page_map)
        pages = page_map.pages
        assert [p.index for p in pages] == list(range(13))
        assert [p.page_number for p in pages] == list(range(1, 14))
        assert pages[0].kind == "title"
        assert pages[1].object_ids == ("manual:0", "candidate:0")
        assert pages[2].object_ids == ("annotation:span", "annotation:point")
        assert pages[3].object_ids == ("annotation:gap",)
        assert all(p.kind == "overview" for p in pages[1:4])
        assert [n.first_card_index for n in page_map.navigation] == [4, 6, 7, 10, 11]
        assert [n.overview_index for n in page_map.navigation] == [1, 1, 2, 2, 3]
        assert [n.overview_row for n in page_map.navigation] == [0, 1, 0, 1, 0]
        for nav in page_map.navigation:
            assert pages[nav.overview_index].object_ids[nav.overview_row] == nav.object_id
            for part, card in enumerate(
                pages[nav.first_card_index:nav.first_card_index + nav.card_page_count], start=1,
            ):
                assert card.kind == "card" and card.object_ids == (nav.object_id,)
                assert card.return_overview_index == nav.overview_index
                assert (card.card_part, card.card_parts) == (part, nav.card_page_count)
        assert [n.object_id for n in page_map.navigation] == [obj.object_id for obj in data.objects]
        assert not session.dirty
    assert maps[0] == maps[1]


@pytest.mark.parametrize("only_points", (False, True))
def test_shared_page_map_zero_objects_or_only_points(only_points):
    from geoworkbench.services.interpretation_presentation_page_map import (
        PresentationCardPagination, build_presentation_page_map,
    )

    session, _, report = _context()
    review = _review(
        session, report, interval_ids=(),
        annotation_ids=("point", "symbol") if only_points else (), point_requests=(),
    )
    data = _handoff(session, report, confirm_presentation_content(session, report, review))
    specs = tuple(PresentationCardPagination(obj.object_id, 1) for obj in data.objects)
    result = build_presentation_page_map(
        data, overview_rows_per_page=1, card_paginations=specs,
    )
    if only_points:
        # Coincident point/symbol retain independent rows, cards and links.
        assert [p.kind for p in result.pages] == ["title", "overview", "overview", "card", "card"]
        assert [n.object_id for n in result.navigation] == ["annotation:point", "annotation:symbol"]
        assert [p.return_overview_index for p in result.pages[3:]] == [1, 2]
    else:
        assert [p.kind for p in result.pages] == ["title", "overview"]
        assert result.pages[1].object_ids == () and result.navigation == ()


def test_shared_page_map_rejects_incomplete_reordered_duplicate_and_overlimit_pagination():
    from geoworkbench.services.interpretation_presentation_page_map import (
        MAX_PRESENTATION_PAGES, PresentationCardPagination, build_presentation_page_map,
    )

    session, _, report = _context()
    review = _review(session, report)
    data = _handoff(session, report, confirm_presentation_content(session, report, review))
    specs = tuple(PresentationCardPagination(obj.object_id, 1) for obj in data.objects)
    for invalid in (
        specs[:-1], (*specs[1:], specs[0]), (specs[0], *specs[:-1]),
        (replace(specs[0], page_count=0), *specs[1:]),
        (replace(specs[0], page_count=True), *specs[1:]),
        (replace(specs[0], page_count=MAX_PRESENTATION_PAGES), *specs[1:]),
    ):
        with pytest.raises(ValueError):
            build_presentation_page_map(data, overview_rows_per_page=2, card_paginations=invalid)
    for capacity in (0, True, MAX_PRESENTATION_PAGES + 1):
        with pytest.raises(ValueError):
            build_presentation_page_map(data, overview_rows_per_page=capacity, card_paginations=specs)
    for limit in (1, 8, MAX_PRESENTATION_PAGES + 1):
        with pytest.raises(ValueError):
            build_presentation_page_map(
                data, overview_rows_per_page=2, card_paginations=specs, page_limit=limit,
            )
    duplicate = replace(data, objects=(data.objects[0], *data.objects[:-1]))
    with pytest.raises(ValueError, match="Ambiguous"):
        build_presentation_page_map(
            duplicate, overview_rows_per_page=2, card_paginations=(specs[0], *specs[:-1]),
        )
    # Exactly at the bound succeeds without truncation.
    exact = build_presentation_page_map(
        data, overview_rows_per_page=2, card_paginations=specs, page_limit=9,
    )
    assert len(exact.pages) == 9
