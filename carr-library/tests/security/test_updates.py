from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import os

import pytest
from securesystemslib.signer import CryptoSigner
from tuf.api.exceptions import RepositoryError, DownloadError

from carr_library.security._files import TrustError
from carr_library.security.updates import LocalRepositoryClient, UpdateCancelled, _local_fetcher
from carr_library.storage.revisions import SCHEMAS
from .conftest import Repository, bundle


def test_real_tuf_metadata_and_download_are_bound_to_independent_root_and_exact_review(repository, tmp_path):
    package_bytes = bundle()
    target = repository.publish(package_bytes)
    client = LocalRepositoryClient(tmp_path / 'cache', repository.policy())
    review = client.check(repository.root, repository.target_path)
    assert review.sha256 == target.hashes['sha256']
    assert review.build == 2 and review.source_commit == '2' * 40
    assert review.data_schema == max(SCHEMAS)
    with pytest.raises(TrustError, match='changed after review'):
        client.download(repository.root, repository.target_path, reviewed_sha256='0' * 64)
    downloaded = client.download(repository.root, repository.target_path, reviewed_sha256=review.sha256)
    assert downloaded.path.read_bytes() == package_bytes
    assert downloaded.path.stat().st_nlink == 1
    assert client.download(repository.root, repository.target_path, reviewed_sha256=review.sha256) == downloaded


@pytest.mark.parametrize('custom', [
    {'product': 'other'}, {'channel': 'preview'}, {'build': 1},
    {'data_schema': max(SCHEMAS) + 1}, {'source_commit': 'unbound'}, {'schema': 2},
    {'extra_command': 'run-this'}, {'version': '../other'},
])
def test_signed_wrong_product_channel_schema_or_downgrade_is_refused(repository, tmp_path, custom):
    repository.publish(bundle(), custom=custom)
    client = LocalRepositoryClient(tmp_path / 'cache', repository.policy())
    with pytest.raises(TrustError):
        client.check(repository.root, repository.target_path)


def test_unknown_publisher_cannot_replace_bootstrap_even_with_matching_cache_name(repository, tmp_path):
    repository.publish(bundle())
    alien = Repository(tmp_path / 'alien')
    alien.publish(bundle())
    client = LocalRepositoryClient(tmp_path / 'cache', repository.policy())
    (client.metadata / 'root.json').write_bytes(alien.bootstrap)
    with pytest.raises((RepositoryError, DownloadError)):
        client.check(alien.root, alien.target_path)
    assert client.check(repository.root, repository.target_path).build == 2


def test_tuf_rejects_expired_and_rolled_back_timestamp(repository, tmp_path):
    repository.publish(bundle())
    client = LocalRepositoryClient(tmp_path / 'cache', repository.policy())
    original = (repository.root / 'metadata' / 'timestamp.json').read_bytes()
    client.check(repository.root, repository.target_path)
    repository.advance()
    repository.publish(bundle(), build=3)
    assert client.check(repository.root, repository.target_path).build == 3
    (repository.root / 'metadata' / 'timestamp.json').write_bytes(original)
    with pytest.raises(RepositoryError):
        client.check(repository.root, repository.target_path)
    repository.md['timestamp'].signed.expires = datetime.now(timezone.utc) - timedelta(seconds=1)
    repository.md['timestamp'].signed.version += 1
    repository.flush()
    with pytest.raises(RepositoryError):
        client.check(repository.root, repository.target_path)


def test_tuf_rejects_mixed_metadata_and_tampered_target(repository, tmp_path):
    target = repository.publish(bundle())
    client = LocalRepositoryClient(tmp_path / 'cache', repository.policy())
    review = client.check(repository.root, repository.target_path)
    path = repository.root / 'targets' / (target.hashes['sha256'] + '.' + repository.target_path)
    path.write_bytes(b'x' * target.length)
    with pytest.raises(RepositoryError):
        client.download(repository.root, repository.target_path, reviewed_sha256=review.sha256)
    assert list(client.downloads.iterdir()) == []
    repository.advance()
    repository.publish(bundle(), build=3)
    (repository.root / 'metadata' / '2.snapshot.json').write_bytes(b'{}')
    with pytest.raises(RepositoryError):
        client.check(repository.root, repository.target_path)


