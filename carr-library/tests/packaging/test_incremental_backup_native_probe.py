"""Real Git/file admission for the native diagnostic; no synthetic wx evidence."""
from hashlib import sha256
import importlib.util
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest


SCRIPT = Path(__file__).resolve().parents[2] / 'scripts/windows_incremental_backup_smoke.py'
SPEC = importlib.util.spec_from_file_location('incremental_backup_native_probe_contract', SCRIPT)
probe = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(probe)


@pytest.fixture
def checkout(tmp_path, monkeypatch):
    repository = tmp_path / 'repository'
    project = repository / 'carr-library'
    source = project / 'src'
    package = source / 'carr_library'
    package.mkdir(parents=True)
    (package / '__init__.py').write_text('# synthetic package\n', encoding='utf-8')
    module = package / 'probe_fixture.py'
    module.write_text('VALUE = "exact committed fixture"\n', encoding='utf-8')
    namespace = package / 'probe_namespace'
    namespace.mkdir()
    (namespace / 'member.py').write_text('VALUE = "namespace member"\n', encoding='utf-8')
    script = project / 'scripts/windows_incremental_backup_smoke.py'
    script.parent.mkdir()
    script.write_bytes(SCRIPT.read_bytes())

    def git(*args):
        return subprocess.check_output(['git', '-C', str(repository), *args], stderr=subprocess.STDOUT)

    git('-c', 'init.defaultBranch=main', 'init', '-q')
    git('config', 'core.autocrlf', 'false')
    git('add', '.')
    git('-c', 'user.name=Native probe fixture', '-c', 'user.email=probe@example.invalid',
        '-c', 'commit.gpgsign=false', 'commit', '-q', '-m', 'Synthetic exact source')
    commit = git('rev-parse', 'HEAD').decode().strip()
    monkeypatch.setattr(probe, '__file__', str(script))
    monkeypatch.setitem(sys.modules, 'carr_library.probe_fixture', SimpleNamespace(__file__=str(module)))
    return SimpleNamespace(repository=repository, project=project, source=source,
                           module=module, script=script, commit=commit, git=git, namespace=namespace)


def test_exact_git_checkout_and_imported_bytes_are_attested(checkout):
    context = probe.source_checkout(checkout.source, checkout.commit)
    proof = probe.source_module_proof(context, ['carr_library.probe_fixture'])
    record = proof['carr_library.probe_fixture']
    assert context['commit'] == checkout.commit
    assert context['tree'] == checkout.git('rev-parse', 'HEAD^{tree}').decode().strip()
    assert record['path'] == 'src/carr_library/probe_fixture.py'
    assert record['sha256'] == sha256(checkout.module.read_bytes()).hexdigest()
    assert record['git_blob'] == checkout.git('hash-object', str(checkout.module)).decode().strip()


@pytest.mark.parametrize('expected', ['0' * 40, None, 'abc', 'G' * 40],
                         ids=['wrong-head', 'missing', 'short', 'nonhex'])
def test_source_mode_rejects_wrong_or_incomplete_commit(checkout, expected):
    with pytest.raises((AssertionError, ValueError), match='commit'):
        probe.source_checkout(checkout.source, expected)


def test_changed_tracked_source_is_rejected_before_import(checkout):
    checkout.module.write_text('VALUE = "changed"\n', encoding='utf-8')
    with pytest.raises(AssertionError, match='tracked changes'):
        probe.source_checkout(checkout.source, checkout.commit)


def test_probe_must_itself_belong_to_the_bound_checkout(checkout, tmp_path, monkeypatch):
    outside = tmp_path / 'other-probe.py'
    outside.write_bytes(checkout.script.read_bytes())
    monkeypatch.setattr(probe, '__file__', str(outside))
    with pytest.raises(AssertionError, match='exact source checkout'):
        probe.source_checkout(checkout.source, checkout.commit)


def test_imported_bytes_cannot_change_after_initial_snapshot(checkout):
    context = probe.source_checkout(checkout.source, checkout.commit)
    checkout.module.write_text('VALUE = "later replacement"\n', encoding='utf-8')
    with pytest.raises(AssertionError, match='committed bytes'):
        probe.source_module_proof(context, ['carr_library.probe_fixture'])


def test_untracked_imported_source_is_not_an_exact_commit(checkout, monkeypatch):
    context = probe.source_checkout(checkout.source, checkout.commit)
    untracked = checkout.module.with_name('not_committed.py')
    untracked.write_text('VALUE = "untracked"\n', encoding='utf-8')
    monkeypatch.setitem(sys.modules, 'carr_library.probe_fixture', SimpleNamespace(__file__=str(untracked)))
    with pytest.raises(AssertionError, match='committed bytes'):
        probe.source_module_proof(context, ['carr_library.probe_fixture'])


def test_outside_application_import_cannot_pass_source_admission(checkout, tmp_path, monkeypatch):
    context = probe.source_checkout(checkout.source, checkout.commit)
    outside = tmp_path / 'foreign.py'
    outside.write_bytes(checkout.module.read_bytes())
    monkeypatch.setitem(sys.modules, 'carr_library.probe_fixture', SimpleNamespace(__file__=str(outside)))
    with pytest.raises(AssertionError, match='outside the exact source checkout'):
        probe.source_module_proof(context, ['carr_library.probe_fixture'])


def test_default_installed_gate_still_rejects_source_import(checkout, monkeypatch):
    monkeypatch.setattr(probe.importlib, 'import_module',
                        lambda name: SimpleNamespace(__file__=str(checkout.module)))
    with pytest.raises(AssertionError, match='must import the installed wheel'):
        probe._installed_origins(checkout.source)


def test_source_namespace_paths_are_bound_without_invented_file_hashes(checkout, monkeypatch):
    context = probe.source_checkout(checkout.source, checkout.commit)
    monkeypatch.setitem(sys.modules, 'carr_library.probe_namespace',
                        SimpleNamespace(__file__=None, __path__=[str(checkout.namespace)]))
    proof = probe.source_module_proof(context, ['carr_library.probe_namespace'])
    assert proof == {'carr_library.probe_namespace': {
        'kind': 'namespace-package', 'path': 'src/carr_library/probe_namespace'}}


def test_source_namespace_cannot_include_a_foreign_search_path(checkout, tmp_path, monkeypatch):
    context = probe.source_checkout(checkout.source, checkout.commit)
    monkeypatch.setitem(sys.modules, 'carr_library.probe_namespace', SimpleNamespace(
        __file__=None, __path__=[str(checkout.namespace), str(tmp_path)]))
    with pytest.raises(AssertionError, match='namespace is outside the exact source checkout'):
        probe.source_module_proof(context, ['carr_library.probe_namespace'])


@pytest.mark.parametrize('arguments', [
    ['--native', '--source-only'],
    ['--native', '--expected-source-commit', 'a' * 40],
], ids=['source-without-pin', 'pin-without-source-mode'])
def test_source_mode_and_pin_must_be_explicit_together(arguments):
    with pytest.raises(SystemExit) as error:
        probe.main(arguments)
    assert error.value.code == 2
