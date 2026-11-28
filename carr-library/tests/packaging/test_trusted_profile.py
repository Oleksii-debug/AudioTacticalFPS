"""Real file/ZIP boundaries for the trusted-profile packaging adapter.

All wheels, runtime and launcher bytes in this module are explicit synthetic
fixtures; no installation, native runtime or publisher acceptance is claimed.
The separate configured-Apply gate exercises the actual reviewed Windows inputs.
"""
from hashlib import sha1, sha256
import importlib.util
import json
import os
from pathlib import Path
import shutil
from types import SimpleNamespace
from zipfile import ZipFile

import pytest


ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location(
    "current_trusted_profile", ROOT / "packaging/add_trusted_client.py")
profile = importlib.util.module_from_spec(spec)
spec.loader.exec_module(profile)


def blob(raw):
    return sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()


def write_json(path, value):
    path.write_bytes((json.dumps(value, sort_keys=True) + "\n").encode("utf-8"))


def fixture_wheel(folder, name):
    path = folder / (name.replace("-", "_") + "-1.0-py3-none-any.whl")
    dist = name.replace("-", "_") + "-1.0.dist-info"
    license_name = dist + "/licenses/LICENSE"
    notice = ("Synthetic fixture notice for " + name + "\n").encode("ascii")
    with ZipFile(path, "w") as archive:
        archive.writestr(dist + "/METADATA",
                         "Metadata-Version: 2.3\nName: " + name + "\nVersion: 1.0\n")
        archive.writestr(license_name, notice)
        if name == "universal-research-library":
            archive.writestr("carr_library/__main__.py", "# Synthetic fixture; never executed.\n")
    return path, [license_name, sha256(notice).hexdigest(), len(notice)]


@pytest.fixture
def prepared(tmp_path, monkeypatch):
    inputs = tmp_path / "reviewed-inputs"
    inputs.mkdir()
    for name in ("build_windows_bundle.py", "install_windows.py"):
        shutil.copyfile(ROOT / "packaging" / name, inputs / name)
    bundle = tmp_path / "bundle"
    bundle.mkdir()
    wheels = bundle / "wheelhouse"
    wheels.mkdir()
    shared = ["shared" + str(i) for i in range(3)]
    core = ["base" + str(i) for i in range(15)] + shared
    trusted = shared + ["trusted" + str(i) for i in range(3)]
    paths, notices = {}, {}
    for name in sorted(set(core) | set(trusted) | {"universal-research-library"}):
        paths[name], notices[name] = fixture_wheel(wheels, name)
    def lock(names):
        return "".join(name + "==1.0 --hash=sha256:" +
                       sha256(paths[name].read_bytes()).hexdigest() + "\n"
                       for name in sorted(names))
    (inputs / "windows-cp311.lock").write_text(lock(core), encoding="utf-8")
    (inputs / "trusted-client.lock").write_text(lock(trusted), encoding="utf-8")
    review = {"schema": "carr.trusted-client-dependency-review.v1",
              "target": "Windows x86-64 CPython 3.11",
              "dependencies": [{"name": name, "version": "1.0", "filename": paths[name].name,
                  "sha256": sha256(paths[name].read_bytes()).hexdigest(),
                  "license_files": [notices[name]]} for name in trusted]}
    write_json(inputs / profile.DECLARATION, review)
    pins = {name: blob((inputs / name).read_bytes()) for name in profile.INPUT_BLOBS}
    monkeypatch.setattr(profile, "HERE", inputs)
    monkeypatch.setattr(profile, "INPUT_BLOBS", pins)
    (bundle / "install.lock").write_text(lock(paths), encoding="utf-8")
    for name in ("Install.cmd", "ResearchLibrary.cmd", "CheckInstallation.cmd", "README.txt",
                 "ResearchLibrary.exe", "native-launcher-build.json", "runtime/python.exe"):
        path = bundle / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"Synthetic ordinary file; never executed.\n")
    shutil.copyfile(ROOT / "packaging/install_windows.py", bundle / "install_windows.py")
    commit, tree = "a" * 40, "b" * 40
    evidence = {"source_commit": commit, "source_tree": tree,
                "wheel_sha256": sha256(paths["universal-research-library"].read_bytes()).hexdigest()}
    write_json(bundle / "application-source.json", evidence)
    refs = {name: "fixture:" + name for name in set(core) | set(trusted)}
    bom = {"bomFormat": "CycloneDX", "specVersion": "1.5",
           "components": [{"name": name, "version": "1.0", "bom-ref": reference}
                          for name, reference in sorted(refs.items())],
           "dependencies": [{"ref": reference, "dependsOn": []}
                            for reference in sorted(refs.values())]}
    write_json(bundle / "runtime-sbom.cdx.json", bom)
    manifest = {"schema": 1, "target": "Windows x64 / CPython 3.11",
                "source_commit": commit, "source_tree": tree,
                "bundled_python": True, "bundled_launcher": True,
                "bundled_model": False, "bundled_ocr": False, "files": {}}
    def reseal():
        manifest["files"] = {path.relative_to(bundle).as_posix(): sha256(path.read_bytes()).hexdigest()
                            for path in bundle.rglob("*") if path.is_file()
                            and path.name != "bundle-manifest.json"}
        write_json(bundle / "bundle-manifest.json", manifest)
    reseal()
    return SimpleNamespace(root=tmp_path, bundle=bundle, output=tmp_path / "new-bundle",
                           inputs=inputs, paths=paths, review=review, bom=bom,
                           manifest=manifest, evidence=evidence, reseal=reseal, pins=pins)


