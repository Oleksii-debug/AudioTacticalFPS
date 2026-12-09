# RES-14 — перевірка admission та retry (2026-11-30)

Статус: виправлення джерельного коду, ізольований регресійний доказ. Не є прийманням V3-K/P/Q/R/V.

- База: `dc811ba835e561d624f810a08d80a0cac96d7203` (resonance/cloud-handoff).
- Коміт зміни: `bd16c7c4756d840814e1215a055c53ecdc0a3a0f`.
- Git blob SHA базового refresh.py: `2d9343fd065b7895c269eb39ee6a05acfc790c9e`.
- Git blob SHA виправленого refresh.py: `f6ddef8f1b6a4ab43ee0da2c2739f81e711f0c2c`.
- Git blob SHA незміненого _files.py: `eecd5c75f606741d3457ed8aef57f86556230538`.
- Середовище фактичного виконання: Linux, CPython 3.13.5, pytest 9.0.2.
- Байти двох версій refresh.py та _files.py підтверджено командою git hash-object; справжні потоки, блокування, тимчасові файли та атомарний запис з _files.py. Сховище дозволів, підпис, credentials та транспорт — синтетичні; мережевих звернень не було.

## Результати

| Сценарій | Початкова версія | Виправлена |
|---|---|---|
| Втрата idle під час повільної локальної перевірки | FAIL: виклик транспорту після виходу з idle | PASS: виклику немає до нового idle |
| Відмова запису після помилки транспорту | FAIL: failures залишився 0 | PASS: backoff збережено в пам'яті |
| Відмова запису після ReviewRequired | FAIL: failures залишився 0, review не встановлено | PASS: ручний повтор заблокований у тому самому процесі |
| Jitter 0.0, перезапуск після успішного запису | PASS | PASS |
| Jitter 0.5, перезапуск після успішного запису | PASS | PASS |
| Jitter 1.0, восьмиразовий повтор | FAIL: 4320 > 3600 | PASS: максимум 3600 секунд |

База: 4 failed, 2 passed, exit 1. Патч: 6 passed, exit 0; ще п'ять незалежних повторів по 6 passed. Не підсумовувати повтори як різні тести.

## Відтворення

Запускати probe у виділеному процесі, бо він підміняє модулі залежностей. З кореня репозиторію, де доступний цей файл:

```sh
git show dc811ba835e561d624f810a08d80a0cac96d7203:carr-library/src/carr_library/security/refresh.py > /tmp/res14-base.py
git show bd16c7c4756d840814e1215a055c53ecdc0a3a0f:carr-library/src/carr_library/security/refresh.py > /tmp/res14-patched.py
git show dc811ba835e561d624f810a08d80a0cac96d7203:carr-library/src/carr_library/security/_files.py > /tmp/res14-files.py
git hash-object /tmp/res14-base.py /tmp/res14-patched.py /tmp/res14-files.py
RES14_PROBE_SOURCE=/tmp/res14-base.py RES14_PROBE_FILES=/tmp/res14-files.py python -m pytest -q carr-library/docs/acceptance/probes/res14_renewal_isolated_probe.py
RES14_PROBE_SOURCE=/tmp/res14-patched.py RES14_PROBE_FILES=/tmp/res14-files.py python -m pytest -q carr-library/docs/acceptance/probes/res14_renewal_isolated_probe.py
```

Штатний регресійний файл: `tests/security/test_renewal_admission_retry_regression.py`. Його повний запуск NOT_RUN: у середовищі немає checkout залежностей, git ls-remote не зміг розв'язати github.com. Запуск у штатному source-оточенні: `cd carr-library && python -m pytest -q tests/security/test_renewal_admission_retry_regression.py tests/security/test_refresh.py tests/security/test_idle_renewal.py`.

Залишкові межі: невдалий запис retry state не забезпечує стійкість після завершення процесу; окремо потрібне приймання відновлення під час недоступності сховища та міжпроцесної координації. Перевірка idle виконується повторно перед допуском, не скасовує вже допущений запит при подальшій зміні idle. Реальні TUF, DPAPI/Windows vault, змішані бібліотеки після інсталяційного відкату, підписи поставки, SBOM та права поставки NOT_RUN. Фінальна компіляція й інсталяція не виконувалися.
