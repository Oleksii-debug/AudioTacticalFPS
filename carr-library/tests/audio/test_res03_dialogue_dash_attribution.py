"""Explicit dash-dialogue attribution; authored source correction, not human quality."""
import hashlib
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from carr_library.audio.dialogue_suggestions import suggest, approved_script
from carr_library.ui.audio_studio import StudioController


class DashAttributionTests(unittest.TestCase):
    def test_exact_terminal_attribution_and_generic_role(self):
        samples = (
            ('— Чуєш? — запитала Орися.', 'Чуєш?', '— запитала Орися.'),
            ('— Так, — відповів Марко.', 'Так', ', — відповів Марко.'),
            ('— Not yet! — Pavel exclaimed.', 'Not yet!', '— Pavel exclaimed.'),
            ('— Wait, – whispered Inez.', 'Wait', ', – whispered Inez.'),
        )
        for source, spoken, narration in samples:
            with self.subTest(source=source):
                p = suggest(source)
                self.assertEqual(p.source_sha256, hashlib.sha256(source.encode('utf-8')).hexdigest())
                self.assertEqual(len(p.turns), 1)
                t = p.turns[0]
                self.assertEqual((t.start, t.end, t.raw), (0, len(source), source))
                self.assertEqual((t.suggested_role, t.spoken, t.narration_before, t.narration_after),
                                 ('Dialogue', spoken, '', narration))
                self.assertEqual(approved_script(source, p, ('Actor',)),
                                 'Actor: ' + spoken + '\nNarrator: ' + narration)

    def test_ambiguous_and_plain_dashes_keep_existing_review_semantics(self):
        samples = (
            'Так — але не зараз.', 'First — second — she said.',
            'Are you ready?', 'No — he wrote.',
        )
        for spoken in samples:
            with self.subTest(spoken=spoken):
                p = suggest('— ' + spoken)
                self.assertEqual(len(p.turns), 1)
                self.assertEqual((p.turns[0].spoken, p.turns[0].narration_after), (spoken, ''))
        self.assertFalse(suggest('Required items:\n— Lamp\n— Map').turns)

    def test_exact_crlf_offsets_rejection_and_literal_narrator(self):
        source = '🌿 Intro.\r\n— Так, — відповів Марко.\r\n— Wait, – whispered Inez.\r\n[role X voice=y]'
        p = suggest(source)
        self.assertEqual(tuple(t.line for t in p.turns), (2, 3))
        for t in p.turns:
            self.assertEqual(source[t.start:t.end], t.raw)
        self.assertEqual(approved_script(source, p, ('Marko', '')),
                         'Narrator: 🌿 Intro.\r\nMarko: Так\r\nNarrator: , — відповів Марко.\r\n'
                         'Narrator: — Wait, – whispered Inez.\r\nNarrator: [role X voice=y]')

    def test_controller_save_reopen_and_undo_preserve_original(self):
        source = '— Чуєш? — запитала Орися.\n— Not yet! — Pavel exclaimed.'
        with TemporaryDirectory() as root:
            root = Path(root)
            private = root / 'private'
            private.mkdir()
            c = StudioController(private_root=private)
            c.new(source)
            c.approve_dialogue_suggestions(c.dialogue_suggestions(), ('Orysia', 'Pavel'))
            plan = c.plan()
            self.assertEqual(c.script, 'Orysia: Чуєш?\nNarrator: — запитала Орися.\n'
                             'Pavel: Not yet!\nNarrator: — Pavel exclaimed.')
            target = root / 'studio.json'
            c.save(target)
            restored = StudioController(private_root=private)
            restored.open(target)
            self.assertEqual(restored.draft.source_text, source)
            self.assertEqual(restored.plan(), plan)
            self.assertTrue(restored.undo_preparation())
            self.assertEqual(restored.script, source)
            self.assertTrue(restored.redo_preparation())
            self.assertEqual(restored.plan(), plan)


if __name__ == '__main__':
    unittest.main()
