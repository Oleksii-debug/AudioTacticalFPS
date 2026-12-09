"""VoiceWorkshop interoperability with small, generated PCM fixtures."""
import json
from pathlib import Path
import wave

import pytest

from carr_library.audio.voiceworkshop_review import VoiceWorkshopReview, audit_voiceworkshop_review
from carr_library.__main__ import main


def _row(root, index, *, source_hash, session, frame):
    path = root / f'take-{index}.wav'
    with wave.open(str(path), 'wb') as output:
        output.setparams((1, 2, 8000, 0, 'NONE', 'not compressed'))
        output.writeframes(frame * 8000)
    return {'id': f'take-{index}', 'audio_path': str(path), 'source_sha256': source_hash,
            'speaker': 'Owner', 'session': session, 'text': 'Аудіотест.',
            'speaker_verified': True, 'text_verified': True, 'clean_verified': True}


@pytest.fixture
def reviewed(tmp_path):
    audio_root = tmp_path / 'Аудіо'
    audio_root.mkdir()
    rows = [
        _row(audio_root, 1, source_hash='a' * 64, session='Tuesday', frame=b'\x00\0'),
        _row(audio_root, 2, source_hash='b' * 64, session='Friday', frame=b'\x10\0'),
    ]
    return tmp_path / 'review.json', audio_root, rows


def test_voice_corpus_command_reads_without_creating_library(reviewed, capsys):
    review, root, rows = reviewed
    rows.append({'speaker_verified': False, 'audio_path': '//unreviewed.invalid/voice.wav'})
    review.write_text(json.dumps(rows, ensure_ascii=False), encoding='utf-8')
    before = review.read_bytes()
    unused_library = review.parent / 'Unused library'
    assert main(['--data-dir', str(unused_library), '--audio-voice-corpus', str(review),
                 '--audio-corpus-root', str(root), '--audio-corpus-speaker', 'owner']) == 0
    report = json.loads(capsys.readouterr().out)
    assert report['sessions'] == [{'clips': 1, 'seconds': 1}, {'clips': 1, 'seconds': 1}]
    assert report['reviewed_unique_clips'] == report['total_seconds'] == 2
    assert report['unapproved_rows'] == 1 and not report['training_or_listening_quality_verified']
    assert 'Аудіотест' not in str(report) and 'Tuesday' not in str(report)
    assert review.read_bytes() == before and not unused_library.exists()


@pytest.mark.parametrize(('problem', 'match'), [
    ('speaker', 'different verified speaker'),
    ('source', 'one recording to multiple sessions'),
    ('audio', 'duplicates a WAV file in a different session'),
    ('outside', 'outside the selected directory'),
    ('session', 'two independent recording sessions'),
])
def test_unsafe_or_unqualified_review_is_rejected(reviewed, problem, match):
    review, root, rows = reviewed
    first, second = rows
    if problem == 'speaker':
        second['speaker'] = 'Different'
    elif problem == 'source':
        second['source_sha256'] = first['source_sha256']
    elif problem == 'audio':
        Path(second['audio_path']).write_bytes(Path(first['audio_path']).read_bytes())
    elif problem == 'outside':
        second['audio_path'] = str(review.parent / 'outside.wav')
        Path(second['audio_path']).write_bytes(Path(first['audio_path']).read_bytes())
    else:
        second['session'] = first['session']
    review.write_text(json.dumps(rows), encoding='utf-8')
    with pytest.raises(ValueError, match=match):
        audit_voiceworkshop_review(review, root, 'Owner')


def test_voice_corpus_cancellation_stops_before_reading_private_data(tmp_path):
    missing_review = tmp_path / 'unread.json'
    with pytest.raises(InterruptedError, match='cancelled'):
        audit_voiceworkshop_review(missing_review, tmp_path, 'Owner', cancelled=lambda: True)
    assert not missing_review.exists()


def test_corpus_review_saves_an_editable_copy_and_preserves_unreviewed_originals(reviewed):
    source, root, rows = reviewed
    for row in rows:
        row.update(speaker_verified=False, text_verified=False, clean_verified=False, review_status='pending')
    original = json.dumps(rows, ensure_ascii=False)
    source.write_text(original, encoding='utf-8')
    review = VoiceWorkshopReview(source, root)
    assert review.next_pending() == 0
    with pytest.raises(ValueError, match='verbatim words'):
        review.update(0, speaker='Owner', transcript='', speaker_verified=True,
                      text_verified=True, clean_verified=True)
    for index in range(2):
        review.update(index, speaker='Owner', transcript=f'Перевірено {index}.',
                      speaker_verified=True, text_verified=True, clean_verified=True)
    assert review.dirty and review.next_pending() is None
    with pytest.raises(ValueError, match='unchanged'):
        review.save(source)
    target = review.save(source.with_name('reviewed.json'))
    assert not review.dirty and source.read_text(encoding='utf-8') == original
    qualified = audit_voiceworkshop_review(target, root, 'Owner')
    assert qualified['reviewed_unique_clips'] == 2
    reopened = VoiceWorkshopReview(target, root)
    assert reopened.row(0)['text'] == 'Перевірено 0.'
    assert reopened.audio_path(0) == Path(rows[0]['audio_path'])


