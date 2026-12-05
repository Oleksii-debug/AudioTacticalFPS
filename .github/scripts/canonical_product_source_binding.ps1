$binding = @'
import ast, copy, hashlib, json, os, pathlib, re, stat, subprocess, sys, tempfile

REPAIR = json.loads('{"schema":"resonance.finite-fixture-successor-controls/1","previous_owner":{"commit":"7acd8a97b8ca0a0e3fc51ca42e3be1c02c9eec6e","tree":"eaacdea9a1c146c7750df4200d652de81af2a355","parents":["81137205780ec6dd7892229c28b4eea633828b63"],"product_tree":"d9584b8065180bfd35eb04725257ea838eeece5c","checkout_depth":20},"source":{"commit":"db58e007d869b538fd4dddf417e0827fcbebc0c7","tree":"273e55018d053ae10ac26c25ffc3b43b22e11585","parents":["417864f6ea4e5a2dc679f05ca9179f45a6013211"],"product_tree":"d71a149db0e01ece5605de18e7f82e80e895a45d"},"source_chain":[{"commit":"3045a5d3964583ed96994a163cced76e5dca2d38","tree":"785d4f7476631f18c965d532f0593a0ca5ba1644","parents":["7acd8a97b8ca0a0e3fc51ca42e3be1c02c9eec6e"],"delta":{"carr-library/tests/audio/test_res03_receipt_provenance.py":{"before":"53d94caecb698b7c9ecf837f26acd55c84ebedbb","after":"1df484be6ecc3b74570355370dc36b63871883f8"}}},{"commit":"417864f6ea4e5a2dc679f05ca9179f45a6013211","tree":"0586c4135491287f9139d636db93de17bb223c19","parents":["3045a5d3964583ed96994a163cced76e5dca2d38"],"delta":{"carr-library/tests/packaging/test_ci_check.py":{"before":"6214737ae9a9ff3467203429e2d69c1d2a204884","after":"20f883b524dbdf9b3bcdede34c84f897a4723780"}}},{"commit":"db58e007d869b538fd4dddf417e0827fcbebc0c7","tree":"273e55018d053ae10ac26c25ffc3b43b22e11585","parents":["417864f6ea4e5a2dc679f05ca9179f45a6013211"],"delta":{"carr-library/tests/assistant/test_planning_runtime.py":{"before":"7d9e0be0ba56d6e57d5cd1c8cf4b76c47780e8d4","after":"03c504b11f7c4b410cbc5b21b2857db24c57143c"}}}],"source_delta":{"carr-library/tests/assistant/test_planning_runtime.py":{"before":"7d9e0be0ba56d6e57d5cd1c8cf4b76c47780e8d4","after":"03c504b11f7c4b410cbc5b21b2857db24c57143c"},"carr-library/tests/audio/test_res03_receipt_provenance.py":{"before":"53d94caecb698b7c9ecf837f26acd55c84ebedbb","after":"1df484be6ecc3b74570355370dc36b63871883f8"},"carr-library/tests/packaging/test_ci_check.py":{"before":"6214737ae9a9ff3467203429e2d69c1d2a204884","after":"20f883b524dbdf9b3bcdede34c84f897a4723780"}},"historical_source":"81137205780ec6dd7892229c28b4eea633828b63","historical_source_tree":"d9dcd37ef88e19251ae061fc8cf15ec47467ad1d","source_file_count":6025,"source_pin_count":2618,"checkout_depth":24,"old_control_blobs":{".github/scripts/canonical_product_source_binding.ps1":"bd91707ec7846700561793b6fcc0ac7855e024fb",".github/scripts/run_canonical_focused_cohort.py":"3c9d294f4ae371c1dbd2082d9cf2e0d1785032b5",".github/workflows/resonance-owner-install.yml":"0ef786e70f25f78083173453f9a0c4d47e217367"},"old_control_sha256":{".github/scripts/canonical_product_source_binding.ps1":"8749ea73f34bca11f7f6a8522bd086bd0c5fc249d85a3cb33b75314ef6a89d13",".github/scripts/run_canonical_focused_cohort.py":"382db5944b374cca4c2bc8d78da13b6bf718714712395ae46e2eecb4eaa2941d",".github/workflows/resonance-owner-install.yml":"bbd1586f2855747e60aa910cc7c20baf579bbf2d032b95a05fa185e6d5c31a0c"},"baseline_map_sha256":"a689eed98876b36441c3557cf1c0dedada795bbaaf16cc79440bc3cf72701377","source_map_sha256":"2e5e6d4f78450631dd4d1c44f085cfc2457c5a3423fb6ffbf2479fc06dc9e090","noncontrol_source_map_sha256":"c9d385fd5c53115351d2e502334acc7ed771b6fc7e978b55c2ef23e8ec02eeee"}')
BINDING_PATH = ".github/scripts/canonical_product_source_binding.ps1"
RUNNER_PATH = ".github/scripts/run_canonical_focused_cohort.py"
WORKFLOW_PATH = ".github/workflows/resonance-owner-install.yml"
CONTROL_PATHS = (BINDING_PATH, RUNNER_PATH, WORKFLOW_PATH)
project = pathlib.Path.cwd().resolve(strict=True)
root = project.parent
output = project / "owner-install-results"
output.mkdir(exist_ok=True)


