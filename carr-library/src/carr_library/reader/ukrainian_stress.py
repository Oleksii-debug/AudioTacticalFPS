"""Reviewed offline lexical stress for the existing Windows KX-47 runtime."""
import json
import re
import unicodedata

from ..audio.engines import _cancelled, _run
from ..audio.jobs import checked_directory
from ..audio.model_manifest import digest_file, local_path, offline_environment


ACUTE = '\u0301'
VOWELS = 'аеєиіїоуюяАЕЄИІЇОУЮЯ'
# Keep combining marks inside the complete lexical token, including decomposed ї/й.
# Reject attached foreign letters, numbers, underscores and mixed compounds.
WORD = re.compile(r"(?<![\w\u0300-\u036f])(?<![\w\u0300-\u036f]['’ʼ-])[\u0300-\u036f]*[А-ЩЬЮЯа-щьюяІіЇїЄєҐґ][А-ЩЬЮЯа-щьюяІіЇїЄєҐґ\u0300-\u036f]*(?:['’ʼ-][А-ЩЬЮЯа-щьюяІіЇїЄєҐґ\u0300-\u036f]+)*(?![\w\u0300-\u036f]|['’ʼ-][\w\u0300-\u036f])")
_DECOMPOSED = re.compile(r'[Іі]\u0308|[Ии]\u0306')
def _opaque_mark(char):
    category = unicodedata.category(char)
    # A newer dictionary runtime may recognize a mark that the host does not.
    # An unassigned codepoint is never a proven lexical separator.
    return category.startswith('M') or category == 'Cn'


def _lexical_shadow(text):
    # All Unicode mark categories belong to the same lexical boundary.
    # A one-codepoint sentinel preserves every original source offset.
    return ''.join('\u0300' if _opaque_mark(char) else char
                   for char in text)


def _has_marks(text):
    return any(_opaque_mark(char) for char in text)


def _worker_input(text):
    # Preserve the old string wire for ordinary text. On UCD skew, carry the
    # host's unknown positions so a newer worker cannot treat them as separators.
    opaque = [index for index, char in enumerate(text)
              if unicodedata.category(char) == 'Cn']
    payload = {'text': text, 'opaque': opaque} if opaque else text
    return json.dumps(payload, ensure_ascii=False).encode('utf-8')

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
import unicodedata

def offline(event, args):
    if event.startswith('socket.') or event in ('subprocess.Popen', 'os.system'):
        raise PermissionError('Lexical stress uses reviewed local files only.')

sys.addaudithook(offline)
site, pattern = sys.argv[1:]
sys.path.insert(0, site)
from ukrainian_word_stress import Disambiguation, OnAmbiguity, Stressifier, StressSymbol

dictionary = Stressifier(stress_symbol=StressSymbol.CombiningAcuteAccent,
    disambiguation=Disambiguation.Dictionary, on_ambiguity=OnAmbiguity.Skip)
payload = json.load(sys.stdin)
if isinstance(payload, str):
    text, opaque = payload, set()
else:
    text, opaque = payload['text'], set(payload['opaque'])
opaque.update(index for index, char in enumerate(text)
              if unicodedata.category(char) == 'Cn')

def process(match):
    word = text[match.start():match.end()]
    if '\u0301' in word or any(index in opaque for index in range(match.start(), match.end())):
        return word
    # Compose only the two Ukrainian letter pairs, not the retained source.
    parts = re.findall(r'[Іі]\u0308|[Ии]\u0306|.', word)
    canonical = ''.join(unicodedata.normalize('NFC', part) for part in parts)
    if any(unicodedata.category(char).startswith('M') for char in canonical):
        return word  # Unqualified combining spelling: never analyze fragments.
    result = dictionary(canonical)
    if canonical == word:
        return result
    # Map the dictionary's insertions back onto the exact original spelling.
    # Any substitution, removal or surplus mark is rejected by this mapping.
    output, index = [], 0
    for part in parts:
        letter = unicodedata.normalize('NFC', part)
        if result[index:index + 1] != letter:
            raise ValueError('Lexical stress changed a canonical letter.')
        output.append(part)
        index += 1
        if result[index:index + 1] == '\u0301':
            output.append('\u0301')
            index += 1
    if index != len(result):
        raise ValueError('Lexical stress returned an invalid canonical word.')
    return ''.join(output)

# Match on a same-length lexical shadow, but emit only original slices.
shadow = ''.join('\u0300' if index in opaque or unicodedata.category(char).startswith('M') else char
                 for index, char in enumerate(text))
output, offset = [], 0
for match in re.finditer(pattern, shadow):
    output.extend((text[offset:match.start()], process(match)))
    offset = match.end()
output.append(text[offset:])
sys.stdout.buffer.write(json.dumps(''.join(output), ensure_ascii=False).encode('utf-8'))
'''


def validate_stress_result(original, proposed):
    """Admit inserted stress marks, preserving already stressed source words."""
    if not isinstance(proposed, str) or len(proposed) > 2 * len(original):
        raise ValueError('The Ukrainian stress worker returned an invalid suggestion.')
    # Match the worker policy: a token containing an explicit stress mark is
    # returned unchanged, including hyphenated and apostrophized words.
    # Unsupported combining spellings also remain intact; known ї/й pairs
    # are eligible and an accent may follow the complete decomposed ї.
    words = iter((match.start(), match.end(),
                  _has_marks(_DECOMPOSED.sub('', original[match.start():match.end()])))
                 for match in WORD.finditer(_lexical_shadow(original)))
    word = next(words, None)
    position = 0
    for index, char in enumerate(proposed):
        if position < len(original) and char == original[position]:
            position += 1
        elif (char != ACUTE or not index
              or not (proposed[index - 1] in VOWELS or
                      proposed[index - 2:index] in ('і\u0308', 'І\u0308'))
              or (position < len(original) and _has_marks(original[position]))):
            raise ValueError('The Ukrainian stress suggestion changed original characters.')
        else:
            # position is the source offset immediately after the vowel.
            while word is not None and word[1] < position:
                word = next(words, None)
            if word is None or not word[0] < position <= word[1]:
                raise ValueError('The Ukrainian stress suggestion changed text outside a complete Ukrainian word.')
            if word[2]:
                raise ValueError('The Ukrainian stress suggestion changed an already stressed word or an unsupported combining spelling.')
    if position != len(original):
        raise ValueError('The Ukrainian stress suggestion removed original characters.')
    return proposed


def suggest_ukrainian_stress(root, text, *, cancelled=lambda: False):
    """Use ukrainian-word-stress 2.1.0 in dictionary mode with ambiguous words skipped."""
    _cancelled(cancelled)
    if not isinstance(text, str) or not text.strip() or len(text) > 24000 or '\x00' in text:
        raise ValueError('Choose nonempty reading text of up to 24,000 characters to review Ukrainian stress.')
    if not WORD.search(_lexical_shadow(text)):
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
               data=_worker_input(text), env=offline_environment(),
               timeout=25, cancelled=cancelled)
    verify()
    _cancelled(cancelled)
    try:
        result = json.loads(raw.decode('utf-8'))
    except (UnicodeError, ValueError) as exc:
        raise ValueError('The Ukrainian stress worker returned an unreadable suggestion.') from exc
    return validate_stress_result(text, result)
