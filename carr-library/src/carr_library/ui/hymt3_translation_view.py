"""Readable EN/UK presentation for the explicitly registered local Hy3 model."""
from .studio_dialog_language import dialog_translator


UK = {
    'Local machine translation': 'Локальний машинний переклад',
    'Profile: {name}': 'Профіль: {name}',
    'Model: {model}': 'Модель: {model}',
    'Direction: {source} → {target}': 'Напрямок: {source} → {target}',
    'Selected text: {count} characters': 'Вибраний текст: {count} символів',
    'Documents: {documents}; text parts: {chunks}':
        'Документів: {documents}; частин тексту: {chunks}',
    'Model requests: {count}': 'Запитів до моделі: {count}',
    'English': 'Англійська',
    'Ukrainian': 'Українська',
    'No translation has started. Choose Translate to review and confirm this text.':
        'Переклад ще не розпочато. Натисніть «Перекласти», щоб переглянути й підтвердити цей текст.',
    'The model runs on this computer. The original text is kept.':
        'Модель працює на цьому комп’ютері. Оригінальний текст зберігається.',
    'The result is a machine draft. Check meaning, numbers and names before using it.':
        'Результат — машинна чернетка. Перед використанням перевірте зміст, числа й імена.',
    'Machine draft — {title}': 'Машинна чернетка — {title}',
    'Status: {status}': 'Стан: {status}',
    'Ready for review': 'Готово до перевірки',
    'Paused': 'Призупинено',
    'Needs attention': 'Потрібна увага',
    'Translating': 'Триває переклад',
    'Ready to start': 'Готово до запуску',
    'Saved text parts: {completed} / {total}':
        'Збережено частин тексту: {completed} / {total}',
    'Use Review/edit to check and correct a separate reading copy.':
        'Виберіть «Переглянути й редагувати копію», щоб перевірити й виправити окрему копію для читання.',
    'Saved parts are kept. Resume continues only when the previous request is accounted for.':
        'Збережені частини залишаються. Продовження можливе, коли стан попереднього запиту визначено.',
    'A request with an uncertain result is never repeated automatically.':
        'Запит із невизначеним результатом ніколи не повторюється автоматично.',
    'Saved inputs are read only. Resume keeps the reviewed model and language pair.':
        'Збережені вхідні дані доступні лише для читання. Продовження використовує погоджену модель і мовну пару.',
    'Start this local translation?': 'Розпочати цей локальний переклад?',
    'Start local machine translation': 'Запустити локальний машинний переклад',
    'Load English/Ukrainian directions for this local profile? The model does not start and no selected text is sent.':
        'Завантажити напрямки англійська/українська для цього локального профілю? Модель не запускається, вибраний текст не надсилається.',
    'Load local translation directions': 'Завантажити напрямки локального перекладу',
    'English/Ukrainian directions are ready for this profile. The model has not started; translation quality still needs human review.':
        'Напрямки англійська/українська готові для цього профілю. Модель ще не запускалася; якість перекладу потребує перевірки людиною.',
}


def translator(parent):
    return dialog_translator(parent, UK)


def language(code, translate):
    return translate({'en': 'English', 'uk': 'Ukrainian'}.get(code, code))


def direction(source, target, translate):
    return translate('Direction: {source} → {target}',
        source=language(source, translate), target=language(target, translate))


def preview(result, translate):
    return '\n'.join((
        translate('Local machine translation'),
        translate('Profile: {name}', name=result['provider_name']),
        translate('Model: {model}', model=result['model']),
        direction(result['source'], result['target'], translate),
        translate('Selected text: {count} characters', count=result['characters']),
        translate('Documents: {documents}; text parts: {chunks}',
                  documents=result['documents'], chunks=result['chunks']),
        translate('Model requests: {count}', count=result['calls']),
        '',
        translate('No translation has started. Choose Translate to review and confirm this text.'),
        translate('The model runs on this computer. The original text is kept.'),
        translate('The result is a machine draft. Check meaning, numbers and names before using it.'),
    ))


def summary(result, translate, *, restored=False):
    status = {'complete': 'Ready for review', 'paused': 'Paused',
              'attention': 'Needs attention', 'running': 'Translating',
              'queued': 'Ready to start'}.get(result['status'], result['status'])
    rows = [
        translate('Machine draft — {title}', title=result['title']),
        translate('Status: {status}', status=translate(status)),
        translate('Saved text parts: {completed} / {total}',
                  completed=result['completed'], total=result['total']),
        direction(result['source'], result['target'], translate),
        '',
        translate('The model runs on this computer. The original text is kept.'),
        translate('The result is a machine draft. Check meaning, numbers and names before using it.'),
        translate('Use Review/edit to check and correct a separate reading copy.')
        if result['status'] == 'complete' else
        translate('Saved parts are kept. Resume continues only when the previous request is accounted for.'),
    ]
    if result['status'] == 'attention':
        rows.append(translate('A request with an uncertain result is never repeated automatically.'))
    if restored:
        rows.append(translate('Saved inputs are read only. Resume keeps the reviewed model and language pair.'))
    return '\n'.join(rows)


def approval(profile, value, source, target, translate):
    return '\n'.join((
        translate('Start this local translation?'),
        '',
        translate('Profile: {name}', name=profile.name),
        translate('Model: {model}', model=profile.model),
        direction(source, target, translate),
        translate('Selected text: {count} characters', count=len(value)),
        '',
        translate('The model runs on this computer. The original text is kept.'),
        translate('The result is a machine draft. Check meaning, numbers and names before using it.'),
        translate('A request with an uncertain result is never repeated automatically.'),
    ))
