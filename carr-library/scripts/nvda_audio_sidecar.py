"""Own a bounded, asynchronous read-only session sampler during native speech.

This diagnostic never establishes audio acceptance. The operation has one
absolute 16-second deadline; existing owned-family cleanup remains a barrier
before NVDA or the private directory may be released.
"""
from __future__ import annotations

from hashlib import sha256
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import threading
import time

from carr_library.audio.capture_process import start_owned_process, stop_owned_process, wait_for_cleanup
from carr_library.audio.cleanup import CleanupOwner
from carr_library.audio.capture_types import AudioCleanupPending


ROOT = Path(__file__).resolve().parents[2]
SOURCES = (
    '.github/scripts/windows_nvda_audio_sessions.py',
    'carr-library/scripts/windows_render_endpoints.py',
    'carr-library/scripts/nvda_audio_sidecar.py',
)
MAX_REPORT_BYTES = 4 * 1024**2
DEADLINE_SECONDS = 16.0
POLL_SECONDS = .05


def _regular_bytes(path, maximum):
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_size > maximum
            or getattr(info, 'st_file_attributes', 0) & 0x400):
        raise ValueError('The session diagnostic must be a bounded regular file.')
    with path.open('rb') as stream:
        raw = stream.read(maximum + 1)
    if len(raw) != info.st_size or len(raw) > maximum:
        raise ValueError('The session diagnostic changed or exceeded its byte bound.')
    return raw


def _error(error):
    return (type(error).__name__ + ': ' + str(error))[:2048]


def _sampler_executable():
    # A Windows venv's python.exe redirects to a second process. This helper
    # uses only the standard library and the explicitly bound endpoint module,
    # so use the current runtime's base interpreter directly and retain the
    # exact created-process PID as the observer identity.
    selected = (getattr(sys, '_base_executable', None)
                if sys.platform == 'win32' else sys.executable)
    if (type(selected) is not str or not selected or '\x00' in selected
            or not Path(selected).is_absolute()):
        raise ValueError('The sampler requires the current absolute base interpreter.')
    executable = Path(selected).resolve(strict=True)
    if not stat.S_ISREG(executable.stat().st_mode):
        raise ValueError('The sampler interpreter must be a regular executable file.')
    return str(executable)


