"""Prepare an independently auditable UTF-8-manifest copy of one pinned x64 PE.

This does not execute, sign, publish, or admit an engine. The caller must first
authenticate its upstream archive and independently require Authenticode
NotSigned on the original and each result. A missing PE certificate directory
alone does not establish the absence of an external catalog signature.

Only the new, exclusively created target is modified. Failed copies remain in
the caller's private staging directory for diagnosis; they are never returned
as accepted output. This module uses no LoadLibrary, loaded PE, or model code.

Primary contracts:
https://learn.microsoft.com/en-us/windows/apps/design/globalizing/use-utf8-code-page
https://learn.microsoft.com/en-us/windows/win32/api/winbase/nf-winbase-beginupdateresourcew
https://learn.microsoft.com/en-us/windows/win32/api/winbase/nf-winbase-updateresourcew
https://learn.microsoft.com/en-us/windows/win32/api/winbase/nf-winbase-endupdateresourcew
https://learn.microsoft.com/en-us/windows/win32/api/winnls/nf-winnls-getacp
https://learn.microsoft.com/en-us/windows/win32/debug/pe-format#resource-data-entry
"""
from __future__ import annotations

import base64
import ctypes
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import struct
import xml.etree.ElementTree as ET

MAX_PE_BYTES = 128 * 1024**2
MAX_RESOURCE_BYTES = 16 * 1024**2
MAX_MANIFEST_BYTES = 64 * 1024
ASM1 = "urn:schemas-microsoft-com:asm.v1"
ASM3 = "urn:schemas-microsoft-com:asm.v3"
SETTINGS2019 = "http://schemas.microsoft.com/SMI/2019/WindowsSettings"
# EndUpdateResource closes the handle; FALSE does not prove it remains usable.
# Retain the API reference for diagnostic process lifetime only. Never retry an
# End call or execute/touch the uncertain target; stop the diagnostic process.
_UNCERTAIN_UPDATES = {}


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _retain(primary, later):
    if primary is None:
        return later
    if primary is not later:
        primary.add_note(type(later).__name__ + ": " + str(later))
    return primary


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _span(raw, start, size):
    _require(type(start) is int and type(size) is int
             and start >= 0 and size >= 0 and start + size <= len(raw),
             "PE range is outside the authenticated file.")
    return raw[start:start + size]


def _unpack(raw, start, pattern):
    return struct.unpack(pattern, _span(raw, start, struct.calcsize(pattern)))


