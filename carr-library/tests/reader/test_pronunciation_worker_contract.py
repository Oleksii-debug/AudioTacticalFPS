"""Exercise the actual isolated process and its wire contract, not a TTS engine."""
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

WORKER = Path(os.environ.get('RES02_WORKER', str(Path(__file__).resolve().parents[2] / 'src' / 'carr_library' / 'reader' / 'pronunciation_worker.py')))


def rule(pattern, replacement, *, regex=True, index=0, ignore_case=False):
    return dict(index=index, pattern=pattern, replacement=replacement,
                regex=regex, ignore_case=ignore_case)


def run(text, *rules):
    raw = json.dumps(dict(version=1, text=text, rules=rules), ensure_ascii=True).encode('utf-8')
    proc = subprocess.run([sys.executable, '-I', '-B', '-S', str(WORKER)], input=raw,
                          capture_output=True, timeout=5, check=True)
    return json.loads(proc.stdout.decode('utf-8'))


@pytest.mark.parametrize('replacement', [r'\2', r'\g<missing>', r'\q', '\\', r'\g<', r'\400'])
def test_invalid_replacement_rejected_even_without_match(replacement):
    assert run('Україна, English 42', rule('(z)', replacement)) == {'error': 'invalid-pattern'}


@pytest.mark.parametrize('regex', [True, False])
@pytest.mark.parametrize('field', ['pattern', 'replacement'])
def test_surrogate_rule_rejected_even_without_match(regex, field):
    row = rule('absent', 'spoken', regex=regex)
    row[field] += '\ud800'
    assert run('Київ 42', row) == {'error': 'invalid-request'}


@pytest.mark.parametrize('replacement', [r'\0', r'\000', r'\g<1>\000'])
def test_nul_generated_by_regex_rejected_before_publication(replacement):
    assert run('a', rule('(a)', replacement)) == {'error': 'invalid-pattern'}


def test_invalid_later_unmatched_rule_does_not_return_partial_matches():
    assert run('Київ', rule('Київ', 'Ки́їв'), rule('(z)', r'\2', index=1)) == {'error': 'invalid-pattern'}


@pytest.mark.parametrize('replacement', [r'\1', r'\g<1>', r'\\', r'\101', 'на́голос', ''])
def test_valid_unmatched_rule_returns_empty_inventory(replacement):
    assert run('Київ', rule('(z)', replacement)) == {'matches': []}


def test_exact_unicode_source_offsets_and_literal_replacements():
    text = 'Київ 42, New York, замок, за́мок.'
    rows = run(text, rule(r'(Київ) (\d+)', r'\1 номер \2'),
               rule('New York', 'Нью-Йорк', regex=False, index=1),
               rule('замок', 'замо́к', regex=False, index=2))['matches']
    assert [(text[s:e], replacement, i) for s,e,replacement,i in rows] == [
        ('Київ 42','Київ номер 42',0), ('New York','Нью-Йорк',1), ('замок','замо́к',2)]


def test_zero_width_and_optional_groups():
    assert run('a', rule(r'(?=a)', 'X'), rule(r'(b)?a', r'\1!', index=1)) == {
        'matches': [[0,0,'X',0], [0,1,'!',1]]}


def test_literal_backslashes_are_not_template_syntax():
    assert run('A', rule('a', r'\2', regex=False, ignore_case=True)) == {'matches': [[0,1,r'\2',0]]}


@pytest.mark.parametrize('regex,expected', [
    (False, [[0, 3, 'spoken', 0], [2, 5, 'spoken', 0]]),
    (True, [[0, 3, 'spoken', 0]]),
])
def test_literal_overlaps_preserve_established_regex_iteration(regex, expected):
    assert run('aBaBa', rule('aba', 'spoken', regex=regex, ignore_case=True)) == {
        'matches': expected}


def test_real_match_limit_keeps_atomic_error():
    assert run('a' * 10001, rule('a', 'b')) == {'error': 'work-limit'}


def test_real_expansion_limit_keeps_atomic_error():
    assert run('a' * 1000, rule('(.*)', r'\1' * 1000)) == {'error': 'work-limit'}


@pytest.mark.parametrize('replacement', [r'\0', r'\00', r'\000', r'\0007',
                                         r'\08', r'\g<1>\000', r'\\\000',
                                         r'\0\101'])
def test_nul_template_rejected_without_source_match(replacement):
    assert run('Київ 42', rule('(z)', replacement)) == {'error': 'invalid-pattern'}


def test_unmatched_nul_template_never_returns_prior_matches():
    assert run('Київ', rule('Київ', 'Ки́їв'),
               rule('(z)', r'\000', index=1)) == {'error': 'invalid-pattern'}


