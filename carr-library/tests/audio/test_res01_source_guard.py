import importlib.util
import os
import py_compile
import sys
from types import SimpleNamespace
from pathlib import Path
import subprocess

import pytest

spec = importlib.util.spec_from_file_location(
    'res01_omnivoice_acceptance', Path(__file__).resolve().parents[2] / 'scripts' / 'res01_omnivoice_acceptance.py')
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)


def git(repo, *args):
    return subprocess.check_output(['git', '-C', str(repo), *args], encoding='utf-8').strip()


@pytest.fixture
def repo(tmp_path):
    git(tmp_path, 'init', '-q')
    for name in ('carr-library/src/carr_library/engine.py', 'carr-library/scripts/probe.py', 'README.md', '.gitignore', 'carr-library/.gitattributes'):
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b'reviewed\n')
    (tmp_path/'.gitignore').write_bytes(b'__pycache__/\n*.ignored\n')
    (tmp_path/'carr-library/.gitattributes').write_bytes(b'* -text\n')
    git(tmp_path, 'add', '.')
    git(tmp_path, '-c', 'user.name=Test', '-c', 'user.email=test@example.invalid', 'commit', '-qm', 'reviewed')
    return tmp_path


@pytest.mark.parametrize('name', ['carr-library/src/carr_library/extra.py', 'carr-library/src/carr_library/модуль.py',
                                  'carr-library/scripts/extra.py', 'carr-library/scripts/ignored.ignored',
                                  'carr-library/src/carr_library/ignored.ignored', 'carr-library/src/carr_library/standalone.pyc',
                                  'carr-library/src/carr_library/__pycache__/not-cache.py'])
def test_untracked_or_ignored_source_tree_is_not_clean(repo, name):
    p = repo/name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b'local unreviewed content')
    with pytest.raises(ValueError, match='Untracked or ignored'):
        probe.clean_source(repo)


@pytest.mark.parametrize('name', ['carr-library/src/carr_library/engine.py', 'carr-library/scripts/probe.py'])
@pytest.mark.parametrize('flag', ['--assume-unchanged', '--skip-worktree'])
def test_index_flags_do_not_hide_source_changes(repo, name, flag):
    git(repo, 'update-index', flag, name)
    (repo/name).write_text('different bytes\n', encoding='utf-8')
    with pytest.raises(ValueError, match='index flags|dirty'):
        probe.clean_source(repo)


@pytest.mark.parametrize('name', ['README.md', 'carr-library/src/carr_library/engine.py', 'carr-library/scripts/probe.py'])
@pytest.mark.parametrize('staged', [False, True])
def test_tracked_changes_still_fail(repo, name, staged):
    (repo/name).write_text('different bytes\n', encoding='utf-8')
    if staged:
        git(repo, 'add', name)
    with pytest.raises(ValueError, match='dirty'):
        probe.clean_source(repo)


@pytest.mark.parametrize('name', ['notes.txt', 'carr-library/notes.txt',
                                  'carr-library/src/carr_library/__pycache__/engine.cpython-313.pyc',
                                  'carr-library/scripts/__pycache__/probe.cpython-313.pyc'])
def test_benign_local_files_and_ordinary_cache_remain_allowed(repo, name):
    p = repo/name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b'local note or cache bytes')
    assert probe.clean_source(repo) == git(repo, 'rev-parse', 'HEAD')


def test_clean_source_accepts_new_reviewed_commit(repo):
    before = probe.clean_source(repo)
    p = repo/'carr-library/src/carr_library/engine.py'
    p.write_text('new reviewed source\n', encoding='utf-8')
    git(repo, 'add', str(p.relative_to(repo)))
    git(repo, '-c', 'user.name=Test', '-c', 'user.email=test@example.invalid', 'commit', '-qm', 'new reviewed source')
    assert probe.clean_source(repo) != before


@pytest.mark.parametrize('name', ['carr-library/src/carr_library/engine.py', 'carr-library/scripts/probe.py'])
def test_exact_blob_rejects_restored_mtime_and_size(repo, name):
    p = repo/name
    git(repo, 'config', 'core.trustctime', 'false')
    git(repo, 'config', 'core.checkStat', 'minimal')
    os.utime(p, (1000000000, 1000000000))
    git(repo, 'update-index', '--refresh')
    p.write_bytes(b'modified\n')
    os.utime(p, (1000000000, 1000000000))
    with pytest.raises(ValueError, match='bytes differ|dirty'):
        probe.clean_source(repo)


