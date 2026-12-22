from __future__ import annotations

from dataclasses import replace
from html import escape
import re

import numpy as np

from geoworkbench.domain.gas_context_events import (
    GasContextEvent,
    GasContextRegistry,
    InterpretationImpact,
)
from geoworkbench.domain.models import Dataset
from geoworkbench.domain.depth_interval import DepthInterval
from geoworkbench.project.interpretation_depth_scope import scope_interpretation_session
from geoworkbench.project.interpretation_calculation_controller import (
    NormalizedGasCalculationMode,
)
from geoworkbench.project.session import ProjectSession
from geoworkbench.services.gas_context_report_labels import (
    gas_context_type_text, gas_context_impact_label, gas_context_identity_label,
)
from geoworkbench.services.interpretation_geology_interval_evidence import (
    EvidenceKind,
    GasGeologyIntervalEvidence,
)
from geoworkbench.services.interpretation_geology_interval_evidence_html import (
    geology_interval_evidence_html,
)
from geoworkbench.services.interpretation_geology_evidence_export import (
    verified_report_geology_evidence,
)
from geoworkbench.services import hydrocarbon_interpretation_legacy as _legacy
from geoworkbench.services.gas_context_candidate_policy import apply_gas_context_to_report
from geoworkbench.services.gas_context_interval_audit import (
    attach_gas_context_measurement_audit,
)
from geoworkbench.services import hydrocarbon_interpretation_modes as _modes
from geoworkbench.services.hydrocarbon_interpretation_modes import (
    HydrocarbonCandidateInterval,
    HydrocarbonInterpretationReport,
    InterpretationMethodStatus,
    ManualInterpretationInterval,
    candidate_evidence_summary,
    fluid_hypothesis_basis,
    fluid_hypothesis_label,
    hydrocarbon_interpretation_html as _base_hydrocarbon_interpretation_html,
)
from geoworkbench.services.hydrocarbon_interpretation_legacy import (
    OpusGasomerIndicatorReport,
    OpusGasomerIntervalReport,
    OpusGasomerReportSection,
)
from geoworkbench.services.interpretation_method_comparison import (
    MethodComparisonInterval,
    MethodComparisonStatus,
    compare_standard_opus_reports,
)
from geoworkbench.services.interpretation_method_comparison_html import (
    method_comparison_html,
)
from geoworkbench.services.localization import AppLanguage
from geoworkbench.services.interpretation_classification_audit import (
    CLASSIFICATION_AUDIT_META,
    interpretation_classification_audit_json,
)
from geoworkbench.services.parameter_labels import (
    localized_curve_name,
    localized_curve_reference,
)
from geoworkbench.services.opus_interpretation import (
    build_opus_interpretation_report as _build_opus_interpretation_report,
)


_SERVER_TOTAL_NAMES = (
    "TG_NORM",
    "NORMALIZED_TOTAL_GAS",
    "TOTAL_GAS_NORM",
    "NORM_TG",
    "TGNORM",
)
_LOCAL_TOTAL_NAMES = ("TG_NORM_CALC", "TG_NORM")
_SELECTED_MODES: dict[int, NormalizedGasCalculationMode] = {}
_CLIENT_LIMITATION_HEADINGS = (
    "Ограничения методики",
    "Әдістеме шектеулері",
    "Method limitations",
)
_CLIENT_LIMITATIONS_PATTERN = re.compile(
    r"<div\b(?=[^>]*\bclass=[\"'][^\"']*\bnotice\b[^\"']*[\"'])[^>]*>\s*"
    r"<h2>\s*(?:"
    + "|".join(re.escape(heading) for heading in _CLIENT_LIMITATION_HEADINGS)
    + r")\s*</h2>.*?</div>",
    re.IGNORECASE | re.DOTALL,
)


