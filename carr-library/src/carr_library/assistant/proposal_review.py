"""Read-only presentation of a model draft beside the exact original goal."""
import json


def _escape_invisible_json(value):
    return ''.join(char if char == '\n' or char.isprintable()
                   else json.dumps(char, ensure_ascii=True)[1:-1]
                   for char in value)


def format_model_proposal_review(goal, draft, *, language='en', reviewed=False):
    """Return editable JSON and review text without changing or approving a plan.

    A literal narration not found verbatim in the goal warrants a comparison,
    not automatic rejection: a user may have requested newly generated text.
    Exact substring presence also does not prove that the correct passage was
    selected. Never normalize, repair, translate or transliterate model output.
    For the final preview, pass the current validated plan including its scope
    and reviewed=True. This formats the review; it grants no authority.
    """
    encoded = json.dumps(draft, ensure_ascii=False, indent=2, allow_nan=False)
    # Keep ordinary multilingual text readable while making invisible model
    # controls explicit in both the editable JSON and the review. Only the
    # pretty-printer's structural LF remains raw. JSON escapes preserve even
    # supplementary-plane characters without changing the decoded plan.
    encoded = _escape_invisible_json(encoded)
    # The original goal can also be pasted from an untrusted source. Keep its
    # exact value for comparison, but never let invisible controls reorder or
    # overwrite the permission review. A JSON string is unambiguous even when
    # the goal itself contains literal backslash escape sequences.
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
    if language == 'uk':
        review = [('ЛИШЕ ЛОКАЛЬНО — без віддалених сервісів або оплати. Нічого не виконано.' if reviewed else
                   'Пропозицію локальної моделі отримано й перевірено структурно. Нічого не виконано.'),
                  'Порівняйте початкову мету з чернеткою моделі. Структурна перевірка не підтверджує точність тексту.']
        if unmatched:
            review.append('Попередження про точність тексту: дослівна озвучка в кроках '
                          + ', '.join(unmatched) + ' відсутня в початковій меті в незмінному вигляді. '
                            'Для новоствореного тексту це може бути очікувано; якщо потрібна дослівна '
                            'озвучка, виправте чернетку перед попереднім переглядом.')
        review.extend((('Початкова мета (точний рядок JSON):\n' if escaped_goal else
                        'Початкова мета (без змін):\n') + goal_display,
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
    review.extend((('Original goal (exact JSON string):\n' if escaped_goal else
                    'Original goal (unchanged):\n') + goal_display,
                   ('Current reviewed plan and permissions:\n' if reviewed else
                    'Editable model draft:\n') + encoded,
                   ('Compare the current, possibly edited plan with the original goal. '
                    'Choose Run only to authorize these operations inside these directories.' if reviewed else
                    'Review or edit the model draft, then choose Preview plan to bind your current permissions. '
                    'Run remains disabled until that separate preview succeeds.')))
    return encoded, '\n\n'.join(review)
