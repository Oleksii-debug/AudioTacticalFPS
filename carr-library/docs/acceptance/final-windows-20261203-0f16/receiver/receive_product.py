#!/usr/bin/env python3
"""Receive the exact qualified Windows artifact; never execute delivered code.

Read one JSON object from stdin. The signed download URL is used in memory only.
Run only after GitHub reports success for the pinned run and supplies its artifact
metadata. Existing destinations and files are never replaced. Failed receives
are left for inspection. Only our outer wrapper is removed after verification.
"""
from __future__ import annotations

import contextlib
import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys
import time
import urllib.parse
import urllib.request
import zipfile

sys.dont_write_bytecode = True

SOURCE_SHA = "34b68a1ea01348eaab619537da1308158777699b"
PRODUCT_TREE = "4cf78bb3735e0b151f4f31332633c05d364db05d"
REPOSITORY_TREE = "c87c0c8f495aa1112ad427b7810e5ce4fe2f36fd"
WORKFLOW_HEAD = "b7aa478e0dd7bd30fadd4ea8da00904a7f8f11d7"
RUN_ID = 47019807588
SOURCE_ROOT = Path("/home/agent/resonance-work-0f16/local-assembly-34b/source")
FROZEN = {
    "carr-library/packaging/create_delivery.py": "e78c2d26401ded1f20d71983b1219fa412b1fd3a",
    "carr-library/packaging/install_windows.py": "cf4c47db526c68b820ea7630cb9ecaa3b55db9f8",
    "carr-library/tests/ui/nvda_capture_plugin.py": "81461ceb09294396ce7ccbc39954719a38c2ab31",
}
APPLICATION = "Universal-Research-Library-Application-" + SOURCE_SHA[:12] + ".zip"
SOURCES = "Universal-Research-Library-Sources-" + SOURCE_SHA[:12] + ".zip"
MEMBERS = {APPLICATION, SOURCES, "START_HERE_UK.txt",
           "delivery-verification.json", "installed-qualification.json"}
WRAPPER = "github-artifact-wrapper.zip"
RECEIPT = "root-download-verification.json"
CHUNK = 1024 * 1024
MAX_ARTIFACT = 3 * 1024 ** 3
MAX_METADATA = 8 * CHUNK
RESERVE = 64 * CHUNK
MINIMUM_MODULES = {
    "tests/e2e/test_semantic_runtime.py": 10,
    "tests/e2e/test_academic_workflow.py": 6,
    "tests/e2e/test_academic_workflows.py": 4,
    "tests/e2e/test_notebook_research_workflow.py": 11,
    "tests/e2e/test_academic_document_export.py": 10,
    "tests/e2e/test_research_workflow_roundtrip.py": 1,
    "tests/e2e/test_research_workflows.py": 5,
    "tests/e2e/test_advanced_research_search.py": 10,
    "tests/audio/test_publication_alias.py": 11,
    "tests/audio/test_res12_stage_close.py": 14,
    "tests/audio/test_managed_playback_queue.py": 56,
    "tests/ui/test_managed_playback_queue.py": 20,
}
QUERY_NAMES = {
    "en": ["Research Search Center", "Search query (Enter starts search)"],
    "uk": ["Центр наукового пошуку", "Пошуковий запит (Enter запускає пошук)"],
}


def require(value, message):
    if not value:
        raise ValueError(message)


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "Duplicate JSON key.")
        result[key] = value
    return result


def invalid_number(_):
    raise ValueError("Non-finite JSON number.")


def decode(raw):
    require(len(raw) <= MAX_METADATA, "Metadata exceeds its size limit.")
    result = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_object,
                        parse_constant=invalid_number)
    require(type(result) is dict, "Expected a JSON object.")
    return result


def positive_int(value):
    return type(value) is int and value > 0


