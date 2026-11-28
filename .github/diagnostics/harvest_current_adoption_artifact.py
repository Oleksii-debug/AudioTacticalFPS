"""Read one fixed failed adoption artifact; never extract or execute its members."""
from contextlib import contextmanager
from hashlib import sha1, sha256
import io
import json
import re
import math
import os
from pathlib import Path, PurePosixPath
import stat
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile

REPOSITORY = "Oleksii-debug/AudioTacticalFPS"
TARGET = "910bff9d5f8b5804056c3211605fa499cc510748"
SELECTION_PATH = ".github/diagnostics/current_adoption_artifact.json"
SELECTION_BLOB = "6cc1b59f22cd180b619304f4912a12bcd65fc202"
MIB = 1024**2
MAX_ZIP = 4*MIB
MAX_EXPANDED = 16*MIB
MAX_MEMBER = 4*MIB
MAX_JSON = 2*MIB
MAX_ENTRIES = 256
MAX_TEXT = 256*1024
MAX_SELECTED = 8*MIB
MAX_PRINTED = 256*1024
MAX_ARTIFACT_PRINT = 60*1024
DEADLINE = time.monotonic() + 360
API = "https://api.github.com"

def require(value, message):
    if not value:
        raise AssertionError(message)

def check():
    if time.monotonic() >= DEADLINE:
        raise TimeoutError("The bounded read-only evidence extraction expired.")

def no_duplicates(pairs):
    value = {}
    for key, item in pairs:
        if key in value:
            raise ValueError("Duplicate JSON object key.")
        value[key] = item
    return value

def decode(raw):
    require(len(raw) <= MAX_JSON, "Selected JSON exceeds its bound.")
    def bad_constant(value):
        raise ValueError("Nonfinite JSON constant.")
    value = json.loads(raw, object_pairs_hook=no_duplicates, parse_constant=bad_constant)
    pending, count = [(value, 0)], 0
    while pending:
        item, depth = pending.pop()
        count += 1
        require(count <= 1_000_000 and depth <= 64, "Selected JSON structure exceeds its bound.")
        if isinstance(item, dict):
            pending.extend((v, depth + 1) for v in item.values())
        elif isinstance(item, list):
            pending.extend((v, depth + 1) for v in item)
        elif isinstance(item, float):
            require(math.isfinite(item), "Nonfinite JSON value.")
        elif isinstance(item, str):
            require(len(item) <= MAX_JSON, "JSON string exceeds its bound.")
    return value

def local_bytes(path, maximum=MAX_JSON):
    before = path.lstat()
    require(stat.S_ISREG(before.st_mode) and before.st_nlink == 1
            and not getattr(before, "st_file_attributes", 0) & 0x400
            and before.st_size <= maximum, "A local proof file is not bounded and ordinary.")
    with path.open("rb") as stream:
        raw = stream.read(maximum + 1)
    after = path.lstat()
    stamp = lambda s: (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns)
    require(stamp(before) == stamp(after) and len(raw) == before.st_size,
            "A local proof file changed during capture.")
    return raw

def git(*args):
    check()
    result = subprocess.run(["git", *args], check=True, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, timeout=30)
    require(len(result.stdout) <= 2*MIB, "Git metadata exceeds its bound.")
    return result.stdout

def git_blob(raw):
    return sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, file, code, message, headers, newurl):
        return None

def request(path):
    check()
    require(path.startswith("/repos/" + REPOSITORY + "/"), "Unexpected API resource.")
    headers = {"Accept": "application/vnd.github+json",
               "X-GitHub-Api-Version": "2022-11-28",
               "Authorization": "Bearer " + os.environ["CARR_ARTIFACT_TOKEN"]}
    return urllib.request.Request(API + path, headers=headers)

def api(path):
    try:
        with urllib.request.build_opener(NoRedirect).open(request(path), timeout=30) as response:
            raw = response.read(MAX_JSON + 1)
    except urllib.error.HTTPError as error:
        raise RuntimeError("GitHub metadata request failed with status " + str(error.code)) from None
    return decode(raw)

