"""CLI executable and dynamically loaded runtime must both match the reviewed pin."""
from pathlib import Path
from types import SimpleNamespace
import wave
import pytest
from carr_library.audio import music


@pytest.mark.parametrize('report,accepted', [
    ('FluidSynth runtime version 2.4.4\nFluidSynth executable version 2.4.4\n', True),
    ('FluidSynth runtime version 2.4.4\r\nCopyright notice\r\nFluidSynth executable version 2.4.4\r\nSample type=double\r\n', True),
    ('FluidSynth runtime version 2.4.5\nFluidSynth executable version 2.4.4\n', False),
    ('FluidSynth runtime version 2.4.4\nFluidSynth executable version 2.4.5\n', False),
    ('FluidSynth runtime version 2.4.4.1\nFluidSynth executable version 2.4.4\n', False),
    ('FluidSynth runtime version 2.4.4\nFluidSynth executable version 2.4.4-dev\n', False),
    ('FluidSynth runtime version 2.4.4\n', False),
    ('FluidSynth executable version 2.4.4\n', False),
    ('Other text includes 2.4.4\n', False),
    ('FluidSynth runtime version 2.4.4\nFluidSynth runtime version 2.4.4\nFluidSynth executable version 2.4.4\n', False),
    ('FluidSynth runtime version 2.4.4\nFluidSynth executable version 2.4.4\nFluidSynth executable version 2.4.5\n', False),
    ('FluidSynth runtime version 2.4.5\nFluidSynth executable version 2.4.5\n', False),
    ('FluidSynth runtime version 12.4.4\nFluidSynth executable version 2.4.4\n', False),
    ('FluidSynth runtime version 2.4.4\nFluidSynth executable version 2.4.4 extra\n', False),
])
def test_cli_both_version_lines_must_match(tmp_path, monkeypatch, report, accepted):
    manifest=SimpleNamespace(settings={'backend':'cli','runtime_version':'2.4.4',
        'executable':'fluidsynth','soundfont':'fixture.sf2'},asset=lambda name:tmp_path/name)
    target=tmp_path/'target.wav'
    calls=[]
    def run(command, **kwargs):
        if '--version' in command:
            return report.encode('utf-8')
        calls.append(command)
        if '-F' in command:
            with wave.open(str(command[command.index('-F')+1]),'wb') as out:
                out.setnchannels(2);out.setsampwidth(2);out.setframerate(8000);out.writeframes(b'\x11\x00'*16000)
        else:
            Path(command[-1]).write_bytes(b'converted fixture')
        return b''
    monkeypatch.setattr(music,'_binary',str)
    monkeypatch.setattr(music,'_run',run)
    monkeypatch.setattr(music,'_write_midi',lambda path,**kwargs:Path(path).write_bytes(b'fixture'))
    settings=dict(first_bar=0,start_frame=0,frame_count=8000,sample_rate=8000,tempo=120,
        mood='calm',seed=42,gain=.2,ffmpeg='fixture',manifest=manifest,cancelled=lambda:False)
    if accepted:
        music._render_fluidsynth_chunk(target,**settings)
        assert len(calls)==2 and target.is_file()
    else:
        with pytest.raises(music.ModelManifestError):
            music._render_fluidsynth_chunk(target,**settings)
        assert not calls and not target.exists()
    assert not list(tmp_path.glob('.fluidsynth-*'))
