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
    def git(*args):
        return subprocess.check_output(['git', '-C', str(repo), *args],
                                       encoding='utf-8', errors='surrogateescape', timeout=30).strip()
    # Git status alone trusts assume-unchanged and skip-worktree index flags.
    # Do not attribute a local voice run to a commit when product files can
    # differ from that commit without appearing in status.
    flags = git('ls-files', '-v', '-z', '--', 'carr-library').split('\0')
    require(not any(row and (row[0].islower() or row[0] == 'S') for row in flags),
            'Product checkout has assume-unchanged or skip-worktree files.')
    require(not git('status', '--porcelain', '--untracked-files=no'), 'Tracked checkout is dirty.')
    # Include ignored files: local Python/native modules can alter imports
    # without appearing in normal Git status. Even -B allows CPython to read
    # cached bytecode, including a cache whose header matches tracked source.
    # Acceptance therefore requires a cache-free product checkout. Non-code
    # notes remain allowed; this diagnostic never removes local files.
    # The director CI runs Python from carr-library itself; an untracked
    # module or package there can shadow an import even outside src/scripts.
    names = git('ls-files', '--others', '-z', '--', 'carr-library').split('\0')
    for name in filter(None, names):
        path = Path(name)
        suffix = path.suffix.lower()
        require(suffix not in {'.py', '.pyw', '.pyd', '.so', '.dll', '.pyc'},
                'Product checkout has untracked executable source or modules. '
                'Use a fresh cache-free checkout and run Python with -B.')
    return git('rev-parse', 'HEAD')


_DIVERSE_UK = (
    "Біля відчиненого вікна стоїть дерев'яний стіл.",
    "На подвір'ї діти збирають жовте листя.",
    "Після дощу над містом з'явилася веселка.",
    "У бібліотеці відвідувачі обирають нові книжки.",
    "Ми почули тихий шурхіт за дверима.",
    "Обережно постав чашку на полицю.",
    "Вузька стежка веде крізь густий ліс.",
    "Сестра розповіла цікаву історію про подорож.",
    "Завтра вранці вирушимо до залізничної станції.",
    "На кухні пахне свіжим хлібом і м'ятою.",
    "Хлопчик уважно слухав розмову дорослих.",
    "Під старим мостом повільно тече річка.",
    "Вечірнє світло торкнулося верхівок дерев.",
    "Будь ласка, перевір, чи зачинені двері.",
    "Далеко за пагорбом видніється невелике село.",
    "Надвечір повернемося додому й продовжимо читання.",
)



def extended_fixture(language, *, diverse_uk=False):
    if not diverse_uk:
        return ' '.join(f'{i}. {CASES[language][0]}' for i in range(1, 41))
    require(language == 'uk', 'Diverse fixture requires Ukrainian as second target.')
    text = ' '.join(_DIVERSE_UK)
    require(len(text) > 400 and len(set(_DIVERSE_UK)) == 16 and not any(c.isdecimal() for c in text),
            'Invalid diverse Ukrainian fixture.')
    return text


def script_for(voice, languages, *, edited=False, extended=False, diverse_uk=False):
    require(not diverse_uk or extended, 'Diverse fixture requires extended mode.')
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
        text = extended_fixture(b, diverse_uk=diverse_uk)
        require(len(text) > 400, 'Extended fixture is too short.')
        result += f'[language {b}]\nNarrator: {text}\n'
    return result


def read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def _verify_export_pcm(path, frames, intervals, *, master=None):
    with wave.open(str(path), 'rb') as audio:
        require((audio.getframerate(), audio.getnchannels(), audio.getsampwidth(), audio.getnframes())
                == (24000, 2, 2, frames), 'Invalid stem or chapter geometry.')
        for start, end in intervals:
            audio.setpos(start)
            remaining = end - start
            audible = False
            while remaining:
                count = min(remaining, 16384)
                raw = audio.readframes(count)
                require(len(raw) == count * 4, 'Incomplete stem or chapter PCM.')
                if master is not None:
                    require(raw == master.readframes(count),
                            'Chapter PCM differs from its master partition.')
                audible = audible or any(raw)
                remaining -= count
            require(audible, 'A stem or chapter interval is digitally silent.')


