"""Archie exact-row data-only contract, independent of GUI and real LAS."""
from decimal import Decimal
from math import nan
import numpy as np
import pytest

from geoworkbench.services.gis_archie_profile import (
    ArchieCoefficients, ArchieInputRow, ArchieRowStatus, evaluate_archie_rows,
)
from geoworkbench.services.petrophysical_reference_models import PetrophysicalQuality


def _evaluate(rows, **changes):
    params = dict(
        reviewer="Independent interpreter", applicability_reference="Synthetic clean formation only",
        porosity_source="Synthetic phi v/v", resistivity_source="Synthetic Rt ohm.m",
        water_resistivity_reference="Synthetic Rw at temperature",
        formation_water_resistivity_ohm_m=0.1, tortuosity_factor=1.0,
        cementation_exponent=2.0, saturation_exponent=2.0,
    )
    params.update(changes)
    return evaluate_archie_rows(rows, **params)


def test_exact_md_rows_missing_and_unclipped_qc():
    rows = (
        ArchieInputRow(2, 102.0, 0.2, 10.0),
        ArchieInputRow(3, 103.0, None, 10.0),
        ArchieInputRow(4, 104.0, 0.1, 0.2),
        ArchieInputRow(5, 105.0, nan, 10.0),
    )
    profile = _evaluate(rows)
    assert profile.method_id == "archie-water-saturation-1"
    assert profile.coefficients == ArchieCoefficients(
        formation_water_resistivity_ohm_m=0.1,
        tortuosity_factor=1.0,
        cementation_exponent=2.0,
        saturation_exponent=2.0,
    )
    assert profile.md_bounds == (102.0, 105.0)
    assert [r.sample_index for r in profile.rows] == [2, 3, 4, 5]
    assert [r.status for r in profile.rows] == [
        ArchieRowStatus.ESTIMATED, ArchieRowStatus.MISSING_INPUT,
        ArchieRowStatus.ESTIMATED, ArchieRowStatus.INVALID_INPUT,
    ]
    assert profile.rows[0].estimate.value == pytest.approx(0.5)
    assert profile.rows[1].estimate is None
    assert profile.rows[2].estimate.value > 1
    assert profile.rows[2].estimate.quality is PetrophysicalQuality.OUTSIDE_PHYSICAL_RANGE
    assert profile.rows[3].issue
    assert rows[0].porosity_fraction == 0.2


def test_descending_md_preserves_order_without_resampling():
    profile = _evaluate((ArchieInputRow(1, 105.0, 0.2, 10),
                         ArchieInputRow(2, 103.0, 0.2, 10)))
    assert profile.md_bounds == (103.0, 105.0)
    assert [r.md_m for r in profile.rows] == [105.0, 103.0]


@pytest.mark.parametrize("rows", [
    (), (ArchieInputRow(1, 100.0, 0.2, 10), ArchieInputRow(1, 101.0, 0.2, 10)),
    (ArchieInputRow(1, 100.0, 0.2, 10), ArchieInputRow(2, 100.0, 0.2, 10)),
    (ArchieInputRow(1, 100.0, 0.2, 10), ArchieInputRow(2, 102.0, 0.2, 10),
     ArchieInputRow(3, 101.0, 0.2, 10)),
    (ArchieInputRow(1, nan, 0.2, 10),),
])
def test_invalid_axis_and_rows_fail_closed(rows):
    with pytest.raises(ValueError):
        _evaluate(rows)


@pytest.mark.parametrize("change", [
    {"reviewer": " "}, {"applicability_reference": ""},
    {"porosity_source": ""}, {"resistivity_source": ""},
    {"water_resistivity_reference": ""}, {"formation_water_resistivity_ohm_m": 0},
    {"tortuosity_factor": 0}, {"cementation_exponent": 0},
    {"saturation_exponent": 0}, {"max_rows": 0},
])
def test_evidence_coefficients_and_budget_required(change):
    with pytest.raises(ValueError):
        _evaluate((ArchieInputRow(0, 100.0, None, None),), **change)


def test_row_budget_does_not_truncate():
    with pytest.raises(ValueError):
        _evaluate((ArchieInputRow(0, 100.0, 0.2, 10),
                   ArchieInputRow(1, 101.0, 0.2, 10)), max_rows=1)


@pytest.mark.parametrize("coefficients", [
    dict(formation_water_resistivity_ohm_m=0.22, tortuosity_factor=1.4,
         cementation_exponent=1.8, saturation_exponent=2.5),
    dict(formation_water_resistivity_ohm_m=0.05, tortuosity_factor=0.8,
         cementation_exponent=2.3, saturation_exponent=1.7),
])
def test_profile_stores_exact_calculation_parameters_for_audit(coefficients):
    row = (ArchieInputRow(1, 100.0, 0.2, 10.0),)
    profile = _evaluate(row, **coefficients)
    assert profile.coefficients == ArchieCoefficients(**coefficients)
    direct = profile.rows[0].estimate
    assert direct is not None
    assert dict(direct.parameters)["formation_water_resistivity_ohm_m"] == coefficients[
        "formation_water_resistivity_ohm_m"
    ]
    assert dict(direct.parameters)["saturation_exponent"] == coefficients["saturation_exponent"]


@pytest.mark.parametrize(("phi", "rt", "issue"), (
    (None, 10.0, "missing_phi"),
    (0.2, None, "missing_rt"),
    (None, None, "missing_phi_rt"),
))
def test_missing_archie_input_identifies_unavailable_channel(phi, rt, issue):
    row = ArchieInputRow(7, 123.45, phi, rt)
    profile = _evaluate((row,))
    result, = profile.rows
    assert result.sample_index == 7
    assert result.md_m == 123.45
    assert result.status is ArchieRowStatus.MISSING_INPUT
    assert result.estimate is None
    assert result.issue == issue


