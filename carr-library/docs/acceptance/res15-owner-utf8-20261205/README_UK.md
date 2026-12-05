# DONE — виправлення кодування фінальної Windows-перевірки

На точному source `417864f6ea4e5a2dc679f05ca9179f45a6013211` виправлено лише явне UTF-8 кодування двох тестових subprocess captures. Виробничий код, усі 70 тестів, 191 assertion AST, Unicode-шляхи та часові межі збережено.

Справжній Windows run [47566440968](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47566440968), job `145819152733`: **70 PASS, 0 FAIL/ERROR/SKIP** на CPython3.11.9, CP1252, `utf8_mode=0`. Ті самі 70 class/method IDs звірено із JUnit;95 subtests не додаються до70. Оригінальну помилку byte0x81 відтворено перед виправленою пробою.

`original-artifact.zip` — точні21,079bytes артефакту15951804355; повний архів незалежно перечитано, SHA256 перевірено, усі13 members і70JUnit identities звірено. `original-job.log` зберігає повний первинний журнал; `independent-review.json` задає точні межі. Попередній owner run47557165886 лишається FAIL; це приймання не підміняє повторну встановлену перевірку цілого продукту та фінальний ZIP. Діагностичний workflow не переноситься до продукту.
