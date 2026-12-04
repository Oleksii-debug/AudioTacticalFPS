"""Real owned-process and held-byte contracts for the fixed MusicGen carrier.

No model, native runtime archive, SDK build or network request is made.
"""
import hashlib
import importlib.util
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[3]
SPEC = importlib.util.spec_from_file_location("musicgen_carrier_contract",
    ROOT / ".github/scripts/musicgen_continuation_carrier.py")
API = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(API)


def workspace(tmp_path):
    work = tmp_path / "owned"
    (work / "evidence").mkdir(parents=True)
    return work


def test_expected_original_exit_retains_both_exact_streams_after_owned_settlement(tmp_path):
    work = workspace(tmp_path)
    report = {}
    code = "import sys;sys.stdout.buffer.write(bytes([255,0])+b'phase\\n');sys.stderr.buffer.write(b'original stderr\\n');sys.exit(130)"
    result = API.owned([str(Path(sys.executable).resolve(strict=True)), "-I", "-B", "-X", "utf8", "-c", code],
                       "first", work, report, timeout=10, expected=130)
    assert result.returncode == 130 and result.stopped is False
    row, = report["commands"]
    assert row["status"] == "PASS" and row["family_quiescent"] is True
    assert (work / "evidence/first.stdout").read_bytes() == result.stdout == bytes([255, 0]) + b"phase\n"
    assert (work / "evidence/first.stderr").read_bytes() == result.stderr == b"original stderr\n"
    assert row["stdout"]["sha256"] == hashlib.sha256(result.stdout).hexdigest()
    assert row["stderr"]["sha256"] == hashlib.sha256(result.stderr).hexdigest()


def test_actual_bad_exit_stays_primary_and_other_stream_survives_exclusive_write_refusal(tmp_path):
    work = workspace(tmp_path)
    retained = work / "evidence/failure.stdout"
    retained.write_bytes(b"earlier original must not be overwritten")
    report = {}
    code = "import sys;sys.stdout.buffer.write(b'new stdout');sys.stderr.buffer.write(b'actual failed stderr');sys.exit(7)"
    with pytest.raises(ValueError, match="different exit: failure") as caught:
        API.owned([str(Path(sys.executable).resolve(strict=True)), "-I", "-B", "-X", "utf8", "-c", code],
                  "failure", work, report, timeout=10)
    assert any("Original stream retention also failed:" in note for note in caught.value.__notes__)
    row, = report["commands"]
    assert row["status"] == "FAIL" and row["returncode"] == 7 and row["family_quiescent"] is True
    assert retained.read_bytes() == b"earlier original must not be overwritten"
    assert (work / "evidence/failure.stderr").read_bytes() == b"actual failed stderr"
    assert row["stderr"]["sha256"] == hashlib.sha256(b"actual failed stderr").hexdigest()


def test_actual_same_descriptor_hash_ignores_primed_buffer_and_restores_stream_position(tmp_path):
    path = tmp_path / "held.bin"
    path.write_bytes(b"original")
    with path.open("rb") as held:
        assert held.read(1) == b"o"
        path.write_bytes(b"modified")
        assert API.held_hash(held, 8) == hashlib.sha256(b"modified").hexdigest()
        assert held.tell() == 0 and not held.closed
        assert held.read() == b"modified"
    assert path.read_bytes() == b"modified"


@pytest.mark.parametrize("duplicate", [False, True])
def test_whole_archive_derives_distinct_base_and_venv_images_and_refuses_duplicates(tmp_path, monkeypatch, duplicate):
    from contextlib import ExitStack
    import io
    import tarfile
    from types import SimpleNamespace

    work = workspace(tmp_path)
    archive = work / "runtime-build/archives/python.tar.gz"
    archive.parent.mkdir(parents=True)
    base, redirector = b"distinct stock base image", b"distinct stock venv redirector"
    with tarfile.open(archive, "w:gz") as package:
        entries = [("python/python.exe", base),
                   ("python/Lib/venv/scripts/nt/python.exe", redirector)]
        if duplicate:
            entries.append(("python/Lib/venv/scripts/nt/python.exe", redirector))
        for name, raw in entries:
            member = tarfile.TarInfo(name)
            member.size = len(raw)
            package.addfile(member, io.BytesIO(raw))
    code_python = work / "code-companion/code/runtime/python.exe"
    code_python.parent.mkdir(parents=True)
    code_python.write_bytes(base)

    def fingerprint(path, maximum):
        raw = path.read_bytes()
        assert len(raw) <= maximum
        return {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}

    observer = SimpleNamespace(directory=lambda path: path.resolve(strict=True), fingerprint=fingerprint)
    monkeypatch.setattr(API, "PYTHON_SHA", hashlib.sha256(archive.read_bytes()).hexdigest())
    rows = []
    with ExitStack() as stack:
        if duplicate:
            with pytest.raises(ValueError, match="unique ordinary interpreter"):
                API.stock_python(stack, work, observer, rows)
        else:
            actual = API.stock_python(stack, work, observer, rows)
            assert actual == {"bytes": len(base), "sha256": hashlib.sha256(base).hexdigest(),
                "venv_redirector": {"bytes": len(redirector), "sha256": hashlib.sha256(redirector).hexdigest()}}
            assert actual["sha256"] != actual["venv_redirector"]["sha256"]
            assert len(rows) == 2
            assert all(not held.closed for held, _ in rows)
            assert all(API.held_hash(held, expected["bytes"]) == expected["sha256"]
                       for held, expected in rows)
    assert all(held.closed for held, _ in rows)
    assert code_python.read_bytes() == base


