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


@pytest.fixture
def native_button_context():
    """Two retained dialogs share standard IDs, as real wx windows can."""
    global_reads, local_reads = [], []
    identity = 5100

    class Dialog:
        def __init__(self):
            self.alive = True
            self.deleting = False
            self.shown = True
            self.modal = True
            self.selected = None

        def __bool__(self):
            return self.alive

        def IsBeingDeleted(self):
            return self.deleting

        def IsShown(self):
            return self.shown

        def IsModal(self):
            return self.modal

        def FindWindow(self, requested):
            local_reads.append((self, requested))
            return self.selected

        @staticmethod
        def FindWindowById(requested):
            global_reads.append(requested)
            return foreign_button

    class Button:
        def __init__(self, owner):
            self.owner = owner
            self.identity = identity
            self.alive = True
            self.deleting = False
            self.shown = True
            self.enabled = True
            self.handled = True
            self.events = []

        def __bool__(self):
            return self.alive

        def GetId(self):
            return self.identity

        def IsBeingDeleted(self):
            return self.deleting

        def IsShown(self):
            return self.shown

        def IsEnabled(self):
            return self.enabled

        def GetEventHandler(self):
            return self

        def ProcessEvent(self, event):
            self.events.append(event)
            return self.handled

    class CommandEvent:
        def __init__(self, event_type, selected_id):
            self.event_type = event_type
            self.selected_id = selected_id
            self.event_object = None

        def SetEventObject(self, button):
            self.event_object = button

    old_dialog, dialog = Dialog(), Dialog()
    old_dialog.modal = old_dialog.shown = False
    foreign_button, button = Button(old_dialog), Button(dialog)
    old_dialog.selected, dialog.selected = foreign_button, button
    wx = SimpleNamespace(Dialog=Dialog, Button=Button, CommandEvent=CommandEvent,
                         EVT_BUTTON=SimpleNamespace(typeId=10001),
                         GetTopLevelParent=lambda control: control.owner)
    return SimpleNamespace(wx=wx, dialog=dialog, old_dialog=old_dialog,
                           button=button, foreign_button=foreign_button,
                           identity=identity, global_reads=global_reads,
                           local_reads=local_reads)


@pytest.mark.parametrize('identity', [5100, 5101], ids=['ok', 'cancel'])
def test_native_button_uses_observed_modal_despite_foreign_standard_id(native_button_context, identity):
    item = native_button_context
    item.button.identity = item.foreign_button.identity = identity
    # Calling the old static API through an instance does not scope its search.
    assert item.dialog.FindWindowById(identity) is item.foreign_button
    item.global_reads.clear()
    probe._click_modal_button(item.wx, item.dialog, identity)
    assert item.global_reads == []
    assert item.local_reads == [(item.dialog, identity)]
    assert item.foreign_button.events == []
    assert len(item.button.events) == 1
    event = item.button.events[0]
    assert event.event_type == item.wx.EVT_BUTTON.typeId
    assert event.selected_id == identity and event.event_object is item.button


def test_foreign_button_cannot_receive_observed_modals_command(native_button_context):
    item = native_button_context
    item.dialog.selected = item.foreign_button
    with pytest.raises(AssertionError, match='does not belong'):
        probe._click_modal_button(item.wx, item.dialog, item.identity)
    assert item.button.events == item.foreign_button.events == []


@pytest.mark.parametrize('state', ['destroyed', 'deleting', 'hidden', 'nonmodal'])
def test_unavailable_dialog_is_rejected_before_button_lookup(native_button_context, state):
    item = native_button_context
    attribute = {'destroyed': 'alive', 'deleting': 'deleting',
                 'hidden': 'shown', 'nonmodal': 'modal'}[state]
    setattr(item.dialog, attribute, state == 'deleting')
    with pytest.raises(AssertionError, match='not an active modal'):
        probe._click_modal_button(item.wx, item.dialog, item.identity)
    assert item.local_reads == item.global_reads == []
    assert item.button.events == item.foreign_button.events == []


@pytest.mark.parametrize('state', [
    'missing', 'not_button', 'destroyed', 'deleting', 'hidden', 'disabled', 'wrong_id',
])
def test_unavailable_native_button_never_dispatches(native_button_context, state):
    item = native_button_context
    if state == 'missing':
        item.dialog.selected = None
    elif state == 'not_button':
        item.dialog.selected = object()
    elif state == 'wrong_id':
        item.button.identity += 10
    else:
        attribute = {'destroyed': 'alive', 'deleting': 'deleting',
                     'hidden': 'shown', 'disabled': 'enabled'}[state]
        setattr(item.button, attribute, state == 'deleting')
    with pytest.raises(AssertionError, match='native backup button'):
        probe._click_modal_button(item.wx, item.dialog, item.identity)
    assert item.button.events == item.foreign_button.events == []


def test_unhandled_observed_native_command_does_not_pass(native_button_context):
    item = native_button_context
    item.button.handled = False
    with pytest.raises(AssertionError, match='did not handle'):
        probe._click_modal_button(item.wx, item.dialog, item.identity)
    assert len(item.button.events) == 1 and item.foreign_button.events == []
