"""Publish only the exact qualified first-party Resonance online installer.

No runtime bundle, supplemental native DLL, OCR binary, model or private log is
uploaded. The source-defined default stores the four assets on a fresh repository
content branch. Explicit --delivery-mode github-release selects the separate
strict Release publisher. No mode is attempted as a fallback after another mode
fails. Existing refs/files/releases/assets are never replaced. New Releases
remain drafts until every uploaded asset has the expected server hash.
Authentication is read from the named environment variable and never printed.

GitHub REST references (API 2026-03-10):
https://docs.github.com/en/rest/releases/releases#create-a-release
https://docs.github.com/en/rest/releases/assets#upload-a-release-asset
https://docs.github.com/en/rest/git/refs#create-a-reference
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import resonance_product as product

REPOSITORY = "Oleksii-debug/AudioTacticalFPS"
API = "https://api.github.com"
API_VERSION = "2026-03-10"
# Trusted source policy, selected before API access; never infer a permission fallback.
DEFAULT_DELIVERY_MODE = "repository-content"
MAX_JSON = 8 * 1024 * 1024
MAX_ASSET = 128 * 1024 * 1024
SOCKET_SECONDS = 30
READ_SECONDS = 300
PUBLIC_READ_ATTEMPTS = 5
PUBLIC_PROPAGATION_SECONDS = 30
PUBLIC_RETRY_DELAYS = (2, 4, 8, 8)
SMALL_KIT_FILES = {
    "Install.cmd", "online_setup.py", "START_HERE_UK.txt",
    "support/prepare_windows_ocr.py", "support/windows-ocr.lock.json",
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def snapshot(path, expected=None, *, maximum=MAX_ASSET):
    online = product.common.module("online_setup")
    with online._reader(path, maximum) as (stream, size):
        data = stream.read(size + 1)
    require(len(data) == size, "Publication input changed while reading.")
    digest = hashlib.sha256(data).hexdigest()
    if expected is not None:
        require(size == expected["size"] and digest == expected["sha256"],
                "Publication input differs from its qualified bytes: " + path.name)
    return data


def prepare(online_delivery, evidence, commit):
    """Complete every local identity and transfer check before any API mutation."""
    require(type(commit) is str and re.fullmatch("[0-9a-f]{40}", commit), "Use the full tested Git commit.")
    product.common.source(commit)
    raw, manifest, receipt_raw = product.qualified_manifest(evidence, commit)
    verifier = product.common.module("install_windows")
    receipt = verifier._decode_metadata(receipt_raw)
    archive_record = receipt.get("online_installer_archive")
    archive_name = "Resonance-Windows-Online-Setup-" + commit[:12] + ".zip"
    require(type(archive_record) is dict and archive_record.get("name") == archive_name
            and type(archive_record.get("bytes")) is int and 0 < archive_record["bytes"] <= MAX_ASSET
            and type(archive_record.get("sha256")) is str
            and re.fullmatch("[0-9a-f]{64}", archive_record["sha256"]),
            "Qualification does not bind the exact online installer ZIP.")
    online = product.common.module("online_setup")
    builder = product.common.module("build_online_setup")
    delivery = product.common.module("create_delivery")
    kit_root = online_delivery / "extracted" / "Universal-Research-Library"
    kit = online.verify_kit(kit_root)
    kit_raw, kit_manifest, _ = online._profile(kit, verifier, kit_root / "payload")
    require(kit_raw == raw and kit_manifest == manifest and kit["source_commit"] == commit,
            "The extracted kit differs from the qualified core.")
    # Independently reapply the transfer partition; never trust a summary flag.
    for name in kit["files"]:
        data = snapshot(kit_root / name, kit["files"][name], maximum=online.MAX_KIT_FILE)
        if name.startswith("payload/"):
            relative = name[len("payload/"):]
            if relative == "bundle-manifest.json":
                require(data == raw, "The core manifest changed.")
            else:
                require(builder.carried(relative), "A third-party runtime entered the online ZIP.")
                builder.allowed_payload(relative, data)
        else:
            require(name in SMALL_KIT_FILES and b"\0" not in data, "Unexpected public kit payload.")
            data.decode("utf-8")
    inventory = {delivery.PREFIX + name: item["sha256"] for name, item in kit["files"].items()}
    inventory[delivery.PREFIX + "online-kit.json"] = online.checked(kit_root / "online-kit.json")["sha256"]
    observed = delivery._verify_archive(online_delivery / archive_name, inventory, lambda: False)
    observed.pop("_verified_stamp")
    require(dict(name=archive_name, **observed) == archive_record,
            "The selected ZIP differs from the actual qualified extracted installer.")
    archive = snapshot(online_delivery / archive_name,
                       {"size": archive_record["bytes"], "sha256": archive_record["sha256"]})
    guide = snapshot(kit_root / "START_HERE_UK.txt", kit["files"]["START_HERE_UK.txt"], maximum=65536)
    guide.decode("utf-8")
    original_sums = snapshot(online_delivery / "SHA256SUMS.txt", maximum=65536).decode("ascii").splitlines()
    require(original_sums == [archive_record["sha256"] + "  " + archive_name],
            "The original archive checksum file differs from qualification.")
    assets = {
        archive_name: {"data": archive, "content_type": "application/zip"},
        "qualification.json": {"data": receipt_raw, "content_type": "application/json"},
        "START_HERE_UK.txt": {"data": guide, "content_type": "text/plain; charset=utf-8"},
    }
    sums = "".join(hashlib.sha256(asset["data"]).hexdigest() + "  " + name + "\n"
                   for name, asset in sorted(assets.items())).encode("ascii")
    assets["SHA256SUMS.txt"] = {"data": sums, "content_type": "text/plain"}
    for asset in assets.values():
        asset.update(size=len(asset["data"]), sha256=hashlib.sha256(asset["data"]).hexdigest())
    return assets


class GitHubError(RuntimeError):
    def __init__(self, method, path, status):
        self.method, self.path, self.status = method, path, status
        explanation = ""
        if method != "GET" and status in (401, 403, 404):
            explanation = (" Publication permission was denied or unavailable."
                           " No bypass was attempted.")
        super().__init__("GitHub API " + method + " " + path + " returned HTTP " + str(status) + "." + explanation)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, message, headers, newurl):
        return None


class GitHub:
    def __init__(self, token):
        require(type(token) is str and bool(token) and "\r" not in token and "\n" not in token,
                "The publication token environment variable is empty or invalid.")
        self.token = token
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.load_default_certs()
        self.transport = urllib.request.build_opener(
            urllib.request.ProxyHandler({}), NoRedirect(), urllib.request.HTTPSHandler(context=context))

    def _json_request(self, method, url, *, body=None, content_type=None, anonymous=False, missing_ok=False):
        parsed = urllib.parse.urlsplit(url)
        require(parsed.scheme == "https" and parsed.hostname in ("api.github.com", "uploads.github.com")
                and parsed.username is None and parsed.password is None
                and parsed.port in (None, 443) and not parsed.fragment,
                "Publication authentication may only reach GitHub's exact API/upload origins.")
        headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": API_VERSION,
                   "User-Agent": "Resonance-qualified-delivery/1", "Accept-Encoding": "identity"}
        if not anonymous:
            headers["Authorization"] = "Bearer " + self.token
        if body is not None:
            headers.update({"Content-Type": content_type, "Content-Length": str(len(body))})
        request = urllib.request.Request(url, data=body, headers=headers, method=method)
        try:
            with self.transport.open(request, timeout=SOCKET_SECONDS) as response:
                deadline, total, chunks = time.monotonic() + READ_SECONDS, 0, []
                reader = getattr(response, "read1", None)
                require(callable(reader), "GitHub response lacks a bounded reader.")
                while True:
                    require(time.monotonic() < deadline, "GitHub response exceeded its time limit.")
                    block = reader(min(65536, MAX_JSON + 1 - total))
                    if not block:
                        break
                    total += len(block)
                    require(total <= MAX_JSON, "GitHub metadata exceeded its byte limit.")
                    chunks.append(block)
                return json.loads(b"".join(chunks).decode("utf-8"))
        except urllib.error.HTTPError as error:
            if method == "GET" and missing_ok and error.code == 404:
                return None
            raise GitHubError(method, parsed.path, error.code) from None

    def json(self, method, path, payload=None, *, anonymous=False, missing_ok=False):
        require(path.startswith("/repos/" + REPOSITORY + "/") or path == "/repos/" + REPOSITORY,
                "Publication API path is outside the authorized repository.")
        body = product.encoded(payload) if payload is not None else None
        return self._json_request(method, API + path, body=body, content_type="application/json",
                                  anonymous=anonymous, missing_ok=missing_ok)

    def _public_read(self, read):
        """Retry only a missing anonymous read after the one publication mutation."""
        deadline = time.monotonic() + PUBLIC_PROPAGATION_SECONDS
        for attempt in range(PUBLIC_READ_ATTEMPTS):
            try:
                return read()
            except GitHubError as error:
                if (error.method != "GET" or error.status != 404
                        or attempt + 1 == PUBLIC_READ_ATTEMPTS):
                    raise
                delay = PUBLIC_RETRY_DELAYS[attempt]
                if time.monotonic() + delay >= deadline:
                    raise
                time.sleep(delay)
                if time.monotonic() >= deadline:
                    raise

    def public_json(self, path):
        return self._public_read(lambda: self.json("GET", path, anonymous=True))

    def verify_public_download(self, url, asset):
        return self._public_read(lambda: self.public_download(url, asset))

    def upload(self, upload_url, name, asset):
        url = upload_url + "?" + urllib.parse.urlencode({"name": name})
        return self._json_request("POST", url, body=asset["data"], content_type=asset["content_type"])

    def public_download(self, url, asset):
        """Prove the published link works without credentials; redirects never carry a token."""
        deadline = time.monotonic() + READ_SECONDS
        for _ in range(5):
            parsed = urllib.parse.urlsplit(url)
            require(parsed.scheme == "https"
                    and (parsed.hostname == "github.com" or
                         (parsed.hostname or "").endswith(".githubusercontent.com"))
                    and parsed.username is None and parsed.password is None
                    and parsed.port in (None, 443) and not parsed.fragment,
                    "Public download left GitHub's HTTPS asset origins.")
            request = urllib.request.Request(url, headers={"User-Agent": "Resonance-qualified-delivery/1",
                                                          "Accept-Encoding": "identity"})
            try:
                with self.transport.open(request, timeout=SOCKET_SECONDS) as response:
                    reader = getattr(response, "read1", None)
                    require(callable(reader), "Public download lacks a bounded reader.")
                    digest, total = hashlib.sha256(), 0
                    while True:
                        require(time.monotonic() < deadline, "Public download exceeded its time limit.")
                        block = reader(min(65536, asset["size"] + 1 - total))
                        if not block:
                            break
                        total += len(block)
                        require(total <= asset["size"], "Public download exceeds its exact size.")
                        digest.update(block)
                    require(total == asset["size"] and digest.hexdigest() == asset["sha256"],
                            "The unauthenticated public download differs from the verified asset.")
                    return
            except urllib.error.HTTPError as error:
                if error.code not in (301, 302, 303, 307, 308) or not error.headers.get("Location"):
                    raise GitHubError("GET", parsed.path, error.code) from None
                url = urllib.parse.urljoin(url, error.headers["Location"])
        raise ValueError("Public download exceeded its redirect limit.")


def asset_identity(value, name, asset):
    require(type(value) is dict and type(value.get("id")) is int and value["id"] > 0
            and value.get("name") == name and value.get("state") == "uploaded"
            and type(value.get("size")) is int and value["size"] == asset["size"]
            and value.get("digest") == "sha256:" + asset["sha256"],
            "A release asset is missing or differs from its expected server-side hash: " + name)
    return value["id"]


def release_identity(value, tag, commit, *, draft):
    # target_commitish is unused for an existing tag; the exact ref is checked
    # before draft creation and again immediately before publication.
    require(type(value) is dict and type(value.get("id")) is int and value["id"] > 0
            and value.get("tag_name") == tag
            and value.get("draft") is draft and value.get("prerelease") is False,
            "The release identity or publication state changed.")
    return value["id"]


def _publish(client, commit, assets, progress):
    prefix = "/repos/" + REPOSITORY
    tag = "resonance-windows-" + commit[:12]
    repository = client.json("GET", prefix)
    require(repository.get("full_name", "").casefold() == REPOSITORY.casefold()
            and repository.get("private") is False and repository.get("archived") is False,
            "The authorized release repository must be public and active.")
    require(client.json("GET", prefix + "/git/commits/" + commit).get("sha") == commit,
            "The exact tested source commit is absent.")
    ref_path = prefix + "/git/ref/tags/" + tag
    require(client.json("GET", ref_path, missing_ok=True) is None,
            "This release tag already exists; it will never be overwritten.")
    for page in range(1, 11):
        releases = client.json("GET", prefix + "/releases?per_page=100&page=" + str(page))
        require(type(releases) is list, "Invalid release-list response.")
        require(not any(item.get("tag_name") == tag for item in releases),
                "A release or draft already owns this tag; it will never be overwritten.")
        if len(releases) < 100:
            break
    else:
        raise ValueError("Release preflight exceeded its pagination bound.")
    created_ref = client.json("POST", prefix + "/git/refs",
                              {"ref": "refs/tags/" + tag, "sha": commit})
    require(created_ref.get("ref") == "refs/tags/" + tag
            and created_ref.get("object", {}).get("type") == "commit"
            and created_ref["object"].get("sha") == commit, "The newly created tag differs from the tested commit.")
    progress.update(tag=tag, status="TAG_CREATED")
    body = ("## Резонанс для Windows 11 x64\n\n"
            "Завантажте ZIP нижче, розпакуйте його повністю та відкрийте Install.cmd. "
            "Підтвердьте YES для завантаження точних перевірених компонентів. "
            "Після встановлення відкрийте Резонанс у меню Пуск.\n\n"
            "Встановлення відбувається для поточного користувача; наявні бібліотеки зберігаються. "
            "Інтернет потрібен для встановлення. Інструкція українською та SHA256 додаються.\n\n"
            "Перевірений вихідний код: " + commit + ". "
            "qualification.json зв'язує цей ZIP з реально виконаними перевірками Windows, OCR та NVDA.")
    created = client.json("POST", prefix + "/releases", {
        "tag_name": tag, "target_commitish": commit, "name": "Резонанс — Windows (" + commit[:12] + ")",
        "body": body, "draft": True, "prerelease": False, "generate_release_notes": False})
    release_id = release_identity(created, tag, commit, draft=True)
    require(created.get("assets", []) == [], "The new draft unexpectedly contains assets.")
    progress.update(status="DRAFT_CREATED", release_id=release_id)
    upload = created.get("upload_url", "")
    expected_upload = "https://uploads.github.com" + prefix + "/releases/" + str(release_id) + "/assets"
    require(upload == expected_upload + "{?name,label}", "The draft returned an unexpected upload origin.")
    ids = {}
    for name, asset in assets.items():
        uploaded = client.upload(expected_upload, name, asset)
        asset_id = asset_identity(uploaded, name, asset)
        require(asset_id not in ids.values(), "GitHub reused an uploaded asset identity.")
        observed = client.json("GET", prefix + "/releases/assets/" + str(asset_id))
        require(asset_identity(observed, name, asset) == asset_id, "The uploaded asset identity changed.")
        ids[name] = asset_id
    release_path = prefix + "/releases/" + str(release_id)
    require(release_identity(client.json("GET", release_path), tag, commit, draft=True) == release_id,
            "The owned draft was replaced.")
    uploaded = client.json("GET", release_path + "/assets?per_page=100")
    require(type(uploaded) is list and len(uploaded) == len(assets)
            and {value.get("name") for value in uploaded} == set(assets), "The draft asset inventory changed.")
    for value in uploaded:
        require(asset_identity(value, value["name"], assets[value["name"]]) == ids[value["name"]],
                "The draft asset inventory contains a replacement.")
    reference = client.json("GET", ref_path)
    require(reference.get("object", {}).get("type") == "commit"
            and reference["object"].get("sha") == commit, "The release tag moved before publication.")
    progress["status"] = "VERIFIED_DRAFT"
    published = client.json("PATCH", release_path, {"draft": False, "make_latest": "false"})
    require(release_identity(published, tag, commit, draft=False) == release_id, "Release publication was not confirmed.")
    progress["status"] = "PUBLISHED_AWAITING_PUBLIC_VERIFICATION"
    public = client.json("GET", release_path, anonymous=True)
    require(release_identity(public, tag, commit, draft=False) == release_id,
            "The release is not publicly readable without authentication.")
    public_assets = public.get("assets", [])
    require(len(public_assets) == len(assets) and {v.get("name") for v in public_assets} == set(assets),
            "The public release asset inventory differs.")
    urls = {}
    for value in public_assets:
        name = value["name"]
        require(asset_identity(value, name, assets[name]) == ids[name], "Public asset identity differs.")
        url = "https://github.com/" + REPOSITORY + "/releases/download/" + tag + "/" + urllib.parse.quote(name)
        require(value.get("browser_download_url") == url, "The public asset URL differs.")
        client.public_download(url, assets[name])
        urls[name] = url
    progress.update(status="PUBLISHED", source_commit=commit,
                    release_url="https://github.com/" + REPOSITORY + "/releases/tag/" + tag,
                    assets={name: dict(url=urls[name], size=asset["size"], sha256=asset["sha256"])
                            for name, asset in assets.items()})
    return progress


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--online-delivery", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("--source-commit", required=True)
    parser.add_argument("--token-env", default="GITHUB_TOKEN")
    parser.add_argument("--delivery-mode", choices=("repository-content", "github-release"),
                        default=DEFAULT_DELIVERY_MODE,
                        help="Independent publication mode selected before API access; default: %(default)s")
    parser.add_argument("--report", type=Path)
    args = parser.parse_args(argv)
    progress = {"schema": 1, "status": "NOT_PUBLISHED", "source_commit": args.source_commit,
                "publication_mode": args.delivery_mode}
    try:
        if args.report is not None:
            require(not os.path.lexists(args.report), "Use a new publication report path.")
            native = product.common.module("setup_local_native")
            native._directory(args.report.absolute().parent)
        assets = prepare(args.online_delivery.absolute(), args.evidence.absolute(), args.source_commit)
        client = GitHub(os.environ.get(args.token_env))
        if args.delivery_mode == "github-release":
            _publish(client, args.source_commit, assets, progress)
        else:
            import publish_resonance_download
            publish_resonance_download.publish(client, args.source_commit, assets, progress)
        result = 0
    except Exception as error:
        progress.update(error=str(error), result="PUBLICATION_NOT_CONFIRMED")
        if isinstance(error, GitHubError):
            progress["http_status"] = error.status
        # Preserve any created tag/draft and uploaded bytes for review. There is
        # no automatic delete, overwrite, permission fallback, or mutation retry.
        result = 1
    if result == 0 and args.report is not None:
        try:
            native._write_json(args.report.absolute(), progress)
        except Exception as error:
            progress["report_write_error"] = str(error)
            result = 1
    print(json.dumps(progress, ensure_ascii=False))
    return result


if __name__ == "__main__":
    raise SystemExit(main())
