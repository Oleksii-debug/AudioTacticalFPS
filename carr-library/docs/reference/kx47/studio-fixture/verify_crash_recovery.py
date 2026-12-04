"""Actual process-death and damaged speech-checkpoint probes (synthetic PCM)."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

from verify_selective_render import (
    SCRIPT, SyntheticVoice, tone, require, sha, read_json, verify_output,
)
from carr_library.audio import production
from carr_library.ui.audio_studio import StudioController

EXPECTED = ['Shall we test?', 'Почнімо перевірку.', 'Сигнал записано.', 'Чудово!', 'Of course.']
EXIT_CODE = 73


def controller(root, ffmpeg):
    studio = StudioController(private_root=root / 'separate-library', ffmpeg=ffmpeg)
    studio.open(root / 'project.json')
    return studio


def child(root, ffmpeg, boundary):
    studio = controller(root, ffmpeg)
    engine = SyntheticVoice()

    def die():
        # Persist only the synthetic call trace, then bypass every Python finally.
        (root / 'child-calls.json').write_text(json.dumps(engine.calls), encoding='utf-8')
        os._exit(EXIT_CODE)

    def status(message):
        if boundary == 'chapter' and message.startswith('Chapter 1 is complete'):
            die()

    if boundary == 'publication':
        original = production.atomic_json

        def interrupted(path, value, *args, **kwargs):
            if Path(path).name == 'render-journal.json' and value.get('state') == 'complete':
                # The final output directory has already moved into place.
                die()
            return original(path, value, *args, **kwargs)

        production.atomic_json = interrupted

    production.render_project(studio.plan(), root, engine=engine, ffmpeg=ffmpeg, on_status=status)
    raise AssertionError('The selected crash boundary was not reached')


def scenario(root, ffmpeg, kind):
    root.mkdir()
    (root / 'assets').mkdir()
    (root / 'separate-library').mkdir()
    tone(root / 'assets' / 'reaction.wav', 880, 1040)
    original = root / 'original.txt'
    original.write_bytes(SCRIPT.encode('utf-8'))
    original_hash = sha(original)
    studio = StudioController(private_root=root / 'separate-library', ffmpeg=ffmpeg)
    studio.new(SCRIPT, title='RES-03 crash recovery', input_kind='script')
    studio.save(root / 'project.json')
    boundary = 'publication' if kind == 'publication' else 'chapter'
    process = subprocess.run([sys.executable, str(Path(__file__).resolve()), '--child',
                              str(root), str(ffmpeg), boundary], timeout=120)
    require(process.returncode == EXIT_CODE, 'Child did not exit at the intended crash boundary')
    calls = read_json(root / 'child-calls.json')
    require([row[2] for row in calls] == EXPECTED[:5 if boundary == 'publication' else 3],
            'Unexpected child synthesis calls')
    require(read_json(root / 'render-journal.json')['state'] == 'running',
            'Process death did not leave the intended running journal')
    markers = list((root / 'renders').glob('*/complete.json'))
    require(len(markers) == (1 if boundary == 'publication' else 0),
            'Wrong publication state at crash boundary')
    before_complete = sha(markers[0]) if markers else None
    # Retain hashes of all checkpoints sealed before process death.
    speech_records = [path for path in (root / 'cache').glob('*.json')
                      if read_json(path).get('provenance', {}).get('kind') == 'speech']
    cached_before = {path.with_suffix('.wav').name: sha(path.with_suffix('.wav'))
                     for path in speech_records}
    require(len(cached_before) == len(calls), 'Unexpected sealed speech PCM checkpoint inventory')
    damaged_hash = None
    damaged_key = None
    if kind == 'corrupt':
        text_hash = hashlib.sha256(EXPECTED[0].encode('utf-8')).hexdigest()
        records = [path for path in (root / 'cache').glob('*.json')
                   if read_json(path).get('provenance', {}).get('text_sha256') == text_hash]
        require(len(records) == 1, 'Expected one exact speech checkpoint')
        damaged_key = records[0].stem
        payload = records[0].with_suffix('.wav')
        original_bytes = payload.read_bytes()
        damaged = bytearray(original_bytes)
        damaged[-1] ^= 1
        payload.write_bytes(damaged)
        damaged_hash = sha(payload)
        require(len(damaged) == len(original_bytes) and damaged_hash != hashlib.sha256(original_bytes).hexdigest(),
                'The intended same-size damage was not created')

    # Open a fresh controller and engine after the child process has died.
    studio = controller(root, ffmpeg)
    engine = SyntheticVoice()
    result = production.render_project(studio.plan(), root, engine=engine, ffmpeg=ffmpeg)
    verify_output(result, EXPECTED, ffmpeg)
    expected_new = [] if kind == 'publication' else EXPECTED[3:]
    if kind == 'corrupt':
        expected_new = EXPECTED[:1] + expected_new
    require([row[2] for row in engine.calls] == expected_new,
            'Recovery recomputed valid speech or failed to repair the damaged speech')
    require(read_json(root / 'render-journal.json')['state'] == 'complete',
            'Stale running journal was not repaired')
    require(studio.draft.source_text == SCRIPT and sha(original) == original_hash,
            'Original source changed during recovery')
    if before_complete:
        require(sha(markers[0]) == before_complete, 'Already published receipt was replaced')
    if damaged_key:
        quarantine = root / 'cache' / 'quarantine'
        payloads = list(quarantine.glob(damaged_key + '.wav.*'))
        require(len(payloads) == 1 and sha(payloads[0]) == damaged_hash, 'Damaged bytes not retained')
        require(sha(root / 'cache' / (damaged_key + '.wav')) != damaged_hash,
                'Damaged cache reused rather than repaired')
    preserved = {name: digest for name, digest in cached_before.items()
                 if name != (damaged_key + '.wav' if damaged_key else None)}
    for name, digest in preserved.items():
        require(sha(root / 'cache' / name) == digest, 'Valid checkpoint bytes changed: ' + name)
    folder = Path(result['output']).parent
    complete = folder / 'complete.json'
    receipt_before_replay = sha(complete)
    files_before_replay = {path.relative_to(folder).as_posix(): sha(path)
                           for path in folder.rglob('*') if path.is_file()}
    call_count = len(engine.calls)
    replay = production.render_project(studio.plan(), root, engine=engine, ffmpeg=ffmpeg)
    require(replay['run_key'] == result['run_key'] and len(engine.calls) == call_count,
            'Replay after recovery triggered new synthesis')
    verify_output(replay, EXPECTED, ffmpeg)
    require(sha(complete) == receipt_before_replay, 'Replay replaced accepted receipt')
    files_after_replay = {path.relative_to(folder).as_posix(): sha(path)
                          for path in folder.rglob('*') if path.is_file()}
    require(files_before_replay == files_after_replay, 'Replay changed published files or inventory')
    return {'scenario': kind, 'status': 'PASS', 'child_exit_code': process.returncode,
            'child_calls': len(calls), 'recovery_calls': call_count,
            'avoided_recovery_calls': len(EXPECTED) - call_count,
            'replay_new_calls': 0, 'frames': result['frames'],
            'preserved_checkpoint_hashes': len(preserved),
            'unchanged_replay_file_hashes': len(files_before_replay),
            'replay_receipt_sha256': receipt_before_replay,
            'damaged_bytes_retained': bool(damaged_key),
            'published_receipt_unchanged': bool(before_complete)}


def main():
    if sys.argv[1] == '--child':
        child(Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4])
        return
    root, ffmpeg = (Path(value).resolve() for value in sys.argv[1:3])
    source_sha = sys.argv[3]
    root.mkdir(exist_ok=False)
    results = []
    for kind in ('chapter', 'corrupt', 'publication'):
        result = scenario(root / kind, ffmpeg, kind)
        results.append(result)
        print(json.dumps(result), flush=True)
    receipt = {'source_commit_argument': source_sha, 'status': 'PASS', 'cases': results,
               'speech': 'synthetic PCM only', 'real_voice': 'NOT_RUN',
               'native_keyboard': 'NOT_RUN', 'NVDA': 'NOT_RUN', 'listening_quality': 'NOT_RUN'}
    (root / 'crash-receipt.json').write_text(json.dumps(receipt, indent=2) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
