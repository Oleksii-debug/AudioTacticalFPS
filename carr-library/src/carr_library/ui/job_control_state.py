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
        def current_menus():
            if not _same_native(owner.menu_bar, self.bar):
                raise RuntimeError('Desktop menu changed before job admission.')
            return tuple(self.bar.GetMenu(i) for i in range(self.bar.GetMenuCount()))

        menus = current_menus()
        if (len(menus) != len(self.menus)
                or any(sum(_same_native(menu, captured) for menu in menus) != 1
                       for captured, _ in self.menus)):
            raise RuntimeError('Desktop menu changed before job admission.')
        plan = []
        for menu in menus:
            states = [enabled for captured, enabled in self.menus
                      if _same_native(menu, captured)]
            if len(states) != 1:
                raise RuntimeError('Desktop menu changed before job admission.')
            allowed = (keep_help and states[0] and self.help_menu is not None
                       and _same_native(menu, self.help_menu))
            plan.append(bool(allowed))

        def require_order():
            live = current_menus()
            if (len(live) != len(menus)
                    or any(not _same_native(left, right) for left, right in zip(live, menus))):
                raise RuntimeError('Desktop menu changed before job admission.')

        for i, allowed in enumerate(plan):
            # EnableTop itself may dispatch a native callback. Never apply the
            # next positional update to a different menu, even on the last call.
            require_order()
            self.bar.EnableTop(i, allowed)
        require_order()
        if any(bool(self.bar.IsEnabledTop(i)) != allowed for i, allowed in enumerate(plan)):
            raise RuntimeError('Desktop menu changed before job admission.')
        require_order()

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
        # Each restoration can also dispatch native callbacks. Resolve the
        # original menu by identity again, not a saved or advancing index.
        for captured, enabled in self.menus:
            try:
                if not _same_native(owner.menu_bar, bar):
                    return
                matches = []
                for i in range(bar.GetMenuCount()):
                    try:
                        if _same_native(bar.GetMenu(i), captured):
                            matches.append(i)
                    except RuntimeError:
                        continue
                if (len(matches) == 1 and _same_native(owner.menu_bar, bar)
                        and _same_native(bar.GetMenu(matches[0]), captured)):
                    bar.EnableTop(matches[0], enabled)
            except RuntimeError:
                # One destroyed wrapper must not suppress the remaining live
                # menus or mask a completed service result.
                continue
