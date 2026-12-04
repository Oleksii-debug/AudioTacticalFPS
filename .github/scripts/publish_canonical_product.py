"""Publish exact accepted public product bytes after every fixed native gate.

No application rebuild, model execution, receipt substitution or existing
release mutation is permitted. The original core receiver and archive verifier
remain the admission authority. Stage and publish run as separate jobs.
"""
from __future__ import annotations
import argparse
from contextlib import ExitStack
import hashlib
import http.client
import importlib.util
import json
import os
from pathlib import Path
import re
import ssl
import stat
import sys
import time
from urllib.parse import quote

REPOSITORY = "Oleksii-debug/AudioTacticalFPS"
API = "/repos/" + REPOSITORY
ROOT = Path(__file__).resolve().parents[2]
ROLES = frozenset(("producer", "full-audio", "core-qwen-voice", "hymt", "musicgen"))
MAX_FILE = 2 * 1024**3 - 1
OMNI = {"id": 15782596861, "bytes": 5165163,
        "sha256": "6dc44998b6558f9e56b4848313ec303ee967fdd58cc428513e9ac537315ff691",
        "run_id": 47221659574, "commit": "f72400e646a550d70cf5d77b1170c7ea9c559337"}

def require(value, message):
    if not value:
        raise ValueError(message)

def decode(raw):
    def pairs(items):
        result = {}
        for key, value in items:
            require(key not in result, "Duplicate declaration field.")
            result[key] = value
        return result
    return json.loads(raw, object_pairs_hook=pairs)

