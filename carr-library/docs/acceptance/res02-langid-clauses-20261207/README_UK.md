# RES-02 — отримання кваліфікації LangID (2026-12-07)

**DONE — незалежна звірка первинних доказів та exact-blob receiving; не новий інференс.**

База отримання: `97d082bbbf256647fe31774977560ad58e9a8603`. Донор [PR №3015](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/3015), head `c900b3d4521a8dc686856b607adc91702cce92f0`; точний перевірений source `16da9eba204c190be8fd6d148c7516d0ab14ae33`, [Windows run 47798955075 / job 146559773351](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47798955075/job/146559773351).

- Production routing blob `057a60408e5db5866cab2f5ade37e90b6f079bc1` однаковий у базі отримання, старій базі та донорі.
- Попередній probe blob `e6976f8371b65a835a08664f7ac6bd29d55e7f16` збігається з preimage донора; отримано без редагування перевірений probe `a57dc8fdc4c5ec7b82d9a7a77f36150b910102dd`.
- Незмінений [машинний запис](acceptance.json) `c20a771d1d9c3ba8b6d433664324ac7495831165` зіставлено з первинним журналом: 159 рядків PASS, з них 158 перевірок і один фінальний маркер; усі частоти міток збігаються, усі 10 JSON-записів збігаються точно. Job завершився success.
- API артефактів підтвердив ID 16049362838, 3050 байтів, SHA-256 `d4d2acd47ceb348be337ce03f175c4f0d7d7250dc937c24d3e03c14b88ad5da5`, не прострочений на момент перевірки; ZIP побайтно не завантажувався.

Історична команда: `python -B carr-library/scripts/res02_langid_real_probe.py` після встановлення окремого тестового профілю LangID 1.1.6 / NumPy 2.3.5. Новий receiving source не запускався: локальний checkout недоступний (DNS GitHub), LangID відсутній. Не переносити verdict на повну залежність FULL, live controller, SAPI 4/5, Piper, OmniVoice, слухову якість, NVDA, фізичну клавіатуру, збірку чи інсталяцію. Усі ці нові перевірки NOT_RUN. Жодних виробничих змін, нового workflow чи приватних даних.
