"""Synthetic, explicitly approved continuation of the creative Studio diagnostic."""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import json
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


def verify_staged_timeline(result, scene, source_hash, pauses, *, render_subtitles):
    """Check measured cues against the approved short creative fixture, not just file hashes."""
    folder = Path(result['output']).parent
    rate, total = result['sample_rate'], result['frames']

    def read(name):
        with (folder / name).open('rb') as stream:
            data = stream.read(1024 * 1024 + 1)
        require(len(data) <= 1024 * 1024, 'Creative timeline exceeds the fixture budget.')
        return data.decode('utf-8')

    try:
        timeline = json.loads(read('timeline.json'))
        srt = read('subtitles.srt')
    except (OSError, ValueError) as exc:
        raise ValueError('Invalid creative timeline or subtitles.') from exc
    require(type(timeline) is dict and timeline.get('source_sha256') == result['source_sha256']
            and type(timeline.get('sample_rate')) is int and timeline['sample_rate'] == rate,
            'Creative timeline changed the source or sample rate.')
    chapters, scenes, lines = (timeline.get(key) for key in ('chapters', 'scenes', 'lines'))
    require(type(chapters) is list and len(chapters) == 1 and type(chapters[0]) is dict
            and type(scenes) is list and len(scenes) == 1 and type(scenes[0]) is dict
            and type(lines) is list and len(lines) == 2, 'Unexpected creative timeline shape.')
    chapter, measured = chapters[0], scenes[0]
    require(chapter.get('id') == measured.get('scene_id') == scene['id']
            and chapter.get('title') == scene['title']
            and all(type(chapter.get(key)) is int for key in ('start_frame', 'end_frame', 'sample_rate'))
            and (chapter['start_frame'], chapter['end_frame'], chapter['sample_rate']) == (0, total, rate)
            and chapters == result.get('chapters'), 'Creative chapter geometry or identity changed.')
    events, clips = measured.get('events'), measured.get('clips')
    require(type(events) is list and len(events) == len(scene['events']) == 3
            and type(clips) is list and len(clips) == 1 and type(clips[0]) is dict,
            'Unexpected creative events or clip count.')
    position, cue_index = 0, 0
    for event, observed in zip(scene['events'], events, strict=True):
        require(type(observed) is dict and observed.get('event_id') == event['id']
                and observed.get('kind') == event['kind']
                and type(observed.get('start_frame')) is int and observed['start_frame'] == position
                and type(observed.get('frames')) is int and 0 < observed['frames'] <= total - position,
                'Creative event identity or measured interval changed.')
        end = position + observed['frames']
        if event['kind'] == 'line':
            line = lines[cue_index]
            require(type(line) is dict and line.get('event_id') == event['id']
                    and line.get('role') == event['role'] and line.get('text') == event['text']
                    and type(line.get('start_frame')) is int and type(line.get('end_frame')) is int
                    and (line['start_frame'], line['end_frame']) == (position, end),
                    'Creative subtitle cue changed the reviewed role, text or interval.')
            require(observed.get('delivery') == event['delivery']
                    and type(observed.get('pause_after_frames')) is int
                    and observed['pause_after_frames'] == pauses[event['id']],
                    'Creative delivery or its measured pause changed.')
            end += pauses[event['id']]
            cue_index += 1
        else:
            require(event['kind'] == 'pause' and observed['frames'] == round(event['seconds'] * rate),
                    'Creative explicit pause changed.')
        position = end
    require(position == total and cue_index == 2, 'Creative timeline does not cover the master.')
    clip, retained = clips[0], scene['clips'][0]
    require(clip.get('clip_id') == retained['id'] and clip.get('asset') == retained['asset']
            and clip.get('track') == retained['track'] and clip.get('source_sha256') == source_hash,
            'Creative clip identity or retained bytes changed.')
    geometry = {'start_frame': 0, 'frames': 4800, 'source_rate': 24000, 'source_frames': 9600,
                'source_start': 0, 'source_end': 4800, 'fade_in': 0, 'fade_out': 0}
    require(all(type(clip.get(key)) is int and clip[key] == expected for key, expected in geometry.items()),
            'Creative clip measured window changed.')
    require(srt == render_subtitles(lines, rate), 'Creative SRT differs from the measured timeline.')
    return lines


def run_staged_render(app, registry, ffmpeg, uk_voice, en_voice, creative_root, output, checkpoint):
    """Only called after the synthetic operator explicitly approves the staged render."""
    from carr_library.audio.clips import retain_pcm_asset
    from carr_library.audio.models import digest
    from carr_library.audio.production import _srt_document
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
    pauses = {event.id: round(event.delivery.settings()[3] * plan.sample_rate)
              for event in plan.scenes[0].events if getattr(event, 'delivery', None) is not None}
    verify_staged_timeline(result, plan.to_dict()['scenes'][0], source_hash, pauses,
                           render_subtitles=_srt_document)
    require(file_hash(original) == original_hash and file_hash(clip) == source_hash
            and file_hash(folder / 'assets' / name) == source_hash, 'Render modified a source.')
    checkpoint('REAL_STAGED_STUDIO_RENDER_PASS', {'manual_render': 'PASS', 'master_and_stems_sha256': hashes,
               'duration_seconds': result['duration_seconds'], 'frames': result['frames'],
               'listening': 'NOT_RUN', 'NVDA': 'NOT_RUN', 'native_keyboard': 'NOT_RUN'})
    return result
