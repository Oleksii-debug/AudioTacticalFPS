# Рольові пресети просторової подачі / Spatial role presets

These three files are editable examples of the existing `carr-role-effect-preset/1` format. No model, asset, executable, network or new DSP engine is required. They are not acoustic room simulation or a measured physical distance.

- `close-voice.json`: 80 Hz high-pass, +2 dB low shelf at 180 Hz, +3 dB presence EQ at 2200 Hz.
- `distant-voice.json`: 100 Hz high-pass, 2600 Hz low-pass, −9 dB gain, four existing reverb reflections (40 ms base delay, decay 0.4, mix 0.35). The role may grow a short tail; review its measured timeline.
- `telephone-voice.json`: two 300 Hz high-pass and two 3400 Hz low-pass stages. This is a band-limited voice effect, not a telephone codec/network simulation.

## Use / Використання

Збережіть вибраний JSON локально. У структурованому сценарії відкрийте редактор ланцюгів ефектів ролей і майстра (Role and master effect chains), виберіть конкретну роль, завантажте JSON через Load preset, перегляньте параметри, натисніть Apply loaded preset, потім Apply chain changes. Це **заміна** ланцюга обраної ролі, не додавання до чинних ефектів. Не вибирайте майстер для зміни тільки одного голосу. Клавіатурою можна перейти між наявними елементами за допомогою Tab і активувати вибрану кнопку. За необхідності відредагуйте, обійдіть або видаліть окремі ефекти. Збережіть сценарій, повторно відкрийте та перевірте параметри. Оцініть результат на слух на власному дозволеному записі перед фінальним випуском.

These are separately loadable repository assets, not built-in menu items or a claim that the final installer includes them. At all seven supported project sample rates their frequencies are below Nyquist. The source regression checks the actual loader, role/draft isolation and FFmpeg signal response.

## Component measurements

Linux FFmpeg 7.1.5, 2026-12-02, handoff base `ebae42e8af6c9396f32e48bf8732b662bfe62b8e`. Isolated native graphs using the current compiler's selected filter strings, at 8, 16, 22.05, 24, 44.1, 48 and 96 kHz: 21 preset/rate combinations, each with a two-second four-tone input and a separate impulse; seven dry tone references (49 native invocations total). At 48 kHz, measured amplitude changes relative to dry:

| Preset | 150 Hz | 1000 Hz | 2200 Hz | 3700 Hz |
|---|---:|---:|---:|---:|
| Close | +1.327 dB | +0.706 dB | +2.994 dB | +1.334 dB |
| Distant | −11.687 dB | −10.592 dB | −12.203 dB | −17.366 dB |
| Telephone | −24.614 dB | −0.131 dB | −1.358 dB | −7.679 dB |

Distant impulse first reflection measured after 40 ms; at 48 kHz the direct peak is 329 PCM16 units and the first reflected peak 46. Two-second tone output is 101971 frames (tail included), versus 96000 for dry/close/telephone. This is component DSP only, not source-package execution or a listening evaluation. Source CI, physical playback, recording, and actual NVDA speech remain separately qualified.

From `carr-library/`: `python -m pytest -q tests/audio/test_res04_spatial_presets.py`.

Built-in access: open the existing role and master effect chains, choose **Preview built-in preset**, select a voice preset, review the numeric chain, then **Apply loaded preset** and **Apply chain changes**. Cancelling either modal does not commit the draft. The original JSON files remain available for manual import/export.