_REPORT_TERMINOLOGY_REPLACEMENTS: dict[
    AppLanguage,
    tuple[tuple[str, str], ...],
] = {
    AppLanguage.RU: (
        (
            "Кандидатные интервалы УВ-проявлений",
            "Перспективные интервалы УВ-проявлений",
        ),
        (
            "Кандидатные интервалы по выбранному порогу не найдены.",
            "Перспективные интервалы по выбранному порогу не найдены.",
        ),
        (
            "Автоматически отмечаются только кандидаты по относительной газовой аномалии.",
            "Автоматически выделяются только перспективные интервалы по относительной газовой аномалии.",
        ),
    ),
    AppLanguage.KK: (
        (
            "Көмірсутек көріністерінің кандидат аралықтары",
            "Көмірсутек көріністерінің перспективалы аралықтары",
        ),
        (
            "Таңдалған шек бойынша кандидат аралықтар табылмады.",
            "Таңдалған шек бойынша перспективалы аралықтар табылмады.",
        ),
        (
            "Автоматически отмечаются только кандидаты по относительной газовой аномалии.",
            "Автоматически выделяются только перспективные интервалы по относительной газовой аномалии.",
        ),
    ),
    AppLanguage.EN: (
        (
            "Candidate hydrocarbon-show intervals",
            "Prospective hydrocarbon-show intervals",
        ),
        (
            "No candidate intervals were found at the selected threshold.",
            "No prospective intervals were found at the selected threshold.",
        ),
        (
            "Автоматически отмечаются только кандидаты по относительной газовой аномалии.",
            "Автоматически выделяются только перспективные интервалы по относительной газовой аномалии.",
        ),
    ),
}

_PROSPECTIVE_INTERVAL_HEADINGS = {
    AppLanguage.RU: "Перспективные интервалы УВ-проявлений",
    AppLanguage.KK: "Көмірсутек көріністерінің перспективалы аралықтары",
    AppLanguage.EN: "Prospective hydrocarbon-show intervals",
}


def set_normalized_gas_report_mode(
    session: ProjectSession,
    mode: NormalizedGasCalculationMode | str,
) -> None:
    """Persist the UI-selected report mode for the active session."""

    normalized = _coerce_mode(mode)
    _SELECTED_MODES[id(session)] = normalized
    _modes.set_normalized_gas_report_mode(session, normalized)


def selected_normalized_gas_report_mode(
    session: ProjectSession,
) -> NormalizedGasCalculationMode | None:
    """Return the mode that a subsequent standard report will read."""
    return _SELECTED_MODES.get(id(session))


def build_hydrocarbon_interpretation_report(
    session: ProjectSession,
    *,
    threshold: float = 4.0,
    normalized_gas_mode: NormalizedGasCalculationMode | str | None = None,
    depth_interval: DepthInterval | None = None,
) -> HydrocarbonInterpretationReport:
    """Build a report while preserving the legacy API when no mode was selected."""

    if depth_interval is not None:
        mode = (
            normalized_gas_mode
            if normalized_gas_mode is not None
            else _SELECTED_MODES.get(id(session))
        )
        selected = scope_interpretation_session(session, depth_interval)
        report = build_hydrocarbon_interpretation_report(
            selected, threshold=threshold, normalized_gas_mode=mode,
        )
        return replace(report, analysis_depth_interval=depth_interval)

    session_id = id(session)
    effective_events = _effective_session_gas_context_events(session)
    background_exclusions = _background_exclusion_intervals(effective_events)
    candidate_exclusions = _candidate_exclusion_intervals(effective_events)
    if normalized_gas_mode is None and session_id not in _SELECTED_MODES:
        filtered_report = _legacy.build_hydrocarbon_interpretation_report(
            session,
            threshold=threshold,
            background_exclusion_intervals=background_exclusions,
            candidate_exclusion_intervals=candidate_exclusions,
        )
        contextual = _apply_session_gas_context(
            session,
            filtered_report,
            events=effective_events,
        )
        if background_exclusions:
            audit_source = _legacy.build_hydrocarbon_interpretation_report(
                session,
                threshold=threshold,
            )
            contextual = _merge_background_suppression_audit(
                contextual,
                audit_source,
                effective_events,
                session,
            )
        return _with_lag_axis_context_warning(contextual, session)

    requested_mode = _coerce_mode(
        normalized_gas_mode
        if normalized_gas_mode is not None
        else _SELECTED_MODES[session_id]
    )
    effective_mode = requested_mode
    waiting_for_local_total = False
    dataset = session.current_dataset
    if (
        requested_mode is NormalizedGasCalculationMode.COMPARE
        and dataset is not None
        and _has_valid_normalized_curve(dataset, _SERVER_TOTAL_NAMES, local=False)
        and not _has_valid_normalized_curve(dataset, _LOCAL_TOTAL_NAMES, local=True)
    ):
        # Never compare a server total-gas curve with C1_NORM. Until the local
        # total exists, show the server analysis only and explain what is missing.
        effective_mode = NormalizedGasCalculationMode.SERVER
        waiting_for_local_total = True

    report = _modes.build_hydrocarbon_interpretation_report(
        session,
        threshold=threshold,
        normalized_gas_mode=effective_mode,
        background_exclusion_intervals=background_exclusions,
        candidate_exclusion_intervals=candidate_exclusions,
    )
    if waiting_for_local_total:
        report = replace(
            report,
            warnings=tuple(
                dict.fromkeys(
                    (
                        *report.warnings,
                        "Режим сравнения ожидает локальный итог TG_NORM_CALC. "
                        "C1_NORM не сопоставляется с серверным total normalized gas, "
                        "поскольку это другой показатель. Выполните локальный расчёт.",
                    )
                )
            ),
        )

    primary = report.primary_mnemonic
    if primary:
        names = tuple(_strip_source_prefix(part) for part in primary.split(" | "))
        cleaned = " | ".join(dict.fromkeys(name for name in names if name))
        if cleaned != primary:
            report = replace(report, primary_mnemonic=cleaned)
    contextual = _apply_session_gas_context(
        session,
        report,
        events=effective_events,
    )
    if background_exclusions:
        audit_source = _modes.build_hydrocarbon_interpretation_report(
            session,
            threshold=threshold,
            normalized_gas_mode=effective_mode,
        )
        contextual = _merge_background_suppression_audit(
            contextual,
            audit_source,
            effective_events,
            session,
        )
    return _with_lag_axis_context_warning(contextual, session)


