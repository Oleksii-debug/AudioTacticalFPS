"""Explicit native review of inert preferences retained by complete backup."""
from pathlib import Path

from ..provider_preferences import MODES, ProfileChoice, ProviderPreferences
from ..provider_preference_transfer import (
    apply_restored_preferences, review_restored_preferences)
from ..providers import ProviderError


def review_restored_choices(frame, parent, preferences, *, source_library, choose, translate):
    """Use current accounts only after every restored scope is explicitly reviewed.

    The existing backend owns validation and publication. Native dialogs collect
    new choices without changing the retained bytes; either default-No or any
    cancellation leaves the whole original preference document untouched.
    """
    import wx
    t = translate

    def current():
        if (source_library is None or getattr(frame, '_closing', False)
                or frame.library is not source_library
                or Path(frame.library.root).absolute() != preferences.root):
            raise ProviderError('The selected library changed. Reopen connections before reviewing a task.')

    current()
    review = review_restored_preferences(preferences.root)
    if wx.MessageBox(t(
            'Restored connection choices came from {source} and contain {count} scopes. '
            'Reconnect accounts first, then review each scope and select current accounts. '
            'Previous request permissions, credentials and budgets are not restored. Continue?',
            source=review.source_library_root, count=len(review.projects)),
            t('Review restored connection choices'),
            wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION, parent) != wx.YES:
        return None
    current()
    rows = preferences.profiles.profiles()
    choices, summary = [], []
    mode_labels = ['LOCAL ONLY — no remote requests',
                   'APPROVED REMOTE — exact reviewed account and data only',
                   'HYBRID — explicit local or remote task choice; no fallback']
    for project, saved in review.projects:
        selected = choose(t('Review mode for {scope}; saved mode: {mode}',
                            scope=project, mode=saved.mode), mode_labels, 0)
        if selected is None:
            return None
        current()
        if type(selected) is not int or not 0 <= selected < len(MODES):
            raise ProviderError('Choose LOCAL ONLY, APPROVED REMOTE or HYBRID.')
        mode = MODES[selected]
        retained = ', '.join(choice.id for choice in saved.allowed) or t('none')
        picker = wx.MultiChoiceDialog(parent, t(
            'Scope: {scope}. Previously allowed account IDs: {accounts}. '
            'Select current accounts available to defaults. None are selected automatically. '
            'Every request still needs separate data and cost approval.',
            scope=project, accounts=retained), t('Allowed accounts'),
            [p.name + ' — ' + p.provider + ' — ' + p.model for p in rows])
        try:
            picker.SetName(t('Allowed accounts'))
            picker.SetSelections([])
            if picker.ShowModal() != wx.ID_OK:
                return None
            indices = tuple(picker.GetSelections())
            if any(type(index) is not int or not 0 <= index < len(rows) for index in indices):
                raise ProviderError('Choose distinct saved accounts for this project.')
            allowed = tuple(ProfileChoice.of(rows[index]) for index in indices)
        finally:
            picker.Destroy()
        current()
        defaults = []
        names = []
        for capability, retained_choice in saved.defaults:
            eligible = [profile for profile in rows if capability in profile.capabilities]
            selected = choose(t('Review {task} default for {scope}; saved account: {account}',
                task=t(capability), scope=project, account=retained_choice.id),
                ['Keep restored choices unchanged', 'Clear this task default',
                 *[p.name + ' — ' + p.provider + ' — ' + p.model for p in eligible]])
            if selected is None or selected == 0:
                return None
            current()
            if type(selected) is not int or not 1 <= selected <= len(eligible) + 1:
                raise ProviderError('Choose an exact saved provider account.')
            if selected > 1:
                profile = eligible[selected - 2]
                defaults.append((capability, ProfileChoice.of(profile)))
                names.append(t('{task}: {account}', task=t(capability), account=profile.name))
            else:
                names.append(t('{task}: no default', task=t(capability)))
        value = ProviderPreferences(mode, allowed, tuple(defaults))
        choices.append((project, value))
        summary.append(t('Scope: {scope}\nMode: {mode}\nAllowed accounts: {accounts}\nDefaults: {defaults}',
            scope=project, mode=mode,
            accounts=', '.join(rows[index].name for index in indices) or t('none'),
            defaults='; '.join(names) or t('none')))
    if wx.MessageBox(t(
            'Apply only these reviewed choices to the current library?\n\n{choices}\n\n'
            'This does not approve any request, restore any credential or budget, '
            'or enable automatic fallback. Original retained choices change only if you choose Yes.',
            choices='\n\n'.join(summary)), t('Apply reviewed connection choices'),
            wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION, parent) != wx.YES:
        return None
    current()
    return apply_restored_preferences(review, tuple(choices))
