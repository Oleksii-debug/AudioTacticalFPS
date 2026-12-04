"""Real render/resume behavior when the recovery journal cannot be persisted."""
import errno
import json
import os
from pathlib import Path
import shutil
import struct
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


class _Engine:
    """Synthetic PCM proves recovery only, not speech/model quality."""
    def __init__(self, error=None):
        self.error = error
        self.calls = []

    def cache_identity(self, voice):
        return {'fixture': 'production-journal-recovery', 'voice': voice}

    def synthesize(self, text, output, **kwargs):
        self.calls.append(text)
        if text == 'Second resumed.' and self.error is not None:
            raise self.error
        amplitude = 1000 if text == 'First kept.' else 2000
        with wave.open(str(output), 'wb') as stream:
            stream.setparams((1, 2, 8000, 0, 'NONE', 'not compressed'))
            stream.writeframes(b''.join(struct.pack('<h', amplitude if i % 40 < 20 else -amplitude)
                                       for i in range(1600)))
        return output


def _plan():
    return production.parse_script('[output sample_rate=8000 stems=false]\n'
                                   'Narrator: First kept.\nNarrator: Second resumed.',
                                   voice='fixture')


@pytest.mark.parametrize('kind', ['stop', 'engine', 'interrupt'])
@pytest.mark.parametrize('boundary', ['before-write', 'after-write'])
def test_primary_render_failure_survives_failed_journal_and_resumes(
        tmp_path, monkeypatch, encoder, kind, boundary):
    primary = {'stop': RenderCancelled('Stop during the second line'),
               'engine': RuntimeError('Synthetic engine failed on the second line'),
               'interrupt': KeyboardInterrupt('Interrupt during the second line')}[kind]
    engine, plan = _Engine(primary), _plan()
    journal = tmp_path / 'render-journal.json'
    original = production.atomic_json
    terminal_attempts = []

    def fail_terminal_write(path, value, **kwargs):
        if Path(path) == journal and value.get('state') in ('cancelled', 'failed'):
            terminal_attempts.append(dict(value))
            if boundary == 'after-write':
                original(path, value, **kwargs)
            raise OSError(errno.ENOSPC, 'Injected recovery journal failure')
        return original(path, value, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(production, 'atomic_json', fail_terminal_write)
        with pytest.raises(type(primary)) as raised:
            production.render_project(plan, tmp_path, engine=engine, ffmpeg=encoder)
        assert raised.value is primary

    assert len(terminal_attempts) == 1
    assert terminal_attempts[0]['message'] == str(primary)
    assert any('recovery journal' in note and 'OSError' in note for note in primary.__notes__)
    state = json.loads(journal.read_text('utf-8'))
    terminal_state = 'cancelled' if kind == 'stop' else 'failed'
    assert state['state'] == (terminal_state if boundary == 'after-write' else 'running')
    assert engine.calls == ['First kept.', 'Second resumed.']
    retained = {path: path.read_bytes() for path in (tmp_path / 'cache').iterdir() if path.is_file()}
    assert any(path.suffix == '.wav' for path in retained)
    assert not list(tmp_path.glob('.work-*'))

    # A real second run must reuse the first line and repair either stale
    # journal state. A third run must reuse the complete published output.
    engine.error = None
    completed = production.render_project(plan, tmp_path, engine=engine, ffmpeg=encoder)
    assert engine.calls == ['First kept.', 'Second resumed.', 'Second resumed.']
    assert ffmpeg.wav_info(completed['output']).frames == 3200
    assert all(path.read_bytes() == value for path, value in retained.items())
    assert json.loads(journal.read_text('utf-8'))['state'] == 'complete'
    repeated = production.render_project(plan, tmp_path, engine=engine, ffmpeg=encoder)
    assert repeated['output'] == completed['output']
    assert engine.calls == ['First kept.', 'Second resumed.', 'Second resumed.']


@pytest.mark.parametrize('recovery_fails', [False, True])
def test_completed_render_reports_original_journal_error_and_reuses_published_output(
        tmp_path, monkeypatch, encoder, recovery_fails):
    plan, engine = _plan(), _Engine()
    journal = tmp_path / 'render-journal.json'
    primary = OSError(errno.ENOSPC, 'Injected completed journal failure')
    original = production.atomic_json

    def fail_completed_write(path, value, **kwargs):
        if Path(path) == journal:
            if value.get('state') == 'complete':
                raise primary
            if recovery_fails and value.get('state') == 'failed':
                raise OSError(errno.EIO, 'Injected recovery journal failure')
        return original(path, value, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(production, 'atomic_json', fail_completed_write)
        with pytest.raises(OSError) as raised:
            production.render_project(plan, tmp_path, engine=engine, ffmpeg=encoder)
        assert raised.value is primary

    assert engine.calls == ['First kept.', 'Second resumed.']
    outputs = list((tmp_path / 'renders').iterdir())
    assert len(outputs) == 1
    retained = {path: path.read_bytes() for path in outputs[0].iterdir() if path.is_file()}
    assert (outputs[0] / 'complete.json') in retained
    assert json.loads(journal.read_text('utf-8'))['state'] == ('running' if recovery_fails else 'failed')
    assert bool(getattr(primary, '__notes__', ())) is recovery_fails

    completed = production.render_project(plan, tmp_path, engine=engine, ffmpeg=encoder)
    assert ffmpeg.wav_info(completed['output']).frames == 3200
    assert engine.calls == ['First kept.', 'Second resumed.']
    assert all(path.read_bytes() == value for path, value in retained.items())
    assert json.loads(journal.read_text('utf-8'))['state'] == 'complete'
