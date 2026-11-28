"""Real signed review, private handoff files and owned child withdrawal.

Only the installed Windows image-chain observation is replaced in portable
review cases. TUF, source configuration, verified package capabilities and file
identities are real. The Windows handle and installed GUI gates execute the
native chain; these portable tests make no native activation claim.
"""
from contextlib import contextmanager
from dataclasses import replace
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from types import SimpleNamespace

import pytest

from carr_library.security import activation
from carr_library.security import _activation_windows as native
from carr_library.security._files import TrustError, json_bytes
from carr_library.security.anchors import AnchorUnavailable
from carr_library.security.update_configuration import read_configuration
from .test_managed_maintenance_entry import configured
from .test_managed_installation import managed, maintenance

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def activation_case(configured, tmp_path, monkeypatch):
    selected = read_configuration(configured.config)
    controller = selected.controller()
    release = controller.check_repository(selected.repository)
    package = controller.download_review(selected.repository, release)
    host = tmp_path / 'independent-host'
    wrapper = host / 'packaging/windows_installer/managed_update.py'
    wrapper.parent.mkdir(parents=True)
    wrapper.write_bytes((ROOT / 'packaging/windows_installer/managed_update.py').read_bytes())
    python = host / 'runtime/python.exe'
    python.parent.mkdir()
    # Review only: this copy is hashed, never launched by these portable cases.
    shutil.copyfile(Path(sys.executable).resolve(strict=True), python)
    handoffs = tmp_path / 'private-handoffs'
    handoffs.mkdir()
    value = {
        'schema': 'carr-installed-activation/1',
        'python': {'path': str(python), 'sha256': sha256(python.read_bytes()).hexdigest()},
        'wrapper': {'path': str(wrapper), 'sha256': sha256(wrapper.read_bytes()).hexdigest()},
        'host_sha256': sha256(b'portable identity binding; host not executed').hexdigest(),
        'source': {'path': str(configured.config), 'sha256': selected.source_sha256},
        'program': str(configured.data.root), 'recovery': str(configured.data.tx.work),
        'handoff_directory': str(handoffs), 'anchor_profile': configured.options['anchor_profile'],
        'anchor_reference': configured.options['anchor_reference'],
    }
    path = tmp_path / 'reviewed-activation.json'
    path.write_bytes(json_bytes(value))
    observed = []

    @contextmanager
    def disclosed_image_observation(program, records=None):
        assert program == configured.data.root and records is None
        observed.append(program)
        yield ()

    monkeypatch.setattr(native, 'application_owners', disclosed_image_observation)
    # Reuse the existing disclosed protected-vault fixture; never provision it.
    from carr_library.security import maintenance as entry
    monkeypatch.setattr(activation, 'WindowsVaultAnchor', entry.WindowsVaultAnchor)
    return SimpleNamespace(configured=configured, controller=controller, package=package,
                           source=selected, path=path, value=value, host=host,
                           handoffs=handoffs, observed=observed)


def review(case):
    return activation.review_activation(case.path, controller=case.controller,
        repository=case.source.repository, package=case.package, data=case.configured.data.app.root)


def test_real_signed_review_binds_exact_current_package_config_and_existing_anchor(activation_case):
    c = activation_case
    prior = c.configured.data.anchor.load()
    plan = review(c)
    plan.check()
    assert plan.configuration == c.path
    assert plan.configuration_sha256 == sha256(c.path.read_bytes()).hexdigest()
    assert plan.package_sha256 == c.package.release.sha256
    assert plan.data == c.configured.data.app.root and plan.program == c.configured.data.root
    assert c.observed == [c.configured.data.root]
    assert c.configured.data.anchor.load() == prior
    assert list(c.handoffs.iterdir()) == [] and not c.configured.data.tx.journal.exists()
    assert str(plan.data) in plan.description and str(plan.program) in plan.description


@pytest.mark.parametrize('field', ['configuration_sha256', 'package_sha256', 'description', 'data'])
def test_issued_review_cannot_be_retargeted(activation_case, field, tmp_path):
    plan = review(activation_case)
    value = tmp_path if field == 'data' else 'f' * 64
    with pytest.raises(TrustError, match='Review this activation'):
        replace(plan, **{field: value}).check()


@pytest.mark.parametrize('target', ['python', 'wrapper', 'source'])
def test_actual_reviewed_file_replacement_refuses_before_any_host_or_install(activation_case, target):
    c = activation_case
    path = Path(c.value[target]['path'])
    path.write_bytes(path.read_bytes() + b'\nchanged')
    with pytest.raises((TrustError, ValueError)):
        review(c)
    assert not c.observed and not c.configured.data.tx.journal.exists()
    assert list(c.handoffs.iterdir()) == []


@pytest.mark.parametrize('mutation', ['unknown', 'digest', 'program-alias', 'handoff-overlap'])
def test_explicit_configuration_refusals_are_local_and_do_not_start_work(activation_case, mutation):
    c = activation_case
    value = json.loads(c.path.read_bytes())
    if mutation == 'unknown':
        value['callback'] = 'unreviewed-code'
    elif mutation == 'digest':
        value['python']['sha256'] = 'f' * 64
    elif mutation == 'program-alias':
        value['program'] = str(c.configured.data.root / '..' / c.configured.data.root.name)
    else:
        value['handoff_directory'] = value['program']
    c.path.write_bytes(json_bytes(value))
    with pytest.raises((TrustError, ValueError)):
        review(c)
    assert not c.observed and not c.configured.data.tx.journal.exists()


