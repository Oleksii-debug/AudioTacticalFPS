"""Fault injection for exclusive core bundle publication, using synthetic wheels."""
import importlib.util
import json
from pathlib import Path

import pytest

from test_res14_staged_wheel_runtime import build, digest, layout, no_publication


def test_no_partial_per_file_publication(layout, monkeypatch):
    mod, dep, app, lock, output = layout
    move = mod.shutil.move
    attempts = []

    def fail_second(src, dst, *args, **kwargs):
        if Path(dst).parent == output:
            attempts.append(Path(dst))
            if len(attempts) == 2:
                raise OSError('synthetic disk failure')
        return move(src, dst, *args, **kwargs)

    monkeypatch.setattr(mod.shutil, 'move', fail_second)
    build(layout)
    assert attempts == []
    assert (output / 'bundle-manifest.json').is_file()


def test_exclusive_publication_failure_leaves_no_output(layout, monkeypatch):
    mod, dep, app, lock, output = layout

    def fail(stage, destination):
        assert stage.is_dir()
        assert destination == output
        raise OSError('synthetic rename failure')

    monkeypatch.setattr(mod, 'publish_bundle', fail, raising=False)
    with pytest.raises(OSError, match='synthetic rename failure'):
        build(layout)
    no_publication(output)


@pytest.mark.parametrize('occupied', [False, True])
def test_late_destination_conflict_preserves_foreign_tree(layout, monkeypatch, occupied):
    mod, dep, app, lock, output = layout
    source = Path(mod.__file__).resolve().parents[1] / 'src/carr_library/file_publication.py'
    spec = importlib.util.spec_from_file_location('fixture_publication', source)
    publication = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(publication)

    def conflict(stage, destination):
        destination.mkdir()
        if occupied:
            (destination / 'foreign.txt').write_bytes(b'preserve me')
        publication.publish_directory_no_replace(stage, destination)

    monkeypatch.setattr(mod, 'publish_bundle', conflict, raising=False)
    with pytest.raises(FileExistsError):
        build(layout)
    assert {p.name for p in output.iterdir()} == ({'foreign.txt'} if occupied else set())
    if occupied:
        assert (output / 'foreign.txt').read_bytes() == b'preserve me'
    assert not list(output.parent.glob('carr-bundle-*'))


def test_receipt_not_reopened_after_commit(layout, monkeypatch):
    mod, dep, app, lock, output = layout
    sha = mod.sha256

    def hash_before_commit(path):
        if Path(path).parent == output:
            raise OSError('post-commit read unavailable')
        return sha(path)

    monkeypatch.setattr(mod, 'sha256', hash_before_commit)
    receipt = build(layout)
    assert receipt['manifest_sha256'] == digest((output / 'bundle-manifest.json').read_bytes())


def test_complete_publication_inventory(layout):
    mod, dep, app, lock, output = layout
    originals = dep.read_bytes(), app.read_bytes(), lock.read_bytes()
    receipt = build(layout)
    manifest_path = output / 'bundle-manifest.json'
    manifest = json.loads(manifest_path.read_bytes())
    actual = {p.relative_to(output).as_posix(): digest(p.read_bytes())
              for p in output.rglob('*') if p.is_file() and p != manifest_path}
    assert actual == manifest['files']
    assert receipt['manifest_sha256'] == digest(manifest_path.read_bytes())
    assert originals == (dep.read_bytes(), app.read_bytes(), lock.read_bytes())
    assert not list(output.parent.glob('carr-bundle-*'))


@pytest.mark.parametrize('kind', ['file', 'directory'])
@pytest.mark.parametrize('field', ['stage', 'destination'])
@pytest.mark.parametrize('representation', ['path', 'bytes'])
def test_embedded_nul_never_publishes_truncated_path(tmp_path, monkeypatch, kind, field, representation):
    import os

    source = Path(__file__).resolve().parents[2] / 'src/carr_library/file_publication.py'
    spec = importlib.util.spec_from_file_location('fixture_publication', source)
    publication = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(publication)
    stage = tmp_path / 'підготовка'
    destination = tmp_path / 'результат'
    data = b'private staged data\x00\xff'
    if kind == 'directory':
        stage.mkdir()
        (stage / 'payload').write_bytes(data)
    else:
        stage.write_bytes(data)
    malformed = stage if field == 'stage' else destination
    malformed = (Path(str(malformed) + '\x00suffix') if representation == 'path'
                 else os.fsencode(malformed) + b'\x00suffix')
    operation = getattr(publication, 'publish_' + kind + '_no_replace')
    def forbidden_publish(*args, **kwargs):
        raise AssertionError('native publication reached before NUL validation')

    with monkeypatch.context() as guard:
        if os.name == 'nt':
            guard.setattr(publication.os, 'rename', forbidden_publish)
        else:
            guard.setattr(publication.ctypes, 'CDLL', forbidden_publish)
        with pytest.raises(ValueError, match='embedded null byte'):
            operation(malformed if field == 'stage' else stage,
                      malformed if field == 'destination' else destination)
    assert stage.exists()
    assert not destination.exists()
    assert (stage / 'payload' if kind == 'directory' else stage).read_bytes() == data
    operation(stage, destination)
    assert not stage.exists()
    assert (destination / 'payload' if kind == 'directory' else destination).read_bytes() == data
