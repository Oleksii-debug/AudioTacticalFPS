"""Retain the three accepted owner files in a draft release without rebuilding them."""
from __future__ import annotations

import argparse
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import ssl
import sys
import time
from urllib.parse import quote, urlencode, urljoin, urlsplit

REPOSITORY = "Oleksii-debug/AudioTacticalFPS"
REPOSITORY_ID = 1341777614
API = "https://api.github.com"
PREFIX = "/repos/" + REPOSITORY
WORKFLOW_PATH = ".github/workflows/resonance-retain-owner-release.yml"
SCRIPT_PATH = "carr-library/scripts/retain_owner_release.py"
PREFLIGHT_BRANCH = "resonance/release-preflight-e56-20261204"
PUBLISH_BRANCH = "resonance/release-publish-e56-20261204"
TAG = "resonance-v0.2.0.dev3-e56b7926ee5c"
RELEASE_NAME = "Resonance 0.2.0.dev3 - Windows x64"
OWNER = {
    "run": 47261873316,
    "source": "e56b7926ee5c88a72066a96650868f100a14afbd",
    "tree": "e97f338c3d839aae660617f9528cbf910782077b",
    "branch": "resonance/owner-delivery-20261203",
    "workflow_id": 438995974,
    "workflow_path": ".github/workflows/resonance-owner-install.yml",
    "workflow_blob": "167264bec72708b653c76758b1ca2bfae9fc2fd8",
    "jobs": {144803025494: "Windows x64 / real owner setup and transferred base"},
}
CARR = {
    "run": 47386082267,
    "source": "43f0305b5c38ac38a56a29ef33a8d68e886538eb",
    "tree": "670ad581867e27b8476e3a69df6734c7dd5b8bad",
    "branch": "resonance/full-qualification-20261203",
    "workflow_id": 431790676,
    "workflow_path": ".github/workflows/carr-windows.yml",
    "workflow_blob": "88854f3a8d3d7580416c57b9a09dd2c32156723e",
    "jobs": {
        145226660285: "Windows x64 / native commands and draft recovery",
        145226660507: "Linux / portable shared state and process boundaries",
        145226659858: "Windows x64 / CPython 3.11 / integrated desktop",
    },
}
FILES = (
    {"id": 15808002833, "name": "Resonance-Windows-e56b7926ee5c.zip",
     "bytes": 676686901, "sha256": "943944bb5d4ae04d9b7e5039dec73e0d9f390e11453e3d758862f8c7248b9e94",
     "content_type": "application/zip"},
    {"id": 15808027692, "name": "START_HERE_UK.txt",
     "bytes": 1479, "sha256": "e0a6ffd9a88e5de5682e8d76c49f4f4dd6cc95971dfc793af8ca809c42a232ae",
     "content_type": "text/plain"},
    {"id": 15807843217, "name": "delivery-verification.json",
     "bytes": 1172, "sha256": "39ead779b69ada5209cce6b7f77398a0ca2cfe1b9f92643739d3ab63ffaf556c",
     "content_type": "application/json"},
)
RELEASE_BODY = (
    "Resonance 0.2.0.dev3 для Windows x64.\n\n"
    "Завантажте повний ZIP і START_HERE_UK.txt. Розпакуйте ZIP цілком у нову "
    "папку, відкрийте Universal-Research-Library, запустіть Setup.cmd, "
    "потім ResearchLibrary.exe. delivery-verification.json містить "
    "походження комплекту й контрольну суму.\n\n"
    "Усі три файли збережено без перепакування з успішного owner run "
    "47261873316, source e56b7926ee5c88a72066a96650868f100a14afbd, "
    "tree e97f338c3d839aae660617f9528cbf910782077b.\n"
    "Обов'язкова повна перевірка: CARR run 47386082267, "
    "source 43f0305b5c38ac38a56a29ef33a8d68e886538eb.\n\n"
    "Owner перевірив установлення, нативні Windows-функції та дослідницьку "
    "навігацію NVDA EN/UK з фактично згенерованим текстом. У цьому "
    "дослідницькому NVDA-тесті синтез звуку не виконувався. Додаткові "
    "модельні комплекти й окрема приватна кваліфікація сюди не входять.\n\n"
    "SHA256:\n" + "".join(item["sha256"] + "  " + item["name"] + "\n" for item in FILES)
)
JSON_LIMIT = 2 * 1024 * 1024
BLOCK = 1024 * 1024
TOTAL_SECONDS = 25 * 60
FILE_SECONDS = 15 * 60


