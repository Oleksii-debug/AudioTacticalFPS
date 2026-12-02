"""The review and local exporter must partition the same recording sessions."""
import json
from hashlib import sha256
import math
import unicodedata
import wave

import pytest
from carr_library.audio import voiceworkshop_review as workshop


CASES = [('A', ' A ', 'B'), ('Café', 'Cafe\u0301', 'other'), ('A', 'A', 'B'), ('A', 'a', 'B')]


def _review(tmp_path, sessions):
    rows = []
    for i, session in enumerate(sessions):
        path = tmp_path / f'clip-{i}.wav'
        pcm = b''.join(round(3000 * math.sin(2 * math.pi * (200 + 50 * i) * n / 24000))
                       .to_bytes(2, 'little', signed=True) for n in range(24000))
        with wave.open(str(path), 'wb') as stream:
            stream.setparams((1, 2, 24000, 0, 'NONE', 'not compressed'))
            stream.writeframes(pcm)
        rows.append(dict(id=str(i), audio_path=str(path), speaker='Synthetic', text=f'Synthetic {i}',
                         language_id='uk', session=session, source_sha256=str(i)*64,
                         speaker_verified=True, clean_verified=True, text_verified=True,
                         approved_audio_sha256=sha256(path.read_bytes()).hexdigest()))
    manifest = tmp_path / 'review.json'
    manifest.write_text(json.dumps(rows, ensure_ascii=False), encoding='utf-8')
    return manifest


def _run_split(request, destination):
    # Match the pinned VoiceWorkshop split_sessions partition on raw strings.
    rows = json.loads(request.read_text(encoding='utf-8'))
    sessions = sorted({row['session'] for row in rows}, key=lambda s: sha256(s.encode()).hexdigest())
    held_out = set(sessions[:max(1, round(len(sessions)*.15))])
    destination.mkdir()
    receipt = {}
    for name in ('train', 'dev'):
        items = [row for row in rows if (row['session'] in held_out) == (name == 'dev')]
        payload = [{key: row[key] for key in ('id', 'audio_path', 'text', 'language_id')} for row in items]
        (destination / f'{name}.jsonl').write_text(''.join(json.dumps(row)+'\n' for row in payload), encoding='utf-8')
        receipt[name] = dict(clips=len(items), hours=len(items)/3600,
                             sessions=sorted({row['session'] for row in items}))
    (destination / 'audit.json').write_text(json.dumps(receipt), encoding='utf-8')


def _exercise(tmp_path, monkeypatch, sessions, worker):
    manifest = _review(tmp_path, sessions)
    before = manifest.read_bytes()
    normalized = [unicodedata.normalize('NFC', name.strip()) for name in sessions]
    seen = []
    monkeypatch.setattr(workshop, '_workshop_assets', lambda *args: ('source', 'python', 'decoder'))
    monkeypatch.setattr(workshop, '_workshop_fingerprint', lambda *args: ('a'*64, 'b'*64))
    def run(code, assets, request, destination, **kwargs):
        seen.extend(row['session'] for row in json.loads(request.read_text(encoding='utf-8')))
        worker(request, destination)
    monkeypatch.setattr(workshop, '_run_workshop', run)
    destination = tmp_path/'export'
    result = workshop.export_voiceworkshop_corpus(manifest, tmp_path, 'Synthetic', tmp_path,
                                                   destination, ffmpeg=None)
    assert manifest.read_bytes() == before
    assert seen == normalized
    report = result['exported_split']
    assert report['train']['clips'] + report['dev']['clips'] == 3
    assert report['train']['sessions'] + report['dev']['sessions'] == len(set(normalized))
    assert report['reviewed_unique_wavs_omitted'] == 0
    splits = {row['id']: name for name in ('train', 'dev')
              for row in map(json.loads, (destination/f'{name}.jsonl').read_text(encoding='utf-8').splitlines())}
    for i in range(len(sessions)):
        for j in range(i):
            if normalized[i] == normalized[j]:
                assert splits[str(i)] == splits[str(j)]
    assert not list(tmp_path.glob('.voiceworkshop-export-*'))


@pytest.mark.parametrize('sessions', CASES)
def test_export_uses_review_session_identity(tmp_path, monkeypatch, sessions):
    _exercise(tmp_path, monkeypatch, sessions, _run_split)
