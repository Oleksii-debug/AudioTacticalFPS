"""Portable chapter CUE sheets for the current measured PCM/WAVE production.

CUE indices use 75 frames per second. They are editor navigation markers, not
sample-exact edit decisions; the original project/timeline retain exact text,
scene identity and measured times. No audio or paths are read by this serializer.
"""
import re
import unicodedata

from .publishing import _segments

INTERCHANGE_REVISION = 1
_LRC_TIMESTAMP = re.compile(r'(?:\[[0-9]+:[0-9]{2}(?:\.[0-9]{1,3})?\]|<[0-9]+:[0-9]{2}(?:\.[0-9]{1,3})?>)')

_MAX_CHAPTERS = 10000
_MAX_INDEX = 2 ** 31 - 1
_NOTICE = ('CUE chapter markers are rounded down to 1/75 second. '
           'Use timeline.json for measured timing and exact source scene IDs. '
           'Import master.wav and optional stems at time zero; stems share that origin. '
           'A CUE sheet is not a lossless editor session or a proprietary project format. '
           'Editor-specific import behavior requires a separate check.')


def _check(cancelled):
    if cancelled():
        raise InterruptedError('Chapter interchange cancelled.')


def _label(value, fallback):
    if (not isinstance(value, str) or not value
            or any(character in '"\\' or unicodedata.category(character).startswith('C')
                   for character in value)):
        return fallback, False
    if len(value.encode('utf-8')) > 240:
        return fallback, False
    return value, True


def _stamp(index):
    minutes, remainder = divmod(index, 75 * 60)
    seconds, frames = divmod(remainder, 75)
    return f'{minutes:02d}:{seconds:02d}:{frames:02d}'


def chapter_cues(project, timeline, *, cancelled=lambda: False):
    """Return bounded CUE byte artifacts and their explicit interchange report.

    Unrepresentable adjacent chapter positions are reported without pretending
    that two distinct chapters became one. Invalid source/timeline identity is
    an error. The caller retains its existing transactional artifact publisher.
    """
    _check(cancelled)
    if len(project.scenes) > _MAX_CHAPTERS:
        return (), {'schema': 1, 'format': 'CUE/PCM WAVE', 'status': 'unavailable',
                    'reason': 'CUE export supports up to 10000 chapters per production.',
                    'notice': _NOTICE, 'files': [], 'editor_import': 'NOT_RUN'}
    _segments(project, timeline, lambda: _check(cancelled))
    rows = timeline['chapters']
    indices = []
    for row in rows:
        _check(cancelled)
        # The current timeline stores exact integer sample-frame boundaries.
        index = row['start_frame'] * 75 // project.sample_rate
        if index > _MAX_INDEX or (indices and index <= indices[-1]):
            return (), {'schema': 1, 'format': 'CUE/PCM WAVE', 'status': 'unavailable',
                        'reason': 'Distinct chapter starts cannot be represented by ordered 75 Hz CUE indices.',
                        'notice': _NOTICE, 'files': [], 'editor_import': 'NOT_RUN'}
        indices.append(index)
    title, title_exact = _label(project.title, 'Resonance production')
    artifacts, sheets = [], []
    for offset in range(0, len(rows), 99):
        _check(cancelled)
        name = f'chapters-{offset // 99 + 1:04d}.cue'
        lines = ['REM Generated from measured Resonance chapter timing',
                 'REM Exact scene identity and original titles are retained in timeline.json',
                 f'TITLE "{title}"', 'FILE "master.wav" WAVE']
        bindings = []
        for number, row in enumerate(rows[offset:offset + 99], 1):
            _check(cancelled)
            ordinal = offset + number
            chapter_title, title_preserved = _label(row['title'], f'Chapter {ordinal:06d}')
            index = indices[ordinal - 1]
            lines.extend([f'  TRACK {number:02d} AUDIO',
                          f'    TITLE "{chapter_title}"',
                          f'    INDEX 01 {_stamp(index)}'])
            bindings.append({'track': number, 'chapter': ordinal, 'scene': row['id'],
                             'index_75hz': index, 'original_title_preserved': title_preserved})
        payload = ('\r\n'.join(lines) + '\r\n').encode('utf-8')
        if len(payload) > 64 * 1024:
            raise ValueError('The chapter CUE sheet exceeded its serialized budget.')
        artifacts.append((name, payload))
        sheets.append({'file': name, 'tracks': bindings})
    _check(cancelled)
    return tuple(artifacts), {'schema': 1, 'format': 'CUE/PCM WAVE', 'status': 'ready',
        'encoding': 'UTF-8', 'audio_file': 'master.wav', 'timebase': 75,
        'rounding': 'floor', 'maximum_marker_shift_seconds_exclusive': 1 / 75,
        'project_title_preserved': title_exact, 'notice': _NOTICE,
        'files': sheets, 'editor_import': 'NOT_RUN'}


