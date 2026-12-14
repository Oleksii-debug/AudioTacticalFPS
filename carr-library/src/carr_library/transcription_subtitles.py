"""Editable timed copies of verified transcripts, with independent exports.

The accepted ASR job is immutable. A subtitle project contains relative source
identities and user edits only; opening it never activates its former runtime.
Speaker labels are manual, imported, or observed by an explicitly reviewed local
diarization runtime. They are never inferred from ASR segment breaks. A native
annotation retains its original observation separately from later user edits.
"""
from bisect import bisect_left, bisect_right
from copy import deepcopy
from decimal import Decimal, ROUND_HALF_UP
from hashlib import sha256
from html import escape
import json
from math import isfinite
import os
from pathlib import Path
import re
import shutil
from tempfile import mkdtemp
from uuid import uuid4

from .audio import jobs
from .audio.model_manifest import local_path
from .audio.paths import filename_component
from .file_publication import publish_directory_no_replace
from .research.export_file import capture_export_destination, write_export
from .transcription_state import (DIRECTORY, JOB_ID, check_cancelled, content_hash,
                                  relative_path, regular)

SCHEMA = 'carr-transcription-subtitle-project/1'
MAX_BYTES = 16 * 1024**2
MAX_TEXT_BYTES = 8 * 1024**2
MAX_CUES = 100000
MAX_DURATION_MS = 7 * 86400 * 1000
# Conservative admission bound for the separately qualified short-clip mode.
MAX_FULL_ATTENTION_MS = 30_000
MAX_JSON_DEPTH = 32
# Match supplied_asr_v43_bridge.verified_segments: retained model timings may
# end at duration + 1 second, and zero-duration segments are valid source data.
ASR_TAIL_MS = 1000
FORMATS = ('txt', 'srt', 'vtt', 'json')
_CUE_ID = re.compile(r'cue-[0-9]{6}\Z')


def _text(value, maximum, *, empty=False, multiline=False):
    if (type(value) is not str or len(value) > maximum
            or not empty and not value.strip()
            or any((ord(c) < 32 and not (multiline and c in '\n\t'))
                   or 127 <= ord(c) < 160 or 0xD800 <= ord(c) <= 0xDFFF for c in value)):
        raise ValueError('Use bounded Unicode text without control characters.')
    return value


def _integer(value, low, high):
    if type(value) is not int or not low <= value <= high:
        raise ValueError('Subtitle timing must use integer milliseconds within the retained timing bounds.')
    return value


def _milliseconds(value):
    if type(value) not in (int, float):
        raise ValueError('The source has an invalid timestamp.')
    try:
        value = Decimal(str(value))
        if not value.is_finite() or not 0 <= value <= MAX_DURATION_MS / 1000:
            raise ValueError
        return int((value * 1000).to_integral_value(rounding=ROUND_HALF_UP))
    except (ValueError, ArithmeticError):
        raise ValueError('The source has an invalid timestamp.') from None


def _unique(pairs):
    value = {}
    for key, item in pairs:
        if key in value:
            raise ValueError('Duplicate subtitle project field.')
        value[key] = item
    return value


def _nonfinite(value):
    raise ValueError('Non-finite subtitle JSON number.')


def _finite_float(value):
    result = float(value)
    if not isfinite(result):
        _nonfinite(value)
    return result


def _decode(raw, *, cancelled=lambda: False):
    check_cancelled(cancelled)
    if len(raw) > MAX_BYTES:
        raise ValueError('The subtitle file exceeds 16 MiB.')
    # CPython's JSON nesting limit differs between interpreter versions and
    # decoder implementations. Bound containers before allocating the parsed
    # tree; braces inside JSON strings are ordinary subtitle text.
    depth, quoted, escaped = 0, False, False
    for index, byte in enumerate(raw):
        if index % 65536 == 0:
            check_cancelled(cancelled)
        if quoted:
            if escaped:
                escaped = False
            elif byte == 92:  # backslash
                escaped = True
            elif byte == 34:  # double quote
                quoted = False
        elif byte == 34:
            quoted = True
        elif byte in (91, 123):  # array or object
            depth += 1
            if depth > MAX_JSON_DEPTH:
                raise ValueError('The subtitle JSON is nested too deeply.')
        elif byte in (93, 125):
            depth -= 1
    check_cancelled(cancelled)
    try:
        value = json.loads(raw.decode('utf-8-sig'), object_pairs_hook=_unique,
                           parse_constant=_nonfinite, parse_float=_finite_float)
    except RecursionError:
        raise ValueError('The subtitle JSON is nested too deeply.') from None
    check_cancelled(cancelled)
    return value


