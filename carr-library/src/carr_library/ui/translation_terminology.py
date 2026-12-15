"""Native, local-only editor for explicitly reviewed source terminology."""
from copy import deepcopy

from ..assistant.translation_state import text_hash, terminology_inventory
from ..assistant.translation_structure import structure_hash
from .studio_dialog_language import accessible_caption


def terminology_key(profile, value, source, target, structure):
    """Terms cannot silently move to edited text, another account or direction."""
    return (profile.fingerprint, text_hash(value), source, target,
            None if structure is None else structure_hash(structure))


def checked_terms(fragments, inventory):
    if all(item is None for item in inventory) and len(inventory) == len(fragments):
        return None
    return terminology_inventory([row['text'] for row in fragments],
                                 [row['translatable'] for row in fragments], inventory)


def add_term(fragments, inventory, index, left, right):
    if type(index) is not int or not 0 <= index < len(fragments):
        raise ValueError('Choose an exact translatable fragment.')
    proposed = deepcopy(inventory)
    proposed[index] = (proposed[index] or []) + [[left, right]]
    return checked_terms(fragments, proposed)


def edit_terminology(parent, t, fragments, previous):
    """Return (accepted, inventory); cancel never changes the reviewed selection."""
    import wx
    dialog = wx.Dialog(parent, title=t('Local terminology'), size=(780, 650),
                       style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
    layout = wx.BoxSizer(wx.VERTICAL)
    inventory = deepcopy(previous) if previous is not None else [None] * len(fragments)
    selectable = [i for i, row in enumerate(fragments) if row['translatable']]
    if not selectable:
        dialog.Destroy()
        raise ValueError('Choose an exact translatable fragment.')

    def field(label, factory, proportion=0, **kwargs):
        caption = t(label)
        layout.Add(wx.StaticText(dialog, label=caption), 0, wx.ALL, 4)
        control = factory(dialog, **kwargs)
        control.SetName(accessible_caption(caption))
        layout.Add(control, proportion, wx.EXPAND | wx.ALL, 4)
        return control

    fragments_choice = field('Source &fragment', wx.Choice,
                             choices=[str(i) + ' — ' + fragments[i]['text'][:80].replace('\n', ' ')
                                      for i in selectable])
    fragment_text = field('Exact source fragment; read-only', wx.TextCtrl, 1,
                          style=wx.TE_MULTILINE | wx.TE_READONLY)
    left = field('Exact &source phrase', wx.TextCtrl, value='')
    right = field('Approved &target phrase', wx.TextCtrl, value='')
    entries = field('Reviewed ter&ms', wx.ListBox, 1, choices=[])
    status = field('Terminology status', wx.TextCtrl, style=wx.TE_READONLY | wx.TE_MULTILINE)
    actions = wx.BoxSizer(wx.HORIZONTAL)

    def button(label, handler, identity=wx.ID_ANY):
        caption = t(label)
        control = wx.Button(dialog, id=identity, label=caption)
        control.SetName(accessible_caption(caption))
        actions.Add(control, 0, wx.ALL, 4)
        control.Bind(wx.EVT_BUTTON, handler)
        return control

    rows = []
    settling, accepted, approved = False, False, None

    def report(message):
        status.ChangeValue(t(str(message)))

    def refresh():
        rows[:] = [(index, offset) for index, terms in enumerate(inventory) if terms
                   for offset in range(len(terms))]
        entries.SetItems([f'{index}: {inventory[index][offset][0]} → {inventory[index][offset][1]}'
                          for index, offset in rows])

    def selected_fragment(event=None):
        if settling:
            return
        selection = fragments_choice.GetSelection()
        if 0 <= selection < len(selectable):
            fragment_text.ChangeValue(fragments[selectable[selection]]['text'])

    def add(event):
        nonlocal inventory
        if settling:
            return
        try:
            selection = fragments_choice.GetSelection()
            if not 0 <= selection < len(selectable):
                raise ValueError('Choose an exact translatable fragment.')
            inventory = add_term(fragments, inventory, selectable[selection], left.GetValue(), right.GetValue())
            refresh()
            left.ChangeValue('')
            right.ChangeValue('')
            report('Term added. Review the list before accepting.')
            left.SetFocus()
        except Exception as exc:
            report(str(exc))
            status.SetFocus()

    def remove(event):
        if settling:
            return
        selection = entries.GetSelection()
        if 0 <= selection < len(rows):
            index, offset = rows[selection]
            del inventory[index][offset]
            if not inventory[index]:
                inventory[index] = None
            refresh()
            report('Term removed.')

    def clear(event):
        if settling:
            return
        inventory[:] = [None] * len(fragments)
        left.ChangeValue('')
        right.ChangeValue('')
        refresh()
        report('All terms cleared.')

    def accept(event):
        nonlocal settling, accepted, approved
        if settling:
            return
        try:
            if left.GetValue() or right.GetValue():
                raise ValueError('Add or clear the uncommitted phrase fields before accepting.')
            chosen = checked_terms(fragments, inventory)
            # Freeze the reviewed terms before native dismissal can dispatch
            # queued events. A failed dismissal leaves the same editor usable.
            settling = True
            dialog.EndModal(wx.ID_OK)
            approved, accepted = chosen, True
        except Exception as exc:
            settling = False
            report(str(exc))
            status.SetFocus()

    def cancel(event):
        nonlocal settling
        if settling:
            return
        settling = True
        try:
            dialog.EndModal(wx.ID_CANCEL)
        except Exception as exc:
            settling = False
            report(str(exc))
            status.SetFocus()

    fragments_choice.Bind(wx.EVT_CHOICE, selected_fragment)
    button('&Add term', add)
    button('&Remove selected term', remove)
    button('C&lear terms', clear)
    button('Acce&pt terminology', accept, wx.ID_OK)
    button('Cancel', cancel, wx.ID_CANCEL)
    layout.Add(actions, 0, wx.EXPAND)
    dialog.SetSizer(layout)
    dialog.SetEscapeId(wx.ID_CANCEL)
    fragments_choice.SetSelection(0)
    selected_fragment()
    refresh()
    fragments_choice.SetFocus()
    report('Choose a fragment, add exact phrase pairs, then accept. No text is sent.')
    try:
        if dialog.ShowModal() != wx.ID_OK or not accepted:
            return False, None
        return True, approved
    finally:
        settling = True
        dialog.Destroy()