@pytest.mark.parametrize('dual_signed', [True, False])
def test_tuf_root_rotation_requires_previous_and_new_authority(repository, tmp_path, dual_signed):
    repository.publish(bundle())
    client = LocalRepositoryClient(tmp_path / 'cache', repository.policy())
    client.check(repository.root, repository.target_path)
    old = repository.signers['root']
    new = CryptoSigner.generate_ed25519()
    root = repository.md['root'].signed
    root.roles['root'].keyids.clear()
    root.add_key(new.public_key, 'root')
    root.version += 1
    repository.signers['root'] = new
    repository.publish_root(old if dual_signed else None)
    if dual_signed:
        assert client.check(repository.root, repository.target_path).build == 2
    else:
        with pytest.raises(RepositoryError):
            client.check(repository.root, repository.target_path)


@pytest.mark.parametrize('url', [
    'https://example.invalid/targets/release.zip', 'file://host/metadata/root.json',
    'file:///targets/../../outside', 'file:///targets/%2e%2e/outside',
    'file:///targets/a.zip?redirect=http://invalid', 'file:///targets/a.zip#fragment',
])
def test_local_fetcher_has_no_network_or_redirect_fallback(repository, url):
    fetcher = _local_fetcher(repository.root, lambda: False)
    with pytest.raises((TrustError, DownloadError)):
        list(fetcher.fetch(url))


def test_cancelled_download_leaves_no_published_package(repository, tmp_path):
    repository.publish(bundle())
    client = LocalRepositoryClient(tmp_path / 'cache', repository.policy())
    review = client.check(repository.root, repository.target_path)
    with pytest.raises((UpdateCancelled, DownloadError)):
        client.download(repository.root, repository.target_path, reviewed_sha256=review.sha256, cancelled=lambda: True)
    assert list(client.downloads.iterdir()) == []


def test_linked_repository_target_rejected(repository, tmp_path):
    target = repository.publish(bundle())
    path = repository.root / 'targets' / (target.hashes['sha256'] + '.' + repository.target_path)
    os.link(path, tmp_path / 'alias.zip')
    client = LocalRepositoryClient(tmp_path / 'cache', repository.policy())
    review = client.check(repository.root, repository.target_path)
    with pytest.raises((TrustError, DownloadError)):
        client.download(repository.root, repository.target_path, reviewed_sha256=review.sha256)


def test_fetcher_resource_cap_is_independent_of_signed_length(repository):
    (repository.root / 'targets' / 'large.zip').write_bytes(b'123')
    fetcher = _local_fetcher(repository.root, lambda: False, max_target_bytes=2)
    with pytest.raises((TrustError, DownloadError), match='resource budget'):
        list(fetcher.fetch('file:///targets/large.zip'))


def _resumable_target():
    """A real bounded ZIP, large enough to interrupt between actual file writes."""
    import io
    import zipfile
    output = io.BytesIO()
    with zipfile.ZipFile(output, 'w', compression=zipfile.ZIP_STORED) as archive:
        archive.writestr('payload.bin', bytes(range(251)) * 1200)
    return output.getvalue()


def _interrupted_target(repository, tmp_path, *, stop_at=65536):
    raw = _resumable_target()
    target = repository.publish(raw)
    client = LocalRepositoryClient(tmp_path / 'cache', repository.policy())
    review = client.check(repository.root, repository.target_path)
    partial = client.downloads / ('.partial-' + review.sha256 + '.zip')
    stopped = []
    def cancelled():
        assert not stopped, 'Cancellation must not be queried again after it has refused the operation.'
        if partial.exists() and partial.stat().st_size >= stop_at:
            stopped.append(partial.stat().st_size)
            return True
        return False
    with pytest.raises(UpdateCancelled):
        client.download(repository.root, repository.target_path, reviewed_sha256=review.sha256,
                        cancelled=cancelled)
    assert stopped == [stop_at]
    assert partial.read_bytes() == raw[:stop_at]
    assert partial.stat().st_nlink == 1
    assert list(client.downloads.iterdir()) == [partial]
    return client, review, partial, raw, target


