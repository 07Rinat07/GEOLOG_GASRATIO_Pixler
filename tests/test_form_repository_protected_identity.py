from __future__ import annotations

from copy import deepcopy
import json

import pytest

from geoworkbench.forms.codec import form_to_dict
from geoworkbench.forms.models import FormAxisKind, FormDocument, FormTemplateOrigin
from geoworkbench.forms.repository import FormRepository


def _write_form(path, form: FormDocument) -> bytes:
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(form_to_dict(form), ensure_ascii=False, indent=2).encode("utf-8")
    path.write_bytes(raw)
    return raw


def _protected(root, language):
    factory = FormDocument.create("Protected original", FormAxisKind.DEPTH, authored_language=language)
    factory.origin = FormTemplateOrigin.FACTORY
    factory.read_only = True
    factory.__post_init__()
    path = root / "ready" / f"{factory.form_id}.json"
    return factory, path, _write_form(path, factory)


@pytest.mark.parametrize("language", [None, "ru", "kk", "en"])
def test_editable_payload_cannot_replace_persisted_factory_identity(tmp_path, language):
    factory, original_path, original_bytes = _protected(tmp_path, language)
    repo = FormRepository(tmp_path)
    candidate = factory.editable_copy(name="Modified outside editor")
    candidate.form_id = factory.form_id
    candidate.family_id = factory.family_id
    # Same ID but payload claims to be a writable user form.
    with pytest.raises(PermissionError):
        repo.save(candidate)
    assert original_path.read_bytes() == original_bytes
    assert repo.load(factory.form_id) == factory
    assert not (tmp_path / "depth" / original_path.name).exists()
    # A legitimate independent copy remains supported.
    clone = factory.editable_copy(name="Independent user copy")
    repo.save(clone)
    assert repo.load(clone.form_id) == clone
    assert original_path.read_bytes() == original_bytes


@pytest.mark.parametrize("language", ["ru", "kk", "en"])
@pytest.mark.parametrize("legacy_name", ["User collision", "Форма Мастерлога под A4 книга"])
def test_legacy_collision_never_replaces_protected_original(tmp_path, language, legacy_name):
    factory, original_path, original_bytes = _protected(tmp_path, language)
    collision = deepcopy(factory)
    collision.origin = FormTemplateOrigin.USER
    collision.read_only = False
    collision.name = legacy_name
    collision_path = tmp_path / f"{factory.form_id}.json"
    collision_bytes = _write_form(collision_path, collision)

    repo = FormRepository(tmp_path)
    forms = repo.list_forms()
    # Canonical lookup and catalog agree; preserve both files for resolution.
    assert forms == [factory]
    assert repo.load(factory.form_id) == factory
    assert original_path.read_bytes() == original_bytes
    assert collision_path.read_bytes() == collision_bytes
    assert any(path == collision_path for path, _ in repo.load_errors)
    assert not (tmp_path / "depth" / original_path.name).exists()


@pytest.mark.parametrize("language", ["ru", "kk", "en"])
def test_normalizing_ready_schema_preserves_conflicting_legacy_bytes(tmp_path, language):
    factory, original_path, _ = _protected(tmp_path, language)
    old = form_to_dict(factory)
    old["schema_version"] = 20
    original_path.write_text(json.dumps(old, ensure_ascii=False), encoding="utf-8")
    collision = factory.editable_copy(name="Conflicting legacy form")
    collision.form_id = factory.form_id
    collision_path = tmp_path / "depth" / original_path.name
    collision_bytes = _write_form(collision_path, collision)

    repo = FormRepository(tmp_path)
    assert repo.list_forms() == [factory]
    assert repo.load(factory.form_id) == factory
    assert json.loads(original_path.read_text(encoding="utf-8"))["schema_version"] == 21
    assert collision_path.read_bytes() == collision_bytes
    assert any(path == collision_path for path, _ in repo.load_errors)


