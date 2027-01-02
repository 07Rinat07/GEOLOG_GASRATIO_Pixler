from __future__ import annotations

from contextlib import contextmanager
from hashlib import file_digest, sha256
import json
import os
import shutil
import stat
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable, Iterator, Sequence

from geoworkbench.storage.atomic_file_publish import publish_staged_file

from geoworkbench.services.report_passport import (
    ReportPassport,
    ReportPassportError,
    finalize_report_passport,
    load_report_passport,
    passport_sidecar_path,
    verify_report_output_artifacts,
    write_report_passport,
)

REPORT_OUTPUT_TRANSACTION_SCHEMA_VERSION = 3
REPORT_OUTPUT_TRANSACTION_SUFFIX = ".report-transaction.json"
_MAX_JOURNAL_BYTES = 64 * 1024 * 1024
_MAX_OPERATIONS = 200_002
_JournalStamp = tuple[int, int, int, str]


class ReportOutputTransactionError(RuntimeError):
    pass


class ReportOutputRecoveryError(ReportOutputTransactionError):
    pass


@dataclass(frozen=True, slots=True)
class ReportOutputTransactionResult:
    output_paths: tuple[Path, ...]
    passport_path: Path
    passport: ReportPassport

    @property
    def primary_path(self) -> Path:
        return self.output_paths[0]


@dataclass(frozen=True, slots=True)
class _Operation:
    destination: Path
    staged: Path | None
    backup: Path
    existed: bool
    exclusive_sha256: str | None = None
    original_stamp: _JournalStamp | None = None
    staged_stamp: _JournalStamp | None = None

    def payload(self) -> dict[str, object]:
        return {
            "destination": str(self.destination),
            "staged": str(self.staged) if self.staged is not None else None,
            "backup": str(self.backup),
            "existed": self.existed,
            "exclusive_sha256": self.exclusive_sha256,
            "original_stamp": self.original_stamp,
            "staged_stamp": self.staged_stamp,
        }


def report_transaction_journal_path(output: str | Path) -> Path:
    target = Path(output)
    return target.with_name(f".{target.name}{REPORT_OUTPUT_TRANSACTION_SUFFIX}")


