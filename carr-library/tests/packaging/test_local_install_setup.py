"""Owner-local composition with public synthetic bytes and real bundle guards.

Portable tests exercise the real builder, native archive preparer, attachment,
and receipt publication. Native execution is separately exercised on Windows;
synthetic native DLLs in these fixtures are never loaded.
"""
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tarfile
from types import SimpleNamespace
from zipfile import ZIP_STORED, ZipFile

import pytest
import zstandard

ROOT = Path(__file__).resolve().parents[2]


def load(name, path=None):
    spec = importlib.util.spec_from_file_location("owner_setup_tests_" + name,
        path or ROOT / "packaging" / (name + ".py"))
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


setup = load("setup_local_install")
builder = load("build_windows_bundle")
installer = load("install_windows")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def wheel(folder, name, *, application=False):
    path = folder / (name + "-1.0-py3-none-any.whl")
    metadata = "Metadata-Version: 2.3\nName: " + name + "\nVersion: 1.0\n"
    if application:
        metadata += "Requires-Dist: fixture==1.0\n"
    with ZipFile(path, "w", ZIP_STORED) as archive:
        archive.writestr(name + "-1.0.dist-info/METADATA", metadata)
        if application:
            for name in ("__main__", "native_runtime", "native_checks"):
                archive.writestr("carr_library/" + name + ".py", "# Public nonexecuted fixture\n")
    return path


def reseal(root, **changes):
    path = root / "bundle-manifest.json"
    manifest = json.loads(path.read_bytes())
    manifest.update(changes)
    manifest["files"] = {p.relative_to(root).as_posix(): digest(p) for p in root.rglob("*")
                         if p.is_file() and p != path}
    path.write_text(json.dumps(manifest, sort_keys=True) + "\n", encoding="utf-8")
    return manifest


@pytest.fixture
def base(tmp_path):
    wheels = tmp_path / "wheels"
    wheels.mkdir()
    dep = wheel(wheels, "fixture")
    lock = tmp_path / "windows.lock"
    lock.write_text("fixture==1.0 --hash=sha256:" + digest(dep) + "\n")
    app = wheel(tmp_path, "universal_research_library", application=True)
    root = tmp_path / "base"
    builder.build_bundle(app, wheels, lock, root)
    runtime = root / "runtime"
    runtime.mkdir()
    (runtime / "python.exe").write_bytes(b"Public nonexecutable Python fixture")
    proof = dict(source_commit="1" * 40, source_tree="2" * 40,
                 wheel_sha256=digest(app), project_name="universal-research-library",
                 project_version="1.0", payload_files=3, required_runtime_files=2)
    (root / "application-source.json").write_text(json.dumps(proof), encoding="utf-8")
    reseal(root, bundled_python=True, source_commit=proof["source_commit"],
           source_tree=proof["source_tree"])
    installer.verify(root)
    return root


def test_builder_seals_only_first_party_setup_sources_and_pins(base):
    manifest = json.loads((base / "bundle-manifest.json").read_bytes())
    for name in setup.SEALED_HELPERS:
        assert name in manifest["files"]
        assert digest(base / name) == manifest["files"][name]
    assert (base / "LOCAL_INSTALL_SETUP_UK.txt").read_bytes() == (
        ROOT / "docs/LOCAL_INSTALL_SETUP_UK.md").read_bytes()
    assert not (base / "native-runtime").exists()
    assert not (base / "audio-runtime").exists()
    assert not any(name.endswith(".conda") or "zstandard-" in name for name in manifest["files"])
    delivery = load("create_delivery")
    delivery._require_transferable_runtime_inventory(manifest)
    delivery._require_transferable_audio_inventory(manifest)
    assert (base / "Install.cmd").read_bytes() == (ROOT / "packaging/Install.cmd").read_bytes()


