"""Actual installed Hy3 integration: durable Stop, remainder Resume and reading copies.

This controller's native entry is composed separately with the public portable
carrier. These service oracles never supply a gateway, runtime or installed-origin
replacement. Finite source contracts may call the individual oracles with their
explicitly inert owners. A product qualification is possible only through the
separate installed entry and its exact physical-process admission.
"""
from __future__ import annotations

from dataclasses import asdict, replace
from contextlib import contextmanager
import argparse
import importlib.machinery
from hashlib import sha1, sha256
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import subprocess
import sys
import types
from uuid import uuid4
import threading
from time import monotonic_ns, get_clock_info

PRODUCT_COMMIT = "4406cd27de1f3542a93e8ea3d3c23589d66494cb"
PRODUCT_TREE = "3f554041da0af82824e59a1a69699e2e9f347fcc"
SOURCE_TREE = "72540a1a97228a15372ede1b8fe297c129b7d318"
SCOPE = "PORTABLE_INSTALLED_BASE18_HY3_ONLY"
SOURCE_BRANCH = "verification/hymt3-installed-final-product-source-20261204"
NATIVE_BRANCH = "verification/hymt3-installed-final-product-native-20261204"
TOTAL_SECONDS = 14400
INFERENCE_SECONDS = 10800
MAX_JOB_BYTES = 64 * 1024**2
MAX_PUBLIC_BYTES = 128 * 1024**2
MAX_PUBLIC_FILES = 160
MAX_JSON_BYTES = 2 * 1024**2
MAX_LOG_BYTES = 4 * 1024**2
MACHINE_PROGRESS = "Saved machine-draft chunks; human review is still required"
ENGLISH = ("Keep reference A-17 unchanged. Store the blue folder on shelf three."
           "\n\nKeep reference B-29 unchanged. Move the green notebook to shelf five.")
UKRAINIAN = "Збережи номер C-43 без змін. Поклади червону папку на другу полицю."
PASS = "INSTALLED_HY3_STOP_RESUME_AND_READING_COPY_OBSERVED"
RAW_FIELDS = ("tokenize_request", "tokenize_response",
              "completion_request", "completion_response")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def keep(first, later, label):
    if first is None:
        return later
    if first is later:
        return first
    try:
        first.add_note(label + ": " + type(later).__name__ + ": " + str(later))
    except BaseException:
        pass
    return first


