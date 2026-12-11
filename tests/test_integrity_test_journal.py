from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFileDialog

from geoworkbench.domain.models import Well
from geoworkbench.project.integrity_test_journal import IntegrityTestJournal
from geoworkbench.project.integrity_tests import IntegrityTestError
from geoworkbench.project.session import ProjectSession
from geoworkbench.ui.integrity_test_journal_dialog import IntegrityTestJournalDialog
from geoworkbench.ui.main_window import MainWindow

_HEADER = "test_id,test_type,stage,tvd_m,datum,pressure,unit,basis,pressure_location,date,quality,source\n"
_FIT = "FIT-1,FIT,TEST_MAX,900,KB,120,bar,gauge,surface,2025-02-11,accepted,Test sheet A"
_XLOT = "XLOT-1,XLOT,FCP,1240,KB,27.9,MPa,absolute,downhole_corrected,2025-02-12,accepted,Test sheet B"


def _add_well(session: ProjectSession, well_id: str = "well-a") -> Well:
    well = Well(well_id, f"Sample {well_id}")
    session.project.wells[well_id] = well
    session.current_well_id = well_id
    return well


def _csv(path: Path, *rows: str) -> Path:
    path.write_text(_HEADER + "\n".join(rows) + "\n", encoding="utf-8")
    return path


def test_identical_reimport_does_not_duplicate_or_dirty_journal(tmp_path: Path) -> None:
    session = ProjectSession()
    well = _add_well(session)
    journal = IntegrityTestJournal(session, well)
    path = _csv(tmp_path / "original.csv", _FIT, _XLOT)

    initial = journal.import_csv(path)
    assert (initial.added, initial.repeated, session.dirty) == (2, 0, True)
    session.dirty = False
    repeated = journal.import_csv(path)
    assert (repeated.added, repeated.repeated, session.dirty) == (0, 2, False)
    assert len(well.integrity_test_observations) == 2
    assert journal.observations[0].pressure_mpa == pytest.approx(12)
    assert journal.observations[0].pressure_location == "surface"
    assert journal.observations[1].basis == "absolute"
    assert journal.observations[1].pressure_location == "downhole_corrected"
    assert well.datasets == {}


def test_conflicting_import_is_atomic_and_cannot_follow_selection_to_another_well(tmp_path: Path) -> None:
    session = ProjectSession()
    well = _add_well(session)
    journal = IntegrityTestJournal(session, well)
    journal.import_csv(_csv(tmp_path / "original.csv", _FIT))
    session.dirty = False

    changed = _FIT.replace(",120,bar,", ",130,bar,")
    with pytest.raises(IntegrityTestError):
        journal.import_csv(_csv(tmp_path / "conflict.csv", _XLOT, changed))
    assert len(well.integrity_test_observations) == 1
    assert not session.dirty

    other = _add_well(session, "well-b")
    with pytest.raises(IntegrityTestError):
        journal.import_csv(_csv(tmp_path / "wrong-well.csv", _XLOT))
    assert len(well.integrity_test_observations) == 1
    assert other.integrity_test_observations == []


def test_menu_opens_well_journal_and_imports_read_only_rows(qapp, monkeypatch, tmp_path: Path) -> None:
    window = MainWindow()
    well = _add_well(window.session)
    path = _csv(tmp_path / "protocol.csv", _FIT, _XLOT)
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_args: (str(path), "CSV (*.csv)"))

    def present(dialog: IntegrityTestJournalDialog) -> int:
        assert dialog.model.rowCount() == 0
        dialog.import_button.click()
        assert dialog.model.rowCount() == 2
        assert dialog.model.data(dialog.model.index(0, 2)) == "TEST_MAX"
        assert dialog.model.data(dialog.model.index(0, 8)) == "12"
        assert dialog.model.data(dialog.model.index(0, 10)) == "surface"
        assert dialog.model.data(dialog.model.index(1, 2)) == "FCP"
        assert not dialog.model.flags(dialog.model.index(1, 2)) & Qt.ItemFlag.ItemIsEditable
        return dialog.result()

    monkeypatch.setattr(IntegrityTestJournalDialog, "exec", present)
    window.integrity_tests_action.trigger()
    assert len(well.integrity_test_observations) == 2
    assert window.session.dirty
    window.session.dirty = False
    window.close()
