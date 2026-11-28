"""Accepted frame close stops its real timer owner before native destruction.

These tests execute production install/close callbacks with explicit controls.
The Windows smoke still exercises the actual wx event loop and timer.
"""
import ast
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest


def lifetime():
    ui = Path(__file__).resolve().parents[2] / 'src/carr_library/ui'
    events, bindings = [], []
    class BaseFrame:
        def on_close(self, event):
            if event.CanVeto() and self.unsaved:
                event.Veto()
                return
            event.Skip()
    tree = ast.parse((ui / 'desktop_app.py').read_text(encoding='utf-8'))
    node = next(item for item in tree.body
                if isinstance(item, ast.ClassDef) and item.name == 'DesktopFrame')
    namespace = {'__name__': 'carr_library.ui._trust_lifetime_probe',
                 '__package__': 'carr_library.ui', 'WorkspaceFrame': BaseFrame}
    exec(compile(ast.Module(body=[node], type_ignores=[]), str(ui / 'desktop_app.py'), 'exec'), namespace)
    frame = object.__new__(namespace['DesktopFrame'])
    frame.working = frame.unsaved = frame._closing = False
    frame.alive = True
    frame.cancel_event = SimpleNamespace(set=lambda: events.append('cancel'))
    frame.executor = SimpleNamespace(shutdown=lambda **options: events.append(('shutdown', options)))
    frame.report = Mock()
    frame.Bind = lambda kind, callback, source=None: bindings.append((kind, callback, source))
    menu_items = []
    def append_item(identifier, label):
        item_id = 701 + len(menu_items)
        item = SimpleNamespace(GetId=lambda: item_id, GetItemLabel=lambda: label,
            GetSubMenu=lambda: None, IsSeparator=lambda: False)
        menu_items.append(item)
        return item
    menu = SimpleNamespace(Append=append_item, GetMenuItems=lambda: list(menu_items))
    bar = SimpleNamespace(GetMenuCount=lambda: 1, GetMenuLabelText=lambda index: 'Help',
                          GetMenu=lambda index: menu)
    frame.GetMenuBar = lambda: bar
    class Timer:
        def __init__(self, owner):
            assert owner is frame
            self.running = False
        def Start(self, interval):
            assert interval == 1000
            self.running = True
        def Stop(self):
            assert frame.alive, 'The native timer must stop while its owner is alive.'
            events.append('timer stopped')
            self.running = False
        def IsRunning(self):
            return self.running
    def host(name):
        return SimpleNamespace(
            enabled=True,
            start=Mock(side_effect=lambda: events.append(name + ' started')),
            set_idle=Mock(),
            close=Mock(side_effect=lambda: events.append(name + ' closed')))
    renewal, polling = host('renewal'), host('polling')
    frame.trust_controller = SimpleNamespace(refresh=object(), automatic_refresh=True,
                                            update_poll=polling)
    wx = SimpleNamespace(Timer=Timer, EVT_MENU='menu', EVT_TIMER='timer',
                         EVT_WINDOW_DESTROY='destroy', ID_ANY=-1)
    install_tree = ast.parse((ui / 'trust_status.py').read_text(encoding='utf-8'))
    install = next(item for item in install_tree.body
                   if isinstance(item, ast.FunctionDef) and item.name == 'install_trust_actions')
    namespace = {'wx': wx, 'IdleRenewalHost': lambda *args, **kwargs: renewal,
                 '__name__': 'carr_library.ui._trust_install_probe',
                 '__package__': 'carr_library.ui'}
    exec(compile(ast.Module(body=[install], type_ignores=[]), str(ui / 'trust_status.py'), 'exec'), namespace)
    namespace['install_trust_actions'](frame)
    item = menu_items[0]
    spec, registered_item = frame._pending_keyboard_commands[0]
    assert len(frame._pending_keyboard_commands) == 2
    assert spec.command_id == 'trust.status' and spec.context == 'main'
    assert spec.default_shortcut == '' and registered_item is item
    assert next(source for kind, _, source in bindings if kind == 'menu') is item
    update_spec, update_item = frame._pending_keyboard_commands[1]
    assert update_spec.command_id == 'trust.update'
    assert update_spec.label == 'Check for updates' and update_spec.context == 'main'
    assert update_spec.default_shortcut == '' and update_item is menu_items[1]
    assert [source for kind, _, source in bindings if kind == 'menu'] == menu_items
    class CloseEvent:
        def __init__(self):
            self.vetoed = self.skipped = False
        def CanVeto(self):
            return True
        def Veto(self):
            self.vetoed = True
        def GetVeto(self):
            return self.vetoed
        def Skip(self):
            self.skipped = True
    idle = next(callback for kind, callback, _ in bindings if kind == 'timer')
    destroy = next(callback for kind, callback, _ in bindings if kind == 'destroy')
    return SimpleNamespace(frame=frame, event=CloseEvent(), events=events,
                           renewal=renewal, polling=polling, idle=idle, destroy=destroy)


