"""Independent journal paths must never act as overwrite authorization."""
from __future__ import annotations

import json

import pytest

from geoworkbench.services import report_output_transaction as txn
from test_report_output_transaction import _passport, _write


@pytest.mark.parametrize("link", [False, True])
def test_legacy_temp_name_does_not_destroy_independent_file(tmp_path, link):
    output = tmp_path / "report.pdf"
    journal = txn.report_transaction_journal_path(output)
    temp = journal.with_name(journal.name + ".tmp")
    foreign = tmp_path / "independent.dat" if link else temp
    foreign.write_bytes(b"independent")
    if link:
        try:
            temp.symlink_to(foreign)
        except OSError as exc:
            if getattr(exc, "winerror", None) != 1314:
                raise
            # Windows may forbid file symlinks, but an actual hardlink to an
            # independent file reproduces the same fixed-name truncation.
            temp.hardlink_to(foreign)
    result = txn.execute_report_output_transaction(output, _write(b"report"), _passport())
    assert result.primary_path == output
    assert temp.exists() and foreign.read_bytes() == b"independent"


def test_initial_late_journal_does_not_get_replaced(tmp_path, monkeypatch):
    output = tmp_path / "report.pdf"
    journal = txn.report_transaction_journal_path(output)
    mkdtemp = txn.tempfile.mkdtemp
    def competing(*args, **kwargs):
        path = mkdtemp(*args, **kwargs)
        journal.write_bytes(b"foreign journal")
        return path
    monkeypatch.setattr(txn.tempfile, "mkdtemp", competing)
    with pytest.raises((FileExistsError, txn.ReportOutputTransactionError)):
        txn.execute_report_output_transaction(output, _write(b"report"), _passport())
    assert journal.read_bytes() == b"foreign journal"
    assert list(tmp_path.iterdir()) == [journal]


def test_independent_journal_replaced_before_prepare_is_not_consumed(tmp_path):
    output = tmp_path / "report.pdf"
    journal = txn.report_transaction_journal_path(output)
    def compete():
        journal.unlink()
        journal.write_bytes(b"foreign journal")
    with pytest.raises(txn.ReportOutputTransactionError):
        txn.execute_report_output_transaction(
            output, _write(b"report"), _passport(), validate_before_publish=compete,
        )
    assert journal.read_bytes() == b"foreign journal"
    assert not output.exists()
    # Preserve own staging for manual investigation when its journal was lost.
    assert len(list(tmp_path.glob(".report.pdf.report-txn-*"))) == 1


def test_malformed_journal_cannot_delete_unrelated_workspace_or_file(tmp_path):
    output = tmp_path / "report.pdf"
    journal = txn.report_transaction_journal_path(output)
    foreign = tmp_path / "foreign.txt"
    foreign.write_bytes(b"foreign")
    unrelated = tmp_path / ".unrelated"
    unrelated.mkdir()
    (unrelated / "keep").write_bytes(b"keep")
    journal.write_text(json.dumps({
        "schema_version": 1, "primary_output": str(output), "workspace": str(unrelated),
        "stage": "prepared", "operations": [{
            "destination": str(foreign), "staged": None,
            "backup": str(unrelated / "not-a-backup"), "existed": False,
        }],
    }), encoding="utf-8")
    with pytest.raises(txn.ReportOutputRecoveryError):
        txn.recover_report_output_transaction(output)
    assert foreign.read_bytes() == b"foreign"
    assert (unrelated / "keep").read_bytes() == b"keep"
    assert journal.exists()


@pytest.mark.parametrize("schema", [1, 2])
def test_valid_named_workspace_does_not_authorize_unrelated_destination(tmp_path, schema):
    output = tmp_path / "report.pdf"
    journal = txn.report_transaction_journal_path(output)
    workspace = tmp_path / ".report.pdf.report-txn-synthetic"
    (workspace / "backups").mkdir(parents=True)
    unrelated = tmp_path / "foreign.pdf"
    unrelated.write_bytes(b"foreign")
    staged = workspace / unrelated.name
    staged.write_bytes(b"stage")
    operation = {
        "destination": str(unrelated), "staged": str(staged),
        "backup": str(workspace / "backups" / "0001-foreign.pdf"), "existed": False,
    }
    if schema == 2:
        operation["exclusive_sha256"] = None
    journal.write_text(json.dumps({
        "schema_version": schema, "primary_output": str(output), "workspace": str(workspace),
        "stage": "prepared", "operations": [operation],
    }), encoding="utf-8")
    with pytest.raises(txn.ReportOutputRecoveryError):
        txn.recover_report_output_transaction(output)
    assert unrelated.read_bytes() == b"foreign" and staged.read_bytes() == b"stage"
    assert journal.exists()


def test_duplicate_or_unknown_stage_journal_rejected(tmp_path):
    output = tmp_path / "well.pdf"
    workspace = tmp_path / ".well.pdf.report-txn-synthetic"
    workspace.mkdir()
    journal = txn.report_transaction_journal_path(output)
    payload = {
        "schema_version": 2, "primary_output": str(output), "workspace": str(workspace),
        "stage": "unknown", "operations": [],
    }
    for raw in (json.dumps(payload), json.dumps(payload).replace('"stage": "unknown"', '"stage": "unknown", "stage": "rendering"')):
        journal.write_text(raw, encoding="utf-8")
        with pytest.raises(txn.ReportOutputRecoveryError):
            txn.recover_report_output_transaction(output)
        assert journal.read_text(encoding="utf-8") == raw and workspace.is_dir()


def test_dangling_journal_symlink_is_never_removed_or_followed(tmp_path):
    output = tmp_path / "well.pdf"
    journal = txn.report_transaction_journal_path(output)
    destination = tmp_path / "absent.txt"
    try:
        journal.symlink_to(destination)
    except OSError as exc:
        if getattr(exc, "winerror", None) != 1314:
            raise
        # Existing junctions exercise the native reparse refusal when symlink
        # privileges are unavailable (without editing any user directory).
        import _winapi
        destination.mkdir()
        _winapi.CreateJunction(str(destination), str(journal))
        try:
            with pytest.raises(txn.ReportOutputRecoveryError):
                txn.recover_report_output_transaction(output)
            assert journal.is_dir() and list(destination.iterdir()) == []
        finally:
            journal.rmdir()
    else:
        with pytest.raises(txn.ReportOutputRecoveryError):
            txn.recover_report_output_transaction(output)
        assert journal.is_symlink() and not destination.exists()
