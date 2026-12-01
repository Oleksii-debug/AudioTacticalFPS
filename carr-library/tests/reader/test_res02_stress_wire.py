"""Bound the offline lexical stress wire and preserve exact source bytes."""
import json
from pathlib import Path

import pytest

from carr_library.reader import ukrainian_stress as stress


@pytest.mark.parametrize('source', [None, 42, b'word', ['а'], 'a\0b', '\ud800',
                                    'а\udfff', 'а' * 24001],
                         ids=['none', 'int', 'bytes', 'list', 'nul', 'surrogate', 'mixed-surrogate', 'over-limit'])
def test_validator_rejects_invalid_original_even_on_noop(source):
    with pytest.raises(ValueError):
        stress.validate_stress_result(source, source)


@pytest.mark.parametrize('source', ['Hello\ud800', '😀\udfff', 'слово\ud800'])
def test_invalid_unicode_rejected_before_any_runtime_lookup(monkeypatch, source):
    def forbidden(*args, **kwargs):
        pytest.fail('runtime lookup for invalid Unicode')
    monkeypatch.setattr(stress, 'local_path', forbidden)
    with pytest.raises(ValueError, match='Unicode'):
        stress.suggest_ukrainian_stress(None, source)


@pytest.mark.parametrize('text', ['Renée 42\r\n😀 e\u0301', 'за́мок замо́к', 'пі́в-яблука'])
def test_no_dictionary_needed_for_already_preserved_text(monkeypatch, text):
    monkeypatch.setattr(stress, 'local_path', lambda *args: pytest.fail('unexpected lookup'))
    assert stress.suggest_ukrainian_stress(None, text) == text


def test_no_dictionary_path_observes_cancellation_at_completion():
    checks = iter((False, True))
    with pytest.raises(InterruptedError):
        stress.suggest_ukrainian_stress(None, 'Hello 42', cancelled=lambda: next(checks))


@pytest.fixture
def runtime(monkeypatch, tmp_path):
    """Keep the real module; replace only external installed-runtime dependencies."""
    monkeypatch.setattr(stress, 'checked_directory', Path)
    monkeypatch.setattr(stress, 'local_path', Path)
    monkeypatch.setattr(stress, 'offline_environment', lambda: {})
    inventory = {f'{stress.PACKAGE}/{name}': digest for name, digest in stress.FILES.items()}
    inventory[stress.NATIVE] = stress.NATIVE_SHA256
    calls = []

    def digest(path, *, cancelled, max_bytes):
        stress._cancelled(cancelled)
        calls.append(path)
        return inventory[path.relative_to(tmp_path / '.venv-host' / 'Lib' / 'site-packages').as_posix()]

    monkeypatch.setattr(stress, 'digest_file', digest)
    return tmp_path, calls


def test_reply_budget_checked_before_json_parser(runtime, monkeypatch):
    root, _ = runtime
    raw = b' ' * 200 + json.dumps('замок').encode()
    monkeypatch.setattr(stress, '_run', lambda *a, **k: raw)
    def forbidden(*a, **k):
        pytest.fail('oversized response reached JSON parser')
    monkeypatch.setattr(stress.json, 'loads', forbidden)
    with pytest.raises(ValueError, match='oversized or invalid response'):
        stress.suggest_ukrainian_stress(root, 'замок')


@pytest.mark.parametrize('raw', [None, bytearray(b'"abc"'), b'', b'\xff', b'{', b'null', b'[]', b'"\\ud800"'])
def test_bad_worker_replies_have_controlled_error(runtime, monkeypatch, raw):
    root, _ = runtime
    monkeypatch.setattr(stress, '_run', lambda *a, **k: raw)
    with pytest.raises(ValueError):
        stress.suggest_ukrainian_stress(root, 'замок')


def test_nonstring_json_is_rejected_before_recursive_parsing(runtime, monkeypatch):
    root, _ = runtime
    raw = b'[' * 5000 + b'0' + b']' * 5000
    monkeypatch.setattr(stress, '_run', lambda *a, **k: raw)
    monkeypatch.setattr(stress.json, 'loads', lambda *a, **k: pytest.fail('nonstring JSON reached parser'))
    with pytest.raises(ValueError, match='unreadable suggestion'):
        stress.suggest_ukrainian_stress(root, 'а' * 1000)


def test_cancellation_after_source_validation_cannot_report_success(runtime, monkeypatch):
    root, _ = runtime
    stopped = [False]
    monkeypatch.setattr(stress, '_run', lambda *a, **k: json.dumps('за́мок').encode())
    original = stress.validate_stress_result
    def validate(*args):
        result = original(*args)
        stopped[0] = True
        return result
    monkeypatch.setattr(stress, 'validate_stress_result', validate)
    with pytest.raises(InterruptedError):
        stress.suggest_ukrainian_stress(root, 'замок', cancelled=lambda: stopped[0])


@pytest.mark.parametrize('ascii_wire', [False, True])
def test_valid_mixed_source_and_inventory_checks_remain_exact(runtime, monkeypatch, ascii_wire):
    root, calls = runtime
    text = 'замок, замо́к\r\nІрина 42 😀\tNew York \x01'
    expected = 'за́мок, замо́к\r\nІри́на 42 😀\tNew York \x01'
    before = text.encode('utf-8')
    def worker(command, *, data, env, timeout, cancelled):
        assert json.loads(data.decode('utf-8')) == text
        assert command[1:5] == ['-I', '-S', '-B', '-X']
        assert timeout == 25
        cancelled()
        return json.dumps(expected, ensure_ascii=ascii_wire).encode('utf-8')
    monkeypatch.setattr(stress, '_run', worker)
    assert stress.suggest_ukrainian_stress(root, text) == expected
    assert text.encode('utf-8') == before
    assert len(calls) == 2 * (len(stress.FILES) + 1)


def test_exact_source_limit_and_empty_validator_contract():
    source = 'а' * 24000
    assert stress.validate_stress_result(source, source) == source
    assert stress.validate_stress_result('', '') == ''
