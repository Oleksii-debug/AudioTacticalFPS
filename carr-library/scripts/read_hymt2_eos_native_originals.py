"""Read one fixed failed Hy-MT2 artifact without extracting or executing a member.

Collection success authenticates original bytes only. The outer native failure
and all inner receipts are preserved for independent protocol/quality review.
"""
from __future__ import annotations
import argparse
import base64
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import stat
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile

REPOSITORY = "Oleksii-debug/AudioTacticalFPS"
RUN, ATTEMPT, JOB = 47293349714, 1, 144906820205
CONTROL = "6fb8af710ecdabc6e604a0e719066c3c822d70cc"
CONTROL_TREE = "0c5962487166bf69192a8a5aa90c929dfc23e519"
BRANCH = "verification/res09-hymt2-eos-native-20261204"
WORKFLOW = ".github/workflows/res09-hymt2-source.yml"
JOB_NAME = "source (windows, windows-2022, 3.11.9, 340)"
JOBS = {
    144906820205: (JOB_NAME, "failure"),
    144906819872: ("source (linux, ubuntu-24.04, 3.11.18, 75)", "success"),
}
ARTIFACT = {
    "id": 15822592001,
    "name": "res09-hymt2-windows-6fb8af710ecdabc6e604a0e719066c3c822d70cc-1",
    "bytes": 3395120,
    "sha256": "ae347d10ced08286e963d953d9510a959e625c8ecb498f045778ee9094051798",
}
PRODUCT = {
    "commit": "aa5d285e56c910d31f5a6d95098b0b769b3f4901",
    "tree": "b81627d78d6cb4d10e917706eb80e1370af5ec5b",
    "source_tree": "1464dcdd4e47c9a48332ddd58ce7ce174c28fe7c",
}
ARCHIVE_PATH = "artifact.zip"
OUTER_PATH = "res09-hymt2-evidence/native.json"
# Exact26 source/outer originals already reconstructed from the actual job.
# These bind archive path rooting to original primary bytes, not new conclusions.
EXPECTED_SOURCE = {
    "res09-hymt2-evidence/common-00/child.json": {
        "bytes": 31979,
        "sha256": "269724b56d5f16f289131d208e6bce41505fa6163e104234eb9a6700359a9b43"
    },
    "res09-hymt2-evidence/common-00/required.process.json": {
        "bytes": 966,
        "sha256": "fa1700a855f9fa8dca08aa4bc5a31442bc59ed0c5f39969698521f866e44b980"
    },
    "res09-hymt2-evidence/common-00/required.stderr.log": {
        "bytes": 3836,
        "sha256": "5acc85e76a17ab53cb222cbc40f0d9155cfb4b1f1f84452565ebfae31304f11d"
    },
    "res09-hymt2-evidence/common-00/required.stdout.log": {
        "bytes": 43607,
        "sha256": "4c21b3acdc61513a12405147493a5933c69519cb85d412b1399cb8d490e91a04"
    },
    "res09-hymt2-evidence/common-01/child.json": {
        "bytes": 29667,
        "sha256": "1cfa4a52909a2d690571b01e7a196432079a2a42635a3c0eff59965612cb23d8"
    },
    "res09-hymt2-evidence/common-01/required.process.json": {
        "bytes": 961,
        "sha256": "987dc1324f8b48d550caee48724d10aa60a0e5f686e1d67f81eaad5af3f5d483"
    },
    "res09-hymt2-evidence/common-01/required.stderr.log": {
        "bytes": 2434,
        "sha256": "19716dd49b5675911b8928ac08b4651114d941adfc04a50cb6b01f2a02ee1516"
    },
    "res09-hymt2-evidence/common-01/required.stdout.log": {
        "bytes": 40435,
        "sha256": "2be01dabed98ae56e85e836603467fe5a367046dbafe78360b5f0bacd91e9007"
    },
    "res09-hymt2-evidence/common-02/child.json": {
        "bytes": 30810,
        "sha256": "6e292f41b42bc07208c8e9e0fbde47ac385ffb637fce86c6b231fd2fee90d3aa"
    },
    "res09-hymt2-evidence/common-02/required.process.json": {
        "bytes": 977,
        "sha256": "cd74a878ee121435ceb54f4a2330c0d4899f902e2549128575d771f90fc081b7"
    },
    "res09-hymt2-evidence/common-02/required.stderr.log": {
        "bytes": 2868,
        "sha256": "16eec1eee3c61cac9e2f020c94aeddd4a78f56e784e8a76d43be31f356420267"
    },
    "res09-hymt2-evidence/common-02/required.stdout.log": {
        "bytes": 42047,
        "sha256": "953fbc1c3cf1d0b99f46c86f43c22c1162ee9db4b7a59c8bc6c5025654aacf71"
    },
    "res09-hymt2-evidence/common.json": {
        "bytes": 32543,
        "sha256": "e9700396dd243e8fb408238ae8d9b83e2a020f8dc08f2952046d70cac923c0d5"
    },
    "res09-hymt2-evidence/final.json": {
        "bytes": 27501,
        "sha256": "d4ffa79ca702e3ab9dbf5b43252fd7e857e4cc4623161b660d7edc8c87fe8203"
    },
    "res09-hymt2-evidence/identity.json": {
        "bytes": 20370,
        "sha256": "25281e6f033aaaea42c054eaf9c70450c94d26e9c74c968df32d4015811258f4"
    },
    "res09-hymt2-evidence/loopback-00/child.json": {
        "bytes": 29086,
        "sha256": "486cebedfcc58131adbbe2e35e190eddf0f2f4f27c5b17d49b982e077cefe371"
    },
    "res09-hymt2-evidence/loopback-00/required.process.json": {
        "bytes": 970,
        "sha256": "7cf24420be9d2ec29ee8beb2e9b2cb1097f4fc9ad3d4bd12b76d2dc8ce4a3ef8"
    },
    "res09-hymt2-evidence/loopback-00/required.stderr.log": {
        "bytes": 2008,
        "sha256": "9e111fad27143661b60b53239dbfa778c563cac73a6ec13419090bf1579f37e0"
    },
    "res09-hymt2-evidence/loopback-00/required.stdout.log": {
        "bytes": 39663,
        "sha256": "d6c3d502af6f1dd7144df4b55dad3108d95e547b4897294456431c2cc320d79c"
    },
    "res09-hymt2-evidence/loopback.json": {
        "bytes": 23467,
        "sha256": "f129b75cc61ae84c51de9c7a4b804296e15771daefa08a031470099b99bac688"
    },
    "res09-hymt2-evidence/native.json": {
        "bytes": 38107,
        "sha256": "db42b96bbb151ce52bf1a50e338a1bf14b7935fa7cb1e338b9bcc9e52945e075"
    },
    "res09-hymt2-evidence/oracles-00/child.json": {
        "bytes": 27859,
        "sha256": "349709774628b27244c65b824ecdd914127fe860968003badccfb4910e1ea771"
    },
    "res09-hymt2-evidence/oracles-00/required.process.json": {
        "bytes": 961,
        "sha256": "3c751cbd43ac40aa8746693792aaaff535684c559663b2c18be5ab3459fb7af1"
    },
    "res09-hymt2-evidence/oracles-00/required.stderr.log": {
        "bytes": 1263,
        "sha256": "6821dc00a819c4c93b60a375d6e29a0b057ff7a8d94dd5053cd6a23fdd644c1e"
    },
    "res09-hymt2-evidence/oracles-00/required.stdout.log": {
        "bytes": 38027,
        "sha256": "25652ad976c06a9077bd5821805a3a552f52710ed31c3e88fdac60e45005b121"
    },
    "res09-hymt2-evidence/oracles.json": {
        "bytes": 22602,
        "sha256": "e38063b4d46f51f1ae07ffb6ce09932d2e999780dd8a31246eb9ab22e9df193a"
    }
}
# Fixed small metadata/notices from the reviewed source lock. Their original
# presence or absence is recorded; collection does not invent missing evidence.
FIXED_METADATA = {
    "res09-hymt2-native/assets/originals/inspection.json": {
        "bytes": 21465,
        "sha256": "a50161be11fc1689f11f24f9ccddd00ed99d08840f7446de22d1d760a85fb9ed"
    },
    "res09-hymt2-native/assets/originals/runtime-inventory.json": {
        "bytes": 8644,
        "sha256": "4a34c8d3a61750be4460d7fe98f5b4723e615603c90004c53106e20f2c2e46d7"
    },
    "res09-hymt2-native/assets/originals/hf/base/LICENSE.txt": {
        "bytes": 11625,
        "sha256": "fccbe004b9870859aa97ba932e647cb1ac39f54716ef008ddf666d86a34ffd98"
    },
    "res09-hymt2-native/assets/originals/hf/base/README.md": {
        "bytes": 15743,
        "sha256": "17c66567b540709bc18cbc7a84adbf76d1149ad9e40e7e612a5e25745cfc973d"
    },
    "res09-hymt2-native/assets/originals/hf/base/chat_template.jinja": {
        "bytes": 662,
        "sha256": "788ac16c5d7bfefc28655928ad524c8f378a44cb24d24fb125d6a5859b167677"
    },
    "res09-hymt2-native/assets/originals/hf/base/config.json": {
        "bytes": 1349,
        "sha256": "42ed02c39f281192535511c94be1a86a93cedca5a995ab4ad886cd36955602c0"
    },
    "res09-hymt2-native/assets/originals/hf/base/generation_config.json": {
        "bytes": 217,
        "sha256": "56cd0974cae79f49ecaec4a02936bcabed2a4c8d8b6a780bf4a94ccbf344a78b"
    },
    "res09-hymt2-native/assets/originals/hf/base/special_tokens_map.json": {
        "bytes": 431,
        "sha256": "c6571f2ee67c36fa93d7f688ee6fd43f5b84784e895f3e6a4eb8c2657379758e"
    },
    "res09-hymt2-native/assets/originals/hf/base/tokenizer_config.json": {
        "bytes": 37763,
        "sha256": "1fffdb809549222938f4a732645dd984c7c0b2973d592c2d01e05425274317da"
    },
    "res09-hymt2-native/assets/originals/hf/gguf/HY-MT2-7B-Q8_0.gguf.lfs-pointer.txt": {
        "bytes": 135,
        "sha256": "8b3189b2a4c6d7e57a72f47fff0e195b8d346fbeb87d0090c5c7c007541afd86"
    },
    "res09-hymt2-native/assets/originals/hf/gguf/LICENSE.txt": {
        "bytes": 11635,
        "sha256": "746750afa6af28fe4f8b326751ad2a40c700d2e5c459c0a1f6a2e76d99ace224"
    },
    "res09-hymt2-native/assets/originals/hf/gguf/README.md": {
        "bytes": 15549,
        "sha256": "a26a497d39c536a6cf10ff033ae2ba2baf7edf23f37a92cb259519602ef21d5e"
    },
    "res09-hymt2-native/assets/originals/runtime-notices/LICENSE-curl": {
        "bytes": 1062,
        "sha256": "55f407e7e7100c3188c8988374f472e0a7c0ecaf7ee3ff4796ea391274cc346d"
    },
    "res09-hymt2-native/assets/originals/runtime-notices/LICENSE-httplib": {
        "bytes": 1095,
        "sha256": "d5eab7ee2adb2247b367450741f932c6820a883a45ea682a4e2588a8d28b88e9"
    },
    "res09-hymt2-native/assets/originals/runtime-notices/LICENSE-jsonhpp": {
        "bytes": 1096,
        "sha256": "61e08da79c44061654015ce6b0c4061c23ee1dd18237fbf09e9bfda3c0ea2831"
    },
    "res09-hymt2-native/assets/originals/runtime-notices/LICENSE-linenoise": {
        "bytes": 1498,
        "sha256": "6d7830bc0b53fa551168ef13b12e27073f451edd751d4b4b2ff03442cfe77378"
    },
    "res09-hymt2-native/assets/originals/runtime-notices/LLAMA_LICENSE.txt": {
        "bytes": 1078,
        "sha256": "e562a2ddfaf8280537795ac5ecd34e3012b6582a147ef69ba6a6a5c08c84757d"
    }
}
EXACT_FILES = 1029  # The actual upload count, not a general larger entry allowance.
DEADLINE = time.monotonic() + 240
MAX_EXPANDED, MAX_MEMBER = 128 * 1024**2, 32 * 1024**2
MAX_ORIGINALS, MAX_JSON = 64 * 1024**2, 8 * 1024**2
MAX_META, CHUNK, SHARD_CHUNKS = 512 * 1024, 6144, 128
MAX_SHARDS, MAX_FRAME = 128, 16384
ROOT = Path(__file__).resolve().parents[2]

