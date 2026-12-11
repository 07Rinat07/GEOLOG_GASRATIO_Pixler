import json
from dataclasses import asdict, replace
from pathlib import Path

import pytest

from geoworkbench.domain.integrity_tests import IntegrityTestObservation
from geoworkbench.domain.models import Project, Well
from geoworkbench.storage.atomic_json import save_project
from geoworkbench.storage.package_project_repository import PackageProjectRepository
from geoworkbench.storage.project_codec import (
    INTEGRITY_TESTS_PROJECT_FORMAT_VERSION,
    PROJECT_FORMAT_VERSION,
    ProjectDocument,
    ProjectFormatError,
    load_project,
    project_document_from_dict,
    project_from_dict,
)


def _observation() -> IntegrityTestObservation:
    return IntegrityTestObservation(
        test_id="XLOT-A",
        test_type="XLOT",
        stage="FCP",
        tvd_m=900.0,
        datum="RKB",
        pressure=180.0,
        unit="bar",
        basis="gauge",
        pressure_location="downhole_corrected",
        date="2026-01-08",
        quality="questionable",
        source="Interpreted trace A",
        pressure_mpa=18.0,
    )


def _project() -> Project:
    tested = Well("tested", "Tested well", integrity_test_observations=[_observation()])
    empty = Well("empty", "Other well")
    return Project("project-1", "Integrity ledger", wells={"tested": tested, "empty": empty})


def test_json_keeps_integrity_ledger_at_well_scope_and_writes_format_39(tmp_path: Path) -> None:
    project = _project()
    target = tmp_path / "ledger.geolog.json"
    save_project(project, target)
    raw = json.loads(target.read_text(encoding="utf-8"))

    assert raw["format_version"] == INTEGRITY_TESTS_PROJECT_FORMAT_VERSION == 39
    wells = raw["project"]["wells"]
    assert wells["tested"]["integrity_test_observations"] == [asdict(_observation())]
    assert "integrity_test_observations" not in wells["empty"]
    reopened = load_project(target)
    assert reopened.wells["tested"].integrity_test_observations == [_observation()]
    assert reopened.wells["tested"].canvas_objects == []
    assert reopened.wells["empty"].integrity_test_observations == []
    assert project_from_dict(raw["project"]).wells["tested"].integrity_test_observations == [_observation()]


def test_projects_without_integrity_ledger_still_write_format_38(tmp_path: Path) -> None:
    project = _project()
    project.wells["tested"].integrity_test_observations.clear()
    target = tmp_path / "legacy-compatible.geolog.json"
    save_project(project, target)
    raw = json.loads(target.read_text(encoding="utf-8"))

    assert raw["format_version"] == PROJECT_FORMAT_VERSION == 38
    assert all(
        "integrity_test_observations" not in well
        for well in raw["project"]["wells"].values()
    )
    assert load_project(target).wells["tested"].integrity_test_observations == []


def test_packaged_project_preserves_ledger_and_encoding(tmp_path: Path) -> None:
    repository = PackageProjectRepository()
    target = tmp_path / "integrity.geologpack"
    repository.save(ProjectDocument(project=_project()), target)
    reopened = repository.load(target).project
    assert reopened.wells["tested"].integrity_test_observations == [_observation()]
    assert reopened.wells["empty"].integrity_test_observations == []


def test_old_format_with_ledger_and_unsupported_future_version_are_rejected() -> None:
    raw_project = asdict(_project())
    with pytest.raises(ProjectFormatError, match="требует формат проекта 39"):
        project_document_from_dict({"format_version": 38, "project": raw_project})
    with pytest.raises(ProjectFormatError, match="новее поддерживаемой 39"):
        project_document_from_dict({"format_version": 40, "project": raw_project})


@pytest.mark.parametrize(
    "rows",
    [
        None,
        [asdict(replace(_observation(), pressure_mpa=99.0))],
        [asdict(_observation()), asdict(_observation())],
    ],
)
def test_malformed_integrity_ledger_fails_on_native_read(rows: object) -> None:
    project = asdict(_project())
    project["wells"]["tested"]["integrity_test_observations"] = rows
    with pytest.raises(ProjectFormatError, match="Некорректный журнал испытаний"):
        project_document_from_dict({"format_version": 39, "project": project})


def test_invalid_integrity_ledger_does_not_replace_a_valid_project(tmp_path: Path) -> None:
    project = _project()
    target = tmp_path / "ledger.geolog.json"
    save_project(project, target)
    contents = target.read_bytes()
    project.wells["tested"].integrity_test_observations.append(_observation())

    with pytest.raises(ValueError):
        save_project(project, target)
    assert target.read_bytes() == contents
