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
from carr_library.security.update_handoff import OwnerUpdateConfiguration

from .test_update_handoff import configuration


def _controller(configuration):
    return configured_update_controller(configuration.path, configuration.sha256,
        SimpleNamespace(root=configuration.library))


def test_unconfigured_status_never_creates_update_authority_or_contacts_a_site(monkeypatch):
    import socket
    monkeypatch.setattr(socket, 'create_connection',
        lambda *a, **k: pytest.fail('Default status must remain entirely local.'))
    controller = TrustController()
    assert controller.updates is None and controller.handoff is None
    assert not hasattr(controller, 'provisioning')
    assert 'No signed update source' in controller.status_text()


def test_explicit_current_library_obtains_only_actual_tuf_package_capability(configuration, repository):
    repository.publish(b'Exact synthetic signed target; never execute.')
    controller = _controller(configuration)
    release = controller.check_repository(repository.root)
    package = controller.download_review(repository.root, release)
    assert package.release == release
    assert package.path.read_bytes() == b'Exact synthetic signed target; never execute.'
    assert type(controller.updates) is LocalRepositoryClient
    assert controller.handoff is not None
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


@pytest.mark.parametrize('field', ['endpoint', 'tls_ca_pem'])
def test_local_apply_never_reinterprets_network_configuration(configuration, field):
    value = json.loads(configuration.raw)
    value['repository'][field] = ('https://synthetic.invalid/updates/' if field == 'endpoint'
                                  else 'Unreviewed trust material')
    raw = json_bytes(value)
    configuration.path.write_bytes(raw)
    with pytest.raises(TrustError, match='only a selected offline repository'):
        OwnerUpdateConfiguration(configuration.path, sha256(raw).hexdigest())
    assert not (configuration.work / 'handoffs').exists()


def test_controller_requires_the_real_current_handoff_service(configuration):
    client = configuration.client()
    context = IntegrationContext(client.policy.product, str(client.policy.current_build), client.policy.channel)
    with pytest.raises(TrustError, match='Apply requires'):
        TrustController(updates=client, target=configuration.target, context=context, handoff=object())


def test_apply_cannot_change_the_independently_selected_download_policy(configuration, tmp_path):
    controller = _controller(configuration)
    other_policy = replace(controller.updates.policy, channel='another-channel')
    other = LocalRepositoryClient(tmp_path / 'other-cache', other_policy)
    context = IntegrationContext(other_policy.product, str(other_policy.current_build), other_policy.channel)
    with pytest.raises(TrustError, match='same independently trusted publisher policy'):
        TrustController(updates=other, target=controller.target, context=context, handoff=controller.handoff)
    assert not (configuration.work / 'handoffs').exists()


@pytest.mark.parametrize('field', [
    ('runtime', 'root'), ('runtime', 'manifest'),
    ('installation', 'root'), ('installation', 'work'), ('library',),
])
@pytest.mark.parametrize('invalid', [None, [], {}], ids=['null', 'array', 'object'])
def test_malformed_optional_path_preserves_actual_desktop_startup_boundary(
        configuration, monkeypatch, field, invalid):
    import ast
    from importlib.util import find_spec
    from pathlib import Path
    from carr_library.security import update_handoff

    value = json.loads(configuration.raw)
    parent = value if len(field) == 1 else value[field[0]]
    parent[field[-1]] = invalid
    raw = json_bytes(value)
    configuration.path.write_bytes(raw)
    expected = sha256(raw).hexdigest()
    monkeypatch.setattr(update_handoff, 'Popen',
        lambda *a, **k: pytest.fail('Malformed optional configuration cannot start a supervisor.'))
    with pytest.raises(TrustError, match='nonempty local path strings'):
        OwnerUpdateConfiguration(configuration.path, expected)

    # Execute the actual optional-configuration branch and the subsequent
    # desktop bridge call. Only the native loop is an explicit observer double;
    # the JSON parser, selected configuration and exception handling are real.
    origin = Path(find_spec('carr_library.__main__').origin)
    tree = ast.parse(origin.read_text(encoding='utf-8'), filename=str(origin))
    mains = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == 'main']
    assert len(mains) == 1
    selected = [node for node in ast.walk(mains[0]) if isinstance(node, ast.If)
                and isinstance(node.test, ast.Compare)
                and isinstance(node.test.left, ast.Attribute)
                and isinstance(node.test.left.value, ast.Name)
                and node.test.left.value.id == 'args' and node.test.left.attr == 'update_configuration']
    bridges = [node for node in ast.walk(mains[0]) if isinstance(node, ast.Expr)
               and isinstance(node.value, ast.Call) and isinstance(node.value.func, ast.Name)
               and node.value.func.id == 'run_update_aware_desktop']
    assert len(selected) == len(bridges) == 1
    messages, opened = [], []
    library = SimpleNamespace(root=configuration.library)
    frame = SimpleNamespace(library=library, trust_controller=None, report=messages.append)
    desktop = object()
    namespace = dict(__name__='carr_library.__main__', __package__='carr_library',
        args=SimpleNamespace(update_configuration=configuration.path,
                             update_configuration_sha256=expected),
        app=library, frame=frame, desktop=desktop,
        run_update_aware_desktop=lambda app, owner: opened.append((app, owner)))
    exec(compile(ast.Module(body=[selected[0], bridges[0]], type_ignores=[]),
                 str(origin), 'exec'), namespace)
    assert opened == [(desktop, frame)]
    assert frame.library is library and frame.trust_controller is None
    assert len(messages) == 1 and 'Updates are unavailable' in messages[0]
    assert 'Reading, saving, export, backup and recovery remain available.' in messages[0]
    assert not (configuration.work / 'handoffs').exists()
    assert not list(configuration.root.iterdir()) and not list(configuration.library.iterdir())


