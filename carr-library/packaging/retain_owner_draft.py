"""Retain only the verified transferable delivery in an owner-visible draft.

The release tag is an artifact container at the repository's read default HEAD.
It is not the artifact source revision. Named assets remain independently bound
to the qualified candidate. This helper never publishes, updates or deletes a
release, asset, tag or branch.
"""
from __future__ import annotations

import argparse
from contextlib import ExitStack, contextmanager
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import ssl
import stat
import sys
import urllib.error
import urllib.parse
import urllib.request
import zipfile

REPOSITORY = "Oleksii-debug/AudioTacticalFPS"
API = "https://api.github.com/repos/" + REPOSITORY
UPLOADS = "https://uploads.github.com/repos/" + REPOSITORY
MAX_JSON = 1024 * 1024
MAX_ASSET = 2 * 1024**3 - 1
HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("_owner_draft_delivery", HERE / "create_delivery.py")
delivery = importlib.util.module_from_spec(spec)
spec.loader.exec_module(delivery)
spec = importlib.util.spec_from_file_location("_owner_core_binding", HERE / "res10_core_delivery.py")
core = importlib.util.module_from_spec(spec)
spec.loader.exec_module(core)


class RetentionError(RuntimeError):
    """A bounded diagnostic which never contains credentials or response bodies."""


def _sha(value):
    return type(value) is str and re.fullmatch("[0-9a-f]{40}", value) is not None


def _json(value):
    return (json.dumps(value, indent=2, sort_keys=True) + "\n").encode("utf-8")


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise RetentionError("Duplicate remote metadata field.")
        result[key] = value
    return result



def combine_union(application, sources, manifest_raw, source, output):
    """Create one extraction from the exact validated union without resealing it."""
    output = delivery._absolute(output)
    delivery._directories(output.parent)
    if os.path.lexists(output):
        raise RetentionError("The single-download ZIP already exists and will not be replaced.")
    manifest = delivery._manifest(manifest_raw, source)
    delivery._require_transferable_runtime_inventory(manifest)
    verified = delivery.verify_archives(application, sources, manifest_raw, source)
    expected = {delivery.PREFIX + name: digest for name, digest in manifest["files"].items()}
    expected[delivery.PREFIX + delivery.MANIFEST] = hashlib.sha256(manifest_raw).hexdigest()
    count = sum(row["entries"] for row in verified.values())
    payload = sum(row["payload_bytes"] for row in verified.values())
    # ZIP_STORED preserves bytes and permits a conservative size bound before
    # creating any output: payload plus local/central ZIP64/name overhead.
    budget = payload + sum(200 + 4 * len(name.encode("utf-8")) for name in expected) + 1024
    if (count != len(expected) or count > delivery.MAX_FILES + 1
            or payload > delivery.MAX_TOTAL or budget > MAX_ASSET):
        raise RetentionError("The complete one-download inventory exceeds its count or 2 GiB budget.")
    with ExitStack() as guard:
        readers = []
        for path, kind in ((application, "application"), (sources, "sources")):
            stream = guard.enter_context(delivery._file(delivery._absolute(path)))
            digest, size = delivery._stream(stream, lambda: False)
            if (digest, size) != (verified[kind]["sha256"], verified[kind]["bytes"]):
                raise RetentionError("A source archive changed before combination.")
            stream.seek(0)
            readers.append(guard.enter_context(zipfile.ZipFile(stream)))
        members = {}
        installer = delivery._trusted_installer()
        folded = set()
        for archive in readers:
            for info in archive.infolist():
                key = delivery._name(info.filename[len(delivery.PREFIX):], installer)
                if (not info.filename.startswith(delivery.PREFIX) or key in folded
                        or info.filename not in expected or info.is_dir()):
                    raise RetentionError("The archive union has an ambiguous or unlisted member.")
                folded.add(key)
                members[info.filename] = (archive, info)
        if set(members) != set(expected):
            raise RetentionError("The archive union is incomplete.")
        with output.open("xb") as target:
            with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_STORED) as result:
                for name in sorted(members):
                    archive, original = members[name]
                    info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
                    info.create_system = 3
                    info.external_attr = (stat.S_IFREG | 0o644) << 16
                    info.compress_type = zipfile.ZIP_STORED
                    with archive.open(original) as incoming, result.open(info, "w", force_zip64=True) as outgoing:
                        digest, size = delivery._stream(incoming, lambda: False,
                                                        destination=outgoing, limit=original.file_size)
                    if digest != expected[name] or size != original.file_size:
                        raise RetentionError("A combined member differs from its exact original payload.")
            target.flush()
            os.fsync(target.fileno())
    report = delivery._verify_archive(output, expected, lambda: False)
    report.pop("_verified_stamp")
    if report["bytes"] > MAX_ASSET:
        raise RetentionError("The final single-download ZIP exceeds the release asset limit.")
    return {"name": output.name, "source_commit": source,
            "manifest_sha256": hashlib.sha256(manifest_raw).hexdigest(), **report}

