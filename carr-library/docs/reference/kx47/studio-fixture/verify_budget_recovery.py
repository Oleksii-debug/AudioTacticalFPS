"""Source-only Studio recovery when project quota or reported free space runs out."""
import hashlib
import json
from pathlib import Path
import shutil
import struct
import sys
from unittest.mock import patch
import wave

from carr_library.audio.ffmpeg import wav_info
from carr_library.audio.production import render_project
from carr_library.ui.audio_studio import StudioController

RATE = 8000
BUDGET = 32 * 1024**2
TEXTS = ['First question?', 'Перша відповідь.', 'Second statement.',
         'Друга відповідь!', 'Third statement.', 'Третя відповідь.']
SCRIPT = '\n'.join([
    '[output format=wav sample_rate=8000 stems=true disk_budget_mb=32]',
    '[role Guide voice=fixture:guide language=en pan=left]',
    '[role Guest voice=fixture:guest language=uk pan=right]',
    *[item for i in range(3) for item in
      (f'# Chapter {i+1}', 'Guide: '+TEXTS[2*i], 'Guest: '+TEXTS[2*i+1])],
]) + '\n'


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8'))


def cache_snapshot(root):
    return {p.name: sha(p) for p in (root / 'cache').iterdir()
            if p.is_file() and p.suffix in ('.wav', '.json')}


