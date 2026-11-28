"""Real isolated CLI processes: cursors survive process exit and keep source scope.

Child imports come only from the product already imported by this test. An
installed-wheel run must not accidentally substitute checkout/src via PYTHONPATH.
"""
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

import carr_library
from bootstrap.vendor.cairn_extractors import hasher
from carr_library.application import LibraryApp


CHILD = r"""
import json
from pathlib import Path
import runpy
import sys
contract = json.loads(sys.argv[1])
sys.path[:0] = contract['roots']
import carr_library
from bootstrap.vendor.cairn_extractors import hasher
assert Path(carr_library.__file__).resolve() == Path(contract['product'])
assert Path(hasher.__file__).resolve() == Path(contract['hasher'])
sys.argv = ['carr_library', *sys.argv[2:]]
runpy.run_module('carr_library', run_name='__main__')
"""


def invoke(root, *arguments, expected=0):
    product = Path(carr_library.__file__).resolve()
    extractor = Path(hasher.__file__).resolve()
    contract = dict(product=str(product), hasher=str(extractor),
                    roots=list(dict.fromkeys((str(product.parent.parent),
                                              str(extractor.parents[3])))))
    environment = dict(os.environ)
    environment.pop('PYTHONPATH', None)
    result = subprocess.run(
        [sys.executable, '-I', '-B', '-X', 'utf8', '-c', CHILD,
         json.dumps(contract), '--data-dir', str(root), *map(str, arguments)],
        cwd=root.parent, env=environment, text=True, encoding='utf-8',
        capture_output=True, timeout=45)
    assert result.returncode == expected, (result.returncode, result.stdout, result.stderr)
    assert 'Traceback' not in result.stderr
    return result


def run_page(app, workspaces, *, cursor=None, query='Railway', **options):
    arguments = ['--search', query, '--search-pages']
    for workspace in workspaces:
        arguments.extend(('--workspace', workspace))
    for name, value in options.items():
        arguments.extend(('--' + name.replace('_', '-'), str(value)))
    if cursor is not None:
        arguments.extend(('--search-cursor', cursor))
    return json.loads(invoke(app.root, *arguments).stdout)


def collect(app, workspaces, **options):
    cursor, pages = None, []
    for _ in range(64):
        page = run_page(app, workspaces, cursor=cursor, **options)
        pages.append(page)
        assert type(page['complete']) is bool
        assert page['complete'] == (page['next_cursor'] is None)
        assert page['selected_libraries'] == len(workspaces)
        if page['complete']:
            return pages
        assert page['next_cursor'] != cursor, 'A successful page must make forward progress.'
        cursor = page['next_cursor']
    raise AssertionError('CLI continuation did not reach the finite corpus boundary.')


def test_isolated_cli_reopens_and_reaches_every_retained_source_segment(tmp_path):
    app = LibraryApp(tmp_path / 'private library Україна')
    workspace = app.create_workspace('Selected source')
    untouched = app.create_workspace('Unselected source')
    texts = [f'Railway evidence number {number:04d} — незмінний оригінал.' for number in range(205)]
    assert app.add_text(workspace, 'Real retained TXT', '\f'.join(texts))['state'] == 'complete'
    assert app.add_text(untouched, 'Must stay absent', 'Railway foreign scope.')['state'] == 'complete'
    before = {path.name: sha256(path.read_bytes()).hexdigest() for path in app.assets_dir.glob('*.txt')}
    pages = collect(app, [workspace], limit_per_library=37, search_page_sources=41)
    rows = [row for page in pages for group in page['libraries'] for row in group['results']]
    assert len(rows) == len({row['page'] for row in rows}) == 205
    assert {row['quote'] for row in rows} == set(texts)
    assert all(row['workspace'] == workspace and row['verified'] for row in rows)
    assert len(pages) >= 6 and all(page['scanned_segments'] <= 41 for page in pages)
    assert all('window' in page['ordering'] for page in pages)
    assert before == {path.name: sha256(path.read_bytes()).hexdigest() for path in app.assets_dir.glob('*.txt')}


def test_cli_pages_all_twenty_five_explicitly_selected_libraries(tmp_path):
    app = LibraryApp(tmp_path / 'many libraries')
    workspaces = []
    for number in range(25):
        workspace = app.create_workspace(f'Library {number:02d}')
        workspaces.append(workspace)
        assert app.add_text(workspace, f'Source {number}', f'Railway in library {number}.')['state'] == 'complete'
    order = workspaces[::2] + workspaces[1::2]
    pages = collect(app, order, search_library_budget=7, limit_per_library=3)
    groups = [group for page in pages for group in page['libraries']]
    assert [group['id'] for group in groups] == order
    assert all(len(group['results']) == 1 for group in groups)
    assert all(page['scanned_libraries'] <= 7 for page in pages)


