"""Observe and repair the fixed native CLI's Windows Unicode argv boundary.

No neural weights, user recordings, inference quality or product admission.
Original public runtime bytes and notices remain intact. Only an independent
copy's process manifest is changed; all non-resource PE sections must match.
"""
from __future__ import annotations
import argparse
import ctypes
from ctypes import wintypes as w
from hashlib import sha256
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import stat
import struct
import subprocess
import sys
import urllib.request
import wave
import xml.etree.ElementTree as ET
from zipfile import ZipFile, ZIP_STORED, ZIP_DEFLATED

SOURCE = "f38e47e22c8c466191b6c65fb9b31af1aa31425d"
TREE = "6c1cc2871ce7447670463861e2893daf3db810ca"
ARCHIVE = "nemo-speech-0.3.1-windows-x86_64-cpu.zip"
ARCHIVE_BYTES = 8704456
ARCHIVE_SHA = "18b422adc6866fcc0778c6505a5ea0bd5d4e10e4916cde6b8687b63ac25ae3c8"
EXE_SHA = "f8e5ec31b3a171ec99e62b8ef87ef4e6cefab7edd09f29ddf1ad2ba19aecd46e"
EXE_BYTES = 1866752
RESOURCE = "urn:schemas-microsoft-com:asm.v3"
CODE_PAGE = "http://schemas.microsoft.com/SMI/2019/WindowsSettings"
ASSEMBLY = "urn:schemas-microsoft-com:asm.v1"
MAX_FILE, MAX_TOTAL = 64 * 1024**2, 256 * 1024**2

def require(value, message):
    if not value:
        raise RuntimeError(message)

def digest(path):
    with Path(path).open("rb") as stream:
        value = sha256()
        for block in iter(lambda: stream.read(1024**2), b""):
            value.update(block)
    return value.hexdigest()

def write(path, value):
    raw = (json.dumps(value, ensure_ascii=True, sort_keys=True, indent=2) + "\n").encode("ascii")
    require(len(raw) <= 1024**2, "Bounded observation required.")
    with Path(path).open("xb") as stream:
        stream.write(raw)
    print(json.dumps(value, ensure_ascii=True, sort_keys=True), flush=True)

def inventory(root):
    result = {}
    for current, directories, files in os.walk(root, followlinks=False):
        require(len(result) <= 1500, "Runtime file inventory is bounded.")
        for name in directories + files:
            path = Path(current) / name
            info = path.lstat()
            require(not stat.S_ISLNK(info.st_mode)
                    and not getattr(info, "st_file_attributes", 0) & 0x400,
                    "Linked runtime input is not admitted.")
            if path.is_file():
                require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1
                        and info.st_size <= MAX_FILE, "Ordinary bounded runtime file required.")
                result[path.relative_to(root).as_posix()] = dict(bytes=info.st_size, sha256=digest(path))
    require(sum(row["bytes"] for row in result.values()) <= MAX_TOTAL, "Runtime is oversized.")
    return result

def pe_identity(raw):
    require(raw[:2] == b"MZ" and len(raw) >= 256, "Expected the original Windows PE.")
    pe = struct.unpack_from("<I", raw, 60)[0]
    require(pe + 24 <= len(raw) and raw[pe:pe + 4] == b"PE\0\0", "Invalid PE header.")
    machine, count = struct.unpack_from("<HH", raw, pe + 4)
    optional_size = struct.unpack_from("<H", raw, pe + 20)[0]
    optional = pe + 24
    require(machine == 0x8664 and 1 <= count <= 32
            and optional_size >= 240 and optional + optional_size + count * 40 <= len(raw)
            and struct.unpack_from("<H", raw, optional)[0] == 0x20b,
            "Expected a bounded x64 PE32+ image.")
    # Never alter a signed original or claim that the derivative is signed.
    require(struct.unpack_from("<II", raw, optional + 112 + 4 * 8) == (0, 0),
            "A signed image must not be modified by this observation.")
    sections = {}
    for index in range(count):
        offset = optional + optional_size + index * 40
        name = raw[offset:offset + 8].split(b"\0", 1)[0].decode("ascii")
        virtual_size, address, size, start = struct.unpack_from("<IIII", raw, offset + 8)
        flags = struct.unpack_from("<I", raw, offset + 36)[0]
        require(name not in sections and start + size <= len(raw), "Invalid PE section map.")
        if name != ".rsrc":
            sections[name] = dict(virtual_size=virtual_size, address=address,
                bytes=size, flags=flags, sha256=sha256(raw[start:start + size]).hexdigest())
    require(".text" in sections, "Executable code section is required.")
    return dict(machine=machine, entry=struct.unpack_from("<I", raw, optional + 16)[0],
        imports=struct.unpack_from("<II", raw, optional + 112 + 8), sections=sections,
        signature="ABSENT_IN_ORIGINAL_AND_DERIVATIVE")

