"""Immutable document presentation choices for a combined content review.

Only the effective header for the selected report profile/language is
projected. Hidden narrative is cleared before the reviewed payload is built.
These settings do not prove chart/source alignment or authorize any additional
content, such as logo assets, geology data or unselected annotations.
"""
from __future__ import annotations

from dataclasses import dataclass, fields, replace

from geoworkbench.domain.report_composition import (
    DEFAULT_INTERPRETATION_REPORT_COMPOSITION,
    InterpretationReportComposition,
    ReportChartPanelSettings,
    ReportHeaderFields,
    ReportLayoutProfile,
    ReportLegendMode,
    ReportTrackVisibility,
    report_header_fields,
)
from geoworkbench.printing.hydrocarbon_interpretation_report_identity import (
    InterpretationReportIdentity,
    default_interpretation_report_identity,
    identity_with_report_header_fields,
)
from geoworkbench.project.session import ProjectSession
from geoworkbench.services.hydrocarbon_interpretation_legacy import (
    HydrocarbonInterpretationReport,
)
from geoworkbench.services.localization import AppLanguage


@dataclass(frozen=True, slots=True)
class PresentationDocumentScope:
    report_profile: str
    identity: InterpretationReportIdentity
    show_summary: bool
    show_conclusion: bool
    cuttings: ReportTrackVisibility
    lba: ReportTrackVisibility
    legend_mode: ReportLegendMode
    layout_profile: ReportLayoutProfile
    chart_panels: ReportChartPanelSettings


def project_presentation_document_scope(
    session: ProjectSession,
    report: HydrocarbonInterpretationReport,
    language: str,
) -> PresentationDocumentScope:
    """Project what the operator will review, not the raw saved composition."""
    if report.report_profile != "standard" or report.opus_gasomer is not None:
        raise ValueError("Presentation document scope supports standard reports only")
    output_language = AppLanguage(language)
    composition = session.report_compositions.get(
        report.dataset_id, DEFAULT_INTERPRETATION_REPORT_COMPOSITION,
    )
    if (
        not isinstance(composition, InterpretationReportComposition)
        or type(composition.show_summary) is not bool
        or type(composition.show_conclusion) is not bool
        or not isinstance(composition.cuttings, ReportTrackVisibility)
        or not isinstance(composition.lba, ReportTrackVisibility)
        or not isinstance(composition.legend_mode, ReportLegendMode)
        or not isinstance(composition.layout_profile, ReportLayoutProfile)
        or not isinstance(composition.chart_panels, ReportChartPanelSettings)
    ):
        raise ValueError("Invalid presentation document composition")
    selected_header = {
        AppLanguage.RU: composition.header_ru,
        AppLanguage.KK: composition.header_kk,
        AppLanguage.EN: composition.header_en,
    }[output_language]
    if selected_header is not None and not isinstance(selected_header, ReportHeaderFields):
        raise ValueError("Invalid presentation document header")
    header = report_header_fields(composition, output_language.value, report.report_profile)
    if header is not None and (
        not isinstance(header, ReportHeaderFields)
        or any(not isinstance(getattr(header, f.name), str) for f in fields(header))
    ):
        raise ValueError("Invalid presentation document header")
    # Reuse existing report's identity precedence and localized defaults.
    # The exact depth interval is carried separately in PresentationContentData,
    # not a guessed/rounded string in the reviewed passport.
    identity = identity_with_report_header_fields(
        default_interpretation_report_identity(report, output_language), header,
    )
    identity = replace(
        identity,
        summary=identity.summary if composition.show_summary else "",
        conclusion=identity.conclusion if composition.show_conclusion else "",
    )
    return PresentationDocumentScope(
        report.report_profile, identity, composition.show_summary,
        composition.show_conclusion, composition.cuttings, composition.lba,
        composition.legend_mode, composition.layout_profile, composition.chart_panels,
    )
