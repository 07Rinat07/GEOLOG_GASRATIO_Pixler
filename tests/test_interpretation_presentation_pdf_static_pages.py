"""Verify static pages and visible link targets in the finalized PDF."""

from dataclasses import replace
from json import loads

import pymupdf as fitz
import pytest

from geoworkbench.printing.interpretation_presentation_pdf_static_pages import (
    export_static_presentation_pdf,
    plan_presentation_pdf_cards,
    render_presentation_pdf_static_pages,
)
from geoworkbench.printing.interpretation_presentation_pdf_writer import finalize_presentation_pdf
from geoworkbench.services.interpretation_presentation_page_map import PresentationCardPagination
from test_interpretation_presentation_chart_pages import _build
from test_interpretation_presentation_chart_selection import _context


def _linked_rows(page):
    links = page.get_links()
    rows = [link for link in links if link["from"].x0 >= 520]
    markers = [link for link in links if link["from"].x1 < 520]
    assert len(rows) + len(markers) == len(links)
    assert [m["page"] for m in markers] == [r["page"] for r in rows]
    for marker in markers:
        assert marker["kind"] == fitz.LINK_GOTO
        assert page.get_textbox(marker["from"]).strip() == str(marker["page"] + 1)
        assert all(not marker["from"].intersects(other["from"]) for other in links if other is not marker)
    return rows


def test_static_pages_render_visible_navigation_and_selection(qapp):
    session, _, source, approval = _context("interactive_pdf", ("candidate:1", "candidate:0"))
    layout = _build(session, source, approval, (
        PresentationCardPagination("candidate:1", 1), PresentationCardPagination("candidate:0", 1),
    ))
    rendered = render_presentation_pdf_static_pages(layout, "Interpretation")
    result = finalize_presentation_pdf(
        rendered.pdf, layout,
        overview_rows=rendered.overview_rows, card_return_areas=rendered.card_return_areas,
    )
    with fitz.open(stream=result, filetype="pdf") as pdf:
        assert pdf.page_count == 5
        assert "Interpretation" in pdf[0].get_text()
        assert tuple(pdf[1].rect) == (0, 0, 960, 540)
        for overview, card in ((1, 3), (2, 4)):
            link, = _linked_rows(pdf[overview])
            assert link["page"] == card
            assert f"p. {card + 1}" in pdf[overview].get_textbox(link["from"])
            link, = pdf[card].get_links()
            assert link["page"] == overview
            assert "Back to overview" in pdf[card].get_textbox(link["from"])
            assert "Card 1/1" in pdf[card].get_text()


def test_empty_selection_draws_only_title_and_overview(qapp):
    session, _, source, approval = _context("interactive_pdf", ())
    layout = _build(session, source, approval, ())
    rendered = render_presentation_pdf_static_pages(layout, "Interpretation")
    assert not rendered.overview_rows
    assert not rendered.card_return_areas
    with fitz.open(stream=rendered.pdf, filetype="pdf") as pdf:
        assert pdf.page_count == 2
        assert "No selected objects" in pdf[1].get_text()


def test_export_publishes_the_rendered_static_pages(qapp, tmp_path):
    session, _, source, approval = _context("interactive_pdf", ("candidate:1",))
    path = tmp_path / "interpretation_interactive.pdf"
    result = export_static_presentation_pdf(
        path, session, source.report, approval,
        get_active_confirmation=lambda: approval, report_source=source, report_name="Interpretation",
    )
    assert result.passport_path.is_file()
    with fitz.open(path) as pdf:
        assert pdf[1].get_links()[0]["page"] == 2
        assert pdf[2].get_links()[0]["page"] == 1
        assert pdf[2].get_images()


def test_planned_continuations_preserve_long_text_and_return_links(qapp):
    session, _, source, approval = _context("interactive_pdf", ("candidate:1",))
    data = approval.review.data
    lines = [f"Remark-{number:03d}" for number in range(65)]
    item = replace(data.objects[0], comment="\n".join(lines))
    plans = plan_presentation_pdf_cards(replace(data, objects=(item,)))
    assert plans[0].page_count > 1
    layout = _build(session, source, approval, plans)
    layout = replace(layout, capture=replace(layout.capture, objects=(item,)))
    rendered = render_presentation_pdf_static_pages(layout, "Interpretation")
    output = finalize_presentation_pdf(
        rendered.pdf, layout, overview_rows=rendered.overview_rows,
        card_return_areas=rendered.card_return_areas,
    )
    with fitz.open(stream=output, filetype="pdf") as pdf:
        assert pdf.page_count == plans[0].page_count + 2
        found = []
        for index in range(2, pdf.page_count):
            found.extend(line for line in pdf[index].get_text().splitlines() if line.startswith("Remark-"))
            assert pdf[index].get_links()[0]["page"] == 1
        assert found == lines


