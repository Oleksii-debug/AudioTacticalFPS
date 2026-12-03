"""Actual packaging and hash boundaries with inert runtime fixtures; no native claim."""
import base64
import csv
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
from types import SimpleNamespace
from zipfile import ZIP_DEFLATED, ZipFile

import pytest

from tests.packaging.test_windows_bundle import ROOT, module, wheel
from tests.security.conftest import repository
from tests.security.test_update_source import owner_document


@pytest.mark.parametrize("prefix,count", [("windows", 21), ("windows-semantic", 57)])
def test_optional_lock_and_sbom_are_exact_prior_plus_trusted_union(prefix, count):
    builder = module("build_windows_bundle")
    packaging = ROOT / "packaging"
    base = builder.read_lock(packaging / (prefix + "-cp311.lock"))
    trusted = builder.read_lock(packaging / "trusted-client.lock")
    actual = builder.read_lock(packaging / (prefix + "-trusted-client-cp311.lock"))
    assert len(actual) == count and set(actual) == set(base) | set(trusted)
    for name, value in base.items():
        assert actual[name] == value
    for name, (version, hashes) in trusted.items():
        # Existing records are byte-for-byte the base authority above. They
        # may include other platform wheels or an sdist, but must still share
        # a reviewed trusted artifact. New names use the full trusted record.
        assert actual[name][0] == version
        if name in base:
            assert actual[name][1] & hashes
        else:
            assert actual[name] == trusted[name]
    prior = json.loads((packaging / (prefix + "-sbom.cdx.json")).read_bytes())
    current = json.loads((packaging / (prefix + "-trusted-client-sbom.cdx.json")).read_bytes())
    builder.validate_runtime_sbom(current, actual)
    old = {row["bom-ref"]: row for row in prior["components"]}
    new = {row["bom-ref"]: row for row in current["components"]}
    assert len(new) == count and all(new[key] == row for key, row in old.items())
    edges = {row["ref"]: set(row.get("dependsOn", ())) for row in current["dependencies"]}
    assert all(set(row.get("dependsOn", ())) <= edges[row["ref"]]
               for row in prior["dependencies"])
    by_name = {row["name"]: row for row in current["components"]}
    assert edges[by_name["tuf"]["bom-ref"]] == {
        by_name["securesystemslib"]["bom-ref"], by_name["urllib3"]["bom-ref"]}


