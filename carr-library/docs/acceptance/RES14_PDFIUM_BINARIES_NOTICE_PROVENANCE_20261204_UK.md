# RES-14 — точне відтворення повідомлення pdfium-binaries.txt, 2026-12-04

**DONE (лише походження байтів одного повідомлення).** У попередньому незалежному прийманні [#2036](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/2036) підтверджено 18/19 повідомлень. Тепер 19/19 мають доказ відповідності точному вихідному тексту або архіву постачальника. Це не приймання прав на поставку.

База продукту: `bfef43156702b1755fbaa63b80df2c6fee514acf`. Попередній точний діагностичний кандидат: `610530611fe7468ada9fd3cee5bc78d4ed3b081b`, [run 47364672128](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47364672128), artifact 15854314600, SHA-256 `491d056d6ec32ecb567857f7141928d9784395f44bd3d1ca6049e8d63b43f210`. Wheel 5.13.0 SHA-256 `47dcca2a8d507b5fd24f94c3c9d48fb379430f097bc20f01beff6c963ffbcedb`.

## Джерела, отримані в base64 через GitHub

| Джерело | Git blob SHA-1 | SHA-256 |
| --- | --- | --- |
| [pdfium-binaries LICENSE](https://github.com/bblanchon/pdfium-binaries/blob/b9132659ca171211a8b7a996e0e4df2d317961ad0/LICENSE), revision із перевіреної раніше атестації | `6c5b763ff1ae65dbf43b2fc4a9d7fca53ed93216` | `493abc10084b58f97dce3fac1654624e1a25788f17180fe8925786c266cd2416` |
| [pypdfium2 BUILD_LICENSES/pdfium-binaries.txt](https://github.com/pypdfium2-team/pypdfium2/blob/a4659102e4c258ee18c661232c0f9763f6c85ad0/BUILD_LICENSES/pdfium-binaries.txt), revision 5.13.0 | `f0c5a25c8c215e647b776e8fb4498a36da326493` | `18f922f766364a25a6327e7b1b8287d7c36cf8bbea80767d014fb453e2fe4a50` |

Заміна всіх LF на CRLF в адаптерному документі не збігається. Перевірено 1024 комбінації двох дат і закінчень дев'яти рядків. Є точне відтворення: оригінальний LICENSE з датою 2014–2025 і CRLF, після якого додано суфікс адаптера з LF. Вихідний адаптерний файл містить дату 2014–2026. Його суфікс одержано відніманням перевіреного префікса, а не ручним виправленням юридичних текстів.

## Відтворення

Збережи сирі байти двох закріплених Git blobs як distributor-LICENSE і adapter-pdfium-binaries.txt (без нормалізації закінчень рядків). Виконай Python 3.11+:

```python
from hashlib import sha1, sha256
from pathlib import Path

def blob(data):
    return sha1(b"blob " + str(len(data)).encode("ascii") + b"\0" + data).hexdigest()

d = Path("distributor-LICENSE").read_bytes()
a = Path("adapter-pdfium-binaries.txt").read_bytes()
assert blob(d) == "6c5b763ff1ae65dbf43b2fc4a9d7fca53ed93216"
assert blob(a) == "f0c5a25c8c215e647b776e8fb4498a36da326493"
prefix = d.replace(b"2014-2025", b"2014-2026", 1)
assert a.startswith(prefix)
out = d.replace(b"\n", b"\r\n") + a[len(prefix):]
assert len(out) == 1184
assert sha256(out).hexdigest() == "8854f4388f1ca13b3ad9baa42e95f5546b4c0b17109c159256d3eca7be39b09b"
```

Локально: 5/5 тестів PASS (точний результат, змінений distributor, змінений adapter, замінений рік, змінені закінчення рядків). Контрольні сума та довжина збігаються з незалежно збереженим попереднім CI-звітом для `pypdfium2-5.13.0.dist-info/licenses/data/windows_x64/BUILD_LICENSES/pdfium-binaries.txt`.

## Межі приймання

- DONE: ідентифікація джерел повідомлення та точне відтворення його SHA-256/1184 байтів.
- NOT_RUN: повторне завантаження wheel у цьому прогоні; зіставлено з попереднім прийнятим CI-звітом, не з новим завантаженням.
- NOT_ESTABLISHED: повна множина вихідних ревізій PDFium і нативних залежностей, остаточна ліцензійна класифікація всього wheel і право розповсюдження. [Upstream #242](https://github.com/bblanchon/pdfium-binaries/issues/242) залишається окремим питанням щодо матеріалів складання.
- Оригінальні ліцензії, lock/SBOM, виробничий код та правила допуску не змінюються. Цей доказ не усуває інших блокерів поставки.