def _pe(raw):
    """Parse bounded PE/resource bytes only; never load the executable."""
    _require(type(raw) is bytes and 0 < len(raw) <= MAX_PE_BYTES,
             "PE byte count is outside the fixed bound.")
    _require(_span(raw, 0, 2) == b"MZ", "The source is not a DOS/PE image.")
    pe, = _unpack(raw, 0x3C, "<I")
    _require(0x40 <= pe <= 1024**2 and _span(raw, pe, 4) == b"PE\0\0",
             "The source PE signature is invalid.")
    machine, count, _, _, _, optional_size, _ = _unpack(raw, pe + 4, "<HHIIIHH")
    _require(machine == 0x8664 and 1 <= count <= 96 and optional_size == 240,
             "Only a bounded x64 PE32+ image is admitted.")
    optional = pe + 24
    _require(_unpack(raw, optional, "<H")[0] == 0x20B
             and _unpack(raw, optional + 108, "<I")[0] == 16,
             "The x64 optional header or directory count is not admitted.")
    directories = [_unpack(raw, optional + 112 + 8 * i, "<II") for i in range(16)]
    _require(directories[4] == (0, 0),
             "An embedded certificate/security directory is not admitted.")
    headers_size, = _unpack(raw, optional + 60, "<I")
    table = optional + optional_size
    table_end = table + count * 40
    _require(table_end <= headers_size <= len(raw), "PE header size is invalid.")
    sections = []
    names = set()
    raw_ranges = []
    virtual_ranges = []
    for index in range(count):
        header = _span(raw, table + index * 40, 40)
        name = header[:8].split(b"\0", 1)[0].decode("ascii", "strict")
        virtual_size, address, size, offset = struct.unpack("<IIII", header[8:24])
        _require(name and name not in names, "PE section names are empty or duplicated.")
        names.add(name)
        _require(not size or offset >= headers_size, "PE section overlaps its headers.")
        data = _span(raw, offset, size) if size else b""
        if size:
            raw_ranges.append((offset, offset + size))
        if max(virtual_size, size):
            virtual_ranges.append((address, address + max(virtual_size, size)))
        sections.append(dict(name=name, header=header, address=address,
                             virtual_size=virtual_size, offset=offset, size=size, data=data))
    for ranges in (raw_ranges, virtual_ranges):
        ranges.sort()
        _require(all(left[1] <= right[0] for left, right in zip(ranges, ranges[1:])),
                 "PE sections overlap.")
    _require(len([s for s in sections if s["name"] == ".rsrc"]) == 1,
             "Exactly one existing .rsrc section is required.")
    resource_section = next(s for s in sections if s["name"] == ".rsrc")
    resource_rva, resource_size = directories[2]
    _require(0 < resource_size <= MAX_RESOURCE_BYTES
             and resource_section["address"] <= resource_rva
             and resource_rva + resource_size
                 <= resource_section["address"] + resource_section["size"],
             "The resource directory is outside its bounded existing section.")

    def rva_bytes(address, size):
        matches = [s for s in sections if s["address"] <= address
                   and address + size <= s["address"] + s["size"]]
        _require(len(matches) == 1, "PE RVA is not within one file-backed section.")
        section = matches[0]
        return _span(section["data"], address - section["address"], size)

    resource_raw = rva_bytes(resource_rva, resource_size)
    resources, visited = {}, set()
    total_bytes = 0

    def name_at(value):
        if not value & 0x80000000:
            _require(value <= 0xFFFF, "An integer resource identifier exceeds WORD.")
            return value
        offset = value & 0x7FFFFFFF
        length, = _unpack(resource_raw, offset, "<H")
        _require(0 < length <= 256, "A resource name exceeds its fixed bound.")
        name = _span(resource_raw, offset + 2, length * 2).decode("utf-16-le", "strict")
        _require("\0" not in name, "A resource name contains a NUL.")
        return name

    def visit(offset, path):
        nonlocal total_bytes
        _require(offset % 4 == 0 and offset not in visited and len(visited) < 768 and len(path) <= 2,
                 "Resource directories are aliased, cyclic or too deep.")
        visited.add(offset)
        named, integer = _unpack(resource_raw, offset + 12, "<HH")
        count = named + integer
        _require(0 < count <= 256, "Resource directory count exceeds its bound.")
        _span(resource_raw, offset, 16 + 8 * count)
        for index in range(count):
            name, child = _unpack(resource_raw, offset + 16 + index * 8, "<II")
            key = path + (name_at(name),)
            if len(key) < 3:
                _require(child & 0x80000000, "A resource tree ended before its language.")
                visit(child & 0x7FFFFFFF, key)
                continue
            _require(not child & 0x80000000 and child % 4 == 0 and type(key[2]) is int
                     and key not in resources and len(resources) < 256,
                     "Resource languages are duplicated or malformed.")
            address, size, codepage, reserved = _unpack(resource_raw, child, "<IIII")
            _require(reserved == 0 and 0 <= size <= MAX_RESOURCE_BYTES
                     and resource_section["address"] <= address
                     and address + size
                         <= resource_section["address"] + resource_section["size"],
                     "Resource payload is outside the existing resource section.")
            data = rva_bytes(address, size)
            total_bytes += len(data)
            _require(total_bytes <= MAX_RESOURCE_BYTES, "Resource payload total exceeds its bound.")
            resources[key] = (codepage, data)

    visit(0, ())
    manifests = [key for key in resources if key[0] == 24]
    _require(len(manifests) == 1 and manifests[0][1] == 1,
             "Exactly one RT_MANIFEST/#1 language is required.")
    manifest_key = manifests[0]
    _require(0 < len(resources[manifest_key][1]) <= MAX_MANIFEST_BYTES,
             "The application manifest exceeds its byte bound.")
    # Non-resource section bytes cover import descriptors, names, thunks, code,
    # data and relocation bytes. Their RVAs and all other directory fields must
    # remain identical even if resource growth moves their on-disk offsets.
    normalized_optional = bytearray(_span(raw, optional, optional_size))
    for start, length in ((8, 4), (56, 4), (64, 4), (112 + 2 * 8, 8)):
        normalized_optional[start:start + length] = b"\0" * length
    normalized_sections = []
    for section in sections:
        header = bytearray(section["header"])
        header[20:24] = b"\0" * 4  # File offset only; RVA stays exact.
        if section["name"] == ".rsrc":
            header[8:12] = b"\0" * 4
            header[16:20] = b"\0" * 4
        normalized_sections.append(bytes(header))
    raw_end = max([headers_size] + [end for _, end in raw_ranges])
    # Hidden nonzero payload between sections is not silently discarded.
    previous = headers_size
    for start, end in raw_ranges:
        _require(not any(raw[previous:start]), "Nonzero data outside declared PE sections is not admitted.")
        previous = end
    invariants = (
        _span(raw, 0, pe + 24), bytes(normalized_optional),
        tuple(normalized_sections), _span(raw, table_end, headers_size - table_end),
        tuple((s["name"], s["data"]) for s in sections if s["name"] != ".rsrc"),
        raw[raw_end:],
    )
    imports = []
    for index in (1, 13):  # Ordinary and delay-load import directories.
        address, size = directories[index]
        _require((address == 0) == (size == 0), "An import directory is incomplete.")
        data = rva_bytes(address, size) if size else b""
        imports.append(dict(directory=index, rva=address, bytes=size, sha256=_sha(data)))
    return dict(invariants=invariants, resources=resources, manifest_key=manifest_key,
                entry_point=_unpack(raw, optional + 16, "<I")[0], imports=imports,
                sections=sections, security_directory=directories[4])