@contextmanager
def archive(item):
    # Never carry the GitHub Authorization header to the signed artifact host.
    try:
        response = urllib.request.build_opener(NoRedirect).open(
            request("/repos/" + REPOSITORY + "/actions/artifacts/" + str(item["artifact_id"]) + "/zip"),
            timeout=30)
    except urllib.error.HTTPError as error:
        require(error.code == 302, "Artifact API did not issue the expected signed redirect.")
        location = error.headers.get("Location", "")
        error.close()
    else:
        response.close()
        raise AssertionError("Artifact API did not issue a signed redirect.")
    parsed = urllib.parse.urlsplit(location)
    require(parsed.scheme == "https" and parsed.username is None and parsed.password is None
            and parsed.port in (None, 443) and parsed.hostname
            and (parsed.hostname.endswith(".blob.core.windows.net")
                 or parsed.hostname.endswith(".actions.githubusercontent.com")),
            "Artifact redirect host is outside the bounded download policy.")
    with tempfile.TemporaryFile("w+b") as output:
        size, digest = 0, sha256()
        try:
            with urllib.request.build_opener(NoRedirect).open(
                    urllib.request.Request(location), timeout=30) as response:
                require(response.status == 200, "Signed artifact download was not successful.")
                while True:
                    check()
                    chunk = response.read(64*1024)
                    if not chunk:
                        break
                    size += len(chunk)
                    require(size <= item["size_in_bytes"] <= MAX_ZIP,
                            "Artifact exceeds its fixed compressed size.")
                    output.write(chunk)
                    digest.update(chunk)
        except urllib.error.HTTPError as error:
            raise RuntimeError("Signed artifact request failed with status " + str(error.code)) from None
        require(size == item["size_in_bytes"] and digest.hexdigest() == item["sha256"],
                "Downloaded artifact size or SHA256 differs from the pinned receipt.")
        output.seek(0)
        with zipfile.ZipFile(output) as zipped:
            infos = zipped.infolist()
            require(len(infos) <= MAX_ENTRIES, "Artifact member count exceeds its bound.")
            expanded, seen = 0, set()
            for info in infos:
                check()
                name = info.filename
                path = PurePosixPath(name)
                require(name and "\\" not in name and "\0" not in name
                        and not path.is_absolute() and ".." not in path.parts
                        and name == path.as_posix() + ("/" if info.is_dir() else "") and name not in seen,
                        "Artifact contains an ambiguous member path.")
                seen.add(name)
                mode = (info.external_attr >> 16) & 0xffff
                require(stat.S_IFMT(mode) in (0, stat.S_IFREG, stat.S_IFDIR)
                        and not info.flag_bits & 1
                        and info.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                        and 0 <= info.file_size <= MAX_MEMBER
                        and 0 <= info.compress_size <= MAX_ZIP,
                        "Artifact member type or declared size is unsupported.")
                expanded += info.file_size
                require(expanded <= MAX_EXPANDED, "Artifact expanded size exceeds its bound.")
            yield zipped, expanded

def output(directory, name, value):
    raw = json.dumps(value, ensure_ascii=True, allow_nan=False, sort_keys=True).encode("ascii")
    require(len(raw) <= 4*MIB, "Diagnostic output exceeds its bound.")
    with (directory / name).open("xb") as stream:
        stream.write(raw)
    return raw


def encoded(value):
    return json.dumps(value, ensure_ascii=True, allow_nan=False, sort_keys=True).encode("ascii")


def log_summary(raw, expected):
    value = raw.decode("utf-8-sig", errors="strict")
    lines = re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", value).splitlines()
    records, terminal, failed_cases = [], [], []
    for number, line in enumerate(lines, 1):
        check()
        matched = re.fullmatch(r"(PASS|FAIL): (tests/\S+\.py): (.*)", line)
        if matched:
            outcome, path, detail = matched.groups()
            require(len(path) <= 512 and len(records) < 128, "Suite report exceeds its fixed bound.")
            counts = re.search(r"junit_passed=(\d+), failed=(\d+), skipped=(\d+), pytest_exit=(-?\d+)", detail)
            row = dict(path=path, outcome=outcome, line=number, detail=detail[:512],
                       detail_truncated=len(detail) > 512)
            if counts:
                row.update(dict(zip(("passed", "failed", "skipped", "pytest_exit"),
                                    map(int, counts.groups()))))
            records.append(row)
        if line.startswith("Required suites complete:"):
            require(len(terminal) < 16, "Too many suite completion reports.")
            terminal.append(dict(line=number, text=line[:1024], truncated=len(line) > 1024))
        if line.startswith(("FAILED tests/", "ERROR tests/")):
            failed_cases.append(dict(line=number, text=line[:1024], truncated=len(line) > 1024))
    paths = [row["path"] for row in records]
    counted = [row for row in records if "passed" in row]
    totals = {key: sum(row[key] for row in counted) for key in ("passed", "failed", "skipped")}
    anchors = [index for index, line in enumerate(lines)
               if line.startswith(("E ", "FAILED tests/", "ERROR tests/", "Traceback "))
               or re.fullmatch(r"_{2,}.*_{2,}", line)
               or " short test summary info " in line]
    wanted = set()
    for index in anchors:
        wanted.update(range(max(0, index - 6), min(len(lines), index + 15)))
    details, used, omitted = [], 0, 0
    for index in sorted(wanted):
        line = lines[index]
        entry = dict(line=index + 1, text=line[:2048], truncated=len(line) > 2048)
        cost = len(encoded(entry))
        if used + cost <= 24*1024:
            details.append(entry)
            used += cost
        else:
            omitted += 1
    tail, used_tail = [], 0
    for index in range(len(lines) - 1, max(-1, len(lines) - 81), -1):
        line = lines[index]
        entry = dict(line=index + 1, text=line[:1024], truncated=len(line) > 1024)
        cost = len(encoded(entry))
        if used_tail + cost > 8*1024:
            break
        tail.append(entry)
        used_tail += cost
    tail.reverse()
    return dict(bytes=len(raw), sha256=sha256(raw).hexdigest(), line_count=len(lines),
        expected_suites=expected, reported_suites=records, suite_completion=terminal,
        reported_totals=totals, all_reported_suites_have_counts=len(counted) == len(records),
        exact_expected_suite_coverage=len(paths) == len(set(paths)) and set(paths) == set(expected),
        missing_suites=sorted(set(expected) - set(paths)),
        unexpected_suites=sorted(set(paths) - set(expected)),
        failed_cases=failed_cases[:128], omitted_failed_case_lines=max(0, len(failed_cases) - 128),
        failure_details=details, omitted_failure_detail_lines=omitted, tail=tail,
        interpretation="Saved reporter observations only; original job remains FAILURE.")


