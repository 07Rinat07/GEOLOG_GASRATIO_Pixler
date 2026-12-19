from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import faulthandler
import json
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import platform
import shutil
import sys
import threading
import time
from types import TracebackType
import uuid
from typing import Any, Callable, cast
from zipfile import ZIP_DEFLATED, ZipFile

from geoworkbench.brand import APPLICATION_DISPLAY_NAME
from geoworkbench.services.build_identity import BuildIdentity, resolve_build_identity


_LOGGER_NAME = "geoworkbench"
_CURRENT: "ApplicationLogManager | None" = None
_PREVIOUS_SYS_EXCEPTOOK: Callable[..., Any] | None = None
_PREVIOUS_THREAD_EXCEPTOOK: Callable[..., Any] | None = None
_WITS0_DIAGNOSTIC_MAX_JOURNALS = 8
_WITS0_DIAGNOSTIC_MAX_JOURNAL_BYTES = 512 * 1024
_WITS0_JOURNAL_FIELDS = (
    "event",
    "at",
    "run_id",
    "connection_id",
    "peer",
    "reason",
    "bytes_received",
    "frames_received",
    "parse_error_count",
    "raw_file",
)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _utc_timestamp() -> str:
    return _utc_now().isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _safe_value(value: object) -> str:
    text = str(value).replace("\r", "\\r").replace("\n", "\\n")
    return text if len(text) <= 600 else text[:597] + "..."


def _context_text(context: dict[str, object]) -> str:
    if not context:
        return ""
    return " | " + " ".join(
        f"{key}={json.dumps(_safe_value(value), ensure_ascii=False)}"
        for key, value in sorted(context.items())
        if value is not None
    )


def _file_tail(path: Path, *, max_bytes: int) -> bytes:
    """Read a bounded tail of a file without retaining a partial first line."""

    try:
        size = path.stat().st_size
        with path.open("rb") as stream:
            if size <= max_bytes:
                return stream.read()
            stream.seek(-max_bytes, os.SEEK_END)
            chunk = stream.read(max_bytes)
    except OSError:
        return b""
    first_newline = chunk.find(b"\n")
    return chunk[first_newline + 1 :] if first_newline >= 0 else b""


def _safe_raw_filename(value: object) -> str | None:
    if value is None:
        return None
    normalized = str(value).replace("\\", "/").rstrip("/")
    if not normalized:
        return None
    return normalized.rsplit("/", 1)[-1]


def _sanitized_wits0_journal(path: Path) -> bytes:
    """Return bounded allowlisted WITS0 lifecycle JSONL for support diagnostics."""

    payload = _file_tail(path, max_bytes=_WITS0_DIAGNOSTIC_MAX_JOURNAL_BYTES)
    if not payload:
        return b""
    sanitized_lines: list[str] = []
    for raw_line in payload.decode("utf-8", errors="replace").splitlines():
        try:
            record = json.loads(raw_line)
        except (TypeError, ValueError):
            continue
        if not isinstance(record, dict):
            continue
        sanitized: dict[str, object] = {}
        for field in _WITS0_JOURNAL_FIELDS:
            if field not in record or record[field] is None:
                continue
            if field == "raw_file":
                filename = _safe_raw_filename(record[field])
                if filename is not None:
                    sanitized[field] = filename
            else:
                sanitized[field] = record[field]
        if sanitized:
            sanitized_lines.append(
                json.dumps(sanitized, ensure_ascii=False, separators=(",", ":"))
            )
    if not sanitized_lines:
        return b""
    return ("\n".join(sanitized_lines) + "\n").encode("utf-8")


@dataclass(frozen=True, slots=True)
class DiagnosticBundleResult:
    path: Path
    included_files: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class DiagnosticResetResult:
    deleted_files: int
    deleted_directories: int
    freed_bytes: int
    failed_paths: tuple[str, ...] = ()


