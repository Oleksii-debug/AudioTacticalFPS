"""Actual current managed render fixtures; synthetic PCM is not speech quality."""
from hashlib import sha256
import json
from pathlib import Path
import wave

from carr_library.application import LibraryApp
from carr_library.audio.runtime import resolve_ffmpeg
from carr_library.ui.audio_studio import StudioController


class ConstantPCM:
    """Small deterministic voiced intervals; the production/FFmpeg path is real."""
    def __init__(self):
        self.calls = []
    def cache_identity(self, voice):
        return {'fixture': 'measured-interchange-constant-pcm-v1', 'voice': voice}
    def synthesize(self, text, output, **kwargs):
        self.calls.append(text)
        with wave.open(str(output), 'wb') as stream:
            stream.setparams((1, 2, 8000, 0, 'NONE', 'not compressed'))
            stream.writeframes(b'\x00\x10' * 800)
        return output


def completed_project(tmp_path, *, script=None):
    from types import SimpleNamespace
    ffmpeg = resolve_ffmpeg()
    assert ffmpeg and Path(ffmpeg).is_file(), 'Provision the real current FFmpeg runtime for this required gate.'
    app = LibraryApp(tmp_path / 'library')
    engine = ConstantPCM()
    studio = StudioController(private_root=app.root, registry=engine, ffmpeg=ffmpeg)
    script = script or ('[output sample_rate=8000 stems=false]\n# First\n'
        'Narrator: Ahoj čitateľ.\n[pause 0.5]\n# Second\nNarrator: Привіт читачу.')
    studio.new(script, title='Measured Unicode production', input_kind='script')
    studio.configure(voice='fixture:constant-pcm')
    saved = studio.save_in_library()
    result = studio.render()
    directory = Path(result['output']).parent
    timeline = json.loads((directory / 'timeline.json').read_bytes())
    source = saved.read_bytes()
    files = {p.name: p.read_bytes() for p in directory.iterdir() if p.is_file()}
    return SimpleNamespace(app=app, studio=studio, engine=engine, ffmpeg=ffmpeg,
        saved=saved, source=source, script=script, result=result, directory=directory,
        timeline=timeline, files=files)


def assert_unchanged(fixture):
    assert fixture.saved.read_bytes() == fixture.source
    assert fixture.studio.script == fixture.script
    assert {p.name: p.read_bytes() for p in fixture.directory.iterdir() if p.is_file()} == fixture.files
    manifest = json.loads(fixture.files['complete.json'])
    for record in manifest['files']:
        raw = fixture.files[record['name']]
        assert len(raw) == record['size'] and sha256(raw).hexdigest() == record['sha256']
