"""Data-only recovery of one exact installed MADLAD7 v2 Actions artifact.

No build, model import, inference, source execution, publication or repair.
Producer Windows path strings remain inert JSON. Only new local output paths
are resolved. Complete original archive and kit bytes are never recompressed.
Linguistic acceptance belongs to the separate private-publication authority.
"""
import base64
import codecs
import hashlib
import json
import math
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import re
import shutil
import stat
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
import zipfile

REPOSITORY = "Oleksii-debug/AudioTacticalFPS"
API = "https://api.github.com/repos/" + REPOSITORY
AUTHORITY_SCHEMA = "resonance-madlad7-v2-installed-owner-artifact-authority/1"
RESULT_SCHEMA = "resonance-madlad7-v2-installed-owner-artifact-materialization/1"
WORKFLOW = ".github/workflows/resonance-madlad7-v2-installed-owner.yml"
APP = "016373a0dbb7270d5f2da8ba45112a91b4d784fa"
TREE = "a3f2de3c828f153484be9fb28efb37d6c1051203"
APPLICATION = {"commit": APP, "tree": TREE, "wheel_bytes": 2737463,
    "wheel_sha256": "24099299ef97b68aef58129c2f2faab49bb934a9a0e2805cdaba1b6d3a556b46"}
ENGINE = "madlad7-ct2-cpu-v2"
PROTOCOL = "madlad7b-ct2-translation/2"
ALIAS = "madlad7b-mt-bt-int8_float32-3a41f00-translation-v1"
PROFILE_ID = "madlad7-local-v2"
PROFILE_NAME = "Local MADLAD7 translation v2"
ENDPOINT = "http://127.0.0.1:18093"
CORE_SHA256 = "ced48052532214f63c62468261cd9dd0ebd64b62038fecb74ead1feb094fb508"
RECIPE_SHA256 = "9b87f6a61af2d572090c4f58a5035e72f5c4b054aef8afbd7e39d8a216352efb"
GEOMETRY_SHA256 = "5c2ec4dc58b32badf31847969f356f09bd65febc6eb73ef38281db52b2e77e56"
MODEL = {"repository": "Nextcloud-AI/madlad400-7b-mt-bt-ct2-int8_float32",
    "revision": "3a41f00d28a9018ca7106a47c5bb789f1b237718", "bytes": 8312279065,
    "sha256": "028675a47ec8a287161d24c01a62796595124d48e9972eacba4b08150ef09ba5"}
RUNTIME = {"ctranslate2": "4.9.1", "sentencepiece": "0.2.3",
    "device": "cpu", "compute_type": "int8_float32", "intra_threads": 2, "inter_threads": 1}
KIT_NAME = "Resonance-MADLAD7-V2-Owner-Kit.zip"
KIT_MEMBER = "delivered-kit/" + KIT_NAME
GUIDE_NAME = "MADLAD7_V2_OWNER_SETUP.txt"
KIT_MANIFEST = "madlad7-v2-kit.json"
SUPPORT = "tools/madlad7-v2-setup/"
MAX_DOWNLOAD = 320 * 1024**2
MAX_AUTHORED = 256 * 1024**2
MAX_INVENTORY = 16 * 1024**2
MAX_EXPANDED = MAX_AUTHORED + MAX_INVENTORY
MAX_MEMBER = 64 * 1024**2
MAX_RECEIPT = 16 * 1024**2
MAX_FILES = 2001
MAX_ENTRIES = 4096
TEXT_SUFFIXES = frozenset((".json", ".jsonl", ".txt", ".log", ".iss", ".xml",
                           ".md", ".csv", ".html", ".stdout", ".stderr"))
AUTHORITY_FIELDS = frozenset(("schema", "repository", "actual", "artifact", "producer"))

def require(value, message):
    if not value:
        raise RuntimeError(message)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def unique(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "Duplicate JSON field in the original receipt.")
        result[key] = value
    return result


def bad_constant(value):
    raise ValueError("Nonfinite JSON value in the original receipt.")


def decode(raw):
    # Parse a view of admitted Unicode text; the original BOM and byte encoding
    # remain unchanged in the retained file and its exact hash identity.
    return json.loads(raw.decode(text_encoding(raw), errors="strict"),
                      object_pairs_hook=unique, parse_constant=bad_constant)


def encoded(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True,
                      separators=(",", ":"), allow_nan=False).encode("ascii")


def identity(raw):
    return {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}


def blob(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()


def hex_value(value, length):
    return type(value) is str and re.fullmatch("[0-9a-f]{" + str(length) + "}", value) is not None


def integer(value, lower, upper):
    return type(value) is int and lower <= value <= upper


def row(value, *, maximum=MAX_MEMBER):
    require(type(value) is dict and set(value) >= {"bytes", "sha256"}
            and integer(value["bytes"], 0, maximum) and hex_value(value["sha256"], 64),
            "An exact original byte identity is missing.")
    return {"bytes": value["bytes"], "sha256": value["sha256"]}


def remaining(deadline):
    require(type(deadline) in (float, int) and math.isfinite(deadline),
            "A finite monotonic deadline is required.")
    seconds = deadline - time.monotonic()
    if seconds <= 0:
        raise TimeoutError("The complete data-only materialization deadline expired.")
    return seconds


def ordinary(path, *, directory=False):
    path = Path(path).absolute()
    for parent in (path, *path.parents):
        info = parent.lstat()
        require(not stat.S_ISLNK(info.st_mode)
                and not getattr(info, "st_file_attributes", 0) & 0x400,
                "A local materialization path is linked.")
    info = path.stat()
    require(stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode),
            "A local materialization entry has the wrong type.")
    if not directory:
        require(info.st_nlink == 1, "A local materialization file is hardlinked.")
    return info


def stamp(info):
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def read_exact(path, expected, *, deadline):
    expected = row(expected)
    before = ordinary(path)
    require(before.st_size == expected["bytes"], "A retained file size changed.")
    with Path(path).open("rb") as stream:
        require(stamp(os.fstat(stream.fileno())) == stamp(before), "A retained file changed before read.")
        raw = stream.read(expected["bytes"] + 1)
    require(stamp(ordinary(path)) == stamp(before) and identity(raw) == expected,
            "A complete retained original changed.")
    remaining(deadline)
    return raw


def file_identity(path, *, maximum, deadline):
    before = ordinary(path)
    require(0 <= before.st_size <= maximum, "A complete retained file exceeds its bound.")
    checksum, count = hashlib.sha256(), 0
    with Path(path).open("rb") as stream:
        require(stamp(os.fstat(stream.fileno())) == stamp(before), "A retained file changed before hashing.")
        while block := stream.read(1024**2):
            count += len(block)
            require(count <= maximum, "A retained file grew while hashing.")
            checksum.update(block)
            remaining(deadline)
    require(count == before.st_size and stamp(ordinary(path)) == stamp(before),
            "A retained file changed while hashing.")
    return {"bytes": count, "sha256": checksum.hexdigest()}


def write_new(path, raw):
    ordinary(Path(path).parent, directory=True)
    with Path(path).open("xb") as stream:
        require(stream.write(raw) == len(raw), "A local original write was incomplete.")
        stream.flush()
    require(ordinary(path).st_size == len(raw), "A local original write changed size.")


def relative(name, *, directory=False):
    require(type(name) is str and 0 < len(name) <= 512 and "\0" not in name
            and "\\" not in name, "An archive path is not an admitted relative name.")
    value = name[:-1] if directory and name.endswith("/") else name
    path = PurePosixPath(value)
    require(value and not path.is_absolute() and not PureWindowsPath(value).drive
            and str(path) == value and all(part not in ("", ".", "..") for part in path.parts),
            "An archive path escapes the new data directory.")
    for part in path.parts:
        require(not any(char in part for char in '<>:"|?*') and not part.endswith((" ", "."))
                and part.split(".")[0].upper() not in
                    {"CON", "PRN", "AUX", "NUL", *("COM"+str(i) for i in range(1, 10)),
                     *("LPT"+str(i) for i in range(1, 10))},
                "An archive name is not portable ordinary data.")
    return value


def admitted_authority(authority):
    require(type(authority) is dict and set(authority) == AUTHORITY_FIELDS
            and authority["schema"] == AUTHORITY_SCHEMA and authority["repository"] == REPOSITORY,
            "The exact installed-owner artifact authority is unbound.")
    actual, artifact, producer = (authority[key] for key in ("actual", "artifact", "producer"))
    require(type(actual) is dict and set(actual) ==
                {"qualifier", "tree", "run_id", "job_id", "attempt"}
            and hex_value(actual["qualifier"], 40) and hex_value(actual["tree"], 40)
            and all(integer(actual[key], 1, 2**63-1) for key in ("run_id", "job_id", "attempt")),
            "The exact installed run, job, attempt or Git identity is unbound.")
    require(type(artifact) is dict and set(artifact) == {"id", "name", "bytes", "sha256"}
            and integer(artifact["id"], 1, 2**63-1) and integer(artifact["bytes"], 1, MAX_DOWNLOAD)
            and hex_value(artifact["sha256"], 64)
            and artifact["name"] == "madlad7-v2-installed-owner-evidence-" + str(actual["run_id"]),
            "The exact installed artifact identity is unbound.")
    require(type(producer) is dict and set(producer) == {"workflow_path", "workflow_blob"}
            and producer["workflow_path"] == WORKFLOW and hex_value(producer["workflow_blob"], 40),
            "The exact installed-owner producer workflow is unbound.")
    return json.loads(encoded(authority))


