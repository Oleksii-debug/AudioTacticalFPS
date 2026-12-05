import ast, hashlib, json, os, runpy, subprocess, sys
from pathlib import Path
from types import SimpleNamespace
root = Path.cwd()
out = root / "finalizer-source-evidence"
app = "016373a0dbb7270d5f2da8ba45112a91b4d784fa"
tree = "a3f2de3c828f153484be9fb28efb37d6c1051203"
driver = "6556e370c7b179161148c03ee74c375ccdf99be5"
driver_tree = "9e9e9ff2c419461e5584fe6059311dcd2d69f464"
expected = {
    "carr-library/scripts/finalize_successor_setup.py": "ac54f30038205728b511ef233516bc696bb09a20",
    "carr-library/tests/packaging/test_successor_setup_finalization.py": "c0239c5c55be96527416eef1e33744bdbcbd34ab",
    "carr-library/scripts/read_successor_setup_finalization_inputs.py": "c076c08ade8a123759138534e7339348abc760ec",
    "carr-library/tests/packaging/test_successor_setup_finalization_inputs.py": "79c623092fb20db4b56b0678c62023f075e74cb7",
    "carr-library/scripts/rebuild_standard_setup_progress.py": "e837a7dca757d700f2fdc89c2efb57c40b230805",
    "carr-library/packaging/final-setup-evidence/START_SETUP_UK.base.txt": "126b0d92474aa41a2740fda070caee1cd86504f0",
    "carr-library/packaging/final-setup-evidence/native36-index.json": "42831df411e13a59d75d7fe8d4133d4703a91c6e",
    "carr-library/packaging/final-setup-evidence/native36/part-000.txt": "95b76afb17fcde4a3e4eae4d49f79e8c48344425",
    "carr-library/packaging/final-setup-evidence/native36/part-001.txt": "6a3e20a16387ead4fe5f8ea588acaf606d507aa8",
    "carr-library/packaging/final-setup-evidence/native36/part-002.txt": "32d996ecb84fb132b4716131c98d146b37564f20",
    "carr-library/packaging/final-setup-evidence/native36/part-003.txt": "715c69b14efc2e8f10a56b635440702961ea4931",
    "carr-library/packaging/final-setup-evidence/native36/part-004.txt": "a34a539ee50de0be8823239ed4a697692c06a51c",
    "carr-library/packaging/final-setup-evidence/native36/part-005.txt": "9110c7bd4d5a3721950594ad9ee6bb5a64d267df",
    "carr-library/packaging/final-setup-evidence/native36/part-006.txt": "88c7e5d9873b92b789a4ffc8b8d31bf192f8586a",
    "carr-library/packaging/final-setup-evidence/native36/part-007.txt": "be589096ed0fda567a2429f9b1bc89ca70918a26",
    "carr-library/packaging/final-setup-evidence/native36/part-008.txt": "6f64c5032d7dfc3efa34adf5c7c53bab6dfcb1a8",
    "carr-library/packaging/final-setup-evidence/native36/part-009.txt": "48fdc025965ee901e44e704bb0435d4ba0ac9167",
    "carr-library/packaging/final-setup-evidence/native36/part-010.txt": "24afdf1ddb2e6b5b2590f444e8fd96daca23b2e0",
    "carr-library/packaging/final-setup-evidence/native36/part-011.txt": "36b66c9d9ee06b9e503084e793691db39eb26f22",
    "carr-library/packaging/final-setup-evidence/native36/part-012.txt": "b01232ff150e46d79672d9385456d02a7fd8a114",
}
frozen = {
    "carr-library/scripts/windows_setup_nvda_smoke.py": "25f00c2d30a803b92e562665a1107367588fbb47",
    "carr-library/scripts/qualify_setup_nvda_installed_identity.py": "09f5183b17831999103db472617bca8ebb149a7d",
    "carr-library/scripts/rebuild_application_successor_setup.py": "bf1d803900648938926a53467e1b1fee755580f5",
    "carr-library/scripts/read_successor_setup_owner_assets.py": "7efefa20b00a6ffce1f85230eaf4adeec84ede36",
    "carr-library/scripts/read_setup_asset_bytes.py": "267df4222b79fc6e9e975a62bb308dc1348e3445",
    "carr-library/scripts/publish_owner_draft.py": "7abbd74f15771e593894add35c5b6873ea5d23b0",
    "carr-library/scripts/observe_owner_publisher.py": "2b42f92e6ce47808215ae489dc9aacddb8a35f2e",
    "carr-library/scripts/wait_owner_publisher.py": "f1bb4ff8b29dcf924e2ffb1d7127102037ca64cf",
    "carr-library/packaging/successor-setup-nvda-owner-inputs.json": "1d49b650b129946041f3ee7607eb57edf30ab382",
    "carr-library/scripts/qualification/setup_nvda_window_capture.py": "20733328fb80a8e8b2cff86b55e74c390aeaaedf",
    "carr-library/scripts/qualification/setup_nvda_speech_spy.py": "994865f480671d1037ff8e2526063e5df74592a3",
    "carr-library/scripts/qualification/COPYING": "014d8f7e9f95474cfa4e2705dee0486acf262700",
}
workflow = ".github/workflows/resonance-successor-setup-finalizer-source.yml"
def git(repository, *args):
    value = subprocess.check_output(["git", "--no-replace-objects", "-C",
        str(repository), *args], timeout=30)
    assert len(value) <= 4 * 1024**2
    return value.decode("utf-8").strip()
