"""Receipt parsing and immutable PE admission; never compile or execute a launcher."""
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess

import pytest
from tests.packaging.test_res14_pe_admission import image, probe

ROOT = Path(__file__).resolve().parents[2]
# In the local replay, CARR_RECEIPT_BUILDER points to the exact candidate file.
import os
BUILDER = Path(os.environ.get("CARR_RECEIPT_BUILDER", ROOT / "packaging/build_windows_bundle.py"))
spec = importlib.util.spec_from_file_location("receipt_builder", BUILDER)
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


@pytest.fixture
def candidate(tmp_path, monkeypatch):
    binary = bytes(image())
    exe = tmp_path / "ResearchLibrary.exe"
    exe.write_bytes(binary)
    sources = {name: ("synthetic committed " + name).encode() for name in
               ("launcher.c", "launcher_core.h", "launcher.rc", "launcher.manifest")}
    commit = "a" * 40

    def git_show(args, **kwargs):
        assert args[0:2] == ["git", "--no-replace-objects"]
        assert args[-1].startswith(commit + ":carr-library/packaging/native-launcher/")
        return sources[args[-1].rsplit("/", 1)[1]]

    monkeypatch.setattr(subprocess, "check_output", git_show)
    report = {"schema": 1, "release_status": "unsigned-private-candidate",
              "source_sha256": {name: sha(raw) for name, raw in sources.items()},
              "pe": probe.inspect_pe(exe)}
    receipt = tmp_path / "build-evidence.json"
    return tmp_path, commit, exe, receipt, binary, report


def admit(candidate, raw):
    root, commit, _, receipt, _, _ = candidate
    receipt.write_bytes(raw)
    return builder.verify_native_launcher(root, commit)


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig"])
@pytest.mark.parametrize("full", [True, False])
def test_valid_receipt_preserves_exact_bytes(candidate, encoding, full):
    *_, binary, report = candidate
    if not full:
        report["pe"] = {"sha256": sha(binary)}  # documented legacy receipt
    raw = json.dumps(report).encode(encoding)
    assert admit(candidate, raw) == (binary, raw)


@pytest.mark.parametrize("key", ["schema", "release_status", "source_sha256", "pe"])
@pytest.mark.parametrize("escaped", [False, True])
def test_duplicate_top_level_field_rejected(candidate, key, escaped):
    report = candidate[-1]
    key_text = json.dumps(key) if not escaped else '"\\u%04x%s"' % (ord(key[0]), key[1:])
    raw = ('{' + key_text + ':' + json.dumps(report[key]) + ',' + json.dumps(report)[1:]).encode()
    with pytest.raises(ValueError):
        admit(candidate, raw)


@pytest.mark.parametrize("section,key", [("source_sha256", "launcher.c"),
                                        ("source_sha256", "launcher.manifest"),
                                        ("pe", "sha256"), ("pe", "authenticode_signed"),
                                        ("pe", "windows_execution_verified"), ("pe", "nvda_verified")])
@pytest.mark.parametrize("escaped", [False, True])
def test_nested_duplicate_rejected(candidate, section, key, escaped):
    report = candidate[-1]
    original = json.dumps(report[section])
    key_text = json.dumps(key) if not escaped else '"\\u%04x%s"' % (ord(key[0]), key[1:])
    duplicate = '{' + key_text + ':' + json.dumps(report[section][key]) + ',' + original[1:]
    raw = json.dumps(report).replace(original, duplicate, 1).encode()
    with pytest.raises(ValueError):
        admit(candidate, raw)


@pytest.mark.parametrize("token", ["NaN", "Infinity", "-Infinity", "1e999", "-1e999"])
@pytest.mark.parametrize("field", ["version", "measurement", "duration"])
def test_non_json_constants_rejected_even_in_toolchain(candidate, token, field):
    raw = ('{"toolchain":{' + json.dumps(field) + ':' + token + '},' +
           json.dumps(candidate[-1])[1:]).encode()
    with pytest.raises(ValueError):
        admit(candidate, raw)


@pytest.mark.parametrize("key,value", [
    ("schema", True), ("schema", 1.0), ("file", "other.exe"), ("bytes", 0),
    ("bytes", 4096.0), ("machine", "arm64"), ("subsystem", "console"),
    ("aslr", False), ("aslr", 1), ("high_entropy_aslr", False), ("dep", False),
    ("timestamp", True), ("timestamp", 1), ("imports", ["unexpected.dll"]),
    ("imports", "kernel32.dll"), ("reproducible_build_marker", True),
    ("embedded_as_invoker", False), ("certificate_table_present", True),
    ("authenticode_signed", True), ("windows_execution_verified", True),
    ("nvda_verified", True), ("release_approved", True),
])
def test_claimed_pe_fields_must_match_recomputed_facts(candidate, key, value):
    report = candidate[-1]
    report["pe"][key] = value
    with pytest.raises(ValueError, match="build receipt"):
        admit(candidate, json.dumps(report).encode())


def test_excessively_nested_receipt_is_controlled(candidate):
    raw = (b'{"toolchain":' + b'[' * 5000 + b'0' + b']' * 5000 + b',' +
           json.dumps(candidate[-1]).encode()[1:])
    with pytest.raises(ValueError):
        admit(candidate, raw)


def test_inspector_uses_admitted_binary_even_if_path_changes(candidate, monkeypatch):
    _, _, exe, _, binary, report = candidate
    original = subprocess.check_output
    def change_after_read(*args, **kwargs):
        exe.write_bytes(b"not the already admitted PE")
        return original(*args, **kwargs)
    monkeypatch.setattr(subprocess, "check_output", change_after_read)
    raw = json.dumps(report).encode()
    assert admit(candidate, raw) == (binary, raw)
    assert exe.read_bytes() != binary


@pytest.mark.parametrize("which,limit", [("exe", 2 * 1024 * 1024), ("receipt", 1024 * 1024)])
def test_growth_after_preflight_does_not_read_unbounded(candidate, monkeypatch, which, limit):
    _, _, exe, receipt, _, report = candidate
    target = exe if which == "exe" else receipt
    original = Path.open
    requested = []
    class Growing:
        def __enter__(self):
            return self
        def __exit__(self, *_):
            return False
        def read(self, size=-1):
            requested.append(size)
            return b'x' * (limit + 1)
    def opened(path, *args, **kwargs):
        if path == target and args == ("rb",):
            return Growing()
        return original(path, *args, **kwargs)
    monkeypatch.setattr(Path, "open", opened)
    with pytest.raises(ValueError, match="bounds"):
        admit(candidate, json.dumps(report).encode())
    assert requested == [limit + 1]
