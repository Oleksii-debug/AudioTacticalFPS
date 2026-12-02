"""Run one local Python Piper request and honor explicit Ukrainian stress."""
from io import StringIO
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


def apply_ukrainian_stress(text, phonemize):
    """Feed explicit stress to Piper as IPA while preserving the other phones."""
    def marked_word(match):
        word = match.group()
        if _ACUTE not in word:
            return word
        before, _, after = word.partition(_ACUTE)
        if not before or _ACUTE in after or before[-1].lower() not in _LETTERS:
            raise ValueError('Put one Ukrainian stress mark immediately after its vowel.')
        plain = before + after
        phones = phonemize('uk', plain)
        # EspeakPhonemizer without vowel clusters returns a list of sentences,
        # each containing individual Unicode code points (including diacritics).
        if (not isinstance(phones, (list, tuple)) or len(phones) != 1
                or not isinstance(phones[0], (list, tuple)) or not phones[0]):
            raise ValueError('The local phonemizer could not prepare the marked Ukrainian word.')
        if any(type(phone) is not str or len(phone) != 1 or phone.isspace()
               or phone in '[]' or unicodedata.category(phone) in ('Cc', 'Cs')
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
        text = sys.stdin.read()
        if _ACUTE in text:
            from piper.phonemize_espeak import EspeakPhonemizer
            text = apply_ukrainian_stress(text, EspeakPhonemizer().phonemize)
        sys.stdin = StringIO(text)
    runpy.run_module('piper', run_name='__main__')


if __name__ == '__main__':
    main()
