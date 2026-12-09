"""Measured Studio captions, real FFmpeg parsing and completion compatibility."""
from fractions import Fraction
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess

import pytest

from carr_library.audio import production
from carr_library.audio.jobs import RenderCancelled
from carr_library.audio.models import Line, Pause, ProductionPlan, Role, Scene, SAMPLE_RATES
from carr_library.audio.publishing import PublicationService
from tests.audio.test_production import FFMPEG, ToneEngine


def rows(start=0, end=1):
    return [{'role': 'Олена', 'text': 'Точний текст & <v test> [00:40.00]\n\nNOTE --> кінець',
             'start_frame': start, 'end_frame': end}]


def millis(stamp):
    hours, minutes, seconds, fraction = re.split('[:,.]', stamp)
    return ((int(hours) * 60 + int(minutes)) * 60 + int(seconds)) * 1000 + int(fraction)


def srt_records(value):
    records = []
    for block in value.strip().split('\n\n'):
        if not block:
            continue
        lines = block.splitlines()
        assert lines[0].isdigit()
        start, end = lines[1].split(' --> ')
        records.append((millis(start), millis(end), '\n'.join(lines[2:])))
    return records


def parsed_by_ffmpeg(path, format):
    # An independent native demuxer and subtitle encoder, not our serializer.
    assert FFMPEG.is_file(), 'This strict suite requires the selected actual FFmpeg.'
    completed = subprocess.run([str(FFMPEG), '-nostdin', '-v', 'error', '-f', format,
        '-i', str(path), '-map', '0:s:0', '-c:s', 'srt', '-f', 'srt', '-'],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30, check=False)
    assert completed.returncode == 0, completed.stderr.decode('utf-8', 'replace')
    return srt_records(completed.stdout.decode('utf-8').replace('\r\n', '\n'))


@pytest.mark.parametrize('rate', SAMPLE_RATES)
@pytest.mark.parametrize('offset,duration', [(1, 1), (23, 11), (999, 1001)])
def test_positive_webvtt_and_centisecond_lrc_at_long_frame_positions(rate, offset, duration):
    start = rate * 360000 + offset
    end = start + duration
    vtt = ''.join(production._subtitle_chunks(rows(start, end), rate, 'vtt'))
    assert vtt.startswith('WEBVTT\n\n1\n')
    a, b = map(millis, vtt.splitlines()[3].split(' --> '))
    assert b > a
    assert abs(Fraction(a, 1000) - Fraction(start, rate)) < Fraction(1, 1000)
    assert abs(Fraction(b, 1000) - Fraction(end, rate)) < Fraction(1, 1000)
    assert '&amp;' in vtt and '&lt;v test&gt;' in vtt and '--&gt;' in vtt
    lrc = ''.join(production._subtitle_chunks(rows(start, end), rate, 'lrc'))
    match = re.fullmatch(r'\[(\d+):([0-5]\d)\.(\d{2})\](.*)', lrc.splitlines()[1])
    assert match
    actual = int(match[1]) * 60 + int(match[2]) + Fraction(int(match[3]), 100)
    assert 0 <= Fraction(start, rate) - actual < Fraction(1, 100)
    assert '［00:40.00］' in match[4] and '＜v test＞' in match[4]
    assert rows(start, end)[0]['text'].endswith('\n\nNOTE --> кінець')


@pytest.mark.parametrize('format', ['vtt', 'lrc'])
def test_streamed_writer_admits_exact_bytes_before_creation(tmp_path, format):
    target = tmp_path / ('captions.' + format)
    content = rows(1, 17) * 3
    reservations = []
    def reserve(amount):
        assert not target.exists()
        reservations.append(amount)
    production._write_subtitle_new(target, content, 48000, format,
                                  cancelled=lambda: False, reserve=reserve)
    assert reservations == [target.stat().st_size]
    assert target.read_bytes() == ''.join(production._subtitle_chunks(content, 48000, format)).encode('utf-8')
    with pytest.raises(FileExistsError):
        production._write_subtitle_new(target, content, 48000, format,
                                      cancelled=lambda: False, reserve=lambda amount: None)


@pytest.mark.parametrize('format', ['vtt', 'lrc'])
def test_byte_budget_and_reservation_failure_create_no_derivative(tmp_path, monkeypatch, format):
    target = tmp_path / ('captions.' + format)
    monkeypatch.setattr(production, 'MAX_SUBTITLE_BYTES', 40)
    with pytest.raises(ValueError, match='byte allowance'):
        production._write_subtitle_new(target, rows(), 8000, format,
            cancelled=lambda: False, reserve=lambda amount: pytest.fail('oversize was admitted'))
    assert not target.exists()
    monkeypatch.setattr(production, 'MAX_SUBTITLE_BYTES', 128 * 1024**2)
    def refuse(amount):
        raise OSError('fixture full disk')
    with pytest.raises(OSError, match='full disk'):
        production._write_subtitle_new(target, rows(), 8000, format,
                                      cancelled=lambda: False, reserve=refuse)
    assert not target.exists()