def _bytes(value, *, cancelled=lambda: False):
    # Stop while formatting instead of materializing an arbitrarily expanded
    # indented string first. The same bound admits, saves and remembers a project.
    raw = bytearray()
    encoder = json.JSONEncoder(ensure_ascii=False, allow_nan=False, indent=2)
    for chunk in encoder.iterencode(value):
        check_cancelled(cancelled)
        encoded = chunk.encode('utf-8')
        if len(raw) + len(encoded) + 1 > MAX_BYTES:
            raise ValueError('The subtitle project exceeds 16 MiB.')
        raw.extend(encoded)
    raw.extend(b'\n')
    check_cancelled(cancelled)
    return bytes(raw)


def _read(path, cancelled):
    check_cancelled(cancelled)
    path = local_path(path)
    size = regular(path).st_size
    check_cancelled(cancelled)
    if size > MAX_BYTES:
        raise ValueError('Choose a subtitle file of at most 16 MiB.')
    raw = bytearray()
    with jobs.verified_reader(path) as stream:
        while len(raw) <= MAX_BYTES:
            check_cancelled(cancelled)
            block = stream.read(min(65536, MAX_BYTES + 1 - len(raw)))
            check_cancelled(cancelled)
            if not block:
                break
            raw.extend(block)
    check_cancelled(cancelled)
    if len(raw) > MAX_BYTES:
        raise ValueError('The subtitle file grew beyond 16 MiB.')
    return bytes(raw)


