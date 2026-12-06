"""Bind outputs of the owner's reviewed V4.3 worker to the current job receipt.

This entry point is selected through the existing complete local runtime
manifest. Its sibling supplied_v43.py is prepared privately from the reviewed
source. The worker owns recognition and output formatting.
"""
from argparse import ArgumentParser
from contextlib import contextmanager
from hashlib import sha256
from itertools import zip_longest
import json
import math
import os
from pathlib import Path
import re
import stat
import sys
from tempfile import NamedTemporaryFile, TemporaryDirectory
from threading import RLock
from time import sleep
from types import ModuleType


PROTOCOL = 'supplied-whisper-v43-hardened-1'
PREPARED_SHA256 = '992f88f3442512afb08be9154210a71d0a3200561e6ae46c1c17b9829ad62a08'
FORMATS = ('txt', 'srt', 'vtt', 'json')
OUTPUT_FIELDS = ('output_mode', 'include_headers', *('output_' + name for name in FORMATS))
MAX_RESULT_BYTES = 16 * 1024**2
MAX_JSON_DEPTH = 32
_CHECKPOINT_LOCK = RLock()


def canonical(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(',', ':')).encode('utf-8')


def regular(path):
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
            or getattr(info, 'st_file_attributes', 0) & 0x400):
        raise ValueError('Expected an independent regular file in the local transcription job.')
    return info


def file_identity(info):
    return (info.st_dev, info.st_ino, info.st_mode, info.st_size, info.st_mtime_ns, info.st_nlink)


def unchanged(path, before, stream, opened):
    # On Windows, lstat and fstat can expose different ctime values. Compare
    # ctime only within the same API while matching file identity across both.
    current, after = os.fstat(stream.fileno()), regular(path)
    return (file_identity(before) == file_identity(opened) == file_identity(current) == file_identity(after)
            and before.st_ctime_ns == after.st_ctime_ns and opened.st_ctime_ns == current.st_ctime_ns)