def checksum(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def identity(info):
    return info.st_dev, info.st_ino


def stamp(info):
    return (*identity(info), info.st_size, info.st_mtime_ns, info.st_ctime_ns)


class Directory:
    """Hold every directory component; use no-follow, exclusive openat writes."""
    def __init__(self, value, *, create=False):
        require(sys.platform.startswith("linux") and hasattr(os, "O_NOFOLLOW"),
                "This receiver requires Linux no-follow directory operations.")
        require(isinstance(value, str) and value.startswith("/") and "\x00" not in value,
                "Use an absolute destination or source path.")
        self.path = Path(value)
        require(str(self.path) == value and ".." not in self.path.parts,
                "Use a normalized absolute path without parent traversal.")
        self.fds, self.links, self.files = [], [], {}
        flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
        try:
            self.fds.append(os.open("/", flags))
            parts = self.path.parts[1:]
            require(bool(parts) or not create, "Cannot create the filesystem root.")
            for index, name in enumerate(parts):
                parent = self.fds[-1]
                if create and index == len(parts) - 1:
                    os.mkdir(name, mode=0o700, dir_fd=parent)
                child = os.open(name, flags, dir_fd=parent)
                self.fds.append(child)
                self.links.append((parent, name, identity(os.fstat(child))))
            self.fd = self.fds[-1]
            self.check()
        except BaseException:
            self.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self, *unused):
        self.close()

    def close(self):
        for fd in reversed(self.fds):
            os.close(fd)
        self.fds.clear()

    def check(self):
        for parent, name, expected in self.links:
            info = os.stat(name, dir_fd=parent, follow_symlinks=False)
            require(stat.S_ISDIR(info.st_mode) and identity(info) == expected,
                    "A directory component changed.")

    def info(self, name):
        self.check()
        info = os.stat(name, dir_fd=self.fd, follow_symlinks=False)
        require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1,
                "Expected an owned, unlinked regular file.")
        return info

    def space(self, needed):
        self.check()
        usage = os.fstatvfs(self.fd)
        require(usage.f_bavail * usage.f_frsize >= needed + RESERVE,
                "Insufficient space on the destination filesystem.")

    @contextlib.contextmanager
    def new(self, name):
        require(name in MEMBERS | {WRAPPER, RECEIPT}, "Unexpected output filename.")
        self.check()
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
        fd = os.open(name, flags, 0o600, dir_fd=self.fd)
        with os.fdopen(fd, "wb") as stream:
            require(stat.S_ISREG(os.fstat(stream.fileno()).st_mode),
                    "Output is not a regular file.")
            yield stream
            stream.flush()
            os.fsync(stream.fileno())
            recorded = stamp(os.fstat(stream.fileno()))
        require(stamp(self.info(name)) == recorded, "Output changed before admission.")
        self.files[name] = recorded

    @contextlib.contextmanager
    def read(self, name):
        require(name in self.files, "File was not created by this receive operation.")
        require(stamp(self.info(name)) == self.files[name], "Owned output changed.")
        fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=self.fd)
        with os.fdopen(fd, "rb") as stream:
            require(stamp(os.fstat(stream.fileno())) == self.files[name],
                    "Output changed before reading.")
            yield stream
            require(stamp(os.fstat(stream.fileno())) == self.files[name],
                    "Output changed during reading.")
        require(stamp(self.info(name)) == self.files[name], "Output changed after reading.")

    def metadata(self, name):
        with self.read(name) as stream:
            return decode(stream.read(MAX_METADATA + 1))

    def verify_members(self, extra):
        self.check()
        require(set(os.listdir(self.fd)) == MEMBERS | set(extra),
                "Unexpected destination entries.")
        for name in self.files:
            require(stamp(self.info(name)) == self.files[name], "A received file changed.")

    def remove_wrapper(self):
        require(stamp(self.info(WRAPPER)) == self.files[WRAPPER], "Wrapper changed.")
        os.unlink(WRAPPER, dir_fd=self.fd)
        del self.files[WRAPPER]
        os.fsync(self.fd)


def read_frozen(relative):
    path = SOURCE_ROOT / relative
    with Directory(str(path.parent)) as parent:
        fd = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                     dir_fd=parent.fd)
        with os.fdopen(fd, "rb") as stream:
            before = os.fstat(stream.fileno())
            require(stat.S_ISREG(before.st_mode) and before.st_size <= CHUNK,
                    "Invalid frozen source file.")
            raw = stream.read(CHUNK + 1)
            require(stamp(os.fstat(stream.fileno())) == stamp(before),
                    "Frozen source changed while reading.")
        parent.check()
        require(stamp(os.stat(path.name, dir_fd=parent.fd, follow_symlinks=False)) == stamp(before),
                "Frozen source path changed.")
    digest = hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()
    require(digest == FROZEN[relative], "Frozen verifier source does not match its reviewed blob.")
    return raw


