"""Check interactive PDF publication and recovery with the real passport."""

from dataclasses import replace
from hashlib import sha256

import pymupdf as fitz
import pytest

from geoworkbench.printing.interpretation_presentation_pdf_publication import (
    PRESENTATION_LINK_NAVIGATION,
    publish_presentation_pdf,
)
from geoworkbench.services.interpretation_presentation_page_map import PresentationCardPagination
from geoworkbench.services.report_output_transaction import execute_report_output_transaction
from geoworkbench.services.report_passport import (
    ReportKind,
    ReportPassportBuilder,
    ReportPassportRequest,
    ReportRenderSettings,
    load_report_passport,
    passport_sidecar_path,
)
from test_interpretation_presentation_chart_pages import _build
from test_interpretation_presentation_chart_selection import _context
from test_interpretation_presentation_pdf_navigation import _RETURN, _ROW, _document


def _prepared(*, interactive=True, render_options=None):
    session, _, source, approval = _context("interactive_pdf", ("candidate:1", "candidate:0"))
    layout = _build(session, source, approval, (
        PresentationCardPagination("candidate:1", 2), PresentationCardPagination("candidate:0", 1),
    ))
    geo = layout.capture.geometry
    options = render_options if render_options is not None else (
        (PRESENTATION_LINK_NAVIGATION, ("selected_object_ids", '["candidate:1", "candidate:0"]'))
        if interactive else ()
    )
    passport = ReportPassportBuilder().build(session, ReportPassportRequest(
        ReportKind.INTERPRETATION, "Interactive", layout.capture.language,
        ReportRenderSettings(
            "presentation-pdf:1" if interactive else "interpretation-report:1", "pdf",
            options=options,
        ),
        interval=(geo.top_depth, geo.bottom_depth),
    ))
    with _document(layout) as pdf:
        return pdf.tobytes(), layout, passport


def _publish(path, prepared, validate, *, overwrite=False):
    data, layout, passport = prepared
    return publish_presentation_pdf(
        path, data, layout, passport,
        overview_rows={"candidate:1": _ROW, "candidate:0": _ROW},
        card_return_areas={3: _RETURN, 4: _RETURN, 5: _RETURN},
        validate_current_review=validate, overwrite=overwrite,
    )


def test_publication_signs_the_result_with_links(qapp, tmp_path):
    path = tmp_path / "well_interpretation_interactive.pdf"
    prepared = _prepared()

    def validate():
        assert not path.exists()
        assert not passport_sidecar_path(path).exists()
        [staged] = tmp_path.glob(".*.report-txn-*/*.pdf")
        assert passport_sidecar_path(staged).exists()

    result = _publish(path, prepared, validate)
    with fitz.open(path) as pdf:
        assert pdf[1].get_links()[0]["page"] == 3
    payload = load_report_passport(result.passport_path)
    assert payload["artifacts"][0]["sha256"] == sha256(path.read_bytes()).hexdigest()
    assert payload["artifacts"][0]["sha256"] != sha256(prepared[0]).hexdigest()


def test_stale_review_keeps_existing_pdf_and_passport(qapp, tmp_path):
    path = tmp_path / "well_interpretation_interactive.pdf"
    prepared = _prepared()
    result = _publish(path, prepared, lambda: None)
    original = path.read_bytes(), result.passport_path.read_bytes()

    def stale_review():
        raise ValueError("Active presentation approval changed")

    with pytest.raises(ValueError, match="approval changed"):
        _publish(path, prepared, stale_review, overwrite=True)
    assert (path.read_bytes(), result.passport_path.read_bytes()) == original
    assert sorted(p.name for p in tmp_path.iterdir()) == sorted((path.name, result.passport_path.name))


def test_publication_rejects_a_passport_from_another_dataset(qapp, tmp_path):
    path = tmp_path / "report.pdf"
    data, layout, passport = _prepared()
    with pytest.raises(ValueError, match="passport does not match"):
        _publish(path, (data, layout, replace(passport, dataset_id="another-dataset")), lambda: None)
    assert not list(tmp_path.iterdir())


