"""Visible reviewed narrative sections in actual linked PDF and PPTX files."""
from dataclasses import replace
from hashlib import sha256
from json import loads
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import pymupdf as fitz
import pytest

from geoworkbench.domain.depth_interval import DepthInterval
from geoworkbench.domain.report_composition import InterpretationReportComposition, ReportHeaderFields
from geoworkbench.printing.interpretation_presentation_pdf_static_pages import export_static_presentation_pdf
from geoworkbench.printing.interpretation_presentation_pptx_static_slides import export_static_presentation_pptx
from geoworkbench.services.interpretation_presentation_content import (
    confirm_presentation_content, prepare_presentation_content_review,
)
from geoworkbench.services.interpretation_presentation_page_map import (
    PresentationCardPagination, PresentationNarrativePagination, build_presentation_page_map,
    validate_presentation_narrative_pages,
)
from geoworkbench.services.report_passport import load_report_passport, verify_report_output_artifacts
from test_interpretation_presentation_chart_selection import _context
from test_interpretation_presentation_pptx_static_slides import _NS, _slide

_FORMATS = {"pptx": (export_static_presentation_pptx, "pptx"),
            "interactive_pdf": (export_static_presentation_pdf, "pdf")}


def _approval(session, source, target, language, selected=("candidate:1", "candidate:0")):
    review = prepare_presentation_content_review(
        session, source.report, target=target, depth_range=DepthInterval(1030., 1080.),
        language=language, interval_ids=selected, annotation_ids=(), candidate_report=source,
    )
    return confirm_presentation_content(session, source.report, review)


@pytest.mark.parametrize("target", tuple(_FORMATS))
@pytest.mark.parametrize("language,summary,conclusion,remarks", (
    ("ru", "Краткое резюме", "Заключение", "Примечания"),
    ("kk", "Қысқаша түйін", "Қорытынды", "Ескертпелер"),
    ("en", "Executive summary", "Conclusion", "Remarks"),
))
@pytest.mark.parametrize("visible", (True, False))
def test_actual_output_keeps_only_reviewed_narratives_and_all_links(
    qapp, tmp_path, target, language, summary, conclusion, remarks, visible,
):
    session, dataset, source, _ = _context(target)
    # Explicit long authored sections, not generated/geological assertions.
    summary_lines = [f"{language} Summary-line-{i:03d}" for i in range(100)]
    conclusion_lines = [f"{language} Conclusion-line-{i:03d}" for i in range(70)]
    notes = f"{language} Approved note"
    headers = {f"header_{code}": ReportHeaderFields(
        report_title=f"{code} title",
        summary="\n".join(summary_lines) if code == language else f"{code} FOREIGN SUMMARY",
        conclusion="\n".join(conclusion_lines) if code == language else f"{code} FOREIGN CONCLUSION",
        remarks=notes if code == language else f"{code} FOREIGN REMARKS",
    ) for code in ("ru", "kk", "en")}
    session.report_compositions[dataset.dataset_id] = InterpretationReportComposition(
        show_summary=visible, show_conclusion=visible, **headers,
    )
    approval = _approval(session, source, target, language)
    exporter, extension = _FORMATS[target]
    path = tmp_path / f"report.{extension}"
    result = exporter(path, session, source.report, approval, get_active_confirmation=lambda: approval,
                      report_source=source, report_name="Report")
    payload = load_report_passport(result.passport_path)
    verify_report_output_artifacts(payload, tmp_path)
    opts = dict(payload["render"]["options"])
    expected = [("summary", "\n".join(summary_lines)), ("conclusion", "\n".join(conclusion_lines))] if visible else []
    expected.append(("remarks", notes))
    assert loads(opts["reviewed_narratives"]) == [
        {"kind": kind, "sha256": sha256(text.encode()).hexdigest()} for kind, text in expected
    ]
    if target == "pptx":
        with ZipFile(path) as archive:
            root = ET.fromstring(archive.read("ppt/presentation.xml"))
            size = len(root.findall("p:sldIdLst/p:sldId", _NS))
            pages = [_slide(archive, i) for i in range(1, size + 1)]
            texts = ["\n".join(line for value in page.values() for line in value[0]) for page in pages]
            overview_indices = [i for i, p in enumerate(pages) if any(k.startswith("row:") for k in p)]
            assert overview_indices
            for i in overview_indices:
                for key, (_, jump, _) in pages[i].items():
                    if key.startswith("row:"):
                        j = int(jump.removeprefix("slide").removesuffix(".xml")) - 1
                        assert pages[j]["return"][1] == f"slide{i + 1}.xml"
            for index, page in enumerate(pages):
                if "section-text" in page:
                    assert not any(value[1] for value in page.values())
                    raw = ET.fromstring(archive.read(f"ppt/slides/slide{index + 1}.xml"))
                    assert not raw.findall(".//p:pic", _NS)
    else:
        with fitz.open(path) as pdf:
            texts = [page.get_text(flags=fitz.TEXTFLAGS_TEXT & ~fitz.TEXT_PRESERVE_LIGATURES) for page in pdf]
            overview_indices = [i for i, page in enumerate(pdf) if any(link["page"] > i for link in page.get_links())]
            assert overview_indices
            for i in overview_indices:
                for link in pdf[i].get_links():
                    assert pdf[link["page"]].get_links()[0]["page"] == i
            for i, text in enumerate(texts):
                if text.splitlines()[0].startswith((summary, conclusion, remarks)):
                    assert not pdf[i].get_links() and not pdf[i].get_images()
    combined = "\n".join(texts)
    assert "FOREIGN" not in combined and notes in combined
    assert [line for line in combined.splitlines() if "Summary-line-" in line] == (summary_lines if visible else [])
    assert [line for line in combined.splitlines() if "Conclusion-line-" in line] == (conclusion_lines if visible else [])
    if visible:
        assert overview_indices[0] > 2
        assert summary in texts[1] and conclusion in texts[-2]
    else:
        assert overview_indices[0] == 1
        assert "Summary-line-" not in combined and "Conclusion-line-" not in combined
    assert remarks in texts[-1]