def validate_project(value, *, cancelled=lambda: False):
    check_cancelled(cancelled)
    if (type(value) is not dict or set(value) != {
            'schema', 'id', 'title', 'source', 'duration_ms', 'cues', 'speaker_annotation'}
            or value['schema'] != SCHEMA or type(value['id']) is not str
            or not JOB_ID.fullmatch(value['id'])):
        raise ValueError('Unsupported timed subtitle project.')
    _text(value['title'], 200)
    duration = _integer(value['duration_ms'], 0, MAX_DURATION_MS)
    timing_end = min(MAX_DURATION_MS, duration + ASR_TAIL_MS)
    source = value['source']
    if type(source) is not dict or set(source) != {
            'job_id', 'run_id', 'completion_sha256', 'output_path', 'output_sha256',
            'input_path', 'input_sha256', 'original_cues_sha256'}:
        raise ValueError('Invalid subtitle source identity.')
    for key in ('job_id', 'run_id'):
        if type(source[key]) is not str or not JOB_ID.fullmatch(source[key]):
            raise ValueError('Invalid subtitle source job identity.')
    for key in ('completion_sha256', 'output_sha256', 'input_sha256', 'original_cues_sha256'):
        content_hash(source[key])
    relative_path(source['input_path'])
    if relative_path(source['output_path']).suffix.lower() != '.json':
        raise ValueError('Timed subtitles require a verified source JSON transcript.')
    annotation = value['speaker_annotation']
    if annotation is not None:
        basic = {'sha256', 'media_sha256', 'mode'}
        if (type(annotation) is not dict
                or annotation.get('media_sha256') != source['input_sha256']):
            raise ValueError('Speaker annotation belongs to a different recording.')
        mode = annotation.get('mode')
        if mode == 'imported_intervals':
            if set(annotation) != basic:
                raise ValueError('Invalid imported speaker annotation.')
        elif mode == 'native_intervals':
            if (set(annotation) != basic | {'scope', 'observation', 'runtime'}
                    or annotation['scope'] != 'observed_intervals'):
                raise ValueError('Invalid native speaker observation scope.')
            observed = annotation['observation']
            groups = _speaker_intervals(observed, source['input_sha256'], duration, cancelled=cancelled)
            if observed['text'] is not None or observed['cues'] is not None or len(groups) > 8:
                raise ValueError('Native provenance contains only up to eight observed speaker labels.')
            if _observation_digest(observed, cancelled=cancelled) != annotation['sha256']:
                raise ValueError('The retained native speaker observation changed.')
            runtime = annotation['runtime']
            runtime_fields = {'engine', 'protocol', 'model_id', 'model_revision', 'manifest_sha256',
                              'executable_sha256', 'model_sha256', 'decoded_sha256', 'rttm_sha256'}
            if (type(runtime) is not dict or set(runtime) not in (
                    runtime_fields, runtime_fields | {'inference_mode'})
                    or runtime['engine'] != 'nemo-diarization'
                    or runtime['protocol'] != 'nemo-speech-diarize/1'
                    or runtime['model_id'] != 'nvidia/Nemotron-3-Diarization'
                    or type(runtime['model_revision']) is not str
                    or re.fullmatch(r'[0-9a-f]{40}|[0-9a-f]{64}', runtime['model_revision']) is None):
                raise ValueError('Invalid retained native diarization identity.')
            if ('inference_mode' in runtime
                    and (type(runtime['inference_mode']) is not str
                         or runtime['inference_mode'] != 'full-attention'
                         or duration > MAX_FULL_ATTENTION_MS)):
                raise ValueError('Invalid retained full-attention diarization mode or duration.')
            for key in ('manifest_sha256', 'executable_sha256', 'model_sha256',
                        'decoded_sha256', 'rttm_sha256'):
                content_hash(runtime[key])
        else:
            raise ValueError('Unsupported speaker annotation mode.')
        content_hash(annotation['sha256'])
    cues = value['cues']
    if type(cues) is not list or len(cues) > MAX_CUES:
        raise ValueError('A subtitle project supports at most 100,000 cues.')
    seen, previous, total = set(), 0, 0
    for cue in cues:
        check_cancelled(cancelled)
        if (type(cue) is not dict or set(cue) != {'id', 'start_ms', 'end_ms', 'text', 'speakers'}
                or type(cue['id']) is not str or not _CUE_ID.fullmatch(cue['id'])
                or cue['id'] in seen):
            raise ValueError('Subtitle cues require distinct stable identities.')
        seen.add(cue['id'])
        start = _integer(cue['start_ms'], previous, timing_end)
        _integer(cue['end_ms'], start, timing_end)
        previous = start
        text = _text(cue['text'], 65536, empty=True, multiline=True)
        total += len(text.encode('utf-8'))
        speakers = cue['speakers']
        if type(speakers) is not list or len(speakers) > 12:
            raise ValueError('A cue supports at most twelve explicit speaker labels.')
        for speaker in speakers:
            _text(speaker, 128)
            if speaker.strip() != speaker or ';' in speaker:
                raise ValueError('Speaker names must be trimmed and contain no semicolons.')
            total += len(speaker.encode('utf-8'))
        if len(set(speakers)) != len(speakers):
            raise ValueError('A cue cannot repeat a speaker label.')
    if total > MAX_TEXT_BYTES:
        raise ValueError('Subtitle text exceeds 8 MiB.')
    # A compact input must not open successfully and then become impossible
    # to save or to place on the undo stack in the application's own format.
    _bytes(value, cancelled=cancelled)
    check_cancelled(cancelled)
    return value


def timed_output_eligible(row):
    """Receipt-only preflight; actual source, timing and text checks remain mandatory."""
    return (row is not None and row.get('format') == 'json'
            and type(row.get('source_indexes')) in (list, tuple)
            and len(row['source_indexes']) == 1
            and type(row.get('bytes')) is int and 0 <= row['bytes'] <= MAX_BYTES)


