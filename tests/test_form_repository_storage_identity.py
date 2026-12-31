from __future__ import annotations

import json

import pytest

from geoworkbench.forms.codec import form_to_dict
from geoworkbench.forms.models import FormAxisKind, FormDocument
from geoworkbench.forms.repository import FormRepository


@pytest.mark.parametrize("form_id", ["../../outside", "../outside", r"..\outside", "C:outside",
                                     "name:stream", "CON", "nul.data", "LPT1"])
def test_repository_rejects_unsafe_mutated_storage_identity(tmp_path, form_id):
    root = tmp_path / "forms"
    repository = FormRepository(root)
    form = FormDocument.create("Synthetic", FormAxisKind.DEPTH)
    form.form_id = form_id
    with pytest.raises(ValueError):
        repository.save(form)
    assert not root.exists()
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("operation", ["load", "delete"])
def test_direct_lookup_cannot_access_outside_form_library(tmp_path, operation):
    repository = FormRepository(tmp_path / "forms")
    form = FormDocument.create("Outside", FormAxisKind.DEPTH)
    target = tmp_path / "other.json"
    content = json.dumps(form_to_dict(form)).encode()
    target.write_bytes(content)
    with pytest.raises(ValueError):
        getattr(repository, operation)(str(target.with_suffix("")))
    assert target.read_bytes() == content


@pytest.mark.parametrize("storage_id", ["data:stream", "CON", "LPT1"])
def test_startup_does_not_migrate_unsafe_decoded_identity(tmp_path, storage_id):
    root = tmp_path / "forms"
    root.mkdir()
    form = FormDocument.create("Synthetic", FormAxisKind.DEPTH)
    payload = form_to_dict(form)
    payload["form_id"] = storage_id
    source = root / "legacy.json"
    content = json.dumps(payload).encode()
    source.write_bytes(content)
    repository = FormRepository(root)
    assert repository.list_forms() == []
    assert source.read_bytes() == content
    assert list(root.iterdir()) == [source]
    assert any(path == source for path, _ in repository.load_errors)


@pytest.mark.parametrize("storage_id", ["legacy-form.01", "форма_01", "пішін-01"])
def test_safe_legacy_storage_identity_remains_supported(tmp_path, storage_id):
    repository = FormRepository(tmp_path)
    form = FormDocument.create("Synthetic", FormAxisKind.TIME)
    form.form_id = storage_id
    path = repository.save(form)
    assert path.name == f"{storage_id}.json"
    assert repository.load(storage_id) == form
    repository.delete(storage_id)
    assert not path.exists()


@pytest.mark.parametrize("language, expected", [
    ("ru", "Идентификатор формы недопустим для хранения. Исходный файл не изменён."),
    ("kk", "Пішін идентификаторы сақтауға жарамсыз. Бастапқы файл өзгертілмеді."),
    ("en", "The form identifier is not valid for storage. The original file is unchanged."),
])
def test_import_refuses_invalid_storage_identity_with_localized_warning(
    qapp, tmp_path, monkeypatch, language, expected,
):
    from geoworkbench.ui.form_manager_dialog import FormManagerDialog

    root = tmp_path / "forms"
    source = tmp_path / "import.json"
    form = FormDocument.create("Synthetic", FormAxisKind.DEPTH)
    payload = form_to_dict(form)
    payload["form_id"] = "invalid:stream"
    content = json.dumps(payload).encode()
    source.write_bytes(content)
    warnings = []
    monkeypatch.setattr(
        "geoworkbench.ui.form_manager_dialog.QFileDialog.getOpenFileName",
        lambda *args: (str(source), "JSON (*.json)"),
    )
    monkeypatch.setattr(
        "geoworkbench.ui.form_manager_dialog.QMessageBox.warning",
        lambda *args: warnings.append(args[-1]),
    )
    dialog = FormManagerDialog(FormRepository(root), language=language)
    try:
        dialog._import_json()
        assert warnings == [expected]
        assert source.read_bytes() == content
        assert not root.exists()
    finally:
        dialog.close()
        dialog.deleteLater()


@pytest.mark.parametrize("language, expected, import_warning", [
    (
        "ru", "Некоторые файлы форм не загружены. Проверьте библиотеку форм; файлы сохранены.",
        "Найдено несколько форм с одним идентификатором. Файлы сохранены.",
    ),
    (
        "kk", "Кейбір пішін файлдары жүктелмеді. Пішіндер кітапханасын тексеріңіз; файлдар сақталды.",
        "Бір идентификаторы бар бірнеше пішін табылды. Файлдар сақталды.",
    ),
    (
        "en", "Some form files could not be loaded. Check the form library; files are preserved.",
        "Multiple forms share one identifier. The files are preserved.",
    ),
])
@pytest.mark.parametrize("legacy_name", [False, True])
def test_conflicting_forms_are_preserved_and_reported_in_manager(
    qapp, tmp_path, monkeypatch, language, expected, import_warning, legacy_name,
):
    from geoworkbench.ui.form_manager_dialog import FormManagerDialog

    root = tmp_path / "forms"
    source = tmp_path / "import.json"
    form = FormDocument.create("Synthetic first", FormAxisKind.DEPTH)
    data = form_to_dict(form)
    source.write_text(json.dumps(data), encoding="utf-8")
    paths = [root / axis / f"{form.form_id}.json" for axis in ("depth", "time")]
    if legacy_name:
        paths[1] = root / "archive" / "legacy.json"
    contents = []
    for path, axis in zip(paths, ("depth", "time"), strict=True):
        data["axis_kind"] = axis
        data["name"] = f"Synthetic {axis}"
        path.parent.mkdir(parents=True)
        content = json.dumps(data).encode()
        path.write_bytes(content)
        contents.append(content)
    warnings = []
    monkeypatch.setattr(
        "geoworkbench.ui.form_manager_dialog.QFileDialog.getOpenFileName",
        lambda *args: (str(source), "JSON (*.json)"),
    )
    monkeypatch.setattr(
        "geoworkbench.ui.form_manager_dialog.QMessageBox.warning",
        lambda *args: warnings.append(args[-1]),
    )
    dialog = FormManagerDialog(FormRepository(root), language=language)
    try:
        assert dialog.repository_errors_label.text() == expected
        assert not dialog.repository_errors_label.isHidden()
        assert all(path.name in dialog.repository_errors_label.toolTip() for path in paths)
        dialog._import_json()
        assert warnings == [import_warning]
        assert [path.read_bytes() for path in paths] == contents
    finally:
        dialog.close()
        dialog.deleteLater()
