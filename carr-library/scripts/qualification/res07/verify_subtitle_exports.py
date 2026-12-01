"""Independent qualification of plain, per-input Whisper TXT/SRT/VTT/JSON.

This deliberately does not render subtitles or admit arbitrary styled WebVTT.
Compare the saved bytes to a reviewed JSON export; no inference is executed.
"""
import argparse
import json
from pathlib import Path
import re

from score_observation import MAX_ANNOTATION, MAX_MEDIA, check, read_bound
from supplied_json_observation import _ms, _read_json
from verify_pcm_observation import verify_pcm_observation

FORMATS = ('txt', 'srt', 'vtt', 'json')


def _plain(value):
    if not isinstance(value, str):
        raise ValueError('Expected plain transcript text.')
    if any(ord(c) < 32 and c not in '\t\r\n' for c in value) or '\x7f' in value:
        raise ValueError('Unexpected control in transcript text.')
    return ' '.join(value.split())


def _timestamp(value, format):
    separator = ',' if format == 'srt' else r'\.'
    match = re.fullmatch(r'([0-9]{2,3}):([0-5][0-9]):([0-5][0-9])' + separator + r'([0-9]{3})', value)
    if match is None and format == 'vtt':
        match = re.fullmatch(r'([0-5][0-9]):([0-5][0-9])\.([0-9]{3})', value)
        if match is not None:
            minutes, seconds, ms = map(int, match.groups())
            return (minutes * 60 + seconds) * 1000 + ms
    if match is None:
        raise ValueError('Invalid subtitle timestamp.')
    hours, minutes, seconds, ms = map(int, match.groups())
    return ((hours * 60 + minutes) * 60 + seconds) * 1000 + ms


def parse_plain_subtitles(raw, format, *, cancelled=lambda: False):
    if format not in ('srt', 'vtt'):
        raise ValueError('Choose SRT or VTT.')
    check(cancelled)
    text = raw.decode('utf-8-sig').replace('\r\n', '\n').replace('\r', '\n')
    if format == 'vtt':
        lines = text.split('\n')
        if len(lines) < 2 or lines[0] != 'WEBVTT' or lines[1].strip():
            raise ValueError('Expected plain WEBVTT header and separator.')
        text = '\n'.join(lines[2:])
    blocks = re.split(r'\n[ \t]*\n+', text.strip('\n')) if text.strip() else []
    rows = []
    for number, block in enumerate(blocks, 1):
        check(cancelled)
        lines = block.split('\n')
        if format == 'srt' or (lines and '-->' not in lines[0]):
            if not lines or lines.pop(0) != str(number):
                raise ValueError('Expected consecutive numeric cue identifiers.')
        if len(lines) < 2 or lines[0].count(' --> ') != 1:
            raise ValueError('Expected a timing line and cue text.')
        start, end = (_timestamp(t, format) for t in lines[0].split(' --> '))
        payload = _plain('\n'.join(lines[1:]))
        if not payload or '<' in payload or '>' in payload or '&' in payload:
            raise ValueError('Expected nonempty plain subtitle text, not markup/entities.')
        if not 0 <= start < end or (rows and start < rows[-1][0]):
            raise ValueError('Invalid or nonmonotone cue timing.')
        rows.append((start, end, payload))
        if len(rows) > 100000:
            raise ValueError('Too many subtitle cues.')
    check(cancelled)
    return rows


def verify_exports(media, files, expected_hashes, *, cancelled=lambda: False):
    """All four files are required; independently pinned hashes are mandatory.

    Compare at millisecond precision with a one-ms rounding tolerance. Only
    whitespace is normalized; punctuation, case, and diacritics remain exact.
    No styled captions, grouped TXT, or video timeline are certified here.
    """
    if set(files) != set(FORMATS) or set(expected_hashes) != {*FORMATS, 'media'}:
        raise ValueError('Require all four per-input exports and five independent digests.')
    if any(type(x) is not str or re.fullmatch('[0-9a-f]{64}', x) is None for x in expected_hashes.values()):
        raise ValueError('Invalid expected SHA-256.')
    hashes = dict(expected_hashes)
    observed, meta = _read_json(files['json'], cancelled)
    if observed != hashes['json'] or not isinstance(meta, dict):
        raise ValueError('JSON export identity or structure mismatch.')
    duration = _ms(meta.get('duration'))
    verified = verify_pcm_observation(media, hashes['media'], duration, cancelled=cancelled)
    segments = meta.get('segments')
    if type(segments) is not list or len(segments) > 100000:
        raise ValueError('Expected bounded JSON segments.')
    expected = []
    for row in segments:
        check(cancelled)
        if not isinstance(row, dict):
            raise ValueError('Invalid JSON segment.')
        start, end = _ms(row.get('start')), _ms(row.get('end'))
        payload = _plain(row.get('text'))
        if not 0 <= row['start'] < row['end'] <= meta['duration'] or not start < end <= duration or (expected and start < expected[-1][0]) or not payload:
            raise ValueError('Invalid JSON cue timing or text.')
        expected.append((start, end, payload))
    if _plain(meta.get('text')) != ' '.join(row[2] for row in expected):
        raise ValueError('JSON transcript text differs from its ordered segments.')
    results = {}
    for format in ('txt', 'srt', 'vtt'):
        digest, raw = read_bound(files[format], MAX_ANNOTATION, cancelled, retain=True)
        if digest != hashes[format]:
            raise ValueError('Export digest mismatch: ' + format)
        if format == 'txt':
            if _plain(raw.decode('utf-8-sig')) != _plain(meta.get('text')):
                raise ValueError('TXT differs from JSON transcript text.')
            results[format] = {'status': 'MATCH'}
            continue
        actual = parse_plain_subtitles(raw, format, cancelled=cancelled)
        if len(actual) != len(expected):
            raise ValueError('Subtitle cue count differs: ' + format)
        maximum = 0
        for (start, end, payload), (a, b, text) in zip(actual, expected):
            check(cancelled)
            error = max(abs(start - a), abs(end - b))
            if payload != text or end > duration or error > 1:
                raise ValueError('Subtitle cue differs from JSON: ' + format)
            maximum = max(maximum, error)
        results[format] = {'status': 'MATCH', 'cues': len(actual), 'max_boundary_delta_ms': maximum}
    for key, path in [('media', media), *files.items()]:
        digest, _ = read_bound(path, MAX_MEDIA if key == 'media' else MAX_ANNOTATION, cancelled)
        if digest != hashes[key]:
            raise ValueError('Input changed during export qualification: ' + key)
    check(cancelled)
    return dict(schema='res07-plain-export-comparison-v1', sha256=hashes, pcm=verified,
                formats=results, inference='NOT_RUN', receipt_authentication='NOT_RUN',
                acceptance='NOT_CERTIFIED')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('media', type=Path)
    for format in FORMATS:
        parser.add_argument('--' + format, type=Path, required=True)
    for key in ('media', *FORMATS):
        parser.add_argument('--' + key + '-sha256', required=True)
    args = vars(parser.parse_args())
    report = verify_exports(args['media'], {f: args[f] for f in FORMATS},
                            {k: args[k + '_sha256'] for k in ('media', *FORMATS)})
    print(json.dumps(report, ensure_ascii=True, allow_nan=False, indent=2))


if __name__ == '__main__':
    main()
