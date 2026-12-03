"""Execute the native launcher's exact embedded Python loader with synthetic files.

This proves helper seal admission and source snapshot execution on the current
host. Native C compilation and process behavior remain separate Windows gates.
"""
import ast
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]


def loader():
    source = (ROOT / "packaging/native-launcher/launcher.c").read_text(encoding="utf-8")
    block = source.split("static const wchar_t owner_setup_code[] =", 1)[1].split(
        "\n\nstatic int run(void)", 1)[0]
    return "".join(ast.literal_eval('"' + value + '"')
                   for value in re.findall(r'L"((?:\\.|[^"\\])*)"', block))


@pytest.fixture
def core(tmp_path):
    root = tmp_path / "source Київ & spaces"
    root.mkdir()
    shutil.copyfile(ROOT / "packaging/install_windows.py", root / "install_windows.py")
    for name in ("Install.cmd", "ResearchLibrary.cmd", "CheckInstallation.cmd", "README.txt",
                 "install.lock", "wheelhouse/synthetic.whl", "runtime/python.exe"):
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"Public synthetic bytes; never run as an executable.\n")
    return root


def seal(root):
    files = {path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
             for path in root.rglob("*") if path.is_file() and path.name != "bundle-manifest.json"}
    (root / "bundle-manifest.json").write_text(json.dumps(dict(
        schema=1, source_commit="a" * 40, bundled_python=True, files=files)), encoding="utf-8")


def helper(root):
    path = root / "tools/native-setup/setup_local_native.py"
    path.parent.mkdir(parents=True)
    path.write_text(
        "import json,sys\nfrom pathlib import Path\n"
        "Path(__file__).with_name('called.json').write_text(json.dumps(sys.argv),encoding='utf-8')\n",
        encoding="utf-8")
    return path


def invoke(root, mode):
    return subprocess.run([sys.executable, "-I", "-B", "-c", loader(), str(root), mode],
                          capture_output=True, text=True, timeout=30)


@pytest.mark.parametrize("mode", ["launch", "self-test", "check-installation", "launcher-check"])
def test_sealed_helper_receives_exact_native_mode(core, mode):
    path = helper(core)
    seal(core)
    result = invoke(core, mode)
    assert result.returncode == 0, result.stderr
    assert json.loads(path.with_name("called.json").read_text(encoding="utf-8")) == [
        str(path), "--bundle", str(core), "--native-launcher", mode]


def test_unlisted_helper_is_not_executed_on_an_older_valid_core(core):
    seal(core)
    path = helper(core)
    result = invoke(core, "launch")
    assert result.returncode != 0
    assert not path.with_name("called.json").exists()


def test_changed_sealed_helper_is_not_executed(core):
    path = helper(core)
    seal(core)
    path.write_text(path.read_text(encoding="utf-8") + "\n# changed\n", encoding="utf-8")
    result = invoke(core, "launch")
    assert result.returncode != 0
    assert not path.with_name("called.json").exists()
