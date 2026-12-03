"""Read-only audit of an exact managed MADLAD workflow artifact.

Run from the exact product repository checkout, with its src and scripts on
PYTHONPATH. SOURCE_SHA, ARTIFACT_SHA256 and ARTIFACT_PLATFORM (linux/windows)
must come from independently read workflow/artifact metadata. argv[1] is the ZIP.
No model downloads, inference, provider calls or application installation occur.

176 literal sections and 177 non-provider receipts are distinct counts: the
extra receipt is the inter-document separator. This is not evidence of changed
identifier handling or improved linguistic quality.
"""
from dataclasses import asdict
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import zipfile

if sys.flags.optimize:
    raise RuntimeError("Run the evidence auditor without Python optimization.")


def H(value):
    return sha256(value).hexdigest()


def git(*args):
    return subprocess.check_output(["git", *args])


def require(condition, message):
    if not condition:
        raise AssertionError(message)


source = os.environ["SOURCE_SHA"]
platform = os.environ["ARTIFACT_PLATFORM"]
require(re.fullmatch("[0-9a-f]{40}", source) is not None, "Exact source SHA required.")
require(platform in ("linux", "windows"), "Choose the qualified workflow platform.")
require(git("rev-parse", "HEAD").decode().strip() == source, "Wrong source checkout.")
root = Path(git("rev-parse", "--show-toplevel").decode().strip()).resolve()
raw = Path(sys.argv[1]).read_bytes()
require(H(raw) == os.environ["ARTIFACT_SHA256"].removeprefix("sha256:"), "Wrong artifact ZIP digest.")

# Bind the actual imported first-party files to this exact commit before use.
managed_names = (
    "carr_library.assistant.translation_setup",
    "carr_library.assistant.translation_runtime",
    "carr_library.assistant.translation_assets",
    "carr_library.assistant.madlad_core",
    "carr_library.native_runtime",
    "carr_library.native_file_metadata",
    "carr_library.runtime_settings",
)
fixture_names = (
    "carr_library.providers",
    "carr_library.assistant.translation",
    "carr_library.assistant.translation_state",
    "carr_library.assistant.translation_structure",
    "carr_library.assistant.translation_local",
    "carr_library.assistant.translation_literals",
)
paths = {name: "carr-library/src/" + name.replace(".", "/") + ".py"
         for name in managed_names + fixture_names}
paths.update({name: "carr-library/scripts/" + name + ".py" for name in
              ("res09_managed_runtime_probe", "res09_local_runtime_probe", "res09_quality_cases")})
paths["translation_worker"] = "carr-library/src/carr_library/assistant/translation_worker.py"
hashes = {}
for name, relative in paths.items():
    expected = git("show", source + ":" + relative)
    require((root / relative).read_bytes() == expected, "Dirty source file: " + relative)
    hashes[name] = H(expected)

from carr_library.application import LibraryApp
from carr_library.assistant import translation_setup as setup_source
from carr_library.assistant.translation_assets import MODEL_FILES, MODEL_REPOSITORY, MODEL_REVISION, WHEELS
from carr_library.assistant.translation_runtime import provider_profile
from carr_library.assistant.translation_state import validate_translation_job, job_parts
from carr_library.assistant.translation_structure import capture_library, source_text, parts_and_mask
from carr_library.audio.jobs import atomic_json
import res09_local_runtime_probe as probe
import res09_quality_cases as quality

for name, relative in paths.items():
    module = sys.modules.get(name)
    if module is not None:
        require(Path(module.__file__).resolve() == (root / relative).resolve(),
                "Imported source outside qualified checkout: " + name)

managed_hashes = {name: hashes[name] for name in
                  managed_names + ("translation_worker", "res09_managed_runtime_probe")}
fixture_hashes = {name: hashes[name] for name in
                  fixture_names + ("res09_local_runtime_probe", "res09_quality_cases")}
known_sources = {
    "en-uk": (9952, "024352f061da8ad698f2beb5d15ed4794de80fd0ca2e95470b57f0423424b2c5"),
    "uk-en": (9437, "ef3a7942232d444c3b29d9b85dd6cad9d4b65775d969c4f45ae38d37035976a9"),
}
summary = {
    "schema": "res09-managed-artifact-audit/1",
    "product_sha": source,
    "archive_sha256": H(raw),
    "platform": platform,
    "source_module_sha256": hashes,
    "directions": {},
}
all_operations = []

