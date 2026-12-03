"""Admit a single-recording, channel-1 RTTM as a PCM-bound DER observation.

This qualification adapter does not perform diarization or certify provenance.
The expected digests must come from an independently recorded run/review.
"""
import argparse
import json
from pathlib import Path
import re

from score_observation import (MAX_ANNOTATION, MAX_MEDIA, SCHEMA, check, read_bound,
                               require_bound_digests)
from verify_pcm_observation import verify_pcm_observation


def _token(value):
    return (type(value) is str and 0 < len(value) <= 128
            and all(c.isprintable() and not c.isspace() for c in value)
            and value != '<NA>')


def _ms(value):
    # Standard pyannote RTTM writes seconds to three decimal places. Reject
    # sub-ms precision rather than silently collapsing or shifting intervals.
    if not re.fullmatch(r'[0-9]{1,6}(?:\.[0-9]{1,3})?', value):
        raise ValueError('RTTM times require nonnegative millisecond precision.')
    whole, _, fraction = value.partition('.')
    return int(whole) * 1000 + int(fraction.ljust(3, '0') or '0')


def rttm_observation(media, rttm, *, expected_media_sha256, expected_rttm_sha256,
                     duration_ms, recording_id, role, origin, cancelled=lambda: False):
    origins = {'reference': ('independent_review', 'synthetic_control'),
               'hypothesis': ('observed_output', 'synthetic_control')}
    if type(role) is not str or role not in origins or origin not in origins[role]:
        raise ValueError('Invalid annotation role or origin.')
    if not _token(recording_id):
        raise ValueError('Choose an explicit single RTTM recording ID.')
    verified = verify_pcm_observation(media, expected_media_sha256, duration_ms,
                                      cancelled=cancelled)
    if verified['channels'] != 1:
        raise ValueError('Channel-1 RTTM qualification requires mono PCM.')
    digest, data = read_bound(rttm, MAX_ANNOTATION, cancelled, retain=True)
    if digest != expected_rttm_sha256:
        raise ValueError('RTTM differs from the independently recorded digest.')
    rows, labels = [], set()
    # Apply the same bounded row admission as the native RTTM parser, while
    # retaining the qualification-specific 12-speaker and role contracts.
    offset = 0
    while offset < len(data):
        check(cancelled)
        end = data.find(b'\n', offset, offset + 4098)
        terminated = end != -1
        if not terminated:
            end = len(data)
            if end - offset > 4096:
                raise ValueError('Invalid bounded RTTM row.')
        chunk = data[offset:end]
        offset = end + 1
        if terminated and chunk.endswith(b'\r'):
            chunk = chunk[:-1]
        try:
            line = chunk.decode('utf-8')
        except UnicodeError as error:
            raise ValueError('RTTM is not UTF-8.') from error
        if len(line) > 1024 or any(c not in ' \t' and not c.isprintable() for c in line):
            raise ValueError('Invalid bounded RTTM row.')
        if not line.strip(' \t'):
            continue
        parts = re.split(r'[ \t]+', line.strip(' \t'))
        if (len(parts) != 10 or parts[:3] != ['SPEAKER', recording_id, '1']
                or parts[5:7] != ['<NA>', '<NA>'] or parts[8:] != ['<NA>', '<NA>']
                or not _token(parts[7])):
            raise ValueError('Expected standard single-recording channel-1 SPEAKER rows.')
        start, length = _ms(parts[3]), _ms(parts[4])
        if not 0 <= start < start + length <= duration_ms:
            raise ValueError('RTTM interval lies outside the recording or is empty.')
        labels.add(parts[7])
        if len(rows) >= 100000 or len(labels) > 12:
            raise ValueError('RTTM exceeds the existing scoring bounds.')
        rows.append(dict(speaker=parts[7], start_ms=start, end_ms=start + length))
    require_bound_digests(((media, expected_media_sha256, MAX_MEDIA),
                           (rttm, digest, MAX_ANNOTATION)), cancelled)
    return dict(schema=SCHEMA, role=role, origin=origin, media_sha256=expected_media_sha256,
                duration_ms=duration_ms, text=None, cues=None, speakers=rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('media', type=Path)
    parser.add_argument('rttm', type=Path)
    parser.add_argument('--media-sha256', required=True)
    parser.add_argument('--rttm-sha256', required=True)
    parser.add_argument('--duration-ms', type=int, required=True)
    parser.add_argument('--recording-id', required=True)
    parser.add_argument('--role', choices=['reference', 'hypothesis'], required=True)
    parser.add_argument('--origin', choices=['independent_review', 'observed_output', 'synthetic_control'], required=True)
    args = parser.parse_args()
    result = rttm_observation(args.media, args.rttm, expected_media_sha256=args.media_sha256,
                              expected_rttm_sha256=args.rttm_sha256, duration_ms=args.duration_ms,
                              recording_id=args.recording_id, role=args.role, origin=args.origin)
    print(json.dumps(result, ensure_ascii=True, allow_nan=False, indent=2))


if __name__ == '__main__':
    main()
