"""Synthetic command/manifest contracts; native executable is qualified separately."""
from pathlib import Path
from types import SimpleNamespace
import wave
import pytest
from carr_library.audio import music


@pytest.mark.parametrize('rate', [8000, 48000, 96000])
@pytest.mark.parametrize('first_bar', [0, 4])
def test_cli_uses_private_empty_config(tmp_path, monkeypatch, rate, first_bar):
    user_config = tmp_path / '.fluidsynth'
    user_config.write_text('set synth.gain 0\n', encoding='utf-8')
    monkeypatch.setenv('HOME', str(tmp_path))
    monkeypatch.setenv('USERPROFILE', str(tmp_path))
    manifest = SimpleNamespace(settings={'backend':'cli','runtime_version':'2.4.4',
        'executable':'fluidsynth','soundfont':'fixture.sf2'}, asset=lambda n: tmp_path/n)
    observed = []
    def run(command, **kwargs):
        if '--version' in command:
            return b'FluidSynth runtime version 2.4.4\nFluidSynth executable version 2.4.4\n'
        if '-F' in command:
            assert command.count('-f') == 1
            config = Path(command[command.index('-f')+1])
            assert config.parent == kwargs['cwd'] and config.read_bytes() == b''
            assert config != user_config
            observed.append(config)
            with wave.open(str(command[command.index('-F')+1]), 'wb') as out:
                out.setnchannels(2); out.setsampwidth(2); out.setframerate(rate)
                out.writeframes(b'\x11\x00' * (rate*3*2))
        else:
            Path(command[-1]).write_bytes(b'converted fixture')
        return b''
    monkeypatch.setattr(music, '_binary', str)
    monkeypatch.setattr(music, '_run', run)
    monkeypatch.setattr(music, '_write_midi', lambda path, **kwargs: Path(path).write_bytes(b'fixture'))
    music._render_fluidsynth_chunk(tmp_path/'target.wav', first_bar=first_bar,
        start_frame=first_bar*rate*2, frame_count=rate, sample_rate=rate,
        tempo=120, mood='calm', seed=1, gain=.2, ffmpeg='fixture',
        manifest=manifest, cancelled=lambda:False)
    assert len(observed)==1 and not observed[0].exists()
    assert user_config.read_text(encoding='utf-8')=='set synth.gain 0\n'


@pytest.mark.parametrize('version', ['2.5.0', '2.5.1', '2.6.1', '2.10.0'])
def test_new_cli_config_stack_is_not_silently_admitted(tmp_path, monkeypatch, version):
    manifest = SimpleNamespace(settings={'backend':'cli','runtime_version':version,
        'executable':'fluidsynth','soundfont':'fixture.sf2'}, asset=lambda n: tmp_path/n)
    monkeypatch.setattr(music, '_binary', str)
    monkeypatch.setattr(music, '_write_midi', lambda path, **kwargs: Path(path).write_bytes(b'fixture'))
    def run(command, **kwargs):
        pytest.fail('Unqualified CLI version must be rejected before starting a process')
    monkeypatch.setattr(music, '_run', run)
    with pytest.raises(music.ModelManifestError, match='configuration'):
        music._render_fluidsynth_chunk(tmp_path/'target.wav', first_bar=0,
            start_frame=0, frame_count=8000, sample_rate=8000, tempo=120,
            mood='calm', seed=1, gain=.2, ffmpeg='fixture', manifest=manifest,
            cancelled=lambda:False)
    assert not list(tmp_path.glob('.fluidsynth-*'))
