"""Crash recovery of retained originals, without general staging cleanup."""
from hashlib import sha256
import errno
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace

import pytest

from carr_library.ingest.retained_assets import RetainedAssets, RetentionError
from carr_library.ingest.writer_guard import exclusive_writer


DATA = 'Original railway source.\r\nУкраїна\fSecond segment.'.encode('utf-8')
DIGEST = sha256(DATA).hexdigest()


@pytest.fixture
def private(tmp_path):
    library = tmp_path / 'private library'
    library.mkdir()
    assets = library / 'originals'
    assets.mkdir()
    return library, RetainedAssets(assets)


def abandoned(store):
    """The exact on-disk state between link publication and temp cleanup."""
    directory = Path(tempfile.mkdtemp(prefix='.carr-original-', dir=store.root))
    original = directory / 'original'
    original.write_bytes(DATA)
    target = store.root / (DIGEST + '.txt')
    os.link(original, target)
    return directory, original, target


def retain(private, data=DATA, mime='text/plain', digest=DIGEST):
    library, store = private
    with exclusive_writer(library):
        return store.retain(data, mime, digest)


def child(private, body, data=DATA):
    from carr_library.ingest import retained_assets
    library, store = private
    project = Path(__file__).resolve().parents[2]
    source = Path(retained_assets.__file__).resolve()
    environment = dict(os.environ)
    environment['PYTHONPATH'] = os.pathsep.join((str(project / 'src'), str(project)))
    environment['PYTHONDONTWRITEBYTECODE'] = '1'
    code = '''
import os, sys
from pathlib import Path
from carr_library.ingest.retained_assets import RetainedAssets
from carr_library.ingest.writer_guard import exclusive_writer
library, assets, digest, text = sys.argv[1:]
data = bytes.fromhex(text)
''' + body
    prefix = ('import sys, pathlib\n'
              'expected = pathlib.Path(sys.argv.pop(1))\n'
              'sys.path[:0] = [str(expected.parents[2]), str(expected.parents[3])]\n'
              'from carr_library.ingest import retained_assets\n'
              'assert pathlib.Path(retained_assets.__file__).resolve() == expected\n')
    return subprocess.run([sys.executable, '-I', '-B', '-X', 'utf8', '-c', prefix + code,
                           str(source), str(library), str(store.root),
                           sha256(data).hexdigest(), data.hex()], env=environment, check=False,
                          capture_output=True, timeout=15)


def test_readonly_resolve_does_not_repair_abandoned_hardlink(private):
    _, store = private
    directory, original, target = abandoned(store)
    assert original.samefile(target) and target.read_bytes() == DATA
    with pytest.raises(RetentionError, match='invalid retained asset file'):
        store.resolve(DIGEST)
    assert original.exists() and target.stat().st_nlink == 2
    assert original.samefile(target) and original.read_bytes() == DATA
    assert directory.is_dir()


PUBLICATION_INPUTS = [
    pytest.param(DATA, id='mixed-crlf'),
    pytest.param(b'\xef\xbb\xbfUTF-8 BOM\nSecond line.\n', id='bom-lf'),
    pytest.param('Ґанок і їжак\r\nČítanie e\u0301\fКінець'.encode('utf-8'), id='unicode'),
    pytest.param(b'one line without a final newline', id='no-final-newline'),
]


def _publication_input(private, data):
    library, store = private
    source = library / 'Вхідний original.txt'
    source.write_bytes(data)
    digest = sha256(data).hexdigest()
    return source, store.root / (digest + '.txt'), digest


def _retain_route(private, route, data, source, digest):
    library, store = private
    with exclusive_writer(library):
        if route == 'stream':
            return store.retain_file(source, 'text/plain', digest, len(data))
        return store.retain(data, 'text/plain', digest)