def test_persisted_read_only_user_form_cannot_be_replaced(tmp_path):
    original = FormDocument.create("Read-only user form", FormAxisKind.DEPTH)
    original.read_only = True
    path = tmp_path / "depth" / f"{original.form_id}.json"
    original_bytes = _write_form(path, original)
    replacement = deepcopy(original)
    replacement.read_only = False
    replacement.name = "Attempted replacement"
    repo = FormRepository(tmp_path)

    with pytest.raises(PermissionError):
        repo.save(replacement)
    assert path.read_bytes() == original_bytes
    assert repo.load(original.form_id) == original


@pytest.mark.parametrize("language", ["ru", "kk", "en"])
@pytest.mark.parametrize("collision_folder", ["time", ""])
def test_migration_preserves_non_ready_identity_conflicts(tmp_path, language, collision_folder):
    first = FormDocument.create("User first", FormAxisKind.DEPTH, authored_language=language)
    second = deepcopy(first)
    second.name = "Protected user second"
    second.read_only = True
    second.axis_kind = FormAxisKind.TIME
    first_path = tmp_path / "depth" / f"{first.form_id}.json"
    second_path = tmp_path / collision_folder / first_path.name
    first_bytes = _write_form(first_path, first)
    second_bytes = _write_form(second_path, second)
    # Older schema changes would otherwise trigger a destructive migration.
    old = json.loads(first_bytes)
    old["schema_version"] = 20
    first_bytes = json.dumps(old).encode()
    first_path.write_bytes(first_bytes)

    repository = FormRepository(tmp_path)
    assert repository.list_forms() == []
    assert first_path.read_bytes() == first_bytes
    assert second_path.read_bytes() == second_bytes
    assert {path for path, _ in repository.load_errors} == {first_path, second_path}
    for operation in (repository.load, repository.delete):
        with pytest.raises(ValueError):
            operation(first.form_id)
    candidate = deepcopy(first)
    candidate.name = "Replacement"
    with pytest.raises(ValueError):
        repository.save(candidate)
    assert first_path.read_bytes() == first_bytes
    assert second_path.read_bytes() == second_bytes


def test_post_startup_conflict_cannot_be_deleted_or_overwritten(tmp_path):
    repository = FormRepository(tmp_path)
    first = FormDocument.create("User first", FormAxisKind.DEPTH)
    first_path = repository.save(first)
    first_bytes = first_path.read_bytes()
    second = deepcopy(first)
    second.axis_kind = FormAxisKind.TIME
    second.name = "Protected user second"
    second.read_only = True
    second_path = tmp_path / "time" / first_path.name
    second_bytes = _write_form(second_path, second)
    with pytest.raises(ValueError):
        repository.save(first)
    with pytest.raises(ValueError):
        repository.delete(first.form_id)
    assert first_path.read_bytes() == first_bytes
    assert second_path.read_bytes() == second_bytes


def test_unambiguous_axis_move_still_replaces_only_previous_form(tmp_path):
    repository = FormRepository(tmp_path)
    form = FormDocument.create("User", FormAxisKind.DEPTH)
    before = repository.save(form)
    form.axis_kind = FormAxisKind.TIME
    after = repository.save(form)
    assert not before.exists()
    assert after.exists()
    assert repository.load(form.form_id) == form


def test_inconsistent_ready_payload_stays_protected_and_is_not_migrated(tmp_path):
    factory, path, _ = _protected(tmp_path, "ru")
    payload = form_to_dict(factory)
    payload["origin"] = "user"
    payload["read_only"] = False
    raw = json.dumps(payload).encode()
    path.write_bytes(raw)
    repository = FormRepository(tmp_path)
    assert repository.list_forms() == []
    assert path.read_bytes() == raw
    assert any(error_path == path for error_path, _ in repository.load_errors)
    assert not (tmp_path / "depth" / path.name).exists()
    with pytest.raises(ValueError):
        repository.load(factory.form_id)
    candidate = factory.editable_copy(name="Replacement")
    candidate.form_id = factory.form_id
    with pytest.raises(PermissionError):
        repository.save(candidate)
    with pytest.raises(PermissionError):
        repository.delete(factory.form_id)
    assert path.read_bytes() == raw