def encoded(value):
    return (json.dumps(value, ensure_ascii=True, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()

def small(path):
    path = Path(path)
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1
            and not getattr(info, "st_file_attributes", 0) & 0x400
            and 0 <= info.st_size <= 2 * 1024**2, "Expected an ordinary bounded declaration.")
    stamp = lambda row: (row.st_dev, row.st_ino, row.st_size, row.st_mtime_ns, row.st_ctime_ns)
    with path.open("rb", buffering=0) as stream:
        raw = stream.read(2 * 1024**2 + 1)
        require(len(raw) == info.st_size and stamp(os.fstat(stream.fileno())) == stamp(info),
                "A declaration changed during its admitted read.")
        stream.seek(0)
        require(stream.read(2 * 1024**2 + 1) == raw
                and stamp(os.fstat(stream.fileno())) == stamp(info) == stamp(path.lstat()),
                "A declaration changed during its independent same-file readback.")
    return raw

def declarations_unchanged(receiver, originals):
    require(all(receiver.read_bound(ROOT / name, 2 * 1024**2) == raw
                for name, raw in originals.items()), "A fixed publication declaration changed.")

def load_module(name, path, oid):
    raw = small(path)
    require(hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest() == oid,
            "A fixed distribution helper changed.")
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    exec(compile(raw, str(path), "exec"), module.__dict__)
    require(small(path) == raw, "A helper changed during import.")
    return module

def context(args):
    require(sys.flags.isolated and sys.dont_write_bytecode,
            "Use the isolated no-bytecode distribution interpreter.")
    declarations = {name: small(ROOT / name) for name in (
        ".github/inputs/final-product-distribution.json",
        ".github/inputs/final-product-start-uk.txt",
        ".github/inputs/final-product-release-body.md")}
    plan = decode(declarations[".github/inputs/final-product-distribution.json"])
    require(plan["schema"] == "resonance.final-product-distribution/1"
            and plan["repository"] == REPOSITORY and set(plan["gates"]) == ROLES,
            "The complete fixed distribution declaration is required.")
    receiver = load_module("_original_final_core_receiver",
        ROOT / "carr-library/scripts/receive_canonical_core.py", plan["receiver_blob"])
    receiver.validate_binding(plan["core"])
    require(plan["source_commit"] == receiver.SOURCE_COMMIT
            and plan["source_tree"] == receiver.SOURCE_TREE
            and re.fullmatch("resonance-windows-[0-9a-f]{12}", plan["tag"])
            and plan["tag"] == "resonance-windows-" + receiver.SOURCE_COMMIT[:12],
            "The release tag and exact accepted source disagree.")
    product = args.product.resolve(strict=True)
    control = receiver.support()
    before = control.source_snapshot(product)
    require(before["source_commit"] == plan["source_commit"]
            and before["source_tree"] == plan["source_tree"]
            and before["file_count"] == plan["source_files"],
            "The complete source differs from the accepted delivery.")
    publisher = receiver.load_checked("_original_final_archive_publisher",
        product / "carr-library/packaging/create_delivery.py", receiver.PUBLISHER_BLOB)
    declarations_unchanged(receiver, declarations)
    return plan, receiver, control, publisher, product, before, declarations

def gate(client, role, expected):
    require(type(expected["run_id"]) is int and expected["run_id"] > 0
            and type(expected["attempt"]) is int and expected["attempt"] > 0
            and re.fullmatch("[0-9a-f]{40}", expected["commit"])
            and type(expected["jobs"]) is dict and 1 <= len(expected["jobs"]) <= 100,
            "An exact completed gate is missing.")
    run = client.get(API + "/actions/runs/" + str(expected["run_id"]))
    jobs = client.get(API + "/actions/runs/" + str(expected["run_id"]) + "/attempts/" +
                      str(expected["attempt"]) + "/jobs?per_page=100")
    require(run["id"] == expected["run_id"] and run["head_sha"] == expected["commit"]
            and run["run_attempt"] == expected["attempt"] and run["event"] == "push"
            and run["head_branch"] == expected["branch"] and run["path"] == expected["workflow"]
            and run["repository"]["full_name"] == REPOSITORY
            and run["head_repository"]["full_name"] == REPOSITORY
            and run["status"] == "completed" and run["conclusion"] == "success",
            "A required exact product gate has not succeeded: " + role)
    actual = jobs["jobs"]
    require(jobs["total_count"] == len(actual) == len(expected["jobs"])
            and {str(row["id"]) for row in actual} == set(expected["jobs"]),
            "A required gate has a missing or foreign job: " + role)
    for row in actual:
        require(row["run_id"] == expected["run_id"] and row["head_sha"] == expected["commit"]
                and row["name"] == expected["jobs"][str(row["id"])]
                and row["status"] == "completed" and row["conclusion"] == "success",
                "An original required job did not succeed: " + role)
    return {"role": role, "run_id": run["id"], "attempt": run["run_attempt"],
            "commit": run["head_sha"], "workflow": run["path"], "branch": run["head_branch"],
            "conclusion": "success",
            "jobs": {str(row["id"]): row["name"] for row in actual}}

def gates(client, plan):
    require(len({row["run_id"] for row in plan["gates"].values()}) == len(ROLES),
            "Different acceptance scopes cannot substitute the same run.")
    return {role: gate(client, role, plan["gates"][role]) for role in sorted(ROLES)}

def artifact(client, selected, run_id, commit):
    row = client.get(API + "/actions/artifacts/" + str(selected["id"]))
    require(type(selected["bytes"]) is int and 0 < selected["bytes"] <= MAX_FILE
            and re.fullmatch("[0-9a-f]{64}", selected["sha256"])
            and row["id"] == selected["id"] and row["name"] == selected["name"]
            and row["size_in_bytes"] == selected["bytes"]
            and row["digest"] == "sha256:" + selected["sha256"] and row["expired"] is False
            and row["workflow_run"]["id"] == run_id and row["workflow_run"]["head_sha"] == commit,
            "A fixed distribution artifact changed or expired.")
    return row

def hash_file(publisher, path):
    with publisher._file(path) as stream:
        digest, size = publisher._stream(stream, lambda: False, limit=MAX_FILE)
    return {"bytes": size, "sha256": digest}

def companions(plan):
    result = {}
    require(set(plan["companions"]) == {"omnivoice-original", "musicgen-code"},
            "Both qualified local components are required.")
    for role, selected in plan["companions"].items():
        name = selected["asset_name"]
        require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,150}\.zip", name)
                and name not in result, "An invalid or duplicate companion filename was supplied.")
        if role == "omnivoice-original":
            require(all(selected["artifact"][key] == OMNI[key] for key in ("id", "bytes", "sha256"))
                    and selected["run_id"] == OMNI["run_id"] and selected["commit"] == OMNI["commit"],
                    "Only the exact public original OmniVoice input can be retained.")
        else:
            require(selected["run_id"] == plan["gates"]["musicgen"]["run_id"]
                    and selected["commit"] == plan["gates"]["musicgen"]["commit"],
                    "The music companion is not from the accepted installed continuation.")
        result[name] = {"bytes": selected["artifact"]["bytes"], "sha256": selected["artifact"]["sha256"]}
    return result