def _manifest(raw):
    _require(type(raw) is bytes and 0 < len(raw) <= MAX_MANIFEST_BYTES,
             "The application manifest exceeds its byte bound.")
    encoding = "utf-16" if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
    text = raw.decode(encoding, "strict")
    _require(not re.search(r"<!\s*(?:DOCTYPE|ENTITY)\b", text, re.IGNORECASE),
             "Manifest DTD/entity declarations are not admitted.")
    parser = ET.XMLParser(target=ET.TreeBuilder(insert_comments=True, insert_pis=True))
    root = ET.fromstring(text, parser=parser)
    _require(root.tag == "{" + ASM1 + "}assembly" and root.get("manifestVersion") == "1.0",
             "Use the existing ordinary application assembly manifest.")
    stack, count = [(root, 0)], 0
    while stack:
        node, depth = stack.pop()
        count += 1
        _require(count <= 512 and depth <= 32, "The manifest tree exceeds its bound.")
        if isinstance(node.tag, str):
            _require(node.tag.rsplit("}", 1)[-1] != "activeCodePage",
                     "The source already declares an active code page.")
        stack.extend((child, depth + 1) for child in node)
    before = _xml_shape(root)
    applications = [node for node in root if node.tag in
                    ("{" + ASM1 + "}application", "{" + ASM3 + "}application")]
    _require(len(applications) <= 1, "Application manifest settings are ambiguous.")
    created_application = not applications
    application = applications[0] if applications else ET.SubElement(
        root, "{" + ASM3 + "}application")
    namespace = application.tag.split("}", 1)[0] + "}"
    settings = [node for node in application if node.tag == namespace + "windowsSettings"]
    _require(len(settings) <= 1, "The manifest has ambiguous Windows settings.")
    created_settings = not settings
    settings_node = settings[0] if settings else ET.SubElement(application, namespace + "windowsSettings")
    codepage = ET.SubElement(settings_node, "{" + SETTINGS2019 + "}activeCodePage")
    codepage.text = "UTF-8"
    updated = ET.tostring(root, encoding="utf-8", xml_declaration=True)
    _require(len(updated) <= MAX_MANIFEST_BYTES, "The derived manifest exceeds its bound.")
    # Prove every preexisting XML node, attribute and text value survived.
    settings_node.remove(codepage)
    if created_settings:
        application.remove(settings_node)
    if created_application:
        root.remove(application)
    _require(_xml_shape(root) == before, "The manifest transformation changed existing settings.")
    return updated