class ToneVoice:
    def __init__(self):
        self.calls = []

    def cache_identity(self, voice):
        return {'res03_budget_pcm': 1, 'voice': voice}

    def synthesize(self, text, output, *, voice, language, **kwargs):
        self.calls.append(text)
        key = hashlib.sha256((voice + text).encode('utf-8')).digest()
        samples = [((i % (20+key[0])) - 10) * 70 for i in range(RATE // 2)]
        with wave.open(str(output), 'wb') as stream:
            stream.setparams((1, 2, RATE, len(samples), 'NONE', 'not compressed'))
            stream.writeframes(struct.pack('<' + 'h'*len(samples), *samples))
        return output


def scenario(root, ffmpeg, mode):
    root.mkdir()
    private = root / 'separate-library'
    private.mkdir()
    original = root / 'original.txt'
    original.write_bytes(SCRIPT.encode('utf-8'))
    original_hash = sha(original)
    studio = StudioController(private_root=private, ffmpeg=ffmpeg)
    studio.new(SCRIPT, title='RES-03 pressure '+mode, input_kind='script')
    saved = studio.save(root / 'project.json')
    studio.open(saved)
    saved_hash = sha(saved)
    engine = ToneVoice()
    ballast = root / 'fixture-budget-ballast.bin'
    pressure = False
    retained = {}
    actual_usage = shutil.disk_usage

    def reported_usage(path):
        result = actual_usage(path)
        # Inject a low-free-space report only for the selected project cache.
        # Do not fill the runner's filesystem or patch the production guard.
        if pressure and mode == 'reported_free_space' and Path(path).resolve() == root / 'cache':
            return result._replace(free=0)
        return result

    def progress(message):
        nonlocal pressure, retained
        if message.startswith('Chapter 1 is complete') and not pressure:
            require(engine.calls == TEXTS[:2], 'Unexpected calls before pressure')
            retained = cache_snapshot(root)
            require(bool(retained), 'No sealed cache at first chapter')
            if mode == 'project_quota':
                # Logical quota is exhausted by retained project bytes. Sparse
                # fixture only; no actual filesystem exhaustion is attempted.
                with ballast.open('xb') as stream:
                    stream.truncate(BUDGET)
            pressure = True

    def render(**kwargs):
        return render_project(studio.plan(), root, engine=engine, ffmpeg=ffmpeg, **kwargs)

    expected_error = 'project disk budget' if mode == 'project_quota' else 'not enough free space'
    error_type = RuntimeError if mode == 'project_quota' else OSError
    try:
        with patch('carr_library.audio.jobs.shutil.disk_usage', side_effect=reported_usage):
            try:
                render(on_status=progress)
            except error_type as exc:
                require(expected_error in str(exc), 'Wrong pressure error: ' + str(exc))
            else:
                raise AssertionError('Expected disk pressure failure')
        require(pressure, 'Pressure was not injected')
        require(engine.calls == TEXTS[:2], 'Synthesis continued after pressure')
        require(read_json(root / 'render-journal.json')['state'] == 'failed', 'No failed journal')
        require(not list((root / 'renders').glob('*/complete.json')), 'Partial render published')
        require(not list(root.glob('.work-*')), 'Failed render left private work directory')
        require(retained.items() <= cache_snapshot(root).items(),
                'Sealed checkpoint changed after pressure')
        if mode == 'project_quota':
            require(ballast.stat().st_size == BUDGET, 'Retained project payload changed')
    finally:
        ballast.unlink(missing_ok=True)
        pressure = False

    studio = StudioController(private_root=private, ffmpeg=ffmpeg)
    studio.open(saved)
    result = render()
    require(engine.calls == TEXTS, 'Resume did not reuse sealed speech')
    folder = Path(result['output']).parent
    receipt = folder / 'complete.json'
    receipt_hash = sha(receipt)
    timeline = read_json(folder / 'timeline.json')
    require([line['text'] for line in timeline['lines']] == TEXTS, 'Subtitle identity changed')
    require(len(timeline['chapters']) == 3, 'Chapter count changed')
    cursor = 0
    for i, chapter in enumerate(timeline['chapters'], 1):
        end = chapter['end_frame']
        require(chapter['start_frame'] == cursor and end > cursor, 'Invalid chapter boundaries')
        info = wav_info(folder / f'chapter-{i:06d}.wav')
        require((info.rate, info.channels, info.frames) == (RATE, 2, end-cursor), 'Chapter PCM geometry')
        cursor = end
    for filename in ['master.wav', *result['stem_names']]:
        info = wav_info(folder / filename)
        require((info.rate, info.channels, info.frames) == (RATE, 2, cursor), 'Master/stem PCM geometry')
    require(len(result['stem_names']) >= 2, 'Missing role stems')
    for record in read_json(receipt)['files']:
        p = folder / record['name']
        require(p.stat().st_size == record['size'] and sha(p) == record['sha256'], 'Receipt mismatch')
    require(retained.items() <= cache_snapshot(root).items(), 'Resume changed sealed cache')
    replay = render()
    require(replay['run_key'] == result['run_key'] and engine.calls == TEXTS
            and sha(receipt) == receipt_hash, 'Replay was not exact')
    require(sha(original) == original_hash and sha(saved) == saved_hash
            and studio.draft.source_text == SCRIPT, 'Source or saved draft changed')
    return {'mode': mode, 'status': 'PASS', 'calls_before_failure': 2, 'resume_calls': 4,
            'avoided_resume_calls': 2, 'replay_calls': 0, 'frames': cursor,
            'retained_checkpoint_files': len(retained), 'receipt_sha256': receipt_hash}


def main():
    root, ffmpeg = (Path(value).resolve() for value in sys.argv[1:3])
    root.mkdir(exist_ok=False)
    results = [scenario(root / mode, ffmpeg, mode) for mode in ('project_quota', 'reported_free_space')]
    receipt = {'source_sha': sys.argv[3], 'status': 'PASS', 'synthetic_pcm_only': True,
               'physical_enospc': 'NOT_RUN', 'real_voice': 'NOT_RUN', 'NVDA': 'NOT_RUN',
               'native_keyboard': 'NOT_RUN', 'listening_quality': 'NOT_RUN', 'scenarios': results}
    (root / 'budget-receipt.json').write_text(json.dumps(receipt, indent=2)+'\n', encoding='utf-8')
    print(json.dumps(receipt), flush=True)


if __name__ == '__main__':
    main()
