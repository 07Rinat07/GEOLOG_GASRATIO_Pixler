"""Withdrawal of consent, independent names and loss of provenance on recovery."""
import json
import os
from pathlib import Path

import pytest

from geoworkbench.services import report_output_transaction as txn
from test_report_output_transaction import _passport, _write


class Interrupted(BaseException):
    pass


@pytest.mark.parametrize("point", ["render", "validation", "install"])
@pytest.mark.parametrize("existing", [False, True])
def test_permission_is_bound_before_render(tmp_path, monkeypatch, point, existing):
    target = tmp_path / "report.pdf"
    target.write_bytes(b"old")
    passport = txn.passport_sidecar_path(target)
    if existing:
        passport.write_bytes(b"earlier")
    initial = txn._install_operation

    def change():
        if existing:
            before = passport.stat()
            passport.write_bytes(b"foreign")
            os.utime(passport, ns=(before.st_atime_ns, before.st_mtime_ns))
        else:
            passport.write_bytes(b"foreign")

    def render(path):
        if point == "render":
            change()
        return _write(b"new")(path)

    def install(operation):
        if point == "install" and operation.destination == passport:
            passport.write_bytes(b"foreign")
        initial(operation)

    monkeypatch.setattr(txn, "_install_operation", install)
    with pytest.raises((FileExistsError, txn.ReportOutputRecoveryError)):
        txn.execute_report_output_transaction(
            target, render, _passport(), overwrite=True, single_file_only=True,
            validate_before_publish=change if point == "validation" else None,
        )
    assert passport.read_bytes() == b"foreign"
    assert target.read_bytes() == b"old"
    if existing and point == "install":
        assert txn.report_transaction_journal_path(target).exists()
        passport.rename(tmp_path / "saved")
        assert txn.recover_report_output_transaction(target)
        assert passport.read_bytes() == b"earlier"
    assert not txn.report_transaction_journal_path(target).exists()


def test_recovery_rejects_relinked_identical_replacement(tmp_path, monkeypatch):
    target = tmp_path / "report.pdf"
    initial = txn._install_operation
    installed = []

    def install(operation):
        initial(operation)
        installed.append(operation.staged)
        raise Interrupted()

    monkeypatch.setattr(txn, "_install_operation", install)
    with pytest.raises(Interrupted):
        txn.execute_report_output_transaction(target, _write(b"new"), _passport())
    staged, = installed
    original_id = target.stat().st_ino
    target.unlink()
    target.write_bytes(b"new")
    assert target.stat().st_ino != original_id
    staged.unlink()
    os.link(target, staged)
    assert staged.samefile(target)
    with pytest.raises(txn.ReportOutputRecoveryError):
        txn.recover_report_output_transaction(target)
    assert target.read_bytes() == staged.read_bytes() == b"new"
    assert txn.report_transaction_journal_path(target).exists()


@pytest.mark.parametrize("recovery", [False, True])
def test_journal_replaced_during_cleanup_is_preserved(tmp_path, monkeypatch, recovery):
    target = tmp_path / "report.pdf"
    journal = txn.report_transaction_journal_path(target)
    original = txn.shutil.rmtree

    def cleanup(path, *args, **kwargs):
        other = tmp_path / "independent"
        other.write_bytes(b"foreign")
        os.replace(other, journal)
        return original(path, *args, **kwargs)

    def stop(_):
        raise Interrupted()

    if recovery:
        with pytest.raises(Interrupted):
            txn.execute_report_output_transaction(target, stop, _passport())
    monkeypatch.setattr(txn.shutil, "rmtree", cleanup)
    with pytest.raises(txn.ReportOutputRecoveryError):
        if recovery:
            txn.recover_report_output_transaction(target)
        else:
            txn.execute_report_output_transaction(target, _write(b"new"), _passport())
    assert journal.read_bytes() == b"foreign"
    if not recovery:
        assert target.read_bytes() == b"new"


