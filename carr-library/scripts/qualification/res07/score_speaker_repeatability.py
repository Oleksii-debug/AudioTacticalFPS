"""Compare two media-bound diarization observations, not speaker identities or accuracy.

Both inputs are hypothesis annotations. Anonymous label alignment uses the
existing overlap-aware scorer; literal label agreement is reported separately.
No inference, run independence or actual speaker identity is certified.
"""
import argparse
from collections import defaultdict
import json
from pathlib import Path
import re

from carr_library.transcription_timing import review_speaker_timing
from observation_file import ordinary
from score_observation import (annotation, check, identity, read_bound, MAX_ANNOTATION, MAX_MEDIA,
                               SELECTED_AUDIO_FIELDS)
from verify_pcm_observation import verify_pcm_observation
from score_video_observation import MAX_FIXTURE, probe_snapshot, verify_selected_audio


def _union_by_label(rows, cancelled):
    groups = defaultdict(list)
    for row in rows:
        check(cancelled)
        groups[row['speaker']].append((row['start_ms'], row['end_ms']))
    for label, intervals in groups.items():
        merged = []
        for start, end in sorted(intervals):
            check(cancelled)
            if merged and start <= merged[-1][1]:
                merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
            else:
                merged.append((start, end))
        groups[label] = merged
    return groups


def _literal_overlap(first, second, cancelled):
    a, b = _union_by_label(first, cancelled), _union_by_label(second, cancelled)
    total = 0
    for label in a.keys() & b.keys():
        left, right = a[label], b[label]
        i = j = 0
        while i < len(left) and j < len(right):
            check(cancelled)
            s, e = left[i]
            t, u = right[j]
            total += max(0, min(e, u) - max(s, t))
            if e <= u:
                i += 1
            else:
                j += 1
    return total


def compare_speakers(first, second, *, duration_ms, cancelled=lambda: False):
    """Symmetric disagreement in speaker-time; zero is agreement, not accuracy.

    Denominator is the sum of both observed speaker-times. Duplicate intervals
    count once per speaker; concurrent different speakers each count. Two
    empty outputs have undefined scores, not perfect stability. Global optimal
    mapping can be nonunique; it is not evidence of physical speaker identity.
    """
    relative = review_speaker_timing(first, second, duration_ms=duration_ms,
                                     cancelled=cancelled)
    literal = _literal_overlap(first, second, cancelled)
    total = relative['reference_speaker_ms'] + relative['hypothesis_speaker_ms']
    correct = relative['correct_speaker_ms']
    if not 0 <= literal <= correct or 2 * correct > total:
        raise ValueError('Inconsistent speaker-time comparison.')
    check(cancelled)
    return dict(duration_ms=duration_ms,
                first_speaker_ms=relative['reference_speaker_ms'],
                second_speaker_ms=relative['hypothesis_speaker_ms'],
                first_speakers=relative['reference_speakers'],
                second_speakers=relative['hypothesis_speakers'],
                aligned_common_speaker_ms=correct,
                literal_common_speaker_ms=literal,
                count_disagreement_speaker_ms=(relative['missed_speaker_ms'] +
                                               relative['false_alarm_speaker_ms']),
                aligned_confusion_speaker_ms=relative['confusion_speaker_ms'],
                aligned_disagreement=(total - 2 * correct) / total if total else None,
                literal_disagreement=(total - 2 * literal) / total if total else None,
                second_to_first_optimal_mapping=relative['hypothesis_to_reference'],
                mapping_is_identity_evidence=False, overlap_scored=True)


def _digest(value):
    if type(value) is not str or not re.fullmatch('[0-9a-f]{64}', value):
        raise ValueError('Supply an independently recorded lowercase SHA-256.')
    return value


def _file_snapshot(path):
    info = Path(path).lstat()
    if not ordinary(info):
        raise ValueError('Expected an ordinary repeatability input file.')
    return identity(info), info.st_ctime_ns


def _observation_pair(first, second):
    """Retain distinct ordinary-file identities across the complete comparison."""
    snapshots = tuple(_file_snapshot(path) for path in (first, second))
    if snapshots[0][0][:2] == snapshots[1][0][:2]:
        raise ValueError('Supply two separate observation files, not aliases.')
    return snapshots


