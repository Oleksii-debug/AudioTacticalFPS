"""Bind native qualification to a live member of its existing private Job.

These helpers only observe retained process handles. They never search by image
name, adopt a foreign PID, terminate on admission, or replace JobProcess cleanup.
"""
from __future__ import annotations

import ctypes
import importlib
import json
from pathlib import Path
import re
from time import monotonic


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def installed_owner(project):
    """Reuse normally installed ownership modules from the exact checkout."""
    project = Path(project).resolve(strict=True)
    names = (
        'carr_library.audio.capture_process', 'carr_library.audio.windows_job',
        'carr_library.audio.capture_types', 'carr_library.audio.cleanup',
    )
    modules, origins = {}, {}
    for name in names:
        module = importlib.import_module(name)
        origin = Path(module.__file__).resolve(strict=True)
        source = project / 'src' / Path(*name.split('.')).with_suffix('.py')
        require(not origin.is_relative_to(project) and origin.read_bytes() == source.read_bytes(),
                'Installed ownership helper differs from the exact source: ' + name)
        modules[name] = module
        origins[name] = str(origin)
    return modules[names[0]], origins


def _pid(value):
    require(type(value) is int and 0 < value <= 0xffffffff,
            'Invalid native fixture process identity.')
    return value


def _held(owner, pid):
    _pid(pid)
    require(owner._job is not None and pid in owner._verified_members,
            'The fixture process was not admitted to this owned Job.')
    handle = owner._members.get(pid)
    require(bool(handle), 'The admitted native process handle was released.')
    return handle


def require_live_member(owner, pid):
    """A retained handle prevents PID reuse throughout native focus sampling."""
    handle = _held(owner, pid)
    outcome = owner._api.WaitForSingleObject(handle, 0)
    require(outcome == 0x102, 'The admitted fixture process is no longer live.')
    return pid


def admit_live_member(owner, pid):
    """Capture through JobProcess, independently verify membership, then retain."""
    _pid(pid)
    require(owner._job is not None, 'The owned fixture Job is closed.')
    if pid not in owner._verified_members:
        owner._capture_members(monotonic() + 5)
        handle = owner._members.get(pid)
        require(bool(handle), 'The reported fixture PID is outside the owned Job.')
        belongs = ctypes.c_int32()
        if not owner._api.IsProcessInJob(handle, owner._job, ctypes.byref(belongs)):
            raise OSError('Windows could not verify the reported process Job membership.')
        require(belongs.value != 0, 'The reported fixture PID is a foreign or recycled process.')
        require(owner._api.WaitForSingleObject(handle, 0) == 0x102,
                'The reported fixture process already exited.')
        owner._verified_members.add(pid)
    return require_live_member(owner, pid)


def admit_fixture_state(owner, state, *, nonce, expected_pid=None):
    require(type(nonce) is str and re.fullmatch('[0-9a-f]{32}', nonce) is not None,
            'Missing fresh fixture launch nonce.')
    require(type(state) is dict and state.get('nonce') == nonce,
            'Fixture state belongs to another launch.')
    pid = _pid(state.get('pid'))
    require(expected_pid is None or pid == expected_pid,
            'The admitted fixture process identity changed.')
    return admit_live_member(owner, pid)


def completed_member_exit(owner, pid):
    """Read the exact previously admitted process object, even after Job exit."""
    handle = _held(owner, pid)
    require(owner._api.WaitForSingleObject(handle, 0) == 0,
            'The admitted fixture process did not exit ordinarily.')
    result = ctypes.c_uint32()
    if not owner._api.GetExitCodeProcess(handle, ctypes.byref(result)):
        raise OSError('Windows could not read the admitted fixture exit code.')
    return int(result.value)


def atomic_state(path, value):
    raw = (json.dumps(value, ensure_ascii=False, sort_keys=True) + '\n').encode('utf-8')
    require(len(raw) <= 65536, 'Native fixture state exceeds its byte allowance.')
    pending = path.with_suffix('.pending')
    with pending.open('xb') as stream:
        stream.write(raw)
    pending.replace(path)


def read_state(path):
    with path.open('rb') as stream:
        raw = stream.read(65537)
    require(len(raw) <= 65536, 'Native fixture state exceeds its byte allowance.')
    return json.loads(raw.decode('utf-8'))
