from pathlib import Path

import numpy as np
import pytest

from geoworkbench.data.las_adapter import LasExportError, export_las, import_las_with_report
from geoworkbench.domain.models import Dataset, DatasetKind, DepthDomain, LithologyInterval, Project, Well
from geoworkbench.project.dataset_export_controller import DatasetExportController
from geoworkbench.project.session import ProjectSession
from geoworkbench.services.las_geology import unmapped_las_lithotype
from geoworkbench.services.las_geology_metadata import geology_metadata_from_las_bytes
from geoworkbench.services.rock_code_dictionary import dictionary_from_las_bytes


def _session(tmp_path: Path) -> tuple[ProjectSession, Path]:
    dataset = Dataset("synthetic", "Synthetic", DatasetKind.GTI, DepthDomain.MD,
                      np.array([100., 101., 102.]))
    dataset.upsert_curve("C1", np.array([1., 2., 3.]), unit="%")
    source = export_las(dataset, tmp_path / "source.las")
    dataset.source_path = source
    well = Well("well", "Synthetic", datasets={dataset.dataset_id: dataset})
    well.lithology = [LithologyInterval("lith", 100., 102., "las-code-5",
                                        description="Синтетический песчаник")]
    session = ProjectSession(project=Project("project", "Synthetic", wells={well.well_id: well}),
                             current_well_id=well.well_id, current_dataset_id=dataset.dataset_id)
    session.project.lithotypes["las-code-5"] = unmapped_las_lithotype(5)
    return session, source


@pytest.mark.parametrize("stage", ["append_las_dictionary", "append_las_geology_metadata"])
@pytest.mark.parametrize("existing", [False, True])
def test_incomplete_las_metadata_never_replaces_destination(tmp_path, monkeypatch, stage, existing):
    session, source = _session(tmp_path)
    source_bytes = source.read_bytes()
    target = tmp_path / "output.las"
    if existing:
        target.write_bytes(source_bytes)
    old = target.read_bytes() if existing else None
    before = set(tmp_path.iterdir())

    def fail_after_partial_write(path, _metadata):
        Path(path).write_bytes(b"partial metadata write")
        raise OSError("synthetic interrupted metadata write")

    monkeypatch.setattr(f"geoworkbench.project.dataset_export_controller.{stage}", fail_after_partial_write)
    with pytest.raises((OSError, LasExportError)):
        DatasetExportController(session).export_current_las(target, overwrite=existing)
    assert source.read_bytes() == source_bytes
    assert (target.read_bytes() if target.exists() else None) == old
    assert set(tmp_path.iterdir()) == before


def test_complete_las_with_geology_reopens_and_protects_source(tmp_path):
    session, source = _session(tmp_path)
    old = source.read_bytes()
    controller = DatasetExportController(session)
    target = tmp_path / "output.las"
    target.write_bytes(old)
    assert controller.export_current_las(target, overwrite=True) == target
    raw = target.read_bytes()
    dictionary = dictionary_from_las_bytes(raw)
    metadata = geology_metadata_from_las_bytes(raw)
    assert dictionary is not None and [entry.source_code for entry in dictionary.entries] == [5]
    assert metadata is not None and any(item.text_ru == "Синтетический песчаник"
                                       for item in metadata.descriptions.values())
    reopened = import_las_with_report(target)
    np.testing.assert_array_equal(reopened.dataset.active_index.values, [100., 101., 102.])
    np.testing.assert_array_equal(reopened.dataset.curve_by_mnemonic("C1").values, [1., 2., 3.])
    assert set(tmp_path.iterdir()) == {source, target}
    with pytest.raises(LasExportError, match="Исходный LAS"):
        controller.export_current_las(source, overwrite=True)
    assert source.read_bytes() == old
    with pytest.raises(FileExistsError):
        controller.export_current_las(target)
    assert target.read_bytes() == raw


@pytest.mark.parametrize("stage", ["append_las_dictionary", "append_las_geology_metadata"])
@pytest.mark.parametrize("existing", [False, True])
def test_unreadable_annotation_is_rejected_before_publication(tmp_path, monkeypatch, stage, existing):
    session, source = _session(tmp_path)
    source_bytes = source.read_bytes()
    target = tmp_path / "output.las"
    if existing:
        target.write_bytes(source_bytes)
    old = target.read_bytes() if existing else None
    before = set(tmp_path.iterdir())
    # Simulate an annotation writer reporting success without writing its
    # promised block. The staged file must be verified before it is published.
    monkeypatch.setattr(f"geoworkbench.project.dataset_export_controller.{stage}", lambda path, _: path)
    with pytest.raises(LasExportError) as failed:
        DatasetExportController(session).export_current_las(target, overwrite=existing)
    assert isinstance(failed.value.__cause__, ValueError)
    assert "cannot be read back" in str(failed.value.__cause__)
    assert (target.read_bytes() if target.exists() else None) == old
    assert source.read_bytes() == source_bytes
    assert set(tmp_path.iterdir()) == before


