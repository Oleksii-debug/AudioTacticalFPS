"""Run one local Python Piper request and honor explicit Ukrainian stress."""
from io import StringIO
import json
from pathlib import Path
import re
import runpy
import sys
import unicodedata


_ACUTE = '\u0301'
# Capture misplaced leading marks and marks immediately after an apostrophe too,
# without taking an accent away from an adjacent non-Ukrainian word.
_WORD = re.compile(r"(?:(?<![\w\u0301])\u0301+)?[а-яіїєґ]"
                   r"(?:[а-яіїєґ\u0301]|[’ʼ'](?=[а-яіїєґ\u0301]))*", re.IGNORECASE)
_PHONEME_BLOCK = re.compile(r'(\[\[.*?\]\])')
_LETTERS = frozenset('аеєиіїоуюя')
_VOWELS = frozenset('aɑɐeɛəɪiɨoɔuʊæʌɜøœ')
_STRESS = frozenset(('ˈ', 'ˌ'))

# Ukrainian ї and й can arrive as base letters plus combining diaeresis or
# breve. Canonicalize only marked Ukrainian words, not the retained source,
# unmarked text, foreign accents, or already authored IPA blocks.
_DECOMPOSED_WORD = re.compile(r"[а-яіїєґ][а-яіїєґ\u0301\u0306\u0308’ʼ']*", re.IGNORECASE)
_UKRAINIAN_LETTER_PAIR = re.compile(r'[іІ]\u0308|[иИ]\u0306')


def _canonical_ukrainian_stress_spelling(text):
    if _ACUTE not in text:
        return text

    def marked_word(match):
        word = match.group()
        if _ACUTE not in word:
            return word
        return _UKRAINIAN_LETTER_PAIR.sub(
            lambda pair: unicodedata.normalize('NFC', pair.group()), word)

    parts = _PHONEME_BLOCK.split(text)
    for index in range(0, len(parts), 2):
        parts[index] = _DECOMPOSED_WORD.sub(marked_word, parts[index])
    return ''.join(parts)


def _marked_word_parts(word):
    before, _, after = word.partition(_ACUTE)
    if not before or _ACUTE in after or before[-1].lower() not in _LETTERS:
        raise ValueError('Put one Ukrainian stress mark immediately after its vowel.')
    return before, after


def apply_ukrainian_stress(text, phonemize):
    """Feed explicit stress to Piper as IPA while preserving the other phones."""
    text = _canonical_ukrainian_stress_spelling(text)
    def marked_word(match):
        word = match.group()
        if _ACUTE not in word:
            return word
        before, after = _marked_word_parts(word)
        plain = before + after
        phones = phonemize('uk', plain)
        # EspeakPhonemizer without vowel clusters returns a list of sentences,
        # each containing individual Unicode code points (including diacritics).
        if (not isinstance(phones, (list, tuple)) or len(phones) != 1
                or not isinstance(phones[0], (list, tuple)) or not phones[0]):
            raise ValueError('The local phonemizer could not prepare the marked Ukrainian word.')
        if any(type(phone) is not str or len(phone) != 1 or phone.isspace()
               or phone in '[]_^ or unicodedata.category(phone) in ('Cc', 'Cs')
               for phone in phones[0]):
            raise ValueError('The local phonemizer split or returned invalid phones for the marked Ukrainian word.')
        unmarked = [phone for phone in phones[0] if phone not in _STRESS]
        positions = [index for index, phone in enumerate(unmarked) if phone in _VOWELS]
        syllables = sum(char.lower() in _LETTERS for char in plain)
        if len(positions) != syllables:
            raise ValueError('The local phonemizer could not map the marked Ukrainian vowel.')
        index = sum(char.lower() in _LETTERS for char in before) - 1
        unmarked.insert(positions[index], 'ˈ')
        return '[[' + ''.join(unmarked) + ']]'

    parts = _PHONEME_BLOCK.split(text)
    for index in range(0, len(parts), 2):
        parts[index] = _WORD.sub(marked_word, parts[index])
    return ''.join(parts)


