"""Pool pinned RES-07 observations by declared language, mode and condition.

This qualification-only command never runs ASR/diarization or authenticates
receipts, actual spoken language, model identity, independence or provenance.
It emits compact metrics, not transcript text or local file paths.
"""
import argparse
import json
from pathlib import Path, PurePosixPath
import re

from observation_file import ordinary
from score_observation import MAX_ANNOTATION, MAX_MEDIA, check, identity, read_bound, decode_qualification_json
from score_pcm_observation import score_pcm
from score_video_observation import MAX_FIXTURE, score_video

SCHEMA = 'res07-observation-batch-v1'
MAX_MANIFEST = 256 * 1024
MAX_CASES = 64
MAX_TOTAL_BYTES = 2 * 1024**3
MAX_TOTAL_CASE_BYTES = 8 * 1024**3
DIGEST = re.compile('[0-9a-f]{64}')
ID = re.compile('[A-Za-z0-9][A-Za-z0-9_-]{0,63}')
LANGUAGES = {'uk', 'en', 'mixed', 'none', 'other'}
MODES = {'manual-uk', 'manual-en', 'auto', 'multilingual'}
CONDITIONS = {'clean', 'quiet', 'noisy', 'silence', 'sequential', 'overlap', 'other'}
INPUTS = ('media', 'reference', 'hypothesis')
FIELDS = {'id', 'language', 'mode', 'condition', *INPUTS}


def _digest(value):
    if type(value) is not str or DIGEST.fullmatch(value) is None:
        raise ValueError('Require an independently recorded SHA-256 digest.')
    return value


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('Duplicate batch manifest key.')
        result[key] = value
    return result


def _reject(value):
    raise ValueError('Non-finite batch manifest value.')


def _path(root, value):
    if (type(value) is not str or not value or len(value) > 1024
            or '\\' in value or ':' in value or any(not c.isprintable() for c in value)
            or any(p in ('', '.', '..') for p in value.split('/'))):
        raise ValueError('Choose an ordinary relative batch input path.')
    relative = PurePosixPath(value)
    path = root.joinpath(*relative.parts)
    if path.resolve(strict=True) != path or not path.is_relative_to(root):
        raise ValueError('Batch inputs must be ordinary paths inside the manifest directory.')
    return path


def _file_snapshot(path):
    info = path.lstat()
    if not ordinary(info) or path.resolve(strict=True) != path:
        raise ValueError('Expected an ordinary batch file.')
    return identity(info), info.st_ctime_ns


def _require_snapshot(path, expected):
    try:
        current = _file_snapshot(path)
    except (OSError, ValueError, RuntimeError) as error:
        raise ValueError('Batch file changed or became unavailable during scoring.') from error
    if current != expected:
        raise ValueError('Batch file changed during scoring.')


def _load(manifest, expected_sha, cancelled):
    expected_sha = _digest(expected_sha)
    manifest = Path(manifest).absolute()
    if manifest.resolve(strict=True) != manifest:
        raise ValueError('Choose an ordinary local batch manifest path.')
    digest, raw = read_bound(manifest, MAX_MANIFEST, cancelled, retain=True)
    if digest != expected_sha:
        raise ValueError('Batch manifest digest mismatch.')
    data = decode_qualification_json(raw, object_pairs_hook=_unique,
                                     parse_constant=_reject, cancelled=cancelled)
    if (type(data) is not dict or set(data) != {'schema', 'cases'} or data['schema'] != SCHEMA
            or type(data['cases']) is not list or not 1 <= len(data['cases']) <= MAX_CASES):
        raise ValueError('Expected one bounded observation batch (1–64 cases).')
    return manifest, data['cases']


