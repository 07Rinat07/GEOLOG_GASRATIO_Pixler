"""Real native static slide export: editable multilingual content and links."""
from dataclasses import replace
from io import BytesIO
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import pytest

from geoworkbench.domain.depth_interval import DepthInterval
from geoworkbench.domain.report_composition import InterpretationReportComposition, ReportHeaderFields
from geoworkbench.printing.interpretation_presentation_pptx_static_slides import (
    export_static_presentation_pptx, plan_presentation_pptx_cards, render_presentation_pptx_static_slides,
)
from geoworkbench.printing.interpretation_presentation_pptx_package import PptxText
from geoworkbench.printing.interpretation_presentation_pptx_chart import prepare_presentation_pptx_charts
from geoworkbench.printing.interpretation_presentation_pptx_verify import render_verified_linked_pptx
from geoworkbench.services.interpretation_presentation_content import (
    confirm_presentation_content, prepare_presentation_content_review,
)
from geoworkbench.services.report_passport import load_report_passport, verify_report_output_artifacts
from test_interpretation_presentation_chart_pages import _build
from test_interpretation_presentation_chart_selection import _context

_NS = {"p": "http://schemas.openxmlformats.org/presentationml/2006/main",
       "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
       "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships"}
_REL = "{http://schemas.openxmlformats.org/package/2006/relationships}"


def _slide(archive, index):
    root = ET.fromstring(archive.read(f"ppt/slides/slide{index}.xml"))
    relation = ET.fromstring(archive.read(f"ppt/slides/_rels/slide{index}.xml.rels"))
    links = {rel.attrib["Id"]: rel.attrib["Target"] for rel in relation.iter(_REL + "Relationship")}
    result = {}
    for shape in root.findall(".//p:sp", _NS):
        props = shape.find("p:nvSpPr/p:cNvPr", _NS)
        texts = [t.text or "" for t in shape.findall("p:txBody/a:p/a:r/a:t", _NS)]
        jump = props.find("a:hlinkClick", _NS)
        if texts:
            result[props.attrib["name"]] = (texts, links[jump.get("{" + _NS["r"] + "}id")] if jump is not None else None, shape)
    return result


@pytest.mark.parametrize("language,source_label,return_label", [
    ("ru", "Источник: кандидат по методике", "К обзору"),
    ("kk", "Дереккөз: әдістеме бойынша үміткер", "Шолуға"),
    ("en", "Source: Method candidate", "Back to overview"),
])
@pytest.mark.parametrize("selected", [(), ("candidate:1", "candidate:0")])
def test_real_linked_pptx_title_cards_and_returns(qapp, tmp_path, language, source_label, return_label, selected):
    session, dataset, source, _ = _context("pptx")
    headers = {f"header_{code}": ReportHeaderFields(
        report_title=f"{code} reviewed title", well_name=f"{code} well",
        summary=f"{code} hidden summary", conclusion=f"{code} hidden conclusion",
    ) for code in ("ru", "kk", "en")}
    session.report_compositions[dataset.dataset_id] = InterpretationReportComposition(
        show_summary=False, show_conclusion=False, **headers,
    )
    review = prepare_presentation_content_review(
        session, source.report, target="pptx", depth_range=DepthInterval(1030., 1080.),
        language=language, interval_ids=selected, annotation_ids=(), candidate_report=source,
    )
    approval = confirm_presentation_content(session, source.report, review)
    path = tmp_path / "presentation.pptx"
    result = export_static_presentation_pptx(
        path, session, source.report, approval,
        get_active_confirmation=lambda: approval, report_source=source, report_name="Presentation",
    )
    verify_report_output_artifacts(load_report_passport(result.passport_path), tmp_path)
    with ZipFile(path) as archive:
        title = " ".join(sum((v[0] for v in _slide(archive, 1).values()), []))
        assert f"{language} reviewed title" in title and f"{language} well" in title
        assert "1030.0" in title and "1080.0" in title and "(MD)" in title
        assert "hidden summary" not in title and "hidden conclusion" not in title
        rows = _slide(archive, 2)
        assert tuple(key for key in rows if key.startswith("row:")) == tuple(f"row:{key}" for key in selected)
        if not selected:
            assert "empty" in rows
        for i, object_id in enumerate(selected, start=3):
            text, jump, shape = rows[f"row:{object_id}"]
            assert jump == f"slide{i}.xml" and text[-1].endswith(str(i))
            assert shape.find("p:spPr/a:solidFill/a:srgbClr", _NS) is not None
            card = _slide(archive, i)
            assert source_label in " ".join(card["card-text"][0])
            assert "(MD)" in " ".join(card["card-text"][0])
            back, destination, _ = card["return"]
            assert back == [return_label] and destination == "slide2.xml"
            assert card["card-text"][2].find("p:txBody/a:p/a:pPr/a:lnSpc/a:spcPts", _NS) is not None