def _configured_startup_branch(configuration):
    """Execute the real optional startup branch with a controlled desktop loop."""
    import ast
    from importlib.util import find_spec
    from pathlib import Path

    origin = Path(find_spec('carr_library.__main__').origin)
    tree = ast.parse(origin.read_text(encoding='utf-8'), filename=str(origin))
    main = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == 'main')
    branch = [node for node in ast.walk(main) if isinstance(node, ast.If)
              and isinstance(node.test, ast.Compare)
              and isinstance(node.test.left, ast.Attribute)
              and isinstance(node.test.left.value, ast.Name)
              and node.test.left.value.id == 'args' and node.test.left.attr == 'update_configuration']
    bridge = [node for node in ast.walk(main) if isinstance(node, ast.Expr)
              and isinstance(node.value, ast.Call) and isinstance(node.value.func, ast.Name)
              and node.value.func.id == 'run_update_aware_desktop']
    assert len(branch) == len(bridge) == 1
    messages, opened = [], []
    library = SimpleNamespace(root=configuration.library)
    frame = SimpleNamespace(library=library, trust_controller=None, report=messages.append)
    desktop = object()
    namespace = dict(__name__='carr_library.__main__', __package__='carr_library',
        args=SimpleNamespace(update_configuration=configuration.path,
                             update_configuration_sha256=configuration.sha256),
        app=library, frame=frame, desktop=desktop,
        run_update_aware_desktop=lambda app, owner: opened.append((app, owner)))
    exec(compile(ast.Module(body=[branch[0], bridge[0]], type_ignores=[]), str(origin), 'exec'), namespace)
    assert opened == [(desktop, frame)]
    assert frame.library is library and frame.trust_controller is None
    assert len(messages) == 1 and 'Updates are unavailable' in messages[0]
    assert 'Reading, saving, export, backup and recovery remain available.' in messages[0]
    return messages[0]


@pytest.mark.parametrize('missing', ['tuf.ngclient', 'securesystemslib.signer'])
def test_missing_trusted_runtime_refuses_configuration_before_cache_and_preserves_desktop(
        configuration, monkeypatch, missing):
    import importlib
    from carr_library.security import update_handoff

    original = importlib.import_module
    def selected_import(name, package=None):
        if name == missing:
            raise ModuleNotFoundError('Controlled absent optional runtime: ' + missing)
        return original(name, package)
    monkeypatch.setattr(importlib, 'import_module', selected_import)
    monkeypatch.setattr(update_handoff, 'Popen',
        lambda *a, **k: pytest.fail('Missing runtime must not start an update owner.'))
    raw = configuration.path.read_bytes()
    with pytest.raises(TrustError, match='reviewed signed-update runtime'):
        _controller(configuration)
    assert 'no update source was enabled' in _configured_startup_branch(configuration)
    assert configuration.path.read_bytes() == raw
    assert not (configuration.work / 'download-cache').exists()
    assert not (configuration.work / 'handoffs').exists()
    assert not list(configuration.root.iterdir()) and not list(configuration.library.iterdir())


@pytest.mark.parametrize('name', ['cryptography', 'tuf', 'securesystemslib', 'urllib3', 'cffi', 'pycparser'])
def test_changed_trusted_runtime_version_refuses_before_constructing_update_client(
        configuration, monkeypatch, name):
    from importlib import metadata
    from carr_library.security import update_handoff

    original = metadata.version
    monkeypatch.setattr(metadata, 'version',
        lambda selected: '0.0' if selected == name else original(selected))
    monkeypatch.setattr(update_handoff, 'LocalRepositoryClient',
        lambda *a, **k: pytest.fail('Unreviewed runtime must not construct an update client.'))
    with pytest.raises(TrustError, match='reviewed signed-update runtime'):
        _controller(configuration)
    assert not (configuration.work / 'download-cache').exists()
    assert not (configuration.work / 'handoffs').exists()


def test_real_trusted_runtime_admission_loads_no_authority_or_network(configuration, monkeypatch):
    import socket
    from tuf.ngclient import Updater
    from carr_library.security.updates import require_update_runtime

    def forbidden(*a, **k):
        pytest.fail('Runtime admission cannot contact a site or construct a TUF updater.')
    monkeypatch.setattr(socket, 'create_connection', forbidden)
    monkeypatch.setattr(Updater, '__init__', forbidden)
    before = configuration.path.read_bytes()
    assert require_update_runtime() == {
        'cryptography': '50.0.2', 'tuf': '7.0.1', 'securesystemslib': '1.6.0',
        'urllib3': '2.8.0', 'cffi': '2.1.1', 'pycparser': '3.12',
    }
    assert configuration.path.read_bytes() == before
    assert not (configuration.work / 'download-cache').exists()
    assert not (configuration.work / 'managed-activation.json').exists()
    assert 'No signed update source' in TrustController().status_text()


def test_default_private_status_does_not_load_optional_update_dependencies(monkeypatch):
    import importlib
    monkeypatch.setattr(importlib, 'import_module',
        lambda *a, **k: pytest.fail('Unconfigured status cannot load an optional update runtime.'))
    controller = TrustController()
    assert controller.updates is None and controller.handoff is None
    assert 'No signed update source' in controller.status_text()


def test_missing_tuf_entrypoint_refuses_before_advertising_configured_updates(configuration, monkeypatch):
    import tuf.ngclient
    monkeypatch.setattr(tuf.ngclient, 'Updater', None)
    with pytest.raises(TrustError, match='reviewed signed-update runtime'):
        _controller(configuration)
    assert not (configuration.work / 'download-cache').exists()
    assert 'No signed update source' in TrustController().status_text()
