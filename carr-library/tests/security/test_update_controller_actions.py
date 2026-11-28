"""Explicit offline Apply configuration uses the current client and authority."""
from dataclasses import replace
from hashlib import sha256
import json
from types import SimpleNamespace

import pytest

from carr_library.delivery_contract import IntegrationContext
from carr_library.security.controller import TrustController, configured_update_controller
from carr_library.security._files import TrustError, json_bytes
from carr_library.security.updates import LocalRepositoryClient
from carr_library.security.update_handoff import ConfiguredRepositoryClient, OwnerUpdateConfiguration
from carr_library.security.update_runtime import UpdateHostProvisioning

from .test_update_handoff import configuration
from .test_update_runtime import recipe, _portable_bootstrap


def _controller(configuration):
    return configured_update_controller(configuration.path, configuration.sha256,
        SimpleNamespace(root=configuration.library))


def test_unconfigured_status_never_creates_update_authority_or_contacts_a_site(monkeypatch):
    import socket
    monkeypatch.setattr(socket, 'create_connection',
        lambda *a, **k: pytest.fail('Default status must remain entirely local.'))
    controller = TrustController()
    assert controller.updates is None and controller.handoff is None
    assert controller.provisioning is None
    assert 'No signed update source' in controller.status_text()


def test_explicit_current_library_obtains_only_actual_tuf_package_capability(configuration, repository):
    repository.publish(b'Exact synthetic signed target; never execute.')
    controller = _controller(configuration)
    release = controller.check_repository(repository.root)
    package = controller.download_review(repository.root, release)
    assert package.release == release
    assert package.path.read_bytes() == b'Exact synthetic signed target; never execute.'
    assert type(controller.updates) is ConfiguredRepositoryClient
    assert type(controller.updates.local) is LocalRepositoryClient and controller.updates.online is None
    assert controller.handoff is not None and controller.provisioning is None
    assert controller.update_library.root == configuration.library
    assert not (configuration.work / 'handoffs').exists()


def test_wrong_library_is_refused_before_creating_update_cache(configuration, tmp_path):
    other = tmp_path / 'other-library'
    other.mkdir()
    with pytest.raises(TrustError, match='another selected library'):
        configured_update_controller(configuration.path, configuration.sha256, SimpleNamespace(root=other))
    assert not (configuration.work / 'download-cache').exists()


@pytest.mark.parametrize('scope', ['library', 'runtime', 'work'])
def test_stale_same_byte_directory_scope_refuses_before_client_or_handoff(configuration, monkeypatch, scope):
    controller = _controller(configuration)
    target = getattr(configuration, scope)
    target.rename(target.with_name('retained-' + scope))
    target.mkdir()
    monkeypatch.setattr(controller.updates, 'check',
        lambda *a, **k: pytest.fail('Stale scope cannot check.'))
    monkeypatch.setattr(controller.handoff, 'prepare',
        lambda *a, **k: pytest.fail('Stale scope cannot Apply.'))
    with pytest.raises(TrustError):
        controller.check_repository('explicit-selection')
    with pytest.raises(TrustError):
        controller.prepare_apply('explicit-selection', object())


def test_explicit_preparation_changes_only_this_controller_to_verified_apply_service(recipe, monkeypatch):
    calls = _portable_bootstrap(monkeypatch, recipe)
    controller = configured_update_controller(recipe.path, recipe.sha256, recipe.fixture_library)
    policy, target = controller.updates.policy, controller.target
    assert controller.provisioning is not None and controller.handoff is None
    result = controller.prepare_update_host()
    assert len(calls) == 2 and result['status'] == 'PREPARED'
    assert controller.provisioning is None and controller.handoff is not None
    assert type(controller.updates) is ConfiguredRepositoryClient
    assert type(controller.updates.local) is LocalRepositoryClient and controller.updates.online is None
    assert controller.updates.policy == policy and controller.target == target
    assert controller.handoff.configuration.sha256 == result['configuration_sha256']
    assert controller.update_library is recipe.fixture_library
    assert (recipe.root / 'app/version.txt').read_bytes() == b'3.1.0'


def test_update_check_outage_preserves_reading_permission_and_starts_no_apply(configuration, monkeypatch):
    controller = _controller(configuration)
    failure = OSError('Synthetic unavailable offline repository')
    def unavailable(*args, **kwargs):
        raise failure
    monkeypatch.setattr(controller.updates, 'check', unavailable)
    with pytest.raises(OSError) as caught:
        controller.check_repository('explicit repository')
    assert caught.value is failure
    assert controller.entitlement is None and controller.refresh is None
    assert 'Updates and renewal never remove access' in controller.status_text()
    assert not (configuration.work / 'managed-activation.json').exists()
    assert not (configuration.work / 'handoffs').exists()


@pytest.mark.parametrize('kind', ['prepared', 'recipe'])
@pytest.mark.parametrize('field', ['endpoint', 'tls_ca_pem'])
def test_owner_configuration_refuses_insecure_site_or_unbound_tls_trust(request, kind, field):
    # Each variant owns only its intended runtime; the two fixtures deliberately
    # use the same private destination name and must not coexist in one case.
    selected = request.getfixturevalue('configuration' if kind == 'prepared' else 'recipe')
    value = json.loads(selected.raw)
    value['repository'][field] = ('http://synthetic.invalid/updates/' if field == 'endpoint'
                                  else 'Unreviewed trust material')
    raw = json_bytes(value)
    selected.path.write_bytes(raw)
    loader = OwnerUpdateConfiguration if kind == 'prepared' else UpdateHostProvisioning
    with pytest.raises(TrustError, match='Invalid (configured HTTPS repository|explicit update transport configuration)'):
        loader(selected.path, sha256(raw).hexdigest())
    assert not (selected.work / 'handoffs').exists()
    if kind == 'recipe':
        assert not selected.destination.exists()


@pytest.mark.parametrize('field', ['handoff', 'provisioning'])
def test_controller_requires_the_real_current_handoff_or_preparation_service(configuration, field):
    client = configuration.client()
    context = IntegrationContext(client.policy.product, str(client.policy.current_build), client.policy.channel)
    with pytest.raises(TrustError, match='requires|Preparation'):
        TrustController(updates=client, target=configuration.target, context=context,
                        **{field: object()})


def test_apply_cannot_change_the_independently_selected_download_policy(configuration, tmp_path):
    controller = _controller(configuration)
    other_policy = replace(controller.updates.policy, channel='another-channel')
    other = LocalRepositoryClient(tmp_path / 'other-cache', other_policy)
    context = IntegrationContext(other_policy.product, str(other_policy.current_build), other_policy.channel)
    with pytest.raises(TrustError, match='same independently trusted publisher policy'):
        TrustController(updates=other, target=controller.target, context=context, handoff=controller.handoff)
    assert not (configuration.work / 'handoffs').exists()
