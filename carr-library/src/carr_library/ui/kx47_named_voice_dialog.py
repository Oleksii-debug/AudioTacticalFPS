"""Register a personal OpenVoice embedding using the existing engine settings."""
from pathlib import Path
from uuid import uuid4

from ..audio.kx47_named_voice import NamedOpenVoiceEngine, prepare_named_voice
from ..audio.kx47_omnivoice import OmniVoiceEngine
from ..audio.paths import filename_component
from ..operations import ResourceRequest
from ..progress import report_progress
from ..runtime_settings import EngineProfileStore
from .research_actions import NativeDialogs


def show_named_voice(studio, toolkit, embedding=None, *, recordings=None):
    wx, window, dialogs = studio.wx, studio.dialog, NativeDialogs()

    def scan():
        registry = studio.controller._registry()
        voices = tuple(row for row in registry.voices(cancelled=studio.cancelled.is_set)
                       if row.available and row.languages
                       and not isinstance(registry.engines[row.engine], (NamedOpenVoiceEngine, OmniVoiceEngine)))
        return registry, voices

    def choose(result):
        if studio.close_pending:
            return
        registry, available = result
        if not available:
            raise ValueError('Choose or register a local carrier voice before preparing an OpenVoice voice.')
        pairs = [(language, row) for row in available for language in row.languages]
        choices = wx.MultiChoiceDialog(window, 'Select one installed carrier for each language you want to use.',
            'Voice carriers by language', choices=[f'{language} — {row.name}' for language, row in pairs])
        try:
            if choices.ShowModal() != wx.ID_OK:
                return
            selected = [pairs[index] for index in choices.GetSelections()]
        finally:
            choices.Destroy()
        carriers = {language.casefold().replace('_', '-'): row.id for language, row in selected}
        if not carriers or len(carriers) != len(selected):
            raise ValueError('Select exactly one carrier voice for each language you want to register.')
        picker = wx.DirDialog(window, 'Choose a folder separate from the library to hold the new profile',
                              style=wx.DD_DIR_MUST_EXIST)
        try:
            if picker.ShowModal() != wx.ID_OK:
                return
            parent = Path(picker.GetPath())
        finally:
            picker.Destroy()
        fields = dialogs.fields(window, 'Name the local OpenVoice voice', (
            ('name', 'Voice name in the voice list', 'Local OpenVoice voice', False),
            ('folder', 'New folder for this voice revision', 'openvoice-profile', False),
        ))
        if fields is None:
            return
        destination = parent / filename_component(fields['folder'])
        store = EngineProfileStore(studio.controller.private_root)
        if destination.is_relative_to(store.library_root) or store.library_root.is_relative_to(destination):
            raise ValueError('Keep the private voice profile in a folder separate from the library.')
        source = 'these recordings to clone the speaker’s voice' if recordings is not None else 'this voice embedding'
        check = wx.MessageDialog(window, f'Confirm that you may use {source} for local synthesis.',
                                 'Local voice permission', wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION)
        try:
            if check.ShowModal() != wx.ID_YES:
                return
        finally:
            check.Destroy()

        def work():
            stopped = studio.cancelled.is_set
            broker = studio.controller._resource_broker(cancelled=stopped)
            budget = (ResourceRequest(cpu_slots=1, memory_bytes=broker.limits.memory_bytes,
                                      disk_path=destination.parent, disk_bytes=384 * 1024**2)
                      if recordings is not None else ResourceRequest(cpu_slots=1))
            with broker.reserve(budget, operation_id='register-kx47:' + uuid4().hex,
                                cancelled=stopped) as lease:
                manifest, manifest_sha = prepare_named_voice(embedding, toolkit, destination, name=fields['name'],
                    carriers=carriers, registry=registry, authorized=True, recordings=recordings,
                    cancelled=lease.cancelled, progress=lambda phase: report_progress(phase=phase),
                    return_manifest_sha=True)
                return store.register(manifest, expected_sha256=manifest_sha, cancelled=lease.cancelled)

        def finished(profile):
            studio._message('OpenVoice voice registered. Reload the local voice list to choose '
                            + profile.name + ' for ' + ', '.join(sorted(carriers))
                            + '. Manifest saved at ' + profile.manifest_path, focus=True)

        studio._run('Registering the local OpenVoice profile', work, finished)

    studio._run('Finding installed carrier voices', scan, choose)
