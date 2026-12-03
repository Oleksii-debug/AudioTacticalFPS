"""Real synthetic two-archive publication, including metadata and late stop."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location('res14_delivery_publication', ROOT / 'packaging/create_delivery.py')
delivery = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(delivery)
COMMIT = 'b' * 40


@pytest.fixture
def inputs(tmp_path, monkeypatch):
    bundle = tmp_path / 'sealed synthetic bundle'
    bundle.mkdir()
    payload = {'Install.cmd': b'Not executable test fixture', delivery.SOURCES: b'Synthetic source bytes'}
    for name, value in payload.items():
        (bundle / name).write_bytes(value)
    raw = json.dumps(dict(schema=1, source_commit=COMMIT, bundled_ocr=True,
                          files={name: hashlib.sha256(value).hexdigest() for name, value in payload.items()})).encode()
    (bundle / delivery.MANIFEST).write_bytes(raw)
    # Isolate installer bundle admission; actual archive verification, rights
    # gate, stage creation, sync, metadata validation and publication remain.
    monkeypatch.setattr(delivery, '_trusted_verify', lambda root, manifest_bytes: None)
    return bundle, tmp_path / 'published', raw


def stage(tmp_path):
    return next(tmp_path.glob('.carr-delivery-*'))


def clean(tmp_path, output):
    assert not output.exists()
    assert not list(tmp_path.glob('.carr-delivery-*'))


def on_sync(monkeypatch, nth, action):
    fsync = os.fsync
    count = 0

    def sync(fd):
        nonlocal count
        fsync(fd)
        count += 1
        if count == nth:
            action()

    monkeypatch.setattr(os, 'fsync', sync)


@pytest.mark.parametrize('name,nth', [('delivery-verification.json', 3), ('START_HERE_UK.txt', 4)])
@pytest.mark.parametrize('mode', ['overwrite', 'append'])
def test_metadata_bytes_must_match_generated_content(tmp_path, monkeypatch, inputs, name, nth, mode):
    bundle, output, raw = inputs

    def mutate():
        path = stage(tmp_path) / name
        with path.open('wb' if mode == 'overwrite' else 'ab') as stream:
            stream.write(b'Forged synthetic delivery metadata')

    on_sync(monkeypatch, nth, mutate)
    with pytest.raises(ValueError):
        delivery.create_delivery(bundle, COMMIT, output)
    clean(tmp_path, output)
    assert (bundle / delivery.MANIFEST).read_bytes() == raw


def test_stop_during_final_manifest_admission(tmp_path, monkeypatch, inputs):
    bundle, output, raw = inputs
    original = delivery._read_manifest
    calls = 0
    cancelled = False

    def read(path, callback):
        nonlocal calls, cancelled
        calls += 1
        if calls == 3:
            cancelled = True
        return original(path, callback)

    monkeypatch.setattr(delivery, '_read_manifest', read)
    with pytest.raises(InterruptedError):
        delivery.create_delivery(bundle, COMMIT, output, cancelled=lambda: cancelled)
    clean(tmp_path, output)
    assert (bundle / delivery.MANIFEST).read_bytes() == raw


def test_stop_after_final_inventory_before_publication(tmp_path, monkeypatch, inputs):
    bundle, output, raw = inputs
    original = Path.iterdir
    cancelled = False

    def inventory(path):
        nonlocal cancelled
        result = list(original(path))
        if path.name.startswith('.carr-delivery-'):
            cancelled = True
        return iter(result)

    monkeypatch.setattr(Path, 'iterdir', inventory)
    with pytest.raises(InterruptedError):
        delivery.create_delivery(bundle, COMMIT, output, cancelled=lambda: cancelled)
    clean(tmp_path, output)
    assert (bundle / delivery.MANIFEST).read_bytes() == raw


def test_sync_failure_is_clean_and_retry_is_exact(tmp_path, monkeypatch, inputs):
    bundle, output, raw = inputs

    def fail():
        raise OSError('synthetic sync failure')

    on_sync(monkeypatch, 4, fail)
    with pytest.raises(OSError, match='synthetic sync failure'):
        delivery.create_delivery(bundle, COMMIT, output)
    clean(tmp_path, output)
    report = delivery.create_delivery(bundle, COMMIT, output)
    stored = json.loads((output / 'delivery-verification.json').read_bytes())
    assert stored == {key: value for key, value in report.items() if key != 'output'}
    paths = [output / stored['archives'][key]['path'] for key in ('application', 'sources')]
    verified = delivery.verify_archives(*paths, raw, COMMIT)
    for key in ('application', 'sources'):
        assert stored['archives'][key]['sha256'] == verified[key]['sha256']
    assert (output / 'START_HERE_UK.txt').read_text(encoding='utf-8') == delivery._start_here(
        paths[0].name, json.dumps(paths[1].name, ensure_ascii=False), False)
