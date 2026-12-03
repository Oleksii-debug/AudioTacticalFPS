"""Expose the real checked state of native wx list items to Windows readers.

wx.CheckListBox draws check marks inside a standard list box. On Windows the
default accessibility provider describes list items without their check state.
This adapter supplies only those missing item roles/states and sends ordinary
MSAA state notifications after actual user toggles. The existing native control
continues to own selection, checked values, labels and all keyboard behavior.
"""
import sys


def install_checked_list_accessibility(control):
    """Attach after the control's command handlers, which may consume events.

    Returning ACC_NOT_IMPLEMENTED for unchanged accessibility methods keeps the
    native provider responsible for names, child enumeration and navigation.
    Other platforms keep their own native accessibility implementation.
    """
    if sys.platform != "win32":
        return False

    import wx

    if getattr(control, "_research_checked_accessible", None) is not None:
        return True

    class CheckedItemProvider(wx.Accessible):
        def _index(self, child_id):
            index = child_id - 1
            return index if 0 <= index < control.GetCount() else None

        def GetRole(self, child_id):
            if self._index(child_id) is None:
                return super().GetRole(child_id)
            return wx.ACC_OK, wx.ROLE_SYSTEM_CHECKBUTTON

        def GetState(self, child_id):
            index = self._index(child_id)
            if index is None:
                return super().GetState(child_id)
            flags = wx.ACC_STATE_SYSTEM_SELECTABLE | wx.ACC_STATE_SYSTEM_FOCUSABLE
            values = (
                (control.IsChecked(index), wx.ACC_STATE_SYSTEM_CHECKED),
                (control.IsSelected(index), wx.ACC_STATE_SYSTEM_SELECTED),
                (control.HasFocus() and control.IsSelected(index), wx.ACC_STATE_SYSTEM_FOCUSED),
                (not control.IsEnabled(), wx.ACC_STATE_SYSTEM_UNAVAILABLE),
                (not control.IsShownOnScreen(), wx.ACC_STATE_SYSTEM_INVISIBLE),
            )
            for enabled, flag in values:
                if enabled:
                    flags |= flag
            return wx.ACC_OK, flags

    provider = CheckedItemProvider(control)
    control.SetAccessible(provider)
    control._research_checked_accessible = provider

    def checked_changed(event):
        # The wx event follows the native mutation. Accessibility clients can
        # immediately read the same value that the search controller uses.
        index = event.GetInt()
        event.Skip()
        if 0 <= index < control.GetCount():
            wx.Accessible.NotifyEvent(wx.ACC_EVENT_OBJECT_STATECHANGE,
                                      control, wx.OBJID_CLIENT, index + 1)

    control.Bind(wx.EVT_CHECKLISTBOX, checked_changed)
    return True
