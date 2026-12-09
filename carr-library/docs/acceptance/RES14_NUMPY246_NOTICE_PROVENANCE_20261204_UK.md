# RES-14 — походження повідомлень NumPy 2.4.6 (2026-12-04)

## Межі приймання

**DONE**: відповідність 16 різних вихідних ліцензійних документів та трьох додаткових шляхів із тим самим вмістом. **OPEN**: один складений головний документ, точна нативна залежність та права кінцевої поставки. Не є дозволом на розповсюдження, атестацією відтворюваності wheel, інсталяцією або повним прийманням «Резонансу».

База: `807f67025669ebc68d5aa7115e01e141437401cb`. Збережена первинна квитанція [artifact 15822487166](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47297699002/artifacts/15822487166), `core-wheel-evidence.json`: `numpy-2.4.6-cp311-cp311-win_amd64.whl`, 12 608 406 байтів, SHA-256 `1e254a00cdf42b1e4d5b3d68d33af63268d41340d8885df2ab6470f2e1500147`, 17 оголошених шляхів, 20 знайдених повідомлень, 0 відсутніх. SHA-256 архіву первинної квитанції повторно звірено локально з GitHub Actions: `54be68c67bffeb73983e99505bc4a4a82558810f51a5fa1b27edb17e6a4cd45b` (PASS). Повторно звірено актуальні `packaging/windows-cp311.lock` (blob `70203838a49053d37fb3f3edc79bcdf223a40f4b`) і `packaging/windows-sbom.cdx.json` (blob `03aa5cd9b98e8c0e45c885d33d59bb6e7e6447bd`): точна версія та SHA-256 збігаються. Це базовий профіль; не переносити на семантичний NumPy 2.3.5.

Тег `v2.4.6` є анотованим об'єктом `65daff092ee0f3d92f166630d32d6b9c81d99343`, який вказує на [коміт b832a09cf2a169c833dd2371e7c07aa00b293242](https://github.com/numpy/numpy/tree/b832a09cf2a169c833dd2371e7c07aa00b293242). Отримано вихідні файли на точних ревізіях у base64 через GitHub; декодовані байти порівняно з хешами первинної квитанції після перетворення LF на CRLF. Хешування перевірено відомими SHA-256 порожнього вводу й abc; виробничий криптографічний код не змінено. Повторно wheel не завантажувався.

## Точний доказ 16/16 різних документів

Префікс шляху в wheel: `numpy-2.4.6.dist-info/licenses/`. Для джерел NumPy використовується наведений вище коміт; для п'яти gitlink — конкретні ревізії нижче. Усі наведені digest є SHA-256 від CRLF-байтів і збіглися з первинною квитанцією.

| Шлях | SHA-256 |
| --- | --- |
| numpy/_core/include/numpy/libdivide/LICENSE.txt | d544761558b510866c21f7e8a2d5716fca76e0b98117e3b6b86314db7244d150 |
| numpy/_core/src/common/pythoncapi-compat/COPYING | aea41976c720f91bd19725c16916a1ace40eb1ea42620d340e587a5de4bbcea0 |
| numpy/_core/src/highway/LICENSE | d208152e2777ffd0126eacc1bd21c0320d69e4e6b622d21a2a12a47e8ef73763 |
| numpy/_core/src/multiarray/dragon4_LICENSE.txt | b0fd592d4ead563148e3977e7b589169d46a5ef2ff133c755a81af880a3fc919 |
| numpy/_core/src/npysort/x86-simd-sort/LICENSE.md | a732977853530066790c42817087f4829b518dd98d340c916acbfd227e39d3cb |
| numpy/_core/src/umath/svml/LICENSE | 585483905b13d4b42f800c55ba99e89d6e2e33ccd5f503e201c07531d148ff41 |
| numpy/fft/pocketfft/LICENSE.md | 8db000e158c162e7249787852d8c69764706502ccee725c06641b31c1e95c8af |
| numpy/linalg/lapack_lite/LICENSE.txt | 19060ef465e1797d682ee0fc3081bd25ab1395e995e43d25c9d13c95d9a3cd6b |
| numpy/ma/LICENSE | d78dbb208b80d92b4d333e41a4baae50d12444f46e53199fa7726a91de6e2da7 |
| numpy/random/LICENSE.md | b4bc2f4fa1c95778f1ed3dd8f14706bece399475b978f9f34b5d3cd72521b48a |
| numpy/random/src/distributions/LICENSE.md | cf5619f25b112d5ce7c896efffc8e610bcb345dfadcc19f2c1460aa48fff2c9e |
| numpy/random/src/mt19937/LICENSE.md | 92c10699884321f1c2947fe2a70ab23b0fbf1507f756d89dd08f38c61fc3d4fa |
| numpy/random/src/pcg64/LICENSE.md | 41190663b77bee5302386495a07b7eabfbfa571aa0ae2f11da6764162062fc4f |
| numpy/random/src/philox/LICENSE.md | 322ac46d870c8aeead6c53adcccc839296fb3c8e456eae155081297daf7f8013 |
| numpy/random/src/sfc64/LICENSE.md | 28cad82ce1379dc529df30da78ec012d7d0d1d576b03ddcb93388aee53659f59 |
| numpy/random/src/splitmix64/LICENSE.md | 454ec7350e478e037061850b67395753b425b1cb0a34bbc26290b020bf89d763 |

