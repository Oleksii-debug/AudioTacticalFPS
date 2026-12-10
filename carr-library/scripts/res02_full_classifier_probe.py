"""Original #3061 classifier oracle, callable against an admitted installed package.

The 158 assertions and held-out texts remain unchanged. The caller supplies only
installed package / frozen fixture locations; no checkout enters sys.path.
"""
import hashlib
import importlib.metadata as md
import json
from pathlib import Path
import sys
import importlib.util



def digest(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def deny_network(event, args):
    if event in {'socket.connect', 'socket.getaddrinfo', 'socket.gethostbyname',
                 'socket.gethostbyaddr', 'socket.sendto'}:
        raise RuntimeError('Network forbidden during diagnostic inference')


def main(package_root, historical_path):
    sys.addaudithook(deny_network)
    from carr_library.reader import language_routing as routing
    assert importlib.util.find_spec('langid') is None, 'legacy component must be absent'
    inventory = json.loads((package_root / 'extract/ocr-language-detector.json').read_text('utf-8'))
    dist = md.distribution('py3langid')
    assert dist.version == inventory['version'] == '0.4.0'
    assert md.version('numpy') == '2.3.5'
    for name, pin in inventory['files'].items():
        data = dist.locate_file(name).read_bytes()
        assert len(data) == pin['size'] and hashlib.sha256(data).hexdigest() == pin['sha256'], name
    from py3langid import langid
    assert Path(langid.__file__).resolve() == Path(dist.locate_file('py3langid/langid.py')).resolve()
    assert Path(routing.__file__).resolve() == package_root / 'reader/language_routing.py'
    model = Path(dist.locate_file('py3langid/data/model.npz.xz')).resolve()
    raw = langid.LanguageIdentifier.from_model_file(model, norm_probs=False)
    normalized = langid.LanguageIdentifier.from_model_file(model, norm_probs=True, min_confidence=.85)
    print(json.dumps({'model_sha256': inventory['files']['py3langid/data/model.npz.xz']['sha256'],
                      'routing_sha256': hashlib.sha256(Path(routing.__file__).read_bytes()).hexdigest(),
                      'python': sys.version, 'numpy': md.version('numpy'), 'py3langid': dist.version}))
    historical = json.loads(historical_path.read_text('utf-8'))
    failures = []
    results = []
    def check(label, actual, expected):
        ok = actual == expected
        results.append(ok)
        if not ok:
            failures.append(label)
        print(json.dumps({'check': label, 'actual': actual, 'expected': expected, 'pass': ok},
                         ensure_ascii=True), flush=True)

    def evaluate(label, sample, expected):
        ranked = raw.rank(sample)
        probs = normalized.rank(sample)
        observed = routing.detect_language(sample)
        print(json.dumps({'sample': label, 'text': sample, 'raw_top': ranked[:3],
                          'normalized_top': probs[:3]}, ensure_ascii=True), flush=True)
        check(label + ' language', observed, expected)
        if expected is not None:
            default = 'en-US' if expected != 'en' else 'uk-UA'
            try:
                chosen = routing.resolve_detected_language(observed, default, {expected: object()})
            except ValueError as exc:
                chosen = str(exc)
            check(label + ' additional route', chosen, expected)
            try:
                routing.resolve_detected_language(observed, default, {})
            except ValueError as exc:
                check(label + ' missing route', 'language ' + expected in str(exc), True)
            else:
                check(label + ' missing route', False, True)

    # Exercise the actual production cache and reviewed fallback, without a test seam.
    # Historical clauses and held-out samples.
    for i, record in enumerate(historical['records']):
        source = record['mixed_source']
        check(f'historical {i} source hash', digest(source), record['source_sha256'])
        cursor = 0
        spans = record['expected']
        for j, (start, end, language) in enumerate(spans):
            while cursor < len(source) and source[cursor].isspace():
                cursor += 1
            check(f'historical {i}/{j} offset', cursor, start)
            evaluate(f'historical {i}/{j}', source[start:end], language)
            expected = (end - start, language) if j + 1 < len(spans) else None
            check(f'historical {i}/{j} prefix', routing.mixed_language_prefix(source[start:]), expected)
            # Independent oracle drives cursor so one failed decision does not hide later cases.
            cursor = end
        check(f'historical {i} end', cursor, len(source))
    # New held-out texts: do not tune the threshold on these results.
    holdouts = [
        ('uk', 'У понеділок Марія відкрила новий розділ і прочитала три сторінки.'),
        ('uk', 'На полиці стояли книжки, а біля вікна лежав старий записник.'),
        ('uk', 'Відстань між містами становила 42 кілометри, повідомив Андрій.'),
        ('en', 'At seven in the morning Helen opened the window and began reading.'),
        ('en', 'The chapter contains forty-two examples and several unusual names.'),
        ('en', 'A bookmark preserves the position even after restarting the application.'),
        ('pl', 'W poniedziałek Maria otworzyła książkę i przeczytała trzy strony.'),
        ('ru', 'В понедельник Мария открыла книгу и прочитала три страницы.'),
        ('sk', 'V pondelok Mária otvorila knihu a prečítala tri strany.'),
        (None, '42 Київ / Kyiv'),
    ]
    for i, (expected, sample) in enumerate(holdouts):
        evaluate(f'holdout {i}', sample, expected)
    assert routing._ranker.cache_info().currsize == 1
    print(json.dumps({'checks': len(results), 'passed': sum(results), 'failures': failures,
                      'candidate': 'verified FULL raw scores, unchanged reader threshold',
                      'production_fallback': True, 'acoustic_nvda': 'NOT_RUN'}, ensure_ascii=True), flush=True)
    if failures:
        raise AssertionError('Historical classifier assertions failed: ' + ', '.join(failures))
    return {'checks': len(results), 'passed': sum(results), 'failures': failures}
