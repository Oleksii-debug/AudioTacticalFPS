"""Abrupt process exit at real queue publication boundaries, not power-loss proof."""
from hashlib import sha256
import os
from pathlib import Path
import subprocess
import sys
import wave

import pytest
from carr_library.audio import jobs, playlist as p

PROJECT = 'a' * 32
EXIT_AT_BOUNDARY = 79
PHASES = ('before_fsync', 'after_fsync', 'before_publish',
          'before_directory_sync', 'after_directory_sync')


def focused_store(audio):
    # Exercise the actual queue store and native audio lock; the outer managed
    # project/library writer is deliberately outside this component test.
    store = object.__new__(p.PlaylistStore)
    store.project_id, store.audio = PROJECT, audio
    store.path = audio / p.NAME
    store._bound = lambda: None
    return store


def state(audio, frame):
    paths = sorted((audio / 'assets').glob('*.wav'))
    items = tuple(p.QueueItem(path.name, f'Розділ {index + 1}',
                              sha256(path.read_bytes()).hexdigest(), path.stat().st_size,
                              100, 8000, 1)
                  for index, path in enumerate(paths))
    index = min(frame // 10 - 1, len(items) - 1)
    controls = (p.PlaybackControls(speed=frame / 20 + .5, pitch_semitones=-2,
                                   volume=.75, pan=.25)
                if len(items) > 1 else p.PlaybackControls())
    return p.QueueState(PROJECT, items, index, frame, 'completed_buffers', controls)


def child(audio, mode, phase):
    store = focused_store(audio)
    with jobs.project_lock(audio):
        review = store._review(lambda: False)
        assert (review.digest is None) == (mode == 'create')
        actual_fsync = os.fsync
        actual_publish = p.publish_noreplace if mode == 'create' else p.replace_json_file
        actual_sync = jobs._sync_directory

        def fsync(fd):
            if any(os.path.samestat(os.fstat(fd), path.stat())
                   for path in audio.glob('.queue-*')):
                if phase == 'before_fsync':
                    os._exit(EXIT_AT_BOUNDARY)
                actual_fsync(fd)
                if phase == 'after_fsync':
                    os._exit(EXIT_AT_BOUNDARY)
                return
            actual_fsync(fd)

        def publish(source, destination, **kwargs):
            if destination == store.path and phase == 'before_publish':
                os._exit(EXIT_AT_BOUNDARY)
            return actual_publish(source, destination, **kwargs)

        def sync(directory):
            if Path(directory) == audio and phase == 'before_directory_sync':
                os._exit(EXIT_AT_BOUNDARY)
            actual_sync(directory)
            if Path(directory) == audio and phase == 'after_directory_sync':
                os._exit(EXIT_AT_BOUNDARY)

        os.fsync = fsync
        if mode == 'create':
            p.publish_noreplace = publish
        else:
            p.replace_json_file = publish
        jobs._sync_directory = p._sync_directory = sync
        store._write(review, state(audio, 20), lambda: False)
    raise AssertionError('Expected abrupt exit boundary was not reached')


@pytest.mark.parametrize('count', [1, 3])
@pytest.mark.parametrize('mode', ['create', 'replace'])
@pytest.mark.parametrize('phase', PHASES)
def test_queue_process_exit_and_retry(tmp_path, mode, phase, count):
    audio = tmp_path / 'Аудіо'
    assets = audio / 'assets'
    assets.mkdir(parents=True)
    originals = {}
    for number in range(count):
        path = assets / f'Джерело {number}.wav'
        with wave.open(str(path), 'wb') as stream:
            stream.setparams((1, 2, 8000, 100, 'NONE', 'PCM'))
            stream.writeframes(bytes((17 + number, 0)) * 100)
        original = path.read_bytes()
        retained = assets / (sha256(original).hexdigest() + '.wav')
        path.rename(retained)
        originals[retained.name] = original
    store = focused_store(audio)
    with jobs.project_lock(audio):
        if mode == 'replace':
            store._write(store._review(lambda: False), state(audio, 10), lambda: False)
    previous = store.path.read_bytes() if store.path.exists() else None
    env = dict(os.environ)
    env['PYTHONPATH'] = os.pathsep.join([str(x) for x in sys.path if x] +
                                       [env.get('PYTHONPATH', '')])
    result = subprocess.run([sys.executable, str(Path(__file__).resolve()),
                             str(audio), mode, phase], env=env,
                            capture_output=True, timeout=30)
    assert result.returncode == EXIT_AT_BOUNDARY, (result.stdout, result.stderr)
    committed = phase in ('before_directory_sync', 'after_directory_sync')
    # A fresh store can reacquire the genuine OS lock without deleting it.
    restarted = focused_store(audio)
    with jobs.project_lock(audio):
        review = restarted._review(lambda: False)
        if committed:
            assert review.state == state(audio, 20)
            assert review.digest == sha256(restarted.path.read_bytes()).hexdigest()
        elif mode == 'replace':
            assert review.state == state(audio, 10)
            assert restarted.path.read_bytes() == previous
        else:
            assert review.digest is None and not restarted.path.exists()
            assert review.state == p.QueueState(PROJECT)
        orphans = {q.name: q.read_bytes() for q in audio.glob('.queue-*')}
        assert len(orphans) == (0 if committed else 1)
        retried = restarted._write(review, state(audio, 30), lambda: False)
        assert restarted._review(lambda: False).state == retried.state == state(audio, 30)
        # Uncommitted stages are not promoted or mistaken for queue authority.
        assert {q.name: q.read_bytes() for q in audio.glob('.queue-*')} == orphans
        assert {q.name: q.read_bytes() for q in assets.glob('*.wav')} == originals


if __name__ == '__main__':
    child(Path(sys.argv[1]), sys.argv[2], sys.argv[3])
