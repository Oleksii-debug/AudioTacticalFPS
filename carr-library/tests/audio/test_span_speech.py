"""Selected-span native speech requests, persistence and actual render reuse.

The named-control harness tests handler transactions, not Windows/NVDA access.
The fixture synthesizer has deliberately synthetic sound, not voice quality.
"""
from dataclasses import asdict, replace
import hashlib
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

from carr_library.audio.engines import EngineUnavailable, FliteEngine, Voice, VoiceRegistry
from carr_library.audio.production import plan_narration, render_project
from carr_library.audio.span_voices import SpanVoices, plan_with_span_voices
from carr_library.reader.narration_text import NarrationDraft
from carr_library.ui.audio_studio import AudioStudioDialog, StudioController
from carr_library.ui.span_speech import (choose_speech_settings, require_speech_controls, show_span_speech,
                                         voice_metadata)


class SpeechFixture:
    id = 'fixture'

    def __init__(self):
        self.calls = []

    def voices(self):
        return (Voice('fixture:voice', 'Speech fixture', ('en', 'uk'), self.id,
                      controls=('rate', 'pitch', 'volume')),)

    def cache_identity(self, voice):
        return {'fixture': 'span-speech-v1', 'voice': voice}

    def synthesize(self, text, output, *, voice, language, rate, pitch, volume, cancelled):
        self.calls.append((text, voice, language, rate, pitch, volume))
        frames = 1600 - rate * 60
        frequency = 400 * 2 ** (pitch / 12)
        with wave.open(str(output), 'wb') as stream:
            stream.setparams((1, 2, 8000, frames, 'NONE', 'not compressed'))
            stream.writeframes(b''.join(struct.pack('<h', int(5000 * volume * math.sin(
                i * 2 * math.pi * frequency / 8000))) for i in range(frames)))
        return output


class TextSelection:
    """Python-offset control for the non-native handler transaction test."""
    def __init__(self, value, selection):
        self.value, self.selection = value, selection

    def GetValue(self):
        return self.value

    def GetSelection(self):
        return self.selection

    def GetLastPosition(self):
        return len(self.value)

    def GetRange(self, start, end):
        return self.value[start:end]


def studio_harness(controller, start, end, rows):
    errors, changes, messages = [], [], []
    return SimpleNamespace(controller=controller, parent=SimpleNamespace(ui_language='uk'),
        dialog=None, script=TextSelection(controller.script, (start, end)), voice_rows=rows,
        busy=False, closed=False, close_pending=False, _script_dirty=False, _save_edit_generation=0,
        _capture=lambda: None, _changed=lambda: changes.append(True), _error=errors.append,
        _message=lambda message, **kwargs: messages.append(message),
        errors=errors, changes=changes, messages=messages)


