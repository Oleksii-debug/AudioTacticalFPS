"""Create an owner bootstrap with the two local-only wheels physically absent.

The complete source bundle is checked first, remains local, and is never the
transfer artifact. The existing redistribution gate checks every retained
payload. The bootstrap restores the unchanged complete manifest only on the
owner's PC after downloading the exact original wheels from their publisher.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import stat
import tempfile
import zipfile

HERE = Path(__file__).resolve().parent


def load(name):
    spec = importlib.util.spec_from_file_location("deferred_delivery_" + name, HERE / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


delivery = load("create_delivery")
setup = load("setup_deferred_install")


def require_profile():
    pins = load("build_windows_bundle").read_lock(HERE / "windows-semantic-cp311.lock")
    for record in setup.DEPENDENCIES:
        project, version, _tag = record["name"].split("-", 2)
        if project not in pins or pins[project][0] != version or record["sha256"] not in pins[project][1]:
            raise ValueError("The deferred dependency differs from the current reviewed Windows lock.")
    delivery._require_transferable_wheel_projects(set(pins) - {"numpy", "pypdfium2"})


def validate_base(bundle, source_commit):
    bundle = delivery._absolute(bundle)
    delivery._directories(bundle)
    raw = delivery._read_manifest(bundle, lambda: False)
    data = delivery._manifest(raw, source_commit)
    if not isinstance(data.get("source_tree"), str) or not re.fullmatch("[0-9a-f]{40}", data["source_tree"]):
        raise ValueError("The original source tree must be retained.")
    if any(data["files"].get(name) != digest for name, digest in setup.EXCLUDED.items()):
        raise ValueError("The base must contain exactly the two reviewed deferred wheels.")
    retained = {name: digest for name, digest in data["files"].items() if name not in setup.EXCLUDED}
    # Keep every existing policy, including renamed wheel digests, native and
    # audio refusal. Only the two exact publisher wheels are absent on transfer.
    delivery._require_transferable_runtime_inventory(dict(data, files=retained))
    delivery._trusted_verify(bundle, manifest_bytes=raw)
    delivery._require_owner_local_setup(data)
    for record in setup.DEPENDENCIES:
        if delivery._plain(bundle / "wheelhouse" / record["name"]).st_size != record["bytes"]:
            raise ValueError("The original dependency has an unexpected byte count.")
    return raw, data, retained


def instructions(source_commit):
    return (
        "Resonance — встановлення у Windows x64\n\n"
        "1. Розпакуйте весь ZIP у нову локальну папку.\n"
        "2. У папці Universal-Research-Library відкрийте SetupOnThisPC.cmd. Python уже є в комплекті.\n"
        "3. Потрібен інтернет. Майстер покаже нову папку та перелік локальних компонентів. "
        "Введіть YES і натисніть Enter, щоб почати їх завантаження та встановлення.\n"
        "4. Дочекайтеся повідомлення «Встановлення завершено». Запускайте ResearchLibrary.exe "
        "саме за шляхом, який покаже майстер. Це нова встановлена папка, а не payload усередині ZIP.\n\n"
        "Дві бібліотеки NumPy та PDFium, системні компоненти й FFmpeg отримуються безпосередньо "
        "на цьому ПК з показаних джерел. Їхні версії та контрольні суми закріплені. "
        "Встановлений комплект із цими компонентами призначений для використання на цьому ПК.\n"
        "Документи та особисті бібліотеки нікуди не надсилаються. Зберігайте їх окремо від програми. "
        "Додаткові нейронні голоси, перекладачі, генератори й моделі ASR мають власне налаштування.\n"
        "Якщо встановлення перервано, збережіть нову папку та журнали й повторіть у новій папці.\n\n"
        "Точна версія коду: " + source_commit + "\n"
        "Це онлайн-підготовка локальної програми, а не повністю офлайн-інсталятор.\n"
    ).encode("utf-8")


def entrypoint():
    return (
        '@echo off\r\nsetlocal\r\nchcp 65001 >nul <nul\r\n'
        'cd /d "%~dp0"\r\n'
        'if not exist "%~dp0payload\\runtime\\python.exe" (\r\n'
        '  echo Розпакуйте весь архів у нову папку перед встановленням.\r\n'
        '  pause\r\n  exit /b 1\r\n)\r\n'
        '"%~dp0payload\\runtime\\python.exe" -I -B -X utf8 "%~dp0setup_deferred_install.py" --interactive --with-audio %*\r\n'
        'set "RESONANCE_SETUP_RESULT=%ERRORLEVEL%"\r\n'
        'pause\r\nexit /b %RESONANCE_SETUP_RESULT%\r\n'
    ).encode("utf-8")


def create(bundle, source_commit, output):
    require_profile()
    bundle, output = delivery._absolute(bundle), delivery._absolute(output)
    parents = delivery._directories(output.parent)
    if os.path.lexists(output):
        raise FileExistsError("Choose a new bootstrap output directory.")
    if output.is_relative_to(bundle) or bundle.is_relative_to(output):
        raise ValueError("Bootstrap output must stay outside the complete local bundle.")
    raw, data, retained = validate_base(bundle, source_commit)
    helper = (HERE / "setup_deferred_install.py").read_bytes()
    extras = {"SetupOnThisPC.cmd": entrypoint(), "setup_deferred_install.py": helper,
              "START_HERE_UK.txt": instructions(source_commit)}
    manifest_digest = hashlib.sha256(raw).hexdigest()
    files = {"payload/" + name: digest for name, digest in retained.items()}
    files["payload/bundle-manifest.json"] = manifest_digest
    files.update({name: hashlib.sha256(value).hexdigest() for name, value in extras.items()})
    delivery._trusted_installer()._inventory_paths(files)
    bootstrap = {"schema": 1, "kind": "owner-local-deferred-dependencies",
                 "source_commit": source_commit, "source_tree": data["source_tree"],
                 "bundle_manifest_sha256": manifest_digest,
                 "dependencies": list(setup.DEPENDENCIES), "files": files}
    bootstrap_raw = (json.dumps(bootstrap, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")
    if len(bootstrap_raw) > setup.MAX_METADATA or len(files) + 1 > delivery.MAX_FILES:
        raise ValueError("Bootstrap metadata exceeds its finite inventory budget.")
    extras[setup.MANIFEST] = bootstrap_raw
    expected = {delivery.PREFIX + name: digest for name, digest in files.items()}
    expected[delivery.PREFIX + setup.MANIFEST] = hashlib.sha256(bootstrap_raw).hexdigest()
    parent_fd = (os.open(output.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
                 if os.name != "nt" else None)
    stage, identity = None, None
    try:
        delivery._unchanged_directories(parents)
        stage = Path(tempfile.mkdtemp(prefix=".resonance-online-", dir=output.parent))
        identity = delivery._identity(delivery._plain(stage, directory=True))
        archive_name = "Resonance-Online-Windows-" + source_commit[:12] + ".zip"
        archive_path = stage / archive_name
        with archive_path.open("xb") as target:
            with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
                for name in sorted(set(files) | {setup.MANIFEST}):
                    info = zipfile.ZipInfo(delivery.PREFIX + name, date_time=(1980, 1, 1, 0, 0, 0))
                    info.create_system = 3
                    info.external_attr = (stat.S_IFREG | 0o644) << 16
                    info.compress_type = zipfile.ZIP_DEFLATED
                    with archive.open(info, "w", force_zip64=True) as destination:
                        if name in extras:
                            destination.write(extras[name])
                        elif name == "payload/bundle-manifest.json":
                            destination.write(raw)
                        else:
                            relative = name.removeprefix("payload/")
                            with delivery._file(bundle / relative) as source:
                                digest, _size = delivery._stream(source, lambda: False,
                                    destination=destination, limit=delivery.MAX_FILE)
                            if digest != retained[relative]:
                                raise ValueError("A retained payload changed while creating the bootstrap.")
            target.flush()
            os.fsync(target.fileno())
        checked = delivery._verify_archive(archive_path, expected, lambda: False)
        archive_stamp = checked.pop("_verified_stamp")
        if delivery._read_manifest(bundle, lambda: False) != raw:
            raise ValueError("The original complete bundle manifest changed during transfer creation.")
        report = {"schema": 1, "status": "BUILT_NOT_INSTALLED",
                  "kind": bootstrap["kind"], "source_commit": source_commit,
                  "source_tree": data["source_tree"], "bundle_manifest_sha256": manifest_digest,
                  "bootstrap_manifest_sha256": hashlib.sha256(bootstrap_raw).hexdigest(),
                  "archive": dict(checked, path=archive_name), "setup_entrypoint": "SetupOnThisPC.cmd",
                  "archive_root": "Universal-Research-Library",
                  "deferred_dependencies": list(setup.DEPENDENCIES),
                  "excluded_wheels_transferred": False, "native_supplement_transferred": False,
                  "ffmpeg_transferred": False, "native_execution": "NOT_RUN"}
        report_raw = (json.dumps(report, indent=2) + "\n").encode("utf-8")
        report_stamp = delivery._write_verified_bytes(stage / "bootstrap-delivery.json", report_raw, lambda: False)
        guide_stamp = delivery._write_verified_bytes(stage / "START_HERE_UK.txt", extras["START_HERE_UK.txt"], lambda: False)
        if (delivery._read_manifest(bundle, lambda: False) != raw
                or delivery._stamp(delivery._plain(archive_path)) != archive_stamp
                or delivery._stamp(delivery._plain(stage / "bootstrap-delivery.json")) != report_stamp
                or delivery._stamp(delivery._plain(stage / "START_HERE_UK.txt")) != guide_stamp):
            raise ValueError("Bootstrap inputs changed before publication.")
        delivery._unchanged_directories(parents)
        if delivery._identity(delivery._plain(stage, directory=True)) != identity:
            raise ValueError("Bootstrap staging directory changed before publication.")
        if {path.name for path in stage.iterdir()} != {archive_name, "bootstrap-delivery.json", "START_HERE_UK.txt"}:
            raise ValueError("Unexpected bootstrap staging files.")
        delivery._publish(stage, output, parent_fd)
        stage = None
        return dict(report, output=str(output))
    finally:
        if stage is not None:
            delivery._cleanup(stage, identity, parent_fd)
        if parent_fd is not None:
            os.close(parent_fd)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--source-commit", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    print(json.dumps(create(args.bundle, args.source_commit, args.output), ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
