"""Seal the reviewed Windows Nemotron assets for the existing product adapter.

Inputs are local files. No download, native process, model, or installer runs.
The existing unsealed stage is preserved; publication uses a new directory.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import stat
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent
REPOSITORY = PROJECT.parent
sys.path.insert(0, str(PROJECT / "src"))

from carr_library.audio.jobs import file_identity, verified_reader
from carr_library.audio.model_manifest import _complete_inventory, _digest_snapshot, local_path
from carr_library.file_publication import publish_directory_no_replace
from carr_library.transcription_diarization import ENGINE, MODEL_ID, PROTOCOL, inspect_runtime


def _public_assets():
    previous = list(sys.path)
    directory = PROJECT / "scripts/qualification/res07"
    try:
        sys.path.insert(0, str(directory))
        spec = importlib.util.spec_from_file_location(
            "carr_nemo_preparation_assets", directory / "native_diarization_probe.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    finally:
        sys.path[:] = previous


PUBLIC = _public_assets()
LICENSE = "licenses/OpenMDW-1.1.txt"
MODEL_CARD = "licenses/model-card.md"
INPUT_RECEIPT = "provenance/acquisition.json"
MAX_RECORD = 1024 * 1024
UPSTREAM_PROFILE = "upstream-v0.3.1-cpu-x86_64"
UTF8_PROFILE = "nemo-speech-v0.3.1-cpu-x86_64-utf8-resource-6c187c82"
README = """Локальна діаризація NVIDIA Nemotron для «Резонансу»

Папки
Збережіть усю папку окремо від програми та середовища Whisper. У кожного середовища є власний runtime-manifest.json; ці папки не можна об’єднувати. Не змінюйте файли й не встановлюйте всередину додаткові пакети.

Підготовка MP3, відео та інших записів, що потребують перетворення
1. Після успішного встановлення програми через Setup.cmd відкрийте SetupLocalAudio.cmd клавішею Enter.
2. Перегляньте план локальної підготовки FFmpeg. Для завантаження саме цього комплекту введіть YES і дочекайтеся повідомлення про перевірені файли. Програма покаже повний шлях до runtime\\ffmpeg.exe.
3. Щоб знайти папку з клавіатури, натисніть Win+R, введіть %LOCALAPPDATA%\\Resonance\\runtimes і натисніть Enter. Відкрийте щойно створену папку ffmpeg-full з датою, часом і коротким кодом у назві, потім папку runtime. Потрібний файл — ffmpeg.exe. Збережіть увесь комплект разом із ffprobe.exe та ліцензіями.
4. У вікні розрізнення мовців виберіть цей файл кнопкою «Вибрати FFmpeg...». Шлях з’явиться в полі «Виконуваний файл FFmpeg (необов’язково)». Цей вибір діє для поточного запуску. Для підтримуваного PCM WAV без перетворення поле можна залишити порожнім.

Розрізнення мовців
1. У вікні «Локальне розпізнавання мовлення» під час підготовки завдання увімкніть «Зберігати розпізнаний текст у JSON». Після завершення натисніть «Перевірити результати», виберіть один результат JSON і натисніть «Редагувати субтитри з часовими мітками...».
2. У редакторі натисніть «Розрізнити мовців...». Відкриється вікно «Розрізнення мовців».
3. У полі «Початковий запис» може вже бути збережена копія для цієї транскрипції. Якщо поле порожнє, натисніть «Вибрати запис...» і виберіть той самий початковий запис.
4. Натисніть «Вибрати модель...» і виберіть runtime-manifest.json саме з папки NVIDIA Nemotron. Якщо запис потребує перетворення, також виберіть FFmpeg, як описано вище.
5. Натисніть «Перевірити модель» та дочекайтеся повідомлення «Модель перевірено». Потім натисніть «Почати розрізнення». Сам вибір файла не запускає модель.
6. Після обробки редактор покаже позначення мовців. Звірте їх із записом. «Скасувати зміну» повертає попередні позначення.
7. Натисніть «Зберегти проєкт...» для подальшого редагування або «Експортувати виправлені формати...» для готових файлів. Вибирайте папку поза програмою та обома середовищами.

Клавіатура: Tab і Shift+Tab переводять фокус між полями та кнопками; Enter або Пробіл натискає вибрану кнопку. Стан обробки міститься в полі «Стан розрізнення мовців».

Мітки мовців стосуються цього запису й не встановлюють особу людини. Комплект призначений для Windows x64 із підтримкою x86-64-v3 / AVX2. Застосунок перевіряє доступні ознаки процесора перед запуском. Діаризація виконується локально на CPU. Підготовка FFmpeg — окрема явно підтверджена дія; автоматичної реєстрації моделей немає.

