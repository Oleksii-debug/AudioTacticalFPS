# DONE — прямий запис аудіомаркерів без повторної обробки PowerShell

База: `00e8a727211e5b51c9ef79b9ab7adc2f8c635b69`.
Зміна стосується існуючого CI wrapper, одного виклику workflow та окремої
перевірки його поведінки. Код продукту й повний audio selection збережено.

## Первинний фактичний Windows результат

[Run 47421489640 / job 145350893381](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47421489640/job/145350893381)
на `01691ea24ea919b76aff8083a7fa489ac06ec506` завершився **CANCELLED**.
Job почався о 20:49:44 UTC; source step — о 21:04:36; зупинка source step
настала о 22:19:44, точно на чинному 90-хвилинному ліміті job.

- Collection preflight: 25 133 cases, жодного oversized ID.
- Останній завершений маркер: `CASE_END 23619 4.453s`.
- Останній початий: `CASE_START 23620 tests/audio/test_res08_stereo_stream_identity.py::test_explicit_stereo_stream_identity`.
- Обидва marker files мають ZIP mtime 22:19:42 UTC; точність ZIP timestamp — дві секунди.

Отже, сценарії продовжували виконуватися безпосередньо перед загальною межею.
Окремого завислого сценарію ці дані не показують. 23 619 — число завершених
маркерів різних результатів, а не число PASS. Source JUnit не був створений.
Повний журнал не вдалось отримати через connector `Transport closed`; сума
всіх case durations та повний список відмов не заявляються.

[Первинний artifact ZIP](original-artifact.zip) збережено побайтово:
artifact **15894162868**, 82 721 bytes, SHA256
`30ce98dcd3cf856e6e7a9c7c7b0d8cc449ad3b5d7ba2ad70bf5ddf24d88062c7`.
[Точні markers, timestamps та межі висновку](original-deadline.json).

## Зміна

`CaseProgress` записує ті самі обмежені start/end marker files безпосередньо
перед передаванням своїх незмінних stdout labels. Workflow більше не запускає
PowerShell `ForEach-Object` та `Set-Content` для кожного такого рядка.

Collection preflight, pytest entry/exit, весь native command, усі selectors,
pytest arguments, platform/skip policy та часові ліміти збережено. Це перевірено
[точним порівнянням workflow і AST](preservation.json). Новий packaging test
лежить поза поточним full audio selection. Паралельного контролера не додано.

## Виміряні накладні витрати

Окремий синтетичний workload: 25 133 cases, 50 266 marker updates. Використано
перевірений за SHA256 офіційний PowerShell 7.7.0 Linux x64 і CPython 3.11.18.

| Маршрут | Фактичний час |
| --- | ---: |
| Лише stdout, контроль | 0.509 s |
| Початковий PowerShell ForEach / Set-Content | 25.183 s |
| Прямі marker writes з Python | 0.810 s |

Усі три маршрути передали тотожні 6 451 212 stdout bytes; обидва варіанти
запису зберегли тотожні кінцеві markers. [Сирі результати та hashes](benchmark/measurement.json).
Це вимірювання накладних витрат на Linux. Воно не встановлює Windows savings
і не доводить, що повний Windows gate тепер вкладеться у 90 хвилин.

Відтворення після перевірки офіційного архіву за SHA256 у JSON:

```text
python benchmark/run.py --powershell /path/to/pwsh-7.7.0 --python /path/to/python-3.11
```

## Фактична перевірка поведінки

Повний `tests/packaging/test_audio_ci_markers.py`: **7 source PASS** і
**7 ізольованих installed PASS**, 0 FAIL/SKIP. Installed gate підтвердив усі
**475 задекларованих Python-файлів** поточної бази.

Справжні дочірні pytest процеси перевіряють pass, fail, skip, xfail,
KeyboardInterrupt, oversized-ID refusal і неможливість записати marker.
Перевірено точні exit codes, JSON preflight, bounded live markers і JUnit.
Після interruption зберігається початий другий сценарій і завершений перший;
незавершений безіменний JUnit placeholder не зараховується як виконаний case.

[Source log](strict-source.log), [installed log](strict-installed.log),
[точні identities та hashes](observation.json).

Новий повний Windows audio result — **PENDING**. Рішення про подальшу
паралельну оркестрацію залежить від фактичного нового результату.
