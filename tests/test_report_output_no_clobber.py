"""A late independent file must survive publication and crash recovery."""
from pathlib import Path

import pytest

from geoworkbench.services import report_output_transaction as txn
from geoworkbench.services.report_passport import passport_sidecar_path
from test_report_output_transaction import _passport, _write

FOREIGN = b'foreign bytes: independently created report or passport'


class SimulatedProcessInterruption(BaseException):
    pass


def _assert_preserved(output: Path, foreign: Path):
    assert foreign.read_bytes() == FOREIGN
    assert set(output.parent.iterdir()) == {foreign}
    assert not txn.recover_report_output_transaction(output)


@pytest.mark.parametrize('when,which', [('producer','sidecar'), ('validator','primary'), ('validator','sidecar')])
def test_late_file_is_not_adopted_as_overwrite_permission(tmp_path, when, which):
    output = tmp_path / 'report.pdf'
    foreign = output if which == 'primary' else passport_sidecar_path(output)

    def create_foreign():
        with foreign.open('xb') as stream:
            stream.write(FOREIGN)

    def producer(staged):
        if when == 'producer':
            create_foreign()
        return _write(b'own report')(staged)

    with pytest.raises(FileExistsError):
        txn.execute_report_output_transaction(
            output, producer, _passport(), validate_before_publish=create_foreign if when == 'validator' else None,
        )
    _assert_preserved(output, foreign)


@pytest.mark.parametrize('interrupted', [False, True])
def test_late_passport_survives_rollback_after_primary_install(tmp_path, monkeypatch, interrupted):
    output = tmp_path / 'report.pdf'
    foreign = passport_sidecar_path(output)
    original = txn._install_operation

    def competing_install(operation):
        original(operation)
        if operation.destination == output:
            with foreign.open('xb') as stream:
                stream.write(FOREIGN)
            if interrupted:
                raise SimulatedProcessInterruption()

    monkeypatch.setattr(txn, '_install_operation', competing_install)
    if interrupted:
        with pytest.raises(SimulatedProcessInterruption):
            txn.execute_report_output_transaction(output, _write(b'own report'), _passport())
        assert txn.report_transaction_journal_path(output).exists()
        assert txn.recover_report_output_transaction(output)
    else:
        with pytest.raises(FileExistsError):
            txn.execute_report_output_transaction(output, _write(b'own report'), _passport())
    _assert_preserved(output, foreign)


def test_recovery_does_not_delete_a_replaced_output(tmp_path, monkeypatch):
    output = tmp_path / 'report.pdf'
    original = txn._install_operation

    def interrupt_after_primary(operation):
        original(operation)
        if operation.destination == output:
            raise SimulatedProcessInterruption()

    monkeypatch.setattr(txn, '_install_operation', interrupt_after_primary)
    with pytest.raises(SimulatedProcessInterruption):
        txn.execute_report_output_transaction(output, _write(b'own report'), _passport())
    output.unlink()
    output.write_bytes(FOREIGN)
    assert txn.recover_report_output_transaction(output)
    _assert_preserved(output, output)


def test_nested_publication_cannot_recover_active_journal(tmp_path):
    output = tmp_path / 'report.pdf'

    def nested():
        with pytest.raises(txn.ReportOutputTransactionError):
            txn.execute_report_output_transaction(output, _write(b'foreign publication'), _passport('Second'))
        assert txn.report_transaction_journal_path(output).exists()

    result = txn.execute_report_output_transaction(
        output, _write(b'first publication'), _passport('First'), validate_before_publish=nested,
    )
    assert result.output_paths == (output,)
    assert output.read_bytes() == b'first publication'
    assert set(tmp_path.iterdir()) == {output, result.passport_path}


def test_recovery_preserves_in_place_modification_of_installed_output(tmp_path, monkeypatch):
    output = tmp_path / 'report.pdf'
    original = txn._install_operation

    def interrupt_after_primary(operation):
        original(operation)
        if operation.destination == output:
            raise SimulatedProcessInterruption()

    monkeypatch.setattr(txn, '_install_operation', interrupt_after_primary)
    with pytest.raises(SimulatedProcessInterruption):
        txn.execute_report_output_transaction(output, _write(b'own report'), _passport())
    # No unlink: the external writer changes the same inode. The persisted
    # fingerprint, not just file identity, distinguishes the changed bytes.
    output.write_bytes(FOREIGN)
    assert txn.recover_report_output_transaction(output)
    _assert_preserved(output, output)


