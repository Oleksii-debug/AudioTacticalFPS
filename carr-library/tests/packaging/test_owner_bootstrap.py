"""Real first-party package, path and archive admission; no binary execution."""
import copy
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import stat
from types import SimpleNamespace
from zipfile import ZipFile, ZipInfo

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("owner_setup_tests", ROOT / "packaging/setup_owner.py")
setup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(setup)


def encoded(value):
    return (json.dumps(value, indent=2, sort_keys=True) + "\n").encode()


def put(root, name, raw):
    (root / name).write_bytes(raw)
    return dict(bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest())


@pytest.fixture
def package(tmp_path):
    root = tmp_path / "source-only setup Ω"
    root.mkdir()
    files = {}
    for name in ("setup_owner.py", "SetupResonance.cmd.in", "owner-bootstrap-tools.json", "OWNER_SETUP.txt"):
        files[name] = put(root, name, (ROOT / "packaging" / name).read_bytes())
    for name in setup.PROOFS:
        files[name] = put(root, name, encoded({"synthetic": name}))
    wheel = "universal_research_library-1.0-py3-none-any.whl"
    files[wheel] = put(root, wheel, b"synthetic first-party wheel; never executed")
    recipe = dict(schema=1, kind="qualified-core-owner-bootstrap", repository=setup.REPOSITORY,
                  source_commit="a" * 40, source_tree="b" * 40, bootstrap_source_commit="c" * 40,
                  application_wheel=wheel, files=files,
                  tools_sha256=files["owner-bootstrap-tools.json"]["sha256"],
                  python=dict(url="https://github.com/astral-sh/python-build-standalone/releases/download/pinned/python.tar.gz",
                              bytes=10, sha256="d" * 64),
                  core_manifest_sha256=files[setup.PROOFS[0]]["sha256"],
                  local_manifest_sha256=files[setup.PROOFS[1]]["sha256"])
    rewrite(root, recipe)
    # Loading the copied source binds its own __file__ to the package under test.
    spec = importlib.util.spec_from_file_location("copied_owner_setup", root / "setup_owner.py")
    copied = importlib.util.module_from_spec(spec)
    # The actual launcher uses -B. Compile the exact copied fixture without
    # creating an extra __pycache__ input when ci_check uses a fresh interpreter.
    exec(compile((root / "setup_owner.py").read_bytes(), str(root / "setup_owner.py"), "exec"), copied.__dict__)
    return root, recipe, copied


def rewrite(root, recipe):
    raw = encoded(recipe)
    (root / "owner-bootstrap.json").write_bytes(raw)
    template = (root / "SetupResonance.cmd.in").read_bytes()
    (root / "SetupResonance.cmd").write_bytes(template.replace(b"__RECIPE_SHA256__", hashlib.sha256(raw).hexdigest().encode()))


