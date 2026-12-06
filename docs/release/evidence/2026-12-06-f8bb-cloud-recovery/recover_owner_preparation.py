#!/usr/bin/env python3
"""Restore and execute one explicitly elected source/owner preparation.

This recovery job never changes a canonical source/owner ref, starts a producer,
or grants Windows acceptance. Existing reviewed programs retain all checks.
Each actual collector/proof/freezer stage is invoked at most once.
"""
from __future__ import annotations

import argparse
import ast
import base64
import copy
from datetime import datetime, timezone
import gzip
import hashlib
import importlib.metadata
import importlib.util
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
import tarfile
import time
import tomllib
import traceback
import urllib.error
import urllib.parse
import urllib.request
import zipfile

PINS_SHA256 = "9a0cc03a268fc633c16a75766744d6ec58e4f3af1c4042650f60f9ad06df57e2"
API_ROOT = "https://api.github.com/repos/Oleksii-debug/AudioTacticalFPS/"
PUBLIC_REMOTE = "https://github.com/Oleksii-debug/AudioTacticalFPS.git"
CONTROL_PATHS = (
    ".github/scripts/canonical_product_source_binding.ps1",
    ".github/scripts/run_canonical_focused_cohort.py",
    ".github/workflows/resonance-owner-install.yml",
)
NEW_MODULES = (
    "tests/audio/test_res08_output_metadata.py",
    "tests/audio/test_res08_output_metadata_real.py",
)
OLD_FIXTURE = "094146aebafefd6b39133b29425f5e6727a20bd2"
NEW_FIXTURE = "08fe057bba1b14aadd14e5a4c4eafb5d1888c13f"
C6 = "eabf8f98031e3eca6972e3e5009941704841f6f3"
RFIX = "2672d8e1d36e5d533b59d7e1963ee1d321400b93"
C7 = "6cf2cec5d18f5b50bba29493524b957485e6b201"
INACTIVE_JOIN = "7ea3e1df0c6a638552429842d634899adf1054ad"
PRIOR_SOURCE = "8ad6aaa133e2c3659032ac4ddb28f17471a8119f"
TOOL_PINS = {
    "collect_current_inventory.py": "e5966c2fcf0ac8658d7500f93219ad5c81fb099e477d4d07a5eb06c6bfb04e07",
    "prepare_consumer_binding.py": "518af1dfab307a0854321896facb9e45569a326e20aa6e8c4f267dde4f8a400b",
    "qualify_successor_freezer.py": "2a7cac47ffebe0bb3c31ff5a60d30c599d019fbf2d34f1ebdff646ce88325f2a",
}
RESOURCE_OPTIONS = (
    ("core.deltaBaseCacheLimit", "0"), ("core.packedGitLimit", "32m"),
    ("core.packedGitWindowSize", "16m"), ("pack.threads", "1"),
    ("checkout.workers", "1"), ("core.preloadindex", "false"),
)
BUNDLE_PATH = ".github/scripts/carr_windows_full_bundle.ps1"
FIXTURE_PATH = "carr-library/tests/extract/test_runtime_identity.py"
BUNDLE_BEFORE = "968cdd80247a18f7c89e5780467120f154e0105e"
BUNDLE_AFTER = "7bcaa116a00f4ef51783c3d8048ffe07957fe0ec"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def blob(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()


def json_bytes(value):
    return (json.dumps(value, ensure_ascii=True, separators=(",", ":")) + "\n").encode("ascii")


def write(path, raw, *, replace=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb" if replace else "xb") as stream:
        stream.write(raw)


def save(path, value, *, replace=False):
    write(path, json_bytes(value), replace=replace)


def read(path):
    return json.loads(path.read_bytes())


def now():
    return datetime.now(timezone.utc).isoformat()


def safe_name(name):
    value = PurePosixPath(name)
    require(name and not value.is_absolute() and "\\" not in name
            and all(part not in ("", ".", "..", ".git") for part in name.split("/")),
            "Unsafe original member name")
    return value


class Recovery:
    def __init__(self, args):
        pins_raw = Path(__file__).with_name("recovery-pins.json").read_bytes()
        require(sha(pins_raw) == PINS_SHA256, "The immutable recovery pins changed")
        self.pins = json.loads(pins_raw)
        self.work = args.work.resolve()
        self.repo = args.source_checkout.resolve()
        self.python = args.python.resolve()
        self.evidence = self.work / "evidence"
        self.publication = self.work / "publication"
        require(not self.work.is_relative_to(self.repo)
                and not self.repo.is_relative_to(self.work), "Work and source must be separate")
        require(self.work != Path("/") and self.work.name == "b0db-f8bb-recovery",
                "Use the declared task-owned work directory")
        self.evidence.mkdir(parents=True, exist_ok=True)
        self.publication.mkdir(parents=True, exist_ok=True)
        self.run_id = os.environ.get("GITHUB_RUN_ID", "")
        self.run_attempt = os.environ.get("GITHUB_RUN_ATTEMPT", "")
        require(re.fullmatch(r"[1-9][0-9]*", self.run_id or ""),
                "A genuine recovery run ID is required for isolated names")
        require(self.run_attempt == "1", "This preparatory job has no automatic rerun")
        self.candidate_ref = "resonance/b0db-cloud-owner-control-candidate-f8bb-" + self.run_id
        self.docs_ref = "docs/b0db-f8bb-cloud-proof-" + self.run_id
        self.handoff_ref = "docs/b0db-f8bb-cloud-controls-" + self.run_id
        self.created_docs_trees = set()
        self.created_docs_commits = set()
        api_directory = self.evidence / "api"
        self.api_sequence = max((int(path.stem) for path in api_directory.glob("[0-9][0-9][0-9].json")), default=0)
        self.summary = {
            "schema": "resonance.f8bb-isolated-cloud-preparation/1",
            "source": self.pins["source"], "source_tree": self.pins["source_tree"],
            "product_tree": self.pins["product_tree"], "started_at_utc": now(),
            "preparatory_run_id": self.run_id, "preparatory_run_attempt": 1,
            "producer_run_id": None, "producer_run_attempt": None,
            "producer_workflow_id": None, "producer_job_id": None,
            "owner_activation": "NOT_PERFORMED", "source_ref_mutation": "NOT_PERFORMED",
            "windows_acceptance": "NOT_GRANTED", "phase": args.phase, "status": "RUNNING",
            "candidate_ref": self.candidate_ref, "docs_ref": self.docs_ref,
        }
        self.generator = self.work / "composition/res08-probe-continuation/prepare_res08_probe_successor.py"
        self.assembler = self.generator.with_name("assemble_res08_probe_packet.py")
        self.packet = self.evidence / "packet"
        self.controls = self.evidence / "controls"
        self.restored = self.work / "restored"
        self.tools = self.work / "tools"
        self.template_root = self.work / "templates"

    def api(self, method, endpoint, payload=None):
        require(not endpoint.startswith("/") and ".." not in endpoint
                and "://" not in endpoint, "Only this repository API is admitted")
        if method != "GET":
            require(method == "POST" and endpoint in
                    ("git/blobs", "git/trees", "git/commits", "git/refs"),
                    "No API mutation outside new Git objects and new refs")
            if endpoint == "git/trees":
                prefix = "docs/release/evidence/2026-12-06-f8bb-cloud-recovery/"
                require(payload["base_tree"] == self.pins["source_tree"] and payload["tree"]
                        and all(row["path"].startswith(prefix)
                                and row["mode"] == "100644" and row["type"] == "blob"
                                for row in payload["tree"]),
                        "The Actions token may write only this run's docs handoff/evidence")
            if endpoint == "git/commits":
                require(payload["parents"] == [self.pins["source"]]
                        and payload["tree"] in self.created_docs_trees,
                        "The Actions token may commit only its own docs-only tree")
            if endpoint == "git/refs":
                require(payload["ref"] in ("refs/heads/" + self.handoff_ref,
                                          "refs/heads/" + self.docs_ref)
                        and payload["sha"] in self.created_docs_commits,
                        "The Actions token cannot publish owner/control/canonical refs")
        token = os.environ.get("GITHUB_TOKEN")
        require(token, "The standard contents-write GITHUB_TOKEN is required")
        headers = {"Authorization": "Bearer " + token,
                   "Accept": "application/vnd.github+json",
                   "Content-Type": "application/json",
                   "X-GitHub-Api-Version": "2022-11-28",
                   "User-Agent": "resonance-isolated-f8bb-preparation"}
        data = None if payload is None else json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(API_ROOT + endpoint, data=data, headers=headers, method=method)
        self.api_sequence += 1
        record = {"method": method, "endpoint": endpoint, "started_at_utc": now()}
        try:
            with urllib.request.urlopen(request, timeout=90) as response:
                raw = response.read(64 * 1024 * 1024 + 1)
                require(len(raw) <= 64 * 1024 * 1024, "Unexpected API response size")
                result = json.loads(raw)
                record.update(status=response.status, bytes=len(raw), sha256=sha(raw))
                if method == "POST" or endpoint.startswith(("git/commits/", "git/ref/")):
                    record["response"] = result
                if method == "POST" and endpoint == "git/trees":
                    self.created_docs_trees.add(result["sha"])
                if method == "POST" and endpoint == "git/commits":
                    self.created_docs_commits.add(result["sha"])
                return result
        except Exception as exc:
            record["error"] = type(exc).__name__ + ": " + str(exc)
            raise
        finally:
            save(self.evidence / "api" / ("%03d.json" % self.api_sequence), record)

    def get_blob(self, oid):
        value = self.api("GET", "git/blobs/" + oid)
        require(value["sha"] == oid and value["encoding"] == "base64", "Git blob response identity differs")
        raw = base64.b64decode(value["content"], validate=False)
        require(len(raw) == value["size"] and blob(raw) == oid, "Git blob raw identity differs")
        return raw

    def guards(self):
        actual = {}
        for name, expected in ((self.pins["source_ref"], self.pins["source"]),
                               (self.pins["owner_ref"], self.pins["previous_owner"])):
            result = self.api("GET", "git/ref/heads/" + urllib.parse.quote(name, safe="/"))
            require(result["object"]["type"] == "commit" and result["object"]["sha"] == expected,
                    "The elected canonical source/owner moved; this recovery must stop")
            actual[name] = expected
        return actual

    def clean_env(self):
        env = {key: value for key, value in os.environ.items()
               if not key.startswith(("GITHUB_", "ACTIONS_")) and key not in ("GH_TOKEN", "GH_ENTERPRISE_TOKEN")}
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        env["PYTHONUTF8"] = "1"
        return env

    def run(self, label, command, *, cwd=None, timeout=600, clean=False):
        directory = self.evidence / "commands"
        directory.mkdir(exist_ok=True)
        receipt_path = directory / (label + ".json")
        require(not receipt_path.exists(), "A stage cannot be repeated: " + label)
        log = directory / (label + ".log")
        record = {"command": [str(x) for x in command], "cwd": str(cwd) if cwd else None,
                  "started_at_utc": now(), "timeout_seconds": timeout,
                  "ambient_github_removed": clean}
        started = time.monotonic()
        try:
            with log.open("xb") as stream:
                result = subprocess.run([str(x) for x in command], cwd=cwd,
                                        env=self.clean_env() if clean else None,
                                        stdout=stream, stderr=subprocess.STDOUT, timeout=timeout)
            record["exit_code"] = result.returncode
            require(result.returncode == 0, "Stage failed: " + label + "; original log retained")
        except Exception as exc:
            record["error"] = type(exc).__name__ + ": " + str(exc)
            raise
        finally:
            record["seconds"] = round(time.monotonic() - started, 3)
            record["completed_at_utc"] = now()
            if log.exists():
                record["log_sha256"] = sha(log.read_bytes())
            save(receipt_path, record)

    def git(self, *args):
        return subprocess.check_output(["git", "-C", str(self.repo), *args],
                                       timeout=180, stderr=subprocess.PIPE).decode("utf-8").strip()

    def metadata(self, commit):
        rows = self.git("show", "-s", "--format=%H%n%T%n%P", commit).splitlines()
        require(len(rows) == 3 and rows[0] == commit, "Actual Git commit metadata is absent")
        return {"commit": rows[0], "tree": rows[1], "parents": rows[2].split()}

    def source_map(self):
        require(self.git("rev-parse", "HEAD") == self.pins["source"], "Checkout is not the elected source")
        require(self.git("rev-parse", "HEAD^{tree}") == self.pins["source_tree"], "Root tree changed")
        require(self.git("rev-parse", "HEAD:carr-library") == self.pins["product_tree"], "Product tree changed")
        require(not self.git("status", "--porcelain", "--untracked-files=no"), "Tracked checkout is dirty")
        require(self.git("config", "--get", "remote.origin.url") in (PUBLIC_REMOTE, PUBLIC_REMOTE[:-4]),
                "The actual proof must use the credential-free public repository remote")
        entries = {}
        for line in self.git("-c", "core.quotepath=false", "ls-tree", "-r", self.pins["source"]).splitlines():
            details, path = line.split("\t", 1)
            mode, kind, oid = details.split()
            require(mode == "100644" and kind == "blob" and path not in entries, "Source mode/path changed")
            entries[path] = oid
        require(len(entries) == 6132, "The complete elected source map changed")
        return entries

    def restore_archive(self, item):
        target = self.restored / item["name"]
        require(not target.exists(), "Original archive was already restored")
        manifest_raw = self.get_blob(item["manifest_blob"])
        require(sha(manifest_raw) == item["manifest_sha256"], "Original manifest hash changed")
        manifest = json.loads(manifest_raw)
        rows = dict(manifest[item["members_key"]])
        if item["name"] == "collection":
            name = "collection-evidence-files.json"
            require(name not in rows and len(rows) == 24,
                    "The collection's exact 24-member original index differs")
            rows[name] = {"bytes": len(manifest_raw), "sha256": sha(manifest_raw),
                          "git_blob": item["manifest_blob"]}
        require(isinstance(rows, dict) and len(rows) == item["members"], "Original member inventory changed")
        container = self.get_blob(item["blob"])
        raw = base64.b64decode(container, validate=False) if item["format"] == "base64-tar.gz" else container
        require(len(raw) == item["bytes"] and sha(raw) == item["sha256"], "Original archive changed")
        data = {}
        if item["format"] == "zip":
            with zipfile.ZipFile(io.BytesIO(raw)) as archive:
                for member in archive.infolist():
                    require(not member.is_dir() and member.filename not in data, "Unexpected ZIP member")
                    require((member.external_attr >> 16) & 0o170000 != 0o120000, "ZIP symlink forbidden")
                    data[member.filename] = archive.read(member)
        else:
            with tarfile.open(fileobj=io.BytesIO(raw), mode="r:gz") as archive:
                for member in archive.getmembers():
                    require(member.isfile() and member.name not in data, "Unexpected tar member")
                    data[member.name] = archive.extractfile(member).read()
        require(set(data) == set(rows), "Original archive member list differs")
        require(sum(map(len, data.values())) < 64 * 1024 * 1024, "Unexpected original archive size")
        for name, content in data.items():
            safe_name(name)
            row = rows[name]
            require(len(content) == row["bytes"] and sha(content) == row["sha256"]
                    and blob(content) == row["git_blob"], "Original member identity differs: " + name)
            write(target / name, content)
        save(self.evidence / "restored-archives" / (item["name"] + ".json"),
             {"locator": item, "manifest_sha256": sha(manifest_raw),
              "members": rows, "status": "EXACT_ORIGINAL_BYTES_RESTORED"})
        return target

    def derive_programs(self):
        original_gen = (self.restored / "preparation/continuation/prepare_res08_probe_successor.py").read_bytes()
        original_asm = (self.restored / "preparation/continuation/assemble_res08_probe_packet.py").read_bytes()
        require(sha(original_gen) == self.pins["generator_before"]
                and sha(original_asm) == self.pins["assembler_before"], "Reviewed derivation preimages differ")
        require(original_gen.count(OLD_FIXTURE.encode()) == 2, "Expected two installed fixture pins")
        generated = original_gen.replace(OLD_FIXTURE.encode(), NEW_FIXTURE.encode())
        require(sha(generated) == self.pins["generator_after"]
                and generated.replace(NEW_FIXTURE.encode(), OLD_FIXTURE.encode()) == original_gen,
                "Generator two-pin inverse differs")
        old = original_asm.decode("utf-8")
        replacements = [
            ('GENERATOR_SHA = "' + self.pins["generator_before"] + '"',
             'GENERATOR_SHA = "' + self.pins["generator_after"] + '"'),
            ('REQUIRED_PATHS = set(RES08_POSTIMAGES) | set(MANAGED_PATHS) | set(METADATA_PATHS) | {DEPENDENCY_WORKFLOW, DEPENDENCY_BUNDLE}',
             'RUNTIME_IDENTITY_MODULE = "tests/extract/test_runtime_identity.py"\n'
             'RUNTIME_IDENTITY_PATH = "carr-library/" + RUNTIME_IDENTITY_MODULE\n'
             'RUNTIME_IDENTITY_BEFORE = "' + OLD_FIXTURE + '"\n'
             'RUNTIME_IDENTITY_AFTER = "' + NEW_FIXTURE + '"\n'
             'REQUIRED_PATHS = set(RES08_POSTIMAGES) | set(MANAGED_PATHS) | set(METADATA_PATHS) | {DEPENDENCY_WORKFLOW, DEPENDENCY_BUNDLE, RUNTIME_IDENTITY_PATH}'),
            ('    for path, expected in RES08_POSTIMAGES.items():\n'
             '        assert final_delta[path]["after"] == expected\n',
             '    for path, expected in RES08_POSTIMAGES.items():\n'
             '        assert final_delta[path]["after"] == expected\n'
             '    assert final_delta[RUNTIME_IDENTITY_PATH] == {\n'
             '        "before": RUNTIME_IDENTITY_BEFORE, "after": RUNTIME_IDENTITY_AFTER}\n'),
            ('        assert additions[mode][:-2] == review["ordinary_additions"][mode]\n',
             '        previous_additions = [dict(row) for row in review["ordinary_additions"][mode]]\n'
             '        if mode == "installed":\n'
             '            assert previous_additions[20] == {"module": RUNTIME_IDENTITY_MODULE, "blob": RUNTIME_IDENTITY_BEFORE}\n'
             '            previous_additions[20]["blob"] = RUNTIME_IDENTITY_AFTER\n'
             '        assert additions[mode][:-2] == previous_additions\n'),
            ('    assert inventory["requested_modules"] == prior["requested_modules"] + list(NEW_MODULES)\n',
             '    assert inventory["requested_modules"] == sorted(prior["requested_modules"] + list(NEW_MODULES))\n'),
            ('    assert {path: inventory["module_blobs"][path] for path in prior["module_blobs"]} == prior["module_blobs"]\n',
             '    assert gen.difference(prior["module_blobs"], {\n'
             '        path: inventory["module_blobs"][path] for path in prior["module_blobs"]}) == {\n'
             '        RUNTIME_IDENTITY_MODULE: {"before": RUNTIME_IDENTITY_BEFORE, "after": RUNTIME_IDENTITY_AFTER}}\n'),
            ('    assert {path: inventory["module_counts"][path] for path in prior["module_counts"]} == prior["module_counts"]\n',
             '    assert {path: inventory["module_counts"][path] for path in prior["module_counts"]} == prior["module_counts"]\n'
             '    assert prior["module_counts"][RUNTIME_IDENTITY_MODULE] == inventory["module_counts"][RUNTIME_IDENTITY_MODULE] == 18\n'),
        ]
        changed = old
        for before, after in replacements:
            require(changed.count(before) == 1, "The finite assembler replacement preimage differs")
            changed = changed.replace(before, after)
        require(sha(changed.encode()) == self.pins["assembler_after"], "Derived assembler is not exact d206")
        reverse = changed
        for before, after in reversed(replacements):
            require(reverse.count(after) == 1, "Assembler inverse is ambiguous")
            reverse = reverse.replace(after, before)
        require(reverse == old, "Assembler full byte inverse differs")
        compile(generated, str(self.generator), "exec", dont_inherit=True)
        compile(changed, str(self.assembler), "exec", dont_inherit=True)
        write(self.generator, generated)
        write(self.assembler, changed.encode("utf-8"))
        save(self.evidence / "derivation.json",
             {"generator_before": sha(original_gen), "generator_after": sha(generated),
              "assembler_before": sha(original_asm), "assembler_after": sha(changed.encode()),
              "generator_pin_replacements": 2, "assembler_replacements": len(replacements),
              "full_byte_inverses": "PASS", "syntax": "PASS", "product_execution": "NOT_RUN"})
        write(self.evidence / "programs/prepare_res08_probe_successor.py", generated)
        write(self.evidence / "programs/assemble_res08_probe_packet.py", changed.encode())

    def build_primary(self, entries):
        root = self.restored / "preparation/continuation/actual-primary-7ea3"
        primary = read(root / "actual-primary.json")
        postimages = read(root / "actual-qualified-postimages.json")
        require(primary["source"] == INACTIVE_JOIN and len(primary["steps"]) == 6
                and len(primary["source_delta"]) == 14, "The archived inactive predecessor differs")
        primary["steps"] = primary["steps"][:5]
        require(primary["steps"][-1]["commit"] == "2ed7512e05a33c785825fc754a6f7e9234000ab4",
                "The retained five receiver rows differ")
        del primary["metadata"][INACTIVE_JOIN]
        expected_new = {
            C6: ("b64c6925f5956ea38ed20ac24a1da4029d32c2e8",
                 ["2ed7512e05a33c785825fc754a6f7e9234000ab4"]),
            RFIX: ("d71102a4243679baa6ba72f66f577432938709e3", [PRIOR_SOURCE]),
            C7: (self.pins["source_tree"], [C6, RFIX]),
            self.pins["source"]: (self.pins["source_tree"], [C7, self.pins["previous_owner"]]),
        }
        for commit, (tree, parents) in expected_new.items():
            value = self.metadata(commit)
            require(value["tree"] == tree and value["parents"] == parents, "Actual receiver metadata differs")
            primary["metadata"][commit] = value
        for commit, expected in primary["metadata"].items():
            require(self.metadata(commit) == expected, "A retained immutable metadata row differs")
        bundle_delta = {"path": BUNDLE_PATH, "old": BUNDLE_BEFORE, "new": BUNDLE_AFTER, "mode": "100644"}
        fixture_delta = {"path": FIXTURE_PATH, "old": OLD_FIXTURE, "new": NEW_FIXTURE, "mode": "100644"}
        primary["steps"].extend([
            {"commit": C6, "kind": "receiver", "delta": [bundle_delta]},
            {"commit": C7, "kind": "receiver", "delta": [fixture_delta]},
            {"commit": self.pins["source"], "kind": "owner_join", "delta": []},
        ])
        primary["source_delta"].extend([bundle_delta, fixture_delta])
        primary["source"] = self.pins["source"]
        primary["root_tree"] = self.pins["source_tree"]
        primary["product_tree"] = self.pins["product_tree"]
        require(INACTIVE_JOIN not in primary["metadata"] and len(primary["steps"]) == 8,
                "Never activate the old fourteen-path preparation")
        old_rows = {row["path"]: row for row in postimages["files"]}
        require(len(old_rows) == 14, "The original qualified raw postimages differ")
        for delta in primary["source_delta"]:
            path = delta["path"]
            require(entries[path] == delta["new"], "Current full-map postimage differs")
            source_file = self.repo / path
            require(source_file.is_file() and not source_file.is_symlink(), "Invalid source postimage")
            raw = source_file.read_bytes()
            require(blob(raw) == delta["new"], "Current raw postimage changed")
            if path in old_rows:
                require(old_rows[path]["content"].encode("utf-8") == raw
                        and old_rows[path]["expected_blob"] == delta["new"],
                        "One of fourteen already-qualified postimages was replaced")
            else:
                postimages["files"].append({"path": path, "mode": "100644", "type": "blob",
                                            "expected_blob": delta["new"], "content": raw.decode("utf-8")})
        require(len(postimages["files"]) == 16, "Exactly sixteen qualified paths required")
        primary_path = self.evidence / "primary/actual-primary.json"
        postimages_path = self.evidence / "primary/actual-qualified-postimages.json"
        save(primary_path, primary)
        save(postimages_path, postimages)
        return primary_path, postimages_path

    def prepare(self):
        require(not (self.work / "prepare-started.json").exists(), "Preparation was already attempted")
        save(self.work / "prepare-started.json", self.summary)
        self.guards()
        entries = self.source_map()
        for item in self.pins["archives"]:
            self.restore_archive(item)
        self.derive_programs()
        base = self.restored / "base8ad6"
        for name in ("fixture-batch-8ad6-packet", "fixture-batch-8ad6-controls"):
            shutil.copytree(base / name, self.work / "composition" / name)
        self.tools.mkdir()
        for name, expected in TOOL_PINS.items():
            raw = (self.restored / "collection" / name).read_bytes()
            require(sha(raw) == expected, "Reviewed original tool changed: " + name)
            write(self.tools / name, raw)
        proof = self.get_blob(self.pins["proof_original"]["blob"])
        require(len(proof) == self.pins["proof_original"]["bytes"]
                and sha(proof) == self.pins["proof_original"]["sha256"], "Original e91 proof differs")
        write(self.tools / "prove_actual_owner_controls_original.py", proof)
        for template in self.pins["templates"]:
            raw = self.get_blob(template["blob"])
            require(len(raw) == template["bytes"] and sha(raw) == template["sha256"],
                    "The unchanged consumer template differs")
            write(self.template_root / template["path"], raw)
        primary, postimages = self.build_primary(entries)
        self.run("packet-prepare", [self.python, "-I", "-B", self.assembler,
                 "--generator", self.generator, "--generator-sha256", self.pins["generator_after"],
                 "--primary", primary, "--postimages", postimages, "--output", self.packet], clean=True)
        require(sha((self.packet / "source-inputs-unbound.json").read_bytes()) == self.pins["unbound_inputs"]
                and sha((self.packet / "reviewed-source-manifest-unbound.json").read_bytes()) == self.pins["unbound_review"],
                "Reconstructed exact f8bb preparation differs from the accepted offline packet")
        inputs = read(self.packet / "source-inputs-unbound.json")
        review = read(self.packet / "reviewed-source-manifest-unbound.json")
        require(inputs["source_entries"] == entries and len(inputs["source_chain"]) == 53
                and review["checkout_depth"] == 74 and "focused_collection" not in inputs
                and "focused_collection" not in review, "Unbound map or removed old collection differs")
        prior = read(self.restored / "collection/requested-product-modules.json")
        require(len(prior) == 369 and prior == sorted(set(prior))
                and not set(prior) & set(NEW_MODULES), "Original requested selection changed")
        requested = sorted(prior + list(NEW_MODULES))
        require(len(requested) == 371, "Exactly two metadata modules may be appended")
        save(self.work / "requested-product-modules.json", requested)
        write(self.evidence / "requested-product-modules.json",
              (self.work / "requested-product-modules.json").read_bytes())
        pyproject = self.repo / "carr-library/pyproject.toml"
        require(blob(pyproject.read_bytes()) == "af9a5c2571cb9577740fdaacc2d67e560893ecf0",
                "The selected dependency declaration differs")
        for name, expected in (
                ("packaging/supplied-asr-build-requirements.txt", "ca4555842f98f51c6dd9f056ecee6440e1fc1027"),
                ("packaging/trusted-client.lock", "6c4b48ac09572dc259d62d0d801057ab47c04583")):
            require(blob((self.repo / "carr-library" / name).read_bytes()) == expected,
                    "The selected collection dependency lock differs")
        project = tomllib.loads(pyproject.read_text(encoding="utf-8"))["project"]
        numpy_pin = next(x for x in project["optional-dependencies"]["language-identification"]
                         if x.startswith("numpy=="))
        require(numpy_pin == "numpy==2.3.5", "The declared NumPy pin differs")
        requirements = list(dict.fromkeys(project["dependencies"] + project["optional-dependencies"]["test"] + [
            numpy_pin, "setuptools==84.2.1", "wheel==0.48.0", "openpyxl==3.1.5", "et-xmlfile==2.0.0"]))
        raw_requirements = ("\n".join(requirements) + "\n").encode()
        write(self.work / "collection-requirements.txt", raw_requirements)
        write(self.evidence / "collection-requirements.txt", raw_requirements)
        # Exact hardcoded original collector location; no source/tool edit.
        temporary = Path("/tmp/nvda-final-freezer-14ff/collection-tmp")
        temporary.mkdir(parents=True, exist_ok=True)
        require(temporary.is_dir() and not temporary.is_symlink()
                and temporary.stat().st_uid == os.getuid(), "The owned collector temporary path differs")
        self.guards()
        self.summary.update(status="PREPARED_NO_COLLECTION_OR_PROOF_EXECUTED",
                            requested_modules=371, source_pins=2669, checkout_depth=74,
                            generator_sha256=self.pins["generator_after"],
                            assembler_sha256=self.pins["assembler_after"])
        save(self.work / "prepare-receipt.json", self.summary)
        save(self.evidence / "prepare-receipt.json", self.summary)

    def verify_environment(self):
        require(sys.version_info[:3] == (3, 11, 18), "Use exact CPython 3.11.18")
        require(self.python == Path(sys.executable).resolve(), "The collection interpreter differs")
        project = tomllib.loads((self.repo / "carr-library/pyproject.toml").read_text())["project"]
        metadata = importlib.metadata
        require(metadata.version("pytest") == "9.0.2", "The actual pytest pin differs")
        require(not list(metadata.distributions(name=project["name"]))
                and not list(metadata.distributions(name="wxPython")), "Project/wx must not be installed")
        self.run("pip-check", [self.python, "-m", "pip", "check"], clean=True)
        self.run("pip-list", [self.python, "-m", "pip", "list", "--format=json"], clean=True)
        self.run("pip-freeze", [self.python, "-m", "pip", "freeze", "--all"], clean=True)
        save(self.evidence / "collection-environment.json",
             {"python": sys.version, "pytest": metadata.version("pytest"),
              "numpy": metadata.version("numpy"), "rapidfuzz": metadata.version("rapidfuzz"),
              "project_installed": False, "wx_installed": False, "test_execution": "NOT_RUN"})

    def publish_candidate(self):
        # The Actions token never writes a real workflow path. It publishes only
        # exact raw controls in docs. Root's existing authorized connector creates
        # O; this same job admits it by independent actual Git API readback.
        self.guards()
        entries = self.source_map()
        generated = read(self.controls / "preparation-receipt.json")
        require(generated["source"]["commit"] == self.pins["source"]
                and generated["checkout_depth"] == 74 and generated["source_pins"] == 2669
                and generated["production_files"] == 566 and generated["owner_steps"] == 23
                and generated["focused_cases"] == 3566
                and generated["ordinary_allocation"]["source"]["current_count"] == 302
                and generated["ordinary_allocation"]["installed"]["current_count"] == 333,
                "Generated actual control configuration differs")
        require(set(generated["controls"]) == set(CONTROL_PATHS), "Exactly three controls required")
        expected = dict(entries)
        control_raw = {}
        for path in CONTROL_PATHS:
            raw = (self.controls / path).read_bytes()
            row = generated["controls"][path]
            require(blob(raw) == row["blob"] and sha(raw) == row["sha256"]
                    and len(raw) == row["bytes"], "Prepared control raw bytes changed")
            expected[path] = row["blob"]
            control_raw[path] = raw
        spec = importlib.util.spec_from_file_location("verified_recovery_tree_encoder", self.generator)
        generator = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(generator)
        expected_tree = generator.reconstruct_trees(expected)[""]
        handoff = {
            "schema": "resonance.f8bb-connector-producer-handoff/1",
            "status": "AWAITING_ROOT_CONNECTOR_INACTIVE_PRODUCER",
            "source": self.pins["source"], "source_tree": self.pins["source_tree"],
            "product_tree": self.pins["product_tree"], "expected_producer_tree": expected_tree,
            "required_sole_parent": self.pins["source"], "producer_commit": None,
            "candidate_ref": self.candidate_ref, "handoff_ref": self.handoff_ref,
            "preparatory_run_id": self.run_id, "controls": generated["controls"],
            "source_files": 6132, "unchanged_source_leaves": 6129,
            "source_map_sha256": generator.canonical_digest([[p, entries[p]] for p in sorted(entries)]),
            "actual_collection": self.summary["actual_collection"],
            "actual_collection_join": read(self.packet / "collection-join.json"),
            "owner_activation": "NOT_PERFORMED",
            "actions_token_scope": "DOCS_ONLY_NO_WORKFLOW_FILE_OR_OWNER_REF_WRITES",
        }
        save(self.evidence / "producer-handoff.json", handoff)
        self.archive()
        prefix = "docs/release/evidence/2026-12-06-f8bb-cloud-recovery/run-" + self.run_id + "-handoff/"
        raw_files = {
            "producer-handoff.json": json_bytes(handoff),
            "preparation-receipt.json": (self.controls / "preparation-receipt.json").read_bytes(),
            "retained-originals.tar.gz": (self.publication / "retained-originals.tar.gz").read_bytes(),
            "retained-originals-manifest.json": (self.publication / "retained-originals-manifest.json").read_bytes(),
        }
        raw_files.update({"controls/" + path: raw for path, raw in control_raw.items()})
        changes, docs_entries = [], dict(entries)
        for name, raw in raw_files.items():
            value = self.api("POST", "git/blobs",
                             {"content": base64.b64encode(raw).decode("ascii"), "encoding": "base64"})
            require(value["sha"] == blob(raw), "Docs handoff raw Git identity differs")
            require(self.get_blob(value["sha"]) == raw, "Docs handoff primary raw readback differs")
            path = prefix + name
            docs_entries[path] = value["sha"]
            changes.append({"path": path, "mode": "100644", "type": "blob", "sha": value["sha"]})
        docs_tree = self.api("POST", "git/trees",
                            {"base_tree": self.pins["source_tree"], "tree": changes})["sha"]
        actual_docs = self.api("GET", "git/trees/" + docs_tree + "?recursive=1")
        require(not actual_docs.get("truncated")
                and {row["path"]: row["sha"] for row in actual_docs["tree"] if row["type"] == "blob"} == docs_entries,
                "Docs handoff changed source bytes")
        docs_commit = self.api("POST", "git/commits", {
            "message": "Hand off exact generated f8bb controls; connector publication required",
            "tree": docs_tree, "parents": [self.pins["source"]],
        })["sha"]
        docs_metadata = self.api("GET", "git/commits/" + docs_commit)
        require(docs_metadata["tree"]["sha"] == docs_tree
                and [row["sha"] for row in docs_metadata["parents"]] == [self.pins["source"]],
                "Docs handoff commit identity differs")
        self.guards()
        ref = self.api("POST", "git/refs",
                       {"ref": "refs/heads/" + self.handoff_ref, "sha": docs_commit})
        require(ref["object"]["sha"] == docs_commit, "Docs handoff ref differs")
        handoff_receipt = {"commit": docs_commit, "tree": docs_tree, "ref": self.handoff_ref,
                           "prefix": prefix, "candidate_ref": self.candidate_ref,
                           "expected_producer_tree": expected_tree,
                           "controls": {path: blob(raw) for path, raw in control_raw.items()},
                           "published_at_utc": now()}
        save(self.evidence / "producer-handoff-publication.json", handoff_receipt)
        print(json.dumps({"ROOT_CONNECTOR_HANDOFF_READY": handoff_receipt}), flush=True)
        deadline = time.monotonic() + 900
        producer = None
        while time.monotonic() < deadline:
            try:
                actual_ref = self.api("GET", "git/ref/heads/" + urllib.parse.quote(self.candidate_ref, safe="/"))
            except urllib.error.HTTPError as exc:
                if exc.code != 404:
                    raise
                time.sleep(min(10, max(0, deadline - time.monotonic())))
                continue
            require(actual_ref["object"]["type"] == "commit", "The inactive candidate ref is not a commit")
            producer = actual_ref["object"]["sha"]
            break
        require(producer is not None, "Root connector handoff timed out; originals retained, no proof executed")
        self.guards()
        metadata = self.api("GET", "git/commits/" + producer)
        require(metadata["tree"]["sha"] == expected_tree
                and [row["sha"] for row in metadata["parents"]] == [self.pins["source"]],
                "The actual inactive producer does not match the generated sole-child tree")
        actual_tree = self.api("GET", "git/trees/" + expected_tree + "?recursive=1")
        require(not actual_tree.get("truncated"), "Actual producer tree was truncated")
        leaves = {row["path"]: row["sha"] for row in actual_tree["tree"] if row["type"] == "blob"}
        require(leaves == expected and len(leaves) == 6132
                and all(row["mode"] == "100644" for row in actual_tree["tree"] if row["type"] == "blob"),
                "Inactive producer changed an unowned source path")
        require({path for path in entries if entries[path] != leaves[path]} == set(CONTROL_PATHS),
                "Inactive producer must change exactly three controls")
        product = next(row["sha"] for row in actual_tree["tree"] if row["path"] == "carr-library")
        require(product == self.pins["product_tree"], "Producer changed the product tree")
        for path, raw in control_raw.items():
            require(self.get_blob(expected[path]) == raw, "Actual producer control bytes differ")
        self.guards()
        receipt = {"status": "CONNECTOR_PUBLISHED_INACTIVE_THREE_CONTROL_PRODUCER_VERIFIED",
                   "source": self.pins["source"], "source_tree": self.pins["source_tree"],
                   "producer": producer, "producer_tree": expected_tree,
                   "sole_parent": self.pins["source"], "ref": self.candidate_ref,
                   "controls": generated["controls"], "unchanged_source_leaves": 6129,
                   "canonical_owner": self.pins["previous_owner"], "owner_activation": "NOT_PERFORMED",
                   "publication_transport": "EXISTING_ROOT_GITHUB_CONNECTOR",
                   "actions_token_owner_writes": 0}
        save(self.evidence / "producer-publication.json", receipt)
        self.summary.update(producer=producer, producer_tree=expected_tree, candidate_published=True,
                            producer_publication_transport="EXISTING_ROOT_GITHUB_CONNECTOR")
        print(json.dumps({"inactive_producer": producer, "tree": expected_tree,
                          "canonical_owner_unchanged": self.pins["previous_owner"]}), flush=True)
        return producer, expected_tree

    def bind_proof(self, producer, tree):
        original = (self.tools / "prove_actual_owner_controls_original.py").read_text(encoding="utf-8")
        require(sha(original.encode()) == self.pins["proof_original"]["sha256"], "e91 original changed")
        replacements = [
            (PRIOR_SOURCE, self.pins["source"], 1),
            (self.pins["previous_owner"], producer, 1),
            ("16878b238288ae4d56814d6e2ececfc7b5388ed9", tree, 1),
            ("depth66", "depth74", 3),
            ("--depth=66", "--depth=74", 2),
            ('"real_depth": 66', '"real_depth": 74', 1),
            ('len(receipt["source_pins"]) == 2667', 'len(receipt["source_pins"]) == 2669', 1),
        ]
        bound = original
        for before, after, count in replacements:
            require(bound.count(before) == count, "Exact proof identity/depth binding preimage differs")
            bound = bound.replace(before, after)
        reverse = bound
        for before, after, count in reversed(replacements):
            require(reverse.count(after) == count, "Proof full inverse is ambiguous")
            reverse = reverse.replace(after, before)
        require(reverse == original, "The original proof checks or budgets changed")
        compile(bound, "bound-proof", "exec", dont_inherit=True)
        path = self.tools / "prove_actual_owner_controls_f8bb.py"
        write(path, bound.encode())
        write(self.evidence / "programs/prove_actual_owner_controls_original.py", original.encode())
        write(self.evidence / "programs/prove_actual_owner_controls_f8bb.py", bound.encode())
        save(self.evidence / "proof-derivation.json",
             {"before_sha256": sha(original.encode()), "after_sha256": sha(bound.encode()),
              "source": self.pins["source"], "producer": producer, "producer_tree": tree,
              "real_depth": 74, "source_pins": 2669, "production_files": 566,
              "full_byte_inverse": "PASS", "other_checks_budgets_and_negatives": "UNCHANGED"})
        return path

    def collect_originals(self):
        # The working proof Git checkout is deliberately never copied or archived.
        proof = self.work / "actual-proof"
        if proof.exists():
            for path in sorted(proof.iterdir()):
                if path.is_file() and not path.is_symlink():
                    write(self.evidence / "proof-originals" / path.name, path.read_bytes(), replace=True)
        freezer = self.work / "freezer-output"
        if freezer.exists():
            for path in sorted(freezer.rglob("*")):
                if path.is_file() and not path.is_symlink():
                    relative = path.relative_to(freezer)
                    safe_name(relative.as_posix())
                    write(self.evidence / "freezer-originals" / relative, path.read_bytes(), replace=True)

    def execute(self):
        prepared = read(self.work / "prepare-receipt.json")
        require(prepared["status"] == "PREPARED_NO_COLLECTION_OR_PROOF_EXECUTED"
                and prepared["source"] == self.pins["source"]
                and prepared["preparatory_run_id"] == self.run_id, "Prepared recovery identity differs")
        require(not (self.work / "execute-started.json").exists(), "Execution was already attempted")
        save(self.work / "execute-started.json", self.summary)
        self.guards()
        self.source_map()
        require(sha(self.generator.read_bytes()) == self.pins["generator_after"]
                and sha(self.assembler.read_bytes()) == self.pins["assembler_after"],
                "Prepared reviewed programs changed")
        self.verify_environment()
        collector = self.tools / "collect_current_inventory.py"
        require(sha(collector.read_bytes()) == TOOL_PINS[collector.name], "Collector must remain exact e596")
        product = self.evidence / "product-collection"
        external = self.evidence / "external-collection"
        for mode, output in (("product", product), ("external", external)):
            self.run(mode + "-collection", [
                self.python, "-I", "-B", collector, "--repo", self.repo,
                "--source", self.pins["source"], "--mode", mode, "--output", output,
                "--python", self.python, "--modules", self.work / "requested-product-modules.json",
            ], timeout=480, clean=True)
        self.summary["actual_collection"] = {
            "product_modules": len(read(product / "source-inventory.json")["requested_modules"]),
            "product_cases": len(read(product / "source-inventory.json")["nodes"]),
            "external_cases": len(read(external / "source-inventory.json")["nodes"]),
            "phase": "COLLECT_ONLY_NOT_RUNTIME_EXECUTION",
        }
        self.run("collection-join", [
            self.python, "-I", "-B", self.assembler, "--generator", self.generator,
            "--generator-sha256", self.pins["generator_after"], "--output", self.packet,
            "--join-collection", product, "--external-collection", external,
            "--prior-inventory", self.restored / "collection/product-collection/source-inventory.json",
        ], clean=True)
        self.run("generate-controls", [
            self.python, "-I", "-B", self.generator,
            "--inputs", self.packet / "source-inputs.json",
            "--review", self.packet / "reviewed-source-manifest.json",
            "--expected-source", self.pins["source"], "--output", self.controls,
        ], clean=True)
        producer, tree = self.publish_candidate()
        proof_driver = self.bind_proof(producer, tree)
        proof = self.work / "actual-proof"
        require(not proof.exists(), "Use a fresh genuine proof directory")
        self.run("actual-owner-proof", [
            self.python, "-I", "-B", proof_driver, "--repo", self.repo,
            "--prepared", self.controls, "--producer", producer,
            "--output", proof, "--python", self.python,
        ], timeout=1800, clean=True)
        self.collect_originals()
        report = read(proof / "proof-receipt.json")
        require(report["status"] == "PASS" and report["source"] == self.pins["source"]
                and report["producer"] == producer and report["producer_tree"] == tree
                and report["real_depth"] == 74 and report["real_shallow"] is True,
                "Actual proof identity/result differs")
        require([(row["label"], row["expected"]) for row in report["results"]] == [
            ("positive-depth74", "PASS"), ("negative-fixture-byte", "REFUSE"),
            ("negative-workflow-budget", "REFUSE"), ("negative-runner-postimage", "REFUSE"),
            ("negative-real-depth2", "REFUSE"), ("restored-positive-depth74", "PASS")],
            "Actual positive/four-negative/restored proof selection differs")
        restored_binding = proof / "restored-positive-depth74-focused-source-binding.json"
        binding_raw = restored_binding.read_bytes()
        binding = json.loads(binding_raw)
        require(binding["status"] == "SOURCE_BOUND" and binding["producer_commit"] == producer
                and binding["composed_parent"] == self.pins["source"]
                and len(binding["source_pins"]) == 2669 and len(binding["production_files"]) == 566,
                "Only the genuine restored current SOURCE_BOUND may be frozen")
        canonical_binding = self.work / "freezer-input/successor-binding-original.json"
        write(canonical_binding, binding_raw)
        require(canonical_binding.read_bytes() == restored_binding.read_bytes(),
                "The consumer binding copy must retain every original proof byte")
        write(self.evidence / "freezer-input/successor-binding-original.json", binding_raw)
        self.summary["actual_control_proof"] = "PASS"
        print(json.dumps({"control_proof": "PASS", "producer": producer,
                          "restored_binding_sha256": sha(binding_raw)}), flush=True)
        freezer = self.tools / "prepare_consumer_binding.py"
        qualifier = self.tools / "qualify_successor_freezer.py"
        for path in (freezer, qualifier):
            require(sha(path.read_bytes()) == TOOL_PINS[path.name], "Freezer/qualifier must remain unchanged")
        output = self.work / "freezer-output"
        require(not output.exists(), "Use a fresh genuine freezer directory")
        self.run("actual-freezer-qualification", [
            self.python, "-I", "-B", qualifier, "--freezer", freezer,
            "--template-root", self.template_root, "--owner-checkout", proof / "depth74",
            "--source-inventory", product / "source-inventory.json",
            "--external-inventory", external / "source-inventory.json",
            "--successor-binding", canonical_binding, "--successor-binding-sha256", sha(binding_raw),
            "--owner", producer, "--reviewed-source", self.pins["source"], "--output", output,
        ], timeout=1800, clean=True)
        self.collect_originals()
        frozen_report = read(output / "qualification.json")
        require(frozen_report["status"] == "GENUINE_FREEZE_AND_SIX_NEGATIVE_GUARDS_PASS"
                and frozen_report["negative_cases"] == 6 and frozen_report["original_inputs_unchanged"] is True,
                "The genuine freezer qualification did not pass")
        frozen = read(output / "positive-source-expectations.json")
        require(all(frozen.get(key) is None for key in ("run_id", "run_attempt", "workflow_id", "job_id")),
                "Preparatory Actions identity must never become a producer outcome")
        self.guards()
        self.summary.update(status="COLLECTION_CONTROLS_PROOF_AND_GENUINE_FREEZER_DONE_INACTIVE",
                            actual_freezer_qualification=frozen_report["status"],
                            restored_binding_sha256=sha(binding_raw),
                            frozen_expectations_sha256=sha((output / "positive-source-expectations.json").read_bytes()),
                            completed_at_utc=now())
        print(json.dumps(self.summary, sort_keys=True), flush=True)

    def archive(self, *, seal=False):
        self.collect_originals()
        self.summary["last_recorded_at_utc"] = now()
        save(self.evidence / "recovery-summary.json", self.summary, replace=True)
        members = {}
        content = io.BytesIO()
        with gzip.GzipFile(filename="", mode="wb", fileobj=content, mtime=0) as compressed:
            with tarfile.open(fileobj=compressed, mode="w") as archive:
                for path in sorted(self.evidence.rglob("*")):
                    if path.is_dir():
                        continue
                    require(path.is_file() and not path.is_symlink(), "Evidence must be regular owned files")
                    name = path.relative_to(self.evidence).as_posix()
                    safe_name(name)
                    require("depth74" not in name.split("/") and ".git" not in name.split("/"),
                            "A Git checkout must not enter the publication archive")
                    raw = path.read_bytes()
                    members[name] = {"bytes": len(raw), "sha256": sha(raw), "git_blob": blob(raw)}
                    info = tarfile.TarInfo(name)
                    info.size, info.mode, info.uid, info.gid, info.mtime = len(raw), 0o644, 0, 0, 0
                    info.uname = info.gname = ""
                    archive.addfile(info, io.BytesIO(raw))
        raw_archive = content.getvalue()
        require(len(raw_archive) < 40 * 1024 * 1024, "Publication archive exceeds its bounded Git API budget")
        write(self.publication / "retained-originals.tar.gz", raw_archive, replace=True)
        manifest = {
            "schema": "resonance.f8bb-cloud-originals/1", "source": self.pins["source"],
            "producer": self.summary.get("producer"), "preparatory_run_id": self.run_id,
            "archive": "retained-originals.tar.gz", "archive_bytes": len(raw_archive),
            "archive_sha256": sha(raw_archive), "archive_git_blob": blob(raw_archive),
            "members": members, "original_restore_locators": self.pins["archives"],
            "source_or_git_checkouts_included": False, "tokens_or_ambient_environment_included": False,
            "owner_activation": "NOT_PERFORMED",
        }
        save(self.publication / "retained-originals-manifest.json", manifest, replace=True)
        save(self.publication / "recovery-summary.json", self.summary, replace=True)
        if seal:
            save(self.publication / "sealed.json",
                 {"archive_sha256": sha(raw_archive), "source": self.pins["source"],
                  "phase": self.summary["phase"], "status": self.summary["status"]}, replace=True)
        return manifest

    def publish_originals(self):
        # Called only after final raw outputs are sealed. It never advances an
        # existing ref and cannot dispatch any workflow or mutate canonical refs.
        files = ("retained-originals.tar.gz", "retained-originals-manifest.json", "recovery-summary.json")
        prefix = "docs/release/evidence/2026-12-06-f8bb-cloud-recovery/run-" + self.run_id + "/"
        changes = []
        expected_blobs = {}
        receipt = {"source": self.pins["source"], "ref": self.docs_ref,
                   "archive_sha256": sha((self.publication / files[0]).read_bytes()),
                   "status": "PUBLICATION_STARTED"}
        try:
            for name in files:
                raw = (self.publication / name).read_bytes()
                value = self.api("POST", "git/blobs",
                                 {"content": base64.b64encode(raw).decode("ascii"), "encoding": "base64"})
                require(value["sha"] == blob(raw), "Originals publication blob differs")
                require(self.get_blob(value["sha"]) == raw, "Originals publication raw readback differs")
                expected_blobs[prefix + name] = value["sha"]
                changes.append({"path": prefix + name, "mode": "100644", "type": "blob", "sha": value["sha"]})
            tree = self.api("POST", "git/trees",
                            {"base_tree": self.pins["source_tree"], "tree": changes})["sha"]
            complete = self.api("GET", "git/trees/" + tree + "?recursive=1")
            require(not complete.get("truncated"), "Evidence tree readback was truncated")
            entries = self.source_map()
            expected = {**entries, **expected_blobs}
            actual = {row["path"]: row["sha"] for row in complete["tree"] if row["type"] == "blob"}
            require(actual == expected and all(row["mode"] == "100644"
                    for row in complete["tree"] if row["type"] == "blob"),
                    "Docs-only evidence publication changed source bytes")
            commit = self.api("POST", "git/commits",
                              {"message": "Retain actual f8bb recovery originals; no owner activation",
                               "tree": tree, "parents": [self.pins["source"]]})["sha"]
            metadata = self.api("GET", "git/commits/" + commit)
            require(metadata["tree"]["sha"] == tree
                    and [row["sha"] for row in metadata["parents"]] == [self.pins["source"]],
                    "Docs-only checkpoint parent/tree differs")
            result = self.api("POST", "git/refs",
                              {"ref": "refs/heads/" + self.docs_ref, "sha": commit})
            require(result["object"]["sha"] == commit, "Evidence ref differs")
            actual_ref = self.api("GET", "git/ref/heads/" + urllib.parse.quote(self.docs_ref, safe="/"))
            require(actual_ref["object"]["sha"] == commit, "Evidence ref readback differs")
            receipt.update(status="ORIGINALS_DURABLY_PUBLISHED", commit=commit, tree=tree,
                           files=expected_blobs, unchanged_source_leaves=len(entries))
            print(json.dumps({"originals_commit": commit, "ref": self.docs_ref,
                              "preparation_status": self.summary["status"]}), flush=True)
        except Exception as exc:
            receipt.update(status="PUBLICATION_FAILED_ORIGINALS_RETAINED_FOR_ACTIONS_UPLOAD",
                           error=type(exc).__name__ + ": " + str(exc))
            raise
        finally:
            save(self.publication / "docs-publication.json", receipt, replace=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("prepare", "execute", "finalize"))
    parser.add_argument("--source-checkout", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--python", type=Path, required=True)
    args = parser.parse_args()
    require(not sys.flags.optimize, "Assertions in the unchanged reviewed programs must remain enabled")
    recovery = Recovery(args)
    if args.phase == "finalize":
        # Token-free, archive-only closeout, including a failed dependency step.
        if (recovery.publication / "sealed.json").exists():
            print(json.dumps({"status": "ALREADY_SEALED", "publication": str(recovery.publication)}))
            return 0
        summary = recovery.publication / "recovery-summary.json"
        if summary.exists():
            recovery.summary = read(summary)
        recovery.summary["finalize_at_utc"] = now()
        recovery.archive(seal=True)
        return 0
    existing = int(os.environ.get("GIT_CONFIG_COUNT", "0"))
    for offset, (key, value) in enumerate(RESOURCE_OPTIONS, existing):
        os.environ["GIT_CONFIG_KEY_" + str(offset)] = key
        os.environ["GIT_CONFIG_VALUE_" + str(offset)] = value
    os.environ["GIT_CONFIG_COUNT"] = str(existing + len(RESOURCE_OPTIONS))
    code = 0
    try:
        # Keep the actual helper and pins; never dump process environment.
        write(recovery.evidence / "programs/recover_owner_preparation.py", Path(__file__).read_bytes(), replace=True)
        write(recovery.evidence / "programs/recovery-pins.json",
              Path(__file__).with_name("recovery-pins.json").read_bytes(), replace=True)
        if args.phase == "prepare":
            recovery.prepare()
        else:
            recovery.execute()
    except Exception as exc:
        code = 1
        recovery.summary.update(status="FAIL_ORIGINALS_RETAINED", error=type(exc).__name__ + ": " + str(exc),
                                failed_at_utc=now())
        write(recovery.evidence / (args.phase + "-failure-original.txt"),
              traceback.format_exc().encode("utf-8"), replace=True)
        print(json.dumps({"status": recovery.summary["status"], "phase": args.phase,
                          "error": recovery.summary["error"]}), file=sys.stderr, flush=True)
    finally:
        try:
            recovery.archive(seal=args.phase == "execute")
        except Exception as exc:
            code = 1
            save(recovery.publication / "archive-failure.json",
                 {"status": "ARCHIVE_FAILED", "error": type(exc).__name__ + ": " + str(exc),
                  "source": recovery.pins["source"]}, replace=True)
    if args.phase == "execute":
        try:
            recovery.publish_originals()
        except Exception as exc:
            code = 1
            print("Originals remain in bounded publication files: " + type(exc).__name__, file=sys.stderr)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
