import numpy as np
import pytest

from geoworkbench.domain.models import Dataset, DatasetKind, DepthDomain, Project, Well
from geoworkbench.printing.header_fields import resolve_header_field
from geoworkbench.project.session import ProjectSession


def make_session() -> ProjectSession:
    dataset = Dataset("dataset", "Logging", DatasetKind.GTI, DepthDomain.MD, np.array([1.0]))
    well = Well("well", "Well A", datasets={dataset.dataset_id: dataset})
    return ProjectSession(
        project=Project("project", "Project A", wells={well.well_id: well}),
        current_well_id=well.well_id,
        current_dataset_id=dataset.dataset_id,
    )


def test_header_field_resolver_uses_explicit_whitelist() -> None:
    session = make_session()

    assert resolve_header_field(session, "project.name") == "Project A"
    assert resolve_header_field(session, "well.name") == "Well A"
    assert resolve_header_field(session, "dataset.name") == "Logging"
    assert resolve_header_field(session, "project.__dict__") is None


@pytest.mark.parametrize("language,expected", (
    ("ru", "Не фиксирован"), ("kk", "Бекітілмеген"), ("en", "Not fixed"),
))
@pytest.mark.parametrize("saved_scale", (None, "1:500", "1:1000"))
def test_tablet_output_does_not_assert_an_unfixed_depth_scale(language, expected, saved_scale):
    from geoworkbench.domain.models import MasterlogHeaderElement, MasterlogTemplate
    from geoworkbench.printing.document_renderer import _print_header_template
    from geoworkbench.services.localization import AppLanguage

    session = make_session()
    fields = {"header.customer": "Operator"}
    if saved_scale is not None:
        fields["header.scale"] = saved_scale
    template = MasterlogTemplate(
        "header", "Header", header_elements=[
            MasterlogHeaderElement("scale", "field", 0, 0, 30, 5, {"field": "header.scale"}),
        ],
        properties={"header_fields": fields},
    )
    prepared = _print_header_template(
        template, unfixed_vertical_scale=True, language=AppLanguage(language),
    )
    assert resolve_header_field(session, "header.scale", prepared) == expected
    assert resolve_header_field(session, "header.scale", template) == (saved_scale or "1:500")
    assert resolve_header_field(session, "header.customer", prepared) == "Operator"
    assert template.properties["header_fields"] == fields
    assert prepared.header_elements == template.header_elements
    assert prepared.depth_scale == template.depth_scale
    assert _print_header_template(template) == template
