"""Install the exact owner bundle after acquiring two wheels on this PC.

The transfer contains neither selected NumPy nor PDFium wheel. Their original
publisher bytes are acquired only after consent, then the unchanged complete
bundle verifier and owner-local installer take over. Default invocation is a
read-only plan; no package index or mutable version resolution is used.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import ssl
import stat
import struct
import sys
import tempfile
import time
import types
import urllib.parse
import urllib.request
from uuid import uuid4

HERE = Path(__file__).absolute().parent
MANIFEST = "bootstrap-manifest.json"
MAX_METADATA = 8 * 1024 * 1024
MAX_TOTAL = 2 * 1024 ** 3 - 1
RESERVE = 512 * 1024 * 1024
DEPENDENCIES = (
    {
        "name": "numpy-2.3.5-cp311-cp311-win_amd64.whl",
        "url": "https://files.pythonhosted.org/packages/aa/44/9fe81ae1dcc29c531843852e2874080dc441338574ccc4306b39e2ff6e59/numpy-2.3.5-cp311-cp311-win_amd64.whl",
        "bytes": 13078442,
        "sha256": "a414504bef8945eae5f2d7cb7be2d4af77c5d1cb5e20b296c2c25b61dff2900c",
    },
    {
        "name": "pypdfium2-5.13.0-py3-none-win_amd64.whl",
        "url": "https://files.pythonhosted.org/packages/5d/99/a37b6b902457569468ed5908c94e56cb6c4032541f02cf89f723d42a9148/pypdfium2-5.13.0-py3-none-win_amd64.whl",
        "bytes": 3885553,
        "sha256": "47dcca2a8d507b5fd24f94c3c9d48fb379430f097bc20f01beff6c963ffbcedb",
    },
)
EXCLUDED = {"wheelhouse/" + item["name"]: item["sha256"] for item in DEPENDENCIES}
EXTRAS = frozenset(("SetupOnThisPC.cmd", "setup_deferred_install.py", "START_HERE_UK.txt"))


def _unique(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError("Duplicate bootstrap metadata field.")
        result[key] = value
    return result


def _plain(path, *, directory=False):
    info = path.lstat()
    kind = stat.S_ISDIR if directory else stat.S_ISREG
    if (not kind(info.st_mode) or path.is_symlink()
            or getattr(info, "st_file_attributes", 0) & 0x400
            or (not directory and info.st_nlink != 1)):
        raise ValueError("Use ordinary local paths without links: " + str(path))
    return info


def _path(value):
    path = Path(value).absolute()
    if ".." in path.parts or str(path).startswith(("\\\\", "//")):
        raise ValueError("Choose an ordinary local path without traversal.")
    if os.name == "nt" and (len(path.drive) != 2 or path.drive[1:] != ":"
                            or any(":" in part for part in path.parts[1:])):
        raise ValueError("Use an ordinary local Windows drive, not a network or device path.")
    for parent in reversed((path, *path.parents)):
        if os.path.lexists(parent):
            _plain(parent, directory=True)
    return path


def _stamp(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def _read(path, maximum=MAX_METADATA):
    before = _plain(path)
    if not 0 < before.st_size <= maximum:
        raise ValueError("Bootstrap metadata exceeds its size limit.")
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    with os.fdopen(os.open(path, flags), "rb") as stream:
        if _stamp(os.fstat(stream.fileno())) != _stamp(before):
            raise ValueError("Bootstrap input changed before reading.")
        raw = stream.read(maximum + 1)
        if (_stamp(os.fstat(stream.fileno())) != _stamp(before)
                or _stamp(_plain(path)) != _stamp(before) or len(raw) != before.st_size):
            raise ValueError("Bootstrap input changed while reading.")
    return raw


def _copy_verified(source, expected, destination=None):
    before = _plain(source)
    if before.st_size > MAX_TOTAL:
        raise ValueError("Bootstrap payload exceeds its byte budget.")
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    with os.fdopen(os.open(source, flags), "rb") as stream:
        if _stamp(os.fstat(stream.fileno())) != _stamp(before):
            raise ValueError("Bootstrap payload changed before reading.")
        digest, count = hashlib.sha256(), 0
        while block := stream.read(1024 * 1024):
            count += len(block)
            if count > before.st_size:
                raise ValueError("Bootstrap payload grew while reading.")
            digest.update(block)
            if destination is not None:
                destination.write(block)
        if (count != before.st_size or digest.hexdigest() != expected
                or _stamp(os.fstat(stream.fileno())) != _stamp(before)
                or _stamp(_plain(source)) != _stamp(before)):
            raise ValueError("Bootstrap payload identity differs: " + str(source))
    return count


def _relative(name):
    path = PurePosixPath(name) if isinstance(name, str) else None
    if (path is None or not name or path.is_absolute() or path.as_posix() != name
            or any(c in name for c in '\\:<>"|?*') or len(name) > 1024
            or any(ord(c) < 32 or ord(c) == 127 for c in name)
            or any(part in (".", "..") or part.endswith((" ", ".")) for part in path.parts)):
        raise ValueError("Invalid bootstrap payload path.")
    return path


def _load(path, expected, name):
    raw = _read(path, 2 * 1024 * 1024)
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError("The admitted setup helper changed.")
    module = types.ModuleType(name)
    module.__file__ = str(path)
    exec(compile(raw, str(path), "exec"), module.__dict__)
    return module


def admit(root):
    root = _path(root)
    raw = _read(root / MANIFEST)
    data = json.loads(raw, object_pairs_hook=_unique)
    if (type(data) is not dict or type(data.get("schema")) is not int or data["schema"] != 1
            or data.get("kind") != "owner-local-deferred-dependencies"
            or data.get("dependencies") != list(DEPENDENCIES)
            or any(not isinstance(data.get(key), str) or not re.fullmatch("[0-9a-f]{40}", data[key])
                   for key in ("source_commit", "source_tree"))):
        raise ValueError("The bootstrap does not select the reviewed exact dependencies.")
    files = data.get("files")
    if type(files) is not dict or not 1 <= len(files) <= 50000:
        raise ValueError("Invalid bootstrap file inventory.")
    for name, digest in files.items():
        _relative(name)
        if not isinstance(digest, str) or not re.fullmatch("[0-9a-f]{64}", digest):
            raise ValueError("Invalid bootstrap payload checksum.")
    if MANIFEST in files or not EXTRAS.issubset(files):
        raise ValueError("The bootstrap entrypoint inventory is incomplete.")
    total, seen = 0, set()
    for parent, directories, names in os.walk(root, followlinks=False):
        for directory in directories:
            _plain(Path(parent) / directory, directory=True)
        for name in names:
            path = Path(parent) / name
            relative = path.relative_to(root).as_posix()
            if relative == MANIFEST:
                continue
            if relative not in files:
                raise ValueError("Unlisted bootstrap payload: " + relative)
            total += _copy_verified(path, files[relative])
            seen.add(relative)
            if total > MAX_TOTAL:
                raise ValueError("Bootstrap payload exceeds its total byte budget.")
    if seen != set(files):
        raise ValueError("Bootstrap payload is incomplete.")
    payload = root / "payload"
    manifest_raw = _read(payload / "bundle-manifest.json")
    manifest = json.loads(manifest_raw, object_pairs_hook=_unique)
    if (type(manifest) is not dict or type(manifest.get("schema")) is not int or manifest["schema"] != 1
            or any(manifest.get(key) != data[key] for key in ("source_commit", "source_tree"))
            or hashlib.sha256(manifest_raw).hexdigest() != data.get("bundle_manifest_sha256")
            or type(manifest.get("files")) is not dict
            or any(manifest["files"].get(name) != digest for name, digest in EXCLUDED.items())):
        raise ValueError("The original bundle identity differs from the bootstrap.")
    projected = {"payload/" + name: digest for name, digest in manifest["files"].items()
                 if name not in EXCLUDED}
    projected["payload/bundle-manifest.json"] = data["bundle_manifest_sha256"]
    if {name: digest for name, digest in files.items() if name not in EXTRAS} != projected:
        raise ValueError("Only the two reviewed wheels may be absent from this bootstrap.")
    installer = _load(payload / "install_windows.py", manifest["files"]["install_windows.py"],
                      "resonance_deferred_offline_installer")
    installer._inventory_paths(manifest["files"])
    installer._inventory_paths(files)
    helper_path = "tools/install-setup/setup_local_install.py"
    helper = _load(payload / helper_path, manifest["files"][helper_path],
                   "resonance_deferred_local_installer")
    if _read(root / MANIFEST) != raw:
        raise ValueError("The bootstrap manifest changed during verification.")
    return {"root": root, "raw": raw, "data": data, "manifest": manifest,
            "payload": payload, "manifest_raw": manifest_raw,
            "installer": installer, "helper": helper, "payload_bytes": total}


def _remote_url(value):
    parsed = urllib.parse.urlsplit(value)
    if (parsed.scheme != "https" or parsed.hostname != "files.pythonhosted.org"
            or parsed.username is not None or parsed.password is not None
            or parsed.port not in (None, 443) or parsed.query or parsed.fragment
            or not parsed.path.startswith("/packages/")):
        raise ValueError("Dependency download left the reviewed publisher host.")
    return value


class _Redirects(urllib.request.HTTPRedirectHandler):
    max_redirections = 3
    max_repeats = 3

    def redirect_request(self, request, fp, code, message, headers, newurl):
        _remote_url(newurl)
        return super().redirect_request(request, fp, code, message, headers, newurl)


def _download(record, directory):
    if record not in DEPENDENCIES:
        raise ValueError("Only the two exact reviewed dependencies may be acquired.")
    directory = _path(directory)
    directory_owned = _stamp(_plain(directory, directory=True))[:2]
    target = directory / record["name"]
    if os.path.lexists(target):
        raise FileExistsError("A dependency destination already exists.")
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_default_certs()
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _Redirects(),
                                        urllib.request.HTTPSHandler(context=context))
    request = urllib.request.Request(_remote_url(record["url"]), headers={
        "User-Agent": "Resonance-owner-bootstrap/1", "Accept-Encoding": "identity"})
    descriptor, name = tempfile.mkstemp(prefix=".dependency-", suffix=".partial", dir=directory)
    stage, owned = Path(name), os.fstat(descriptor)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            digest, count = hashlib.sha256(), 0
            deadline = time.monotonic() + 180
            with opener.open(request, timeout=15) as response:
                _remote_url(response.geturl())
                if getattr(response, "status", 200) != 200:
                    raise ValueError("The dependency server did not return a complete response.")
                while True:
                    if time.monotonic() >= deadline:
                        raise TimeoutError("Dependency download exceeded its time budget.")
                    block = response.read1(min(1024 * 1024, record["bytes"] - count + 1))
                    if not block:
                        break
                    count += len(block)
                    if count > record["bytes"]:
                        raise ValueError("Dependency download exceeds its exact byte count.")
                    if shutil.disk_usage(directory).free < RESERVE + len(block):
                        raise OSError("Dependency download retained the free disk reserve.")
                    digest.update(block)
                    stream.write(block)
            if count != record["bytes"] or digest.hexdigest() != record["sha256"]:
                raise ValueError("Dependency checksum or exact byte count differs.")
            stream.flush()
            os.fsync(stream.fileno())
        if _stamp(_plain(stage))[:2] != _stamp(owned)[:2]:
            raise ValueError("The owned dependency stage was replaced.")
        _owned_tree(directory, directory_owned)
        from carr_library.file_publication import publish_file_no_replace
        publish_file_no_replace(stage, target)
        _owned_tree(directory, directory_owned)
        _copy_verified(target, record["sha256"])
        return target
    finally:
        if os.path.lexists(stage) and _stamp(stage.lstat())[:2] == _stamp(owned)[:2]:
            stage.unlink()


def _output(value, source):
    output = _path(value)
    if os.path.lexists(output):
        raise FileExistsError("Choose a new installation folder; existing files are retained.")
    if output.is_relative_to(source) or source.is_relative_to(output):
        raise ValueError("The new installation must be outside the original bootstrap.")
    return output


def _owned_tree(output, owned, bundle=None, bundle_owned=None):
    _path(output)
    if _stamp(_plain(output, directory=True))[:2] != owned:
        raise ValueError("The owned installation folder was replaced.")
    if bundle is not None and _stamp(_plain(bundle, directory=True))[:2] != bundle_owned:
        raise ValueError("The owned prepared bundle was replaced.")


def prepare(plan, output, *, owner=None):
    """Rehydrate only into a new local tree; keep the transfer unchanged."""
    output = _output(output, plan["root"])
    ancestor = output.parent
    while not ancestor.exists():
        ancestor = ancestor.parent
    if shutil.disk_usage(ancestor).free < plan["payload_bytes"] + sum(i["bytes"] for i in DEPENDENCIES) + RESERVE:
        raise OSError("Not enough space to prepare the separate local bundle.")
    output.parent.mkdir(parents=True, exist_ok=True)
    _path(output.parent)
    output.mkdir(mode=0o700, exist_ok=False)
    owned = _stamp(_plain(output, directory=True))[:2]
    if owner is not None:
        owner["identity"] = owned
    bundle = output / "prepared-bundle"
    bundle.mkdir(mode=0o700)
    bundle_owned = _stamp(_plain(bundle, directory=True))[:2]
    for name, digest in plan["manifest"]["files"].items():
        if name in EXCLUDED:
            continue
        _owned_tree(output, owned, bundle, bundle_owned)
        destination = bundle / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        _path(destination.parent)
        with destination.open("xb") as stream:
            _copy_verified(plan["payload"] / name, digest, stream)
        _owned_tree(output, owned, bundle, bundle_owned)
    with (bundle / "bundle-manifest.json").open("xb") as stream:
        stream.write(plan["manifest_raw"])
    if owner is not None:
        wheels = [name for name in plan["manifest"]["files"]
                  if name.startswith("wheelhouse/universal_research_library-") and name.endswith(".whl")]
        if len(wheels) != 1:
            raise ValueError("Exactly one admitted first-party application wheel is required.")
        _owned_tree(output, owned, bundle, bundle_owned)
        # Consent may have taken time. Import only the freshly copied and
        # checked first-party bytes in the owned tree, never the old input path.
        _copy_verified(bundle / wheels[0], plan["manifest"]["files"][wheels[0]])
        owner["factory"] = plan["helper"]._job_factory(bundle / wheels[0])
    for record in DEPENDENCIES:
        _owned_tree(output, owned, bundle, bundle_owned)
        print("Завантажую локальний компонент: " + record["name"], flush=True)
        _download(record, bundle / "wheelhouse")
        _owned_tree(output, owned, bundle, bundle_owned)
    if _read(plan["root"] / MANIFEST) != plan["raw"]:
        raise ValueError("The original bootstrap changed during preparation.")
    plan["installer"].verify(bundle, manifest_bytes=plan["manifest_raw"])
    _owned_tree(output, owned, bundle, bundle_owned)
    return bundle


def _default_output():
    base = os.environ.get("LOCALAPPDATA")
    if not base:
        raise ValueError("LOCALAPPDATA is unavailable; choose --output.")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    return Path(base) / "Resonance" / "installations" / (stamp + "-" + uuid4().hex[:8])


def _show_setup_diagnostics(output, owner, helper):
    """Display bounded child diagnostics, never treat them as install authority."""
    _owned_tree(output, owner["identity"])
    log = output / ".setup" / "owner-local-install.log"
    _path(log.parent)
    raw = _read(log, helper.LOG_BYTES)
    _owned_tree(output, owner["identity"])
    print("\nОстанні повідомлення локального майстра:", file=sys.stderr)
    print(raw[-8192:].decode("utf-8", errors="replace"), file=sys.stderr)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="New local preparation and installation folder.")
    parser.add_argument("--with-audio", action="store_true", help="Also prepare reviewed FFmpeg locally.")
    parser.add_argument("--prepare-only", action="store_true", help="Verify reconstructed local bundle without installing.")
    consent = parser.add_mutually_exclusive_group()
    consent.add_argument("--interactive", action="store_true")
    consent.add_argument("--download", action="store_true", help="Explicit consent to the displayed fixed downloads.")
    args = parser.parse_args(argv)
    report, output, owner = None, None, {}
    try:
        print("Перевіряю початковий комплект Resonance...", flush=True)
        plan = admit(HERE)
        output = _output(args.output if args.output is not None else _default_output(), plan["root"])
        helper, installer = plan["helper"], plan["installer"]
        print("Resonance: встановлення поточної програми на цьому комп’ютері.")
        print("Потрібен інтернет для підготовки. Після встановлення основні функції працюють локально.")
        for record in DEPENDENCIES:
            print("Локальний компонент: " + record["name"] + "; байтів: " + str(record["bytes"]))
            print("Джерело: " + record["url"] + "; SHA-256: " + record["sha256"])
        helper._show_plan({"root": plan["payload"], "manifest": plan["manifest"],
                          "installer": installer, "proof": plan["data"],
                          "inputs": helper._inputs(plan["payload"], plan["manifest"], installer)},
                         output / "installed", args.with_audio)
        if not args.download:
            if not args.interactive:
                print("Лише план: завантаження та встановлення ще не почалися.")
                return 0
            if input("Введіть YES, щоб завантажити перелічені компоненти та встановити Resonance: ").strip() != "YES":
                print("Скасовано. Наявні файли збережено.")
                return 0
        if (sys.platform != "win32" or struct.calcsize("P") != 8 or sys.version_info[:2] != (3, 11)
                or not os.path.samefile(sys.executable, plan["payload"] / "runtime/python.exe")):
            raise ValueError("Run SetupOnThisPC.cmd with the included Windows x64 Python 3.11.")
        report = {"schema": 1, "status": "FAIL", "source_commit": plan["data"]["source_commit"],
                  "source_tree": plan["data"]["source_tree"], "steps": [],
                  "distribution": "LOCAL_ONLY_AFTER_DEPENDENCY_ACQUISITION"}
        bundle = prepare(plan, output, owner=owner)
        factory = owner["factory"]
        report["prepared_bundle"] = str(bundle)
        report["bundle_manifest_sha256"] = plan["data"]["bundle_manifest_sha256"]
        if args.prepare_only:
            report["status"] = "PREPARED_NOT_INSTALLED"
            print("Локальний комплект перевірено. Встановлення ще не виконано: " + str(bundle))
            return 0
        logs = output / ".setup"
        logs.mkdir()
        command = [bundle / "runtime/python.exe", "-I", "-B", "-X", "utf8",
                   bundle / "tools/install-setup/setup_local_install.py", "--download",
                   "--output", output / "installed"]
        if args.with_audio:
            command.append("--with-audio")
        helper._run(command, stage="owner-local-install", work=logs, factory=factory,
                    receipt=report, timeout=3600)
        installed = json.loads(_read(output / "installed/local-install-receipt.json"), object_pairs_hook=_unique)
        if (installed.get("status") != "PASS" or installed.get("installation") != "PASS"
                or installed.get("source_commit") != report["source_commit"]
                or installed.get("source_tree") != report["source_tree"]
                or (args.with_audio and installed.get("audio") != "PASS")):
            raise ValueError("The original owner installer did not confirm this exact installation.")
        report.update(status="PASS", launcher=installed["launcher"], audio=installed["audio"])
        print("Встановлення завершено. Відкрийте: " + installed["launcher"])
        print("Журнал встановлення: " + str(output / "installed/local-install-receipt.json"))
        return 0
    except EOFError:
        print("Скасовано: підтвердження не отримано.")
        return 0
    except KeyboardInterrupt:
        if report is not None:
            report["status"] = "INTERRUPTED"
        print("Підготовку перервано. Збережіть нову папку та журнали.", file=sys.stderr)
        return 130
    except Exception as error:
        if report is not None:
            report["error"] = type(error).__name__ + ": " + str(error)
        print("Встановлення не завершено: " + str(error), file=sys.stderr)
        if (report is not None and output is not None and "identity" in owner
                and any(step.get("name") == "owner-local-install" for step in report["steps"])):
            try:
                _show_setup_diagnostics(output, owner, helper)
            except Exception:
                print("Повідомлення майстра недоступні; збережені журнали потрібно перевірити окремо.",
                      file=sys.stderr)
        print("Збережіть нову папку та журнали. Дотримуйтеся вказівок локального майстра "
              "щодо відновлення окремого компонента або повторного встановлення.", file=sys.stderr)
        return 1
    finally:
        if report is not None and output is not None and "identity" in owner:
            _owned_tree(output, owner["identity"])
            with (output / "owner-bootstrap-receipt.json").open("x", encoding="utf-8") as stream:
                json.dump(report, stream, ensure_ascii=False, indent=2)
                stream.write("\n")


if __name__ == "__main__":
    raise SystemExit(main())
