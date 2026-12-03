"""Synthetic PE admission tests; no executable is built or executed."""
import importlib.util
import os
from pathlib import Path
import struct

import pytest

PROBE = Path(os.environ.get("RES14_PE_PROBE", Path(__file__).resolve().parents[2] /
                          "packaging/native-launcher/probe_pe.py"))
spec = importlib.util.spec_from_file_location("res14_pe_probe", PROBE)
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)

PE, OPT, SEC, RAW = 0x80, 0x98, 0x188, 0x200
RES, XML = 0x400, 0x500
MANIFEST = b'''<?xml version="1.0" encoding="UTF-8"?>
<assembly xmlns="urn:schemas-microsoft-com:asm.v1" manifestVersion="1.0">
<trustInfo xmlns="urn:schemas-microsoft-com:asm.v3"><security><requestedPrivileges>
<requestedExecutionLevel level="asInvoker" uiAccess="false" />
</requestedPrivileges></security></trustInfo>
<application xmlns="urn:schemas-microsoft-com:asm.v3"><windowsSettings>
<longPathAware xmlns="http://schemas.microsoft.com/SMI/2016/WindowsSettings">true</longPathAware>
</windowsSettings></application></assembly>'''


def put(data, fmt, offset, *values):
    struct.pack_into("<" + fmt, data, offset, *values)


def image(manifest=MANIFEST):
    data = bytearray(0x1000)
    data[:2] = b"MZ"
    put(data, "I", 0x3c, PE)
    data[PE:PE + 4] = b"PE\0\0"
    put(data, "HHIIIHH", PE + 4, 0x8664, 1, 0, 0, 0, 240, 0)
    put(data, "H", OPT, 0x20b)
    put(data, "HH", OPT + 68, 2, 0x160)
    put(data, "I", OPT + 108, 16)
    put(data, "II", OPT + 120, 0x1000, 40)
    put(data, "II", OPT + 128, 0x1200, 0x500)
    put(data, "IIII", SEC + 8, 0xe00, 0x1000, 0xe00, RAW)
    put(data, "IIIII", RAW, 0, 0, 0, 0x1080, 1)
    data[0x280:0x28d] = b"kernel32.dll\0"
    for offset, identity, child in [(0, 24, 0x80000018), (24, 1, 0x80000030), (48, 1033, 72)]:
        put(data, "HHII", RES + offset + 12, 0, 1, identity, child)
    put(data, "IIII", RES + 72, 0x1300, len(manifest), 0, 0)
    data[XML:XML + len(manifest)] = manifest
    return data


def check(tmp_path, data):
    path = tmp_path / "synthetic.exe"
    path.write_bytes(data)
    return probe.inspect_pe(path)


@pytest.mark.parametrize("name", [b"kernel32.dll", b"USER32.DLL", b"shell32.dll"])
def test_valid_synthetic(tmp_path, name):
    data = image()
    data[0x280:0x290] = name.ljust(16, b"\0")
    result = check(tmp_path, data)
    assert result["imports"] == [name.decode()]
    assert result["embedded_as_invoker"] is True
    assert result["authenticode_signed"] is False
    assert result["windows_execution_verified"] is False


@pytest.mark.parametrize("size", list(range(2, 64)) + [64, 127, 128, 129, 131, 132, 140, 151, 152, 220, 260, 391, 392, 423, 424, 511, 512, 530, 600, 700, 1024, 1280, 4095])
def test_truncated_image_fails_controlled(tmp_path, size):
    with pytest.raises(ValueError):
        check(tmp_path, image()[:size])