def _xml_shape(node):
    tag = node.tag if isinstance(node.tag, str) else repr(node.tag)
    return (tag, tuple(sorted(node.attrib.items())), node.text, node.tail,
            tuple(_xml_shape(child) for child in node))


class _ResourceAPI:
    def __init__(self):
        if os.name != "nt":
            raise OSError("Native resource updates require Windows.")
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        self._begin = kernel.BeginUpdateResourceW
        self._begin.argtypes = [ctypes.c_wchar_p, ctypes.c_int]
        self._begin.restype = ctypes.c_void_p
        self._update = kernel.UpdateResourceW
        self._update.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
                                 ctypes.c_uint16, ctypes.c_void_p, ctypes.c_uint32]
        self._update.restype = ctypes.c_int
        self._end = kernel.EndUpdateResourceW
        self._end.argtypes = [ctypes.c_void_p, ctypes.c_int]
        self._end.restype = ctypes.c_int
        self._get_acp = kernel.GetACP
        self._get_acp.argtypes = []
        self._get_acp.restype = ctypes.c_uint32

    def codepage(self):
        return self._get_acp()

    def begin(self, path):
        handle = self._begin(str(path), False)  # Preserve every existing resource.
        if not handle:
            raise ctypes.WinError(ctypes.get_last_error())
        return handle

    def update(self, handle, language, raw):
        buffer = ctypes.create_string_buffer(raw, len(raw))
        if not self._update(handle, ctypes.c_void_p(24), ctypes.c_void_p(1),
                            language, buffer, len(raw)):
            raise ctypes.WinError(ctypes.get_last_error())

    def end(self, handle, discard):
        if not self._end(handle, bool(discard)):
            raise ctypes.WinError(ctypes.get_last_error())


def _update_with_api(path, language, raw, api):
    handle, primary = None, None
    try:
        # UpdateResourceW has no resource CodePage argument. Bind the one
        # rewritten resource to the native writer observation, never a caller
        # supplied code page or a list of permissive alternative values.
        codepage_before = api.codepage()
        _require(type(codepage_before) is int and 0 < codepage_before <= 0xFFFFFFFF,
                 "The native resource writer code page is outside its bound.")
        handle = api.begin(path)
        api.update(handle, language, raw)
    except BaseException as error:
        primary = error
    finally:
        if handle is not None:
            # Exactly one closing API call per successful Begin. On FALSE its
            # lifetime is uncertain, so a second End could reuse a closed handle.
            try:
                api.end(handle, primary is not None)
            except BaseException as error:
                primary = _retain(primary, error)
                _UNCERTAIN_UPDATES[handle] = api
                primary.retained_resource_update = dict(
                    handle=handle, target=str(path), end_attempted=True,
                    lifecycle="UNCERTAIN_AFTER_END_FAILURE", retry_permitted=False)
    if primary is not None:
        raise primary.with_traceback(primary.__traceback__)
    # End already succeeded and closed the update handle. A failed observation
    # leaves the copy unaccepted; it must never cause a second End attempt.
    codepage_after = api.codepage()
    _require(type(codepage_after) is int and 0 < codepage_after <= 0xFFFFFFFF
             and codepage_after == codepage_before,
             "The native resource writer code page changed during the update.")
    return (codepage_before, codepage_after)