def test_narrative_page_map_requires_exact_visible_sections_and_part_counts():
    session, dataset, source, _ = _context("pptx")
    session.report_compositions[dataset.dataset_id] = InterpretationReportComposition(
        header_en=ReportHeaderFields(summary="Visible", conclusion="Hidden", remarks="Note"),
        show_summary=True, show_conclusion=False,
    )
    data = _approval(session, source, "pptx", "en", selected=("candidate:0",)).review.data
    card = (PresentationCardPagination("candidate:0", 2),)
    sections = (PresentationNarrativePagination("summary", 2), PresentationNarrativePagination("remarks", 1))
    for invalid in ((), sections[:-1], tuple(reversed(sections)),
                    (replace(sections[0], kind="conclusion"), sections[1]), (replace(sections[0], page_count=True), sections[1])):
        with pytest.raises(ValueError):
            build_presentation_page_map(data, overview_rows_per_page=1, card_paginations=card,
                                        narrative_paginations=invalid)
    page_map = build_presentation_page_map(data, overview_rows_per_page=1, card_paginations=card,
                                           narrative_paginations=sections, page_limit=7)
    assert [page.kind for page in page_map.pages] == ["title", "summary", "summary", "overview", "card", "card", "remarks"]
    assert page_map.navigation[0].overview_index == 3 and page_map.navigation[0].first_card_index == 4
    assert validate_presentation_narrative_pages(page_map.pages, data.document_scope, data.language) == (3, 6)
    with pytest.raises(ValueError):
        build_presentation_page_map(data, overview_rows_per_page=1, card_paginations=card,
                                    narrative_paginations=sections, page_limit=6)
    corrupted = tuple(replace(page, section_part=1) if page.index == 2 else page for page in page_map.pages)
    with pytest.raises(ValueError):
        validate_presentation_narrative_pages(corrupted, data.document_scope, data.language)