def test_cli_empty_window_is_continuable_and_never_false_completion(tmp_path):
    app = LibraryApp(tmp_path / 'sparse')
    workspace = app.create_workspace('Sparse source')
    assert app.add_text(workspace, 'Sparse', 'Unrelated one.\fUnrelated two.\fRailway at the end.')['state'] == 'complete'
    pages = collect(app, [workspace], search_page_sources=1)
    assert not pages[0]['complete'] and not pages[0]['libraries'][0]['results']
    assert not pages[1]['complete'] and not pages[1]['libraries'][0]['results']
    rows = [row for page in pages for group in page['libraries'] for row in group['results']]
    assert [row['quote'] for row in rows] == ['Railway at the end.']


def test_cli_continuation_refuses_changed_query_without_partial_json(tmp_path):
    app = LibraryApp(tmp_path / 'bound')
    workspace = app.create_workspace('Bound source')
    assert app.add_text(workspace, 'Bound', 'Railway first.\fRailway second.')['state'] == 'complete'
    first = run_page(app, [workspace], limit_per_library=1)
    assert first['next_cursor']
    refused = invoke(app.root, '--search', 'different', '--workspace', workspace,
        '--search-cursor', first['next_cursor'], expected=1)
    assert not refused.stdout.strip()
    assert 'start a new search' in refused.stderr.lower()
    retried = run_page(app, [workspace], cursor=first['next_cursor'], limit_per_library=1)
    assert retried['libraries'][0]['results'][0]['quote'] == 'Railway second.'


@pytest.mark.parametrize('options', [
    ('--search-pages',),
    ('--search-cursor', 'untrusted-token'),
    ('--search-page-sources', '2'),
    ('--search-library-budget', '1'),
], ids=['paging', 'cursor', 'source-budget', 'library-budget'])
def test_paging_flags_without_search_create_no_library(tmp_path, options):
    root = tmp_path / 'must remain absent'
    result = invoke(root, *options, expected=2)
    assert 'require --search' in result.stderr
    assert not root.exists()


@pytest.mark.parametrize('arguments', (
    ('--semantic-index-status',),
    ('--index-semantic', '--workspace', 'one', '--workspace', 'two'),
    ('--search', 'query', '--search-mode', 'indexed', '--workspace', 'one', '--search-pages'),
    ('--search', 'query', '--search-mode', 'indexed', '--workspace', 'one', '--search-cursor', 'foreign'),
    ('--semantic-index-status', '--workspace', 'one', '--index-max-batches', '1'),
    ('--list-libraries', '--collection', 'foreign'),
))
def test_semantic_cli_refuses_ambiguous_scope_or_page_options_before_opening_data(tmp_path, arguments):
    root = tmp_path / 'must remain absent'
    result = invoke(root, *arguments, expected=2)
    assert not root.exists() and not result.stdout.strip()


@pytest.mark.parametrize('operation', ('status', 'build', 'search'))
def test_actual_isolated_semantic_cli_distinguishes_absent_index_and_missing_model(tmp_path, operation):
    app = LibraryApp(tmp_path / 'model-unconfigured')
    workspace = app.create_workspace('Точний scope')
    assert app.add_text(workspace, 'Source', 'Railway source text.')['state'] == 'complete'
    # Literal search returns the exact matched span, not the surrounding sentence.
    assert app.search(workspace, 'Railway')[0].quote == 'Railway'
    arguments = {'status': ('--semantic-index-status',),
                 'build': ('--index-semantic',),
                 'search': ('--search', 'Railway', '--search-mode', 'indexed')}[operation]
    result = invoke(app.root, *arguments, '--workspace', workspace,
                    expected=0 if operation == 'status' else 1)
    if operation == 'status':
        value = json.loads(result.stdout)
        assert value['state'] == 'absent' and value['indexed_windows'] == 0
    else:
        assert not result.stdout.strip()
        assert 'verified local model' in result.stderr
    assert app.search(workspace, 'Railway')[0].quote == 'Railway'
    assert app.search(workspace, 'Railway source text.')[0].quote == 'Railway source text.'