def load_checker():
    originals = {name: read_frozen(name) for name in FROZEN}
    name = "carr-library/packaging/create_delivery.py"
    namespace = {"__name__": "resonance_frozen_delivery_receiver",
                 "__file__": str(SOURCE_ROOT / name)}
    # This is reviewed local verifier code, never a file from the downloaded ZIP.
    exec(compile(originals[name], namespace["__file__"], "exec"), namespace)
    require(namespace["_tree"](SOURCE_SHA) == REPOSITORY_TREE,
            "The frozen checkout cannot resolve the exact source tree offline.")
    return namespace, originals


def https_url(value):
    require(isinstance(value, str) and 1 <= len(value) <= 32768,
            "Missing or oversized download URL.")
    parsed = urllib.parse.urlsplit(value)
    require(parsed.scheme == "https" and parsed.hostname and not parsed.username
            and not parsed.password and parsed.port in (None, 443) and not parsed.fragment,
            "The artifact download requires a plain HTTPS URL.")
    return value


class Redirects(urllib.request.HTTPRedirectHandler):
    max_repeats = 2
    max_redirections = 3

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return super().redirect_request(req, fp, code, msg, headers, https_url(newurl))


def validate_input(data):
    expected = {"download_url", "artifact_id", "artifact_sha256", "artifact_bytes", "run_id",
                "run_conclusion", "source_sha", "product_tree", "workflow_head", "destination"}
    require(set(data) == expected, "Input fields do not match the receiver contract.")
    require(data["source_sha"] == SOURCE_SHA and data["product_tree"] == PRODUCT_TREE
            and data["workflow_head"] == WORKFLOW_HEAD and data["run_id"] == RUN_ID
            and type(data["run_id"]) is int and data["run_conclusion"] == "success",
            "Artifact metadata does not identify the qualified current release.")
    require(positive_int(data["artifact_id"]) and positive_int(data["artifact_bytes"])
            and data["artifact_bytes"] <= MAX_ARTIFACT, "Invalid artifact metadata size or ID.")
    digest = data["artifact_sha256"]
    if isinstance(digest, str) and digest.startswith("sha256:"):
        digest = digest[len("sha256:"):]
    require(checksum(digest), "Invalid artifact checksum.")
    data["artifact_sha256"] = digest
    https_url(data["download_url"])
    return data


def download(data, destination, deadline):
    destination.space(data["artifact_bytes"])
    digest, total = hashlib.sha256(), 0
    opener = urllib.request.build_opener(Redirects())
    request = urllib.request.Request(data["download_url"],
        headers={"Accept": "application/zip", "Accept-Encoding": "identity",
                 "User-Agent": "Resonance-qualified-product-receiver/1"})
    with destination.new(WRAPPER) as target:
        with opener.open(request, timeout=20) as response:
            require(response.status == 200, "Artifact download did not return HTTP 200.")
            https_url(response.geturl())
            length = response.headers.get("Content-Length")
            require(length is None or (length.isdecimal() and int(length) == data["artifact_bytes"]),
                    "Artifact response size differs from GitHub metadata.")
            while True:
                require(time.monotonic() < deadline, "Artifact receive exceeded its deadline.")
                block = response.read(CHUNK)
                if not block:
                    break
                total += len(block)
                require(total <= data["artifact_bytes"], "Artifact exceeded its declared size.")
                digest.update(block)
                target.write(block)
    require(total == data["artifact_bytes"] and digest.hexdigest() == data["artifact_sha256"],
            "Downloaded artifact bytes or SHA256 do not match GitHub metadata.")