@contextmanager
def admitted_files(bundle, folder, source):
    """Reuse canonical complete-inventory and ZIP-union verification before I/O."""
    if not _sha(source):
        raise RetentionError("A full artifact source commit is required.")
    bundle, folder = delivery._absolute(bundle), delivery._absolute(folder)
    delivery._directories(folder)
    raw = delivery._read_manifest(bundle, lambda: False)
    manifest = delivery._manifest(raw, source)
    delivery._require_transferable_runtime_inventory(manifest)
    delivery._trusted_verify(bundle, manifest_bytes=raw)
    verifier = core._module("install_windows")
    proofs = {name: core._read(verifier, folder, name) for name in core.PROOFS}
    observed, binding = core._relationship(verifier, proofs[core.PROOFS[0]], proofs[core.PROOFS[1]],
                                          proofs[core.PROOFS[2]], proofs[core.PROOFS[3]], source)
    saved = verifier._decode_metadata(proofs[core.PROOFS[4]])
    if (proofs[core.PROOFS[0]] != raw or type(saved) is not dict
            or type(saved.get("schema")) is not int or type(saved.get("transferred_native_runtime")) is not bool
            or type(saved.get("core_payload_files")) is not int or type(saved.get("native_additions")) is not int
            or saved != binding):
        raise RetentionError("The exact installed-core qualification receipt does not match this payload.")
    core._verify_semantic_model(bundle, verifier, observed)
    qualification = {name: hashlib.sha256(body).hexdigest() for name, body in proofs.items()}
    tree = delivery._tree(source)
    if not _sha(tree):
        raise RetentionError("The exact artifact source tree is unavailable locally.")
    names = {
        "application": "Universal-Research-Library-Application-" + source[:12] + ".zip",
        "sources": "Universal-Research-Library-Sources-" + source[:12] + ".zip",
    }
    selected = [*names.values(), "delivery-verification.json", "START_HERE_UK.txt"]
    with ExitStack() as guard:
        streams = {name: guard.enter_context(delivery._file(folder / name)) for name in selected}
        archives = delivery.verify_archives(folder / names["application"], folder / names["sources"], raw, source)
        for kind, row in archives.items():
            row.pop("_verified_stamp")
            row.update(path=names[kind], reused=False)
        expected = {
            "schema": 1, "kind": "private-local-delivery", "source_commit": source,
            "source_tree": tree, "manifest_sha256": hashlib.sha256(raw).hexdigest(),
            "manifest_bytes": len(raw), "manifest_payload_files": len(manifest["files"]),
            "archive_prefix": delivery.PREFIX, "archives": archives,
            "instructions": delivery.INSTRUCTIONS,
            "boundaries": {
                "manifest_unchanged": True, "both_archives_required": True,
                "inventory": "Only sealed files plus the exact bundle manifest",
                "source_claim": "Matches the expected commit; upstream canonical builder verifies wheel source",
                "native_execution": "NOT_RUN", "model_inference": "NOT_RUN", "nvda": "NOT_RUN",
            },
        }
        metadata = streams["delivery-verification.json"].read(MAX_JSON + 1)
        instructions = streams["START_HERE_UK.txt"].read(64 * 1024 + 1)
        if metadata != _json(expected) or instructions != delivery._start_here(
                names["application"], json.dumps(names["sources"], ensure_ascii=False), False).encode("utf-8"):
            raise RetentionError("Delivery metadata or instructions differ from the exact verified archives.")
        assets = []
        for name, stream in streams.items():
            stream.seek(0)
            digest, size = delivery._stream(stream, lambda: False, limit=MAX_ASSET)
            if not 0 < size <= MAX_ASSET:
                raise RetentionError("A release asset must be nonempty and under 2 GiB.")
            kind = next((key for key, value in names.items() if value == name), None)
            if kind is not None and (digest != archives[kind]["sha256"] or size != archives[kind]["bytes"]):
                raise RetentionError("An archive changed after verification.")
            stream.seek(0)
            assets.append({"name": name, "stream": stream, "bytes": size, "sha256": digest,
                           "content_type": ("application/zip" if kind else
                                            "application/json" if name.endswith(".json") else "text/plain")})
        combined_name = "Resonance-Windows-" + source[:12] + ".zip"
        combined = combine_union(folder / names["application"], folder / names["sources"],
                                 raw, source, folder / combined_name)
        stream = guard.enter_context(delivery._file(folder / combined_name))
        digest, size = delivery._stream(stream, lambda: False, limit=MAX_ASSET)
        if (digest, size) != (combined["sha256"], combined["bytes"]):
            raise RetentionError("The single-download ZIP changed after its complete member verification.")
        stream.seek(0)
        assets.insert(0, {"name": combined_name, "stream": stream, "bytes": size,
                          "sha256": digest, "content_type": "application/zip"})
        yield assets, expected, qualification, combined
        if any(core._read(verifier, folder, name) != body for name, body in proofs.items()):
            raise RetentionError("The installed qualification receipts changed during retention.")
        if delivery._read_manifest(bundle, lambda: False) != raw:
            raise RetentionError("The core manifest changed during retention.")


