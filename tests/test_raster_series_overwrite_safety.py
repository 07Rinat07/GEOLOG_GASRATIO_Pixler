"""Signed raster series may remove/replace only their verified own pages."""
from dataclasses import replace

import pytest
import shiboken6
from PySide6.QtWidgets import QLabel

from geoworkbench.printing.pagination import PrintPaginationSettings, PrintRangeMode
from geoworkbench.printing.print_job import PrintJobSettings, PrintOutputFormat
from geoworkbench.project.session import ProjectSession
from geoworkbench.services.localization import AppLanguage
from geoworkbench.services.print_jobs import PrintJobExecutor, report_render_settings
from geoworkbench.services.report_passport import (
    ReportKind,
    ReportPassportBuilder,
    ReportPassportRequest,
    load_report_passport,
    passport_sidecar_path,
    verify_report_output_artifacts,
)
from test_masterlog_renderer import make_session_with_curves
from test_multipage_unicode_print import _paged_tablet


def _export(widget, session, target, *, full=False, overwrite=False):
    pagination = PrintPaginationSettings(range_mode=PrintRangeMode.FULL, units_per_page=100.0)
    job = PrintJobSettings(output_format=PrintOutputFormat.PNG, target=target, dpi=72)
    if full:
        job = replace(job, pagination=pagination)
    passport = ReportPassportBuilder().build(session, ReportPassportRequest(
        ReportKind.VIEW, "Raster", "en", report_render_settings(job),
    ))
    return PrintJobExecutor().execute_file(
        widget, job, source_name="Raster", language=AppLanguage.EN, passport=passport,
        overwrite=overwrite,
    )


def _pair(path):
    sidecar = passport_sidecar_path(path)
    payload = load_report_passport(sidecar)
    verify_report_output_artifacts(payload, path.parent)
    return path.read_bytes(), sidecar.read_bytes()


@pytest.fixture
def raster_widget(qapp):
    widget = QLabel("Synthetic raster report")
    widget.resize(640, 360)
    try:
        yield widget
    finally:
        widget.close()
        shiboken6.delete(widget)


@pytest.fixture
def raster_tablet(qapp):
    view = _paged_tablet(qapp)
    session = ProjectSession()
    assert view._dataset is not None
    session.add_dataset(view._dataset, "Synthetic well")
    try:
        yield view, session
    finally:
        view.close()
        shiboken6.delete(view)


def test_single_raster_print_replacement_preserves_unrelated_numbered_report(
    tmp_path, raster_widget,
):
    session = make_session_with_curves()
    target = tmp_path / "report.png"
    neighbor = tmp_path / "report_page_999.png"
    _export(raster_widget, session, neighbor)
    original = _pair(neighbor)
    _export(raster_widget, session, target)
    _export(raster_widget, session, target, overwrite=True)
    _pair(target)
    assert _pair(neighbor) == original


def test_new_series_cannot_overwrite_unrelated_numbered_destination(
    tmp_path, raster_widget, raster_tablet,
):
    view, session = raster_tablet
    target = tmp_path / "report.png"
    neighbor = tmp_path / "report_page_001.png"
    _export(raster_widget, session, neighbor)
    original_neighbor = _pair(neighbor)
    _export(raster_widget, session, target)
    original_target = _pair(target)
    with pytest.raises(FileExistsError):
        _export(view, session, target, full=True, overwrite=True)
    assert _pair(target) == original_target
    assert _pair(neighbor) == original_neighbor
    assert not (tmp_path / "report_page_002.png").exists()


def test_series_shrink_cleans_owned_pages_but_preserves_unrelated_neighbor(
    tmp_path, raster_widget, raster_tablet,
):
    view, session = raster_tablet
    target = tmp_path / "report.png"
    neighbor = tmp_path / "report_page_999.png"
    previous = _export(view, session, target, full=True)
    assert len(previous.paths) > 1
    _export(raster_widget, session, neighbor)
    original = _pair(neighbor)
    _export(raster_widget, session, target, overwrite=True)
    _pair(target)
    assert all(not path.exists() for path in previous.paths)
    assert _pair(neighbor) == original


@pytest.mark.parametrize("damage", ["page_bytes", "passport_bytes", "independent_passport"])
def test_unverified_previous_series_cannot_be_overwritten(
    tmp_path, raster_widget, raster_tablet, damage,
):
    view, session = raster_tablet
    target = tmp_path / "report.png"
    previous = _export(view, session, target, full=True)
    page = previous.paths[0]
    if damage == "page_bytes":
        page.write_bytes(b"Externally replaced")
    elif damage == "passport_bytes":
        passport_sidecar_path(target).write_text("{}", encoding="utf-8")
    else:
        _export(raster_widget, session, page, overwrite=True)
    before = {path.name: path.read_bytes() for path in tmp_path.iterdir()}
    with pytest.raises(FileExistsError):
        _export(view, session, target, full=True, overwrite=True)
    assert {path.name: path.read_bytes() for path in tmp_path.iterdir()} == before


def test_verified_series_can_be_replaced_without_touching_unknown_stale_pages(
    tmp_path, raster_widget, raster_tablet,
):
    view, session = raster_tablet
    target = tmp_path / "report.png"
    previous = _export(view, session, target, full=True)
    unknown = tmp_path / "report_page_999.png"
    unknown.write_bytes(b"Unknown legacy file")
    result = _export(view, session, target, full=True, overwrite=True)
    assert result.paths == previous.paths
    verify_report_output_artifacts(load_report_passport(result.passport_path), tmp_path)
    assert unknown.read_bytes() == b"Unknown legacy file"


def test_series_rejects_page_with_independent_orphan_passport(tmp_path, raster_widget, raster_tablet):
    view, session = raster_tablet
    target = tmp_path / "report.png"
    neighbor = tmp_path / "report_page_001.png"
    _export(raster_widget, session, neighbor)
    neighbor.unlink()
    sidecar = passport_sidecar_path(neighbor)
    original = sidecar.read_bytes()
    with pytest.raises(FileExistsError):
        _export(view, session, target, full=True, overwrite=True)
    assert set(tmp_path.iterdir()) == {sidecar}
    assert sidecar.read_bytes() == original
