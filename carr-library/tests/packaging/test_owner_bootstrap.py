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
    recipe = dict(schema=2, kind="qualified-owner-local-bootstrap", repository=setup.REPOSITORY,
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


@pytest.mark.parametrize("language,options", [("uk", []), ("en", ["--ui-language", "en"])])
@pytest.mark.parametrize("failure", ["interrupted", "failed"])
def test_setup_failure_uses_selected_language_and_retains_details(tmp_path, monkeypatch, capsys, language, options, failure):
    detail = "Cannot prepare selected file: C:\\Резонанс Ω\\model.bin"
    calls = []

    def prepare(package, work, output, **settings):
        calls.append((package, work, output, settings))
        if failure == "interrupted":
            raise KeyboardInterrupt
        raise OSError(detail)

    monkeypatch.setattr(setup, "prepare", prepare)
    arguments = ["--package", str(tmp_path / "package"), "--work", str(tmp_path / "work"),
                 "--output", str(tmp_path / "application"), "--download", *options]
    assert setup.main(arguments) == (130 if failure == "interrupted" else 1)
    assert calls == [(tmp_path / "package", tmp_path / "work", tmp_path / "application",
                      dict(language=language, with_audio=True))]
    captured = capsys.readouterr()
    assert captured.out == ""
    if failure == "interrupted":
        expected = ("Встановлення перервано. Вихідні файли та підготовлену папку програми збережено."
                    if language == "uk" else
                    "Installation interrupted. Existing inputs and any prepared application folder were retained.")
    else:
        expected = ("Встановлення не завершено: " if language == "uk" else
                    "Installation did not complete: ") + detail
    assert captured.err == expected + "\n"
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


@pytest.mark.parametrize("case", ["missing", "extra", "boolean-schema", "historical-schema", "foreign-kind", "foreign-repo",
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
    elif case == "historical-schema":
        data["schema"] = 1
    elif case == "foreign-kind":
        data["kind"] = "qualified-owner-bootstrap"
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
    entry = ZipInfo(member)
    # ZipInfo normalizes backslashes on Windows; preserve the intended wire name.
    entry.filename = member
    with ZipFile(archive, "w") as stream:
        stream.writestr(entry, b"inert")
    with ZipFile(archive) as stream:
        assert [item.orig_filename for item in stream.infolist()] == [member]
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


def test_fresh_output_uses_the_same_canonical_spelling_as_the_current_helper(tmp_path, monkeypatch):
    package, work = tmp_path / "package", tmp_path / "work"
    package.mkdir()
    work.mkdir()
    output = tmp_path / "Resonance long output Ω"
    canonical = tmp_path / "Resonance canonical output Ω"
    resolve = Path.resolve
    observed = []

    def normalized_spelling(path, strict=False):
        # Model Windows' 8.3/drive-case spelling normalization without
        # requiring native execution or changing an actual user directory.
        if path == output:
            observed.append(strict)
            return canonical
        return resolve(path, strict=strict)

    monkeypatch.setattr(Path, "resolve", normalized_spelling)
    monkeypatch.setattr(setup.shutil, "disk_usage", lambda _path: SimpleNamespace(free=8 * 1024 ** 3))
    assert setup._fresh_output(package, work, output) == canonical
    assert observed == [False]
    assert not output.exists() and not canonical.exists()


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


@pytest.fixture
def voice_fixture(tmp_path, monkeypatch):
    # Reuse the project's inert manifest fixtures and its real atomic store.
    # These bytes never run and are not an inference/installation receipt.
    path = ROOT / "tests/audio/test_engine_profiles.py"
    spec = importlib.util.spec_from_file_location("owner_voice_fixtures", path)
    existing = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(existing)
    from carr_library.audio import engines
    monkeypatch.setattr(engines.subprocess, "Popen", lambda *a, **k: pytest.fail("Registration must not execute a voice."))
    return existing


def test_new_owner_voice_preserves_other_profile_and_existing_library(tmp_path, voice_fixture):
    registry = voice_fixture.store(tmp_path)
    data = registry.library_root / "library.sqlite"
    data.write_bytes(b"Existing user library sentinel; must never be opened by setup.")
    prior = registry.register(voice_fixture.installation(tmp_path, "older"), name="Ukrainian Piper", enabled=False)
    manifest = voice_fixture.installation(tmp_path, "prepared")
    result = setup._register_prepared_voice(registry.library_root, manifest)
    after = {p.id: p for p in registry.snapshot().profiles}
    assert result["status"] == "REGISTERED" and result["prior_profiles"] == 1
    assert after[prior.id] == prior and len(after) == 2
    assert after[result["profile_id"]].name != prior.name
    assert data.read_bytes() == b"Existing user library sentinel; must never be opened by setup."


@pytest.mark.parametrize("enabled", [False, True])
def test_same_owner_voice_preserves_previous_path_name_and_enabled_choice(tmp_path, voice_fixture, enabled):
    registry = voice_fixture.store(tmp_path)
    original = voice_fixture.installation(tmp_path, "original")
    profile = registry.register(original, name="My own voice name", enabled=enabled)
    raw = registry.path.read_bytes()
    prepared = tmp_path / "prepared"
    shutil.copytree(original.parent, prepared)
    result = setup._register_prepared_voice(registry.library_root, prepared / "manifest.json")
    assert result["status"] == ("PRESERVED_EXISTING" if enabled else "PRESERVED_DISABLED")
    assert result["profile_id"] == profile.id and result["manifest_path"] == str(original)
    assert registry.path.read_bytes() == raw and registry.snapshot().profiles == (profile,)


def test_invalid_existing_owner_voice_is_reported_without_replacing_user_choice(tmp_path, voice_fixture):
    registry = voice_fixture.store(tmp_path)
    original = voice_fixture.installation(tmp_path, "original")
    profile = registry.register(original, name="Previous profile")
    raw = registry.path.read_bytes()
    prepared = tmp_path / "prepared"
    shutil.copytree(original.parent, prepared)
    (original.parent / "voice.onnx").write_bytes(b"User-changed old asset")
    result = setup._register_prepared_voice(registry.library_root, prepared / "manifest.json")
    assert result["status"] == "EXISTING_PROFILE_NEEDS_REVIEW"
    assert registry.path.read_bytes() == raw and registry.snapshot().profiles == (profile,)
    assert (original.parent / "voice.onnx").read_bytes() == b"User-changed old asset"


@pytest.mark.parametrize("complete", [False, True])
def test_owner_voice_uses_the_same_saved_or_default_library_as_desktop(tmp_path, voice_fixture, monkeypatch, complete):
    import platformdirs
    from carr_library import preferences
    from carr_library.runtime_settings import EngineProfileStore
    selected, default, work = tmp_path / "selected", tmp_path / "default", tmp_path / "work"
    selected.mkdir()
    work.mkdir()
    if complete:
        (selected / "library.sqlite").write_bytes(b"Existing selected library")
    monkeypatch.setattr(preferences, "selected_directory", lambda: selected)
    monkeypatch.setattr(platformdirs, "user_data_path", lambda *a, **k: default)
    manifest = voice_fixture.installation(tmp_path, "prepared")
    result = setup._voice_for_owner(manifest, work)
    expected = selected if complete else default
    assert result["library"] == str(expected)
    assert EngineProfileStore(expected).snapshot().profile(result["profile_id"]).enabled
    if complete:
        assert (selected / "library.sqlite").read_bytes() == b"Existing selected library"
        assert not default.exists()
    else:
        assert not list(selected.iterdir())


def test_owner_voice_cannot_register_into_temporary_setup_data(tmp_path, voice_fixture, monkeypatch):
    from carr_library import preferences
    work = tmp_path / "work"
    selected = work / "library"
    selected.mkdir(parents=True)
    (selected / "library.sqlite").write_bytes(b"Keep temporary sentinel")
    monkeypatch.setattr(preferences, "selected_directory", lambda: selected)
    manifest = voice_fixture.installation(tmp_path, "prepared")
    with pytest.raises(ValueError, match="separate"):
        setup._voice_for_owner(manifest, work)
    assert sorted(p.name for p in selected.iterdir()) == ["library.sqlite"]


@pytest.fixture
def inert_crt_bundle(tmp_path, monkeypatch):
    # Exercise complete model inventories and copy admission with inert bytes.
    # Native Windows activation itself belongs to the actual installed CI job.
    from carr_library import native_runtime as native
    bundle = tmp_path / "sealed-app"
    bundle.mkdir()
    files = {"native-runtime/" + name: ("inert " + name).encode() for name in native.FILES}
    files.update({"runtime/" + name: ("inert " + name).encode() for name in native.HOST_DLLS})
    files["runtime/LICENSE.txt"] = b"inert captured Python notice"
    lock = encoded(dict(host_python=dict(archive_sha256="f" * 64)))
    files["native-runtime/provenance/source-lock.json"] = lock
    files["native-runtime/native-manifest.json"] = encoded(dict(files={
        name: setup._sha(files["native-runtime/" + name]) for name in native.FILES}))
    files["bundle-manifest.json"] = encoded(dict(bundled_native_runtime=True,
        files={name: setup._sha(raw) for name, raw in files.items()}))
    for name, raw in files.items():
        path = bundle / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
    monkeypatch.setattr(native, "SOURCE_LOCK_SHA256", setup._sha(lock))
    monkeypatch.setattr(native, "DLLS", {"msvcp140.dll": (
        len(files["native-runtime/bin/msvcp140.dll"]), setup._sha(files["native-runtime/bin/msvcp140.dll"]))})
    monkeypatch.setattr(native, "HOST_DLLS", {
        name: setup._sha(files["runtime/" + name]) for name in native.HOST_DLLS})
    admissions = []
    def admit(path):
        assert path == bundle
        admissions.append(path)
    monkeypatch.setattr(native, "activate_bundled_runtime", admit)
    return bundle, files, admissions


def test_piper_crt_is_complete_deterministic_and_preserves_originals(tmp_path, voice_fixture, inert_crt_bundle):
    from carr_library.audio.model_manifest import LocalModelManifest
    bundle, before_bundle, admissions = inert_crt_bundle
    original = voice_fixture.installation(tmp_path, "voice")
    before_voice = {p.name: p.read_bytes() for p in original.parent.iterdir()}
    second = tmp_path / "second-voice"
    shutil.copytree(original.parent, second)
    first = setup._prepare_voice_crt(bundle, original)
    repeated = setup._prepare_voice_crt(bundle, second / "manifest.json")
    assert first["manifest_sha256"] == repeated["manifest_sha256"]
    assert first["original_manifest_sha256"] == setup._sha(before_voice["manifest.json"])
    assert first["adjacent_dlls"] == ["msvcp140.dll", "vcruntime140.dll", "vcruntime140_1.dll"]
    assert admissions == [bundle, bundle] and first["native_execution"] == "NOT_RUN"
    reviewed = LocalModelManifest.load(first["manifest"], expected_sha256=first["manifest_sha256"])
    reviewed.verify(require_complete=True, require_unlinked=True)
    assert {name: (original.parent / name).read_bytes() for name in before_voice} == before_voice
    assert {p.relative_to(bundle).as_posix(): p.read_bytes() for p in bundle.rglob("*") if p.is_file()} == before_bundle
    assert not (original.parent / "msvcp140_1.dll").exists()
    assert (original.parent / "owner-runtime/python/LICENSE.txt").read_bytes() == before_bundle["runtime/LICENSE.txt"]
    for name in ("LICENSE.TXT", "LICENSE.RTF", "LICENSE.DOCX"):
        assert (original.parent / "owner-runtime/native/licenses" / name).read_bytes() == before_bundle["native-runtime/licenses/" + name]
    registry = voice_fixture.store(tmp_path)
    prior = registry.register(first["manifest"], name="Kept disabled choice", enabled=False)
    result = setup._register_prepared_voice(registry.library_root, repeated["manifest"])
    assert result["status"] == "PRESERVED_DISABLED" and registry.snapshot().profiles == (prior,)


@pytest.mark.parametrize("change", ["model", "dll", "notice", "extra"])
def test_piper_crt_rejects_changed_inputs_before_publishing_local_manifest(tmp_path, voice_fixture, inert_crt_bundle, change):
    bundle, _files, _admissions = inert_crt_bundle
    manifest = voice_fixture.installation(tmp_path)
    original = manifest.read_bytes()
    selected = {"model": manifest.parent / "voice.onnx",
                "dll": bundle / "runtime/vcruntime140.dll",
                "notice": bundle / "native-runtime/licenses/LICENSE.TXT",
                "extra": manifest.parent / "unexpected.txt"}[change]
    selected.write_bytes(b"changed inert input")
    with pytest.raises(ValueError):
        setup._prepare_voice_crt(bundle, manifest)
    assert manifest.read_bytes() == original
    assert not (manifest.parent / "owner-manifest.json").exists()
    assert not (manifest.parent / "owner-runtime").exists()


def test_local_semantic_launcher_preserves_quoted_percent_and_unicode_paths(tmp_path):
    bundle = tmp_path / "Resonance 100% ! Ω"
    models = tmp_path / "Resonance 100% ! Ω-minilm"
    raw = setup._model_launcher(bundle, models)
    text = raw.decode("utf-8")
    assert raw.count(b"\n") == raw.count(b"\r\n") == 4
    assert '"%~dp0Resonance 100%% ! Ω\\ResearchLibrary.cmd" --model-dir ' in text
    assert '--model-manifest "%~dp0Resonance 100%% ! Ω-minilm\\model-manifest.json" %*\r\n' in text
    assert "DisableDelayedExpansion" in text and "call " not in text.lower()


def test_current_nested_installation_launcher_keeps_its_adjacent_model(tmp_path):
    output = tmp_path / "Резонанс 100% ! Ω"
    models = output.with_name(output.name + "-minilm")
    text = setup._model_launcher(output, models, bundle_subdirectory="bundle").decode("utf-8")
    assert '"%~dp0Резонанс 100%% ! Ω\\bundle\\ResearchLibrary.cmd" --model-dir ' in text
    assert '--model-dir "%~dp0Резонанс 100%% ! Ω-minilm\\minilm"' in text
    assert '--model-manifest "%~dp0Резонанс 100%% ! Ω-minilm\\model-manifest.json" %*\r\n' in text
    assert "DisableDelayedExpansion" in text and "call " not in text.lower()
    with pytest.raises(ValueError, match="installation bundle layout"):
        setup._model_launcher(output, models, bundle_subdirectory="../foreign")


@pytest.fixture
def local_helper_installation(package, tmp_path):
    # Inert receipt/marker inputs exercise the actual handoff reader; this is
    # neither execution of the installer nor a Windows qualification receipt.
    root, recipe, _copied = package
    core, output = tmp_path / "local base", tmp_path / "Резонанс Ω"
    core.mkdir()
    bundle = output / "bundle"
    (bundle / ".venv/Scripts").mkdir(parents=True)
    (bundle / ".venv/.installation-complete").write_bytes(b"")
    (bundle / "bundle-manifest.json").write_bytes((root / setup.PROOFS[1]).read_bytes())
    report = dict(schema=1, status="PASS", installation="PASS", audio="NOT_REQUESTED",
                  process_cleanup="CONFIRMED", source_commit=recipe["source_commit"],
                  source_tree=recipe["source_tree"],
                  wheel_sha256=recipe["files"][recipe["application_wheel"]]["sha256"],
                  source_manifest_sha256=recipe["core_manifest_sha256"],
                  installed_manifest_sha256=recipe["local_manifest_sha256"],
                  source_bundle=str(core), bundle=str(bundle),
                  installed_python=str(bundle / ".venv/Scripts/python.exe"))
    (output / "local-install-receipt.json").write_bytes(encoded(report))
    return output, recipe, core, report


def test_current_owner_helper_handoff_reads_exact_completed_nested_bundle(local_helper_installation):
    output, recipe, core, _report = local_helper_installation
    before = {p: p.read_bytes() for p in output.rglob("*") if p.is_file()}
    assert setup._installed_owner_bundle(output, recipe, core) == output / "bundle"
    assert {p: p.read_bytes() for p in output.rglob("*") if p.is_file()} == before


@pytest.mark.parametrize("with_audio", [False, True])
def test_current_helper_installs_once_with_its_supported_audio_option(local_helper_installation, tmp_path, with_audio):
    output, recipe, core, report = local_helper_installation
    report["audio"] = "PASS" if with_audio else "NOT_REQUESTED"
    (output / "local-install-receipt.json").write_bytes(encoded(report))
    work = tmp_path / "setup work"
    work.mkdir()
    calls = []

    def start(arguments, **options):
        calls.append(arguments)
        return SimpleNamespace(returncode=0, poll=lambda: 0)

    owner = SimpleNamespace(start_owned_process=start, stop_owned_process=lambda child: None)
    assert setup._install_owner_bundle(owner, output, recipe, core, work, {}, with_audio=with_audio) == output / "bundle"
    assert len(calls) == 1
    command = calls[0]
    assert str(core / "tools/install-setup/setup_local_install.py") in command
    assert "--download" in command and command[command.index("--output") + 1] == str(output)
    assert ("--with-audio" in command) is with_audio
    assert "--activate" not in command and not any("setup_local_audio.py" in argument for argument in command)
    with pytest.raises(ValueError, match="exact installation"):
        setup._installed_owner_bundle(output, recipe, core, with_audio=not with_audio)


@pytest.fixture
def failed_audio_installation(local_helper_installation, tmp_path):
    # Real complete-bundle verification over inert payloads. The installed
    # interpreter and its sealed venv launcher are byte-identical fixtures;
    # neither is executed, and no native acceptance is claimed here.
    output, recipe, core, report = local_helper_installation
    bundle = output / "bundle"
    redirector = b"Nonexecuted pinned Windows venv launcher fixture."
    payloads = {
        "install_windows.py": (ROOT / "packaging/install_windows.py").read_bytes(),
        "install.lock": b"inert==1\n",
        "Install.cmd": b"inert installer command",
        "ResearchLibrary.cmd": b"inert application command",
        "CheckInstallation.cmd": b"inert check command",
        "SetupLocalAudio.cmd": b"inert audio setup command",
        "README.txt": b"inert complete-bundle payload",
        "wheelhouse/inert-1-py3-none-any.whl": b"inert wheel bytes",
        "runtime/python.exe": b"inert base Python",
        "runtime/Lib/venv/scripts/nt/python.exe": redirector,
    }
    for name, raw in payloads.items():
        path = bundle / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
    (bundle / ".venv/Scripts/python.exe").write_bytes(redirector)
    manifest = dict(schema=1, source_commit=recipe["source_commit"], source_tree=recipe["source_tree"],
                    bundled_python=True, files={name: setup._sha(raw) for name, raw in payloads.items()})
    raw = encoded(manifest)
    (bundle / "bundle-manifest.json").write_bytes(raw)
    recipe["local_manifest_sha256"] = setup._sha(raw)
    report.update(status="FAIL", audio="FAIL", installed_manifest_sha256=setup._sha(raw),
                  error="RuntimeError: local-audio failed; inspect retained child log")
    (output / "local-install-receipt.json").write_bytes(encoded(report))
    work = tmp_path / "owner work"
    work.mkdir()
    return SimpleNamespace(output=output, recipe=recipe, core=core, report=report,
                           bundle=bundle, work=work, manifest=manifest)


def invoke_failed_audio(h, monkeypatch, *, change=lambda: None, cleanup_error=False, with_audio=True):
    events = []

    def start(arguments, **options):
        events.append("start")
        options["stdout"].write(b"Retained optional FFmpeg preparation failure.")
        change()
        return SimpleNamespace(returncode=1, poll=lambda: 1)

    def stop(child):
        events.append("stop")
        if cleanup_error:
            raise RuntimeError("The owned child cleanup remains unconfirmed.")

    owner = SimpleNamespace(start_owned_process=start, stop_owned_process=stop)

    def prepare(*args, **kwargs):
        setup._install_owner_bundle(owner, h.output, h.recipe, h.core, h.work, {}, with_audio=with_audio)
        pytest.fail("A failed installation must not reach models, owner completion or shortcut publication.")

    monkeypatch.setattr(setup, "prepare", prepare)
    assert setup.main(["--download", "--work", str(h.work), "--output", str(h.output)]) == 1
    assert events == ["start", "stop"]
    assert not (h.work / "result.json").exists()
    assert not h.output.with_name(h.output.name + "-setup.json").exists()
    assert not h.output.with_name(h.output.name + "-start.cmd").exists()
    assert not h.output.with_name(h.output.name + "-minilm").exists()


def test_optional_audio_failure_exposes_only_reverified_core_and_retained_log(failed_audio_installation, monkeypatch, capsys):
    h = failed_audio_installation
    before = {p: p.read_bytes() for p in h.output.rglob("*") if p.is_file()}
    invoke_failed_audio(h, monkeypatch)
    text = capsys.readouterr().err
    assert "Основну програму Resonance встановлено / Core Resonance application is installed." in text
    assert "Запуск / Open: " + str(h.bundle / "ResearchLibrary.cmd") in text
    assert "Окрема підготовка аудіо / Separate audio preparation: " + str(h.bundle / "SetupLocalAudio.cmd") in text
    assert "manually select the displayed ffmpeg.exe" in text
    assert "SetupResonance.cmd again into a new installation folder" in text
    assert str(h.output / "local-install-receipt.json") in text
    assert str(h.work / "local-install.txt") in text and "Full setup is incomplete." in text
    assert {p: p.read_bytes() for p in h.output.rglob("*") if p.is_file()} == before
    assert json.loads((h.output / "local-install-receipt.json").read_bytes())["status"] == "FAIL"


@pytest.mark.parametrize("change", ["payload", "launcher", "audio-command", "verifier", "interpreter",
                                   "marker", "manifest", "receipt", "receipt-cleanup", "missing-redirector"])
def test_audio_failure_never_advertises_changed_or_unconfirmed_installation(failed_audio_installation, monkeypatch, capsys, change):
    h = failed_audio_installation

    def alter():
        selected = {"payload": "README.txt", "launcher": "ResearchLibrary.cmd",
                    "audio-command": "SetupLocalAudio.cmd", "verifier": "install_windows.py",
                    "interpreter": ".venv/Scripts/python.exe", "marker": ".venv/.installation-complete",
                    "manifest": "bundle-manifest.json"}
        if change in selected:
            (h.bundle / selected[change]).write_bytes(b"changed during failed audio setup")
        elif change.startswith("receipt"):
            h.report["process_cleanup" if change == "receipt-cleanup" else "installation"] = "UNCONFIRMED"
            (h.output / "local-install-receipt.json").write_bytes(encoded(h.report))
        else:
            (h.bundle / "runtime/Lib/venv/scripts/nt/python.exe").unlink()

    invoke_failed_audio(h, monkeypatch, change=alter)
    text = capsys.readouterr().err
    assert "Встановлення не завершено" in text
    assert "Core Resonance application is installed" not in text
    assert "Запуск / Open:" not in text and "Separate audio preparation:" not in text


@pytest.mark.parametrize("reason", ["cleanup", "audio-not-requested"])
def test_owned_failure_without_audio_recovery_authority_keeps_generic_failure(failed_audio_installation, monkeypatch, capsys, reason):
    h = failed_audio_installation
    invoke_failed_audio(h, monkeypatch, cleanup_error=reason == "cleanup", with_audio=reason != "audio-not-requested")
    text = capsys.readouterr().err
    assert "Встановлення не завершено" in text
    assert "Core Resonance application is installed" not in text
    assert "Запуск / Open:" not in text and "Separate audio preparation:" not in text


def invoke_optional_model(h, monkeypatch, *, step="local-semantic-model", with_audio=True,
                          change=lambda: None, cleanup_error=False):
    # The shipped helper has completed before the separate voice/model step.
    h.report.update(status="PASS", audio="PASS" if with_audio else "NOT_REQUESTED")
    h.report.pop("error", None)
    (h.output / "local-install-receipt.json").write_bytes(encoded(h.report))
    events = []

    def start(arguments, **options):
        events.append("start")
        options["stdout"].write(b"The selected optional model download failed.")
        change()
        return SimpleNamespace(returncode=1, poll=lambda: 1)

    def stop(child):
        events.append("stop")
        if cleanup_error:
            raise RuntimeError("The optional model process family remains unconfirmed.")

    owner = SimpleNamespace(start_owned_process=start, stop_owned_process=stop)

    def prepare(*args, **kwargs):
        setup._run_optional_model(owner, ["never-executed-model-fixture"], h.work, {}, step,
                                  output=h.output, recipe=h.recipe, core=h.core, with_audio=with_audio)
        pytest.fail("A failed model must not publish the completed launcher or receipt.")

    monkeypatch.setattr(setup, "prepare", prepare)
    assert setup.main(["--download", "--work", str(h.work), "--output", str(h.output)]) == 1
    assert events == ["start", "stop"]
    assert not (h.work / "result.json").exists()
    assert not h.output.with_name(h.output.name + "-setup.json").exists()
    assert not h.output.with_name(h.output.name + "-start.cmd").exists()


@pytest.mark.parametrize("step,component,with_audio", [
    ("local-ukrainian-voice", "Piper", True), ("voice-registration", "Piper", True),
    ("local-semantic-model", "MiniLM", True), ("local-semantic-model", "MiniLM", False),
    ("offline-semantic-inference", "MiniLM", True), ("offline-semantic-inference", "MiniLM", False),
])
def test_late_model_failure_keeps_verified_core_accessible_without_claiming_completion(
        failed_audio_installation, monkeypatch, capsys, step, component, with_audio):
    h = failed_audio_installation
    before = {p: p.read_bytes() for p in h.bundle.rglob("*") if p.is_file()}
    invoke_optional_model(h, monkeypatch, step=step, with_audio=with_audio)
    text = capsys.readouterr().err
    assert "Core Resonance application is installed." in text
    assert "Open core application: " + str(h.bundle / "ResearchLibrary.cmd") in text
    assert "Component setup failed: " + component in text
    assert str(h.work / (step + ".txt")) in text
    assert str(h.output / "local-install-receipt.json") in text
    assert "Full setup is incomplete." in text
    assert "This launcher does not connect MiniLM" in text
    assert "SetupResonance.cmd again into a new installation folder" in text
    assert {p: p.read_bytes() for p in h.bundle.rglob("*") if p.is_file()} == before
    # Keep the existing successful *core* helper receipt, without manufacturing
    # a successful overall owner receipt for the failed optional component.
    assert json.loads((h.output / "local-install-receipt.json").read_bytes())["status"] == "PASS"


@pytest.mark.parametrize("change", ["payload", "launcher", "verifier", "interpreter", "marker",
                                   "manifest", "receipt", "receipt-cleanup", "missing-redirector"])
def test_model_failure_never_advertises_changed_or_unconfirmed_core(
        failed_audio_installation, monkeypatch, capsys, change):
    h = failed_audio_installation

    def alter():
        selected = {"payload": "README.txt", "launcher": "ResearchLibrary.cmd",
                    "verifier": "install_windows.py", "interpreter": ".venv/Scripts/python.exe",
                    "marker": ".venv/.installation-complete", "manifest": "bundle-manifest.json"}
        if change in selected:
            (h.bundle / selected[change]).write_bytes(b"changed during failed optional model setup")
        elif change.startswith("receipt"):
            h.report["process_cleanup" if change == "receipt-cleanup" else "installation"] = "UNCONFIRMED"
            (h.output / "local-install-receipt.json").write_bytes(encoded(h.report))
        else:
            (h.bundle / "runtime/Lib/venv/scripts/nt/python.exe").unlink()

    invoke_optional_model(h, monkeypatch, change=alter)
    text = capsys.readouterr().err
    assert text.startswith("Встановлення не завершено: local-semantic-model failed: The selected optional model download failed.")
    assert "Core Resonance application is installed" not in text
    assert "Open core application:" not in text


def test_model_failure_with_unconfirmed_process_cleanup_has_no_launch_guidance(
        failed_audio_installation, monkeypatch, capsys):
    invoke_optional_model(failed_audio_installation, monkeypatch, cleanup_error=True)
    text = capsys.readouterr().err
    assert text.startswith("Встановлення не завершено: The optional model process family remains unconfirmed.")
    assert "Core Resonance application is installed" not in text
    assert "Open core application:" not in text


def test_model_recovery_refuses_a_changed_retained_failure_log(
        failed_audio_installation, monkeypatch, capsys):
    h = failed_audio_installation
    original = setup._verified_core_recovery

    def verify(*args, **kwargs):
        launcher = original(*args, **kwargs)
        (h.work / "local-semantic-model.txt").write_bytes(b"Changed retained failure log.")
        return launcher

    monkeypatch.setattr(setup, "_verified_core_recovery", verify)
    invoke_optional_model(h, monkeypatch)
    text = capsys.readouterr().err
    assert text.startswith("Встановлення не завершено: local-semantic-model failed: The selected optional model download failed.")
    assert "Open core application:" not in text


def test_optional_model_success_preserves_child_result_and_does_not_run_recovery(
        failed_audio_installation, monkeypatch):
    h = failed_audio_installation
    events = []

    def start(arguments, **options):
        events.append("start")
        options["stdout"].write(b'{"status":"PREPARED"}\n')
        return SimpleNamespace(returncode=0, poll=lambda: 0)

    owner = SimpleNamespace(start_owned_process=start, stop_owned_process=lambda child: events.append("stop"))
    monkeypatch.setattr(setup, "_verified_core_recovery", lambda *a, **k: pytest.fail("Successful model needs no recovery."))
    raw = setup._run_optional_model(owner, ["inert-success"], h.work, {}, "local-semantic-model",
                                    output=h.output, recipe=h.recipe, core=h.core, with_audio=True)
    assert raw == b'{"status":"PREPARED"}\n' and events == ["start", "stop"]


def test_core_installation_failures_cannot_enter_optional_model_recovery(failed_audio_installation):
    h = failed_audio_installation
    owner = SimpleNamespace(start_owned_process=lambda *a, **k: pytest.fail("No core step dispatch from model helper."))
    with pytest.raises(ValueError, match="Only the separate Piper and MiniLM"):
        setup._run_optional_model(owner, [], h.work, {}, "local-install", output=h.output,
                                  recipe=h.recipe, core=h.core, with_audio=True)


@pytest.mark.parametrize("field,value", [
    ("schema", True), ("status", "FAIL"), ("installation", "NOT_RUN"),
    ("audio", "PREPARED"), ("process_cleanup", "UNKNOWN"),
    ("source_commit", "c" * 40), ("source_tree", "c" * 40),
    ("wheel_sha256", "0" * 64), ("source_manifest_sha256", "0" * 64),
    ("installed_manifest_sha256", "0" * 64), ("source_bundle", "different"),
    ("bundle", "different"), ("installed_python", "different"),
])
def test_current_owner_handoff_rejects_unbound_or_incomplete_receipt(local_helper_installation, field, value):
    output, recipe, core, report = local_helper_installation
    report[field] = value
    (output / "local-install-receipt.json").write_bytes(encoded(report))
    with pytest.raises(ValueError, match="exact installation"):
        setup._installed_owner_bundle(output, recipe, core)


@pytest.mark.parametrize("change", ["manifest", "marker", "missing-marker", "flat-layout", "linked-venv"])
def test_current_owner_handoff_requires_the_actual_nested_completion_files(local_helper_installation, change):
    output, recipe, core, _report = local_helper_installation
    bundle = output / "bundle"
    if change == "manifest":
        (bundle / "bundle-manifest.json").write_bytes(b"changed")
    elif change == "marker":
        (bundle / ".venv/.installation-complete").write_bytes(b"incomplete")
    elif change == "missing-marker":
        (bundle / ".venv/.installation-complete").unlink()
    elif change == "flat-layout":
        for path in bundle.iterdir():
            path.rename(output / path.name)
        bundle.rmdir()
    else:
        outside = output.parent / "foreign venv"
        (bundle / ".venv").rename(outside)
        try:
            (bundle / ".venv").symlink_to(outside, target_is_directory=True)
        except OSError as error:
            pytest.skip("Host cannot create the linked-directory fixture: " + str(error))
    with pytest.raises((ValueError, FileNotFoundError)):
        setup._installed_owner_bundle(output, recipe, core)


@pytest.mark.parametrize("case", ["different-parent", "quote", "newline"])
def test_local_semantic_launcher_refuses_paths_that_change_batch_meaning(tmp_path, case):
    bundle, model = tmp_path / "program", tmp_path / "model"
    if case == "different-parent":
        model = tmp_path / "elsewhere/model"
    else:
        bundle = tmp_path / ("bad\"name" if case == "quote" else "bad\nname")
    with pytest.raises(ValueError):
        setup._model_launcher(bundle, model)


@pytest.fixture
def shortcut_inputs(package, tmp_path):
    root, recipe, copied = package
    work = tmp_path / "owned temporary tools"
    work.mkdir()
    output = tmp_path / "Резонанс Ω"
    (output / "bundle/.venv").mkdir(parents=True)
    (output / "bundle/.venv/.installation-complete").write_bytes(b"")
    (output / "bundle/bundle-manifest.json").write_bytes((root / setup.PROOFS[1]).read_bytes())
    launcher = output.with_name(output.name + "-start.cmd")
    launcher.write_bytes(b"@echo off\r\nexit /b 0\r\n")
    result = dict(schema=1, status="INSTALLED", source_commit=recipe["source_commit"],
                  source_tree=recipe["source_tree"], core_manifest_sha256=recipe["core_manifest_sha256"],
                  installed_manifest_sha256=recipe["local_manifest_sha256"], output=str(output),
                  installed_bundle=str(output / "bundle"),
                  launcher=str(launcher), launcher_sha256=hashlib.sha256(launcher.read_bytes()).hexdigest())
    raw = encoded(result)
    (work / "result.json").write_bytes(raw)
    output.with_name(output.name + "-setup.json").write_bytes(raw)
    return root, recipe, copied, work, output, launcher, result


def test_shortcut_admission_retains_exact_completed_installation(shortcut_inputs):
    root, recipe, copied, work, output, launcher, result = shortcut_inputs
    before = {p: p.read_bytes() for directory in (root, work, output)
              for p in directory.rglob("*") if p.is_file()}
    actual, target = copied._shortcut_installation(recipe, work)
    assert actual == result and target == launcher
    assert all(p.read_bytes() == raw for p, raw in before.items())


@pytest.mark.parametrize("change", ["launcher", "retained_receipt", "manifest", "marker",
                                    "source_commit", "different_same_bytes_launcher"])
def test_shortcut_refuses_unbound_installation_inputs_before_native_use(shortcut_inputs, change):
    root, recipe, copied, work, output, launcher, result = shortcut_inputs
    if change == "launcher":
        launcher.write_bytes(b"changed")
    elif change == "retained_receipt":
        output.with_name(output.name + "-setup.json").write_bytes(encoded(result) + b"\n")
    elif change == "manifest":
        (output / "bundle/bundle-manifest.json").write_bytes(b"changed")
    elif change == "marker":
        (output / "bundle/.venv/.installation-complete").write_bytes(b"incomplete")
    else:
        if change == "source_commit":
            result["source_commit"] = "f" * 40
        else:
            other = output.with_name("different-entry.cmd")
            other.write_bytes(launcher.read_bytes())
            result["launcher"] = str(other)
        raw = encoded(result)
        (work / "result.json").write_bytes(raw)
        output.with_name(output.name + "-setup.json").write_bytes(raw)
    with pytest.raises(ValueError):
        copied._shortcut_installation(recipe, work)


@pytest.mark.parametrize("change", ["transliterated_target", "empty_target", "working_directory",
                                    "nonempty_arguments", "lost_description"])
def test_shortcut_guard_rejects_actual_ansi_failure_shapes(shortcut_inputs, change):
    _root, _recipe, copied, _work, _output, launcher, _result = shortcut_inputs
    native = dict(TargetPath=str(launcher), WorkingDirectory=str(launcher.parent),
                  Arguments="", Description="Резонанс / Resonance")
    copied._require_shortcut_values(native, launcher)
    if change == "transliterated_target":
        native["TargetPath"] = native["TargetPath"].replace("Ω", "O")
    elif change == "empty_target":
        native["TargetPath"] = ""
    elif change == "working_directory":
        native["WorkingDirectory"] = str(launcher.parent / "another folder")
    elif change == "nonempty_arguments":
        native["Arguments"] = "--unexpected"
    else:
        native["Description"] = "???????? / Resonance"
    with pytest.raises(ValueError, match="Unicode Start Menu"):
        copied._require_shortcut_values(native, launcher)


@pytest.mark.parametrize("value", [1, -2147467259])
def test_shortcut_requires_saved_hresult_including_positive_s_false(value):
    with pytest.raises(OSError, match="IPersistFile.Save"):
        setup._require_hresult(value, "IPersistFile.Save")


def test_shortcut_mode_cannot_start_a_download_in_the_same_invocation(tmp_path, monkeypatch):
    monkeypatch.setattr(setup, "_admit", lambda *a: pytest.fail("Invalid modes must not read inputs."))
    monkeypatch.setattr(setup, "_download", lambda *a: pytest.fail("Invalid modes must not download."))
    with pytest.raises(SystemExit) as error:
        setup.main(["--package", str(tmp_path), "--download", "--shortcut-stage"])
    assert error.value.code == 2
    assert not list(tmp_path.iterdir())