@contextlib.contextmanager
def bounded_zip(stream, *, entries, directory_bytes):
    # Use the stdlib's existing end-record parser only to bound allocation.
    # All inner ZIP layout/frame/payload integrity is checked by verify_archives.
    end = zipfile._EndRecData(stream)
    require(end is not None and end[zipfile._ECD_SIZE] <= directory_bytes
            and end[zipfile._ECD_ENTRIES_TOTAL] <= entries
            and not end[zipfile._ECD_DISK_NUMBER] and not end[zipfile._ECD_DISK_START],
            "Archive directory exceeds its bounds.")
    stream.seek(0)
    with zipfile.ZipFile(stream) as archive:
        yield archive


def extract_outer(destination, deadline):
    hashes = {}
    with destination.read(WRAPPER) as stream:
        with bounded_zip(stream, entries=5, directory_bytes=CHUNK) as archive:
            infos = archive.infolist()
            require(len(infos) == 5 and {item.filename for item in infos} == MEMBERS,
                    "The artifact must contain exactly the five declared product files.")
            total = sum(item.file_size for item in infos)
            require(total <= MAX_ARTIFACT, "Outer archive expands beyond its limit.")
            destination.space(total)
            for item in infos:
                require(item.orig_filename == item.filename and not item.is_dir()
                        and stat.S_IFMT(item.external_attr >> 16) in (0, stat.S_IFREG)
                        and not item.external_attr & (stat.FILE_ATTRIBUTE_DIRECTORY |
                                                      stat.FILE_ATTRIBUTE_REPARSE_POINT)
                        and not item.flag_bits & (1 | 0x40 | 0x2000)
                        and item.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED),
                        "Linked, encrypted or unsupported artifact entry.")
                limit = MAX_ARTIFACT if item.filename in (APPLICATION, SOURCES) else MAX_METADATA
                require(0 <= item.file_size <= limit, "Artifact member exceeds its size limit.")
                digest, size = hashlib.sha256(), 0
                with archive.open(item) as member, destination.new(item.filename) as target:
                    while True:
                        require(time.monotonic() < deadline, "Artifact receive exceeded its deadline.")
                        block = member.read(CHUNK)
                        if not block:
                            break
                        size += len(block)
                        require(size <= item.file_size, "Artifact member exceeded its declared size.")
                        digest.update(block)
                        target.write(block)
                require(size == item.file_size, "Truncated artifact member.")
                hashes[item.filename] = {"sha256": digest.hexdigest(), "bytes": size}
    return hashes


def validate_installed(receipt, manifest_sha, archives, observer_hash):
    require(receipt["status"] == "PASS" and receipt["source_sha"] == SOURCE_SHA
            and receipt["product_tree"] == PRODUCT_TREE and receipt["platform"] == "win32"
            and receipt["manifest_sha256"] == manifest_sha, "Installed qualification identity failed.")
    expected = {
        "model_and_sources": "ACTUAL_EXECUTION", "native_controls": "ACTUAL_EXECUTION",
        "native_egress": "ACTIVE_OUTBOUND_BLOCK_RULES",
        "native_system_runtime": "VERIFIED_EXISTING_MICROSOFT_RUNTIME",
        "microsoft_installer_execution": "NOT_NEEDED_EXISTING_SYSTEM_RUNTIME",
        "missing_runtime_interactive_setup": "NOT_RUN", "delivered_entrypoint": "Setup.cmd",
    }
    require(all(receipt.get(key) == value for key, value in expected.items()),
            "Installed qualification scope differs from the qualified workflow.")
    require(receipt["transferred_native_supplement"] is False
            and receipt["transferred_audio_runtime"] is False
            and receipt["transfer_archives"] == archives, "Installed archive binding failed.")
    observed = receipt["observed_modules"]
    require(type(observed) is dict and set(observed) == set(MINIMUM_MODULES),
            "Installed test module inventory differs.")
    require(all(type(observed[path]) is int and observed[path] >= count
                for path, count in MINIMUM_MODULES.items()), "Installed case counts are insufficient.")
    total = sum(observed.values())
    core = sum(count for path, count in observed.items() if path.startswith("tests/e2e/"))
    require(type(receipt["installed_cases"]) is int and receipt["installed_cases"] == total >= 158
            and type(receipt["core_installed_cases"]) is int and receipt["core_installed_cases"] == core
            and type(receipt["focused_publication_cases"]) is int
            and receipt["focused_publication_cases"] == total - core,
            "Installed case totals do not reconcile.")
    nvda = receipt["nvda"]
    require(nvda["status"] == "PASS" and nvda["scope"] == "NVDA_GENERATED_TEXT"
            and nvda["version"] == "2026.3.2" and nvda["observer_sha256"] == observer_hash,
            "NVDA qualification identity failed.")
    require(all(nvda[key] == "NOT_RUN" for key in
                ("physical_audio", "physical_keyboard", "audio_synthesis", "manual_listening")),
            "NVDA receipt overstates its execution scope.")
    require(type(nvda["locales"]) is dict and set(nvda["locales"]) == {"en", "uk"},
            "NVDA qualification must contain exactly English and Ukrainian.")
    for language, required in QUERY_NAMES.items():
        row = nvda["locales"][language]
        require(row["status"] == "PASS" and type(row["exit_code"]) is int and row["exit_code"] == 0
                and type(row["speech_assertions"]) is int and row["speech_assertions"] == 12
                and positive_int(row["checks"]) and positive_int(row["generated_speech_events"])
                and checksum(row["result_sha256"]) and checksum(row["events_sha256"]),
                "NVDA locale qualification failed.")
        actual = row["query_actual_text"]
        require(row["query_required_text"] == required and type(actual) is list and actual
                and all(isinstance(part, str) for part in actual),
                "Missing actual NVDA query speech.")
        spoken = " ".join(actual).casefold()
        require(spoken.strip() and all(part.casefold() in spoken for part in required),
                "Actual NVDA query speech does not contain its required labels.")
    return {"installed_cases": total, "core_installed_cases": core,
            "focused_publication_cases": total - core, "observed_modules": observed, "nvda": nvda}


