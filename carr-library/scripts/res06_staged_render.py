"""Synthetic, explicitly approved continuation of the creative Studio diagnostic."""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import math
import struct
import wave

from res06_creative_handoff import ASSET, BUDGET, require, validate_scene


def file_hash(path):
    digest = sha256()
    with Path(path).open('rb') as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def synthetic_clip(path):
    """Deterministic 0.4-second, low-level PCM fixture, not a private recording."""
    with Path(path).open('xb') as handle, wave.open(handle, 'wb') as stream:
        stream.setparams((1, 2, 24000, 0, 'NONE', 'not compressed'))
        stream.writeframes(b''.join(struct.pack('<h', int(1800 * math.sin(2 * math.pi * 220 * i / 24000)))
                                    for i in range(9600)))
    return file_hash(path)


def approved_binding(script, retained_name, source_hash):
    require(retained_name == source_hash + '.wav' and len(source_hash) == 64
            and all(c in '0123456789abcdef' for c in source_hash), 'Unexpected retained asset identity.')
    require(script.count(ASSET) == 1, 'Selected placeholder is absent or ambiguous.')
    return script.replace(ASSET, retained_name, 1)


def validate_bound_scene(data, uk_voice, en_voice, retained_name, expected_lines):
    detached = deepcopy(data)
    require(len(detached['scenes']) == 1 and len(detached['scenes'][0]['clips']) == 1,
            'Unexpected number of scenes or clips after binding.')
    clip = detached['scenes'][0]['clips'][0]
    require(clip['asset'] == retained_name, 'The reviewed clip was not bound.')
    clip['asset'] = ASSET
    require(validate_scene(detached, uk_voice, en_voice) == expected_lines,
            'The reviewed dialogue changed during binding.')


def _verify_pcm(path, frames, *, master):
    """The short creative fixture must have real stereo PCM, not just a header."""
    peak = 0
    try:
        with wave.open(str(path), 'rb') as stream:
            require((stream.getframerate(), stream.getnframes(), stream.getnchannels(),
                     stream.getsampwidth(), stream.getcomptype()) == (24000, frames, 2, 2, 'NONE'),
                    'Master/stem PCM geometry changed.')
            remaining = frames
            while remaining:
                count = min(remaining, 4096)
                block = stream.readframes(count)
                require(len(block) == count * 4, 'Master/stem PCM payload is truncated.')
                peak = max(peak, max(abs(value) for (value,) in struct.iter_unpack('<h', block)))
                remaining -= count
    except (wave.Error, EOFError) as exc:
        raise ValueError('Invalid master/stem WAV.') from exc
    require(peak > 0, 'Unexpected silent track in the creative fixture.')
    if master:
        require(peak < 32767, 'Rendered master contains clipped PCM samples.')


def verify_render(result, expected_source, expected_plan):
    require(result['status'] == 'complete' and result['source_sha256'] == expected_source
            and result['plan_sha256'] == expected_plan and result['sample_rate'] == 24000,
            'The completed render does not match the reviewed Studio plan.')
    master = Path(result['output'])
    require(master.name == 'master.wav' and result['frames'] > 6000, 'Missing or too short master.')
    stem_names = result['stem_names']
    stem_labels = result['stem_labels']
    require(isinstance(stem_names, list) and len(stem_names) == 4
            and all(isinstance(name, str) and name.endswith('.wav')
                    and name != master.name for name in stem_names)
            and len(set(stem_names)) == 4,
            'Expected exactly four distinct WAV stem tracks, separate from the master.')
    require(isinstance(stem_labels, dict) and set(stem_labels) == set(stem_names),
            'Stem labels must identify exactly the exported stem files.')
    labels = tuple(stem_labels.values())
    require(all(any(label == name or label == name + ' (pre-master)' for label in labels)
                for name in ('Guide', 'Guest', 'Music (dry)', 'Clip track: ambience')), 'Unexpected stem identities.')
    records = {record['name']: record for record in result['files']}
    require(len(records) == len(result['files']), 'Duplicate output record.')
    for name in (master.name, *stem_names, 'timeline.json', 'subtitles.srt'):
        require(name in records and Path(name).name == name and '/' not in name and '\\' not in name,
                'Missing or invalid required output record.')
        path = master.parent / name
        record = records[name]
        require(path.is_file() and path.stat().st_size == record['size']
                and file_hash(path) == record['sha256'], 'Output bytes do not match the receipt.')
        if name.endswith('.wav'):
            _verify_pcm(path, result['frames'], master=name == master.name)
    require(not result['measurements']['clipped'], 'Rendered master clipped.')
    return {name: records[name]['sha256'] for name in (master.name, *stem_names)}


def run_staged_render(app, registry, ffmpeg, uk_voice, en_voice, creative_root, output, checkpoint):
    """Only called after the synthetic operator explicitly approves the staged render."""
    from carr_library.audio.clips import retain_pcm_asset
    from carr_library.audio.models import digest
    from carr_library.ui.audio_studio import StudioController

    original = creative_root / 'edited-project.json'
    original_hash = file_hash(original)
    studio = StudioController(private_root=app.root, registry=registry, ffmpeg=ffmpeg).open(original)
    initial = studio.plan()
    expected_lines = validate_scene(initial.to_dict(), uk_voice, en_voice)
    output.mkdir()
    folder = output / 'audio'
    folder.mkdir()
    clip = output / ASSET
    source_hash = synthetic_clip(clip)
    studio.configure(output_dir=folder)
    name, _ = retain_pcm_asset(clip, folder, expected_sha256=source_hash, disk_budget_bytes=BUDGET)
    require(file_hash(folder / 'assets' / name) == source_hash, 'Retained clip changed.')
    require(studio.edit_script(approved_binding(studio.script, name, source_hash)), 'No explicit binding edit.')
    plan = studio.plan()
    validate_bound_scene(plan.to_dict(), uk_voice, en_voice, name, expected_lines)
    saved = studio.save(output / 'staged-project.json')
    studio = StudioController(private_root=app.root, registry=registry, ffmpeg=ffmpeg).open(saved)
    require(studio.plan() == plan and studio.result is None, 'Staged plan did not reopen unchanged.')
    require(file_hash(original) == original_hash, 'The original reviewed project changed.')
    try:
        studio.render(cancelled=lambda: True)
    except InterruptedError:
        pass
    else:
        raise ValueError('Cancelled render was admitted.')
    require(studio.result is None and not (folder / 'render-journal.json').exists(), 'Cancellation started rendering.')
    checkpoint('STAGED_CLIP_REOPEN_PASS', {'retained_sha256': source_hash, 'cancelled_before_render': 'PASS',
               'staged_project_sha256': file_hash(saved), 'manual_render': 'NOT_RUN'})
    result = studio.render()
    hashes = verify_render(result, plan.source_sha256, digest(plan.to_dict()))
    require(file_hash(original) == original_hash and file_hash(clip) == source_hash
            and file_hash(folder / 'assets' / name) == source_hash, 'Render modified a source.')
    checkpoint('REAL_STAGED_STUDIO_RENDER_PASS', {'manual_render': 'PASS', 'master_and_stems_sha256': hashes,
               'duration_seconds': result['duration_seconds'], 'frames': result['frames'],
               'listening': 'NOT_RUN', 'NVDA': 'NOT_RUN', 'native_keyboard': 'NOT_RUN'})
    return result
