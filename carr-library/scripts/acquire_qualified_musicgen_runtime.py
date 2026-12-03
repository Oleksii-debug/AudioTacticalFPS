"""Read only the source-pinned MusicGen runtime from this repository's storage.

The committed provider declaration is filled from actual successful retention.
Only GET requests are implemented. GitHub credentials are never forwarded to a
storage redirect; downloaded runtime code is verified as data and never run.
"""
from __future__ import annotations

import argparse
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
import tempfile
import threading
import time
import zipfile

REPOSITORY = "Oleksii-debug/AudioTacticalFPS"
API = "/repos/" + REPOSITORY
WORKFLOW = ".github/workflows/res05-windows-musicgen-qualification.yml"
BRANCH = "qualification/res05-musicgen-windows-20261203-0f16"
CHECKOUT = Path(__file__).resolve().parents[1]
BINDING = "docs/acceptance/res05-musicgen-runtime-provider.json"
NAMES = ("MusicGenRuntime-Windows-x64.zip", "MusicGenRuntime-Windows-x64.json", "START_HERE_UK.txt")
GIB = 1024 ** 3
MAX_JSON = 2 * 1024 ** 2
STORAGE_HOSTS = frozenset(("release-assets.githubusercontent.com", "objects.githubusercontent.com",
    "github-cloud.s3.amazonaws.com", "github-production-release-asset-2e65be.s3.amazonaws.com"))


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


def sha(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def write(path, value):
    with Path(path).open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, ensure_ascii=False, sort_keys=True, indent=2)
        stream.write("\n")


def load(relative):
    name = "_musicgen_acquire_" + Path(relative).stem
    spec = importlib.util.spec_from_file_location(name, CHECKOUT / relative)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def integer(value):
    return type(value) is int and value > 0


def checksum(value):
    return type(value) is str and re.fullmatch("[0-9a-f]{64}", value) is not None


def validate_binding(value, runtime):
    require(type(value) is dict and set(value) == {"schema", "repository", "source_commit",
            "workflow_run_id", "workflow_run_attempt", "files", "storage"}
            and value["schema"] == "res05-qualified-runtime-provider/1"
            and value["repository"] == REPOSITORY
            and value["source_commit"] == runtime["source_commit"]
            and value["workflow_run_id"] == runtime["workflow_run_id"]
            and integer(value["workflow_run_id"]) and integer(value["workflow_run_attempt"])
            and type(value["files"]) is dict and set(value["files"]) == set(NAMES),
            "The committed provider declaration is not bound to this qualified runtime.")
    for name, row in value["files"].items():
        maximum = 4 * GIB if name.endswith(".zip") else MAX_JSON
        require(type(row) is dict and set(row) == {"bytes", "sha256"}
                and integer(row["bytes"]) and row["bytes"] <= maximum and checksum(row["sha256"]),
                "Invalid fixed delivery file identity.")
    require(value["files"][NAMES[0]] == {"bytes": runtime["archive_bytes"],
            "sha256": runtime["archive_sha256"]},
            "Provider archive identity differs from the installed application's runtime pin.")
    storage = value["storage"]
    require(type(storage) is dict, "The actual storage provider has not been bound.")
    if storage.get("kind") == "actions-artifact":
        require(set(storage) == {"kind", "artifact_id", "artifact_name", "bytes", "sha256"}
                and integer(storage["artifact_id"]) and integer(storage["bytes"])
                and storage["bytes"] <= 4 * GIB + 32 * 1024 ** 2
                and storage["artifact_name"] == "res05-windows-musicgen-runtime-" + str(value["workflow_run_id"])
                and checksum(storage["sha256"]), "Invalid exact Actions artifact binding.")
    elif storage.get("kind") == "draft-release":
        require(set(storage) == {"kind", "release_id", "tag", "storage_anchor_commit", "assets"}
                and integer(storage["release_id"])
                and storage["tag"] == "musicgen-local-runtime-" + str(value["workflow_run_id"]) + "-" + str(value["workflow_run_attempt"])
                and type(storage["storage_anchor_commit"]) is str
                and re.fullmatch("[0-9a-f]{40}", storage["storage_anchor_commit"]) is not None
                and type(storage["assets"]) is dict and set(storage["assets"]) == set(NAMES)
                and all(integer(identifier) for identifier in storage["assets"].values())
                and len(set(storage["assets"].values())) == 3, "Invalid exact unpublished draft binding.")
    else:
        raise ValueError("The committed declaration needs an actual Actions artifact or unpublished draft.")
    return value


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