class Resources:
    def __init__(self):
        self.api = ctypes.WinDLL("kernel32", use_last_error=True)
        declarations = (
            ("LoadLibraryExW", [w.LPCWSTR, w.HANDLE, w.DWORD], w.HMODULE),
            ("FreeLibrary", [w.HMODULE], w.BOOL),
            ("FindResourceExW", [w.HMODULE, ctypes.c_void_p, ctypes.c_void_p, w.WORD], w.HRSRC),
            ("SizeofResource", [w.HMODULE, w.HRSRC], w.DWORD),
            ("LoadResource", [w.HMODULE, w.HRSRC], w.HGLOBAL),
            ("LockResource", [w.HGLOBAL], ctypes.c_void_p),
            ("BeginUpdateResourceW", [w.LPCWSTR, w.BOOL], w.HANDLE),
            ("UpdateResourceW", [w.HANDLE, ctypes.c_void_p, ctypes.c_void_p,
                                 w.WORD, ctypes.c_void_p, w.DWORD], w.BOOL),
            ("EndUpdateResourceW", [w.HANDLE, w.BOOL], w.BOOL),
        )
        for name, arguments, result in declarations:
            function = getattr(self.api, name)
            function.argtypes, function.restype = arguments, result
        self.NameCallback = ctypes.WINFUNCTYPE(w.BOOL, w.HMODULE, ctypes.c_void_p,
                                              ctypes.c_void_p, ctypes.c_ssize_t)
        self.LanguageCallback = ctypes.WINFUNCTYPE(w.BOOL, w.HMODULE, ctypes.c_void_p,
                                                   ctypes.c_void_p, w.WORD, ctypes.c_ssize_t)
        self.api.EnumResourceNamesW.argtypes = [w.HMODULE, ctypes.c_void_p, self.NameCallback, ctypes.c_ssize_t]
        self.api.EnumResourceNamesW.restype = w.BOOL
        self.api.EnumResourceLanguagesW.argtypes = [w.HMODULE, ctypes.c_void_p, ctypes.c_void_p,
                                                    self.LanguageCallback, ctypes.c_ssize_t]
        self.api.EnumResourceLanguagesW.restype = w.BOOL

    def read(self, path):
        # Data/resource mapping only: no DllMain or executable entry point runs.
        module = self.api.LoadLibraryExW(str(path), None, 0x2 | 0x20)
        if not module:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            names, languages = [], []
            def name_callback(module, kind, name, parameter):
                names.append(int(name or 0))
                return len(names) <= 8
            callback = self.NameCallback(name_callback)
            if not self.api.EnumResourceNamesW(module, ctypes.c_void_p(24), callback, 0):
                raise ctypes.WinError(ctypes.get_last_error())
            require(names == [1], "Exactly the original process manifest resource is required.")
            def language_callback(module, kind, name, language, parameter):
                languages.append(int(language))
                return len(languages) <= 8
            callback_language = self.LanguageCallback(language_callback)
            if not self.api.EnumResourceLanguagesW(module, ctypes.c_void_p(24), ctypes.c_void_p(1),
                                                   callback_language, 0):
                raise ctypes.WinError(ctypes.get_last_error())
            require(len(languages) == 1, "The original manifest language must be unambiguous.")
            resource = self.api.FindResourceExW(module, ctypes.c_void_p(24), ctypes.c_void_p(1), languages[0])
            require(bool(resource), "Original process manifest is absent.")
            size = self.api.SizeofResource(module, resource)
            require(0 < size <= 65536, "Process manifest must be bounded.")
            loaded = self.api.LoadResource(module, resource)
            pointer = self.api.LockResource(loaded)
            require(bool(pointer), "Process manifest bytes are unavailable.")
            return languages[0], ctypes.string_at(pointer, size)
        finally:
            self.api.FreeLibrary(module)

    def replace(self, path, language, raw):
        handle = self.api.BeginUpdateResourceW(str(path), False)
        if not handle:
            raise ctypes.WinError(ctypes.get_last_error())
        committed = False
        primary = None
        try:
            buffer = ctypes.create_string_buffer(raw)
            if not self.api.UpdateResourceW(handle, ctypes.c_void_p(24), ctypes.c_void_p(1),
                                            language, buffer, len(raw)):
                raise ctypes.WinError(ctypes.get_last_error())
            committed = True
        except BaseException as error:
            primary = error
            raise
        finally:
            if not self.api.EndUpdateResourceW(handle, not committed):
                failure = ctypes.WinError(ctypes.get_last_error())
                if primary is None:
                    raise failure
                primary.add_note("Discarding manifest update also failed: " + str(failure))

