"""Exercise exact current source through toolkit preparation, registration, Reader and Studio.

Local inputs only. No acquisition, application build/install, personal reference,
playback or GUI automation. The original current-product worker streams and
positive owned-family settlement are retained without replacing product functions.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import asdict
from hashlib import sha1, sha256
import importlib.metadata as metadata
import importlib.util
import io
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading
from time import monotonic
from types import CodeType
import wave

PRODUCT_COMMIT = '75ffb29717a42551e1d248a17be595ac572446fc'
PRODUCT_TREE = '91200dafa2634699c4347e22eeb56348857ebe52'
PRODUCT_SOURCE = '832bfac916a5b0eb40007cdb0031b9f9670eab10'
FIRST = 'На горі стоїть ста́рий за́мок.'
SECOND = 'На дверях висить нови́й замо́к.'
REFERENCE_TEXT = 'Українська мова звучить у нашій бібліотеці. Сьогодні ми читаємо нову книжку.'
REFERENCE = {'bytes': 239708, 'sha256': 'afd66ffb4fd029c77c6990ffbed25e0dd2676ab62cbffdf5f19f5a9446ff6b68'}
REFERENCE_PROVENANCE = {
    'kind': 'public synthetic Piper reference; no personal recording',
    'run_id': 47195588300, 'run_status': 'failure',
    'artifact_id': 15771916760, 'archive_bytes': 7611107,
    'archive_sha256': '4e47b9b29382278bb742870dfed3b094e313d928e5d0132e91aa7e1c1e623235',
    'member': 'omnivoice-inference-observations/public_piper_reference_24000.wav',
    'boundary': 'The reference payload is fixed; the original baseline inference run remains FAIL.',
}
EXECUTABLE_PATHS = ('src', 'bootstrap', 'scripts', 'tests', 'packaging', 'pyproject.toml',
                    'docs/reference/kx47/studio-fixture')
MAX_PCM_BYTES = 16 * 1024**2
MAX_EVIDENCE_BYTES = 64 * 1024**2
MAX_EVIDENCE_FILES = 64

def require(value, message):
    if not value:
        raise AssertionError(message)


def digest(raw):
    return sha256(raw).hexdigest()


def save(path, value):
    with path.open('x', encoding='utf-8', newline='\n') as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write('\n')


def git(root, *arguments):
    # -C does not cancel inherited repository/index/config overrides. Each
    # read must inspect the selected checkout and its actual working tree.
    environment = {key: value for key, value in os.environ.items()
                   if not key.upper().startswith('GIT_')}
    environment.update(GIT_NO_LAZY_FETCH='1', GIT_TERMINAL_PROMPT='0', GIT_OPTIONAL_LOCKS='0')
    return subprocess.check_output(
        ['git', '--no-replace-objects', '--literal-pathspecs',
         '-c', 'core.fsmonitor=false', '--work-tree=' + str(root),
         '-C', str(root), *arguments],
        text=True, encoding='utf-8', timeout=30, env=environment).strip()


def checked_source(root, path):
    path = path.resolve(strict=True)
    relative = path.relative_to(root).as_posix()
    raw = path.read_bytes()
    blob = sha1(b'blob ' + str(len(raw)).encode('ascii') + b'\0' + raw).hexdigest()
    require(git(root, 'rev-parse', 'HEAD:' + relative) == blob,
            'Loaded source bytes differ from the selected commit: ' + relative)
    return digest(raw)


def loaded_origins(product):
    result = {}
    roots = {'carr_library': product / 'carr-library/src/carr_library',
             'bootstrap': product / 'carr-library/bootstrap'}
    for name, module in tuple(sys.modules.items()):
        package = next((p for p in roots if name == p or name.startswith(p + '.')), None)
        if package is None:
            continue
        filename = getattr(module, '__file__', None)
        if filename is None:
            expected = roots[package].joinpath(*name.split('.')[1:]).resolve(strict=True)
            paths = tuple(Path(p).resolve(strict=True) for p in getattr(module, '__path__', ()))
            require(paths == (expected,), 'A namespace package is outside the exact product.')
            require(git(product, 'cat-file', '-t', 'HEAD:' + expected.relative_to(product).as_posix()) == 'tree',
                    'A namespace is outside the committed source inventory.')
            result[name] = dict(namespace=expected.relative_to(product).as_posix())
        else:
            path = Path(filename).resolve(strict=True)
            require(path.is_relative_to(roots[package]), 'An installed or foreign application module was loaded.')
            result[name] = dict(path=path.relative_to(product).as_posix(),
                                sha256=checked_source(product, path))
    return result


@contextmanager
def owned_session(session):
    failure = None
    try:
        yield session
    except BaseException as error:
        failure = error
        raise
    finally:
        try:
            session.close()
        except BaseException as error:
            if failure is None:
                raise
            failure.add_note('Reader session cleanup also failed: ' + str(error))


@contextmanager
def owned_workspace(parent):
    temporary = TemporaryDirectory(prefix='res02-public-omni-reader-', dir=parent)
    failure = None
    try:
        yield Path(temporary.name).resolve(strict=True)
    except BaseException as error:
        failure = error
        raise
    finally:
        try:
            temporary.cleanup()
        except BaseException as error:
            if failure is None:
                raise
            failure.add_note('Owned public reader workspace cleanup also failed: ' + str(error))


def source_identity(root, commit, *, product=False):
    require(bool(re.fullmatch('[0-9a-f]{40}', commit)), 'Use an immutable commit.')
    require(git(root, 'rev-parse', 'HEAD') == commit, 'The selected checkout changed.')
    tree = git(root, 'rev-parse', 'HEAD^{tree}')
    if product:
        require((commit, tree) == (PRODUCT_COMMIT, PRODUCT_TREE), 'Wrong selected product.')
        require(git(root, 'rev-parse', 'HEAD:carr-library/src') == PRODUCT_SOURCE,
                'The product implementation differs from the selected source.')
    require(not git(root, 'status', '--porcelain=v1', '--untracked-files=all', '--ignored',
                    '--', *('carr-library/' + name for name in EXECUTABLE_PATHS)),
            'Protected source contains changed or extra files.')
    require(not list(metadata.distributions(name='universal-research-library')),
            'The application distribution must remain uninstalled.')
    return {'commit': commit, 'tree': tree, 'clean': True, 'application_installed': False}


def independent_path(path, roots):
    require(not any(path == root or path.is_relative_to(root) or root.is_relative_to(path)
                    for root in roots), 'Select separate source, input, work and evidence locations.')


def bounded_bytes(path, maximum, *, allow_empty=False):
    from carr_library.audio.jobs import regular_file, verified_reader, file_identity
    require(type(maximum) is int and 0 <= maximum <= MAX_EVIDENCE_BYTES
            and type(allow_empty) is bool, 'Invalid fixed input allowance.')
    info = regular_file(path)
    require(info.st_nlink == 1 and (0 if allow_empty else 1) <= info.st_size <= maximum,
            'Invalid bounded regular input.')
    with verified_reader(path, expected_identity=file_identity(info)) as stream:
        raw = stream.read(info.st_size + 1)
    require(len(raw) == info.st_size, 'The selected input changed while reading.')
    return raw


def pcm_snapshot(path, *, channels=1, rate=24000, maximum_seconds=120):
    raw = bounded_bytes(path, MAX_PCM_BYTES)
    with wave.open(io.BytesIO(raw), 'rb') as audio:
        frames = audio.getnframes()
        require((audio.getnchannels(), audio.getsampwidth(), audio.getframerate(), audio.getcomptype())
                == (channels, 2, rate, 'NONE'), 'Unexpected PCM geometry.')
        require(0 < frames <= maximum_seconds * rate, 'Unexpected PCM duration.')
        samples = audio.readframes(frames)
    require(len(samples) == frames * channels * 2 and any(samples), 'Incomplete or silent PCM.')
    return raw, {'bytes': len(raw), 'sha256': digest(raw), 'frames': frames,
                 'sample_rate': rate, 'channels': channels, 'sample_width': 2}


def copy_evidence(path, target, maximum=MAX_PCM_BYTES):
    raw = bounded_bytes(path, maximum)
    with target.open('xb') as stream:
        stream.write(raw)
    return {'file': target.name, 'bytes': len(raw), 'sha256': digest(raw)}


# This discriminator consumes the already emitted stderr of the fixed native
# worker. It observes a completed log record, not an instruction pointer or an
# instantaneous native execution state. Final retained bytes must still agree.
MAX_NATIVE_LOG_BYTES = 2 * 1024**2
INFERENCE_PHASE_SCOPE = (
    'A complete ordered non-final native MaskGIT log record was observed while '
    'the selected owned worker was alive. This is a log-observed phase, not '
    'an instruction-level timing assertion.'
)
_MASK_START = re.compile(
    rb'\[MaskGIT\] Start: T=([1-9][0-9]{0,5}) K=8 S=([1-9][0-9]{0,5}) '
    rb'num_step=8 guidance=2\.00 t_shift=0\.100 layer_pen=5\.00 '
    rb'cls_t=0\.00 pos_t=5\.00'
)
_MASK_STEP = re.compile(
    rb'\[MaskGIT-Step\] ([1-8])/8 demask=([1-9][0-9]{0,6}) remaining=(0|[1-9][0-9]{0,6})'
)


def inference_witness(raw, *, settled=False):
    """Parse only complete, ordered records within the existing diagnostic cap.

    Loading-only and incomplete first-step prefixes yield no live witness.
    Malformed, repeated, terminal, or ambiguous phase records cannot be admitted.
    After settlement even an unfinished final line is incomplete evidence.
    """
    require(type(raw) is bytes and len(raw) <= MAX_NATIVE_LOG_BYTES
            and type(settled) is bool, 'Invalid inference diagnostic allowance.')
    complete = raw.rfind(b'\n') + 1
    require(not settled or complete == len(raw), 'Settled inference diagnostic is incomplete.')
    start, steps, position, line_count = None, [], 0, 0
    while position < complete:
        end = raw.index(b'\n', position, complete) + 1
        line = raw[position:end - 1]
        if line.endswith(b'\r'):
            line = line[:-1]
        line_count += 1
        require(line_count <= 4096, 'Inference diagnostic has too many lines.')
        marker = {'offset': position, 'end': end, 'sha256': digest(raw[position:end])}
        if line.startswith(b'[MaskGIT] Start:'):
            require(start is None and not steps, 'Repeated native inference start.')
            found = _MASK_START.fullmatch(line)
            require(found is not None, 'Malformed native inference start.')
            target, sequence = map(int, found.groups())
            require(sequence >= target, 'Native inference geometry is inconsistent.')
            start = {**marker, 'target_tokens': target, 'sequence_tokens': sequence,
                     'codebooks': 8, 'num_steps': 8, 'guidance': '2.00'}
        elif line.startswith(b'[MaskGIT-Step]'):
            require(start is not None, 'Native step preceded its inference start.')
            found = _MASK_STEP.fullmatch(line)
            require(found is not None, 'Malformed native inference step.')
            number, demask, remaining = map(int, found.groups())
            require(number == len(steps) + 1, 'Native inference steps are not ordered.')
            previous = steps[-1]['remaining'] if steps else start['target_tokens'] * 8
            require(0 < demask <= previous and remaining == previous - demask,
                    'Native inference mask accounting differs.')
            require(number < 8 and remaining > 0, 'Terminal native inference is not a Stop witness.')
            steps.append({**marker, 'number': number, 'total': 8,
                          'demask': demask, 'remaining': remaining})
        elif b'[MaskGIT' in line:
            raise AssertionError('Terminal or unknown native inference diagnostic.')
        elif start is not None and line:
            raise AssertionError('Ambiguous diagnostic after native inference start.')
        position = end
    if not steps:
        return None
    return {'start': start, 'steps': steps, 'first_complete_step': steps[0],
            'last_complete_step': steps[-1], 'complete_bytes': complete,
            'snapshot_bytes': len(raw), 'snapshot_sha256': digest(raw)}


def readmit_inference_stop(trigger, stderr, stdout):
    """Re-admit the exact retained diagnostic prefix after the family is closed."""
    require(type(trigger) is dict and type(trigger.get('raw')) is bytes,
            'No retained inference trigger exists.')
    raw = trigger['raw']
    require(type(stderr) is bytes and type(stdout) is bytes, 'Invalid retained inference stream.')
    require(stderr.startswith(raw), 'Retained inference diagnostic changed its trigger prefix.')
    require(stdout == b'', 'The stopped inference emitted a completed worker result.')
    first = inference_witness(raw)
    require(first is not None and first == trigger.get('witness'),
            'The first inference trigger witness changed.')
    final = inference_witness(stderr, settled=True)
    require(final is not None and final['steps'][:len(first['steps'])] == first['steps'],
            'Settled inference steps do not retain the observed witness.')
    return {'status': 'LOG_OBSERVED_INFERENCE_STOP_SETTLED',
            'trigger': first, 'settled': final, 'limitation': INFERENCE_PHASE_SCOPE}


class NativeObservation:
    """Read-only Python profiling of the real product boundary; no function substitution.

    The original live-worker Stop retains its independent three-second trigger.
    The additional inference Stop uses only the first admissible complete native
    progress record, then re-admits retained bytes after positive family closure.
    Neither mode substitutes a product function or an instruction-level clock.
    """
    def __init__(self, adapter, capture, job_type, broker, worker):
        self.adapter = adapter
        self.capture = capture
        self.job_type = job_type
        self.broker = broker
        self.worker = str(worker.resolve(strict=True))
        self.python = str(Path(sys.executable).resolve(strict=True))
        self.rows, self.active, self.closed, self.errors = [], {}, {}, []
        self.latest_lease = None
        self.stop_event = None
        self.stop_observed = None
        self.stop_mode = 'live-worker'
        self.phase_failed = False
        self.inference_stop_accepted = None
        self.check_code = next(code for code in capture.run_process.__code__.co_consts
                               if isinstance(code, CodeType) and code.co_name == 'check')

    def selected(self, command):
        return (isinstance(command, (tuple, list)) and len(command) == 10
                and command[0] == self.python and tuple(command[1:5]) == ('-I', '-B', '-X', 'utf8')
                and command[5] == self.worker)

    def profile(self, frame, event, value):
        # Exceptions in instrumentation never replace the product's first
        # result/failure or interrupt its owner cleanup. They fail the report.
        try:
            code, local = frame.f_code, frame.f_locals
            if code is self.adapter.borrowed_lease.__code__ and event == 'return' and callable(value):
                lease = local['lease']
                self.latest_lease = lease
            if code is self.capture.run_process.__code__:
                if event == 'call' and self.selected(local.get('args')):
                    lease = self.latest_lease
                    require(lease is not None and lease.broker is self.broker, 'No actual shared lease observed.')
                    snapshot = self.broker.snapshot()
                    require(snapshot['leases'] == [lease.record], 'Unexpected concurrent reservation.')
                    require(lease.request.cpu_slots == 2
                            and lease.request.memory_bytes == snapshot['limits']['memory_bytes'] > 0,
                            'The real worker lacks the whole configured resource pool.')
                    request = bounded_bytes(Path(local['args'][7]), 32768)
                    require(digest(request) == local['args'][8], 'Observed worker request differs.')
                    row = {'command': list(local['args']), 'budget': asdict(local['budget']),
                           'owned_tree': local['owned_tree'], 'cwd': str(local['cwd']),
                           'lease': deepcopy(lease.record), 'limits': deepcopy(snapshot['limits']),
                           'request_raw': request, 'process': None, 'buffers': {}, 'threads': (),
                           'result': None, 'lease_object': lease}
                    self.rows.append(row)
                    self.active[id(frame)] = row
                elif event == 'return' and id(frame) in self.active:
                    row = self.active.pop(id(frame))
                    row.update(process=local.get('process'), buffers=local.get('buffers', {}),
                               threads=tuple(local.get('threads', ())), result=value,
                               overflow=getattr(local.get('overflow'), 'is_set', lambda: None)(),
                               stream_failed=getattr(local.get('stream_failed'), 'is_set', lambda: None)())
            elif code is self.check_code and event == 'call' and self.stop_event is not None:
                outer = frame.f_back
                if outer is not None and outer.f_code is self.capture.run_process.__code__:
                    current = outer.f_locals
                    process, started = current.get('process'), current.get('started')
                    if (self.selected(current.get('args')) and process is not None and started is not None
                            and process.poll() is None and not self.stop_event.is_set()):
                        if self.stop_mode == 'inference':
                            if not self.phase_failed:
                                self.observe_inference_stop(outer, current, process, started)
                        elif monotonic() - started >= 3:
                            self.stop_observed = {'pid': process.pid, 'elapsed_seconds': monotonic() - started,
                                                  'owned_worker_alive': True,
                                                  'inference_phase': 'NOT_OBSERVED'}
                            self.stop_event.set()
            elif code is self.job_type.close.__code__ and event == 'return' and value is True:
                process = local['self']
                if self.selected(process.args):
                    lease = self.latest_lease
                    require(lease is not None and lease.broker is self.broker,
                            'Owned family closed without the same admitted lease.')
                    snapshot = self.broker.snapshot()
                    require(snapshot['leases'] == [lease.record],
                            'The shared reservation was released before positive family settlement.')
                    self.closed[id(process)] = {'positive_close_return': True,
                                                'lease_held_at_close': deepcopy(lease.record)}
        except BaseException as error:
            self.errors.append({'type': type(error).__name__, 'message': str(error)})
            if self.stop_mode == 'inference':
                self.phase_failed = True

    def observe_inference_stop(self, outer, current, process, started):
        row = self.active.get(id(outer))
        require(row is not None and type(process) is self.job_type and row['owned_tree'] is True,
                'Inference Stop lacks its selected actual owned worker.')
        raw = bytes(current['buffers']['stderr'])
        witness = inference_witness(raw)
        if witness is None:
            return
        require(not current['overflow'].is_set() and not current['stream_failed'].is_set(),
                'Inference diagnostic reader already failed or overflowed.')
        require(bytes(current['buffers']['stdout']) == b'',
                'Inference Stop already has a completed worker result.')
        lease = row['lease_object']
        snapshot = self.broker.snapshot()
        require(lease is self.latest_lease and lease.broker is self.broker
                and snapshot['leases'] == [lease.record] and lease.record == row['lease']
                and snapshot['limits'] == row['limits'],
                'Inference Stop lost its exact selected live reservation.')
        try:
            Path(row['command'][9]).lstat()
        except FileNotFoundError:
            pass
        else:
            raise AssertionError('Inference Stop already has a published output path.')
        require(process.poll() is None, 'The worker exited before inference Stop.')
        trigger = {'raw': raw, 'witness': witness, 'pid': process.pid,
                   'lease': deepcopy(lease.record), 'request_sha256': digest(row['request_raw']),
                   'command': list(row['command'])}
        row['inference_trigger'] = trigger
        self.stop_observed = {
            'pid': process.pid, 'elapsed_seconds': monotonic() - started,
            'owned_worker_alive': True, 'inference_phase': 'LOG_OBSERVED_NONFINAL_STEP',
            'call_index': self.rows.index(row) + 1,
            'lease': deepcopy(lease.record), 'request_sha256': trigger['request_sha256'],
            'command': list(row['command']), 'witness': witness,
            'limitation': INFERENCE_PHASE_SCOPE,
        }
        self.stop_event.set()

    def retain(self, output, label):
        records, failure = [], None
        for index, row in enumerate(self.rows):
            name = label + '-' + str(index + 1)
            record = {key: row[key] for key in ('command', 'budget', 'owned_tree', 'cwd', 'lease', 'limits')}
            records.append(record)
            # Keep original request/stdout/stderr even if settlement checks fail.
            for stream_name, raw in (
                    ('request', row['request_raw']),
                    ('stdout', bytes(row['buffers'].get('stdout', b''))),
                    ('stderr', bytes(row['buffers'].get('stderr', b'')))):
                require(len(raw) <= 2 * 1024**2, 'Observed original stream exceeds its existing bound.')
                path = output / (name + '-' + stream_name + ('.json' if stream_name == 'request' else '.bin'))
                with path.open('xb') as stream:
                    stream.write(raw)
                record[stream_name] = {'file': path.name, 'bytes': len(raw), 'sha256': digest(raw)}
            process = row['process']
            close = self.closed.get(id(process))
            record['settlement'] = close
            record['reader_threads_stopped'] = all(not thread.is_alive() for thread in row['threads'])
            record['process_exit'] = None if process is None else process.returncode
            stdout = bytes(row['buffers'].get('stdout', b''))
            lines = [line[len(b'OMNIVOICE_AVX2_RESULT '):] for line in stdout.splitlines()
                     if line.startswith(b'OMNIVOICE_AVX2_RESULT ')]
            record['original_result_count'] = len(lines)
            if len(lines) == 1:
                try:
                    record['native_result'] = json.loads(lines[0].decode('ascii'))
                except (ValueError, UnicodeError) as error:
                    record['result_parse_error'] = str(error)
            try:
                require(type(process) is self.job_type and close is not None,
                        'The actual selected worker lacks positive owned-family settlement.')
                require(not process._job and not process._process.hProcess and not process._process.hThread,
                        'A selected native owner still retains unsettled handles.')
                require(record['reader_threads_stopped'], 'Original diagnostic readers remain active.')
                require(row['owned_tree'] is True and row['budget']['timeout'] == 600
                        and row['budget']['threads'] == 2, 'The production worker limits changed.')
            except BaseException as error:
                if failure is None:
                    failure = error
                else:
                    failure.add_note(str(error))
        if self.errors and failure is None:
            failure = AssertionError('Native observation failed: ' + repr(self.errors))
        if getattr(self, 'stop_mode', 'live-worker') == 'inference':
            try:
                self.retain_inference_stop(output, label, records, prior_failure=failure)
            except BaseException as error:
                if failure is None:
                    failure = error
                else:
                    failure.add_note('Inference Stop evidence also failed: ' + repr(error))
        summary = {'calls': records, 'stop': self.stop_observed, 'observer_errors': self.errors}
        if getattr(self, 'stop_mode', 'live-worker') == 'inference':
            summary['inference_stop'] = self.inference_stop_accepted
        try:
            save(output / (label + '-native.json'), summary)
        except BaseException as error:
            if failure is None:
                failure = error
            else:
                failure.add_note('Native observation receipt also failed: ' + repr(error))
        if failure is not None:
            raise failure
        return summary

    def retain_inference_stop(self, output, label, records, *, prior_failure):
        require(len(self.rows) == len(records) == 1 and self.stop_observed is not None,
                'Inference Stop did not observe exactly one selected worker.')
        row, record = self.rows[0], records[0]
        trigger = row.get('inference_trigger')
        require(type(trigger) is dict, 'Inference Stop has no actual trigger witness.')
        prefix = trigger['raw']
        path = output / (label + '-trigger-stderr.bin')
        with path.open('xb') as stream:
            stream.write(prefix)
        record['inference_trigger_stderr'] = {
            'file': path.name, 'bytes': len(prefix), 'sha256': digest(prefix)}
        require(prior_failure is None, 'Inference Stop has a prior ownership or observation failure.')
        process, close = row['process'], record['settlement']
        require(type(process) is self.job_type and close is not None
                and close['positive_close_return'] is True and process.pid == trigger['pid']
                and type(process.returncode) is int and process.returncode != 0
                and process.poll() == process.returncode and record['reader_threads_stopped'],
                'Inference Stop lacks positive nonzero selected-family closure.')
        require(row['overflow'] is False and row['stream_failed'] is False,
                'Inference Stop diagnostic readers failed or overflowed.')
        require(trigger['command'] == record['command']
                and trigger['lease'] == record['lease'] == close['lease_held_at_close']
                and trigger['request_sha256'] == record['request']['sha256']
                and self.stop_observed['call_index'] == 1
                and self.stop_observed['pid'] == trigger['pid']
                and self.stop_observed['lease'] == trigger['lease']
                and self.stop_observed['witness'] == trigger['witness'],
                'Inference Stop selected worker, lease, or request binding changed.')
        require(bounded_bytes(path, MAX_NATIVE_LOG_BYTES) == prefix,
                'The retained inference trigger bytes changed.')
        retained = {}
        for name in ('request', 'stdout', 'stderr'):
            item = record[name]
            raw = bounded_bytes(output / item['file'], MAX_NATIVE_LOG_BYTES, allow_empty=True)
            require(len(raw) == item['bytes'] and digest(raw) == item['sha256'],
                    'A retained inference original changed after family settlement.')
            retained[name] = raw
        require(retained['request'] == row['request_raw'],
                'The stopped inference request changed.')
        accepted = readmit_inference_stop(trigger, retained['stderr'], retained['stdout'])
        self.inference_stop_accepted = {
            **accepted, 'pid': trigger['pid'], 'lease': trigger['lease'],
            'request_sha256': trigger['request_sha256'], 'command': trigger['command'],
            'trigger_original': record['inference_trigger_stderr'],
            'stderr_original': record['stderr'], 'stdout_original': record['stdout'],
            'settlement': close, 'reader_threads_stopped': True,
            'process_exit': process.returncode,
        }

    def invoke(self, label, operation, output, *, stop_event=None, stop_mode='live-worker'):
        require(stop_mode in ('live-worker', 'inference')
                and (stop_mode != 'inference' or stop_event is not None),
                'Inference Stop requires its explicit real cancellation event.')
        require(sys.getprofile() is None and threading.getprofile() is None,
                'Qualification requires unused profiling hooks.')
        self.rows, self.active, self.closed, self.errors = [], {}, {}, []
        self.latest_lease, self.stop_event, self.stop_observed = None, stop_event, None
        self.stop_mode, self.phase_failed, self.inference_stop_accepted = stop_mode, False, None
        self.retention_failure = None
        first, result, observed = None, None, None
        sys.setprofile(self.profile)
        try:
            threading.setprofile(self.profile)
            result = operation()
        except BaseException as error:
            first = error
        finally:
            sys.setprofile(None)
            threading.setprofile(None)
            try:
                observed = self.retain(output, label)
            except BaseException as error:
                self.retention_failure = repr(error)
                if first is None:
                    first = error
                else:
                    first.add_note('Original native evidence/settlement also failed: ' + repr(error))
        if first is not None:
            raise first
        return result, observed


def require_calls(observed, expected):
    require(len(observed['calls']) == expected, 'Unexpected native inference call count.')
    for record in observed['calls']:
        require(record['original_result_count'] == 1 and record['process_exit'] == 0
                and record.get('native_result', {}).get('status') == 'GENERATED',
                'The original production worker result is incomplete.')



def require_observed_refusal(observer):
    require(observer.retention_failure is None and not observer.errors,
            'Refused-operation evidence or positive owned-family settlement failed.')


def require_inference_stop(observer):
    require_observed_refusal(observer)
    accepted = observer.inference_stop_accepted
    require(type(accepted) is dict
            and accepted.get('status') == 'LOG_OBSERVED_INFERENCE_STOP_SETTLED'
            and observer.stop_mode == 'inference',
            'Inference-phase Stop was not admitted after actual family settlement.')
    return deepcopy(accepted)


def run_reader(app, work, output, registry, voice, broker, observer, check):
    from carr_library import application
    from carr_library.reader import live_speech, reading_desk, reading_state
    source = work / 'public-source.txt'
    source.write_bytes(FIRST.encode('utf-8'))
    workspace = app.create_workspace('Public current-product OmniVoice qualification')
    imported = app.import_file(workspace, source, title='Контрольна книжка',
                               authors=('Synthetic public fixture',))
    require(imported['state'] == 'complete', 'The public text did not import.')
    retained = app.assets.resolve(imported['asset'])
    desk = reading_desk.ReadingDesk(app, workspace, imported['edition'])
    page = desk.page(1)
    require(page.raw_text == FIRST and page.verified, 'The Reader did not open the exact source.')
    bookmark = reading_state.ReadingState(app.root).add_bookmark(page.location, 'Контрольна закладка')
    settings = live_speech.SpeechSettings(voice, 'uk', volume=1)

    def authority():
        check()
        require(desk.validate(page.location) == page, 'The selected Reader source changed.')

    def new_session(selected=settings):
        return live_speech.SpeechSession(app.root, FIRST, selected,
            live_speech.SpeechSelection(0, len(FIRST)), location=page.location, registry=registry,
            broker=broker, guard=authority, validate_source=authority, temporary_parent=work)

    with owned_session(new_session()) as session:
        excerpt, observed = observer.invoke('reader', session.render_next, output)
        require_calls(observed, 1)
        require(excerpt is not None and FIRST[excerpt.selection.start:excerpt.selection.end] == FIRST
                and excerpt.language == 'uk' and excerpt.text_sha256 == digest(FIRST.encode('utf-8')),
                'Reader source range, language or text changed.')
        raw, facts = pcm_snapshot(excerpt.path)
        require(excerpt.sha256 == facts['sha256'] and excerpt.frames == facts['frames'],
                'Reader receipt differs from the actual PCM.')
        with (output / 'reader.wav').open('xb') as stream:
            stream.write(raw)
        require(session.pin_playback() == excerpt, 'Reader PCM could not be retained.')
        session.check_playback()
        session.release(completed=True)  # Explicit test acknowledgement, not physical listening.
        saved = session.checkpoint()
        require(saved['cursor'] == len(FIRST) and session.render_next() is None
                and not excerpt.path.exists(), 'Reader completion did not settle.')
    require(not session.directory.exists() and broker.snapshot()['leases'] == [],
            'Reader files or shared resources remained owned.')
    source.unlink()
    reopened = application.LibraryApp(app.root)
    restored_desk = reading_desk.ReadingDesk(reopened, workspace, imported['edition'])
    state = reading_state.ReadingState(reopened.root)
    require(restored_desk.validate(state.resume(workspace, imported['edition'])) == page
            and state.bookmarks(workspace, imported['edition']) == (bookmark,),
            'Reader location/bookmark did not survive reopening.')
    require(live_speech.SpeechPositionStore(reopened.root).load(FIRST, page.location) == saved,
            'Reader cursor did not survive reopening.')
    require(retained.read_bytes() == FIRST.encode('utf-8'), 'Reading changed the retained original.')
    # This deliberately saved UK-only profile must continue to refuse English.
    # The backend's declared multilingual catalog does not expand a saved subset.
    rejected = live_speech.SpeechSettings(voice, 'en', volume=1)
    with owned_session(new_session(rejected)) as session:
        try:
            observer.invoke('reader-en-refused', session.render_next, output)
        except ValueError as error:
            require('language' in str(error).lower(), 'English failed for an unrelated reason.')
            require_observed_refusal(observer)
            require(not observer.rows and session.cursor == 0 and session.current is None,
                    'An unadmitted language started native work or advanced the Reader.')
        else:
            raise AssertionError('The exact current UK-only profile accepted English.')
    with owned_session(new_session()) as session:
        try:
            observer.invoke('reader-stop', session.render_next, output, stop_event=session.cancel)
        except InterruptedError:
            require_observed_refusal(observer)
            require(observer.stop_observed is not None and len(observer.rows) == 1,
                    'Stop was not observed during a live actual owned worker.')
            require(session.cursor == 0 and session.current is None
                    and not list(session.directory.glob('*.wav')), 'Stop published or acknowledged incomplete PCM.')
        else:
            raise AssertionError('The observed Reader Stop did not cancel the actual request.')
    require(not session.directory.exists() and broker.snapshot()['leases'] == [],
            'Stopped Reader did not settle its temporary files and real lease.')
    loading_stop = deepcopy(observer.stop_observed)
    with owned_session(new_session()) as session:
        try:
            observer.invoke('reader-inference-stop', session.render_next, output,
                            stop_event=session.cancel, stop_mode='inference')
        except InterruptedError:
            inference_stop = require_inference_stop(observer)
            require(session.cursor == 0 and session.current is None
                    and not list(session.directory.glob('*.wav')),
                    'Inference Stop published or acknowledged incomplete PCM.')
        else:
            raise AssertionError('The observed inference-phase Stop did not cancel the actual request.')
    require(not session.directory.exists() and broker.snapshot()['leases'] == [],
            'Inference-stopped Reader did not settle its temporary files and real lease.')
    return {'wav': 'reader.wav', **facts, 'text': FIRST, 'voice': voice,
            'import': 'PASS', 'saved_profile': 'PASS', 'bookmark_reopen': 'PASS',
            'cursor_reopen': 'PASS', 'retained_original': 'UNCHANGED', 'stop': loading_stop,
            'inference_stop': inference_stop, 'inference_stop_cursor': 0,
            'inference_stop_unpublished_pcm': True,
            'completion': 'explicit test acknowledgement', 'physical_playback': 'NOT_RUN'}


def run_studio(work, output, registry, voice, broker, ffmpeg, observer, check):
    from carr_library.audio import production
    script = '[output sample_rate=24000 stems=false]\n' + SECOND
    plan = production.parse_script(script, title='Поточний профіль OmniVoice', voice=voice, language='uk')
    project = work / 'studio-project'
    operation = lambda: production.render_project(plan, project, engine=registry, ffmpeg=ffmpeg,
                                                   broker=broker, cancelled=check)
    result, observed = observer.invoke('studio', operation, output)
    require_calls(observed, 1)
    native_call = observed['calls'][0]
    require(result['status'] == 'complete' and result['sample_rate'] == 24000,
            'Studio did not publish its measured current-service result.')
    raw, facts = pcm_snapshot(Path(result['output']), channels=2)
    require(result['frames'] == facts['frames'], 'Studio completion and measured PCM frames differ.')
    with (output / 'studio-master.wav').open('xb') as stream:
        stream.write(raw)
    manifest_raw = bounded_bytes(Path(result['manifest']), 1024**2)
    with (output / 'studio-complete.json').open('xb') as stream:
        stream.write(manifest_raw)
    save(output / 'studio-plan.json', plan.to_dict())
    retained = copy_evidence(Path(result['subtitles']), output / 'studio-subtitles.srt', 1024**2)
    repeated, observed = observer.invoke('studio-cached-reopen', operation, output)
    require(len(observed['calls']) == 0 and repeated['run_key'] == result['run_key']
            and bounded_bytes(Path(repeated['manifest']), 1024**2) == manifest_raw
            and bounded_bytes(Path(repeated['output']), MAX_PCM_BYTES) == raw,
            'Studio repeated inference or changed the retained completed project.')
    require(broker.snapshot()['leases'] == [], 'Studio retained a shared resource reservation.')
    return {'result': result, 'wav': 'studio-master.wav', **facts,
            'subtitles': retained, 'cached_reopen_native_calls': 0, 'text': SECOND,
            'native_lease': native_call['lease'], 'native_settlement': native_call['settlement']}


def finish_report(output, report, failure):
    try:
        entries = []
        for path in output.iterdir():
            require(len(entries) < MAX_EVIDENCE_FILES, 'Evidence exceeded its fixed file allowance.')
            entries.append(path)
        files, total = {}, 0
        for path in sorted(entries):
            # Check regular-file identity and remaining byte allowance before
            # opening or allocating; retain that exact reader through readback.
            raw = bounded_bytes(path, MAX_EVIDENCE_BYTES - total, allow_empty=True)
            total += len(raw)
            files[path.name] = {'bytes': len(raw), 'sha256': digest(raw)}
        report['files'] = files
    except BaseException as error:
        if failure is None:
            failure = error
        else:
            failure.add_note('Evidence inventory also failed: ' + repr(error))
    if failure is not None:
        report['status'] = 'FAIL'
        report['error'] = {'type': type(failure).__name__, 'message': str(failure),
                           'notes': getattr(failure, '__notes__', [])}
    try:
        save(output / 'product-qualification.json', report)
    except BaseException as error:
        if failure is None:
            failure = error
        else:
            failure.add_note('Final report also failed: ' + repr(error))
    if failure is not None:
        raise failure


def run(args, product, control):
    from carr_library import application
    from carr_library.audio import capture_process, kx47_omnivoice, omnivoice_avx2 as adapter, runtime
    from carr_library.audio import omnivoice_avx2_contract as contract
    from carr_library.audio.jobs import verified_reader, regular_file
    from carr_library.audio.model_manifest import LocalModelManifest, local_path
    from carr_library.audio.windows_job import JobProcess
    from carr_library.operations import ResourceBroker, ResourceLimits
    from carr_library.runtime_settings import EngineProfileStore, configured_voice_registry

    inputs = [local_path(path) for path in
              (args.artifact, args.model, args.tokenizer, args.reference, args.ffmpeg_runtime)]
    artifact, model, tokenizer, reference, media = inputs
    work_parent = local_path(args.work_parent)
    for path in (*inputs, work_parent):
        independent_path(path, (product, control, args.output))
    for path in inputs:
        independent_path(path, (work_parent,))
    require(work_parent.is_dir() and not args.output.exists(), 'Choose existing work parent and new evidence.')
    reference_raw = bounded_bytes(reference, REFERENCE['bytes'])
    require({'bytes': len(reference_raw), 'sha256': digest(reference_raw)} == REFERENCE,
            'Only the exact fixed public synthetic reference is admitted.')
    args.output.mkdir()
    report = {'schema': 'omnivoice-avx2-current-product/1', 'status': 'FAIL',
              'product_commit': PRODUCT_COMMIT, 'product_tree': PRODUCT_TREE,
              'product_source_tree': PRODUCT_SOURCE, 'control_commit': args.control_commit,
              'python': sys.version, 'platform': sys.platform,
              'reference': {**REFERENCE_PROVENANCE, **REFERENCE},
              'application_build': 'NOT_RUN', 'installed_application': 'NOT_RUN',
              'gui': 'NOT_RUN', 'nvda': 'NOT_RUN', 'physical_playback': 'NOT_RUN',
              'listening_quality': 'NOT_DECIDED', 'personal_cloning': 'NOT_RUN',
              'english_inference': 'NOT_RUN', 'distribution': 'NOT_CLEARED'}
    failure, started = None, monotonic()

    def check():
        if monotonic() - started > 2400:
            raise TimeoutError('The fixed forty-minute cooperative product qualification deadline expired.')
        return False

    try:
        report['ffmpeg_runtime'] = runtime.verify_runtime(media)
        ffmpeg = media / 'ffmpeg.exe'
        require(regular_file(ffmpeg).st_nlink == 1, 'FFmpeg must not have a hard-link alias.')
        prep_path = product / 'carr-library/packaging/prepare_omnivoice_avx2_toolkit.py'
        report['toolkit_preparer_sha256'] = checked_source(product, prep_path)
        spec = importlib.util.spec_from_file_location('resonance_current_toolkit_preparer', prep_path)
        preparer = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(preparer)
        with verified_reader(reference), verified_reader(ffmpeg), owned_workspace(work_parent) as work:
            report['toolkit_preparation'] = preparer.prepare(artifact, model, tokenizer, work / 'toolkit',
                personal_noncommercial=True, cancelled=check)
            app = application.LibraryApp(work / 'library')
            manifest_path, manifest_sha = kx47_omnivoice.prepare_profile(reference, REFERENCE_TEXT,
                work / 'toolkit', work / 'voice-profile', name='Public current-product OmniVoice',
                languages=('uk',), device='CPU-AVX2', authorized=True, cancelled=check,
                return_manifest_sha=True)
            store = EngineProfileStore(app.root)
            profile = store.register(manifest_path, expected_sha256=manifest_sha, cancelled=check)
            manifest = LocalModelManifest.load(manifest_path, expected_sha256=manifest_sha)
            before = manifest.verify(require_complete=True, require_unlinked=True, cancelled=check)
            require(manifest.settings['runtime_family'] == contract.FAMILY, 'Wrong registered runtime family.')
            registry = configured_voice_registry(app.root, ffmpeg=ffmpeg)
            voice = 'local-' + profile.id + ':voice'
            selected = registry.engines['local-' + profile.id]
            require(type(selected) is kx47_omnivoice.OmniVoiceEngine,
                    'Configured registry selected another engine.')
            voices = registry.voices(cancelled=check)
            require(sum(item.id == voice and item.languages == ('uk',) for item in voices) == 1,
                    'The saved current-product profile is absent or has changed languages.')
            identity = registry.cache_identity(voice, cancelled=check)
            broker = ResourceBroker.for_app(app.root, limits=ResourceLimits(
                cpu_slots=2, memory_bytes=4 * 1024**3, disk_bytes=4 * 1024**3,
                min_free_disk_bytes=256 * 1024**2))
            report['declared_resource_pool'] = broker.limits.to_dict()
            report['memory_boundary'] = 'Cooperative whole-pool reservation; no measured RSS/physical-memory cap.'
            observer = NativeObservation(adapter, capture_process, JobProcess, broker, adapter.WORKER)
            report['reader'] = run_reader(app, work, args.output, registry, voice, broker, observer, check)
            registry = configured_voice_registry(app.root, ffmpeg=ffmpeg)
            require(registry.cache_identity(voice, cancelled=check) == identity,
                    'The saved profile/runtime changed after reopening.')
            stopped = report['reader']['inference_stop']
            require(stopped['status'] == 'LOG_OBSERVED_INFERENCE_STOP_SETTLED',
                    'Studio reuse cannot precede admitted inference Stop.')
            report['studio'] = run_studio(work, args.output, registry, voice, broker, ffmpeg, observer, check)
            require(report['studio']['native_lease']['id'] != stopped['lease']['id'],
                    'Studio reused the stopped operation lease instead of fresh admission.')
            report['reuse_after_inference_stop'] = {
                'status': 'SAME_PROFILE_STUDIO_SYNTHESIS_AND_CACHED_REOPEN_PASS',
                'stopped_pid': stopped['pid'], 'stopped_lease_id': stopped['lease']['id'],
                'studio_lease_id': report['studio']['native_lease']['id'],
                'profile_cache_identity': identity, 'same_broker': True,
                'cached_reopen_native_calls': 0,
            }
            require(manifest.verify(require_complete=True, require_unlinked=True, cancelled=check) == before,
                    'The selected profile changed.')
            require(bounded_bytes(reference, REFERENCE['bytes']) == reference_raw, 'The public reference changed.')
            require(runtime.verify_runtime(media) == report['ffmpeg_runtime'], 'The selected media runtime changed.')
            with adapter.runtime(work / 'toolkit', check,
                    interpreter_sha=manifest.settings['interpreter_sha256'],
                    manifest_sha=manifest.settings['toolkit_manifest_sha256']):
                pass
            require(broker.snapshot()['leases'] == [], 'Current-product resource ownership did not settle.')
            report['profile'] = {'id': profile.id, 'voice': voice, 'manifest_sha256': manifest_sha,
                                 'runtime_family': contract.FAMILY, 'cache_identity': identity}
        require(not work.exists(), 'The owned disposable library/profile/toolkit workspace remains.')
        report['module_origins'] = loaded_origins(product)
        report['product_source_after'] = source_identity(product, PRODUCT_COMMIT, product=True)
        report['controller_source_after'] = source_identity(control, args.control_commit)
        checked_source(product, prep_path)
        report['status'] = 'CURRENT_SOURCE_APPLICATION_PATH_PASS'
    except BaseException as error:
        failure = error
    report['elapsed_seconds'] = round(monotonic() - started, 3)
    finish_report(args.output, report, failure)
    print(json.dumps({'status': report['status'], 'product_commit': PRODUCT_COMMIT,
                      'reader_native_success': 1, 'studio_native_success': 1,
                      'observed_live_worker_stop': 1, 'observed_inference_stop': 1,
                       'cached_studio_native_calls': 0}, ensure_ascii=True))
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('product', 'artifact', 'model', 'tokenizer', 'reference', 'ffmpeg-runtime', 'work-parent', 'output'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--control-commit', required=True)
    parser.add_argument('--allow-public-reference', action='store_true')
    parser.add_argument('--personal-noncommercial', action='store_true')
    args = parser.parse_args(argv)
    require(sys.platform == 'win32' and struct.calcsize('P') == 8 and sys.version_info[:3] == (3, 11, 18),
            'Use the selected Windows x64 CPython 3.11.18 controller.')
    require(sys.flags.isolated and sys.dont_write_bytecode and sys.flags.utf8_mode,
            'Invoke with -I -B -X utf8.')
    require(args.allow_public_reference and args.personal_noncommercial,
            'Explicitly acknowledge the fixed public reference and existing personal model terms.')
    product = args.product.resolve(strict=True)
    control = Path(__file__).resolve(strict=True).parents[2]
    args.output = args.output.resolve(strict=False)
    independent_path(product, (control,))
    independent_path(args.output, (product, control))
    source_identity(product, PRODUCT_COMMIT, product=True)
    source_identity(control, args.control_commit)
    checked_source(control, Path(__file__))
    for name in ('carr_library', 'bootstrap'):
        require(name not in sys.modules and importlib.util.find_spec(name) is None,
                'An ambient application package was present before exact source admission.')
    sys.path[:0] = [str(product / 'carr-library/src'), str(product / 'carr-library')]
    run(args, product, control)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