def proof_summary(read, resolve, mode, profile, helper_raw):
    values, members, issues = {}, {}, []
    for phase in ("before", "after"):
        logical = mode + "-" + phase + ".json"
        name = resolve(logical, required=False)
        if name is None:
            issues.append("missing-" + phase)
            continue
        raw = read(name, MAX_JSON)
        members[phase] = dict(name=name, bytes=len(raw), sha256=sha256(raw).hexdigest())
        try:
            value = decode(raw)
            require(type(value) is dict and value.get("schema") == profile["proof_schema"]
                    and value.get("head") == profile["head"] and value.get("mode") == mode,
                    "Proof envelope differs from the selected original head.")
            require(value.get("helper_sha256") == sha256(helper_raw).hexdigest(),
                    "Proof helper digest differs from the committed original helper.")
            require(type(value.get("packages")) is dict
                    and set(value["packages"]) == {"carr_library", "bootstrap"}
                    and all(type(rows) is dict for rows in value["packages"].values())
                    and type(value.get("source")) is dict
                    and type(value.get("selected_files")) is dict
                    and type(value.get("installed_dist_info")) is dict
                    and set(value["selected_files"]) == set(profile["selected_files"]),
                    "Proof inventory shape differs from the actual original workflow.")
            for rows in [value["source"], value["selected_files"], value["installed_dist_info"],
                         *value["packages"].values()]:
                require(0 < len(rows) <= 5000 and
                        all(type(key) is str and len(key) <= 1024 and type(digest) is str
                            and re.fullmatch(r"[0-9a-f]{64}", digest)
                            for key, digest in rows.items()),
                        "Proof inventory is not a bounded digest map.")
            require(value["selected_files"] == {
                path: value["packages"]["carr_library"][path] for path in profile["selected_files"]},
                "Selected package identities disagree.")
            values[phase] = value
            members[phase].update(
                head=value["head"], mode=value["mode"], source_files=len(value["source"]),
                selected_files=len(value["selected_files"]),
                package_entries=sum(len(rows) for rows in value["packages"].values()),
                package_python_files=sum(path.endswith(".py") for rows in value["packages"].values()
                                         for path in rows),
                dist_info_files=len(value["installed_dist_info"]),
                inventory_sha256=sha256(encoded(value["packages"])).hexdigest(),
                helper_sha256=value["helper_sha256"])
        except (AssertionError, ValueError, KeyError, TypeError) as error:
            issues.append("invalid-" + phase + "-" + type(error).__name__)
    equal = set(values) == {"before", "after"} and values["before"] == values["after"]
    if len(values) == 2 and not equal:
        issues.append("before-after-differ")
    return dict(status="PASS" if equal and not issues else "FAIL_OR_INCOMPLETE",
                exact_before_after_equality=equal, members=members, issues=issues)


