"""Explicit, accessible audio-upload review through the existing API gateway.

Only the selected immutable PCM WAV snapshots are eligible for transmission.
This module does not access credentials, perform HTTP, or retry a task.
"""
from dataclasses import dataclass
from pathlib import Path

from ..provider_audio import ProviderAudioRequest, read_audio_samples
from ..provider_preferences import TaskPolicy
from ..providers import ProviderError


@dataclass(frozen=True)
class ReviewedAudioTask:
    request: ProviderAudioRequest
    output: Path
    estimate_micros: int


def prepare_audio_task(parent, profile, capability, *, prompt, translate, parse_budget,
                       task_mode, for_plan=False):
    """Return a reviewed immutable task only after both explicit decisions."""
    import wx
    t = translate
    if capability not in ('voice_cloning', 'transcription'):
        raise ValueError('Select a supported audio upload task.')
    cloning = capability == 'voice_cloning'
    if capability not in profile.capabilities:
        raise ValueError('The selected profile does not support this audio task.')
    rights = (t('I own this voice or have the speaker\'s permission to create a voice profile. '
                'I am allowed to send the selected recordings to this provider. Continue to select recordings?')
              if cloning else
              t('I am allowed to send the selected recordings to this provider for transcription. '
                'Continue to select recordings?'))
    if wx.MessageBox(rights, t('Permission for selected recordings'),
                     wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION, parent) != wx.YES:
        return None
    chooser = wx.FileDialog(parent, t('Select permitted PCM WAV recordings'),
        wildcard=t('PCM WAV recordings (*.wav)|*.wav'),
        style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST | (wx.FD_MULTIPLE if cloning else 0))
    try:
        if chooser.ShowModal() != wx.ID_OK:
            return None
        paths = tuple(chooser.GetPaths()) if cloning else (chooser.GetPath(),)
    finally:
        chooser.Destroy()
    samples = read_audio_samples(paths)
    name = language = ''
    if cloning:
        name = prompt('Voice profile name', 'Name for this voice in the selected provider account')
        if name is None:
            return None
        name = name.strip()
    else:
        language = prompt('Recording language',
            'Optional ISO language code, such as uk or en. Leave blank for provider detection.', '')
        if language is None:
            return None
        language = language.strip()
    request = ProviderAudioRequest(capability, samples, True, name=name, language=language)
    value = prompt('Approved estimated cost',
        'Enter your reviewed maximum estimate in USD. Provider billing can differ; unknown cost requires review.',
        '0' if profile.local else '')
    if value is None:
        return None
    estimate = parse_budget(value)
    chooser = wx.FileDialog(parent, t('Choose a new result file'),
        defaultFile='voice-profile.json' if cloning else 'transcription.json',
        wildcard=t('JSON files (*.json)|*.json'), style=wx.FD_SAVE)
    try:
        if chooser.ShowModal() != wx.ID_OK:
            return None
        output = Path(chooser.GetPath())
    finally:
        chooser.Destroy()
    if output.suffix.lower() != '.json':
        raise ValueError('Save this provider result as a new JSON file.')
    inventory = '\n'.join(t('{source}: {seconds:.3f} seconds, {size} bytes. Upload name: {name}.',
        source=Path(path).name, name=item['name'], size=item['bytes'],
        seconds=item['duration_seconds']) for path, item in zip(paths, request.inventory, strict=True))
    notice = t('Provider: {name}\nEndpoint: {endpoint}\nModel: {model}\n'
        'Task: {task}\nSelected immutable audio snapshots:\n{inventory}\n'
        'Voice name: {voice}\nRecording language: {language}\n'
        'Estimated cost approved: USD {value}.\nOutput: {output}\n'
        'Only these audio bytes will be sent, using generic sample names. '
        'The provider may retain the recordings according to its terms. '
        'One request only; no automatic retry or fallback. '
        'A created voice may require the provider\'s verification before use. Send this exact task now?',
        name=profile.name, endpoint=profile.endpoint, model=profile.model,
        task=t('Voice cloning' if cloning else 'Speech recognition'), inventory=inventory,
        voice=name or t('not applicable'),
        language=t('not applicable') if cloning else language or t('provider detection'),
        value=value, output=output)
    notice = t('Task network mode: {mode}. Only this exact account is allowed. '
               'Project defaults do not approve requests.\n', mode=task_mode) + notice
    if for_plan:
        from .provider_request_input import plan_step_notice
        notice = plan_step_notice(notice, t)
    if wx.MessageBox(notice, t('Approve task data and estimated cost'),
                     wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION, parent) != wx.YES:
        return None
    return ReviewedAudioTask(request, output, estimate)


