"""Unchanged completed data from the actual reviewed supplied ASR worker.

This verifies recovery of a previously accepted Linux execution. It never
installs or executes the private runtime and does not qualify ASR quality.
"""
from contextlib import contextmanager, ExitStack
from hashlib import sha256
import builtins
import io
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
from unittest.mock import patch

from carr_library import transcription_service
from carr_library.transcription_service import TranscriptionService


FIXTURE = Path(__file__).parents[1] / 'fixtures' / 'actual_supplied_asr_recovery'
FIXTURE_SHA256 = '18284e7467be67025fa02a0145a4392c45db6a654cc12b93c25b6638c70af3c8'
JOB_ID = 'f7144b3a6e53413583ff37dadd61c8f0'


def manifest():
    raw = (FIXTURE / 'fixture.json').read_bytes()
    assert sha256(raw).hexdigest() == FIXTURE_SHA256, 'Reviewed fixture identity changed'
    value = json.loads(raw)
    assert value['job_id'] == JOB_ID
    assert len(value['files']) == 15
    return value


def assert_exact_data(library_root):
    root = Path(library_root)
    value = manifest()
    job = root / 'transcription-jobs' / JOB_ID
    actual = {}
    for path in job.rglob('*'):
        assert not path.is_symlink(), 'The retained fixture must contain ordinary files'
        if path.is_file():
            raw = path.read_bytes()
            # A fresh backup takes this native lock. It is local coordination,
            # excluded by the typed snapshot, and may contain only its marker.
            if path.relative_to(job).as_posix() == 'logs/.worker-v5.lock':
                assert raw == b'0' and path.stat().st_nlink == 1
                continue
            actual[path.relative_to(root).as_posix()] = {
                'bytes': len(raw), 'sha256': sha256(raw).hexdigest()}
    assert actual == value['files'], 'Retained real ASR data changed or disappeared'
    return value


@contextmanager
def no_original_access_or_execution():
    """Keep archived generic paths inert even on the original producer host."""
    def forbidden(*args, **kwargs):
        raise AssertionError('Historical ASR recovery must not execute or connect')

    def checked_open(original):
        def guarded(path, *args, **kwargs):
            if isinstance(path, (str, bytes, os.PathLike)):
                value = os.fsdecode(path).replace('\\', '/')
                assert '/tmp/resonance-asr-recovery' not in value, (
                    'Historical ASR recovery opened an archived absolute location')
            return original(path, *args, **kwargs)
        return guarded

    with ExitStack() as stack:
        for owner, name in ((builtins, 'open'), (io, 'open'), (os, 'open')):
            stack.enter_context(patch.object(owner, name, checked_open(getattr(owner, name))))
        for owner, name in ((transcription_service, 'review_runtime'),
                            (TranscriptionService, 'run'), (subprocess, 'Popen'),
                            (os, 'system'), (socket, 'create_connection'),
                            (socket.socket, 'connect'), (socket.socket, 'connect_ex')):
            stack.enter_context(patch.object(owner, name, forbidden))
        yield


def assert_completed_data(library_root):
    root = Path(library_root)
    value = assert_exact_data(root)
    with no_original_access_or_execution():
        accepted = TranscriptionService(root).completed(JOB_ID)
        assert accepted['historical'] is True
        assert accepted['runtime_current_verified'] is False
        assert accepted['run_id'] == value['run_id']
        assert accepted['input_count'] == 2 and accepted['output_count'] == 8
        assert accepted['runtime_manifest_sha256'] == value['runtime_manifest_sha256']
        assert accepted['model_sha256'] == value['model']['inventory_sha256']
        for key in ('completion_sha256', 'job_config_sha256', 'output_settings', 'outputs'):
            assert accepted[key] == value['accepted'][key], key
        results = root / 'transcription-jobs' / JOB_ID / 'results' / value['run_id']
        assert Path(accepted['results_root']) == results
        for output in accepted['outputs']:
            raw = results.joinpath(*output['path'].split('/')).read_bytes()
            assert len(raw) == output['bytes']
            assert sha256(raw).hexdigest() == output['sha256']
    assert_exact_data(root)
    return accepted


def install_completed_data(library_root):
    assert_exact_data(FIXTURE / 'data')
    relative = Path('transcription-jobs') / JOB_ID
    target = Path(library_root) / relative
    assert not target.exists(), 'Do not replace an existing transcription job'
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(FIXTURE / 'data' / relative, target)
    return assert_completed_data(library_root)