def utf8_manifest(original):
    require(b"<!DOCTYPE" not in original.upper() and b"<!ENTITY" not in original.upper(),
            "No external or declared manifest entities are admitted.")
    root = ET.fromstring(original)
    require(root.tag == "{" + ASSEMBLY + "}assembly"
            and root.get("manifestVersion") == "1.0", "Original manifest root differs.")
    original_tree = ET.tostring(root, encoding="utf-8")
    require(not list(root.iter("{" + CODE_PAGE + "}activeCodePage")),
            "The original process already declares a code page; inspect it first.")
    applications = root.findall("{" + RESOURCE + "}application")
    require(len(applications) <= 1, "Ambiguous process application manifest.")
    created_application = not applications
    application = ET.SubElement(root, "{" + RESOURCE + "}application") if created_application else applications[0]
    settings = application.findall("{" + RESOURCE + "}windowsSettings")
    require(len(settings) <= 1, "Ambiguous process Windows settings.")
    created_settings = not settings
    setting = ET.SubElement(application, "{" + RESOURCE + "}windowsSettings") if created_settings else settings[0]
    page = ET.SubElement(setting, "{" + CODE_PAGE + "}activeCodePage")
    page.text = "UTF-8"
    patched = ET.tostring(root, encoding="utf-8", xml_declaration=True)
    setting.remove(page)
    if created_settings:
        application.remove(setting)
    if created_application:
        root.remove(application)
    require(ET.tostring(root, encoding="utf-8") == original_tree,
            "Only the process activeCodePage setting may change.")
    return patched

def extract(archive, root):
    root.mkdir()
    with ZipFile(archive) as source:
        entries = source.infolist()
        require(0 < len(entries) <= 1500, "Original runtime archive must be bounded.")
        names = set()
        total = 0
        for entry in entries:
            name = entry.orig_filename
            require(name == entry.filename and "\\" not in name
                    and not name.startswith("/") and ":" not in name, "Original path spelling is unsafe.")
            relative = PurePosixPath(name)
            parts = relative.parts
            require(parts and len(parts) <= 16 and all(part not in (".", "..") and part
                    and part[-1] not in (".", " ") for part in parts), "Original relative path is unsafe.")
            require(name.casefold() not in names, "Original archive path collision.")
            names.add(name.casefold())
            mode = entry.external_attr >> 16
            require(not entry.flag_bits & 1 and entry.compress_type in (ZIP_STORED, ZIP_DEFLATED)
                    and stat.S_IFMT(mode) in (0, stat.S_IFREG, stat.S_IFDIR)
                    and 0 <= entry.file_size <= MAX_FILE, "Original archive entry is not ordinary.")
            total += entry.file_size
            require(total <= MAX_TOTAL, "Original runtime archive expands beyond its bound.")
            target = root.joinpath(*parts)
            if entry.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with source.open(entry) as incoming, target.open("xb") as output:
                count = 0
                for block in iter(lambda: incoming.read(65536), b""):
                    count += len(block)
                    require(count <= entry.file_size, "Original archive length changed.")
                    output.write(block)
                require(count == entry.file_size, "Original archive entry ended early.")