def test_publication_preserves_an_ordinary_signed_pdf_on_overwrite(qapp, tmp_path):
    path = tmp_path / "report.pdf"
    data, _, ordinary_passport = _prepared(interactive=False)

    def produce(staged):
        staged.write_bytes(data)
        return staged

    result = execute_report_output_transaction(path, produce, ordinary_passport)
    old_pair = path.read_bytes(), result.passport_path.read_bytes()
    with pytest.raises(ValueError, match="not a verified interactive PDF"):
        _publish(path, _prepared(), lambda: None, overwrite=True)
    assert (path.read_bytes(), result.passport_path.read_bytes()) == old_pair


def test_publication_allows_replacing_a_verified_interactive_pdf(qapp, tmp_path):
    path = tmp_path / "report_interactive.pdf"
    prepared = _prepared()
    _publish(path, prepared, lambda: None)
    result = _publish(path, prepared, lambda: None, overwrite=True)
    assert load_report_passport(result.passport_path)["artifacts"][0]["file_name"] == path.name


def test_publication_preserves_an_existing_pdf_without_a_passport(qapp, tmp_path):
    path = tmp_path / "unrelated.pdf"
    prepared = _prepared()
    path.write_bytes(prepared[0])
    with pytest.raises(ValueError, match="could not be verified"):
        _publish(path, prepared, lambda: None, overwrite=True)
    assert path.read_bytes() == prepared[0]
    assert not passport_sidecar_path(path).exists()

@pytest.mark.parametrize("options", (
    (PRESENTATION_LINK_NAVIGATION,),
    (PRESENTATION_LINK_NAVIGATION, ("selected_object_ids", '["candidate:0", "candidate:1"]')),
    (PRESENTATION_LINK_NAVIGATION, ("selected_object_ids", '["candidate:1"]')),
    (PRESENTATION_LINK_NAVIGATION, ("selected_object_ids", '["candidate:1", "candidate:0"]'),
     ("selected_object_ids", '[]')),
    (PRESENTATION_LINK_NAVIGATION, ("selected_object_ids", '["candidate:1", "candidate:0"]'),
     ("legacy_axis_alignment", '{"historical_axis_known":true}')),
    (PRESENTATION_LINK_NAVIGATION, ("selected_object_ids", '["candidate:1", "candidate:0"]'),
     ("point_measurement_requests", '[{"object_id":"annotation:unexpected","curve_keys":["TG"]}]')),
))
def test_publication_rejects_incorrect_or_ambiguous_selection_provenance(qapp, tmp_path, options):
    prepared = _prepared(render_options=options)
    assert prepared[2].verify()
    with pytest.raises(ValueError, match="passport does not match"):
        _publish(tmp_path / "report.pdf", prepared, lambda: None)
    assert not list(tmp_path.iterdir())

def test_publication_can_replace_previous_format_without_selection_manifest(qapp, tmp_path):
    path = tmp_path / "report_interactive.pdf"
    pdf_bytes, _, old_passport = _prepared(render_options=(PRESENTATION_LINK_NAVIGATION,))

    def produce(staged):
        staged.write_bytes(pdf_bytes)
        return staged

    previous = execute_report_output_transaction(path, produce, old_passport)
    assert "selected_object_ids" not in dict(load_report_passport(previous.passport_path)["render"]["options"])
    result = _publish(path, _prepared(), lambda: None, overwrite=True)
    options = dict(load_report_passport(result.passport_path)["render"]["options"])
    assert options["selected_object_ids"] == '["candidate:1", "candidate:0"]'


@pytest.mark.parametrize("existing_pair", (False, True))
def test_overwrite_preserves_unrelated_numbered_pdf_and_passport(qapp, tmp_path, existing_pair):
    path = tmp_path / "report.pdf"
    neighbor = tmp_path / "report_page_001.pdf"
    prepared = _prepared()
    neighbor_result = _publish(neighbor, prepared, lambda: None)
    prior = neighbor.read_bytes(), neighbor_result.passport_path.read_bytes()
    if existing_pair:
        _publish(path, prepared, lambda: None)
    result = _publish(path, prepared, lambda: None, overwrite=True)
    assert result.primary_path == path
    assert load_report_passport(result.passport_path)["artifacts"][0]["file_name"] == path.name
    assert (neighbor.read_bytes(), neighbor_result.passport_path.read_bytes()) == prior
    assert load_report_passport(neighbor_result.passport_path)["artifacts"][0]["file_name"] == neighbor.name
    assert set(tmp_path.iterdir()) == {path, result.passport_path, neighbor, neighbor_result.passport_path}