@pytest.mark.parametrize(('replacement', 'expected'), [
    (r'\\000', r'\000'), (r'\001', '\x01'), (r'\010', '\b'),
    (r'\101', 'A'), (r'\g<1>0', 'a0'), (r'\\\101', r'\A'),
    (r'\0070', '\a0'),
])
def test_non_nul_template_preserves_escape_semantics(replacement, expected):
    assert run('a', rule('(a)', replacement)) == {'matches': [[0, 1, expected, 0]]}
    assert run('Київ', rule('(a)', replacement)) == {'matches': []}


def test_literal_nul_escape_text_is_not_interpreted():
    assert run('A', rule('a', r'\000', regex=False, ignore_case=True)) == {
        'matches': [[0, 1, r'\000', 0]]}


def _wire(text, pattern, replacement='X', *, regex=False, ignore_case=True):
    return run(text, rule(pattern, replacement, regex=regex, ignore_case=ignore_case))


@pytest.mark.parametrize('text,pattern,spans', [
    ('xAbAbA', 'aba', [(1, 4), (3, 6)]),
    ('хМаМаМа', 'мама', [(1, 5), (3, 7)]),
    ('xA.A.A', 'a.a', [(1, 4), (3, 6)]),
    ('x😀A😀A😀', '😀a😀', [(1, 4), (3, 6)]),
    ('xИ\u0306и\u0306и\u0306', 'и\u0306и\u0306', [(1, 5), (3, 7)]),
    ('xKkK', 'kk', [(1, 3), (2, 4)]),
    ('aaaa', 'aa', [(0, 2), (1, 3), (2, 4)]),
    ('AbA xyz ABA', 'aba', [(0, 3), (8, 11)]),
    ('a', 'aa', []),
    ('', 'aa', []),
    ('АаА', 'а', [(0, 1), (1, 2), (2, 3)]),
])
def test_literal_wire_offsets(text, pattern, spans):
    assert _wire(text, pattern) == {'matches': [[a, b, 'X', 0] for a, b in spans]}


def test_literal_wire_case_sensitive_candidates():
    assert _wire('aaaa', 'aa', ignore_case=False) == {
        'matches': [[0, 2, 'X', 0], [1, 3, 'X', 0], [2, 4, 'X', 0]]}


def test_literal_wire_replacement_is_not_regex_template():
    assert _wire('aaa', 'aa', r'\1') == {
        'matches': [[0, 2, r'\1', 0], [1, 3, r'\1', 0]]}


def test_regex_wire_retains_nonoverlap_and_capture_semantics():
    assert _wire('aAaAa', '(aa)', r'<\1>', regex=True) == {
        'matches': [[0, 2, '<aA>', 0], [2, 4, '<aA>', 0]]}


def test_regex_wire_retains_zero_width_and_nonempty_same_start():
    assert _wire('a', '|a', 'X', regex=True) == {
        'matches': [[0, 0, 'X', 0], [0, 1, 'X', 0], [1, 1, 'X', 0]]}


def test_literal_wire_overlaps_count_toward_existing_limit():
    assert _wire('a' * 10002, 'aa') == {'error': 'work-limit'}


def test_literal_wire_output_limit_remains_atomic():
    assert _wire('a' * 300, 'aa', 'Я' * 4000) == {'error': 'work-limit'}


@pytest.mark.parametrize('text,first,second,expected', [
    ('xAbAbA', 'xAb', 'aba', 'PREPOST'),
    ('хМаМаМа', 'хМа', 'мама', 'PREPOST'),
    ('xA.A.A', 'xA.', 'a.a', 'PREPOST'),
    ('x😀A😀A😀', 'x😀A', '😀a😀', 'PREPOST'),
    ('xИ\u0306и\u0306и\u0306', 'xИ\u0306', 'и\u0306и\u0306', 'PREPOST'),
])
def test_preview_arbitrates_displaced_literal(text, first, second, expected):
    from carr_library.reader.narration import PronunciationRule, pronunciation_preview

    rules = (PronunciationRule(first, 'PRE'),
             PronunciationRule(second, 'POST', ignore_case=True))
    assert pronunciation_preview(text, rules) == (expected, 2)


def test_preview_no_cascade_or_duplicate_overlapping_replacement():
    from carr_library.reader.narration import PronunciationRule, pronunciation_preview

    rules = (PronunciationRule('aa', 'AA', ignore_case=True),
             PronunciationRule('AA', 'unexpected'))
    assert pronunciation_preview('aaaaa', rules) == ('AAAAa', 2)