def test_measured_long_card_continuations_preserve_content_and_returns(qapp):
    session, _, source, approval = _context("pptx", ("candidate:1", "candidate:0"))
    data = approval.review.data
    lines = [f"Remark-{i:03d}" for i in range(65)]
    labels = [f"Интервал-{i:02d}" for i in range(16)]
    objects = (replace(data.objects[0], comment="\n".join(lines), label=" ".join(labels)), data.objects[1])
    capacity, plans = plan_presentation_pptx_cards(replace(data, objects=objects))
    assert plans[0].page_count > 1
    layout = _build(session, source, approval, plans, overview_rows_per_page=capacity)
    layout = replace(layout, capture=replace(layout.capture, objects=objects))
    slides = render_presentation_pptx_static_slides(layout, "Presentation")
    first = layout.navigation[0]
    row = next(shape for shape in slides[first.overview_index].shapes
               if isinstance(shape, PptxText) and shape.name == "row:candidate:1")
    assert row.text.split()[:16] == labels
    found = []
    for i in range(first.first_card_index, first.first_card_index + first.card_page_count):
        text = next(s for s in slides[i].shapes if isinstance(s, PptxText) and s.name == "card-text")
        found.extend(line for line in text.text.splitlines() if line.startswith("Remark-"))
        back = next(s for s in slides[i].shapes if isinstance(s, PptxText) and s.name == "return")
        assert back.jump_to == first.overview_index
    assert found == lines
    # Preserve Codex's independent final-package continuation and row-link
    # checks: the actual package, not just the planned native shape list.
    raw = render_verified_linked_pptx(slides, prepare_presentation_pptx_charts(layout).png)
    with ZipFile(BytesIO(raw)) as archive:
        found = []
        for entry in layout.navigation:
            slide = slides[entry.overview_index]
            controls = [s for s in slide.shapes if isinstance(s, PptxText) and s.jump_to is not None]
            linked, = [s for s in controls if s.name == f"row:{entry.object_id}"]
            assert linked.jump_to == entry.first_card_index
            assert all(linked.rect.intersection(other.rect) is None for other in controls if other != linked)
            native = _slide(archive, entry.overview_index + 1)
            assert native[linked.name][1] == f"slide{entry.first_card_index + 1}.xml"
            for i in range(entry.first_card_index, entry.first_card_index + entry.card_page_count):
                card = _slide(archive, i + 1)
                assert card["return"][1] == f"slide{entry.overview_index + 1}.xml"
                found.extend(line for line in card["card-text"][0] if line.startswith("Remark-"))
        assert found == lines


