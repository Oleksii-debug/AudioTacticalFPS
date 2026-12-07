# RES-01 — незалежна звірка фізичного комплекту OmniVoice (07.12.2026)

**DONE:** контроль доказів фізичного CPU/AVX2-комплекту і чинного селектора. Не приймання всього V3-C/U.

Перевірений продуктовий HEAD `153e7f95ea769143bbdc49e02a3041baa60eddf5`; `audio/kx47_omnivoice.py` Git blob `6dce0ef69b9b3026c2dedc9c2029134d0f78d96b`. Відтворено точну проєкцію констант і _runtime_spec (рядки 22–41, 354–379), canonical JSON digest з audio/models.py, стандартна бібліотека Python; без імпорту повного продукту, без моделей. Локальний аудит двох оригінальних ZIP: **28 PASS / 0 FAIL**, окремо від CI.

## Первинні докази

- [CPU physical-only run 47229681347, job 144693154049](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47229681347/job/144693154049), точне джерело `d98f97352953f861046a07c38ddb73c5c3847cd9`, product tree `29f71db68872dd676641a74f5ed5a0648fd9990b`. Завершено всі кроки, включно з фізичним product runtime inventory. [Архів 15785729290](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47229681347/artifacts/15785729290), SHA-256 `6c19b709337ca61ca991620b387134635f3f0f013ccc566ca9aa2d09a24d3ebb`. Початковий [run 47229069235](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47229069235) залишився FAIL через відсутній каталог, хоча обидві GGUF уже пройшли хешування. Діагностичний PR #1797 НЕ зливати.
- [AVX2 production run 47770547256](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47770547256), source `4ad3d0e2915a1c153f102955f4e0c5bb8fbeed11`; [архів 16038663725](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47770547256/artifacts/16038663725), SHA-256 `fe0b0c4cf960b27e2414555b6d43a83f34530b242c252b279c6619e2926702f9`. Обидва архіви завантажено, незалежно перевірено SHA-256, CRC, унікальність імен та наявність потрібних JSON.

## Фізичні байти на попередніх Windows-раннерах

Обидва незалежні комплекти містять однакові loader, мовний каталог та дві ваги з ревізії Serveurperso/OmniVoice-GGUF `361609388ae572a820d085185bbbe2a2aac4b30e`.

| Компонент | SHA-256 | Байти, якщо в квитанції |
|---|---|---:|
| base Q4_K_M GGUF | 4836ba5affcb83c04d08b3e96b6e48ac839947ee3864188739807b68e0e159c6 | 407485216 |
| tokenizer Q4_K_M GGUF | 988fc32bc699bce361c44e9af8383be9811960441f293eb5ab4ec6bf6386378d | 252474112 |
| unified_model.py | cbb8c5bcaab838b5a53c6a2662e81e19be71b93149e2302d83bb24a40fe311dc | |
| omnivoice_languages.tsv | 0dd1fe85553a32c7b303740065186e64941ea7571ad49c2708ca8c0aaa603a27 | |
| CPU libomnivoice.dll | b119b3335bb17a4d16971ccf6165e32b7981a7f3f01b6a44210817d4c7765665 | |
| AVX2 libomnivoice.dll | 6b230d7dcdcbcb2cbef01bd340a62d544c4a17a40d91be35be07036db9a15f65 | |
| AVX2 capability.exe | 653ffbfbf3b43dbb613a7483a149707642fd10c335333ddf6d2b2da95773849e | |

CPU 5/5 та AVX2 6/6 точних шляхів/пінів дорівнюють картам поточного селектора. Незалежний canonical SHA-256 (UTF-8 JSON, sorted keys, ensure_ascii=False, separators=(',', ':'), allow_nan=False):
- CPU `2f0feb7261706e53695b8862ab85992586008597077c9e15861dd4be2191c570`
- AVX2 `e49a8fac70765600f5c8dc2765c74110ae302061a13ec0db19e62ba9dc061a8a`

Проєкція поточного _runtime_spec('CPU', runtime_sha=...) повернула відповідний комплект і повну карту без заміни пакета. Для кожного комплекту окремо змінено хеш loader і повторно обчислено digest — обидва невідомі runtime identity відхилено; CPU/AVX2 identity при device='Vulkan0' також відхилено. Це перевірка контракту селектора, не фізична підміна файлів на новому HEAD.

## Межі реального синтезу

Обидві physical-runtime квитанції: однакові 646 унікальних заявлених кодів, rendered_languages=[] та inference=NOT_RUN. У AVX2 архіві окрема acceptance.json, preflight.json та physical-runtime.json збігаються за джерелом, повним набором пінів, runtime і interpreter SHA. Незалежний ASR JSON містить точний SHA acceptance.json і worker-variant.json; обидва повторно обчислені. Синтетичний англомовний референс, фактичний рендер en/uk; 200 символів/16 кроків, worker не модифікований. Повторне відкриття, переривання та exact replay із нульовими викликами підтверджено квитанцією. Це історична технічна можливість, не підтвердження тембру або української розбірливості.

**NOT_RUN у цьому аудиті:** нова фізична перевірка на актуальному HEAD, Vulkan DLL, повний продуктовий pytest, новий інференс, слухове приймання, LoRA, NVDA. Ваги CC-BY-NC-4.0; комерційний допуск не надано. Не завантажено приватних голосів, не додано моделей до репозиторію, не збирали й не інсталювали продукт.

Відтворення: завантажити два названі ZIP через GitHub Actions; SHA і CRC перевірити hashlib/zipfile. Порівняти physical-runtime.json:runtime_hashes із _runtime_spec на точному HEAD, повторно обчислити digest; public-weight-hashes.json зіставити з обома GGUF; перевірити raw SHA-256 acceptance.json та worker-variant.json проти independent-asr.json. Потім окремо запускати штатний scripts/res01_omnivoice_acceptance.py на локальному дозволеному комплекті, не змішуючи ці два рівні доказів.
