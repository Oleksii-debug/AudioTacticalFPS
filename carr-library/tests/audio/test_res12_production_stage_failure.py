"""Keep render failure and retained audio across temporary-file cleanup faults."""
import errno
import json
import os
from pathlib import Path
import shutil
import tempfile
import wave

import pytest

from carr_library.audio import ffmpeg, production
from carr_library.audio.jobs import RenderCancelled


@pytest.fixture
def encoder():
    selected = os.environ.get('CARR_FFMPEG') or shutil.which('ffmpeg')
    if not selected or not Path(selected).is_file():
        pytest.skip('Requires a real local FFmpeg executable.')
    return Path(selected).resolve(strict=True)


class _PartialEngine:
    def __init__(self, error=None):
        self.error, self.calls = error, []

    def cache_identity(self, voice):
        return {'fixture': 'partial-synthetic-pcm', 'voice': voice}

    def synthesize(self, text, output, **kwargs):
        self.calls.append(text)
        with wave.open(str(output), 'wb') as stream:
            stream.setparams((1, 2, 8000, 0, 'NONE', 'not compressed'))
            stream.writeframes((b'\x00\x01' if text == 'First.' else b'\x00\x02') * 1600)
        if text == 'Second.' and self.error is not None:
            raise self.error
        return output


def _plan():
    return production.parse_script('[output sample_rate=8000 stems=false]\n'
                                   'Narrator: First.\nNarrator: Second.', voice='fixture')


@pytest.mark.parametrize('kind', ['stop', 'engine', 'interrupt'])
@pytest.mark.parametrize('cleanup', ['step', 'workspace', 'both'])
def test_partial_audio_failure_is_preserved_when_temporary_cleanup_fails(
        tmp_path, monkeypatch, encoder, kind, cleanup):
    primary = {'stop': RenderCancelled('Stop after partial synthesis'),
               'engine': RuntimeError('Engine failed after partial synthesis'),
               'interrupt': KeyboardInterrupt('Interrupt after partial synthesis')}[kind]
    engine, plan = _PartialEngine(primary), _plan()
    unlink, cleanup_directory = Path.unlink, tempfile.TemporaryDirectory.cleanup
    faults = []

    def deny_step(path, *args, **kwargs):
        if (cleanup in ('step', 'both') and engine.calls == ['First.', 'Second.']
                and path.parent.name.startswith('.work-') and path.suffix == '.wav'):
            faults.append('step')
            raise PermissionError(errno.EACCES, 'Injected partial-stage cleanup failure')
        return unlink(path, *args, **kwargs)

    def fail_workspace(directory):
        cleanup_directory(directory)
        if cleanup in ('workspace', 'both') and Path(directory.name).parent == tmp_path:
            faults.append('workspace')
            raise OSError(errno.EIO, 'Injected workspace cleanup failure')

    with monkeypatch.context() as patch:
        patch.setattr(Path, 'unlink', deny_step)
        patch.setattr(tempfile.TemporaryDirectory, 'cleanup', fail_workspace)
        with pytest.raises(type(primary)) as raised:
            production.render_project(plan, tmp_path, engine=engine, ffmpeg=encoder)
        assert raised.value is primary

    assert set(faults) == ({'step', 'workspace'} if cleanup == 'both' else {cleanup})
    notes = getattr(primary, '__notes__', ())
    assert len(notes) == len(faults)
    journal = tmp_path / 'render-journal.json'
    assert json.loads(journal.read_text('utf-8'))['state'] == ('cancelled' if kind == 'stop' else 'failed')
    retained = {path: path.read_bytes() for path in (tmp_path / 'cache').iterdir() if path.is_file()}
    assert any(path.suffix == '.wav' for path in retained)
    assert not list(tmp_path.glob('.work-*'))
    engine.error = None
    completed = production.render_project(plan, tmp_path, engine=engine, ffmpeg=encoder)
    assert engine.calls == ['First.', 'Second.', 'Second.']
    assert ffmpeg.wav_info(completed['output']).frames == 3200
    assert all(path.read_bytes() == value for path, value in retained.items())
    assert json.loads(journal.read_text('utf-8'))['state'] == 'complete'


@pytest.mark.parametrize('cleanup', ['step', 'workspace'])
def test_cleanup_failure_after_success_stays_visible_and_retained_work_is_reused(
        tmp_path, monkeypatch, encoder, cleanup):
    plan, engine = _plan(), _PartialEngine()
    primary = OSError(errno.EIO, 'Injected successful-stage cleanup failure')
    unlink, cleanup_directory = Path.unlink, tempfile.TemporaryDirectory.cleanup
    failures = []

    def fail_step(path, *args, **kwargs):
        if (cleanup == 'step' and not failures and path.parent.name.startswith('.work-')
                and path.suffix == '.wav'):
            failures.append('step')
            raise primary
        return unlink(path, *args, **kwargs)

    def fail_workspace(directory):
        cleanup_directory(directory)
        if cleanup == 'workspace' and Path(directory.name).parent == tmp_path:
            failures.append('workspace')
            raise primary

    with monkeypatch.context() as patch:
        patch.setattr(Path, 'unlink', fail_step)
        patch.setattr(tempfile.TemporaryDirectory, 'cleanup', fail_workspace)
        with pytest.raises(OSError) as raised:
            production.render_project(plan, tmp_path, engine=engine, ffmpeg=encoder)
        assert raised.value is primary

    assert failures == [cleanup]
    assert not getattr(primary, '__notes__', ())
    retained = {path: path.read_bytes() for path in (tmp_path / 'cache').iterdir() if path.is_file()}
    assert any(path.suffix == '.wav' for path in retained)
    completed = production.render_project(plan, tmp_path, engine=engine, ffmpeg=encoder)
    assert engine.calls == ['First.', 'Second.']
    assert ffmpeg.wav_info(completed['output']).frames == 3200
    assert all(path.read_bytes() == value for path, value in retained.items())