def test_independent_process_cannot_recover_active_destination(tmp_path):
    import os
    import subprocess
    import sys

    output = tmp_path / 'report.pdf'
    independent = tmp_path / 'other.pdf'
    root = Path(__file__).resolve().parents[1]
    env = dict(os.environ, PYTHONPATH=os.pathsep.join((str(root / 'src'), str(root / 'tests'))))
    code = '''
from pathlib import Path
import sys
from geoworkbench.services import report_output_transaction as txn
from test_report_output_transaction import _passport, _write
output, independent = map(Path, sys.argv[1:])
for action in (lambda: txn.recover_report_output_transaction(output),
               lambda: txn.execute_report_output_transaction(output, _write(b"second"), _passport())):
    try:
        action()
    except txn.ReportOutputTransactionError:
        pass
    else:
        raise AssertionError("active destination was not protected")
assert txn.execute_report_output_transaction(independent, _write(b"independent"), _passport()).primary_path == independent
'''

    def nested():
        result = subprocess.run([sys.executable, '-B', '-c', code, str(output), str(independent)],
                                env=env, capture_output=True, text=True, timeout=30)
        assert result.returncode == 0, result.stdout + result.stderr
        assert txn.report_transaction_journal_path(output).exists()

    txn.execute_report_output_transaction(output, _write(b'first'), _passport(), validate_before_publish=nested)
    assert output.read_bytes() == b'first'
    assert independent.read_bytes() == b'independent'
    assert set(tmp_path.iterdir()) == {output, independent, passport_sidecar_path(output), passport_sidecar_path(independent)}


def test_recovery_reads_legacy_v1_backup_journal(tmp_path, monkeypatch):
    import json

    output = tmp_path / 'report.pdf'
    initial = txn.execute_report_output_transaction(output, _write(b'old'), _passport('Old'))
    old_passport = initial.passport_path.read_bytes()
    original = txn._install_operation

    def interrupt_after_primary(operation):
        original(operation)
        if operation.destination == output:
            raise SimulatedProcessInterruption()

    monkeypatch.setattr(txn, '_install_operation', interrupt_after_primary)
    with pytest.raises(SimulatedProcessInterruption):
        txn.execute_report_output_transaction(output, _write(b'new'), _passport('New'), overwrite=True)
    journal = txn.report_transaction_journal_path(output)
    payload = json.loads(journal.read_text(encoding='utf-8'))
    payload['schema_version'] = 1
    for operation in payload['operations']:
        operation.pop('exclusive_sha256')
    journal.write_text(json.dumps(payload), encoding='utf-8')
    assert txn.recover_report_output_transaction(output)
    assert output.read_bytes() == b'old'
    assert initial.passport_path.read_bytes() == old_passport
    assert set(tmp_path.iterdir()) == {output, initial.passport_path}


def test_exclusive_publication_fails_closed_if_links_unavailable(tmp_path, monkeypatch):
    import errno

    output = tmp_path / 'report.pdf'

    def unsupported(*_args, **_kwargs):
        raise OSError(errno.EOPNOTSUPP, 'no hard links')

    monkeypatch.setattr(txn.os, 'link', unsupported)
    with pytest.raises(OSError, match='no hard links'):
        txn.execute_report_output_transaction(output, _write(b'new'), _passport())
    assert not list(tmp_path.iterdir())
    assert not txn.recover_report_output_transaction(output)


def test_abrupt_child_exit_releases_lock_and_preserves_foreign_passport(tmp_path):
    import os
    import subprocess
    import sys

    output = tmp_path / 'report.pdf'
    passport = passport_sidecar_path(output)
    root = Path(__file__).resolve().parents[1]
    env = dict(os.environ, PYTHONPATH=os.pathsep.join((str(root / 'src'), str(root / 'tests'))))
    code = '''
from pathlib import Path
import os
import sys
from geoworkbench.services import report_output_transaction as txn
from geoworkbench.services.report_passport import passport_sidecar_path
from test_report_output_transaction import _passport, _write
output = Path(sys.argv[1])
original = txn._install_operation

def interrupted(operation):
    original(operation)
    if operation.destination == output:
        with passport_sidecar_path(output).open('xb') as stream:
            stream.write(bytes.fromhex(sys.argv[2]))
        # Abrupt exit of only this synthetic test child. No Python finally,
        # atexit or transaction cleanup runs; the OS must release its lock.
        os._exit(73)

txn._install_operation = interrupted
txn.execute_report_output_transaction(output, _write(b'own report'), _passport())
'''
    child = subprocess.run([sys.executable, '-B', '-c', code, str(output), FOREIGN.hex()],
                           env=env, capture_output=True, text=True, timeout=30)
    assert child.returncode == 73, child.stdout + child.stderr
    assert output.read_bytes() == b'own report'
    assert passport.read_bytes() == FOREIGN
    assert txn.report_transaction_journal_path(output).exists()
    assert txn.recover_report_output_transaction(output)
    _assert_preserved(output, passport)
