"""Isolated Piper worker stress and offline-audit regression contracts."""
import subprocess
import sys
from pathlib import Path

import pytest

from carr_library.audio.piper_module_worker import apply_ukrainian_stress, _offline_audit


@pytest.mark.parametrize('text', ['\u0301замок', 'Ось \u0301а', 'п\'\u0301ять',
                                  'п’\u0301ять', 'пʼ\u0301ять', 'з\u0301амок', 'за\u0301мо\u0301к'])
def test_invalid_ukrainian_stress_is_rejected_before_phonemization(text):
    calls = []
    def phonemize(*args):
        calls.append(args)
        return [list('zamok')]
    with pytest.raises(ValueError, match='stress mark'):
        apply_ukrainian_stress(text, phonemize)
    assert calls == []


@pytest.mark.parametrize('result', [None, 42, 'a', ['a'], [None], [[None]],
                                  [[[]]], [['a', 1]], [['a', '\x00']],
                                  [['a', '\x1b']], [['a', '\ud800']], [['a', 'x]']],
                                  [['a', 'xˈ']], [['a', '']], [['a', ' ']],
                                  [['a', '[']], [], [[]], [list('a'), list('a')]])
def test_invalid_phonemizer_response_is_controlled(result):
    with pytest.raises(ValueError, match='phonemizer'):
        apply_ukrainian_stress('а\u0301', lambda *_: result)


@pytest.mark.parametrize('token', ['_', '^', '$'])
@pytest.mark.parametrize('position', [0, 1, 5])
def test_res02_espeak_sequence_control_token_is_not_inserted_as_raw_ipa(token, position):
    phones = list('zamok')
    phones.insert(position, token)
    with pytest.raises(ValueError, match='phonemizer'):
        apply_ukrainian_stress('за́мок', lambda *_: [phones])


def test_preserve_other_phones_and_mixed_text():
    calls = []
    def phonemize(lang, word):
        calls.append((lang, word))
        return [list('zˈamok')]
    original = 'За́мок, замо́к. замок 42. José [[fɔː]]'
    assert apply_ukrainian_stress(original, phonemize) == (
        '[[zˈamok]], [[zamˈok]]. замок 42. José [[fɔː]]')
    assert calls == [('uk', 'Замок'), ('uk', 'замок')]


def test_apostrophe_uppercase_and_diacritics_are_preserved():
    calls = []
    def phonemize(lang, word):
        calls.append((lang, word))
        return [list('pˌjãtʲ')]
    assert apply_ukrainian_stress('П’Я́ТЬ 5', phonemize) == '[[pjˈãtʲ]] 5'
    assert calls == [('uk', 'П’ЯТЬ')]


def test_ambiguous_vowel_mapping_refused():
    with pytest.raises(ValueError, match='map the marked Ukrainian vowel'):
        apply_ukrainian_stress('за́мок', lambda *_: [list('zamk')])


@pytest.mark.parametrize('event', ['socket.gethostbyaddr', 'socket.getnameinfo',
                                 'socket.sendto', 'socket.sendmsg', 'os.exec', 'os.posix_spawn',
                                 'os.spawn', 'os.fork', 'os.forkpty', 'os.startfile', 'os.startfile/2',
                                 'socket.connect', 'subprocess.Popen', 'os.system'])
def test_explicit_offline_audit_rejects_network_and_child_process_events(event):
    with pytest.raises(PermissionError, match='disabled'):
        _offline_audit(event, ())


def test_local_file_access_not_blocked_by_audit(tmp_path):
    file = tmp_path / 'fixture.txt'
    file.write_text('Резонанс', encoding='utf-8')
    assert _offline_audit('open', (str(file), 'r', 0)) is None
    assert file.read_text(encoding='utf-8') == 'Резонанс'


