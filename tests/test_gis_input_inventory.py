from dataclasses import FrozenInstanceError, replace

import numpy as np
import pytest

from geoworkbench.domain.models import (
    CalculationState, CurveData, CurveMetadata, Dataset, DatasetKind, DepthDomain,
    IndexType,
)
from geoworkbench.services import gis_input_inventory as inventory_module
from geoworkbench.services.gis_input_inventory import (
    GisInventoryCancelled, inventory_gis_inputs,
)
from geoworkbench.services.semantic_channels import SemanticChannelDictionary
from geoworkbench.services.uom_dictionary import QuantityClass


def _dataset(mnemonic="GR", unit="API"):
    binding = SemanticChannelDictionary().resolve(mnemonic, unit=unit)
    curve = CurveData(CurveMetadata(
        "curve-1", mnemonic, binding.canonical_mnemonic, unit, "Source curve",
        "original-run-1", "source:las", binding,
    ), np.array([10.0, np.nan, 30.0]))
    return Dataset(
        "gis-1", "GIS", DatasetKind.GIS, DepthDomain.MD,
        np.array([100.0, 101.0, 102.0]), curves={mnemonic: curve},
    )


@pytest.mark.parametrize("mnemonic,unit", [
    ("GR", "API"), ("RHOB", "g/cm3"), ("NPHI", "%"),
    ("DT", "us/ft"), ("RT", "ohm.m"),
])
def test_inventory_preserves_source_and_counts_actual_samples(mnemonic, unit):
    dataset = _dataset(mnemonic, unit)
    curve = dataset.curves[mnemonic]
    depths = dataset.active_index.values
    values = curve.values
    before = values.copy()
    snapshot = inventory_gis_inputs(dataset)
    row = snapshot.curves[0]
    assert snapshot.axis_issues == row.issues == ()
    assert row.source_dataset_id == "original-run-1"
    assert row.unit == unit
    assert row.finite_sample_count == 2
    assert row.sample_md_bounds == (100.0, 102.0)
    assert dataset.active_index.values is depths and curve.values is values
    np.testing.assert_array_equal(values, before)
    assert row.version == curve.version
    assert row.semantic_confidence == curve.metadata.semantic.confidence
    assert row.semantic_evidence == curve.metadata.semantic.evidence
    assert snapshot.axis_confidence == dataset.active_index.confidence
    assert snapshot.axis_evidence == dataset.active_index.evidence
    with pytest.raises(FrozenInstanceError):
        row.unit = "changed"


@pytest.mark.parametrize("change,issue", [
    ({"unit": "psi"}, "unit_quantity_conflict"),
    ({"unit": "vendor-ticks"}, "unknown_unit"),
    ({"semantic": None}, "unverified_semantics"),
    ({"provenance": ""}, "missing_source_provenance"),
    ({"curve_id": ""}, "missing_curve_id"),
    ({"curve_id": "  \t"}, "missing_curve_id"),
    ({"original_mnemonic": "RT"}, "semantic_mnemonic_changed"),
    ({"canonical_mnemonic": "RT"}, "semantic_mnemonic_changed"),
])
def test_changed_metadata_does_not_silently_revalidate_saved_binding(change, issue):
    dataset = _dataset()
    curve = dataset.curves["GR"]
    curve.metadata = replace(curve.metadata, **change)
    assert issue in inventory_gis_inputs(dataset).curves[0].issues


def test_semantic_quantity_and_current_state_are_checked_independently():
    dataset = _dataset()
    curve = dataset.curves["GR"]
    curve.metadata = replace(curve.metadata, semantic=replace(
        curve.metadata.semantic, quantity_class=QuantityClass.PRESSURE,
    ))
    curve.state = CalculationState.STALE
    assert {"semantic_quantity_conflict", "curve_not_current"}.issubset(
        inventory_gis_inputs(dataset).curves[0].issues
    )


@pytest.mark.parametrize("depths,issue", [
    ([100.0, 100.0, 102.0], "ambiguous_depth_order"),
    ([100.0, 102.0, 101.0], "ambiguous_depth_order"),
    ([100.0, np.nan, 102.0], "invalid_depth_samples"),
])
def test_unverified_depth_samples_never_produce_md_bounds(depths, issue):
    dataset = _dataset()
    dataset.active_index.values = np.array(depths)
    snapshot = inventory_gis_inputs(dataset)
    assert issue in snapshot.axis_issues
    assert snapshot.curves[0].sample_md_bounds is None