def git_bytes(*arguments, cwd=root):
    return subprocess.check_output(["git", *arguments], cwd=cwd)


def git(*arguments, cwd=root):
    return git_bytes(*arguments, cwd=cwd).decode("utf-8").strip()


def tree(ref):
    result = {}
    for raw in git_bytes("ls-tree", "-r", "-z", ref).split(b"\0"):
        if not raw:
            continue
        metadata, name = raw.split(b"\t", 1)
        mode, kind, digest = metadata.decode("ascii").split(" ")
        name = name.decode("utf-8")
        assert mode == "100644" and kind == "blob" and name not in result, name
        assert re.fullmatch("[0-9a-f]{40}", digest)
        result[name] = digest
    return result


def blob(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=True,
        separators=(",", ":")).encode("ascii")).hexdigest()


def identity(info):
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns,
            info.st_ctime_ns, info.st_mode, info.st_nlink)


def path_matches_descriptor(path, path_info, descriptor_info):
    expected = list(identity(descriptor_info))
    if os.name == "nt" and path.suffix.lower() in (".exe", ".bat", ".cmd", ".com"):
        expected[5] |= 0o111
    return identity(path_info) == tuple(expected)


def source_bytes(path):
    before = path.lstat()
    assert stat.S_ISREG(before.st_mode) and before.st_nlink == 1
    assert not getattr(before, "st_file_attributes", 0) & 0x400
    assert 0 <= before.st_size <= 2 * 1024 * 1024, str(path)
    with path.open("rb", buffering=0) as stream:
        held = os.fstat(stream.fileno())
        assert path_matches_descriptor(path, before, held)
        raw = stream.read(2 * 1024 * 1024 + 1)
        assert len(raw) == before.st_size
        assert identity(os.fstat(stream.fileno())) == identity(held)
        assert identity(path.lstat()) == identity(before)
    return raw


def write_new(path, raw):
    assert len(raw) <= 2 * 1024 * 1024
    with path.open("xb", buffering=0) as stream:
        assert stream.write(raw) == len(raw)
        stream.flush()
        os.fsync(stream.fileno())
    assert source_bytes(path) == raw


def once(text, before, after):
    assert text.count(before) == 1, before
    return text.replace(before, after)


def replace_literal(text, name, value):
    rows = [n for n in ast.parse(text).body if isinstance(n, ast.Assign)
            and any(isinstance(t, ast.Name) and t.id == name for t in n.targets)]
    assert len(rows) == 1 and rows[0].lineno == rows[0].end_lineno
    lines = text.splitlines(keepends=True)
    lines[rows[0].lineno - 1] = name + " = " + repr(value) + "\n"
    return "".join(lines)