MUTATIONS = [
    ("pe-offset-in-dos", "I", 0x3c, 2),
    ("pe-offset-outside", "I", 0x3c, 0xffffffff),
    *[(f"sections-{v}", "H", PE + 6, v) for v in [0, 2, 3, 96, 97, 65535]],
    *[(f"optional-size-{v}", "H", PE + 20, v) for v in [0, 2, 68, 112, 160, 167, 239, 241, 65535]],
    *[(f"directory-count-{v}", "I", OPT + 108, v) for v in [0, 1, 6, 17, 0xffffffff]],
    *[(f"raw-offset-{v}", "I", SEC + 20, v) for v in [0, 1, 0x180, 0x1af, 0x201, 0xfffffff0]],
    *[(f"raw-size-{v}", "I", SEC + 16, v) for v in [0, 1, 40, 0x81, 0x200, 0x300, 0xe01, 0xffffffff]],
    *[(f"virtual-address-{v}", "I", SEC + 12, v) for v in [0, 1, 0x1001, 0xfffffff0]],
    *[(f"import-size-{v}", "I", OPT + 124, v) for v in [0, 1, 19, 20, 39, 0xe01, 0xffffffff]],
    *[(f"import-rva-{v}", "I", OPT + 120, v) for v in [0, 1, 0x1df0, 0x1e00, 0xffffffff]],
    *[(f"name-rva-{v}", "I", RAW + 12, v) for v in [0, 1, 0x1dff, 0x1e00, 0xffffffff]],
    *[(f"resource-size-{v}", "I", OPT + 132, v) for v in [0, 1, 15, 23, 24, 48, 72, 87, 0xe00, 0xffffffff]],
    *[(f"resource-rva-{v}", "I", OPT + 128, v) for v in [0, 1, 0x1dff, 0x1e00, 0xffffffff]],
    ("resource-wrong-type", "I", RES + 16, 23),
    ("resource-wrong-id", "I", RES + 40, 2),
    ("resource-type-is-leaf", "I", RES + 20, 24),
    ("resource-id-is-leaf", "I", RES + 44, 48),
    ("resource-language-is-dir", "I", RES + 68, 0x80000048),
    ("resource-no-language", "H", RES + 62, 0),
    ("resource-language-named", "I", RES + 64, 0x80000001),
    ("resource-language-too-large", "I", RES + 64, 65536),
    ("manifest-reserved", "I", RES + 84, 1),
    *[(f"manifest-rva-{v}", "I", RES + 72, v) for v in [0, 1, 0x1dff, 0x1e00, 0xffffffff]],
    *[(f"manifest-size-{v}", "I", RES + 76, v) for v in [0, 1, 32, 65537, 0xffffffff]],
    ("debug-size-without-rva", "I", OPT + 164, 28),
    ("debug-rva-without-size", "I", OPT + 160, 0x1100),
    ("certificate-offset", "I", OPT + 144, 1),
    ("certificate-size", "I", OPT + 148, 1),
]


@pytest.mark.parametrize("label,fmt,offset,value", MUTATIONS, ids=[x[0] for x in MUTATIONS])
def test_invalid_structure(tmp_path, label, fmt, offset, value):
    data = image()
    put(data, fmt, offset, value)
    with pytest.raises(ValueError):
        check(tmp_path, data)


@pytest.mark.parametrize("manifest", [
    MANIFEST.replace(b'asInvoker', b'requireAdministrator'),
    MANIFEST.replace(b'asInvoker', b'highestAvailable'),
    MANIFEST.replace(b'uiAccess="false"', b'uiAccess="true"'),
    MANIFEST.replace(b'>true</longPathAware>', b'>false</longPathAware>'),
    MANIFEST.replace(b'>true</longPathAware>', b'> </longPathAware>'),
    MANIFEST.replace(b'asm.v1', b'asm.v9'),
    MANIFEST.replace(b'asm.v3', b'asm.v9'),
    MANIFEST.replace(b'2016/WindowsSettings', b'2015/WindowsSettings'),
    MANIFEST.replace(b'</assembly>', b''),
    MANIFEST.replace(b'<?xml', b'<!DOCTYPE assembly [<!ENTITY x "test">]><?xml'),
    MANIFEST.replace(b'<requestedExecutionLevel', b'<otherLevel'),
    MANIFEST.replace(b'</requestedPrivileges>', b'<requestedExecutionLevel level="asInvoker" uiAccess="false" /></requestedPrivileges>'),
    b'level="asInvoker" uiAccess="false" longPathAware',
    b'\xff\xfe\xff',
])
def test_manifest_must_be_actual_valid_resource(tmp_path, manifest):
    data = image(manifest)
    # Decoy bytes elsewhere must not satisfy the manifest check.
    data[0xa00:0xa00 + len(MANIFEST)] = MANIFEST
    with pytest.raises(ValueError):
        check(tmp_path, data)


@pytest.mark.parametrize("size", [1, 27, 29, 56, 1793, 0xffffffff])
def test_debug_outside_or_bad_length(tmp_path, size):
    data = image()
    put(data, "II", OPT + 160, 0x1df0, size)
    with pytest.raises(ValueError):
        check(tmp_path, data)


def test_valid_reproducible_marker(tmp_path):
    data = image()
    put(data, "I", PE + 8, 123)
    put(data, "II", OPT + 160, 0x1100, 28)
    put(data, "I", 0x300 + 12, 16)
    assert check(tmp_path, data)["reproducible_build_marker"] is True


def test_oversized_input(tmp_path):
    with pytest.raises(ValueError):
        check(tmp_path, image() + b"\0" * (2 * 1024 * 1024))