@pytest.mark.parametrize("kind,unit", [(IndexType.TVD, "m"), (IndexType.MD, "ft")])
def test_non_metre_md_axis_is_not_implicitly_correlated(kind, unit):
    dataset = _dataset()
    dataset.active_index.index_type = kind
    dataset.active_index.unit = unit
    snapshot = inventory_gis_inputs(dataset)
    assert "unverified_metre_md_alignment" in snapshot.axis_issues
    assert snapshot.curves[0].sample_md_bounds is None


def test_lag_axis_and_non_gis_dataset_are_explicitly_unverified():
    dataset = _dataset()
    dataset.headers["LAG_PROFILE_ID"] = "lag-1"
    dataset.kind = DatasetKind.GTI
    snapshot = inventory_gis_inputs(dataset)
    assert set(snapshot.axis_issues) == {"dataset_not_gis", "unverified_metre_md_alignment"}


def test_descending_axis_and_empty_dataset_keep_source_order():
    dataset = _dataset()
    dataset.active_index.values = np.array([102.0, 101.0, 100.0])
    assert inventory_gis_inputs(dataset).axis_issues == ()
    assert inventory_gis_inputs(dataset).curves[0].sample_md_bounds == (100.0, 102.0)
    np.testing.assert_array_equal(dataset.active_index.values, [102, 101, 100])
    dataset.curves.clear()
    assert inventory_gis_inputs(dataset).curves == ()


@pytest.mark.parametrize("values,issue", [
    (np.array([1.0]), "invalid_curve_samples"),
    (np.zeros((3, 1)), "invalid_curve_samples"),
    (np.array(["1", "2", "3"]), "invalid_curve_samples"),
    (np.array([np.nan, np.inf, -np.inf]), "no_finite_paired_samples"),
])
def test_unusable_curve_arrays_are_reported_without_coercion(values, issue):
    dataset = _dataset()
    dataset.curves["GR"].values = values
    row = inventory_gis_inputs(dataset).curves[0]
    assert issue in row.issues
    assert row.sample_md_bounds is None
    assert row.finite_sample_count == 0


def test_gas_curve_is_not_a_gis_input_merely_because_it_has_a_binding():
    row = inventory_gis_inputs(_dataset("C1", "%")).curves[0]
    assert "unsupported_gis_family" in row.issues


@pytest.mark.parametrize("relative_path,count,bounds,sonic_issues", [
    ("las/1.2/sample.las", 3, (1669.75, 1670.0), ()),
    ("las/2.0/sample_2.0.las", 3, (1669.75, 1670.0), ()),
    ("las/2.0/sample_2.0_wrapped.las", 2, (909.875, 910.0), ("no_finite_paired_samples",)),
])
def test_real_las_inventory_preserves_source_with_recognized_sonic_unit(
    relative_path, count, bounds, sonic_issues,
):
    from geoworkbench.data.las_adapter import import_las_with_report
    from tools.fetch_external_format_fixtures import CORPUS

    source = CORPUS / relative_path
    original = source.read_bytes()
    imported = import_las_with_report(source, DatasetKind.GIS)
    dataset = imported.dataset
    before = {key: curve.values.copy() for key, curve in dataset.curves.items()}
    inventory = inventory_gis_inputs(dataset)
    rows = {row.original_mnemonic: row for row in inventory.curves}
    assert inventory.axis_issues == ()
    assert rows["NPHI"].issues == ()
    assert rows["NPHI"].finite_sample_count == count
    assert rows["NPHI"].sample_md_bounds == bounds
    assert rows["DT"].unit == "US/M"
    assert rows["DT"].issues == sonic_issues
    assert imported.source_document.to_bytes() == source.read_bytes() == original
    for key, values in before.items():
        np.testing.assert_array_equal(dataset.curves[key].values, values)


def test_large_inventory_uses_bounded_finite_masks(monkeypatch):
    dataset = _dataset()
    rows = 150_005
    depths = np.arange(200.0, 200.0 + rows)
    values = np.zeros(rows)
    values[[65_535, 65_536, rows - 1]] = np.nan
    dataset.active_index.values = depths
    dataset.depth = depths
    dataset.curves["GR"].values = values
    observed_sizes = []
    original_isfinite = np.isfinite

    def bounded_isfinite(value, *args, **kwargs):
        size = np.asarray(value).size
        observed_sizes.append(size)
        assert size <= 65_536, "GIS inventory must not materialize full-size finite masks"
        return original_isfinite(value, *args, **kwargs)

    monkeypatch.setattr(inventory_module.np, "isfinite", bounded_isfinite)
    result = inventory_gis_inputs(dataset)
    row, = result.curves
    assert result.axis_issues == row.issues == ()
    assert row.finite_sample_count == rows - 3
    assert row.sample_md_bounds == (200.0, 200.0 + rows - 2)
    assert observed_sizes and max(observed_sizes) <= 65_536
    assert dataset.active_index.values is depths
    assert dataset.curves["GR"].values is values
    assert values[0] == 0.0