def api_json(path, *, opener, token, deadline):
    request = Request(API + path,
        headers={"Authorization": "Bearer " + token, "Accept": "application/vnd.github+json",
                 "X-GitHub-Api-Version": "2022-11-28",
                 "User-Agent": "Resonance-original-Setup-observation"})
    try:
        with opener.open(request, timeout=min(30, remaining(deadline))) as response:
            require(response.status == 200, "Original public execution metadata was not returned.")
            raw_metadata = response.read(1024**2 + 1)
    except HTTPError as error:
        error.close()
        raise RuntimeError("Original public execution metadata request failed.") from None
    except (URLError, TimeoutError, OSError):
        raise RuntimeError("Original public execution metadata was not retrieved.") from None
    remaining(deadline)
    require(len(raw_metadata) <= 1024**2, "Execution metadata exceeds the fixed bound.")
    value = decode(raw_metadata)
    require(type(value) is dict, "Execution metadata is not an object.")
    return value, raw_metadata


def execution_metadata(authority, *, opener, token, deadline, output):
    actual, artifact, producer = (authority[key] for key in ("actual", "artifact", "producer"))
    paths = {
        "run": "/actions/runs/" + str(actual["run_id"]),
        "jobs": "/actions/runs/" + str(actual["run_id"]) + "/jobs?per_page=100",
        "artifact": "/actions/artifacts/" + str(artifact["id"]),
        "commit": "/git/commits/" + actual["qualifier"],
        "workflow": "/contents/" + WORKFLOW + "?ref=" + actual["qualifier"],
    }
    values, observed = {}, {}
    for name, path in paths.items():
        value, raw = api_json(path, opener=opener, token=token, deadline=deadline)
        write_new(output / (name + ".json"), raw)
        values[name], observed[name] = value, identity(raw)
    run, jobs, found, commit, workflow = (values[key] for key in paths)
    require(run["id"] == actual["run_id"] and run["head_sha"] == actual["qualifier"]
            and run["run_attempt"] == actual["attempt"] and run["status"] == "completed"
            and run["conclusion"] == "success" and run["path"] == WORKFLOW
            and run["repository"]["full_name"] == REPOSITORY,
            "The complete successful installed-owner run identity differs.")
    require(jobs["total_count"] == len(jobs["jobs"]) == 1,
            "The original installed-owner job is ambiguous.")
    job = jobs["jobs"][0]
    require(job["id"] == actual["job_id"] and job["run_id"] == actual["run_id"]
            and job["run_attempt"] == actual["attempt"] and job["head_sha"] == actual["qualifier"]
            and job["name"] == "installed-owner" and job["status"] == "completed"
            and job["conclusion"] == "success",
            "The exact installed-owner job is not completely successful.")
    steps = job["steps"]
    require(type(steps) is list and 0 < len(steps) <= 100
            and all(type(item) is dict and integer(item.get("number"), 1, 100)
                    and item.get("status") == "completed" and item.get("conclusion") == "success"
                    and type(item.get("name")) is str for item in steps)
            and len({item["number"] for item in steps}) == len(steps),
            "The original complete job steps are ambiguous or unsuccessful.")
    names = [item["name"] for item in steps]
    require(all(names.count(name) == 1 for name in REQUIRED_STEPS),
            "An installed source, model, after-audit or cleanup step is missing.")
    require(found["id"] == artifact["id"] and found["name"] == artifact["name"]
            and found["size_in_bytes"] == artifact["bytes"]
            and found["digest"] == "sha256:" + artifact["sha256"] and found["expired"] is False
            and found["workflow_run"]["id"] == actual["run_id"]
            and found["workflow_run"]["head_sha"] == actual["qualifier"],
            "The exact original installed artifact metadata differs.")
    require(commit["sha"] == actual["qualifier"] and commit["tree"]["sha"] == actual["tree"],
            "The installed qualifier commit/tree pair differs.")
    require(workflow["type"] == "file" and workflow["path"] == WORKFLOW
            and workflow["sha"] == producer["workflow_blob"] and workflow["encoding"] == "base64",
            "The installed producer workflow is not in the admitted commit.")
    source = base64.b64decode("".join(workflow["content"].split()), validate=True)
    require(0 < len(source) <= 256*1024 and blob(source) == producer["workflow_blob"],
            "The complete producer workflow bytes differ.")
    return {"metadata_originals": observed,
            "steps": [{"number": item["number"], "name": item["name"],
                       "conclusion": item["conclusion"]} for item in steps],
            "workflow": {"blob": blob(source), **identity(source)}}


def download_artifact(authority, destination, *, opener, token, deadline):
    expected = authority["artifact"]
    request = Request(API + "/actions/artifacts/" + str(expected["id"]) + "/zip",
        headers={"Authorization": "Bearer " + token, "Accept": "application/vnd.github+json",
                 "X-GitHub-Api-Version": "2022-11-28",
                 "User-Agent": "Resonance-native-research-evidence-inspection"})
    response = None
    try:
        response = opener.open(request, timeout=min(30, remaining(deadline)))
    except HTTPError as error:
        if error.code != 302:
            error.close()
            raise RuntimeError("The GitHub artifact API did not return the expected download.") from None
        location = error.headers.get("Location", "")
        error.close()
        parsed = urlsplit(location)
        require(parsed.scheme == "https" and parsed.hostname and not parsed.username
                and not parsed.password and not parsed.fragment,
                "The artifact redirect is not an ordinary HTTPS download.")
        request = Request(location, headers={"User-Agent": "Resonance-native-research-evidence-inspection"})
        try:
            response = opener.open(request, timeout=min(30, remaining(deadline)))
        except (HTTPError, URLError, TimeoutError) as error:
            if isinstance(error, HTTPError):
                error.close()
            raise RuntimeError("The original artifact object could not be retrieved.") from None
    except (URLError, TimeoutError):
        raise RuntimeError("The GitHub artifact API could not be reached.") from None
    partial = destination.with_name(destination.name + ".partial")
    try:
        with response, partial.open("xb") as outgoing:
            require(response.status == 200, "The artifact body did not return HTTP200.")
            checksum, count = hashlib.sha256(), 0
            while block := response.read(min(1024**2, expected["bytes"] + 1 - count)):
                count += len(block)
                require(count <= expected["bytes"], "The original artifact exceeds its exact size.")
                require(outgoing.write(block) == len(block), "An original artifact write was incomplete.")
                checksum.update(block)
                remaining(deadline)
            outgoing.flush()
        require(count == expected["bytes"] and checksum.hexdigest() == expected["sha256"],
                "The complete original artifact bytes differ from the exact authority.")
        require(not os.path.lexists(destination), "The original archive destination already exists.")
        partial.rename(destination)
        require(file_identity(destination, maximum=MAX_DOWNLOAD, deadline=deadline) ==
                row(expected, maximum=MAX_DOWNLOAD), "The retained original archive changed.")
    finally:
        if os.path.lexists(partial):
            ordinary(partial)
            partial.unlink()


