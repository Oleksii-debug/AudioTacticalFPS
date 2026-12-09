"""Prepare the selected source on the owner's Windows PC, then open its installer.

This first-party helper contains no application or third-party runtime payload.
It reuses the existing local-only assembler and leaves its transfer restrictions
and the installer's separate consent intact. A returned installer is not READY.
"""
from __future__ import annotations

import argparse
import codecs
from dataclasses import dataclass
import hashlib
import importlib.util
import json
import os
from pathlib import Path, PurePosixPath
import platform
import re
import stat
import struct
import subprocess
import sys
import tarfile
import time
import types
import urllib.request
import zipfile

REPOSITORY = "https://github.com/Oleksii-debug/AudioTacticalFPS.git"
KIT_FILES = ("source_setup.py", "source-setup-tools.lock", "StartFromSource.cmd", "README_UK.txt")
PYTHON = {
    "url": "https://github.com/astral-sh/python-build-standalone/releases/download/20261110/cpython-3.11.18%2B20261110-x86_64-pc-windows-msvc-install_only_stripped.tar.gz",
    "sha256": "f31751f4a8483f5ac7cd77ad83f8dfb80d9f2a7245bff1585e27516c777fb46f",
}
MINGIT = {
    "url": "https://github.com/git-for-windows/git/releases/download/v2.56.1.windows.2/MinGit-2.56.1.2-64-bit.zip",
    "size": 52686313,
    "sha256": "e9a9cad9be796c049d2bf709aadb728d85615011675b8e0c67548bda66f30d28",
}
MAX_LOG_BYTES = 16 * 1024 * 1024
_RETAINED_PROCESSES = []


@dataclass(frozen=True)
class Plan:
    kit: Path
    work: Path
    source_commit: str


def _require_host():
    if os.environ.get("CI") or os.environ.get("GITHUB_ACTIONS"):
        raise ValueError("Ця підготовка призначена для ПК власника, а не для CI.")
    if (sys.platform != "win32" or struct.calcsize("P") != 8 or
            platform.machine().lower() not in {"amd64", "x86_64"} or
            sys.version_info[:2] != (3, 11) or sys.implementation.name != "cpython"):
        raise ValueError("Потрібні Windows x64 та перевірений CPython 3.11 із цього комплекту.")


def _plain(path: Path, *, directory=False) -> Path:
    path = path.absolute()
    for item in (path, *path.parents):
        info = item.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
            raise ValueError(f"Посилання або reparse point не дозволено: {item}")
    if not (path.is_dir() if directory else path.is_file()):
        raise ValueError(f"Неправильний тип файла або папки: {path}")
    return path.resolve(strict=True)