head = git(root, "rev-parse", "HEAD")
assert head == os.environ["GITHUB_SHA"]
parent = "ba7d1f056e747907f6c1207ca61103910a2c75e0"
assert git(root, "rev-parse", "HEAD^") == parent
assert git(root, "rev-parse", "HEAD^^{tree}") == "2d54abc499848ecd2b72f89c569453dead28dc7c"
assert not git(root, "diff", "--name-only", "HEAD", "--")
changed = git(root, "diff", "--name-status", parent, head, "--").splitlines()
assert set(changed) == {"A\t" + name for name in [*expected, workflow]}, changed
all_pins = {**expected, **frozen, workflow: git(root, "rev-parse", head + ":" + workflow)}
def snapshot():
    records = {}
    for name, identity in all_pins.items():
        raw = (root / name).read_bytes()
        assert hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest() == identity
        assert git(root, "rev-parse", head + ":" + name) == identity
        if name.endswith(".py"):
            ast.parse(raw.decode("utf-8"), filename=name, feature_version=(3, 11))
            compile(raw.decode("utf-8"), name, "exec")
        records[name] = {"git_blob": identity, "bytes": len(raw),
                         "sha256": hashlib.sha256(raw).hexdigest()}
    return records
before = snapshot()
assert len(expected) == 20 and len(frozen) == 12 and len(all_pins) == 33
args = SimpleNamespace(source_root=root.parent / "application/carr-library",
    successor_root=root.parent / "successor", qualification_root=root,
    qualification_commit=head)
assert git(args.source_root.parent, "rev-parse", "HEAD") == driver
assert git(args.source_root.parent, "rev-parse", "HEAD^{tree}") == driver_tree
assert not git(args.source_root.parent, "diff", "--name-only", "HEAD", "--")
helper = runpy.run_path(str(root / "carr-library/scripts/windows_setup_nvda_smoke.py"),
                        run_name="_successor_nvda_source_admission")
shared = runpy.run_path(str(root / helper["ADMISSION"]),
                        run_name="_successor_nvda_original_driver_admission")
shared["source_identity"](args)
_, checked_sources = helper["successor_tools"](args, shared)
assert len(checked_sources["target_sources"]) == 651
assert helper["SUCCESSOR_BUILD"]["commit"] == "0a11ef212be7a6f93ca5e236248fd6a2d869ea69"
assert helper["SUCCESSOR_BUILD"]["tree"] == "8e0d0423baf5a427a4027c07580a66e92628c169"
finalizer = runpy.run_path(str(root / "carr-library/scripts/finalize_successor_setup.py"),
                          run_name="_finalizer_source_admission")
