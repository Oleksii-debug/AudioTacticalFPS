"""Actual headless entrypoint processes over real local research libraries."""
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

import carr_library
from bootstrap.vendor.cairn_extractors import hasher
from carr_library.application import LibraryApp


ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def cli(tmp_path):
    app = LibraryApp(tmp_path / 'library')
    selected = []
    for author, language in (('First author', 'uk'), ('Second author', 'sk'), ('Unselected author', 'en')):
        workspace = app.create_workspace('Identical library name')
        selected.append(workspace)
        imported = app.add_text(workspace, 'Synthetic source', 'Railway history — Straße.',
                                authors=(author,), language=language, edition='First')
        assert imported['state'] == 'complete'
    env = dict(os.environ)
    env['PYTHONPATH'] = os.pathsep.join((str(ROOT / 'src'), str(ROOT)))
    env['PYTHONUTF8'] = '1'
    def run(*arguments, expected=0):
        result = subprocess.run([sys.executable, '-m', 'carr_library', '--data-dir', str(app.root),
                                 *map(str, arguments)], cwd=tmp_path, env=env, text=True,
                                encoding='utf-8', capture_output=True, timeout=30)
        assert result.returncode == expected, (result.stdout, result.stderr, result.returncode)
        assert 'Traceback' not in result.stderr
        return result
    return app, selected, run


def test_list_libraries_and_search_only_explicit_selection_without_desktop(cli):
    _, ids, run = cli
    rows = json.loads(run('--list-libraries').stdout)
    assert {row['id'] for row in rows} == set(ids)
    result = json.loads(run('--search', 'Straße', '--workspace', ids[1], '--workspace', ids[0]).stdout)
    assert [group['id'] for group in result['libraries']] == [ids[1], ids[0]]
    assert [group['results'][0]['author'] for group in result['libraries']] == ['Second author', 'First author']
    assert all(group['results'][0]['verified'] for group in result['libraries'])
    # Short presentation includes the surrounding complete source sentence.
    assert all(group['results'][0]['quote'] == 'Railway history — Straße.'
               for group in result['libraries'])
    assert 'Unselected author' not in json.dumps(result)


@pytest.mark.parametrize('mode', ['phrase', 'word', 'terms', 'thematic', 'semantic'])
def test_existing_modes_and_metadata_filters_apply_in_each_selected_library(cli, mode):
    _, ids, run = cli
    result = json.loads(run('--search', 'history', '--workspace', ids[0], '--workspace', ids[1],
        '--search-mode', mode, '--author', 'First author', '--language', 'uk',
        '--title', 'Synthetic source', '--edition', 'First', '--limit-per-library', '1').stdout)
    assert len(result['libraries'][0]['results']) == 1
    assert result['libraries'][1]['results'] == []
    assert result['limit_per_library'] == 1
    if mode == 'semantic':
        assert any('unavailable' in text.lower() for text in result['notices'])


def test_missing_library_selection_is_an_error_and_does_not_create_data(tmp_path):
    env = dict(os.environ, PYTHONPATH=os.pathsep.join((str(ROOT / 'src'), str(ROOT))))
    destination = tmp_path / 'must-not-exist'
    result = subprocess.run([sys.executable, '-m', 'carr_library', '--data-dir', str(destination),
                             '--search', 'history'], env=env, capture_output=True, text=True, timeout=30)
    assert result.returncode == 2 and '--workspace' in result.stderr
    assert not destination.exists()


def test_missing_last_library_or_corrupted_original_never_prints_partial_results(cli):
    app, ids, run = cli
    result = run('--search', 'history', '--workspace', ids[0], '--workspace', 'missing', expected=1)
    assert not result.stdout.strip()
    source, = app.assets_dir.glob('*.txt')
    source.write_bytes(b'Corrupted synthetic retained source')
    result = run('--search', 'history', '--workspace', ids[0], expected=1)
    assert not result.stdout.strip()