FIXED_SOURCE_BLOBS = {
    "carr-library/scripts/qualification/madlad7_v2/madlad7_v2_core.py": "981f25b24890e91667d4529238a0a0dfc14e5276",
    "carr-library/scripts/qualification/madlad7_v2/madlad7_v2_backend.py": "49558d4678f3c14fbea9b944dd8f43453fed1e19",
    "carr-library/scripts/qualification/madlad7_v2/madlad7_v2_owner_worker.py": "abf35fbdb4343c0d5b7af2c86430a0d2b5c623dc",
    "carr-library/scripts/qualification/madlad7_v2/madlad7_owner_runtime.py": "acad0bd5c0d569a0336fc9e728772b3995b10dce",
    "carr-library/scripts/qualification/madlad7_v2/wheel_admission.py": "ac847a4319d2a62d86cfa328c3ef0ff1c9e25245",
    "carr-library/tests/qualification/test_madlad7_v2_core.py": "b48b4d4734e063e6edcb7be2c0212e438db8e2b2",
    "carr-library/tests/qualification/test_madlad7_v2_owner_worker.py": "d8e023a92d57b7575f9dc1c84311130c785de06d",
    "carr-library/tests/qualification/test_madlad7_owner_runtime.py": "92508785e88fe7212d01f56e221b6137e4d6a1b8",
    "carr-library/scripts/qualification/madlad7/prepare_madlad7_runtime.py": "734122dae8ab9d8566c6fd5456836f330b4dae5a",
    "carr-library/scripts/qualification/madlad7/wheel_admission.py": "ac847a4319d2a62d86cfa328c3ef0ff1c9e25245",
    "carr-library/tests/qualification/test_madlad7_runtime.py": "07f055dd84355ea584217e8b184bf30c771a8847",
    "carr-library/scripts/qualification/madlad7/model-input-metadata.json": "f3e3c2d96c4c6c13d5795e34ec3a83dbbdc55835",
    "carr-library/packaging/madlad7-v2-setup/setup_madlad7_translation.py.in": "3635a1ef00cf9f01c4a3158482dbfeaa94522288",
    "carr-library/packaging/madlad7-v2-setup/MADLAD7_V2_OWNER_SETUP.txt": "24ef9793825f4518e1ed587ba0d96596e0074ad4",
    "carr-library/packaging/madlad7-v2-setup/madlad7-v2-owner.ps1": "5c3c0212928297de9bc11828ad8516da2da113a8",
    "carr-library/packaging/madlad7-v2-setup/SetupMadlad7V2.cmd": "439c0b06fe0c53dcc279e88f6a08d7252371fa84",
    "carr-library/packaging/madlad7-v2-setup/StartMadlad7V2.cmd": "5e46358f981eab6dd15a10aec580c1e66de61fcd",
    "carr-library/packaging/madlad7-v2-setup/MODEL-CARD.md": "9026a1887ab01cd37b6f59a415b51774fd909c94",
    "carr-library/packaging/madlad7-v2-setup/MODEL-LICENSE.txt": "d645695673349e3947e8e5ae42332d0ac3164cd7",
    "carr-library/packaging/madlad7-v2-setup/CTRANSLATE2-LICENSE.txt": "aaa6a320e1facba1a794fdfe084ded21ee350c9b",
    "carr-library/packaging/madlad7-v2-setup/SENTENCEPIECE-LICENSE.txt": "d645695673349e3947e8e5ae42332d0ac3164cd7",
    "carr-library/packaging/madlad7-v2-setup/SENTENCEPIECE-DARTS-LICENSE.txt": "28203b3b2d937ad240a79425d6ffe15001d2a298",
    "carr-library/packaging/madlad7-v2-setup/SENTENCEPIECE-LIBSAIS-LICENSE.txt": "efb04af9daa8b1a7c8ad0afe1024f322e0825a9c",
    "carr-library/scripts/qualification/madlad7_v2/runtime-inputs.json": "f3e3c2d96c4c6c13d5795e34ec3a83dbbdc55835",
    "carr-library/scripts/qualification/madlad7_v2/original-wheel-notices.json": "2ef32ad94a52d684e2736b2cde6dafd949520234",
    "carr-library/scripts/qualification/madlad7_v2/runtime-notice-origins.json": "8f6af4f83b6d760e9ecc0de7160657fca7109dc4",
    "carr-library/packaging/build_madlad7_v2_owner_kit.py": "53793c545bd4c06ba6ce3723201b786b0adfc833",
    "carr-library/tests/qualification/test_madlad7_v2_owner_setup.py": "1a4f9a41cf19573c54442785996111fc491a42e6",
    "carr-library/scripts/qualification/madlad7_v2/probe_installed_madlad7_v2.py": "eba144fc9276e135af3e789bb960b0135299d9b9",
    "carr-library/tests/qualification/test_madlad7_v2_installed_probe.py": "ddce55ba93588bdeb8e0454b57fc0edb7c025bda",
    "carr-library/tests/qualification/test_madlad7_v2_owner_builder.py": "b7a6c2cc8e893c900819bd16f4b6d0d2dd1b7b0b",
    "carr-library/scripts/qualification/madlad7_v2/madlad7_v2_session_evidence.py": "316fc4cb38fb999cacc5f214234cdd6c46436f3b",
    "carr-library/scripts/qualification/madlad7_v2/frozen-request-geometry.json": "87c51b0af5e7844f04bd6a0d5db1714125b2b763",
    "carr-library/tests/qualification/test_madlad7_v2_session_evidence.py": "4e34a26d211ecec25e7231a93822f84bb9f36374",
    "carr-library/tests/qualification/test_madlad7_v2_native_witness.py": "9a4a900ef4cac15d920162bbddfd2ea9cbbd8206",
    "carr-library/scripts/res09_quality_cases.py": "38e65befbed5872258cb8a0da12fa882f98d9a25",
    "carr-library/src/carr_library/assistant/models.py": "a7ca04dd22ed13df3776f7c5283443a36b36285d",
    "carr-library/src/carr_library/assistant/translation_state.py": "488c9c23209933b86d266e0548064cbf8171cb5e",
    "carr-library/src/carr_library/assistant/translation_literals.py": "ae794ffb16428082e23805d9ff4a5fa0a2ebddd3",
    "carr-library/src/carr_library/assistant/translation_structure.py": "14180814455addc6e47f9dbb0bf74fa62a291078",
    "carr-library/scripts/qualification/madlad7_v2/qualify_madlad7_v2_owner.py": "b8c543511a263165108d4fff14a3429d2b7136a4",
    "carr-library/tests/qualification/test_madlad7_v2_owner_controller.py": "c5bba5efed2c26f6afae7e19b2611a9470326e84",
    "carr-library/tests/qualification/test_madlad7_v2_exports.py": "26e1639e0124f8b873053dda0067345d4aa79244",
    "carr-library/scripts/qualification/application/installed_core_identity.py": "b7f54dbcf4fb560db410516d7230cff74e5c4991",
    "carr-library/scripts/qualification/res09/qwen_loopback_boundary.ps1": "cc60a76e83f37759a5b40d90ab71b1216421cb5b",
    ".github/workflows/resonance-madlad7-v2-owner-source40.yml": "52a6c77eabb51c54b26820c53ce31d5538e9272f",
    ".github/workflows/resonance-madlad7-v2-owner-boundary62.yml": "c60688bb792a1c4245ff614a4ccf2c7a02e41a50",
    ".github/workflows/resonance-madlad7-v2-observer-source22.yml": "75d87ecaffa65c447577b5811328af8e3e80a0b2",
    "carr-library/scripts/qualification/application/prepare_retained_setup_core.py": "02a22f065235e9c599b64a1ff181023ca085044f",
    "carr-library/tests/qualification/test_madlad7_v2_installed_bundle_profiles.py": "8b745bf7f8d50e6c9cc0effc1999536943a631a0",
    "carr-library/packaging/windows-sbom.cdx.json": "9999ae35146cc13ffc070e9407829e795eb4df5f",
    "carr-library/packaging/windows-semantic-sbom.cdx.json": "a48f8fc90f7b2a42cac79c7ac88b9f59a7a91415"
}

REQUIRED_STEPS = [
    "Admit exact current sources and retain historical gates and full diagnostic acceptance",
    "Execute all154 current owner and full Setup profile contracts",
    "Materialize the exact current private Setup and its qualification",
    "Prepare the separate unchanged original CORE launch authority",
    "Install and admit the exact current Setup CORE in a fresh owned target",
    "Acquire only the four original small Windows wheels",
    "Build and reextract the exact small owner kit without model payload",
    "Run delivered model Setup then moved Start and every installed source request",
    "Recheck the complete installed current CORE and the separate original driver",
    "Always uninstall only this owned current Setup target",
    "Recheck every consumed source after the complete owned scope",
    "Retain the complete bounded original evidence inventory",
    "Preserve exact delivered kit and complete installed qualification originals"
]

MODEL_FILES = {
    "README.md": {
        "bytes": 10733,
        "sha256": "18c6b0586b759b10129e93bed4e4f7f8099aa983082d4b5875d5063b5c3aef62"
    },
    "config.json": {
        "bytes": 224,
        "sha256": "90fb54962455a4e0a0bc7235c0f063d7e46d9c1a1ae003af8059809abd6aeece"
    },
    "model.bin": {
        "bytes": 8312279065,
        "sha256": "028675a47ec8a287161d24c01a62796595124d48e9972eacba4b08150ef09ba5"
    },
    "shared_vocabulary.json": {
        "bytes": 5477099,
        "sha256": "c327551ce3ca6efc7b437e11a267f79979893332dda8a1d146e2c950815193f8"
    },
    "spiece.model": {
        "bytes": 4427844,
        "sha256": "ef11ac9a22c7503492f56d48dce53be20e339b63605983e9f27d2cd0e0f3922c"
    }
}

ORIGINAL_WHEELS = {
    "pyyaml-6.0.4-cp311-cp311-win_amd64.whl": {
        "bytes": 161819,
        "sha256": "0db75f402e99c25239003a499c214a61947b4ef5312af34711d4c63e5c179318"
    },
    "ctranslate2-4.9.1-cp311-cp311-win_amd64.whl": {
        "bytes": 23103840,
        "sha256": "29b882c2b3e30e1a93b06b551263d8e469770ae9d6b1d02d9d5c2a998b304873"
    },
    "numpy-2.4.6-cp311-cp311-win_amd64.whl": {
        "bytes": 12608406,
        "sha256": "1e254a00cdf42b1e4d5b3d68d33af63268d41340d8885df2ab6470f2e1500147"
    },
    "sentencepiece-0.2.3-cp311-cp311-win_amd64.whl": {
        "bytes": 1653925,
        "sha256": "a01e76cf49a0c1abc527c4e5fd6d3a87a3139a1d3ad2d5761567179a70805cce"
    }
}

RUNTIME_GIT = {
    "worker.py": "abf35fbdb4343c0d5b7af2c86430a0d2b5c623dc",
    "madlad7_v2_core.py": "981f25b24890e91667d4529238a0a0dfc14e5276",
    "madlad7_v2_backend.py": "49558d4678f3c14fbea9b944dd8f43453fed1e19",
    "madlad7_owner_runtime.py": "acad0bd5c0d569a0336fc9e728772b3995b10dce",
    "wheel_admission.py": "ac847a4319d2a62d86cfa328c3ef0ff1c9e25245"
}

KIT_FIXED_GIT = {
    "MADLAD7_V2_OWNER_SETUP.txt": "24ef9793825f4518e1ed587ba0d96596e0074ad4",
    "madlad7-v2-owner.ps1": "5c3c0212928297de9bc11828ad8516da2da113a8",
    "SetupMadlad7V2.cmd": "439c0b06fe0c53dcc279e88f6a08d7252371fa84",
    "StartMadlad7V2.cmd": "5e46358f981eab6dd15a10aec580c1e66de61fcd",
    "tools/madlad7-v2-setup/MODEL-CARD.md": "9026a1887ab01cd37b6f59a415b51774fd909c94",
    "tools/madlad7-v2-setup/MODEL-LICENSE.txt": "d645695673349e3947e8e5ae42332d0ac3164cd7",
    "tools/madlad7-v2-setup/CTRANSLATE2-LICENSE.txt": "aaa6a320e1facba1a794fdfe084ded21ee350c9b",
    "tools/madlad7-v2-setup/SENTENCEPIECE-LICENSE.txt": "d645695673349e3947e8e5ae42332d0ac3164cd7",
    "tools/madlad7-v2-setup/SENTENCEPIECE-DARTS-LICENSE.txt": "28203b3b2d937ad240a79425d6ffe15001d2a298",
    "tools/madlad7-v2-setup/SENTENCEPIECE-LIBSAIS-LICENSE.txt": "efb04af9daa8b1a7c8ad0afe1024f322e0825a9c",
    "tools/madlad7-v2-setup/runtime-inputs.json": "f3e3c2d96c4c6c13d5795e34ec3a83dbbdc55835",
    "tools/madlad7-v2-setup/runtime/worker.py": "abf35fbdb4343c0d5b7af2c86430a0d2b5c623dc",
    "tools/madlad7-v2-setup/runtime/madlad7_v2_core.py": "981f25b24890e91667d4529238a0a0dfc14e5276",
    "tools/madlad7-v2-setup/runtime/madlad7_v2_backend.py": "49558d4678f3c14fbea9b944dd8f43453fed1e19",
    "tools/madlad7-v2-setup/runtime/madlad7_owner_runtime.py": "acad0bd5c0d569a0336fc9e728772b3995b10dce",
    "tools/madlad7-v2-setup/runtime/wheel_admission.py": "ac847a4319d2a62d86cfa328c3ef0ff1c9e25245"
}

