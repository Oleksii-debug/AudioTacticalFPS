"""Explicit historical review in the existing Import Center and Desktop worker."""
from dataclasses import replace
import json
from threading import Event

from ..ingest.source_profiles import LargeTextProfile, OriginalTextProfile, PdfProfile


def _live(center, dialog=None):
    center._bound()
    if not center or center.IsBeingDeleted() or (dialog is not None and (
            not dialog or dialog.IsBeingDeleted())):
        raise ValueError('The historical import review window is no longer available.')


def _choice(center, caption, message, choices):
    import wx
    _live(center)
    dialog = wx.SingleChoiceDialog(center, message, caption, choices)
    try:
        accepted = dialog.ShowModal() == wx.ID_OK
        _live(center, dialog)
        return dialog.GetSelection() if accepted else None
    finally:
        if dialog and not dialog.IsBeingDeleted():
            dialog.Destroy()


def _acknowledge(center, review):
    import wx
    _live(center)
    dialog = wx.Dialog(center, title='Review historical import adoption', size=(800, 650),
                       style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
    layout = wx.BoxSizer(wx.VERTICAL)
    text = wx.TextCtrl(dialog, value=json.dumps(json.loads(review.payload), ensure_ascii=False,
                       sort_keys=True, indent=2),
                       style=wx.TE_MULTILINE | wx.TE_READONLY | wx.HSCROLL)
    text.SetName('Exact historical evidence and separately selected current import settings')
    layout.Add(text, 1, wx.EXPAND | wx.ALL, 8)
    acknowledge = wx.CheckBox(dialog, label='I understand: prepare a separate current request; '
                              'preserve all old progress and do not start it yet.')
    acknowledge.SetName('Acknowledge separate request and retained historical progress')
    layout.Add(acknowledge, 0, wx.EXPAND | wx.ALL, 8)
    row = wx.BoxSizer(wx.HORIZONTAL)
    accept = wx.Button(dialog, wx.ID_OK, 'Prepare current request')
    accept.Disable()
    acknowledge.Bind(wx.EVT_CHECKBOX, lambda event: accept.Enable(acknowledge.GetValue()))
    row.Add(accept, 0, wx.RIGHT, 8)
    row.Add(wx.Button(dialog, wx.ID_CANCEL, 'Cancel'), 0)
    layout.Add(row, 0, wx.ALL, 8)
    dialog.SetSizer(layout)
    dialog.SetMinSize((650, 500))
    text.SetFocus()
    try:
        accepted = dialog.ShowModal() == wx.ID_OK
        _live(center, dialog)
        return accepted and acknowledge.GetValue() is True
    finally:
        if dialog and not dialog.IsBeingDeleted():
            dialog.Destroy()


def _profile(center, item):
    maximum = center.large_mib.GetValue()
    if type(maximum) is not int or not 1 <= maximum <= 4096:
        raise ValueError('Choose the current original allowance from 1 through 4096 MiB.')
    maximum *= 1024**2
    if item.mime == 'text/plain':
        choice = _choice(center, 'Current TXT interpretation',
            'The old form-feed journal remains unchanged. Choose the new request interpretation.',
            ['Keep complete form-feed fields (at most 8 MiB per field and 65,536 fields)',
             'Create current bounded text fragments (at most 65,536 characters per fragment)'])
        if choice is None:
            return None
        if choice not in (0, 1):
            raise ValueError('Choose a current TXT interpretation.')
        return (OriginalTextProfile if choice == 0 else LargeTextProfile)(maximum)
    if item.mime == 'application/pdf':
        choice = _choice(center, 'Current PDF interpretation',
            'The new request will use the current PDF owner and the displayed current OCR settings.',
            ['Current PDF profile; retained original, physical pages, fresh independent OCR review'])
        return PdfProfile(maximum) if choice == 0 else None
    raise ValueError('Historical adoption currently supports retained TXT and PDF originals.')


def review_archived_imports(center, event=None):
    """List, review, acknowledge and prepare through one captured current owner."""
    try:
        _live(center)
        if center.busy or center.frame.working:
            raise ValueError('Wait or cancel the current operation before reviewing archived imports.')
        library, workspace, root = center.library, center.workspace, center.library.root
        owner = library.historical_imports(workspace)
        center._historical_owner = owner
        cancellation = Event()
        center._historical_cancel = cancellation
        def cancelled():
            # Pure owner data only: the actual worker never touches a wx peer.
            return (cancellation.is_set() or center.closed
                    or getattr(center.frame, '_closing', False)
                    or center.frame.library is not library
                    or center.library is not library or center.workspace != workspace
                    or library.root != root or center._historical_owner is not owner
                    or center.frame.cancel_event.is_set())
        def bound(*, completed=False):
            if (center.library is not library or center.workspace != workspace
                    or library.root != root or center._historical_owner is not owner):
                raise ValueError('The historical import review owner changed.')
            _live(center)
            if not completed and cancelled():
                raise InterruptedError('Historical import review cancelled; no next action was admitted.')
        def prepared(result):
            # A real prepared request remains visible after a late Cancel;
            # this acknowledgement starts no further work.
            bound(completed=True)
            center._historical_request = (library, workspace, root, result.request_id)
            center.report('Current request ' + result.request_id + ' is ' + result.state + '. '
                'All historical request and journal bytes remain unchanged. Choose Run prepared request '
                'when ready, or use Library, Resume interrupted import after reopening the application.')
        def reviewed(review):
            bound()
            if not _acknowledge(center, review):
                center.report('Historical import review closed. No current request was prepared.')
                return
            bound()
            center._job('Preparing the reviewed current request',
                lambda: owner.adopt(review, acknowledge_new_request=True,
                                    cancelled=cancelled), prepared)
        def listed(items):
            bound()
            if not items:
                center.report('No retained historical import records are available in this workspace. '
                    'Older archives without pending bytes require the original complete backup.')
                return
            from .import_center import readable
            selected = _choice(center, 'Retained historical imports',
                'Choose one archived record to review. This list does not resume old work.',
                [f'{index + 1}. {readable(item.title)} — {readable(item.state)} — '
                 f'{item.size_bytes} bytes — {item.request_id}' for index, item in enumerate(items)])
            if selected is None:
                center.report('Historical import selection cancelled.')
                return
            if type(selected) is not int or not 0 <= selected < len(items):
                raise ValueError('Choose a retained historical import.')
            item = items[selected]
            profile = _profile(center, item)
            if profile is None:
                center.report('Current source-profile selection cancelled.')
                return
            config = replace(center.ocr_config)
            bound()
            center._job('Verifying the exact historical import and current choices',
                lambda: owner.review(item, source_profile=profile, config=config,
                                     cancelled=cancelled), reviewed)
        center._job('Reading retained historical import evidence',
                    lambda: owner.list_saved(cancelled=cancelled), listed)
    except Exception as exc:
        if center and not center.IsBeingDeleted() and not center.closed:
            center.report(str(exc))


def run_prepared_request(center, event=None):
    """A separate user action invokes the ordinary current resumable worker."""
    try:
        _live(center)
        if center.busy or center.frame.working:
            raise ValueError('Wait or cancel the current operation before starting a prepared request.')
        selected = getattr(center, '_historical_request', None)
        if (selected is None or selected[0] is not center.library
                or selected[1:3] != (center.workspace, center.library.root)):
            raise ValueError('Review and prepare a historical import in this window first.')
        library, workspace, root, request_id = selected
        cancellation = Event()
        center._historical_cancel = cancellation
        def cancelled():
            return (cancellation.is_set() or center.closed
                    or getattr(center.frame, '_closing', False)
                    or center.frame.library is not library
                    or center.library is not library or center.workspace != workspace
                    or library.root != root or center.frame.cancel_event.is_set())
        timeout = center.large_timeout.GetValue()
        if type(timeout) is not int or not 30 <= timeout <= 7200:
            raise ValueError('Choose the current worker deadline from 30 through 7200 seconds.')
        def done(result):
            _live(center)
            if (center.library is not library or center.workspace != workspace
                    or library.root != root):
                return
            center.report('Current adopted request ' + request_id + ': ' +
                str(result.get('state', 'failed')) + '. ' +
                str(result.get('message') or result.get('error') or '') +
                ' The historical journal remains unchanged and is never the current execution journal.')
        def run():
            if cancelled():
                raise InterruptedError('The prepared request owner changed or was cancelled.')
            return library.resume_import(workspace, request_id, timeout=timeout,
                                          cancelled=cancelled)
        center._job('Running the explicitly prepared current request', run, done)
    except Exception as exc:
        if center and not center.IsBeingDeleted() and not center.closed:
            center.report(str(exc))