def score_repeatability(media, first, second, *, expected_media_sha256,
                        expected_first_sha256, expected_second_sha256,
                        ffprobe=None, ffmpeg=None, audio_stream_index=None, cancelled=lambda: False):
    check(cancelled)
    media_hash = _digest(expected_media_sha256)
    first_hash = _digest(expected_first_sha256)
    second_hash = _digest(expected_second_sha256)
    suffix = Path(media).suffix.lower()
    video = suffix in ('.mov', '.mp4')
    if audio_stream_index is not None and (not video or type(audio_stream_index) is not int
                                           or not 0 <= audio_stream_index <= 65535):
        raise ValueError('Selected audio requires a MOV/MP4 and a valid absolute stream index.')
    if video and (ffprobe is None or ffmpeg is None):
        raise ValueError('Video repeatability requires both FFprobe and FFmpeg.')
    media_snapshot = _file_snapshot(media)
    pair = _observation_pair(first, second)
    selected = None
    if audio_stream_index is not None:
        # Reject unpinned observations before starting the independent decoder.
        for path, digest in ((first, first_hash), (second, second_hash)):
            actual, _ = read_bound(path, MAX_ANNOTATION, cancelled)
            if actual != digest:
                raise ValueError('Observation differs from the independently recorded digest.')
        verified = verify_selected_audio(media, media_hash, audio_stream_index,
                                         ffprobe=ffprobe, ffmpeg=ffmpeg, cancelled=cancelled)
        selected = {key: verified[key] for key in SELECTED_AUDIO_FIELDS}
    binding = {} if selected is None else {'selected_audio': selected}
    a_hash, a = annotation(first, 'hypothesis', media_hash, cancelled, **binding)
    b_hash, b = annotation(second, 'hypothesis', media_hash, cancelled, **binding)
    if (a_hash, b_hash) != (first_hash, second_hash):
        raise ValueError('Observation differs from the independently recorded digest.')
    if a['duration_ms'] != b['duration_ms']:
        raise ValueError('Observation durations differ.')
    if a['speakers'] is None or b['speakers'] is None:
        raise ValueError('Both observations must explicitly supply speaker intervals.')
    if video:
        if selected is None:
            actual, raw = read_bound(media, MAX_FIXTURE, cancelled, retain=True)
            if actual != media_hash:
                raise ValueError('Media SHA-256 mismatch.')
            verified = probe_snapshot(raw, ffprobe, cancelled, ffmpeg)
        if verified['decoded_sample_duration'] != 'MEASURED_PCM_FRAMES':
            raise ValueError('Video repeatability requires actual PCM decoding.')
        if verified['duration_ms'] != a['duration_ms']:
            raise ValueError('Observation duration differs from audio stream timeline.')
        verification = dict(video_verification=verified)
        if selected is not None:
            verification = dict(selected_audio=selected,
                                video_verification=dict(verified, annotation_binding='MATCHED_DECLARED_IDENTITY'))
    else:
        verification = dict(pcm_verification=verify_pcm_observation(
            media, media_hash, a['duration_ms'], cancelled=cancelled))
    result = compare_speakers(a['speakers'], b['speakers'], duration_ms=a['duration_ms'],
                              cancelled=cancelled)
    # Detect ordinary edits during evaluation; not a system-level race guarantee.
    for path, digest, limit in ((media, media_hash, MAX_FIXTURE if video else MAX_MEDIA),
                                (first, first_hash, MAX_ANNOTATION),
                                (second, second_hash, MAX_ANNOTATION)):
        actual, _ = read_bound(path, limit, cancelled)
        if actual != digest:
            raise ValueError('Input changed during repeatability scoring.')
    check(cancelled)
    if _observation_pair(first, second) != pair:
        raise ValueError('Observation files changed during repeatability scoring.')
    if _file_snapshot(media) != media_snapshot:
        raise ValueError('Media changed during repeatability scoring.')
    check(cancelled)
    return dict(schema='res07-speaker-repeatability-v1', media_sha256=media_hash,
                first_sha256=first_hash, second_sha256=second_hash,
                first_origin=a['origin'], second_origin=b['origin'],
                observation_bytes_identical=first_hash == second_hash,
                **verification, comparison=result,
                independent_runs='NOT_VERIFIED', accuracy='NOT_MEASURED',
                inference='NOT_RUN', acceptance='NOT_CERTIFIED')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('media', 'first', 'second'):
        parser.add_argument(name, type=Path)
    for name in ('media', 'first', 'second'):
        parser.add_argument('--' + name + '-sha256', required=True)
    parser.add_argument('--ffprobe', type=Path)
    parser.add_argument('--ffmpeg', type=Path)
    parser.add_argument('--audio-stream-index', type=int,
                        help='Absolute FFprobe stream index for selected-audio annotations.')
    args = parser.parse_args()
    result = score_repeatability(args.media, args.first, args.second,
                                 expected_media_sha256=args.media_sha256,
                                 expected_first_sha256=args.first_sha256,
                                 expected_second_sha256=args.second_sha256,
                                 ffprobe=args.ffprobe, ffmpeg=args.ffmpeg,
                                 audio_stream_index=args.audio_stream_index)
    print(json.dumps(result, ensure_ascii=True, allow_nan=False, indent=2))


if __name__ == '__main__':
    main()
