"""Selected-span voice source integrity and actual FFmpeg cache reuse."""
import json
import math
import os
from pathlib import Path
import shutil
import struct
from dataclasses import replace
from tempfile import TemporaryDirectory
import unittest
import wave

from carr_library.audio.models import ProductionPlan
from carr_library.audio.production import plan_narration, render_project
from carr_library.audio.span_voices import SpanVoices, plan_with_span_voices
from carr_library.reader.narration_text import NarrationDraft


class ToneEngine:
    """Synthetic speech fixture; no real voice quality claim."""
    def __init__(self):
        self.calls = []

    def cache_identity(self, voice):
        return {'fixture': 'span-voice-tone-v1', 'voice': voice}

    def synthesize(self, text, output, **kwargs):
        self.calls.append((text, kwargs['voice']))
        rate, frames = 8000, 1600
        frequency = 300 + sum(map(ord, kwargs['voice'])) % 500
        with wave.open(str(output), 'wb') as stream:
            stream.setparams((1, 2, rate, frames, 'NONE', 'not compressed'))
            stream.writeframes(b''.join(struct.pack('<h', int(5000 * math.sin(
                i * 2 * math.pi * frequency / rate))) for i in range(frames)))
        return output


class SpanVoiceTests(unittest.TestCase):
    def setUp(self):
        self.source = 'Start 🌿 голос кінцевий.\r\n\fUnchanged second page.\f'
        self.draft = NarrationDraft(self.source, source_id='edition:1/revision:2')
        self.start = self.source.index('голос')
        self.end = self.start + len('голос')
        self.empty = SpanVoices.empty(self.draft)
        self.record = self.empty.assign(self.draft, self.start, self.end, 'local:alternate')

    def test_selected_word_preserves_every_character_and_other_lines(self):
        original = plan_narration(self.source)
        plan = plan_with_span_voices(self.draft, self.record)
        self.assertEqual(plan.original_script, self.source)
        self.assertEqual(plan.scenes[1:], original.scenes[1:])
        self.assertEqual(''.join(e.text for e in plan.scenes[0].events), self.source.split('\f')[0])
        selected = next(e for e in plan.scenes[0].events if e.text == 'голос')
        role = next(r for r in plan.roles if r.name == selected.role)
        self.assertEqual((selected.source_start, selected.source_end, role.voice),
                         (self.start, self.end, 'local:alternate'))
        self.assertEqual(ProductionPlan.from_dict(plan.to_dict()), plan)
        self.assertEqual(self.draft.source_text, self.source)
        self.assertEqual(self.draft.text, self.source)
        self.assertFalse(self.draft.edits)

    def test_independent_serialized_record_reopen_and_removal(self):
        draft = NarrationDraft.from_dict(json.loads(json.dumps(self.draft.to_dict())))
        saved = json.loads(json.dumps(self.record.to_dict()))
        restored = SpanVoices.from_dict(saved, draft)
        self.assertEqual(restored, self.record)
        self.assertEqual(plan_with_span_voices(draft, restored),
                         plan_with_span_voices(self.draft, self.record))
        self.assertEqual(restored.assign(draft, self.start, self.end, None), self.empty)
        self.assertEqual(plan_with_span_voices(draft, self.empty), plan_narration(self.source))
        self.assertEqual(restored.assign(draft, self.start, self.end, 'local:new').selections[0].voice,
                         'local:new')

    def test_stale_source_identity_and_reading_copy_fail_closed(self):
        for other in (NarrationDraft(self.source, source_id='different'),
                      NarrationDraft(self.source + '!', source_id=self.draft.source_id)):
            with self.assertRaises(ValueError):
                SpanVoices.from_dict(self.record.to_dict(), other)
        self.draft.replace_range(0, 5, 'Begin')
        with self.assertRaises(ValueError):
            plan_with_span_voices(self.draft, self.record)

    def test_approximate_ranges_and_invalid_overlap_are_rejected(self):
        with self.assertRaises(ValueError):
            self.record.assign(self.draft, self.start + 1, self.end + 1, 'local:other')
        with self.assertRaises(ValueError):
            self.empty.assign(self.draft, 0, len(self.source), 'local:other')
        self.draft.replace_range(self.start, self.end, 'VOICE')
        with self.assertRaises(ValueError):
            SpanVoices.empty(self.draft).assign(self.draft, self.start, self.end, 'local:other')

    def test_strict_serialized_types_and_source_offsets(self):
        for key, bad in (('start', True), ('end', float(self.end)), ('source_end', self.end + 1),
                         ('voice', 'local:bad\nvoice'), ('voice', ''), ('voice', None)):
            saved = self.record.to_dict()
            saved['selections'][0][key] = bad
            with self.subTest(key=key, bad=bad), self.assertRaises(ValueError):
                SpanVoices.from_dict(saved, self.draft)
        saved = self.record.to_dict()
        saved['version'] = True
        with self.assertRaises(ValueError):
            SpanVoices.from_dict(saved, self.draft)

    def test_same_voice_is_identity_and_adjacent_ranges_remain_exact(self):
        same = self.empty.assign(self.draft, self.start, self.end, 'sapi5:default')
        self.assertEqual(plan_with_span_voices(self.draft, same), plan_narration(self.source))
        record = self.record.assign(self.draft, self.end, self.end + 4, 'local:alternate')
        plan = plan_with_span_voices(self.draft, record)
        self.assertEqual(sum(len(s.events) for s in plan.scenes), 5)
        self.assertEqual(plan.scenes[0].events[1].text, self.source[self.start:self.end + 4])

    def test_complete_characters_and_crlf_required(self):
        draft = NarrationDraft('á b\r\nc')
        record = SpanVoices.empty(draft)
        for start, end in ((0, 1), (1, 2), (3, 5), (5, 7)):
            with self.subTest(start=start, end=end), self.assertRaises(ValueError):
                record.assign(draft, start, end, 'local:alternate')

    def test_ordinary_studio_project_save_reopen_and_backup_admission(self):
        from carr_library.ui.audio_studio import StudioController
        from carr_library.audio.backup import _studio
        with TemporaryDirectory() as folder:
            root = Path(folder)
            private = root / 'private'
            private.mkdir()
            studio = StudioController(private_root=private)
            studio.new(self.source, source_id=self.draft.source_id)
            before = studio.to_dict()
            self.assertEqual(before['version'], 2)
            self.assertTrue(studio.assign_span_voice(self.start, self.end, 'local:alternate'))
            self.assertEqual(studio.voice, before['voice'])
            self.assertEqual(studio.to_dict()['version'], 5)
            self.assertEqual(studio.draft.to_dict(), before['draft'])
            plan = studio.plan()
            path = root / 'studio.json'
            studio.save(path)
            payload = json.loads(path.read_text(encoding='utf-8'))
            self.assertEqual(_studio(payload), payload)
            opened = StudioController(private_root=private)
            opened.open(path)
            self.assertEqual(opened.plan(), plan)
            self.assertEqual(opened.span_voices, studio.span_voices)
            with self.assertRaises(ValueError):
                opened.edit_script(self.source + '!')
            with self.assertRaises(ValueError):
                opened.replace_literal('голос', 'інше')
            with self.assertRaises(ValueError):
                opened.configure(input_kind='script')
            bad = json.loads(json.dumps(payload))
            bad['span_voices']['selections'][0]['source_end'] += 1
            with self.assertRaises(ValueError):
                _studio(bad)
            self.assertTrue(opened.assign_span_voice(self.start, self.end, None))
            self.assertEqual(opened.to_dict()['version'], 2)
            opened.edit_script(self.source + '!')
            self.assertEqual(opened.script, self.source + '!')
            self.assertIsNone(opened.span_voices)
            self.assertFalse(opened.clear_span_voices())


    def test_snapshot_restore_preserves_saved_and_recovery_voice_assignments(self):
        from carr_library.ui.audio_studio import StudioController
        from carr_library.audio.backup import backup_project, restore_project
        with TemporaryDirectory() as folder:
            root = Path(folder)
            private = root / 'private'
            private.mkdir()
            studio = StudioController(private_root=private)
            studio.new(self.source, source_id=self.draft.source_id)
            studio.assign_span_voice(self.start, self.end, 'local:alternate')
            path = studio.save(root / 'studio.json')
            saved_plan = studio.plan()
            saved_record = studio.span_voices
            studio.assign_span_voice(self.start, self.end, 'local:retake')
            recovery_plan = studio.plan()
            recovery_record = studio.span_voices
            recovery = studio.save_recovery()
            original = path.read_bytes()
            recovery_bytes = recovery.read_bytes()
            snapshot = root / 'snapshot.zip'
            backup_project(path, snapshot)
            result = restore_project(snapshot, root / 'restored')
            self.assertTrue(result['recovery_relocated'])
            opened = StudioController(private_root=private)
            opened.open(Path(result['project_file']))
            self.assertEqual(opened.plan(), saved_plan)
            self.assertEqual(opened.span_voices, saved_record)
            self.assertEqual(opened.draft.source_text, self.source)
            self.assertEqual(opened.output_dir, Path(result['project_dir']))
            opened.recover()
            self.assertEqual(opened.plan(), recovery_plan)
            self.assertEqual(opened.span_voices, recovery_record)
            self.assertEqual(opened.draft.source_text, self.source)
            self.assertEqual(opened.output_dir, Path(result['project_dir']))
            self.assertEqual(path.read_bytes(), original)
            self.assertEqual(recovery.read_bytes(), recovery_bytes)
            with self.assertRaises(FileExistsError):
                restore_project(snapshot, root / 'restored')

    def test_composed_dialogue_approval_and_span_history_preserve_source(self):
        from carr_library.ui.audio_studio import StudioController
        source = 'ALICE: Yes.\nBOB: No.\n— Again.'
        with TemporaryDirectory() as folder:
            root = Path(folder)
            private = root / 'private'
            private.mkdir()
            controller = StudioController(private_root=private)
            controller.new(source)
            proposal = controller.dialogue_suggestions()
            digest = controller.draft.source_sha256
            start = source.index('Yes')
            end = start + len('Yes')
            controller.assign_span_voice(start, end, 'local:alternate')
            before = controller.to_dict()
            self.assertFalse(controller.undo_preparation())
            self.assertFalse(controller.redo_preparation())
            with self.assertRaisesRegex(ValueError, 'Remove selected-span'):
                controller.approve_dialogue_suggestions(proposal, ('Alice', 'Bob', 'Alice'))
            self.assertEqual(controller.to_dict(), before)
            controller.clear_span_voices()
            controller.approve_dialogue_suggestions(proposal, ('Alice', 'Bob', 'Alice'))
            plan = controller.plan()
            self.assertTrue(controller.undo_preparation())
            self.assertEqual((controller.script, controller.input_kind), (source, 'narration'))
            controller.assign_span_voice(start, end, 'local:alternate')
            before = controller.to_dict()
            with self.assertRaisesRegex(ValueError, 'Remove selected-span'):
                controller.redo_preparation()
            self.assertEqual(controller.to_dict(), before)
            self.assertTrue(controller.draft.can_redo)
            controller.clear_span_voices()
            self.assertTrue(controller.redo_preparation())
            self.assertEqual(controller.plan(), plan)
            controller.undo_preparation()
            controller.edit_script(source + '\nTail.')
            controller.assign_span_voice(start, end, 'local:alternate')
            before = controller.to_dict()
            with self.assertRaisesRegex(ValueError, 'Remove selected-span'):
                controller.undo_preparation()
            self.assertEqual(controller.to_dict(), before)
            self.assertTrue(controller.draft.can_undo)
            controller.clear_span_voices()
            controller.undo_preparation()
            controller.approve_dialogue_suggestions(proposal, ('Alice', 'Bob', 'Alice'))
            path = root / 'composed.json'
            controller.save(path)
            reopened = StudioController(private_root=private)
            reopened.open(path)
            self.assertEqual(reopened.plan(), plan)
            self.assertEqual(reopened.draft.source_text, source)
            self.assertEqual(reopened.draft.source_sha256, digest)

    def test_actual_ffmpeg_render_reuses_untouched_page_and_selected_voice(self):
        ffmpeg = Path(os.environ.get('CARR_FFMPEG') or shutil.which('ffmpeg') or '/missing-ffmpeg')
        self.assertTrue(ffmpeg.is_file(), 'Actual FFmpeg is required for this gate.')
        engine = ToneEngine()
        original = replace(plan_narration(self.source), sample_rate=8000)
        changed = replace(plan_with_span_voices(self.draft, self.record), sample_rate=8000)
        with TemporaryDirectory() as folder:
            root = Path(folder)
            first = render_project(original, root, engine=engine, ffmpeg=ffmpeg)
            before = list(engine.calls)
            original_bytes = Path(first['output']).read_bytes()
            second = render_project(changed, root, engine=engine, ffmpeg=ffmpeg)
            added = engine.calls[len(before):]
            self.assertIn(('голос', 'local:alternate'), added)
            self.assertFalse(any('Unchanged second page.' in text for text, _ in added))
            self.assertEqual(Path(first['output']).read_bytes(), original_bytes)
            self.assertNotEqual(first['run_key'], second['run_key'])
            count = len(engine.calls)
            repeated = render_project(changed, root, engine=engine, ffmpeg=ffmpeg)
            self.assertEqual(repeated['output'], second['output'])
            self.assertEqual(len(engine.calls), count)


if __name__ == '__main__':
    unittest.main()
