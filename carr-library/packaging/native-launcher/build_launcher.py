"""Build a private x64 launch entry using a hash-pinned Zig archive.

Signing is optional and requires an explicit existing publisher profile on
Windows. It finishes before bundle sealing. No download, bundle mutation or
artifact publication occurs here.
The output directory must be outside all Git worktrees.
"""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import platform
import subprocess
import tarfile
import zipfile

from probe_pe import inspect_pe, inspect_pe_bytes, inspect_signed_transition, MAX_PE


def digest(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def verified_compiler(executable, archive, source):
    lock = json.loads((source / "toolchain.lock.json").read_text())
    host = "x86_64-windows" if os.name == "nt" else "x86_64-linux"
    if platform.machine().lower() not in {"x86_64", "amd64"}:
        raise ValueError("This toolchain lock supports x86_64 build hosts only")
    expected = lock[host]
    if archive.stat().st_size != expected["bytes"] or digest(archive) != expected["sha256"]:
        raise ValueError("The compiler archive does not match the pinned primary-source digest")
    filename = "zig.exe" if os.name == "nt" else "zig"
    if archive.suffix == ".zip":
        with zipfile.ZipFile(archive) as packed:
            names = [name for name in packed.namelist() if name.endswith("/" + filename) and name.count("/") == 1]
            if len(names) != 1:
                raise ValueError("Ambiguous compiler executable in archive")
            with packed.open(names[0]) as stream:
                expected_binary = hashlib.file_digest(stream, "sha256").hexdigest()
    else:
        with tarfile.open(archive) as packed:
            names = [member for member in packed.getmembers() if member.isfile()
                     and member.name.endswith("/" + filename) and member.name.count("/") == 1]
            if len(names) != 1:
                raise ValueError("Ambiguous compiler executable in archive")
            with packed.extractfile(names[0]) as stream:
                expected_binary = hashlib.file_digest(stream, "sha256").hexdigest()
    if digest(executable) != expected_binary:
        raise ValueError("The selected compiler is not the executable from the verified archive")
    version = subprocess.check_output([str(executable), "version"], text=True, timeout=15).strip()
    if version != lock["version"]:
        raise ValueError("Unexpected compiler version")
    return {"version": version, "archive_sha256": expected["sha256"],
            "archive_bytes": expected["bytes"], "binary_sha256": expected_binary, "primary_url": expected["url"]}


def signing_support():
    path = Path(__file__).resolve().parent.parent / "windows_installer/authenticode.py"
    spec = importlib.util.spec_from_file_location("resonance_launcher_authenticode", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def publish_evidence(output, report, signing_profile=None):
    """Write only a receipt for the final independently verified launcher bytes."""
    output = Path(output)
    path = output / "build-evidence.json"
    if signing_profile is None:
        path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        return report
    support = signing_support()
    profile = support.load_profile(signing_profile)
    executable = output / "ResearchLibrary.exe"
    unsigned_bytes = support.maintenance.read(executable, MAX_PE)
    unsigned = inspect_pe_bytes(unsigned_bytes, executable.name)
    if (type(report) is not dict or set(report) !=
            {"schema", "toolchain", "source_sha256", "target", "pe", "release_status"}
            or type(report["schema"]) is not int or report["schema"] != 1
            or report["release_status"] != "unsigned-private-candidate"
            or report["pe"] != unsigned
            or type(report["source_sha256"]) is not dict
            or type(report["toolchain"]) is not dict
            or report["target"] not in ("x86_64-windows-gnu", "Windows x64 / MSVC")):
        raise ValueError("Signing requires this exact fresh unsigned launcher build receipt")
    signature = support.sign_file(executable, profile, expected_sha256=unsigned["sha256"])
    with support.verified_signature(executable, profile) as actual:
        signed_bytes = support.maintenance.read(executable, MAX_PE)
        pe = inspect_signed_transition(unsigned_bytes, signed_bytes, executable.name)
        if (actual != signature or not pe["certificate_table_present"]
                or actual["sha256"] != pe["sha256"] or actual["bytes"] != pe["bytes"]):
            raise ValueError("The signed launcher changed after native verification")
        result = dict(report, schema=2, release_status="authenticode-verified-candidate",
            unsigned_pe=unsigned, pe=pe, authenticode=dict(schema=1,
                profile=support.public_profile(profile), launcher=actual))
        support.maintenance.write(path, (json.dumps(result, indent=2) + "\n").encode("utf-8"))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--zig", type=Path)
    parser.add_argument("--toolchain-archive", type=Path)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--build-probe", action="store_true", help="Build the synthetic Windows child only for private CI testing")
    parser.add_argument("--signing-profile", type=Path,
                        help="Explicit existing Windows publisher profile; sign before sealing")
    parser.add_argument("--finalize-signing", action="store_true",
                        help="Sign the fresh unsigned MSVC receipt emitted by build_msvc.ps1")
    args = parser.parse_args()
    if args.signing_profile is not None and os.name != "nt":
        raise RuntimeError("Publisher signing requires native Windows")
    if args.finalize_signing:
        if args.signing_profile is None or args.zig is not None or args.toolchain_archive is not None or args.build_probe:
            parser.error("MSVC signing needs only its fresh output directory and explicit signing profile.")
    elif args.zig is None or args.toolchain_archive is None:
        parser.error("Supply the pinned Zig executable and archive for a new build.")
    source = Path(__file__).resolve().parent
    output = args.output_dir.resolve()
    if any((parent / ".git").exists() for parent in (output, *output.parents)):
        raise ValueError("Private native binaries must be built outside Git worktrees")
    if args.finalize_signing:
        support = signing_support()
        raw = support.maintenance.read(output / "build-evidence.json", 1024 * 1024)
        report = json.loads(raw, object_pairs_hook=support.maintenance.unique)
        if type(report) is not dict or report.get("target") != "Windows x64 / MSVC":
            raise ValueError("MSVC finalization requires its fresh original build receipt")
        print(json.dumps(publish_evidence(output, report, args.signing_profile), indent=2))
        return
    output.mkdir(parents=True, exist_ok=True)
    executable = output / "ResearchLibrary.exe"
    if executable.exists():
        raise FileExistsError("Choose a fresh private output directory")
    zig, archive = args.zig.resolve(strict=True), args.toolchain_archive.resolve(strict=True)
    toolchain = verified_compiler(zig, archive, source)
    windows_headers = zig.parent / "lib/libc/include/any-windows-any"
    if not (windows_headers / "windows.h").is_file():
        raise ValueError("The verified Zig distribution's Windows SDK headers are missing")
    env = dict(os.environ, ZIG_GLOBAL_CACHE_DIR=str(output.parent / "launcher-compiler-cache"),
               ZIG_LOCAL_CACHE_DIR=str(output / "local-cache"), SOURCE_DATE_EPOCH="0")
    resource = output / "launcher.res"
    subprocess.run([str(zig), "rc", "/x", "/c", "65001", "/fo", str(resource), "launcher.rc"],
                   cwd=source, env=env, check=True, timeout=300)
    flags = ["cc", "-target", "x86_64-windows-gnu", "-std=c11", "-Os", "-ffreestanding", "-fno-builtin",
             "-fno-stack-protector", "-nostdlib", "-Wall", "-Wextra", "-Werror", "-Wl,--entry=launcher_entry",
             "-Wl,--subsystem,windows", "-isystem", str(windows_headers), "-s"]
    subprocess.run([str(zig), *flags, "launcher.c", str(resource), "-lkernel32", "-luser32", "-lshell32",
                    "-o", str(executable)], cwd=source, env=env, check=True, timeout=300)
    report = {"schema": 1, "toolchain": toolchain,
              "source_sha256": {name: digest(source / name) for name in
                                ("launcher.c", "launcher_core.h", "launcher.rc", "launcher.manifest", "toolchain.lock.json",
                                 "build_launcher.py", "probe_pe.py")},
              "target": "x86_64-windows-gnu", "pe": inspect_pe(executable),
              "release_status": "unsigned-private-candidate"}
    if args.build_probe:
        subprocess.run([str(zig), *flags, "-Wno-unused-function", "windows_child_probe.c", "-lkernel32", "-lshell32", "-o",
                        str(output / "windows_child_probe.exe")], cwd=source, env=env, check=True, timeout=300)
    report = publish_evidence(output, report, args.signing_profile)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
