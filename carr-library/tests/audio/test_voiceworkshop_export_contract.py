"""Exercise approval and export receipt integrity with real PCM and JSON."""
from hashlib import sha256
import json
from pathlib import Path
import wave

import pytest
from carr_library.audio import voiceworkshop_review as workshop


@pytest.fixture
def corpus(tmp_path):
    rows = []
    for n, lang in [(1, 'uk'), (2, 'en')]:
        path = tmp_path / f'{n}.wav'
        with wave.open(str(path), 'wb') as stream:
            stream.setparams((1, 2, 8000, 0, 'NONE', 'not compressed'))
            stream.writeframes(bytes([n, 0]) * 8000)
        rows.append(dict(id=str(n), audio_path=str(path), speaker='Owner', text='Test.',
                         session=f'session-{n}', source_sha256=str(n) * 64,
                         speaker_verified=True, text_verified=True, clean_verified=True,
                         language_id=lang, approved_audio_sha256=sha256(path.read_bytes()).hexdigest()))
    manifest = tmp_path / 'review.json'
    manifest.write_text(json.dumps(rows), encoding='utf-8')
    return manifest, rows


@pytest.mark.parametrize('bad', ['und', 'not a code', '', None, 123, 'en/uk'])
def test_invalid_existing_language_cannot_be_approved(corpus, bad):
    manifest, rows = corpus
    rows[0]['language_id'] = bad
    manifest.write_text(json.dumps(rows), encoding='utf-8')
    review = workshop.VoiceWorkshopReview(manifest, manifest.parent)
    before = review.row(0)
    with pytest.raises(ValueError, match='transcript language'):
        review.update(0, speaker='Owner', transcript='Test.', speaker_verified=True,
                      text_verified=True, clean_verified=True)
    assert review.row(0) == before
    assert not review.dirty


@pytest.mark.parametrize('bad', ['und', 'not a code', '', None, 123, 'en/uk'])
def test_invalid_approved_language_rejected_by_preflight(corpus, bad):
    manifest, rows = corpus
    rows[0]['language_id'] = bad
    manifest.write_text(json.dumps(rows), encoding='utf-8')
    with pytest.raises(ValueError, match='language identifier'):
        workshop.audit_voiceworkshop_review(manifest, manifest.parent, 'Owner')


def test_legacy_missing_language_and_regional_tag_remain_supported(corpus):
    manifest, rows = corpus
    del rows[0]['language_id']
    rows[1]['language_id'] = 'en-US'
    manifest.write_text(json.dumps(rows), encoding='utf-8')
    report = workshop.audit_voiceworkshop_review(manifest, manifest.parent, 'Owner')
    assert set(report['languages']) == {'uk', 'en-us'}


def test_correct_invalid_language_explicitly(corpus):
    manifest, rows = corpus
    rows[0]['language_id'] = 'und'
    manifest.write_text(json.dumps(rows), encoding='utf-8')
    review = workshop.VoiceWorkshopReview(manifest, manifest.parent)
    review.update(0, speaker='Owner', transcript='Test.', speaker_verified=True,
                  text_verified=True, clean_verified=True, language_id=' UK-UA ')
    assert review.row(0)['language_id'] == 'uk-ua'


def _worker(problem):
    def run(_code, _assets, request, destination, **_kwargs):
        rows = json.loads(request.read_bytes())
        destination.mkdir()
        stats = {}
        for name, row in zip(('train', 'dev'), rows):
            data = {key: row[key] for key in ('id', 'audio_path', 'text', 'language_id')}
            (destination / f'{name}.jsonl').write_text(json.dumps(data) + '\n', encoding='utf-8')
            stats[name] = dict(clips=1, hours=1 / 3600, sessions=[row['session']])
        if problem == 'count': stats['train']['clips'] = 2
        if problem == 'bool': stats['train']['clips'] = True
        if problem == 'hours': stats['dev']['hours'] = 1
        if problem == 'negative': stats['dev']['hours'] = -1
        if problem == 'huge': stats['dev']['hours'] = 10 ** 400
        if problem == 'session': stats['train']['sessions'] = ['unreviewed']
        if problem == 'duplicate-session': stats['train']['sessions'] *= 2
        if problem == 'session-type': stats['train']['sessions'] = 'session-1'
        if problem == 'extra': stats['train']['extra'] = 'unexpected'
        if problem == 'missing': del stats['dev']
        if problem == 'rounding': stats['train']['hours'] = (1 + 1 / 24000) / 3600
        raw = json.dumps(stats)
        if problem == 'invalid-json': raw = 'invalid JSON'
        if problem == 'duplicate-key': raw = '{"train":{},' + raw[1:]
        if problem == 'nan': raw = raw.replace(str(1 / 3600), 'NaN')
        (destination / 'audit.json').write_text(raw, encoding='utf-8')
    return run


def _export(corpus, monkeypatch, problem):
    manifest, _ = corpus
    monkeypatch.setattr(workshop, '_workshop_assets', lambda *args: ('controlled',))
    monkeypatch.setattr(workshop, '_workshop_fingerprint', lambda *args: ('stable',))
    monkeypatch.setattr(workshop, '_run_workshop', _worker(problem))
    destination = manifest.parent / 'export'
    result = workshop.export_voiceworkshop_corpus(manifest, manifest.parent, 'Owner',
                                                    manifest.parent, destination, ffmpeg=None)
    return destination, result