def test_registered_audit_hook_blocks_numeric_getnameinfo_in_isolated_process():
    # NI_NUMERICHOST/SERV avoid network DNS even on the baseline. This tests a
    # real CPython audit event, not an actual remote connection or a sandbox.
    root = Path(__file__).resolve().parents[2] / 'src'
    script = '''import socket, sys
sys.path.insert(0, sys.argv[1])
from carr_library.audio.piper_module_worker import _offline_audit
sys.addaudithook(_offline_audit)
try:
    socket.getnameinfo(('127.0.0.1', 0), socket.NI_NUMERICHOST | socket.NI_NUMERICSERV)
except PermissionError:
    print('BLOCKED')
else:
    print('ALLOWED')
'''
    result = subprocess.run([sys.executable, '-I', '-c', script, str(root)],
                            capture_output=True, text=True, timeout=15, check=True)
    assert result.stdout.strip() == 'BLOCKED'


def test_non_ukrainian_accent_and_existing_raw_ipa_are_not_rewritten():
    text = 'JoséУкраїна, café, [[а́]], замок 42.'
    def unexpected(*args):
        pytest.fail('Unmarked Ukrainian text or existing raw IPA was phonemized.')
    assert apply_ukrainian_stress(text, unexpected) == text


# Controlled subprocess cases exercise the actual worker entry point and the
# manifest-supplied config argument, without installing Piper or model weights.
@pytest.mark.parametrize('language,source,config,expected', [
    ('uk-UA', 'За́мок 42', '{}', '[[zˈamok]] 42'),
    ('UK_ua', 'замо́к', '{"phoneme_type":"espeak"}', '[[zamˈok]]'),
    ('uk', 'за́мок, замо́к', '{"phoneme_type":"espeak"}', '[[zˈamok]], [[zamˈok]]'),
    ('en-US', 'За́мок José 42', None, 'За́мок José 42'),
    ('uk', 'замок 42', None, 'замок 42'),
    ('uk', 'José café [[á]]', None, 'José café [[á]]'),
    ('uk', 'за́мок', '{"phoneme_type":"text","phoneme_id_map":{"́":[45]}}', 'за́мок'),
    ('uk-UA', 'За́мок, замо́к. José 42', '{"phoneme_type":"text","phoneme_id_map":{"́":[45]}}',
     'За́мок, замо́к. José 42'),
    ('uk', 'за́мок', '{"phoneme_type":"text"}', None),
    ('uk', 'за́мок', '{"phoneme_type":"text","phoneme_id_map":{"́":[]}}', None),
    ('uk', 'за́мок', '{"phoneme_type":"text","phoneme_id_map":{"́":[true]}}', None),
    ('uk', 'за́мок', '{"phoneme_type":"text","phoneme_id_map":{"́":[-1]}}', None),
    ('uk', 'за́мок', '{"phoneme_type":"text","phoneme_id_map":{"́":"45"}}', None),
    ('uk', 'з́амок', '{"phoneme_type":"text","phoneme_id_map":{"́":[45]}}', None),
    ('uk', 'за́мо́к', '{"phoneme_type":"text","phoneme_id_map":{"́":[45]}}', None),
    ('uk', 'за́мок', '{"phoneme_type":"pinyin"}', None),
    ('uk', 'за́мок', '{"phoneme_type":null}', None),
    ('uk', 'за́мок', '[]', None),
    ('uk', 'за́мок', '{', None),
    ('uk', 'за́мок', None, None),
])
def test_worker_language_and_telemetry_contract_in_isolated_process(language, source, config, expected, tmp_path):
    import json
    root = Path(__file__).resolve().parents[2] / 'src'
    if config is not None:
        (tmp_path / 'fixture.json').write_text(config, encoding='utf-8')
    script = '''import io, json, sys, types, threading
sys.path.insert(0, sys.argv[1])
from carr_library.audio import piper_module_worker as worker
language, source = sys.argv[2:]
sys.argv = ['worker', language, '--model', 'fixture.onnx', '--config', 'fixture.json']
sys.stdin = io.StringIO(source)
seen = []
onnx = types.ModuleType('onnxruntime')
onnx.disable_telemetry_events = lambda: seen.append('telemetry-disabled')
sys.modules['onnxruntime'] = onnx
piper = types.ModuleType('piper')
piper.__path__ = []
sys.modules['piper'] = piper
espeak = types.ModuleType('piper.phonemize_espeak')
class Fake:
    def __init__(self):
        seen.append('espeak-initialized')
    def phonemize(self, language, word):
        seen.append([language, word])
        return [list('zamˈok')]
espeak.EspeakPhonemizer = Fake
sys.modules['piper.phonemize_espeak'] = espeak
voice = types.ModuleType('piper.voice')
voice._ESPEAK_PHONEMIZER = None
voice._ESPEAK_PHONEMIZER_LOCK = threading.Lock()
voice.EspeakPhonemizer = Fake
piper.voice = voice
sys.modules['piper.voice'] = voice
def execute(name, run_name):
    # Diagnostic JSON remains ASCII-safe on Windows redirected stdout.
    sys.stdout.reconfigure(encoding='ascii', errors='strict')
    rendered = sys.stdin.read()
    if '[[' in rendered and rendered != source:
        # Piper 1.8 CLI lazily initializes its process-global phonemizer
        # for ordinary text adjacent to raw IPA. This would count twice
        # if the worker prepared stress with a separate instance.
        with voice._ESPEAK_PHONEMIZER_LOCK:
            if voice._ESPEAK_PHONEMIZER is None:
                voice._ESPEAK_PHONEMIZER = Fake()
    print(json.dumps([name, run_name, sys.argv[1:], rendered, seen], ensure_ascii=True))
worker.runpy.run_module = execute
worker.main()
'''
    result = subprocess.run([sys.executable, '-I', '-c', script, str(root), language, source],
                            cwd=tmp_path, capture_output=True, encoding='utf-8', timeout=15)
    if expected is None:
        assert result.returncode != 0
        assert not result.stdout
        assert 'ValueError:' in result.stderr
        return
    assert result.returncode == 0, result.stderr
    name, run_name, args, rendered, seen = json.loads(result.stdout)
    assert (name, run_name, args, rendered) == (
        'piper', '__main__', ['--model', 'fixture.onnx', '--config', 'fixture.json'], expected)
    assert seen[0] == 'telemetry-disabled'
    if '[[' in expected and expected != source:
        assert seen.count('espeak-initialized') == 1
        assert all(item[0] == 'uk' for item in seen[2:])
        assert len(seen[2:]) == expected.count('[[')
    else:
        assert seen == ['telemetry-disabled']