Походження та межі підготовки
У licenses/ збережено умови OpenMDW-1.1 та початкову картку моделі. Незмінні ліцензії й повідомлення залежностей містяться також у runtime/. Дані точного випуску, контрольні суми й квитанція підготовки — у provenance/.
Статус PREPARED підтверджує склад файлів і прийняття маніфесту застосунком. Цей складальник не запускає розпізнавання, діаризацію або інсталятор. Виконання через продуктовий адаптер і якість результату мають окремі квитанції.
"""


UTF8_NOTICE = """
Модифікація Windows-ресурсу для шляхів українською
Файл runtime/nemo-speech-0.3.1-windows-x86_64-cpu/bin/nemo-speech.exe є явно позначеною похідною початкового NVIDIA NeMo-Speech.cpp v0.3.1. У його RT_MANIFEST ID 1 додано лише процесний activeCodePage UTF-8. Код, усі інші секції PE, DLL, модель, ліцензії та повідомлення залежностей залишилися початковими.
Повний SHA256 похідного EXE: 6c187c825ddfc6d477081ac70874b3f1c3f531beb59c4418a7932cbfd7be4a30.
Це налаштування діє лише для цього процесу; системні мовні параметри Windows не змінюються. Початковий EXE і похідний EXE не мають підпису Authenticode. Початкові й похідні контрольні суми, збережений початковий маніфест та точний опис модифікації містяться у provenance/windows-utf8-runtime.json.
"""


def _prepare_utf8_runtime(executable):
    spec = importlib.util.spec_from_file_location(
        "carr_nemo_windows_utf8", HERE / "nemo_windows_utf8.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    if module.PROFILE != UTF8_PROFILE:
        raise ValueError("The Windows runtime preparation profile differs.")
    result = module.prepare(executable)
    result["helper_sha256"] = _digest_snapshot(Path(module.__file__))[0]
    return result


def _json(path, value):
    with path.open("xb") as stream:
        stream.write((json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8"))


def _copy(source, destination, expected, *, maximum=PUBLIC.MAX_FILE):
    source = local_path(source)
    before = source.stat()
    if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1 or before.st_size > maximum:
        raise ValueError("Use bounded independent regular preparation inputs.")
    digest, count = hashlib.sha256(), 0
    destination.parent.mkdir(parents=True, exist_ok=True)
    with verified_reader(source, expected_identity=file_identity(before)) as incoming, destination.open("xb") as outgoing:
        for block in iter(lambda: incoming.read(1024 * 1024), b""):
            count += len(block)
            if count > maximum:
                raise ValueError("Preparation input exceeds its byte allowance.")
            digest.update(block)
            outgoing.write(block)
    if count != before.st_size or digest.hexdigest() != expected or source.stat().st_nlink != 1:
        raise ValueError("Preparation input changed or differs from its reviewed SHA256.")


def _inventory(root):
    names = _complete_inventory(root, None, cancelled=lambda: False)
    if len(names) > PUBLIC.MAX_INVENTORY:
        raise ValueError("The preparation stage exceeds its file limit.")
    result, total = {}, 0
    for name in sorted(names):
        digest, size = _digest_snapshot(root / name, require_unlinked=True,
            expected_root=root, max_bytes=min(PUBLIC.MAX_FILE, PUBLIC.MAX_PACK - total))
        result[name] = digest
        total += size
        if total > PUBLIC.MAX_PACK:
            raise ValueError("The preparation stage exceeds its byte limit.")
    return result


def prepare(*, stage, runtime_archive, reviewed_model_card_sha256, output,
            license_reviewed=False, assets_reviewed=False, runtime_profile=UTF8_PROFILE):
    """Prepare a new complete product pack from the exact reviewed local stage."""
    if runtime_profile not in (UPSTREAM_PROFILE, UTF8_PROFILE):
        raise ValueError("Select an exact reviewed native runtime preparation profile.")
    if license_reviewed is not True or assets_reviewed is not True:
        raise ValueError("Explicitly review the model license and exact executable/model assets first.")
    if not isinstance(reviewed_model_card_sha256, str) or not re.fullmatch("[0-9a-f]{64}", reviewed_model_card_sha256):
        raise ValueError("Supply the independently reviewed model-card SHA256.")
    stage = local_path(stage)
    runtime_archive = local_path(runtime_archive)
    output = local_path(output, must_exist=False)
    if not stage.is_dir():
        raise ValueError("Select the prepared local asset directory.")
    if output.exists():
        raise FileExistsError(output)
    if output.is_relative_to(REPOSITORY):
        raise ValueError("Native runtime output must remain outside the public repository.")
    if output.is_relative_to(stage) or stage.is_relative_to(output) or runtime_archive.is_relative_to(output):
        raise ValueError("Use a new output directory separate from every source input.")
    if not output.parent.is_dir():
        raise ValueError("Create the private output parent before preparation.")
    if PUBLIC.MODEL["repository"] != MODEL_ID or PUBLIC.MODEL["license"] != "OpenMDW-1.1":
        raise ValueError("The public asset review does not match this product adapter.")
    source = _inventory(stage)
    with TemporaryDirectory(prefix="res07-nemo-prepare-", dir=output.parent) as temporary:
        scratch = Path(temporary)
        archive = scratch / "runtime.zip"
        _copy(runtime_archive, archive, PUBLIC.RUNTIME["archive_sha256"],
              maximum=PUBLIC.RUNTIME["archive_bytes"])
        PUBLIC._verify_asset(archive, size=PUBLIC.RUNTIME["archive_bytes"],
                             sha256=PUBLIC.RUNTIME["archive_sha256"])
        prepared = scratch / "prepared"
        prepared.mkdir()
        PUBLIC.extract_runtime(archive, prepared / "runtime")
        runtime = _inventory(prepared)
        optional = {INPUT_RECEIPT} if INPUT_RECEIPT in source else set()
        expected = set(runtime) | {PUBLIC.MODEL_FILE, LICENSE, MODEL_CARD} | optional
        if set(source) != expected:
            raise ValueError("The source stage has missing or unlisted runtime/model/notice files.")
        if any(source[name] != checksum for name, checksum in runtime.items()):
            raise ValueError("The staged runtime differs from the pinned public archive.")
        license_records = [row for row in PUBLIC.ASSETS if row[0] == LICENSE]
        if len(license_records) != 1 or not license_records[0][4]:
            raise ValueError("The exact upstream model license pin is missing.")
        for name in (PUBLIC.MODEL_FILE, LICENSE, MODEL_CARD):
            _copy(stage / name, prepared / name, source[name],
                  maximum=PUBLIC.MAX_FILE if name == PUBLIC.MODEL_FILE else MAX_RECORD)
        PUBLIC._verify_asset(prepared / PUBLIC.MODEL_FILE, size=PUBLIC.MODEL["bytes"],
                             sha256=PUBLIC.MODEL["sha256"])
        PUBLIC._verify_asset(prepared / LICENSE, git_blob=license_records[0][4])
        PUBLIC._verify_asset(prepared / MODEL_CARD, sha256=reviewed_model_card_sha256)
        card = (prepared / MODEL_CARD).read_text(encoding="utf-8")
        if not card.startswith("---\n") or "\nlicense: openmdw-1.1\n" not in card[:1024]:
            raise ValueError("The reviewed model card does not declare OpenMDW-1.1.")
        if optional:
            _copy(stage / INPUT_RECEIPT, prepared / "provenance/input-acquisition.json",
                  source[INPUT_RECEIPT], maximum=MAX_RECORD)
        (prepared / "provenance").mkdir(exist_ok=True)
        derivative = None
        if runtime_profile == UTF8_PROFILE:
            derivative = _prepare_utf8_runtime(prepared / PUBLIC.EXE)
            _json(prepared / "provenance/windows-utf8-runtime.json", derivative)
        _json(prepared / "provenance/preparation.json", {
            "schema": 1, "runtime": PUBLIC.RUNTIME, "model": PUBLIC.MODEL,
            "runtime_profile": runtime_profile, "runtime_derivative": derivative,
            "protocol": PROTOCOL, "source_stage_files": source,
            "model_card_sha256": reviewed_model_card_sha256,
            "model_card_url": next(row[1] for row in PUBLIC.ASSETS if row[0] == MODEL_CARD),
            "license_git_blob": license_records[0][4],
            "public_metadata_sha256": _digest_snapshot(Path(PUBLIC.__file__))[0],
            "preparer_sha256": _digest_snapshot(Path(__file__))[0],
            "native_execution_by_preparer": "NOT_RUN", "product_adapter_execution": "NOT_RUN",
        })
        (prepared / "READ-ME.txt").write_bytes(
            (README + (UTF8_NOTICE if derivative is not None else "")).encode("utf-8"))
        files = _inventory(prepared)
        manifest_path = prepared / "runtime-manifest.json"
        _json(manifest_path, {
            "schema_version": 1, "engine": ENGINE, "model_id": MODEL_ID,
            "revision": PUBLIC.MODEL["revision"], "license": PUBLIC.MODEL["license"],
            "license_accepted": True, "trusted_weights": True, "files": files,
            "settings": {"protocol": PROTOCOL, "executable": PUBLIC.EXE,
                         "model": PUBLIC.MODEL_FILE, "platform": "windows-x86_64"},
        })
        reviewed = inspect_runtime(manifest_path)
        receipt = reviewed.manifest.verify(require_complete=True, require_unlinked=True)
        if _inventory(stage) != source:
            raise ValueError("The supplied stage changed during preparation.")
        publish_directory_no_replace(prepared, output)
    published = inspect_runtime(output / "runtime-manifest.json",
                                expected_sha256=receipt["manifest_sha256"])
    published.manifest.verify(require_complete=True, require_unlinked=True)
    return {"status": "PREPARED", "output": str(output), **receipt,
            "native_execution_by_preparer": "NOT_RUN", "product_adapter_execution": "NOT_RUN"}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", required=True, type=Path)
    parser.add_argument("--runtime-archive", required=True, type=Path)
    parser.add_argument("--reviewed-model-card-sha256", required=True)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--license-reviewed", action="store_true")
    parser.add_argument("--assets-reviewed", action="store_true")
    parser.add_argument("--runtime-profile", choices=(UTF8_PROFILE, UPSTREAM_PROFILE),
                        default=UTF8_PROFILE, help="Default: the fixed Windows UTF-8 process resource.")
    print(json.dumps(prepare(**vars(parser.parse_args(argv))), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

