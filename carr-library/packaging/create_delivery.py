"""Create a private verified delivery from an already sealed complete bundle.

The default uses two archives. --single-archive includes the complete bundle
and its corresponding sources in one ZIP. Extract completely before setup.
--installation-route owner-local explicitly selects the sealed SetupOnThisPC
entrypoint, even when the ordinary System32 Setup.cmd is also included.
The unchanged bundle manifest requires their union. No supplied Python code,
native executable or model is loaded. Use private local build directories.
The currently reviewed FFmpeg packs, supplemental Microsoft runtime and
uncleared NumPy/PDFium wheels are local-installation only, not transfer payloads. Verify old archives separately.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import ctypes
import errno
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
import unicodedata
import zipfile
import zlib


HERE = Path(__file__).resolve().parent
PREFIX = "Universal-Research-Library/"
MANIFEST = "bundle-manifest.json"
SOURCES = "ocr-corresponding-source.tar"
CHUNK = 1024 * 1024
MAX_MANIFEST = 8 * CHUNK
MAX_FILES = 50_000
MAX_FILE = 2 * 1024 ** 3
MAX_TOTAL = 2 * 1024 ** 3 - 1
INSTRUCTIONS = ("Extract both archives into the same destination so their shared "
                "Universal-Research-Library folder contains the complete manifest inventory. "
                "Only then run Install.cmd. The application ZIP alone is incomplete.")
OWNER_LOCAL_SETUP_SOURCES = {
    "SetupOnThisPC.cmd": "SetupOnThisPC.cmd",
    "SetupLocalAudio.cmd": "SetupLocalAudio.cmd",
    "Install.cmd": "Install.cmd",
    "install_windows.py": "install_windows.py",
    **{"tools/install-setup/" + name: name for name in (
        "setup_local_install.py", "local-install-helper.lock.json",
        "prepare_native_runtime.py", "add_native_runtime.py", "install_windows.py",
        "native-runtime/source-lock.json", "native-runtime/pe-compatibility.json",
        "native-runtime/README.txt")},
    **{"tools/audio-setup/" + name: name for name in (
        "setup_local_audio.py", "prepare_ffmpeg_runtime.py", "audio-runtime/source-lock.json")},
}


def _check(cancelled):
    if cancelled():
        raise InterruptedError("Delivery creation cancelled.")


def _identity(info):
    return info.st_dev, info.st_ino


def _stamp(info):
    birth = getattr(info, "st_birthtime_ns", info.st_ctime_ns) if os.name == "nt" else info.st_ctime_ns
    return (*_identity(info), info.st_size, info.st_mtime_ns, birth)


def _plain(path, *, directory=False):
    info = path.lstat()
    kind = stat.S_ISDIR if directory else stat.S_ISREG
    if (not kind(info.st_mode) or path.is_symlink()
            or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise ValueError("Expected an unlinked local " + ("directory: " if directory else "file: ") + str(path))
    return info


def _absolute(value):
    path = Path(value).absolute()
    if ".." in path.parts:
        raise ValueError("Parent traversal is not supported.")
    return path


def _directories(path):
    return [(p, _identity(_plain(p, directory=True))) for p in (*reversed(path.parents), path)]


def _unchanged_directories(records):
    if any(_identity(_plain(path, directory=True)) != before for path, before in records):
        raise ValueError("A build directory changed during delivery creation.")


@contextmanager
def _file(path):
    parents = _directories(path.parent)
    before = _stamp(_plain(path))
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    with os.fdopen(os.open(path, flags), "rb") as stream:
        opened = os.fstat(stream.fileno())
        if _stamp(opened) != before:
            raise ValueError("Input file changed before reading.")
        yield stream
        after = os.fstat(stream.fileno())
        if (_stamp(after) != before or after.st_ctime_ns != opened.st_ctime_ns
                or _stamp(_plain(path)) != before):
            raise ValueError("Input file changed during reading.")
        _unchanged_directories(parents)


def _stream(stream, cancelled, *, destination=None, limit=MAX_TOTAL):
    value, total = hashlib.sha256(), 0
    while True:
        _check(cancelled)
        block = stream.read(CHUNK)
        if not block:
            return value.hexdigest(), total
        total += len(block)
        if total > limit:
            raise ValueError("Delivery input exceeds its size limit.")
        value.update(block)
        if destination is not None:
            destination.write(block)


def _read_manifest(bundle, cancelled):
    with _file(bundle / MANIFEST) as stream:
        _check(cancelled)
        raw = stream.read(MAX_MANIFEST + 1)
        if len(raw) > MAX_MANIFEST:
            raise ValueError("Bundle manifest is too large.")
    return raw


def _trusted_installer():
    # The supplied bundle's install_windows.py is payload, never imported.
    spec = importlib.util.spec_from_file_location("carr_delivery_trusted_installer", HERE / "install_windows.py")
    installer = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(installer)
    return installer


def _name(name, installer=None):
    if installer is None:
        installer = _trusted_installer()
    installer._relative_path(name)
    if len(name.encode("utf-8")) > 2048:
        raise ValueError("Invalid delivery path.")
    return installer._path_key(name)


def _manifest(raw, expected_source_commit):
    if not isinstance(expected_source_commit, str) or not re.fullmatch("[0-9a-f]{40}", expected_source_commit):
        raise ValueError("Expected source commit must be a full lowercase Git SHA.")
    if len(raw) > MAX_MANIFEST:
        raise ValueError("Bundle manifest is too large.")
    installer = _trusted_installer()
    try:
        data = installer._decode_metadata(raw)
    except ValueError as exc:
        if str(exc) == "duplicate installation manifest key":
            raise ValueError("Duplicate manifest key.") from None
        raise
    if (not isinstance(data, dict) or type(data.get("schema")) is not int or data["schema"] != 1
            or data.get("source_commit") != expected_source_commit):
        raise ValueError("Bundle source commit or manifest schema does not match.")
    files = data.get("files")
    if not isinstance(files, dict) or not 1 <= len(files) <= MAX_FILES:
        raise ValueError("Invalid bundle inventory.")
    # Use the bootstrap's bounded Windows path, checksum and prefix admission.
    # The manifest is implicit, not an ordinary sealed payload entry.
    installer._inventory_paths(files)
    for name in files:
        if (len(name.encode("utf-8")) > 2048
                or installer._path_key(name.split("/", 1)[0]) == installer._path_key(MANIFEST)):
            raise ValueError("Invalid delivery path or manifest collision.")
    if SOURCES not in files or data.get("bundled_ocr") is not True:
        raise ValueError("A complete bundle including its OCR corresponding-source TAR is required.")
    return data


def _trusted_verify(bundle, manifest_bytes=None):
    _trusted_installer().verify(bundle, manifest_bytes=manifest_bytes)


def _write_archive(path, bundle, names, files, raw, cancelled):
    with path.open("xb") as target:
        with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
            for name in sorted(names):
                _check(cancelled)
                info = zipfile.ZipInfo(PREFIX + name, date_time=(1980, 1, 1, 0, 0, 0))
                info.create_system = 3
                info.external_attr = (stat.S_IFREG | 0o644) << 16
                info.compress_type = zipfile.ZIP_DEFLATED
                with archive.open(info, "w", force_zip64=True) as destination:
                    if name == MANIFEST:
                        destination.write(raw)
                    else:
                        with _file(bundle / name) as source:
                            value, _size = _stream(source, cancelled, destination=destination, limit=MAX_FILE)
                        if value != files[name]:
                            raise ValueError("Bundle payload changed during archiving: " + name)
        target.flush()
        os.fsync(target.fileno())


def _zip_layout(stream, end, infos, cancelled):
    """Accept contiguous seekable Python ZIPs, with no unlisted envelope bytes.

    Local ZIP64 size fields are supported; global ZIP64 directories and data
    descriptors are unnecessary under this helper's 2 GiB / 50,000-file bound.
    """
    message = "Unsupported ZIP envelope; rebuild the source companion from the sealed TAR."
    stream.seek(0, os.SEEK_END)
    if (end[zipfile._ECD_SIGNATURE] != zipfile.stringEndArchive
            or end[zipfile._ECD_COMMENT_SIZE] or end[zipfile._ECD_COMMENT]
            or end[zipfile._ECD_LOCATION] + zipfile.sizeEndCentDir != stream.tell()
            or end[zipfile._ECD_OFFSET] + end[zipfile._ECD_SIZE] != end[zipfile._ECD_LOCATION]
            or end[zipfile._ECD_ENTRIES_TOTAL] != len(infos)
            or end[zipfile._ECD_ENTRIES_THIS_DISK] != len(infos)):
        raise ValueError(message)
    position, central_bytes, offsets = 0, 0, {}
    for info in sorted(infos, key=lambda item: item.header_offset):
        _check(cancelled)
        if (info.header_offset != position or info.comment or info.extra
                or info.flag_bits & ~0x800 or info.volume or info.reserved):
            raise ValueError(message)
        encoded_name = info.filename.encode("utf-8" if info.flag_bits & 0x800 else "cp437")
        central_bytes += zipfile.sizeCentralDir + len(encoded_name)
        stream.seek(position)
        raw = stream.read(zipfile.sizeFileHeader)
        if len(raw) != zipfile.sizeFileHeader:
            raise ValueError(message)
        header = struct.unpack(zipfile.structFileHeader, raw)
        if (header[zipfile._FH_SIGNATURE] != zipfile.stringFileHeader
                or header[zipfile._FH_GENERAL_PURPOSE_FLAG_BITS] != info.flag_bits
                or header[zipfile._FH_COMPRESSION_METHOD] != info.compress_type
                or header[zipfile._FH_CRC] != info.CRC
                or header[zipfile._FH_FILENAME_LENGTH] != len(encoded_name)
                or stream.read(len(encoded_name)) != encoded_name):
            raise ValueError(message)
        sizes = (header[zipfile._FH_UNCOMPRESSED_SIZE], header[zipfile._FH_COMPRESSED_SIZE])
        expected_extra = (struct.pack("<HHQQ", 1, 16, info.file_size, info.compress_size)
                          if sizes == (0xffffffff, 0xffffffff) else b"")
        if (header[zipfile._FH_EXTRA_FIELD_LENGTH] != len(expected_extra)
                or stream.read(len(expected_extra)) != expected_extra
                or (not expected_extra and sizes != (info.file_size, info.compress_size))):
            raise ValueError(message)
        offsets[info.filename] = stream.tell()
        position = stream.tell() + info.compress_size
    if position != end[zipfile._ECD_OFFSET] or central_bytes != end[zipfile._ECD_SIZE]:
        raise ValueError(message)
    return offsets


def _compressed_frame(stream, info, offset, cancelled):
    """Reject bytes after the deflate end marker that ZipExtFile may ignore."""
    if info.compress_type == zipfile.ZIP_STORED:
        if info.compress_size != info.file_size:
            raise ValueError("Stored ZIP entry has unaccounted bytes.")
        return
    stream.seek(offset)
    decoder, remaining, total = zlib.decompressobj(-15), info.compress_size, 0
    while remaining:
        _check(cancelled)
        block = stream.read(min(CHUNK, remaining))
        if not block:
            raise ValueError("Truncated compressed ZIP payload.")
        remaining -= len(block)
        while True:
            _check(cancelled)
            payload = decoder.decompress(block, CHUNK)
            total += len(payload)
            if total > info.file_size or decoder.unused_data or (decoder.eof and remaining):
                raise ValueError("ZIP entry has unlisted compressed bytes or oversized data.")
            block = decoder.unconsumed_tail
            if decoder.eof or (not block and len(payload) < CHUNK):
                break
    if not decoder.eof or total != info.file_size:
        raise ValueError("Truncated or mismatched compressed ZIP payload.")


def _verify_archive(path, expected, cancelled, *, prefix=PREFIX):
    # Transfer archives use the product directory; a managed update contains
    # its two exact members at the archive root. The producer selects that
    # layout explicitly, never by inferring it from untrusted ZIP entries.
    if prefix not in (PREFIX, ""):
        raise ValueError("Unsupported delivery ZIP prefix.")
    with _file(path) as stream:
        # Reuse stdlib EOCD/ZIP64 parsing to bound its central-directory allocation.
        end = zipfile._EndRecData(stream)
        if (end is None or end[zipfile._ECD_SIZE] > 32 * CHUNK
                or end[zipfile._ECD_ENTRIES_TOTAL] > MAX_FILES + 1
                or end[zipfile._ECD_DISK_NUMBER] or end[zipfile._ECD_DISK_START]):
            raise ValueError("Invalid or oversized delivery ZIP directory.")
        stream.seek(0)
        with zipfile.ZipFile(stream) as archive:
            infos = archive.infolist()
            seen, total = set(), 0
            installer = _trusted_installer()
            for info in infos:
                if not info.filename.startswith(prefix):
                    raise ValueError("Unexpected delivery ZIP prefix.")
                # Apply the same relative path budgets as manifest admission.
                folded = _name(info.filename[len(prefix):], installer)
                kind = stat.S_IFMT(info.external_attr >> 16)
                if (info.orig_filename != info.filename or folded in seen
                        or info.filename not in expected or info.is_dir()
                        or kind not in (0, stat.S_IFREG)
                        or info.external_attr & (stat.FILE_ATTRIBUTE_DIRECTORY | stat.FILE_ATTRIBUTE_REPARSE_POINT)
                        or info.flag_bits & (1 | 0x40 | 0x2000)
                        or info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                        or info.file_size > MAX_FILE):
                    raise ValueError("Unexpected, duplicate, linked or encrypted delivery ZIP entry.")
                seen.add(folded)
                total += info.file_size
            if {info.filename for info in infos} != set(expected) or total > MAX_TOTAL:
                raise ValueError("Missing delivery ZIP entry or oversized archive.")
            offsets = _zip_layout(stream, end, infos, cancelled)
            for info in infos:
                _compressed_frame(stream, info, offsets[info.filename], cancelled)
                with archive.open(info) as member:
                    value, size = _stream(member, cancelled, limit=info.file_size)
                if value != expected[info.filename] or size != info.file_size:
                    raise ValueError("Delivery ZIP payload checksum failed: " + info.filename)
        stream.seek(0)
        sha, size = _stream(stream, cancelled)
        stamp = _stamp(os.fstat(stream.fileno()))
    return {"sha256": sha, "bytes": size, "entries": len(infos), "payload_bytes": total,
            "_verified_stamp": stamp}


def verify_archives(application, source_companion, manifest_bytes, expected_source_commit, *, cancelled=lambda: False):
    """Verify the exact two-archive union, without extracting or executing it."""
    data = _manifest(manifest_bytes, expected_source_commit)
    app = {PREFIX + n: h for n, h in data["files"].items() if n != SOURCES}
    app[PREFIX + MANIFEST] = hashlib.sha256(manifest_bytes).hexdigest()
    sources = {PREFIX + SOURCES: data["files"][SOURCES]}
    return {"application": _verify_archive(_absolute(application), app, cancelled),
            "sources": _verify_archive(_absolute(source_companion), sources, cancelled)}


def verify_complete_archive(archive, manifest_bytes, expected_source_commit, *, cancelled=lambda: False):
    """Verify one complete archive, including the exact corresponding sources."""
    data = _manifest(manifest_bytes, expected_source_commit)
    expected = {PREFIX + name: digest for name, digest in data["files"].items()}
    expected[PREFIX + MANIFEST] = hashlib.sha256(manifest_bytes).hexdigest()
    return _verify_archive(_absolute(archive), expected, cancelled)


def _tree(commit):
    # Provenance is a local read. A partial clone must not fetch missing
    # objects, and no Git transport is authorized by delivery verification.
    environment = dict(os.environ, GIT_NO_LAZY_FETCH='1',
                       GIT_TERMINAL_PROMPT='0', GIT_ALLOW_PROTOCOL='')
    try:
        value = subprocess.check_output(
            ["git", "--no-replace-objects", "-C", str(HERE.parent.parent), "rev-parse", "--verify", commit + "^{tree}"],
            stderr=subprocess.DEVNULL, text=True, timeout=5, env=environment).strip()
        return value if re.fullmatch("[0-9a-f]{40}", value) else None
    except (OSError, subprocess.SubprocessError):
        return None


def _publish(stage, output, parent_fd):
    if os.name == "nt":
        # Unlike POSIX rename, Windows rename never replaces an existing target.
        os.rename(stage, output)
    elif sys.platform.startswith("linux"):
        rename = getattr(ctypes.CDLL(None, use_errno=True), "renameat2", None)
        if rename is None:
            raise OSError(errno.ENOSYS, "Atomic no-replace directory publication is unavailable.")
        rename.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
        rename.restype = ctypes.c_int
        if rename(parent_fd, os.fsencode(stage.name), parent_fd, os.fsencode(output.name), 1):
            code = ctypes.get_errno()
            raise OSError(code, os.strerror(code), str(output))
    else:
        raise OSError(errno.ENOSYS, "Atomic delivery publication supports Windows and Linux.")


def _cleanup(stage, identity, parent_fd):
    try:
        info = (os.stat(stage.name, dir_fd=parent_fd, follow_symlinks=False)
                if parent_fd is not None else stage.lstat())
    except FileNotFoundError:
        return
    if not stat.S_ISDIR(info.st_mode) or _identity(info) != identity:
        return  # Never remove a replacement path belonging to another operation.
    if parent_fd is not None:
        shutil.rmtree(stage.name, dir_fd=parent_fd)
    else:
        shutil.rmtree(stage)


def _start_here(application_name, source_name, reused, *, setup=False,
                local_setup=False, local_audio=False):
    if local_setup and not setup:
        source_note = ("Архів джерел використано повторно: він залишається у попередньому місці. "
                       "Візьміть його разом з архівом програми.\n" if reused else "")
        installation = (
            "3. У спільній папці повинні бути SetupOnThisPC.cmd та ocr-corresponding-source.tar. "
            "Запустіть SetupOnThisPC.cmd. Прочитайте запропоновані папку й завантаження та "
            "підтвердьте підготовку на цьому комп’ютері. Python уже є в комплекті. "
            "Майстер завантажить лише закріплені допоміжні компоненти з їхніх вихідних "
            "серверів, перевірить контрольні суми та встановить програму в новій папці. "
            "Дочекайтеся повідомлення про успішне встановлення.\n\n"
            "4. Запускайте ResearchLibrary.cmd з ПАПКИ, ЯКУ ПОКАЖЕ МАЙСТЕР "
            "ПІСЛЯ ВСТАНОВЛЕННЯ. CheckInstallation.cmd у цій папці перевіряє встановлений комплект.\n\n")
        if local_audio:
            installation += ("Для окремого налаштування аудіо в установленій папці є "
                             "SetupLocalAudio.cmd; він покаже точний шлях підготовленого FFmpeg.\n\n")
        return ("Universal Research Library — встановлення у Windows x64\n\n"
                "1. Потрібні обидва ZIP-архіви:\n"
                + application_name + "\n" + source_name + "\n" + source_note + "\n"
                "2. Розпакуйте ОБИДВА архіви в ОДНУ Й ТУ САМУ НОВУ папку призначення. "
                "Під час кожного розпакування вкажіть цю саму папку. Обидва архіви мають "
                "утворити одну спільну папку Universal-Research-Library.\n\n"
                + installation +
                "delivery-verification.json містить точну версію коду й контрольні суми архівів. "
                "Цей приватний пакет призначений для локального встановлення.\n")
    launcher = 'Setup.cmd' if setup else 'Install.cmd'
    source_note = ("Архів джерел використано повторно: він залишається у попередньому місці. "
                   "Візьміть його разом з архівом програми.\n" if reused else "")
    return ("Резонанс — встановлення у Windows x64\n\n"
            "1. Потрібні обидва ZIP-архіви:\n"
            + application_name + "\n" + source_name + "\n" + source_note + "\n"
            "2. Розпакуйте ОБИДВА архіви в ОДНУ Й ТУ САМУ НОВУ папку призначення. "
            "Під час кожного розпакування вкажіть цю саму папку. Обидва архіви мають "
            "утворити одну спільну папку Universal-Research-Library.\n\n"
            "3. У спільній папці повинні бути " + launcher + " та ocr-corresponding-source.tar. "
            "Лише після розпакування обох архівів запустіть " + launcher + " і дочекайтеся "
            "успішного завершення встановлення. Самого архіву програми недостатньо.\n\n"
            + ("Якщо потрібні компоненти Microsoft, Setup спочатку запитає YES, а потім "
               "відкриє офіційний інсталятор для перегляду ліцензії та дозволу Windows. "
               "Після запиту перезапуску перезавантажте Windows і знову запустіть Setup.cmd.\n\n" if setup else "")
            +
            "4. Запускайте програму через ResearchLibrary.cmd. Для перевірки встановлення "
            "використовуйте CheckInstallation.cmd.\n\n"
            "5. Початок роботи з програмою описано в START_UK.txt. Для додаткового комплекту "
            "MusicGen-CPU відкрийте START_MUSICGEN_UK.txt у спільній папці програми.\n\n"
            "delivery-verification.json містить точну версію коду й контрольні суми архівів. "
            "Цей приватний пакет призначений для локального встановлення.\n")


def _start_here_complete(archive_name, *, setup=False, local_setup=False, local_audio=False, native_launcher=False):
    launch = "ResearchLibrary.exe" if native_launcher else "ResearchLibrary.cmd"
    if setup:
        install = (
            "3. У розпакованій папці Universal-Research-Library запустіть Setup.cmd "
            "і дочекайтеся успішного завершення встановлення.\n\n"
            "Якщо потрібні компоненти Microsoft, Setup спочатку запитає YES, а потім "
            "відкриє офіційний інсталятор для перегляду ліцензії та дозволу Windows. "
            "Після запиту перезапуску перезавантажте Windows і знову запустіть Setup.cmd.\n\n"
            "4. Запускайте програму через " + launch + ".\n\n")
    elif local_setup:
        install = (
            "3. Запустіть SetupOnThisPC.cmd у розпакованій папці Universal-Research-Library. "
            "Python уже є в комплекті. Майстер покаже нову папку встановлення та "
            "потрібні завантаження. Введіть YES, щоб підтвердити підготовку. "
            "Дочекайтеся повідомлення про успішне встановлення.\n\n"
            "4. Відкрийте " + launch + " з ПАПКИ, ЯКУ ПОКАЖЕ МАЙСТЕР "
            "ПІСЛЯ ВСТАНОВЛЕННЯ.\n\n")
        if local_audio:
            install += "Підготовлений майстром аудіокомпонент підключається автоматично.\n\n"
    else:
        install = (
            "3. У розпакованій папці Universal-Research-Library запустіть Install.cmd "
            "і дочекайтеся успішного завершення.\n\n"
            "4. Запускайте програму через " + launch + ".\n\n")
    return (
        "Резонанс — встановлення у Windows x64\n\n"
        "1. Потрібен один повний архів:\n" + archive_name + "\n\n"
        "2. Розпакуйте цей архів цілком у нову локальну папку. Він містить програму, "
        "залежності, ліцензії та ocr-corresponding-source.tar. Поєднувати окремі "
        "архіви не потрібно. Не запускайте програму з вікна перегляду ZIP.\n\n"
        + install +
        "CheckInstallation.cmd перевіряє встановлений комплект. Особисті бібліотеки "
        "зберігайте окремо від папки програми. delivery-verification.json містить "
        "точну версію коду й контрольну суму повного архіву.\n")


def _require_transferable_audio_inventory(data):
    """Fail closed for both existing owner-local FFmpeg bundle layouts.

    This is a transfer gate, not a local execution or integrity verdict.
    No reviewed redistribution evidence schema exists for either audio pack.
    Neither a false/missing outer flag nor a forged true clearance flag can
    authorize a sealed audio payload. Revisit this gate only with an exact
    package-specific source/notices/replacement review.
    """
    audio_claim = any(key in data and data[key] is not False
                      for key in ("bundled_audio", "bundled_audio_runtime"))
    audio_payload = any(unicodedata.normalize("NFC", name.split("/", 1)[0]).casefold()
                        in {"audio", "audio-runtime"} for name in data["files"])
    if audio_claim or audio_payload:
        raise ValueError("Audio runtime distribution clearance is not established. "
                         "Prepare and install the reviewed audio runtime locally; "
                         "do not create transfer archives containing it.")


_LOCAL_ONLY_WHEEL_PROJECTS = frozenset({"numpy", "pypdfium2"})


def _require_transferable_wheel_projects(projects):
    """Refuse the same unresolved project identities before acquisition or publication."""
    if _LOCAL_ONLY_WHEEL_PROJECTS.intersection(projects):
        raise ValueError("NumPy/PDFium wheel distribution clearance is not established. "
                         "Acquire the reviewed dependencies locally; "
                         "do not create transfer archives containing them.")


def _require_transferable_runtime_inventory(data):
    """Reuse the audio gate and refuse the unreviewed local native supplement.

    The pinned bundled host Python is not this supplement. Do not infer
    redistribution authority from a caller-controlled flag or a sealed hash.
    Local bundle preparation and installation remain separate operations.
    """
    _require_transferable_audio_inventory(data)
    native_claim = ("bundled_native_runtime" in data
                    and data["bundled_native_runtime"] is not False)
    native_payload = any(
        unicodedata.normalize("NFC", name.split("/", 1)[0]).casefold()
        == "native-runtime" for name in data["files"]
    )
    if native_claim or native_payload:
        raise ValueError("Supplemental native runtime distribution clearance is not established. "
                         "Prepare and install it locally; do not create transfer archives containing it.")


    # Both locked Windows profiles contain wheels whose embedded native
    # redistribution authority is still unresolved (NumPy CRT and PDFium).
    # The three exact selected digests come from the existing wheel license
    # evidence, windows-cp311.lock and windows-semantic-cp311.lock. Preserve
    # the refusal even if an unchanged selected wheel is given another name.
    local_only_wheels = {
        "1e254a00cdf42b1e4d5b3d68d33af63268d41340d8885df2ab6470f2e1500147",  # NumPy 2.4.6
        "a414504bef8945eae5f2d7cb7be2d4af77c5d1cb5e20b296c2c25b61dff2900c",  # NumPy 2.3.5
        "47dcca2a8d507b5fd24f94c3c9d48fb379430f097bc20f01beff6c963ffbcedb",  # PDFium 5.13.0
    }
    for name, digest in data["files"].items():
        filename = unicodedata.normalize("NFC", name.rsplit("/", 1)[-1]).casefold()
        if filename.endswith(".whl"):
            _require_transferable_wheel_projects((filename.split("-", 1)[0],))
        if digest in local_only_wheels:
            raise ValueError("NumPy/PDFium wheel distribution clearance is not established. "
                             "Acquire the reviewed dependencies locally; "
                             "do not create transfer archives containing them.")


def _write_verified_bytes(path, expected, cancelled):
    """Publish metadata only if the held file contains the exact generated bytes."""
    _check(cancelled)
    with path.open("xb") as stream:
        stream.write(expected)
        stream.flush()
        os.fsync(stream.fileno())
    _check(cancelled)
    with _file(path) as stream:
        if stream.read(len(expected) + 1) != expected:
            raise ValueError("Delivery metadata changed before publication.")
        stamp = _stamp(os.fstat(stream.fileno()))
    return stamp


def _require_owner_local_setup(data, cancelled=lambda: False):
    """Bind the explicit download/with-audio entrypoint to these trusted sources.

    Read only repository-owned source bytes. Never import or execute a helper
    from the bundle. The complete sealed payload is verified by the caller.
    """
    files = data["files"]
    if (data.get("bundled_python") is not True or "runtime/python.exe" not in files
            or not set(OWNER_LOCAL_SETUP_SOURCES).issubset(files)):
        raise ValueError("The owner-local route requires included Python and the complete sealed setup/audio helpers.")
    for bundled, source in OWNER_LOCAL_SETUP_SOURCES.items():
        _check(cancelled)
        with _file(HERE / source) as stream:
            digest, _ = _stream(stream, cancelled, limit=2 * CHUNK)
        if files[bundled] != digest:
            raise ValueError("The owner-local setup helper differs from the exact trusted source: " + bundled)


def create_delivery(bundle, expected_source_commit, output, *, source_companion=None,
                    single_archive=False, installation_route="default", cancelled=lambda: False):
    """Publish a new verified delivery directory; reuse a companion without copying it."""
    _check(cancelled)
    if type(single_archive) is not bool:
        raise ValueError("The complete archive selection must be a boolean.")
    if type(installation_route) is not str or installation_route not in ("default", "owner-local"):
        raise ValueError("Choose the default or explicit owner-local installation route.")
    if single_archive and source_companion is not None:
        raise ValueError("A complete archive includes its sources; a separate companion cannot be reused.")
    bundle, output = _absolute(bundle), _absolute(output)
    _directories(bundle)
    parents = _directories(output.parent)
    if os.path.lexists(output):
        raise FileExistsError("Use a new delivery output directory.")
    if output.is_relative_to(bundle) or bundle.is_relative_to(output):
        raise ValueError("Delivery output must be outside the input bundle.")
    raw = _read_manifest(bundle, cancelled)
    data = _manifest(raw, expected_source_commit)
    _require_transferable_runtime_inventory(data)
    sizes = [_plain(bundle / name).st_size for name in data["files"]]
    if max(sizes) > MAX_FILE or sum(sizes) > MAX_TOTAL:
        raise ValueError("Bundle exceeds the delivery size limit.")
    _trusted_verify(bundle, manifest_bytes=raw)
    if installation_route == "owner-local":
        _require_owner_local_setup(data, cancelled)
    _check(cancelled)
    if _read_manifest(bundle, cancelled) != raw:
        raise ValueError("Bundle manifest changed during verification.")
    companion = _absolute(source_companion) if source_companion is not None else None
    original_companion = (_verify_archive(companion, {PREFIX + SOURCES: data["files"][SOURCES]}, cancelled)
                          if companion is not None else None)
    parent_fd = (os.open(output.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW) if os.name != "nt" else None)
    stage, identity = None, None
    try:
        _unchanged_directories(parents)
        stage = Path(tempfile.mkdtemp(prefix=".carr-delivery-", dir=output.parent))
        identity = _identity(_plain(stage, directory=True))
        app_name = (("Resonance-Windows-" if single_archive else "Universal-Research-Library-Application-")
                    + expected_source_commit[:12] + ".zip")
        source_name = "Universal-Research-Library-Sources-" + expected_source_commit[:12] + ".zip"
        names = (set(data["files"]) if single_archive else set(data["files"]) - {SOURCES}) | {MANIFEST}
        _write_archive(stage / app_name, bundle, names,
                       data["files"], raw, cancelled)
        if single_archive:
            archives = {"complete": verify_complete_archive(
                stage / app_name, raw, expected_source_commit, cancelled=cancelled)}
            app_stamp = archives["complete"].pop("_verified_stamp")
            archives["complete"].update(path=app_name, reused=False)
        else:
            if companion is None:
                companion = stage / source_name
                _write_archive(companion, bundle, {SOURCES}, data["files"], raw, cancelled)
            archives = verify_archives(stage / app_name, companion, raw, expected_source_commit, cancelled=cancelled)
            if original_companion is not None and archives["sources"] != original_companion:
                raise ValueError("Source companion changed during delivery creation.")
            app_stamp = archives["application"].pop("_verified_stamp")
            companion_stamp = archives["sources"].pop("_verified_stamp")
            archives["application"].update(path=app_name, reused=False)
            archives["sources"].update(path=str(companion) if source_companion is not None else source_name,
                                       reused=source_companion is not None)
        setup = installation_route == "default" and "Setup.cmd" in data["files"]
        local_setup = (installation_route == "owner-local" or
                      (not setup and data.get("bundled_python") is True
                       and {"SetupOnThisPC.cmd", "runtime/python.exe",
                            "tools/install-setup/setup_local_install.py",
                            "tools/install-setup/local-install-helper.lock.json"}.issubset(data["files"])))
        local_audio = {"SetupLocalAudio.cmd", "tools/audio-setup/setup_local_audio.py",
                       "tools/audio-setup/prepare_ffmpeg_runtime.py",
                       "tools/audio-setup/audio-runtime/source-lock.json"}.issubset(data["files"])
        entrypoint = "Setup.cmd" if setup else "SetupOnThisPC.cmd" if local_setup else "Install.cmd"
        instructions = (INSTRUCTIONS.replace("Only then run Install.cmd.", "Only then run Setup.cmd.")
                        if setup else INSTRUCTIONS.replace("Only then run Install.cmd.",
                        "Only then run SetupOnThisPC.cmd to prepare and install on this computer.")
                        if local_setup else INSTRUCTIONS)
        if installation_route == "owner-local":
            instructions = INSTRUCTIONS.replace("Only then run Install.cmd.", "Only then run " + entrypoint + ".")
        if single_archive:
            instructions = ("Extract the complete ZIP into a new destination. "
                            "All required corresponding sources are included. Only then run "
                            + entrypoint + ".")
        report = {"schema": 1, "kind": "private-local-complete-delivery" if single_archive else "private-local-delivery",
                  "source_commit": expected_source_commit,
                  "source_tree": _tree(expected_source_commit), "manifest_sha256": hashlib.sha256(raw).hexdigest(),
                  "manifest_bytes": len(raw), "manifest_payload_files": len(data["files"]),
                  "archive_prefix": PREFIX, "archives": archives, "instructions": instructions,
                  "installation_route": "owner-local" if local_setup else "standard" if setup else "direct-offline",
                  "setup_entrypoint": entrypoint,
                  "boundaries": {"manifest_unchanged": True, "both_archives_required": not single_archive,
                                 "inventory": "Only sealed files plus the exact bundle manifest",
                                 "source_claim": "Matches the expected commit; upstream canonical builder verifies wheel source",
                                 "native_execution": "NOT_RUN", "model_inference": "NOT_RUN", "nvda": "NOT_RUN"}}
        report_raw = (json.dumps(report, indent=2, sort_keys=True) + "\n").encode("utf-8")
        report_stamp = _write_verified_bytes(stage / "delivery-verification.json", report_raw, cancelled)
        instructions_text = (_start_here_complete(
            app_name, setup=setup, local_setup=local_setup, local_audio=local_audio,
            native_launcher=data.get("bundled_launcher") is True and "ResearchLibrary.exe" in data["files"])
            if single_archive else _start_here(
                app_name, json.dumps(companion.name, ensure_ascii=False), source_companion is not None,
                setup=setup, local_setup=local_setup, local_audio=local_audio))
        instructions_raw = instructions_text.encode("utf-8")
        instructions_stamp = _write_verified_bytes(stage / "START_HERE_UK.txt", instructions_raw, cancelled)
        _check(cancelled)
        if (_read_manifest(bundle, cancelled) != raw
                or ((_stamp(_plain(stage / app_name)) != app_stamp) if single_archive else
                    (_stamp(_plain(companion)) != companion_stamp
                     or _stamp(_plain(stage / app_name)) != app_stamp))
                or _stamp(_plain(stage / "delivery-verification.json")) != report_stamp
                or _stamp(_plain(stage / "START_HERE_UK.txt")) != instructions_stamp):
            raise ValueError("Delivery inputs changed before publication.")
        _unchanged_directories(parents)
        if _identity(_plain(stage, directory=True)) != identity:
            raise ValueError("Delivery staging directory changed before publication.")
        expected_files = {app_name, "delivery-verification.json", "START_HERE_UK.txt"}
        if not single_archive and source_companion is None:
            expected_files.add(source_name)
        if {p.name for p in stage.iterdir()} != expected_files:
            raise ValueError("Unexpected delivery staging files.")
        _check(cancelled)
        _publish(stage, output, parent_fd)
        stage = None
        return {"output": str(output), **report}
    finally:
        try:
            if stage is not None and identity is not None:
                _cleanup(stage, identity, parent_fd)
        finally:
            if parent_fd is not None:
                os.close(parent_fd)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", required=True, type=Path)
    parser.add_argument("--source-commit", required=True)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--source-companion", type=Path, help="Reuse an existing verified single-entry Sources ZIP without copying it")
    parser.add_argument("--single-archive", action="store_true", help="Include the complete sealed bundle and sources in one verified ZIP")
    parser.add_argument("--installation-route", choices=("default", "owner-local"), default="default",
                        help="Explicitly select the complete sealed owner-local setup; the default preserves standard Setup.cmd priority")
    args = parser.parse_args(argv)
    print(json.dumps(create_delivery(args.bundle, args.source_commit, args.output,
                                    source_companion=args.source_companion,
                                    single_archive=args.single_archive,
                                    installation_route=args.installation_route), indent=2))


if __name__ == "__main__":
    main()
