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
print('PASS: real local LangID route smoke; mixed sample is observation only; acoustic and NVDA NOT_RUN', flush=True)


# The old mixed sample was observation only. Here two clear clauses with no
# sentence break must each be identified by the real pinned classifier.
for first, first_lang, second, second_lang in ((uk[0], 'uk', en[0], 'en'), (en[0], 'en', uk[0], 'uk')):
    first = first.rstrip('.')
    for separator in ('; ', ': ', ' — ', ' – '):
        source = first + separator + second
        before = digest(source)
        observed = routing.mixed_language_prefix(source)
        expected = (len((first + separator).rstrip()), first_lang)
        print(json.dumps({'sample': source, 'expected': expected, 'observed': observed}, ensure_ascii=True), flush=True)
        require(observed == expected, 'actual mixed-clause source boundary ' + first_lang)
        end, language = observed
        require(routing.detect_language(source[end:].lstrip()) == second_lang, 'actual remaining language ' + second_lang)
        require(routing.resolve_detected_language(language, second_lang, {first_lang: object()}) == first_lang,
                'exact additional mixed route')
        require(digest(source) == before, 'mixed source unchanged')
        try:
            routing.resolve_detected_language(language, second_lang, {})
        except ValueError as exc:
            require('No automatic reading voice' in str(exc), 'missing confident mixed route refused')
        else:
            raise AssertionError('missing mixed route was accepted')
require(routing.mixed_language_prefix(uk[0].rstrip('.') + '; New York 42.') is None, 'short foreign name remains ambiguous')
print('PASS: real pinned EN/UK mixed clause classifier; synthetic boundary only, not acoustic or native UI acceptance', flush=True)
