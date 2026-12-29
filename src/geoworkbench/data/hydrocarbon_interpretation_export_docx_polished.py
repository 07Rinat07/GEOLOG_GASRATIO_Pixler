from __future__ import annotations

from functools import partial
from typing import Literal
from typing import Callable
import os
from pathlib import Path
import tempfile
import zipfile
from xml.etree import ElementTree as ET

from defusedxml.ElementTree import fromstring

from geoworkbench.services.parameter_labels import localized_curve_reference
from geoworkbench.data.hydrocarbon_interpretation_export import (
    export_hydrocarbon_interpretation_docx,
    _PORTRAIT_TABLE_WIDTH_TWIPS,
    _resize_docx_tables,
    _verified_word_gis_selection,
)
from geoworkbench.domain.models import Dataset
from geoworkbench.printing.hydrocarbon_interpretation_report_identity import (
    InterpretationReportIdentity,
    report_optional_section_labels,
)
from geoworkbench.printing.hydrocarbon_report_i18n import hydrocarbon_report_labels
from geoworkbench.printing.report_visual_system import modern_oilfield_report_profile
from geoworkbench.printing.report_document_control_docx import report_document_control_docx_footer
from geoworkbench.printing.docx_xml_characters import docx_word_text_parts
from geoworkbench.printing.report_document_control import report_document_control, resolved_report_identity
from geoworkbench.services.hydrocarbon_interpretation import (
    HydrocarbonInterpretationReport,
)
from geoworkbench.services.localization import AppLanguage
from geoworkbench.services.interpretation_geology_interval_evidence import GasGeologyIntervalEvidence
from geoworkbench.project.session import ProjectSession
from geoworkbench.services.interpretation_geology_field_handoff import (
    ConfirmedGeologyFieldSelection,
    verified_geology_field_html_handoff,
)
from geoworkbench.services.interpretation_geology_evidence_export import verified_report_geology_evidence
from geoworkbench.services.interpretation_gis_evidence_handoff import ConfirmedGisGeologySelection
from geoworkbench.services.interpretation_method_comparison import MethodComparisonInterval


_W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_XML_NS = "http://www.w3.org/XML/1998/namespace"
ET.register_namespace("w", _W_NS)


