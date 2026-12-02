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
