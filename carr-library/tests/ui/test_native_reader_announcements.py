"""Source-announcement policy contracts; these do not execute or imitate NVDA."""
import unittest

from carr_library.ui.native_announcements import (
    MAX_SOURCE_ANNOUNCEMENT, source_announcement,
)


class SourceAnnouncementPolicyTests(unittest.TestCase):
    def test_existing_focus_is_required_to_avoid_duplicate_focus_announcements(self):
        for state in (False, None, 1, 'yes'):
            with self.subTest(state=state):
                self.assertIsNone(source_announcement('Exact source', already_focused=state))

    def test_ukrainian_and_slovak_source_characters_and_spacing_remain_exact(self):
        text = '  Україна — Slovenská citácia.  \r\nSecond source line.'
        self.assertEqual(source_announcement(text, already_focused=True),
                         '  Україна — Slovenská citácia.  ')

    def test_blank_leading_lines_do_not_hide_the_first_source_line(self):
        self.assertEqual(source_announcement('\r\n \t\nActual source\nLater source',
                                              already_focused=True), 'Actual source')
        self.assertIsNone(source_announcement('\r\n \t\n', already_focused=True))
        self.assertIsNone(source_announcement('', already_focused=True))

    def test_hidden_content_beyond_native_nul_boundary_is_never_announced(self):
        self.assertEqual(source_announcement('Visible source\0Hidden source',
                                              already_focused=True), 'Visible source')
        self.assertIsNone(source_announcement('\0Hidden source', already_focused=True))

    def test_large_source_has_a_bounded_exact_announcement(self):
        text = 'я' * (MAX_SOURCE_ANNOUNCEMENT + 100)
        self.assertEqual(source_announcement(text, already_focused=True),
                         text[:MAX_SOURCE_ANNOUNCEMENT])

    def test_non_text_source_is_not_announced(self):
        for value in (None, b'bytes', ['text'], 42):
            with self.subTest(value=value):
                self.assertIsNone(source_announcement(value, already_focused=True))


if __name__ == '__main__':
    unittest.main()
