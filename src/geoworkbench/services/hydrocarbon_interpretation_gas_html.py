from __future__ import annotations

from html import escape
from dataclasses import replace

from geoworkbench.domain.models import Dataset
from geoworkbench.services.hydrocarbon_interpretation import (
    HydrocarbonInterpretationReport,
    fluid_hypothesis_basis,
)
from geoworkbench.services.interval_gas_statistics import (
    IntervalGasStatisticsIndex,
    enhanced_fluid_hypothesis_basis, interval_measurement_rows,
)
from geoworkbench.services.localization import AppLanguage


def inject_interval_gas_statistics_html(
    html: str,
    report: HydrocarbonInterpretationReport,
    dataset: Dataset,
    language: AppLanguage = AppLanguage.RU,
) -> str:
    """Add interval min/mean/max gas statistics to the standard report HTML."""

    if dataset.dataset_id != report.dataset_id or not report.candidates:
        return html
    enriched = html
    readings = IntervalGasStatisticsIndex(dataset)
    for index, candidate in enumerate(report.candidates):
        statistics = readings.build(candidate.top_depth, candidate.bottom_depth,
                                    primary_mnemonic=candidate.primary_mnemonic)
        context = enhanced_fluid_hypothesis_basis(
            "", candidate,
            replace(statistics, components=()), language,
        )
        headers, rows = interval_measurement_rows(statistics, language)

        widths = (48, 20, 32) if len(headers) == 3 else (36, 16, 16, 16, 16)
        columns = "".join(f'<col style="width:{w}%">' for w in widths)
        headings = "".join(f"<th>{escape(title)}</th>" for title in headers)
        lines = []
        for row_index, row in enumerate(rows):
            shade = "#f2f6fa" if row_index % 2 else "#ffffff"
            cells = []
            for column, value in enumerate(row):
                align = "left" if not column else "center" if column == 1 else "right"
                cells.append(f'<td style="background:{shade};text-align:{align}">{escape(value)}</td>')
            lines.append("<tr>" + "".join(cells) + "</tr>")
        table = (
            f'<table class="interval-measurements"><colgroup>{columns}</colgroup>'
            f'<thead><tr>{headings}</tr></thead><tbody>{"".join(lines)}</tbody></table>'
        )
        if not rows:
            table = ""
        # Use the interval index, since adjacent intervals may have identical prose.
        start = enriched.find(f"<p class='interval-basis-{index}'>")
        if start >= 0 and (end := enriched.find("</p>", start)) >= 0:
            basis = escape(fluid_hypothesis_basis(candidate, language))
            description = f"{escape(context)}<br>{basis}" if context else basis
            enriched = enriched[:start] + f"<p>{description}</p>" + table + enriched[end + 4:]
    return enriched


__all__ = ["inject_interval_gas_statistics_html"]