def test_overview_wraps_long_label_inside_its_own_link(qapp):
    session, _, source, approval = _context("interactive_pdf", ("candidate:1", "candidate:0"))
    data = approval.review.data
    title_words = [f"Интервал-{index:02d}" for index in range(16)]
    long_item = replace(data.objects[0], label=" ".join(title_words))
    short_item = replace(data.objects[1], label="Короткий интервал")
    objects = (long_item, short_item)
    plans = plan_presentation_pdf_cards(replace(data, objects=objects))
    layout = _build(session, source, approval, plans, overview_rows_per_page=2)
    layout = replace(layout, capture=replace(layout.capture, objects=objects))
    rendered = render_presentation_pdf_static_pages(layout, "Interpretation")
    output = finalize_presentation_pdf(
        rendered.pdf, layout,
        overview_rows=rendered.overview_rows, card_return_areas=rendered.card_return_areas,
    )
    with fitz.open(stream=output, filetype="pdf") as pdf:
        overview = pdf[1]
        first, second = sorted(_linked_rows(overview), key=lambda link: link["from"].y0)
        first_text = overview.get_textbox(first["from"])
        assert [word for word in first_text.split() if word.startswith("Интервал-")] == title_words
        assert first["from"].y1 < second["from"].y0
        assert "Короткий интервал" in overview.get_textbox(second["from"])
        for link, entry in zip((first, second), layout.navigation, strict=True):
            assert link["page"] == entry.first_card_index
            assert f"p. {entry.first_card_index + 1}" in overview.get_textbox(link["from"])
            assert pdf[entry.first_card_index].get_links()[0]["page"] == 1


@pytest.mark.parametrize(("language", "source_text"), (
    ("ru", "Источник: кандидат по методике"),
    ("kk", "Дереккөз: әдістеме бойынша үміткер"),
    ("en", "Source: Method candidate"),
))
def test_candidate_card_displays_depth_axis_and_source(qapp, language, source_text):
    session, _, source, approval = _context("interactive_pdf", ("candidate:1",))
    layout = _build(session, source, approval, (PresentationCardPagination("candidate:1", 1),))
    layout = replace(layout, capture=replace(layout.capture, language=language))
    rendered = render_presentation_pdf_static_pages(layout, "Interpretation")
    with fitz.open(stream=rendered.pdf, filetype="pdf") as pdf:
        card_text = pdf[2].get_text()
        assert source_text in card_text
        assert "(MD)" in card_text