def test_cancelled_actual_copy_retains_inert_prefix_and_fresh_client_appends_only_suffix(repository, tmp_path, monkeypatch):
    from carr_library.security import updates
    client, review, partial, raw, target = _interrupted_target(repository, tmp_path)
    inode = (partial.stat().st_dev, partial.stat().st_ino)
    writes = []
    original_fdopen = updates.os.fdopen
    class ObservedFile:
        def __init__(self, stream):
            self.stream = stream
        def __enter__(self):
            self.stream.__enter__()
            return self
        def __exit__(self, *args):
            return self.stream.__exit__(*args)
        def __getattr__(self, name):
            return getattr(self.stream, name)
        def write(self, value):
            writes.append((self.stream.tell(), len(value)))
            return self.stream.write(value)
    def fdopen(fd, *args, **kwargs):
        info = os.fstat(fd)
        stream = original_fdopen(fd, *args, **kwargs)
        return ObservedFile(stream) if (info.st_dev, info.st_ino) == inode else stream
    monkeypatch.setattr(updates.os, 'fdopen', fdopen)
    restarted = LocalRepositoryClient(client.cache, repository.policy())
    package = restarted.download(repository.root, repository.target_path, reviewed_sha256=review.sha256)
    assert package.path.read_bytes() == raw
    assert package.release == review
    assert writes and writes[0][0] == 65536
    assert all(offset >= 65536 for offset, size in writes)
    assert sum(size for offset, size in writes) == len(raw) - 65536
    assert not partial.exists()
    assert list(client.downloads.iterdir()) == [package.path]


def test_fresh_python_process_resumes_real_prefix_with_same_independent_root(repository, tmp_path):
    from pathlib import Path
    import subprocess
    import sys
    import carr_library
    client, review, partial, raw, target = _interrupted_target(repository, tmp_path)
    bootstrap = tmp_path / 'independent-root.json'
    bootstrap.write_bytes(repository.bootstrap)
    origin = Path(carr_library.__file__).resolve()
    client_origin = Path(sys.modules[LocalRepositoryClient.__module__].__file__).resolve()
    code = """
from hashlib import sha256
import importlib.util
import json, os, pathlib, socket, sys
repository, cache, bootstrap, digest, origin, client_origin = sys.argv[1:]
assert sys.flags.isolated and sys.dont_write_bytecode
def offline_network(*args, **kwargs):
    raise AssertionError('The offline resume child must not access a network.')
def checked_network(event, args):
    if event in ('socket.getaddrinfo', 'socket.connect', 'socket.bind', 'socket.sendto',
                 'socket.sendmsg', 'socket.gethostbyname', 'socket.gethostbyaddr',
                 'socket.getnameinfo'):
        offline_network()
sys.addaudithook(checked_network)
socket.socket.connect = offline_network
socket.socket.connect_ex = offline_network
socket.create_connection = offline_network
socket.getaddrinfo = offline_network
# Bind only the exact package already imported by the parent, including when
# the selected test process is using a genuinely installed package.
package_file = pathlib.Path(origin).resolve(strict=True)
package_spec = importlib.util.spec_from_file_location('carr_library', package_file,
    submodule_search_locations=[str(package_file.parent)])
package = importlib.util.module_from_spec(package_spec)
sys.modules['carr_library'] = package
package_spec.loader.exec_module(package)
import carr_library
from carr_library.security.updates import LocalRepositoryClient, UpdatePolicy
assert pathlib.Path(carr_library.__file__).resolve() == pathlib.Path(origin)
assert pathlib.Path(sys.modules[LocalRepositoryClient.__module__].__file__).resolve() == pathlib.Path(client_origin)
raw = pathlib.Path(bootstrap).read_bytes()
policy = UpdatePolicy('carr-test', 'stable', raw, sha256(raw).hexdigest(), 1,
                      max_package_bytes=1024**2, max_unpacked_bytes=2*1024**2, max_files=100)
package = LocalRepositoryClient(cache, policy).download(repository, 'release.zip', reviewed_sha256=digest)
print(json.dumps({'pid': os.getpid(), 'path': str(package.path), 'sha256': sha256(package.path.read_bytes()).hexdigest()}))
"""
    completed = subprocess.run([sys.executable, '-I', '-B', '-X', 'utf8', '-c', code,
                                str(repository.root), str(client.cache), str(bootstrap),
                                review.sha256, str(origin), str(client_origin)],
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               timeout=20, check=True, text=True, encoding='utf-8')
    receipt = json.loads(completed.stdout)
    assert receipt['pid'] != os.getpid()
    assert receipt['sha256'] == sha256(raw).hexdigest()
    assert Path(receipt['path']).read_bytes() == raw
    assert not partial.exists()
    assert completed.stderr == ''


