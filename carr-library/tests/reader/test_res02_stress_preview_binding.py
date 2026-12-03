"""Bind stress previews to the same complete lexical passage the worker reviews."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys

import pytest
from carr_library.reader import speech_normalization as speech, ukrainian_stress as stress

DICTIONARY = """
class Disambiguation:
    Dictionary = 'dictionary'
class OnAmbiguity:
    Skip = 'skip'
class StressSymbol:
    CombiningAcuteAccent = 'acute'
class Stressifier:
    def __init__(self, *, stress_symbol, disambiguation, on_ambiguity):
        assert (stress_symbol, disambiguation, on_ambiguity) == ('acute', 'dictionary', 'skip')
    def __call__(self, word):
        assert '\u0301' not in word
        return {'слово': 'сло́во', 'Ірина': 'Іри́на'}.get(word, word)
"""


def preview(source, edits=()):
    out, offset = [], 0
    for edit in edits:
        out.extend((source[offset:edit.start], edit.after))
        offset = edit.end
    out.append(source[offset:])
    output = ''.join(out)
    return speech.SpeechPreview(sha256(source.encode()).hexdigest(),
        sha256(output.encode()).hexdigest(), source, output,
        speech.SpeechOptions(mode='stress', locale='uk-UA'), tuple(edits), ())


@pytest.mark.parametrize('source,part,replacement', [
    ('за́мок', 'мок', 'мо́к'),
    ('замо́к', 'за', 'за́'),
    ('пі́в-яблука', 'яблука', 'я́блука'),
    ('пів-яблу́ка', 'пів', 'пі́в'),
    ('п’яті́рка', 'п’я', 'п’я́'),
    ("п'яті́рка", "п'я", "п'я́"),
    ('пʼяті́рка', 'пʼя', 'пʼя́'),
    ('Hello 42\r\nза́мок 😀', 'мок', 'мо́к'),
])
def test_split_word_cannot_bypass_author_stress(source, part, replacement):
    start = source.index(part)
    proposal = preview(source, (speech.SpeechEdit(start, start + len(part), part, replacement, 'stress'),))
    with pytest.raises(ValueError, match='complete source passage'):
        speech.validate_preview(proposal)


@pytest.mark.parametrize('size', [24001, 50000, 200000])
def test_unchanged_preview_cannot_bypass_stress_source_budget(size):
    with pytest.raises(ValueError):
        speech.validate_preview(preview('а' * size))


def test_segmented_large_preview_cannot_bypass_stress_source_budget():
    source = 'а' * 24001
    with pytest.raises(ValueError):
        speech.validate_preview(preview(source, (speech.SpeechEdit(0, 1, 'а', 'а́', 'stress'),)))


@pytest.mark.parametrize('size', [1, 24000])
def test_unchanged_within_budget(size):
    proposal = preview('а' * size)
    assert speech.validate_preview(proposal) is proposal


def test_canonical_full_span_preserves_mixed_source():
    source = 'слово, за́мок, New York 42 😀\r\n'
    output = 'сло́во, за́мок, New York 42 😀\r\n'
    proposal = preview(source, (speech.SpeechEdit(0, len(source), source, output, 'stress'),))
    assert speech.validate_preview(proposal) is proposal


def test_nonstress_text_budget_is_unchanged():
    source = 'а' * 24001
    result = speech.prepare_speech(source)
    assert result.text == result.source == source


def test_preview_to_real_worker_to_review(monkeypatch, tmp_path):
    """Use actual worker code in a child, synthetic dictionary and inventory only."""
    monkeypatch.setattr(stress, 'checked_directory', Path)
    monkeypatch.setattr(stress, 'local_path', Path)
    monkeypatch.setattr(stress, 'offline_environment', lambda: {})
    packages = tmp_path / '.venv-host' / 'Lib' / 'site-packages'
    package = packages / stress.PACKAGE
    package.mkdir(parents=True)
    (package / '__init__.py').write_text(DICTIONARY, encoding='utf-8')
    inventory = {f'{stress.PACKAGE}/{name}': digest for name, digest in stress.FILES.items()}
    inventory[stress.NATIVE] = stress.NATIVE_SHA256
    calls = []
    def digest(path, *, cancelled, max_bytes):
        stress._cancelled(cancelled)
        calls.append(path)
        return inventory[path.relative_to(packages).as_posix()]
    def run(command, *, data, env, timeout, cancelled):
        stress._cancelled(cancelled)
        result = subprocess.run([sys.executable, *map(str, command[1:])],
            input=data, capture_output=True, timeout=timeout, check=True)
        return result.stdout
    monkeypatch.setattr(stress, 'digest_file', digest)
    monkeypatch.setattr(stress, '_run', run)
    source = 'слово, замок, за́мок, замо́к\r\nІрина 42 😀 é\tNew York'
    output = 'сло́во, замок, за́мок, замо́к\r\nІри́на 42 😀 é\tNew York'
    result = speech.prepare_ukrainian_stress(source, tmp_path)
    assert result.source == source and result.text == output
    assert result.edits == (speech.SpeechEdit(0, len(source), source, output, 'stress'),)
    assert speech.validate_preview(result) is result
    assert len(calls) == 2 * len(inventory)