@pytest.mark.parametrize("duplicate", (False, True))
@pytest.mark.parametrize(("language", "exact", "missing", "ambiguous"), (
    ("ru", "Точный отсчёт: 101.0", "Нет точного отсчёта", "Неоднозначная глубина"),
    ("kk", "Нақты өлшем: 101.0", "Нақты өлшем жоқ", "Тереңдік бірмәнді емес"),
    ("en", "Exact sample: 101.0", "No exact sample", "Ambiguous depth"),
))
def test_point_card_values_are_not_invented(qapp, tmp_path, duplicate, language, exact, missing, ambiguous):
    from geoworkbench.domain.report_annotations import (
        ReportAnnotationAnchor, ReportAnnotationKind, ReportAnnotationRecord, report_annotation_scope_id,
    )
    from geoworkbench.services.interpretation_presentation_candidate_source import build_presentation_candidate_report
    from geoworkbench.services.interpretation_presentation_content import PresentationPointRequest
    from geoworkbench.services.interpretation_presentation_legacy_alignment import (
        confirm_presentation_legacy_alignment, prepare_presentation_legacy_alignment,
    )
    from test_interpretation_presentation_points import _context as point_context

    session, _ = point_context(depths=(101., 101., 102., 110.) if duplicate else (100., 101., 102., 110.))
    scope = report_annotation_scope_id("well", "data", "composition")
    points = tuple(ReportAnnotationRecord(
        key, scope, ReportAnnotationKind.CALLOUT, ReportAnnotationAnchor.DEPTH, text=key, depth=depth,
    ) for key, depth in (("ambiguous", 101.), ("null", 102.), ("gap", 105.), ("unrequested", 110.)))
    session.report_compositions["data"] = InterpretationReportComposition(composition_id="composition", annotations=points)
    depth_range = DepthInterval(101., 110.)
    source = build_presentation_candidate_report(session, depth_interval=depth_range)
    report = source.report
    review = prepare_presentation_content_review(
        session, report, target="pptx", depth_range=depth_range, language=language,
        interval_ids=(), annotation_ids=tuple(p.annotation_id for p in points),
        point_requests=tuple(PresentationPointRequest(p.annotation_id, ("TG",)) for p in points[:3]),
        candidate_report=source,
    )
    approval = confirm_presentation_content(session, report, review)
    alignment_review = prepare_presentation_legacy_alignment(
        session, report, approval, active_content=approval, target="pptx",
    )
    alignment = confirm_presentation_legacy_alignment(
        session, report, alignment_review, active_content=approval, target="pptx",
        accepted_object_ids=tuple(row.object_id for row in alignment_review.data.rows),
    )
    path = tmp_path / "point-cards.pptx"
    export_static_presentation_pptx(
        path, session, report, approval, get_active_confirmation=lambda: approval, report_source=source,
        report_name="Point cards", legacy_alignment=alignment, get_active_legacy_alignment=lambda: alignment,
    )
    with ZipFile(path) as archive:
        rows = _slide(archive, 2)
        cards = []
        for point in points:
            row = rows["row:annotation:" + point.annotation_id]
            target = int(row[1].removeprefix("slide").removesuffix(".xml"))
            card = _slide(archive, target)
            assert card["return"][1] == "slide2.xml"
            cards.append(" ".join(card["card-text"][0]))
        if duplicate:
            assert ambiguous in cards[0] and "TG:" not in cards[0]
        else:
            assert exact in cards[0] and "TG: 0.0 %" in cards[0]
        assert exact.replace("101.0", "102.0") in cards[1] and "TG: — %" in cards[1]
        assert missing in cards[2] and "TG:" not in cards[2]
        assert "TG:" not in cards[3] and missing not in cards[3] and ambiguous not in cards[3]


def test_oversized_title_keeps_existing_pptx_pair(qapp, tmp_path):
    session, dataset, source, original = _context("pptx", ())
    path = tmp_path / "prior.pptx"
    result = export_static_presentation_pptx(
        path, session, source.report, original, get_active_confirmation=lambda: original,
        report_source=source, report_name="Presentation",
    )
    before = path.read_bytes(), result.passport_path.read_bytes()
    session.report_compositions[dataset.dataset_id] = InterpretationReportComposition(
        header_en=ReportHeaderFields(report_title="\n".join(f"Line {i}" for i in range(100))),
    )
    review = prepare_presentation_content_review(
        session, source.report, target="pptx", depth_range=DepthInterval(1030., 1080.),
        language="en", interval_ids=(), annotation_ids=(), candidate_report=source,
    )
    approval = confirm_presentation_content(session, source.report, review)
    with pytest.raises(ValueError, match="reserved slide area"):
        export_static_presentation_pptx(
            path, session, source.report, approval, get_active_confirmation=lambda: approval,
            report_source=source, report_name="Presentation", overwrite=True,
        )
    assert (path.read_bytes(), result.passport_path.read_bytes()) == before


@pytest.mark.parametrize("mutation", ("fill", "spacing"))
def test_final_package_rejects_changed_native_control_style(qapp, tmp_path, monkeypatch, mutation):
    from io import BytesIO
    from geoworkbench.printing import interpretation_presentation_pptx_publication as publication

    session, _, source, approval = _context("pptx", ("candidate:1",))
    path = tmp_path / "control.pptx"
    real = publication.render_presentation_pptx_package

    def modified(*args):
        data = real(*args)
        new = BytesIO()
        with ZipFile(BytesIO(data)) as archive, ZipFile(new, "w") as output:
            for entry in archive.infolist():
                content = archive.read(entry.filename)
                if entry.filename == "ppt/slides/slide2.xml":
                    if mutation == "fill":
                        assert b'val="EAF1F8"' in content
                        content = content.replace(b'val="EAF1F8"', b'val="FFFFFF"', 1)
                    else:
                        assert b'<a:spcPts val="2200"' in content
                        content = content.replace(b'<a:spcPts val="2200"', b'<a:spcPts val="4000"', 1)
                output.writestr(entry, content)
        return new.getvalue()

    monkeypatch.setattr(publication, "render_presentation_pptx_package", modified)
    with pytest.raises(ValueError):
        export_static_presentation_pptx(
            path, session, source.report, approval, get_active_confirmation=lambda: approval,
            report_source=source, report_name="Presentation",
        )
    assert not list(tmp_path.iterdir())