def _native_update(path, language, raw):
    return _update_with_api(path, language, raw, _ResourceAPI())


def _stamp(info):
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def _plain(path, *, directory=False):
    path = Path(path).absolute()
    _require(os.path.normcase(str(path)) == os.path.normcase(str(path.resolve(strict=True))),
             "Use a canonical path without links or dot-segment aliases.")
    for node in (path, *path.parents):
        info = node.lstat()
        _require(not stat.S_ISLNK(info.st_mode)
                 and not getattr(info, "st_file_attributes", 0) & 0x400,
                 "Links and Windows reparse points are not admitted.")
    info = path.lstat()
    _require(stat.S_ISDIR(info.st_mode) if directory else
             stat.S_ISREG(info.st_mode) and info.st_nlink == 1,
             "Use a plain directory or a single-link ordinary file.")
    return path, info



def _open_reader(path):
    """Hold the Windows original against writes/deletion; never load its code."""
    if os.name != "nt":
        return path.open("rb")
    import msvcrt
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    create = kernel.CreateFileW
    create.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32,
                       ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p]
    create.restype = ctypes.c_void_p
    close = kernel.CloseHandle
    close.argtypes = [ctypes.c_void_p]
    close.restype = ctypes.c_int
    # GENERIC_READ, FILE_SHARE_READ only, OPEN_EXISTING, OPEN_REPARSE_POINT.
    handle = create(str(path), 0x80000000, 1, None, 3, 0x00200000, None)
    if handle == ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        descriptor = msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)
    except BaseException as primary:
        if not close(handle):
            primary.add_note("CloseHandle: " + str(ctypes.WinError(ctypes.get_last_error())))
        raise
    try:
        return os.fdopen(descriptor, "rb")
    except BaseException as primary:
        try:
            os.close(descriptor)
        except BaseException as later:
            _retain(primary, later)
        raise

def _read(path):
    path, before = _plain(path)
    _require(0 < before.st_size <= MAX_PE_BYTES, "PE byte count exceeds its bound.")
    source, primary, raw = _open_reader(path), None, None
    try:
        _require(_stamp(os.fstat(source.fileno())) == _stamp(before), "PE identity changed before read.")
        raw = source.read(MAX_PE_BYTES + 1)
        _require(_stamp(os.fstat(source.fileno())) == _stamp(before)
                 and _stamp(path.lstat()) == _stamp(before),
                 "PE identity changed during read.")
        _require(len(raw) == before.st_size, "PE bytes changed during read.")
    except BaseException as error:
        primary = error
    finally:
        try:
            source.close()
        except BaseException as error:
            primary = _retain(primary, error)
    if primary is not None:
        raise primary.with_traceback(primary.__traceback__)
    return raw


def _write_copy(target, raw):
    output, primary = target.open("xb"), None
    try:
        _require(output.write(raw) == len(raw), "The new copied executable was only partly written.")
        output.flush()
        os.fsync(output.fileno())
    except BaseException as error:
        primary = error
    finally:
        try:
            output.close()
        except BaseException as error:
            primary = _retain(primary, error)
    if primary is not None:
        raise primary.with_traceback(primary.__traceback__)


def _audit_pe(parsed):
    resources = [
        dict(type=key[0], name=key[1], language=key[2], codepage=value[0],
             bytes=len(value[1]), sha256=_sha(value[1]))
        for key, value in sorted(parsed["resources"].items(), key=lambda row: repr(row[0]))
    ]
    return dict(machine="AMD64", entry_point=parsed["entry_point"],
                embedded_certificate_directory=list(parsed["security_directory"]),
                imports=parsed["imports"], resources=resources,
                non_resource_sections=[
                    dict(name=s["name"], rva=s["address"], virtual_bytes=s["virtual_size"],
                         bytes=s["size"], sha256=_sha(s["data"]))
                    for s in parsed["sections"] if s["name"] != ".rsrc"])


