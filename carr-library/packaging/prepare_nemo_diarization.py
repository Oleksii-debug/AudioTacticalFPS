"""Seal the reviewed Windows Nemotron assets for the existing product adapter.

Inputs are local files. Windows resource-update and signature observations run
in one bounded owned helper family; no NeMo process, model, or installer runs.
The existing unsealed stage and public archive are preserved; publication uses a new directory.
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


def _utf8_pack():
    path = HERE / "nemo_utf8_pack.py"
    spec = importlib.util.spec_from_file_location("carr_nemo_utf8_pack", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


PUBLIC = _public_assets()
UTF8 = _utf8_pack()
LICENSE = "licenses/OpenMDW-1.1.txt"
MODEL_CARD = "licenses/model-card.md"
INPUT_RECEIPT = "provenance/acquisition.json"
UTF8_RECEIPT = "provenance/nemo-utf8-derivation.json"
MAX_RECORD = 1024 * 1024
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
Виконуваний файл NeMo має окрему перевірену похідну версію з маніфестом UTF-8 для українських та інших Unicode-шляхів. Підготовка порівнює дві незалежні копії, перевіряє їхні ресурси та відсутність цифрового підпису й записує фактичну контрольну суму цього комплекту. Початковий публічний архів і вхідна папка залишаються незмінними.
Статус PREPARED підтверджує склад файлів і прийняття маніфесту застосунком. Цей складальник не запускає розпізнавання, діаризацію або інсталятор. Виконання через продуктовий адаптер і якість результату мають окремі квитанції.
"""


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
            license_reviewed=False, assets_reviewed=False):
    """Prepare a new complete product pack from the exact reviewed local stage."""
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
        original = scratch / "original"
        original.mkdir()
        PUBLIC.extract_runtime(archive, original / "runtime")
        runtime = _inventory(original)
        prepared = scratch / "prepared"
        prepared.mkdir()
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
        if PUBLIC.EXE not in runtime:
            raise ValueError("The pinned public archive has no admitted executable.")
        # Preserve the pristine extraction while preparing only the new private
        # executable. Its basename and neighbouring DLL layout stay unchanged.
        for name, checksum in runtime.items():
            if name != PUBLIC.EXE:
                _copy(original / name, prepared / name, checksum)
        target = prepared / PUBLIC.EXE
        target.parent.mkdir(parents=True, exist_ok=True)
        original_exe = original / PUBLIC.EXE
        original_size = original_exe.stat().st_size
        derivation = UTF8.prepare_utf8_executable(original_exe, target,
            expected_sha256=runtime[PUBLIC.EXE], expected_bytes=original_size)
        if (type(derivation) is not dict
                or type(derivation.get("schema")) is not int or derivation["schema"] != 1
                or derivation.get("kind") != "nemo-utf8-pack-derivation"
                or derivation.get("status") != "DERIVED_ONLY"
                or derivation.get("original") != dict(bytes=original_size, sha256=runtime[PUBLIC.EXE])
                or derivation.get("two_independent_copies_equal") is not True
                or derivation.get("native_execution") != "NOT_RUN"
                or derivation.get("unicode_model_path") != "NOT_RUN"):
            raise ValueError("The owned UTF-8 preparation receipt differs from this executable.")
        derived_sha256, derived_size = _digest_snapshot(target, require_unlinked=True,
            expected_root=prepared, max_bytes=PUBLIC.MAX_FILE)
        if derivation.get("derived") != dict(bytes=derived_size, sha256=derived_sha256):
            raise ValueError("The prepared UTF-8 executable differs from its actual derivation receipt.")
        expected_prepared = dict(runtime)
        expected_prepared[PUBLIC.EXE] = derived_sha256
        expected_prepared.update({name: source[name]
                                  for name in (PUBLIC.MODEL_FILE, LICENSE, MODEL_CARD)})
        if optional:
            expected_prepared["provenance/input-acquisition.json"] = source[INPUT_RECEIPT]
        if _inventory(original) != runtime or _inventory(prepared) != expected_prepared:
            raise ValueError("UTF-8 preparation changed another prepared payload or the original extraction.")
        (prepared / "provenance").mkdir(exist_ok=True)
        _json(prepared / UTF8_RECEIPT, derivation)
        _json(prepared / "provenance/preparation.json", {
            "schema": 1, "runtime": PUBLIC.RUNTIME, "model": PUBLIC.MODEL,
            "protocol": PROTOCOL, "source_stage_files": source,
            "runtime_variant": "windows-utf8-manifest-v1",
            "runtime_derivation": {"receipt": UTF8_RECEIPT,
                "sha256": _digest_snapshot(prepared / UTF8_RECEIPT)[0],
                "original": derivation["original"], "derived": derivation["derived"]},
            "native_resource_update": "TWO_MATCHING_COPIES_VERIFIED",
            "native_signature_observation": "ORIGINAL_AND_TWO_COPIES_NOT_SIGNED",
            "native_execution_scope": "NEMO_ENGINE_ONLY",
            "model_card_sha256": reviewed_model_card_sha256,
            "model_card_url": next(row[1] for row in PUBLIC.ASSETS if row[0] == MODEL_CARD),
            "license_git_blob": license_records[0][4],
            "public_metadata_sha256": _digest_snapshot(Path(PUBLIC.__file__))[0],
            "preparer_sha256": _digest_snapshot(Path(__file__))[0],
            "native_execution_by_preparer": "NOT_RUN", "product_adapter_execution": "NOT_RUN",
        })
        (prepared / "READ-ME.txt").write_bytes(README.encode("utf-8"))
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
        PUBLIC._verify_asset(runtime_archive, size=PUBLIC.RUNTIME["archive_bytes"],
                             sha256=PUBLIC.RUNTIME["archive_sha256"])
        if _inventory(stage) != source:
            raise ValueError("The supplied stage changed during preparation.")
        publish_directory_no_replace(prepared, output)
    published = inspect_runtime(output / "runtime-manifest.json",
                                expected_sha256=receipt["manifest_sha256"])
    published.manifest.verify(require_complete=True, require_unlinked=True)
    return {"status": "PREPARED", "output": str(output), **receipt,
            "runtime_variant": "windows-utf8-manifest-v1",
            "runtime_derivation": {"receipt": UTF8_RECEIPT,
                "sha256": _digest_snapshot(output / UTF8_RECEIPT)[0],
                "original": derivation["original"], "derived": derivation["derived"]},
            "native_resource_update": "TWO_MATCHING_COPIES_VERIFIED",
            "native_signature_observation": "ORIGINAL_AND_TWO_COPIES_NOT_SIGNED",
            "native_execution_scope": "NEMO_ENGINE_ONLY",
            "native_execution_by_preparer": "NOT_RUN", "product_adapter_execution": "NOT_RUN"}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", required=True, type=Path)
    parser.add_argument("--runtime-archive", required=True, type=Path)
    parser.add_argument("--reviewed-model-card-sha256", required=True)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--license-reviewed", action="store_true")
    parser.add_argument("--assets-reviewed", action="store_true")
    print(json.dumps(prepare(**vars(parser.parse_args(argv))), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