GATES = (
    ("source40", "resonance-madlad7-v2-owner-source40/1", 40,
     "3544871d40ee187c59c2582c854717d9894d2acb",
     (("worker", "OwnerContracts", 18), ("runtime", "OwnerRuntimeContracts", 22))),
    ("source62", "resonance-madlad7-v2-owner-boundary-source62/1", 62,
     "6ad11fbe943766044959add6443220902250f748",
     (("setup", "OwnerSetupContracts", 31), ("probe", "ProbeObservationContracts", 8),
      ("builder", "MadladV2OwnerBuilderContracts", 23))),
)


FRESH_CASES = (('worker', 'carr-library/tests/qualification/test_madlad7_v2_owner_worker.py', 'OwnerContracts', 18), ('runtime', 'carr-library/tests/qualification/test_madlad7_owner_runtime.py', 'OwnerRuntimeContracts', 22), ('setup', 'carr-library/tests/qualification/test_madlad7_v2_owner_setup.py', 'OwnerSetupContracts', 31), ('probe', 'carr-library/tests/qualification/test_madlad7_v2_installed_probe.py', 'ProbeObservationContracts', 8), ('builder', 'carr-library/tests/qualification/test_madlad7_v2_owner_builder.py', 'MadladV2OwnerBuilderContracts', 23), ('session', 'carr-library/tests/qualification/test_madlad7_v2_session_evidence.py', 'MadladV2SessionEvidenceContracts', 15), ('witness', 'carr-library/tests/qualification/test_madlad7_v2_native_witness.py', 'MadladV2NativeWitnessContracts', 7), ('controller', 'carr-library/tests/qualification/test_madlad7_v2_owner_controller.py', 'OwnerLifetimeContracts', 10), ('exports', 'carr-library/tests/qualification/test_madlad7_v2_exports.py', 'CompleteExportContracts', 14), ('bundle_profiles', 'carr-library/tests/qualification/test_madlad7_v2_installed_bundle_profiles.py', 'InstalledBundleProfileContracts', 6))
FRESH_CONTRACT_COUNT = sum(case[3] for case in FRESH_CASES)
FULL_SETUP_DEPENDENCIES = {'comtypes': '1.5.0', 'annotated-doc': '0.0.7', 'annotated-types': '0.8.0', 'anyio': '4.16.0', 'certifi': '2026.11.20', 'charset-normalizer': '3.5.3', 'colorama': '0.4.6', 'defusedxml': '0.7.1', 'fastembed': '0.9.1', 'filelock': '3.29.0', 'flatbuffers': '25.12.19', 'fsspec': '2026.9.0', 'h11': '0.16.0', 'hf-xet': '1.8.0', 'httpcore': '1.0.9', 'httpx': '0.28.1', 'huggingface-hub': '1.16.1', 'idna': '3.20', 'loguru': '0.7.3', 'lxml': '6.1.3', 'markdown-it-py': '4.3.0', 'mdurl': '0.1.2', 'mmh3': '5.3.1', 'numpy': '2.3.5', 'onnxruntime': '1.32.0', 'packaging': '26.4', 'pillow': '13.0.0', 'platformdirs': '4.10.0', 'protobuf': '7.36.2', 'py-rust-stemmers': '0.1.8', 'pydantic': '2.14.4', 'pydantic-core': '2.50.5', 'pygments': '2.21.0', 'pypdf': '7.1.1', 'pypdfium2': '5.13.0', 'python-docx': '1.2.0', 'pyyaml': '6.0.4', 'requests': '2.34.2', 'rich': '15.0.0', 'shellingham': '1.5.4', 'tokenizers': '0.23.3', 'tqdm': '4.70.1', 'typer': '0.29.3', 'typing-extensions': '4.16.0', 'typing-inspection': '0.4.5', 'urllib3': '2.8.0', 'win32-setctime': '1.2.1', 'wxpython': '4.2.4', 'bibtexparser': '2.1.0', 'pylatexenc': '2.11', 'quickjs-ng': '0.18.0.2', 'cffi': '2.1.1', 'cryptography': '50.0.2', 'pycparser': '3.12', 'py3langid': '0.4.0'}


def archive_entries(archive, *, maximum_files, maximum_expanded, allow_directories):
    entries = archive.infolist()
    require(0 < len(entries) <= MAX_ENTRIES, "The complete archive entry count exceeds its bound.")
    names, folded, total, count = set(), set(), 0, 0
    for item in entries:
        directory = item.is_dir()
        name = relative(item.filename, directory=directory)
        mode = stat.S_IFMT(item.external_attr >> 16)
        require(item.orig_filename == item.filename and not item.flag_bits & 1
                and item.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                and mode in ((0, stat.S_IFDIR) if directory else (0, stat.S_IFREG))
                and name not in names and name.casefold() not in folded
                and integer(item.file_size, 0, MAX_MEMBER),
                "An archive member is ambiguous, encrypted or nonordinary.")
        require(allow_directories or not directory, "The delivered kit has a directory member.")
        names.add(name)
        folded.add(name.casefold())
        if directory:
            require(item.file_size == 0, "A directory member contains bytes.")
        else:
            count += 1
            total += item.file_size
    require(count <= maximum_files and total <= maximum_expanded,
            "The complete archive expansion exceeds its original bound.")
    return entries


def text_encoding(raw):
    if raw.startswith(codecs.BOM_UTF8):
        encoding = "utf-8-sig"
    elif raw.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        encoding = "utf-16"
    else:
        encoding = "utf-8"
    value = raw.decode(encoding, errors="strict")
    require("\0" not in value, "A non-kit evidence member is not complete Unicode text.")
    return encoding


def extract_originals(archive_path, output, *, deadline):
    files, encodings, parsed = {}, {}, {}
    with zipfile.ZipFile(archive_path) as archive:
        entries = archive_entries(archive, maximum_files=MAX_FILES,
            maximum_expanded=MAX_EXPANDED, allow_directories=True)
        for item in entries:
            name = relative(item.filename, directory=item.is_dir())
            destination = output.joinpath(*PurePosixPath(name).parts)
            if item.is_dir():
                destination.mkdir(parents=True, exist_ok=True)
                ordinary(destination, directory=True)
                continue
            destination.parent.mkdir(parents=True, exist_ok=True)
            ordinary(destination.parent, directory=True)
            checksum, count = hashlib.sha256(), 0
            with archive.open(item) as incoming, destination.open("xb") as outgoing:
                while block := incoming.read(1024**2):
                    count += len(block)
                    require(count <= item.file_size, "An original member exceeds its declared size.")
                    require(outgoing.write(block) == len(block), "An original member write was incomplete.")
                    checksum.update(block)
                    remaining(deadline)
                outgoing.flush()
            require(count == item.file_size and ordinary(destination).st_size == count,
                    "A complete original member is truncated.")
            files[name] = {"bytes": count, "sha256": checksum.hexdigest()}
            if name == KIT_MEMBER:
                encodings[name] = "binary-kit-zip-not-in-text-transport"
                continue
            require(PurePosixPath(name).suffix.lower() in TEXT_SUFFIXES,
                    "An original non-kit member is not an admitted evidence text.")
            raw = read_exact(destination, files[name], deadline=deadline)
            encodings[name] = text_encoding(raw)
            if name.endswith(".json"):
                parsed[name] = decode(raw)
    require(KIT_MEMBER in files and sum(name.endswith(".zip") for name in files) == 1,
            "The exact delivered kit must be the sole original binary archive.")
    require("evidence-inventory.json" in files
            and files["evidence-inventory.json"]["bytes"] <= MAX_INVENTORY,
            "The complete original inventory is missing or oversized.")
    inventory = parsed["evidence-inventory.json"]
    authored = {name: value for name, value in files.items() if name != "evidence-inventory.json"}
    require(inventory["schema"] == "resonance-madlad7-v2-installed-owner-evidence-inventory/1"
            and inventory["files"] == authored
            and integer(inventory["count"], 1, 2000) and inventory["count"] == len(authored)
            and integer(inventory["bytes"], 1, MAX_AUTHORED)
            and inventory["bytes"] == sum(value["bytes"] for value in authored.values())
            and inventory["maximum_files"] == 2000
            and inventory["maximum_member_bytes"] == MAX_MEMBER
            and inventory["maximum_total_bytes"] == MAX_AUTHORED
            and inventory["controller_native_aggregate_bound"] == 160*1024**2
            and inventory["worker_sink_bound"] == 36*1024**2
            and inventory["runtime_context_member_bound"] == 16*1024**2
            and inventory["complete_original_bytes"] is True
            and inventory["model_payload_included"] is False,
            "The complete authored inventory differs from the retained original bytes.")
    return files, encodings, parsed


