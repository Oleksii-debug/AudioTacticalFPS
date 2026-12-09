"""A translation export marker must describe the files actually published.

Use real jobs, the provider ledger and create-only file publication. Only the
provider replies are synthetic; no network or model inference is performed.
"""
from hashlib import sha256
import json
import os
from pathlib import Path
from threading import Event
from types import SimpleNamespace

import pytest

from carr_library.assistant import translation as tr
from carr_library.assistant.translation_structure import capture_text
from carr_library.research import export_file
from tests.assistant.test_translation import ready, submit, text_calls


MARKER = 'translation-provenance.json'
PAYLOADS = ('translation.narration.json', 'translated.txt', 'original.txt',
            'bilingual.txt', 'structured-translation.json', 'structured-bilingual.html')
SOURCE = '# Original title\r\n\r\nSynthetic <tag> & statement.\n\n`QX-17`\n'


@pytest.fixture
def completed(ready, tmp_path):
    service, profile, _, transport = ready
    structure = capture_text(SOURCE, title='Синтетичне джерело', markdown=True)
    approval = tr.translation_approval(profile, SOURCE, 'en', 'uk', 2_000_000,
                                      structure=structure)
    identity = service.submit(profile, SOURCE, 'en', 'uk', approval=approval,
                              structure=structure)
    assert service.resume(identity)['status'] == 'complete'
    checkpoint = service.jobs.path(identity).read_bytes()
    calls = len(text_calls(transport))
    context = SimpleNamespace(service=service, identity=identity,
        target=tmp_path / 'експорт перекладу', transport=transport)
    yield context
    # Export failures must not rewrite source receipts or repeat provider calls.
    assert service.jobs.path(identity).read_bytes() == checkpoint
    assert len(text_calls(transport)) == calls
    assert service.jobs.load(identity)['source_text'] == SOURCE


def export(context, **kwargs):
    return context.service.export(context.identity, context.target, **kwargs)


def damage(path, kind):
    original = path.read_bytes()
    info = path.stat()
    if kind == 'same-size-restored-mtime':
        changed = bytes((original[0] ^ 1,)) + original[1:]
        path.write_bytes(changed)
        os.utime(path, ns=(info.st_atime_ns, info.st_mtime_ns))
        assert path.stat().st_size == info.st_size
        assert path.stat().st_mtime_ns == info.st_mtime_ns
        assert sha256(path.read_bytes()).digest() != sha256(original).digest()
    elif kind == 'missing':
        path.unlink()
    elif kind == 'same-bytes-new-inode':
        replacement = path.with_name('replacement.tmp')
        replacement.write_bytes(original)
        os.utime(replacement, ns=(info.st_atime_ns, info.st_mtime_ns))
        assert (replacement.stat().st_dev, replacement.stat().st_ino) != (info.st_dev, info.st_ino)
        os.replace(replacement, path)
        assert path.read_bytes() == original
    else:
        raise AssertionError(kind)


@pytest.mark.parametrize('name', PAYLOADS)
@pytest.mark.parametrize('kind', ['same-size-restored-mtime', 'missing', 'same-bytes-new-inode'])
def test_changed_payload_cannot_receive_completion_marker(completed, monkeypatch, name, kind):
    original = tr.write_export
    changed = False

    def write(path, value, **kwargs):
        nonlocal changed
        if path.name == MARKER:
            damage(completed.target / name, kind)
            changed = True
        return original(path, value, **kwargs)

    monkeypatch.setattr(tr, 'write_export', write)
    with pytest.raises((ValueError, OSError, RuntimeError)):
        export(completed)
    assert changed
    assert not (completed.target / MARKER).exists()
    assert not list(completed.target.glob('.research-export-*'))


def test_corruption_before_first_identity_capture_is_still_hashed(completed, monkeypatch):
    original = tr.write_export

    def write(path, value, **kwargs):
        receipt = original(path, value, **kwargs)
        if path.name == 'translation.narration.json':
            damage(path, 'same-size-restored-mtime')
        return receipt

    monkeypatch.setattr(tr, 'write_export', write)
    with pytest.raises((ValueError, OSError, RuntimeError)):
        export(completed)
    assert not (completed.target / MARKER).exists()


@pytest.mark.parametrize('callback_index', [1, 2, 3, 4])
def test_marker_cancellation_callback_cannot_change_prior_payload(completed, monkeypatch, callback_index):
    original = tr.write_export
    marker_active, calls, changed = False, 0, False

    def write(path, value, **kwargs):
        nonlocal marker_active
        marker_active = path.name == MARKER
        try:
            return original(path, value, **kwargs)
        finally:
            marker_active = False

    def cancelled():
        nonlocal calls, changed
        if marker_active:
            calls += 1
            if calls == callback_index:
                damage(completed.target / 'original.txt', 'same-size-restored-mtime')
                changed = True
        return False

    monkeypatch.setattr(tr, 'write_export', write)
    with pytest.raises((ValueError, OSError, RuntimeError)):
        export(completed, cancelled=cancelled)
    assert changed and calls == callback_index
    assert not (completed.target / MARKER).exists()
    assert not list(completed.target.glob('.research-export-*'))


@pytest.mark.parametrize('kind', ['missing', 'same-bytes-new-inode'])
def test_last_marker_callback_rejects_missing_or_replaced_payload(completed, monkeypatch, kind):
    original = tr.write_export
    marker_active, calls, changed = False, 0, False

    def write(path, value, **kwargs):
        nonlocal marker_active
        marker_active = path.name == MARKER
        try:
            return original(path, value, **kwargs)
        finally:
            marker_active = False

    def cancelled():
        nonlocal calls, changed
        if marker_active:
            calls += 1
            if calls == 4:
                damage(completed.target / 'translated.txt', kind)
                changed = True
        return False

    monkeypatch.setattr(tr, 'write_export', write)
    with pytest.raises((ValueError, OSError, RuntimeError)):
        export(completed, cancelled=cancelled)
    assert changed and calls == 4
    assert not (completed.target / MARKER).exists()