def test_base_seals_existing_transcription_helpers_without_private_assets(base):
    manifest = json.loads((base / "bundle-manifest.json").read_bytes())
    prefix = "tools/transcription-setup/"
    names = {"prepare_supplied_asr.py", "supplied_asr_v43_bridge.py"}
    assert {path.name for path in (base / prefix).iterdir()} == names
    assert {name for name in manifest["files"] if name.startswith(prefix)} == {
        prefix + name for name in names}
    for name in names:
        source = ROOT / "scripts" / name
        assert (base / prefix / name).read_bytes() == source.read_bytes()
        assert manifest["files"][prefix + name] == digest(source)
    load("create_delivery")._require_transferable_runtime_inventory(manifest)
    installer.verify(base)
    (base / prefix / "supplied_asr_v43_bridge.py").write_bytes(b"changed helper")
    with pytest.raises(ValueError, match="checksum"):
        installer.verify(base)


def test_plan_and_declined_consent_create_nothing(base, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(setup, "HERE", base / "tools/install-setup")
    output = tmp_path / "never-created"
    monkeypatch.setattr(setup, "_install", lambda *a, **k: pytest.fail("Plan must not install."))
    monkeypatch.setattr(setup, "_opener", lambda: pytest.fail("Plan must not use the network."))
    assert setup.main(["--output", str(output)]) == 0
    monkeypatch.setattr("builtins.input", lambda prompt: "NO")
    assert setup.main(["--interactive", "--output", str(output)]) == 0
    assert not output.exists()
    assert "Plan only" in capsys.readouterr().out


@pytest.mark.parametrize("target", [
    "tools/install-setup/setup_local_install.py",
    "tools/install-setup/prepare_native_runtime.py",
    "install_windows.py",
    "application-source.json",
])
def test_changed_sealed_setup_input_is_rejected(base, target):
    (base / target).write_bytes(b"changed after bundle publication")
    with pytest.raises(ValueError):
        setup._admit(base)


@pytest.mark.parametrize("case", ["missing-proof", "wrong-wheel", "wrong-tree", "boolean-count",
                                  "installed-base", "missing-helper", "changed-lock"])
def test_admission_rejects_resealed_invalid_provenance_or_setup(base, case):
    proof_path = base / "application-source.json"
    proof = json.loads(proof_path.read_bytes())
    if case == "missing-proof":
        proof_path.unlink()
    elif case == "wrong-wheel":
        proof["wheel_sha256"] = "0" * 64
    elif case == "wrong-tree":
        proof["source_tree"] = "f" * 40
    elif case == "boolean-count":
        proof["payload_files"] = True
    elif case == "installed-base":
        (base / ".venv").mkdir()
    elif case == "missing-helper":
        (base / "SetupOnThisPC.cmd").unlink()
    else:
        path = base / "tools/install-setup/local-install-helper.lock.json"
        value = json.loads(path.read_bytes())
        value["helper_wheel"]["sha256"] = "0" * 64
        path.write_text(json.dumps(value))
    if case in ("wrong-wheel", "wrong-tree", "boolean-count"):
        proof_path.write_text(json.dumps(proof))
    reseal(base)
    with pytest.raises(ValueError):
        setup._admit(base)


def test_wrong_host_refuses_before_creating_output(base, tmp_path, monkeypatch):
    plan = setup._admit(base)
    output = tmp_path / "not-created"
    monkeypatch.setattr(setup.sys, "platform", "unsupported")
    monkeypatch.setattr(setup, "_download", lambda *a: pytest.fail("Wrong host cannot download."))
    with pytest.raises(ValueError, match="Windows x64"):
        setup._install(plan, output)
    assert not output.exists()


@pytest.mark.parametrize("kind", ["existing", "nested", "parent", "relative", "linked"])
def test_output_admission_preserves_existing_paths(base, tmp_path, kind):
    if kind == "existing":
        target = tmp_path / "existing"
        target.mkdir()
        (target / "keep.txt").write_text("another owner")
    elif kind == "nested":
        target = base / "new"
    elif kind == "parent":
        target = base.parent
    elif kind == "relative":
        target = Path("relative-new-output")
    else:
        target = tmp_path / "linked"
        try:
            target.symlink_to(base, target_is_directory=True)
        except OSError as error:
            pytest.skip("This Windows account cannot create test symlinks: " + str(error))
    with pytest.raises((ValueError, FileExistsError)):
        setup._output(target, base)
    if kind == "existing":
        assert (target / "keep.txt").read_text() == "another owner"


@pytest.fixture
def remote(tmp_path, monkeypatch):
    data = b"public pinned setup fixture\n"
    record = dict(name="fixture.whl", url="https://files.pythonhosted.org/packages/fixture.whl",
                  bytes=len(data), sha256=hashlib.sha256(data).hexdigest())
    calls = []

    class Response(io.BytesIO):
        status = 200

        def geturl(self):
            return record["url"]

    class Opener:
        def open(self, request, *, timeout):
            calls.append((request, timeout))
            return Response(data)

    monkeypatch.setattr(setup, "_opener", lambda: Opener())
    monkeypatch.setattr(setup.shutil, "disk_usage", lambda _: SimpleNamespace(free=2**40))
    return SimpleNamespace(data=data, record=record, calls=calls, folder=tmp_path)


def test_download_checks_exact_bytes_without_partial_publication(remote):
    target = setup._download(remote.record, remote.folder)
    assert target.read_bytes() == remote.data
    assert target.stat().st_nlink == 1
    assert len(remote.calls) == 1 and remote.calls[0][1] == 15
    assert not list(remote.folder.glob("*.partial"))


@pytest.mark.parametrize("case", ["hash", "short", "long"])
def test_download_mismatch_never_publishes(remote, case):
    record = dict(remote.record)
    if case == "hash":
        record["sha256"] = "0" * 64
    elif case == "short":
        record["bytes"] += 1
    else:
        record["bytes"] -= 1
    with pytest.raises(ValueError):
        setup._download(record, remote.folder)
    assert not list(remote.folder.iterdir())


def test_concurrent_download_destination_is_never_replaced(remote, monkeypatch):
    original = setup._publish_download

    def compete(source, target):
        Path(target).write_bytes(b"another owner")
        original(source, target)

    monkeypatch.setattr(setup, "_publish_download", compete)
    with pytest.raises(FileExistsError):
        setup._download(remote.record, remote.folder)
    assert (remote.folder / remote.record["name"]).read_bytes() == b"another owner"
    assert not list(remote.folder.glob("*.partial"))


@pytest.mark.parametrize("url", [
    "http://files.pythonhosted.org/archive", "https://localhost/archive",
    "https://files.pythonhosted.org.example/archive", "https://user:pass@files.pythonhosted.org/archive",
    "https://conda.anaconda.org:444/archive", "https://conda.anaconda.org/archive#fragment",
])
def test_downloads_remain_on_reviewed_public_https_hosts(url):
    with pytest.raises(ValueError):
        setup._remote_url(url)


def test_download_deadline_is_revisited_after_each_read(remote, monkeypatch):
    clock, calls = [0.0], []
    monkeypatch.setattr(setup.time, "monotonic", lambda: clock[0])

    class Response(io.BytesIO):
        status = 200

        def geturl(self):
            return remote.record["url"]

        def read(self, size):
            pytest.fail("An aggregating read must not hide a slow-drip peer.")

        def read1(self, size):
            calls.append(size)
            clock[0] += setup.DOWNLOAD_SECONDS + 1
            return super().read1(1)

    class Opener:
        def open(self, *args, **kwargs):
            return Response(remote.data)

    monkeypatch.setattr(setup, "_opener", lambda: Opener())
    with pytest.raises(TimeoutError):
        setup._download(remote.record, remote.folder)
    assert len(calls) == 1
    assert not list(remote.folder.iterdir())


@pytest.fixture
def composition(base, tmp_path, monkeypatch):
    from carr_library import native_runtime as native

    binary = bytearray(134)
    binary[:2] = b"MZ"
    struct.pack_into("<I", binary, 60, 128)
    binary[128:] = b"PE\0\0\x64\x86"
    binary = bytes(binary)
    monkeypatch.setattr(native, "DLLS", {
        name: (len(binary), hashlib.sha256(binary).hexdigest()) for name in native.DLLS})
    original = {("Library/bin/" + name): (("bin/" + name), binary) for name in native.DLLS}
    original.update({("info/" + name): (name, b"Synthetic retained original notice\n")
                     for name in native.FILES if name.startswith("licenses/")})
    tar_bytes = io.BytesIO()
    with tarfile.open(fileobj=tar_bytes, mode="w") as archive:
        for name, (_, data) in original.items():
            entry = tarfile.TarInfo(name)
            entry.size = len(data)
            archive.addfile(entry, io.BytesIO(data))
    package = tmp_path / "fixture.conda"
    with ZipFile(package, "w", ZIP_STORED) as archive:
        archive.writestr("pkg-fixture.tar.zst", zstandard.ZstdCompressor().compress(tar_bytes.getvalue()))
    native_lock = {
        "package": {"url": "https://conda.anaconda.org/conda-forge/win-64/fixture.conda",
                    "size": package.stat().st_size, "sha256": digest(package)},
        "selected_original_files": {
            name: {"destination": relative, "size": len(data), "sha256": hashlib.sha256(data).hexdigest()}
            for name, (relative, data) in original.items()},
    }
    source_path = base / "tools/install-setup/native-runtime/source-lock.json"
    source_path.write_text(json.dumps(native_lock), encoding="utf-8")
    monkeypatch.setattr(native, "SOURCE_LOCK_SHA256", digest(source_path))
    monkeypatch.setattr(setup, "NATIVE_LOCK_SHA256", digest(source_path))
    helper_bytes = b"Nonexecuted synthetic helper wheel"
    helper_record = dict(setup.HELPER_WHEEL, bytes=len(helper_bytes),
                         sha256=hashlib.sha256(helper_bytes).hexdigest())
    monkeypatch.setattr(setup, "HELPER_WHEEL", helper_record)
    helper_lock_path = base / "tools/install-setup/local-install-helper.lock.json"
    helper_lock = json.loads(helper_lock_path.read_bytes())
    helper_lock.update(helper_wheel=helper_record, native_source_lock_sha256=digest(source_path))
    helper_lock_path.write_text(json.dumps(helper_lock))
    hosts = {}
    for name in native.HOST_DLLS:
        path = base / "runtime" / name
        path.write_bytes(b"Nonexecuted host runtime fixture")
        hosts[name] = digest(path)
    monkeypatch.setattr(native, "HOST_DLLS", hosts)
    reseal(base)
    plan = setup._admit(base)
    snapshot = {name: digest(base / name) for name in plan["manifest"]["files"]}
    monkeypatch.setattr(setup, "_require_host", lambda _: None)
    monkeypatch.setattr(setup, "_job_factory", lambda _: None)
    monkeypatch.setattr(setup.shutil, "disk_usage", lambda _: SimpleNamespace(free=2**50))
    acquired = {helper_record["name"]: helper_bytes, "fixture.conda": package.read_bytes()}

    class Response(io.BytesIO):
        status = 200

        def __init__(self, request):
            super().__init__(acquired[Path(request.full_url).name])
            self.url = request.full_url

        def geturl(self):
            return self.url

    class Opener:
        def open(self, request, *, timeout):
            return Response(request)

    monkeypatch.setattr(setup, "_opener", lambda: Opener())
    output, stages = tmp_path / "owner-local", []
    control = {"fail": None, "omit_marker": False}

    def run(arguments, *, stage, work, factory, receipt, timeout=600):
        stages.append(stage)
        receipt["steps"].append({"name": stage, "status": "PASS"})
        if control["fail"] == stage:
            raise RuntimeError("Injected " + stage + " failure")
        if stage == "native-prepare":
            prepare = load("prepare_native_runtime", base / "tools/install-setup/prepare_native_runtime.py")
            prepare.main([str(value) for value in arguments[6:]])
        elif stage == "native-attach":
            attach = load("add_native_runtime", base / "tools/install-setup/add_native_runtime.py")
            attach.main([str(value) for value in arguments[6:]])
        elif stage == "offline-install":
            target = output / "bundle/.venv"
            (target / "Scripts").mkdir(parents=True)
            (target / "Scripts/python.exe").write_bytes(b"Nonexecuted installed Python fixture")
            if not control["omit_marker"]:
                (target / ".installation-complete").touch()

    monkeypatch.setattr(setup, "_run", run)
    return SimpleNamespace(plan=plan, output=output, stages=stages, control=control, snapshot=snapshot)


def test_composition_reuses_real_prepare_attach_and_preserves_source(composition):
    report = setup._install(composition.plan, composition.output)
    bundle = composition.output / "bundle"
    installer.verify(bundle)
    assert report["status"] == report["installation"] == "PASS"
    assert report["audio"] == "NOT_REQUESTED"
    assert composition.stages == ["helper-venv", "helper-pip", "helper-wheel-install",
                                  "native-prepare", "native-attach", "offline-install"]
    assert report == json.loads((composition.output / "local-install-receipt.json").read_bytes())
    assert report["installed_manifest_sha256"] == digest(bundle / "bundle-manifest.json")
    assert {name: digest(composition.plan["root"] / name) for name in composition.snapshot} == composition.snapshot
    assert not (composition.plan["root"] / ".venv").exists()
    delivery = load("create_delivery")
    with pytest.raises(ValueError):
        delivery._require_transferable_runtime_inventory(json.loads((bundle / "bundle-manifest.json").read_bytes()))
    assert report["source_commit"] == composition.plan["proof"]["source_commit"]
    assert report["wheel_sha256"] == composition.plan["proof"]["wheel_sha256"]


@pytest.mark.parametrize("stage", ["helper-venv", "native-prepare", "native-attach", "offline-install"])
def test_failed_stage_retains_evidence_and_never_reports_success(composition, stage):
    composition.control["fail"] = stage
    with pytest.raises(RuntimeError, match=stage):
        setup._install(composition.plan, composition.output)
    report = json.loads((composition.output / "local-install-receipt.json").read_bytes())
    assert report["status"] == "FAIL" and report["installation"] != "PASS"
    assert composition.output.exists()
    assert not (composition.output / "bundle/.venv/.installation-complete").exists()
    assert {name: digest(composition.plan["root"] / name) for name in composition.snapshot} == composition.snapshot


def test_zero_exit_without_installer_completion_witness_still_fails(composition):
    composition.control["omit_marker"] = True
    with pytest.raises(FileNotFoundError):
        setup._install(composition.plan, composition.output)
    report = json.loads((composition.output / "local-install-receipt.json").read_bytes())
    assert report["status"] == report["installation"] == "FAIL"


def test_optional_audio_failure_keeps_successful_installation_honest(composition):
    composition.control["fail"] = "local-audio"
    with pytest.raises(RuntimeError, match="local-audio"):
        setup._install(composition.plan, composition.output, with_audio=True)
    report = json.loads((composition.output / "local-install-receipt.json").read_bytes())
    assert report["status"] == "FAIL" and report["installation"] == "PASS"
    assert report["audio"] == "FAIL" and "audio_runtime" not in report
    assert (composition.output / "bundle/.venv/.installation-complete").exists()


@pytest.mark.parametrize("native_launcher", [False, True], ids=["cmd", "exe"])
def test_audio_failure_cli_preserves_verified_app_and_offers_only_audio_retry(
        composition, monkeypatch, capsys, native_launcher):
    if native_launcher:
        root = composition.plan["root"]
        (root / "ResearchLibrary.exe").write_bytes(b"Nonexecuted native launcher fixture")
        (root / "native-launcher-build.json").write_text("{}", encoding="utf-8")
        reseal(root, bundled_launcher=True)
        composition.plan = setup._admit(root)
    composition.control["fail"] = "local-audio"
    monkeypatch.setattr(setup, "HERE", composition.plan["root"] / "tools/install-setup")
    assert setup.main(["--download", "--with-audio", "--output", str(composition.output)]) == 1
    output = capsys.readouterr()
    bundle = composition.output / "bundle"
    report_path = composition.output / "local-install-receipt.json"
    report = json.loads(report_path.read_bytes())
    assert report["status"] == "FAIL" and report["installation"] == "PASS"
    assert report["audio"] == "FAIL" and report["launch_recovery"] == "VERIFIED"
    assert report["process_cleanup"] == "CONFIRMED"
    assert "Resonance встановлено" in output.err and "Resonance is installed" in output.err
    launcher = "ResearchLibrary.exe" if native_launcher else "ResearchLibrary.cmd"
    assert str(bundle / launcher) in output.err
    assert str(bundle / "SetupLocalAudio.cmd") in output.err
    assert str(report_path) in output.err
    assert "FFmpeg setup failed" in output.err and "Injected local-audio failure" in output.err
    assert "Retry only audio setup" in output.err
    assert "Choose a new folder for a retry" not in output.err
    installer.verify(bundle)
    assert report["installed_manifest_sha256"] == digest(bundle / "bundle-manifest.json")


@pytest.mark.parametrize("failure", ["missing-marker", "changed-launcher", "changed-interpreter",
                                     "changed-manifest", "cleanup-pending", "receipt-failure"])
def test_audio_failure_cli_does_not_offer_unverified_or_unsettled_installation(
        composition, monkeypatch, capsys, failure):
    original_run = setup._run
    bundle = composition.output / "bundle"

    def run(arguments, **kwargs):
        if kwargs["stage"] != "local-audio":
            return original_run(arguments, **kwargs)
        if failure == "missing-marker":
            (bundle / ".venv/.installation-complete").unlink()
        elif failure == "changed-launcher":
            (bundle / "ResearchLibrary.cmd").write_bytes(b"changed after installation")
        elif failure == "changed-interpreter":
            (bundle / ".venv/Scripts/python.exe").write_bytes(b"changed after installation")
        elif failure == "changed-manifest":
            path = bundle / "bundle-manifest.json"
            path.write_bytes(path.read_bytes() + b"\n")
        elif failure == "cleanup-pending":
            kwargs["receipt"]["process_cleanup"] = "UNCONFIRMED"
        elif failure == "receipt-failure":
            def no_receipt(*args):
                raise OSError("Injected receipt publication failure")
            monkeypatch.setattr(setup, "_receipt", no_receipt)
        raise RuntimeError("Injected local-audio failure")

    monkeypatch.setattr(setup, "_run", run)
    monkeypatch.setattr(setup, "HERE", composition.plan["root"] / "tools/install-setup")
    assert setup.main(["--download", "--with-audio", "--output", str(composition.output)]) == 1
    output = capsys.readouterr()
    assert "Resonance is installed" not in output.err
    assert "Retry only audio setup" not in output.err
    assert str(bundle / "ResearchLibrary.cmd") not in output.err
    assert "Local installation failed" in output.err
    if failure != "receipt-failure":
        report = json.loads((composition.output / "local-install-receipt.json").read_bytes())
        assert report["status"] == "FAIL" and report["audio"] == "FAIL"
        assert report.get("launch_recovery") != "VERIFIED"


def test_core_installation_failure_cli_never_claims_application_is_installed(
        composition, monkeypatch, capsys):
    composition.control["fail"] = "offline-install"
    monkeypatch.setattr(setup, "HERE", composition.plan["root"] / "tools/install-setup")
    assert setup.main(["--download", "--with-audio", "--output", str(composition.output)]) == 1
    output = capsys.readouterr()
    report = json.loads((composition.output / "local-install-receipt.json").read_bytes())
    assert report["status"] == report["installation"] == "FAIL"
    assert report["audio"] == "NOT_RUN" and "launch_recovery" not in report
    assert "Resonance is installed" not in output.err
    assert "Retry only audio setup" not in output.err
    assert "Local installation failed" in output.err


def test_source_change_after_confirmation_stops_before_output(composition):
    (composition.plan["root"] / "application-source.json").write_text("{}")
    with pytest.raises(ValueError):
        setup._install(composition.plan, composition.output)
    assert not composition.output.exists()


def test_helper_environment_replaces_hostile_python_encoding_without_relaxing_isolation(monkeypatch):
    inherited = {
        "PYTHONUTF8": "0", "PYTHONIOENCODING": "ascii:strict",
        "PYTHONPATH": "untrusted-python-path", "PYTHONHOME": "untrusted-python-home",
        "PIP_INDEX_URL": "https://untrusted.invalid/simple", "PIP_TRUSTED_HOST": "untrusted.invalid",
        "PIP_CONFIG_FILE": "untrusted-pip.ini", "VIRTUAL_ENV": "untrusted-venv",
        "SSLKEYLOGFILE": "untrusted-keylog.txt",
        "HTTPS_PROXY": "http://existing-proxy.invalid", "SSL_CERT_FILE": "existing-ca.pem",
    }
    for key, value in inherited.items():
        monkeypatch.setenv(key, value)
    environment = setup._clean_environment()
    assert environment["PYTHONUTF8"] == "1"
    for key in ("PYTHONIOENCODING", "PYTHONPATH", "PYTHONHOME", "PIP_INDEX_URL",
                "PIP_TRUSTED_HOST", "VIRTUAL_ENV", "SSLKEYLOGFILE"):
        assert key not in environment
    assert environment["PIP_NO_INDEX"] == "1"
    assert environment["PIP_CONFIG_FILE"] == os.devnull
    assert environment["PYTHONNOUSERSITE"] == environment["PYTHONSAFEPATH"] == "1"
    assert environment["HTTPS_PROXY"] == inherited["HTTPS_PROXY"]
    assert environment["SSL_CERT_FILE"] == inherited["SSL_CERT_FILE"]
    assert {key: os.environ[key] for key in inherited} == inherited


def test_owned_helper_nested_python_keeps_unicode_without_forwarded_utf8_flag(tmp_path, monkeypatch):
    from carr_library.audio.capture_process import start_owned_process, stop_owned_process

    monkeypatch.setenv("PYTHONUTF8", "0")
    monkeypatch.setenv("PYTHONIOENCODING", "ascii:strict")
    work = tmp_path / "Резонанс temporary Ω"
    work.mkdir()
    monkeypatch.setenv("TEMP", str(work))
    monkeypatch.setenv("TMP", str(work))
    monkeypatch.setenv("TMPDIR", str(work))

    class Process:
        def __init__(self, arguments, **kwargs):
            self.child = start_owned_process(arguments, **kwargs)

        def wait(self, *, timeout):
            return self.child.wait(timeout=timeout)

        def close(self):
            stop_owned_process(self.child)

    nested = """import os, pathlib, sys, tempfile
assert sys.flags.utf8_mode == 1
assert 'PYTHONIOENCODING' not in os.environ
folder = pathlib.Path(tempfile.gettempdir())
assert folder == pathlib.Path.cwd()
path = folder / 'Вкладений Ω.txt'
with path.open('x', encoding='utf-8') as stream:
    stream.write('Резонанс Ω')
print(path.read_text(encoding='utf-8'))
print(path)
"""
    # Match ensurepip's child boundary: the parent has -X utf8, its child does not.
    parent = "import subprocess, sys; subprocess.run([sys.executable, '-c', sys.argv[1]], check=True, timeout=10)"
    report = {"steps": [], "process_cleanup": "CONFIRMED"}
    setup._run([sys.executable, "-B", "-X", "utf8", "-s", "-P", "-c", parent, nested],
               stage="nested-helper", work=work, factory=Process, receipt=report, timeout=20)
    output = (work / "nested-helper.log").read_bytes().decode("utf-8")
    assert "Резонанс Ω" in output and str(work / "Вкладений Ω.txt") in output
    assert (work / "Вкладений Ω.txt").read_text(encoding="utf-8") == "Резонанс Ω"
    assert report["steps"][0]["status"] == "PASS"
    assert report["process_cleanup"] == "CONFIRMED" and not setup._RETAINED_PROCESSES


def test_uncertain_process_cleanup_is_not_success(tmp_path):
    report = {"steps": [], "process_cleanup": "CONFIRMED"}

    class Process:
        def __init__(self, *args, **kwargs):
            pass

        def wait(self, *, timeout):
            return 0

        def close(self):
            raise OSError("Unconfirmed owned child shutdown")

    try:
        with pytest.raises(OSError, match="Unconfirmed"):
            setup._run([sys.executable], stage="fixture", work=tmp_path, factory=Process, receipt=report)
        assert report["steps"][0]["status"] == "CLEANUP_PENDING"
        assert report["process_cleanup"] == "UNCONFIRMED"
    finally:
        setup._RETAINED_PROCESSES.clear()


@pytest.mark.skipif(sys.platform != "win32", reason="Native JobProcess requires Windows.")
def test_real_windows_job_runs_isolated_python_with_retained_log(tmp_path):
    from carr_library.audio.windows_job import JobProcess
    report = {"steps": [], "process_cleanup": "CONFIRMED"}
    setup._run([sys.executable, "-I", "-B", "-c", "print('owned setup child')"],
               stage="real-job", work=tmp_path, factory=JobProcess, receipt=report, timeout=30)
    assert report["steps"][0]["status"] == "PASS"
    assert b"owned setup child" in (tmp_path / "real-job.log").read_bytes()
    assert not setup._RETAINED_PROCESSES