def build_opus_interpretation_report(
    session: ProjectSession,
    *,
    threshold: float = 4.0,
    total_gas_lod: float | None = None,
    depth_interval: DepthInterval | None = None,
) -> HydrocarbonInterpretationReport:
    if depth_interval is not None:
        selected = scope_interpretation_session(session, depth_interval)
        report = build_opus_interpretation_report(
            selected, threshold=threshold, total_gas_lod=total_gas_lod,
        )
        return replace(report, analysis_depth_interval=depth_interval)
    effective_events = _effective_session_gas_context_events(session)
    background_exclusions = _background_exclusion_intervals(effective_events)
    report = _build_opus_interpretation_report(
        session,
        threshold=threshold,
        total_gas_lod=total_gas_lod,
        background_exclusion_intervals=background_exclusions,
        candidate_exclusion_intervals=_candidate_exclusion_intervals(effective_events),
    )
    contextual = _apply_session_gas_context(session, report, events=effective_events)
    if background_exclusions:
        audit_source = _build_opus_interpretation_report(
            session,
            threshold=threshold,
            total_gas_lod=total_gas_lod,
        )
        contextual = _merge_background_suppression_audit(
            contextual,
            audit_source,
            effective_events,
            session,
        )
    return _with_lag_axis_context_warning(contextual, session)


def build_interpretation_method_comparison(
    session: ProjectSession,
    *,
    threshold: float = 4.0,
    total_gas_lod: float | None = None,
    depth_interval: DepthInterval | None = None,
) -> tuple[MethodComparisonInterval, ...]:
    """Opt-in structured comparison of the two existing report snapshots.

    Results are evidence/QC data, not a new fluid calculation or a client
    warning block. A caller can render the result in a later audited slice.
    """
    standard = build_hydrocarbon_interpretation_report(
        session, threshold=threshold, depth_interval=depth_interval,
    )
    opus = build_opus_interpretation_report(
        session, threshold=threshold,
        total_gas_lod=total_gas_lod, depth_interval=depth_interval,
    )
    return compare_standard_opus_reports(standard, opus)