def run_identity(client, binding):
    run_id = str(binding["workflow_run_id"])
    run = client.get(API + "/actions/runs/" + run_id)
    require(run.get("id") == binding["workflow_run_id"] and run.get("head_sha") == binding["source_commit"]
            and run.get("run_attempt") == binding["workflow_run_attempt"]
            and run.get("path") == WORKFLOW and run.get("head_branch") == BRANCH
            and run.get("event") == "push" and run.get("status") == "completed"
            and run.get("conclusion") == "success"
            and run.get("repository", {}).get("full_name") == REPOSITORY,
            "The exact runtime producer has not completed its required workflow successfully.")
    rows = client.get(API + "/actions/runs/" + run_id + "/attempts/"
                      + str(binding["workflow_run_attempt"]) + "/jobs?per_page=100")
    jobs = rows.get("jobs", [])
    require(rows.get("total_count") == len(jobs) == 1
            and jobs[0].get("name") == "native-musicgen"
            and jobs[0].get("run_id") == binding["workflow_run_id"]
            and jobs[0].get("head_sha") == binding["source_commit"]
            and jobs[0].get("status") == "completed" and jobs[0].get("conclusion") == "success",
            "The exact native producer job is missing, incomplete or failed.")
    return {"run_id": binding["workflow_run_id"], "run_attempt": binding["workflow_run_attempt"],
            "head_sha": binding["source_commit"], "job_id": jobs[0]["id"], "status": "PASS"}


def artifact_identity(value, binding):
    storage = binding["storage"]
    require(value.get("id") == storage["artifact_id"] and value.get("name") == storage["artifact_name"]
            and value.get("size_in_bytes") == storage["bytes"]
            and value.get("digest") == "sha256:" + storage["sha256"] and value.get("expired") is False
            and value.get("workflow_run", {}).get("id") == binding["workflow_run_id"]
            and value["workflow_run"].get("head_sha") == binding["source_commit"],
            "Actions metadata differs from the exact retained runtime artifact.")


def release_identity(value, binding):
    storage = binding["storage"]
    require(value.get("id") == storage["release_id"] and value.get("draft") is True
            and value.get("prerelease") is True and value.get("published_at") is None
            and value.get("tag_name") == storage["tag"]
            and value.get("target_commitish") == storage["storage_anchor_commit"],
            "Storage is not the exact unpublished draft; its anchor is not the runtime source.")


def extract_outer(path, stage, binding):
    with zipfile.ZipFile(path) as archive:
        items = archive.infolist()
        require(len(items) == 3 and {item.filename for item in items} == set(NAMES),
                "The Actions artifact must contain exactly the three flat runtime delivery files.")
        for item in items:
            expected = binding["files"][item.filename]
            require(not item.is_dir() and not item.flag_bits & 1
                    and stat.S_IFMT(item.external_attr >> 16) in (0, stat.S_IFREG)
                    and item.file_size == expected["bytes"],
                    "The artifact contains a nonregular, encrypted or incorrectly sized member.")
            count, digest = 0, hashlib.sha256()
            with archive.open(item) as incoming, (stage / item.filename).open("xb") as output:
                while block := incoming.read(1024 ** 2):
                    count += len(block)
                    require(count <= expected["bytes"], "Artifact member exceeds its exact allowance.")
                    digest.update(block)
                    output.write(block)
                output.flush()
                os.fsync(output.fileno())
            require(count == expected["bytes"] and digest.hexdigest() == expected["sha256"],
                    "An actual artifact member differs from its source-pinned identity.")


