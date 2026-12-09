"""Private portable-cache admission and restore-copy crash boundaries."""
from hashlib import sha256
from pathlib import Path
import os
import subprocess
import sys

import pytest

from carr_library.sync import archive, service as module, vault


IDENTITY = 'a' * 64
TRANSFER = {'kind': 'carr-portable-backup', 'version': 1, 'family_id': 'b' * 32,
            'backup_checksum': 'c' * 64, 'label': 'Synthetic', 'created_at': '2026-01-01T00:00:00+00:00'}


def inputs(tmp_path):
    cache = tmp_path / 'cache'
    cache.mkdir(exist_ok=True)
    transient = cache / 'prepare-fixture'
    transient.mkdir()
    backup = transient / 'backup'
    backup.mkdir()
    (backup / 'Оригінал.txt').write_bytes(b'original')
    return cache / IDENTITY, transient, backup


def prepare(job, transient, backup, *, cancelled=lambda: False):
    return module._prepare_pending_transfer(job, transient, backup, TRANSFER,
                                            IDENTITY, None, cancelled, None)


def check_ready(job):
    metadata = archive.read_json(job / 'ready.json')
    path = job / 'payload' / 'snapshot.zip'
    assert metadata == {'identity': IDENTITY, 'backup_checksum': TRANSFER['backup_checksum'],
                        'encrypted': False, 'archive_sha256': archive.hash_file(path),
                        'payload_sha256': archive.hash_file(path)}
    return path


def test_prepare_cache_is_complete_and_can_be_reused(tmp_path):
    job, transient, backup = inputs(tmp_path)
    assert not module._pending_exists(job, lambda: False)
    prepare(job, transient, backup)
    assert module._pending_exists(job, lambda: False)
    path = check_ready(job)
    restored = archive.unpack_archive(path, tmp_path / 'restored')
    assert (restored / 'backup' / 'Оригінал.txt').read_bytes() == b'original'
    assert archive.read_json(restored / archive.INVENTORY) == TRANSFER


def test_incomplete_legacy_job_is_quarantined_without_deleting_bytes(tmp_path):
    job, transient, backup = inputs(tmp_path)
    job.mkdir()
    (job / 'payload').mkdir()
    (job / 'payload' / 'incomplete.bin').write_bytes(b'uncertain bytes')
    assert not module._pending_exists(job, lambda: False)
    assert not job.exists()
    quarantined, = job.parent.glob('.incomplete-' + IDENTITY + '-*')
    assert (quarantined / 'payload' / 'incomplete.bin').read_bytes() == b'uncertain bytes'
    prepare(job, transient, backup)
    assert check_ready(job).is_file()
    assert (quarantined / 'payload' / 'incomplete.bin').read_bytes() == b'uncertain bytes'


def test_present_corrupt_receipt_is_not_treated_as_an_incomplete_job(tmp_path):
    job, _, _ = inputs(tmp_path)
    job.mkdir()
    ready = job / 'ready.json'
    ready.write_bytes(b'not JSON')
    assert module._pending_exists(job, lambda: False)
    assert ready.read_bytes() == b'not JSON'
    assert not list(job.parent.glob('.incomplete-*'))
    with pytest.raises(ValueError):
        archive.read_json(ready)


def test_stop_before_quarantine_preserves_existing_incomplete_cache(tmp_path):
    job, _, _ = inputs(tmp_path)
    job.mkdir()
    with pytest.raises(InterruptedError):
        module._pending_exists(job, lambda: True)
    assert job.is_dir()
    assert not list(job.parent.glob('.incomplete-*'))


