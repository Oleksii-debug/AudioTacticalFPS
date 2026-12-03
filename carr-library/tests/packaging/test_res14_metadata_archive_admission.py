"""Synthetic wheel metadata must be an unambiguous ordinary ZIP member."""
from io import BytesIO
from pathlib import Path
import stat
import sys
import warnings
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
BODY = b"Metadata-Version: 2.4\nName: fixture\nVersion: 1.0\nLicense-Expression: MIT\n\n"


def _raw_member(member):
    # ZipInfo normalizes native backslashes on Windows. The fixture must
    # preserve the raw hostile ZIP name instead of testing a sanitized path.
    if isinstance(member, str) and "\\" in member:
        entry = ZipInfo(member)
        entry.filename = member
        return entry
    return member


def wheel_bytes(primary=METADATA, extras=()):
    out = BytesIO()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        with ZipFile(out, "w") as archive:
            archive.writestr(_raw_member(primary), BODY)
            for extra in extras:
                archive.writestr(_raw_member(extra), b"other")
    raw = out.getvalue()
    with ZipFile(BytesIO(raw)) as archive:
        for index, member in enumerate((primary, *extras)):
            if isinstance(member, str) and "\\" in member:
                assert archive.infolist()[index].orig_filename == member
    return raw


@pytest.mark.parametrize("alias", [
    METADATA, ROOT + "/metadata", ROOT.upper() + "/METADATA",
    ROOT + "/METADATA.", ROOT + "/METADATA ", ROOT + "/METADATA...  ",
    ROOT + " /METADATA", ROOT + "./METADATA", ROOT + "\\METADATA",
    ROOT + "/METADATA/", ROOT + "/METADATA/child", ROOT + "\\METADATA\\child",
    ROOT, ROOT.upper(), ROOT + ".", ROOT + " ",
])
def test_metadata_alias_or_conflict_rejected(alias):
    with pytest.raises(ValueError, match="metadata|Metadata"):
        bundle.wheel_metadata(WHEEL, raw=wheel_bytes(extras=(alias,)))


@pytest.mark.parametrize("mode", [stat.S_IFLNK, stat.S_IFDIR, stat.S_IFIFO,
                                  stat.S_IFSOCK, stat.S_IFCHR, stat.S_IFBLK])
def test_nonordinary_metadata_unix_member_rejected(mode):
    info = ZipInfo(METADATA)
    info.create_system = 3
    info.external_attr = (mode | 0o600) << 16
    with pytest.raises(ValueError, match="metadata|Metadata"):
        bundle.wheel_metadata(WHEEL, raw=wheel_bytes(info))


def test_dos_directory_metadata_rejected():
    info = ZipInfo(METADATA)
    info.create_system = 0
    info.external_attr = 0x10
    with pytest.raises(ValueError, match="metadata|Metadata"):
        bundle.wheel_metadata(WHEEL, raw=wheel_bytes(info))


def test_nul_truncated_metadata_rejected():
    raw = wheel_bytes(primary=METADATA + "_extra")
    raw = raw.replace((METADATA + "_extra").encode(), (METADATA + "\x00extra").encode())
    with pytest.raises(ValueError, match="metadata|Metadata"):
        bundle.wheel_metadata(WHEEL, raw=raw)


@pytest.mark.parametrize("extra", [ROOT + "/", ROOT + "/WHEEL", ROOT + "/licenses/LICENSE",
                                  "fixture/METADATA", "fixture/METADATA.txt", ROOT + "/METADATA.txt"])
def test_distinct_ordinary_members_remain_accepted(extra):
    name, version, metadata = bundle.wheel_metadata(WHEEL, raw=wheel_bytes(extras=(extra,)))
    assert (name, str(version), metadata["License-Expression"]) == ("fixture", "1.0", "MIT")


@pytest.mark.parametrize("number", ["1e309", "-1e309", "1.0e99999", "-9E+99999"])
@pytest.mark.parametrize("label", ["runtime SBOM", "wheel notice inventory"])
def test_overflowed_json_number_rejected(number, label):
    with pytest.raises(ValueError, match="non-finite"):
        bundle.load_runtime_sbom((f'{{"nested": [{number}]}}').encode(), label=label)


@pytest.mark.parametrize("number", ["1.5", "0.0", "-1e-200", "1e308", "1e-400"])
def test_finite_json_number_accepted(number):
    assert bundle.load_runtime_sbom((f'{{"value": {number}}}').encode())["value"] == float(number)