def _marked_ukrainian_words(text):
    # Match the same regions as the existing IPA conversion. Existing raw
    # phoneme blocks and accents in other languages are not rewritten.
    return tuple(match.group() for part in _PHONEME_BLOCK.split(text)[::2]
                 for match in _WORD.finditer(part) if _ACUTE in match.group())


def _read_stress_config(arguments):
    # The parent adapter always supplies its manifest-listed --config path.
    if arguments.count('--config') != 1:
        raise ValueError('Explicit Ukrainian stress requires one local Piper model configuration.')
    index = arguments.index('--config') + 1
    if index == len(arguments):
        raise ValueError('Explicit Ukrainian stress requires a local Piper model configuration.')
    try:
        with Path(arguments[index]).open('rb') as stream:
            data = stream.read(1024 * 1024 + 1)
        if len(data) > 1024 * 1024:
            raise ValueError('Piper model configuration exceeds the stress preparation limit.')
        config = json.loads(data.decode('utf-8'))
    except (OSError, UnicodeError, json.JSONDecodeError, RecursionError) as exc:
        raise ValueError('Cannot read the local Piper model configuration for explicit stress.') from exc
    if not isinstance(config, dict):
        raise ValueError('Invalid local Piper model configuration for explicit stress.')
    return config


def prepare_ukrainian_stress(text, config, phonemize):
    """Use the selected model's text or eSpeak front end, never substitute IPA for text."""
    text = _canonical_ukrainian_stress_spelling(text)
    words = _marked_ukrainian_words(text)
    if not words:
        return text
    for word in words:
        _marked_word_parts(word)
    kind = config.get('phoneme_type', 'espeak')
    if kind == 'text':
        # Text models consume Unicode codepoints; converting to Latin IPA
        # discards Ukrainian letters and the combining acute token.
        phone_ids = config.get('phoneme_id_map')
        acute_ids = phone_ids.get(_ACUTE) if isinstance(phone_ids, dict) else None
        if (not isinstance(acute_ids, list) or not acute_ids
                or any(type(value) is not int or value < 0 for value in acute_ids)):
            raise ValueError('The selected Piper text model has no valid Ukrainian stress token.')
        return text
    if kind == 'espeak':
        return apply_ukrainian_stress(text, phonemize)
    raise ValueError('The selected Piper phoneme type does not support explicit Ukrainian stress.')



def prepare_ukrainian_text_inventory(text, config):
    """Prepare a speech-only copy; refuse any codepoint Piper would omit.

    Piper TEXT phonemization uses NFD. Keep NFC on the wire so existing
    Ukrainian stress validation and text front ends receive intact letters.
    """
    if config.get('phoneme_type', 'espeak') != 'text':
        return text
    phones = config.get('phoneme_id_map')
    if not isinstance(phones, dict) or not phones:
        raise ValueError('The selected Piper text model has no phoneme inventory.')

    def supported(value):
        for char in unicodedata.normalize('NFD', value):
            ids = phones.get(char)
            if (not isinstance(ids, list) or not ids
                    or any(type(i) is not int or i < 0 for i in ids)):
                return False
        return True

    text = unicodedata.normalize('NFC', text)
    # Piper reserves these inventory entries for PAD/BOS/EOS, not speech.
    if any(char in text for char in '_^$'):
        raise ValueError('The selected text model cannot read reserved Piper sequence symbols. '
                         'Spell them out or select a compatible voice.')
    # The inventory contains NFD pieces of ї and й and the acute token, but
    # their presence alone does not make an unattached mark valid input.
    # NFC consumes valid letter pairs but also composes non-Ukrainian ӑ/ӓ.
    # Inspect the NFD pieces; only Ukrainian ї/й may contain these marks.
    for index, char in enumerate(text):
        pieces = unicodedata.normalize('NFD', char)
        if ((char not in 'їЇйЙ' and ('\u0306' in pieces or '\u0308' in pieces))
                or (char == _ACUTE and (index == 0 or text[index - 1].lower() not in _LETTERS))):
            raise ValueError('Put Ukrainian combining marks only on their supported letters.')
    for word in _marked_ukrainian_words(text):
        _marked_word_parts(word)
    prepared = []
    for char in text:
        # Do not let a newline split one request into multiple CLI records.
        if char in '\r\n\t' or (char.isspace() and unicodedata.category(char) != 'Cc'):
            candidate = ' '
        elif char.lower() in 'абвгґдеєжзиіїйклмнопрстуфхцчшщьюя' and not supported(char):
            candidate = char.lower()
        elif char in '’ʼ' and not supported(char):
            candidate = "'"
        else:
            candidate = char
        if (unicodedata.category(candidate) in ('Cc', 'Cs') or not supported(candidate)):
            raise ValueError('The selected Piper text model cannot read part of this text. '
                             'Spell out unsupported numbers or select a compatible voice or language.')
        prepared.append(candidate)
    return ''.join(prepared)