@pytest.mark.parametrize("duplicate", (False, True))
@pytest.mark.parametrize(("language", "exact", "missing", "ambiguous", "requested"), (
    ("ru", "Точный отсчёт: 101.0", "Нет точного отсчёта", "Неоднозначная глубина",
     "Запрошенные каналы (ключи): TG"),
    ("kk", "Нақты өлшем: 101.0", "Нақты өлшем жоқ", "Тереңдік бірмәнді емес",
     "Сұралған арналар (кілттер): TG"),
    ("en", "Exact sample: 101.0", "No exact sample", "Ambiguous depth",
     "Requested channels (keys): TG"),
))
def test_point_cards_explain_missing_and_exact_measurements(
    qapp, tmp_path, language, exact, missing, ambiguous, requested, duplicate,
):
    from geoworkbench.domain.depth_interval import DepthInterval
    from geoworkbench.domain.report_annotations import (
        ReportAnnotationAnchor, ReportAnnotationKind, ReportAnnotationRecord,
        report_annotation_scope_id,
    )
    from geoworkbench.domain.report_composition import InterpretationReportComposition
    from geoworkbench.services.interpretation_presentation_candidate_source import (
        build_presentation_candidate_report,
    )
    from geoworkbench.services.interpretation_presentation_content import (
        PresentationPointRequest, confirm_presentation_content, prepare_presentation_content_review,
    )
    from geoworkbench.services.interpretation_presentation_legacy_alignment import (
        confirm_presentation_legacy_alignment, prepare_presentation_legacy_alignment,
    )
    from test_interpretation_presentation_points import _context as point_context

    session, _ = point_context(depths=(101., 101., 102., 110.) if duplicate else (100., 101., 102., 110.))
    scope_id = report_annotation_scope_id("well", "data", "composition")
    points = tuple(
        ReportAnnotationRecord(
            name, scope_id, ReportAnnotationKind.CALLOUT, ReportAnnotationAnchor.DEPTH,
            text=name, depth=depth,
        )
        for name, depth in (("ambiguous", 101.), ("null", 102.), ("gap", 105.), ("unrequested", 110.))
    )
    session.report_compositions["data"] = InterpretationReportComposition(
        composition_id="composition", annotations=points,
    )
    depth_range = DepthInterval(101., 110.)
    source = build_presentation_candidate_report(session, depth_interval=depth_range)
    report = source.report
    review = prepare_presentation_content_review(
        session, report, target="interactive_pdf", depth_range=depth_range, language=language,
        interval_ids=(), annotation_ids=tuple(p.annotation_id for p in points),
        point_requests=tuple(PresentationPointRequest(p.annotation_id, ("TG",)) for p in points[:3]),
        candidate_report=source,
    )
    approval = confirm_presentation_content(session, report, review)
    alignment_review = prepare_presentation_legacy_alignment(
        session, report, approval, active_content=approval, target="interactive_pdf",
    )
    alignment = confirm_presentation_legacy_alignment(
        session, report, alignment_review, active_content=approval, target="interactive_pdf",
        accepted_object_ids=tuple(row.object_id for row in alignment_review.data.rows),
    )
    path = tmp_path / "point_cards.pdf"
    result = export_static_presentation_pdf(
        path, session, report, approval,
        get_active_confirmation=lambda: approval, report_source=source, report_name="Point cards",
        legacy_alignment=alignment, get_active_legacy_alignment=lambda: alignment,
    )
    from geoworkbench.services.report_passport import load_report_passport

    options = dict(load_report_passport(result.passport_path)["render"]["options"])
    assert loads(options["selected_object_ids"]) == [f"annotation:{p.annotation_id}" for p in points]
    alignment_payload = loads(options["legacy_axis_alignment"])
    assert alignment_payload["historical_axis_known"] is False
    assert alignment_payload["depth_range"] == [101., 110.]
    assert alignment_payload["rows"] == [
        {
            "object_id": f"annotation:{p.annotation_id}", "source": "annotation",
            "record_id": p.annotation_id, "interpretation_id": None,
            "original_top": p.depth, "original_bottom": p.depth,
            "report_top": p.depth, "report_bottom": p.depth,
        }
        for p in points
    ]
    with fitz.open(path) as pdf:
        links = sorted(_linked_rows(pdf[1]), key=lambda link: link["from"].y0)
        assert len(links) == 4
        cards = [pdf[link["page"]].get_text() for link in links]
        if duplicate:
            assert ambiguous in cards[0] and requested in cards[0]
            assert "TG:" not in cards[0]
        else:
            assert exact in cards[0]
            assert "TG: 0.0 %" in cards[0]
            assert ambiguous not in cards[0] and missing not in cards[0]
        assert exact.replace("101.0", "102.0") in cards[1]
        assert "TG: — %" in cards[1]
        assert missing in cards[2] and requested in cards[2]
        assert "TG:" not in cards[2]
        assert all(label not in cards[3] for label in (exact.split(":")[0], missing, ambiguous, requested))
        assert "TG:" not in cards[3]


