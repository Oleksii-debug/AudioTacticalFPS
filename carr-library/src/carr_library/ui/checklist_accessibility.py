"""MSAA check states for the native Windows library checklist.

wxMSW's owner-drawn CheckListBox exposes list selection through the standard
listbox provider, but not its separate check marks. Simple accessible children
keep native focus/navigation while reporting the actual IsChecked state.
wx is loaded only when a desktop control is created.
"""


def attach_checklist_accessibility(control, language='en'):
    """Attach to a single-selection checklist; return None on other wx ports.

    The caller forwards EVT_CHECKLISTBOX to notify_checked after the native
    control has changed. Do not add a second handler that an existing binding
    could consume. Programmatic Check calls do not emit that wx command event.
    """
    import wx

    if getattr(wx, 'Platform', None) != '__WXMSW__':
        return None

    class ChecklistAccessible(wx.Accessible):
        def _is_item(self, child_id):
            return 1 <= child_id <= control.GetCount()

        def GetChildCount(self):
            return wx.ACC_OK, control.GetCount()

        def GetChild(self, child_id):
            if child_id == 0:
                return wx.ACC_OK, self
            if self._is_item(child_id):
                # ACC_OK + None is a simple child of this provider, not a
                # separate native list item with the incomplete stock state.
                return wx.ACC_OK, None
            return wx.ACC_INVALID_ARG, None

        def GetName(self, child_id):
            if child_id == 0:
                return wx.ACC_OK, control.GetName()
            if self._is_item(child_id):
                return wx.ACC_OK, control.GetString(child_id - 1)
            return wx.ACC_INVALID_ARG, ''

        def GetRole(self, child_id):
            if child_id == 0:
                return wx.ACC_OK, wx.ROLE_SYSTEM_LIST
            if self._is_item(child_id):
                return wx.ACC_OK, wx.ROLE_SYSTEM_CHECKBUTTON
            return wx.ACC_INVALID_ARG, wx.ROLE_NONE

        def GetState(self, child_id):
            if child_id == 0:
                return wx.ACC_NOT_IMPLEMENTED, 0
            if not self._is_item(child_id):
                return wx.ACC_INVALID_ARG, 0
            index = child_id - 1
            state = wx.ACC_STATE_SYSTEM_SELECTABLE
            if control.IsEnabled():
                state |= wx.ACC_STATE_SYSTEM_FOCUSABLE
                if control.HasFocus() and control.GetSelection() == index:
                    state |= wx.ACC_STATE_SYSTEM_FOCUSED
            else:
                state |= wx.ACC_STATE_SYSTEM_UNAVAILABLE
            if not control.IsShownOnScreen():
                state |= wx.ACC_STATE_SYSTEM_INVISIBLE
            if control.IsSelected(index):
                state |= wx.ACC_STATE_SYSTEM_SELECTED
            if control.IsChecked(index):
                state |= wx.ACC_STATE_SYSTEM_CHECKED
            return wx.ACC_OK, state

        def GetDefaultAction(self, child_id):
            if child_id == 0:
                return wx.ACC_OK, ''
            if not self._is_item(child_id):
                return wx.ACC_INVALID_ARG, ''
            actions = ('Позначити', 'Зняти позначку') if language == 'uk' else ('Check', 'Uncheck')
            return wx.ACC_OK, actions[bool(control.IsChecked(child_id - 1))]

        def DoDefaultAction(self, child_id):
            if child_id == 0:
                return wx.ACC_NOT_SUPPORTED
            if not self._is_item(child_id):
                return wx.ACC_INVALID_ARG
            if not control.IsEnabled():
                return wx.ACC_FAIL
            index = child_id - 1
            control.Check(index, not control.IsChecked(index))
            event = wx.CommandEvent(wx.EVT_CHECKLISTBOX.typeId, control.GetId())
            event.SetInt(index)
            event.SetEventObject(control)
            # Use the same controller invalidation and state notification as
            # native Space/mouse toggles; do not move highlight or keyboard focus.
            control.GetEventHandler().ProcessEvent(event)
            return wx.ACC_OK

        def notify_checked(self, index):
            if self._is_item(index + 1):
                # wxWidgets queues NotifyWinEvent until its own change is done.
                wx.Accessible.NotifyEvent(
                    wx.ACC_EVENT_OBJECT_STATECHANGE, control, wx.OBJID_CLIENT, index + 1)

    accessible = ChecklistAccessible(control)
    control.SetAccessible(accessible)
    return accessible
