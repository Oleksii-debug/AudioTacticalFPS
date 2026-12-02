"""Observation-only NVDA global plugin for one disposable diagnostic process.

The wrapper gives this plugin an exclusive profile, output directory, nonce and
one immutable target process identity. It never speaks, changes a speech
sequence, synthesizer, gesture, focus, role, accessible name or event chain.
"""
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import sys
import threading
import time

import api
import core
import globalPluginHandler
from speech.extensions import pre_speechQueued
import synthDriverHandler
import versionInfo


MAX_EVENTS = 2048
MAX_BYTES = 2 * 1024 * 1024
MAX_RECORD = 32 * 1024
MAX_NAME = 2048
MAX_SPEECH_STRINGS = 128
MAX_SPEECH_CHARS = 8192
EXPECTED_VERSION = '2026.3.1'


def _identity(pid):
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.CloseHandle.restype = wintypes.BOOL
    kernel.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(wintypes.FILETIME)] * 4
    kernel.GetProcessTimes.restype = wintypes.BOOL
    kernel.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
    kernel.QueryFullProcessImageNameW.restype = wintypes.BOOL
    handle = kernel.OpenProcess(0x1000, False, pid)
    if not handle:
        return None
    try:
        created, exited, kernel_time, user_time = (wintypes.FILETIME() for _ in range(4))
        if not kernel.GetProcessTimes(handle, *(ctypes.byref(x) for x in (created, exited, kernel_time, user_time))):
            raise ctypes.WinError(ctypes.get_last_error())
        size = wintypes.DWORD(32768)
        buffer = ctypes.create_unicode_buffer(size.value)
        if not kernel.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
            raise ctypes.WinError(ctypes.get_last_error())
        return {'pid': pid, 'created_filetime': str((created.dwHighDateTime << 32) | created.dwLowDateTime),
                'image': os.path.normcase(os.path.normpath(buffer.value))}
    finally:
        kernel.CloseHandle(handle)


def _text(value, limit=MAX_NAME):
    if value is None:
        return None
    if not isinstance(value, str):
        value = str(value)
    if len(value) > limit:
        raise ValueError('Observed value exceeded its diagnostic bound; nothing was truncated.')
    return value


def _driver():
    synth = synthDriverHandler.getSynth()
    if synth is None:
        return None
    return {'name': _text(getattr(synth, 'name', None)),
            'class': type(synth).__module__ + '.' + type(synth).__qualname__}