def test_corpus_review_checks_and_saves_the_transcript_language(reviewed):
    source, root, rows = reviewed
    source.write_text(json.dumps(rows), encoding='utf-8')
    review = VoiceWorkshopReview(source, root)
    marks = dict(speaker='Owner', transcript='Word for word.', speaker_verified=True,
                 text_verified=True, clean_verified=True)
    with pytest.raises(ValueError, match='transcript language'):
        review.update(0, language_id='English text', **marks)
    assert not review.dirty
    with pytest.raises(ValueError, match='transcript language'):
        review.update(0, language_id='', **marks)
    review.update(0, language_id=' EN-US ', **marks)
    copy = review.save(source.with_name('reviewed.json'))
    assert review.row(0)['language_id'] == 'en-us'
    result = audit_voiceworkshop_review(copy, root, 'Owner')
    assert set(result['languages']) == {'en-us', 'uk'}
    assert 'language_id' not in json.loads(source.read_text(encoding='utf-8'))[0]


def test_corpus_review_excludes_and_keeps_concurrent_output(reviewed):
    source, root, rows = reviewed
    source.write_text(json.dumps(rows), encoding='utf-8')
    review = VoiceWorkshopReview(source, root)
    review.update(0, speaker='Owner', transcript='Kept as a draft.', speaker_verified=True,
                  text_verified=True, clean_verified=True, excluded=True)
    assert review.row(0)['review_status'] == 'excluded'
    assert not review.row(0)['speaker_verified']
    target = review.save(source.with_name('reviewed.json'))
    changed = json.loads(target.read_text(encoding='utf-8'))
    changed[0]['text'] = 'Independently updated.'
    other_bytes = json.dumps(changed).encode('utf-8')
    target.write_bytes(other_bytes)
    review.update(1, speaker='Owner', transcript='New copy.', speaker_verified=True,
                  text_verified=False, clean_verified=True)
    with pytest.raises(ValueError, match='changed on disk'):
        review.save()
    assert target.read_bytes() == other_bytes


def test_corpus_review_reopens_existing_copy_without_overwriting_concurrent_edits(reviewed):
    source, root, rows = reviewed
    original = json.dumps(rows).encode('utf-8')
    source.write_bytes(original)
    initial = VoiceWorkshopReview(source, root)
    target = initial.save(source.with_name('reviewed.json'))
    resumed = VoiceWorkshopReview(target, root, continue_copy=True)
    older_window = VoiceWorkshopReview(target, root, continue_copy=True)
    settings = dict(speaker='Owner', speaker_verified=True, text_verified=True, clean_verified=True)

    resumed.update(0, transcript='Виправлена репліка.', **settings)
    assert resumed.save() == target
    saved = target.read_bytes()
    assert source.read_bytes() == original

    older_window.update(1, transcript='Друга репліка.', **settings)
    with pytest.raises(ValueError, match='changed on disk'):
        older_window.save()
    assert target.read_bytes() == saved
    assert VoiceWorkshopReview(target, root).row(0)['text'] == 'Виправлена репліка.'


def test_review_detects_replacement_of_approved_pcm_and_requires_a_new_decision(reviewed):
    source, root, rows = reviewed
    source.write_text(json.dumps(rows), encoding='utf-8')
    review = VoiceWorkshopReview(source, root)
    marks = dict(speaker='Owner', transcript='Аудіотест.', speaker_verified=True,
                 text_verified=True, clean_verified=True)
    review.update(0, **marks)
    target = review.save(source.with_name('reviewed.json'))
    result = audit_voiceworkshop_review(target, root, 'Owner')
    assert result['approvals_with_audio_fingerprint'] == 1
    assert result['older_approvals_without_audio_fingerprint'] == 1

    wav = Path(rows[0]['audio_path'])
    approved = wav.read_bytes()
    wav.write_bytes(approved[:-1] + bytes([1 ^ approved[-1]]))
    with pytest.raises(ValueError, match='differs from the approved bytes'):
        audit_voiceworkshop_review(target, root, 'Owner')
    with pytest.raises(ValueError, match='Clear an approval'):
        review.update(0, **marks)
    assert not review.dirty

    review.update(0, **(marks | {'clean_verified': False}))
    assert 'approved_audio_sha256' not in review.row(0)
    review.update(0, **marks)
    review.save()
    result = audit_voiceworkshop_review(target, root, 'Owner')
    assert result['approvals_with_audio_fingerprint'] == 1


