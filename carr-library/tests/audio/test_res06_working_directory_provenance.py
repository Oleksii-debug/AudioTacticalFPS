"""Real Git and CPython regressions for director diagnostic provenance."""
import importlib.util
from pathlib import Path
import subprocess
import sys

import pytest

probe_path = Path(__file__).resolve().parents[2] / 'scripts' / 'res01_omnivoice_acceptance.py'
spec = importlib.util.spec_from_file_location('res06_cwd_provenance_probe', probe_path)
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)


@pytest.fixture
def repository(tmp_path):
    def git(*args):
        return subprocess.check_output(['git', '-C', str(tmp_path), *args], text=True).strip()
    git('init', '-q')
    p = tmp_path / 'carr-library' / 'src' / 'carr_library' / 'voice.py'
    p.parent.mkdir(parents=True)
    p.write_text('value = 1\n', encoding='utf-8')
    (tmp_path / 'carr-library' / 'scripts').mkdir()
    git('add', '.')
    git('-c', 'user.name=Test', '-c', 'user.email=test@example.invalid', 'commit', '-qm', 'fixture')
    return tmp_path, git


@pytest.mark.parametrize('name,module,ignored', [
    ('wave.py', 'wave', False),
    ('json.py', 'json', False),
    ('wave/__init__.py', 'wave', False),
    ('wave.py', 'wave', True),
])
def test_product_working_directory_can_shadow_import(repository, name, module, ignored):
    root, git = repository
    product = root / 'carr-library'
    artifact = product / name
    artifact.parent.mkdir(parents=True, exist_ok=True)
    artifact.write_text('RES06_SHADOW_MARKER = "synthetic"\n', encoding='utf-8')
    if ignored:
        (root / '.git' / 'info' / 'exclude').write_text('carr-library/' + name + '\n', encoding='utf-8')
        assert git('check-ignore', '--', 'carr-library/' + name) == 'carr-library/' + name
    assert git('status', '--porcelain', '--untracked-files=no') == ''
    observed = subprocess.check_output([sys.executable, '-E', '-S', '-B', '-c',
        'import ' + module + '; print(' + module + '.RES06_SHADOW_MARKER)'], cwd=product, text=True).strip()
    assert observed == 'synthetic'
    with pytest.raises(ValueError, match='untracked executable'):
        probe.clean_source(root)


@pytest.mark.parametrize('name', ['extension.pyd', 'extension.so', 'extension.dll', 'legacy.pyc', 'local.pyw'])
def test_product_root_executable_candidates_rejected(repository, name):
    root, git = repository
    (root / 'carr-library' / name).write_bytes(b'synthetic')
    assert git('status', '--porcelain', '--untracked-files=no') == ''
    with pytest.raises(ValueError, match='untracked executable'):
        probe.clean_source(root)


@pytest.mark.parametrize('name', [
    'carr-library/notes.txt', 'carr-library/__pycache__/wave.cpython-311.pyc',
    'unrelated/private.py', 'carr-library/docs/readme.md',
])
def test_nonexecutable_and_outside_product_artifacts_remain_allowed(repository, name):
    root, git = repository
    artifact = root / name
    artifact.parent.mkdir(parents=True, exist_ok=True)
    artifact.write_bytes(b'synthetic')
    assert probe.clean_source(root) == git('rev-parse', 'HEAD')


@pytest.mark.parametrize('name', ['carr-library/src/extra.py', 'carr-library/scripts/extra.py'])
def test_previous_source_roots_remain_protected(repository, name):
    root, git = repository
    (root / name).write_bytes(b'synthetic')
    with pytest.raises(ValueError, match='untracked executable'):
        probe.clean_source(root)


def test_clean_source_still_returns_head(repository):
    root, git = repository
    assert probe.clean_source(root) == git('rev-parse', 'HEAD')