def packed(value, maximum=MAX_JSON_BYTES):
    raw = (json.dumps(value, ensure_ascii=True, allow_nan=False,
                      sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")
    require(len(raw) <= maximum, "The complete qualification JSON exceeds its bound.")
    return raw


def unique(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "Duplicate original JSON key.")
        result[key] = value
    return result


def decode(raw):
    require(type(raw) is bytes, "Read actual original bytes.")
    return json.loads(raw.decode("utf-8", errors="strict"), object_pairs_hook=unique,
        parse_constant=lambda _: (_ for _ in ()).throw(ValueError("Nonfinite JSON.")))


def identity(raw):
    require(type(raw) is bytes, "Only actual bytes have a retained identity.")
    return {"bytes": len(raw), "sha256": sha256(raw).hexdigest(),
            "git_blob": sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()}


def relative(value):
    require(type(value) is str and re.fullmatch(r"[a-z0-9][a-z0-9_.-]*(/[a-z0-9][a-z0-9_.-]*)*", value)
            and all(part not in (".", "..") for part in value.split("/"))
            and value.endswith((".json", ".txt", ".log")),
            "Only the fixed text evidence namespace is admitted.")
    return value


def text_original(raw, *, json_value=False, maximum=MAX_JSON_BYTES):
    require(type(raw) is bytes and len(raw) <= maximum, "The complete text original exceeds its bound.")
    text = raw.decode("utf-8", errors="strict")
    require("\0" not in text and all(ord(char) >= 32 or char in "\t\r\n" for char in text),
            "A binary or control-byte body cannot enter the public text inventory.")
    if json_value:
        decode(raw)
    require(text.encode("utf-8") == raw, "The exact UTF-8 original changed.")
    return raw


def plain(path, *, directory=False):
    path = Path(path)
    require(path.is_absolute() and path.resolve(strict=True) == path,
            "Use an existing canonical absolute owned path.")
    for current in (path, *path.parents):
        info = current.lstat()
        require(not stat.S_ISLNK(info.st_mode)
                and not getattr(info, "st_file_attributes", 0) & 0x400,
                "Evidence and its parents cannot be links or reparse points.")
    info = path.lstat()
    require(stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode),
            "The selected owned path changed its type.")
    return info


def read_original(path, maximum):
    before = plain(path)
    require(0 <= before.st_size <= maximum, "The original exceeds its stat-before-read bound.")
    first, raw = None, None
    stream = None
    try:
        stream = Path(path).open("rb")
        opened = os.fstat(stream.fileno())
        require((before.st_dev, before.st_ino, before.st_size)
                == (opened.st_dev, opened.st_ino, opened.st_size),
                "The original changed during open.")
        raw = stream.read(maximum + 1)
        require(len(raw) == before.st_size, "The complete original changed during read.")
        after = plain(path)
        require((before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns)
                == (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns),
                "The retained original changed during readback.")
    except BaseException as error:
        first = error
    finally:
        if stream is not None:
            try:
                stream.close()
            except BaseException as error:
                first = keep(first, error, "Original reader close")
    if first is not None:
        raise first.with_traceback(first.__traceback__)
    return raw


class Window:
    """One original host window and a nested inference window; neither resets."""
    def __init__(self, start_ns, deadline_ns, *, clock=monotonic_ns):
        require(type(start_ns) is int and type(deadline_ns) is int
                and 0 <= start_ns < deadline_ns
                and deadline_ns - start_ns <= TOTAL_SECONDS * 10**9,
                "The inherited total deadline changed.")
        self.start_ns, self.deadline_ns, self.clock = start_ns, deadline_ns, clock
        self.inference_started_ns = self.inference_deadline_ns = None
        self.check()

    def check(self):
        now = self.clock()
        require(type(now) is int and self.start_ns <= now, "The monotonic clock domain changed.")
        if now >= self.deadline_ns:
            raise TimeoutError("The original 14400-second total window expired.")
        if self.inference_deadline_ns is not None and now >= self.inference_deadline_ns:
            raise TimeoutError("The original 10800-second combined inference window expired.")
        return False

    def begin_inference(self):
        self.check()
        require(self.inference_deadline_ns is None, "The inference allowance cannot restart.")
        self.inference_started_ns = self.clock()
        self.inference_deadline_ns = min(self.deadline_ns,
            self.inference_started_ns + INFERENCE_SECONDS * 10**9)
        self.check()

    def receipt(self):
        now = self.clock()
        require(type(now) is int and self.start_ns <= now < self.deadline_ns
                and (self.inference_deadline_ns is None or now < self.inference_deadline_ns),
                "The actual completed observation is outside the original window.")
        return {"start_ns": self.start_ns, "deadline_ns": self.deadline_ns,
                "inference_started_ns": self.inference_started_ns,
                "inference_deadline_ns": self.inference_deadline_ns,
                "observed_ns": now}


class TextInventory:
    """Explicit create-only original names; never copy a directory or binary input."""
    def __init__(self, root):
        self.root = Path(root)
        info = plain(self.root, directory=True)
        require(not tuple(self.root.iterdir()), "The public text directory must be fresh.")
        self.directory_identity = (info.st_dev, info.st_ino)
        self.rows = {}
        self.total = 0

    def check(self):
        info = plain(self.root, directory=True)
        require((info.st_dev, info.st_ino) == self.directory_identity,
                "The public evidence directory changed.")

    def add(self, name, raw, *, maximum=MAX_JSON_BYTES, origin="ACTUAL_PRODUCER_BYTES"):
        name = relative(name)
        require(name not in self.rows and len(self.rows) < MAX_PUBLIC_FILES,
                "The fixed original inventory has a duplicate or exceeds its count.")
        raw = text_original(raw, json_value=name.endswith(".json"), maximum=maximum)
        require(self.total + len(raw) <= MAX_PUBLIC_BYTES,
                "The complete selected text inventory exceeds its aggregate bound.")
        self.check()
        path = self.root.joinpath(*name.split("/"))
        path.parent.mkdir(parents=True, exist_ok=True)
        plain(path.parent, directory=True)
        first = None
        stream = None
        try:
            stream = path.open("xb")
            require(stream.write(raw) == len(raw), "The complete original write was short.")
            stream.flush()
            os.fsync(stream.fileno())
        except BaseException as error:
            first = error
        finally:
            if stream is not None:
                try:
                    stream.close()
                except BaseException as error:
                    first = keep(first, error, "Original writer close")
        if first is not None:
            raise first.with_traceback(first.__traceback__)
        require(read_original(path, maximum) == raw, "The written original did not read back exactly.")
        self.check()
        self.rows[name] = dict(path=name, maximum=maximum, origin=origin, **identity(raw))
        self.total += len(raw)
        return self.rows[name]

    def json(self, name, value, *, maximum=MAX_JSON_BYTES, origin="ACTUAL_CONTROLLER_OBSERVATION"):
        return self.add(name, packed(value, maximum), maximum=maximum, origin=origin)

    def original(self, name, path, maximum):
        return self.add(name, read_original(path, maximum), maximum=maximum)

    def verify(self):
        self.check()
        actual = set()
        for directory, directories, filenames in os.walk(self.root, followlinks=False):
            plain(Path(directory), directory=True)
            for name in directories:
                plain(Path(directory) / name, directory=True)
            for name in filenames:
                path = Path(directory) / name
                actual.add(path.relative_to(self.root).as_posix())
                require(len(actual) <= MAX_PUBLIC_FILES, "The public evidence inventory expanded.")
        require(actual == set(self.rows), "An unlisted text or binary file entered the public directory.")
        for name, row in self.rows.items():
            raw = read_original(self.root / name, row["maximum"])
            text_original(raw, json_value=name.endswith(".json"), maximum=row["maximum"])
            require(identity(raw) == {key: row[key] for key in ("bytes", "sha256", "git_blob")},
                    "An original changed before artifact admission.")
        return {"files": list(self.rows.values()), "bytes": self.total,
                "maximum_bytes": MAX_PUBLIC_BYTES, "binary_members": 0}


def api():
    from carr_library.assistant import translation as service
    from carr_library.assistant import translation_hymt3 as hy
    from carr_library.assistant import translation_hymt3_evidence as evidence
    from carr_library.assistant import translation_state as state
    from carr_library.assistant import translation_review as review
    from carr_library.assistant.models import canonical
    from carr_library.operations.broker import ResourceBroker
    return service, hy, evidence, state, review, canonical, ResourceBroker


def saved_job(service, job_id):
    _, _, _, state, _, canonical, _ = api()
    path = service.jobs.path(job_id)
    raw = read_original(path, MAX_JOB_BYTES)
    value = state.validate_translation_job(decode(raw))
    require(canonical(value) == canonical(service.jobs.load(job_id)),
            "The reopened complete job differs from the service's actual readback.")
    return value, raw


def closed_runtime(record, expected, binding):
    _, hy, evidence, _, _, _, _ = api()
    evidence.validate(record)
    require(record["status"] == expected and record["binding"] == binding,
            "The runtime attempt has the wrong closed status or registered binding.")
    metadata = record["metadata"]
    require(metadata.get("native_admitted") is True
            and type(metadata.get("pid")) is int and metadata["pid"] > 0,
            "The closed receipt has no actual admitted native process.")
    require(metadata.get("owned_family_settled") is True
            and metadata.get("assets_rechecked") is True
            and metadata.get("input_readers_closed") is True
            and metadata.get("source_readers_closed") is True
            and metadata.get("cleanup_errors") == [],
            "The exact runtime or its held resources are not positively closed.")
    from carr_library.assistant import translation_hymt3_model as model
    plan = metadata["token_plan"]  # evidence.validate already re-admits the full fixed model plan
    before_raw = evidence.snapshot(record, "stderr") + b"\n" + evidence.snapshot(record, "stdout")
    after_raw = evidence.bytes_from(record["streams"]["stderr"]) + b"\n" + evidence.bytes_from(record["streams"]["stdout"])
    before = model.loaded_tokens(before_raw, plan)
    after = model.loaded_tokens(after_raw, plan)
    require(before == metadata.get("loaded_before") and after == metadata.get("loaded_after")
            and before["roles"] == after["roles"] and before["eog"] == after["eog"]
            and plan.get("argv_overrides") == ["tokenizer.ggml.eom_token_id=int:127967"],
            "The actual before/final loaded-role originals or sole absent-EOM override changed.")
    require(metadata.get("reservation", {}).get("request", {}).get("cpu_slots") == 2
            and metadata["reservation"]["request"].get("memory_bytes") == 9 * 1024**3,
            "The real full-pool runtime reservation differs from two CPUs and nine GiB.")
    return record


def no_active_owners(service, broker):
    snapshot = broker.snapshot()
    require(snapshot["leases"] == [], "An actual resource lease remains active.")
    folder = service.root / "runtime" / "hymt3"
    if folder.exists():
        plain(folder, directory=True)
        require(tuple(folder.iterdir()) == (), "An unadopted runtime original directory remains.")
    return snapshot


def retain_job_texts(inventory, label, job, raw):
    _, hy, evidence, state, _, canonical, _ = api()
    state.validate_translation_job(job)
    require(canonical(job) == canonical(decode(raw)),
            "The retained job bytes differ from the complete service original.")
    parts, mask = state.job_parts(job)
    selected = []
    for number, wrapper in enumerate(job["runtime_attempts"]):
        record = wrapper["originals"]
        prefix = label + "/runtime-" + str(number)
        # Validate every nested raw body before copying the enclosing job JSON:
        # a base64 envelope is not permission to publish binary input fragments.
        for kind in evidence.KINDS:
            final = evidence.bytes_from(record["streams"][kind])
            selected.append((prefix + "." + kind + ".log", final, MAX_LOG_BYTES,
                             "EXACT_BYTES_FROM_SAVED_RUNTIME_ORIGINAL"))
            early = evidence.snapshot(record, kind)
            selected.append((prefix + ".before-" + kind + ".log", early, MAX_LOG_BYTES,
                             "VERIFIED_ORIGINAL_PREFIX_FROM_SAVED_RUNTIME"))
        for kind in ("health", "models"):
            selected.append((prefix + "." + kind + ".json",
                evidence.bytes_from(record["readiness"][kind]), evidence.MAX_READINESS_BYTES,
                "EXACT_BYTES_FROM_SAVED_READINESS_ORIGINAL"))
    for row in job["receipts"]:
        if row["operation_id"] is None:
            continue
        journal = row["originals"]
        hy.validate_journal(journal, text=parts[row["index"]], source=job["source_language"],
                            target=job["target_language"], complete=True)
        for name in RAW_FIELDS:
            maximum = hy.MAX_REQUEST_BYTES if name.endswith("_request") else hy.wire.MAX_RESPONSE
            raw_body = hy.unpack(journal[name], maximum=maximum)
            selected.append((label + "/chunk-" + str(row["index"]) + "." + name + ".json",
                raw_body, maximum, "EXACT_BYTES_FROM_SAVED_TWO_WIRE_ORIGINAL"))
    text_original(raw, json_value=True, maximum=MAX_JOB_BYTES)
    for name, body, maximum, origin in selected:
        relative(name)
        text_original(body, json_value=name.endswith(".json"), maximum=maximum)
    require(inventory.total + len(raw) + sum(len(row[1]) for row in selected) <= MAX_PUBLIC_BYTES
            and len(inventory.rows) + 1 + len(selected) <= MAX_PUBLIC_FILES,
            "The complete job and every selected text original cannot fit the fixed public allowance.")
    inventory.add(label + ".job.json", raw, maximum=MAX_JOB_BYTES)
    for name, body, maximum, origin in selected:
        inventory.add(name, body, maximum=maximum, origin=origin)
    return {"job": identity(raw), "source_sha256": job["source_sha256"],
            "remote_receipts": sum(row["operation_id"] is not None for row in job["receipts"]),
            "runtime_attempts": [wrapper["originals"]["id"] for wrapper in job["runtime_attempts"]]}


def run_job(service, profile, text, source, target, *, inventory, label, window, stop_after_first, owned_jobs=None):
    service_api, hy, evidence, state, review, canonical, ResourceBroker = api()
    window.check()
    preview = service.preview(profile, text, source, target)
    binding = service.runtime_binding(profile)
    require(preview["runtime_binding"] == binding and preview["calls"] == (2 if stop_after_first else 1),
            "The actual fixed synthetic job has the wrong logical operation count.")
    approval = service_api.translation_approval(profile, text, source, target, 0, runtime_binding=binding)
    job_id = service.submit(profile, text, source, target, approval=approval,
                            title="Synthetic installed Hy3 " + label, cancelled=window.check)
    if owned_jobs is not None:
        require(type(owned_jobs) is list and len(owned_jobs) < 2 and label in ("en-uk", "uk-en"),
                "Only the two newly submitted synthetic jobs may be retained diagnostically.")
        owned_jobs.append(dict(id=job_id, label=label))
    job, raw = saved_job(service, job_id)
    parts, mask = state.job_parts(job)
    require(job["source_text"] == text and job["status"] == "queued"
            and job["pending"] is None and job["runtime_attempts"] == []
            and sum(mask) == preview["calls"] and "".join(parts) == text,
            "The exact submitted job does not retain its complete synthetic source.")
    inventory.add(label + ".submitted.json", raw, maximum=MAX_JOB_BYTES)
    inventory.json(label + ".preview.json", preview)
    broker = ResourceBroker.for_app(service.root)
    stop = threading.Event()
    stopped = []
    progress_errors = []

    def cancelled():
        window.check()
        return stop.is_set()

    def progress(done, total, message):
        if message != MACHINE_PROGRESS or not stop_after_first or stop.is_set():
            return
        try:
            window.check()
            current, current_raw = saved_job(service, job_id)
            remote = [row for row in current["receipts"] if row["operation_id"] is not None]
            if len(remote) != 1:
                return
            require(type(done) is int and done == len(current["receipts"])
                    and type(total) is int and total == len(parts)
                    and current["pending"] is None and current["status"] == "running",
                    "Stop must follow the actual first durable receipt and no pending send.")
            snapshot = broker.snapshot()
            require(len(snapshot["leases"]) == 1,
                    "The actual first receipt has no single live full-pool reservation.")
            stopped.append({"completed": done, "total": total, "progress": message,
                "job_original": identity(current_raw),
                "first_receipt": json.loads(canonical(remote[0])),
                "broker": snapshot, "observed_ns": window.clock()})
        except BaseException as error:
            progress_errors.append(error)
        finally:
            stop.set()  # no following logical operation, including on observer failure

    first_error, first_result = None, None
    try:
        first_result = service.resume(job_id, cancelled=cancelled, progress=progress,
            expected_job_sha256=review.job_digest(job))
    except BaseException as error:
        first_error = error
    if progress_errors:
        primary = progress_errors[0]
        if first_error is not None:
            keep(primary, first_error, "Later job or native settlement failure")
        raise primary.with_traceback(primary.__traceback__)
    if first_error is not None:
        raise first_error.with_traceback(first_error.__traceback__)
    window.check()
    first_job, first_raw = saved_job(service, job_id)
    require(first_job["source_text"] == text and first_job["pending"] is None,
            "The original source or exact send settlement changed.")
    if stop_after_first:
        require(len(stopped) == 1 and stop.is_set() and first_result["status"] == "paused"
                and first_job["status"] == "paused" and len(first_job["runtime_attempts"]) == 1,
                "Explicit Stop did not preserve one paused, positively closed attempt.")
        remote = [row for row in first_job["receipts"] if row["operation_id"] is not None]
        require(len(remote) == 1 and canonical(remote[0]) == canonical(stopped[0]["first_receipt"]),
                "The saved first machine receipt changed before Stop settlement.")
        closed_runtime(first_job["runtime_attempts"][0]["originals"], "STOPPED", binding)
        inventory.json(label + ".stop.json", stopped[0])
        retain_job_texts(inventory, label + "-paused", first_job, first_raw)
        inventory.json(label + ".paused-broker.json", no_active_owners(service, broker))
        inventory.add(label + ".first-receipt-before.json", canonical(remote[0]).encode("utf-8"),
                      origin="CANONICAL_RECEIPT_FIELD_FROM_EXACT_PAUSED_JOB")
        first_receipts = canonical(first_job["receipts"])
        first_attempt = canonical(first_job["runtime_attempts"][0])
        first_ledger = service.gateway.ledger.report(job_id)
        require(len(first_ledger) == 1 and first_ledger[0]["state"] == "complete",
                "Stop did not retain exactly the first completed logical ledger operation.")
        # A new explicit call and exact current job digest authorize only the
        # remaining parts. The original completed receipt is never replayed.
        stop.clear()
        second_result = service.resume(job_id, cancelled=window.check,
            expected_job_sha256=review.job_digest(first_job))
        window.check()
        job, raw = saved_job(service, job_id)
        require(second_result["status"] == "complete" and job["status"] == "complete"
                and canonical(job["receipts"][:len(first_job["receipts"])]) == first_receipts
                and canonical(job["runtime_attempts"][0]) == first_attempt,
                "Explicit remainder Resume changed or repeated an accepted original.")
        require(len(job["runtime_attempts"]) == 2
                and job["runtime_attempts"][1]["originals"]["id"]
                    != job["runtime_attempts"][0]["originals"]["id"],
                "Resume must have exactly one new owned runtime attempt.")
        closed_runtime(job["runtime_attempts"][1]["originals"], "COMPLETE", binding)
        inventory.add(label + ".first-receipt-after.json",
            canonical([row for row in job["receipts"] if row["operation_id"] is not None][0]).encode("utf-8"),
            origin="CANONICAL_RECEIPT_FIELD_FROM_EXACT_COMPLETED_JOB")
        current_ledger = service.gateway.ledger.report(job_id)
        require(len(current_ledger) == 2 and first_ledger[0] in current_ledger,
                "Remainder Resume did not preserve the first exact ledger row.")
        new_remote = [row for row in job["receipts"] if row["operation_id"] is not None][1:]
        require(len(new_remote) == 1 and new_remote[0]["runtime_attempt"]
                == job["runtime_attempts"][1]["originals"]["id"],
                "Only the remaining machine paragraph may use the second runtime.")
    else:
        job, raw = first_job, first_raw
        require(first_result["status"] == "complete" and job["status"] == "complete"
                and len(job["runtime_attempts"]) == 1,
                "The short reverse-direction job did not complete in one owned attempt.")
        closed_runtime(job["runtime_attempts"][0]["originals"], "COMPLETE", binding)
    state.validate_translation_job(job)
    require(job["pending"] is None and len(job["receipts"]) == len(parts)
            and job["source_text"] == text and job["wire_reserve"] == "",
            "The complete job has pending work, altered source or an unreleased reservation.")
    operations = service.gateway.ledger.report(job_id)
    remote = [row for row in job["receipts"] if row["operation_id"] is not None]
    require(len(operations) == len(remote) == preview["calls"]
            and {row["id"] for row in operations} == {row["operation_id"] for row in remote}
            and all(row["state"] == "complete" for row in operations),
            "Actual completed logical operations differ from the exact retained machine receipts.")
    service._check_receipts(job, {row["id"]: row for row in operations})
    for index, row in enumerate(job["receipts"]):
        if not mask[index]:
            require(row["text"] == parts[index] and row["operation_id"] is None,
                    "A literal separator was sent or changed.")
    retained = retain_job_texts(inventory, label + "-complete", job, raw)
    inventory.json(label + ".ledger.json", operations)
    inventory.json(label + ".closed-broker.json", no_active_owners(service, broker))
    window.check()
    return {"id": job_id, "label": label, "job_digest": review.job_digest(job),
            "original": identity(raw), "retained": retained,
            "expected_remote_operations": preview["calls"],
            "exact_http_bodies": preview["calls"] * 4, "explicit_stop": stop_after_first}


def reading_copies(service, jobs, inventory, window):
    _, _, _, _, review, canonical, ResourceBroker = api()
    result = []
    for row in jobs:
        window.check()
        before, before_raw = saved_job(service, row["id"])
        ledger = service.gateway.ledger.report(row["id"])
        draft = service.review_draft(row["id"], expected_job_sha256=row["job_digest"],
                                     cancelled=window.check)
        window.check()
        after, after_raw = saved_job(service, row["id"])
        require(before_raw == after_raw and canonical(before) == canonical(after)
                and service.gateway.ledger.report(row["id"]) == ledger,
                "Opening a reading copy changed the saved job or ledger.")
        require(draft.job_id == row["id"] and draft.job_sha256 == row["job_digest"]
                and draft.source_sha256 == before["source_sha256"]
                and draft.semantic_approval is False and draft.quotation_authority is False,
                "A reading copy changed its job binding or claimed semantic authority.")
        value = asdict(draft)
        inventory.json(row["label"] + ".reading-copy.json", value)
        inventory.add(row["label"] + ".source.txt", before["source_text"].encode("utf-8"))
        machine = "".join(item["text"] for item in before["receipts"])
        require(sha256(machine.encode("utf-8")).hexdigest() == draft.machine_sha256,
                "The reading-copy machine text differs from the exact original receipts.")
        inventory.add(row["label"] + ".machine.txt", machine.encode("utf-8"))
        result.append({"job_id": row["id"], "job_sha256": draft.job_sha256,
            "source_sha256": draft.source_sha256, "machine_sha256": draft.machine_sha256,
            "semantic_approval": False, "quotation_authority": False})
    inventory.json("review.closed-broker.json",
                   no_active_owners(service, ResourceBroker.for_app(service.root)))
    window.check()
    return result


def write_new(path, raw):
    """Private original retention; binary spools never enter TextInventory."""
    path = Path(path)
    plain(path.parent, directory=True)
    first, stream = None, None
    try:
        stream = path.open("xb")
        require(stream.write(raw) == len(raw), "The complete private receipt write was short.")
        stream.flush()
        os.fsync(stream.fileno())
    except BaseException as error:
        first = error
    finally:
        if stream is not None:
            try:
                stream.close()
            except BaseException as error:
                first = keep(first, error, "Private receipt writer close")
    if first is not None:
        raise first.with_traceback(first.__traceback__)
    require(read_original(path, len(raw)) == raw, "The original private receipt changed after publication.")


class OwnedCommands:
    """One reviewed product family owner for all fixed carrier/worker children.

    Native pipes are regular task-owned files, never echoed into the job log.
    Output caps and the original absolute total deadline include actual exit,
    positive whole-family settlement, stream retention and final closure.
    """
    STREAM_BYTES = 8 * 1024**2

    def __init__(self, directory, capture, window, limits, *, clock=monotonic_ns):
        self.directory = Path(directory)
        self.directory.mkdir()
        info = plain(self.directory, directory=True)
        self.directory_identity = (info.st_dev, info.st_ino)
        require(type(limits) is dict and 0 < len(limits) <= 16
                and all(type(name) is str and re.fullmatch(r"[a-z][a-z0-9-]{0,63}", name)
                    and type(seconds) is int and 0 < seconds <= TOTAL_SECONDS
                    for name, seconds in limits.items()),
                "Require the exact finite carrier/worker command inventory.")
        self.limits = dict(limits)
        self.capture, self.window, self.clock = capture, window, clock
        self.records = {}

    def check_directory(self):
        info = plain(self.directory, directory=True)
        require((info.st_dev, info.st_ino) == self.directory_identity,
                "The owned command evidence directory changed.")

    def _retained_stream(self, stream, path):
        stream.flush()
        os.fsync(stream.fileno())
        info = os.fstat(stream.fileno())
        require(stat.S_ISREG(info.st_mode) and info.st_size <= self.STREAM_BYTES,
                "The complete actual command stream exceeds its unchanged cap.")
        stream.seek(0)
        raw = stream.read(self.STREAM_BYTES + 1)
        require(len(raw) == info.st_size, "The actual held command stream changed during retention.")
        current = plain(path)
        require((info.st_dev, info.st_ino, info.st_size) == (current.st_dev, current.st_ino, current.st_size),
                "The owned command stream path was replaced.")
        return {"path": str(path), "bytes": len(raw), "sha256": sha256(raw).hexdigest(),
                "git_blob": identity(raw)["git_blob"], "complete": True,
                "file_identity": [info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns]}

    def __call__(self, label, command, *, cwd, environment, timeout):
        require(label in self.limits and label not in self.records
                and type(timeout) is int and timeout == self.limits[label],
                "Only one exact call of each fixed admitted command is allowed.")
        require(type(command) is list and 1 <= len(command) <= 64
                and all(type(value) is str and value and "\0" not in value
                    and len(value) <= 32768 for value in command)
                and Path(command[0]).is_absolute(),
                "Use one finite explicit argument vector with an absolute executable.")
        plain(Path(command[0]))
        cwd = Path(cwd)
        plain(cwd, directory=True)
        require(type(environment) is dict and all(type(key) is str and type(value) is str
                and key and "=" not in key and "\0" not in key + value
                for key, value in environment.items())
                and not any(key.upper() == "PYTHONEXECUTABLE" for key in environment),
                "The command environment contains an ambiguous Python entry or invalid value.")
        self.window.check()
        self.check_directory()
        start = self.clock()
        end = min(self.window.deadline_ns, start + timeout * 10**9)
        require(self.window.start_ns <= start < end, "No original command time remains.")
        request = {"schema": "carr-hymt3-owned-command-request/1", "label": label,
            "command": command, "cwd": str(cwd), "timeout_seconds": timeout,
            "start_ns": start, "deadline_ns": end,
            "overall_start_ns": self.window.start_ns, "overall_deadline_ns": self.window.deadline_ns,
            "environment_keys": sorted(environment),
            "environment_sha256": sha256(packed(environment, 512 * 1024)).hexdigest(),
            "python_handoff": {key: value for key, value in environment.items()
                               if key.upper() in ("__PYVENV_LAUNCHER__", "PROCESS_SOURCE_PYTHON")}}
        request_raw = packed(request, 512 * 1024)
        request_path = self.directory / (label + ".request.json")
        write_new(request_path, request_raw)
        record = {"schema": "carr-hymt3-owned-command/1", "label": label,
            "request": identity(request_raw), "command": command, "cwd": str(cwd),
            "started_ns": start, "deadline_ns": end, "created_ns": None,
            "owned_pid": None, "returncode": None, "exit_observed_ns": None,
            "owned_family_settled": False, "family_settled_ns": None,
            "stdout": None, "stderr": None, "before_receipt_ns": None,
            "completed_ns": None, "receipt": None,
            "status": "FAIL", "error": None, "secondary_notes": []}
        self.records[label] = record
        first, process = None, None
        streams = {}

        def check():
            self.window.check()
            now = self.clock()
            require(start <= now, "The command clock domain changed.")
            if now >= end:
                raise TimeoutError("The exact owned command exceeded its original deadline.")
            return now

        def observe(code):
            nonlocal first
            require(type(code) is int, "The exact owned process exit is incomplete.")
            record["returncode"] = code
            if code != 0:
                first = keep(first, RuntimeError("The exact owned command exited " + str(code) + "."),
                             "Observed command exit")
            record["exit_observed_ns"] = self.clock()

        try:
            for kind in ("stdout", "stderr"):
                path = self.directory / (label + "." + kind + ".bin")
                streams[kind] = (path, path.open("x+b"))
            check()
            process = self.capture.start_owned_process(command, cwd=cwd, env=environment,
                stdout=streams["stdout"][1], stderr=streams["stderr"][1])
            record["owned_pid"], record["created_ns"] = process.pid, self.clock()
            require(type(process.pid) is int and process.pid > 0, "The created command has no exact owned PID.")
            while record["returncode"] is None:
                code = process.poll()
                if code is not None:
                    observe(code)  # prior to any later clock, spool or settlement error
                    break
                check()
                for path, stream in streams.values():
                    require(os.fstat(stream.fileno()).st_size <= self.STREAM_BYTES,
                            "An actual command stream exceeded its finite allowance.")
                try:
                    code = process.wait(timeout=.02)
                except subprocess.TimeoutExpired:
                    continue
                observe(code)  # a completed wait is an actual exit observation too
        except BaseException as error:
            first = keep(first, error, "Owned command body")
        finally:
            if process is not None:
                # A product pending-owner thread can be interrupted before its
                # synchronous wait starts. Keep this exact process, spools and
                # every outer source holder here until actual quiescence.
                while True:
                    try:
                        require(self.capture.stop_owned_process(process) is True
                                and getattr(process, "_carr_family_quiescent", False) is True,
                                "The exact command family has no positive settlement.")
                    except BaseException as error:
                        first = keep(first, error, "Exact command family settlement")
                    if getattr(process, "_carr_family_quiescent", False) is True:
                        # A delayed interrupt after the product's positive
                        # close remains an error; do not launch another retry.
                        record["owned_family_settled"] = True
                        try:
                            record["family_settled_ns"] = self.clock()
                        except BaseException as error:
                            first = keep(first, error, "Actual family settlement clock")
                        break
                    try:
                        # Cleanup waiting creates no new execution/acceptance
                        # allowance. The unchanged final clock still refuses
                        # any completion after the original command deadline.
                        threading.Event().wait(.25)
                    except BaseException as error:
                        first = keep(first, error, "Retained exact family wait")
            # Retain even a timed-out/failed command's complete originals. A
            # pending family never grants permission to close live output owners.
            if record["owned_family_settled"] or process is None:
                for kind, (path, stream) in streams.items():
                    try:
                        record[kind] = self._retained_stream(stream, path)
                    except BaseException as error:
                        first = keep(first, error, "Actual command stream retention")
                    try:
                        stream.close()
                    except BaseException as error:
                        first = keep(first, error, "Actual command stream close")
            else:
                # The product owner normally keeps its pending owner alive and
                # does not return here. Retain references if it cannot confirm.
                record["_retained_owner"] = (process, streams)
        try:
            require(read_original(request_path, 512 * 1024) == request_raw,
                    "The actual command request changed before final admission.")
            self.check_directory()
            completed = check()
            record["before_receipt_ns"] = completed
            require(record["returncode"] == 0 and record["owned_family_settled"] is True
                    and record["stdout"] is not None and record["stderr"] is not None,
                    "The exact command lacks a zero exit, complete streams or settled family.")
            require(start <= record["created_ns"] <= record["exit_observed_ns"]
                    <= record["family_settled_ns"] <= completed < end,
                    "The complete owned command timeline contradicts its original deadline.")
        except BaseException as error:
            first = keep(first, error, "Final exact command admission")
        record["status"] = "PROCESS_SETTLED_PENDING_RECEIPT_RETENTION" if first is None else "FAIL"
        record["error"] = None if first is None else type(first).__name__ + ": " + str(first)
        record["secondary_notes"] = list(getattr(first, "__notes__", ())) if first is not None else []
        retained_owner = record.pop("_retained_owner", None)
        if retained_owner is not None:
            # Never serialize a process or replace missing settlement by a hash.
            self._pending_owner = retained_owner
        try:
            receipt_path = self.directory / (label + ".owner.json")
            receipt_raw = packed(record, 2 * 1024**2)
            write_new(receipt_path, receipt_raw)
            record["receipt"] = {"path": str(receipt_path), **identity(receipt_raw)}
            # This is the first success admission after the complete immutable
            # receipt write, flush, close and actual readback. The on-disk
            # process receipt deliberately never claims this later observation.
            completed = check()
            require(record["before_receipt_ns"] is not None
                    and record["before_receipt_ns"] <= completed < end,
                    "The owned receipt finished outside its original command window.")
            record["completed_ns"] = completed
        except BaseException as error:
            first = keep(first, error, "Owned command receipt retention")
        record["status"] = "PASS" if first is None else "FAIL"
        record["error"] = None if first is None else type(first).__name__ + ": " + str(first)
        record["secondary_notes"] = list(getattr(first, "__notes__", ())) if first is not None else []
        if first is not None:
            first._owned_command_record = record
            raise first.with_traceback(first.__traceback__)
        return record


CARRIER_BLOB = "9bcb37eb2710437f35669b32ef70f8007c4d0458"
PHYSICAL_BLOB = "8c6d97b1e9e38ce445226f92607a2146c4d05c9a"
CARRIER_NAME = "prepare_hymt3_integration_carrier.py"
INPUT_NAME = "hymt3_integration_carrier_inputs.json"
WORKER_SCHEMA = "carr-hymt3-installed-worker-request/1"
WORKER_READY = "INSTALLED_ORACLES_COMPLETE_PENDING_PARENT_ADMISSION"


def clock_domain():
    value = get_clock_info("monotonic")
    require(value.monotonic is True and value.adjustable is False
            and value.resolution > 0, "The actual monotonic clock is not suitable.")
    return {"implementation": value.implementation, "monotonic": value.monotonic,
            "adjustable": value.adjustable, "resolution": value.resolution,
            "units": "nanoseconds", "api": "time.monotonic_ns"}


@contextmanager
def pinned_module(path, expected):
    """Load one exact task helper without borrowing or removing another owner."""
    path = Path(path)
    raw = read_original(path, 512 * 1024)
    require(identity(raw)["git_blob"] == expected, "The exact task helper changed.")
    name = "_hymt3_integration_" + uuid4().hex
    require(name not in sys.modules, "The selected helper module name is already owned.")
    module = types.ModuleType(name)
    module.__file__, module.__package__ = str(path), ""
    first = None
    sys.modules[name] = module
    try:
        exec(compile(raw, str(path), "exec"), module.__dict__)
        yield module
    except BaseException as error:
        first = error
    finally:
        try:
            require(read_original(path, 512 * 1024) == raw, "The retained task helper changed.")
        except BaseException as error:
            first = keep(first, error, "Task helper final original")
        try:
            require(sys.modules.get(name) is module, "The owned task helper registration changed.")
            del sys.modules[name]
        except BaseException as error:
            first = keep(first, error, "Task helper registration close")
    if first is not None:
        raise first.with_traceback(first.__traceback__)


def hash_held(stream, row, check):
    """Re-admit exact held bytes without publishing code or executable bodies."""
    check()
    info = os.fstat(stream.fileno())
    require(stat.S_ISREG(info.st_mode) and info.st_size == row["bytes"],
            "A retained installed input changed its exact size.")
    stream.seek(0)
    digest = sha256()
    git = sha1(b"blob " + str(row["bytes"]).encode("ascii") + b"\0")
    remaining = row["bytes"]
    while remaining:
        check()
        block = stream.read(min(65536, remaining))
        require(type(block) is bytes and 0 < len(block) <= remaining,
                "A held installed input ended before its original size.")
        digest.update(block)
        git.update(block)
        remaining -= len(block)
    require(stream.read(1) == b"", "A held installed input grew beyond its original size.")
    check()
    require(digest.hexdigest() == row["sha256"]
            and ("git_blob" not in row or git.hexdigest() == row["git_blob"]),
            "The held installed input differs from its admitted source bytes.")
    stream.seek(0)


@contextmanager
def held_inputs(rows, reader, check):
    """Keep every admitted descriptor until the real owned work has settled."""
    require(type(rows) is list and 0 < len(rows) <= 600
            and len({row["path"] for row in rows}) == len(rows),
            "The installed held-input inventory is incomplete or duplicated.")
    held, first = [], None
    try:
        for row in rows:
            check()
            path = Path(row["path"])
            before = plain(path)
            require(type(row["bytes"]) is int and 0 <= row["bytes"] <= 16 * 1024**2
                    and before.st_size == row["bytes"]
                    and re.fullmatch("[0-9a-f]{64}", row["sha256"]),
                    "A fixed installed input exceeds its exact admitted shape.")
            scope = reader(path)
            stream = scope.__enter__()
            held.append((scope, stream, row))
            hash_held(stream, row, check)
        yield {"files": len(held), "bytes": sum(row["bytes"] for row in rows),
               "lifetime": "THROUGH_POSITIVE_RUNTIME_FAMILY_SETTLEMENT"}
    except BaseException as error:
        first = error
    finally:
        for scope, stream, row in held:
            try:
                hash_held(stream, row, check)
            except BaseException as error:
                first = keep(first, error, "Final installed input hash")
        for scope, stream, row in reversed(held):
            try:
                scope.__exit__(None, None, None)
            except BaseException as error:
                first = keep(first, error, "Installed input reader close")
        try:
            check()
        except BaseException as error:
            first = keep(first, error, "Final installed input deadline")
    if first is not None:
        raise first.with_traceback(first.__traceback__)


def installed_rows(program, authority):
    package = program / ".venv/Lib/site-packages"
    rows = [dict(path=str(package / row["installed_relative"]),
                 bytes=row["bytes"], sha256=row["sha256"], git_blob=row["git_blob"])
            for row in authority["payloads"]]
    for name in ("logical_python", "physical_python"):
        row = authority["interpreters"][name]
        rows.append(dict(path=authority[name], bytes=row["bytes"], sha256=row["sha256"]))
    rows.append(dict(path=str(program / ".venv/pyvenv.cfg"), **authority["configuration"]))
    rows.append(dict(path=str(program / ".venv/.installation-complete"),
                     bytes=0, sha256=sha256(b"").hexdigest()))
    rows.extend(dict(path=str(program / name), **row)
                for name, row in authority["sealed_text"].items())
    require(len(rows) == 597, "The exact589 payload and eight installed witnesses changed.")
    return rows


def origin_catalog(rows):
    files = {row["path"]: row for row in rows if row["required_runtime"]}
    declared = {row["installed_relative"] for row in rows if row["required_runtime"]}
    namespaces = {}
    for row in files.values():
        parts = PurePosixPath(row["installed_relative"]).parts
        require(parts[0] in ("carr_library", "bootstrap") and parts[-1].endswith(".py"),
                "The product module catalog contains a foreign Python namespace.")
        for count in range(1, len(parts)):
            name = ".".join(parts[:count])
            initializer = "/".join((*parts[:count], "__init__.py"))
            if initializer not in declared:
                directory = str(Path(row["path"]).parents[len(parts) - count - 1])
                require(name not in namespaces or namespaces[name] == directory,
                        "The actual source catalog has conflicting namespace directories.")
                namespaces[name] = directory
    return files, namespaces


def require_origin_rows(observed, files, namespaces):
    names = []
    for row in observed:
        require(type(row) is dict and type(row.get("module")) is str,
                "An actual product origin row is incomplete.")
        names.append(row["module"])
        if row.get("kind") == "FILE":
            require(set(row) == {"kind", "module", "path", "bytes", "sha256", "git_blob"}
                    and row["path"] in files
                    and all(row[key] == files[row["path"]][key] for key in ("bytes", "sha256", "git_blob")),
                    "A loaded file module is outside the complete exact source catalog.")
        else:
            require(row.get("kind") == "NAMESPACE"
                    and set(row) == {"kind", "module", "path", "directory_identity", "search_locations"}
                    and namespaces.get(row["module"]) == row["path"]
                    and row["search_locations"] == [row["path"]]
                    and not os.path.lexists(Path(row["path"]) / "__init__.py"),
                    "A loaded namespace is outside its sole catalog-derived directory.")
            current = plain(Path(row["path"]), directory=True)
            require(row["directory_identity"] == [current.st_dev, current.st_ino],
                    "A catalog-derived namespace directory was replaced.")
    require(names == sorted(set(names)) and observed,
            "The actual product-origin inventory is empty, duplicated or unordered.")


def collect_product_origins(rows):
    files, namespaces = origin_catalog(rows)
    result = []
    for name, module in sorted(tuple(sys.modules.items())):
        if name in ("carr_library", "bootstrap") or name.startswith(("carr_library.", "bootstrap.")):
            path = getattr(module, "__file__", None)
            if path is None:
                spec = getattr(module, "__spec__", None)
                require(name in namespaces and spec is not None and spec.name == name
                        and spec.origin is None and module.__package__ == name
                        and type(spec.loader) is importlib.machinery.NamespaceLoader
                        and getattr(module, "__loader__", None) is spec.loader,
                        "A missing file origin is not a real catalog-derived namespace.")
                selected = namespaces[name]
                require(list(getattr(module, "__path__", ())) == [selected]
                        and list(spec.submodule_search_locations or ()) == [selected],
                        "A loaded namespace acquired a foreign or additional search location.")
                info = plain(Path(selected), directory=True)
                result.append(dict(kind="NAMESPACE", module=name, path=selected,
                    directory_identity=[info.st_dev, info.st_ino], search_locations=[selected]))
            else:
                require(type(path) is str and str(Path(path).absolute()) in files,
                        "A loaded product module is outside the actual source catalog.")
                selected = str(Path(path).absolute())
                row = files[selected]
                raw = read_original(Path(selected), row["bytes"])
                require(identity(raw) == {key: row[key] for key in ("bytes", "sha256", "git_blob")},
                        "A loaded product module changed its exact source bytes.")
                result.append(dict(kind="FILE", module=name, path=selected, **identity(raw)))
    require_origin_rows(result, files, namespaces)
    return result


def imported_product_origins(program, authority):
    package = program / ".venv/Lib/site-packages"
    rows = [dict(row, path=str(package / row["installed_relative"])) for row in authority["payloads"]]
    return collect_product_origins(rows)


def request_file(path):
    raw = read_original(path, MAX_JSON_BYTES)
    value = decode(raw)
    require(type(value) is dict and set(value) == {
                "schema", "scope", "product_commit", "product_tree", "source_tree",
                "control_files", "program", "work", "library", "model", "evidence",
                "authority", "window", "clock"}
            and value["schema"] == WORKER_SCHEMA and value["scope"] == SCOPE
            and value["product_commit"] == PRODUCT_COMMIT
            and value["product_tree"] == PRODUCT_TREE and value["source_tree"] == SOURCE_TREE
            and value["clock"] == clock_domain(),
            "The actual installed request or shared monotonic domain changed.")
    bounds = value["window"]
    require(type(bounds) is dict and set(bounds) == {"start_ns", "deadline_ns"}
            and bounds["deadline_ns"] - bounds["start_ns"] == TOTAL_SECONDS * 10**9,
            "The worker did not inherit the one complete original total window.")
    window = Window(bounds["start_ns"], bounds["deadline_ns"])
    controls = value["control_files"]
    require(type(controls) is dict and set(controls) == {
                "qualifier", "carrier", "inputs", "physical_donor", "source_admission"},
            "The fixed task-helper and source-proof inventory changed.")
    parent = Path(__file__).resolve(strict=True).parent
    require(controls["qualifier"]["path"] == str(Path(__file__).resolve(strict=True))
            and controls["carrier"]["path"] == str(parent / CARRIER_NAME)
            and controls["inputs"]["path"] == str(parent / INPUT_NAME)
            and Path(controls["physical_donor"]["path"]).name == "qualify_owned_vbcable_cleanup.py",
            "The worker selected a different control source location.")
    for name, row in controls.items():
        require(type(row) is dict and set(row) == {"path", "bytes", "sha256", "git_blob"},
                "A fixed control-file identity has extra or missing fields.")
        original = read_original(Path(row["path"]), MAX_JSON_BYTES)
        require(identity(original) == {key: row[key] for key in ("bytes", "sha256", "git_blob")},
                "A fixed task input changed before worker admission.")
    require(controls["carrier"]["git_blob"] == CARRIER_BLOB
            and controls["physical_donor"]["git_blob"] == PHYSICAL_BLOB,
            "A worker helper differs from its reviewed immutable implementation.")
    work, program = Path(value["work"]), Path(value["program"])
    plain(work, directory=True)
    plain(program, directory=True)
    require(program == work / "program"
            and Path(value["library"]) == work / "hy3-library"
            and Path(value["model"]) == work / "hy3-model"
            and not Path(value["library"]).exists() and not Path(value["library"]).is_symlink()
            and not Path(value["model"]).exists() and not Path(value["model"]).is_symlink(),
            "Only this fresh carrier's new library and model locations are permitted.")
    evidence = Path(value["evidence"])
    plain(evidence, directory=True)
    require(not evidence.is_relative_to(work) and not work.is_relative_to(evidence),
            "Public text and ephemeral binary ownership must remain separate.")
    window.check()
    return value, raw, window


def worker_claim(request, raw, window):
    return dict(schema="carr-hymt3-installed-worker-claim/1", status="CREATED_NOT_ADMITTED",
        pid=os.getpid(), request=identity(raw), scope=SCOPE,
        product_commit=PRODUCT_COMMIT, product_tree=PRODUCT_TREE,
        window=request["window"], clock=request["clock"], observed_ns=window.clock(),
        executable=sys.executable, base_executable=sys._base_executable,
        prefix=sys.prefix, native_model_calls_started=False)


def run_installed_jobs(library, model_path, inventory, window, owned):
    """Only the real installed entry invokes this with the default product APIs."""
    from carr_library.assistant import translation_hymt3_setup as setup
    from carr_library.runtime_settings import EngineProfileStore
    from carr_library.providers import ProviderGateway, DirectTransport
    from carr_library.operations.models import ResourceUnavailable
    service_api, hy, _, _, _, canonical, ResourceBroker = api()
    library.mkdir()
    plain(library, directory=True)
    broker = ResourceBroker.for_app(library)
    default = broker.limits
    require(default.memory_bytes == 4 * 1024**3,
            "The fresh library no longer has its original explicit4GiB default.")
    inventory.json("resources.default.json", broker.snapshot(cancelled=window.check))
    # The actual installed setup guard refuses before model I/O; no injected
    # policy or installed-origin substitute is used for this observation.
    refusal = None
    try:
        setup.prepare(model_path, library_root=library, name="Synthetic Hy3 integration",
            accept_licenses=True, cancelled=window.check, progress=lambda *args: window.check())
    except ResourceUnavailable as error:
        refusal = error
    require(refusal is not None and not model_path.exists()
            and EngineProfileStore(library).snapshot().profiles == ()
            and not (library / "api-connections.json").exists()
            and broker.snapshot(cancelled=window.check)["leases"] == [],
            "The actual default policy did not refuse before model acquisition or registration.")
    inventory.json("resources.default-refusal.json", dict(
        status="ACTUAL_INSTALLED_PRE_DOWNLOAD_REFUSAL", error_type=type(refusal).__name__,
        error=str(refusal), actual_policy=default.to_dict(),
        target_present=False, registered_profiles=0, active_leases=0))
    selected = replace(default, cpu_slots=2, memory_bytes=9 * 1024**3)
    broker.configure(selected)
    window.check()
    require(broker.limits == selected, "The explicit actual saved two-CPU9GiB policy did not read back.")
    inventory.json("resources.configured.json", broker.snapshot(cancelled=window.check))
    prepared = setup.prepare(model_path, library_root=library, name="Synthetic Hy3 integration",
        accept_licenses=True, cancelled=window.check, progress=lambda *args: window.check())
    window.check()
    require(type(prepared) is dict
            and prepared["runtime_profile_id"] == prepared["provider_profile_id"]
            and re.fullmatch("[0-9a-f]{32}", prepared["runtime_profile_id"])
            and prepared["quality"] == "MACHINE_DRAFT_REQUIRES_REVIEW"
            and Path(prepared["manifest_path"]) == model_path / "runtime.json",
            "The actual setup did not return one complete paired fresh registration.")
    inventory.json("setup.prepared.json", prepared)
    inventory.original("setup.runtime-manifest.json", model_path / "runtime.json", 128 * 1024)
    engines = EngineProfileStore(library)
    before_profile = engines.snapshot()
    require(len(before_profile.profiles) == 1
            and before_profile.profile(prepared["runtime_profile_id"]).enabled is True,
            "The new owned runtime profile is missing or not the sole enabled registration.")
    inventory.original("profiles.enabled.json", engines.path, 512 * 1024)
    inventory.original("profiles.connections.json", library / "api-connections.json", 512 * 1024)
    service = service_api.TranslationService(library)
    owned["service"] = service
    require(type(service.gateway) is ProviderGateway
            and type(service.gateway.transport) is DirectTransport,
            "Use the actual default product gateway and two-wire transport.")
    profiles = service.available_profiles()
    require(len(profiles) == 1 and profiles[0].id == prepared["provider_profile_id"]
            and profiles[0].provider == hy.PROVIDER and profiles[0].local is True,
            "The actual service did not select the newly paired local registration.")
    profile = profiles[0]
    approval = service_api.language_approval(profile)
    languages = service.refresh_languages(profile, approval=approval, cancelled=window.check)
    window.check()
    require(languages == service.languages(profile),
            "The actual local language declaration did not read back from its receipt.")
    inventory.original("languages.original.json", service._languages_path(profile), 512 * 1024)
    inventory.json("languages.ledger.json", service.gateway.ledger.report(approval.job_id))
    inventory.json("setup.closed-broker.json", no_active_owners(service, broker))
    window.begin_inference()
    jobs = [
        run_job(service, profile, ENGLISH, "en", "uk", inventory=inventory, label="en-uk",
                window=window, stop_after_first=True, owned_jobs=owned["jobs"]),
        run_job(service, profile, UKRAINIAN, "uk", "en", inventory=inventory, label="uk-en",
                window=window, stop_after_first=False, owned_jobs=owned["jobs"]),
    ]
    original = before_profile.profile(prepared["runtime_profile_id"])
    require(engines.snapshot() == before_profile, "The fresh-owned runtime registration changed during jobs.")
    engines.set_enabled(original.id, False, cancelled=window.check)
    disabled = engines.snapshot()
    require(len(disabled.profiles) == 1
            and disabled.profile(original.id) == replace(original, enabled=False),
            "The explicit newly owned profile disable did not read back exactly.")
    inventory.original("profiles.disabled.json", engines.path, 512 * 1024)
    inventory.json("profiles.disable-observation.json", dict(
        before=asdict(original), after=asdict(disabled.profile(original.id)),
        current_registry_sha256=disabled.sha256, changed_profiles=1,
        provider_connection_unchanged=service.available_profiles() == profiles))
    require(service.available_profiles() == profiles, "Disabling the runtime changed unrelated connection data.")
    # No profile lookup, re-enable, runtime launch or model access is supplied
    # to the real historical reading-copy operation.
    copies = reading_copies(service, jobs, inventory, window)
    require(engines.snapshot() == disabled and service.available_profiles() == profiles,
            "Opening historical copies altered the disabled profile or connection.")
    inventory.original("profiles.disabled-after.json", engines.path, 512 * 1024)
    inventory.original("profiles.connections-after.json", library / "api-connections.json", 512 * 1024)
    inventory.json("resources.final.json", no_active_owners(service, broker))
    window.check()
    return dict(jobs=jobs, reading_copies=copies, paired_registration=prepared,
        disabled_profile=asdict(disabled.profile(original.id)),
        remote_logical_operations=3, actual_http_requests=6,
        retained_request_response_bodies=12, human_review_required=True,
        semantic_approval=False, quotation_authority=False)


def installed_worker(path):
    request, raw_request, window = request_file(path)
    require(sys.platform == "win32" and sys.version_info[:3] == (3, 11, 18)
            and sys.flags.isolated == 1 and sys.flags.no_user_site == 1
            and sys.flags.utf8_mode == 1 and sys.dont_write_bytecode,
            "Only the actual isolated installed CPython3.11.18 worker may proceed.")
    require(request["clock"]["implementation"] == "GetTickCount64()",
            "The installed worker's actual clock is not the admitted Windows3.11 domain.")
    inventory = TextInventory(Path(request["evidence"]))
    claim = worker_claim(request, raw_request, window)
    inventory.json("worker.claim.json", claim)
    controls, authority = request["control_files"], request["authority"]
    program = Path(request["program"])
    first, result, before, after, held_summary = None, None, None, None, None
    input_readers_closed = application_lease_closed = control_helper_closed = False
    owned = {"service": None, "jobs": []}
    try:
        with pinned_module(Path(controls["carrier"]["path"]), CARRIER_BLOB) as carrier:
            plan = carrier.inputs(Path(controls["inputs"]["path"]))
            admission_raw = read_original(Path(controls["source_admission"]["path"]), MAX_JSON_BYTES)
            carrier.require_source_admission(plan, admission_raw)
            require(authority["source_admission_sha256"] == sha256(admission_raw).hexdigest(),
                    "The installed carrier authority belongs to another source proof.")
            before = carrier.installed_identity(program, authority, Path(controls["physical_donor"]["path"]))
            window.check()  # includes the scoped physical helper's final close
            require(before["pid"] == claim["pid"] == os.getpid(),
                    "The executing installed worker changed its actual direct PID.")
            inventory.json("installed.before.json", before)
            from carr_library.audio.jobs import verified_reader
            from carr_library.installation_lease import application_lease
            held_rows = installed_rows(program, authority)
            held_rows.extend(dict(path=row["path"], **{key: row[key] for key in ("bytes", "sha256", "git_blob")})
                             for row in controls.values())
            # This is the unchanged real application lease; portable mode does
            # not claim the managed App maintenance lock.
            with preserving(application_lease(prefix=program / ".venv"), window.check):
                with held_inputs(held_rows, verified_reader, window.check) as held_summary:
                    origins_before = imported_product_origins(program, authority)
                    inventory.json("modules.before.json", origins_before)
                    try:
                        result = run_installed_jobs(Path(request["library"]), Path(request["model"]),
                                                    inventory, window, owned)
                    except BaseException as error:
                        primary = error
                        try:
                            retain_failed_jobs(owned, inventory)
                        except BaseException as later:
                            primary = keep(primary, later, "Failed synthetic job original retention")
                        raise primary.with_traceback(primary.__traceback__)
                    after = carrier.installed_identity(program, authority,
                                                        Path(controls["physical_donor"]["path"]))
                    window.check()
                    require(after == before, "The complete actual installed identity changed during model work.")
                    origins_after = imported_product_origins(program, authority)
                    old = {row["module"]: row for row in origins_before}
                    current = {row["module"]: row for row in origins_after}
                    require(all(current.get(name) == row for name, row in old.items()),
                            "An imported installed module changed during the owned operation.")
                    inventory.json("modules.after.json", origins_after)
                    inventory.json("installed.after.json", after)
                input_readers_closed = True
            application_lease_closed = True
            window.check()
        control_helper_closed = True
        window.check()  # carrier helper final original and namespace close
    except BaseException as error:
        first = error
    result_record = dict(schema="carr-hymt3-installed-worker-result/1",
        status=WORKER_READY if first is None else "FAIL", scope=SCOPE,
        product_commit=PRODUCT_COMMIT, product_tree=PRODUCT_TREE, source_tree=SOURCE_TREE,
        pid=os.getpid(), request=identity(raw_request), claim=identity(packed(claim)),
        clock=request["clock"], window=request["window"], result=result,
        held_inputs=held_summary, input_readers_closed=input_readers_closed,
        application_lease_closed=application_lease_closed, control_helper_closed=control_helper_closed,
        actual_installed_before=before is not None, actual_installed_after=after is not None,
        managed_installation_acceptance="NOT_RUN", private_full57_acceptance="NOT_RUN",
        semantic_approval=False, quotation_authority=False,
        error=None if first is None else dict(type=type(first).__name__, message=str(first),
                                              notes=list(getattr(first, "__notes__", ()))))
    try:
        result_record["completed_observation"] = window.receipt()
    except BaseException as error:
        first = keep(first, error, "Installed worker final total and inference window")
    if first is not None:
        result_record["status"] = "FAIL"
        result_record["error"] = dict(type=type(first).__name__, message=str(first),
                                     notes=list(getattr(first, "__notes__", ())))
    try:
        inventory.json("worker.result.json", result_record)
        selected = inventory.verify()
        inventory.json("worker.inventory.json", dict(schema="carr-hymt3-worker-text-inventory/1",
            status="ORIGINALS_RETAINED", originals=selected, worker_status=result_record["status"]))
        inventory.verify()
        window.check()
    except BaseException as error:
        first = keep(first, error, "Installed worker final text retention")
    if first is not None:
        result_record["status"] = "FAIL"
        result_record["error"] = dict(type=type(first).__name__, message=str(first),
                                     notes=list(getattr(first, "__notes__", ())))
        first._installed_worker_result = result_record
        raise first.with_traceback(first.__traceback__)
    return result_record


@contextmanager
def preserving(scope, check):
    value, entered, first = None, False, None
    try:
        value = scope.__enter__()
        entered = True
        yield value
    except BaseException as error:
        first = error
    finally:
        if entered:
            try:
                scope.__exit__(None, None, None)
            except BaseException as error:
                first = keep(first, error, "Owned scope close")
        try:
            check()
        except BaseException as error:
            first = keep(first, error, "Owned scope final deadline")
    if first is not None:
        raise first.with_traceback(first.__traceback__)


def worker_originals():
    """Finite literal output inventory; no filesystem-generated selection."""
    rows = {name: MAX_JSON_BYTES for name in (
        "worker.claim.json", "installed.before.json", "installed.after.json",
        "modules.before.json", "modules.after.json", "resources.default.json",
        "resources.default-refusal.json", "resources.configured.json",
        "setup.prepared.json", "setup.runtime-manifest.json", "profiles.enabled.json",
        "profiles.connections.json", "languages.original.json", "languages.ledger.json",
        "setup.closed-broker.json", "profiles.disabled.json", "profiles.disable-observation.json",
        "profiles.disabled-after.json", "profiles.connections-after.json",
        "resources.final.json", "review.closed-broker.json", "worker.result.json",
        "worker.inventory.json")}
    rows["setup.runtime-manifest.json"] = 128 * 1024
    for name in ("profiles.enabled.json", "profiles.connections.json", "profiles.disabled.json",
                 "profiles.disabled-after.json", "profiles.connections-after.json", "languages.original.json"):
        rows[name] = 512 * 1024
    for label in ("en-uk", "uk-en"):
        for suffix in ("preview.json", "ledger.json", "closed-broker.json", "reading-copy.json"):
            rows[label + "." + suffix] = MAX_JSON_BYTES
        rows[label + ".submitted.json"] = MAX_JOB_BYTES
        rows[label + ".source.txt"] = MAX_JSON_BYTES
        rows[label + ".machine.txt"] = MAX_JSON_BYTES
    for suffix in ("stop.json", "paused-broker.json", "first-receipt-before.json", "first-receipt-after.json"):
        rows["en-uk." + suffix] = MAX_JSON_BYTES
    for label, attempts, chunks in (
            ("en-uk-paused", (0,), (0,)),
            ("en-uk-complete", (0, 1), (0, 3)),
            ("uk-en-complete", (0,), (0,))):
        rows[label + ".job.json"] = MAX_JOB_BYTES
        for index in attempts:
            prefix = label + "/runtime-" + str(index)
            for kind in ("stdout", "stderr"):
                rows[prefix + "." + kind + ".log"] = MAX_LOG_BYTES
                rows[prefix + ".before-" + kind + ".log"] = MAX_LOG_BYTES
            for kind in ("health", "models"):
                rows[prefix + "." + kind + ".json"] = 128 * 1024
        for index in chunks:
            for kind in RAW_FIELDS:
                rows[label + "/chunk-" + str(index) + "." + kind + ".json"] = (
                    512 * 1024 if kind.endswith("_request") else 1024 * 1024)
    return rows


def owned_stream_original(record, kind):
    row = record[kind]
    require(type(row) is dict and row["complete"] is True,
            "A complete actual owned stream is required.")
    raw = read_original(Path(row["path"]), OwnedCommands.STREAM_BYTES)
    require(identity(raw) == {key: row[key] for key in ("bytes", "sha256", "git_blob")},
            "The positively closed command stream changed.")
    return raw



def require_direct_claim(claim, request, raw_request, owner, runtime):
    """Exact direct-PID/request clause; never grants installed-origin authority."""
    require(claim["schema"] == "carr-hymt3-installed-worker-claim/1"
            and claim["status"] == "CREATED_NOT_ADMITTED"
            and claim["scope"] == SCOPE and claim["product_commit"] == PRODUCT_COMMIT
            and claim["product_tree"] == PRODUCT_TREE and type(claim["observed_ns"]) is int
            and type(claim["pid"]) is int and claim["pid"] == owner["owned_pid"]
            and claim["native_model_calls_started"] is False
            and claim["request"] == identity(raw_request)
            and claim["window"] == request["window"] and claim["clock"] == request["clock"]
            and all(claim[name] == runtime[name] for name in ("executable", "base_executable", "prefix"))
            and owner["started_ns"] <= claim["observed_ns"] <= owner["exit_observed_ns"],
            "The original installed claim differs from the strictly created process or request.")

def verify_worker(request, raw_request, owner, root, window):
    """Re-admit actual installed originals after the one direct owner settles."""
    require(owner["status"] == "PASS" and type(owner["returncode"]) is int
            and owner["returncode"] == 0 and owner["owned_family_settled"] is True
            and type(owner["owned_pid"]) is int and owner["owned_pid"] > 0
            and owner["completed_ns"] < window.deadline_ns,
            "The actual installed child has not positively completed in the original window.")
    limits = worker_originals()
    raw = {}
    for name, maximum in limits.items():
        window.check()
        raw[name] = text_original(read_original(root / name, maximum),
            json_value=name.endswith(".json"), maximum=maximum)
    actual = set()
    for directory, directories, files in os.walk(root, followlinks=False):
        window.check()
        plain(Path(directory), directory=True)
        require(len(directories) <= len(limits) and len(files) <= len(limits),
                "The worker evidence directory expanded beyond its finite inventory.")
        for name in directories:
            plain(Path(directory) / name, directory=True)
        for name in files:
            plain(Path(directory) / name)
            actual.add((Path(directory) / name).relative_to(root).as_posix())
            require(len(actual) <= len(limits), "The worker evidence inventory expanded.")
    require(actual == set(limits), "The actual worker omitted or added an evidence original.")
    claim, result = decode(raw["worker.claim.json"]), decode(raw["worker.result.json"])
    require_direct_claim(claim, request, raw_request, owner, dict(
        executable=request["authority"]["logical_python"],
        base_executable=request["authority"]["physical_python"],
        prefix=str(Path(request["program"]) / ".venv")))
    require(result["schema"] == "carr-hymt3-installed-worker-result/1"
            and result["status"] == WORKER_READY and result["error"] is None
            and result["scope"] == SCOPE and result["product_commit"] == PRODUCT_COMMIT
            and result["product_tree"] == PRODUCT_TREE and result["source_tree"] == SOURCE_TREE
            and type(result["pid"]) is int and result["pid"] == owner["owned_pid"]
            and result["request"] == identity(raw_request)
            and result["claim"] == identity(raw["worker.claim.json"])
            and result["clock"] == request["clock"] and result["window"] == request["window"]
            and all(result[name] is True for name in (
                "input_readers_closed", "application_lease_closed", "control_helper_closed",
                "actual_installed_before", "actual_installed_after"))
            and result["held_inputs"]["files"] == 602
            and result["semantic_approval"] is False and result["quotation_authority"] is False,
            "The installed worker result lacks its actual closed inputs, identity or exact direct PID.")
    finished = result["completed_observation"]
    require(finished["start_ns"] == window.start_ns and finished["deadline_ns"] == window.deadline_ns
            and type(finished["inference_started_ns"]) is int
            and type(finished["inference_deadline_ns"]) is int
            and finished["inference_deadline_ns"] == min(window.deadline_ns,
                finished["inference_started_ns"] + INFERENCE_SECONDS * 10**9)
            and claim["observed_ns"] <= finished["inference_started_ns"]
                <= finished["observed_ns"] <= owner["exit_observed_ns"]
            and finished["observed_ns"] < finished["inference_deadline_ns"],
            "The installed job extended or contradicted its inherited total/inference window.")
    before, after = decode(raw["installed.before.json"]), decode(raw["installed.after.json"])
    require(before == after and before["pid"] == owner["owned_pid"]
            and before["product_commit"] == PRODUCT_COMMIT and before["product_tree"] == PRODUCT_TREE
            and before["payload_files"] == 589 and before["runtime_files"] == 498
            and len(before["payloads"]) == 589,
            "The actual installed source/origin identity changed.")
    expected_payload = request["authority"]["payloads"]
    require([{key: row[key] for key in expected_payload[index]}
             for index, row in enumerate(before["payloads"])] == expected_payload,
            "The actual installed payload differs from the sealed589 source authority.")
    catalog, namespaces = origin_catalog([
        dict(row, path=row["installed_path"]) for row in before["payloads"]])
    prior = {}
    for phase in ("before", "after"):
        observed = decode(raw["modules." + phase + ".json"])
        require_origin_rows(observed, catalog, namespaces)
        current = {row["module"]: row for row in observed}
        require(all(current.get(name) == row for name, row in prior.items()),
                "An actual imported product file or namespace changed between observations.")
        prior = current
    _, hy, evidence, state, review, canonical, _ = api()
    decoded_jobs = {}
    for label, expected_text, expected_status, closed in (
            ("en-uk-paused", ENGLISH, "paused", ("STOPPED",)),
            ("en-uk-complete", ENGLISH, "complete", ("STOPPED", "COMPLETE")),
            ("uk-en-complete", UKRAINIAN, "complete", ("COMPLETE",))):
        value = state.validate_translation_job(decode(raw[label + ".job.json"]))
        require(value["source_text"] == expected_text and value["status"] == expected_status
                and value["pending"] is None and value["wire_reserve"] == ""
                and len(value["runtime_attempts"]) == len(closed),
                "An exact paused/completed installed job changed its source or ownership state.")
        parts, mask = state.job_parts(value)
        remote = [row for row in value["receipts"] if row["operation_id"] is not None]
        require([row["index"] for row in remote] == (
                [0, 3] if label == "en-uk-complete" else [0]),
                "Only the fixed actual machine paragraphs may have remote receipts.")
        for index, status in enumerate(closed):
            runtime = value["runtime_attempts"][index]["originals"]
            closed_runtime(runtime, status, value["runtime_binding"])
            prefix = label + "/runtime-" + str(index)
            for kind in ("stdout", "stderr"):
                require(raw[prefix + "." + kind + ".log"] == evidence.bytes_from(runtime["streams"][kind])
                        and raw[prefix + ".before-" + kind + ".log"] == evidence.snapshot(runtime, kind),
                        "A selected runtime original or its proved prefix differs from the saved job.")
            for kind in ("health", "models"):
                require(raw[prefix + "." + kind + ".json"] == evidence.bytes_from(runtime["readiness"][kind]),
                        "A selected readiness original differs from the saved runtime.")
        for receipt in remote:
            hy.validate_journal(receipt["originals"], text=parts[receipt["index"]],
                source=value["source_language"], target=value["target_language"], complete=True)
            for kind in RAW_FIELDS:
                selected = label + "/chunk-" + str(receipt["index"]) + "." + kind + ".json"
                maximum = hy.MAX_REQUEST_BYTES if kind.endswith("_request") else hy.wire.MAX_RESPONSE
                require(raw[selected] == hy.unpack(receipt["originals"][kind], maximum=maximum),
                        "An exact two-wire body differs from the durable original receipt.")
        for receipt in value["receipts"]:
            if not mask[receipt["index"]]:
                require(receipt["text"] == parts[receipt["index"]] and receipt["operation_id"] is None,
                        "A literal source separator was changed or sent.")
        decoded_jobs[label] = value
    paused, complete = decoded_jobs["en-uk-paused"], decoded_jobs["en-uk-complete"]
    require(paused["id"] == complete["id"]
            and canonical(paused["runtime_attempts"][0]) == canonical(complete["runtime_attempts"][0])
            and canonical(paused["receipts"]) == canonical(complete["receipts"][:len(paused["receipts"])])
            and raw["en-uk.first-receipt-before.json"] == raw["en-uk.first-receipt-after.json"]
            and decode(raw["en-uk.first-receipt-before.json"]) == paused["receipts"][0],
            "Remainder Resume changed the already saved first receipt or closed attempt.")
    for label, job in (("en-uk", complete), ("uk-en", decoded_jobs["uk-en-complete"])):
        ledger = decode(raw[label + ".ledger.json"])
        remote = [row for row in job["receipts"] if row["operation_id"] is not None]
        require(len(ledger) == len(remote)
                and {row["id"] for row in ledger} == {row["operation_id"] for row in remote}
                and all(row["state"] == "complete" for row in ledger),
                "The actual ledger differs from the completed logical operations.")
        source = raw[label + ".source.txt"]
        machine = raw[label + ".machine.txt"]
        copy = decode(raw[label + ".reading-copy.json"])
        require(source == job["source_text"].encode("utf-8")
                and machine == "".join(row["text"] for row in job["receipts"]).encode("utf-8")
                and copy["job_id"] == job["id"] and copy["job_sha256"] == review.job_digest(job)
                and copy["source_sha256"] == sha256(source).hexdigest()
                and copy["machine_sha256"] == sha256(machine).hexdigest()
                and copy["semantic_approval"] is False and copy["quotation_authority"] is False,
                "The actual offline reading copy is not bound to its complete original job.")
    require(raw["profiles.disabled.json"] == raw["profiles.disabled-after.json"]
            and raw["profiles.connections.json"] == raw["profiles.connections-after.json"],
            "Opening the offline copies changed the disabled profile or connection originals.")
    enabled, disabled = decode(raw["profiles.enabled.json"]), decode(raw["profiles.disabled.json"])
    require(len(enabled["profiles"]) == len(disabled["profiles"]) == 1
            and enabled["profiles"][0]["enabled"] is True
            and disabled["profiles"][0]["enabled"] is False,
            "The actual owned profile was not explicitly disabled before offline review.")
    expected_disabled = json.loads(json.dumps(enabled))
    expected_disabled["profiles"][0]["enabled"] = False
    require(disabled == expected_disabled, "Disabling the new profile changed other registry authority.")
    for name in ("setup.closed-broker.json", "en-uk.paused-broker.json", "en-uk.closed-broker.json",
                 "uk-en.closed-broker.json", "resources.final.json", "review.closed-broker.json"):
        require(decode(raw[name])["leases"] == [], "An actual resource owner remained active.")
    actual_inventory = decode(raw["worker.inventory.json"])
    declared = actual_inventory["originals"]["files"]
    require(actual_inventory["status"] == "ORIGINALS_RETAINED"
            and actual_inventory["worker_status"] == WORKER_READY
            and {row["path"] for row in declared} == set(limits) - {"worker.inventory.json"}
            and len(declared) == len(limits) - 1,
            "The worker's complete original inventory is missing or duplicated.")
    for row in declared:
        require(identity(raw[row["path"]]) == {key: row[key] for key in ("bytes", "sha256", "git_blob")}
                and 0 < row["maximum"] <= limits[row["path"]],
                "A declared original changed its exact byte/Git binding or exceeded its fixed cap.")
    require(actual_inventory["originals"]["bytes"] == sum(len(raw[row["path"]]) for row in declared)
            and actual_inventory["originals"]["binary_members"] == 0,
            "The worker's complete original totals changed.")
    terminal = decode(owned_stream_original(owner, "stdout"))
    require(terminal["schema"] == "carr-hymt3-installed-worker-exit/1"
            and terminal["status"] == WORKER_READY and terminal["pid"] == owner["owned_pid"]
            and terminal["request"] == identity(raw_request)
            and terminal["result"] == identity(raw["worker.result.json"])
            and terminal["inventory"] == identity(raw["worker.inventory.json"])
            and terminal["clock"]["start_ns"] == window.start_ns
            and terminal["clock"]["deadline_ns"] == window.deadline_ns
            and finished["observed_ns"] <= terminal["clock"]["observed_ns"]
                <= owner["exit_observed_ns"]
            and terminal["clock"]["observed_ns"] < finished["inference_deadline_ns"],
            "The actual post-retention terminal witness is absent or belongs to another child.")
    require(owned_stream_original(owner, "stderr") == b"",
            "The successful installed worker has an unexpected stderr original.")
    window.check()
    return raw, result, terminal


COMMAND_LIMITS = {
    "carrier-source-before": 30,
    "carrier-source-before-unchanged": 30,
    "carrier-source-inventory": 30,
    "carrier-python": 180,
    "carrier-zig": 180,
    "carrier-extract-zig": 300,
    "carrier-base18-wheels": 900,
    "carrier-build-wheel": 180,
    "carrier-verify-wheel": 180,
    "carrier-build-launcher": 660,
    "carrier-seal-bundle": 900,
    "carrier-offline-install": 1200,
    "carrier-installed-identity": 180,
    "carrier-source-after": 30,
    "carrier-source-after-unchanged": 30,
    "installed-probe": TOTAL_SECONDS,
}
CARRIER_TEXT = (
    "source-admission.json", "source-before.json", "payload-authority.json", "python-archive.json",
    "zig-archive.json", "zig-extraction.json", "wheelhouse.json", "source-wheel-proof.json",
    "launcher-build.json", "bundle-manifest.json", "application-source.json", "python-provenance.json",
    "install.lock", "pyvenv.cfg", "installed-authority.json", "installed-identity.json",
    "source-after.json", "carrier-result.json",
)


def require_affinity():
    """Read the inherited current-process mask; the reviewed workflow sets it."""
    require(sys.platform == "win32", "The integration carrier is a Windows qualification.")
    import ctypes
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    get_current = kernel.GetCurrentProcess
    get_current.argtypes, get_current.restype = [], ctypes.c_void_p
    get_masks = kernel.GetProcessAffinityMask
    get_masks.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_size_t), ctypes.POINTER(ctypes.c_size_t)]
    get_masks.restype = ctypes.c_int
    process, system = ctypes.c_size_t(), ctypes.c_size_t()
    if not get_masks(get_current(), ctypes.byref(process), ctypes.byref(system)):
        raise ctypes.WinError(ctypes.get_last_error())
    require(process.value > 0 and process.value.bit_count() == 2
            and process.value & ~system.value == 0,
            "The actual parent must already have the exact two-CPU affinity.")
    return dict(pid=os.getpid(), process_mask=process.value, system_mask=system.value,
                selected_processors=2, operation="READ_ONLY_CURRENT_PROCESS")