def prepare_ukrainian_piper_request(text, config, *, cli):
    """Admit explicit stress only on a front end with a defined stress route."""
    prepared = _canonical_ukrainian_stress_spelling(prepare_ukrainian_text_inventory(text, config))
    words = _marked_ukrainian_words(prepared)
    if not words:
        return prepared
    for word in words:
        _marked_word_parts(word)
    kind = config.get('phoneme_type', 'espeak')
    if kind == 'text':
        return prepared
    if kind != 'espeak':
        raise ValueError('The selected Piper phoneme type does not support explicit Ukrainian stress.')
    if cli != 'python-module':
        raise ValueError('Explicit Ukrainian stress with eSpeak requires the reviewed Python-module Piper runtime.')
    return prepared


def _offline_audit(event, args):
    if event in {'socket.connect', 'socket.connect_ex', 'socket.bind', 'socket.getaddrinfo',
                 'socket.gethostbyname', 'socket.gethostbyname_ex', 'socket.gethostbyaddr',
                 'socket.getnameinfo', 'socket.sendto', 'socket.sendmsg',
                 'subprocess.Popen', 'os.system', 'os.exec', 'os.posix_spawn', 'os.spawn',
                 'os.fork', 'os.forkpty', 'os.startfile', 'os.startfile/2'}:
        raise PermissionError('Network or child process disabled in the local Piper worker.')


def main():
    root = Path.cwd().resolve()
    sys.path[:] = [entry for entry in sys.path if entry and Path(entry).resolve().is_relative_to(root)]
    sys.addaudithook(_offline_audit)
    import onnxruntime
    onnxruntime.disable_telemetry_events()

    language = sys.argv.pop(1)
    if language.lower().replace('_', '-').split('-')[0] == 'uk':
        text = _canonical_ukrainian_stress_spelling(sys.stdin.read())
        if _marked_ukrainian_words(text):
            config = _read_stress_config(sys.argv[1:])

            phonemizer = None

            def phonemize(locale, word):
                nonlocal phonemizer
                # Text models must not even initialize eSpeak.
                from piper.phonemize_espeak import EspeakPhonemizer
                if phonemizer is None:
                    phonemizer = EspeakPhonemizer()
                return phonemizer.phonemize(locale, word)

            text = prepare_ukrainian_stress(text, config, phonemize)
        sys.stdin = StringIO(text)
    runpy.run_module('piper', run_name='__main__')


