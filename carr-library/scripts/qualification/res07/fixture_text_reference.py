"""Convert generated PCM fixture manifests to synthetic text-only references."""
import argparse
import json
from pathlib import Path

from score_observation import (MAX_ANNOTATION, MAX_MEDIA, SCHEMA, check,
                               read_bound, require_bound_digests, decode_qualification_json)
from verify_pcm_observation import verify_pcm_observation


def _unique(pairs):
    row = {}
    for key, value in pairs:
        if key in row:
            raise ValueError('Duplicate fixture manifest key.')
        row[key] = value
    return row


def _reject_constant(value):
    raise ValueError('Non-finite fixture manifest number.')


def fixture_reference(manifest, media, *, cancelled=lambda: False):
    manifest_digest, raw = read_bound(manifest, MAX_ANNOTATION, cancelled, retain=True)
    document = decode_qualification_json(raw, object_pairs_hook=_unique,
        parse_constant=_reject_constant, cancelled=cancelled)
    if (type(document) is not dict or document.get('schema') != 'res07-synthetic-corpus-v1'
            or type(document.get('fixtures')) is not list):
        raise ValueError('Expected a synthetic fixture manifest.')
    media = Path(media)
    match = None
    for row in document['fixtures']:
        check(cancelled)
        if type(row) is not dict:
            raise ValueError('Invalid fixture row.')
        if row.get('file') == media.name:
            if match is not None:
                raise ValueError('Expected exactly one matching fixture.')
            match = row
    check(cancelled)
    if match is None:
        raise ValueError('Expected exactly one matching fixture.')
    row = match
    if media.suffix.lower() != '.wav' or 'derived_from' in row:
        raise ValueError('Only original PCM WAV fixtures are supported.')
    frames, rate = row.get('source_sample_count'), row.get('sample_rate')
    if (type(frames) is not int or not 1 <= frames <= 2**32
            or type(rate) is not int or not 1 <= rate <= 768000):
        raise ValueError('Invalid fixture sample inventory.')
    duration = (frames * 2000 + rate) // (2 * rate)
    verified = verify_pcm_observation(media, row.get('sha256'), duration, cancelled=cancelled)
    if (verified['frames'] != frames or verified['sample_rate_hz'] != rate
            or verified['channels'] != 1 or verified['bits_per_sample'] != 16):
        raise ValueError('Fixture sample inventory differs from media.')
    utterances = row.get('utterances')
    if type(utterances) is not list:
        raise ValueError('Invalid utterance list.')
    ordered = []
    for item in utterances:
        check(cancelled)
        if type(item) is not dict:
            raise ValueError('Invalid utterance.')
        start, end, text = item.get('start_sample'), item.get('end_sample'), item.get('text')
        if (type(start) is not int or type(end) is not int or not 0 <= start < end <= frames
                or type(text) is not str or not text.strip()):
            raise ValueError('Invalid fixture utterance placement or text.')
        ordered.append((start, end, text))
    ordered.sort()
    overlapping = any(b[0] < a[1] for a, b in zip(ordered, ordered[1:]))
    # Placement is not speech activity. Never fabricate cue/DER reference
    # intervals or choose an arbitrary word order for overlapping utterances.
    text = None if overlapping else ' '.join(x[2] for x in ordered)
    require_bound_digests(((manifest, manifest_digest, MAX_ANNOTATION),
                           (media, verified['media_sha256'], MAX_MEDIA)), cancelled)
    return dict(schema=SCHEMA, role='reference', origin='synthetic_control',
                media_sha256=verified['media_sha256'], duration_ms=duration,
                text=text, cues=None, speakers=None)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest', type=Path)
    parser.add_argument('media', type=Path)
    args = parser.parse_args()
    print(json.dumps(fixture_reference(args.manifest, args.media), ensure_ascii=True,
                     allow_nan=False, indent=2))


if __name__ == '__main__':
    main()