def from_verified(service, identity, output_relative, *, expected_completion_sha256=None, cancelled=lambda: False):
    """Capture one verified per-recording JSON while holding the existing locks."""
    check_cancelled(cancelled)
    if expected_completion_sha256 is not None:
        content_hash(expected_completion_sha256)
    job = service._job(identity)
    with jobs.project_lock(service.library_root / DIRECTORY), jobs.project_lock(job), \
            jobs.project_lock(job / 'logs', lock_name='.worker-v5.lock'):
        # Settle an interrupted archival under the existing native locks,
        # before completed() can attempt to reacquire the same locks.
        from .transcription_service import _recover_archival
        _recover_archival(job, cancelled=cancelled)
        definition = service.definition(identity, verify_inputs=False, cancelled=cancelled)
        summary = service.completed(identity, cancelled=cancelled)
        if (expected_completion_sha256 is not None and
                summary['completion_sha256'] != expected_completion_sha256):
            raise ValueError('The reviewed transcription changed. Verify the current outputs first.')
        chosen = next((row for row in summary['outputs'] if row['path'] == output_relative), None)
        if chosen is None or chosen['format'] != 'json' or len(chosen['source_indexes']) != 1:
            raise ValueError('Verify and select one per-recording JSON transcript first.')
        if not timed_output_eligible(chosen):
            raise ValueError('Choose a subtitle file of at most 16 MiB.')
        path = Path(summary['results_root']).joinpath(*relative_path(chosen['path']).parts)
        raw = _read(path, cancelled)
        if len(raw) != chosen['bytes'] or sha256(raw).hexdigest() != chosen['sha256']:
            raise ValueError('The verified transcript changed before the editor opened.')
        transcript = _decode(raw, cancelled=cancelled)
        if type(transcript) is not dict or type(transcript.get('segments')) is not list:
            raise ValueError('The selected JSON has no timed transcript segments.')
        duration = _milliseconds(transcript.get('duration'))
        if not 0 <= duration <= MAX_DURATION_MS or len(transcript['segments']) > MAX_CUES:
            raise ValueError('The source duration or cue count exceeds the editor bounds.')
        cues = []
        for index, row in enumerate(transcript['segments']):
            check_cancelled(cancelled)
            if type(row) is not dict:
                raise ValueError('Invalid timed transcript segment.')
            cues.append(dict(id=f'cue-{index + 1:06d}', start_ms=_milliseconds(row.get('start')),
                end_ms=_milliseconds(row.get('end')), text=_text(row.get('text'), 65536,
                empty=True, multiline=True), speakers=[]))
        if (type(transcript.get('text')) is not str or
                ' '.join(transcript['text'].split()) != ' '.join(' '.join(row['text'] for row in cues).split())):
            raise ValueError('The source transcript text differs from its ordered segments.')
        original = definition['inputs'][chosen['source_indexes'][0]]
        source = dict(job_id=identity, run_id=summary['run_id'],
            completion_sha256=summary['completion_sha256'], output_path=chosen['path'],
            output_sha256=chosen['sha256'], input_path=original['path'],
            input_sha256=original['sha256'],
            original_cues_sha256=sha256(_bytes(cues, cancelled=cancelled)).hexdigest())
        project = dict(schema=SCHEMA, id=uuid4().hex, title=definition['title'], source=source,
                       duration_ms=duration, cues=cues, speaker_annotation=None)
        validate_project(project, cancelled=cancelled)
        if service.definition(identity, verify_inputs=False, cancelled=cancelled) != definition:
            raise ValueError('The verified source definition changed while opening the subtitle project.')
        # All stored paths are inert, relative identities. No source path is needed on reopen.
        return project


def load_project(path, *, cancelled=lambda: False):
    raw = _read(path, cancelled)
    return validate_project(_decode(raw, cancelled=cancelled), cancelled=cancelled), sha256(raw).hexdigest()