def capture(item, profile, directory):
    prefix = "/repos/" + REPOSITORY
    job = api(prefix + "/actions/jobs/" + str(item["job_id"]))
    require(job["id"] == item["job_id"] and job["run_id"] == profile["run_id"]
            and job["head_sha"] == profile["head"] and job["name"] == item["job_name"]
            and job["status"] == "completed" and job["conclusion"] == "failure",
            "Selected original job identity or completed failure changed.")
    metadata = api(prefix + "/actions/artifacts/" + str(item["artifact_id"]))
    require(metadata["id"] == item["artifact_id"] and not metadata["expired"]
            and metadata["name"] == item["artifact_name"]
            and metadata["size_in_bytes"] == item["size_in_bytes"]
            and metadata["digest"] == "sha256:" + item["sha256"]
            and metadata["workflow_run"]["id"] == profile["run_id"]
            and metadata["workflow_run"]["head_sha"] == profile["head"],
            "Selected artifact differs from its exact completed run, head, size or digest.")
    with archive(item) as (zipped, expanded):
        infos = zipped.infolist()
        require(all(len(info.filename) <= 1024 for info in infos),
                "Artifact member name exceeds its bound.")
        listing = [dict(name=info.filename, bytes=info.file_size,
                        compressed_bytes=info.compress_size, directory=info.is_dir()) for info in infos]
        output(directory, item["label"] + "-listing.json",
               dict(artifact=item, expanded_bytes=expanded, members=listing))
        files = {info.filename: info for info in infos if not info.is_dir()}
        cache, members = {}, {}
        total = 0

        def resolve(logical, required=True):
            leaf = PurePosixPath(logical).name
            matches = [name for name in files
                       if name == logical or name == leaf or name.endswith("/" + logical)]
            require(len(matches) <= 1, "Required diagnostic member is ambiguous.")
            if not matches:
                require(not required, "Required diagnostic member is absent.")
                return None
            return matches[0]

        def read(name, maximum):
            nonlocal total
            if name in cache:
                require(len(cache[name]) <= maximum, "Selected member exceeds its consumer bound.")
                return cache[name]
            info = files[name]
            require(info.file_size <= maximum <= MAX_MEMBER,
                    "Selected diagnostic member exceeds its fixed read bound.")
            total += info.file_size
            require(total <= MAX_SELECTED, "Selected diagnostic members exceed their total bound.")
            with zipped.open(info) as stream:
                raw = stream.read(maximum + 1)
            require(len(raw) == info.file_size, "Selected diagnostic member is truncated.")
            cache[name] = raw
            members[name] = dict(bytes=len(raw), sha256=sha256(raw).hexdigest())
            return raw

        helper_raw = read(resolve("check.py"), MAX_TEXT)
        require(git_blob(helper_raw) == profile["helper_blob"],
                "Saved proof helper differs from the exact committed original workflow.")
        suites = list(profile["suites"])
        if item["platform"] == "ubuntu-24.04":
            suites.extend(profile["linux_additional_suites"])
        contexts = {}
        for mode in ("source", "installed"):
            check()
            raw = read(resolve(mode + "-tests.txt"), MAX_MEMBER)
            contexts[mode] = dict(report=log_summary(raw, suites),
                identity=proof_summary(read, resolve, mode, profile, helper_raw))
        result = dict(schema="carr-historical-contract-artifact-read/1",
            status="READ_ONLY_ARTIFACT_CAPTURED", original_job_conclusion="failure",
            target=profile["head"], run=profile["run_id"], job=item["job_id"], artifact=item,
            workflow_blob=profile["workflow_blob"],
            called_workflow_blob=profile["called_workflow_blob"], helper_blob=profile["helper_blob"],
            expanded_bytes=expanded, selected_bytes=total, members=members, contexts=contexts,
            product_replayed=False, application_imported=False, extracted_members=False,
            qualification="DIAGNOSTIC_READ_ONLY; the original contract job remains FAILURE")
        return result


def printable(result):
    # Preserve all exact reported counts and proof summaries; only diagnostic
    # excerpts may shrink to keep the original failure within the same log cap.
    value = decode(encoded(result))
    value["printed_excerpts_shortened"] = False
    shortened = False
    while len(encoded(value)) > MAX_ARTIFACT_PRINT:
        changed = False
        for context in value["contexts"].values():
            report = context["report"]
            for field in ("failure_details", "tail", "failed_cases"):
                rows = report[field]
                if rows:
                    keep = len(rows) // 2
                    report[field] = rows[:keep]
                    report["printed_" + field + "_omitted"] = (
                        report.get("printed_" + field + "_omitted", 0) + len(rows) - keep)
                    changed = shortened = True
        require(changed, "Exact diagnostic metadata exceeds the stdout bound.")
    value["printed_excerpts_shortened"] = shortened
    return value


