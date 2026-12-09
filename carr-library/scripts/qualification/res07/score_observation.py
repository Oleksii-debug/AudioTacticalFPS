"""Offline RES-07 scoring glue; never runs or certifies a recognition engine."""
import argparse
import hashlib
import json
from pathlib import Path
import os
import re

from observation_file import ordinary, open_observation

from carr_library.transcription_quality import review_recognized_words, review_recognized_characters
from carr_library.transcription_timing import review_cue_timing, review_speaker_timing

SCHEMA = 'res07-observation-v1'
SELECTED_SCHEMA = 'res07-selected-video-observation-v1'
SELECTED_AUDIO_FIELDS = ('audio_stream_index', 'decoded_pcm_s16le_sha256',
                         'decoded_sample_rate_hz', 'decoded_channels', 'decoded_pcm_frames')
FIELDS = {'schema', 'role', 'origin', 'media_sha256', 'duration_ms', 'text', 'cues', 'speakers'}
MAX_ANNOTATION = 16 * 1024**2
MAX_MEDIA = 32 * 1024**3


def check(cancelled):
    if cancelled():
        raise InterruptedError('Qualification scoring cancelled.')


def identity(info):
    # ctime can have differing representations in lstat and fstat on Windows.
    # Compare ctime within each API only, and the remaining identity across APIs.
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns)


def read_bound(path, limit, cancelled, *, retain=False, prefix_bytes=0, copy_to=None):
    """Hash the admitted descriptor; optionally retain a prefix or stream to private staging.

    A caller using copy_to must discard its staged output on any failure.
    No unverified data should be published from the sink.
    """
    if type(prefix_bytes) is not int or not 0 <= prefix_bytes <= 1024**2:
        raise ValueError('Invalid bounded prefix allowance.')
    check(cancelled)
    path = Path(path)
    info = path.lstat()
    if not ordinary(info) or info.st_size > limit:
        raise ValueError('Expected a bounded ordinary input file.')
    digest = hashlib.sha256()
    data = bytearray() if retain or prefix_bytes else None
    count = 0
    with open_observation(path) as stream:
        opened = os.fstat(stream.fileno())
        if not ordinary(opened) or identity(opened) != identity(info):
            raise ValueError('Input changed before reading.')
        while True:
            check(cancelled)
            chunk = stream.read(1024**2)
            if not chunk:
                break
            count += len(chunk)
            if count > limit or count > info.st_size:
                raise ValueError('Input grew during reading.')
            digest.update(chunk)
            if copy_to is not None and copy_to.write(chunk) != len(chunk):
                raise OSError('Incomplete private staging copy.')
            if retain:
                data.extend(chunk)
            elif data is not None and len(data) < prefix_bytes:
                data.extend(chunk[:prefix_bytes - len(data)])
        current, after = os.fstat(stream.fileno()), path.lstat()
        if (count != info.st_size or identity(current) != identity(info)
                or not ordinary(current) or not ordinary(after)
                or identity(after) != identity(info)
                or current.st_ctime_ns != opened.st_ctime_ns
                or after.st_ctime_ns != info.st_ctime_ns):
            raise ValueError('Input changed during reading.')
    check(cancelled)
    return digest.hexdigest(), data


def require_bound_digests(records, cancelled):
    """Recheck ordinary edits before returning a multi-file qualification result.

    This is not a filesystem transaction or a guarantee against concurrent
    changes after validation. Hashes identify the actual evaluated snapshots.
    """
    for path, expected, limit in records:
        actual, _ = read_bound(path, limit, cancelled)
        if actual != expected:
            raise ValueError('Input changed during qualification.')
    check(cancelled)


def decode_qualification_json(raw, *, object_pairs_hook, parse_constant, cancelled):
    """Bound JSON containers before decoding; braces inside strings are data."""
    # Match the existing timed-subtitle admission limit. Scan bounded chunks so
    # cancellation remains observable even in a long quoted transcript.
    depth, quoted, escaped = 0, False, False
    for offset in range(0, len(raw), 65536):
        check(cancelled)
        for byte in raw[offset:offset + 65536]:
            if quoted:
                if escaped:
                    escaped = False
                elif byte == 92:
                    escaped = True
                elif byte == 34:
                    quoted = False
            elif byte == 34:
                quoted = True
            elif byte in (91, 123):
                depth += 1
                if depth > 32:
                    raise ValueError('Qualification JSON is nested too deeply.')
            elif byte in (93, 125):
                depth -= 1
                if depth < 0:
                    raise ValueError('Invalid qualification JSON structure.')
    check(cancelled)
    try:
        row = json.loads(raw.decode('utf-8'), object_pairs_hook=object_pairs_hook,
                         parse_constant=parse_constant)
        # Reject invalid Unicode and non-finite numbers, including overflow in
        # an ordinary exponent, even in fields not used by the scorer.
        json.dumps(row, ensure_ascii=False, allow_nan=False).encode('utf-8')
    except RecursionError:
        raise ValueError('Qualification JSON is nested too deeply.') from None
    check(cancelled)
    return row