class Failure(RuntimeError):
    """A safe, bounded failure message that contains no credentials or signed URL."""


def require(condition, message):
    if not condition:
        raise Failure(message)


def now():
    return time.monotonic()


class Client:
    def __init__(self, token, mode, report):
        self.token = token
        self.mode = mode
        self.report = report
        self.deadline = now() + TOTAL_SECONDS
        self.mutations_admitted = False

    def remaining(self, deadline=None):
        remaining = min(self.deadline, deadline or self.deadline) - now()
        require(remaining > 0, "Overall or transfer deadline exceeded")
        return min(60.0, remaining)

    def connect(self, url, *, authorized, deadline=None):
        parts = urlsplit(url)
        require(parts.scheme == "https" and parts.hostname and
                parts.port in (None, 443) and not parts.username and
                not parts.password and not parts.fragment, "Unsafe transport URL")
        host = parts.hostname.lower()
        if authorized:
            require(host in ("api.github.com", "uploads.github.com") and
                    parts.path.startswith(PREFIX + "/"), "Authorization origin mismatch")
        else:
            require(host in ("api.github.com", "github.com", "objects.githubusercontent.com") or
                    host.endswith(".githubusercontent.com") or
                    host.endswith(".blob.core.windows.net"), "Unexpected artifact redirect host")
        connection = http.client.HTTPSConnection(
            host, timeout=self.remaining(deadline), context=ssl.create_default_context())
        target = parts.path or "/"
        if parts.query:
            target += "?" + parts.query
        headers = {"User-Agent": "Resonance-owner-release-retention",
                   "Accept-Encoding": "identity"}
        if authorized:
            headers["Authorization"] = "Bearer " + self.token
            headers["X-GitHub-Api-Version"] = "2022-11-28"
        return connection, target, headers

    def api(self, path, *, method="GET", payload=None, absent=False):
        require(path.startswith(PREFIX + "/"), "Repository API scope mismatch")
        if method != "GET":
            require(method == "POST" and path == PREFIX + "/releases" and
                    self.mode == "publish" and self.mutations_admitted,
                    "Release mutation is not admitted")
        connection, target, headers = self.connect(API + path, authorized=True)
        headers["Accept"] = "application/vnd.github+json"
        data = None
        if payload is not None:
            data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        try:
            connection.request(method, target, body=data, headers=headers)
            response = connection.getresponse()
            raw = response.read(JSON_LIMIT + 1)
            require(len(raw) <= JSON_LIMIT, "API JSON exceeded limit")
            status = response.status
        except Failure:
            raise
        except Exception as error:
            raise Failure("GitHub API transport failed: " + type(error).__name__) from None
        finally:
            connection.close()
        if absent and status == 404:
            return None
        if status not in ((200,) if method == "GET" else (201,)):
            try:
                detail = json.loads(raw)
                message = str(detail.get("message", ""))[:2000].replace(self.token, "[redacted]")
                message = re.sub(r"https?://\S+", "[URL omitted]", message)
            except (ValueError, TypeError):
                message = "Non-JSON error response"
            self.report.setdefault("api_errors", []).append({
                "method": method, "path": path.split("?")[0],
                "status": status, "message": message})
            raise Failure("GitHub API rejected " + method + " with HTTP " + str(status))
        try:
            return json.loads(raw)
        except (ValueError, UnicodeError):
            raise Failure("GitHub API returned invalid JSON") from None

    def download(self, item, directory):
        url = API + PREFIX + "/actions/artifacts/" + str(item["id"]) + "/zip"
        authorized = True
        deadline = now() + FILE_SECONDS
        destination = directory / item["name"]
        temporary = directory / (item["name"] + ".part")
        for _ in range(6):
            connection, target, headers = self.connect(
                url, authorized=authorized, deadline=deadline)
            headers["Accept"] = "application/vnd.github+json" if urlsplit(url).hostname.lower() == "api.github.com" else "application/octet-stream"
            try:
                connection.request("GET", target, headers=headers)
                response = connection.getresponse()
                if response.status in (301, 302, 303, 307, 308):
                    location = response.getheader("Location")
                    require(isinstance(location, str) and len(location) <= 16384,
                            "Artifact redirect is absent or oversized")
                    next_url = urljoin(url, location)
                    if urlsplit(next_url).netloc.lower() != urlsplit(url).netloc.lower():
                        authorized = False
                    url = next_url
                    continue
                require(response.status == 200,
                        "Artifact download HTTP " + str(response.status))
                length = response.getheader("Content-Length")
                require(length is None or length == str(item["bytes"]),
                        "Artifact response length differs from original")
                require(response.getheader("Content-Encoding") in (None, "identity"),
                        "Artifact response encoding would change original bytes")
                digest = hashlib.sha256()
                count = 0
                with temporary.open("xb") as output:
                    while True:
                        self.remaining(deadline)
                        chunk = response.read(min(BLOCK, item["bytes"] - count + 1))
                        if not chunk:
                            break
                        count += len(chunk)
                        require(count <= item["bytes"], "Artifact exceeds exact original size")
                        digest.update(chunk)
                        output.write(chunk)
                    output.flush()
                    os.fsync(output.fileno())
                self.remaining(deadline)
                require(count == item["bytes"] and digest.hexdigest() == item["sha256"],
                        "Artifact original size or SHA256 mismatch")
                require(not destination.exists(), "Refusing to replace a local original")
                temporary.rename(destination)
                return {"id": item["id"], "name": item["name"], "bytes": count,
                        "sha256": digest.hexdigest(), "raw_original": True}
            except Failure:
                raise
            except Exception as error:
                raise Failure("Artifact transfer failed: " + type(error).__name__) from None
            finally:
                connection.close()
        raise Failure("Artifact redirect count exceeded")

    def upload(self, release_id, item, directory):
        require(self.mode == "publish" and self.mutations_admitted,
                "Asset upload is not admitted")
        url = "https://uploads.github.com" + PREFIX + "/releases/" + str(release_id)
        url += "/assets?" + urlencode({"name": item["name"]})
        deadline = now() + FILE_SECONDS
        connection, target, headers = self.connect(url, authorized=True, deadline=deadline)
        headers.update({"Content-Type": item["content_type"],
                        "Content-Length": str(item["bytes"]),
                        "Accept": "application/vnd.github+json"})
        digest = hashlib.sha256()
        count = 0
        self.report.setdefault("mutation_attempts", []).append(
            {"operation": "upload_asset", "release_id": release_id, "name": item["name"]})
        try:
            with (directory / item["name"]).open("rb") as source:
                require(os.fstat(source.fileno()).st_size == item["bytes"],
                        "Local original changed before upload")
                connection.putrequest("POST", target, skip_accept_encoding=True)
                for key, value in headers.items():
                    connection.putheader(key, value)
                connection.endheaders()
                while True:
                    self.remaining(deadline)
                    chunk = source.read(BLOCK)
                    if not chunk:
                        break
                    count += len(chunk)
                    require(count <= item["bytes"], "Local upload exceeds original size")
                    digest.update(chunk)
                    connection.send(chunk)
                require(count == item["bytes"] and digest.hexdigest() == item["sha256"],
                        "Local original changed during upload")
                response = connection.getresponse()
                raw = response.read(JSON_LIMIT + 1)
                require(len(raw) <= JSON_LIMIT, "Upload response exceeded JSON limit")
                if response.status != 201:
                    try:
                        message = str(json.loads(raw).get("message", ""))[:2000]
                        message = message.replace(self.token, "[redacted]")
                        message = re.sub(r"https?://\S+", "[URL omitted]", message)
                    except (ValueError, TypeError):
                        message = "Non-JSON error response"
                    self.report.setdefault("api_errors", []).append({
                        "method": "POST", "operation": "upload_asset", "name": item["name"],
                        "status": response.status, "message": message})
                    raise Failure("Asset upload HTTP " + str(response.status) +
                                  "; partial draft retained")
                result = json.loads(raw)
                require(isinstance(result.get("id"), int), "Upload asset ID absent")
                return result["id"]
        except Failure:
            raise
        except Exception as error:
            raise Failure("Asset upload failed; partial draft retained: " +
                          type(error).__name__) from None
        finally:
            connection.close()