class GlobalPlugin(globalPluginHandler.GlobalPlugin):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        config_path = Path(os.environ['RESONANCE_NVDA_OBSERVER_CONFIG']).resolve(strict=True)
        raw = config_path.read_bytes()
        if len(raw) > 16384:
            raise ValueError('Observer configuration exceeds its bound.')
        settings = json.loads(raw)
        if settings['schema'] != 'resonance-nvda-observer/1':
            raise ValueError('Unexpected observer configuration schema.')
        self.root = config_path.parent
        self.nonce = settings['nonce']
        if not isinstance(self.nonce, str) or len(self.nonce) != 32:
            raise ValueError('Invalid diagnostic nonce.')
        self.target_file = self.root / 'target.json'
        self.target = None
        self.failed = False
        self.bytes_written = 0
        self.events = 0
        self.lock = threading.RLock()
        self.stream = (self.root / 'nvda-events.jsonl').open('xb')
        self.handler = self._speech
        self.startup_handler = self._startup
        self.started = time.monotonic_ns()
        if versionInfo.version != EXPECTED_VERSION:
            self._error('startup', ValueError('Actual NVDA version differs from the pinned release.'))
            raise ValueError('Unexpected NVDA version.')
        pre_speechQueued.register(self.handler)
        core.postNvdaStartup.register(self.startup_handler)

    def _startup(self):
        # This public notification runs from NVDA's active event loop after
        # startup and initial focus reporting. No blind readiness sleep is used.
        ready = {'nonce': self.nonce, 'nvda_version': versionInfo.version,
                 'nvda_identity': _identity(os.getpid()), 'python_executable': sys.executable,
                 'observer_thread_id': threading.get_native_id(), 'driver': _driver(),
                 'observer_file': str(Path(__file__).resolve()), 'mode': 'observe_only',
                 'startup_event': 'core.postNvdaStartup'}
        self._emit('ready', ready)
        with (self.root / 'observer-ready.json').open('xb') as stream:
            stream.write((json.dumps(ready, ensure_ascii=False, sort_keys=True) + '\n').encode('utf-8'))

    def _emit(self, kind, fields, *, terminal=False):
        with self.lock:
            if self.failed and not terminal:
                return
            record = {'kind': kind, 'sequence': self.events,
                      'monotonic_ns': time.monotonic_ns(), 'nvda_pid': os.getpid(), **fields}
            data = (json.dumps(record, ensure_ascii=False, sort_keys=True) + '\n').encode('utf-8')
            if not terminal and (self.events >= MAX_EVENTS - 2 or len(data) > MAX_RECORD
                                 or self.bytes_written + len(data) > MAX_BYTES - 4096):
                self._error('bound', ValueError('Observer limit reached; evidence is incomplete.'))
                return
            if self.events >= MAX_EVENTS or self.bytes_written + len(data) > MAX_BYTES:
                raise ValueError('Terminal diagnostic evidence exceeded its bound.')
            self.stream.write(data)
            self.stream.flush()
            self.events += 1
            self.bytes_written += len(data)

    def _error(self, stage, exc):
        with self.lock:
            if self.failed:
                return
            self.failed = True
            self._emit('observer_error', {'stage': stage, 'error_type': type(exc).__name__,
                                         'message': str(exc)[:1024]}, terminal=True)

    def _target_object(self, obj):
        if self.failed or obj is None:
            return None
        if self.target is None:
            try:
                raw = self.target_file.read_bytes()
            except FileNotFoundError:
                return None
            if len(raw) > 8192:
                raise ValueError('Target identity exceeded its bound.')
            target = json.loads(raw)
            if target['nonce'] != self.nonce or target['schema'] != 'resonance-nvda-target/1':
                raise ValueError('Target session does not match the observer.')
            if type(target['identity']['pid']) is not int or target['identity']['pid'] <= 0:
                raise ValueError('Target PID is invalid.')
            self.target = target['identity']
        # Read the process identifier before any accessible name or speech data.
        if obj.processID != self.target['pid']:
            return None
        identity = _identity(self.target['pid'])
        if identity is None:
            return None  # A queued event after the target process exits is not evidence.
        if identity != self.target:
            raise ValueError('Target process identity changed.')
        role = obj.role
        role_name = getattr(role, 'name', None)
        if not isinstance(role_name, str):
            raise ValueError('NVDA object role did not expose its enum name.')
        return {'target_identity': identity, 'object_name': _text(obj.name),
                'role': role_name, 'object_class': type(obj).__module__ + '.' + type(obj).__qualname__,
                'class_mro': [cls.__module__ + '.' + cls.__qualname__ for cls in type(obj).__mro__],
                'window_handle': int(getattr(obj, 'windowHandle', 0) or 0),
                'driver': _driver()}

    def event_gainFocus(self, obj, nextHandler):
        try:
            fields = self._target_object(obj)
            if fields is not None:
                self._emit('focus', fields)
        except Exception as exc:
            self._error('focus', exc)
        finally:
            # Forward the original chain exactly once, including observer failures.
            nextHandler()

    def _speech(self, speechSequence, priority, **kwargs):
        try:
            if not isinstance(speechSequence, (list, tuple)):
                raise ValueError('Unexpected speech container; no iterator will be consumed.')
            fields = self._target_object(api.getFocusObject())
            if fields is None:
                return
            # Observe only the actual processed strings. No filter, mutation,
            # speech call or replacement sequence is used anywhere in this plugin.
            strings = [item for item in speechSequence if isinstance(item, str)]
            if len(strings) > MAX_SPEECH_STRINGS or sum(map(len, strings)) > MAX_SPEECH_CHARS:
                raise ValueError('Actual speech sequence exceeded its diagnostic bound.')
            fields.update({'strings': strings, 'priority': _text(getattr(priority, 'name', str(priority))),
                           'sequence_item_types': [type(item).__module__ + '.' + type(item).__qualname__
                                                   for item in speechSequence]})
            self._emit('speech_queued', fields)
        except Exception as exc:
            self._error('speech', exc)

    def terminate(self):
        try:
            core.postNvdaStartup.unregister(self.startup_handler)
            pre_speechQueued.unregister(self.handler)
            self._emit('terminated', {'nonce': self.nonce, 'observer_failed': self.failed}, terminal=True)
        finally:
            self.stream.close()
            super().terminate()