class ApplicationLogManager:
    """Persistent rotating diagnostics for application, Qt and support events.

    The manager intentionally writes human-readable UTF-8 logs rather than a
    database.  A user can attach the current log or a generated diagnostics ZIP
    without exposing project datasets, LAS values or saved forms.
    """

    def __init__(
        self,
        log_directory: str | Path,
        *,
        application_version: str,
        max_bytes: int = 5 * 1024 * 1024,
        backup_count: int = 5,
        build_identity: BuildIdentity | None = None,
        session_id: str | None = None,
    ) -> None:
        self.log_directory = Path(log_directory).expanduser().resolve()
        self.log_directory.mkdir(parents=True, exist_ok=True)
        self.application_version = str(application_version)
        self.build_identity = build_identity or resolve_build_identity(self.application_version)
        if self.build_identity.version != self.application_version:
            raise ValueError("build identity version must match application_version")
        self.session_id = str(session_id or uuid.uuid4().hex)
        if not self.session_id.strip():
            raise ValueError("session_id must not be empty")
        self.current_log_path = self.log_directory / "geolog.log"
        self.crash_log_path = self.log_directory / "geolog-crash.log"
        self._closed = False
        self._maintenance_lock = threading.RLock()
        self._max_bytes = max(1024, int(max_bytes))
        self._backup_count = max(1, int(backup_count))
        self._logger = logging.getLogger(_LOGGER_NAME)
        self._logger.setLevel(logging.DEBUG)
        self._logger.propagate = False
        self._logger.handlers.clear()
        self._open_runtime_targets()
        logging.captureWarnings(True)
        self.event(
            "application.logging.started",
            version=self.application_version,
            build_identity=self.build_identity.display,
            commit=self.build_identity.commit,
            commit_source=self.build_identity.source,
            session_id=self.session_id,
            python=sys.version.split()[0],
            platform=platform.platform(),
            pid=os.getpid(),
            log_file=self.current_log_path,
        )

    def _open_runtime_targets(self) -> None:
        self.log_directory.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(
            self.current_log_path,
            maxBytes=self._max_bytes,
            backupCount=self._backup_count,
            encoding="utf-8",
            delay=False,
        )
        handler.setLevel(logging.DEBUG)
        formatter = logging.Formatter(
            "%(asctime)s.%(msecs)03dZ | %(levelname)s | %(threadName)s | "
            "%(name)s | %(message)s",
            datefmt="%Y-%m-%dT%H:%M:%S",
        )
        formatter.converter = time.gmtime
        handler.setFormatter(formatter)
        self._logger.addHandler(handler)
        self._handler = handler
        self._crash_handle = self.crash_log_path.open(
            "a", encoding="utf-8", buffering=1
        )
        self._write_crash_boundary("START")
        try:
            faulthandler.enable(file=self._crash_handle, all_threads=True)
        except (RuntimeError, OSError):
            pass

    def _write_crash_boundary(self, state: str) -> None:
        try:
            self._crash_handle.write(
                f"=== {APPLICATION_DISPLAY_NAME} SESSION "
                f"{state} at={_utc_timestamp()} session_id={self.session_id} "
                f"build={self.build_identity.display} "
                f"commit={self.build_identity.commit} ===\n"
            )
            self._crash_handle.flush()
        except (AttributeError, OSError, ValueError):
            pass

    def _close_runtime_targets(self) -> None:
        try:
            faulthandler.disable()
        except RuntimeError:
            pass
        handler = getattr(self, "_handler", None)
        if handler is not None:
            try:
                handler.flush()
                handler.close()
            finally:
                self._logger.removeHandler(handler)
        crash_handle = getattr(self, "_crash_handle", None)
        if crash_handle is not None:
            try:
                self._write_crash_boundary("STOP")
                crash_handle.flush()
                crash_handle.close()
            except Exception:
                pass

    @property
    def logger(self) -> logging.Logger:
        return self._logger

    def event(self, event: str, *, level: int = logging.INFO, **context: object) -> None:
        self._logger.log(level, "event=%s%s", event, _context_text(context))

    def warning(self, event: str, **context: object) -> None:
        self.event(event, level=logging.WARNING, **context)

    def error(self, event: str, **context: object) -> None:
        self.event(event, level=logging.ERROR, **context)

    def exception(
        self,
        event: str,
        exc: BaseException,
        *,
        context: dict[str, object] | None = None,
    ) -> None:
        self._logger.error(
            "event=%s%s",
            event,
            _context_text(
                {
                    **(context or {}),
                    "exception_type": type(exc).__name__,
                    "exception": str(exc),
                }
            ),
            exc_info=(type(exc), exc, exc.__traceback__),
        )

    def flush(self) -> None:
        for handler in tuple(self._logger.handlers):
            try:
                handler.flush()
            except Exception:
                pass
        try:
            self._crash_handle.flush()
        except Exception:
            pass

    def close(self) -> None:
        with self._maintenance_lock:
            if self._closed:
                return
            self.event("application.logging.stopped", session_id=self.session_id)
            self.flush()
            self._close_runtime_targets()
            self._closed = True

    def clear_diagnostic_data(
        self,
        *,
        extra_directories: tuple[Path, ...] = (),
    ) -> DiagnosticResetResult:
        """Clear accumulated runtime logs and generated diagnostic reports.

        The active logging targets are closed before deletion so the operation
        also works on Windows. They are recreated immediately afterwards, which
        means diagnostics continue working without restarting the application.
        Exported support ZIP files outside the application data directory are
        intentionally untouched.
        """

        with self._maintenance_lock:
            if self._closed:
                raise RuntimeError("Application logging is already closed")
            self.flush()
            self._close_runtime_targets()
            deleted_files = 0
            deleted_directories = 0
            freed_bytes = 0
            failed: list[str] = []
            try:
                for path in sorted(self.log_directory.glob("geolog*.log*")):
                    if not path.is_file():
                        continue
                    try:
                        freed_bytes += path.stat().st_size
                        path.unlink()
                        deleted_files += 1
                    except OSError:
                        failed.append(str(path))
                for directory in extra_directories:
                    root = Path(directory).expanduser().resolve()
                    if not root.exists():
                        continue
                    # Delete children only. The service-owned root is preserved
                    # so subsequent reports can be written without a race.
                    for path in sorted(
                        root.rglob("*"),
                        key=lambda item: len(item.parts),
                        reverse=True,
                    ):
                        try:
                            if path.is_file() or path.is_symlink():
                                try:
                                    freed_bytes += path.stat().st_size
                                except OSError:
                                    pass
                                path.unlink()
                                deleted_files += 1
                            elif path.is_dir():
                                path.rmdir()
                                deleted_directories += 1
                        except OSError:
                            failed.append(str(path))
            finally:
                self._open_runtime_targets()
            result = DiagnosticResetResult(
                deleted_files=deleted_files,
                deleted_directories=deleted_directories,
                freed_bytes=freed_bytes,
                failed_paths=tuple(failed),
            )
            self.event(
                "diagnostics.data.reset",
                deleted_files=result.deleted_files,
                deleted_directories=result.deleted_directories,
                freed_bytes=result.freed_bytes,
                failed_paths=len(result.failed_paths),
            )
            return result

    def recent_log_files(self) -> tuple[Path, ...]:
        candidates = [
            path
            for path in self.log_directory.glob("geolog*.log*")
            if path.is_file() and path.stat().st_size > 0
        ]
        return tuple(sorted(candidates, key=lambda item: item.stat().st_mtime, reverse=True))

    def _wits0_connection_journals(self) -> tuple[Path, ...]:
        """Find recent default-location WITS0 lifecycle journals only."""

        root = self.log_directory.parent / "raw" / "wits0"
        if not root.is_dir():
            return ()
        candidates: list[tuple[float, Path]] = []
        for path in root.glob("*/connections.jsonl"):
            try:
                if path.is_file() and path.stat().st_size > 0:
                    candidates.append((path.stat().st_mtime, path))
            except OSError:
                continue
        candidates.sort(key=lambda item: item[0], reverse=True)
        return tuple(
            path for _, path in candidates[:_WITS0_DIAGNOSTIC_MAX_JOURNALS]
        )

    def build_diagnostic_bundle(
        self,
        destination: str | Path,
        *,
        runtime_context: dict[str, object] | None = None,
        extra_files: tuple[Path, ...] = (),
    ) -> DiagnosticBundleResult:
        """Create a support ZIP without copying project datasets or LAS content."""

        self.flush()
        target = Path(destination).expanduser().resolve()
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_name(target.name + ".tmp")
        if temporary.exists():
            temporary.unlink()
        included: list[str] = []
        report = {
            "created_at_utc": _utc_now().isoformat(),
            "application_version": self.application_version,
            "application_commit": self.build_identity.commit,
            "build_identity": self.build_identity.display,
            "build_identity_source": self.build_identity.source,
            "session_id": self.session_id,
            "python": sys.version,
            "platform": platform.platform(),
            "architecture": platform.machine(),
            "processor": platform.processor(),
            "pid": os.getpid(),
            "log_directory": str(self.log_directory),
            "runtime_context": runtime_context or {},
        }
        with ZipFile(temporary, "w", compression=ZIP_DEFLATED) as archive:
            archive.writestr(
                "system-report.json",
                json.dumps(report, ensure_ascii=False, indent=2, default=str) + "\n",
            )
            included.append("system-report.json")
            for source in self.recent_log_files():
                arcname = f"logs/{source.name}"
                archive.write(source, arcname)
                included.append(arcname)
            for index, source in enumerate(self._wits0_connection_journals(), start=1):
                payload = _sanitized_wits0_journal(source)
                if not payload:
                    continue
                arcname = f"attachments/wits0/connections-{index:02d}.jsonl"
                archive.writestr(arcname, payload)
                included.append(arcname)
            for source in extra_files:
                source = Path(source)
                if not source.is_file():
                    continue
                arcname = f"attachments/{source.name}"
                archive.write(source, arcname)
                included.append(arcname)
            archive.writestr(
                "README.txt",
                f"{APPLICATION_DISPLAY_NAME} diagnostics bundle.\n"
                "It contains runtime logs, system metadata and sanitized WITS0 connection "
                "lifecycle metadata when available.\n"
                "Project datasets, LAS values, forms, raw WITS frames and user files are not "
                "included automatically.\n",
            )
            included.append("README.txt")
        os.replace(temporary, target)
        self.event(
            "diagnostics.bundle.created",
            destination=target,
            files=len(included),
        )
        return DiagnosticBundleResult(target, tuple(included))


