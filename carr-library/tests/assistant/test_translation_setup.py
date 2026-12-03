"""Current-library setup authority and cleanup contracts with synthetic assets.

No network download, model inference, private Windows runtime or native GUI
success is inferred from these boundary tests.
"""
from contextlib import contextmanager
from dataclasses import replace
import hashlib
import json
from pathlib import Path
from threading import Event
from types import SimpleNamespace

import pytest

from carr_library.assistant import translation_setup as setup
from carr_library.assistant import translation_runtime
from carr_library.audio.model_manifest import LocalModelManifest
from carr_library.runtime_settings import EngineProfileStore


@pytest.fixture
def reviewed(tmp_path, monkeypatch):
    program, library = tmp_path / 'program', tmp_path / 'library'
    program.mkdir()
    library.mkdir()
    output = tmp_path / 'external/runtime'
    models = {}
    for pair in ('en-uk', 'uk-en'):
        models[pair] = {name: dict(size=len(raw), sha256=hashlib.sha256(raw).hexdigest())
            for name in ('model.bin', 'config.json', 'source.spm', 'target.spm', 'shared_vocabulary.json')
            for raw in [('synthetic ' + pair + '/' + name).encode()]}
    candidate = setup.SetupReview(program, library, output, 'a' * 64, 'b' * 64,
                                  'Exact synthetic notice.', models)
    monkeypatch.setattr(setup, '_program', lambda: program)
    return candidate


@pytest.fixture
def preparation(reviewed, monkeypatch):
    events, work_paths = [], []
    state = SimpleNamespace(leased=False)
    class Broker:
        root = reviewed.library / 'runtime/resources'
        policy_path = reviewed.library / 'state/operations/resources.json'
        @contextmanager
        def reserve(self, request, **kwargs):
            assert request.devices == ('translation-setup',)
            state.leased = True
            events.append('reserve')
            try:
                yield
            finally:
                state.leased = False
                events.append('release')
    helper = SimpleNamespace(_same_bundle=lambda snapshot: events.append('bundle-recheck'))
    monkeypatch.setattr(setup, '_capture',
                        lambda *a: (reviewed, helper, object(), b'synthetic admitted helper'))
    def build(review, raw, work, candidate, cancelled):
        assert state.leased
        work_paths.append(work)
        candidate.mkdir()
        (candidate / 'python').write_bytes(b'synthetic interpreter; never execute')
        for pair in ('en-uk', 'uk-en'):
            root = candidate / 'opus/models' / pair
            root.mkdir(parents=True)
            for name in reviewed.inputs[pair]:
                (root / name).write_bytes(('synthetic ' + pair + '/' + name).encode())
        inventory = {path.relative_to(candidate).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
                     for path in candidate.rglob('*') if path.is_file()}
        value = dict(schema_version=1, engine='opus-mt', model_id='Synthetic setup test',
            revision='c' * 64, license='CC-BY-4.0', license_accepted=True,
            trusted_weights=True, personal_noncommercial=False, files=inventory,
            settings=dict(protocol=translation_runtime.PROTOCOL, interpreter='python',
                          en_uk='opus/models/en-uk', uk_en='opus/models/uk-en', port=18509,
                          revisions=translation_runtime.MODEL_REVISIONS))
        (candidate / 'opus-manifest.json').write_text(json.dumps(value), encoding='utf-8')
        events.append('helper-settled')
    monkeypatch.setattr(setup, '_run_helper', build)
    return SimpleNamespace(broker=Broker(), helper=helper, events=events,
                           state=state, work_paths=work_paths, build=build)


def test_preparation_requires_exact_explicit_review_consent_before_any_scope_read(reviewed, monkeypatch):
    monkeypatch.setattr(setup, '_program', lambda: pytest.fail('unapproved setup read installation'))
    with pytest.raises(PermissionError):
        setup.prepare(reviewed)
    with pytest.raises(PermissionError):
        setup.prepare(object(), consent=True)
    assert not reviewed.output.parent.exists()


@pytest.mark.parametrize('scope', ['library', 'program', 'existing'])
def test_changed_scope_refuses_before_owned_workspace_or_helper(reviewed, monkeypatch, scope):
    candidate = reviewed
    if scope == 'library':
        candidate = replace(reviewed, output=reviewed.library / 'bad-runtime')
    elif scope == 'program':
        monkeypatch.setattr(setup, '_program', lambda: reviewed.program.parent)
    else:
        reviewed.output.mkdir(parents=True)
        (reviewed.output / 'keep').write_bytes(b'owner data')
    monkeypatch.setattr(setup, '_capture', lambda *a: pytest.fail('changed scope reached helper'))
    with pytest.raises(ValueError):
        setup.prepare(candidate, consent=True)
    if scope == 'existing':
        assert (reviewed.output / 'keep').read_bytes() == b'owner data'
    else:
        assert not candidate.output.exists()


def test_cancelled_before_start_does_not_create_setup_scratch(reviewed):
    with pytest.raises(InterruptedError):
        setup.prepare(reviewed, consent=True, cancelled=lambda: True)
    assert not reviewed.output.parent.exists()