@contextmanager
def admitted_reader(path, before):
    # The standalone bridge cannot import the product package. Match its
    # descriptor-first admission: a substituted FIFO must not block opening
    # on POSIX, and no bytes may be read from a mismatched descriptor.
    def opener(name, flags):
        return os.open(name, flags | getattr(os, 'O_NONBLOCK', 0)
                       | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_BINARY', 0))

    with open(path, 'rb', opener=opener) as stream:
        opened = os.fstat(stream.fileno())
        if (file_identity(opened) != file_identity(before)
                or getattr(opened, 'st_file_attributes', 0) & 0x400):
            raise ValueError('A transcription input changed before reading.')
        yield stream, opened


def bounded_bytes(path, maximum):
    before = regular(path)
    if before.st_size > maximum:
        raise ValueError('A transcription record exceeds its byte allowance.')
    with admitted_reader(path, before) as (stream, opened):
        raw = stream.read(maximum + 1)
        if len(raw) != before.st_size or not unchanged(path, before, stream, opened):
            raise ValueError('A transcription record changed while being read.')
    return raw


def _checkpoint_parent(path):
    info = path.lstat()
    if (not stat.S_ISDIR(info.st_mode) or getattr(info, 'st_file_attributes', 0) & 0x400
            or path.resolve(strict=True) != path.absolute()):
        raise ValueError('A transcription checkpoint needs its ordinary local parent.')
    return info.st_dev, info.st_ino


def _checkpoint_binding(path):
    try:
        info = regular(path)
    except FileNotFoundError:
        return None
    return file_identity(info), info.st_ctime_ns


def _checkpoint_target(path):
    # Windows timestamps can remain unchanged across equal-length writes.
    # Bind the original destination's bytes as well as its file metadata.
    before = _checkpoint_binding(path)
    if before is None:
        return None
    digest = sha256(bounded_bytes(path, MAX_RESULT_BYTES)).hexdigest()
    if _checkpoint_binding(path) != before:
        raise ValueError('A transcription checkpoint changed while capturing its destination.')
    return before, digest


def publish_json(path, value):
    # Parallel supplied-worker callbacks must not race each other while a
    # previous status is waiting for a Windows reader to release it.
    with _CHECKPOINT_LOCK:
        return _publish_json(path, value)


def _publish_json(path, value):
    encoded = canonical(value)
    parent = _checkpoint_parent(path.parent)
    previous = _checkpoint_target(path)
    stage = None
    owned = None
    published = False
    try:
        with NamedTemporaryFile(dir=path.parent, prefix='.checkpoint-', delete=False) as stream:
            stage = Path(stream.name)
            created = os.fstat(stream.fileno())
            # Retain the identity of our own stage even if writing fails.
            owned = created.st_dev, created.st_ino
            stream.write(encoded)
            stream.flush()
            os.fsync(stream.fileno())
            written = os.fstat(stream.fileno())
        captured = _checkpoint_binding(stage)
        if captured is None or captured[0] != file_identity(written):
            raise ValueError('The staged transcription checkpoint changed after writing.')
        # A concurrent Windows progress reader can briefly hold the old file.
        # Retry only while the original parent, stage and destination remain
        # bound. Never overwrite another writer's checkpoint on a later retry.
        delays = iter((0.01, 0.02, 0.04, 0.08, 0.16, 0.32))
        while True:
            if (_checkpoint_parent(path.parent) != parent
                    or _checkpoint_binding(stage) != captured
                    or bounded_bytes(stage, len(encoded)) != encoded
                    or _checkpoint_binding(stage) != captured
                    or _checkpoint_target(path) != previous
                    or _checkpoint_parent(path.parent) != parent):
                raise ValueError('A transcription checkpoint changed before publication.')
            try:
                os.replace(stage, path)
                published = True
                break
            except PermissionError as exc:
                delay = next(delays, None)
                if getattr(exc, 'winerror', None) not in (5, 32, 33) or delay is None:
                    raise
                sleep(delay)
    finally:
        # Do not unlink a replacement stage or a path in a replaced parent.
        # An abandoned foreign file is safer than deleting someone else's data.
        if not published and stage is not None and owned is not None:
            try:
                if _checkpoint_parent(path.parent) == parent:
                    info = regular(stage)
                    if (info.st_dev, info.st_ino) == owned:
                        stage.unlink()
            except (OSError, ValueError):
                pass
    return sha256(encoded).hexdigest()


def stop_requested(job):
    try:
        marker = regular(job / 'stop.flag')
    except FileNotFoundError:
        return False
    if marker.st_size != 0:
        raise ValueError('The transcription stop marker must be empty.')
    return True


def ensure_active(job):
    if stop_requested(job):
        raise InterruptedError('Transcription stopped.')


def verify_input(row, job):
    ensure_active(job)
    target, root = Path(row['path']), Path(row['root'])
    relative = Path(row['relative'])
    if (relative.is_absolute() or '..' in relative.parts or target != root / relative
            or not root.is_relative_to(job / 'inputs') or target.resolve(strict=True) != target):
        raise ValueError('A selected input is outside its retained job.')
    before = regular(target)
    if before.st_size != row['bytes'] or not 0 < before.st_size <= 32 * 1024**3:
        raise ValueError('A retained input differs from its selection.')
    checksum, count = sha256(), 0
    ensure_active(job)
    with admitted_reader(target, before) as (stream, opened):
        ensure_active(job)
        while True:
            block = stream.read(1024**2)
            ensure_active(job)
            if not block:
                break
            count += len(block)
            if count > before.st_size:
                raise ValueError('A retained input grew during verification.')
            checksum.update(block)
        if count != before.st_size or not unchanged(target, before, stream, opened):
            raise ValueError('A retained input changed while being checked.')
    if checksum.hexdigest() != row['sha256']:
        raise ValueError('A retained input does not match its selected bytes.')
    ensure_active(job)
    return before


def verify_snapshot(path, before):
    # These are lstat snapshots, not a cross-API comparison of Windows ctime.
    after = regular(path)
    if (path.resolve(strict=True) != path or file_identity(before) != file_identity(after)
            or before.st_ctime_ns != after.st_ctime_ns):
        raise ValueError('A verified transcription artifact changed before completion.')


def attach_local_boundary(job, stage):
    os.environ.update(TEMP=str(stage), TMP=str(stage), TMPDIR=str(stage),
        HF_HOME=str(stage / 'hf-cache'), HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1',
        HF_HUB_DISABLE_TELEMETRY='1', DO_NOT_TRACK='1', OMP_NUM_THREADS='1',
        OMP_THREAD_LIMIT='1', OPENBLAS_NUM_THREADS='1', MKL_NUM_THREADS='1')

    def guard_direct_mutation(value, dir_fd=None, *, namespace=False):
        # CPython audit events are a best-effort guard, not a filesystem sandbox.
        # A relative name with an explicit directory descriptor cannot be
        # resolved portably here (including shutil.rmtree's private cleanup).
        if not isinstance(value, (str, bytes)):
            return
        path = Path(os.fsdecode(value))
        if dir_fd not in (None, -1) and not path.is_absolute():
            return
        # Namespace operations change the final directory entry, not a
        # symlink's target. Resolve the parent but permit private link cleanup.
        if namespace and path.name not in ('', '..'):
            path = path.parent.resolve() / path.name
        else:
            path = path.resolve()
        if not path.is_relative_to(stage) and not path.is_relative_to(job):
            raise PermissionError('Local transcription writes only to its private job.')
        if (path == job or path.is_relative_to(job / 'inputs')
                or path in (job / 'job.json', job / 'job_config.json')):
            raise PermissionError('A transcription worker cannot change a retained source or job definition.')

    def audit(event, args):
        if event in ('socket.connect', 'socket.connect_ex', 'socket.getaddrinfo', 'socket.bind',
                     'socket.sendto', 'socket.gethostbyname', 'socket.gethostbyaddr',
                     'socket.getnameinfo', 'urllib.Request', 'subprocess.Popen', 'os.system', 'os.posix_spawn'):
            raise PermissionError('Local transcription denies network and child commands.')
        if event == 'open' and args and isinstance(args[0], (str, bytes)):
            mode, flags = args[1:3]
            writing = (isinstance(mode, str) and any(c in mode for c in 'wax+')) or (
                isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC))
            if writing:
                path = Path(os.fsdecode(args[0])).resolve()
                if not path.is_relative_to(stage) and not path.is_relative_to(job):
                    raise PermissionError('Local transcription writes only to its private job.')
                if path.is_relative_to(job / 'inputs') or path in (job / 'job.json', job / 'job_config.json'):
                    raise PermissionError('A transcription worker cannot change a retained source or job definition.')
        elif event in ('os.remove', 'os.rmdir'):
            guard_direct_mutation(args[0], args[1], namespace=True)
        elif event == 'os.mkdir':
            guard_direct_mutation(args[0], args[2], namespace=True)
        elif event == 'os.rename':
            guard_direct_mutation(args[0], args[2], namespace=True)
            guard_direct_mutation(args[1], args[3], namespace=True)
        elif event == 'os.link':
            # A hard link can expose retained bytes through an otherwise
            # writable path; check the source as well as the new entry.
            guard_direct_mutation(args[0], args[2])
            guard_direct_mutation(args[1], args[3], namespace=True)
        elif event == 'os.symlink':
            guard_direct_mutation(args[1], args[2], namespace=True)
        elif event == 'os.truncate':
            guard_direct_mutation(args[0])
        elif event == 'os.chmod':
            guard_direct_mutation(args[0], args[2])
        elif event == 'os.utime':
            guard_direct_mutation(args[0], args[3])
    sys.addaudithook(audit)


