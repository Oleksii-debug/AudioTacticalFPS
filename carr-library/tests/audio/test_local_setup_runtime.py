"""Owner-local audio activation uses exact pinned bytes, never imported paths.

Payloads are inert synthetic bytes; these tests exercise real file verification
and fresh Python processes, not native FFmpeg execution or acoustic quality.
"""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest

from carr_library.audio import runtime
from carr_library import installation_lease as leases
from carr_library import native_runtime
from carr_library.security._files import json_bytes


def encoded(value):
    return (json.dumps(value, sort_keys=True) + "\n").encode("utf-8")


@pytest.fixture
def prepared(tmp_path, monkeypatch):
    work = tmp_path / "fresh owner setup"
    bundle = work / "bundle"
    environment = bundle / ".venv"
    (environment / "Scripts").mkdir(parents=True)
    (environment / "Scripts/python.exe").write_bytes(b"Inert installed interpreter fixture")
    (environment / ".installation-complete").write_bytes(b"complete\n")
    manifest = bundle / "bundle-manifest.json"
    manifest.write_bytes(encoded({"schema": 1, "source_commit": "a" * 40,
                                 "files": {"README.txt": "b" * 64}}))
    target = work / "audio/runtime"
    target.mkdir(parents=True)
    members = {}
    for name in ("ffmpeg.exe", "ffprobe.exe", "ffplay.exe", "FFmpeg-LICENSE.txt"):
        data = ("Inert synthetic pinned member: " + name).encode("utf-8")
        (target / name).write_bytes(data)
        members[name] = ("synthetic/" + name, len(data), hashlib.sha256(data).hexdigest())
    monkeypatch.setattr(runtime, "ARCHIVE_MEMBERS", members)
    (target / "ffmpeg-runtime.json").write_bytes(encoded({
        "schema": 1, "archive_sha256": runtime.FFMPEG_ARCHIVE_SHA256,
        "source_commit": runtime.FFMPEG_SOURCE_COMMIT,
        "files": {name: {"bytes": item[1], "sha256": item[2]} for name, item in members.items()}}))
    receipt = work / "local-install-receipt.json"
    value = {
        "schema": 1, "status": "PASS", "installation": "PASS", "audio": "PASS",
        "bundle": str(bundle), "source_commit": "a" * 40,
        "installed_manifest_sha256": hashlib.sha256(manifest.read_bytes()).hexdigest(),
        "installed_python": str(environment / "Scripts/python.exe"),
        "audio_runtime": str(target), "ffmpeg": str(target / "ffmpeg.exe"),
        "audio_archive_sha256": runtime.FFMPEG_ARCHIVE_SHA256,
        "audio_source_commit": runtime.FFMPEG_SOURCE_COMMIT,
    }
    receipt.write_bytes(encoded(value))
    monkeypatch.setattr(runtime, "sys", SimpleNamespace(platform="win32", prefix=str(environment)))
    monkeypatch.delenv("CARR_FFMPEG", raising=False)
    monkeypatch.setenv("PATH", "")
    return SimpleNamespace(work=work, bundle=bundle, environment=environment, manifest=manifest,
                           target=target, binary=target / "ffmpeg.exe", receipt=receipt,
                           value=value, members=members)


def snapshot(root):
    return {path.relative_to(root): path.read_bytes() for path in root.rglob("*") if path.is_file()}


def test_complete_setup_activates_without_writes_or_environment_changes(prepared):
    before, environment = snapshot(prepared.work), dict(os.environ)
    assert runtime.resolve_ffmpeg() == prepared.binary
    assert runtime.local_setup_ffmpeg() == prepared.binary
    assert snapshot(prepared.work) == before
    assert dict(os.environ) == environment


@pytest.mark.parametrize("missing", ["receipt", "manifest"])
def test_missing_setup_preserves_ordinary_runtime_discovery(prepared, missing):
    getattr(prepared, missing).unlink()
    assert runtime.local_setup_ffmpeg() is None
    assert runtime.resolve_ffmpeg() is None