Gitlink на точному NumPy HEAD:

- [pythoncapi-compat/COPYING](https://github.com/python/pythoncapi-compat/blob/8636bccf29adfa23463f810b3c2830f7cff1e933/COPYING).
- [highway/LICENSE](https://github.com/google/highway/blob/ee36c837129310be19c17c9108c6dc3f6ae06942/LICENSE).
- [x86-simd-sort/LICENSE.md](https://github.com/numpy/x86-simd-sort/blob/5adb33411f3cea8bdbafa9d91bd75bc4bf19c7dd/LICENSE.md). Старий URL intel/x86-simd-sort перенаправляє репозиторій; ідентичність repository ID 554411496 і незмінну ревізію звірено. Blob `3e32165ed474ee2b9877a6716beceb0271643b5a`, raw SHA-256 `211e7d737d6179a08f791ebb0a99897ce7cd2457410c542876d125576edfe910`, 1514 байтів, після CRLF 1542 байти. Перша ручна передача base64 дала невірний blob і була відхилена; повторне пряме отримання дало точний збіг.
- [SVML/LICENSE](https://github.com/numpy/SVML/blob/3a713b13018325451c1b939d3914ceff5ec68e19/LICENSE).
- [pocketfft/LICENSE.md](https://github.com/mreineck/pocketfft/blob/33ae5dc94c9cdc7f1c78346504a85de87cadaa12/LICENSE.md).

Три додаткові шляхи wheel: `numpy/_core/include/numpy/random/LICENSE.txt` має той самий SHA-256, що libdivide; `numpy/ma/LICENSE` та `numpy/random/LICENSE.md` збігаються зі своїми копіями у dist-info/licenses. Це доказ байтового вмісту, а не ідентичності вихідного коду чи походження файлової структури.

## Один залишковий документ — OPEN

Головний `numpy-2.4.6.dist-info/licenses/LICENSE.txt` має 45 831 байт та SHA-256 `a804dff0ead9fadc5293456410bcbfc32bf024be9c4513459663fb7b442d2341`. Простий upstream `LICENSE.txt` має 1543 байти і не збігається. Старий спосіб складання NumPy 2.3.5 непридатний: у цьому коміті `LICENSES_bundled.txt` і `tools/wheels/LICENSE_win32.txt` відсутні.

Джерела актуального build-контракту:
- [pyproject.toml](https://github.com/numpy/numpy/blob/b832a09cf2a169c833dd2371e7c07aa00b293242/pyproject.toml), blob `98c6830e0e7b13264f1f1288683a2c252b3b8ca1`: publisher License-Expression та опис динамічного включення повідомлень vendored-бібліотек, зокрема OpenBLAS.
- [requirements/ci_requirements.txt](https://github.com/numpy/numpy/blob/b832a09cf2a169c833dd2371e7c07aa00b293242/requirements/ci_requirements.txt), blob `397fa703e28dd551babb54d6c9736e0fa587a6a8`: `scipy-openblas64==0.3.31.188.0` і `scipy-openblas32==0.3.31.188.0`.
- [cibw_before_build.sh](https://github.com/numpy/numpy/blob/b832a09cf2a169c833dd2371e7c07aa00b293242/tools/wheels/cibw_before_build.sh), blob `381c329a5372099ecdc2a7f09e97d793b6663964`: копіює DLL з обраного scipy-openblas до staging.
- [repair_windows.sh](https://github.com/numpy/numpy/blob/b832a09cf2a169c833dd2371e7c07aa00b293242/tools/wheels/repair_windows.sh), blob `db9905f99059c6d02e0ec72f951790ace90c0d1c`: delvewheel repair із відповідним каталогом.

Не стверджуємо, що саме ці дані вичерпують склад або доводять точний нативний binary build. Наступна перевірка: відібрати точний scipy-openblas64 Windows wheel і його DLL/ліцензійний інвентар за publisher SHA-256, звірити з NumPy wheel, встановити механізм включення повідомлення і відтворити головний документ. Рішення про право поставки залишається NOT_ESTABLISHED. Поточний SBOM передає publisher expression, а не остаточний висновок про всі нативні компоненти.

## Відтворення

Отримати кожний файл за зазначеним commit (не за main), зберегти початкові байти, перевірити Git blob та порівняти стандартним Python:

```python
import hashlib
from pathlib import Path
raw = Path("source-notice").read_bytes()
print(hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest())
print(hashlib.sha256(raw.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")).hexdigest())
```

Перевірити кожний результат із таблицею та первинним `core-wheel-evidence.json`; не змінювати або створювати нібито оригінальний документ. Виробничі залежності, SBOM, runtime і вихідні файли NumPy не змінено. Фінальна компіляція, інсталяція, підписання, інференс, слухове та NVDA-приймання NOT_RUN.