def _manifest_diagnostic_frame(kind, value):
    raw = json.dumps(value, ensure_ascii=True, sort_keys=True, allow_nan=False)
    _require(len((kind + " " + raw + "\n").encode("utf-8")) <= 16 * 1024,
             "The manifest refusal observation exceeds its frame bound.")
    print(kind + " " + raw, flush=True)


def _observe_manifest_refusal(original, derived, expected_manifest, expected_codepage):
    """Report only already-read inert operands; never repair or admit a copy."""
    key = original["manifest_key"]
    original_value = original["resources"][key]
    derived_value = derived["resources"][key]
    values = (
        ("original", original_value[0], original_value[1]),
        ("planned", expected_codepage, expected_manifest),
        ("derived", derived_value[0], derived_value[1]),
    )
    for _, codepage, raw in values:
        _require(type(codepage) is int and 0 <= codepage <= 0xFFFFFFFF
                 and type(raw) is bytes and 0 < len(raw) <= MAX_MANIFEST_BYTES,
                 "The already-read manifest observation is outside its byte/type bounds.")
    summary = dict(schema=1, kind="nemo-utf8-manifest-verification-failure",
        status="FAIL", acceptance="EXACT_NATIVE_WRITER_CODEPAGE_AND_PLANNED_XML",
        native_writer_codepage=expected_codepage,
        resource=dict(type=key[0], name=key[1], language=key[2]),
        comparisons=dict(codepage_equal=derived_value[0] == expected_codepage,
                         manifest_bytes_equal=derived_value[1] == expected_manifest),
        manifests=[dict(role=role, codepage=codepage, bytes=len(raw), sha256=_sha(raw))
                   for role, codepage, raw in values],
        native_execution="NOT_RUN", failed_copy="UNACCEPTED")
    _manifest_diagnostic_frame("NEMO_MANIFEST_VERIFY_FAILURE", summary)
    for role, _, raw in values:
        chunks = [raw[index:index + 6144] for index in range(0, len(raw), 6144)]
        for index, chunk in enumerate(chunks):
            _manifest_diagnostic_frame("NEMO_MANIFEST_VERIFY_BYTES",
                dict(role=role, index=index, chunks=len(chunks), bytes=len(chunk),
                     sha256=_sha(chunk), base64=base64.b64encode(chunk).decode("ascii")))


def _verify(original, derived, expected_manifest, *, expected_codepage):
    _require(type(expected_codepage) is int and 0 <= expected_codepage <= 0xFFFFFFFF,
             "The expected resource writer code page is outside its bound.")
    _require(original["invariants"] == derived["invariants"],
             "The resource update changed non-resource PE bytes or metadata.")
    _require(original["manifest_key"] == derived["manifest_key"],
             "The application manifest resource identity changed.")
    key = original["manifest_key"]
    try:
        _require(derived["resources"].get(key) == (expected_codepage, expected_manifest),
                 "The derived manifest is not the exact planned byte sequence.")
    except ValueError as primary:
        try:
            _observe_manifest_refusal(original, derived, expected_manifest, expected_codepage)
        except BaseException as secondary:
            # Broken output, observation or a second interruption must not replace
            # the original refusal or authorize touching/executing the failed copy.
            try:
                _retain(primary, secondary)
            except BaseException:
                pass
        raise
    before = {k: v for k, v in original["resources"].items() if k != key}
    after = {k: v for k, v in derived["resources"].items() if k != key}
    _require(before == after, "The resource update changed another resource.")


