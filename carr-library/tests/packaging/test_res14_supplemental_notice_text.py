"""Synthetic supplemental notices: text admission and all-or-nothing selection."""
from hashlib import sha256
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PATH = ROOT / "packaging" / "build_windows_bundle.py"
if not PATH.is_file():
    PATH = Path(__file__).with_name("build_windows_bundle.py")
spec = importlib.util.spec_from_file_location("res14_notice_builder", PATH)
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)


def _record(source, component, body):
    filename = component + "-LICENSE.txt"
    (source / filename).write_bytes(body)
    return {"component": component, "version": "1.0", "file": filename,
            "sha256": sha256(body).hexdigest(), "commit": "a" * 40,
            "source": "https://example.invalid/repo/blob/" + "a" * 40 + "/LICENSE"}


def _setup(tmp_path, body, companion):
    source = tmp_path / "notices"
    source.mkdir()
    stage = tmp_path / "stage"
    stage.mkdir()
    record = _record(source, "fixture", body)
    records = [record]
    if companion == "before":
        records.insert(0, _record(source, "other", b"Other license"))
    elif companion == "after":
        records.append(_record(source, "other", b"Other license"))
    (source / "SOURCES.json").write_text(json.dumps(records), encoding="utf-8")
    return source, stage, records


@pytest.mark.parametrize("companion", ["none", "before", "after"])
@pytest.mark.parametrize("body", [
    b"", b" \t\r\n", b"\xef\xbb\xbf", "\u00a0\u2003\u3000".encode(),
    "\u200b\u200d\u2060".encode(), "\u0301\u0308".encode(),
    b"12345", b"---...", b"\x00", b"MIT\x00", b"M\x01IT", b"MIT\x1b[31m",
    b"MIT\x7f", "MIT\u0085".encode(), b"\xff", b"\xc0\xaf", b"\xed\xa0\x80",
    b"\xf0\x9f", b"PK\x03\x04", b"MIT\x0b", "MIT".encode("utf-16"),
    "MIT".encode("utf-32"), "\ufeff\u200b".encode(),
], ids=["empty", "ascii-space", "bom", "unicode-space", "format-only", "combining-only",
        "number-only", "punctuation-only", "nul", "embedded-nul", "control", "escape", "del", "c1",
        "invalid-byte", "overlong", "surrogate", "truncated-utf8", "zip", "vertical-tab",
        "utf16-not-permitted", "utf32-not-permitted", "bom-format"])
def test_invalid_selected_notice_does_not_stage_any_files(tmp_path, body, companion):
    source, stage, _ = _setup(tmp_path, body, companion)
    with pytest.raises(ValueError, match="text document"):
        builder.copy_wheel_notices(source, {"fixture": "1.0", "other": "1.0"}, stage)
    assert list(stage.iterdir()) == []
    assert (source / "fixture-LICENSE.txt").read_bytes() == body


@pytest.mark.parametrize("body", [
    b"MIT", b"\n\tLicense\r\n\f", "Ліцензія".encode(), "许可证".encode(),
    "\u200fرخصة".encode(), "licence\u0301".encode(), "© Permission granted".encode(),
    "Дозвіл".encode("utf-8-sig"), b"<html>License</html>", b"{\\rtf1 License}",
], ids=["ascii", "line-controls", "ukrainian", "chinese", "rtl", "combining", "copyright",
        "bom", "html-text", "rtf-text"])
def test_valid_selected_notice_stages_exact_bytes(tmp_path, body):
    source, stage, records = _setup(tmp_path, body, "before")
    builder.copy_wheel_notices(source, {"fixture": "1.0", "other": "1.0"}, stage)
    target = stage / "notices" / "wheels"
    assert (target / "fixture-LICENSE.txt").read_bytes() == body
    assert (target / "other-LICENSE.txt").read_bytes() == b"Other license"
    assert json.loads((target / "SOURCES.json").read_text(encoding="utf-8")) == records


@pytest.mark.parametrize("body", [b"12345", b"\x00", b"\xff", "\u200b".encode()])
def test_unselected_material_not_copied(tmp_path, body):
    source, stage, records = _setup(tmp_path, body, "after")
    builder.copy_wheel_notices(source, {"other": "1.0"}, stage)
    target = stage / "notices" / "wheels"
    assert set(p.name for p in target.iterdir()) == {"other-LICENSE.txt", "SOURCES.json"}
    assert json.loads((target / "SOURCES.json").read_text(encoding="utf-8")) == records[1:]
