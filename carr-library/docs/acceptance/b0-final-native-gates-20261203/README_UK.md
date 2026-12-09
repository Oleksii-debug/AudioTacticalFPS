# Фактичні завершені компоненти frozen b0 у Windows і Linux

## Завершений обсяг

Ці результати прив’язані до application source `b0a14fea4058672f2db1ae34dd012afae2da11de`, tree `fbce7213a65d99369779f4a046e2edcf5efa78fd`. Root окремо прочитав фактичні журнали й метадані всіх п’яти успішних jobs. Первинні декодовані GitHub-журнали збережені повністю; кожен текст повторно прочитаний із Git і точно звірений. [Машинний розбір](acceptance.json) називає кожний модуль, окремий результат та original Git blob. Це не відтворені JUnit-файли.

| Статус | Фактичне виконання | Доказ і межа |
|---|---|---|
| DONE | Windows, встановлений source-bound wheel і 55-pin profile: 13 source та окремо ті самі 13 installed boundary cases; три справжні EPUB 3.3 без errors/warnings через EPUBCheck 5.3.0; навмисно зіпсований EPUB відхилено. Для трьох DAISY-публікацій перевірено чотири XML/HTML/SMIL документи офіційними offline DTD, invalid XHTML відхилено | [Run 47045563172](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47045563172), job 144044344487. Аудіо — synthetic PCM через справжній production renderer/FFmpeg; сторонні читалки, повна DAISY-сумісність, NVDA і якість голосу цим не приймалися |
| DONE | Trust client: ті самі 11 обов’язкових suites / 225 випадків окремо на Windows та Linux, без fail/skip. Windows додатково виконав один справжній Credential Manager round trip і десять installed native status/terms/consent checks | [Run 47045563183](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47045563183), jobs 144044344048 і 144044344471. Криптографія реальна, authority fixtures синтетичні; production publisher/installer-signing не налаштовані |
| DONE | HTTPS/TUF: сім source suites / 246 випадків і окремо 24 справжні TLS loopback cases на кожній платформі, без fail/skip. Точні метадані, довжини, hashes, roles, review binding, timeout/recovery та незмінні target identities перевірено | [Run 47045561266](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47045561266), jobs 144044338102 і 144044338420. Синтетичні credentials і numeric loopback; зовнішні paid API та production update repository не запускались |

Кількості source, installed і різних платформ наведені окремо; тести, що перетинаються між workflow, не додаються до нового загального числа. Установка перевірених компонентів із source wheel не замінює повне приймання переданих ZIP на CPython 3.11.18. Інтегрована Windows-інсталяція, actual NVDA, кероване оновлення і решта напрямів мають власні поточні запуски.
