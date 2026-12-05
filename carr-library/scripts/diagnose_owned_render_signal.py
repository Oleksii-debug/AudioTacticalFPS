"""Isolate a silent owned render endpoint after every NVDA process has exited.

This diagnostic plays a bounded native PCM calibration on the newly owned
virtual adapter. Its samples and report are separate from all NVDA acceptance
files. It can never qualify speech, a product scenario, or physical hearing.
"""
from __future__ import annotations

import argparse
import ctypes
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import struct
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]


def require(value, message):
    if not value:
        raise RuntimeError(message)


def load_gain():
    path = ROOT / 'scripts/prepare_owned_audio_gain.py'
    spec = importlib.util.spec_from_file_location('_calibration_owned_gain', path)
    require(spec is not None and spec.loader is not None, 'Owned admission helper is absent.')
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    require(Path(module.__file__).resolve() == path.resolve(), 'Admission origin changed.')
    return module


def read_json(path, limit=16 * 1024**2):
    require(path.is_file() and not path.is_symlink() and 0 < path.stat().st_size <= limit,
            'A bounded ordinary original receipt is required.')
    return json.loads(path.read_text(encoding='utf-8-sig'))


def admit_completed_speech(reports, commit, endpoint):
    require(set(reports) == {'source', 'research-en', 'research-uk'},
            'All three original speech scenarios must finish first.')
    pids = []
    for name, result in reports.items():
        require(result.get('source_commit') == commit and result.get('mode') == 'source',
                'Speech evidence belongs to another source.')
        require(result.get('selected_render_endpoint') == endpoint,
                'Speech evidence belongs to another render endpoint.')
        shutdown = result.get('nvda_shutdown', {})
        startup = result.get('nvda_startup' if name == 'source' else 'nvda', {})
        pid = startup.get('nvda_pid' if name == 'source' else 'pid')
        require(type(pid) is int and pid > 0 and shutdown.get('owned_pid') == pid
                and shutdown.get('status') == 'PASS'
                and shutdown.get('forced_termination') is False
                and type(shutdown.get('exit_code')) is int and shutdown['exit_code'] == 0,
                'Each exact owned NVDA process must have exited normally before calibration.')
        pids.append(pid)
    return pids


def require_exited(pids):
    """A reused, live or inaccessible PID refuses calibration; never kill it."""
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int32, ctypes.c_uint32]
    kernel.OpenProcess.restype = ctypes.c_void_p
    kernel.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    kernel.WaitForSingleObject.restype = ctypes.c_uint32
    kernel.CloseHandle.argtypes = [ctypes.c_void_p]
    kernel.CloseHandle.restype = ctypes.c_int32
    for pid in pids:
        ctypes.set_last_error(0)
        handle = kernel.OpenProcess(0x00100000, 0, pid)  # SYNCHRONIZE only.
        if not handle:
            require(ctypes.get_last_error() == 87, 'A prior NVDA PID could not be proven absent.')
            continue
        primary = None
        try:
            require(kernel.WaitForSingleObject(handle, 0) == 0,
                    'A prior NVDA PID is still live or has been reused.')
        except BaseException as exc:
            primary = exc
            raise
        finally:
            try:
                require(kernel.CloseHandle(handle) != 0, 'Owned observation handle did not close.')
            except BaseException as cleanup:
                if primary is None:
                    raise
                primary.add_note('Owned process observation cleanup also failed: ' + str(cleanup))


def tone(fmt, start, count):
    require(fmt.kind == 'float' and fmt.bits == fmt.valid_bits == 32
            and fmt.channels == 2 and fmt.sample_rate == 48000 and fmt.block_align == 8,
            'This diagnostic requires the actually observed owned stereo float32/48kHz format.')
    require(type(start) is int and type(count) is int and 0 <= start <= 72000
            and 0 < count <= 72000 - start, 'The calibration exceeds its 1.5-second bound.')
    return b''.join(struct.pack('<ff', value, value) for value in (
        .125 * math.sin(2 * math.pi * 440 * index / fmt.sample_rate)
        for index in range(start, start + count)))


