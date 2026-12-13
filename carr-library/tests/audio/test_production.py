"""Audio pipeline regressions. ToneEngine is explicitly synthetic speech."""
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
import wave
import struct
import math
import os
import shutil
from unittest.mock import patch

from carr_library.audio.production import (parse_script, render_project, replace_line_delivery,
                                           replace_line_language, replace_line_take, replace_role_voice, speech_segments)
from carr_library.audio.models import Delivery, ProductionPlan, Effect, Role, Line, Scene, Pause
from carr_library.audio.jobs import RenderCancelled
from carr_library.audio.ffmpeg import wav_info


FFMPEG = Path(os.environ.get('CARR_FFMPEG') or shutil.which('ffmpeg') or '/missing-ffmpeg')


class ToneEngine:
    """A deterministic fixture, never a proof of real speech quality."""
    def __init__(self):
        self.calls = []

    def cache_identity(self, voice):
        return {'fixture': 'synthetic-tone-v1', 'voice': voice}

    def synthesize(self, text, output, **kwargs):
        self.calls.append(text)
        rate, frames = 8000, 1600
        freq = 330 + (sum(map(ord, text)) % 200)
        with wave.open(str(output), 'wb') as stream:
            stream.setparams((1, 2, rate, frames, 'NONE', 'not compressed'))
            stream.writeframes(b''.join(struct.pack('<h', int(7000*math.sin(i*2*math.pi*freq/rate))) for i in range(frames)))
        return output