def test_default_is_read_only_without_loading_inputs_or_downloading(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(setup, "_admit", lambda *a: pytest.fail("No input reads before consent."))
    monkeypatch.setattr(setup, "_download", lambda *a: pytest.fail("No network before consent."))
    assert setup.main(["--package", str(tmp_path / "absent")]) == 0
    assert "No download" in capsys.readouterr().out
    assert not list(tmp_path.iterdir())


def test_complete_source_only_package_and_generated_launcher_are_bound(package):
    root, recipe, copied = package
    before = {p.name: p.read_bytes() for p in root.iterdir()}
    _root, actual, tools, captured = copied._admit(root)
    assert actual == recipe and set(captured) == set(recipe["files"])
    assert tools["git"]["sha256"] == "e9a9cad9be796c049d2bf709aadb728d85615011675b8e0c67548bda66f30d28"
    assert before == {p.name: p.read_bytes() for p in root.iterdir()}


@pytest.mark.parametrize("name", ["setup_owner.py", "owner-bootstrap-tools.json",
                                  "OWNER_SETUP.txt", "core-bundle-manifest.json",
                                  "universal_research_library-1.0-py3-none-any.whl",
                                  "SetupResonance.cmd"])
def test_changed_first_party_input_never_passes_admission(package, name):
    root, _recipe, copied = package
    (root / name).write_bytes(b"changed")
    with pytest.raises(ValueError):
        copied._admit(root)


@pytest.mark.parametrize("case", ["missing", "extra", "boolean-schema", "foreign-repo",
                                  "wrong-core", "wrong-local", "wrong-tools", "bad-commit",
                                  "bad-bootstrap", "native-payload", "boolean-size", "unsafe-name"])
def test_recipe_cannot_broaden_the_qualified_owner_package(package, case):
    root, recipe, copied = package
    data = copy.deepcopy(recipe)
    if case == "missing":
        data["files"].pop("OWNER_SETUP.txt")
    elif case == "extra":
        (root / "private.txt").write_text("outside input")
    elif case == "boolean-schema":
        data["schema"] = True
    elif case == "foreign-repo":
        data["repository"] = "https://example.invalid/repository"
    elif case == "wrong-core":
        data["core_manifest_sha256"] = "0" * 64
    elif case == "wrong-local":
        data["local_manifest_sha256"] = "0" * 64
    elif case == "wrong-tools":
        data["tools_sha256"] = "0" * 64
    elif case == "bad-commit":
        data["source_commit"] = "main"
    elif case == "bad-bootstrap":
        data["bootstrap_source_commit"] = "main"
    elif case == "native-payload":
        data["files"]["msvcp140.dll"] = put(root, "msvcp140.dll", b"inert fixture")
    elif case == "boolean-size":
        data["files"]["OWNER_SETUP.txt"]["bytes"] = True
    else:
        data["application_wheel"] = "../outside.whl"
    rewrite(root, data)
    with pytest.raises(ValueError):
        copied._admit(root)


def test_wrong_bootstrap_source_refuses_to_act_as_package_entrypoint(package):
    root, _recipe, _copied = package
    # The repository module is a different __file__; exact source bytes still match.
    changed = (root / "setup_owner.py").read_bytes().replace(b"MAX_LOG = 4", b"MAX_LOG = 3")
    data = json.loads((root / "owner-bootstrap.json").read_bytes())
    data["files"]["setup_owner.py"] = put(root, "setup_owner.py", changed)
    rewrite(root, data)
    with pytest.raises(ValueError, match="belonging"):
        setup._admit(root)


@pytest.mark.parametrize("value", ["http://github.com/file", "https://foreign.invalid/file",
                                   "https://user@github.com/file", "https://github.com:444/file",
                                   "https://github.com/file#fragment"])
def test_tool_download_rejects_unreviewed_transport_or_authority(value):
    with pytest.raises(ValueError):
        setup._url(value)


def test_private_signed_release_asset_redirect_remains_usable():
    value = "https://release-assets.githubusercontent.com/github-production-release-asset/a?signature=public"
    assert setup._url(value) == value


@pytest.mark.parametrize("member", ["../outside", "/absolute", "cmd/../escape", "cmd\\git.exe",
                                    "cmd/NUL", "cmd/alias. ", "cmd/file:stream"])
def test_git_extraction_rejects_unsafe_windows_paths(tmp_path, member):
    archive = tmp_path / "tool.zip"
    with ZipFile(archive, "w") as stream:
        stream.writestr(member, b"inert")
    with pytest.raises(ValueError):
        setup._extract_git(archive, tmp_path / "git")
    assert not (tmp_path / "outside").exists()


def test_git_extraction_retains_original_licenses_without_executing(tmp_path):
    archive = tmp_path / "tool.zip"
    members = {"cmd/git.exe": b"INERT NONEXECUTABLE", "LICENSE.txt": b"original public notice",
               "mingw64/bin/helper.dll": b"INERT NONEXECUTABLE"}
    with ZipFile(archive, "w") as stream:
        for name, raw in members.items():
            stream.writestr(name, raw)
    target = tmp_path / "git"
    assert setup._extract_git(archive, target) == target / "cmd/git.exe"
    assert {p.relative_to(target).as_posix(): p.read_bytes() for p in target.rglob("*") if p.is_file()} == members


@pytest.mark.parametrize("case", ["case-alias", "symlink", "oversize"])
def test_git_archive_rejects_ambiguous_or_nonregular_inventory(tmp_path, case):
    archive = tmp_path / "tool.zip"
    with ZipFile(archive, "w") as stream:
        if case == "case-alias":
            stream.writestr("cmd/git.exe", b"a")
            stream.writestr("CMD/GIT.EXE", b"b")
        elif case == "symlink":
            entry = ZipInfo("cmd/git.exe")
            entry.external_attr = (stat.S_IFLNK | 0o777) << 16
            stream.writestr(entry, b"../../outside")
        else:
            for index in range(20001):
                stream.writestr("x" + str(index), b"")
    with pytest.raises(ValueError):
        setup._extract_git(archive, tmp_path / "git")


def test_environment_is_child_only_and_drops_ambient_credentials_and_python(tmp_path, monkeypatch):
    monkeypatch.setenv("SystemRoot", str(tmp_path / "Windows"))
    monkeypatch.setenv("PIP_EXTRA_INDEX_URL", "https://credential.invalid")
    monkeypatch.setenv("GIT_CONFIG_COUNT", "10")
    monkeypatch.setenv("PYTHONPATH", "/foreign")
    monkeypatch.setenv("SSLKEYLOGFILE", str(tmp_path / "unwanted"))
    before = dict(os.environ)
    env = setup._environment(tmp_path, tmp_path / "python/python.exe", tmp_path / "git/cmd/git.exe")
    assert "PIP_EXTRA_INDEX_URL" not in env and "GIT_CONFIG_COUNT" not in env
    assert "PYTHONPATH" not in env and "SSLKEYLOGFILE" not in env
    assert env["GIT_ALLOW_PROTOCOL"] == "https"
    assert env["PIP_CONFIG_FILE"] == os.devnull
    assert str(tmp_path / "git/cmd") in env["PATH"]
    assert dict(os.environ) == before


@pytest.mark.parametrize("case", ["existing", "package-child", "work-child", "parent"])
def test_existing_or_overlapping_output_preserves_inputs(tmp_path, case, monkeypatch):
    package, work = tmp_path / "package", tmp_path / "work"
    package.mkdir()
    work.mkdir()
    output = {"existing": tmp_path / "existing", "package-child": package / "new",
              "work-child": work / "new", "parent": tmp_path}[case]
    if case == "existing":
        output.mkdir()
        (output / "keep").write_text("original")
    with pytest.raises((ValueError, FileExistsError)):
        setup._fresh_output(package, work, output)
    if case == "existing":
        assert (output / "keep").read_text() == "original"


@pytest.mark.parametrize("failed", [False, True])
def test_owned_child_is_stopped_before_diagnostics_are_released(tmp_path, failed):
    events = []
    class Child:
        returncode = 1 if failed else 0
        def poll(self):
            return self.returncode
    def start(args, **options):
        events.append("start")
        options["stdout"].write(b"bounded synthetic output")
        return Child()
    owner = SimpleNamespace(start_owned_process=start, stop_owned_process=lambda child: events.append("stop"))
    if failed:
        with pytest.raises(RuntimeError, match="failed"):
            setup._run(owner, ["/absolute/inert"], tmp_path, {}, "step")
    else:
        assert setup._run(owner, ["/absolute/inert"], tmp_path, {}, "step") == b"bounded synthetic output"
    assert events == ["start", "stop"]


def test_launcher_uses_only_system_first_stage_and_never_weakens_policy():
    text = (ROOT / "packaging/SetupResonance.cmd.in").read_text(encoding="utf-8")
    assert text.count("__RECIPE_SHA256__") == 1
    assert "System32\\WindowsPowerShell" in text
    assert "System32/curl.exe" in text and "System32/tar.exe" in text
    assert "--max-filesize" in text and "--max-time 300" in text
    assert "ExecutionPolicy" not in text and "Invoke-Expression" not in text
    assert "Get-FileHash" in text and " --download " in text
    assert max(map(len, text.splitlines())) < 7000


def test_generator_loading_staged_admission_preserves_exact_inventory(package):
    root, _recipe, _copied = package
    spec = importlib.util.spec_from_file_location("owner_builder_tests", ROOT / "packaging/build_owner_bootstrap.py")
    builder = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(builder)
    before = {p.name: p.read_bytes() for p in root.iterdir()}
    staged = builder._module("staged_owner_regression", root / "setup_owner.py")
    staged._admit(root)
    assert before == {p.name: p.read_bytes() for p in root.iterdir()}