# Exact 49-symbol inventory of the reviewed Ukrainian TTS medium model,
# without its weights. These are preparation/omission contracts, not audio.
_INVENTORY = "_^$ !',-.:;?абвгґдеєжзиіїйклмнопрстуфхцчшщьюя\u0301\u0306\u0308—"


def _text_inventory():
    return {'phoneme_type': 'text', 'phoneme_id_map': {
        char: [index] for index, char in enumerate(_INVENTORY)}}


@pytest.mark.parametrize('source,expected', [
    ('За́мок', 'за́мок'), ('Олена', 'олена'), ('П’ять', "п'ять"),
    ('ПʼЯ́ТЬ', "п'я́ть"), ('ЇЙ', 'їй'), ('І\u0308и\u0306', 'їй'),
    ('замо́к', 'замо́к'), ("п'ять", "п'ять"), ('слово\r\nдва', 'слово  два'),
    ('слово\tдва', 'слово два'), ('слово\u00a0два', 'слово два'),
    ('слово — два!', 'слово — два!'), ('сорок два', 'сорок два'),
])
def test_text_inventory_prevents_silent_omission(source, expected):
    import unicodedata
    from carr_library.audio.piper_module_worker import prepare_ukrainian_text_inventory
    config = _text_inventory()
    result = prepare_ukrainian_text_inventory(source, config)
    assert result == expected
    assert all(char in config['phoneme_id_map'] for char in unicodedata.normalize('NFD', result))
    assert prepare_ukrainian_text_inventory(result, config) == result


@pytest.mark.parametrize('source', ['42', 'hello україна', 'Олена 42', '📖', 'а\x00',
                                    'а\x1b', 'а\ud800', '«слово»', '[[a]]', 'з́амок', 'за́мо́к'])
