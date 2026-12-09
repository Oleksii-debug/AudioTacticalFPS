"""Mixed repeated/unique speech, a mid-chapter Stop, and selective edits.

Uses the existing Studio and synthetic PCM oracles. No model or private voice.
"""
import hashlib
import json
from pathlib import Path
import sys

from verify_selective_render import (
    SyntheticVoice, line_events, read_json, require, sha, tone,
    verify_output, verify_synthesis_requests,
)
from carr_library.audio.jobs import RenderCancelled
from carr_library.audio.production import render_project, replace_line_take
from carr_library.ui.audio_studio import StudioController

CHAPTERS = 6
CUT = 4


def fixture():
    script = ['[output format=mp3 sample_rate=8000 stems=true]',
              '[role Guide voice=fixture:guide language=en pan=left]',
              '[role Guest voice=fixture:guest language=uk pan=right]']
    rows = []
    for i in range(CHAPTERS):
        script.append(f'# Chapter {i+1}')
        if i == 0:
            script += ['[music mood=calm tempo=90 gain=0.1 seed=7]',
                       '[clip reaction.wav id=reaction track=sfx start=0.25 gain_db=-12]']
        override = 'uk' if i % 2 else None
        profile = 'dry' if override else 'question'
        entries = [('Guide', override, profile, 'Signal.'),
                   ('Guest', None, 'ironic' if i % 2 else 'exclamation', 'Signal.'),
                   ('Guide', None, 'statement', f'Chapter {i+1} unique.')]
        for j, (role, language, delivery, text) in enumerate(entries):
            if language:
                script.append('[language ' + language + ']')
            script += ['[delivery profile=' + delivery + ']', role + ': ' + text]
            rows.append((role, language, delivery, text))
            if j == 0:
                script.append('[pause 0.125]')
    return '\n'.join(script) + '\n', rows


def requests(rows):
    return list(dict.fromkeys(('fixture:guide' if role == 'Guide' else 'fixture:guest',
                              language or ('en' if role == 'Guide' else 'uk'), text)
                             for role, language, _, text in rows))


def cache_bytes(root):
    return sum(path.stat().st_size for path in (root / 'cache').rglob('*') if path.is_file())


def frequency(text):
    key = json.dumps(['fixture:guide', 'en', text], ensure_ascii=False).encode('utf-8')
    return 300 + int.from_bytes(hashlib.sha256(key).digest()[:4], 'big') % 1200