def test_complete_unpublished_copy_remains_inert_until_fresh_full_verification(repository, tmp_path):
    raw = _resumable_target()
    client, review, partial, raw, target = _interrupted_target(repository, tmp_path, stop_at=len(raw))
    assert not (client.downloads / (review.sha256 + '.zip')).exists()
    package = LocalRepositoryClient(client.cache, repository.policy()).download(
        repository.root, repository.target_path, reviewed_sha256=review.sha256)
    assert package.path.read_bytes() == raw
    assert not partial.exists()


def test_non_aligned_crash_prefix_is_compared_before_resuming_actual_suffix(repository, tmp_path):
    client, review, partial, raw, target = _interrupted_target(repository, tmp_path)
    with partial.open('ab') as stream:
        stream.write(raw[65536:65553])
        stream.flush()
        os.fsync(stream.fileno())
    assert partial.stat().st_size == 65553
    package = LocalRepositoryClient(client.cache, repository.policy()).download(
        repository.root, repository.target_path, reviewed_sha256=review.sha256)
    assert package.path.read_bytes() == raw
    assert not partial.exists()


@pytest.mark.parametrize('change', ['prefix', 'shorter', 'larger'])
def test_changed_retained_prefix_refuses_without_publishing_or_overwriting_it(repository, tmp_path, change):
    client, review, partial, raw, target = _interrupted_target(repository, tmp_path)
    changed = bytearray(partial.read_bytes())
    if change == 'prefix':
        changed[19] ^= 1
    elif change == 'shorter':
        changed = changed[:100]
        changed[19] ^= 1
    else:
        changed = bytearray(raw + b'x')
    partial.write_bytes(changed)
    before = partial.read_bytes()
    with pytest.raises(TrustError, match='prefix'):
        LocalRepositoryClient(client.cache, repository.policy()).download(
            repository.root, repository.target_path, reviewed_sha256=review.sha256)
    assert partial.read_bytes() == before
    assert not (client.downloads / (review.sha256 + '.zip')).exists()


@pytest.mark.parametrize('change', ['prefix', 'suffix', 'short', 'long'])
def test_changed_repository_bytes_cannot_complete_a_retained_download(repository, tmp_path, change):
    client, review, partial, raw, target = _interrupted_target(repository, tmp_path)
    source = repository.root / 'targets' / (target.hashes['sha256'] + '.' + repository.target_path)
    changed = bytearray(raw)
    if change == 'prefix':
        changed[19] ^= 1
    elif change == 'suffix':
        changed[-19] ^= 1
    elif change == 'short':
        changed = changed[:-19]
    else:
        changed.extend(b'not in the signed target')
    source.write_bytes(changed)
    with pytest.raises((TrustError, RepositoryError, DownloadError)):
        LocalRepositoryClient(client.cache, repository.policy()).download(
            repository.root, repository.target_path, reviewed_sha256=review.sha256)
    assert not (client.downloads / (review.sha256 + '.zip')).exists()
    if change == 'prefix':
        assert partial.read_bytes() == raw[:65536]


def test_changed_signed_target_requires_new_review_and_does_not_reuse_old_partial_authority(repository, tmp_path):
    client, review, partial, raw, target = _interrupted_target(repository, tmp_path)
    old = partial.read_bytes()
    repository.advance()
    new = raw + b'\nnew signed target'
    repository.publish(new, build=3)
    with pytest.raises(TrustError, match='changed after review'):
        LocalRepositoryClient(client.cache, repository.policy()).download(
            repository.root, repository.target_path, reviewed_sha256=review.sha256)
    assert partial.read_bytes() == old
    restarted = LocalRepositoryClient(client.cache, repository.policy())
    changed_review = restarted.check(repository.root, repository.target_path)
    assert changed_review.sha256 != review.sha256
    package = restarted.download(repository.root, repository.target_path,
                                 reviewed_sha256=changed_review.sha256)
    assert package.path.read_bytes() == new
    assert partial.read_bytes() == old
    assert package.release.build == 3


def test_expired_fresh_metadata_refuses_before_resuming_existing_bytes(repository, tmp_path):
    client, review, partial, raw, target = _interrupted_target(repository, tmp_path)
    before = partial.read_bytes()
    repository.md['timestamp'].signed.expires = datetime.now(timezone.utc) - timedelta(seconds=1)
    repository.md['timestamp'].signed.version += 1
    repository.flush()
    with pytest.raises(RepositoryError):
        LocalRepositoryClient(client.cache, repository.policy()).download(
            repository.root, repository.target_path, reviewed_sha256=review.sha256)
    assert partial.read_bytes() == before
    assert not (client.downloads / (review.sha256 + '.zip')).exists()


