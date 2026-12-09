"""Readable localized summaries of the single passive capability registry."""
from ..provider_capabilities import manifests_for_profile

UK = {
    'Input formats: {formats}. Selected data limit: {bytes} bytes.':
        'Формати вхідних даних: {formats}. Обмеження вибраних даних: {bytes} байтів.',
    'Text limit: {bytes} bytes in UTF-8.': 'Обмеження тексту: {bytes} байтів у UTF-8.',
    'Text limit: {characters} characters.': 'Обмеження тексту: {characters} символів.',
    'Duration: {minimum} to {maximum} seconds.': 'Тривалість: від {minimum} до {maximum} секунд.',
    'These are application limits; the selected model or account may have lower limits.':
        'Це обмеження програми; вибрана модель або обліковий запис можуть мати менші обмеження.',
    'Text reasoning': 'Робота з текстом', 'Speech synthesis': 'Синтез мовлення',
    'Speech recognition': 'Розпізнавання мовлення', 'Music': 'Музика',
    'Sound effects': 'Звукові ефекти', 'Translation': 'Переклад',
    'Voice cloning': 'Клонування голосу', 'Image text extraction': 'Розпізнавання тексту зображення',
    'Model: {model}. Endpoint: {endpoint}.': 'Модель: {model}. Адреса: {endpoint}.',
    'Available task modes: {modes}. Each request still requires exact data and budget approval.':
        'Доступні режими завдань: {modes}. Кожний запит потребує погодження точних даних і бюджету.',
    'LOCAL_ONLY': 'ЛИШЕ ЛОКАЛЬНО', 'APPROVED_REMOTE': 'ДОЗВОЛЕНИЙ ЗОВНІШНІЙ',
    'HYBRID': 'ЗМІШАНИЙ',
    'Maximum returned data: {bytes} bytes.': 'Максимальний обсяг отриманих даних: {bytes} байтів.',
    'Languages and voices depend on the exact selected model and account. Opening details does not discover or test them.':
        'Мови й голоси залежать від точно вибраної моделі та облікового запису. Відкриття відомостей не виконує пошуку чи перевірки.',
    'Costs are reviewed estimates; the actual provider bill is unknown. Cancellation after sending may still incur a charge.':
        'Вартість є погодженою оцінкою; фактичний рахунок постачальника невідомий. Скасування після надсилання може залишатися платним.',
    'No automatic retry, provider substitution, streaming or background provider polling.':
        'Автоматичних повторних запитів, заміни постачальника, потокового отримання чи фонового опитування постачальника немає.',
    'Only the approved inputs are sent. Provider retention and input/output rights must be reviewed separately.':
        'Надсилаються лише погоджені вхідні дані. Зберігання даних постачальником і права на вхідні та вихідні матеріали потрібно перевірити окремо.',
    'A created voice may require provider verification. No speech is generated automatically.':
        'Створений голос може потребувати перевірки постачальника. Мовлення автоматично не генерується.',
    'Extracted text is unverified. Review it against the original image.':
        'Розпізнаний текст не перевірено. Звірте його з оригінальним зображенням.',
}
LABELS = {'llm': 'Text reasoning', 'tts': 'Speech synthesis', 'transcription': 'Speech recognition',
          'music': 'Music', 'sound_effects': 'Sound effects', 'translation': 'Translation',
          'voice_cloning': 'Voice cloning', 'ocr': 'Image text extraction'}


def capability_summary(profile, *, translate=None, detailed=False):
    t = translate or (lambda key, **values: key.format(**values))
    lines = []
    for record in manifests_for_profile(profile):
        capability, limits, parameters = record['capability'], record['limits'], record['parameters']
        lines.append(t(LABELS[capability]))
        formats = parameters.get('formats', [])
        if not formats:
            formats = next((operation['request_schema']['constraints'].get('formats', [])
                            for operation in record['operations']
                            if operation['request_schema']['constraints'].get('formats')), [])
        selected_bytes = limits.get('audio_bytes', limits.get('image_bytes'))
        if formats and selected_bytes is not None:
            lines.append(t('Input formats: {formats}. Selected data limit: {bytes} bytes.',
                           formats=', '.join(formats), bytes=selected_bytes))
        elif 'text_utf8_bytes' in limits:
            lines.append(t('Text limit: {bytes} bytes in UTF-8.', bytes=limits['text_utf8_bytes']))
        elif 'text_characters' in limits:
            lines.append(t('Text limit: {characters} characters.', characters=limits['text_characters']))
        duration = parameters.get('duration_seconds')
        if isinstance(duration, dict) and 'minimum' in duration and 'maximum' in duration:
            lines.append(t('Duration: {minimum} to {maximum} seconds.',
                           minimum=duration['minimum'], maximum=duration['maximum']))
        if detailed:
            lines.append(t('Model: {model}. Endpoint: {endpoint}.', model=record['model'], endpoint=record['endpoint']))
            lines.append(t('Available task modes: {modes}. Each request still requires exact data and budget approval.',
                           modes=', '.join(t(mode) for mode in record['authorization']['allowed_modes'])))
            lines.append(t('Maximum returned data: {bytes} bytes.', bytes=limits['response_bytes']))
            if capability == 'voice_cloning':
                lines.append(t('A created voice may require provider verification. No speech is generated automatically.'))
            if capability == 'ocr':
                lines.append(t('Extracted text is unverified. Review it against the original image.'))
    lines.append(t('These are application limits; the selected model or account may have lower limits.'))
    if detailed:
        lines.extend(t(message) for message in (
            'Languages and voices depend on the exact selected model and account. Opening details does not discover or test them.',
            'Costs are reviewed estimates; the actual provider bill is unknown. Cancellation after sending may still incur a charge.',
            'No automatic retry, provider substitution, streaming or background provider polling.',
            'Only the approved inputs are sent. Provider retention and input/output rights must be reviewed separately.'))
    return '\n'.join(lines)
