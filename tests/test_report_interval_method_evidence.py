"""Removing repeated report tables must not discard calculated method evidence."""
from html import escape
import zipfile
from xml.etree import ElementTree as ET

import numpy as np
import pytest

from geoworkbench.data.hydrocarbon_interpretation_export import (
    export_hydrocarbon_interpretation_docx,
)
from geoworkbench.data.hydrocarbon_interpretation_export_docx_polished import (
    export_polished_hydrocarbon_interpretation_docx,
)
from geoworkbench.printing.hydrocarbon_interpretation_chart_front import (
    hydrocarbon_interpretation_html_with_front_chart,
)
from geoworkbench.printing.hydrocarbon_report_i18n import hydrocarbon_report_labels
from geoworkbench.project.interpretation_calculation_controller import (
    InterpretationCalculationController,
)
from geoworkbench.services.opus_interpretation import build_opus_interpretation_report
from geoworkbench.services.localization import AppLanguage
from test_opus_screening import _opus_session

NS = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
W = "{" + NS["w"] + "}"


@pytest.mark.parametrize("language", list(AppLanguage))
def test_calculated_opus_evidence_present_once_with_single_interval_detail(
    qapp, tmp_path, language,
):
    session = _opus_session("ppm", 10_000.)
    dataset = session.current_dataset
    assert dataset is not None
    InterpretationCalculationController(session).calculate_opus_curves()
    report = build_opus_interpretation_report(session)
    assert len(report.candidates) == 1
    candidate = report.candidates[0]
    means = next(item for item in candidate.evidence if item.startswith("OPUS interval means:"))
    medians = next(item for item in candidate.evidence if item.startswith("OPUS interval medians"))
    before = {key: curve.values.copy() for key, curve in dataset.curves.items()}
    before_report = repr(report)
    html = hydrocarbon_interpretation_html_with_front_chart(report, dataset, language)
    body_html = html.split("<body>", 1)[1]
    counts = (body_html.count(escape(means)), body_html.count(escape(medians)))
    assert counts == (1, 1)
    assert html.count("class='candidate-detail-heading'") == 1
    labels = hydrocarbon_report_labels(language)
    for index, exporter in enumerate((export_hydrocarbon_interpretation_docx,
                                    export_polished_hydrocarbon_interpretation_docx)):
        destination = tmp_path / f"evidence-{index}.docx"
        exporter(report, destination, dataset=dataset, language=language)
        with zipfile.ZipFile(destination) as package:
            root = ET.fromstring(package.read("word/document.xml"))
        body = root.find("w:body", NS)
        assert body is not None
        paragraphs = [("".join(p.itertext()), p) for p in body.findall("w:p", NS)]
        assert [text for text, _ in paragraphs].count(means) == 1
        assert [text for text, _ in paragraphs].count(medians) == 1
        assert not any(text == labels.prospective_heading for text, _ in paragraphs)
        titles = [p for _, p in paragraphs if
                  (style := p.find("w:pPr/w:pStyle", NS)) is not None
                  and style.get(W + "val") == "Title"]
        assert len(titles) == 1
        assert titles[0].find("w:pPr/w:keepNext", NS) is not None
        assert titles[0].find("w:pPr/w:keepLines", NS) is not None
    assert repr(report) == before_report
    for key, values in before.items():
        np.testing.assert_array_equal(dataset.curves[key].values, values)