def checked_url(value):
    parsed = urllib.parse.urlsplit(value)
    prefix = "/repos/" + REPOSITORY
    if (parsed.scheme != "https" or parsed.hostname not in {"api.github.com", "uploads.github.com"}
            or parsed.netloc != parsed.hostname or parsed.username or parsed.password or parsed.fragment
            or not (parsed.path == prefix or parsed.path.startswith(prefix + "/"))
            or "%" in parsed.path or "\\" in parsed.path or "/../" in parsed.path):
        raise RetentionError("The authenticated endpoint is outside the exact GitHub repository.")
    return value


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, new_url):
        raise RetentionError("Authenticated GitHub redirects are not permitted.")


class GitHub:
    def __init__(self, token):
        if not token or len(token) > 4096 or "\r" in token or "\n" in token:
            raise RetentionError("The step-scoped GitHub token is unavailable.")
        self.token = token
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.load_default_certs()
        self.opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}), NoRedirect(),
            urllib.request.HTTPSHandler(context=context))

    def request(self, method, url, *, payload=None, stream=None, size=None, content_type=None, missing=False):
        checked_url(url)
        if method not in {"GET", "POST"} or (payload is not None and stream is not None):
            raise RetentionError("Only draft creation, asset upload and readback are permitted.")
        data = _json(payload) if payload is not None else stream
        headers = {"Accept": "application/vnd.github+json",
                   "Authorization": "Bearer " + self.token,
                   "User-Agent": "Resonance-owner-draft-retention/1",
                   "X-GitHub-Api-Version": "2026-03-10"}
        if data is not None:
            headers["Content-Type"] = content_type or "application/json"
            headers["Content-Length"] = str(len(data) if isinstance(data, bytes) else size)
        request = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with self.opener.open(request, timeout=300) as response:
                if response.geturl() != url or response.status != (201 if method == "POST" else 200):
                    raise RetentionError("Unexpected authenticated GitHub response.")
                raw = response.read(MAX_JSON + 1)
        except urllib.error.HTTPError as error:
            status = error.code
            error.close()
            if missing and status == 404:
                return None
            raise RetentionError("GitHub draft retention failed with HTTP " + str(status) + ".") from None
        except urllib.error.URLError:
            raise RetentionError("The authenticated GitHub transport failed.") from None
        if len(raw) > MAX_JSON:
            raise RetentionError("GitHub metadata exceeds its byte limit.")
        return json.loads(raw, object_pairs_hook=_unique)


