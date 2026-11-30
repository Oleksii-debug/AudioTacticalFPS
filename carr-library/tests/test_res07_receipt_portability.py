"""Portable result tree and terminal stop regressions; no ASR inference."""
from pathlib import PurePosixPath

import pytest

from carr_library import transcription_receipt as receipt
from carr_library.transcription_state import relative_path
from tests.test_transcription_receipt import SyntheticJob


def rename_outputs(job, names):
    for row, name in zip(job.payload['outputs'], names):
        source = job.result_root / row['path']
        target = job.result_root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(source.read_bytes())
        row['path'] = name
    job.seal()


@pytest.mark.parametrize('names', [
    ('Chapter/one.txt', 'chapter/two.txt'),
    ('Café/one.txt', 'Cafe\u0301/two.txt'),
    ('Straße/one.txt', 'STRASSE/two.txt'),
])
def test_receipt_rejects_ambiguous_directory_spelling(tmp_path, names):
    job = SyntheticJob(tmp_path, formats=('txt',))
    rename_outputs(job, names)
    with pytest.raises(receipt.TranscriptionReceiptError, match='ambiguous'):
        job.verify()


@pytest.mark.parametrize('names', [
    ('A.txt', 'a.TXT/child.txt'),
    ('a.TXT/child.txt', 'A.txt'),
    ('Deep/A.txt', 'Deep/a.TXT/child.txt'),
])
def test_receipt_rejects_file_directory_collisions(tmp_path, names):
    job = SyntheticJob(tmp_path, formats=('txt',))
    try:
        rename_outputs(job, names)
    except OSError:
        pytest.skip('Native filesystem cannot create the conflicting fixture.')
    with pytest.raises(receipt.TranscriptionReceiptError, match='collide'):
        job.verify()


@pytest.mark.parametrize('names', [
    ('A.txt', 'a.TXT/child.txt'),
    ('a.TXT/child.txt', 'A.txt'),
    ('Café/one.txt', 'Cafe\u0301/two.txt'),
    ('A.txt', 'a.TXT'),
])
def test_pure_portable_admission_rejects_conflict_without_filesystem(names):
    aliases, directories = set(), {}
    receipt.admit_portable_path(PurePosixPath(names[0]), aliases, directories)
    with pytest.raises(receipt.TranscriptionReceiptError, match='collide|ambiguous|duplicate'):
        receipt.admit_portable_path(PurePosixPath(names[1]), aliases, directories)


@pytest.mark.parametrize('depth', [13, 14, 30])
def test_receipt_rejects_paths_that_export_cannot_admit(tmp_path, depth):
    job = SyntheticJob(tmp_path, formats=('txt',))
    name = '/'.join(['d'] * (depth - 1) + ['end.txt'])
    rename_outputs(job, [name])
    with pytest.raises(ValueError):
        relative_path(name)
    with pytest.raises(receipt.TranscriptionReceiptError, match='canonical relative path'):
        job.verify()


@pytest.mark.parametrize('names', [
    ('Chapter/one.txt', 'Chapter/two.txt'),
    ('Україна/один.TXT', 'Україна/два.txt'),
    ('a.txt', 'b.txt/child.txt'),
    ('/'.join(['d'] * 11 + ['end.txt']), 'second.txt'),
])
def test_valid_receipt_tree_remains_exportable(tmp_path, names):
    job = SyntheticJob(tmp_path, formats=('txt',))
    rename_outputs(job, names)
    result = job.verify()
    assert result['outputs'] == job.payload['outputs']
    assert all(relative_path(row['path']).as_posix() == row['path']
               for row in result['outputs'])


@pytest.mark.parametrize('historical', [False, True])
def test_stop_after_last_file_observation_is_not_success(tmp_path, monkeypatch, historical):
    job = SyntheticJob(tmp_path, formats=('txt',))
    if historical:
        job.runtime.unlink()
    calls, stopping = 0, False
    original = receipt._regular

    def regular(path, label):
        nonlocal calls, stopping
        info = original(path, label)
        if path == job.output_paths[-1]:
            calls += 1
            if calls == 3:
                stopping = True
        return info

    monkeypatch.setattr(receipt, '_regular', regular)
    with pytest.raises(InterruptedError, match='cancelled'):
        job.verify(cancelled=lambda: stopping, verify_runtime_current=not historical)
    assert calls == 3
    assert job.receipt_path.exists()
    assert all(path.exists() for path in job.output_paths)