def core_inverse(receiver, publisher, assets, plan):
    declared = plan["core"]["retained_files"]
    for name, expected in declared.items():
        require(hash_file(publisher, assets / name) == expected, "A retained original changed: " + name)
    manifest_raw = receiver.read_bound(assets / "bundle-manifest.json", publisher.MAX_MANIFEST)
    manifest = publisher._manifest(manifest_raw, receiver.SOURCE_COMMIT)
    publisher._require_transferable_runtime_inventory(manifest)
    require(manifest["source_tree"] == receiver.SOURCE_TREE, "The complete core tree differs.")
    result = publisher.verify_archives(assets / receiver.APPLICATION_NAME,
        assets / receiver.SOURCES_NAME, manifest_raw, receiver.SOURCE_COMMIT)
    original = receiver.decode(receiver.read_bound(assets / "delivery-verification.json"))
    require(original["source_commit"] == receiver.SOURCE_COMMIT
            and original["source_tree"] == receiver.SOURCE_TREE
            and original["manifest_sha256"] == hashlib.sha256(manifest_raw).hexdigest(),
            "The original complete archive receipt differs.")
    for role in ("application", "sources"):
        require(all(result[role][key] == original["archives"][role][key]
                    for key in ("bytes", "sha256", "entries", "payload_bytes")),
                "The independently read original archives differ.")
    return {"manifest_sha256": hashlib.sha256(manifest_raw).hexdigest(),
            "archives": {role: {key: result[role][key] for key in
                ("bytes", "sha256", "entries", "payload_bytes")} for role in ("application", "sources")}}

def index_bytes(plan, actual_gates, inverse):
    return encoded({"schema": "resonance.final-product-distribution-index/1",
        "source_commit": plan["source_commit"], "source_tree": plan["source_tree"],
        "source_files": plan["source_files"], "tag": plan["tag"],
        "original_core": plan["core"], "original_core_inverse": inverse,
        "actual_gates": actual_gates, "companions": plan["companions"],
        "accepted_scope": plan["accepted_scope"],
        "publication_workflow": os.environ["GITHUB_SHA"], "publication_run": os.environ["GITHUB_RUN_ID"],
        "original_instructions_and_scope": "PRESERVED_BYTE_FOR_BYTE",
        "model_weights_in_companions": False, "human_listening_or_physical_braille": "NOT_INFERRED"})

