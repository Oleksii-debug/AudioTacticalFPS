"""Receive and exercise the exact retained public canonical core.

This diagnostic reuses the original two-archive verifier, installer and native
probes. It never rebuilds or changes the transferred application. The fixed
artifact declaration is filled only after actual successful producer retention.
The GET-only client below is reused verbatim from the public ee7fbc4f acquirer;
none of its old MusicGen profile or artifact-admission logic is used.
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
import shutil
import ssl
import stat
import subprocess
import sys
import time
import zipfile

REPOSITORY = "Oleksii-debug/AudioTacticalFPS"
API = "/repos/" + REPOSITORY
SOURCE_COMMIT = "5b56783f2dd51f487f63f9a2bc7a83c9eaa4a3ec"
SOURCE_TREE = "9693dd478440b531950d87b06655c2620129a6c7"
PRODUCER_RUN = 47269137717
PRODUCER_JOB = 144827119417
PRODUCER_ATTEMPT = 1
PRODUCER_WORKFLOW = ".github/workflows/carr-windows.yml"
PRODUCER_BRANCH = "resonance/canonical-full-product-20261204"
PRODUCER_JOBS = {144827119113: "Linux / portable shared state and process boundaries",
    144827119417: "Windows x64 / CPython 3.11 / integrated desktop",
    144827119532: "Windows x64 / native commands and draft recovery"}
ARTIFACT_NAME = "Resonance-canonical-core-candidate-" + SOURCE_COMMIT
APPLICATION_NAME = "Universal-Research-Library-Application-" + SOURCE_COMMIT[:12] + ".zip"
SOURCES_NAME = "Universal-Research-Library-Sources-" + SOURCE_COMMIT[:12] + ".zip"
RETAINED_NAMES = frozenset((APPLICATION_NAME, SOURCES_NAME, "ResonanceSetup.exe",
    "START_HERE_UK.txt", "INSTALLER_SCOPE.txt", "bundle-manifest.json",
    "setup-build.json", "standard-installer-qualification.json",
    "toolchain-receipt.json", "core-relationship.json", "delivery-verification.json",
    "canonical-delivery.json", "owner-local-install-receipt.json",
    "owner-local-native-checks.json", "owner-local-qualification.json"))
MAX_JSON = 2 * 1024**2
MAX_TRANSFER = 2 * 1024**3 - 1
STORAGE_HOSTS = frozenset(("release-assets.githubusercontent.com", "objects.githubusercontent.com",
    "github-cloud.s3.amazonaws.com", "github-production-release-asset-2e65be.s3.amazonaws.com"))
HERE = Path(__file__).resolve().parent
SUPPORT_NAME = "qualify_hymt3_workstation_public.py"
SUPPORT_BLOB = "b003a0e9ed16ee181ac4b28f995df8b9db94decb"
IDENTITY_NAME = "res09_installed_hymt3_service.py"
IDENTITY_BLOB = "dccdbc8e1fd2ad90d9ff47a254c0b88e2c65db7f"
PUBLISHER_BLOB = "a6b1dbe00e48d887924c8780531898431fb40138"
PLAN_SCHEMA = "resonance.canonical-core-receiver-plan/1"

QWEN_HELPER_NAME = "qualify_qwen_selected_fields_installed.py"
QWEN_HELPER_BLOB = "f3e55077485dcdc1f18a416f8576a76cf1b49a8d"

def require(value, message):
    if not value:
        raise ValueError(message)


def decode(raw):
    def pairs(items):
        value = {}
        for key, item in items:
            require(key not in value, "Duplicate JSON field.")
            value[key] = item
        return value
    return json.loads(raw, object_pairs_hook=pairs)


def integer(value):
    return type(value) is int and value > 0


def checksum(value):
    return type(value) is str and re.fullmatch("[0-9a-f]{64}", value) is not None


class GitHub:
    """One repository, GET only, explicit fresh unauthenticated redirect requests."""
    def __init__(self, token):
        require(type(token) is str and token and "\r" not in token and "\n" not in token,
                "Supply this repository's read-only job token for the selected storage provider.")
        self.token = token
        # This context does not enable environment-driven TLS key logging.
        self.context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        self.context.load_default_certs()

    def connect(self, host):
        return http.client.HTTPSConnection(host, context=self.context, timeout=60)

    def headers(self, binary=False):
        return {"Authorization": "Bearer " + self.token,
                "Accept": "application/octet-stream" if binary else "application/vnd.github+json",
                "Accept-Encoding": "identity", "X-GitHub-Api-Version": "2026-03-10",
                "User-Agent": "Resonance-MusicGen-read-only-acquisition"}

    def get(self, path):
        require(path.startswith(API + "/"), "Refusing another repository's metadata.")
        connection = self.connect("api.github.com")
        try:
            connection.request("GET", path, headers=self.headers())
            response = connection.getresponse()
            require(response.status == 200, "GitHub metadata GET failed with HTTP " + str(response.status) + ".")
            require(response.getheader("Content-Encoding") in (None, "identity"), "Encoded metadata is not accepted.")
            raw = response.read(MAX_JSON + 1)
            require(len(raw) <= MAX_JSON, "GitHub metadata exceeds its allowance.")
            return decode(raw)
        finally:
            connection.close()

    def download(self, path, destination, expected):
        from urllib.parse import urlsplit
        require(path.startswith(API + "/") and integer(expected["bytes"])
                and checksum(expected["sha256"]), "Refusing an unbound binary request.")
        connection = self.connect("api.github.com")
        try:
            # Actions archives negotiate a redirect; release assets request binary bytes.
            binary = path.startswith(API + "/releases/assets/")
            connection.request("GET", path, headers=self.headers(binary=binary))
            response = connection.getresponse()
            for _ in range(3):
                if response.status == 200:
                    break
                require(response.status in (301, 302, 303, 307, 308),
                        "GitHub binary GET failed with HTTP " + str(response.status) + ".")
                selected = urlsplit(response.getheader("Location") or "")
                host = selected.hostname or ""
                require(selected.scheme == "https"
                        and (host in STORAGE_HOSTS or host.endswith(".blob.core.windows.net"))
                        and selected.port in (None, 443) and selected.username is None
                        and selected.password is None and not selected.fragment,
                        "Binary redirect is outside reviewed HTTPS artifact storage.")
                connection.close()
                connection = self.connect(host)
                target = selected.path + ("?" + selected.query if selected.query else "")
                # Deliberately no bearer, cookies, referer or inherited API headers.
                connection.request("GET", target, headers={
                    "User-Agent": "Resonance-MusicGen-storage-read", "Accept-Encoding": "identity"})
                response = connection.getresponse()
            require(response.status == 200 and response.getheader("Content-Encoding") in (None, "identity"),
                    "Storage did not return complete unencoded binary bytes.")
            deadline, count, digest = time.monotonic() + 1200, 0, hashlib.sha256()
            with Path(destination).open("xb") as output:
                while True:
                    require(time.monotonic() < deadline, "Runtime acquisition exceeded its time budget.")
                    block = response.read(min(1024 ** 2, expected["bytes"] - count + 1))
                    if not block:
                        break
                    count += len(block)
                    require(count <= expected["bytes"], "Downloaded object exceeds its fixed byte count.")
                    require(shutil.disk_usage(output.name).free >= len(block) + 256 * 1024 ** 2,
                            "Runtime acquisition stopped to preserve free disk space.")
                    digest.update(block)
                    output.write(block)
                require(count == expected["bytes"] and digest.hexdigest() == expected["sha256"],
                        "Downloaded bytes differ from the source-pinned provider identity.")
                output.flush()
                os.fsync(output.fileno())
            return {"bytes": count, "sha256": digest.hexdigest()}
        finally:
            connection.close()

def git_blob(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()


def read_bound(path, maximum=MAX_JSON):
    path = Path(path)
    before = path.lstat()
    require(stat.S_ISREG(before.st_mode) and before.st_nlink == 1
            and not getattr(before, "st_file_attributes", 0) & 0x400
            and 0 <= before.st_size <= maximum, "Expected a bounded ordinary input.")
    stamp = lambda info: (info.st_dev, info.st_ino, info.st_size,
                          info.st_mtime_ns, info.st_ctime_ns)
    with path.open("rb", buffering=0) as stream:
        raw = stream.read(maximum + 1)
        require(stamp(before) == stamp(os.fstat(stream.fileno())), "Input changed while read.")
    require(len(raw) == before.st_size and stamp(path.lstat()) == stamp(before),
            "Input changed after read.")
    return raw


def load_checked(name, path, expected_blob):
    raw = read_bound(path)
    require(git_blob(raw) == expected_blob, "Reviewed diagnostic helper changed.")
    spec = importlib.util.spec_from_file_location(name, path)
    require(spec is not None, "Cannot describe the reviewed helper.")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    exec(compile(raw, str(path), "exec"), module.__dict__)
    require(read_bound(path) == raw, "Reviewed helper changed during import.")
    return module


def support():
    return load_checked("_canonical_receiver_support", HERE / SUPPORT_NAME, SUPPORT_BLOB)


def write(path, value):
    with Path(path).open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, ensure_ascii=True, sort_keys=True, indent=2)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())


def publish_final(path, value, primary):
    """A receipt-writing error must not replace an already observed native failure."""
    try:
        write(path, value)
    except BaseException as error:
        if primary is None:
            return error
        primary.add_note("Receiver receipt publication failed: "
                         + type(error).__name__ + ": " + str(error)[:1024])
    return primary


def validate_binding(value):
    keys = {"schema", "repository", "source_commit", "source_tree", "producer_run",
            "producer_job", "producer_attempt", "artifact", "retained_files"}
    require(type(value) is dict and set(value) == keys
            and value["schema"] == "resonance.canonical-core-provider/1"
            and value["repository"] == REPOSITORY
            and value["source_commit"] == SOURCE_COMMIT
            and value["source_tree"] == SOURCE_TREE
            and type(value["producer_run"]) is int and value["producer_run"] == PRODUCER_RUN
            and type(value["producer_job"]) is int and value["producer_job"] == PRODUCER_JOB
            and type(value["producer_attempt"]) is int
            and value["producer_attempt"] == PRODUCER_ATTEMPT,
            "The receiver declaration must name the one actual canonical producer.")
    artifact = value["artifact"]
    require(type(artifact) is dict and set(artifact) == {"id", "name", "bytes", "sha256"}
            and integer(artifact["id"]) and artifact["name"] == ARTIFACT_NAME
            and integer(artifact["bytes"]) and artifact["bytes"] <= MAX_TRANSFER
            and checksum(artifact["sha256"]), "The retained artifact identity is invalid.")
    files = value["retained_files"]
    require(type(files) is dict and set(files) == RETAINED_NAMES,
            "The exact fifteen retained candidate files are required.")
    for row in files.values():
        require(type(row) is dict and set(row) == {"bytes", "sha256"}
                and integer(row["bytes"]) and row["bytes"] <= MAX_TRANSFER
                and checksum(row["sha256"]), "A retained file is not bounded and hash-bound.")
    require(sum(row["bytes"] for row in files.values()) <= MAX_TRANSFER,
            "The retained core exceeds the original delivery verifier's bound.")
    return value


def validate_producer(run, jobs, artifact, binding):
    validate_binding(binding)
    require(type(run) is dict and run.get("id") == PRODUCER_RUN
            and run.get("head_sha") == SOURCE_COMMIT and run.get("run_attempt") == PRODUCER_ATTEMPT
            and run.get("path") == PRODUCER_WORKFLOW and run.get("head_branch") == PRODUCER_BRANCH
            and run.get("event") == "push" and run.get("status") == "completed"
            and run.get("conclusion") == "success"
            and run.get("repository", {}).get("full_name") == REPOSITORY,
            "The exact canonical producer has not succeeded.")
    require(type(jobs) is dict, "Expected the original producer jobs response.")
    rows = jobs.get("jobs", [])
    require(type(rows) is list and jobs.get("total_count") == len(rows) == len(PRODUCER_JOBS)
            and {row.get("id") for row in rows} == set(PRODUCER_JOBS),
            "The complete original producer jobs are required.")
    for row in rows:
        require(row.get("name") == PRODUCER_JOBS[row["id"]]
                and row.get("run_id") == PRODUCER_RUN and row.get("head_sha") == SOURCE_COMMIT
                and row.get("status") == "completed" and row.get("conclusion") == "success",
                "An exact original producer job did not succeed.")
    selected = binding["artifact"]
    require(type(artifact) is dict and artifact.get("id") == selected["id"]
            and artifact.get("name") == selected["name"]
            and artifact.get("size_in_bytes") == selected["bytes"]
            and artifact.get("digest") == "sha256:" + selected["sha256"]
            and artifact.get("expired") is False
            and artifact.get("workflow_run", {}).get("id") == PRODUCER_RUN
            and artifact["workflow_run"].get("head_sha") == SOURCE_COMMIT,
            "The immutable Actions artifact differs from its exact source declaration.")


def fresh_rewind(held):
    # SEEK_END forces BufferedReader to discard read-ahead, even when a same-size
    # file changed. A plain seek(0) can otherwise reuse an old small-ZIP buffer.
    held.seek(0, os.SEEK_END)
    held.seek(0)


def verify_actions_outer(publisher, archive_path, binding):
    """Admit Actions' streamed envelope; retain strict product ZIP admission separately."""
    validate_binding(binding)
    expected = binding["retained_files"]
    outer = binding["artifact"]
    with publisher._file(archive_path) as held:
        digest, size = publisher._stream(held, lambda: False, limit=outer["bytes"])
        require((digest, size) == (outer["sha256"], outer["bytes"]),
                "Actions envelope differs from its immutable exact hash and size.")
        end = zipfile._EndRecData(held)
        require(end is not None and end[zipfile._ECD_ENTRIES_TOTAL] == len(RETAINED_NAMES)
                and end[zipfile._ECD_SIZE] <= 32 * 1024
                and not end[zipfile._ECD_DISK_NUMBER] and not end[zipfile._ECD_DISK_START],
                "Actions ZIP has an invalid or oversized central directory.")
        fresh_rewind(held)
        with zipfile.ZipFile(held) as archive:
            infos = archive.infolist()
            require(len(infos) == len(RETAINED_NAMES)
                    and {info.filename for info in infos} == RETAINED_NAMES
                    and len({info.header_offset for info in infos}) == len(infos),
                    "Actions ZIP must contain the fifteen exact independent flat files.")
            total = 0
            descriptors = 0
            for info in infos:
                row = expected[info.filename]
                kind = stat.S_IFMT(info.external_attr >> 16)
                require(info.orig_filename == info.filename and not info.is_dir()
                        and kind in (0, stat.S_IFREG)
                        and not info.external_attr & (0x10 | 0x400)
                        and not info.flag_bits & (1 | 0x40 | 0x2000)
                        and info.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                        and info.file_size == row["bytes"]
                        and 0 <= info.header_offset < outer["bytes"]
                        and 0 <= info.compress_size <= outer["bytes"],
                        "Actions ZIP has a linked, encrypted, aliased or oversized member.")
                total += info.file_size
                descriptors += bool(info.flag_bits & 8)
                require(total <= MAX_TRANSFER, "Actions extracted size exceeds its exact allowance.")
                with archive.open(info) as member:
                    actual = publisher._stream(member, lambda: False, limit=row["bytes"])
                require(actual == (row["sha256"], row["bytes"]),
                        "An Actions member differs from the independent retained file declaration.")
        fresh_rewind(held)
        require(publisher._stream(held, lambda: False, limit=outer["bytes"])
                == (outer["sha256"], outer["bytes"]),
                "Actions envelope changed during complete member verification.")
        stamp = publisher._stamp(os.fstat(held.fileno()))
    return {"sha256": digest, "bytes": size, "entries": len(infos), "payload_bytes": total,
            "streamed_data_descriptors": descriptors, "_verified_stamp": stamp,
            "scope": "Actions outer transport only; original inner product verifier remains unchanged."}


