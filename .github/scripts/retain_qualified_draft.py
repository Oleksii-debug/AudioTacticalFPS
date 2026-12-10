"""Retain the already-qualified Windows ZIP in an owner-visible DRAFT release."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time
import urllib.error
import urllib.request

REPO = "Oleksii-debug/AudioTacticalFPS"
SOURCE = "05d43d697af1e13768b530cb8cff512e296d494d"
TREE = "3fbc48356d09a5fbe68e89cf1770f25e2e117fef"
RUN = 48434832333
TAG = "resonance-windows-05d43-20261209"
BRANCH = "resonance/retain-draft-05d43-4f0c"
ARCHIVE = "Resonance-Online-Windows-05d43d697af1.zip"
SIZE = 660638674
SHA = "fe73bccbf76d93a448f0e2f76869a4749aa5276a4b859598bb01f3b18716faea"
TITLE = "Резонанс — перевірений Windows-комплект 05d43"
ARTIFACTS = {
    "Resonance-Online-Windows-" + SOURCE: (16348408447, 660642712, "b2c63ae5d3ba3933c99509a7acbdae8d00a95727c5b0a36e91af3faa7812a373"),
    "Resonance-Online-Qualification-" + SOURCE: (16347849217, 74289, "c2e3dec84f6ccfb88308aa03361d11cbe9adcb1bba4c15229645bf92c6e673ef"),
}
NOTES = """Перевірений інсталяційний комплект Резонансу для Windows x64.

Завантажте ZIP і повністю розпакуйте його в нову папку. У Universal-Research-Library
запустіть SetupOnThisPC.cmd, введіть YES і натисніть Enter. Для першого
встановлення потрібен інтернет. Далі запустіть ResearchLibrary.exe за шляхом,
який повідомить інсталятор. START_HERE_UK.txt містить початкові інструкції.

Архів збережено без перепакування з успішного Windows run 48434832333:
source 05d43d697af1e13768b530cb8cff512e296d494d,
tree 3fbc48356d09a5fbe68e89cf1770f25e2e117fef.
Перевірено фактичне встановлення через CMD, відмову та згоду YES,
шлях з українськими літерами, аудіокомпоненти й запуск встановленого інтерфейсу.
Середовище перевірки: Windows Server 2022.

Це чернетка попереднього випуску. Завершення всіх оригінальних планів тут
не підтверджується. Фізична клавіатура, ручне NVDA-приймання та якість
модельних функцій у цьому запуску: NOT_RUN. Додаткові моделі встановлюються окремо.
qualification.json і bootstrap-delivery.json збережено з первинного запуску.

