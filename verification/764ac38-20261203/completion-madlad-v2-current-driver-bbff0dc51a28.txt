"""Finite source-bound translation diagnostic; no downloads or owner publication.

The workload is the complete original 93-request geometry, including every
literal part, 64 review cases, both note introductions and both full long texts.
A backend sees only q/source/target/format, never references or checklists.
This is a model quality screen, not installed UI, HTTP or owner qualification.
"""
from hashlib import sha1, sha256
import json
import os
from pathlib import Path
import stat
import time
import types

GEOMETRY_BLOB = "87c51b0af5e7844f04bd6a0d5db1714125b2b763"
GEOMETRY_BYTES = 226434
GEOMETRY_SHA256 = "5c2ec4dc58b32badf31847969f356f09bd65febc6eb73ef38281db52b2e77e56"
GEOMETRY_CANONICAL_SHA256 = "75fd360192c9bcbe8cda27c5101f91753478611b446713cb6708776d0c199c24"
CORPUS_BLOB = "38e65befbed5872258cb8a0da12fa882f98d9a25"
CORPUS_BYTES = 13346
CORPUS_SHA256 = "701c2ff0d0eb6376acd4a3d79c873d80df9befe9bde024bce8ca977d93a858fd"
MAX_OUTPUT_CHARS = 200000
MAX_EVENT_BYTES = 1024 * 1024
MAX_JOURNAL_BYTES = 32 * 1024 * 1024
MAX_EVENTS = 16384


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def _json(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True,
                      separators=(",", ":"), allow_nan=False).encode("ascii")


def _git(raw):
    return sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()


def _plain(path, *, directory=False):
    path = Path(path).absolute()
    for parent in (path, *path.parents):
        info = parent.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
            raise ValueError("linked diagnostic path")
    info = path.stat()
    if not (stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode)):
        raise ValueError("wrong diagnostic entry type")
    if not directory and info.st_nlink != 1:
        raise ValueError("hardlinked diagnostic file")
    return info


def _stamp(info):
    return (info.st_dev, info.st_ino, info.st_size,
            info.st_mtime_ns, info.st_ctime_ns)


def _read(path, size, digest, git):
    path = Path(path).absolute()
    before = _plain(path)
    if before.st_size != size:
        raise ValueError("pinned source size changed")
    with path.open("rb") as stream:
        if _stamp(os.fstat(stream.fileno())) != _stamp(before):
            raise ValueError("pinned source changed before read")
        raw = stream.read(size + 1)
    if (_stamp(_plain(path)) != _stamp(before) or len(raw) != size
            or sha256(raw).hexdigest() != digest or _git(raw) != git):
        raise ValueError("pinned source identity changed")
    return raw


def load_frozen_inputs(qualification_root):
    root = Path(qualification_root).absolute()
    _plain(root, directory=True)
    raw = _read(root / "carr-library/scripts/qualification/translation_diagnostic/frozen-request-geometry.json",
                GEOMETRY_BYTES, GEOMETRY_SHA256, GEOMETRY_BLOB)
    workload = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
    validate_workload(workload)
    path = root / "carr-library/scripts/res09_quality_cases.py"
    corpus_raw = _read(path, CORPUS_BYTES, CORPUS_SHA256, CORPUS_BLOB)
    corpus = types.ModuleType("_fixed_translation_quality_corpus")
    corpus.__file__ = str(path)
    exec(compile(corpus_raw, str(path), "exec"), corpus.__dict__)
    return workload, corpus


def validate_workload(workload):
    if type(workload) is not dict or sha256(_json(workload)).hexdigest() != GEOMETRY_CANONICAL_SHA256:
        raise ValueError("complete frozen workload changed")
    requests = workload["all_expected_ordered_requests"]
    parts = workload["all_source_parts"]
    if (len(requests) != 93 or len(parts) != 464
            or [row["index"] for row in requests] != list(range(2, 95))):
        raise ValueError("frozen workload inventory changed")
    remote = [part for part in parts if part["remote"]]
    if len(remote) != len(requests):
        raise ValueError("remote part inventory changed")
    for part, row in zip(remote, requests, strict=True):
        for key in ("source", "target", "document", "section", "part", "kind", "q"):
            if part[key] != row[key]:
                raise ValueError("request/source part mapping changed")
        q = row["q"]
        if (type(q) is not str or not q.strip() or len(q) > 1000
                or len(q) != row["characters"]
                or sha256(q.encode("utf-8")).hexdigest() != row["source_sha256"]):
            raise ValueError("source request identity changed")
    return requests, parts