def verify_payload(destination, checker, originals, hashes, deadline):
    cancelled = lambda: time.monotonic() >= deadline
    with destination.read(APPLICATION) as stream:
        with bounded_zip(stream, entries=checker["MAX_FILES"] + 1,
                         directory_bytes=32 * CHUNK) as archive:
            name = checker["PREFIX"] + checker["MANIFEST"]
            matches = [item for item in archive.infolist() if item.filename == name]
            require(len(matches) == 1 and matches[0].file_size <= checker["MAX_MANIFEST"],
                    "Missing or oversized sealed manifest.")
            with archive.open(matches[0]) as member:
                raw = member.read(checker["MAX_MANIFEST"] + 1)
    manifest = checker["_manifest"](raw, SOURCE_SHA)
    checker["_require_transferable_runtime_inventory"](manifest)
    require(all(manifest.get(key) is True for key in ("bundled_python", "bundled_model", "bundled_ocr")),
            "The core Python, MiniLM and OCR profile is incomplete.")
    require(manifest.get("bundled_launcher", False) is False
            and {"Setup.cmd", "Install.cmd", "tools/native-setup/setup_local_native.py",
                 "models/MODEL_LICENSE.txt", "models/minilm/README.md"} <= set(manifest["files"]),
            "The required reviewed Setup/model profile is incomplete.")
    delivery = destination.metadata("delivery-verification.json")
    manifest_sha = hashlib.sha256(raw).hexdigest()
    require(type(delivery["schema"]) is int and delivery["schema"] == 1
            and delivery["kind"] == "private-local-delivery"
            and delivery["source_commit"] == SOURCE_SHA and delivery["source_tree"] == REPOSITORY_TREE
            and delivery["manifest_sha256"] == manifest_sha
            and delivery["manifest_bytes"] == len(raw)
            and delivery["manifest_payload_files"] == len(manifest["files"])
            and delivery["archive_prefix"] == checker["PREFIX"], "Delivery receipt identity failed.")
    require(delivery["boundaries"]["manifest_unchanged"] is True
            and delivery["boundaries"]["both_archives_required"] is True,
            "Delivery receipt does not require the unchanged two-archive union.")
    declared = delivery["archives"]
    require(type(declared) is dict and set(declared) == {"application", "sources"},
            "Delivery receipt must bind exactly two archives.")
    for kind, name in (("application", APPLICATION), ("sources", SOURCES)):
        row = declared[kind]
        require(row["path"] == name and row["reused"] is False
                and row["sha256"] == hashes[name]["sha256"] and row["bytes"] == hashes[name]["bytes"],
                "Delivery archive receipt does not match the received file.")
    verified = checker["verify_archives"](destination.path / APPLICATION, destination.path / SOURCES,
                                          raw, SOURCE_SHA, cancelled=cancelled)
    for kind in ("application", "sources"):
        for key in ("sha256", "bytes", "entries", "payload_bytes"):
            require(verified[kind][key] == declared[kind][key], "Sealed archive proof differs.")
    require(sum(verified[kind]["payload_bytes"] for kind in verified) - len(raw) <= checker["MAX_TOTAL"],
            "The combined sealed payload exceeds the producer's size limit.")
    qualification = destination.metadata("installed-qualification.json")
    observer = originals["carr-library/tests/ui/nvda_capture_plugin.py"]
    acceptance = validate_installed(qualification, manifest_sha, declared, hashlib.sha256(observer).hexdigest())
    for name, original in originals.items():
        require(read_frozen(name) == original, "The frozen verifier changed.")
    destination.verify_members({WRAPPER})
    return {"manifest_sha256": manifest_sha, "manifest_payload_files": len(manifest["files"]),
            "sealed_archives": {kind: {key: value for key, value in row.items()
                                      if key != "_verified_stamp"} for kind, row in verified.items()},
            "profile": {"bundled_python": True, "bundled_model": True, "bundled_ocr": True,
                        "transferred_native_supplement": False, "transferred_audio_runtime": False},
            "windows_installed_qualification": acceptance}


