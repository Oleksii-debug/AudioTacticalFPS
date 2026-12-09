"""Detect notice and METADATA aliases under conservative extraction path normalization."""
from io import BytesIO
from pathlib import Path
import stat
import sys
from zipfile import ZipFile, ZipInfo

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "packaging"))
try:
    import build_windows_bundle as bundle
finally:
    sys.path.pop(0)

WHEEL = Path("fixture-1.0-py3-none-any.whl")
ROOT = "fixture-1.0.dist-info"
METADATA = ROOT + "/METADATA"
BODY = b"Metadata-Version: 2.4\nName: fixture\nVersion: 1.0\n\n"


def _raw_member(member):
    # ZipInfo normalizes native backslashes on Windows. The fixture must
    # preserve the raw hostile ZIP name instead of testing a sanitized path.
    if isinstance(member, str) and "\\" in member:
        entry = ZipInfo(member)
        entry.filename = member
        return entry
    return member


def make(extra):
    out = BytesIO()
    with ZipFile(out, "w") as archive:
        archive.writestr(METADATA, BODY)
        archive.writestr(_raw_member(extra), b"other")
    raw = out.getvalue()
    if isinstance(extra, str) and "\\" in extra:
        with ZipFile(BytesIO(raw)) as archive:
            assert archive.infolist()[-1].orig_filename == extra
    return raw


@pytest.mark.parametrize("alias", [
    ROOT + "/./METADATA", ROOT + "//METADATA", "./" + METADATA,
    "/" + METADATA, "//" + METADATA, ROOT + "/x/../METADATA",
    ROOT + "/../METADATA", "x/../" + METADATA, "../" + METADATA,
    ROOT + "/. /METADATA", ROOT + "/.. /METADATA", ROOT + "/.../METADATA",
    ROOT + "/x/.. /METADATA", ROOT + "/METADATA:stream", ROOT + "/METADATA::$DATA",
    "C:/" + METADATA, "C:\\" + ROOT + "\\METADATA", "c:////" + METADATA,
    ROOT + "/.\\METADATA", ROOT + "\\\\METADATA", ROOT + "/./METADATA/child",
    ROOT + "/METADATA:stream/child", "./" + ROOT, ROOT + "/./METADATA/",
    "x/../" + ROOT, ROOT + "/x/../METADATA/child", ROOT + "/../METADATA/child",
    ROOT + "/. /METADATA/child", ROOT + "/.../METADATA/child", ROOT + "/METADATA. :stream",
])
def test_normalized_aliases_cannot_coexist_with_exact_metadata(alias):
    with pytest.raises(ValueError, match="metadata|Metadata"):
        bundle.wheel_metadata(WHEEL, raw=make(alias))


@pytest.mark.parametrize("mode", [stat.S_IFREG, stat.S_IFLNK, stat.S_IFIFO,
                                  stat.S_IFSOCK, stat.S_IFCHR, stat.S_IFBLK])
@pytest.mark.parametrize("prefix", [ROOT + "/", ROOT.upper() + "/"])
def test_parent_with_directory_spelling_but_non_directory_type_rejected(prefix, mode):
    info = ZipInfo(prefix)
    info.create_system = 3
    info.external_attr = (mode | 0o700) << 16
    with pytest.raises(ValueError, match="metadata|Metadata"):
        bundle.wheel_metadata(WHEEL, raw=make(info))


@pytest.mark.parametrize("extra", [ROOT + "/", ROOT.upper() + "/", ROOT + "/other/",
                                  "other/./METADATA", ROOT + "/other/METADATA", ROOT + "/METADATA.txt",
                                  "other/../unrelated.txt", "other/METADATA:stream"])
def test_unrelated_or_ordinary_directory_entries_do_not_alias_metadata(extra):
    name, version, _ = bundle.wheel_metadata(WHEEL, raw=make(extra))
    assert (name, str(version)) == ("fixture", "1.0")


@pytest.mark.parametrize("alias", [
    "fixture/./NOTICE.txt", "fixture//NOTICE.txt", "fixture/../NOTICE.txt",
    "fixture/NOTICE.txt:alternate", "fixture/x/../NOTICE.txt", "C:/fixture/NOTICE.txt",
])
def test_shared_collision_check_also_protects_notice_path(alias):
    out = BytesIO()
    with ZipFile(out, "w") as archive:
        archive.writestr("fixture/NOTICE.txt", b"notice")
        archive.writestr(alias, b"other")
    with ZipFile(BytesIO(out.getvalue())) as archive:
        with pytest.raises(ValueError, match="ambiguous license archive member"):
            bundle.reject_archive_aliases(archive, ["fixture/NOTICE.txt"], label="license")
