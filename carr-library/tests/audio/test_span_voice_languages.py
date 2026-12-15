"""Independent selected-language persistence and actual render routing.

Speech is an authored PCM fixture. FFmpeg, saved projects and backup/restore are
real; chooser tests use a declared headless dialog seam, not native/NVDA proof.
"""
from copy import deepcopy
from dataclasses import replace
import json
import math
import os
from pathlib import Path
import shutil
import struct
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import wave

from carr_library.audio.backup import backup_project, restore_project
from carr_library.audio.production import plan_narration, render_project
from carr_library.audio.span_voices import SpanVoices, plan_with_span_voices
from carr_library.reader.narration_text import NarrationDraft
from carr_library.ui.audio_studio import AudioStudioDialog, StudioController


class LanguageTone:
    def __init__(self):
        self.calls = []

    def cache_identity(self, voice):
        return {'fixture': 'span-language-pcm-v1', 'voice': voice}

    def synthesize(self, text, output, **settings):
        self.calls.append((text, settings['voice'], settings['language']))
        frequency = 300 + sum(map(ord, settings['language'])) % 500
        frames = b''.join(struct.pack('<h', int(5000 * math.sin(
            i * 2 * math.pi * frequency / 8000))) for i in range(1600))
        with wave.open(str(output), 'wb') as stream:
            stream.setparams((1, 2, 8000, 1600, 'NONE', 'not compressed'))
            stream.writeframes(frames)
        return output


