"""Run the declared offline LangID model on synthetic reader material; source only."""
import argparse
import hashlib
import importlib
import json
from pathlib import Path
import platform
import sys
import tarfile
import tempfile
from unittest.mock import patch

LANGID_SHA256 = '044bcae1912dab85c33d8e98f2811b8f4ff1213e5e9a9e9510137b84da2cb293'
NUMPY_VERSION = '2.3.5'
UK = ('Сьогодні ми читаємо українську книжку. Автор описує давній замок, '
      'розповідає про життя мешканців міста і згадує події минулого. '
      'Наступний абзац містить пояснення, які потрібно уважно прочитати.')
EN = ('Today we are reading an English book. The author describes an ancient '
      'castle, tells the story of the people who live in the town, and recalls '
      'events from the past. The next paragraph contains an explanation.')
SAMPLES = (
    ('uk-prose', UK, 'uk'),
    ('uk-stress', 'В українському тексті ми розрізняємо слова за́мок і замо́к. '
     'Правильний наголос допомагає зрозуміти значення слова в реченні. '
     'Під час читання потрібно зберігати оригінальний текст автора.', 'uk'),
    ('uk-names-numbers', 'Олена та Андрій повернулися до Києва 24 серпня 2026 року. '
     'Вони відкрили бібліотеку, прочитали 42 сторінки та зберегли закладку '
     'для наступного заняття з української літератури.', 'uk'),
    ('en-prose', EN, 'en'),
    ('en-names-numbers', 'Elizabeth and James travelled to London on 24 August 2026. '
     'They visited the public library, read 42 pages, and saved a bookmark '
     'so that they could continue their reading the following morning.', 'en'),
    ('en-punctuation', 'When the reader pauses, the original paragraph must remain unchanged. '
     'The program should remember the position, preserve the selected voice, '
     'and allow the reader to resume the same sentence after a restart.', 'en'),
    ('uk-dominant-mixed', UK + ' The Old Castle, New York 42.', 'uk'),
    ('en-dominant-mixed', EN + ' Київ, за́мок, 42.', 'en'),
    ('slovak-prose', 'Dnes čítame slovenskú knihu o histórii mesta. Autor opisuje '
     'život obyvateľov a vysvetľuje význam jednotlivých udalostí. '
     'Po prestávke budeme pokračovať v čítaní ďalšej kapitoly.', 'sk'),
)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def extract_verified_source(archive, destination):
    if archive.stat().st_size > 4 * 1024 * 1024 or digest(archive) != LANGID_SHA256:
        raise ValueError('LangID source archive identity mismatch.')
    # Only the two exact regular Python files are copied; no general archive extraction.
    package = destination / 'langid'
    package.mkdir()
    with tarfile.open(archive, 'r:gz') as tar:
        for name in ('__init__.py', 'langid.py'):
            path = 'langid-1.1.6/langid/' + name
            matches = [member for member in tar.getmembers() if member.name == path]
            if len(matches) != 1 or not matches[0].isfile() or not 0 <= matches[0].size <= 8 * 1024 * 1024:
                raise ValueError('Unexpected LangID package member.')
            with tar.extractfile(matches[0]) as stream:
                data = stream.read(matches[0].size + 1)
            if len(data) != matches[0].size:
                raise ValueError('Incomplete LangID package member.')
            (package / name).write_bytes(data)
    return package