if __name__ == '__main__':
    main()
 or unicodedata.category(phone) in ('Cc', 'Cs')
               for phone in phones[0]):
            raise ValueError('The local phonemizer split or returned invalid phones for the marked Ukrainian word.')
        unmarked = [phone for phone in phones[0] if phone not in _STRESS]
        positions = [index for index, phone in enumerate(unmarked) if phone in _VOWELS]
        syllables = sum(char.lower() in _LETTERS for char in plain)
        if len(positions) != syllables:
            raise ValueError('The local phonemizer could not map the marked Ukrainian vowel.')
        index = sum(char.lower() in _LETTERS for char in before) - 1
        unmarked.insert(positions[index], 'ˈ')
        return '[[' + ''.join(unmarked) + ']]'

    parts = _PHONEME_BLOCK.split(text)
    for index in range(0, len(parts), 2):
        parts[index] = _WORD.sub(marked_word, parts[index])
    return ''.join(parts)


def _marked_ukrainian_words(text):
    # Match the same regions as the existing IPA conversion. Existing raw
    # phoneme blocks and accents in other languages are not rewritten.
    return tuple(match.group() for part in _PHONEME_BLOCK.split(text)[::2]
                 for match in _WORD.finditer(part) if _ACUTE in match.group())


def _read_stress_config(arguments):
    # The parent adapter always supplies its manifest-listed --config path.
    if arguments.count('--config') != 1:
        raise ValueError('Explicit Ukrainian stress requires one local Piper model configuration.')
    index = arguments.index('--config') + 1
    if index == len(arguments):
        raise ValueError('Explicit Ukrainian stress requires a local Piper model configuration.')
    try:
        with Path(arguments[index]).open('rb') as stream:
            data = stream.read(1024 * 1024 + 1)
        if len(data) > 1024 * 1024:
            raise ValueError('Piper model configuration exceeds the stress preparation limit.')
        config = json.loads(data.decode('utf-8'))
    except (OSError, UnicodeError, json.JSONDecodeError, RecursionError) as exc:
        raise ValueError('Cannot read the local Piper model configuration for explicit stress.') from exc
    if not isinstance(config, dict):
        raise ValueError('Invalid local Piper model configuration for explicit stress.')
    return config


def prepare_ukrainian_stress(text, config, phonemize):
    """Use the selected model's text or eSpeak front end, never substitute IPA for text."""
    text = _canonical_ukrainian_stress_spelling(text)
    words = _marked_ukrainian_words(text)
    if not words:
        return text
    for word in words:
        _marked_word_parts(word)
    kind = config.get('phoneme_type', 'espeak')
    if kind == 'text':
        # Text models consume Unicode codepoints; converting to Latin IPA
        # discards Ukrainian letters and the combining acute token.
        phone_ids = config.get('phoneme_id_map')
        acute_ids = phone_ids.get(_ACUTE) if isinstance(phone_ids, dict) else None
        if (not isinstance(acute_ids, list) or not acute_ids
                or any(type(value) is not int or value < 0 for value in acute_ids)):
            raise ValueError('The selected Piper text model has no valid Ukrainian stress token.')
        return text
    if kind == 'espeak':
        return apply_ukrainian_stress(text, phonemize)
    raise ValueError('The selected Piper phoneme type does not support explicit Ukrainian stress.')



