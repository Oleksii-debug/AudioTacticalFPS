"""Canonical HTTPS policy and explicit GUI consent; no network in this module."""
import ast
from dataclasses import replace
from hashlib import sha256
from importlib.util import find_spec
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from carr_library.security._files import TrustError, json_bytes
from carr_library.security.controller import configured_update_controller
from carr_library.security.update_handoff import OwnerUpdateConfiguration
from carr_library.security.update_https import HTTPSRepository
from carr_library.security.updates import LocalRepositoryClient

from .test_update_handoff import configuration


@pytest.mark.parametrize('endpoint', [
    'http://example.test/updates/', 'https://user:secret@example.test/updates/',
    'https://example.test/updates/?token=secret', 'https://example.test/updates/#fragment',
    'https://example.test/updates', 'https://example.test//updates/',
    'https://example.test/a/../updates/', 'https://example.test/./updates/',
    'https://example.test/%2e%2e/updates/', 'https://example.test/%252e%252e/updates/',
    'https://example.test/a%2fb/', 'https://example.test\\@other.test/',
    'https://EXAMPLE.test/updates/', 'https://example.test./updates/',
    'https://example.test:443/updates/', 'https://example.test:0444/updates/',
    'https://127.000.000.001/updates/', 'https://2130706433/updates/',
    'https://[::1%25lo]/updates/', 'https://example.test:0/updates/',
    'https://example.test:65536/updates/', 'https://example.test/\nupdates/',
    ' https://example.test/updates/', 'https://example.test/caf\u00e9/',
    '', None, [], {},
])
def test_repository_origin_and_base_cannot_be_reinterpreted(endpoint):
    with pytest.raises(TrustError):
        HTTPSRepository(endpoint)


@pytest.mark.parametrize('endpoint', [
    'https://example.test/', 'https://example.test/updates/stable/',
    'https://127.0.0.1:4443/repository/', 'https://[::1]:4443/updates/',
])
def test_canonical_origin_and_base_remain_exact(endpoint):
    repository = HTTPSRepository(endpoint)
    assert repository.endpoint == endpoint
    assert repository.resource('file:///metadata/1.root.json', 1000) == (
        endpoint + 'metadata/1.root.json', 512000)
    assert repository.resource('file:///targets/sub/release.zip', 1000) == (
        endpoint + 'targets/sub/release.zip', 1000)


@pytest.mark.parametrize('path', [
    'https://other.test/metadata/root.json', 'http://example.test/targets/release.zip',
    'file://other/targets/release.zip', 'file:/targets/release.zip',
    'file:///../targets/release.zip', 'file:///targets/../release.zip',
    'file:///targets//release.zip', 'file:///targets/%2e%2e/release.zip',
    'file:///targets/%252e%252e/release.zip', 'file:///targets/a%2frelease.zip',
    'file:///targets/release.zip?extra=1', 'file:///targets/release.zip#fragment',
    'file:///targets/release.zip\n', 'file:///metadata/delegated.json',
    'file:///metadata/nested/root.json', 'file:///other/release.zip',
])
def test_tuf_object_text_cannot_change_origin_namespace_or_path(path):
    with pytest.raises(TrustError):
        HTTPSRepository('https://example.test/updates/').resource(path, 1000)


@pytest.mark.parametrize('value', [
    '-----BEGIN PRIVATE KEY-----\nAAAA\n-----END PRIVATE KEY-----\n',
    'verify=false', False, {}, 'x' * 32769,
    '-----BEGIN CERTIFICATE-----\nAAAA\n-----END CERTIFICATE-----\n',
])
def test_only_valid_bounded_public_ca_pem_is_admitted(value):
    with pytest.raises(TrustError):
        HTTPSRepository('https://example.test/', value)


@pytest.mark.parametrize('value', [False, 0, -.1, .001, 3601, float('inf'), float('nan'), 10**1000, '60'])
def test_deadline_must_be_finite_and_explicit(value):
    with pytest.raises(TrustError):
        HTTPSRepository('https://example.test/', timeout=value)


def _online_configuration(configuration, **changes):
    value = json.loads(configuration.raw)
    value['schema'] = 2
    value['repository'].update({'endpoint': 'https://example.test/updates/', **changes})
    raw = json_bytes(value)
    configuration.path.write_bytes(raw)
    return OwnerUpdateConfiguration(configuration.path, sha256(raw).hexdigest())


