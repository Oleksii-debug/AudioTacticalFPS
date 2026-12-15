"""Independent authored UA/EN line-level corpus and document-context regressions.

No inference of speaker identity, no generic NLP quality threshold, no claim of
human evaluation. Unmarked inline prose is measured separately from supported
explicit markers. The original source must remain exact even for a rejected
proposal.
"""
import hashlib
import unittest

from carr_library.audio.dialogue_suggestions import suggest, approved_script


# Frozen independently authored cases used against the original detector
# blob 0c85a848ba5ea700654d82800eed9aebead79b56 before the correction.
# The last eight dialogue-positive lines (inline quotes / isolated labels)
# intentionally remain an exploratory observation, not an asserted miss.
CORPUS = (
    ('en_named', 'en', 'Mara: We should leave now.\nJon: Is the door locked?\nMara: Yes.\nThe wind grew stronger.', (1, 2, 3), True),
    ('uk_named', 'uk', 'Марко: Де ключі?\r\nСофія: На столі.\r\nМарко: Дякую!\r\nДвері зачинилися.', (1, 2, 3), True),
    ('en_dash', 'en', 'The phone rang.\n— Who is there?\n— It is me.\nShe smiled.', (2, 3), True),
    ('uk_dash', 'uk', 'Він відчинив вікно.\n— Чуєш?\n— Так, — відповіла Орися.\nСтало тихо.', (2, 3), True),
    ('en_metadata', 'en', 'AUTHOR: Morgan Hale\nPublisher: North Road Press\nEdition: Second revised edition\nISBN: 9780000000000\nThe following text is a preface.', (), True),
    ('uk_metadata', 'uk', 'Автор: Марія Левченко\nВидавництво: Літера\nРедактор: Андрій Савчук\nРік: 2026\nЦе бібліографічний опис.', (), True),
    ('en_list', 'en', 'Required supplies:\n— Rope\n— Lantern\n— Water\nCheck all supplies before departure.', (), True),
    ('uk_list', 'uk', 'Потрібні документи:\n— Паспорт\n— Довідка\n— Квиток\nПеревірте список перед виходом.', (), True),
    ('en_prose_quotes', 'en', 'Mara said, “Do not worry.”\nHe wrote a note on the desk.\n“Will you return?” Jon asked.', (1, 3), False),
    ('uk_prose_quotes', 'uk', 'Орися запитала: «Коли приїдеш?»\nВін подивився на годинник.\n«Завтра», — відповів Марко.', (1, 3), False),
    ('en_isolated_named', 'en', 'The lights went down.\nMara: I am ready.\nA long pause.\nJon: Good luck.\nCurtain.', (2, 4), False),
    ('uk_isolated_named', 'uk', 'На сцені згасло світло.\nСофія: Я готова.\nПауза.\nМарко: Починай.\nЗавіса.', (2, 4), False),
    ('en_headings', 'en', 'INTRODUCTION: General context\nMETHODS: Recorded observations\nRESULTS: Measurements\nCONCLUSION: Main findings', (), True),
    ('uk_headings', 'uk', 'ВСТУП: Загальний опис\nМЕТОДИ: Спостереження\nРЕЗУЛЬТАТИ: Вимірювання\nВИСНОВКИ: Підсумок', (), True),
    ('en_filtered', 'en', 'Note: Keep this line.\nChapter: One\nhttps://local.test\nThe rain fell.', (), True),
    ('uk_filtered', 'uk', 'Примітка: Збережіть цей рядок.\nРозділ: Перший\nЧас: Ранок\nПішов дощ.', (), True),
)


