"""Public synthetic tests for the owner-local online kit; no native execution claim."""
from __future__ import annotations

import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[2]


def load(name):
    spec = importlib.util.spec_from_file_location("online_test_" + name, ROOT / "packaging" / (name + ".py"))
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


online = load("online_setup")
builder = load("build_online_setup")
verifier = load("install_windows")


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def record(raw=b"verified"):
    return dict(size=len(raw), sha256=sha(raw),
                url="https://files.pythonhosted.org/packages/fixture.whl")


class Response(io.BytesIO):
    status = 200

    def geturl(self):
        return record()["url"]


def response(monkeypatch, raw, *, final=None):
    class Download(Response):
        def __exit__(self, *args):
            result = super().__exit__(*args)
            if final:
                final()
            return result
    monkeypatch.setattr(online, "opener", lambda: SimpleNamespace(
        open=lambda *args, **kwargs: Download(raw)))


def test_locked_download_publishes_exact_bytes(tmp_path, monkeypatch):
    response(monkeypatch, b"verified")
    target = tmp_path / "input.whl"
    assert online.download(record(), target) == target
    assert target.read_bytes() == b"verified"
    assert list(tmp_path.iterdir()) == [target]


@pytest.mark.parametrize("data", [b"too much data", b"modified", b"short"])
def test_locked_download_rejects_bad_size_or_hash_without_partial(tmp_path, monkeypatch, data):
    response(monkeypatch, data)
    with pytest.raises(ValueError):
        online.download(record(), tmp_path / "input.whl")
    assert list(tmp_path.iterdir()) == []


def test_download_keeps_existing_different_file(tmp_path, monkeypatch):
    target = tmp_path / "input.whl"
    target.write_bytes(b"independent owner")
    monkeypatch.setattr(online, "opener", lambda: pytest.fail("Existing paths must not start a download."))
    with pytest.raises(ValueError):
        online.download(record(), target)
    assert target.read_bytes() == b"independent owner"


def test_publication_race_preserves_competing_file(tmp_path, monkeypatch):
    target = tmp_path / "input.whl"
    response(monkeypatch, b"verified", final=lambda: target.write_bytes(b"competing owner"))
    with pytest.raises(FileExistsError):
        online.download(record(), target)
    assert target.read_bytes() == b"competing owner"
    assert list(tmp_path.iterdir()) == [target]


def test_download_cancellation_removes_only_own_partial(tmp_path, monkeypatch):
    kept = tmp_path / "keep.txt"
    kept.write_text("retained")
    monkeypatch.setattr(online, "opener", lambda: pytest.fail("Cancelled download must not open HTTPS."))
    with pytest.raises(KeyboardInterrupt):
        online.download(record(), tmp_path / "input.whl", cancelled=lambda: True)
    assert list(tmp_path.iterdir()) == [kept]