def test_pdf_approval_cannot_be_used_for_pptx(qapp, tmp_path):
    session, _, source, approval = _context("interactive_pdf")
    with pytest.raises(ValueError, match="PPTX"):
        plan_presentation_pptx_cards(approval.review.data)
    with pytest.raises(ValueError, match="PPTX"):
        export_static_presentation_pptx(
            tmp_path / "wrong.pptx", session, source.report, approval,
            get_active_confirmation=lambda: approval, report_source=source, report_name="Presentation",
        )
    assert not list(tmp_path.iterdir())


def test_multiple_overviews_and_overlapping_points_preserve_every_return(qapp, tmp_path):
    from geoworkbench.domain.report_annotations import (
        ReportAnnotationAnchor, ReportAnnotationKind, ReportAnnotationRecord, report_annotation_scope_id,
    )
    from geoworkbench.services.interpretation_presentation_candidate_source import build_presentation_candidate_report
    from geoworkbench.services.interpretation_presentation_legacy_alignment import (
        confirm_presentation_legacy_alignment, prepare_presentation_legacy_alignment,
    )
    from test_interpretation_presentation_points import _context as point_context

    session, _ = point_context(depths=(100., 101., 102., 110.))
    scope = report_annotation_scope_id("well", "data", "composition")
    # Twelve distinct author marks at exactly the same depth. A single
    # chart line cannot substitute for twelve independently reachable rows.
    remarks = [f"Long-remark-{index:03d}" for index in range(65)]
    points = tuple(ReportAnnotationRecord(
        f"point-{i:02d}", scope, ReportAnnotationKind.CALLOUT, ReportAnnotationAnchor.DEPTH,
        text="\n".join(remarks) if i == 0 else f"point detail {i:02d}", depth=101.,
    ) for i in range(12))
    session.report_compositions["data"] = InterpretationReportComposition(composition_id="composition", annotations=points)
    depth_range = DepthInterval(101., 110.)
    source = build_presentation_candidate_report(session, depth_interval=depth_range)
    report = source.report
    review = prepare_presentation_content_review(
        session, report, target="pptx", depth_range=depth_range, language="en",
        interval_ids=(), annotation_ids=tuple(p.annotation_id for p in points), candidate_report=source,
    )
    approval = confirm_presentation_content(session, report, review)
    alignment_review = prepare_presentation_legacy_alignment(
        session, report, approval, active_content=approval, target="pptx",
    )
    alignment = confirm_presentation_legacy_alignment(
        session, report, alignment_review, active_content=approval, target="pptx",
        accepted_object_ids=tuple(row.object_id for row in alignment_review.data.rows),
    )
    path = tmp_path / "overlap.pptx"
    result = export_static_presentation_pptx(
        path, session, report, approval, get_active_confirmation=lambda: approval, report_source=source,
        report_name="Point cards", legacy_alignment=alignment, get_active_legacy_alignment=lambda: alignment,
    )
    verify_report_output_artifacts(load_report_passport(result.passport_path), tmp_path)
    with ZipFile(path) as archive:
        root = ET.fromstring(archive.read("ppt/presentation.xml"))
        number = len(root.findall("p:sldIdLst/p:sldId", _NS))
        slide_data = {i: _slide(archive, i) for i in range(1, number + 1)}
        rows = {key: (i, value) for i, shapes in slide_data.items()
                for key, value in shapes.items() if key.startswith("row:")}
        assert tuple(rows) == tuple(f"row:annotation:{point.annotation_id}" for point in points)
        assert len({i for i, _ in rows.values()}) > 1
        targets = [(i, int(value[1].removeprefix("slide").removesuffix(".xml"))) for i, value in rows.values()]
        assert len(set(target for _, target in targets)) == len(points)
        first, first_target = targets[0]
        assert targets[1][1] > first_target + 1
        found = []
        for k, (overview, target) in enumerate(targets):
            end = targets[k + 1][1] if k + 1 < len(targets) else number + 1
            for slide in range(target, end):
                card = slide_data[slide]
                assert card["return"][1] == f"slide{overview}.xml"
                found.extend(line for line in card["card-text"][0] if line.startswith("Long-remark-"))
        assert first > 0 and found == remarks