@pytest.mark.parametrize('point', ['before-ready', 'after-ready', 'after-rename'])
@pytest.mark.usefixtures('source_child_path')
def test_real_process_exit_at_private_cache_commit_boundary(tmp_path, point):
    job, transient, backup = inputs(tmp_path)
    script = r'''
import os, sys
from pathlib import Path
from carr_library.sync import service as module, vault
job, transient, backup = map(Path, sys.argv[1:4])
point = sys.argv[4]
transfer = {'kind': 'carr-portable-backup', 'version': 1, 'family_id': 'b' * 32,
            'backup_checksum': 'c' * 64, 'label': 'Synthetic', 'created_at': '2026-01-01T00:00:00+00:00'}
real_write = module.write_json
real_rename = vault._publish_directory
def writing(path, value):
    if path.name == 'ready.json' and point == 'before-ready':
        os._exit(23)
    result = real_write(path, value)
    if path.name == 'ready.json' and point == 'after-ready':
        os._exit(23)
    return result
def renaming(*args, **kwargs):
    real_rename(*args, **kwargs)
    if point == 'after-rename':
        os._exit(23)
module.write_json = writing
vault._publish_directory = renaming
module._prepare_pending_transfer(job, transient, backup, transfer, 'a' * 64, None, lambda: False, None)
sys.exit(1)
'''
    result = subprocess.run([sys.executable, '-c', script, str(job), str(transient), str(backup), point],
                            capture_output=True, timeout=15)
    assert result.returncode == 23, result.stderr
    if point == 'after-rename':
        assert module._pending_exists(job, lambda: False)
        assert check_ready(job).is_file()
    else:
        assert not job.exists()
        assert not module._pending_exists(job, lambda: False)
        retry = job.parent / 'prepare-retry'
        retry.mkdir()
        new_backup = retry / 'backup'
        new_backup.mkdir()
        (new_backup / 'Оригінал.txt').write_bytes(b'original')
        prepare(job, retry, new_backup)
        assert check_ready(job).is_file()


def test_cancel_after_ready_does_not_publish_pending_cache(tmp_path, monkeypatch):
    job, transient, backup = inputs(tmp_path)
    original = module.write_json
    stopped = False

    def writing(path, value):
        nonlocal stopped
        result = original(path, value)
        if path.name == 'ready.json':
            stopped = True
        return result

    monkeypatch.setattr(module, 'write_json', writing)
    with pytest.raises(InterruptedError):
        prepare(job, transient, backup, cancelled=lambda: stopped)
    assert not job.exists()


def test_after_rename_flush_error_retains_complete_cache(tmp_path, monkeypatch):
    job, transient, backup = inputs(tmp_path)
    original = vault._sync_directory

    def flush(path):
        if path == job.parent:
            raise OSError('injected cache parent flush failure')
        return original(path)

    monkeypatch.setattr(vault, '_sync_directory', flush)
    with pytest.raises(OSError, match='cache parent flush'):
        prepare(job, transient, backup)
    assert module._pending_exists(job, lambda: False)
    assert check_ready(job).is_file()


def test_cancel_copy_before_destination_creation(tmp_path):
    source = tmp_path / 'source'
    source.mkdir()
    target = tmp_path / 'restored'
    with pytest.raises(InterruptedError):
        module._copy_verified_tree(source, target, lambda: True)
    assert not target.exists()


def test_copy_checks_late_stop_after_last_flush(tmp_path, monkeypatch):
    source = tmp_path / 'source'
    source.mkdir()
    (source / 'original').write_bytes(b'data')
    stopped = False
    original = module.os.fsync

    def flush(fd):
        nonlocal stopped
        original(fd)
        stopped = True

    monkeypatch.setattr(module.os, 'fsync', flush)
    with pytest.raises(InterruptedError):
        module._copy_verified_tree(source, tmp_path / 'restored', lambda: stopped)
    assert (source / 'original').read_bytes() == b'data'


def test_copy_growth_is_bounded_to_admitted_file_size(tmp_path, monkeypatch):
    source = tmp_path / 'source'
    source.mkdir()
    path = source / 'original'
    path.write_bytes(b'old')
    original = module._open_regular
    sizes = []

    class Reader:
        def __init__(self, stream): self.stream = stream
        def __enter__(self): return self
        def __exit__(self, *exc): self.stream.close()
        def fileno(self): return self.stream.fileno()
        def read(self, size):
            sizes.append(size)
            if len(sizes) == 1:
                with path.open('ab') as out:
                    out.write(b'x' * 10000)
            return self.stream.read(size)

    def opening(value):
        stream, before = original(value)
        return Reader(stream), before

    monkeypatch.setattr(module, '_open_regular', opening)
    with pytest.raises(ValueError):
        module._copy_verified_tree(source, tmp_path / 'restored', lambda: False)
    assert sizes == [4]