def test_no_audio_consent_and_revocation_do_not_activate(prepared):
    assert runtime.resolve_ffmpeg() == prepared.binary
    value = dict(prepared.value, audio="NOT_REQUESTED")
    for field in ("audio_runtime", "ffmpeg", "audio_archive_sha256", "audio_source_commit"):
        value.pop(field)
    prepared.receipt.write_bytes(encoded(value))
    assert runtime.resolve_ffmpeg() is None
    assert prepared.binary.read_bytes().startswith(b"Inert synthetic")


def test_explicit_and_environment_choices_keep_precedence(prepared, monkeypatch):
    prepared.receipt.write_bytes(b"invalid setup metadata")
    selected = prepared.work / "explicit.exe"
    selected.write_bytes(b"Owner-selected, nonexecuted fixture")
    monkeypatch.setenv("CARR_FFMPEG", str(selected))
    assert runtime.resolve_ffmpeg() == selected
    assert runtime.resolve_ffmpeg(prepared.binary) == prepared.binary


def test_unrelated_receipt_cannot_configure_another_installation(prepared):
    value = dict(prepared.value, bundle=str(prepared.work / "other bundle"),
                 ffmpeg=str(prepared.work / "arbitrary.exe"))
    prepared.receipt.write_bytes(encoded(value))
    assert runtime.local_setup_ffmpeg() is None
    assert runtime.resolve_ffmpeg() is None


def test_source_working_directory_is_never_an_activation_location(prepared, tmp_path, monkeypatch):
    prefix = tmp_path / "ordinary-source" / ".venv"
    prefix.mkdir(parents=True)
    monkeypatch.setattr(runtime, "sys", SimpleNamespace(platform="win32", prefix=str(prefix)))
    monkeypatch.chdir(prepared.bundle)
    prepared.receipt.write_bytes(b"malformed unrelated current-directory receipt")
    assert runtime.resolve_ffmpeg() is None


@pytest.mark.parametrize("field,value", [
    ("schema", True), ("schema", 2), ("status", "FAIL"), ("status", "INTERRUPTED"),
    ("installation", "NOT_RUN"), ("audio", "FAIL"), ("audio", "NOT_RUN"),
    ("audio", None), ("source_commit", None), ("source_commit", "c" * 40),
    ("installed_manifest_sha256", "0" * 64), ("installed_python", "elsewhere/python.exe"),
    ("audio_runtime", "elsewhere/runtime"), ("ffmpeg", "elsewhere/ffmpeg.exe"),
    ("audio_archive_sha256", "0" * 64), ("audio_source_commit", "0" * 40),
])
def test_incomplete_or_changed_bound_receipt_never_falls_back(prepared, field, value):
    prepared.receipt.write_bytes(encoded(dict(prepared.value, **{field: value})))
    with pytest.raises(ValueError):
        runtime.resolve_ffmpeg()


def test_not_requested_cannot_hide_a_registered_runtime(prepared):
    prepared.receipt.write_bytes(encoded(dict(prepared.value, audio="NOT_REQUESTED")))
    with pytest.raises(ValueError, match="contradicts"):
        runtime.resolve_ffmpeg()


@pytest.mark.parametrize("raw", [b"", b"{", b"[]", b"x" * (64 * 1024 + 1)],
                         ids=("empty", "malformed-json", "non-object-json", "over-byte-limit"))
def test_receipt_read_is_bounded_and_typed(prepared, raw):
    prepared.receipt.write_bytes(raw)
    with pytest.raises(ValueError):
        runtime.resolve_ffmpeg()


def test_duplicate_receipt_fields_are_not_admitted(prepared):
    prepared.receipt.write_bytes(b'{"schema": 1,' + encoded(prepared.value)[1:])
    with pytest.raises(ValueError, match="duplicate"):
        runtime.resolve_ffmpeg()


