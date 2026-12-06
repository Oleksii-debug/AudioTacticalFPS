"""Synthetic PCM and controlled VoiceWorkshop worker receipt regression."""
import hashlib
import json
from pathlib import Path
import wave

import pytest
from carr_library.audio import voiceworkshop_review as m


def make_wav(path, value=1, rate=8000):
    with wave.open(str(path), 'wb') as out:
        out.setparams((1, 2, rate, 0, 'NONE', 'not compressed'))
        out.writeframes(value.to_bytes(2, 'little') * rate)
    return path


def test_header_and_hash_share_identity(tmp_path, monkeypatch):
    source = make_wav(tmp_path / 'референс.wav')
    replacement = make_wav(tmp_path / 'new.wav', 2, 16000)
    original_digest = m.digest_file

    def changed(path, **kw):
        replacement.replace(source)
        return original_digest(path, **kw)

    monkeypatch.setattr(m, 'digest_file', changed)
    # Windows may refuse the replacement while the guarded reader is open.
    with pytest.raises((RuntimeError, PermissionError)):
        m._comparison_inputs(source, None, lambda: False)


@pytest.mark.parametrize('missing', [1, 2, 100, 8000])
def test_truncated_pcm_is_rejected(tmp_path, missing):
    source = make_wav(tmp_path / 'reference.wav')
    source.write_bytes(source.read_bytes()[:-missing])
    with pytest.raises(ValueError, match='truncated PCM'):
        m._comparison_inputs(source, None, lambda: False)


def test_cancel_before_path_lookup(tmp_path):
    with pytest.raises(InterruptedError):
        m._comparison_inputs(tmp_path / 'missing.wav', None, lambda: True)


@pytest.mark.parametrize('with_transcript', [False, True])
def test_valid_sample_preserves_bytes(tmp_path, with_transcript):
    source = make_wav(tmp_path / 'українська.wav')
    original = source.read_bytes()
    transcript = tmp_path / 'слова.json' if with_transcript else None
    if transcript:
        transcript.write_text('{"text":"Привіт"}', encoding='utf-8')
    observed = m._comparison_inputs(source, transcript, lambda: False)
    assert observed == (source, 1, hashlib.sha256(original).hexdigest(), transcript,
                        hashlib.sha256(transcript.read_bytes()).hexdigest() if transcript else None)
    assert source.read_bytes() == original


@pytest.mark.parametrize('field,value', [
    ('schema_version', True), ('schema_version', 1.0), ('schema_version', '1'),
    ('observed_speed_ratio', 10**400), ('median_pitch_ratio', 10**400),
    ('reference_pause_median_s', 10**400), ('candidate_pause_median_s', 10**400),
    ('observed_speed_ratio', -1), ('median_pitch_ratio', True),
    ('quality', None), ('quality', []), ('quality', 'invalid'),
    ('duration_s', 10**400), ('duration_s', True), ('duration_s', 2),
    ('reference_pause_median_s', 1.02), ('candidate_pause_median_s', 1.02),
    ('reference_pause_median_s', 120), ('candidate_pause_median_s', 120),
])
def test_malformed_receipt_never_publishes(tmp_path, monkeypatch, field, value):
    _compare(tmp_path, monkeypatch, field, value, invalid=True)


@pytest.mark.parametrize('field,value', [('schema_version', 1), ('observed_speed_ratio', 1.25),
    ('median_pitch_ratio', None), ('reference_pause_median_s', 0), ('duration_s', 1.0),
    ('reference_pause_median_s', 1.0), ('candidate_pause_median_s', 1.0),
    ('reference_pause_median_s', 1.005), ('candidate_pause_median_s', None)])
def test_valid_receipt_publishes(tmp_path, monkeypatch, field, value):
    _compare(tmp_path, monkeypatch, field, value, invalid=False)