def export_polished_hydrocarbon_interpretation_docx(
    report: HydrocarbonInterpretationReport,
    target: str | Path,
    *,
    dataset: Dataset | None = None,
    identity: InterpretationReportIdentity | None = None,
    language: AppLanguage = AppLanguage.RU,
    orientation: Literal["landscape", "portrait"] = "portrait",
    overwrite: bool = False,
    method_comparisons: tuple[MethodComparisonInterval, ...] = (),
    geology_evidence: tuple[GasGeologyIntervalEvidence, ...] = (),
    session: ProjectSession | None = None,
    geology_field_selection: ConfirmedGeologyFieldSelection | None = None,
    geology_source_key: tuple[object, ...] | None = None,
    gis_selection: ConfirmedGisGeologySelection | None = None,
    gis_source_key: tuple[object, ...] | None = None,
    current_gis_report: Callable[[], HydrocarbonInterpretationReport] | None = None,
) -> Path:
    """Export Word with its existing cover and optional preverified comparison."""

    if orientation not in ("landscape", "portrait"):
        raise ValueError("Word page orientation must be landscape or portrait")
    if geology_field_selection is not None:
        if session is None or geology_source_key is None:
            raise ValueError("Word selected fields require a live session and source key")
        confirmed, _fields = verified_geology_field_html_handoff(
            session, report, geology_field_selection, source_key=geology_source_key,
        )
        if geology_evidence and geology_evidence != confirmed:
            raise ValueError("Word fields and observations use different selections")
        geology_evidence = confirmed
    elif geology_source_key is not None:
        raise ValueError("Word source key requires confirmed measured fields")
    gis_evidence = _verified_word_gis_selection(
        session, report, gis_selection, gis_source_key, current_gis_report,
    )
    if gis_evidence is not None:
        if geology_field_selection is not None:
            raise ValueError("Word combined GIS evidence requires its own geology selection")
        if geology_evidence and geology_evidence != (gis_evidence.geology,):
            raise ValueError("Word GIS and geology observations use different selections")
        geology_evidence = (gis_evidence.geology,)
    verified_report_geology_evidence(report, geology_evidence)
    destination = Path(target)
    if destination.suffix.casefold() != ".docx":
        destination = destination.with_suffix(".docx")
    if destination.exists() and not overwrite:
        raise FileExistsError(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)

    details = resolved_report_identity(report, identity, language)
    source = _temporary_docx(destination, "source")
    rewritten = _temporary_docx(destination, "rewritten")
    try:
        export_writer: Callable[..., Path] = (
            partial(export_hydrocarbon_interpretation_docx, method_comparisons=method_comparisons)
            if method_comparisons else export_hydrocarbon_interpretation_docx
        )
        if geology_evidence:
            export_writer = partial(export_writer, geology_evidence=geology_evidence)
        if geology_field_selection is not None:
            export_writer = partial(
                export_writer, session=session,
                geology_field_selection=geology_field_selection,
                geology_source_key=geology_source_key,
            )
        if gis_evidence is not None:
            export_writer = partial(
                export_writer, session=session, gis_selection=gis_selection,
                gis_source_key=gis_source_key, current_gis_report=current_gis_report,
            )
        export_writer(
            report,
            source,
            dataset=dataset,
            language=language,
            overwrite=True,
            orientation=orientation,
        )
        _rewrite_cover(source, rewritten, report, details, language, orientation=orientation)
        if geology_field_selection is not None:
            if session is None or geology_source_key is None:
                raise ValueError("Word selected fields require a live session and source key")
            current, _fields = verified_geology_field_html_handoff(
                session, report, geology_field_selection, source_key=geology_source_key,
            )
            if current != geology_evidence:
                raise ValueError("Word field source changed during cover rewrite")
        if gis_evidence is not None and _verified_word_gis_selection(
            session, report, gis_selection, gis_source_key, current_gis_report,
        ) != gis_evidence:
            raise ValueError("Word combined GIS evidence changed during export")
        os.replace(rewritten, destination)
    finally:
        source.unlink(missing_ok=True)
        rewritten.unlink(missing_ok=True)
    return destination


def _temporary_docx(destination: Path, label: str) -> Path:
    descriptor, name = tempfile.mkstemp(
        prefix=f".{destination.stem}-{label}-",
        suffix=".docx",
        dir=destination.parent,
    )
    os.close(descriptor)
    return Path(name)


def _rewrite_cover(
    source: Path,
    target: Path,
    report: HydrocarbonInterpretationReport,
    identity: InterpretationReportIdentity,
    language: AppLanguage,
    *, orientation: Literal["landscape", "portrait"] = "landscape",
) -> None:
    with (
        zipfile.ZipFile(source, "r") as input_package,
        zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as output_package,
    ):
        for item in input_package.infolist():
            data = input_package.read(item.filename)
            if item.filename == "word/document.xml":
                data = _document_with_polished_cover(
                    data,
                    report,
                    identity,
                    language,
                    orientation=orientation,
                )
            elif item.filename == "word/footer.xml":
                data = (report_document_control_docx_footer(report_document_control(identity, language), language,
                     width_twips=_PORTRAIT_TABLE_WIDTH_TWIPS) if orientation == "portrait"
                     else report_document_control_docx_footer(report_document_control(identity, language), language))
            output_package.writestr(item, data)