@pytest.mark.parametrize("kind", ["symlink", "hardlink"])
def test_receipt_aliases_do_not_activate(prepared, kind):
    other = prepared.work / "receipt-alias.json"
    if kind == "symlink":
        prepared.receipt.rename(other)
        prepared.receipt.symlink_to(other)
    else:
        os.link(prepared.receipt, other)
    with pytest.raises(ValueError):
        runtime.resolve_ffmpeg()


@pytest.mark.parametrize("name", ["ffmpeg.exe", "ffprobe.exe", "ffplay.exe", "FFmpeg-LICENSE.txt"])
def test_every_registered_runtime_member_is_reverified_on_each_use(prepared, name):
    assert runtime.resolve_ffmpeg() == prepared.binary
    path = prepared.target / name
    raw = path.read_bytes()
    path.write_bytes(b"X" + raw[1:])
    with pytest.raises(ValueError, match="integrity"):
        runtime.resolve_ffmpeg()


def test_changed_installation_manifest_invalidates_previous_registration(prepared):
    assert runtime.resolve_ffmpeg() == prepared.binary
    prepared.manifest.write_bytes(prepared.manifest.read_bytes() + b"\n")
    with pytest.raises(ValueError, match="different installed bundle"):
        runtime.resolve_ffmpeg()


def test_incomplete_installation_does_not_activate(prepared):
    (prepared.environment / ".installation-complete").unlink()
    with pytest.raises(FileNotFoundError):
        runtime.resolve_ffmpeg()


@pytest.mark.parametrize("method", ["write", "replace"])
def test_receipt_is_retained_until_runtime_verification_finishes(prepared, monkeypatch, method):
    verify = runtime.verify_runtime
    blocked = []

    def during_verification(directory):
        result = verify(directory)
        try:
            if method == "write":
                prepared.receipt.write_bytes(encoded(dict(prepared.value, status="FAIL")))
            else:
                replacement = prepared.work / "replacement.json"
                replacement.write_bytes(encoded(dict(prepared.value, status="FAIL")))
                replacement.replace(prepared.receipt)
        except OSError:
            blocked.append(True)
        return result

    monkeypatch.setattr(runtime, "verify_runtime", during_verification)
    try:
        selected = runtime.resolve_ffmpeg()
    except (OSError, ValueError, RuntimeError):
        assert not blocked
    else:
        # Windows sharing can deny the mutation; POSIX detects its changed
        # identity before the held receipt reader releases the selection.
        assert blocked and selected == prepared.binary
        assert json.loads(prepared.receipt.read_bytes())["status"] == "PASS"


def test_fresh_process_discovers_then_observes_registration_revocation(prepared, tmp_path):
    module_path = Path(runtime.__file__).resolve()
    config = json.dumps({"source": str(module_path.parents[2]), "module": str(module_path),
                         "prefix": str(prepared.environment), "members": prepared.members})
    program = """
import json, pathlib, sys
from types import SimpleNamespace
config = json.loads(sys.argv[1])
sys.path.insert(0, config["source"])
from carr_library.audio import runtime
assert pathlib.Path(runtime.__file__).resolve() == pathlib.Path(config["module"])
runtime.sys = SimpleNamespace(platform="win32", prefix=config["prefix"])
runtime.ARCHIVE_MEMBERS = {name: tuple(row) for name, row in config["members"].items()}
try:
    selected = runtime.resolve_ffmpeg()
except (OSError, ValueError, RuntimeError) as error:
    print(json.dumps({"error": str(error)}))
    raise SystemExit(3)
print(json.dumps({"selected": str(selected) if selected is not None else None}))
"""
    outside = tmp_path / "unrelated launch directory"
    outside.mkdir()
    environment = dict(os.environ)
    environment.pop("CARR_FFMPEG", None)
    environment["PYTHONDONTWRITEBYTECODE"] = "1"

    def launch():
        return subprocess.run([sys.executable, "-I", "-B", "-c", program, config],
                              cwd=outside, env=environment, capture_output=True, text=True, timeout=30)

    first = launch()
    assert first.returncode == 0, first.stderr
    assert json.loads(first.stdout) == {"selected": str(prepared.binary)}
    prepared.receipt.write_bytes(encoded(dict(prepared.value, status="FAIL")))
    second = launch()
    assert second.returncode == 3, second.stderr
    assert "did not complete" in json.loads(second.stdout)["error"]