class ProductionModelTests(unittest.TestCase):
    def test_round_trip_preserves_source_and_typed_directives(self):
        script = '# One\n[role Alice pan=left voice="local:One"]\n[effect Alice equalizer frequency=500 gain_db=2 q=1]\n[music mood=calm tempo=90 seed=4]\nAlice: Exact words.\n[pause 2]\n# Two\nNarrator: End.'
        plan = parse_script(script)
        restored = ProductionPlan.from_dict(json.loads(json.dumps(plan.to_dict())))
        self.assertEqual(plan, restored)
        self.assertEqual(plan.original_script, script)
        self.assertEqual(plan.roles[1].pan, -1)
        self.assertEqual(len(plan.scenes), 2)

    def test_rejects_unsafe_and_unknown_directives(self):
        for script in ('[shell rm -rf /]', '[pause nan]', '[sound ../outside.wav]', '[role X pan=inf]',
                       '[output format=hls]', '[music tempo=9999]', '[effect Narrator arbitrary command=1]'):
            with self.subTest(script=script), self.assertRaises(ValueError):
                parse_script(script)

    def test_rejects_plan_nan_bool_ranges_and_unknown_fields(self):
        plan = parse_script('Hello').to_dict()
        for value in (float('nan'), True, 2):
            bad = json.loads(json.dumps(plan))
            bad['roles'][0]['pan'] = value
            with self.assertRaises(ValueError):
                ProductionPlan.from_dict(bad)
        with self.assertRaises(ValueError):
            ProductionPlan.from_dict({**plan, 'execute': 'anything'})

    def test_multi_hour_duration_is_not_rejected(self):
        plan = parse_script('[output sample_rate=8000 stems=false]\n[pause 36000]')
        self.assertEqual(plan.scenes[0].events[0].seconds, 36000)

    def test_late_role_changes_do_not_rewrite_previous_speech(self):
        for script in ('Alice: First.\n[role Alice pan=left]\nAlice: Second.',
                       'Narrator: First.\n[effect Narrator highpass frequency=80]',
                       'Narrator: First.\n[music mood=suspense]'):
            with self.assertRaisesRegex(ValueError, 'before'):
                parse_script(script)

    def test_bounded_speech_segments_preserve_every_character(self):
        for content in ('A sentence. ' * 2000, 'Довгесловобезпробілу' * 700, 'Word' + ' ' * 16000):
            pieces = speech_segments(content)
            self.assertEqual(''.join(pieces), content)
            self.assertTrue(all(0 < len(piece) <= 7000 for piece in pieces))

    def test_take_directive_preserves_source_and_existing_line_identity(self):
        source = 'Alice: One.\r\nBob: Two.'
        with_take = replace_line_take(source, 1, 'selected take.wav')
        self.assertEqual(with_take, "[take 'selected take.wav']\r\n" + source)
        plan = parse_script(with_take)
        original = parse_script(source)
        self.assertEqual(plan.scenes[0].events[0].id, original.scenes[0].events[0].id)
        self.assertEqual(plan.scenes[0].events[0].text, original.scenes[0].events[0].text)
        self.assertEqual(ProductionPlan.from_dict(plan.to_dict()), plan)
        self.assertEqual(replace_line_take(with_take, 2, None), source)
        self.assertNotIn('selected_take', original.to_dict()['scenes'][0]['events'][0])
        for invalid in ('[take ../outside.wav]\nText', '[take one.wav]',
                        '[take one.wav]\n[pause 1]\nText', '[take one.mp3]\nText'):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                parse_script(invalid)

    def test_delivery_and_take_can_bind_the_same_unchanged_spoken_line(self):
        source = 'Alice: How are you?\r\nBob: Fine.'
        a = replace_line_take(source, 1, 'mic.wav')
        b = replace_line_delivery(a, 2, Delivery('question', pitch=1.7))
        plan = parse_script(b)
        event = plan.scenes[0].events[0]
        self.assertEqual(event.selected_take, 'mic.wav')
        self.assertEqual(event.delivery.settings(), (.98, 1.7, 1., .16))
        self.assertEqual(event.text, 'How are you?')
        self.assertEqual(ProductionPlan.from_dict(plan.to_dict()), plan)
        self.assertEqual(replace_line_delivery(b, 3, None), a)
        for value in ('[delivery pause_after=nan]', '[delivery profile=unknown]',
                      '[delivery tempo=0.1]', '[delivery gain=2.5]'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                parse_script(value + '\nAlice: Text.')

    def test_role_voice_keeps_prior_mixing_settings_and_spoken_events(self):
        source = ("[role 'Гість театру' pan=left voice=old]\r\n"
                  "[role 'Гість театру' rate=-2 volume=0.8 language=uk]\r\n"
                  "Гість театру: Приві́т!\r\nNarrator: Hello.")
        initial = parse_script(source)
        revised = replace_role_voice(source, 'Гість театру', 'local:O\'Brien voice', 'uk-UA')
        plan = parse_script(revised)
        self.assertEqual(plan.scenes, initial.scenes)
        self.assertEqual(plan.roles[0], initial.roles[0])
        guest = plan.roles[1]
        self.assertEqual((guest.voice, guest.language), ("local:O'Brien voice", 'uk-UA'))
        self.assertEqual((guest.pan, guest.rate, guest.volume), (-1., -2, .8))
        self.assertTrue(revised.endswith("Гість театру: Приві́т!\r\nNarrator: Hello."))
        self.assertEqual(revised.count('[role '), 2)
        self.assertEqual(replace_role_voice(revised, guest.name, guest.voice, guest.language), revised)

    def test_implicit_role_inserts_voice_before_pending_take_and_delivery(self):
        source = ("Narrator: Start.\r\n[take saved.wav]\r\n[delivery profile=question]\r\n"
                  "Guest: Ready?\r\nNarrator: Ready.")
        revised = replace_role_voice(source, 'Guest', 'local:guest', 'en-GB')
        self.assertIn('role Guest voice=local:guest language=en-GB]\r\n[take saved.wav]', revised)
        self.assertEqual(parse_script(revised).scenes, parse_script(source).scenes)
        self.assertEqual(parse_script(revised).roles[1].language, 'en-GB')
        with self.assertRaisesRegex(ValueError, 'Choose a role'):
            replace_role_voice(source, 'Another role', 'local:guest', 'en-GB')
        with self.assertRaisesRegex(ValueError, 'one script directive'):
            replace_role_voice(source, 'Guest', 'local:guest\nnew line', 'en-GB')

    def test_line_language_preserves_words_take_delivery_and_role(self):
        source = '[take saved.wav]\r\n[delivery profile=question]\r\nGuest: おはよう？\r\nGuest: Hello.'
        updated = replace_line_language(source, 3, 'ja', voice='local:clone')
        plan = parse_script(updated, voice='local:clone')
        first, second = plan.scenes[0].events
        self.assertEqual((first.text, first.selected_take, first.delivery.profile, first.language),
                         ('おはよう？', 'saved.wav', 'question', 'ja'))
        self.assertIsNone(second.language)
        self.assertNotIn('language', plan.to_dict()['scenes'][0]['events'][1])
        self.assertEqual(ProductionPlan.from_dict(plan.to_dict()), plan)
        self.assertEqual(replace_line_language(updated, 4, None), source)
        self.assertEqual(replace_line_language(updated, 4, 'ja'), updated)
        new_role = replace_role_voice('[language ja]\nGuest: Test.', 'Guest', 'local:clone', 'uk')
        self.assertTrue(new_role.startswith('[role Guest voice=local:clone language=uk]\n[language ja]'))
        for invalid in ('[language ja]', '[language ja]\n[pause 1]\nText',
                        '[language ja]\n[language uk]\nText', '[language "bad locale"]\nText'):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                parse_script(invalid)


@unittest.skipUnless(FFMPEG.is_file(), 'Requires an installed FFmpeg executable')
class ProductionRenderTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.engine = ToneEngine()
        self.plan = parse_script('[output sample_rate=8000]\n# First\n[role Alice pan=left]\nAlice: One.\n[pause 0.1]\n# Second\n[role Bob pan=right]\nBob: Two.')

    def tearDown(self):
        self.temp.cleanup()

    def run_plan(self, plan=None, **kwargs):
        return render_project(plan or self.plan, self.root, engine=self.engine, ffmpeg=FFMPEG, **kwargs)

    def test_replacing_a_selected_take_reuses_other_line_and_preserves_subtitles(self):
        from carr_library.audio.clips import retain_pcm_asset
        for label in ('first', 'replacement'):
            ToneEngine().synthesize(label, self.root / (label + '.wav'))
        first, _ = retain_pcm_asset(self.root / 'first.wav', self.root)
        second, _ = retain_pcm_asset(self.root / 'replacement.wav', self.root)
        source = ('[output sample_rate=8000]\n'
                  '[role Alice voice=unavailable:clone pan=left]\n'
                  'Alice: Exact recorded text.\nBob: Reusable synthesized text.')
        updated = replace_line_take(source, 3, first)
        a = self.run_plan(parse_script(updated))
        b = self.run_plan(parse_script(replace_line_take(updated, 4, second)))
        self.assertEqual(self.engine.calls, ['Reusable synthesized text.'])
        a_dir, b_dir = (Path(result['output']).parent for result in (a, b))
        timelines = [json.loads((folder / 'timeline.json').read_text(encoding='utf-8'))
                     for folder in (a_dir, b_dir)]
        old, new = (value['scenes'][0]['events'] for value in timelines)
        self.assertEqual(old[1], new[1])
        self.assertNotEqual(old[0]['sha256'], new[0]['sha256'])
        self.assertEqual(new[0]['selected_take']['asset'], second)
        self.assertIn('Exact recorded text.', (b_dir / 'subtitles.srt').read_text(encoding='utf-8'))

    def test_recorded_dialogue_renders_without_a_synthesis_engine(self):
        from carr_library.audio.clips import retain_pcm_asset

        recording = self.root / 'original.wav'
        ToneEngine().synthesize('Recorded speech fixture', recording)
        asset, _ = retain_pcm_asset(recording, self.root)
        script = ('[output sample_rate=8000]\n[role Alice voice=unavailable:clone]\n'
                  'Alice: Exact recorded text.')
        with self.assertRaisesRegex(ValueError, 'configured local speech engine'):
            render_project(parse_script(script), self.root, engine=None, ffmpeg=FFMPEG)
        selected = parse_script(replace_line_take(script, 3, asset))
        result = render_project(selected, self.root, engine=None, ffmpeg=FFMPEG)
        self.assertEqual(result['status'], 'complete')
        subtitles = Path(result['output']).with_name('subtitles.srt').read_text(encoding='utf-8')
        self.assertIn('Exact recorded text.', subtitles)

    def test_line_delivery_uses_dsp_and_applies_exact_pause_outside_subtitle(self):
        from carr_library.audio.models import digest
        from carr_library.audio.publishing import PublicationService

        source = '[output sample_rate=8000]\nAlice: First?\nBob: Second.'
        before = self.run_plan(parse_script(source))
        settings = Delivery('dry', tempo=.75, pitch=-2, gain=.8, pause_after=.2)
        plan = parse_script(replace_line_delivery(source, 2, settings))
        after = self.run_plan(plan)
        self.assertEqual(self.engine.calls, ['First?', 'Second.'])
        old, new = [json.loads((Path(r['output']).parent / 'timeline.json').read_text(encoding='utf-8'))
                    ['scenes'][0]['events'] for r in (before, after)]
        self.assertNotEqual(old[0]['sha256'], new[0]['sha256'])
        self.assertEqual(old[1]['sha256'], new[1]['sha256'])
        self.assertEqual(new[0]['pause_after_frames'], 1600)
        self.assertEqual(new[1]['start_frame'], new[0]['frames'] + 1600)
        self.assertIn('First?', Path(after['subtitles']).read_text(encoding='utf-8'))
        verified = PublicationService(self.root, private_root=self.root, expected_plan_sha256=digest(plan.to_dict()))
        path, start, end = verified.review_line_playback(after['run_key'], new[0]['event_id'])
        self.assertEqual(path.name, 'master.wav')
        self.assertEqual((start, end), (0, new[0]['frames'] / plan.sample_rate))
        with self.assertRaisesRegex(ValueError, 'current Studio plan differs'):
            verified.review_line_playback(before['run_key'], new[0]['event_id'])

    def test_real_ffmpeg_multiscene_output_stems_subtitles_and_cached_resume(self):
        first = self.run_plan()
        self.assertEqual(len(self.engine.calls), 2)
        info = wav_info(first['output'])
        self.assertEqual((info.frames, info.channels, info.rate), (4000, 2, 8000))
        self.assertEqual(len(first['chapters']), 2)
        self.assertFalse(first['measurements']['clipped'])
        self.assertIn('Alice: One.', Path(first['subtitles']).read_text('utf-8'))
        for stem in first['stems']:
            self.assertEqual(wav_info(stem).frames, info.frames)
        second = self.run_plan()
        self.assertEqual(second['output'], first['output'])
        self.assertEqual(len(self.engine.calls), 2)

    def test_switching_a_line_language_preserves_the_clone_and_other_cached_lines(self):
        from carr_library.audio.models import digest
        from carr_library.audio.publishing import PublicationService

        script = ('[output sample_rate=8000]\n[role Guest voice=local:clone language=en]\n'
                  'Guest: Same text.\nGuest: Same text.')
        with patch.object(self.engine, 'synthesize', wraps=self.engine.synthesize) as speak:
            before = self.run_plan(parse_script(script))
            plan = parse_script(replace_line_language(script, 3, 'ja'))
            after = self.run_plan(plan)
        self.assertEqual([(call.kwargs['voice'], call.kwargs['language']) for call in speak.call_args_list],
                         [('local:clone', 'en'), ('local:clone', 'ja')])
        old, new = [json.loads(Path(run['output']).with_name('timeline.json').read_text(encoding='utf-8'))
                    ['scenes'][0]['events'] for run in (before, after)]
        self.assertEqual(new[0]['language'], 'ja')
        self.assertEqual(old[1], new[1])
        service = PublicationService(self.root, private_root=self.root, expected_plan_sha256=digest(plan.to_dict()))
        path, start, end = service.review_line_playback(after['run_key'], new[0]['event_id'])
        self.assertEqual((path.name, start, end), ('master.wav', 0, new[0]['frames'] / plan.sample_rate))

    def test_mixer_revision_rebuilds_mix_without_regenerating_speech_or_music(self):
        from unittest.mock import patch
        from carr_library.audio import ffmpeg as audio, music
        plan = parse_script('[output sample_rate=8000 stems=false]\n[music mood=calm]\nNarrator: Test.')
        first = self.run_plan(plan)
        original_bytes = Path(first['output']).read_bytes()
        speech_calls = list(self.engine.calls)
        with patch.object(audio, 'MIX_REVISION', audio.MIX_REVISION + 1), patch.object(
                music, 'generate_music', side_effect=AssertionError('A mixer fix must reuse the verified music cue.')):
            second = self.run_plan(plan)
        self.assertNotEqual(first['output'], second['output'])
        self.assertEqual(self.engine.calls, speech_calls)
        self.assertEqual(Path(first['output']).read_bytes(), original_bytes)
        self.assertEqual(first['frames'], second['frames'])

    def test_cancel_then_restart_reuses_sealed_speech(self):
        cancel = [False]
        def progress(message):
            if 'saved an audio step' in message:
                cancel[0] = True
        with self.assertRaises(RenderCancelled):
            self.run_plan(cancelled=lambda: cancel[0], on_status=progress)
        self.assertEqual(len(self.engine.calls), 1)
        journal = json.loads((self.root / 'render-journal.json').read_text('utf-8'))
        self.assertEqual(journal['state'], 'cancelled')
        self.run_plan()
        self.assertEqual(len(self.engine.calls), 2)

    def test_pause_persists_the_completed_chunk_and_accepts_stop(self):
        pause = cancel = False
        journal_path = self.root / 'render-journal.json'

        def progress(message):
            nonlocal pause, cancel
            if 'saved an audio step' in message:
                pause = True
            if 'paused at a safe checkpoint' in message:
                journal = json.loads(journal_path.read_text(encoding='utf-8'))
                self.assertEqual((journal['state'], journal['completed_steps']), ('paused', 1))
                self.assertEqual(self.engine.calls, ['One.'])
                cancel = True

        with self.assertRaises(RenderCancelled):
            self.run_plan(cancelled=lambda: cancel, pause_requested=lambda: pause, on_status=progress)
        self.assertEqual(json.loads(journal_path.read_text(encoding='utf-8'))['state'], 'cancelled')
        self.run_plan()
        self.assertEqual(self.engine.calls, ['One.', 'Two.'])

    def test_only_changed_scene_speech_is_regenerated(self):
        first = self.run_plan()
        original_first = first['files']
        changed = parse_script(self.plan.original_script.replace('Two.', 'Three.'))
        second = self.run_plan(changed)
        self.assertEqual(self.engine.calls, ['One.', 'Two.', 'Three.'])
        a = next(x['sha256'] for x in original_first if x['name'] == 'chapter-000001.wav')
        b = next(x['sha256'] for x in second['files'] if x['name'] == 'chapter-000001.wav')
        self.assertEqual(a, b)

    def test_corrupted_speech_checkpoint_is_regenerated(self):
        first = self.run_plan()
        for item in (self.root / 'cache').glob('*.json'):
            data = json.loads(item.read_text('utf-8'))
            if data.get('provenance', {}).get('kind') == 'speech':
                item.with_suffix('.wav').write_bytes(b'corrupt')
                break
        # Remove only the completion marker to force inspection of the DAG.
        Path(first['manifest']).unlink()
        self.run_plan()
        self.assertEqual(len(self.engine.calls), 3)
        self.assertTrue((self.root / 'cache' / 'quarantine').is_dir())

    def test_incomplete_receipt_rebuilds_missing_chapter_without_new_speech(self):
        first = self.run_plan()
        marker = Path(first['manifest'])
        missing = marker.parent / 'chapter-000002.wav'
        data = json.loads(marker.read_text('utf-8'))
        expected = next(record for record in data['files'] if record['name'] == missing.name)
        missing.unlink()
        data['files'] = [record for record in data['files'] if record['name'] != missing.name]
        marker.write_text(json.dumps(data), encoding='utf-8')
        repaired = self.run_plan()
        self.assertEqual(first['run_key'], repaired['run_key'])
        self.assertEqual(hashlib.sha256(missing.read_bytes()).hexdigest(), expected['sha256'])
        self.assertEqual(len(self.engine.calls), 2)
        self.assertTrue(any((self.root / 'quarantine').iterdir()))

    def test_output_corruption_is_not_returned_as_success(self):
        first = self.run_plan()
        Path(first['output']).write_bytes(b'broken')
        second = self.run_plan()
        self.assertEqual(wav_info(second['output']).frames, 4000)
        self.assertEqual(len(self.engine.calls), 2)

    def test_symlink_project_rejected(self):
        with tempfile.TemporaryDirectory() as other:
            link = self.root / 'alias'
            try:
                link.symlink_to(other, target_is_directory=True)
            except OSError:
                self.skipTest('OS does not permit symlinks')
            with self.assertRaises(ValueError):
                render_project(self.plan, link, engine=self.engine, ffmpeg=FFMPEG)

    def test_changed_sound_asset_invalidates_completed_render(self):
        assets = self.root / 'assets'
        assets.mkdir()
        self.engine.synthesize('Door one', assets / 'door.wav')
        plan = parse_script('[output sample_rate=8000 stems=false]\n[sound door.wav]')
        first = self.run_plan(plan)
        self.engine.synthesize('Door two', assets / 'door.wav')
        second = self.run_plan(plan)
        self.assertNotEqual(first['run_key'], second['run_key'])
        self.assertNotEqual(Path(first['output']).read_bytes(), Path(second['output']).read_bytes())

    def test_late_asset_change_does_not_publish_and_retry_reuses_speech(self):
        assets = self.root / 'assets'
        assets.mkdir()
        asset = assets / 'take.wav'
        ToneEngine().synthesize('Initial take', asset)
        initial = asset.read_bytes()
        plan = parse_script('[output sample_rate=8000 stems=false]\n'
                            '# First\n[take take.wav]\nAlice: Recorded.\n'
                            '# Second\nBob: Cached speech.')
        changed = []
        def progress(message):
            if message.startswith('Chapter 2 is complete') and not changed:
                ToneEngine().synthesize('Altered take', asset)
                changed.append(True)
        with self.assertRaisesRegex(RuntimeError, 'audio input changed'):
            self.run_plan(plan, on_status=progress)
        self.assertTrue(changed)
        self.assertNotEqual(asset.read_bytes(), initial)
        self.assertEqual(self.engine.calls, ['Cached speech.'])
        self.assertEqual(json.loads((self.root / 'render-journal.json').read_text())['state'], 'failed')
        self.assertFalse(list((self.root / 'renders').glob('*/complete.json')))
        self.assertFalse(list(self.root.glob('.work-*')))
        asset.write_bytes(initial)
        result = self.run_plan(plan)
        self.assertEqual(self.engine.calls, ['Cached speech.'])
        self.assertTrue(Path(result['output']).is_file())
        self.assertEqual(asset.read_bytes(), initial)

    def test_late_asset_change_during_replay_preserves_old_completion(self):
        from carr_library.audio import production
        assets = self.root / 'assets'
        assets.mkdir()
        asset = assets / 'door.wav'
        ToneEngine().synthesize('Initial sound', asset)
        initial = asset.read_bytes()
        plan = parse_script('[output sample_rate=8000 stems=false]\n[sound door.wav]')
        first = self.run_plan(plan)
        folder = Path(first['output']).parent
        before = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in folder.iterdir()}
        original = production._verified_output
        def verify_then_change(*args, **kwargs):
            result = original(*args, **kwargs)
            if result is not None:
                ToneEngine().synthesize('Altered sound', asset)
            return result
        with patch.object(production, '_verified_output', side_effect=verify_then_change):
            with self.assertRaisesRegex(RuntimeError, 'audio input changed'):
                self.run_plan(plan)
        self.assertNotEqual(asset.read_bytes(), initial)
        self.assertEqual(before, {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                                 for p in folder.iterdir()})
        self.assertFalse(list((self.root / 'quarantine').glob('*')))
        second = self.run_plan(plan)
        self.assertNotEqual(second['run_key'], first['run_key'])
        self.assertEqual(before, {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                                 for p in folder.iterdir()})

    def test_asset_change_after_output_snapshot_verification_is_rejected(self):
        from carr_library.audio import production
        assets = self.root / 'assets'
        assets.mkdir()
        asset = assets / 'reaction.wav'
        ToneEngine().synthesize('Initial reaction', asset)
        plan = parse_script('[output sample_rate=8000 stems=true]\n'
                            '[clip reaction.wav track=sfx]\nAlice: Cached speech.')
        original = production._verify_output_snapshots
        changed = []
        def verify_then_change(*args, **kwargs):
            result = original(*args, **kwargs)
            if not changed:
                ToneEngine().synthesize('Altered reaction', asset)
                changed.append(True)
            return result
        with patch.object(production, '_verify_output_snapshots', side_effect=verify_then_change):
            with self.assertRaisesRegex(RuntimeError, 'audio input changed'):
                self.run_plan(plan)
        self.assertTrue(changed)
        self.assertFalse(list((self.root / 'renders').glob('*/complete.json')))
        self.assertFalse(list(self.root.glob('.work-*')))
        self.assertEqual(self.engine.calls, ['Cached speech.'])
        result = self.run_plan(plan)
        self.assertTrue(Path(result['output']).is_file())
        self.assertEqual(self.engine.calls, ['Cached speech.'])

    def test_untrusted_completion_output_path_is_not_returned(self):
        result = self.run_plan()
        path = Path(result['manifest'])
        data = json.loads(path.read_text('utf-8'))
        data['output_name'] = '../../outside.wav'
        path.write_text(json.dumps(data), encoding='utf-8')
        repaired = self.run_plan()
        self.assertEqual(Path(repaired['output']).name, 'master.wav')

    def test_unused_default_voice_is_not_resolved(self):
        class Restricted(ToneEngine):
            def cache_identity(self, voice):
                if voice == 'sapi5:default':
                    raise RuntimeError('Not installed')
                return super().cache_identity(voice)
        self.engine = Restricted()
        plan = parse_script('[role Alice voice=fixture:voice]\nAlice: Hello.')
        self.run_plan(plan)

    def test_long_line_uses_bounded_cached_requests_and_complete_subtitle(self):
        content = 'One word. ' * 1800
        plan = parse_script(content)
        result = self.run_plan(plan)
        self.assertGreater(len(self.engine.calls), 1)
        self.assertTrue(all(len(call) <= 7000 for call in self.engine.calls))
        # Identical chunks may share synthesis, so compare the documented split.
        self.assertEqual(''.join(speech_segments(content)), content)
        self.assertIn(content, Path(result['subtitles']).read_text('utf-8'))

    def test_long_managed_voice_line_preserves_subtitle_and_reuses_all_other_language_chunks(self):
        from carr_library.audio.engines import EngineUnavailable
        from tests.audio.voice_profile_fixtures import bound, prepared

        store, _, saved = prepared(self.root)
        installed, _, registry, voice = bound(store, saved)
        installed.max_segment_chars = 400
        self.engine = registry
        content = ' '.join(f'довгий_фрагмент_{i}' for i in range(50))
        script = (f'[output sample_rate=8000 stems=false]\n[role Guest voice="{voice}" language=uk]\n'
                  f'Guest: {content}\n[language en]\nGuest: Initial line.')
        result = self.run_plan(parse_script(script))
        expected = [(part, 'uk') for part in speech_segments(content, 400)] + [('Initial line.', 'en')]
        self.assertGreater(len(expected), 2)
        self.assertEqual([(piece, language) for piece, _, language, _ in installed.calls], expected)
        self.assertIn(content, Path(result['subtitles']).read_text('utf-8'))

        edited = parse_script(script.replace('Initial line.', 'Revised line.'))
        self.run_plan(edited)
        self.run_plan(edited)
        self.assertEqual([(piece, language) for piece, _, language, _ in installed.calls],
                         expected + [('Revised line.', 'en')])
        store.revoke(saved['profile']['id'], expected_revision=saved['revision'], reason='Fixture consent withdrawn.')
        with self.assertRaisesRegex(EngineUnavailable, 'revoked'):
            self.run_plan(edited)

    def test_completed_output_uses_effective_segment_limit_and_retains_short_cached_lines(self):
        content = ' '.join(f'word{index}' for index in range(18))
        script = f'[output sample_rate=8000 stems=false]\nAlice: {content}\nAlice: Unchanged.'
        plan = parse_script(script)
        self.engine.segment_limit = lambda voice: 50
        first = self.run_plan(plan)
        self.engine.segment_limit = lambda voice: 35
        second = self.run_plan(plan)
        self.assertNotEqual(first['run_key'], second['run_key'])
        self.assertEqual(self.engine.calls.count('Unchanged.'), 1)
        self.assertTrue(all(piece in self.engine.calls for piece in speech_segments(content, 35)))
        self.assertIn(content, Path(second['subtitles']).read_text('utf-8'))
        calls = self.engine.calls.copy()
        self.assertEqual(self.run_plan(plan)['run_key'], second['run_key'])
        self.assertEqual(self.engine.calls, calls)

    def test_generated_music_companions_survive_complete_render(self):
        plan = parse_script('[output sample_rate=8000 stems=true]\n[music mood=calm tempo=90 seed=7]\nNarrator: Music fixture.\n[pause 0.3]')
        result = self.run_plan(plan)
        names = {item['name'] for item in result['files']}
        self.assertIn('music-000001.mid', names)
        self.assertIn('music-000001.music.json', names)
        self.assertTrue((self.root / 'music-jobs').is_dir())
        self.assertEqual(self.run_plan(plan)['run_key'], result['run_key'])

    def test_music_cancellation_retains_engine_chunks_for_next_run(self):
        from carr_library.audio import music
        plan = parse_script('[output sample_rate=8000 stems=false]\n[music mood=calm tempo=240]\n[pause 10]')
        stopped = [False]
        def progress(message):
            if message.startswith('Music chunk 1 of '):
                stopped[0] = True
        with self.assertRaises((InterruptedError, RenderCancelled)):
            self.run_plan(plan, cancelled=lambda: stopped[0], on_status=progress)
        states = list((self.root / 'music-jobs').glob('*/cue.music-work/state.json'))
        self.assertEqual(len(states), 1)
        state = json.loads(states[0].read_text('utf-8'))
        self.assertEqual(len(state['chunks']), 1)
        accepted = states[0].parent / 'part-00000000.wav'
        checksum = hashlib.sha256(accepted.read_bytes()).hexdigest()
        with patch.object(music, '_render_procedural_chunk', wraps=music._render_procedural_chunk) as generate:
            result = self.run_plan(plan)
        self.assertEqual(generate.call_count, 2)
        self.assertEqual(hashlib.sha256(accepted.read_bytes()).hexdigest(), checksum)
        self.assertEqual(result['frames'], 80000)


    def test_scene_music_forwards_pure_stop_to_renderer(self):
        from threading import Event
        from carr_library.audio import music
        plan = parse_script('[output sample_rate=8000 stems=false]\n[music mood=calm tempo=120]\n[pause 0.3]')
        stop = Event()
        original = music.generate_music
        calls = []

        def observe(path, **kwargs):
            query = kwargs['content_cancelled']
            self.assertFalse(query())
            stop.set()
            self.assertTrue(query())
            calls.append(path)
            return original(path, **kwargs)

        with patch.object(music, 'generate_music', side_effect=observe):
            with self.assertRaises((InterruptedError, RenderCancelled)):
                self.run_plan(plan, cancelled=lambda: False, content_cancelled=stop.is_set)
        self.assertEqual(len(calls), 1)
        self.assertFalse(calls[0].exists())


if __name__ == '__main__':
    unittest.main()