def _lrc_stamp(frame, sample_rate):
    centiseconds = frame * 100 // sample_rate
    minutes, remainder = divmod(centiseconds, 6000)
    seconds, fraction = divmod(remainder, 100)
    return f'[{minutes:02d}:{seconds:02d}.{fraction:02d}]'


def measured_lrc(project, timeline, *, cancelled=lambda: False):
    """Serialize measured line starts; no word alignment or lyric inference.

    Source line breaks cannot become new LRC records. They become spaces only
    in this explicit derivative, with exact source text kept in timeline.json.
    """
    _check(cancelled)
    _segments(project, timeline, lambda: _check(cancelled))
    rows = timeline['lines']
    notice = ('LRC marks measured spoken-line starts, rounded down to centiseconds. '
              'It is not word alignment. CR/LF/TAB/formfeed become spaces in this '
              'derivative; exact original line text and frame bounds remain in timeline.json. '
              'Original standard or enhanced LRC timestamp tokens are refused. '
              'External player/editor import requires its own qualification.')
    unavailable = {'schema': 1, 'format': 'LRC/measured line starts', 'status': 'unavailable',
                   'notice': notice, 'file': None, 'player_import': 'NOT_RUN'}
    if not rows:
        return (), dict(unavailable, reason='This measured production has no spoken lines.')
    if len(rows) > 100000:
        return (), dict(unavailable, reason='The measured line inventory exceeds 100000 records.')
    output, preserved, prior, total = [], 0, -1, 0
    for row in rows:
        _check(cancelled)
        start = row['start_frame']
        if start < prior:
            raise ValueError('Measured spoken lines must remain in chronological order.')
        prior = start
        original = row['text']
        if _LRC_TIMESTAMP.search(original) is not None:
            return (), dict(unavailable, reason='An original line contains timestamp tokens that an LRC reader could interpret as timing.')
        value = ''.join(' ' if char in '\r\n\t\f' else char for char in original)
        if any(unicodedata.category(char).startswith('C') for char in value):
            return (), dict(unavailable, reason='An original line has controls unsupported by this LRC subset.')
        encoded = (_lrc_stamp(start, project.sample_rate) + value + '\r\n').encode('utf-8')
        total += len(encoded)
        if total > 16 * 1024**2:
            return (), dict(unavailable, reason='The measured LRC exceeds its 16 MiB serialized allowance.')
        output.append(encoded)
        preserved += value == original
    _check(cancelled)
    payload = b''.join(output)
    return (('subtitles.lrc', payload),), {
        'schema': 1, 'format': 'LRC/measured line starts', 'status': 'ready',
        'encoding': 'UTF-8', 'file': 'subtitles.lrc', 'line_count': len(rows),
        'original_text_preserved_lines': preserved, 'normalized_line_breaks': len(rows) - preserved,
        'timebase': 100, 'rounding': 'floor',
        'maximum_marker_shift_seconds_exclusive': .01,
        'notice': notice, 'player_import': 'NOT_RUN'}