def test_changed_consent_snapshot_after_resource_wait_starts_no_helper(reviewed, preparation, monkeypatch):
    monkeypatch.setattr(setup, '_capture', lambda *a: (
        replace(reviewed, helper_sha256='d' * 64), preparation.helper, None, b'changed'))
    monkeypatch.setattr(setup, '_run_helper', lambda *a: pytest.fail('changed snapshot executed'))
    with pytest.raises(ValueError, match='changed while waiting'):
        setup.prepare(reviewed, consent=True, broker=preparation.broker)
    assert preparation.events == ['reserve', 'release']
    assert not reviewed.output.exists() and not list(reviewed.output.parent.iterdir())


def test_changed_bundle_before_publication_leaves_no_runtime_or_registration(
        reviewed, preparation, monkeypatch):
    def changed(snapshot):
        raise ValueError('synthetic bundle changed')
    preparation.helper._same_bundle = changed
    with pytest.raises(ValueError, match='bundle changed'):
        setup.prepare(reviewed, consent=True, broker=preparation.broker)
    assert not reviewed.output.exists()
    assert not EngineProfileStore(reviewed.library).snapshot().profiles
    assert not any(path.exists() for path in preparation.work_paths)
    assert preparation.events[-1] == 'release'


def test_cancel_after_publication_retains_exact_manifest_without_registration(
        reviewed, preparation, monkeypatch):
    cancelled = Event()
    publish = setup.publish_directory_no_replace
    def publish_then_cancel(source, target):
        publish(source, target)
        cancelled.set()
    monkeypatch.setattr(setup, 'publish_directory_no_replace', publish_then_cancel)
    with pytest.raises(setup.PreparedTranslationError) as failure:
        setup.prepare(reviewed, consent=True, cancelled=cancelled.is_set, broker=preparation.broker)
    manifest = reviewed.output / 'opus-manifest.json'
    assert failure.value.manifest == manifest
    assert failure.value.manifest_sha256 == hashlib.sha256(manifest.read_bytes()).hexdigest()
    assert str(manifest) in str(failure.value)
    assert not EngineProfileStore(reviewed.library).snapshot().profiles
    assert not any(path.exists() for path in preparation.work_paths)
    assert not preparation.state.leased


def test_success_registers_current_library_after_helper_family_workspace_and_lease_settle(
        reviewed, preparation, monkeypatch):
    from carr_library.assistant.translation import TranslationService
    def catalog(service, profile, *, approval, cancelled):
        assert not preparation.state.leased and not cancelled()
        assert not any(path.exists() for path in preparation.work_paths)
        assert service.root == reviewed.library
        assert profile.id.startswith(translation_runtime.PROFILE_PREFIX)
        preparation.events.append('language-check')
        return ()
    monkeypatch.setattr(TranslationService, 'refresh_languages', catalog)
    result = setup.prepare(reviewed, consent=True, broker=preparation.broker)
    registration, = EngineProfileStore(reviewed.library).snapshot().profiles
    assert result['status'] == 'REGISTERED'
    assert result['profile_id'] == translation_runtime.PROFILE_PREFIX + registration.id
    assert result['manifest_sha256'] == registration.manifest_sha256
    assert preparation.events == ['reserve', 'helper-settled', 'bundle-recheck', 'release', 'language-check']
    LocalModelManifest.load(result['manifest'], expected_sha256=result['manifest_sha256']).verify(
        require_complete=True, require_unlinked=True)


def test_owned_child_never_receives_library_and_settles_before_private_logs_close(
        reviewed, tmp_path, monkeypatch):
    work = tmp_path / 'owned-work'
    work.mkdir()
    raw = b'captured synthetic helper'
    reviewed = replace(reviewed, helper_sha256=hashlib.sha256(raw).hexdigest())
    seen = {}
    process = SimpleNamespace(poll=lambda: None, returncode=None)
    def start(arguments, **kwargs):
        seen.update(arguments=arguments, **kwargs)
        assert '--library' not in arguments
        assert str(reviewed.library) not in arguments
        assert (work / 'admitted-setup.py').read_bytes() == raw
        assert not any(name.upper() == 'HIP_PATH' or name.upper().startswith(
            ('PYTHON', 'LD_', 'DYLD_')) for name in kwargs['env'])
        assert kwargs['env']['TEMP'] == str(work)
        return process
    def stop(selected):
        assert selected is process
        assert not seen['stdout'].closed and not seen['stderr'].closed
        seen['quiet'] = True
    monkeypatch.setenv('HIP_PATH', 'synthetic ambient ROCm')
    monkeypatch.setattr(setup, 'start_owned_process', start)
    monkeypatch.setattr(setup, 'stop_owned_process', stop)
    with pytest.raises(InterruptedError):
        setup._run_helper(reviewed, raw, work, work / 'runtime', lambda: True)
    assert seen['quiet'] and seen['stdout'].closed and seen['stderr'].closed


def test_changed_sealed_helper_is_refused_before_execution(reviewed, monkeypatch):
    helper = reviewed.program / setup.HELPER
    helper.parent.mkdir(parents=True)
    helper.write_text('raise AssertionError("unadmitted helper executed")', encoding='utf-8')
    (reviewed.program / 'bundle-manifest.json').write_text(json.dumps(
        dict(files={setup.HELPER: '0' * 64})), encoding='utf-8')
    with pytest.raises(ValueError, match='differs from the sealed'):
        setup._capture(reviewed.library, reviewed.output, lambda: False)
