"""Inspect the built PE without executing it or claiming code-signing acceptance."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import xml.etree.ElementTree as ET


MAX_PE = 2 * 1024 * 1024
MAX_CERTIFICATE_TABLE = 256 * 1024


def inspect_pe(path, *, allow_certificate_table=False):
    with Path(path).open("rb") as stream:
        data = stream.read(MAX_PE + 1)
    return inspect_pe_bytes(data, Path(path).name, allow_certificate_table=allow_certificate_table)


def inspect_pe_bytes(data, filename, *, allow_certificate_table=False):
    """Inspect the admitted immutable bytes; never reopen a verified path."""
    if type(allow_certificate_table) is not bool:
        raise ValueError("Certificate-table inspection must be explicitly selected")
    if len(data) > MAX_PE or len(data) < 64 or data[:2] != b"MZ":
        raise ValueError("Expected a small native Windows PE launcher")

    def unpack(fmt, offset):
        if offset < 0 or offset + struct.calcsize(fmt) > len(data):
            raise ValueError("Truncated PE structure")
        return struct.unpack_from(fmt, data, offset)

    pe = unpack("<I", 0x3C)[0]
    if pe < 64 or data[pe:pe + 4] != b"PE\0\0":
        raise ValueError("Invalid PE signature")
    machine, sections, timestamp, _, _, optional_size, _ = unpack("<HHIIIHH", pe + 4)
    optional = pe + 24
    if not 1 <= sections <= 96 or optional_size < 112 + 7 * 8:
        raise ValueError("Invalid PE header dimensions")
    table_end = optional + optional_size + sections * 40
    if table_end > len(data):
        raise ValueError("Truncated PE section table")
    magic = unpack("<H", optional)[0]
    subsystem, dll_flags = unpack("<HH", optional + 68)
    if machine != 0x8664 or magic != 0x20B or subsystem != 2:
        raise ValueError("Expected x64 PE32+ Windows GUI subsystem")
    if dll_flags & 0x160 != 0x160:
        raise ValueError("ASLR, high-entropy ASLR and DEP must be enabled")
    directories = unpack("<I", optional + 108)[0]
    if not 7 <= directories <= (optional_size - 112) // 8:
        raise ValueError("Invalid PE data directory count")
    certificate_offset, certificate_size = unpack("<II", optional + 112 + 4 * 8)
    certificate_present = bool(certificate_offset or certificate_size)
    if certificate_present and not allow_certificate_table:
        raise ValueError("This unsigned development-build probe does not validate signing")
    if bool(certificate_offset) != bool(certificate_size):
        raise ValueError("Incomplete PE certificate table")
    rows = []
    for i in range(sections):
        offset = optional + optional_size + i * 40
        virtual_size, address, raw_size, raw_offset = unpack("<IIII", offset + 8)
        size = max(virtual_size, raw_size)
        if (not size or address + size > 1 << 32 or (raw_size and
                (raw_offset < table_end or raw_offset + raw_size > len(data)))):
            raise ValueError("PE section is outside its file or address space")
        for a, s, o, n in rows:
            if ((size and s and address < a + s and a < address + size) or
                    (raw_size and n and raw_offset < o + n and o < raw_offset + raw_size)):
                raise ValueError("Overlapping PE sections")
        rows.append((address, size, raw_offset, raw_size))

    if certificate_present:
        # The PE security directory contains a file offset, never an RVA.
        # Admit one bounded WIN_CERTIFICATE/PKCS7 envelope only. This is
        # structural inspection; native Authenticode remains a separate gate.
        image_end = max([table_end, *(offset + size for _, _, offset, size in rows if size)])
        if (certificate_offset % 8 or certificate_size % 8
                or not 8 < certificate_size <= MAX_CERTIFICATE_TABLE
                or certificate_offset < image_end
                or certificate_offset + certificate_size != len(data)):
            raise ValueError("PE certificate table is outside its bounded trailing range")
        length, revision, kind = unpack("<IHH", certificate_offset)
        padded_length = (length + 7) & ~7
        if (not 8 < length <= certificate_size or padded_length != certificate_size
                or revision != 0x0200 or kind != 0x0002
                or any(data[certificate_offset + length:certificate_offset + padded_length])):
            raise ValueError("Unsupported or malformed PE certificate envelope")

    def physical(rva, count):
        if not rva or count <= 0:
            raise ValueError("Invalid PE data directory range")
        for address, _, raw_offset, raw_size in rows:
            if address <= rva and rva - address + count <= raw_size:
                return raw_offset + rva - address
        raise ValueError("PE data directory is outside its sections")

    def directory(index):
        rva, size = unpack("<II", optional + 112 + index * 8)
        if bool(rva) != bool(size):
            raise ValueError("Incomplete PE data directory")
        return rva, size

    debug_rva, debug_size = directory(6)
    reproducible_marker = False
    if debug_rva:
        if debug_size > 28 * 64 or debug_size % 28:
            raise ValueError("Invalid debug directory size")
        debug = physical(debug_rva, debug_size)
        reproducible_marker = any(unpack("<I", debug + index + 12)[0] == 16
                                  for index in range(0, debug_size, 28))
    if timestamp != 0 and not reproducible_marker:
        raise ValueError("Expected a zero timestamp or IMAGE_DEBUG_TYPE_REPRO deterministic build marker")
    imports = []
    import_rva, import_size = directory(1)
    if import_rva:
        entry = physical(import_rva, import_size)
        for index in range(min(64, import_size // 20)):
            record = unpack("<IIIII", entry + index * 20)
            if not any(record):
                break
            name = bytearray()
            for i in range(256):
                char = data[physical(record[3] + i, 1)] if record[3] else None
                if char is None or char > 127:
                    raise ValueError("Invalid PE import name")
                if char == 0:
                    break
                name.append(char)
            else:
                raise ValueError("Unterminated PE import name")
            imports.append(name.decode("ascii"))
        else:
            raise ValueError("Missing PE import terminator or too many PE imports")
    if not imports or not set(name.lower() for name in imports) <= {"kernel32.dll", "user32.dll", "shell32.dll"}:
        raise ValueError("The launcher has an unexpected external runtime dependency")
    resource_rva, resource_size = directory(2)
    if not resource_rva:
        raise ValueError("The manifest must be embedded in the PE resources")
    resource = physical(resource_rva, resource_size)

    def resource_unpack(fmt, offset):
        if offset < 0 or offset + struct.calcsize(fmt) > resource_size:
            raise ValueError("Truncated PE resource structure")
        return unpack(fmt, resource + offset)

    def entries(offset):
        named, numeric = resource_unpack("<HH", offset + 12)
        if named + numeric > 4096:
            raise ValueError("Too many PE resource entries")
        result = {}
        for index in range(named + numeric):
            identity, child = resource_unpack("<II", offset + 16 + index * 8)
            if bool(identity & 0x80000000) != (index < named) or identity in result:
                raise ValueError("Ambiguous PE resource entries")
            result[identity] = child
        return result

    def child_directory(offset, identity):
        child = entries(offset).get(identity, 0)
        if not child & 0x80000000:
            raise ValueError("The expected PE manifest resource is absent")
        return child & 0x7fffffff

    languages = entries(child_directory(child_directory(0, 24), 1))
    if not languages:
        raise ValueError("The expected PE manifest resource is absent")
    for language, child in languages.items():
        if language > 0xffff or child & 0x80000000:
            raise ValueError("Invalid PE manifest language entry")
        rva, size, _, reserved = resource_unpack("<IIII", child)
        if reserved or not 1 <= size <= 65536:
            raise ValueError("Invalid PE manifest data")
        offset = physical(rva, size)
        raw = data[offset:offset + size]
        try:
            text = raw.decode("utf-16" if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig")
            if "<!DOCTYPE" in text or "<!ENTITY" in text:
                raise ValueError("Unexpected PE manifest declaration")
            root = ET.fromstring(text)
        except (UnicodeError, ET.ParseError) as error:
            raise ValueError("Invalid PE manifest XML") from error
        ns = "{urn:schemas-microsoft-com:asm.v3}"
        levels = root.findall(f"{ns}trustInfo/{ns}security/{ns}requestedPrivileges/{ns}requestedExecutionLevel")
        paths = root.findall(f"{ns}application/{ns}windowsSettings/{{http://schemas.microsoft.com/SMI/2016/WindowsSettings}}longPathAware")
        if (root.tag != "{urn:schemas-microsoft-com:asm.v1}assembly" or len(levels) != 1
                or levels[0].get("level") != "asInvoker" or levels[0].get("uiAccess") != "false"
                or len(paths) != 1 or (paths[0].text or "").strip() != "true"):
            raise ValueError("The expected embedded least-privilege manifest is absent")
    return {"schema": 1, "file": filename, "bytes": len(data),
            "sha256": hashlib.sha256(data).hexdigest(), "machine": "x86_64", "subsystem": "windows-gui",
            "aslr": True, "high_entropy_aslr": True, "dep": True, "timestamp": timestamp,
            "imports": imports, "reproducible_build_marker": reproducible_marker,
            "embedded_as_invoker": True, "certificate_table_present": certificate_present,
            "authenticode_signed": False, "windows_execution_verified": False, "nvda_verified": False}



def inspect_signed_transition(unsigned, signed, filename):
    """Allow signature metadata changes only; preserve every original image byte."""
    inspect_pe_bytes(unsigned, filename)
    result = inspect_pe_bytes(signed, filename, allow_certificate_table=True)
    if not result["certificate_table_present"]:
        raise ValueError("The launcher has no appended signature certificate")
    optional = struct.unpack_from("<I", unsigned, 0x3C)[0] + 24
    security_directory = optional + 112 + 4 * 8
    certificate_offset = struct.unpack_from("<I", signed, security_directory)[0]
    if (certificate_offset != ((len(unsigned) + 7) & ~7)
            or any(signed[len(unsigned):certificate_offset])):
        raise ValueError("Signing changed the original launcher image or its alignment")
    prefix = bytearray(signed[:len(unsigned)])
    # Authenticode updates exactly these original header fields. The security
    # directory and appended envelope were independently bounded above.
    for offset, length in ((optional + 64, 4), (security_directory, 8)):
        prefix[offset:offset + length] = unsigned[offset:offset + length]
    if bytes(prefix) != unsigned:
        raise ValueError("Signing changed the original launcher image bytes")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    parser.add_argument("--allow-certificate-table", action="store_true",
                        help="Inspect bounded signature-table structure only; never verify a signature")
    args = parser.parse_args()
    print(json.dumps(inspect_pe(args.executable, allow_certificate_table=args.allow_certificate_table), indent=2))