def _completion_names(folder, records):
    """Admit portable file identities before touching any listed payload."""
    from carr_library.audio.paths import filename_component

    require(type(records) is list, 'Invalid completion inventory.')
    names, folded = set(), {'complete.json'}
    for row in records:
        require(type(row) is dict, 'Invalid completion entry.')
        name = filename_component(row.get('name'))
        key = name.casefold()
        require(key not in folded, 'Unsafe or duplicate completion entry.')
        require(type(row.get('size')) is int and row['size'] >= 0
                and type(row.get('sha256')) is str
                and re.fullmatch(r'[0-9a-f]{64}', row['sha256']),
                'Invalid completion file identity.')
        names.add(name)
        folded.add(key)
    require({path.name for path in folder.iterdir()} == names | {'complete.json'},
            'Completion directory inventory mismatch.')
    return names


def verify_render(result, expected, *, stem_label='Narrator'):
    # The existing dry-stem probe keeps its strict default. Callers with a
    # typed pre-master plan must supply that plan's exact expected label.
    require(result['status'] == 'complete', 'Incomplete render.')
    folder = Path(result['output']).parent
    require(Path(result['output']).name == 'master.mp3', 'Unexpected output format.')
    from carr_library.audio.jobs import verified_reader

    with verified_reader(folder / 'complete.json') as stream:
        manifest = json.load(stream)
    names = _completion_names(folder, manifest['files'])
    for row in manifest['files']:
        with verified_reader(folder / row['name']) as stream:
            require(os.fstat(stream.fileno()).st_size == row['size']
                    and hashlib.file_digest(stream, 'sha256').hexdigest() == row['sha256'],
                    'Completion file mismatch.')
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
    require(all(line.get('role') == 'Narrator' for line in lines), 'Changed subtitle role.')
    require(all(type(line.get('start_frame')) is int and type(line.get('end_frame')) is int
                and 0 <= line['start_frame'] < line['end_frame'] <= result['frames'] for line in lines),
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
    # Reuse the production SRT serialization contract: cue order, exact role/text,
    # cue numbers and measured-frame timing, including submillisecond intervals.
    # The source timeline was checked independently above against the script and WAV.
    from carr_library.audio.production import _srt_document
    require(srt == _srt_document(lines, 24000), 'Invalid subtitle export.')
    # This fixed probe requests exactly one Narrator stem and two chapters.
    # A rehashed completion receipt cannot substitute for measured PCM.
    stem = 'stem-001.wav'
    chapter_names = ['chapter-000001.wav', 'chapter-000002.wav']
    require({stem, 'chapters.ffmeta', *chapter_names} <= names,
            'Missing requested stem or chapter export.')
    require(manifest.get('stem_names') == [stem]
            and manifest.get('stem_labels') == {stem: stem_label}
            and {n for n in names if n.startswith('stem-')} == {stem},
            'Incorrect Narrator stem identity.')
    chapters = timeline.get('chapters')
    require(isinstance(chapters, list) and len(chapters) == 2
            and chapters == manifest.get('chapters'), 'Incorrect chapter receipt.')
    position = 0
    # Reuse the exact chapter/master PCM check from the qualified #681 probe.
    with wave.open(str(folder / 'master.wav'), 'rb') as master:
        for chapter, name in zip(chapters, chapter_names):
            start, end = chapter.get('start_frame'), chapter.get('end_frame')
            require(type(start) is int and type(end) is int and start == position
                    and start < end <= result['frames'] and chapter.get('sample_rate') == 24000,
                    'Invalid chapter partition.')
            _verify_export_pcm(folder / name, end - start, [(0, end - start)], master=master)
            position = end
    require(position == result['frames'], 'Chapters do not cover the master.')
    require(lines[0]['end_frame'] <= chapters[0]['end_frame'] <= lines[1]['start_frame'],
            'Chapter boundary does not separate the two scripted scenes.')
    _verify_export_pcm(folder / stem, result['frames'],
                       [(line['start_frame'], line['end_frame']) for line in lines])
    return [event['sha256'] for event in events]


def dialogue_pcm_metrics(audio, intervals, frames):
    """Measure signal geometry, not speaker similarity or intelligibility."""
    import math
    import struct

    require(type(frames) is int and frames > 0 and
            (audio.getframerate(), audio.getnchannels(), audio.getsampwidth(), audio.getnframes())
            == (24000, 2, 2, frames), 'Invalid dialogue measurement PCM geometry.')
    rows = []
    cursor = 0
    for start, end in intervals:
        require(type(start) is int and type(end) is int and cursor <= start < end <= frames,
                'Invalid dialogue measurement interval.')
        audio.setpos(start)
        peak = [0, 0]
        energy = [0, 0]
        total = [0, 0]
        rail = [0, 0]
        silent = run = longest = leading = 0
        seen_signal = False
        remaining = end - start
        while remaining:
            count = min(remaining, 16384)
            raw = audio.readframes(count)
            require(len(raw) == count * 4, 'Incomplete dialogue measurement PCM.')
            for left, right in struct.iter_unpack('<hh', raw):
                for channel, sample in enumerate((left, right)):
                    peak[channel] = max(peak[channel], abs(sample))
                    energy[channel] += sample * sample
                    total[channel] += sample
                    rail[channel] += sample in (-32768, 32767)
                if left == right == 0:
                    silent += 1
                    run += 1
                    longest = max(longest, run)
                    if not seen_signal:
                        leading += 1
                else:
                    seen_signal = True
                    run = 0
            remaining -= count
        length = end - start
        rows.append({'start_frame': start, 'end_frame': end,
                     'frames': length, 'seconds': length / 24000,
                     'peak_abs_pcm16': peak,
                     'rms_pcm16': [math.sqrt(x / length) for x in energy],
                     'mean_pcm16': [x / length for x in total],
                     'rail_samples': rail, 'digital_zero_frames': silent,
                     'longest_digital_zero_run_frames': longest,
                     'leading_digital_zero_frames': leading,
                     'trailing_digital_zero_frames': run})
        cursor = end
    require(bool(rows), 'No dialogue intervals to measure.')
    return rows


def measure_scene_signal(result):
    """Bind diagnostics to the completed master/stem/timeline byte receipts."""
    from contextlib import contextmanager
    from carr_library.audio.jobs import verified_reader

    folder = Path(result['output']).parent
    with verified_reader(folder / 'complete.json') as stream:
        manifest = json.load(stream)
    _completion_names(folder, manifest['files'])
    files = {row['name']: row for row in manifest['files']}

    @contextmanager
    def admitted(name):
        require(name in files, 'Missing dialogue measurement artifact.')
        row = files[name]
        with verified_reader(folder / name) as stream:
            def check():
                stream.seek(0)
                require(os.fstat(stream.fileno()).st_size == row['size'] and
                        hashlib.file_digest(stream, 'sha256').hexdigest() == row['sha256'],
                        'Dialogue measurement artifact differs from completion receipt.')
                stream.seek(0)
            check()
            yield stream
            check()

    with admitted('timeline.json') as stream:
        timeline = json.load(stream)
    require(timeline['sample_rate'] == 24000, 'Invalid dialogue measurement timeline rate.')
    intervals = [(line['start_frame'], line['end_frame']) for line in timeline['lines']]
    result_metrics = {'algorithm': 'dialogue-pcm16-v1', 'sample_rate': 24000,
                      'timeline_sha256': files['timeline.json']['sha256']}
    for key, name in (('master', 'master.wav'), ('dry_stem', 'stem-001.wav')):
        with admitted(name) as stream, wave.open(stream, 'rb') as audio:
            rows = dialogue_pcm_metrics(audio, intervals, result['frames'])
        result_metrics[key] = {'sha256': files[name]['sha256'], 'lines': rows}
    return result_metrics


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


def verify_chapter_metadata(result, plan):
    """Independently verify the fixed probe's chapter navigation receipt (#699)."""
    folder = Path(result['output']).parent
    path = folder / 'chapters.ffmeta'
    require(path.is_file() and path.resolve(strict=True) == path,
            'Redirected or missing chapter metadata.')
    chapters = read_json(folder / 'timeline.json').get('chapters')
    require(isinstance(chapters, list) and len(chapters) == len(plan.scenes) == 2,
            'Unexpected planned chapter count.')
    require(plan.title == 'Local OmniVoice acceptance', 'Unexpected probe programme title.')
    metadata = [';FFMETADATA1', 'title=Local OmniVoice acceptance']
    for chapter, scene, title in zip(chapters, plan.scenes, ('First chapter', 'Second chapter')):
        require(chapter.get('id') == scene.id and chapter.get('title') == scene.title == title
                and chapter.get('sample_rate') == 24000,
                'Chapter identity differs from requested plan.')
        metadata.extend(['[CHAPTER]', 'TIMEBASE=1/24000', f"START={chapter['start_frame']}",
                         f"END={chapter['end_frame']}", 'title=' + title])
    require(path.read_bytes() == ('\n'.join(metadata) + '\n').encode('utf-8'),
            'FFmetadata does not describe the requested chapters.')


def verify_embedded_chapters(result, ffmpeg):
    """Verify native MP3 chapter navigation, not just its sidecar receipt."""
    folder = Path(result['output']).parent
    chapters = read_json(folder / 'timeline.json').get('chapters')
    require(isinstance(chapters, list) and len(chapters) == 2,
            'Unexpected probe chapter count.')
    expected = []
    cursor = 0
    for chapter, title in zip(chapters, ('First chapter', 'Second chapter')):
        start, end = chapter.get('start_frame'), chapter.get('end_frame')
        require(chapter.get('title') == title and chapter.get('sample_rate') == 24000
                and type(start) is int and type(end) is int and start == cursor < end,
                'Unexpected probe chapter geometry.')
        # MP3 CHAP timestamps have integer millisecond resolution. FFmpeg rounds
        # nonnegative frame times to nearest, with half milliseconds rounded up.
        start_ms, end_ms = ((frame * 1000 + 12000) // 24000 for frame in (start, end))
        require(start_ms < end_ms, 'A chapter collapses at MP3 timestamp resolution.')
        expected.append(f'\nTIMEBASE=1/1000\nSTART={start_ms}\nEND={end_ms}\ntitle={title}')
        cursor = end
    require(cursor == result['frames'], 'Chapters do not cover the master.')
    # Without -copyts, FFmpeg shifts CHAP times by the MP3 encoder delay.
    raw = subprocess.run([str(ffmpeg), '-nostdin', '-v', 'error', '-xerror', '-copyts',
                          '-protocol_whitelist', 'file', '-f', 'mp3', '-i', str(result['output']),
                          '-map_metadata', '0', '-map_chapters', '0', '-f', 'ffmetadata', '-'],
                         check=True, timeout=30, capture_output=True).stdout
    parts = raw.decode('utf-8').replace('\r\n', '\n').rstrip('\n').split('[CHAPTER]')
    header = parts[0].splitlines()
    require(header[:1] == [';FFMETADATA1']
            and [line for line in header[1:] if line.startswith('title=')]
            == ['title=Local OmniVoice acceptance'], 'MP3 programme title differs from request.')
    require([part.rstrip('\n') for part in parts[1:]] == expected,
            'Embedded MP3 chapters differ from the requested timeline.')


def verify_pcm_correspondence(master, decoded, frames, gain_db):
    """Coarse, gain-aware waveform check; not a perceptual quality metric."""
    from array import array
    import math
    import sys

    require(type(frames) is int and frames > 0, 'Invalid PCM correspondence frame count.')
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


def verify_dry_stem(result, ffmpeg, project, *, pre_master=False):
    """Reconstruct the dry fixture, including the programme limiter for v3+."""
    from tempfile import TemporaryDirectory

    folder = Path(result['output']).parent
    label = 'Narrator (pre-master)' if pre_master else 'Narrator'
    require(result.get('stem_labels') == {'stem-001.wav': label},
            'The dry probe stem label differs from the requested render schema.')
    if pre_master:
        report = result.get('master_processing')
        require(isinstance(report, dict) and report.get('effects') == []
                and type(report.get('mix')) in (int, float) and report['mix'] == 1
                and report.get('frames') == result['frames']
                and report.get('sample_rate') == 24000
                and report.get('output_sha256') == sha(folder / 'master.wav'),
                'Unexpected master processing for the dry probe.')
    def geometry(audio, frames):
        require((audio.getframerate(), audio.getnchannels(), audio.getsampwidth(), audio.getnframes())
                == (24000, 2, 2, frames), 'Unexpected dry-stem reconstruction geometry.')

    with TemporaryDirectory(prefix='.res01-stem-', dir=project) as temp:
        source = Path(temp) / 'stem-chapter.wav'
        decoded = Path(temp) / 'limited-chapter.wav'
        limited = []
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
                if pre_master:
                    part = Path(temp) / f'limited-{index:06d}.wav'
                    decoded.rename(part)
                    limited.append((part, frames))
                else:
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
                    decoded.unlink()
                source.unlink()
                cursor = end
            require(cursor == result['frames'], 'Incomplete dry-stem chapter partition.')
        if pre_master:
            # Schema v3+ chapters are slices of the programme after a second,
            # whole-programme limiter. Resetting that limiter at a chapter
            # boundary would certify the wrong signal when its state carries.
            assembled = Path(temp) / 'assembled.wav'
            with wave.open(str(assembled), 'wb') as audio:
                audio.setparams((2, 2, 24000, result['frames'], 'NONE', 'not compressed'))
                for part, frames in limited:
                    with wave.open(str(part), 'rb') as chapter:
                        geometry(chapter, frames)
                        remaining = frames
                        while remaining:
                            count = min(remaining, 16384)
                            raw = chapter.readframes(count)
                            require(len(raw) == count * 4, 'Incomplete reconstructed scene PCM.')
                            audio.writeframesraw(raw)
                            remaining -= count
                    part.unlink()
            frames = result['frames']
            graph = ('[0:a]aformat=sample_fmts=fltp:channel_layouts=stereo,'
                     'alimiter=limit=0.95:level=0:latency=1,'
                     f'aresample=24000,apad=whole_len={frames},atrim=end_sample={frames}[out]')
            subprocess.run([str(ffmpeg), '-nostdin', '-v', 'error', '-xerror',
                '-protocol_whitelist', 'file', '-f', 'wav', '-i', str(assembled),
                '-filter_complex', graph, '-map', '[out]', '-ar', '24000', '-ac', '2',
                '-c:a', 'pcm_s16le', '-rf64', 'auto', '-f', 'wav', '-n', str(decoded)],
                check=True, timeout=300, capture_output=True)
            with wave.open(str(decoded), 'rb') as reconstructed, wave.open(
                    str(folder / 'master.wav'), 'rb') as actual:
                geometry(reconstructed, frames)
                geometry(actual, frames)
                remaining = frames
                while remaining:
                    count = min(remaining, 16384)
                    raw = reconstructed.readframes(count)
                    require(len(raw) == count * 4 and raw == actual.readframes(count),
                            'Narrator stem does not reconstruct the dry programme PCM.')
                    remaining -= count


def verify_scene_render(result, expected, plan, ffmpeg, project):
    """Use the requested schema, never an untrusted label, to select the verifier."""
    pre_master = plan.render_schema_version >= 3
    require(not plan.master_effects and plan.master_mix == 1,
            'The fixed dry probe must not request master effects.')
    label = 'Narrator (pre-master)' if pre_master else 'Narrator'
    events = verify_render(result, expected, stem_label=label)
    verify_requested_timeline(result, plan)
    verify_chapter_metadata(result, plan)
    verify_embedded_chapters(result, ffmpeg)
    verify_dry_stem(result, ffmpeg, project, pre_master=pre_master)
    verify_listening_copy(result, ffmpeg, project)
    return events


def verify_listening_copy(result, ffmpeg, project):
    """Decode the actual MP3 without resampling; check exact frames and signal."""
    from tempfile import TemporaryDirectory

    folder = Path(result['output']).parent
    lines = read_json(folder / 'timeline.json')['lines']
    with TemporaryDirectory(prefix='.res01-decode-', dir=project) as temp:
        decoded = Path(temp) / 'decoded.wav'
        subprocess.run([str(ffmpeg), '-nostdin', '-v', 'error', '-xerror',
                        '-protocol_whitelist', 'file', '-f', 'mp3',
                        '-i', str(result['output']), '-map', '0:a:0', '-c:a', 'pcm_s16le',
                        '-f', 'wav', '-n', str(decoded)], check=True, timeout=300, capture_output=True)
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


def register_preflight_profile(omni, store, reference, transcript, toolkit, destination, *,
                               languages, device, reference_sha, interpreter_sha, runtime_sha=None):
    """Register only the exact v2 profile prepared from the preflight inputs."""
    _, assets = omni._runtime_spec(device, runtime_sha=runtime_sha, root=toolkit)
    runtime_sha = omni.digest(assets)
    manifest, intended_sha = omni.prepare_profile(reference, transcript, toolkit, destination,
        name='Local qualification', languages=languages, device=device, authorized=True,
        return_manifest_sha=True, runtime_sha=runtime_sha)
    manifest_sha = prepared_manifest_sha(manifest, engine=omni.ENGINE,
        files={omni._WAV: reference_sha, omni._TRANSCRIPT: hashlib.sha256(transcript.encode('utf-8')).hexdigest()},
        settings={'profile_format': 2, 'toolkit_root': str(toolkit), 'owner_authorized': True, 'device': device,
                  'languages': list(languages), 'interpreter_sha256': interpreter_sha,
                  'runtime': runtime_sha})
    require(manifest_sha == intended_sha, 'Prepared profile differs from the intended manifest.')
    profile = store.register(manifest, expected_sha256=manifest_sha)
    require(profile.manifest_sha256 == manifest_sha, 'Registered profile differs from reviewed manifest.')
    return profile


class CountingRegistry:
    """Observes the normal registry call; never substitutes the engine."""
    def __init__(self, registry, *, diagnostic_limit=None, diagnostic_steps=None):
        self.registry = registry
        self.calls = []
        require((diagnostic_limit, diagnostic_steps) == (None, None) or
                (diagnostic_limit == 200 and diagnostic_steps in (8, 16)), 'Invalid diagnostic variant.')
        self.diagnostic_limit = diagnostic_limit
        self.diagnostic_steps = diagnostic_steps

    def cache_identity(self, *args, **kwargs):
        identity = self.registry.cache_identity(*args, **kwargs)
        if self.diagnostic_limit is not None:
            return {**identity, 'res01_diagnostic_only': {'segment_limit': self.diagnostic_limit,
                                                        'steps': self.diagnostic_steps}}
        return identity

    def segment_limit(self, voice, *, cancelled=lambda: False):
        from carr_library.audio.engines import speech_segment_limit
        limit = speech_segment_limit(self.registry, voice, cancelled=cancelled)
        return limit if self.diagnostic_limit is None else min(limit, self.diagnostic_limit)

    def synthesize(self, text, output, *, voice, language, **kwargs):
        result = self.registry.synthesize(text, output, voice=voice, language=language, **kwargs)
        self.calls.append((voice, language, text))
        return result


def select_runtime_pack(omni, device, toolkit, *, require_cpu_pack=False, require_avx2_pack=False):
    """Require an exact dedicated CPU variant without changing product selection."""
    require(not (require_cpu_pack and require_avx2_pack),
            'Choose only one required OmniVoice CPU pack.')
    if require_cpu_pack or require_avx2_pack:
        require(device == 'CPU', 'The dedicated CPU pack requires --device CPU.')
    native, assets = omni._runtime_spec(device, root=toolkit)
    if require_cpu_pack:
        require(native == omni._CPU_NATIVE, 'The dedicated OmniVoice CPU pack is not installed.')
    if require_avx2_pack:
        require(native == omni._AVX2_NATIVE,
                'The dedicated OmniVoice AVX2 CPU pack is not selected; use an AVX2-only toolkit.')
    return native, assets


def run(args):
    from carr_library.audio import kx47_omnivoice as omni
    from carr_library.audio.jobs import RenderCancelled
    from carr_library.audio.model_manifest import local_path
    from carr_library.audio.production import render_project, speech_segments
    from carr_library.operations import ResourceBroker
    from carr_library.runtime_settings import EngineProfileStore, configured_voice_registry
    from carr_library.ui.audio_studio import StudioController

    require(os.name == 'nt', 'This probe requires the reviewed Windows model package.')
    languages = tuple(args.languages)
    diverse_uk = getattr(args, 'diverse_uk', False)
    diagnostic_limit = getattr(args, 'diagnostic_segment_limit', None)
    diagnostic_steps = getattr(args, 'diagnostic_steps', None)
    require(not diverse_uk or (args.extended and len(languages) == 2 and languages[1] == 'uk'),
            'Diverse fixture requires extended mode with Ukrainian second.')
    require((diagnostic_limit, diagnostic_steps) == (None, None) or
            (diagnostic_limit == 200 and diagnostic_steps in (8, 16) and diverse_uk),
            'Short diagnostic segments require explicit steps and diverse fixture.')
    require(len(languages) == 2 and len(set(languages)) == 2, 'Choose two different target languages.')
    require(set(languages) <= CASES.keys(), 'Choose target languages with a qualification fixture.')
    require(re.fullmatch(r'[a-z]{2,3}(?:-[a-z0-9]{2,8})*', args.reference_language),
            'Choose an explicit lowercase reference language code.')
    require(any(x != args.reference_language for x in languages), 'A target must be absent from the reference.')
    require(omni._DEVICE.fullmatch(args.device), 'Choose CPU or an explicit Vulkan device.')
    require(args.authorized and args.personal_noncommercial and args.reference_is_monolingual,
            'Explicit reference consent, model terms and source-language attestation are required.')
    repo = Path(__file__).resolve().parents[2]
    require(Path(omni.__file__).resolve().is_relative_to(repo / 'carr-library' / 'src'),
            'Use the source package from this checkout, not an installed copy.')
    source_sha = clean_source(repo)
    # Apply the same local-only path contract as the production engine before
    # resolving aliases, opening inputs or creating the private output tree.
    toolkit = local_path(args.toolkit)
    reference = local_path(args.reference)
    ffmpeg = local_path(args.ffmpeg)
    output = local_path(args.output, must_exist=False)
    require(not output.is_relative_to(repo) and not output.is_relative_to(toolkit),
            'Choose a new private output folder outside the checkout and toolkit.')
    transcript_path = local_path(args.transcript)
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
    input_hashes = {'reference_sha256': reference_sha,
                    'reference_transcript_sha256': transcript_sha,
                    'profile_transcript_sha256': hashlib.sha256(transcript.encode('utf-8')).hexdigest()}
    started = time.monotonic()
    native, assets = select_runtime_pack(omni, args.device, toolkit,
                                         require_cpu_pack=getattr(args, 'require_cpu_pack', False),
                                         require_avx2_pack=getattr(args, 'require_avx2_pack', False))
    runtime_sha = omni.digest(assets)
    output.mkdir(exist_ok=False)
    private = output / 'library'
    project = output / 'scene'
    private.mkdir()
    project.mkdir()
    (project / 'assets').mkdir()
    with omni._runtime(toolkit, lambda: False, device=args.device, runtime_sha=runtime_sha) as (_, _, interpreter_sha, declared):
        require(args.reference_language in declared, 'Reference language absent from pinned catalogue.')
        require(set(languages) <= declared, 'Target language absent from pinned catalogue.')
        omni._reference(reference)
    preflight = {'status': 'PREFLIGHT_PASS', 'source_sha': source_sha, 'device_requested': args.device,
                 'reference_language_attested': args.reference_language,
                 'requested_languages': list(languages),
                 'declared_languages': sorted(declared), 'rendered_languages': [],
                 'runtime_pack': native, 'runtime_sha256': runtime_sha,
                 'runtime_hashes': dict(assets), 'interpreter_sha256': interpreter_sha,
                 'ffmpeg_sha256': ffmpeg_sha, **input_hashes, 'inference': 'NOT_RUN'}
    require(clean_source(repo) == source_sha and sha(reference) == reference_sha
            and sha(ffmpeg) == ffmpeg_sha and sha(transcript_path) == transcript_sha,
            'An input changed during preflight.')
    with (output / 'preflight.json').open('x', encoding='utf-8') as stream:
        json.dump(preflight, stream, ensure_ascii=False, indent=2)
        stream.write('\n')
    if args.preflight_only:
        print('PREFLIGHT_PASS: reviewed runtime bytes and reference admission; inference NOT_RUN.')
        return
    profile = register_preflight_profile(omni, EngineProfileStore(private), reference, transcript,
        toolkit, output / 'profile', languages=languages, device=args.device,
        reference_sha=reference_sha, interpreter_sha=interpreter_sha, runtime_sha=runtime_sha)
    voice = 'local-' + profile.id + ':voice'

    def open_registry():
        registry = configured_voice_registry(private, ffmpeg=ffmpeg)
        rows = [v for v in registry.voices() if v.id == voice]
        require(len(rows) == 1 and tuple(rows[0].languages) == languages, 'Profile languages did not reopen.')
        require(registry.segment_limit(voice) == 400, 'Unexpected segmentation contract.')
        return CountingRegistry(registry, diagnostic_limit=diagnostic_limit, diagnostic_steps=diagnostic_steps)

    registry = open_registry()
    studio = StudioController(private_root=private, ffmpeg=ffmpeg)
    script = script_for(voice, languages, extended=args.extended, diverse_uk=diverse_uk)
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
        return render_project(studio.plan(), project, engine=registry, ffmpeg=ffmpeg,
                              broker=broker, **kwargs)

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
        expected.append(extended_fixture(languages[1], diverse_uk=diverse_uk))
    first = render()
    old = verify_scene_render(first, expected, studio.plan(), ffmpeg, project)
    pieces = [expected[1]]
    if args.extended:
        pieces.extend(speech_segments(expected[2], diagnostic_limit or 400))
    require(registry.calls == [(voice, languages[1], piece) for piece in pieces],
            'Unexpected resumed voice, language or exact segment text.')
    resume_calls = len(registry.calls)
    studio.edit_script(script_for(voice, languages, edited=True, extended=args.extended, diverse_uk=diverse_uk))
    studio.save()
    studio.open(saved)
    expected[1] = CASES[languages[1]][1]
    second = render()
    new = verify_scene_render(second, expected, studio.plan(), ffmpeg, project)
    require(len(registry.calls) == resume_calls + 1 and registry.calls[-1] == (voice, languages[1], expected[1]),
            'Text edit did not synthesize exactly the edited line.')
    require(old[1] != new[1] and all(a == b for i, (a, b) in enumerate(zip(old, new)) if i != 1),
            'Selective PCM reuse failed.')
    replay = render()
    require(verify_scene_render(replay, expected, studio.plan(), ffmpeg, project) == new,
            'Completed replay differs from verified render.')
    require(replay['run_key'] == second['run_key'] and len(registry.calls) == resume_calls + 1,
            'Exact replay did not use the completed render.')
    require(studio.draft.source_text == script and sha(reference) == reference_sha
            and sha(transcript_path) == transcript_sha, 'Original source, reference or transcript changed.')
    require(clean_source(repo) == source_sha and sha(ffmpeg) == ffmpeg_sha,
            'Checkout or FFmpeg changed during acceptance.')
    signal_diagnostics = measure_scene_signal(second)
    receipt = {'status': 'PASS', 'source_sha': source_sha, 'engine': omni.ENGINE,
        'device': args.device, 'declared_languages': sorted(declared), 'rendered_languages': list(languages),
        'reference_language_attested': args.reference_language, 'runtime_pack': native,
        'runtime_sha256': runtime_sha, 'runtime_hashes': dict(assets),
        'interpreter_sha256': interpreter_sha, 'ffmpeg_sha256': ffmpeg_sha, **input_hashes,
        'profile_reopened': True, 'checkpoint_cancelled': True, 'first_chapter_calls': 1,
        'resume_calls': resume_calls, 'edited_calls': 1, 'exact_replay_calls': 0,
        'extended': args.extended, 'frames': second['frames'], 'elapsed_seconds': round(time.monotonic()-started, 3),
        'chapter_metadata_correspondence': 'PASS',
        'embedded_mp3_chapters': 'PASS',
        'dry_stem_correspondence': 'PASS',
        'decoded_mp3_geometry_and_signal': 'PASS',
        'decoded_mp3_waveform_correspondence': 'PASS',
        'signal_diagnostics': signal_diagnostics,
        'listening_quality': 'NOT_RUN', 'network_isolation': 'NOT_RUN', 'native_keyboard': 'NOT_RUN', 'NVDA': 'NOT_RUN',
        'LoRA': 'NOT_RUN', 'distribution_clearance': 'NOT_RUN'}
    if diverse_uk:
        receipt['diverse_uk_fixture'] = True
    if diagnostic_limit is not None:
        receipt.update(diagnostic_segment_limit=diagnostic_limit, diagnostic_steps=diagnostic_steps)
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
    packs = parser.add_mutually_exclusive_group()
    packs.add_argument('--require-cpu-pack', action='store_true',
                       help='Require the dedicated baseline CPU runtime pack.')
    packs.add_argument('--require-avx2-pack', action='store_true',
                       help='Require the dedicated AVX2/FMA CPU runtime pack; reject other packs.')
    parser.add_argument('--authorized', action='store_true')
    parser.add_argument('--personal-noncommercial', action='store_true')
    parser.add_argument('--reference-is-monolingual', action='store_true')
    parser.add_argument('--extended', action='store_true')
    parser.add_argument('--diverse-uk', action='store_true')
    parser.add_argument('--diagnostic-segment-limit', type=int, choices=(200,))
    parser.add_argument('--diagnostic-steps', type=int, choices=(8, 16))
    parser.add_argument('--preflight-only', action='store_true')
    run(parser.parse_args())


if __name__ == '__main__':
    main()
