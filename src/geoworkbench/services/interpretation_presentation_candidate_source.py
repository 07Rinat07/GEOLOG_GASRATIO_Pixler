"""Bind a presentation candidate to the inputs observed before report calculation."""
from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field

from geoworkbench.domain.depth_interval import DepthInterval
from geoworkbench.domain.models import Dataset, Project, Well
from geoworkbench.project.session import ProjectSession
from geoworkbench.services.hydrocarbon_interpretation import (
    build_hydrocarbon_interpretation_report,
    selected_normalized_gas_report_mode,
)
from geoworkbench.services.hydrocarbon_interpretation_legacy import (
    HydrocarbonInterpretationReport,
)
from geoworkbench.services.interpretation_presentation_source import (
    PresentationSourceChanged,
    _axis_signature,
    _numeric_array_digest,
)


@dataclass(frozen=True, slots=True, eq=False)
class _CandidateInputs:
    session: ProjectSession = field(repr=False)
    project: Project = field(repr=False)
    well: Well = field(repr=False)
    dataset: Dataset = field(repr=False)
    values: tuple[object, ...] = field(repr=False)


@dataclass(frozen=True, slots=True, eq=False)
class PresentationCandidateReport:
    """In-memory report with pre-calculation provenance, not an export approval."""

    report: HydrocarbonInterpretationReport
    _inputs: _CandidateInputs = field(repr=False)


def _candidate_inputs(session: ProjectSession) -> _CandidateInputs:
    project, well, dataset = session.project, session.current_well, session.current_dataset
    if well is None or dataset is None:
        raise PresentationSourceChanged("A candidate report requires an active well and dataset")
    try:
        axis = dataset.active_index
    except RuntimeError as exc:
        raise PresentationSourceChanged("The active candidate depth axis is missing") from exc
    # Keep only a bounded-memory digest of each numeric channel; keep detached
    # copies of the smaller context records, including editable cuttings.
    context = deepcopy((
        dataset.headers, dataset.parameters, dataset.version_headers,
        dataset.gas_conditioning_qc, well.cuttings, well.gas_context_events,
    ))
    values = (
        session.current_well_id, session.current_dataset_id,
        project.name, well.name, dataset.name, dataset.kind, dataset.depth_domain,
        dataset.active_index_id, _axis_signature(axis), _numeric_array_digest(axis.values),
        _numeric_array_digest(dataset.depth) if dataset.depth is not axis.values else None,
        tuple((key, item.depth_domain) for key, item in well.datasets.items()),
        selected_normalized_gas_report_mode(session), context,
        tuple(
            (key, deepcopy(curve.metadata), curve.state, curve.version,
             _numeric_array_digest(curve.values))
            for key, curve in tuple(dataset.curves.items())
        ),
    )
    return _CandidateInputs(session, project, well, dataset, values)


def _check_inputs(session: ProjectSession, original: _CandidateInputs) -> None:
    current = _candidate_inputs(session)
    if (
        current.session is not original.session or current.project is not original.project
        or current.well is not original.well or current.dataset is not original.dataset
        or current.values != original.values
    ):
        raise PresentationSourceChanged("Inputs for the presentation gas candidate changed")


def build_presentation_candidate_report(
    session: ProjectSession, *, threshold: float = 4.0,
    depth_interval: DepthInterval | None = None,
) -> PresentationCandidateReport:
    """Run the existing standard builder once, for a stable observed source.

    The source comparison is not synchronization with concurrent editors.
    Custom report profiles and external calculations have no provenance here.
    """
    inputs = _candidate_inputs(session)
    report = build_hydrocarbon_interpretation_report(
        session, threshold=threshold, depth_interval=depth_interval,
    )
    _check_inputs(session, inputs)
    if report.report_profile != "standard":
        raise PresentationSourceChanged("Unsupported presentation gas candidate report")
    return PresentationCandidateReport(report, inputs)


def validate_presentation_candidate_report(
    session: ProjectSession, report: HydrocarbonInterpretationReport,
    source: PresentationCandidateReport | None,
) -> None:
    if not isinstance(source, PresentationCandidateReport) or report is not source.report:
        raise PresentationSourceChanged(
            "The presentation gas candidate requires a report built with its source"
        )
    _check_inputs(session, source._inputs)