def annotation(path, role, media_hash, cancelled, *, selected_audio=None):
    digest, data = read_bound(path, MAX_ANNOTATION, cancelled, retain=True)

    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError('Duplicate annotation key.')
            result[key] = value
        return result

    def reject_constant(value):
        raise ValueError('Non-finite annotation number.')

    row = decode_qualification_json(data, object_pairs_hook=unique,
                                    parse_constant=reject_constant, cancelled=cancelled)
    origins = {'reference': ('independent_review', 'synthetic_control'),
               'hypothesis': ('observed_output', 'synthetic_control')}
    fields = FIELDS if selected_audio is None else FIELDS | {'selected_audio'}
    schema = SCHEMA if selected_audio is None else SELECTED_SCHEMA
    if (type(row) is not dict or set(row) != fields or row['schema'] != schema
            or row['role'] != role or row['origin'] not in origins[role]):
        raise ValueError('Invalid annotation schema, role or origin.')
    if row['media_sha256'] != media_hash:
        raise ValueError('Annotation refers to different media bytes.')
    if selected_audio is not None:
        actual = row['selected_audio']
        if (type(actual) is not dict or set(actual) != set(SELECTED_AUDIO_FIELDS)
                or any(type(actual[key]) is not type(selected_audio[key])
                       or actual[key] != selected_audio[key] for key in SELECTED_AUDIO_FIELDS)):
            raise ValueError('Annotation refers to different selected audio.')
    duration = row['duration_ms']
    if type(duration) is not int or not 1 <= duration <= 7 * 86400 * 1000:
        raise ValueError('Invalid annotation duration in milliseconds.')
    if row['text'] is not None and type(row['text']) is not str:
        raise ValueError('Text must be a string or null.')
    for key in ('cues', 'speakers'):
        if row[key] is not None and type(row[key]) is not list:
            raise ValueError('Intervals must be a list or null.')
    return digest, row


def _input_snapshot(path):
    info = Path(path).lstat()
    if not ordinary(info):
        raise ValueError('Expected a bounded ordinary input file.')
    return identity(info), info.st_ctime_ns


def score(media, reference, hypothesis, *, cancelled=lambda: False, speaker_diagnostics=False,
          include_cer=False, _selected_audio=None):
    # Hashes bind the evaluated bytes; metadata also rejects replacement by an
    # identical copy or edits restored before the final digest check.
    paths = (media, reference, hypothesis)
    snapshots = []
    for path in paths:
        check(cancelled)
        snapshots.append(_input_snapshot(path))
    media_hash, _ = read_bound(media, MAX_MEDIA, cancelled)
    ref_hash, ref = annotation(reference, 'reference', media_hash, cancelled,
                               **({} if _selected_audio is None else {'selected_audio': _selected_audio}))
    hyp_hash, hyp = annotation(hypothesis, 'hypothesis', media_hash, cancelled,
                               **({} if _selected_audio is None else {'selected_audio': _selected_audio}))
    duration = ref['duration_ms']
    if duration != hyp['duration_ms']:
        raise ValueError('Annotation durations differ.')
    metrics = {}
    evaluators = [('text', 'wer', review_recognized_words),
                  ('cues', 'cue_timing', review_cue_timing),
                  ('speakers', 'der', review_speaker_timing)]
    if include_cer:
        evaluators.insert(1, ('text', 'cer', review_recognized_characters))
    for key, name, evaluator in evaluators:
        check(cancelled)
        a, b = ref[key], hyp[key]
        if (a is None) != (b is None):
            raise ValueError('Both sides must supply or omit each metric: ' + key)
        if a is None:
            metrics[name] = {'status': 'NOT_RUN', 'reason': 'Annotations not supplied.'}
            continue
        options = dict(cancelled=cancelled)
        if key == 'text':
            options['allow_empty_reference'] = (a == '')
        else:
            options['duration_ms'] = duration
        if key == 'speakers' and speaker_diagnostics:
            options['include_diagnostics'] = True
        metrics[name] = {'status': 'MEASURED', 'result': evaluator(a, b, **options)}
    require_bound_digests(((media, media_hash, MAX_MEDIA),
                           (reference, ref_hash, MAX_ANNOTATION),
                           (hypothesis, hyp_hash, MAX_ANNOTATION)), cancelled)
    for path, snapshot in zip(paths, snapshots):
        check(cancelled)
        if _input_snapshot(path) != snapshot:
            raise ValueError('Input changed during qualification.')
    check(cancelled)
    return dict(schema='res07-score-v1', media_sha256=media_hash, duration_ms=duration,
                reference_sha256=ref_hash, hypothesis_sha256=hyp_hash,
                reference_origin=ref['origin'], hypothesis_origin=hyp['origin'],
                metrics=metrics, inference='NOT_RUN', listening='NOT_RUN',
                native_accessibility='NOT_RUN', acceptance='NOT_CERTIFIED')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('media', 'reference', 'hypothesis'):
        parser.add_argument(name, type=Path)
    parser.add_argument('--speaker-diagnostics', action='store_true')
    parser.add_argument('--cer', action='store_true',
                        help='Also measure normalized CER for excerpts up to 2,000 character units.')
    args = parser.parse_args()
    print(json.dumps(score(args.media, args.reference, args.hypothesis,
                           speaker_diagnostics=args.speaker_diagnostics, include_cer=args.cer),
                     ensure_ascii=True, allow_nan=False, indent=2))


if __name__ == '__main__':
    main()