def test_schema_two_admits_only_explicit_network_policy_without_contact_or_authority(
        configuration, monkeypatch):
    from carr_library.audio import capture_process
    monkeypatch.setattr(capture_process, 'start_owned_process',
        lambda *a, **k: pytest.fail('Parsing owner configuration must not start any child.'))
    selected = _online_configuration(configuration)
    controller = configured_update_controller(selected.path, selected.sha256,
                                               SimpleNamespace(root=selected.library))
    assert type(controller.updates) is LocalRepositoryClient
    assert controller.updates.endpoint == 'https://example.test/updates/'
    assert controller.handoff.configuration.https == controller.updates.https
    assert 'https://example.test/updates/' in controller.status_text()
    assert 'explicit consent' in controller.status_text()
    assert not (selected.work / 'handoffs').exists()
    assert not (selected.work / 'managed-activation.json').exists()


@pytest.mark.parametrize('command', ['check', 'download'])
@pytest.mark.parametrize('consent', [False, None, 1, 'yes'])
def test_online_check_and_download_require_a_true_per_operation_choice(
        configuration, monkeypatch, command, consent):
    from carr_library.audio import capture_process
    selected = _online_configuration(configuration)
    client = selected.client()
    monkeypatch.setattr(capture_process, 'start_owned_process',
        lambda *a, **k: pytest.fail('Missing consent cannot start a network child.'))
    arguments = {'allow_network': consent}
    if command == 'download':
        arguments['reviewed_sha256'] = 'a' * 64
    with pytest.raises(TrustError):
        getattr(client, command)(selected.endpoint, selected.target, **arguments)
    assert not list(client.downloads.iterdir())
    assert not list(client.metadata.iterdir())


def test_same_configured_client_still_accepts_a_selected_offline_signed_repository(
        configuration, repository, monkeypatch):
    from carr_library.audio import capture_process
    repository.publish(b'The unchanged local signed repository remains supported.')
    selected = _online_configuration(configuration)
    controller = configured_update_controller(selected.path, selected.sha256,
                                               SimpleNamespace(root=selected.library))
    monkeypatch.setattr(capture_process, 'start_owned_process',
        lambda *a, **k: pytest.fail('Offline import cannot start the HTTPS worker.'))
    release = controller.check_repository(repository.root)
    package = controller.download_review(repository.root, release)
    assert package.path.read_bytes() == b'The unchanged local signed repository remains supported.'
    assert package.release == release
    assert not (selected.work / 'handoffs').exists()


def test_configured_client_refuses_another_origin_before_contact(configuration, monkeypatch):
    from carr_library.audio import capture_process
    selected = _online_configuration(configuration)
    client = selected.client()
    monkeypatch.setattr(capture_process, 'start_owned_process',
        lambda *a, **k: pytest.fail('Another origin cannot start a network child.'))
    with pytest.raises(TrustError, match='independently configured'):
        client.check('https://other.test/updates/', selected.target, allow_network=True)
    assert not list(client.metadata.iterdir())


def test_current_controller_rejects_replaced_transport_policy(configuration):
    selected = _online_configuration(configuration)
    controller = configured_update_controller(selected.path, selected.sha256,
                                               SimpleNamespace(root=selected.library))
    controller.updates.https = replace(controller.updates.https, endpoint='https://other.test/')
    with pytest.raises(TrustError, match='source changed'):
        controller.check_repository(selected.endpoint, allow_network=True)
    assert not (selected.work / 'handoffs').exists()


@pytest.mark.parametrize('change', [
    {'endpoint': 'https://example.test/../updates/'},
    {'tls_ca_pem': '-----BEGIN PRIVATE KEY-----\nAAAA\n-----END PRIVATE KEY-----'},
    {'target': '../release.zip'}, {'target': 'sub%2frelease.zip'},
    {'timeout': False}, {'timeout': 0}, {'timeout': 3601},
])
def test_schema_two_refusals_happen_before_cache_or_handoff(configuration, change):
    value = json.loads(configuration.raw)
    value['schema'] = 2
    value['repository']['endpoint'] = 'https://example.test/updates/'
    value['repository'].update(change)
    raw = json_bytes(value)
    configuration.path.write_bytes(raw)
    with pytest.raises(TrustError):
        OwnerUpdateConfiguration(configuration.path, sha256(raw).hexdigest())
    assert not (configuration.work / 'download-cache').exists()
    assert not (configuration.work / 'handoffs').exists()