def hydrocarbon_interpretation_html(
    report: HydrocarbonInterpretationReport,
    language: AppLanguage = AppLanguage.RU,
    *,
    method_comparisons: tuple[MethodComparisonInterval, ...] = (),
    geology_evidence: tuple[GasGeologyIntervalEvidence, ...] = (),
    geology_fields: tuple[tuple[EvidenceKind, str], ...] = (),
) -> str:
    """Render a report; explicit evidence appends read-only analytical sections.

    Legacy HTML/PDF rendering stays unchanged unless the caller supplies the
    already verified structured comparison snapshot from both methodologies.
    """

    if geology_fields and not geology_evidence:
        raise ValueError("Measured geology fields require selected geology evidence")

    html = _base_hydrocarbon_interpretation_html(report, language)
    if report.analysis_depth_interval is not None:
        label = {
            AppLanguage.RU: "Интервал расчёта и интерпретации",
            AppLanguage.KK: "Есептеу және интерпретация аралығы",
            AppLanguage.EN: "Calculation and interpretation interval",
        }[language]
        interval = escape(report.analysis_depth_interval.formatted(report.depth_unit))
        html = html.replace(
            "</h1>", f"</h1><p class='analysis-depth-interval'>{label}: {interval}</p>", 1,
        )
    if report.report_profile == "opus":
        opus_title = {
            AppLanguage.RU: "Дополнительный отчёт ОПУС по C1-C5",
            AppLanguage.KK: "C1-C5 бойынша қосымша ОПУС есебі",
            AppLanguage.EN: "Additional OPUS C1-C5 report",
        }[language]
        title_start = html.find("<h1>")
        title_end = html.find("</h1>", title_start)
        if title_start >= 0 and title_end >= 0:
            html = (
                html[:title_start]
                + f"<h1>{opus_title}</h1>"
                + html[title_end + len("</h1>") :]
            )
        if report.opus_gasomer is not None:
            gasomer_html = _opus_gasomer_html(report, language)
            html = html.replace("</body>", gasomer_html + "</body>", 1)
    for old, new in _REPORT_TERMINOLOGY_REPLACEMENTS[language]:
        html = html.replace(old, new)

    heading = _PROSPECTIVE_INTERVAL_HEADINGS[language]
    html = html.replace(
        f"<h2>{heading}</h2>",
        f"<h2 class='prospective-intervals-heading'>{heading}</h2>",
        1,
    )
    pagination_css = """
.prospective-intervals-heading {
    page-break-before: always;
    break-before: page;
    margin-top: 0;
}
"""
    html = html.replace("</style>", pagination_css + "</style>", 1)
    if report.gas_context_events:
        html = html.replace(
            "</body>",
            _gas_context_html(report, language) + "</body>",
            1,
        )
    if method_comparisons:
        html = html.replace(
            "</body>",
            method_comparison_html(
                method_comparisons, language, depth_unit=report.depth_unit,
            ) + "</body>",
            1,
        )
    for evidence in verified_report_geology_evidence(report, geology_evidence):
        html = html.replace(
            "</body>",
            geology_interval_evidence_html(
                evidence, language, fields=geology_fields,
            ) + "</body>",
            1,
        )
    audit = escape(interpretation_classification_audit_json(report), quote=True)
    html = html.replace(
        "</head>",
        f'<meta name="{CLASSIFICATION_AUDIT_META}" content="{audit}"></head>',
        1,
    )
    return _strip_client_limitations(html)



def _merge_background_suppression_audit(
    contextual: HydrocarbonInterpretationReport,
    audit_source: HydrocarbonInterpretationReport,
    events: tuple[GasContextEvent, ...],
    session: ProjectSession,
) -> HydrocarbonInterpretationReport:
    """Preserve pre-exclusion automatic candidates as immutable suppression audit."""

    dataset = session.current_dataset
    if dataset is None:
        return contextual
    auditable_events = tuple(
        event
        for event in events
        if event.effective_impact is InterpretationImpact.TECHNOLOGICAL_GAS
    )
    if not auditable_events:
        return contextual
    audited = apply_gas_context_to_report(
        audit_source,
        GasContextRegistry(auditable_events),
        depth_domain=dataset.depth_domain,
    )
    hard_intervals = _candidate_exclusion_intervals(events)
    visible_audit = tuple(
        candidate for candidate in audited.suppressed_candidates
        if not any(
            candidate.top_depth <= bottom and candidate.bottom_depth >= top
            for top, bottom in hard_intervals
        )
    )
    if not visible_audit:
        return contextual
    warnings = tuple(dict.fromkeys((*contextual.warnings, *audited.warnings)))
    return replace(
        contextual,
        suppressed_candidates=visible_audit,
        warnings=warnings,
    )


def _lag_corrected_axis_has_unbound_gas_context(session: ProjectSession) -> bool:
    """Legacy gas events identify MD/TVD but not a lag profile axis/revision.

    A corrected MD axis and its source MD axis share the same DepthDomain, but
    the same numerical depth describes different acquisition rows. Applying
    source-depth exclusions to corrected-depth rows silently biases screening.
    """
    dataset = session.current_dataset
    well = session.current_well
    return bool(
        dataset is not None
        and well is not None
        and well.gas_context_events
        and dataset.headers.get("LAG_PROFILE_ID")
        and dataset.active_index.mnemonic.endswith("_LAG_CORR")
    )


