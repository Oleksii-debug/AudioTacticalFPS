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

@pytest.mark.parametrize("limit,allowed", [(1, False), (2, True), (None, True)])
@pytest.mark.parametrize("snapshot", [False, True])
def test_actual_member_budget_precedes_alias_scan(tmp_path, monkeypatch, limit, allowed, snapshot):
    raw = wheel_bytes(extras=("ordinary",))
    path = tmp_path / WHEEL
    path.write_bytes(raw)
    if not allowed:
        def unexpected(*args, **kwargs):
            pytest.fail("alias scan ran before member budget")
        monkeypatch.setattr(bundle, "reject_archive_aliases", unexpected)
        with pytest.raises(ValueError, match="archive-member budget"):
            bundle.wheel_metadata(path, raw=raw if snapshot else None, max_members=limit)
    else:
        name, version, metadata = bundle.wheel_metadata(
            path, raw=raw if snapshot else None, max_members=limit)
        assert (name, str(version), metadata["License-Expression"]) == ("fixture", "1.0", "MIT")
    assert path.read_bytes() == raw


def test_deep_unrelated_path_only_slices_selected_prefix_lengths(monkeypatch):
    extra = "/".join(["deep"] * 4096)
    raw = wheel_bytes(extras=(extra,))
    original = bundle._archive_path_keys
    lengths = []

    class CountingTuple(tuple):
        def __getitem__(self, index):
            if isinstance(index, slice):
                lengths.append(index.stop)
            return super().__getitem__(index)

    def counted(name):
        keys = original(name)
        return {CountingTuple(key) for key in keys} if name == extra else keys

    monkeypatch.setattr(bundle, "_archive_path_keys", counted)
    name, version, metadata = bundle.wheel_metadata(WHEEL, raw=raw)
    assert (name, str(version), metadata["License-Expression"]) == ("fixture", "1.0", "MIT")
    # Previously 4095 slices, totalling 8,386,560 tuple elements.
    assert lengths == [2]


@pytest.mark.parametrize("ancestor", [METADATA, ROOT + "/licenses/LICENSE"])
def test_deep_descendant_of_selected_member_still_rejected(ancestor):
    selected = [METADATA, ROOT + "/licenses/LICENSE"]
    raw = wheel_bytes(extras=(selected[1], ancestor + "/" + "x/" * 4096 + "leaf"))
    with ZipFile(BytesIO(raw)) as archive:
        with pytest.raises(ValueError, match="ambiguous"):
            bundle.reject_archive_aliases(archive, selected, label="selected")



@pytest.mark.parametrize("method", [0, 8, 12, 14])
@pytest.mark.parametrize("snapshot", [False, True])
def test_bounded_metadata_read_and_audit_compression_policy(tmp_path, monkeypatch, method, snapshot):
    from zipfile import ZipExtFile, ZIP_STORED, ZIP_DEFLATED
    allowed = (ZIP_STORED, ZIP_DEFLATED)
    out = BytesIO()
    with ZipFile(out, "w", compression=method) as archive:
        archive.writestr(METADATA, BODY)
    raw = out.getvalue()
    path = tmp_path / WHEEL
    path.write_bytes(raw)
    calls = []
    original = ZipExtFile.read

    def tracked(stream, n=-1):
        calls.append(n)
        return original(stream, n)

    monkeypatch.setattr(ZipExtFile, "read", tracked)
    if method not in allowed:
        with pytest.raises(ValueError, match="metadata compression"):
            bundle.wheel_metadata(path, raw=raw if snapshot else None,
                                  allowed_compression=allowed)
        assert not calls
        # The additional codec policy is explicitly opt-in for the auditor.
        assert bundle.wheel_metadata(path, raw=raw if snapshot else None)[2]["Name"] == "fixture"
    else:
        assert bundle.wheel_metadata(path, raw=raw if snapshot else None,
                                     allowed_compression=allowed)[2]["Name"] == "fixture"
    assert calls == [len(BODY) + 1]
    assert path.read_bytes() == raw
