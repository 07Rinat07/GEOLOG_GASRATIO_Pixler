from copy import deepcopy
from dataclasses import FrozenInstanceError

import numpy as np
import pytest

from geoworkbench.domain.models import CuttingsSample, LithologyInterval
from geoworkbench.printing.rock_description_appendix import collect_rock_description_entries


def test_appendix_preserves_full_authored_text_and_overlapping_record_identity(qapp):
    text = "Плотный известняк, пористость <5%, CaCO₃ >95%. " * 200
    cuttings = [
        CuttingsSample("same", 99., 102., description="Legacy",
                       description_i18n={"ru": text, "en": "English description"}),
        CuttingsSample("edge", 105., 105., description="Конечная проба"),
        CuttingsSample("outside", 105., 106., description="Outside"),
        CuttingsSample("blank", 102., 104.),
    ]
    lithology = [
        LithologyInterval("same", 100., 104., "limestone", description="Буквальный <b>текст</b>"),
        LithologyInterval("prior", 98., 100., "limestone", description="Previous"),
    ]
    before = deepcopy((cuttings, lithology))
    entries = collect_rock_description_entries(
        cuttings=cuttings, lithology=lithology, top_depth=100., bottom_depth=105., language="ru",
    )
    assert [(e.source, e.record_id, e.top_depth, e.bottom_depth) for e in entries] == [
        ("cuttings", "same", 99., 102.), ("lithology", "same", 100., 104.),
        ("cuttings", "edge", 105., 105.),
    ]
    assert entries[0].text == text.strip()
    assert entries[1].text == "Буквальный <b>текст</b>"
    assert entries[2].text == "Конечная проба"
    assert (cuttings, lithology) == before
    with pytest.raises(FrozenInstanceError):
        entries[0].text = "Changed"


def test_appendix_uses_localized_rich_editor_text_without_ellipsis(qapp):
    sample = CuttingsSample(
        "sample", 100., 102., description="Legacy",
        description_i18n={"kk": "<p>Әктас &lt;5%</p><p>CaCO₃ &gt;95%</p>"},
    )
    entries = collect_rock_description_entries(
        cuttings=[sample], lithology=[], top_depth=100., bottom_depth=102., language="kk",
    )
    assert entries[0].text == "Әктас <5%\nCaCO₃ >95%"


@pytest.mark.parametrize("top,bottom", (
    (True, 105.), (100., 100.), (105., 100.), (float("nan"), 105.),
    (np.array(100.), 105.),
))
def test_invalid_appendix_ranges_are_rejected(qapp, top, bottom):
    with pytest.raises(ValueError):
        collect_rock_description_entries(
            cuttings=[], lithology=[], top_depth=top, bottom_depth=bottom, language="ru",
        )


def test_duplicate_source_records_fail_closed(qapp):
    sample = CuttingsSample("same", 100., 102., description="Description")
    with pytest.raises(ValueError, match="Duplicate"):
        collect_rock_description_entries(
            cuttings=[sample, sample], lithology=[], top_depth=100., bottom_depth=103., language="ru",
        )