def _draft(value, *, tag, base, release_id=None):
    if (type(value) is not dict or type(value.get("id")) is not int or value["id"] <= 0
            or (release_id is not None and value["id"] != release_id)
            or value.get("draft") is not True or value.get("published_at") is not None
            or value.get("tag_name") != tag or value.get("target_commitish") != base
            or type(value.get("assets")) is not list):
        raise RetentionError("The artifact container is not the exact unpublished draft.")
    expected = UPLOADS + "/releases/" + str(value["id"]) + "/assets{?name,label}"
    if value.get("upload_url") != expected:
        raise RetentionError("The draft upload endpoint differs from its exact repository and ID.")
    page = urllib.parse.urlsplit(value.get("html_url", ""))
    if (page.scheme != "https" or page.netloc != "github.com" or page.query or page.fragment
            or not page.path.startswith("/" + REPOSITORY + "/releases/")):
        raise RetentionError("The owner draft page is outside the exact repository.")
    return value


def _asset(value, expected):
    if (type(value) is not dict or type(value.get("id")) is not int or value["id"] <= 0
            or value.get("name") != expected["name"] or value.get("state") != "uploaded"
            or type(value.get("size")) is not int or value["size"] != expected["bytes"]
            or value.get("digest") != "sha256:" + expected["sha256"]):
        raise RetentionError("The server asset size or SHA-256 differs from the admitted local file.")
    return {"id": value["id"], "name": expected["name"], "bytes": expected["bytes"],
            "sha256": expected["sha256"]}


