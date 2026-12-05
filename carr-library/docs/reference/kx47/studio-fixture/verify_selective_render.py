"""Independent multi-chapter Studio acceptance probe; synthetic PCM, never speech."""
import hashlib
from fractions import Fraction
import json
import math
import re
from pathlib import Path
import struct
import subprocess
import sys
import wave

from carr_library.audio.ffmpeg import wav_info
from carr_library.audio.jobs import RenderCancelled
from carr_library.audio.production import render_project, replace_line_take
from carr_library.ui.audio_studio import StudioController


RATE = 8000
SCRIPT = (
    '[output format=mp3 sample_rate=8000 stems=true]\n'
    '# First chapter\n'
    '[role Guide voice=fixture:guide language=en pan=left]\n'
    '[role Guest voice=fixture:guest language=uk pan=right]\n'
    '[delivery profile=question]\n'
    'Guide: Shall we test?\n'
    '[language uk]\n'
    '[delivery profile=statement]\n'
    'Guide: Почнімо перевірку.\n'
    '[clip reaction.wav id=reaction track=sfx start=0.25 gain_db=-12]\n'
    '[delivery profile=dry]\n'
    'Guest: Сигнал записано.\n'
    '# Second chapter\n'
    '[delivery profile=exclamation]\n'
    'Guest: Чудово!\n'
    '[delivery profile=ironic]\n'
    'Guide: Of course.\n'
)


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def sha(path):
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def tone(path, frequency, frames=5700):
    with wave.open(str(path), 'wb') as output:
        output.setparams((1, 2, RATE, frames, 'NONE', 'not compressed'))
        for start in range(0, frames, 4096):
            output.writeframesraw(b''.join(
                struct.pack('<h', round(5000 * math.sin(i * frequency * math.tau / RATE)
                                        * min(i / 120, (frames - i) / 120, 1)))
                for i in range(start, min(start + 4096, frames))))


class SyntheticVoice:
    def __init__(self, *, frames=5700):
        self.calls = []
        self.frames = frames

    def cache_identity(self, voice):
        identity = {'synthetic_text_keyed_tone': 2, 'voice': voice}
        if self.frames != 5700:
            identity['frames'] = self.frames
        return identity

    def synthesize(self, text, output, *, voice, language, **kwargs):
        self.calls.append((voice, language, text))
        key = json.dumps([voice, language, text], ensure_ascii=False).encode('utf-8')
        frequency = 300 + int.from_bytes(hashlib.sha256(key).digest()[:4], 'big') % 1200
        tone(output, frequency, self.frames)
        return output


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8'))


def line_events(timeline):
    return [event for scene in timeline['scenes'] for event in scene['events']
            if event['kind'] == 'line']


SHORT_ROLES = ('Guide', 'Guide', 'Guest', 'Guest', 'Guide')
SHORT_PROFILES = ('question', 'statement', 'dry', 'exclamation', 'ironic')
SHORT_LANGUAGE_OVERRIDES = (None, 'uk', None, None, None)
# Independent fixture expectations, not values derived from the production code.
PAUSE_FRAMES = {'question': 1280, 'statement': 0, 'dry': 1840,
                'exclamation': 960, 'ironic': 1600}


def verify_delivery_events(events, profiles, language_overrides):
    require(len(events) == len(profiles) == len(language_overrides),
            'Delivery fixture expectation count mismatch')
    require([event['delivery']['profile'] for event in events] == list(profiles),
            'Delivery preset identity changed during production')
    require([event['pause_after_frames'] for event in events] ==
            [PAUSE_FRAMES[profile] for profile in profiles],
            'Delivery pauses do not match the requested sample boundaries')
    # Timeline records only explicit per-line overrides, not inherited role languages.
    for index, (event, override) in enumerate(zip(events, language_overrides)):
        require(('language' not in event if override is None else
                 event.get('language') == override),
                f'Line {index + 1} language override changed during production')


def verify_synthesis_requests(calls, expected):
    require(list(calls) == list(expected), 'Voice/language/text routing mismatch')


def verify_line_timing(timeline):
    """Independently join line cues to the measured per-scene event intervals."""
    chapters, scenes, lines = timeline['chapters'], timeline['scenes'], timeline['lines']
    require(len(chapters) == len(scenes), 'Timeline scene/chapter count mismatch')
    expected = []
    for chapter, scene in zip(chapters, scenes):
        require(chapter['id'] == scene['scene_id'], 'Timeline scene/chapter identity mismatch')
        for event in scene['events']:
            if event['kind'] != 'line':
                continue
            start = chapter['start_frame'] + event['start_frame']
            end = start + event['frames']
            require(chapter['start_frame'] <= start < end <= chapter['end_frame'],
                    'Line event interval outside its measured chapter')
            expected.append((event['event_id'], start, end))
    actual = [(line['event_id'], line['start_frame'], line['end_frame']) for line in lines]
    require(actual == expected, 'Subtitle cue is not bound to its measured line event')