def _compare(tmp_path, monkeypatch, field, value, *, invalid, transcripts=False):
    a, b = [make_wav(tmp_path / (name + '.wav'), i) for i, name in enumerate(('uk', 'en'), 1)]
    dest = tmp_path / 'report'
    monkeypatch.setattr(m, '_workshop_assets', lambda *args: ('source', 'binary', 'decoder'))
    monkeypatch.setattr(m, '_workshop_fingerprint', lambda *args: ('a', 'b'))

    def worker(_worker, _assets, request, exported, **kw):
        for row in json.loads(request.read_bytes()):
            profile = {'quality': {'duration_s': 1.0}, 'sha256': hashlib.sha256(Path(row['audio_path']).read_bytes()).hexdigest()}
            if row['label'] == 'reference':
                if field == 'quality':
                    profile['quality'] = value
                elif field == 'duration_s':
                    profile['quality']['duration_s'] = value
            folder = exported / row['label']
            folder.mkdir(parents=True)
            (folder / 'profile.json').write_text(json.dumps(profile), encoding='utf-8')
        result = dict(schema_version=1, reference='reference/profile.json', candidate='candidate/profile.json',
                      transcript_comparison=None, observed_speed_ratio=1.0, median_pitch_ratio=1.0,
                      reference_pause_median_s=0.1, candidate_pause_median_s=0.1)
        if field in result:
            result[field] = value
        (exported / 'comparison.json').write_text(json.dumps(result), encoding='utf-8')

    monkeypatch.setattr(m, '_run_workshop', worker)
    original = [a.read_bytes(), b.read_bytes()]
    options = {}
    text_files = []
    if transcripts:
        for name, text in (('reference', 'ab c'), ('candidate', 'a bc')):
            path = tmp_path / (name + '.json')
            path.write_text(json.dumps({'text': text}), encoding='utf-8')
            text_files.append((path, path.read_bytes()))
            options[name + '_transcript'] = path
    if invalid:
        with pytest.raises(ValueError):
            m.compare_voiceworkshop_delivery(a, b, tmp_path, dest, ffmpeg='fixture', **options)
        assert not dest.exists()
    else:
        result = m.compare_voiceworkshop_delivery(a, b, tmp_path, dest, ffmpeg='fixture', **options)
        assert result == json.loads((dest / 'comparison.json').read_bytes())
    assert [a.read_bytes(), b.read_bytes()] == original
    assert all(path.read_bytes() == original_bytes for path, original_bytes in text_files)


def _transcript_receipt(rw, cw, we, rc, cc, ce):
    return dict(reference_words=rw, candidate_words=cw, word_edits=we,
                reference_characters=rc, candidate_characters=cc, character_edits=ce)


_IMPOSSIBLE_TRANSCRIPT_RECEIPTS = [
    (3, 2, 1, 2, 2, 1),  # reference has more words than characters
    (2, 3, 1, 2, 2, 1),  # candidate has more words than characters
    (2, 0, 2, 4, 1, 3),  # empty candidate tokens cannot have characters
    (2, 2, 0, 4, 4, 1),  # identical tokens imply identical characters
    (2, 2, 0, 4, 5, 1),  # identical tokens imply equal character counts
    (2, 2, 1, 4, 4, 0),  # one substitution cannot keep concatenated characters
    (2, 3, 1, 4, 4, 0),  # inserting a nonempty token must increase length
    (3, 2, 1, 4, 4, 0),  # deleting a nonempty token must decrease length
    (2, 3, 1, 4, 3, 1),  # insertion cannot decrease character count
    (3, 2, 1, 4, 5, 1),  # deletion cannot increase character count
    (2, 3, 1, 4, 5, 2),  # pure insertion must have exactly the length delta
    (3, 2, 1, 5, 4, 2),  # pure deletion must have exactly the length delta
    (3, 3, 1, 4, 4, 3),  # two unchanged nonempty words leave at most two characters
]


@pytest.mark.parametrize('counts', _IMPOSSIBLE_TRANSCRIPT_RECEIPTS)
def test_inconsistent_word_character_receipt(counts):
    assert not m._valid_transcript_comparison(_transcript_receipt(*counts))


@pytest.mark.parametrize('counts', [
    (2, 2, 0, 4, 4, 0),
    (2, 0, 2, 4, 0, 4),
    (2, 2, 2, 3, 3, 0),  # ab c versus a bc: CER can be zero despite word edits
    (2, 3, 2, 4, 4, 0),
    (1, 2, 2, 1, 5, 5),
    (2, 3, 1, 4, 5, 1),
    (3, 2, 1, 5, 4, 1),
    (2, 2, 1, 4, 4, 3),
    (2, 2, 1, 4, 5, 4),
    (1024, 1024, 1024, 4096, 4096, 4096),
])
def test_consistent_word_character_receipt(counts):
    assert m._valid_transcript_comparison(_transcript_receipt(*counts))


def test_unavailable_transcript_comparison_stays_valid():
    assert m._valid_transcript_comparison(None)


@pytest.mark.parametrize('counts', _IMPOSSIBLE_TRANSCRIPT_RECEIPTS)
def test_inconsistent_transcript_receipt_never_publishes(tmp_path, monkeypatch, counts):
    _compare(tmp_path, monkeypatch, 'transcript_comparison', _transcript_receipt(*counts),
             invalid=True, transcripts=True)


def test_valid_transcript_receipt_publishes(tmp_path, monkeypatch):
    _compare(tmp_path, monkeypatch, 'transcript_comparison', _transcript_receipt(2, 2, 2, 3, 3, 0),
             invalid=False, transcripts=True)