def require(condition, message):
    if not condition:
        raise ValueError(message)

def unique(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "Duplicate JSON key.")
        result[key] = value
    return result

def decode(raw):
    return json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique,
        parse_constant=lambda value: (_ for _ in ()).throw(ValueError(value)))

def encoded(value):
    return (json.dumps(value, ensure_ascii=True, allow_nan=False, indent=2) + "\n").encode("ascii")

def fingerprint(raw):
    return dict(bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest())

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, newurl):
        return None

def read_bounded(response, maximum):
    data = bytearray()
    reader = getattr(response, "read1", response.read)
    while True:
        require(time.monotonic() < DEADLINE, "The fixed collection deadline expired.")
        block = reader(min(65536, maximum + 1 - len(data)))
        require(time.monotonic() < DEADLINE, "The fixed collection deadline expired.")
        if not block:
            return bytes(data)
        data.extend(block)
        require(len(data) <= maximum, "A response exceeded its byte bound.")

def open_api(path, archive_bytes=0):
    allowed = {
        "/actions/runs/" + str(RUN),
        "/actions/runs/" + str(RUN) + "/attempts/" + str(ATTEMPT) + "/jobs?per_page=100",
        "/actions/artifacts/" + str(ARTIFACT["id"]),
        "/actions/artifacts/" + str(ARTIFACT["id"]) + "/zip",
    }
    require(path in allowed and archive_bytes in (0, ARTIFACT["bytes"])
            and bool(archive_bytes) == path.endswith("/zip"), "Invalid fixed API read.")
    request = urllib.request.Request("https://api.github.com/repos/" + REPOSITORY + path,
        headers={"Authorization": "Bearer " + os.environ["GH_READ_TOKEN"],
                 "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect)
    try:
        response = opener.open(request, timeout=25)
    except urllib.error.HTTPError as error:
        if not archive_bytes or error.code not in (301, 302, 303, 307, 308):
            raise
        location = error.headers.get("Location", "")
        error.close()
        parsed = urllib.parse.urlsplit(location)
        host = (parsed.hostname or "").lower()
        require(parsed.scheme == "https" and not parsed.username and not parsed.password
                and parsed.port in (None, 443) and not parsed.fragment
                and (host.endswith(".blob.core.windows.net")
                     or host.endswith(".actions.githubusercontent.com")),
                "The archive redirect is outside the admitted artifact hosts.")
        # The repository token is absent from the signed URL request; the same
        # NoRedirect opener refuses any additional redirect.
        with opener.open(urllib.request.Request(location), timeout=25) as body:
            return read_bounded(body, archive_bytes)
    with response:
        return read_bounded(response, archive_bytes or 1024**2)

def validate_binding(run, jobs, artifact):
    require(type(run["id"]) is int and run["id"] == RUN and run["head_sha"] == CONTROL
            and run["head_branch"] == BRANCH and type(run["run_attempt"]) is int
            and run["run_attempt"] == ATTEMPT and run["status"] == "completed"
            and run["conclusion"] == "failure" and run["event"] == "push"
            and run["path"] == WORKFLOW and run["pull_requests"] == [],
            "The completed failed run, attempt or workflow changed.")
    require(type(jobs["total_count"]) is int and jobs["total_count"] == len(JOBS)
            and len(jobs["jobs"]) == len(JOBS),
            "The original attempt-specific job inventory changed.")
    seen = set()
    for job in jobs["jobs"]:
        require(type(job["id"]) is int and job["id"] in JOBS and job["id"] not in seen,
                "An original attempt-specific job is missing, repeated or foreign.")
        seen.add(job["id"])
        name, conclusion = JOBS[job["id"]]
        require(job["run_id"] == RUN and job["head_sha"] == CONTROL
                and job["head_branch"] == BRANCH
                and type(job["run_attempt"]) is int and job["run_attempt"] == ATTEMPT
                and job["name"] == name and job["status"] == "completed"
                and job["conclusion"] == conclusion,
                "An original completed job identity or conclusion changed.")
    owner = artifact["workflow_run"]
    require(type(artifact["id"]) is int and artifact["id"] == ARTIFACT["id"]
            and artifact["name"] == ARTIFACT["name"] and artifact["size_in_bytes"] == ARTIFACT["bytes"]
            and artifact["digest"] == "sha256:" + ARTIFACT["sha256"]
            and artifact["expired"] is False and owner["id"] == RUN
            and owner["head_sha"] == CONTROL and owner["head_branch"] == BRANCH,
            "The fixed native artifact identity changed.")

def source_identity():
    expected = os.environ.get("GITHUB_SHA", "")
    require(len(expected) == 40 and all(c in "0123456789abcdef" for c in expected),
            "The collector requires its literal selected source commit.")
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    env.update(GIT_NO_LAZY_FETCH="1", GIT_TERMINAL_PROMPT="0", GIT_OPTIONAL_LOCKS="0")
    def git(*args):
        raw = subprocess.check_output(["git", "--no-replace-objects", "-c", "core.fsmonitor=false",
            "-C", str(ROOT), *args], env=env, timeout=20)
        require(len(raw) <= 1024**2, "The collector source inventory exceeds its bound.")
        return raw.decode("utf-8").strip()
    require(git("rev-parse", "HEAD") == expected, "The collector source commit changed.")
    paths = (".github/workflows", "carr-library/src", "carr-library/bootstrap",
             "carr-library/scripts", "carr-library/tests", "carr-library/packaging",
             "carr-library/pyproject.toml")
    require(not git("status", "--porcelain=v1", "--untracked-files=all",
                    "--ignored=matching", "--", *paths),
            "The collector executable source contains changed or extra files.")
    return dict(commit=expected, tree=git("rev-parse", "HEAD^{tree}"), clean=True)


def read_binding():
    run = decode(open_api("/actions/runs/" + str(RUN)))
    jobs = decode(open_api("/actions/runs/" + str(RUN) + "/attempts/"
                           + str(ATTEMPT) + "/jobs?per_page=100"))
    artifact = decode(open_api("/actions/artifacts/" + str(ARTIFACT["id"])))
    validate_binding(run, jobs, artifact)
    result = dict(run=run, jobs=jobs, artifact=artifact)
    require(len(encoded(result)) <= MAX_META, "The complete API observation exceeds its bound.")
    return result

def selected_path(name):
    """Only the original producer's public text/JSON/log/notices upload scope."""
    path = PurePosixPath(name)
    parts = path.parts
    if name in FIXED_METADATA:
        return True
    if len(parts) >= 2 and parts[0] == "res09-hymt2-evidence":
        return path.suffix in (".json", ".log")
    if len(parts) >= 2 and parts[0] == "res09-hymt2-native":
        if len(parts) == 2:
            return path.suffix in (".json", ".log")
        if parts[1] == "probe":
            return path.suffix in (".json", ".txt")
        if parts[1] in ("metadata", "readiness") and len(parts) == 3:
            return path.suffix == ".json"
    return False


def read_archive(raw, pin):
    require(type(raw) is bytes and len(raw) == pin["bytes"]
            and hashlib.sha256(raw).hexdigest() == pin["sha256"],
            "The complete ZIP differs from its fixed authenticated digest.")
    selected, inventory, seen = {}, [], set()
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        entries = archive.infolist()
        require(len(entries) == EXACT_FILES,
                "The original exact1029 ordinary-file inventory changed.")
        require(sum(item.file_size for item in entries) <= MAX_EXPANDED,
                "The archive exceeds its unchanged expanded byte bound.")
        # Complete count/name/type/size admission precedes the first payload read.
        for item in entries:
            path = PurePosixPath(item.filename)
            mode = stat.S_IFMT(item.external_attr >> 16)
            require(item.orig_filename == item.filename and item.filename == str(path)
                    and item.filename.casefold() not in seen and not path.is_absolute()
                    and 1 <= len(path.parts) <= 16 and len(item.filename) <= 512
                    and all(part not in ("", ".", "..") and ":" not in part for part in path.parts)
                    and "\\" not in item.filename and "\x00" not in item.filename
                    and not item.flag_bits & 1 and not item.is_dir()
                    and item.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                    and mode in (0, stat.S_IFREG) and 0 <= item.file_size <= MAX_MEMBER,
                    "An original ZIP member is ambiguous, nonordinary or outside its bounds.")
            seen.add(item.filename.casefold())
        require(len(raw) + sum(item.file_size for item in entries
                              if selected_path(item.filename)) <= MAX_ORIGINALS,
                "The declared selected originals and whole archive exceed their unchanged total bound.")
        for item in entries:
            keep = selected_path(item.filename)
            # Every member reaches CRC-checked EOF. Only admitted original
            # evidence is retained. No archive member is extracted or executed.
            digest, size, payload = hashlib.sha256(), 0, bytearray()
            with archive.open(item) as stream:
                while True:
                    require(time.monotonic() < DEADLINE, "The fixed collection deadline expired.")
                    block = stream.read(min(65536, item.file_size + 1 - size))
                    require(time.monotonic() < DEADLINE, "The fixed collection deadline expired.")
                    if not block:
                        break
                    size += len(block)
                    require(size <= item.file_size, "An original member length changed.")
                    digest.update(block)
                    if keep:
                        payload.extend(block)
            require(size == item.file_size, "An original member length changed.")
            inventory.append(dict(path=item.filename, bytes=size, sha256=digest.hexdigest(),
                                  crc32=item.CRC, crc_verified=True, selected=keep))
            if keep:
                selected[item.filename] = bytes(payload)
    require(OUTER_PATH in selected, "The original failed outer receipt is absent.")
    require(ARCHIVE_PATH not in selected, "The whole archive transfer name collided.")
    selected[ARCHIVE_PATH] = raw
    require(sum(len(body) for body in selected.values()) <= MAX_ORIGINALS,
            "The complete selected originals and archive exceed their unchanged total bound.")
    return selected, inventory


def validate_originals(selected):
    for name, expected in EXPECTED_SOURCE.items():
        require(name in selected and fingerprint(selected[name]) == expected,
                "An original source/outer file differs from the actual primary evidence.")
    for name, expected in FIXED_METADATA.items():
        if name in selected:
            require(fingerprint(selected[name]) == expected,
                    "A present original metadata or notice differs from its fixed source lock.")
    final = decode(selected[OUTER_PATH])
    require(final["schema"] == "res09-hymt2-receiver/1" and final["phase"] == "native"
            and final["status"] == "FAIL" and final["quality_acceptance"] == "NOT_ACCEPTED",
            "The original failed outer receipt was changed or relabelled.")
    before = final["identity_before"]
    require(before == final["identity_after"] and before["control_commit"] == CONTROL
            and before["control_tree"] == CONTROL_TREE
            and before["product"]["commit"] == PRODUCT["commit"]
            and before["product"]["tree"] == PRODUCT["tree"]
            and before["product"]["application_source_tree"] == PRODUCT["source_tree"],
            "The original product or control identity changed.")
    return final


def transfer_rows(manifest):
    # Each identity appears once: complete member inventory plus the whole ZIP.
    # Avoid duplicating1029 path/hash records just to plan bounded output shards.
    return [manifest["whole_archive"], *(
        row for row in manifest["archive_inventory"] if row["selected"])]


def build_manifest(selected, inventory, collector):
    final = validate_originals(selected)
    require(fingerprint(selected[ARCHIVE_PATH]) == {
                "bytes": ARTIFACT["bytes"], "sha256": ARTIFACT["sha256"]},
            "The admitted whole archive changed before manifest construction.")
    require(len(inventory) == EXACT_FILES and len({row["path"] for row in inventory}) == EXACT_FILES,
            "The complete ordinary-file archive inventory changed.")
    require({ARCHIVE_PATH, *(row["path"] for row in inventory if row["selected"])} == set(selected),
            "The selected original inventory is incomplete or foreign.")
    archive = dict(path=ARCHIVE_PATH, **fingerprint(selected[ARCHIVE_PATH]))
    records = [dict(row) for row in inventory]
    chunk_total = 0
    for row in [archive, *(row for row in records if row["selected"])]:
        raw = selected[row["path"]]
        require(fingerprint(raw) == {"bytes": row["bytes"], "sha256": row["sha256"]},
                "An original inventory body changed before manifest construction.")
        row["chunks"] = (len(raw) + CHUNK - 1) // CHUNK
        row["first_chunk"] = chunk_total
        chunk_total += row["chunks"]
    shards = (chunk_total + SHARD_CHUNKS - 1) // SHARD_CHUNKS
    require(1 <= shards <= MAX_SHARDS, "The complete fixed shard plan exceeds its bound.")
    manifest = dict(schema="res09-hymt2-artifact-original-collection/1",
        status="COLLECTED_EXACT_ARTIFACT_ORIGINALS", repository=REPOSITORY,
        source_run=RUN, source_attempt=ATTEMPT, source_job=JOB, source_control=CONTROL,
        source_control_tree=CONTROL_TREE, source_branch=BRANCH, artifact=ARTIFACT,
        collector=collector, product=PRODUCT, whole_archive=archive,
        original_final_status=final["status"], native_acceptance="NOT_READMITTED_BY_COLLECTOR",
        quality_acceptance="NOT_ACCEPTED", complete_product_acceptance="NOT_ESTABLISHED",
        primary_job_log=dict(
            proof_commit="eaad23877c2dc932465e1a39062563011c95f10b",
            path="carr-library/docs/evidence/hy-mt2-prospective-native-20261204/actual-6fb8/windows/primary.log",
            bytes=814731, sha256="f88f1224fb5ab76038ea14a70ceb09d97507ed499a37cb69d8ee93115c9fc86b"),
        archive_inventory=records,
        original_source_hashes=EXPECTED_SOURCE,
        fixed_metadata_originals={name: dict(status="PRESENT" if name in selected else "ABSENT",
                                            **expected)
                                  for name, expected in FIXED_METADATA.items()},
        files=len(selected), chunks=chunk_total, shard_chunks=SHARD_CHUNKS, shards=shards,
        archive_extraction="NOT_RUN", archive_member_execution="NOT_RUN",
        model_runtime_or_native_operations="NOT_RUN")
    require(len(encoded(manifest)) <= MAX_META, "The complete collection manifest exceeds its bound.")
    return manifest


def emit(kind, value):
    require(kind in ("HYMT2_ARCHIVE_META_CHUNK", "HYMT2_ARCHIVE_ORIGINAL_CHUNK",
                     "HYMT2_ARCHIVE_SHARD", "HYMT2_ARCHIVE_COLLECTION"),
            "An unadmitted collector frame was requested.")
    line = kind + " " + json.dumps(value, ensure_ascii=True, allow_nan=False, separators=(",", ":")) + "\n"
    require(len(line.encode("ascii")) <= MAX_FRAME, "A complete collector frame exceeds its bound.")
    require(sys.stdout.write(line) == len(line), "An original collector frame write was short.")
    sys.stdout.flush()

def emit_metadata(name, raw):
    require(name in ("manifest.json", "binding-before.json", "binding-after.json")
            and type(raw) is bytes and len(raw) <= MAX_META, "An unadmitted metadata original was requested.")
    chunks = max(1, (len(raw) + CHUNK - 1) // CHUNK)
    for index in range(chunks):
        emit("HYMT2_ARCHIVE_META_CHUNK", dict(path=name, index=index, chunks=chunks,
            **fingerprint(raw), data_base64=base64.b64encode(raw[index*CHUNK:(index+1)*CHUNK]).decode("ascii")))

def emit_shard(manifest, selected, shard):
    require(type(shard) is int and 0 <= shard < manifest["shards"],
            "An unadmitted original shard was requested.")
    manifest_hash = hashlib.sha256(encoded(manifest)).hexdigest()
    start, end = shard * SHARD_CHUNKS, min((shard + 1) * SHARD_CHUNKS, manifest["chunks"])
    emit("HYMT2_ARCHIVE_SHARD", dict(shard=shard, shards=manifest["shards"],
        first_chunk=start, end_chunk=end, manifest_sha256=manifest_hash,
        source_run=RUN, source_attempt=ATTEMPT, source_control=CONTROL, artifact=ARTIFACT))
    emitted, raw_bytes = 0, 0
    for file in transfer_rows(manifest):
        raw = selected[file["path"]]
        require(fingerprint(raw) == {"bytes": file["bytes"], "sha256": file["sha256"]},
                "An admitted original changed before emission.")
        for index in range(file["chunks"]):
            number = file["first_chunk"] + index
            if start <= number < end:
                block = raw[index*CHUNK:(index+1)*CHUNK]
                emit("HYMT2_ARCHIVE_ORIGINAL_CHUNK", dict(path=file["path"], index=index,
                    chunks=file["chunks"], bytes=file["bytes"], sha256=file["sha256"],
                    global_chunk=number, shard=shard, shards=manifest["shards"],
                    manifest_sha256=manifest_hash, data_base64=base64.b64encode(block).decode("ascii")))
                emitted += 1
                raw_bytes += len(block)
    require(emitted == end - start and raw_bytes <= SHARD_CHUNKS * CHUNK,
            "The complete original shard was not emitted.")
    emit("HYMT2_ARCHIVE_COLLECTION", dict(status="COLLECTED_EXACT_ORIGINAL_SHARD",
        shard=shard, shards=manifest["shards"], chunks=emitted, raw_bytes=raw_bytes,
        manifest_sha256=manifest_hash, original_final_status="FAIL",
        native_acceptance="NOT_READMITTED_BY_COLLECTOR", source_run=RUN, source_attempt=ATTEMPT))

def write_plan(shards):
    require(type(shards) is int and 1 <= shards <= MAX_SHARDS, "The shard plan exceeds its bound.")
    path, temp = Path(os.environ["GITHUB_OUTPUT"]), Path(os.environ["RUNNER_TEMP"]).resolve(strict=True)
    require(path == path.resolve(strict=True) and path.is_relative_to(temp)
            and not path.is_symlink() and stat.S_ISREG(path.stat().st_mode)
            and path.stat().st_nlink == 1, "The fixed GitHub output file is indirect or outside runner temp.")
    line = "shards=" + json.dumps(list(range(shards)), separators=(",", ":")) + "\n"
    with path.open("a", encoding="ascii", newline="") as stream:
        require(stream.write(line) == len(line), "The fixed shard-plan write was short.")

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phase", choices=("inspect", "shard"), required=True)
    parser.add_argument("--shard", type=int)
    args = parser.parse_args(argv)
    require((args.phase == "inspect" and args.shard is None)
            or (args.phase == "shard" and type(args.shard) is int and 0 <= args.shard < MAX_SHARDS),
            "Only the fixed complete collection or one bounded shard is admitted.")
    collector = source_identity()
    before = read_binding()
    raw = open_api("/actions/artifacts/" + str(ARTIFACT["id"]) + "/zip", ARTIFACT["bytes"])
    selected, inventory = read_archive(raw, ARTIFACT)
    manifest = build_manifest(selected, inventory, collector)
    after = read_binding()
    require(source_identity() == collector, "The collector source identity changed.")
    # These are separately labelled API observations, never reserialized copies
    # of original archive members.
    if args.phase == "inspect":
        emit_metadata("binding-before.json", encoded(before))
        emit_metadata("binding-after.json", encoded(after))
        emit_metadata("manifest.json", encoded(manifest))
        write_plan(manifest["shards"])
        emit("HYMT2_ARCHIVE_COLLECTION", dict(status="COLLECTED_EXACT_ORIGINAL_INVENTORY",
            source_run=RUN, source_attempt=ATTEMPT, files=len(selected), shards=manifest["shards"],
            manifest_sha256=hashlib.sha256(encoded(manifest)).hexdigest(),
            original_final_status="FAIL", native_acceptance="NOT_READMITTED_BY_COLLECTOR"))
    else:
        emit_shard(manifest, selected, args.shard)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
