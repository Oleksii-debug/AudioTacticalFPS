"""Exercise the multi-file export coordinator with actual shared file publication.

The job load and rendering boundaries are controlled; this is not model inference.
"""
from contextlib import nullcontext
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from carr_library.assistant import translation as tr
from carr_library.research import export_file

MARKER = 'translation-provenance.json'


class Draft:
    def __init__(self, value, *, source_id):
        self.text = value
        self.original = value
        self.source_id = source_id

    def replace_range(self, start, end, value, *, reason):
        assert (start, end) == (0, len(self.original))
        self.text = value

    def to_dict(self):
        return {'source_id': self.source_id, 'original': self.original, 'text': self.text}


@pytest.fixture
def context(tmp_path, monkeypatch):
    root = tmp_path / 'приватна бібліотека'
    root.mkdir()
    parent = tmp_path / 'експорт'
    parent.mkdir()
    source = 'Ім’я: Олена; 2026.\r\n# Цитата\n'
    translated = 'Name: Olena; 2026.\r\n# Quotation\n'
    original = root / 'source.txt'
    original.write_bytes(source.encode())
    job = {'schema': 'carr-translation-job/4', 'status': 'complete', 'source_text': source,
           'source_sha256': sha256(source.encode()).hexdigest(),
           'source_language': 'uk', 'target_language': 'en',
           'profile': {'provider': 'libretranslate-local', 'endpoint': 'http://127.0.0.1:5000', 'model': 'fixture'},
           'receipts': [{'text': translated, 'index': 0}],
           'structure': {'documents': [{}]}}
    # Keep the actual ledger-owner and receipt admission checks in this folder
    # suite. Only saved-job loading and rendering are controlled boundaries.
    service = tr.TranslationService(root)
    job.update(id='a' * 32, library_root=str(service.root),
               ledger_identity=service._ledger_identity(), allocations=[0], pending=None)
    job['receipts'][0].update(operation_id=job['id'] + '_0', detected_source=None)
    service.jobs = SimpleNamespace(lock=lambda identity: nullcontext(), load=lambda identity: deepcopy(job))
    monkeypatch.setattr(tr, 'NarrationDraft', Draft)
    monkeypatch.setattr(tr, 'job_parts', lambda job: ((job['source_text'],), (True,)))
    # This suite isolates the folder coordinator with controlled rendering;
    # actual checkpoint assembly is exercised by the chunk-separator suites.
    monkeypatch.setattr(tr, 'rendered_translation',
                        lambda job, **kwargs: ''.join(row['text'] for row in job['receipts']))
    monkeypatch.setattr(tr, 'is_advanced_job', lambda job: False)
    monkeypatch.setattr(tr, 'structure_hash', lambda value: 'a' * 64)
    monkeypatch.setattr(tr, 'export_structure', lambda structure, receipts, **kwargs: {
        'structured-translation.json': json.dumps(receipts, ensure_ascii=False),
        'structured-bilingual.html': '<p>Fixture &amp; text</p>'})
    return SimpleNamespace(service=service, parent=parent, target=parent / 'переклад',
                           original=original, job=job, root=root)


def run(c, **kwargs):
    # Each test prepares one completed synthetic legacy receipt in a real
    # ledger. Recompute its binding after the long-text/direction variants edit
    # the controlled job; no transport or model is invoked.
    profile = tr.ProviderProfile('folder-fixture', 'Folder publication fixture',
        'libretranslate-local', 'http://127.0.0.1:5000', 'fixture', ('translation',), local=True)
    request_hash = sha256(tr.canonical({key: c.job[key] for key in (
        'source_text', 'source_language', 'target_language')}).encode()).hexdigest()
    receipt = c.job['receipts'][0]
    receipt.update(request_hash=request_hash,
                   response_sha256=sha256(receipt['text'].encode()).hexdigest())
    approval = tr.JobApproval(c.job['id'], profile.fingerprint, (request_hash,),
                              budget_micros=0, max_calls=1, allow_loopback=True)
    ledger = c.service.gateway.ledger
    ledger.reserve(receipt['operation_id'], approval, request_hash, 0)
    ledger.finish(receipt['operation_id'], output_sha256=receipt['response_sha256'])
    return c.service.export(c.job['id'], c.target, **kwargs)


@pytest.mark.parametrize('point', ['draft', 'structured', 'report'])
def test_render_failure_does_not_create_folder(context, monkeypatch, point):
    def fail(*args, **kwargs):
        raise ValueError('controlled preparation failure')
    if point == 'draft':
        monkeypatch.setattr(tr, 'NarrationDraft', fail)
    elif point == 'structured':
        monkeypatch.setattr(tr, 'export_structure', fail)
    else:
        canonical = tr.canonical
        monkeypatch.setattr(tr, 'canonical', lambda value: fail() if 'files' in value else canonical(value))
    with pytest.raises(ValueError, match='controlled preparation'):
        run(context)
    assert not context.target.exists()


def test_cancelled_during_preparation_does_not_create_folder(context, monkeypatch):
    stopped = False
    def render(*args, **kwargs):
        nonlocal stopped
        stopped = True
        return {}
    monkeypatch.setattr(tr, 'export_structure', render)
    with pytest.raises((InterruptedError, TimeoutError)):
        run(context, cancelled=lambda: stopped)
    assert not context.target.exists()


def test_parent_replaced_during_preparation(context, monkeypatch):
    previous = context.parent.with_name('old-parent')
    def render(*args, **kwargs):
        context.parent.rename(previous)
        context.parent.mkdir()
        return {}
    monkeypatch.setattr(tr, 'export_structure', render)
    with pytest.raises(ValueError, match='changed'):
        run(context)
    assert not context.target.exists()
    assert not (previous / context.target.name).exists()