def test_text_inventory_rejects_unrepresentable_input(source):
    from carr_library.audio.piper_module_worker import prepare_ukrainian_text_inventory
    with pytest.raises(ValueError):
        prepare_ukrainian_text_inventory(source, _text_inventory())


@pytest.mark.parametrize('ids', [None, [], [True], [-1], '2', [1.0]])
def test_text_inventory_rejects_invalid_token_ids(ids):
    from carr_library.audio.piper_module_worker import prepare_ukrainian_text_inventory
    config = _text_inventory()
    config['phoneme_id_map']['а'] = ids
    with pytest.raises(ValueError):
        prepare_ukrainian_text_inventory('а', config)


def test_text_inventory_does_not_change_other_phoneme_types_or_supported_case():
    from carr_library.audio.piper_module_worker import prepare_ukrainian_text_inventory
    source = 'За́мок 42 José'
    assert prepare_ukrainian_text_inventory(source, {}) == source
    config = _text_inventory()
    config['phoneme_id_map']['О'] = [80]
    assert prepare_ukrainian_text_inventory('Олена', config) == 'Олена'


@pytest.mark.parametrize('config', [{}, {'phoneme_type': 'espeak'}])
@pytest.mark.parametrize('source', ['за́мок', 'замо́к', 'П’Я́ТЬ'])
def test_standalone_espeak_marked_words_require_qualified_worker(config, source):
    from carr_library.audio.piper_module_worker import prepare_ukrainian_piper_request
    with pytest.raises(ValueError, match='Python-module Piper'):
        prepare_ukrainian_piper_request(source, config, cli='standalone')
    assert prepare_ukrainian_piper_request(source, config, cli='python-module') == source


@pytest.mark.parametrize('cli', ['standalone', 'python-module'])
@pytest.mark.parametrize('config', [{'phoneme_type': 'pinyin'}, {'phoneme_type': None}])
def test_unsupported_marked_frontend_refused(cli, config):
    from carr_library.audio.piper_module_worker import prepare_ukrainian_piper_request
    with pytest.raises(ValueError, match='phoneme type'):
        prepare_ukrainian_piper_request('за́мок', config, cli=cli)


@pytest.mark.parametrize('cli', ['standalone', 'python-module'])
@pytest.mark.parametrize('source', ['з́амок', 'за́мо́к', 'п’́ять'])
def test_invalid_stress_refused_by_parent_before_worker(cli, source):
    from carr_library.audio.piper_module_worker import prepare_ukrainian_piper_request
    with pytest.raises(ValueError, match='stress mark'):
        prepare_ukrainian_piper_request(source, {}, cli=cli)


@pytest.mark.parametrize('cli', ['standalone', 'python-module'])
def test_parent_admits_supported_text_model_and_unmarked_espeak(cli):
    from carr_library.audio.piper_module_worker import prepare_ukrainian_piper_request
    assert prepare_ukrainian_piper_request('За́мок, П’Я́ТЬ.', _text_inventory(), cli=cli) == "за́мок, п'я́ть."
    literal = 'Замок 42 José [[á]]'
    assert prepare_ukrainian_piper_request(literal, {}, cli=cli) == literal


@pytest.mark.parametrize('source,canonical,word,phones,expected', [
    ('і\u0308\u0301жа', 'ї́жа', 'їжа', 'jiʒa', '[[jˈiʒa]]'),
    ('І\u0308\u0301ЖА', 'Ї́ЖА', 'ЇЖА', 'jiʒa', '[[jˈiʒa]]'),
    ('і\u0308жа\u0301', 'їжа́', 'їжа', 'jiʒa', '[[jiʒˈa]]'),
    ('си\u0301ніи\u0306', 'си́ній', 'синій', 'sɪnij', '[[sˈɪnij]]'),
])
def test_decomposed_ukrainian_marked_words_use_complete_phonetic_word(source, canonical, word, phones, expected):
    from carr_library.audio.piper_module_worker import prepare_ukrainian_piper_request
    calls = []
    def phonemize(locale, value):
        calls.append((locale, value))
        return [list(phones)]
    assert prepare_ukrainian_piper_request(source, {}, cli='python-module') == canonical
    assert apply_ukrainian_stress(source, phonemize) == expected
    assert calls == [('uk', word)]
    with pytest.raises(ValueError, match='Python-module Piper'):
        prepare_ukrainian_piper_request(source, {}, cli='standalone')