def test_semantic_cli_cancellation_restores_prior_signal_owner_and_does_not_publish_json(monkeypatch, capsys):
    import signal
    from types import SimpleNamespace
    from carr_library import __main__ as command
    from carr_library.operations import ResourceCancelled
    previous = signal.getsignal(signal.SIGINT)
    args = SimpleNamespace(workspaces=['selected'], collection=None, title=None, author=None,
        language=None, edition=None, semantic_index_status=False, index_semantic=True,
        index_batch_windows=128, index_max_batches=10000, index_timeout=3600.0)
    captured = []
    def build(workspace, *, cancelled, **options):
        assert workspace == 'selected' and not cancelled()
        handler = signal.getsignal(signal.SIGINT)
        assert callable(handler) and handler is not previous
        handler(signal.SIGINT, None)
        assert cancelled()
        captured.append(options)
        raise ResourceCancelled('Actual cooperative admission refusal after Ctrl+C.')
    app = SimpleNamespace(semantic_ranker=object(), semantic_notice='', index_semantic=build)
    assert command._run_semantic_operation(app, args) == 130
    assert signal.getsignal(signal.SIGINT) is previous
    result = capsys.readouterr()
    assert not result.out and 'cancelled' in result.err
    assert captured[0] == {'collection': None, 'title': None, 'author': None,
        'language': None, 'edition': None, 'batch_windows': 128, 'max_batches': 10000, 'timeout': 3600.0}


def test_semantic_cli_does_not_claim_cancellation_for_a_real_deadline_or_error(capsys):
    import signal
    from types import SimpleNamespace
    from carr_library import __main__ as command
    previous = signal.getsignal(signal.SIGINT)
    args = SimpleNamespace(workspaces=['selected'], collection=None, title=None, author=None,
        language=None, edition=None, semantic_index_status=True, index_semantic=False)
    error = TimeoutError('Actual operation deadline.')
    def status(*args, **kwargs):
        raise error
    with pytest.raises(TimeoutError) as caught:
        command._run_semantic_operation(SimpleNamespace(semantic_index_status=status), args)
    assert caught.value is error and signal.getsignal(signal.SIGINT) is previous
    assert not capsys.readouterr().out


CORPUS_CHILD = r"""
import importlib.util
import json
from pathlib import Path
import runpy
import sys
from hashlib import sha256
from unittest.mock import patch

contract = json.loads(sys.argv[1])
sys.path[:0] = contract['roots']
import carr_library
from bootstrap.vendor.cairn_extractors import hasher
assert Path(carr_library.__file__).resolve() == Path(contract['product'])
assert Path(hasher.__file__).resolve() == Path(contract['hasher'])
fixture_path = Path(contract['fixture'])
assert sha256(fixture_path.read_bytes()).hexdigest() == contract['fixture_sha256']
spec = importlib.util.spec_from_file_location('_carr_semantic_cli_fixture', fixture_path)
fixture = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixture)
app, ranker = fixture.make_app(Path(contract['fixture_parent']))
assert app.root.resolve() == Path(contract['data']).resolve()
from carr_library.semantic import OfflineSemanticRanker
def explicit_test_model(self, directory, manifest=None):
    self.__dict__.update(ranker.__dict__)
sys.argv = ['carr_library', '--data-dir', contract['data'],
            '--model-dir', str(app.root.parent / 'test-model-boundary'),
            '--model-manifest', str(app.root.parent / 'test-model-manifest'), *sys.argv[2:]]
with patch.object(OfflineSemanticRanker, '__init__', explicit_test_model), \
     patch('socket.socket.connect', side_effect=AssertionError('Network is forbidden.')), \
     patch('socket.create_connection', side_effect=AssertionError('Network is forbidden.')):
    runpy.run_module('carr_library', run_name='__main__')
"""


def _invoke_corpus_cli(app, *arguments, expected=0):
    product, extractor = Path(carr_library.__file__).resolve(), Path(hasher.__file__).resolve()
    fixture = Path(__file__).resolve().parents[1] / 'search/corpus_fixtures.py'
    contract = dict(product=str(product), hasher=str(extractor), fixture=str(fixture),
        fixture_sha256=sha256(fixture.read_bytes()).hexdigest(),
        fixture_parent=str(app.root.parent), data=str(app.root),
        roots=list(dict.fromkeys((str(product.parent.parent), str(extractor.parents[3]),
                                  str(Path(__file__).resolve().parents[2])))))
    environment = dict(os.environ)
    environment.pop('PYTHONPATH', None)
    result = subprocess.run([sys.executable, '-I', '-B', '-X', 'utf8', '-c', CORPUS_CHILD,
        json.dumps(contract), *map(str, arguments)], cwd=app.root.parent, env=environment,
        text=True, encoding='utf-8', capture_output=True, timeout=45)
    assert result.returncode == expected, (result.returncode, result.stdout, result.stderr)
    assert 'Traceback' not in result.stderr
    return result


