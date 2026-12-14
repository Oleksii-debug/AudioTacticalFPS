"""Bind native export confirmation to the exact selected destination.

The file picker chooses a path. The existing research export publisher checks
the same immutable destination snapshot after any queued rendering. A new path
always keeps no-clobber semantics, even if another file appears while waiting.
"""
from ..research.export_file import capture_export_destination
from .studio_dialog_language import dialog_translator


_UK = {
    'Replace the existing export file?\n{destination}': 'Замінити наявний файл експорту?\n{destination}',
    'Replace export file': 'Заміна файла експорту',
    'Replace': 'Замінити',
    'Keep existing file': 'Залишити наявний файл',
    'The export confirmation dialog did not confirm closure.':
        'Закриття діалогу підтвердження експорту не підтверджено.',
    'Export confirmation dialog cleanup also failed: {error}':
        'Також не вдалося закрити діалог підтвердження експорту: {error}',
}


def _confirm_replace(parent, destination):
    import wx

    tr = dialog_translator(parent, _UK)
    title = tr('Replace export file')
    question = wx.MessageDialog(
        parent, tr('Replace the existing export file?\n{destination}', destination=destination),
        title,
        style=wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION)
    def destroy():
        # wx.Window.Destroy reports whether deletion succeeded or was scheduled.
        if question.Destroy() is False:
            raise RuntimeError(tr('The export confirmation dialog did not confirm closure.'))

    try:
        if title != 'Replace export file':
            question.SetYesNoLabels(tr('Replace'), tr('Keep existing file'))
        accepted = question.ShowModal() == wx.ID_YES
    except BaseException as error:
        try:
            destroy()
        except BaseException as cleanup:
            error.add_note(tr('Export confirmation dialog cleanup also failed: {error}', error=cleanup))
        raise
    else:
        # Even Yes grants no approval if native cleanup was not acknowledged.
        destroy()
        return accepted


def approve_export_destination(parent, destination, *, private_root, confirm=None):
    """Capture before asking; return None on decline, otherwise the same snapshot.

    The optional confirm native-dialog adapter must return True for affirmative
    consent. Capturing a snapshot alone grants no overwrite consent. Native
    callers pass the result unchanged to the existing export writer.
    """
    approval = capture_export_destination(destination, private_root=private_root)
    if not approval.require_absent:
        ask = _confirm_replace if confirm is None else confirm
        if ask(parent, approval.target) is not True:
            return None
    return approval