def main():
    root, ffmpeg = map(Path, sys.argv[1:3])
    source_sha = sys.argv[3]
    root = root.resolve()
    ffmpeg = ffmpeg.resolve(strict=True)
    root.mkdir(exist_ok=False)
    assets = root / 'assets'
    assets.mkdir()
    tone(assets / 'reaction.wav', 880, 1040)
    tone(assets / 'take-a.wav', 710, 5700)
    tone(assets / 'take-b.wav', 930, 8000)
    script, rows = fixture()
    original = root / 'original.txt'
    original.write_bytes(script.encode('utf-8'))
    original_hash = sha(original)
    private = root / 'separate-library'
    private.mkdir()
    studio = StudioController(private_root=private, ffmpeg=ffmpeg)
    studio.new(script, title='RES-03 mixed repeated queue', input_kind='script')
    saved = studio.save(root / 'project.json')
    studio.open(saved)
    expected = requests(rows)
    cutoff = len(requests(rows[:CUT*3]))
    require(len(expected) == CHAPTERS + 3 and cutoff == CUT + 3,
            'Mixed fixture does not distinguish repeated speech recipes')
    engine = SyntheticVoice()
    stopped = False
    status = []

    def progress(message):
        nonlocal stopped
        status.append(message)
        # Stop after the new raw speech step is durably sealed, not after a
        # completed chapter. The later voice processing must resume from cache.
        if message == 'Completed and saved an audio step.' and len(engine.calls) == cutoff:
            stopped = True

    def render(**kwargs):
        return render_project(studio.plan(), root, engine=engine, ffmpeg=ffmpeg, **kwargs)

    try:
        render(cancelled=lambda: stopped, on_status=progress)
    except RenderCancelled:
        pass
    else:
        raise AssertionError('Expected Stop inside a chapter')
    verify_synthesis_requests(engine.calls, expected[:cutoff])
    require(any(message.startswith(f'Rendering chapter {CUT} ') for message in status) and
            not any(message.startswith(f'Chapter {CUT} is complete') for message in status),
            'Stop was not inside the selected chapter')
    require(read_json(root / 'render-journal.json')['state'] == 'cancelled', 'Cancelled journal missing')
    require(not list((root / 'renders').glob('*/complete.json')), 'Cancelled run published completion')
    require(not list(root.glob('.work-*')), 'Temporary render directory survived Stop')
    stopped_bytes = cache_bytes(root)
    require(stopped_bytes > 0, 'No durable cache survived Stop')

    # New controller and engine instance: no in-memory engine counter is reused.
    studio = StudioController(private_root=private, ffmpeg=ffmpeg)
    studio.open(saved)
    engine = SyntheticVoice()

    def checked(result):
        return verify_output(result, [row[3] for row in rows], ffmpeg,
                             chapter_count=CHAPTERS, profiles=[row[2] for row in rows],
                             language_overrides=[row[1] for row in rows],
                             expected_roles=[row[0] for row in rows])

    first = render()
    before = checked(first)
    verify_synthesis_requests(engine.calls, expected[cutoff:])
    resumed = len(engine.calls)
    resumed_bytes = cache_bytes(root)
    events = line_events(before)
    require(len({event['event_id'] for event in events}) == len(rows), 'Repeated lines lost their event identities')
    groups = {}
    for row, event in zip(rows, events):
        previous = groups.setdefault(row, event['sha256'])
        require(previous == event['sha256'], 'Identical speech and delivery changed processed PCM')
    require(len(groups) < len(rows), 'Fixture did not exercise identical processed dialogue')

    edited_index = (CHAPTERS-2)*3 + 2
    role, language, profile, old_text = rows[edited_index]
    edited = old_text + ' Edited.'
    while frequency(edited) == frequency(old_text):
        edited += '!'
    studio.edit_script(studio.script.replace(old_text, edited, 1))
    studio.save()
    studio.open(saved)
    rows[edited_index] = (role, language, profile, edited)
    second = render()
    after = checked(second)
    verify_synthesis_requests(engine.calls, [*expected[cutoff:], ('fixture:guide', 'en', edited)])

    def unchanged(a, b):
        old, new = line_events(a), line_events(b)
        require([event['event_id'] for event in old] == [event['event_id'] for event in new],
                'Selective edit changed event identities')
        require(all((x['sha256'], x['frames']) == (y['sha256'], y['frames'])
                    for i, (x, y) in enumerate(zip(old, new)) if i != edited_index),
                'Selective edit invalidated unrelated audio')
        require(old[edited_index]['sha256'] != new[edited_index]['sha256'], 'Edited line kept old PCM')

    unchanged(before, after)

    def take(name):
        lineno = next(i for i, text in enumerate(studio.script.splitlines(), 1)
                      if text == 'Guide: ' + edited)
        studio.edit_script(replace_line_take(studio.script, lineno, name))
        studio.save()
        studio.open(saved)
        result = render()
        return result, checked(result)

    third, selected = take('take-a.wav')
    fourth, replaced = take('take-b.wav')
    unchanged(selected, replaced)
    old_event, new_event = (line_events(t)[edited_index] for t in (selected, replaced))
    require(new_event['selected_take'] == {'asset': 'take-b.wav', 'source_sha256': sha(assets/'take-b.wav')},
            'Selected take receipt mismatch')
    delta = new_event['frames'] - old_event['frames']
    require(delta > 0 and fourth['frames'] - third['frames'] == delta, 'Take length did not update master duration')
    require(all(b['start_frame'] - a['start_frame'] == delta
                for a, b in zip(selected['lines'][edited_index+1:], replaced['lines'][edited_index+1:])),
            'Later subtitle offsets did not follow changed take duration')
    require(len(engine.calls) == resumed + 1, 'Selected take caused speech synthesis')
    require(studio.draft.source_text == script and sha(original) == original_hash, 'Author original changed')
    require(len({item['run_key'] for item in (first, second, third, fourth)}) == 4, 'Edit reused stale run')
    final_bytes = cache_bytes(root)
    require(render()['run_key'] == fourth['run_key'] and len(engine.calls) == resumed + 1,
            'Exact replay recomputed speech')
    require(cache_bytes(root) == final_bytes and not list(root.glob('.work-*')),
            'Exact replay changed durable cache bytes or left a temporary render directory')
    receipt = {'source_commit_argument': source_sha, 'status': 'PASS', 'speech': 'synthetic PCM only',
               'chapters': CHAPTERS, 'lines': len(rows), 'unique_initial_speech_recipes': len(expected),
               'stopped_inside_chapter': CUT, 'first_attempt_calls': cutoff,
               'resume_calls': resumed, 'initial_repeated_calls_avoided': len(rows)-len(expected),
               'resume_calls_avoided': cutoff, 'text_edit_calls': 1, 'take_edit_calls': 0,
               'replay_calls': 0, 'take_duration_delta_frames': delta,
               'cache_bytes_after_stop': stopped_bytes, 'cache_bytes_after_resume': resumed_bytes,
               'cache_bytes_after_edits': final_bytes, 'original_sha256': original_hash,
               'real_voice': 'NOT_RUN', 'listening_quality': 'NOT_RUN', 'NVDA': 'NOT_RUN',
               'native_keyboard': 'NOT_RUN', 'long_duration': 'NOT_RUN'}
    (root/'repeated-queue-receipt.json').write_text(json.dumps(receipt, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    print(json.dumps(receipt, ensure_ascii=False))


if __name__ == '__main__':
    main()
