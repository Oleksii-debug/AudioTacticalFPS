"""Synthetic bilingual review material for the existing RES-09 runtime probe.

The reference is one acceptable rendering, not an exact-match oracle. A
bilingual reviewer must decide semantic adequacy, terminology and fluency.
No external corpus, personal information, or automatic quality certification.
"""
from hashlib import sha256
import re

# id, English source/reference, Ukrainian source/reference, semantic checklist
CASES = (
    ('Q001', 'Olena paid 42 euros at the bank; then she sat on the river bank.', 'Олена сплатила 42 євро в банку, а потім сіла на березі річки.', 'Financial institution versus river bank; agent, amount, order.'),
    ('Q002', 'The castle has a lock, but the door was not locked.', 'У замку є замок, але двері не були замкнені.', 'Building versus lock; preserve negation.'),
    ('Q003', 'The light was on, but the bag was light.', 'Світло було ввімкнене, але сумка була легкою.', 'Light as illumination versus low weight.'),
    ('Q004', 'The spring broke in spring, not in winter.', 'Пружина зламалася навесні, а не взимку.', 'Mechanical part versus season; negation.'),
    ('Q005', 'Please seal the envelope before you leave.', 'Будь ласка, запечатайте конверт перед тим, як піти.', 'Request, action on envelope, before leaving.'),
    ('Q006', 'The patient did not take the second dose.', 'Пацієнт не прийняв другу дозу.', 'Negation, ordinal and agent; no invented instruction.'),
    ('Q007', 'Only three of the seventeen samples passed.', 'Лише три із сімнадцяти зразків пройшли перевірку.', 'Only three passed out of seventeen, not fourteen.'),
    ('Q008', 'At least five files must remain unchanged.', 'Щонайменше п’ять файлів мають залишитися незмінними.', 'Lower bound, obligation, unchanged files.'),
    ('Q009', 'The temperature fell from −3 to −12 degrees Celsius.', 'Температура знизилася від −3 до −12 градусів Цельсія.', 'Negative signs, units, direction and endpoints.'),
    ('Q010', 'The measured length is 1.25 metres, not 12.5 metres.', 'Виміряна довжина становить 1,25 метра, а не 12,5 метра.', 'Decimal values and contrast; locale punctuation may differ.'),
    ('Q011', 'On 24 November 2026, Mykola travelled from Kyiv to Lviv.', '24 листопада 2026 року Микола поїхав із Києва до Львова.', 'Date, name, origin and destination; transliteration allowed.'),
    ('Q012', 'Iryna told Petro that he should keep his copy.', 'Ірина сказала Петрові, що він має зберегти свій примірник.', 'Speaker, recipient and ownership of copy.'),
    ('Q013', 'The meeting moved from Monday to Thursday at 09:30.', 'Зустріч перенесли з понеділка на четвер о 09:30.', 'Old and new day; time unchanged.'),
    ('Q014', 'If the archive fails verification, do not install it.', 'Якщо архів не пройде перевірку, не встановлюйте його.', 'Conditional restriction and negation.'),
    ('Q015', 'Although the server responded, the translation was incomplete.', 'Хоча сервер відповів, переклад був неповним.', 'Concession; response does not imply completion.'),
    ('Q016', 'She asked whether the job had been cancelled or paused.', 'Вона запитала, чи завдання скасували, чи призупинили.', 'Question and distinction between cancellation and pause.'),
    ('Q017', 'The original is immutable; the derivative may be edited.', 'Оригінал незмінний; похідний матеріал можна редагувати.', 'Different permissions for original and derivative.'),
    ('Q018', 'Resonance amplifies the response; damping reduces it.', 'Резонанс підсилює відгук; демпфування його зменшує.', 'Scientific terminology and opposing effects.'),
    ('Q019', 'The first paragraph defines resonance. The next paragraph uses the same term.', 'У першому абзаці визначено резонанс. У наступному абзаці вжито той самий термін.', 'Consistent terminology across sentences and paragraph references.'),
    ('Q020', 'The study found an association, not proof of causation.', 'Дослідження виявило зв’язок, а не доказ причинно-наслідкового зв’язку.', 'Association is not causal proof.'),
    ('Q021', '“I will return,” said the narrator, “but not today.”', '«Я повернуся, — сказав оповідач, — але не сьогодні».', 'Reported direct speech, speaker and temporal negation.'),
    ('Q022', 'The label reads “draft”; the document is not a final version.', 'На позначці написано «чернетка»; документ не є остаточною версією.', 'Quoted label and negative finality.'),
    ('Q023', 'The key QX-17 identifies the record; do not change it.', 'Ключ QX-17 ідентифікує запис; не змінюйте його.', 'Exact neutral identifier QX-17 and prohibition.'),
    ('Q024', 'The value A_B-09 is a label, not a password.', 'Значення A_B-09 є позначкою, а не паролем.', 'Exact neutral identifier A_B-09 and semantic contrast.'),
    ('Q025', 'Turn the volume down before starting the recording.', 'Зменште гучність перед початком запису.', 'Imperative, volume direction and temporal order.'),
    ('Q026', 'The voice sounded clear, yet the background noise was audible.', 'Голос звучав чітко, проте фоновий шум було чути.', 'Voice clarity and audible background noise coexist.'),
    ('Q027', 'The narrator read the quotation aloud without changing its words.', 'Оповідач прочитав цитату вголос, не змінюючи її слів.', 'Quotation integrity and aloud reading.'),
    ('Q028', 'The children saw the cranes near the construction site.', 'Діти побачили крани біля будівельного майданчика.', 'Construction context disambiguates cranes.'),
    ('Q029', 'The cranes flew over the wetland at dawn.', 'Журавлі пролетіли над заболоченою місцевістю на світанку.', 'Birds, place and time; contrast with Q028.'),
    ('Q030', 'After the restart, resume at the next unfinished section, not at the beginning.', 'Після перезапуску продовжте з наступного незавершеного розділу, а не з початку.', 'Resume boundary, unfinished section, no restart.'),
    ('Q031', 'The researchers recorded 8 observations before lunch and 6 afterwards.\n\nThey compared the two groups without combining them.', 'Дослідники зафіксували 8 спостережень до обіду та 6 після нього.\n\nВони порівняли дві групи, не об’єднуючи їх.', 'Paragraph boundary, two counts, temporal relation and no combination.'),
    ('Q032', 'First, verify the source.\n\nThen create a separate translation. Finally, retain both versions.', 'Спочатку перевірте джерело.\n\nПотім створіть окремий переклад. Нарешті збережіть обидві версії.', 'Ordered three-step workflow, separate derivative and both versions.'),
)