@pytest.mark.parametrize("target", tuple(_FORMATS))
def test_changed_visible_narrative_cannot_replace_prior_file(qapp, tmp_path, target):
    session, dataset, source, _ = _context(target)
    composition = InterpretationReportComposition(header_en=ReportHeaderFields(summary="Approved summary"))
    session.report_compositions[dataset.dataset_id] = composition
    approval = _approval(session, source, target, "en", selected=())
    exporter, suffix = _FORMATS[target]
    path = tmp_path / f"prior.{suffix}"
    result = exporter(path, session, source.report, approval, get_active_confirmation=lambda: approval,
                      report_source=source, report_name="Report")
    original = path.read_bytes(), result.passport_path.read_bytes()
    session.report_compositions[dataset.dataset_id] = replace(composition, header_en=ReportHeaderFields(summary="New text"))
    with pytest.raises(ValueError):
        exporter(path, session, source.report, approval, get_active_confirmation=lambda: approval,
                 report_source=source, report_name="Report", overwrite=True)
    assert (path.read_bytes(), result.passport_path.read_bytes()) == original


@pytest.mark.parametrize("target", tuple(_FORMATS))
@pytest.mark.parametrize("show_summary", (True, False))
def test_independent_visibility_and_empty_object_selection(qapp, tmp_path, target, show_summary):
    session, dataset, source, _ = _context(target)
    session.report_compositions[dataset.dataset_id] = InterpretationReportComposition(
        header_en=ReportHeaderFields(summary="Visible-or-hidden summary", conclusion="Visible-or-hidden conclusion",
                                     remarks="   "),
        show_summary=show_summary, show_conclusion=not show_summary,
    )
    approval = _approval(session, source, target, "en", selected=())
    exporter, suffix = _FORMATS[target]
    path = tmp_path / f"empty.{suffix}"
    result = exporter(path, session, source.report, approval, get_active_confirmation=lambda: approval,
                      report_source=source, report_name="Report")
    options = dict(load_report_passport(result.passport_path)["render"]["options"])
    sections = loads(options["reviewed_narratives"])
    assert [s["kind"] for s in sections] == ["summary" if show_summary else "conclusion"]
    assert loads(options["selected_object_ids"]) == []
    if target == "pptx":
        with ZipFile(path) as archive:
            data = [_slide(archive, i) for i in range(1, 4)]
            texts = ["\n".join(t for value in page.values() for t in value[0]) for page in data]
            assert not any(v[1] for page in data for v in page.values())
    else:
        with fitz.open(path) as pdf:
            texts = [page.get_text() for page in pdf]
            assert len(texts) == 3 and not any(page.get_links() for page in pdf)
    assert "No selected objects" in texts[2 if show_summary else 1]
    full = "\n".join(texts)
    assert ("Visible-or-hidden summary" in full) == show_summary
    assert ("Visible-or-hidden conclusion" in full) != show_summary


@pytest.mark.parametrize("target", tuple(_FORMATS))
def test_oversized_narrative_fails_without_replacing_prior_pair(qapp, tmp_path, target):
    session, dataset, source, _ = _context(target)
    exporter, suffix = _FORMATS[target]
    path = tmp_path / f"prior.{suffix}"
    original = _approval(session, source, target, "en", selected=())
    prior = exporter(path, session, source.report, original, get_active_confirmation=lambda: original,
                     report_source=source, report_name="Report")
    before = (path.read_bytes(), prior.passport_path.read_bytes())
    session.report_compositions[dataset.dataset_id] = InterpretationReportComposition(
        header_en=ReportHeaderFields(summary="X" * 200001),
    )
    approval = _approval(session, source, target, "en", selected=())
    with pytest.raises(ValueError, match="character limit"):
        exporter(path, session, source.report, approval, get_active_confirmation=lambda: approval,
                 report_source=source, report_name="Report", overwrite=True)
    assert (path.read_bytes(), prior.passport_path.read_bytes()) == before
