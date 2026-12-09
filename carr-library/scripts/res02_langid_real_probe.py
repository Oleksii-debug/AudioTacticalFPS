"""Real pinned LangID smoke, not acoustic or native reader acceptance."""
import hashlib
import importlib.metadata
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

def deny_network(event, args):
    if event in {'socket.connect', 'socket.getaddrinfo', 'socket.gethostbyname',
                 'socket.gethostbyaddr', 'socket.sendto'}:
        raise RuntimeError('Network is forbidden during local inference')

sys.addaudithook(deny_network)
from carr_library.reader import language_routing as routing
from langid.langid import model

def require(condition, label):
    if not condition:
        raise AssertionError(label)
    print('PASS:', label, flush=True)

def digest(value):
    return hashlib.sha256(value.encode('utf-8')).hexdigest()

def verify_route(text, expected, default, routes, chosen):
    before = digest(text)
    observed = routing.detect_language(text)
    print(json.dumps({'sample': text, 'expected': expected, 'detected': observed}, ensure_ascii=True), flush=True)
    require(observed == expected, 'actual model language ' + expected)
    require(routing.resolve_language(text, default, routes) == chosen, 'exact route ' + expected)
    require(digest(text) == before, 'original Unicode digest unchanged')

require(importlib.metadata.version('langid') == '1.1.6', 'pinned LangID')
require(importlib.metadata.version('numpy') == '2.3.5', 'pinned NumPy')
require(Path(routing.__file__).resolve() == (ROOT / 'src/carr_library/reader/language_routing.py').resolve(), 'source import')
print(json.dumps({'python': sys.version, 'model_sha256': hashlib.sha256(model.encode('ascii') if isinstance(model, str) else model).hexdigest(),
                  'source_sha256': hashlib.sha256(Path(routing.__file__).read_bytes()).hexdigest()}), flush=True)
uk = [
    'Сьогодні ми читаємо українську книжку і зберігаємо точну позицію в тексті.',
    'На березі річки стояв старовинний за́мок, а на дверях висів новий замо́к.',
    'Олексій відкрив документ, додав закладку і прочитав наступний абзац українською мовою.',
]
en = [
    'The reader opens the original document and saves the exact reading position.',
    'We preserve the source text and choose an English voice for the following paragraph.',
    'The book is available for offline reading, and the previous sentence remains unchanged.',
]
for text in uk:
    verify_route(text, 'uk', 'en-US', {'uk': object()}, 'uk')
for text in en:
    verify_route(text, 'en', 'uk-UA', {'en': object()}, 'en')
require(routing.resolve_language(uk[0], 'uk-UA', {}) is None, 'matching default Ukrainian voice')
require(routing.resolve_language(en[0], 'en-US', {}) is None, 'matching default English voice')
for text, default, missing in [(uk[0], 'en-US', 'uk'), (en[0], 'uk-UA', 'en')]:
    try:
        routing.resolve_language(text, default, {})
    except ValueError as exc:
        require('No automatic reading voice is selected for language ' + missing in str(exc),
                'missing language is actionable: ' + missing)
    else:
        raise AssertionError('unassigned confident route was silently accepted')
require(routing.detect_language('42, Київ / Kyiv') is None, 'short mixed text remains ambiguous')
mixed = uk[0] + ' ' + en[0]
print(json.dumps({'mixed_sample': mixed, 'observed_language': routing.detect_language(mixed)}, ensure_ascii=True), flush=True)
require(routing._ranker.cache_info().currsize == 1, 'healthy actual model cached')
# The historical six monolingual samples are now reused in explicit, mixed
# clauses. This checks real classifier decisions and source offsets, not PCM.
MODEL_SHA256 = 'e2d675b6d0f511cbb5317b4770c9289754b7338dec97fce660ff09c91b3d95a7'
require(hashlib.sha256(model.encode('ascii') if isinstance(model, str) else model).hexdigest()
        == MODEL_SHA256, 'exact previously qualified model bytes')

def verify_mixed_sequence(clauses, languages, separators):
    # Compose the oracle independently from the router's regular expression.
    pieces = [clause.rstrip('.') for clause in clauses]
    source = ''
    expected = []
    for index, (piece, language) in enumerate(zip(pieces, languages)):
        start = len(source)
        if index < len(separators):
            separator = separators[index]
            source += piece + separator.rstrip()
            expected.append((start, len(source), language))
            source += separator[len(separator.rstrip()):]
        else:
            source += piece + '.'
            expected.append((start, len(source), language))
    before = digest(source)
    cursor = 0
    observed = []
    for index, (start, end, language) in enumerate(expected):
        while cursor < len(source) and source[cursor].isspace():
            cursor += 1
        require(cursor == start, 'exact resume start for clause ' + str(index))
        remaining = source[cursor:]
        if index < len(expected) - 1:
            result = routing.mixed_language_prefix(remaining)
            require(result == (end - start, language), 'actual mixed prefix ' + language)
            cursor += result[0]
        else:
            require(routing.mixed_language_prefix(remaining) is None,
                    'last monolingual clause has no mixed split')
            require(routing.detect_language(remaining) == language, 'actual final language ' + language)
            cursor = len(source)
        require(source[start:cursor] == source[start:end], 'exact retained clause bytes')
        default = 'en-US' if language == 'uk' else 'uk-UA'
        require(routing.resolve_detected_language(language, default, {language: object()}) == language,
                'explicit additional route ' + language)
        try:
            routing.resolve_detected_language(language, default, {})
        except ValueError as exc:
            require('No automatic reading voice is selected for language ' + language in str(exc),
                    'missing mixed route is actionable: ' + language)
        else:
            raise AssertionError('missing mixed route silently accepted')
        observed.append({'start': start, 'end': cursor, 'language': language})
    require(cursor == len(source) and digest(source) == before, 'complete unchanged source coverage')
    print(json.dumps({'mixed_source': source, 'source_sha256': before,
                      'expected': expected, 'observed': observed}, ensure_ascii=True), flush=True)

for separator in ('; ', ': ', ' — ', ' – '):
    verify_mixed_sequence((uk[0], en[0]), ('uk', 'en'), (separator,))
    verify_mixed_sequence((en[1], uk[1]), ('en', 'uk'), (separator,))
verify_mixed_sequence((uk[0], en[0], uk[2]), ('uk', 'en', 'uk'), ('; ', ' — '))
verify_mixed_sequence((en[0], uk[1], en[2]), ('en', 'uk', 'en'), (': ', ' – '))

print('PASS: real local LangID mixed-clause route smoke; acoustic, native playback and NVDA NOT_RUN', flush=True)