@contextmanager
def _destination_lock(output: Path) -> Iterator[None]:
    """Exclude another local process for this destination, including recovery.

    Stable zero-byte lock names live in the account's local temporary directory,
    not beside the report. Do not unlink a lock file while another process may
    have opened it. The OS releases the lock when a process exits. Independent
    hosts/filesystems without a shared local lock are not serialized by this.
    """
    account = str(os.getuid()) if hasattr(os, "getuid") else "user"
    lock_root = Path(tempfile.gettempdir()) / f"stratovey-report-locks-v1-{account}"
    lock_root.mkdir(mode=0o700, exist_ok=True)
    if lock_root.is_symlink() or not lock_root.is_dir():
        raise ReportOutputTransactionError("Unsafe report lock directory")
    if sys.platform != "win32" and lock_root.stat().st_uid != os.getuid():
        raise ReportOutputTransactionError("Report lock directory belongs to another account")
    key = os.path.normcase(os.fspath(output.parent.resolve() / output.name))
    path = lock_root / (sha256(os.fsencode(key)).hexdigest() + ".lock")
    if path.is_symlink():
        raise ReportOutputTransactionError("Unsafe report lock file")
    try:
        descriptor = os.open(path, os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0), 0o600)
    except OSError as exc:
        raise ReportOutputTransactionError("Report destination lock cannot be opened") from exc
    try:
        if not stat.S_ISREG(os.fstat(descriptor).st_mode) or path.is_symlink():
            raise ReportOutputTransactionError("Unsafe report lock file")
        try:
            if sys.platform == "win32":
                import msvcrt

                msvcrt.locking(descriptor, msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise ReportOutputTransactionError("Report destination is already in use or cannot be locked") from exc
        yield
    finally:
        os.close(descriptor)


class ReportConsentChanged(FileExistsError):
    """The names or file identities no longer match the user's choice."""


@dataclass(frozen=True, slots=True)
class ReportOverwriteConsent:
    single_file_only: bool
    files: tuple[tuple[Path, _JournalStamp | None], ...]
    parent_identity: tuple[int, int] | None

    @property
    def existing_paths(self) -> tuple[Path, ...]:
        return tuple(path for path, stamp in self.files if stamp is not None)


def capture_report_overwrite_consent(
    output: str | Path, *, single_file_only: bool = False,
) -> ReportOverwriteConsent:
    """Include absent names so a later arrival cannot inherit consent."""
    original = Path(output)
    target = original.parent.resolve() / original.name
    try:
        parent = target.parent.stat()
    except FileNotFoundError:
        parent_identity = None
    else:
        if not stat.S_ISDIR(parent.st_mode) or not parent.st_ino:
            raise FileExistsError(target.parent)
        parent_identity = (parent.st_dev, parent.st_ino)
    sidecar = passport_sidecar_path(target)
    pages = () if single_file_only else _verified_series_paths(target, sidecar)
    return ReportOverwriteConsent(
        single_file_only,
        tuple((path, _file_stamp(path)) for path in (target, sidecar, *pages)),
        parent_identity,
    )


def _check_consent(
    target: Path, consent: ReportOverwriteConsent, single_file_only: bool,
) -> None:
    try:
        current = capture_report_overwrite_consent(target, single_file_only=single_file_only)
    except OSError as exc:
        raise ReportConsentChanged("Report destination changed after overwrite confirmation") from exc
    if current != consent:
        raise ReportConsentChanged("Report destination changed after overwrite confirmation")


def execute_report_output_transaction(
    output: str | Path,
    producer: Callable[[Path], Path | Sequence[Path]],
    passport: ReportPassport,
    *,
    overwrite: bool = False,
    validate_before_publish: Callable[[], None] | None = None,
    single_file_only: bool = False,
    consent: ReportOverwriteConsent | None = None,
) -> ReportOutputTransactionResult:
    """Render and publish a recoverable report under a destination-specific lock."""
    with _destination_lock(Path(output)):
        return _execute_report_output_transaction(
            output, producer, passport, overwrite=overwrite,
            validate_before_publish=validate_before_publish, single_file_only=single_file_only, consent=consent,
        )


def _execute_report_output_transaction(
    output: str | Path,
    producer: Callable[[Path], Path | Sequence[Path]],
    passport: ReportPassport,
    *,
    overwrite: bool = False,
    validate_before_publish: Callable[[], None] | None = None,
    single_file_only: bool = False,
    consent: ReportOverwriteConsent | None = None,
) -> ReportOutputTransactionResult:
    """Render output and passport as one recoverable filesystem transaction.

    The producer writes only inside a staging directory. The transaction fingerprints the
    completed staged bytes, signs the final passport, journals backups and replacements, then
    verifies the installed files before declaring the transaction committed. The optional
    validator runs after staging both artifacts and before replacing existing outputs.
    Single-file publishers must opt in to single_file_only: only the requested
    output and its passport may be replaced; legacy numbered-page cleanup is
    never run for that transaction. Page-series exporters may replace the
    requested output and only numbered pages owned by its verified passport.
    An unrelated numbered destination is a collision, not overwrite consent.
    """

    target = Path(output)
    if consent is not None:
        _check_consent(target, consent, single_file_only)
    target.parent.mkdir(parents=True, exist_ok=True)
    recovered = os.path.lexists(report_transaction_journal_path(target))
    _recover_from_journal(report_transaction_journal_path(target))
    if consent is not None and recovered:
        _check_consent(target, consent, single_file_only)
    sidecar = passport_sidecar_path(target)
    if consent is None:
        # Programmatic callers authorize the set present before rendering.
        approved = {path: _file_stamp(path) for path in (target, sidecar)}
        owned = _verified_series_paths(target, sidecar) if overwrite and not single_file_only else ()
        approved.update((path, _file_stamp(path)) for path in owned)
    else:
        # Never rebase the approved identities on a later filesystem snapshot.
        # Use the caller spelling for internal relative-path comparisons, but
        # retain each identity from the original confirmation without resampling.
        paths = tuple(target.parent / path.name for path, _ in consent.files)
        approved = {path: stamp for path, (_, stamp) in zip(paths, consent.files, strict=True)}
        owned = paths[2:]
    if not overwrite:
        for path, stamp in approved.items():
            if stamp is not None:
                raise FileExistsError(path)

    workspace = Path(
        tempfile.mkdtemp(prefix=f".{target.name}.report-txn-", dir=target.parent)
    )
    journal = report_transaction_journal_path(target)
    try:
        journal_stamp = _write_journal(journal, target, workspace, "rendering", ())
    except Exception:
        shutil.rmtree(workspace, ignore_errors=True)
        raise
    staged_target = workspace / target.name

    try:
        produced_value = producer(staged_target)
        staged_outputs = _normalize_staged_outputs(produced_value, workspace)
        final_outputs = tuple(target.parent / path.relative_to(workspace) for path in staged_outputs)
        if single_file_only and final_outputs != (target,):
            raise ReportOutputTransactionError("Single-file transaction must produce only the requested output")
        if not single_file_only and final_outputs != _series_output_paths(target, len(final_outputs)):
            raise ReportOutputTransactionError("Page-series transaction produced unexpected output names")
        if len(set(final_outputs)) != len(final_outputs):
            raise ReportOutputTransactionError("Транзакция содержит повторяющиеся output-файлы")
        if owned and _verified_series_paths(target, sidecar) != owned:
            raise FileExistsError(sidecar)
        for destination in final_outputs:
            if destination.is_symlink() or (destination.exists() and not destination.is_file()):
                raise FileExistsError(destination)
            if destination != target:
                own_sidecar = passport_sidecar_path(destination)
                own_journal = report_transaction_journal_path(destination)
                if (
                    own_sidecar.exists() or own_sidecar.is_symlink()
                    or own_journal.exists() or own_journal.is_symlink()
                ):
                    raise FileExistsError(destination)
            if destination.exists() and (
                not overwrite or (destination != target and destination not in owned)
            ):
                raise FileExistsError(destination)

        finalized_passport = finalize_report_passport(
            passport,
            staged_outputs,
            artifact_names=tuple(path.name for path in final_outputs),
        )
        staged_sidecar = write_report_passport(
            finalized_passport,
            staged_target,
            overwrite=False,
        )

        obsolete = tuple(path for path in owned if path not in final_outputs)
        if overwrite and not single_file_only and target not in final_outputs and target.exists():
            obsolete += (target,)
        destinations: list[tuple[Path, Path | None]] = list(zip(final_outputs, staged_outputs, strict=True))
        destinations.append((sidecar, staged_sidecar))
        destinations.extend((path, None) for path in obsolete)
        operations = _build_operations(workspace, destinations, approved=approved)
        if validate_before_publish is not None:
            validate_before_publish()
        for operation in operations:
            if _file_stamp(operation.destination) != operation.original_stamp:
                raise FileExistsError(operation.destination)
        journal_stamp = _write_journal(journal, target, workspace, "prepared", operations, expected=journal_stamp)

        for operation in operations:
            if operation.existed:
                operation.backup.parent.mkdir(parents=True, exist_ok=True)
                if _file_stamp(operation.destination) != operation.original_stamp:
                    raise FileExistsError(operation.destination)
                os.link(operation.destination, operation.backup)
                if (_file_stamp(operation.backup) != operation.original_stamp
                        or not operation.destination.samefile(operation.backup)):
                    raise ReportOutputRecoveryError("Backup changed before publication")
                operation.destination.unlink()
        _sync_directory(target.parent)
        journal_stamp = _write_journal(journal, target, workspace, "backed-up", operations, expected=journal_stamp)

        for operation in operations:
            if operation.staged is not None:
                operation.destination.parent.mkdir(parents=True, exist_ok=True)
                _install_operation(operation)
        _sync_directory(target.parent)
        _verify_installed_outputs(finalized_passport, final_outputs, sidecar)
        journal_stamp = _write_journal(journal, target, workspace, "committed", operations, expected=journal_stamp)
        _require_owned_journal(journal, workspace, journal_stamp)
        _cleanup_committed_transaction(journal, workspace, operations)
        _remove_journal(journal, workspace, journal_stamp)
        return ReportOutputTransactionResult(
            output_paths=final_outputs,
            passport_path=sidecar,
            passport=finalized_passport,
        )
    except Exception:
        try:
            _require_owned_journal(journal, workspace, journal_stamp)
            _recover_from_journal(journal)
        except ReportOutputRecoveryError:
            raise
        raise


def recover_report_output_transaction(output: str | Path) -> bool:
    """Recover one interrupted report transaction associated with *output*.

    Returns ``True`` when a journal was found and recovered or cleaned up.
    """

    with _destination_lock(Path(output)):
        journal = report_transaction_journal_path(output)
        if not os.path.lexists(journal):
            return False
        _recover_from_journal(journal)
        return True


def recover_report_output_transactions(directory: str | Path) -> tuple[Path, ...]:
    root = Path(directory)
    recovered: list[Path] = []
    if not root.exists():
        return ()
    pattern = f".*{REPORT_OUTPUT_TRANSACTION_SUFFIX}"
    for journal in sorted(root.glob(pattern)):
        output = root / journal.name[1:-len(REPORT_OUTPUT_TRANSACTION_SUFFIX)]
        if recover_report_output_transaction(output):
            recovered.append(journal)
    return tuple(recovered)


def _normalize_staged_outputs(
    value: Path | Sequence[Path], workspace: Path
) -> tuple[Path, ...]:
    raw = (value,) if isinstance(value, Path) else tuple(value)
    if not raw:
        raise ReportOutputTransactionError("Producer не создал ни одного output-файла")
    resolved_workspace = workspace.resolve()
    outputs: list[Path] = []
    for item in raw:
        path = Path(item)
        try:
            path.resolve().relative_to(resolved_workspace)
        except ValueError as exc:
            raise ReportOutputTransactionError(
                "Producer попытался записать output за пределами staging-каталога"
            ) from exc
        if path.resolve().parent != resolved_workspace:
            raise ReportOutputTransactionError(
                "Producer должен создавать output-файлы в корне staging-каталога"
            )
        if not path.is_file() or path.stat().st_size <= 0:
            raise ReportOutputTransactionError(f"Output-файл не создан или пуст: {path.name}")
        outputs.append(path)
    return tuple(outputs)


def _build_operations(
    workspace: Path,
    destinations: Sequence[tuple[Path, Path | None]],
    *, approved: dict[Path, _JournalStamp | None],
) -> tuple[_Operation, ...]:
    backup_root = workspace / "backups"
    operations: list[_Operation] = []
    seen: set[Path] = set()
    for index, (destination, staged) in enumerate(destinations, start=1):
        original = approved.get(destination)
        destination = destination.parent.resolve() / destination.name
        if destination.is_symlink() or (destination.exists() and not destination.is_file()):
            raise FileExistsError(destination)
        if _file_stamp(destination) != original:
            raise FileExistsError(destination)
        staged_stamp = _file_stamp(staged) if staged is not None else None
        if staged is not None and staged_stamp is None:
            raise FileNotFoundError(staged)
        if destination in seen:
            continue
        seen.add(destination)
        backup = backup_root / f"{index:04d}-{destination.name}"
        operations.append(
            _Operation(
                destination=destination,
                staged=staged.resolve() if staged is not None else None,
                backup=backup.resolve(),
                existed=original is not None,
                exclusive_sha256=staged_stamp[3] if staged_stamp else None,
                original_stamp=original,
                staged_stamp=staged_stamp,
            )
        )
    return tuple(operations)


def _series_output_paths(target: Path, count: int) -> tuple[Path, ...]:
    if count == 1:
        return (target,)
    return tuple(
        target.with_name(f"{target.stem}_page_{index:03d}{target.suffix}")
        for index in range(1, count + 1)
    )


def _verified_series_paths(target: Path, sidecar: Path) -> tuple[Path, ...]:
    # A matching filename is not proof of ownership. The previous passport
    # must describe the exact ordered series and every byte must still match.
    # A separate passport/journal at a page path also reserves it independently.
    if not sidecar.is_file() or sidecar.is_symlink():
        return ()
    try:
        payload = json.loads(sidecar.read_text(encoding="utf-8"))
        artifacts = payload.get("artifacts") if isinstance(payload, dict) else None
        if not isinstance(artifacts, list) or len(artifacts) < 2:
            return ()
        paths = _series_output_paths(target, len(artifacts))
        for index, (artifact, path) in enumerate(zip(artifacts, paths, strict=True), start=1):
            if (
                not isinstance(artifact, dict)
                or artifact.get("file_name") != path.name
                or artifact.get("role") != "page"
                or artifact.get("page_number") != index
                or not path.is_file()
                or path.is_symlink()
                or passport_sidecar_path(path).exists()
                or passport_sidecar_path(path).is_symlink()
                or report_transaction_journal_path(path).exists()
                or report_transaction_journal_path(path).is_symlink()
            ):
                return ()
        if load_report_passport(sidecar) != payload:
            return ()
    except (OSError, UnicodeError, json.JSONDecodeError, ReportPassportError):
        return ()
    return paths


def _is_reparse(info: os.stat_result) -> bool:
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    )


