from __future__ import annotations

import os

import pytest
from PySide6.QtPdf import QPdfDocument
from PySide6.QtWidgets import QLabel

from geoworkbench.printing import document_export
from geoworkbench.printing.document_export import DocumentExportError
from geoworkbench.printing.document_renderer import PrintDocumentContext
from geoworkbench.printing.print_job import PrintJobSettings, PrintOutputFormat


class _SharingViolation(PermissionError):
    def __init__(self) -> None:
        super().__init__(13, "sharing violation")
        self.winerror = 32


def test_replace_pdf_file_retries_transient_sharing_violation(
    tmp_path, monkeypatch
) -> None:
    temporary = tmp_path / ".report.pdf.tmp"
    destination = tmp_path / "report.pdf"
    temporary.write_bytes(b"%PDF-1.4\n")
    real_replace = os.replace
    attempts = 0

    def flaky_replace(source, target) -> None:
        nonlocal attempts
        attempts += 1
        if attempts < 3:
            raise _SharingViolation()
        real_replace(source, target)

    monkeypatch.setattr(document_export.os, "replace", flaky_replace)
    monkeypatch.setattr(document_export.time, "sleep", lambda _seconds: None)

    document_export._replace_pdf_file(temporary, destination)

    assert attempts == 3
    assert destination.read_bytes().startswith(b"%PDF-1.4")
    assert not temporary.exists()


def test_replace_pdf_file_does_not_retry_unrelated_error(
    tmp_path, monkeypatch
) -> None:
    temporary = tmp_path / ".report.pdf.tmp"
    destination = tmp_path / "report.pdf"
    temporary.write_bytes(b"%PDF-1.4\n")
    attempts = 0

    def failing_replace(_source, _target) -> None:
        nonlocal attempts
        attempts += 1
        raise OSError("disk failure")

    monkeypatch.setattr(document_export.os, "replace", failing_replace)

    with pytest.raises(OSError, match="disk failure"):
        document_export._replace_pdf_file(temporary, destination)
    assert attempts == 1


def test_pdf_export_error_includes_underlying_reason(
    tmp_path, monkeypatch
) -> None:
    target = tmp_path / "report.pdf"
    temporary = tmp_path / ".report.pdf.tmp"
    temporary.write_bytes(b"")
    monkeypatch.setattr(document_export, "_detached_tablet_source", lambda _w, **_kwargs: None)
    monkeypatch.setattr(document_export, "_validate_destination", lambda *_a: None)
    monkeypatch.setattr(document_export, "_unicode_preflight", lambda *_a: None)
    monkeypatch.setattr(document_export, "_temporary_path", lambda _p: temporary)

    def fail_render(*_args, **_kwargs):
        raise OSError("renderer exploded")

    monkeypatch.setattr(document_export, "_render_document_pdf_file", fail_render)
    job = PrintJobSettings(output_format=PrintOutputFormat.PDF, target=target)

    with pytest.raises(DocumentExportError, match="renderer exploded"):
        document_export.export_document_pdf(
            object(),
            target,
            job,
            context=PrintDocumentContext("Diagnostics"),
        )


def test_repeated_real_pdf_exports_leave_no_temporary_files(
    qapp, tmp_path
) -> None:
    widget = QLabel("LAS / GeoScape II PDF export")
    widget.resize(500, 240)
    widget.show()
    qapp.processEvents()

    for index in range(3):
        target = tmp_path / f"report-{index}.pdf"
        job = PrintJobSettings(
            output_format=PrintOutputFormat.PDF,
            target=target,
            dpi=96,
        )
        document_export.export_document_pdf(
            widget,
            target,
            job,
            context=PrintDocumentContext("Repeated PDF export"),
        )
        document = QPdfDocument()
        assert document.load(str(target)) == QPdfDocument.Error.None_
        assert document.pageCount() == 1

    assert not tuple(tmp_path.glob(".*.tmp"))
    widget.close()


