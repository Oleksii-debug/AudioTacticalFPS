#!/usr/bin/env python3
"""INACTIVE root-frozen packet adapter: read-only source/owner preparation.

This recovery job never changes a canonical source/owner ref, starts a producer,
or grants Windows acceptance. Existing reviewed programs retain all checks.
Each actual collector/proof/freezer stage is invoked at most once.
"""
from __future__ import annotations

import argparse
import ast
import base64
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

API_ROOT = "https://api.github.com/repos/Oleksii-debug/AudioTacticalFPS/"
PUBLIC_REMOTE = "https://github.com/Oleksii-debug/AudioTacticalFPS.git"
REPOSITORY = "Oleksii-debug/AudioTacticalFPS"
ROOT_SCHEMA = "resonance.root-frozen-owner-preparation/1"
CONTROL_PATHS = (
    ".github/scripts/canonical_product_source_binding.ps1",
    ".github/scripts/run_canonical_focused_cohort.py",
    ".github/workflows/resonance-owner-install.yml",
)
PACKET_FILES = (
    "source-inputs-unbound.json", "reviewed-source-manifest-unbound.json",
    "primary-inputs.json", "qualified-postimages.json", "election.json",
    "requested-product-modules.json", "map-preparation.json",
)
PRIOR_SOURCE = "f8bbfd126940ae02a6b8c641ee86dc44bf97b3c6"
BASE_GENERATOR_SHA = "b1168bea2b501406ac11bf3dfaae2e5ad2cde978020335ee915c139cb068b95e"
ORIGINAL_PROOF_SOURCE = "8ad6aaa133e2c3659032ac4ddb28f17471a8119f"
ORIGINAL_PROOF_OWNER = "f8693bcafe4a33a9ed66b7eb474cc316ff89b78e"
TOOL_PINS = {
    "collect_current_inventory.py": "e5966c2fcf0ac8658d7500f93219ad5c81fb099e477d4d07a5eb06c6bfb04e07",
    "prove_actual_owner_controls_original.py": "e91eef07cbd55c584427cd9928ca8e1f88467debc17800cbe64a3a3957706ecc",
    "prepare_consumer_binding.py": "518af1dfab307a0854321896facb9e45569a326e20aa6e8c4f267dde4f8a400b",
    "qualify_successor_freezer.py": "2a7cac47ffebe0bb3c31ff5a60d30c599d019fbf2d34f1ebdff646ce88325f2a",
}
TEMPLATE_PINS = {
    ".github/scripts/admit_owner_nvda_wheel.py": "c91f4d1503c66dc3f80dec128a2a758e6a9be19c24a88b6e4e2199d613779ec1",
    ".github/workflows/resonance-owner-wheel-nvda.yml": "443a133d973c4eec679bc2da18e938c487ce926b01c07307ef3a79c6d57b9fc6",
}
PRIOR_PINS = {
    "packet/source-inputs.json": "634cc83d00b6902ee13fbbcdb464a2d88f6f5e837285477b9eb836dae36db0cc",
    "packet/reviewed-source-manifest.json": "7dac9ab011a7f10747788d44f0bfbd39263359cfd0311ee8d937c244f0cfb8d1",
    "product-collection/source-inventory.json": "2b3d8a5b5dd9676a7d35272fcd1b45b997f397fd108abe12ccc1af14005ef64b",
    "product-collection/pytest-collection.json": "54d81a8428fa1067394ecd76fd299acaaef6777a9305ca8c9b6e1784f7e8b285",
    "product-collection/collection-original.log": "3bc031173a753cc81e888f7bf5b4e4db5826537e922da2b6f1befb11352ee33f",
    "controls/.github/scripts/canonical_product_source_binding.ps1": "297e95851083679753a069a2a1eb5b4659fb424e955aeccb29293583c94862db",
    "controls/.github/scripts/run_canonical_focused_cohort.py": "b43d6bb6778f05b27ef347a9b977c5de571bf862403db8a4efcaee1f02d21de2",
    "controls/.github/workflows/resonance-owner-install.yml": "1a3809acf1512eef4870f0d9288a12b8c9533d299ea91ccd8d46acb7280d8240",
}
RESOURCE_OPTIONS = (
    ("core.deltaBaseCacheLimit", "0"), ("core.packedGitLimit", "32m"),
    ("core.packedGitWindowSize", "16m"), ("pack.threads", "1"),
    ("checkout.workers", "1"), ("core.preloadindex", "false"),
)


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
        # Reject unbound input before creating a work directory or making a request.
        require(re.fullmatch(r"[0-9a-f]{64}", args.root_pins_sha256 or ""),
                "An explicit frozen root-pins SHA-256 is required")
        self.root_pins_raw = args.root_pins.read_bytes()
        require(sha(self.root_pins_raw) == args.root_pins_sha256, "Frozen root pins changed")
        self.root_bindings = json.loads(self.root_pins_raw)
        self.validate_root_bindings()
        root = self.root_bindings
        self.dimensions = root["dimensions"]
        members = root["archive"]["members"]
        self.pins = {
            "source": root["source"]["commit"], "source_tree": root["source"]["tree"],
            "product_tree": root["source"]["product_tree"], "source_ref": root["source_ref"],
            "owner_ref": root["owner_ref"], "previous_owner": root["previous_owner"],
            "generator_after": members["programs/prepare_successor.py"]["sha256"],
            "assembler_after": members["programs/assemble_successor_packet.py"]["sha256"],
            "proof_original": {"sha256": TOOL_PINS["prove_actual_owner_controls_original.py"]},
            "archives": [root["archive"]],
        }
        self.work = args.work.resolve()
        self.repo = args.source_checkout.resolve()
        self.python = args.python.resolve()
        require(not self.work.is_relative_to(self.repo)
                and not self.repo.is_relative_to(self.work), "Work and source must be separate")
        require(self.work != Path("/") and self.work.name == "b0db-owner-preparation",
                "Use the declared task-owned work directory")
        self.run_id = os.environ.get("GITHUB_RUN_ID", "")
        self.run_attempt = os.environ.get("GITHUB_RUN_ATTEMPT", "")
        require(re.fullmatch(r"[1-9][0-9]*", self.run_id or ""),
                "A genuine recovery run ID is required for isolated names")
        require(self.run_attempt == "1", "This preparatory job has no automatic rerun")
        self.evidence = self.work / "evidence"
        self.publication = self.work / "publication"
        self.evidence.mkdir(parents=True, exist_ok=True)
        self.publication.mkdir(parents=True, exist_ok=True)
        self.candidate_ref = ("resonance/b0db-cloud-owner-control-candidate-"
                              + self.pins["source"][:8] + "-" + self.run_id)
        api_directory = self.evidence / "api"
        self.api_sequence = max((int(path.stem) for path in api_directory.glob("[0-9][0-9][0-9].json")), default=0)
        self.summary = {
            "schema": "resonance.root-frozen-cloud-preparation/1",
            "source": self.pins["source"], "source_tree": self.pins["source_tree"],
            "product_tree": self.pins["product_tree"], "started_at_utc": now(),
            "root_pins_sha256": args.root_pins_sha256,
            "preparatory_run_id": self.run_id, "preparatory_run_attempt": 1,
            "producer_run_id": None, "producer_run_attempt": None,
            "producer_workflow_id": None, "producer_job_id": None,
            "owner_activation": "NOT_PERFORMED", "source_ref_mutation": "NOT_PERFORMED",
            "windows_acceptance": "NOT_GRANTED", "phase": args.phase, "status": "RUNNING",
            "candidate_ref": self.candidate_ref, "git_api_mutations": 0,
        }
        self.packet = self.evidence / "packet"
        self.controls = self.evidence / "controls"
        self.restored = self.evidence / "package-originals"
        self.generator = self.restored / "programs/prepare_successor.py"
        self.base_generator = self.restored / "programs/prepare_successor_b116.py"
        self.assembler = self.restored / "programs/assemble_successor_packet.py"
        self.prior_evidence = self.restored / "prior-evidence"
        self.tools = self.restored / "tools"
        self.template_root = self.restored / "templates"

    def validate_root_bindings(self):
        root = self.root_bindings
        require(root.get("schema") == ROOT_SCHEMA and root.get("binding_status") == "ROOT_FROZEN",
                "Root source/package bindings are UNBOUND; no stage is admitted")
        require(root.get("repository") == REPOSITORY, "The frozen repository differs")
        source = root["source"]
        require(set(source) == {"commit", "tree", "parents", "product_tree"}, "Actual source metadata is required")
        for value in (source["commit"], source["tree"], source["product_tree"], root["previous_owner"]):
            require(isinstance(value, str) and re.fullmatch(r"[0-9a-f]{40}", value), "An actual Git identity is missing")
        require(isinstance(source["parents"], list) and 1 <= len(source["parents"]) <= 2
                and all(isinstance(value, str) and re.fullmatch(r"[0-9a-f]{40}", value) for value in source["parents"]),
                "Actual ordered source parents are required")
        require(root["source_ref"] == "resonance/unified-product-final-20261205"
                and root["owner_ref"] == "resonance/owner-canonical-convergence-20261204",
                "Only the elected canonical source/owner guards are admitted")
        dimensions = root["dimensions"]
        names = {"source_chain", "checkout_depth", "source_files", "source_pins", "production_delta",
                 "production_files", "focused_modules", "focused_cases", "ordinary_source_modules",
                 "ordinary_installed_modules", "requested_module_count", "external_cases", "owner_steps"}
        require(set(dimensions) == names and all(type(value) is int and value > 0 for value in dimensions.values()),
                "Every actual frozen map dimension is required")
        require(dimensions["checkout_depth"] == dimensions["source_chain"] + 21
                and dimensions["production_files"] == 566 and dimensions["focused_modules"] == 69
                and dimensions["focused_cases"] == 3566 and dimensions["external_cases"] == 33
                and dimensions["owner_steps"] == 23, "The unchanged proof/focused/external contract differs")
        requested = root["requested_modules"]
        require(isinstance(requested, list) and all(isinstance(value, str) for value in requested)
                and requested == sorted(set(requested)) and len(requested) == dimensions["requested_module_count"],
                "The actual sorted requested-module list is missing")
        for name in requested:
            safe_name(name)
        archive = root["archive"]
        require(archive["format"] == "tar.gz" and type(archive["bytes"]) is int
                and 0 < archive["bytes"] < 40 * 1024 * 1024
                and re.fullmatch(r"[0-9a-f]{40}", archive["blob"] or "")
                and re.fullmatch(r"[0-9a-f]{64}", archive["sha256"] or ""),
                "An immutable original package blob/size/hash is required")
        expected = ({"packet/" + name for name in PACKET_FILES}
                    | {"programs/prepare_successor_b116.py", "programs/prepare_successor.py",
                       "programs/assemble_successor_packet.py"}
                    | {"prior-evidence/" + name for name in PRIOR_PINS}
                    | {"tools/" + name for name in TOOL_PINS}
                    | {"templates/" + name for name in TEMPLATE_PINS})
        require(len(expected) == 24 and set(archive["members"]) == expected,
                "Exactly the agreed 24 frozen package members are required")
        for name, row in archive["members"].items():
            safe_name(name)
            require(set(row) == {"bytes", "sha256", "git_blob"} and type(row["bytes"]) is int
                    and row["bytes"] > 0 and re.fullmatch(r"[0-9a-f]{64}", row["sha256"] or "")
                    and re.fullmatch(r"[0-9a-f]{40}", row["git_blob"] or ""),
                    "A frozen member identity is incomplete: " + name)
        fixed = {"programs/prepare_successor_b116.py": BASE_GENERATOR_SHA}
        fixed.update({"prior-evidence/" + name: value for name, value in PRIOR_PINS.items()})
        fixed.update({"tools/" + name: value for name, value in TOOL_PINS.items()})
        fixed.update({"templates/" + name: value for name, value in TEMPLATE_PINS.items()})
        for name, expected_sha in fixed.items():
            require(archive["members"][name]["sha256"] == expected_sha,
                    "An unchanged original or prior-evidence pin differs: " + name)

    def api(self, endpoint):
        require(not endpoint.startswith("/") and ".." not in endpoint
                and "://" not in endpoint, "Only this repository API is admitted")
        token = os.environ.get("GITHUB_TOKEN")
        require(token, "The standard contents-read GITHUB_TOKEN is required")
        headers = {"Authorization": "Bearer " + token,
                   "Accept": "application/vnd.github+json",
                   "X-GitHub-Api-Version": "2022-11-28",
                   "User-Agent": "resonance-readonly-source-preparation"}
        # There is no request body or mutation-method parameter in this job.
        request = urllib.request.Request(API_ROOT + endpoint, headers=headers, method="GET")
        self.api_sequence += 1
        record = {"method": "GET", "endpoint": endpoint, "started_at_utc": now()}
        try:
            with urllib.request.urlopen(request, timeout=90) as response:
                raw = response.read(64 * 1024 * 1024 + 1)
                require(len(raw) <= 64 * 1024 * 1024, "Unexpected API response size")
                result = json.loads(raw)
                record.update(status=response.status, bytes=len(raw), sha256=sha(raw))
                if endpoint.startswith(("git/commits/", "git/ref/")):
                    record["response"] = result
                return result
        except Exception as exc:
            record["error"] = type(exc).__name__ + ": " + str(exc)
            raise
        finally:
            save(self.evidence / "api" / ("%03d.json" % self.api_sequence), record)

    def get_blob(self, oid):
        value = self.api("git/blobs/" + oid)
        require(value["sha"] == oid and value["encoding"] == "base64", "Git blob response identity differs")
        raw = base64.b64decode(value["content"], validate=False)
        require(len(raw) == value["size"] and blob(raw) == oid, "Git blob raw identity differs")
        return raw

    def guards(self):
        actual = {}
        for name, expected in ((self.pins["source_ref"], self.pins["source"]),
                               (self.pins["owner_ref"], self.pins["previous_owner"])):
            result = self.api("git/ref/heads/" + urllib.parse.quote(name, safe="/"))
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
        require(len(entries) == self.dimensions["source_files"], "The complete elected source map changed")
        return entries

    def restore_package(self):
        item = self.root_bindings["archive"]
        require(not self.restored.exists(), "The frozen package was already restored")
        raw = self.get_blob(item["blob"])
        require(len(raw) == item["bytes"] and sha(raw) == item["sha256"], "The frozen package archive differs")
        data = {}
        total = 0
        with tarfile.open(fileobj=io.BytesIO(raw), mode="r:gz") as archive:
            for member in archive:
                require(member.isfile() and member.name not in data and member.name in item["members"],
                        "An unexpected frozen package member was present")
                safe_name(member.name)
                descriptor = item["members"][member.name]
                total += member.size
                require(member.size == descriptor["bytes"] and total < 64 * 1024 * 1024,
                        "Frozen member size differs")
                content = archive.extractfile(member).read()
                require(len(content) == descriptor["bytes"] and sha(content) == descriptor["sha256"]
                        and blob(content) == descriptor["git_blob"], "Frozen member bytes differ: " + member.name)
                data[member.name] = content
        require(set(data) == set(item["members"]), "The complete frozen package member set differs")
        for name, content in data.items():
            write(self.restored / name, content)
        save(self.evidence / "frozen-package-restoration.json",
             {"status": "EXACT_ROOT_FROZEN_PACKAGE_RESTORED", "source": self.root_bindings["source"],
              "archive": item, "current_collection_restored": False})



    def validate_prepared_packet(self, entries):
        inputs = read(self.packet / "source-inputs-unbound.json")
        review = read(self.packet / "reviewed-source-manifest-unbound.json")
        summary = read(self.packet / "map-preparation.json")
        source = self.root_bindings["source"]
        dimensions = self.dimensions
        require(summary["status"] == "PREPARED_AWAITING_ACTUAL_NEW_SOURCE_COLLECTION"
                and summary["current_collected_cases"] == "UNBOUND" and summary["owner"] == "UNBOUND"
                and summary["proof"] == "NOT_RUN", "The supplied packet is already bound to another execution")
        require(summary["source"] == inputs["source"] == review["source"] == source
                and self.metadata(source["commit"]) == {key: source[key] for key in ("commit", "tree", "parents")},
                "Prepared source identity does not match actual checked-out Git")
        require(set(summary["prepared_files"]) == set(PACKET_FILES) - {"map-preparation.json"},
                "The prepared file admission set differs")
        for name, row in summary["prepared_files"].items():
            raw = (self.packet / name).read_bytes()
            require(set(row) == {"bytes", "sha256"} and len(raw) == row["bytes"] and sha(raw) == row["sha256"],
                    "A copied prepared packet file differs: " + name)
        for name in ("source_chain", "checkout_depth", "source_files", "source_pins", "production_delta",
                     "focused_modules", "focused_cases"):
            require(summary[name] == dimensions[name], "The frozen map dimension differs: " + name)
        require(inputs["source_entries"] == entries and len(inputs["source_chain"]) == dimensions["source_chain"]
                and review["source_chain"] == inputs["source_chain"]
                and review["checkout_depth"] == dimensions["checkout_depth"]
                and "focused_collection" not in inputs and "focused_collection" not in review,
                "Prepared source entries/history or removed old collection differ")
        requested = read(self.packet / "requested-product-modules.json")
        require(requested == summary["requested_modules"] == self.root_bindings["requested_modules"],
                "The frozen requested-module list differs")
        require(summary["generator_sha256"] == self.pins["generator_after"]
                and summary["election_sha256"] == sha((self.packet / "election.json").read_bytes())
                and summary["primary_sha256"] == sha((self.packet / "primary-inputs.json").read_bytes())
                and summary["postimages_sha256"] == sha((self.packet / "qualified-postimages.json").read_bytes()),
                "The actual root election/program/input hashes differ")
        require(summary["ordinary_allocation"] == review["ordinary_allocation"]
                and summary["ordinary_allocation"]["source"]["current_count"] == dimensions["ordinary_source_modules"]
                and summary["ordinary_allocation"]["installed"]["current_count"] == dimensions["ordinary_installed_modules"],
                "The elected source/installed allocation differs")
        prior = read(self.prior_evidence / "packet/source-inputs.json")
        prior_review = read(self.prior_evidence / "packet/reviewed-source-manifest.json")
        prior_inventory = read(self.prior_evidence / "product-collection/source-inventory.json")
        require(prior["source"]["commit"] == prior_review["source"]["commit"] == prior_inventory["source"] == PRIOR_SOURCE
                and len(prior["source_chain"]) == 53 and inputs["source_chain"][:53] == prior["source_chain"]
                and summary["prior_source"] == PRIOR_SOURCE and summary["retained_chain_rows"] == 53
                and summary["prior_input_sha256"] == PRIOR_PINS["packet/source-inputs.json"]
                and len(prior_inventory["requested_modules"]) == 371 and len(prior_inventory["nodes"]) == 14778,
                "The actual f8bb originals or accepted historical prefix changed")
        spec = importlib.util.spec_from_file_location("verified_root_frozen_tree_encoder", self.generator)
        generator = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(generator)
        trees = generator.reconstruct_trees(entries)
        require(trees[""] == source["tree"] and trees["carr-library"] == source["product_tree"]
                and len(generator.source_pins(entries)) == dimensions["source_pins"]
                and generator.canonical_digest([[path, entries[path]] for path in sorted(entries)]) == summary["source_map_sha256"],
                "Full source Git tree or source-pin map differs")
        require(inputs["controls"] == prior["controls"] and inputs["driver_postimage"] == prior["driver_postimage"]
                and review["focused_module_delta"] == prior_review["focused_module_delta"]
                and review["focused_case_extension"] == prior_review["focused_case_extension"],
                "Historical controls/driver/focused policy changed")
        require(not any((self.packet / name).exists() for name in (
            "source-inputs.json", "reviewed-source-manifest.json", "collection-join.json",
            "collection-originals-manifest.json")), "Old current-collection evidence must not enter this packet")
        save(self.evidence / "frozen-packet-admission.json",
             {"status": "ACTUAL_SOURCE_AND_FROZEN_UNBOUND_PACKET_MATCH", "source": source,
              "dimensions": dimensions, "map_sha256": sha((self.packet / "map-preparation.json").read_bytes()),
              "source_map_sha256": summary["source_map_sha256"], "old_collection_relabelled": False,
              "prepare_or_history_replayed": False})

    def prepare(self):
        require(not (self.work / "prepare-started.json").exists(), "Preparation was already attempted")
        save(self.work / "prepare-started.json", self.summary)
        self.guards()
        entries = self.source_map()
        self.restore_package()
        for name in PACKET_FILES:
            write(self.packet / name, (self.restored / "packet" / name).read_bytes())
        for path in (self.base_generator, self.generator, self.assembler):
            compile(path.read_bytes(), str(path), "exec", dont_inherit=True)
        self.validate_prepared_packet(entries)
        requested_raw = (self.packet / "requested-product-modules.json").read_bytes()
        write(self.work / "requested-product-modules.json", requested_raw)
        write(self.evidence / "requested-product-modules.json", requested_raw)
        pyproject = self.repo / "carr-library/pyproject.toml"
        require(blob(pyproject.read_bytes()) == entries["carr-library/pyproject.toml"],
                "The selected dependency declaration differs")
        for name, expected in (
                ("packaging/supplied-asr-build-requirements.txt", entries["carr-library/packaging/supplied-asr-build-requirements.txt"]),
                ("packaging/trusted-client.lock", entries["carr-library/packaging/trusted-client.lock"])):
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
                            requested_modules=self.dimensions["requested_module_count"],
                            source_pins=self.dimensions["source_pins"], checkout_depth=self.dimensions["checkout_depth"],
                            generator_sha256=self.pins["generator_after"], assembler_sha256=self.pins["assembler_after"],
                            prepared_packet_restored=True, prepare_or_history_replayed=False)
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

    def prepared_control_handoff(self):
        # Describe actual generated bytes for the intermediate artifact.
        # Root publishes O through its existing connector; this job only reads it.
        self.guards()
        entries = self.source_map()
        generated = read(self.controls / "preparation-receipt.json")
        require(generated["source"]["commit"] == self.pins["source"]
                and generated["checkout_depth"] == self.dimensions["checkout_depth"] and generated["source_pins"] == self.dimensions["source_pins"]
                and generated["production_files"] == self.dimensions["production_files"] and generated["owner_steps"] == self.dimensions["owner_steps"]
                and generated["focused_cases"] == self.dimensions["focused_cases"]
                and generated["focused_modules"] == self.dimensions["focused_modules"]
                and generated["ordinary_allocation"]["source"]["current_count"] == self.dimensions["ordinary_source_modules"]
                and generated["ordinary_allocation"]["installed"]["current_count"] == self.dimensions["ordinary_installed_modules"],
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
            "schema": "resonance.root-frozen-connector-producer-handoff/1",
            "status": "AWAITING_ROOT_CONNECTOR_INACTIVE_PRODUCER",
            "source": self.pins["source"], "source_tree": self.pins["source_tree"],
            "product_tree": self.pins["product_tree"], "expected_producer_tree": expected_tree,
            "required_sole_parent": self.pins["source"], "producer_commit": None,
            "candidate_ref": self.candidate_ref,
            "prepared_artifact_name": "b0db-prepared-controls-" + self.run_id,
            "preparatory_run_id": self.run_id, "controls": generated["controls"],
            "source_files": self.dimensions["source_files"], "unchanged_source_leaves": self.dimensions["source_files"] - 3,
            "source_map_sha256": generator.canonical_digest([[p, entries[p]] for p in sorted(entries)]),
            "actual_collection": self.summary["actual_collection"],
            "actual_collection_join": read(self.packet / "collection-join.json"),
            "owner_activation": "NOT_PERFORMED",
            "actions_token_scope": "READ_ONLY_NO_GIT_API_MUTATIONS",
        }
        return handoff, entries, expected, control_raw

    def admit_candidate(self):
        handoff, entries, expected, control_raw = self.prepared_control_handoff()
        require(read(self.evidence / "producer-handoff.json") == handoff,
                "The uploaded current-source control handoff changed")
        expected_tree = handoff["expected_producer_tree"]
        print(json.dumps({"WAITING_FOR_ROOT_CONNECTOR": {
            "candidate_ref": self.candidate_ref, "source": self.pins["source"],
            "expected_producer_tree": expected_tree, "timeout_seconds": 900}}), flush=True)
        deadline = time.monotonic() + 900
        producer = None
        while time.monotonic() < deadline:
            try:
                actual_ref = self.api("git/ref/heads/" + urllib.parse.quote(self.candidate_ref, safe="/"))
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
        metadata = self.api("git/commits/" + producer)
        require(metadata["tree"]["sha"] == expected_tree
                and [row["sha"] for row in metadata["parents"]] == [self.pins["source"]],
                "The actual inactive producer does not match the generated sole-child tree")
        actual_tree = self.api("git/trees/" + expected_tree + "?recursive=1")
        require(not actual_tree.get("truncated"), "Actual producer tree was truncated")
        leaves = {row["path"]: row["sha"] for row in actual_tree["tree"] if row["type"] == "blob"}
        require(leaves == expected and len(leaves) == self.dimensions["source_files"]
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
                   "controls": handoff["controls"], "unchanged_source_leaves": self.dimensions["source_files"] - 3,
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
        require(sha(original.encode()) == TOOL_PINS["prove_actual_owner_controls_original.py"], "e91 original changed")
        depth, pins = self.dimensions["checkout_depth"], self.dimensions["source_pins"]
        replacements = [
            (ORIGINAL_PROOF_SOURCE, self.pins["source"], 1),
            (ORIGINAL_PROOF_OWNER, producer, 1),
            ("16878b238288ae4d56814d6e2ececfc7b5388ed9", tree, 1),
            ("depth66", "depth" + str(depth), 3),
            ("--depth=66", "--depth=" + str(depth), 2),
            ('"real_depth": 66', '"real_depth": ' + str(depth), 1),
            ('len(receipt["source_pins"]) == 2667', 'len(receipt["source_pins"]) == ' + str(pins), 1),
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
        path = self.work / "bound-tools/prove_actual_owner_controls_bound.py"
        write(path, bound.encode())
        write(self.evidence / "programs/prove_actual_owner_controls_original.py", original.encode())
        write(self.evidence / "programs/prove_actual_owner_controls_bound.py", bound.encode())
        save(self.evidence / "proof-derivation.json",
             {"before_sha256": sha(original.encode()), "after_sha256": sha(bound.encode()),
              "source": self.pins["source"], "producer": producer, "producer_tree": tree,
              "real_depth": depth, "source_pins": pins, "production_files": 566,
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

    def collect(self):
        prepared = read(self.work / "prepare-receipt.json")
        require(prepared["status"] == "PREPARED_NO_COLLECTION_OR_PROOF_EXECUTED"
                and prepared["source"] == self.pins["source"]
                and prepared["preparatory_run_id"] == self.run_id
                and prepared["root_pins_sha256"] == self.summary["root_pins_sha256"], "Prepared recovery identity differs")
        require(not (self.work / "collect-started.json").exists(), "Collection was already attempted")
        save(self.work / "collect-started.json", self.summary)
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
            self.python, "-I", "-B", self.assembler, "join", "--base-generator", self.base_generator,
            "--generator", self.generator, "--generator-sha256", self.pins["generator_after"],
            "--election", self.packet / "election.json", "--election-sha256",
            read(self.packet / "map-preparation.json")["election_sha256"],
            "--expected-source", self.pins["source"], "--prior-evidence", self.prior_evidence,
            "--collection", product, "--external-collection", external, "--output", self.packet,
        ], clean=True)
        self.run("generate-controls", [
            self.python, "-I", "-B", self.generator,
            "--inputs", self.packet / "source-inputs.json",
            "--review", self.packet / "reviewed-source-manifest.json",
            "--expected-source", self.pins["source"], "--output", self.controls,
        ], clean=True)
        handoff, _, _, _ = self.prepared_control_handoff()
        save(self.evidence / "producer-handoff.json", handoff)
        self.summary.update(status="COLLECTION_JOINED_AND_CONTROLS_READY",
                            prepared_artifact_name=handoff["prepared_artifact_name"],
                            expected_producer_tree=handoff["expected_producer_tree"],
                            completed_at_utc=now())
        save(self.work / "collection-preparation-receipt.json", self.summary)
        save(self.evidence / "collection-preparation-receipt.json", self.summary)
        print(json.dumps({"PREPARED_CONTROLS_ARTIFACT_READY": handoff}), flush=True)

    def prove(self):
        prepared = read(self.work / "collection-preparation-receipt.json")
        require(prepared["status"] == "COLLECTION_JOINED_AND_CONTROLS_READY"
                and prepared["source"] == self.pins["source"]
                and prepared["preparatory_run_id"] == self.run_id
                and prepared["root_pins_sha256"] == self.summary["root_pins_sha256"],
                "The same job's actual collected control preparation is required")
        require(not (self.work / "prove-started.json").exists(), "Proof was already attempted")
        save(self.work / "prove-started.json", self.summary)
        self.summary["actual_collection"] = prepared["actual_collection"]
        product = self.evidence / "product-collection"
        external = self.evidence / "external-collection"
        require(sha(self.generator.read_bytes()) == self.pins["generator_after"]
                and sha(self.assembler.read_bytes()) == self.pins["assembler_after"],
                "Prepared reviewed programs changed")
        producer, tree = self.admit_candidate()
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
                and report["real_depth"] == self.dimensions["checkout_depth"] and report["real_shallow"] is True,
                "Actual proof identity/result differs")
        require([(row["label"], row["expected"]) for row in report["results"]] == [
            ("positive-depth" + str(self.dimensions["checkout_depth"]), "PASS"), ("negative-fixture-byte", "REFUSE"),
            ("negative-workflow-budget", "REFUSE"), ("negative-runner-postimage", "REFUSE"),
            ("negative-real-depth2", "REFUSE"), ("restored-positive-depth" + str(self.dimensions["checkout_depth"]), "PASS")],
            "Actual positive/four-negative/restored proof selection differs")
        restored_binding = proof / ("restored-positive-depth" + str(self.dimensions["checkout_depth"]) + "-focused-source-binding.json")
        binding_raw = restored_binding.read_bytes()
        binding = json.loads(binding_raw)
        require(binding["status"] == "SOURCE_BOUND" and binding["producer_commit"] == producer
                and binding["composed_parent"] == self.pins["source"]
                and len(binding["source_pins"]) == self.dimensions["source_pins"] and len(binding["production_files"]) == 566,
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
            "--template-root", self.template_root, "--owner-checkout", proof / ("depth" + str(self.dimensions["checkout_depth"])),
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
                    require(not any(re.fullmatch(r"depth[0-9]+", part) for part in name.split("/")) and ".git" not in name.split("/"),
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
            "schema": "resonance.root-frozen-cloud-originals/1", "source": self.pins["source"],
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("prepare", "collect", "prove", "finalize"))
    parser.add_argument("--source-checkout", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--python", type=Path, required=True)
    parser.add_argument("--root-pins", type=Path, required=True)
    parser.add_argument("--root-pins-sha256", required=True)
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
        write(recovery.evidence / "programs/root-pins.json", recovery.root_pins_raw, replace=True)
        if args.phase == "prepare":
            recovery.prepare()
        elif args.phase == "collect":
            recovery.collect()
        else:
            recovery.prove()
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
            recovery.archive(seal=args.phase in ("collect", "prove"))
        except Exception as exc:
            code = 1
            save(recovery.publication / "archive-failure.json",
                 {"status": "ARCHIVE_FAILED", "error": type(exc).__name__ + ": " + str(exc),
                  "source": recovery.pins["source"]}, replace=True)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