def verify_run(client, expected):
    run = client.api(PREFIX + "/actions/runs/" + str(expected["run"]))
    for key, value in (("id", expected["run"]), ("head_sha", expected["source"]),
                       ("head_branch", expected["branch"]), ("run_attempt", 1),
                       ("event", "push"), ("workflow_id", expected["workflow_id"]),
                       ("path", expected["workflow_path"]), ("status", "completed"),
                       ("conclusion", "success")):
        require(run.get(key) == value, "Required run identity/outcome differs: " + key)
    for key in ("repository", "head_repository"):
        require(run.get(key, {}).get("id") == REPOSITORY_ID and
                run[key].get("full_name") == REPOSITORY and
                run[key].get("private") is False, "Required run repository mismatch")
    commit = client.api(PREFIX + "/git/commits/" + expected["source"])
    require(commit.get("sha") == expected["source"] and
            commit.get("tree", {}).get("sha") == expected["tree"], "Source tree mismatch")
    workflow = client.api(PREFIX + "/contents/" + expected["workflow_path"] +
                          "?ref=" + expected["source"])
    require(workflow.get("sha") == expected["workflow_blob"], "Required workflow blob mismatch")
    data = client.api(PREFIX + "/actions/runs/" + str(expected["run"]) +
                      "/attempts/1/jobs?per_page=100")
    jobs = data.get("jobs", [])
    require(data.get("total_count") == len(expected["jobs"]) == len(jobs),
            "Required run job inventory differs")
    require({job.get("id"): job.get("name") for job in jobs} == expected["jobs"],
            "Required run exact job IDs/names differ")
    for job in jobs:
        require(job.get("run_id") == expected["run"] and
                job.get("status") == "completed" and job.get("conclusion") == "success" and
                job.get("head_sha") == expected["source"] and job.get("run_attempt") == 1 and
                job.get("steps"), "Required job has not succeeded")
    return {"id": expected["run"], "source": expected["source"], "tree": expected["tree"],
            "workflow_blob": expected["workflow_blob"], "attempt": 1,
            "conclusion": "success", "jobs": expected["jobs"]}


