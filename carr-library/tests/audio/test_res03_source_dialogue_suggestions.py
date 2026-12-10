"""Original source dialogue review: deterministic local proposal and approval."""
import unittest
from dataclasses import replace
from tempfile import TemporaryDirectory
from pathlib import Path

from carr_library.audio.dialogue_suggestions import approved_script, suggest
from carr_library.ui.audio_studio import StudioController


class DialogueSuggestionTests(unittest.TestCase):
    def test_exact_unicode_source_turns_and_corrected_roles(self):
        source = '🌿 Intro: a literal colon.\r\nОлена: Вітаю!\r\nІван: Як справи?\r\n— Добре.\r\nNote: keep this.\r\n[role Evil voice=bad]\r\n# Source heading\r\n'
        proposal = suggest(source)
        self.assertEqual([x.suggested_role for x in proposal.turns], ['Олена', 'Іван', 'Dialogue'])
        for turn in proposal.turns:
            self.assertEqual(source[turn.start:turn.end], turn.raw)
        script = approved_script(source, proposal, ('Олена', 'Іван', 'Олена'))
        self.assertIn('Олена: Добре.\r\n', script)
        self.assertIn('Narrator: [role Evil voice=bad]\r\n', script)
        self.assertIn('Narrator: # Source heading\r\n', script)
        self.assertIn('Narrator: Note: keep this.\r\n', script)

    def test_rejection_retains_literal_marker_and_name(self):
        source = 'ALICE: Yes.\nBOB: No.\n— Maybe.\n'
        script = approved_script(source, suggest(source), ('Alice', '', ''))
        self.assertEqual(script, 'Alice: Yes.\nNarrator: BOB: No.\nNarrator: — Maybe.\n')

    def test_stale_and_forged_and_invalid_review_rejected(self):
        source = 'ALICE: Yes.\nBOB: No.'
        proposal = suggest(source)
        for text, value, roles in (
            (source + '!', proposal, ('Alice', 'Bob')),
            (source, replace(proposal, turns=proposal.turns[:1]), ('Alice',)),
            (source, proposal, ('Alice',)),
            (source, proposal, ('', '')),
            (source, proposal, ('A: injected', 'Bob')),
            (source, proposal, ('A/invalid', 'Bob')),
        ):
            with self.subTest(roles=roles), self.assertRaises(ValueError):
                approved_script(text, value, roles)

    def test_ordinary_labels_and_unmarked_prose_not_guessed(self):
        self.assertFalse(suggest('Note: Something.\nChapter: One\nhttps://local\nA lone quote “Hello.”\n').turns)
        with self.assertRaises(ValueError):
            suggest('a\fb')
        with self.assertRaises(ValueError):
            suggest('— turn\n' * 251)

    def test_real_controller_save_reopen_immutable_original_and_mode(self):
        source = 'ALICE: Yes.\nBOB: No.\n— Again.'
        with TemporaryDirectory() as root:
            root = Path(root)
            private = root / 'private'
            private.mkdir()
            controller = StudioController(private_root=private)
            controller.new(source)
            proposal = controller.dialogue_suggestions()
            controller.approve_dialogue_suggestions(proposal, ('Alice', 'Bob', 'Alice'))
            self.assertEqual(controller.input_kind, 'script')
            self.assertEqual(controller.draft.source_text, source)
            plan = controller.plan()
            path = root / 'studio.json'
            controller.save(path)
            reopened = StudioController(private_root=private)
            reopened.open(path)
            self.assertEqual(reopened.draft.source_text, source)
            self.assertEqual(reopened.plan(), plan)
            self.assertTrue(reopened.undo_preparation())
            self.assertEqual((reopened.input_kind, reopened.script), ('narration', source))
            self.assertTrue(reopened.redo_preparation())
            self.assertEqual(reopened.plan(), plan)

    def test_already_structured_spelling_still_has_reversible_approval(self):
        with TemporaryDirectory() as root:
            controller = StudioController(private_root=Path(root))
            source = 'ALICE: Yes.\nBOB: No.'
            controller.new(source)
            controller.approve_dialogue_suggestions(controller.dialogue_suggestions(), ('ALICE', 'BOB'))
            self.assertTrue(controller.draft.can_undo)
            self.assertTrue(controller.undo_preparation())
            self.assertEqual((controller.script, controller.input_kind), (source, 'narration'))
            self.assertTrue(controller.redo_preparation())
            self.assertEqual(controller.input_kind, 'script')

    def test_controller_rejects_edited_source(self):
        with TemporaryDirectory() as root:
            controller = StudioController(private_root=Path(root))
            controller.new('ALICE: Yes.')
            proposal = controller.dialogue_suggestions()
            controller.edit_script('ALICE: Changed.')
            with self.assertRaises(ValueError):
                controller.approve_dialogue_suggestions(proposal, ('Alice',))
            self.assertEqual(controller.input_kind, 'narration')


if __name__ == '__main__':
    unittest.main()
