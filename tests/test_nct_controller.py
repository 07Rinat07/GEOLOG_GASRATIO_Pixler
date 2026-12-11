import json

import numpy as np
import pytest

from geoworkbench.domain.models import (
    Dataset,
    DatasetIndex,
    DatasetKind,
    DepthDomain,
    IndexRole,
    IndexType,
)
from geoworkbench.project.nct_controller import (
    NctCalculationController,
    NctExclusion,
    NctExclusionReason,
)
from geoworkbench.project.session import ProjectSession
from geoworkbench.storage.atomic_json import save_project
from geoworkbench.storage.project_codec import load_project


def make_controller() -> NctCalculationController:
    dataset = Dataset(
        "dataset",
        "Well",
        DatasetKind.GTI,
        DepthDomain.MD,
        np.array([1000.0, 1100.0, 1200.0, 1300.0]),
    )
    dataset.upsert_curve(
        "DEXPC",
        np.array([1.0, 1.1, 1.2, 0.9]),
        unit="dimensionless",
        provenance="calculation:dexp",
    )
    session = ProjectSession()
    session.add_dataset(dataset)
    session.dirty = False
    return NctCalculationController(session)


def test_nct_controller_creates_trend_and_deviation_curves() -> None:
    controller = make_controller()

    result = controller.calculate(1000.0, 1200.0)

    dataset = controller.session.current_dataset
    assert dataset is not None
    np.testing.assert_allclose(dataset.curve_by_mnemonic("NCT").values, result.trend)
    np.testing.assert_allclose(
        dataset.curve_by_mnemonic("DEXPC_NCT").values, result.deviation, atol=1e-12
    )
    assert result.deviation[-1] < 0.0
    np.testing.assert_array_equal(dataset.curve_by_mnemonic("NCT_QC").values, [1, 1, 1, 3])
    assert dataset.curve_by_mnemonic("NCT").metadata.provenance.startswith(
        "calculation:nct.linear:v2:"
    )
    assert controller.session.dirty is True


def test_recalibration_updates_source_record_and_retains_curve_ids(tmp_path) -> None:
    controller = make_controller()
    dataset = controller.session.current_dataset
    assert dataset is not None
    controller.calculate(1000.0, 1200.0)
    nct = dataset.curve_by_mnemonic("NCT")
    original_id = nct.metadata.curve_id
    original_source = dataset.curve_by_mnemonic("DEXPC")
    mode = dataset.upsert_curve(
        "DRILL_MODE",
        np.array([1.0, 3.0, 1.0, 1.0]),
        unit="code",
        provenance="calculation:drilling-mode:1.0",
    )

    result = controller.calculate(
        1000.0,
        1300.0,
        minimum_points=2,
        exclude_not_drilling=True,
        exclusions=(NctExclusion(1295.0, 1300.0, NctExclusionReason.BIT),),
    )

    assert result.calibration_points == 2
    assert result.excluded_points == 2
    np.testing.assert_array_equal(dataset.curve_by_mnemonic("NCT_QC").values, [1, 4, 1, 4])
    assert nct.metadata.curve_id == original_id
    assert nct.version == 2
    payload = json.loads(nct.metadata.provenance.removeprefix("calculation:nct.linear:v2:"))
    assert payload["exclusions"] == [[1295.0, 1300.0, "bit"]]
    assert payload["drilling_mode"]["id"] == mode.metadata.curve_id
    assert payload["drilling_mode"]["version"] == 1
    assert payload["drilling_mode"]["excluded_code"] == 3
    assert len(payload["drilling_mode"]["samples_sha256"]) == 64
    assert payload["source_curve"]["id"] == original_source.metadata.curve_id
    np.testing.assert_array_equal(original_source.values, [1.0, 1.1, 1.2, 0.9])

    path = tmp_path / "nct.geolog.json"
    save_project(controller.session.project, path)
    well = load_project(path).wells[controller.session.current_well_id]
    reloaded = well.datasets[dataset.dataset_id]
    assert reloaded.curve_by_mnemonic("NCT").metadata.provenance == nct.metadata.provenance
    np.testing.assert_array_equal(reloaded.curve_by_mnemonic("NCT_QC").values, [1, 4, 1, 4])


def test_nct_controller_keeps_original_curves_when_qc_output_name_is_taken() -> None:
    controller = make_controller()
    dataset = controller.session.current_dataset
    assert dataset is not None
    source = dataset.upsert_curve("NCT_QC", np.array([20.0] * 4), provenance="las:original")

    with pytest.raises(ValueError, match="NCT_QC"):
        controller.calculate(1000.0, 1200.0)

    assert controller.session.dirty is False
    assert dataset.curve_by_mnemonic("NCT") is None
    assert source.version == 1
    np.testing.assert_array_equal(source.values, [20.0] * 4)


def test_nct_controller_rejects_time_axis_even_when_dataset_retains_legacy_depth() -> None:
    controller = make_controller()
    dataset = controller.session.current_dataset
    assert dataset is not None
    dataset.add_index(
        DatasetIndex("time", "TIME", IndexType.RELATIVE_TIME, IndexRole.TIME, "s", np.arange(4)),
        make_active=True,
    )

    with pytest.raises(ValueError, match="глубинную ось"):
        controller.calculate(1000.0, 1200.0)

    assert controller.session.dirty is False
    assert dataset.curve_by_mnemonic("NCT") is None