def test_reseal_preserves_every_source_byte_and_reaches_real_installer(prepared):
    before = {p.relative_to(prepared.bundle).as_posix(): p.read_bytes()
              for p in prepared.bundle.rglob("*") if p.is_file()}
    result = profile.attach_trusted_client(prepared.bundle, prepared.output)
    assert result["status"] == "PASS" and result["native_execution"] == "NOT_RUN"
    assert result["dependencies"] == 21 and result["trusted_dependencies"] == 6
    assert before == {p.relative_to(prepared.bundle).as_posix(): p.read_bytes()
                      for p in prepared.bundle.rglob("*") if p.is_file()}
    after = json.loads((prepared.output / "bundle-manifest.json").read_bytes())
    assert after["bundled_trusted_client"] is True
    assert set(after["files"]) == set(prepared.manifest["files"]) | {profile.DECLARATION}
    for name, expected in prepared.manifest["files"].items():
        assert after["files"][name] == expected
        assert (prepared.output / name).read_bytes() == before[name]
    assert (prepared.output / profile.DECLARATION).read_bytes() == (
        prepared.inputs / profile.DECLARATION).read_bytes()
    profile.profile_inputs()[2]["verify"](prepared.output)
    from carr_library import native_checks
    assert native_checks._manifest(prepared.output) == after


@pytest.mark.parametrize("kind", ["existing", "child", "ancestor"])
def test_existing_and_overlapping_destinations_preserve_the_input(prepared, kind):
    output = prepared.output
    if kind == "existing":
        output.mkdir()
        (output / "keep.txt").write_bytes(b"Keep me")
    elif kind == "child":
        output = prepared.bundle / "child"
    else:
        output = prepared.root
    before = (prepared.bundle / "bundle-manifest.json").read_bytes()
    with pytest.raises((ValueError, FileExistsError)):
        profile.attach_trusted_client(prepared.bundle, output)
    assert (prepared.bundle / "bundle-manifest.json").read_bytes() == before
    if kind == "existing":
        assert (output / "keep.txt").read_bytes() == b"Keep me"


@pytest.mark.parametrize("kind", ["marker", "unlisted-file", "listed-declaration"])
def test_a_preexisting_trusted_declaration_is_never_overwritten(prepared, kind):
    if kind == "marker":
        prepared.manifest["bundled_trusted_client"] = True
        prepared.reseal()
    else:
        (prepared.bundle / profile.DECLARATION).write_bytes(b"Existing declaration")
        if kind == "listed-declaration":
            prepared.reseal()
    with pytest.raises(ValueError, match="already contains"):
        profile.attach_trusted_client(prepared.bundle, prepared.output)
    assert not prepared.output.exists()


@pytest.mark.parametrize("name", ["windows-cp311.lock", "trusted-client.lock",
                                  "trusted-client-dependencies.json"])
def test_changed_review_inputs_cannot_announce_a_capability(prepared, name):
    with (prepared.inputs / name).open("ab") as stream:
        stream.write(b" ")
    with pytest.raises(ValueError, match="reviewed trusted profile input differs"):
        profile.attach_trusted_client(prepared.bundle, prepared.output)
    assert not prepared.output.exists()


@pytest.mark.parametrize("kind", ["missing", "extra", "unadmitted-hash"])
def test_wheel_union_cannot_omit_or_add_or_replace_a_dependency(prepared, kind):
    if kind == "missing":
        prepared.paths["trusted0"].unlink()
    elif kind == "extra":
        fixture_wheel(prepared.bundle / "wheelhouse", "unreviewed")
    else:
        with ZipFile(prepared.paths["base0"], "a") as archive:
            archive.writestr("unexpected_payload.txt", b"Changed bytes")
    prepared.reseal()
    with pytest.raises(ValueError, match="wheel|Wheel"):
        profile.attach_trusted_client(prepared.bundle, prepared.output)
    assert not prepared.output.exists()


@pytest.mark.parametrize("field", ["source_commit", "source_tree", "wheel_sha256"])
def test_application_source_authority_is_preserved_and_required(prepared, field):
    prepared.evidence[field] = "0" * len(prepared.evidence[field])
    write_json(prepared.bundle / "application-source.json", prepared.evidence)
    prepared.reseal()
    with pytest.raises(ValueError, match="application source receipt"):
        profile.attach_trusted_client(prepared.bundle, prepared.output)
    assert not prepared.output.exists()


@pytest.mark.parametrize("kind", ["missing", "duplicate", "unknown-edge",
                                  "missing-graph", "duplicate-reference"])