current = os.environ["GITHUB_SHA"]
source = REPAIR["source"]["commit"]
previous = REPAIR["previous_owner"]
assert re.fullmatch("[0-9a-f]{40}", current)
assert git("rev-parse", "HEAD") == current
assert git("show", "-s", "--format=%P", current).split() == [source]
assert git("rev-parse", previous["commit"] + "^{tree}") == previous["tree"]
assert git("show", "-s", "--format=%P", previous["commit"]).split() == previous["parents"]
assert git("rev-parse", previous["commit"] + ":carr-library") == previous["product_tree"]
baseline = tree(previous["commit"])
assert len(baseline) == REPAIR["source_file_count"]
assert digest([[p, baseline[p]] for p in sorted(baseline)]) == REPAIR["baseline_map_sha256"]
last = previous["commit"]
last_entries = baseline
for revision in REPAIR["source_chain"]:
    assert revision["parents"] == [last]
    assert git("show", "-s", "--format=%P", revision["commit"]).split() == [last]
    assert git("rev-parse", revision["commit"] + "^{tree}") == revision["tree"]
    entries = tree(revision["commit"])
    assert set(entries) == set(last_entries)
    changed = {p: {"before": last_entries[p], "after": entries[p]}
               for p in sorted(entries) if last_entries[p] != entries[p]}
    assert changed == revision["delta"]
    assert all(p.startswith("carr-library/tests/") and p.endswith(".py") for p in changed)
    last, last_entries = revision["commit"], entries
assert last == source
assert REPAIR["source_chain"][-1]["parents"] == REPAIR["source"]["parents"]
assert git("rev-parse", source + "^{tree}") == REPAIR["source"]["tree"]
assert git("rev-parse", source + ":carr-library") == REPAIR["source"]["product_tree"]
original = last_entries
assert digest([[p, original[p]] for p in sorted(original)]) == REPAIR["source_map_sha256"]
source_delta = {p: {"before": baseline[p], "after": original[p]}
                for p in sorted(original) if baseline[p] != original[p]}
assert source_delta == REPAIR["source_delta"]
assert {p: original[p] for p in CONTROL_PATHS} == REPAIR["old_control_blobs"]
actual = tree("HEAD")
assert len(actual) == len(original) == REPAIR["source_file_count"]
assert set(actual) == set(original)
assert {p for p in actual if actual[p] != original[p]} == set(CONTROL_PATHS)
unchanged = [[p, actual[p]] for p in sorted(actual) if p not in CONTROL_PATHS]
assert unchanged == [[p, original[p]] for p in sorted(original) if p not in CONTROL_PATHS]
assert digest(unchanged) == REPAIR["noncontrol_source_map_sha256"]
assert git("rev-parse", "HEAD:carr-library") == REPAIR["source"]["product_tree"]

old_controls = {p: git_bytes("show", previous["commit"] + ":" + p) for p in CONTROL_PATHS}
for name, raw in old_controls.items():
    assert blob(raw) == REPAIR["old_control_blobs"][name]
    assert hashlib.sha256(raw).hexdigest() == REPAIR["old_control_sha256"][name]
    assert git_bytes("show", source + ":" + name) == raw
old_workflow = old_controls[WORKFLOW_PATH].decode("utf-8")
workflow = source_bytes(root / WORKFLOW_PATH).decode("utf-8")
old_depth = "          fetch-depth: 20\n"
new_depth = "          fetch-depth: " + str(REPAIR["checkout_depth"]) + "\n"
assert REPAIR["checkout_depth"] == previous["checkout_depth"] + len(REPAIR["source_chain"]) + 1
assert workflow == once(old_workflow, old_depth, new_depth)
assert once(workflow, new_depth, old_depth) == old_workflow
assert sum(line.startswith("      - ") for line in workflow.splitlines()) == 23
for marker in (
    "    timeout-minutes: 240\n",
    "      - name: Qualify SAPI voice identity against real prepared Windows audio\n        timeout-minutes: 20\n",
    "      - name: Exercise installed native desktop and real local runtime with egress blocked\n        timeout-minutes: 90\n",
):
    assert workflow.count(marker) == old_workflow.count(marker) == 1

