"""English keys and Ukrainian captions for reviewed provider plans/history."""

STATE_LABELS = {'prepared': 'Reviewed; transmission not established', 'reserved': 'Interrupted; charge unknown',
    'uncertain': 'Result and charge uncertain', 'cancelled_before_send': 'Cancelled before sending',
    'complete': 'Completed', 'reconciled_no_charge': 'Confirmed no charge', 'queued': 'Ready for review',
    'running': 'Interrupted or running', 'paused': 'Paused', 'attention': 'Needs review'}
MODE_LABELS = {'LOCAL_ONLY': 'LOCAL ONLY: local steps', 'APPROVED_REMOTE': 'APPROVED REMOTE: external steps',
               'HYBRID': 'HYBRID: local and external steps'}
UK = {
    'The original provider ledger changed during history inspection.':
        'Початковий журнал операцій провайдера змінився під час перегляду історії.',
    'Reconciliation requires the exact retained operation and original ledger.':
        'Узгодження потребує точного збереженого запиту й початкового журналу операцій.',
    'The original provider ledger changed after review.':
        'Початковий журнал операцій провайдера змінився після перегляду.',
    'The current ledger operation differs from its retained review.':
        'Поточний запис операції відрізняється від збережених погоджених даних.',
    'A reviewed account changed or was disconnected. Review a new plan; no fallback was selected.':
        'Погоджене підключення змінилося або його від’єднано. Перегляньте новий план; заміну не вибрано.',
    'Provider plans': 'Плани запитів до провайдерів',
    'Provider history and costs': 'Історія запитів і витрат',
    'Saved provider operations': 'Збережені запити до провайдерів',
    'Operation details': 'Подробиці запиту',
    '&Refresh': '&Оновити',
    '&Export retained result': '&Експортувати збережений результат',
    'Confirm &no charge': 'Підтвердити &відсутність списання',
    'Cl&ose': '&Закрити',
    'No provider operations have been recorded.': 'Запитів до провайдерів ще не записано.',
    'Choose an operation from the history.': 'Виберіть запит з історії.',
    'The selected library changed. Reopen this dialog.': 'Вибрана бібліотека змінилася. Відкрийте це вікно знову.',
    '{created}: {name}; {capability}; {state}': '{created}: {name}; {capability}; {state}',
    'Account: {name}\nProvider: {provider}\nModel: {model}\nEndpoint: {endpoint}\nTask: {capability}\nMode: {mode}\nState: {state}\nApproved estimate: {currency} {estimate}\nActual billed cost: unknown\nReported usage: {usage}\nRequested output: {output}':
        'Обліковий запис: {name}\nПровайдер: {provider}\nМодель: {model}\nАдреса: {endpoint}\nЗавдання: {capability}\nРежим: {mode}\nСтан: {state}\nПогоджена оцінка: {estimate} {currency}\nФактично списана сума: невідома\nПовідомлене використання: {usage}\nВибраний файл результату: {output}',
    'unknown': 'невідомо',
    'Inactive: progress record is missing': 'Неактивний: запис виконання відсутній',
    'This plan has no progress record. Its reviewed inputs are retained, but its permission is inactive. Inspect provider history; do not repeat an uncertain request.':
        'У цього плану немає запису виконання. Переглянуті вхідні дані збережено, але дозвіл неактивний. Перевірте історію запитів; не повторюйте невизначений запит.',
    'Input and speaker permission: explicitly confirmed.': 'Дозвіл на вхідні дані та голос мовця: явно підтверджено.',
    'No separate input-rights confirmation is recorded for this task.': 'Для цього завдання окреме підтвердження прав на вхідні дані не записано.',
    'Output licence: unverified. Provider terms and any additional rights still apply.':
        'Ліцензія результату: не перевірена. Умови провайдера й додаткові права залишаються чинними.',
    'A previous step has an unresolved or reconciled request. Review its history; no request was repeated.':
        'Попередній крок має невизначений або звірений запит. Перегляньте його історію; жоден запит не повторювався.',
    'This plan was moved or restored. Its saved outputs are available, but its permission is inactive.':
        'Цей план перенесено або відновлено. Його збережені результати доступні, але дозвіл неактивний.',
    'This copied history is read-only. Original permissions were not restored.':
        'Ця копія історії доступна лише для читання. Початкові дозволи не відновлено.',
    'Historical copy: saved results are available; spending and reconciliation permissions are inactive.':
        'Історична копія: збережені результати доступні; дозволи на витрати й підтвердження списання неактивні.',
    'Verified retained result: {size} bytes\nResponse SHA-256: {raw}\nResult SHA-256: {artifact}':
        'Перевірений збережений результат: {size} байтів\nSHA-256 відповіді: {raw}\nSHA-256 результату: {artifact}',
    'Operation reference: {operation}': 'Ідентифікатор для звірки: {operation}',
    'Choose a new result file': 'Виберіть новий файл результату',
    'Retained result exported: {output}': 'Збережений результат експортовано: {output}',
    'Confirm no charge': 'Підтвердження відсутності списання',
    'I checked this exact operation in the provider account and confirmed that no charge was made.\n\n{details}\n\nRecord this confirmation? This will not resend the request or invent a missing result.':
        'Я перевірив саме цей запит в обліковому записі провайдера й підтвердив відсутність списання.\n\n{details}\n\nЗаписати це підтвердження? Запит не буде надіслано повторно, а відсутній результат не буде позначено готовим.',
    'No charge confirmed. The operation remains in history; no request was sent.':
        'Відсутність списання підтверджено. Запит залишається в історії; нічого не надсилалося.',
    'Reviewed; transmission not established': 'Переглянуто; надсилання не підтверджене',
    'Interrupted; charge unknown': 'Перервано; списання невідоме',
    'Result and charge uncertain': 'Результат і списання невизначені',
    'Cancelled before sending': 'Скасовано до надсилання',
    'Completed': 'Завершено',
    'Confirmed no charge': 'Відсутність списання підтверджено',
    'Ready for review': 'Готово до перегляду',
    'Interrupted or running': 'Виконується або було перервано',
    'Paused': 'Призупинено',
    'Needs review': 'Потребує перегляду',
    'LOCAL ONLY: local steps': 'ЛИШЕ ЛОКАЛЬНО: локальні кроки',
    'APPROVED REMOTE: external steps': 'ДОЗВОЛЕНІ ЗОВНІШНІ ЗАПИТИ: зовнішні кроки',
    'HYBRID: local and external steps': 'ГІБРИДНИЙ: локальні та зовнішні кроки',
    'Plan mode': 'Режим плану',
    'Steps to review': 'Кроки для перегляду',
    'Plan details': 'Подробиці плану',
    'Saved plans': 'Збережені плани',
    '&Add step': '&Додати крок',
    '&Remove step': 'В&илучити крок',
    'Re&view and run': 'Переглянути й &виконати',
    'Review and &continue': 'Переглянути й &продовжити',
    '&History and costs': '&Історія та витрати',
    'Choose a saved connection': 'Виберіть збережене підключення',
    'Choose a task': 'Виберіть завдання',
    'local': 'локально',
    'external': 'зовні',
    '{name}; {model}; {scope}': '{name}; {model}; {scope}',
    '{number}. {name}; {capability}; {scope}; USD {estimate}; {output}':
        '{number}. {name}; {capability}; {scope}; {estimate} USD; {output}',
    '{created}: {mode}; {completed}/{total}; {status}': '{created}: {mode}; {completed}/{total}; {status}',
    'Task data': 'Дані завдання',
    'Only this exact text will be sent to the selected service.': 'Вибраному сервісу буде надіслано лише цей точний текст.',
    'Voice': 'Голос',
    'Provider voice ID': 'Ідентифікатор голосу провайдера',
    'Duration': 'Тривалість',
    'Duration in seconds for this request': 'Тривалість цього запиту в секундах',
    'Approved estimated cost': 'Погоджена оцінка вартості',
    'Maximum estimate in USD for this step. Actual billing may differ.':
        'Максимальна оцінка вартості цього кроку в USD. Фактичне списання може відрізнятися.',
    'No compatible saved profiles. Add a connection first.': 'Немає сумісних збережених профілів. Спочатку додайте підключення.',
    'Add at most 16 steps to one reviewed plan.': 'Додайте щонайбільше 16 кроків до одного погодженого плану.',
    'Choose a step to remove.': 'Виберіть крок для вилучення.',
    'Choose a saved plan.': 'Виберіть збережений план.',
    'No steps selected. Opening this dialog sends nothing.': 'Кроки не вибрано. Відкриття цього вікна нічого не надсилає.',
    'Mode: {mode}\nSteps: {count}\nTotal approved estimate: USD {estimate}\nAll inputs are fixed before approval. No generated output is sent to another provider.\n\n{steps}\n\nExternal providers may retain submitted data according to their terms. Interrupted or uncertain requests are not repeated.':
        'Режим: {mode}\nКроків: {count}\nЗагальна погоджена оцінка: {estimate} USD\nУсі вхідні дані зафіксовано до погодження. Згенеровані результати не надсилаються іншому провайдеру.\n\n{steps}\n\nЗовнішні провайдери можуть зберігати надіслані дані за своїми умовами. Перервані або невизначені запити не повторюються.',
    '{number}. {name}\nEndpoint: {endpoint}\nModel: {model}\nTask: {capability}\nSelected bytes: {size}; SHA-256: {digest}\nStep estimate: USD {estimate}\nOutput: {output}':
        '{number}. {name}\nАдреса: {endpoint}\nМодель: {model}\nЗавдання: {capability}\nВибрано байтів: {size}; SHA-256: {digest}\nОцінка кроку: {estimate} USD\nРезультат: {output}',
    'Approve the complete provider plan': 'Погодити весь план запитів',
    '{details}\n\nRun these exact steps now?': '{details}\n\nВиконати саме ці кроки зараз?',
    '{details}\n\nCompleted: {completed}/{total}. Continue only the remaining reviewed steps now?':
        '{details}\n\nЗавершено: {completed}/{total}. Продовжити лише решту погоджених кроків зараз?',
    'Running reviewed provider plan': 'Виконання погодженого плану запитів',
    'Provider plan: {completed}/{total} completed; {status}. Results and costs remain in provider history.':
        'План запитів: завершено {completed}/{total}; {status}. Результати й витрати залишаються в історії запитів.',
}