def prepared_successor(prepared):
    """Produce bounded metadata with inert payloads, without claiming a transaction."""
    original = prepared.receipt.read_bytes()
    captured = runtime.local_setup_audio_snapshot(prepared.bundle)
    current = json.loads(prepared.manifest.read_bytes())
    current['source_commit'] = 'b' * 40
    prepared.manifest.write_bytes(encoded(current))
    checksum = hashlib.sha256(prepared.manifest.read_bytes()).hexdigest()
    preparation = dict(schema=2, kind='owner-local-native-extension',
        source_commit='b' * 40, core_manifest_sha256='c' * 64,
        derived_manifest_sha256=checksum, native_manifest_sha256='d' * 64,
        native_additions=len(native_runtime.FILES) + 1,
        local_audio=dict(snapshot=captured, setup_lock_sha256='e' * 64))
    token = '1' * 32
    value = runtime.owner_audio_successor(captured, program=prepared.bundle,
        transaction=token, source_commit='b' * 40, manifest_sha256=checksum,
        native_binding_sha256=hashlib.sha256(json_bytes(preparation)).hexdigest(),
        phase='complete', preparation=preparation)
    with leases.owner_local_lease(prepared.bundle, exclusive=True) as owner:
        path = leases.owner_local_audio_path(prepared.bundle, token)
        path.write_bytes(json_bytes(value))
        leases.owner_local_phase(prepared.bundle, prepared.work / 'activation.json',
            dict(phase='complete', transaction=token), owner=owner,
            audio_successor_sha256=hashlib.sha256(path.read_bytes()).hexdigest())
    assert prepared.receipt.read_bytes() == original
    return path, value


def rehash_successor_control(prepared, path):
    """An untrusted editor may recompute hashes; inconsistent proof still fails."""
    state_path = leases.owner_local_control(prepared.bundle) / leases.OWNER_STATE
    state = json.loads(state_path.read_bytes())
    state['audio_successor_sha256'] = hashlib.sha256(path.read_bytes()).hexdigest()
    state_path.write_bytes(json_bytes(state))


