"""Exercise the PDF export service with an actual report and live approval."""

from json import loads

import pymupdf as fitz
import pytest

from geoworkbench.printing import interpretation_presentation_pdf_publication as publication
from geoworkbench.printing.interpretation_presentation_pdf_export import (
    RenderedPresentationPdfPages,
    export_presentation_pdf,
)
from geoworkbench.services.interpretation_presentation_page_map import PresentationCardPagination
from geoworkbench.services.report_passport import load_report_passport, passport_sidecar_path
from test_interpretation_presentation_chart_pages import _CARD, _OVERVIEW
from test_interpretation_presentation_chart_selection import _context
from test_interpretation_presentation_pdf_navigation import _RETURN, _ROW, _document


def _render(layout):
    with _document(layout) as pdf:
        return RenderedPresentationPdfPages(
            pdf.tobytes(), {"candidate:1": _ROW, "candidate:0": _ROW},
            {3: _RETURN, 4: _RETURN, 5: _RETURN},
        )


def _export(path, context, get_active, *, render=_render, overwrite=False):
    session, _, source, approval = context
    return export_presentation_pdf(
        path, session, source.report, approval,
        get_active_confirmation=get_active, report_source=source, report_name="Interactive",
        overview_rows_per_page=1,
        card_paginations=(PresentationCardPagination("candidate:1", 2), PresentationCardPagination("candidate:0", 1)),
        overview_viewport=_OVERVIEW, card_viewport=_CARD, render_pages=render, overwrite=overwrite,
    )


def test_export_builds_passport_from_the_approved_report(qapp, tmp_path):
    context = _context("interactive_pdf", ("candidate:1", "candidate:0"))
    path = tmp_path / "well_interpretation_interactive.pdf"
    result = _export(path, context, lambda: context[-1])
    with fitz.open(path) as pdf:
        assert pdf[1].get_links()[0]["page"] == 3
    payload = load_report_passport(result.passport_path)
    assert payload["dataset_id"] == context[1].dataset_id
    options = dict(payload["render"]["options"])
    assert options["presentation_mode"] == "link-navigation"
    assert options["selected_object_ids"] == '["candidate:1", "candidate:0"]'
    assert "legacy_axis_alignment" not in options


def test_export_rejects_revoked_confirmation_after_page_render(qapp, tmp_path):
    context = _context("interactive_pdf", ("candidate:1", "candidate:0"))
    active = context[-1]

    def render(layout):
        nonlocal active
        active = None
        return _render(layout)

    with pytest.raises(ValueError, match="confirmation is not active"):
        _export(tmp_path / "report.pdf", context, lambda: active, render=render)
    assert not list(tmp_path.iterdir())


def test_export_checks_current_source_again_before_replacing_files(qapp, tmp_path, monkeypatch):
    context = _context("interactive_pdf", ("candidate:1", "candidate:0"))
    path = tmp_path / "report.pdf"
    _export(path, context, lambda: context[-1])
    sidecar = passport_sidecar_path(path)
    original = path.read_bytes(), sidecar.read_bytes()
    finalize = publication.finalize_presentation_pdf

    def finalize_and_change_source(*args, **kwargs):
        rendered = finalize(*args, **kwargs)
        context[1].curves["C1_NORM"].values[70] += 1
        return rendered

    monkeypatch.setattr(publication, "finalize_presentation_pdf", finalize_and_change_source)
    with pytest.raises(ValueError, match="changed"):
        _export(path, context, lambda: context[-1], overwrite=True)
    assert (path.read_bytes(), sidecar.read_bytes()) == original

def test_legacy_consent_is_recorded_with_original_and_report_coordinates(qapp, tmp_path, monkeypatch):
    from geoworkbench.domain.depth_interval import DepthInterval
    from geoworkbench.printing.interpretation_presentation_pdf_static_pages import export_static_presentation_pdf
    from geoworkbench.services.interpretation_presentation_candidate_source import build_presentation_candidate_report
    from geoworkbench.services.interpretation_presentation_content import (
        confirm_presentation_content, prepare_presentation_content_review,
    )
    from geoworkbench.services.interpretation_presentation_legacy_alignment import (
        confirm_presentation_legacy_alignment, prepare_presentation_legacy_alignment,
    )

    session, dataset, _, _ = _context("interactive_pdf", ())
    interpretation = next(iter(session.current_well.interpretations.values()))
    record = interpretation.intervals[0]
    record.top_depth = 1000.25
    source = build_presentation_candidate_report(
        session, threshold=3., depth_interval=DepthInterval(1010., 1090.),
    )
    report = source.report
    review = prepare_presentation_content_review(
        session, report, target="interactive_pdf", depth_range=DepthInterval(1030., 1080.),
        language="en", interval_ids=("candidate:1", "manual:0"), annotation_ids=(),
        candidate_report=source,
    )
    approval = confirm_presentation_content(session, report, review)
    alignment_review = prepare_presentation_legacy_alignment(
        session, report, approval, active_content=approval, target="interactive_pdf",
    )
    alignment = confirm_presentation_legacy_alignment(
        session, report, alignment_review, active_content=approval, target="interactive_pdf",
        accepted_object_ids=("manual:0",),
    )
    path = tmp_path / "report.pdf"
    result = export_static_presentation_pdf(
        path, session, report, approval,
        get_active_confirmation=lambda: approval, report_source=source, report_name="Interactive",
        legacy_alignment=alignment, get_active_legacy_alignment=lambda: alignment,
    )
    options = dict(load_report_passport(result.passport_path)["render"]["options"])
    assert loads(options["selected_object_ids"]) == ["candidate:1", "manual:0"]
    payload = loads(options["legacy_axis_alignment"])
    assert payload["mode"] == "operator-confirmed-current-axis-without-conversion"
    assert payload["historical_axis_known"] is False
    assert payload["axis_id"] == dataset.active_index_id
    assert payload["axis_type"] == dataset.active_index.index_type.value
    assert payload["depth_unit"] == "m"
    assert payload["depth_range"] == [1030., 1080.]
    assert payload["rows"] == [{
        "object_id": "manual:0", "source": "authored_interval",
        "record_id": record.interval_id, "interpretation_id": interpretation.interpretation_id,
        "original_top": 1000.25, "original_bottom": record.bottom_depth,
        "report_top": 1010., "report_bottom": record.bottom_depth,
    }]
    assert record.top_depth == 1000.25

    original = path.read_bytes(), result.passport_path.read_bytes()
    active = alignment
    finalize = publication.finalize_presentation_pdf

    def revoke_after_finalizing(*args, **kwargs):
        nonlocal active
        pdf = finalize(*args, **kwargs)
        active = None
        return pdf

    monkeypatch.setattr(publication, "finalize_presentation_pdf", revoke_after_finalizing)
    with pytest.raises(ValueError, match="Active legacy alignment confirmation"):
        export_static_presentation_pdf(
            path, session, report, approval,
            get_active_confirmation=lambda: approval, report_source=source, report_name="Interactive",
            legacy_alignment=alignment, get_active_legacy_alignment=lambda: active, overwrite=True,
        )
    assert (path.read_bytes(), result.passport_path.read_bytes()) == original