def test_stale_export_cleanup_is_scoped_to_exact_destination(tmp_path) -> None:
    target = tmp_path / "report.pdf"
    old_exact = tmp_path / ".report.pdf.geolog-export-abcd.tmp"
    recent_exact = tmp_path / ".report.pdf.geolog-export-efgh.tmp"
    other_target = tmp_path / ".other.pdf.geolog-export-abcd.tmp"
    user_file = tmp_path / "report.pdf.notes.tmp"
    for path in (old_exact, recent_exact, other_target, user_file):
        path.write_bytes(b"temporary")
    now = 2_000_000.0
    old = now - document_export._STALE_EXPORT_TEMP_SECONDS - 1
    os.utime(old_exact, (old, old))
    os.utime(other_target, (old, old))
    os.utime(user_file, (old, old))
    os.utime(recent_exact, (now, now))

    deleted = document_export._cleanup_stale_temporary_paths(target, now=now)

    assert deleted == 1
    assert not old_exact.exists()
    assert user_file.exists()
    assert recent_exact.exists()
    assert other_target.exists()


def test_verified_pdf_publishes_only_complete_finalized_output(qapp, tmp_path, monkeypatch):
    """Exercise the real PDF writer and verifier with synthetic graph evidence."""
    from dataclasses import replace

    import fitz
    import numpy as np
    from PySide6.QtCore import QPointF

    from geoworkbench.domain.models import Dataset, DatasetKind, DepthDomain, IndexType
    from geoworkbench.printing import document_renderer as renderer
    from geoworkbench.printing.page_renderer import PageDepthCoordinates
    from geoworkbench.printing.pagination import PrintPageSlice
    from geoworkbench.printing.physical_depth_scale import build_physical_depth_plan
    from geoworkbench.printing.print_layout import PrintContinuationSlice
    from geoworkbench.tablet.models import TabletLayout, TrackDefinition, TrackKind
    from geoworkbench.tablet.tablet_view import TabletView

    tablet = TabletView()
    tablet.resize(540, 480)
    tablet.set_layout_and_dataset(
        TabletLayout([TrackDefinition("depth", "Depth", TrackKind.DEPTH, width=120)]),
        Dataset("verified-pdf", "Verify", DatasetKind.GTI, DepthDomain.MD,
                np.linspace(100., 115., 151)),
    )
    tablet.show()
    qapp.processEvents()
    tablet.set_visible_depth(102., 109.)
    before = tablet.visible_depth_range
    physical = build_physical_depth_plan(
        axis_type=IndexType.MD, depth_unit="m", top_depth=100., bottom_depth=115.,
        denominator=500, first_graph_height_mm=20., regular_graph_height_mm=20.,
    )
    part = PrintContinuationSlice(0., 120., 1, 1, 25.4 / 96)
    pages = tuple(renderer.PrintDocumentPage(
        PrintPageSlice(p.top_depth, p.bottom_depth, p.index, p.total),
        part, p.index, p.total,
    ) for p in physical.pages)
    plan = renderer.PrintDocumentPlan(pages, axis_unit="m")
    target = tmp_path / "verified.pdf"
    job = PrintJobSettings(output_format=PrintOutputFormat.PDF, target=target, dpi=150,
                           strict_unicode=False)
    context = PrintDocumentContext("Verified PDF")
    case = "valid"

    def paint(widget, painter, rect, *, page, depth_probe, **kwargs):
        assert widget is not tablet  # Rendering uses the detached tablet.
        assert depth_probe.device_dpi_y == painter.device().logicalDpiY() == 150
        assert widget.visible_depth_range == pytest.approx((page.start, page.end))
        painter.drawText(QPointF(20., 40.), f"Graph {page.index}")
        if case == "missing-final" and page.index == 2:
            return
        samples = tuple((depth, 10. + 2. * (depth - page.start))
                        for depth in depth_probe.values)
        if case == "wrong-scale" and page.index == 2:
            samples = samples[:-1] + ((samples[-1][0], samples[-1][1] + 1.),)
        depth_probe.receive((PageDepthCoordinates(0, "depth", samples),))

    def export(**kwargs):
        return document_export.export_document_pdf(
            tablet, target, job, context=context, overwrite=True, **kwargs,
        )

    try:
        # A mismatched independent plan must fail before graph capture, with no
        # publication; even the unmodified destination is a readable PDF.
        normal = export()
        assert normal.verified_depth is None
        original = target.read_bytes()
        monkeypatch.setattr(renderer, "build_document_plan", lambda *a, **k: plan)
        with pytest.raises(ValueError, match="requires both"):
            export(physical_plan=physical)
        truncated = replace(physical, pages=physical.pages[:-1])
        with pytest.raises(ValueError, match="inconsistent"):
            export(physical_plan=truncated, tolerance_mm=0.01)
        with pytest.raises(ValueError, match="inconsistent"):
            export(physical_plan=replace(physical, denominator=1000), tolerance_mm=0.01)
        different = build_physical_depth_plan(
            axis_type=IndexType.MD, depth_unit="m", top_depth=100., bottom_depth=110.,
            denominator=500, first_graph_height_mm=20., regular_graph_height_mm=20.,
        )
        with pytest.raises(ValueError, match="completely match"):
            export(physical_plan=different, tolerance_mm=0.01)
        assert target.read_bytes() == original
        assert not tuple(tmp_path.glob(".*.tmp"))

        # Only the graph painting is synthetic. The real document traversal,
        # all depth verification, QPdfWriter finalization and PDF reopening run.
        monkeypatch.setattr(renderer, "paint_document_page", paint)
        result = export(physical_plan=physical, tolerance_mm=0.01)
        evidence = result.verified_depth
        assert evidence is not None
        assert evidence.document_plan == plan
        assert evidence.physical_plan == physical
        assert [sheet.page.index for sheet in evidence.sheets] == [1, 2]
        assert evidence.maximum_error_mm == 0.
        with fitz.open(target) as pdf:
            assert pdf.page_count == result.page_count == 2
            assert "Graph 1" in pdf[0].get_text()
            assert "Graph 2" in pdf[1].get_text()
        good = target.read_bytes()

        for case in ("missing-final", "wrong-scale"):
            with pytest.raises(ValueError):
                export(physical_plan=physical, tolerance_mm=0.01)
            assert target.read_bytes() == good
            assert not tuple(tmp_path.glob(".*.tmp"))

        # A writer producing fewer pages than the evidence claims must not
        # publish the file, even when the reported evidence is otherwise valid.
        def short_render(_widget, painter, _writer, _rect, **kwargs):
            painter.drawText(QPointF(20., 40.), "Only one sheet")
            return evidence

        monkeypatch.setattr(document_export, "paint_verified_document_pages", short_render)
        with pytest.raises(DocumentExportError, match="verified sheet count"):
            export(physical_plan=physical, tolerance_mm=0.01)
        assert target.read_bytes() == good
        assert not tuple(tmp_path.glob(".*.tmp"))
        assert tablet.visible_depth_range == before
    finally:
        tablet.close()
        qapp.processEvents()


