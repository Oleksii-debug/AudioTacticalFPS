"""Installed parent decisions and native leases around the existing P8 producer.

No resource download, reader installation, graph rewrite or model inference is
performed. The original producer's finite custody tests remain a separate suite.
"""
from pathlib import Path
from types import SimpleNamespace

import pytest

from carr_library import installation_lease as leases
from test_p8_windows_preparation import setup


def answers(monkeypatch, values):
    selected = iter(values)
    monkeypatch.setattr('builtins.input', lambda prompt: next(selected))


@pytest.mark.parametrize('choice', ['closed', 'empty-output', 'empty-evidence', 'decline'])
def test_unconfirmed_interactive_setup_has_no_resource_or_process_effect(tmp_path, monkeypatch, capsys, choice):
    output, evidence = tmp_path / 'pair', tmp_path / 'evidence'
    if choice == 'closed':
        def closed(prompt):
            raise EOFError
        monkeypatch.setattr('builtins.input', closed)
    else:
        options = {'empty-output': [''], 'empty-evidence': [str(output), ''],
                   'decline': [str(output), str(evidence), 'NO']}
        answers(monkeypatch, options[choice])
    monkeypatch.setattr(setup, 'prepare', lambda *args, **kwargs: pytest.fail('Unconfirmed preparation'))
    assert setup.main(['interactive']) == 0
    assert 'Скасовано / Cancelled.' in capsys.readouterr().out
    assert not output.exists() and not evidence.exists()


def test_interactive_confirmation_calls_existing_producer_with_exact_two_paths(tmp_path, monkeypatch, capsys):
    output, evidence = tmp_path / 'pair Ω', tmp_path / 'evidence Ω'
    answers(monkeypatch, [str(output), str(evidence), 'YES'])
    calls = []
    def prepare(pair, records, *, accepted):
        calls.append((pair, records, accepted))
        return dict(execution_status='COMPLETE', published=True, model_calls=0,
                    quality_acceptance='NOT_ASSESSED', production_activation=False)
    monkeypatch.setattr(setup, 'prepare', prepare)
    assert setup.main(['interactive']) == 0
    assert calls == [(output, evidence, True)]
    shown = capsys.readouterr().out
    assert 'Локальні ресурси пошуку / Local retrieval resources' in shown
    assert '6 GiB + 256 MiB' in shown
    assert not output.exists() and not evidence.exists()  # controlled producer, not an acquisition


@pytest.mark.parametrize('case', ['same', 'nested', 'relative'])
def test_interactive_paths_are_validated_before_license_confirmation(tmp_path, monkeypatch, case):
    pair, records = tmp_path / 'pair', tmp_path / 'evidence'
    if case == 'same':
        records = pair
    elif case == 'nested':
        pair.mkdir()
        records = pair / 'nested'
    else:
        pair = Path('relative-pair')
    answers(monkeypatch, [str(pair), str(records)])
    monkeypatch.setattr(setup, 'prepare', lambda *args, **kwargs: pytest.fail('Invalid paths prepared'))
    assert setup.main(['interactive']) == 2
    assert not (tmp_path / 'evidence').exists()


@pytest.mark.parametrize('relative', ['output', 'tools/output', 'tools/p8-setup/output'])
def test_packaged_setup_excludes_the_whole_application_root(tmp_path, monkeypatch, relative):
    application = tmp_path / 'app'
    root = application / 'tools' / 'p8-setup'
    root.mkdir(parents=True)
    monkeypatch.setattr(setup, 'ROOT', root)
    target = application / relative
    with pytest.raises(setup.PreparationError, match='outside the application'):
        setup.external_new(target)
    assert not target.exists()
    assert setup.external_new(tmp_path / 'external-pair') == tmp_path / 'external-pair'


def test_packaged_root_detection_preserves_windows_case_insensitive_layout(tmp_path, monkeypatch):
    application = tmp_path / 'app'
    root = application / 'TOOLS' / 'P8-SETUP'
    root.mkdir(parents=True)
    monkeypatch.setattr(setup, 'ROOT', root)
    with pytest.raises(setup.PreparationError, match='outside the application'):
        setup.external_new(application / 'outside-helper-but-inside-app')