@pytest.mark.parametrize('source', ['и\u0306\u0301', 'И\u0306\u0301', 'и\u0306\u0301од', 'і\u0308\u0301жа\u0301'])
@pytest.mark.parametrize('cli', ['standalone', 'python-module'])
def test_decomposed_ukrainian_invalid_mark_is_refused(source, cli):
    from carr_library.audio.piper_module_worker import prepare_ukrainian_piper_request
    with pytest.raises(ValueError, match='stress mark'):
        prepare_ukrainian_piper_request(source, {}, cli=cli)
    with pytest.raises(ValueError, match='stress mark'):
        apply_ukrainian_stress(source, lambda *_: pytest.fail('invalid stress reached phonemizer'))


@pytest.mark.parametrize('source', ['і\u0308жа', 'си\u0306', 'José [[і\u0308\u0301]]', 'café'])
def test_unmarked_ukrainian_and_protected_foreign_text_unchanged(source):
    from carr_library.audio.piper_module_worker import prepare_ukrainian_piper_request
    assert prepare_ukrainian_piper_request(source, {}, cli='standalone') == source
    assert apply_ukrainian_stress(source, lambda *_: pytest.fail('unexpected phonemization')) == source


@pytest.mark.parametrize('source', [
    '\u0301', 'слово \u0301', 'слово.\u0301', 'а-\u0301',
    '\u0306', 'а\u0306', 'слово \u0306', 'й\u0306',
    '\u0308', 'а\u0308', 'слово \u0308', 'ї\u0308',
])
@pytest.mark.parametrize('cli', ['standalone', 'python-module'])
def test_text_model_refuses_orphan_ukrainian_combining_marks(source, cli):
    from carr_library.audio.piper_module_worker import prepare_ukrainian_piper_request
    with pytest.raises(ValueError):
        prepare_ukrainian_piper_request(source, _text_inventory(), cli=cli)


@pytest.mark.parametrize('source,expected', [
    ('і\u0308жа\u0301', 'їжа\u0301'), ('і\u0308\u0301жа', 'ї\u0301жа'),
    ('сині\u0301и\u0306', 'сині\u0301й'), ('за\u0301мок', 'за\u0301мок'),
    ('замо\u0301к', 'замо\u0301к'), ('ЇЙ', 'їй'),
])
@pytest.mark.parametrize('cli', ['standalone', 'python-module'])
def test_text_model_preserves_valid_ukrainian_combining_marks(source, expected, cli):
    from carr_library.audio.piper_module_worker import prepare_ukrainian_piper_request
    assert prepare_ukrainian_piper_request(source, _text_inventory(), cli=cli) == expected


@pytest.mark.parametrize('cli', ['standalone', 'python-module'])
@pytest.mark.parametrize('source', ['_', '^', '$', 'а_б', 'а^б', 'а$б',
                                    'слово _$^ слово', 'за́мок $'])
def test_text_model_refuses_piper_sequence_control_symbols(source, cli):
    from carr_library.audio.piper_module_worker import prepare_ukrainian_piper_request
    with pytest.raises(ValueError, match='reserved Piper sequence'):
        prepare_ukrainian_piper_request(source, _text_inventory(), cli=cli)


@pytest.mark.parametrize('cli', ['standalone', 'python-module'])
@pytest.mark.parametrize('source', ['слово — два!', 'П’Я́ТЬ', 'їжа́', 'а-б'])
def test_text_model_keeps_spoken_punctuation_and_stress(source, cli):
    from carr_library.audio.piper_module_worker import prepare_ukrainian_piper_request
    expected = source.lower().replace('’', "'")
    assert prepare_ukrainian_piper_request(source, _text_inventory(), cli=cli) == expected
