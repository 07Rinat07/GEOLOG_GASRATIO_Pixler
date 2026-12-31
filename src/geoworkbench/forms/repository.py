from __future__ import annotations

import json
import os
from pathlib import Path, PureWindowsPath
import re
import tempfile

from geoworkbench.brand import APPLICATION_DISPLAY_NAME
from geoworkbench.forms.codec import FormFormatError, form_from_dict, form_to_dict
from geoworkbench.forms.models import FormAxisKind, FormDocument, FormTemplateOrigin
from geoworkbench.forms.naming import polished_ready_form_name


class FormStorageIdentityError(FormFormatError):
    """An opaque form identity cannot safely name a repository file."""


class FormIdentityConflictError(FormFormatError):
    """More than one stored document claims the same identity."""


def _storage_filename(form_id: str) -> str:
    # Model identities may include colons (virtual factory variants), but
    # persisted identities must also be portable Windows file-name components.
    if (
        not isinstance(form_id, str)
        or not re.fullmatch(r"[\w.-]{1,160}", form_id)
        or form_id in {".", ".."}
        or PureWindowsPath(f"{form_id}.json").is_reserved()
    ):
        raise FormStorageIdentityError("Invalid form storage identity")
    return f"{form_id}.json"


class FormRepository:
    """Persistent library of ready and editable forms.

    Editable forms are stored in ``depth`` and ``time``.  Confirmed local forms
    from older GEOLOG builds are upgraded once into ``ready`` as protected
    templates.  Legacy JSON files in the repository root remain readable and are
    moved into the correct directory during the same atomic upgrade.
    """

    DEPTH_FOLDER = "depth"
    TIME_FOLDER = "time"
    READY_FOLDER = "ready"

    def __init__(self, root: Path) -> None:
        self._root = root
        self._load_errors: list[tuple[Path, str]] = []
        self._upgrade_completed = False
        self._upgraded_ready_names: tuple[str, ...] = ()

    @property
    def root(self) -> Path:
        return self._root

    @property
    def load_errors(self) -> tuple[tuple[Path, str], ...]:
        return tuple(self._load_errors)

    @property
    def upgraded_ready_names(self) -> tuple[str, ...]:
        """Names promoted during the current process startup."""

        return self._upgraded_ready_names

    def folder_for_axis(self, axis_kind: FormAxisKind) -> Path:
        folder = self.DEPTH_FOLDER if axis_kind is FormAxisKind.DEPTH else self.TIME_FOLDER
        return self._root / folder

    def save(self, form: FormDocument) -> Path:
        filename = _storage_filename(form.form_id)
        if form.read_only:
            raise PermissionError("Готовую или заводскую форму нельзя перезаписывать")
        form.validate()
        self._ensure_upgraded()
        paths = self._existing_paths(form.form_id)
        if self._ready_path(form.form_id) in paths:
            raise PermissionError("Готовую или заводскую форму нельзя перезаписывать")
        if len(paths) > 1:
            raise FormIdentityConflictError("Conflicting stored form identity")
        existing_path = paths[0] if paths else None
        if existing_path is not None:
            # Incoming mutable metadata cannot grant write access to an
            # existing protected identity or the reserved ready namespace.
            existing = self._read_form_for_id(existing_path, form.form_id)
            if existing.read_only:
                raise PermissionError("Готовую или заводскую форму нельзя перезаписывать")
        if form.authored_language is not None:
            if any(
                item.form_id != form.form_id
                and item.family_id == form.family_id
                and item.authored_language == form.authored_language
                and item.preferred_page_orientation is form.preferred_page_orientation
                for item in self.list_forms()
            ):
                raise ValueError("Ambiguous form family/language/orientation")
        target = self.folder_for_axis(form.axis_kind) / filename
        self._write_form(form, target)
        if existing_path is not None and existing_path != target:
            existing_path.unlink(missing_ok=True)
        return target

    def load(self, form_id: str) -> FormDocument:
        _storage_filename(form_id)
        self._ensure_upgraded()
        target = self._find_path(form_id)
        if target is None:
            raise FileNotFoundError(form_id)
        return self._read_form_for_id(target, form_id)

    def delete(self, form_id: str) -> None:
        _storage_filename(form_id)
        self._ensure_upgraded()
        paths = self._existing_paths(form_id)
        if self._ready_path(form_id) in paths:
            raise PermissionError("Готовую или заводскую форму нельзя удалить")
        if len(paths) > 1:
            raise FormIdentityConflictError("Conflicting stored form identity")
        if not paths:
            raise FileNotFoundError(form_id)
        target = paths[0]
        form = self._read_form_for_id(target, form_id)
        if form.read_only:
            raise PermissionError("Готовую или заводскую форму нельзя удалить")
        target.unlink(missing_ok=False)

    def list_forms(self) -> list[FormDocument]:
        self._ensure_upgraded()
        self._load_errors = []
        if not self._root.exists():
            return []
        forms: list[FormDocument] = []
        seen_ids: set[str] = set()
        paths = self._json_paths()
        claims = self._identity_claims(paths)
        for path in paths:
            if not path.exists():
                continue
            try:
                with path.open("r", encoding="utf-8") as stream:
                    form = form_from_dict(json.load(stream))
                _storage_filename(form.form_id)
                self._validate_ready_record(path, form)
                ready = self._ready_path(form.form_id)
                if path != ready and ready.exists():
                    # load() resolves the protected identity first. The
                    # conflicting editable file is preserved but not offered
                    # as another view of that identity.
                    self._load_errors.append((path, "Conflicting protected form identity"))
                    continue
                if path != ready and len(self._existing_paths(form.form_id, claims=claims)) > 1:
                    raise FormIdentityConflictError("Conflicting stored form identity")
                if form.form_id in seen_ids:
                    continue
                seen_ids.add(form.form_id)
                forms.append(form)
            except (OSError, UnicodeError, json.JSONDecodeError, FormFormatError) as exc:
                self._load_errors.append((path, str(exc)))
        return forms

    def upgrade_legacy_forms(self) -> tuple[str, ...]:
        """Persist schema/width migrations and promote four confirmed forms.

        The operation is safe to call repeatedly.  It rewrites a file only when
        its normalized payload or destination changed, and all writes use an
        atomic temporary-file replacement.
        """

        if self._upgrade_completed:
            return self._upgraded_ready_names
        self._upgrade_completed = True
        if not self._root.exists():
            self._upgraded_ready_names = ()
            return ()

        promoted: list[str] = []
        errors: list[tuple[Path, str]] = []
        paths = self._json_paths()
        # Take the claim snapshot before moving any legacy file. Otherwise
        # whichever claimant is migrated first could become the apparent owner.
        claims = self._identity_claims(paths)
        for path in paths:
            if not path.exists():
                continue
            try:
                with path.open("r", encoding="utf-8") as stream:
                    raw = json.load(stream)
                form = form_from_dict(raw)
                filename = _storage_filename(form.form_id)
                self._validate_ready_record(path, form)
                ready = self._ready_path(form.form_id)
                if path != ready and ready.exists():
                    raise PermissionError("Conflicting protected form identity")
                if path != ready and any(
                    other != path for other in self._existing_paths(form.form_id, claims=claims)
                ):
                    raise FormIdentityConflictError("Conflicting stored form identity")
                polished_name = polished_ready_form_name(form.name)
                promoted_now = polished_name is not None
                changed_identity = False
                if polished_name is not None and form.name != polished_name:
                    form.name = polished_name
                    changed_identity = True
                if promoted_now and not form.read_only:
                    form.read_only = True
                    changed_identity = True
                if promoted_now and form.origin is not FormTemplateOrigin.FACTORY:
                    form.origin = FormTemplateOrigin.FACTORY
                    changed_identity = True
                if promoted_now and not form.description.strip():
                    form.description = (
                        "Готовая пользовательская форма, перенесённая из локальной "
                        f"библиотеки {APPLICATION_DISPLAY_NAME} и защищённая от случайного изменения."
                    )
                    changed_identity = True
                if changed_identity:
                    form.revision = max(1, form.revision + 1)
                    form.validate()

                target = (
                    self._root / self.READY_FOLDER / filename
                    if form.read_only and form.origin is FormTemplateOrigin.FACTORY
                    else self.folder_for_axis(form.axis_kind) / filename
                )
                encoded = form_to_dict(form)
                normalized_raw = json.dumps(raw, ensure_ascii=False, sort_keys=True)
                normalized_encoded = json.dumps(encoded, ensure_ascii=False, sort_keys=True)
                if target != path or normalized_raw != normalized_encoded:
                    if target != path and target.exists():
                        raise FormIdentityConflictError("Conflicting stored form identity")
                    self._write_payload(encoded, target)
                    # Only the specific source successfully moved belongs to
                    # this transaction. Never erase another identity claimant.
                    if path != target:
                        path.unlink(missing_ok=True)
                if promoted_now:
                    promoted.append(form.name)
            except (OSError, UnicodeError, json.JSONDecodeError, FormFormatError, ValueError) as exc:
                errors.append((path, str(exc)))

        self._load_errors = errors
        self._upgraded_ready_names = tuple(sorted(set(promoted), key=str.casefold))
        return self._upgraded_ready_names

    def _ensure_upgraded(self) -> None:
        if not self._upgrade_completed:
            self.upgrade_legacy_forms()

    def _json_paths(self) -> list[Path]:
        if not self._root.exists():
            return []
        return sorted(
            self._root.rglob("*.json"),
            key=lambda path: (len(path.relative_to(self._root).parts), str(path).casefold()),
        )

    def _ready_path(self, form_id: str) -> Path:
        return self._root / self.READY_FOLDER / _storage_filename(form_id)

    def _validate_ready_record(self, path: Path, form: FormDocument) -> None:
        if path.parent == self._root / self.READY_FOLDER and (
            path != self._ready_path(form.form_id)
            or not form.read_only
            or form.origin is not FormTemplateOrigin.FACTORY
        ):
            raise FormFormatError("Inconsistent protected form record")

    @staticmethod
    def _identity_claims(paths: list[Path]) -> dict[str, list[Path]]:
        # The persisted ID, not the legacy filename, identifies a claimant.
        # Even a malformed body with a readable ID reserves that identity.
        # Read each JSON only once for this index; list/migration reuse it
        # across all records rather than rescanning the library per form.
        claims: dict[str, list[Path]] = {}
        for path in paths:
            try:
                with path.open("r", encoding="utf-8") as stream:
                    raw = json.load(stream)
            except (OSError, UnicodeError, json.JSONDecodeError):
                continue
            if isinstance(raw, dict) and isinstance(form_id := raw.get("form_id"), str):
                claims.setdefault(form_id, []).append(path)
        return claims

    def _existing_paths(
        self, form_id: str, *, claims: dict[str, list[Path]] | None = None,
    ) -> tuple[Path, ...]:
        filename = _storage_filename(form_id)
        candidates = (
            self._ready_path(form_id),
            self._root / self.DEPTH_FOLDER / filename,
            self._root / self.TIME_FOLDER / filename,
            self._root / filename,
        )
        if claims is None:
            claims = self._identity_claims(self._json_paths())
        # Include canonical paths even with an invalid or different payload,
        # so a broken record cannot silently authorize overwrite or deletion.
        return tuple(dict.fromkeys(
            path for path in (*candidates, *claims.get(form_id, ())) if path.exists()
        ))

    def _find_path(self, form_id: str) -> Path | None:
        paths = self._existing_paths(form_id)
        ready = self._ready_path(form_id)
        if ready in paths:
            return ready
        if len(paths) > 1:
            raise FormIdentityConflictError("Conflicting stored form identity")
        return paths[0] if paths else None

    def _read_form_for_id(self, path: Path, form_id: str) -> FormDocument:
        with path.open("r", encoding="utf-8") as stream:
            form = form_from_dict(json.load(stream))
        if form.form_id != form_id:
            raise FormIdentityConflictError("Conflicting stored form identity")
        self._validate_ready_record(path, form)
        return form

    def _write_form(self, form: FormDocument, target: Path) -> None:
        self._write_payload(form_to_dict(form), target)

    @staticmethod
    def _write_payload(payload: dict[str, object], target: Path) -> None:
        target.parent.mkdir(parents=True, exist_ok=True)
        text = json.dumps(payload, ensure_ascii=False, indent=2)
        fd, temp_name = tempfile.mkstemp(
            prefix=f".{target.name}.", suffix=".tmp", dir=target.parent
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                stream.write(text)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temp_name, target)
        except Exception:
            Path(temp_name).unlink(missing_ok=True)
            raise
