"""Enroll one authorized reference in the existing local voice registry."""
from pathlib import Path
from uuid import uuid4

from ..audio.kx47_omnivoice import prepare_profile
from ..audio.paths import filename_component
from ..operations import ResourceRequest
from ..runtime_settings import EngineProfileStore
from .research_actions import NativeDialogs


def show_omnivoice(studio, toolkit, recording):
    wx, window = studio.wx, studio.dialog
    fields = NativeDialogs().fields(window, 'Register a local OmniVoice GGUF voice', (
        ('name', 'Voice name in the voice list', 'Local OmniVoice voice', False),
        ('folder', 'New folder for this voice revision', 'omnivoice-profile', False),
        ('transcript', 'Exact transcript in the reference language', '', True),
        ('languages', 'Target language codes, separated by commas; CPU-AVX2 uses uk', 'uk, en', False),
        ('device', 'Local runtime: CPU, explicit Vulkan device, or separate CPU-AVX2 toolkit', 'CPU', False),
    ))
    if fields is None:
        return
    picker = wx.DirDialog(window, 'Choose a private parent folder separate from the library',
                          style=wx.DD_DIR_MUST_EXIST)
    try:
        if picker.ShowModal() != wx.ID_OK:
            return
        destination = Path(picker.GetPath()) / filename_component(fields['folder'])
    finally:
        picker.Destroy()
    store = EngineProfileStore(studio.controller.private_root)
    if destination.is_relative_to(store.library_root) or store.library_root.is_relative_to(destination):
        raise ValueError('Keep the private voice profile in a folder separate from the library.')
    check = wx.MessageDialog(window,
        'Confirm permission for this speaker reference and personal noncommercial use of the local GGUF weights.',
        'Local voice permission', wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION)
    try:
        if check.ShowModal() != wx.ID_YES:
            return
    finally:
        check.Destroy()
    languages = tuple(value.strip() for value in fields['languages'].split(','))

    def work():
        stopped = studio.cancelled.is_set
        broker = studio.controller._resource_broker(cancelled=stopped)
        budget = ResourceRequest(cpu_slots=1, disk_path=destination.parent, disk_bytes=4 * 1024**2)
        with broker.reserve(budget, operation_id='register-omnivoice:' + uuid4().hex,
                            cancelled=stopped) as lease:
            manifest, manifest_sha = prepare_profile(recording, fields['transcript'], toolkit, destination,
                name=fields['name'], languages=languages, device=fields['device'].strip(),
                authorized=True, cancelled=lease.cancelled, return_manifest_sha=True)
            return store.register(manifest, expected_sha256=manifest_sha, cancelled=lease.cancelled)

    def finished(profile):
        studio._message('OmniVoice voice registered. Reload the local voice list and select '
                        + profile.name + ' for the role. Manifest saved at ' + profile.manifest_path, focus=True)

    studio._run('Checking and registering the local OmniVoice GGUF profile', work, finished)
