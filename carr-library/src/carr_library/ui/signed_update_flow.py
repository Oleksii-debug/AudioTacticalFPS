"""Native explicit review and new-folder handoff for signed updates."""
from pathlib import Path
from hashlib import sha256

from ..security._files import TrustError, read_bytes
from ..security.controller import release_text
from ..security.installed_updates import PreparedUpdateFolder
from ..security.updates import UpdateCancelled
from ..audio.jobs import checked_directory
from .trust_labels import translator


SETUP_EXPLANATION = (
    "Updates connect only after you choose Check. The installed owner profile fixes "
    "the publisher trust, product, channel and server. A downloaded file or a pasted "
    "address cannot replace that trust. If the profile is missing, ask the owner for "
    "a complete installation package with updates configured."
)
CANCEL_EXPLANATION = (
    "Use Cancel current operation to stop checking, downloading or preparing a folder. "
    "A cancelled transfer keeps only an unverified resumable prefix; a package already "
    "verified and saved stays available."
)


def named_reader(wx, parent, layout, caption, value):
    # The native preceding sibling, not SetName alone, supplies the Edit name.
    layout.Add(wx.StaticText(parent, label=caption), 0, wx.LEFT | wx.RIGHT | wx.TOP, 8)
    control = wx.TextCtrl(parent, value=value, style=wx.TE_MULTILINE | wx.TE_READONLY)
    control.SetName(caption)
    layout.Add(control, 1, wx.EXPAND | wx.ALL, 8)
    return control


def _review(frame, title, caption, text, action=None):
    import wx
    tr = translator(frame)
    dialog = wx.Dialog(frame, title=tr(title), size=(760, 600),
                       style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
    try:
        layout = wx.BoxSizer(wx.VERTICAL)
        reader = named_reader(wx, dialog, layout, tr(caption), text)
        buttons = wx.BoxSizer(wx.HORIZONTAL)
        if action is not None:
            accept = wx.Button(dialog, wx.ID_OK, label=tr(action))
            accept.SetName(tr(action))
            buttons.Add(accept, 0, wx.ALL, 8)
        close = wx.Button(dialog, wx.ID_CANCEL, label=tr("Cancel" if action else "Close"))
        close.SetDefault()
        buttons.Add(close, 0, wx.ALL, 8)
        layout.Add(buttons, 0, wx.ALIGN_RIGHT)
        dialog.SetSizer(layout)
        dialog.SetEscapeId(wx.ID_CANCEL)
        reader.SetFocus()
        return dialog.ShowModal() == wx.ID_OK
    finally:
        dialog.Destroy()


def show_setup_information(frame):
    tr = translator(frame)
    _review(frame, "Signed update setup", "License and update status",
            tr(SETUP_EXPLANATION) + "\n\n" + tr(CANCEL_EXPLANATION))


def _update_operation(operation):
    try:
        return operation()
    except UpdateCancelled as error:
        # Keep the existing service exception and its cause, while using the
        # desktop worker's established cancellation result classification.
        raise InterruptedError(str(error)) from error


def _verified_result(operation):
    # Preserve the typed package/release itself. The canonical outer status
    # prevents a late Stop from relabelling its already committed publication.
    return {"status": "VERIFIED", "value": _update_operation(operation)}


def check_update(frame, controller, repository):
    tr = translator(frame)
    frame.run_job(tr("Check signed update"),
        lambda: _verified_result(lambda: controller.check_repository(
            repository, cancelled=frame.cancel_event.is_set)),
        done=lambda result: show_release(frame, controller, repository, result["value"]),
        failed=lambda error: frame.report(tr("Signed update operation stopped: {error}", error=error)))


def show_release(frame, controller, repository, release):
    tr = translator(frame)
    if not _review(frame, "Review signed update", "Verified update details",
                   release_text(release, translate=tr) + "\n\n" + tr(CANCEL_EXPLANATION),
                   "Download verified package"):
        return
    frame.run_job(tr("Prepare signed update package"),
        lambda: _verified_result(lambda: controller.download_review(
            repository, release, cancelled=frame.cancel_event.is_set)),
        done=lambda result: show_package(frame, controller, result["value"]),
        failed=lambda error: frame.report(tr("Signed update operation stopped: {error}", error=error)))


def show_package(frame, controller, package):
    import wx
    tr = translator(frame)
    text = tr(
        "Verified package: {path}\n\nChoose a new application folder to prepare the complete package. "
        "After preparation, open that folder and run Install.cmd. Keep this application and your library "
        "in their current folders until you choose to switch. Use Backup before opening existing data "
        "with another version.", path=package.path)
    # Explicit injected legacy/offline controllers keep their existing handoff.
    action = "Prepare new application folder" if callable(getattr(controller, "prepare_new_folder", None)) else None
    if not _review(frame, "Verified package ready", "Verified package and next step", text, action):
        return
    with wx.DirDialog(frame, tr("Choose the parent folder for the new application")) as chooser:
        if chooser.ShowModal() != wx.ID_OK:
            return
        parent = Path(chooser.GetPath())
    default = "Resonance-" + package.release.version + "-" + str(package.release.build)
    with wx.TextEntryDialog(frame, tr("New application folder name"),
                            tr("Prepare new application folder"), value=default) as chooser:
        if chooser.ShowModal() != wx.ID_OK:
            return
        name = chooser.GetValue()
    # Validate a single filename before Path joining can reinterpret an absolute
    # or multi-component spelling. Native selection remains an explicit action.
    try:
        from ..security._files import component
        component(name)
    except (ValueError, OSError) as error:
        frame.report(tr("Signed update operation stopped: {error}", error=error))
        return
    frame.run_job(tr("Preparing new application folder"),
        lambda: _update_operation(lambda: controller.prepare_new_folder(
            package, parent / name, protected_roots=(frame.library.root,),
            cancelled=frame.cancel_event.is_set)),
        done=lambda prepared: show_prepared_folder(frame, prepared),
        failed=lambda error: frame.report(tr("Signed update operation stopped: {error}", error=error)))


def show_prepared_folder(frame, prepared):
    import wx
    tr = translator(frame)
    if type(prepared) is not PreparedUpdateFolder:
        raise TrustError("A verified new-folder receipt is required.")
    text = tr("Prepared folder: {path}\n\nOpen this folder and run Install.cmd. This operation prepared "
              "verified files only. The running application, your selected library, models and previous "
              "outputs were not activated or replaced.", path=prepared.path)
    if not _review(frame, "New application folder ready", "Verified package and next step",
                   text, "Open prepared folder"):
        return
    info = checked_directory(prepared.path).lstat()
    if ((info.st_dev, info.st_ino) != prepared.directory_identity
            or sha256(read_bytes(prepared.path / "bundle-manifest.json", 8 * 1024**2)).hexdigest()
            != prepared.manifest_sha256):
        raise TrustError("The prepared application folder changed before it was opened.")
    if not wx.LaunchDefaultApplication(str(prepared.path)):
        frame.report(tr("The verified folder is ready, but Windows could not open it: {path}",
                        path=prepared.path))
