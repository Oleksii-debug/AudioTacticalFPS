"""Exercise the existing run loop, native publication and resume with synthetic PCM."""
from contextlib import contextmanager
import errno
from hashlib import sha256
import json
import multiprocessing
import os
from pathlib import Path

import pytest

from carr_library.audio import media_backup as backup
from carr_library.audio import media_conversion as conversion
from carr_library.audio.media_types import output_name
from test_res12_media_graph import JOB, fixture, write_pcm


class SyntheticLease:
    def checkpoint(self):
        pass


class Harness(conversion.MediaConversionService):
    def __init__(self, job, *, crash=False):
        self.job = Path(job)
        self.ffmpeg = None
        self.crash = crash

    def _job(self, job_id):
        assert job_id == self.job.name
        return self.job

    def _current(self):
        pass

    @contextmanager
    def _admission(self, *args, **kwargs):
        yield SyntheticLease()

    def _save(self, job, definition, status, count, run_id, message):
        # A real process exit after atomic result publication and before its
        # durable count update. Never catch this as an ordinary error.
        if self.crash and count == 2 and message == 'Verified an audio result':
            os._exit(79)
        return super()._save(job, definition, status, count, run_id, message)


def synthetic_worker(log):
    def convert(job, definition, row, stage, ffmpeg, *, cancelled, budget):
        conversion.media_worker.check(cancelled)
        with open(log, 'ab') as stream:
            stream.write((str(row['index']) + '\n').encode('ascii'))
            stream.flush()
            os.fsync(stream.fileno())
        name = output_name(row)
        info = write_pcm(stage / name, -row['index'])
        return dict(path=name, **info, codec='pcm_s16le', sample_rate=8000,
                    channels=1, pcm_bits=16, decoded_frames=80)
    return convert


def child(job, log):
    conversion.media_worker.convert_item = synthetic_worker(log)
    Harness(job, crash=True).run(JOB)


def calls(log):
    return [int(line) for line in log.read_text().splitlines()]


def committed_hashes(job):
    results = job / 'results'
    return {path.relative_to(results).as_posix(): sha256(path.read_bytes()).hexdigest()
            for path in results.rglob('*') if path.is_file()}


def test_process_crash_after_publication_resume_skips_committed(tmp_path, monkeypatch):
    source = tmp_path / 'source'
    job, definition = fixture(source, committed=0, acknowledged=0, status='prepared')
    log = tmp_path / 'calls.log'
    process = multiprocessing.get_context('spawn').Process(target=child, args=(job, log))
    process.start()
    process.join(20)
    if process.is_alive():
        process.kill()
        process.join()
        pytest.fail('crash worker did not terminate')
    assert process.exitcode == 79
    assert calls(log) == [1, 2]
    assert json.loads((job / 'job.json').read_text())['completed'] == 1
    assert len(conversion.verified_results(job, definition)) == 2
    admitted = committed_hashes(job)
    backup.validate_state_tree(None, source)
    monkeypatch.setattr(conversion.media_worker, 'convert_item', synthetic_worker(log))
    assert Harness(job).run(JOB)['completed'] == 3
    assert calls(log) == [1, 2, 3]
    assert all(committed_hashes(job)[key] == value for key, value in admitted.items())
    backup.validate_state_tree(None, source)


def test_enospc_after_publication_resume_skips_committed(tmp_path, monkeypatch):
    source = tmp_path / 'source'
    job, definition = fixture(source, committed=0, acknowledged=0, status='prepared')
    log = tmp_path / 'calls.log'
    monkeypatch.setattr(conversion.media_worker, 'convert_item', synthetic_worker(log))
    original = conversion.publish_noreplace
    def failed_sync(stage, target, **kwargs):
        original(stage, target, **kwargs)
        if target.name == '000001':
            raise OSError(errno.ENOSPC, 'injected post-publication sync failure')
    monkeypatch.setattr(conversion, 'publish_noreplace', failed_sync)
    with pytest.raises(OSError) as exc:
        Harness(job).run(JOB)
    assert exc.value.errno == errno.ENOSPC
    assert calls(log) == [1]
    assert json.loads((job / 'job.json').read_text())['completed'] == 0
    assert len(conversion.verified_results(job, definition)) == 1
    admitted = committed_hashes(job)
    monkeypatch.setattr(conversion, 'publish_noreplace', original)
    assert Harness(job).run(JOB)['completed'] == 3
    assert calls(log) == [1, 2, 3]
    assert all(committed_hashes(job)[key] == value for key, value in admitted.items())
    backup.validate_state_tree(None, source)


def test_cancel_resume_ignores_old_run_control(tmp_path, monkeypatch):
    source = tmp_path / 'source'
    job, definition = fixture(source, committed=0, acknowledged=0, status='prepared')
    log = tmp_path / 'calls.log'
    stop = False
    monkeypatch.setattr(conversion.media_worker, 'convert_item', synthetic_worker(log))
    def progress(done, total, state):
        nonlocal stop
        if done == 1 and state == 'Verified an audio result':
            stop = True
    with pytest.raises(InterruptedError):
        Harness(job).run(JOB, cancelled=lambda: stop, progress=progress)
    assert calls(log) == [1]
    assert len(conversion.verified_results(job, definition)) == 1
    admitted = committed_hashes(job)
    # The fixture has a retained pause for a different run id. It remains data,
    # not permission to stop the new explicitly requested run.
    assert json.loads((job / 'control.json').read_text())['action'] == 'pause'
    assert Harness(job).run(JOB)['completed'] == 3
    assert calls(log) == [1, 2, 3]
    assert all(committed_hashes(job)[key] == value for key, value in admitted.items())
    backup.validate_state_tree(None, source)
