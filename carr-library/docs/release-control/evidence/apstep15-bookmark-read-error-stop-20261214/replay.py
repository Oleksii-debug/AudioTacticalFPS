#!/usr/bin/env python3
"""Reproduce Stop arriving during a failed v1 bookmark-sidecar snapshot.

Run from a checkout containing this evidence script:
  git show 42d777487172e597f7697b95e31bb1fcfa95099f:carr-library/src/carr_library/reader/reading_state.py > /tmp/reading_state.py
  git show 42d777487172e597f7697b95e31bb1fcfa95099f:carr-library/src/carr_library/audio/book_landmarks.py > /tmp/book_landmarks.py
  python -B carr-library/docs/release-control/evidence/apstep15-bookmark-read-error-stop-20261214/replay.py --reading-state-source /tmp/reading_state.py --book-landmarks-source /tmp/book_landmarks.py

The replay AST-extracts the exact ReadingState._read/bookmarks methods and the
exact available_bookmarks consumer, verifies immutable Git blob identities,
and injects a deterministic snapshot failure. The v1 sidecar is a real saved
JSON file; the local decoder is used only on retry. This is not a full app or
pytest run.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import platform
import sys
import tempfile
import textwrap
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace

READING_STATE_BLOB = "d736584413a8fe945a06ef5bc0b9a2e540b5898b"
BOOK_LANDMARKS_BLOB = "cca87146a8c99e711d4c7dfc9618c97777a12b53"
READING_STATE_HEAD = "42d777487172e597f7697b95e31bb1fcfa95099f"
BOOK_LANDMARKS_HEAD = READING_STATE_HEAD
DIGEST = "1" * 64
STAMP = "2026-11-30T00:00:00.000000Z"

@dataclass(frozen=True)
class ReadingLocation:
    workspace: str
    edition: str
    revision: str
    kind: str
    index: int
    asset_sha256: str
    text_sha256: str

@dataclass(frozen=True)
class Bookmark:
    id: str
    label: str
    location: ReadingLocation
    created_at: str
    updated_at: str

def git_blob_sha(data: bytes) -> str:
    return hashlib.sha1(b"blob " + str(len(data)).encode("ascii") + b"\0" + data).hexdigest()

def _check_cancelled(cancelled):
    if cancelled():
        raise InterruptedError("Reading-state operation was cancelled.")

def _decode_v1_sidecar(raw, *, cancelled=lambda: False):
    _check_cancelled(cancelled)
    data = json.loads(raw.decode("utf-8"))
    if data.get("kind") != "carr-reading-state" or data.get("version") != 1:
        raise ValueError("Unexpected retained sidecar version.")
    bookmarks = {}
    for row in data["bookmarks"]:
        _check_cancelled(cancelled)
        location = ReadingLocation(**row["location"])
        bookmark = Bookmark(row["id"], row["label"], location, row["created_at"], row["updated_at"])
        bookmarks[bookmark.id] = bookmark
    return {}, bookmarks, None

def extract(source_path: Path, *, expected_blob: str):
    raw = source_path.read_bytes()
    actual = git_blob_sha(raw)
    if actual != expected_blob:
        raise SystemExit(f"source blob mismatch for {source_path}: expected {expected_blob}, got {actual}")
    source = raw.decode("utf-8")
    tree = ast.parse(source)
    return source, tree

def extract_method(source: str, tree: ast.AST, class_name: str, method_name: str):
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == class_name)
    node = next(n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == method_name)
    code = ast.get_source_segment(source, node)
    if not code:
        raise SystemExit(f"Could not extract {class_name}.{method_name}")
    return code

def extract_function(source: str, tree: ast.AST, function_name: str):
    node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == function_name)
    code = ast.get_source_segment(source, node)
    if not code:
        raise SystemExit(f"Could not extract {function_name}")
    import_line = "    from ..reader.reading_desk import ReadingDesk\n"
    if code.count(import_line) != 1:
        raise SystemExit("Expected exactly one ReadingDesk relative import in consumer.")
    return code.replace(import_line, "    # ReadingDesk is supplied by the isolated harness.\n", 1)

def make_sidecar():
    records = []
    for i, (revision, asset_digest) in enumerate((
        ("revision", DIGEST),
        ("older-revision", "2" * 64),
        ("revision", DIGEST),
    ), 1):
        location = {
            "workspace": "workspace", "edition": "edition", "revision": revision,
            "kind": "logical_segment", "index": i,
            "asset_sha256": asset_digest, "text_sha256": DIGEST,
        }
        records.append({
            "id": f"{i:032x}", "label": f"Мітка {i}",
            "location": location, "created_at": STAMP, "updated_at": STAMP,
        })
    return json.dumps({
        "kind": "carr-reading-state", "version": 1,
        "positions": [], "bookmarks": records,
    }, ensure_ascii=False, separators=(",", ":")).encode("utf-8")

def build_consumer(reading_source, reading_tree, landmarks_source, landmarks_tree, *, patched, fault):
    read_code = extract_method(reading_source, reading_tree, "ReadingState", "_read")
    bookmarks_code = extract_method(reading_source, reading_tree, "ReadingState", "bookmarks")
    consumer_code = extract_function(landmarks_source, landmarks_tree, "available_bookmarks")
    original = "raw, identity = self._snapshot()\n"
    replacement = (
        "try:\n"
        "    raw, identity = self._snapshot()\n"
        "except Exception as read_error:\n"
        "    if cancelled():\n"
        "        raise InterruptedError('Reading-state operation was cancelled.') from read_error\n"
        "    raise\n"
    )
    if read_code.count(original) != 1:
        raise SystemExit("Expected exactly one _snapshot call in ReadingState._read.")
    executable_read = read_code.replace(original, replacement, 1) if patched else read_code
    ns = {
        "Path": Path, "hashlib": hashlib, "json": json,
        "Bookmark": Bookmark, "ReadingLocation": ReadingLocation,
        "_check_cancelled": _check_cancelled, "_decode_bytes": _decode_v1_sidecar,
        "_check": _check_cancelled, "fault": fault,
    }
    class ReadingState:
        def __init__(self, root):
            self.root = Path(root)
            self.path = self.root / "reading-state.json"
        def _scope(self, workspace, edition):
            return workspace, edition
        def _snapshot(self):
            mode = fault.get("mode")
            if mode:
                fault["mode"] = None
                if fault.get("stop_on_error"):
                    fault["stop"] = True
                if mode == "oserror":
                    raise fault["exception"]
                if mode == "keyboardinterrupt":
                    raise fault["exception"]
                if mode == "systemexit":
                    raise fault["exception"]
            raw = self.path.read_bytes()
            return raw, hashlib.sha256(raw).hexdigest()
    ns["ReadingState"] = ReadingState
    exec("from pathlib import Path\n" + textwrap.dedent(executable_read), ns)
    exec("from pathlib import Path\n" + textwrap.dedent(bookmarks_code), ns)
    ReadingState._read = ns["_read"]
    ReadingState.bookmarks = ns["bookmarks"]
    class ReadingDesk:
        def __init__(self, library, workspace, edition, *, topic=None, revision=None, cancelled=lambda: False):
            self.revision = "revision"
            self.identity = SimpleNamespace(asset_sha256=DIGEST)
    ns["ReadingDesk"] = ReadingDesk
    exec(consumer_code, ns)
    return ns, ns["available_bookmarks"], {
        "read_method_sha256": hashlib.sha256(read_code.encode()).hexdigest(),
        "patched_read_method_sha256": hashlib.sha256(executable_read.encode()).hexdigest(),
        "bookmarks_method_sha256": hashlib.sha256(bookmarks_code.encode()).hexdigest(),
        "available_bookmarks_sha256": hashlib.sha256(consumer_code.encode()).hexdigest(),
    }

def run_case(discover, fault, root, *, case):
    path = root / "reading-state.json"
    old_hash = hashlib.sha256(path.read_bytes()).hexdigest()
    if case in ("stop-oserror", "no-stop-oserror"):
        error, mode = OSError("injected sidecar snapshot failure"), "oserror"
    elif case == "stop-keyboardinterrupt":
        error, mode = KeyboardInterrupt("injected process control"), "keyboardinterrupt"
    else:
        error, mode = SystemExit(23), "systemexit"
    fault.update({"mode": mode, "stop": False, "stop_on_error": case != "no-stop-oserror", "exception": error})
    observed = None
    try:
        discover(SimpleNamespace(root=root), "workspace", "edition", cancelled=lambda: fault["stop"])
    except BaseException as exc:
        observed = exc
    before_retry = {
        "observed_type": type(observed).__name__,
        "same_injected_exception": observed is error,
        "cause_is_injected_exception": getattr(observed, "__cause__", None) is error,
        "stop_set": fault["stop"],
        "sidecar_unchanged": hashlib.sha256(path.read_bytes()).hexdigest() == old_hash,
        "sidecar_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
    }
    fault.update({"mode": None, "stop": False})
    retry = discover(SimpleNamespace(root=root), "workspace", "edition", cancelled=lambda: fault["stop"])
    after_retry = {
        "bookmark_count": len(retry),
        "ordered_ids": [row["bookmark"].id for row in retry],
        "current_flags": [row["current_revision"] for row in retry],
        "sidecar_unchanged": hashlib.sha256(path.read_bytes()).hexdigest() == old_hash,
    }
    return {"case": case, "before_retry": before_retry, "after_retry": after_retry}

def validate(result, *, patched):
    case = result["case"]
    before, after = result["before_retry"], result["after_retry"]
    assert before["sidecar_unchanged"] and after["sidecar_unchanged"]
    assert after["bookmark_count"] == 3
    assert after["current_flags"] == [False, True, True]
    if case == "stop-oserror" and patched:
        assert before["observed_type"] == "InterruptedError"
        assert before["cause_is_injected_exception"]
    elif case == "stop-oserror" and not patched:
        assert before["observed_type"] == "OSError" and before["same_injected_exception"]
    elif case == "no-stop-oserror":
        assert before["observed_type"] == "OSError" and before["same_injected_exception"]
    elif case == "stop-keyboardinterrupt":
        assert before["observed_type"] == "KeyboardInterrupt" and before["same_injected_exception"]
    elif case == "stop-systemexit":
        assert before["observed_type"] == "SystemExit" and before["same_injected_exception"]

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--reading-state-source", required=True, type=Path)
    parser.add_argument("--book-landmarks-source", required=True, type=Path)
    args = parser.parse_args()
    reading_source, reading_tree = extract(args.reading_state_source, expected_blob=READING_STATE_BLOB)
    landmarks_source, landmarks_tree = extract(args.book_landmarks_source, expected_blob=BOOK_LANDMARKS_BLOB)
    cases = ("stop-oserror", "no-stop-oserror", "stop-keyboardinterrupt", "stop-systemexit")
    results = {"baseline": [], "patched_policy": []}
    identities = {}
    for patched, key in ((False, "baseline"), (True, "patched_policy")):
        for case in cases:
            with tempfile.TemporaryDirectory(prefix="res03-stop-sidecar-") as folder:
                root = Path(folder)
                (root / "reading-state.json").write_bytes(make_sidecar())
                fault = {}
                _, discover, identity = build_consumer(
                    reading_source, reading_tree, landmarks_source, landmarks_tree,
                    patched=patched, fault=fault
                )
                result = run_case(discover, fault, root, case=case)
                validate(result, patched=patched)
                results[key].append(result)
                identities = identity
    output = {
        "schema": "resonance-fragment-replay/1",
        "scope": "exact ReadingState._read/bookmarks and available_bookmarks consumer; injected _snapshot failure; saved v1 sidecar; minimal local v1 decoder",
        "source_heads": {"reading_state": READING_STATE_HEAD, "book_landmarks": BOOK_LANDMARKS_HEAD},
        "source_blobs": {"reading_state": READING_STATE_BLOB, "book_landmarks": BOOK_LANDMARKS_BLOB},
        "excerpt_sha256": identities,
        "environment": {"python": sys.version.split()[0], "platform": platform.platform()},
        "results": results,
        "proposed_in_memory_patch": (
            "try:\n"
            "    raw, identity = self._snapshot()\n"
            "except Exception as read_error:\n"
            "    if cancelled():\n"
            "        raise InterruptedError('Reading-state operation was cancelled.') from read_error\n"
            "    raise"
        ),
        "limitations": [
            "No full application import or repository pytest invocation.",
            "The snapshot I/O failure is deterministic fault injection; the retry reads the retained on-disk v1 JSON.",
            "The v1 decoder is a minimal local adapter on retry; the exact production _read/bookmarks and available_bookmarks code are AST-extracted.",
            "No Windows UI, NVDA, physical media, or capture acceptance is claimed.",
            "The fix is applied in memory only; no PR branch was mutated."
        ]
    }
    print(json.dumps(output, ensure_ascii=False, indent=2, sort_keys=True))

if __name__ == "__main__":
    main()