def verify_artifact(client, item):
    artifact = client.api(PREFIX + "/actions/artifacts/" + str(item["id"]))
    require(artifact.get("id") == item["id"] and artifact.get("name") == item["name"] and
            artifact.get("size_in_bytes") == item["bytes"] and
            artifact.get("digest") == "sha256:" + item["sha256"] and
            artifact.get("expired") is False, "Original artifact metadata mismatch")
    run = artifact.get("workflow_run", {})
    require(run.get("id") == OWNER["run"] and run.get("head_sha") == OWNER["source"] and
            run.get("head_branch") == OWNER["branch"] and
            run.get("repository_id") == REPOSITORY_ID and
            run.get("head_repository_id") == REPOSITORY_ID,
            "Original artifact producer mismatch")
    return {"id": item["id"], "name": item["name"], "bytes": item["bytes"],
            "sha256": item["sha256"], "expires_at": artifact.get("expires_at")}


def verify_tag(client):
    reference = client.api(PREFIX + "/git/ref/tags/" + quote(TAG, safe=""), absent=True)
    if reference is None:
        return {"exists": False, "tag": TAG}
    require(reference.get("ref") == "refs/tags/" + TAG, "Tag reference mismatch")
    obj = reference.get("object", {})
    for _ in range(5):
        if obj.get("type") == "commit":
            require(obj.get("sha") == OWNER["source"], "Existing tag points to another source")
            return {"exists": True, "tag": TAG, "source": obj["sha"]}
        require(obj.get("type") == "tag" and re.fullmatch(r"[0-9a-f]{40}", obj.get("sha", "")),
                "Unexpected existing tag object")
        obj = client.api(PREFIX + "/git/tags/" + obj["sha"]).get("object", {})
    raise Failure("Existing tag nesting exceeds limit")


def verify_asset(asset, item):
    require(asset.get("name") == item["name"] and asset.get("size") == item["bytes"] and
            asset.get("digest") == "sha256:" + item["sha256"] and
            asset.get("state") == "uploaded" and isinstance(asset.get("id"), int),
            "Release asset differs from exact original: " + item["name"])
    return {"id": asset["id"], "name": item["name"], "bytes": item["bytes"],
            "sha256": item["sha256"], "state": "uploaded",
            "browser_download_url": asset.get("browser_download_url")}