@pytest.mark.parametrize('data', [b'line\r\n', b'line\n', b'\x00\xff\r\n'])
def test_exact_blob_keeps_committed_bytes(repo, data):
    p = repo/'carr-library/src/carr_library/data.bin'
    p.write_bytes(data)
    git(repo, 'add', str(p.relative_to(repo)))
    git(repo, '-c', 'user.name=Test', '-c', 'user.email=test@example.invalid', 'commit', '-qm', 'exact source')
    assert probe.clean_source(repo) == git(repo, 'rev-parse', 'HEAD')


@pytest.mark.parametrize('raw,resolved', [(r'\\server\share\input.wav', 'local'), ('//server/share/input.wav', 'local'),
                                         ('local', r'\\server\share\input.wav'), ('local', '//server/share/input.wav')])
def test_raw_and_resolved_network_paths_are_rejected(raw, resolved):
    class PathLike:
        def __str__(self): return raw
        def resolve(self, *, strict): return resolved
    with pytest.raises(ValueError, match='[Nn]etwork paths'):
        probe.local_path(PathLike())


def test_local_path_resolution(tmp_path):
    p = tmp_path/'input.wav'
    p.write_bytes(b'local')
    assert probe.local_path(p) == p.resolve()
    assert probe.local_path(tmp_path/'new', strict=False) == tmp_path/'new'


def test_fresh_import_guard_refuses_existing_output(tmp_path):
    with pytest.raises(ValueError, match='new private output'):
        probe.fresh_source_imports(tmp_path)


def test_fresh_import_guard_refuses_preimported_package(tmp_path, monkeypatch):
    monkeypatch.setitem(sys.modules, 'carr_library', SimpleNamespace())
    with pytest.raises(ValueError, match='fresh Python process'):
        probe.fresh_source_imports(tmp_path/'new')


def test_fresh_import_guard_ignores_stale_source_bytecode(tmp_path):
    p = tmp_path/'localprobe.py'
    p.write_text("value = 'old'\n", encoding='utf-8')
    os.utime(p, (1000000000, 1000000000))
    py_compile.compile(str(p), doraise=True, invalidation_mode=py_compile.PycInvalidationMode.TIMESTAMP)
    p.write_text("value = 'new'\n", encoding='utf-8')
    os.utime(p, (1000000000, 1000000000))
    program = "import sys; sys.path.insert(0, sys.argv[1]); import localprobe; print(localprobe.value)"
    baseline = subprocess.check_output([sys.executable, '-I', '-c', program, str(tmp_path)], text=True).strip()
    assert baseline == 'old'
    guard = ("import importlib.util, pathlib, sys; "
             "s=importlib.util.spec_from_file_location('probe', sys.argv[1]); p=importlib.util.module_from_spec(s); "
             "s.loader.exec_module(p); p.fresh_source_imports(pathlib.Path(sys.argv[2])); "
             "sys.path.insert(0, sys.argv[3]); import localprobe; print(localprobe.value)")
    output = tmp_path/'new-output'
    candidate = subprocess.check_output([sys.executable, '-I', '-c', guard, probe.__file__, str(output), str(tmp_path)],
                                        text=True).strip()
    assert candidate == 'new'
    assert not output.exists()


def test_source_module_origins_are_checked(repo, tmp_path, monkeypatch):
    p = repo/'carr-library/src/carr_library/engine.py'
    monkeypatch.setitem(sys.modules, 'carr_library.engine', SimpleNamespace(__file__=str(p)))
    probe.verify_source_modules(repo)
    outside = tmp_path/'foreign-engine.py'
    outside.write_bytes(b'foreign')
    monkeypatch.setitem(sys.modules, 'carr_library.engine', SimpleNamespace(__file__=str(outside)))
    with pytest.raises(ValueError, match='outside the reviewed'):
        probe.verify_source_modules(repo)