def _document_with_polished_cover(
    xml: bytes,
    report: HydrocarbonInterpretationReport,
    identity: InterpretationReportIdentity,
    language: AppLanguage,
    *, orientation: Literal["landscape", "portrait"] = "landscape",
) -> bytes:
    root = fromstring(xml)
    body = root.find(_q("body"))
    if body is None:
        raise RuntimeError("Word-отчёт не содержит основного раздела документа")

    children = list(body)
    first_heading = next(
        (
            index
            for index, child in enumerate(children)
            if child.tag == _q("p") and _paragraph_style(child) == "Heading1"
        ),
        None,
    )
    if first_heading is None:
        raise RuntimeError("Не удалось отделить титульный лист Word от отчёта")

    for child in children[:first_heading]:
        body.remove(child)

    cover = _cover_elements(report, identity, language, orientation=orientation)
    for index, element in enumerate(cover):
        body.insert(index, element)

    summary_label, conclusion_label = report_optional_section_labels(language)
    summary = _narrative_elements(summary_label, identity.summary)
    for offset, element in enumerate(summary):
        body.insert(len(cover) + offset, element)

    conclusion = _narrative_elements(conclusion_label, identity.conclusion)
    if conclusion:
        body_children = list(body)
        section_index = next(
            (
                index
                for index, child in enumerate(body_children)
                if child.tag == _q("sectPr")
            ),
            len(body_children),
        )
        for offset, element in enumerate(conclusion):
            body.insert(section_index + offset, element)

    result = ET.tostring(root, encoding="utf-8", xml_declaration=True)
    return (_resize_docx_tables(result, _PORTRAIT_TABLE_WIDTH_TWIPS)
            if orientation == "portrait" else result)


def _paragraph_style(paragraph: ET.Element) -> str:
    style = paragraph.find(f"{_q('pPr')}/{_q('pStyle')}")
    return "" if style is None else style.get(_q("val"), "")


def _cover_elements(
    report: HydrocarbonInterpretationReport,
    identity: InterpretationReportIdentity,
    language: AppLanguage,
    *, orientation: Literal["landscape", "portrait"] = "landscape",
) -> tuple[ET.Element, ...]:
    visual = modern_oilfield_report_profile()
    details = identity.cleaned()
    document_control = report_document_control(details, language)
    labels = hydrocarbon_report_labels(language)
    signature_label = {
        AppLanguage.RU: "Подпись / дата",
        AppLanguage.KK: "Қолы / күні",
        AppLanguage.EN: "Signature / date",
    }[language]
    elements: list[ET.Element] = [
        _paragraph(
            visual.brand_wordmark,
            alignment="center",
            after=220,
            size=_half_points(visual.typography.section_pt),
            bold=True,
            color=_word_color(visual.palette.accent),
        ),
        _control_table(document_control.control),
        _paragraph(
            details.report_title
            or (
                labels.title_opus
                if report.report_profile == "opus"
                else labels.title_standard
            ),
            alignment="center",
            before=180,
            after=100,
            size=_half_points(visual.typography.title_pt),
            bold=True,
            color=_word_color(visual.palette.text),
            keep_next=True,
            style="Title",
        ),
        _paragraph(
            details.report_subtitle,
            alignment="center",
            after=180,
            size=_half_points(visual.typography.subtitle_pt),
            color=_word_color(visual.palette.text_muted),
        ),
        _details_table(
            document_control.context + (
                (labels.primary_gas_curve, localized_curve_reference(report.primary_mnemonic, language=language) if report.primary_mnemonic else "—"),
            )
        ),
        _paragraph("", before=80, after=80, size=4),
        _approval_table(
            document_control.approvals,
            signature_label=signature_label,
        ),
    ]
    notes = (
        details.confidentiality,
        details.remarks,
        labels.cover_note,
    )
    elements.extend(
        _paragraph(
            note,
            alignment="center",
            before=80,
            after=30,
            size=_half_points(visual.typography.body_pt),
            color=_word_color(visual.palette.text_muted),
        )
        for note in notes
        if note.strip()
    )
    elements.append(_word_section_break(orientation))
    return tuple(elements)


def _narrative_elements(
    label: str,
    value: str,
) -> tuple[ET.Element, ...]:
    text = value.strip()
    if not text:
        return ()
    visual = modern_oilfield_report_profile()
    return (
        _paragraph(
            label,
            before=260,
            after=100,
            size=_half_points(visual.typography.section_pt),
            bold=True,
            color=_word_color(visual.palette.text),
            keep_next=True,
        ),
        _paragraph(
            text,
            after=220,
            size=_half_points(visual.typography.body_pt),
            color=_word_color(visual.palette.text_secondary),
        ),
    )