def audio_completion_notice(result, translate):
    """Show actual returned status without activating or retrying the voice."""
    t = translate
    message = t('Provider output saved: {output}. Recorded cost is an estimate; '
        'actual billing was not supplied by the provider.', output=result['output'])
    decoded = result['audio_result']
    if 'voice_id' in decoded:
        status = t('Provider verification required before use.' if decoded['requires_verification']
                   else 'The provider reported that verification is not required.')
        return message + '\n' + t('Voice ID: {voice}. {status} No speech request was made.',
            voice=decoded['voice_id'], status=status)
    text = decoded['text']
    if not text.strip():
        return message + '\n' + t('The provider completed the request without recognizing speech.')
    return message + '\n' + t('Transcript preview (up to 4000 characters):\n{transcript}',
                              transcript=text[:4000])


def audio_failure_notice(error, translate):
    """Localize the first async report without losing a paid result's location."""
    from .api_connections import ProviderOutputSaveError, ProviderHistorySaveError, provider_history_notice
    from .api_connection_labels import UK
    t = translate
    if isinstance(error, ProviderHistorySaveError):
        return provider_history_notice(error, t)
    if isinstance(error, ProviderOutputSaveError):
        state = t('Recover the complete result from {path}.' if error.durable else
                  'A partial result may remain at {path}.', path=error.recovery_path)
        return t('The provider completed but its output could not be saved. '
                 '{recovery} Operation {operation}; do not repeat the paid request.',
                 recovery=state, operation=error.operation)
    if isinstance(error, FileExistsError):
        return t('Choose a new output file in a local folder.')
    if isinstance(error, OSError):
        return t('The audio task encountered a local file error. No automatic retry was made. '
                 'Check the destination and the saved operation before running another request.')
    message = str(error)
    if message in UK:
        return t(message)
    return t('The audio provider task failed. No automatic retry was made. '
             'Review the connection and the saved operation before running another request.')


def run_audio_provider_task(frame, parent, controller, profile, capability, *, prompt,
                            translate, parse_budget, task_policy=None, source_library=None):
    import wx

    def require_current():
        if (source_library is None or getattr(frame, '_closing', False)
                or frame.library is not source_library
                or Path(frame.library.root).absolute() != controller.root.absolute()):
            raise ProviderError('The selected library changed. Reopen connections before reviewing a task.')
        if type(task_policy) is not TaskPolicy:
            raise ProviderError('Review the provider task policy before running it.')
        task_policy.check(controller.preferences, profile)

    # File/rights dialogs pump native events. Revalidate their exact source
    # before review, after approval, and again in the queued worker.
    require_current()
    task = prepare_audio_task(parent, profile, capability, prompt=prompt,
                              translate=translate, parse_budget=parse_budget,
                              task_mode=task_policy.mode)
    if task is None:
        return
    require_current()
    parent.EndModal(wx.ID_OK)

    def perform():
        try:
            require_current()
            return controller.run(profile, task.request, task.output, approved=True,
                estimate_micros=task.estimate_micros, cancelled=frame.cancel_event.is_set,
                task_policy=task_policy)
        except (ValueError, OSError) as error:
            # DesktopFrame reports the worker exception before any failed callback.
            # Translate here so that its first visible/NVDA report is localized.
            raise ProviderError(audio_failure_notice(error, translate)) from None

    frame.run_job(translate('Running approved provider task'),
        perform,
        done=lambda result: frame.report(audio_completion_notice(result, translate)))
