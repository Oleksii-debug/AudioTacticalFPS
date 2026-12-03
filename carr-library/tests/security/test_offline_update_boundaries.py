"""Offline update transport identity and cancellation regression tests."""
from hashlib import sha256
import os
from types import SimpleNamespace

import pytest

from carr_library.security import updates
from carr_library.security._files import TrustError


def _fetch(root, cancelled=lambda: False):
    return updates._local_fetcher(root, cancelled)._fetch('file:///targets/test.zip')


@pytest.fixture
def target(tmp_path):
    root = tmp_path / 'repo'
    (root / 'targets').mkdir(parents=True)
    path = root / 'targets' / 'test.zip'
    path.write_bytes(b'old')
    return root, path


@pytest.mark.parametrize('url', [
    'file://[invalid/targets/test.zip',
    'file:///targets/%FF.zip',
    'file:///targets/te\nst.zip',
    'file:///targets/te\tst.zip',
    '\x00file:///targets/test.zip',
    b'file:///targets/test.zip',
])
def test_invalid_url_rejected_as_trust_error(target, url):
    root, _ = target
    with pytest.raises(TrustError):
        list(updates._local_fetcher(root, lambda: False)._fetch(url))


def test_valid_unicode_url_and_literal_percent(target):
    root, _ = target
    path = root / 'targets' / 'тест%.zip'
    path.write_bytes(b'valid')
    url = 'file:///targets/%D1%82%D0%B5%D1%81%D1%82%25.zip'
    assert b''.join(updates._local_fetcher(root, lambda: False)._fetch(url)) == b'valid'


def test_empty_file_respects_initial_cancellation(target):
    root, path = target
    path.write_bytes(b'')
    with pytest.raises(updates.UpdateCancelled):
        list(_fetch(root, lambda: True))


def test_cancel_after_final_block(target):
    root, _ = target
    state = {'cancelled': False}
    blocks = _fetch(root, lambda: state['cancelled'])
    assert next(blocks) == b'old'
    state['cancelled'] = True
    with pytest.raises(updates.UpdateCancelled):
        next(blocks)


@pytest.mark.parametrize('change', ['replace', 'unlink', 'link'])
def test_path_identity_after_final_block(target, change):
    root, path = target
    blocks = _fetch(root)
    assert next(blocks) == b'old'
    try:
        if change == 'replace':
            replacement = path.with_suffix('.tmp')
            replacement.write_bytes(b'new')
            os.replace(replacement, path)
        elif change == 'unlink':
            path.unlink()
        else:
            os.link(path, path.with_suffix('.alias'))
    except PermissionError:
        blocks.close()
        pytest.skip('Native filesystem prevents mutation of an open target.')
    with pytest.raises(TrustError):
        next(blocks)


def test_unchanged_target_streams_all_bytes(target):
    root, path = target
    data = b'a' * 65536 + b'b' * 65536 + b'c'
    path.write_bytes(data)
    assert b''.join(_fetch(root)) == data


@pytest.fixture
def fake_client(tmp_path, monkeypatch):
    client = object.__new__(updates.LocalRepositoryClient)
    client.cache = tmp_path
    client.downloads = tmp_path / 'downloads'
    client.downloads.mkdir()
    client.policy = object()
    digest = sha256(b'package').hexdigest()
    release = SimpleNamespace(sha256=digest, length=7)
    (client.downloads / (digest + '.zip')).write_bytes(b'package')
    state = {'cancelled': False, 'at': None, 'calls': []}

    def mark(name, value=None):
        state['calls'].append(name)
        if state['at'] == name:
            state['cancelled'] = True
        return value

    updater = SimpleNamespace(
        refresh=lambda: mark('refresh'),
        get_targetinfo=lambda target: mark('target', object()),
        find_cached_target=lambda info, destination: mark('cached', True),
    )
    monkeypatch.setattr(client, '_updater', lambda repo, cancelled: mark('updater', updater), raising=False)
    monkeypatch.setattr(updates, '_release', lambda info, policy: mark('release', release))
    monkeypatch.setattr(updates, '_verified_package', lambda release, path: mark('receipt', path))
    return client, release, state


@pytest.mark.parametrize('method,at,forbidden', [
    ('check', 'initial', 'updater'),
    ('check', 'updater', 'refresh'),
    ('check', 'refresh', 'target'),
    ('check', 'target', 'release'),
    ('check', 'release', None),
    ('download', 'initial', 'updater'),
    ('download', 'updater', 'refresh'),
    ('download', 'refresh', 'target'),
    ('download', 'target', 'release'),
    ('download', 'cached', 'receipt'),
])
def test_cancelled_check_or_download_cannot_advance(fake_client, method, at, forbidden):
    client, release, state = fake_client
    state['at'] = at
    state['cancelled'] = at == 'initial'
    kwargs = {'cancelled': lambda: state['cancelled']}
    if method == 'download':
        kwargs['reviewed_sha256'] = release.sha256
    with pytest.raises(updates.UpdateCancelled):
        getattr(client, method)(client.cache, 'test.zip', **kwargs)
    if forbidden:
        assert forbidden not in state['calls']
    assert 'receipt' not in state['calls']


def test_cached_download_returns_receipt_without_cancellation(fake_client):
    client, release, state = fake_client
    result = client.download(client.cache, 'test.zip', reviewed_sha256=release.sha256)
    assert result.read_bytes() == b'package'
    assert state['calls'] == ['updater', 'refresh', 'target', 'release', 'cached', 'receipt']