@pytest.mark.parametrize('data', PUBLICATION_INPUTS)
@pytest.mark.parametrize('route', ['bytes', 'stream'])
@pytest.mark.parametrize('after_publish', [False, True], ids=['before-move', 'after-move'])
def test_process_exit_at_native_publication_recovers_without_source_loss(
        private, monkeypatch, route, data, after_publish):
    from carr_library.audio import jobs
    _, store = private
    source, target, digest = _publication_input(private, data)
    # The current writer uses native atomic no-replace *move*, not os.link.
    # Wrap the real production admission boundary and exit the actual child.
    process = child(private, f'''
from carr_library.audio import jobs
real_publish = jobs.publish_noreplace
def crash_at_publish(stage, target, **kwargs):
    if {after_publish!r}:
        real_publish(stage, target, **kwargs)
    os._exit(77)
jobs.publish_noreplace = crash_at_publish
with exclusive_writer(library):
    store = RetainedAssets(assets)
    if {route!r} == 'stream':
        store.retain_file(Path(library) / 'Вхідний original.txt', 'text/plain', digest, len(data))
    else:
        store.retain(data, 'text/plain', digest)
''', data)
    assert process.returncode == 77, process.stderr.decode(errors='replace')
    directories = tuple(store.root.glob('.carr-original-*'))
    assert len(directories) == 1
    stage = directories[0] / 'original'
    if after_publish:
        assert target.read_bytes() == data and target.stat().st_nlink == 1
        assert not stage.exists()
        assert store.resolve(digest) == target
        identity = target.stat()
    else:
        assert not target.exists() and stage.read_bytes() == data
        with pytest.raises(RetentionError, match='missing or ambiguous'):
            store.resolve(digest)

    calls = []
    real_publish = jobs.publish_noreplace
    def track_publish(src, dst, **kwargs):
        calls.append(Path(dst))
        return real_publish(src, dst, **kwargs)
    monkeypatch.setattr(jobs, 'publish_noreplace', track_publish)
    assert _retain_route(private, route, data, source, digest) == target
    assert calls == ([] if after_publish else [target])
    assert _retain_route(private, route, data, source, digest) == target
    assert calls == ([] if after_publish else [target])
    assert store.resolve(digest) == target
    assert target.read_bytes() == data and sha256(target.read_bytes()).hexdigest() == digest
    assert target.stat().st_nlink == 1 and source.read_bytes() == data
    assert not target.samefile(source)
    if after_publish:
        assert os.path.samestat(identity, target.stat())
        assert not tuple(directories[0].iterdir())
    else:
        # A previous uncommitted stage is not authorized for general cleanup.
        assert stage.read_bytes() == data and not stage.samefile(target)


@pytest.mark.parametrize('data', PUBLICATION_INPUTS)
@pytest.mark.parametrize('route', ['bytes', 'stream'])
def test_native_publication_sync_failure_is_retried_without_second_move(
        private, monkeypatch, route, data):
    from carr_library.audio import jobs
    _, store = private
    source, target, digest = _publication_input(private, data)
    real_sync = jobs._sync_directory
    real_publish = jobs.publish_noreplace
    calls, failures = [], []

    def fail_after_move(directory):
        if Path(directory) == store.root and target.exists() and not failures:
            failures.append(directory)
            raise OSError(errno.ENOSPC, 'synthetic directory sync failure after move')
        return real_sync(directory)

    def track_publish(src, dst, **kwargs):
        calls.append(Path(dst))
        return real_publish(src, dst, **kwargs)

    monkeypatch.setattr(jobs, '_sync_directory', fail_after_move)
    monkeypatch.setattr(jobs, 'publish_noreplace', track_publish)
    with pytest.raises(OSError) as exc:
        _retain_route(private, route, data, source, digest)
    assert exc.value.errno == errno.ENOSPC and len(failures) == 1
    assert calls == [target] and target.read_bytes() == data
    identity = target.stat()
    assert _retain_route(private, route, data, source, digest) == target
    assert calls == [target] and os.path.samestat(identity, target.stat())
    assert store.resolve(digest) == target and target.stat().st_nlink == 1
    assert source.read_bytes() == data and sha256(target.read_bytes()).hexdigest() == digest


@pytest.mark.parametrize('data', PUBLICATION_INPUTS)
@pytest.mark.parametrize('route', ['bytes', 'stream'])
def test_native_publication_conflict_preserves_foreign_target(
        private, monkeypatch, route, data):
    from carr_library.audio import jobs
    _, store = private
    source, target, digest = _publication_input(private, data)
    real_publish = jobs.publish_noreplace
    competing = b'Independent competing writer bytes'
    calls = []

    def race(src, dst, **kwargs):
        calls.append(Path(dst))
        with Path(dst).open('xb') as stream:
            stream.write(competing)
        return real_publish(src, dst, **kwargs)

    monkeypatch.setattr(jobs, 'publish_noreplace', race)
    with pytest.raises(FileExistsError):
        _retain_route(private, route, data, source, digest)
    assert calls == [target] and target.read_bytes() == competing
    identity = target.stat()
    with pytest.raises(RetentionError, match='retained asset digest mismatch'):
        _retain_route(private, route, data, source, digest)
    assert calls == [target] and target.read_bytes() == competing
    assert os.path.samestat(identity, target.stat()) and source.read_bytes() == data