def retain(bundle, folder, source, run_id, attempt, client, *, repository=REPOSITORY):
    if repository != REPOSITORY:
        raise RetentionError("Draft retention is restricted to the exact owner repository.")
    if any(re.fullmatch("[1-9][0-9]{0,19}", str(value)) is None for value in (run_id, attempt)):
        raise RetentionError("A unique positive workflow run and attempt are required.")
    tag = "resonance-owner-delivery-" + str(run_id) + "-" + str(attempt)
    with admitted_files(bundle, folder, source) as (assets, verified, qualification, combined):
        # The tag contains no candidate workflows. Read the default branch HEAD
        # explicitly and keep its identity separate from the qualified assets.
        repo = client.request("GET", API)
        branch = repo.get("default_branch") if type(repo) is dict else None
        if (type(repo) is not dict or repo.get("full_name") != REPOSITORY or type(branch) is not str
                or not re.fullmatch("[A-Za-z0-9_.-]{1,200}", branch) or branch in {".", ".."}):
            raise RetentionError("The repository default branch could not be admitted.")
        head = client.request("GET", API + "/commits/" + branch)
        base = head.get("sha") if type(head) is dict else None
        if not _sha(base):
            raise RetentionError("The container default-branch commit is invalid.")
        if client.request("GET", API + "/git/ref/tags/" + tag, missing=True) is not None:
            raise RetentionError("The unique container tag already exists; it will not be replaced.")
        body = (
            "Owner-only artifact container; keep this release as a draft.\n\n"
            "artifact_source_commit: " + source + "\n"
            "artifact_source_tree: " + verified["source_tree"] + "\n"
            "container_base_commit: " + base + "\n"
            "core_installation_binding_sha256: " + qualification["core-installation-binding.json"] + "\n\n"
            "The tag records the repository default-branch HEAD, not the qualified artifact source.\n"
            "GitHub-generated Source code archives do not represent this candidate. "
            "Download " + combined["name"] + " and extract it once. "
            "Open Universal-Research-Library/SetupLocalNative.cmd, confirm YES, then use the Resonance Start-menu shortcut. "
            "The original Application ZIP, Sources ZIP, delivery-verification.json and START_HERE_UK.txt "
            "are also retained for the original two-archive route.\n"
            "The two ZIPs passed the complete manifest and transfer-inventory checks. "
            "The workflow retained them only after its installed semantic/OCR, speech and NVDA gates.\n"
        )
        record = client.request("POST", API + "/releases", payload={
            "tag_name": tag, "target_commitish": base, "name": "Resonance owner delivery " + source[:12],
            "body": body, "draft": True, "prerelease": True, "make_latest": "false",
            "generate_release_notes": False,
        })
        record = _draft(record, tag=tag, base=base)
        if record["assets"]:
            raise RetentionError("A newly created draft must not contain existing assets.")
        identity = record["id"]
        endpoint = API + "/releases/" + str(identity)
        uploaded = []
        for asset in assets:
            _draft(client.request("GET", endpoint), tag=tag, base=base, release_id=identity)
            asset["stream"].seek(0)
            url = record["upload_url"].removesuffix("{?name,label}") + "?" + urllib.parse.urlencode({"name": asset["name"]})
            observed = client.request("POST", url, stream=asset["stream"], size=asset["bytes"],
                                      content_type=asset["content_type"])
            uploaded.append(_asset(observed, asset))
        final = _draft(client.request("GET", endpoint), tag=tag, base=base, release_id=identity)
        remote = final["assets"]
        if (len(remote) != len(assets) or len({row.get("name") for row in remote}) != len(assets)
                or {row.get("name") for row in remote} != {row["name"] for row in assets}):
            raise RetentionError("The final draft asset inventory differs from the five approved files.")
        by_name = {row["name"]: row for row in remote}
        retained = [_asset(by_name[row["name"]], row) for row in assets]
        if retained != uploaded:
            raise RetentionError("The uploaded asset identities changed during final readback.")
    return {"schema": "res14-owner-draft-retention/1", "status": "DRAFT_RETAINED", "draft": True,
            "artifact_source_commit": source, "artifact_source_tree": verified["source_tree"],
            "container_base_commit": base, "container_default_branch": branch,
            "qualification_sha256": qualification, "combined_archive": combined,
            "single_download_asset": combined["name"],
            "release_id": identity, "tag_name": tag, "owner_url": final["html_url"], "assets": retained,
            "generated_source_archives_are_candidate": False}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--delivery", type=Path, required=True)
    parser.add_argument("--source-commit", required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if (os.environ.get("GITHUB_ACTIONS") != "true"
                or os.environ.get("GITHUB_EVENT_NAME") not in {"push", "workflow_dispatch"}
                or os.environ.get("GITHUB_REPOSITORY") != REPOSITORY
                or os.environ.get("GITHUB_SHA") != args.source_commit):
            raise RetentionError("Use the exact owner workflow and its checked-out source commit.")
        # Do not pass the step token to the canonical local Git provenance read.
        client = GitHub(os.environ.pop("GITHUB_TOKEN", ""))
        result = retain(args.bundle, args.delivery, args.source_commit,
                        os.environ.get("GITHUB_RUN_ID", ""), os.environ.get("GITHUB_RUN_ATTEMPT", ""),
                        client, repository=os.environ["GITHUB_REPOSITORY"])
        with args.report.open("xb") as output:
            output.write(_json(result))
        print(json.dumps(result, sort_keys=True), flush=True)
        return 0
    except Exception as error:
        print(json.dumps({"status": "FAIL", "error_type": type(error).__name__,
                          "reason": str(error) if isinstance(error, RetentionError)
                          else "Input admission or transport failed."}), file=sys.stderr, flush=True)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