def expected_assets(plan, receiver, actual_gates, inverse, declarations):
    rows = dict(plan["core"]["retained_files"])
    rows.update(companions(plan))
    readme = declarations[".github/inputs/final-product-start-uk.txt"]
    index = index_bytes(plan, actual_gates, inverse)
    for name, data in (("START_RESONANCE_UK.txt", readme), ("qualification-index.json", index)):
        require(name not in rows, "A final instruction replaced an original.")
        rows[name] = {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
    require(19 == len(rows) and sum(row["bytes"] for row in rows.values()) <= 8 * 1024**3,
            "The fixed final delivery population changed.")
    return rows, readme, index

def stage(args, loaded, token):
    plan, receiver, control, publisher, product, before, declarations = loaded
    work = args.work.absolute()
    work.mkdir(parents=True, exist_ok=False)
    client = receiver.GitHub(token)
    actual_gates = gates(client, plan)
    provider = plan["core"]
    run = client.get(API + "/actions/runs/" + str(receiver.PRODUCER_RUN))
    jobs = client.get(API + "/actions/runs/" + str(receiver.PRODUCER_RUN) +
                      "/attempts/" + str(receiver.PRODUCER_ATTEMPT) + "/jobs?per_page=100")
    metadata = client.get(API + "/actions/artifacts/" + str(provider["artifact"]["id"]))
    receiver.validate_producer(run, jobs, metadata, provider)
    outer = work / "original-core-artifact.zip"
    client.download(API + "/actions/artifacts/" + str(provider["artifact"]["id"]) + "/zip",
                    outer, provider["artifact"])
    proof = receiver.verify_actions_outer(publisher, outer, provider)
    assets = receiver.extract_verified(publisher, outer, work / "assets",
        {name: row["sha256"] for name, row in provider["retained_files"].items()}, proof)
    inverse = core_inverse(receiver, publisher, assets, plan)
    companions(plan)
    for selected in plan["companions"].values():
        artifact(client, selected["artifact"], selected["run_id"], selected["commit"])
        client.download(API + "/actions/artifacts/" + str(selected["artifact"]["id"]) + "/zip",
                        assets / selected["asset_name"], selected["artifact"])
    rows, readme, index = expected_assets(plan, receiver, actual_gates, inverse, declarations)
    for name, data in (("START_RESONANCE_UK.txt", readme), ("qualification-index.json", index)):
        with (assets / name).open("xb") as output:
            require(output.write(data) == len(data), "Incomplete final instruction write.")
    require({path.name for path in assets.iterdir()} == set(rows), "A foreign delivery asset appeared.")
    require(all(hash_file(publisher, assets / name) == expected for name, expected in rows.items()),
            "A prepared original changed.")
    require(control.source_snapshot(product) == before, "Preparing distribution changed the source.")
    declarations_unchanged(receiver, declarations)
    receiver.write(work / "stage.json", {"status": "EXACT_ACCEPTED_BYTES_PREPARED",
        "assets": rows, "actual_gates": actual_gates, "core_inverse": inverse})
    print(json.dumps({"status": "EXACT_ACCEPTED_BYTES_PREPARED", "assets": len(rows)}, sort_keys=True))
    return 0

class Release:
    def __init__(self, token, receiver, publisher):
        self.token, self.receiver, self.publisher = token, receiver, publisher
        self.reader = receiver.GitHub(token)

    def json(self, method, path, body=None, *, status=200):
        if method == "GET":
            require(path.startswith((API + "/releases", API + "/git/ref/tags/", API + "/git/tags/")),
                    "Refusing another publication read API.")
        else:
            require((method == "POST" and path == API + "/releases")
                    or (method == "PATCH" and re.fullmatch(re.escape(API) + r"/releases/[1-9][0-9]*", path)),
                    "Refusing another write API.")
        connection = self.reader.connect("api.github.com")
        payload = None if body is None else encoded(body)
        headers = self.reader.headers()
        if payload is not None:
            headers["Content-Type"] = "application/json"
        try:
            connection.request(method, path, body=payload, headers=headers)
            response = connection.getresponse()
            allowed = status if isinstance(status, tuple) else (status,)
            require(response.status in allowed, "Release API returned HTTP " + str(response.status) + ".")
            raw = response.read(2 * 1024**2 + 1)
            require(len(raw) <= 2 * 1024**2, "Release metadata exceeded its bound.")
            return None if response.status == 404 else decode(raw)
        finally:
            connection.close()

    def upload(self, release_id, name, path, expected):
        connection = self.reader.connect("uploads.github.com")
        deadline = time.monotonic() + 1200
        try:
            with self.publisher._file(path) as stream:
                require(self.publisher._stream(stream, lambda: False, limit=MAX_FILE) ==
                        (expected["sha256"], expected["bytes"]), "Upload source changed before sending.")
                self.receiver.fresh_rewind(stream)
                destination = API + "/releases/" + str(release_id) + "/assets?name=" + quote(name, safe="")
                connection.putrequest("POST", destination)
                for key, value in self.reader.headers().items():
                    connection.putheader(key, value)
                connection.putheader("Content-Type", "application/octet-stream")
                connection.putheader("Content-Length", str(expected["bytes"]))
                connection.endheaders()
                digest, total = hashlib.sha256(), 0
                while block := stream.read(1024**2):
                    require(time.monotonic() < deadline, "An asset upload exceeded its deadline.")
                    total += len(block)
                    require(total <= expected["bytes"], "Upload source grew.")
                    digest.update(block)
                    connection.send(block)
                require((total, digest.hexdigest()) == (expected["bytes"], expected["sha256"]),
                        "The sent file differs from the admitted original.")
                self.receiver.fresh_rewind(stream)
                require(self.publisher._stream(stream, lambda: False, limit=MAX_FILE) ==
                        (expected["sha256"], expected["bytes"]), "Upload source changed during sending.")
                response = connection.getresponse()
                require(response.status == 201, "Asset upload returned HTTP " + str(response.status) + ".")
                raw = response.read(2 * 1024**2 + 1)
                require(len(raw) <= 2 * 1024**2, "Asset metadata exceeded its bound.")
                result = decode(raw)
            require(type(result["id"]) is int and result["id"] > 0 and result["name"] == name
                    and result["size"] == expected["bytes"] and result["state"] == "uploaded"
                    and result.get("digest") in (None, "sha256:" + expected["sha256"]),
                    "The uploaded asset metadata differs.")
            return result
        finally:
            connection.close()

def absent_destination(release, plan):
    # The tag-specific releases endpoint does not establish authenticated draft absence.
    release.json("GET", API + "/releases/tags/" + plan["tag"], status=404)
    seen = set()
    for page in range(1, 101):
        rows = release.json("GET", API + "/releases?per_page=100&page=" + str(page))
        require(type(rows) is list and len(rows) <= 100, "Invalid authenticated release collection.")
        for row in rows:
            require(type(row["id"]) is int and row["id"] > 0 and row["id"] not in seen,
                    "Repeated or invalid release pagination.")
            seen.add(row["id"])
            require(row["tag_name"] != plan["tag"], "The destination already has an authenticated release.")
        if len(rows) < 100:
            break
    else:
        raise ValueError("Authenticated draft absence could not be established within its bound.")
    release.json("GET", API + "/git/ref/tags/" + plan["tag"], status=404)

def tag_source(release, plan, *, allow_missing):
    row = release.json("GET", API + "/git/ref/tags/" + plan["tag"], status=(200, 404))
    if row is None:
        require(allow_missing, "The published tag is absent.")
        return {"status": "ABSENT"}
    require(row["ref"] == "refs/tags/" + plan["tag"], "The tag API returned a different reference.")
    original = row["object"]
    target = original
    visited = set()
    for depth in range(8):
        oid = target["sha"]
        require(re.fullmatch("[0-9a-f]{40}", oid) and oid not in visited,
                "The exact tag has an invalid or cyclic object.")
        visited.add(oid)
        if target["type"] == "commit":
            require(oid == plan["source_commit"], "The tag targets a different source commit.")
            return {"status": "EXACT_ACCEPTED_SOURCE", "object_sha": original["sha"],
                    "commit": oid, "annotated_depth": depth}
        require(target["type"] == "tag", "The release tag does not resolve to a commit.")
        annotation = release.json("GET", API + "/git/tags/" + oid)
        require(annotation["sha"] == oid, "The annotated tag object changed.")
        if depth == 0:
            require(annotation["tag"] == plan["tag"], "The annotated tag has another name.")
        target = annotation["object"]
    raise ValueError("The release tag exceeds its finite annotation bound.")

def release_identity(value, release_id, plan, body, *, draft):
    require(type(value["id"]) is int and value["id"] == release_id
            and value["tag_name"] == plan["tag"] and value["target_commitish"] == plan["source_commit"]
            and value["name"] == plan["title"] and value["body"] == body
            and value["prerelease"] is plan["prerelease"] and value["draft"] is draft,
            "The exact release identity, source, title, body or visibility changed.")

def release_assets(value, rows, admitted):
    items = value["assets"]
    require(type(items) is list and len(items) == len(rows)
            and {item["name"] for item in items} == set(rows)
            and all(item["id"] == admitted[item["name"]]["id"]
                    and item["size"] == rows[item["name"]]["bytes"]
                    and item["state"] == "uploaded"
                    and item.get("digest") in (None, "sha256:" + rows[item["name"]]["sha256"])
                    for item in items),
            "The release acquired a foreign, missing or changed asset.")

def publish(args, loaded, token):
    plan, receiver, control, publisher, product, before, declarations = loaded
    work = args.work.resolve(strict=True)
    assets = work / "assets"
    release = Release(token, receiver, publisher)
    actual_gates = gates(release.reader, plan)
    inverse = core_inverse(receiver, publisher, assets, plan)
    rows, readme, index = expected_assets(plan, receiver, actual_gates, inverse, declarations)
    require({path.name for path in assets.iterdir()} == set(rows)
            and small(assets / "START_RESONANCE_UK.txt") == readme
            and small(assets / "qualification-index.json") == index
            and all(hash_file(publisher, assets / name) == expected for name, expected in rows.items()),
            "The published delivery must be the exact admitted nineteen originals.")
    declarations_unchanged(receiver, declarations)
    absent_destination(release, plan)
    body = declarations[".github/inputs/final-product-release-body.md"].decode("utf-8")
    request = {"tag_name": plan["tag"], "target_commitish": plan["source_commit"],
        "name": plan["title"], "body": body, "draft": True, "prerelease": plan["prerelease"],
        "generate_release_notes": False}
    receiver.write(work / "draft-creation-intent.json", {"status": "FRESH_DRAFT_REQUEST_PREPARED",
        "request": request, "existing_release_or_tag": "ABSENCE_OBSERVED"})
    created = release.json("POST", API + "/releases", request, status=201)
    require(type(created["id"]) is int and created["id"] > 0, "The fresh draft has no valid identity.")
    release_identity(created, created["id"], plan, body, draft=True)
    require(created["assets"] == [], "The newly created draft already contains assets.")
    receipt = {"schema": "resonance.final-product-publication/1", "status": "DRAFT_CREATED",
               "release_id": created["id"], "tag": plan["tag"], "assets": {}}
    receiver.write(work / "created-draft.json", receipt)
    downloaded = work / "independently-downloaded"
    downloaded.mkdir(exist_ok=False)
    for name, expected in sorted(rows.items()):
        item = release.upload(created["id"], name, assets / name, expected)
        release.reader.download(API + "/releases/assets/" + str(item["id"]),
                                downloaded / name, expected)
        require(hash_file(publisher, downloaded / name) == expected,
                "Independent published-storage readback differs.")
        receipt["assets"][name] = {"id": item["id"], **expected}
    require(core_inverse(receiver, publisher, downloaded, plan) == inverse,
            "The independently downloaded complete archive inverse differs.")
    require(gates(release.reader, plan) == actual_gates
            and control.source_snapshot(product) == before, "An accepted source or gate changed.")
    current = release.json("GET", API + "/releases/" + str(created["id"]))
    release_identity(current, created["id"], plan, body, draft=True)
    release_assets(current, rows, receipt["assets"])
    observed_tag = tag_source(release, plan, allow_missing=True)
    declarations_unchanged(receiver, declarations)
    intent = {**receipt, "status": "PUBLICATION_REQUEST_PREPARED",
        "source_commit": plan["source_commit"], "source_tree": plan["source_tree"],
        "exact_release": request, "tag_before_request": observed_tag,
        "complete_archive_inverse": inverse, "actual_gates": actual_gates,
        "declarations": {name: {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
                         for name, raw in declarations.items()},
        "recovery": "Inspect the exact existing release and tag. Never resend, overwrite or delete automatically."}
    receiver.write(work / "publication-intent.json", intent)
    state = "PUBLICATION_REQUEST_MAY_HAVE_SUCCEEDED"
    try:
        final = release.json("PATCH", API + "/releases/" + str(created["id"]),
                             {"draft": False, "prerelease": plan["prerelease"]})
        release_identity(final, created["id"], plan, body, draft=False)
        state = "PUBLICATION_RESPONSE_CONFIRMED"
        receiver.write(work / "publication-response.json",
                       {"status": state, "release_id": created["id"], "tag": plan["tag"]})
        final = release.json("GET", API + "/releases/" + str(created["id"]))
        release_identity(final, created["id"], plan, body, draft=False)
        release_assets(final, rows, receipt["assets"])
        exact_tag = tag_source(release, plan, allow_missing=False)
        require(final["html_url"] == "https://github.com/" + REPOSITORY + "/releases/tag/" + plan["tag"],
                "The public release URL differs from the admitted destination.")
        for item in final["assets"]:
            require(item["browser_download_url"] == "https://github.com/" + REPOSITORY +
                        "/releases/download/" + plan["tag"] + "/" + quote(item["name"], safe=""),
                    "A public asset link differs from the verified immutable upload.")
            receipt["assets"][item["name"]]["url"] = item["browser_download_url"]
        state = "PUBLICATION_AND_EXACT_TAG_READBACK_CONFIRMED"
        receipt.update(status="PUBLISHED_EXACT_READBACK", url=final["html_url"],
                       source_commit=plan["source_commit"], source_tree=plan["source_tree"],
                       complete_archive_inverse=inverse, actual_gates=actual_gates, exact_tag=exact_tag)
        receiver.write(work / "published.json", receipt)
        print(json.dumps(receipt, sort_keys=True))
    except BaseException as primary:
        outcome = {"schema": "resonance.final-product-publication-outcome/1", "status": state,
                   "release_id": created["id"], "tag": plan["tag"],
                   "error_type": type(primary).__name__, "error": str(primary)[:2048],
                   "recovery": "Read-only inspection required; no automatic retry, overwrite or deletion."}
        try:
            observed = release.json("GET", API + "/releases/" + str(created["id"]))
            require(type(observed["draft"]) is bool, "Invalid observed visibility.")
            release_identity(observed, created["id"], plan, body, draft=observed["draft"])
            outcome["observed_visibility"] = "DRAFT" if observed["draft"] else "PUBLIC"
            outcome["observed_url"] = observed["html_url"]
        except BaseException as secondary:
            outcome["observation_error"] = type(secondary).__name__ + ": " + str(secondary)[:1024]
        try:
            receiver.write(work / "publication-outcome.json", outcome)
        except BaseException as secondary:
            primary.add_note("Could not retain publication outcome: " + type(secondary).__name__
                             + ": " + str(secondary)[:1024])
        try:
            print(json.dumps(outcome, sort_keys=True), flush=True)
        except BaseException as secondary:
            primary.add_note("Could not print publication outcome: " + type(secondary).__name__
                             + ": " + str(secondary)[:1024])
        raise
    return 0

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("stage", "publish"))
    parser.add_argument("--product", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    args = parser.parse_args()
    token = os.environ.pop("GH_TOKEN", None)
    os.environ.pop("GITHUB_TOKEN", None)
    require(type(token) is str and token and "\r" not in token and "\n" not in token,
            "An explicitly scoped job token is required.")
    loaded = context(args)
    return {"stage": stage, "publish": publish}[args.mode](args, loaded, token)

if __name__ == "__main__":
    raise SystemExit(main())
