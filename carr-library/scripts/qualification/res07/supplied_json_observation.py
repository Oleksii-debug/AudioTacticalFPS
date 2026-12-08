"""Convert a supplied worker JSON output to an offline qualification annotation.

The caller must independently obtain the expected output and source digests from
an accepted job. This does not authenticate a receipt or execute inference.
"""
import argparse
import json
import re
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

from score_observation import (MAX_ANNOTATION, MAX_MEDIA, SCHEMA, check, read_bound,
                               require_bound_digests, decode_qualification_json)


# Reject before whitespace normalization or structural parsing; NEL (U+0085)
# and other control characters must not disappear into an apparently exact match.
_INVALID_TEXT = re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\ud800-\udfff]')


def _reject_controls(value):
    if _INVALID_TEXT.search(value):
        raise ValueError('Unexpected control or invalid Unicode in transcript text.')


def _plain(value):
    if not isinstance(value, str):
        raise ValueError('Expected plain transcript text.')
    _reject_controls(value)
    return ' '.join(value.split())


def _unique(pairs):
    row = {}
    for key, value in pairs:
        if key in row:
            raise ValueError('Duplicate JSON key.')
        row[key] = value
    return row


def _reject(value):
    raise ValueError('Non-finite JSON number.')


def _read_json(path, cancelled):
    digest, data = read_bound(path, MAX_ANNOTATION, cancelled, retain=True)
    row = decode_qualification_json(data, object_pairs_hook=_unique,
                                    parse_constant=_reject, cancelled=cancelled)
    return digest, row


def _ms(value):
    if type(value) not in (int, float) or not 0 <= value <= 7 * 86400:
        raise ValueError('Invalid supplied time in seconds.')
    return int((Decimal(str(value)) * 1000).to_integral_value(rounding=ROUND_HALF_UP))


def supplied_observation(media, output, *, expected_media_sha256, expected_output_sha256,
                         cue_map=None, cancelled=lambda: False):
    media_hash, _ = read_bound(media, MAX_MEDIA, cancelled)
    output_hash, meta = _read_json(output, cancelled)
    if media_hash != expected_media_sha256 or output_hash != expected_output_sha256:
        raise ValueError('Media or transcript differs from the independently recorded digest.')
    if type(meta) is not dict or type(meta.get('text')) is not str:
        raise ValueError('Expected supplied worker JSON with transcript text.')
    transcript_text = _plain(meta['text'])
    duration = _ms(meta.get('duration'))
    if duration == 0:
        raise ValueError('Qualification requires positive recording duration.')
    rows = meta.get('segments')
    if type(rows) is not list or len(rows) > 100000:
        raise ValueError('Expected bounded supplied transcript segments.')
    if cue_map is not None and (type(cue_map) is not list or len(cue_map) != len(rows)):
        raise ValueError('Supply one explicitly aligned cue ID per output segment.')
    cues = None if cue_map is None else []
    labels = set()
    segment_text = []
    previous = 0
    for i, row in enumerate(rows):
        check(cancelled)
        if type(row) is not dict or type(row.get('text')) is not str:
            raise ValueError('Invalid supplied transcript segment.')
        start, end = row.get('start'), row.get('end')
        a, b = _ms(start), _ms(end)
        # Do not silently clamp timestamps outside the declared time scale,
        # including the bridge's allowed one-second overrun. Require review.
        if not previous <= start < end <= meta['duration'] or not a < b <= duration:
            raise ValueError('Segment timing cannot be used without explicit review.')
        previous = start
        segment_text.append(_plain(row['text']))
        if cues is not None:
            label = cue_map[i]
            if (type(label) is not str or not label.strip() or len(label) > 128
                    or any(ord(c) < 32 or 127 <= ord(c) < 160 for c in label)
                    or label in labels):
                raise ValueError('Cue IDs must be unique valid labels.')
            label.encode('utf-8')
            labels.add(label)
            cues.append(dict(id=label, start_ms=a, end_ms=b))
    if transcript_text != ' '.join(part for part in segment_text if part):
        raise ValueError('JSON transcript text differs from its ordered segments.')
    require_bound_digests(((media, media_hash, MAX_MEDIA),
                           (output, output_hash, MAX_ANNOTATION)), cancelled)
    # ASR segment timing is not speaker activity. Never derive speaker labels
    # even if a private worker happens to add an undocumented speaker field.
    return dict(schema=SCHEMA, role='hypothesis', origin='observed_output',
                media_sha256=media_hash, duration_ms=duration,
                text=meta['text'], cues=cues, speakers=None)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('media', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--media-sha256', required=True)
    parser.add_argument('--output-sha256', required=True)
    parser.add_argument('--cue-map', type=Path)
    args = parser.parse_args()
    mapping = None if args.cue_map is None else _read_json(args.cue_map, lambda: False)[1]
    result = supplied_observation(args.media, args.output, expected_media_sha256=args.media_sha256,
                                  expected_output_sha256=args.output_sha256, cue_map=mapping)
    print(json.dumps(result, ensure_ascii=True, allow_nan=False, indent=2))


if __name__ == '__main__':
    main()
