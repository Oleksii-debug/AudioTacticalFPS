"""Explicit selection of the existing complete-backup byte/record contract."""
from contextlib import contextmanager

from ..backup_capacity import LARGE_SOURCE_PROFILE
from .backup_dialog_labels import backup_translator

CHOICES = (
    'Ordinary backup: existing 512 MiB database and import-journal allowance',
    'Large originals and catalog: named large-source-v1 profile, including saved large TXT/PDF requests',
)


def backup_dialog_error(error):
    """Keep the primary diagnostic and any cleanup note in accessible status text."""
    return "\n".join((str(error), *getattr(error, "__notes__", ())))


@contextmanager
def backup_dialog_lifetime(dialog, translate, *, capacity=False):
    """Settle the native owner before returning any selection or consent."""
    closed = ('The backup capacity dialog did not confirm closure.' if capacity else
              'The backup dialog did not confirm closure.')
    note = ('Backup capacity dialog cleanup also failed: {error}' if capacity else
            'Backup dialog cleanup also failed: {error}')

    def destroy():
        # wx reports whether deletion succeeded or was scheduled.
        if dialog.Destroy() is False:
            raise RuntimeError(translate(closed))

    try:
        yield
    except BaseException as error:
        try:
            destroy()
        except BaseException as cleanup:
            error.add_note(translate(note, error=cleanup))
        raise
    else:
        destroy()


def choose_backup_capacity(parent):
    """Return (accepted, profile); cancelling never means ordinary approval."""
    import wx
    translate = backup_translator(parent)
    dialog = wx.SingleChoiceDialog(parent,
        translate('Choose the capacity profile for this complete backup. The large profile is required '
        'for explicitly prepared large TXT/PDF requests. Individual audio and other sidecar limits remain unchanged.'),
        translate('Complete-backup capacity'), tuple(translate(choice) for choice in CHOICES))
    with backup_dialog_lifetime(dialog, translate, capacity=True):
        from .research_actions import localize_dialog_buttons
        dialog.SetName(translate('Complete-backup capacity'))
        localize_dialog_buttons(dialog, parent, wx)
        dialog.SetSelection(0)
        if dialog.ShowModal() != wx.ID_OK:
            return False, None
        selected = dialog.GetSelection()
        if type(selected) is not int or selected not in (0, 1):
            raise ValueError(translate('Choose an explicit complete-backup capacity profile.'))
        return True, None if selected == 0 else LARGE_SOURCE_PROFILE
