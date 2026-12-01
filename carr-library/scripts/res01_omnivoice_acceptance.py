"""Opt-in local OmniVoice acceptance; no model downloads or private uploads."""
import argparse
import hashlib
import json
import os
import re
from pathlib import Path
import subprocess
import time
import wave


CASES = {
    'ja': ('今日は静かな朝です。', '今日は穏やかな朝です。'),
    'pl': ('Dzisiaj jest spokojny poranek.', 'Dzisiaj jest pogodny poranek.'),
    'uk': ('Сьогодні тихий ранок.', 'Сьогодні погожий ранок.'),
    'en': ('It is a quiet morning today.', 'It is a peaceful morning today.'),
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def clean_source(repo):
    root = Path(repo).resolve(strict=True)

    def git(*args):
        return subprocess.check_output(['git', '-C', str(root), *args],
                                       encoding='utf-8', timeout=30)
    require(not git('status', '--porcelain', '--untracked-files=no', '--ignore-submodules=none').strip(),
            'Tracked checkout is dirty.')
    head = git('rev-parse', 'HEAD').strip()
    scope = ('carr-library/src', 'carr-library/scripts')
    indexed = git('ls-files', '-v', '-z', '--', *scope).split('\0')
    require(all(row.startswith('H ') for row in indexed if row),
            'Source files are hidden by index flags or are unmerged.')
    # Inspect ignored paths too: a clean tracked index does not establish that
    # an untracked Python module cannot shadow a reviewed source module.
    others = git('ls-files', '-z', '--others', '--exclude-standard', '--', *scope).split('\0')
    others += git('ls-files', '-z', '--others', '--ignored', '--exclude-standard', '--', *scope).split('\0')
    require(all(Path(row).parent.name == '__pycache__' and Path(row).suffix == '.pyc'
                for row in others if row), 'Untracked or ignored source-tree files are present.')
    # carr-library/.gitattributes specifies * -text: verify the exact checkout
    # bytes against HEAD, not Git's stat cache or a configured clean filter.
    algorithm = git('rev-parse', '--show-object-format').strip()
    require(algorithm in ('sha1', 'sha256'), 'Unsupported Git object format.')
    for row in git('ls-tree', '-r', '-z', head, '--', *scope).split('\0'):
        if not row:
            continue
        metadata, name = row.split('\t', 1)
        mode, kind, expected = metadata.split()
        require(mode in ('100644', '100755') and kind == 'blob', 'Non-regular tracked source path.')
        path = root / name
        require(path.is_file() and path.resolve(strict=True) == path, 'Redirected tracked source path.')
        with path.open('rb') as stream:
            size = os.fstat(stream.fileno()).st_size
            digest = hashlib.new(algorithm)
            digest.update(f'blob {size}\0'.encode('ascii'))
            count = 0
            while block := stream.read(1024 * 1024):
                digest.update(block)
                count += len(block)
        require(count == size and digest.hexdigest() == expected, 'Tracked source bytes differ from HEAD.')
    require(git('rev-parse', 'HEAD').strip() == head, 'Checkout HEAD changed during review.')
    return head


def local_path(path, *, strict=True):
    require(not str(path).startswith(('\\\\', '//')), 'Network paths are not permitted.')
    resolved = path.resolve(strict=strict)
    require(not str(resolved).startswith(('\\\\', '//')), 'Resolved network paths are not permitted.')
    return resolved


def fresh_source_imports(output):
    import sys
    require(not output.exists(), 'Choose a new private output folder.')
    require(not any(name == 'carr_library' or name.startswith('carr_library.') for name in sys.modules),
            'Start a fresh Python process without an imported product package.')
    # The probe is a standalone process. A new, non-existing cache prefix
    # avoids reading old source-adjacent bytecode, while suppressing writes.
    sys.dont_write_bytecode = True
    sys.pycache_prefix = str(output / '.probe-python-cache')


def verify_source_modules(repo):
    import sys
    root = (Path(repo) / 'carr-library' / 'src').resolve(strict=True)
    for name, module in tuple(sys.modules.items()):
        if name == 'carr_library' or name.startswith('carr_library.'):
            location = getattr(module, '__file__', None)
            require(location and Path(location).resolve(strict=True).is_relative_to(root),
                    'A product module was loaded outside the reviewed source checkout.')

def script_for(voice, languages, *, edited=False, extended=False):
    a, b = languages
    text = CASES[b][int(edited)]
    result = ('[output format=mp3 sample_rate=24000 stems=true]\n'
              '# First chapter\n'
              f'[role Narrator voice={voice} language={a}]\n'
              f'Narrator: {CASES[a][0]}\n'
              '# Second chapter\n'
              f'[language {b}]\nNarrator: {text}\n')
    if extended:
        # A genuinely long text line, not a looped audio file. Each sentence is
        # distinguishable by its numeral; the product must segment the line.
        text = ' '.join(f'{i}. {CASES[b][0]}' for i in range(1, 41))
        require(len(text) > 400, 'Extended fixture is too short.')
        result += f'[language {b}]\nNarrator: {text}\n'
    return result


def read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def verify_render(result, expected):
    require(result['status'] == 'complete', 'Incomplete render.')
    folder = Path(result['output']).parent
    require(Path(result['output']).name == 'master.mp3', 'Unexpected output format.')
    manifest = read_json(folder / 'complete.json')
    names = set()
    for row in manifest['files']:
        name = row['name']
        require(type(name) is str and Path(name).name == name and name not in {'.', '..'}
                and name not in names and '/' not in name and '\\' not in name,
                'Unsafe or duplicate completion entry.')
        names.add(name)
        path = folder / name
        require(path.is_file() and not path.is_symlink() and path.stat().st_size == row['size']
                and sha(path) == row['sha256'], 'Completion file mismatch.')
    require({'master.wav', 'master.mp3', 'timeline.json', 'subtitles.srt'} <= names,
            'Missing master or timeline files.')
    with wave.open(str(folder / 'master.wav'), 'rb') as audio:
        require((audio.getframerate(), audio.getnchannels(), audio.getsampwidth(), audio.getnframes())
                == (24000, 2, 2, result['frames']) and result['frames'] > 0, 'Invalid master geometry.')
        audio.setpos(audio.getnframes()-1)
        require(len(audio.readframes(1)) == 4, 'Incomplete master PCM.')
    timeline = read_json(folder / 'timeline.json')
    require(timeline['sample_rate'] == 24000, 'Invalid timeline sample rate.')
    lines = timeline['lines']
    require([line['text'] for line in lines] == expected, 'Changed subtitle text.')
    require(all(0 <= line['start_frame'] < line['end_frame'] <= result['frames'] for line in lines),
            'Invalid subtitle frame bounds.')
    require(all(a['end_frame'] <= b['start_frame'] for a, b in zip(lines, lines[1:])),
            'Overlapping subtitle intervals.')
    events = [event for scene in timeline['scenes'] for event in scene['events'] if event['kind'] == 'line']
    require(len(events) == len(lines) and all(re.fullmatch(r'[0-9a-f]{64}', e['sha256']) for e in events),
            'Invalid line-event count or hash.')
    with wave.open(str(folder / 'master.wav'), 'rb') as audio:
        for line in lines:
            audio.setpos(line['start_frame'])
            remaining = line['end_frame'] - line['start_frame']
            audible = False
            while remaining:
                count = min(remaining, 16384)
                raw = audio.readframes(count)
                require(len(raw) == count * 4, 'Incomplete dialogue PCM.')
                audible = audible or any(raw)
                remaining -= count
            require(audible, 'A complete dialogue interval is digitally silent.')
    srt = (folder / 'subtitles.srt').read_text(encoding='utf-8')
    require(srt.count(' --> ') == len(lines) and all(t in srt for t in expected), 'Invalid subtitle export.')
    return [event['sha256'] for event in events]


def verify_production_render(result, expected):
    """Independent checks of the specific two-chapter, one-role probe fixture."""
    hashes = verify_render(result, expected)
    folder = Path(result['output']).parent
    manifest = read_json(folder / 'complete.json')
    timeline = read_json(folder / 'timeline.json')
    require(all(result.get(key) == manifest.get(key) for key in (
        'status', 'frames', 'sample_rate', 'output_name', 'run_key', 'source_sha256',
        'chapters', 'files', 'stem_names', 'stem_labels')), 'Result differs from completion receipt.')
    frames = result['frames']
    require(type(frames) is int and frames > 0 and manifest.get('sample_rate') == 24000
            and manifest.get('output_name') == 'master.mp3', 'Invalid programme identity.')
    for key in ('run_key', 'source_sha256'):
        value = manifest.get(key)
        require(isinstance(value, str) and re.fullmatch(r'[0-9a-f]{64}', value), 'Invalid programme hash.')
    require(timeline.get('source_sha256') == manifest['source_sha256'], 'Timeline source identity mismatch.')
    require(len(expected) in (2, 3), 'Unexpected probe fixture size.')
    names = {row['name'] for row in manifest['files']}
    chapter_names = ['chapter-000001.wav', 'chapter-000002.wav']
    stem_name = 'stem-001.wav'
    require(set(chapter_names + [stem_name, 'chapters.ffmeta']) <= names,
            'Missing chapter, metadata or narrator stem.')
    require(manifest.get('stem_names') == [stem_name]
            and manifest.get('stem_labels') in ({stem_name: 'Narrator'}, {stem_name: 'Narrator (pre-master)'}),
            'Unexpected narrator stem routing.')
    require({n for n in names if n.startswith('stem-') or n.startswith('chapter-')}
            == set(chapter_names + [stem_name]), 'Unexpected chapter or stem file.')
    chapters = timeline.get('chapters')
    scenes = timeline.get('scenes')
    lines = timeline['lines']
    require(isinstance(chapters, list) and len(chapters) == 2 and chapters == manifest.get('chapters')
            and isinstance(scenes, list) and len(scenes) == 2, 'Invalid chapter or scene receipt.')
    cursor = 0
    line_index = 0
    scene_ids, event_ids = set(), set()
    for chapter, scene, title, count in zip(chapters, scenes, ('First chapter', 'Second chapter'), (1, len(expected)-1)):
        start, end = chapter['start_frame'], chapter['end_frame']
        require(type(start) is int and type(end) is int and start == cursor and start < end <= frames
                and chapter.get('title') == title and chapter.get('sample_rate') == 24000,
                'Invalid chapter frame partition.')
        scene_id = chapter.get('id')
        require(isinstance(scene_id, str) and bool(scene_id) and scene_id not in scene_ids
                and scene.get('scene_id') == scene_id, 'Invalid scene identity.')
        scene_ids.add(scene_id)
        events = scene.get('events')
        require(isinstance(events, list) and len(events) == count, 'Unexpected scene events.')
        for event in events:
            line = lines[line_index]
            event_id = event.get('event_id')
            offset, length = event.get('start_frame'), event.get('frames')
            require(event.get('kind') == 'line' and isinstance(event_id, str) and bool(event_id)
                    and event_id not in event_ids and line.get('event_id') == event_id
                    and line.get('role') == 'Narrator', 'Invalid line-event identity.')
            event_ids.add(event_id)
            require(type(offset) is int and type(length) is int and offset >= 0 and length > 0
                    and type(line['start_frame']) is int and type(line['end_frame']) is int
                    and line['start_frame'] == start + offset
                    and line['end_frame'] == start + offset + length <= end,
                    'Line timing differs from its scene event.')
            line_index += 1
        cursor = end
    require(cursor == frames and line_index == len(expected), 'Incomplete programme partition.')

    def timestamp(frame):
        ms = round(frame * 1000 / 24000)
        seconds, ms = divmod(ms, 1000)
        minutes, seconds = divmod(seconds, 60)
        hours, minutes = divmod(minutes, 60)
        return f'{hours:02}:{minutes:02}:{seconds:02},{ms:03}'

    srt = []
    for index, line in enumerate(lines, 1):
        srt.extend([str(index), f"{timestamp(line['start_frame'])} --> {timestamp(line['end_frame'])}",
                    ' '.join(('Narrator: ' + line['text']).splitlines()), ''])
    require((folder / 'subtitles.srt').read_text(encoding='utf-8') == '\n'.join(srt),
            'Subtitle text, numbering or timing differs from timeline.')

    def check_pcm(audio, expected_frames):
        require((audio.getframerate(), audio.getnchannels(), audio.getsampwidth(), audio.getnframes())
                == (24000, 2, 2, expected_frames), 'Invalid chapter or stem PCM geometry.')

    with wave.open(str(folder / 'master.wav'), 'rb') as master:
        for name, chapter in zip(chapter_names, chapters):
            remaining = chapter['end_frame'] - chapter['start_frame']
            with wave.open(str(folder / name), 'rb') as audio:
                check_pcm(audio, remaining)
                while remaining:
                    count = min(remaining, 16384)
                    raw = audio.readframes(count)
                    require(len(raw) == count * 4 and raw == master.readframes(count),
                            'Chapter PCM differs from its master partition.')
                    remaining -= count
    with wave.open(str(folder / stem_name), 'rb') as stem:
        check_pcm(stem, frames)
        stem.setpos(frames - 1)
        require(len(stem.readframes(1)) == 4, 'Incomplete narrator stem.')
        for line in lines:
            stem.setpos(line['start_frame'])
            remaining = line['end_frame'] - line['start_frame']
            audible = False
            while remaining:
                count = min(remaining, 16384)
                raw = stem.readframes(count)
                require(len(raw) == count * 4, 'Incomplete narrator stem interval.')
                audible = audible or any(raw)
                remaining -= count
            require(audible, 'Narrator stem is silent during a dialogue interval.')
    return hashes


def verify_exact_replay(second, replay, expected, hashes):
    require(replay['run_key'] == second['run_key'] and replay.get('files') == second.get('files'),
            'Exact replay changed its completed artifact receipt.')
    require(verify_production_render(replay, expected) == hashes,
            'Exact replay changed its measured line identities.')


def verify_requested_timeline(result, plan):
    """Bind every rendered line and its frame span to the dry probe plan."""
    path = Path(result['output']).parent / 'timeline.json'
    require(path.is_file() and path.resolve(strict=True) == path,
            'Redirected or missing timeline receipt.')
    timeline = read_json(path)
    scenes, lines, chapters = (timeline.get(k) for k in ('scenes', 'lines', 'chapters'))
    require(isinstance(scenes, list) and isinstance(lines, list) and isinstance(chapters, list)
            and len(scenes) == len(chapters) == len(plan.scenes) == 2,
            'Unexpected probe timeline structure.')
    index = 0
    cursor = 0
    for planned_scene, scene, chapter in zip(plan.scenes, scenes, chapters):
        start, end = chapter.get('start_frame'), chapter.get('end_frame')
        require(scene.get('scene_id') == chapter.get('id') == planned_scene.id
                and type(start) is int and type(end) is int and start == cursor < end,
                'Timeline chapter differs from requested plan.')
        events = scene.get('events')
        require(isinstance(events, list) and len(events) == len(planned_scene.events)
                and not scene.get('clips'), 'Unexpected timeline events or clips.')
        for planned, event in zip(planned_scene.events, events):
            require(index < len(lines), 'Missing requested dialogue line.')
            line = lines[index]
            require(event.get('kind') == 'line' and event.get('event_id') == planned.id == line.get('event_id')
                    and line.get('role') == planned.role and line.get('text') == planned.text
                    and event.get('language') == planned.language
                    and line.get('literal_narration') is planned.literal
                    and {'source_start', 'source_end'} <= line.keys()
                    and line.get('source_start') == planned.source_start
                    and line.get('source_end') == planned.source_end
                    and not {'selected_take', 'delivery', 'pause_after_frames'} & event.keys(),
                    'Rendered dialogue identity or provenance differs from requested line.')
            offset, length = event.get('start_frame'), event.get('frames')
            require(type(offset) is int and type(length) is int and length > 0
                    and offset == cursor - start and type(line.get('start_frame')) is int
                    and type(line.get('end_frame')) is int and line['start_frame'] == cursor
                    and line['end_frame'] == cursor + length <= end,
                    'Unexpected gap, overlap or frame geometry in dry dialogue.')
            cursor += length
            index += 1
        require(cursor == end, 'Unexpected unassigned chapter audio.')
    require(index == len(lines) and cursor == result['frames'],
            'Unexpected unassigned programme audio or dialogue.')


def verify_plan_receipt(result, project, plan, *, digest):
    """Bind the probe receipt and metadata to the independently requested plan."""
    key = result.get('run_key')
    require(type(key) is str and re.fullmatch(r'[0-9a-f]{64}', key), 'Invalid render key.')
    folder = Path(project).resolve(strict=True) / 'renders' / key
    require(folder.resolve(strict=True) == folder
            and Path(result['output']) == folder / 'master.mp3'
            and Path(result['manifest']) == folder / 'complete.json',
            'Render receipt points outside the requested production.')
    manifest_path = folder / 'complete.json'
    plan_path = folder.parent.parent / ('plan-' + key + '.json')
    for path in (manifest_path, plan_path, folder / 'chapters.ffmeta'):
        require(path.is_file() and path.resolve(strict=True) == path, 'Redirected or missing plan receipt.')
    manifest = read_json(manifest_path)
    require(manifest.get('encoded_peak_guard') == result.get('encoded_peak_guard'),
            'Listening-copy attenuation differs from completion receipt.')
    plan_hash = digest(plan.to_dict())
    require(digest(read_json(plan_path)) == plan_hash, 'Saved typed plan differs from requested plan.')
    frames = result.get('frames')
    require(type(frames) is int and frames > 0 and plan.sample_rate == 24000,
            'Invalid requested programme geometry.')
    for row in (manifest, result):
        require(type(row.get('schema_version')) is int and row['schema_version'] == 1
                and row.get('source_sha256') == plan.source_sha256
                and row.get('plan_sha256') == plan_hash
                and row.get('input_kind') == plan.input_kind
                and type(row.get('duration_seconds')) in (int, float)
                and row['duration_seconds'] == frames / plan.sample_rate,
                'Completion does not describe the requested plan and duration.')
    chapters = result['chapters']
    require(len(chapters) == len(plan.scenes) == 2, 'Unexpected planned chapter count.')
    # This fixture deliberately uses simple fixed titles: no generic FFmetadata
    # escaping or production encoder is used as the independent oracle.
    require(plan.title == 'Local OmniVoice acceptance', 'Unexpected probe programme title.')
    metadata = [';FFMETADATA1', 'title=Local OmniVoice acceptance']
    for chapter, scene, title in zip(chapters, plan.scenes, ('First chapter', 'Second chapter')):
        require(chapter.get('id') == scene.id and chapter.get('title') == scene.title == title,
                'Chapter identity differs from requested plan.')
        metadata.extend(['[CHAPTER]', 'TIMEBASE=1/24000', f"START={chapter['start_frame']}",
                         f"END={chapter['end_frame']}", 'title=' + title])
    require((folder / 'chapters.ffmeta').read_bytes() == ('\n'.join(metadata) + '\n').encode('utf-8'),
            'FFmetadata does not describe the requested chapters.')


def verify_pcm_correspondence(master, decoded, frames, gain_db):
    """Coarse, gain-aware waveform check; not a perceptual quality metric."""
    from array import array
    import math
    import sys

    require(type(gain_db) in (int, float) and -6 <= gain_db <= 0,
            'Invalid listening-copy attenuation.')
    gain = 10 ** (gain_db / 20)
    with wave.open(str(master), 'rb') as original, wave.open(str(decoded), 'rb') as copy:
        for audio in (original, copy):
            require((audio.getframerate(), audio.getnchannels(), audio.getsampwidth(), audio.getnframes())
                    == (24000, 2, 2, frames), 'Invalid PCM correspondence geometry.')
        remaining = frames
        while remaining:
            # Avoid judging a tiny codec-edge tail as an independent block.
            count = 24000 if remaining > 26400 else remaining
            samples = []
            for audio in (original, copy):
                raw = audio.readframes(count)
                require(len(raw) == count * 4, 'Incomplete PCM correspondence block.')
                pcm = array('h')
                pcm.frombytes(raw)
                if sys.byteorder != 'little':
                    pcm.byteswap()
                samples.append(pcm)
            a, b = samples
            for channel in (0, 1):
                energy = math.fsum((x * gain) ** 2 for x in a[channel::2])
                error = math.fsum((x * gain - y) ** 2
                                  for x, y in zip(a[channel::2], b[channel::2]))
                # Allow lossy coding error and quiet codec noise, but reject a
                # different, inverted, displaced, or missing substantial signal.
                require(error <= 0.75 * energy + count * 32 ** 2,
                        'Listening-copy waveform differs substantially from PCM master.')
            remaining -= count


def verify_dry_stem(result, ffmpeg, project):
    """Reconstruct the dry fixture's chapter mix from its actual narrator stem."""
    from tempfile import TemporaryDirectory

    folder = Path(result['output']).parent
    require(result.get('stem_labels') == {'stem-001.wav': 'Narrator'},
            'The dry probe must not claim pre-master processing.')
    def geometry(audio, frames):
        require((audio.getframerate(), audio.getnchannels(), audio.getsampwidth(), audio.getnframes())
                == (24000, 2, 2, frames), 'Unexpected dry-stem reconstruction geometry.')

    with TemporaryDirectory(prefix='.res01-stem-', dir=project) as temp:
        source = Path(temp) / 'stem-chapter.wav'
        decoded = Path(temp) / 'limited-chapter.wav'
        with wave.open(str(folder / 'stem-001.wav'), 'rb') as stem:
            geometry(stem, result['frames'])
            cursor = 0
            for index, chapter in enumerate(result['chapters'], 1):
                start, end = chapter['start_frame'], chapter['end_frame']
                require(type(start) is int and type(end) is int and start == cursor < end <= result['frames'],
                        'Invalid dry-stem chapter partition.')
                frames = end - start
                with wave.open(str(source), 'wb') as audio:
                    audio.setparams((2, 2, 24000, frames, 'NONE', 'not compressed'))
                    remaining = frames
                    while remaining:
                        count = min(remaining, 16384)
                        raw = stem.readframes(count)
                        require(len(raw) == count * 4, 'Incomplete retained narrator stem.')
                        audio.writeframesraw(raw)
                        remaining -= count
                # The fixed script has one role, no music/clips, and no master
                # effects. The documented scene limiter is the only remaining
                # transformation between the narrator stem and chapter WAV.
                graph = f'[0:a]alimiter=limit=0.95:level=0:latency=1,atrim=end_sample={frames}[out]'
                subprocess.run([str(ffmpeg), '-nostdin', '-v', 'error', '-xerror',
                    '-protocol_whitelist', 'file', '-f', 'wav', '-i', str(source),
                    '-filter_complex', graph, '-map', '[out]', '-ar', '24000', '-ac', '2',
                    '-c:a', 'pcm_s16le', '-rf64', 'auto', '-f', 'wav', '-n', str(decoded)],
                    check=True, timeout=300, capture_output=True)
                with wave.open(str(decoded), 'rb') as reconstructed, wave.open(
                        str(folder / f'chapter-{index:06d}.wav'), 'rb') as actual:
                    geometry(reconstructed, frames)
                    geometry(actual, frames)
                    remaining = frames
                    while remaining:
                        count = min(remaining, 16384)
                        raw = reconstructed.readframes(count)
                        require(len(raw) == count * 4 and raw == actual.readframes(count),
                                'Narrator stem does not reconstruct the dry chapter PCM.')
                        remaining -= count
                source.unlink()
                decoded.unlink()
                cursor = end
            require(cursor == result['frames'], 'Incomplete dry-stem chapter partition.')


def verify_listening_copy(result, ffmpeg, project):
    """Decode the actual MP3 without resampling; check exact frames and signal."""
    from tempfile import TemporaryDirectory

    folder = Path(result['output']).parent
    lines = read_json(folder / 'timeline.json')['lines']
    with TemporaryDirectory(prefix='.res01-decode-', dir=project) as temp:
        decoded = Path(temp) / 'decoded.wav'
        subprocess.run([str(ffmpeg), '-nostdin', '-v', 'error', '-xerror', '-f', 'mp3',
                        '-i', str(result['output']), '-map', '0:a:0', '-c:a', 'pcm_s16le',
                        '-f', 'wav', str(decoded)], check=True, timeout=300, capture_output=True)
        with wave.open(str(decoded), 'rb') as audio:
            require((audio.getframerate(), audio.getnchannels(), audio.getsampwidth(), audio.getnframes())
                    == (24000, 2, 2, result['frames']), 'Decoded listening-copy geometry differs from PCM master.')
            audio.setpos(audio.getnframes() - 1)
            require(len(audio.readframes(1)) == 4, 'Incomplete decoded listening copy.')
            for line in lines:
                audio.setpos(line['start_frame'])
                remaining = line['end_frame'] - line['start_frame']
                audible = False
                while remaining:
                    count = min(remaining, 16384)
                    raw = audio.readframes(count)
                    require(len(raw) == count * 4, 'Incomplete decoded dialogue interval.')
                    audible = audible or any(raw)
                    remaining -= count
                require(audible, 'A decoded dialogue interval is digitally silent.')
        guard = result.get('encoded_peak_guard')
        require(isinstance(guard, dict), 'Missing listening-copy attenuation receipt.')
        verify_pcm_correspondence(folder / 'master.wav', decoded, result['frames'], guard.get('gain_db'))


def prepared_manifest_sha(path, *, engine, files, settings):
    """Bind the prepared private profile to the exact preflight inputs.

    Return the digest of the bytes actually inspected; the existing registry
    must require that digest again under its writer transaction.
    """
    with Path(path).open('rb') as stream:
        raw = stream.read(65537)
    require(0 < len(raw) <= 65536, 'Invalid prepared manifest size.')
    manifest = json.loads(raw)
    require(isinstance(manifest, dict) and manifest.get('engine') == engine
            and manifest.get('personal_noncommercial') is True
            and manifest.get('files') == files and manifest.get('settings') == settings,
            'Prepared profile differs from the preflight inputs.')
    return hashlib.sha256(raw).hexdigest()


class CountingRegistry:
    """Observes the normal registry call; never substitutes the engine."""
    def __init__(self, registry):
        self.registry = registry
        self.calls = []

    def cache_identity(self, *args, **kwargs):
        return self.registry.cache_identity(*args, **kwargs)

    def segment_limit(self, voice):
        return self.registry.segment_limit(voice)

    def synthesize(self, text, output, *, voice, language, **kwargs):
        result = self.registry.synthesize(text, output, voice=voice, language=language, **kwargs)
        self.calls.append((voice, language, text))
        return result


def run(args):
    require(os.name == 'nt', 'This probe requires the reviewed Windows model package.')
    languages = tuple(args.languages)
    require(len(set(languages)) == 2, 'Choose two different target languages.')
    require(re.fullmatch(r'[a-z]{2,3}(?:-[a-z0-9]{2,8})*', args.reference_language),
            'Choose an explicit lowercase reference language code.')
    require(any(x != args.reference_language for x in languages), 'A target must be absent from the reference.')
    require(args.authorized and args.personal_noncommercial and args.reference_is_monolingual,
            'Explicit reference consent, model terms and source-language attestation are required.')
    repo = Path(__file__).resolve().parents[2]
    source_sha = clean_source(repo)
    toolkit = local_path(args.toolkit)
    reference = local_path(args.reference)
    ffmpeg = local_path(args.ffmpeg)
    output = local_path(args.output, strict=False)
    require(not output.is_relative_to(repo) and not output.is_relative_to(toolkit),
            'Choose a new private output folder outside the checkout and toolkit.')
    transcript_path = local_path(args.transcript)
    fresh_source_imports(output)

    from carr_library.audio import kx47_omnivoice as omni
    from carr_library.audio.jobs import RenderCancelled
    from carr_library.audio.production import render_project, speech_segments
    from carr_library.audio.models import digest
    from carr_library.operations import ResourceBroker
    from carr_library.runtime_settings import EngineProfileStore, configured_voice_registry
    from carr_library.ui.audio_studio import StudioController

    verify_source_modules(repo)
    require(omni._DEVICE.fullmatch(args.device), 'Choose CPU or an explicit Vulkan device.')
    with transcript_path.open('rb') as stream:
        raw = stream.read(16001)
    require(0 < len(raw) <= 16000, 'Reference transcript exceeds its byte budget.')
    transcript = omni.text(raw.decode('utf-8'), 'Exact reference transcript', maximum=4000).strip()
    require(bool(transcript), 'Reference transcript is empty.')
    transcript_sha = hashlib.sha256(raw).hexdigest()
    require(reference.is_file() and 0 < reference.stat().st_size <= 2 * 1024**2,
            'Choose a bounded local reference WAV.')
    reference_sha = sha(reference)
    ffmpeg_sha = sha(ffmpeg)
    started = time.monotonic()
    output.mkdir(exist_ok=False)
    private = output / 'library'
    project = output / 'scene'
    private.mkdir()
    project.mkdir()
    (project / 'assets').mkdir()
    with omni._runtime(toolkit, lambda: False) as (_, _, interpreter_sha, declared):
        require(set(languages) <= declared, 'Target language absent from pinned catalogue.')
        omni._reference(reference)
    preflight = {'status': 'PREFLIGHT_PASS', 'source_sha': source_sha, 'device_requested': args.device,
                 'source_identity': 'exact_tracked_src_and_scripts_git_blobs',
                 'declared_languages': sorted(declared), 'rendered_languages': [],
                 'runtime_hashes': dict(omni._ASSETS), 'interpreter_sha256': interpreter_sha,
                 'ffmpeg_sha256': ffmpeg_sha, 'inference': 'NOT_RUN'}
    verify_source_modules(repo)
    require(clean_source(repo) == source_sha and sha(reference) == reference_sha
            and sha(ffmpeg) == ffmpeg_sha and sha(transcript_path) == transcript_sha,
            'An input changed during preflight.')
    with (output / 'preflight.json').open('x', encoding='utf-8') as stream:
        json.dump(preflight, stream, ensure_ascii=False, indent=2)
        stream.write('\n')
    if args.preflight_only:
        print('PREFLIGHT_PASS: reviewed runtime bytes and reference admission; inference NOT_RUN.')
        return
    manifest = omni.prepare_profile(reference, transcript, toolkit, output / 'profile',
        name='Local qualification', languages=languages, device=args.device, authorized=True)
    manifest_sha = prepared_manifest_sha(manifest, engine=omni.ENGINE,
        files={omni._WAV: reference_sha, omni._TRANSCRIPT: hashlib.sha256(transcript.encode('utf-8')).hexdigest()},
        settings={'toolkit_root': str(toolkit), 'owner_authorized': True, 'device': args.device,
                  'languages': list(languages), 'interpreter_sha256': interpreter_sha,
                  'runtime': omni.digest(omni._ASSETS)})
    profile = EngineProfileStore(private).register(manifest, expected_sha256=manifest_sha)
    require(profile.manifest_sha256 == manifest_sha, 'Registered profile differs from reviewed manifest.')
    voice = 'local-' + profile.id + ':voice'

    def open_registry():
        registry = configured_voice_registry(private, ffmpeg=ffmpeg)
        rows = [v for v in registry.voices() if v.id == voice]
        require(len(rows) == 1 and tuple(rows[0].languages) == languages, 'Profile languages did not reopen.')
        require(registry.segment_limit(voice) == 400, 'Unexpected segmentation contract.')
        return CountingRegistry(registry)

    registry = open_registry()
    studio = StudioController(private_root=private, ffmpeg=ffmpeg)
    script = script_for(voice, languages, extended=args.extended)
    studio.new(script, title='Local OmniVoice acceptance', input_kind='script')
    saved = studio.save(project / 'project.json')
    studio.open(saved)
    broker = ResourceBroker.for_app(private)
    stop = False

    def progress(message):
        nonlocal stop
        if message.startswith('Chapter 1 is complete'):
            stop = True

    def render(**kwargs):
        plan = studio.plan()
        result = render_project(plan, project, engine=registry, ffmpeg=ffmpeg,
                                broker=broker, **kwargs)
        verify_plan_receipt(result, project, plan, digest=digest)
        verify_requested_timeline(result, plan)
        return result

    try:
        render(cancelled=lambda: stop, on_status=progress)
    except (RenderCancelled, InterruptedError):
        require(stop and registry.calls == [(voice, languages[0], CASES[languages[0]][0])],
                'Unexpected cancellation point or first-language synthesis.')
    else:
        raise ValueError('Expected checkpoint cancellation.')
    require(not list((project / 'renders').glob('*/complete.json')), 'Cancelled render published completion.')
    require(read_json(project / 'render-journal.json')['state'] == 'cancelled', 'Missing cancelled journal.')
    studio = StudioController(private_root=private, ffmpeg=ffmpeg)
    studio.open(saved)
    registry = open_registry()
    expected = [CASES[languages[0]][0], CASES[languages[1]][0]]
    if args.extended:
        expected.append(' '.join(f'{i}. {CASES[languages[1]][0]}' for i in range(1, 41)))
    first = render()
    old = verify_production_render(first, expected)
    verify_dry_stem(first, ffmpeg, project)
    verify_listening_copy(first, ffmpeg, project)
    pieces = [expected[1]]
    if args.extended:
        pieces.extend(speech_segments(expected[2], 400))
    require(registry.calls == [(voice, languages[1], piece) for piece in pieces],
            'Unexpected resumed voice, language or exact segment text.')
    resume_calls = len(registry.calls)
    studio.edit_script(script_for(voice, languages, edited=True, extended=args.extended))
    studio.save()
    studio.open(saved)
    expected[1] = CASES[languages[1]][1]
    second = render()
    new = verify_production_render(second, expected)
    verify_dry_stem(second, ffmpeg, project)
    verify_listening_copy(second, ffmpeg, project)
    require(len(registry.calls) == resume_calls + 1 and registry.calls[-1] == (voice, languages[1], expected[1]),
            'Text edit did not synthesize exactly the edited line.')
    require(old[1] != new[1] and all(a == b for i, (a, b) in enumerate(zip(old, new)) if i != 1),
            'Selective PCM reuse failed.')
    replay = render()
    require(replay['run_key'] == second['run_key'] and len(registry.calls) == resume_calls + 1,
            'Exact replay did not use the completed render.')
    verify_exact_replay(second, replay, expected, new)
    require(studio.draft.source_text == script and sha(reference) == reference_sha
            and sha(transcript_path) == transcript_sha, 'Original source, reference or transcript changed.')
    verify_source_modules(repo)
    require(clean_source(repo) == source_sha and sha(ffmpeg) == ffmpeg_sha,
            'Checkout or FFmpeg changed during acceptance.')
    receipt = {'status': 'PASS', 'source_sha': source_sha, 'engine': omni.ENGINE,
        'source_identity': 'exact_tracked_src_and_scripts_git_blobs',
        'device': args.device, 'declared_languages': sorted(declared), 'rendered_languages': list(languages),
        'reference_language_attested': args.reference_language, 'runtime_hashes': dict(omni._ASSETS),
        'interpreter_sha256': interpreter_sha, 'ffmpeg_sha256': ffmpeg_sha,
        'profile_reopened': True, 'checkpoint_cancelled': True, 'first_chapter_calls': 1,
        'resume_calls': resume_calls, 'edited_calls': 1, 'exact_replay_calls': 0,
        'extended': args.extended, 'frames': second['frames'], 'elapsed_seconds': round(time.monotonic()-started, 3),
        'requested_plan_receipts': 'PASS', 'requested_timeline_receipts': 'PASS',
        'dry_stem_correspondence': 'PASS', 'decoded_mp3_geometry_and_signal': 'PASS',
        'decoded_mp3_waveform_correspondence': 'PASS',
        'listening_quality': 'NOT_RUN', 'network_isolation': 'NOT_RUN', 'native_keyboard': 'NOT_RUN', 'NVDA': 'NOT_RUN',
        'LoRA': 'NOT_RUN', 'distribution_clearance': 'NOT_RUN'}
    with (output / 'acceptance.json').open('x', encoding='utf-8') as stream:
        json.dump(receipt, stream, ensure_ascii=False, indent=2)
        stream.write('\n')
    print('PASS: local synthesis and selective render. Listening and NVDA remain NOT_RUN.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('toolkit', 'reference', 'transcript', 'ffmpeg', 'output'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--reference-language', required=True)
    parser.add_argument('--languages', nargs=2, choices=tuple(CASES), default=('ja', 'pl'))
    parser.add_argument('--device', required=True)
    parser.add_argument('--authorized', action='store_true')
    parser.add_argument('--personal-noncommercial', action='store_true')
    parser.add_argument('--reference-is-monolingual', action='store_true')
    parser.add_argument('--extended', action='store_true')
    parser.add_argument('--preflight-only', action='store_true')
    run(parser.parse_args())


if __name__ == '__main__':
    main()