def test_multiple_accounted_twins_recover_together(private):
    _, store = private
    first, _, target = abandoned(store)
    second = Path(tempfile.mkdtemp(prefix='.carr-original-', dir=store.root))
    os.link(target, second / 'original')
    assert target.stat().st_nlink == 3
    assert retain(private) == target
    assert target.stat().st_nlink == 1 and target.read_bytes() == DATA
    assert not first.exists() and not second.exists()


def test_recovery_process_exit_can_retry_remaining_twin(private):
    _, store = private
    first, _, target = abandoned(store)
    second = Path(tempfile.mkdtemp(prefix='.carr-original-', dir=store.root))
    os.link(target, second / 'original')
    process = child(private, '''
real_unlink = Path.unlink
def crash_after_unlink(path, *args, **kwargs):
    result = real_unlink(path, *args, **kwargs)
    if path.name == 'original':
        os._exit(78)
    return result
Path.unlink = crash_after_unlink
with exclusive_writer(library):
    RetainedAssets(assets).retain(data, 'text/plain', digest)
''')
    assert process.returncode == 78, process.stderr.decode(errors='replace')
    assert target.stat().st_nlink == 2
    empty = next(directory for directory in (first, second)
                 if not tuple(directory.iterdir()))
    assert retain(private) == target
    assert target.read_bytes() == DATA and target.stat().st_nlink == 1
    # No generalized cleanup: an empty directory cannot be bound to this asset.
    assert empty.is_dir() and not tuple(empty.iterdir())
    assert retain(private) == target


@pytest.mark.parametrize('known_twin', [False, True])
def test_external_hardlink_rejected_before_any_deletion(private, tmp_path, known_twin):
    _, store = private
    if known_twin:
        directory, original, target = abandoned(store)
    else:
        directory = original = None
        target = retain(private)
    external = tmp_path / 'outside-original'
    os.link(target, external)
    count = target.stat().st_nlink
    with pytest.raises(RetentionError, match='unaccounted retained asset links'):
        retain(private)
    assert target.stat().st_nlink == count
    assert external.samefile(target) and external.read_bytes() == DATA
    if directory is not None:
        assert tuple(directory.iterdir()) == (original,)
        assert original.samefile(target)


@pytest.mark.parametrize('entry_kind', ['file', 'directory'])
def test_extra_staging_entry_preserves_every_twin(private, entry_kind):
    _, store = private
    directory, original, target = abandoned(store)
    extra = directory / 'unexpected'
    extra.write_bytes(b'keep me') if entry_kind == 'file' else extra.mkdir()
    other = Path(tempfile.mkdtemp(prefix='.carr-original-', dir=store.root))
    other_original = other / 'original'
    os.link(target, other_original)
    with pytest.raises(RetentionError, match='ambiguous retained asset staging'):
        retain(private)
    assert target.stat().st_nlink == 3
    assert original.samefile(target) and other_original.samefile(target)
    assert extra.exists() and target.read_bytes() == DATA


def symlink_or_skip(source, target, *, directory=False):
    try:
        target.symlink_to(source, target_is_directory=directory)
    except (NotImplementedError, OSError) as exc:
        pytest.skip(f'symbolic links unavailable: {exc}')


def test_symlinked_staging_directory_is_not_followed(private, tmp_path):
    _, store = private
    directory, original, target = abandoned(store)
    outside = tmp_path / 'moved-original-stage'
    directory.rename(outside)
    symlink_or_skip(outside, directory, directory=True)
    with pytest.raises(RetentionError, match='invalid retained asset staging directory'):
        retain(private)
    assert directory.is_symlink() and (outside / 'original').samefile(target)
    assert target.stat().st_nlink == 2 and target.read_bytes() == DATA


