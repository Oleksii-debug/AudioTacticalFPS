"""Literal overlap candidates must survive independent rule arbitration."""
import json
from pathlib import Path
import subprocess
import sys

import pytest


WORKER = (Path(__file__).resolve().parents[2] / 'src' / 'carr_library'
          / 'reader' / 'pronunciation_worker.py')


def _wire(text, pattern, replacement='X', *, regex=False, ignore_case=True):
    data = dict(version=1, text=text, rules=[dict(
        index=0, pattern=pattern, replacement=replacement,
        regex=regex, ignore_case=ignore_case)])
    result = subprocess.run([sys.executable, '-I', '-B', '-S', str(WORKER)],
                            input=json.dumps(data).encode('utf-8'),
                            capture_output=True, check=True, timeout=10)
    return json.loads(result.stdout)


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