def prepare(work):
    work.mkdir()
    url = "https://github.com/NVIDIA/NeMo-Speech.cpp/releases/download/v0.3.1/" + ARCHIVE
    archive = work / "original-runtime.zip"
    with urllib.request.urlopen(url, timeout=30) as incoming, archive.open("xb") as output:
        count, check = 0, sha256()
        for block in iter(lambda: incoming.read(65536), b""):
            count += len(block)
            require(count <= ARCHIVE_BYTES, "Original runtime response is oversized.")
            check.update(block)
            output.write(block)
    require(count == ARCHIVE_BYTES and check.hexdigest() == ARCHIVE_SHA,
            "Original fixed runtime archive differs.")
    original = work / "original"
    extract(archive, original)
    before = inventory(original)
    relative = ARCHIVE[:-4] + "/bin/nemo-speech.exe"
    executable = original / relative
    require(executable.stat().st_size == EXE_BYTES and digest(executable) == EXE_SHA,
            "Original native executable differs from the independently retained inventory.")
    resources = Resources()
    language, original_manifest = resources.read(executable)
    patched_manifest = utf8_manifest(original_manifest)
    identity = pe_identity(executable.read_bytes())
    derivative = work / "Рушій Ω"
    repeated = work / "reproduced"
    shutil.copytree(original, derivative)
    shutil.copytree(original, repeated)
    for folder in (derivative, repeated):
        target = folder / relative
        resources.replace(target, language, patched_manifest)
        observed_language, observed_manifest = resources.read(target)
        require(observed_language == language and observed_manifest == patched_manifest
                and pe_identity(target.read_bytes()) == identity,
                "The independent copy changed more than its process resource.")
    require((derivative / relative).read_bytes() == (repeated / relative).read_bytes(),
            "The same manifest operation must reproduce exact executable bytes.")
    after = inventory(derivative)
    require(set(after) == set(before)
            and [name for name in sorted(before) if before[name] != after[name]] == [relative]
            and inventory(original) == before and inventory(repeated) == after,
            "Only one independent native executable resource may differ.")
    value = dict(schema="resonance-nemo-utf8-path-preparation/1", status="PREPARED",
        original_archive_sha256=ARCHIVE_SHA, original_files=before, derivative_files=after,
        executable_relative=relative, original_executable=str(executable),
        derivative_executable=str(derivative / relative), original_manifest_language=language,
        original_manifest=original_manifest.decode("utf-8", errors="backslashreplace"),
        original_manifest_hex=original_manifest.hex(),
        patched_manifest=patched_manifest.decode("utf-8"),
        original_manifest_sha256=sha256(original_manifest).hexdigest(),
        patched_manifest_sha256=sha256(patched_manifest).hexdigest(),
        non_resource_identity=identity, reproducible_exact_bytes=True,
        native_execution="NOT_RUN", neural_weights="NOT_ACQUIRED",
        admission="NOT_ADMITTED", signing="NOT_SIGNED")
    write(work / "preparation.json", value)