class AudioSessionSampler:
    """One worker owns launch, deadline enforcement and native-family cleanup."""

    def __init__(self, nvda, endpoint_id, private, report_directory, evidence):
        if (type(endpoint_id) is not str or not endpoint_id or '\x00' in endpoint_id
                or endpoint_id.casefold() == 'default'):
            raise ValueError('The sampler requires the exact admitted render endpoint.')
        if (type(getattr(nvda, 'pid', None)) is not int or not 0 < nvda.pid < 2**32
                or nvda.poll() is not None):
            raise ValueError('The sampler requires the live owned NVDA process.')
        self.nvda, self.pid = nvda, nvda.pid
        self.endpoint_id, self.evidence = endpoint_id, evidence
        self.executable = _sampler_executable()
        self.report_directory = Path(report_directory).resolve(strict=True)
        private = Path(private).resolve(strict=True)
        self.directory = private / 'audio-session-sampler'
        self.directory.mkdir(mode=0o700)
        self.output = self.directory / 'sessions.json'
        self.stop_file = self.directory / 'stop'
        if os.path.lexists(self.output) or os.path.lexists(self.stop_file):
            raise ValueError('The private sampler output and stop paths must be absent.')
        self.sources = {name: sha256(_regular_bytes(ROOT / name, MAX_REPORT_BYTES)).hexdigest()
                        for name in SOURCES}
        self.command = [self.executable, '-I', '-B', '-X', 'utf8',
                        str(ROOT / SOURCES[0]), '--selected-endpoint-id', endpoint_id,
                        '--nvda-pid', str(self.pid), '--output', str(self.output),
                        '--stop-file', str(self.stop_file), '--seconds', '12',
                        '--interval', '0.25', '--timeout-seconds', '2']
        self.cancel = threading.Event()
        self.launch_allowed = threading.Event()
        self.done = threading.Event()
        self.interrupt = None
        self.collected = False
        self.started = time.monotonic()
        self.deadline = self.started + DEADLINE_SECONDS
        self.evidence.update(status='STARTING', nvda_pid=self.pid, selected_endpoint_id=endpoint_id,
                             observer_executable=self.executable,
                             invoking_python_executable=sys.executable,
                             seconds=12, interval_seconds=.25, snapshot_timeout_seconds=2,
                             external_deadline_seconds=DEADLINE_SECONDS,
                             source_files_sha256=self.sources, family_quiescent=False)
        self.worker = threading.Thread(target=self._run, name='owned-nvda-session-sampler', daemon=True)

    def start(self):
        try:
            self.worker.start()
            self.launch_allowed.set()
            return self
        except BaseException as error:
            # Thread.start may raise while waiting for an already created
            # thread. That worker cannot launch a child until this handoff.
            self.evidence.update(status='DIAGNOSTIC_ERROR', startup_error=_error(error))
            self.cancel.set()
            self.launch_allowed.set()
            if self.worker.ident is not None:
                while not self.done.is_set():
                    try:
                        self.done.wait(POLL_SECONDS)
                    except (KeyboardInterrupt, SystemExit) as later:
                        error.add_note('Sampler startup cleanup was also interrupted: ' + _error(later))
                self.worker.join()
            # A not-yet-entered worker will see cancellation before reading
            # NVDA or private paths. A never-created thread needs no wait.
            self.evidence['family_quiescent'] = True
            raise

    def _run(self):
        process = None
        try:
            allowed = self.launch_allowed.wait(max(0.0, self.deadline - time.monotonic()))
            if not allowed or self.cancel.is_set() or time.monotonic() >= self.deadline:
                raise TimeoutError('The diagnostic expired before its worker started.')
            if self.nvda.poll() is not None or self.nvda.pid != self.pid:
                raise RuntimeError('The admitted NVDA process ended before diagnostic launch.')
            # This call and all native sampling run outside the GUI thread.
            process = start_owned_process(self.command, cwd=str(ROOT),
                                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            self.evidence.update(status='SAMPLING', diagnostic_pid=process.pid)
            while True:
                if self.cancel.is_set():
                    raise InterruptedError('The owner interrupted the diagnostic.')
                if time.monotonic() >= self.deadline:
                    raise TimeoutError('The diagnostic exceeded its absolute 16-second deadline.')
                if self.nvda.poll() is not None or self.nvda.pid != self.pid:
                    raise RuntimeError('The admitted NVDA process ended during the diagnostic.')
                code = process.poll()
                if code is not None:
                    self.evidence['returncode'] = code
                    break
                self.cancel.wait(POLL_SECONDS)
        except BaseException as error:
            self.evidence.update(status='DIAGNOSTIC_ERROR', error=_error(error))
            if isinstance(error, (KeyboardInterrupt, SystemExit)):
                self.interrupt = error
        finally:
            def close_family():
                if process is not None and stop_owned_process(process) is False:
                    raise RuntimeError('The diagnostic family has not confirmed shutdown.')
                return True
            try:
                close_family()
                self.evidence['family_quiescent'] = True
            except BaseException as error:
                self.evidence.update(status='DIAGNOSTIC_ERROR', cleanup_error=_error(error))
                if isinstance(error, (KeyboardInterrupt, SystemExit)):
                    self.interrupt = error
                # Preserve the existing retention barrier even if the first
                # cleanup call is interrupted or cannot confirm its family.
                # This operation already has an owned worker. A second
                # Thread.start handoff must not lose the retained family.
                pending = AudioCleanupPending('The diagnostic family still owns its private paths.',
                                              cleanup_owner=CleanupOwner(close_family))
                try:
                    wait_for_cleanup(pending)
                except (KeyboardInterrupt, SystemExit) as error:
                    self.interrupt = error
                self.evidence['family_quiescent'] = True
            finally:
                self.evidence['elapsed_seconds'] = max(0.0, time.monotonic() - self.started)
                self.done.set()

    def collect(self):
        """Collect before NVDA shutdown; never release an unsettled owned child.

        Normal completion lets the child finish its own 12-second window. The
        stop sentinel stays absent: writing it before the child's CLI admission
        would race its required initial-absence check. An interrupt uses the
        existing owned-family stop path, and never resets the original deadline.
        """
        interrupted = None
        while not self.done.is_set():
            try:
                self.done.wait(POLL_SECONDS)
            except (KeyboardInterrupt, SystemExit) as error:
                if interrupted is None:
                    interrupted = error
                self.cancel.set()
        self.worker.join()
        if not self.collected:
            self.collected = True
            try:
                if not self.evidence['family_quiescent']:
                    raise RuntimeError('The diagnostic family did not confirm shutdown.')
                if any(sha256(_regular_bytes(ROOT / name, MAX_REPORT_BYTES)).hexdigest() != digest
                       for name, digest in self.sources.items()):
                    raise RuntimeError('An admitted diagnostic helper changed during sampling.')
                raw = _regular_bytes(self.output, MAX_REPORT_BYTES)
                payload = json.loads(raw)
                if (type(payload) is not dict or payload.get('schema') != 1
                        or payload.get('kind') != 'carr-nvda-audio-session-samples'
                        or payload.get('selected_endpoint_id') != self.endpoint_id
                        or payload.get('nvda_pid') != self.pid
                        or payload.get('observer_pid') != self.evidence.get('diagnostic_pid')
                        or payload.get('routing_changed') is not False
                        or payload.get('volume_changed') is not False
                        or payload.get('audio_generated') is not False
                        or payload.get('source_script_sha256') != self.sources[SOURCES[0]]
                        or payload.get('endpoint_helper_sha256') != self.sources[SOURCES[1]]):
                    bindings = dict(schema=1, kind='carr-nvda-audio-session-samples',
                                    selected_endpoint_id=self.endpoint_id, nvda_pid=self.pid,
                                    observer_pid=self.evidence.get('diagnostic_pid'),
                                    routing_changed=False, volume_changed=False, audio_generated=False,
                                    source_script_sha256=self.sources[SOURCES[0]],
                                    endpoint_helper_sha256=self.sources[SOURCES[1]])
                    self.evidence['rejected_binding_fields'] = (
                        ['payload_type'] if type(payload) is not dict else
                        [key for key, value in bindings.items()
                         if type(payload.get(key)) is not type(value) or payload.get(key) != value])
                    # Preserve the bounded original as rejected evidence only.
                    # No invalid report reaches the OBSERVED publication path.
                    rejected = self.report_directory / 'audio-session-samples-rejected.json'
                    with rejected.open('xb') as stream:
                        if stream.write(raw) != len(raw):
                            raise OSError('Incomplete retained rejected diagnostic write.')
                    self.evidence.update(rejected_report_file=rejected.name,
                                         rejected_report_bytes=len(raw),
                                         rejected_report_sha256=sha256(raw).hexdigest())
                    raise ValueError('The diagnostic payload does not bind the owned PID and endpoint.')
                destination = self.report_directory / 'audio-session-samples.json'
                with destination.open('xb') as stream:
                    if stream.write(raw) != len(raw):
                        raise OSError('Incomplete retained diagnostic write.')
                self.evidence.update(report_file=destination.name, report_bytes=len(raw),
                                     report_sha256=sha256(raw).hexdigest(),
                                     sampler_status=payload.get('status'),
                                     sample_count=payload.get('sample_count'),
                                     ended_by=payload.get('ended_by'),
                                     actual_native=payload.get('actual_native'))
                if self.evidence.get('status') != 'DIAGNOSTIC_ERROR':
                    self.evidence['status'] = ('OBSERVED' if self.evidence.get('returncode') == 0
                        and payload.get('status') == 'OBSERVED' else 'DIAGNOSTIC_ERROR')
            except Exception as error:
                self.evidence.update(status='DIAGNOSTIC_ERROR', collection_error=_error(error))
        if interrupted is not None:
            raise interrupted
        if self.interrupt is not None:
            raise self.interrupt
        return self.evidence


def start_audio_sampler(nvda, endpoint_id, private, report_directory, report):
    """A diagnostic admission failure remains explicit and cannot qualify PCM."""
    evidence = dict(schema=1, status='NOT_RUN', audio_acceptance='NOT_ESTABLISHED',
                    audio_settings_changed=False)
    report['audio_session_sampler'] = evidence
    if endpoint_id is None:
        evidence['reason'] = 'No explicit admitted render endpoint is available.'
        return None
    try:
        return AudioSessionSampler(nvda, endpoint_id, private, report_directory, evidence).start()
    except Exception as error:
        evidence.update(status='DIAGNOSTIC_ERROR', error=_error(error))
        return None
