# OpenVoice: виконане Windows source-приймання

`DONE` для вузької native engine scope: на Windows виконано **14 source tests** і **сім обов’язкових фаз** реального маршруту OpenVoice. Фактично тестований публічний source — [c0bfd771](https://github.com/Oleksii-debug/AudioTacticalFPS/commit/c0bfd771de73bd113e899069323fc66914475e09), tree `f56c0cd097b58c6e236003baff657bcb95398c52`. Native послідовність тривала 158,969 с; усі сім фаз PASS, без fallback.

## Фактичний маршрут

| Фаза | Перевірений результат |
|---|---|
| Source і program egress | Точний checkout/tree, незмінні source bytes; п’ять активних outbound rules для використаних executables |
| Вхідний runtime | Два exact Q8 ONNX, незмінні надані source files, перевірений Piper manifest |
| ONNX ABI | Справжній Windows child, ORT 1.32.0, NumPy 2.3.5, CPUExecutionProvider; native activation до inference imports |
| Public Piper inputs | Свіжі CC0 reference/carrier від різних speakers 0/1, 22,05 кГц mono PCM |
| Enrollment і direct transfer | Справжній profile NPZ та direct output 107008 frames / 4,853 с; receipts прив’язані до exact inputs |
| Registered voice | Profile збережено, реєстр відкрито повторно, синтезовано 99584 frames / 4,516 с; runtime/cache identity збережено |
| Незмінність входів | Source/runtime/Piper/reference/carrier/dependencies не змінилися; чотири реальні child activation receipts |

[Очищений технічний результат](qualification-summary.json) містить модельні pins, PCM metrics і hashes. Первинний повний JSON та його digest залишаються в обов’язковому кроці приватного job **143996155768**, run **47031186306**. Необов’язковий duplicate artifact не збережено через quota; цей факт не приховано. Публічний файл є вибіркою технічних значень із фактичного job output. Private code, raw job log, profile paths, transcripts і audio сюди не скопійовано.

## Відповідність зібраному продукту

[Незалежна звірка](source-correspondence.json) перевірила всі **16** source hashes з фактичного report проти публічного Git. У frozen `b0a14fea4058672f2db1ae34dd012afae2da11de` та current `7185e987288ddcaae43b4929d707089e981f7524` **12 із 16 повних файлів побайтово однакові**, включно з усім `engines.py`, OpenVoice enrollment, named voice, NPZ, native activation, registry settings і FULL55 lock.

Чотири відмінності перелічено окремо: packaging layout; ownership receipt/rollback у jobs; додана NeMo admission; вилучений необов’язковий fallback FFmpeg. У цьому маршруті застосовано explicit FFmpeg, а збірку пакета та ChunkCache не кваліфіковано. Це підтверджена відповідність компонента, а не новий запуск на b0/current.

Фактичний interpreter був Python **3.11.9** у source host. Ця проба не активувала installed native supplement і не встановлювала фінальний застосунок. **Full b0/current installation, desktop playback, NVDA, listening, speaker similarity та native-language quality — NOT_RUN** у цій квитанції. Попередні приватні product6d receipts стосуються Linux; вони не підмінюють цей новий Windows результат.
