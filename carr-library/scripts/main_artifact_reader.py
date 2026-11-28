"""Inert, source-bound reader for one completed full-main artifact.

The HTTPS provenance/ZIP transport is adapted from the reviewed b277 reader.
No archive member is extracted, imported, evaluated or executed. Product and
test modules are read only as bytes from the exact reviewed source checkout.
"""
from __future__ import annotations

import argparse
import ast
import base64
from collections import Counter
import csv
from email.parser import BytesParser
import fnmatch
import hashlib
import io
import json
import math
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import re
import stat
import sys
import tomllib
import urllib.error
import urllib.request
import zipfile
import xml.etree.ElementTree as ET

REPOSITORY = "Oleksii-debug/AudioTacticalFPS"
ROOT = Path(__file__).resolve().parents[2]
PROJECT = ROOT / "carr-library"
PLAN_PATH = "carr-library/docs/validation/FINAL_MAIN_ARTIFACT_READ_PLAN_20261127.json"
CONFIG_PATH = PROJECT / "scripts/main_artifact_reader.json"
HEX40 = re.compile(r"[0-9a-f]{40}")
HEX64 = re.compile(r"[0-9a-f]{64}")
BLOB_CACHE = {}
SUMMARY = {"schema": "carr-full-main-inert-read/1", "status": "FAIL",
           "archive_read": "NOT_RUN", "application_evidence": "NOT_RUN",
           "no_archive_execution": True, "phases": {}, "members": {}}


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def same(actual, expected, reason):
    require(type(actual) is type(expected) and actual == expected, reason)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def counter_digest(value):
    return digest(canonical(dict(sorted(value.items()))).encode("utf-8"))


def unique(pairs):
    value = {}
    for key, item in pairs:
        require(key not in value, "Duplicate JSON key.")
        value[key] = item
    return value


def nonfinite(value):
    raise ValueError("Nonfinite JSON number.")


def json_bytes(raw):
    return json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique,
                      parse_constant=nonfinite)


def relative(name):
    require(type(name) is str and bool(name) and len(name) <= 4096,
            "Invalid bounded member path.")
    require("\\" not in name and "\0" not in name and ":" not in name
            and not name.startswith("/") and not name.endswith("/")
            and all(part not in ("", ".", "..") for part in name.split("/")),
            "Noncanonical member path.")
    require(all(ord(char) >= 32 and ord(char) != 127 for char in name),
            "Control character in member path.")
    return name


def artifact_name(name):
    relative(name)
    if name.startswith("ci-results/"):
        name = name[len("ci-results/"):]
        relative(name)
    return name


def winpath(value):
    require(type(value) is str and value and len(value) <= 32768,
            "Missing bounded Windows origin.")
    path = PureWindowsPath(value)
    require(path.is_absolute() and ".." not in path.parts and
            not any(":" in part for part in path.parts[1:]),
            "Foreign or ambiguous Windows origin.")
    return path


def installed_origin(record, name, source, *, prefix=None):
    require(type(record) is dict and set(record) == {"path", "sha256"},
            "Unexpected installed origin fields: " + name)
    path = winpath(record["path"])
    parts = tuple(part.casefold() for part in path.parts)
    require(parts.count("site-packages") == 1, "Installed origin lacks exact site-packages.")
    at = parts.index("site-packages")
    require(at >= 1 and parts[at - 1] == "lib", "Unexpected installed package parent.")
    found_prefix = PureWindowsPath(*path.parts[:at - 1])
    if prefix is not None:
        require(found_prefix == winpath(prefix), "Installed origin changed its selected prefix.")
    relative_path, raw = source.module(name)
    expected_tail = tuple(relative_path.split("/"))
    require(tuple(path.parts[at + 1:]) == expected_tail,
            "Installed origin names another module: " + name)
    same(record["sha256"], digest(raw), "Installed module differs from exact source: " + name)
    return str(found_prefix)


class Redirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, message, headers, url):
        if not url.startswith("https://"):
            raise ValueError("Only HTTPS artifact redirects are allowed.")
        result = super().redirect_request(request, fp, code, message, headers, url)
        result.remove_header("Authorization")
        return result