assert finalizer["ACCEPTANCE_BLOB"] == "@@ACCEPTED_MADLAD7_V2_AUTHORITY_BLOB@@"
assert not (root / finalizer["ACCEPTANCE"]).exists()
assert finalizer["NATIVE_INDEX_BLOB"] == "42831df411e13a59d75d7fe8d4133d4703a91c6e"
assert not os.environ.get("GH_TOKEN") and not os.environ.get("GITHUB_TOKEN")
modules = [
    ("carr-library/tests/packaging/test_successor_setup_finalization.py", 8),
    ("carr-library/tests/packaging/test_successor_setup_finalization_inputs.py", 4),
]
report = {"schema": "resonance-successor-setup-finalizer-source12/2", "status": "FAIL",
    "application_commit": app, "application_tree": tree,
    "driver_commit": driver, "driver_tree": driver_tree,
    "qualification_commit": head, "qualification_tree": git(root, "rev-parse", "HEAD^{tree}"),
    "python": sys.version, "source_before": before, "checked_target_sources": checked_sources,
    "contracts": [], "actual_build_authority": "PRESERVED_ACTUAL_SUCCESS",
    "translation_acceptance_authority": "UNBOUND", "private_assets": "NOT_ACQUIRED",
    "native_execution": "NOT_RUN", "model_acquisition": "NOT_RUN", "human_acceptance": "NOT_RUN",
    "old_source140": "PRESERVED_ORIGINAL_PASS_NOT_RERUN",
    "unchanged_historical75": "PRESERVED_ORIGINAL_PASS_NOT_RERUN",
    "current_source65": "PRESERVED_COMPLETE_ORIGINAL_PASS_NOT_RERUN",
    "original_native36": "COMPLETE_ORIGINAL_DATA_ONLY_REPLAY"}
child = r'''
import json, runpy, sys, types, unittest
namespace = runpy.run_path(sys.argv[1], run_name="_successor_nvda_contract_module")
suite = unittest.defaultTestLoader.loadTestsFromModule(types.SimpleNamespace(**namespace))
expected = int(sys.argv[2])
assert suite.countTestCases() == expected
result = unittest.TextTestRunner(verbosity=2).run(suite)
value = {"run": result.testsRun, "failed": len(result.failures), "errors": len(result.errors),
         "skipped": len(result.skipped), "expected_failures": len(result.expectedFailures),
         "unexpected_successes": len(result.unexpectedSuccesses)}
print("SUCCESSOR_NVDA_CONTRACT_RESULT " + json.dumps(value, sort_keys=True), flush=True)
raise SystemExit(0 if result.wasSuccessful() and result.testsRun == expected
    and not result.skipped and not result.expectedFailures else 1)
'''
error = None
try:
    for relative, count in modules:
        path = out / (Path(relative).stem + ".log")
        with path.open("xb") as stream:
            result = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", "-c",
                child, str(root / relative), str(count)], cwd=root,
                stdout=stream, stderr=subprocess.STDOUT, timeout=180)
        raw = path.read_bytes()
        assert len(raw) <= 2 * 1024**2
        prefix = "SUCCESSOR_NVDA_CONTRACT_RESULT "
        values = [json.loads(line[len(prefix):]) for line in raw.decode("utf-8").splitlines()
                  if line.startswith(prefix)]
        assert len(values) == 1
        row = values[0]
        report["contracts"].append({"module": relative, **row, "returncode": result.returncode,
            "log_sha256": hashlib.sha256(raw).hexdigest(), "complete_output": raw.decode("utf-8")})
        assert result.returncode == 0 and row == {"run": count, "failed": 0, "errors": 0,
            "skipped": 0, "expected_failures": 0, "unexpected_successes": 0}
    assert sum(row["run"] for row in report["contracts"]) == 12
    report["status"] = "PASS"
except BaseException as problem:
    error = problem
    report["error_type"] = type(problem).__name__
finally:
    try:
        after = snapshot()
        _, sources_after = helper["successor_tools"](args, shared)
        assert after == before and sources_after == checked_sources
        shared["source_identity"](args)
        assert not git(root, "diff", "--name-only", "HEAD", "--")
        report["source_after"] = after
        report["source_unchanged"] = True
    except BaseException as problem:
        report["status"] = "FAIL"
        report["source_unchanged"] = False
        if error is None: error = problem
    text = json.dumps(report, ensure_ascii=True, indent=2, sort_keys=True, allow_nan=False)
    (out / "result.json").write_text(text + "\n", encoding="utf-8")
    safe = text.replace("#", "\\u0023").replace("::", "\\u003a\\u003a")
    assert json.loads(safe) == report and len(safe.encode("ascii")) <= 8 * 1024**2
    print(safe, flush=True)
if error is not None: raise error