def test_slow_stream_stops_at_total_deadline(tmp_path, monkeypatch):
    now = [0]
    calls = []

    class Slow(Response):
        def read1(self, size=-1):
            calls.append(size)
            now[0] = 2
            return super().read1(1)

    monkeypatch.setattr(online, "DOWNLOAD_SECONDS", 1)
    monkeypatch.setattr(online.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(online, "opener", lambda: SimpleNamespace(open=lambda *a, **k: Slow(b"verified")))
    with pytest.raises(TimeoutError):
        online.download(record(), tmp_path / "input.whl")
    assert len(calls) == 1
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("url", [
    "http://files.pythonhosted.org/file.whl",
    "https://files.pythonhosted.org.evil.invalid/file.whl",
    "https://secret@files.pythonhosted.org/file.whl",
    "https://files.pythonhosted.org:444/file.whl",
    "https://files.pythonhosted.org/file.whl#fragment",
])
def test_unapproved_redirect_or_origin_is_rejected(url):
    with pytest.raises(ValueError):
        online.remote_url(url)


@pytest.mark.parametrize("name", ["runtime/python.exe", "ocr/tesseract.exe", "ocr-corresponding-source.tar",
                                  "wheelhouse/third_party-1.0-py3-none-any.whl"])
def test_kit_excludes_all_third_party_binary_partitions(name):
    assert builder.carried(name) is False
    with pytest.raises(ValueError):
        builder.allowed_payload(name, b"binary")


@pytest.mark.parametrize("name", ["native-runtime/vcruntime140.dll", "audio-runtime/ffmpeg.exe",
                                  "models/model.onnx"])
def test_restricted_owner_local_payload_is_never_transferred(name):
    with pytest.raises(ValueError):
        builder.carried(name)


def test_only_first_party_binary_exceptions_are_allowed():
    builder.allowed_payload("ResearchLibrary.exe", b"MZ\0synthetic")
    builder.allowed_payload("wheelhouse/universal_research_library-1.0-py3-none-any.whl", b"PK\0synthetic")
    builder.allowed_payload("notices/LICENSE.txt", b"Public text.\n")
    with pytest.raises(ValueError):
        builder.allowed_payload("unexpected.exe", b"MZ\0not admitted")


def test_pypi_record_must_match_selected_filename_size_and_hash(tmp_path):
    path = tmp_path / "fixture-1.0-py3-none-any.whl"
    raw = b"public synthetic bytes"
    path.write_bytes(raw)
    entry = dict(filename=path.name, packagetype="bdist_wheel", size=len(raw),
                 digests={"sha256": sha(raw)},
                 url="https://files.pythonhosted.org/packages/" + path.name)
    selected = builder.selected_wheel_record(path, sha(raw), {"urls": [entry]})
    assert selected["filename"] == "wheelhouse/" + path.name
    assert selected["size"] == len(raw)
    with pytest.raises(ValueError):
        builder.selected_wheel_record(path, "0" * 64, {"urls": [entry]})
    with pytest.raises(ValueError):
        builder.selected_wheel_record(path, sha(raw), {"urls": [entry, entry]})


def test_literal_cmd_keeps_encoded_url_and_uses_no_policy_bypass():
    raw = builder.render_command((ROOT / "packaging/OnlineInstall.cmd").read_text(encoding="utf-8"),
        python=dict(url="https://github.com/example/releases/python%2Bfixed.tar.gz",
                    size=12345, sha256="a" * 64),
        helper_sha="b" * 64, python_exe_sha="c" * 64)
    text = raw.decode("utf-8")
    assert "python%%2Bfixed.tar.gz" in text
    assert "@@" not in text
    assert "-UseBasicParsing" in text and "Get-FileHash" not in text
    assert "[Security.Cryptography.SHA256]::Create()" in text
    assert "[IO.FileShare]::Read" in text
    assert text.count("(Hash ") == 5
    assert text.count("$env:PSModulePath=[IO.Path]::Combine($PSHOME,'Modules')") == 2
    assert "-NoProfile -NonInteractive -Command" in text
    for forbidden in ("-ExecutionPolicy", "Set-ExecutionPolicy", "-EncodedCommand",
                      "Invoke-Expression", "ScriptBlock]::Create", " -File "):
        assert forbidden.casefold() not in text.casefold()
    assert max(map(len, text.splitlines())) < 8000
    assert "\r\n" in text


@pytest.fixture
def kit(tmp_path):
    root = tmp_path / "kit"
    root.mkdir()
    contents = {
        "Install.cmd": b"@echo public synthetic fixture\n",
        "online_setup.py": b"# Never executed by this fixture.\n",
        "payload/install_windows.py": b"# Never imported by this fixture.\n",
        "payload/bundle-manifest.json": b'{"fixture":true}\n',
        "support/prepare_windows_ocr.py": b"# Synthetic.\n",
        "support/windows-ocr.lock.json": b'{"fixture":true}\n',
    }
    for name, raw in contents.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
    value = dict(schema=1, target="Windows x64 / CPython 3.11", source_commit="a" * 40,
                 manifest_sha256=sha(contents["payload/bundle-manifest.json"]),
                 files={name: dict(size=len(raw), sha256=sha(raw)) for name, raw in contents.items()})
    (root / "online-kit.json").write_bytes(online.encoded(value))
    return root, value


def test_exact_source_only_kit_is_admitted(kit):
    root, value = kit
    assert online.verify_kit(root) == value


def test_changed_kit_source_is_rejected_before_module_loading(kit, monkeypatch):
    root, _ = kit
    (root / "support/prepare_windows_ocr.py").write_text("raise RuntimeError('must never execute')")
    monkeypatch.setattr(online, "module", lambda *a: pytest.fail("Unverified kit code was loaded."))
    with pytest.raises(ValueError):
        online.verify_kit(root)


def test_unlisted_binary_cannot_hide_in_kit(kit):
    root, _ = kit
    (root / "unlisted.dll").write_bytes(b"MZ\0synthetic")
    with pytest.raises(ValueError):
        online.verify_kit(root)


@pytest.mark.parametrize("field,value", [("schema", True), ("source_commit", 123), ("manifest_sha256", False)])
def test_kit_identity_requires_exact_types(kit, field, value):
    root, metadata = kit
    metadata[field] = value
    (root / "online-kit.json").write_bytes(online.encoded(metadata))
    with pytest.raises(ValueError):
        online.verify_kit(root)


def test_path_aliases_and_parent_traversal_are_rejected():
    with pytest.raises(ValueError):
        online._paths({"tools/file.py": {}, "TOOLS/other.py": {}})
    with pytest.raises(ValueError):
        online.relative("../outside.py")


def test_reconstruction_copy_never_overwrites_existing_file(tmp_path):
    source, target = tmp_path / "source", tmp_path / "target"
    source.write_bytes(b"new")
    target.write_bytes(b"retained")
    with pytest.raises(FileExistsError):
        online.copy_file(source, target, sha(b"new"))
    assert target.read_bytes() == b"retained"


@pytest.fixture
def profile(tmp_path):
    payload = tmp_path / "payload"
    payload.mkdir()
    provenance = online.encoded({"download": {
        "url": "https://github.com/astral-sh/python-build-standalone/releases/download/fixed/python.tar.gz",
        "sha256": "b" * 64}})
    (payload / "python-provenance.json").write_bytes(provenance)
    own = "wheelhouse/universal_research_library-1.0-py3-none-any.whl"
    files = {"python-provenance.json": sha(provenance), own: "d" * 64}
    wheels = []
    for index in range(55):
        name = "fixture" + str(index) + "-1.0-py3-none-any.whl"
        full = "wheelhouse/" + name
        files[full] = "c" * 64
        wheels.append(dict(filename=full, url="https://files.pythonhosted.org/packages/" + name,
                           size=10, sha256="c" * 64))
    manifest = dict(schema=1, target="Windows x64 / CPython 3.11", source_commit="a" * 40,
                    bundled_python=True, bundled_ocr=True, bundled_launcher=True,
                    bundled_native_runtime=False, bundled_audio_runtime=False, bundled_model=False,
                    files=files)
    raw = online.encoded(manifest)
    (payload / "bundle-manifest.json").write_bytes(raw)
    kit = dict(source_commit="a" * 40, manifest_sha256=sha(raw), wheels=wheels,
               python=dict(size=10, url=json.loads(provenance)["download"]["url"], sha256="b" * 64),
               files={"payload/python-provenance.json": dict(size=len(provenance), sha256=sha(provenance)),
                      "payload/" + own: dict(size=10, sha256="d" * 64)})
    return payload, kit, manifest


def test_online_profile_binds_all_55_exact_selected_wheels(profile):
    payload, kit, manifest = profile
    _, admitted, _ = online._profile(kit, verifier, payload)
    assert admitted == manifest
    kit["wheels"][0] = dict(kit["wheels"][1])
    with pytest.raises(ValueError):
        online._profile(kit, verifier, payload)


def test_changed_python_provenance_cannot_be_substituted(profile):
    payload, kit, _ = profile
    kit["python"]["sha256"] = "0" * 64
    with pytest.raises(ValueError):
        online._profile(kit, verifier, payload)


def test_core_manifest_must_remain_exact(profile):
    payload, kit, _ = profile
    (payload / "bundle-manifest.json").write_bytes((payload / "bundle-manifest.json").read_bytes() + b"\n")
    with pytest.raises(ValueError):
        online._profile(kit, verifier, payload)


def test_module_load_requires_the_exact_record_before_execution(tmp_path):
    path = tmp_path / "source.py"
    raw = b"VALUE = 42\n"
    path.write_bytes(raw)
    expected = dict(size=len(raw), sha256=sha(raw))
    assert online.module("checked_fixture", path, expected).VALUE == 42
    path.write_bytes(b"raise AssertionError('unverified source must not run')\n")
    with pytest.raises(ValueError):
        online.module("changed_fixture", path, expected)


def test_bootstrap_build_probe_consumes_both_literal_process_preambles():
    probe = load("probe_online_bootstrap")
    template = (ROOT / "packaging/OnlineInstall.cmd").read_text(encoding="utf-8")
    main, child = probe.fragments(template)
    assert "[Security.Cryptography.SHA256]::Create()" in main
    assert "$stream.Dispose()" in main and "$hash.Dispose()" in main
    assert "PSModulePath" in main and "PSModulePath" in child
    assert "Invoke-WebRequest" not in child
    assert "Get-FileHash" not in template
    # A legacy template cannot accidentally report the new build probe as PASS.
    with pytest.raises(ValueError):
        probe.fragments(template.replace("function Hash(", "function LegacyHash("))



def test_native_child_failure_returns_one_preserves_files_and_keeps_the_useful_error(
        tmp_path, monkeypatch, capsys):
    program = tmp_path / "Installed Resonance Україна"
    program.mkdir()
    retained = program / "retained-program.txt"
    retained.write_bytes(b"completed installation files must remain available for recovery")
    report = tmp_path / "must-not-claim-success.json"
    useful_error = "Start menu shortcut failed; retained files: " + str(program)
    calls = []

    def failed_child(args):
        calls.append(args)
        assert args.output == program and args.report == report and args.download is True
        # The owned runner has already relayed the native installer's useful
        # message before propagating this exact observed exception type.
        print(useful_error, flush=True)
        raise subprocess.CalledProcessError(1, ["SENTINEL_NATIVE_INSTALL_COMMAND", str(program)])

    monkeypatch.setattr(online, "reconstruct", failed_child)
    assert online.main(["--kit", str(tmp_path / "kit"), "--work", str(tmp_path / "work"),
                        "--python-root", str(tmp_path / "runtime"), "--download",
                        "--output", str(program), "--report", str(report)]) == 1
    output = capsys.readouterr()
    assert useful_error in output.out
    assert output.err == ("Online installation did not complete: a setup process exited with code 1. "
                          "Existing files were preserved.\n")
    assert "Traceback" not in output.out + output.err
    assert "SENTINEL_NATIVE_INSTALL_COMMAND" not in output.out + output.err
    assert len(calls) == 1 and not report.exists()
    assert retained.read_bytes() == b"completed installation files must remain available for recovery"
    assert list(program.iterdir()) == [retained]