def test_unexpected_hardlink_cannot_be_admitted_as_a_payload(completed, monkeypatch, tmp_path):
    original = tr.write_export
    alias = tmp_path / 'unapproved-alias'

    def write(path, value, **kwargs):
        if path.name == MARKER:
            os.link(completed.target / 'original.txt', alias)
        return original(path, value, **kwargs)

    monkeypatch.setattr(tr, 'write_export', write)
    with pytest.raises((ValueError, OSError, RuntimeError)):
        export(completed)
    assert alias.read_bytes() == SOURCE.encode()
    assert not (completed.target / MARKER).exists()


def test_final_stop_retains_payloads_without_completion_marker(completed, monkeypatch):
    original = tr.write_export
    marker_active, calls = False, 0

    def write(path, value, **kwargs):
        nonlocal marker_active
        marker_active = path.name == MARKER
        try:
            return original(path, value, **kwargs)
        finally:
            marker_active = False

    def cancelled():
        nonlocal calls
        if marker_active:
            calls += 1
        return marker_active and calls == 4

    monkeypatch.setattr(tr, 'write_export', write)
    with pytest.raises((InterruptedError, TimeoutError)):
        export(completed, cancelled=cancelled)
    assert calls == 4
    assert all((completed.target / name).is_file() for name in PAYLOADS)
    assert not (completed.target / MARKER).exists()
    assert not list(completed.target.glob('.research-export-*'))


def test_stop_after_manifest_commit_keeps_completed_result(completed, monkeypatch):
    original = tr.write_export
    stop = Event()
    after_commit_calls = 0

    def write(path, value, **kwargs):
        receipt = original(path, value, **kwargs)
        if path.name == MARKER:
            stop.set()
        return receipt

    def cancelled():
        nonlocal after_commit_calls
        if stop.is_set():
            after_commit_calls += 1
        return stop.is_set()

    monkeypatch.setattr(tr, 'write_export', write)
    result = export(completed, cancelled=cancelled)
    assert result['status'] == 'complete' and stop.is_set()
    assert after_commit_calls == 0
    manifest = json.loads((completed.target / MARKER).read_bytes())
    assert manifest['files'] == result['files']
    assert all(sha256((completed.target / name).read_bytes()).hexdigest() == digest
               for name, digest in manifest['files'].items())


def test_ordinary_structured_export_keeps_all_exact_payloads(completed):
    result = export(completed)
    manifest = json.loads((completed.target / MARKER).read_bytes())
    assert set(manifest['files']) == set(PAYLOADS)
    assert result == {'status': 'complete', 'path': str(completed.target), 'files': manifest['files']}
    assert manifest['source_sha256'] == sha256(SOURCE.encode()).hexdigest()
    assert manifest['source_is_immutable'] is True and manifest['quotation_authority'] is False
    assert all(sha256((completed.target / name).read_bytes()).hexdigest() == digest
               for name, digest in manifest['files'].items())
    assert not list(completed.target.glob('.research-export-*'))


def test_ordinary_unstructured_export_keeps_existing_format(ready, tmp_path):
    service, profile, _, transport = ready
    identity = submit(service, profile, 'An exact synthetic source.\r\n')
    assert service.resume(identity)['status'] == 'complete'
    calls = len(text_calls(transport))
    target = tmp_path / 'plain-export'
    result = service.export(identity, target)
    manifest = json.loads((target / MARKER).read_bytes())
    assert set(manifest['files']) == set(PAYLOADS[:4])
    assert manifest['schema'] == 'carr-translation-export/1'
    assert result['status'] == 'complete'
    assert manifest['files'] == result['files']
    assert all(sha256((target / name).read_bytes()).hexdigest() == digest
               for name, digest in manifest['files'].items())
    assert len(text_calls(transport)) == calls


def test_new_export_does_not_inherit_existing_file_overwrite_limits(completed, monkeypatch):
    monkeypatch.setattr(export_file, '_MAX_OVERWRITE_BYTES', 1)
    monkeypatch.setattr(export_file, '_OVERWRITE_CHECK_SECONDS', 0)
    assert export(completed)['status'] == 'complete'


def test_known_publication_cleanup_warning_does_not_invalidate_saved_payload(completed, monkeypatch, caplog):
    original_write, original_unlink = tr.write_export, Path.unlink
    retain_temporary = False

    def unlink(path, *args, **kwargs):
        if retain_temporary and path.name.startswith('.research-export-'):
            raise OSError('synthetic retained staging alias')
        return original_unlink(path, *args, **kwargs)

    def write(path, value, **kwargs):
        nonlocal retain_temporary
        retain_temporary = path.name == 'original.txt'
        try:
            return original_write(path, value, **kwargs)
        finally:
            retain_temporary = False

    monkeypatch.setattr(Path, 'unlink', unlink)
    monkeypatch.setattr(tr, 'write_export', write)
    result = export(completed)
    assert result['status'] == 'complete'
    if os.name == 'nt':
        # Windows uses one native no-clobber rename, with no unlink window.
        assert 'Temporary-file cleanup is still pending' not in caplog.text
        assert (completed.target / 'original.txt').stat().st_nlink == 1
    else:
        assert 'Temporary-file cleanup is still pending' in caplog.text
        assert (completed.target / 'original.txt').stat().st_nlink == 2
    manifest = json.loads((completed.target / MARKER).read_bytes())
    assert all(sha256((completed.target / name).read_bytes()).hexdigest() == digest
               for name, digest in manifest['files'].items())