def test_accepted_close_stops_native_timer_and_hosts_before_owner_destruction():
    probe = lifetime()
    timer = probe.frame.trust_client_timer
    assert timer.IsRunning()
    probe.frame.on_close(probe.event)
    assert probe.event.skipped and not probe.event.vetoed
    assert not timer.IsRunning()
    probe.renewal.close.assert_called_once_with()
    probe.polling.close.assert_called_once_with()
    assert probe.events.index('timer stopped') < probe.events.index('renewal closed')
    assert probe.events.index('polling closed') < next(
        index for index, event in enumerate(probe.events) if isinstance(event, tuple))
    probe.frame.alive = False
    # The later native destroy event is a redundant fallback, not a second
    # access to the already destroyed timer owner.
    event = SimpleNamespace(GetEventObject=lambda: probe.frame, Skip=Mock())
    probe.destroy(event)
    event.Skip.assert_called_once_with()
    probe.renewal.close.assert_called_once_with()
    probe.polling.close.assert_called_once_with()


@pytest.mark.parametrize('reason', ('working', 'unsaved'))
def test_vetoed_close_preserves_polling_and_the_existing_frame(reason):
    probe = lifetime()
    setattr(probe.frame, reason, True)
    probe.frame.on_close(probe.event)
    assert probe.event.vetoed and not probe.frame._closing
    assert probe.frame.trust_client_timer.IsRunning()
    probe.renewal.close.assert_not_called()
    probe.polling.close.assert_not_called()
    assert not any(isinstance(event, tuple) for event in probe.events)


def test_already_queued_idle_callback_has_no_admission_after_accepted_close():
    probe = lifetime()
    probe.frame.on_close(probe.event)
    before = (probe.renewal.set_idle.call_count, probe.polling.set_idle.call_count)
    probe.idle()
    assert (probe.renewal.set_idle.call_count, probe.polling.set_idle.call_count) == before


def test_direct_destroy_fallback_ignores_children_and_stops_only_its_owner():
    probe = lifetime()
    child = SimpleNamespace(GetEventObject=lambda: object(), Skip=Mock())
    probe.destroy(child)
    assert probe.frame.trust_client_timer.IsRunning()
    probe.polling.close.assert_not_called()
    owner = SimpleNamespace(GetEventObject=lambda: probe.frame, Skip=Mock())
    probe.destroy(owner)
    assert not probe.frame.trust_client_timer.IsRunning()
    probe.polling.close.assert_called_once_with()



def _review_ui(choice, available):
    """Execute real review callbacks against explicit native-control boundaries."""
    from carr_library.security.controller import release_text
    from carr_library.security.updates import Release
    controls, jobs, reports = [], [], []
    class Control:
        def __init__(self, *args, **kwargs):
            self.label = kwargs.get('label', '')
            self.value = kwargs.get('value', '')
            self.name = None
            self.callback = None
            controls.append(self)
        def SetName(self, name):
            self.name = name
        def SetLabel(self, label):
            self.label = label
        def SetFocus(self):
            pass
        def Add(self, *args, **kwargs):
            pass
        def Bind(self, event, callback):
            self.callback = callback
    class Dialog:
        destroyed = False
        def __init__(self, *args, **kwargs):
            self.ok = Control()
            self.choice = choice
        def CreateStdDialogButtonSizer(self, *args):
            return Control()
        def FindWindow(self, identifier):
            assert identifier == 101
            return self.ok
        def SetSizer(self, sizer):
            pass
        def ShowModal(self):
            if self.choice == 103:
                button = next((item for item in controls
                               if item.label == 'Update to this version'), None)
                if button is not None:
                    assert button.callback is not None
                    button.callback(None)
            return self.choice
        def EndModal(self, selected):
            assert selected == 103
            self.choice = selected
        def Destroy(self):
            self.destroyed = True
        def __enter__(self):
            return self
        def __exit__(self, *args):
            self.Destroy()
    wx = SimpleNamespace(Dialog=Dialog, TextCtrl=Control, Button=Control,
        BoxSizer=Control, MessageDialog=Dialog, DEFAULT_DIALOG_STYLE=1, RESIZE_BORDER=2,
        VERTICAL=4, TE_MULTILINE=8, TE_READONLY=16, EXPAND=32, ALL=64, ALIGN_RIGHT=128,
        OK=256, CANCEL=512, ID_OK=101, ID_CANCEL=102, ID_APPLY=103, EVT_BUTTON='button',
        YES_NO=1024, NO_DEFAULT=2048, ICON_QUESTION=4096, ID_YES=104)
    source = Path(__file__).resolve().parents[2] / 'src/carr_library/ui/trust_status.py'
    nodes = [node for node in ast.parse(source.read_text(encoding='utf-8')).body
             if isinstance(node, ast.FunctionDef)
             and node.name in ('show_update_review', '_show_managed_update_result')]
    namespace = {'wx': wx, 'release_text': release_text}
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(source), 'exec'), namespace)
    cancelled = Mock(return_value=False)
    frame = SimpleNamespace(cancel_event=SimpleNamespace(is_set=cancelled), report=reports.append)
    def run_job(label, work, *, done, **kwargs):
        jobs.append(SimpleNamespace(label=label, work=work, done=done))
    frame.run_job = run_job
    controller = SimpleNamespace(managed_update_available=available,
        install_review=Mock(return_value={'status': 'complete'}),
        download_review=Mock(return_value=SimpleNamespace(path=Path('verified-package.zip'))),
        restart_update=Mock(return_value={'status': 'restart-requested', 'pid': 101}))
    release = Release('carr-test', 'stable', '0.3.0', 3, '3' * 40, 5,
                      'managed.zip', 123, 'a' * 64, 'Reviewed synthetic release.')
    return SimpleNamespace(namespace=namespace, frame=frame, controller=controller, release=release,
                           controls=controls, jobs=jobs, reports=reports, cancelled=cancelled)