@pytest.mark.parametrize(("language", "names"), (
    ("ru", ("Круг", "Квадрат", "Ромб", "Треугольник", "Керн", "Крест")),
    ("kk", ("Шеңбер", "Шаршы", "Ромб", "Үшбұрыш", "Керн", "Айқыш")),
    ("en", ("Circle", "Square", "Diamond", "Triangle", "Core", "Cross")),
))
def test_textless_author_symbols_retain_visible_identity_in_final_pdf(qapp, tmp_path, language, names):
    from geoworkbench.domain.depth_interval import DepthInterval
    from geoworkbench.domain.report_annotations import (
        ReportAnnotationAnchor, ReportAnnotationKind, ReportAnnotationRecord,
        report_annotation_scope_id,
    )
    from geoworkbench.domain.report_author_symbols import AuthorSymbolId
    from geoworkbench.domain.report_composition import InterpretationReportComposition
    from geoworkbench.services.interpretation_presentation_candidate_source import (
        build_presentation_candidate_report,
    )
    from geoworkbench.services.interpretation_presentation_content import (
        confirm_presentation_content, prepare_presentation_content_review,
    )
    from geoworkbench.services.interpretation_presentation_legacy_alignment import (
        confirm_presentation_legacy_alignment, prepare_presentation_legacy_alignment,
    )
    from test_interpretation_presentation_points import _context as point_context

    session, _ = point_context(depths=(100., 101., 102., 110.))
    scope_id = report_annotation_scope_id("well", "data", "composition")
    symbols = tuple(
        ReportAnnotationRecord(
            symbol.value, scope_id, ReportAnnotationKind.SYMBOL, ReportAnnotationAnchor.DEPTH,
            depth=101., symbol_id=symbol,
        )
        for symbol in AuthorSymbolId
    )
    session.report_compositions["data"] = InterpretationReportComposition(
        composition_id="composition", annotations=symbols,
    )
    depth_range = DepthInterval(101., 110.)
    source = build_presentation_candidate_report(session, depth_interval=depth_range)
    report = source.report
    review = prepare_presentation_content_review(
        session, report, target="interactive_pdf", depth_range=depth_range, language=language,
        interval_ids=(), annotation_ids=tuple(s.annotation_id for s in symbols),
        candidate_report=source,
    )
    approval = confirm_presentation_content(session, report, review)
    alignment_review = prepare_presentation_legacy_alignment(
        session, report, approval, active_content=approval, target="interactive_pdf",
    )
    alignment = confirm_presentation_legacy_alignment(
        session, report, alignment_review, active_content=approval, target="interactive_pdf",
        accepted_object_ids=tuple(row.object_id for row in alignment_review.data.rows),
    )
    path = tmp_path / "author_symbols.pdf"
    export_static_presentation_pdf(
        path, session, report, approval,
        get_active_confirmation=lambda: approval, report_source=source, report_name="Symbols",
        legacy_alignment=alignment, get_active_legacy_alignment=lambda: alignment,
    )
    with fitz.open(path) as pdf:
        overview = pdf[1]
        links = sorted(_linked_rows(overview), key=lambda link: link["from"].y0)
        assert len(links) == len(names)
        for link, name in zip(links, names, strict=True):
            mark = {"ru": "Символ", "kk": "Таңба", "en": "Symbol"}[language]
            label = f"{mark} ({name})"
            assert label in overview.get_textbox(link["from"])
            card = pdf[link["page"]]
            assert label in card.get_text()
            assert all(f"{mark} ({other})" not in card.get_text() for other in names if other != name)
            assert "101.0" in card.get_text()
            assert card.get_links()[0]["page"] == 1


@pytest.mark.parametrize("language,range_label", (
    ("ru", "Диапазон"), ("kk", "Аралық"), ("en", "Range"),
))
def test_title_uses_reviewed_document_fields_and_exact_selected_range(qapp, tmp_path, language, range_label):
    from geoworkbench.domain.report_composition import (
        InterpretationReportComposition, ReportHeaderFields,
    )
    from geoworkbench.services.interpretation_presentation_content import (
        prepare_presentation_content_review, confirm_presentation_content,
    )
    from geoworkbench.domain.depth_interval import DepthInterval

    session, dataset, source, _ = _context("interactive_pdf")
    headers = {
        f"header_{code}": ReportHeaderFields(
            report_title=f"{code} reviewed title", field_name=f"{code} area",
            well_name=f"{code} well", prepared_by=f"{code} author",
            report_date="2026-12-29", document_number=f"{code} doc",
            summary=f"{code} hidden summary", conclusion=f"{code} hidden conclusion",
        )
        for code in ("ru", "kk", "en")
    }
    session.report_compositions[dataset.dataset_id] = InterpretationReportComposition(
        show_summary=False, show_conclusion=False, **headers,
    )
    review = prepare_presentation_content_review(
        session, source.report, target="interactive_pdf", depth_range=DepthInterval(1030., 1080.),
        language=language, interval_ids=(), annotation_ids=(), candidate_report=source,
    )
    approval = confirm_presentation_content(session, source.report, review)
    path = tmp_path / "reviewed.pdf"
    result = export_static_presentation_pdf(
        path, session, source.report, approval, get_active_confirmation=lambda: approval,
        report_source=source, report_name="Presentation",
    )
    assert result.passport_path.is_file()
    with fitz.open(path) as pdf:
        text = pdf[0].get_text()
        for expected in ("Presentation", f"{language} reviewed title", f"{language} area",
                         f"{language} well", f"{language} author", "2026-12-29",
                         f"{language} doc", range_label, "1030.0", "1080.0", "(MD)"):
            assert expected in text
        all_text = "\n".join(page.get_text() for page in pdf)
        assert "hidden summary" not in all_text and "hidden conclusion" not in all_text
        assert "1010.0" not in text and "1090.0" not in text
        for other in {"ru", "kk", "en"} - {language}:
            assert f"{other} reviewed title" not in all_text
            assert f"{other} doc" not in all_text