@contextmanager
def current_source_capture(product, plan, window):
    """The host alone imports the source owner; the installed worker never does."""
    require(not any(name == "carr_library" or name.startswith("carr_library.")
                    or name == "bootstrap" or name.startswith("bootstrap.") for name in sys.modules),
            "The carrier host cannot borrow an already imported product package.")
    expected, rows, catalog_rows = {}, [], []
    for row in plan["payloads"]:
        window.check()
        path = product.parent / row["source_relative"]
        raw = read_original(path, row["bytes"])
        observed = identity(raw)
        require(observed["bytes"] == row["bytes"] and observed["git_blob"] == row["git_blob"],
                "The actual source owner input differs from the admitted complete catalog.")
        rows.append(dict(path=str(path), **observed))
        if row["required_runtime"]:
            expected[str(path)] = observed
        catalog_rows.append(dict(row, path=str(path), sha256=observed["sha256"]))
    require(len(rows) == 589 and len(expected) == 498, "The full source owner catalog changed.")
    before_path, first = list(sys.path), None
    source_path = [str(product / "src"), str(product)]
    sys.path[:0] = source_path
    initial_modules = {}
    try:
        from carr_library.audio import capture_process
        from carr_library.audio.jobs import verified_reader
        for name, module in tuple(sys.modules.items()):
            if name == "carr_library" or name.startswith("carr_library.") or name == "bootstrap" or name.startswith("bootstrap."):
                initial_modules[name] = module
        with held_inputs(rows, verified_reader, window.check):
            yield capture_process
    except BaseException as error:
        first = error
    finally:
        try:
            collect_product_origins(catalog_rows)
            require(all(sys.modules.get(name) is module for name, module in initial_modules.items()),
                    "A host-owned product module object was replaced.")
            require(sys.path[:2] == source_path and sys.path[2:] == before_path,
                    "The explicitly owned host import path changed.")
        except BaseException as error:
            first = keep(first, error, "Source owner module readmission")
        # Remove only our exact path entries; registered product modules belong
        # to this one host process until its terminal exit, never reused by a
        # second qualification.
        if sys.path[:2] == source_path:
            del sys.path[:2]
        try:
            window.check()
        except BaseException as error:
            first = keep(first, error, "Source owner final deadline")
    if first is not None:
        raise first.with_traceback(first.__traceback__)


