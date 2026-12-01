"""Local-only probe: execute the exact embedded worker with a synthetic dictionary.

This does not execute the licensed ukrainian-word-stress package or Windows native
extension. It proves the isolated wrapper's call/encoding/audit behavior only.
"""
import json
from pathlib import Path
import subprocess
import sys

import pytest
from carr_library.reader import ukrainian_stress as stress


DICTIONARY = '''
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
        if '\\u0301' in word:
            raise AssertionError('Explicit author stress must not reach dictionary')
        return {'слово': 'сло́во', 'Ірина': 'Іри́на'}.get(word, word)
'''


def run_worker(tmp_path, dictionary, text):
    package = tmp_path / 'ukrainian_word_stress'
    package.mkdir()
    (package / '__init__.py').write_text(dictionary, encoding='utf-8')
    return subprocess.run([sys.executable, '-I', '-S', '-B', '-X', 'utf8', '-c',
                           stress._WORKER, str(tmp_path), stress.WORD.pattern],
                          input=json.dumps(text, ensure_ascii=False).encode(),
                          capture_output=True, timeout=10, check=False)


def test_exact_child_wrapper_preserves_source_and_explicit_stress(tmp_path):
    source = 'слово, замок, за́мок, замо́к\r\nІрина 42 😀 é\tNew York'
    expected = 'сло́во, замок, за́мок, замо́к\r\nІри́на 42 😀 é\tNew York'
    child = run_worker(tmp_path, DICTIONARY, source)
    assert child.returncode == 0, child.stderr
    result = json.loads(child.stdout.decode('utf-8'))
    assert result == expected
    assert stress.validate_stress_result(source, result) == expected
    assert len(child.stdout) <= 12 * len(source) + 2


@pytest.mark.parametrize('operation', ["import socket; socket.socket()", "import os; os.system('exit 0')",
                                       "import subprocess; subprocess.Popen(['never-start'])"])
def test_child_audit_denies_network_and_process_at_import(tmp_path, operation):
    child = run_worker(tmp_path, operation + '\n' + DICTIONARY, 'слово')
    assert child.returncode != 0
    assert child.stdout == b''
    assert b'PermissionError: Lexical stress uses reviewed local files only.' in child.stderr