def verify_srt_cues(document, lines, rate):
    """Check every serialized cue, not just substring presence or arrow count."""
    blocks = document.rstrip('\n').split('\n\n') if document else []
    require(len(blocks) == len(lines), 'SRT cue count mismatch')

    def millis(value):
        match = re.fullmatch(r'([0-9]{2,}):([0-5][0-9]):([0-5][0-9]),([0-9]{3})', value)
        require(match is not None, 'Invalid SRT timestamp')
        hours, minutes, seconds, fraction = map(int, match.groups())
        return ((hours * 60 + minutes) * 60 + seconds) * 1000 + fraction

    for number, (block, line) in enumerate(zip(blocks, lines), 1):
        rows = block.split('\n')
        require(len(rows) == 3 and rows[0] == str(number), 'SRT cue numbering or structure mismatch')
        times = rows[1].split(' --> ')
        require(len(times) == 2, 'SRT cue timing structure mismatch')
        actual = tuple(map(millis, times))
        start = Fraction(line['start_frame'] * 1000, rate)
        end = Fraction(line['end_frame'] * 1000, rate)
        require(0 <= start < end, 'SRT source interval is not positive')
        expected = (round(start), round(end))
        if expected[0] == expected[1]:
            expected = (start.__floor__(), end.__ceil__())
        require(actual == expected and actual[0] < actual[1], 'SRT measured timing mismatch')
        payload = ' '.join((line['role'] + ': ' + line['text']).splitlines())
        require(rows[2] == payload, 'SRT role or spoken text mismatch')


def verify_reaction_pcm(source, stem, total_frames, *, max_frames=1000000):
    """Independent PCM oracle for the fixed 0.25 s, -12 dB centered fixture clip."""
    start, count = 2000, 1040
    require(start + count <= total_frames <= max_frames, 'Reaction fixture geometry mismatch')
    with wave.open(str(source), 'rb') as audio:
        require((audio.getframerate(), audio.getnchannels(), audio.getsampwidth(), audio.getnframes())
                == (RATE, 1, 2, count), 'Reaction input PCM geometry mismatch')
        samples = struct.unpack('<' + 'h' * count, audio.readframes(count))
    with wave.open(str(stem), 'rb') as audio:
        require((audio.getframerate(), audio.getnchannels(), audio.getsampwidth(), audio.getnframes())
                == (RATE, 2, 2, total_frames), 'Reaction stem PCM geometry mismatch')
        require(audio.readframes(start) == bytes(start * 4), 'Reaction audio before its start')
        active = struct.unpack('<' + 'h' * (count * 2), audio.readframes(count))
        gain = 10 ** (-12 / 20) / math.sqrt(2)
        require(any(active), 'Reaction audio is silent')
        require(all(abs(value - sample * gain) <= 2
                    for sample, pair in zip(samples, zip(active[::2], active[1::2]))
                    for value in pair), 'Reaction stem differs from the centered, gain-adjusted source')
        remaining = total_frames - start - count
        while remaining:
            block = min(remaining, 4096)
            require(audio.readframes(block) == bytes(block * 4), 'Reaction audio outside its interval')
            remaining -= block


def verify_caption_identity(lines, expected_text, expected_roles):
    """Bind caption text and speaker to the authored fixture, not to another receipt."""
    require(len(lines) == len(expected_text) == len(expected_roles), 'Caption inventory mismatch')
    require([line['text'] for line in lines] == list(expected_text), 'Subtitle text changed')
    require([line['role'] for line in lines] == list(expected_roles), 'Subtitle speaker changed')