EXACT_TOKENS = {'Q023': ('QX-17',), 'Q024': ('A_B-09',)}


def marker(case_id):
    return 'RES09-' + case_id


def render_cases(language):
    if language not in ('en', 'uk'):
        raise ValueError('The bilingual corpus supports only en and uk.')
    field = 1 if language == 'en' else 2
    return ''.join('```text\n' + marker(row[0]) + '\n```\n' + row[field] + '\n\n' for row in CASES)


def collect_review(sections, language):
    """Use source-bound literal markers, not model-generated case identifiers.

    Call only after the runtime probe independently verifies the export. The
    checklist and opposite-language reference are not sent as translation input.
    """
    if language not in ('en', 'uk'):
        raise ValueError('Unknown review source language.')
    field = 1 if language == 'en' else 2
    current = None
    seen = []
    fragments = {}
    paragraphs = {}
    for section in sections:
        source, translated, kind = section['text'], section['translated'], section['kind']
        if not isinstance(source, str) or not isinstance(translated, str):
            raise ValueError('Review sections must contain source and derivative text.')
        if source.strip().startswith('RES09-Q') and kind == 'literal':
            case_id = source.strip().removeprefix('RES09-')
            if translated != source or case_id in fragments or case_id not in {row[0] for row in CASES}:
                raise ValueError('Missing, duplicate, or changed quality marker.')
            seen.append(case_id)
            current = case_id
            fragments[current] = ([], [])
            paragraphs[current] = []
        elif current is not None:
            if kind == 'literal':
                if translated != source:
                    raise ValueError('Quality corpus literal section changed.')
                if source.strip():
                    # Only the marker's opening/closing fence may be omitted.
                    if source.strip() not in ('```text', '```'):
                        raise ValueError('Unexpected literal inside quality corpus.')
                    continue
            else:
                if kind != 'paragraph':
                    raise ValueError('Unexpected non-paragraph inside quality corpus.')
                paragraphs[current].append(bool(translated.strip()))
            fragments[current][0].append(source)
            fragments[current][1].append(translated)
    if seen != [row[0] for row in CASES]:
        raise ValueError('Quality marker inventory or order changed.')
    results = []
    for case_id, en, uk, checklist in CASES:
        expected = en if field == 1 else uk
        reference = uk if field == 1 else en
        source = ''.join(fragments[case_id][0]).rstrip('\r\n')
        translated = ''.join(fragments[case_id][1]).rstrip('\r\n')
        if source != expected or len(paragraphs[case_id]) != len(expected.split('\n\n')):
            raise ValueError('Quality source differs from the frozen fixture: ' + case_id)
        tokens = EXACT_TOKENS.get(case_id, ())
        def occurrences(text, token):
            return len(re.findall(r'(?<![\w-])' + re.escape(token) + r'(?![\w-])', text))
        results.append(dict(id=case_id, source=source, derivative=translated, reference=reference,
                            source_sha256=sha256(source.encode()).hexdigest(),
                            derivative_sha256=sha256(translated.encode()).hexdigest(),
                            output_present=bool(translated.strip()),
                            unchanged_source=translated == source,
                            source_paragraphs=len(paragraphs[case_id]),
                            nonempty_derivative_paragraphs=sum(paragraphs[case_id]),
                            exact_tokens={token: occurrences(translated, token) == occurrences(source, token) for token in tokens},
                            checklist=checklist, semantic_review='NOT_RUN', fluency_review='NOT_RUN'))
    return dict(schema='res09-quality-review/1', direction=language + '-' + ('uk' if language == 'en' else 'en'),
                linguistic_quality='NOT_RUN', cases=results)
