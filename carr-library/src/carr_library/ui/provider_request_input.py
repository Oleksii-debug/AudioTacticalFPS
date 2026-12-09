"""Construct an immutable request using the currently live dialog as its parent."""
from hashlib import sha256
from ..providers import ProviderRequest, translation_request
from .studio_dialog_language import dialog_translator
from .api_connection_labels import UK

TEST_TEXT = 'Connection test. Please return a short confirmation.'
TEST_MUSIC = 'A quiet, short instrumental tone.'


def prepare_provider_request(parent, profile, capability, *, testing=False):
    """Snapshot exactly the data which the subsequent consent reviews."""
    t = getattr(parent, 'translate', None) or dialog_translator(parent, UK)
    if capability in ('transcription', 'voice_cloning'):
        from .api_connections import parse_budget
        from .provider_audio_tasks import prepare_audio_task
        return prepare_audio_task(parent, profile, capability, prompt=parent.prompt,
                                  translate=t, parse_budget=parse_budget)
    prefix = (t('Connection test: this is a real provider operation and may incur a charge. '
                'It is not a free credential-only check.') + '\n') if testing else ''
    if capability == 'ocr':
        from ..provider_media import OcrRequest
        files = parent.input_files('Choose the exact image for text extraction',
            'PNG and JPEG images (*.png;*.jpg;*.jpeg)|*.png;*.jpg;*.jpeg')
        if files is None:
            return None
        request = OcrRequest.from_path(files[0])
        details = t('Image upload: {path}\nType: {format}; bytes: {size}\nSHA-256: {digest}\n'
                    'The result is unverified extracted text. Review it against the original image.',
                    path=files[0], format=request.media_type, size=request.size_bytes, digest=request.image_sha256)
        return request, prefix + details, 'extracted-text.txt'
    text = (TEST_MUSIC if capability in ('music', 'sound_effects') else TEST_TEXT) if testing else parent.prompt(
        'Task data', 'Only this exact text will be sent to the selected service.', multiline=True)
    if text is None:
        return None
    details = t('Text length: {characters} characters. SHA-256: {digest}',
                characters=len(text), digest=sha256(text.encode('utf-8')).hexdigest())
    if testing:
        details += '\n' + t('Exact synthetic test text: {text}', text=text)
    if capability == 'translation':
        request = translation_request(profile, text, 'en', 'uk')
        details += '\n' + t('Translate this English test text to Ukrainian.')
        return request, prefix + details, 'translation-test.txt'
    voice = parent.prompt('Voice', 'Provider voice ID') if capability == 'tts' else None
    if capability == 'tts' and voice is None:
        return None
    duration = None
    if capability in ('music', 'sound_effects'):
        value = parent.prompt('Duration', 'Duration in seconds for this request', '10')
        if value is None:
            return None
        duration = int(value)
    request = ProviderRequest(capability, text, voice, duration)
    if voice is not None:
        details += '\n' + t('Provider voice ID: {voice}', voice=voice)
    if duration is not None:
        details += '\n' + t('Duration: {seconds} seconds', seconds=duration)
    return request, prefix + details, 'result.txt' if capability == 'llm' else 'result.mp3'