def _digest(path: Path) -> str:
    with _plain(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _unique(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError(f"Повторне поле JSON: {key}")
        result[key] = value
    return result


def _json(path: Path):
    raw = _plain(path).read_bytes()
    if len(raw) > 1024 * 1024:
        raise ValueError("Завеликий файл метаданих.")
    value = json.loads(raw, object_pairs_hook=_unique)
    if not isinstance(value, dict):
        raise ValueError("Метадані мають бути об'єктом JSON.")
    return value


def _check_lock(path: Path):
    records = re.sub(r"\\\r?\n", " ", path.read_text(encoding="utf-8"))
    seen = set()
    for record in records.splitlines():
        record = record.strip()
        if not record or record.startswith("#"):
            continue
        match = re.fullmatch(r"([A-Za-z0-9][A-Za-z0-9._-]*)==([A-Za-z0-9.!+_-]+)"
                             r"(?:\s+--hash=sha256:[0-9a-f]{64})+", record)
        if not match:
            raise ValueError("Кожен інструмент потребує точної версії та SHA256; інші pip-вказівки заборонені.")
        name = re.sub(r"[-_.]+", "-", match[1]).lower()
        if name in seen:
            raise ValueError("Повторний інструмент у списку залежностей.")
        seen.add(name)
    if not {"setuptools", "wheel", "packaging", "zstandard", "huggingface-hub"} <= seen:
        raise ValueError("Неповний перевірений список інструментів.")


def load_plan(kit: Path, work: Path) -> Plan:
    """Validate local inputs only; no downloads, processes or writes."""
    _require_host()
    kit, work = _plain(Path(kit), directory=True), _plain(Path(work), directory=True)
    local = os.environ.get("LOCALAPPDATA")
    if not local or work.parent != _plain(Path(local) / "ResonanceSetup", directory=True):
        raise ValueError("Потрібна нова папка ResonanceSetup у LOCALAPPDATA.")
    if not re.fullmatch(r"[0-9a-f]{32}", work.name):
        raise ValueError("Потрібна нова окрема папка, створена StartFromSource.cmd.")
    if {item.name for item in work.iterdir()} != {"python", "python.tar.gz"}:
        raise ValueError("Папка підготовки вже використана. Запустіть StartFromSource.cmd знову.")
    metadata = _json(kit / "source-setup.json")
    if (type(metadata.get("schema")) is not int or metadata["schema"] != 1 or
            metadata.get("repository") != REPOSITORY or
            not isinstance(metadata.get("source_commit"), str) or
            not re.fullmatch(r"[0-9a-f]{40}", metadata["source_commit"]) or
            not isinstance(metadata.get("files"), dict) or set(metadata["files"]) != set(KIT_FILES)):
        raise ValueError("Комплект не містить точної версії та повного списку перевірених файлів.")
    for name in KIT_FILES:
        digest = metadata["files"][name]
        if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest) or _digest(kit / name) != digest:
            raise ValueError(f"Файл комплекту змінений або пошкоджений: {name}")
    if _digest(Path(__file__)) != metadata["files"]["source_setup.py"]:
        raise ValueError("Запущений helper не відповідає перевіреному комплекту.")
    _check_lock(kit / "source-setup-tools.lock")
    archive, executable = work / "python.tar.gz", _plain(work / "python/python.exe")
    if Path(sys.executable).absolute() != executable or _plain(Path(sys.executable)) != executable:
        raise ValueError("Запускайте перевірений Python через StartFromSource.cmd.")
    with _plain(archive).open("rb") as stream:
        if (hashlib.file_digest(stream, "sha256").hexdigest() != PYTHON["sha256"] or
                ("size" in PYTHON and os.fstat(stream.fileno()).st_size != PYTHON["size"])):
            raise ValueError("Архів Python не відповідає зафіксованій версії.")
        stream.seek(0)
        with tarfile.open(fileobj=stream, mode="r:gz") as packed:
            members = [member for member in packed if member.name == "python/python.exe"]
            if len(members) != 1 or not members[0].isfile():
                raise ValueError("Архів не містить однозначного python/python.exe.")
            with packed.extractfile(members[0]) as member:
                if hashlib.file_digest(member, "sha256").hexdigest() != _digest(executable):
                    raise ValueError("Розпакований Python відрізняється від перевіреного архіву.")
    return Plan(kit, work, metadata["source_commit"])


def show_plan(plan: Plan):
    print(f"Версія Резонансу: {plan.source_commit}\nПапка підготовки: {plan.work}")
    print("Буде отримано точні вихідні файли та перевірені інструменти. "
          "Підготовка виконується лише на цьому ПК. Потім відкриється штатний інсталятор "
          "із власним підтвердженням. Потрібні інтернет, вільне місце й час.")


def _download(record: dict, destination: Path):
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(destination)
    partial = destination.with_name(destination.name + ".part")
    # No inherited proxy settings or credentials; only the pinned public URL.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with partial.open("xb") as output:
        try:
            with opener.open(record["url"], timeout=60) as response:
                if not response.geturl().startswith("https://"):
                    raise ValueError("Завантаження має залишатися HTTPS.")
                size, digest = 0, hashlib.sha256()
                while chunk := response.read(1024 * 1024):
                    size += len(chunk)
                    if size > record["size"]:
                        raise ValueError("Завантажений інструмент перевищує зафіксований розмір.")
                    digest.update(chunk)
                    output.write(chunk)
                if size != record["size"] or digest.hexdigest() != record["sha256"]:
                    raise ValueError("SHA256 або розмір завантаженого інструмента не збігається.")
        except BaseException:
            output.close()
            partial.unlink()
            raise
    # Windows rename refuses an existing destination; never replace user files.
    partial.rename(destination)


def _extract_git(archive: Path, destination: Path):
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(destination)
    with _plain(archive).open("rb") as stream:
        if os.fstat(stream.fileno()).st_size != MINGIT["size"] or hashlib.file_digest(stream, "sha256").hexdigest() != MINGIT["sha256"]:
            raise ValueError("Архів Git відрізняється від зафіксованого інструмента.")
        stream.seek(0)
        with zipfile.ZipFile(stream) as packed:
            seen = set()
            for entry in packed.infolist():
                name, path = entry.filename, PurePosixPath(entry.filename)
                canonical = path.as_posix() + ("/" if entry.is_dir() else "")
                kind = stat.S_IFMT(entry.external_attr >> 16)
                if (entry.orig_filename != name or not path.parts or path.is_absolute() or "\\" in name or
                        name != canonical or any(part in (".", "..") or ":" in part or part.rstrip(" .") != part or
                        re.fullmatch(r"(?i)(?:con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\..*)?", part) for part in path.parts) or
                        kind not in (0, stat.S_IFREG, stat.S_IFDIR) or name.rstrip("/").casefold() in seen):
                    raise ValueError("Архів Git містить неоднозначний або небезпечний шлях.")
                seen.add(name.rstrip("/").casefold())
            destination.mkdir(exist_ok=False)
            packed.extractall(destination)
    _plain(destination / "cmd/git.exe")


def _environment(work: Path) -> dict:
    root = _plain(Path(os.environ["SystemRoot"]), directory=True)
    environment = {key: os.environ[key] for key in ("SystemRoot", "WINDIR", "LOCALAPPDATA") if key in os.environ}
    environment.update({
        "PATH": os.pathsep.join(map(str, (work / "git/cmd", work / "python", root / "System32", root,
                                          root / "System32/WindowsPowerShell/v1.0"))),
        "COMSPEC": str(root / "System32/cmd.exe"), "TEMP": str(work / "tmp"), "TMP": str(work / "tmp"),
        "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_SYSTEM": os.devnull, "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "Never",
        "GIT_CONFIG_COUNT": "2", "GIT_CONFIG_KEY_0": "credential.helper", "GIT_CONFIG_VALUE_0": "",
        "GIT_CONFIG_KEY_1": "core.hooksPath", "GIT_CONFIG_VALUE_1": str(work / "empty"),
        "PIP_CONFIG_FILE": os.devnull, "PIP_NO_INPUT": "1", "PIP_DISABLE_PIP_VERSION_CHECK": "1",
        "PIP_INDEX_URL": "https://pypi.org/simple", "PIP_CACHE_DIR": str(work / "pip-cache"),
        "PYTHONUTF8": "1", "PYTHONUNBUFFERED": "1", "PYTHONDONTWRITEBYTECODE": "1",
        "HF_HOME": str(work / "model-cache"), "HF_HUB_DISABLE_IMPLICIT_TOKEN": "1", "HF_HUB_DISABLE_TELEMETRY": "1",
    })
    return environment


def _run(arguments, *, cwd: Path, env: dict, log: Path) -> str:
    """Keep prompts visible without waiting for a newline; inherit owner stdin."""
    tail = bytearray()
    decoder = codecs.getincrementaldecoder("utf-8")("replace")
    with log.open("xb") as output:
        process = subprocess.Popen(list(map(str, arguments)), cwd=cwd, env=env,
                                   stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        try:
            while chunk := process.stdout.read1(65536):
                output.write(chunk)
                output.flush()
                print(decoder.decode(chunk), end="", flush=True)
                tail.extend(chunk)
                del tail[:-65536]
            print(decoder.decode(b"", final=True), end="", flush=True)
            if process.wait() != 0:
                raise RuntimeError(f"Крок завершився з кодом {process.returncode}. Журнал: {log}")
        except BaseException:
            if process.poll() is None:
                process.terminate()
                process.wait(timeout=10)
            raise
        finally:
            process.stdout.close()
    return tail.decode("utf-8", errors="replace").strip()


def _job_process(source: Path):
    """Load the existing stdlib-only job owner without application initialization."""
    import sys as runtime_sys
    name = "_resonance_source_setup_owned_audio"
    if name in runtime_sys.modules:
        raise ValueError("Власник процесів уже завантажений. Почніть нову підготовку.")
    directory = _plain(source / "carr-library/src/carr_library/audio", directory=True)
    package = types.ModuleType(name)
    package.__path__ = [str(directory)]
    package.__package__ = name
    runtime_sys.modules[name] = package
    # Eagerly load cleanup support as well, so constructor failure can retain
    # native ownership through the unchanged module's relative import.
    for leaf in ("capture_types", "cleanup", "windows_job"):
        qualified = name + "." + leaf
        spec = importlib.util.spec_from_file_location(qualified, _plain(directory / (leaf + ".py")))
        module = importlib.util.module_from_spec(spec)
        runtime_sys.modules[qualified] = module
        spec.loader.exec_module(module)
    return module.JobProcess


def _owned_run(arguments, *, cwd: Path, env: dict, log: Path, job_process, timeout=600) -> str:
    """Reuse Windows job ownership for noninteractive tools and all descendants."""
    tail = bytearray()
    decoder = codecs.getincrementaldecoder("utf-8")("replace")
    process = None
    with log.open("xb") as output, log.open("rb") as reader:
        def display():
            while True:
                if os.fstat(output.fileno()).st_size > MAX_LOG_BYTES:
                    raise ValueError(f"Крок перевищив ліміт журналу. Журнал: {log}")
                chunk = reader.read(65536)
                if not chunk:
                    return
                print(decoder.decode(chunk), end="", flush=True)
                tail.extend(chunk)
                del tail[:-65536]
        try:
            process = job_process(list(map(str, arguments)), cwd=str(cwd), env=env,
                                  stdout=output, stderr=output)
            _RETAINED_PROCESSES.append(process)
            deadline = time.monotonic() + timeout
            while True:
                display()
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError(f"Крок перевищив час очікування. Журнал: {log}")
                try:
                    code = process.wait(timeout=min(.2, remaining))
                    break
                except subprocess.TimeoutExpired:
                    continue
            display()
            print(decoder.decode(b"", final=True), end="", flush=True)
            if code:
                raise RuntimeError(f"Крок завершився з кодом {code}. Журнал: {log}")
        finally:
            if process is not None:
                # The existing owner confirms termination of its exact family.
                # A failed close keeps its handle alive and propagates failure.
                process.close()
                _RETAINED_PROCESSES.remove(process)
    return tail.decode("utf-8", errors="replace").strip()


def _admit_assembly(plan: Plan, source: Path) -> Path:
    assembly = plan.work / "assembly"
    receipt = _json(assembly / "assembly.json")
    base = _plain(assembly / "local-only-base", directory=True)
    expected = {"schema": 1, "status": "LOCAL_ONLY_ASSEMBLED_NOT_QUALIFIED",
                "distribution": "PROHIBITED_LOCAL_ONLY", "source_commit": plan.source_commit,
                "installation_route": "owner-local", "setup_entrypoint": "SetupOnThisPC.cmd",
                "local_native_runtime": "NOT_TRANSFERRED", "local_audio_runtime": "NOT_TRANSFERRED"}
    if (any(receipt.get(key) != value for key, value in expected.items()) or
            type(receipt.get("schema")) is not int or Path(receipt.get("bundle", "")) != base or
            receipt.get("manifest_sha256") != _digest(base / "bundle-manifest.json") or
            _digest(base / "SetupOnThisPC.cmd") != _digest(source / "carr-library/packaging/SetupOnThisPC.cmd")):
        raise ValueError("Результат збирача не відповідає вибраній локальній версії. Інсталятор не запущено.")
    return base


def _check_source_kit(plan: Plan, source: Path):
    packaging = source / "carr-library/packaging"
    for name in ("source_setup.py", "source-setup-tools.lock"):
        if _digest(packaging / name) != _digest(plan.kit / name):
            raise ValueError(f"Комплект не відповідає вибраним вихідним файлам: {name}")
    python = _json(packaging / "windows-python.json").get("download", {})
    if (not isinstance(python, dict) or python.get("url") != PYTHON["url"] or
            python.get("sha256") != PYTHON["sha256"] or
            (python.get("major"), python.get("minor"), python.get("os")) != (3, 11, "windows") or
            not isinstance(python.get("arch"), dict) or python["arch"].get("family") != "x86_64"):
        raise ValueError("Зафіксований Python відрізняється від вибраної версії вихідного коду.")


def run_plan(plan: Plan):
    if load_plan(plan.kit, plan.work) != plan:
        raise ValueError("План змінився після підтвердження.")
    work, source = plan.work, plan.work / "source"
    for name in ("logs", "tmp", "empty"):
        (work / name).mkdir(exist_ok=False)
    receipt = {"schema": 1, "source_commit": plan.source_commit, "distribution": "PROHIBITED_LOCAL_ONLY"}
    stage = "git-download"
    try:
        env = _environment(work)
        print("Крок 4. Отримання перевіреного Git.", flush=True)
        archive = work / "mingit.zip"
        _download(MINGIT, archive)
        _extract_git(archive, work / "git")
        git = [work / "git/cmd/git.exe", "-c", "core.autocrlf=false", "-c", "protocol.file.allow=never",
               "-c", "protocol.ext.allow=never", "-c", "init.templateDir=" + str(work / "empty")]
        def execute(label, arguments, cwd=work, *, owned=False, timeout=600):
            nonlocal stage
            stage = label
            if owned:
                return _owned_run(arguments, cwd=cwd, env=env, log=work / "logs" / (label + ".log"),
                                  job_process=job_process, timeout=timeout)
            return _run(arguments, cwd=cwd, env=env, log=work / "logs" / (label + ".log"))
        print("Крок 5. Отримання точної версії вихідних файлів.", flush=True)
        execute("git-init", [*git, "init", str(source)])
        execute("git-remote", [*git, "remote", "add", "origin", REPOSITORY], source)
        execute("git-fetch", [*git, "fetch", "--depth=1", "--no-tags", "origin", plan.source_commit], source)
        execute("git-checkout", [*git, "checkout", "--detach", "FETCH_HEAD"], source)
        if execute("git-head", [*git, "rev-parse", "HEAD"], source) != plan.source_commit:
            raise ValueError("Отримана версія Git не збігається з вибраною.")
        if execute("git-status", [*git, "status", "--porcelain=v1", "--untracked-files=all", "--ignored=matching"], source):
            raise ValueError("Отримані вихідні файли не є чистою точною версією.")
        stage = "source-kit-binding"
        _check_source_kit(plan, source)
        job_process = _job_process(source)
        print("Крок 6. Підготовка перевірених інструментів збирача.", flush=True)
        toolenv = work / "toolenv"
        execute("create-tools", [sys.executable, "-I", "-B", "-m", "venv", toolenv], owned=True)
        python = _plain(toolenv / "Scripts/python.exe")
        execute("install-tools", [python, "-I", "-B", "-m", "pip", "--isolated", "--cache-dir", work / "pip-cache", "install", "--no-input",
                                  "--only-binary=:all:", "--no-deps", "--require-hashes", "--index-url", "https://pypi.org/simple",
                                  "-r", plan.kit / "source-setup-tools.lock"], owned=True)
        execute("check-tools", [python, "-I", "-B", "-m", "pip", "--isolated", "check"], owned=True)
        print("Крок 7. Штатна підготовка локального комплекту. Журнали: " + str(work / "logs"), flush=True)
        product = _plain(source / "carr-library", directory=True)
        assembler = _plain(product / "packaging/assemble_owner_delivery.py")
        execute("assemble-local", [python, "-I", "-B", assembler, "--local-only", "--source-commit",
                                   plan.source_commit, "--work", work / "assembly"], product, owned=True, timeout=7200)
        stage = "admit-assembly"
        base = _admit_assembly(plan, source)
        print("Крок 8. Відкривається штатний інсталятор. Прочитайте його план і підтвердьте встановлення.", flush=True)
        execute("installer", [_plain(Path(env["COMSPEC"])), "/d", "/c", "SetupOnThisPC.cmd"], base)
        receipt.update(status="INSTALLER_RETURNED", assembly_receipt=str(work / "assembly/assembly.json"),
                       installation="SEE_INSTALLER_RESULT_NOT_INFERRED", bundle=str(base))
        print("Запуск інсталятора завершився. Його результат і шлях програми наведені вище.")
    except (Exception, KeyboardInterrupt) as error:
        receipt.update(status="CANCELLED" if isinstance(error, KeyboardInterrupt) else "FAIL", stage=stage, error=str(error))
        if _RETAINED_PROCESSES or getattr(error, "cleanup_owner", None) is not None:
            receipt["process_cleanup"] = "UNCONFIRMED"
        raise
    finally:
        with (work / "source-setup-receipt.json").open("x", encoding="utf-8") as output:
            json.dump(receipt, output, ensure_ascii=False, indent=2)
            output.write("\n")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kit", required=True, type=Path)
    parser.add_argument("--work", required=True, type=Path)
    consent = parser.add_mutually_exclusive_group()
    consent.add_argument("--interactive", action="store_true")
    consent.add_argument("--download", action="store_true", help="Consent already given by StartFromSource.cmd.")
    args = parser.parse_args(argv)
    try:
        plan = load_plan(args.kit, args.work)
        show_plan(plan)
        if not (args.interactive or args.download):
            return 0
        if args.interactive and input("Для початку введіть YES і натисніть Enter: ") != "YES":
            print("Підготовку скасовано. Завантаження не розпочато.")
            return 130
        run_plan(plan)
        return 0
    except (EOFError, KeyboardInterrupt):
        print("Підготовку скасовано. Наявні журнали збережено в папці підготовки.")
        return 130
    except Exception as error:
        print(f"Підготовка не завершена: {error}\nПапка для перевірки: {args.work}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
