# RES-05: приймання контрольних точок ACE-Step і потоку 44,1 кГц

Дата: 2026-12-02. База: da50068fbbff86d7f911232bb02f32bee3c319e2.
Попередній PR #1321 прийнято: 3309 PASS, 23 SKIP, 0 FAIL, точний запуск https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46974771435; merge d5079293b63a4120eb74df5d2567b8bf7e2088d3.

## Контрольні точки
Раніше ACE-Step не мав ревізії ідентичності після посилення квитанцій #273, на відміну від MusicGen. Вузька зміна music.py додає acestep_receipt_revision=1 тільки для ACE-Step; старі контрольні точки не видаляються. Музичні ревізії інших рушіїв не змінено. Вихідний blob f82e7d5d9faf0e66f1ce9e7a856697d7cdcb9ad9; новий f94ab4b71aee2a040a6b71dcb285deeb5b432602.
Локальна перевірка точного префікса _render_music_bound до обробки фрагментів (контрольований маніфест і runner, справжні файли state/WAV): baseline 2 FAIL / 6 PASS, candidate 8 PASS. Додано інтеграційні регресії відсутньої та нульової ревізії у наявний test_res05_neural_checkpoint_revision.py. Повний інтеграційний тест нового кандидата NOT_RUN на момент цього запису. Два наявні тести #273 (duration, real_conversion) додано до CI; це не реальний нейронний інференс.

## Реальний інструментальний рендер
Використано попередній перевірений компонентний harness із тим самим вихідним blob music.py f82e7d5d9faf0e66f1ce9e7a856697d7cdcb9ad9. Нативний FluidSynth 2.4.4, FFmpeg 7.1.5, TimGM6mb. Блокування мережевих системних викликів seccomp. Не є повним тестом render_music.
- 1200,125 с (запит), 52 925 512 моно PCM16 семплів, 44 100 Гц, 30,125 BPM, 38 фрагментів.
- 24,358839 с генерації; 49,27× реального часу; 105 851 068 байтів WAV.
- −54,4 LUFS, −38,5 dBTP; пік 389/32768.
- Максимальний RSS дочірнього процесу 35 320 KiB; основного 214 220 KiB; вимірювання 36 204 KiB.
- PCM SHA256 b9a5941794b75083176ba16e23157ad2bfb0b062207495401b5cf14b1c959538.
- WAV SHA256 72c523733404515f59094bf2e5d56aa7bc9d723f670d404c089bd94c9a5226ca.
- SHA256 SoundFont c5378b62028c920cb11e4803327983fee2f2cdff5dc89c708e39da417e51c854.

Немає підтверджених локальних ваг ACE-Step/MusicGen, нативного Windows FluidSynth, оцінки слухом, фактичного NVDA, приймання прав на поширення або фінальної компіляції. NOT_RUN. Не підміняти ці перевірки синтетичними тестами.

## Повторна звірка 2026-12-03
Точний push CI #1338 завершено: https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/46984693818, SHA 371aea719aae72ed3dc56657b4cd962b7c3a32ac. Linux 1040 + 636 + 12 PASS, 2 SKIP; Windows 1039 + 618 PASS, 21 SKIP. Загалом 3345 PASS / 0 FAIL / 23 SKIP, три jobs success. Це виконання вихідного коду, а не інференс ACE-Step.
Свіжий HEAD e2ab9c6fde73e721912a3d035a1a5a1fe83a5f65 розійшовся на 24 коміти зі змінами суміжних audio/engines.py, UI і тестів. Тому перенесено без змін перевірені blobs music.py та test_res05_neural_checkpoint_revision.py у нову гілку; повне повторне CI необхідне, старі результати не успадковуються як перевірка нового дерева. Нативний Windows FluidSynth, ACE-Step/MusicGen, NVDA та слухова оцінка NOT_RUN.