def test_overlong_reviewed_title_is_not_silently_dropped_or_published(qapp, tmp_path):
    from geoworkbench.domain.report_composition import InterpretationReportComposition, ReportHeaderFields
    from geoworkbench.services.interpretation_presentation_content import (
        prepare_presentation_content_review, confirm_presentation_content,
    )
    from geoworkbench.domain.depth_interval import DepthInterval

    session, dataset, source, original = _context("interactive_pdf", ())
    path = tmp_path / "reviewed.pdf"
    prior = export_static_presentation_pdf(
        path, session, source.report, original, get_active_confirmation=lambda: original,
        report_source=source, report_name="Presentation",
    )
    previous = path.read_bytes(), prior.passport_path.read_bytes()
    session.report_compositions[dataset.dataset_id] = InterpretationReportComposition(
        header_en=ReportHeaderFields(report_title="\n".join(f"Line {i}" for i in range(100))),
    )
    review = prepare_presentation_content_review(
        session, source.report, target="interactive_pdf", depth_range=DepthInterval(1030., 1080.),
        language="en", interval_ids=(), annotation_ids=(), candidate_report=source,
    )
    approval = confirm_presentation_content(session, source.report, review)
    with pytest.raises(ValueError, match="page limit"):
        export_static_presentation_pdf(
            path, session, source.report, approval, get_active_confirmation=lambda: approval,
            report_source=source, report_name="Presentation", overwrite=True,
        )
    assert (path.read_bytes(), prior.passport_path.read_bytes()) == previous


def test_pdf_markers_keep_visible_depths_separate_and_skip_clipped_objects(qapp):
    from geoworkbench.printing.interpretation_presentation_pdf_markers import draw_overview_markers
    from geoworkbench.services.interpretation_presentation_chart_placement import PlacementRect

    session, _, source, approval = _context("interactive_pdf", ("candidate:1", "candidate:0"))
    layout = _build(session, source, approval, (
        PresentationCardPagination("candidate:1", 1), PresentationCardPagination("candidate:0", 1),
    ), overview_rows_per_page=2)
    item = layout.pages[1]
    rows = {key: PlacementRect(520, 82 + i * 50, 934, 127 + i * 50)
            for i, key in enumerate(item.page.object_ids)}
    with fitz.open() as doc:
        for _ in layout.pages:
            doc.new_page(width=960, height=540)
        for depth in (2, 538):
            overlays = tuple(replace(o, band=None, line=((30, depth), (480, depth)))
                             for o in item.chart.overlays)
            page = replace(item, chart=replace(item.chart, overlays=overlays))
            areas = draw_overview_markers(doc, replace(layout, pages=(page,)), rows)
            first, second = areas.values()
            assert 0 <= first.top < first.bottom < second.top < second.bottom <= 540
        clipped = replace(item.chart, overlays=tuple(replace(o, band=None, line=None) for o in item.chart.overlays))
        assert not draw_overview_markers(doc, replace(layout, pages=(replace(item, chart=clipped),)), rows)


@pytest.mark.parametrize("mutation", ("source", "page-map"))
def test_measured_pdf_text_rejects_changed_capture_and_preserves_prior_output(qapp, tmp_path, monkeypatch, mutation):
    from geoworkbench.printing import interpretation_presentation_pdf_export as seam

    session, _, source, approval = _context("interactive_pdf", ("candidate:1", "candidate:0"))
    path = tmp_path / "existing_interactive.pdf"
    kwargs = dict(get_active_confirmation=lambda: approval, report_source=source, report_name="Interpretation")
    result = export_static_presentation_pdf(path, session, source.report, approval, **kwargs)
    before = (path.read_bytes(), result.passport_path.read_bytes())
    actual_prepare = seam.prepare_presentation_chart_pages

    def prepare(*args, **kw):
        layout = actual_prepare(*args, **kw)
        if mutation == "source":
            objects = (replace(layout.capture.objects[0], label="Unreviewed replacement"), *layout.capture.objects[1:])
            return replace(layout, capture=replace(layout.capture, objects=objects))
        nav = layout.navigation
        return replace(layout, navigation=(replace(nav[0], overview_row=nav[0].overview_row + 1), *nav[1:]))

    monkeypatch.setattr(seam, "prepare_presentation_chart_pages", prepare)
    with pytest.raises(ValueError, match="differs from measured PDF text plan"):
        export_static_presentation_pdf(path, session, source.report, approval, overwrite=True, **kwargs)
    assert (path.read_bytes(), result.passport_path.read_bytes()) == before
