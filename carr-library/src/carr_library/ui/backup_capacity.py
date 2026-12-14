"""Explicit selection of the existing complete-backup byte/record contract."""
from ..backup_capacity import LARGE_SOURCE_PROFILE
from .backup_dialog_labels import backup_translator

CHOICES = (
    'Ordinary backup: existing 512 MiB database and import-journal allowance',
    'Large originals and catalog: named large-source-v1 profile, including saved large TXT/PDF requests',
)


def choose_backup_capacity(parent):
    """Return (accepted, profile); cancelling never means ordinary approval."""
    import wx
    translate = backup_translator(parent)
    dialog = wx.SingleChoiceDialog(parent,
        translate('Choose the capacity profile for this complete backup. The large profile is required '
        'for explicitly prepared large TXT/PDF requests. Individual audio and other sidecar limits remain unchanged.'),
        translate('Complete-backup capacity'), tuple(translate(choice) for choice in CHOICES))
    primary = None
    try:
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
    except BaseException as error:
        primary = error
        raise
    finally:
        try:
            dialog.Destroy()
        except BaseException:
            if primary is None:
                raise
            primary.add_note('The backup capacity dialog could not be destroyed after the primary failure.')