def test_sbom_requires_the_exact_complete_dependency_closure(prepared, kind):
    if kind == "missing":
        prepared.bom["components"].pop()
    elif kind == "duplicate":
        prepared.bom["components"][-1] = dict(prepared.bom["components"][0])
    elif kind == "unknown-edge":
        prepared.bom["dependencies"][0]["dependsOn"] = ["not-in-this-profile"]
    elif kind == "missing-graph":
        prepared.bom["dependencies"].pop()
    else:
        prepared.bom["components"][-1]["bom-ref"] = prepared.bom["components"][0]["bom-ref"]
    write_json(prepared.bundle / "runtime-sbom.cdx.json", prepared.bom)
    prepared.reseal()
    with pytest.raises(ValueError, match="SBOM"):
        profile.attach_trusted_client(prepared.bundle, prepared.output)
    assert not prepared.output.exists()


def test_reviewed_notice_hash_is_verified_inside_the_actual_zip(prepared):
    prepared.review["dependencies"][0]["license_files"][0][1] = "0" * 64
    path = prepared.inputs / profile.DECLARATION
    write_json(path, prepared.review)
    prepared.pins[profile.DECLARATION] = blob(path.read_bytes())
    with pytest.raises(ValueError, match="notice changed"):
        profile.attach_trusted_client(prepared.bundle, prepared.output)
    assert not prepared.output.exists()


def test_copy_time_payload_change_publishes_no_completed_bundle(prepared, monkeypatch):
    original = profile.shutil.copy2
    changed = False
    def copy(source, target, *args, **kwargs):
        nonlocal changed
        result = original(source, target, *args, **kwargs)
        if not changed:
            changed = True
            Path(target).write_bytes(b"Changed after copy")
        return result
    monkeypatch.setattr(profile.shutil, "copy2", copy)
    with pytest.raises(ValueError, match="changed while being copied"):
        profile.attach_trusted_client(prepared.bundle, prepared.output)
    assert changed and not prepared.output.exists()


def test_source_manifest_change_during_copy_cannot_be_resealed(prepared, monkeypatch):
    original = profile.shutil.copy2
    changed = False
    def copy(source, target, *args, **kwargs):
        nonlocal changed
        result = original(source, target, *args, **kwargs)
        if not changed:
            changed = True
            with (prepared.bundle / "bundle-manifest.json").open("ab") as stream:
                stream.write(b" ")
        return result
    monkeypatch.setattr(profile.shutil, "copy2", copy)
    with pytest.raises(ValueError, match="source manifest changed"):
        profile.attach_trusted_client(prepared.bundle, prepared.output)
    assert changed and not prepared.output.exists()


def test_hardlinked_profile_input_is_not_admitted(prepared):
    os.link(prepared.inputs / "trusted-client.lock", prepared.root / "second-link")
    with pytest.raises(ValueError, match="ordinary unlinked"):
        profile.attach_trusted_client(prepared.bundle, prepared.output)
    assert not prepared.output.exists()


def test_actual_update_source_refuses_generic_and_accepts_the_checked_profile(prepared):
    from carr_library.security import update_runtime
    from carr_library.security._files import TrustError

    def installed_recipe(bundle, name):
        root = prepared.root / name
        root.mkdir()
        shutil.copytree(bundle, root / "app")
        maintenance = root / "maintenance"
        maintenance.mkdir()
        hashes = {}
        for helper in update_runtime._HELPERS | {"ResonanceSetup.exe"}:
            data = ("Synthetic maintenance fixture " + helper).encode("utf-8")
            (maintenance / helper).write_bytes(data)
            hashes[helper] = sha256(data).hexdigest()
        manifest_raw = (root / "app/bundle-manifest.json").read_bytes()
        manifest = json.loads(manifest_raw)
        bundle_hash = sha256(manifest_raw).hexdigest()
        owner = {"schema": 1, "product": "Resonance.StandardInstall.v1",
                 "bundle_sha256": bundle_hash, "files": manifest["files"],
                 "directories": [], "maintenance": hashes}
        write_json(root / "owned-files.json", owner)
        source = {"bundle_sha256": bundle_hash,
                  "setup_sha256": hashes["ResonanceSetup.exe"],
                  "owner_sha256": sha256((root / "owned-files.json").read_bytes()).hexdigest()}
        marker = "[installation]\nschema=1\nproduct=Resonance.StandardInstall.v1\nstate=complete\n"
        marker += "".join(key + "=" + value + "\n" for key, value in source.items())
        (root / "managed-install.ini").write_text(marker, encoding="utf-8")
        return SimpleNamespace(root=root, source=source, check=lambda: None)
    generic = installed_recipe(prepared.bundle, "generic-install")
    with pytest.raises(TrustError, match="verified offline trusted-client"):
        update_runtime._source(generic, cancelled=lambda: False)
    profile.attach_trusted_client(prepared.bundle, prepared.output)
    trusted = installed_recipe(prepared.output, "trusted-install")
    raw, files, helpers = update_runtime._source(trusted, cancelled=lambda: False)
    assert json.loads(raw)["bundled_trusted_client"] is True
    assert profile.DECLARATION in files and "ResonanceSetup.exe" in helpers