def save_project(project, path, *, private_root, expected_sha256=None, cancelled=lambda: False):
    """Create a new project or save the exact previously opened project version."""
    validate_project(project, cancelled=cancelled)
    raw = _bytes(project, cancelled=cancelled)
    approval = None
    if expected_sha256 is not None:
        content_hash(expected_sha256)
        existing, observed = load_project(path, cancelled=cancelled)
        if observed != expected_sha256:
            raise ValueError('The subtitle project changed elsewhere. Open that version or save a new copy.')
        if existing['id'] != project['id'] or existing['source'] != project['source']:
            raise ValueError('Save a new copy instead of replacing a different subtitle project or source.')
        approval = capture_export_destination(path, private_root=private_root, cancelled=cancelled)
        if approval.content_sha256 != expected_sha256:
            raise ValueError('The subtitle project changed elsewhere. Open that version or save a new copy.')
    receipt = write_export(path, raw.decode('utf-8'), private_root=private_root,
        require_absent=expected_sha256 is None, approval=approval, cancelled=cancelled)
    return dict(path=str(receipt.path), sha256=sha256(raw).hexdigest(), cleanup_warning=receipt.cleanup_warning)


def revise_cue(project, index, *, text, start_ms, end_ms, speakers):
    validate_project(project)
    _integer(index, 0, len(project['cues']) - 1)
    if type(speakers) not in (list, tuple):
        raise ValueError('Supply speaker labels as a list or tuple of names.')
    result = deepcopy(project)
    result['cues'][index].update(text=text, start_ms=start_ms, end_ms=end_ms, speakers=list(speakers))
    return validate_project(result)


def split_cue(project, index, *, at_ms, text_index):
    """Split at an explicit time and Unicode text position, retaining source identity."""
    validate_project(project)
    _integer(index, 0, len(project['cues']) - 1)
    if len(project['cues']) >= MAX_CUES:
        raise ValueError('A subtitle project supports at most 100,000 cues.')
    cue = project['cues'][index]
    _integer(at_ms, cue['start_ms'] + 1, cue['end_ms'] - 1)
    _integer(text_index, 1, len(cue['text']) - 1)
    before, after = cue['text'][:text_index], cue['text'][text_index:]
    if not before.strip() or not after.strip():
        raise ValueError('Place the text cursor between two nonempty parts of the cue.')
    used = {row['id'] for row in project['cues']}
    identity = next(f'cue-{number:06d}' for number in range(1, MAX_CUES + 1)
                    if f'cue-{number:06d}' not in used)
    result = deepcopy(project)
    first = result['cues'][index]
    second = deepcopy(first)
    first.update(end_ms=at_ms, text=before)
    second.update(id=identity, start_ms=at_ms, text=after)
    result['cues'].insert(index + 1, second)
    # Other valid cues can overlap this interval. Keep their stable IDs and
    # retain chronological order even when the new half belongs on a later page.
    result['cues'].sort(key=lambda row: row['start_ms'])
    return validate_project(result)


def merge_cues(project, index):
    """Merge a cue with the following chronological cue as one reversible edit."""
    validate_project(project)
    _integer(index, 0, len(project['cues']) - 2)
    result = deepcopy(project)
    first, second = result['cues'][index:index + 2]
    first.update(end_ms=max(first['end_ms'], second['end_ms']),
                 text=first['text'] + '\n' + second['text'],
                 speakers=list(dict.fromkeys(first['speakers'] + second['speakers'])))
    del result['cues'][index + 1]
    return validate_project(result)


def find_cue(project, query, *, after=-1, backwards=False):
    validate_project(project)
    _text(query, 1024)
    count = len(project['cues'])
    if type(after) is not int or not -1 <= after < count or type(backwards) is not bool:
        raise ValueError('Choose a current subtitle cue before searching.')
    query = query.casefold()
    # -1 is the unselected sentinel, not the last cue. Start reverse
    # search after the end so the last cue is inspected first.
    if after == -1 and backwards:
        after = count
    for step in range(1, count + 1):
        index = (after + (-step if backwards else step)) % count
        cue = project['cues'][index]
        if query in cue['text'].casefold() or any(query in name.casefold() for name in cue['speakers']):
            return index
    return None


def _observation_digest(value, *, cancelled=lambda: False):
    """Bind the portable interval snapshot independently of JSON field order."""
    digest, count = sha256(), 0
    encoder = json.JSONEncoder(ensure_ascii=False, allow_nan=False, sort_keys=True,
                               separators=(',', ':'))
    for chunk in encoder.iterencode(value):
        check_cancelled(cancelled)
        raw = chunk.encode('utf-8')
        count += len(raw)
        if count > MAX_BYTES:
            raise ValueError('The speaker observation exceeds 16 MiB.')
        digest.update(raw)
    check_cancelled(cancelled)
    return digest.hexdigest()


