"""Actual-file archive and original provenance contracts; no model or native build."""
from contextlib import ExitStack
import copy
import hashlib
import importlib.util
import os
from pathlib import Path
import stat
import zipfile

import pytest

ROOT = Path(__file__).resolve().parents[3]
SPEC = importlib.util.spec_from_file_location("musicgen_installed_companion_contract",
    ROOT / ".github/scripts/package_musicgen_installed_companion.py")
API = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(API)
PACKAGE, _ = API.load_bound(ROOT / "carr-library/packaging/package_musicgen_companion.py", API.PACKAGER_BLOB)
CARRIER, _ = API.load_bound(ROOT / ".github/scripts/musicgen_continuation_carrier.py", API.CARRIER_BLOB)


def original_file(root, name, raw):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
    return path, API.row(raw)


def archive(root, contents):
    entries = {name: (raw, API.row(raw)) for name, raw in contents.items()}
    target = root / "actual.zip"
    API.write_archive(target, entries, PACKAGE, CARRIER)
    return target, {name: value[1] for name, value in entries.items()}


def test_actual_multibuffer_code_and_utf8_metadata_have_exact_complete_inverse(tmp_path):
    root = tmp_path.resolve()
    code = original_file(root, "original/runtime/python.exe", b"original code\n" * 180000)
    contents = {"MusicGen-CPU/code/runtime/python.exe": code,
                "MusicGen-CPU/START_UK.txt": ("Точні початкові байти\n".encode("utf-8"), None)}
    contents["MusicGen-CPU/START_UK.txt"] = (contents["MusicGen-CPU/START_UK.txt"][0],
                                          API.row(contents["MusicGen-CPU/START_UK.txt"][0]))
    target = root / "companion.zip"
    API.write_archive(target, contents, PACKAGE, CARRIER)
    expected = {name: value[1] for name, value in contents.items()}
    result = API.verify_archive(target, expected, PACKAGE, CARRIER)
    assert result == {"bytes": target.stat().st_size,
        "sha256": hashlib.sha256(target.read_bytes()).hexdigest(),
        "files": 2, "expanded_bytes": sum(value["bytes"] for value in expected.values())}
    with zipfile.ZipFile(target) as zipped:
        assert zipped.read("MusicGen-CPU/code/runtime/python.exe") == code[0].read_bytes()
        assert zipped.read("MusicGen-CPU/START_UK.txt") == contents["MusicGen-CPU/START_UK.txt"][0]


def test_actual_raw_nul_alias_is_rejected_even_when_normalized_name_and_bytes_match(tmp_path):
    target, _ = archive(tmp_path.resolve(), {"MusicGen-CPU/badXhidden": b"same original"})
    raw = target.read_bytes()
    assert raw.count(b"MusicGen-CPU/badXhidden") == 2
    target.write_bytes(raw.replace(b"MusicGen-CPU/badXhidden", b"MusicGen-CPU/bad\0hidden"))
    with zipfile.ZipFile(target) as zipped:
        member, = zipped.infolist()
        assert member.filename == "MusicGen-CPU/bad" and member.orig_filename != member.filename
    with pytest.raises(ValueError, match="alias"):
        API.verify_archive(target, {"MusicGen-CPU/bad": API.row(b"same original")}, PACKAGE, CARRIER)


def test_actual_unlisted_archive_file_cannot_be_retained(tmp_path):
    target, expected = archive(tmp_path.resolve(), {
        "MusicGen-CPU/runtime-code.json": b"original receipt",
        "MusicGen-CPU/unlisted.txt": b"unreviewed"})
    del expected["MusicGen-CPU/unlisted.txt"]
    with pytest.raises(ValueError, match="missing, duplicate or extra"):
        API.verify_archive(target, expected, PACKAGE, CARRIER)


def test_same_length_changed_archived_bytes_fail_original_manifest_hash(tmp_path):
    target, expected = archive(tmp_path.resolve(), {"MusicGen-CPU/code/a.dll": b"changed!"})
    expected["MusicGen-CPU/code/a.dll"] = API.row(b"original")
    assert expected["MusicGen-CPU/code/a.dll"]["bytes"] == len(b"changed!")
    with pytest.raises(ValueError, match="exact retained original"):
        API.verify_archive(target, expected, PACKAGE, CARRIER)


def test_changed_original_source_is_refused_before_any_eligible_delivery(tmp_path):
    root = tmp_path.resolve()
    source, expected = original_file(root, "input/a.dll", b"original")
    source.write_bytes(b"changed!")
    target = root / "partial.zip"
    with pytest.raises(ValueError, match="exact admitted bytes"):
        API.write_archive(target, {"MusicGen-CPU/code/a.dll": (source, expected)}, PACKAGE, CARRIER)
    assert not (root / "delivery.json").exists()
    with pytest.raises(ValueError):
        API.verify_archive(target, {"MusicGen-CPU/code/a.dll": expected}, PACKAGE, CARRIER)


