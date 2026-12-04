# RES-14 — PDFium 5.13.0 / 7999: проміжний доказ 2026-12-04

Базовий HEAD: `fb2dd3a6b056e3e820ac829fc43c9e3308fda571`.
Ця гілка діагностична, **не зливати**. Без зміни runtime, SBOM, lock, підпису або дозволу поставки.

## DONE — звірка чинних профілів

Незалежно прочитано два JSON звіти артефакту 15852290041 (run 47353559823, tested-commit 1ce3cee1da202defa55f11b1596c30012c5957f5). Рядки pypdfium2 у core (18 компонентів) та semantic (55 компонентів) ідентичні: wheel 3 885 553 байти, SHA256 47dcca2a8d507b5fd24f94c3c9d48fb379430f097bc20f01beff6c963ffbcedb, 19 із 19 задекларованих повідомлень, усі непорожні/читабельні, немає пропущених. В обох SBOM `licenses: []`; це не дозвіл на поширення.
SHA256 оригінальних JSON:
- core: 2813ac6006c9eb6952f95a4a093d4afc61f918aed8e340d68be51e4d8bd7981a
- semantic: f81089925e3a2569c821d8cea90b1211cca67211a499a4b1763a1d9332107ae1

## DONE — точний upstream notice provenance (11/19)

Оригінальні байти запитані за незмінним [комітом a4659102](https://github.com/pypdfium2-team/pypdfium2/tree/a4659102e4c258ee18c661232c0f9763f6c85ad0) через GitHub contents API в base64. SHA256 обчислено після декодування та, де зазначено, детермінованого перетворення. Контрольна проба SHA256(abc) збіглася. Ціль — SHA256 з оригінального wheel evidence, не назва файлу.

| Файл відносно upstream | Git blob | Перетворення | SHA256 wheel |
|---|---|---|---|
| LICENSES/Apache-2.0.txt | d645695673349e3947e8e5ae42332d0ac3164cd7 | CRLF | 3ddf9be5c28fe27dad143a5dc76eea25222ad1dd68934a047064e56ed2fa40c5 |
| LICENSES/BSD-3-Clause.txt | 7baa27a311ec3d9924a4e2e50451b64d97947656 | CRLF | ad9a9e823df025f42389c1812eae28019f657d1ed7b3a4ebfd5010b0736a0da4 |
| LICENSES/CC-BY-4.0.txt | 49ce653bfc366fab544037dd1db759c9bb4c502b | CRLF | f1b1748301cd4274f46733c218d510929661b4990855de5fc645dacd69c4371c |
| BUILD_LICENSES/abseil.txt | ccd61dcfe3dbcdf77a72794d7794b1e112a39e0b | CRLF | f54fff0b905df5b3464527c652a30e903b172d6dcab4d89b5e6f105d5e4a4603 |
| BUILD_LICENSES/agg23.txt | 3040a2b5347e2a37545ed281bed18d5a289dec42 | exact | c110d3ea2ad77467ce0dcff7d3337e6c8be8049a5103f4b9bd5fd911a77972e5 |
| BUILD_LICENSES/fast_float.txt | 2fb2a37ad7fda521092c8b7b16911176c3f8a81b | CRLF | bf1b57355feca8fce77ee95f48002f8d4789fb71b30ec7599c06cda4901fbb2b |
| BUILD_LICENSES/freetype.txt | bbaba33f47d92ee4ed527582d96aeebf54cdcbb0 | UTF8 → Latin1 | f4b133e25df1f86ad3ffea453aa0e613f0474f34778dbbb3e437e7b2724937d8 |
| BUILD_LICENSES/libjpeg_turbo.ijg | dbf8070cac812bcfd7eb4d407062919f69c777c8 | CRLF | db16a04128171879c60708d171b88d97345a2dd20f9bfc173680a4497c73f704 |
| BUILD_LICENSES/libjpeg_turbo.md | a785258bcdaeb20de639c6a060a7e3d5df17ae8f | CRLF | be2b2b5ab168bce87bc3e31f2a5c5adba4b7f6e9e51d618e958d1d46972ebd95 |
| BUILD_LICENSES/libopenjpeg.txt | 89df544ff5597e1a5e560f33ca0653d54884b2dc | exact | c5ab0890a737c2dfa7ba675036554f6d17741d98629b0c2a145354d00617e6b2 |
| BUILD_LICENSES/libtiff.txt | dc255dec69163021fec18c9d44a9946aa257d8b4 | exact | 92b72ba97e6c2749c2a94bc0ef646b47080217f1e772a482b33cf5a5f98a6506 |

Інші файли не встановлено цим методом: icu, lcms, libpng, pdfium-binaries, pdfium, zlib (SHA mismatch при exact/LF/CRLF); llvm-libc, simdutf (404 на цих шляхах).
Не підмінювати їх приблизним SPDX.

## DONE — прив'язка заявленого upstream asset

Офіційна [attestation 39981495](https://github.com/bblanchon/pdfium-binaries/attestations/39981495) містить exact subject pdfium-win-x64.tgz SHA256 55329d5cb5de8a379a2fc563106492d7f385a1f795d18970922c71f708f9fbb4, build config b9132659ca171211a8b7a996e0e4df2d317961ad, run 31408153081 attempt 2. Сторонній [issue 242](https://github.com/bblanchon/pdfium-binaries/issues/242), відкритий 2026-09-08, повідомляє DLL hash fb898a1f5ace57805834f390407500bdb6ef93eff326a252ad334a8aae809d8e / 7260672 bytes і просить відсутню resolved dependency/build/notice mapping. Стан open, 0 comments під час цього читання. Це вказівка для незалежного тесту, не сам тест DLL. Дистрибуційний workflow commit не є повним матеріальним lock PDFium.

## DONE — синтетичний тест діагностики

`python -m unittest -v test_verify_pdfium.py`: 10 PASS, 0 FAIL, 0 SKIP, 0.006 s. Локальний SHA256 verify_pdfium.py f0907c5511f97977e4db6cd6a956fcb103a250223fac5ed6f10165d65da494cf; test e909850dbf6fd68a55b4eb9e4a0405f0237bacda29974553a78f3b9f39d5c6f6. Git readback blob IDs cfdc6d5b50b0d02b9c8a6f5f1b2405eec4896e94 / 0ff0cec3058364b563ead17a091223d5665d4391 збігаються з git hash-object виконаних файлів.

## NOT_RUN / BLOCKED

- Реальний wheel / tar / DLL: прямий PyPI/GitHub DNS недоступний локально; запущено окремий Actions probe, без інсталяції.
- Attestation: офіційні subject/config прочитані; криптографічне gh verify окремо у probe.
- Повний SBOM/SPDX/права, залежності PDFium та нативна кваліфікація: NOT_ESTABLISHED. Не змінювати license-source marker до точного підтвердження. Власницькі та приватні матеріали не використовувалися.
- Фінальна компіляція, інсталяція, підпис, NVDA, реальний відкат: NOT_RUN згідно з умовами власника.
