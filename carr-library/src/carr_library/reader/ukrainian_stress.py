"""Reviewed offline lexical stress for the existing Windows KX-47 runtime."""
import json
import re

from ..audio.engines import _cancelled, _run
from ..audio.jobs import checked_directory
from ..audio.model_manifest import digest_file, local_path, offline_environment


MAX_STRESS_TEXT_CHARACTERS = 24_000
ACUTE = '\u0301'
VOWELS = 'аеєиіїоуюяАЕЄИІЇОУЮЯ'
WORD = re.compile(r"[А-Яа-яІіЇїЄєҐґ́]+(?:['’ʼ-][А-Яа-яІіЇїЄєҐґ́]+)*")
PACKAGE = 'ukrainian_word_stress'
FILES = {
    '__init__.py': '38b2b19d9c98d3db2d167fe619aa15135ad0a5cf829679bc5865c94cbb7b50df',
    'stressify_.py': 'd487c7d25b54672f4a03591cdd0348df50fe12e63438d58746e646b4436c96ef',
    'mutable_text.py': 'b8f2383de85f342edf050cd934b12c7e7bb494e33d12c3a069dc3d5f9c5c62f8',
    'tags.py': 'c6fa417e9864f79ed5783fbe94d0a1c9bbc748a83fbe27ce5e391af72f41c98a',
    'version.py': '5f26eddac90165a98630d94bb8e5f5206fa1e2e231a940c600ef0c2065ab25a7',
    'data/stress.trie': 'c84b7add428b9fc1698b3abdac5a13f53361114d687eaa9b5e6116f1ca4fbbec',
}
NATIVE = 'marisa_trie.cp314-win_amd64.pyd'
NATIVE_SHA256 = '244e2190abdba5a497d62d1862bd5c53d1cfe3a4d9950e3e2a3e060c160bb1f0'


_WORKER = r'''
import json
import re
import sys

def offline(event, args):
    if event.startswith('socket.') or event in ('subprocess.Popen', 'os.system'):
        raise PermissionError('Lexical stress uses reviewed local files only.')

sys.addaudithook(offline)
site, pattern = sys.argv[1:]
sys.path.insert(0, site)
from ukrainian_word_stress import Disambiguation, OnAmbiguity, Stressifier, StressSymbol

dictionary = Stressifier(stress_symbol=StressSymbol.CombiningAcuteAccent,
    disambiguation=Disambiguation.Dictionary, on_ambiguity=OnAmbiguity.Skip)
text = json.load(sys.stdin)

def process(match):
    word = match.group()
    return word if '\u0301' in word else dictionary(word)

sys.stdout.buffer.write(json.dumps(re.sub(pattern, process, text), ensure_ascii=False).encode('utf-8'))
'''


def _checked_source(text, *, require_content=False):
    if (type(text) is not str or len(text) > MAX_STRESS_TEXT_CHARACTERS
            or '\x00' in text or require_content and not text.strip()):
        raise ValueError('Choose valid reading text of up to 24,000 characters to review Ukrainian stress.')
    try:
        text.encode('utf-8')
    except UnicodeError as exc:
        raise ValueError('Ukrainian stress requires valid Unicode source text.') from exc
    return text


def validate_stress_result(original, proposed):
    """Admit inserted stress marks, preserving already stressed source words."""
    _checked_source(original)
    if type(proposed) is not str or len(proposed) > 2 * len(original):
        raise ValueError('The Ukrainian stress worker returned an invalid suggestion.')
    # Match the worker policy: a token containing an explicit stress mark is
    # returned unchanged, including hyphenated and apostrophized words.
    protected = iter((match.start(), match.end()) for match in WORD.finditer(original)
                     if ACUTE in match.group())
    word = next(protected, None)
    position = 0
    for index, char in enumerate(proposed):
        if position < len(original) and char == original[position]:
            position += 1
        elif (char != ACUTE or not index or proposed[index - 1] not in VOWELS
              or (position < len(original) and original[position] == ACUTE)):
            raise ValueError('The Ukrainian stress suggestion changed original characters.')
        else:
            # position is the source offset immediately after the vowel.
            while word is not None and word[1] < position:
                word = next(protected, None)
            if word is not None and word[0] < position <= word[1]:
                raise ValueError('The Ukrainian stress suggestion changed an already stressed word.')
    if position != len(original):
        raise ValueError('The Ukrainian stress suggestion removed original characters.')
    return proposed


def suggest_ukrainian_stress(root, text, *, cancelled=lambda: False):
    """Use ukrainian-word-stress 2.1.0 in dictionary mode with ambiguous words skipped."""
    _cancelled(cancelled)
    _checked_source(text, require_content=True)
    # Tokens containing an explicit stress mark are unchanged by the worker.
    # This includes a combining acute on non-Cyrillic text matched in isolation.
    if not any(ACUTE not in match.group() for match in WORD.finditer(text)):
        _cancelled(cancelled)
        return text
    root = checked_directory(local_path(root))
    executable = local_path(root / '.venv-host' / 'Scripts' / 'python.exe')
    packages = checked_directory(local_path(root / '.venv-host' / 'Lib' / 'site-packages'))
    inventory = {f'{PACKAGE}/{name}': digest for name, digest in FILES.items()}
    inventory[NATIVE] = NATIVE_SHA256

    def verify():
        for relative, expected in inventory.items():
            path = local_path(packages / relative)
            if digest_file(path, cancelled=cancelled, max_bytes=16 * 1024**2) != expected:
                raise ValueError('Choose the KX-47 runtime with the reviewed Ukrainian stress dictionary.')

    verify()
    raw = _run([executable, '-I', '-S', '-B', '-X', 'utf8', '-c', _WORKER, packages, WORD.pattern],
               data=json.dumps(text, ensure_ascii=False).encode('utf-8'), env=offline_environment(),
               timeout=25, cancelled=cancelled)
    verify()
    _cancelled(cancelled)
    # One JSON string: even ASCII escapes use at most twelve bytes per
    # source code point (including an optional inserted combining mark).
    # Reject oversized replies before JSON parsing, not just after decoding.
    if type(raw) is not bytes or not 0 < len(raw) <= 12 * len(text) + 2:
        raise ValueError('The Ukrainian stress worker returned an oversized or invalid response.')
    if not raw.lstrip(b' \t\r\n').startswith(b'"'):
        raise ValueError('The Ukrainian stress worker returned an unreadable suggestion.')
    try:
        result = json.loads(raw.decode('utf-8'))
    except (UnicodeError, ValueError, RecursionError) as exc:
        raise ValueError('The Ukrainian stress worker returned an unreadable suggestion.') from exc
    result = validate_stress_result(text, result)
    _cancelled(cancelled)
    return result