def _with_lag_axis_context_warning(
    report: HydrocarbonInterpretationReport,
    session: ProjectSession,
) -> HydrocarbonInterpretationReport:
    if not _lag_corrected_axis_has_unbound_gas_context(session):
        return report
    return replace(
        report,
        warnings=tuple(
            dict.fromkeys(
                (
                    *report.warnings,
                    "События газового контекста не применены к скорректированной "
                    "по лагу глубинной оси: сохранённые события имеют привязку "
                    "MD/TVD, но не указывают ось и ревизию профиля лага. "
                    "Нужна явная перепривязка; автоматический перенос по той "
                    "же числовой глубине может исказить интервалы и фон.",
                )
            )
        ),
    )


def _effective_session_gas_context_events(
    session: ProjectSession,
) -> tuple[GasContextEvent, ...]:
    well = session.current_well
    dataset = session.current_dataset
    if well is None or dataset is None:
        return ()
    if _lag_corrected_axis_has_unbound_gas_context(session):
        # There is no persisted coordinate-axis identity on legacy events.
        # Preserve the events on the well, but never silently project their
        # source-depth numbers onto a different lag-corrected index.
        return ()
    events = tuple(well.gas_context_events)
    well_domains = {item.depth_domain for item in well.datasets.values()}
    if len(well_domains) == 1:
        # v35 events created before depth-domain persistence were unbound.
        # They can be migrated safely only when the well has one coordinate domain.
        sole_domain = next(iter(well_domains))
        events = tuple(
            replace(event, depth_domain=sole_domain)
            if event.depth_domain is None
            else event
            for event in events
        )
    return tuple(
        event
        for event in events
        if event.depth_domain == dataset.depth_domain
    )


def _background_exclusion_intervals(
    events: tuple[GasContextEvent, ...],
) -> tuple[tuple[float, float], ...]:
    suppressing_impacts = {
        InterpretationImpact.EXCLUDE_GEOLOGICAL,
        InterpretationImpact.TECHNOLOGICAL_GAS,
    }
    return tuple(
        (event.top_depth, event.bottom_depth)
        for event in events
        if event.confirmed and event.effective_impact in suppressing_impacts
    )


def _candidate_exclusion_intervals(
    events: tuple[GasContextEvent, ...],
) -> tuple[tuple[float, float], ...]:
    return tuple(
        (event.top_depth, event.bottom_depth)
        for event in events
        if event.confirmed
        and event.effective_impact is InterpretationImpact.EXCLUDE_GEOLOGICAL
    )


def _apply_session_gas_context(
    session: ProjectSession,
    report: HydrocarbonInterpretationReport,
    *,
    events: tuple[GasContextEvent, ...] | None = None,
) -> HydrocarbonInterpretationReport:
    dataset = session.current_dataset
    if dataset is None:
        return report
    effective_events = (
        _effective_session_gas_context_events(session)
        if events is None
        else events
    )
    contextual = apply_gas_context_to_report(
        report,
        GasContextRegistry(effective_events),
        depth_domain=dataset.depth_domain,
    )
    presentation_events = tuple(
        event
        for event in contextual.gas_context_events
        if event.effective_impact is not InterpretationImpact.EXCLUDE_GEOLOGICAL
    )
    contextual = replace(contextual, gas_context_events=presentation_events)
    return attach_gas_context_measurement_audit(contextual, dataset)