@pytest.mark.parametrize('problem', ['count', 'bool', 'hours', 'negative', 'huge', 'session',
    'duplicate-session', 'session-type', 'extra', 'missing', 'invalid-json', 'duplicate-key', 'nan'])
def test_bad_worker_receipt_cannot_be_published(corpus, monkeypatch, problem):
    manifest, _ = corpus
    original = manifest.read_bytes()
    with pytest.raises(ValueError):
        _export(corpus, monkeypatch, problem)
    assert not (manifest.parent / 'export').exists()
    assert not list(manifest.parent.glob('.voiceworkshop-export-*'))
    assert manifest.read_bytes() == original


@pytest.mark.parametrize('problem', ['valid', 'rounding'])
def test_valid_worker_receipt_bound_to_export(corpus, monkeypatch, problem):
    destination, report = _export(corpus, monkeypatch, problem)
    split = report['exported_split']
    assert split['worker_receipt_sha256'] == sha256((destination / 'audit.json').read_bytes()).hexdigest()
    assert split['train']['seconds'] == split['dev']['seconds'] == 1
    assert 'session-1' not in str(report) and 'session-2' not in str(report)


@pytest.mark.parametrize('name', ['train.jsonl', 'dev.jsonl', 'audit.json', 'extra.json'])
def test_export_changed_during_tool_recheck_is_not_published(corpus, monkeypatch, name):
    manifest, _ = corpus
    calls = 0

    def fingerprint(*args):
        nonlocal calls
        calls += 1
        if calls == 2:
            stage, = manifest.parent.glob('.voiceworkshop-export-*')
            path = stage / 'export' / name
            if path.exists():
                # Preserve the byte length, while modifying verified content.
                data = path.read_bytes()
                path.write_bytes(b' ' + data[1:])
            else:
                path.write_text('{}', encoding='utf-8')
        return ('stable',)

    monkeypatch.setattr(workshop, '_workshop_assets', lambda *args: ('controlled',))
    monkeypatch.setattr(workshop, '_workshop_fingerprint', fingerprint)
    monkeypatch.setattr(workshop, '_run_workshop', _worker('valid'))
    destination = manifest.parent / 'export'
    with pytest.raises(ValueError, match='changed before publication'):
        workshop.export_voiceworkshop_corpus(manifest, manifest.parent, 'Owner',
                                              manifest.parent, destination, ffmpeg=None)
    assert calls == 2
    assert not destination.exists()
    assert not list(manifest.parent.glob('.voiceworkshop-export-*'))


def _decoder_probe(tmp_path, probe):
    import subprocess
    import sys

    source = tmp_path / 'source'
    package = source / 'voiceworkshop'
    package.mkdir(parents=True)
    (package / '__init__.py').write_text('', encoding='utf-8')
    (package / 'audio.py').write_text('import subprocess\n', encoding='utf-8')
    sample = tmp_path / 'allowed.wav'
    request = tmp_path / 'request.json'
    request.write_text(json.dumps([{'audio_path': str(sample)}]), encoding='utf-8')
    completed = subprocess.run([sys.executable, '-I', '-B', '-c', workshop._WORKER_SETUP + probe,
        str(source), str(request), str(tmp_path / 'export'), sys.executable],
        capture_output=True, text=True, timeout=30)
    assert completed.returncode == 0, completed.stderr


def test_decoder_guard_admits_only_authorized_posix_spawn(tmp_path):
    _decoder_probe(tmp_path, r'''
command = [str(ffmpeg), '-nostdin', '-v', 'error', '-i', next(iter(allowed)),
           '-vn', '-ar', '24000', '-ac', '1', '-f', 'f32le', 'pipe:1']

def refused(event, *args):
    try:
        sys.audit(event, *args)
    except PermissionError:
        return
    raise AssertionError('An unauthorized audit event was accepted: ' + event)

refused('os.posix_spawn', str(ffmpeg), command, {})
refused('subprocess.Popen', str(ffmpeg), command, None, None)

def checked_run(argv, **options):
    sys.audit('os.posix_spawn', str(ffmpeg), argv, {})
    refused('os.posix_spawn', str(ffmpeg) + '.other', argv, {})
    refused('os.posix_spawn', str(ffmpeg), argv + ['unexpected'], {})
    refused('socket.connect', None, None)
    refused('os.system', b'unexpected')
    return 'authorized'

run = checked_run
assert local_decode(command, capture_output=True, timeout=1) == 'authorized'
refused('os.posix_spawn', str(ffmpeg), command, {})
refused('subprocess.Popen', str(ffmpeg), command, None, None)
''')


def test_decoder_guard_allows_real_selected_child_process(tmp_path):
    _decoder_probe(tmp_path, r'''
# The Python executable is an inert stand-in for FFmpeg. Its FFmpeg options
# intentionally fail, but the selected executable must actually be launched.
command = [str(ffmpeg), '-nostdin', '-v', 'error', '-i', next(iter(allowed)),
           '-vn', '-ar', '24000', '-ac', '1', '-f', 'f32le', 'pipe:1']
completed = local_decode(command, capture_output=True, timeout=10)
assert completed.returncode != 0
assert completed.stderr
try:
    run([str(ffmpeg), '-c', 'pass'], capture_output=True, timeout=10)
except PermissionError:
    pass
else:
    raise AssertionError('A second unapproved child was launched.')
''')