def recheck_archive(publisher, held, proof):
    require(publisher._stamp(os.fstat(held.fileno())) == proof["_verified_stamp"],
            "A verified archive was replaced.")
    fresh_rewind(held)
    require(publisher._stream(held, lambda: False, limit=proof["bytes"])
            == (proof["sha256"], proof["bytes"]), "Verified archive bytes changed.")
    fresh_rewind(held)


def verify_written(publisher, path, expected_hash, expected_bytes):
    with publisher._file(path) as held:
        require(publisher._stream(held, lambda: False, limit=expected_bytes)
                == (expected_hash, expected_bytes),
                "A newly written file differs from its verified incoming bytes.")


def extract_verified(publisher, archive_path, destination, expected, proof):
    require(not os.path.lexists(destination), "Use a new extraction destination.")
    destination.mkdir()
    publisher._directories(destination)
    with publisher._file(archive_path) as held:
        recheck_archive(publisher, held, proof)
        with zipfile.ZipFile(held) as archive:
            require({info.filename for info in archive.infolist()} == set(expected),
                    "The previously verified archive inventory changed.")
            for info in archive.infolist():
                target = destination.joinpath(*info.filename.split("/"))
                target.parent.mkdir(parents=True, exist_ok=True)
                publisher._directories(target.parent)
                with archive.open(info) as incoming, target.open("xb", buffering=0) as outgoing:
                    digest, size = publisher._stream(incoming, lambda: False,
                        destination=outgoing, limit=info.file_size)
                    outgoing.flush()
                    os.fsync(outgoing.fileno())
                require(digest == expected[info.filename] and size == info.file_size,
                        "Extracted bytes differ from the complete verified archive.")
                verify_written(publisher, target, expected[info.filename], info.file_size)
        recheck_archive(publisher, held, proof)
    return destination


def merge_sources(publisher, archive_path, received, expected, proof):
    """Add only the separately verified corresponding-source member."""
    require(set(expected) == {publisher.PREFIX + publisher.SOURCES},
            "Only the original single corresponding-source member can be merged.")
    with publisher._file(archive_path) as held:
        recheck_archive(publisher, held, proof)
        with zipfile.ZipFile(held) as archive:
            infos = archive.infolist()
            require(len(infos) == 1 and infos[0].filename in expected,
                    "The source companion inventory changed.")
            info = infos[0]
            target = received.joinpath(*info.filename.split("/"))
            publisher._directories(target.parent)
            with archive.open(info) as incoming, target.open("xb", buffering=0) as outgoing:
                digest, size = publisher._stream(incoming, lambda: False,
                    destination=outgoing, limit=info.file_size)
                outgoing.flush()
                os.fsync(outgoing.fileno())
            require(digest == expected[info.filename] and size == info.file_size,
                    "Extracted corresponding sources changed.")
            verify_written(publisher, target, expected[info.filename], info.file_size)
        recheck_archive(publisher, held, proof)