def _speaker_intervals(value, media_sha256, duration_ms, *, cancelled):
    if (type(value) is not dict or set(value) != {
            'schema', 'role', 'origin', 'media_sha256', 'duration_ms', 'text', 'cues', 'speakers'}
            or value.get('schema') != 'res07-observation-v1'
            or value.get('media_sha256') != media_sha256
            or type(value.get('duration_ms')) is not int
            or value['duration_ms'] != duration_ms
            or value.get('role') != 'hypothesis' or value.get('origin') != 'observed_output'):
        raise ValueError('Choose observed speaker intervals bound to this exact recording and duration.')
    if ((value['text'] is not None and type(value['text']) is not str)
            or (value['cues'] is not None and type(value['cues']) is not list)):
        raise ValueError('Invalid speaker observation annotation fields.')
    _bytes(value, cancelled=cancelled)
    rows = value.get('speakers')
    if type(rows) is not list or len(rows) > MAX_CUES:
        raise ValueError('The speaker observation exceeds its interval limit.')
    groups = {}
    for row in rows:
        check_cancelled(cancelled)
        if type(row) is not dict or set(row) != {'speaker', 'start_ms', 'end_ms'}:
            raise ValueError('Invalid speaker interval.')
        speaker = _text(row['speaker'], 128)
        if speaker.strip() != speaker or ';' in speaker:
            raise ValueError('Invalid speaker label.')
        start = _integer(row['start_ms'], 0, duration_ms - 1)
        end = _integer(row['end_ms'], start + 1, duration_ms)
        groups.setdefault(speaker, []).append((start, end))
        if len(groups) > 12:
            raise ValueError('The speaker observation exceeds twelve labels.')
    return groups


def import_speakers(project, path, *, cancelled=lambda: False):
    """Apply media-bound observation intervals; preserve all speakers in mixed cues.

    The imported labels describe intervals, not person identities or word-level
    alignment. Existing qualification output is accepted as data, not certification.
    """
    validate_project(project, cancelled=cancelled)
    raw = _read(path, cancelled)
    value = _decode(raw, cancelled=cancelled)
    # The local runner emits a report containing its independently bound observation.
    if type(value) is dict and value.get('schema') == 'res07-local-diarization-run-v1':
        if (set(value) != {'schema', 'model', 'manifest_sha256', 'media_sha256', 'duration_ms',
                'rttm_sha256', 'runtime', 'device', 'elapsed_seconds', 'observation', 'inference',
                'quality', 'listening', 'os_network_isolation', 'distribution', 'acceptance'}
                or value['media_sha256'] != project['source']['input_sha256']
                or type(value['duration_ms']) is not int or value['duration_ms'] != project['duration_ms']):
            raise ValueError('The speaker report does not match the selected recording.')
        _bytes(value, cancelled=cancelled)
        value = value.get('observation')
    groups = _speaker_intervals(value, project['source']['input_sha256'],
                                project['duration_ms'], cancelled=cancelled)
    # Merge same-speaker overlaps before constructing searchable union intervals.
    indexed = {}
    for speaker, intervals in groups.items():
        merged = []
        for start, end in sorted(intervals):
            check_cancelled(cancelled)
            if merged and start <= merged[-1][1]:
                merged[-1] = merged[-1][0], max(end, merged[-1][1])
            else:
                merged.append((start, end))
        indexed[speaker] = ([a for a, _ in merged], [b for _, b in merged])
    result = deepcopy(project)
    for cue in result['cues']:
        check_cancelled(cancelled)
        # Each interval is half-open: touching cue boundaries alone is not speech.
        cue['speakers'] = sorted(speaker for speaker, (starts, ends) in indexed.items()
            if cue['start_ms'] < cue['end_ms']
            and bisect_left(starts, cue['end_ms']) > bisect_right(ends, cue['start_ms']))
    result['speaker_annotation'] = dict(sha256=sha256(raw).hexdigest(),
        media_sha256=project['source']['input_sha256'], mode='imported_intervals')
    return validate_project(result, cancelled=cancelled)