@pytest.mark.parametrize("existing", [False, True])
def test_las_publication_failure_preserves_previous_bytes(tmp_path, monkeypatch, existing):
    session, source = _session(tmp_path)
    old_bytes = source.read_bytes()
    target = tmp_path / "output.las"
    if existing:
        target.write_bytes(old_bytes)
    before = set(tmp_path.iterdir())

    def fail_publish(staged, destination, *, overwrite):
        assert overwrite == existing
        assert Path(destination) == target
        raw = Path(staged).read_bytes()
        assert dictionary_from_las_bytes(raw) is not None
        assert geology_metadata_from_las_bytes(raw) is not None
        raise OSError("synthetic final replacement failure")

    monkeypatch.setattr("geoworkbench.data.las_adapter.publish_staged_file", fail_publish)
    with pytest.raises(LasExportError):
        DatasetExportController(session).export_current_las(target, overwrite=existing)
    assert (target.read_bytes() if target.exists() else None) == (old_bytes if existing else None)
    assert source.read_bytes() == old_bytes
    assert set(tmp_path.iterdir()) == before


def test_interrupted_las_finalization_cleans_only_temporary_file(tmp_path, monkeypatch):
    session, source = _session(tmp_path)
    target = tmp_path / "output.las"
    old = source.read_bytes()
    target.write_bytes(old)
    before = set(tmp_path.iterdir())

    def interrupted(path, _metadata):
        Path(path).write_bytes(b"interrupted")
        raise KeyboardInterrupt

    monkeypatch.setattr("geoworkbench.project.dataset_export_controller.append_las_geology_metadata", interrupted)
    with pytest.raises(KeyboardInterrupt):
        DatasetExportController(session).export_current_las(target, overwrite=True)
    assert target.read_bytes() == old
    assert source.read_bytes() == old
    assert set(tmp_path.iterdir()) == before


@pytest.mark.parametrize("newline", [b"\n", b"\r\n"])
def test_controller_verifies_current_geology_despite_trailing_vendor_archive(tmp_path, monkeypatch, newline):
    from geoworkbench.project import dataset_export_controller as controller
    from geoworkbench.services.las_geology_metadata import (
        LasGeologyDescription, LasGeologyMetadata, render_las_geology_metadata_section,
    )
    from geoworkbench.services.rock_code_dictionary import (
        RockCodeDictionary, RockCodeEntry, render_las_dictionary_section,
    )

    session, source = _session(tmp_path)
    source_bytes = source.read_bytes()
    archived = LasGeologyMetadata("Archive", {1: LasGeologyDescription(1, 100., 102., "Old")}, (), {}, {})
    archived_dictionary = RockCodeDictionary("Vendor Archive", "Synthetic", (
        RockCodeEntry(42, "las-code-42", "42", "Глина", "Саз", "Clay", "clastic", "#885533", "sand_dots"),
    ))
    vendor = newline.join((
        b"~Other Vendor Geology",
        render_las_geology_metadata_section(archived, newline=newline).partition(newline)[2].rstrip(b"\r\n"),
        b"~Other Vendor Dictionary",
        render_las_dictionary_section(archived_dictionary, newline=newline).partition(newline)[2],
    ))
    ascii_sections = []
    append_dictionary = controller.append_las_dictionary

    def with_vendor_archive(path, dictionary):
        result = append_dictionary(path, dictionary)
        staged = Path(path).read_bytes()
        ascii_sections.append(staged[staged.upper().index(b"~A"):])
        # Simulate a supplier section already present when geology is finalized.
        with Path(path).open("ab") as stream:
            stream.write(vendor)
        return result

    monkeypatch.setattr(controller, "append_las_dictionary", with_vendor_archive)
    target = tmp_path / "output.las"
    assert DatasetExportController(session).export_current_las(target) == target
    raw = target.read_bytes()
    assert len(ascii_sections) == 1 and raw.endswith(ascii_sections[0] + vendor)
    reopened = import_las_with_report(target)
    np.testing.assert_array_equal(reopened.dataset.active_index.values, [100., 101., 102.])
    np.testing.assert_array_equal(reopened.dataset.curve_by_mnemonic("C1").values, [1., 2., 3.])
    dictionary = dictionary_from_las_bytes(raw)
    assert dictionary is not None and [entry.source_code for entry in dictionary.entries] == [5]
    metadata = geology_metadata_from_las_bytes(raw)
    assert metadata is not None and any(item.text_ru == "Синтетический песчаник"
                                       for item in metadata.descriptions.values())
    assert source.read_bytes() == source_bytes
