"""A lexical pin must survive ordinary URL path normalization."""
from hashlib import sha256
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PATH = ROOT / "packaging" / "build_windows_bundle.py"
if not PATH.is_file():
    PATH = Path(__file__).with_name("build_windows_bundle.py")
spec = importlib.util.spec_from_file_location("res14_notice_source_builder", PATH)
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)

PIN = "a" * 40


def _prepare(tmp_path, source_url):
    source = tmp_path / "notices"
    source.mkdir()
    stage = tmp_path / "stage"
    stage.mkdir()
    body = b"Synthetic license"
    (source / "fixture-LICENSE.txt").write_bytes(body)
    record = {"component": "fixture", "version": "1.0", "file": "fixture-LICENSE.txt",
              "sha256": sha256(body).hexdigest(), "commit": PIN,
              "source": source_url}
    (source / "SOURCES.json").write_text(json.dumps([record]), encoding="utf-8")
    return source, stage, record


@pytest.mark.parametrize("path", [
    f"/repo/blob/{PIN}/../main/LICENSE", f"/repo/blob/{PIN}/./LICENSE",
    f"/repo/blob/{PIN}/%2e%2e/main/LICENSE", f"/repo/blob/{PIN}/%2E%2E/main/LICENSE",
    f"/repo/blob/{PIN}/%2e/LICENSE", f"/repo/blob/{PIN}/.%2e/main/LICENSE",
    f"/repo/blob/{PIN}/%2e./main/LICENSE", f"/repo/blob/{PIN}/%252e%252e/main/LICENSE",
    f"/repo/blob/{PIN}/sub%2f..%2f..%2fmain/LICENSE", f"/repo/blob/{PIN}/..%5cmain/LICENSE",
    f"/repo/blob/{PIN}/%2F/LICENSE", f"/repo/blob/{PIN}/%5C/LICENSE",
    f"/repo/blob/{PIN}//LICENSE", f"//repo/blob/{PIN}/LICENSE",
    f"/repo/blob/{PIN}/LICENSE/", f"/repo/blob/{PIN}/", f"/repo/blob/{PIN}",
    f"/repo/blob/{PIN}/%00LICENSE", f"/repo/blob/{PIN}/%09LICENSE",
    f"/repo/blob/{PIN}/%0aLICENSE", f"/repo/blob/{PIN}/%0dLICENSE",
    f"/repo/blob/{PIN}/%7fLICENSE", f"/repo/blob/{PIN}/%C2%85LICENSE",
    f"/repo/blob/{PIN}/%zzLICENSE", f"/repo/blob/{PIN}/%LICENSE",
    f"/repo/blob/{PIN}/%ffLICENSE", f"/repo/blob/{PIN}/%25LICENSE",
    f"/repo/blob/{PIN}/%3f/LICENSE", f"/repo/blob/{PIN}/%23/LICENSE",
])
def test_ambiguous_path_cannot_authorize_supplemental_notice(tmp_path, path):
    source, stage, _ = _prepare(tmp_path, "https://example.invalid" + path)
    with pytest.raises(ValueError, match="provenance"):
        builder.copy_wheel_notices(source, {"fixture": "1.0"}, stage)
    assert list(stage.iterdir()) == []


@pytest.mark.parametrize("url", [
    f"https://github.com/owner/repo/blob/{PIN}/LICENSE",
    f"https://raw.githubusercontent.com/owner/repo/{PIN}/LICENSE",
    f"https://example.invalid/repo/blob/{PIN}/LICENSE.txt",
    f"https://example.invalid:443/repo/blob/{PIN}/docs/LICENSE",
    f"https://example.invalid/repo/blob/{PIN}/docs/License%20Text.txt",
    f"https://example.invalid/repo/blob/{PIN}/docs/Ліцензія.txt",
    f"https://example.invalid/repo/blob/{PIN}/docs/%D0%9B.txt",
])
def test_unambiguous_pinned_path_preserves_exact_source(tmp_path, url):
    source, stage, record = _prepare(tmp_path, url)
    builder.copy_wheel_notices(source, {"fixture": "1.0"}, stage)
    target = stage / "notices" / "wheels"
    assert (target / "fixture-LICENSE.txt").read_bytes() == b"Synthetic license"
    assert json.loads((target / "SOURCES.json").read_text(encoding="utf-8")) == [record]