def _paragraph(
    text: str,
    *,
    alignment: str = "left",
    before: int = 0,
    after: int = 0,
    size: int | None = None,
    bold: bool = False,
    color: str | None = None,
    keep_next: bool = False,
    style: str | None = None,
) -> ET.Element:
    visual = modern_oilfield_report_profile()
    resolved_size = _half_points(visual.typography.body_pt) if size is None else size
    resolved_color = _word_color(visual.palette.text) if color is None else color

    paragraph = ET.Element(_q("p"))
    properties = ET.SubElement(paragraph, _q("pPr"))
    if style is not None:
        ET.SubElement(properties, _q("pStyle"), {_q("val"): style})
    if keep_next or style in {"Title", "Heading1"}:
        ET.SubElement(properties, _q("keepNext"))
    if style in {"Title", "Heading1"}:
        ET.SubElement(properties, _q("keepLines"))
    ET.SubElement(properties, _q("jc"), {_q("val"): alignment})
    ET.SubElement(
        properties,
        _q("spacing"),
        {_q("before"): str(before), _q("after"): str(after)},
    )
    run = ET.SubElement(paragraph, _q("r"))
    run_properties = ET.SubElement(run, _q("rPr"))
    ET.SubElement(
        run_properties,
        _q("rFonts"),
        {
            _q("ascii"): "Arial",
            _q("hAnsi"): "Arial",
            _q("eastAsia"): "Arial",
        },
    )
    if bold:
        ET.SubElement(run_properties, _q("b"))
    ET.SubElement(run_properties, _q("color"), {_q("val"): resolved_color})
    ET.SubElement(run_properties, _q("sz"), {_q("val"): str(resolved_size)})
    for kind, fragment in docx_word_text_parts(text):
        if kind == "text":
            text_node = ET.SubElement(run, _q("t"))
            text_node.set(f"{{{_XML_NS}}}space", "preserve")
            text_node.text = fragment
        else:
            ET.SubElement(run, _q("br" if kind == "break" else "tab"))
    return paragraph


def _control_table(items: tuple[tuple[str, str], ...]) -> ET.Element:
    if not items:
        raise ValueError("Таблица реквизитов Word не может быть пустой")
    total_width = 15_000
    base_width, remainder = divmod(total_width, len(items))
    widths = tuple(
        base_width + (1 if index < remainder else 0)
        for index in range(len(items))
    )
    return _table(
        (
            tuple(label for label, _ in items),
            tuple(_value(value) for _, value in items),
        ),
        widths,
        shaded_rows=frozenset({0}),
        centered=True,
    )


def _details_table(items: tuple[tuple[str, str], ...]) -> ET.Element:
    rows = []
    for offset in range(0, len(items), 2):
        pair = items[offset:offset + 2]
        cells = tuple(value for label, value in pair for value in (label, _value(value)))
        rows.append(cells + ("", "") if len(pair) == 1 else cells)
    return _table(
        tuple(rows),
        (2_200, 5_300, 2_200, 5_300),
        shaded_columns=frozenset({0, 2}),
    )


def _approval_table(
    items: tuple[tuple[str, str], ...],
    *,
    signature_label: str,
) -> ET.Element:
    return _table(
        (
            tuple(label for label, _ in items),
            tuple(_value(value) for _, value in items),
            tuple(f"{signature_label} ____________________" for _ in items),
        ),
        tuple(5_000 for _ in items),
        shaded_rows=frozenset({0}),
        centered=True,
    )


