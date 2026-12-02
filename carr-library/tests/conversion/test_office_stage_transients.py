"""Deterministic regression for the selected-office staging scan."""
from pathlib import Path
import shutil
import time

import pytest

from carr_library.conversion import office


def scan(root, maximum=100):
    office._stage_usage(root, maximum, time.monotonic() + 10)


def test_native_transient_directory_disappears_during_validation(tmp_path, monkeypatch):
    root = tmp_path / 'stage'
    root.mkdir()
    transient = root / 'native-temp'
    transient.mkdir()
    check = office.checked_directory

    def remove_before_validation(path):
        if Path(path) == transient:
            transient.rmdir()
        return check(path)

    monkeypatch.setattr(office, 'checked_directory', remove_before_validation)
    scan(root)
    assert not transient.exists()


def test_native_transient_parent_disappears_during_file_validation(tmp_path, monkeypatch):
    root = tmp_path / 'stage'
    transient = root / 'native-temp'
    transient.mkdir(parents=True)
    file = transient / 'temp.txt'
    file.write_text('data')
    regular = office.regular_file

    def remove_before_validation(path):
        if Path(path) == file:
            shutil.rmtree(transient)
        return regular(path)

    monkeypatch.setattr(office, 'regular_file', remove_before_validation)
    scan(root)
    assert not transient.exists()


@pytest.mark.parametrize('message', [
    'Audio project paths cannot contain reparse points.',
    'Audio project paths cannot contain symbolic links.',
    'Expected a project directory.',
])
def test_other_path_rejections_remain_errors_even_after_removal(tmp_path, monkeypatch, message):
    root = tmp_path / 'stage'
    transient = root / 'native-temp'
    transient.mkdir(parents=True)
    check = office.checked_directory

    def reject(path):
        if Path(path) == transient:
            transient.rmdir()
            raise ValueError(message)
        return check(path)

    monkeypatch.setattr(office, 'checked_directory', reject)
    with pytest.raises(ValueError, match=message):
        scan(root)


def test_false_missing_report_does_not_hide_existing_entry(tmp_path, monkeypatch):
    root = tmp_path / 'stage'
    transient = root / 'native-temp'
    transient.mkdir(parents=True)
    check = office.checked_directory

    def reject(path):
        if Path(path) == transient:
            raise ValueError('The project directory does not exist.')
        return check(path)

    monkeypatch.setattr(office, 'checked_directory', reject)
    with pytest.raises(ValueError, match='does not exist'):
        scan(root)


def test_root_removal_remains_error(tmp_path, monkeypatch):
    root = tmp_path / 'stage'
    root.mkdir()
    transient = root / 'native-temp'
    transient.mkdir()
    check = office.checked_directory

    def remove_root(path):
        if Path(path) == transient:
            shutil.rmtree(root)
        return check(path)

    monkeypatch.setattr(office, 'checked_directory', remove_root)
    with pytest.raises((ValueError, FileNotFoundError)):
        scan(root)


def test_stage_byte_budget_is_not_relaxed(tmp_path):
    (tmp_path / 'oversize').write_bytes(b'x' * 101)
    with pytest.raises(office.ConversionError, match='byte budget'):
        scan(tmp_path)
