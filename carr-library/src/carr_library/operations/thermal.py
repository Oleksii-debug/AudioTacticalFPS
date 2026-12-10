"""Opt-in cooperative thermal stop for an explicitly selected NVIDIA GPU.

The adapter queries the installed driver; it never installs a driver, uses the
network or guesses a CPU temperature. A missing, invalid or overdue observation
latches Stop. This is not a hardware safety interlock or a CPU sensor.
"""
from dataclasses import dataclass
from datetime import datetime
import os
from pathlib import Path
import re
import math
import threading
import time


_UUID = re.compile(r'GPU-[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\Z')
_QUERY_TIMEOUT = 2.0
_POLL_SECONDS = 2.0
_MAX_AGE_SECONDS = 6.0


class ThermalError(RuntimeError):
    """No trustworthy observation is available, or the chosen limit was reached."""


@dataclass(frozen=True)
class ThermalPolicy:
    gpu_uuid: str
    maximum_celsius: int

    def __post_init__(self):
        if (type(self.gpu_uuid) is not str or not _UUID.fullmatch(self.gpu_uuid)
                or type(self.maximum_celsius) is not int
                or not 1 <= self.maximum_celsius <= 120):
            raise ValueError('Enter an exact NVIDIA GPU UUID and a temperature limit from 1 to 120 C.')

    def to_dict(self):
        return {'gpu_uuid': self.gpu_uuid, 'maximum_celsius': self.maximum_celsius}

    @classmethod
    def from_dict(cls, value):
        if type(value) is not dict or set(value) != {'gpu_uuid', 'maximum_celsius'}:
            raise ValueError('Unsupported thermal policy fields.')
        return cls(**value)


def _driver_tool():
    if os.name == 'nt':
        system = Path(os.environ.get('SystemRoot', r'C:\Windows'))
        program_files = Path(os.environ.get('ProgramW6432', os.environ.get('ProgramFiles', r'C:\Program Files')))
        paths = (system / 'System32' / 'nvidia-smi.exe',
                 program_files / 'NVIDIA Corporation' / 'NVSMI' / 'nvidia-smi.exe')
    else:
        paths = (Path('/usr/bin/nvidia-smi'),)
    for path in paths:
        if path.is_absolute() and path.is_file():
            return path
    raise ThermalError('Selected NVIDIA thermal telemetry is unavailable; no work started or continued.')


def parse_nvidia_sample(raw, policy, *, now):
    if type(raw) is not bytes or not 0 < len(raw) <= 512:
        raise ThermalError('Invalid NVIDIA thermal telemetry; no work started or continued.')
    try:
        # Exactly one selected GPU, Celsius, and the driver's query timestamp.
        # This timestamp does not certify the physical sensor's update interval.
        row = raw.decode('ascii').strip().splitlines()
        if len(row) != 1:
            raise ValueError
        uuid, temperature, timestamp = (part.strip() for part in row[0].split(','))
        if uuid.casefold() != policy.gpu_uuid.casefold() or not re.fullmatch(r'[0-9]{1,3}(?:\.[0-9]{1,6})?', temperature):
            raise ValueError
        celsius = float(temperature)
        queried = datetime.strptime(timestamp, '%Y/%m/%d %H:%M:%S.%f')
        if not 0 <= celsius <= 150 or abs((now - queried).total_seconds()) > _MAX_AGE_SECONDS:
            raise ValueError
    except (ValueError, UnicodeError, TypeError):
        raise ThermalError('Invalid or stale NVIDIA thermal telemetry; no work started or continued.') from None
    return celsius