def backend_type(capture):
    class Calibration(capture._NativeWasapi):
        def __init__(self, endpoint_id):
            super().__init__(endpoint_id)
            self.renderer = None
            self.render_started = False
            self.sent_frames = 0
            self.sent_digest = hashlib.sha256()
            self.cleanup_complete = False

        def __enter__(self):
            super().__enter__()
            try:
                tone(self.format, 0, 1)  # Refuse an unexpected format before rendering.
                iid = capture._guid('1CB9AD4C-DBFA-4C32-B178-C2F568A703B2')
                self.renderer = self._interface(self.device, 3,
                    (ctypes.POINTER(capture.GUID), capture.U32, capture.PTR),
                    (ctypes.byref(iid), 1, None), 'IMMDevice.Activate(calibration IAudioClient)')
                fmt = ctypes.create_string_buffer(self.format.raw, len(self.format.raw))
                self._call(self.renderer, 3,
                    (capture.I32, capture.U32, capture.I64, capture.I64, capture.PTR, capture.PTR),
                    (0, 0, 10_000_000, 0, ctypes.cast(fmt, capture.PTR), None),
                    'IAudioClient.Initialize(shared calibration render)')
                size = capture.U32()
                self._call(self.renderer, 4, (ctypes.POINTER(capture.U32),),
                           (ctypes.byref(size),), 'IAudioClient.GetBufferSize(calibration)')
                require(0 < size.value <= 96000, 'Calibration buffer exceeds two seconds.')
                self.render_frames = size.value
                iid = capture._guid('F294ACFC-3146-4483-A7BF-ADDCA7C260E2')
                self.render = self._interface(self.renderer, 14,
                    (ctypes.POINTER(capture.GUID),), (ctypes.byref(iid),),
                    'IAudioClient.GetService(IAudioRenderClient)')
                return self
            except BaseException as primary:
                try:
                    self.close()
                except BaseException as cleanup:
                    primary.add_note('Calibration setup cleanup also failed: ' + str(cleanup))
                raise

        def pump(self):
            if self.sent_frames == 72000:
                return
            padding = capture.U32()
            self._call(self.renderer, 6, (ctypes.POINTER(capture.U32),),
                       (ctypes.byref(padding),), 'IAudioClient.GetCurrentPadding(calibration)')
            require(padding.value <= self.render_frames, 'Calibration padding is invalid.')
            count = min(self.render_frames - padding.value, 72000 - self.sent_frames)
            if not count:
                return
            payload = tone(self.format, self.sent_frames, count)
            target = capture.PTR()
            self._call(self.render, 3, (capture.U32, capture.PPTR),
                       (count, ctypes.byref(target)), 'IAudioRenderClient.GetBuffer(calibration)')
            written = False
            primary = None
            try:
                require(bool(target.value), 'Calibration render buffer is null.')
                ctypes.memmove(target, payload, len(payload))
                written = True
            except BaseException as exc:
                primary = exc
                raise
            finally:
                try:
                    self._call(self.render, 4, (capture.U32, capture.U32),
                               (count if written else 0, 0), 'IAudioRenderClient.ReleaseBuffer(calibration)')
                except BaseException as cleanup:
                    if primary is None:
                        raise
                    primary.add_note('Calibration release also failed: ' + str(cleanup))
            self.sent_frames += count
            self.sent_digest.update(payload)

        def start(self):
            super().start()
            self.pump()
            self._call(self.renderer, 10, (), (), 'IAudioClient.Start(calibration render)')
            self.render_started = True

        def packet(self, remaining_bytes):
            self.pump()
            return super().packet(remaining_bytes)

        def close(self):
            problem = None
            if self.render_started:
                try:
                    self._call(self.renderer, 11, (), (), 'IAudioClient.Stop(calibration render)')
                except BaseException as exc:
                    problem = exc
                self.render_started = False
            try:
                super().close()
            except BaseException as cleanup:
                if problem is None:
                    raise
                problem.add_note('Calibration capture cleanup also failed: ' + str(cleanup))
            if problem is not None:
                raise problem
            self.cleanup_complete = True
    return Calibration


