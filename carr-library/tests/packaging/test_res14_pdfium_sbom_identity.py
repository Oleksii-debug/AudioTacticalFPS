"""Exact historically replayed PDFium wheel identity, not redistribution clearance."""
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2] / "packaging"
sys.path.insert(0, str(ROOT))
try:
    import build_windows_bundle as bundle
finally:
    sys.path.pop(0)

WHEEL = "pypdfium2-5.13.0-py3-none-win_amd64.whl"
DIGEST = "47dcca2a8d507b5fd24f94c3c9d48fb379430f097bc20f01beff6c963ffbcedb"


@pytest.mark.parametrize("profile", ["windows", "windows-semantic"])
def test_pdfium_sbom_binds_exact_selected_wheel(profile):
    pins = bundle.read_lock(ROOT / f"{profile}-cp311.lock")
    bom = bundle.load_runtime_sbom((ROOT / f"{profile}-sbom.cdx.json").read_bytes())
    bundle.validate_runtime_sbom(bom, pins)
    component, = [c for c in bom["components"] if c["name"] == "pypdfium2"]
    assert component["version"] == "5.13.0"
    assert pins["pypdfium2"][0] == "5.13.0"
    assert DIGEST in pins["pypdfium2"][1]
    assert component["hashes"] == [{"alg": "SHA-256", "content": DIGEST}]
    selected = {"pypdfium2": (Path(WHEEL), "5.13.0", None)}
    projection = {"components": [component]}
    bundle.validate_selected_sbom(projection, selected, {WHEEL: DIGEST})
    alternate = next(d for d in pins["pypdfium2"][1] if d != DIGEST)
    with pytest.raises(ValueError, match="excludes the selected wheel"):
        bundle.validate_selected_sbom(projection, selected, {WHEEL: alternate})


@pytest.mark.parametrize("filename", ["RUNNING.md", "START_UK.txt", "START_V3_UK.txt"])
def test_pdfium_distribution_documentation_acknowledges_native_components(filename):
    """The actual staged English and Ukrainian guides must retain both credits."""
    text = (ROOT.parent / "docs" / filename).read_text(encoding="utf-8")
    assert text.count("This software is based in part on the work of the FreeType Team.") == 1
    assert text.count("This software is based in part on the work of the Independent JPEG Group.") == 1
    assert "pypdfium2" in text
    if filename.endswith(".txt"):
        assert "PDFium використовує код FreeType" in text
        assert "Зберігайте повні оригінальні ліцензійні тексти" in text
    else:
        assert "Retain the complete original PDFium and third-party notices" in text