old_runner = old_controls[RUNNER_PATH].decode("utf-8")
runner = source_bytes(root / RUNNER_PATH).decode("utf-8")
expected_runner = replace_literal(old_runner, "PRODUCT", source)
expected_runner = replace_literal(expected_runner, "PRODUCT_TREE", REPAIR["source"]["tree"])
assert runner == expected_runner
restored_runner = replace_literal(runner, "PRODUCT", REPAIR["historical_source"])
restored_runner = replace_literal(restored_runner, "PRODUCT_TREE", REPAIR["historical_source_tree"])
assert restored_runner == old_runner
assert len(runner.encode("utf-8")) <= 128 * 1024
assert blob(source_bytes(root / BINDING_PATH)) == actual[BINDING_PATH]
assert not git("status", "--porcelain", "--untracked-files=no")

# Run the unchanged original binder on a real detached historical worktree.
# The historical child cannot alter this job's command files or current binding.
# Its old source receipt is retained as historical evidence only.
old_raw = old_controls[BINDING_PATH]
old_text = old_raw.decode("utf-8")
prefix = "$binding = @'\n"
suffix = "\n'@\n$binding | python -I -B -X utf8 -\nif ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }\n"
assert old_text.startswith(prefix) and old_text.endswith(suffix)
old_body = old_text[len(prefix):-len(suffix)]
assert old_body and old_body.encode("utf-8").startswith(b"import hashlib")
historical_raw = None
historical_log = None
with tempfile.TemporaryDirectory(prefix="rsh-", dir=os.environ.get("RUNNER_TEMP")) as owned:
    owned_root = pathlib.Path(owned).resolve(strict=True)
    worktree = owned_root / "r"
    private_commands = owned_root / "commands"
    private_commands.mkdir()
    environment = dict(os.environ)
    environment["GITHUB_SHA"] = previous["commit"]
    environment["GITHUB_WORKSPACE"] = str(worktree)
    environment["PYTHONDONTWRITEBYTECODE"] = "1"
    command_files = []
    for name in ("GITHUB_ENV", "GITHUB_OUTPUT", "GITHUB_PATH", "GITHUB_STEP_SUMMARY", "GITHUB_STATE"):
        private = private_commands / name
        private.touch(exist_ok=False)
        environment[name] = str(private)
        command_files.append(private)
    primary_error = None
    try:
        # --detach creates no branch and touches no active worktree.
        subprocess.run(["git", "worktree", "add", "--detach", str(worktree), previous["commit"]],
                       cwd=root, check=True, timeout=60, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        assert git("rev-parse", "HEAD", cwd=worktree) == previous["commit"]
        try:
            result = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", "-"],
                input=old_body.encode("utf-8"), cwd=worktree / "carr-library", env=environment,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=90)
        except subprocess.TimeoutExpired as error:
            partial = (error.stdout or b"") + b"\nHISTORICAL_STDERR\n" + (error.stderr or b"")
            write_new(output / "historical-7acd-binding-original.log", partial[:2 * 1024 * 1024])
            raise
        historical_log = result.stdout + b"\nHISTORICAL_STDERR\n" + result.stderr
        assert len(historical_log) <= 2 * 1024 * 1024
        write_new(output / "historical-7acd-binding-original.log", historical_log)
        assert result.returncode == 0, "Original historical binder failed; its log is retained"
        assert all(p.read_bytes() == b"" for p in command_files), "Historical command-file write refused"
        historical_raw = source_bytes(worktree / "carr-library/owner-install-results/focused-source-binding.json")
        assert not git("status", "--porcelain", "--untracked-files=no", cwd=worktree)
    except BaseException as error:
        primary_error = error
        raise
    finally:
        try:
            assert worktree.parent == owned_root and worktree.name == "r"
            registrations = git_bytes("worktree", "list", "--porcelain", "-z")
            registered = any(
                os.path.normcase(os.path.abspath(row[len(b"worktree "):].decode("utf-8")))
                == os.path.normcase(str(worktree))
                for row in registrations.split(b"\0") if row.startswith(b"worktree "))
            if registered:
                # Remove only this newly owned registration, including partial add.
                # No branch update, reset, force push, or global prune is performed.
                subprocess.run(["git", "worktree", "remove", "--force", str(worktree)],
                               cwd=root, check=True, timeout=60, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        except BaseException as cleanup_error:
            if primary_error is None:
                raise
            primary_error.add_note("Owned historical worktree cleanup also failed: " + repr(cleanup_error))
assert historical_raw is not None
write_new(output / "historical-7acd-focused-source-binding.json", historical_raw)
historical = json.loads(historical_raw)
assert historical["schema"] == "resonance.owner-focused-source/1"
assert historical["status"] == "SOURCE_BOUND"
assert historical["producer_commit"] == previous["commit"]
assert historical["producer_tree"] == previous["tree"]
assert historical["composed_parent"] == REPAIR["historical_source"]
assert historical["composed_tree"] == REPAIR["historical_source_tree"]
assert historical["focused_modules"] == 69 and historical["focused_expected_cases"] == 3441
assert historical["retained_owner_steps"] == 23
assert len(historical["source_pins"]) == REPAIR["source_pin_count"]

prefixes = ("carr-library/src/carr_library/", "carr-library/bootstrap/")
production = {p: actual[p] for p in actual if p.startswith(prefixes)}
assert production == {p: baseline[p] for p in baseline if p.startswith(prefixes)}
assert len(production) == historical["production_count"] == 566
assert sum(p.endswith(".py") for p in production) == historical["production_python_count"] == 491
product_files = {}
for path, expected in sorted(production.items()):
    raw = source_bytes(root / path)
    assert blob(raw) == expected
    product_files[path] = {"blob": expected, "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
assert product_files == historical["production_files"]
pin_prefixes = prefixes + ("carr-library/scripts/", "carr-library/tests/", "carr-library/packaging/")
pin_suffixes = (".py", ".json", ".lock", ".toml", ".in", ".c", ".h", ".rc", ".cmd", ".sql", ".txt")
pins = {p: actual[p] for p in actual if p in CONTROL_PATHS
        or p in ("carr-library/pyproject.toml", "carr-library/MANIFEST.in")
        or (p.startswith(pin_prefixes) and p.endswith(pin_suffixes))}
assert len(pins) == REPAIR["source_pin_count"] == 2618
pin_delta = {p: {"before": historical["source_pins"][p], "after": pins[p]}
             for p in sorted(pins) if pins[p] != historical["source_pins"][p]}
assert set(pin_delta) == set(CONTROL_PATHS) | set(REPAIR["source_delta"])
for path, expected in sorted(pins.items()):
    raw = source_bytes(root / path)
    assert blob(raw) == expected, path
    if path.endswith(".py"):
        compile(raw, path, "exec", dont_inherit=True)
assert git("rev-parse", "HEAD") == current
assert not git("status", "--porcelain", "--untracked-files=no")

# Preserve the old detailed history, but refresh every current identity and map.
# The 8113 collection is explicitly historical: no old execution is transferred.
record = copy.deepcopy(historical)
record.update({
    "producer_commit": current, "producer_tree": git("rev-parse", "HEAD^{tree}"),
    "producer_parents": [source], "composed_parent": source,
    "composed_tree": REPAIR["source"]["tree"], "source_parents": REPAIR["source"]["parents"],
    "product_tree": REPAIR["source"]["product_tree"],
    "previous_owner": previous, "current_control_predecessor": previous,
    "immediate_previous_owner": previous,
    "current_control_correction_delta": {p: {"before": original[p], "after": actual[p]} for p in CONTROL_PATHS},
    "current_source_correction_delta": source_delta,
    "current_source_chain": historical["current_source_chain"] + [previous] + REPAIR["source_chain"],
    "source_predecessor": REPAIR["source_chain"][-2],
    "source_collection": {
        "status": "HISTORICAL_ONLY_NOT_CURRENT_EXECUTION",
        "source": REPAIR["historical_source"], "source_tree": REPAIR["historical_source_tree"],
        "original_collection": historical["source_collection"],
        "current_full_collection": "NOT_CLAIMED_BY_BINDER",
    },
    "source_pins": pins, "production_files": product_files,
    "production_count": len(product_files), "production_python_count": 491,
    "installed_python_files": 489,
    "noncontrol_source_files": len(unchanged), "noncontrol_source_map_sha256": digest(unchanged),
    "owner_original_workflow": {
        "blob": original[WORKFLOW_PATH], "bytes": len(old_controls[WORKFLOW_PATH]),
        "sha256": hashlib.sha256(old_controls[WORKFLOW_PATH]).hexdigest(),
    },
    "owner_control_workflow": {
        "blob": actual[WORKFLOW_PATH], "bytes": len(workflow.encode("utf-8")),
        "sha256": hashlib.sha256(workflow.encode("utf-8")).hexdigest(),
    },
    "fixture_successor": {
        "schema": "resonance.finite-fixture-successor-binding/1",
        "source_chain": REPAIR["source_chain"], "source_delta": source_delta,
        "checkout_depth": REPAIR["checkout_depth"], "production_unchanged": True,
        "runner_inverse": "EXACT_EXCEPT_PRODUCT_AND_PRODUCT_TREE",
        "workflow_inverse": "EXACT_EXCEPT_FETCH_DEPTH_20_TO_24",
        "historical_original_binder_blob": REPAIR["old_control_blobs"][BINDING_PATH],
        "historical_original_binder_sha256": REPAIR["old_control_sha256"][BINDING_PATH],
        "historical_receipt_path": "historical-7acd-focused-source-binding.json",
        "historical_receipt_sha256": hashlib.sha256(historical_raw).hexdigest(),
        "historical_log_path": "historical-7acd-binding-original.log",
        "historical_log_sha256": hashlib.sha256(historical_log).hexdigest(),
        "historical_command_files": "PRIVATE_EMPTY_UNCHANGED",
        "historical_worktree": "OWNED_DETACHED_REMOVED",
        "historical_scope": "ORIGINAL_SOURCE_BINDING_ONLY_NO_RUNTIME_EXECUTION_TRANSFER",
    },
    "historical_execution": "NOT_TRANSFERRED", "current_native_execution": "NOT_RUN",
    "python": sys.version, "platform": sys.platform,
})
raw = (json.dumps(record, sort_keys=True, indent=2) + "\n").encode("utf-8")
write_new(output / "focused-source-binding.json", raw)
print(json.dumps({
    "schema": record["schema"], "status": record["status"],
    "producer_commit": current, "composed_parent": source,
    "production_files": len(product_files), "production_python_files": 491,
    "installed_python_files": 489, "source_pins": len(pins),
    "focused_modules": 69, "focused_cases": 3441, "owner_steps": 23,
    "current_native_execution": "NOT_RUN",
    "historical_receipt_sha256": hashlib.sha256(historical_raw).hexdigest(),
    "binding_bytes": len(raw), "binding_sha256": hashlib.sha256(raw).hexdigest(),
}, sort_keys=True))

'@
$binding | python -I -B -X utf8 -
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