@pytest.mark.parametrize('format', ['vtt', 'lrc'])
def test_cancel_before_and_during_write_retains_no_completed_claim(tmp_path, format):
    target = tmp_path / ('captions.' + format)
    with pytest.raises(RenderCancelled):
        production._write_subtitle_new(target, rows(), 8000, format,
                                      cancelled=lambda: True, reserve=lambda amount: None)
    assert not target.exists()
    def stopped():
        return target.exists()
    with pytest.raises(RenderCancelled):
        production._write_subtitle_new(target, rows(), 8000, format,
                                      cancelled=stopped, reserve=lambda amount: None)
    assert target.read_bytes() == b''


def test_same_size_source_mutation_after_admission_is_refused(tmp_path):
    content = rows()
    def mutate(amount):
        content[0]['text'] = content[0]['text'].replace('NOTE', 'FAKE')
    with pytest.raises(RuntimeError, match='changed'):
        production._write_subtitle_new(tmp_path / 'captions.vtt', content, 8000, 'vtt',
                                      cancelled=lambda: False, reserve=mutate)


def test_empty_caption_files_and_invalid_intervals(tmp_path):
    for format, expected in [('vtt', b'WEBVTT\n\n'),
                             ('lrc', b'[re:Resonance measured line starts]\n')]:
        target = tmp_path / ('silent.' + format)
        production._write_subtitle_new(target, [], 8000, format,
                                      cancelled=lambda: False, reserve=lambda amount: None)
        assert target.read_bytes() == expected
        for invalid in [rows(0, 0), rows(-1, 1), rows(1, 2) + rows(0, 1)]:
            with pytest.raises(ValueError):
                list(production._subtitle_chunks(invalid, 8000, format))


@pytest.fixture(scope='module')
def completed(tmp_path_factory):
    root = tmp_path_factory.mktemp('actual-caption-production')
    source = 'Незмінний авторський оригінал.\r\nChapter two.'
    plan = ProductionPlan('Measured captions', source,
        (Role('Олена', voice='fixture:first'), Role('Guest', voice='fixture:second')),
        (Scene('first', 'Перша глава', (Line('first-line', 'Олена', rows()[0]['text']), Pause('gap', .1))),
         Scene('second', 'Second chapter', (Line('second-line', 'Guest', 'A different second line.'),))),
        sample_rate=8000)
    engine = ToneEngine()
    result = production.render_project(plan, root, engine=engine, ffmpeg=FFMPEG)
    assert len(engine.calls) == 2
    return root, plan, result


@pytest.fixture
def copied(completed, tmp_path):
    original, plan, result = completed
    root = tmp_path / 'поточна студія'
    shutil.copytree(original, root)
    folder = root / 'renders' / result['run_key']
    receipt = json.loads((folder / 'complete.json').read_bytes())
    return root, plan, folder, receipt


def test_actual_export_independent_parsers_and_source_identity(completed):
    root, plan, result = completed
    directory = Path(result['output']).parent
    timeline = json.loads((directory / 'timeline.json').read_bytes())
    assert result['subtitle_formats_revision'] == 1
    assert set(result['subtitle_files']) == {'srt', 'vtt', 'lrc'}
    original_plan = production.load_plan(root / ('plan-' + result['run_key'] + '.json'))
    assert original_plan.to_dict() == plan.to_dict()
    assert original_plan.original_script == plan.original_script
    assert timeline['source_sha256'] == plan.source_sha256
    assert timeline['lines'][0]['text'] == rows()[0]['text']
    assert (directory / 'subtitles.srt').read_text('utf-8') == production._srt_document(timeline['lines'], plan.sample_rate)
    vtt = parsed_by_ffmpeg(directory / 'subtitles.vtt', 'webvtt')
    lrc = parsed_by_ffmpeg(directory / 'subtitles.lrc', 'lrc')
    assert len(vtt) == len(lrc) == len(timeline['lines']) == 2
    for actual, lyric, expected in zip(vtt, lrc, timeline['lines']):
        start, end, payload = actual
        assert end > start
        assert abs(Fraction(start, 1000) - Fraction(expected['start_frame'], plan.sample_rate)) < Fraction(1, 1000)
        assert abs(Fraction(end, 1000) - Fraction(expected['end_frame'], plan.sample_rate)) < Fraction(1, 1000)
        assert 0 <= Fraction(expected['start_frame'], plan.sample_rate) - Fraction(lyric[0], 1000) < Fraction(1, 100)
        assert expected['role'] in payload and expected['role'] in lyric[2]
    assert '[00:40.00]' in vtt[0][2] and '<v test>' in vtt[0][2]
    assert '［00:40.00］' in lrc[0][2]
    records = {row['name']: row for row in result['files']}
    for name in ('subtitles.srt', 'subtitles.vtt', 'subtitles.lrc'):
        raw = (directory / name).read_bytes()
        assert records[name]['size'] == len(raw)
        assert records[name]['sha256'] == hashlib.sha256(raw).hexdigest()