@pytest.mark.parametrize("direction", [1, -1])
def test_large_inventory_detects_duplicate_md_at_chunk_boundary(direction):
    dataset = _dataset()
    rows = 65_538
    depths = np.arange(rows, dtype=float)
    if direction == -1:
        depths = depths[::-1].copy()
    depths[65_536] = depths[65_535]
    dataset.active_index.values = depths
    dataset.depth = depths
    dataset.curves["GR"].values = np.zeros(rows)
    result = inventory_gis_inputs(dataset)
    assert result.axis_issues == ("ambiguous_depth_order",)
    row, = result.curves
    assert row.finite_sample_count == rows
    assert row.sample_md_bounds is None


def test_large_inventory_rejects_nonfinite_md_without_discarding_finite_pair_count():
    dataset = _dataset()
    rows = 65_538
    depths = np.arange(rows, dtype=float)
    depths[65_536] = np.nan
    dataset.active_index.values = depths
    dataset.depth = depths
    dataset.curves["GR"].values = np.zeros(rows)
    result = inventory_gis_inputs(dataset)
    assert "invalid_depth_samples" in result.axis_issues
    assert "ambiguous_depth_order" not in result.axis_issues
    row, = result.curves
    assert row.finite_sample_count == rows - 1
    assert row.sample_md_bounds is None


def test_inventory_cancel_stops_within_large_md_axis_without_returning_rows():
    dataset = _dataset()
    rows = 150_000
    depths = np.arange(rows, dtype=float)
    dataset.active_index.values = depths
    dataset.depth = depths
    dataset.curves["GR"].values = np.ones(rows)
    calls = []

    def cancelled():
        calls.append(True)
        # First entry check, first MD chunk, then second MD chunk.
        return len(calls) >= 3

    with pytest.raises(GisInventoryCancelled):
        inventory_gis_inputs(dataset, cancelled=cancelled)
    assert len(calls) == 3
    assert dataset.active_index.values is depths


def test_inventory_cancel_stops_between_large_curve_chunks(monkeypatch):
    dataset = _dataset()
    rows = 150_000
    depths = np.arange(rows, dtype=float)
    values = np.zeros(rows)
    dataset.active_index.values = depths
    dataset.depth = depths
    dataset.curves["GR"].values = values
    started = []
    curve_polls = []
    original = inventory_module._paired_sample_stats

    def instrumented(*args, **kwargs):
        started.append(True)
        return original(*args, **kwargs)

    monkeypatch.setattr(inventory_module, "_paired_sample_stats", instrumented)

    def cancelled():
        if started:
            curve_polls.append(True)
            return len(curve_polls) >= 2
        return False

    with pytest.raises(GisInventoryCancelled):
        inventory_gis_inputs(dataset, cancelled=cancelled)
    assert started and len(curve_polls) == 2
    assert dataset.curves["GR"].values is values
    assert dataset.active_index.values is depths


@pytest.mark.parametrize("reverse", (False, True))
def test_duplicate_curve_ids_flag_all_occurrences_without_losing_sample_counts(reverse):
    dataset = _dataset()
    first = dataset.curves["GR"]
    second = replace(first, values=np.array([15., 20., 25.]))
    independent = replace(first, metadata=replace(first.metadata, curve_id="independent"))
    entries = [("GR", first), ("other", second), ("independent", independent)]
    dataset.curves = dict(reversed(entries) if reverse else entries)
    before = {key: curve.values.copy() for key, curve in dataset.curves.items()}
    rows = {row.curve_key: row for row in inventory_gis_inputs(dataset).curves}
    assert rows["GR"].issues == rows["other"].issues == ("duplicate_curve_id",)
    assert rows["GR"].finite_sample_count == 2
    assert rows["other"].finite_sample_count == 3
    assert rows["independent"].issues == ()
    for key, curve in dataset.curves.items():
        np.testing.assert_array_equal(curve.values, before[key])