class DocumentContextTests(unittest.TestCase):
    def test_frozen_corpus(self):
        for name, language, source, gold, supported in CORPUS:
            with self.subTest(case=name, language=language):
                proposal = suggest(source)
                self.assertEqual(proposal.source_sha256,
                                 hashlib.sha256(source.encode('utf-8')).hexdigest())
                for turn in proposal.turns:
                    self.assertEqual(source[turn.start:turn.end], turn.raw)
                if supported:
                    self.assertEqual(tuple(turn.line for turn in proposal.turns), gold)

    def test_other_metadata_fields_and_explicit_list_headings(self):
        samples = (
            'ABSTRACT: Short overview\nBIBLIOGRAPHY: Selected works\nPacking checklist:\n— Batteries\n— Map',
            'АНОТАЦІЯ: Опис видання\nБІБЛІОГРАФІЯ: Джерела\nПерелік матеріалів:\n— Скло\n— Папір',
        )
        for source in samples:
            with self.subTest(source=source):
                self.assertEqual(suggest(source).turns, ())

    def test_dramatic_role_named_author_or_editor_remains_reviewable(self):
        for source in (
            'AUTHOR: Is this ready?\nEDITOR: Yes!',
            'AUTHOR: The next scene\nAUTHOR: The final scene',
            'АВТОР: Готово?\nРЕДАКТОР: Так!',
        ):
            with self.subTest(source=source):
                self.assertEqual(tuple(t.line for t in suggest(source).turns), (1, 2))

    def test_colon_introducing_actual_speech_is_not_a_list(self):
        for source in (
            'She whispered:\n— Wait here.\n— I will.',
            'She read the list:\n— Are these all the names?',
            'Вона прошепотіла:\n— Зачекай.\n— Гаразд.',
        ):
            with self.subTest(source=source):
                self.assertEqual(suggest(source).turns[0].line, 2)

    def test_list_context_ends_at_first_non_dash_line(self):
        for source in (
            'Equipment:\n— Rope\nThe door opened.\n— Hello!',
            'Обладнання:\n— Мікрофон\n\n— Привіт!',
        ):
            with self.subTest(source=source):
                self.assertEqual(tuple(t.line for t in suggest(source).turns), (4,))

    def test_explicit_numbered_headings_are_not_speaker_labels(self):
        for source in (
            'CHAPTER ONE: The Arrival',
            'Chapter One: The arrival\nScene Two: A quiet room',
            'PART IV: Winter\nACT III: The return',
            'РОЗДІЛ ПЕРШИЙ: Початок',
            'Глава Перша: Дорога\nСцена Друга: Зустріч',
            'ЧАСТИНА П’ЯТА: Дорога\nАКТ III: Повернення',
            'Chapter First: A new day\nMara: Ready?',
            'Розділ Перший: Початок\nОлена: Готова?',
        ):
            with self.subTest(source=source):
                self.assertEqual(suggest(source).turns, ())

    def test_numbered_headings_preserve_adjacent_real_roles_and_source(self):
        for source, expected in (
            ('CHAPTER TWO: A new day\r\nCaptain One: Ready?\r\nScene Painter: Yes!',
             'Narrator: CHAPTER TWO: A new day\r\nCaptain One: Ready?\r\nScene Painter: Yes!'),
            ('СЦЕНА ТРЕТЯ: Вечір\nМарко: Чуєш?\nОлена: Так!',
             'Narrator: СЦЕНА ТРЕТЯ: Вечір\nМарко: Чуєш?\nОлена: Так!'),
        ):
            with self.subTest(source=source):
                p = suggest(source)
                self.assertEqual(tuple(turn.line for turn in p.turns), (2, 3))
                for turn in p.turns:
                    self.assertEqual(source[turn.start:turn.end], turn.raw)
                self.assertEqual(approved_script(
                    source, p, tuple(turn.suggested_role for turn in p.turns)), expected)

    def test_explicit_role_identifier_does_not_admit_pronouns_or_headings(self):
        from carr_library.audio.dialogue_suggestions import _named
        for label in ('One', 'No One', 'The One', 'Chapter One', 'Scene One', 'Next Week'):
            with self.subTest(label=label):
                self.assertIsNone(_named(f'{label}: Ready?'))
        source = 'Guard One: Ready?\nGuard Two: Yes!'
        self.assertEqual(tuple(t.review_role for t in suggest(source).turns),
                         ('Guard One', 'Guard Two'))

    def test_approval_preserves_suppressed_document_content_as_narration(self):
        source = 'AUTHOR: Dana Reed\r\nPublisher: River Press\r\nRequired items:\r\n— Lamp\r\n— Map\r\nMARA: Are we ready?\r\nJON: Yes!'
        proposal = suggest(source)
        self.assertEqual(tuple(t.line for t in proposal.turns), (6, 7))
        reviewed = approved_script(source, proposal, ('Mara', 'Jon'))
        self.assertEqual(reviewed, 'Narrator: AUTHOR: Dana Reed\r\nNarrator: Publisher: River Press\r\nNarrator: Required items:\r\nNarrator: — Lamp\r\nNarrator: — Map\r\nMara: Are we ready?\r\nJon: Yes!')


if __name__ == '__main__':
    unittest.main()