def test_installed_envelope_refuses_same_size_substituted_original_receipt(tmp_path, monkeypatch):
    import json
    from types import SimpleNamespace

    work = workspace(tmp_path)
    bundle = tmp_path / "received"
    bundle.mkdir()
    for name, value in (("GITHUB_SHA", "a" * 40), ("GITHUB_RUN_ID", "123"),
                        ("GITHUB_RUN_ATTEMPT", "1")):
        monkeypatch.setenv(name, value)
    original_path = work / "evidence/continuation-first.json"
    original = b'{"execution_context":"INSTALLED_FINAL_CORE","observation":"first"}'
    original_path.write_bytes(original)

    def snapshot(path, maximum):
        raw = path.read_bytes()
        assert len(raw) <= maximum
        return raw, {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}

    identity = {"python_files": 480, "source_commit": API.PRODUCT}
    value = {"schema": "resonance.musicgen-continuation-installed/1", "status": "PASS",
        "phase": "first", "source_commit": API.PRODUCT, "source_tree": API.PRODUCT_TREE,
        "bundle": str(bundle), "bundle_manifest_sha256": "b" * 64, "workflow_commit": "a" * 40,
        "run_id": "123", "run_attempt": "1", "installed_entrypoint_returned": True,
        "held_verifier_exited": True, "returncode": 130, "installed_before": identity,
        "installed_after": identity, "original_continuation_receipt": snapshot(original_path, 1024)[1]}
    (work / "evidence/continuation-first-installed.json").write_text(json.dumps(value), encoding="utf-8")
    observer = SimpleNamespace(snapshot=snapshot, decode=json.loads, INSTALLED_SCHEMA=value["schema"])
    API.installed_receipt(observer, work, "first", bundle, "b" * 64)
    replacement = original.replace(b"first", b"other")
    assert len(replacement) == len(original)
    original_path.write_bytes(replacement)
    with pytest.raises(ValueError, match="no longer binds"):
        API.installed_receipt(observer, work, "first", bundle, "b" * 64)
    assert original_path.read_bytes() == replacement


@pytest.mark.parametrize("changed_field", [None, "home", "executable", "command"])
def test_real_held_venv_configuration_binds_only_original_received_base(tmp_path, changed_field):
    from contextlib import ExitStack
    from types import SimpleNamespace

    bundle = tmp_path.resolve(strict=True) / "received"
    runtime = bundle / "runtime"
    environment = bundle / ".venv"
    runtime.mkdir(parents=True)
    environment.mkdir()
    base = runtime / "python.exe"
    base.write_bytes(b"inert original received interpreter")
    values = {"home": str(runtime), "include-system-site-packages": "false", "version": "3.11.18",
              "executable": str(base),
              "command": str(base) + " -m venv --without-pip " + str(environment)}
    if changed_field is not None:
        values[changed_field] = str(tmp_path / "foreign-runtime")
    original = "".join(key + " = " + value + "\r\n" for key, value in values.items()).encode("utf-8")
    path = environment / "pyvenv.cfg"
    path.write_bytes(original)

    def snapshot(selected, maximum):
        raw = selected.read_bytes()
        assert len(raw) <= maximum
        return raw, {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}

    observer = SimpleNamespace(directory=lambda value: value.resolve(strict=True), snapshot=snapshot)
    rows = []
    with ExitStack() as stack:
        if changed_field is not None:
            with pytest.raises(ValueError, match="outside the admitted"):
                API.admitted_venv_configuration(stack, bundle, observer, rows)
            assert rows == []
        else:
            actual = API.admitted_venv_configuration(stack, bundle, observer, rows)
            held, expected = rows[0]
            assert actual == expected == snapshot(path, 8192)[1]
            assert not held.closed
            assert API.held_hash(held, expected["bytes"]) == expected["sha256"]
    assert all(held.closed for held, _ in rows)
    assert path.read_bytes() == original
