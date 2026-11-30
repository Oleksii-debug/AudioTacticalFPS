"""Run one local Python Piper request and honor explicit Ukrainian stress."""
from io import StringIO
from pathlib import Path
import re
import runpy
import sys


_ACUTE = '\u0301'
_WORD = re.compile(r"[а-яіїєґ](?:[а-яіїєґ\u0301]|[’ʼ'](?=[а-яіїєґ]))*", re.IGNORECASE)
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
        if _ACUTE in after or before[-1].lower() not in _LETTERS:
            raise ValueError('Put one Ukrainian stress mark immediately after its vowel.')
        plain = before + after
        phones = phonemize('uk', plain)
        if len(phones) != 1:
            raise ValueError('The local phonemizer could not prepare the marked Ukrainian word.')
        unmarked = [phone for phone in phones[0] if phone not in _STRESS]
        if any(phone.isspace() or phone in '[]' for phone in unmarked):
            raise ValueError('The local phonemizer split the marked Ukrainian word.')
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
                 'socket.gethostbyname', 'socket.gethostbyname_ex', 'subprocess.Popen', 'os.system'}:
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