def validate_kit(path, kit_report, *, qualifier, work, deadline):
    require(kit_report["schema"] == "resonance-madlad7-v2-owner-kit-build/2"
            and kit_report["status"] == "KIT_READY_FOR_INSTALLED_QUALIFICATION"
            and kit_report["qualification_commit"] == qualifier
            and kit_report["application"] == APPLICATION
            and kit_report["source_before"] == kit_report["source_after"]
            and kit_report["original_inputs_unchanged"] is True
            and kit_report["model_payload_included"] is False
            and kit_report["native_setup_start_and_quality"] == "NOT_RUN",
            "The original kit-build receipt is not the exact data-only producer.")
    expected = kit_report["archive"]["members"]
    require(type(expected) is dict and len(expected) == kit_report["archive"]["member_count"] == 45
            and expected == kit_report["extracted"]["files"]
            and kit_report["archive"]["all_member_bytes_rechecked"] is True
            and kit_report["extracted"]["all_member_bytes_rechecked"] is True
            and kit_report["runtime"]["python"] == "3.11.18"
            and kit_report["original_wheels"] == kit_report["runtime"]["wheels"] == ORIGINAL_WHEELS
            and kit_report["wheel_audit"]["status"] == "PASS"
            and kit_report["wheel_audit"]["dependency_closure"]["status"] == "PASS",
            "The original complete45 kit or four-wheel identity differs.")
    expected = {relative(name): row(value) for name, value in expected.items()}
    before = file_identity(path, maximum=MAX_MEMBER, deadline=deadline)
    require(before == row(kit_report["archive"]), "The original delivered kit ZIP bytes differ.")
    original_texts = {}
    with zipfile.ZipFile(path) as archive:
        entries = archive_entries(archive, maximum_files=45,
            maximum_expanded=256*1024**2, allow_directories=False)
        require(len(entries) == 45 and {item.filename for item in entries} == set(expected)
                and sum(item.file_size for item in entries) == sum(item["bytes"] for item in expected.values()),
                "The exact complete45 nested kit member set differs.")
        for item in entries:
            wanted = expected[item.filename]
            require(item.file_size == wanted["bytes"], "A nested kit size differs from its actual receipt.")
            checksum, count, blocks = hashlib.sha256(), 0, []
            wheel_name = item.filename.removeprefix(SUPPORT + "wheels/")
            is_wheel = item.filename == SUPPORT + "wheels/" + wheel_name and wheel_name in ORIGINAL_WHEELS
            with archive.open(item) as incoming:
                while block := incoming.read(1024**2):
                    count += len(block)
                    require(count <= wanted["bytes"], "A nested kit member grew beyond its exact size.")
                    checksum.update(block)
                    if not is_wheel:
                        require(count <= MAX_RECEIPT, "A nested source/notice exceeds its bound.")
                        blocks.append(block)
                    remaining(deadline)
            require(count == wanted["bytes"] and checksum.hexdigest() == wanted["sha256"],
                    "A complete nested kit member differs from its actual byte identity.")
            if is_wheel:
                require(wanted == ORIGINAL_WHEELS[wheel_name], "An original wheel differs.")
            else:
                raw = b"".join(blocks)
                text_encoding(raw)
                original_texts[item.filename] = raw
    require(file_identity(path, maximum=MAX_MEMBER, deadline=deadline) == before,
            "The complete kit changed during data-only inspection.")
    for name, expected_git in KIT_FIXED_GIT.items():
        require(name in original_texts and blob(original_texts[name]) == expected_git,
                "A complete delivered source, notice, guide or launcher differs.")
    manifest = decode(original_texts[KIT_MANIFEST])
    lock_raw = original_texts[SUPPORT + "source-lock.json"]
    lock = decode(lock_raw)
    lock_sha = hashlib.sha256(lock_raw).hexdigest()
    model_input = {"repository": MODEL["repository"], "revision": MODEL["revision"], "files": MODEL_FILES}
    require(manifest["schema"] == "resonance-madlad7-v2-owner-kit/2"
            and manifest["engine"] == ENGINE and manifest["protocol"] == PROTOCOL
            and manifest["model_label"] == ALIAS and manifest["endpoint"] == ENDPOINT
            and manifest["profile_id"] == PROFILE_ID and manifest["profile_name"] == PROFILE_NAME
            and manifest["application"] == APPLICATION and manifest["model"] == model_input
            and manifest["recipe_sha256"] == RECIPE_SHA256 and manifest["core_sha256"] == CORE_SHA256
            and manifest["source_lock_sha256"] == kit_report["source_lock_sha256"] == lock_sha
            and manifest["model_payload_included"] is False
            and manifest["owner_setup_downloads_fixed_model"] is True
            and manifest["native_setup_start"] == "PENDING" and manifest["linguistic_quality"] == "NOT_REVIEWED"
            and manifest["files"] == {name: value for name, value in expected.items() if name != KIT_MANIFEST},
            "The original complete kit manifest differs.")
    require(lock["schema"] == "resonance-madlad7-v2-owner-source/2"
            and lock["engine"] == ENGINE and lock["protocol"] == PROTOCOL
            and lock["revision"] == ALIAS and lock["profile_id"] == PROFILE_ID
            and lock["profile_name"] == PROFILE_NAME and lock["port"] == 18093
            and lock["application"] == APPLICATION and lock["model"] == model_input
            and lock["core_sha256"] == CORE_SHA256 and lock["recipe_sha256"] == RECIPE_SHA256
            and hashlib.sha256(encoded(lock["recipe"])).hexdigest() == RECIPE_SHA256
            and lock["runtime"]["python"] == "3.11.18"
            and set(lock["runtime"]["files"]) == set(RUNTIME_GIT)
            and type(lock["notices"]) is dict and len(lock["notices"]) == 28,
            "The complete source lock does not bind the exact current recipe/runtime.")
    setup = original_texts[SUPPORT + "setup_madlad7_translation.py"]
    assignment = ("LOCK_SHA256 = '" + lock_sha + "'").encode("ascii")
    require(setup.count(assignment) == 1
            and blob(setup.replace(assignment, b"LOCK_SHA256 = '__MADLAD7_V2_SOURCE_LOCK_SHA256__'")) ==
                "3635a1ef00cf9f01c4a3158482dbfeaa94522288"
            and hashlib.sha256(setup).hexdigest() == kit_report["setup_sha256"],
            "The rendered Setup differs outside its exact original source-lock slot.")
    for name, value in lock["runtime"]["files"].items():
        require(expected[SUPPORT + "runtime/" + name] == row(value),
                "The exact runtime file map differs from its source lock.")
    for name, value in lock["notices"].items():
        require("/" not in relative(name) and expected[SUPPORT + name] == row(value),
                "A complete notice differs from its source lock.")
    components = decode(original_texts[SUPPORT + "RUNTIME_COMPONENTS.json"])
    require(identity(original_texts[SUPPORT + "RUNTIME_COMPONENTS.json"]) == kit_report["runtime_components"]
            and components["application"] == APPLICATION and components["model"] == model_input
            and components["model_payload_included"] is False
            and components["wheel_audit"] == kit_report["wheel_audit"]
            and len(components["wheel_notices"]) == 21,
            "The original wheel/notice component proof differs.")
    for name, value in components["wheel_notices"].items():
        require("/" not in relative(name) and lock["notices"][name] == row(value),
                "An original wheel notice differs from its complete component proof.")
    allowed = set(KIT_FIXED_GIT) | {KIT_MANIFEST, SUPPORT+"source-lock.json",
                                  SUPPORT+"setup_madlad7_translation.py"}
    allowed.update(SUPPORT + name for name in lock["notices"])
    allowed.update(SUPPORT + "wheels/" + name for name in ORIGINAL_WHEELS)
    require(set(expected) == allowed and len(allowed) == 45,
            "The delivered kit contains an unexplained member or model payload.")
    guide_raw = original_texts[GUIDE_NAME]
    guide_path = work / GUIDE_NAME
    write_new(guide_path, guide_raw)
    return ({"path": str(path), **before, "members": expected, "member_count": 45,
             "all_member_bytes_and_crc_verified": True, "binary_in_text_transport": False},
            {"path": str(guide_path), **identity(guide_raw), "kit_member": GUIDE_NAME},
            {"manifest": manifest, "source_lock": lock, "runtime_components": components})