class SpanLanguageTests(unittest.TestCase):
    def setUp(self):
        self.text = 'Original English.\fУкраїнський голос.\fUnchanged ending.'
        self.draft = NarrationDraft(self.text, source_id='edition:one/revision:two')
        self.start = self.text.index('Український')
        self.end = self.text.index('\f', self.start)
        self.empty = SpanVoices.empty(self.draft)

    def assign(self, voice='local:alternate', language='uk-UA'):
        return self.empty.assign(self.draft, self.start, self.end, voice, language=language)

    def selected_role(self, plan):
        event = plan.scenes[1].events[0]
        return next(role for role in plan.roles if role.name == event.role)

    def test_selected_language_is_separate_from_project_default(self):
        record = self.assign()
        plan = plan_with_span_voices(self.draft, record, voice='local:default', language='en')
        self.assertEqual((self.selected_role(plan).voice, self.selected_role(plan).language),
                         ('local:alternate', 'uk-UA'))
        self.assertEqual((plan.roles[0].voice, plan.roles[0].language), ('local:default', 'en'))
        self.assertEqual(plan.original_script, self.text)
        self.assertFalse(self.draft.edits)
        changed_default = plan_with_span_voices(self.draft, record, language='sk')
        self.assertEqual(self.selected_role(changed_default).language, 'uk-UA')
        self.assertEqual(changed_default.roles[0].language, 'sk')

    def test_one_voice_can_have_two_distinct_selected_languages(self):
        first_end = self.start + len('Український')
        record = self.empty.assign(self.draft, self.start, first_end, 'local:default', language='uk')
        record = record.assign(self.draft, first_end + 1, self.end, 'local:default', language='sk')
        plan = plan_with_span_voices(self.draft, record, voice='local:default', language='en')
        roles = {role.name: role for role in plan.roles}
        self.assertEqual([(event.text, roles[event.role].language) for event in plan.scenes[1].events],
                         [('Український', 'uk'), (' ', 'en'), ('голос.', 'sk')])

    def test_legacy_record_and_unchanged_plan_keep_their_exact_shape(self):
        record = self.empty.assign(self.draft, self.start, self.end, 'local:alternate')
        before = record.to_dict()
        self.assertEqual(before['version'], 1)
        self.assertNotIn('language', before['selections'][0])
        reopened = SpanVoices.from_dict(deepcopy(before), self.draft)
        self.assertEqual(reopened.to_dict(), before)
        self.assertEqual(self.selected_role(plan_with_span_voices(self.draft, reopened, language='sk')).language, 'sk')
        fixed_same = self.assign(language='en')
        self.assertEqual(plan_with_span_voices(self.draft, fixed_same), plan_with_span_voices(self.draft, record))
        same_default = self.assign(voice='sapi5:default', language='en')
        self.assertEqual(plan_with_span_voices(self.draft, same_default), plan_narration(self.text))

    def test_mixed_version_two_record_preserves_inherited_and_fixed_languages(self):
        record = self.assign()
        record = record.assign(self.draft, 0, len('Original'), 'local:other')
        serialized = record.to_dict()
        self.assertEqual(serialized['version'], 2)
        self.assertIsNone(serialized['selections'][0]['language'])
        self.assertEqual(serialized['selections'][1]['language'], 'uk-UA')
        self.assertEqual(SpanVoices.from_dict(json.loads(json.dumps(serialized)), self.draft), record)
        removed = record.assign(self.draft, self.start, self.end, None)
        self.assertEqual(removed.to_dict()['version'], 1)

    def test_malformed_languages_and_ambiguous_record_versions_fail_closed(self):
        for language in ('', ' ', ' uk', 'uk ', 'uk\n', 'Українська', 'u', 'en/uk', '\ud800', True, 2,
                         'en-' + 'US-' * 30 + 'US'):
            with self.subTest(language=repr(language)), self.assertRaises(ValueError):
                self.assign(language=language)
        record = self.assign().to_dict()
        malformed = []
        missing = deepcopy(record)
        del missing['selections'][0]['language']
        malformed.append(missing)
        old_with_new_field = deepcopy(record)
        old_with_new_field['version'] = 1
        malformed.append(old_with_new_field)
        for version in (True, 3, 2.0):
            value = deepcopy(record)
            value['version'] = version
            malformed.append(value)
        for value in malformed:
            with self.subTest(value=value), self.assertRaises(ValueError):
                SpanVoices.from_dict(value, self.draft)
        with self.assertRaises(ValueError):
            self.assign(voice=None)

    def test_language_variants_obey_existing_role_bound(self):
        draft = NarrationDraft('word ' * 65)
        record = SpanVoices.empty(draft)
        for index in range(63):
            record = record.assign(draft, index * 5, index * 5 + 4,
                                   'local:one', language=f'en-X{index:03d}')
        plan = plan_with_span_voices(draft, record)
        self.assertEqual(len(plan.roles), 64)
        with self.assertRaises(ValueError):
            record.assign(draft, 315, 319, 'local:one', language='en-X063')

    def test_saved_and_recovery_languages_restore_without_mutating_sources(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            private = root / 'private'
            private.mkdir()
            studio = StudioController(private_root=private)
            studio.new(self.text, source_id=self.draft.source_id)
            studio.assign_span_voice(self.start, self.end, 'local:alternate', language='uk')
            saved = studio.save(root / 'saved.json')
            saved_plan = studio.plan()
            studio.assign_span_voice(self.start, self.end, 'local:alternate', language='uk-UA')
            recovery = studio.save_recovery()
            recovery_plan = studio.plan()
            originals = saved.read_bytes(), recovery.read_bytes()
            snapshot = root / 'backup.zip'
            backup_project(saved, snapshot)
            restored = restore_project(snapshot, root / 'restored')
            reopened = StudioController(private_root=private)
            reopened.open(Path(restored['project_file']))
            self.assertEqual(reopened.plan(), saved_plan)
            reopened.recover()
            self.assertEqual(reopened.plan(), recovery_plan)
            self.assertEqual(reopened.draft.source_text, self.text)
            self.assertFalse(reopened.draft.edits)
            self.assertEqual((saved.read_bytes(), recovery.read_bytes()), originals)
            self.assertEqual((reopened.voice, reopened.language), ('sapi5:default', 'en'))

    def test_actual_ffmpeg_only_resynthesizes_the_changed_language(self):
        ffmpeg = Path(os.environ.get('CARR_FFMPEG') or shutil.which('ffmpeg') or '/missing-ffmpeg')
        self.assertTrue(ffmpeg.is_file(), 'Actual FFmpeg is required for this gate.')
        engine = LanguageTone()
        first_plan = replace(plan_with_span_voices(self.draft, self.assign()), sample_rate=8000)
        revised = replace(plan_with_span_voices(self.draft, self.assign(language='uk')), sample_rate=8000)
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            first = render_project(first_plan, root, engine=engine, ffmpeg=ffmpeg)
            self.assertEqual(engine.calls, [('Original English.', 'sapi5:default', 'en'),
                ('Український голос.', 'local:alternate', 'uk-UA'), ('Unchanged ending.', 'sapi5:default', 'en')])
            original_bytes = Path(first['output']).read_bytes()
            before = len(engine.calls)
            second = render_project(revised, root, engine=engine, ffmpeg=ffmpeg)
            self.assertEqual(engine.calls[before:], [('Український голос.', 'local:alternate', 'uk')])
            self.assertEqual(Path(first['output']).read_bytes(), original_bytes)
            self.assertNotEqual(second['run_key'], first['run_key'])
            self.assertNotEqual(Path(second['output']).read_bytes(), original_bytes)
            count = len(engine.calls)
            again = render_project(revised, root, engine=engine, ffmpeg=ffmpeg)
            self.assertEqual(again['output'], second['output'])
            self.assertEqual(len(engine.calls), count)


class SpanLanguageChoiceTests(unittest.TestCase):
    def setUp(self):
        self.temporary = TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        root = Path(self.temporary.name)
        self.controller = StudioController(private_root=root / 'private')
        self.controller.new('English then українською.', source_id='unchanged-source')
        self.start, self.end = len('English then '), len('English then українською')
        self.messages, self.errors, self.choices = [], [], []
        self.view = SimpleNamespace(controller=self.controller, script=object(), dialog=object(),
            parent=SimpleNamespace(ui_language='uk'), _save_edit_generation=0, _script_dirty=False,
            closed=False, close_pending=False, busy=False,
            voice_rows=[dict(id='local:uk', name='Local Ukrainian', languages=('uk', 'uk-UA'))],
            _capture=lambda: None, _changed=lambda: self.messages.append('changed'),
            _message=lambda value, **kw: self.messages.append(value), _error=lambda error: self.errors.append(error))
        self.addCleanup(patch.stopall)
        patch('carr_library.ui.live_reading.selected_source_offsets', return_value=(self.start, self.end)).start()

    def choose(self, answers, after=None):
        answers = iter(answers)
        def fake_choice(dialogs, parent, title, caption, rows):
            self.choices.append((title, caption, tuple(rows)))
            if after is not None:
                after(len(self.choices))
            return next(answers)
        with patch('carr_library.ui.research_actions.NativeDialogs.choose', new=fake_choice):
            AudioStudioDialog.choose_span_voice(self.view)

    def test_explicit_native_choice_contract_retains_default_and_exact_source(self):
        original = self.controller.draft.to_dict()
        self.choose([0, 2])
        self.assertFalse(self.errors)
        self.assertEqual(len(self.choices), 2)
        self.assertEqual(self.choices[1][0], 'Мова виділеного тексту')
        self.assertEqual(self.choices[1][2], ('Мова проєкту (en)', 'uk', 'uk-UA'))
        self.assertEqual(self.controller.span_voices.selections[0].language, 'uk-UA')
        self.assertEqual((self.controller.voice, self.controller.language), ('sapi5:default', 'en'))
        self.assertEqual(self.controller.draft.to_dict(), original)

    def test_cancelling_either_review_does_not_assign_any_voice(self):
        before = self.controller.to_dict()
        for answers in ([None], [0, None]):
            with self.subTest(answers=answers):
                self.choose(answers)
                self.assertEqual(self.controller.to_dict(), before)
                self.assertFalse(self.errors)
                self.assertFalse(self.messages)

    def test_project_language_is_an_explicit_inherited_choice(self):
        self.choose([0, 0])
        self.assertFalse(self.errors)
        self.assertIsNone(self.controller.span_voices.selections[0].language)
        self.assertEqual(self.controller.span_voices.to_dict()['version'], 1)

    def test_changed_default_during_second_review_withdraws_assignment(self):
        def changed(stage):
            if stage == 2:
                self.controller.configure(language='sk')
        self.choose([0, 1], after=changed)
        self.assertEqual(len(self.errors), 1)
        self.assertIsNone(self.controller.span_voices)
        self.assertFalse(self.messages)
        self.assertEqual(self.controller.language, 'sk')

    def test_changed_inventory_after_first_review_withdraws_language_review(self):
        def changed(stage):
            self.view.voice_rows[0]['languages'] = ('en',)
        self.choose([0], after=changed)
        self.assertEqual(len(self.choices), 1)
        self.assertEqual(len(self.errors), 1)
        self.assertIsNone(self.controller.span_voices)

    def test_management_list_exposes_fixed_and_inherited_language(self):
        self.controller.assign_span_voice(self.start, self.end, 'local:uk', language='uk-UA')
        def inspect(dialogs, parent, title, caption, rows):
            self.assertIn('uk-UA', rows[1])
            return None
        with patch('carr_library.ui.research_actions.NativeDialogs.choose', new=inspect):
            AudioStudioDialog.manage_span_voices(self.view)
        self.assertFalse(self.errors)


if __name__ == '__main__':
    unittest.main()
