"""Read one fixed completed greedy Hy-MT2 artifact without extracting a member.

Collection success authenticates original bytes only. The original outer and
inner results remain separate from independent source/native/quality acceptance.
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
RUN, ATTEMPT, JOB = 47318410825, 1, 144991292990
CONTROL = "2f6174267d24560f76cc282147e5227c9e54ff52"
CONTROL_TREE = "7e9034fc866288f8d484c4272059b999f4829c35"
BRANCH = "verification/res09-hymt2-greedy-native-20261204"
WORKFLOW = ".github/workflows/res09-hymt2-source.yml"
JOB_NAME = "source (windows, windows-2022, 3.11.9, 340)"
JOBS = {
    144991292990: (JOB_NAME, "success"),
    144991292482: ("source (linux, ubuntu-24.04, 3.11.18, 75)", "success"),
}
ARTIFACT = {
    "id": 15836191005,
    "name": "res09-hymt2-greedy-windows-2f6174267d24560f76cc282147e5227c9e54ff52-1",
    "bytes": 1671629,
    "sha256": "298528a3e5b636a512ea2e1b673e4b7d9f4879fd6ade443dde130602168ea53c",
}
PRODUCT = {
    "commit": "2236079cb9979eca4833bfa293b02c2c60523247",
    "tree": "5eb3fe67062dd340c6397588354fa5a027ecf44d",
    "source_tree": "1464dcdd4e47c9a48332ddd58ce7ce174c28fe7c",
}
ARCHIVE_PATH = "artifact.zip"
OUTER_PATH = "res09-hymt2-evidence/native.json"
# These 30 names are expected from the current complete source81 producer.
# Their current bytes are captured from this exact ZIP, never borrowed from an older run.
SOURCE_PATHS = (
    "res09-hymt2-evidence/common-00/child.json",
    "res09-hymt2-evidence/common-00/required.process.json",
    "res09-hymt2-evidence/common-00/required.stderr.log",
    "res09-hymt2-evidence/common-00/required.stdout.log",
    "res09-hymt2-evidence/common-01/child.json",
    "res09-hymt2-evidence/common-01/required.process.json",
    "res09-hymt2-evidence/common-01/required.stderr.log",
    "res09-hymt2-evidence/common-01/required.stdout.log",
    "res09-hymt2-evidence/common-02/child.json",
    "res09-hymt2-evidence/common-02/required.process.json",
    "res09-hymt2-evidence/common-02/required.stderr.log",
    "res09-hymt2-evidence/common-02/required.stdout.log",
    "res09-hymt2-evidence/common-03/child.json",
    "res09-hymt2-evidence/common-03/required.process.json",
    "res09-hymt2-evidence/common-03/required.stderr.log",
    "res09-hymt2-evidence/common-03/required.stdout.log",
    "res09-hymt2-evidence/common.json",
    "res09-hymt2-evidence/final.json",
    "res09-hymt2-evidence/identity.json",
    "res09-hymt2-evidence/loopback-00/child.json",
    "res09-hymt2-evidence/loopback-00/required.process.json",
    "res09-hymt2-evidence/loopback-00/required.stderr.log",
    "res09-hymt2-evidence/loopback-00/required.stdout.log",
    "res09-hymt2-evidence/loopback.json",
    "res09-hymt2-evidence/native.json",
    "res09-hymt2-evidence/oracles-00/child.json",
    "res09-hymt2-evidence/oracles-00/required.process.json",
    "res09-hymt2-evidence/oracles-00/required.stderr.log",
    "res09-hymt2-evidence/oracles-00/required.stdout.log",
    "res09-hymt2-evidence/oracles.json",
)
# Fixed small metadata/notices from the reviewed source lock. The exact current
# expected path set includes all 17; collection never invents missing evidence.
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

# Source-derived exact inventory: the previous observed 1029 paths plus five
# producer additions. This is an expectation, not a claim about uncollected bytes.
OTHER_PATHS = (
    "res09-hymt2-evidence/base-runtime.json",
    "res09-hymt2-evidence/compile-original.json",
    "res09-hymt2-evidence/filelock-install-original.json",
    "res09-hymt2-evidence/native-command.process.json",
    "res09-hymt2-evidence/native-command.stderr.log",
    "res09-hymt2-evidence/native-command.stdout.log",
    "res09-hymt2-evidence/runner-resources-after-native-owner.json",
    "res09-hymt2-evidence/runner-resources-before-native-acquisition.json",
    "res09-hymt2-evidence/windows-runtime-acquisition.json",
    "res09-hymt2-native/evaluation-recipe-input.json",
    "res09-hymt2-native/invocation.json",
    "res09-hymt2-native/metadata/effective-native-tokens.json",
    "res09-hymt2-native/metadata/gguf.json",
    "res09-hymt2-native/probe.process.json",
    "res09-hymt2-native/probe.stderr.log",
    "res09-hymt2-native/probe.stdout.log",
    "res09-hymt2-native/probe/runtime-evidence.json",
    "res09-hymt2-native/provenance.json",
    "res09-hymt2-native/qualification.json",
    "res09-hymt2-native/readiness/health.response.json",
    "res09-hymt2-native/readiness/loaded-tokens-after.stderr.log",
    "res09-hymt2-native/readiness/loaded-tokens-after.stdout.log",
    "res09-hymt2-native/readiness/loaded-tokens.stderr.log",
    "res09-hymt2-native/readiness/loaded-tokens.stdout.log",
    "res09-hymt2-native/readiness/models.response.json",
    "res09-hymt2-native/server.stderr.log",
    "res09-hymt2-native/server.stdout.log",
)
ADDED_PATHS = (
    "res09-hymt2-evidence/common-03/child.json",
    "res09-hymt2-evidence/common-03/required.process.json",
    "res09-hymt2-evidence/common-03/required.stderr.log",
    "res09-hymt2-evidence/common-03/required.stdout.log",
    "res09-hymt2-native/evaluation-recipe-input.json",
)
CASE_FILES = ("completion.exchange.json","completion.request.json","completion.response.json","original-case.json","output.txt","result.json","source.txt","token_without.exchange.json","token_without.request.json","token_without.response.json",)
CASE_IDS = tuple(prefix + format(number, '03d') for prefix, count in
                 (('Q', 32), ('H', 8), ('T', 8)) for number in range(1, count + 1))
EXPECTED_PATHS = frozenset((*SOURCE_PATHS, *FIXED_METADATA, *OTHER_PATHS,
    *(f'res09-hymt2-native/probe/{direction}-{identifier}/{name}'
      for direction in ('en-uk', 'uk-en') for identifier in CASE_IDS for name in CASE_FILES)))
EXPECTED_PATHS_SHA256 = "6ece7ba8712631ec895cab00d3e3c4c94b5f81e4001d9385dd4c643276588886"
BASELINE_INVENTORY = {
    "path": "carr-library/docs/evidence/hy-mt2-prospective-native-20261204/collected-807718/collector/manifest.json",
    "bytes": 333223,
    "sha256": "8f8e2bba92223f1b5f29f9023b703dcb49e31cb7a332f6b5abc4ed1a6f76489b",
    "blob": "4063099ee779188a37a76ed514114046a44b5255",
    "commit": "31c565bd4e17f4a49171b7ddd41824b36c2ee9d3"
}
RECIPE_ID = 'hymt2-greedy-temperature-0-v1'
RECIPE_INPUT = {'bytes': 1182, 'sha256': '31745c6fd6780d4c03c87a6272e32f719f67e478aaf6a089d7313b3ed8158cb4'}
EXACT_FILES = 1034  # Source-derived expectation; the actual count is observed only after collection.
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
            and run["conclusion"] == "success" and run["event"] == "push"
            and run["path"] == WORKFLOW and run["pull_requests"] == [],
            "The completed current run, attempt or workflow changed.")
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
                "The source-derived exact1034 ordinary-file inventory changed.")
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
        require(len(EXPECTED_PATHS) == EXACT_FILES
                and hashlib.sha256(("\n".join(sorted(EXPECTED_PATHS)) + "\n").encode("ascii")).hexdigest()
                    == EXPECTED_PATHS_SHA256
                and {item.filename for item in entries} == EXPECTED_PATHS,
                "The source-derived exact expected path set changed.")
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
    require(OUTER_PATH in selected, "The original current outer receipt is absent.")
    require(ARCHIVE_PATH not in selected, "The whole archive transfer name collided.")
    selected[ARCHIVE_PATH] = raw
    require(sum(len(body) for body in selected.values()) <= MAX_ORIGINALS,
            "The complete selected originals and archive exceed their unchanged total bound.")
    # Capture a separate immutable digest only after ZIP readers have closed.
    authority = hashlib.sha256(encoded(inventory)).hexdigest()
    return selected, inventory, authority


def validate_originals(selected, inventory, authority):
    require(type(authority) is str and len(authority) == 64
            and hashlib.sha256(encoded(inventory)).hexdigest() == authority,
            "The captured complete inventory authority changed.")
    require(len(inventory) == EXACT_FILES
            and {row["path"] for row in inventory} == EXPECTED_PATHS,
            "The captured exact path inventory changed.")
    index = {row["path"]: row for row in inventory}
    for name in SOURCE_PATHS:
        row = index[name]
        require(name in selected and row["selected"] is True and row["crc_verified"] is True
                and fingerprint(selected[name]) == {"bytes": row["bytes"], "sha256": row["sha256"]},
                "An original source/outer file differs from its captured ZIP inventory.")
    for name, expected in FIXED_METADATA.items():
        require(name in selected and fingerprint(selected[name]) == expected,
                "An original metadata or notice differs from its fixed source lock.")
    final = decode(selected[OUTER_PATH])
    require(final["schema"] == "res09-hymt2-receiver/1" and final["phase"] == "native"
            and final["status"] == "PASS" and final["quality_acceptance"] == "NOT_ACCEPTED",
            "The original current outer receipt was changed or relabelled.")
    before = final["identity_before"]
    require(before == final["identity_after"] and before["control_commit"] == CONTROL
            and before["control_tree"] == CONTROL_TREE
            and before["product"]["commit"] == PRODUCT["commit"]
            and before["product"]["tree"] == PRODUCT["tree"]
            and before["product"]["application_source_tree"] == PRODUCT["source_tree"],
            "The original product or control identity changed.")
    recipe = final["evaluation_recipe"]
    require(recipe["id"] == RECIPE_ID and recipe["sampling"]["temperature"] == 0
            and not isinstance(recipe["sampling"]["temperature"], bool)
            and {key: recipe["input"][key] for key in ("bytes", "sha256")} == RECIPE_INPUT
            and recipe["quality_acceptance"] == "NOT_ACCEPTED",
            "The original explicitly selected greedy recipe changed.")
    return final


def transfer_rows(manifest):
    # Each identity appears once: complete member inventory plus the whole ZIP.
    # Avoid duplicating the complete path/hash records just to plan bounded output shards.
    return [manifest["whole_archive"], *(
        row for row in manifest["archive_inventory"] if row["selected"])]


def build_manifest(selected, inventory, authority, collector):
    final = validate_originals(selected, inventory, authority)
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
        source_acceptance="NOT_READMITTED_BY_COLLECTOR",
        primary_job_log=dict(status="NOT_REQUESTED", attempts=0,
            reason="Reviewed parent framing can exceed the connector response; no failed transport attempt.",
            terminal_api_proof="33fbd96360f0aebd9a59e6744a8159c39bd3c9a9"),
        source_derived_expected_inventory=dict(count=EXACT_FILES,
            sorted_paths_sha256=EXPECTED_PATHS_SHA256, baseline=BASELINE_INVENTORY,
            additions=list(ADDED_PATHS), expectation_is_observation=False),
        actual_observed_archive_files=len(inventory),
        captured_inventory_sha256=authority,
        archive_inventory=records,
        original_source_hashes={name: fingerprint(selected[name]) for name in SOURCE_PATHS},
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
        manifest_sha256=manifest_hash, original_final_status=manifest["original_final_status"],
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
    selected, inventory, authority = read_archive(raw, ARTIFACT)
    manifest = build_manifest(selected, inventory, authority, collector)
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
            original_final_status=manifest["original_final_status"], native_acceptance="NOT_READMITTED_BY_COLLECTOR"))
    else:
        emit_shard(manifest, selected, args.shard)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