def timestamp(milliseconds, *, comma=False):
    _integer(milliseconds, 0, MAX_DURATION_MS)
    hours, remainder = divmod(milliseconds, 3600000)
    minutes, remainder = divmod(remainder, 60000)
    seconds, fraction = divmod(remainder, 1000)
    return f'{hours:02d}:{minutes:02d}:{seconds:02d}{"," if comma else "."}{fraction:03d}'


def parse_timestamp(value):
    if type(value) is not str or not re.fullmatch(r'\d{2,3}:[0-5]\d:[0-5]\d[.,]\d{3}', value):
        raise ValueError('Use hours:minutes:seconds.milliseconds, for example 00:01:23.450.')
    hours, minutes, seconds, fraction = re.split(r'[:.,]', value)
    return _integer(((int(hours) * 60 + int(minutes)) * 60 + int(seconds)) * 1000 + int(fraction),
                    0, MAX_DURATION_MS)


class WebVttTimingError(ValueError):
    """A retained, visible cue cannot be represented as valid WebVTT."""
    def __init__(self, cue_id):
        self.cue_id = cue_id
        super().__init__(f'WebVTT cue {cue_id} has zero duration. Correct its timing before export.')


class SrtTimingError(ValueError):
    """A retained, visible cue cannot be exported with a positive SRT duration."""
    def __init__(self, cue_id):
        self.cue_id = cue_id
        super().__init__(f'SRT cue {cue_id} has zero duration. Correct its timing before export.')


def _require_positive_timing(project, error, *, cancelled):
    for cue in project['cues']:
        check_cancelled(cancelled)
        if cue['start_ms'] == cue['end_ms'] and cue['text'].strip():
            raise error(cue['id'])
    check_cancelled(cancelled)


def require_webvtt_timing(project, *, cancelled=lambda: False):
    """Check a validated project without altering the retained timestamps."""
    _require_positive_timing(project, WebVttTimingError, cancelled=cancelled)


def require_srt_timing(project, *, cancelled=lambda: False):
    """Require positive visible intervals without rewriting retained data."""
    _require_positive_timing(project, SrtTimingError, cancelled=cancelled)


def render(project, format, *, cancelled=lambda: False):
    validate_project(project, cancelled=cancelled)
    if format not in FORMATS:
        raise ValueError('Choose TXT, SRT, VTT or JSON.')
    if format == 'json':
        return _bytes(project, cancelled=cancelled)
    if format == 'vtt':
        require_webvtt_timing(project, cancelled=cancelled)
    elif format == 'srt':
        require_srt_timing(project, cancelled=cancelled)
    raw = bytearray(b'WEBVTT\n\n' if format == 'vtt' else b'')
    number = 0
    for cue in project['cues']:
        check_cancelled(cancelled)
        # TXT has no cue-block grammar. Preserve the user's reviewed paragraph
        # layout there; only timed formats require blank-line normalization.
        text = cue['text'] if format == 'txt' else '\n'.join(
            line for line in cue['text'].splitlines() if line.strip())
        if not text.strip():
            continue
        if cue['speakers']:
            text = '[' + ' + '.join(cue['speakers']) + '] ' + text
        if format == 'txt':
            part = text + '\n'
        else:
            number += 1
            text = escape(text, quote=False)
            part = (f'{number}\n{timestamp(cue["start_ms"], comma=format == "srt")} --> '
                    f'{timestamp(cue["end_ms"], comma=format == "srt")}\n{text}\n\n')
        encoded = part.encode('utf-8')
        if len(raw) + len(encoded) > MAX_BYTES:
            raise ValueError('The rendered subtitle file exceeds 16 MiB.')
        raw.extend(encoded)
    check_cancelled(cancelled)
    return bytes(raw)


