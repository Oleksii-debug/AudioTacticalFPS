# RES-06: локальне приймання зареєстрованого профілю OmniVoice

Це окремий тест вихідного коду, а не інсталяція застосунку. Використовуйте тільки ізольовану тестову бібліотеку з уже зареєстрованим, дозволеним профілем RES-01. Не підставляйте повсякденну бібліотеку, приватні папки або мережевий диск. Профіль, референс, транскрипт і результат залишаються на локальному диску. Не завантажуйте сформовану папку до GitHub.

## Межі доказів

Сценарій використовує синтетичний JSON пропозиції, а не мовну модель. Він проходить штатні `parse_local_proposal`, `AssistantService.review/submit/run`, `current_studio_result`, `StudioController`, `LocalProduction` та спільний рендерер. Усі дії відбуваються в тестовому контролері: це не доказ фізичної клавіатури або озвучення NVDA.

Відхилена пропозиція не створює завдання. Затверджена чернетка відкривається, редагується, зберігається й відкривається повторно. Без `--execute-render` мовлення не синтезується. З цією опцією додатково перевіряються негайне скасування, явний запуск студії та окремо затверджений прямий виробничий маршрут. Один конкретний профіль і дві явно вибрані мови мають залишитися ідентичними. Для стохастичної моделі рівність PCM між незалежними синтезами не вимагається; ідентичність профілю, джерела, тексту, таймлайну, контрольних сум і геометрія перевіряються окремо.

CI запускає лише синтетичний профіль із тестовим сигналом і справжній FFmpeg. Це не клонування голосу й не доказ реального нейронного синтезу.

## Підготовка Windows

Відкрийте PowerShell у чистому окремому checkout, у папці `carr-library`. Використовуйте вже наявне середовище Python із залежностями вихідного коду. Не збирайте й не встановлюйте фінальну програму.

```powershell
$env:PYTHONPATH = (Resolve-Path .\src).Path
```

Перегляньте ідентифікатори тільки в ізольованій бібліотеці (замініть шлях на фактичний):

```powershell
python -c "from carr_library.runtime_settings import EngineProfileStore; import sys; print('\n'.join(p.id for p in EngineProfileStore(sys.argv[1]).snapshot().profiles if p.enabled and p.engine == 'kx47-omnivoice'))" "D:\ResonanceTest\res01\library"
```

Для першого запуску підставте фактичні шляхи, ідентифікатор, мову дозволеного одномовного референсу. Прапори дозволу та умов використання ставте лише якщо вони відповідають дійсності. Вихідна папка не повинна існувати до запуску.

```powershell
python scripts/res06_omnivoice_handoff.py --library "D:\ResonanceTest\res01\library" --profile "<точний-id>" --ffmpeg "D:\Tools\ffmpeg.exe" --output "D:\ResonanceTest\res06-review" --languages uk en --reference-language uk --isolated-library --authorized --personal-noncommercial --reference-is-monolingual
```

Перший запуск створює редагований `project.json` і локальний `acceptance.json`; обидва рендери мають залишатися `NOT_RUN`. Для окремого приймання виробництва виконайте ту ж команду з **новою** вихідною папкою та додайте `--execute-render`:

```powershell
python scripts/res06_omnivoice_handoff.py --library "D:\ResonanceTest\res01\library" --profile "<точний-id>" --ffmpeg "D:\Tools\ffmpeg.exe" --output "D:\ResonanceTest\res06-render" --languages uk en --reference-language uk --isolated-library --authorized --personal-noncommercial --reference-is-monolingual --execute-render
```

Шляхи вище є прикладами, а не встановленими шляхами комп’ютера власника. Фактичний шлях до квитанції буде надруковано після успіху. Усі локальні результати, зокрема аудіо, залишаються у вибраній папці. Слухове приймання, нативна клавіатура, NVDA, реальна модельна пропозиція в цій конфігурації та права на поширення — окремі відкриті перевірки.

## Синтетична кваліфікація вихідного коду

```text
python scripts/ci_check.py tests/assistant/test_res06_registered_profile_handoff.py tests/audio/test_res01_omnivoice_acceptance_probe.py
```

Усі результати приймання прив'язуються до точного SHA. Попередній FAIL через невідповідність підпису Narrator для pre-master доріжки не приховується; перевірка очікуваного підпису використовує схему типізованого плану, а початковий контракт сухої доріжки RES-01 лишається суворим за замовчуванням.
