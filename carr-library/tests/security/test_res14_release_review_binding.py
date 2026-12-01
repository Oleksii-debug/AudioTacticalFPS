"""An offline review covers all signed release metadata, not just target bytes.

The updater is synthetic: these tests exercise the real client/controller,
filesystem, digest and publication paths, not TUF signature verification.
"""
from dataclasses import asdict, replace
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace

import pytest

from carr_library.delivery_contract import IntegrationContext
from carr_library.security import updates
from carr_library.security._files import TrustError
from carr_library.security.controller import TrustController, release_text


PAYLOAD = b'exact reviewed package'


@pytest.fixture
def review_client(tmp_path, monkeypatch):
    bootstrap = b'synthetic bootstrap for a projected updater'
    policy = updates.UpdatePolicy('carr-test', 'stable', bootstrap,
                                  sha256(bootstrap).hexdigest(), 1)
    client = updates.LocalRepositoryClient(tmp_path / 'cache', policy)
    controller = TrustController(updates=client, target='release.zip',
        context=IntegrationContext('carr-test', '1', 'stable'))
    info = SimpleNamespace(custom={'schema': 1, 'kind': 'carr-application',
        'product': policy.product, 'channel': policy.channel, 'version': '2.0',
        'build': 2, 'source_commit': 'a' * 40, 'data_schema': policy.data_schema,
        'notes': 'Original reviewed release notes.'}, path='release.zip',
        length=len(PAYLOAD), hashes={'sha256': sha256(PAYLOAD).hexdigest()})
    state = SimpleNamespace(calls=[], info=info)

    def verify(stream):
        assert stream.read() == PAYLOAD
    info.verify_length_and_hashes = verify

    def target(name):
        state.calls.append('target')
        assert name == info.path
        return info

    def cached(info, name):
        state.calls.append('cached')
        return Path(name).read_bytes() == PAYLOAD

    def download(info, name):
        state.calls.append('download')
        Path(name).write_bytes(PAYLOAD)

    updater = SimpleNamespace(refresh=lambda: state.calls.append('refresh'),
        get_targetinfo=target, find_cached_target=cached, download_target=download)
    monkeypatch.setattr(client, '_updater', lambda repository, cancelled: updater)
    repository = tmp_path / 'repo'
    destination = client.downloads / (info.hashes['sha256'] + '.zip')
    review = controller.check_repository(repository)
    state.calls.clear()
    return SimpleNamespace(client=client, controller=controller, repository=repository,
        review=review, info=info, state=state, destination=destination)


@pytest.mark.parametrize('cached', [False, True])
@pytest.mark.parametrize('field,value', [
    ('build', 3), ('version', '2.1'), ('source_commit', 'b' * 40),
    ('notes', 'New unreviewed release notes.'), ('target', 'renamed.zip'),
])
def test_controller_rejects_same_bytes_with_changed_signed_review(review_client, cached, field, value):
    s = review_client
    if cached:
        s.destination.write_bytes(PAYLOAD)
    if field == 'target':
        s.info.path = value
        s.controller.target = value
    else:
        s.info.custom[field] = value
    with pytest.raises(TrustError, match='changed after review'):
        s.controller.download_review(s.repository, s.review)
    assert s.state.calls == ['refresh', 'target']
    assert s.destination.exists() is cached
    assert not list(s.client.downloads.glob('.download-*'))
    if cached:
        assert s.destination.read_bytes() == PAYLOAD


@pytest.mark.parametrize('cached', [False, True])
def test_exact_review_still_admits_original_bytes(review_client, cached):
    s = review_client
    if cached:
        s.destination.write_bytes(PAYLOAD)
    result = s.controller.download_review(s.repository, s.review)
    assert result.release == s.review
    assert result.path == s.destination and result.path.read_bytes() == PAYLOAD
    assert s.state.calls == ['refresh', 'target', 'cached' if cached else 'download']


@pytest.mark.parametrize('field,value', [
    ('product', 'different-product'), ('channel', 'beta'), ('data_schema', -1),
    ('target', 'other.zip'), ('length', 1), ('sha256', '0' * 64),
    ('build', 2.0), ('data_schema', True),
])
def test_forged_review_fields_do_not_bypass_the_full_review(review_client, field, value):
    s = review_client
    review = replace(s.review, **{field: value})
    with pytest.raises(TrustError, match='changed after review'):
        s.controller.download_review(s.repository, review)
    assert s.state.calls == ['refresh', 'target']
    assert not s.destination.exists()


@pytest.mark.parametrize('review', [None, {}, SimpleNamespace(sha256=sha256(PAYLOAD).hexdigest())])
def test_controller_requires_a_typed_complete_release(review_client, review):
    s = review_client
    with pytest.raises(TrustError, match='complete release review'):
        s.controller.download_review(s.repository, review)
    assert not s.state.calls and not s.destination.exists()


def test_review_text_exposes_target_and_data_schema(review_client):
    s = review_client
    description = release_text(s.review)
    assert f'Target: {s.review.target}' in description
    assert f'Data schema: {s.review.data_schema}' in description
    assert s.review.notes in description and s.review.sha256 in description


def test_explicit_legacy_digest_only_path_remains_compatible(review_client):
    s = review_client
    result = s.client.download(s.repository, s.review.target, reviewed_sha256=s.review.sha256)
    assert result.release == s.review and result.path.read_bytes() == PAYLOAD
