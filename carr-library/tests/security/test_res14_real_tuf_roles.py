"""Real TUF role authority and recovery with generated Ed25519 keys.

No repository transport outside the test directory; no production signing keys.
"""
from datetime import datetime, timedelta, timezone

import pytest
from securesystemslib.signer import CryptoSigner
from tuf.api.exceptions import RepositoryError

from carr_library.security.updates import LocalRepositoryClient
from .conftest import bundle


@pytest.mark.parametrize('warm', [False, True], ids=['fresh-cache', 'warm-cache'])
@pytest.mark.parametrize('role', ['root', 'targets', 'snapshot', 'timestamp'])
def test_role_expiry_refuses_transfer_then_allows_new_valid_metadata(repository, tmp_path, role, warm):
    raw = bundle('B')
    repository.publish(raw)
    client = LocalRepositoryClient(tmp_path / 'cache', repository.policy())
    if warm:
        client.check(repository.root, repository.target_path)
    repository.advance()
    repository.md[role].signed.expires = datetime.now(timezone.utc) - timedelta(days=1)
    if role == 'root':
        repository.md[role].signed.version += 1
        repository.publish_root()
    repository.publish(raw, build=3)
    with pytest.raises(RepositoryError):
        client.check(repository.root, repository.target_path)
    assert list(client.downloads.iterdir()) == []
    repository.advance()
    repository.md[role].signed.expires = datetime.now(timezone.utc) + timedelta(days=10)
    if role == 'root':
        repository.md[role].signed.version += 1
        repository.publish_root()
    repository.publish(raw, build=4)
    review = client.check(repository.root, repository.target_path)
    assert review.build == 4
    verified = client.download(repository.root, repository.target_path,
        reviewed_sha256=review.sha256, reviewed_release=review)
    assert verified.path.read_bytes() == raw


@pytest.mark.parametrize('warm', [False, True], ids=['fresh-cache', 'warm-cache'])
@pytest.mark.parametrize('role', ['targets', 'snapshot', 'timestamp'])
def test_untrusted_role_key_refused_even_when_parent_hashes_match(repository, tmp_path, role, warm):
    raw = bundle('B')
    repository.publish(raw)
    client = LocalRepositoryClient(tmp_path / 'cache', repository.policy())
    if warm:
        client.check(repository.root, repository.target_path)
    approved = repository.signers[role]
    repository.signers[role] = CryptoSigner.generate_ed25519()
    repository.advance()
    # Parent metadata is regenerated from exact unauthorized signed bytes.
    repository.publish(raw, build=3)
    with pytest.raises(RepositoryError):
        client.check(repository.root, repository.target_path)
    assert not list(client.downloads.iterdir())
    repository.signers[role] = approved
    repository.advance()
    repository.publish(raw, build=4)
    review = client.check(repository.root, repository.target_path)
    assert review.build == 4
    assert client.download(repository.root, repository.target_path,
        reviewed_sha256=review.sha256, reviewed_release=review).path.read_bytes() == raw


@pytest.mark.parametrize('role', ['targets', 'snapshot', 'timestamp'])
@pytest.mark.parametrize('signatures', ['one', 'duplicate', 'two'])
def test_two_key_role_threshold_requires_distinct_authorized_signatures(
        repository, tmp_path, role, signatures, monkeypatch):
    raw = bundle('B')
    repository.publish(raw)
    client = LocalRepositoryClient(tmp_path / 'cache', repository.policy())
    client.check(repository.root, repository.target_path)
    additional = CryptoSigner.generate_ed25519()
    root = repository.md['root'].signed
    root.add_key(additional.public_key, role)
    root.roles[role].threshold = 2
    root.version += 1
    repository.publish_root()
    encode = repository.encode

    def sign(role_name):
        result = encode(role_name)
        if role_name == role and signatures != 'one':
            md = repository.md[role_name]
            md.sign(additional if signatures == 'two' else repository.signers[role_name], append=True)
            result = md.to_bytes()
        return result

    monkeypatch.setattr(repository, 'encode', sign)
    repository.advance()
    repository.publish(raw, build=3)
    if signatures != 'two':
        with pytest.raises(RepositoryError):
            client.check(repository.root, repository.target_path)
        assert not list(client.downloads.iterdir())
    else:
        review = client.check(repository.root, repository.target_path)
        assert review.build == 3
        assert client.download(repository.root, repository.target_path,
            reviewed_sha256=review.sha256, reviewed_release=review).path.read_bytes() == raw


@pytest.mark.parametrize('role', ['targets', 'snapshot'])
def test_higher_timestamp_does_not_authorize_role_version_rollback(repository, tmp_path, role):
    repository.publish(bundle(), build=2)
    client = LocalRepositoryClient(tmp_path / 'cache', repository.policy())
    client.check(repository.root, repository.target_path)
    repository.advance()
    repository.publish(bundle(), build=3)
    assert client.check(repository.root, repository.target_path).build == 3
    previous = repository.md[role].signed.version
    repository.advance()
    repository.md[role].signed.version = previous - 1
    repository.publish(bundle(), build=4)
    with pytest.raises(RepositoryError):
        client.check(repository.root, repository.target_path)
    assert not list(client.downloads.iterdir())