def _gas_context_html(
    report: HydrocarbonInterpretationReport,
    language: AppLanguage,
) -> str:
    labels = {
        AppLanguage.RU: (
            "Газовый контекст интерпретации",
            "Тип газа", "Интервал", "Статус", "Влияние",
            "Измеренный TG", "Измеренные C1–C5",
            "Ручной TG / QC", "QC Δ к среднему TG",
            "Комментарий", "Домен", "подтверждено",
        ),
        AppLanguage.KK: (
            "Интерпретацияның газ контексті",
            "Газ түрі", "Аралық", "Күй", "Әсер",
            "Өлшенген TG", "Өлшенген C1–C5",
            "Қолмен TG / QC", "Орташа TG-ге QC Δ",
            "Түсініктеме", "Домен", "расталған",
        ),
        AppLanguage.EN: (
            "Interpretation gas context",
            "Gas type", "Interval", "Status", "Impact",
            "Measured TG", "Measured C1–C5",
            "Manual TG / QC", "QC Δ vs mean TG",
            "Comment", "Domain", "confirmed",
        ),
    }[language]
    (
        title, gas_type, interval, status, impact, measured_tg, measured_components,
        manual_qc, qc_delta, comment, domain, confirmed,
    ) = labels
    audit_by_id = {item.event_id: item for item in report.gas_context_audit}

    def stats_text(item) -> str:
        if (
            item is None
            or item.minimum is None
            or item.mean is None
            or item.maximum is None
        ):
            return "—"
        unit = f" {item.unit}" if item.unit else ""
        return (
            f"{localized_curve_name(item.mnemonic, language=language)}: "
            f"min {item.minimum:.6g}; mean {item.mean:.6g}; "
            f"max {item.maximum:.6g}{unit}"
        )

    rows = []
    for event in report.gas_context_events:
        audit = audit_by_id.get(event.event_id)
        component_text = "—"
        measured_total_text = "—"
        delta_text = "—"
        if audit is not None:
            measured_total_text = stats_text(audit.measured_total_gas)
            if audit.measured_components:
                component_text = "; ".join(stats_text(item) for item in audit.measured_components)
            if audit.qc_delta_vs_measured_mean is not None:
                delta_text = f"{audit.qc_delta_vs_measured_mean:.6g}"
                if audit.qc_delta_unit:
                    delta_text += f" {audit.qc_delta_unit}"
        manual_text = (
            "—"
            if event.reported_total_gas is None
            else f"{event.reported_total_gas:g}"
            + (f" {event.reported_unit}" if event.reported_unit else "")
        )
        rows.append(
            "<tr>"
            f"<td>{escape(gas_context_type_text(event.event_type, language))}<br/>"
            f"{gas_context_identity_label(language)}: {escape(event.event_id)}</td>"
            f"<td>{event.top_depth:g}–{event.bottom_depth:g} {escape(report.depth_unit)}</td>"
            f"<td>{confirmed}</td>"
            f"<td>{escape(gas_context_impact_label(event.effective_impact, language))}</td>"
            f"<td>{escape(measured_total_text)}</td>"
            f"<td>{escape(component_text)}</td>"
            f"<td>{escape(manual_text)}</td>"
            f"<td>{escape(delta_text)}</td>"
            f"<td>{escape(event.comment or '—')}</td>"
            f"<td>{escape(event.depth_domain.value if event.depth_domain is not None else 'unknown')}</td>"
            "</tr>"
        )
    return (
        f"<h2>{title}</h2>"
        "<table><thead><tr>"
        f"<th>{gas_type}</th><th>{interval}</th><th>{status}</th>"
        f"<th>{impact}</th><th>{measured_tg}</th><th>{measured_components}</th>"
        f"<th>{manual_qc}</th><th>{qc_delta}</th><th>{comment}</th><th>{domain}</th>"
        f"</tr></thead><tbody>{''.join(rows)}</tbody></table>"
    )

def _suppressed_candidates_html(
    report: HydrocarbonInterpretationReport,
    language: AppLanguage,
) -> str:
    labels = {
        AppLanguage.RU: (
            "Аудит подавленных автоматических кандидатов",
            "Интервал",
            "Основная кривая",
            "max robust z",
            "Автоматическая гипотеза",
            "Причина подавления / evidence",
        ),
        AppLanguage.KK: (
            "Басылған автоматты кандидаттар аудиты",
            "Аралық",
            "Негізгі қисық",
            "max robust z",
            "Автоматты гипотеза",
            "Басу себебі / evidence",
        ),
        AppLanguage.EN: (
            "Suppressed automatic candidates audit",
            "Interval",
            "Primary curve",
            "max robust z",
            "Automatic hypothesis",
            "Suppression reason / evidence",
        ),
    }[language]
    title, interval, primary, robust_z, hypothesis, reason = labels
    rows = "".join(
        "<tr>"
        f"<td>{candidate.top_depth:g}–{candidate.bottom_depth:g} {escape(report.depth_unit)}</td>"
        f"<td>{escape(localized_curve_reference(candidate.primary_mnemonic, language=language))}</td>"
        f"<td>{candidate.max_robust_z:.3f}</td>"
        f"<td>{escape(fluid_hypothesis_label(candidate, language))}</td>"
        f"<td>{escape(candidate_evidence_summary(candidate, language))}</td>"
        "</tr>"
        for candidate in report.suppressed_candidates
    )
    return (
        f"<h2>{title}</h2>"
        "<table><thead><tr>"
        f"<th>{interval}</th><th>{primary}</th><th>{robust_z}</th>"
        f"<th>{hypothesis}</th><th>{reason}</th>"
        f"</tr></thead><tbody>{rows}</tbody></table>"
    )