def test_actual_cli_reopens_durable_checkpoint_and_queries_the_complete_filtered_scope(tmp_path):
    # Real library, broker, corpus database and CLI; only model inference is the
    # named deterministic fixture. No neural quality or native GUI claim.
    from tests.search.corpus_fixtures import make_app, seed
    app, _ = make_app(tmp_path)
    workspace = app.create_workspace('Selected index')
    foreign = app.create_workspace('Foreign index')
    collection = app.create_collection(workspace, 'Indexed collection')
    texts = ['Railway first retained source.', 'Залізниця second retained source.',
             'Rare railway third retained source.']
    editions = seed(app, workspace, texts, collection=collection)
    seed(app, workspace, ['Railway outside the collection.'])
    seed(app, foreign, ['Railway outside the library.'])
    before = {path: path.read_bytes() for path in app.assets_dir.iterdir() if path.is_file()}
    scope = ('--workspace', workspace, '--collection', collection, '--language', 'uk')
    first = json.loads(_invoke_corpus_cli(app, '--index-semantic', *scope,
        '--index-batch-windows', '1', '--index-max-batches', '1', expected=3).stdout)
    assert first['state'] == 'building' and first['indexed_windows'] == 1
    assert first['requested_scope']['collection'] == collection
    assert first['next_position'] is not None
    resumed_status = json.loads(_invoke_corpus_cli(app, '--semantic-index-status', *scope).stdout)
    assert resumed_status['state'] == 'building'
    assert resumed_status['generation'] == first['generation']
    finished = json.loads(_invoke_corpus_cli(app, '--index-semantic', *scope,
        '--index-batch-windows', '1').stdout)
    assert finished['state'] == 'complete' and finished['indexed_windows'] == 3
    assert finished['generation'] == first['generation']
    result = json.loads(_invoke_corpus_cli(app, '--search', 'rare railway', '--search-mode', 'indexed',
        '--limit-per-library', '150', *scope).stdout)
    assert result['mode'] == 'indexed' and result['requested_limit'] == 150
    assert result['next_cursor'] is None and result['scope_editions'] == 3
    assert result['generation'] == first['generation']
    assert {row['edition_id'] for row in result['results']} == set(editions)
    assert {row['quote'] for row in result['results']} == set(texts)
    assert all(row['workspace'] == workspace and row['verified'] for row in result['results'])
    assert before == {path: path.read_bytes() for path in app.assets_dir.iterdir() if path.is_file()}
    refused = _invoke_corpus_cli(app, '--search', 'rare railway', '--search-mode', 'indexed',
        '--title', 'changed current filter', *scope, expected=1)
    assert not refused.stdout.strip() and 'exact selected scope' in refused.stderr


@pytest.mark.parametrize('kind', ('build', 'search'))
def test_semantic_cli_explicit_budgets_match_the_core_without_waiting_for_the_deadline(
        tmp_path, monkeypatch, capsys, kind):
    from carr_library import __main__ as command
    from carr_library.search.corpus import CorpusSearch, CorpusStatus
    from carr_library.semantic import OfflineSemanticRanker
    from tests.search.corpus_fixtures import make_app
    app, ranker = make_app(tmp_path)
    workspace = app.create_workspace('Explicit budget forwarding')
    calls = []
    def model_boundary(self, directory, manifest=None):
        self.__dict__.update(ranker.__dict__)
    monkeypatch.setattr(OfflineSemanticRanker, '__init__', model_boundary)
    def build(self, selected, **options):
        calls.append((selected, options))
        assert options['max_batches'] == 10001 and options['timeout'] == 3601.0
        assert not options['cancelled']()
        return CorpusStatus('complete', (), (), 'controlled-result', 0, 0, 0, None, '')
    def search(self, selected, query, **options):
        calls.append((selected, options))
        assert query == 'bounded query' and options['timeout'] == 61.0
        assert not options['cancelled']()
        return CorpusSearch((), None, 0, 0, 'Controlled service result.',
                            'controlled-result', 0, options['limit'])
    monkeypatch.setattr(LibraryApp, 'index_semantic', build)
    monkeypatch.setattr(LibraryApp, 'search_indexed', search)
    arguments = ['--data-dir', str(app.root), '--workspace', workspace,
        '--model-dir', str(tmp_path / 'model-boundary'),
        '--model-manifest', str(tmp_path / 'model-manifest')]
    arguments += (['--index-semantic', '--index-max-batches', '10001', '--index-timeout', '3601']
                  if kind == 'build' else
                  ['--search', 'bounded query', '--search-mode', 'indexed', '--search-timeout', '61'])
    assert command.main(arguments) == 0
    output = capsys.readouterr()
    assert not output.err
    assert len(calls) == 1 and calls[0][0] == workspace
    assert json.loads(output.out)['generation'] == 'controlled-result'
