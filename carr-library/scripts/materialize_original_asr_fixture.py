"""Retrieve the exact previously inspected public natural-ASR artifact.

This qualification input is separate from the unchanged private input checkpoint.
No archive member is executed or imported.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import ssl
import stat
import subprocess
import sys
import time
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, HTTPSHandler, ProxyHandler, Request, build_opener
import zipfile

APP = "52d8e377992ac68c86cf598cdc3f69d15e66c726"
TREE = "c9abece6d9dd8a49a3280aff2ab9ad623427b492"
PROVENANCE = {
    "repository": "Oleksii-debug/AudioTacticalFPS",
    "artifact_id": 15683647247,
    "artifact_name": "res07-public-windows-runtime-b4fbcca9cd4ce9db6a9f7cf1588afe5316d18a6a",
    "run_id": 47018967680,
    "source_commit": "b4fbcca9cd4ce9db6a9f7cf1588afe5316d18a6a",
    "repository_id": 1341777614,
    "bytes": 1753330,
    "sha256": "1695f6c757f7af854b8886a4db65d8adcf56a90f07aed2970a83e391c8379a9d",
    "source_inspection_receipt": "37b3329ee7e9d0d6b64e827e3abc1c69b061f373"
}
MEMBERS = {
    "actual-transcript.txt": {
        "bytes": 106,
        "sha256": "2e26e7a71eaff9c0fb54af03f80f326351c945c8de00a16c97befebc9f3b51e9"
    },
    "FLEURS-ATTRIBUTION.json": {
        "bytes": 1047,
        "sha256": "5c63ed957360b7ac2b7d16ac80713dd9e04c840f68eaa4be6a24c26a17b56feb"
    },
    "FLEURS-ATTRIBUTION.txt": {
        "bytes": 561,
        "sha256": "42ac33547e55c2a7a46640bb9a62d37f9997bc26e0105b1747642c7542e4cff4"
    },
    "fleurs-uk-cases.json": {
        "bytes": 1229,
        "sha256": "102adaaa36f9ec8496777cd20b5434662f5185d14017f9a2f82c949efe810935"
    },
    "fleurs-uk-inference.log": {
        "bytes": 0,
        "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
    },
    "fleurs-uk-inference.json": {
        "bytes": 163242,
        "sha256": "47c2a4edadee42ae02fbe119bef7e23148ba7de399dabb580127db1bfe6bbc72"
    },
    "fleurs-uk-quality.json": {
        "bytes": 14848,
        "sha256": "9baf1b55700005d8437470fea85249f9c250a461f5e5c1cad7a3202105fcd79c"
    },
    "fleurs-uk-row-000-auto.txt": {
        "bytes": 192,
        "sha256": "2b5c9591e125abc2f858b5959e330d4c9752ed138e75a23f097024a0831d392d"
    },
    "fleurs-uk-row-000-uk.txt": {
        "bytes": 192,
        "sha256": "2b5c9591e125abc2f858b5959e330d4c9752ed138e75a23f097024a0831d392d"
    },
    "fleurs-uk-row-000.wav": {
        "bytes": 472378,
        "sha256": "3fd525aa0804a05dbe27298c3ac15455a3ac6d16d4cdee572dd54b9a26c36535"
    },
    "fleurs-uk-row-001-auto.txt": {
        "bytes": 136,
        "sha256": "8921124cffacc61543f312ac35d152c47e231f2bff8e51f71e4754459b48561c"
    },
    "fleurs-uk-row-001-uk.txt": {
        "bytes": 136,
        "sha256": "8921124cffacc61543f312ac35d152c47e231f2bff8e51f71e4754459b48561c"
    },
    "fleurs-uk-row-001.wav": {
        "bytes": 453178,
        "sha256": "20febf9e924690474134ba20a99bb53c1d8e558b70ea685ab7a22c050f77831f"
    },
    "fleurs-uk-row-002-auto.txt": {
        "bytes": 190,
        "sha256": "7b58791af9482923d5ce484951bcf24e3b2ade5ee0d4f93f1d0f3888e8c7a5c7"
    },
    "fleurs-uk-row-002-uk.txt": {
        "bytes": 190,
        "sha256": "7b58791af9482923d5ce484951bcf24e3b2ade5ee0d4f93f1d0f3888e8c7a5c7"
    },
    "fleurs-uk-row-002.wav": {
        "bytes": 606778,
        "sha256": "7c4be286a4177c4ce2de4c28c4db375bc3dc4fd7912d9eb1711692249a99c88a"
    },
    "generated-public-english.json": {
        "bytes": 336,
        "sha256": "c4ad16a59834b40ccb2cd4356bb6b19c3ca2e4fe761df506f1cd57ea7df9b936"
    },
    "generated-public-english.wav": {
        "bytes": 231726,
        "sha256": "9dfb4e43f6b774be948e0ea8c6533cb8e78b3c22e56ce056a96aab75acb1770f"
    },
    "imports.json": {
        "bytes": 167434,
        "sha256": "8605ff79b75b43086903b876e66b5690030fb15077fa8df77ad189f82737a9c1"
    },
    "imports.log": {
        "bytes": 0,
        "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
    },
    "inference.json": {
        "bytes": 170396,
        "sha256": "c4b5b6c4e4f721bf3107067b672c767afa8487b31a5ba701c1c08048cc185db3"
    },
    "inference.log": {
        "bytes": 0,
        "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
    },
    "model-acquisition.json": {
        "bytes": 1607,
        "sha256": "6c55670dc61be5453ba765e0d47a0b528b86c0196ca8aa2d6d08251bb7b3c346"
    },
    "native-supplement-acquisition.json": {
        "bytes": 2985,
        "sha256": "74f32661943f68627f53e4a752d7d5e6631d48d2d218e7ca035774fbf48c0356"
    },
    "pyarrow-acquisition.json": {
        "bytes": 505,
        "sha256": "13cb788ffea52884457171e1ae27c8af322d113e5253e08e745f54cf18e652c1"
    },
    "python-acquisition.json": {
        "bytes": 323,
        "sha256": "19180249c01c4f3a74022a01e319820cd17507516b27289a470b53b8e15fbbf4"
    },
    "runtime-file-inventory.json": {
        "bytes": 694775,
        "sha256": "d46c3f3db67d51d55fd084c877a408091731cc8d903aeaa6f8c42cebfe2a40ff"
    },
    "summary.json": {
        "bytes": 1618,
        "sha256": "c04b2411856eaf35885c72cea9ad76b6f71a9822f9ce10fde8bdf452baa03535"
    },
    "wheel-acquisition.json": {
        "bytes": 17972,
        "sha256": "03c47996af6a50c92098389d152719736e5a3ed43fa91905283755f767ccc2b8"
    },
    "windows-asr-cp311.lock": {
        "bytes": 3587,
        "sha256": "6b8a0b23a508166441e25a7667589e05c3ab88d091377f1b01ac1bca58e3789a"
    }
}
NATURAL_NAMES = (
    "FLEURS-ATTRIBUTION.json", "FLEURS-ATTRIBUTION.txt", "fleurs-uk-cases.json",
    "fleurs-uk-row-000.wav", "fleurs-uk-row-001.wav", "fleurs-uk-row-002.wav",
)
MAX_METADATA = 64 * 1024
MAX_SECONDS = 120


class Refused(Exception):
    pass


def require(value, code):
    if not value:
        raise Refused(code)


def ordinary(path, *, exists=True):
    path = Path(path).absolute()
    require(not str(path).startswith(("\\\\", "//")) and ".." not in path.parts, "local_path")
    for item in (path, *path.parents):
        try:
            info = item.lstat()
        except FileNotFoundError:
            continue
        require(not stat.S_ISLNK(info.st_mode)
                and not getattr(info, "st_file_attributes", 0) & 0x400, "linked_path")
    require(not exists or path.exists(), "missing_path")
    return path


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, allow_nan=False,
                       sort_keys=True, indent=2) + "\n").encode("utf-8")


def write_once(path, raw):
    path = ordinary(path, exists=False)
    require(path.parent.is_dir() and not os.path.lexists(path), "new_file_required")
    with path.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())


def source(args):
    require(sys.flags.isolated and sys.dont_write_bytecode, "isolated_python_required")
    require(re.fullmatch(r"[0-9a-f]{40}", args.qualification_commit) is not None,
            "qualification_commit")
    root = ordinary(args.qualification_root).resolve(strict=True)
    executable = shutil.which("git")
    require(executable and Path(executable).is_absolute(), "git_required")
    def git(*values):
        return subprocess.check_output([str(Path(executable).resolve(strict=True)),
            "--no-replace-objects", "-C", str(root), *values], timeout=20,
            stderr=subprocess.DEVNULL)
    require(git("rev-parse", "HEAD").decode().strip() == args.qualification_commit,
            "qualification_head")
    git("diff", "--exit-code", "HEAD", "--")
    own = ordinary(__file__).resolve(strict=True)
    require(own.is_relative_to(root), "source_root")
    raw = own.read_bytes()
    require(raw == git("show", args.qualification_commit + ":" + own.relative_to(root).as_posix()),
            "source_changed")
    return hashlib.sha256(raw).hexdigest()


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, message, headers, newurl):
        return None


def timeout(deadline):
    remaining = deadline - time.monotonic()
    require(remaining > 0, "artifact_deadline")
    return min(30, remaining)


def metadata(opener, base, token, deadline):
    request = Request(base, headers={
        "Authorization": "Bearer " + token, "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28", "Accept-Encoding": "identity",
        "User-Agent": "Resonance-exact-natural-ASR-fixture"})
    try:
        response = opener.open(request, timeout=timeout(deadline))
    except HTTPError as error:
        error.close()
        raise Refused("artifact_metadata_http") from None
    with response:
        require(response.status == 200, "artifact_metadata_status")
        raw = response.read(MAX_METADATA + 1)
    require(0 < len(raw) <= MAX_METADATA, "artifact_metadata_size")
    value = json.loads(raw)
    run = value.get("workflow_run", {})
    require(value.get("id") == PROVENANCE["artifact_id"]
            and value.get("name") == PROVENANCE["artifact_name"]
            and value.get("size_in_bytes") == PROVENANCE["bytes"]
            and value.get("digest") == "sha256:" + PROVENANCE["sha256"]
            and value.get("expired") is False
            and value.get("url") == base and value.get("archive_download_url") == base + "/zip"
            and run.get("id") == PROVENANCE["run_id"]
            and run.get("head_sha") == PROVENANCE["source_commit"]
            and run.get("repository_id") == run.get("head_repository_id") == PROVENANCE["repository_id"],
            "artifact_metadata_identity")


def download(opener, base, token, deadline):
    request = Request(base + "/zip", headers={
        "Authorization": "Bearer " + token, "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28", "Accept-Encoding": "identity",
        "User-Agent": "Resonance-exact-natural-ASR-fixture"})
    try:
        response = opener.open(request, timeout=timeout(deadline))
    except HTTPError as error:
        code, location = error.code, error.headers.get("Location", "")
        error.close()
        require(code == 302, "artifact_download_http")
        target = urlsplit(location)
        require(target.scheme == "https" and target.hostname
                and target.port in (None, 443)
                and target.username is None and target.password is None and not target.fragment,
                "artifact_redirect")
        # The trusted fixed API supplies this one URL. Never forward API credentials.
        request = Request(location, headers={"Accept-Encoding": "identity",
            "User-Agent": "Resonance-exact-natural-ASR-fixture"})
        try:
            response = opener.open(request, timeout=timeout(deadline))
        except HTTPError as error:
            error.close()
            raise Refused("artifact_redirect_http") from None
    with response:
        require(response.status == 200, "artifact_download_status")
        raw = response.read(PROVENANCE["bytes"] + 1)
    timeout(deadline)
    require(len(raw) == PROVENANCE["bytes"]
            and hashlib.sha256(raw).hexdigest() == PROVENANCE["sha256"], "artifact_bytes")
    return raw


def verify_archive(raw):
    seen = {}
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        entries = archive.infolist()
        require(len(entries) == len(MEMBERS) == 30, "artifact_member_count")
        for entry in entries:
            path = PurePosixPath(entry.filename)
            require(entry.filename in MEMBERS and entry.filename not in seen
                    and path.name == entry.filename and not path.is_absolute()
                    and not entry.is_dir() and not entry.flag_bits & 1
                    and stat.S_IFMT(entry.external_attr >> 16) in (0, stat.S_IFREG),
                    "artifact_member_path")
            pin = MEMBERS[entry.filename]
            require(entry.file_size == pin["bytes"], "artifact_member_size")
            payload = archive.read(entry)
            require(len(payload) == pin["bytes"]
                    and hashlib.sha256(payload).hexdigest() == pin["sha256"], "artifact_member_bytes")
            seen[entry.filename] = pin
    require(seen == MEMBERS, "artifact_inventory")
    return {name: seen[name] for name in NATURAL_NAMES}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--qualification-root", type=Path, required=True)
    parser.add_argument("--qualification-commit", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--receipt", type=Path, required=True)
    args = parser.parse_args()
    token = os.environ.pop("GH_TOKEN", "")
    os.environ.pop("GITHUB_TOKEN", None)
    os.environ.pop("SSLKEYLOGFILE", None)
    try:
        require(bool(token) and os.environ.get("GITHUB_REPOSITORY") == PROVENANCE["repository"],
                "same_repository_token")
        helper_sha = source(args)
        output = ordinary(args.output, exists=False)
        receipt = ordinary(args.receipt, exists=False)
        require(output != receipt and output.parent.is_dir() and receipt.parent.is_dir()
                and not os.path.lexists(output) and not os.path.lexists(receipt), "new_outputs_required")
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.load_default_certs()
        opener = build_opener(ProxyHandler({}), NoRedirect(), HTTPSHandler(context=context))
        base = "https://api.github.com/repos/" + PROVENANCE["repository"] + "/actions/artifacts/" + str(PROVENANCE["artifact_id"])
        deadline = time.monotonic() + MAX_SECONDS
        metadata(opener, base, token, deadline)
        raw = download(opener, base, token, deadline)
        token = ""
        files = verify_archive(raw)
        require(source(args) == helper_sha, "source_after")
        write_once(output, raw)
        require(output.stat().st_size == PROVENANCE["bytes"]
                and hashlib.sha256(output.read_bytes()).hexdigest() == PROVENANCE["sha256"],
                "saved_artifact_changed")
        report = {"schema": 1, "status": "PASS", "application_commit": APP, "application_tree": TREE,
                  "qualification_commit": args.qualification_commit, "helper_sha256": helper_sha,
                  "artifact": PROVENANCE, "path": str(output), "archive_members": len(MEMBERS),
                  "all_member_bytes_rechecked": True, "files": files,
                  "private_checkpoint_replaced": False, "archive_code_executed": False}
        write_once(receipt, encoded(report))
        print(json.dumps({"status": "EXACT_ORIGINAL_NATURAL_ARTIFACT_READY",
                          "artifact_id": PROVENANCE["artifact_id"], "files": len(files),
                          "sha256": PROVENANCE["sha256"]}))
    finally:
        token = ""


if __name__ == "__main__":
    try:
        main()
    except Refused as error:
        print(json.dumps({"status": "FAIL", "code": str(error)}), file=sys.stderr)
        raise SystemExit(1) from None
    except Exception:
        print(json.dumps({"status": "FAIL", "code": "artifact_materialization_failed"}), file=sys.stderr)
        raise SystemExit(1) from None