def main():
    require(sys.flags.isolated and not os.environ.get("PYTHONPATH"),
            "Use the isolated evidence reader.")
    self_path = Path(__file__)
    self_raw = local_bytes(self_path)
    relative = self_path.resolve().relative_to(Path.cwd().resolve()).as_posix()
    head = git("rev-parse", "HEAD").decode("ascii").strip()
    require(head == os.environ["CARR_HARVEST_HEAD"]
            and git("rev-parse", "HEAD^").decode("ascii").strip() == TARGET,
            "Evidence checkout differs from the exact selected parent and head.")
    require(git_blob(self_raw) == git("rev-parse", "HEAD:" + relative).decode("ascii").strip(),
            "Evidence reader differs from its committed blob.")
    selection_path = Path(SELECTION_PATH)
    selection_raw = local_bytes(selection_path)
    require(git_blob(selection_raw) == SELECTION_BLOB
            and git("rev-parse", "HEAD:" + SELECTION_PATH).decode("ascii").strip() == SELECTION_BLOB,
            "Evidence selection differs from its exact frozen blob.")
    selection = decode(selection_raw)
    require(selection["schema"] == "carr-historical-contract-artifacts/1"
            and selection["parent"] == TARGET and set(selection["profiles"]) == {"current"}
            and len(selection["artifacts"]) == 1
            and len({item["artifact_id"] for item in selection["artifacts"]}) == 1,
            "Unexpected fixed artifact selection.")
    prefix = "/repos/" + REPOSITORY
    for profile in selection["profiles"].values():
        run = api(prefix + "/actions/runs/" + str(profile["run_id"]))
        require(run["id"] == profile["run_id"] and run["head_sha"] == profile["head"]
                and run["path"] == profile["workflow_path"]
                and ((run["status"] in ("queued", "in_progress") and run["conclusion"] is None)
                     or (run["status"] == "completed" and run["conclusion"] == "failure")),
                "Selected original orchestration identity or allowed state changed.")
        workflow = api(prefix + "/contents/" + profile["workflow_path"] + "?ref=" + profile["head"])
        require(workflow["type"] == "file" and workflow["sha"] == profile["workflow_blob"],
                "Original workflow blob differs from the exact selected head.")
        called = api(prefix + "/contents/" + profile["called_workflow_path"] + "?ref=" + profile["head"])
        require(called["type"] == "file" and called["sha"] == profile["called_workflow_blob"],
                "Called adoption workflow differs from the exact selected head.")
    directory = Path("current-adoption-artifact-evidence")
    directory.mkdir()
    printed, index = 0, []
    for item in selection["artifacts"]:
        check()
        require(re.fullmatch(r"current-linux", item["label"]),
                "Unexpected fixed output label.")
        result = capture(item, selection["profiles"][item["profile"]], directory)
        require(local_bytes(self_path) == self_raw and local_bytes(selection_path) == selection_raw
                and git("rev-parse", "HEAD").decode("ascii").strip() == head
                and git("rev-parse", "HEAD^").decode("ascii").strip() == TARGET,
                "Evidence reader, selection or checkout changed.")
        result["harvester_head"] = head
        result["selection_blob"] = SELECTION_BLOB
        output(directory, item["label"] + "-capture.json", result)
        raw = encoded(printable(result))
        printed += len(raw) + 64
        require(printed <= MAX_PRINTED, "Combined stdout evidence exceeds its bound.")
        print("CARR_CURRENT_ADOPTION_CAPTURE " + raw.decode("ascii"), flush=True)
        index.append(dict(label=item["label"], target=result["target"], run=result["run"],
                          job=result["job"], artifact_id=item["artifact_id"],
                          original_job_conclusion="failure",
                          captured_contexts=sorted(result["contexts"])))
    output(directory, "index.json", dict(schema="carr-historical-contract-capture-index/1",
        status="READ_ONLY_ARTIFACT_CAPTURED", harvester_head=head, selection_blob=SELECTION_BLOB,
        selection_sha256=sha256(selection_raw).hexdigest(), artifacts=index,
        product_replayed=False, application_imported=False, extracted_members=False,
        qualification="DIAGNOSTIC_READ_ONLY; the original job remains FAILURE"))


if __name__ == "__main__":
    try:
        main()
    except BaseException as error:
        # Never print an exception object that could retain a signed download URL.
        print("CARR_HISTORICAL_ARTIFACT_READ_FAILED " + type(error).__name__, file=sys.stderr, flush=True)
        raise SystemExit(1) from None
