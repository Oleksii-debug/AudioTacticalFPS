"""Real graph workers, unchanged PCM and scopes owned by admitted operations.

Thread observations compare the same native binary against an explicit eight-
worker control. They are not a promise about total process threads or an OS quota.
"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
import ctypes
from ctypes import wintypes
import json
import math
import os
from pathlib import Path
import struct
import threading
import time
import wave

import pytest

from carr_library.audio import engines, ffmpeg as audio, production
from carr_library.audio.capture_types import AudioBudget
from carr_library.audio.jobs import RenderCancelled
from carr_library.audio.runtime import resolve_ffmpeg
from carr_library.operations import ResourceBroker, ResourceLimits


@pytest.fixture
def ffmpeg():
    path = resolve_ffmpeg()
    assert path is not None, 'This required suite needs the prepared native FFmpeg runtime.'
    return path


def _pcm(path, frames=16000, rate=8000):
    with wave.open(str(path), 'wb') as output:
        output.setparams((1, 2, rate, frames, 'NONE', 'not compressed'))
        output.writeframes(b''.join(struct.pack('<h', round(5000 * math.sin(i * 2 * math.pi * 311 / rate)))
                                   for i in range(frames)))
    return path


def _samples(path):
    info = audio.wav_info(path)
    with Path(path).open('rb') as stream:
        stream.seek(info.data_offset)
        return (info.rate, info.channels, info.frames, stream.read(info.data_size))


def _native_threads(pid):
    if os.name != 'nt':
        try:
            for line in Path(f'/proc/{pid}/status').read_text().splitlines():
                if line.startswith('Threads:'):
                    return int(line.split()[1])
        except FileNotFoundError:
            return 0
        return 0

    class ThreadEntry(ctypes.Structure):
        _fields_ = [('dwSize', wintypes.DWORD), ('cntUsage', wintypes.DWORD),
                    ('th32ThreadID', wintypes.DWORD), ('th32OwnerProcessID', wintypes.DWORD),
                    ('tpBasePri', wintypes.LONG), ('tpDeltaPri', wintypes.LONG),
                    ('dwFlags', wintypes.DWORD)]

    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    kernel.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    kernel.Thread32First.argtypes = [wintypes.HANDLE, ctypes.POINTER(ThreadEntry)]
    kernel.Thread32First.restype = wintypes.BOOL
    kernel.Thread32Next.argtypes = kernel.Thread32First.argtypes
    kernel.Thread32Next.restype = wintypes.BOOL
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.CloseHandle.restype = wintypes.BOOL
    handle = kernel.CreateToolhelp32Snapshot(4, 0)  # TH32CS_SNAPTHREAD
    if handle == ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        entry = ThreadEntry()
        entry.dwSize = ctypes.sizeof(entry)
        available, count = kernel.Thread32First(handle, ctypes.byref(entry)), 0
        while available:
            count += entry.th32OwnerProcessID == pid
            available = kernel.Thread32Next(handle, ctypes.byref(entry))
        return count
    finally:
        kernel.CloseHandle(handle)


def _observe_workers(monkeypatch, *, slow_flite=False):
    records = []
    native = audio.start_owned_process

    def started(command, **options):
        command = list(command)
        # Pace the fixed synthetic source so its actual native pools can be
        # observed without changing PCM or the declared worker count.
        if slow_flite and any(str(value).startswith('flite=textfile=') for value in command):
            index = command.index('-i')
            command[index:index] = ['-readrate', '16']
        process = native(command, **options)
        record = {'command': command, 'process': process, 'peak': 0, 'errors': []}

        def watch():
            try:
                while process.poll() is None:
                    record['peak'] = max(record['peak'], _native_threads(process.pid))
                    time.sleep(.002)
            except BaseException as error:
                record['errors'].append(error)

        watcher = threading.Thread(target=watch, daemon=True)
        record['watcher'] = watcher
        records.append(record)
        watcher.start()
        return process

    monkeypatch.setattr(audio, 'start_owned_process', started)
    monkeypatch.setattr(engines, 'start_owned_process', started)
    return records


def _finished(record):
    record['watcher'].join(5)
    assert not record['watcher'].is_alive() and not record['errors']
    assert record['process'].poll() == 0 and record['peak'] > 0
    return record['peak']


def _limit(arguments, name):
    return int(arguments[arguments.index(name) + 1])


@pytest.mark.parametrize('graph', ['voice', 'mix'])
def test_real_graph_pool_bounds_preserve_exact_pcm(tmp_path, ffmpeg, monkeypatch, graph):
    source = _pcm(tmp_path / 'source.wav')
    records = _observe_workers(monkeypatch)
    results, peaks = [], []
    for limit in (None, 1, 2):
        target = tmp_path / f'{graph}-{limit}.wav'
        arguments = ['-filter_threads', '8', '-filter_complex_threads', '8',
            '-readrate', '4', '-threads', '1', '-protocol_whitelist', 'file',
            '-f', 'wav', '-i', str(source)]
        if graph == 'voice':
            arguments += ['-af', 'volume=0.5']
        else:
            arguments += ['-filter_complex', '[0:a]asplit=2[a][b];[a][b]amix=inputs=2:normalize=0,volume=0.25[out]',
                          '-map', '[out]']
        arguments += ['-threads', '1', '-c:a', 'pcm_s16le', '-f', 'wav', '-n', str(target)]
        with nullcontext() if limit is None else audio.ffmpeg_thread_budget(limit):
            audio.run_ffmpeg(ffmpeg, arguments)
        result = records[-1]
        assert _limit(result['command'], '-filter_threads') == (8 if limit is None else limit)
        assert _limit(result['command'], '-filter_complex_threads') == (8 if limit is None else limit)
        results.append(_samples(target))
        peaks.append(_finished(result))
    assert results[0] == results[1] == results[2]
    assert results[0][2] == 16000
    assert peaks[0] > max(peaks[1:]), (graph, peaks)
    print(json.dumps({'graph': graph, 'control_8_threads': peaks[0], 'admitted_1': peaks[1], 'admitted_2': peaks[2]}))


def test_real_flite_source_pool_is_bounded_without_changing_speech(tmp_path, ffmpeg, monkeypatch):
    engine = engines.FliteEngine(ffmpeg)
    voice = engine.voices()[0].id
    text = 'This is a fixed synthetic worker resource test. It checks native graph pools and exact unchanged speech.'
    (tmp_path / 'input.txt').write_text(text, encoding='utf-8')
    records = _observe_workers(monkeypatch, slow_flite=True)
    baseline = tmp_path / 'control.wav'
    engines._run([str(ffmpeg), '-hide_banner', '-nostdin', '-loglevel', 'error',
        '-filter_threads', '8', '-filter_complex_threads', '8', '-cpucount', '8',
        '-f', 'lavfi', '-i', 'flite=textfile=input.txt:voice=' + voice.split(':', 1)[1],
        '-af', 'volume=1', '-ar', '24000', '-ac', '1', '-c:a', 'pcm_s16le', '-f', 'wav', '-n', str(baseline)],
        cwd=tmp_path, timeout=30, output=baseline)
    results, peaks = [_samples(baseline)], [_finished(records[-1])]
    for limit in (1, 2):
        target = tmp_path / f'admitted-{limit}.wav'
        with audio.ffmpeg_thread_budget(limit):
            engine.synthesize(text, target, voice=voice)
        result = records[-1]
        assert _limit(result['command'], '-cpucount') == limit
        assert _limit(result['command'], '-filter_threads') == limit
        results.append(_samples(target))
        peaks.append(_finished(result))
    assert results[0] == results[1] == results[2] and results[0][2] > 0
    assert peaks[0] > max(peaks[1:]), peaks
    print(json.dumps({'graph': 'Flite source', 'control_8_threads': peaks[0], 'admitted_1': peaks[1], 'admitted_2': peaks[2]}))


def test_nested_budget_and_native_error_restore_the_previous_scope(tmp_path, ffmpeg):
    original = ['-threads', '7', '-i', 'input.wav', '-threads', '3', '-filter_threads', '1']
    with audio.ffmpeg_thread_budget(3):
        with audio.ffmpeg_thread_budget(40):
            command = audio.bounded_filter_arguments(original)
            assert _limit(command, '-filter_threads') == 1
            assert _limit(command, '-filter_complex_threads') == 3
            assert [command[index + 1] for index, value in enumerate(command) if value == '-threads'] == ['7', '3']
        with pytest.raises(RuntimeError, match='FFmpeg'):
            with audio.ffmpeg_thread_budget(1):
                audio.run_ffmpeg(ffmpeg, ['-f', 'wav', '-i', str(tmp_path / 'missing.wav'), '-f', 'null', '-'])
        assert _limit(audio.bounded_filter_arguments([]), '-filter_threads') == 3
    assert original == ['-threads', '7', '-i', 'input.wav', '-threads', '3', '-filter_threads', '1']
    assert _limit(audio.bounded_filter_arguments([]), '-filter_threads') == AudioBudget().threads


def test_concurrent_workers_keep_separate_scopes_and_real_outputs(tmp_path, ffmpeg, monkeypatch):
    source = _pcm(tmp_path / 'original.wav', frames=2400)
    barrier = threading.Barrier(2)
    commands, lock = [], threading.Lock()
    native = audio.start_owned_process
    def started(command, **options):
        with lock:
            commands.append(list(command))
        return native(command, **options)
    monkeypatch.setattr(audio, 'start_owned_process', started)
    def render(limit):
        target = tmp_path / f'worker-{limit}.wav'
        with audio.ffmpeg_thread_budget(limit):
            barrier.wait(5)
            audio.process_voice(source, target, ffmpeg=ffmpeg, sample_rate=8000)
        return _samples(target)
    with audio.ffmpeg_thread_budget(3), ThreadPoolExecutor(max_workers=2) as pool:
        one, two = pool.submit(render, 1), pool.submit(render, 2)
        assert one.result(15) == two.result(15)
        assert _limit(audio.bounded_filter_arguments([]), '-filter_threads') == 3
    assert sorted(_limit(command, '-filter_threads') for command in commands) == [1, 2]


def test_actual_held_production_lease_controls_graphs_and_cancel_releases_ownership(tmp_path, ffmpeg, monkeypatch):
    class Tone:
        def cache_identity(self, voice, **options):
            return {'synthetic': 'resource-scope-test', 'voice': voice}
        def synthesize(self, text, output, **options):
            return _pcm(output, frames=8000)

    limits = ResourceLimits(cpu_slots=1, memory_bytes=512 * 1024**2,
                            disk_bytes=512 * 1024**2, min_free_disk_bytes=0)
    broker = ResourceBroker(tmp_path / 'coordinator', limits=limits)
    plan = production.parse_script('[output sample_rate=8000 stems=false]\nNarrator: Resource test.')
    stopping, children, cleanup = threading.Event(), [], []
    native_start, native_stop = audio.start_owned_process, audio.stop_owned_process
    def started(command, **options):
        command = list(command)
        if '-i' in command:
            assert broker.snapshot()['usage']['cpu_slots'] == 1
            assert _limit(command, '-filter_threads') == _limit(command, '-filter_complex_threads') == 1
            command[command.index('-i'):command.index('-i')] = ['-readrate', '0.1']
        process = native_start(command, **options)
        if '-i' in command:
            try:
                deadline = time.monotonic() + 5
                while process.poll() is None and _native_threads(process.pid) < 2 and time.monotonic() < deadline:
                    time.sleep(.002)
                assert process.poll() is None and _native_threads(process.pid) >= 2, 'Owned native child did not reach its live processing state.'
                children.append(process)
                stopping.set()
            except BaseException:
                native_stop(process)
                raise
        return process
    def stopped(process):
        try:
            if process in children:
                assert broker.snapshot()['usage']['cpu_slots'] == 1
                assert _limit(audio.bounded_filter_arguments([]), '-filter_threads') == 1
                cleanup.append(True)
        finally:
            result = native_stop(process)
        return result
    monkeypatch.setattr(audio, 'start_owned_process', started)
    monkeypatch.setattr(audio, 'stop_owned_process', stopped)
    root = tmp_path / 'project'
    with pytest.raises(RenderCancelled):
        production.render_project(plan, root, engine=Tone(), ffmpeg=ffmpeg,
                                  broker=broker, cancelled=stopping.is_set)
    assert children and cleanup and all(child.poll() is not None for child in children)
    assert broker.snapshot()['leases'] == []
    assert _limit(audio.bounded_filter_arguments([]), '-filter_threads') == AudioBudget().threads
    assert not list((root / 'renders').iterdir())
    monkeypatch.setattr(audio, 'start_owned_process', native_start)
    monkeypatch.setattr(audio, 'stop_owned_process', native_stop)
    result = production.render_project(plan, root, engine=Tone(), ffmpeg=ffmpeg, broker=broker)
    assert audio.wav_info(result['output']).frames > 0 and broker.snapshot()['leases'] == []


def test_explicit_worker_choices_remain_valid_but_cannot_widen_held_admission():
    original = ['-filter_threads', '1', '-filter_complex_threads', '8', '-f', 'null', '-']
    assert _limit(audio.bounded_filter_arguments(original), '-filter_complex_threads') == 8
    with audio.ffmpeg_thread_budget(2):
        bounded = audio.bounded_filter_arguments(original, threads=4, source_graph=True)
        assert _limit(bounded, '-filter_threads') == 1
        assert _limit(bounded, '-filter_complex_threads') == 2
        assert _limit(bounded, '-cpucount') == 1
    with pytest.raises(ValueError):
        audio.bounded_filter_arguments(['-filter_threads', '0'])
    assert original == ['-filter_threads', '1', '-filter_complex_threads', '8', '-f', 'null', '-']


@pytest.mark.parametrize('invalid', [True, 0, -1, 1.5, '2', 65537])
def test_invalid_admission_does_not_change_the_calling_context(invalid):
    with audio.ffmpeg_thread_budget(3):
        with pytest.raises(ValueError):
            with audio.ffmpeg_thread_budget(invalid):
                pytest.fail('Invalid admission entered a worker scope.')
        assert _limit(audio.bounded_filter_arguments([]), '-filter_threads') == 3