def run(archive, output, commit):
    import numpy as np
    if np.__version__ != NUMPY_VERSION:
        raise ValueError('The declared NumPy version is required.')
    source = Path(__file__).resolve().parents[1] / 'src'
    result = {'schema': 'res02-real-langid-source/1', 'commit': commit,
              'python': sys.version, 'platform': platform.platform(), 'numpy': np.__version__,
              'langid': '1.1.6', 'langid_archive_sha256': LANGID_SHA256,
              'cases': [], 'real_audio': 'NOT_RUN', 'nvda': 'NOT_RUN',
              'application_installation': 'NOT_RUN', 'release_build': 'NOT_RUN'}
    with tempfile.TemporaryDirectory(prefix='res02-langid-') as temporary:
        root = Path(temporary)
        package = extract_verified_source(archive, root)
        sys.path[:0] = [str(root), str(source)]
        from carr_library.reader import language_routing as routing
        backend = importlib.import_module('langid.langid')
        if Path(backend.__file__).resolve() != (package / 'langid.py').resolve():
            raise ValueError('Unexpected LangID source import.')
        if Path(routing.__file__).resolve() != (source / 'carr_library/reader/language_routing.py').resolve():
            raise ValueError('Unexpected reader source import.')
        result['routing_sha256'] = digest(Path(routing.__file__))
        result['langid_module_sha256'] = digest(Path(backend.__file__))
        model = backend.model
        result['model_sha256'] = hashlib.sha256(model.encode('ascii') if isinstance(model, str) else model).hexdigest()

        def check(name, expected, actual, **details):
            result['cases'].append(dict(name=name, expected=expected, actual=actual,
                                        status='PASS' if expected == actual else 'FAIL', **details))

        check('short-number-no-model', None, routing.detect_language('42, 2026!'))
        check('short-no-cache', 0, routing._ranker.cache_info().currsize)
        # A controlled constructor failure must not poison the actual model cache.
        with patch.object(backend.LanguageIdentifier, 'from_modelstring',
                          side_effect=RuntimeError('synthetic initialization failure')):
            try:
                routing.detect_language(UK)
            except ValueError as exc:
                blocked = ('could not initialize' in str(exc)
                           and isinstance(exc.__cause__, RuntimeError))
            else:
                blocked = False
        check('initialization-failure-status', True, blocked)
        check('failed-initialization-not-cached', 0, routing._ranker.cache_info().currsize)
        check('real-retry-after-failure', 'uk', routing.detect_language(UK))
        check('real-retry-cached', 1, routing._ranker.cache_info().currsize)
        ranker = routing._ranker()
        for name, sample, expected in SAMPLES:
            ranked = ranker(sample)
            actual = routing.detect_language(sample)
            check(name, expected, actual, candidates=len(ranked), top=ranked[0][0],
                  runner_up=ranked[1][0], margin=float(ranked[0][1] - ranked[1][1]))
        check('uk-explicit-default', None, routing.resolve_language(UK, 'uk-UA', {}))
        check('uk-assigned-route', 'uk', routing.resolve_language(UK, 'en-US', {'uk': object()}))
        check('en-assigned-route', 'en', routing.resolve_language(EN, 'uk-UA', {'en': object()}))
        try:
            routing.resolve_language(UK, 'en-US', {})
        except ValueError as exc:
            blocked = 'No automatic reading voice is selected for language uk' in str(exc)
        else:
            blocked = False
        check('missing-route-stops', True, blocked)
        check('successful-ranker-reused', 1, routing._ranker.cache_info().currsize)
        # Instantiate the real model but inject a failure at its rank boundary.
        # The next explicit request must construct a fresh real classifier.
        routing._ranker.cache_clear()
        calls = []

        def fail_rank(self, text):
            calls.append(text)
            raise RuntimeError('synthetic rank execution failure')

        with patch.object(backend.LanguageIdentifier, 'rank', fail_rank):
            failed_rank = routing._ranker()
            check('rank-failure-model-initialized', 1, routing._ranker.cache_info().currsize)
            try:
                routing.detect_language(UK)
            except ValueError as exc:
                blocked = ('could not analyze' in str(exc)
                           and isinstance(exc.__cause__, RuntimeError))
            else:
                blocked = False
            check('rank-failure-status', True, blocked)
            check('rank-failure-single-attempt', [UK], calls)
            check('failed-rank-not-cached', 0, routing._ranker.cache_info().currsize)
        check('real-retry-after-rank-failure', 'uk', routing.detect_language(UK))
        check('real-ranker-replaced', True, routing._ranker() is not failed_rank)
        check('real-retry-cached-after-rank-failure', 1, routing._ranker.cache_info().currsize)
        check('real-en-after-rank-failure', 'en', routing.detect_language(EN))
    result['passed'] = sum(case['status'] == 'PASS' for case in result['cases'])
    result['failed'] = len(result['cases']) - result['passed']
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    # Keep the UTF-8 artifact exact; redirected Windows stdout may use cp1252.
    print(json.dumps(result, ensure_ascii=True, indent=2))
    return 1 if result['failed'] else 0


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archive', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--commit', required=True)
    args = parser.parse_args()
    raise SystemExit(run(args.archive, args.output, args.commit))
