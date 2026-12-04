# RES-09 — повторний інференс EuroLLM, 2026-12-04

DONE: незалежний архівний аудит. База робочої гілки: 3be106ad21052c7e815a6c92c8d8570bec8c33f7.
Діагностичний донор [#1817](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/1817),
точний probe.py: commit 55cb28f9ed068ccc04242c56330b5c43e90b2071,
blob 9c891d0337ddc7d89db2a8009632c3448eb294cf.

- Первісний [run 47238188814](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47238188814) залишається FAIL.
  ZIP SHA-256 b21d4898f8a61e69eab3d47603717d72b7fa95eacab12b5640c3473048d90bf9.
- Повторний [run 47243109430](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47243109430) — SUCCESS,
  [artifact 15792680506](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47243109430/artifacts/15792680506).
  ZIP SHA-256 614a15a0654941523062487328710e665d435a7b458c57052bd5ba0da985591e.
- Локально перевірено обидва ZIP, 264 записи, CRC, точну множину імен, 128 request/response pairs,
  усі хеші джерел і 64 опубліковані хеші повторних похідних. 64/64 похідних побайтово ідентичні між runs.
- Повторний віддалений звіт: модель після інференсу SHA-256 c3672eb97ff1eeac40f8cb227802467f7ba99264b7df0cf0a86995a4f3faf0ac;
  усі 35 записів runtime inventory ідентичні до/після й між runs. Це перевірка віддаленого звіту, не незалежне локальне хешування ваг.
- AI-тріаж усіх 64 текстів: щонайменше 12 EN→UK і 6 UK→EN матеріальних дефектів.
  EN→UK Q004,Q007,Q011,Q013,Q016,Q017,Q018,Q024,Q027,Q028,Q029,Q031;
  UK→EN Q001,Q002,Q004,Q008,Q012,Q014.
  Q031 EN→UK: 2 абзаци на вході, 1 на виході; модель пропустила твердження про порівняння двох груп.
  UK→EN Q014 підміняє невдалу перевірку відсутністю перевірки; Q008 підміняє обов'язок прогнозом.
  Критерій якості FAIL, навіть за 64/64 технічно валідних квитанцій. Це не людське двомовне приймання.
- Нові 8 локальних unittest PASS (0.005 s). Не виконано нового інференсу в межах цього аудиту.
  Програмний шлях, екранний читач, OS egress sandbox, людська оцінка і distribution clearance — NOT_RUN/NOT_CLEARED.
  Не змінено дефолтний рушій або виробничий код. 0 платних API-викликів у локальному аудиті.

## Відтворення

Збережіть обидва ZIP без перепакування. З окремого checkout донорського коміту
55cb28f9ed068ccc04242c56330b5c43e90b2071 встановіть PYTHONPATH на
carr-library/docs/acceptance/res09-eurollm-candidate-20261204.
У цій папці аудиту:

```sh
python -B -m unittest -v test_audit
python -B audit.py /path/to/first.zip /path/to/repeat.zip /path/to/new-result.json
```

Локальний SHA-256 результату JSON: 016eaa7e2cea04d7d5f31b8680ad50a5611b530d3fbecbff53ef04aa55c065da.
Не використовувати зафіксовані ознаки помилок як універсальний автоматичний семантичний оцінювач.
Не активувати EuroLLM для продукту на підставі успішного CI.
