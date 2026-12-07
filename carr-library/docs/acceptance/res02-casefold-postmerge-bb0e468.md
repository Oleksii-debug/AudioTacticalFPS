# RES-02 — приймання точного casefold скорочень

DONE: PR #2923, merge `bb0e468c6ee57f3c19fdde5fccc7a51a748237de`. Три змінені блоби ідентичні перевіреному донору `91b538a21d07cab9dc9f7a6bdb23fcb687b1f9c7`: `ca53497c01cba7b7c298e68d3043ebf32a6073a0`, `235d14054e94957311927c37b733063840bef611`, `83249093153cb4f34fa0d2583e9ea036c26fd6ae`.

[Первинний Windows job](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47741710498/job/146374153003): 5225 унікальних PASS у 91 модулі, нуль FAIL/SKIP, 378 normalization, 153 utterance boundaries, усі 14 нових сценаріїв. Native live reader 32, реальний SAPI5 Microsoft David Desktop en-US 59988 frames / 24000 Hz, Flite resume PASS. Повторні модулі не підсумовувалися. Приймання донорського коду не підміняє приймання інтегрованого дерева.

Новий postmerge source gate: NOT_RUN до фактичного завершення. Фізичні клавіші, NVDA, слухова якість і справжній встановлений SAPI4: NOT_RUN. Фінальна збірка та інсталяція не виконані.