def _table(
    rows: tuple[tuple[str, ...], ...],
    widths: tuple[int, ...],
    *,
    shaded_rows: frozenset[int] = frozenset(),
    shaded_columns: frozenset[int] = frozenset(),
    centered: bool = False,
) -> ET.Element:
    if not rows or any(len(row) != len(widths) for row in rows):
        raise ValueError("Геометрия титульной таблицы Word не соответствует колонкам")

    visual = modern_oilfield_report_profile()
    border_strong = _word_color(visual.palette.border_strong)
    border = _word_color(visual.palette.border)
    table_header = _word_color(visual.palette.table_header)

    table = ET.Element(_q("tbl"))
    properties = ET.SubElement(table, _q("tblPr"))
    ET.SubElement(
        properties,
        _q("tblW"),
        {_q("w"): str(sum(widths)), _q("type"): "dxa"},
    )
    ET.SubElement(properties, _q("jc"), {_q("val"): "center"})
    ET.SubElement(properties, _q("tblLayout"), {_q("type"): "fixed"})
    margins = ET.SubElement(properties, _q("tblCellMar"))
    for side, width in (("top", 90), ("left", 100), ("bottom", 90), ("right", 100)):
        ET.SubElement(
            margins,
            _q(side),
            {_q("w"): str(width), _q("type"): "dxa"},
        )
    borders = ET.SubElement(properties, _q("tblBorders"))
    for name, size, color in (
        ("top", 8, border_strong),
        ("left", 8, border_strong),
        ("bottom", 8, border_strong),
        ("right", 8, border_strong),
        ("insideH", 5, border),
        ("insideV", 5, border),
    ):
        ET.SubElement(
            borders,
            _q(name),
            {_q("val"): "single", _q("sz"): str(size), _q("color"): color},
        )
    grid = ET.SubElement(table, _q("tblGrid"))
    for width in widths:
        ET.SubElement(grid, _q("gridCol"), {_q("w"): str(width)})

    for row_index, values in enumerate(rows):
        row = ET.SubElement(table, _q("tr"))
        row_properties = ET.SubElement(row, _q("trPr"))
        ET.SubElement(row_properties, _q("cantSplit"))
        for column_index, (value, width) in enumerate(zip(values, widths, strict=True)):
            shaded = row_index in shaded_rows or column_index in shaded_columns
            cell = ET.SubElement(row, _q("tc"))
            cell_properties = ET.SubElement(cell, _q("tcPr"))
            ET.SubElement(
                cell_properties,
                _q("tcW"),
                {_q("w"): str(width), _q("type"): "dxa"},
            )
            ET.SubElement(cell_properties, _q("vAlign"), {_q("val"): "center"})
            if shaded:
                ET.SubElement(
                    cell_properties,
                    _q("shd"),
                    {_q("val"): "clear", _q("fill"): table_header},
                )
            cell.append(
                _paragraph(
                    value,
                    alignment="center" if centered else "left",
                    before=70,
                    after=70,
                    size=_half_points(visual.typography.table_pt),
                    bold=shaded,
                    color=_word_color(visual.palette.text),
                )
            )
    return table


def _half_points(value: float) -> int:
    return max(1, round(float(value) * 2.0))


def _word_color(value: str) -> str:
    return value.lstrip("#").upper()


def _word_section_break(orientation: Literal["landscape", "portrait"]) -> ET.Element:
    paragraph = ET.Element(_q("p"))
    properties = ET.SubElement(paragraph, _q("pPr"))
    section = ET.SubElement(properties, _q("sectPr"))
    ET.SubElement(section, _q("footerReference"), {_q("type"): "default",
        "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id": "rIdFooter"})
    ET.SubElement(section, _q("type"), {_q("val"): "nextPage"})
    ET.SubElement(
        section,
        _q("pgSz"),
        {_q("w"): "11906" if orientation == "portrait" else "16838",
         _q("h"): "16838" if orientation == "portrait" else "11906",
         _q("orient"): orientation},
    )
    ET.SubElement(
        section,
        _q("pgMar"),
        {
            _q("top"): "850",
            _q("right"): "850",
            _q("bottom"): "1050",
            _q("left"): "850",
            _q("header"): "708",
            _q("footer"): "720",
            _q("gutter"): "0",
        },
    )
    return paragraph


def _value(text: str) -> str:
    return text.strip() or "—"


def _q(tag: str) -> str:
    return f"{{{_W_NS}}}{tag}"


__all__ = ["export_polished_hydrocarbon_interpretation_docx"]