GATE_SOURCE_NAMES = {
    "source40": [
        "carr-library/scripts/qualification/madlad7_v2/madlad7_v2_core.py",
        "carr-library/scripts/qualification/madlad7_v2/madlad7_v2_backend.py",
        "carr-library/scripts/qualification/madlad7_v2/madlad7_v2_owner_worker.py",
        "carr-library/scripts/qualification/madlad7_v2/madlad7_owner_runtime.py",
        "carr-library/scripts/qualification/madlad7_v2/wheel_admission.py",
        "carr-library/tests/qualification/test_madlad7_v2_core.py",
        "carr-library/tests/qualification/test_madlad7_v2_owner_worker.py",
        "carr-library/tests/qualification/test_madlad7_owner_runtime.py",
        "carr-library/scripts/qualification/madlad7/prepare_madlad7_runtime.py",
        "carr-library/scripts/qualification/madlad7/wheel_admission.py",
        "carr-library/tests/qualification/test_madlad7_runtime.py",
        "carr-library/scripts/qualification/madlad7/model-input-metadata.json",
        ".github/workflows/resonance-madlad7-v2-owner-source40.yml"
    ],
    "source62": [
        "carr-library/packaging/madlad7-v2-setup/setup_madlad7_translation.py.in",
        "carr-library/packaging/madlad7-v2-setup/MADLAD7_V2_OWNER_SETUP.txt",
        "carr-library/packaging/madlad7-v2-setup/madlad7-v2-owner.ps1",
        "carr-library/packaging/madlad7-v2-setup/SetupMadlad7V2.cmd",
        "carr-library/packaging/madlad7-v2-setup/StartMadlad7V2.cmd",
        "carr-library/packaging/madlad7-v2-setup/MODEL-CARD.md",
        "carr-library/packaging/madlad7-v2-setup/MODEL-LICENSE.txt",
        "carr-library/packaging/madlad7-v2-setup/CTRANSLATE2-LICENSE.txt",
        "carr-library/packaging/madlad7-v2-setup/SENTENCEPIECE-LICENSE.txt",
        "carr-library/packaging/madlad7-v2-setup/SENTENCEPIECE-DARTS-LICENSE.txt",
        "carr-library/packaging/madlad7-v2-setup/SENTENCEPIECE-LIBSAIS-LICENSE.txt",
        "carr-library/scripts/qualification/madlad7_v2/madlad7_v2_owner_worker.py",
        "carr-library/scripts/qualification/madlad7_v2/madlad7_v2_core.py",
        "carr-library/scripts/qualification/madlad7_v2/madlad7_v2_backend.py",
        "carr-library/scripts/qualification/madlad7_v2/madlad7_owner_runtime.py",
        "carr-library/scripts/qualification/madlad7_v2/wheel_admission.py",
        "carr-library/scripts/qualification/madlad7_v2/runtime-inputs.json",
        "carr-library/scripts/qualification/madlad7_v2/original-wheel-notices.json",
        "carr-library/scripts/qualification/madlad7_v2/runtime-notice-origins.json",
        "carr-library/packaging/build_madlad7_v2_owner_kit.py",
        "carr-library/tests/qualification/test_madlad7_v2_owner_setup.py",
        "carr-library/scripts/qualification/madlad7_v2/probe_installed_madlad7_v2.py",
        "carr-library/tests/qualification/test_madlad7_v2_installed_probe.py",
        "carr-library/tests/qualification/test_madlad7_v2_owner_builder.py",
        ".github/workflows/resonance-madlad7-v2-owner-boundary62.yml"
    ]
}


def check_test_report(value, count):
    expected = {"status": "PASS", "tests": count, "failures": 0, "errors": 0,
                "skipped": 0, "expected_failures": 0, "unexpected_successes": 0}
    require(value == expected and all(type(value[key]) is int for key in expected if key != "status"),
            "A complete zero-skip source result differs.")


def check_modules(value, modules):
    require(type(value["results"]) is list and len(value["results"]) == len(modules),
            "A complete source module inventory is missing.")
    for actual, (name, class_name, count) in zip(value["results"], modules, strict=True):
        require(actual["module"] == name and actual["class_name"] == class_name
                and type(actual["expected_tests"]) is int and actual["expected_tests"] == count
                and type(actual["returncode"]) is int and actual["returncode"] == 0
                and actual["status"] == "PASS" and actual["error_type"] is None,
                "A fresh or reused source module failed or changed identity.")
        check_test_report(actual["report"], count)


def source_receipts(authority, files, receipts, evidence, *, deadline):
    admission = receipts["source/source-admission.json"]
    after = receipts["source/source-after.json"]
    qualifier = authority["actual"]["qualifier"]
    require(admission["schema"] == "resonance-madlad7-v2-installed-owner-source-admission/2"
            and admission["status"] == "PASS" and admission["qualification_commit"] == qualifier
            and admission["application_commit"] == APP and admission["application_tree"] == TREE
            and admission["qualification_basis"] == "FRESH_COMPLETE_CURRENT_SOURCE_CONTRACTS"
            and type(admission["historical_contracts"]) is int and admission["historical_contracts"] == 102
            and type(admission["reused_current_contracts"]) is int and admission["reused_current_contracts"] == 0
            and type(admission["fresh_contracts"]) is int
            and admission["fresh_contracts"] == FRESH_CONTRACT_COUNT
            and admission["source_worktree_unchanged"] is True,
            "The original complete installed source admission differs.")
    sources = admission["sources"]
    authority_names = {"carr-library/scripts/qualification/madlad7_v2/acceptance/" + label + ".json":
                       "source/" + label + "-original.json" for label in ("source40", "source62")}
    authority_names["carr-library/scripts/qualification/madlad7_v2/acceptance/diagnostic-semantic.json"] = \
        "source/diagnostic-semantic-original.json"
    require(type(sources) is dict and set(sources) ==
                set(FIXED_SOURCE_BLOBS) | set(authority_names) | {WORKFLOW},
            "The complete producer source map differs.")
    for name, expected in FIXED_SOURCE_BLOBS.items():
        require(sources[name]["blob"] == expected, "An actual installed source pin differs.")
        row(sources[name], maximum=16*1024**2)
    require(sources[WORKFLOW]["blob"] == authority["producer"]["workflow_blob"],
            "The actual installed source receipt has another workflow.")
    for source_name, original_name in authority_names.items():
        raw = read_exact(evidence / original_name, files[original_name], deadline=deadline)
        require(sources[source_name] == {"blob": blob(raw), **identity(raw)},
                "A complete reused authority differs from its exact original source bytes.")
    historical_proofs = []
    historical_runs = {"source40": (47428182980, 145374104680), "source62": (47434144247, 145394850934)}
    historical_blobs = {"source40": "f6408d1f198240acb30ec2c6852ffd58779fa54d",
                        "source62": "5f0e563cf48b203de62521bbb798d8a9f43939e3"}
    for label, schema, count, commit, modules in GATES:
        value = receipts["source/" + label + "-original.json"]
        require(value["schema"] == schema and value["status"] == "PASS"
                and value["qualification_commit"] == commit
                and value["application_commit"] == APP and value["application_tree"] == TREE
                and type(value["tests"]) is int and type(value["expected_tests"]) is int
                and value["tests"] == value["expected_tests"] == count
                and value["source_before"] == value["source_after"]
                and set(value["source_before"]) == set(GATE_SOURCE_NAMES[label])
                and value["error_type"] is None and value["source_worktree_unchanged"] is True,
                "A complete retained historical source gate differs.")
        check_modules(value, modules)
        source_name = "carr-library/scripts/qualification/madlad7_v2/acceptance/" + label + ".json"
        require(sources[source_name]["blob"] == historical_blobs[label],
                "A historical gate must retain its exact original identity.")
        run, job = historical_runs[label]
        historical_proofs.append(dict(label=label, run=run, job=job, commit=commit, tests=count,
                                      original=sources[source_name], used_for_current_qualification=False))
    require(admission["historical_gates"] == historical_proofs,
            "Historical source results must not supply current qualification credit.")
    fresh = receipts["source/source-contracts.json"]
    require(fresh["schema"] == "resonance-madlad7-v2-installed-owner-source-contracts/1"
            and fresh["status"] == "PASS" and type(fresh["tests"]) is int
            and type(fresh["expected_tests"]) is int and fresh["tests"] == fresh["expected_tests"] == FRESH_CONTRACT_COUNT
            and fresh["qualification_commit"] == qualifier
            and fresh["application_commit"] == APP and fresh["application_tree"] == TREE
            and fresh["source_before"] == fresh["source_after"] == sources
            and fresh["error_type"] is None and fresh["source_worktree_unchanged"] is True
            and fresh["historical_source_gates"] == "RETAINED_ONLY_NOT_CURRENT_SOURCE_AUTHORITY",
            "The original complete fresh source result is incomplete.")
    check_modules(fresh, tuple((name, class_name, count) for name, path, class_name, count in FRESH_CASES))
    fresh_paths = {name: path for name, path, class_name, count in FRESH_CASES}
    for result in fresh["results"]:
        name = result["module"]
        require(result["path"] == fresh_paths[name] and result["path"] in sources,
                "A fresh contract executed another test source.")
        check_test_report(receipts["source/source-contracts-" + name + ".json"], result["expected_tests"])
        for stream in ("stdout", "stderr"):
            path = "source/source-contracts-" + name + "." + stream + ".log"
            require(files[path] == result["logs"][stream], "A complete original fresh contract log differs.")
    require(after["schema"] == "resonance-madlad7-v2-installed-owner-source-after/2"
            and after["status"] == "PASS" and after["source_before"] == after["source_after"] == sources
            and after["checkouts"]["qualification"] ==
                {"commit": qualifier, "tree": authority["actual"]["tree"]}
            and after["checkouts"]["application"] == {"commit": APP, "tree": TREE}
            and after["historical_gate_receipts_reexecuted"] is False
            and after["current_source_basis"] == "source-contracts.json"
            and after["model_or_output_repair"] is False,
            "The complete current source after-audit differs.")


