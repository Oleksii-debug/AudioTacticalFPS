"""Real Git and CPython regressions for director diagnostic provenance."""
import importlib.util
import marshal
import py_compile
import struct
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
    'carr-library/notes.txt',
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


@pytest.mark.parametrize('mode,optimization', [
    ('timestamp', 0), ('timestamp', 1), ('checked', 0), ('unchecked', 0),
])
def test_importable_cache_can_override_clean_source(repository, mode, optimization):
    root, git = repository
    source = root / 'carr-library/src/carr_library/voice.py'
    original = source.read_bytes()
    cache = Path(importlib.util.cache_from_source(str(source), optimization=optimization or ''))
    cache.parent.mkdir(parents=True)
    code = compile('value = 9\n', str(source), 'exec', optimize=optimization)
    if mode == 'timestamp':
        header = struct.pack('<III', 0, int(source.stat().st_mtime) & 0xffffffff, len(original))
    else:
        header = struct.pack('<I', 3 if mode == 'checked' else 1) + importlib.util.source_hash(original)
    cache.write_bytes(importlib.util.MAGIC_NUMBER + header + marshal.dumps(code))
    (root / '.git/info/exclude').write_text('__pycache__/\n', encoding='utf-8')
    assert git('status', '--porcelain', '--untracked-files=no') == ''
    command = [sys.executable, '-E', '-S', '-B'] + (['-O'] if optimization else [])
    observed = subprocess.check_output(command + ['-c', 'import voice; print(voice.value)'],
                                       cwd=source.parent, text=True).strip()
    assert observed == '9'
    assert source.read_bytes() == original
    with pytest.raises(ValueError, match='untracked executable'):
        probe.clean_source(root)


@pytest.mark.parametrize('kind', ['ordinary', 'orphan', 'invalid'])
def test_qualification_requires_cache_free_checkout(repository, kind):
    root, git = repository
    source = root / 'carr-library/src/carr_library/voice.py'
    cache = Path(importlib.util.cache_from_source(str(source if kind != 'orphan' else source.with_name('orphan.py'))))
    cache.parent.mkdir(parents=True)
    if kind == 'ordinary':
        py_compile.compile(str(source), cfile=str(cache), doraise=True)
    else:
        cache.write_bytes(b'synthetic')
    with pytest.raises(ValueError, match='untracked executable'):
        probe.clean_source(root)
    assert cache.exists()  # The diagnostic never deletes user files.
    cache.unlink()
    assert probe.clean_source(root) == git('rev-parse', 'HEAD')