@pytest.mark.parametrize('kind', ['hardlink', 'directory'])
def test_linked_or_nonfile_partial_is_not_opened_for_resume(repository, tmp_path, kind):
    client, review, partial, raw, target = _interrupted_target(repository, tmp_path)
    if kind == 'hardlink':
        alias = tmp_path / 'partial-alias.zip'
        os.link(partial, alias)
    else:
        partial.unlink()
        partial.mkdir()
        (partial / 'foreign.txt').write_bytes(b'owned by someone else')
    with pytest.raises(TrustError):
        LocalRepositoryClient(client.cache, repository.policy()).download(
            repository.root, repository.target_path, reviewed_sha256=review.sha256)
    assert not (client.downloads / (review.sha256 + '.zip')).exists()
    if kind == 'hardlink':
        assert alias.read_bytes() == raw[:65536] == partial.read_bytes()
    else:
        assert (partial / 'foreign.txt').read_bytes() == b'owned by someone else'


@pytest.mark.parametrize('metadata_visibility', ['native', 'delayed'], ids=['native-times', 'delayed-times'])
def test_partial_mutation_during_resumed_copy_fails_before_target_publication(
        repository, tmp_path, monkeypatch, metadata_visibility):
    from carr_library.security import updates
    client, review, partial, raw, target = _interrupted_target(repository, tmp_path)
    if metadata_visibility == 'delayed':
        # Keep real files, descriptors, sizes and inode/link checks. Only the
        # timestamp observation is delayed, as Windows permits while writing.
        original_file_info, original_fstat = updates.file_info, updates.os.fstat
        before = original_file_info(partial)
        identity = before.st_dev, before.st_ino
        class DelayedTimes:
            def __init__(self, actual):
                self.actual = actual
            def __getattr__(self, name):
                if name in ('st_mtime_ns', 'st_ctime_ns'):
                    return getattr(before, name)
                return getattr(self.actual, name)
        def delayed(actual):
            return DelayedTimes(actual) if (actual.st_dev, actual.st_ino) == identity else actual
        monkeypatch.setattr(updates, 'file_info', lambda path: delayed(original_file_info(path)))
        monkeypatch.setattr(updates.os, 'fstat', lambda fd: delayed(original_fstat(fd)))
    changed = []
    def mutate():
        if not changed and partial.exists() and partial.stat().st_size > 65536:
            with partial.open('r+b') as stream:
                stream.seek(17)
                stream.write(b'foreign')
                stream.flush()
                os.fsync(stream.fileno())
            changed.append(True)
        return False
    with pytest.raises(TrustError, match='prefix changed'):
        client.download(repository.root, repository.target_path, reviewed_sha256=review.sha256,
                        cancelled=mutate)
    assert changed == [True]
    assert partial.read_bytes()[17:24] == b'foreign'
    assert not (client.downloads / (review.sha256 + '.zip')).exists()


def test_existing_cache_lock_excludes_a_second_resume_owner(repository, tmp_path):
    from carr_library.security._files import BusyError, locked
    client, review, partial, raw, target = _interrupted_target(repository, tmp_path)
    before = partial.read_bytes()
    with locked(client.cache):
        with pytest.raises(BusyError):
            LocalRepositoryClient(client.cache, repository.policy()).download(
                repository.root, repository.target_path, reviewed_sha256=review.sha256)
    assert partial.read_bytes() == before


def test_low_disk_refusal_retains_original_checkpoint(repository, tmp_path, monkeypatch):
    from collections import namedtuple
    from carr_library.security import updates
    client, review, partial, raw, target = _interrupted_target(repository, tmp_path)
    before = partial.read_bytes()
    Usage = namedtuple('Usage', 'total used free')
    monkeypatch.setattr(updates.shutil, 'disk_usage', lambda path: Usage(100, 100, 0))
    with pytest.raises(TrustError, match='free space'):
        client.download(repository.root, repository.target_path, reviewed_sha256=review.sha256)
    assert partial.read_bytes() == before
    assert not (client.downloads / (review.sha256 + '.zip')).exists()


