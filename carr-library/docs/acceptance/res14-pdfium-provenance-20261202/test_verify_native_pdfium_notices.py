from io import BytesIO
import tarfile
import pytest
from verify_native_pdfium_notices import compare_native, digest, MAX_MEMBER


def make_archive(entries):
    out = BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz") as tar:
        for name, value in entries:
            info = tarfile.TarInfo(name)
            if value is None:
                info.type = tarfile.SYMTYPE
                info.linkname = "elsewhere"
                tar.addfile(info)
            else:
                info.size = len(value)
                tar.addfile(info, BytesIO(value))
    return out.getvalue()


@pytest.mark.parametrize("path,raw,expected,name,mode", [
    ("licenses/icu.txt", b"notice", b"notice", "icu.txt", "exact"),
    ("./licenses/icu.txt", b"notice\n", b"notice\r\n", "icu.txt", "LF-to-CRLF"),
    ("LICENSE", b"text", b"text", "pdfium-binaries.txt", "exact"),
    ("licenses/freetype.txt", "café".encode(), b"caf\xe9", "freetype.txt", "UTF8-to-Latin1"),
    ("licenses/freetype.txt", "café\n".encode(), b"caf\xe9\r\n", "freetype.txt", "UTF8-to-Latin1-and-CRLF"),
    ("licenses/icu.txt", b"changed", b"notice", "icu.txt", None),
    ("elsewhere/icu.txt", b"notice", b"notice", "icu.txt", None),
    ("licenses/../icu.txt", b"notice", b"notice", "icu.txt", None),
    ("licenses/icu.txt", "café".encode(), b"caf\xe9", "icu.txt", None),
    ("licenses/icu.txt", b"notice\r\n", b"notice\n", "icu.txt", None),
])
def test_match(path, raw, expected, name, mode):
    archive = make_archive([(path, raw)])
    assert compare_native(archive, digest(archive), {name: digest(expected)})[name]["match"] == mode


@pytest.mark.parametrize("entries", [
    [("licenses/icu.txt", None)],
    [("licenses/icu.txt", b"x"), ("./licenses/icu.txt", b"x")],
    [("licenses/icu.txt", b"")],
    [("licenses/icu.txt", b"x" * (MAX_MEMBER + 1))],
])
def test_invalid_notice(entries):
    archive = make_archive(entries)
    with pytest.raises(ValueError, match="invalid or duplicate"):
        compare_native(archive, digest(archive), {"icu.txt": digest(b"x")})


def test_archive_digest():
    archive = make_archive([("licenses/icu.txt", b"x")])
    with pytest.raises(ValueError, match="archive identity"):
        compare_native(archive, "0" * 64, {"icu.txt": digest(b"x")})


def test_unreviewed_evidence():
    from verify_native_pdfium_notices import read_expected
    with pytest.raises(ValueError, match="wheel evidence bytes"):
        read_expected(b'{}')


def make_wheel(entries):
    from zipfile import ZipFile, ZipInfo
    out = BytesIO()
    with ZipFile(out, "w") as wheel:
        for path, data, kind in entries:
            info = ZipInfo(path)
            info.create_system = 3
            info.external_attr = kind << 16
            wheel.writestr(info, data)
    return out.getvalue()


@pytest.mark.parametrize("native_path,native_data,wheel_data,exact", [
    ("bin/pdfium.dll", b"MZ-synthetic", b"MZ-synthetic", True),
    ("./lib/pdfium.dll", b"MZ-synthetic", b"MZ-synthetic", True),
    ("bin/pdfium.dll", b"MZ-a", b"MZ-b", False),
    ("bin/pdfium.dll", b"MZ-a", b"MZ-aa", False),
])
def test_binary_identity(native_path, native_data, wheel_data, exact):
    from verify_native_pdfium_notices import compare_native_binary
    archive = make_archive([(native_path, native_data)])
    wheel = make_wheel([("pypdfium2_raw/pdfium.dll", wheel_data, 0o100000)])
    result = compare_native_binary(archive, wheel, digest(archive), digest(wheel))
    assert result["exact"] is exact
    assert result["native"]["sha256"] == digest(native_data)
    assert result["wheel"]["sha256"] == digest(wheel_data)


@pytest.mark.parametrize("entries,wheel_entries,match", [
    ([("bin/pdfium.dll", None)], [("pypdfium2_raw/pdfium.dll", b"x", 0o100000)], "invalid or duplicate native"),
    ([("bin/pdfium.dll", b"x"), ("lib/pdfium.dll", b"x")], [("pypdfium2_raw/pdfium.dll", b"x", 0o100000)], "invalid or duplicate native"),
    ([("elsewhere/pdfium.dll", b"x")], [("pypdfium2_raw/pdfium.dll", b"x", 0o100000)], "missing native"),
    ([("bin/pdfium.dll", b"x")], [("elsewhere/pdfium.dll", b"x", 0o100000)], "missing or duplicate wheel"),
    ([("bin/pdfium.dll", b"x")], [("pypdfium2_raw/pdfium.dll", b"x", 0o120000)], "invalid wheel"),
    ([("bin/pdfium.dll", b"x")], [("pypdfium2_raw/pdfium.dll", b"", 0o100000)], "invalid wheel"),
])
def test_binary_rejection(entries, wheel_entries, match):
    from verify_native_pdfium_notices import compare_native_binary
    archive, wheel = make_archive(entries), make_wheel(wheel_entries)
    with pytest.raises(ValueError, match=match):
        compare_native_binary(archive, wheel, digest(archive), digest(wheel))


def test_binary_wheel_digest():
    from verify_native_pdfium_notices import compare_native_binary
    archive = make_archive([("bin/pdfium.dll", b"x")])
    wheel = make_wheel([("pypdfium2_raw/pdfium.dll", b"x", 0o100000)])
    with pytest.raises(ValueError, match="wheel identity"):
        compare_native_binary(archive, wheel, digest(archive), "0" * 64)