def prepare_ukrainian_text_inventory(text, config):
    """Prepare a speech-only copy; refuse any codepoint Piper would omit.

    Piper TEXT phonemization uses NFD. Keep NFC on the wire so existing
    Ukrainian stress validation and text front ends receive intact letters.
    """
    if config.get('phoneme_type', 'espeak') != 'text':
        return text
    phones = config.get('phoneme_id_map')
    if not isinstance(phones, dict) or not phones:
        raise ValueError('The selected Piper text model has no phoneme inventory.')

    def supported(value):
        for char in unicodedata.normalize('NFD', value):
            ids = phones.get(char)
            if (not isinstance(ids, list) or not ids
                    or any(type(i) is not int or i < 0 for i in ids)):
                return False
        return True

    text = unicodedata.normalize('NFC', text)
    # Piper reserves these inventory entries for PAD/BOS/EOS, not speech.
    if any(char in text for char in '_^$'):
        raise ValueError('The selected text model cannot read reserved Piper sequence symbols. '
                         'Spell them out or select a compatible voice.')
    # The inventory contains NFD pieces of ї and й and the acute token, but
    # their presence alone does not make an unattached mark valid input.
    # NFC consumes valid letter pairs but also composes non-Ukrainian ӑ/ӓ.
    # Inspect the NFD pieces; only Ukrainian ї/й may contain these marks.
    for index, char in enumerate(text):
        pieces = unicodedata.normalize('NFD', char)
        if ((char not in 'їЇйЙ' and ('\u0306' in pieces or '\u0308' in pieces))
                or (char == _ACUTE and (index == 0 or text[index - 1].lower() not in _LETTERS))):
            raise ValueError('Put Ukrainian combining marks only on their supported letters.')
    for word in _marked_ukrainian_words(text):
        _marked_word_parts(word)
    prepared = []
    for char in text:
        # Do not let a newline split one request into multiple CLI records.
        if char in '\r\n\t' or (char.isspace() and unicodedata.category(char) != 'Cc'):
            candidate = ' '
        elif char.lower() in 'абвгґдеєжзиіїйклмнопрстуфхцчшщьюя' and not supported(char):
            candidate = char.lower()
        elif char in '’ʼ' and not supported(char):
            candidate = "'"
        else:
            candidate = char
        if (unicodedata.category(candidate) in ('Cc', 'Cs') or not supported(candidate)):
            raise ValueError('The selected Piper text model cannot read part of this text. '
                             'Spell out unsupported numbers or select a compatible voice or language.')
        prepared.append(candidate)
    return ''.join(prepared)


def prepare_ukrainian_piper_request(text, config, *, cli):
    """Admit explicit stress only on a front end with a defined stress route."""
    prepared = _canonical_ukrainian_stress_spelling(prepare_ukrainian_text_inventory(text, config))
    words = _marked_ukrainian_words(prepared)
    if not words:
        return prepared
    for word in words:
        _marked_word_parts(word)
    kind = config.get('phoneme_type', 'espeak')
    if kind == 'text':
        return prepared
    if kind != 'espeak':
        raise ValueError('The selected Piper phoneme type does not support explicit Ukrainian stress.')
    if cli != 'python-module':
        raise ValueError('Explicit Ukrainian stress with eSpeak requires the reviewed Python-module Piper runtime.')
    return prepared


def _offline_audit(event, args):
    if event in {'socket.connect', 'socket.connect_ex', 'socket.bind', 'socket.getaddrinfo',
                 'socket.gethostbyname', 'socket.gethostbyname_ex', 'socket.gethostbyaddr',
                 'socket.getnameinfo', 'socket.sendto', 'socket.sendmsg',
                 'subprocess.Popen', 'os.system', 'os.exec', 'os.posix_spawn', 'os.spawn',
                 'os.fork', 'os.forkpty', 'os.startfile', 'os.startfile/2'}:
        raise PermissionError('Network or child process disabled in the local Piper worker.')


def main():
    root = Path.cwd().resolve()
    sys.path[:] = [entry for entry in sys.path if entry and Path(entry).resolve().is_relative_to(root)]
    sys.addaudithook(_offline_audit)
    import onnxruntime
    onnxruntime.disable_telemetry_events()

    language = sys.argv.pop(1)
    if language.lower().replace('_', '-').split('-')[0] == 'uk':
        text = _canonical_ukrainian_stress_spelling(sys.stdin.read())
        if _marked_ukrainian_words(text):
            config = _read_stress_config(sys.argv[1:])

            phonemizer = None

            def phonemize(locale, word):
                nonlocal phonemizer
                # Text models must not even initialize eSpeak.
                from piper.phonemize_espeak import EspeakPhonemizer
                if phonemizer is None:
                    phonemizer = EspeakPhonemizer()
                return phonemizer.phonemize(locale, word)

            text = prepare_ukrainian_stress(text, config, phonemize)
        sys.stdin = StringIO(text)
    runpy.run_module('piper', run_name='__main__')


if __name__ == '__main__':
    main()
