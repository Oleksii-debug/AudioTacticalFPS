"""Real process death at a synthetic ASR stage/target publication boundary.

The child uses the existing native lock and filesystem; it is not an ASR engine.
The parent exercises the existing backup walk, pair and content checks with a
controlled intent inventory. Copying the admitted data is not LibraryApp restore.
"""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest
from carr_library import transcription_backup as backup


_CHILD = r'''
import hashlib, json, os, sys
from pathlib import Path
from carr_library.audio.jobs import project_lock
root, publish = Path(sys.argv[1]), sys.argv[2] == 'yes'
job = root / 'transcription-jobs' / ('a' * 32)
base = job / 'results' / 'verified-v43' / ('b' * 24)
stage = '.transactions/staging-' + 'c' * 32 + '/000001.part'
target = 'result.txt'
source = base / stage
intent = base / '.transactions' / ('d' * 64 + '.json')
source.parent.mkdir(parents=True)
(job / 'logs').mkdir()
with project_lock(job.parent), project_lock(job / 'logs', lock_name='.worker-v5.lock'):
    raw = 'Синтетичний транскрипт'.encode('utf-8')
    with source.open('xb') as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    info = source.stat()
    row = dict(stage=stage, path=target, bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest(),
               identity=[info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns])
    with intent.open('x', encoding='utf-8') as stream:
        json.dump({'entries': [row]}, stream)
        stream.flush()
        os.fsync(stream.fileno())
    if publish:
        os.link(source, base / target)
    # Terminate before checkpoint/receipt publication, without releasing locks.
    os._exit(79)
'''


@pytest.mark.skipif(os.name != 'posix', reason='POSIX hard-link publication crash window')
@pytest.mark.parametrize('published', [False, True], ids=['stage-only', 'linked-target'])
def test_native_death_retains_verified_transcript(tmp_path, monkeypatch, published):
    root = tmp_path / 'original'
    env = dict(os.environ)
    env['PYTHONPATH'] = os.pathsep.join(str(Path(p).absolute()) for p in sys.path if p)
    child = subprocess.run([sys.executable, '-c', _CHILD, str(root), 'yes' if published else 'no'],
                           env=env, capture_output=True, timeout=15, check=False)
    assert child.returncode == 79, child.stderr.decode(errors='replace')
    job = root / backup.DIRECTORY / ('a' * 32)
    prefix = 'results/verified-v43/' + 'b' * 24
    intent_relative = prefix + '/.transactions/' + 'd' * 64 + '.json'
    intent = json.loads((job / intent_relative).read_text(encoding='utf-8'))
    row = intent['entries'][0]
    relative_stage, relative_target = (prefix + '/' + row[name] for name in ('stage', 'path'))
    names = [relative_stage] + ([relative_target] if published else [])

    def inventory(current_job, *, cancelled):
        files = backup._walk(current_job, cancelled=cancelled)
        return {}, {name: files[name] for name in names}, {intent_relative: intent}

    monkeypatch.setattr(backup, '_inventory', inventory)
    # The ungracefully terminated child must no longer hold either native lock.
    with backup.snapshot_guard(root):
        expected = {frozenset(backup.DIRECTORY + '/' + job.name + '/' + name for name in names)} if published else set()
        assert backup.internal_link_pairs(root) == expected
        assert backup.state_paths(root) == tuple(sorted(job / name for name in names))
        for name in names:
            backup._verify_file(job / name, row, lambda: False)
        assert (job / relative_target).exists() is published
        # Reconstruct the admitted data in a separate directory without copying links.
        restored = tmp_path / 'restored'
        for name in names:
            target = restored / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(job / name, target)
            backup._verify_file(target, row, lambda: False)
            assert target.stat().st_nlink == 1
            assert hashlib.sha256(target.read_bytes()).hexdigest() == row['sha256']
        damaged = restored / names[-1]
        raw = damaged.read_bytes()
        damaged.write_bytes(bytes([raw[0] ^ 1]) + raw[1:])
        with pytest.raises(ValueError, match='content check'):
            backup._verify_file(damaged, row, lambda: False)
        # Modifying the independent restored file cannot affect the original.
        for name in names:
            backup._verify_file(job / name, row, lambda: False)