def inspect_runtime(path, runtime, setup, transfer):
    from carr_library.audio.jobs import verified_reader
    with verified_reader(path) as held:
        require(hashlib.file_digest(held, "sha256").hexdigest() == runtime["archive_sha256"],
                "Runtime ZIP changed before complete inventory verification.")
        held.seek(0)
        with zipfile.ZipFile(held) as archive:
            items = archive.infolist()
            require(len(items) == runtime["files"] + 1, "Runtime ZIP entry count differs.")
            names = []
            for item in items:
                names.append(setup._name(item.filename))
                require(not item.is_dir() and not item.flag_bits & 1
                        and stat.S_IFMT(item.external_attr >> 16) in (0, stat.S_IFREG),
                        "Runtime ZIP contains a nonregular or encrypted entry.")
            require(len(names) == len(set(name.casefold() for name in names)), "Runtime ZIP has aliased entries.")
            raw, rows = setup._manifest(archive, runtime)
            require(set(names) == set(rows) | {"runtime-pack.json"}, "Runtime ZIP inventory is incomplete.")
            for name, expected in rows.items():
                item = archive.getinfo(name)
                require(item.file_size == expected["bytes"], "Runtime member length differs from its inventory.")
                count, digest = 0, hashlib.sha256()
                with archive.open(item) as incoming:
                    while block := incoming.read(1024 ** 2):
                        count += len(block)
                        require(count <= expected["bytes"], "Runtime member exceeds its inventory allowance.")
                        digest.update(block)
                require(count == expected["bytes"] and digest.hexdigest() == expected["sha256"],
                        "A runtime member failed its complete hash check.")
            def document(name):
                info = archive.getinfo(name)
                require(info.file_size <= MAX_JSON, "A retained qualification record exceeds its allowance.")
                return decode(archive.read(info))
            descriptor = decode(raw)
            proof = document("qualification/qualification.json")
            tests = document("qualification/regressions.json")
            inference = proof.get("native_inference", {})
            require(proof.get("schema") == "res05-windows-musicgen-candidate/1" and proof.get("status") == "PASS"
                    and proof.get("source", {}).get("source_commit") == runtime["source_commit"]
                    and inference.get("status") == inference.get("actual_musicgen_inference")
                        == inference.get("windows_inference") == "PASS"
                    and inference.get("execution_platform") == "win32"
                    and inference.get("application_origin") == "installed-wheel"
                    and inference.get("standard_installed_product") == "NOT_RUN"
                    and (inference.get("frames"), inference.get("sample_rate"), inference.get("duration_seconds"))
                        == (96000, 48000, 2)
                    and inference.get("inventory") == proof.get("model_runtime_manifest")
                    and inference.get("inventory", {}).get("manifest_sha256")
                        == descriptor.get("qualified_model_manifest_sha256"),
                    "The runtime does not retain its exact actual native component proof.")
            require(tests.get("status") == "PASS" and tests.get("tests") == 24
                    and all(tests.get(name) == 0 for name in
                            ("failures", "errors", "skips", "expected_failures", "unexpected_successes")),
                    "The complete retained runtime-build regressions did not pass.")
            require(rows["SOURCE-MATERIALS.json"]["sha256"] == transfer["source_materials_sha256"],
                    "The actual source materials differ from the qualified transfer record.")
    return {"status": "PASS", "files": len(rows), "unpacked_bytes": runtime["unpacked_bytes"],
            "manifest_sha256": runtime["manifest_sha256"], "runtime_executed": False}