@pytest.mark.parametrize('after', [1, 3, 6])
def test_folder_replaced_between_publications(context, monkeypatch, after):
    original = tr.write_export
    old = context.target.with_name('moved-folder')
    count = 0
    def write(path, value, **kwargs):
        nonlocal count
        result = original(path, value, **kwargs)
        count += 1
        if count == after:
            context.target.rename(old)
            context.target.mkdir()
        return result
    monkeypatch.setattr(tr, 'write_export', write)
    with pytest.raises(ValueError, match='changed'):
        run(context)
    assert count == after
    assert not list(context.target.iterdir())
    assert not (old / MARKER).exists()
    assert len(list(old.iterdir())) == after


@pytest.mark.parametrize('at', [1, 7])
def test_folder_replaced_after_capture_before_write(context, monkeypatch, at):
    original = tr.write_export
    old = context.target.with_name('moved-folder')
    count = 0
    def write(path, value, **kwargs):
        nonlocal count
        count += 1
        if count == at:
            context.target.rename(old)
            context.target.mkdir()
        return original(path, value, **kwargs)
    monkeypatch.setattr(tr, 'write_export', write)
    with pytest.raises(ValueError, match='changed'):
        run(context)
    assert not list(context.target.iterdir())
    assert not (old / MARKER).exists()


@pytest.mark.parametrize('direction', ['uk-en', 'en-uk'])
@pytest.mark.parametrize('repeat', [1, 4000])
def test_complete_exact_bytes_and_marker(context, direction, repeat):
    source = context.job['source_text']
    translated = context.job['receipts'][0]['text']
    if direction == 'en-uk':
        source, translated = translated, source
        context.job.update(source_language='en', target_language='uk')
    source, translated = source * repeat, translated * repeat
    context.job.update(source_text=source, source_sha256=sha256(source.encode()).hexdigest())
    context.job['receipts'][0]['text'] = translated
    context.original.write_bytes(source.encode())
    result = run(context)
    marker = json.loads((context.target / MARKER).read_bytes())
    assert result['status'] == 'complete'
    assert len(marker['files']) == 6
    assert marker['files'] == result['files']
    for name, digest in marker['files'].items():
        assert sha256((context.target / name).read_bytes()).hexdigest() == digest
    assert marker['source_sha256'] == sha256(source.encode()).hexdigest()
    assert marker['source_language'] + '-' + marker['target_language'] == direction
    assert marker['quotation_authority'] is False
    assert marker['source_is_immutable'] is True
    assert marker['schema'] == 'carr-translation-export/4'
    assert marker['decoded_receipt_evidence'] == ['legacy-wire-only']
    assert (context.target / 'original.txt').read_bytes() == source.encode() == context.original.read_bytes()
    assert (context.target / 'translated.txt').read_bytes() == translated.encode()
    assert not list(context.target.glob('.research-export-*'))


def test_existing_folder_not_reused(context):
    context.target.mkdir()
    old = context.target / 'original.txt'
    old.write_bytes(b'old')
    with pytest.raises(FileExistsError):
        run(context)
    assert old.read_bytes() == b'old'
    assert not (context.target / MARKER).exists()


def test_conflicting_file_not_overwritten(context, monkeypatch):
    original = tr.write_export
    def write(path, value, **kwargs):
        result = original(path, value, **kwargs)
        if path.name == 'translation.narration.json':
            (context.target / 'translated.txt').write_bytes(b'conflict')
        return result
    monkeypatch.setattr(tr, 'write_export', write)
    with pytest.raises((FileExistsError, ValueError)):
        run(context)
    assert (context.target / 'translated.txt').read_bytes() == b'conflict'
    assert not (context.target / MARKER).exists()


@pytest.mark.parametrize('after', [1, 6])
def test_cancellation_after_publication_leaves_no_marker(context, monkeypatch, after):
    original = tr.write_export
    count = 0
    def write(path, value, **kwargs):
        nonlocal count
        result = original(path, value, **kwargs)
        count += 1
        return result
    monkeypatch.setattr(tr, 'write_export', write)
    with pytest.raises((InterruptedError, TimeoutError)):
        run(context, cancelled=lambda: count >= after)
    assert count == after
    assert not (context.target / MARKER).exists()
    assert not list(context.target.glob('.research-export-*'))


def test_write_failure_no_marker_and_no_temp(context, monkeypatch):
    original = export_file.os.fsync
    count = 0
    def fail(fd):
        nonlocal count
        count += 1
        if count == 3:
            raise OSError('synthetic disk failure')
        return original(fd)
    monkeypatch.setattr(export_file.os, 'fsync', fail)
    with pytest.raises(OSError, match='synthetic disk failure'):
        run(context)
    assert count == 3
    assert not (context.target / MARKER).exists()
    assert not list(context.target.glob('.research-export-*'))
    assert len(list(context.target.iterdir())) == 2


def test_create_only_conflict_is_never_read(context, monkeypatch):
    original = tr.write_export
    def write(path, value, **kwargs):
        result = original(path, value, **kwargs)
        if path.name == 'translation.narration.json':
            (context.target / 'translated.txt').write_bytes(b'conflict')
        return result
    def forbidden(*args, **kwargs):
        pytest.fail('A create-only conflict must not be fingerprinted.')
    monkeypatch.setattr(tr, 'write_export', write)
    monkeypatch.setattr(export_file, '_content_fingerprint', forbidden)
    with pytest.raises((FileExistsError, ValueError)):
        run(context)
    assert (context.target / 'translated.txt').read_bytes() == b'conflict'
    assert not (context.target / MARKER).exists()