def _strip_client_limitations(html: str) -> str:
    """Remove methodology-limitations cards from customer-facing documents.

    Structured warnings remain on ``HydrocarbonInterpretationReport`` and in
    diagnostics/audit data. Only the localized methodology-limitations card is
    removed; unrelated notice cards remain visible.
    """

    return _CLIENT_LIMITATIONS_PATTERN.sub("", html)


def _opus_gasomer_html(
    report: HydrocarbonInterpretationReport,
    language: AppLanguage = AppLanguage.RU,
) -> str:
    from geoworkbench.services.opus_report_labels import opus_report_label

    def label(key: str) -> str:
        return escape(opus_report_label(key, language))

    section = report.opus_gasomer
    if section is None:
        return ""
    curve_names = dict(section.input_curves)
    curve_units = dict(section.input_units)
    inputs = ", ".join(
        f"{escape(localized_curve_reference(name, language=language))}="
        f"{escape(localized_curve_reference(curve_names.get(name, '—'), language=language))} "
        f"[{escape(curve_units.get(name, '—') or '—')}]"
        for name in ("TOTAL_GAS", "C1", "C2", "C3", "C4", "C5")
    ) or "—"
    formula_rows = "".join(
        "<tr>"
        f"<td>{escape(localized_curve_reference(name, language=language))}</td>"
        f"<td><code>{escape(formula)}</code></td>"
        "</tr>"
        for name, formula in section.formulas
    )
    interval_blocks: list[str] = []
    for interval in section.intervals:
        indicator_rows = "".join(
            "<tr>"
            f"<td>{escape(localized_curve_reference(item.mnemonic, language=language))}</td>"
            f"<td>{'—' if item.median_value is None else f'{item.median_value:.6g}'}</td>"
            f"<td>{item.class_code} — {label(f'class_{item.class_code}')}</td>"
            f"<td>{item.vote_support * 100.0:.1f}%</td>"
            f"<td>{item.available_rows}/{item.total_rows}</td>"
            f"<td>{escape(_counts_text(item.vote_counts))}</td>"
            f"<td>{escape(_state_counts_text(item.state_counts, language))}</td>"
            "</tr>"
            for item in interval.indicators
        )
        detector = (
            f"{label('background')} —; {label('peak')} —; ΔTG —; robust z —; {label('contrast')} —"
            if interval.background_median is None
            else (
                f"{label('background')} {interval.background_median:.6g} {section.working_unit}; "
                f"{label('peak')} {interval.peak_total_gas:.6g}; ΔTG {interval.delta_peak:.6g}; "
                f"max robust z {interval.max_robust_z:.3f}; "
                f"max {label('contrast')} {interval.max_contrast:.3f}"
            )
        )
        interval_blocks.append(
            f"<h3 class='opus-gasomer-interval'>{interval.top_depth:.2f}–"
            f"{interval.bottom_depth:.2f} "
            f"{escape(report.depth_unit)}: {label('class')} {interval.class_code} — "
            f"{label(f'class_{interval.class_code}')}</h3>"
            f"<p>{label('support')}: {interval.support_fraction * 100.0:.1f}%; "
            f"{label('rows')}: {interval.valid_rows}/{interval.total_rows}; "
            f"{escape(detector)}.</p>"
            f"<table><thead><tr><th>{label('indicator')}</th><th>{label('median')}</th><th>{label('vote')}</th>"
            f"<th>{label('vote_support')}</th><th>{label('available_header')}</th><th>{label('votes')}</th>"
            f"<th>{label('qc')}</th></tr></thead>"
            f"<tbody>{indicator_rows}</tbody></table>"
        )
    lod_text = (
        opus_report_label('lod_missing', language)
        if section.total_gas_lod is None
        else f"{section.total_gas_lod:.6g} {section.working_unit}"
    )
    provenance = "".join(
        f"<li>{_source_reference_html(item, language)}</li>"
        for item in section.provenance
    )
    intervals_html = "".join(interval_blocks) or f"<p>{label('empty')}</p>"
    return (
        "<h2 class='opus-gasomer-section'>"
        f"{label('title')}</h2>"
        f"<p><b>{label('profile')}:</b> {escape(section.profile_id)} v{escape(section.profile_version)}; "
        f"{label('status')}: {escape(section.profile_status)}.<br>"
        f"<b>{label('mode')}:</b> {escape(section.calculation_mode)}; {label('source')}: "
        f"{escape(section.interval_source)}; {label('unit')}: "
        f"{escape(section.working_unit)}; LOD TotalGas: {escape(lod_text)}.<br>"
        f"<b>{label('inputs')}:</b> {inputs}.</p>"
        f"<table><thead><tr><th>{label('indicator')}</th><th>{label('formula')}</th>"
        f"</tr></thead><tbody>{formula_rows}</tbody></table>"
        + intervals_html
        + f"<h3>{label('provenance')}</h3><ul>"
        + provenance
        + "</ul>"
    )