@pytest.fixture(scope="module")
def inert_source_tree(tmp_path_factory):
    """Copy ordinary setup source only; replace explicit fixture inputs, never product pins."""
    target = tmp_path_factory.mktemp("signed-update-builder") / "fixture-source"
    target.mkdir()
    for name in ("packaging", "src", "scripts"):
        # Source/tooling has no selected runtime or model payload in this fixture.
        shutil.copytree(ROOT / name, target / name,
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    docs = target / "docs"
    docs.mkdir()
    for source in (ROOT / "docs").iterdir():
        if source.is_file() and source.suffix in (".txt", ".md"):
            shutil.copyfile(source, docs / source.name)
    return target


@pytest.fixture
def build_input(tmp_path, monkeypatch, repository, inert_source_tree):
    builder = module("build_windows_bundle")
    monkeypatch.setattr(builder, "HERE", inert_source_tree / "packaging")
    # The source verifier is real and observes a separate tiny committed repo.
    repo = tmp_path / "source-repository"
    package = repo / "carr-library/src/carr_library"
    package.mkdir(parents=True)
    project = repo / "carr-library/pyproject.toml"
    project.write_text('[project]\nname="universal-research-library"\nversion="1.0"\n'
                       'dependencies=["fixture==1.0"]\n[tool.setuptools]\npackages=["carr_library"]\n'
                       'package-dir={""="src"}\n', encoding="utf-8")
    main = b"raise SystemExit('inert source fixture; never launched')\n"
    (package / "__main__.py").write_bytes(main)
    git = shutil.which("git")
    assert git is not None
    environment = dict(os.environ, GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
                       GIT_AUTHOR_NAME="Synthetic Test", GIT_AUTHOR_EMAIL="test@example.invalid",
                       GIT_COMMITTER_NAME="Synthetic Test", GIT_COMMITTER_EMAIL="test@example.invalid")
    def command(*args):
        return subprocess.check_output([git, "-C", str(repo), *args], env=environment,
                                       text=True, timeout=15).strip()
    command("init", "-q")
    command("add", ".")
    command("commit", "-qm", "Synthetic signed-update source")
    commit = command("rev-parse", "HEAD")
    app = tmp_path / "universal_research_library-1.0-py3-none-any.whl"
    info = "universal_research_library-1.0.dist-info/"
    payload = {
        "carr_library/__main__.py": main,
        info + "METADATA": b"Metadata-Version: 2.4\nName: universal-research-library\nVersion: 1.0\nRequires-Dist: fixture==1.0\n",
        info + "WHEEL": b"Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: py3-none-any\n",
    }
    rows = [[name, "sha256=" + base64.urlsafe_b64encode(sha256(raw).digest()).decode().rstrip("="),
             str(len(raw))] for name, raw in payload.items()]
    rows.append([info + "RECORD", "", ""])
    record = io.StringIO(newline="")
    csv.writer(record, lineterminator="\n").writerows(rows)
    with ZipFile(app, "w", ZIP_DEFLATED) as archive:
        for name, raw in payload.items():
            archive.writestr(name, raw)
        archive.writestr(info + "RECORD", record.getvalue().encode())
    source_verifier = module("source_wheel")
    monkeypatch.setattr(builder, "verify_application_source",
                        lambda path, sha: source_verifier.verify_application_wheel(path, repo, sha))
    wheelhouse = tmp_path / "wheelhouse"
    wheelhouse.mkdir()
    wheels = [wheel(wheelhouse, "fixture")]
    original_pins = builder.read_lock(ROOT / "packaging/trusted-client.lock")
    wheels += [wheel(wheelhouse, name, version) for name, (version, _hashes) in original_pins.items()]
    lock_bytes = "\n".join(path.stem.split("-")[0] + "==" + path.stem.split("-")[1]
                           + " --hash=sha256:" + builder.sha256(path) for path in wheels) + "\n"
    lock = tmp_path / "synthetic.lock"
    lock.write_text(lock_bytes, encoding="ascii")
    # These hashes are deliberately synthetic and live only in the copied test
    # tree; real union-profile identities are checked independently above.
    (builder.HERE / "trusted-client.lock").write_text(
        "\n".join(line for line in lock_bytes.splitlines() if not line.startswith("fixture==")) + "\n",
        encoding="ascii")
    runtime = tmp_path / "inert-python.tar.gz"
    with tarfile.open(runtime, "w:gz") as archive:
        raw = b"not executable; actual extraction and inventory fixture"
        member = tarfile.TarInfo("python/python.exe")
        member.size = len(raw)
        archive.addfile(member, io.BytesIO(raw))
    runtime_metadata = json.loads((ROOT / "packaging/windows-python.json").read_bytes())
    runtime_metadata["download"]["sha256"] = builder.sha256(runtime)
    (builder.HERE / "windows-python.json").write_text(json.dumps(runtime_metadata), encoding="utf-8")
    raw_profile = owner_document(repository, installed_source_commit=commit)
    profile = tmp_path / "owner-profile.json"
    profile.write_bytes(raw_profile)
    output = tmp_path / "prepared bundle Ω"
    kwargs = dict(source_commit=commit, python_archive=runtime, update_source=profile,
                  update_source_sha256=sha256(raw_profile).hexdigest())
    return SimpleNamespace(builder=builder, args=(app, wheelhouse, lock, output), kwargs=kwargs,
                           profile=profile, raw_profile=raw_profile, output=output,
                           repository=repository, source_commit=commit)


def test_full_inert_bundle_seals_exact_owner_profile_and_guide(build_input):
    value = build_input
    result = value.builder.build_bundle(*value.args, **value.kwargs)
    assert result["output"] == str(value.output)
    module("install_windows").verify(value.output)
    manifest = json.loads((value.output / "bundle-manifest.json").read_bytes())
    assert (value.output / "updates/owner-source.json").read_bytes() == value.raw_profile
    assert manifest["files"]["updates/owner-source.json"] == sha256(value.raw_profile).hexdigest()
    assert (value.output / "SIGNED_UPDATES_SETUP.txt").read_bytes() == (ROOT / "docs/SIGNED_UPDATES_SETUP.txt").read_bytes()
    assert manifest["source_commit"] == value.source_commit and manifest["bundled_python"] is True
    assert json.loads((value.output / "application-source.json").read_bytes())["source_commit"] == value.source_commit
    assert not (value.output / ".venv").exists()


@pytest.mark.parametrize("change", ["no-digest", "no-profile", "wrong-digest", "no-source", "no-python"])
def test_bundle_requires_the_explicit_complete_owner_inputs(build_input, change):
    value = build_input
    kwargs = dict(value.kwargs)
    if change == "no-digest":
        kwargs["update_source_sha256"] = None
    elif change == "no-profile":
        kwargs["update_source"] = None
    elif change == "wrong-digest":
        kwargs["update_source_sha256"] = "0" * 64
    elif change == "no-source":
        kwargs["source_commit"] = None
    else:
        kwargs["python_archive"] = None
    with pytest.raises(ValueError):
        value.builder.build_bundle(*value.args, **kwargs)
    assert not value.output.exists()


def test_owner_profile_requires_every_reviewed_trusted_runtime_wheel(build_input):
    value = build_input
    (value.args[1] / next(path.name for path in value.args[1].iterdir()
                          if path.name.startswith("tuf-"))).unlink()
    lines = [line for line in value.args[2].read_text().splitlines() if not line.startswith("tuf==")]
    value.args[2].write_text("\n".join(lines) + "\n")
    with pytest.raises(ValueError, match="complete trusted-client runtime"):
        value.builder.build_bundle(*value.args, **value.kwargs)
    assert not value.output.exists()


def test_profile_input_replacement_cannot_change_retained_owner_authority(build_input, monkeypatch):
    value = build_input
    original = value.builder.owner_update_source_snapshot
    def retained(*args):
        result = original(*args)
        value.profile.write_bytes(owner_document(value.repository, installed_source_commit=value.source_commit,
                                                 current_build=9))
        return result
    monkeypatch.setattr(value.builder, "owner_update_source_snapshot", retained)
    value.builder.build_bundle(*value.args, **value.kwargs)
    assert value.profile.read_bytes() != value.raw_profile
    assert (value.output / "updates/owner-source.json").read_bytes() == value.raw_profile
    module("install_windows").verify(value.output)


def test_staged_profile_mutation_is_refused_before_manifest_publication(build_input, monkeypatch):
    value = build_input
    original = value.builder.admitted_staged_inventory
    def replaced(stage, *args, **kwargs):
        (stage / "updates/owner-source.json").write_bytes(b"altered after owner admission")
        return original(stage, *args, **kwargs)
    monkeypatch.setattr(value.builder, "admitted_staged_inventory", replaced)
    with pytest.raises(ValueError, match="staged owner update source changed"):
        value.builder.build_bundle(*value.args, **value.kwargs)
    assert not value.output.exists()
