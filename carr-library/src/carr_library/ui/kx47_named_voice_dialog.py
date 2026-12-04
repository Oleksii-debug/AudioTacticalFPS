"""Register a personal OpenVoice embedding using the existing engine settings."""
from pathlib import Path
from uuid import uuid4

from ..audio.kx47_named_voice import is_base_carrier, prepare_named_voice
from ..audio.paths import filename_component
from ..operations import ResourceRequest
from ..progress import report_progress
from ..runtime_settings import EngineProfileStore
from .research_actions import NativeDialogs, localize_dialog_buttons


def _selected_carriers(pairs, indices):
    """Resolve only explicit, valid indices from the displayed native choice list."""
    indices = tuple(indices)
    if any(type(index) is not int or not 0 <= index < len(pairs) for index in indices):
        raise ValueError('Choose only displayed carrier voices.')
    selected = [pairs[index] for index in indices]
    carriers = {language.casefold().replace('_', '-'): row.id for language, row in selected}
    if not carriers or len(carriers) != len(selected):
        raise ValueError('Select exactly one carrier voice for each language you want to register.')
    return carriers


def show_named_voice(studio, toolkit, embedding=None, *, recordings=None):
    from .audio_studio import _studio_text

    wx, window, dialogs = studio.wx, studio.dialog, NativeDialogs()
    controller = studio.controller

    def owner_lost():
        return (studio.close_pending or studio.cancelled.is_set()
                or getattr(studio, 'closed', False)
                or studio.dialog is not window or studio.controller is not controller)

    if owner_lost() or getattr(studio, 'busy', False):
        return

    def scan():
        # _run creates a fresh job token before dispatching this scan. Carry it
        # through discovery so a nested modal cannot resume a superseded job.
        token = getattr(studio, '_job_token', None)
        if owner_lost():
            return None, (), token
        registry = controller._registry()
        voices = tuple(row for row in registry.voices(cancelled=studio.cancelled.is_set)
                       if row.available and row.languages
                       and is_base_carrier(registry.engines[row.engine]))
        return registry, voices, token

    def choose(result):
        registry, available, scan_token = result

        def abandoned():
            return (owner_lost() or getattr(studio, 'busy', False)
                    or getattr(studio, '_job_token', None) is not scan_token)

        if abandoned():
            return
        if not available:
            raise ValueError('Choose or register a local carrier voice before preparing an OpenVoice voice.')
        pairs = [(language, row) for row in available for language in row.languages]
        choices = wx.MultiChoiceDialog(window, _studio_text(studio, 'Select one installed carrier for each language you want to use.'),
            _studio_text(studio, 'Voice carriers by language'), choices=[f'{language} — {row.name}' for language, row in pairs])
        try:
            localize_dialog_buttons(choices, window, wx)
            if choices.ShowModal() != wx.ID_OK or abandoned():
                return
            indices = tuple(choices.GetSelections())
        finally:
            choices.Destroy()
        if abandoned():
            return
        carriers = _selected_carriers(pairs, indices)
        picker = wx.DirDialog(window, _studio_text(studio, 'Choose a folder separate from the library to hold the new profile'),
                              style=wx.DD_DIR_MUST_EXIST)
        try:
            if picker.ShowModal() != wx.ID_OK or abandoned():
                return
            parent = Path(picker.GetPath())
        finally:
            picker.Destroy()
        if abandoned():
            return
        fields = dialogs.fields(window, _studio_text(studio, 'Name the local OpenVoice voice'), (
            ('name', _studio_text(studio, 'Voice name in the voice list'), 'Local OpenVoice voice', False),
            ('folder', _studio_text(studio, 'New folder for this voice revision'), 'openvoice-profile', False),
        ))
        if fields is None or abandoned():
            return
        destination = parent / filename_component(fields['folder'])
        store = EngineProfileStore(controller.private_root)
        if destination.is_relative_to(store.library_root) or store.library_root.is_relative_to(destination):
            raise ValueError('Keep the private voice profile in a folder separate from the library.')
        permission = ('Confirm that you may use these recordings to clone the speaker’s voice for local synthesis.'
                      if recordings is not None else 'Confirm that you may use this voice embedding for local synthesis.')
        check = wx.MessageDialog(window, _studio_text(studio, permission),
                                 _studio_text(studio, 'Local voice permission'), wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION)
        try:
            if check.ShowModal() != wx.ID_YES or abandoned():
                return
        finally:
            check.Destroy()
        if abandoned():
            return

        def work():
            stopped = studio.cancelled.is_set
            broker = controller._resource_broker(cancelled=stopped)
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
            studio._message(_studio_text(studio,
                'OpenVoice voice registered. Reload the local voice list to choose {name} for {languages}. Manifest saved at {path}',
                name=profile.name, languages=', '.join(sorted(carriers)), path=profile.manifest_path), focus=True)

        studio._run('Registering the local OpenVoice profile', work, finished)

    studio._run('Finding installed carrier voices', scan, choose)
