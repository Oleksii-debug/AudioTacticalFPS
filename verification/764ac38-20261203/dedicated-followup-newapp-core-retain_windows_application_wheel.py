import hashlib, importlib.util, json, os, pathlib, shutil, sys
from types import SimpleNamespace
APP = "016373a0dbb7270d5f2da8ba45112a91b4d784fa"
TREE = "a3f2de3c828f153484be9fb28efb37d6c1051203"
PIN = "616f06032d08fc65b543ac1f5ddf569210171f37"
NAME = "universal_research_library-0.2.0.dev3-py3-none-any.whl"
RECEIPT = "Resonance-WindowsApplicationWheel-016373a0dbb7.json"
qualification = pathlib.Path.cwd().resolve(strict=True)
application = (pathlib.Path(os.environ["GITHUB_WORKSPACE"]) / "application").resolve(strict=True)
stage = pathlib.Path(os.environ["CORE_ADMISSION_STAGE"]).resolve(strict=True)
evidence = pathlib.Path(os.environ["CORE_ADMISSION_EVIDENCE"]).resolve(strict=True)
bundle = (stage / "core/prepared").resolve(strict=True)
proof_path = (evidence / "core/source-wheel-before.json").resolve(strict=True)
helper_path = qualification / "carr-library/scripts/qualification/application/installed_core_identity.py"
helper_raw = helper_path.read_bytes()
assert hashlib.sha1(b"blob " + str(len(helper_raw)).encode("ascii") + b"\0" + helper_raw).hexdigest() == PIN
spec = importlib.util.spec_from_file_location("_application_current_core_wheel_handoff", helper_path)
admission = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = admission
spec.loader.exec_module(admission)
args = SimpleNamespace(source_root=application / "carr-library", qualification_root=qualification,
    qualification_commit=os.environ["GITHUB_SHA"], bundle=bundle,
    source_proof=proof_path, source_proof_sha256=hashlib.sha256(proof_path.read_bytes()).hexdigest())
before = admission.installed_identity(args)
assert before["commit"] == APP and before["tree"] == TREE
augmented = json.loads(proof_path.read_bytes())
wheel = (bundle / augmented["wheel_relative"]).resolve(strict=True)
assert wheel.is_relative_to(bundle) and wheel.name == NAME
source_verifier = application / "carr-library/packaging/source_wheel.py"
source_raw = admission.committed(application, APP, "carr-library/packaging/source_wheel.py")
assert source_verifier.read_bytes() == source_raw
fresh_path = (evidence / "core/windows-application-wheel-source-proof.json").resolve(strict=True)
fresh_raw = fresh_path.read_bytes()
assert 0 < len(fresh_raw) <= 8 * 1024**2
assert hashlib.sha256(fresh_raw).hexdigest() == os.environ["CORE_WHEEL_SOURCE_SHA256"]
source_proof = json.loads(fresh_raw)
assert set(source_proof) == {"source_commit", "source_tree", "wheel_sha256", "project_name",
                             "project_version", "payload_files", "required_runtime_files"}
assert all(augmented[name] == value for name, value in source_proof.items())
assert source_proof["source_commit"] == APP and source_proof["source_tree"] == TREE
assert source_proof["required_runtime_files"] == 475 and source_proof["payload_files"] == 547
assert before["installed_python_files"] == 475 and before["wheel_archive_members"] == 564
assert before["installed_wheel_members"] == 563
assert source_proof["wheel_sha256"] == before["wheel_sha256"] == augmented["wheel_sha256"]
expected_bytes = wheel.stat().st_size
assert 0 < expected_bytes <= 8 * 1024**2
destination = stage / "private-windows-application-wheel"
assert not os.path.lexists(destination)
assert not destination.is_relative_to(bundle) and not bundle.is_relative_to(destination)
assert shutil.disk_usage(stage).free >= expected_bytes + 32 * 1024**2
destination.mkdir()
from carr_library.audio.jobs import verified_reader
from carr_library.installation_lease import plain
info = plain(wheel)
assert info.st_size == expected_bytes
target = destination / NAME
checksum, count = hashlib.sha256(), 0
with verified_reader(wheel) as original, target.open("xb") as output:
    while block := original.read(1024**2):
        count += len(block)
        assert count <= expected_bytes
        checksum.update(block)
        output.write(block)
    output.flush()
    os.fsync(output.fileno())
assert count == expected_bytes and checksum.hexdigest() == source_proof["wheel_sha256"]
assert admission.digest(target) == source_proof["wheel_sha256"] and plain(target).st_size == count
assert admission.installed_identity(args) == before and helper_path.read_bytes() == helper_raw
assert source_verifier.read_bytes() == source_raw and fresh_path.read_bytes() == fresh_raw
record = {
    "schema": "resonance-qualified-windows-application-wheel/1", "status": "PASS",
    "application_commit": APP, "application_tree": TREE,
    "wheel": {"name": NAME, "bytes": count, "sha256": checksum.hexdigest()},
    "source_proof": source_proof, "source_proof_file_sha256": hashlib.sha256(fresh_raw).hexdigest(),
    "installed_identity": before,
    "qualification_commit": os.environ["GITHUB_SHA"],
    "qualification_run": int(os.environ["GITHUB_RUN_ID"]),
    "qualification_job": os.environ["GITHUB_JOB"],
    "stage": "INSTALLED_CORE_SOURCE_IDENTITY_PASS",
    "translation_acceptance": "PENDING_NATIVE_FULL_CORPUS_AND_SEMANTIC_REVIEW",
    "whole_installed_identity_before_after_equal": True,
    "build_tools": {"setuptools": "84.2.1", "wheel": "0.48.0", "core_dependency_lock": "windows-cp311.lock"},
}
def write_new(path, raw):
    assert not os.path.lexists(path) and len(raw) <= 8 * 1024**2
    with path.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
def encoded(value):
    return (json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True, indent=2) + "\n").encode("utf-8")
raw = encoded(record)
write_new(destination / RECEIPT, raw)
assert (destination / RECEIPT).read_bytes() == raw
files = [
    {"file": NAME, "name": NAME, "bytes": count, "sha256": checksum.hexdigest()},
    {"file": RECEIPT, "name": RECEIPT, "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()},
]
assert {path.name for path in destination.iterdir()} == {NAME, RECEIPT}
write_new(destination / "private-handoff-manifest.json", encoded({"schema": 1, "application_commit": APP, "files": files}))
write_new(evidence / "windows-application-wheel-handoff.json", raw)
print("WINDOWS_APPLICATION_WHEEL_HANDOFF " + json.dumps(record, ensure_ascii=True, sort_keys=True))