def read(url, maximum):
    require(url.startswith("https://api.github.com/repos/" + REPOSITORY + "/"),
            "Transport must start at this fixed GitHub repository.")
    request = urllib.request.Request(url, headers={
        "Authorization": "Bearer " + os.environ["GH_TOKEN"],
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28"})
    try:
        with urllib.request.build_opener(Redirect).open(request, timeout=90) as response:
            raw = response.read(maximum + 1)
    except urllib.error.HTTPError as error:
        code = error.code
        error.close()
        raise ValueError("GitHub transport HTTP status " + str(code)) from None
    except urllib.error.URLError:
        raise ValueError("GitHub transport failed.") from None
    require(len(raw) <= maximum, "GitHub response exceeds its explicit byte bound.")
    return raw


def api(path, maximum=8 * 1024**2):
    return json_bytes(read("https://api.github.com/repos/" + REPOSITORY + path, maximum))


class Source:
    def __init__(self, config, *, remote=False):
        self.remote = remote
        self.commit = config["source_commit"]
        self.tree = config["source_tree"]
        commit = api("/git/commits/" + self.commit)
        same(commit["sha"], self.commit, "Source commit differs.")
        same(commit["tree"]["sha"], self.tree, "Source tree differs.")
        tree = api("/git/trees/" + self.tree + "?recursive=1")
        same(tree.get("truncated"), False, "Source tree is truncated.")
        same(tree["sha"], self.tree, "Source inventory tree differs.")
        self.entries = {row["path"]: row for row in tree["tree"]}
        require(len(self.entries) == len(tree["tree"]), "Duplicate source tree path.")
        self.used = {}
        self.cache = {}

    def raw(self, name):
        relative(name)
        entry = self.entries.get(name)
        require(entry is not None and entry["type"] == "blob"
                and entry["mode"] in ("100644", "100755"),
                "Missing exact regular source file: " + name)
        path = ROOT.joinpath(*name.split("/"))
        require(path.resolve().is_relative_to(ROOT.resolve()),
                "Source path escaped the checked-out repository.")
        raw = BLOB_CACHE.get(entry["sha"]) if self.remote else None
        local_bytes = None
        if raw is None and path.is_file():
            local_bytes = path.read_bytes()
            local_blob = hashlib.sha1(
                b"blob " + str(len(local_bytes)).encode("ascii") + b"\0" + local_bytes).hexdigest()
            if local_blob == entry["sha"]:
                raw = local_bytes
                self.cache[name] = raw
        if raw is None and self.remote:
            blob = api("/git/blobs/" + entry["sha"], 8 * 1024**2)
            same(blob["sha"], entry["sha"], "Historical source blob differs.")
            same(blob["encoding"], "base64", "Unexpected historical blob encoding.")
            raw = base64.b64decode("".join(blob["content"].split()), validate=True)
            same(len(raw), blob["size"], "Historical source blob size differs.")
        require(raw is not None, "Local source differs from the actual candidate: " + name)
        expected_blob = hashlib.sha1(
            b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()
        same(expected_blob, entry["sha"], "Source blob content differs: " + name)
        BLOB_CACHE[entry["sha"]] = raw
        self.used[name] = {"blob": entry["sha"], "sha256": digest(raw), "bytes": len(raw)}
        return raw

    def json(self, name):
        return json_bytes(self.raw(name))

    def module(self, name):
        require(name == "bootstrap" or name.startswith("bootstrap.") or
                name == "carr_library" or name.startswith("carr_library."),
                "Unreviewed package origin.")
        require(all(part.isidentifier() for part in name.split(".")), "Invalid module identity.")
        package = name.replace(".", "/")
        for tail in (package + ".py", package + "/__init__.py"):
            source = "carr-library/" + ("src/" if name.startswith("carr_library") else "") + tail
            if source in self.entries:
                return tail, self.raw(source)
        raise ValueError("Exact module source is missing: " + name)

    def check_hashes(self, values, *, prefix="carr-library/", exact=None):
        require(type(values) is dict and bool(values), "Missing source digest inventory.")
        if exact is not None:
            require(set(values) == set(exact), "Source digest inventory changed.")
        for name, value in values.items():
            same(value, digest(self.raw(prefix + relative(name))), "Source digest differs: " + name)

    def unchanged(self):
        for name, raw in self.cache.items():
            require(ROOT.joinpath(*name.split("/")).read_bytes() == raw,
                    "A checked-out source file changed during inert reading.")


def zip_inventory(archive, limits, *, outer):
    entries = archive.infolist()
    require(len(entries) <= limits["members"], "Archive member count exceeds its bound.")
    require(sum(item.file_size for item in entries) <= limits["expanded_bytes"],
            "Archive expanded size exceeds its bound.")
    found, raw_names, aliases = {}, set(), set()
    for entry in entries:
        raw = entry.filename[:-1] if entry.is_dir() else entry.filename
        require(entry.orig_filename == entry.filename, "Archive filename has an embedded alias.")
        relative(raw)
        name = artifact_name(raw) if outer else raw
        alias = name.casefold()
        require(entry.filename not in raw_names and alias not in aliases,
                "Duplicate or normalized archive member.")
        raw_names.add(entry.filename)
        aliases.add(alias)
        mode = stat.S_IFMT(entry.external_attr >> 16)
        require(not entry.flag_bits & 1, "Encrypted evidence member.")
        if entry.is_dir():
            require(mode in (0, stat.S_IFDIR) and entry.file_size == 0,
                    "Invalid archive directory entry.")
            continue
        require(mode in (0, stat.S_IFREG), "Nonregular evidence member.")
        found[name] = entry
    return found


class Evidence:
    def __init__(self, raw, plan, limits):
        self.archive = zipfile.ZipFile(io.BytesIO(raw))
        self.entries = zip_inventory(self.archive, limits, outer=True)
        self.plan = plan
        self.limits = limits
        self.cache = {}
        self.selected = set()

    def raw(self, name):
        relative(name)
        require(name in self.entries, "Required evidence member is absent: " + name)
        entry = self.entries[name]
        require(entry.file_size <= self.limits["member_bytes"],
                "Evidence member exceeds its unchanged read bound: " + name
                + " (" + str(entry.file_size) + " bytes)")
        if name not in self.cache:
            raw = self.archive.read(entry)
            same(len(raw), entry.file_size, "ZIP member length differs.")
            self.cache[name] = raw
            SUMMARY["members"][name] = {"bytes": len(raw), "sha256": digest(raw)}
        self.selected.add(name)
        return self.cache[name]

    def json(self, name):
        return json_bytes(self.raw(name))

    def text(self, name):
        raw = self.raw(name)
        encoding = "utf-16" if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
        # Match producer Path.read_text universal-newline interpretation only.
        # raw() keeps the original bytes for every size and SHA256 comparison.
        return raw.decode(encoding).replace("\r\n", "\n").replace("\r", "\n")

    def terminal(self, name):
        values = []
        for line in self.text(name).splitlines():
            if line.lstrip().startswith("{"):
                value = json.loads(line, object_pairs_hook=unique, parse_constant=nonfinite)
                if type(value) is dict and value.get("status") in ("PASS", "FAIL", "NOT_RUN"):
                    values.append(value)
        require(len(values) == 1, "Expected exactly one terminal receipt: " + name)
        return values[0]

    def close(self):
        self.archive.close()


def function_counter(root):
    require(root.tag in ("testsuite", "testsuites"), "Invalid JUnit root.")
    cases = list(root.iter("testcase"))
    require(bool(cases), "JUnit has no executed test cases.")
    functions = Counter()
    failures = []
    for case in cases:
        module, name = case.get("classname", ""), case.get("name", "")
        require(module and name, "JUnit case identity is missing.")
        functions[module + "::" + name.partition("[")[0]] += 1
        for kind in ("failure", "error", "skipped"):
            element = case.find(kind)
            if element is not None:
                failures.append({"case": (module + "::" + name)[:512], "kind": kind,
                                 "detail": (element.text or "")[-1600:]})
    return functions, failures, len(cases)


def junit(raw):
    require(b"<!DOCTYPE" not in raw.upper() and b"<!ENTITY" not in raw.upper(),
            "DTD/entity declarations are not evidence.")
    class NoDTD(ET.TreeBuilder):
        def doctype(self, name, pubid, system):
            raise ValueError("DTD declarations are not evidence.")
    return function_counter(ET.fromstring(raw, parser=ET.XMLParser(target=NoDTD())))


def flatten(population):
    return Counter({module + "::" + name: count
                    for module, names in population.items() for name, count in names.items()})


def compare_counter(observed, expected, reason):
    if observed != expected:
        missing, extra = expected - observed, observed - expected
        raise ValueError(reason + "; missing=" + repr(dict(list(missing.items())[:12]))
                         + "; extra=" + repr(dict(list(extra.items())[:12])))


def bound_receipt(value, config, *, tree=True):
    same(value.get("source_commit"), config["source_commit"], "Receipt source commit differs.")
    if tree:
        same(value.get("source_tree"), config["source_tree"], "Receipt source tree differs.")


def metric(value, field):
    for part in field.split("."):
        value = value[part]
    return value


def positive(value, reason):
    require(type(value) in (int, float) and math.isfinite(value) and value > 0, reason)


def sha_value(value, reason):
    require(type(value) is str and HEX64.fullmatch(value) is not None, reason)


def phase(label, operation):
    try:
        result = operation()
        SUMMARY["phases"][label] = {"status": "PASS", **(result or {})}
    except Exception as error:
        SUMMARY["phases"][label] = {"status": "FAIL", "reason":
                                    type(error).__name__ + ": " + str(error)[:2400]}
    value = SUMMARY["phases"][label]
    print("PHASE", json.dumps({"phase": label, **value}, ensure_ascii=False, sort_keys=True), flush=True)
    return value["status"] == "PASS"


def wheel_basename(value):
    require(type(value) is str and re.fullmatch(r"[A-Za-z0-9_.+-]+\.whl", value) is not None,
            "Only a safe manifest-declared public wheel basename is admitted.")
    return value


def pattern(path, glob):
    relative(glob)
    require("**" not in glob.split("/"), "Recursive package-data patterns are not admitted.")
    a, b = path.split("/"), glob.split("/")
    return len(a) == len(b) and all(fnmatch.fnmatchcase(x, y) for x, y in zip(a, b))


def wheel_sources(project, source):
    recipe = project["tool"]["setuptools"]
    packages = recipe["packages"]
    require(type(packages) is list and packages and len(packages) == len(set(packages))
            and all(type(p) is str and all(x.isidentifier() for x in p.split(".")) for p in packages),
            "Expected explicit source package inventory.")
    require(not recipe.get("py-modules") and not recipe.get("exclude-package-data"),
            "Unsupported source package recipe.")
    directories, data = recipe.get("package-dir", {}), recipe.get("package-data", {})
    admitted, required = {}, set()
    for package in packages:
        parents = [key for key in directories
                   if key == "" or key == package or package.startswith(key + ".")]
        key = max(parents, key=len) if parents else ""
        base = directories.get(key, "")
        if base:
            relative(base)
        tail = package[len(key):].lstrip(".").replace(".", "/")
        directory = "/".join(x for x in (base, tail) if x)
        relative(directory)
        prefix = "carr-library/" + directory + "/"
        patterns = data.get("*", []) + data.get(package, [])
        require(type(patterns) is list and all(type(p) is str for p in patterns),
                "Invalid explicit package-data recipe.")
        for filename in source.entries:
            if not filename.startswith(prefix):
                continue
            suffix = filename[len(prefix):]
            runtime = "/" not in suffix and suffix.endswith((".py", ".sql"))
            if not runtime and not any(pattern(suffix, glob) for glob in patterns):
                continue
            if suffix.endswith((".pyc", ".pyo")) or "__pycache__" in suffix.split("/"):
                continue
            if suffix.endswith(".py") and not runtime:
                continue
            destination = package.replace(".", "/") + "/" + suffix
            require(destination not in admitted or admitted[destination] == filename,
                    "Ambiguous package destination.")
            admitted[destination] = filename
            if runtime or suffix.endswith(".sql"):
                required.add(destination)
    require(required, "No required runtime source was inventoried.")
    return admitted, required


def verify_wheel(raw, filename, source):
    wheel_basename(filename)
    project = tomllib.loads(source.raw("carr-library/pyproject.toml").decode("utf-8"))
    metadata = project["project"]
    name, version = metadata["name"], metadata["version"]
    require(type(name) is str and type(version) is str, "Static source name/version required.")
    normalized = re.sub(r"[-_.]+", "_", name).lower()
    same(filename, normalized + "-" + version + "-py3-none-any.whl",
         "Public wheel name/version/tag differs from exact source.")
    admitted, required = wheel_sources(project, source)
    limits = {"members": 10000, "expanded_bytes": 128 * 1024**2}
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        inventory = zip_inventory(archive, limits, outer=False)
        files = {}
        for name_in_wheel, entry in inventory.items():
            require(entry.file_size <= 4 * 1024**2, "Public wheel member exceeds its read bound.")
            require(not name_in_wheel.endswith((".pyc", ".pyo"))
                    and "__pycache__" not in name_in_wheel.split("/"),
                    "Public source wheel contains executable bytecode.")
            files[name_in_wheel] = archive.read(entry)
    prefix = normalized + "-" + version + ".dist-info/"
    record_name = prefix + "RECORD"
    require({prefix + n for n in ("METADATA", "WHEEL", "RECORD")} <= files.keys(),
            "Public wheel metadata is incomplete.")
    rows = list(csv.reader(io.StringIO(files[record_name].decode("utf-8"))))
    require(all(len(row) == 3 for row in rows), "Malformed wheel RECORD row.")
    records = {row[0]: row[1:] for row in rows}
    require(len(records) == len(rows) and set(records) == set(files), "Wheel RECORD inventory differs.")
    for path, (checksum, size) in records.items():
        if path == record_name:
            same([checksum, size], ["", ""], "Wheel RECORD must not claim a self-hash.")
            continue
        expected = base64.urlsafe_b64encode(hashlib.sha256(files[path]).digest()).decode("ascii").rstrip("=")
        same(checksum, "sha256=" + expected, "Public wheel RECORD hash differs.")
        same(size, str(len(files[path])), "Public wheel RECORD size differs.")
    parsed = BytesParser().parsebytes(files[prefix + "METADATA"])
    same(parsed.get_all("Name"), [name], "Public wheel metadata name differs.")
    same(parsed.get_all("Version"), [version], "Public wheel metadata version differs.")
    wheel_metadata = BytesParser().parsebytes(files[prefix + "WHEEL"])
    same(wheel_metadata.get_all("Root-Is-Purelib"), ["true"], "Only a pure source wheel is admitted.")
    same(wheel_metadata.get_all("Tag"), ["py3-none-any"], "Wheel tag differs.")
    require(admitted.keys() <= files.keys() and required <= files.keys(),
            "Public wheel omitted committed package bytes.")
    licenses = set()
    for glob in metadata.get("license-files", []):
        matches = {path[len("carr-library/"):] for path in source.entries
                   if path.startswith("carr-library/") and pattern(path[len("carr-library/"):], glob)}
        require(matches, "Declared source license has no matching file.")
        licenses.update(matches)
    expected_licenses = {prefix + "licenses/" + path for path in licenses}
    require(expected_licenses <= files.keys(), "Public wheel omitted a source license.")
    standard = {"METADATA", "WHEEL", "RECORD", "entry_points.txt", "top_level.txt"}
    payload_count = 0
    for path, content in files.items():
        if path in admitted:
            source_name = admitted[path]
            payload_count += 1
        elif path in expected_licenses:
            source_name = "carr-library/" + path[len(prefix + "licenses/"):]
        elif path.startswith(prefix) and path[len(prefix):] in standard:
            continue
        else:
            raise ValueError("Public wheel contains undeclared payload: " + path)
        same(content, source.raw(source_name), "Public wheel payload differs from exact source: " + path)
    # Entry-point declarations are inert configuration, not executable imports.
    import configparser
    entries = configparser.ConfigParser(interpolation=None)
    entries.optionxform = str
    entries.read_string(files.get(prefix + "entry_points.txt", b"").decode("utf-8"))
    expected_groups = {
        group: metadata[key] for group, key in
        (("console_scripts", "scripts"), ("gui_scripts", "gui-scripts")) if metadata.get(key)}
    same(set(entries.sections()), set(expected_groups), "Wheel entry-point groups differ.")
    for group, values in expected_groups.items():
        same(dict(entries[group]), values, "Wheel entry points differ from committed metadata.")
    hashes = {name: digest(content) for name, content in files.items()
              if name.split("/")[0] in ("bootstrap", "carr_library")}
    return {"source_commit": source.commit, "source_tree": source.tree,
            "wheel_sha256": digest(raw), "project_name": name, "project_version": version,
            "payload_files": payload_count, "required_runtime_files": len(required),
            "expanded_bytes": sum(map(len, files.values())), "package_hashes": hashes}


def source_and_public_wheel(evidence, source, config):
    same(evidence.text("tested-commit.txt").strip(), config["source_commit"], "Tested commit differs.")
    same(evidence.text("tested-tree.txt").strip(), config["source_tree"], "Tested tree differs.")
    proof = evidence.json("source-wheel-proof.json")
    selected = evidence.json("tested-application-wheel.json")
    for receipt in (proof, selected):
        same(receipt.get("status"), "PASS", "Current public wheel source proof failed.")
        bound_receipt(receipt, config)
    same(selected.get("installed_bundle"), "PASS", "Public wheel was not copied from the installed seal.")
    filename = wheel_basename(selected["wheel"])
    raw = evidence.raw("tested-application-wheel/" + filename)
    same(digest(raw), selected["sha256"], "Retained B wheel differs from selection.")
    result = verify_wheel(raw, filename, source)
    for name in ("source_commit", "source_tree", "wheel_sha256", "project_name",
                 "project_version", "payload_files", "required_runtime_files"):
        same(proof.get(name), result[name], "Current wheel-source receipt differs: " + name)
    same(selected["sha256"], result["wheel_sha256"], "Copied current wheel hash differs.")
    return result


def source_selectors(source, config=None):
    if config is not None and canonical_mode(config):
        rows = canonical_workflow_selectors(source.raw(".github/workflows/carr-windows.yml").decode("utf-8"), "source")
        same(rows, canonical_overlay(config)["source_selectors"],
             "Current source selectors differ from the reviewed observed census.")
        return rows
    workflow = source.raw(".github/workflows/carr-windows.yml").decode("utf-8")
    start = workflow.index("$suites = @(")
    end = workflow.index("\n          )", start)
    rows = re.findall(r"'([^']+)'", workflow[start:end])
    require(len(rows) == 451 and len(rows) == len(set(rows)), "Exact source selectors changed.")
    return rows


SOURCE_SUITE_RESULT = re.compile(
    r"(?<![A-Za-z0-9_])(PASS|FAIL): ([^\r\n]+): junit_passed=(\d+), failed=(\d+), skipped=(\d+), pytest_exit=(-?\d+)$",
    re.M)
SOURCE_SUITE_COMPLETE = re.compile(
    r"^Required suites complete: (\d+); passed=(\d+); failed=(\d+)$", re.M)


def source_population(evidence, source, config):
    if canonical_mode(config):
        return canonical_source_population(evidence, source, config)
    protected, populations = protected_oracle(source, config)
    oracle = protected["source"]
    expected_modules = {module.replace(".", "/") + ".py": sum(functions.values())
                        for module, functions in oracle.items()}
    require(len(expected_modules) == populations["source_modules"]
            and sum(expected_modules.values()) == populations["source_cases"],
            "Protected source oracle population differs.")
    text = evidence.text("integrated-tests.txt")
    # Parallel pytest progress can precede a complete verdict on the same line.
    # Exact selector/status/count Counters below still reject missing or extra rows.
    receipts = SOURCE_SUITE_RESULT.findall(text)
    selectors = source_selectors(source)
    compare_counter(Counter(row[1] for row in receipts), Counter(selectors),
                    "Source suite-result selector inventory differs.")
    failed_rows = [row for row in receipts if row[0] != "PASS"
                   or any(int(n) != 0 for n in row[3:]) or int(row[2]) <= 0]
    require(not failed_rows, "Required source suites failed: " + repr(failed_rows[:12]))
    summaries = SOURCE_SUITE_COMPLETE.findall(text)
    same(summaries, [("451", "451", "0")], "Source aggregate completion differs.")
    observed_totals = {row[1]: int(row[2]) for row in receipts}
    for selector, count in expected_modules.items():
        same(observed_totals.get(selector), count, "Protected source module count differs: " + selector)
    # Three parallel suites can interleave logs. Compare the complete function
    # Counter with its exact selector multiplicity; do not invent per-suite
    # boundaries or call repeated directory+file execution a unique population.
    starts = Counter()
    # Actual three-worker stdout can append CASE_START after another suite's
    # duration line. Match the bounded marker token, not a fabricated line boundary.
    for match in re.finditer(r"CASE_START ([A-Za-z0-9_./\\-]+\.py(?:::[A-Za-z_][A-Za-z0-9_]*)+)", text):
        label = match.group(1).replace("\\", "/")
        path, _, name = label.partition("::")
        module = path[:-3].replace("/", ".")
        if module not in oracle:
            continue
        require(len(label) < 240, "A protected source case label was truncated.")
        function = name.split("::")[-1]
        starts[module + "::" + function] += 1
    expected_starts = Counter()
    for module, functions in oracle.items():
        path = module.replace(".", "/") + ".py"
        multiplicity = sum(path == selector or path.startswith(selector.rstrip("/") + "/")
                           for selector in selectors)
        require(multiplicity > 0, "Protected source module is unselected.")
        for name, count in functions.items():
            expected_starts[module + "::" + name] = count * multiplicity
    compare_counter(starts, expected_starts, "Protected source CASE_START Counter differs.")
    proof = evidence.json("v3-additive-source-proof.json")
    bound_receipt(proof, config, tree=False)
    for key, value in {"status": "PASS", "required_modules": populations["source_modules"],
                       "required_cases": populations["source_cases"],
                       "cases": expected_modules}.items():
        same(proof.get(key), value, "Protected source receipt differs: " + key)
    return {"suites": len(receipts), "protected_modules": populations["source_modules"],
            "protected_cases": populations["source_cases"],
            "executed_passed_including_overlap": sum(observed_totals.values()),
            "protected_function_counter_sha256": counter_digest(flatten(oracle)),
            "observed_case_start_counter_sha256": counter_digest(starts)}


def installed_population(evidence, source, config):
    if canonical_mode(config):
        return canonical_installed_population(evidence, source, config)
    protected, populations = protected_oracle(source, config)
    oracle = protected["installed"]
    observed, failures, total = junit(evidence.raw("full-bundle-workflows.xml"))
    require(not failures, "Installed JUnit has failure/error/skip: " + repr(failures[:6]))
    expected = flatten(oracle)
    selected = Counter({key: count for key, count in observed.items()
                        if key.split("::", 1)[0] in oracle})
    compare_counter(selected, expected, "Protected installed function Counter differs.")
    require(len(oracle) == populations["installed_modules"]
            and sum(expected.values()) == populations["installed_cases"],
            "Protected installed oracle changed.")
    proof = evidence.json("v3-additive-installed-proof.json")
    bound_receipt(proof, config, tree=False)
    for key, value in {"status": "PASS", "installed_package": True,
                       "required_cases": populations["installed_cases"],
                       "cases": {module: sum(rows.values()) for module, rows in oracle.items()}}.items():
        same(proof.get(key), value, "Protected installed receipt differs: " + key)
    full = evidence.json("full-bundle-workflows.json")
    for key, value in {"status": "PASS", "passed": total, "failed": 0, "skipped": 0}.items():
        same(full.get(key), value, "Full installed aggregate differs: " + key)
    return {"all_executed_cases": total, "protected_modules": populations["installed_modules"],
            "protected_cases": populations["installed_cases"],
            "complete_function_counter_sha256": counter_digest(observed),
            "protected_function_counter_sha256": counter_digest(selected)}


def read_json_lines(text):
    return [json.loads(line, object_pairs_hook=unique, parse_constant=nonfinite)
            for line in text.splitlines() if line.lstrip().startswith("{")]


def native_kind(evidence, source, config, oracle, row, ffmpeg_sha):
    kind, path = row["kind"], row["path"]
    spec = oracle[kind]
    value = evidence.json(path)
    bound_receipt(value, config)
    for key, expected in {"schema": 1, "status": "PASS", "kind": kind,
                          "actual_windows": True, "isolated": True,
                          "installed_package": True, "full_platform": "NOT_CLAIMED"}.items():
        same(value.get(key), expected, "Native outer receipt differs: " + kind + "/" + key)
    origins = value["module_origins"]
    require(type(origins) is dict and set(origins) == set(spec["modules"]),
            "Native outer installed module set differs: " + kind)
    prefixes = {installed_origin(record, name, source) for name, record in origins.items()}
    require(len(prefixes) == 1, "Native modules use different installed prefixes.")
    same(value["probe_sha256"], digest(source.raw("carr-library/" + spec["probe"])),
         "Native probe source differs: " + kind)
    report = value["native"]
    for key, expected in spec["fields"].items():
        same(report.get(key), expected, "Native inner receipt differs: " + kind + "/" + key)
    expected = Counter(spec["checks"])
    if type(report.get("checks")) is list:
        require(all(type(item) is str for item in report["checks"]), "Native check must be a string.")
        actual = Counter(report["checks"])
    elif type(report.get("checks")) is int:
        log_name = path[:-5] + ".txt"
        text = evidence.text(log_name)
        actual = Counter(line[6:] for line in text.splitlines() if line.startswith("PASS: "))
        same(report["checks"], sum(expected.values()), "Native integer total differs.")
        wrappers = [item for item in read_json_lines(text)
                    if type(item) is dict and item.get("kind") == kind]
        same(wrappers, [value], "Retained native wrapper differs from its JSON receipt.")
        inner = [item for item in read_json_lines(text)
                 if type(item) is dict and "kind" not in item and item.get("status") in ("PASS", "FAIL", "NOT_RUN")]
        same(inner, [report], "Retained native terminal differs.")
    else:
        raise ValueError("Missing native check Counter: " + kind)
    compare_counter(actual, expected, "Native exact label Counter differs: " + kind)
    same(value["checks"], sum(expected.values()), "Native outer total differs.")
    if "probe_modules" in spec:
        internal = report.get("module_origins")
        require(type(internal) is dict and set(internal) == set(spec["probe_modules"]),
                "Native inner source inventory differs: " + kind)
        for name, record in internal.items():
            same(record, origins[name], "Native inner and outer source identities differ.")
    elif "module_origins" in report:
        raise ValueError("Unexpected native inner source inventory without an oracle.")
    if "source_commit" in report:
        same(report["source_commit"], config["source_commit"], "Native inner commit differs.")
    for field in spec.get("positive_metrics", []):
        positive(metric(report, field), "Native positive metric is invalid: " + field)
    for field in spec.get("digest_fields", []):
        sha_value(metric(report, field), "Native digest is invalid: " + field)
    for field, path_in_source in spec.get("source_digest_fields", {}).items():
        same(metric(report, field), digest(source.raw("carr-library/" + path_in_source)),
             "Native fixture digest differs: " + field)
    for left, right in spec.get("equal_fields", []):
        same(metric(report, left), metric(report, right), "Native paired identities differ.")
    for field, count in spec.get("digest_lists", {}).items():
        values = metric(report, field)
        require(type(values) is list and len(values) == count and len(set(values)) == count,
                "Native digest list count differs.")
        for item in values:
            sha_value(item, "Invalid native digest-list member.")
    for field, expected_value in spec.get("exact_metrics", {}).items():
        actual_value = metric(report, field)
        require(type(actual_value) in (int, float) and math.isfinite(actual_value)
                and actual_value == expected_value, "Native exact metric differs: " + field)
    if "runtime_digest_field" in spec:
        same(spec["runtime_environment"], "CARR_FFMPEG", "Unknown native runtime binding.")
        same(metric(report, spec["runtime_digest_field"]), ffmpeg_sha,
             "Native codec digest differs from the selected runtime.")
    if kind in ("live", "live-playback"):
        original = "Prefix 😀.\r\nSelected source sentence 🦉. Second source sentence.\nLast paragraph."
        same(report["actual_sapi_pcm"]["source_sha256"], digest(original.encode("utf-8")),
             "Native live source fixture differs.")
    return {"checks": sum(expected.values()), "label_counter_sha256": counter_digest(actual),
            "modules": len(origins), "installed_prefix": next(iter(prefixes))}


def reader_interactive(evidence, source, config):
    directory = "full-bundle-reader-interactive-native/"
    value = evidence.json(directory + "native-proof.json")
    same(value.get("status"), "PASS", "Reader-interactive aggregate failed.")
    bound_receipt(value, config)
    names = ["scripts/qualify_assistant_tools.py", "scripts/qualify_reader_appearance.py",
             "scripts/windows_reader_appearance_smoke.py", "scripts/windows_assistant_interactive_smoke.py",
             "scripts/reader_appearance_acceptance_oracle.json",
             "scripts/assistant_interactive_acceptance_oracle.json",
             "scripts/reader_interactive_native_gate.py"]
    source.check_hashes(value["source_files"], exact=names)
    same(set(value["native"]), {"appearance", "assistant"}, "Reader native families differ.")
    summaries = {}
    prefixes = set()
    for label, filename in (("appearance", "reader_appearance_acceptance_oracle.json"),
                            ("assistant", "assistant_interactive_acceptance_oracle.json")):
        spec = source.json("carr-library/scripts/" + filename)["native"]
        outer = value["native"][label]
        report = outer["receipt"]
        stdout = directory + label + ".stdout.txt"
        same(outer["stdout_sha256"], digest(evidence.raw(stdout)), "Reader native stdout hash differs.")
        same(evidence.terminal(stdout), report, "Reader terminal and retained receipt differ.")
        evidence.raw(directory + label + ".stderr.txt")
        for key, expected in spec["required_status"].items():
            same(report.get(key), expected, "Reader native status differs: " + key)
        expected = Counter(spec["checks"])
        checks = report.get("checks")
        require(type(checks) is list, "Reader native check inventory missing.")
        if label == "appearance":
            contrast = report.get("high_contrast")
            require(contrast is None or type(contrast) is bool, "Invalid actual contrast state.")
            if contrast is False:
                expected.update(spec["when_high_contrast_false"])
            require(all(type(item) is str for item in checks), "Malformed appearance check.")
            actual = Counter(checks)
            same(report["check_count"], len(checks), "Appearance count differs.")
            text = "Exact original 😀.\r\nУкраїнський текст.\r\nThird line."
            same(report["source_sha256"], digest(text.encode("utf-8")), "Appearance Unicode source differs.")
            sha_value(report["project_sha256"], "Appearance project hash missing.")
        else:
            require(all(type(item) is dict and set(item) == {"name", "passed"}
                        and type(item["name"]) is str and item["passed"] is True for item in checks),
                    "Malformed or failed interactive assistant check.")
            actual = Counter(item["name"] for item in checks)
            metrics = report["metrics"]
            require(all(type(metrics.get(k)) is int and metrics[k] > 0 for k in ("frames", "sample_rate")),
                    "Interactive assistant PCM metrics missing.")
            text = "Prefix 😀.\r\nSelected source sentence for actual speech preparation. Another sentence."
            same(metrics["source_sha256"], digest(text.encode("utf-8")), "Interactive Unicode source differs.")
            sha_value(metrics["pcm_sha256"], "Interactive PCM hash missing.")
        compare_counter(actual, expected, "Reader native exact Counter differs: " + label)
        same(outer["checks"], len(checks), "Reader aggregate native count differs.")
        origins = report.get("module_origins")
        require(type(origins) is dict and set(origins) == set(spec["modules"]),
                "Reader native installed module set differs.")
        for name, record in origins.items():
            same(record["sha256"], digest(source.raw("carr-library/" + spec["modules"][name])),
                 "Reader source digest differs.")
            prefixes.add(installed_origin(record, name, source))
        summaries[label] = {"checks": len(checks), "counter_sha256": counter_digest(actual)}
    require(len(prefixes) == 1, "Reader probes used different installed prefixes.")
    return {"native": summaries, "source_files": len(names), "installed_prefix": next(iter(prefixes))}


def literal(source, path, name):
    matches = []
    for node in ast.parse(source.raw(path), filename=path).body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in node.targets):
            matches.append(ast.literal_eval(node.value))
    require(len(matches) == 1, "Expected one inert literal source declaration: " + name)
    return matches[0]


def runtime_boundaries(evidence, source, config=None):
    lock = source.raw("carr-library/packaging/windows-integrated-cp311.lock").decode("utf-8")
    pairs = re.findall(r"^([A-Za-z0-9_.-]+)==([^\s]+)", lock, re.M)
    pins = dict(pairs)
    require(len(pairs) == len(pins) == 56, "Exact full runtime lock changed.")
    same(evidence.json("full-lock-source-inventory.json"), pins, "Full installed runtime pins differ.")
    runtime = evidence.json("audio-runtime.json")
    path = "carr-library/src/carr_library/audio/runtime.py"
    for key, constant in (("version", "FFMPEG_VERSION"), ("source_commit", "FFMPEG_SOURCE_COMMIT"),
                          ("archive_url", "FFMPEG_ARCHIVE_URL"),
                          ("archive_sha256", "FFMPEG_ARCHIVE_SHA256")):
        same(runtime.get(key), literal(source, path, constant), "Pinned codec provenance differs: " + key)
    files = literal(source, path, "ARCHIVE_MEMBERS")
    expected = {name: {"bytes": row[1], "sha256": row[2]} for name, row in files.items()}
    same(runtime["files"], expected, "Selected codec file inventory differs.")
    same(runtime["native_validation"]["status"], "PASS", "Selected codec native validation failed.")
    ffmpeg = literal(source, path, "FFMPEG_WINDOWS_SHA256")
    same(runtime["files"]["ffmpeg.exe"]["sha256"], ffmpeg, "Selected FFmpeg differs.")
    sbom = evidence.json("sealed-sbom.json")
    same(sbom.get("status"), "PASS", "SBOM seal failed.")
    spelling = None
    if config is not None and canonical_mode(config):
        spelling = spelling_component_receipts(evidence, source)
        expected_sbom = spelling["derived_sbom_sha256"]
    else:
        expected_sbom = digest(source.raw("carr-library/packaging/windows-integrated-sbom.cdx.json"))
    same(sbom["sha256"], expected_sbom, "Sealed SBOM differs from exact source.")
    seal = evidence.json("full-bundle-verified.json")
    for key, expected_value in {"status": "PASS", "runtime_sbom": "VERIFIED",
            "manifest_unchanged": True, "sealed_files_verified": True, "model": "INCLUDED",
            "ocr": "INCLUDED", "private_native_runtime": "INCLUDED", "audio_runtime": "INCLUDED",
            "native_launcher": "INCLUDED", "nvda": "NOT_RUN"}.items():
        same(seal.get(key), expected_value, "Full bundle verification field differs: " + key)
    SUMMARY["runtime"] = {"pins": 56, "ffmpeg_sha256": ffmpeg, "codec_files": len(files),
        "sealed_sbom_sha256": sbom["sha256"],
        "physical_native_model_payload_rehash": "NOT_AVAILABLE_IN_THIS_ARTIFACT",
        "redistribution_or_corresponding_source_clearance": "NOT_CLAIMED"}
    if spelling is not None:
        SUMMARY["runtime"]["spelling"] = spelling
    return ffmpeg


def loopback(evidence, source, config):
    selector = "tests/loopback/test_local_planning.py"
    exact = "PASS: " + selector + ": junit_passed=14, failed=0, skipped=0, pytest_exit=0"
    for path in ("local-planning-loopback-source.txt", "full-bundle-local-planning-loopback.txt"):
        text = evidence.text(path)
        same(text.splitlines().count(exact), 1, "Required planning verdict differs: " + path)
    text = evidence.text("local-planning-loopback-source.txt")
    same(text.splitlines().count("Required suites complete: 1; passed=1; failed=0"), 1,
         "Planning source aggregate differs.")
    value = evidence.json("full-bundle-local-planning-loopback-proof.json")
    bound_receipt(value, config, tree=False)
    for key, expected in {"status": "PASS", "installed_package": True, "required_cases": 14,
            "failed": 0, "skipped": 0, "exact_selector": selector,
            "policy": "numeric loopback TCP only; no DNS or external access",
            "actual_local_model": "NOT_RUN", "nvda": "NOT_RUN"}.items():
        same(value.get(key), expected, "Planning installed receipt differs: " + key)
    source.check_hashes(value["staging_closure_sha256"],
        exact=["scripts/ci_check.py", "scripts/ci_watchdog.py", selector])
    prefix = installed_origin(value["installed_process_owner"], "carr_library.audio.windows_process", source)
    sha_value(value["manifest_sha256"], "Planning sealed manifest digest missing.")
    same(value["manifest_sha256"], evidence.json("full-bundle-native-runtime.json")["manifest_sha256"],
         "Planning proof names another full bundle seal.")
    return {"source": 14, "installed": 14, "staging_files": 3, "installed_prefix": prefix}


def translation(evidence, source, config, current_wheel):
    directory = "full-bundle-local-translation/"
    spec = source.json("carr-library/scripts/local_translation_oracles.json")
    old = source.json("carr-library/scripts/translation_scope_oracles.json")
    if canonical_mode(config):
        existing_cases = validate_counter_population(old["functions"], "Invalid current translation population.")
        local_cases = validate_counter_population(spec["local_functions"], "Invalid current local translation population.")
        total_cases = existing_cases + local_cases
        same(old["required_cases_per_population"], existing_cases, "Existing translation oracle count differs.")
        same(spec["existing_cases_per_population"], existing_cases, "Local translation retained count differs.")
        same(spec["local_loopback_cases_per_population"], local_cases, "Local translation oracle count differs.")
        same(spec["required_cases_per_population"], total_cases, "Translation complete oracle count differs.")
    else:
        existing_cases, local_cases, total_cases = 286, 38, 324
    report = evidence.json(directory + "local-translation-gate.json")
    bound_receipt(report, config)
    for key, expected in {"status": "PASS", "source_cases": total_cases, "installed_cases": total_cases,
            "native_flows": 8, "local_loopback_cases_per_population": local_cases,
            "existing_cases_per_population": existing_cases, "actual_google_api": "NOT_RUN",
            "actual_local_engine": "NOT_RUN", "translation_quality": "NOT_QUALIFIED",
            "nvda": "NOT_RUN", "production_models": "NOT_RUN"}.items():
        same(report.get(key), expected, "Translation aggregate differs: " + key)
    identity = report["installed_identity"]
    same(identity["isolated"], True, "Translation installed parent lost isolation.")
    same(identity["wheel_sha256"], current_wheel["wheel_sha256"], "Translation wheel differs.")
    expected_python = {path: value for path, value in current_wheel["package_hashes"].items()
                       if path.endswith(".py")}
    same(identity["files"], expected_python, "Translation installed full Python inventory differs.")
    same(set(identity["module_origins"]), {"carr_library", "bootstrap"}, "Translation package roots differ.")
    for name, path in identity["module_origins"].items():
        module_path, raw = source.module(name)
        installed_origin({"path": path, "sha256": identity["files"][module_path]}, name,
                         source, prefix=identity["prefix"])
    for key in ("source_commit", "source_tree", "wheel_sha256", "project_name",
                "project_version", "payload_files", "required_runtime_files"):
        same(report["wheel_source"][key], current_wheel[key], "Translation wheel source differs.")
    expected_paths = [module.replace(".", "/") + ".py"
                      for module in (*old["functions"], *spec["local_functions"])]
    expected_paths += ["scripts/local_translation_oracles.json", "scripts/translation_scope_oracles.json",
        "scripts/local_translation_acceptance.py", "scripts/translation_scope_acceptance.py",
        "scripts/windows_translation_v3_smoke.py", "scripts/windows_translation_local_smoke.py",
        "scripts/windows_translation_scope_smoke.py", "tests/reader/test_ebook_reader.py",
        "scripts/ci_check.py", "scripts/ci_watchdog.py", "packaging/source_wheel.py"]
    source.check_hashes(report["fixture_and_harness_sha256"], exact=expected_paths)
    phases = {}
    for group, expected in (("existing", old["functions"]), ("local", spec["local_functions"])):
        for mode in ("source", "installed"):
            name = group + "-" + mode
            observed, failed, total = junit(evidence.raw(directory + group + "/" + mode + "-junit.xml"))
            require(not failed, "Translation JUnit failed: " + name + " " + repr(failed[:4]))
            compare_counter(observed, flatten(expected), "Translation exact function Counter differs: " + name)
            phase_receipt = report["phases"][name]
            same(phase_receipt["cases"], total, "Translation phase count differs.")
            same(phase_receipt["functions"], expected, "Translation phase functions differ.")
            origins = evidence.json(directory + group + "/" + mode + "-origins.json")
            same(phase_receipt["origins"], origins, "Translation raw origins differ.")
            same(origins["isolated"], mode == "installed", "Translation child isolation differs.")
            same(set(origins["module_origins"]), {"bootstrap", "carr_library"}, "Translation child roots differ.")
            for module, record in origins["module_origins"].items():
                if mode == "installed":
                    installed_origin(record, module, source, prefix=identity["prefix"])
                else:
                    relative_module, raw = source.module(module)
                    same(record["sha256"], digest(raw), "Translation source module differs.")
                    path = winpath(record["path"])
                    tail = tuple((("carr-library/src/" if module == "carr_library"
                                   else "carr-library/") + relative_module).split("/"))
                    require(tuple(path.parts[-len(tail):]) == tail, "Translation source origin differs.")
            phases[name] = {"cases": total, "counter_sha256": counter_digest(observed)}
    same(set(report["phases"]), set(phases), "Translation phase population differs.")
    native_modules = {"carr_library.application", "carr_library.providers",
        "carr_library.assistant.translation", "carr_library.assistant.translation_state",
        "carr_library.assistant.translation_selection", "carr_library.assistant.translation_scope_state",
        "carr_library.assistant.translation_scope", "carr_library.ui.translation_scope_dialog",
        "carr_library.library_backup"}
    native = {}
    for local in (False, True):
        for mode in (None, "document", "chapter", "batch"):
            label = ("local-" if local else "existing-") + (mode or ("selected" if local else "selected-advanced"))
            basename = "native-" + ("local-" if local else "") + (mode or ("selected" if local else "selected-advanced"))
            value = evidence.json(directory + basename + ".json")
            evidence.raw(directory + basename + ".txt")
            same(report["native"][label], value, "Translation retained native receipt differs.")
            expected = {"status": "PASS", "native_controls": True, "source_immutable": True,
                "quotation_authority": False, "actual_google_api": "NOT_RUN", "nvda": "NOT_RUN",
                "vault_cleanup": "PASS", "runtime_cleanup": "PASS", "native_event_loop": "owned-modal-unwound",
                "actual_credential_vault": "NOT_USED" if local else "PASS"}
            if local:
                expected.update(local_adapter="libretranslate-local", zero_remote_reservation=True,
                    credential_calls=0, actual_local_engine="NOT_RUN", translation_quality="NOT_QUALIFIED")
            for key, value_expected in expected.items():
                same(value.get(key), value_expected, "Translation native field differs: " + label + "/" + key)
            if mode:
                for key, value_expected in {"schema": "carr-native-scoped-translation/1", "mode": mode,
                        "windows": True, "isolated": True, "keyboard_focus": True,
                        "per_item_approval": True, "structure_preserved": True,
                        "documents": 2 if mode == "batch" else 1,
                        "translated_blocks": {"document": 2, "chapter": 1, "batch": 4}[mode],
                        "synthetic_provider_requests": {"document": 3, "chapter": 2, "batch": 5}[mode]}.items():
                    same(value.get(key), value_expected, "Scoped translation native field differs: " + key)
                same(value["fixture_helper_sha256"],
                     digest(source.raw("carr-library/tests/reader/test_ebook_reader.py")),
                     "Translation native fixture differs.")
                same(set(value["module_origins"]), native_modules, "Scoped translation modules differ.")
                for name, record in value["module_origins"].items():
                    installed_origin(record, name, source, prefix=identity["prefix"])
            else:
                for key, value_expected in {
                        "schema": "carr-native-local-translation/1" if local else "carr-native-translation-v3-smoke/1",
                        "synthetic_provider_requests": 2, "exact_reviewed_pair": "en->uk",
                        "directional_languages": True}.items():
                    same(value.get(key), value_expected, "Selected translation native field differs: " + key)
                if not local:
                    same(value.get("explicit_advanced_model"), True, "Advanced model selection missing.")
                    same(value.get("glossary_verified"), True, "Advanced glossary review missing.")
                installed_origin({"path": value["installed_module"],
                    "sha256": expected_python["carr_library/providers.py"]},
                    "carr_library.providers", source, prefix=identity["prefix"])
            native[label] = "PASS"
    same(set(report["native"]), set(native), "Translation native population differs.")
    firewall = evidence.json(directory + "firewall.json")
    bound_receipt(firewall, config)
    for key, expected in {"status": "PASS", "cleanup_status": "PASS", "owned_rule_absent": True}.items():
        same(firewall.get(key), expected, "Translation firewall cleanup differs.")
    for key in ("profiles_before", "profiles_restored", "profiles_enabled"):
        values = firewall[key]
        require(type(values) is list and len(values) == 3
                and {row["name"] for row in values} == {"Domain", "Private", "Public"},
                "Translation firewall profile inventory differs.")
    before = {row["name"]: row["enabled"] for row in firewall["profiles_before"]}
    after = {row["name"]: row["enabled"] for row in firewall["profiles_restored"]}
    same(before, after, "Translation firewall profiles were not restored.")
    require(all(row["enabled"] == "True" for row in firewall["profiles_enabled"]),
            "Translation firewall was not enabled.")
    for key, expected in {"direction": "Outbound", "action": "Block", "enabled": "True"}.items():
        same(firewall["actual_rule"][key], expected, "Translation firewall rule differs.")
    require(winpath(firewall["actual_rule"]["program"]) == winpath(identity["prefix"]) / "Scripts/python.exe",
            "Translation firewall guarded another interpreter.")
    return {"source": total_cases, "installed": total_cases, "phases": phases, "native_flows": 8,
            "installed_prefix": identity["prefix"], "owned_firewall_cleanup": "PASS"}


def require_flags(value, true_names=(), false_names=()):
    for key in true_names:
        same(value.get(key), True, "Required true evidence flag differs: " + key)
    for key in false_names:
        same(value.get(key), False, "Required false evidence flag differs: " + key)


def standard(evidence, source, config, current_wheel):
    installer_dir, update_dir = "standard-installer/", "standard-update/"
    inputs = evidence.json(update_dir + "inputs.json")
    same(inputs["status"], "verified-inputs", "Standard generation inputs were not verified.")
    for key, expected in {"candidate_source": config["source_commit"], "candidate_tree": config["source_tree"],
            "original_source": "91332206578b4d8dc779fec08c8d51a67962b0ff",
            "previous_source": "3cefda9cc3be02a96d4e40b291645f1bfc1fcc6f"}.items():
        same(inputs[key], expected, "Standard input source differs: " + key)
    same(inputs["dependency_lock_sha256"],
         digest(source.raw("carr-library/packaging/windows-integrated-cp311.lock")),
         "Standard dependency lock differs.")
    same(inputs["dependency_sbom_sha256"],
         digest(source.raw("carr-library/packaging/windows-integrated-sbom.cdx.json")),
         "Standard dependency SBOM differs.")
    require_flags(inputs, ["synthetic_publisher_and_anchor"],
                  ["production_authority_qualified", "authenticode_verified", "nvda_verified"])
    installer = evidence.json(installer_dir + "native.json")
    installer_checks = ["active-application-blocks-uninstall", "failed-bootstrap-preserves-previous",
                        "install", "repair", "uninstall", "failed-environment-preserved"]
    installer_true = ["old_process_survived_repair", "active_application_blocks_uninstall",
        "failed_bootstrap_preserves_previous_registration", "failed_environment_preserved",
        "research_and_unknown_files_preserved", "one_start_menu_entry",
        "native_install_repair_uninstall", "actual_installed_app_self_test"]
    installer_false = ["authenticode_verified", "nvda_verified"]
    same(set(installer), set(["schema", "status", "source_commit", "installer_sha256",
        "manifest_sha256", "failed_installer_sha256", "checks"] + installer_true + installer_false),
        "Ordinary installer exact receipt fields differ.")
    same(installer["schema"], 1, "Ordinary installer schema differs.")
    same(installer["status"], "passed", "Ordinary installer failed.")
    bound_receipt(installer, config, tree=False)
    require(type(installer["checks"]) is list and all(type(x) is str for x in installer["checks"]),
            "Malformed ordinary installer check inventory.")
    compare_counter(Counter(installer["checks"]), Counter(installer_checks), "Ordinary installer checks differ.")
    require_flags(installer, installer_true, installer_false)
    same(installer["installer_sha256"], inputs["candidate_setup_sha256"], "Candidate setup identities differ.")
    same(installer["manifest_sha256"], inputs["candidate_manifest_sha256"], "Candidate manifest identities differ.")
    same(digest(evidence.raw(installer_dir + "payload-manifest.json")), installer["manifest_sha256"],
         "Retained current standard manifest hash differs.")
    require(installer["installer_sha256"] != installer["failed_installer_sha256"],
            "Negative bootstrap setup is not distinct.")
    installer_inputs = evidence.json(installer_dir + "inputs.json")
    bound_receipt(installer_inputs, config)
    same(installer_inputs["application_wheel_sha256"], current_wheel["wheel_sha256"],
         "Ordinary installer application wheel differs.")
    same(installer_inputs["existing_full_manifest_sha256"], inputs["existing_full_manifest_sha256"],
         "Standard phases refer to different original full seals.")
    installer_proof = evidence.json(installer_dir + "proof.json")
    for key, value in installer.items():
        same(installer_proof.get(key), value, "Ordinary installer proof changed its native receipt.")
    bound_receipt(installer_proof, config)
    same(installer_proof["check_count"], 6, "Ordinary installer proof count differs.")
    require_flags(installer_proof, ["existing_full_sealed_payload_unchanged"])
    same(installer_proof["audio_transfer_guard"], "ENFORCED", "Standard audio transfer boundary missing.")
    source.check_hashes(installer_proof["source_files_sha256"], exact=[
        "scripts/ci_standard_installer.ps1", "packaging/build_standard_installer.py",
        "packaging/probe_standard_installer_windows.py", "packaging/standard_windows.iss.in",
        "tests/packaging/build_standard_failure_fixture.py"])

    native = evidence.json(update_dir + "native.json")
    checks = ["installed-module-origin", "two-distinct-source-bound-setups", "native-installed-a",
        "running-a-retains-shared-lease", "actual-tuf-verification",
        "native-b-health-rejection-rolls-back-a", "exact-activation-metadata-rollback",
        "rejected-b-retained", "verified-library-backup", "actual-standard-a-to-b",
        "old-process-and-sealed-a-retained", "protected-anchor-b", "actual-b-self-test",
        "actual-active-uninstall-refusal", "quiescent-uninstall-preserves-user-data"]
    true_flags = ["actual_two_compiled_generations", "actual_native_activation", "actual_guarded_rollback",
        "actual_old_process_preserved", "synthetic_publisher_and_anchor", "actual_windows_vault",
        "actual_restart_recovery"]
    false_flags = ["production_authority_qualified", "authenticode_verified", "nvda_verified"]
    fields = ["schema", "status", "checks", "previous_source", "candidate_source",
        "previous_setup_sha256", "candidate_setup_sha256", "previous_manifest_sha256",
        "candidate_manifest_sha256", "verified_target_sha256", "backup_sha256",
        "restart_recovery_proof_sha256", "system_helper", "maintenance"]
    same(set(native), set(fields + true_flags + false_flags), "Managed native receipt fields differ.")
    same(native["schema"], 1, "Managed native schema differs.")
    same(native["status"], "passed", "Managed native update failed.")
    require(type(native["checks"]) is list and all(type(x) is str for x in native["checks"]),
            "Malformed managed check inventory.")
    compare_counter(Counter(native["checks"]), Counter(checks), "Managed update checks differ.")
    require_flags(native, true_flags, false_flags)
    for key in ("previous_source", "candidate_source", "candidate_setup_sha256", "candidate_manifest_sha256"):
        same(native[key], inputs[key], "Managed generation binding differs: " + key)
    helper = native["system_helper"]
    helper_numbers = ["device", "inode", "bytes", "mtime_ns", "mode", "attributes", "links"]
    same(set(helper), set(["selection", "path"] + helper_numbers), "System helper metadata fields differ.")
    same(helper["selection"], "GetSystemDirectoryW/fixed-WindowsPowerShell-v1.0",
         "System helper selection differs.")
    winpath(helper["path"])
    require(all(type(helper[key]) is int and helper[key] >= 0 for key in helper_numbers),
            "System helper integer metadata invalid.")
    require(all(helper[key] > 0 for key in ("inode", "bytes", "mtime_ns", "links"))
            and stat.S_ISREG(helper["mode"]) and not stat.S_ISLNK(helper["mode"])
            and helper["attributes"] & 0x400 == 0, "System helper regular-file metadata invalid.")
    maintenance = evidence.json(update_dir + "original-maintenance.json")
    same(native["maintenance"], maintenance, "Independent maintenance receipt differs.")
    maintenance_checks = ["exact-original-source-installed",
        "ordinary-maintenance-installer-without-update-authority",
        "original-process-and-sealed-generation-preserved",
        "maintenance-native-self-test-and-user-data-preserved"]
    maintenance_true = ["actual_original_process_preserved",
                        "actual_original_sealed_generation_preserved", "user_data_preserved"]
    same(set(maintenance), set(["status", "original_source", "original_setup_sha256",
        "original_manifest_sha256", "previous_source", "checks"] + maintenance_true),
        "Maintenance exact receipt fields differ.")
    same(maintenance["status"], "passed", "Ordinary maintenance failed.")
    same(maintenance["checks"], maintenance_checks, "Maintenance four ordered checks differ.")
    require_flags(maintenance, maintenance_true)
    for key in ("original_source", "previous_source"):
        same(maintenance[key], inputs[key], "Maintenance source differs.")

    candidate = evidence.json(update_dir + "candidate-application-wheel.json")
    same(evidence.json(update_dir + "original-candidate-application-wheel.json"), candidate,
         "Original/maintenance builder candidate wheel receipts differ.")
    for key in ("source_commit", "source_tree", "wheel_sha256", "project_name",
                "project_version", "payload_files", "required_runtime_files"):
        same(candidate[key], current_wheel[key], "Standard B wheel receipt differs: " + key)
    historical = {}
    for label in ("original", "previous"):
        prefix = update_dir + label + "-application-wheel/"
        receipt = evidence.json(prefix + "manifest.json")
        same(receipt.get("schema"), 1, "Historical public wheel schema differs.")
        same(receipt.get("kind"), "tested-public-source-wheel", "Historical wheel purpose differs.")
        same(receipt["source_commit"], inputs[label + "_source"], "Historical wheel source differs.")
        same(receipt["candidate_source_commit"], config["source_commit"], "Historical wheel parent target differs.")
        same(receipt["candidate_wheel_sha256"], current_wheel["wheel_sha256"],
             "Historical wheel names another current B wheel.")
        filename = wheel_basename(receipt["wheel_file"])
        raw = evidence.raw(prefix + filename)
        same(len(raw), receipt["wheel_bytes"], "Historical retained wheel size differs.")
        same(digest(raw), receipt["wheel_sha256"], "Historical retained wheel digest differs.")
        previous_source = Source({"source_commit": inputs[label + "_source"],
                                  "source_tree": inputs[label + "_tree"]}, remote=True)
        verified = verify_wheel(raw, filename, previous_source)
        same(verified["expanded_bytes"], receipt["wheel_expanded_bytes"],
             "Historical wheel expanded byte count differs.")
        manifest_name = update_dir + label + "-manifest.json"
        manifest = evidence.json(manifest_name)
        same(manifest["source_commit"], inputs[label + "_source"], "Historical sealed source differs.")
        if "source_tree" in manifest:
            same(manifest["source_tree"], inputs[label + "_tree"], "Historical sealed tree differs.")
        same(manifest["files"]["wheelhouse/" + filename], digest(raw),
             "Historical sealed wheel binding differs.")
        require_flags(manifest, ["bundled_python", "bundled_model", "bundled_ocr",
                                 "bundled_native_runtime", "bundled_native_launcher"], ["bundled_audio_runtime"])
        build = evidence.json(update_dir + label + "-build.json")
        same(build["source_commit"], inputs[label + "_source"], "Historical compiled source differs.")
        same(build["status"], "compiled", "Historical setup was not compiled.")
        same(build["manifest_sha256"], digest(evidence.raw(manifest_name)), "Historical build manifest differs.")
        recorded = maintenance if label == "original" else native
        same(recorded[label + "_manifest_sha256"], digest(evidence.raw(manifest_name)),
             "Historical native manifest digest differs.")
        same(recorded[label + "_setup_sha256"], build["installer"]["sha256"],
             "Historical compiled/native setup identities differ.")
        previous_source.unchanged()
        historical[label] = {key: verified[key] for key in ("source_commit", "source_tree",
            "wheel_sha256", "payload_files", "required_runtime_files")}
        historical[label]["source_files_verified"] = len(previous_source.used)
    require(len({current_wheel["wheel_sha256"], *(v["wheel_sha256"] for v in historical.values())}) == 3,
            "O/A/B public wheel identities are not distinct.")

    crash = evidence.json(update_dir + "native-restart-crash-after-activation.json")
    for key, expected in {"status": "controlled-process-exit-after-activation", "exit_code": 73,
                          "candidate_source": config["source_commit"]}.items():
        same(crash[key], expected, "Controlled restart receipt differs.")
    recovery = evidence.json(update_dir + "native-restart-recover.json")
    same(recovery["status"], "rolled-back", "Fresh restart did not roll back.")
    same(recovery["candidate_source"], config["source_commit"], "Restart source differs.")
    require_flags(recovery, ["actual_fresh_process", "actual_windows_vault", "fresh_tuf_verification"])
    same(native["restart_recovery_proof_sha256"],
         digest(evidence.raw(update_dir + "native-restart-recover.json")), "Restart raw receipt hash differs.")

    library = evidence.json(update_dir + "library.json")
    for key, expected in {"schema": "carr-standard-library-qualification/1", "status": "PASS",
            "source_commit": config["source_commit"], "manifest_sha256": inputs["candidate_manifest_sha256"],
            "passed": 50, "failed": 0, "skipped": 0}.items():
        same(library[key], expected, "Installed-library outer field differs: " + key)
    require_flags(library["firewall"], ["profiles_restored", "owned_rules_removed"])
    functional = library["qualification"]
    bound_receipt(functional, config)
    for key, expected in {"schema": "carr-installed-library-qualification/1", "status": "PASS",
            "manifest_sha256": inputs["candidate_manifest_sha256"], "wheel_sha256": current_wheel["wheel_sha256"],
            "passed": 50, "failed": 0, "skipped": 0, "expected_failures": False,
            "audio_payload": False, "manual_nvda": "NOT_RUN", "real_corpus_quality": "NOT_RUN"}.items():
        same(functional[key], expected, "Installed-library inner field differs: " + key)
    require_flags(functional, ["installed_package", "sealed_files_unchanged", "production_distributions_unchanged"])
    qualifier = "carr-library/scripts/qualify_standard_library.py"
    expected = literal(source, qualifier, "EXPECTED")
    suites = literal(source, qualifier, "SUITES")
    modules = literal(source, qualifier, "MODULES")
    proof_files = list(literal(source, qualifier, "PROOF_FILES")) + [s.partition("::")[0] for s in suites]
    same(functional["case_counts"], expected, "Library50 function inventory differs.")
    same(functional["suites"], suites, "Library50 selectors differ.")
    source.check_hashes(functional["qualification_source_hashes"], exact=proof_files)
    same(set(functional["origins"]), set(modules), "Library installed origin set differs.")
    prefixes = {installed_origin(record, name, source) for name, record in functional["origins"].items()}
    require(len(prefixes) == 1, "Library modules use different generation prefixes.")
    generation = winpath(library["generation"])
    require(winpath(next(iter(prefixes))) == generation / ".venv", "Library origin generation differs.")
    folders = {name.split("/")[1] for name in evidence.entries
               if re.fullmatch(r"standard-update/standard-library-[0-9a-f]{32}/installed-library\.json", name)}
    require(len(folders) == 1, "Installed-library result directory is missing or ambiguous.")
    folder = update_dir + next(iter(folders)) + "/"
    same(evidence.json(folder + "installed-library.json"), functional, "Raw library50 inner proof differs.")
    baseline = evidence.json(folder + "before-test-dependencies.json")
    for field in ("source_commit", "source_tree", "manifest_sha256", "wheel_sha256"):
        same(baseline[field], functional[field], "Library baseline source/seal changed.")
    same(baseline["origins"], functional["origins"], "Library baseline module identities changed.")
    same(baseline["source_hashes"], functional["qualification_source_hashes"], "Library baseline test source changed.")
    same(baseline["package_hashes"], {name: value for name, value in current_wheel["package_hashes"].items()
                                    if name.startswith("carr_library/")}, "Library baseline package bytes differ.")
    observed = Counter()
    for number, selector in enumerate(suites, 1):
        prefix = folder + "library-" + str(number)
        counts, failures, total = junit(evidence.raw(prefix + ".xml"))
        require(not failures, "Library child has failed/skipped cases: " + repr(failures[:4]))
        module = selector.partition("::")[0][:-3].replace("/", ".")
        compare_counter(counts, flatten({module: expected[module]}), "Library child exact Counter differs.")
        observed.update(counts)
        origins = evidence.json(prefix + "-origins.json")
        same(origins["origins"], functional["origins"], "Library child source identities differ.")
        if number == 1:
            same(origins["private_dlls"], functional["private_native_dlls"],
                 "Library actual model/native DLL receipt differs.")
    compare_counter(observed, flatten(expected), "Complete library50 Counter differs.")
    same(set(functional["private_native_dlls"]), {"msvcp140.dll", "msvcp140_1.dll"},
         "Library private native DLL population differs.")
    payload = evidence.json(installer_dir + "payload-manifest.json")
    for name, record in functional["private_native_dlls"].items():
        require(winpath(record["path"]) == generation / "native-runtime" / "bin" / name,
                "Library native DLL loaded outside its selected generation.")
        same(record["sha256"], payload["files"]["native-runtime/bin/" + name],
             "Library native DLL differs from sealed metadata.")

    child = evidence.json(update_dir + "native-library-process.json")
    same(set(child), {"schema", "source_commit", "manifest_sha256", "returncode",
                      "output_file", "output_bytes", "output_sha256"}, "Library child receipt fields differ.")
    for key, expected_value in {"schema": 1, "source_commit": config["source_commit"],
            "manifest_sha256": inputs["candidate_manifest_sha256"], "returncode": 0,
            "output_file": "native-library-process.log"}.items():
        same(child[key], expected_value, "Retained library child field differs.")
    child_bytes = evidence.raw(update_dir + child["output_file"])
    require(len(child_bytes) <= 2 * 1024**2, "Retained child log exceeds its producer bound.")
    same(child["output_bytes"], len(child_bytes), "Retained child length differs.")
    same(child["output_sha256"], digest(child_bytes), "Retained child digest differs.")

    proof = evidence.json(update_dir + "proof.json")
    for key, value in native.items():
        same(proof.get(key), value, "Managed proof changed its native receipt.")
    for key, expected_value in {"original_source": inputs["original_source"], "original_tree": inputs["original_tree"],
            "previous_tree": inputs["previous_tree"], "candidate_tree": config["source_tree"],
            "original_wheel_sha256": historical["original"]["wheel_sha256"],
            "previous_wheel_sha256": historical["previous"]["wheel_sha256"],
            "candidate_wheel_sha256": current_wheel["wheel_sha256"], "check_count": 15,
            "maintenance_check_count": 4, "actual_three_compiled_generations": True,
            "historical_original_direct_managed_update": "NOT_QUALIFIED",
            "existing_full_sealed_payload_unchanged": True, "audio_transfer_guard": "ENFORCED",
            "audio_free_installed_library_cases": 50}.items():
        same(proof[key], expected_value, "Managed final proof differs: " + key)
    for field, member in (("ordinary_maintenance_receipt_sha256", "original-maintenance.json"),
                          ("disk_budget_sha256", "disk-budget.json"),
                          ("audio_free_library_proof_sha256", "library.json")):
        same(proof[field], digest(evidence.raw(update_dir + member)), "Managed retained proof hash differs.")
    for key in ("original_setup_sha256", "original_manifest_sha256"):
        same(proof[key], maintenance[key], "Final original-generation identity differs.")
    source.check_hashes(proof["source_files_sha256"], exact=[
        "scripts/ci_standard_update.ps1", "packaging/probe_standard_update_windows.py",
        "packaging/probe_standard_recovery_child.py", "src/carr_library/security/standard_recovery.py",
        "scripts/qualify_standard_library.py", "scripts/qualify_standard_library.ps1",
        "src/carr_library/security/standard_installation.py", "src/carr_library/security/standard_windows.py"])
    return {"ordinary_installer": 6, "ordinary_maintenance": 4, "managed_update": 15,
            "installed_library": 50, "library_counter_sha256": counter_digest(observed),
            "historical_public_wheels": historical, "restart": "EXACT_RETAINED_ROLLBACK_RECEIPT",
            "compiled_setups_and_native_model_payloads": "NOT_RETAINED_NOT_INDEPENDENTLY_REHASHED"}


def shell_classification(evidence, source, config, plan):
    directory = ""
    value = evidence.json("standard-qualification-shell.json")
    bound_receipt(value, config)
    spec = plan["post_f169_candidate_overlay"]["shell_classification"]
    same(value["schema"], spec["schema"], "Shell classification schema differs.")
    same(value["status"], "PASS", "Shell classification failed.")
    compare_counter(Counter(value["checks"]), Counter(spec["checks"]), "Shell control Counter differs.")
    for key, expected in spec["expected"].items():
        same(value.get(key), expected, "Shell control field differs: " + key)
    observations = value["observations"]
    same([row["mode"] for row in observations], ["absent", "fixed", "poisoned"],
         "Shell observation modes differ.")
    for row in observations:
        name = "standard-qualification-shell-" + row["mode"] + ".log"
        same(row["output_file"], name, "Shell output names another member.")
        raw = evidence.raw(name)
        require(len(raw) <= 2 * 1024**2, "Shell log exceeds its producer bound.")
        same(row["output_bytes"], len(raw), "Shell raw length differs.")
        same(row["output_sha256"], digest(raw), "Shell raw hash differs.")
        require(type(row["returncode"]) is int, "Shell return code is not an integer.")
        text = raw.decode("utf-8", errors="replace")
        shells = [json.loads(line[len("CARR_SHELL "):], object_pairs_hook=unique, parse_constant=nonfinite)
                  for line in text.splitlines() if line.startswith("CARR_SHELL ")]
        same(shells, [row["shell"]], "Shell observed metadata differs from the raw log.")
        require(type(row["shell"]["version"]) is str and row["shell"]["version"].startswith("5.1."),
                "Expected fixed Windows PowerShell5.1.")
        children = [json.loads(line[len("CARR_PIPELINE_CHILD "):], object_pairs_hook=unique,
                               parse_constant=nonfinite)
                    for line in text.splitlines() if line.startswith("CARR_PIPELINE_CHILD ")]
        if row["mode"] == "absent":
            require(row["returncode"] != 0 and b"CantActivateDocumentInPipeline" in raw,
                    "Old absent-PATHEXT failure was not observed.")
            same(row["python_started"], False, "Absent control started Python.")
            same(row["shell"]["pathext"], ".CPL", "Absent control shell classification differs.")
            same(children, [], "Absent control emitted an unexpected Python marker.")
        else:
            same(row["returncode"], 0, "Fixed shell control failed.")
            same(row["python_started"], True, "Fixed shell control did not start Python.")
            same(row["shell"]["pathext"], ".EXE;.CPL", "Actual fixed-shell classification differs.")
            same(children, [row["child"]], "Retained Python marker differs.")
            for key, expected in {"status": "PASS", "os": "nt", "isolated": True,
                                  "no_bytecode": True}.items():
                same(row["child"][key], expected, "Shell child field differs.")
            require(type(row["child"]["pid"]) is int and row["child"]["pid"] > 0,
                    "Shell child process ID is missing.")
            require(winpath(row["child"]["python"]) == winpath(value["python"]),
                    "Shell child executable identity differs.")
            sha_value(row["tee_sha256"], "Unretained tee digest is missing.")
    hashes = value["source_sha256"]
    expected = {"packaging/probe_standard_update_windows.py",
                "scripts/qualify_standard_library.ps1",
                "scripts/standard_qualification_shell_acceptance.py",
                "installed/security/standard_windows.py"}
    same(set(hashes), expected, "Shell source inventory differs.")
    for name in expected:
        relative_source = ("src/carr_library/security/standard_windows.py"
                           if name == "installed/security/standard_windows.py" else name)
        same(hashes[name], digest(source.raw("carr-library/" + relative_source)),
             "Shell helper/product source differs.")
    qualifier = source.raw("carr-library/scripts/qualify_standard_library.ps1").decode("utf-8")
    start, stop = "function Invoke-Logged {\n", "\nfunction Assert-OfflineRules {"
    require(qualifier.count(start) == qualifier.count(stop) == 1,
            "The selected PowerShell logging function is ambiguous.")
    invoke = qualifier[qualifier.index(start):qualifier.index(stop, qualifier.index(start))]
    same(value["invoke_logged_sha256"], digest(invoke.encode("utf-8")), "Shell exact logging function differs.")
    winpath(value["fixed_shell"])
    winpath(value["python"])
    sha_value(value["fixed_shell_sha256"], "Shell executable hash missing.")
    sha_value(value["python_sha256"], "Shell Python hash missing.")
    return {"controls": 3, "log_hashes": "VERIFIED", "source_files": 4,
            "selected_executable_hashes": "RECORDED_RUNTIME_IDENTITIES_NOT_REHASHED",
            "private_tee_files": "NOT_RETAINED_NOT_INDEPENDENTLY_READ"}


def closed_members(evidence, plan, config=None):
    selected = plan["closed_selection"]
    overlay = plan["post_f169_candidate_overlay"]["closed_selection_additions"]
    roots = selected["root_exact_names"] + overlay["root_exact_names"]
    require(len(roots) == len(set(roots)) == 151, "Closed root file population differs.")
    if config is not None and canonical_mode(config):
        roots = roots + CANONICAL_ROOT_ADDITIONS
        require(len(roots) == len(set(roots)) == 160, "Canonical closed root file population differs.")
        if voice_profiles_mode(config):
            roots = roots + [VOICE_PROFILES_NATIVE["raw_member"], VOICE_PROFILES_NATIVE["proof_member"]]
            require(len(roots) == len(set(roots)) == 162, "Native voice closed root selection differs.")
    mandatory = set(roots)
    mandatory.update("standard-installer/" + name for name in selected["standard_installer"])
    mandatory.update("standard-update/" + name for name in selected["standard_update"])
    mandatory.update("standard-update/" + name for name in overlay["standard_update_exact_names"])
    mandatory.update(selected["standard_additional"]["application_wheel_receipts"])
    translation = selected["translation"]
    mandatory.update(translation["directory"] + "/" + name for name in translation["root"])
    for group in translation["population_directories"]:
        mandatory.update(translation["directory"] + "/" + group + "/" + name
                         for name in translation["population_names"])
    mandatory.update(translation["directory"] + "/" + base + extension
                     for base in translation["native"]["basenames"]
                     for extension in translation["native"]["extensions"])
    readers = selected["reader_interactive"]
    mandatory.update(readers["directory"] + "/" + name for name in readers["names"])
    found = mandatory & evidence.entries.keys()
    missing = sorted(mandatory - evidence.entries.keys())
    selected_names = set(found)
    library_names = {"before-test-dependencies.json", "installed-library.json", "qualification.log",
                     "snapshot.log", "test-dependencies.log"}
    for number in range(1, 7):
        library_names.update("library-" + str(number) + suffix
                             for suffix in (".xml", "-origins.json", ".log"))
    for name in evidence.entries:
        parts = name.split("/")
        if len(parts) == 3 and parts[0] == "standard-update":
            if re.fullmatch(r"standard-library-[0-9a-f]{32}", parts[1]) and parts[2] in library_names:
                selected_names.add(name)
        if len(parts) == 2 and parts[0] == "standard-update":
            if re.fullmatch(r"native-managed-[A-Za-z0-9_-]+\.log", parts[1]):
                selected_names.add(name)
    SUMMARY["inventory"] = {"archive_members": len(evidence.entries),
        "closed_mandatory_members": len(mandatory), "missing_mandatory_members": missing,
        "selected_existing_before_manifest_wheels": len(selected_names),
        "unselected_count": len(evidence.entries) - len(selected_names),
        "oversized_selected": {name: evidence.entries[name].file_size for name in selected_names
                              if evidence.entries[name].file_size > evidence.limits["member_bytes"]}}
    # Hash every selected complete member before summarizing it. Never print
    # entire source/installed logs or replace a Counter check with a log suffix.
    for name in sorted(selected_names):
        raw = evidence.raw(name)
        if name.endswith(".json"):
            parsed = json_bytes(raw)
            SUMMARY["members"][name]["json_kind"] = type(parsed).__name__
        elif name.endswith(".xml"):
            counts, failed, total = junit(raw)
            SUMMARY["members"][name].update(cases=total, function_counter_sha256=counter_digest(counts),
                                            failed_or_skipped_cases=len(failed))
            if failed:
                SUMMARY["members"][name]["failure_examples"] = failed[:4]
        else:
            SUMMARY["members"][name]["text_lines"] = len(evidence.text(name).splitlines())
    require(not missing, "Mandatory main evidence is incomplete: " + repr(missing[:24]))
    return {"root_files": len(roots), "closed_mandatory_members": len(mandatory),
            "selected_complete_members_hashed": len(selected_names),
            "unselected_members_are_not_acceptance_evidence": True}


SUCCESSOR_OVERLAY_PATH = "carr-library/docs/validation/FINAL_MAIN_ARTIFACT_READ_PLAN_POST_F77_20261128.json"
F77_PLAN_BLOB = "955081bda0d4a47d8eff6200a010943da7bd0cf2"
F77_BASE_BINDINGS = [
    {
        "path": ".github/workflows/carr-windows.yml",
        "blob": "3a3c73ca547e6b7b590555657eed0ddc88c6777e",
        "sha256": "ab6cc3ba7d484ccaa7c88a5b6c522c7e416cbae0ec004f0d79f587c422cdd8aa"
    },
    {
        "path": "carr-library/packaging/probe_standard_update_windows.py",
        "blob": "3ac3401e48e937c78142e8d296cb408f32df0429",
        "sha256": "103c1eff3fa1e6d18dedf0dd588c3024eaef4e79f320a1cf9d9a16c9995cb44e"
    },
    {
        "path": "carr-library/scripts/standard_qualification_shell_acceptance.py",
        "blob": "ec240ce21e39f261a09bf4403179be894c548e8d",
        "sha256": "102db305ff704b743f696aad77df7b4d23ba8328dc310b710dff9b443b083d54"
    }
]
F77_REVIEWED_CHANGES = [
    {
        "path": ".github/workflows/carr-windows.yml",
        "before": {
            "blob": "3a3c73ca547e6b7b590555657eed0ddc88c6777e",
            "sha256": "ab6cc3ba7d484ccaa7c88a5b6c522c7e416cbae0ec004f0d79f587c422cdd8aa"
        },
        "after": {
            "blob": "6a826f25a0a4724b5665b3cfbcf34ab97336971d",
            "sha256": "70befd739fd9cac7467fcbfdaf57e0153404d9fd7e843e5edab707aa6c3581fd"
        }
    },
    {
        "path": "carr-library/tests/loopback/test_local_planning.py",
        "before": {
            "blob": "188068d04b2ded11c4c80b402f939d41d9f9c0e8",
            "sha256": "fb375ad6eccf6c2c64d29f61511d7006bb95876376a076f625cd2da423a70a85"
        },
        "after": {
            "blob": "052f67e286ad8fd6eef5ca3274575dd6c177e9ab",
            "sha256": "b4bacd663fc19e945db6b6f1fddff758b1993f7310e673357755ab84482dace7"
        }
    }
]
F77_HISTORY = {
    "source_commit": "f77cdd445c158f3f66d13c03d920418965840d16",
    "source_tree": "88a99ee91806d71dca04c75c0aca8c963f5292e1",
    "run_id": 46078342596,
    "job_id": 140771249163,
    "run_attempt": 1,
    "conclusion": "failure",
    "source_suites_passed": 451,
    "protected_source_cases_passed": 5813,
    "loopback_passed": 12,
    "loopback_failed": 2,
    "later_full_main_qualification": "NOT_RUN"
}
F77_READER_CONFIG = {
    "commit": "c76f65d953a0704d5da373f760bcbbb2aaa3322e",
    "path": "carr-library/scripts/main_artifact_reader.json",
    "blob": "27ca2bc6233a6c222f4ff1cc49cde9753e4b95eb",
    "sha256": "8be43729889e67c6805eb8cdcf548e630d09052a2f4c329d8782d16f40751029",
    "snapshot_path": "carr-library/scripts/main_artifact_reader.f77.json"
}
SOURCE_TARGET_FIELDS = ("source_commit", "source_tree", "run_id", "job_id", "run_attempt")


def resolve_successor_source_map(plan, config, overlay):
    """Accept only this reviewed two-path successor, never a generic override."""
    baseline = plan["post_f169_candidate_overlay"]["expected_source_bindings"]
    rows = [{key: row[key] for key in ("path", "blob", "sha256")} for row in baseline]
    same(rows, F77_BASE_BINDINGS, "The historical plan source map changed.")
    same(overlay["schema"], "carr.final-main-successor-binding-overlay.v1",
         "Successor source-map schema differs.")
    same(overlay["base_plan"], {"path": PLAN_PATH, "blob": F77_PLAN_BLOB},
         "Successor source map names another base plan.")
    same(config["source_blobs"][PLAN_PATH], F77_PLAN_BLOB,
         "The immutable base plan was replaced.")
    same(overlay["previous_candidate"], F77_HISTORY,
         "The failed historical candidate was rebound.")
    same(overlay["previous_reader_config"], F77_READER_CONFIG,
         "The historical reader config was rebound.")
    same(set(overlay["candidate"]), set(SOURCE_TARGET_FIELDS), "Successor target fields differ.")
    for key in SOURCE_TARGET_FIELDS:
        same(overlay["candidate"][key], config[key],
             "Successor source map belongs to another candidate/run/job: " + key)
    require(config["source_commit"] != F77_HISTORY["source_commit"]
            and config["source_tree"] != F77_HISTORY["source_tree"],
            "A successor map cannot relabel the old failed candidate.")
    same(overlay["changes"], F77_REVIEWED_CHANGES,
         "Source map contains an unreviewed path or before/after binding.")
    same(overlay["unchanged_bindings"], F77_BASE_BINDINGS[1:],
         "Unchanged probe/shell bindings were removed or altered.")
    result = {row["path"]: dict(row) for row in rows}
    for change in F77_REVIEWED_CHANGES:
        path = change["path"]
        if path in result:
            same({key: result[path][key] for key in ("blob", "sha256")}, change["before"],
                 "A prior source binding does not match the reviewed change.")
        result[path] = {"path": path, **change["after"]}
    for path, row in result.items():
        same(config["source_blobs"].get(path), row["blob"],
             "Successor config omitted or changed a required source binding: " + path)
    return [result[path] for path in sorted(result)]


def reviewed_plan_bindings(plan, config):
    if canonical_mode(config):
        return reviewed_canonical_plan_bindings(plan, config)
    qc_locator = config.get("post_c31_binding_overlay")
    if qc_locator is not None:
        return reviewed_post_c31_plan_bindings(plan, config, qc_locator)
    repair_locator = config.get("post014_binding_overlay")
    if repair_locator is not None:
        return reviewed_post014_plan_bindings(plan, config, repair_locator)
    locator = config.get("successor_binding_overlay")
    if locator is None:
        # The original f77 reader behavior and plan remain available unchanged.
        return plan["post_f169_candidate_overlay"]["expected_source_bindings"]
    require(type(locator) is dict and set(locator) == {"path", "sha256"},
            "Successor source-map locator fields differ.")
    same(locator["path"], SUCCESSOR_OVERLAY_PATH, "Unexpected source-map overlay path.")
    require(type(locator["sha256"]) is str and HEX64.fullmatch(locator["sha256"]) is not None,
            "Missing exact source-map overlay digest.")
    raw = ROOT.joinpath(*SUCCESSOR_OVERLAY_PATH.split("/")).read_bytes()
    same(digest(raw), locator["sha256"], "Reviewed source-map overlay bytes changed.")
    overlay = json_bytes(raw)
    history = ROOT.joinpath(*F77_READER_CONFIG["snapshot_path"].split("/")).read_bytes()
    same(digest(history), F77_READER_CONFIG["sha256"], "Historical f77 config bytes changed.")
    same(hashlib.sha1(b"blob " + str(len(history)).encode("ascii") + b"\0" + history).hexdigest(),
         F77_READER_CONFIG["blob"], "Historical f77 config Git identity changed.")
    rows = resolve_successor_source_map(plan, config, overlay)
    SUMMARY["source_binding_overlay"] = {
        "path": SUCCESSOR_OVERLAY_PATH, "sha256": digest(raw),
        "previous_failed_source": F77_HISTORY["source_commit"],
        "changed_paths": [row["path"] for row in F77_REVIEWED_CHANGES],
        "required_current_bindings": len(rows)}
    return rows


POST014_OVERLAY_PATH = "carr-library/docs/validation/FINAL_MAIN_ARTIFACT_READ_PLAN_POST_014B_20261128.json"
POST014_HISTORY = {
    "source_commit": "014b128f13d47a900008f8970de4d0024ff0047d",
    "source_tree": "b084ad222fcc966c8fd4d9a6b6d8257f1ee5102b",
    "run_id": 46089514448,
    "job_id": 140806885393,
    "run_attempt": 1,
    "conclusion": "failure",
    "source_suites_total": 451,
    "source_suites_passed": 448,
    "source_suites_failed": 3,
    "complete_source_receipts": 450,
    "complete_source_case_passed": 10797,
    "complete_source_case_failed": 2,
    "assistant_case_starts": 613,
    "assistant_unstarted": 43,
    "assistant_complete_receipt": "ABSENT",
    "loopback_passed": 14,
    "loopback_failed": 0,
    "protected_source_phase": "SKIPPED",
    "later_full_main_qualification": "NOT_RUN",
    "artifact": {
        "id": 15242629034,
        "name": "carr-windows-014b128f13d47a900008f8970de4d0024ff0047d-1",
        "bytes": 304113,
        "sha256": "96deebbd3952c15beaa4faa93c0f70d89e85c704245f225338575bfca3f4205c"
    },
    "decoded_log_sha256": "1a1decd5250c4c2535748cc407d58548afe5491cd92d482c2c13fdebfc7bb01f"
}
POST014_READER_CONFIG = {
    "commit": "3275bed074f3eb886de55af319467735fe0eb00e",
    "path": "carr-library/scripts/main_artifact_reader.json",
    "blob": "c7862ffc86b82dd544b0574375ae22c350cb790e",
    "sha256": "a70ca7b50d82a14cf4616fa3b73ea4d589fdb8e5eb96441d87cae226a4e97492",
    "snapshot_path": "carr-library/scripts/main_artifact_reader.014b.json"
}
POST014_PRIOR_OVERLAY = {
    "path": "carr-library/docs/validation/FINAL_MAIN_ARTIFACT_READ_PLAN_POST_F77_20261128.json",
    "blob": "fb893a801f6f008b64136c021bb6ceee779a87f2",
    "sha256": "742ca4f1cb1c2bcd72a660370ba1c2ac10a3297d57fb588e3cbe91e335cf6ae2"
}
POST014_REVIEWED_CHANGES = [
    {
        "path": "carr-library/scripts/ci_check.py",
        "before": {
            "blob": "5937231e2f3a00a163b0e10b9707df27f279b134",
            "sha256": "fb1d512e25adce4a9bcadeabd280fc8e2d0a0ed417019384934aa1da65c977df"
        },
        "after": {
            "blob": "2d04b9b269ae85c24349ae8d4ad9b295737866fb",
            "sha256": "f337e72d4ee043d6ff01ad3e9124557d7a24823628584bfbcc4bd597e6e170b7"
        }
    },
    {
        "path": "carr-library/scripts/v3_acceptance_oracles.json",
        "before": {
            "blob": "7287a4c1a8d74b6e197fa26c05165e06a909174c",
            "sha256": "f3ddb02cad816213c0ec6447e0987e11ad589e8edea557e3bd3b734c97d8d23f"
        },
        "after": {
            "blob": "b350bdab38415c42d13c69116dd876747e8f0354",
            "sha256": "b4f2c3fe0f58100598830f35f4a485121cade5f9055693ca6a1410a4bc6d9685"
        }
    }
]
PROTECTED_BASE_POPULATIONS = {
    "source_modules": 252, "source_cases": 5813,
    "installed_modules": 239, "installed_cases": 5485}
POST014_POPULATIONS = {
    "source_modules": 252, "source_cases": 5821,
    "installed_modules": 239, "installed_cases": 5493}
POST014_RESOURCE_MODULE = "tests.operations.test_resources"
POST014_RESOURCE_ADDITIONS = {
    "test_unheld_lock_resolver_prefix_after_leaf_deletion_preserves_native_ownership": 2,
    "test_unheld_lock_rejects_caller_namespaces_before_parent_admission": 6
}


def resolve_post014_source_map(plan, config, overlay, previous_config, previous_overlay):
    """Require the exact reviewed repair over the preserved failed014 reader."""
    same({key: previous_config[key] for key in SOURCE_TARGET_FIELDS},
         {key: POST014_HISTORY[key] for key in SOURCE_TARGET_FIELDS},
         "Historical014 reader target changed.")
    previous_rows = resolve_successor_source_map(plan, previous_config, previous_overlay)
    same(overlay["schema"], "carr.final-main-post014-repair-overlay.v1",
         "Post014 source-map schema differs.")
    same(overlay["base_plan"], {"path": PLAN_PATH, "blob": F77_PLAN_BLOB},
         "Post014 source map names another historical base plan.")
    same(overlay["previous_candidate"], POST014_HISTORY,
         "The failed014 candidate was rebound.")
    same(overlay["previous_reader_config"], POST014_READER_CONFIG,
         "Historical014 reader configuration was rebound.")
    same(overlay["previous_source_overlay"], POST014_PRIOR_OVERLAY,
         "Historical014 source overlay was rebound.")
    same(set(overlay["candidate"]), set(SOURCE_TARGET_FIELDS),
         "Post014 target fields differ.")
    for key in SOURCE_TARGET_FIELDS:
        same(overlay["candidate"][key], config[key],
             "Post014 source map belongs to another candidate/run/job: " + key)
    require(config["source_commit"] not in (F77_HISTORY["source_commit"],
                                           POST014_HISTORY["source_commit"])
            and config["source_tree"] not in (F77_HISTORY["source_tree"],
                                              POST014_HISTORY["source_tree"]),
            "A repair map cannot relabel an earlier failed candidate.")
    same(overlay["changes"], POST014_REVIEWED_CHANGES,
         "Post014 source map contains an unreviewed before/after change.")
    same(overlay["unchanged_bindings"], previous_rows,
         "Post014 map removed or changed an earlier required binding.")
    same(overlay["resource_additions"], {
        "source": {POST014_RESOURCE_MODULE: POST014_RESOURCE_ADDITIONS},
        "installed": {POST014_RESOURCE_MODULE: POST014_RESOURCE_ADDITIONS}},
        "Post014 map permits unreviewed resource cases.")
    same(overlay["expected_populations"], POST014_POPULATIONS,
         "Post014 protected totals differ from the exact reviewed addition.")
    expected_pins = dict(previous_config["source_blobs"])
    result = {row["path"]: dict(row) for row in previous_rows}
    for change in POST014_REVIEWED_CHANGES:
        path = change["path"]
        same(expected_pins.get(path), change["before"]["blob"],
             "The historical014 source pin differs: " + path)
        expected_pins[path] = change["after"]["blob"]
        result[path] = {"path": path, **change["after"]}
    same(config["source_blobs"], expected_pins,
         "Post014 source pins contain another change, omission or addition.")
    return [result[path] for path in sorted(result)]


def historical_reader_document(binding):
    """Read only one exact reviewed local history document, without execution."""
    raw = ROOT.joinpath(*relative(binding["snapshot_path"]
                                  if "snapshot_path" in binding else binding["path"]).split("/")).read_bytes()
    require(len(raw) <= 4 * 1024**2, "Historical reader document exceeds its bound.")
    same(digest(raw), binding["sha256"], "Historical reader document bytes changed.")
    same(hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest(),
         binding["blob"], "Historical reader document Git identity changed.")
    return json_bytes(raw)


def reviewed_post014_plan_bindings(plan, config, locator):
    require(type(locator) is dict and set(locator) == {"path", "sha256"},
            "Post014 source-map locator fields differ.")
    same(locator["path"], POST014_OVERLAY_PATH, "Unexpected post014 overlay path.")
    require(type(locator["sha256"]) is str and HEX64.fullmatch(locator["sha256"]) is not None,
            "Missing exact post014 overlay digest.")
    raw = ROOT.joinpath(*POST014_OVERLAY_PATH.split("/")).read_bytes()
    require(len(raw) <= 4 * 1024**2, "Post014 source-map document exceeds its bound.")
    same(digest(raw), locator["sha256"], "Reviewed post014 source-map bytes changed.")
    overlay = json_bytes(raw)
    previous_config = historical_reader_document(POST014_READER_CONFIG)
    previous_overlay = historical_reader_document(POST014_PRIOR_OVERLAY)
    # The original resolver checks the unchanged f77 snapshot and exact014 map.
    previous_rows = reviewed_plan_bindings(plan, previous_config)
    historical_summary = dict(SUMMARY["source_binding_overlay"])
    rows = resolve_post014_source_map(plan, config, overlay,
                                     previous_config, previous_overlay)
    same(previous_rows, overlay["unchanged_bindings"],
         "The resolved historical014 map differs.")
    SUMMARY["source_binding_overlay"] = {
        "path": POST014_OVERLAY_PATH, "sha256": digest(raw),
        "previous_failed_source": POST014_HISTORY["source_commit"],
        "historical_source_binding_overlay": historical_summary,
        "changed_paths": [row["path"] for row in POST014_REVIEWED_CHANGES],
        "required_current_bindings": len(rows),
        "expected_populations": POST014_POPULATIONS}
    return rows


def validate_post014_oracle(previous, current):
    """Permit only the two reviewed additive resource functions in both modes."""
    require(type(previous) is dict and type(current) is dict,
            "Protected oracle must be an object.")
    same(set(current), set(previous), "Protected oracle top-level fields changed.")
    for name in previous:
        if name not in ("source", "installed"):
            same(current[name], previous[name],
                 "A nonpopulation protected oracle field changed: " + name)
    for mode in ("source", "installed"):
        before, after = previous[mode], current[mode]
        require(type(before) is dict and type(after) is dict,
                "Protected oracle mode must be a module object.")
        same(set(after), set(before), "Protected module identities changed: " + mode)
        for population in (before, after):
            for module, functions in population.items():
                require(type(module) is str and type(functions) is dict and functions,
                        "Invalid protected module Counter.")
                require(all(type(name) is str and name
                            and type(count) is int and count > 0
                            for name, count in functions.items()),
                        "Protected function multiplicities must be positive integers.")
        same(len(before), PROTECTED_BASE_POPULATIONS[mode + "_modules"],
             "Historical protected module count differs: " + mode)
        same(sum(sum(rows.values()) for rows in before.values()),
             PROTECTED_BASE_POPULATIONS[mode + "_cases"],
             "Historical protected case count differs: " + mode)
        same(sum(before[POST014_RESOURCE_MODULE].values()), 32,
             "Historical resource population differs: " + mode)
        require(not set(POST014_RESOURCE_ADDITIONS) & set(before[POST014_RESOURCE_MODULE]),
                "A reviewed new resource identity already existed.")
        for module, functions in before.items():
            expected = dict(functions)
            if module == POST014_RESOURCE_MODULE:
                expected.update(POST014_RESOURCE_ADDITIONS)
            same(after[module], expected,
                 "A protected function was removed, changed or added without review: "
                 + mode + ":" + module)
        same(len(after), POST014_POPULATIONS[mode + "_modules"],
             "Current protected module count differs: " + mode)
        same(sum(sum(rows.values()) for rows in after.values()),
             POST014_POPULATIONS[mode + "_cases"],
             "Current protected case count differs: " + mode)
        same(sum(after[POST014_RESOURCE_MODULE].values()), 40,
             "Current resource population differs: " + mode)
    return dict(POST014_POPULATIONS)


def protected_oracle(source, config):
    path = "carr-library/scripts/v3_acceptance_oracles.json"
    current = source.json(path)
    if canonical_mode(config):
        return canonical_protected_oracle(source, config, current)
    if config.get("post_c31_binding_overlay") is not None:
        return protected_post_c31_oracle(source, config, current)
    if config.get("post014_binding_overlay") is None:
        return current, dict(PROTECTED_BASE_POPULATIONS)
    binding = POST014_REVIEWED_CHANGES[1]
    same(binding["path"], path, "Reviewed protected oracle path differs.")
    same(config["source_blobs"].get(path), binding["after"]["blob"],
         "Current protected oracle config pin differs.")
    same(source.entries[path]["sha"], binding["after"]["blob"],
         "Current protected oracle Git identity differs.")
    same(digest(source.raw(path)), binding["after"]["sha256"],
         "Current protected oracle bytes differ.")
    historical = Source(POST014_HISTORY, remote=True)
    previous_raw = historical.raw(path)
    same(historical.entries[path]["sha"], binding["before"]["blob"],
         "Historical014 oracle Git identity differs.")
    same(digest(previous_raw), binding["before"]["sha256"],
         "Historical014 oracle bytes differ.")
    populations = validate_post014_oracle(json_bytes(previous_raw), current)
    SUMMARY["protected_population_extension"] = {
        "previous_source_commit": POST014_HISTORY["source_commit"],
        "previous_oracle": dict(binding["before"]),
        "current_oracle": dict(binding["after"]),
        "resource_additions_per_mode": dict(POST014_RESOURCE_ADDITIONS),
        "all_existing_function_multiplicities_preserved": True,
        "populations": populations}
    historical.unchanged()
    return current, populations


POST_C31_OVERLAY_PATH = "carr-library/docs/validation/FINAL_MAIN_ARTIFACT_READ_PLAN_POST_C31_20261128.json"
POST_C31_HISTORY = {
    "source_commit": "c31e680b15d2334420f6cf19d5587636e948258b",
    "source_tree": "f5766d63cec62a4723191ac10e22da9f7ddeb7f0",
    "run_id": 46099459968,
    "job_id": 140838351981,
    "run_attempt": 1
}
POST_C31_READER_CONFIG = {
    "commit": "ba414f761a864edbe13a7744621ab6619033fd6e",
    "path": "carr-library/scripts/main_artifact_reader.json",
    "blob": "85388ec1f08a4e475bc15030df24ef23588c4117",
    "sha256": "a2190e4875a54de2547836a9b58cdb5dba920c1b94c9579f06660d0dc5a5ebfb",
    "snapshot_path": "carr-library/scripts/main_artifact_reader.c31.json"
}
POST_C31_PRIOR_OVERLAY = {
    "path": "carr-library/docs/validation/FINAL_MAIN_ARTIFACT_READ_PLAN_POST_014B_20261128.json",
    "blob": "b7331b436522c93d103560f27722f3e356338ea3",
    "sha256": "3dc33e35b53426626df1960c2faaf64565e7c7f6e67b6ea16aa54ff54c1e58b0"
}
POST_C31_REVIEWED_CHANGES = [
    {
        "path": "carr-library/scripts/v3_acceptance_oracles.json",
        "before": {
            "blob": "b350bdab38415c42d13c69116dd876747e8f0354",
            "sha256": "b4f2c3fe0f58100598830f35f4a485121cade5f9055693ca6a1410a4bc6d9685"
        },
        "after": {
            "blob": "9db65750aa51b1d7011d535ec00274e1b2d828c5",
            "sha256": "24f1c6f2e29f944d76362a01a699d70164dbda7e7e3bd775e3379b4c4b0855cf"
        }
    }
]
POST_C31_QC_ADDITIONS = {
    "tests.audio.test_local_voice_helper": {
        "test_helper_private_directory_cleanup_waits_for_owned_process_and_reader_settlement": 2,
        "test_private_helper_directory_retries_only_transient_windows_sharing": 2,
        "test_private_helper_directory_does_not_retry_other_cleanup_errors": 3,
        "test_private_helper_directory_refuses_replaced_ownership": 2,
        "test_private_helper_directory_permanent_sharing_error_is_bounded_and_visible": 1
    },
    "tests.audio.test_production_integrity": {
        "test_silence_scanner_crosses_real_block_boundaries": 2,
        "test_silence_scanner_applies_all_channel_threshold_and_exact_length": 8,
        "test_silence_scanner_counts_all_omitted_intervals": 2,
        "test_silence_inspection_rejects_invalid_explicit_criteria_before_io": 18,
        "test_completed_silence_inspection_is_source_bound_contextual_and_read_only": 1,
        "test_completed_silence_rejects_changed_retained_inputs": 3,
        "test_completed_silence_retains_readers_through_mutation_attempt": 3,
        "test_completed_silence_cancellation_keeps_completion_and_receipts": 2,
        "test_completed_silence_requires_expected_run_and_manifest_selection": 2,
        "test_silence_context_rejects_resealed_out_of_bounds_timeline": 4,
        "test_silence_inspection_preserves_legacy_completed_replay": 1,
        "test_silence_report_formatter_rejects_unbounded_or_forged_summary": 4
    },
    "tests.e2e.test_audio_cli_resources": {
        "test_silence_cli_requires_selected_completion_and_both_explicit_criteria": 6,
        "test_silence_cli_refuses_unrelated_rendering_or_runtime_authority": 7,
        "test_silence_cli_cannot_share_a_command_with_another_operation": 4,
        "test_silence_cli_real_completed_pcm_report_preserves_all_retained_bytes": 1,
        "test_silence_cli_cancel_restores_handler_without_a_partial_complete_report": 2,
        "test_silence_cli_invalid_completion_is_reported_without_repair_or_engine_start": 1
    },
    "tests.ui.test_audio_studio": {
        "test_completed_audio_inspection_is_real_read_only_and_keeps_render_result": 1,
        "test_reopened_studio_inspects_current_run_without_saved_absolute_output_authority": 1,
        "test_completed_inspection_refuses_a_newer_source_or_plan_without_replacing_audio": 3,
        "test_completed_inspection_refuses_an_unbound_selection_before_backend_work": 4,
        "test_completed_inspection_cancels_the_real_scan_and_preserves_the_old_result": 1,
        "test_completed_inspection_never_steals_the_existing_render_lock": 1,
        "test_real_inspection_stops_when_its_controller_binding_changes": 3,
        "test_inspection_report_export_retains_create_only_and_bound_approval": 1,
        "test_inspection_report_export_cannot_modify_production_project_or_original": 6,
        "test_inspection_export_keeps_previous_destination_after_change_or_cancel": 2,
        "test_native_inspection_criteria_reject_invalid_or_implicit_numeric_values": 5,
        "test_native_inspection_criteria_use_explicit_units_and_accept_finite_boundaries": 1,
        "test_inspection_export_refuses_changed_media_even_with_unchanged_completion": 2,
        "test_inspection_export_holds_all_real_readers_through_commit_and_keeps_late_cleanup_visible": 1,
        "test_studio_inspection_dispatches_real_worker_and_displays_only_its_retained_report": 1,
        "test_studio_inspection_refuses_unapplied_native_edits_without_capturing_or_rendering": 2,
        "test_studio_inspection_cancelled_setup_starts_no_worker_and_keeps_previous_result": 1,
        "test_running_native_inspection_reaches_real_cancellation_when_current_owner_changes": 2,
        "test_studio_late_inspection_completion_cannot_replace_a_newer_owner": 3,
        "test_studio_inspection_export_runs_verification_and_publication_on_existing_worker": 1,
        "test_studio_inspection_export_rechecks_current_owner_after_each_native_boundary": 2,
        "test_studio_inspection_export_refuses_owned_audio_before_native_replacement_approval": 1
    }
}
POST_C31_OLD_MODULE_CASES = {
    "tests.audio.test_local_voice_helper": 67,
    "tests.audio.test_production_integrity": 12,
    "tests.e2e.test_audio_cli_resources": 9,
    "tests.ui.test_audio_studio": 60
}
POST_C31_POPULATIONS = {
    "source_modules": 252,
    "source_cases": 5947,
    "installed_modules": 239,
    "installed_cases": 5619
}


def resolve_post_c31_source_map(plan, config, overlay, previous_config, previous_overlay,
                                older_config, older_overlay):
    """Admit only the finite silence-inspection and cleanup extension over c31."""
    same({key: previous_config[key] for key in SOURCE_TARGET_FIELDS},
         POST_C31_HISTORY, "Historical c31 reader target changed.")
    previous_rows = resolve_post014_source_map(
        plan, previous_config, previous_overlay, older_config, older_overlay)
    same(overlay["schema"], "carr.final-main-post-c31-silence-overlay.v1",
         "Post-c31 source-map schema differs.")
    same(overlay["base_plan"], {"path": PLAN_PATH, "blob": F77_PLAN_BLOB},
         "Post-c31 source map names another historical base plan.")
    same(overlay["previous_candidate"], POST_C31_HISTORY,
         "The c31 baseline candidate was rebound.")
    same(overlay["previous_reader_config"], POST_C31_READER_CONFIG,
         "Historical c31 reader configuration was rebound.")
    same(overlay["previous_source_overlay"], POST_C31_PRIOR_OVERLAY,
         "Historical c31 source overlay was rebound.")
    same(set(overlay["candidate"]), set(SOURCE_TARGET_FIELDS),
         "Post-c31 target fields differ.")
    for key in SOURCE_TARGET_FIELDS:
        same(overlay["candidate"][key], config[key],
             "Post-c31 source map belongs to another candidate/run/job: " + key)
    require(config["source_commit"] not in (F77_HISTORY["source_commit"],
                                           POST014_HISTORY["source_commit"],
                                           POST_C31_HISTORY["source_commit"])
            and config["source_tree"] not in (F77_HISTORY["source_tree"],
                                              POST014_HISTORY["source_tree"],
                                              POST_C31_HISTORY["source_tree"]),
            "A QC source map cannot relabel an earlier candidate.")
    require(config.get("post014_binding_overlay") is None
            and config.get("successor_binding_overlay") is None,
            "The post-c31 reader must select exactly one current overlay.")
    same(overlay["changes"], POST_C31_REVIEWED_CHANGES,
         "Post-c31 source map contains an unreviewed before/after change.")
    same(overlay["unchanged_bindings"], previous_rows,
         "Post-c31 map removed or changed an earlier required binding.")
    same(overlay["qc_additions"], {
        "source": POST_C31_QC_ADDITIONS, "installed": POST_C31_QC_ADDITIONS},
        "Post-c31 map permits unreviewed inspection cases.")
    same(overlay["expected_populations"], POST_C31_POPULATIONS,
         "Post-c31 protected totals differ from the exact reviewed additions.")
    expected_pins = dict(previous_config["source_blobs"])
    result = {row["path"]: dict(row) for row in previous_rows}
    for change in POST_C31_REVIEWED_CHANGES:
        path = change["path"]
        same(expected_pins.get(path), change["before"]["blob"],
             "The historical c31 source pin differs: " + path)
        expected_pins[path] = change["after"]["blob"]
        result[path] = {"path": path, **change["after"]}
    same(config["source_blobs"], expected_pins,
         "Post-c31 source pins contain another change, omission or addition.")
    return [result[path] for path in sorted(result)]


def reviewed_post_c31_plan_bindings(plan, config, locator):
    require(type(locator) is dict and set(locator) == {"path", "sha256"},
            "Post-c31 source-map locator fields differ.")
    same(locator["path"], POST_C31_OVERLAY_PATH, "Unexpected post-c31 overlay path.")
    require(type(locator["sha256"]) is str and HEX64.fullmatch(locator["sha256"]) is not None,
            "Missing exact post-c31 overlay digest.")
    raw = ROOT.joinpath(*POST_C31_OVERLAY_PATH.split("/")).read_bytes()
    require(len(raw) <= 4 * 1024**2, "Post-c31 source-map document exceeds its bound.")
    same(digest(raw), locator["sha256"], "Reviewed post-c31 source-map bytes changed.")
    overlay = json_bytes(raw)
    previous_config = historical_reader_document(POST_C31_READER_CONFIG)
    previous_overlay = historical_reader_document(POST_C31_PRIOR_OVERLAY)
    older_config = historical_reader_document(POST014_READER_CONFIG)
    older_overlay = historical_reader_document(POST014_PRIOR_OVERLAY)
    # The existing resolvers retain all f77,014 and c31 snapshot checks.
    previous_rows = reviewed_plan_bindings(plan, previous_config)
    historical_summary = dict(SUMMARY["source_binding_overlay"])
    rows = resolve_post_c31_source_map(
        plan, config, overlay, previous_config, previous_overlay,
        older_config, older_overlay)
    same(previous_rows, overlay["unchanged_bindings"],
         "The resolved historical c31 map differs.")
    SUMMARY["source_binding_overlay"] = {
        "path": POST_C31_OVERLAY_PATH, "sha256": digest(raw),
        "previous_source_commit": POST_C31_HISTORY["source_commit"],
        "historical_source_binding_overlay": historical_summary,
        "changed_paths": [row["path"] for row in POST_C31_REVIEWED_CHANGES],
        "required_current_bindings": len(rows),
        "expected_populations": POST_C31_POPULATIONS}
    return rows


def validate_post_c31_oracle(previous, current):
    """Preserve every old Counter and permit only reviewed QC/cleanup names."""
    require(type(previous) is dict and type(current) is dict,
            "Protected oracle must be an object.")
    same(set(current), set(previous), "Protected oracle top-level fields changed.")
    for name in previous:
        if name not in ("source", "installed"):
            same(current[name], previous[name],
                 "A nonpopulation protected oracle field changed: " + name)
    for mode in ("source", "installed"):
        before, after = previous[mode], current[mode]
        require(type(before) is dict and type(after) is dict,
                "Protected oracle mode must be a module object.")
        same(set(after), set(before), "Protected module identities changed: " + mode)
        for population in (before, after):
            for module, functions in population.items():
                require(type(module) is str and type(functions) is dict and functions,
                        "Invalid protected module Counter.")
                require(all(type(name) is str and name
                            and type(count) is int and count > 0
                            for name, count in functions.items()),
                        "Protected function multiplicities must be positive integers.")
        same(len(before), POST014_POPULATIONS[mode + "_modules"],
             "Historical c31 protected module count differs: " + mode)
        same(sum(sum(rows.values()) for rows in before.values()),
             POST014_POPULATIONS[mode + "_cases"],
             "Historical c31 protected case count differs: " + mode)
        for module, additions in POST_C31_QC_ADDITIONS.items():
            same(sum(before[module].values()), POST_C31_OLD_MODULE_CASES[module],
                 "Historical reviewed-owner population differs: " + mode + ":" + module)
            require(not set(additions) & set(before[module]),
                    "A reviewed new inspection identity already existed.")
        for module, functions in before.items():
            expected = dict(functions)
            expected.update(POST_C31_QC_ADDITIONS.get(module, {}))
            same(after[module], expected,
                 "A protected function was removed, changed or added without review: "
                 + mode + ":" + module)
        same(len(after), POST_C31_POPULATIONS[mode + "_modules"],
             "Current protected module count differs: " + mode)
        same(sum(sum(rows.values()) for rows in after.values()),
             POST_C31_POPULATIONS[mode + "_cases"],
             "Current protected case count differs: " + mode)
        for module, additions in POST_C31_QC_ADDITIONS.items():
            same(sum(after[module].values()),
                 POST_C31_OLD_MODULE_CASES[module] + sum(additions.values()),
                 "Current reviewed-owner population differs: " + mode + ":" + module)
    return dict(POST_C31_POPULATIONS)


def protected_post_c31_oracle(source, config, current):
    path = "carr-library/scripts/v3_acceptance_oracles.json"
    binding = POST_C31_REVIEWED_CHANGES[0]
    same(binding["path"], path, "Reviewed inspection oracle path differs.")
    same(config["source_blobs"].get(path), binding["after"]["blob"],
         "Current inspection oracle config pin differs.")
    same(source.entries[path]["sha"], binding["after"]["blob"],
         "Current inspection oracle Git identity differs.")
    same(digest(source.raw(path)), binding["after"]["sha256"],
         "Current inspection oracle bytes differ.")
    historical = Source(POST_C31_HISTORY, remote=True)
    previous_raw = historical.raw(path)
    same(historical.entries[path]["sha"], binding["before"]["blob"],
         "Historical c31 oracle Git identity differs.")
    same(digest(previous_raw), binding["before"]["sha256"],
         "Historical c31 oracle bytes differ.")
    populations = validate_post_c31_oracle(json_bytes(previous_raw), current)
    SUMMARY["protected_population_extension"] = {
        "previous_source_commit": POST_C31_HISTORY["source_commit"],
        "previous_oracle": dict(binding["before"]),
        "current_oracle": dict(binding["after"]),
        "qc_additions_per_mode": POST_C31_QC_ADDITIONS,
        "all_existing_function_multiplicities_preserved": True,
        "populations": populations}
    historical.unchanged()
    return current, populations


# These exact source and collection values were independently reconciled at
# eedbe512b236edceeddaf7b7596490e935841d86. Actual candidate/run/artifact
# targets remain unbound in the separate input. No caller may replace these pins.
CANONICAL_OVERLAY_PATH = "carr-library/docs/validation/FINAL_MAIN_ARTIFACT_READ_PLAN_CANONICAL_20261128.json"
CANONICAL_WHEEL_PATH = "carr-library/docs/validation/FINAL_MAIN_PUBLIC_WHEEL_READ_CANONICAL_20261128.json"
CANONICAL_ROOT_ADDITIONS = [
    "expected-runtime-sbom.cdx.json",
    "expected-runtime-sbom-proof.json",
    "installed-spelling-component.json",
    "full-bundle-spelling-component.json",
    "current-source-binding-before.json",
    "current-source-binding-after.json",
    "current-installed-binding-before.json",
    "current-installed-binding-after.json",
    "spelling-component-repack.txt"
]
CANONICAL_HISTORY_FILES = [
    {
        "path": "carr-library/docs/validation/FINAL_MAIN_ARTIFACT_READ_PLAN_POST_014B_20261128.json",
        "blob": "b7331b436522c93d103560f27722f3e356338ea3",
        "sha256": "3dc33e35b53426626df1960c2faaf64565e7c7f6e67b6ea16aa54ff54c1e58b0"
    },
    {
        "path": "carr-library/docs/validation/FINAL_MAIN_ARTIFACT_READ_PLAN_POST_C31_20261128.json",
        "blob": "3169b604ccb218eff67423bdb5e79d97daf04c86",
        "sha256": "ad84a68828a80f5079dd16a2b21088cd4786ef72fa40c75499aaa6386af403e2"
    },
    {
        "path": "carr-library/docs/validation/FINAL_MAIN_ARTIFACT_READ_PLAN_POST_F77_20261128.json",
        "blob": "fb893a801f6f008b64136c021bb6ceee779a87f2",
        "sha256": "742ca4f1cb1c2bcd72a660370ba1c2ac10a3297d57fb588e3cbe91e335cf6ae2"
    },
    {
        "path": "carr-library/docs/validation/FINAL_MAIN_PUBLIC_WHEEL_READ_POST_C31_20261128.json",
        "blob": "721e7c8485677b79fbbed23f40bc3b66046b2027",
        "sha256": "1a52cd6a017356da35f5de7f580704d05b9d7ed97c31de7372884edc09a62b53"
    },
    {
        "path": "carr-library/scripts/main_artifact_reader.014b.json",
        "blob": "c7862ffc86b82dd544b0574375ae22c350cb790e",
        "sha256": "a70ca7b50d82a14cf4616fa3b73ea4d589fdb8e5eb96441d87cae226a4e97492"
    },
    {
        "path": "carr-library/scripts/main_artifact_reader.c31.json",
        "blob": "85388ec1f08a4e475bc15030df24ef23588c4117",
        "sha256": "a2190e4875a54de2547836a9b58cdb5dba920c1b94c9579f06660d0dc5a5ebfb"
    },
    {
        "path": "carr-library/scripts/main_artifact_reader.f77.json",
        "blob": "27ca2bc6233a6c222f4ff1cc49cde9753e4b95eb",
        "sha256": "8be43729889e67c6805eb8cdcf548e630d09052a2f4c329d8782d16f40751029"
    },
    {
        "path": "carr-library/scripts/main_artifact_reader.precanonical.json",
        "blob": "6194de9dd6c0a388d95ac0cf66458e0022b4d58b",
        "sha256": "239fd3b8eea67a3b6a8fa6057b0a091088771340ed55ef69399e918f3e75abb6"
    }
]
CANONICAL_REVIEWED_BINDINGS = [
    {
        "path": ".github/workflows/carr-windows.yml",
        "blob": "2122f7a0d126e22bd420966968e01c3279476406",
        "sha256": "60f08a02d03651c757f16677c56c2ec13347c39173795d2e25d80c59e70a51b7"
    },
    {
        "path": "carr-library/docs/validation/FINAL_MAIN_ARTIFACT_READ_PLAN_20261127.json",
        "blob": "955081bda0d4a47d8eff6200a010943da7bd0cf2",
        "sha256": "3bc923d20fe3848c0615313dac6ff20b25062b0fa3b8f0010f11c35f7646e188"
    },
    {
        "path": "carr-library/packaging/build_windows_bundle.py",
        "blob": "c1537000fcce4cc7e07f297967c49b6dbd7003c1",
        "sha256": "4407c54763341669280b58ab1fdd026cc67135a271b11c8a39b8e63a96f484b5"
    },
    {
        "path": "carr-library/packaging/probe_standard_update_windows.py",
        "blob": "3ac3401e48e937c78142e8d296cb408f32df0429",
        "sha256": "103c1eff3fa1e6d18dedf0dd588c3024eaef4e79f320a1cf9d9a16c9995cb44e"
    },
    {
        "path": "carr-library/packaging/source_wheel.py",
        "blob": "bba3d0cda29b475d51347434d832af9187840547",
        "sha256": "fbac5259cba4dc89269d114482f2f0af8ae464ecac84e2505860263f64375d85"
    },
    {
        "path": "carr-library/packaging/spellcheck-sbom.json",
        "blob": "512da9a43eaf2f0c9e7ab58ffdf55cea3b82851c",
        "sha256": "013e3087790ac1e003c09c1e8195becbde5c786de37c92afcf902e845d6d2016"
    },
    {
        "path": "carr-library/packaging/spellcheck.lock",
        "blob": "bfb377fc44e6b10a0645e0ed5c414431fa687d93",
        "sha256": "48298b3334d9c85f80a7ac1432825d8f493cb6f696d658ee9697dd472106e6da"
    },
    {
        "path": "carr-library/packaging/windows-integrated-cp311.lock",
        "blob": "d2ced1652d80b33680a7247ca1afa47fd271d8f4",
        "sha256": "12d587307f4ca4ebfadc881726ee9f0710b2f58af797fdebd5d4a732cc803edd"
    },
    {
        "path": "carr-library/packaging/windows-integrated-sbom.cdx.json",
        "blob": "6b6b40dfa5689d3b9a9f2229a36adee29c0ead5a",
        "sha256": "a8e0dd50c3eeb598c6b33f00057aea9fed4749367b434796be57813eac9e6a79"
    },
    {
        "path": "carr-library/pyproject.toml",
        "blob": "fbd760b50129533fc3a42e9a0ad88d34c662c68c",
        "sha256": "c0c05f0eddb51964c9346b1eaa8457f684c1350ac5a1f5c18f314d6a5058fbc4"
    },
    {
        "path": "carr-library/scripts/assistant_interactive_acceptance_oracle.json",
        "blob": "5dd9328ec9cac5b2d00de3ea38328ddc36b87617",
        "sha256": "4f416bb58d7931a9c2d2d9042a40fea5c35867c8418cc93eed5925f5cb7fe261"
    },
    {
        "path": "carr-library/scripts/ci_check.py",
        "blob": "2ba4aedcfc54952f1111a81f27ca3290201045f7",
        "sha256": "ee91d04defed67f22b990ae409779c553b03bf8835668d6259fe8f3aeeae86c8"
    },
    {
        "path": "carr-library/scripts/ci_standard_installer.ps1",
        "blob": "f1c00bcdb02b520316d2d9832f0ce4ce61bd2905",
        "sha256": "4f3a33aee06fd2d471f710ee6ed6db57623a2db6fcd644c2c25a4a643e4304d1"
    },
    {
        "path": "carr-library/scripts/ci_standard_update.ps1",
        "blob": "0c949fa71eb4e3ebc9e542a42f7f4334347f9e5b",
        "sha256": "0fd46978c914302545533b9d6faa708475f4830b77b9112fa15f6d9ab224fa7a"
    },
    {
        "path": "carr-library/scripts/ci_watchdog.py",
        "blob": "10482b73dca31ab90796f4c2c2dcc105c20c9969",
        "sha256": "e02be6a6c3406bdf1d9d4c24673363894d03a1ee7948b3b77d6b20fcc2bfc057"
    },
    {
        "path": "carr-library/scripts/current_source_binding.json",
        "blob": "18d33e57f6a8916f62ac7cbfd93ec4ea045ce612",
        "sha256": "2a9262c87131f8a14d39bb5620b0d9a589480b28d7e2187260d1e3326441c4ae"
    },
    {
        "path": "carr-library/scripts/current_source_binding.py",
        "blob": "88f7f89a900c4f317e85e64fcc3e8ada8255d1cb",
        "sha256": "1ee4eb2f0620625a41cbb92d2e8ab9607dc1c7f8865db1cacda3aafc96806f91"
    },
    {
        "path": "carr-library/scripts/local_translation_acceptance.py",
        "blob": "a8b9da58abd0692b4c2d6cfcb93639fe63a7eee9",
        "sha256": "7c40cb00b44c1c7d9e4bb2abc09ace5eaeebef3f5c355675a0fcb5a8de3b9a96"
    },
    {
        "path": "carr-library/scripts/local_translation_oracles.json",
        "blob": "1a47e740f1e02a76bc0b92751ccf597d67adfbe7",
        "sha256": "7f593b89512bb298c145bbfc92da83e5d58272120907b4adaab586850b6a1ec8"
    },
    {
        "path": "carr-library/scripts/qualify_reader_appearance.py",
        "blob": "ddb136cfe174c4a92b381c14e1d3ce28b93fd0e9",
        "sha256": "e4a50794feea26348efccc0ef59ce1bc5cd818eff005236f005571a4d680c042"
    },
    {
        "path": "carr-library/scripts/qualify_standard_library.py",
        "blob": "47e868ebfd69cab27a395cda436a4eece1c60643",
        "sha256": "2d27dfb2266e8ddccc530066be985e61d267695f48ff32acdae8a87ed9b219a0"
    },
    {
        "path": "carr-library/scripts/r7_native_gate.py",
        "blob": "29e75a6415eb914894e9aec62b87b315ccb97f16",
        "sha256": "45fc302646b0c6c4e6fa0783fabe6fafcecf43477360da137286c81af6353a5e"
    },
    {
        "path": "carr-library/scripts/r7_native_oracles.json",
        "blob": "41ef518188776ad2624b0945f339f50a43bf44a3",
        "sha256": "0810b01b5b6952a59c634f38fce9c00997fadbbcacc6455bd8e00a7a32fee6ba"
    },
    {
        "path": "carr-library/scripts/reader_appearance_acceptance_oracle.json",
        "blob": "a63625ec4911c9258927fff5dd8f32e7efe9f665",
        "sha256": "b9fa9c2723147856c443e46471af52a66541baf549419ec997503017a7bb302f"
    },
    {
        "path": "carr-library/scripts/reader_interactive_native_gate.py",
        "blob": "7e415972d50ae4851934e60e585b739add6242e4",
        "sha256": "4d2a23ea94e0fb5c14c3ddf987eaf258cc77e8f4a6f8d913fa485f115dfdac2b"
    },
    {
        "path": "carr-library/scripts/repack_spellcheck.py",
        "blob": "bef41d77b934540e37ad64624f69279d15a3c802",
        "sha256": "e4ec44a833022e669a5e00500db61fe5b87f2d9b83d04e6b3ce7c1a129fbc59d"
    },
    {
        "path": "carr-library/scripts/standard_qualification_shell_acceptance.py",
        "blob": "ec240ce21e39f261a09bf4403179be894c548e8d",
        "sha256": "102db305ff704b743f696aad77df7b4d23ba8328dc310b710dff9b443b083d54"
    },
    {
        "path": "carr-library/scripts/translation_scope_acceptance.py",
        "blob": "60d841da5b74fde0ee8491899c12aa516b461851",
        "sha256": "a27bcea6d5570cab5764828c861c033e75e8906d397b3daed1794add82aa3f82"
    },
    {
        "path": "carr-library/scripts/translation_scope_oracles.json",
        "blob": "2f2f032e4e3b8d3263e1a7bec1e5fe731bfab9d2",
        "sha256": "d3a99994e83ccf97eb0dd7228fbfd189a8b98b2be29bafda915acb0abb10b046"
    },
    {
        "path": "carr-library/scripts/v3_acceptance_oracles.json",
        "blob": "5e310a4a3ce5636762dc163b58447f22e7214576",
        "sha256": "b4f7c9158e2fbcd6a33bb2490335d5e16fefbedf2e515c4d497b57c437ca6a96"
    },
    {
        "path": "carr-library/src/carr_library/reader/spellcheck_backend.json",
        "blob": "f02de9d16fd8210a644ff383543081f63fb2a2c4",
        "sha256": "6f5020e040603f8f29fc83c99c8d121b9ef80b1f855bc72904317c820809462b"
    },
    {
        "path": "carr-library/tests/loopback/test_local_planning.py",
        "blob": "052f67e286ad8fd6eef5ca3274575dd6c177e9ab",
        "sha256": "b4bacd663fc19e945db6b6f1fddff758b1993f7310e673357755ab84482dace7"
    }
]
CANONICAL_POPULATIONS = {
    "source_modules": 548,
    "source_cases": 13196,
    "source_selectors": 550,
    "installed_modules": 421,
    "installed_cases": 10296,
    "installed_selectors": 425
}
CANONICAL_CENSUS_SHA256 = "4f8b368dd6d769044859fe625970bc98608edbb64dd9ab7ca78a8b74f70896d1"
CANONICAL_COLLECTION_RECEIPTS = [
    {
        "path": "carr-library/docs/evidence/canonical-final-selected-census-20261128.json",
        "blob": "c2e678c76900e1953d4a6e2132ec1b528ac4b2c8",
        "sha256": "13dffc4288ab90ac4bdacb3b93dcce60d5a02406f40e30fd75f0d9a1c1a8fc8a"
    },
    {
        "path": "carr-library/docs/evidence/canonical-complete-module-functions-20261128.json",
        "blob": "cbc2a6b6d9204082a039a6c089cbb1b7e05bce61",
        "sha256": "10078ff739b5e7547f741e381eec0bf2ff20fe2450d149a820bec50b34ba4af9"
    },
    {
        "path": "carr-library/docs/evidence/canonical-complete-qualified-functions-20261128.json",
        "blob": "ab0d34b978c327b6379a97d051af7e488607483d",
        "sha256": "a6f1c6a7244f4c5000941dd88bf11b3e926965355099ce476dddeb45db15cd35"
    },
    {
        "path": "carr-library/docs/evidence/canonical-complete-collection-reconciliation-20261128.json",
        "blob": "aa54dd6a06c89660f19ff3abb6109527be817fba",
        "sha256": "d4f233b7d829318163a7220720fa1d0f13dbf6f909fe129319ba41d585ed87b7"
    }
]
CANONICAL_METADATA = {}
CANONICAL_BASE_PLAN_SHA256 = "3bc923d20fe3848c0615313dac6ff20b25062b0fa3b8f0010f11c35f7646e188"


def same_json_data(actual, expected, reason):
    """Compare nested JSON types as well as values, including bool versus int."""
    same(canonical(actual), canonical(expected), reason)


def canonical_mode(config):
    return config.get("canonical_binding_overlay") is not None


def checked_metadata(path, checksum, *, blob=None):
    """Read only a fixed reviewed local JSON declaration; never execute it."""
    relative(path)
    sha_value(checksum, "A reviewed metadata SHA256 is required.")
    filename = ROOT.joinpath(*path.split("/"))
    info = filename.lstat()
    require(stat.S_ISREG(info.st_mode) and not filename.is_symlink()
            and not getattr(info, "st_file_attributes", 0) & 0x400
            and filename.resolve(strict=True).is_relative_to(ROOT.resolve(strict=True)),
            "Reviewed metadata is not an ordinary local file.")
    require(0 < info.st_size <= 4 * 1024**2, "Reviewed metadata exceeds its finite read bound.")
    with filename.open("rb") as stream:
        raw = stream.read(4 * 1024**2 + 1)
    require(len(raw) == info.st_size, "Reviewed metadata changed while being read.")
    same(digest(raw), checksum, "Reviewed metadata bytes changed: " + path)
    if blob is not None:
        same(hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest(),
             blob, "Reviewed metadata Git identity changed: " + path)
    prior = CANONICAL_METADATA.setdefault(path, raw)
    same(raw, prior, "Reviewed metadata changed between validation phases.")
    return json_bytes(raw)


def canonical_overlay(config):
    locator = config.get("canonical_binding_overlay")
    require(type(locator) is dict and set(locator) == {"path", "sha256"},
            "Canonical source-map locator fields differ.")
    same(locator["path"], CANONICAL_OVERLAY_PATH, "Unexpected canonical source-map path.")
    return checked_metadata(locator["path"], locator["sha256"])


def validate_counter_population(population, reason):
    require(type(population) is dict and 0 < len(population) <= 3000, reason)
    total = 0
    for module, functions in population.items():
        require(type(module) is str and len(module) <= 1000
                and all(part.isidentifier() for part in module.split("."))
                and type(functions) is dict and bool(functions), reason)
        for name, count in functions.items():
            require(type(name) is str and name.isidentifier()
                    and type(count) is int and 0 < count <= 100000, reason)
            total += count
    require(0 < total <= 200000, reason)
    return total


def qualified_owner(classname, modules):
    require(type(classname) is str and 0 < len(classname) <= 1000
            and all(part.isidentifier() for part in classname.split(".")),
            "Malformed class-qualified test owner.")
    candidates = [module for module in modules
                  if classname == module or classname.startswith(module + ".")]
    require(bool(candidates), "Unknown class-qualified test module: " + classname)
    longest = max(map(len, candidates))
    owners = [module for module in candidates if len(module) == longest]
    require(len(owners) == 1, "Ambiguous class-qualified test module.")
    return owners[0]


def normalize_qualified_counter(observed, modules):
    require(type(observed) in (dict, Counter) and bool(observed),
            "Missing complete class-qualified Counter.")
    result = Counter()
    for key, count in observed.items():
        require(type(key) is str and key.count("::") == 1
                and type(count) is int and count > 0,
                "Malformed class-qualified test Counter.")
        classname, function = key.split("::")
        require(function.isidentifier(), "Malformed class-qualified function.")
        owner = qualified_owner(classname, modules)
        result[owner + "::" + function] += count
    return result


def validated_qualified_map(population, qualified):
    validate_counter_population(population, "Invalid module test population.")
    validate_counter_population(qualified, "Invalid collected class-qualified population.")
    observed = flatten(qualified)
    normalized = normalize_qualified_counter(observed, population)
    compare_counter(normalized, flatten(population),
                    "Collected class-qualified identities differ from the module oracle.")
    return observed


def canonical_census(oracle, overlay, *, expected_populations=CANONICAL_POPULATIONS,
                     expected_digest=CANONICAL_CENSUS_SHA256):
    require(type(oracle) is dict and {"source", "installed"} <= set(oracle),
            "Missing canonical protected populations.")
    same(set(overlay["qualified_functions"]), {"source", "installed"},
         "Canonical qualified population fields differ.")
    measured = {}
    for mode in ("source", "installed"):
        measured[mode + "_modules"] = len(oracle[mode])
        measured[mode + "_cases"] = validate_counter_population(
            oracle[mode], "Invalid canonical " + mode + " population.")
        validated_qualified_map(oracle[mode], overlay["qualified_functions"][mode])
        for key in (mode + "_modules", mode + "_cases"):
            same(measured[key], expected_populations[key], "Canonical observed population differs: " + key)
    expected_paths = {module.replace(".", "/") + ".py"
                      for mode in ("source", "installed") for module in oracle[mode]}
    same(set(overlay["test_blobs"]), expected_paths,
         "The collected test-file source inventory is incomplete or excessive.")
    for path, blob in overlay["test_blobs"].items():
        relative(path)
        require(type(blob) is str and HEX40.fullmatch(blob) is not None,
                "A collected test-file Git binding is missing.")
    actual_digest = digest(canonical({
        "qualified_functions": overlay["qualified_functions"],
        "test_blobs": overlay["test_blobs"]}).encode("utf-8"))
    same(actual_digest, expected_digest, "The reviewed complete qualified census changed.")
    return measured


def validate_canonical_source_map(plan, config, overlay, *,
                                  reviewed_bindings=CANONICAL_REVIEWED_BINDINGS,
                                  reviewed_populations=CANONICAL_POPULATIONS,
                                  census_digest=CANONICAL_CENSUS_SHA256,
                                  collection_receipts=CANONICAL_COLLECTION_RECEIPTS):
    require(type(overlay) is dict and set(overlay) == {
        "schema", "status", "base_plan", "history_files", "candidate",
        "source_bindings", "expected_populations", "source_selectors",
        "installed_selectors", "qualified_functions", "test_blobs",
        "census_sha256", "collection_receipts", "root_exact_additions"},
        "Canonical declaration fields differ.")
    same(overlay["schema"], "carr.final-main-canonical-composition-overlay.v1",
         "Canonical declaration schema differs.")
    same(overlay["status"], "REVIEWED_SOURCE_AND_OBSERVED_COLLECTION",
         "NOT_READY: canonical source and observed collection are not finalized.")
    require(not any(config.get(key) is not None for key in (
        "successor_binding_overlay", "post014_binding_overlay", "post_c31_binding_overlay")),
        "Canonical and historical locators cannot be combined.")
    same(overlay["base_plan"], {"path": PLAN_PATH, "blob": F77_PLAN_BLOB},
         "The historical base plan was replaced.")
    historical_rows = [{key: row[key] for key in ("path", "blob", "sha256")}
                       for row in plan["post_f169_candidate_overlay"]["expected_source_bindings"]]
    same(historical_rows, F77_BASE_BINDINGS, "The historical plan's source map changed.")
    same_json_data(overlay["history_files"], CANONICAL_HISTORY_FILES,
         "A historical reader declaration was rebound.")
    same(overlay["root_exact_additions"], CANONICAL_ROOT_ADDITIONS,
         "Canonical mandatory evidence selection changed.")
    same_json_data(overlay["source_bindings"], reviewed_bindings,
         "Canonical source map contains an unreviewed binding.")
    require(len(reviewed_bindings) == 32
            and len({row["path"] for row in reviewed_bindings}) == 32,
            "Canonical source path inventory changed.")
    expected_map = {}
    for row in reviewed_bindings:
        require(type(row) is dict and set(row) == {"path", "blob", "sha256"},
                "Canonical source binding fields differ.")
        relative(row["path"])
        require(type(row["blob"]) is str and HEX40.fullmatch(row["blob"]) is not None,
                "NOT_READY: a canonical source Git binding is not finalized.")
        sha_value(row["sha256"], "NOT_READY: a canonical source digest is not finalized.")
        expected_map[row["path"]] = row["blob"]
    same(config["source_blobs"], expected_map, "Canonical config source pins differ.")
    same(expected_map[PLAN_PATH], F77_PLAN_BLOB, "The immutable historical plan changed.")
    same(expected_map["carr-library/packaging/source_wheel.py"],
         "bba3d0cda29b475d51347434d832af9187840547", "The reviewed source-wheel recipe changed.")
    same_json_data(overlay["candidate"], {key: config[key] for key in SOURCE_TARGET_FIELDS},
         "Canonical declaration belongs to another source/run/job.")
    same_json_data(overlay["expected_populations"], reviewed_populations,
         "Canonical declaration changed the reviewed populations.")
    same(set(reviewed_populations), {
        "source_modules", "source_cases", "source_selectors",
        "installed_modules", "installed_cases", "installed_selectors"},
        "Canonical population fields differ.")
    for value in reviewed_populations.values():
        require(type(value) is int and 0 < value <= 200000,
                "NOT_READY: actual canonical population is not finalized.")
    same(overlay["census_sha256"], census_digest, "Canonical census pin differs.")
    sha_value(census_digest, "NOT_READY: actual qualified census is not pinned.")
    same_json_data(overlay["collection_receipts"], collection_receipts,
         "Canonical observed collection provenance changed.")
    require(type(collection_receipts) is list and 0 < len(collection_receipts) <= 8,
            "NOT_READY: actual collection receipts are not pinned.")
    for row in collection_receipts:
        require(type(row) is dict and set(row) == {"path", "blob", "sha256"},
                "Collected provenance binding fields differ.")
        require(row["path"].startswith("carr-library/docs/"), "Foreign collected provenance path.")
        relative(row["path"])
        require(type(row["blob"]) is str and HEX40.fullmatch(row["blob"]) is not None,
                "Collected provenance Git binding is missing.")
        sha_value(row["sha256"], "Collected provenance SHA256 is missing.")
    for mode in ("source", "installed"):
        values = overlay[mode + "_selectors"]
        require(type(values) is list and len(values) == reviewed_populations[mode + "_selectors"],
                "Canonical literal selector population differs.")
        for value in values:
            canonical_selector(value, allow_directory=mode == "source")
    same(set(config["wheel_extension"]), {"path", "sha256"},
         "Canonical wheel locator fields differ.")
    same(config["wheel_extension"]["path"], CANONICAL_WHEEL_PATH,
         "Canonical wheel selection uses an unreviewed locator.")
    require(config.get("expected_event") in ("pull_request", "push", "workflow_dispatch"),
            "Canonical workflow event is not explicitly bound.")
    return list(reviewed_bindings)


def reviewed_canonical_plan_bindings(plan, config):
    overlay = canonical_overlay(config)
    rows = validate_canonical_source_map(plan, config, overlay)
    for row in (*CANONICAL_HISTORY_FILES, *CANONICAL_COLLECTION_RECEIPTS):
        checked_metadata(row["path"], row["sha256"], blob=row["blob"])
    SUMMARY["source_binding_overlay"] = {
        "path": CANONICAL_OVERLAY_PATH,
        "sha256": config["canonical_binding_overlay"]["sha256"],
        "required_current_bindings": len(rows),
        "historical_declarations_retained": len(CANONICAL_HISTORY_FILES),
        "observed_collection_declarations": len(CANONICAL_COLLECTION_RECEIPTS),
        "historical_runtime_results_transferred": False}
    return rows


def canonical_protected_oracle(source, config, current):
    overlay = canonical_overlay(config)
    populations = canonical_census(current, overlay)
    for path, blob in overlay["test_blobs"].items():
        same(source.entries.get("carr-library/" + path, {}).get("sha"), blob,
             "Collected test bytes differ from the current selected source: " + path)
        source.raw("carr-library/" + path)
    SUMMARY["protected_population_extension"] = {
        "mode": "reviewed-canonical-composition",
        "populations": populations,
        "qualified_census_sha256": overlay["census_sha256"],
        "test_files": len(overlay["test_blobs"]),
        "historical_runtime_results_transferred": False}
    return current, populations


def canonical_selector(value, *, allow_directory):
    require(type(value) is str and 0 < len(value) < 1024, "Invalid canonical selector.")
    pieces = value.split("::")
    path = pieces[0]
    relative(path)
    require(path.startswith("tests/") or path == "bootstrap/semantic_compat/test_probe.py",
            "Selector escaped the finite test roots.")
    if path.endswith(".py"):
        require(all(part.isidentifier() for part in path[:-3].split("/")),
                "Malformed selected test module.")
    else:
        require(allow_directory and path in ("tests/assistant", "tests/language_qualification"),
                "Unreviewed directory selector.")
    require((len(pieces) == 1 or path.endswith(".py"))
            and all(piece.isidentifier() for piece in pieces[1:]),
            "Malformed selected test node.")
    return pieces


def canonical_workflow_selectors(workflow, mode):
    """Parse only reviewed literal selection syntax; do not execute the workflow."""
    if mode == "source":
        require(workflow.count("$suites = @(") == 1, "Ambiguous source selection block.")
        start = workflow.index("$suites = @(")
        end = workflow.index("\n          )", start)
        body = workflow[start + len("$suites = @("):end]
        rows = []
        for line in body.splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            match = re.fullmatch(r"'([^']+)',?", line)
            require(match is not None, "Nonliteral source suite selection.")
            rows.append(match.group(1))
    else:
        same(mode, "installed", "Unknown selector population.")
        marker = "$runInstalledTests = @'\n"
        require(workflow.count(marker) == 1, "Ambiguous installed Python owner.")
        start = workflow.index(marker) + len(marker)
        end = workflow.index("\n          '@", start)
        lines = workflow[start:end].splitlines()
        require(all(not line or line.startswith(" " * 10) for line in lines),
                "Installed Python indentation differs.")
        body = "\n".join(line[10:] if line else "" for line in lines)
        parsed = ast.parse(body)
        assignments = [node for node in ast.walk(parsed) if isinstance(node, ast.Assign)
                       and any(isinstance(target, ast.Name) and target.id == "contents_suites"
                               for target in node.targets)]
        require(len(assignments) == 1, "Installed contents suite declaration is ambiguous.")
        contents = ast.literal_eval(assignments[0].value)
        require(type(contents) is list and all(type(value) is str for value in contents),
                "Installed suites must be an exact literal list.")
        stores = [node for node in ast.walk(parsed)
                  if isinstance(node, ast.Name) and node.id == "contents_suites"
                  and isinstance(node.ctx, ast.Store)]
        require(len(stores) == 1, "Installed suite list was reassigned.")
        calls = [node for node in ast.walk(parsed) if isinstance(node, ast.Call)
                 and isinstance(node.func, ast.Attribute) and node.func.attr == "main"
                 and isinstance(node.func.value, ast.Name) and node.func.value.id == "pytest"]
        require(len(calls) == 1 and len(calls[0].args) == 1 and not calls[0].keywords,
                "Installed pytest invocation changed.")
        expected_call = ast.parse("pytest.main([*sys.argv[2:], *contents_suites])").body[0].value
        same(ast.dump(calls[0], include_attributes=False),
             ast.dump(expected_call, include_attributes=False), "Installed selector forwarding changed.")
        command = re.findall(
            r"^\s*\$runInstalledTests \| & \$python -I -B - \$bundle "
            r"-o addopts= -o pythonpath= -o xfail_strict=true --import-mode=importlib "
            r"--junitxml=ci-results/full-bundle-workflows\.xml (.+?) "
            r"2>&1 \| Tee-Object 'ci-results/full-bundle-workflows\.txt'$", workflow, re.M)
        require(len(command) == 1, "Installed literal command selection changed.")
        rows = command[0].split() + contents
    require(bool(rows) and len(rows) <= 3000, "Empty or unbounded workflow selection.")
    for row in rows:
        canonical_selector(row, allow_directory=mode == "source")
    return rows


def selector_accepts(selector, module, classname, function):
    pieces = canonical_selector(selector, allow_directory=True)
    path, nodes = pieces[0], pieces[1:]
    module_path = module.replace(".", "/") + ".py"
    if path.endswith(".py"):
        if module_path != path:
            return False
    elif not module_path.startswith(path + "/"):
        return False
    if not nodes:
        return True
    classes = classname[len(module):].lstrip(".").split(".") if classname != module else []
    return [*classes, function] == nodes


def canonical_source_population(evidence, source, config):
    protected, populations = protected_oracle(source, config)
    overlay = canonical_overlay(config)
    selectors = source_selectors(source, config)
    qualified = validated_qualified_map(protected["source"], overlay["qualified_functions"]["source"])
    expected_starts = Counter()
    expected_suites = Counter()
    for selector in selectors:
        selected = Counter({key: count for key, count in qualified.items()
                            if selector_accepts(selector, qualified_owner(key.split("::")[0],
                                protected["source"]), *key.split("::"))})
        require(bool(selected), "A source selector contains no reviewed collected cases.")
        expected_starts.update(selected)
        expected_suites[(selector, sum(selected.values()))] += 1
    text = evidence.text("integrated-tests.txt")
    receipts = SOURCE_SUITE_RESULT.findall(text)
    require(all(row[0] == "PASS" and all(int(n) == 0 for n in row[3:])
                and int(row[2]) > 0 for row in receipts),
            "A current source suite failed or skipped cases.")
    compare_counter(Counter((row[1], int(row[2])) for row in receipts), expected_suites,
                    "Complete source selector/count multiplicity differs.")
    expected_count = str(len(selectors))
    same(SOURCE_SUITE_COMPLETE.findall(text), [(expected_count, expected_count, "0")],
         "Complete source aggregate differs.")
    starts = Counter()
    markers = list(re.finditer(
        r"CASE_START ([A-Za-z0-9_./\\-]+\.py(?:::[A-Za-z_][A-Za-z0-9_]*)+)", text))
    same(text.count("CASE_START "), len(markers), "A source case marker could not be interpreted.")
    for match in markers:
        label = match.group(1).replace("\\", "/")
        require(len(label) < 240, "A source case identity was truncated.")
        path, *nodes = label.split("::")
        module = path[:-3].replace("/", ".")
        require(module in protected["source"], "An executed source module is absent from the complete oracle.")
        classname = ".".join([module, *nodes[:-1]])
        starts[classname + "::" + nodes[-1]] += 1
    compare_counter(starts, expected_starts, "Complete class-qualified source CASE_START Counter differs.")
    same(sum(starts.values()), sum(int(row[2]) for row in receipts),
         "Source suite totals differ from the complete case marker population.")
    proof = evidence.json("v3-additive-source-proof.json")
    bound_receipt(proof, config, tree=False)
    expected_modules = {module.replace(".", "/") + ".py": sum(functions.values())
                        for module, functions in protected["source"].items()}
    for key, value in {"status": "PASS", "required_modules": populations["source_modules"],
                       "required_cases": populations["source_cases"], "cases": expected_modules}.items():
        same(proof.get(key), value, "Current complete source receipt differs: " + key)
    return {"suites": len(receipts), "protected_modules": populations["source_modules"],
            "protected_cases": populations["source_cases"],
            "executed_passed_including_overlap": sum(starts.values()),
            "complete_qualified_case_start_counter_sha256": counter_digest(starts),
            "complete_unweighted_qualified_counter_sha256": counter_digest(qualified),
            "protected_function_counter_sha256": counter_digest(flatten(protected["source"])),
            "no_unmapped_source_markers": True}


def canonical_installed_population(evidence, source, config):
    protected, populations = protected_oracle(source, config)
    overlay = canonical_overlay(config)
    workflow = source.raw(".github/workflows/carr-windows.yml").decode("utf-8")
    selectors = canonical_workflow_selectors(workflow, "installed")
    same(selectors, overlay["installed_selectors"], "Current installed selection differs from the observed census.")
    qualified = validated_qualified_map(protected["installed"], overlay["qualified_functions"]["installed"])
    for key in qualified:
        classname, function = key.split("::")
        module = qualified_owner(classname, protected["installed"])
        require(sum(selector_accepts(selector, module, classname, function)
                    for selector in selectors) == 1,
                "Installed collected case is absent or selected more than once.")
    observed, failures, total = junit(evidence.raw("full-bundle-workflows.xml"))
    require(not failures, "Installed JUnit has failure/error/skip: " + repr(failures[:6]))
    normalized = normalize_qualified_counter(observed, protected["installed"])
    compare_counter(observed, qualified, "Complete installed class-qualified Counter differs.")
    compare_counter(normalized, flatten(protected["installed"]),
                    "Complete installed module/function Counter differs.")
    same(total, populations["installed_cases"], "Installed raw JUnit total differs from its complete oracle.")
    proof = evidence.json("v3-additive-installed-proof.json")
    bound_receipt(proof, config, tree=False)
    for key, value in {"status": "PASS", "installed_package": True,
                       "required_cases": populations["installed_cases"],
                       "cases": {module: sum(rows.values()) for module, rows in protected["installed"].items()}}.items():
        same(proof.get(key), value, "Current complete installed receipt differs: " + key)
    full = evidence.json("full-bundle-workflows.json")
    for key, value in {"status": "PASS", "passed": total, "failed": 0, "skipped": 0}.items():
        same(full.get(key), value, "Complete installed aggregate differs: " + key)
    return {"all_executed_cases": total, "protected_modules": populations["installed_modules"],
            "protected_cases": populations["installed_cases"], "literal_selectors": len(selectors),
            "node_selectors": sum("::" in selector for selector in selectors),
            "complete_qualified_function_counter_sha256": counter_digest(observed),
            "complete_module_function_counter_sha256": counter_digest(normalized),
            "no_discarded_cases": True}


def preflight_canonical_declaration(config):
    fields = {"schema", "source_commit", "source_tree", "run_id", "job_id",
              "run_attempt", "artifact", "source_blobs", "wheel_extension", "bounds",
              "canonical_binding_overlay", "expected_event", "instruction"}
    if voice_profiles_mode(config):
        fields.add("voice_profiles_native")
    same(set(config), fields, "Canonical reader input fields differ.")
    plan = checked_metadata(PLAN_PATH, CANONICAL_BASE_PLAN_SHA256, blob=F77_PLAN_BLOB)
    reviewed_canonical_plan_bindings(plan, config)
    return plan


def validate_current_binding_pair(before, after, population, config, expected):
    """Pure full-map comparison of the four retained d810 identity receipts."""
    require(population in ("source", "installed"), "Unknown binding population.")
    fields = {"source_commit", "source_tree", "run_id", "run_attempt", "population",
              "event", "isolated", "python", "python_executable",
              "binding_script_sha256", "binding_config_sha256", "binding_config_git_blob",
              "module_origins", "tracked_source", "installed_package_files",
              "required_runtime_files", "main_workflow_git_blob", "package_recipe_git_blob"}
    for phase_name, report in (("before", before), ("after", after)):
        require(type(report) is dict and set(report) == {"schema", "status", "phase", "population", "identity"},
                "Current source-binding receipt fields differ.")
        for key, value in {"schema": "carr-current-source-binding/1", "status": "PASS",
                           "phase": phase_name, "population": population}.items():
            same(report[key], value, "Current binding envelope differs: " + key)
        identity = report["identity"]
        require(type(identity) is dict and set(identity) == fields,
                "Current binding identity fields differ.")
        for key in ("source_commit", "source_tree", "run_id", "run_attempt"):
            same(identity[key], config[key], "Current binding belongs to another execution: " + key)
        same(identity["population"], population, "Current binding population differs.")
        same(identity["event"], config["expected_event"], "Current binding event differs.")
        same(identity["isolated"], True, "Current binding was not isolated.")
        require(type(identity["python"]) is str and identity["python"].startswith("3.11.")
                and len(identity["python"]) <= 4096, "Current binding Python version is not CPython 3.11.")
        for key in ("binding_script_sha256", "binding_config_sha256", "binding_config_git_blob",
                    "tracked_source", "installed_package_files", "required_runtime_files",
                    "main_workflow_git_blob", "package_recipe_git_blob"):
            same(identity[key], expected[key], "Current binding differs from exact source/wheel: " + key)
        origins = identity["module_origins"]
        require(type(origins) is dict and set(origins) == {"carr_library", "bootstrap"},
                "Current binding package origin inventory differs.")
        prefixes = set()
        for name, value in origins.items():
            path = winpath(value)
            parts = tuple(part.casefold() for part in path.parts)
            require(parts.count("site-packages") == 1, "Current binding origin is not installed.")
            at = parts.index("site-packages")
            require(at >= 1 and parts[at - 1] == "lib", "Current binding installed parent differs.")
            same(tuple(path.parts[at + 1:]), tuple(expected["module_tail_paths"][name].split("/")),
                 "Current binding origin identifies another package.")
            prefixes.add(str(PureWindowsPath(*path.parts[:at - 1])))
        require(len(prefixes) == 1, "Current package roots use different installed prefixes.")
        prefix = winpath(next(iter(prefixes)))
        require(winpath(identity["python_executable"]) == prefix / "Scripts/python.exe",
                "Current binding interpreter is outside the selected installed prefix.")
    same_json_data(after["identity"], before["identity"],
         "Tracked bytes, installed payload, interpreter or event changed during the population.")
    return {"population": population, "tracked_files": len(expected["tracked_source"]),
            "installed_package_files": len(expected["installed_package_files"]),
            "required_runtime_files": expected["required_runtime_files"],
            "installed_prefix": str(prefix),
            "tracked_inventory_sha256": digest(canonical(expected["tracked_source"]).encode("utf-8")),
            "installed_inventory_sha256": digest(canonical(expected["installed_package_files"]).encode("utf-8")),
            "before_after_exact": True}


def current_source_bindings(evidence, source, config, wheel):
    raw_config = source.raw("carr-library/scripts/current_source_binding.json")
    require(0 < len(raw_config) <= 4096, "The fixed binding config exceeds its producer bound.")
    binding_config = json_bytes(raw_config)
    same(binding_config, {
        "schema": "carr-current-source-binding-config/1",
        "main_workflow_git_blob": source.entries[".github/workflows/carr-windows.yml"]["sha"],
        "package_recipe_git_blob": "bba3d0cda29b475d51347434d832af9187840547"},
        "The current source-binding config differs from the selected committed producers.")
    tracked = {}
    for path, entry in source.entries.items():
        if entry["type"] == "tree":
            continue
        require(entry["type"] == "blob" and entry["mode"] in ("100644", "100755"),
                "The bound source contains a nonregular Git entry.")
        tracked[path] = {"mode": entry["mode"], "git_blob": entry["sha"],
                         "sha256": digest(source.raw(path))}
    require(bool(tracked), "The complete current tracked source is empty.")
    expected = {
        "binding_script_sha256": digest(source.raw("carr-library/scripts/current_source_binding.py")),
        "binding_config_sha256": digest(raw_config),
        "binding_config_git_blob": source.entries["carr-library/scripts/current_source_binding.json"]["sha"],
        "tracked_source": tracked,
        "installed_package_files": wheel["package_hashes"],
        "required_runtime_files": wheel["required_runtime_files"],
        "main_workflow_git_blob": binding_config["main_workflow_git_blob"],
        "package_recipe_git_blob": binding_config["package_recipe_git_blob"],
        "module_tail_paths": {name: source.module(name)[0] for name in ("carr_library", "bootstrap")}}
    reports = {}
    for population in ("source", "installed"):
        before = evidence.json("current-" + population + "-binding-before.json")
        after = evidence.json("current-" + population + "-binding-after.json")
        reports[population] = validate_current_binding_pair(
            before, after, population, config, expected)
    return {"source": reports["source"], "installed": reports["installed"],
            "installed_prefix": reports["installed"]["installed_prefix"],
            "current_git_bytes_and_public_wheel": "VERIFIED",
            "independent_access_to_runner_filesystem": "NOT_AVAILABLE"}


CANONICAL_SPELLING = {
    "wheel": "spylls-0.1.7+carr.1-py2.py3-none-any.whl",
    "size": 224323,
    "sha256": "10b65cc18b2166c2fe4ae2aba1ee0839e7a0a4a0f5aa2a76d13ec653f9c71b66",
    "version": "0.1.7+carr.1",
    "upstream_wheel": "spylls-0.1.7-py2.py3-none-any.whl",
    "upstream_size": 1509482,
    "upstream_sha256": "0c7fa4b66615f390bd12fd37939b85934c012309fd3cce8584844c54270b7776",
    "license": "MPL-2.0",
    "python_files": 21,
    "removed": [
        "spylls/hunspell/data/en/en_US.aff",
        "spylls/hunspell/data/en/en_US.dic",
        "spylls/hunspell/data/ru/ru.aff",
        "spylls/hunspell/data/ru/ru.dic",
        "spylls/hunspell/data/sv/sv_SE.aff",
        "spylls/hunspell/data/sv/sv_SE.dic"]}


def derive_spelling_sbom(base, addition, backend, lock, full_pins):
    """Reproduce the reviewed JSON transformation without importing the builder."""
    require(type(base) is dict and type(base.get("components")) is list
            and type(base.get("dependencies")) is list,
            "The base runtime SBOM is incomplete.")
    require(type(full_pins) is dict and len(full_pins) == 56, "The base lock is not the reviewed 56 pins.")
    components = base["components"]
    require(len(components) == 56 and all(type(row) is dict for row in components),
            "Base SBOM component population changed.")
    normalized = lambda value: re.sub(r"[-_.]+", "-", value).lower()
    base_pins = {}
    for row in components:
        require(type(row.get("name")) is str and type(row.get("version")) is str,
                "Base SBOM component identity is incomplete.")
        name = normalized(row["name"])
        require(name not in base_pins, "Duplicate base SBOM package.")
        base_pins[name] = row["version"]
    same(base_pins, {normalized(name): version for name, version in full_pins.items()},
         "Base SBOM components differ from the unchanged full lock.")
    require(type(backend) is dict and set(backend) == {"wheel", "size", "sha256", "provenance"},
            "Spelling backend manifest fields differ.")
    for key in ("wheel", "size", "sha256"):
        same(backend[key], CANONICAL_SPELLING[key], "Spelling component identity differs: " + key)
    provenance = backend["provenance"]
    require(type(provenance) is dict and set(provenance) == {
        "schema", "upstream_wheel", "upstream_sha256", "upstream_size", "version",
        "license", "removed", "unchanged_python_sha256"}, "Spelling provenance fields differ.")
    same(provenance["schema"], 1, "Spelling provenance schema differs.")
    for key in ("upstream_wheel", "upstream_sha256", "upstream_size", "version", "license", "removed"):
        same(provenance[key], CANONICAL_SPELLING[key], "Spelling provenance differs: " + key)
    files = provenance["unchanged_python_sha256"]
    require(type(files) is dict and len(files) == CANONICAL_SPELLING["python_files"],
            "Spelling Python source population differs.")
    for path, checksum in files.items():
        relative(path)
        require(re.fullmatch(r"(?:spylls|tests)/(?:[A-Za-z_][A-Za-z_0-9]*/)*[A-Za-z_][A-Za-z_0-9]*\.py", path),
                "Unreviewed spelling source path.")
        sha_value(checksum, "Spelling source hash is missing.")
    logical = [line.strip() for line in lock.splitlines()
               if line.strip() and not line.lstrip().startswith("#")]
    same(logical, ["spylls==" + CANONICAL_SPELLING["version"] + " --hash=sha256:" + CANONICAL_SPELLING["sha256"]],
         "Spelling lock differs from the exact code-only component.")
    require(type(addition) is dict and set(addition) == {
        "bomFormat", "specVersion", "version", "components", "dependencies"},
        "Spelling SBOM fields differ.")
    for key, value in (("bomFormat", "CycloneDX"), ("specVersion", "1.5"), ("version", 1)):
        same(addition[key], value, "Spelling SBOM format differs.")
    require(type(addition["components"]) is list and len(addition["components"]) == 1
            and type(addition["dependencies"]) is list and len(addition["dependencies"]) == 1,
            "Spelling SBOM must add exactly one component and one dependency.")
    component = addition["components"][0]
    reference = "pypi:spylls@" + CANONICAL_SPELLING["version"]
    require(type(component) is dict, "Spelling SBOM component is not an object.")
    for key, value in {"type": "library", "name": "spylls",
            "version": CANONICAL_SPELLING["version"], "bom-ref": reference,
            "purl": "pkg:pypi/spylls@0.1.7%2Bcarr.1",
            "licenses": [{"license": {"id": "MPL-2.0"}}],
            "hashes": [{"alg": "SHA-256", "content": CANONICAL_SPELLING["sha256"]}]}.items():
        same(component.get(key), value, "Spelling SBOM component differs: " + key)
    same(addition["dependencies"], [{"ref": reference, "dependsOn": []}],
         "Spelling dependency declaration differs.")
    require("spylls" not in base_pins
            and reference not in [row.get("bom-ref") for row in components]
            and all(type(row) is dict and row.get("ref") != reference for row in base["dependencies"]),
            "Base SBOM already contains an ambiguous spelling reference.")
    derived = dict(base, components=components + [component],
                   dependencies=base["dependencies"] + addition["dependencies"])
    # Match build_windows_bundle.spellcheck_sbom_bytes exactly, including ASCII
    # escaping, sorted object keys, indentation and final LF.
    return (json.dumps(derived, sort_keys=True, indent=2) + "\n").encode("utf-8")


def validate_spelling_receipt_set(base_raw, expected, backend, retained, proof,
                                 repacked, source_report, bundle_report):
    same(retained, expected, "Retained runtime SBOM is not the exact base-plus-spelling derivation.")
    same_json_data(proof, {"status": "PASS", "base_sha256": digest(base_raw),
                 "derived_sha256": digest(expected),
                 "spelling_wheel_sha256": CANONICAL_SPELLING["sha256"],
                 "base_lock_unchanged": True}, "Expected runtime SBOM proof differs.")
    same_json_data(repacked, backend, "Retained code-only repack receipt differs from the complete reviewed manifest.")
    same_json_data(source_report, {"component": CANONICAL_SPELLING["version"], "verified_source_files": 21},
         "Source-lane installed spelling verification differs.")
    same_json_data(bundle_report, {"status": "PASS", "component": CANONICAL_SPELLING["version"],
                        "verified_source_files": 21, "actual_dictionary": "NOT_QUALIFIED"},
         "Sealed-bundle spelling verification differs.")


def spelling_component_receipts(evidence, source):
    base_path = "carr-library/packaging/windows-integrated-sbom.cdx.json"
    backend_path = "carr-library/src/carr_library/reader/spellcheck_backend.json"
    base_raw = source.raw(base_path)
    backend = source.json(backend_path)
    lock = source.raw("carr-library/packaging/windows-integrated-cp311.lock").decode("utf-8")
    pairs = re.findall(r"^([A-Za-z0-9_.-]+)==([^\s]+)", lock, re.M)
    full_pins = dict(pairs)
    require(len(pairs) == len(full_pins) == 56, "Base full runtime lock changed.")
    addition = source.json("carr-library/packaging/spellcheck-sbom.json")
    expected = derive_spelling_sbom(json_bytes(base_raw), addition, backend,
        source.raw("carr-library/packaging/spellcheck.lock").decode("utf-8"), full_pins)
    builder = "carr-library/packaging/build_windows_bundle.py"
    for name, key in (("SPELLCHECK_NAME", "wheel"), ("SPELLCHECK_SHA256", "sha256"),
                      ("SPELLCHECK_SIZE", "size")):
        same(literal(source, builder, name), CANONICAL_SPELLING[key],
             "Selected bundle producer changed its spelling constant.")
    repacker = "carr-library/scripts/repack_spellcheck.py"
    for name, key in (("UPSTREAM_NAME", "upstream_wheel"), ("UPSTREAM_SHA256", "upstream_sha256"),
                      ("UPSTREAM_SIZE", "upstream_size"), ("VERSION", "version")):
        same(literal(source, repacker, name), CANONICAL_SPELLING[key],
             "Selected code-only producer changed its spelling constant.")
    validate_spelling_receipt_set(base_raw, expected, backend,
        evidence.raw("expected-runtime-sbom.cdx.json"), evidence.json("expected-runtime-sbom-proof.json"),
        evidence.json("spelling-component-repack.txt"), evidence.json("installed-spelling-component.json"),
        evidence.json("full-bundle-spelling-component.json"))
    return {"base_sbom_sha256": digest(base_raw), "derived_sbom_sha256": digest(expected),
            "spelling_wheel_sha256": CANONICAL_SPELLING["sha256"],
            "retained_repack_manifest": "EXACT", "unchanged_base_components": 56,
            "added_components": 1, "added_dependencies": 1, "source_files": 21,
            "physical_component_wheel_or_installed_source_rehash": "NOT_RETAINED_IN_ARTIFACT",
            "actual_dictionary": "NOT_QUALIFIED"}


def canonical_self_checks():
    """In-memory controls for the new census, full bindings and derived SBOM."""
    negative, positive = [], []
    clone = lambda value: json.loads(json.dumps(value))
    def refuses(label, action):
        try:
            action()
        except ValueError:
            negative.append(label)
        else:
            raise AssertionError("Canonical reader control did not refuse: " + label)

    module = "tests.example.test_population"
    population = {module: {"test_value": 3, "test_free": 1}}
    qualified = {module + ".CaseA": {"test_value": 2},
                 module + ".CaseB": {"test_value": 1}, module: {"test_free": 1}}
    exact = validated_qualified_map(population, qualified)
    same(sum(exact.values()), 4, "Qualified positive case total differs.")
    positive.append("canonical-complete-class-qualified-aggregate")
    same(qualified_owner(module + ".CaseA", {module, "tests.example"}), module,
         "Qualified owner did not choose the unique longest module.")
    positive.append("canonical-longest-known-module")
    refuses("canonical-unknown-class-module",
            lambda: normalize_qualified_counter(Counter({"tests.foreign.Case::test_value": 1}), population))
    wrong = dict(exact)
    wrong[module + ".OtherCase::test_value"] = wrong.pop(module + ".CaseB::test_value")
    refuses("canonical-rebound-class-with-equal-leaf-total",
            lambda: compare_counter(Counter(wrong), exact, "Exact class identity changed"))
    wrong = clone(qualified)
    wrong[module + ".CaseA"]["test_value"] -= 1
    refuses("canonical-dropped-class-parameter-case",
            lambda: validated_qualified_map(population, wrong))
    wrong = clone(qualified)
    wrong[module + ".CaseA"]["unknown_function"] = 1
    refuses("canonical-extra-class-function",
            lambda: validated_qualified_map(population, wrong))
    refuses("canonical-malformed-class-identity",
            lambda: normalize_qualified_counter(Counter({module + "..Case::test_value": 1}), population))

    path = module.replace(".", "/") + ".py"
    workflow = ("$suites = @(\n          '" + path + "'\n          'tests/assistant'\n          )\n"
        "$runInstalledTests = @'\n          contents_suites = ['" + path + "::test_free']\n"
        "          pytest.main([*sys.argv[2:], *contents_suites])\n          '@\n"
        "$runInstalledTests | & $python -I -B - $bundle -o addopts= -o pythonpath= "
        "-o xfail_strict=true --import-mode=importlib --junitxml=ci-results/full-bundle-workflows.xml "
        "tests/other/test_fixed.py 2>&1 | Tee-Object 'ci-results/full-bundle-workflows.txt'\n")
    same(canonical_workflow_selectors(workflow, "source"), [path, "tests/assistant"],
         "Literal source selectors differ.")
    same(canonical_workflow_selectors(workflow, "installed"),
         ["tests/other/test_fixed.py", path + "::test_free"],
         "Literal installed full and node selectors differ.")
    positive.append("canonical-literal-source-and-partial-installed-selectors")
    directory_module = "tests.assistant.test_population"
    same(sum(selector_accepts(selector, directory_module, directory_module + ".Case", "test_value")
             for selector in (directory_module.replace(".", "/") + ".py", "tests/assistant")), 2,
         "Directory and explicit source multiplicity was lost.")
    same(selector_accepts(path + "::test_free", module, module, "test_free"), True,
         "An explicit installed function was lost.")
    same(selector_accepts(path + "::test_free", module, module + ".CaseA", "test_value"), False,
         "An unselected installed function was widened to its whole module.")
    positive.append("canonical-directory-overlap-and-node-selection")
    refuses("canonical-nonliteral-source-selector",
            lambda: canonical_workflow_selectors(workflow.replace("'" + path + "'", "$dynamic"), "source"))
    refuses("canonical-reassigned-installed-selector-list",
            lambda: canonical_workflow_selectors(workflow.replace(
                "          pytest.main", "          contents_suites = []\n          pytest.main"), "installed"))
    refuses("canonical-changed-installed-forwarding",
            lambda: canonical_workflow_selectors(workflow.replace(
                "[*sys.argv[2:], *contents_suites]", "[*contents_suites]"), "installed"))

    populations = {"source_modules": 1, "source_cases": 4, "source_selectors": 1,
                   "installed_modules": 1, "installed_cases": 4, "installed_selectors": 1}
    census = {"qualified_functions": {"source": qualified, "installed": qualified},
              "test_blobs": {path: "e" * 40}}
    census_sha = digest(canonical(census).encode("utf-8"))
    oracle = {"source": population, "installed": population}
    same(canonical_census(oracle, census, expected_populations=populations,
                         expected_digest=census_sha),
         {key: populations[key] for key in
          ("source_modules", "source_cases", "installed_modules", "installed_cases")},
         "Complete qualified census was not preserved.")
    positive.append("canonical-complete-census-and-test-source-binding")
    wrong = clone(census)
    wrong["test_blobs"][path] = "f" * 40
    refuses("canonical-census-rebound-test-bytes",
            lambda: canonical_census(oracle, wrong, expected_populations=populations,
                                     expected_digest=census_sha))
    wrong = clone(census)
    del wrong["qualified_functions"]["installed"][module + ".CaseB"]
    refuses("canonical-census-dropped-installed-class",
            lambda: canonical_census(oracle, wrong, expected_populations=populations,
                                     expected_digest=census_sha))

    # Actual a610 collection reported an NTFS parameter suffix as a function.
    # Keep both aggregate and qualified totals self-consistent so the identity
    # guard, rather than a missing-case or digest mismatch, must refuse it.
    bad_oracle, bad_census = clone(oracle), clone(census)
    for mode_name in ("source", "installed"):
        bad_oracle[mode_name][module]["$DATA]"] = bad_oracle[mode_name][module].pop("test_free")
        rows = bad_census["qualified_functions"][mode_name][module]
        rows["$DATA]"] = rows.pop("test_free")
    bad_digest = digest(canonical(bad_census).encode("utf-8"))
    refuses("canonical-parameter-id-cannot-be-a-function",
            lambda: canonical_census(bad_oracle, bad_census,
                expected_populations=populations, expected_digest=bad_digest))

    bindings = [{"path": row["path"], "blob": "a" * 40, "sha256": "b" * 64}
                for row in CANONICAL_REVIEWED_BINDINGS]
    for row in bindings:
        if row["path"] == PLAN_PATH:
            row["blob"] = F77_PLAN_BLOB
        if row["path"] == "carr-library/packaging/source_wheel.py":
            row["blob"] = "bba3d0cda29b475d51347434d832af9187840547"
    target = {"source_commit": "c" * 40, "source_tree": "d" * 40,
              "run_id": 7, "job_id": 8, "run_attempt": 1}
    collection = [{"path": "carr-library/docs/evidence/synthetic-collected-map.json",
                   "blob": "e" * 40, "sha256": "f" * 64}]
    config = {**target, "source_blobs": {row["path"]: row["blob"] for row in bindings},
              "expected_event": "pull_request",
              "wheel_extension": {"path": CANONICAL_WHEEL_PATH, "sha256": "f" * 64}}
    overlay = {"schema": "carr.final-main-canonical-composition-overlay.v1",
        "status": "REVIEWED_SOURCE_AND_OBSERVED_COLLECTION",
        "base_plan": {"path": PLAN_PATH, "blob": F77_PLAN_BLOB},
        "history_files": CANONICAL_HISTORY_FILES, "candidate": target,
        "source_bindings": bindings, "expected_populations": populations,
        "source_selectors": [path], "installed_selectors": [path], **census,
        "census_sha256": census_sha, "collection_receipts": collection,
        "root_exact_additions": CANONICAL_ROOT_ADDITIONS}
    plan = {"post_f169_candidate_overlay": {"expected_source_bindings": F77_BASE_BINDINGS}}
    def resolve(current_config, current_overlay):
        return validate_canonical_source_map(plan, current_config, current_overlay,
            reviewed_bindings=bindings, reviewed_populations=populations,
            census_digest=census_sha, collection_receipts=collection)
    same(resolve(config, overlay), bindings, "Canonical finite source-map positive control failed.")
    positive.append("canonical-exact-finite-reviewed-source-map")
    wrong = clone(overlay)
    wrong["status"] = "UNREADY_SOURCE_AND_COLLECTION"
    refuses("canonical-unready-source-map", lambda: resolve(config, wrong))
    wrong = clone(overlay)
    wrong["candidate"]["job_id"] += 1
    refuses("canonical-wrong-execution-target", lambda: resolve(config, wrong))
    wrong = clone(config)
    del wrong["source_blobs"]["carr-library/scripts/current_source_binding.py"]
    refuses("canonical-dropped-source-binding", lambda: resolve(wrong, overlay))
    wrong = clone(config)
    wrong["source_blobs"]["carr-library/scripts/ci_check.py"] = "e" * 40
    refuses("canonical-unreviewed-source-pin", lambda: resolve(wrong, overlay))
    wrong = clone(config)
    wrong["post_c31_binding_overlay"] = {"path": POST_C31_OVERLAY_PATH, "sha256": "e" * 64}
    refuses("canonical-ambiguous-historical-locator", lambda: resolve(wrong, overlay))
    wrong = clone(overlay)
    wrong["history_files"][0]["blob"] = "e" * 40
    refuses("canonical-rebound-historical-declaration", lambda: resolve(config, wrong))
    wrong = clone(overlay)
    wrong["expected_populations"]["source_cases"] -= 1
    refuses("canonical-unreviewed-population-total", lambda: resolve(config, wrong))
    wrong = clone(overlay)
    wrong["root_exact_additions"].remove("current-installed-binding-after.json")
    refuses("canonical-dropped-mandatory-binding-receipt", lambda: resolve(config, wrong))

    expected = {
        "binding_script_sha256": "1" * 64, "binding_config_sha256": "2" * 64,
        "binding_config_git_blob": "3" * 40,
        "tracked_source": {"file-a.py": {"mode": "100644", "git_blob": "4" * 40, "sha256": "5" * 64},
                           "file-b.py": {"mode": "100755", "git_blob": "6" * 40, "sha256": "7" * 64}},
        "installed_package_files": {"carr_library/__init__.py": "8" * 64,
                                    "bootstrap/__init__.py": "9" * 64},
        "required_runtime_files": 2, "main_workflow_git_blob": "a" * 40,
        "package_recipe_git_blob": "bba3d0cda29b475d51347434d832af9187840547",
        "module_tail_paths": {"carr_library": "carr_library/__init__.py",
                              "bootstrap": "bootstrap/__init__.py"}}
    def pair(population):
        prefix = "C:/source-env" if population == "source" else "C:/bundle/.venv"
        identity = {**{key: config[key] for key in ("source_commit", "source_tree", "run_id", "run_attempt")},
            "population": population, "event": "pull_request", "isolated": True,
            "python": "3.11.9 (synthetic in-memory parser fixture)",
            "python_executable": prefix + "/Scripts/python.exe",
            "module_origins": {name: prefix + "/Lib/site-packages/" + tail
                               for name, tail in expected["module_tail_paths"].items()},
            **{key: clone(value) for key, value in expected.items() if key != "module_tail_paths"}}
        return [{"schema": "carr-current-source-binding/1", "status": "PASS",
                 "phase": phase_name, "population": population, "identity": clone(identity)}
                for phase_name in ("before", "after")]
    for population_name in ("source", "installed"):
        before, after = pair(population_name)
        same(validate_current_binding_pair(before, after, population_name, config, expected)["before_after_exact"],
             True, "Full binding positive control failed.")
    positive.append("canonical-two-full-before-after-binding-populations")
    before, after = pair("installed")
    del before["identity"]["tracked_source"]["file-b.py"]
    del after["identity"]["tracked_source"]["file-b.py"]
    refuses("canonical-binding-dropped-tracked-file-in-both-phases",
            lambda: validate_current_binding_pair(before, after, "installed", config, expected))
    before, after = pair("installed")
    before["identity"]["installed_package_files"]["bootstrap/__init__.py"] = "0" * 64
    after["identity"]["installed_package_files"]["bootstrap/__init__.py"] = "0" * 64
    refuses("canonical-binding-altered-installed-payload-in-both-phases",
            lambda: validate_current_binding_pair(before, after, "installed", config, expected))
    before, after = pair("source")
    before["identity"]["binding_config_git_blob"] = after["identity"]["binding_config_git_blob"] = "0" * 40
    refuses("canonical-binding-rebound-config",
            lambda: validate_current_binding_pair(before, after, "source", config, expected))
    before, after = pair("source")
    before["identity"]["binding_script_sha256"] = after["identity"]["binding_script_sha256"] = "0" * 64
    refuses("canonical-binding-rebound-helper",
            lambda: validate_current_binding_pair(before, after, "source", config, expected))
    before, after = pair("source")
    before["identity"]["run_id"] = after["identity"]["run_id"] = 99
    refuses("canonical-binding-foreign-run",
            lambda: validate_current_binding_pair(before, after, "source", config, expected))
    before, after = pair("source")
    before["identity"]["isolated"] = after["identity"]["isolated"] = False
    refuses("canonical-binding-nonisolated-interpreter",
            lambda: validate_current_binding_pair(before, after, "source", config, expected))
    before, after = pair("source")
    before["identity"]["module_origins"]["bootstrap"] = "C:/source/bootstrap/__init__.py"
    after["identity"]["module_origins"]["bootstrap"] = "C:/source/bootstrap/__init__.py"
    refuses("canonical-binding-source-package-origin",
            lambda: validate_current_binding_pair(before, after, "source", config, expected))
    before, after = pair("source")
    after["identity"]["python"] = "3.11.10 (different selected interpreter)"
    refuses("canonical-binding-changed-interpreter-after-tests",
            lambda: validate_current_binding_pair(before, after, "source", config, expected))

    full_pins = {"package-" + str(index): "1.0" for index in range(56)}
    base = {"bomFormat": "CycloneDX", "specVersion": "1.5", "version": 1,
        "metadata": {"synthetic": "unchanged"},
        "components": [{"name": name, "version": version, "bom-ref": name + "@" + version}
                       for name, version in full_pins.items()], "dependencies": []}
    reference = "pypi:spylls@" + CANONICAL_SPELLING["version"]
    component = {"type": "library", "name": "spylls", "version": CANONICAL_SPELLING["version"],
                 "bom-ref": reference, "purl": "pkg:pypi/spylls@0.1.7%2Bcarr.1",
                 "licenses": [{"license": {"id": "MPL-2.0"}}],
                 "hashes": [{"alg": "SHA-256", "content": CANONICAL_SPELLING["sha256"]}]}
    addition = {"bomFormat": "CycloneDX", "specVersion": "1.5", "version": 1,
                "components": [component], "dependencies": [{"ref": reference, "dependsOn": []}]}
    backend = {key: CANONICAL_SPELLING[key] for key in ("wheel", "size", "sha256")}
    backend["provenance"] = {"schema": 1, **{key: clone(CANONICAL_SPELLING[key]) for key in
        ("upstream_wheel", "upstream_sha256", "upstream_size", "version", "license", "removed")},
        "unchanged_python_sha256": {"spylls/file_" + str(index) + ".py": "f" * 64 for index in range(21)}}
    lock = "spylls==" + CANONICAL_SPELLING["version"] + " --hash=sha256:" + CANONICAL_SPELLING["sha256"]
    expected_sbom = derive_spelling_sbom(base, addition, backend, lock, full_pins)
    parsed_sbom = json_bytes(expected_sbom)
    same(parsed_sbom["components"][:-1], base["components"], "The base SBOM was changed.")
    same(parsed_sbom["metadata"], base["metadata"], "Base SBOM metadata changed.")
    same(parsed_sbom["dependencies"], addition["dependencies"], "Spelling dependency was not appended.")
    positive.append("canonical-exact-base-plus-spelling-sbom")
    base_raw = canonical(base).encode("utf-8")
    proof = {"status": "PASS", "base_sha256": digest(base_raw), "derived_sha256": digest(expected_sbom),
             "spelling_wheel_sha256": CANONICAL_SPELLING["sha256"], "base_lock_unchanged": True}
    source_report = {"component": CANONICAL_SPELLING["version"], "verified_source_files": 21}
    bundle_report = dict(source_report, status="PASS", actual_dictionary="NOT_QUALIFIED")
    def receipts(retained=expected_sbom, reported=proof, repacked=backend,
                 installed=source_report, bundle=bundle_report):
        return validate_spelling_receipt_set(base_raw, expected_sbom, backend, retained,
                                             reported, repacked, installed, bundle)
    receipts()
    positive.append("canonical-spelling-receipts-and-quality-boundary")
    wrong = clone(base)
    wrong["components"].pop()
    refuses("canonical-sbom-dropped-base-component",
            lambda: derive_spelling_sbom(wrong, addition, backend, lock, full_pins))
    wrong = clone(base)
    wrong["dependencies"].append({"ref": reference, "dependsOn": []})
    refuses("canonical-sbom-duplicate-spelling-reference",
            lambda: derive_spelling_sbom(wrong, addition, backend, lock, full_pins))
    wrong = clone(addition)
    wrong["dependencies"][0]["dependsOn"] = ["unreviewed-component"]
    refuses("canonical-sbom-unreviewed-spelling-dependency",
            lambda: derive_spelling_sbom(base, wrong, backend, lock, full_pins))
    wrong = clone(backend)
    wrong["sha256"] = CANONICAL_SPELLING["upstream_sha256"]
    refuses("canonical-spelling-upstream-wheel-substitution",
            lambda: derive_spelling_sbom(base, addition, wrong, lock, full_pins))
    wrong = clone(backend)
    wrong["provenance"]["unchanged_python_sha256"].pop("spylls/file_0.py")
    refuses("canonical-spelling-incomplete-source-inventory",
            lambda: derive_spelling_sbom(base, addition, wrong, lock, full_pins))
    refuses("canonical-spelling-changed-optional-lock",
            lambda: derive_spelling_sbom(base, addition, backend, lock.replace("spylls==", "foreign=="), full_pins))
    wrong = clone(parsed_sbom)
    wrong["metadata"]["synthetic"] = "rewritten"
    refuses("canonical-sbom-retained-base-object-rewrite",
            lambda: receipts(retained=(json.dumps(wrong, sort_keys=True, indent=2) + "\n").encode("utf-8")))
    wrong = clone(proof)
    wrong["base_sha256"] = "0" * 64
    refuses("canonical-sbom-rebound-base-proof", lambda: receipts(reported=wrong))
    wrong = clone(backend)
    wrong["provenance"]["removed"] = []
    refuses("canonical-spelling-repack-provenance-changed", lambda: receipts(repacked=wrong))
    wrong = clone(bundle_report)
    wrong["actual_dictionary"] = "QUALIFIED"
    refuses("canonical-spelling-unobserved-dictionary-claim", lambda: receipts(bundle=wrong))
    wrong = clone(proof)
    wrong["base_lock_unchanged"] = 1
    refuses("canonical-spelling-nonboolean-base-lock-claim", lambda: receipts(reported=wrong))
    wrong = clone(source_report)
    wrong["verified_source_files"] = 21.0
    refuses("canonical-spelling-noninteger-file-count", lambda: receipts(installed=wrong))
    return negative, positive



# This finite opt-in extension is separate from the retained 21 native families.
# The main binding stays null until the exact new workflow is reviewed.
VOICE_PROFILES_LEGACY_MAIN_BLOB = "2122f7a0d126e22bd420966968e01c3279476406"
VOICE_PROFILES_MAIN_BINDING = {"blob": None, "sha256": None}
VOICE_PROFILES_NATIVE = {
    "producer_path": "carr-library/scripts/voice_profiles_native.py",
    "producer_blob": "02bb6cec713221f2dc372a98310c1c0294d81954",
    "producer_sha256": "7eaca388582c82298e4b3e3e581a779cff4b19e12750e2cf9ae8bef41f63124b",
    "step_name": "Exercise installed native voice-reference consent and package controls",
    "raw_member": "voice-profiles-native.txt",
    "proof_member": "voice-profiles-native-proof.json",
    "max_raw_bytes": 4194304,
    "checks": [
        "installed exact source: carr_library.ui.voice_profiles",
        "installed exact source: carr_library.audio.voice_references",
        "canonical desktop opens",
        "voice-profile menu uses the canonical desktop",
        "native voice dialog finishes its background reference list",
        "native notebook exposes both complete workflows",
        "opening has no reference or package side effects",
        "consent and protected-input choices start unasserted",
        "native editable controls and actions have accessible names",
        "unreviewed actions remain disabled",
        "reference name receives native focus",
        "OS injects native Tab",
        "Tab reaches the speaker field",
        "package workflow action receives native focus",
        "readmission remains a separate disabled native action",
        "idle close settles the owned dialog session"
    ],
    "report": {
        "schema": "carr.voice-profiles-native/1",
        "status": "PASS",
        "check_count": 16,
        "named_editable_controls": 17,
        "named_actions": 21,
        "installed_package": True,
        "actual_native_focus": True,
        "actual_tab_key": True,
        "nvda": "NOT_RUN",
        "recording": "NOT_RUN",
        "playback": "NOT_RUN",
        "inference": "NOT_RUN",
        "cloning_quality": "NOT_QUALIFIED"
    }
}


def voice_profiles_mode(config, *, main_binding=VOICE_PROFILES_MAIN_BINDING):
    """A selected new main cannot bypass its separate native voice receipt."""
    require(type(main_binding) is dict and set(main_binding) == {"blob", "sha256"},
            "Voice native main binding fields differ.")
    main = config.get("source_blobs", {}).get(".github/workflows/carr-windows.yml")
    if main == VOICE_PROFILES_LEGACY_MAIN_BLOB:
        require("voice_profiles_native" not in config,
                "Historical canonical input cannot select new native voice evidence.")
        return False
    require(type(main_binding["blob"]) is str and HEX40.fullmatch(main_binding["blob"]) is not None
            and main_binding["blob"] != VOICE_PROFILES_LEGACY_MAIN_BLOB,
            "NOT_READY: the new native voice main workflow is not pinned.")
    sha_value(main_binding["sha256"], "NOT_READY: the native voice main digest is not pinned.")
    same(main, main_binding["blob"], "Native voice input selects an unreviewed main workflow.")
    same(config.get("voice_profiles_native"), True,
         "The selected main requires its explicit native voice phase.")
    return True


def validate_voice_profiles_proof(raw, proof, config, steps):
    """Pure complete-byte, closed-receipt and actual-step validation."""
    spec = VOICE_PROFILES_NATIVE
    require(type(raw) is bytes and 0 < len(raw) <= spec["max_raw_bytes"],
            "Native voice stdout is empty or exceeds the inherited member bound.")
    require(type(proof) is dict and set(proof) == {
        "schema", "status", "source_commit", "source_tree", "run_id", "run_attempt",
        "producer", "report"}, "Native voice normalized receipt fields differ.")
    same(proof["schema"], "carr.voice-profiles-native-proof/1",
         "Native voice normalized receipt schema differs.")
    same(proof["status"], "PASS", "Native voice normalized receipt did not pass.")
    for key in ("source_commit", "source_tree", "run_id", "run_attempt"):
        same(proof[key], config[key], "Native voice receipt belongs to another execution: " + key)
    producer = proof["producer"]
    require(type(producer) is dict and set(producer) == {"path", "bytes", "sha256"},
            "Native voice producer binding fields differ.")
    same(producer["path"], spec["raw_member"], "Native voice receipt names another stdout member.")
    same(producer["bytes"], len(raw), "Native voice complete stdout byte count differs.")
    same(producer["sha256"], digest(raw), "Native voice complete stdout digest differs.")
    report = proof["report"]
    require(type(report) is dict and set(report) == set(spec["report"]) | {"checks"},
            "Native voice producer report fields differ.")
    for key, expected in spec["report"].items():
        same(report[key], expected, "Native voice producer report differs: " + key)
    same_json_data(report["checks"], spec["checks"], "Native voice ordered check identities differ.")
    text = raw.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
    lines = text.splitlines()
    starts = [index for index, line in enumerate(lines) if line.startswith("{")]
    require(len(starts) == 1, "Native voice stdout lacks one unambiguous final JSON object.")
    first = starts[0]
    labels = [line[len("PASS: "):] for line in lines[:first] if line.startswith("PASS: ")]
    same(labels, spec["checks"], "Native voice stdout lost, reordered or duplicated a PASS label.")
    parsed = json.loads("\n".join(lines[first:]), object_pairs_hook=unique, parse_constant=nonfinite)
    same_json_data(parsed, report, "Native voice final stdout JSON differs from its normalized receipt.")
    require(type(steps) is list and 0 < len(steps) <= 200
            and all(type(step) is dict for step in steps), "Actual native voice step inventory is incomplete.")
    selected = [step for step in steps if step.get("name") == spec["step_name"]]
    require(len(selected) == 1, "The exact native voice step is absent or ambiguous.")
    same(selected[0].get("status"), "completed", "The actual native voice step is incomplete.")
    same(selected[0].get("conclusion"), "success", "The actual native voice step did not succeed.")
    return {"checks": len(spec["checks"]), "named_editable_controls": report["named_editable_controls"],
            "named_actions": report["named_actions"], "raw_bytes": len(raw),
            "raw_sha256": digest(raw), "ordered_check_sha256": digest(canonical(spec["checks"]).encode("utf-8")),
            "installed_package": True, "actual_native_focus": True, "actual_tab_key": True,
            "nvda": "NOT_RUN", "recording": "NOT_RUN", "playback": "NOT_RUN",
            "inference": "NOT_RUN", "cloning_quality": "NOT_QUALIFIED"}


def voice_profiles_native(evidence, source, config, job):
    require(voice_profiles_mode(config), "Native voice phase was not explicitly selected.")
    spec = VOICE_PROFILES_NATIVE
    same(source.entries.get(spec["producer_path"], {}).get("sha"), spec["producer_blob"],
         "The reviewed native voice producer Git binding differs.")
    same(digest(source.raw(spec["producer_path"])), spec["producer_sha256"],
         "The reviewed native voice producer bytes differ.")
    main_path = ".github/workflows/carr-windows.yml"
    same(source.entries.get(main_path, {}).get("sha"), VOICE_PROFILES_MAIN_BINDING["blob"],
         "The selected native voice workflow Git binding differs.")
    same(digest(source.raw(main_path)), VOICE_PROFILES_MAIN_BINDING["sha256"],
         "The selected native voice workflow bytes differ.")
    return validate_voice_profiles_proof(
        evidence.raw(spec["raw_member"]), evidence.json(spec["proof_member"]), config, job["steps"])


def voice_profiles_self_checks():
    """New in-memory controls append to, and never replace, the original 76/15."""
    negative, positive = [], []
    clone = lambda value: json.loads(json.dumps(value))
    def refuses(label, action):
        try:
            action()
        except ValueError:
            negative.append(label)
        else:
            raise AssertionError("Native voice reader control did not refuse: " + label)
    config = {"source_commit": "a" * 40, "source_tree": "b" * 40, "run_id": 19, "run_attempt": 2,
              "source_blobs": {".github/workflows/carr-windows.yml": "c" * 40},
              "voice_profiles_native": True}
    main_binding = {"blob": "c" * 40, "sha256": "d" * 64}
    report = {**clone(VOICE_PROFILES_NATIVE["report"]), "checks": clone(VOICE_PROFILES_NATIVE["checks"])}
    steps = [{"name": VOICE_PROFILES_NATIVE["step_name"], "status": "completed", "conclusion": "success"}]
    def sample(value):
        text = "".join("PASS: " + name + "\r\n" for name in value["checks"])
        text += json.dumps(value, sort_keys=True, indent=2).replace("\n", "\r\n") + "\r\n"
        raw = text.encode("utf-8")
        proof = {"schema": "carr.voice-profiles-native-proof/1", "status": "PASS",
                 **{key: config[key] for key in ("source_commit", "source_tree", "run_id", "run_attempt")},
                 "producer": {"path": VOICE_PROFILES_NATIVE["raw_member"], "bytes": len(raw), "sha256": digest(raw)},
                 "report": clone(value)}
        return raw, proof
    raw, proof = sample(report)
    same(voice_profiles_mode(config, main_binding=main_binding), True, "Explicit voice mode positive failed.")
    validate_voice_profiles_proof(raw, proof, config, steps)
    positive.append("voice-native-complete-crlf-stdout-and-bound-receipt")
    historical = {"source_blobs": {".github/workflows/carr-windows.yml": VOICE_PROFILES_LEGACY_MAIN_BLOB}}
    same(voice_profiles_mode(historical, main_binding=main_binding), False, "Historical voice opt-out failed.")
    positive.append("voice-native-historical-reader-path-retained")
    for key, value in (("source_commit", "e" * 40), ("source_tree", "e" * 40),
                       ("run_id", 20), ("run_attempt", 3)):
        wrong = clone(proof)
        wrong[key] = value
        refuses("voice-native-rebound-" + key,
                lambda wrong=wrong: validate_voice_profiles_proof(raw, wrong, config, steps))
    for key, value in (("path", "foreign-native.txt"), ("bytes", len(raw) - 1), ("sha256", "0" * 64)):
        wrong = clone(proof)
        wrong["producer"][key] = value
        refuses("voice-native-wrong-producer-" + key,
                lambda wrong=wrong: validate_voice_profiles_proof(raw, wrong, config, steps))
    for key, value in (("installed_package", False), ("actual_native_focus", 1),
                       ("named_editable_controls", True), ("named_actions", 20),
                       ("nvda", "PASS"), ("cloning_quality", "QUALIFIED")):
        wrong = clone(report)
        wrong[key] = value
        changed, claimed = sample(wrong)
        refuses("voice-native-invalid-report-" + key,
                lambda changed=changed, claimed=claimed: validate_voice_profiles_proof(changed, claimed, config, steps))
    for label, names in (("missing-check", report["checks"][:-1]),
                         ("duplicate-check", report["checks"] + report["checks"][:1]),
                         ("reordered-check", list(reversed(report["checks"])))):
        wrong = clone(report)
        wrong["checks"] = names
        wrong["check_count"] = len(names)
        changed, claimed = sample(wrong)
        refuses("voice-native-" + label,
                lambda changed=changed, claimed=claimed: validate_voice_profiles_proof(changed, claimed, config, steps))
    wrong = clone(report)
    wrong["unobserved_external_acceptance"] = "PASS"
    changed, claimed = sample(wrong)
    refuses("voice-native-unknown-report-field",
            lambda: validate_voice_profiles_proof(changed, claimed, config, steps))
    def with_raw(changed):
        claimed = clone(proof)
        claimed["producer"].update(bytes=len(changed), sha256=digest(changed))
        return validate_voice_profiles_proof(changed, claimed, config, steps)
    refuses("voice-native-trailing-second-json", lambda: with_raw(raw + b"{}\n"))
    refuses("voice-native-duplicate-json-key",
            lambda: with_raw(raw.replace(b"{\r\n", b'{\r\n  "status": "PASS",\r\n', 1)))
    wrong_raw = raw.replace(("PASS: " + report["checks"][0] + "\r\n").encode("utf-8"), b"", 1)
    refuses("voice-native-missing-printed-pass", lambda: with_raw(wrong_raw))
    wrong = clone(proof)
    wrong["report"]["checks"] = list(reversed(wrong["report"]["checks"]))
    refuses("voice-native-normalized-report-substitution",
            lambda: validate_voice_profiles_proof(raw, wrong, config, steps))
    refuses("voice-native-missing-api-step", lambda: validate_voice_profiles_proof(raw, proof, config, [{}]))
    wrong_steps = clone(steps)
    wrong_steps[0]["conclusion"] = "skipped"
    refuses("voice-native-skipped-api-step",
            lambda: validate_voice_profiles_proof(raw, proof, config, wrong_steps))
    refuses("voice-native-duplicate-api-step", lambda: validate_voice_profiles_proof(raw, proof, config, steps * 2))
    wrong = clone(config)
    del wrong["voice_profiles_native"]
    refuses("voice-native-required-activation-removed",
            lambda: voice_profiles_mode(wrong, main_binding=main_binding))
    wrong = {**historical, "voice_profiles_native": True}
    refuses("voice-native-historical-activation-forbidden",
            lambda: voice_profiles_mode(wrong, main_binding=main_binding))
    refuses("voice-native-unready-workflow-binding",
            lambda: voice_profiles_mode(config, main_binding={"blob": None, "sha256": None}))
    return negative, positive

def self_check():
    """In-memory original parser and finite successor-source-map controls."""
    checks = []
    def refuses(label, action):
        try:
            action()
        except ValueError:
            checks.append(label)
        else:
            raise AssertionError("Reader negative control did not refuse: " + label)

    limits = {"members": 10000, "expanded_bytes": 512 * 1024**2, "member_bytes": 4 * 1024**2}
    parser_raw = (
        b".PASS: tests/ui/test_audio_studio_keyboard.py: junit_passed=4, failed=0, skipped=0, pytest_exit=0\r\n"
        b"Required suites complete: 451; passed=451; failed=0\r")
    memory = io.BytesIO()
    with zipfile.ZipFile(memory, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("known.json", b'{"status":"PASS"}\n')
        archive.writestr("parser.txt", parser_raw)
    evidence = Evidence(memory.getvalue(), {}, limits)
    try:
        same(evidence.json("known.json"), {"status": "PASS"}, "Positive reader control failed.")
        refuses("missing-required-member", lambda: evidence.raw("absent.json"))
        same(evidence.raw("parser.txt"), parser_raw, "Log parsing changed retained raw bytes.")
        parsed = evidence.text("parser.txt")
        same(parsed, parser_raw.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n"),
             "Universal-newline log interpretation differs.")
        same(SOURCE_SUITE_RESULT.findall(parsed),
             [("PASS", "tests/ui/test_audio_studio_keyboard.py", "4", "0", "0", "0")],
             "Complete appended verdict was not preserved.")
        same(SOURCE_SUITE_COMPLETE.findall(parsed), [("451", "451", "0")],
             "CRLF aggregate was not preserved.")
        same(SOURCE_SUITE_RESULT.findall(parsed.replace(".PASS:", "BYPASS:")), [],
             "Partial verdict word was incorrectly admitted.")
    finally:
        evidence.close()
    memory = io.BytesIO()
    with zipfile.ZipFile(memory, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("ci-results/known.json", b"{}")
        archive.writestr("known.json", b"{}")
    def duplicate():
        with zipfile.ZipFile(io.BytesIO(memory.getvalue())) as archive:
            zip_inventory(archive, limits, outer=True)
    refuses("duplicate-normalized-member", duplicate)
    compare_counter(Counter({"one": 2}), Counter({"one": 2}), "Positive Counter control failed.")
    refuses("wrong-function-multiplicity",
            lambda: compare_counter(Counter({"one": 1}), Counter({"one": 2}), "Counter control"))
    identity = {"source_commit": "a" * 40, "source_tree": "b" * 40}
    bound_receipt(dict(identity), identity)
    refuses("wrong-source-identity",
            lambda: bound_receipt({"source_commit": "c" * 40, "source_tree": "b" * 40}, identity))
    # Exercise the finite source-map resolver without files, GitHub or artifacts.
    map_plan = {"post_f169_candidate_overlay": {"expected_source_bindings": F77_BASE_BINDINGS}}
    target = {"source_commit": "c" * 40, "source_tree": "d" * 40,
              "run_id": 1, "job_id": 2, "run_attempt": 1}
    map_config = {**target, "source_blobs": {
        PLAN_PATH: F77_PLAN_BLOB,
        **{row["path"]: row["blob"] for row in F77_BASE_BINDINGS[1:]},
        **{row["path"]: row["after"]["blob"] for row in F77_REVIEWED_CHANGES}}}
    map_overlay = {
        "schema": "carr.final-main-successor-binding-overlay.v1",
        "base_plan": {"path": PLAN_PATH, "blob": F77_PLAN_BLOB},
        "previous_candidate": F77_HISTORY, "previous_reader_config": F77_READER_CONFIG,
        "candidate": target, "changes": F77_REVIEWED_CHANGES,
        "unchanged_bindings": F77_BASE_BINDINGS[1:]}
    expected_map = sorted(
        [dict(row) for row in F77_BASE_BINDINGS[1:]]
        + [{"path": row["path"], **row["after"]} for row in F77_REVIEWED_CHANGES],
        key=lambda row: row["path"])
    same(resolve_successor_source_map(map_plan, map_config, map_overlay), expected_map,
         "The exact reviewed successor source map was not preserved.")
    same(reviewed_plan_bindings(map_plan, {}), F77_BASE_BINDINGS,
         "The original no-overlay source-map path changed.")
    def copy_json(value):
        return json.loads(json.dumps(value))
    wrong = copy_json(map_overlay)
    wrong["candidate"]["source_commit"] = "e" * 40
    refuses("source-map-wrong-target",
            lambda: resolve_successor_source_map(map_plan, map_config, wrong))
    wrong = copy_json(map_overlay)
    wrong["changes"].append({"path": "carr-library/src/carr_library/providers.py"})
    refuses("source-map-unreviewed-path",
            lambda: resolve_successor_source_map(map_plan, map_config, wrong))
    wrong = copy_json(map_overlay)
    wrong["changes"][0]["before"]["blob"] = "e" * 40
    refuses("source-map-changed-prior",
            lambda: resolve_successor_source_map(map_plan, map_config, wrong))
    wrong = copy_json(map_overlay)
    wrong["changes"][0]["after"]["blob"] = "e" * 40
    refuses("source-map-changed-after",
            lambda: resolve_successor_source_map(map_plan, map_config, wrong))
    wrong_plan = copy_json(map_plan)
    del wrong_plan["post_f169_candidate_overlay"]["expected_source_bindings"][1]
    refuses("source-map-dropped-unchanged-binding",
            lambda: resolve_successor_source_map(wrong_plan, map_config, map_overlay))
    # Preserve the exact014 resolver, then exercise only the reviewed repair.
    prior_target = {key: POST014_HISTORY[key] for key in SOURCE_TARGET_FIELDS}
    prior_config = {**copy_json(map_config), **prior_target}
    for change in POST014_REVIEWED_CHANGES:
        prior_config["source_blobs"][change["path"]] = change["before"]["blob"]
    prior_overlay = copy_json(map_overlay)
    prior_overlay["candidate"] = prior_target
    prior_rows = resolve_successor_source_map(map_plan, prior_config, prior_overlay)
    repair_target = {"source_commit": "8" * 40, "source_tree": "9" * 40,
                     "run_id": 3, "job_id": 4, "run_attempt": 1}
    repair_config = {**copy_json(prior_config), **repair_target}
    for change in POST014_REVIEWED_CHANGES:
        repair_config["source_blobs"][change["path"]] = change["after"]["blob"]
    repair_overlay = {
        "schema": "carr.final-main-post014-repair-overlay.v1",
        "base_plan": {"path": PLAN_PATH, "blob": F77_PLAN_BLOB},
        "previous_candidate": POST014_HISTORY,
        "previous_reader_config": POST014_READER_CONFIG,
        "previous_source_overlay": POST014_PRIOR_OVERLAY,
        "candidate": repair_target, "changes": POST014_REVIEWED_CHANGES,
        "unchanged_bindings": prior_rows,
        "resource_additions": {
            "source": {POST014_RESOURCE_MODULE: POST014_RESOURCE_ADDITIONS},
            "installed": {POST014_RESOURCE_MODULE: POST014_RESOURCE_ADDITIONS}},
        "expected_populations": POST014_POPULATIONS}
    repair_rows = sorted(prior_rows + [
        {"path": change["path"], **change["after"]}
        for change in POST014_REVIEWED_CHANGES], key=lambda row: row["path"])
    same(resolve_post014_source_map(map_plan, repair_config, repair_overlay,
                                   prior_config, prior_overlay),
         repair_rows, "The exact reviewed post014 repair map was not preserved.")
    wrong = copy_json(repair_overlay)
    wrong["candidate"]["run_id"] += 1
    refuses("post014-source-map-wrong-target",
            lambda: resolve_post014_source_map(map_plan, repair_config, wrong,
                                               prior_config, prior_overlay))
    wrong_config = copy_json(repair_config)
    wrong_config["source_blobs"][".github/workflows/carr-windows.yml"] = "e" * 40
    refuses("post014-source-map-unreviewed-pin",
            lambda: resolve_post014_source_map(map_plan, wrong_config, repair_overlay,
                                               prior_config, prior_overlay))
    wrong_config = copy_json(repair_config)
    del wrong_config["source_blobs"][F77_BASE_BINDINGS[1]["path"]]
    refuses("post014-source-map-dropped-pin",
            lambda: resolve_post014_source_map(map_plan, wrong_config, repair_overlay,
                                               prior_config, prior_overlay))
    wrong = copy_json(repair_overlay)
    wrong["previous_reader_config"]["blob"] = "e" * 40
    refuses("post014-source-map-rebound-history",
            lambda: resolve_post014_source_map(map_plan, repair_config, wrong,
                                               prior_config, prior_overlay))
    wrong = copy_json(repair_overlay)
    wrong["expected_populations"]["source_cases"] -= 1
    refuses("post014-source-map-wrong-population",
            lambda: resolve_post014_source_map(map_plan, repair_config, wrong,
                                               prior_config, prior_overlay))

    # Synthetic in-memory Counters test additive preservation, never application execution.
    def population_fixture(modules, cases):
        result = {POST014_RESOURCE_MODULE: {"retained_resource_case": 32}}
        for index in range(modules - 1):
            result["tests.reader_control_" + str(index)] = {"retained_case": 1}
        result["tests.reader_control_0"]["retained_case"] += cases - 32 - (modules - 1)
        return result
    before_oracle = {
        "schema": "synthetic-reader-control",
        "source": population_fixture(252, 5813),
        "installed": population_fixture(239, 5485),
        "retained_nonpopulation_field": {"unchanged": True}}
    after_oracle = copy_json(before_oracle)
    for mode in ("source", "installed"):
        after_oracle[mode][POST014_RESOURCE_MODULE].update(POST014_RESOURCE_ADDITIONS)
    same(validate_post014_oracle(before_oracle, after_oracle), POST014_POPULATIONS,
         "Exact additive protected population was not preserved.")
    wrong = copy_json(after_oracle)
    del wrong["source"][POST014_RESOURCE_MODULE]["retained_resource_case"]
    refuses("post014-oracle-dropped-old-case",
            lambda: validate_post014_oracle(before_oracle, wrong))
    wrong = copy_json(after_oracle)
    wrong["installed"][POST014_RESOURCE_MODULE][next(iter(POST014_RESOURCE_ADDITIONS))] += 1
    refuses("post014-oracle-wrong-added-multiplicity",
            lambda: validate_post014_oracle(before_oracle, wrong))
    wrong = copy_json(after_oracle)
    wrong["source"][POST014_RESOURCE_MODULE]["retained_resource_case"] -= 1
    wrong["source"]["tests.reader_control_0"]["retained_case"] += 1
    refuses("post014-oracle-changed-old-multiplicity",
            lambda: validate_post014_oracle(before_oracle, wrong))
    wrong = copy_json(after_oracle)
    wrong["installed"]["tests.reader_control_0"] = {"unreviewed_replacement": 5216}
    refuses("post014-oracle-unrelated-module-change",
            lambda: validate_post014_oracle(before_oracle, wrong))
    wrong = copy_json(after_oracle)
    wrong["retained_nonpopulation_field"]["unchanged"] = False
    refuses("post014-oracle-nonpopulation-change",
            lambda: validate_post014_oracle(before_oracle, wrong))
    # The post-c31 path is opt-in; these pure controls retain every older case.
    qc_c31_config = {**POST_C31_HISTORY, "source_blobs": {
        "carr-library/docs/validation/FINAL_MAIN_ARTIFACT_READ_PLAN_20261127.json": "955081bda0d4a47d8eff6200a010943da7bd0cf2",
        ".github/workflows/carr-windows.yml": "6a826f25a0a4724b5665b3cfbcf34ab97336971d",
        "carr-library/packaging/probe_standard_update_windows.py": "3ac3401e48e937c78142e8d296cb408f32df0429",
        "carr-library/scripts/standard_qualification_shell_acceptance.py": "ec240ce21e39f261a09bf4403179be894c548e8d",
        "carr-library/scripts/v3_acceptance_oracles.json": "b350bdab38415c42d13c69116dd876747e8f0354",
        "carr-library/scripts/r7_native_oracles.json": "c5c734d4d2ed9bda27da443433485f9873a4af76",
        "carr-library/scripts/r7_native_gate.py": "29e75a6415eb914894e9aec62b87b315ccb97f16",
        "carr-library/scripts/reader_interactive_native_gate.py": "7e415972d50ae4851934e60e585b739add6242e4",
        "carr-library/scripts/local_translation_oracles.json": "a954839a9e373b60f13f35b16c57d7160e43750c",
        "carr-library/scripts/translation_scope_oracles.json": "2f2f032e4e3b8d3263e1a7bec1e5fe731bfab9d2",
        "carr-library/scripts/reader_appearance_acceptance_oracle.json": "a63625ec4911c9258927fff5dd8f32e7efe9f665",
        "carr-library/scripts/assistant_interactive_acceptance_oracle.json": "bb16b437acbb980999729a5312ae4322dcd69198",
        "carr-library/scripts/qualify_standard_library.py": "47e868ebfd69cab27a395cda436a4eece1c60643",
        "carr-library/scripts/qualify_reader_appearance.py": "4bb2a090a42dffd5cba9c5c11814a9055b9000ee",
        "carr-library/scripts/local_translation_acceptance.py": "8ab561e746748d5f36fdb30d3f053b7daf8621f9",
        "carr-library/scripts/translation_scope_acceptance.py": "60d841da5b74fde0ee8491899c12aa516b461851",
        "carr-library/packaging/source_wheel.py": "bba3d0cda29b475d51347434d832af9187840547",
        "carr-library/scripts/ci_standard_update.ps1": "0c949fa71eb4e3ebc9e542a42f7f4334347f9e5b",
        "carr-library/scripts/ci_standard_installer.ps1": "f1c00bcdb02b520316d2d9832f0ce4ce61bd2905",
        "carr-library/scripts/ci_check.py": "2d04b9b269ae85c24349ae8d4ad9b295737866fb",
        "carr-library/tests/loopback/test_local_planning.py": "052f67e286ad8fd6eef5ca3274575dd6c177e9ab"
    }}
    qc_older_config = copy_json(prior_config)
    qc_older_config["source_blobs"] = copy_json(qc_c31_config["source_blobs"])
    for change in POST014_REVIEWED_CHANGES:
        qc_older_config["source_blobs"][change["path"]] = change["before"]["blob"]
    qc_c31_overlay = copy_json(repair_overlay)
    qc_c31_overlay["candidate"] = dict(POST_C31_HISTORY)
    qc_prior_rows = resolve_post014_source_map(
        map_plan, qc_c31_config, qc_c31_overlay, qc_older_config, prior_overlay)
    qc_target = {"source_commit": "6" * 40, "source_tree": "7" * 40,
                 "run_id": 5, "job_id": 6, "run_attempt": 1}
    qc_config = {**copy_json(qc_c31_config), **qc_target}
    for change in POST_C31_REVIEWED_CHANGES:
        qc_config["source_blobs"][change["path"]] = change["after"]["blob"]
    qc_overlay = {
        "schema": "carr.final-main-post-c31-silence-overlay.v1",
        "base_plan": {"path": PLAN_PATH, "blob": F77_PLAN_BLOB},
        "previous_candidate": POST_C31_HISTORY,
        "previous_reader_config": POST_C31_READER_CONFIG,
        "previous_source_overlay": POST_C31_PRIOR_OVERLAY,
        "candidate": qc_target, "changes": POST_C31_REVIEWED_CHANGES,
        "unchanged_bindings": qc_prior_rows,
        "qc_additions": {"source": POST_C31_QC_ADDITIONS,
                         "installed": POST_C31_QC_ADDITIONS},
        "expected_populations": POST_C31_POPULATIONS}
    qc_expected_map = {row["path"]: dict(row) for row in qc_prior_rows}
    for change in POST_C31_REVIEWED_CHANGES:
        qc_expected_map[change["path"]] = {"path": change["path"], **change["after"]}
    same(resolve_post_c31_source_map(
        map_plan, qc_config, qc_overlay, qc_c31_config, qc_c31_overlay,
        qc_older_config, prior_overlay),
        [qc_expected_map[path] for path in sorted(qc_expected_map)],
        "The exact reviewed post-c31 source map was not preserved.")

    def qc_resolve(candidate_config, candidate_overlay):
        return resolve_post_c31_source_map(
            map_plan, candidate_config, candidate_overlay, qc_c31_config,
            qc_c31_overlay, qc_older_config, prior_overlay)

    wrong = copy_json(qc_overlay)
    wrong["candidate"]["job_id"] += 1
    refuses("post-c31-source-map-wrong-target", lambda: qc_resolve(qc_config, wrong))
    wrong_config = copy_json(qc_config)
    wrong_config["source_blobs"]["carr-library/scripts/ci_check.py"] = "e" * 40
    refuses("post-c31-source-map-unreviewed-runner-pin",
            lambda: qc_resolve(wrong_config, qc_overlay))
    wrong_config = copy_json(qc_config)
    del wrong_config["source_blobs"]["carr-library/scripts/qualify_standard_library.py"]
    refuses("post-c31-source-map-dropped-pin", lambda: qc_resolve(wrong_config, qc_overlay))
    wrong = copy_json(qc_overlay)
    wrong["previous_reader_config"]["blob"] = "e" * 40
    refuses("post-c31-source-map-rebound-history", lambda: qc_resolve(qc_config, wrong))
    wrong = copy_json(qc_overlay)
    wrong["expected_populations"]["installed_cases"] -= 1
    refuses("post-c31-source-map-wrong-population", lambda: qc_resolve(qc_config, wrong))
    wrong_config = copy_json(qc_config)
    wrong_config["post014_binding_overlay"] = {"path": POST014_OVERLAY_PATH, "sha256": "e" * 64}
    refuses("post-c31-source-map-ambiguous-locator",
            lambda: qc_resolve(wrong_config, qc_overlay))

    def qc_population_fixture(modules, cases):
        result = {module: {"retained_owner_case": count}
                  for module, count in POST_C31_OLD_MODULE_CASES.items()}
        for index in range(modules - len(result)):
            result["tests.qc_reader_control_" + str(index)] = {"retained_case": 1}
        result["tests.qc_reader_control_0"]["retained_case"] += (
            cases - sum(sum(rows.values()) for rows in result.values()))
        return result

    qc_before_oracle = {
        "schema": "synthetic-reader-control",
        "source": qc_population_fixture(252, 5821),
        "installed": qc_population_fixture(239, 5493),
        "retained_nonpopulation_field": {"unchanged": True}}
    qc_after_oracle = copy_json(qc_before_oracle)
    for mode in ("source", "installed"):
        for module, additions in POST_C31_QC_ADDITIONS.items():
            qc_after_oracle[mode][module].update(additions)
    same(validate_post_c31_oracle(qc_before_oracle, qc_after_oracle), POST_C31_POPULATIONS,
         "Exact additive silence-inspection populations were not preserved.")
    for module, additions in POST_C31_QC_ADDITIONS.items():
        wrong = copy_json(qc_after_oracle)
        del wrong["source"][module]["retained_owner_case"]
        refuses("post-c31-oracle-dropped-old-case:" + module,
                lambda: validate_post_c31_oracle(qc_before_oracle, wrong))
        wrong = copy_json(qc_after_oracle)
        wrong["installed"][module][next(iter(additions))] += 1
        refuses("post-c31-oracle-wrong-added-multiplicity:" + module,
                lambda: validate_post_c31_oracle(qc_before_oracle, wrong))
    first_module = next(iter(POST_C31_QC_ADDITIONS))
    wrong = copy_json(qc_after_oracle)
    wrong["source"][first_module]["retained_owner_case"] -= 1
    wrong["source"]["tests.qc_reader_control_0"]["retained_case"] += 1
    refuses("post-c31-oracle-changed-old-multiplicity",
            lambda: validate_post_c31_oracle(qc_before_oracle, wrong))
    wrong = copy_json(qc_after_oracle)
    wrong["installed"]["tests.qc_reader_control_0"]["unreviewed_case"] = 1
    refuses("post-c31-oracle-unrelated-module-change",
            lambda: validate_post_c31_oracle(qc_before_oracle, wrong))
    wrong = copy_json(qc_after_oracle)
    wrong["retained_nonpopulation_field"]["unchanged"] = False
    refuses("post-c31-oracle-nonpopulation-change",
            lambda: validate_post_c31_oracle(qc_before_oracle, wrong))
    wrong = copy_json(qc_after_oracle)
    wrong["source"][first_module]["unreviewed_inspection_case"] = 1
    refuses("post-c31-oracle-unreviewed-new-name",
            lambda: validate_post_c31_oracle(qc_before_oracle, wrong))
    canonical_negative, canonical_positive = canonical_self_checks()
    checks.extend(canonical_negative)
    voice_negative, voice_positive = voice_profiles_self_checks()
    checks.extend(voice_negative)
    SUMMARY["members"].clear()
    print(json.dumps({"schema": "carr-full-main-reader-self-check/1", "status": "PASS",
                      "negative_controls": checks,
                      "positive_controls": ["appended-verdict-and-universal-newlines",
                                            "exact-reviewed-successor-source-map",
                                            "exact-reviewed-post014-source-map",
                                            "exact-additive-resource-populations",
                                            "exact-reviewed-post-c31-source-map",
                                            "exact-additive-silence-qc-populations"] + canonical_positive + voice_positive,
                      "actual_application_execution": "NOT_RUN"},
                     sort_keys=True), flush=True)


def inspect(config):
    require(config["schema"] == "carr-full-main-reader-input/1", "Reader input schema differs.")
    for key in ("source_commit", "source_tree"):
        require(type(config.get(key)) is str and HEX40.fullmatch(config[key]) is not None,
                "An exact known candidate source identity is required.")
    for key in ("run_id", "job_id", "run_attempt"):
        require(type(config.get(key)) is int and config[key] > 0, "An actual run/job identity is required.")
    pin = config.get("artifact")
    require(type(pin) is dict and set(pin) == {"id", "name", "bytes", "sha256"},
            "Exact completed artifact fields are required.")
    require(type(pin["id"]) is int and pin["id"] > 0 and type(pin["bytes"]) is int and pin["bytes"] > 0
            and type(pin["name"]) is str and pin["name"]
            and type(pin["sha256"]) is str and HEX64.fullmatch(pin["sha256"]) is not None,
            "NOT_READY: actual completed artifact metadata is not pinned.")
    if canonical_mode(config):
        preflight_canonical_declaration(config)
    run = api("/actions/runs/" + str(config["run_id"]))
    for key, expected in (("id", config["run_id"]), ("head_sha", config["source_commit"]),
                          ("run_attempt", config["run_attempt"]),
                          ("event", config["expected_event"] if canonical_mode(config) else "pull_request"),
                          ("path", ".github/workflows/carr-windows.yml"), ("status", "completed")):
        same(run[key], expected, "Actual workflow run identity/state differs: " + key)
    jobs = api("/actions/runs/" + str(config["run_id"]) + "/attempts/"
               + str(config["run_attempt"]) + "/jobs?per_page=100")
    require(type(jobs["total_count"]) is int and jobs["total_count"] == len(jobs["jobs"]) <= 100,
            "Run job inventory is incomplete.")
    matching = [row for row in jobs["jobs"] if row["id"] == config["job_id"]]
    require(len(matching) == 1, "The exact main job is absent or ambiguous.")
    job = matching[0]
    same(job["head_sha"], config["source_commit"], "Main job source differs.")
    same(job["status"], "completed", "Main job is not complete.")
    SUMMARY["actual_run"] = {key: run.get(key) for key in ("id", "head_sha", "run_attempt", "event", "conclusion")}
    SUMMARY["actual_job"] = {key: job.get(key) for key in ("id", "name", "head_sha", "status", "conclusion")}
    source = Source(config)
    for path, blob in config["source_blobs"].items():
        same(source.entries.get(path, {}).get("sha"), blob, "Reviewed source binding differs: " + path)
        source.raw(path)
    plan = source.json(PLAN_PATH)
    for row in reviewed_plan_bindings(plan, config):
        same(source.entries[row["path"]]["sha"], row["blob"], "Plan source blob differs.")
        same(digest(source.raw(row["path"])), row["sha256"], "Plan source bytes differ.")
    if canonical_mode(config):
        extension = checked_metadata(config["wheel_extension"]["path"], config["wheel_extension"]["sha256"])
    else:
        extension_raw = ROOT.joinpath(*config["wheel_extension"]["path"].split("/")).read_bytes()
        same(digest(extension_raw), config["wheel_extension"]["sha256"], "Wheel-selection extension changed.")
        extension = json_bytes(extension_raw)
    same(extension["base_plan_blob"], config["source_blobs"][PLAN_PATH], "Wheel extension has another base plan.")
    same(extension["source_commit"], config["source_commit"], "Wheel extension has another source candidate.")
    same(extension["allowed_prefixes"], [
        "standard-update/original-application-wheel/",
        "standard-update/previous-application-wheel/"], "Wheel extension expands its exact prefixes.")
    if canonical_mode(config):
        same(set(extension), {"schema", "status", "base_plan_blob", "source_commit", "source_tree",
            "run_id", "job_id", "run_attempt", "allowed_prefixes"}, "Canonical wheel declaration fields differ.")
        same(extension["schema"], "carr.full-main-public-wheel-selection-canonical.v1",
             "Canonical wheel declaration schema differs.")
        same(extension["status"], "REVIEWED_SOURCE_AND_ACTUAL_EXECUTION",
             "NOT_READY: canonical wheel selection is not finalized.")
        for key in SOURCE_TARGET_FIELDS:
            same(extension[key], config[key], "Canonical wheel declaration has another execution target.")
    limits = plan["existing_bounds"]
    same(config["bounds"], {key: limits[key] for key in ("archive_bytes", "members", "expanded_bytes", "member_bytes")},
         "Reader silently changed its inherited archive limits.")
    require(pin["bytes"] <= limits["archive_bytes"], "Actual artifact exceeds the inherited archive cap; review its measured size.")
    base = "/actions/artifacts/" + str(pin["id"])
    metadata = api(base, 65536)
    for key, expected in (("id", pin["id"]), ("name", pin["name"]), ("size_in_bytes", pin["bytes"]),
                          ("digest", "sha256:" + pin["sha256"]), ("expired", False)):
        same(metadata[key], expected, "Actual artifact metadata differs: " + key)
    same(metadata["workflow_run"]["id"], config["run_id"], "Artifact belongs to another run.")
    same(metadata["workflow_run"]["head_sha"], config["source_commit"], "Artifact belongs to another source.")
    raw = read("https://api.github.com/repos/" + REPOSITORY + base + "/zip", limits["archive_bytes"])
    same(len(raw), pin["bytes"], "Artifact bytes differ from completed metadata.")
    same(digest(raw), pin["sha256"], "Artifact digest differs from completed metadata.")
    SUMMARY["artifact"] = dict(pin)
    evidence = Evidence(raw, plan, limits)
    SUMMARY["archive_read"] = "PASS"
    try:
        phase("closed-selection-and-complete-member-hashes", lambda: closed_members(evidence, plan, config))
        state = {}
        def wheel_phase():
            state["wheel"] = source_and_public_wheel(evidence, source, config)
            return {key: value for key, value in state["wheel"].items() if key != "package_hashes"}
        phase("exact-public-B-wheel", wheel_phase)
        if canonical_mode(config):
            phase("complete-current-source-and-installed-bindings",
                  lambda: current_source_bindings(evidence, source, config, state["wheel"]))
        def runtime_phase():
            state["ffmpeg"] = runtime_boundaries(evidence, source, config)
            return SUMMARY["runtime"]
        phase("runtime-and-sealed-source-metadata", runtime_phase)
        phase("protected-source-population", lambda: source_population(evidence, source, config))
        phase("protected-installed-population", lambda: installed_population(evidence, source, config))
        native = source.json("carr-library/scripts/r7_native_oracles.json")
        same(set(native), {row["kind"] for row in plan["native_receipts"]}, "Native oracle family set changed.")
        same(len(native), 21, "Native family count changed.")
        for row in plan["native_receipts"]:
            phase("native-" + row["kind"], lambda row=row: native_kind(
                evidence, source, config, native, row, state["ffmpeg"]))
        if canonical_mode(config) and voice_profiles_mode(config):
            phase("voice-reference-and-package-native-controls",
                  lambda: voice_profiles_native(evidence, source, config, job))
        phase("reader-interactive-native", lambda: reader_interactive(evidence, source, config))
        phase("numeric-loopback-planning", lambda: loopback(evidence, source, config))
        phase("local-and-existing-translation", lambda: translation(evidence, source, config, state["wheel"]))
        phase("ordinary-maintenance-managed-and-library", lambda: standard(evidence, source, config, state["wheel"]))
        phase("early-shell-classification", lambda: shell_classification(evidence, source, config, plan))
        def same_full_bundle():
            prefixes = {row["installed_prefix"] for row in SUMMARY["phases"].values()
                        if row["status"] == "PASS" and "installed_prefix" in row}
            require(len(prefixes) == 1, "Native/reader/planning/translation receipts name different full-bundle interpreters.")
            return {"one_installed_prefix": True}
        phase("same-full-bundle-native-origins", same_full_bundle)
        source.unchanged()
        if canonical_mode(config):
            for metadata_path, metadata_raw in CANONICAL_METADATA.items():
                same(ROOT.joinpath(*metadata_path.split("/")).read_bytes(), metadata_raw,
                     "A reviewed canonical declaration changed during inert reading.")
        SUMMARY["source_files_verified"] = source.used
        SUMMARY["selected_member_count"] = len(evidence.selected)
        all_pass = all(row["status"] == "PASS" for row in SUMMARY["phases"].values())
        SUMMARY["application_evidence"] = "PASS" if all_pass and job["conclusion"] == "success" else "FAIL"
        SUMMARY["status"] = SUMMARY["application_evidence"]
        SUMMARY["limits"] = [
            "This is an inert cross-check of one completed job's public receipts, not new application execution.",
            "Native executables, compiled setups, model/runtime bytes and private fixtures are not retained here and were not rehashed.",
            "Public wheel bytes and RECORD/source closure were checked without importing or installing a wheel.",
            "Unselected artifact members and absent receipts never qualify an omitted workflow.",
            "Private-runtime quality, manual NVDA, physical-audio devices, signing and redistribution clearance are not claimed.",
            "Source selector overlaps are reported separately from the exact reviewed protected populations.",
        ]
    finally:
        evidence.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-check", action="store_true")
    parser.add_argument("--output-dir", type=Path, default=Path("main-reader-results"))
    args = parser.parse_args()
    require(sys.flags.isolated and sys.flags.dont_write_bytecode, "Use isolated stdlib Python with -I -B.")
    if args.self_check:
        self_check()
        return 0
    args.output_dir.mkdir(parents=True, exist_ok=False)
    config_raw = CONFIG_PATH.read_bytes()
    SUMMARY["reader_source_sha256"] = digest(Path(__file__).read_bytes())
    SUMMARY["reader_config_sha256"] = digest(config_raw)
    SUMMARY["reader_commit"] = os.environ.get("GITHUB_SHA")
    try:
        inspect(json_bytes(config_raw))
    except Exception as error:
        SUMMARY["status"] = "FAIL"
        SUMMARY["fatal"] = type(error).__name__ + ": " + str(error)[:2400]
    encoded = (json.dumps(SUMMARY, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")
    require(len(encoded) <= 2 * 1024**2, "Structured reader result exceeded its explicit output bound.")
    with (args.output_dir / "main-artifact-reader-result.json").open("xb") as stream:
        stream.write(encoded)
    compact = {key: SUMMARY[key] for key in
               ("schema", "status", "archive_read", "application_evidence", "no_archive_execution")}
    compact.update(result_sha256=digest(encoded), phases=len(SUMMARY["phases"]),
                   failed_phases=[key for key, value in SUMMARY["phases"].items() if value["status"] != "PASS"],
                   members_hashed=len(SUMMARY["members"]))
    if "fatal" in SUMMARY:
        compact["fatal"] = SUMMARY["fatal"]
    print("FINAL_INERT_READ", json.dumps(compact, ensure_ascii=False, sort_keys=True), flush=True)
    return 0 if SUMMARY["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
