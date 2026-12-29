"""Presentation labels must distinguish a method result from an authored observation."""
from dataclasses import replace

import pytest

from geoworkbench.domain.models import IndexType
from geoworkbench.printing.interpretation_presentation_object_text import presentation_object_text
from geoworkbench.services.interpretation_presentation_intervals import PresentationReportInterval


@pytest.mark.parametrize(("language", "strength", "channel", "phase"), (
    ("ru", "Выраженная аномалия", "Нормализованный суммарный газ", "жидкая УВ-фаза"),
    ("kk", "Айқын аномалия", "Нормаланған жиынтық газ", "сұйық КС фазасы"),
    ("en", "Strong anomaly", "Normalized total gas", "liquid hydrocarbon phase"),
))
def test_presented_strength_and_phase_are_separate(language, strength, channel, phase):
    interval = PresentationReportInterval(
        "candidate:0", "method_candidate", 100., 101., "high",
        primary_mnemonic="NORMALIZED_TOTAL_GAS", sample_count=5, max_robust_z=9.83,
        fluid_hypothesis="probable_liquid_hydrocarbons",
    )
    summary, card = presentation_object_text(interval, "m", IndexType.MD, language)
    assert summary.splitlines()[0] == strength
    assert all(s in card for s in (strength, channel, phase, "9.83", ": 5", "(MD)"))
    assert all(s not in card for s in ("NORMALIZED_TOTAL_GAS", "probable_liquid_hydrocarbons"))
    authored = replace(interval, source="authored_interval", primary_mnemonic=None, sample_count=None,
                       max_robust_z=None, fluid_hypothesis=None, comment="high / NORMALIZED_TOTAL_GAS")
    title, manual = presentation_object_text(authored, "m", IndexType.MD, language)
    assert title.startswith("high\n") and manual.endswith(authored.comment)
    assert phase not in manual and "9.83" not in manual