def core_receipts(authority, receipts):
    state = receipts["core/current/current-core-state.json"]
    require(state["schema"] == "resonance-current-setup-installed-owner-core/1"
            and state["status"] == "READY" and state["application_commit"] == APP
            and state["application_tree"] == TREE
            and state["owner_qualification_commit"] == authority["actual"]["qualifier"]
            and state["driver_scope"] == "PROCESS_LAUNCH_AND_CLEANUP_ONLY_NOT_CURRENT_APP",
            "The retained current Setup CORE authority differs.")
    installed = state["installed_identity"]
    require(installed["bundle_profile"] == "QUALIFIED_FULL_SETUP55"
            and installed["core_versions"] == FULL_SETUP_DEPENDENCIES
            and installed["manifest_sha256"] == "57bb7b758f45604091d0b84617da96ae2fbed9f69dd86e0c94f2e2d01d9a0e0d"
            and installed["commit"] == APP and installed["tree"] == TREE
            and installed["wheel_sha256"] == "24099299ef97b68aef58129c2f2faab49bb934a9a0e2805cdaba1b6d3a556b46",
            "The delivered full Setup and exact55 installed dependencies are required.")
    for name, phase in (("prepare", "Prepare"), ("verify", "Verify"), ("cleanup", "Cleanup")):
        value = receipts["core/current/" + name + "-result.json"]
        require(value["schema"] == state["schema"] and value["phase"] == phase
                and value["status"] == "PASS" and value["error_type"] is None
                and value["current_app"] == APP,
                "A complete current CORE preparation, verification or cleanup failed.")
    verification = receipts["core/current/verify-result.json"]["result"]
    cleanup = receipts["core/current/cleanup-result.json"]["result"]
    require(verification["status"] == "PASS" and verification["phase"] == "Verify"
            and verification["source_before_after_equal"] is True
            and verification["current"]["installed_identity"] == state["installed_identity"]
            and cleanup["status"] == "PASS" and cleanup["phase"] == "Cleanup"
            and cleanup["current_program_files_absent"] is True
            and cleanup["registration_absent"] is True
            and cleanup["source_data_model_payload_deleted"] is False,
            "The complete original current CORE after-check or owned uninstall is incomplete.")


def native_receipts(authority, files, receipts):
    native = receipts["native/qualification.json"]
    require(native["schema"] == "res09-madlad7-v2-installed-owner64/2" and native["status"] == "PASS"
            and native["engine"] == ENGINE and native["protocol"] == PROTOCOL
            and native["profile_id"] == PROFILE_ID and native["profile_name"] == PROFILE_NAME
            and native["endpoint"] == ENDPOINT and native["model_label"] == ALIAS
            and native["application_commit"] == APP and native["application_tree"] == TREE
            and native["qualification_commit"] == authority["actual"]["qualifier"]
            and native["execution"] == "INSTALLED_APPLICATION_AND_DELIVERED_OWNER_CLI"
            and native["linguistic_quality"] == "NOT_REVIEWED"
            and native["default_promotion"] == "NOT_QUALIFIED"
            and native["application_or_other_model_runtime_modified"] is False,
            "The complete installed native report is not the exact technical observation.")
    for name in ("source", "installed", "kit", "acquisition_inputs"):
        require(native[name + "_before"] == native[name + "_after"],
                "An original native before/after identity differs.")
    require(native["installed_before"] == receipts["core/current/current-core-state.json"]["installed_identity"],
            "The native owner used a different current Setup CORE identity.")
    actual_native = {name.removeprefix("native/"): value for name, value in files.items()
                     if name.startswith("native/") and name != "native/qualification.json"}
    require(native["evidence"] == actual_native
            and sum(value["bytes"] for value in actual_native.values()) <= 160*1024**2,
            "The original controller160MiB evidence map differs from all actual native originals.")
    require(native["owned_family_stopped"] is True and native["endpoint_released"] is True
            and native["complete_model_after_audit"] is True and native["complete_source_after_audit"] is True
            and native["startup_model_copy_bytes"] == 0 and native["quality_rows"] == 64
            and native["translation_posts"] == 93 and native["export_payloads"] == 12
            and native["provenance_manifests"] == 2 and len(native["exports"]) == 14,
            "The complete installed matrix, exports or after-audit is missing.")
    matrix = "native/run/matrix/"
    for item in native["exports"]:
        require(files[matrix + relative(item["path"])] == row(item),
                "A complete original application export differs.")
    wire = native["application_probe"]["raw_wire"]
    require(len(wire) == 94 and [item["index"] for item in wire] == list(range(1, 95))
            and wire[0]["method"] == "GET" and wire[0]["route"] == "/languages"
            and all(item["method"] == "POST" and item["route"] == "/translate" for item in wire[1:]),
            "The complete94 original generic wire records differ.")
    for item in wire:
        suffix = str(item["index"]) + ".json"
        response = files[matrix + "wire/response-" + suffix]
        require(response["sha256"] == item["response_sha256"], "An original generic response differs.")
        if item["method"] == "POST":
            request = files[matrix + "wire/request-" + suffix]
            require(request["sha256"] == item["request_sha256"],
                    "An original generic request differs.")
            elapsed = item["elapsed_seconds"]
            require(type(elapsed) in (int, float) and math.isfinite(elapsed) and 0 <= elapsed < 600,
                    "An original installed request exceeded its unchanged deadline.")
    binding = native["native_wire_binding"]
    require(binding["schema"] == "resonance-madlad7-v2-native-wire-binding/2"
            and binding["status"] == "PASS" and binding["translation_posts"] == 93
            and binding["generic_wire_records"] == 94 and binding["native_generation_calls"] == 328
            and binding["native_score_calls"] == 2624 and binding["generation_candidates"] == 4
            and binding["source_geometry_sha256"] == GEOMETRY_SHA256
            and binding["core_sha256"] == CORE_SHA256 and binding["recipe_sha256"] == RECIPE_SHA256
            and binding["raw_output_rewriting"] is False and binding["extra_inference_or_retry"] is False
            and binding["all_candidates_and_per_token_scores_preserved"] is True
            and len(binding["all_bindings"]) == 93,
            "The original complete328/2624 native binding proof differs.")
    live_name = "native/run/native-live-after.json"
    require(files[live_name] == row(native["native_live_after"])
            and files[live_name]["bytes"] <= 36*1024**2, "The complete original live trace differs.")
    live = receipts[live_name]
    tape = live["trace"]
    require(live["schema"] == "resonance-madlad7-native-diagnostics/2"
            and live["model"] == MODEL and live["runtime"] == RUNTIME and live["startup_admission"] == "PASS"
            and live["normal_runtime_after_audit"] is False and live["normal_source_after_audit"] is False
            and live["forced_process_exit"] is False and live["terminal_error_type"] is None
            and live["native_active_at_forced_exit"] is None
            and type(tape["records"]) is list
            and all(type(tape[key]) is int for key in
                ("total_records", "retained_records", "dropped_records", "retained_bytes",
                 "event_limit", "record_limit", "byte_limit"))
            and tape["dropped_records"] == 0 and tape["event_limit"] == 1024**2
            and tape["record_limit"] == 16384 and tape["byte_limit"] == 32*1024**2
            and 0 < tape["total_records"] == tape["retained_records"] == len(tape["records"]) <= 16384
            and tape["total_records"] == binding["native_trace_records"],
            "The original complete native trace is missing, truncated or changed.")
    count = 0
    for number, item in enumerate(tape["records"], 1):
        require(type(item) is dict and set(item) == {"sequence", "event"}
                and type(item["sequence"]) is int and item["sequence"] == number
                and type(item["event"]) is dict, "The complete native event order differs.")
        raw = json.dumps(item, ensure_ascii=False, sort_keys=True,
                         separators=(",", ":"), allow_nan=False).encode("utf-8")
        require(0 < len(raw) <= 1024**2, "An original native trace event exceeds its bound.")
        count += len(raw)
    require(count == tape["retained_bytes"] <= 32*1024**2,
            "The complete original native trace byte accounting differs.")
    phases = {}
    for item in tape["records"]:
        event = item["event"].get("backend_event")
        if type(event) is dict:
            phase = event.get("phase")
            phases[phase] = phases.get(phase, 0) + 1
    for phase, expected in (("translate_batch_begin", 328), ("translate_batch_returned", 328),
                            ("score_batch_begin", 2624), ("score_batch_returned", 2624),
                            ("candidate_selection", 328)):
        require(phases.get(phase) == expected, "An original complete native operation pair is missing.")
    require(not any(type(phase) is str and phase.endswith("_error") for phase in phases),
            "The original native transcript contains an error event.")
    sessions = native["session_observations"]
    require(type(sessions) is list and len(sessions) == 1, "The original owned session is ambiguous.")
    session = sessions[0]
    sink_name = "native/run/worker-evidence/madlad7-v2-native-diagnostics.json"
    sink = receipts[sink_name]
    normal = session["normal_shutdown"]
    shutdown = session["shutdown"]
    parent = session["parent_job_settlement"]
    require(normal["status"] == "PASS_NORMAL_UNLOAD_AND_PARENT_SETTLEMENT"
            and normal["original_sink"] == files[sink_name] and files[sink_name]["bytes"] <= 36*1024**2
            and session["stock_owner_returned"] is True
            and sink["schema"] == live["schema"] and sink["model"] == live["model"]
            and sink["runtime"] == live["runtime"] and sink["health"] == live["health"] == shutdown["health"]
            and sink["runtime_admission"] == live["runtime_admission"]
            and sink["trace"] == tape and sink["normal_runtime_after_audit"] is True
            and sink["normal_source_after_audit"] is True
            and sink["terminal_error_type"] is None and sink["forced_process_exit"] is False
            and sink["native_active_at_forced_exit"] is None,
            "The exact full original normal-unload sink differs from the live trace.")
    context = "native/run/worker-evidence/runtime-context/"
    required_context = {"capacity-before.json", "runtime-admission.json", "runtime-after.json"}
    require(set(normal["runtime_context_files"]) == required_context
            and {name.removeprefix(context) for name in files if name.startswith(context)} == required_context
            and all(files[context + name] == value for name, value in normal["runtime_context_files"].items())
            and files[context + "capacity-before.json"]["bytes"] <= 64*1024
            and all(files[context + name]["bytes"] <= 16*1024**2
                    for name in required_context - {"capacity-before.json"}),
            "A complete original held-runtime context file differs.")
    admitted, after = receipts[context + "runtime-admission.json"], receipts[context + "runtime-after.json"]
    require(admitted == live["runtime_admission"]
            and admitted["schema"] == "resonance-madlad7-owner-admitted-runtime/2"
            and admitted["admission"] == "PASS" and admitted["model"] == MODEL
            and admitted["runtime"] == RUNTIME and admitted["engine"] == ENGINE
            and admitted["protocol"] == PROTOCOL and admitted["profile_id"] == PROFILE_ID
            and admitted["profile_name"] == PROFILE_NAME and admitted["model_alias"] == ALIAS
            and admitted["port"] == 18093 and admitted["core_sha256"] == CORE_SHA256
            and admitted["recipe_sha256"] == RECIPE_SHA256
            and admitted["python"]["version_info"] == [3, 11, 18]
            and admitted["python"]["application_commit"] == APP
            and admitted["python"]["application_tree"] == TREE
            and admitted["python"]["application_wheel"]["bytes"] == APPLICATION["wheel_bytes"]
            and admitted["python"]["application_wheel"]["sha256"] == APPLICATION["wheel_sha256"]
            and admitted["actual_runtime_process"]["mode"] == "DIRECT_CORE_BASE_ISOLATED_NO_SITE"
            and admitted["actual_runtime_process"]["isolated"] is True
            and admitted["actual_runtime_process"]["no_site"] is True
            and admitted["actual_runtime_process"]["dont_write_bytecode"] is True
            and after["schema"] == "resonance-madlad7-owner-runtime-after/2"
            and after["status"] == "PASS_INPUTS_AND_NATIVE_IDLE"
            and after["session_returned"] is True and after["session_error_type"] is None
            and after["manifest_sha256"] == admitted["manifest_sha256"]
            and after["files"] == admitted["input_files"] and after["held_input_after_audit"] is True
            and after["model_unloaded"] is True and after["native_pending_before_unload"] == {"queued": 0, "active": 0},
            "The exact original complete idle unload and held-input proof is missing.")
    require(shutdown["stdin_lease_closed"] is True and shutdown["idle_wait_limit_seconds"] == 300
            and shutdown["graceful_child_exit"] is True and shutdown["exit_code_before_family_stop"] == 0
            and shutdown["forced_family_stop_required"] is False and shutdown["owned_family_stopped"] is True
            and shutdown["output_readers_settled"] is True
            and parent["native_pid"] == live["health"]["pid"]
            and parent["exact_native_handle_signaled"] is True and parent["stock_family_quiescent"] is True
            and parent["job_handle_closed"] is True and parent["captured_member_handles_empty"] is True
            and parent["stock_owner_returncode"] == 0,
            "The actual original same-process Job and reader settlement is incomplete.")
    return {"original_native_status": native["status"], "original_linguistic_quality": native["linguistic_quality"],
            "translation_posts": 93, "wire_records": 94, "quality_cases": 64,
            "generation_calls": 328, "score_calls": 2624, "exports": 14,
            "native_trace_records": len(tape["records"]),
            "complete_original_trace_and_after_audit_bound": True,
            "protocol_replayed_by_this_materializer": False, "model_or_source_executed": False}