def _source_reference_html(value: str, language: AppLanguage) -> str:
    """Show bibliographic titles, keeping file locations out of printed prose."""
    if value.endswith("; workbook-derived applied profile"):
        return escape({
            AppLanguage.RU: "Прикладной расчётный профиль «ОПУС Газомер».",
            AppLanguage.KK: "«ОПУС Газомер» қолданбалы есептеу профилі.",
            AppLanguage.EN: "Applied OPUS Gasomer calculation profile.",
        }[language])
    reference = re.fullmatch(r"(.+?):\s*(https?://\S+)", value.strip(), re.I)
    if reference:
        title, url = reference.groups()
        return f'<a href="{escape(url, quote=True)}">{escape(title)}</a>'
    return escape(value)


def _counts_text(counts: tuple[tuple[int, int], ...]) -> str:
    return ", ".join(f"{code}:{count}" for code, count in counts)


def _state_counts_text(
    counts: tuple[tuple[str, int], ...], language: AppLanguage = AppLanguage.RU,
) -> str:
    from geoworkbench.services.opus_report_labels import opus_report_label

    return ", ".join(f"{opus_report_label(name, language)}:{count}" for name, count in counts)


def _coerce_mode(
    mode: NormalizedGasCalculationMode | str,
) -> NormalizedGasCalculationMode:
    try:
        return NormalizedGasCalculationMode(str(mode))
    except ValueError as exc:
        raise ValueError(f"Неизвестный режим нормализованного газа: {mode}") from exc


def _has_valid_normalized_curve(
    dataset: Dataset,
    names: tuple[str, ...],
    *,
    local: bool,
) -> bool:
    seen: set[str] = set()
    for mnemonic in names:
        curve = dataset.curve_by_mnemonic(mnemonic)
        if curve is None or curve.metadata.curve_id in seen:
            continue
        seen.add(curve.metadata.curve_id)
        is_local = curve.metadata.provenance.startswith("calculation:")
        if is_local is not local:
            continue
        values = np.asarray(curve.values, dtype=np.float64)
        if values.shape == dataset.depth.shape and np.count_nonzero(np.isfinite(values)) >= 20:
            return True
    return False


def _strip_source_prefix(value: str) -> str:
    stripped = value.strip()
    for prefix in ("server: ", "local-calculation: "):
        if stripped.startswith(prefix):
            return stripped[len(prefix) :].strip()
    return stripped


__all__ = [
    "HydrocarbonCandidateInterval",
    "HydrocarbonInterpretationReport",
    "InterpretationMethodStatus",
    "ManualInterpretationInterval",
    "OpusGasomerIndicatorReport",
    "OpusGasomerIntervalReport",
    "OpusGasomerReportSection",
    "MethodComparisonInterval",
    "MethodComparisonStatus",
    "build_interpretation_method_comparison",
    "compare_standard_opus_reports",
    "method_comparison_html",
    "build_hydrocarbon_interpretation_report",
    "build_opus_interpretation_report",
    "candidate_evidence_summary",
    "fluid_hypothesis_basis",
    "fluid_hypothesis_label",
    "hydrocarbon_interpretation_html",
    "selected_normalized_gas_report_mode",
    "set_normalized_gas_report_mode",
]
