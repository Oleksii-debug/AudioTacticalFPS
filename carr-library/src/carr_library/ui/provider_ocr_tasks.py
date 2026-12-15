"""Explicit selected-image review through the existing task policy and gateway.

No credentials, network transport, alternate profile store or citation authority
is created here. The selected file is captured once as an immutable snapshot.
"""
from dataclasses import dataclass
from pathlib import Path

from ..provider_ocr import OcrRequest
from ..provider_preferences import TaskPolicy
from ..providers import ProviderError


@dataclass(frozen=True)
class ReviewedImageTask:
    request: OcrRequest
    output: Path
    estimate_micros: int


def prepare_ocr_task(parent, profile, capability, *, prompt, translate, parse_budget,
                     task_mode, for_plan=False):
    import wx
    t = translate
    if capability != 'ocr' or profile.capabilities != ('ocr',):
        raise ProviderError('Select a dedicated image-text profile for the compatible provider.')
    if wx.MessageBox(t('I am allowed to process this image and send its complete bytes, '
            'including embedded metadata, to the selected provider. Continue to select one image?'),
            t('Permission for selected image'),
            wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION, parent) != wx.YES:
        return None
    chooser = wx.FileDialog(parent, t('Select one permitted PNG or JPEG image'),
        wildcard=t('PNG and JPEG images (*.png;*.jpg;*.jpeg)|*.png;*.jpg;*.jpeg'),
        style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST)
    try:
        if chooser.ShowModal() != wx.ID_OK:
            return None
        source = Path(chooser.GetPath())
    finally:
        chooser.Destroy()
    detail = prompt('Image detail',
        'Use auto, low, high or original. The selected model may not support every value.', 'auto')
    if detail is None:
        return None
    request = OcrRequest.from_path(source, detail=detail.strip())
    value = prompt('Approved estimated cost',
        'Enter your reviewed maximum estimate in USD. Provider billing can differ; unknown cost requires review.',
        '0' if profile.local else '')
    if value is None:
        return None
    estimate = parse_budget(value)
    chooser = wx.FileDialog(parent, t('Choose a new result file'), defaultFile='image-text.txt',
        wildcard=t('Text files (*.txt)|*.txt'), style=wx.FD_SAVE)
    try:
        if chooser.ShowModal() != wx.ID_OK:
            return None
        output = Path(chooser.GetPath())
    finally:
        chooser.Destroy()
    if output.suffix.lower() != '.txt':
        raise ProviderError('Save the image text as a new UTF-8 TXT file.')
    notice = t('Provider: {name}\nEndpoint: {endpoint}\nModel: {model}\n'
        'Task: image text extraction\nTask network mode: {mode}\n'
        'Selected image: {source}\nFormat: {format}\nSize: {size} bytes\n'
        'Image SHA256: {sha256}\nImage detail: {detail}\n'
        'Estimated cost approved: USD {value}.\nOutput: {output}\n'
        'Only this immutable image snapshot, including embedded metadata, will be sent. '
        'The local pathname is not a request field. The provider may retain the image '
        'according to its terms. One request only; no automatic retry or fallback. '
        'Recognized text is an unverified derivative and must be checked against the image. '
        'Send this exact task now?', name=profile.name, endpoint=profile.endpoint,
        model=profile.model, mode=task_mode, source=source.name, format=request.media_type,
        size=request.size_bytes, sha256=request.image_sha256, detail=request.detail,
        value=value, output=output)
    if for_plan:
        from .provider_request_input import plan_step_notice
        notice = plan_step_notice(notice, t)
    if wx.MessageBox(notice, t('Approve task data and estimated cost'),
            wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION, parent) != wx.YES:
        return None
    return ReviewedImageTask(request, output, estimate)


def ocr_completion_notice(result, translate):
    t = translate
    message = t('Provider output saved: {output}. Recorded cost is an estimate; '
        'actual billing was not supplied by the provider.', output=result['output'])
    text = result['ocr_result']['text']
    if not text:
        return message + '\n' + t('The provider completed the request without recognizing visible text.')
    return message + '\n' + t('Unverified image text preview (up to 4000 characters):\n{text}',
                               text=text[:4000])


def ocr_failure_notice(error, translate):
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
    message = str(error)
    if message in UK:
        return t(message)
    return t('The image-text task failed. No automatic retry was made. '
             'Check the destination, selected profile and saved operation before running another request.')


def run_ocr_provider_task(frame, parent, controller, profile, capability, *, prompt,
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

    require_current()
    task = prepare_ocr_task(parent, profile, capability, prompt=prompt,
        translate=translate, parse_budget=parse_budget, task_mode=task_policy.mode)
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
            raise ProviderError(ocr_failure_notice(error, translate)) from None

    frame.run_job(translate('Running approved provider task'), perform,
        done=lambda result: frame.report(ocr_completion_notice(result, translate)))