def test_complete_cache_is_reused_without_reopening_payload_and_cancellation_still_wins(repository, tmp_path, monkeypatch):
    from tuf.ngclient import Updater
    client, review, partial, raw, target = _interrupted_target(repository, tmp_path)
    package = client.download(repository.root, repository.target_path, reviewed_sha256=review.sha256)
    source = repository.root / 'targets' / (target.hashes['sha256'] + '.' + repository.target_path)
    source.unlink()
    assert LocalRepositoryClient(client.cache, repository.policy()).download(
        repository.root, repository.target_path, reviewed_sha256=review.sha256) == package
    original = Updater.find_cached_target
    verified, stopped = [], []
    def check_cache(self, *args, **kwargs):
        result = original(self, *args, **kwargs)
        verified.append(result)
        return result
    def cancelled():
        assert not stopped
        if verified:
            stopped.append(True)
            return True
        return False
    monkeypatch.setattr(Updater, 'find_cached_target', check_cache)
    with pytest.raises(UpdateCancelled):
        LocalRepositoryClient(client.cache, repository.policy()).download(
            repository.root, repository.target_path, reviewed_sha256=review.sha256, cancelled=cancelled)
    assert stopped == [True]
    assert verified == [str(package.path)]
    assert package.path.read_bytes() == raw
    assert list(client.downloads.iterdir()) == [package.path]


def test_cancellation_during_final_full_hash_verification_prevents_publication(repository, tmp_path, monkeypatch):
    from tuf.api.metadata import TargetFile
    raw = _resumable_target()
    repository.publish(raw)
    client = LocalRepositoryClient(tmp_path / 'cache', repository.policy())
    review = client.check(repository.root, repository.target_path)
    verified, stopped = [], []
    original = TargetFile.verify_length_and_hashes
    def verify(self, *args, **kwargs):
        answer = original(self, *args, **kwargs)
        verified.append(self.path)
        return answer
    def cancelled():
        assert not stopped
        if len(verified) == 2:
            stopped.append(True)
            return True
        return False
    monkeypatch.setattr(TargetFile, 'verify_length_and_hashes', verify)
    with pytest.raises(UpdateCancelled):
        client.download(repository.root, repository.target_path, reviewed_sha256=review.sha256,
                        cancelled=cancelled)
    assert verified == [repository.target_path, repository.target_path]
    assert stopped == [True]
    partial = client.downloads / ('.partial-' + review.sha256 + '.zip')
    assert partial.read_bytes() == raw
    assert list(client.downloads.iterdir()) == [partial]


def test_late_partial_mutation_during_real_tuf_verification_preserves_foreign_bytes(
        repository, tmp_path, monkeypatch):
    from carr_library.security import updates
    from tuf.api.exceptions import LengthOrHashMismatchError
    from tuf.api.metadata import TargetFile
    client, review, partial, raw, target = _interrupted_target(repository, tmp_path)
    original_file_info, original_fstat = updates.file_info, updates.os.fstat
    before = original_file_info(partial)
    identity = before.st_dev, before.st_ino
    class DelayedTimes:
        def __init__(self, actual):
            self.actual = actual
        def __getattr__(self, name):
            if name in ('st_mtime_ns', 'st_ctime_ns'):
                return getattr(before, name)
            return getattr(self.actual, name)
    def delayed(actual):
        return DelayedTimes(actual) if (actual.st_dev, actual.st_ino) == identity else actual
    monkeypatch.setattr(updates, 'file_info', lambda path: delayed(original_file_info(path)))
    monkeypatch.setattr(updates.os, 'fstat', lambda fd: delayed(original_fstat(fd)))
    original_verify = TargetFile.verify_length_and_hashes
    verified = []
    foreign = bytearray(raw)
    foreign[17:24] = b'foreign'
    def verify(self, stream):
        info = original_fstat(stream.fileno())
        assert self.path == repository.target_path
        assert (info.st_dev, info.st_ino) == identity
        assert partial.read_bytes() == raw
        assert not verified
        with partial.open('r+b') as writer:
            writer.seek(17)
            writer.write(b'foreign')
            writer.flush()
            os.fsync(writer.fileno())
        verified.append(self.path)
        return original_verify(self, stream)
    monkeypatch.setattr(TargetFile, 'verify_length_and_hashes', verify)
    with pytest.raises(LengthOrHashMismatchError):
        client.download(repository.root, repository.target_path, reviewed_sha256=review.sha256)
    assert verified == [repository.target_path]
    assert partial.read_bytes() == bytes(foreign)
    assert not (client.downloads / (review.sha256 + '.zip')).exists()
    assert list(client.downloads.iterdir()) == [partial]
