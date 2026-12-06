from dataclasses import replace

import numpy as np
import pytest

from geoworkbench.domain.depth_interval import DepthInterval
from geoworkbench.domain.models import (
    Dataset, DatasetIndex, DatasetKind, DepthDomain, IndexRole, IndexType, Project, Well,
)
from geoworkbench.project.session import ProjectSession
from geoworkbench.services.hydrocarbon_interpretation import (
    build_hydrocarbon_interpretation_report,
)
from geoworkbench.services.interpretation_presentation_source import (
    PresentationSourceChanged,
    capture_presentation_depth_source,
    validate_presentation_depth_source,
)


def _session(domain=DepthDomain.MD, values=(100., 101., 102.)):
    dataset = Dataset("dataset-a", "GTI", DatasetKind.GTI, domain, np.array(values))
    well = Well("well-a", "Well A", {dataset.dataset_id: dataset})
    session = ProjectSession(Project("project-a", "Project", wells={well.well_id: well}),
                             well.well_id, dataset.dataset_id)
    return session, dataset


@pytest.mark.parametrize("domain", (DepthDomain.MD, DepthDomain.TVD, DepthDomain.TVDSS))
@pytest.mark.parametrize("values", ((100., 101., 102.), (102., 101., 100.)))
def test_source_preserves_exact_depth_domain_and_direction(domain, values):
    session, dataset = _session(domain, values)
    report = build_hydrocarbon_interpretation_report(session)
    source = capture_presentation_depth_source(session, report)
    validate_presentation_depth_source(session, report, source)
    assert source.well_id == "well-a"
    assert source.dataset_id == "dataset-a"
    assert source.axis_id == dataset.active_index_id
    assert source.axis_type.value == domain.value
    assert source.depth_unit == report.depth_unit
    np.testing.assert_array_equal(dataset.depth, values)


def test_shifted_axis_and_non_metre_units_keep_their_own_identity():
    session, dataset = _session()
    axis = DatasetIndex("shifted-md", "MD_LAG", IndexType.MD, IndexRole.DEPTH,
                        "ft", np.array([101., 102., 103.]), evidence=("lag correction",))
    dataset.add_index(axis, make_active=True)
    report = build_hydrocarbon_interpretation_report(session)
    source = capture_presentation_depth_source(session, report)
    assert source.axis_id == "shifted-md"
    assert source.depth_unit == "ft"
    validate_presentation_depth_source(session, report, source)


@pytest.mark.parametrize("change", (
    "axis_values", "legacy_values", "axis_replacement", "depth_replacement",
    "axis_metadata", "axis_id", "dataset_replacement", "well_replacement",
    "project_replacement", "report_replacement", "signed_zero", "nan_payload",
))
def test_changed_source_rejected_even_with_same_ids(change):
    session, dataset = _session(values=(0., 1., np.nan, 3.))
    # Independently stored legacy depth must also remain exact.
    dataset.depth = dataset.depth.copy()
    report = build_hydrocarbon_interpretation_report(session)
    source = capture_presentation_depth_source(session, report)
    axis = dataset.active_index
    if change == "axis_values":
        axis.values[1] = 1.5
    elif change == "legacy_values":
        dataset.depth[1] = 1.5
    elif change == "axis_replacement":
        dataset.indexes[axis.index_id] = replace(axis)
    elif change == "depth_replacement":
        dataset.depth = dataset.depth.copy()
    elif change == "axis_metadata":
        axis.evidence = (*axis.evidence, "changed")
    elif change == "axis_id":
        dataset.add_index(DatasetIndex("alternate", "MD2", IndexType.MD,
                          IndexRole.DEPTH, "m", axis.values), make_active=True)
    elif change == "dataset_replacement":
        session.project.wells["well-a"].datasets["dataset-a"] = replace(dataset)
    elif change == "well_replacement":
        session.project.wells["well-a"] = replace(session.project.wells["well-a"])
    elif change == "project_replacement":
        session.project = replace(session.project)
    elif change == "report_replacement":
        report = replace(report)
    elif change == "signed_zero":
        axis.values[0] = -0.
    else:
        axis.values.view(np.uint64)[2] = np.uint64(0x7ff8000000000051)
    with pytest.raises(PresentationSourceChanged):
        validate_presentation_depth_source(session, report, source)


def test_divergent_legacy_depth_is_not_a_valid_source():
    session, dataset = _session()
    report = build_hydrocarbon_interpretation_report(session)
    dataset.depth = dataset.depth.copy()
    dataset.depth[0] = 99.
    with pytest.raises(PresentationSourceChanged, match="disagree"):
        capture_presentation_depth_source(session, report)


@pytest.mark.parametrize("changes", (
    {"depth_axis_id": None}, {"depth_unit": "ft"},
    {"dataset_id": "other"}, {"well_name": "Other"},
))
def test_report_must_identify_current_source(changes):
    session, _ = _session()
    report = replace(build_hydrocarbon_interpretation_report(session), **changes)
    with pytest.raises(PresentationSourceChanged):
        capture_presentation_depth_source(session, report)


def test_invalid_report_interval_cannot_be_captured():
    session, _ = _session()
    report = replace(build_hydrocarbon_interpretation_report(session),
                     analysis_depth_interval=DepthInterval(99., 101.))
    with pytest.raises(ValueError):
        capture_presentation_depth_source(session, report)


def test_time_axis_is_not_a_depth_source():
    session, _ = _session(DepthDomain.TIME)
    report = build_hydrocarbon_interpretation_report(session)
    with pytest.raises(PresentationSourceChanged):
        capture_presentation_depth_source(session, report)
