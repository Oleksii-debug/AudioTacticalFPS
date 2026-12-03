"""Build a small, binary-restricted online setup kit from an exact sealed core.

Only the first-party wheel/EXE, setup source and text evidence enter this ZIP.
All Python, third-party wheels, OCR/source archives and native inputs are fetched
and verified on the owner's machine. The original bundle manifest is unchanged.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import urllib.parse
import urllib.request

HERE = Path(__file__).resolve().parent


def module(name):
    spec = importlib.util.spec_from_file_location("resonance_online_build_" + name, HERE / (name + ".py"))
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


online = module("online_setup")
bundle_builder = module("build_windows_bundle")
delivery = module("create_delivery")


def carried(name):
    """An explicit core partition, never a license decision based on a flag."""
    if name.startswith("runtime/") or name == "ocr-corresponding-source.tar":
        return False
    if name.startswith("ocr/"):
        return name == "ocr/ocr-manifest.json"
    if name.startswith("wheelhouse/"):
        return bool(re.fullmatch(r"wheelhouse/universal_research_library-[^/]+\.whl", name))
    if name.split("/", 1)[0].casefold() in ("native-runtime", "audio-runtime", "models"):
        raise ValueError("Owner-local binaries must not enter the online setup kit.")
    return True


def allowed_payload(name, raw):
    if name == "ResearchLibrary.exe" or re.fullmatch(
            r"wheelhouse/universal_research_library-[^/]+\.whl", name):
        return
    if not carried(name):
        raise ValueError("Third-party binary payload is excluded from the online kit.")
    if b"\0" in raw:
        raise ValueError("Only first-party executables and text may be transferred in this kit.")
    raw.decode("utf-8")


def fetch_pypi(name, version):
    url = "https://pypi.org/pypi/" + urllib.parse.quote(name, safe="") + "/" + urllib.parse.quote(version, safe="") + "/json"
    request = urllib.request.Request(url, headers={"Accept": "application/json",
                                                 "User-Agent": "Resonance-online-kit-builder/1"})
    with urllib.request.urlopen(request, timeout=30) as response:
        if urllib.parse.urlsplit(response.geturl()).hostname != "pypi.org":
            raise ValueError("The fixed wheel metadata left PyPI.")
        raw = response.read(8 * 1024 * 1024 + 1)
    if len(raw) > 8 * 1024 * 1024:
        raise ValueError("PyPI wheel metadata exceeds its bound.")
    return json.loads(raw)


def selected_wheel_record(path, checksum, release):
    matches = [item for item in release.get("urls", [])
               if item.get("filename") == path.name and item.get("packagetype") == "bdist_wheel"]
    if len(matches) != 1:
        raise ValueError("PyPI does not expose exactly the selected locked Windows wheel.")
    item = matches[0]
    expected = dict(size=item.get("size"), sha256=item.get("digests", {}).get("sha256"))
    online._checksum(expected)
    if expected["sha256"] != checksum:
        raise ValueError("PyPI wheel identity differs from the original core manifest.")
    online.checked(path, expected, maximum=online.MAX_DOWNLOAD)
    online.remote_url(item["url"])
    if urllib.parse.unquote(urllib.parse.urlsplit(item["url"]).path.rsplit("/", 1)[-1]) != path.name:
        raise ValueError("PyPI wheel URL does not name the exact selected wheel.")
    return dict(filename="wheelhouse/" + path.name, url=item["url"], **expected)


def wheel_records(bundle, manifest):
    pins = bundle_builder.read_lock(HERE / "windows-semantic-cp311.lock")
    if len(pins) != 55:
        raise ValueError("The online installer requires the reviewed 55-dependency profile.")
    records, seen = [], set()
    for name in sorted(manifest["files"]):
        if not name.startswith("wheelhouse/") or carried(name):
            continue
        path = bundle / name
        distribution, version, _, _ = bundle_builder.parse_wheel_filename(path.name)
        digest = manifest["files"][name]
        if (distribution not in pins or distribution in seen or str(version) != pins[distribution][0]
                or digest not in pins[distribution][1]):
            raise ValueError("Selected online wheel is not admitted by the unchanged dependency lock.")
        seen.add(distribution)
        records.append(selected_wheel_record(path, digest, fetch_pypi(str(distribution), str(version))))
    if seen != set(pins):
        raise ValueError("The online installer cannot reconstruct the complete selected wheelhouse.")
    return records


def render_command(template, *, python, helper_sha, python_exe_sha):
    values = {"PYTHON_URL": python["url"].replace("%", "%%"), "PYTHON_SHA": python["sha256"],
              "PYTHON_SIZE": str(python["size"]), "SETUP_SHA": helper_sha,
              "PYTHON_EXE_SHA": python_exe_sha}
    for key, value in values.items():
        if "'" in value or '"' in value or "\r" in value or "\n" in value:
            raise ValueError("Bootstrap constants must be literal fixed data.")
        template = template.replace("@@" + key + "@@", value)
    if "@@" in template:
        raise ValueError("Unresolved online bootstrap placeholder.")
    command = next(part for part in template.split("\n") if "powershell.exe" in part)
    if len(command) > 8000:
        raise ValueError("The literal PowerShell bootstrap exceeds CMD's command limit.")
    return template.replace("\r\n", "\n").replace("\n", "\r\n").encode("utf-8")


def build(bundle, python_archive, output, commit):
    bundle, python_archive, output = (Path(p).absolute() for p in (bundle, python_archive, output))
    online.directory(bundle)
    online.directory(output.parent)
    if (os.path.lexists(output) or output.is_relative_to(bundle) or bundle.is_relative_to(output)):
        raise ValueError("Use a new kit output outside the sealed core.")
    verifier = delivery._trusted_installer()
    raw = verifier._read_metadata(bundle, bundle / "bundle-manifest.json", verifier.MAX_MANIFEST)
    manifest = verifier._manifest(bundle, raw)
    if manifest.get("source_commit") != commit or not re.fullmatch("[0-9a-f]{40}", commit):
        raise ValueError("The online kit must name the exact source-bound core.")
    if (any(manifest.get(flag) is not True
            for flag in ("bundled_python", "bundled_ocr", "bundled_launcher"))
            or manifest.get("bundled_model", False) is not False):
        raise ValueError("The complete core with Python, OCR and the native launcher is required.")
    delivery._require_transferable_runtime_inventory(manifest)
    verifier.verify(bundle, manifest_bytes=raw)
    source = module("res10_private_package")
    source.source(commit)
    provenance_raw = verifier._read_metadata(bundle, bundle / "python-provenance.json", online.MAX_METADATA,
                                             expected=manifest["files"]["python-provenance.json"])
    provenance = verifier._decode_metadata(provenance_raw)["download"]
    if (provenance["url"] != json.loads((HERE / "windows-python.json").read_bytes())["download"]["url"]
            or provenance["sha256"] != json.loads((HERE / "windows-python.json").read_bytes())["download"]["sha256"]):
        raise ValueError("The selected Python differs from the reviewed build provenance.")
    python = dict(url=provenance["url"], **online.checked(python_archive, maximum=online.MAX_DOWNLOAD))
    if python["sha256"] != provenance["sha256"]:
        raise ValueError("The selected bootstrap archive differs from the exact core Python.")
    bootstrap_probe = dict(status="NOT_RUN", reason="The assembly host is not Windows.")
    if sys.platform == "win32":
        bootstrap_probe = module("probe_online_bootstrap").probe(
            (HERE / "OnlineInstall.cmd").read_text(encoding="utf-8"), output.parent)
    wheels = wheel_records(bundle, manifest)
    with tempfile.TemporaryDirectory(prefix=".resonance-online-kit-", dir=output.parent) as temporary:
        ready = Path(temporary) / "ready"
        kit = ready / "kit"
        kit.mkdir(parents=True)
        for name, checksum in manifest["files"].items():
            if not carried(name):
                continue
            with online._reader(bundle / name, online.MAX_KIT_FILE) as (stream, size):
                data = stream.read(size + 1)
            if len(data) != size or hashlib.sha256(data).hexdigest() != checksum:
                raise ValueError("Core payload changed while creating the online kit.")
            allowed_payload(name, data)
            target = kit / "payload" / name
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as stream:
                stream.write(data)
        (kit / "payload/bundle-manifest.json").write_bytes(raw)
        for name in ("online_setup.py",):
            shutil.copyfile(HERE / name, kit / name)
        support = kit / "support"
        support.mkdir()
        for name in ("prepare_windows_ocr.py", "windows-ocr.lock.json"):
            shutil.copyfile(HERE / name, support / name)
        helper_sha = online.checked(kit / "online_setup.py")["sha256"]
        command = render_command((HERE / "OnlineInstall.cmd").read_text(encoding="utf-8"),
                                 python=python, helper_sha=helper_sha,
                                 python_exe_sha=manifest["files"]["runtime/python.exe"])
        (kit / "Install.cmd").write_bytes(command)
        (kit / "START_HERE_UK.txt").write_text(
            "Резонанс — встановлення для Windows 11 x64\n\n"
            "Розпакуйте весь ZIP в окрему папку та відкрийте Install.cmd.\n"
            "Введіть YES, щоб завантажити точні перевірені компоненти з офіційних джерел.\n"
            "Потрібні інтернет та вільне місце приблизно 4 ГБ. Права адміністратора не потрібні.\n"
            "Після встановлення відкрийте Резонанс через меню Пуск.\n"
            "Існуючі бібліотеки та папки не перезаписуються. Скасувати: Ctrl+C.\n"
            "Цей малий комплект містить програму та текстові інструкції; компоненти\n"
            "Python, OCR та сторонні бібліотеки завантажуються лише на вашому комп'ютері.\n",
            encoding="utf-8")
        files = {path.relative_to(kit).as_posix(): online.checked(path)
                 for path in sorted(kit.rglob("*")) if path.is_file()}
        descriptor = dict(schema=1, target="Windows x64 / CPython 3.11", source_commit=commit,
                          manifest_sha256=hashlib.sha256(raw).hexdigest(),
                          python=python, wheels=wheels, files=files,
                          redistribution="first-party-wheel-and-exe-plus-source-and-text-only")
        (kit / "online-kit.json").write_bytes(online.encoded(descriptor))
        online.verify_kit(kit)
        online._profile(descriptor, verifier, kit / "payload")
        # Reuse the trusted fixed-prefix ZIP writer and full archive verifier.
        inventory = {name: record["sha256"] for name, record in files.items()}
        inventory["online-kit.json"] = online.checked(kit / "online-kit.json")["sha256"]
        archive_name = "Resonance-Windows-Online-Setup-" + commit[:12] + ".zip"
        delivery._write_archive(ready / archive_name, kit, set(inventory), inventory, b"", lambda: False)
        archive = delivery._verify_archive(ready / archive_name,
                                          {delivery.PREFIX + n: h for n, h in inventory.items()}, lambda: False)
        archive.pop("_verified_stamp")
        result = dict(schema=1, status="ASSEMBLED_NOT_QUALIFIED", source_commit=commit,
                      manifest_sha256=descriptor["manifest_sha256"], dependency_count=55,
                      archive=dict(name=archive_name, **archive),
                      third_party_binary_payloads=0, native_payload_transferred=False,
                      core_manifest_unchanged=True, owner_download_required=True,
                      bootstrap_host_probe=bootstrap_probe)
        (ready / "online-kit-build.json").write_bytes(online.encoded(result))
        (ready / "SHA256SUMS.txt").write_text(archive["sha256"] + "  " + archive_name + "\n", encoding="ascii")
        verifier.verify(bundle, manifest_bytes=raw)
        bundle_builder.publish_bundle(ready, output)
    print(json.dumps(result))
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("bundle", "python-archive", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--source-commit", required=True)
    args = parser.parse_args(argv)
    build(args.bundle, args.python_archive, args.output, args.source_commit)


if __name__ == "__main__":
    main()