def test_symlinked_staging_original_is_not_followed(private, tmp_path):
    _, store = private
    directory, original, target = abandoned(store)
    outside = tmp_path / 'moved-original'
    original.rename(outside)
    symlink_or_skip(outside, original)
    with pytest.raises(RetentionError, match='invalid retained asset staging original'):
        retain(private)
    assert original.is_symlink() and outside.samefile(target)
    assert target.stat().st_nlink == 2 and target.read_bytes() == DATA


@pytest.mark.skipif(os.name != 'posix', reason='POSIX permission bits required')
@pytest.mark.parametrize('mode', [0o755, 0o500, 0o1700])
def test_nonprivate_staging_directory_is_not_modified(private, mode):
    _, store = private
    directory, original, target = abandoned(store)
    directory.chmod(mode)
    with pytest.raises(RetentionError, match='invalid retained asset staging directory'):
        retain(private)
    assert original.samefile(target) and target.stat().st_nlink == 2
    assert directory.stat().st_mode & 0o7777 == mode


@pytest.mark.parametrize('entry', ['target', 'directory', 'original'])
def test_reparse_point_attributes_refuse_before_cleanup(private, monkeypatch, entry):
    _, store = private
    directory, original, target = abandoned(store)
    selected = {'target': target, 'directory': directory, 'original': original}[entry]
    original_lstat = Path.lstat

    def reparse_lstat(path, *args, **kwargs):
        info = original_lstat(path, *args, **kwargs)
        if path != selected:
            return info
        fields = {name: getattr(info, name) for name in dir(info) if name.startswith('st_')}
        fields['st_file_attributes'] = fields.get('st_file_attributes', 0) | 0x400
        return SimpleNamespace(**fields)

    monkeypatch.setattr(Path, 'lstat', reparse_lstat)
    with pytest.raises(RetentionError):
        retain(private)
    assert tuple(directory.iterdir()) == (original,)
    assert original.samefile(target) and target.stat().st_nlink == 2
    assert target.read_bytes() == DATA


def test_unknown_staging_name_is_not_cleaned(private):
    _, store = private
    directory, original, target = abandoned(store)
    renamed = directory.with_name('.carr-original-unrecognized-long-name')
    directory.rename(renamed)
    with pytest.raises(RetentionError, match='unaccounted retained asset links'):
        retain(private)
    assert (renamed / 'original').samefile(target)
    assert target.stat().st_nlink == 2


def test_same_bytes_other_inode_is_not_an_accounted_twin(private, tmp_path):
    _, store = private
    directory, original, target = abandoned(store)
    outside = tmp_path / 'real-twin'
    original.rename(outside)
    original.write_bytes(DATA)
    with pytest.raises(RetentionError, match='unaccounted retained asset links'):
        retain(private)
    assert not original.samefile(target) and original.read_bytes() == DATA
    assert outside.samefile(target) and target.stat().st_nlink == 2


@pytest.mark.parametrize('failure', ['payload', 'published_bytes', 'mime', 'ambiguous_mime'])
def test_mismatched_bytes_and_types_refuse_before_cleanup(private, failure):
    _, store = private
    directory, original, target = abandoned(store)
    options = {}
    if failure == 'payload':
        options['data'] = b'Different submitted snapshot'
    elif failure == 'published_bytes':
        target.write_bytes(b'Changed retained bytes')
    elif failure == 'mime':
        options['mime'] = 'application/pdf'
    else:
        target.with_suffix('.pdf').write_bytes(DATA)
    before = target.read_bytes()
    names = set(store.root.iterdir())
    with pytest.raises(RetentionError):
        retain(private, **options)
    assert set(store.root.iterdir()) == names
    assert tuple(directory.iterdir()) == (original,)
    assert original.samefile(target) and target.stat().st_nlink == 2
    assert target.read_bytes() == before


def test_unrelated_private_staging_original_is_preserved(private):
    _, store = private
    _, _, target = abandoned(store)
    unrelated = Path(tempfile.mkdtemp(prefix='.carr-original-', dir=store.root))
    other_source = unrelated / 'original'
    other_source.write_bytes(b'Unpublished separate source')
    assert retain(private) == target
    assert target.stat().st_nlink == 1
    assert other_source.read_bytes() == b'Unpublished separate source'