def run(work, product):
    require(subprocess.check_output(["git", "-C", str(product), "rev-parse", "HEAD"], text=True).strip() == SOURCE
            and subprocess.check_output(["git", "-C", str(product), "rev-parse", "HEAD^{tree}"], text=True).strip() == TREE,
            "The actual owned-process source must remain the exact f38 tree.")
    require(not subprocess.check_output(["git", "-C", str(product), "status", "--porcelain", "--untracked-files=no"],
                                        text=True).strip(), "The fixed source is modified.")
    sys.path[:0] = [str(product / "src"), str(product)]
    from carr_library.audio.capture_process import run_process
    from carr_library.audio.capture_types import AudioBudget
    from carr_library.audio.model_manifest import offline_environment
    preparation = json.loads((work / "preparation.json").read_bytes())
    report = dict(schema="resonance-nemo-windows-utf8-path-observation/1", status="FAIL",
        source_commit=SOURCE, source_tree=TREE, cases=[], neural_weights="NOT_ACQUIRED",
        neural_inference="NOT_RUN", product_admission="NOT_ADMITTED",
        original_failed_installed_run=47147297044)
    try:
        fixture = {}
        for label, directory in (("ascii", "ascii-input"), ("unicode", "Запис і модель Ω")):
            folder = work / directory
            folder.mkdir()
            model, media = folder / "inert.gguf", folder / "recording.wav"
            # Deliberately not a neural model: a bounded, structurally empty GGUF.
            model.write_bytes(b"GGUF" + struct.pack("<IQQ", 3, 0, 0))
            with wave.open(str(media), "wb") as output:
                output.setnchannels(1); output.setsampwidth(2); output.setframerate(16000)
                output.writeframes(b"\0\0" * 4000)
            fixture[label] = (model, media)
        for kind, executable in (("original", Path(preparation["original_executable"])),
                                 ("utf8-manifest", Path(preparation["derivative_executable"]))):
            for spelling, (model, media) in fixture.items():
                stage = work / (kind + "-" + spelling)
                stage.mkdir()
                output = stage / "should-not-exist.rttm"
                environment = offline_environment()
                environment.update(PATH=str(executable.parent), NEMO_SPEECH_MODEL_DIR=str(stage / "cache"),
                    TMP=str(stage), TEMP=str(stage), TMPDIR=str(stage), OMP_NUM_THREADS="1",
                    MKL_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1", NO_COLOR="1")
                result = run_process([str(executable), "--json", "diarize", str(media),
                    "--model", str(model), "--backend", "cpu", "--preset", "v3-offline",
                    "--no-batching", "--format", "rttm", "--output", str(output)],
                    owned_tree=True, allow_failure=True, cwd=stage, env=environment, watch=(stage,),
                    budget=AudioBudget(timeout=20, max_log_bytes=65536,
                                       max_output_bytes=1024**2, max_staging_files=32))
                require(result.returncode != 0 and not output.exists(),
                        "An inert empty GGUF must never produce accepted neural output.")
                stdout, stderr = result.stdout.decode("utf-8", errors="backslashreplace"), result.stderr.decode("utf-8", errors="backslashreplace")
                report["cases"].append(dict(runtime=kind, spelling=spelling, returncode=result.returncode,
                    stdout=stdout, stderr=stderr, stdout_sha256=sha256(result.stdout).hexdigest(),
                    stderr_sha256=sha256(result.stderr).hexdigest(), model_sha256=digest(model),
                    media_sha256=digest(media), model_path=str(model), input_path=str(media),
                    elapsed_seconds=result.elapsed, native_family_cleanup="PASS",
                    output_created=False))
        require(inventory(work / "original") == preparation["original_files"]
                and inventory(work / "Рушій Ω") == preparation["derivative_files"]
                and inventory(work / "reproduced") == preparation["derivative_files"],
                "Original or independent derivative bytes changed during observation.")
        report.update(status="OBSERVED", immutable_inputs="PASS",
            repaired_native_runtime_sha256=digest(Path(preparation["derivative_executable"])))
    finally:
        write(work / "native-observation.json", report)

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("phase", choices=("prepare", "run"))
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--product", type=Path)
    args = parser.parse_args()
    require(sys.platform == "win32" and sys.version_info[:3] == (3, 11, 9)
            and sys.flags.isolated and sys.dont_write_bytecode, "Use the exact isolated Windows control Python.")
    work = args.work.absolute()
    if args.phase == "prepare":
        prepare(work)
    else:
        require(args.product is not None, "The fixed first-party source is required.")
        run(work.resolve(strict=True), args.product.resolve(strict=True))

if __name__ == "__main__":
    main()
