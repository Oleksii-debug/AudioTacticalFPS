"""Run one local Python Piper request and honor explicit Ukrainian stress."""
from io import StringIO
import json
from pathlib import Path
import re
import runpy
import sys
import unicodedata


_ACUTE = '\u0301'
_ACUTE_ALIAS = '\u0341'  # Canonical equivalent of U+0301, not a second stress mark.
_UKRAINIAN = frozenset('абвгґдеєжзиіїйклмнопрстуфхцчшщьюя')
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


def _canonical_acute_aliases(part):
    """Normalize U+0341 on Ukrainian clusters, not foreign accents or raw IPA."""
    if _ACUTE_ALIAS not in part:
        return part
    result = []
    index = 0
    while index < len(part):
        start = index
        base = part[index]
        if not unicodedata.category(base).startswith('M'):
            index += 1
        marks_start = index
        while index < len(part) and unicodedata.category(part[index]).startswith('M'):
            index += 1
        marks = part[marks_start:index]
        previous = part[start - 1] if start else ''
        following = part[index] if index < len(part) else ''
        ukrainian = (base.lower() in _UKRAINIAN
                      or (base in "’ʼ'" and previous.lower() in _UKRAINIAN)
                      or (following.lower() in _UKRAINIAN and not base.isalnum()
                          and unicodedata.category(base) != 'Pc'))
        if _ACUTE_ALIAS in marks and ukrainian:
            if any(mark not in (_ACUTE, _ACUTE_ALIAS, '\u0306', '\u0308') for mark in marks):
                raise ValueError('Put Ukrainian combining marks only on their supported letters.')
            marks = marks.replace(_ACUTE_ALIAS, _ACUTE)
        result.append(part[start:marks_start] + marks)
    return ''.join(result)


def _canonical_ukrainian_stress_spelling(text):
    if _ACUTE not in text and _ACUTE_ALIAS not in text:
        return text

    def marked_word(match):
        word = match.group()
        if _ACUTE not in word:
            return word
        word = _UKRAINIAN_LETTER_PAIR.sub(
            lambda pair: unicodedata.normalize('NFC', pair.group()), word)
        # Do not let an unattached breve or diaeresis split a marked word
        # into partial matches that could receive the wrong vowel stress.
        if '\u0306' in word or '\u0308' in word:
            raise ValueError('Put Ukrainian combining marks only on their supported letters.')
        return word

    parts = _PHONEME_BLOCK.split(text)
    for index in range(0, len(parts), 2):
        parts[index] = _DECOMPOSED_WORD.sub(marked_word, _canonical_acute_aliases(parts[index]))
        # Refuse partial conversion next to an unsupported combining mark or
        # a mixed-script/alphanumeric token; do not send a word fragment to IPA.
        part = parts[index]
        for match in _WORD.finditer(part):
            if _ACUTE not in match.group():
                continue
            start, end = match.span()
            def continues_word(position, step):
                # Apostrophes may delimit a quotation, but must not hide a
                # mixed-script token. Skip them to inspect the adjoining text.
                while 0 <= position < len(part) and part[position] in "’ʼ'":
                    position += step
                if not 0 <= position < len(part):
                    return False
                char = part[position]
                category = unicodedata.category(char)
                return (char.isalnum() or category == 'Pc' or category.startswith('M')
                        or char in '\u00ad\u200c\u200d')

            if continues_word(start - 1, -1) or continues_word(end, 1):
                raise ValueError('Explicit stress requires a complete Ukrainian word.')
    return ''.join(parts)


def _marked_word_parts(word):
    before, _, after = word.partition(_ACUTE)
    if not before or _ACUTE in after or before[-1].lower() not in _LETTERS:
        raise ValueError('Put one Ukrainian stress mark immediately after its vowel.')
    return before, after


def apply_ukrainian_stress(text, phonemize, *, phoneme_id_map=None, num_symbols=None):
    """Feed explicit stress to Piper as IPA while preserving the other phones."""
    text = _canonical_ukrainian_stress_spelling(text)
    reserved_ids = (_sequence_control_ids(phoneme_id_map, num_symbols, 'eSpeak')
                    if phoneme_id_map is not None else set())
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
               or phone in '[]_^$' or unicodedata.category(phone) in ('Cc', 'Cs')
               for phone in phones[0]):
            raise ValueError('The local phonemizer split or returned invalid phones for the marked Ukrainian word.')
        unmarked = [phone for phone in phones[0] if phone not in _STRESS]
        positions = [index for index, phone in enumerate(unmarked) if phone in _VOWELS]
        syllables = sum(char.lower() in _LETTERS for char in plain)
        if len(positions) != syllables:
            raise ValueError('The local phonemizer could not map the marked Ukrainian vowel.')
        index = sum(char.lower() in _LETTERS for char in before) - 1
        unmarked.insert(positions[index], 'ˈ')
        if phoneme_id_map is not None:
            # Piper may omit phones absent from the model's inventory. Never
            # publish a rewritten marked word after silently losing its stress
            # or any of its generated phones.
            for phone in unmarked:
                ids = phoneme_id_map.get(phone)
                if (not isinstance(ids, list) or not ids
                        or any(type(value) is not int or value < 0 or value in reserved_ids
                               or (num_symbols is not None and value >= num_symbols) for value in ids)):
                    raise ValueError('The selected Piper eSpeak model cannot represent the marked Ukrainian word. '
                                     'Choose a compatible voice.')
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


