"""Identical audio must not receive conflicting supervised training labels."""
import json
from hashlib import sha256
import shutil
import wave

import pytest
from carr_library.audio import voiceworkshop_review as workshop


def _clip(path, sample):
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((1, 2, 8000, 0, 'NONE', 'not compressed'))
        stream.writeframes(sample.to_bytes(2, 'little', signed=True) * 8000)


def _manifest(tmp_path, *, copy_audio=True):
    first, duplicate, other = (tmp_path / name for name in ('перший.wav', 'duplicate.wav', 'other.wav'))
    _clip(first, 200)
    if copy_audio:
        shutil.copyfile(first, duplicate)
    else:
        duplicate = first
    _clip(other, 300)
    rows = []
    for i, path in enumerate((first, duplicate, other)):
        rows.append(dict(id=f'clip-{i}', audio_path=str(path), speaker='Synthetic',
                         text='Український текст.', language_id='uk',
                         session='recording-A' if i < 2 else 'recording-B',
                         source_sha256='a'*64 if i < 2 else 'b'*64,
                         speaker_verified=True, clean_verified=True, text_verified=True,
                         approved_audio_sha256=sha256(path.read_bytes()).hexdigest()))
    return tmp_path / 'review.json', rows


def _save(manifest, rows):
    manifest.write_text(json.dumps(rows, ensure_ascii=False), encoding='utf-8')


@pytest.mark.parametrize('field,value', [
    ('text', 'Інший текст.'), ('text', 'Український текст!'),
    ('text', 'Український текст. '), ('language_id', 'en'),
    ('language_id', 'uk-UA'), ('language_id', 'UK'),
])
@pytest.mark.parametrize('reverse', [False, True])
def test_conflicting_approved_duplicate_labels(tmp_path, field, value, reverse):
    manifest, rows = _manifest(tmp_path)
    rows[1][field] = value
    if reverse:
        rows[:2] = rows[1::-1]
    _save(manifest, rows)
    before = manifest.read_bytes()
    with pytest.raises(ValueError, match='conflicting approved labels'):
        workshop.audit_voiceworkshop_review(manifest, tmp_path, 'Synthetic')
    assert manifest.read_bytes() == before


@pytest.mark.parametrize('copy_audio', [False, True])
@pytest.mark.parametrize('legacy', [False, True])
def test_identical_duplicate_is_still_counted_once(tmp_path, copy_audio, legacy):
    manifest, rows = _manifest(tmp_path, copy_audio=copy_audio)
    if legacy:
        del rows[1]['language_id']  # existing effective default is uk
    _save(manifest, rows)
    audit = workshop.audit_voiceworkshop_review(manifest, tmp_path, 'Synthetic')
    assert audit['reviewed_unique_clips'] == 2
    assert audit['duplicates_within_sessions'] == 1
    assert audit['total_seconds'] == 2
    assert audit['approvals_with_audio_fingerprint'] == 3
    assert audit['languages']['uk']['clips'] == 2
    assert not audit['training_or_listening_quality_verified']


def test_unapproved_duplicate_does_not_override_approved_label(tmp_path):
    manifest, rows = _manifest(tmp_path)
    rows[1].update(text='Not yet reviewed', text_verified=False)
    _save(manifest, rows)
    audit = workshop.audit_voiceworkshop_review(manifest, tmp_path, 'Synthetic')
    assert audit['reviewed_unique_clips'] == 2
    assert audit['unapproved_rows'] == 1
    assert audit['duplicates_within_sessions'] == 0


def test_duplicate_across_sessions_is_still_rejected(tmp_path):
    manifest, rows = _manifest(tmp_path)
    rows[1].update(session='recording-C', source_sha256='c'*64)
    _save(manifest, rows)
    with pytest.raises(ValueError, match='different session'):
        workshop.audit_voiceworkshop_review(manifest, tmp_path, 'Synthetic')


def test_conflicting_duplicates_stop_before_export_worker(tmp_path, monkeypatch):
    manifest, rows = _manifest(tmp_path)
    rows[1]['text'] = 'Contradictory approved text'
    _save(manifest, rows)
    destination = tmp_path / 'export'
    def forbidden(*args, **kwargs):
        pytest.fail('A conflicting review reached runtime asset discovery')
    monkeypatch.setattr(workshop, '_workshop_assets', forbidden)
    with pytest.raises(ValueError, match='conflicting approved labels'):
        workshop.export_voiceworkshop_corpus(manifest, tmp_path, 'Synthetic', tmp_path,
                                               destination, ffmpeg=None)
    assert not destination.exists()


@pytest.mark.parametrize('conflict', [False, True])
def test_exported_split_cannot_hide_ambiguous_label(tmp_path, conflict):
    manifest, rows = _manifest(tmp_path)
    if conflict:
        rows[1]['language_id'] = 'en'
    _save(manifest, rows)
    exported = tmp_path / 'split'
    exported.mkdir()
    for name, row in [('train', rows[0]), ('dev', rows[2])]:
        payload = {key: row[key] for key in ('id', 'audio_path', 'text', 'language_id')}
        (exported / (name + '.jsonl')).write_text(json.dumps(payload) + '\n', encoding='utf-8')
    if conflict:
        with pytest.raises(ValueError, match='conflicting approved labels'):
            workshop.audit_voiceworkshop_review(manifest, tmp_path, 'Synthetic', training_dir=exported)
    else:
        result = workshop.audit_voiceworkshop_review(manifest, tmp_path, 'Synthetic', training_dir=exported)
        assert result['exported_split']['reviewed_unique_wavs_omitted'] == 0
