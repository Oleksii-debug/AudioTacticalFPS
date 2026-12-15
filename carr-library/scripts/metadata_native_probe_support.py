"""Owned native modal teardown reused from existing #143; source identity added.

No product code, installed acceptance or NVDA observation is simulated.
"""
from hashlib import sha256
import importlib.metadata
from pathlib import Path
import re
import subprocess
import sys
import traceback
from types import SimpleNamespace

def require_source(project, expected):
    project = Path(project).resolve(strict=True)
    if not re.fullmatch('[0-9a-f]{40}', expected):
        raise ValueError('An exact committed source identity is required.')
    observed = subprocess.check_output(['git', 'rev-parse', 'HEAD'],
        cwd=project, timeout=30, text=True).strip()
    if observed != expected:
        raise ValueError('The selected source commit differs from this checkout.')
    try:
        importlib.metadata.distribution('universal-research-library')
    except importlib.metadata.PackageNotFoundError:
        pass
    else:
        raise ValueError('This source qualification requires an uninstalled application.')
    if not (project / 'src/carr_library/__init__.py').is_file():
        raise ValueError('The exact application source directory is absent.')
    return project


def source_bindings(project, expected, *modules):
    project = require_source(project, expected)
    package = project / 'src/carr_library'
    rows = {}
    for module in modules:
        name = module.__name__
        if not name.startswith('carr_library.'):
            raise AssertionError('The selected origin is not a product module.')
        suffix = Path(*name.split('.')[1:])
        target = package / suffix.with_suffix('.py')
        if not target.is_file():
            target = package / suffix / '__init__.py'
        actual = Path(module.__file__).resolve(strict=True)
        if actual != target.resolve(strict=True) or not actual.is_relative_to(package):
            raise AssertionError('The selected module is not the exact source path: ' + name)
        raw = actual.read_bytes()
        relative = 'carr-library/' + actual.relative_to(project).as_posix()
        committed = subprocess.check_output(['git', 'show', expected + ':' + relative],
            cwd=project, timeout=30)
        if raw != committed:
            raise AssertionError('Selected module bytes differ from the committed source: ' + name)
        rows[name] = {'path': str(actual), 'sha256': sha256(raw).hexdigest()}
    return rows

class _OwnedModalAbort:
    """Unwind one owned modal loop per GUI turn, never its suspended parent."""

    def __init__(self, wx, app, owners, report):
        self.wx, self.app, self.owners, self.report = wx, app, owners, report
        self.active = False
        self.timer = None
        self.reported = set()

    def request(self):
        if not self.active:
            self.active = True
            self.wx.CallAfter(self._advance)

    def stop(self):
        self.active = False
        if self.timer is not None:
            self.timer.Stop()
            self.timer = None

    def _advance(self):
        self.timer = None
        if not self.active:
            return
        try:
            # Owners are innermost first. EndModal() requests a return; its
            # IsModal() remains true until that ShowModal() actually unwinds.
            for owner in self.owners():
                if owner is None:
                    continue
                dialog = owner.dialog
                if dialog and dialog.IsModal():
                    if dialog.IsShown():
                        owner.close()
                    self.timer = self.wx.CallLater(10, self._advance)
                    return
            self.active = False
            self.app.ExitMainLoop()
        except (Exception, KeyboardInterrupt):
            detail = traceback.format_exc()
            if detail not in self.reported:
                self.reported.add(detail)
                self.report(detail)
            # Cleanup refusal remains a failure. Do not force-delete a native
            # owner or report silence; the outer owned process bound applies.
            self.timer = self.wx.CallLater(25, self._advance)


def _nested_modal_failure_acceptance(wx, app, check, select_failure_handler):
    """Real Windows negative control for the probe's former nested-loop hang."""
    events, returned, failures = [], [], []
    owners = []
    abort = _OwnedModalAbort(wx, app, lambda: tuple(reversed(owners)), failures.append)

    def fail(detail):
        failures.append(detail)
        abort.request()

    def owner(label, parent):
        dialog = wx.Dialog(parent, title='Owned EPUB failure control — ' + label)
        native_id = dialog.GetId()
        record = SimpleNamespace(dialog=dialog, loop=None, native_id=native_id)

        def destroyed(event):
            if event.GetId() == native_id:
                events.append(label)
            event.Skip()

        def close():
            if wx.EventLoopBase.GetActive() != record.loop:
                raise AssertionError('Attempted to close a suspended ' + label + ' loop.')
            dialog.EndModal(wx.ID_CANCEL)

        record.close = close
        dialog.Bind(wx.EVT_WINDOW_DESTROY, destroyed)
        owners.append(record)
        return record

    def provoke(inner):
        inner.loop = wx.EventLoopBase.GetActive()
        try:
            raise AssertionError('deliberate owned nested-modal failure')
        except AssertionError:
            fail(traceback.format_exc())

    def open_inner(outer):
        outer.loop = wx.EventLoopBase.GetActive()
        inner = owner('inner', outer.dialog)
        wx.CallAfter(provoke, inner)
        try:
            inner.dialog.ShowModal()
            returned.append('inner')
        finally:
            if inner.dialog:
                inner.dialog.Destroy()

    # wxPython MainLoop returns immediately with no top-level windows. Own the
    # actual outer dialog before starting the loop, then show it on that loop.
    outer = owner('outer', None)

    def open_outer():
        wx.CallAfter(open_inner, outer)
        try:
            outer.dialog.ShowModal()
            returned.append('outer')
        finally:
            if outer.dialog:
                outer.dialog.Destroy()
        app.ExitMainLoop()

    select_failure_handler(fail)
    try:
        wx.CallAfter(open_outer)
        app.MainLoop()
    finally:
        abort.stop()
        select_failure_handler(None)
    check('actual nested-modal failure returns child before parent',
          returned == ['inner', 'outer']
          and len(failures) == 1
          and 'deliberate owned nested-modal failure' in failures[0])
    check('actual failed modal owners receive one native destruction each',
          events.count('inner') == 1 and events.count('outer') == 1
          and all(not item.dialog for item in owners))
