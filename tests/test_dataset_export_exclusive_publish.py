"""Export approval must remain authoritative through the final publication."""
from __future__ import annotations

import importlib.util
import tempfile
from pathlib import Path

import numpy as np
import pytest

from geoworkbench.data.dataset_json_export import export_dataset_json
from geoworkbench.data.dataset_parquet_export import export_dataset_parquet
from geoworkbench.data.las_adapter import export_las
from geoworkbench.data.selection_export import export_selection_excel, export_selection_text
from geoworkbench.domain.models import Dataset, DatasetKind, DepthDomain


FORMATS = ('las', 'json', 'parquet', 'csv', 'xlsx')
ORIGINAL = b'file created by another writer during export'


def _export(kind: str, path: Path, *, overwrite: bool) -> Path:
    if kind == 'parquet' and importlib.util.find_spec('pyarrow') is None:
        pytest.skip('pyarrow is optional')
    dataset = Dataset('synthetic', 'Synthetic', DatasetKind.GTI, DepthDomain.MD,
                      np.array([100., 101., 102.]))
    curve = dataset.upsert_curve('C1', np.array([1., 2., 3.]), unit='%')
    if kind == 'las':
        return export_las(dataset, path, overwrite=overwrite)
    if kind == 'json':
        return export_dataset_json(dataset, path, overwrite=overwrite)
    if kind == 'parquet':
        return export_dataset_parquet(dataset, path, overwrite=overwrite)
    selection = export_selection_text if kind == 'csv' else export_selection_excel
    return selection(dataset, path, [curve.metadata.curve_id], 100., 102., overwrite=overwrite)


@pytest.mark.parametrize('kind', FORMATS)
@pytest.mark.parametrize('overwrite', [False, True])
def test_destination_created_while_export_is_staged(tmp_path, monkeypatch, kind, overwrite):
    target = tmp_path / f'output.{kind}'
    mkstemp = tempfile.mkstemp
    created = []

    def create_competing_file(*args, **kwargs):
        descriptor, name = mkstemp(*args, **kwargs)
        if kwargs.get('prefix') == f'.{target.name}.':
            # A different writer wins after the initial existence check but
            # before the export is ready. No mocked publication primitive.
            with target.open('xb') as stream:
                stream.write(ORIGINAL)
            created.append(Path(name))
        return descriptor, name

    monkeypatch.setattr(tempfile, 'mkstemp', create_competing_file)
    if overwrite:
        assert _export(kind, target, overwrite=True) == target
        assert target.read_bytes() != ORIGINAL
    else:
        with pytest.raises(FileExistsError):
            _export(kind, target, overwrite=False)
        assert target.read_bytes() == ORIGINAL
    assert len(created) == 1
    assert set(tmp_path.iterdir()) == {target}


@pytest.mark.parametrize('kind', FORMATS)
def test_publication_rejects_existing_directory(tmp_path, monkeypatch, kind):
    target = tmp_path / f'output.{kind}'
    mkstemp = tempfile.mkstemp

    def create_competing_directory(*args, **kwargs):
        descriptor, name = mkstemp(*args, **kwargs)
        if kwargs.get('prefix') == f'.{target.name}.':
            target.mkdir()
            (target / 'preserved.txt').write_bytes(ORIGINAL)
        return descriptor, name

    monkeypatch.setattr(tempfile, 'mkstemp', create_competing_directory)
    with pytest.raises((FileExistsError, OSError, RuntimeError)):
        _export(kind, target, overwrite=False)
    assert (target / 'preserved.txt').read_bytes() == ORIGINAL
    assert set(tmp_path.iterdir()) == {target}


def test_exclusive_publish_never_falls_back_to_replace(tmp_path, monkeypatch):
    import errno
    import os

    from geoworkbench.storage.atomic_file_publish import publish_staged_file

    staged = tmp_path / 'staged'
    target = tmp_path / 'target'
    staged.write_bytes(b'new complete output')

    def unsupported(*_args, **_kwargs):
        raise OSError(errno.EOPNOTSUPP, 'synthetic unsupported filesystem')

    def forbidden(*_args, **_kwargs):
        pytest.fail('overwrite was not authorized')

    monkeypatch.setattr(os, 'rename' if os.name == 'nt' else 'link', unsupported)
    monkeypatch.setattr(os, 'replace', forbidden)
    with pytest.raises(OSError, match='unsupported filesystem'):
        publish_staged_file(staged, target, overwrite=False)
    assert staged.read_bytes() == b'new complete output'
    assert not target.exists()


def test_two_actual_json_exports_have_exactly_one_winner(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    import json
    from threading import Barrier

    target = tmp_path / 'raced.json'
    mkstemp = tempfile.mkstemp
    barrier = Barrier(2, timeout=10)

    def synchronized_staging(*args, **kwargs):
        descriptor, name = mkstemp(*args, **kwargs)
        if kwargs.get('prefix') == f'.{target.name}.':
            barrier.wait()
        return descriptor, name

    monkeypatch.setattr(tempfile, 'mkstemp', synchronized_staging)

    def writer(name):
        dataset = Dataset(name, name, DatasetKind.GTI, DepthDomain.MD, np.array([1., 2.]))
        try:
            assert export_dataset_json(dataset, target) == target
        except FileExistsError:
            return None
        return name

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(writer, ('first', 'second')))
    winners = [name for name in results if name is not None]
    assert len(winners) == 1
    assert json.loads(target.read_text(encoding='utf-8'))['dataset']['name'] == winners[0]
    assert set(tmp_path.iterdir()) == {target}