def prepare_utf8_copy(source, target, *, expected_sha256, expected_bytes):
    """Create a new derived copy; a returned receipt is not runtime admission.

    Authenticode NotSigned must be established independently by the caller.
    Any failure leaves the new target unaccepted, with original errors retained.
    A retained_resource_update attribute means the single native End failed and
    its handle lifetime is uncertain: terminate the diagnostic process without
    retrying End or executing/touching that target.
    """
    _require(type(expected_sha256) is str and re.fullmatch(r"[0-9a-f]{64}", expected_sha256)
             and type(expected_bytes) is int and 0 < expected_bytes <= MAX_PE_BYTES,
             "Exact bounded original SHA-256 and byte count are required.")
    source, before = _plain(source)
    target = Path(target).absolute()
    parent, parent_info = _plain(target.parent, directory=True)
    _require(target.name not in ("", ".", "..") and target.suffix.casefold() == ".exe"
             and target.parent == parent
             and os.path.normcase(str(target)) != os.path.normcase(str(source)),
             "Use a distinct new .exe in a canonical private staging directory.")
    _require(before.st_size == expected_bytes, "Original byte count differs from its admitted pin.")
    reader = _open_reader(source)
    primary, result, raw = None, None, None
    try:
        _require(_stamp(os.fstat(reader.fileno())) == _stamp(before),
                 "Original identity changed before authentication.")
        raw = reader.read(expected_bytes + 1)
        _require(len(raw) == expected_bytes and _sha(raw) == expected_sha256,
                 "Original bytes differ from their admitted SHA-256.")
        original = _pe(raw)
        key = original["manifest_key"]
        manifest_before = original["resources"][key][1]
        manifest_after = _manifest(manifest_before)
        # 'xb' refuses every existing file, symlink and previous attempt.
        _write_copy(target, raw)
        _require(_read(target) == raw, "The new private copy differs before resource update.")
        # No reader or loaded-module handle on target is held across this call.
        writer = _native_update(target, key[2], manifest_after)
        _require(type(writer) is tuple and len(writer) == 2
                 and all(type(value) is int and 0 < value <= 0xFFFFFFFF for value in writer)
                 and writer[0] == writer[1],
                 "The native resource writer code-page receipt is invalid.")
        derived_raw = _read(target)
        derived = _pe(derived_raw)
        _verify(original, derived, manifest_after, expected_codepage=writer[0])
        _require(_stamp(parent.lstat())[:2] == _stamp(parent_info)[:2],
                 "The private staging directory identity changed.")
        result = dict(
            schema=1, kind="nemo-utf8-manifest-copy", status="DERIVED_ONLY",
            source=dict(path=str(source), bytes=len(raw), sha256=_sha(raw)),
            target=dict(path=str(target), bytes=len(derived_raw), sha256=_sha(derived_raw)),
            manifest=dict(type=24, name=1, language=key[2],
                          codepage=dict(original=original["resources"][key][0],
                                        native_before=writer[0], native_after=writer[1],
                                        derived=derived["resources"][key][0]),
                          original_bytes=len(manifest_before), original_sha256=_sha(manifest_before),
                          original_base64=base64.b64encode(manifest_before).decode("ascii"),
                          derived_bytes=len(manifest_after), derived_sha256=_sha(manifest_after),
                          derived_utf8=manifest_after.decode("utf-8")),
            original_pe=_audit_pe(original), derived_pe=_audit_pe(derived),
            preservation="EXACT_NON_RESOURCE_SECTIONS_AND_OTHER_RESOURCES",
            signature_scope="NO_EMBEDDED_CERTIFICATE_TABLE; EXTERNAL_CATALOG_NOT_INSPECTED",
            native_execution="NOT_RUN", unicode_model_path="NOT_RUN")
    except BaseException as error:
        primary = error
    finally:
        try:
            reader.seek(0)
            after_raw = reader.read(expected_bytes + 1)
            _require(len(after_raw) == expected_bytes and _sha(after_raw) == expected_sha256
                     and (raw is None or after_raw == raw)
                     and _stamp(os.fstat(reader.fileno())) == _stamp(before)
                     and _stamp(source.lstat()) == _stamp(before),
                     "The retained original changed during copy preparation.")
        except BaseException as error:
            primary = _retain(primary, error)
        try:
            reader.close()
        except BaseException as error:
            primary = _retain(primary, error)
    if primary is not None:
        raise primary.with_traceback(primary.__traceback__)
    return result
