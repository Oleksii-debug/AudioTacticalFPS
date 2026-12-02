"""Read-only presentation of a model draft beside the exact original goal."""
import json


def format_model_proposal_review(goal, draft, *, language='en'):
    """Return editable JSON and review text without changing or approving a plan.

    A literal narration not found verbatim in the goal warrants a comparison,
    not automatic rejection: a user may have requested newly generated text.
    Exact substring presence also does not prove that the correct passage was
    selected. Never normalize, repair, translate or transliterate model output.
    """
    encoded = json.dumps(draft, ensure_ascii=False, indent=2, allow_nan=False)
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
    if language == 'uk':
        review = ['Пропозицію локальної моделі отримано й перевірено структурно. Нічого не виконано.',
                  'Порівняйте початкову мету з чернеткою моделі. Структурна перевірка не підтверджує точність тексту.']
        if unmatched:
            review.append('Попередження про точність тексту: дослівна озвучка в кроках '
                          + ', '.join(unmatched) + ' відсутня в початковій меті в незмінному вигляді. '
                            'Для новоствореного тексту це може бути очікувано; якщо потрібна дослівна '
                            'озвучка, виправте чернетку перед попереднім переглядом.')
        review.extend(('Початкова мета (без змін):\n' + goal,
                       'Редагована чернетка моделі:\n' + encoded,
                       'Перегляньте або відредагуйте мету, потім виберіть попередній перегляд плану, '
                       'щоб прив’язати поточні дозволи. Запуск недоступний до успішного окремого перегляду.'))
        return encoded, '\n\n'.join(review)
    review = ['Local model proposal received and structurally checked. Nothing has run.',
              'Compare the original goal with the model draft. Structural validation does not establish text fidelity.']
    if unmatched:
        review.append('Text-fidelity warning: literal narration in step(s) ' + ', '.join(unmatched)
                      + ' does not occur verbatim in the original goal. This may be expected for newly '
                        'generated text; if exact narration was requested, correct the draft before previewing it.')
    review.extend(('Original goal (unchanged):\n' + goal,
                   'Editable model draft:\n' + encoded,
                   'Review or edit the goal, then choose Preview plan to bind your current permissions. '
                   'Run remains disabled until that separate preview succeeds.'))
    return encoded, '\n\n'.join(review)
