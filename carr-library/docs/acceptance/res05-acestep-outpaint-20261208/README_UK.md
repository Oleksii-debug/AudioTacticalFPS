# RES-05: право продовження ACE-Step через outpainting — source-кваліфікація 8 грудня 2026

**DONE** лише для двох точних upstream функцій і арифметики обмеженого вікна. **NOT_RUN**: фактична VAE/DiT інференція, якість музичного продовження, довга нейронна композиція, Windows, NVDA. Це не нова production можливість.

## Точний контракт

Продукт `f17306d20d96f73027bed3bbc5d5583dd28d004b`: поточний `audio/music.py` створює незалежні ACE-Step text2music частини; тільки MusicGen використовує hash-bound parent context. Базова гілка цього evidence PR: `ef1e856ff902c804311850ee054738289ba7b5c4`.

Upstream pin: [ca1e85fe9430179831e6bc6be790c332190a3866](https://github.com/ACE-Music/ACE-Step-1.5/tree/ca1e85fe9430179831e6bc6be790c332190a3866).

- [README, DiT матриця](https://github.com/ACE-Music/ACE-Step-1.5/blob/ca1e85fe9430179831e6bc6be790c332190a3866/README.md#L258-L263): Turbo підтримує repaint, але не complete. reference_audio — стиль, не гарантоване продовження.
- [inference.py L837–889](https://github.com/ACE-Music/ACE-Step-1.5/blob/ca1e85fe9430179831e6bc6be790c332190a3866/acestep/inference.py#L837-L889): звичайний text2music не передає src_audio; repaint передає межі, а duration для нього не є керуванням довжиною.
- [padding_utils.py L37–60](https://github.com/ACE-Music/ACE-Step-1.5/blob/ca1e85fe9430179831e6bc6be790c332190a3866/acestep/core/generation/handler/padding_utils.py#L37-L60): точний код підтримує праве outpainting за repainting_end поза довжиною джерела.
- [conditioning_masks.py L48–105](https://github.com/ACE-Music/ACE-Step-1.5/blob/ca1e85fe9430179831e6bc6be790c332190a3866/acestep/core/generation/handler/conditioning_masks.py#L48-L105): явна маска позначає генерацію нової області, зберігає source latent попередньої області. У цьому тесті latent синтетичний, не VAE.

## Відтворення

Виконано з Python 3.13, Torch 2.10.0+cpu, двома потоками, без завантаження моделей. Візьміть два файли з точного reviewed checkout: `acestep/core/generation/handler/padding_utils.py` і `conditioning_masks.py`. Сценарій перед виконанням звіряє обидва Git blob SHA; локальні копії не поширюються у цьому PR. Потрібні Torch і loguru у дозволеному середовищі.

```bash
python -B carr-library/scripts/probe_res05_acestep_outpaint.py --upstream-dir /path/to/ACE-Step-1.5/acestep/core/generation/handler --report /path/to/report.json
```

[Первинний JSON](report.json), сценарій [probe_res05_acestep_outpaint.py](../../../scripts/probe_res05_acestep_outpaint.py). Blob сценарію `08380bc64e01ac9e6de6ad08a90e7809a70e0d8e`; звіт `6b5e67ab0fd87006a5483a43b0847dee97eeb4bc`.

## Результат

- Дефект відтворено у точному upstream: 5 секунд context + кінець 10,04 с дає 481919 замість 481920 PCM frames, а end latent index 250 замість 251.
- Перебрано 2751 межу 10–120 с: пряме перетворення float дає 251 невідповідність. Запропонований caller-план з цілими 1920-frame latent cells і мінімальним `math.nextafter` дає 2751/2751 точних меж.
- 12/12 виконань реальних upstream padding + mask функцій із Torch: новий матеріал від 1 PCM frame до 115 с; перевірено незмінність джерела, повну довжину вікна, нульову padded область, явну маску та збереження перших 125 latent cells.
- 5/5 неправильних caller requests відхилено. Час тензорних/арифметичних перевірок 0,176 с, process peak RSS 379780 KiB (Linux, включно з runtime).
- Поки що це перевірка geometry/conditioning, а не музична якість. Підготовчі функції не викликали модель.

## Наступний production gate

1. Окремий opt-in режим з новою recipe/cache revision, без зміни попередніх незалежних ACE-Step jobs; перевірити обмеження 5 секунд context + до 115 секунд new material, мінімальне upstream вікно 10 секунд, короткий хвіст. Для інших sample rates точну геометрію перевірити окремо.
2. Повторно використати наявний parent-hash snapshot, float-only transport, cancel/disk admission, output peak guard та sample-accurate crop; не перезаписувати прийняті частини. Включити parent_sha256 у direct resume, production cache і provenance, перевірити заміну батьківського файла й ваг.
3. Реальний двовіконний тест на exact Turbo assets і 48 kHz: перша генерація, друга repaint з явною маскою, відсікання context лише з нового результату, збереження прийнятого батьківського PCM. Потім незалежні слухові сценарії; параметр repaint не є доказом музичної безперервності сам по собі.

Не вмикати режим за замовчуванням і не називати source PASS моделлю, яка генерує багатогодинну безперервну музику. Поточний independent-chunk режим не змінено.