def admit_work(work, *, existing):
    require(sys.platform == "win32" and os.environ.get("GITHUB_ACTIONS") == "true"
            and os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted"
            and os.environ.get("RUNNER_OS") == "Windows",
            "Use a disposable owned GitHub-hosted Windows runner.")
    temporary = Path(os.environ["RUNNER_TEMP"]).resolve(strict=True)
    expected = temporary / "resonance-canonical-receiver"
    require(work.absolute() == expected, "The receiver must use its fixed disposable work directory.")
    for parent in (temporary, *temporary.parents):
        info = parent.lstat()
        require(stat.S_ISDIR(info.st_mode)
                and not getattr(info, "st_file_attributes", 0) & 0x400,
                "Receiver work has a nonordinary parent.")
    if existing:
        info = work.lstat()
        require(stat.S_ISDIR(info.st_mode)
                and not getattr(info, "st_file_attributes", 0) & 0x400,
                "The owned receiver work directory changed.")
    else:
        require(not os.path.lexists(work), "Never replace an existing receiver directory.")
    return work


def file_identity(path):
    raw = read_bound(path, 128 * 1024**2)
    return {"path": str(path), "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}


def receive(args):
    control = support()
    work = admit_work(args.work, existing=False)
    product = args.product.resolve(strict=True)
    declaration_raw = read_bound(args.binding)
    binding = validate_binding(decode(declaration_raw))
    before = control.source_snapshot(product)
    require(before["file_count"] == 4124, "The complete frozen source inventory changed.")
    publisher = load_checked("_canonical_receiver_publisher",
        product / "carr-library/packaging/create_delivery.py", PUBLISHER_BLOB)
    work.mkdir()
    evidence = work / "evidence"
    evidence.mkdir()
    write(evidence / "source-before.json", before)
    write(evidence / "binding.json", binding)
    report = {"schema": "resonance.canonical-core-receipt/1", "status": "FAIL",
        "source_commit": SOURCE_COMMIT, "source_tree": SOURCE_TREE,
        "binding_sha256": hashlib.sha256(declaration_raw).hexdigest(),
        "native_install": "NOT_RUN", "native_nvda": "NOT_RUN", "qwen": "NOT_RUN"}
    primary = None
    try:
        client = GitHub(os.environ["GH_TOKEN"])
        run = client.get(API + "/actions/runs/" + str(PRODUCER_RUN))
        jobs = client.get(API + "/actions/runs/" + str(PRODUCER_RUN) + "/attempts/"
                          + str(PRODUCER_ATTEMPT) + "/jobs?per_page=100")
        artifact = client.get(API + "/actions/artifacts/" + str(binding["artifact"]["id"]))
        validate_producer(run, jobs, artifact, binding)
        write(evidence / "producer-api.json", {"run": run, "jobs": jobs, "artifact": artifact})
        outer_path = work / "canonical-retained-artifact.zip"
        report["download"] = client.download(
            API + "/actions/artifacts/" + str(binding["artifact"]["id"]) + "/zip",
            outer_path, binding["artifact"])
        # Read-only token never reaches any native process launched below.
        del client
        os.environ.pop("GH_TOKEN", None)
        os.environ.pop("GITHUB_TOKEN", None)
        outer_expected = {name: row["sha256"] for name, row in binding["retained_files"].items()}
        outer = verify_actions_outer(publisher, outer_path, binding)
        require(outer["sha256"] == binding["artifact"]["sha256"]
                and outer["bytes"] == binding["artifact"]["bytes"],
                "The independently verified outer ZIP differs from the download pin.")
        delivery = extract_verified(publisher, outer_path, work / "delivery", outer_expected, outer)
        for name, row in binding["retained_files"].items():
            require((delivery / name).stat().st_size == row["bytes"],
                    "A retained file's independently declared size changed.")
        manifest_raw = read_bound(delivery / "bundle-manifest.json", publisher.MAX_MANIFEST)
        manifest = publisher._manifest(manifest_raw, SOURCE_COMMIT)
        publisher._require_transferable_runtime_inventory(manifest)
        require(manifest.get("source_tree") == SOURCE_TREE and manifest.get("bundled_python") is True
                and manifest.get("bundled_model") is True and manifest.get("bundled_ocr") is True
                and manifest.get("bundled_launcher") is True
                and manifest.get("bundled_audio_runtime") is not True
                and manifest.get("bundled_native_runtime") is not True,
                "The exact transferable complete core profile is required.")
        canonical = decode(read_bound(delivery / "canonical-delivery.json"))
        require(canonical.get("schema") == "resonance.canonical-transferable-candidate/1"
                and canonical.get("status") == "PASS_RETAINED_CANDIDATE"
                and canonical.get("source_commit") == SOURCE_COMMIT
                and canonical.get("source_tree") == SOURCE_TREE
                and canonical.get("bundle_manifest_sha256") == hashlib.sha256(manifest_raw).hexdigest()
                and canonical.get("files") == {n: v for n, v in binding["retained_files"].items()
                                                if n != "canonical-delivery.json"}
                and canonical.get("actual_standard_install_repair_uninstall") == "PASS"
                and canonical.get("same_source_full_bundle_checks") == "PASS"
                and canonical.get("complete_archive_inverse") == "PASS"
                and canonical.get("ordinary_setup_on_this_pc_with_audio") == "PASS"
                and canonical.get("owner_local_process_cleanup") == "CONFIRMED",
                "Original retained qualification records differ from the declared producer.")
        inverse = publisher.verify_archives(delivery / APPLICATION_NAME, delivery / SOURCES_NAME,
                                             manifest_raw, SOURCE_COMMIT)
        verification = decode(read_bound(delivery / "delivery-verification.json"))
        require(verification.get("source_commit") == SOURCE_COMMIT
                and verification.get("source_tree") == SOURCE_TREE
                and verification.get("manifest_sha256") == hashlib.sha256(manifest_raw).hexdigest(),
                "Original two-archive receipt source differs.")
        for role, name in (("application", APPLICATION_NAME), ("sources", SOURCES_NAME)):
            expected = verification["archives"][role]
            require(expected["path"] == name and expected["reused"] is False
                    and all(inverse[role][key] == expected[key]
                            for key in ("sha256", "bytes", "entries", "payload_bytes")),
                    "Complete independent ZIP inverse differs from the producer.")
        app_expected = {publisher.PREFIX + n: h for n, h in manifest["files"].items()
                        if n != publisher.SOURCES}
        app_expected[publisher.PREFIX + publisher.MANIFEST] = hashlib.sha256(manifest_raw).hexdigest()
        received = extract_verified(publisher, delivery / APPLICATION_NAME, work / "received",
                                    app_expected, inverse["application"])
        merge_sources(publisher, delivery / SOURCES_NAME, received,
                      {publisher.PREFIX + publisher.SOURCES: manifest["files"][publisher.SOURCES]},
                      inverse["sources"])
        bundle = received / publisher.PREFIX.rstrip("/")
        publisher._trusted_verify(bundle, manifest_bytes=manifest_raw)
        require(not os.path.lexists(bundle / ".venv"), "The received core must be genuinely uninstalled.")
        report.update(complete_outer_inverse=outer, complete_core_inverse=inverse,
                      bundle_manifest_sha256=hashlib.sha256(manifest_raw).hexdigest(),
                      received_files=len(manifest["files"]),
                      received_profile="UNCHANGED_TRANSFERABLE_CORE",
                      retained_exe="VERIFIED_NOT_EXECUTED_BY_RECEIVER",
                      status="RECEIVED_NOT_INSTALLED")
        commands = control.Commands(product, work, evidence, report)
        commands.env.pop("GH_TOKEN", None)
        commands.env.pop("GITHUB_TOKEN", None)
        nvda_pin = decode(read_bound(product / "carr-library/scripts/nvda-runtime.json"))
        nvda_asset = work / "official-nvda.exe"
        report["nvda_acquisition"] = control.acquire(nvda_pin["url"], nvda_asset,
            maximum=nvda_pin["bytes"], seconds=360, expected_bytes=nvda_pin["bytes"],
            expected_sha256=nvda_pin["sha256"])
        nvda = work / "nvda"
        commands.run("prepare-official-nvda", [nvda_asset, "--create-portable-silent",
            "--portable-path=" + str(nvda), "--log-file=" + str(evidence / "nvda-creation.log")],
            timeout=360)
        nvda_exe = nvda / "nvda.exe"
        nvda_raw = read_bound(nvda_exe, 128 * 1024**2)
        plan = {"schema": PLAN_SCHEMA, "operation": "native-core",
            "application_commit": SOURCE_COMMIT, "application_tree": SOURCE_TREE,
            "run_id": os.environ["GITHUB_RUN_ID"], "run_attempt": os.environ["GITHUB_RUN_ATTEMPT"],
            "workflow_commit": os.environ["GITHUB_SHA"],
            "product": str(product), "work": str(work), "bundle": str(bundle),
            "bundle_manifest_sha256": report["bundle_manifest_sha256"],
            "source_before_sha256": hashlib.sha256(read_bound(evidence / "source-before.json")).hexdigest(),
            "controller": file_identity(Path(__file__).resolve()),
            "controller_python": file_identity(Path(sys.executable).resolve(strict=True)),
            "policy": file_identity(HERE.parents[1] / ".github/scripts/invoke-canonical-receiver-offline.ps1"),
            "support_blob": SUPPORT_BLOB, "identity_blob": IDENTITY_BLOB,
            "nvda": {"path": str(nvda_exe), "bytes": len(nvda_raw), "sha256": hashlib.sha256(nvda_raw).hexdigest()},
            "declaration_sha256": report["binding_sha256"], "artifact": binding["artifact"],
            "retained_files": binding["retained_files"],
            "received_manifest_files": len(manifest["files"])}
        write(work / "native-core-plan.json", plan)
        report["native_plan_sha256"] = hashlib.sha256(read_bound(work / "native-core-plan.json")).hexdigest()
        report["status"] = "READY_FOR_OFFLINE_NATIVE_CORE"
    except BaseException as error:
        primary = error
        report["status"] = "FAIL"
        report["error"] = {"class": type(error).__name__, "message": str(error)[:2000]}
    finally:
        try:
            control.require_source_unchanged(product, before, evidence / "source-after-receive.json")
            report["source_unchanged"] = True
        except BaseException as error:
            report["source_unchanged"] = False
            report["status"] = "FAIL"
            if primary is None:
                primary = error
        primary = publish_final(evidence / "received-core.json", report, primary)
    if primary is not None:
        raise primary
    print(json.dumps({"status": report["status"], "work": str(work),
                      "plan_sha256": report["native_plan_sha256"]}, sort_keys=True))
    return 0


def read_plan(args, *, controller_process=True):
    control = support()
    work = admit_work(args.work, existing=True)
    product = args.product.resolve(strict=True)
    raw = read_bound(args.plan)
    require(checksum(args.plan_sha256) and hashlib.sha256(raw).hexdigest() == args.plan_sha256,
            "The immutable receiver plan changed.")
    plan = decode(raw)
    require(type(plan) is dict and plan.get("schema") == PLAN_SCHEMA
            and plan.get("operation") in ("native-core", "qwen-selected-fields", "omnivoice-drafts"),
            "Unknown fixed receiver operation.")
    require(args.plan.absolute() == work / (plan["operation"] + "-plan.json")
            and plan.get("application_commit") == SOURCE_COMMIT
            and plan.get("application_tree") == SOURCE_TREE
            and plan.get("workflow_commit") == os.environ["GITHUB_SHA"]
            and plan.get("run_id") == os.environ["GITHUB_RUN_ID"]
            and plan.get("run_attempt") == os.environ["GITHUB_RUN_ATTEMPT"]
            and plan.get("product") == str(product) and plan.get("work") == str(work)
            and plan.get("bundle") == str(work / "received/Universal-Research-Library")
            and plan.get("support_blob") == SUPPORT_BLOB
            and plan.get("identity_blob") == IDENTITY_BLOB,
            "The plan belongs to another source, run or disposable path.")
    require(plan["controller"] == file_identity(Path(__file__).resolve())
            and plan["policy"] == file_identity(
                HERE.parents[1] / ".github/scripts/invoke-canonical-receiver-offline.ps1")
            and plan["controller_python"] == file_identity(Path(plan["controller_python"]["path"])),
            "A held controller or policy identity changed.")
    if controller_process:
        require(Path(sys.executable).resolve(strict=True) == Path(plan["controller_python"]["path"]),
                "Use the fixed receiver controller interpreter.")
    require(plan["nvda"]["path"] == str(work / "nvda/nvda.exe")
            and plan["nvda"] == file_identity(Path(plan["nvda"]["path"])),
            "The separately acquired official NVDA executable changed.")
    before_raw = read_bound(work / "evidence/source-before.json")
    require(hashlib.sha256(before_raw).hexdigest() == plan["source_before_sha256"],
            "The original received source identity changed.")
    before = decode(before_raw)
    require(control.source_snapshot(product) == before and before["file_count"] == 4124,
            "The complete product source changed after reception.")
    publisher = load_checked("_canonical_receiver_publisher_native",
        product / "carr-library/packaging/create_delivery.py", PUBLISHER_BLOB)
    bundle = Path(plan["bundle"])
    manifest_raw = read_bound(bundle / "bundle-manifest.json", publisher.MAX_MANIFEST)
    require(hashlib.sha256(manifest_raw).hexdigest() == plan["bundle_manifest_sha256"],
            "The exact received manifest changed.")
    manifest = publisher._manifest(manifest_raw, SOURCE_COMMIT)
    publisher._require_transferable_runtime_inventory(manifest)
    publisher._trusted_verify(bundle, manifest_bytes=manifest_raw)
    return control, publisher, plan, before, manifest_raw


def installed_observe(args):
    control, publisher, plan, before, manifest_raw = read_plan(args, controller_process=False)
    identity_path = HERE / IDENTITY_NAME
    identity_raw = read_bound(identity_path)
    identity = load_checked("_canonical_received_installed_identity", identity_path, IDENTITY_BLOB)
    bundle, product, work = Path(plan["bundle"]), Path(plan["product"]), Path(plan["work"])

    @identity.installed_entrypoint
    def observe(_arguments):
        with identity.verified_reader(identity_path) as held:
            require(held.read(len(identity_raw) + 1) == identity_raw,
                    "The held installed-byte verifier changed.")
            manifest, details = identity.installed_identity(
                bundle, product, SOURCE_COMMIT, SOURCE_TREE, plan["bundle_manifest_sha256"])
            require(details["python_files"] == 474,
                    "The complete actual shipped Python population changed.")
            namespace = {"__name__": "canonical_received_actual_socket"}
            exec(compile(control.SOCKET_CODE, "<original actual socket probe>", "exec"), namespace)
            socket = namespace["result"]
            require(socket.get("external_socket") == "DENIED" and socket.get("winerror") == 10013,
                    "The actual installed interpreter lacks the required OS denial.")
            again = identity.installed_identity(
                bundle, product, SOURCE_COMMIT, SOURCE_TREE, plan["bundle_manifest_sha256"])
            require(again == (manifest, details), "Installed byte identity changed during observation.")
            write(work / "evidence" / ("installed-" + args.observation + ".json"),
                {"status": "PASS", "source_commit": SOURCE_COMMIT, "source_tree": SOURCE_TREE,
                 "identity": details, "external_socket": socket,
                 "full_shipped_python_files": 474,
                 "scope": "Actual received installation and original OS socket denial."})
        return 0

    return observe([])


def execute_core(args):
    control, publisher, plan, before, manifest_raw = read_plan(args)
    require(plan["operation"] == "native-core",
            "This controller revision admits only the prepared native core operation.")
    work, product, bundle = Path(plan["work"]), Path(plan["product"]), Path(plan["bundle"])
    evidence = work / "evidence"
    require(Path(args.policy_script).resolve(strict=True) == Path(plan["policy"]["path"])
            and re.fullmatch(r"[A-Za-z0-9_-]{8,128}", args.policy_prefix),
            "The executing outer policy identity is invalid.")
    phase_path = Path(args.policy_phase_record).resolve(strict=True)
    require(phase_path.is_relative_to(evidence) and checksum(args.policy_phase_sha256)
            and hashlib.sha256(read_bound(phase_path)).hexdigest() == args.policy_phase_sha256,
            "The original held policy-phase receipt changed.")
    report = {"schema": "resonance.canonical-core-native/1", "status": "FAIL",
        "source_commit": SOURCE_COMMIT, "source_tree": SOURCE_TREE,
        "plan_sha256": args.plan_sha256, "bundle_manifest_sha256": plan["bundle_manifest_sha256"],
        "policy_phase_sha256": args.policy_phase_sha256,
        "manual_listening": "NOT_RUN", "physical_braille": "NOT_RUN",
        "authenticode": "NOT_PROVIDED", "model_inference": "NOT_RUN_BY_CORE_OPERATION"}
    commands = control.Commands(product, work, evidence, report)
    commands.env.pop("GH_TOKEN", None)
    commands.env.pop("GITHUB_TOKEN", None)
    commands.env["LOCALAPPDATA"] = str(work / "local")
    commands.env["APPDATA"] = str(work / "roaming")
    (work / "local").mkdir()
    (work / "roaming").mkdir()
    base = bundle / "runtime/python.exe"
    installed = bundle / ".venv/Scripts/python.exe"
    primary = None
    try:
        require(not os.path.lexists(bundle / ".venv"),
                "Receiver acceptance requires the originally uninstalled archive.")
        socket_raw = commands.run("received-base-socket",
            [base, "-I", "-B", "-X", "utf8", "-c", control.SOCKET_CODE], timeout=30)
        socket = decode(socket_raw)
        require(socket.get("external_socket") == "DENIED" and socket.get("winerror") == 10013,
                "The received base interpreter is not denied external network access.")
        report["base_external_socket"] = socket
        commands.run("received-original-offline-install",
            [base, "-I", "-B", "-X", "utf8", bundle / "install_windows.py"], timeout=600, cwd=bundle)
        observe_args = [installed, "-I", "-B", "-X", "utf8", Path(__file__).resolve(),
            "installed-observe", "--product", product, "--work", work,
            "--plan", args.plan, "--plan-sha256", args.plan_sha256]
        commands.run("received-installed-before", [*observe_args, "--observation", "before"], timeout=120)
        report["installed_identity_before"] = decode(read_bound(evidence / "installed-before.json"))
        desktop_path = evidence / "desktop.json"
        commands.run("received-installed-desktop", [installed, "-I", "-B", "-X", "utf8",
            product / "carr-library/scripts/windows_installed_desktop_smoke.py", "--bundle", bundle,
            "--source-commit", SOURCE_COMMIT, "--report", desktop_path],
            timeout=120, cwd=product / "carr-library")
        desktop = decode(read_bound(desktop_path))
        require(desktop.get("status") == "PASS", "The actual received native desktop did not pass.")
        report["desktop"] = {"status": "PASS", "file": desktop_path.name,
                            "sha256": hashlib.sha256(read_bound(desktop_path)).hexdigest()}
        nvda_output = evidence / "nvda"
        commands.run("received-actual-nvda", [installed, "-I", "-B", "-X", "utf8",
            product / "carr-library/scripts/windows_nvda_smoke.py",
            "--nvda-exe", plan["nvda"]["path"], "--synthesizer", "oneCore",
            "--source-commit", SOURCE_COMMIT, "--output", nvda_output],
            timeout=540, cwd=product / "carr-library")
        nvda_raw = read_bound(nvda_output / "result.json")
        nvda = decode(nvda_raw)
        require(nvda.get("status") == "PASS" and type(nvda.get("languages")) is list
                and len(nvda["languages"]) == 2
                and {row.get("language") for row in nvda["languages"]} == {"en", "uk"},
                "Both actual received NVDA interface locales are required.")
        for row in nvda["languages"]:
            require(all(row.get(key) == "PASS" for key in ("status", "actual_nvda_queued_speech",
                "native_keyboard", "ordinary_shutdown", "nvda_ordinary_exit", "app_owned_job_identity"))
                and integer(row.get("app_launcher_pid")) and integer(row.get("app_pid"))
                and row.get("nvda_runtime", {}).get("target_pid") == row["app_pid"],
                "A mandatory original received NVDA observation failed.")
        report["NVDA"] = {"status": "PASS", "languages": ["en", "uk"],
                          "sha256": hashlib.sha256(nvda_raw).hexdigest(),
                          "scope": "Actual queued OneCore speech and native keyboard; no human listening claim."}
        commands.run("received-installed-after", [*observe_args, "--observation", "after"], timeout=120)
        report["installed_identity_after"] = decode(read_bound(evidence / "installed-after.json"))
        require(report["installed_identity_before"] == report["installed_identity_after"],
                "The full installed source or actual OS socket observation changed.")
        report["status"] = "PASS"
    except BaseException as error:
        primary = error
        report["error"] = {"class": type(error).__name__, "message": str(error)[:2000]}
    finally:
        try:
            control.require_source_unchanged(product, before, evidence / "source-after-native-core.json")
            report["source_unchanged"] = True
            require(read_bound(bundle / "bundle-manifest.json", publisher.MAX_MANIFEST) == manifest_raw,
                    "The actual receiver manifest changed during native use.")
            publisher._trusted_verify(bundle, manifest_bytes=manifest_raw)
            report["complete_bundle_unchanged"] = True
        except BaseException as error:
            report["status"] = "FAIL"
            report["identity_closure_error"] = {"class": type(error).__name__, "message": str(error)[:2000]}
            if primary is None:
                primary = error
        primary = publish_final(evidence / "native-core.json", report, primary)
    if primary is not None:
        raise primary
    print(json.dumps({"status": report["status"], "source_commit": SOURCE_COMMIT,
                      "actual_received_installation": "PASS", "actual_received_NVDA": "PASS"}))
    return 0


def validate_core_receipts(core, policy, plan, plan_sha256):
    """Require completed original installation and restored actual OS policy."""
    require(type(core) is dict and core.get("schema") == "resonance.canonical-core-native/1"
            and core.get("status") == "PASS" and core.get("source_commit") == SOURCE_COMMIT
            and core.get("source_tree") == SOURCE_TREE and core.get("plan_sha256") == plan_sha256
            and core.get("bundle_manifest_sha256") == plan["bundle_manifest_sha256"]
            and core.get("source_unchanged") is True and core.get("complete_bundle_unchanged") is True,
            "Prepare a model only after the actual received core completed unchanged.")
    require(type(policy) is dict
            and policy.get("schema") == "resonance.canonical-receiver.firewall/1"
            and policy.get("status") == "ENFORCED_BEFORE_AND_AFTER"
            and policy.get("operation") == "native-core" and policy.get("source_commit") == SOURCE_COMMIT
            and policy.get("source_tree") == SOURCE_TREE and policy.get("plan_sha256") == plan_sha256
            and policy.get("controller_passed") is True and policy.get("primary_error") is None
            and policy.get("cleanup_errors") == [] and policy.get("profiles_modified_by_probe") is False
            and type(policy.get("original_persistent_profiles")) is list
            and len(policy["original_persistent_profiles"]) == 3
            and policy["original_persistent_profiles"] == policy.get("final_persistent_profiles")
            and type(policy.get("removed_rule_names")) is list
            and len(policy["removed_rule_names"]) in (4, 5),
            "The completed core's original OS policy and cleanup receipts are required.")
    return core, policy


def core_receipts(work, plan, core_plan_sha256):
    raw = read_bound(work / "native-core-plan.json")
    require(checksum(core_plan_sha256) and hashlib.sha256(raw).hexdigest() == core_plan_sha256,
            "The completed original core plan changed.")
    original = decode(raw)
    require(original.get("operation") == "native-core"
            and all(original.get(key) == plan.get(key) for key in
                    ("application_commit", "application_tree", "workflow_commit", "run_id",
                     "run_attempt", "product", "work", "bundle", "bundle_manifest_sha256",
                     "controller", "controller_python", "policy", "source_before_sha256")),
            "The subsequent model phase must use the exact same received installation.")
    core = decode(read_bound(work / "evidence/native-core.json"))
    policy = decode(read_bound(work / "evidence/firewall-native-core-final.json"))
    return validate_core_receipts(core, policy, plan, core_plan_sha256)


def qwen_helper():
    path = HERE / QWEN_HELPER_NAME
    raw = read_bound(path)
    require(git_blob(raw) == QWEN_HELPER_BLOB, "The independently reviewed Qwen qualifier changed.")
    return path, {"path": str(path), "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}


def validate_qwen_result(result, mode):
    require(type(result) is dict
            and result.get("schema") == "resonance.qwen-selected-fields.installed/1"
            and result.get("status") == "PASS" and result.get("mode") == mode
            and result.get("source_commit") == SOURCE_COMMIT and result.get("source_tree") == SOURCE_TREE
            and result.get("held_contexts_exited") is True and result.get("source_after_equal") is True
            and type(result.get("installed_before")) is dict
            and result["installed_before"].get("python_files") == 474
            and result["installed_before"] == result.get("installed_after"),
            "The actual Qwen phase lacks complete unchanged installed-source closure.")
    if mode == "prepare":
        ready = result.get("preparation", {})
        require(ready.get("status") == "PREPARED" and ready.get("registered") is False
                and ready.get("endpoint") == "http://127.0.0.1:18089"
                and ready.get("model_alias") == "qwen2.5-7b-instruct-q4_k_m",
                "Use the unchanged shipped model preparation without registration.")
    else:
        require(mode == "qualify", "Unknown fixed Qwen result mode.")
        cases = result.get("cases")
        require(type(cases) is list and len(cases) == 2
                and [row.get("locale") for row in cases] == ["en", "uk"],
                "Both independent original EN/UK proposal results are required.")
        for row in cases:
            require(row.get("status") == "PASS" and type(row.get("model_calls")) is int
                    and row["model_calls"] == 1 and row.get("jobs_before_separate_submit") == 0
                    and all(row.get(key) is True for key in
                        ("separate_submit", "saved_reopened_equal", "literal_source_unchanged",
                         "job_checkpoint_unchanged")),
                    "One original model call and separately saved unchanged draft are required.")
        owner = result.get("native_owner", {})
        require(owner.get("original_start_delegations") == 1
                and owner.get("original_stop_delegations") == 1
                and owner.get("owned_family_stopped") is True
                and owner.get("native_reader_released_after_family") is True
                and result.get("original_run") == {"status": "STOPPED",
                    "endpoint": "http://127.0.0.1:18089", "owned_family_stopped": True},
                "The one original native model family must settle before completion.")
        for key in ("external_socket_before", "external_socket_after"):
            denial = result.get(key, {})
            require(denial.get("external_socket") == "DENIED" and denial.get("winerror") == 10013,
                    "Actual installed OS network denial is required before and after inference.")
    return result


def qwen_arguments(plan, helper_path, helper_identity, mode):
    work = Path(plan["work"])
    return [Path(plan["bundle"]) / ".venv/Scripts/python.exe", "-I", "-B", "-X", "utf8",
        helper_path, mode, "--bundle", Path(plan["bundle"]), "--product", Path(plan["product"]),
        "--source-commit", SOURCE_COMMIT, "--source-tree", SOURCE_TREE,
        "--bundle-manifest-sha256", plan["bundle_manifest_sha256"],
        "--probe-sha256", helper_identity["sha256"], "--work", work / "qwen-selected"]


def qwen_commands(control, plan, label, report):
    work = Path(plan["work"])
    evidence = work / "evidence" / label
    evidence.mkdir()
    commands = control.Commands(Path(plan["product"]), work, evidence, report)
    commands.env.pop("GH_TOKEN", None)
    commands.env.pop("GITHUB_TOKEN", None)
    commands.env["LOCALAPPDATA"] = str(work / "local")
    commands.env["APPDATA"] = str(work / "roaming")
    return commands


def close_qwen_identity(control, publisher, plan, before, manifest_raw, report, primary, phase):
    work, product, bundle = Path(plan["work"]), Path(plan["product"]), Path(plan["bundle"])
    try:
        control.require_source_unchanged(product, before, work / "evidence" / ("source-after-" + phase + ".json"))
        require(read_bound(bundle / "bundle-manifest.json", publisher.MAX_MANIFEST) == manifest_raw,
                "The received core manifest changed during the Qwen phase.")
        publisher._trusted_verify(bundle, manifest_bytes=manifest_raw)
        report.update(source_unchanged=True, complete_bundle_unchanged=True)
    except BaseException as error:
        report["status"] = "FAIL"
        report["identity_closure_error"] = {"class": type(error).__name__, "message": str(error)[:2000]}
        if primary is None:
            primary = error
        else:
            primary.add_note("Qwen final identity: " + str(error)[:1024])
    return primary


def prepare_qwen(args):
    control, publisher, plan, before, manifest_raw = read_plan(args)
    require(plan["operation"] == "native-core" and args.accept_licenses,
            "Explicit original model acquisition follows the completed native core.")
    work = Path(plan["work"])
    core_receipts(work, plan, args.plan_sha256)
    helper_path, helper_identity = qwen_helper()
    qwen_work = work / "qwen-selected"
    require(not os.path.lexists(qwen_work), "Never overwrite a previous Qwen preparation attempt.")
    qwen_work.mkdir()
    report = {"schema": "resonance.canonical-qwen-prepare/1", "status": "FAIL",
        "source_commit": SOURCE_COMMIT, "source_tree": SOURCE_TREE,
        "core_plan_sha256": args.plan_sha256, "model_inference": "NOT_RUN"}
    commands = qwen_commands(control, plan, "qwen-prepare-controller", report)
    primary = None
    try:
        # Three original per-asset 3600-second downloads plus 300 seconds for
        # the unchanged complete native inventory/extraction and held closure.
        command = qwen_arguments(plan, helper_path, helper_identity, "prepare")
        commands.run("qwen-shipped-prepare", [*command, "--output", qwen_work / "qwen-runtime",
                                             "--accept-licenses"], timeout=11100)
        result_path = qwen_work / "selected-fields-prepare/qualification.json"
        result = validate_qwen_result(decode(read_bound(result_path)), "prepare")
        manifest_path = qwen_work / "qwen-runtime/qwen-runtime.json"
        manifest = file_identity(manifest_path)
        copied = read_bound(qwen_work / "selected-fields-prepare/prepared-runtime-manifest.json")
        require(result["preparation"]["manifest"] == str(manifest_path)
                and result["prepared_manifest"] == {key: manifest[key] for key in ("bytes", "sha256")}
                and hashlib.sha256(copied).hexdigest() == manifest["sha256"]
                and len(copied) == manifest["bytes"] and helper_identity == file_identity(helper_path),
                "The held original preparation and its complete runtime manifest differ.")
        next_plan = dict(plan, operation="qwen-selected-fields", core_plan_sha256=args.plan_sha256,
            qwen_work=str(qwen_work), qwen_helper=helper_identity, qwen_helper_blob=QWEN_HELPER_BLOB,
            qwen_runtime_manifest=manifest, qwen_preparation=file_identity(result_path))
        report["prepared_plan"] = next_plan
        report["status"] = "PREPARED_NOT_EXECUTED"
    except BaseException as error:
        primary = error
        report["error"] = {"class": type(error).__name__, "message": str(error)[:2000]}
    finally:
        primary = close_qwen_identity(control, publisher, plan, before, manifest_raw,
                                      report, primary, "qwen-prepare")
    if primary is None:
        try:
            write(work / "qwen-selected-fields-plan.json", report.pop("prepared_plan"))
            report["plan_sha256"] = hashlib.sha256(read_bound(work / "qwen-selected-fields-plan.json")).hexdigest()
        except BaseException as error:
            primary = error
            report["status"] = "FAIL"
    primary = publish_final(work / "evidence/qwen-prepare.json", report, primary)
    if primary is not None:
        raise primary
    print(json.dumps({"status": report["status"], "plan_sha256": report["plan_sha256"]}, sort_keys=True))
    return 0


def execute_qwen(args):
    control, publisher, plan, before, manifest_raw = read_plan(args)
    require(plan["operation"] == "qwen-selected-fields", "Use the immutable prepared Qwen plan.")
    work = Path(plan["work"])
    core_receipts(work, plan, plan["core_plan_sha256"])
    helper_path, helper_identity = qwen_helper()
    qwen_work = work / "qwen-selected"
    manifest_path = qwen_work / "qwen-runtime/qwen-runtime.json"
    result_path = qwen_work / "selected-fields-prepare/qualification.json"
    require(plan.get("qwen_work") == str(qwen_work) and plan.get("qwen_helper") == helper_identity
            and plan.get("qwen_helper_blob") == QWEN_HELPER_BLOB
            and plan.get("qwen_runtime_manifest") == file_identity(manifest_path)
            and plan.get("qwen_preparation") == file_identity(result_path),
            "The prepared qualifier, source or runtime manifest changed before inference.")
    validate_qwen_result(decode(read_bound(result_path)), "prepare")
    require(Path(args.policy_script).resolve(strict=True) == Path(plan["policy"]["path"])
            and re.fullmatch(r"[A-Za-z0-9-]{1,100}", args.policy_prefix),
            "Use the independently reviewed outer policy.")
    phase_path = Path(args.policy_phase_record).resolve(strict=True)
    require(phase_path == work / "evidence/firewall-qwen-selected-fields-before.json"
            and checksum(args.policy_phase_sha256)
            and hashlib.sha256(read_bound(phase_path)).hexdigest() == args.policy_phase_sha256,
            "The exact original held Qwen policy phase changed.")
    temp = qwen_work / "native-temp"
    require(temp.is_dir() and Path(os.environ["TEMP"]).resolve(strict=True) == temp
            and Path(os.environ["TMP"]).resolve(strict=True) == temp and not list(temp.iterdir()),
            "The original server must use the fresh native TEMP admitted by the policy.")
    report = {"schema": "resonance.canonical-qwen-native/1", "status": "FAIL",
        "source_commit": SOURCE_COMMIT, "source_tree": SOURCE_TREE,
        "plan_sha256": args.plan_sha256, "policy_phase_sha256": args.policy_phase_sha256,
        "model": "qwen2.5-7b-instruct-q4_k_m", "speech_or_audio_render": "NOT_RUN"}
    commands = qwen_commands(control, plan, "qwen-native-controller", report)
    primary = None
    try:
        command = qwen_arguments(plan, helper_path, helper_identity, "qualify")
        commands.run("qwen-original-selected-fields", [*command,
            "--runtime-manifest", manifest_path, "--runtime-manifest-sha256", plan["qwen_runtime_manifest"]["sha256"],
            "--authorize-selected-drafts", "--allow-loopback",
            "--policy-script", args.policy_script, "--policy-sha256", plan["policy"]["sha256"],
            "--policy-prefix", args.policy_prefix, "--policy-phase-record", phase_path,
            "--policy-phase-sha256", args.policy_phase_sha256], timeout=1140)
        actual_path = qwen_work / "selected-fields-qualify/qualification.json"
        actual = validate_qwen_result(decode(read_bound(actual_path)), "qualify")
        require(helper_identity == file_identity(helper_path)
                and plan["qwen_runtime_manifest"] == file_identity(manifest_path)
                and plan["qwen_preparation"] == file_identity(result_path)
                and not list(temp.iterdir()), "Original Qwen inputs or settled TEMP changed.")
        report.update(status="PASS", qualification=file_identity(actual_path),
            locales=[row["locale"] for row in actual["cases"]], actual_model_calls=2,
            separately_submitted_saved_drafts=2, original_family_stopped=True)
    except BaseException as error:
        primary = error
        report["error"] = {"class": type(error).__name__, "message": str(error)[:2000]}
    finally:
        primary = close_qwen_identity(control, publisher, plan, before, manifest_raw,
                                      report, primary, "qwen-native")
        primary = publish_final(work / "evidence/qwen-native.json", report, primary)
    if primary is not None:
        raise primary
    print(json.dumps({"status": report["status"], "actual_model_calls": 2,
                      "separately_submitted_saved_drafts": 2}, sort_keys=True))
    return 0



VOICE_HELPER_NAME = "qualify_omnivoice_drafts_installed.py"
VOICE_HELPER_BLOB = "PENDING_FINAL_INSTALLED_VOICE_HELPER"
VOICE_INPUT_NAME = "prepare_canonical_voice_inputs.py"
VOICE_INPUT_BLOB = "c871f590c751c75d3fda44f13484a5913ba0bcde"
VOICE_OBSERVER_NAME = "qualify_omnivoice_avx2_product.py"
VOICE_OBSERVER_BLOB = "52a12f87da45373ea0bd57b8353b98c86a4f5ec2"
VOICE_INPUT_SECONDS = 3720
VOICE_NATIVE_SECONDS = 4260
VOICE_INSTALLED_FILES = 480


def fixed_voice_helper(name, expected):
    path = HERE / name
    raw = read_bound(path)
    require(git_blob(raw) == expected, "The independently reviewed voice helper changed.")
    return path, {"path": str(path), "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}


def validate_qwen_completion(native, policy, actual, plan, plan_sha256):
    validate_qwen_result(actual, "qualify")
    require(type(native) is dict
            and native.get("schema") == "resonance.canonical-qwen-native/1"
            and native.get("status") == "PASS"
            and native.get("source_commit") == SOURCE_COMMIT
            and native.get("source_tree") == SOURCE_TREE
            and native.get("plan_sha256") == plan_sha256
            and native.get("source_unchanged") is True
            and native.get("complete_bundle_unchanged") is True
            and native.get("actual_model_calls") == 2
            and native.get("separately_submitted_saved_drafts") == 2
            and native.get("original_family_stopped") is True,
            "Voice preparation follows the completed original Qwen proposals and settled family.")
    require(type(policy) is dict
            and policy.get("schema") == "resonance.canonical-receiver.firewall/1"
            and policy.get("status") == "ENFORCED_BEFORE_AND_AFTER"
            and policy.get("operation") == "qwen-selected-fields"
            and policy.get("source_commit") == SOURCE_COMMIT
            and policy.get("source_tree") == SOURCE_TREE
            and policy.get("plan_sha256") == plan_sha256
            and policy.get("controller_passed") is True
            and policy.get("primary_error") is None and policy.get("cleanup_errors") == []
            and policy.get("profiles_modified_by_probe") is False
            and type(policy.get("original_persistent_profiles")) is list
            and len(policy["original_persistent_profiles"]) == 3
            and policy["original_persistent_profiles"] == policy.get("final_persistent_profiles")
            and type(policy.get("removed_rule_names")) is list
            and len(policy["removed_rule_names"]) in (5, 6)
            and len(set(policy["removed_rule_names"])) == len(policy["removed_rule_names"])
            and type(policy.get("native_server")) is dict
            and policy["native_server"].get("firewall_service") == "Running"
            and type(policy["native_server"].get("programs")) is list
            and len(policy["native_server"]["programs"]) == len(policy["removed_rule_names"])
            and {row.get("name") for row in policy["native_server"]["programs"]}
                == set(policy["removed_rule_names"]),
            "The original Qwen fixed/native rules must be observed and restored before voice preparation.")
    return actual


def qwen_receipts(work, plan, plan_sha256):
    original_raw = read_bound(work / "qwen-selected-fields-plan.json")
    require(checksum(plan_sha256) and hashlib.sha256(original_raw).hexdigest() == plan_sha256,
            "The completed original Qwen plan changed.")
    original = decode(original_raw)
    require(original.get("operation") == "qwen-selected-fields"
            and all(original.get(key) == plan.get(key) for key in
                ("application_commit", "application_tree", "workflow_commit", "run_id",
                 "run_attempt", "product", "work", "bundle", "bundle_manifest_sha256",
                 "controller", "controller_python", "policy", "source_before_sha256",
                 "core_plan_sha256", "qwen_work", "qwen_helper", "qwen_helper_blob",
                 "qwen_runtime_manifest", "qwen_preparation")),
            "Use the same actual received core and original saved Qwen phase.")
    native = decode(read_bound(work / "evidence/qwen-native.json"))
    policy = decode(read_bound(work / "evidence/firewall-qwen-selected-fields-final.json"))
    path = work / "qwen-selected/selected-fields-qualify/qualification.json"
    declaration = file_identity(path)
    require(native.get("qualification") == declaration,
            "The completed original Qwen qualification changed.")
    actual = validate_qwen_completion(native, policy, decode(read_bound(path)), plan, plan_sha256)
    temporary = work / "qwen-selected/native-temp"
    info = temporary.lstat()
    require(stat.S_ISDIR(info.st_mode) and not getattr(info, "st_file_attributes", 0) & 0x400
            and not list(temporary.iterdir()),
            "The original Qwen temporary native family has not settled.")
    return actual, declaration


def validate_voice_inputs(result, voice_work):
    require(type(result) is dict
            and result.get("schema") == "resonance.canonical-voice-inputs/1"
            and result.get("status") == "INPUTS_PREPARED"
            and result.get("acquisition_commit") == "4658ac9ef4ced69ac942e8ba5a32c1686402711c"
            and result.get("acquisition_tree") == "8e6340a495ad27fce4425f568c282568047a6c92"
            and result.get("helper_consumer") == "4fb660975d74a13e4d20b484bfb60d2715fb83b4"
            and result.get("helper_consumer_tree") == "b2bfcb0af1de76898336dca9b1e9c1aa2c60d42c"
            and result.get("omnivoice_inference") == "NOT_RUN"
            and result.get("reference_generation") == "NOT_REPEATED"
            and result.get("personal_recording") == "NOT_USED"
            and result.get("input_seconds") == 3600,
            "Use only the unchanged original public voice-input preparation.")
    expected = {
        "artifact": str(voice_work / "input-observations/producer-original.zip"),
        "reference": str(voice_work / "input-observations/original-public-reference/public_piper_reference_24000.wav"),
        "model": str(voice_work / "inputs/public-models/omnivoice-base-Q4_K_M.gguf"),
        "tokenizer": str(voice_work / "inputs/public-models/omnivoice-tokenizer-Q4_K_M.gguf"),
        "ffmpeg_runtime": str(voice_work / "ffmpeg")}
    require(result.get("inputs") == expected
            and result.get("ffmpeg", {}).get("path") == str(voice_work / "ffmpeg/ffmpeg.exe")
            and result["ffmpeg"].get("sha256") == "3ab4a9c404504ebff6662d6a48661db952f88ee7fb7d5949a711cad7a763b2cf"
            and result["ffmpeg"].get("native_validation") == "PASS",
            "The prepared public input paths or unchanged native FFmpeg identity differ.")
    return result


def validate_voice_result(result, mode, *, qwen=None):
    require(type(result) is dict
            and result.get("schema") == "resonance.omnivoice-drafts.installed/1"
            and result.get("status") == "PASS" and result.get("mode") == mode
            and result.get("source_commit") == SOURCE_COMMIT and result.get("source_tree") == SOURCE_TREE
            and result.get("held_contexts_exited") is True and result.get("source_after_equal") is True
            and type(result.get("installed_before")) is dict
            and type(result["installed_before"].get("python_files")) is int
            and result["installed_before"]["python_files"] == VOICE_INSTALLED_FILES
            and result["installed_before"] == result.get("installed_after"),
            "The actual voice phase lacks the complete unchanged received installation.")
    if mode == "prepare":
        ready = result.get("toolkit_preparation", {})
        require(ready.get("status") == "LOCAL_TOOLKIT_PREPARED"
                and ready.get("runtime_family") == "resonance-omnivoice-avx2-fma-v1"
                and ready.get("native_execution") == "NOT_RUN"
                and ready.get("profile_registration") == "NOT_RUN",
                "Use only the installed local toolkit preparation without native voice or registration.")
        return result
    require(mode == "qualify" and qwen is not None and result.get("qwen_qualification") == qwen,
            "The voice render must bind the same original Qwen qualification.")
    for key in ("prior_qwen_projects_unchanged", "owned_families_settled",
                "toolkit_unchanged", "ffmpeg_unchanged"):
        require(result.get(key) is True, "The actual voice closure is missing: " + key)
    reader = result.get("reader", {})
    require(reader.get("status") == "PASS"
            and reader.get("stop_owned_family_settled") is True
            and reader.get("state_reopen_without_synthesis") is True,
            "The actual Reader source, saved position and owned Stop must pass.")
    drafts = result.get("drafts")
    require(type(drafts) is list and len(drafts) == 2
            and [row.get("locale") for row in drafts] == ["en", "uk"],
            "Both independently saved original EN/UK projects are required.")
    for row in drafts:
        require(row.get("status") == "PASS" and all(row.get(key) is True for key in
                    ("render_completed", "cached_reopen_no_native", "source_project_unchanged")),
                "A draft failed its actual render, cached reopen or preserved source identity.")
    for key in ("external_socket_before", "external_socket_after"):
        value = result.get(key, {})
        require(value.get("external_socket") == "DENIED"
                and type(value.get("winerror")) is int and value["winerror"] == 10013,
                "Actual installed OS network denial is required around voice inference.")
    return result


def voice_arguments(plan, helper_path, helper_identity, mode):
    return [Path(plan["bundle"]) / ".venv/Scripts/python.exe", "-I", "-B", "-X", "utf8",
        helper_path, mode, "--bundle", Path(plan["bundle"]), "--product", Path(plan["product"]),
        "--source-commit", SOURCE_COMMIT, "--source-tree", SOURCE_TREE,
        "--bundle-manifest-sha256", plan["bundle_manifest_sha256"],
        "--probe-sha256", helper_identity["sha256"], "--work", Path(plan["work"]) / "voice-selected"]


def voice_commands(control, plan, label, report):
    commands = qwen_commands(control, plan, label, report)
    for key in ("GH_READ_TOKEN", "GH_ARTIFACT_READ_TOKEN", "ACTIONS_RUNTIME_TOKEN"):
        commands.env.pop(key, None)
    return commands


def close_voice_identity(control, publisher, plan, before, manifest_raw, report, primary, phase):
    work, product, bundle = Path(plan["work"]), Path(plan["product"]), Path(plan["bundle"])
    try:
        control.require_source_unchanged(product, before, work / "evidence" / ("source-after-" + phase + ".json"))
        require(read_bound(bundle / "bundle-manifest.json", publisher.MAX_MANIFEST) == manifest_raw,
                "The received core manifest changed during the voice phase.")
        publisher._trusted_verify(bundle, manifest_bytes=manifest_raw)
        report.update(source_unchanged=True, complete_bundle_unchanged=True)
    except BaseException as error:
        report["status"] = "FAIL"
        report["identity_closure_error"] = {"class": type(error).__name__, "message": str(error)[:2000]}
        if primary is None:
            primary = error
        else:
            primary.add_note("Voice final identity: " + str(error)[:1024])
    return primary


def prepare_voice(args):
    control, publisher, plan, before, manifest_raw = read_plan(args)
    require(plan["operation"] == "qwen-selected-fields" and args.accept_public_inputs,
            "Prepare public voice inputs only after the two completed original Qwen proposals.")
    work = Path(plan["work"])
    core_receipts(work, plan, plan["core_plan_sha256"])
    _, qwen = qwen_receipts(work, plan, args.plan_sha256)
    helper_path, helper_identity = fixed_voice_helper(VOICE_HELPER_NAME, VOICE_HELPER_BLOB)
    input_path, input_identity = fixed_voice_helper(VOICE_INPUT_NAME, VOICE_INPUT_BLOB)
    _, observer_identity = fixed_voice_helper(VOICE_OBSERVER_NAME, VOICE_OBSERVER_BLOB)
    voice_work = work / "voice-selected"
    require(not os.path.lexists(voice_work), "Never overwrite a previous voice input or preparation attempt.")
    voice_work.mkdir()
    report = {"schema": "resonance.canonical-voice-prepare/1", "status": "FAIL",
        "source_commit": SOURCE_COMMIT, "source_tree": SOURCE_TREE,
        "qwen_plan_sha256": args.plan_sha256, "speech_inference": "NOT_RUN"}
    token = os.environ.pop("GH_READ_TOKEN", "")
    commands = voice_commands(control, plan, "voice-prepare-controller", report)
    primary = None
    try:
        require(type(token) is str and 1 <= len(token) <= 4096,
                "The original public artifact acquisition requires the fixed read-only Actions token.")
        commands.env["GH_READ_TOKEN"] = token
        try:
            workspace = HERE.parents[1].parent
            commands.run("voice-original-public-inputs",
                [Path(plan["controller_python"]["path"]), "-I", "-B", "-X", "utf8", input_path,
                 "--acquisition", workspace / "acquisition",
                 "--historical", workspace / "acquisition-product",
                 "--work", voice_work, "--probe-sha256", input_identity["sha256"],
                 "--accept-public-inputs"], timeout=VOICE_INPUT_SECONDS)
        finally:
            commands.env.pop("GH_READ_TOKEN", None)
            token = None
        inputs_path = voice_work / "input-observations/voice-inputs.json"
        validate_voice_inputs(decode(read_bound(inputs_path)), voice_work)
        commands.run("voice-installed-local-prepare",
            [*voice_arguments(plan, helper_path, helper_identity, "prepare"), "--accept-public-inputs"],
            timeout=600)
        result_path = voice_work / "voice-prepare/qualification.json"
        result = validate_voice_result(decode(read_bound(result_path)), "prepare")
        toolkit = file_identity(voice_work / "toolkit/toolkit.json")
        media = file_identity(voice_work / "ffmpeg/ffmpeg-runtime.json")
        ready = result["toolkit_preparation"]
        require(ready.get("manifest") == toolkit["path"]
                and ready.get("manifest_sha256") == toolkit["sha256"]
                and helper_identity == file_identity(helper_path)
                and input_identity == file_identity(input_path)
                and observer_identity == file_identity(HERE / VOICE_OBSERVER_NAME),
                "The installed preparation or exact input helpers changed.")
        _, same_qwen = qwen_receipts(work, plan, args.plan_sha256)
        require(same_qwen == qwen, "The original Qwen saved qualification changed during voice preparation.")
        next_plan = dict(plan, operation="omnivoice-drafts", qwen_plan_sha256=args.plan_sha256,
            voice_work=str(voice_work), voice_helper=helper_identity, voice_helper_blob=VOICE_HELPER_BLOB,
            voice_input_helper=input_identity, voice_input_helper_blob=VOICE_INPUT_BLOB,
            voice_observer=observer_identity, voice_observer_blob=VOICE_OBSERVER_BLOB,
            voice_inputs=file_identity(inputs_path), voice_preparation=file_identity(result_path),
            toolkit_manifest=toolkit, ffmpeg_manifest=media, qwen_qualification=qwen)
        report["prepared_plan"] = next_plan
        report["status"] = "PREPARED_NOT_EXECUTED"
    except BaseException as error:
        primary = error
        report["error"] = {"class": type(error).__name__, "message": str(error)[:2000]}
    finally:
        commands.env.pop("GH_READ_TOKEN", None)
        token = None
        primary = close_voice_identity(control, publisher, plan, before, manifest_raw,
                                       report, primary, "voice-prepare")
    if primary is None:
        try:
            write(work / "omnivoice-drafts-plan.json", report.pop("prepared_plan"))
            report["plan_sha256"] = hashlib.sha256(read_bound(work / "omnivoice-drafts-plan.json")).hexdigest()
        except BaseException as error:
            primary = error
            report["status"] = "FAIL"
    primary = publish_final(work / "evidence/voice-prepare.json", report, primary)
    if primary is not None:
        raise primary
    print(json.dumps({"status": report["status"], "plan_sha256": report["plan_sha256"]}, sort_keys=True))
    return 0


def execute_voice(args):
    control, publisher, plan, before, manifest_raw = read_plan(args)
    require(plan["operation"] == "omnivoice-drafts", "Use the immutable prepared voice plan.")
    work, voice_work = Path(plan["work"]), Path(plan["work"]) / "voice-selected"
    core_receipts(work, plan, plan["core_plan_sha256"])
    _, qwen = qwen_receipts(work, plan, plan["qwen_plan_sha256"])
    helper_path, helper_identity = fixed_voice_helper(VOICE_HELPER_NAME, VOICE_HELPER_BLOB)
    declarations = {
        "voice_preparation": voice_work / "voice-prepare/qualification.json",
        "voice_inputs": voice_work / "input-observations/voice-inputs.json",
        "toolkit_manifest": voice_work / "toolkit/toolkit.json",
        "ffmpeg_manifest": voice_work / "ffmpeg/ffmpeg-runtime.json",
        "voice_input_helper": HERE / VOICE_INPUT_NAME,
        "voice_observer": HERE / VOICE_OBSERVER_NAME}
    require(plan.get("voice_work") == str(voice_work)
            and plan.get("voice_helper") == helper_identity
            and plan.get("voice_helper_blob") == VOICE_HELPER_BLOB
            and plan.get("voice_input_helper_blob") == VOICE_INPUT_BLOB
            and plan.get("voice_observer_blob") == VOICE_OBSERVER_BLOB
            and plan.get("qwen_qualification") == qwen
            and all(plan.get(key) == file_identity(path) for key, path in declarations.items()),
            "A prepared voice helper, input or saved original Qwen declaration changed.")
    validate_voice_inputs(decode(read_bound(declarations["voice_inputs"])), voice_work)
    validate_voice_result(decode(read_bound(declarations["voice_preparation"])), "prepare")
    phase_path = Path(args.policy_phase_record).resolve(strict=True)
    require(Path(args.policy_script).resolve(strict=True) == Path(plan["policy"]["path"])
            and re.fullmatch(r"[A-Za-z0-9-]{1,100}", args.policy_prefix)
            and phase_path == work / "evidence/firewall-omnivoice-drafts-before.json"
            and checksum(args.policy_phase_sha256)
            and hashlib.sha256(read_bound(phase_path)).hexdigest() == args.policy_phase_sha256,
            "The exact original held voice policy phase changed.")
    report = {"schema": "resonance.canonical-voice-native/1", "status": "FAIL",
        "source_commit": SOURCE_COMMIT, "source_tree": SOURCE_TREE,
        "plan_sha256": args.plan_sha256, "policy_phase_sha256": args.policy_phase_sha256}
    commands = voice_commands(control, plan, "voice-native-controller", report)
    primary = None
    try:
        commands.run("voice-original-saved-drafts",
            [*voice_arguments(plan, helper_path, helper_identity, "qualify"),
             "--authorize-selected-drafts", "--policy-script", args.policy_script,
             "--policy-sha256", plan["policy"]["sha256"], "--policy-prefix", args.policy_prefix,
             "--policy-phase-record", phase_path, "--policy-phase-sha256", args.policy_phase_sha256,
             "--qwen-qualification-sha256", qwen["sha256"],
             "--toolkit-manifest-sha256", plan["toolkit_manifest"]["sha256"],
             "--ffmpeg-manifest-sha256", plan["ffmpeg_manifest"]["sha256"]],
            timeout=VOICE_NATIVE_SECONDS)
        path = voice_work / "voice-qualify/qualification.json"
        actual = validate_voice_result(decode(read_bound(path)), "qualify", qwen=qwen)
        require(helper_identity == file_identity(helper_path)
                and all(plan[key] == file_identity(path) for key, path in declarations.items()),
                "A prepared voice input changed during the actual render.")
        _, same_qwen = qwen_receipts(work, plan, plan["qwen_plan_sha256"])
        require(same_qwen == qwen, "The original saved Qwen qualification changed during voice rendering.")
        report.update(status="PASS", qualification=file_identity(path),
            locales=[row["locale"] for row in actual["drafts"]],
            saved_drafts_rendered=2, owned_families_settled=True)
    except BaseException as error:
        primary = error
        report["error"] = {"class": type(error).__name__, "message": str(error)[:2000]}
    finally:
        primary = close_voice_identity(control, publisher, plan, before, manifest_raw,
                                       report, primary, "voice-native")
        primary = publish_final(work / "evidence/voice-native.json", report, primary)
    if primary is not None:
        raise primary
    print(json.dumps({"status": report["status"], "saved_drafts_rendered": 2}, sort_keys=True))
    return 0


def execute(args):
    # read_plan revalidates every fixed identity again in the selected operation.
    _, _, plan, _, _ = read_plan(args)
    return {"native-core": execute_core, "qwen-selected-fields": execute_qwen,
            "omnivoice-drafts": execute_voice}[plan["operation"]](args)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="operation", required=True)
    incoming = actions.add_parser("receive")
    incoming.add_argument("--product", type=Path, required=True)
    incoming.add_argument("--work", type=Path, required=True)
    incoming.add_argument("--binding", type=Path, required=True)
    for operation in ("execute", "installed-observe", "prepare-qwen", "prepare-voice"):
        command = actions.add_parser(operation)
        command.add_argument("--product", type=Path, required=True)
        command.add_argument("--work", type=Path, required=True)
        command.add_argument("--plan", type=Path, required=True)
        command.add_argument("--plan-sha256", required=True)
        if operation == "execute":
            command.add_argument("--policy-script", type=Path, required=True)
            command.add_argument("--policy-prefix", required=True)
            command.add_argument("--policy-phase-record", type=Path, required=True)
            command.add_argument("--policy-phase-sha256", required=True)
        elif operation == "prepare-qwen":
            command.add_argument("--accept-licenses", action="store_true")
        elif operation == "prepare-voice":
            command.add_argument("--accept-public-inputs", action="store_true")
        else:
            command.add_argument("--observation", choices=("before", "after"), required=True)
    args = parser.parse_args(argv)
    return {"receive": receive, "execute": execute,
            "installed-observe": installed_observe, "prepare-qwen": prepare_qwen,
            "prepare-voice": prepare_voice}[args.operation](args)


if __name__ == "__main__":
    raise SystemExit(main())
