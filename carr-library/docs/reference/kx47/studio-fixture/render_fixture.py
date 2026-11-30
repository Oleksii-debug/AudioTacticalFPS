"""Build a tiny public Studio fixture without recordings or cloned speech."""
import array
import hashlib
import json
import math
from pathlib import Path
import sys
import wave

from carr_library.audio.production import parse_script, render_project
from carr_library.ui.audio_studio import StudioController


root, ffmpeg = map(Path, sys.argv[1:3])
root.mkdir(exist_ok=False)
assets = root / 'assets'
assets.mkdir()
rate = 8000
script = (
    '[output format=mp3 sample_rate=8000 stems=true]\n'
    '# Studio acceptance fixture\n'
    '[role Guide voice=fixture:guide language=en pan=left]\n'
    '[role Guest voice=fixture:guest language=uk pan=right]\n'
    '[delivery profile=question]\n'
    'Guide: Shall we try the signal?\n'
    '[language uk]\n'
    '[delivery profile=statement]\n'
    'Guide: Почнімо перевірку.\n'
    '[clip reaction.wav id=reaction track=sfx start=0.25 gain_db=-12]\n'
    '[delivery profile=dry]\n'
    'Guest: Сигнал записано.\n'
)


def tone(path, frequency, frames):
    data = array.array('h', (round(7300 * math.sin(index * frequency * math.tau / rate)
                                 * min(index / 120, (frames - index) / 120, 1))
                             for index in range(frames)))
    if sys.byteorder != 'little':
        data.byteswap()
    with wave.open(str(path), 'wb') as audio:
        audio.setparams((1, 2, rate, 0, 'NONE', 'not compressed'))
        audio.writeframes(data.tobytes())


class SyntheticVoice:
    def __init__(self):
        self.calls = []

    def cache_identity(self, voice):
        return {'synthetic_tone': 1, 'voice': voice}

    def synthesize(self, text, output, *, voice, language, **kwargs):
        self.calls.append((voice, language, text))
        tone(output, 390 if voice == 'fixture:guide' else 540, 5700)
        return output


def timeline(result):
    return json.loads(Path(result['output']).with_name('timeline.json').read_text(encoding='utf-8'))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


tone(assets / 'reaction.wav', 880, 1040)
(root / 'script.txt').write_bytes(script.encode('utf-8'))
private = root / 'separate-library'
private.mkdir()
studio = StudioController(private_root=private, ffmpeg=ffmpeg)
studio.new(script, title='Resonance synthetic voice fixture', input_kind='script')
saved = studio.save(root / 'project.json')
studio.open(saved)
initial = studio.plan()
assert initial.original_script == script
engine = SyntheticVoice()
first = render_project(initial, root, engine=engine, ffmpeg=ffmpeg)
studio.edit_script(script.replace('Сигнал записано.', 'Сигнал перевірено.'))
second = render_project(studio.plan(), root, engine=engine, ffmpeg=ffmpeg)
assert [line[:2] for line in engine.calls] == [
    ('fixture:guide', 'en'), ('fixture:guide', 'uk'), ('fixture:guest', 'uk'), ('fixture:guest', 'uk')]
before = timeline(first)['scenes'][0]['events']
after = timeline(second)['scenes'][0]['events']
assert [row['sha256'] for row in before[:-1]] == [row['sha256'] for row in after[:-1]]
final_folder = Path(second['output']).parent
receipt = {
    'resonance_source_commit': sys.argv[3], 'status': 'PASS',
    'speech': 'synthetic tones only; no training voices or recordings',
    'scene_reopened': True, 'original_source_preserved': studio.draft.source_text == script,
    'first_synthesis_requests': 3, 'second_synthesis_requests': 1, 'other_lines_reused': 2,
    'frames': second['frames'], 'sample_rate': second['sample_rate'], 'nvda': 'NOT_RUN',
    'hashes': {name: digest(final_folder / name) for name in ('master.wav', 'master.mp3', 'timeline.json')},
    'reaction_sha256': digest(assets / 'reaction.wav'),
}
(root / 'receipt.json').write_bytes((json.dumps(receipt, ensure_ascii=False, indent=2) + '\n').encode('utf-8'))
for name in ('master.mp3', 'timeline.json'):
    (root / name).write_bytes((final_folder / name).read_bytes())
print(json.dumps(receipt, ensure_ascii=False))