@pytest.mark.parametrize('available', [False, True])
def test_native_review_download_choice_never_dispatches_activation(available):
    probe = _review_ui(101, available)
    probe.namespace['show_update_review'](probe.frame, probe.controller, 'reviewed-repository', probe.release)
    assert len(probe.jobs) == 1 and probe.jobs[0].label == 'Prepare signed update package'
    assert any(item.name == 'Verified update details' for item in probe.controls)
    assert any(item.name == 'Download verified package' for item in probe.controls)
    probe.controller.download_review.assert_not_called()
    probe.jobs[0].work()
    probe.controller.download_review.assert_called_once_with(
        'reviewed-repository', probe.release, cancelled=probe.cancelled)
    probe.controller.install_review.assert_not_called()
    probe.controller.restart_update.assert_not_called()


def test_native_review_update_requires_its_own_explicit_named_button_and_executor():
    probe = _review_ui(103, True)
    probe.namespace['show_update_review'](probe.frame, probe.controller, 'reviewed-repository', probe.release)
    assert len(probe.jobs) == 1 and probe.jobs[0].label == 'Install reviewed signed update'
    assert any(item.name == 'Update to this version' and item.callback is not None
               for item in probe.controls)
    probe.controller.install_review.assert_not_called()
    probe.jobs[0].work()
    probe.controller.install_review.assert_called_once_with(
        'reviewed-repository', probe.release, accepted=True, cancelled=probe.cancelled)
    probe.controller.download_review.assert_not_called()
    probe.controller.restart_update.assert_not_called()


@pytest.mark.parametrize('choice,available', [(102, False), (102, True), (103, False)])
def test_cancelled_or_unconfigured_update_choice_starts_no_job(choice, available):
    probe = _review_ui(choice, available)
    probe.namespace['show_update_review'](probe.frame, probe.controller, 'reviewed-repository', probe.release)
    assert probe.jobs == []
    probe.controller.install_review.assert_not_called()
    probe.controller.download_review.assert_not_called()
    probe.controller.restart_update.assert_not_called()


@pytest.mark.parametrize('status', ['rolled-back', 'nothing-to-recover', 'unknown'])
def test_recovery_outcome_does_not_offer_restart_without_confirmed_completion(status):
    probe = _review_ui(104, True)
    probe.namespace['_show_managed_update_result'](probe.frame, probe.controller, status)
    assert probe.reports and not probe.jobs
    probe.controller.restart_update.assert_not_called()


@pytest.mark.parametrize('choice,expected', [(102, 0), (104, 1)])
def test_completed_update_restart_remains_an_independent_explicit_choice(choice, expected):
    probe = _review_ui(choice, True)
    probe.namespace['_show_managed_update_result'](probe.frame, probe.controller, {'status': 'complete'})
    assert len(probe.jobs) == expected
    probe.controller.restart_update.assert_not_called()
    if expected:
        assert probe.jobs[0].label == 'Restart updated application'
        probe.jobs[0].work()
        probe.controller.restart_update.assert_called_once_with(accepted=True)


def test_help_update_action_reports_unconfigured_authority_without_a_chooser_or_job():
    source = Path(__file__).resolve().parents[2] / 'src/carr_library/ui/trust_status.py'
    function = next(node for node in ast.parse(source.read_text(encoding='utf-8')).body
                    if isinstance(node, ast.FunctionDef) and node.name == 'show_update_check')
    wx = SimpleNamespace(DirDialog=Mock(side_effect=AssertionError('No unconfigured repository chooser')))
    namespace = {'wx': wx}
    exec(compile(ast.Module(body=[function], type_ignores=[]), str(source), 'exec'), namespace)
    frame = SimpleNamespace(report=Mock(), run_job=Mock())
    namespace['show_update_check'](frame)
    frame.report.assert_called_once()
    assert 'No signed update source' in frame.report.call_args.args[0]
    frame.run_job.assert_not_called()
    wx.DirDialog.assert_not_called()