def task_file(path, maximum=MAX_JSON_BYTES):
    return dict(path=str(path), **identity(read_original(path, maximum)))


def make_worker_request(carrier, carrier_result, work, evidence, controls, window):
    authority = carrier_result["authority"]
    require(carrier_result["status"] == "INSTALLED_BASE18_CARRIER_OBSERVED"
            and carrier_result["scope"] == SCOPE
            and carrier_result["product"]["commit"] == PRODUCT_COMMIT
            and carrier_result["product"]["tree"] == PRODUCT_TREE,
            "The actual installed carrier is not the current admitted product.")
    value = dict(schema=WORKER_SCHEMA, scope=SCOPE, product_commit=PRODUCT_COMMIT,
        product_tree=PRODUCT_TREE, source_tree=SOURCE_TREE, control_files=controls,
        program=carrier_result["program_root"], work=str(work),
        library=str(work / "hy3-library"), model=str(work / "hy3-model"), evidence=str(evidence),
        authority=authority, window=dict(start_ns=window.start_ns, deadline_ns=window.deadline_ns),
        clock=clock_domain())
    require(value["clock"]["implementation"] == "GetTickCount64()",
            "The Windows host does not share the reviewed CPython3.11 monotonic domain.")
    return value, packed(value)


def carrier_public_name(name):
    if name == "install.lock":
        return "carrier/install-lock.txt"
    if name == "pyvenv.cfg":
        return "carrier/pyvenv-cfg.txt"
    require(name in CARRIER_TEXT and name.endswith(".json"), "Unknown carrier text original.")
    return "carrier/" + name