def export_project(project, destination, *, private_root, formats=FORMATS, cancelled=lambda: False):
    """Publish an exact edited-format bundle in a new directory, without ASR claims."""
    validate_project(project, cancelled=cancelled)
    if (type(formats) not in (tuple, list) or not formats
            or any(type(name) is not str or name not in FORMATS for name in formats)
            or len(set(formats)) != len(formats)):
        raise ValueError('Choose distinct edited transcript formats.')
    destination = local_path(destination, must_exist=False)
    filename_component(destination.name)
    root = local_path(private_root)
    if destination.is_relative_to(root) or root.is_relative_to(destination):
        raise ValueError('Choose a new export folder outside the private library.')
    parent = jobs.checked_directory(destination.parent)
    parent_identity = jobs.file_identity(parent.stat())[:2]
    if os.path.lexists(destination):
        raise FileExistsError('Choose a new export folder; existing folders are never replaced.')
    # Preserve the existing combined-export WebVTT diagnostic and reject
    # collapsed SRT-only exports before creating any temporary directory.
    if 'vtt' in formats:
        require_webvtt_timing(project, cancelled=cancelled)
    elif 'srt' in formats:
        require_srt_timing(project, cancelled=cancelled)
    stage = Path(mkdtemp(prefix='.subtitle-export-', dir=parent))
    stage_identity = jobs.file_identity(stage.stat())[:2]
    committed = False
    primary = None
    try:
        records = []
        payloads = {f'transcript.{name}': render(project, name, cancelled=cancelled) for name in formats}
        # Always include the editable project, even in a subtitles-only export.
        payloads['subtitle-project.json'] = _bytes(project, cancelled=cancelled)
        for name, raw in payloads.items():
            check_cancelled(cancelled)
            with (stage / name).open('xb') as stream:
                stream.write(raw)
                stream.flush()
                os.fsync(stream.fileno())
            records.append(dict(path=name, bytes=len(raw), sha256=sha256(raw).hexdigest()))
        receipt = dict(schema='carr-edited-transcription-export/1', project_id=project['id'],
            source=project['source'], outputs=records, inference_performed=False,
            speaker_labels=('project_edits_with_native_observation'
                if (project['speaker_annotation'] or {}).get('mode') == 'native_intervals'
                else 'manual_or_imported'), edited=True)
        payloads['edited-export.json'] = _bytes(receipt, cancelled=cancelled)
        check_cancelled(cancelled)
        with (stage / 'edited-export.json').open('xb') as stream:
            stream.write(payloads['edited-export.json'])
            stream.flush()
            os.fsync(stream.fileno())
        def verify_directories():
            check_cancelled(cancelled)
            if (jobs.file_identity(jobs.checked_directory(parent).stat())[:2] != parent_identity
                    or jobs.file_identity(jobs.checked_directory(stage).stat())[:2] != stage_identity):
                raise ValueError('The selected export directory changed.')

        # A directory sync can block. Verify the actual stage after it, not
        # just before it, so changes during the flush cannot be published.
        verify_directories()
        jobs._sync_directory(stage)
        verify_directories()
        for name, expected in payloads.items():
            verify_directories()
            if _read(stage / name, cancelled) != expected:
                raise ValueError('An edited export changed before publication.')
        verify_directories()
        if set(os.listdir(stage)) != set(payloads):
            raise ValueError('Unexpected file in staged edited export.')
        verify_directories()
        publish_directory_no_replace(stage, destination)
        committed = True
        try:
            jobs._sync_directory(parent)
        except OSError as exc:
            from .transcription_exports import PublishedExportError
            raise PublishedExportError(destination) from exc
        return dict(path=str(destination), files=len(payloads), status='complete', edited=True)
    except BaseException as error:
        primary = error
        raise
    finally:
        if not committed:
            try:
                if os.path.lexists(stage):
                    if jobs.file_identity(jobs.checked_directory(stage).stat())[:2] != stage_identity:
                        raise ValueError('The owned subtitle export stage was replaced; preserve it for inspection.')
                    shutil.rmtree(stage)
            except Exception as cleanup_error:
                if primary is None:
                    raise
                primary.add_note('The subtitle export stage cleanup also failed; '
                                 'preserve it for inspection (' + type(cleanup_error).__name__ + ').')
