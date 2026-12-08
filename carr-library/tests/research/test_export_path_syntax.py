"""Reject ambiguous paths before inspecting or writing export destinations."""
import stat
from pathlib import Path
from types import SimpleNamespace

import pytest
from carr_library.research.export_file import _destination, _export_paths, validate_export_path_syntax


@pytest.mark.parametrize('path', [
    '//server/share/citations.ris', '//?/C:/folder/citations.ris',
    '//./C:/folder/citations.ris', '/??/C:/folder/citations.ris',
    'C:folder/citations.ris', 'C:citations.ris',
    'CON/citations.ris', 'aux.txt/citations.ris', 'NUL/citations.ris',
    'LPT1/citations.ris', 'COM¹/citations.ris',
    'folder./citations.ris', 'folder /citations.ris',
    'folder:stream/citations.ris', 'bad?folder/citations.ris',
    'bad|folder/citations.ris', 'bad\x01folder/citations.ris',
    'bad\x7ffolder/citations.ris', 'bad\ud800folder/citations.ris',
    'folder/bad\ud800.ris',
    'folder/.', 'folder/..', 'folder/', '',
])
def test_ambiguous_path_is_rejected(path):
    with pytest.raises(ValueError):
        validate_export_path_syntax(path)


@pytest.mark.parametrize('path', [
    'citations.ris', 'Дослідження/Цитати.ris', 'notes.v2/paper.csl.json',
    '.hidden/citations.ris', './citations.ris', '../citations.ris',
])
def test_normal_local_spelling_is_preserved(path):
    assert validate_export_path_syntax(path) == Path(path)


def test_absolute_native_path(tmp_path):
    path = tmp_path / 'Дослідження' / 'references.ris'
    assert validate_export_path_syntax(path) == path
    assert not path.parent.exists()


@pytest.mark.parametrize('path', [r'\folder\citations.ris', r'\\server\share\citations.ris',
                                  r'C:\folder.\citations.ris'])
def test_native_windows_alias_is_rejected(path):
    with pytest.raises(ValueError):
        validate_export_path_syntax(path)


@pytest.mark.parametrize('path', ['//server/share/references.ris',
                                  'NUL/references.ris', 'folder./references.ris'])
def test_admission_rejects_before_absolute_path_conversion(path, tmp_path, monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError('Invalid path reached absolute path conversion')
    with monkeypatch.context() as patch:
        patch.setattr(Path, 'absolute', forbidden)
        with pytest.raises(ValueError):
            _export_paths(path, tmp_path)


@pytest.mark.parametrize('metadata', [
    SimpleNamespace(st_mode=stat.S_IFLNK),
    SimpleNamespace(st_mode=stat.S_IFDIR, st_file_attributes=0x400),
])
def test_linked_ancestor_is_rejected_before_visiting_descendants(tmp_path, monkeypatch, metadata):
    linked = tmp_path / 'linked'
    original_lstat = Path.lstat

    def guarded_lstat(self, *args, **kwargs):
        if self == linked:
            return metadata
        if self.is_relative_to(linked):
            raise AssertionError('Unchecked ancestor was traversed')
        return original_lstat(self, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(Path, 'lstat', guarded_lstat)
        with pytest.raises(ValueError, match='symbolic links or Windows reparse points'):
            _destination(linked / 'deeper' / 'references.ris', tmp_path / 'private')


def test_ordinary_existing_parent_is_admitted_without_creating_export(tmp_path):
    folder = tmp_path / 'Дослідження'
    folder.mkdir()
    target = folder / 'references.ris'
    admitted, identity, state = _destination(target, tmp_path / 'private')
    assert admitted == target.resolve()
    assert len(identity) == 2
    assert state is None
    assert not target.exists()