def retain_selected_texts(public, carrier_evidence, worker_evidence, owner, *, success, window):
    """Copy only explicit text originals, never a binary workspace or tree."""
    presence = []
    first = None
    def observe_deadline():
        nonlocal first
        if first is None and success:
            try:
                window.check()
            except BaseException as error:
                first = error
        # After a failed deadline, retaining the already settled originals is
        # diagnostic-only bounded I/O. It never authorizes another child.
    try:
        for name in CARRIER_TEXT:
            observe_deadline()
            path = carrier_evidence / name
            if path.exists():
                raw = read_original(path, 8 * 1024**2)
                public.add(carrier_public_name(name), raw, maximum=8 * 1024**2,
                           origin="EXACT_CARRIER_TEXT_ORIGINAL")
                presence.append(dict(producer="carrier", path=name, status="PRESENT", **identity(raw)))
            else:
                presence.append(dict(producer="carrier", path=name, status="ABSENT"))
                require(not success, "A successful carrier omitted a fixed original.")
        required = worker_originals()
        optional = diagnostic_originals()
        allowed = {**required, **optional}
        for name, maximum in allowed.items():
            observe_deadline()
            path = worker_evidence / name
            if path.exists():
                require(not success or name not in optional,
                        "A successful worker retained a diagnostic failure job.")
                raw = read_original(path, maximum)
                # A saved job may contain base64 bodies. Recheck every nested raw
                # runtime and wire original before the enclosing JSON is public.
                if name.endswith(".job.json") or name.endswith(".submitted.json"):
                    safe_job_envelope(raw)
                public.add("worker/" + name, raw, maximum=maximum,
                           origin="EXACT_INSTALLED_WORKER_TEXT_ORIGINAL")
                presence.append(dict(producer="installed-worker", path=name, status="PRESENT", **identity(raw)))
            else:
                presence.append(dict(producer="installed-worker", path=name, status="ABSENT"))
                require(not success or name in optional, "A successful installed worker omitted a fixed original.")
        for label in COMMAND_LIMITS:
            for kind in ("request", "owner"):
                name = label + "." + kind + ".json"
                path = owner.directory / name
                if path.exists():
                    public.original("owners/" + name, path, 2 * 1024**2)
        # Actual binary/undefined compiler and pip streams stay private. The
        # installed controller's stdout/stderr are separately constrained by its
        # fixed terminal schema and never contain native model output.
        if "installed-probe" in owner.records and owner.records["installed-probe"]["owned_family_settled"]:
            selected = owner.records["installed-probe"]
            for kind in ("stdout", "stderr"):
                if selected.get(kind) is not None:
                    raw = owned_stream_original(selected, kind)
                    if success:
                        require(kind != "stderr" or raw == b"", "Successful installed stderr was not empty.")
                    text_original(raw, maximum=64 * 1024)
                    public.add("owners/installed-probe." + kind + ".log", raw, maximum=64 * 1024,
                               origin="EXACT_FIXED_INSTALLED_CONTROLLER_STREAM")
        public.json("original-presence.json", dict(schema="carr-hymt3-integration-original-presence/1",
            rows=presence, binary_workspaces_copied=False))
    except BaseException as error:
        first = keep(first, error, "Selected text original retention")
    if first is not None:
        first._original_presence = presence
        raise first.with_traceback(first.__traceback__)
    return presence


