"""Actual signed transfer, explicit owner config, CLI, and desktop view lifetime."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from hashlib import sha256
import json
import os
from pathlib import Path
from threading import Event
from types import SimpleNamespace

import pytest

from carr_library.security._files import TrustError
from carr_library.security.controller import TrustController
from carr_library.security.download_state import PausedDownload
from carr_library.security.update_configuration import read_configuration
from carr_library.security.updates import LocalRepositoryClient, VerifiedPackage
from carr_library.security.__main__ import main
from carr_library.ui.update_download import DownloadSession
from .conftest import bundle


class Frame:
    """Only the wx scheduling seam; production client/worker bytes remain real."""
    def __init__(self, root):
        self.library = SimpleNamespace(root=root)
        self.cancel_event = Event()
        self.executor = ThreadPoolExecutor(max_workers=1)
        self.working = self._closing = False
        self.pending = []
        self.admitted = 0

    def run_job(self, title, operation, done=None, failed=None):
        if self.working or self._closing:
            return
        self.working = True
        self.cancel_event.clear()
        self.admitted += 1
        self.pending.append((self.executor.submit(operation), done, failed))

    def drain(self):
        while self.pending:
            future, done, failed = self.pending.pop(0)
            try:
                result = future.result(timeout=10)
            except Exception as error:
                self.working = False
                failed(error)
            else:
                self.working = False
                done(result)

    def close(self):
        self.cancel_event.set()
        self.executor.shutdown(wait=True, cancel_futures=True)


class HeldProgress:
    def __init__(self):
        self.entered, self.release = Event(), Event()
        self.values = []

    def update(self, **value):
        self.values.append(value)
        if value['completed'] >= 65536 and not self.entered.is_set():
            self.entered.set()
            if not self.release.wait(5):
                raise AssertionError('The explicit test observer was not released.')


@pytest.fixture
def session_case(repository, tmp_path, integration_context):
    payload = bundle() + os.urandom(320 * 1024)
    repository.publish(payload)
    client = LocalRepositoryClient(tmp_path / 'cache', repository.policy())
    controller = TrustController(updates=client, target=repository.target_path,
                                 context=integration_context)
    release = controller.check_repository(repository.root)
    frame = Frame(tmp_path / 'library')
    messages = []
    session = DownloadSession(frame, controller, repository.root, release,
                              changed=lambda value: messages.append(value.message))
    yield frame, session, controller, release, payload, messages
    session.close()
    frame.close()


def hold_progress(monkeypatch):
    progress = HeldProgress()
    monkeypatch.setattr('carr_library.progress.current_progress', lambda: progress)
    return progress


def test_actual_pause_fresh_view_inspect_resume_and_verified_package(session_case, monkeypatch):
    frame, session, controller, release, payload, messages = session_case
    progress = hold_progress(monkeypatch)
    assert session.download()
    assert progress.entered.wait(3)
    assert session.pause() and session.busy
    progress.release.set()
    frame.drain()
    retained = session.retained
    assert type(retained) is PausedDownload and 0 < retained.received < len(payload)
    assert session.package is None and 'cannot be installed' in session.message
    session.close()
    recovered = DownloadSession(frame, controller, session.repository, release, changed=lambda _: None)
    assert recovered.inspect()
    frame.drain()
    assert recovered.retained == retained
    assert recovered.download(resume=True)
    frame.drain()
    assert type(recovered.package) is VerifiedPackage
    assert recovered.package.release == release and recovered.package.path.read_bytes() == payload
    assert recovered.retained is None
    assert controller.inspect_download(session.repository, release) is None
    assert progress.values and all(row['total'] == len(payload) for row in progress.values)
    recovered.close()


def test_cancel_discards_only_fragment_and_keeps_other_complete_package(session_case, monkeypatch):
    frame, session, controller, release, payload, _ = session_case
    sentinel = controller.updates.downloads / 'unrelated-complete.zip'
    sentinel.write_bytes(b'previous verified package sentinel')
    progress = hold_progress(monkeypatch)
    assert session.download()
    assert progress.entered.wait(3)
    assert session.cancel()
    progress.release.set()
    frame.drain()
    assert session.retained is None and session.package is None
    assert controller.inspect_download(session.repository, release) is None
    assert sentinel.read_bytes() == b'previous verified package sentinel'
    assert 'cancelled' in session.message.casefold()


@pytest.mark.parametrize('withdraw', ['close', 'frame-close', 'library', 'root'])
def test_owner_withdrawal_stops_actual_transfer_and_suppresses_late_view_callback(
        session_case, monkeypatch, withdraw):
    frame, session, controller, release, payload, messages = session_case
    progress = hold_progress(monkeypatch)
    assert session.download()
    assert progress.entered.wait(3)
    if withdraw == 'close':
        session.close()
    elif withdraw == 'frame-close':
        frame._closing = True
    elif withdraw == 'library':
        frame.library = SimpleNamespace(root=frame.library.root)
    else:
        frame.library.root = frame.library.root / 'other'
    before = list(messages)
    progress.release.set()
    frame.drain()
    assert messages == before and session.package is None
    assert controller.inspect_download(session.repository, release) is None
    assert not session.download()


def test_paused_view_close_keeps_exact_fragment_until_explicit_discard(session_case, monkeypatch):
    frame, session, controller, release, payload, _ = session_case
    progress = hold_progress(monkeypatch)
    session.download()
    assert progress.entered.wait(3)
    session.pause()
    progress.release.set()
    frame.drain()
    retained = session.retained
    session.close()
    assert controller.inspect_download(session.repository, release) == retained
    reopened = DownloadSession(frame, controller, session.repository, release, changed=lambda _: None)
    reopened.inspect()
    frame.drain()
    assert reopened.cancel()
    frame.drain()
    assert controller.inspect_download(session.repository, release) is None
    assert reopened.retained is None
    reopened.close()


def test_busy_frame_and_refused_job_never_leave_a_busy_download_view(session_case):
    frame, session, controller, release, payload, messages = session_case
    frame.working = True
    assert not session.download() and frame.admitted == 0
    frame.working = False
    frame.run_job = lambda *args, **kwargs: None
    assert not session.download()
    assert not session.busy and not session.downloading
    assert not list(controller.updates.downloads.iterdir())


def test_display_observer_failure_cannot_reverse_real_verified_publication(session_case):
    frame, session, controller, release, payload, _ = session_case
    def broken(_):
        raise OSError('PRIVATE display detail')
    session.changed = broken
    assert session.download()
    frame.drain()
    assert session.package.path.read_bytes() == payload
    assert session.observer_notice
    assert 'PRIVATE' not in session.message
    assert controller.inspect_download(session.repository, release) is None


@pytest.mark.parametrize('field,value', [('target', 'another.zip'), ('product', 'other'),
                                         ('channel', 'other')])
def test_controller_rejects_foreign_review_before_any_transfer(session_case, field, value):
    frame, session, controller, release, payload, _ = session_case
    foreign = replace(release, **{field: value})
    for action in (controller.inspect_download, controller.discard_download, controller.download_review):
        with pytest.raises(TrustError, match='exact release'):
            action(session.repository, foreign)
    assert not list(controller.updates.downloads.iterdir())


def configuration_file(repository, tmp_path, **changes):
    bootstrap = tmp_path / 'owner-root.json'
    bootstrap.write_bytes(repository.bootstrap)
    value = dict(schema='carr-update-source/1', product='carr-test', channel='stable',
                 current_build=1, target=repository.target_path,
                 bootstrap=dict(path=bootstrap.name, sha256=sha256(repository.bootstrap).hexdigest()),
                 cache='owner-cache', source=dict(kind='local', path=str(repository.root)))
    value.update(changes)
    path = tmp_path / 'owner-source.json'
    path.write_text(json.dumps(value), encoding='utf-8')
    return path, value


def test_configuration_preview_has_no_cache_or_network_then_uses_exact_captured_root(
        repository, tmp_path, monkeypatch):
    payload = bundle()
    repository.publish(payload)
    path, value = configuration_file(repository, tmp_path)
    def forbidden(*args, **kwargs):
        raise AssertionError('A local preview cannot activate network.')
    monkeypatch.setattr('socket.getaddrinfo', forbidden)
    preview = read_configuration(path)
    assert not preview.cache.exists()
    assert preview.source_sha256 == sha256(path.read_bytes()).hexdigest()
    assert value['bootstrap']['sha256'] in preview.description
    (tmp_path / 'owner-root.json').write_bytes(b'changed after review')
    path.write_bytes(b'changed after review')
    controller = preview.controller()
    release = controller.check_repository(preview.repository)
    package = controller.download_review(preview.repository, release)
    assert package.path.read_bytes() == payload


@pytest.mark.parametrize('damage', ['extra', 'root-hash', 'target', 'transport',
                                     'duplicate', 'oversize', 'traversal', 'ca-unpinned'])
def test_configuration_rejects_unreviewed_or_ambiguous_fields_without_cache(
        repository, tmp_path, damage):
    path, value = configuration_file(repository, tmp_path)
    if damage == 'extra':
        value['command'] = 'arbitrary executable is not a source'
    elif damage == 'root-hash':
        value['bootstrap']['sha256'] = '0' * 64
    elif damage == 'target':
        value['target'] = '../other.zip'
    elif damage == 'transport':
        value['source'] = dict(kind='http', url='http://example.invalid/')
    elif damage == 'traversal':
        value['bootstrap']['path'] = '../owner-root.json'
    elif damage == 'ca-unpinned':
        value['source'] = dict(kind='https', url='https://example.invalid/',
                               timeout_seconds=10, ca={'path': 'owner-root.json'})
    raw = json.dumps(value).encode()
    if damage == 'duplicate':
        raw = raw[:-1] + b', "current_build": 2}'
    elif damage == 'oversize':
        raw += b' ' * (16 * 1024)
    path.write_bytes(raw)
    with pytest.raises((TrustError, FileNotFoundError)):
        read_configuration(path)
    assert not (tmp_path / 'owner-cache').exists()


def test_https_configuration_is_explicit_inert_and_has_no_credential_field(repository, tmp_path, monkeypatch):
    source = dict(kind='https', url='https://example.invalid/owner/', timeout_seconds=10, ca=None)
    path, value = configuration_file(repository, tmp_path, source=source)
    def forbidden(*args, **kwargs):
        raise AssertionError('Configuration review contacted an endpoint.')
    monkeypatch.setattr('socket.getaddrinfo', forbidden)
    preview = read_configuration(path)
    assert preview.repository.url == source['url'] and not preview.cache.exists()
    assert source['url'] in preview.description and 'Operating-system trust store' in preview.description
    value['source']['credential'] = 'not allowed'
    path.write_text(json.dumps(value), encoding='utf-8')
    with pytest.raises(TrustError):
        read_configuration(path)


def test_cli_actual_pause_and_resume_reuses_same_signed_bytes(repository, tmp_path, capsys):
    payload = bundle() + os.urandom(320 * 1024)
    target = repository.publish(payload)
    bootstrap = tmp_path / 'cli-root.json'
    bootstrap.write_bytes(repository.bootstrap)
    args = ['--repository', str(repository.root), '--bootstrap', str(bootstrap),
            '--bootstrap-sha256', sha256(repository.bootstrap).hexdigest(),
            '--product', 'carr-test', '--channel', 'stable', '--current-build', '1',
            '--cache', str(tmp_path / 'cli-cache'), '--target', repository.target_path,
            '--reviewed-sha256', target.hashes['sha256']]
    assert main(['download-update', *args, '--pause-after-bytes', '65536']) == 0
    stopped = json.loads(capsys.readouterr().out)
    assert stopped['state'] == 'paused' and 0 < stopped['received'] < len(payload)
    assert stopped['activated'] is False and 'package' not in stopped
    assert main(['download-update', *args, '--resume']) == 0
    result = json.loads(capsys.readouterr().out)
    assert result['activated'] is False and Path(result['package']).read_bytes() == payload


@pytest.mark.parametrize('kind', [KeyboardInterrupt, SystemExit])
@pytest.mark.parametrize('where', ['admission', 'observer'])
def test_interrupted_admission_releases_only_this_view_and_allows_actual_retry(
        session_case, kind, where):
    frame, session, controller, release, payload, messages = session_case
    original_job, original_changed = frame.run_job, session.changed
    sentinel = frame.cancel_event
    def interrupt(*args, **kwargs):
        raise kind('synthetic admission interruption')
    if where == 'admission':
        frame.run_job = interrupt
    else:
        session.changed = interrupt
    with pytest.raises(kind):
        session.download()
    assert not session.busy and not session.downloading and not frame.working
    assert frame.cancel_event is sentinel and not sentinel.is_set()
    assert session.cancelled.is_set() and not list(controller.updates.downloads.iterdir())
    frame.run_job, session.changed = original_job, original_changed
    assert session.download()
    frame.drain()
    assert session.package.path.read_bytes() == payload
