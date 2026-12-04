import hashlib, json, os, pathlib, runpy, shutil, subprocess
APP = "48f08eea2b57d42e83d45493fda24c9df9db3898"
TREE = "9cc9e4fdd5bf4fc45bc0c988042891531b76edeb"
PIN = "8e74ae23a7f299824dcee67c326580738be98651"
application = (pathlib.Path(os.environ["GITHUB_WORKSPACE"]) / "application").resolve(strict=True)
stage = pathlib.Path(os.environ["GEMMA_OWNER_STAGE"]).resolve(strict=True)
evidence = pathlib.Path(os.environ["GEMMA_OWNER_EVIDENCE"]).resolve(strict=True)
bundle = (stage / "core/prepared").resolve(strict=True)
original = json.loads((evidence / "core/source-wheel-before.json").read_bytes())
assert original["status"] == "PASS" and original["source_commit"] == APP and original["source_tree"] == TREE
wheel = (bundle / original["wheel_relative"]).resolve(strict=True)
assert wheel.is_relative_to(bundle)
verifier = application / "carr-library/packaging/source_wheel.py"
raw = verifier.read_bytes()
assert hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest() == PIN
git = pathlib.Path(shutil.which("git")).resolve(strict=True)
assert raw == subprocess.check_output([str(git), "--no-replace-objects", "-C", str(application),
    "show", APP + ":carr-library/packaging/source_wheel.py"], timeout=30)
proof = runpy.run_path(str(verifier), run_name="_gemma4_host_wheel_handoff_proof")["verify_application_wheel"](wheel, application, APP)
assert proof["source_commit"] == APP and proof["source_tree"] == TREE
assert proof["required_runtime_files"] == 475 and proof["payload_files"] == 547
assert all(original[name] == value for name, value in proof.items())
assert verifier.read_bytes() == raw
target = evidence / "core/windows-application-wheel-source-proof.json"
body = (json.dumps(proof, sort_keys=True, indent=2) + "\n").encode("utf-8")
with target.open("xb") as stream:
    stream.write(body)
    stream.flush()
    os.fsync(stream.fileno())
assert target.read_bytes() == body
digest = hashlib.sha256(body).hexdigest()
with pathlib.Path(os.environ["GITHUB_ENV"]).open("a", encoding="utf-8", newline="\n") as stream:
    stream.write("GEMMA_WHEEL_SOURCE_SHA256=" + digest + "\n")
print("WINDOWS_APPLICATION_WHEEL_FRESH_HOST_PROOF " + json.dumps({"sha256": digest, "proof": proof}, sort_keys=True))