@pytest.mark.parametrize("language", ["ru", "kk", "en"])
@pytest.mark.parametrize("first_name, second_name", [
    ("legacy.json", "depth/{id}.json"),
    ("archive/legacy.json", "time/{id}.json"),
    ("legacy.json", "archive/another.json"),
])
def test_noncanonical_legacy_claimants_are_never_silently_selected(
    tmp_path, language, first_name, second_name,
):
    first = FormDocument.create("Legacy", FormAxisKind.DEPTH, authored_language=language)
    second = deepcopy(first)
    second.name = "Other claimant"
    second.axis_kind = FormAxisKind.TIME
    paths = [
        tmp_path / first_name.format(id=first.form_id),
        tmp_path / second_name.format(id=first.form_id),
    ]
    before = [_write_form(path, form) for path, form in zip(paths, (first, second), strict=True)]
    repo = FormRepository(tmp_path)
    assert repo.list_forms() == []
    assert {path for path, _ in repo.load_errors} == set(paths)
    for operation in (repo.load, repo.delete):
        with pytest.raises(ValueError):
            operation(first.form_id)
    with pytest.raises(ValueError):
        repo.save(first)
    assert [path.read_bytes() for path in paths] == before
    assert set(tmp_path.rglob("*.json")) == set(paths)


def test_noncanonical_conflict_added_after_repository_startup(tmp_path):
    repo = FormRepository(tmp_path)
    first = FormDocument.create("Current", FormAxisKind.DEPTH)
    current = repo.save(first)
    second = deepcopy(first)
    second.name = "Distinct legacy copy"
    other = tmp_path / "legacy.json"
    other_bytes = _write_form(other, second)
    current_bytes = current.read_bytes()
    assert repo.list_forms() == []
    for operation in (repo.load, repo.delete):
        with pytest.raises(ValueError):
            operation(first.form_id)
    with pytest.raises(ValueError):
        repo.save(first)
    assert other.read_bytes() == other_bytes
    assert current.read_bytes() == current_bytes


def test_canonical_filename_with_wrong_payload_never_grants_access(tmp_path):
    repo = FormRepository(tmp_path)
    original = FormDocument.create("Original", FormAxisKind.DEPTH)
    path = repo.save(original)
    other = FormDocument.create("Other identity", FormAxisKind.DEPTH)
    other_bytes = _write_form(path, other)
    for operation in (repo.load, repo.delete):
        with pytest.raises(ValueError):
            operation(original.form_id)
    with pytest.raises(ValueError):
        repo.save(original)
    assert path.read_bytes() == other_bytes
    assert repo.load(other.form_id) == other


def test_ready_record_wins_over_noncanonical_legacy_claimant(tmp_path):
    factory, path, original = _protected(tmp_path, "kk")
    other = factory.editable_copy(name="Legacy claimant")
    other.form_id = factory.form_id
    legacy = tmp_path / "archive" / "legacy.json"
    other_bytes = _write_form(legacy, other)
    repo = FormRepository(tmp_path)
    assert repo.list_forms() == [factory]
    assert repo.load(factory.form_id) == factory
    with pytest.raises(PermissionError):
        repo.save(other)
    with pytest.raises(PermissionError):
        repo.delete(factory.form_id)
    assert path.read_bytes() == original
    assert legacy.read_bytes() == other_bytes
    assert any(error_path == legacy for error_path, _ in repo.load_errors)


def test_invalid_noncanonical_body_still_reserves_its_identity(tmp_path):
    repo = FormRepository(tmp_path)
    form = FormDocument.create("Saved", FormAxisKind.DEPTH)
    path = repo.save(form)
    before = path.read_bytes()
    invalid = tmp_path / "legacy.json"
    raw = json.dumps({"form_id": form.form_id, "schema_version": 999999}).encode()
    invalid.write_bytes(raw)
    assert repo.list_forms() == []
    with pytest.raises(ValueError):
        repo.save(form)
    with pytest.raises(ValueError):
        repo.delete(form.form_id)
    assert path.read_bytes() == before
    assert invalid.read_bytes() == raw
