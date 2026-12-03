# Фактично виконане приймання фінального source

Source продукту: `8eb65f83edd42ae9c936fe68f6f5b449d886fe1c`.

| Статус | Конкретна виконана робота | Первинний доказ |
|---|---|---|
| DONE | Повний ZIP, права передачі й збереження черги: 169 PASS, 0 FAIL/SKIP на Linux і Windows; ті самі випадки не додаються як 338 різних | [Прогін 47015317752](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47015317752), final-contracts-both-os.json та повні журнали |
| DONE | Команди й клавіатурні налаштування, чернетки, Save All, відновлення, нативні transcription/translation controls. 10 суворих source-модулів: 302 PASS, 0 FAIL/SKIP; усі окремі native-кроки успішні | [Windows job 143943228610](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47015317772/job/143943228610), final-native-commands.json |
| DONE | Окремий приватний OCR-профіль: 149 preflight і 340 installed PASS без пропусків, 26 native OCR-перевірок, реальний український DesktopFrame і 266 точних installed module hashes, звичайне закриття та SQLite integrity | [Windows run 47015317689](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47015317689), final-ocr.json |
| IN_PROGRESS | Повна власницька установка, готовий споживчий архів, повний main workflow й NVDA | Окремі власні прогони. Немає перенесення PASS з попередніх source або інших профілів. |

## Невдала перевірка збережена

Фактичний NVDA-прогін 47015317885 / job143943233724 завершився FAIL у двох мовних випадках: `Fixture state belongs to another process`. Це зупинило перевірку до приймання 12 оголошень. Початковий журнал і квитанція збережені; помилка не позначається як PASS.

OCR-профіль виконував приватну локальну установку з supplemental native runtime. Його артефакт містить лише перше авторське колесо й текстові докази; такий профіль не є архівом для передачі. Фінальна передача власницького комплекту має свої незмінені обмеження.

Реальний ASR, платний Google-виклик, акустична/мовна якість, фізичні пристрої, ручне NVDA та підпис видавця цими результатами не приймаються. Синтетичні presentation-фікстури вказані у відповідних квитанціях.
