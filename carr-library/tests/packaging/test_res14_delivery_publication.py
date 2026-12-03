"""Real synthetic two-archive publication, including metadata and late stop."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import time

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


OFFLINE_GIT = {'GIT_NO_LAZY_FETCH': '1', 'GIT_TERMINAL_PROMPT': '0', 'GIT_ALLOW_PROTOCOL': ''}


def provenance_module(name):
    spec = importlib.util.spec_from_file_location('offline_provenance_' + name,
                                                ROOT / 'packaging' / (name + '.py'))
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


provenance_builder = provenance_module('build_windows_bundle')
provenance_wheel = provenance_module('source_wheel')


def environment_digest():
    # Never include the caller's environment values in an assertion traceback.
    return hashlib.sha256(json.dumps(dict(os.environ), sort_keys=True).encode()).hexdigest()


@pytest.mark.parametrize('route', ['delivery', 'launcher', 'wheel'])
def test_each_provenance_child_forbids_transport_without_mutating_caller(tmp_path, monkeypatch, route):
    for key, value in {'GIT_NO_LAZY_FETCH': '0', 'GIT_TERMINAL_PROMPT': '1',
                       'GIT_ALLOW_PROTOCOL': 'https:file',
                       'RES14_PROVENANCE_SENTINEL': 'retained'}.items():
        monkeypatch.setenv(key, value)
    before = environment_digest()
    calls = []

    def unavailable(command, **kwargs):
        child = kwargs.get('env', {})
        assert {key: child.get(key) for key in OFFLINE_GIT} == OFFLINE_GIT
        assert child.get('RES14_PROVENANCE_SENTINEL') == 'retained'
        assert kwargs['timeout'] == {'delivery': 5, 'launcher': 30, 'wheel': 20}[route]
        calls.append(command)
        raise subprocess.CalledProcessError(128, command, stderr=b'Synthetic absent local object')

    if route == 'delivery':
        monkeypatch.setattr(delivery.subprocess, 'check_output', unavailable)
        assert delivery._tree('a' * 40) is None
    elif route == 'launcher':
        (tmp_path / 'ResearchLibrary.exe').write_bytes(b'Inert source-admission fixture')
        receipt = dict(schema=1, release_status='unsigned-private-candidate', source_sha256={
            name: '0' * 64 for name in ('launcher.c', 'launcher_core.h', 'launcher.rc', 'launcher.manifest')})
        (tmp_path / 'build-evidence.json').write_text(json.dumps(receipt), encoding='utf-8')
        monkeypatch.setattr(provenance_builder.subprocess, 'check_output', unavailable)
        with pytest.raises(ValueError, match='verified locally'):
            provenance_builder.verify_native_launcher(tmp_path, 'a' * 40)
    else:
        monkeypatch.setattr(provenance_wheel.subprocess, 'run', unavailable)
        with pytest.raises(ValueError, match='available locally'):
            provenance_wheel._git(tmp_path, 'rev-parse', '--verify', 'a' * 40 + '^{tree}')
    assert len(calls) == 1
    assert environment_digest() == before


@pytest.fixture
def local_source(tmp_path, monkeypatch):
    repo = tmp_path / 'local source'
    repo.mkdir()
    environment = dict(os.environ, **OFFLINE_GIT, GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=os.devnull,
                       GIT_AUTHOR_NAME='Synthetic Test', GIT_AUTHOR_EMAIL='test@example.invalid',
                       GIT_COMMITTER_NAME='Synthetic Test', GIT_COMMITTER_EMAIL='test@example.invalid')

    def git(*arguments):
        return subprocess.check_output(['git', '-C', str(repo), *arguments],
                                       env=environment, stderr=subprocess.PIPE, timeout=5)

    git('init', '-q')
    content = b'Exact committed source fixture\n'
    (repo / 'source.txt').write_bytes(content)
    git('add', 'source.txt')
    git('commit', '-qm', 'Synthetic local provenance')
    commit = git('rev-parse', 'HEAD').decode().strip()
    tree = git('rev-parse', 'HEAD^{tree}').decode().strip()
    # Only this disposable local repository is configured; never contact it.
    git('config', 'remote.origin.url', 'https://example.invalid/never-fetched.git')
    git('config', 'remote.origin.promisor', 'true')
    git('config', 'remote.origin.partialclonefilter', 'blob:none')
    git('config', 'protocol.https.allow', 'always')
    monkeypatch.setattr(delivery, 'HERE', repo / 'carr-library/packaging')
    return repo, commit, tree, content


def test_present_commit_and_source_blob_remain_verifiable(local_source):
    repo, commit, tree, content = local_source
    assert delivery._tree(commit) == tree
    assert provenance_wheel._git(repo, 'cat-file', 'blob', commit + ':source.txt') == content


@pytest.mark.parametrize('route', ['delivery', 'wheel'])
def test_missing_promisor_object_fails_closed_without_waiting_for_transport(local_source, route):
    repo, _commit, _tree, _content = local_source
    started = time.monotonic()
    if route == 'delivery':
        assert delivery._tree('a' * 40) is None
    else:
        with pytest.raises(ValueError, match='available locally'):
            provenance_wheel._git(repo, 'cat-file', 'blob', 'a' * 40)
    assert time.monotonic() - started < 5