def verify_release(client, release):
    require(release.get("tag_name") == TAG and release.get("target_commitish") == OWNER["source"] and
            release.get("name") == RELEASE_NAME and release.get("body") == RELEASE_BODY and
            release.get("draft") is True and release.get("prerelease") is True and
            isinstance(release.get("id"), int), "Existing draft identity/scope differs")
    assets = client.api(PREFIX + "/releases/" + str(release["id"]) + "/assets?per_page=100")
    require(isinstance(assets, list) and len(assets) <= len(FILES), "Unexpected release assets")
    by_name = {asset.get("name"): asset for asset in assets}
    require(len(by_name) == len(assets) and set(by_name) <= {item["name"] for item in FILES},
            "Unknown or duplicate draft assets")
    for item in FILES:
        if item["name"] in by_name:
            verify_asset(by_name[item["name"]], item)
    return by_name


def find_release(client):
    found = []
    for page in range(1, 4):
        releases = client.api(PREFIX + "/releases?per_page=100&page=" + str(page))
        require(isinstance(releases, list), "Release listing shape differs")
        found.extend(release for release in releases if release.get("tag_name") == TAG)
        if len(releases) < 100:
            break
    else:
        raise Failure("Release listing exceeds bounded inventory")
    require(len(found) <= 1, "Duplicate releases for fixed tag")
    return found[0] if found else None