@pytest.mark.parametrize("fail_before_install", [False, True])
def test_primary_appears_after_backup(tmp_path, monkeypatch, fail_before_install):
    target = tmp_path / "report.pdf"
    previous = txn.execute_report_output_transaction(target, _write(b"old"), _passport())
    old_sidecar = previous.passport_path.read_bytes()
    original = txn._install_operation
    backups = []

    def install(operation):
        if operation.destination == target:
            backups.append(operation.backup)
            with target.open("xb") as stream:
                stream.write(b"foreign")
            if fail_before_install:
                raise RuntimeError("interrupted install")
        original(operation)

    monkeypatch.setattr(txn, "_install_operation", install)
    with pytest.raises(txn.ReportOutputRecoveryError):
        txn.execute_report_output_transaction(target, _write(b"new"), _passport(), overwrite=True)
    assert target.read_bytes() == b"foreign"
    assert backups[0].read_bytes() == b"old"
    assert previous.passport_path.read_bytes() == old_sidecar
    assert txn.report_transaction_journal_path(target).exists()
    target.rename(tmp_path / "independent.pdf")
    assert txn.recover_report_output_transaction(target)
    assert target.read_bytes() == b"old"
    assert previous.passport_path.read_bytes() == old_sidecar


@pytest.mark.parametrize("mode", ["v2", "invalid_stamp", "modified_backup"])
def test_recovery_evidence_and_legacy_compatibility(tmp_path, monkeypatch, mode):
    target = tmp_path / "report.pdf"
    if mode == "modified_backup":
        target.write_bytes(b"old")
    original = txn._install_operation

    def stop(operation):
        original(operation)
        raise Interrupted()

    monkeypatch.setattr(txn, "_install_operation", stop)
    with pytest.raises(Interrupted):
        txn.execute_report_output_transaction(
            target, _write(b"new"), _passport(), overwrite=mode == "modified_backup",
        )
    journal = txn.report_transaction_journal_path(target)
    data = json.loads(journal.read_text(encoding="utf8"))
    assert data["schema_version"] == 3
    if mode == "v2":
        data["schema_version"] = 2
        for item in data["operations"]:
            del item["original_stamp"], item["staged_stamp"]
        journal.write_text(json.dumps(data), encoding="utf8")
        assert txn.recover_report_output_transaction(target)
        assert not list(tmp_path.iterdir())
        return
    if mode == "invalid_stamp":
        data["operations"][0]["staged_stamp"][1] = True
        journal.write_text(json.dumps(data), encoding="utf8")
    else:
        backup = next(tmp_path.glob(".report.pdf.report-txn-*/backups/*"))
        backup.write_bytes(b"bad")
    with pytest.raises(txn.ReportOutputRecoveryError):
        txn.recover_report_output_transaction(target)
    assert journal.exists() and target.read_bytes() == b"new"
    if mode == "modified_backup":
        assert backup.read_bytes() == b"bad"


