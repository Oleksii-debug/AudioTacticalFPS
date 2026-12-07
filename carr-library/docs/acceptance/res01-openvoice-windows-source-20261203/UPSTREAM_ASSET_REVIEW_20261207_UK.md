# RES-01 — незалежна звірка походження трьох ONNX (2026-12-07)

**DONE** лише для відповідності публічних Git LFS pointers історичній квитанції та перевірки оприлюднених умов. Не є новим inference або допуском до поставки.

- Робочий source HEAD: `f4b9ef479e87879c2d41a16c4b617d6a2f2fd5b7`.
- Джерело порівняння: [qualification-summary.json](qualification-summary.json), Git blob `b4b5f9f93f3713f0bc4a535d2082df546da4c931`; фактичний Windows source `c0bfd771de73bd113e899069323fc66914475e09`, run [47031186306](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47031186306).
- Незалежно прочитані публічні трирядкові LFS pointers: не Xet storage hash, а саме oid sha256 і size. JavaScript порівняв усі шість полів із JSON: **6/6 PASS**.

| Артефакт | SHA-256 у pointer та квитанції | Байти в обох |
|---|---|---:|
| [tone_converter_q8.onnx](https://huggingface.co/voiceclonnx/openvoice-v2/raw/main/tone_converter_q8.onnx) | `54ea73764c46cdbb74af2124e30cce42007045f1f5a60bd7520472f155eb6f4c` | 40804625 |
| [tone_ref_encoder_q8.onnx](https://huggingface.co/voiceclonnx/openvoice-v2/raw/main/tone_ref_encoder_q8.onnx) | `8e46097e46a68a2137acf105b58bc67cf686ec0d811c1c45ada28557a608c0e3` | 2315304 |
| [uk_UA-ukrainian_tts-medium.onnx](https://huggingface.co/rhasspy/piper-voices/raw/0f820d155f56c1eff931a0089e248431b2194181/uk/uk_UA/ukrainian_tts/medium/uk_UA-ukrainian_tts-medium.onnx) | `7920419ac5f6fd8b6450520f24b52ed5a319cb53dd018fbcd71c9e079cbac84f` | 76735663 |

Обидві сторінки файлів OpenVoice на main вказують останню зміну `34d010c`, а [commit](https://huggingface.co/voiceclonnx/openvoice-v2/commit/34d010c192c97f763207f488f6057fd07fee42ad) відповідає повній ревізії квитанції, даті 11.06.2026 та експорту наявної архітектури. Запити raw із цією точною ревізією не повернули вміст у доступному засобі перегляду; перевірено raw/main і зв’язок зі сторінками файлів. Не змінювати production pin на main. Piper pointer прочитано з точної ревізії `0f820d155f56c1eff931a0089e248431b2194181`.

## Права та мовні межі

- [Вихідний OpenVoice V2](https://huggingface.co/myshell-ai/OpenVoiceV2) і [ліцензія upstream](https://github.com/myshell-ai/OpenVoice/blob/main/LICENSE): MIT, автор прямо дозволяє комерційне використання. ONNX repository metadata і export commit також заявляють MIT. Це доказ оприлюднених умов трьох джерел, не остаточний висновок щодо всіх залежностей або прав на голоси. Української немає в шести нативних мовах upstream; українська тут забезпечується окремим Piper carrier, а перенесення тембру потребує окремого приймання.
- [Piper model card](https://huggingface.co/rhasspy/piper-voices/blob/main/uk/uk_UA/ukrainian_tts/medium/MODEL_CARD): CC0 для набору даних, три мовці, 22050 Гц, навчання з нуля; репозиторій моделей позначено MIT. Картка точної історичної ревізії не була доступна через засіб перегляду. Не переносити MIT моделі на виконуваний Piper або залежності. Зафіксувати окремо умови точного runtime, конфігурації та матеріалу.
- [OmniVoice model card](https://huggingface.co/k2-fsa/OmniVoice#license): Apache-2.0 для коду, CC BY-NC для опублікованих pretrained weights. Це обмеження не зникає від GGUF-квантизації або LoRA. Не дозволяти комерційний маршрут без незалежного підтвердження прав на точні активи чи альтернативного дозволеного pack. Поточна політика personal_noncommercial залишається.

## Межі цього результату

Фізичні ONNX/GGUF/DLL байти не завантажувались; SHA-256 локальних моделей не обчислювався. Новий inference, ASR, слухова якість, схожість тембру, NVDA, LoRA, повний source suite та інсталяція: **NOT_RUN**. Приватні матеріали не копіювалися. Ніяких змін runtime, ліцензійних прапорів, пакування або активів. Відкриті завдання: точна кваліфікація двомовного OpenVoice на актуальній ревізії; збирання notice/точних залежностей для RES-14; незалежна слухова оцінка.
