# Збережено оригінальне Windows-приймання фікстури перекладу

## Завершений обсяг

**DONE — оригінальні докази компонентного Windows-приймання PR #2443 збережено в Git.** Це архів уже виконаного прогону; нових тестів, CI-запусків чи змін програми цей пакет не створює.

Точне джерело: `3bfcc435dd6b929e60538b4d7558ecfa43e2d3ec`, root tree `fb90adb219d4799f4d049aaf5e91412a04fcfec4`. Воно отримує з існуючого донора справжній helper `scope_current` у тестову AST-фабрику та додає цілий незмінний модуль до чинного RES-09 workflow. Змінено тільки `tests/ui/test_translation_structure.py` і його наявний CI-селектор; production-код і початкові assertions збережені.

Merge `c04a86239cf8a7a7fe3eb59ff58b62c2b75466c1` містить ті самі два postimages. Коміт цього пакета має цей merge єдиним батьком і додає тільки три файли в цій папці. Гілка доказів не є гілкою кваліфікації, фінального owner чи активації споживача.

## Фактичний оригінальний результат

[Run 47566888638 / Windows job 145820556068](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47566888638/job/145820556068) завершився **SUCCESS 05.12.2026 о 20:59:45 UTC**. Середовище: Windows Server 2022, CPython 3.11.9, pytest 9.0.2.

| Група цілих модулів | Модулі | Різні PASS | FAIL / SKIP |
|---|---:|---:|---:|
| Звичайні source-контракти | 28 | 1567 | 0 / 0 |
| Явні numeric-loopback адаптери | 2 | 94 | 0 / 0 |
| Разом | 30 | **1661** | **0 / 0** |

Усі 30 strict-квитанцій мають pytest exit 0. Повторні підсумки не додавалися до кількості випадків. Усі дев'ять початкових випадків UI-модуля пройшли, включно з трьома попередніми відмовами `cancel-before-commit`, `resume-failure`, `inspection-failure`. Точні дев'ять IDs, перелік модулів і хеш відсортованих повних IDs записані в [acceptance.json](acceptance.json).

## Незмінний архів

[windows-original.zip](windows-original.zip) — точні **29196 байтів** оригінального GitHub artifact **15953217065**, без перепакування. SHA-256:

`110495e3369e3f78f8496fc8cad4acd1c3b0a80e9f36a1347fd26d9b5dffa283`

Перевірено SHA-256, Git blob і CRC усіх шести ZIP-елементів. `tested-commit.txt` збігається з точним джерелом, `source-tree.txt` містить `fb7e4ad97b74e0c49bdcdd3a447cc11927c4a656`. Два первинні журнали незалежно підтверджують 1567 та 94 різні PASS. Квитанція містить розміри та SHA-256 кожного незміненого елемента архіву.

Перевірка архіву без запуску тестів:

```bash
python -m zipfile -t windows-original.zip
python -c "import hashlib,pathlib; print(hashlib.sha256(pathlib.Path('windows-original.zip').read_bytes()).hexdigest())"
```

[Первинне приймання в PR](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2443#issuecomment-7445318985) зберігає контекст merge. На момент того читання Ubuntu job 145820556127 ще перебував у черзі; повний Ubuntu-прогін тут не заявлений. Окремий локальний Linux результат дев'яти випадків не додається до Windows-лічильників. Цей пакет не підтверджує встановлений фінальний owner, якість перекладу мовними моделями або завершення всього продукту.
