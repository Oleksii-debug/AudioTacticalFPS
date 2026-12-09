"""Export only first-party setup text bound to one immutable source revision.

No application is built or installed and no third-party archive is acquired.
The exported entrypoint reuses the owner-local assembler and installer.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
from pathlib import Path
import re
import subprocess
import zipfile

ROOT = Path(__file__).resolve().parents[2]
PREFIX = "carr-library/packaging/"
REPOSITORY = "https://github.com/Oleksii-debug/AudioTacticalFPS.git"


def source_file(commit: str, relative: str) -> bytes:
    return subprocess.check_output(
        ["git", "show", f"{commit}:{PREFIX}{relative}"], cwd=ROOT)


def build_files(commit: str) -> dict[str, bytes]:
    if not isinstance(commit, str) or re.fullmatch(r"[0-9a-f]{40}", commit) is None:
        raise ValueError("An exact lowercase 40-character source commit is required.")
    python = json.loads(source_file(commit, "windows-python.json"))["download"]
    if (python["major"], python["minor"], python["os"], python["arch"]["family"]) != (
            3, 11, "windows", "x86_64"):
        raise ValueError("The source setup requires the selected Windows x64 Python 3.11 runtime.")
    url, digest = python["url"], python["sha256"]
    if (not isinstance(url, str) or not url.startswith(
            "https://github.com/astral-sh/python-build-standalone/releases/download/")
            or any(c in url for c in '\"\r\n&|<>^')
            or re.fullmatch(r"[0-9a-f]{64}", digest) is None):
        raise ValueError("The selected runtime must have its exact approved HTTPS identity.")
    template = source_file(commit, "StartFromSource.cmd.in").decode("utf-8")
    for token, value in (("@@SOURCE_COMMIT@@", commit), ("@@PYTHON_URL@@", url),
                         ("@@PYTHON_SHA256_UPPER@@", digest.upper())):
        if template.count(token) != 1:
            raise ValueError("The setup template must contain each pinned value exactly once.")
        template = template.replace(token, value)
    if "@@" in template:
        raise ValueError("An unresolved setup template value remains.")
    # A percent in a batch file needs escaping even inside a quoted URL.
    template = template.replace(url, url.replace("%", "%%"))
    readme = f"""РЕЗОНАНС — ПОЧАТКОВИЙ ЗАПУСК З ВИХІДНОГО КОДУ

Точна версія: {commit}

Це початковий запуск локальної підготовки, не фінальний підписаний випуск.
Повне приймання цієї версії програми фіксується окремо.

1. Розпакуйте весь ZIP в одну нову папку. Не запускайте файл усередині ZIP.
2. У Провіднику виберіть StartFromSource.cmd та натисніть Enter.
3. Прочитайте план. Для початку введіть YES великими літерами та Enter.
   Порожній ввід скасовує дію до завантажень.
4. Зачекайте завершення підготовки. Python і Git встановлювати вручну не потрібно.
   Потрібні Windows 11 x64, інтернет та вільне місце для всіх проміжних файлів.
5. Після підготовки відкриється штатний SetupOnThisPC. Він покаже окрему
   папку встановлення та свій план. Підтвердьте погоджений план словом YES.
6. Після успіху запускайте ResearchLibrary.exe з папки, яку покаже інсталятор.

Програма підготовки залишає зрозумілий журнал і зупиняється при помилці.
Наявні папки програми й особисті бібліотеки не використовуються як місце
збирання. Повторний запуск створює нову папку з чистою копією вихідного коду.
Збережіть папку та повідомлення про помилку; файли з приватними шляхами
не завантажуються автоматично.

Цей ZIP містить лише початкові тексти та контрольні суми. Інструменти й
залежності отримуються безпосередньо на цьому ПК з погоджених джерел.
Усі локально отримані компоненти зберігають свої умови використання.
Не пересилайте підготовлені локальні runtime, кеші та встановлений комплект.
Перевірка прав на передавання, підпис і фінальне приймання залишаються окремими.
"""
    files = {
        "StartFromSource.cmd": template.replace("\r\n", "\n").replace("\n", "\r\n").encode("utf-8"),
        "source_setup.py": source_file(commit, "source_setup.py"),
        "source-setup-tools.lock": source_file(commit, "source-setup-tools.lock"),
        "README_UK.txt": readme.encode("utf-8"),
    }
    manifest = {"schema": 1, "repository": REPOSITORY, "source_commit": commit,
                "files": {name: hashlib.sha256(raw).hexdigest() for name, raw in sorted(files.items())}}
    files["source-setup.json"] = (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    return files


def export(commit: str, output: Path) -> dict:
    files = build_files(commit)
    # Assemble the complete small text archive before creating a user-visible file.
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, raw in sorted(files.items()):
            info = zipfile.ZipInfo("Resonance-Source-Setup/" + name)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o100644 << 16
            archive.writestr(info, raw)
    payload = buffer.getvalue()
    # Exclusive creation preserves any existing user's download.
    with output.open("xb") as stream:
        try:
            stream.write(payload)
        except BaseException:
            stream.close()
            output.unlink()
            raise
    digest = hashlib.sha256(payload).hexdigest()
    return {"status": "FIRST_PARTY_SETUP_TEXT_ONLY", "source_commit": commit,
            "path": str(output), "files": len(files), "bytes": output.stat().st_size,
            "sha256": digest, "application_build": "NOT_RUN", "installation": "NOT_RUN"}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-commit", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    print(json.dumps(export(args.source_commit, args.output), ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
