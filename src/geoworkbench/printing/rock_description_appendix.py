"""Full-text geological description records for a future print appendix.

Do not source an appendix from visible/elided QGraphicsTextItems. These
records preserve the original sample/layer interval and all textual content,
including separate overlapping records. The caller must establish a shared
depth coordinate system before selecting the interval. This module does not
convert MD to TVD or infer missing geological descriptions.
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from math import isfinite
from numbers import Real
from typing import Literal

from geoworkbench.domain.localized_content import localized_text, normalize_content_language
from geoworkbench.domain.models import CuttingsSample, LithologyInterval
from geoworkbench.printing.rock_description_presentation import rock_description_plain_text


@dataclass(frozen=True, slots=True)
class RockDescriptionEntry:
    source: Literal["cuttings", "lithology"]
    record_id: str
    top_depth: float
    bottom_depth: float
    text: str


def _depth(value: float) -> float:
    if isinstance(value, bool) or not isinstance(value, Real):
        raise ValueError("Depth must be a finite real number")
    try:
        number = float(value)
    except OverflowError as exc:
        raise ValueError("Depth must be finite") from exc
    if not isfinite(number) or number != value:
        raise ValueError("Depth must be finite and exactly representable")
    return number


def collect_rock_description_entries(
    *,
    cuttings: Sequence[CuttingsSample],
    lithology: Sequence[LithologyInterval],
    top_depth: float,
    bottom_depth: float,
    language: str,
) -> tuple[RockDescriptionEntry, ...]:
    """Select authored full text in source coordinates, not rendered captions.

    Use the shared localized-content policy; rich cuttings text is converted
    to readable plain text. Legacy lithology text remains literal. A sample
    or layer that intersects the requested range retains its original bounds;
    a nonzero interval touching only the boundary is excluded. Point samples
    at either endpoint are included. Call once per document range, not per page.
    No text is generated from a lithotype name or missing description.
    """
    language = normalize_content_language(language)
    top_depth = _depth(top_depth)
    bottom_depth = _depth(bottom_depth)
    if bottom_depth <= top_depth:
        raise ValueError("A finite nonempty description range is required")

    result: list[RockDescriptionEntry] = []
    seen: set[tuple[str, str]] = set()

    def append(
        source: Literal["cuttings", "lithology"],
        record_id: str, top: float, bottom: float, text: str,
    ) -> None:
        if (
            not isinstance(record_id, str) or not record_id.strip()
        ):
            raise ValueError("Invalid geological description source interval")
        top, bottom = _depth(top), _depth(bottom)
        if bottom < top:
            raise ValueError("Invalid geological description source interval")
        identity = (source, record_id)
        if identity in seen:
            raise ValueError("Duplicate geological description source ID")
        seen.add(identity)
        intersects = (
            top_depth <= top <= bottom_depth if top == bottom
            else top < bottom_depth and bottom > top_depth
        )
        if text and intersects:
            result.append(RockDescriptionEntry(source, record_id, top, bottom, text))

    for sample in cuttings:
        append(
            "cuttings", sample.sample_id, sample.top_depth, sample.bottom_depth,
            rock_description_plain_text(localized_text(
                sample.description_i18n, language, legacy=sample.description,
            )),
        )
    for interval in lithology:
        append(
            "lithology", interval.interval_id, interval.top_depth, interval.bottom_depth,
            rock_description_plain_text(localized_text(
                interval.description_i18n, language, legacy=interval.description,
            ), rich=False),
        )

    return tuple(sorted(result, key=lambda row: (
        row.top_depth, row.bottom_depth, row.source, row.record_id,
    )))