def safe_job_envelope(raw):
    """Historical validation only; no stored path can select a runtime here."""
    _, hy, evidence, state, _, _, _ = api()
    job = state.validate_translation_job(decode(raw))
    parts, _ = state.job_parts(job)
    for attempt in job["runtime_attempts"]:
        record = attempt["originals"]
        evidence.validate(record)
        for kind in ("stdout", "stderr"):
            if record["streams"][kind] is not None:
                text_original(evidence.bytes_from(record["streams"][kind]), maximum=evidence.MAX_OBSERVED_LOG_BYTES)
            early = evidence.snapshot(record, kind)
            if early is not None:
                text_original(early, maximum=evidence.MAX_OBSERVED_LOG_BYTES)
        for kind in ("health", "models"):
            if record["readiness"].get(kind) is not None:
                text_original(evidence.bytes_from(record["readiness"][kind]),
                              json_value=True, maximum=128 * 1024)
    journals = [(row["originals"], parts[row["index"]]) for row in job["receipts"]
                if row["operation_id"] is not None]
    if job["pending"] is not None:
        journals.append((job["pending"]["wire"], parts[job["pending"]["index"]]))
    for journal, text in journals:
        hy.validate_journal(journal, text=text, source=job["source_language"],
                            target=job["target_language"], complete=journal["phase"] == "complete")
        for name in RAW_FIELDS:
            if journal[name] is not None:
                maximum = hy.MAX_REQUEST_BYTES if name.endswith("_request") else hy.MAX_OBSERVED_BODY_BYTES
                text_original(hy.unpack(journal[name], maximum=maximum),
                              json_value=name.endswith("_request") or journal["phase"] == "complete",
                              maximum=maximum)
    return job