def verify_chapter_pcm(folder, chapters, rate):
    """Compare each chapter with the corresponding physical master PCM interval."""
    with wave.open(str(folder / 'master.wav'), 'rb') as master:
        require((master.getframerate(), master.getnchannels(), master.getsampwidth()) ==
                (rate, 2, 2), 'Master PCM format mismatch')
        cursor = 0
        for number, chapter in enumerate(chapters, 1):
            end = chapter['end_frame']
            require(chapter['start_frame'] == cursor and cursor < end <= master.getnframes(),
                    'Chapter PCM interval mismatch')
            with wave.open(str(folder / f'chapter-{number:06d}.wav'), 'rb') as audio:
                require((audio.getframerate(), audio.getnchannels(), audio.getsampwidth(), audio.getnframes()) ==
                        (rate, 2, 2, end - cursor), 'Chapter PCM format mismatch')
                remaining = end - cursor
                while remaining:
                    frames = min(remaining, 4096)
                    chunk = audio.readframes(frames)
                    actual = master.readframes(frames)
                    require(len(chunk) == len(actual) == frames * 4 and chunk == actual,
                            f'Chapter PCM differs from master: {number}')
                    remaining -= frames
            cursor = end
        require(cursor == master.getnframes(), 'Chapter PCM does not span master')


def verify_output(result, expected_text, ffmpeg, *, chapter_count=2,
                  profiles=SHORT_PROFILES, language_overrides=SHORT_LANGUAGE_OVERRIDES,
                  expected_roles=SHORT_ROLES, max_frames=1000000):
    folder = Path(result['output']).parent
    require(result['status'] == 'complete', 'Production did not complete')
    require(Path(result['output']).name == 'master.mp3', 'MP3 was not selected')
    manifest = read_json(folder / 'complete.json')
    for record in manifest['files']:
        path = folder / record['name']
        require(path.stat().st_size == record['size'] and sha(path) == record['sha256'],
                'Published file hash/size mismatch: ' + record['name'])
    timeline = read_json(folder / 'timeline.json')
    require(timeline['sample_rate'] == RATE, 'Timeline rate mismatch')
    master = wav_info(folder / 'master.wav')
    require((master.rate, master.channels, master.frames) == (RATE, 2, result['frames']),
            'Master PCM geometry mismatch')
    require(len(timeline['chapters']) == chapter_count, 'Unexpected chapter count')
    cursor = 0
    for number, chapter in enumerate(timeline['chapters'], 1):
        require(chapter['start_frame'] == cursor, 'Noncontiguous chapter')
        length = chapter['end_frame'] - cursor
        chapter_wav = wav_info(folder / f'chapter-{number:06d}.wav')
        require((chapter_wav.rate, chapter_wav.channels, chapter_wav.frames) == (RATE, 2, length),
                'Chapter PCM does not match its frame interval')
        cursor = chapter['end_frame']
    require(cursor == master.frames, 'Chapters do not span the master')
    verify_chapter_pcm(folder, timeline['chapters'], RATE)
    require(len(result['stem_names']) >= 3, 'Role/effect stems missing')
    for name in result['stem_names']:
        stem = wav_info(folder / name)
        require((stem.rate, stem.channels, stem.frames) == (RATE, 2, master.frames),
                'Stem duration or geometry mismatch')
    lines = timeline['lines']
    verify_caption_identity(lines, expected_text, expected_roles)
    require(all(0 <= line['start_frame'] < line['end_frame'] <= master.frames for line in lines),
            'Subtitle bounds outside master')
    require(all(a['end_frame'] <= b['start_frame'] for a, b in zip(lines, lines[1:])),
            'Unexpected overlapping dialogue')
    srt = (folder / 'subtitles.srt').read_text(encoding='utf-8')
    verify_line_timing(timeline)
    verify_srt_cues(srt, lines, RATE)
    verify_delivery_events(line_events(timeline), profiles, language_overrides)
    require(len(timeline['scenes'][0]['clips']) == 1 and
            not any(scene['clips'] for scene in timeline['scenes'][1:]), 'Reaction clip inventory mismatch')
    reaction = timeline['scenes'][0]['clips'][0]
    source = folder.parent.parent / 'assets' / 'reaction.wav'
    require(reaction['source_sha256'] == sha(source), 'Reaction source hash mismatch')
    require((reaction['clip_id'], reaction['asset'], reaction['track'],
             reaction['start_frame'], reaction['frames'], reaction['source_start'],
             reaction['source_end'], reaction['source_rate'], reaction['source_frames'],
             reaction['fade_in'], reaction['fade_out']) ==
            ('reaction', 'reaction.wav', 'sfx', 2000, 1040, 0, 1040, RATE, 1040, 0, 0),
            'Reaction clip measured placement or identity mismatch')
    candidates = [name for name, label in result['stem_labels'].items()
                  if label in ('Clip track: sfx', 'Clip track: sfx (pre-master)')]
    require(len(candidates) == 1 and candidates[0] in result['stem_names'],
            'Reaction stem routing mismatch')
    verify_reaction_pcm(source, folder / candidates[0], master.frames, max_frames=max_frames)
    subprocess.run([str(ffmpeg), '-nostdin', '-v', 'error', '-i',
                    str(folder / 'master.mp3'), '-f', 'null', '-'],
                   check=True, timeout=60)
    return timeline