@pytest.mark.parametrize("overwrite", [False, True])
def test_pdf_export_respects_file_created_during_real_render(qapp, tmp_path, monkeypatch, overwrite):
    import shiboken6

    target = tmp_path / "well.pdf"
    widget = QLabel("Synthetic depth")
    widget.resize(250, 150)
    job = PrintJobSettings(output_format=PrintOutputFormat.PDF, target=target, dpi=72)
    render = document_export._render_document_pdf_file

    def competing_writer(*args, **kwargs):
        result = render(*args, **kwargs)
        with target.open("xb") as stream:
            stream.write(b"independent PDF")
        return result

    monkeypatch.setattr(document_export, "_render_document_pdf_file", competing_writer)
    try:
        if overwrite:
            result = document_export.export_document_pdf(
                widget, target, job, context=PrintDocumentContext("Synthetic log"), overwrite=True,
            )
            assert result.paths == (target,)
            document = QPdfDocument()
            try:
                assert document.load(str(target)) == QPdfDocument.Error.None_
                assert document.pageCount() == 1
            finally:
                document.close()
                shiboken6.delete(document)
        else:
            with pytest.raises(FileExistsError):
                document_export.export_document_pdf(
                    widget, target, job, context=PrintDocumentContext("Synthetic log"),
                )
            assert target.read_bytes() == b"independent PDF"
        assert set(tmp_path.iterdir()) == {target}
    finally:
        widget.close()
        shiboken6.delete(widget)