@pytest.mark.parametrize("mutation", ("source", "page-map"))
def test_measured_plan_rejects_changed_capture_without_replacing_previous_output(qapp, tmp_path, monkeypatch, mutation):
    from geoworkbench.printing import interpretation_presentation_pptx_export as seam

    session, _, source, approval = _context("pptx", ("candidate:1", "candidate:0"))
    path = tmp_path / "existing.pptx"
    kwargs = dict(get_active_confirmation=lambda: approval, report_source=source, report_name="Presentation")
    result = export_static_presentation_pptx(path, session, source.report, approval, **kwargs)
    before = (path.read_bytes(), result.passport_path.read_bytes())
    real_prepare = seam.prepare_presentation_chart_pages

    def prepare(*args, **kw):
        layout = real_prepare(*args, **kw)
        if mutation == "source":
            objects = (replace(layout.capture.objects[0], label="Unreviewed replacement"), *layout.capture.objects[1:])
            return replace(layout, capture=replace(layout.capture, objects=objects))
        nav = layout.navigation
        return replace(layout, navigation=(replace(nav[0], overview_row=nav[0].overview_row + 1), *nav[1:]))

    monkeypatch.setattr(seam, "prepare_presentation_chart_pages", prepare)
    with pytest.raises(ValueError, match="differs from measured text plan"):
        export_static_presentation_pptx(path, session, source.report, approval, overwrite=True, **kwargs)
    assert (path.read_bytes(), result.passport_path.read_bytes()) == before


def test_export_uses_one_measured_text_plan_across_chart_capture(qapp, tmp_path, monkeypatch):
    from PySide6.QtGui import QFont
    from geoworkbench.printing import interpretation_presentation_pptx_export as seam
    from geoworkbench.printing import interpretation_presentation_pptx_static_slides as slides
    from geoworkbench.project.interpretation_controller import InterpretationController
    from geoworkbench.services.interpretation_presentation_candidate_source import build_presentation_candidate_report
    from geoworkbench.services.interpretation_presentation_legacy_alignment import (
        confirm_presentation_legacy_alignment, prepare_presentation_legacy_alignment,
    )
    from tools.capture_interpretation_report import _session

    session = _session()
    from geoworkbench.domain.report_composition import ReportTrackVisibility
    assert session.current_dataset is not None
    session.report_compositions[session.current_dataset.dataset_id] = InterpretationReportComposition(
        cuttings=ReportTrackVisibility.HIDE, lba=ReportTrackVisibility.HIDE,
    )
    interval = DepthInterval(1010., 1090.)
    source = build_presentation_candidate_report(session, threshold=3., depth_interval=interval)
    candidate, = source.report.candidates
    controller = InterpretationController(session)
    controller.add_interpretation("Synthetic acceptance")
    notes = [f"Note {i:03d}" for i in range(55)]
    controller.add_interval(candidate.top_depth - .25, candidate.bottom_depth + .25,
                            "synthetic", "Overlap", comment="\n".join(notes))
    source = build_presentation_candidate_report(session, threshold=3., depth_interval=interval)
    review = prepare_presentation_content_review(session, source.report, target="pptx", depth_range=interval,
        language="ru", interval_ids=("candidate:0", "manual:0"), annotation_ids=(), candidate_report=source)
    approval = confirm_presentation_content(session, source.report, review)
    alignment_review = prepare_presentation_legacy_alignment(
        session, source.report, approval, active_content=approval, target="pptx",
    )
    alignment = confirm_presentation_legacy_alignment(
        session, source.report, alignment_review, active_content=approval, target="pptx",
        accepted_object_ids=tuple(row.object_id for row in alignment_review.data.rows),
    )
    real_prepare = seam.prepare_presentation_chart_pages
    real_measure = slides._measure
    captured = False
    measurements = []

    def measure(*args):
        def font(*args):
            value = QFont(*args)
            if captured:
                value.setStretch(300)
            return value
        with monkeypatch.context() as patch:
            patch.setattr(slides, "QFont", font)
            result = real_measure(*args)
        measurements.append(captured)
        return result

    def prepare(*args, **kwargs):
        nonlocal captured
        layout = real_prepare(*args, **kwargs)
        captured = True
        return layout

    monkeypatch.setattr(slides, "_measure", measure)
    monkeypatch.setattr(seam, "prepare_presentation_chart_pages", prepare)
    path = tmp_path / "frozen.pptx"
    result = export_static_presentation_pptx(path, session, source.report, approval,
        get_active_confirmation=lambda: approval, report_source=source, report_name="Presentation",
        legacy_alignment=alignment, get_active_legacy_alignment=lambda: alignment)
    assert measurements == [False]
    verify_report_output_artifacts(load_report_passport(result.passport_path), tmp_path)
    with ZipFile(path) as archive:
        pages = [_slide(archive, i) for i in range(1, 1 + len([n for n in archive.namelist()
                 if n.startswith("ppt/slides/slide") and n.endswith(".xml")]))]
        found = [line for page in pages if "card-text" in page
                 for line in page["card-text"][0] if line.startswith("Note ")]
        assert found == notes