def read_nvidia_temperature(policy):
    command = [str(_driver_tool()), '--id=' + policy.gpu_uuid,
               '--query-gpu=uuid,temperature.gpu,timestamp', '--format=csv,noheader,nounits']
    from ..audio.capture_process import run_process, wait_for_cleanup
    from ..audio.capture_types import AudioBudget, AudioError, AudioCleanupPending
    # Explicit environment, no inherited model/API credentials or report paths.
    env = {'LC_ALL': 'C', 'LANG': 'C'}
    if os.name == 'nt':
        system = os.environ.get('SystemRoot', r'C:\Windows')
        env.update(SystemRoot=system, WINDIR=system,
                   PATH=str(Path(system) / 'System32'))
    try:
        result = run_process(command, budget=AudioBudget(timeout=_QUERY_TIMEOUT,
                             max_log_bytes=1024, max_output_bytes=4096,
                             reserve_disk_bytes=0), env=env, owned_tree=True)
    except AudioCleanupPending as exc:
        # Keep the query's owner and enclosing resource lease until quiescent.
        wait_for_cleanup(exc)
        raise ThermalError('Selected NVIDIA thermal telemetry is unavailable; no work started or continued.') from None
    except (OSError, AudioError):
        raise ThermalError('Selected NVIDIA thermal telemetry is unavailable; no work started or continued.') from None
    return parse_nvidia_sample(result.stdout, policy, now=datetime.now())


class ThermalMonitor:
    """One lease owns one bounded, latched read-only telemetry monitor.

    The first observation precedes heavy work. Subsequent observations occur even
    while the worker is in a native call. The lease's existing cancellation
    callbacks remain the authority for cleanup; no foreign process is killed.
    """
    def __init__(self, policy):
        if type(policy) is not ThermalPolicy:
            raise TypeError('Use a typed thermal policy.')
        self.policy = policy
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._fault = None
        self._sampled = None
        self._thread = None

    def _latch(self, message):
        with self._lock:
            if self._fault is None:
                self._fault = message

    def _sample(self):
        started = time.monotonic()
        with self._lock:
            if self._fault is not None:
                return
            if self._sampled is not None and started - self._sampled > _MAX_AGE_SECONDS:
                self._fault = 'Invalid or stale NVIDIA thermal telemetry; no work started or continued.'
                return
        try:
            value = read_nvidia_temperature(self.policy)
            if (type(value) not in (int, float) or not math.isfinite(value) or not 0 <= value <= 150
                    or time.monotonic() - started > _MAX_AGE_SECONDS):
                raise ThermalError('Invalid or stale NVIDIA thermal telemetry; no work started or continued.')
            if value >= self.policy.maximum_celsius:
                raise ThermalError('Selected NVIDIA thermal limit reached; stop and retain completed checkpoints.')
        except ThermalError as exc:
            self._latch(str(exc))
        except Exception:
            self._latch('Selected NVIDIA thermal telemetry is unavailable; no work started or continued.')
        else:
            with self._lock:
                if self._fault is None:
                    finished = time.monotonic()
                    if self._sampled is not None and finished - self._sampled > _MAX_AGE_SECONDS:
                        self._fault = 'Invalid or stale NVIDIA thermal telemetry; no work started or continued.'
                    else:
                        self._sampled = finished

    def fault(self):
        with self._lock:
            if self._fault is None and (self._sampled is None
                    or time.monotonic() - self._sampled > _MAX_AGE_SECONDS):
                self._fault = 'Invalid or stale NVIDIA thermal telemetry; no work started or continued.'
            return self._fault

    def _run(self):
        while not self._stop.wait(_POLL_SECONDS):
            self._sample()
            if self.fault() is not None:
                return

    def start(self):
        if self._thread is not None:
            raise RuntimeError('Thermal monitor already started.')
        self._sample()
        failure = self.fault()
        if failure is not None:
            raise ThermalError(failure)
        thread = threading.Thread(target=self._run, name='carr-thermal-monitor', daemon=True)
        thread.start()
        self._thread = thread

    def close(self):
        self._stop.set()
        if self._thread is not None:
            # Native cleanup may exceed the query deadline. Do not release the
            # resource lease while the telemetry process is still owned.
            self._thread.join()