def main():
    root, ffmpeg = map(Path, sys.argv[1:3])
    source_sha = sys.argv[3]
    root = root.resolve()
    ffmpeg = ffmpeg.resolve(strict=True)
    root.mkdir(exist_ok=False)
    assets = root / 'assets'
    assets.mkdir()
    tone(assets / 'reaction.wav', 880, 1040)
    tone(assets / 'take-a.wav', 710)
    tone(assets / 'take-b.wav', 930)
    source = root / 'script.txt'
    source.write_bytes(SCRIPT.encode('utf-8'))
    original_sha = sha(source)
    private = root / 'separate-library'
    private.mkdir()
    studio = StudioController(private_root=private, ffmpeg=ffmpeg)
    studio.new(SCRIPT, title='RES-03 synthetic selective render', input_kind='script')
    saved = studio.save(root / 'project.json')
    studio.open(saved)
    expected = ['Shall we test?', 'Почнімо перевірку.', 'Сигнал записано.', 'Чудово!', 'Of course.']
    engine = SyntheticVoice()
    cancel = False

    def progress(message):
        nonlocal cancel
        if message.startswith('Chapter 1 is complete'):
            cancel = True

    def render(**kwargs):
        return render_project(studio.plan(), root, engine=engine, ffmpeg=ffmpeg, **kwargs)

    try:
        render(cancelled=lambda: cancel, on_status=progress)
    except RenderCancelled:
        pass
    else:
        raise AssertionError('Expected cancellation at the first chapter checkpoint')
    require(len(engine.calls) == 3, 'First chapter was not independently checkpointed')
    require(read_json(root / 'render-journal.json')['state'] == 'cancelled', 'Missing cancelled journal')
    require(not list((root / 'renders').glob('*/complete.json')), 'Cancelled run published completion')
    # Recreate the controller to prove persistence, not simply reuse its in-memory draft.
    studio = StudioController(private_root=private, ffmpeg=ffmpeg)
    studio.open(saved)
    first = render()
    before = verify_output(first, expected, ffmpeg)
    require(len(engine.calls) == 5, 'Resume repeated completed speech requests')
    verify_synthesis_requests(engine.calls, [
        (voice, language, text) for (voice, language), text in zip(
            [('fixture:guide', 'en'), ('fixture:guide', 'uk'), ('fixture:guest', 'uk'),
             ('fixture:guest', 'uk'), ('fixture:guide', 'en')], expected)])
    studio.edit_script(studio.script.replace('Сигнал записано.', 'Сигнал перевірено.'))
    studio.save()
    studio.open(saved)
    expected[2] = 'Сигнал перевірено.'
    second = render()
    after = verify_output(second, expected, ffmpeg)
    require(len(engine.calls) == 6 and engine.calls[-1][2] == expected[2],
            'Text edit did not make exactly one new synthesis request')
    old, new = line_events(before), line_events(after)
    require(len(old) == len(new) == 5, 'Dialogue count changed')
    require(old[2]['sha256'] != new[2]['sha256'], 'Edited text produced unchanged PCM')
    require(all(old[i]['sha256'] == new[i]['sha256'] for i in (0, 1, 3, 4)),
            'Text edit invalidated unchanged lines')
    require(first['run_key'] != second['run_key'], 'Text edit reused the old production')

    def take(name):
        line = next(i for i, text in enumerate(studio.script.splitlines(), 1)
                    if text == 'Guest: ' + expected[2])
        studio.edit_script(replace_line_take(studio.script, line, name))
        studio.save()
        studio.open(saved)
        return render()

    third = take('take-a.wav')
    selected = verify_output(third, expected, ffmpeg)
    fourth = take('take-b.wav')
    replaced = verify_output(fourth, expected, ffmpeg)
    a, b = line_events(selected), line_events(replaced)
    require(len(engine.calls) == 6, 'Take selection/replacement unexpectedly synthesized speech')
    require(a[2]['sha256'] != b[2]['sha256'], 'Changed take produced unchanged PCM')
    require(all(a[i]['sha256'] == b[i]['sha256'] for i in (0, 1, 3, 4)),
            'Take replacement invalidated unrelated dialogue')
    require(b[2]['selected_take'] == {'asset': 'take-b.wav', 'source_sha256': sha(assets / 'take-b.wav')},
            'Selected take receipt mismatch')
    require(third['run_key'] != fourth['run_key'], 'Replacement take reused old production')
    require(studio.draft.source_text == SCRIPT and sha(source) == original_sha,
            'Original script was modified')
    same = render()
    require(same['run_key'] == fourth['run_key'] and len(engine.calls) == 6,
            'Exact replay did not reuse completed production')
    # Edit the pronunciation copy, not the immutable original. This is a
    # manually supplied combining stress mark, not a dictionary/quality claim.
    stressed = 'Почні\u0301мо переві\u0301рку.'
    require(studio.script.count(expected[1]) == 1, 'Ambiguous stress edit')
    studio.edit_script(studio.script.replace(expected[1], stressed),
                       reason='Reviewed synthetic stress fixture')
    studio.save()
    studio = StudioController(private_root=private, ffmpeg=ffmpeg)
    studio.open(saved)
    require(stressed in studio.script and studio.draft.source_text == SCRIPT,
            'Stress copy did not survive reopen independently of the original')
    expected[1] = stressed
    fifth = render()
    stressed_timeline = verify_output(fifth, expected, ffmpeg)
    stressed_events = line_events(stressed_timeline)
    require(len(engine.calls) == 7 and engine.calls[-1] ==
            ('fixture:guide', 'uk', stressed), 'Stress edit lost or repeated synthesis input')
    require(stressed_events[1]['sha256'] != b[1]['sha256'],
            'Text-keyed fixture did not change for reviewed stress')
    require(all(stressed_events[i]['sha256'] == b[i]['sha256'] for i in (0, 2, 3, 4)),
            'Stress edit invalidated unrelated processed dialogue')
    require(stressed_events[2]['selected_take'] == b[2]['selected_take'],
            'Stress edit changed retained recording identity')
    require(fifth['run_key'] != fourth['run_key'] and sha(source) == original_sha,
            'Stress edit reused stale production or modified original bytes')

    # Change processing only; raw synthesis must remain reusable.
    studio.edit_script(studio.script.replace('[delivery profile=ironic]',
                                             '[delivery profile=ironic gain=0.25]'))
    studio.save()
    studio = StudioController(private_root=private, ffmpeg=ffmpeg)
    studio.open(saved)
    sixth = render()
    delivery_timeline = verify_output(sixth, expected, ffmpeg)
    delivery_events = line_events(delivery_timeline)
    require(len(engine.calls) == 7, 'Delivery-only edit resynthesized speech')
    require(delivery_events[4]['delivery']['gain'] == 0.25 and
            delivery_events[4]['sha256'] != stressed_events[4]['sha256'],
            'Delivery gain edit was not applied')
    require(all(delivery_events[i]['sha256'] == stressed_events[i]['sha256']
                for i in (0, 1, 2, 3)), 'Delivery edit changed unrelated audio')
    require(sixth['run_key'] != fifth['run_key'], 'Delivery edit reused stale production')
    replay = render()
    require(replay['run_key'] == sixth['run_key'] and len(engine.calls) == 7,
            'Final edited production did not reuse cache')
    require(studio.draft.source_text == SCRIPT and sha(source) == original_sha,
            'Final edits modified the immutable source')
    receipt = {
        'source_commit_argument': source_sha,
        'status': 'PASS', 'speech': 'synthetic PCM only',
        'cancelled_first_chapter': True, 'chapters': 2,
        'first_attempt_synthesis_requests': 3, 'resumed_synthesis_requests': 2,
        'avoided_synthesis_requests_on_resume': 3,
        'text_edit_new_requests': 1, 'text_edit_unchanged_lines': 4,
        'take_selection_and_replacement_new_requests': 0,
        'take_replacement_unchanged_lines': 4, 'exact_replay_new_requests': 0,
        'stress_edit_new_requests': 1, 'stress_edit_unchanged_lines': 4,
        'stress_copy_reopened': True, 'delivery_only_new_requests': 0,
        'delivery_edit_unchanged_lines': 4, 'delivery_presets_verified': 5,
        'source_sha256': original_sha, 'final_frames': sixth['frames'],
        'run_keys': [item['run_key'] for item in (first, second, third, fourth, fifth, sixth)],
        'final_manifest_sha256': sha(Path(sixth['manifest'])),
        'real_voice': 'NOT_RUN', 'native_keyboard': 'NOT_RUN', 'NVDA': 'NOT_RUN',
        'listening_quality': 'NOT_RUN', 'long_duration': 'NOT_RUN',
    }
    (root / 'selective-render-receipt.json').write_text(
        json.dumps(receipt, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(receipt, ensure_ascii=False))


if __name__ == '__main__':
    main()