def _prepare(manifest, rows, cancelled):
    records, seen, cases, total, case_bytes = {}, set(), [], 0, 0
    for row in rows:
        check(cancelled)
        if (type(row) is not dict or set(row) != FIELDS or type(row['id']) is not str
                or ID.fullmatch(row['id']) is None or row['id'] in seen
                or any(type(row[k]) is not str or row[k] not in allowed for k, allowed in
                       (('language', LANGUAGES), ('mode', MODES), ('condition', CONDITIONS)))):
            raise ValueError('Invalid or duplicate batch case metadata.')
        seen.add(row['id'])
        paths, hashes = {}, {}
        for key in INPUTS:
            item = row[key]
            if type(item) is not dict or set(item) != {'path', 'sha256'}:
                raise ValueError('Each batch input requires a relative path and digest.')
            path, digest = _path(manifest.parent, item['path']), _digest(item['sha256'])
            if path == manifest:
                raise ValueError('Batch manifest cannot also be an observation input.')
            paths[key], hashes[key] = path, digest
            suffix = path.suffix.lower()
            if key == 'media':
                if suffix not in ('.wav', '.mp4', '.mov'):
                    raise ValueError('Only WAV, MOV or MP4 batch media are supported.')
                limit = MAX_MEDIA if suffix == '.wav' else MAX_FIXTURE
            else:
                limit = MAX_ANNOTATION
            snapshot = _file_snapshot(path)
            size = snapshot[0][2]
            case_bytes += size
            if case_bytes > MAX_TOTAL_CASE_BYTES:
                raise ValueError('Batch exceeds the total processing byte budget.')
            if size > limit:
                raise ValueError('Batch input exceeds the qualification byte budget.')
            if path not in records:
                total += size
                if total > MAX_TOTAL_BYTES:
                    raise ValueError('Batch exceeds the total unique input byte budget.')
                records[path] = (digest, size, snapshot)
            elif records[path] != (digest, size, snapshot):
                raise ValueError('The same batch path has inconsistent digest or size.')
        if any(paths[a].samefile(paths[b]) for a, b in
               (('media', 'reference'), ('media', 'hypothesis'), ('reference', 'hypothesis'))):
            raise ValueError('Use separate media, reference and hypothesis files.')
        cases.append((row, paths, hashes))
    return cases, records


def _compact(metrics):
    compact = {}
    for name in ('wer', 'cue_timing', 'der'):
        metric = metrics[name]
        if metric['status'] != 'MEASURED':
            compact[name] = {'status': 'NOT_RUN'}
            continue
        result = metric['result']
        if name == 'wer':
            fields = ('reference_words', 'recognized_words', 'word_errors', 'substitutions',
                      'deletions', 'insertions', 'word_error_rate')
            values = {k: result[k] for k in fields}
        elif name == 'der':
            fields = ('reference_speaker_ms', 'hypothesis_speaker_ms', 'reference_overlap_ms',
                      'missed_speaker_ms', 'false_alarm_speaker_ms', 'confusion_speaker_ms',
                      'error_speaker_ms', 'der')
            values = {k: result[k] for k in fields}
        else:
            values = dict(reference_cues=result['reference_cues'], hypothesis_cues=result['hypothesis_cues'],
                          matched_cues=result['matched_cues'], missing_cues=len(result['missing_ids']),
                          extra_cues=len(result['extra_ids']),
                          absolute_boundary_error_ms=sum(abs(row[k]) for row in result['differences']
                                                         for k in ('start_error_ms', 'end_error_ms')),
                          max_absolute_boundary_error_ms=result['max_absolute_boundary_error_ms'],
                          mean_absolute_boundary_error_ms=result['mean_absolute_boundary_error_ms'])
        compact[name] = dict(status='MEASURED', **values)
    return compact


def _pool(cases):
    report = {}
    for name, fields in (
        ('wer', ('reference_words', 'recognized_words', 'word_errors', 'substitutions', 'deletions', 'insertions')),
        ('der', ('reference_speaker_ms', 'hypothesis_speaker_ms', 'reference_overlap_ms',
                 'missed_speaker_ms', 'false_alarm_speaker_ms', 'confusion_speaker_ms', 'error_speaker_ms')),
        ('cue_timing', ('reference_cues', 'hypothesis_cues', 'matched_cues', 'missing_cues',
                        'extra_cues', 'absolute_boundary_error_ms'))):
        rows = [c['metrics'][name] for c in cases if c['metrics'][name]['status'] == 'MEASURED']
        out = dict(status='MEASURED' if rows else 'NOT_RUN', cases_measured=len(rows),
                   cases_not_run=len(cases) - len(rows))
        if rows:
            out.update({k: sum(row[k] for row in rows) for k in fields})
            if name == 'wer':
                denominator = out['reference_words']
                zero = sum(row['insertions'] for row in rows if not row['reference_words'])
                out.update(zero_reference_insertions=zero,
                           word_error_rate=out['word_errors'] / denominator if denominator else None,
                           spoken_only_word_error_rate=(out['word_errors'] - zero) / denominator if denominator else None)
            elif name == 'der':
                denominator = out['reference_speaker_ms']
                out.update(zero_reference_false_alarm_ms=sum(row['false_alarm_speaker_ms'] for row in rows
                                                             if not row['reference_speaker_ms']),
                           der=out['error_speaker_ms'] / denominator if denominator else None)
            else:
                denominator = 2 * out['matched_cues']
                out.update(mean_absolute_boundary_error_ms=out['absolute_boundary_error_ms'] / denominator if denominator else None,
                           max_absolute_boundary_error_ms=max((row['max_absolute_boundary_error_ms'] for row in rows
                                                               if row['max_absolute_boundary_error_ms'] is not None), default=None))
        report[name] = out
    return report


