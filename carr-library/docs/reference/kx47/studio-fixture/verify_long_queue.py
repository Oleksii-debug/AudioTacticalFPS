"""Exercise the existing multi-chapter renderer with deterministic local PCM."""
import argparse
import json
from pathlib import Path
import time
import wave

from res03_long_geometry import decoded_geometry

from verify_selective_render import SyntheticVoice, tone, require, sha, read_json, line_events, verify_output, verify_synthesis_requests, RATE
from carr_library.audio.jobs import RenderCancelled
from carr_library.audio.models import digest
from carr_library.audio.production import render_project, replace_line_take
from carr_library.audio.publishing import PublicationService
from carr_library.ui.audio_studio import StudioController


CHAPTERS = 12
CUT = 6
PROFILES = ('question', 'statement', 'exclamation', 'dry', 'ironic')


def fixture():
    parts = ['[output format=mp3 sample_rate=8000 stems=true]',
             '[role Guide voice=fixture:guide language=en pan=left]',
             '[role Guest voice=fixture:guest language=uk pan=right]']
    expected = []
    for index in range(CHAPTERS):
        parts += [f'# Chapter {index+1}']
        if index == 0:
            parts += ['[clip reaction.wav id=reaction track=sfx start=0.25 gain_db=-12]']
        for j, role in enumerate(('Guide', 'Guest')):
            delivery = PROFILES[(index*2+j) % len(PROFILES)]
            line = f'Chapter {index+1}, synthetic line A.' if j == 0 else f'Глава {index+1}, синтетична репліка Б.'
            parts += [f'[delivery profile={delivery}]', f'{role}: {line}']
            expected.append(line)
    return '\n'.join(parts) + '\n', expected


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    parser.add_argument('ffmpeg', type=Path)
    parser.add_argument('source_sha')
    duration = parser.add_mutually_exclusive_group()
    duration.add_argument('--hour-pcm', action='store_true',
                          help='Use 160 seconds of synthetic PCM per authored line.')
    duration.add_argument('--two-hour-pcm', action='store_true',
                          help='Use 320 seconds of synthetic PCM per authored line.')
    args = parser.parse_args()
    root = args.root.resolve()
    ffmpeg = args.ffmpeg.resolve(strict=True)
    source_sha = args.source_sha
    minimum_seconds = 7200 if args.two_hour_pcm else 3600 if args.hour_pcm else 0
    speech_frames = (320 if args.two_hour_pcm else 160) * RATE if minimum_seconds else 5700
    # Finite independent geometry limit; generous for tempo effects and pauses.
    max_frames = max(1000000, CHAPTERS * 2 * (speech_frames * 2 + RATE))
    root.mkdir(exist_ok=False)
    assets = root / 'assets'
    assets.mkdir()
    tone(assets / 'reaction.wav', 880, 1040)
    tone(assets / 'take-a.wav', 710, speech_frames)
    tone(assets / 'take-b.wav', 930, speech_frames)
    script, expected = fixture()
    profiles = tuple(PROFILES[i % len(PROFILES)] for i in range(CHAPTERS * 2))
    language_overrides = (None,) * (CHAPTERS * 2)
    expected_roles = ('Guide', 'Guest') * CHAPTERS
    original = root / 'original.txt'
    original.write_bytes(script.encode('utf-8'))
    original_hash = sha(original)
    private = root / 'separate-library'
    private.mkdir()
    studio = StudioController(private_root=private, ffmpeg=ffmpeg)
    studio.new(script, title='RES-03 long synthetic chapter queue', input_kind='script')
    saved = studio.save(root / 'project.json')
    studio.open(saved)
    engine = SyntheticVoice(frames=speech_frames)
    cancel = False
    elapsed = []

    def progress(message):
        nonlocal cancel
        if message.startswith(f'Chapter {CUT} is complete'):
            cancel = True

    def render(**kwargs):
        started = time.perf_counter()
        try:
            return render_project(studio.plan(), root, engine=engine, ffmpeg=ffmpeg, **kwargs)
        finally:
            elapsed.append(round(time.perf_counter() - started, 6))

    try:
        render(cancelled=lambda: cancel, on_status=progress)
    except RenderCancelled:
        pass
    else:
        raise AssertionError('Expected cooperative cancellation after the sixth chapter')
    require(len(engine.calls) == CUT*2, 'Unexpected synthesis requests before cancellation')
    require(read_json(root / 'render-journal.json')['state'] == 'cancelled', 'Cancelled journal missing')
    require(not list((root / 'renders').glob('*/complete.json')), 'Cancelled run published completion')
    cancelled_count = len(engine.calls)

    studio = StudioController(private_root=private, ffmpeg=ffmpeg)
    studio.open(saved)
    first = render()
    before = verify_output(first, expected, ffmpeg, chapter_count=CHAPTERS,
                           profiles=profiles, language_overrides=language_overrides,
                           expected_roles=expected_roles, max_frames=max_frames)
    require(len(engine.calls) == CHAPTERS*2, 'Resume did not reuse the completed six chapters')
    require(len(set(engine.calls)) == len(engine.calls), 'Repeated synthesis request')
    verify_synthesis_requests(engine.calls, [
        ('fixture:guide', 'en', text) if i % 2 == 0 else
        ('fixture:guest', 'uk', text) for i, text in enumerate(expected)])
    resumed_count = len(engine.calls) - cancelled_count

    edited_index = 13
    old_text = expected[edited_index]
    # Choose a changed text whose deterministic test tone cannot collide
    # with the original synthetic voice/language/text recipe.
    import hashlib
    def frequency(text):
        key = json.dumps(['fixture:guest', 'uk', text], ensure_ascii=False).encode('utf-8')
        return 300 + int.from_bytes(hashlib.sha256(key).digest()[:4], 'big') % 1200
    edited = old_text + ' Змінено.'
    while frequency(edited) == frequency(old_text):
        edited += '!'
    studio.edit_script(studio.script.replace(old_text, edited, 1))
    studio.save()
    studio.open(saved)
    expected[edited_index] = edited
    second = render()
    after = verify_output(second, expected, ffmpeg, chapter_count=CHAPTERS,
                           profiles=profiles, language_overrides=language_overrides,
                           expected_roles=expected_roles, max_frames=max_frames)
    require(len(engine.calls) == CHAPTERS*2 + 1 and engine.calls[-1] == ('fixture:guest', 'uk', edited),
            'Text edit did not make exactly one synthesis request')
    old, new = line_events(before), line_events(after)
    require(old[edited_index]['sha256'] != new[edited_index]['sha256'], 'Text change did not change PCM')
    require(all(a['sha256'] == b['sha256'] for i, (a, b) in enumerate(zip(old, new))
                if i != edited_index), 'Text edit invalidated unchanged dialogue')

    def take(name):
        lineno = next(i for i, text in enumerate(studio.script.splitlines(), 1)
                      if text == 'Guest: ' + edited)
        studio.edit_script(replace_line_take(studio.script, lineno, name))
        studio.save()
        studio.open(saved)
        return render()

    third = take('take-a.wav')
    selected = verify_output(third, expected, ffmpeg, chapter_count=CHAPTERS,
                           profiles=profiles, language_overrides=language_overrides,
                           expected_roles=expected_roles, max_frames=max_frames)
    fourth = take('take-b.wav')
    replaced = verify_output(fourth, expected, ffmpeg, chapter_count=CHAPTERS,
                           profiles=profiles, language_overrides=language_overrides,
                           expected_roles=expected_roles, max_frames=max_frames)
    a, b = line_events(selected), line_events(replaced)
    require(len(engine.calls) == CHAPTERS*2+1, 'Selected take triggered synthesis')
    require(a[edited_index]['sha256'] != b[edited_index]['sha256'], 'Changed take kept old PCM')
    require(all(x['sha256'] == y['sha256'] for i, (x, y) in enumerate(zip(a, b))
                if i != edited_index), 'Take replacement invalidated unchanged dialogue')
    require(b[edited_index]['selected_take'] == {'asset': 'take-b.wav', 'source_sha256': sha(assets/'take-b.wav')},
            'Take receipt mismatch')
    require(studio.draft.source_text == script and sha(original) == original_hash, 'Original source changed')
    require(len({x['run_key'] for x in (first, second, third, fourth)}) == 4, 'Edit reused stale run')
    same = render()
    require(same['run_key'] == fourth['run_key'] and len(engine.calls) == CHAPTERS*2+1, 'Exact replay recomputed speech')

    line = replaced['lines'][edited_index]
    service = PublicationService(root, private_root=private, ffmpeg=ffmpeg,
                                 expected_plan_sha256=digest(studio.plan().to_dict()))
    master, start, end = service.review_line_playback(fourth['run_key'], line['event_id'])
    require((start, end) == (line['start_frame']/RATE, line['end_frame']/RATE), 'Playback range changed')
    exported = root.parent / (root.name + '-selected-line.wav')
    report = service.export_dialogue_line(fourth['run_key'], line['event_id'], exported)
    with wave.open(str(master), 'rb') as source, wave.open(str(exported), 'rb') as clip:
        source.setpos(line['start_frame'])
        frames = line['end_frame'] - line['start_frame']
        require(clip.getnframes() == report['frames'] == frames, 'Dialogue WAV frame count mismatch')
        require(clip.getframerate() == source.getframerate() == RATE, 'Dialogue WAV rate mismatch')
        require(clip.getnchannels() == source.getnchannels() == 2, 'Dialogue WAV channels mismatch')
        require(clip.readframes(frames) == source.readframes(frames), 'Dialogue WAV is not exact master PCM')
    require(len(elapsed) == 6, 'Render timing inventory mismatch')
    geometry = []
    if minimum_seconds:
        require(all(item['frames'] >= minimum_seconds * RATE for item in (first, second, third, fourth, same)),
                'Requested long PCM qualification did not reach its minimum duration')
        require(same['frames'] == fourth['frames'], 'Replay changed the retained frame extent')
        for item in (first, second, third, fourth):
            measurement = decoded_geometry(ffmpeg, item['output'], rate=RATE, channels=2, frames=item['frames'])
            geometry.append({'run_key': item['run_key'], **measurement})
    receipt = {'source_commit_argument': source_sha, 'status': 'PASS', 'speech': 'synthetic PCM only',
               'chapters': CHAPTERS, 'lines': CHAPTERS*2, 'cancelled_after_chapters': CUT,
               'first_attempt_synthesis_requests': cancelled_count,
               'resume_synthesis_requests': resumed_count,
               'avoided_synthesis_requests_on_resume': cancelled_count,
               'text_edit_new_requests': 1, 'text_edit_unchanged_lines': CHAPTERS*2-1,
               'take_replacement_new_requests': 0, 'take_replacement_unchanged_lines': CHAPTERS*2-1,
               'exact_replay_new_requests': 0, 'dialogue_export_pcm_exact': True,
               'original_sha256': original_hash, 'final_frames': fourth['frames'],
               'real_voice': 'NOT_RUN', 'listening_quality': 'NOT_RUN', 'NVDA': 'NOT_RUN',
               'native_keyboard': 'NOT_RUN',
               'long_duration': 'PASS' if minimum_seconds else 'NOT_RUN',
               'minimum_duration_seconds': minimum_seconds,
               'decoded_mp3_geometry': geometry,
               'input_pcm_seconds_per_line': speech_frames / RATE,
               'final_duration_seconds': fourth['frames'] / RATE,
               'render_elapsed_seconds': dict(zip(('stop', 'resume', 'text_edit',
                   'take_select', 'take_replace', 'replay'), elapsed))}
    (root/'long-queue-receipt.json').write_text(json.dumps(receipt, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    print(json.dumps(receipt, ensure_ascii=False))


if __name__ == '__main__':
    main()
