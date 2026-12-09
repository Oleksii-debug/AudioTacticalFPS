"""Preserve native control identities and enabled states around one desktop job."""

from .menu_localization import _same_native


def _control_enabled(control):
    intrinsic = getattr(control, 'IsThisEnabled', None)
    return bool(intrinsic() if callable(intrinsic) else control.IsEnabled())


class JobControlState:
    def __init__(self, owner):
        self.bar = owner.menu_bar
        self.menus = tuple((self.bar.GetMenu(i), bool(self.bar.IsEnabledTop(i)))
                           for i in range(self.bar.GetMenuCount()))
        # A modal child disables the owner effectively, not intrinsically.
        # Restoring effective False would permanently disable the notebook
        # and its editor after the modal closes. Snapshot the local flag.
        self.controls = tuple((name, control, _control_enabled(control))
                              for name in ('choice', 'book', 'cancel_button')
                              if (control := getattr(owner, name, None)) is not None)
        help_menus = [menu for menu, label, _ in getattr(owner, '_canonical_menu_labels', ())
                      if label.replace('&', '') == 'Help']
        self.help_menu = help_menus[0] if len(help_menus) == 1 else None

    def lock(self, owner, *, keep_help):
        if not _same_native(owner.menu_bar, self.bar):
            raise RuntimeError('Desktop menu changed before job admission.')
        for name, control, _ in self.controls:
            if not _same_native(getattr(owner, name, None), control):
                raise RuntimeError('Desktop control changed before job admission.')
            if name == 'cancel_button':
                control.Enable()
            else:
                control.Disable()
        # Native control updates can change the menu order. Resolve current
        # positions by identity and refuse an unowned menu rather than leaving
        # an unknown command enabled during the job.
        if not _same_native(owner.menu_bar, self.bar):
            raise RuntimeError('Desktop menu changed before job admission.')
        plan = []
        for i in range(self.bar.GetMenuCount()):
            menu = self.bar.GetMenu(i)
            states = [enabled for captured, enabled in self.menus
                      if _same_native(menu, captured)]
            if len(states) != 1:
                raise RuntimeError('Desktop menu changed before job admission.')
            allowed = (keep_help and states[0] and self.help_menu is not None
                       and _same_native(menu, self.help_menu))
            plan.append(bool(allowed))
        for i, allowed in enumerate(plan):
            self.bar.EnableTop(i, allowed)

    def restore(self, owner):
        # A rebuilt panel/menu is not owned by this operation's snapshot.
        for name, control, enabled in self.controls:
            current = getattr(owner, name, None)
            if current is not None and _same_native(current, control):
                try:
                    (current.Enable if enabled else current.Disable)()
                except RuntimeError:
                    # Native wrapper may already be destroyed.
                    continue
        bar = owner.menu_bar
        if not _same_native(bar, self.bar):
            return
        try:
            count = bar.GetMenuCount()
        except RuntimeError:
            # A destroyed bar cannot be restored; still deliver the job result.
            return
        for i in range(count):
            try:
                menu = bar.GetMenu(i)
                states = [enabled for captured, enabled in self.menus
                          if _same_native(menu, captured)]
                if len(states) == 1:
                    bar.EnableTop(i, states[0])
            except RuntimeError:
                # Match the destroyed-control policy above: one dead wrapper
                # must not suppress restoration of the remaining live menus.
                continue
