"""Live depth-source guard for a prepared presentation export.

This binds an already current report to the selected session and exact axis
at preparation time. It is not proof of report freshness before capture,
annotation alignment, or operator approval. The measurement guard additionally
checks the live curve manifest and exact numeric contents. Future exporters
must independently verify those contracts before publishing.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from hashlib import sha256

import numpy as np

from geoworkbench.domain.models import (
    CalculationState, CurveData, CurveMetadata, Dataset, DatasetIndex,
    IndexRole, IndexType, Project, Well,
)
from geoworkbench.project.session import ProjectSession
from geoworkbench.services.hydrocarbon_interpretation_legacy import (
    HydrocarbonInterpretationReport,
)


class PresentationSourceChanged(ValueError):
    """The live report or its depth source cannot be used safely."""


def _axis_signature(axis: DatasetIndex) -> tuple[object, ...]:
    return (
        axis.index_id, axis.mnemonic, axis.index_type, axis.role, axis.unit,
        axis.confidence, axis.evidence, axis.datetime_format, axis.timezone,
    )


def _numeric_array_digest(values: np.ndarray) -> tuple[str, tuple[int, ...], str]:
    if (
        not isinstance(values, np.ndarray)
        or values.ndim != 1
        or values.dtype.kind not in "fiu"
    ):
        raise PresentationSourceChanged("A real one-dimensional numeric array is required")
    digest = sha256()
    # Bound temporary memory, preserve dtype and exact C-order bytes.
    for start in range(0, values.size, 65_536):
        digest.update(values[start:start + 65_536].tobytes(order="C"))
    return values.dtype.str, values.shape, digest.hexdigest()


@dataclass(frozen=True, slots=True, eq=False)
class PresentationDepthSource:
    """In-memory source identity and exact axis signature, not persisted data."""

    well_id: str
    dataset_id: str
    axis_id: str
    axis_type: IndexType
    depth_unit: str
    _session: ProjectSession = field(repr=False)
    _project: Project = field(repr=False)
    _well: Well = field(repr=False)
    _dataset: Dataset = field(repr=False)
    _report: HydrocarbonInterpretationReport = field(repr=False)
    _axis: DatasetIndex = field(repr=False)
    _axis_values: np.ndarray = field(repr=False)
    _legacy_depth: np.ndarray = field(repr=False)
    _signature: tuple[object, ...] = field(repr=False)
    _digest: tuple[str, tuple[int, ...], str] = field(repr=False)


def _current_axis(
    session: ProjectSession, report: HydrocarbonInterpretationReport,
) -> tuple[Well, Dataset, DatasetIndex]:
    well = session.current_well
    dataset = session.current_dataset
    if (
        well is None or dataset is None
        or session.current_well_id != well.well_id
        or session.current_dataset_id != dataset.dataset_id
        or report.dataset_id != dataset.dataset_id
        or report.well_name != well.name
        or report.dataset_name != dataset.name
        or not report.depth_axis_id
        or report.depth_axis_id != dataset.active_index_id
    ):
        raise PresentationSourceChanged("Report does not match the current well and dataset")
    try:
        axis = dataset.active_index
    except (RuntimeError, KeyError) as exc:
        raise PresentationSourceChanged("Current report depth axis is missing") from exc
    if (
        axis.index_id != report.depth_axis_id
        or axis.role is not IndexRole.DEPTH
        or axis.index_type not in (IndexType.MD, IndexType.TVD, IndexType.TVDSS)
        or dataset.depth_domain.value != axis.index_type.value
        or not axis.unit or not axis.unit.strip()
        or report.depth_unit != axis.unit
    ):
        raise PresentationSourceChanged("Report does not match the current depth axis and unit")
    return well, dataset, axis


def capture_presentation_depth_source(
    session: ProjectSession, report: HydrocarbonInterpretationReport,
) -> PresentationDepthSource:
    """Capture exact current depth bytes; the caller must supply a current report."""
    if not isinstance(report, HydrocarbonInterpretationReport):
        raise PresentationSourceChanged("A supported interpretation report is required")
    well, dataset, axis = _current_axis(session, report)
    values, legacy = axis.values, dataset.depth
    signature = _axis_signature(axis)
    digest = _numeric_array_digest(values)
    if legacy is not values and _numeric_array_digest(legacy) != digest:
        raise PresentationSourceChanged("Active axis and legacy depth disagree")
    finite = values[np.isfinite(values)]
    if finite.size < 2 or finite.min() == finite.max():
        raise PresentationSourceChanged("At least two distinct finite depths are required")
    if report.analysis_depth_interval is not None:
        report.analysis_depth_interval.row_mask(dataset)
    # Unit was checked above; keep the exact report unit, not an assumed metre.
    result = PresentationDepthSource(
        well.well_id, dataset.dataset_id, axis.index_id, axis.index_type,
        report.depth_unit, session, session.project, well, dataset, report,
        axis, values, legacy, signature, digest,
    )
    validate_presentation_depth_source(session, report, result)
    return result


def validate_presentation_depth_source(
    session: ProjectSession, report: HydrocarbonInterpretationReport,
    source: PresentationDepthSource,
) -> None:
    """Reject changed identities, metadata or bytes since preparation."""
    if (
        not isinstance(source, PresentationDepthSource)
        or session is not source._session or session.project is not source._project
        or report is not source._report
    ):
        raise PresentationSourceChanged("Presentation report source changed")
    well, dataset, axis = _current_axis(session, report)

    def structure_matches() -> bool:
        return (
            session.project is source._project
            and session.current_well is source._well
            and session.current_dataset is source._dataset
            and well is source._well and dataset is source._dataset
            and well.well_id == source.well_id and dataset.dataset_id == source.dataset_id
            and dataset.active_index_id == source.axis_id
            and dataset.indexes.get(source.axis_id) is axis
            and axis is source._axis
            and axis.values is source._axis_values
            and dataset.depth is source._legacy_depth
            and _axis_signature(axis) == source._signature
        )

    if (
        not structure_matches()
        or _numeric_array_digest(source._axis_values) != source._digest
        or (source._legacy_depth is not source._axis_values
            and _numeric_array_digest(source._legacy_depth) != source._digest)
        or not structure_matches()
    ):
        raise PresentationSourceChanged("Presentation depth source changed")

@dataclass(frozen=True, slots=True, eq=False)
class _CurveSource:
    key: str
    curve: CurveData
    metadata: CurveMetadata
    values: np.ndarray
    version: int
    state: CalculationState
    digest: tuple[str, tuple[int, ...], str]


@dataclass(frozen=True, slots=True, eq=False)
class PresentationMeasurementSource:
    """Depth and exact current curve source signatures, not copied measurements."""

    depth: PresentationDepthSource
    _curves: tuple[_CurveSource, ...] = field(repr=False)

    @property
    def curve_keys(self) -> tuple[str, ...]:
        return tuple(item.key for item in self._curves)


def _capture_curve(key: str, curve: CurveData, shape: tuple[int, ...]) -> _CurveSource:
    # Retain identity and version before reading bytes, so a replacement during
    # hashing cannot be paired with a later version of the measurement.
    metadata, values, version, state = (
        curve.metadata, curve.values, curve.version, curve.state,
    )
    digest = _numeric_array_digest(values)
    if digest[1] != shape:
        raise PresentationSourceChanged("Presentation curve does not align with the depth axis")
    return _CurveSource(key, curve, metadata, values, version, state, digest)


def capture_presentation_measurement_source(
    session: ProjectSession, report: HydrocarbonInterpretationReport,
) -> PresentationMeasurementSource:
    """Capture the entire current curve manifest without copying large arrays.

    Conservatively include every curve: a later renderer or derived report can
    depend on a channel that is not itself selected for display. This is a
    freshness guard after preparation, not a measurement eligibility policy.
    The caller still must establish report freshness and export permissions.
    """
    depth = capture_presentation_depth_source(session, report)
    entries = tuple(depth._dataset.curves.items())
    source = PresentationMeasurementSource(
        depth,
        tuple(_capture_curve(key, curve, depth._digest[1]) for key, curve in entries),
    )
    validate_presentation_measurement_source(session, report, source)
    return source


def validate_presentation_measurement_source(
    session: ProjectSession, report: HydrocarbonInterpretationReport,
    source: PresentationMeasurementSource,
) -> None:
    """Reject changed curve identity, metadata, state, version or exact bytes.

    This check is not a lock against concurrent writers; callers must use
    stable inputs while rendering and revalidate before publication.
    """
    if not isinstance(source, PresentationMeasurementSource):
        raise PresentationSourceChanged("A captured presentation measurement source is required")
    validate_presentation_depth_source(session, report, source.depth)
    dataset = source.depth._dataset

    def structure_matches() -> bool:
        if tuple(dataset.curves) != source.curve_keys:
            return False
        for item in source._curves:
            curve = dataset.curves.get(item.key)
            if (
                curve is not item.curve
                or curve.metadata is not item.metadata
                or curve.values is not item.values
                or curve.version != item.version
                or curve.state is not item.state
            ):
                return False
        return True

    if not structure_matches():
        raise PresentationSourceChanged("Presentation curve manifest or metadata changed")
    for item in source._curves:
        if _numeric_array_digest(item.values) != item.digest:
            raise PresentationSourceChanged(f"Presentation curve values changed: {item.key}")
    # Catch a replaced axis or curve during the potentially long byte scans.
    validate_presentation_depth_source(session, report, source.depth)
    if not structure_matches():
        raise PresentationSourceChanged("Presentation curve manifest or metadata changed")