@pytest.mark.parametrize(("raw_depths", "expected"), (
    (("9.25", "10.125", "100.5"), (9.25, 10.125, 100.5)),
    (("100.5", "10.125", "9.25"), (100.5, 10.125, 9.25)),
    ((Decimal("9.25"), 10, "100.5"), (9.25, 10.0, 100.5)),
    (("100.5", 10, Decimal("9.25")), (100.5, 10.0, 9.25)),
))
def test_profile_bounds_use_validated_md_even_with_mixed_legacy_inputs(raw_depths, expected):
    rows = (
        ArchieInputRow(2, raw_depths[0], None, 10.0),
        ArchieInputRow(3, raw_depths[1], 0.2, 10.0),
        ArchieInputRow(4, raw_depths[2], 0.2, -1.0),
    )
    profile = _evaluate(rows)
    assert profile.md_bounds == (min(expected), max(expected))
    assert all(type(md) is float for md in profile.md_bounds)
    assert tuple(row.md_m for row in profile.rows) == expected
    assert tuple(row.sample_index for row in profile.rows) == (2, 3, 4)
    assert tuple(row.status for row in profile.rows) == (
        ArchieRowStatus.MISSING_INPUT, ArchieRowStatus.ESTIMATED, ArchieRowStatus.INVALID_INPUT,
    )
    assert profile.rows[1].estimate.value == pytest.approx(0.5)
    assert tuple(row.md_m for row in rows) == raw_depths


@pytest.mark.parametrize("raw_md", ("123.125", Decimal("123.125")))
def test_single_missing_row_has_numeric_exact_md_bounds(raw_md):
    profile = _evaluate((ArchieInputRow(7, raw_md, None, None),))
    assert profile.md_bounds == (123.125, 123.125)
    assert all(type(md) is float for md in profile.md_bounds)
    assert profile.rows[0].md_m == 123.125
    assert profile.rows[0].status is ArchieRowStatus.MISSING_INPUT


@pytest.mark.parametrize("raw_depths", (
    ("9.25", Decimal("9.25")),
    ("9.25", 100, "10.125"),
    ("9.25", "nan"),
    ("9.25", "inf"),
    ("9.25", "invalid"),
    ("9.25", True),
))
def test_normalized_md_validation_still_rejects_bad_axes(raw_depths):
    rows = tuple(ArchieInputRow(i, md, 0.2, 10.0) for i, md in enumerate(raw_depths))
    with pytest.raises(ValueError):
        _evaluate(rows)


@pytest.mark.parametrize("md", (np.bool_(False), np.bool_(True)))
def test_numpy_boolean_md_rejected_even_for_missing_row(md):
    with pytest.raises(ValueError, match="Finite MD required"):
        _evaluate((ArchieInputRow(0, md, None, None),))


@pytest.mark.parametrize(("phi", "rt", "field"), (
    (np.bool_(True), 10., "porosity_fraction"),
    (0.2, np.bool_(True), "true_resistivity_ohm_m"),
))
def test_numpy_boolean_archie_input_is_invalid_not_an_estimate(phi, rt, field):
    profile = _evaluate((ArchieInputRow(0, np.float64(100.), phi, rt),))
    row, = profile.rows
    assert row.md_m == 100.
    assert row.status is ArchieRowStatus.INVALID_INPUT
    assert row.estimate is None
    assert row.issue == f"{field} must be a finite numeric measurement"


@pytest.mark.parametrize("field", (
    "formation_water_resistivity_ohm_m", "tortuosity_factor",
    "cementation_exponent", "saturation_exponent",
))
def test_numpy_boolean_coefficients_rejected_even_when_all_rows_missing(field):
    with pytest.raises(ValueError, match=f"{field} must be a finite numeric measurement"):
        _evaluate((ArchieInputRow(0, 100., None, None),), **{field: np.bool_(True)})


@pytest.mark.parametrize("imaginary", (0., 2.))
@pytest.mark.parametrize("make_complex", (complex, np.complex64, np.complex128))
def test_complex_md_and_measurements_cannot_become_real_archie_rows(make_complex, imaginary):
    md = make_complex(complex(100., imaginary))
    with pytest.raises(ValueError, match="Finite MD required"):
        _evaluate((ArchieInputRow(0, md, None, None),))
    rt = make_complex(complex(10., imaginary))
    profile = _evaluate((ArchieInputRow(0, 100., 0.2, rt),))
    row, = profile.rows
    assert row.status is ArchieRowStatus.INVALID_INPUT
    assert row.estimate is None
    assert row.issue == "true_resistivity_ohm_m must be a finite numeric measurement"


@pytest.mark.parametrize("wrap", (np.array, lambda value: np.array([value])))
def test_archie_array_inputs_do_not_become_scalar_rows_or_coefficients(wrap):
    with pytest.raises(ValueError, match="Finite MD required"):
        _evaluate((ArchieInputRow(0, wrap(100.), None, None),))
    with pytest.raises(ValueError, match="tortuosity_factor must be a finite numeric measurement"):
        _evaluate((ArchieInputRow(0, 100., None, None),), tortuosity_factor=wrap(True))
    result = _evaluate((ArchieInputRow(0, 100., wrap(True), 10.),))
    row, = result.rows
    assert row.status is ArchieRowStatus.INVALID_INPUT
    assert row.estimate is None
    assert row.issue == "porosity_fraction must be a finite numeric measurement"