def _export_row(row):
    return {key: row[key] for key in ('id', 'audio_path', 'text')} | {'language_id': row.get('language_id', 'uk')}


def _export_rows(path, rows):
    path.write_text(''.join(json.dumps(row, ensure_ascii=False) + '\n' for row in rows), encoding='utf-8')


def test_voice_corpus_command_verifies_existing_training_and_held_out_exports(reviewed, capsys):
    review, root, rows = reviewed
    rows[1]['text'] = 'АУ́ДІОТЕСТ!'
    rows.append(_row(root, 3, source_hash='a' * 64, session='Tuesday', frame=b'\x20\0'))
    review.write_text(json.dumps(rows), encoding='utf-8')
    _export_rows(review.parent / 'train.jsonl', [_export_row(rows[0])])
    _export_rows(review.parent / 'dev.jsonl', [_export_row(rows[1])])

    assert main(['--audio-voice-corpus', str(review), '--audio-corpus-root', str(root),
                 '--audio-corpus-speaker', 'Owner', '--audio-corpus-split', str(review.parent)]) == 0
    raw = capsys.readouterr().out
    report = json.loads(raw)['exported_split']
    for name in ('train', 'dev'):
        assert report[name]['clips'] == report[name]['sessions'] == report[name]['seconds'] == 1
        assert len(report[name]['manifest_sha256']) == 64
    assert report['reviewed_unique_wavs_omitted'] == 1
    assert report['pilot']['shared_normalized_prompts'] == 1
    assert report['pilot']['train_shortfall_seconds'] == 1799
    assert report['pilot']['held_out_shortfall_seconds'] == 899
    assert not any(private in raw for private in ('Owner', 'Tuesday', 'take-1', 'Аудіотест'))


def test_voice_corpus_reports_language_coverage_in_each_split(reviewed):
    review, root, rows = reviewed
    rows[0]['language_id'] = 'uk-UA'
    rows[1]['language_id'] = 'en'
    review.write_text(json.dumps(rows), encoding='utf-8')
    _export_rows(review.parent / 'train.jsonl', [_export_row(rows[0])])
    _export_rows(review.parent / 'dev.jsonl', [_export_row(rows[1])])

    result = audit_voiceworkshop_review(review, root, 'Owner', training_dir=review.parent)

    assert result['languages'] == {
        'en': {'clips': 1, 'sessions': 1, 'seconds': 1},
        'uk-ua': {'clips': 1, 'sessions': 1, 'seconds': 1},
    }
    split = result['exported_split']
    assert split['train']['languages']['uk-ua']['clips'] == 1
    assert split['dev']['languages']['en']['clips'] == 1
    assert split['pilot']['languages_without_held_out_audio'] == ['uk-ua']
    assert split['pilot']['held_out_languages_without_training_audio'] == ['en']
    assert split['pilot']['shared_normalized_prompts'] == 0


@pytest.mark.parametrize(('problem', 'message'), [
    ('session', 'appears in both'),
    ('duplicate', 'repeats a clip or WAV'),
    ('text', 'differs from the approved review'),
    ('language', 'differs from the approved review'),
    ('path', 'differs from the approved review'),
    ('excluded', 'not an approved clip'),
    ('contradictory', 'excluded but still has all approval flags'),
    ('empty', 'held-out split|exported dev split is empty'),
    ('duplicate-key', 'JSON Lines row 1 is invalid'),
])
def test_voice_corpus_split_rejects_unreviewed_or_leaking_exports(reviewed, problem, message):
    review, root, rows = reviewed
    rows.append(_row(root, 3, source_hash='a' * 64, session='Tuesday', frame=b'\x20\0'))
    first, second, third = rows
    training, held_out = [_export_row(first)], [_export_row(second)]
    if problem == 'session':
        held_out.append(_export_row(third))
    elif problem == 'duplicate':
        held_out.append(_export_row(first))
    elif problem == 'text':
        held_out[0]['text'] = 'Edited after review.'
    elif problem == 'language':
        held_out[0]['language_id'] = 'en'
    elif problem == 'path':
        held_out[0]['audio_path'] = first['audio_path']
    elif problem == 'excluded':
        third.update(review_status='excluded', speaker_verified=False)
        held_out.append(_export_row(third))
    elif problem == 'contradictory':
        second['review_status'] = 'excluded'
    elif problem == 'empty':
        held_out.clear()

    review.write_text(json.dumps(rows), encoding='utf-8')
    _export_rows(review.parent / 'train.jsonl', training)
    dev = review.parent / 'dev.jsonl'
    _export_rows(dev, held_out)
    if problem == 'duplicate-key':
        raw = dev.read_text(encoding='utf-8')
        dev.write_text('{"id":"unreviewed",' + raw[1:], encoding='utf-8')
    with pytest.raises(ValueError, match=message):
        audit_voiceworkshop_review(review, root, 'Owner', training_dir=review.parent)
