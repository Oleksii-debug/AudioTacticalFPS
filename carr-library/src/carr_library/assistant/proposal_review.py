"""Read-only presentation of a model draft beside the exact original goal."""
import json


def _escape_invisible_json(value):
    return ''.join(char if char == '\n' or char.isprintable()
                   else json.dumps(char, ensure_ascii=True)[1:-1]
                   for char in value)


def format_model_proposal_review(goal, draft, *, language='en', reviewed=False, audio_selection=None):
    """Return editable JSON and review text without changing or approving a plan.

    A literal narration not found verbatim in the goal warrants a comparison,
    not automatic rejection: a user may have requested newly generated text.
    Exact substring presence also does not prove that the correct passage was
    selected. Never normalize, repair, translate or transliterate model output.
    For the final preview, pass the current validated plan including its scope
    and reviewed=True. This formats the review; it grants no authority.
    Explicit request-time selections label a derived draft; they are displayed
    as provenance only and are never applied again to the current JSON.
    """
    encoded = _escape_invisible_json(json.dumps(draft, ensure_ascii=False, indent=2, allow_nan=False))
    # Retain exact decoded values while keeping invisible controls out of the review.
    escaped_goal = any(char != '\n' and not char.isprintable() for char in goal)
    goal_display = (_escape_invisible_json(json.dumps(goal, ensure_ascii=False))
                    if escaped_goal else goal)
    unmatched = []
    for number, step in enumerate(draft['steps'], 1):
        if step['tool'] not in ('audio.plan', 'audio.produce'):
            continue
        args = step.get('arguments', {})
        if ('script' in args or args.get('input_kind', 'narration') != 'narration'
                or not isinstance(args.get('text'), str)):
            continue
        if args['text'] not in goal:
            unmatched.append(str(number))
    selected = {}
    if audio_selection is not None:
        from .llm import AudioDraftSelection
        if not isinstance(audio_selection, AudioDraftSelection):
            raise TypeError('Use the typed audio settings captured for this proposal.')
        selected = audio_selection.to_dict()
    if selected:
        settings = _escape_invisible_json(json.dumps(selected, ensure_ascii=False, indent=2, allow_nan=False))
        narration_status = None
        if 'narration_text' in selected:
            audio_arguments = [step.get('arguments', {}) for step in draft['steps']
                               if step['tool'] in ('audio.plan', 'audio.produce')]
            narration_status = ('absent' if not audio_arguments else
                                'changed' if any(
                                    'script' in args or args.get('input_kind', 'narration') != 'narration'
                                    or type(args.get('text')) is not str
                                    or args['text'] != selected['narration_text']
                                    for args in audio_arguments) else 'same')
        if language == 'uk':
            review = [('ЛИШЕ ЛОКАЛЬНО — без віддалених сервісів або оплати. Нічого не виконано.' if reviewed else
                       'Пропозицію моделі отримано; редаговану чернетку сформовано з вашими явно вибраними параметрами аудіо. Нічого не виконано.'),
                      'Порівняйте початкову мету, вибрані параметри та поточну чернетку. Структурна перевірка не підтверджує точність тексту.']
            if narration_status is not None:
                review.append('Під час цього запиту ви надали точний текст для режиму озвучки. '
                              'Текст у параметрах нижче зберігає цей початковий вибір.' if reviewed else
                              'Наданий вами точний текст застосовано до чернетки в режимі озвучки.')
                if narration_status == 'absent':
                    review.append('Поточний план більше не містить кроку озвучки з цього запиту. '
                                  'Початковий текст показано лише для порівняння; перегляньте поточний JSON перед дозволом запуску.')
                elif narration_status == 'changed':
                    review.append('Поточний текст або режим введення відрізняється від точного тексту й режиму озвучки, '
                                  'вибраних під час цього запиту. Це можуть бути ваші свідомі правки; '
                                  'перегляньте поточний JSON перед дозволом запуску. Початковий вибір не застосовано повторно.')
            elif unmatched:
                review.append('Попередження про точність тексту: дослівна озвучка в кроках '
                              + ', '.join(unmatched) + ' відсутня в початковій меті в незмінному вигляді. '
                                'Якщо потрібна дослівна озвучка, виправте чернетку перед переглядом.')
            review.extend((('Початкова мета (точний рядок JSON):\n' if escaped_goal else 'Початкова мета (без змін):\n') + goal_display,
                           'Параметри аудіо, які ви вибрали під час цього запиту:\n' + settings,
                           ('Поточний перевірений план і дозволи:\n' if reviewed else
                            'Редагована чернетка з пропозиції моделі та вашого вибору:\n') + encoded,
                           ('План міг бути відредагований. Показані параметри описують початкове формування чернетки; '
                            'цей перегляд не застосовує їх повторно. Виберіть Run лише для явного дозволу поточного плану.'
                            if reviewed else
                            'Вибрані вами параметри аудіо застосовано до цієї чернетки. Перегляньте або відредагуйте її та '
                            'окремо виберіть попередній перегляд плану. Запуск недоступний до успішного перегляду.')))
        else:
            review = [('LOCAL ONLY — no remote services or charges. Nothing has run.' if reviewed else
                       'The model proposal was received; the editable draft includes your explicitly selected audio settings. Nothing has run.'),
                      'Compare the original goal, selected settings and current draft. Structural validation does not establish text fidelity.']
            if narration_status is not None:
                review.append('You supplied exact text for narration mode during this request. '
                              'The text in the settings below records that initial choice.' if reviewed else
                              'Your exact narration text has been applied to the draft in narration mode.')
                if narration_status == 'absent':
                    review.append('The current plan no longer contains the narration step from this request. '
                                  'The initial text is shown only for comparison; review the current JSON before authorizing it.')
                elif narration_status == 'changed':
                    review.append('The current text or input mode differs from the exact text and narration mode '
                                  'selected during this request. These may be intentional edits; review the current JSON '
                                  'before authorizing it. The initial choice has not been applied again.')
            elif unmatched:
                review.append('Text-fidelity warning: literal narration in step(s) ' + ', '.join(unmatched)
                              + ' does not occur verbatim in the original goal. If exact narration was requested, '
                                'correct the draft before previewing it.')
            review.extend((('Original goal (exact JSON string):\n' if escaped_goal else 'Original goal (unchanged):\n') + goal_display,
                           'Audio settings you selected during this request:\n' + settings,
                           ('Current reviewed plan and permissions:\n' if reviewed else
                            'Editable draft derived from the model proposal and your choices:\n') + encoded,
                           ('The plan may have been edited. The settings above describe its initial derivation; this '
                            'preview does not apply them again. Choose Run only to authorize the current plan.'
                            if reviewed else
                            'Your selected audio settings have been applied to this draft. Review or edit it, then choose '
                            'Preview plan separately. Run remains disabled until that preview succeeds.')))
        return encoded, '\n\n'.join(review)
    if language == 'uk':
        review = [('ЛИШЕ ЛОКАЛЬНО — без віддалених сервісів або оплати. Нічого не виконано.' if reviewed else
                   'Пропозицію локальної моделі отримано й перевірено структурно. Нічого не виконано.'),
                  'Порівняйте початкову мету з чернеткою моделі. Структурна перевірка не підтверджує точність тексту.']
        if unmatched:
            review.append('Попередження про точність тексту: дослівна озвучка в кроках '
                          + ', '.join(unmatched) + ' відсутня в початковій меті в незмінному вигляді. '
                            'Для новоствореного тексту це може бути очікувано; якщо потрібна дослівна '
                            'озвучка, виправте чернетку перед попереднім переглядом.')
        review.extend((('Початкова мета (точний рядок JSON):\n' if escaped_goal else 'Початкова мета (без змін):\n') + goal_display,
                       ('Поточний перевірений план і дозволи:\n' if reviewed else
                        'Редагована чернетка моделі:\n') + encoded,
                       ('Порівняйте поточний план, який міг бути відредагований, із початковою метою. '
                        'Виберіть Run лише для явного дозволу цих операцій у зазначених папках.' if reviewed else
                        'Перегляньте або відредагуйте чернетку моделі, потім виберіть попередній перегляд плану, '
                        'щоб прив’язати поточні дозволи. Запуск недоступний до успішного окремого перегляду.')))
        return encoded, '\n\n'.join(review)
    review = [('LOCAL ONLY — no remote services or charges. Nothing has run.' if reviewed else
               'Local model proposal received and structurally checked. Nothing has run.'),
              'Compare the original goal with the model draft. Structural validation does not establish text fidelity.']
    if unmatched:
        review.append('Text-fidelity warning: literal narration in step(s) ' + ', '.join(unmatched)
                      + ' does not occur verbatim in the original goal. This may be expected for newly '
                        'generated text; if exact narration was requested, correct the draft before previewing it.')
    review.extend((('Original goal (exact JSON string):\n' if escaped_goal else 'Original goal (unchanged):\n') + goal_display,
                   ('Current reviewed plan and permissions:\n' if reviewed else
                    'Editable model draft:\n') + encoded,
                   ('Compare the current, possibly edited plan with the original goal. '
                    'Choose Run only to authorize these operations inside these directories.' if reviewed else
                    'Review or edit the model draft, then choose Preview plan to bind your current permissions. '
                    'Run remains disabled until that separate preview succeeds.')))
    return encoded, '\n\n'.join(review)
