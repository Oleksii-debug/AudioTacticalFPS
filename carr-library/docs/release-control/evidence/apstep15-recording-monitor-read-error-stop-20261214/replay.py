#!/usr/bin/env python3
"""Reproduce the late-Stop/PCM-read-error boundary in the exact #4169 source.

Run from a repository checkout that has this evidence script, passing a copy of
recording_monitor.py extracted from PR head a3a618f0:
  git show a3a618f0ff6db25f8c93ea827fb8269e0f694e04:carr-library/src/carr_library/audio/recording_monitor.py > /tmp/recording_monitor.py
  python -B carr-library/docs/release-control/evidence/apstep15-recording-monitor-read-error-stop-20261214/replay.py --source /tmp/recording_monitor.py

This is a standard-library fragment replay, not a full application or native
Windows capture test. It AST-extracts the exact production _capture_header and
RecordingMonitorTap definitions and refuses any source blob other than the
recorded immutable Git blob. The proposed fix is applied only in memory.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
import platform
import stat
import struct
import sys
import tempfile
import wave
from pathlib import Path

SOURCE_HEAD = "a3a618f0ff6db25f8c93ea827fb8269e0f694e04"
SOURCE_BLOB_SHA = "00316eeb9a3e4123012a6426806d1c377a4ed2ed"
BUFFER_MS, BUFFER_COUNT = 50, 4
MAX_HEADER_BYTES, MAX_HEADER_CHUNKS = 65536, 128

class AudioError(RuntimeError):
    pass

class AudioCancelled(AudioError):
    pass

def git_blob_sha(data: bytes) -> str:
    header = b"blob " + str(len(data)).encode("ascii") + b"\0"
    return hashlib.sha1(header + data).hexdigest()

def regular(path: Path):
    info = Path(path).lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError("Expected one private regular file.")
    return info

def open_json_file(path):
    return open(path, "rb")

def load_tap(source_path: Path, *, patched: bool):
    raw = source_path.read_bytes()
    actual_blob = git_blob_sha(raw)
    if actual_blob != SOURCE_BLOB_SHA:
        raise SystemExit(f"source blob mismatch: expected {SOURCE_BLOB_SHA}, got {actual_blob}")
    source = raw.decode("utf-8")
    tree = ast.parse(source)
    header_node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "_capture_header")
    tap_node = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "RecordingMonitorTap")
    header_code = ast.get_source_segment(source, header_node)
    tap_code = ast.get_source_segment(source, tap_node)
    if not header_code or not tap_code:
        raise SystemExit("Could not extract exact production source fragments.")
    original_line = "            data = self.stream.read(count * width)\n"
    fixed_lines = (
        "            try:\n"
        "                data = self.stream.read(count * width)\n"
        "            except Exception as read_error:\n"
        "                if cancelled():\n"
        "                    raise AudioCancelled('Monitoring cancelled.') from read_error\n"
        "                raise\n"
    )
    if tap_code.count(original_line) != 1:
        raise SystemExit("Expected exactly one PCM read boundary in RecordingMonitorTap.")
    executable_tap = tap_code.replace(original_line, fixed_lines, 1) if patched else tap_code
    namespace = {
        "Path": Path, "os": os, "stat": stat, "struct": struct,
        "AudioError": AudioError, "AudioCancelled": AudioCancelled,
        "_BUFFER_MS": BUFFER_MS, "_BUFFER_COUNT": BUFFER_COUNT,
        "_MAX_HEADER_BYTES": MAX_HEADER_BYTES, "_MAX_HEADER_CHUNKS": MAX_HEADER_CHUNKS,
        "regular": regular, "_open_json_file": open_json_file,
    }
    exec(header_code, namespace)
    exec(executable_tap, namespace)
    return namespace, namespace["RecordingMonitorTap"], {
        "source_blob_sha": actual_blob,
        "header_excerpt_sha256": hashlib.sha256(header_code.encode()).hexdigest(),
        "tap_excerpt_sha256": hashlib.sha256(tap_code.encode()).hexdigest(),
        "patched_tap_excerpt_sha256": hashlib.sha256(executable_tap.encode()).hexdigest(),
    }

class Sink:
    def __init__(self):
        self.blocks = []
    def submit(self, data: bytes) -> bool:
        self.blocks.append(data)
        return True

class InjectedReader:
    def __init__(self, raw, payload_size, state, error, stop_on_read):
        self.raw, self.payload_size = raw, payload_size
        self.state, self.error, self.stop_on_read = state, error, stop_on_read
    def __getattr__(self, name):
        return getattr(self.raw, name)
    def read(self, size):
        if size == self.payload_size:
            if self.stop_on_read:
                self.state["stop"] = True
            raise self.error
        return self.raw.read(size)
    def close(self):
        return self.raw.close()

def write_saved_wav(path: Path, frames: int, channels: int) -> bytes:
    payload = bytes((0x11, 0x22)) * frames * channels
    with wave.open(str(path), "wb") as writer:
        writer.setparams((channels, 2, 24000, 0, "NONE", "PCM"))
        writer.writeframes(payload)
    return payload

def run_case(namespace, tap_type, channels: int, case: str):
    with tempfile.TemporaryDirectory(prefix="res04-stop-read-") as folder:
        path = Path(folder) / "saved-original.wav"
        payload = write_saved_wav(path, 100, channels)
        original = path.read_bytes()
        original_sha = hashlib.sha256(original).hexdigest()
        state = {"stop": False}
        if case in ("stop-oserror", "no-stop-oserror"):
            injected = OSError("injected PCM read failure")
        elif case == "stop-keyboardinterrupt":
            injected = KeyboardInterrupt("injected process control")
        elif case == "stop-systemexit":
            injected = SystemExit(23)
        else:
            raise AssertionError(case)
        stop_on_read = case != "no-stop-oserror"

        def injected_open(p):
            return InjectedReader(open(p, "rb"), len(payload), state, injected, stop_on_read)

        namespace["_open_json_file"] = injected_open
        sink = Sink()
        tap = tap_type(path, 24000, channels, 24000, sink)
        observed = None
        try:
            tap.poll(cancelled=lambda: state["stop"])
        except BaseException as error:
            observed = error
        before_retry = {
            "observed_type": type(observed).__name__,
            "same_injected_exception": observed is injected,
            "cause_is_injected_exception": getattr(observed, "__cause__", None) is injected,
            "stop_set_during_read": state["stop"],
            "submitted_blocks_before_retry": len(sink.blocks),
            "counters_before_retry": [tap.position, tap.submitted_frames, tap.dropped_frames],
            "source_sha256_before_retry": hashlib.sha256(path.read_bytes()).hexdigest(),
            "source_unchanged_before_retry": hashlib.sha256(path.read_bytes()).hexdigest() == original_sha,
        }
        tap.close()

        namespace["_open_json_file"] = open_json_file
        retry = tap_type(path, 24000, channels, 24000, sink)
        retry.poll()
        retry.close()
        after_retry = {
            "retry_submitted_exact_payload_once": sink.blocks == [payload],
            "retry_counters": [retry.position, retry.submitted_frames, retry.dropped_frames],
            "source_sha256_after_retry": hashlib.sha256(path.read_bytes()).hexdigest(),
            "source_unchanged_after_retry": hashlib.sha256(path.read_bytes()).hexdigest() == original_sha,
        }
        return {"case": case, "channels": channels, "before_retry": before_retry, "after_retry": after_retry}

def validate_case(result, *, patched: bool):
    case = result["case"]
    before, after = result["before_retry"], result["after_retry"]
    assert before["submitted_blocks_before_retry"] == 0
    assert before["counters_before_retry"] == [0, 0, 0]
    assert before["source_unchanged_before_retry"]
    assert after["retry_submitted_exact_payload_once"]
    assert after["retry_counters"] == [100, 100, 0]
    assert after["source_unchanged_after_retry"]
    if case == "stop-oserror" and patched:
        assert before["observed_type"] == "AudioCancelled"
        assert not before["same_injected_exception"]
        assert before["cause_is_injected_exception"]
    elif case == "stop-oserror" and not patched:
        assert before["observed_type"] == "OSError"
        assert before["same_injected_exception"]
    elif case == "no-stop-oserror":
        assert before["observed_type"] == "OSError"
        assert before["same_injected_exception"]
    elif case == "stop-keyboardinterrupt":
        assert before["observed_type"] == "KeyboardInterrupt"
        assert before["same_injected_exception"]
    elif case == "stop-systemexit":
        assert before["observed_type"] == "SystemExit"
        assert before["same_injected_exception"]

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", required=True, type=Path)
    args = parser.parse_args()
    namespace, baseline_tap, identity = load_tap(args.source, patched=False)
    fixed_namespace, fixed_tap, fixed_identity = load_tap(args.source, patched=True)
    cases = ("stop-oserror", "no-stop-oserror", "stop-keyboardinterrupt", "stop-systemexit")
    baseline = []
    fixed = []
    for channels in (1, 2):
        for case in cases:
            result = run_case(namespace, baseline_tap, channels, case)
            validate_case(result, patched=False)
            baseline.append(result)
            result = run_case(fixed_namespace, fixed_tap, channels, case)
            validate_case(result, patched=True)
            fixed.append(result)
    output = {
        "schema": "resonance-fragment-replay/1",
        "scope": "exact RecordingMonitorTap and _capture_header fragments; local regular/open adapters; real temporary RIFF/PCM files",
        "source_head": SOURCE_HEAD,
        "source_path": str(args.source),
        "source_identity": identity,
        "fixed_identity": fixed_identity,
        "environment": {"python": sys.version.split()[0], "platform": platform.platform()},
        "proposed_in_memory_patch": (
            "try:\\n"
            "    data = self.stream.read(count * width)\\n"
            "except Exception as read_error:\\n"
            "    if cancelled():\\n"
            "        raise AudioCancelled('Monitoring cancelled.') from read_error\\n"
            "    raise"
        ),
        "baseline": baseline,
        "patched_policy": fixed,
        "limitations": [
            "No full application import or repository pytest invocation.",
            "No Windows WinMM/DirectShow device, installed package, NVDA, or physical listening claim.",
            "The fix is evaluated in memory only; no PR branch was mutated."
        ],
    }
    print(json.dumps(output, ensure_ascii=False, indent=2, sort_keys=True))

if __name__ == "__main__":
    main()
