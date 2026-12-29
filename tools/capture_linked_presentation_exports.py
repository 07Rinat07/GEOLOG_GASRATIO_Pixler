"""Generate and independently verify synthetic linked presentations for Windows review.

This does not launch Microsoft Office or claim animation/Acrobat acceptance.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
from json import dumps, loads
from pathlib import Path
from zipfile import ZipFile

from defusedxml import ElementTree
import pymupdf as fitz
from PySide6.QtWidgets import QApplication

from geoworkbench.domain.depth_interval import DepthInterval
from geoworkbench.domain.report_annotations import ReportAnnotationAnchor, ReportAnnotationKind, ReportAnnotationRecord, report_annotation_scope_id
from geoworkbench.domain.report_composition import InterpretationReportComposition, ReportHeaderFields, ReportTrackVisibility
from geoworkbench.printing.interpretation_presentation_pdf_static_pages import export_static_presentation_pdf
from geoworkbench.printing.interpretation_presentation_pptx_static_slides import export_static_presentation_pptx
from geoworkbench.project.interpretation_controller import InterpretationController
from geoworkbench.services.interpretation_presentation_annotation_handoff import PresentationTarget
from geoworkbench.services.interpretation_presentation_candidate_source import build_presentation_candidate_report
from geoworkbench.services.interpretation_presentation_content import PresentationPointRequest, confirm_presentation_content, prepare_presentation_content_review
from geoworkbench.services.interpretation_presentation_legacy_alignment import confirm_presentation_legacy_alignment, prepare_presentation_legacy_alignment
from geoworkbench.services.localization import AppLanguage
from geoworkbench.services.report_passport import load_report_passport, verify_report_output_artifacts
from tools.capture_interpretation_report import _session

_P = "http://schemas.openxmlformats.org/presentationml/2006/main"
_A = "http://schemas.openxmlformats.org/drawingml/2006/main"
_R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_RELS = "http://schemas.openxmlformats.org/package/2006/relationships"
_SELECTED = ("candidate:0", "manual:0", "annotation:synthetic-point")
_LABELS = {
    AppLanguage.RU: ("Синтетическая презентация", "Резюме проверки", "Заключение проверки", "Отметка проверки", "К обзору"),
    AppLanguage.KK: ("Синтетикалық презентация", "Тексеру түйіні", "Тексеру қорытындысы", "Тексеру белгісі", "Шолуға"),
    AppLanguage.EN: ("Synthetic presentation", "Review summary", "Review conclusion", "Review point", "Back to overview"),
}


def _verify_pptx(path: Path, language: AppLanguage) -> dict[str, object]:
    """Independently parse final relationships and visible native text."""
    title, summary, conclusion, point, back_label = _LABELS[language]
    rows: dict[str, tuple[int, int]] = {}
    returns: dict[int, int] = {}
    texts: dict[int, str] = {}
    with ZipFile(path) as archive:
        assert archive.testzip() is None
        root = ElementTree.fromstring(archive.read("ppt/presentation.xml"))
        size = root.find(f"{{{_P}}}sldSz")
        assert size is not None and (size.attrib["cx"], size.attrib["cy"]) == ("12192000", "6858000")
        listing = root.find(f"{{{_P}}}sldIdLst")
        assert listing is not None
        count = len(listing)
        for number in range(1, count + 1):
            root = ElementTree.fromstring(archive.read(f"ppt/slides/slide{number}.xml"))
            assert root.find(f"{{{_P}}}timing") is None
            rels = ElementTree.fromstring(archive.read(f"ppt/slides/_rels/slide{number}.xml.rels"))
            target_by_id = {r.attrib["Id"]: r.attrib["Target"] for r in rels.findall(f"{{{_RELS}}}Relationship")}
            texts[number] = "\n".join(node.text or "" for node in root.iter(f"{{{_A}}}t"))
            for node in root.findall(f".//{{{_P}}}sp"):
                props = node.find(f"{{{_P}}}nvSpPr/{{{_P}}}cNvPr")
                assert props is not None
                name = props.attrib["name"]
                click = props.find(f"{{{_A}}}hlinkClick")
                if name.startswith("row:") or name == "return":
                    assert click is not None
                    target = int(target_by_id[click.attrib[f"{{{_R}}}id"]].removeprefix("slide").removesuffix(".xml"))
                    assert 1 <= target <= count
                    if name == "return":
                        assert number not in returns and back_label in texts[number]
                        returns[number] = target
                    else:
                        key = name.removeprefix("row:")
                        assert key not in rows
                        rows[key] = number, target
        assert tuple(rows) == _SELECTED
        assert title in texts[1]
        assert any(summary in text for text in texts.values())
        assert any(conclusion in text for text in texts.values())
        assert any(point in text for text in texts.values())
        assert any("C1: 80.0 %" in text for text in texts.values())
        for i, (overview, target) in enumerate(rows.values()):
            # Every continued card returns to the same original overview.
            next_target = list(rows.values())[i + 1][1] if i + 1 < len(rows) else max(returns) + 1
            assert all(returns.get(n) == overview for n in range(target, next_target))
        assert len(returns) > len(rows), "Long card did not paginate"
    return {"pages": count, "rows": {key: list(value) for key, value in rows.items()},
            "return_links": len(returns)}


def _verify_pdf(path: Path, language: AppLanguage) -> dict[str, object]:
    title, summary, conclusion, point, back_label = _LABELS[language]
    forward: list[tuple[int, int]] = []
    markers: list[tuple[int, int]] = []
    returns: dict[int, int] = {}
    with fitz.open(path) as doc:
        assert all(tuple(page.rect) == (0, 0, 960, 540) for page in doc)
        texts = [page.get_text(flags=fitz.TEXTFLAGS_TEXT & ~fitz.TEXT_PRESERVE_LIGATURES) for page in doc]
        assert title in texts[0]
        assert all(any(marker in text for text in texts) for marker in (summary, conclusion, point, "C1: 80.0 %"))
        for i, page in enumerate(doc):
            for link in page.get_links():
                assert link["kind"] == fitz.LINK_GOTO
                if link["page"] > i:
                    pair = (i + 1, link["page"] + 1)
                    if link["from"].x1 < 520:
                        assert page.get_textbox(link["from"]).strip() == str(pair[1])
                        markers.append(pair)
                    else:
                        forward.append(pair)
                else:
                    assert i + 1 not in returns and back_label in texts[i]
                    returns[i + 1] = link["page"] + 1
        assert len(forward) == len(_SELECTED)
        assert sorted(markers) == sorted(forward)
        forward.sort()
        for idx, (overview, card) in enumerate(forward):
            next_card = forward[idx + 1][1] if idx + 1 < len(forward) else max(returns) + 1
            assert all(returns.get(n) == overview for n in range(card, next_card))
        assert len(returns) > len(forward)
        return {"pages": len(doc), "rows": {key: list(pair) for key, pair in zip(_SELECTED, forward, strict=True)},
                "return_links": len(returns)}


def create_linked_presentation_acceptance_bundle(output_dir: Path) -> dict[str, object]:
    """Six actual linked exports plus passports, independently inspected."""
    output_dir.mkdir(parents=True, exist_ok=True)
    entries: list[dict[str, object]] = []
    for language in AppLanguage:
        session = _session()
        dataset, well = session.current_dataset, session.current_well
        assert dataset is not None and well is not None
        source = build_presentation_candidate_report(session, threshold=3., depth_interval=DepthInterval(1010., 1090.))
        candidate, = source.report.candidates
        title, summary, conclusion, point, _ = _LABELS[language]
        controller = InterpretationController(session)
        controller.add_interpretation("Synthetic acceptance")
        controller.add_interval(candidate.top_depth - .25, candidate.bottom_depth + .25,
                                "synthetic", "Overlap", comment="\n".join(f"Note {i:03d}" for i in range(55)))
        depth = float(dataset.depth[int(abs(dataset.depth - 1045.).argmin())])
        scope_id = report_annotation_scope_id(well.well_id, dataset.dataset_id, "acceptance-presentation")
        mark = ReportAnnotationRecord(
            "synthetic-point", scope_id, ReportAnnotationKind.CALLOUT, ReportAnnotationAnchor.DEPTH,
            depth=depth, text=point,
        )
        header = ReportHeaderFields(
            report_title=title, summary=summary, conclusion=conclusion,
            well_name="Synthetic well", prepared_by="Acceptance fixture",
        )
        session.report_compositions[dataset.dataset_id] = InterpretationReportComposition(
            composition_id="acceptance-presentation", annotations=(mark,),
            cuttings=ReportTrackVisibility.HIDE, lba=ReportTrackVisibility.HIDE,
            header_ru=header if language is AppLanguage.RU else None,
            header_kk=header if language is AppLanguage.KK else None,
            header_en=header if language is AppLanguage.EN else None,
        )
        source = build_presentation_candidate_report(session, threshold=3., depth_interval=DepthInterval(1010., 1090.))
        folder = output_dir / language.value
        folder.mkdir(parents=True, exist_ok=True)
        targets: tuple[PresentationTarget, ...] = ("pptx", "interactive_pdf")
        for target in targets:
            suffix = "pptx" if target == "pptx" else "pdf"
            exporter = export_static_presentation_pptx if target == "pptx" else export_static_presentation_pdf
            verify = _verify_pptx if target == "pptx" else _verify_pdf
            review = prepare_presentation_content_review(
                session, source.report, target=target, depth_range=DepthInterval(1010., 1090.),
                language=language.value, interval_ids=_SELECTED[:2], annotation_ids=(mark.annotation_id,),
                point_requests=(PresentationPointRequest(mark.annotation_id, ("C1",)),), candidate_report=source,
            )
            approval = confirm_presentation_content(session, source.report, review)
            alignment_review = prepare_presentation_legacy_alignment(
                session, source.report, approval, active_content=approval, target=approval.review.data.target,
            )
            alignment = confirm_presentation_legacy_alignment(
                session, source.report, alignment_review, active_content=approval, target=approval.review.data.target,
                accepted_object_ids=tuple(row.object_id for row in alignment_review.data.rows),
            )
            path = folder / f"linked-presentation.{suffix}"
            result = exporter(
                path, session, source.report, approval, get_active_confirmation=lambda: approval,
                report_source=source, report_name=title, legacy_alignment=alignment,
                get_active_legacy_alignment=lambda: alignment, overwrite=True,
            )
            passport = load_report_passport(result.passport_path)
            verify_report_output_artifacts(passport, folder)
            expected_media_type = (
                "application/vnd.openxmlformats-officedocument.presentationml.presentation"
                if suffix == "pptx" else "application/pdf"
            )
            assert passport["artifacts"][0]["media_type"] == expected_media_type
            options = dict(passport["render"]["options"])
            assert loads(options["selected_object_ids"]) == list(_SELECTED)
            assert passport["language"] == language.value
            nav = verify(path, language)
            entries.append({
                "language": language.value, "mode": "link-navigation", "format": suffix,
                "file": path.relative_to(output_dir).as_posix(),
                "sha256": sha256(path.read_bytes()).hexdigest(),
                "passport": result.passport_path.relative_to(output_dir).as_posix(),
                "passport_sha256": sha256(result.passport_path.read_bytes()).hexdigest(),
                **nav,
            })
    manifest: dict[str, object] = {
        "schema": 1, "source": "synthetic only; no real well/customer data",
        "status": "generated_and_structurally_validated",
        "powerpoint_2016_slideshow": "not_performed_by_ci",
        "acrobat_reader_desktop": "not_performed_by_ci",
        "animation": "not_included", "files": entries,
    }
    (output_dir / "manifest.json").write_text(dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (output_dir / "MANUAL_ACCEPTANCE.txt").write_text(
        "Ручная приёмка ссылочного режима Windows (синтетические данные).\n"
        "1. Откройте linked-presentation.pptx в PowerPoint 2016 без восстановления файла.\n"
        "2. В режиме показа щёлкните каждую строку обзора: переход к её карточке,\n"
        "   включая два перекрывающихся интервала и точку. Проверьте «К обзору»\n"
        "   на всех продолжениях, затем повторно выберите первый объект.\n"
        "3. Проверьте читаемость заголовков, графика, текста и чисел; отредактируйте\n"
        "   текст и выделение в КОПИИ, сохраните и откройте её повторно.\n"
        "   В PDF нажмите каждый номер у края планшета и сравните с переходом из строки обзора.\n"
        "4. Повторите навигацию PDF в Acrobat Reader/Edge/Chrome и мобильном viewer;\n"
        "   проверьте листание и печать статических страниц. Зафиксируйте версии.\n"
        "5. Повторите для ru, kk, en. manifest.json содержит фактические номера страниц\n"
        "   и SHA-256, не подтверждение работы Microsoft Office или Acrobat.\n"
        "   Анимация и OCG не входят в этот ссылочный комплект.\n",
        encoding="utf-8",
    )
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", required=True, type=Path)
    args = parser.parse_args()
    app = QApplication.instance() or QApplication([])
    manifest = create_linked_presentation_acceptance_bundle(args.output_dir)
    print(f"Validated linked presentations: {args.output_dir}; manual viewers NOT tested")
    assert app is not None and manifest["status"] == "generated_and_structurally_validated"


if __name__ == "__main__":
    main()