def owned_calibration_targets(rows, selected):
    """The vendor's two inputs are probed serially, never concurrently.

    This is solely a post-NVDA diagnostic. It does not change the explicitly
    selected Speakers route used by every original speech acceptance check.
    """
    require(type(rows) is list and len(rows) == 2 and selected in rows
            and selected.get('form_factor') == 1,
            'Require the original selected Speakers endpoint and its sole owned Line sibling.')
    require(all(type(row) is dict and set(row) == set(selected)
                and type(row.get('form_factor')) is int
                and row.get('state') == 1 and row.get('data_flow') == 'eRender'
                and row.get('connector_count') == 1
                and row.get('adapter_instance_id') == selected['adapter_instance_id']
                and row.get('adapter_device_id') == selected['adapter_device_id'] for row in rows),
            'The diagnostic may only use the exact same newly owned active adapter.')
    require({row['form_factor'] for row in rows} == {1, 2}
            and len({row['endpoint_id'] for row in rows}) == 2,
            'The owned input pair must contain distinct Speakers and Line render endpoints.')
    line = next(row for row in rows if row['form_factor'] == 2)
    return ((selected, 'render-calibration'), (line, 'line-render-calibration'))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--evidence-directory', type=Path, required=True)
    parser.add_argument('--source-commit', required=True)
    args = parser.parse_args(argv)
    gain = load_gain()
    gain.admit_source(args.source_commit)
    for command in (['ls-files', '--error-unmatch', '--', 'scripts/diagnose_owned_render_signal.py'],
                    ['diff', '--no-ext-diff', '--exit-code', 'HEAD', '--', 'scripts/diagnose_owned_render_signal.py']):
        require(subprocess.run(['git', '--no-replace-objects', *command], cwd=ROOT,
                               capture_output=True, timeout=10).returncode == 0,
                'Use only the exact committed calibration helper.')
    evidence = args.evidence_directory.resolve(strict=True)
    require(evidence == ROOT / 'nvda-source-results', 'Use the exact isolated source-run evidence directory.')
    audio = read_json(evidence / 'nvda-audio.json')
    observation = read_json(evidence / 'nvda-render-endpoints.json')
    endpoint = gain.admit_owned_endpoint(audio, observation,
        runner_temp=Path(os.environ['RUNNER_TEMP']).resolve(strict=True),
        run_id=os.environ['GITHUB_RUN_ID'], run_attempt=os.environ['GITHUB_RUN_ATTEMPT'])
    reports = {name: read_json(evidence / name / 'result.json')
               for name in ('source', 'research-en', 'research-uk')}
    pids = admit_completed_speech(reports, args.source_commit, endpoint)
    require_exited(pids)
    endpoints = gain.load('windows_render_endpoints')

    def observe_owned_topology():
        rows = endpoints.observe_endpoints(timeout=10.0)
        selected = endpoints.select_endpoint(rows, endpoint['adapter_instance_id'], form_factor=1)
        require([row for row in rows if row['endpoint_id'] == selected] == [endpoint],
                'The complete owned endpoint topology changed before or after calibration.')
        return [row for row in rows if row['adapter_instance_id'] == endpoint['adapter_instance_id']]

    topology_before = observe_owned_topology()
    targets = owned_calibration_targets(topology_before, endpoint)
    capture = gain.load('windows_wasapi_capture')
    previous = None
    for target, directory in targets:
        require(previous is None or previous.cleanup_complete,
                'The preceding render/capture must close before opening the other cable input.')
        require(observe_owned_topology() == topology_before,
                'The exact owned endpoint pair changed between serial diagnostics.')
        output = evidence / directory
        output.mkdir(exist_ok=False)
        backend = backend_type(capture)(target['endpoint_id'])
        result = dict(schema=1, scope='NON_NVDA_DIAGNOSTIC_ONLY', source_commit=args.source_commit,
                      nvda_acceptance='NOT_RUN', physical_hearing='NOT_RUN', endpoint=target,
                      native_speech_endpoint=endpoint,
                      prior_speech_status={name: row['status'] for name, row in reports.items()},
                      prior_nvda_processes_exited=pids, waveform_hz=440, waveform_seconds=1.5,
                      waveform_peak=.125, capture_seconds=3.0, topology_before=topology_before)
        try:
            result['observation'] = capture._capture_session(backend, target['endpoint_id'],
                output / 'calibration-only.wav', 3.0, 2 * 1024**2)
            result['status'] = 'NONZERO_LOOPBACK_OBSERVED'
        except capture.CaptureError as exc:
            result.update(status='CALIBRATION_DID_NOT_QUALIFY', observation=exc.evidence, error=str(exc))
        result.update(rendered_frames=backend.sent_frames,
                      rendered_sha256=backend.sent_digest.hexdigest(),
                      render_capture_closed=backend.cleanup_complete)
        result['topology_after'] = observe_owned_topology()
        require(result['topology_after'] == topology_before,
                'The complete owned two-input topology changed during calibration.')
        with (output / 'diagnostic-only.json').open('x', encoding='utf-8') as stream:
            json.dump(result, stream, indent=2)
            stream.write('\n')
        print(json.dumps({key: value for key, value in result.items() if key != 'observation'}), flush=True)
        previous = backend
    return 0  # Diagnostics never rewrite or replace any preceding native acceptance outcome.


if __name__ == '__main__':
    raise SystemExit(main())