def main():
    stage, destination = "input", None
    try:
        data = validate_input(decode(sys.stdin.buffer.read(MAX_METADATA + 1)))
        stage = "frozen-verifier"
        checker, originals = load_checker()
        stage = "destination"
        with Directory(data["destination"], create=True) as destination:
            deadline = time.monotonic() + 30 * 60
            stage = "download"
            download(data, destination, deadline)
            stage = "outer-extraction"
            hashes = extract_outer(destination, deadline)
            stage = "sealed-payload-and-installed-qualification"
            proof = verify_payload(destination, checker, originals, hashes, deadline)
            stage = "receipt"
            report = {
                "schema": 1, "status": "PASS",
                "verified_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                "repository": "Oleksii-debug/AudioTacticalFPS",
                "run_id": RUN_ID, "run_conclusion": "success", "workflow_head": WORKFLOW_HEAD,
                "source_sha": SOURCE_SHA, "product_tree": PRODUCT_TREE, "repository_tree": REPOSITORY_TREE,
                "artifact_id": data["artifact_id"], "artifact_sha256": data["artifact_sha256"],
                "artifact_bytes": data["artifact_bytes"], "destination": str(destination.path),
                "github_metadata_origin": "Caller-supplied GitHub tool metadata, checked against these immutable pins.",
                "frozen_verifier_blobs": FROZEN, "received_files": hashes, **proof,
                "receiver_native_execution": "NOT_RUN", "delivered_code_execution": "NOT_RUN",
                "payload_extraction": "NOT_RUN",
                "outer_wrapper_cleanup": "Pending removal of this receiver's verified wrapper only.",
            }
            # Remove only the owned wrapper after every verification has succeeded.
            # The final PASS receipt is exclusive and is written only after cleanup.
            destination.remove_wrapper()
            report["outer_wrapper_cleanup"] = "REMOVED_OWN_VERIFIED_WRAPPER"
            with destination.new(RECEIPT) as stream:
                stream.write((json.dumps(report, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))
            destination.verify_members({RECEIPT})
            print(json.dumps({"status": "PASS", "destination": str(destination.path),
                              "receipt": RECEIPT, "source_sha": SOURCE_SHA}, ensure_ascii=False))
            return 0
    except KeyboardInterrupt:
        # No exception text is emitted: HTTP exceptions can contain signed URLs.
        print(json.dumps({"status": "CANCELLED", "stage": stage}), file=sys.stderr)
        return 130
    except Exception as exc:
        print(json.dumps({"status": "FAIL", "stage": stage, "error_type": type(exc).__name__,
                          "action": "Inspect the owned destination; existing files were not replaced."}),
              file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