with zipfile.ZipFile(BytesIO(raw)) as archive, tempfile.TemporaryDirectory(prefix="res09-managed-artifact-audit-") as temporary:
    names = archive.namelist()
    require(len(names) == len(set(names)), "Duplicate ZIP members.")
    require(sum(row.file_size for row in archive.infolist()) < 50 * 1024**2, "Unexpected evidence size.")
    for name in names:
        path = PurePosixPath(name)
        require(not path.is_absolute() and ".." not in path.parts and "\\" not in name,
                "Unsafe ZIP member.")
    require(archive.testzip() is None, "ZIP CRC check failed.")

    def J(name):
        return json.loads(archive.read(name))

    source_prefix = "product" if platform == "linux" else "source"
    require(archive.read(source_prefix + "-commit.txt").decode().strip() == source, "Artifact source commit mismatch.")
    require(archive.read(source_prefix + "-tree.txt").decode().strip() ==
            git("rev-parse", source + ":carr-library").decode().strip(), "Artifact source tree mismatch.")
    prepared = J("managed-setup.json")
    managed = J("managed-runtime.json")
    restart = J("managed-restart-job.json")
    before = J("runtime-manifest-before.json")
    after = J("runtime-manifest-after.json")
    inventory = J("independent-final-inventory.json") if platform == "linux" else None
    require(prepared["schema"] == "res09-managed-setup/1" and prepared["status"] == "SETUP_PASS",
            "Missing successful explicit product setup.")
    require(managed["schema"] == "res09-managed-runtime/1" and managed["status"] == "MANAGED_RUNTIME_PASS",
            "Missing successful owned runtime qualification.")
    for report in (prepared, managed):
        require(report["source_commit"] == source and report["module_sha256"] == managed_hashes,
                "Managed setup/runtime source mismatch.")
        require(report["known_professional_quality"] == "FAIL" and report["human_review"] == "NOT_RUN"
                and report["distribution"] == "NOT_CLEARED", "Unsupported acceptance promotion.")
    require(managed["linguistic_quality"] == "NOT_REVIEWED_THIS_RUN" and managed["nvda"] == "NOT_RUN",
            "Unexpected human, linguistic or NVDA verdict.")
    require(managed["in_flight_stop"] == "SOURCE_PROCESS_TEST_ONLY_UNCERTAIN_NO_REPLAY",
            "Unsupported actual-model in-flight-stop claim.")
    require(before == after, "Runtime manifest changed during inference.")
    manifest_path = Path(temporary) / "manifest.json"
    atomic_json(manifest_path, before)
    manifest_sha = H(manifest_path.read_bytes())
    require(manifest_sha == prepared["manifest_sha256"] == managed["runtime_manifest_sha256"]
            == prepared["profile"]["manifest_sha256"], "Manifest identity chain mismatch.")
    if inventory is not None:
        require(manifest_sha == inventory["manifest_sha256"], "Independent inventory identity mismatch.")
    require(before["schema_version"] == 1 and before["engine"] == "madlad-local"
            and before["model_id"] == MODEL_REPOSITORY and before["revision"] == MODEL_REVISION
            and before["license"] == "Apache-2.0" and before["license_accepted"] is True
            and before["trusted_weights"] is True and before["personal_noncommercial"] is False,
            "Wrong model provenance or local acceptance flags.")
    settings = before["settings"]
    require(set(settings) == {"port", "wheel_profile", "interpreter", "interpreter_sha256",
                             "worker_interpreter", "worker_interpreter_sha256", "protocol"}
            and settings["protocol"] == "carr-managed-translator/1"
            and settings["wheel_profile"] == platform + "-cp311" and settings["port"] == 5091,
            "Wrong workflow runtime profile.")
    for key in ("interpreter_sha256", "worker_interpreter_sha256"):
        require(re.fullmatch("[0-9a-f]{64}", settings[key]) is not None, "Invalid interpreter hash.")
    require(all(isinstance(settings[key], str) and settings[key] for key in
                ("interpreter", "worker_interpreter")), "Missing interpreter binding.")
    expected_files = [
        {"path": "model/" + name, "bytes": size, "sha256": pin,
         "url": "https://huggingface.co/" + MODEL_REPOSITORY + "/resolve/" + MODEL_REVISION + "/" + name}
        for name, size, pin in MODEL_FILES
    ]
    expected_files.extend({"path": "wheels/" + name, "bytes": size, "sha256": pin, "url": url}
                          for name, size, pin, url in WHEELS[settings["wheel_profile"]])
    total = sum(row["bytes"] for row in expected_files)
    expected_plan = {
        "schema": "carr-translation-setup/1", "model": MODEL_REPOSITORY, "revision": MODEL_REVISION,
        "license": "Apache-2.0", "wheel_profile": settings["wheel_profile"], "port": settings["port"],
        "download_bytes": total, "disk_allowance_bytes": total + setup_source.MAX_UNPACKED + 32 * 1024**2,
        "memory_allowance_bytes": 4 * 1024**3, "files": expected_files,
        "quality": "professional-quality-failed", "distribution": "owner-local-not-cleared",
    }
    require(prepared["approved_plan"] == expected_plan, "Approved pinned download plan mismatch.")
    require(prepared["neural_execution"] == "NOT_RUN", "Setup unexpectedly claims inference.")
    listed = before["files"]
    for row in expected_files:
        require(listed[row["path"]] == row["sha256"], "Model/wheel pin differs: " + row["path"])
    for name, path in setup_source.PRODUCT_FILES.items():
        require(listed[name] == H(path.read_bytes()), "Copied first-party worker/support source differs.")
    require(all(re.fullmatch("[0-9a-f]{64}", pin) is not None for pin in listed.values()),
            "Invalid runtime inventory digest.")
    if inventory is not None:
        require(inventory["status"] == "INVENTORY_PASS" and inventory["files"] == len(listed)
                and inventory["bytes"] >= total, "Missing complete independent post-run inventory evidence.")
    require(H(archive.read("model-notice.md")) == dict((name, pin) for name, _, pin in MODEL_FILES)["README.md"],
            "Model notice is not the pinned upstream file.")

    selected = provider_profile(SimpleNamespace(**prepared["profile"]), SimpleNamespace(settings=settings))
    require(selected.fingerprint == prepared["provider_fingerprint"], "Persistent provider identity mismatch.")
    require(prepared["profile"]["engine"] == "madlad-local" and prepared["profile"]["enabled"] is True
            and managed["profile_id"] == prepared["profile"]["id"], "Persisted engine profile mismatch.")
    expected_health = {
        "status": "running", "endpoint": selected.endpoint, "profile_id": prepared["profile"]["id"],
        "manifest_sha256": manifest_sha, "revision": MODEL_REVISION, "quality": "professional-quality-failed",
    }
    require(managed["first_start"]["phase"] == "full-fixture"
            and managed["first_start"]["health"] == expected_health
            and type(managed["first_start"]["pid"]) is int and managed["first_start"]["pid"] > 0,
            "First owned process identity is incomplete.")
    require(managed["restart_job"] == "managed-restart-job.json"
            and managed["restart_job_sha256"] == H(archive.read("managed-restart-job.json"))
            and managed["full_fixture"] == "probe/runtime-evidence.json"
            and managed["full_fixture_sha256"] == H(archive.read("probe/runtime-evidence.json")),
            "Managed evidence hash chain mismatch.")

    fixture = J("probe/runtime-evidence.json")
    require(fixture["schema"] == "res09-local-runtime-probe/1" and fixture["status"] == "APPLICATION_PATH_PASS",
            "Full fixture did not pass.")
    require(fixture["module_sha256"] == fixture_hashes and fixture["endpoint"] == selected.endpoint
            and fixture["model_label"] == selected.model, "Full fixture source/connection identity changed.")
    require([row["direction"] for row in fixture["directions"]] == ["en-uk", "uk-en"],
            "Wrong direction inventory.")
    app = LibraryApp(Path(temporary) / "source-library")
    for row in fixture["directions"]:
        direction = row["direction"]
        src, dst = direction.split("-")
        workspace = app.create_workspace("Source contract " + src)
        texts = (probe.FIXTURES[src][0] + "\n" + quality.render_cases(src), probe.FIXTURES[src][1])
        selection = []
        for title, text in zip(("Synthetic note", "Synthetic long document"), texts):
            book = app.add_text(workspace, title, text)
            selection.append(dict(workspace=workspace, edition=book["edition"], first=1, last=None, kind="document"))
        structure = capture_library(app, selection, markdown=True)
        original = source_text(structure)
        parts, mask = parts_and_mask(original, structure)
        requests = [part for part, remote in zip(parts, mask) if remote]
        literal_sections = [section for item in structure["documents"] for section in item["sections"]
                            if section["kind"] == "literal"]
        require((len(original), H(original.encode())) == known_sources[direction], "Frozen source changed.")
        require(len(requests) == 40 and sum(not remote for remote in mask) == 177
                and len(parts) == 217 and len(literal_sections) == 176,
                "Source-derived request/receipt/section inventory changed.")
        require(row["source_characters"] == len(original) and row["source_sha256"] == H(original.encode())
                and row["posts"] == 40 and row["accepted_before_resume"] == 1, "Runtime source/count mismatch.")
        require([item["asset_sha256"] for item in row["retained_sources"]] == [H(text.encode()) for text in texts],
                "Retained original assets changed.")
        require(row["negative_controls"] == ["absent_direction", "changed_profile_label",
                                             "synthetic_changed_cached_inventory"], "Missing negative controls.")
        prefix = "probe/" + direction + "/"
        require(archive.read(prefix + "original.txt") == original.encode(), "Original export changed.")
        require(archive.read(prefix + "translated.txt") != original.encode(), "No actual derivative.")
        require(set(row["files"]) == probe.FILES, "Unexpected derivative inventory.")
        for name, pin in row["files"].items():
            require(H(archive.read(prefix + name)) == pin, "Derivative hash mismatch: " + name)
        provenance = J(prefix + "translation-provenance.json")
        require(provenance["source_sha256"] == H(original.encode())
                and provenance["source_is_immutable"] is True and provenance["quotation_authority"] is False
                and provenance["billed_cost"] == "zero remote reservation; runtime operating costs not measured",
                "Wrong export provenance contract.")
        receipts = provenance["chunks"]
        require(len(receipts) == len(parts), "Receipt count differs from the exact source.")
        provider_receipts = []
        for index, (part, remote, receipt) in enumerate(zip(parts, mask, receipts, strict=True)):
            require(receipt["index"] == index and receipt["source_sha256"] == H(part.encode()),
                    "Source receipt index/hash mismatch.")
            if remote:
                require(isinstance(receipt["operation_id"], str) and bool(receipt["operation_id"]),
                        "Missing provider operation.")
                provider_receipts.append(receipt)
                all_operations.append(receipt["operation_id"])
            else:
                require(receipt["translation_sha256"] == H(part.encode())
                        and all(receipt[key] is None for key in
                                ("detected_source", "operation_id", "request_hash", "response_sha256")),
                        "Literal or inter-document separator receipt changed.")
        require([item["response_sha256"] for item in provider_receipts] == row["observed_response_sha256"],
                "Wire response hashes differ from accepted receipts.")
        docs = J(prefix + "structured-translation.json")["documents"]
        require(len(docs) == 2, "Wrong document count.")
        for actual, expected in zip(docs, structure["documents"], strict=True):
            require([(item["kind"], item["level"], item["text"]) for item in actual["sections"]] ==
                    [(item["kind"], item["level"], item["text"]) for item in expected["sections"]],
                    "Structured original sections changed.")
        actual_literals = [item for doc in docs for item in doc["sections"] if item["kind"] == "literal"]
        require(len(actual_literals) == 176 and all(item["text"] == item["translated"] for item in actual_literals),
                "A literal section changed.")
        require("\n\n".join("".join(item["translated"] for item in doc["sections"]) for doc in docs).encode()
                == archive.read(prefix + "translated.txt"), "Structured/text derivative mismatch.")
        review = row["quality_review"]
        require(review["cases"] == 32 and review["path"] == "quality-review-" + direction + ".json"
                and H(archive.read("probe/" + review["path"])) == review["sha256"], "Quality review binding mismatch.")
        observed_review = J("probe/" + review["path"])
        require(observed_review == quality.collect_review(docs[0]["sections"], src),
                "Quality rows are not the exact source-bound derivatives.")
        for case in observed_review["cases"]:
            print("QUALITY_ROW " + json.dumps({"direction": direction, **case}, ensure_ascii=False), flush=True)
        summary["directions"][direction] = {
            "source_characters": len(original), "source_sha256": H(original.encode()),
            "posts": 40, "accepted_before_resume": 1, "literal_sections": 176,
            "non_provider_receipts": 177, "receipts": 217, "exports": 6, "quality_cases": 32,
            "elapsed_seconds": row["elapsed_seconds"],
            "request_characters": [len(part) for part in requests],
            "request_sha256": [H(part.encode()) for part in requests],
            "source_receipt_sha256": [H(part.encode()) for part in parts],
            "provider_mask": list(mask),
            "exact_identifier_checks": {
                case["id"]: case["exact_tokens"] for case in observed_review["cases"] if case["exact_tokens"]},
        }
    require(len(all_operations) == len(set(all_operations)) == 80, "Repeated or missing fixture operation IDs.")
    require(managed["full_fixture_posts"] == {"en-uk": 40, "uk-en": 40}
            and managed["separate_restart_job_posts"] == 2, "Combined/restart request counts were conflated.")

    require(restart["status"] == "RESTART_RESUME_PASS" and restart["calls"] == ["GET", "POST", "POST"],
            "Restart/reopen made missing or repeated calls.")
    job = restart["job"]
    validate_translation_job(job)
    expected_text = ("This small synthetic paragraph checks a saved receipt.\n\n"
                     "The second paragraph checks a restarted local translator.")
    require(job["source_text"] == expected_text and restart["source_sha256"] == H(expected_text.encode())
            and job["profile"] == json.loads(json.dumps(asdict(selected)))
            and job["status"] == "complete", "Restart job source/profile/status mismatch.")
    parts, mask = job_parts(job)
    accepted = restart["accepted_before_restart"]
    require(len(accepted) == 1 and accepted[0]["operation_id"] is not None
            and job["receipts"][:1] == accepted, "Accepted durable prefix changed.")
    posts = [(H(part.encode()), "en", "uk") for part, remote in zip(parts, mask) if remote]
    probe.verify_receipts(parts, mask, accepted, job, restart["operations"], posts)
    provider_receipts = [receipt for receipt, remote in zip(job["receipts"], mask, strict=True) if remote]
    require(len(provider_receipts) == 2 and len(restart["operations"]) == 2
            and [item["response_sha256"] for item in provider_receipts] == restart["wire_response_sha256"],
            "Restart accepted-output/ledger binding failed.")
    require(not set(all_operations) & {row["operation_id"] for row in provider_receipts},
            "Restart reused a full-fixture operation ID.")
    require(restart["restarted"]["phase"] == "resume" and restart["restarted"]["health"] == expected_health
            and type(restart["restarted"]["pid"]) is int and restart["restarted"]["pid"] > 0,
            "Restart owned-process identity is incomplete.")
    for stop, start, phase in (
            (restart["stopped"], managed["first_start"], "durable-pause"),
            (restart["final_stop"], restart["restarted"], "complete")):
        require(stop["phase"] == phase and stop["status"] == "STOPPED" and stop["pid"] == start["pid"]
                and stop["port_closed"] is True and stop["leases_released"] is True,
                "Owned process/port/resource cleanup evidence is incomplete.")
    if platform == "linux":
        for start in (managed["first_start"], restart["restarted"]):
            require(start["native_runtime"] == {"status": "NOT_REQUESTED", "platform": "linux"},
                    "Unexpected Windows proof in Linux artifact.")
        namespace_log = archive.read("namespace-run.log").decode()
        namespace = re.search(r"namespace=(net:\[[0-9]+\]), host=(net:\[[0-9]+\])", namespace_log)
        require(namespace is not None and namespace[1] != namespace[2], "Missing independent network namespace.")
        require(re.search(r"^lo\s+.*127\.0\.0\.1/8", namespace_log, re.M) is not None,
                "Missing loopback-only network preflight output.")
        summary["platform_evidence"] = "LINUX_NAMESPACE_LOG_BOUND_TO_EXACT_QUALIFIED_WORKFLOW"
    else:
        summary["platform_evidence"] = "WINDOWS_DLL_AND_FIREWALL_REQUIRE_SEPARATE_PLATFORM_AUDIT"
    summary["runtime_manifest_sha256"] = manifest_sha
    summary["pinned_model_revision"] = MODEL_REVISION
    summary["pinned_download_bytes"] = total
    summary["runtime_inventory_files"] = len(listed)
    summary["restart_calls"] = restart["calls"]
    summary["restart_posts"] = 2
    summary["owned_stop_and_restart"] = "PASS"
    summary["runtime_inventory_scope"] = (
        "Exact source performed complete byte verification inside the managed probe. "
        "Linux also supplies the separately executed independent-final-inventory.json receipt; "
        "Windows has in-probe verification and equal before/after manifests, with no independent receipt. "
        "This ZIP contains the pinned manifest and qualification receipts, not the model or wheel bytes.")
    summary["independent_inventory_receipt"] = "PASS" if inventory is not None else "NOT_EMITTED_BY_WINDOWS_WORKFLOW"

summary["status"] = "MANAGED_ARTIFACT_CONTRACTS_PASS"
summary["linguistic_quality"] = "PENDING_REVIEW_OF_64_PRINTED_ROWS"
summary["known_professional_quality"] = "FAIL"
summary["human_review"] = "NOT_RUN"
summary["distribution"] = "NOT_CLEARED"
print("AUDIT_SUMMARY " + json.dumps(summary, ensure_ascii=False), flush=True)