def test_verified_successor_binds_current_program_and_keeps_original_receipt(prepared):
    original, assets = prepared.receipt.read_bytes(), snapshot(prepared.target)
    path, value = prepared_successor(prepared)
    before = snapshot(prepared.work)
    assert runtime.resolve_ffmpeg() == prepared.binary
    selected = runtime.local_setup_audio_snapshot(prepared.bundle)
    assert selected['previous_source_commit'] == 'b' * 40
    assert selected['receipt_source_commit'] == 'a' * 40
    assert selected['previous_successor'] == {
        'transaction': value['transaction'], 'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}
    assert snapshot(prepared.work) == before
    assert prepared.receipt.read_bytes() == original and snapshot(prepared.target) == assets


@pytest.mark.parametrize('field,value', [
    ('schema', True), ('schema', 2), ('kind', 'unrelated'),
    ('transaction', '2' * 32), ('phase', 'prepared'), ('phase', 'rolled-back'),
    ('source_commit', 'c' * 40), ('manifest_sha256', '0' * 64),
    ('receipt_sha256', '0' * 64), ('receipt_manifest_sha256', '0' * 64),
    ('runtime_manifest_sha256', '0' * 64), ('native_binding_sha256', '0' * 64),
])
def test_rehashed_successor_cannot_admit_inconsistent_identity(prepared, field, value):
    path, proof = prepared_successor(prepared)
    proof[field] = value
    path.write_bytes(json_bytes(proof))
    rehash_successor_control(prepared, path)
    with pytest.raises((ValueError, OSError)):
        runtime.resolve_ffmpeg()


@pytest.mark.parametrize('fault', ['missing', 'candidate', 'previous', 'receipt', 'typed', 'extra'])
def test_rehashed_preparation_cannot_change_terminal_or_original_binding(prepared, fault):
    path, proof = prepared_successor(prepared)
    preparation = proof['preparation']
    if fault == 'missing':
        preparation.pop('local_audio')
    elif fault == 'candidate':
        preparation['derived_manifest_sha256'] = '0' * 64
    elif fault == 'previous':
        preparation['local_audio']['snapshot']['previous_manifest_sha256'] = '0' * 64
    elif fault == 'receipt':
        preparation['local_audio']['snapshot']['receipt_sha256'] = '0' * 64
    elif fault == 'typed':
        preparation['native_additions'] = True
    else:
        preparation['unreviewed'] = 'extra field'
    proof['native_binding_sha256'] = hashlib.sha256(json_bytes(preparation)).hexdigest()
    path.write_bytes(json_bytes(proof))
    rehash_successor_control(prepared, path)
    with pytest.raises(ValueError):
        runtime.resolve_ffmpeg()


@pytest.mark.parametrize('fault', ['missing-proof', 'changed-proof', 'pending', 'legacy', 'missing-state'])
def test_successor_does_not_admit_missing_or_incomplete_control_state(prepared, fault):
    path, _ = prepared_successor(prepared)
    state_path = leases.owner_local_control(prepared.bundle) / leases.OWNER_STATE
    state = json.loads(state_path.read_bytes())
    if fault == 'missing-proof':
        path.unlink()
    elif fault == 'changed-proof':
        path.write_bytes(path.read_bytes() + b' ')
    elif fault == 'missing-state':
        state_path.unlink()
    else:
        if fault == 'pending':
            state['state'] = 'pending'
        else:
            state['schema'] = 1
            state.pop('audio_successor_sha256')
        state_path.write_bytes(json_bytes(state))
    with pytest.raises((ValueError, OSError)):
        runtime.resolve_ffmpeg()


@pytest.mark.parametrize('target', ['receipt', 'runtime'])
def test_successor_never_replaces_original_receipt_or_runtime_verification(prepared, target):
    prepared_successor(prepared)
    if target == 'receipt':
        prepared.receipt.write_bytes(prepared.receipt.read_bytes() + b' ')
    else:
        prepared.binary.write_bytes(prepared.binary.read_bytes() + b'changed')
    with pytest.raises(ValueError):
        runtime.resolve_ffmpeg()



def test_windows_path_case_keeps_exact_receipt_audio_selection(prepared, monkeypatch):
    # Model Windows path identity without changing the POSIX filesystem or
    # pathlib's platform class in this portable metadata test.
    windows_paths = SimpleNamespace(**(vars(os.path) | {'normcase': lambda value: str(value).casefold()}))
    monkeypatch.setattr(runtime, 'os', SimpleNamespace(**(vars(os) | {'path': windows_paths})))
    value = dict(prepared.value)
    for field in ('bundle', 'installed_python', 'audio_runtime', 'ffmpeg'):
        value[field] = value[field].upper()
    prepared.receipt.write_bytes(encoded(value))
    assert runtime.local_setup_ffmpeg() == prepared.binary
    captured = runtime.local_setup_audio_snapshot(prepared.bundle)
    assert captured is not None and captured['program'] == str(prepared.bundle).casefold()
    original = prepared.receipt.read_bytes()
    prepared_successor(prepared)
    assert runtime.local_setup_ffmpeg() == prepared.binary
    assert prepared.receipt.read_bytes() == original