def acquire(args):
    token = os.environ.pop("CARR_MUSICGEN_READ_TOKEN", None)
    native_handle = None
    stage = None
    report = {"schema": "res05-qualified-runtime-acquisition/1", "status": "FAIL",
              "application_source_commit": args.source_commit, "remote_operations": "GET_ONLY",
              "model_downloads": "NONE", "runtime_execution": "NOT_RUN",
              "standard_installed_product": "NOT_RUN"}
    settled = threading.Event()
    def watchdog():
        if not settled.wait(25 * 60):
            print('{"schema":"res05-qualified-runtime-acquisition/1","status":"FAIL","error_type":"TotalDeadlineExceeded"}', flush=True)
            os._exit(124)
    threading.Thread(target=watchdog, name="musicgen-acquisition-deadline", daemon=True).start()
    try:
        require(not os.path.lexists(args.report), "Use a new acquisition receipt path.")
        require(sys.flags.isolated and sys.dont_write_bytecode and sys.flags.utf8_mode,
                "Run the installed application interpreter with -I -B -X utf8.")
        require(args.source_commit == os.environ.get("GITHUB_SHA")
                and re.fullmatch("[0-9a-f]{40}", args.source_commit) is not None,
                "Require this workflow's exact application source.")
        env = dict(os.environ, GIT_NO_LAZY_FETCH="1", GIT_ALLOW_PROTOCOL="")
        head = subprocess.check_output(["git", "--no-replace-objects", "-C", str(CHECKOUT),
                                        "rev-parse", "HEAD"], text=True, timeout=10, env=env).strip()
        require(head == args.source_commit, "The acquisition script checkout belongs to another source.")
        declared = CHECKOUT / BINDING
        with declared.open("rb") as incoming:
            raw = incoming.read(65537)
        require(0 < len(raw) <= 65536, "Provider declaration is missing or exceeds its allowance.")
        expected = subprocess.check_output(["git", "--no-replace-objects", "-C", str(CHECKOUT),
            "rev-parse", "HEAD:carr-library/" + BINDING], text=True, timeout=10, env=env).strip()
        require(hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest() == expected,
                "Provider identity must come from the exact committed source, never a local override.")
        from carr_library.native_runtime import activate_bundled_runtime
        native_handle = activate_bundled_runtime()
        import carr_library, bootstrap
        identity = load("scripts/ci_check.py")
        namespace = {}
        exec(identity.INSTALLED_IDENTITY, namespace)
        roots = {name: Path(package.__file__).resolve(strict=True).parent
                 for name, package in (("carr_library", carr_library), ("bootstrap", bootstrap))}
        count = namespace["verify_packaged_python"](CHECKOUT, roots)
        require(all(root.is_relative_to(Path(sys.prefix).resolve(strict=True)) for root in roots.values()),
                "Runtime acquisition requires the exact installed application's source declarations.")
        from carr_library.audio import musicgen_setup as setup
        from carr_library.audio.jobs import checked_directory
        runtime = setup.plan()["runtime"]
        binding = validate_binding(decode(raw), runtime)
        client = GitHub(token)
        producer = run_identity(client, binding)
        parent = checked_directory(args.destination.parent)
        require(not os.path.lexists(args.destination), "Runtime acquisition never overwrites an existing directory.")
        reserve = sum(row["bytes"] for row in binding["files"].values())
        if binding["storage"]["kind"] == "actions-artifact":
            reserve += binding["storage"]["bytes"]
        require(shutil.disk_usage(parent).free >= reserve + 512 * 1024 ** 2,
                "Not enough space to download and independently verify the exact runtime files.")
        stage = Path(tempfile.mkdtemp(prefix=".res05-acquire-", dir=parent))
        storage = binding["storage"]
        if storage["kind"] == "actions-artifact":
            metadata_path = API + "/actions/artifacts/" + str(storage["artifact_id"])
            artifact_identity(client.get(metadata_path), binding)
            outer = stage / "owned-actions-artifact.zip"
            client.download(metadata_path + "/zip", outer, storage)
            extract_outer(outer, stage, binding)
            artifact_identity(client.get(metadata_path), binding)
            outer.unlink()
        else:
            release_path = API + "/releases/" + str(storage["release_id"])
            release_identity(client.get(release_path), binding)
            assets = client.get(release_path + "/assets?per_page=100")
            require(type(assets) is list and len(assets) == 3
                    and {row.get("id") for row in assets} == set(storage["assets"].values()),
                    "The actual unpublished draft asset set changed.")
            for remote in assets:
                name = remote.get("name")
                require(name in NAMES and remote.get("id") == storage["assets"][name]
                        and remote.get("state") == "uploaded"
                        and remote.get("size") == binding["files"][name]["bytes"]
                        and remote.get("digest") == "sha256:" + binding["files"][name]["sha256"],
                        "A draft asset differs from its fixed name, ID, size or SHA-256.")
                client.download(API + "/releases/assets/" + str(remote["id"]), stage / name, binding["files"][name])
            release_identity(client.get(release_path), binding)
        for name in NAMES:
            require((stage / name).stat().st_size == binding["files"][name]["bytes"]
                    and sha(stage / name) == binding["files"][name]["sha256"], "A downloaded delivery file changed.")
        transfer = decode((stage / NAMES[1]).read_bytes())
        require(transfer.get("schema") == "res05-musicgen-runtime-transfer/1" and transfer.get("status") == "PASS"
                and transfer.get("source_commit") == runtime["source_commit"]
                and transfer.get("workflow_run_id") == runtime["workflow_run_id"]
                and transfer.get("archive") == {"name": NAMES[0], **binding["files"][NAMES[0]]}
                and transfer.get("runtime_pack_manifest_sha256") == runtime["manifest_sha256"]
                and transfer.get("files") == runtime["files"] and transfer.get("unpacked_bytes") == runtime["unpacked_bytes"]
                and transfer.get("native_component_inference") == "PASS"
                and transfer.get("standard_installed_product") == "NOT_RUN"
                and transfer.get("model_files_included") is False and transfer.get("generated_audio_included") is False,
                "The downloaded transfer receipt differs from the installed application's runtime authority.")
        inventory = inspect_runtime(stage / NAMES[0], runtime, setup, transfer)
        require(run_identity(client, binding) == producer, "The runtime producer identity changed during acquisition.")
        require({path.name for path in stage.iterdir()} == set(NAMES), "Unexpected acquired runtime payload.")
        stage.rename(args.destination)
        stage = None
        report.update(status="PASS", runtime_archive=str(args.destination / NAMES[0]),
            provider_binding_git_blob=expected, provider_binding_sha256=hashlib.sha256(raw).hexdigest(),
            installed_python_files=count, producer=producer, runtime_builder_binding=runtime,
            storage_kind=storage["kind"], verified_files=binding["files"], runtime_zip_inventory=inventory)
    except BaseException as error:
        # Unknown transport errors are deliberately not rendered with URLs,
        # headers or server bodies; signed storage locations stay private.
        report["error_type"] = type(error).__name__
        if type(error) is ValueError:
            report["error"] = str(error)[:1000]
    finally:
        if stage is not None:
            shutil.rmtree(stage)
        if native_handle is not None:
            native_handle.close()
        write(args.report, report)
        print(json.dumps(report, ensure_ascii=False, sort_keys=True), flush=True)
        settled.set()
    return 0 if report["status"] == "PASS" else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-commit", required=True)
    parser.add_argument("--destination", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    args.destination, args.report = args.destination.absolute(), args.report.absolute()
    return acquire(args)


if __name__ == "__main__":
    raise SystemExit(main())