def strict_worker_json(data, *, check_active=None):
    """Admit bounded, unambiguous UTF-8 JSON objects from the supplied worker."""
    if check_active is not None:
        check_active()
    if len(data) > MAX_RESULT_BYTES:
        raise ValueError('A supplied transcription record exceeds its byte allowance.')
    # Match the saved subtitle JSON depth contract. This standalone bridge
    # cannot import the product package in its reviewed private runtime.
    depth, quoted, escaped = 0, False, False
    for index, byte in enumerate(data):
        if check_active is not None and index % 65536 == 0:
            check_active()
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
            if depth > MAX_JSON_DEPTH:
                raise ValueError('The supplied transcription JSON is nested too deeply.')
        elif byte in (93, 125):
            depth -= 1
    if check_active is not None:
        check_active()

    def unique_pairs(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError('Duplicate key in a supplied transcription record.')
            result[key] = value
        return result

    try:
        value = json.loads(data.decode('utf-8'), object_pairs_hook=unique_pairs)
        if not isinstance(value, dict):
            raise ValueError('Expected a supplied transcription object.')
        # Reject non-finite numbers and lone surrogates, including unused fields.
        canonical(value)
    except RecursionError:
        raise ValueError('The supplied transcription JSON is nested too deeply.') from None
    if check_active is not None:
        check_active()
    return value


def verify_vtt_cue_durations(text, check_active):
    """Check serialized cue times independently of the supplied formatter.

    Positive float intervals can collapse during millisecond formatting. The
    worker's own expected bytes cannot independently establish valid cue times.
    Only inspect the timing line, not timing-shaped lines in the cue payload.
    """
    stamp = r'(?:[0-9]{2,}:)?[0-5][0-9]:[0-5][0-9]\.[0-9]{3}'
    timing = re.compile(rf'({stamp})[ \t]+-->[ \t]+({stamp})(?:[ \t]+[^\n]*)?')

    def milliseconds(value):
        parts = value.split(':')
        seconds, fraction = parts[-1].split('.')
        hours = int(parts[0]) if len(parts) == 3 else 0
        return ((hours * 60 + int(parts[-2])) * 60 + int(seconds)) * 1000 + int(fraction)

    check_active()
    cue_line = None
    header = True
    for index, match in enumerate(re.finditer(r'[^\n]*\n|[^\n]+$', text)):
        if index % 64 == 0:
            check_active()
        line = match.group().rstrip('\n')
        if index == 0:
            if not re.fullmatch(r'WEBVTT(?:[ \t][^\n]*)?', line):
                raise ValueError('Invalid supplied WebVTT header.')
            continue
        if not line:
            if cue_line == 'identifier':
                raise ValueError('Invalid supplied WebVTT cue timing.')
            header = False
            cue_line = None
            continue
        if header:
            raise ValueError('Missing supplied WebVTT header separator.')
        if cue_line == 'payload':
            continue
        times = timing.fullmatch(line)
        if times is None:
            if cue_line is None and '-->' not in line:
                cue_line = 'identifier'
                continue
            raise ValueError('Invalid supplied WebVTT cue timing.')
        if milliseconds(times[2]) <= milliseconds(times[1]):
            raise ValueError('A supplied WebVTT cue has nonpositive serialized duration.')
        cue_line = 'payload'
    if cue_line == 'identifier' or not text:
        raise ValueError('Invalid supplied WebVTT cue timing.')
    check_active()


def verify_srt_cue_durations(text, check_active):
    """Independently check the supplied plain SRT serialization, not its payload."""
    stamp = r'[0-9]{2,}:[0-5][0-9]:[0-5][0-9],[0-9]{3}'
    timing = re.compile(rf'({stamp})[ \t]+-->[ \t]+({stamp})')

    def milliseconds(value):
        hours, minutes, seconds = value.split(':')
        seconds, fraction = seconds.split(',')
        return ((int(hours) * 60 + int(minutes)) * 60 + int(seconds)) * 1000 + int(fraction)

    check_active()
    cue_line = 'identifier'
    for index, match in enumerate(re.finditer(r'[^\n]*\n|[^\n]+(value):
    if type(value) not in (int, float):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def verified_segments(meta, settings, *, check_active=None):
    if check_active is not None:
        check_active()
    detected, duration = meta.get('detected_language'), meta.get('duration')
    language = settings['language']
    # Match the existing archived-transcription 30-day timestamp ceiling.
    if (not isinstance(detected, str) or not re.fullmatch('[a-z]{2,3}', detected)
            or (language != 'auto' and language != detected)
            or not finite_number(duration) or not 0 <= duration <= 30 * 86400):
        raise ValueError('The supplied worker did not report a usable language and duration.')
    segments = meta.get('segments')
    if not isinstance(segments, list):
        raise ValueError('Invalid supplied transcript segment list.')
    if len(segments) > 100000:
        raise ValueError('The supplied transcript has too many time segments.')
    last = 0
    for index, segment in enumerate(segments):
        if check_active is not None and index % 64 == 0:
            check_active()
        if not isinstance(segment, dict):
            raise ValueError('Invalid supplied transcript segment.')
        start, end, text = segment.get('start'), segment.get('end'), segment.get('text')
        if (any(not finite_number(value) for value in (start, end))
                or not last <= start <= end <= min(duration + 1, 30 * 86400)
                or not isinstance(text, str)):
            raise ValueError('Invalid supplied transcript timing.')
        last = start
    if check_active is not None:
        check_active()
    return segments


def verify_segment_text(text, segments, check_active):
    """Apply the same whitespace-only identity as independent qualification.

    Compare token streams without materializing another whole transcript or
    retaining a batch of normalized text. Punctuation, case and order remain
    exact; an empty recognition cannot hide nonempty timed segments.
    """
    def segment_tokens():
        for segment in segments:
            check_active()
            for match in re.finditer(r'\S+', segment['text']):
                yield match.group()

    reference = (match.group() for match in re.finditer(r'\S+', text))
    check_active()
    for index, (expected, observed) in enumerate(zip_longest(reference, segment_tokens())):
        if index % 64 == 0:
            check_active()
        if expected != observed:
            raise ValueError('The supplied transcript text differs from its ordered segments.')
    check_active()


def execute_verified_source(source, data):
    # Match runpy.run_path's temporary module and argv context without reopening
    # the script after its bytes have passed the manifest hash check.
    name = 'resonance_private_v43'
    module = ModuleType(name)
    module.__file__ = str(source)
    module.__package__ = ''
    module.__cached__ = None
    previous = sys.modules.get(name)
    argv = sys.argv[:]
    sys.modules[name] = module
    try:
        sys.argv[:] = [str(source), *argv[1:]]
        exec(compile(data, str(source), 'exec', dont_inherit=True), module.__dict__)
        return dict(module.__dict__)
    finally:
        sys.argv[:] = argv
        if previous is None:
            sys.modules.pop(name, None)
        else:
            sys.modules[name] = previous


def checked_output_bytes(path, expected_sha256):
    data = bounded_bytes(path, MAX_RESULT_BYTES)
    if sha256(data).hexdigest() != expected_sha256:
        raise ValueError('A supplied transcript changed after format verification.')
    return data


def selected_outputs(worker, supplied, items, settings, groups, job):
    selected = {}
    grouped = {name: _GroupedTextExpectation() for name in groups} if (
        settings['output_txt'] and settings['output_mode'] == 'one_per_folder') else {}
    whole = _GroupedTextExpectation() if (
        settings['output_txt'] and settings['output_mode'] == 'one_whole_job') else None
    for index, item in enumerate(items):
        ensure_active(job)
        path = worker.meta_path(item)
        meta = strict_worker_json(bounded_bytes(path, MAX_RESULT_BYTES),
                                  check_active=lambda: ensure_active(job))
        if (meta.get('source') != item['path'] or meta.get('relative') != item['relative']
                or meta.get('group') != item['group'] or canonical(meta.get('settings')) != canonical(settings)
                or meta.get('selected_language') != settings['language']
                or meta.get('v43_attempt') != 'original'
                or type(meta.get('v43_attempt_no')) is not int or meta.get('v43_attempt_no') != 1
                or not isinstance(meta.get('segments'), list) or not isinstance(meta.get('text'), str)):
            raise ValueError('The supplied transcript does not match its original input and selected settings.')
        segments = verified_segments(meta, settings, check_active=lambda: ensure_active(job))
        verify_segment_text(meta['text'], segments, lambda: ensure_active(job))
        text = supplied['normalize_text'](meta['text'])
        if whole is not None:
            whole.add(text, item, settings, whole=True)
        elif grouped:
            grouped[item['group']].add(text, item, settings, whole=False)
        base = worker.output_base(item)
        for format in FORMATS:
            if settings['output_' + format] and (format != 'txt' or settings['output_mode'] == 'separate'):
                target = base.with_suffix('.' + format)
                if target in selected:
                    raise ValueError('Two audio inputs resolved to the same transcript filename.')
                if format == 'txt':
                    if not text and not target.exists():
                        target.touch(exist_ok=False)
                    expected = text + ('\n' if text else '')
                elif format == 'json':
                    expected = None
                else:
                    expected = supplied['segments_to_' + format](segments)
                data = bounded_bytes(target, MAX_RESULT_BYTES)
                if format == 'json' and canonical(strict_worker_json(
                        data, check_active=lambda: ensure_active(job))) != canonical(meta):
                    raise ValueError('A supplied JSON export differs from its checked transcript.')
                if expected is not None and decode_text(data) != expected:
                    raise ValueError('A supplied transcript export differs from its checked segments.')
                if format == 'srt':
                    verify_srt_cue_durations(decode_text(data), lambda: ensure_active(job))
                if format == 'vtt':
                    verify_vtt_cue_durations(decode_text(data), lambda: ensure_active(job))
                selected[target] = ([index], sha256(data).hexdigest())
    if settings['output_txt'] and settings['output_mode'] == 'one_per_folder':
        for name, indices in groups.items():
            target = worker.results_dir / (name + '.txt')
            checksum = grouped[name].verify(target, job)
            selected[target] = (indices, checksum)
    if settings['output_txt'] and settings['output_mode'] == 'one_whole_job':
        target, indices = worker.results_dir / 'ALL_TRANSCRIPTS.txt', list(range(len(items)))
        checksum = whole.verify(target, job)
        selected[target] = (indices, checksum)
    return selected


def decode_text(data):
    return data.decode('utf-8').replace('\r\n', '\n')


class _GroupedTextExpectation:
    """Hash the old join/strip contract without retaining all source texts."""

    def __init__(self):
        self._running = sha256()
        self._trimmed = self._running.copy()
        self._size = self._trimmed_size = 0
        self._has_parts = False

    def add(self, text, item, settings, *, whole):
        if not text:
            return
        if settings['include_headers']:
            title = (item['group'] + ' / ' if whole else '') + item['relative']
            text = '### ' + title + '\n' + text
        chunk = ('\n\n' if self._has_parts else '') + text
        self._has_parts = True
        if not self._trimmed_size:
            chunk = chunk.lstrip()
        head = chunk.rstrip()
        if head:
            data = head.encode('utf-8')
            self._size += len(data)
            if self._size + 1 > MAX_RESULT_BYTES:
                raise ValueError('A grouped transcription exceeds its byte allowance.')
            self._running.update(data)
            self._trimmed = self._running.copy()
            self._trimmed_size = self._size
        # Preserve internal whitespace if another nonblank part follows, but
        # exclude it from the final digest if it remains trailing whitespace.
        tail = chunk[len(head):].encode('utf-8')
        self._running.update(tail)
        self._size += len(tail)

    def verify(self, path, job):
        ensure_active(job)
        expected = self._trimmed.copy()
        if self._has_parts:
            expected.update(b'\n')
        data = bounded_bytes(path, MAX_RESULT_BYTES)
        actual = data.decode('utf-8').replace('\r\n', '\n').encode('utf-8')
        if (len(actual) != self._trimmed_size + int(self._has_parts)
                or sha256(actual).digest() != expected.digest()):
            raise ValueError('The grouped transcript differs from its checked inputs.')
        ensure_active(job)
        return sha256(data).hexdigest()


def run(job):
    config_path = job / 'job_config.json'
    raw = bounded_bytes(config_path, MAX_RESULT_BYTES)
    config = strict_worker_json(raw, check_active=lambda: ensure_active(job))
    run_id = config['run_id']
    if not re.fullmatch('[0-9a-f]{32}', run_id):
        raise ValueError('The transcription run ID is invalid.')
    source = Path(__file__).resolve().with_name('supplied_v43.py')
    source_bytes = bounded_bytes(source, 512 * 1024)
    if sha256(source_bytes).hexdigest() != PREPARED_SHA256:
        raise ValueError('The private V4.3 source is not the exact reviewed preparation.')
    settings, inputs = config['settings'], config['inputs']
    if not 1 <= len(inputs) <= 1000:
        raise ValueError('The transcription selection is empty or too large.')
    result_root = Path(config['results_root'])
    if result_root != job / 'results' or result_root.resolve(strict=True) != result_root:
        raise ValueError('Choose the results folder owned by the current job.')
    manifest_bytes = bounded_bytes(Path(config['runtime_manifest']), 16 * 1024**2)
    if sha256(manifest_bytes).hexdigest() != config['runtime_manifest_sha256']:
        raise ValueError('The reviewed transcription runtime changed.')
    manifest = strict_worker_json(manifest_bytes, check_active=lambda: ensure_active(job))
    prefix = manifest['settings']['models_dir'] + '/' + settings['model'] + '/'
    model_files = {name[len(prefix):]: value for name, value in manifest['files'].items() if name.startswith(prefix)}
    model_digest = sha256(canonical(model_files)).hexdigest()

    group_labels, groups, items = {}, {}, []
    input_snapshots = []
    for index, row in enumerate(inputs):
        input_snapshots.append((Path(row['path']), verify_input(row, job)))
        label = group_labels.setdefault(row['root'], f'input-{len(group_labels) + 1:04d}')
        groups.setdefault(label, []).append(index)
        items.append(dict(path=row['path'], root=row['root'], group=label, relative=row['relative']))

    with TemporaryDirectory(prefix='resonance-v43-') as directory:
        stage = Path(directory).resolve()
        attach_local_boundary(job, stage)
        supplied = execute_verified_source(source, source_bytes)
        publish_json(stage / 'job_config.json', dict(config, results_root=str(stage / 'results')))
        worker = supplied['Worker'](stage)
        worker.get_settings = lambda: dict(settings)
        worker.discover = lambda: list(items)
        worker.pause_flag, worker.stop_flag = job / 'pause.flag', job / 'stop.flag'
        original_status = worker.status

        def status(state):
            original_status(state)
            publish_json(job / 'job_status.json', {
                'protocol': PROTOCOL, 'run_id': run_id, 'state': 'paused' if state == 'paused' else 'running',
                'done': worker.done, 'total': len(items),
            })
        worker.status = status
        worker.run()
        ensure_active(job)
        final = strict_worker_json(bounded_bytes(worker.status_file, 1024**2),
                                   check_active=lambda: ensure_active(job))
        counts = {'done': len(items), 'total': len(items), 'failed': 0, 'active_count': 0}
        if (final.get('state') != 'завершено'
                or any(type(final.get(name)) is not int or final[name] != value
                       for name, value in counts.items())):
            raise RuntimeError('The supplied worker did not complete every requested input.')
        selected = selected_outputs(worker, supplied, items, settings, groups, job)
        for path, before in input_snapshots:
            ensure_active(job)
            verify_snapshot(path, before)
        if bounded_bytes(config_path, MAX_RESULT_BYTES) != raw:
            raise ValueError('The transcription selection changed during the current run.')
        if bounded_bytes(Path(config['runtime_manifest']), MAX_RESULT_BYTES) != manifest_bytes:
            raise ValueError('The reviewed transcription runtime changed during the current run.')
        ensure_active(job)

        published = result_root / run_id
        published.mkdir(mode=0o700)
        records, output_snapshots = [], []
        for path, (indices, checksum) in sorted(selected.items()):
            ensure_active(job)
            relative = path.relative_to(worker.results_dir)
            data = checked_output_bytes(path, checksum)
            target = published / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open('xb') as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            output_snapshots.append((target, regular(target)))
            records.append(dict(path=relative.as_posix(), format=target.suffix[1:],
                                source_indexes=indices, bytes=len(data), sha256=sha256(data).hexdigest()))
        # Keep the second full source verification after copying outputs, not
        # before it. This closes the copy window without a third large-audio scan.
        for row, (path, before) in zip(inputs, input_snapshots):
            verify_input(row, job)
            verify_snapshot(path, before)
        for record, (target, before) in zip(records, output_snapshots):
            ensure_active(job)
            checked_output_bytes(target, record['sha256'])
            verify_snapshot(target, before)
        payload = dict(run_id=run_id, job_root=str(job), job_config_sha256=sha256(raw).hexdigest(),
            results_root=str(published), output_settings={name: settings[name] for name in OUTPUT_FIELDS},
            inputs=[dict(row, effective_settings=settings, model_sha256=model_digest,
                         runtime_sha256=config['runtime_manifest_sha256']) for row in inputs],
            outputs=records)
        ensure_active(job)
        if bounded_bytes(Path(config['runtime_manifest']), MAX_RESULT_BYTES) != manifest_bytes:
            raise ValueError('The reviewed transcription runtime changed before completion publication.')
        ensure_active(job)
        if bounded_bytes(config_path, MAX_RESULT_BYTES) != raw:
            raise ValueError('The transcription selection changed before completion publication.')
        for path, before in (*input_snapshots, *output_snapshots):
            ensure_active(job)
            verify_snapshot(path, before)
        ensure_active(job)
        checksum = publish_json(job / 'logs/completion-v1.json', {
            'schema': PROTOCOL, 'payload': payload, 'sha256': sha256(canonical(payload)).hexdigest()})
        publish_json(job / 'job_status.json', {
            'protocol': PROTOCOL, 'run_id': run_id, 'state': 'completed',
            'done': len(items), 'total': len(items), 'completion_sha256': checksum})


def main():
    parser = ArgumentParser(description='Reviewed private V4.3 worker receipt bridge')
    parser.add_argument('--job-dir', type=Path, required=True)
    args = parser.parse_args()
    job = args.job_dir.resolve(strict=True)
    try:
        run(job)
    except InterruptedError:
        if not stop_requested(job):
            raise
        return 130
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
, text)):
        if index % 64 == 0:
            check_active()
        line = match.group().rstrip('\n')
        if not line:
            if cue_line == 'timing':
                raise ValueError('Missing supplied SubRip cue timing.')
            cue_line = 'identifier'
            continue
        if cue_line == 'payload':
            continue
        if cue_line == 'identifier':
            if not re.fullmatch(r'[0-9]+', line):
                raise ValueError('Invalid supplied SubRip cue identifier.')
            cue_line = 'timing'
            continue
        times = timing.fullmatch(line)
        if times is None:
            raise ValueError('Invalid supplied SubRip cue timing.')
        if milliseconds(times[2]) <= milliseconds(times[1]):
            raise ValueError('A supplied SubRip cue has nonpositive serialized duration.')
        cue_line = 'payload'
    if cue_line == 'timing':
        raise ValueError('Missing supplied SubRip cue timing.')
    check_active()


def finite_number(value):
    if type(value) not in (int, float):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def verified_segments(meta, settings, *, check_active=None):
    if check_active is not None:
        check_active()
    detected, duration = meta.get('detected_language'), meta.get('duration')
    language = settings['language']
    # Match the existing archived-transcription 30-day timestamp ceiling.
    if (not isinstance(detected, str) or not re.fullmatch('[a-z]{2,3}', detected)
            or (language != 'auto' and language != detected)
            or not finite_number(duration) or not 0 <= duration <= 30 * 86400):
        raise ValueError('The supplied worker did not report a usable language and duration.')
    segments = meta.get('segments')
    if not isinstance(segments, list):
        raise ValueError('Invalid supplied transcript segment list.')
    if len(segments) > 100000:
        raise ValueError('The supplied transcript has too many time segments.')
    last = 0
    for index, segment in enumerate(segments):
        if check_active is not None and index % 64 == 0:
            check_active()
        if not isinstance(segment, dict):
            raise ValueError('Invalid supplied transcript segment.')
        start, end, text = segment.get('start'), segment.get('end'), segment.get('text')
        if (any(not finite_number(value) for value in (start, end))
                or not last <= start <= end <= min(duration + 1, 30 * 86400)
                or not isinstance(text, str)):
            raise ValueError('Invalid supplied transcript timing.')
        last = start
    if check_active is not None:
        check_active()
    return segments


def verify_segment_text(text, segments, check_active):
    """Apply the same whitespace-only identity as independent qualification.

    Compare token streams without materializing another whole transcript or
    retaining a batch of normalized text. Punctuation, case and order remain
    exact; an empty recognition cannot hide nonempty timed segments.
    """
    def segment_tokens():
        for segment in segments:
            check_active()
            for match in re.finditer(r'\S+', segment['text']):
                yield match.group()

    reference = (match.group() for match in re.finditer(r'\S+', text))
    check_active()
    for index, (expected, observed) in enumerate(zip_longest(reference, segment_tokens())):
        if index % 64 == 0:
            check_active()
        if expected != observed:
            raise ValueError('The supplied transcript text differs from its ordered segments.')
    check_active()


def execute_verified_source(source, data):
    # Match runpy.run_path's temporary module and argv context without reopening
    # the script after its bytes have passed the manifest hash check.
    name = 'resonance_private_v43'
    module = ModuleType(name)
    module.__file__ = str(source)
    module.__package__ = ''
    module.__cached__ = None
    previous = sys.modules.get(name)
    argv = sys.argv[:]
    sys.modules[name] = module
    try:
        sys.argv[:] = [str(source), *argv[1:]]
        exec(compile(data, str(source), 'exec', dont_inherit=True), module.__dict__)
        return dict(module.__dict__)
    finally:
        sys.argv[:] = argv
        if previous is None:
            sys.modules.pop(name, None)
        else:
            sys.modules[name] = previous


def checked_output_bytes(path, expected_sha256):
    data = bounded_bytes(path, MAX_RESULT_BYTES)
    if sha256(data).hexdigest() != expected_sha256:
        raise ValueError('A supplied transcript changed after format verification.')
    return data


def selected_outputs(worker, supplied, items, settings, groups, job):
    selected = {}
    grouped = {name: _GroupedTextExpectation() for name in groups} if (
        settings['output_txt'] and settings['output_mode'] == 'one_per_folder') else {}
    whole = _GroupedTextExpectation() if (
        settings['output_txt'] and settings['output_mode'] == 'one_whole_job') else None
    for index, item in enumerate(items):
        ensure_active(job)
        path = worker.meta_path(item)
        meta = strict_worker_json(bounded_bytes(path, MAX_RESULT_BYTES),
                                  check_active=lambda: ensure_active(job))
        if (meta.get('source') != item['path'] or meta.get('relative') != item['relative']
                or meta.get('group') != item['group'] or canonical(meta.get('settings')) != canonical(settings)
                or meta.get('selected_language') != settings['language']
                or meta.get('v43_attempt') != 'original'
                or type(meta.get('v43_attempt_no')) is not int or meta.get('v43_attempt_no') != 1
                or not isinstance(meta.get('segments'), list) or not isinstance(meta.get('text'), str)):
            raise ValueError('The supplied transcript does not match its original input and selected settings.')
        segments = verified_segments(meta, settings, check_active=lambda: ensure_active(job))
        verify_segment_text(meta['text'], segments, lambda: ensure_active(job))
        text = supplied['normalize_text'](meta['text'])
        if whole is not None:
            whole.add(text, item, settings, whole=True)
        elif grouped:
            grouped[item['group']].add(text, item, settings, whole=False)
        base = worker.output_base(item)
        for format in FORMATS:
            if settings['output_' + format] and (format != 'txt' or settings['output_mode'] == 'separate'):
                target = base.with_suffix('.' + format)
                if target in selected:
                    raise ValueError('Two audio inputs resolved to the same transcript filename.')
                if format == 'txt':
                    if not text and not target.exists():
                        target.touch(exist_ok=False)
                    expected = text + ('\n' if text else '')
                elif format == 'json':
                    expected = None
                else:
                    expected = supplied['segments_to_' + format](segments)
                data = bounded_bytes(target, MAX_RESULT_BYTES)
                if format == 'json' and canonical(strict_worker_json(
                        data, check_active=lambda: ensure_active(job))) != canonical(meta):
                    raise ValueError('A supplied JSON export differs from its checked transcript.')
                if expected is not None and decode_text(data) != expected:
                    raise ValueError('A supplied transcript export differs from its checked segments.')
                if format == 'vtt':
                    verify_vtt_cue_durations(decode_text(data), lambda: ensure_active(job))
                selected[target] = ([index], sha256(data).hexdigest())
    if settings['output_txt'] and settings['output_mode'] == 'one_per_folder':
        for name, indices in groups.items():
            target = worker.results_dir / (name + '.txt')
            checksum = grouped[name].verify(target, job)
            selected[target] = (indices, checksum)
    if settings['output_txt'] and settings['output_mode'] == 'one_whole_job':
        target, indices = worker.results_dir / 'ALL_TRANSCRIPTS.txt', list(range(len(items)))
        checksum = whole.verify(target, job)
        selected[target] = (indices, checksum)
    return selected


def decode_text(data):
    return data.decode('utf-8').replace('\r\n', '\n')


class _GroupedTextExpectation:
    """Hash the old join/strip contract without retaining all source texts."""

    def __init__(self):
        self._running = sha256()
        self._trimmed = self._running.copy()
        self._size = self._trimmed_size = 0
        self._has_parts = False

    def add(self, text, item, settings, *, whole):
        if not text:
            return
        if settings['include_headers']:
            title = (item['group'] + ' / ' if whole else '') + item['relative']
            text = '### ' + title + '\n' + text
        chunk = ('\n\n' if self._has_parts else '') + text
        self._has_parts = True
        if not self._trimmed_size:
            chunk = chunk.lstrip()
        head = chunk.rstrip()
        if head:
            data = head.encode('utf-8')
            self._size += len(data)
            if self._size + 1 > MAX_RESULT_BYTES:
                raise ValueError('A grouped transcription exceeds its byte allowance.')
            self._running.update(data)
            self._trimmed = self._running.copy()
            self._trimmed_size = self._size
        # Preserve internal whitespace if another nonblank part follows, but
        # exclude it from the final digest if it remains trailing whitespace.
        tail = chunk[len(head):].encode('utf-8')
        self._running.update(tail)
        self._size += len(tail)

    def verify(self, path, job):
        ensure_active(job)
        expected = self._trimmed.copy()
        if self._has_parts:
            expected.update(b'\n')
        data = bounded_bytes(path, MAX_RESULT_BYTES)
        actual = data.decode('utf-8').replace('\r\n', '\n').encode('utf-8')
        if (len(actual) != self._trimmed_size + int(self._has_parts)
                or sha256(actual).digest() != expected.digest()):
            raise ValueError('The grouped transcript differs from its checked inputs.')
        ensure_active(job)
        return sha256(data).hexdigest()


def run(job):
    config_path = job / 'job_config.json'
    raw = bounded_bytes(config_path, MAX_RESULT_BYTES)
    config = strict_worker_json(raw, check_active=lambda: ensure_active(job))
    run_id = config['run_id']
    if not re.fullmatch('[0-9a-f]{32}', run_id):
        raise ValueError('The transcription run ID is invalid.')
    source = Path(__file__).resolve().with_name('supplied_v43.py')
    source_bytes = bounded_bytes(source, 512 * 1024)
    if sha256(source_bytes).hexdigest() != PREPARED_SHA256:
        raise ValueError('The private V4.3 source is not the exact reviewed preparation.')
    settings, inputs = config['settings'], config['inputs']
    if not 1 <= len(inputs) <= 1000:
        raise ValueError('The transcription selection is empty or too large.')
    result_root = Path(config['results_root'])
    if result_root != job / 'results' or result_root.resolve(strict=True) != result_root:
        raise ValueError('Choose the results folder owned by the current job.')
    manifest_bytes = bounded_bytes(Path(config['runtime_manifest']), 16 * 1024**2)
    if sha256(manifest_bytes).hexdigest() != config['runtime_manifest_sha256']:
        raise ValueError('The reviewed transcription runtime changed.')
    manifest = strict_worker_json(manifest_bytes, check_active=lambda: ensure_active(job))
    prefix = manifest['settings']['models_dir'] + '/' + settings['model'] + '/'
    model_files = {name[len(prefix):]: value for name, value in manifest['files'].items() if name.startswith(prefix)}
    model_digest = sha256(canonical(model_files)).hexdigest()

    group_labels, groups, items = {}, {}, []
    input_snapshots = []
    for index, row in enumerate(inputs):
        input_snapshots.append((Path(row['path']), verify_input(row, job)))
        label = group_labels.setdefault(row['root'], f'input-{len(group_labels) + 1:04d}')
        groups.setdefault(label, []).append(index)
        items.append(dict(path=row['path'], root=row['root'], group=label, relative=row['relative']))

    with TemporaryDirectory(prefix='resonance-v43-') as directory:
        stage = Path(directory).resolve()
        attach_local_boundary(job, stage)
        supplied = execute_verified_source(source, source_bytes)
        publish_json(stage / 'job_config.json', dict(config, results_root=str(stage / 'results')))
        worker = supplied['Worker'](stage)
        worker.get_settings = lambda: dict(settings)
        worker.discover = lambda: list(items)
        worker.pause_flag, worker.stop_flag = job / 'pause.flag', job / 'stop.flag'
        original_status = worker.status

        def status(state):
            original_status(state)
            publish_json(job / 'job_status.json', {
                'protocol': PROTOCOL, 'run_id': run_id, 'state': 'paused' if state == 'paused' else 'running',
                'done': worker.done, 'total': len(items),
            })
        worker.status = status
        worker.run()
        ensure_active(job)
        final = strict_worker_json(bounded_bytes(worker.status_file, 1024**2),
                                   check_active=lambda: ensure_active(job))
        counts = {'done': len(items), 'total': len(items), 'failed': 0, 'active_count': 0}
        if (final.get('state') != 'завершено'
                or any(type(final.get(name)) is not int or final[name] != value
                       for name, value in counts.items())):
            raise RuntimeError('The supplied worker did not complete every requested input.')
        selected = selected_outputs(worker, supplied, items, settings, groups, job)
        for path, before in input_snapshots:
            ensure_active(job)
            verify_snapshot(path, before)
        if bounded_bytes(config_path, MAX_RESULT_BYTES) != raw:
            raise ValueError('The transcription selection changed during the current run.')
        if bounded_bytes(Path(config['runtime_manifest']), MAX_RESULT_BYTES) != manifest_bytes:
            raise ValueError('The reviewed transcription runtime changed during the current run.')
        ensure_active(job)

        published = result_root / run_id
        published.mkdir(mode=0o700)
        records, output_snapshots = [], []
        for path, (indices, checksum) in sorted(selected.items()):
            ensure_active(job)
            relative = path.relative_to(worker.results_dir)
            data = checked_output_bytes(path, checksum)
            target = published / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open('xb') as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            output_snapshots.append((target, regular(target)))
            records.append(dict(path=relative.as_posix(), format=target.suffix[1:],
                                source_indexes=indices, bytes=len(data), sha256=sha256(data).hexdigest()))
        # Keep the second full source verification after copying outputs, not
        # before it. This closes the copy window without a third large-audio scan.
        for row, (path, before) in zip(inputs, input_snapshots):
            verify_input(row, job)
            verify_snapshot(path, before)
        for record, (target, before) in zip(records, output_snapshots):
            ensure_active(job)
            checked_output_bytes(target, record['sha256'])
            verify_snapshot(target, before)
        payload = dict(run_id=run_id, job_root=str(job), job_config_sha256=sha256(raw).hexdigest(),
            results_root=str(published), output_settings={name: settings[name] for name in OUTPUT_FIELDS},
            inputs=[dict(row, effective_settings=settings, model_sha256=model_digest,
                         runtime_sha256=config['runtime_manifest_sha256']) for row in inputs],
            outputs=records)
        ensure_active(job)
        if bounded_bytes(Path(config['runtime_manifest']), MAX_RESULT_BYTES) != manifest_bytes:
            raise ValueError('The reviewed transcription runtime changed before completion publication.')
        ensure_active(job)
        if bounded_bytes(config_path, MAX_RESULT_BYTES) != raw:
            raise ValueError('The transcription selection changed before completion publication.')
        for path, before in (*input_snapshots, *output_snapshots):
            ensure_active(job)
            verify_snapshot(path, before)
        ensure_active(job)
        checksum = publish_json(job / 'logs/completion-v1.json', {
            'schema': PROTOCOL, 'payload': payload, 'sha256': sha256(canonical(payload)).hexdigest()})
        publish_json(job / 'job_status.json', {
            'protocol': PROTOCOL, 'run_id': run_id, 'state': 'completed',
            'done': len(items), 'total': len(items), 'completion_sha256': checksum})


def main():
    parser = ArgumentParser(description='Reviewed private V4.3 worker receipt bridge')
    parser.add_argument('--job-dir', type=Path, required=True)
    args = parser.parse_args()
    job = args.job_dir.resolve(strict=True)
    try:
        run(job)
    except InterruptedError:
        if not stop_requested(job):
            raise
        return 130
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