class SpanSpeechTests(unittest.TestCase):
    def setUp(self):
        self.source = 'Start 🌿 голос кінцевий.\r\n\fUnchanged second page.\f'
        self.start = self.source.index('голос')
        self.end = self.start + len('голос')
        self.draft = NarrationDraft(self.source, source_id='source:edition:3')
        self.empty = SpanVoices.empty(self.draft)

    def test_existing_voice_documents_and_role_ids_keep_exact_identity(self):
        record = self.empty.assign(self.draft, self.start, self.end, 'fixture:voice')
        expected = {'kind': 'narration-span-voices', 'version': 1,
                    'source_id': self.draft.source_id, 'source_sha256': self.draft.source_sha256,
                    'reading_sha256': self.empty.reading_sha256,
                    'selections': [{'start': self.start, 'end': self.end, 'source_start': self.start,
                                    'source_end': self.end, 'voice': 'fixture:voice'}]}
        self.assertEqual(record.to_dict(), expected)
        restored = SpanVoices.from_dict(json.loads(json.dumps(expected)), self.draft)
        self.assertEqual(restored, record)
        plan = plan_with_span_voices(self.draft, restored)
        self.assertEqual(plan.roles[1].name,
                         'Span voice ' + hashlib.sha256(b'fixture:voice').hexdigest())
        same = self.empty.assign(self.draft, self.start, self.end, 'sapi5:default')
        self.assertEqual(plan_with_span_voices(self.draft, same), plan_narration(self.source))

    def test_same_voice_distinct_settings_and_explicit_reset(self):
        record = self.empty.assign(self.draft, self.start, self.end, 'sapi5:default',
                                   rate=2, pitch=-3, volume=0.375)
        plan = plan_with_span_voices(self.draft, record)
        selected = next(line for line in plan.scenes[0].events if line.text == 'голос')
        role = next(role for role in plan.roles if role.name == selected.role)
        self.assertEqual((role.voice, role.rate, role.pitch, role.volume),
                         ('sapi5:default', 2, -3, 0.375))
        self.assertEqual(plan.scenes[1:], plan_narration(self.source).scenes[1:])
        self.assertEqual(record.to_dict()['version'], 3)
        self.assertEqual(SpanVoices.from_dict(record.to_dict(), self.draft), record)
        replaced = record.assign(self.draft, self.start, self.end, 'fixture:voice')
        self.assertEqual((replaced.selections[0].rate, replaced.selections[0].pitch,
                          replaced.selections[0].volume), (2, -3, 0.375))
        reset = record.assign(self.draft, self.start, self.end, 'sapi5:default',
                              rate=0, pitch=0, volume=1.0)
        self.assertEqual(reset.to_dict()['version'], 1)
        self.assertEqual(plan_with_span_voices(self.draft, reset), plan_narration(self.source))
        self.assertEqual(self.draft.source_text, self.source)
        self.assertFalse(self.draft.edits)

    def test_settings_validate_before_mutation_and_limit_distinct_roles(self):
        for settings in ({'rate': True}, {'rate': 1.5}, {'rate': 11}, {'pitch': -11},
                         {'volume': float('nan')}, {'volume': True}, {'volume': -0.1}):
            with self.subTest(settings=settings), self.assertRaises(ValueError):
                self.empty.assign(self.draft, self.start, self.end, 'fixture:voice', **settings)
        draft = NarrationDraft('word ' * 64, source_id='many-settings')
        record = SpanVoices.empty(draft)
        for index in range(63):
            record = record.assign(draft, index * 5, index * 5 + 4, 'fixture:voice',
                                   volume=(index + 1) / 100)
        with self.assertRaisesRegex(ValueError, 'Too many distinct'):
            record.assign(draft, 315, 319, 'fixture:voice', volume=0.64)
        self.assertEqual(len(plan_with_span_voices(draft, record).roles), 64)

    def test_v2_language_identity_survives_speech_edit_and_reset(self):
        record = self.empty.assign(self.draft, self.start, self.end, 'fixture:voice', language='uk')
        saved = record.to_dict()
        original = plan_with_span_voices(self.draft, record)
        self.assertEqual(saved['version'], 2)
        self.assertEqual(set(saved['selections'][0]),
                         {'start', 'end', 'source_start', 'source_end', 'voice', 'language'})
        self.assertEqual(original.roles[1].name,
                         'Span voice ' + hashlib.sha256(b'fixture:voice\0uk').hexdigest())
        changed = record.assign(self.draft, self.start, self.end, 'fixture:voice',
                                language='uk', rate=2, pitch=-1, volume=0.5)
        serialized = changed.to_dict()
        self.assertEqual((serialized['version'], serialized['selections'][0]['language']), (3, 'uk'))
        self.assertEqual(SpanVoices.from_dict(serialized, self.draft), changed)
        reset = changed.assign(self.draft, self.start, self.end, 'fixture:voice',
                               language='uk', rate=0, pitch=0, volume=1)
        self.assertEqual(reset.to_dict(), saved)
        self.assertEqual(plan_with_span_voices(self.draft, reset), original)

    def test_studio_handler_apply_cancel_reopen_and_stale_review(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            private = root / 'private'
            private.mkdir()
            controller = StudioController(private_root=private)
            controller.new(self.source, source_id=self.draft.source_id)
            controller.configure(voice='fixture:voice')
            controller.assign_span_voice(self.start, self.end, 'fixture:voice', language='uk')
            rows = [asdict(SpeechFixture().voices()[0])]
            studio = studio_harness(controller, self.start, self.end, rows)
            before = controller.to_dict()
            with patch('carr_library.ui.span_speech.choose_speech_settings', return_value=None):
                show_span_speech(studio)
            self.assertEqual(controller.to_dict(), before)
            self.assertFalse(studio.changes)

            def choose(view, selection, metadata, selected_text):
                self.assertEqual(selected_text, 'голос')
                self.assertEqual(metadata['controls'], ('rate', 'pitch', 'volume'))
                self.assertEqual(selection.voice, 'fixture:voice')
                self.assertEqual(selection.language, 'uk')
                return {'rate': 3, 'pitch': -2, 'volume': 0.45}

            with patch('carr_library.ui.span_speech.choose_speech_settings', side_effect=choose):
                show_span_speech(studio)
            self.assertFalse(studio.errors)
            self.assertEqual(len(studio.changes), 1)
            self.assertIn('Параметри мовлення', studio.messages[-1])
            path = controller.save(root / 'studio.json')
            saved = path.read_bytes()
            reopened = StudioController(private_root=private)
            reopened.open(path)
            self.assertEqual(reopened.plan(), controller.plan())
            self.assertEqual(reopened.span_voices, controller.span_voices)
            self.assertEqual(reopened.span_voices.selections[0].language, 'uk')
            self.assertEqual(reopened.draft.source_text, self.source)
            self.assertFalse(reopened.dirty)
            before = controller.to_dict()

            def stale(*args):
                studio._save_edit_generation += 1
                return {'rate': -1, 'pitch': 0, 'volume': 1.0}

            with patch('carr_library.ui.span_speech.choose_speech_settings', side_effect=stale):
                show_span_speech(studio)
            self.assertEqual(controller.to_dict(), before)
            self.assertEqual(path.read_bytes(), saved)
            self.assertIn('changed', str(studio.errors[-1]))

    def test_real_adapter_rejects_unsupported_request_and_ui_keeps_saved_settings(self):
        selected = self.empty.assign(self.draft, self.start, self.end, 'flite:slt', pitch=2).selections[0]
        with self.assertRaisesRegex(ValueError, 'does not support.*Speech pitch'):
            require_speech_controls(selected, ('volume',))
        ffmpeg = Path(os.environ.get('CARR_FFMPEG') or shutil.which('ffmpeg') or '/missing-ffmpeg')
        with TemporaryDirectory() as folder:
            output = Path(folder) / 'unsupported.wav'
            with self.assertRaisesRegex(EngineUnavailable, 'no native rate or pitch'):
                FliteEngine(ffmpeg).synthesize('A real speech request.', output, voice='flite:slt', pitch=2)
            self.assertFalse(output.exists())
            private = Path(folder) / 'private'
            private.mkdir()
            controller = StudioController(private_root=private)
            controller.new(self.source)
            controller.configure(voice='flite:slt')
            rows = [{'id': 'flite:slt', 'name': 'Flite', 'engine': 'flite', 'controls': ('volume',)}]
            studio = studio_harness(controller, self.start, self.end, rows)
            before = controller.to_dict()
            with patch('carr_library.ui.span_speech.choose_speech_settings',
                       return_value={'rate': 0, 'pitch': 2, 'volume': 1.0}):
                show_span_speech(studio)
            self.assertEqual(controller.to_dict(), before)
            self.assertFalse(studio.changes)
            self.assertIn('не підтримує', str(studio.errors[-1]))

    def test_default_apply_on_unassigned_range_keeps_render_and_editable_draft(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            private = root / 'private'
            private.mkdir()
            controller = StudioController(private_root=private)
            controller.new(self.source, source_id=self.draft.source_id)
            controller.configure(voice='fixture:voice')
            path = controller.save(root / 'studio.json')
            saved, before = path.read_bytes(), controller.to_dict()
            result = controller.result = {'output': 'earlier completed master'}
            studio = studio_harness(controller, self.start, self.end, [asdict(SpeechFixture().voices()[0])])
            with patch('carr_library.ui.span_speech.choose_speech_settings',
                       return_value={'rate': 0, 'pitch': 0, 'volume': 1.0}):
                show_span_speech(studio)
            self.assertFalse(studio.errors)
            self.assertFalse(studio.changes)
            self.assertIn('Окремий голос не призначено', studio.messages[-1])
            self.assertIsNone(controller.span_voices)
            self.assertIs(controller.result, result)
            self.assertFalse(controller.dirty)
            self.assertEqual(controller.to_dict(), before)
            self.assertEqual(path.read_bytes(), saved)
            self.assertTrue(controller.edit_script(self.source + ' New reading text.'))

    def test_moving_selection_during_either_voice_review_refuses_old_range(self):
        for moved_at in (1, 2):
            with self.subTest(moved_at=moved_at), TemporaryDirectory() as folder:
                root = Path(folder)
                private = root / 'private'
                private.mkdir()
                controller = StudioController(private_root=private)
                controller.new(self.source, source_id=self.draft.source_id)
                controller.configure(voice='fixture:voice')
                controller.assign_span_voice(self.start, self.end, 'fixture:voice', language='uk', rate=2)
                path = controller.save(root / 'studio.json')
                saved, before = path.read_bytes(), controller.to_dict()
                result = controller.result = {'output': 'earlier completed master'}
                studio = studio_harness(controller, self.start, self.end, [asdict(SpeechFixture().voices()[0])])
                calls = []

                def choose(*args):
                    calls.append(True)
                    if len(calls) == moved_at:
                        studio.script.selection = (0, 5)
                    return 0

                with patch('carr_library.ui.research_actions.NativeDialogs.choose', side_effect=choose):
                    AudioStudioDialog.choose_span_voice(studio)
                self.assertEqual(len(calls), moved_at)
                self.assertIn('changed', str(studio.errors[-1]))
                self.assertFalse(studio.changes)
                self.assertIs(controller.result, result)
                self.assertFalse(controller.dirty)
                self.assertEqual(controller.to_dict(), before)
                self.assertEqual(path.read_bytes(), saved)

    def test_sapi_default_capabilities_are_bound_to_its_installed_adapter(self):
        rows = [asdict(Voice('sapi5:token', 'Installed voice', ('en',), 'sapi5')),
                asdict(Voice('other:voice', 'Other voice', ('en',), 'other', controls=('pitch',)))]
        self.assertEqual(set(voice_metadata('sapi5:default', rows)['controls']), {'rate', 'volume'})
        with self.assertRaisesRegex(ValueError, 'unavailable'):
            voice_metadata('sapi5-32:default', rows)

    def test_missing_saved_voice_can_be_reset_before_choosing_replacement(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            private = root / 'private'
            private.mkdir()
            controller = StudioController(private_root=private)
            controller.new(self.source)
            controller.assign_span_voice(self.start, self.end, 'gone:voice',
                                         language='uk', rate=2, volume=0.5)
            original = controller.span_voices
            rows = [{'id': 'limited:uk', 'name': 'Available voice', 'engine': 'limited',
                     'languages': ('uk',), 'controls': ('volume',)}]
            studio = studio_harness(controller, self.start, self.end, rows)
            with patch('carr_library.ui.research_actions.NativeDialogs.choose', side_effect=(0, 1)):
                AudioStudioDialog.choose_span_voice(studio)
            self.assertEqual(controller.span_voices, original)
            self.assertIn('не підтримує', str(studio.errors[-1]))
            studio.errors.clear()

            def reset(view, selection, metadata, selected_text):
                self.assertEqual(selection.voice, 'gone:voice')
                self.assertFalse(metadata['available'])
                self.assertEqual(metadata['controls'], ())
                self.assertIn('unavailable', metadata['reason'])
                return {'rate': 0, 'pitch': 0, 'volume': 1.0}

            with patch('carr_library.ui.span_speech.choose_speech_settings', side_effect=reset):
                show_span_speech(studio)
            self.assertFalse(studio.errors)
            reset_span = controller.span_voices.selections[0]
            self.assertEqual((reset_span.voice, reset_span.language, reset_span.rate, reset_span.volume),
                             ('gone:voice', 'uk', 0, 1.0))
            with patch('carr_library.ui.research_actions.NativeDialogs.choose', side_effect=(0, 1)):
                AudioStudioDialog.choose_span_voice(studio)
            self.assertFalse(studio.errors)
            replaced = controller.span_voices.selections[0]
            self.assertEqual((replaced.voice, replaced.language, replaced.start, replaced.end),
                             ('limited:uk', 'uk', self.start, self.end))
            self.assertEqual(controller.draft.source_text, self.source)

    def test_explicit_dialog_reset_reaches_exact_default_after_rounded_display(self):
        # Exercise the real dialog callbacks with inert named controls. This
        # proves Reset/Apply semantics, not Windows controls or NVDA speech.
        selection = self.empty.assign(self.draft, self.start, self.end, 'fixture:voice',
                                      volume=0.9999999999999999).selections[0]
        for reset_requested in (False, True):
            named = {}

            class Control:
                def __init__(self, parent=None, identity=None, label='', *, value=None, initial=0, **kwargs):
                    self.value = initial if value is None else value
                    self.handlers = {}
                    self.enabled = True

                def SetName(self, name):
                    named[name] = self

                def GetValue(self):
                    return self.value

                def SetValue(self, value):
                    self.value = value

                def Enable(self, value):
                    self.enabled = value

                def Bind(self, event, callback):
                    self.handlers[event] = callback

                def SetFocus(self):
                    pass

                def SetDefault(self):
                    pass

            class Dialog(Control):
                def SetSizer(self, layout):
                    pass

                def SetAffirmativeId(self, value):
                    pass

                def SetEscapeId(self, value):
                    pass

                def EndModal(self, value):
                    self.result = value

                def ShowModal(self):
                    self_outer.assertEqual(named['Speech volume from 0 to 100 percent'].GetValue(), '100')
                    self_outer.assertFalse(named['Speech pitch from -10 to 10'].enabled)
                    if reset_requested:
                        named['Reset speech settings'].handlers[1](None)
                    named['Apply speech settings'].handlers[1](None)
                    return self.result

                def Destroy(self):
                    pass

            self_outer = self
            fake_wx = SimpleNamespace(Dialog=Dialog, TextCtrl=Control, StaticText=Control,
                SpinCtrl=Control, Button=Control, BoxSizer=lambda *args: SimpleNamespace(Add=lambda *a: None),
                DEFAULT_DIALOG_STYLE=1, RESIZE_BORDER=1, VERTICAL=1, HORIZONTAL=1,
                TE_READONLY=1, TE_MULTILINE=1, EXPAND=1, ALL=1, LEFT=1, RIGHT=1, TOP=1,
                BOTTOM=1, ALIGN_RIGHT=1, EVT_BUTTON=1, ID_OK=2, ID_CANCEL=3)
            studio = SimpleNamespace(dialog=None, parent=SimpleNamespace(ui_language='en'))
            with self.subTest(reset=reset_requested), patch.dict('sys.modules', {'wx': fake_wx}):
                result = choose_speech_settings(studio, selection,
                    {'name': 'Fixture', 'controls': ('volume',)}, 'голос')
                self.assertEqual(result['volume'], 1.0 if reset_requested else selection.volume)
                record = self.empty.assign(self.draft, self.start, self.end, 'fixture:voice', **result)
                self.assertEqual(record.to_dict()['version'], 1 if reset_requested else 3)


    def _assert_speech_modal_settlement(self, scenario):
        """Real saved Studio project, deterministic native event/failure seam."""
        with TemporaryDirectory() as folder:
            root = Path(folder)
            private = root / 'private'
            private.mkdir()
            controller = StudioController(private_root=private)
            controller.new(self.source, source_id=self.draft.source_id)
            controller.configure(voice='fixture:voice')
            controller.assign_span_voice(self.start, self.end, 'fixture:voice', language='uk', rate=1)
            path = controller.save(root / 'studio.json')
            before, saved = controller.to_dict(), path.read_bytes()
            studio = studio_harness(controller, self.start, self.end, [asdict(SpeechFixture().voices()[0])])
            studio.parent.ui_language = 'en'
            named, closes, dispatch_errors, destroyed = {}, [], [], []
            primary = RuntimeError('modal dispatch fault')
            secondary = OSError('destroy fault')

            class Control:
                def __init__(self, parent=None, identity=None, label='', *, value=None, initial=0, **kwargs):
                    self.value = initial if value is None else value
                    self.handlers = {}

                def SetName(self, name):
                    named[name] = self

                def GetValue(self):
                    return self.value

                def SetValue(self, value):
                    self.value = value

                def Enable(self, value):
                    pass

                def Bind(self, event, callback):
                    self.handlers[event] = callback

                def SetFocus(self):
                    pass

                def SetDefault(self):
                    pass

            def apply():
                named['Apply speech settings'].handlers[1](None)

            def set_rate(value):
                named['Speech rate from -10 to 10'].SetValue(value)

            class Dialog(Control):
                def SetSizer(self, layout):
                    pass

                def SetAffirmativeId(self, value):
                    pass

                def SetEscapeId(self, value):
                    pass

                def EndModal(self, value):
                    closes.append(value)
                    if scenario in ('failed_then_ok', 'failed_then_retry') and len(closes) == 1:
                        raise primary
                    if scenario == 'nested' and len(closes) == 1:
                        set_rate(8)
                        apply()
                    self.code = value

                def ShowModal(self):
                    if scenario == 'primary_cleanup':
                        raise primary
                    set_rate(3)
                    if scenario in ('failed_then_ok', 'failed_then_retry'):
                        try:
                            apply()
                        except RuntimeError as exc:
                            dispatch_errors.append(exc)
                        if scenario == 'failed_then_retry':
                            set_rate(-2)
                            apply()
                        # A native affirmative return is not proof of our failed callback.
                        return 2
                    apply()
                    return 3 if scenario == 'cancel' else self.code

                def Destroy(self):
                    destroyed.append(True)
                    if scenario in ('primary_cleanup', 'cleanup_only'):
                        raise secondary

            fake_wx = SimpleNamespace(Dialog=Dialog, TextCtrl=Control, StaticText=Control,
                SpinCtrl=Control, Button=Control, BoxSizer=lambda *args: SimpleNamespace(Add=lambda *a: None),
                DEFAULT_DIALOG_STYLE=1, RESIZE_BORDER=1, VERTICAL=1, HORIZONTAL=1,
                TE_READONLY=1, TE_MULTILINE=1, EXPAND=1, ALL=1, LEFT=1, RIGHT=1, TOP=1,
                BOTTOM=1, ALIGN_RIGHT=1, EVT_BUTTON=1, ID_OK=2, ID_CANCEL=3)
            with patch.dict('sys.modules', {'wx': fake_wx}):
                show_span_speech(studio)
            self.assertEqual(destroyed, [True])
            self.assertEqual(path.read_bytes(), saved)
            if scenario in ('failed_then_ok', 'failed_then_retry'):
                self.assertEqual(dispatch_errors, [primary])
            if scenario == 'nested':
                self.assertEqual(closes, [2])
            if scenario in ('failed_then_retry', 'nested', 'normal'):
                expected = -2 if scenario == 'failed_then_retry' else 3
                self.assertFalse(studio.errors)
                self.assertEqual(studio.changes, [True])
                self.assertEqual(controller.span_voices.selections[0].rate, expected)
                self.assertEqual(controller.span_voices.selections[0].language, 'uk')
                self.assertEqual(controller.draft.source_text, self.source)
                controller.save()
                reopened = StudioController(private_root=private)
                reopened.open(path)
                self.assertEqual(reopened.span_voices, controller.span_voices)
                self.assertEqual(reopened.draft.source_text, self.source)
            else:
                self.assertFalse(studio.changes)
                self.assertEqual(controller.to_dict(), before)
                self.assertFalse(controller.dirty)
                expected_error = primary if scenario == 'primary_cleanup' else (
                    secondary if scenario == 'cleanup_only' else None)
                if expected_error is None:
                    self.assertFalse(studio.errors)
                else:
                    self.assertEqual(len(studio.errors), 1)
                    self.assertIs(studio.errors[0], expected_error)

    def test_speech_modal_failed_dismissal_cannot_publish(self):
        self._assert_speech_modal_settlement('failed_then_ok')

    def test_speech_modal_explicit_retry_applies_fresh_settings(self):
        self._assert_speech_modal_settlement('failed_then_retry')

    def test_speech_modal_nested_apply_cannot_replace_review(self):
        self._assert_speech_modal_settlement('nested')

    def test_speech_modal_primary_error_survives_cleanup(self):
        self._assert_speech_modal_settlement('primary_cleanup')

    def test_speech_modal_cleanup_only_failure_prevents_apply(self):
        self._assert_speech_modal_settlement('cleanup_only')

    def test_speech_modal_cancel_never_changes_saved_project(self):
        self._assert_speech_modal_settlement('cancel')

    def test_speech_modal_normal_apply_reopens_exact_settings(self):
        self._assert_speech_modal_settlement('normal')

    def test_ordinary_studio_to_registry_to_renderer_reuses_unchanged_audio(self):
        ffmpeg = Path(os.environ.get('CARR_FFMPEG') or shutil.which('ffmpeg') or '/missing-ffmpeg')
        self.assertTrue(ffmpeg.is_file(), 'Actual FFmpeg is required for this gate.')
        fixture = SpeechFixture()
        registry = VoiceRegistry((fixture,))
        with TemporaryDirectory() as folder:
            root = Path(folder)
            private = root / 'private'
            private.mkdir()
            studio = StudioController(private_root=private, registry=registry,
                                      renderer=render_project, ffmpeg=ffmpeg)
            studio.new(self.source, source_id=self.draft.source_id)
            (root / 'audio').mkdir()
            studio.configure(voice='fixture:voice', output_dir=root / 'audio')
            studio.assign_span_voice(self.start, self.end, 'fixture:voice', language='uk', rate=1)
            path = studio.save(root / 'studio.json')
            original = studio.render()
            original_bytes = Path(original['output']).read_bytes()
            before = len(fixture.calls)
            studio.assign_span_voice(self.start, self.end, 'fixture:voice', language='uk',
                                     rate=3, pitch=-2, volume=0.45)
            studio.save()
            restored = StudioController(private_root=private, registry=registry,
                                        renderer=render_project, ffmpeg=ffmpeg)
            restored.open(path)
            rendered = restored.render()
            self.assertEqual(fixture.calls[before:], [('голос', 'fixture:voice', 'uk', 3, -2, 0.45)])
            self.assertNotEqual(rendered['run_key'], original['run_key'])
            self.assertNotEqual(Path(rendered['output']).read_bytes(), original_bytes)
            self.assertEqual(Path(original['output']).read_bytes(), original_bytes)
            before = len(fixture.calls)
            self.assertEqual(restored.render()['output'], rendered['output'])
            self.assertEqual(len(fixture.calls), before)
            restored.assign_span_voice(self.start, self.end, 'fixture:voice', language='uk',
                                       rate=1, pitch=0, volume=1)
            self.assertEqual(restored.render()['output'], original['output'])
            self.assertEqual(len(fixture.calls), before)

    def test_backup_restores_saved_and_recovery_speech_settings(self):
        from carr_library.audio.backup import backup_project, restore_project

        with TemporaryDirectory() as folder:
            root = Path(folder)
            private = root / 'private'
            private.mkdir()
            studio = StudioController(private_root=private)
            studio.new(self.source, source_id=self.draft.source_id)
            studio.assign_span_voice(self.start, self.end, 'fixture:voice', rate=2, pitch=-1, volume=0.5)
            path = studio.save(root / 'studio.json')
            saved = studio.plan()
            studio.assign_span_voice(self.start, self.end, 'fixture:voice', rate=-2, volume=0.75)
            recovery = studio.plan()
            studio.save_recovery()
            archive = root / 'backup.zip'
            backup_project(path, archive)
            result = restore_project(archive, root / 'restored')
            restored = StudioController(private_root=private)
            restored.open(Path(result['project_file']))
            self.assertEqual(restored.plan(), saved)
            restored.recover()
            self.assertEqual(restored.plan(), recovery)
            self.assertEqual(restored.draft.source_text, self.source)


if __name__ == '__main__':
    unittest.main()
