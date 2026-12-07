# RES-14 — отримання семи виправлень зовнішнього maintenance host

- Робоче джерело: [c6e8598742e735d2f069ac6e7a920f788efe8b3e] (https://github.com/Oleksii-debug/AudioTacticalFPS/commit/c6e8598742e735d2f069ac6e7a920f788efe8b3e).
- Канонічна база: [c03bda07538abcb40fefd5f7d52c33bffacfab98](https://github.com/Oleksii-debug/AudioTacticalFPS/commit/c03bda07538abcb40fefd5f7d52c33bffacfab98), наступник злитого #2227; #2204 більше не є поточним власником поставки.
- Окремий receiving-коміт: [75305665c366f9429c6c856e90ec1f6fe1dcce79](https://github.com/Oleksii-debug/AudioTacticalFPS/commit/75305665c366f9429c6c856e90ec1f6fe1dcce79), дерево `1b1e210bb676c00099d5c6ab9a599117d9ff3487`.
- Донори: #2820, #2843, #2874, #2909, #2935, #2965, #2988. #2620 вже отримано через #2227.

## Збереження канонічного продукту

GitHub compare підтверджує рівно три змінені файли, один коміт, нуль відставання від зафіксованої бази. `managed_update.py` і `test_managed_maintenance_host.py` отримують точні перевірені донорські blobs; усі 316 рядків канонічного тесту збережені. `maintenance.py` отримує рівно вісім доданих рядків у двох існуючих функціях, жодного видалення. Канонічний allowlist публічних CLI діагностик і exit status залишаються побайтно незмінними. Решта дерева (включно з workflow, lock, SBOM, інструкціями і релізними доказами) незмінна.

## Приймання

Окремий PR запускає лише source qualification на фіксованому receiving SHA, а не поточному handoff чи PR merge SHA. Повторно використано строгі лічильники privacy і maintenance, додано повні модулі канонічного standalone maintenance, ownership, real TUF roles і populated recovery. Не встановлювати застосунок і не збирати остаточний комплект. Права поширення, виробниче підписування, нативний update/rollback і installed/NVDA цією дією не приймаються. Результати на момент створення: NOT_RUN; злиття в канонічну гілку лише після актуальної незалежної кваліфікації та перевірки HEAD.