def _valid_text_phone_ids(ids, num_symbols, reserved_ids):
    return (isinstance(ids, list) and bool(ids)
            and all(type(value) is int and value >= 0 and value not in reserved_ids
                    and (num_symbols is None or value < num_symbols) for value in ids))


def _sequence_control_ids(phones, num_symbols, kind):
    # Full model configs must carry PAD/BOS/EOS: Piper indexes them directly.
    # Preserve the existing map-only helper contract for synthetic callers.
    reserved_ids = set()
    for control in '_^$':
        if num_symbols is None and control not in phones:
            continue
        if not _valid_text_phone_ids(phones.get(control), num_symbols, ()):
            raise ValueError(f'The selected Piper {kind} model has invalid sequence control IDs.')
        reserved_ids.update(phones[control])
    return reserved_ids


def _text_model_limits(config, phones):
    num_symbols = config.get('num_symbols')
    if 'num_symbols' in config and (type(num_symbols) is not int or num_symbols <= 0):
        raise ValueError('The selected Piper text model has an invalid symbol count.')
    return num_symbols, _sequence_control_ids(phones, num_symbols, 'text')


def _espeak_model_limits(config):
    phone_ids = config.get('phoneme_id_map')
    if ('phoneme_id_map' in config or 'num_symbols' in config) and not isinstance(phone_ids, dict):
        raise ValueError('The selected Piper eSpeak model has an invalid phoneme inventory.')
    num_symbols = config.get('num_symbols')
    if 'num_symbols' in config and (type(num_symbols) is not int or num_symbols <= 0):
        raise ValueError('The selected Piper eSpeak model has an invalid symbol count.')
    return phone_ids, num_symbols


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
        if not isinstance(phone_ids, dict):
            raise ValueError('The selected Piper text model has no valid Ukrainian stress token.')
        num_symbols, reserved_ids = _text_model_limits(config, phone_ids)
        if not _valid_text_phone_ids(phone_ids.get(_ACUTE), num_symbols, reserved_ids):
            raise ValueError('The selected Piper text model has no valid Ukrainian stress token.')
        return text
    if kind == 'espeak':
        # The loaded production model declares phoneme_id_map. Keep the
        # map-free helper usable for isolated phonemizer contract tests.
        phone_ids, num_symbols = _espeak_model_limits(config)
        return apply_ukrainian_stress(text, phonemize, phoneme_id_map=phone_ids,
                                      num_symbols=num_symbols)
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

    num_symbols, reserved_ids = _text_model_limits(config, phones)

    def supported(value):
        for char in unicodedata.normalize('NFD', value):
            if char not in phones:
                return False
            if not _valid_text_phone_ids(phones[char], num_symbols, reserved_ids):
                raise ValueError('The selected Piper text model has invalid phoneme IDs. '
                                 'Choose a compatible voice.')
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
        # NFC also composes г/к plus acute into GJE/KJE. Piper subsequently
        # decomposes these again, so the inventory alone would admit a stress
        # token on a consonant. Reject both canonical spellings before synthesis.
        if ((char not in 'їЇйЙ' and ('\u0306' in pieces or '\u0308' in pieces))
                or (_ACUTE in pieces[1:] and pieces[0].lower() in 'бвгґджзйклмнпрстфхцчшщь')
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
    phone_ids, num_symbols = _espeak_model_limits(config)
    if phone_ids is not None:
        _sequence_control_ids(phone_ids, num_symbols, 'eSpeak')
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

            def phonemize(locale, word):
                # Piper 1.8's native eSpeak bridge is process-global. Reuse
                # the CLI's lazy instance and lock: initializing a separate
                # phonemizer here would initialize that bridge again later.
                # TEXT models never call this closure.
                from piper import voice as piper_voice
                with piper_voice._ESPEAK_PHONEMIZER_LOCK:
                    if piper_voice._ESPEAK_PHONEMIZER is None:
                        piper_voice._ESPEAK_PHONEMIZER = piper_voice.EspeakPhonemizer()
                    return piper_voice._ESPEAK_PHONEMIZER.phonemize(locale, word)

            text = prepare_ukrainian_stress(text, config, phonemize)
        sys.stdin = StringIO(text)
    runpy.run_module('piper', run_name='__main__')


if __name__ == '__main__':
    main()