def _body(row):
    return {"q": row["q"], "source": row["source"],
            "target": row["target"], "format": "text"}


def _write(path, raw):
    path = Path(path)
    _plain(path.parent, directory=True)
    with path.open("xb") as stream:
        if stream.write(raw) != len(raw):
            raise OSError("incomplete diagnostic write")
        stream.flush()
    if _plain(path).st_size != len(raw):
        raise OSError("diagnostic write size changed")
    return {"bytes": len(raw), "sha256": sha256(raw).hexdigest()}


def _write_json(path, value):
    return _write(path, _json(value) + b"\n")


class Journal:
    def __init__(self, path):
        self.path = Path(path)
        self.stream = self.path.open("xb")
        self.records = self.bytes = 0
        self.closed = False

    def emit(self, event):
        if type(event) is not dict or self.closed:
            raise ValueError("diagnostic event must be a dictionary")
        raw = _json({"sequence": self.records + 1, "event": event}) + b"\n"
        if (len(raw) > MAX_EVENT_BYTES or self.records >= MAX_EVENTS
                or self.bytes + len(raw) > MAX_JOURNAL_BYTES):
            raise ValueError("diagnostic journal budget exceeded")
        if self.stream.write(raw) != len(raw):
            raise OSError("incomplete journal write")
        self.stream.flush()
        self.records += 1
        self.bytes += len(raw)

    def close(self):
        if not self.closed:
            self.stream.flush()
            self.stream.close()
            self.closed = True


def _sections(parts, outputs):
    """Reassemble only actual returned strings and original literal gaps."""
    requests, all_parts = validate_workload(parts)
    cursor = 0
    documents, whole_source, whole_output = {}, {}, {}
    for part in all_parts:
        direction = part["source"] + "-" + part["target"]
        source = part["q"]
        if part["remote"]:
            request = requests[cursor]
            derivative = outputs[request["index"]]
            cursor += 1
        else:
            derivative = source
        whole_source.setdefault(direction, []).append(source)
        whole_output.setdefault(direction, []).append(derivative)
        if part["section"] is None:
            if part["remote"] or source != "\n\n":
                raise ValueError("cross-document separator changed")
            continue
        document = documents.setdefault((direction, part["document"]), {})
        section = document.setdefault(part["section"], {
            "kind": part["kind"], "source_parts": [], "derivative_parts": []})
        if section["kind"] != part["kind"]:
            raise ValueError("original section kind changed")
        section["source_parts"].append(source)
        section["derivative_parts"].append(derivative)
    result = {}
    for expected in parts["directions"]:
        direction = expected["direction"]
        source = "".join(whole_source[direction])
        derivative = "".join(whole_output[direction])
        if (len(source) != expected["source_characters"]
                or sha256(source.encode("utf-8")).hexdigest() != expected["source_sha256"]):
            raise ValueError("whole source reconstruction changed")
        rows = []
        for number in (0, 1):
            group = documents[(direction, number)]
            if sorted(group) != list(range(expected["sections"][number])):
                raise ValueError("original section inventory changed")
            sections = [{"kind": group[i]["kind"],
                         "text": "".join(group[i]["source_parts"]),
                         "translated": "".join(group[i]["derivative_parts"])}
                        for i in sorted(group)]
            rows.append({"document": number, "sections": sections})
        result[direction] = {"source": source, "derivative": derivative,
                             "documents": rows}
    return result