def test_conflicting_operations_and_invalid_result_limit_fail_clearly(cli, tmp_path):
    _, ids, run = cli
    run('--search', 'history', '--workspace', ids[0], '--backup', tmp_path / 'backup', expected=2)
    run('--list-libraries', '--workspace', ids[0], expected=2)
    run('--search', 'history', '--workspace', ids[0], '--limit-per-library', '0', expected=1)


@pytest.mark.parametrize('operation', ['list', 'search'])
def test_corrupt_library_database_fails_clearly_without_partial_json_or_replacing_it(cli, operation):
    app, ids, run = cli
    damaged = b'This is a damaged synthetic library, not a SQLite database.'
    app.database.write_bytes(damaged)
    arguments = ('--list-libraries',) if operation == 'list' else (
        '--search', 'history', '--workspace', ids[0])
    result = run(*arguments, expected=1)
    assert not result.stdout.strip()
    assert result.stderr.startswith('Research Library: ')
    assert 'file is not a database' in result.stderr
    assert app.database.read_bytes() == damaged


LEGACY_PIPE_CHILD = r'''
import json
from pathlib import Path
import runpy
import sys

contract = json.loads(sys.argv[1])
sys.path[:0] = contract['roots']
import carr_library
from bootstrap.vendor.cairn_extractors import hasher
assert Path(carr_library.__file__).resolve() == Path(contract['product'])
assert Path(hasher.__file__).resolve() == Path(contract['extractor'])
# Model a redirected legacy Windows pipe explicitly. -I ignores PYTHONUTF8
# and PYTHONIOENCODING, so neither the host locale nor safe parent settings
# can hide a failure to serialize arbitrary retained Unicode in the CLI.
sys.stdout.reconfigure(encoding=contract['encoding'], errors='strict')
sys.argv = ['carr_library', *sys.argv[2:]]
runpy.run_module('carr_library', run_name='__main__')
'''


@pytest.mark.parametrize('encoding', ['cp1252', 'ascii'])
@pytest.mark.parametrize('operation', ['list', 'search', 'search-pages'])
def test_legacy_pipe_json_preserves_unicode_library_and_exact_source(tmp_path, encoding, operation):
    app = LibraryApp(tmp_path / 'library Україна')
    name = 'Бібліотека — Žilina 東京 𝄞'
    query = 'Залізниця'
    title = 'Український текст — Žilina 東京 𝄞'
    original = 'Залізниця з’єднувала міста — Žilina 東京 𝄞.'
    workspace = app.create_workspace(name)
    assert app.add_text(workspace, title, original)['state'] == 'complete'
    if operation == 'list':
        arguments = ['--list-libraries']
    else:
        arguments = ['--search', query, '--workspace', workspace]
        if operation == 'search-pages':
            arguments.append('--search-pages')
    product = Path(carr_library.__file__).resolve()
    extractor = Path(hasher.__file__).resolve()
    contract = dict(product=str(product), extractor=str(extractor), encoding=encoding,
                    roots=list(dict.fromkeys((str(product.parent.parent),
                                              str(extractor.parents[3])))))
    result = subprocess.run(
        [sys.executable, '-I', '-B', '-c', LEGACY_PIPE_CHILD, json.dumps(contract),
         '--data-dir', str(app.root), *arguments], cwd=tmp_path,
        capture_output=True, timeout=30)
    assert result.returncode == 0, (result.stdout, result.stderr, result.returncode)
    assert not result.stderr
    # The wire stays ASCII; JSON decoding restores every literal code point,
    # including non-BMP characters, without replacing the retained source.
    output = json.loads(result.stdout.decode('ascii'))
    if operation == 'list':
        assert [(row['id'], row['name']) for row in output] == [(workspace, name)]
    else:
        assert output['query'] == query
        group, = output['libraries']
        assert (group['id'], group['name']) == (workspace, name)
        hit, = group['results']
        assert (hit['title'], hit['quote'], hit['verified']) == (title, original, True)
        if operation == 'search-pages':
            assert output['complete'] is True and output['next_cursor'] is None
