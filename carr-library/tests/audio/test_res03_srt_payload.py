import json
import shutil
import subprocess
from types import SimpleNamespace

import pytest
from carr_library.audio.jobs import RenderCancelled
from carr_library.audio.models import Line
from carr_library.audio.production import _srt_document, _srt_payload, _subtitle_run_revision


@pytest.mark.parametrize('separator', ['\n', '\r\n', '\r', '\u0085', '\u2028', '\u2029'])
def test_literal_timecode_is_payload_not_extra_cue(separator, tmp_path):
    raw = separator.join(['Початок', '', '9', '00:01:00,000 --> 00:01:01,000', 'Кінець'])
    rows = [dict(role='Оповідач', text=raw, start_frame=0, end_frame=16000),
            dict(role='Narrator', text='Next.', start_frame=16000, end_frame=32000)]
    original = json.dumps(rows, ensure_ascii=False)
    srt = _srt_document(rows, 8000)
    assert 'Оповідач: Початок  9 00:01:00,000 --> 00:01:01,000 Кінець' in srt
    assert len(srt.splitlines()) == 7
    assert json.dumps(rows, ensure_ascii=False) == original
    probe = shutil.which('ffprobe')
    if probe is None:
        pytest.skip('Native ffprobe is not installed')
    path = tmp_path / 'субтитри.srt'
    path.write_text(srt, encoding='utf-8', newline='\n')
    result = subprocess.run([probe, '-v', 'error', '-show_packets', '-of', 'json', str(path)],
                            capture_output=True, text=True, check=True, timeout=15)
    packets = json.loads(result.stdout)['packets']
    assert [(p['pts'], p['duration']) for p in packets] == [(0, 2000), (2000, 2000)]


@pytest.mark.parametrize('role,text,expected', [
    ('Narrator', 'Question?', 'Narrator: Question?'),
    ('Актор', 'Так!', 'Актор: Так!'),
    ('Actor', 'dry answer', 'Actor: dry answer'),
    ('Actor', '  spaced\ttext  ', 'Actor:   spaced\ttext  '),
    ('Narrator', '', 'Narrator: '),
    ('Narrator', 'line\n', 'Narrator: line'),
    ('A\u2028B', 'words', 'A B: words'),
])
def test_payload(role, text, expected):
    assert _srt_payload(role, text) == expected


def plan_for(value):
    line = Line('one', 'Narrator', value, literal=True, source_start=0, source_end=len(value))
    return SimpleNamespace(scenes=(SimpleNamespace(events=(line,)),))


@pytest.mark.parametrize('value,revision', [('ordinary', None), ('a\nb', 1), ('a\r\nb', 1), ('a\u2028b', 1), ('a\n', 1)])
def test_only_affected_export_identity_changes(value, revision):
    assert _subtitle_run_revision(plan_for(value)) == revision


@pytest.mark.parametrize('stage', ['empty', 'between', 'final'])
def test_subtitle_serialization_cancellation(stage):
    row = dict(role='A', text='x', start_frame=0, end_frame=8000)
    rows = [] if stage == 'empty' else [row, row]
    threshold = {'empty': 1, 'between': 2, 'final': 3}[stage]
    count = 0
    def cancelled():
        nonlocal count
        count += 1
        return count >= threshold
    with pytest.raises(RenderCancelled):
        _srt_document(rows, 8000, cancelled=cancelled)


def test_revision_scan_cancelled():
    with pytest.raises(RenderCancelled):
        _subtitle_run_revision(plan_for('ordinary'), cancelled=lambda: True)