def run_diagnostic(backend, workload, corpus, output_dir, *, cancelled=lambda: False):
    """Run every frozen request once; always close the backend.

    Backend API:
      identity: immutable JSON dict with schema, backend, runtime_admission, recipe.
      preflight(bodies, *, emit, cancelled): returns JSON dict, status='PASS'.
      translate(body, *, emit, cancelled): returns an exact derivative str.
      close(*, emit): settles its owned work and emits bounded final diagnostics.
    The surrounding admitted-runtime context remains responsible for its held
    input files and final after-audit. It is not relabelled as backend shutdown.
    """
    output_dir = Path(output_dir).absolute()
    journal = None
    current_index = None
    completed = []
    outputs = {}
    primary = cleanup = None
    summary = None

    def emit(event):
        if type(event) is not dict:
            raise ValueError("backend event must be a dictionary")
        framed = {"outer_index": current_index, "backend_event": event}
        if journal is not None:
            journal.emit(framed)

    try:
        requests, _ = validate_workload(workload)
        identity = backend.identity
        if (type(identity) is not dict or set(identity) != {
                "schema", "backend", "runtime_admission", "recipe"}
                or identity["schema"] != "resonance-translation-diagnostic-backend/1"
                or type(identity["backend"]) is not str or not identity["backend"]
                or type(identity["runtime_admission"]) is not dict
                or type(identity["recipe"]) is not dict):
            raise ValueError("explicit backend identity required")
        identity_raw = _json(identity)
        _plain(output_dir.parent, directory=True)
        output_dir.mkdir(mode=0o700)
        (output_dir / "requests").mkdir()
        journal = Journal(output_dir / "events.jsonl")
        _write(output_dir / "backend-identity.json", identity_raw + b"\n")
        _write_json(output_dir / "workload-admission.json", {
            "schema": "resonance-frozen93-diagnostic-workload/1",
            "geometry_blob": GEOMETRY_BLOB, "geometry_sha256": GEOMETRY_SHA256,
            "geometry_origin_model": workload["model"],
            "geometry_origin_is_not_current_backend_identity": True,
            "corpus_blob": CORPUS_BLOB, "corpus_sha256": CORPUS_SHA256,
            "requests": 93, "source_parts": 464, "formal_cases": 64,
            "source_corpus_or_order_changed": False,
            "references_or_checklists_passed_to_backend": False,
            "scope": "Diagnostic only; no installed UI, HTTP or owner acceptance."})
        if cancelled():
            raise InterruptedError("diagnostic cancelled")
        bodies = tuple(_body(row) for row in requests)
        preflight = backend.preflight(bodies, emit=emit, cancelled=cancelled)
        if type(preflight) is not dict or preflight.get("status") != "PASS":
            raise ValueError("backend preflight did not pass")
        _write_json(output_dir / "preflight.json", preflight)
        if cancelled():
            raise InterruptedError("diagnostic cancelled")
        for row in requests:
            current_index = row["index"]
            if cancelled():
                raise InterruptedError("diagnostic cancelled")
            body = _body(row)
            request_raw = _json(body)
            journal.emit({"phase": "outer_begin", "outer_index": current_index,
                          "body": body, "body_sha256": sha256(request_raw).hexdigest()})
            started = time.monotonic()
            derivative = backend.translate(dict(body), emit=emit, cancelled=cancelled)
            if (type(derivative) is not str or not derivative.strip()
                    or len(derivative) > MAX_OUTPUT_CHARS or "\0" in derivative):
                raise ValueError("invalid diagnostic derivative")
            derivative_bytes = derivative.encode("utf-8")
            result = {"schema": "resonance-frozen93-diagnostic-request/1",
                      "status": "RETURNED", "outer_index": current_index,
                      "source_geometry": dict(row), "request": body,
                      "request_canonical_sha256": sha256(request_raw).hexdigest(),
                      "derivative": derivative, "derivative_bytes": len(derivative_bytes),
                      "derivative_sha256": sha256(derivative_bytes).hexdigest(),
                      "elapsed_seconds": time.monotonic() - started,
                      "quality": "NOT_REVIEWED", "output_repaired": False}
            _write_json(output_dir / "requests" / (str(current_index).zfill(3) + ".json"), result)
            outputs[current_index] = derivative
            completed.append(current_index)
            journal.emit({"phase": "outer_returned", "outer_index": current_index,
                          "derivative_sha256": result["derivative_sha256"]})
            if cancelled():
                raise InterruptedError("diagnostic cancelled after native result retention")
        reconstructed = _sections(workload, outputs)
        reviews, direction_summaries = [], []
        for direction, value in reconstructed.items():
            directory = output_dir / direction
            directory.mkdir()
            source_info = _write(directory / "original.txt", value["source"].encode("utf-8"))
            output_info = _write(directory / "translated.txt", value["derivative"].encode("utf-8"))
            _write_json(directory / "structured.json", value["documents"])
            review = corpus.collect_review(value["documents"][0]["sections"], direction[:2])
            if len(review["cases"]) != 32:
                raise ValueError("complete32 review rows required")
            _write_json(directory / "quality-review.json", review)
            reviews.extend({**case, "direction": direction} for case in review["cases"])
            long_section = value["documents"][1]["sections"]
            if len(long_section) != 1:
                raise ValueError("complete original long section required")
            _write_json(directory / "long-review.json", {
                "source": long_section[0]["text"], "derivative": long_section[0]["translated"],
                "semantic_review": "NOT_RUN", "fluency_review": "NOT_RUN",
                "source_sha256": sha256(long_section[0]["text"].encode("utf-8")).hexdigest(),
                "derivative_sha256": sha256(long_section[0]["translated"].encode("utf-8")).hexdigest()})
            note = value["documents"][0]["sections"]
            _write_json(directory / "note-introduction-review.json", [
                {"source": item["text"], "derivative": item["translated"],
                 "semantic_review": "NOT_RUN", "fluency_review": "NOT_RUN"}
                for item in note if item["kind"] != "literal"][:3])
            direction_summaries.append({"direction": direction, "original": source_info,
                                        "derivative": output_info, "formal_cases": 32,
                                        "complete_long_retained": True})
        if len(reviews) != 64 or len(completed) != 93:
            raise ValueError("complete diagnostic scope required")
        _write_json(output_dir / "all64-review.json", {
            "linguistic_quality": "NOT_REVIEWED", "rows": reviews})
        validate_workload(workload)
        if _json(backend.identity) != identity_raw:
            raise ValueError("backend identity changed")
        summary = {"schema": "resonance-frozen93-translation-diagnostic/1",
                   "status": "EXECUTION_COMPLETE_QUALITY_NOT_REVIEWED",
                   "provider_or_UI_qualification": "NOT_RUN", "owner_publication": "NOT_RUN",
                   "geometry_blob": GEOMETRY_BLOB, "corpus_blob": CORPUS_BLOB,
                   "backend_identity_sha256": sha256(identity_raw).hexdigest(),
                   "completed_requests": completed, "formal_cases": 64,
                   "directions": direction_summaries, "source_parts": 464,
                   "references_sent": False, "output_repaired": False,
                   "linguistic_quality": "NOT_REVIEWED"}
    except BaseException as exc:
        primary = exc
        if journal is not None:
            try:
                journal.emit({"phase": "diagnostic_error", "outer_index": current_index,
                              "error_type": type(exc).__name__, "completed_requests": completed})
                _write_json(output_dir / "failure.json", {
                    "schema": "resonance-frozen93-diagnostic-failure/1",
                    "status": "FAILED", "error_type": type(exc).__name__,
                    "outer_index": current_index, "completed_requests": completed,
                    "quality": "NOT_REVIEWED", "retry_performed": False})
            except BaseException:
                pass
    finally:
        try:
            backend.close(emit=emit)
        except BaseException as exc:
            cleanup = exc
            if journal is not None:
                try:
                    journal.emit({"phase": "backend_close_error",
                                  "error_type": type(exc).__name__})
                except BaseException:
                    pass
        if journal is not None:
            try:
                journal.close()
            except BaseException as exc:
                if cleanup is None:
                    cleanup = exc
    if primary is not None:
        raise primary
    if cleanup is not None:
        _write_json(output_dir / "cleanup-failure.json", {
            "status": "FAILED", "error_type": type(cleanup).__name__,
            "completed_requests": completed})
        raise cleanup
    summary["backend_close_returned"] = True
    summary["held_input_after_audit"] = "SURROUNDING_RUNTIME_CONTEXT_REQUIRED"
    summary["journal_records"] = journal.records
    summary["journal_bytes"] = journal.bytes
    _write_json(output_dir / "summary.json", summary)
    return summary