def materialize(authority, work, *, token, deadline):
    """Return exact new local originals and parsed receipts; assess no semantics.

    Authority has exactly schema/repository/actual/artifact/producer. Its actual
    fields are qualifier/tree/run_id/job_id/attempt; artifact fields are
    id/name/bytes/sha256; producer fields are workflow_path/workflow_blob.
    No default authority, inferred artifact or fallback input is admitted.
    """
    authority = admitted_authority(authority)
    require(sys.version_info[:2] == (3, 11), "Use the admitted standard Python3.11 data reader.")
    require(type(token) is str and token and token.isascii() and "\r" not in token and "\n" not in token,
            "An explicit private artifact read credential is required.")
    remaining(deadline)
    work = Path(work)
    require(work.is_absolute(), "The new materialization work path must be absolute.")
    ordinary(work.parent, directory=True)
    require(not os.path.lexists(work), "The materialization work directory must be new.")
    require(shutil.disk_usage(work.parent).free >=
            authority["artifact"]["bytes"] + MAX_EXPANDED + 64*1024**2,
            "There is insufficient disk space for the bounded original data copies.")
    work.mkdir(mode=0o700)
    evidence, metadata = work / "evidence", work / "api"
    evidence.mkdir()
    metadata.mkdir()
    archive_path = work / "Resonance-MADLAD7-V2-Qualification.zip"
    phase = "execution_metadata"
    try:
        opener = build_opener(NoRedirect())
        observations = execution_metadata(authority, opener=opener, token=token,
                                          deadline=deadline, output=metadata)
        phase = "original_archive"
        download_artifact(authority, archive_path, opener=opener, token=token, deadline=deadline)
        # Redirect URLs and Authorization headers are never retained or printed.
        token = None
        phase = "complete_original_files"
        files, encodings, receipts = extract_originals(archive_path, evidence, deadline=deadline)
        phase = "complete_source_and_core_receipts"
        source_receipts(authority, files, receipts, evidence, deadline=deadline)
        core_receipts(authority, receipts)
        phase = "complete_nested_kit"
        kit, guide, kit_receipts = validate_kit(evidence / KIT_MEMBER, receipts["kit-build.json"],
            qualifier=authority["actual"]["qualifier"], work=work, deadline=deadline)
        require(row(kit) == files[KIT_MEMBER], "The sole binary kit differs from its original outer member.")
        phase = "complete_native_originals"
        technical = native_receipts(authority, files, receipts)
        phase = "final_after_identity"
        final_archive = file_identity(archive_path, maximum=MAX_DOWNLOAD, deadline=deadline)
        require(final_archive == row(authority["artifact"], maximum=MAX_DOWNLOAD),
                "The complete original archive changed after materialization.")
        require(file_identity(Path(kit["path"]), maximum=MAX_MEMBER, deadline=deadline) == row(kit)
                and file_identity(Path(guide["path"]), maximum=MAX_RECEIPT, deadline=deadline) == row(guide),
                "An original private-publication input changed after inspection.")
        actual_files = {}
        for path in sorted(evidence.rglob("*")):
            ordinary(path, directory=path.is_dir())
            if path.is_dir():
                continue
            name = path.relative_to(evidence).as_posix()
            require(name in files, "An unexplained local evidence output appeared.")
            actual_files[name] = file_identity(path, maximum=MAX_MEMBER, deadline=deadline)
        require(actual_files == files, "The complete original evidence changed after validation.")
        original_archive = {"path": str(archive_path), **final_archive}
        compact = {
            "schema": RESULT_SCHEMA, "status": "DATA_ONLY_VERIFIED",
            "authority": authority, "original_archive": original_archive,
            "kit": kit, "guide": guide, "api": observations,
            "original_inventory": files["evidence-inventory.json"],
            "files": {name: {**value, "encoding": encodings[name]} for name, value in files.items()},
            "file_count": len(files), "original_bytes": sum(value["bytes"] for value in files.values()),
            "technical_originals": technical,
            "whole_original_archive_preserved": True, "all_original_members_and_crc_verified": True,
            "all_original_text_bytes_preserved": True,
            "sole_binary_member": KIT_MEMBER, "binary_payload_emitted_as_text": False,
            "producer_windows_paths_resolved": False, "source_or_native_executed": False,
            "model_payload_acquired_or_copied": False, "archive_recompressed": False,
            "publication_performed": False, "linguistic_acceptance": "SEPARATE_AUTHORITY_REQUIRED",
        }
        raw_receipt = encoded(compact) + b"\n"
        require(len(raw_receipt) <= MAX_RECEIPT, "The complete materialization receipt exceeds its bound.")
        write_new(work / "materialization.json", raw_receipt)
        remaining(deadline)
        return {"status": "DATA_ONLY_VERIFIED", "work": str(work), "evidence": str(evidence),
                "original_archive": original_archive, "kit": kit, "guide": guide,
                "files": files, "text_encodings": encodings, "receipts": receipts,
                "kit_receipts": kit_receipts, "receipt": compact,
                "receipt_file": {"path": str(work / "materialization.json"), **identity(raw_receipt)}}
    except BaseException as primary:
        try:
            failure = {"schema": RESULT_SCHEMA, "status": "FAILED", "phase": phase,
                       "error_type": type(primary).__name__, "authority": authority,
                       "native_or_model_execution": "NOT_RUN", "publication": "NOT_RUN"}
            write_new(work / "materialization-failure.json", encoded(failure) + b"\n")
        except BaseException as secondary:
            primary.add_note("Data-only failure preservation also failed: " + type(secondary).__name__)
        raise


def iter_text_originals(materialized, *, deadline=None):
    """Yield path, exact raw bytes and validated encoding; never the kit binary.

    This performs local reads only. A separate reader may base64/chunk these
    bytes once without normalization. The full publisher simply copies the
    already verified original archive, kit and guide paths.
    """
    require(type(materialized) is dict and materialized.get("status") == "DATA_ONLY_VERIFIED"
            and materialized.get("receipt", {}).get("status") == "DATA_ONLY_VERIFIED",
            "Only a completed exact materialization can supply original text.")
    deadline = time.monotonic() + 600 if deadline is None else deadline
    remaining(deadline)
    root = Path(materialized["evidence"])
    ordinary(root, directory=True)
    files = materialized["files"]
    encodings = materialized["text_encodings"]
    require(set(files) == set(encodings) and KIT_MEMBER in files, "The local original text inventory differs.")
    for name in sorted(files):
        relative(name)
        if name == KIT_MEMBER:
            continue
        # Iteration has no network or native operation; each complete byte read
        # remains finite under the original64MiB member bound.
        raw = read_exact(root.joinpath(*PurePosixPath(name).parts), files[name],
                         deadline=deadline)
        require(text_encoding(raw) == encodings[name], "An original text encoding changed.")
        yield name, raw, encodings[name]
