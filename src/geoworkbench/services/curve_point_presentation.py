from collections.abc import Iterable

from geoworkbench.services.gas_curve_presentation import uses_gas_point_presentation

PRESSURE_OBSERVATION_PREFIX = "observation:geomechanics.formation-pressure:1:"
PRESSURE_OBSERVATION_CURVES = frozenset({"GEO_POBS_MDT", "GEO_POBS_RFT", "GEO_POBS_DST"})


def uses_curve_point_presentation(identifiers: Iterable[object]) -> bool:
    names = tuple(identifiers)
    return uses_gas_point_presentation(names) or any(
        isinstance(name, str) and name.strip().upper() in PRESSURE_OBSERVATION_CURVES
        for name in names
    )