ZIP: 660638674 bytes.
SHA256: fe73bccbf76d93a448f0e2f76869a4749aa5276a4b859598bb01f3b18716faea
"""

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, url):
        raise RuntimeError("Unexpected metadata API redirect.")

def require(condition, message):
    if not condition:
        raise RuntimeError(message)

def api(resource, missing=False):
    token = os.environ.get("GH_TOKEN", "")
    require(bool(token), "The ordinary workflow token is required.")
    request = urllib.request.Request("https://api.github.com/repos/" + REPO + resource,
        headers={"Authorization": "Bearer " + token, "Accept": "application/vnd.github+json",
                 "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "resonance-draft-retention"})
    try:
        with urllib.request.build_opener(NoRedirect()).open(request, timeout=30) as response:
            raw = response.read(4 * 1024 * 1024 + 1)
    except urllib.error.HTTPError as error:
        if missing and error.code == 404:
            return None
        raise RuntimeError("Metadata API HTTP " + str(error.code)) from None
    require(len(raw) <= 4 * 1024 * 1024, "Metadata exceeds the bounded limit.")
    return json.loads(raw)

def digest(path):
    value = hashlib.sha256()
    count = 0
    with path.open("rb") as stream:
        while block := stream.read(1024 * 1024):
            value.update(block)
            count += len(block)
    return {"bytes": count, "sha256": value.hexdigest()}

def verify_source():
    run = api("/actions/runs/" + str(RUN))
    require(run.get("head_sha") == SOURCE and run.get("id") == RUN
            and run.get("run_attempt") == 1 and run.get("event") == "push"
            and run.get("repository", {}).get("full_name") == REPO
            and run.get("status") == "completed" and run.get("conclusion") == "success",
            "The exact original source run is not successful.")
    require(api("/git/commits/" + SOURCE).get("tree", {}).get("sha") == TREE, "Source tree differs.")
    listing = api("/actions/runs/" + str(RUN) + "/artifacts?per_page=100")
    require(listing.get("total_count") == len(listing.get("artifacts", [])), "Incomplete artifacts.")
    selected = {}
    for name, (identifier, size, sha) in ARTIFACTS.items():
        matches = [a for a in listing["artifacts"] if a.get("name") == name]
        require(len(matches) == 1, "Original artifact name is not unique.")
        item = matches[0]
        require(item.get("id") == identifier and item.get("size_in_bytes") == size
                and item.get("digest") == "sha256:" + sha and item.get("expired") is False
                and item.get("workflow_run", {}).get("id") == RUN
                and item.get("workflow_run", {}).get("head_sha") == SOURCE,
                "An original artifact identity changed.")
        selected[name] = {"id": identifier, "bytes": size, "sha256": sha}
    return {"run": RUN, "source_commit": SOURCE, "source_tree": TREE, "artifacts": selected}

def retain(root, report):
    product, qualification = root / "product", root / "qualification"
    require({p.name for p in product.iterdir()} == {ARCHIVE, "bootstrap-delivery.json", "START_HERE_UK.txt"},
            "Unexpected product artifact inventory.")
    require((qualification / "source.txt").read_text(encoding="utf-8-sig").strip() == SOURCE
            and (qualification / "tree.txt").read_text(encoding="utf-8-sig").strip() == TREE,
            "Original qualification source records differ.")
    require((product / "bootstrap-delivery.json").read_bytes()
            == (qualification / "bootstrap-delivery.json").read_bytes(), "Delivery receipts differ.")
    delivery = json.loads((product / "bootstrap-delivery.json").read_bytes())
    native_path = qualification / "native/qualification.json"
    native = json.loads(native_path.read_bytes())
    bootstrap = json.loads((qualification / "native/bootstrap-receipt.json").read_bytes())
    installed = json.loads((qualification / "native/installed-receipt.json").read_bytes())
    for value in (delivery, native, bootstrap, installed):
        require(value.get("source_commit") == SOURCE and value.get("source_tree") == TREE,
                "A primary receipt belongs to another source.")
    require(native.get("status") == bootstrap.get("status") == installed.get("status") == "PASS"
            and native.get("source_transfer_unchanged") is True
            and native.get("bootstrap_consent") == "DECLINE_AND_YES_PASSED"
            and native.get("local_audio_runtime") == installed.get("audio") == "PASS"
            and installed.get("installation") == "PASS", "Primary qualification did not pass.")
    require(delivery["archive"].get("path") == ARCHIVE
            and delivery["archive"].get("bytes") == SIZE
            and delivery["archive"].get("sha256") == native.get("archive_sha256") == SHA,
            "Original archive receipts differ.")
    files = [product / ARCHIVE, native_path, product / "START_HERE_UK.txt", product / "bootstrap-delivery.json"]
    expected = {path.name: digest(path) for path in files}
    require(expected[ARCHIVE] == {"bytes": SIZE, "sha256": SHA}, "Qualified ZIP bytes differ.")
    require(expected["qualification.json"] == {"bytes": 9301, "sha256": "2473b73f3e873c54ac6e42bd459dc33ab01172e91dda9cc8448cab9d5ca46e78"},
            "Original native receipt bytes differ.")
    report["source"] = verify_source()
    releases = api("/releases?per_page=100&page=1")
    require(isinstance(releases, list) and len(releases) < 100, "Release inventory exceeds bound.")
    require(not any(r.get("tag_name") == TAG for r in releases), "This draft tag already has a release; refusing replacement.")
    require(api("/git/ref/tags/" + TAG, missing=True) is None, "The tag already exists; refusing replacement.")
    payload = {"tag_name": TAG, "target_commitish": SOURCE, "name": TITLE, "body": NOTES,
               "draft": True, "prerelease": True, "generate_release_notes": False, "make_latest": "false"}
    created = subprocess.run(["gh", "api", "--method", "POST", "repos/" + REPO + "/releases", "--input", "-"],
        input=json.dumps(payload).encode(), stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)
    require(created.returncode == 0, "Draft release creation failed.")
    release = json.loads(created.stdout)
    report["release_id"] = release.get("id")
    report["release_url"] = release.get("html_url")
    verify_release(release)
    # No --clobber: existing assets are never replaced.
    uploaded = subprocess.run(["gh", "release", "upload", TAG, *map(str, files), "--repo", REPO],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=8 * 60)
    require(uploaded.returncode == 0, "Draft asset upload failed; inspect the recorded draft before any retry.")
    for attempt in range(7):
        assets = api("/releases/" + str(release["id"]) + "/assets?per_page=100")
        if all(a.get("digest") for a in assets) or attempt == 6:
            break
        time.sleep(2)
    require(len(assets) == len(files) and {a.get("name") for a in assets} == set(expected), "Draft asset inventory differs.")
    for asset in assets:
        match = expected[asset["name"]]
        require(asset.get("state") == "uploaded" and asset.get("size") == match["bytes"]
                and asset.get("digest") == "sha256:" + match["sha256"], "Uploaded asset bytes differ.")
    final = api("/releases/" + str(release["id"]))
    verify_release(final)
    tag = api("/git/ref/tags/" + TAG, missing=True)
    require(tag is None or (tag.get("object", {}).get("type") == "commit"
            and tag["object"].get("sha") == SOURCE), "Draft tag points to another source.")
    require(digest(product / ARCHIVE) == expected[ARCHIVE], "Original ZIP changed during retention.")
    report.update(status="DRAFT_RETAINED", draft=True, prerelease=True, originals_unchanged=True,
        assets=[{key: a.get(key) for key in ("id", "name", "size", "digest", "state", "browser_download_url")} for a in assets],
        original_scope={key: native.get(key) for key in ("physical_keyboard", "manual_nvda", "model_quality", "whole_product_acceptance")})

def verify_release(value):
    require(type(value.get("id")) is int and value.get("draft") is True and value.get("prerelease") is True
            and value.get("tag_name") == TAG and value.get("target_commitish") == SOURCE
            and value.get("name") == TITLE and value.get("body") == NOTES, "Draft release identity differs.")

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("preflight", "retain"))
    parser.add_argument("--root", type=Path, required=True)
    args = parser.parse_args()
    require(os.environ.get("GITHUB_REPOSITORY") == REPO
            and os.environ.get("GITHUB_REF") == "refs/heads/" + BRANCH
            and os.environ.get("GITHUB_EVENT_NAME") == "push", "Unexpected transport context.")
    if args.mode == "preflight":
        args.root.mkdir(mode=0o700, parents=True, exist_ok=False)
        data = verify_source()
        (args.root / "preflight.json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        print("Original source and two immutable artifact identities verified.")
        return 0
    report = {"schema": 1, "status": "FAIL", "tag": TAG,
              "transport_run_id": os.environ.get("GITHUB_RUN_ID"),
              "transport_commit": os.environ.get("GITHUB_SHA"), "mutations": "DRAFT_RELEASE_ONLY"}
    try:
        retain(args.root, report)
        print(json.dumps({"status": report["status"], "release_id": report["release_id"], "release_url": report["release_url"]}))
        return 0
    except Exception as error:
        report["error_type"] = type(error).__name__
        if isinstance(error, RuntimeError):
            report["error"] = str(error)
        print(json.dumps({"status": "FAIL", "error_type": type(error).__name__, "release_id": report.get("release_id")}))
        return 1
    finally:
        (args.root / "draft-retention.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

if __name__ == "__main__":
    raise SystemExit(main())