def diagnostic_originals():
    return {"diagnostic/en-uk.job.json": MAX_JOB_BYTES, "diagnostic/uk-en.job.json": MAX_JOB_BYTES}


def retain_failed_jobs(owned, inventory):
    """Preserve only freshly returned submit IDs; no discovery, launch or replay."""
    service, rows = owned["service"], owned["jobs"]
    require(type(rows) is list and len(rows) <= 2
            and len({row["id"] for row in rows}) == len(rows),
            "The actual submitted diagnostic job inventory changed.")
    if service is None:
        require(rows == [], "A diagnostic job has no actual creating service.")
        return
    for row in rows:
        name = "diagnostic/" + row["label"] + ".job.json"
        require(name in diagnostic_originals() and re.fullmatch("[0-9a-f]{32}", row["id"]),
                "Only an explicitly recorded fresh synthetic job may be retained.")
        raw = read_original(service.jobs.path(row["id"]), MAX_JOB_BYTES)
        value = safe_job_envelope(raw)
        require(value["id"] == row["id"]
                and value["source_text"] == (ENGLISH if row["label"] == "en-uk" else UKRAINIAN),
                "The diagnostic original belongs to another job or source.")
        inventory.add(name, raw, maximum=MAX_JOB_BYTES,
                      origin="EXACT_FAILED_ATTEMPT_ORIGINAL_NOT_NATIVE_ACCEPTANCE")