def test_verified_copy_keeps_unicode_and_empty_directories(tmp_path):
    source = tmp_path / 'source'
    (source / 'Порожня папка').mkdir(parents=True)
    (source / 'Оригінал.txt').write_bytes('Точна цитата.\r\n'.encode() * 10000)
    destination = tmp_path / 'restored'
    module._copy_verified_tree(source, destination, lambda: False)
    assert (destination / 'Порожня папка').is_dir()
    assert sha256((destination / 'Оригінал.txt').read_bytes()).digest() == sha256((source / 'Оригінал.txt').read_bytes()).digest()



@pytest.mark.parametrize('point', ['receipt', 'payload-flush'])
def test_disk_full_does_not_admit_unconfirmed_cache_and_retry_succeeds(tmp_path, monkeypatch, point):
    import errno

    job, transient, backup = inputs(tmp_path)
    original_write = module.write_json
    original_flush = vault._sync_directory

    def writing(path, value):
        if point == 'receipt' and path.name == 'ready.json':
            raise OSError(errno.ENOSPC, 'injected disk full')
        return original_write(path, value)

    def flushing(path):
        if point == 'payload-flush' and path.name == 'payload':
            raise OSError(errno.ENOSPC, 'injected disk full')
        return original_flush(path)

    with monkeypatch.context() as patch:
        patch.setattr(module, 'write_json', writing)
        patch.setattr(vault, '_sync_directory', flushing)
        with pytest.raises(OSError) as exc:
            prepare(job, transient, backup)
        assert exc.value.errno == errno.ENOSPC
    assert not job.exists()
    retry = job.parent / 'prepare-retry'
    retry.mkdir()
    new_backup = retry / 'backup'
    new_backup.mkdir()
    (new_backup / 'Оригінал.txt').write_bytes(b'original')
    prepare(job, retry, new_backup)
    assert check_ready(job).is_file()


def test_conflicting_destination_is_not_replaced_or_deleted(tmp_path, monkeypatch):
    job, transient, backup = inputs(tmp_path)
    original = vault._publish_directory

    def publish(source, destination, *args, **kwargs):
        assert destination == job
        job.mkdir()
        (job / 'foreign').write_bytes(b'other writer')
        return original(source, destination, *args, **kwargs)

    monkeypatch.setattr(vault, '_publish_directory', publish)
    with pytest.raises(OSError):
        prepare(job, transient, backup)
    assert (job / 'foreign').read_bytes() == b'other writer'
    assert not (job / 'ready.json').exists()


def test_encrypted_cache_is_complete_and_authenticated(tmp_path):
    pytest.importorskip('cryptography')
    from carr_library.sync.crypto import decrypt_file

    job, transient, backup = inputs(tmp_path)
    password = 'synthetic-only-password'
    module._prepare_pending_transfer(job, transient, backup, TRANSFER,
                                     IDENTITY, password, lambda: False, None)
    metadata = archive.read_json(job / 'ready.json')
    content = job / 'payload' / 'snapshot.carr'
    assert list((job / 'payload').iterdir()) == [content]
    assert metadata['encrypted'] is True
    assert metadata['payload_sha256'] == archive.hash_file(content)
    assert password not in (job / 'ready.json').read_text(encoding='utf-8')
    plaintext = tmp_path / 'authenticated.zip'
    decrypt_file(content, plaintext, password)
    assert archive.hash_file(plaintext) == metadata['archive_sha256']
    restored = archive.unpack_archive(plaintext, tmp_path / 'restored')
    assert (restored / 'backup' / 'Оригінал.txt').read_bytes() == b'original'