@pytest.mark.parametrize('name', ['carr_library', 'carr_library.audio.windows_job'])
def test_parent_refuses_preloaded_modules_from_another_application_tree(tmp_path, monkeypatch, name):
    monkeypatch.setitem(setup.sys.modules, name, SimpleNamespace(__file__=str(tmp_path / 'foreign.py')))
    with pytest.raises(setup.PreparationError, match='sealed source environment'):
        setup.verify_parent_import_scope()


def test_parent_refuses_an_extended_package_search_path(monkeypatch):
    package = setup.sys.modules['carr_library']
    monkeypatch.setattr(package, '__path__', [*package.__path__, '/unexpected-package-root'])
    with pytest.raises(setup.PreparationError, match='package search path'):
        setup.verify_parent_import_scope()


def test_isolated_worker_dispatch_does_not_enter_the_parent_lease(monkeypatch):
    monkeypatch.setattr(setup, 'load_lock', lambda: pytest.fail('Worker entered parent setup'))
    calls = []
    monkeypatch.setattr(setup, 'worker', lambda path: calls.append(path) or 7)
    assert setup.main(['--_worker', 'exact-request.json']) == 7
    assert calls == ['exact-request.json']


def test_cli_help_preserves_its_normal_success_exit():
    with pytest.raises(SystemExit) as stopped:
        setup.main(['--help'])
    assert stopped.value.code == 0


@pytest.fixture
def managed(tmp_path, monkeypatch):
    root = tmp_path / 'Managed Resonance Ω'
    environment = root / 'app' / '.venv'
    environment.mkdir(parents=True)
    (root / leases.MARKER).write_text('[installation]\nstate=complete\n', encoding='utf-8')
    (environment / '.installation-complete').touch()
    with leases.installation_lease(root, exclusive=True):
        pass
    monkeypatch.setattr(setup.sys, 'prefix', str(environment))
    return root, environment


@pytest.mark.parametrize('state', ['preparing', 'updating'])
def test_pending_managed_state_refuses_before_prompt_or_acquisition(managed, monkeypatch, state):
    root, environment = managed
    (root / leases.MARKER).write_text('[installation]\nstate=' + state + '\n', encoding='utf-8')
    monkeypatch.setattr('builtins.input', lambda prompt: pytest.fail('Pending setup opened prompt'))
    monkeypatch.setattr(setup, 'prepare', lambda *args, **kwargs: pytest.fail('Pending setup acquired resources'))
    assert setup.main(['interactive']) == 1
    with leases.installation_lease(root, exclusive=True):
        pass


def test_parent_refuses_live_exclusive_maintenance(managed, monkeypatch):
    root, environment = managed
    monkeypatch.setattr(setup, 'parent_main', lambda *args: pytest.fail('Setup entered maintenance'))
    with leases.installation_lease(root, exclusive=True):
        assert setup.main(['plan']) == 1


def test_real_shared_lease_covers_prompts_existing_producer_and_its_error_return(managed, tmp_path, monkeypatch):
    root, environment = managed
    output, evidence = tmp_path / 'pair', tmp_path / 'evidence'
    selected = iter([str(output), str(evidence), 'YES'])
    calls = []
    def verify_lease():
        with pytest.raises(RuntimeError, match='Close Resonance'):
            with leases.installation_lease(root, exclusive=True):
                pytest.fail('Maintenance entered live preparation')
    def reply(prompt):
        verify_lease()
        calls.append('prompt')
        return next(selected)
    def prepare(pair, records, *, accepted):
        verify_lease()
        calls.append('existing-producer')
        return dict(execution_status='ERROR', published=False,
                    first_error={'type': 'OriginalWorkerFailure'},
                    cleanup={'status': 'QUIESCENT'}, model_calls=0)
    monkeypatch.setattr('builtins.input', reply)
    monkeypatch.setattr(setup, 'prepare', prepare)
    assert setup.main(['interactive']) == 2
    assert calls == ['prompt', 'prompt', 'prompt', 'existing-producer']
    with leases.installation_lease(root, exclusive=True):
        pass