@pytest.mark.parametrize('name', ['subtitles.vtt', 'subtitles.lrc'])
@pytest.mark.parametrize('damage', ['missing', 'changed', 'removed-from-inventory'])
def test_versioned_completion_requires_new_artifact_bytes(copied, name, damage):
    root, plan, folder, receipt = copied
    if damage == 'changed':
        (folder / name).write_bytes(b'changed retained captions')
    else:
        (folder / name).unlink()
        if damage == 'removed-from-inventory':
            receipt['files'] = [row for row in receipt['files'] if row['name'] != name]
            (folder / 'complete.json').write_text(json.dumps(receipt), encoding='utf-8')
    assert production._verified_output(folder, receipt['run_key'], lambda: False, plan=plan) is None
    service = PublicationService(root, private_root=root)
    with pytest.raises((OSError, ValueError)):
        service._source(receipt['run_key'], lambda: None, lambda message: None)


@pytest.mark.parametrize('revision', [True, 0, 2, '1', None])
def test_invalid_subtitle_revision_is_not_legacy(copied, revision):
    root, plan, folder, receipt = copied
    receipt['subtitle_formats_revision'] = revision
    (folder / 'complete.json').write_text(json.dumps(receipt), encoding='utf-8')
    assert production._verified_output(folder, receipt['run_key'], lambda: False, plan=plan) is None


def test_historical_srt_receipt_and_typed_plan_remain_readable(copied):
    root, plan, folder, receipt = copied
    # A fixture of the genuine pre-extension receipt shape: only SRT was required.
    # This is compatibility coverage, not a claim that this fixture is a past CI run.
    receipt.pop('subtitle_formats_revision')
    receipt['files'] = [row for row in receipt['files'] if row['name'] not in ('subtitles.vtt', 'subtitles.lrc')]
    for name in ('subtitles.vtt', 'subtitles.lrc'):
        (folder / name).unlink()
    (folder / 'complete.json').write_text(json.dumps(receipt), encoding='utf-8')
    assert production._verified_output(folder, receipt['run_key'], lambda: False, plan=plan) == receipt
    assert set(production._public_result(receipt, folder)['subtitle_files']) == {'srt'}
    read_plan, _, paths, _, _ = PublicationService(root, private_root=root)._source(
        receipt['run_key'], lambda: None, lambda message: None)
    assert read_plan.to_dict() == plan.to_dict()
    assert 'subtitles.srt' in paths


def test_current_export_identity_cannot_reuse_a_downgraded_receipt(copied):
    root, plan, folder, receipt = copied
    receipt.pop('subtitle_formats_revision')
    (folder / 'complete.json').write_text(json.dumps(receipt), encoding='utf-8')
    retained = {path.name: path.read_bytes() for path in folder.iterdir()}
    engine = ToneEngine()
    result = production.render_project(plan, root, engine=engine, ffmpeg=FFMPEG)
    assert engine.calls == [] and result['subtitle_formats_revision'] == 1
    assert set(result['subtitle_files']) == {'srt', 'vtt', 'lrc'}
    quarantine = list((root / 'quarantine').iterdir())
    assert len(quarantine) == 1
    assert {path.name: path.read_bytes() for path in quarantine[0].iterdir()} == retained


def test_stopped_caption_export_resumes_without_another_synthesis(tmp_path, monkeypatch):
    root = tmp_path / 'interrupted'
    root.mkdir()
    plan = production.parse_script('[output sample_rate=8000 stems=false]\nFirst.\nSecond.')
    engine = ToneEngine()
    real = production._write_subtitle_new
    def stop_after_vtt(path, *args, **kwargs):
        if Path(path).suffix == '.lrc':
            raise RenderCancelled('fixture Stop after completed WebVTT stage')
        return real(path, *args, **kwargs)
    monkeypatch.setattr(production, '_write_subtitle_new', stop_after_vtt)
    with pytest.raises(RenderCancelled):
        production.render_project(plan, root, engine=engine, ffmpeg=FFMPEG)
    assert len(engine.calls) == 2
    assert not list((root / 'renders').glob('*/complete.json'))
    monkeypatch.setattr(production, '_write_subtitle_new', real)
    result = production.render_project(plan, root, engine=engine, ffmpeg=FFMPEG)
    assert len(engine.calls) == 2
    before = {row['name']: row['sha256'] for row in result['files']}
    again = production.render_project(plan, root, engine=engine, ffmpeg=FFMPEG)
    assert len(engine.calls) == 2 and again['output'] == result['output']
    assert {row['name']: row['sha256'] for row in again['files']} == before