def verify_context(client, mode):
    expected_branch = PREFLIGHT_BRANCH if mode == "preflight" else PUBLISH_BRANCH
    sha = os.environ.get("GITHUB_SHA", "")
    require(os.environ.get("GITHUB_REPOSITORY") == REPOSITORY and
            os.environ.get("GITHUB_EVENT_NAME") == "push" and
            os.environ.get("GITHUB_REF") == "refs/heads/" + expected_branch and
            os.environ.get("GITHUB_RUN_ATTEMPT") == "1" and
            re.fullmatch(r"[0-9a-f]{40}", sha), "Publisher execution context mismatch")
    run_id = os.environ.get("GITHUB_RUN_ID", "")
    require(run_id.isdecimal(), "Publisher run ID missing")
    run = client.api(PREFIX + "/actions/runs/" + run_id)
    require(run.get("head_sha") == sha and run.get("head_branch") == expected_branch and
            run.get("path") == WORKFLOW_PATH and run.get("event") == "push" and
            run.get("run_attempt") == 1 and
            run.get("repository", {}).get("id") == REPOSITORY_ID and
            run.get("head_repository", {}).get("id") == REPOSITORY_ID,
            "Publisher actual run identity mismatch")
    root = Path(__file__).resolve().parents[2]
    sources = {}
    for path in (SCRIPT_PATH, WORKFLOW_PATH):
        raw = (root / path).read_bytes()
        blob = hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()
        remote = client.api(PREFIX + "/contents/" + path + "?ref=" + sha)
        require(remote.get("sha") == blob, "Checked-out publisher source mismatch")
        sources[path] = {"blob": blob, "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
    return run, {"commit": sha, "run_id": int(run_id), "attempt": 1,
                 "branch": expected_branch, "source_files": sources}


def verify_prior_preflight(client, current):
    query = urlencode({"head_sha": current["head_sha"], "branch": PREFLIGHT_BRANCH,
                       "event": "push", "per_page": 100})
    data = client.api(PREFIX + "/actions/workflows/" + str(current["workflow_id"]) +
                      "/runs?" + query)
    runs = data.get("workflow_runs", [])
    require(data.get("total_count", 101) <= 100, "Preflight run inventory exceeds bound")
    candidates = [run for run in runs if run.get("status") == "completed" and
                  run.get("conclusion") == "success" and run.get("run_attempt") == 1 and
                  run.get("head_sha") == current["head_sha"] and
                  run.get("head_branch") == PREFLIGHT_BRANCH and run.get("event") == "push" and
                  run.get("workflow_id") == current["workflow_id"] and
                  run.get("path") == WORKFLOW_PATH and
                  run.get("head_repository", {}).get("id") == REPOSITORY_ID and
                  run.get("id") != current["id"]]
    require(candidates, "No successful actual preflight on this exact publisher commit")
    previous = max(candidates, key=lambda run: run["id"])
    data = client.api(PREFIX + "/actions/runs/" + str(previous["id"]) +
                      "/attempts/1/jobs?per_page=100")
    jobs = data.get("jobs", [])
    require(data.get("total_count") == len(jobs) == 2, "Preflight job inventory differs")
    require({job.get("name"): (job.get("status"), job.get("conclusion")) for job in jobs} == {
        "Preflight original owner files": ("completed", "success"),
        "Create draft with original owner files": ("completed", "skipped")},
        "Actual preflight jobs did not pass the read-only branch")
    return {"run_id": previous["id"], "commit": previous["head_sha"], "conclusion": "success"}


def perform(client, mode, directory, report):
    current, report["publisher"] = verify_context(client, mode)
    report["owner"] = verify_run(client, OWNER)
    report["full_carr"] = verify_run(client, CARR)
    report["tag"] = verify_tag(client)
    release = find_release(client)
    existing = verify_release(client, release) if release is not None else {}
    report["existing_release_id"] = release["id"] if release else None
    if mode == "publish":
        report["preflight"] = verify_prior_preflight(client, current)
    report["artifacts"] = [verify_artifact(client, item) for item in FILES]
    report["downloads"] = []
    for item in FILES:
        report["downloads"].append(client.download(item, directory))
    verification = json.loads((directory / "delivery-verification.json").read_bytes())
    require(verification.get("source_commit") == OWNER["source"] and
            verification.get("source_tree") == OWNER["tree"] and
            verification.get("archives", {}).get("complete", {}).get("sha256") == FILES[0]["sha256"] and
            verification["archives"]["complete"].get("bytes") == FILES[0]["bytes"],
            "Original delivery receipt source/archive mismatch")
    if mode == "preflight":
        report["result"] = "PREFLIGHT_PASS"
        report["mutations"] = "NONE"
        return
    # Re-read both actual outcomes, tag, draft and artifacts immediately before mutations.
    verify_run(client, OWNER)
    verify_run(client, CARR)
    verify_tag(client)
    for item in FILES:
        verify_artifact(client, item)
    release = find_release(client)
    existing = verify_release(client, release) if release is not None else {}
    client.mutations_admitted = True
    if release is None:
        report.setdefault("mutation_attempts", []).append({"operation": "create_draft", "tag": TAG})
        release = client.api(PREFIX + "/releases", method="POST", payload={
            "tag_name": TAG, "target_commitish": OWNER["source"], "name": RELEASE_NAME,
            "body": RELEASE_BODY, "draft": True, "prerelease": True,
            "generate_release_notes": False, "make_latest": "false"})
        report["created_release_id"] = release.get("id")
        existing = verify_release(client, release)
    release_id = release["id"]
    report["release_id"] = release_id
    report["assets"] = []
    for item in FILES:
        if item["name"] in existing:
            asset_id = existing[item["name"]]["id"]
        else:
            asset_id = client.upload(release_id, item, directory)
        # The upload endpoint normally returns a digest immediately; allow finite metadata settlement.
        for attempt in range(7):
            asset = client.api(PREFIX + "/releases/assets/" + str(asset_id))
            if asset.get("digest") or attempt == 6:
                break
            client.remaining()
            time.sleep(5)
        report["assets"].append(verify_asset(asset, item))
    final = client.api(PREFIX + "/releases/" + str(release_id))
    require(len(verify_release(client, final)) == len(FILES), "Final draft file set is incomplete")
    verify_tag(client)
    report.update({"result": "DRAFT_READY", "draft": True, "prerelease": True,
                   "release_url": final.get("html_url"), "originals_unchanged": True})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("preflight", "publish"))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    report = {"schema": 1, "mode": args.mode, "tag": TAG, "version": "0.2.0.dev3",
              "result": "FAIL", "release_mutation_admitted": False}
    status = 1
    client = None
    try:
        token = os.environ.get("GITHUB_TOKEN", "")
        require(token and "\r" not in token and "\n" not in token, "GitHub token missing")
        client = Client(token, args.mode, report)
        perform(client, args.mode, args.output, report)
        status = 0
    except Failure as error:
        report["error"] = str(error)
    except BaseException as error:
        report["error"] = "Publisher stopped: " + type(error).__name__
    finally:
        report["release_mutation_admitted"] = bool(client and client.mutations_admitted)
        receipt = args.output / "release-retention.json"
        receipt.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(report, ensure_ascii=True, sort_keys=True))
    return status


if __name__ == "__main__":
    sys.exit(main())