def test_missing_existing_anchor_is_not_created(activation_case, monkeypatch):
    c = activation_case
    def missing():
        raise AnchorUnavailable('Missing actual protected anchor fixture.')
    monkeypatch.setattr(c.configured.data.anchor, 'load', missing)
    with pytest.raises(AnchorUnavailable, match='Missing actual'):
        review(c)
    assert not c.observed and list(c.handoffs.iterdir()) == []


def test_another_actual_transfer_cache_cannot_authorize_this_review(activation_case, tmp_path):
    c = activation_case
    other = replace(c.source, cache=tmp_path / 'another-actual-cache').controller()
    with pytest.raises(TrustError, match='exact reviewed publisher'):
        activation.review_activation(c.path, controller=other,
            repository=c.source.repository, package=c.package, data=c.configured.data.app.root)
    assert not c.observed


@pytest.fixture
def real_handoff(activation_case):
    c = activation_case
    root = c.handoffs / 'owned-child'
    root.mkdir()
    request = {'schema': 'carr-activation-handoff/1', 'nonce': '1' * 64,
               'configuration': str(c.path), 'configuration_sha256': sha256(c.path.read_bytes()).hexdigest(),
               'program': str(c.configured.data.root), 'data': str(c.configured.data.app.root),
               'package_sha256': c.package.release.sha256,
               'processes': [{'pid': os.getpid(), 'created': 1, 'image': str(sys.executable)}]}
    activation._fresh(root / 'request.json', request)
    checksum = sha256((root / 'request.json').read_bytes()).hexdigest()
    # This child waits only for the owning test's stdin. It is not represented
    # as the production maintenance host or as a validated Windows launcher.
    child = subprocess.Popen([sys.executable, '-I', '-B', '-c',
        'import sys; sys.stdout.buffer.write(b"owned-child-ready\\n"); sys.stdout.buffer.flush(); sys.stdin.buffer.read()'],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    owner = activation.Handoff(child, root, request, checksum, c.value)
    try:
        assert child.stdout.readline() == b'owned-child-ready\n'
        assert child.poll() is None
        yield owner
    finally:
        if child.poll() is None:
            child.terminate()
        child.communicate(timeout=5)


def test_unacknowledged_real_child_cannot_be_armed_and_abort_retains_exact_request(real_handoff):
    owner = real_handoff
    before = (owner.root / 'request.json').read_bytes()
    with pytest.raises(TrustError, match='not acknowledged'):
        owner.arm()
    assert owner.process.poll() is None and not (owner.root / 'activate.json').exists()
    owner.abort()
    assert owner.closed and owner.process.poll() is not None
    assert (owner.root / 'request.json').read_bytes() == before


def test_exact_consented_record_is_create_only_and_owned_child_withdraws(real_handoff):
    owner = real_handoff
    owner.ready = True  # Tests consent/withdrawal, not the separate native READY protocol.
    owner.arm()
    raw = (owner.root / 'activate.json').read_bytes()
    assert json.loads(raw) == {'schema': 'carr-activation-consent/1',
        'request_sha256': owner.checksum, 'nonce': owner.request['nonce']}
    assert owner.transferred and owner.process.poll() is None
    with pytest.raises(TrustError, match='not acknowledged'):
        owner.arm()
    owner.abort()
    owner.abort()
    assert owner.closed and not owner.transferred and owner.process.poll() is not None
    assert (owner.root / 'activate.json').read_bytes() == raw


@pytest.mark.parametrize('target', ['request', 'configuration'])
def test_changed_actual_handoff_input_refuses_consent_without_claiming_child_exit(real_handoff, target):
    owner = real_handoff
    owner.ready = True
    path = (owner.root / 'request.json' if target == 'request' else Path(owner.request['configuration']))
    path.write_bytes(path.read_bytes() + b'\n')
    with pytest.raises(TrustError, match='changed'):
        owner.arm()
    assert not (owner.root / 'activate.json').exists() and owner.process.poll() is None
    owner.abort()
    assert owner.closed and owner.process.poll() is not None


def test_foreign_pid_cannot_withdraw_an_actual_owned_process(real_handoff):
    owner = real_handoff
    pid = owner.request['processes'][0]['pid']
    owner.request['processes'][0]['pid'] = pid + 1
    with pytest.raises(TrustError, match='actual launching'):
        owner.abort()
    assert owner.process.poll() is None and not owner.closed
    owner.request['processes'][0]['pid'] = pid
    owner.abort()
    assert owner.process.poll() is not None and owner.closed


@pytest.mark.parametrize('error', [OSError, KeyboardInterrupt, SystemExit])
def test_private_record_descriptor_is_closed_if_stream_transfer_is_interrupted(tmp_path, monkeypatch, error):
    actual = activation.os.fdopen
    seen = []
    def fail(fd, *args, **kwargs):
        seen.append(fd)
        raise error('actual descriptor transfer interrupted')
    with monkeypatch.context() as patch:
        patch.setattr(activation.os, 'fdopen', fail)
        with pytest.raises(error):
            activation._fresh(tmp_path / 'request.json', {'exact': 'record'})
    assert len(seen) == 1 and activation.os.fdopen is actual
    with pytest.raises(OSError):
        os.fstat(seen[0])
    assert not (tmp_path / 'request.json').exists()


def test_private_record_never_overwrites_an_existing_completed_record(tmp_path):
    path = tmp_path / 'record.json'
    activation._fresh(path, {'exact': 'original'})
    before = path.read_bytes()
    with pytest.raises(TrustError, match='already present'):
        activation._fresh(path, {'exact': 'replacement'})
    assert path.read_bytes() == before