def _online_button(answer, *, current=True):
    origin = Path(find_spec('carr_library.ui.trust_status').origin)
    source = ast.parse(origin.read_text(encoding='utf-8'), filename=str(origin))
    owner = next(node for node in source.body if isinstance(node, ast.ClassDef)
                 and node.name == 'TrustStatusDialog')
    method = next(node for node in owner.body if isinstance(node, ast.FunctionDef)
                  and node.name == 'on_https_update')
    calls, jobs, checks = [], [], []
    wx = SimpleNamespace(YES=1, YES_NO=2, NO_DEFAULT=4, ICON_QUESTION=8, ID_OK=9)
    def prompt(message, title, style, parent):
        calls.append((message, title, style))
        return answer
    wx.MessageBox = prompt
    def run(frame, controller, title, operation, *, done):
        jobs.append((title, operation, done))
    namespace = {'wx': wx, '_run_update_job': run,
                 'show_update_review': lambda *a: None}
    exec(compile(ast.Module(body=[method], type_ignores=[]), str(origin), 'exec'), namespace)
    controller = SimpleNamespace(updates=SimpleNamespace(endpoint='https://example.test/updates/'),
        check_repository=lambda *a, **k: checks.append((a, k)))
    dialog = SimpleNamespace(controller=controller, frame=object(), _current=lambda: current,
                             EndModal=lambda value: calls.append(('end', value)))
    return namespace['on_https_update'], dialog, calls, jobs, checks


def test_actual_online_button_defaults_no_and_decline_starts_no_job():
    callback, dialog, calls, jobs, checks = _online_button(0)
    callback(dialog)
    assert not jobs and not checks
    assert len(calls) == 1 and calls[0][2] & 4
    assert 'https://example.test/updates/' in calls[0][0]
    assert 'No update is applied' in calls[0][0]


def test_actual_online_button_carries_consent_only_to_the_explicit_checked_origin():
    callback, dialog, calls, jobs, checks = _online_button(1)
    callback(dialog)
    assert len(jobs) == 1 and calls[-1] == ('end', 9)
    stopped = lambda: False
    jobs[0][1](stopped, lambda *a: None)
    assert checks == [(('https://example.test/updates/',),
                       {'cancelled': stopped, 'allow_network': True})]


def test_actual_stale_online_dialog_cannot_prompt_or_dispatch():
    callback, dialog, calls, jobs, checks = _online_button(1, current=False)
    callback(dialog)
    assert not calls and not jobs and not checks


def test_schema_two_never_authorizes_a_network_address_inside_the_maintenance_request(
        configuration):
    from dataclasses import asdict
    import time
    from carr_library.security import update_host
    from carr_library.security.update_handoff import _directory_rows
    from carr_library.security.updates import Release
    selected = _online_configuration(configuration)
    private = selected.work / 'handoffs' / ('1' * 32)
    private.mkdir(parents=True)
    release = Release(selected.policy.product, selected.policy.channel, '0.0.synthetic', 2,
        '2' * 40, selected.policy.data_schema, selected.target, 1, '3' * 64, 'Synthetic display only.')
    value = {'schema': 1, 'nonce': '4' * 32, 'created_at': int(time.time()),
        'repository': str(private / 'repository'), 'release': asdict(release), 'restart': False,
        'library_directories': [list(row) for row in _directory_rows(selected.library)],
        'root_directories': [list(row) for row in _directory_rows(selected.root)]}
    path = private / 'request.json'
    raw = json_bytes(value)
    path.write_bytes(raw)
    request, current = update_host._request(selected, path, sha256(raw).hexdigest())
    current()
    assert request['repository'] == str(private / 'repository')
    value['repository'] = selected.endpoint
    raw = json_bytes(value)
    path.write_bytes(raw)
    with pytest.raises(TrustError, match='Invalid or expired desktop update request'):
        update_host._request(selected, path, sha256(raw).hexdigest())
