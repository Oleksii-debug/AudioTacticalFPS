# Історична нативна кваліфікація

Цей пакет зберігає докази лише для точного історичного commit, указаного в `qualification.json` та `source.json`. Результат не переноситься на поточний owner candidate `c388f18d696a0653a376fbe2006271344c01be58`.

`run.json`, `jobs.json` та `artifacts.json` — прочитані метадані GitHub API, серіалізовані як UTF-8 JSON. `artifact-readback.json` містить SHA-256 кожного члена оригінального evidence ZIP. Його розмір і SHA-256 перевірено за API, усі ZIP CRC перевірено. Оригінальний ZIP збережено в scratch; його байти навмисно не дублюються в цьому commit-ready пакеті. Великий installable candidate не завантажувався.

`selected-native-and-junit.tar.gz` містить точні незмінені байти вибраних нативних/installer receipts та JUnit XML. Часи і власники TAR та gzip-заголовок детерміновані; `selected-member-index.json` фіксує вибір, розміри, SHA-256 кожного початкового члена та контрольний розмір/SHA-256 TAR. Після пакування перевірено зворотне відновлення кожного байта. Оригінальні skipped/NOT_RUN та обмеження якості моделей, NVDA, фізичних пристроїв, підпису й доступу збережені.
