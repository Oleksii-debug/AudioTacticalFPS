import importlib.util
from pathlib import Path
import subprocess

import pytest

# Independent real-Git regression cases for the existing diagnostic.
path = Path(__file__).resolve().parents[2] / 'scripts' / 'res01_omnivoice_acceptance.py'
spec = importlib.util.spec_from_file_location('res01_provenance_probe', path)
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)


@pytest.fixture
def repo(tmp_path):
    def git(*args):
        return subprocess.check_output(['git', '-C', str(tmp_path), *args], text=True).strip()
    git('init', '-q')
    source = tmp_path / 'carr-library/src/carr_library/voice.py'
    source.parent.mkdir(parents=True)
    source.write_text('value = 1\n', encoding='utf-8')
    (tmp_path / 'carr-library/scripts').mkdir()
    (tmp_path / '.gitignore').write_text('ignored.py\n__pycache__/\n', encoding='utf-8')
    git('add', '.')
    git('-c', 'user.name=Test', '-c', 'user.email=test@example.invalid', 'commit', '-qm', 'test')
    return tmp_path, git, source


@pytest.mark.parametrize('flag', ['--assume-unchanged', '--skip-worktree'])
@pytest.mark.parametrize('modified', [False, True])
def test_hidden_index_flags(repo, flag, modified):
    root, git, source = repo
    git('update-index', flag, '--', source.relative_to(root).as_posix())
    if modified:
        source.write_text('value = 2\n', encoding='utf-8')
    assert git('status', '--porcelain', '--untracked-files=no') == ''
    with pytest.raises(ValueError, match='assume-unchanged or skip-worktree'):
        probe.clean_source(root)


@pytest.mark.parametrize('name', [
    'carr-library/src/carr_library/ignored.py',
    'carr-library/src/carr_library/local.py',
    'carr-library/src/carr_library/голос.py',
    'carr-library/src/carr_library/legacy.pyc',
    'carr-library/src/carr_library/extension.pyd',
    'carr-library/src/carr_library/extension.so',
    'carr-library/src/carr_library/extension.dll',
    'carr-library/scripts/extra.pyw',
])
def test_untracked_executable_modules(repo, name):
    root, git, source = repo
    (root / name).write_bytes(b'test')
    assert git('status', '--porcelain', '--untracked-files=no') == ''
    with pytest.raises(ValueError, match='untracked executable'):
        probe.clean_source(root)


@pytest.mark.parametrize('name', [
    'carr-library/src/carr_library/__pycache__/voice.cpython-311.pyc',
    'carr-library/scripts/notes.txt',
    'unrelated/private.py',
])
def test_non_source_artifacts_allowed(repo, name):
    root, git, source = repo
    artifact = root / name
    artifact.parent.mkdir(parents=True, exist_ok=True)
    artifact.write_bytes(b'test')
    assert probe.clean_source(root) == git('rev-parse', 'HEAD')


def test_clean(repo):
    root, git, source = repo
    assert probe.clean_source(root) == git('rev-parse', 'HEAD')


@pytest.mark.parametrize('staged', [False, True])
def test_dirty(repo, staged):
    root, git, source = repo
    source.write_text('value = 2\n', encoding='utf-8')
    if staged:
        git('add', source.relative_to(root).as_posix())
    with pytest.raises(ValueError, match='dirty'):
        probe.clean_source(root)
