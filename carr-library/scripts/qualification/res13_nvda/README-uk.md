# Реальний перший запуск із NVDA

Цей окремий Windows gate запускає wheel саме перевірюваного commit та справжній
NVDA 2026.3.2. Він використовує незмінені SystemTestSpy plugin і capture synth із
того самого офіційного commit NVDA. Клавіші проходять через NVDA input gesture
framework до операційної системи й програми. UI Automation лише читає фактичний
фокус, доступні назви, ролі та значення; тест не викликає UIA Invoke/SetValue,
обробники програми чи штучні wx events.

## Що перевіряє gate

- Чистий запуск встановленого wheel без source-shadowing; кожен упакований Python
  файл порівнюється з exact checkout через чинний installed acceptance verifier.
- Ctrl+N, створення бібліотеки з назвою й описом, Ctrl+I, реальний native file picker,
  імпорт синтетичного TXT.
- Ctrl+R, відновлюваний перегляд імпортованого джерела, читання точної початкової
  фрази самим NVDA у звичайному й голосовому reader.
- Tab-навігація до названих controls; реальні speech sequences NVDA повинні
  містити доступне ім’я та роль відповідного button/combo/edit.
- Свіжий inventory, явний поточний English Windows SAPI voice, точна locale
  en-US, Prepare і виміряний результат справжнього SAPI.
- Клавіатурні Read aloud, Pause і Stop. Pause перевіряє реальний sequence intent
  між уривками; це не доказ акустичної паузи пристрою.
- Нормальне закриття процесу, повторний запуск, свіже підтвердження exact voice,
  відновлення en-US без автоматичного старту, повторне явне Prepare і Stop.
- Незмінність тексту в обох reader, початкового TXT та passive preference bytes
  під час reopen/refresh.
- Окремі installed regression suites покривають exact automatic route locale,
  concurrency/CAS, malformed state, hardlink refusal, backup/restore, чинні
  voice controls, discovery and checkpoint authority.

## Межі висновку

Captured speech — це справжні вихідні текстові sequences NVDA, які офіційний spy
synth фіксує замість акустичного відтворення. Manual NVDA acceptance, physical
listening, acoustic quality і physical playback/resume залишаються NOT_RUN.
Фактичні WinMM devices записуються окремо. Сценарій використовує English
interface і встановлений English SAPI; він не доводить наявність українського
чи інших мовних голосів. Жодний unavailable voice не замінюється автоматично.

До завершення Windows run цей gate є реалізованою перевіркою зі статусом pending,
а не отриманим PASS.

## Походження інструментів

- [NV Access release 2026.3.2](https://github.com/nvaccess/nvda/releases/tag/release-2026.3.2)
- [NVDA exact source](https://github.com/nvaccess/nvda/tree/4bdd1e4cacb85f9c9d04bcfd465341abaa53cd42)
- [SystemTestSpy](https://github.com/nvaccess/nvda/tree/4bdd1e4cacb85f9c9d04bcfd465341abaa53cd42/tests/system/libraries/SystemTestSpy)
- [NVDA command-line options](https://api.nvaccess.org/documentation/userGuide.html#CommandLineOptions)
- [RobotRemoteServer protocol implementation](https://github.com/robotframework/PythonRemoteServer/tree/v1.1.1)

inputs.json pins installer/wheel SHA256 and exact byte counts. Upstream plugin,
synth, profile and license retain exact Git blob identity and bytes; the receipt
also records their SHA256. A new private CI directory is mandatory. An existing
NVDA instance or occupied localhost spy port causes refusal. Cleanup acts only
on the still-owned application/NVDA processes.

The workflow uploads JSON/text receipts and the synthetic speech transcript.
NVDA executables, Python runtimes, voice files, models and the private fixture
library are not uploaded or added to the product bundle.

## Native session preflight and interrupted runs

The gate records the actual process session, window station, thread desktop and
input desktop using Microsoft's read-only Win32 APIs. It does not switch or
unlock desktops, replace a running NVDA, or change account permissions. A
missing/different input desktop fails the required gate with its actual Windows
observation. Session/physical-console IDs alone are not acceptance evidence;
actual keyboard focus and NVDA speech still have to complete.

A partial JSON receipt is atomically updated after milestones and focus reports.
A terminated/timed-out run therefore retains its last observed stage as
IN_PROGRESS, never as PASS. The workflow retains that receipt and stdout even
when the native step fails.

Primary API documentation:
[OpenInputDesktop](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-openinputdesktop),
[GetThreadDesktop](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-getthreaddesktop),
[ProcessIdToSessionId](https://learn.microsoft.com/en-us/windows/win32/api/processthreadsapi/nf-processthreadsapi-processidtosessionid).

## Окремий репозиторій workflow

У звичайному public workflow обидва helper за замовчуванням перевіряють точний
`GITHUB_SHA`. Якщо приватний packaging workflow використовує checkout іншого
репозиторію, передайте повний commit вихідного коду через `--source-commit` і в
`prepare.py`, і в `first_run.py`. Не змінюйте `GITHUB_SHA`: receipts зберігають
`source_commit` та `workflow_commit` окремо. Короткі SHA, назви гілок і відмінний
checkout HEAD відхиляються. Installed gate як і раніше порівнює кожен Python-файл
обох пакетів із точним checkout та відхиляє source-shadowing, відсутні, зайві або
змінені файли. Receipt підготовки має збігатися за обома commit.

Підготовку pinned NVDA/unchanged spy виконуйте до межі offline execution у новій
приватній папці. Перед запуском охопіть усі EXE її portable tree тими самими
outbound firewall rules, що й встановлену програму. Локальний XML-RPC протокол
SystemTestSpy залишається на `127.0.0.1:8270`. Нові текстові receipts і transcript
належать до доказів CI; portable NVDA і синтетична бібліотека не входять у продукт.