def github_output(name, value):
    require(name == "text_artifact" and value == "true", "Only the fixed text artifact flag may be emitted.")
    path = Path(os.environ["GITHUB_OUTPUT"])
    plain(path)
    first, stream = None, None
    try:
        stream = path.open("a", encoding="utf-8", newline="\n")
        require(stream.write("text_artifact=true\n") == 19, "The exact artifact flag write was short.")
        stream.flush()
        os.fsync(stream.fileno())
    except BaseException as error:
        first = error
    finally:
        if stream is not None:
            try:
                stream.close()
            except BaseException as error:
                first = keep(first, error, "Artifact flag writer close")
    if first is not None:
        raise first.with_traceback(first.__traceback__)


def native_qualification(product, root, admission_path, physical_donor):
    started = monotonic_ns()
    window = Window(started, started + TOTAL_SECONDS * 10**9)
    require(sys.platform == "win32" and sys.version_info[:2] == (3, 11)
            and sys.flags.isolated and sys.dont_write_bytecode and sys.flags.utf8_mode == 1,
            "Use the fixed isolated Windows control interpreter.")
    require(os.environ.get("GITHUB_REPOSITORY") == "Oleksii-debug/AudioTacticalFPS"
            and os.environ.get("GITHUB_EVENT_NAME") == "push"
            and os.environ.get("GITHUB_REF") == "refs/heads/" + NATIVE_BRANCH
            and re.fullmatch("[0-9a-f]{40}", os.environ.get("GITHUB_SHA", ""))
            and re.fullmatch("[1-9][0-9]*", os.environ.get("GITHUB_RUN_ID", ""))
            and re.fullmatch("[1-9][0-9]*", os.environ.get("GITHUB_RUN_ATTEMPT", "")),
            "Only the one literal reviewed public native entrance is admitted.")
    product = Path(product)
    root = Path(root)
    plain(product, directory=True)
    runner = Path(os.environ["RUNNER_TEMP"]).resolve(strict=True)
    plain(runner, directory=True)
    require(root.is_absolute() and root.parent == runner and not os.path.lexists(root)
            and not root.is_relative_to(product) and not product.is_relative_to(root),
            "Use one new task-owned runner directory outside every checkout.")
    root.mkdir()
    plain(root, directory=True)
    directories = {name: root / name for name in ("carrier-text", "worker-text", "public-text")}
    for path in directories.values():
        path.mkdir()
    public = TextInventory(directories["public-text"])
    work = root / "binary-work"
    source_raw = read_original(admission_path, MAX_JSON_BYTES)
    script = Path(__file__).resolve(strict=True)
    carrier_path, input_path = script.parent / CARRIER_NAME, script.parent / INPUT_NAME
    controls = {
        "qualifier": task_file(script),
        "carrier": task_file(carrier_path),
        "inputs": task_file(input_path),
        "physical_donor": task_file(physical_donor),
        "source_admission": task_file(admission_path),
    }
    require(controls["carrier"]["git_blob"] == CARRIER_BLOB
            and controls["physical_donor"]["git_blob"] == PHYSICAL_BLOB,
            "The exact reviewed carrier or physical interpreter donor changed.")
    original = dict(schema="carr-hymt3-integration-host/1", scope=SCOPE,
        product_commit=PRODUCT_COMMIT, product_tree=PRODUCT_TREE, source_tree=SOURCE_TREE,
        control_commit=os.environ["GITHUB_SHA"], branch=NATIVE_BRANCH,
        run_id=int(os.environ["GITHUB_RUN_ID"]), run_attempt=int(os.environ["GITHUB_RUN_ATTEMPT"]),
        host_pid=os.getpid(), clock=clock_domain(), window=dict(start_ns=window.start_ns,
            deadline_ns=window.deadline_ns), controls=controls,
        compiler_and_model_bodies="EPHEMERAL_RUNNER_ONLY", private_full57_acceptance="NOT_RUN",
        managed_installation_acceptance="NOT_RUN", semantic_approval=False, quotation_authority=False)
    public.json("host.request.json", original)
    first, carrier_result, owner, worker_result, terminal, presence = None, None, None, None, None, None
    source_owner_closed = control_helper_closed = False
    request = raw_request = None
    try:
        with pinned_module(carrier_path, CARRIER_BLOB) as carrier:
            plan = carrier.inputs(input_path)
            carrier.require_source_admission(plan, source_raw)  # before import, process, download or build
            require(plan["product"]["commit"] == PRODUCT_COMMIT and plan["product"]["tree"] == PRODUCT_TREE
                    and plan["product"]["source_tree"] == SOURCE_TREE
                    and tuple(carrier.TEXT_ORIGINALS) == CARRIER_TEXT,
                    "The complete corrected product/carrier input authority changed.")
            public.json("host.affinity.json", require_affinity())
            with current_source_capture(product, plan, window) as capture:
                owner = OwnedCommands(root / "private-commands", capture, window, COMMAND_LIMITS)
                try:
                    carrier_result = carrier.prepare(product, work, directories["carrier-text"], call=owner,
                        source_admission=source_raw, physical_donor=physical_donor,
                        input_path=input_path, environment=dict(os.environ), check=window.check)
                    window.check()
                    request, raw_request = make_worker_request(carrier, carrier_result, work,
                        directories["worker-text"], controls, window)
                    request_path = root / "installed-request.json"
                    write_new(request_path, raw_request)
                    public.add("installed-request.json", raw_request)
                    environment = carrier._environment(work, dict(os.environ))
                    require(not any(key.upper() in ("PYTHONEXECUTABLE", "__PYVENV_LAUNCHER__")
                                    for key in environment), "The child interpreter handoff is ambiguous.")
                    environment["__PYVENV_LAUNCHER__"] = carrier_result["logical_python"]
                    command = [carrier_result["physical_python"], "-I", "-B", "-X", "utf8",
                               str(script), "--installed-worker", str(request_path)]
                    child = owner("installed-probe", command, cwd=Path(carrier_result["program_root"]),
                                  environment=environment, timeout=TOTAL_SECONDS)
                    window.check()
                    require(read_original(request_path, MAX_JSON_BYTES) == raw_request,
                            "The actual installed request changed after family settlement.")
                    _, worker_result, terminal = verify_worker(request, raw_request, child,
                        directories["worker-text"], window)
                except BaseException as error:
                    first = error
                try:
                    require(not getattr(owner, "_pending_owner", None)
                            and all(row["owned_family_settled"] is True or row["owned_pid"] is None
                                    for row in owner.records.values()),
                            "A task child still lacks positive whole-family settlement.")
                    presence = retain_selected_texts(public, directories["carrier-text"],
                        directories["worker-text"], owner, success=first is None, window=window)
                except BaseException as error:
                    first = keep(first, error, "Complete original text retention")
                    presence = getattr(error, "_original_presence", presence)
                # Preserve the first concrete child error through source and
                # helper readmission instead of raising a later close failure.
                if first is not None:
                    raise first.with_traceback(first.__traceback__)
            source_owner_closed = True
            window.check()
        control_helper_closed = True
        window.check()
    except BaseException as error:
        first = keep(first, error, "Host source or helper ownership")
    # The artifact is a separate fixed text inventory. No binary workspace,
    # compiler output, installed image, runtime archive or model body is copied.
    record = dict(schema="carr-hymt3-installed-integration/1",
        status="ORACLES_COMPLETE_PENDING_FINAL_RETENTION" if first is None else "FAIL",
        scope=SCOPE, product_commit=PRODUCT_COMMIT, product_tree=PRODUCT_TREE,
        control_commit=original["control_commit"], run_id=original["run_id"],
        run_attempt=original["run_attempt"], request=identity(packed(original)),
        source_owner_closed=source_owner_closed, control_helper_closed=control_helper_closed,
        carrier=None if carrier_result is None else {
            key: carrier_result[key] for key in ("status", "scope", "product", "program_root",
                "logical_python", "physical_python", "source_admission")},
        installed_worker=worker_result, actual_terminal=terminal,
        commands={} if owner is None else owner.records, original_presence=presence,
        private_full57_acceptance="NOT_RUN", managed_installation_acceptance="NOT_RUN",
        human_review_required=True, semantic_approval=False, quotation_authority=False,
        error=None if first is None else dict(type=type(first).__name__, message=str(first),
                                             notes=list(getattr(first, "__notes__", ()))))
    if first is None:
        try:
            record["completion_before_final_retention"] = window.receipt()
        except BaseException as error:
            first = error
            record["status"] = "FAIL"
            record["error"] = dict(type=type(first).__name__, message=str(first),
                                  notes=list(getattr(first, "__notes__", ())))
    admission = None
    try:
        public.json("final.json", record)
        observed = public.verify()
        admission = dict(schema="carr-hymt3-public-text-admission/1", status="TEXT_ONLY",
            scope=SCOPE, originals=observed, final=identity(read_original(public.root / "final.json", MAX_JSON_BYTES)),
            native_outcome="REQUIRES_ACTUAL_POST_RETENTION_TERMINAL", binary_members=0)
        public.json("text-only-admission.json", admission)
        public.verify()
        github_output("text_artifact", "true")  # only the exact text tree can be uploaded
        if first is None:
            window.check()
    except BaseException as error:
        first = keep(first, error, "Final public text-only artifact admission")
    if first is not None:
        first._integration_record = record
        raise first.with_traceback(first.__traceback__)
    return dict(schema="carr-hymt3-integration-terminal/1", status=PASS, scope=SCOPE,
        product_commit=PRODUCT_COMMIT, product_tree=PRODUCT_TREE,
        control_commit=original["control_commit"], run_id=original["run_id"],
        run_attempt=original["run_attempt"], final=identity(packed(record)),
        text_admission=identity(packed(admission)), clock=window.receipt(),
        binary_artifacts=0, semantic_approval=False, quotation_authority=False)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--installed-worker", type=Path)
    group.add_argument("--native", action="store_true")
    parser.add_argument("--product", type=Path)
    parser.add_argument("--root", type=Path)
    parser.add_argument("--source-admission", type=Path)
    parser.add_argument("--physical-donor", type=Path)
    args = parser.parse_args(argv)
    if args.installed_worker is not None:
        require(all(getattr(args, name) is None for name in ("product", "root", "source_admission", "physical_donor")),
                "The fixed installed worker accepts only its one bound request.")
        result = installed_worker(args.installed_worker)
        raw_request = read_original(args.installed_worker, MAX_JSON_BYTES)
        request = decode(raw_request)
        root = Path(request["evidence"])
        raw_result = read_original(root / "worker.result.json", MAX_JSON_BYTES)
        raw_inventory = read_original(root / "worker.inventory.json", MAX_JSON_BYTES)
        require(identity(raw_request) == result["request"] and decode(raw_result) == result,
                "The worker's actual terminal originals changed.")
        window = Window(request["window"]["start_ns"], request["window"]["deadline_ns"])
        observed = result["completed_observation"]
        window.inference_started_ns = observed["inference_started_ns"]
        window.inference_deadline_ns = observed["inference_deadline_ns"]
        value = dict(schema="carr-hymt3-installed-worker-exit/1", status=WORKER_READY, pid=os.getpid(),
            request=identity(raw_request), result=identity(raw_result), inventory=identity(raw_inventory),
            clock=window.receipt())
    else:
        require(all(getattr(args, name) is not None for name in ("product", "root", "source_admission", "physical_donor")),
                "The native host requires its four fixed local authority paths.")
        value = native_qualification(args.product, args.root, args.source_admission, args.physical_donor)
        observed = value["clock"]
        window = Window(observed["start_ns"], observed["deadline_ns"])
    raw = packed(value)
    require(sys.stdout.buffer.write(raw) == len(raw), "The fixed terminal observation write was short.")
    sys.stdout.buffer.flush()
    window.check()  # actual terminal write/flush receives no new acceptance time
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (KeyboardInterrupt, SystemExit):
        raise
    except BaseException as error:
        # All detailed failures remain in selected original JSON; never echo
        # compiler, executable, model, archive or arbitrary response bytes.
        sys.stderr.write("HY3_INTEGRATION_FAILED: " + type(error).__name__ + "\n")
        raise SystemExit(1)
