from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class IntegrityTestObservation:
    """One recorded stage of a borehole integrity or leak-off test."""

    test_id: str
    test_type: str
    stage: str
    tvd_m: float
    datum: str
    pressure: float
    unit: str
    basis: str
    pressure_location: str
    date: str
    quality: str
    source: str
    pressure_mpa: float