def configure_application_logging(
    log_directory: str | Path,
    *,
    application_version: str,
    build_identity: BuildIdentity | None = None,
    session_id: str | None = None,
) -> ApplicationLogManager:
    global _CURRENT
    if _CURRENT is not None:
        _CURRENT.close()
    _CURRENT = ApplicationLogManager(
        log_directory,
        application_version=application_version,
        build_identity=build_identity,
        session_id=session_id,
    )
    return _CURRENT


def current_application_log_manager() -> ApplicationLogManager | None:
    return _CURRENT


def application_logger() -> logging.Logger:
    return logging.getLogger(_LOGGER_NAME)


def log_event(event: str, **context: object) -> None:
    manager = current_application_log_manager()
    if manager is not None:
        level = context.pop("level", logging.INFO)
        if not isinstance(level, int):
            raise TypeError("logging level must be an integer")
        manager.event(event, level=level, **context)
    else:
        application_logger().info("event=%s%s", event, _context_text(context))


def log_exception(
    event: str,
    exc: BaseException,
    **context: object,
) -> None:
    manager = current_application_log_manager()
    if manager is not None:
        manager.exception(event, exc, context=context)
    else:
        application_logger().exception("event=%s%s", event, _context_text(context))


def install_python_exception_hooks(manager: ApplicationLogManager) -> None:
    """Capture uncaught exceptions from the main and worker Python threads."""

    global _PREVIOUS_SYS_EXCEPTOOK, _PREVIOUS_THREAD_EXCEPTOOK
    if _PREVIOUS_SYS_EXCEPTOOK is None:
        _PREVIOUS_SYS_EXCEPTOOK = sys.excepthook
    if _PREVIOUS_THREAD_EXCEPTOOK is None:
        _PREVIOUS_THREAD_EXCEPTOOK = threading.excepthook

    def system_hook(
        exc_type: type[BaseException],
        exc: BaseException,
        traceback: TracebackType | None,
    ) -> None:
        if exc.__traceback__ is None and traceback is not None:
            exc = exc.with_traceback(traceback)
        manager.exception("python.uncaught", exc)
        manager.flush()
        previous = _PREVIOUS_SYS_EXCEPTOOK
        if previous is not None and previous is not system_hook:
            previous(exc_type, exc, traceback)

    def thread_hook(args: threading.ExceptHookArgs) -> None:
        exc = cast(BaseException, args.exc_value)
        if exc.__traceback__ is None and args.exc_traceback is not None:
            exc = exc.with_traceback(args.exc_traceback)
        manager.exception(
            "python.thread.uncaught",
            exc,
            context={"thread": getattr(args.thread, "name", "unknown")},
        )
        manager.flush()
        previous = _PREVIOUS_THREAD_EXCEPTOOK
        if previous is not None and previous is not thread_hook:
            previous(args)

    sys.excepthook = system_hook
    threading.excepthook = thread_hook


def copy_log_file(source: str | Path, destination: str | Path) -> Path:
    source_path = Path(source)
    target = Path(destination)
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source_path, target)
    return target
