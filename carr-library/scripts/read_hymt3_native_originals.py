"""Read one fixed completed Hy-MT3 artifact without extracting a member.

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
# Actual terminal API observations are fixed here; archive contents, native
# protocol and quality remain separate observations and admission decisions.
RUN, ATTEMPT, JOB = 47363159997, 1, 145145799370
RUN_CONCLUSION = "success"
JOBS = {
    145145799370: ("source (windows, windows-2022, 3.11.9, 340)", "success"),
    145145800050: ("source (linux, ubuntu-24.04, 3.11.18, 75)", "success"),
}
ARTIFACT = {
    "id": 15858987627,
    "name": "res09-hymt3-readme-dual-eos-windows-b884def79fb04474301e5ad85ba6aa60c48d4afe-1",
    "bytes": 1778484,
    "sha256": "49dcb8960025940eddbc6d21d931ad0a673b41a7a28dc79d76fabce12154c274",
}
CONTROL = "b884def79fb04474301e5ad85ba6aa60c48d4afe"
CONTROL_TREE = "55878ea612a366c35e5d6d03c7aaac7632118960"
BRANCH = "verification/res09-hymt3-qualification-fixture-native-20261204"
WORKFLOW = ".github/workflows/res09-hymt3-qualification.yml"
JOB_NAME = "source (windows, windows-2022, 3.11.9, 340)"
OTHER_JOB_NAME = "source (linux, ubuntu-24.04, 3.11.18, 75)"
PRODUCT = {
    "commit": "d5849eb878a165af5b0c29e10a7204253796c6fa",
    "tree": "8c36dba0a83123d72825ad9ae5fbd96689877d42",
    "source_tree": "832bfac916a5b0eb40007cdb0031b9f9670eab10",
}
PRODUCER = {
    "receiver_blob": "729a10af7afb8ee4d7ae93968cc41b2085346c27",
    "workflow_blob": "68db3edf6d58b618df3d173f8afc2f03fc97d306",
    "source_manifest_blob": "37beae1b221358788aa6eb2492cfd2598fc4cf71",
    "source_manifest_sha256": "4142fcd0eb2e55aeb09ddd82b1ea3ff6994018c7bdd15d8fda4c11547573b91c",
    "owner_blob": "25a320c3aceeac0c4b44b1ced26848b268e88311",
    "probe_blob": "1bc046d4e5beb59576167bd408b85988474e05d3",
    "model_blob": "24b0018594f4f77b414beeb13adbb94fe4fbdf17",
    "source_lock_blob": "b5698e79180eb75efa6246fa672d08760013e68d",
    "source_lock_sha256": "286a5de22bcf37ab47efccd59a637035f36d4bdb18e1b21b8b97f3458ce5f135",
}
ARCHIVE_PATH = "artifact.zip"
OUTER_PATH = "res09-hymt3-evidence/native.json"
# Current six whole modules produce these 29 source originals plus native.json.
# The exact bytes are observed only in the fixed future artifact.
SOURCE_PATHS = [
    "res09-hymt3-evidence/common-00/child.json",
    "res09-hymt3-evidence/common-00/required.process.json",
    "res09-hymt3-evidence/common-00/required.stderr.log",
    "res09-hymt3-evidence/common-00/required.stdout.log",
    "res09-hymt3-evidence/common-01/child.json",
    "res09-hymt3-evidence/common-01/required.process.json",
    "res09-hymt3-evidence/common-01/required.stderr.log",
    "res09-hymt3-evidence/common-01/required.stdout.log",
    "res09-hymt3-evidence/common-02/child.json",
    "res09-hymt3-evidence/common-02/required.process.json",
    "res09-hymt3-evidence/common-02/required.stderr.log",
    "res09-hymt3-evidence/common-02/required.stdout.log",
    "res09-hymt3-evidence/common-03/child.json",
    "res09-hymt3-evidence/common-03/required.process.json",
    "res09-hymt3-evidence/common-03/required.stderr.log",
    "res09-hymt3-evidence/common-03/required.stdout.log",
    "res09-hymt3-evidence/common.json",
    "res09-hymt3-evidence/final.json",
    "res09-hymt3-evidence/identity.json",
    "res09-hymt3-evidence/loopback-00/child.json",
    "res09-hymt3-evidence/loopback-00/required.process.json",
    "res09-hymt3-evidence/loopback-00/required.stderr.log",
    "res09-hymt3-evidence/loopback-00/required.stdout.log",
    "res09-hymt3-evidence/loopback.json",
    "res09-hymt3-evidence/native.json",
    "res09-hymt3-evidence/oracles-00/child.json",
    "res09-hymt3-evidence/oracles-00/required.process.json",
    "res09-hymt3-evidence/oracles-00/required.stderr.log",
    "res09-hymt3-evidence/oracles-00/required.stdout.log",
    "res09-hymt3-evidence/oracles.json"
]
FIXED_METADATA = {
    "res09-hymt3-native/assets/originals/hf/base/LICENSE.txt": {
        "bytes": 9673,
        "sha256": "974b62424d5627567283a4808181293e3ea53894cea7e75341d8e9f5f1b874cc"
    },
    "res09-hymt3-native/assets/originals/hf/base/README.md": {
        "bytes": 21221,
        "sha256": "dcba51d1b15ba208a4646ba96440ddae40ba748402051e7c738d20267fca575a"
    },
    "res09-hymt3-native/assets/originals/hf/base/chat_template.jinja": {
        "bytes": 662,
        "sha256": "788ac16c5d7bfefc28655928ad524c8f378a44cb24d24fb125d6a5859b167677"
    },
    "res09-hymt3-native/assets/originals/hf/base/config.json": {
        "bytes": 1349,
        "sha256": "fde831b202d5e43429c43a425d9d3d139e9453502a2dd84f64e362fa0dac983a"
    },
    "res09-hymt3-native/assets/originals/hf/base/generation_config.json": {
        "bytes": 217,
        "sha256": "f786ed6734246caf78549360455c8bd56f6a8dae891a8e276235edb4a02bef47"
    },
    "res09-hymt3-native/assets/originals/hf/base/special_tokens_map.json": {
        "bytes": 431,
        "sha256": "c6571f2ee67c36fa93d7f688ee6fd43f5b84784e895f3e6a4eb8c2657379758e"
    },
    "res09-hymt3-native/assets/originals/hf/base/tokenizer_config.json": {
        "bytes": 37763,
        "sha256": "1fffdb809549222938f4a732645dd984c7c0b2973d592c2d01e05425274317da"
    },
    "res09-hymt3-native/assets/originals/hf/gguf/Hy-MT3-7B-Q8_0.gguf.lfs-pointer.txt": {
        "bytes": 135,
        "sha256": "42c683ed8f4e7d5fd26fc6ce7d73024b019a2232e3415b471da2a5b1e15303ce"
    },
    "res09-hymt3-native/assets/originals/hf/gguf/LICENSE.txt": {
        "bytes": 9673,
        "sha256": "974b62424d5627567283a4808181293e3ea53894cea7e75341d8e9f5f1b874cc"
    },
    "res09-hymt3-native/assets/originals/hf/gguf/README.md": {
        "bytes": 21327,
        "sha256": "1403a13dc3fcf02af77bc90894bb9b424ba39c663812d7400b36201b98f2da4b"
    },
    "res09-hymt3-native/assets/originals/inspection.json": {
        "bytes": 83897,
        "sha256": "9bfcd45380f69d9e0de251f31d6b242e9c42abfdda9c1d4553f5189642f32cc3"
    },
    "res09-hymt3-native/assets/originals/runtime-inventory.json": {
        "bytes": 8644,
        "sha256": "4a34c8d3a61750be4460d7fe98f5b4723e615603c90004c53106e20f2c2e46d7"
    },
    "res09-hymt3-native/assets/originals/runtime-notices/LICENSE-curl": {
        "bytes": 1062,
        "sha256": "55f407e7e7100c3188c8988374f472e0a7c0ecaf7ee3ff4796ea391274cc346d"
    },
    "res09-hymt3-native/assets/originals/runtime-notices/LICENSE-httplib": {
        "bytes": 1095,
        "sha256": "d5eab7ee2adb2247b367450741f932c6820a883a45ea682a4e2588a8d28b88e9"
    },
    "res09-hymt3-native/assets/originals/runtime-notices/LICENSE-jsonhpp": {
        "bytes": 1096,
        "sha256": "61e08da79c44061654015ce6b0c4061c23ee1dd18237fbf09e9bfda3c0ea2831"
    },
    "res09-hymt3-native/assets/originals/runtime-notices/LICENSE-linenoise": {
        "bytes": 1498,
        "sha256": "6d7830bc0b53fa551168ef13b12e27073f451edd751d4b4b2ff03442cfe77378"
    },
    "res09-hymt3-native/assets/originals/runtime-source/LLAMA_LICENSE.txt": {
        "bytes": 1078,
        "sha256": "e562a2ddfaf8280537795ac5ecd34e3012b6582a147ef69ba6a6a5c08c84757d"
    }
}
OTHER_PATHS = [
    "res09-hymt3-evidence/base-runtime.json",
    "res09-hymt3-evidence/compile-original.json",
    "res09-hymt3-evidence/filelock-install-original.json",
    "res09-hymt3-evidence/native-command.process.json",
    "res09-hymt3-evidence/native-command.stderr.log",
    "res09-hymt3-evidence/native-command.stdout.log",
    "res09-hymt3-evidence/runner-resources-after-native-owner.json",
    "res09-hymt3-evidence/runner-resources-before-native-acquisition.json",
    "res09-hymt3-evidence/windows-runtime-acquisition.json",
    "res09-hymt3-native/evaluation-recipe-input.json",
    "res09-hymt3-native/invocation.json",
    "res09-hymt3-native/metadata/effective-native-tokens.json",
    "res09-hymt3-native/metadata/gguf.json",
    "res09-hymt3-native/probe.process.json",
    "res09-hymt3-native/probe.stderr.log",
    "res09-hymt3-native/probe.stdout.log",
    "res09-hymt3-native/probe/runtime-evidence.json",
    "res09-hymt3-native/provenance.json",
    "res09-hymt3-native/qualification.json",
    "res09-hymt3-native/readiness/health.response.json",
    "res09-hymt3-native/readiness/loaded-tokens-after.stderr.log",
    "res09-hymt3-native/readiness/loaded-tokens-after.stdout.log",
    "res09-hymt3-native/readiness/loaded-tokens.stderr.log",
    "res09-hymt3-native/readiness/loaded-tokens.stdout.log",
    "res09-hymt3-native/readiness/models.response.json",
    "res09-hymt3-native/server.stderr.log",
    "res09-hymt3-native/server.stdout.log"
]
CASE_FILES = ["completion.exchange.json","completion.request.json","completion.response.json","original-case.json","output.txt","result.json","source.txt","token_without.exchange.json","token_without.request.json","token_without.response.json"]
CASE_IDS = tuple(prefix + format(number, '03d') for prefix, count in
                 (('Q', 32), ('H', 8), ('T', 8)) for number in range(1, count + 1))
EXPECTED_PATHS = frozenset((*SOURCE_PATHS, *FIXED_METADATA, *OTHER_PATHS,
    *(f'res09-hymt3-native/probe/{direction}-{identifier}/{name}'
      for direction in ('en-uk', 'uk-en') for identifier in CASE_IDS for name in CASE_FILES)))
EXPECTED_PATHS_SHA256 = "96f1a77232f33221dd310c941682eb8a1889f11dd8cdf54898b45a30f1903f2a"
EXPECTED_COMPLETE_FILES = 1034
RECIPE_ID = "hymt3-readme-hf-dual-eos-absent-eom-v1"
RECIPE_INPUT = {"bytes": 769, "sha256": "478e6e23fcdd996c607e9f48e1fbeb57da32a9964037541708936e9005da227f"}
SAMPLING = {"temperature": 0.7, "seed": 42, "top_k": 20, "top_p": 0.6,
            "min_p": 0.0, "repeat_penalty": 1.05, "presence_penalty": 0.0,
            "frequency_penalty": 0.0, "repeat_last_n": 2048}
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

def require_inventory_config():
    require(len(EXPECTED_PATHS) == EXPECTED_COMPLETE_FILES
            and hashlib.sha256(("\n".join(sorted(EXPECTED_PATHS)) + "\n").encode("ascii")).hexdigest()
                == EXPECTED_PATHS_SHA256,
            "The fixed source-derived Hy3 path inventory changed.")


def require_pins():
    require(type(RUN) is int and RUN > 0 and type(ATTEMPT) is int and ATTEMPT > 0
            and type(JOB) is int and JOB > 0
            and RUN_CONCLUSION in ("success", "failure", "cancelled", "timed_out"),
            "Actual terminal run, attempt, owner or conclusion remains UNBOUND.")
    require(type(JOBS) is dict and len(JOBS) == 2 and JOB in JOBS
            and all(type(key) is int and key > 0 and type(value) is tuple
                    and len(value) == 2 and value[1] in ("success", "failure", "cancelled", "timed_out")
                    for key, value in JOBS.items())
            and {row[0] for row in JOBS.values()} == {JOB_NAME, OTHER_JOB_NAME}
            and JOBS[JOB][0] == JOB_NAME,
            "The exact terminal attempt job inventory remains UNBOUND.")
    require(type(ARTIFACT) is dict and set(ARTIFACT) == {"id", "name", "bytes", "sha256"}
            and type(ARTIFACT["id"]) is int and ARTIFACT["id"] > 0
            and type(ARTIFACT["bytes"]) is int and 0 < ARTIFACT["bytes"] <= MAX_ORIGINALS
            and type(ARTIFACT["sha256"]) is str and len(ARTIFACT["sha256"]) == 64
            and all(c in "0123456789abcdef" for c in ARTIFACT["sha256"])
            and ARTIFACT["name"] == "res09-hymt3-readme-dual-eos-windows-" + CONTROL + "-" + str(ATTEMPT),
            "The complete actual native artifact identity remains UNBOUND.")
    require_inventory_config()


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
    require_pins()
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
    require_pins()
    require(type(run["id"]) is int and run["id"] == RUN and run["head_sha"] == CONTROL
            and run["head_branch"] == BRANCH and type(run["run_attempt"]) is int
            and run["run_attempt"] == ATTEMPT and run["status"] == "completed"
            and run["conclusion"] == RUN_CONCLUSION and run["event"] == "push"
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
    """Every named original is data, including all four raw loaded-token logs."""
    return name in EXPECTED_PATHS


def read_archive(raw, pin):
    require_inventory_config()
    require(type(raw) is bytes and len(raw) == pin["bytes"]
            and hashlib.sha256(raw).hexdigest() == pin["sha256"],
            "The complete ZIP differs from its fixed authenticated digest.")
    selected, inventory, seen = {}, [], set()
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        entries = archive.infolist()
        require(1 <= len(entries) <= EXPECTED_COMPLETE_FILES,
                "The finite source-derived ordinary-file count is outside its bound.")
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
        observed_paths = {item.filename for item in entries}
        require(observed_paths <= EXPECTED_PATHS,
                "The exact source-derived allowed path set changed.")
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
    require_inventory_config()
    paths = {row["path"] for row in inventory}
    require(1 <= len(inventory) <= EXPECTED_COMPLETE_FILES
            and len(paths) == len(inventory) and paths <= EXPECTED_PATHS,
            "The captured exact path inventory changed.")
    partial = paths != EXPECTED_PATHS
    require(set(selected) == paths | {ARCHIVE_PATH},
            "The captured original selection is missing or contains a foreign path.")
    for row in inventory:
        name = row["path"]
        require(row["selected"] is True and row["crc_verified"] is True
                and fingerprint(selected[name]) == {"bytes": row["bytes"], "sha256": row["sha256"]},
                "An original file differs from its captured ZIP inventory.")
    for name, expected in FIXED_METADATA.items():
        if name in selected:
            require(fingerprint(selected[name]) == expected,
                    "An original metadata or notice differs from the fixed Hy3 source lock.")
    if OUTER_PATH not in selected:
        return {"status": "ABSENT", "outer_original": "ABSENT_IN_EXACT_PARTIAL_ARTIFACT",
                "quality_acceptance": "NOT_ACCEPTED"}
    final = decode(selected[OUTER_PATH])
    require(type(final) is dict and final.get("schema") == "res09-hymt3-receiver/1"
            and final.get("phase") == "native" and final.get("status") in ("PASS", "FAIL")
            and final.get("quality_acceptance") == "NOT_ACCEPTED",
            "The original current outer schema, phase or status changed.")
    before = final.get("identity_before")
    require(before is not None or (partial and final["status"] == "FAIL"),
            "The original complete outer identity is absent.")
    if before is not None:
        require(before["control_commit"] == CONTROL and before["control_tree"] == CONTROL_TREE
                and before["product"]["commit"] == PRODUCT["commit"]
                and before["product"]["tree"] == PRODUCT["tree"]
                and before["product"]["application_source_tree"] == PRODUCT["source_tree"],
                "The original current product or control identity changed.")
    # A failed original may itself report a changed/missing final identity.
    # Preserve that evidence; equality is an observation, not recovery admission.
    recipe = final.get("evaluation_recipe")
    require(recipe is not None or (partial and final["status"] == "FAIL"),
            "The original complete outer recipe is absent.")
    if recipe is not None:
        require(recipe.get("id") == RECIPE_ID and recipe.get("sampling") == SAMPLING
                and all(type(recipe["sampling"][key]) in (int, float)
                        for key in SAMPLING)
                and {key: recipe["input"][key] for key in ("bytes", "sha256")} == RECIPE_INPUT
                and recipe.get("quality_acceptance") == "NOT_ACCEPTED",
                "The original explicit Hy3 README and dual-EOS recipe changed.")
    return final


def original_observations(selected, final):
    """Retain availability and original declarations without native readmission."""
    prefix = "res09-hymt3-native/"
    observations = {}
    for name, schema in (("qualification.json", "res09-hymt3-source-qualification/1"),
                         ("probe/runtime-evidence.json", "res09-hymt3-native-probe/1")):
        path = prefix + name
        if path not in selected:
            observations[name] = {"original": "ABSENT"}
            continue
        try:
            value = decode(selected[path])
            observations[name] = {"original": "PRESENT", **fingerprint(selected[path]),
                "schema": value.get("schema") if type(value) is dict else None,
                "expected_schema_observed": type(value) is dict and value.get("schema") == schema,
                "status": value.get("status") if type(value) is dict else None,
                "quality_acceptance": value.get("quality_acceptance") if type(value) is dict else None}
        except (ValueError, UnicodeError) as error:
            observations[name] = {"original": "PRESENT_UNPARSED", **fingerprint(selected[path]),
                                  "parse_error_type": type(error).__name__}
    observations["outer_before_after_identity_equal"] = (
        final.get("identity_before") is not None
        and final.get("identity_before") == final.get("identity_after"))
    observations["raw_loaded_token_snapshots"] = {
        path: (dict(original="PRESENT", **fingerprint(selected[path])) if path in selected
               else {"original": "ABSENT"})
        for path in sorted(EXPECTED_PATHS) if "/readiness/loaded-tokens" in path}
    observations["directional_case_files"] = {
        direction + "-" + identifier: {
            "present": [name for name in CASE_FILES
                        if prefix + "probe/" + direction + "-" + identifier + "/" + name in selected],
            "missing": [name for name in CASE_FILES
                        if prefix + "probe/" + direction + "-" + identifier + "/" + name not in selected]}
        for direction in ("en-uk", "uk-en") for identifier in CASE_IDS}
    return observations

def transfer_rows(manifest):
    # Each identity appears once: complete member inventory plus the whole ZIP.
    # Avoid duplicating the complete path/hash records just to plan bounded output shards.
    return [manifest["whole_archive"], *(
        row for row in manifest["archive_inventory"] if row["selected"])]


def build_manifest(selected, inventory, authority, collector):
    final = validate_originals(selected, inventory, authority)
    observations = original_observations(selected, final)
    require(fingerprint(selected[ARCHIVE_PATH]) == {
                "bytes": ARTIFACT["bytes"], "sha256": ARTIFACT["sha256"]},
            "The admitted whole archive changed before manifest construction.")
    require(1 <= len(inventory) <= EXPECTED_COMPLETE_FILES
            and len({row["path"] for row in inventory}) == len(inventory),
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
    manifest = dict(schema="res09-hymt3-artifact-original-collection/1",
        status="COLLECTED_EXACT_ARTIFACT_ORIGINALS", repository=REPOSITORY,
        source_run=RUN, source_attempt=ATTEMPT, source_job=JOB, source_control=CONTROL,
        source_control_tree=CONTROL_TREE, source_branch=BRANCH, artifact=ARTIFACT,
        collector=collector, product=PRODUCT, whole_archive=archive,
        original_final_status=final["status"], native_acceptance="NOT_READMITTED_BY_COLLECTOR",
        quality_acceptance="NOT_ACCEPTED", complete_product_acceptance="NOT_ESTABLISHED",
        source_acceptance="NOT_READMITTED_BY_COLLECTOR",
        primary_job_log=dict(status="NOT_REQUESTED", attempts=0,
            reason="Reviewed parent framing can exceed the connector response; no failed transport attempt.",
            terminal_api_proof="See exact binding-before.json and binding-after.json"),
        source_derived_expected_inventory=dict(count=EXPECTED_COMPLETE_FILES,
            sorted_paths_sha256=EXPECTED_PATHS_SHA256, producer=PRODUCER,
            expectation_is_observation=False),
        archive_inventory_observation="CAPTURED_AFTER_WHOLE_ZIP_AUTHENTICATION_AND_CLOSED_CRC_READS",
        observed_archive_mode=("COMPLETE_DECLARED_PATHSET"
            if {row["path"] for row in inventory} == EXPECTED_PATHS else "PARTIAL_DECLARED_PATHSET"),
        complete_declared_pathset_present={row["path"] for row in inventory} == EXPECTED_PATHS,
        missing_declared_originals=sorted(EXPECTED_PATHS - {row["path"] for row in inventory}),
        original_receipt_observations=observations,
        actual_observed_archive_files=len(inventory),
        captured_inventory_sha256=authority,
        archive_inventory=records,
        original_source_hashes={name: fingerprint(selected[name]) for name in SOURCE_PATHS if name in selected},
        missing_source_originals=[name for name in SOURCE_PATHS if name not in selected],
        fixed_metadata_originals={name: dict(status="PRESENT" if name in selected else "ABSENT",
                                            **expected)
                                  for name, expected in FIXED_METADATA.items()},
        files=len(selected), chunks=chunk_total, shard_chunks=SHARD_CHUNKS, shards=shards,
        archive_extraction="NOT_RUN", archive_member_execution="NOT_RUN",
        model_runtime_or_native_operations="NOT_RUN")
    require(len(encoded(manifest)) <= MAX_META, "The complete collection manifest exceeds its bound.")
    return manifest


def emit(kind, value):
    require(kind in ("HYMT3_ARCHIVE_META_CHUNK", "HYMT3_ARCHIVE_ORIGINAL_CHUNK",
                     "HYMT3_ARCHIVE_SHARD", "HYMT3_ARCHIVE_COLLECTION"),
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
        emit("HYMT3_ARCHIVE_META_CHUNK", dict(path=name, index=index, chunks=chunks,
            **fingerprint(raw), data_base64=base64.b64encode(raw[index*CHUNK:(index+1)*CHUNK]).decode("ascii")))

def emit_shard(manifest, selected, shard):
    require(type(shard) is int and 0 <= shard < manifest["shards"],
            "An unadmitted original shard was requested.")
    manifest_hash = hashlib.sha256(encoded(manifest)).hexdigest()
    start, end = shard * SHARD_CHUNKS, min((shard + 1) * SHARD_CHUNKS, manifest["chunks"])
    emit("HYMT3_ARCHIVE_SHARD", dict(shard=shard, shards=manifest["shards"],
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
                emit("HYMT3_ARCHIVE_ORIGINAL_CHUNK", dict(path=file["path"], index=index,
                    chunks=file["chunks"], bytes=file["bytes"], sha256=file["sha256"],
                    global_chunk=number, shard=shard, shards=manifest["shards"],
                    manifest_sha256=manifest_hash, data_base64=base64.b64encode(block).decode("ascii")))
                emitted += 1
                raw_bytes += len(block)
    require(emitted == end - start and raw_bytes <= SHARD_CHUNKS * CHUNK,
            "The complete original shard was not emitted.")
    emit("HYMT3_ARCHIVE_COLLECTION", dict(status="COLLECTED_EXACT_ORIGINAL_SHARD",
        shard=shard, shards=manifest["shards"], chunks=emitted, raw_bytes=raw_bytes,
        manifest_sha256=manifest_hash, original_final_status=manifest["original_final_status"],
        native_acceptance="NOT_READMITTED_BY_COLLECTOR", source_run=RUN, source_attempt=ATTEMPT))

def write_plan(shards, manifest_sha256):
    require(type(shards) is int and 1 <= shards <= MAX_SHARDS, "The shard plan exceeds its bound.")
    require(type(manifest_sha256) is str and len(manifest_sha256) == 64
            and all(c in "0123456789abcdef" for c in manifest_sha256),
            "The captured manifest digest is not an exact SHA256.")
    path, temp = Path(os.environ["GITHUB_OUTPUT"]), Path(os.environ["RUNNER_TEMP"]).resolve(strict=True)
    require(path == path.resolve(strict=True) and path.is_relative_to(temp)
            and not path.is_symlink() and stat.S_ISREG(path.stat().st_mode)
            and path.stat().st_nlink == 1, "The fixed GitHub output file is indirect or outside runner temp.")
    line = ("shards=" + json.dumps(list(range(shards)), separators=(",", ":")) + "\n"
            + "manifest_sha256=" + manifest_sha256 + "\n")
    with path.open("a", encoding="ascii", newline="") as stream:
        require(stream.write(line) == len(line), "The fixed shard-plan write was short.")

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phase", choices=("inspect", "shard"), required=True)
    parser.add_argument("--shard", type=int)
    parser.add_argument("--manifest-sha256")
    args = parser.parse_args(argv)
    require((args.phase == "inspect" and args.shard is None and args.manifest_sha256 is None)
            or (args.phase == "shard" and type(args.shard) is int and 0 <= args.shard < MAX_SHARDS
                and type(args.manifest_sha256) is str and len(args.manifest_sha256) == 64
                and all(c in "0123456789abcdef" for c in args.manifest_sha256)),
            "Only fixed inventory discovery or a digest-bound bounded shard is admitted.")
    require_pins()
    collector = source_identity()
    before = read_binding()
    raw = open_api("/actions/artifacts/" + str(ARTIFACT["id"]) + "/zip", ARTIFACT["bytes"])
    selected, inventory, authority = read_archive(raw, ARTIFACT)
    manifest = build_manifest(selected, inventory, authority, collector)
    manifest_sha256 = hashlib.sha256(encoded(manifest)).hexdigest()
    require(args.phase != "shard" or args.manifest_sha256 == manifest_sha256,
            "The reproduced manifest differs from the inspected closed inventory.")
    after = read_binding()
    require(source_identity() == collector, "The collector source identity changed.")
    # These are separately labelled API observations, never reserialized copies
    # of original archive members.
    if args.phase == "inspect":
        emit_metadata("binding-before.json", encoded(before))
        emit_metadata("binding-after.json", encoded(after))
        emit_metadata("manifest.json", encoded(manifest))
        write_plan(manifest["shards"], manifest_sha256)
        emit("HYMT3_ARCHIVE_COLLECTION", dict(status="COLLECTED_EXACT_ORIGINAL_INVENTORY",
            source_run=RUN, source_attempt=ATTEMPT, files=len(selected), shards=manifest["shards"],
            manifest_sha256=hashlib.sha256(encoded(manifest)).hexdigest(),
            original_final_status=manifest["original_final_status"], native_acceptance="NOT_READMITTED_BY_COLLECTOR"))
    else:
        emit_shard(manifest, selected, args.shard)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