@pytest.mark.parametrize("schema", [1, 2])
@pytest.mark.parametrize("state", ["complete", "missing", "changed", "missing_passport", "changed_passport"])
def test_legacy_committed_requires_complete_verified_pair(tmp_path, monkeypatch, schema, state):
    target = tmp_path / "report.pdf"
    previous = txn.execute_report_output_transaction(target, _write(b"old"), _passport("Old"))
    sidecar = previous.passport_path
    old_passport = sidecar.read_bytes()

    def interrupt(*args):
        raise Interrupted()

    with monkeypatch.context() as patch:
        patch.setattr(txn, "_cleanup_committed_transaction", interrupt)
        with pytest.raises(Interrupted):
            txn.execute_report_output_transaction(target, _write(b"new"), _passport("New"), overwrite=True)
    journal = txn.report_transaction_journal_path(target)
    data = json.loads(journal.read_text(encoding="utf8"))
    assert data["stage"] == "committed"
    data["schema_version"] = schema
    for item in data["operations"]:
        # Legacy overwrite moved the staged file and had no identity evidence.
        Path(item["staged"]).unlink(missing_ok=True)
        item.pop("original_stamp", None)
        item.pop("staged_stamp", None)
        if schema == 1:
            item.pop("exclusive_sha256")
        else:
            item["exclusive_sha256"] = None
    journal.write_text(json.dumps(data), encoding="utf8")
    before = journal.read_bytes()
    if state == "complete":
        assert txn.recover_report_output_transaction(target)
        assert target.read_bytes() == b"new"
        assert set(tmp_path.iterdir()) == {target, sidecar}
        return
    affected = sidecar if state.endswith("passport") else target
    if state.startswith("missing"):
        affected.unlink()
    else:
        affected.write_bytes(b"foreign")
    with pytest.raises(txn.ReportOutputRecoveryError):
        txn.recover_report_output_transaction(target)
    assert journal.read_bytes() == before
    assert Path(data["operations"][0]["backup"]).read_bytes() == b"old"
    assert Path(data["operations"][1]["backup"]).read_bytes() == old_passport
    if state.startswith("missing"):
        assert not affected.exists()
    else:
        assert affected.read_bytes() == b"foreign"


@pytest.mark.parametrize("which", ["primary", "passport", "series", "other-target", "parent"])
def test_report_consent_rejects_changed_set_before_render(tmp_path, which):
    target = tmp_path / "report.png"
    sidecar = txn.passport_sidecar_path(target)
    calls = []

    def series(path):
        result = tuple(path.with_stem(f"{path.stem}_page_{i:03d}") for i in (1, 2))
        for file in result:
            file.write_bytes(b"original")
        return result

    initial = txn.execute_report_output_transaction(target, series, _passport())
    consent = txn.capture_report_overwrite_consent(target)
    assert set(consent.existing_paths) == {*initial.output_paths, sidecar}
    if which == "primary":
        target.write_bytes(b"external")
    elif which == "passport":
        saved = sidecar.stat()
        sidecar.write_bytes(b"x" * saved.st_size)
        os.utime(sidecar, ns=(saved.st_atime_ns, saved.st_mtime_ns))
    elif which == "series":
        saved = initial.output_paths[0].stat()
        initial.output_paths[0].write_bytes(b"external")
        os.utime(initial.output_paths[0], ns=(saved.st_atime_ns, saved.st_mtime_ns))
    elif which == "other-target":
        target = tmp_path / "other.png"
    elif which == "parent":
        original_target = tmp_path / "parent" / "report.pdf"
        original_target.parent.mkdir()
        consent = txn.capture_report_overwrite_consent(original_target, single_file_only=True)
        original_target.parent.rename(tmp_path / "old-parent")
        original_target.parent.mkdir()
        target = original_target

    observed = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    with pytest.raises(txn.ReportConsentChanged):
        txn.execute_report_output_transaction(
            target, lambda path: (calls.append(path), series(path))[1], _passport(),
            overwrite=True, consent=consent, single_file_only=which == "parent",
        )
    assert not calls
    assert {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()} == observed


def test_report_consent_same_verified_series_can_replace(tmp_path):
    target = tmp_path / "report.png"

    def series(path):
        outputs = tuple(path.with_stem(f"{path.stem}_page_{i:03d}") for i in (1, 2))
        for item in outputs:
            item.write_bytes(b"page")
        return outputs

    initial = txn.execute_report_output_transaction(target, series, _passport())
    consent = txn.capture_report_overwrite_consent(target)
    assert set(consent.existing_paths) == {*initial.output_paths, initial.passport_path}
    result = txn.execute_report_output_transaction(target, series, _passport(),
                                                   overwrite=True, consent=consent)
    assert result.output_paths == initial.output_paths
    assert all(path.read_bytes() == b"page" for path in result.output_paths)
