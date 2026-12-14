"""Preserve native control identities and enabled states around one desktop job."""

from .menu_localization import _same_native


class JobControlState:
    def __init__(self, owner):
        self.bar = owner.menu_bar
        self.menus = tuple((self.bar.GetMenu(i), bool(self.bar.IsEnabledTop(i)))
                           for i in range(self.bar.GetMenuCount()))
        self.controls = tuple((name, control, bool(control.IsEnabled()))
                              for name in ('choice', 'book', 'cancel_button')
                              if (control := getattr(owner, name, None)) is not None)
        help_menus = [menu for menu, label, _ in getattr(owner, '_canonical_menu_labels', ())
                      if label.replace('&', '') == 'Help']
        self.help_menu = help_menus[0] if len(help_menus) == 1 else None
        self.keep_help = False

    def lock(self, owner, *, keep_help):
        self.keep_help = bool(keep_help)
        for name, control, _ in self.controls:
            if name == 'cancel_button':
                control.Enable()
            else:
                control.Disable()
        self.reconcile_menus(owner)

    def permits_menu(self, bar, menu):
        """Only the original, enabled Help menu may dispatch during a job."""
        if not _same_native(bar, self.bar):
            return False
        states = [enabled for captured, enabled in self.menus
                  if _same_native(menu, captured)]
        return (self.keep_help and states == [True] and self.help_menu is not None
                and _same_native(menu, self.help_menu))

    def reconcile_menus(self, owner):
        """Lock live menu order and remember the initial state of new menus.

        Registration or locale refresh can add menus while a job is active.
        Never restore an unrelated replacement bar or enable an already-disabled
        Help menu. Unobserved new menus remain ineligible for managed dispatch.
        """
        bar = owner.menu_bar
        if not _same_native(bar, self.bar):
            return
        for i in range(bar.GetMenuCount()):
            menu = bar.GetMenu(i)
            enabled = bool(bar.IsEnabledTop(i))
            if not any(_same_native(menu, captured) for captured, _ in self.menus):
                self.menus += ((menu, enabled),)
            if enabled and not self.permits_menu(bar, menu):
                bar.EnableTop(i, False)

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
        try:
            bar = owner.menu_bar
            if not _same_native(bar, self.bar):
                return
            count = bar.GetMenuCount()
        except RuntimeError:
            # The native menu bar may have been destroyed during the job.
            return
        for i in range(count):
            try:
                menu = bar.GetMenu(i)
                states = [enabled for captured, enabled in self.menus
                          if _same_native(menu, captured)]
                if len(states) == 1:
                    bar.EnableTop(i, states[0])
            except RuntimeError:
                # A destroyed menu must not prevent restoration of the other
                # menus or mask the completed service result.
                continue
