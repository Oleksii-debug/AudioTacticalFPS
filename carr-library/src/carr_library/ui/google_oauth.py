"""Explicit current-owner setup for an existing Google Desktop refresh grant."""


def show_google_refresh(parent, frame, store, profile, *, wx_module=None):
    if wx_module is None:
        import wx as wx_module
    wx = wx_module
    from pathlib import Path
    from ..audio.jobs import checked_directory
    from ..google_oauth import refresh_credential
    from ..providers import ProviderError

    library, root = frame.library, Path(frame.library.root)
    if profile.provider != 'google-translation-v3':
        raise ProviderError('Select an existing Google Advanced v3 profile before configuring renewal.')

    def root_snapshot():
        selected = checked_directory(root)
        metadata = selected.lstat()
        return selected, metadata.st_dev, metadata.st_ino

    original_root = root_snapshot()

    def current():
        if (getattr(frame, '_closing', False) or frame.library is not library
                or Path(library.root) != root or root_snapshot() != original_root
                or store.path.absolute() != original_root[0] / 'api-connections.json'):
            raise ProviderError('The selected library or account changed. Reopen its connection settings.')
        selected = next((item for item in store.profiles() if item.id == profile.id), None)
        if selected != profile or root_snapshot() != original_root:
            raise ProviderError('The selected library or account changed. Reopen its connection settings.')

    current()
    form = wx.Dialog(parent, title='Google token renewal', size=(740, 650),
                     style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
    secret_controls = []
    try:
        box = wx.BoxSizer(wx.VERTICAL)
        notice = wx.StaticText(form, label=(
            'Use the client ID and refresh token from your already authorized Google Desktop app grant.\n'
            'No sign-in, browser, credential file or network request starts from this window.\n'
            'Only a later explicitly approved job may contact oauth2.googleapis.com to renew a token.\n'
            'The token exchange contains credentials only; source text goes to the selected translation API.\n'
            'Replacing the credential normally requires fresh approval for saved jobs.'))
        notice.Wrap(690)
        box.Add(notice, 0, wx.ALL | wx.EXPAND, 8)

        def field(label, *, password=False):
            box.Add(wx.StaticText(form, label=label), 0, wx.ALL, 4)
            control = wx.TextCtrl(form, style=wx.TE_PASSWORD if password else 0)
            control.SetName(label)
            if password:
                secret_controls.append(control)
            box.Add(control, 0, wx.ALL | wx.EXPAND, 4)
            return control

        client_id = field('Google Desktop app client ID')
        client_secret = field('Google Desktop app client secret; blank only if your client does not use one',
                              password=True)
        refresh_token = field('Authorized Google refresh token', password=True)
        same_account = wx.CheckBox(form, label='I confirm this is the same account; preserve exact existing approvals')
        same_account.SetName('Explicit same-account renewal')
        same_account.SetValue(False)
        same_account.Enable(bool(profile.credential_ref))
        box.Add(same_account, 0, wx.ALL | wx.EXPAND, 8)
        box.Add(form.CreateButtonSizer(wx.OK | wx.CANCEL), 0, wx.ALL, 8)
        form.SetSizer(box)
        if form.ShowModal() != wx.ID_OK:
            return None
        current()
        values = client_id.GetValue(), client_secret.GetValue(), refresh_token.GetValue()
        preserve = bool(same_account.GetValue())
        refresh_credential(*values, profile.endpoint)
        if preserve and not profile.credential_ref:
            raise ProviderError('Same-account renewal requires an existing connected profile.')
        decision = ('You explicitly confirm the same account. Existing exact approvals will remain valid.'
                    if preserve else 'This replacement receives a new credential reference. Saved jobs need fresh approval.')
        if wx.MessageBox(
                'Store this Desktop refresh grant in Windows Credential Manager for ' + profile.name
                + '?\n\n' + decision
                + '\n\nA later authorized job may use https://oauth2.googleapis.com/token. '
                'The application cannot establish the account principal from this opaque grant. '
                'Existing job consent and budgets remain required. No request is made now.',
                'Store the selected Google refresh grant',
                wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION, form) != wx.YES:
            return None
        current()
        return store.save_google_refresh(profile, *values, renew_same_account=preserve, current=current)
    finally:
        # A host closing during a nested modal may already have destroyed these
        # native controls; cleanup must not replace the original operation error.
        for control in secret_controls:
            try:
                control.ChangeValue('')
            except RuntimeError:
                pass
        try:
            form.Destroy()
        except RuntimeError:
            pass
