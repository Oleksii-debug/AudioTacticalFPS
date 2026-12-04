# RES-14 — NumPy 2.4.6: точний головний документ і нативний build-контракт

Дата: 2026-12-04. База приймання: `29a6efce04105f6548e97a38219657631d7f56fb`. Попередній [PR #1954](https://github.com/Oleksii-debug/AudioTacticalFPS/pull/1954) інтегровано у `158b9367070cccfc3e6e9a1edcfce637c4e1e531`; попередні 19/20 повідомлень залишаються чинними для того самого wheel.

## DONE — точний доказ останнього ліцензійного повідомлення

Важливе уточнення: PyPI атестує публікацію NumPy не безпосередньо з numpy/numpy, а з [numpy/numpy-release, 8ad4d02966922b711ac946d044f87ae6ebb071ff](https://github.com/numpy/numpy-release/tree/8ad4d02966922b711ac946d044f87ae6ebb071ff), [публікація 26062028805](https://github.com/numpy/numpy-release/actions/runs/26062028805). Саме release-репозиторій містить [cibw_before_build.sh](https://github.com/numpy/numpy-release/blob/8ad4d02966922b711ac946d044f87ae6ebb071ff/tools/wheels/cibw_before_build.sh), який додає до LICENSE.txt роздільник і Windows notice. Джерельний репозиторій NumPy не є повним джерелом ліцензійної збірки.

| Матеріал | Git blob | Байти | SHA-256 |
| --- | --- | ---: | --- |
| [NumPy LICENSE.txt](https://github.com/numpy/numpy/blob/b832a09cf2a169c833dd2371e7c07aa00b293242/LICENSE.txt) | f37a12cc4cccf83af4517809791777e71c1df2a9 | 1543 | 1be1df33863f97a7bc1c4d67980bd6c69c9a6fef0a5ee76e6ad6cb91e56e8491 |
| [Release Windows notice](https://github.com/numpy/numpy-release/blob/8ad4d02966922b711ac946d044f87ae6ebb071ff/tools/wheels/LICENSE_win32.txt) | aed96845583b47ea6f8add359a4392243259eabc | 44251 | d2ddbc988223a00e704574ddf9f0b20ae62bfa38fbabf4f06c0d00ac456e1aac |
| Реконструкція | — | 45831 | a804dff0ead9fadc5293456410bcbfc32bf024be9c4513459663fb7b442d2341 |

Фактично отримані через GitHub байти обох blob у base64 декодовано та хешовано; SHA-256 перевірено відомими векторами empty і abc. Єдиний збіг серед 12 перевірених комбінацій — CRLF тільки для початкового NumPy LICENSE, LF для роздільника і Windows notice. Контрольна сума і довжина збігаються з незалежною первинною квитанцією [artifact 15822487166](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47297699002/artifacts/15822487166). Архів квитанції повторно перевірено стандартним Python: SHA-256 `54be68c67bffeb73983e99505bc4a4a82558810f51a5fa1b27edb17e6a4cd45b`, ZIP CRC PASS. Повністю LF дає 45801 байт і не збігається; повністю CRLF дає 46715 байт і не збігається.

Відтворення на двох незмінних файлах (не на Git checkout, який може змінити EOL):

```python
from pathlib import Path
import hashlib
a = Path("numpy-license.raw").read_bytes()
b = Path("release-win32-notice.raw").read_bytes()
assert hashlib.sha256(a).hexdigest() == "1be1df33863f97a7bc1c4d67980bd6c69c9a6fef0a5ee76e6ad6cb91e56e8491"
assert hashlib.sha256(b).hexdigest() == "d2ddbc988223a00e704574ddf9f0b20ae62bfa38fbabf4f06c0d00ac456e1aac"
combined = a.replace(b"\n", b"\r\n") + b"\n----\n\n" + b
assert len(combined) == 45831
assert hashlib.sha256(combined).hexdigest() == "a804dff0ead9fadc5293456410bcbfc32bf024be9c4513459663fb7b442d2341"
```

**Результат:** доказ походження всіх 20 ліцензійних шляхів цього wheel (17 різних текстів, 3 копії) завершено. Це не доказ відтворюваності бінарної збірки чи право поставки.

## DONE — точний публікаційний контракт OpenBLAS

- [NumPy 2.4.6 PyPI](https://pypi.org/project/numpy/2.4.6/): точний CP311 Windows x64 wheel має SHA-256 `1e254a00cdf42b1e4d5b3d68d33af63268d41340d8885df2ab6470f2e1500147`, такий самий, як чинні lock/SBOM. Публікація 18.05.2026.
- [OpenBLAS build dependency pin](https://github.com/numpy/numpy-release/blob/8ad4d02966922b711ac946d044f87ae6ebb071ff/requirements/openblas_requirements.txt): `scipy-openblas64==0.3.31.188.0` (x64 ILP64; 32-bit/ARM64 не підміняти). [Repair pin](https://github.com/numpy/numpy-release/blob/8ad4d02966922b711ac946d044f87ae6ebb071ff/requirements/delvewheel_requirements.txt): `delvewheel==1.11.2`. [Repair script](https://github.com/numpy/numpy-release/blob/8ad4d02966922b711ac946d044f87ae6ebb071ff/tools/wheels/repair_windows.sh) використовує staging DLL.
- [scipy-openblas64 0.3.31.188.0 PyPI](https://pypi.org/project/scipy-openblas64/0.3.31.188.0/): `scipy_openblas64-0.3.31.188.0-py3-none-win_amd64.whl`, SHA-256 `4958b7fb8dcc5b8312652764acc762f42e7f1cc7269fe5a561b0635ffd1a8601`, PyPI Trusted Publishing 21.03.2026. Публікаційний коміт [MacPython/openblas-libs 2387cb313f653b694d864f2d1d6888a26d7b2ba1](https://github.com/MacPython/openblas-libs/tree/2387cb313f653b694d864f2d1d6888a26d7b2ba1).
- [openblas_commit.txt](https://github.com/MacPython/openblas-libs/blob/2387cb313f653b694d864f2d1d6888a26d7b2ba1/openblas_commit.txt) закріплює `v0.3.31-188-g4956446c`, який GitHub розв'язує у [4956446ca26d365f209bf729123349f19dd820b6](https://github.com/OpenMathLib/OpenBLAS/commit/4956446ca26d365f209bf729123349f19dd820b6).
- [Windows build](https://github.com/MacPython/openblas-libs/blob/2387cb313f653b694d864f2d1d6888a26d7b2ba1/.github/workflows/windows.yml) x64 задає статичне зв'язування GCC runtime і додає Windows notice; [build_steps_windows.sh](https://github.com/MacPython/openblas-libs/blob/2387cb313f653b694d864f2d1d6888a26d7b2ba1/tools/build_steps_windows.sh) застосовує [патч DLL](https://github.com/MacPython/openblas-libs/blob/2387cb313f653b694d864f2d1d6888a26d7b2ba1/patches-windows/openblas-make-libs.patch). [Публікаційний run 23386193057](https://github.com/MacPython/openblas-libs/actions/runs/23386193057), job 68033527746 (x64, interface64=1): API підтверджує success, але журнал повертає HTTP 410. Точна версія компілятора й байтовий доказ DLL ще OPEN.
- У фактичному Windows notice названі OpenBLAS, LAPACK та GCC runtime з додатковим винятком GCC. Publisher License-Expression NumPy не є повною ідентифікацією нативних залежностей. Не додавати scipy-openblas64 як нову runtime-залежність; це вхід збірки NumPy. Не переносити висновок на NumPy 2.3.5.

## Залишок

Фактичні обидва wheel у цьому запуску повторно не отримано: DNS у локальному середовищі не працює. Підписану атестацію PyPI незалежно криптографічно не перевірено (звірено публічну квитанцію). DLL, його PE секції й усі нативні джерела лишаються OPEN, права поставки NOT_ESTABLISHED. Фінальні build/install/sign/rollback, інференс та NVDA NOT_RUN відповідно до умов власника. Виробничі залежності, SBOM, runtime і канонічні гілки не змінено.
