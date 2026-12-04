"""Package first-party owner setup around a separately qualified application.

No Python, Git, third-party wheel, OCR, native-runtime or audio binary is copied.
The exact qualified application commit and the bootstrap commit remain distinct.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent
REPOSITORY = PROJECT.parent
FILES = ("setup_owner.py", "SetupResonance.cmd.in", "owner-bootstrap-tools.json", "OWNER_SETUP.txt")


def _module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    result = importlib.util.module_from_spec(spec)
    # The staged handoff has an exact inventory: loading its admission script
    # must not create an unlisted __pycache__ directory beside that script.
    exec(compile(path.read_bytes(), str(path), "exec"), result.__dict__)
    return result


setup = _module("owner_bootstrap_admission", HERE / "setup_owner.py")


def _git(repository, *arguments):
    environment = dict(os.environ, GIT_NO_LAZY_FETCH="1", GIT_TERMINAL_PROMPT="0", GIT_ALLOW_PROTOCOL="")
    return subprocess.check_output(["git", "--no-replace-objects", "-C", str(repository), *arguments],
                                   env=environment, timeout=30)


def _own_sources():
    commit = _git(REPOSITORY, "rev-parse", "HEAD").decode("ascii").strip()
    if not re.fullmatch("[0-9a-f]{40}", commit):
        raise ValueError("The bootstrap needs an exact committed source.")
    sources = {}
    for name in FILES:
        raw = setup._read(HERE / name, setup.MAX_WHEEL)
        expected = _git(REPOSITORY, "show", commit + ":carr-library/packaging/" + name)
        if raw != expected:
            raise ValueError("Uncommitted bootstrap source cannot enter owner setup: " + name)
        sources[name] = raw
    return commit, sources


def build(application_repository, source_commit, wheel, evidence, python_archive, output):
    application_repository = setup._absolute(application_repository)
    wheel, evidence, python_archive, output = map(setup._absolute, (wheel, evidence, python_archive, output))
    for directory in (application_repository, wheel.parent, evidence, python_archive.parent, output.parent):
        setup._parents(directory)
    if os.path.lexists(output) or any(output.is_relative_to(p) or p.is_relative_to(output)
                                     for p in (application_repository, wheel, evidence, python_archive)):
        raise ValueError("Owner setup needs a new outside output folder.")
    if not re.fullmatch("[0-9a-f]{40}", source_commit):
        raise ValueError("The application source must be a full lowercase commit SHA.")
    actual = _git(application_repository, "rev-parse", "HEAD").decode("ascii").strip()
    if actual != source_commit:
        raise ValueError("The application checkout differs from its qualification receipt.")
    bootstrap_commit, captured = _own_sources()
    project = application_repository / "carr-library"
    verified_scripts = ["packaging/" + name for name in
                        ("res10_core_delivery.py", "res10_private_package.py", "install_windows.py",
                         "create_delivery.py", "source_wheel.py")]
    verified_scripts.extend(("scripts/prepare_piper_studio_runtime.py", "packaging/model_bundle.py",
                             "packaging/MODEL_LICENSE.txt", "src/carr_library/semantic.py"))
    for name in verified_scripts:
        current = setup._read(project / name, setup.MAX_WHEEL)
        if current != _git(application_repository, "show", source_commit + ":carr-library/" + name):
            raise ValueError("The current application verifier is not the committed source.")
    if any(n == "carr_library" or n.startswith("carr_library.") for n in sys.modules):
        raise ValueError("Generate owner setup in a fresh source-verification process.")
    previous = list(sys.path)
    sys.path.insert(0, str(project / "src"))
    try:
        core = _module("owner_application_binding", project / "packaging/res10_core_delivery.py")
        verifier = core._module("install_windows")
        proofs = {name: setup._read(evidence / name, setup.MAX_MANIFEST) for name in core.PROOFS}
        manifest, expected = core._relationship(verifier, *(proofs[name] for name in core.PROOFS[:4]), source_commit)
        binding = setup._json(proofs[core.PROOFS[4]])
        if (type(binding.get("schema")) is not int or type(binding.get("core_payload_files")) is not int
                or type(binding.get("native_additions")) is not int
                or type(binding.get("transferred_native_runtime")) is not bool or binding != expected):
            raise ValueError("The complete core-to-local installation binding is required.")
        application = _module("owner_wheel_source", project / "packaging/source_wheel.py")
        source_proof = application.verify_application_wheel(wheel, application_repository, source_commit)
        selected = [name for name in manifest["files"] if name.startswith("wheelhouse/universal_research_library-")
                    and name.endswith("-py3-none-any.whl")]
        if (selected != ["wheelhouse/" + wheel.name]
                or manifest["files"][selected[0]] != source_proof["wheel_sha256"]
                or manifest.get("source_tree") != source_proof["source_tree"]):
            raise ValueError("The wheel is not the exact application qualified in Windows.")
        raw_wheel = setup._read(wheel, setup.MAX_WHEEL, source_proof["wheel_sha256"])
        python = setup._json(setup._read(project / "packaging/windows-python.json", setup.MAX_MANIFEST))["download"]
        python_size = setup._ordinary(python_archive).st_size
        setup._read(python_archive, 512 * 1024 * 1024, python["sha256"])
        captured.update(proofs)
        captured[wheel.name] = raw_wheel
        tools = setup._json(captured["owner-bootstrap-tools.json"])
        native = setup._json(setup._read(project / "packaging/setup-dependencies.json", setup.MAX_MANIFEST))
        if tools["zstandard"]["sha256"] != native["wheel"]["sha256"]:
            raise ValueError("Owner bootstrap and native setup select different temporary decompression.")
        semantic = setup._read(project / "packaging/windows-semantic-cp311.lock", setup.MAX_MANIFEST).decode("utf-8")
        block = re.search(r"(?m)^packaging==[^\n]+(?:\n[ \t]+[^\n]+)*", semantic)
        if block is None or " ".join(block.group().replace("\\", "").split()) != tools["packaging"]["requirement"]:
            raise ValueError("Owner bootstrap does not select the application's exact packaging pin.")
        recipe = dict(schema=1, kind="qualified-core-owner-bootstrap", repository=setup.REPOSITORY,
                      source_commit=source_commit, source_tree=source_proof["source_tree"],
                      bootstrap_source_commit=bootstrap_commit, application_wheel=wheel.name,
                      core_manifest_sha256=expected["core_manifest_sha256"],
                      local_manifest_sha256=expected["local_manifest_sha256"],
                      tools_sha256=setup._sha(captured["owner-bootstrap-tools.json"]),
                      python=dict(url=python["url"], sha256=python["sha256"], bytes=python_size),
                      files={name: dict(bytes=len(raw), sha256=setup._sha(raw)) for name, raw in captured.items()},
                      scope="Repeat the qualified application installation locally through existing builders.",
                      third_party_payloads="OWNER_LOCAL_DOWNLOAD_ONLY",
                      signed_release="NOT_CLAIMED")
        raw_recipe = (json.dumps(recipe, indent=2, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8")
        template = captured["SetupResonance.cmd.in"]
        if template.count(b"__RECIPE_SHA256__") != 1:
            raise ValueError("Owner launcher must bind exactly one recipe hash.")
        launcher = template.replace(b"__RECIPE_SHA256__", setup._sha(raw_recipe).encode("ascii"))
        from carr_library.file_publication import publish_directory_no_replace
        with tempfile.TemporaryDirectory(prefix="owner-bootstrap-", dir=output.parent) as temporary:
            stage = Path(temporary) / "owner-setup"
            stage.mkdir()
            for name, raw in {**captured, "owner-bootstrap.json": raw_recipe, "SetupResonance.cmd": launcher}.items():
                setup._name(name)
                with (stage / name).open("xb") as stream:
                    stream.write(raw)
            # Entry admission also verifies the exact generated launcher/recipe relation.
            script = _module("staged_owner_setup", stage / "setup_owner.py")
            script._admit(stage)
            if _own_sources()[0] != bootstrap_commit or _git(application_repository, "rev-parse", "HEAD").decode().strip() != source_commit:
                raise ValueError("A source checkout changed during owner package construction.")
            publish_directory_no_replace(stage, output)
        return dict(schema=1, status="PREPARED_FOR_BOOTSTRAP_QUALIFICATION",
                    source_commit=source_commit, bootstrap_source_commit=bootstrap_commit,
                    recipe_sha256=setup._sha(raw_recipe), output=str(output),
                    first_party_wheel_sha256=source_proof["wheel_sha256"],
                    native_runtime_transfer=False, actual_windows_bootstrap="NOT_RUN")
    finally:
        for name in tuple(sys.modules):
            if name == "carr_library" or name.startswith("carr_library."):
                del sys.modules[name]
        sys.path[:] = previous


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--application-repository", required=True, type=Path)
    parser.add_argument("--source-commit", required=True)
    parser.add_argument("--wheel", required=True, type=Path)
    parser.add_argument("--evidence", required=True, type=Path)
    parser.add_argument("--python-archive", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    result = build(args.application_repository, args.source_commit, args.wheel,
                   args.evidence, args.python_archive, args.output)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
