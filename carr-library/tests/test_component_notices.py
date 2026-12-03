"""Read installed notice bytes without treating component metadata as code."""
from hashlib import sha256
import json
import os

import pytest

from carr_library import __version__
from carr_library import component_notices as notices


@pytest.fixture
def bundle(tmp_path, monkeypatch):
    root = tmp_path / 'program'
    root.mkdir()
    monkeypatch.setattr(notices, 'program_directories', lambda: (root,))

    def seal(files):
        for name, body in files.items():
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(body)
        manifest = dict(schema=1, source_commit='a' * 40,
                        files={name: sha256(body).hexdigest() for name, body in files.items()})
        write(manifest)
        return root, manifest

    def write(manifest):
        (root / 'bundle-manifest.json').write_text(json.dumps(manifest), encoding='utf-8')

    return seal, write


def test_original_text_and_metadata_are_captured_without_opening_runtime_payloads(bundle, monkeypatch):
    supplied = 'Copyright власника\nClose {value} & original terms\n'.encode()
    files = {
        'notices/wheels/component-LICENSE.txt': b'\xef\xbb\xbf' + supplied,
        'notices/spelling/LICENSE': b'Original spelling terms',
        'models/MODEL_LICENSE.txt': b'Original model terms',
        'runtime-sbom.cdx.json': b'{"components":[]}',
        'application-source.json': b'{"source_commit":"' + b'a' * 40 + b'"}',
        'audio-runtime/ffmpeg.exe': b'not executable test data',
        'models/minilm/model.onnx': b'not a model',
        'notices/run.py': b'raise AssertionError("must not run")',
    }
    seal, _ = bundle
    root, _ = seal(files)
    reads, real = [], notices.read_bytes

    def capture(path, maximum):
        reads.append(path.relative_to(root).as_posix())
        return real(path, maximum)

    monkeypatch.setattr(notices, 'read_bytes', capture)
    catalog = notices.read_notices()
    assert catalog.version == __version__ and catalog.source_commit == 'a' * 40
    documents = {row.path: row for row in catalog.documents}
    assert set(documents) == set(files) - {
        'audio-runtime/ffmpeg.exe', 'models/minilm/model.onnx', 'notices/run.py'}
    row = documents['notices/wheels/component-LICENSE.txt']
    assert row.text == supplied.decode() and row.sha256 == sha256(b'\xef\xbb\xbf' + supplied).hexdigest()
    assert set(reads) == set(documents) | {'bundle-manifest.json'}
    assert reads.count('bundle-manifest.json') == 2
    assert (root / 'notices/wheels/component-LICENSE.txt').read_bytes() == b'\xef\xbb\xbf' + supplied


def test_source_installation_has_version_without_invented_notices(tmp_path, monkeypatch):
    monkeypatch.setattr(notices, 'program_directories', lambda: (tmp_path,))
    assert notices.read_notices() == notices.NoticeCatalog(__version__, None, ())


def test_changed_notice_is_not_displayed_as_inventory_text(bundle):
    seal, _ = bundle
    root, _ = seal({'notices/LICENSE.txt': b'original'})
    (root / 'notices/LICENSE.txt').write_bytes(b'changed!')
    with pytest.raises(ValueError, match='differs'):
        notices.read_notices()


@pytest.mark.parametrize('name', [
    '../private.txt', 'notices/../private.txt', '/notices/LICENSE.txt',
    'notices\\LICENSE.txt', 'notices//LICENSE.txt', 'notices/CON.txt',
    'notices/LICENSE.txt:stream',
])
def test_invalid_manifest_paths_fail_before_reading_any_notice(bundle, monkeypatch, name):
    seal, write = bundle
    root, manifest = seal({})
    manifest['files'][name] = 'a' * 64
    write(manifest)
    real, opened = notices.read_bytes, []

    def capture(path, maximum):
        opened.append(path)
        return real(path, maximum)

    monkeypatch.setattr(notices, 'read_bytes', capture)
    with pytest.raises(ValueError):
        notices.read_notices()
    assert opened == [root / 'bundle-manifest.json']


def test_case_aliases_and_multiple_bundle_roots_are_not_guessed(bundle, monkeypatch, tmp_path):
    seal, write = bundle
    root, manifest = seal({'notices/LICENSE.txt': b'original'})
    manifest['files']['notices/license.txt'] = manifest['files']['notices/LICENSE.txt']
    write(manifest)
    with pytest.raises(ValueError, match='identity'):
        notices.read_notices()
    other = tmp_path / 'other'
    other.mkdir()
    (other / 'bundle-manifest.json').write_bytes(b'{}')
    monkeypatch.setattr(notices, 'program_directories', lambda: (root, other))
    with pytest.raises(ValueError, match='ambiguous'):
        notices.read_notices()


def test_linked_notice_is_not_followed(bundle):
    seal, _ = bundle
    root, _ = seal({'notices/LICENSE.txt': b'original'})
    os.link(root / 'notices/LICENSE.txt', root / 'alias')
    with pytest.raises(ValueError, match='unlinked'):
        notices.read_notices()


@pytest.mark.parametrize('budget', ['MAX_DOCUMENT', 'MAX_TOTAL', 'MAX_DOCUMENTS'])
def test_notice_budgets_are_enforced_before_returning_a_partial_catalog(bundle, monkeypatch, budget):
    seal, _ = bundle
    seal({'notices/first.txt': b'12345', 'notices/second.txt': b'67890'})
    monkeypatch.setattr(notices, budget, 1 if budget == 'MAX_DOCUMENTS' else 6)
    if budget == 'MAX_DOCUMENT':
        monkeypatch.setattr(notices, budget, 4)
    with pytest.raises(ValueError):
        notices.read_notices()


@pytest.mark.parametrize('body', [b'\xff', b'terms\x00hidden'])
def test_nontext_notice_is_rejected(bundle, body):
    seal, _ = bundle
    seal({'notices/LICENSE.txt': body})
    with pytest.raises(ValueError):
        notices.read_notices()


def test_cancel_after_first_document_stops_before_reading_the_second(bundle, monkeypatch):
    seal, _ = bundle
    seal({'notices/first.txt': b'first', 'notices/second.txt': b'second'})
    cancelled, opened, real = False, [], notices.read_bytes

    def capture(path, maximum):
        nonlocal cancelled
        opened.append(path.name)
        result = real(path, maximum)
        if path.name == 'first.txt':
            cancelled = True
        return result

    monkeypatch.setattr(notices, 'read_bytes', capture)
    with pytest.raises(InterruptedError):
        notices.read_notices(cancelled=lambda: cancelled)
    assert opened == ['bundle-manifest.json', 'first.txt']


def test_manifest_change_during_read_rejects_the_snapshot(bundle, monkeypatch):
    seal, write = bundle
    _, manifest = seal({'notices/LICENSE.txt': b'original'})
    real = notices.read_bytes

    def capture(path, maximum):
        result = real(path, maximum)
        if path.name == 'LICENSE.txt':
            manifest['source_commit'] = 'b' * 40
            write(manifest)
        return result

    monkeypatch.setattr(notices, 'read_bytes', capture)
    with pytest.raises(ValueError, match='changed while reading'):
        notices.read_notices()