def score_batch(manifest, *, expected_manifest_sha256, ffprobe=None, ffmpeg=None,
                cancelled=lambda: False):
    check(cancelled)
    manifest = Path(manifest).absolute()
    manifest_snapshot = _file_snapshot(manifest)
    manifest, rows = _load(manifest, expected_manifest_sha256, cancelled)
    cases, records = _prepare(manifest, rows, cancelled)
    for path, (digest, size, snapshot) in records.items():
        actual, _ = read_bound(path, size, cancelled)
        _require_snapshot(path, snapshot)
        if actual != digest:
            raise ValueError('Batch input digest mismatch before scoring.')
    results = []
    for row, paths, hashes in cases:
        check(cancelled)
        args = [paths[k] for k in INPUTS]
        video = paths['media'].suffix.lower() in ('.mp4', '.mov')
        if video:
            if ffprobe is None or ffmpeg is None:
                raise ValueError('Video batch scoring requires both FFprobe and FFmpeg.')
            report = score_video(*args, ffprobe=ffprobe, ffmpeg=ffmpeg, cancelled=cancelled)
            verification = report['video_verification']['decoded_sample_duration']
            if verification != 'MEASURED_PCM_FRAMES':
                raise ValueError('Video batch audio was not independently decoded.')
        else:
            report = score_pcm(*args, cancelled=cancelled)
            verification = report['pcm_verification']['verification']
        if any(report[k + '_sha256'] != hashes[k] for k in INPUTS):
            raise ValueError('Batch observation changed between admission and scoring.')
        results.append(dict(id=row['id'], language=row['language'], mode=row['mode'], condition=row['condition'],
                            media_kind='video' if video else 'pcm', media_verification=verification,
                            sha256=hashes, duration_ms=report['duration_ms'], reference_origin=report['reference_origin'],
                            hypothesis_origin=report['hypothesis_origin'], metrics=_compact(report['metrics'])))
    groups = {f'by_{key}': {label: _pool([case for case in results if case[key] == label])
                            for label in sorted({case[key] for case in results})}
              for key in ('language', 'mode', 'condition', 'media_kind',
                          'reference_origin', 'hypothesis_origin')}
    groups['by_language_mode'] = {language: {mode: _pool([case for case in results
        if case['language'] == language and case['mode'] == mode])
        for mode in sorted({case['mode'] for case in results if case['language'] == language})}
        for language in groups['by_language']}
    overall = _pool(results)
    triples = {tuple(case['sha256'][k] for k in INPUTS) for case in results}
    input_reuse = dict(cases=len(results), unique_media_digests=len({t[0] for t in triples}),
                       unique_observation_triples=len(triples), repeated_observation_cases=len(results) - len(triples))
    # Detect ordinary edits to earlier cases and the manifest before returning.
    for path, (digest, size, snapshot) in records.items():
        try:
            actual, _ = read_bound(path, size, cancelled)
        except InterruptedError:
            raise
        except (OSError, ValueError) as error:
            raise ValueError('Batch input changed or became unavailable during scoring.') from error
        if actual != digest:
            raise ValueError('Batch input changed during scoring.')
    actual, _ = read_bound(manifest, MAX_MANIFEST, cancelled)
    if actual != expected_manifest_sha256:
        raise ValueError('Batch manifest changed during scoring.')
    # Recheck file identities after the last content read: an earlier input
    # can change while a later input or the manifest is being hashed. This is
    # an ordinary-edit guard, not a simultaneous filesystem transaction.
    for path, (_, _, snapshot) in records.items():
        check(cancelled)
        _require_snapshot(path, snapshot)
    _require_snapshot(manifest, manifest_snapshot)
    check(cancelled)
    return dict(schema='res07-observation-batch-score-v1', manifest_sha256=actual,
                cases=results, overall=overall, input_reuse=input_reuse, **groups,
                scenario_labels='DECLARED_NOT_VERIFIED', provenance='DECLARED_NOT_AUTHENTICATED',
                independent_runs='NOT_VERIFIED', model_identity='NOT_VERIFIED', inference='NOT_RUN',
                listening='NOT_RUN', native_accessibility='NOT_RUN', acceptance='NOT_CERTIFIED')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest', type=Path)
    parser.add_argument('--manifest-sha256', required=True)
    parser.add_argument('--ffprobe', type=Path)
    parser.add_argument('--ffmpeg', type=Path)
    args = parser.parse_args()
    result = score_batch(args.manifest, expected_manifest_sha256=args.manifest_sha256,
                         ffprobe=args.ffprobe, ffmpeg=args.ffmpeg)
    print(json.dumps(result, ensure_ascii=True, allow_nan=False, indent=2))


if __name__ == '__main__':
    main()