def test_real_held_receipt_denies_write_or_detects_same_size_buffered_mutation(tmp_path):
    path, _ = original_file(tmp_path.resolve(), "receipt.json", b'{"original":1}')
    with ExitStack() as stack:
        held = API.HeldInputs(PACKAGE, stack)
        raw = held.read(path)
        stream = held.rows[path][0]
        stream.seek(0)
        assert stream.read(4) == raw[:4]
        try:
            with path.open("r+b", buffering=0) as writer:
                writer.write(b'{"changed_":2}')
                writer.flush()
                os.fsync(writer.fileno())
        except PermissionError:
            assert os.name == "nt" and path.read_bytes() == raw
            held.recheck(CARRIER)
        else:
            assert path.stat().st_size == len(raw)
            with pytest.raises(ValueError, match="original input changed"):
                held.recheck(CARRIER)
    with path.open("r+b") as writer:
        writer.seek(0)
        writer.write(raw)


def test_actual_pip_list_keeps_exact_spelling_but_refuses_normalized_duplicate():
    values = [{"name": "A-B", "version": "1.2.3"}, {"name": "Other", "version": "4.0+cpu"}]
    assert API.installed_versions(values) == {"A-B": "1.2.3", "Other": "4.0+cpu"}
    with pytest.raises(ValueError, match="normalized duplicate"):
        API.installed_versions(values + [{"name": "a_b", "version": "1.2.3"}])
    assert values == [{"name": "A-B", "version": "1.2.3"}, {"name": "Other", "version": "4.0+cpu"}]


def test_real_provenance_sdk_bytes_and_source_binding_refuse_substitution(tmp_path):
    sdk = {"builder": {"source_commit": API.PRODUCT, "source_tree": API.PRODUCT_TREE}}
    sdk_raw = API.encode(sdk)
    provenance = {"schema": "carr-musicgen-windows-runtime/1", "source_commit": API.PRODUCT,
        "upstream_source": "896ec7c47f5e5d1e5aa1e4b260c4405328bf009d",
        "sdk": {"profile": "source-msvc", "source_commit": API.PRODUCT,
                "manifest_sha256": API.row(sdk_raw)["sha256"]},
        "installed_versions": [{"name": "Actual", "version": "1.0"}]}
    provenance_raw = API.encode(provenance)
    code = {"schema": "resonance.musicgen-code/1", "source_commit": API.PRODUCT,
        "python": "3.11.18", "platform": "win_amd64", "audiocraft_revision": provenance["upstream_source"],
        "files": {"windows-runtime-provenance.json": API.row(provenance_raw),
                  "notices/ffmpeg6-sdk/ffmpeg6-msvc-sdk.json": API.row(sdk_raw)}}
    provenance_path, _ = original_file(tmp_path.resolve(), "windows-runtime-provenance.json", provenance_raw)
    sdk_path, _ = original_file(tmp_path.resolve(), "sdk.json", sdk_raw)
    assert API.bind_provenance(code, provenance, sdk, provenance_path.read_bytes(), sdk_path.read_bytes()) == {"Actual": "1.0"}
    altered = copy.deepcopy(provenance)
    altered["source_commit"] = "f" * 40
    with pytest.raises(ValueError, match="source-MSVC provenance"):
        API.bind_provenance(code, altered, sdk, API.encode(altered), sdk_raw)
    sdk_path.write_bytes(sdk_raw.replace(API.PRODUCT_TREE.encode(), b"f" * 40))
    with pytest.raises(ValueError, match="retained source SDK"):
        API.bind_provenance(code, provenance, sdk, provenance_raw, sdk_path.read_bytes())


def test_source_gate_requires_same_attempt_sources_and_exact_raw_test_receipt(monkeypatch):
    monkeypatch.setenv("SOURCE_SHA", "a" * 40)
    monkeypatch.setenv("GITHUB_SHA", "b" * 40)
    tests = b"explicit inert source fixture\n"
    value = {"schema": "resonance.musicgen-continuation-source/1", "status": "PASS",
        "product_commit": API.PRODUCT, "source_commit": "a" * 40, "workflow_commit": "b" * 40,
        "passed": API.SOURCE_CASES, "failed": 0, "skipped": 0, "pytest_exit": 0,
        "production_files_unchanged": 556, "log_bytes": len(tests), "log_sha256": API.row(tests)["sha256"]}
    API.source_gate(value, tests)
    with pytest.raises(ValueError, match="same-source"):
        API.source_gate({**value, "source_commit": "c" * 40}, tests)
    with pytest.raises(ValueError, match="same-source"):
        API.source_gate(value, b"changed\n")
    with pytest.raises(ValueError, match="same-source"):
        API.source_gate({**value, "failed": False}, tests)


def test_phase_closure_requires_original_source_handles_and_settled_owned_family():
    before = {"original.py": API.row(b"original")}
    value = {"production_before": before, "production_after": before, "held_contexts_exited": True,
             "commands": [{"status": "PASS", "family_quiescent": True}]}
    API.closed_phase(value, before)
    for changed in ({**value, "held_contexts_exited": False},
                    {**value, "commands": [{"status": "PASS", "family_quiescent": False}]},
                    {**value, "production_after": {"original.py": API.row(b"changed")}}):
        with pytest.raises(ValueError, match="source and owned process lifetimes"):
            API.closed_phase(changed, before)