def _read_journal_bytes(journal: Path) -> tuple[bytes, _JournalStamp]:
    try:
        before = journal.lstat()
        if (_is_reparse(before) or not stat.S_ISREG(before.st_mode)
                or not 0 < before.st_size <= _MAX_JOURNAL_BYTES):
            raise ReportOutputRecoveryError("Invalid report journal file")
        flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
        with os.fdopen(os.open(journal, flags), "rb") as stream:
            opened = os.fstat(stream.fileno())
            data = stream.read(_MAX_JOURNAL_BYTES + 1)
            after = os.fstat(stream.fileno())
        current = journal.lstat()
        identity = (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns)
        if (len(data) != before.st_size or any(
            (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns) != identity
            or _is_reparse(info) for info in (opened, after, current)
        )):
            raise ReportOutputRecoveryError("Report journal changed while reading")
        return data, (before.st_dev, before.st_ino, before.st_size, sha256(data).hexdigest())
    except OSError as exc:
        raise ReportOutputRecoveryError(f"Report journal cannot be read: {journal}") from exc


def _unique_json_fields(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ReportOutputRecoveryError("Duplicate report journal field")
        result[key] = value
    return result


def _require_owned_journal(journal: Path, workspace: Path, expected: _JournalStamp) -> None:
    _data, current = _read_journal_bytes(journal)
    if current != expected:
        raise ReportOutputRecoveryError(f"Report journal changed; staging retained: {workspace}")


def _write_journal(
    journal: Path, target: Path, workspace: Path, stage: str, operations: Iterable[_Operation],
    *, expected: _JournalStamp | None = None,
) -> _JournalStamp:
    payload = {
        "schema_version": REPORT_OUTPUT_TRANSACTION_SCHEMA_VERSION,
        "primary_output": str(target.parent.resolve() / target.name),
        "workspace": str(workspace.resolve()),
        "stage": stage,
        "operations": [operation.payload() for operation in operations],
    }
    data = (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")
    if len(data) > _MAX_JOURNAL_BYTES:
        raise ReportOutputTransactionError("Report transaction journal is too large")
    if expected is not None:
        _require_owned_journal(journal, workspace, expected)
    descriptor, name = tempfile.mkstemp(prefix=".journal-", suffix=".tmp", dir=workspace)
    temporary = Path(name)
    identity = os.fstat(descriptor)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        if expected is None:
            # The fixed journal name may have appeared after recovery and
            # staging began. Never replace it on the initial publication.
            publish_staged_file(temporary, journal, overwrite=False)
        else:
            _require_owned_journal(journal, workspace, expected)
            _replace_file(temporary, journal)
        _sync_directory(journal.parent)
        _saved, stamp = _read_journal_bytes(journal)
        if stamp != (identity.st_dev, identity.st_ino, len(data), sha256(data).hexdigest()):
            raise ReportOutputRecoveryError(f"Report journal replaced; staging retained: {workspace}")
        return stamp
    finally:
        try:
            info = temporary.lstat()
            if not _is_reparse(info) and (info.st_dev, info.st_ino) == (identity.st_dev, identity.st_ino):
                temporary.unlink()
        except FileNotFoundError:
            pass


def _parse_stamp(value: object) -> _JournalStamp:
    if (not isinstance(value, list) or len(value) != 4
            or any(type(n) is not int or n < 0 for n in value[:3])
            or not value[1] or not isinstance(value[3], str) or len(value[3]) != 64
            or any(c not in "0123456789abcdef" for c in value[3])):
        raise ReportOutputRecoveryError("Invalid report file identity")
    return value[0], value[1], value[2], value[3]


def _read_journal(journal: Path) -> tuple[str, Path, tuple[_Operation, ...], _JournalStamp]:
    try:
        data, stamp = _read_journal_bytes(journal)
        payload = json.loads(data.decode("utf-8"), object_pairs_hook=_unique_json_fields)
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ReportOutputRecoveryError(
            f"Не удалось прочитать журнал report-транзакции: {journal}"
        ) from exc
    if (not isinstance(payload, dict) or type(payload.get("schema_version")) is not int
            or payload.get("schema_version") not in (1, 2, REPORT_OUTPUT_TRANSACTION_SCHEMA_VERSION)):
        raise ReportOutputRecoveryError("Неподдерживаемый журнал report-транзакции")
    stage = payload.get("stage")
    workspace_value = payload.get("workspace")
    operation_values = payload.get("operations")
    if (not isinstance(stage, str) or stage not in ("rendering", "prepared", "backed-up", "committed") or not isinstance(workspace_value, str) or not isinstance(operation_values, list)
            or len(operation_values) > _MAX_OPERATIONS or (stage == "rendering" and operation_values)):
        raise ReportOutputRecoveryError("Журнал report-транзакции имеет неверную структуру")
    workspace = Path(workspace_value)
    operations: list[_Operation] = []
    for item in operation_values:
        if not isinstance(item, dict):
            raise ReportOutputRecoveryError("Журнал содержит повреждённую файловую операцию")
        destination = item.get("destination")
        backup = item.get("backup")
        staged = item.get("staged")
        existed = item.get("existed")
        if not isinstance(destination, str) or not isinstance(backup, str) or not isinstance(existed, bool):
            raise ReportOutputRecoveryError("Журнал содержит неполную файловую операцию")
        if staged is not None and not isinstance(staged, str):
            raise ReportOutputRecoveryError("Журнал содержит неверный staged path")
        if payload["schema_version"] >= 2 and "exclusive_sha256" not in item:
            raise ReportOutputRecoveryError("Invalid exclusive publication journal")
        digest = item.get("exclusive_sha256") if payload["schema_version"] >= 2 else None
        if digest is not None and (
            not isinstance(digest, str) or len(digest) != 64
            or any(char not in "0123456789abcdef" for char in digest)
            or (existed and payload["schema_version"] == 2) or staged is None
        ):
            raise ReportOutputRecoveryError("Invalid exclusive publication journal")
        original_stamp = staged_stamp = None
        if payload["schema_version"] == 3:
            if existed:
                original_stamp = _parse_stamp(item.get("original_stamp"))
            if staged is not None:
                staged_stamp = _parse_stamp(item.get("staged_stamp"))
            if (digest != (staged_stamp[3] if staged_stamp else None)
                    or (not existed and item.get("original_stamp") is not None)
                    or (staged is None and item.get("staged_stamp") is not None)):
                raise ReportOutputRecoveryError("Inconsistent report file identity")
        operations.append(
            _Operation(
                destination=Path(destination),
                staged=Path(staged) if staged is not None else None,
                backup=Path(backup),
                existed=existed,
                exclusive_sha256=digest,
                original_stamp=original_stamp,
                staged_stamp=staged_stamp,
            )
        )
    result = tuple(operations)
    _validate_recovery_paths(journal, workspace, result, payload.get("primary_output"))
    return stage, workspace, result, stamp


def _validate_recovery_paths(
    journal: Path, workspace: Path, operations: Sequence[_Operation], primary_value: object,
) -> None:
    root = journal.parent.resolve()
    if not journal.name.startswith(".") or not journal.name.endswith(REPORT_OUTPUT_TRANSACTION_SUFFIX):
        raise ReportOutputRecoveryError("Invalid report journal filename")
    target_name = journal.name[1:-len(REPORT_OUTPUT_TRANSACTION_SUFFIX)]
    if not target_name or target_name in (".", ".."):
        raise ReportOutputRecoveryError("Invalid report journal target")
    target = root / target_name
    if not isinstance(primary_value, str) or Path(primary_value) != target:
        raise ReportOutputRecoveryError("Journal primary target does not match its filename")
    if workspace.parent != root or not workspace.name.startswith(f".{target.name}.report-txn-"):
        raise ReportOutputRecoveryError("Journal workspace does not match its target")
    if workspace.resolve() != workspace:
        raise ReportOutputRecoveryError("Unsafe report staging path")

    def require_kind(path: Path, *, directory: bool) -> None:
        try:
            info = path.lstat()
        except FileNotFoundError:
            return
        kind = stat.S_ISDIR if directory else stat.S_ISREG
        if _is_reparse(info) or not kind(info.st_mode):
            raise ReportOutputRecoveryError(f"Unsafe report journal path: {path}")

    require_kind(workspace, directory=True)
    require_kind(workspace / "backups", directory=True)
    sidecar = passport_sidecar_path(target)
    page_prefix = f"{target.stem}_page_"
    seen: set[str] = set()
    for index, operation in enumerate(operations, start=1):
        destination = operation.destination
        name = destination.name
        page_number = name[len(page_prefix): -len(target.suffix) or None] if name.startswith(page_prefix) and name.endswith(target.suffix) else ""
        page_valid = (len(page_number) >= 3 and page_number.isascii() and page_number.isdecimal()
                      and len(page_number) <= 8 and int(page_number) > 0
                      and page_number == f"{int(page_number):03d}")
        key = os.path.normcase(name)
        if destination.parent != root or (destination not in (target, sidecar) and not page_valid) or key in seen:
            raise ReportOutputRecoveryError(f"Journal destination is not reserved by this report: {destination}")
        seen.add(key)
        if operation.backup != workspace / "backups" / f"{index:04d}-{name}":
            raise ReportOutputRecoveryError("Invalid report backup path")
        if operation.staged is not None and operation.staged != workspace / name:
            raise ReportOutputRecoveryError("Invalid report staged path")
        if operation.staged is None and not operation.existed:
            raise ReportOutputRecoveryError("Invalid obsolete report operation")
        require_kind(operation.backup, directory=False)
        if operation.staged is not None:
            require_kind(operation.staged, directory=False)


def _remove_journal(journal: Path, workspace: Path, expected: _JournalStamp) -> None:
    # Cleanup may have taken a long time. Never rely on the pre-cleanup stamp alone.
    _require_owned_journal(journal, workspace, expected)
    journal.unlink()
    _sync_directory(journal.parent)


def _rollback_recorded(operation: _Operation) -> bool:
    """Restore a v3 backup without reclaiming an independently occupied name."""
    staged, destination, backup = operation.staged, operation.destination, operation.backup
    if staged is not None and operation.staged_stamp is not None:
        current = _file_stamp(staged)
        if current is not None and current[:2] != operation.staged_stamp[:2]:
            return False
    saved = _file_stamp(backup)
    if saved is not None and saved != operation.original_stamp:
        return False
    if saved is None and operation.existed:
        # Not backed up yet, or already restored on a previous recovery pass.
        return _file_stamp(destination) == operation.original_stamp
    if _exclusive_output_is_owned(operation):
        destination.unlink()
    if saved is not None:
        if not os.path.lexists(destination):
            os.link(backup, destination)
        if _file_stamp(destination) != saved or not backup.samefile(destination):
            return False
        backup.unlink()
    return True


def _recover_from_journal(journal: Path) -> None:
    if not os.path.lexists(journal):
        return
    stage, workspace, operations, stamp = _read_journal(journal)
    try:
        if stage == "committed":
            _verify_committed_set(journal, operations)
            _require_owned_journal(journal, workspace, stamp)
            _cleanup_committed_transaction(journal, workspace, operations)
            _remove_journal(journal, workspace, stamp)
            return
        conflict = False
        for operation in reversed(operations):
            if operation.original_stamp is not None or operation.staged_stamp is not None:
                if not _rollback_recorded(operation):
                    conflict = True
                continue
            # Compatibility with journals created before identity stamps.
            if operation.exclusive_sha256 is not None:
                # Exclusive publication keeps the staged inode and recorded
                # bytes until commit. Never remove a different destination.
                if _exclusive_output_is_owned(operation):
                    operation.destination.unlink()
                continue
            if operation.backup.exists():
                if operation.destination.exists():
                    operation.destination.unlink()
                operation.destination.parent.mkdir(parents=True, exist_ok=True)
                _replace_file(operation.backup, operation.destination)
            elif not operation.existed and operation.destination.exists():
                operation.destination.unlink()
        _sync_directory(journal.parent)
        if conflict:
            raise ReportOutputRecoveryError("Report ownership conflict; backups retained")
        _require_owned_journal(journal, workspace, stamp)
        if workspace.exists():
            shutil.rmtree(workspace)
        _remove_journal(journal, workspace, stamp)
    except Exception as exc:
        raise ReportOutputRecoveryError(
            f"Не удалось восстановить report-транзакцию: {journal}"
        ) from exc


def _verify_committed_set(journal: Path, operations: Sequence[_Operation]) -> None:
    """Only retire backups when the installed set still matches its passport."""
    target = journal.parent.resolve() / journal.name[1:-len(REPORT_OUTPUT_TRANSACTION_SUFFIX)]
    sidecar = passport_sidecar_path(target)
    installed: dict[Path, _JournalStamp] = {}
    for operation in operations:
        current = _file_stamp(operation.destination)
        if operation.staged is None:
            if current is not None:
                raise ReportOutputRecoveryError("Obsolete output reappeared")
            continue
        if (current is None
                or (operation.staged_stamp is not None and current != operation.staged_stamp)
                or (operation.exclusive_sha256 is not None and current[3] != operation.exclusive_sha256)):
            raise ReportOutputRecoveryError("Committed file missing or changed")
        installed[operation.destination] = current

    # v1 and v2 overwrite journals have no staged identities. Existence alone
    # cannot establish that the files match the committed report.
    if sidecar not in installed or len(installed) < 2:
        raise ReportOutputRecoveryError("Incomplete committed report")
    artifacts = load_report_passport(sidecar).get("artifacts")
    expected = {path.name for path in installed if path != sidecar}
    if (not isinstance(artifacts, list) or len(artifacts) != len(expected)
            or {item["file_name"] for item in artifacts} != expected):
        raise ReportOutputRecoveryError("Committed passport does not cover the report")
    if any(_file_stamp(path) != stamp for path, stamp in installed.items()):
        raise ReportOutputRecoveryError("Committed files changed during verification")


def _cleanup_committed_transaction(
    journal: Path,
    workspace: Path,
    operations: Sequence[_Operation],
) -> None:
    for operation in operations:
        if ((operation.original_stamp is not None or operation.staged_stamp is not None)
                and _file_stamp(operation.backup) not in (None, operation.original_stamp)):
            raise ReportOutputRecoveryError("Backup changed during cleanup")
        if operation.staged_stamp is not None and operation.staged is not None:
            if _file_stamp(operation.staged) not in (None, operation.staged_stamp):
                raise ReportOutputRecoveryError("Staging changed during cleanup")
    if workspace.exists():
        shutil.rmtree(workspace)


def _verify_installed_outputs(
    passport: ReportPassport,
    output_paths: Sequence[Path],
    sidecar: Path,
) -> None:
    if not sidecar.exists():
        raise ReportOutputTransactionError("Passport sidecar не установлен")
    loaded = load_report_passport(sidecar)
    if loaded.get("passport_sha256") != passport.passport_sha256:
        raise ReportOutputTransactionError("Установлен неверный Report Passport")
    verify_report_output_artifacts(passport.payload(), sidecar.parent)
    expected = {item.file_name for item in passport.artifacts}
    actual = {path.name for path in output_paths}
    if expected != actual:
        raise ReportOutputTransactionError("Установленные output-файлы не совпадают с паспортом")


def _file_stamp(path: Path) -> _JournalStamp | None:
    try:
        before = path.lstat()
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(before.st_mode) or _is_reparse(before) or not before.st_ino:
        raise FileExistsError(path)
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    with os.fdopen(os.open(path, flags), "rb") as stream:
        opened = os.fstat(stream.fileno())
        digest = file_digest(stream, "sha256").hexdigest()
        after = os.fstat(stream.fileno())
    identity = before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns
    if any(_is_reparse(info) or (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns) != identity
           for info in (opened, after, path.lstat())):
        raise FileExistsError(path)
    return before.st_dev, before.st_ino, before.st_size, digest


def _exclusive_output_is_owned(operation: _Operation) -> bool:
    staged, destination = operation.staged, operation.destination
    if staged is None or staged.is_symlink() or destination.is_symlink():
        return False
    try:
        stamp = _file_stamp(staged)
        return (
            stamp is not None and stamp[3] == operation.exclusive_sha256
            and (operation.staged_stamp is None or stamp == operation.staged_stamp)
            and os.path.samefile(staged, destination)
        )
    except FileNotFoundError:
        return False


def _install_operation(operation: _Operation) -> None:
    assert operation.staged is not None
    if _file_stamp(operation.staged) != operation.staged_stamp:
        raise ReportOutputRecoveryError("Staging changed before publication")
    os.link(operation.staged, operation.destination)


def _replace_file(source: Path, destination: Path) -> None:
    os.replace(source, destination)


def _sync_directory(directory: Path) -> None:
    if os.name == "nt":
        return
    try:
        descriptor = os.open(directory, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(descriptor)
    except OSError:
        pass
    finally:
        os.close(descriptor)
