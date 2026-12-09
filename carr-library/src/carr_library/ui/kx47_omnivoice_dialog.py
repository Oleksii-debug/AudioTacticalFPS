"""Enroll one authorized reference in the existing local voice registry."""
from pathlib import Path
from uuid import uuid4

from ..audio.kx47_omnivoice import prepare_profile
from ..audio.paths import filename_component
from ..operations import ResourceRequest
from ..runtime_settings import EngineProfileStore
from .research_actions import NativeDialogs


def show_omnivoice(studio, toolkit, recording):
    from .audio_studio import _studio_text

    wx, window = studio.wx, studio.dialog
    controller = studio.controller
    job_token = getattr(studio, '_job_token', None)

    def abandoned():
        return (studio.cancelled.is_set() or getattr(studio, 'close_pending', False)
                or getattr(studio, 'closed', False) or getattr(studio, 'busy', False)
                or studio.dialog is not window or studio.controller is not controller
                or getattr(studio, '_job_token', None) is not job_token)

    if abandoned():
        return
    fields = NativeDialogs().fields(window, _studio_text(studio, 'Register a local OmniVoice GGUF voice'), (
        ('name', _studio_text(studio, 'Voice name in the voice list'), 'Local OmniVoice voice', False),
        ('folder', _studio_text(studio, 'New folder for this voice revision'), 'omnivoice-profile', False),
        ('transcript', _studio_text(studio, 'Exact transcript in the reference language'), '', True),
        ('languages', _studio_text(studio, 'Target language codes, separated by commas'), 'uk, en', False),
        ('device', _studio_text(studio, 'Local device, CPU or explicit Vulkan device'), 'CPU', False),
    ))
    if fields is None or abandoned():
        return
    picker = wx.DirDialog(window, _studio_text(studio, 'Choose a private parent folder separate from the library'),
                          style=wx.DD_DIR_MUST_EXIST)
    try:
        if picker.ShowModal() != wx.ID_OK or abandoned():
            return
        destination = Path(picker.GetPath()) / filename_component(fields['folder'])
    finally:
        picker.Destroy()
    if abandoned():
        return
    store = EngineProfileStore(controller.private_root)
    if destination.is_relative_to(store.library_root) or store.library_root.is_relative_to(destination):
        raise ValueError('Keep the private voice profile in a folder separate from the library.')
    check = wx.MessageDialog(window,
        _studio_text(studio, 'Confirm permission for this speaker reference and personal noncommercial use of the local GGUF weights.'),
        _studio_text(studio, 'Local voice permission'), wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION)
    try:
        if check.ShowModal() != wx.ID_YES or abandoned():
            return
    finally:
        check.Destroy()
    if abandoned():
        return
    languages = tuple(value.strip() for value in fields['languages'].split(','))

    def work():
        stopped = studio.cancelled.is_set
        broker = controller._resource_broker(cancelled=stopped)
        budget = ResourceRequest(cpu_slots=1, disk_path=destination.parent, disk_bytes=4 * 1024**2)
        with broker.reserve(budget, operation_id='register-omnivoice:' + uuid4().hex,
                            cancelled=stopped) as lease:
            manifest, manifest_sha = prepare_profile(recording, fields['transcript'], toolkit, destination,
                name=fields['name'], languages=languages, device=fields['device'].strip(),
                authorized=True, cancelled=lease.cancelled, return_manifest_sha=True)
            return store.register(manifest, expected_sha256=manifest_sha, cancelled=lease.cancelled)

    def finished(profile):
        studio._message(_studio_text(studio,
            'OmniVoice voice registered. Reload the local voice list and select {name} for the role. Manifest saved at {path}',
            name=profile.name, path=profile.manifest_path), focus=True)

    studio._run('Checking and registering the local OmniVoice GGUF profile', work, finished)
