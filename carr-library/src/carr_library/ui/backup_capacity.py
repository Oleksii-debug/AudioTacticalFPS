"""Explicit selection of the existing complete-backup byte/record contract."""
from ..backup_capacity import LARGE_SOURCE_PROFILE, RESEARCH_LIBRARY_PROFILE

CHOICES = (
    'Ordinary backup: existing 512 MiB database and import-journal allowance',
    'Large originals and catalog: named large-source-v1 profile, including saved large TXT/PDF requests',
    'Research library: research-library-v1, up to 100,000 jobs and 4,000,000 retained checkpoints',
)


def _live_modal_peer(dialog, wx_module):
    """Observe native pending destruction before reading or destroying a modal."""
    if not dialog or dialog.IsBeingDeleted():
        return False
    # Top-level Destroy can queue the peer before IsBeingDeleted changes.
    application = wx_module.GetApp()
    return bool(application) and not application.IsScheduledForDestruction(dialog)


def choose_backup_capacity(parent):
    """Return (accepted, profile); cancelling never means ordinary approval."""
    import wx
    dialog = wx.SingleChoiceDialog(parent,
        'Choose the capacity profile for this complete backup. The large profile is required '
        'for explicitly prepared large TXT/PDF requests. Individual audio and other sidecar limits remain unchanged.',
        'Complete-backup capacity', CHOICES)
    native_id, alive = dialog.GetId(), [True]
    def destroyed(event):
        if event.GetId() == native_id:
            alive[0] = False
        event.Skip()
    dialog.Bind(wx.EVT_WINDOW_DESTROY, destroyed)
    try:
        dialog.SetSelection(0)
        answer = dialog.ShowModal()
        if not alive[0] or not _live_modal_peer(dialog, wx) or answer != wx.ID_OK:
            return False, None
        selected = dialog.GetSelection()
        if type(selected) is not int or selected not in (0, 1, 2):
            raise ValueError('Choose an explicit complete-backup capacity profile.')
        return True, (None, LARGE_SOURCE_PROFILE, RESEARCH_LIBRARY_PROFILE)[selected]
    finally:
        if alive[0] and _live_modal_peer(dialog, wx):
            dialog.Destroy()
