"""Real PCM review boundaries; no VoiceWorkshop installation or private audio."""
import json
import wave
from hashlib import sha256
from pathlib import Path

import pytest
from carr_library.audio.voiceworkshop_review import VoiceWorkshopReview, audit_voiceworkshop_review


MARKS = dict(speaker='Owner', transcript='Synthetic reference.', speaker_verified=True,
             text_verified=True, clean_verified=True)


def _wav(path, *, channels=1, width=2, rate=8000, frames=None, sample=1):
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((channels, width, rate, 0, 'NONE', 'not compressed'))
        stream.writeframes(bytes([sample]) * (channels * width * (rate if frames is None else frames)))


def _row(path, n):
    return dict(id=str(n), audio_path=str(path), speaker='Owner', text='Synthetic reference.',
                session=f'session-{n}', source_sha256=str(n) * 64, speaker_verified=True,
                text_verified=True, clean_verified=True)


def _review(tmp_path, first):
    second = tmp_path / 'second.wav'
    _wav(second, sample=2)
    rows = [_row(first, 1), _row(second, 2)]
    manifest = tmp_path / 'review.json'
    manifest.write_text(json.dumps(rows), encoding='utf-8')
    return manifest


@pytest.mark.parametrize('channels,width,missing', [(1, 1, 1), (1, 2, 1), (1, 2, 2),
    (2, 2, 3), (2, 3, 5), (2, 4, 8), (1, 4, 44)])
def test_audit_rejects_missing_declared_pcm(tmp_path, channels, width, missing):
    first = tmp_path / 'first.wav'
    _wav(first, channels=channels, width=width)
    first.write_bytes(first.read_bytes()[:-missing])
    manifest = _review(tmp_path, first)
    with pytest.raises(ValueError, match='incomplete'):
        audit_voiceworkshop_review(manifest, tmp_path, 'Owner')


@pytest.mark.parametrize('kind', ['truncated', 'not-wav', 'short', 'long', 'channels', 'rate'])
def test_invalid_audio_cannot_be_approved(tmp_path, kind):
    first = tmp_path / 'first.wav'
    if kind == 'not-wav':
        first.write_bytes(b'Not PCM')
    elif kind == 'short':
        _wav(first, frames=7999)
    elif kind == 'long':
        _wav(first, frames=240001)
    elif kind == 'channels':
        _wav(first, channels=3)
    elif kind == 'rate':
        _wav(first, rate=7999)
    else:
        _wav(first)
        first.write_bytes(first.read_bytes()[:-1])
    manifest = _review(tmp_path, first)
    review = VoiceWorkshopReview(manifest, tmp_path)
    before = review.row(0)
    with pytest.raises(ValueError):
        review.update(0, **MARKS)
    assert review.row(0) == before
    assert not review.dirty


@pytest.mark.parametrize('channels,width,rate,seconds', [(1,1,8000,1), (1,2,24000,1),
    (2,3,44100,1), (2,4,48000,1), (1,2,8000,30), (2,4,192000,1)])
def test_valid_audio_remains_approvable(tmp_path, channels, width, rate, seconds):
    first = tmp_path / 'first.wav'
    _wav(first, channels=channels, width=width, rate=rate, frames=rate * seconds)
    manifest = _review(tmp_path, first)
    review = VoiceWorkshopReview(manifest, tmp_path)
    before = first.read_bytes()
    review.update(0, **MARKS)
    assert review.row(0)['approved_audio_sha256'] == sha256(before).hexdigest()
    result = audit_voiceworkshop_review(manifest, tmp_path, 'Owner')
    assert result['total_seconds'] == seconds + 1
    assert first.read_bytes() == before
    assert result['training_or_listening_quality_verified'] is False


def test_excluded_invalid_file_can_still_be_saved_as_excluded(tmp_path):
    first = tmp_path / 'first.wav'
    first.write_bytes(b'Not PCM')
    review = VoiceWorkshopReview(_review(tmp_path, first), tmp_path)
    review.update(0, **MARKS, excluded=True)
    assert review.row(0)['review_status'] == 'excluded'
    assert 'approved_audio_sha256' not in review.row(0)


def test_existing_approval_still_detects_same_size_audio_change(tmp_path):
    first = tmp_path / 'first.wav'
    _wav(first)
    review = VoiceWorkshopReview(_review(tmp_path, first), tmp_path)
    review.update(0, **MARKS)
    before = review.row(0)
    _wav(first, sample=3)
    with pytest.raises(ValueError, match='Clear an approval'):
        review.update(0, **MARKS)
    assert review.row(0) == before
