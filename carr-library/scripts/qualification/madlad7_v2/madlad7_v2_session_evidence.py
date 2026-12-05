"""MADLAD7 v2 exact installed wire, CT2 score and owned-process evidence.

Replays original retained values through the pinned pure core without loading
a model, invoking inference, repairing text or changing the application.
Complete original logs and actual parent Job settlement remain separate proof.
"""
from __future__ import annotations
import ctypes
from ctypes import wintypes
import hashlib
import http.client
import json
import math
import os
import types
from pathlib import Path
import re
import stat

GEOMETRY_BLOB = "87c51b0af5e7844f04bd6a0d5db1714125b2b763"
GEOMETRY_SHA256 = "5c2ec4dc58b32badf31847969f356f09bd65febc6eb73ef38281db52b2e77e56"
LIVE_LIMIT = 36 * 1024**2
TRACE_LIMIT = 32 * 1024**2
HOST, PORT = "127.0.0.1", 18093
CORE_SHA256 = "ced48052532214f63c62468261cd9dd0ebd64b62038fecb74ead1feb094fb508"
RECIPE_SHA256 = "9b87f6a61af2d572090c4f58a5035e72f5c4b054aef8afbd7e39d8a216352efb"
APP = "016373a0dbb7270d5f2da8ba45112a91b4d784fa"
APP_TREE = "a3f2de3c828f153484be9fb28efb37d6c1051203"
WHEEL_BYTES = 2737463
WHEEL_SHA256 = "24099299ef97b68aef58129c2f2faab49bb934a9a0e2805cdaba1b6d3a556b46"
MODEL = {"repository": "Nextcloud-AI/madlad400-7b-mt-bt-ct2-int8_float32",
         "revision": "3a41f00d28a9018ca7106a47c5bb789f1b237718",
         "bytes": 8312279065,
         "sha256": "028675a47ec8a287161d24c01a62796595124d48e9972eacba4b08150ef09ba5"}
RUNTIME = {"ctranslate2": "4.9.1", "sentencepiece": "0.2.3",
           "device": "cpu", "compute_type": "int8_float32",
           "intra_threads": 2, "inter_threads": 1}


def require(value, message):
    if not value:
        raise AssertionError(message)


def decode(raw):
    def unique(pairs):
        value = {}
        for key, item in pairs:
            require(key not in value, "Ambiguous evidence JSON.")
            value[key] = item
        return value
    return json.loads(raw.decode("utf-8", errors="strict"), object_pairs_hook=unique,
        parse_constant=lambda value: (_ for _ in ()).throw(ValueError("Nonfinite evidence JSON.")))


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def ordinary_bytes(path, *, maximum=16 * 1024**2, system=False):
    path = Path(path)
    before = path.lstat()
    require(stat.S_ISREG(before.st_mode) and not path.is_symlink()
            and not getattr(before, "st_file_attributes", 0) & 0x400
            and (system or before.st_nlink == 1)
            and 0 < before.st_size <= maximum, "Evidence input is not a bounded ordinary file.")
    stamp = lambda item: (item.st_dev, item.st_ino, item.st_size, item.st_mtime_ns)
    with path.open("rb") as stream:
        require(stamp(os.fstat(stream.fileno())) == stamp(before), "Evidence input changed before reading.")
        raw = stream.read(maximum + 1)
        require(len(raw) == before.st_size and stamp(os.fstat(stream.fileno())) == stamp(before)
                and stamp(path.lstat()) == stamp(before), "Evidence input changed during reading.")
    return raw


def geometry(path):
    # Retain the original authored93 source authority byte-exact. Its historical
    # Gemma4 model label/six-call native count are not current runtime identity.
    # Current sentence/generation/scoring counts are derived and checked independently below.
    raw = ordinary_bytes(path)
    require(sha(raw) == GEOMETRY_SHA256
            and hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest() == GEOMETRY_BLOB,
            "The independently source-derived complete request inventory changed.")
    value = decode(raw)
    require(value["status"] == "SOURCE_DERIVED_FROM_PINNED_APPLICATION_ONLY"
            and value["model"] == "gemma4-12b-qat-q4_0-29d0977-translation-v1"
            and value["source_cause"]["all_directions"] ==
                {"translatable_sections": 80, "required_posts": 93,
                 "one_discovery_get": 1, "required_wire_records": 94}
            and value["source_cause"]["native"] ==
                {"startup_calls": 6, "calls_per_translation": 3, "total_calls": 285}
            and len(value["all_expected_ordered_requests"]) == 93,
            "The complete original source geometry is missing.")
    for index, row in enumerate(value["all_expected_ordered_requests"], 2):
        require(row["index"] == index and row["characters"] == len(row["q"])
                and 0 < row["characters"] <= 1000 and row["q"].strip()
                and row["source_sha256"] == sha(row["q"].encode("utf-8")),
                "The frozen original source request changed.")
    return value


def fixture_identity(probe, original):
    """Check the original authored inputs before any actual model request."""
    require(len(probe.quality.CASES) == 32, "The complete frozen authored corpus is required.")
    for row in original["directions"]:
        source = row["direction"].split("-")[0]
        note = probe.FIXTURES[source][0] + "\n" + probe.quality.render_cases(source)
        long_text = probe.FIXTURES[source][1]
        require(len(note) == row["note_characters"] and sha(note.encode("utf-8")) == row["note_sha256"]
                and len(long_text) == row["long_characters"]
                and sha(long_text.encode("utf-8")) == row["long_sha256"],
                "An original corpus, long source or note byte changed.")
    return {"source_geometry_blob": GEOMETRY_BLOB, "source_geometry_sha256": GEOMETRY_SHA256,
            "directions": 2, "quality_cases": 64, "long_sources": 2,
            "expected_posts": 93, "expected_wire_records": 94}


def read_live(info):
    require(type(info.get("nonce")) is str and re.fullmatch("[0-9a-f]{32}", info["nonce"])
            and info.get("endpoint") == "http://127.0.0.1:18093",
            "Use only the observed owned bridge identity.")
    connection = http.client.HTTPConnection(HOST, PORT, timeout=15)
    try:
        connection.request("GET", "/diagnostics/" + info["nonce"],
                           headers={"Accept": "application/json", "Connection": "close"})
        response = connection.getresponse()
        require(response.status == 200
                and response.getheader("Content-Encoding") in (None, "identity")
                and response.getheader("Content-Type", "").split(";", 1)[0] == "application/json",
                "The owned live diagnostic response is not complete JSON.")
        raw = response.read(LIVE_LIMIT + 1)
        require(0 < len(raw) <= LIVE_LIMIT, "The owned live trace exceeds its bound.")
        value = decode(raw)
        require(type(value) is dict, "The owned live trace is not an object.")
        return raw, value
    finally:
        connection.close()


def encoded(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False).encode("utf-8")


def health_identity(info, core):
    require(type(info) is dict and type(info.get("nonce")) is str
            and re.fullmatch("[0-9a-f]{32}", info["nonce"])
            and type(info.get("manifest_sha256")) is str
            and re.fullmatch("[0-9a-f]{64}", info["manifest_sha256"])
            and type(info.get("pid")) is int and 0 < info["pid"] <= 0xffffffff
            and info.get("endpoint") == "http://127.0.0.1:18093"
            and info.get("model_label") == core.MODEL_ALIAS
            and info.get("engine") == core.ENGINE and info.get("protocol") == core.PROTOCOL
            and info.get("profile_id") == core.PROFILE_ID
            and info.get("profile_name") == core.PROFILE_NAME
            and info.get("core_sha256") == CORE_SHA256
            and info.get("recipe_sha256") == RECIPE_SHA256,
            "The exact installed MADLAD7 v2 readiness identity differs.")
    return {"schema": "resonance-madlad7-owner/2", "nonce": info["nonce"],
            "manifest_sha256": info["manifest_sha256"], "revision": core.MODEL_ALIAS,
            "engine": core.ENGINE, "protocol": core.PROTOCOL,
            "profile_id": core.PROFILE_ID, "core_sha256": CORE_SHA256,
            "recipe_sha256": RECIPE_SHA256, "port": PORT, "pid": info["pid"]}


def check_live(value, info, core, *, completed):
    expected = health_identity(info, core)
    require(type(value) is dict and set(value) == {
                "schema", "health", "model", "runtime", "runtime_admission",
                "startup_admission", "normal_runtime_after_audit",
                "normal_source_after_audit", "terminal_error_type",
                "forced_process_exit", "native_active_at_forced_exit",
                "parent_job_settlement", "trace"}
            and value["schema"] == "resonance-madlad7-native-diagnostics/2"
            and value["health"] == expected and value["model"] == MODEL
            and value["runtime"] == RUNTIME and value["startup_admission"] == "PASS"
            and value["normal_runtime_after_audit"] is False
            and value["normal_source_after_audit"] is False
            and value["forced_process_exit"] is False
            and value["terminal_error_type"] is None
            and value["native_active_at_forced_exit"] is None
            and value["parent_job_settlement"] == "CALLER_REQUIRED",
            "The current live owner identity or lifecycle differs.")
    admitted = value["runtime_admission"]
    require(type(admitted) is dict
            and admitted.get("schema") == "resonance-madlad7-owner-admitted-runtime/2"
            and admitted.get("admission") == "PASS"
            and admitted.get("manifest_sha256") == info["manifest_sha256"]
            and admitted.get("model") == MODEL and admitted.get("runtime") == RUNTIME
            and all(admitted.get(key) == item for key, item in {
                "engine": core.ENGINE, "protocol": core.PROTOCOL,
                "profile_id": core.PROFILE_ID, "profile_name": core.PROFILE_NAME,
                "model_alias": core.MODEL_ALIAS, "port": PORT,
                "core_sha256": CORE_SHA256, "recipe_sha256": RECIPE_SHA256}.items()),
            "The installed runtime admission has another model or recipe.")
    python = admitted.get("python")
    active = admitted.get("actual_runtime_process")
    require(type(python) is dict and python.get("version_info") == [3, 11, 18]
            and python.get("application_commit") == APP
            and python.get("application_tree") == APP_TREE
            and type(python.get("application_wheel")) is dict
            and python["application_wheel"].get("bytes") == WHEEL_BYTES
            and python["application_wheel"].get("sha256") == WHEEL_SHA256
            and type(active) is dict
            and active.get("mode") == "DIRECT_CORE_BASE_ISOLATED_NO_SITE"
            and active.get("executable") == python.get("base_executable")
            and active.get("isolated") is True and active.get("no_site") is True
            and active.get("dont_write_bytecode") is True,
            "The live bridge does not use the current admitted direct CORE.")
    tape = value["trace"]
    require(type(tape) is dict and set(tape) == {
                "total_records", "retained_records", "dropped_records", "retained_bytes",
                "event_limit", "record_limit", "byte_limit", "records"}
            and all(type(tape[key]) is int for key in
                    ("total_records", "retained_records", "dropped_records", "retained_bytes",
                     "event_limit", "record_limit", "byte_limit"))
            and tape["event_limit"] == 1024**2 and tape["record_limit"] == 16384
            and tape["byte_limit"] == TRACE_LIMIT and tape["dropped_records"] == 0
            and type(tape["records"]) is list
            and tape["total_records"] == tape["retained_records"] == len(tape["records"])
            and 0 <= len(tape["records"]) <= 16384
            and 0 <= tape["retained_bytes"] <= TRACE_LIMIT
            and (bool(tape["records"]) if completed else not tape["records"]),
            "The complete bounded CT2 trace is missing, truncated or premature.")
    total = 0
    for index, row in enumerate(tape["records"], 1):
        require(type(row) is dict and set(row) == {"sequence", "event"}
                and type(row["sequence"]) is int and row["sequence"] == index
                and type(row["event"]) is dict, "A native trace sequence is ambiguous.")
        raw = encoded(row)
        require(0 < len(raw) <= 1024**2, "A native trace event exceeds its original bound.")
        total += len(raw)
    require(total == tape["retained_bytes"], "The native trace byte accounting differs.")
    return tape["records"]


class _Replay:
    """Finite recorded values only; this class cannot load or invoke a model."""
    def __init__(self, rows):
        self.rows, self.cursor = rows, 0
        self.request = 0
        self.generation, self.scoring = 0, 0
        self.seconds = []
        self.selections = []

    def take(self, phase, *, backend=True):
        require(self.cursor < len(self.rows), "The exact native trace ended early.")
        row = self.rows[self.cursor]
        self.cursor += 1
        event = row["event"]
        if backend:
            require(set(event) == {"request", "backend_event"}
                    and type(event["request"]) is int and event["request"] == self.request
                    and type(event["backend_event"]) is dict,
                    "A native event escaped its original HTTP request.")
            event = event["backend_event"]
        require(event.get("phase") == phase, "A native operation was repeated, reordered or omitted.")
        return event, row["sequence"]

    def duration(self, event):
        elapsed = event["elapsed_seconds"]
        require(type(elapsed) in (int, float) and math.isfinite(elapsed)
                and 0 <= elapsed < 570, "An accepted native operation exceeded its deadline.")
        self.seconds.append(elapsed)

    def piece_to_id(self, piece):
        return {"<2en>": 38, "<2uk>": 148}.get(piece, 0)

    def unk_id(self):
        return 0

    def encode(self, source, *, out_type):
        event, _ = self.take("encode_returned")
        require(out_type is str and set(event) ==
                {"phase", "source", "source_sha256", "out_type", "pieces"}
                and event["source"] == source
                and event["source_sha256"] == sha(source.encode("utf-8"))
                and event["out_type"] == "str" and type(event["pieces"]) is list
                and all(type(piece) is str for piece in event["pieces"]),
                "The stock whole-source tokenizer observation differs.")
        # encoded_source appends EOS; the original retained observation stays unchanged.
        return list(event["pieces"])

    def decode(self, pieces):
        event, _ = self.take("decode_returned")
        require(set(event) == {"phase", "pieces", "text", "text_sha256"}
                and event["pieces"] == list(pieces) and type(event["text"]) is str
                and event["text_sha256"] == sha(event["text"].encode("utf-8")),
                "An untouched candidate decode differs from the original pieces.")
        return event["text"]

    def translate_batch(self, sources, **kwargs):
        self.generation += 1
        event, _ = self.take("translate_batch_begin")
        require(encoded(event) == encoded({"phase": "translate_batch_begin", "segment": self.generation,
                          "sources": sources, "kwargs": kwargs}),
                "The actual generation framing or fixed beam recipe differs.")
        event, _ = self.take("translate_batch_returned")
        require(set(event) == {"phase", "segment", "hypotheses", "scores", "elapsed_seconds"}
                and type(event["segment"]) is int and event["segment"] == self.generation
                and type(event["hypotheses"]) is list and len(event["hypotheses"]) == 1
                and type(event["scores"]) is list and len(event["scores"]) == 1,
                "The complete actual native generation result is missing.")
        self.duration(event)
        return [types.SimpleNamespace(hypotheses=event["hypotheses"][0], scores=event["scores"][0])]

    def score_batch(self, sources, targets, **kwargs):
        self.scoring += 1
        event, _ = self.take("score_batch_begin")
        require(encoded(event) == encoded({"phase": "score_batch_begin", "segment": self.generation,
                          "score_call": self.scoring, "sources": sources,
                          "targets": targets, "kwargs": kwargs}),
                "The actual no-truncation scoring frame or fixed arguments differ.")
        event, _ = self.take("score_batch_returned")
        require(set(event) == {"phase", "segment", "score_call", "results", "elapsed_seconds"}
                and type(event["segment"]) is int and event["segment"] == self.generation
                and type(event["score_call"]) is int and event["score_call"] == self.scoring
                and type(event["results"]) is list and len(event["results"]) == 1
                and type(event["results"][0]) is dict
                and set(event["results"][0]) == {"tokens", "log_probs"},
                "The complete actual per-token scoring result is missing.")
        self.duration(event)
        return [types.SimpleNamespace(**event["results"][0])]

    def selection(self, computed):
        observed, sequence = self.take("candidate_selection")
        require(encoded(observed) == encoded(computed), "The fixed four-candidate ranking or selected original changed.")
        selected = computed["selected_index"]
        self.selections.append({"sequence": sequence, "selected_index": selected,
            "source_sha256": sha(computed["source"].encode("utf-8")),
            "candidate_observation_sha256": sha(encoded(computed)),
            "selected_output_sha256": sha(computed["candidates"][selected]["text"].encode("utf-8"))})

    def translation(self, core, request, index):
        self.request, self.generation, self.scoring = index, 0, 0
        self.seconds, self.selections = [], []
        q, source, target = core.request(encoded(request))
        require(len(q) <= 1000, "The installed outer source limit changed.")
        before = self.cursor
        event, _ = self.take("request_begin", backend=False)
        require(encoded(event) == encoded({"phase": "request_begin", "request": index, "q": q,
                          "source": source, "target": target, "format": "text",
                          "source_sha256": sha(q.encode("utf-8")), "deadline_seconds": 570}),
                "The original bridge source or fixed deadline differs.")
        translated, source_tokens, output_tokens = core.infer(
            self, self, q, source, target, observe=self.selection)
        units = sum(not literal for literal, _ in core.segments(q))
        require(self.generation == units and self.scoring == 8 * units
                and len(self.selections) == units,
                "The complete general sentence inventory or all four dual scores are missing.")
        event, _ = self.take("request_returned", backend=False)
        require(encoded(event) == encoded({"phase": "request_returned", "request": index,
                          "translatedText": translated,
                          "derivative_sha256": sha(translated.encode("utf-8")),
                          "generation_calls": units, "score_calls": 8 * units,
                          "source_tokens": source_tokens, "selected_output_tokens": output_tokens}),
                "The actual returned string differs from the unchanged selected candidates.")
        native_seconds = math.fsum(self.seconds)
        require(native_seconds < 570, "The accepted outer request exceeded its native time budget.")
        return translated, {"generation_calls": units, "score_calls": 8 * units,
            "source_tokens": source_tokens, "selected_output_tokens": output_tokens,
            "native_processing_seconds": native_seconds, "candidate_selections": list(self.selections),
            "native_sequences": [row["sequence"] for row in self.rows[before:self.cursor]]}


def verify_native_matrix(core, live, info, original, result, matrix, payload_manifest):
    """Replay all actual CT2 calls, four candidates, scores and93 raw responses."""
    rows = check_live(live, info, core, completed=True)
    manifest_raw = ordinary_bytes(payload_manifest, maximum=4 * 1024**2)
    require(sha(manifest_raw) == info["manifest_sha256"],
            "The persistent payload manifest differs from the owned runtime.")
    manifest = decode(manifest_raw)
    expected_files = dict(manifest["files"])
    expected_files["manifest.json"] = {"bytes": len(manifest_raw), "sha256": sha(manifest_raw)}
    require(manifest["schema"] == "resonance-madlad7-owner-runtime/2"
            and manifest["status"] == "PREPARED"
            and expected_files == live["runtime_admission"]["input_files"],
            "The full admitted persistent payload inventory changed.")
    replay = _Replay(rows)
    require(result["schema"] == "res09-madlad7-v2-installed-runtime-probe/1"
            and result["status"] == "APPLICATION_PATH_PASS" and result["application_commit"] == APP
            and result["protocol"] == core.PROTOCOL and result["model_label"] == core.MODEL_ALIAS
            and result["endpoint"] == "http://127.0.0.1:18093"
            and result["profile_id"] == core.PROFILE_ID and result["profile_name"] == core.PROFILE_NAME
            and type(result["profile_fingerprint"]) is str
            and re.fullmatch("[0-9a-f]{64}", result["profile_fingerprint"]),
            "The installed application used another profile or translation recipe.")
    wire = result["raw_wire"]
    require(len(wire) == 94 and wire[0]["method"] == "GET" and wire[0]["route"] == "/languages"
            and [row["index"] for row in wire] == list(range(1, 95))
            and all(row["method"] == "POST" and row["route"] == "/translate" for row in wire[1:]),
            "The complete source-derived generic wire inventory differs.")
    discovery = ordinary_bytes(matrix / "wire/response-1.json", maximum=1024**2)
    require(sha(discovery) == wire[0]["response_sha256"] and decode(discovery) == core.CATALOG,
            "The actual stock language discovery differs from the exact two supported directions.")
    bindings = []
    total_units = total_scores = 0
    for row, expected in zip(wire[1:], original["all_expected_ordered_requests"], strict=True):
        suffix = str(row["index"]) + ".json"
        request = ordinary_bytes(matrix / "wire" / ("request-" + suffix), maximum=1024**2)
        response = ordinary_bytes(matrix / "wire" / ("response-" + suffix), maximum=1024**2)
        body = decode(request)
        require(sha(request) == row["request_sha256"] and sha(response) == row["response_sha256"]
                and type(body) is dict and set(body) == {"q", "source", "target", "format"}
                and body["format"] == "text" and body["q"] == expected["q"]
                and body["source"] == expected["source"] and body["target"] == expected["target"]
                and row["source_sha256"] == expected["source_sha256"]
                and row["source"] == expected["source"] and row["target"] == expected["target"],
                "An actual generic request differs from its complete frozen source.")
        elapsed = row["elapsed_seconds"]
        require(type(elapsed) in (int, float) and math.isfinite(elapsed) and 0 <= elapsed < 600,
                "The installed successful POST exceeded the unchanged application deadline.")
        translated, bound = replay.translation(core, body, row["index"] - 1)
        require(decode(response) == {"translatedText": translated},
                "The stock generic response differs from exact untouched native candidates.")
        total_units += bound["generation_calls"]
        total_scores += bound["score_calls"]
        bindings.append({"wire_index": row["index"], "source_sha256": expected["source_sha256"],
                         "derivative_sha256": sha(translated.encode("utf-8")),
                         "http_elapsed_seconds": elapsed, **bound})
    for actual, expected in zip(result["directions"], original["directions"], strict=True):
        require(actual["direction"] == expected["direction"]
                and actual["posts"] == expected["posts"] == {"en-uk": 47, "uk-en": 46}[expected["direction"]]
                and actual["source_sha256"] == expected["source_sha256"]
                and actual["source_characters"] == expected["source_characters"],
                "A complete original direction or long-source geometry changed.")
    derived = sum(sum(not literal for literal, _ in core.segments(row["q"]))
                  for row in original["all_expected_ordered_requests"])
    require(replay.cursor == len(rows) and total_units == derived == 328
            and total_scores == 8 * derived == 2624,
            "The full CT2 transcript has an unexplained operation or source unit.")
    largest = max(row["generation_calls"] for row in bindings)
    return {"schema": "resonance-madlad7-v2-native-wire-binding/2", "status": "PASS",
            "source_geometry_blob": GEOMETRY_BLOB, "source_geometry_sha256": GEOMETRY_SHA256,
            "generic_wire_records": 94, "translation_posts": 93,
            "native_generation_calls": total_units, "native_score_calls": total_scores,
            "native_trace_records": len(rows), "generation_candidates": 4,
            "recipe": core.RECIPE, "core_sha256": CORE_SHA256, "recipe_sha256": RECIPE_SHA256,
            "raw_output_rewriting": False, "all_candidates_and_per_token_scores_preserved": True,
            "extra_inference_or_retry": False, "all_bindings": bindings,
            "largest_request_units": largest, "application_request_seconds": 600,
            "worker_request_seconds": 570,
            "maximum_http_seconds": max(row["http_elapsed_seconds"] for row in bindings),
            "maximum_largest_request_http_seconds": max(row["http_elapsed_seconds"] for row in bindings
                                                       if row["generation_calls"] == largest)}


def verify_shutdown(optional, shutdown, live, info, parent_proof):
    """Bind original after-audit bytes and independently observed Job settlement."""
    require(type(optional) is dict
            and optional.get("schema") == "resonance-madlad7-v2-optional-diagnostics/2"
            and optional.get("status") == "COMPLETE_JSON" and optional.get("complete") is True
            and type(optional.get("raw_utf8")) is str,
            "A complete original settled worker diagnostic is required.")
    raw = optional["raw_utf8"].encode("utf-8")
    require(0 < len(raw) <= LIVE_LIMIT and len(raw) == optional["bytes"]
            and sha(raw) == optional["sha256"] and decode(raw) == optional["report"],
            "The original settled worker bytes or parsed view changed.")
    final = optional["report"]
    require(final["health"] == live["health"] == shutdown["health"]
            and final["health"]["pid"] == info["pid"]
            and final["schema"] == live["schema"] and final["model"] == live["model"]
            and final["runtime"] == live["runtime"]
            and final["runtime_admission"] == live["runtime_admission"]
            and final["trace"] == live["trace"] and final["startup_admission"] == "PASS"
            and final["normal_runtime_after_audit"] is True
            and final["normal_source_after_audit"] is True
            and final["terminal_error_type"] is None and final["forced_process_exit"] is False
            and final["native_active_at_forced_exit"] is None,
            "A normal settled after-audit cannot be inferred from a forced or changed trace.")
    context = optional["runtime_context"]
    require(context["status"] == "RETAINED_ORIGINAL_BYTES"
            and set(context["files"]) == set(context["parsed"]) ==
                {"capacity-before.json", "runtime-admission.json", "runtime-after.json"},
            "The complete successful original runtime context is missing.")
    for name, row in context["files"].items():
        body = row["raw_utf8"].encode("utf-8")
        limit = 64 * 1024 if name == "capacity-before.json" else 16 * 1024**2
        require(0 < len(body) <= limit and len(body) == row["bytes"]
                and sha(body) == row["sha256"] and decode(body) == context["parsed"][name],
                "An original runtime context file differs from its retained bytes.")
    admitted = context["parsed"]["runtime-admission.json"]
    after = context["parsed"]["runtime-after.json"]
    require(admitted == live["runtime_admission"]
            and after["schema"] == "resonance-madlad7-owner-runtime-after/2"
            and after["status"] == "PASS_INPUTS_AND_NATIVE_IDLE"
            and after["session_returned"] is True and after["session_error_type"] is None
            and after["manifest_sha256"] == info["manifest_sha256"]
            and after["files"] == admitted["input_files"]
            and after["held_input_after_audit"] is True and after["model_unloaded"] is True
            and after["native_pending_before_unload"] == {"queued": 0, "active": 0},
            "The exact idle model unload and whole held-input after-audit are incomplete.")
    require(shutdown["stdin_lease_closed"] is True
            and shutdown["idle_wait_limit_seconds"] == 300
            and shutdown["graceful_child_exit"] is True
            and shutdown["exit_code_before_family_stop"] == 0
            and shutdown["forced_family_stop_required"] is False
            and shutdown["owned_family_stopped"] is True
            and shutdown["output_readers_settled"] is True
            and parent_proof["native_pid"] == info["pid"]
            and parent_proof["exact_native_handle_signaled"] is True
            and parent_proof["stock_family_quiescent"] is True
            and parent_proof["job_handle_closed"] is True
            and parent_proof["captured_member_handles_empty"] is True
            and parent_proof["stock_owner_returncode"] == 0,
            "The original owned process or exact parent Job has not settled normally.")
    return {"status": "PASS_NORMAL_UNLOAD_AND_PARENT_SETTLEMENT",
            "original_sink": {"bytes": len(raw), "sha256": sha(raw)},
            "runtime_context_files": {name: {key: row[key] for key in ("bytes", "sha256")}
                                      for name, row in context["files"].items()},
            "all_native_trace_records_unchanged": True, "model_unloaded": True,
            "complete_held_payload_after_audit": True, "parent_job_settlement": parent_proof}


def windows_api():
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    signatures = {
        "OpenProcess": ([wintypes.DWORD, wintypes.BOOL, wintypes.DWORD], wintypes.HANDLE),
        "CloseHandle": ([wintypes.HANDLE], wintypes.BOOL),
        "IsProcessInJob": ([wintypes.HANDLE, wintypes.HANDLE, ctypes.POINTER(wintypes.BOOL)], wintypes.BOOL),
        "WaitForSingleObject": ([wintypes.HANDLE, wintypes.DWORD], wintypes.DWORD),
        "QueryFullProcessImageNameW": ([wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                        ctypes.POINTER(wintypes.DWORD)], wintypes.BOOL),
        "K32EnumProcessModulesEx": ([wintypes.HANDLE, ctypes.POINTER(wintypes.HMODULE), wintypes.DWORD,
                                    ctypes.POINTER(wintypes.DWORD), wintypes.DWORD], wintypes.BOOL),
        "K32GetModuleFileNameExW": ([wintypes.HANDLE, wintypes.HMODULE, wintypes.LPWSTR,
                                    wintypes.DWORD], wintypes.DWORD),
        "GetSystemDirectoryW": ([wintypes.LPWSTR, wintypes.UINT], wintypes.UINT),
    }
    for name, (arguments, result) in signatures.items():
        function = getattr(kernel, name)
        function.argtypes, function.restype = arguments, result
    return kernel


QUALIFIED_FULL_SETUP = {
    "manifest_bytes": 552748,
    "manifest_sha256": "57bb7b758f45604091d0b84617da96ae2fbed9f69dd86e0c94f2e2d01d9a0e0d",
    "payload_files": 4418,
    "application_commit": "016373a0dbb7270d5f2da8ba45112a91b4d784fa",
    "application_tree": "a3f2de3c828f153484be9fb28efb37d6c1051203",
    "wheel_relative": "wheelhouse/universal_research_library-0.2.0.dev3-py3-none-any.whl",
    "wheel_bytes": 2737463,
    "wheel_sha256": "24099299ef97b68aef58129c2f2faab49bb934a9a0e2805cdaba1b6d3a556b46"
}
FULL_SETUP_FLAGS = ("bundled_python", "bundled_ocr", "bundled_model", "bundled_launcher",
                    "bundled_native_runtime", "bundled_audio_runtime")


def installed_bundle_profile(raw, manifest):
    """Admit the original CORE predicate or this one complete qualified Setup."""
    require(type(raw) is bytes and type(manifest) is dict,
            "The installed bundle profile requires its original manifest bytes.")
    expected = QUALIFIED_FULL_SETUP
    if (len(raw) == expected["manifest_bytes"]
            and hashlib.sha256(raw).hexdigest() == expected["manifest_sha256"]):
        require(type(manifest.get("schema")) is int and manifest["schema"] == 1
                and manifest.get("source_commit") == expected["application_commit"]
                and manifest.get("source_tree") == expected["application_tree"]
                and manifest.get("target") == "Windows x64 / CPython 3.11"
                and all(manifest.get(name) is True for name in FULL_SETUP_FLAGS)
                and type(manifest.get("files")) is dict
                and len(manifest["files"]) == expected["payload_files"]
                and manifest["files"].get(expected["wheel_relative"]) == expected["wheel_sha256"],
                "The exact qualified full Setup profile changed.")
        return "QUALIFIED_FULL_SETUP55"
    require(manifest.get("bundled_native_runtime") is True
            and manifest.get("bundled_model", False) is False,
            "Use the prepared CORE18 or the exact qualified full Setup55.")
    return "PREPARED_CORE18"


class NativeWitness:
    """Retain the exact in-process CT2 worker handle until its original Job settles."""
    def __init__(self, owner, native_pid, payload, admission, bundle, *, api=None):
        require(type(native_pid) is int and 0 < native_pid <= 0xffffffff
                and native_pid == owner.pid and owner.poll() is None
                and owner._job and native_pid in owner._process_ids(),
                "The CT2 worker PID is not the primary member of this exact owned Job.")
        self.owner, self.pid = owner, native_pid
        self.payload = Path(payload).resolve(strict=True)
        self.bundle = Path(bundle).resolve(strict=True)
        self.api = windows_api() if api is None else api
        self.handle = None
        raw = ordinary_bytes(self.payload / "manifest.json", maximum=4 * 1024**2)
        manifest = decode(raw)
        require(sha(raw) == admission["manifest_sha256"]
                and manifest["schema"] == "resonance-madlad7-owner-runtime/2",
                "The retained worker uses another persistent payload manifest.")
        payload_files = dict(manifest["files"])
        payload_files["manifest.json"] = {"bytes": len(raw), "sha256": sha(raw)}
        require(payload_files == admission["input_files"],
                "The actual worker payload inventory differs from its manifest.")
        python = admission["python"]
        core_raw = ordinary_bytes(self.bundle / "bundle-manifest.json", maximum=4 * 1024**2)
        core_manifest = decode(core_raw)
        profile = installed_bundle_profile(core_raw, core_manifest)
        require(sha(core_raw) == python["bundle_manifest_sha256"]
                and Path(python["bundle_root"]).resolve(strict=True) == self.bundle
                and core_manifest["source_commit"] == python["application_commit"] == APP
                and core_manifest["source_tree"] == python["application_tree"] == APP_TREE
                and core_manifest["target"] == "Windows x64 / CPython 3.11"
                and core_manifest["bundled_python"] is True
                and core_manifest["bundled_native_runtime"] is True
                and python.get("bundle_profile") == profile
                and type(core_manifest["files"]) is dict,
                "The loaded native image authority differs from current sealed CORE.")
        sealed = {name: {"bytes": (self.bundle / name).lstat().st_size, "sha256": checksum}
                  for name, checksum in core_manifest["files"].items()
                  if name.startswith(("runtime/", "native-runtime/"))}
        require(sealed == python["sealed_runtime_files"]
                and "runtime/python.exe" in sealed
                and "native-runtime/bin/msvcp140.dll" in sealed
                and "native-runtime/bin/msvcp140_1.dll" in sealed,
                "The complete current CORE interpreter/native-provider map changed.")
        self.files, self.supplied = {}, {}
        for root, files, scope in ((self.payload, payload_files, "AUDITED_TARGET_SITE"),
                                   (self.bundle, sealed, "SEALED_INSTALLED_CORE")):
            for relative, row in files.items():
                path = root / relative
                require(path.is_relative_to(root) and ".." not in path.parts
                        and type(row) is dict and set(row) == {"bytes", "sha256"}
                        and type(row["bytes"]) is int and row["bytes"] >= 0
                        and type(row["sha256"]) is str and re.fullmatch("[0-9a-f]{64}", row["sha256"]),
                        "A native provider inventory is invalid.")
                key = str(path).casefold()
                require(key not in self.files, "The native provider paths are ambiguous.")
                self.files[key] = (path, row, scope, relative)
                if path.suffix.casefold() in (".dll", ".pyd", ".exe"):
                    self.supplied.setdefault(path.name.casefold(), set()).add(key)
        try:
            self.handle = self.api.OpenProcess(0x00100410, False, native_pid)
            require(self.handle, "Cannot retain the exact native process handle.")
            belongs = wintypes.BOOL()
            require(self.api.IsProcessInJob(self.handle, owner._job, ctypes.byref(belongs)) and belongs.value,
                    "The retained worker is not in the original owned Job.")
            require(self.api.WaitForSingleObject(self.handle, 0) == 0x102,
                    "The retained native process is not alive.")
            path = ctypes.create_unicode_buffer(32768)
            size = wintypes.DWORD(len(path))
            require(self.api.QueryFullProcessImageNameW(self.handle, 0, path, ctypes.byref(size))
                    and 0 < size.value < len(path), "Cannot identify the native executable.")
            self.executable = Path(path.value).resolve(strict=True)
            require(self.executable == self.bundle / "runtime/python.exe"
                    and self.executable == Path(python["base_executable"]).resolve(strict=True)
                    and Path(admission["actual_runtime_process"]["executable"]).resolve(strict=True) == self.executable,
                    "The exact owned worker does not execute the admitted direct base interpreter.")
            self._local_identity(self.executable)
            system = ctypes.create_unicode_buffer(32768)
            length = self.api.GetSystemDirectoryW(system, len(system))
            require(0 < length < len(system), "Cannot identify the Windows system directory.")
            self.system = Path(system.value).resolve(strict=True)
            require(self.system.is_absolute() and self.system.name.casefold() == "system32",
                    "The Windows system directory is not the native x64 directory.")
        except BaseException:
            self.close()
            raise

    def _local_identity(self, path):
        key = str(path).casefold()
        require(key in self.files, "An unlisted local native module was loaded.")
        declared, row, scope, relative = self.files[key]
        require(declared.resolve(strict=True) == path,
                "The native module does not resolve to its exact declared provider.")
        raw = ordinary_bytes(path, maximum=128 * 1024**2)
        require(row == {"bytes": len(raw), "sha256": sha(raw)},
                "A loaded module differs from its audited site or sealed CORE.")
        return {"path": str(path), "scope": scope, "relative": relative,
                "bytes": len(raw), "sha256": sha(raw)}

    def modules(self):
        require(self.handle and self.api.WaitForSingleObject(self.handle, 0) == 0x102,
                "The worker exited before its loaded-module observation.")
        buffer = (wintypes.HMODULE * 4096)()
        needed = wintypes.DWORD()
        require(self.api.K32EnumProcessModulesEx(self.handle, buffer, ctypes.sizeof(buffer),
                    ctypes.byref(needed), 3)
                and 0 < needed.value <= ctypes.sizeof(buffer)
                and needed.value % ctypes.sizeof(wintypes.HMODULE) == 0,
                "The actual native module inventory exceeds its bound.")
        result, seen = [], set()
        for handle in buffer[:needed.value // ctypes.sizeof(wintypes.HMODULE)]:
            name = ctypes.create_unicode_buffer(32768)
            length = self.api.K32GetModuleFileNameExW(self.handle, handle, name, len(name))
            require(0 < length < len(name), "Cannot identify an actual native module.")
            original = Path(name.value).absolute()
            path = original.resolve(strict=True)
            require(original == path, "A loaded native module traverses a linked provider.")
            key = str(path).casefold()
            require(key not in seen, "The native module inventory contains duplicate paths.")
            seen.add(key)
            providers = self.supplied.get(path.name.casefold())
            require(providers is None or key in providers,
                    "A packaged native basename was supplied from an unadmitted path.")
            if key in self.files:
                result.append(self._local_identity(path))
            else:
                require(path.is_relative_to(self.system),
                        "A host or foreign image substituted for an admitted dependency.")
                raw = ordinary_bytes(path, maximum=128 * 1024**2, system=True)
                result.append({"path": str(path), "scope": "WINDOWS_SYSTEM32",
                               "bytes": len(raw), "sha256": sha(raw)})
        require(any(row["path"] == str(self.executable) for row in result)
                and any(row["scope"] == "AUDITED_TARGET_SITE"
                        and Path(row["path"]).name.casefold().startswith("_ext.") for row in result)
                and any(row["scope"] == "AUDITED_TARGET_SITE"
                        and "_sentencepiece" in Path(row["path"]).name.casefold() for row in result)
                and self.api.WaitForSingleObject(self.handle, 0) == 0x102,
                "The primary worker, CT2 or SentencePiece image disappeared.")
        return {"pid": self.pid, "same_private_job": True, "native_is_owned_worker": True,
                "module_count": len(result), "modules": result,
                "host_visual_studio_dependency": False}

    def settlement(self):
        require(self.handle and self.api.WaitForSingleObject(self.handle, 0) == 0,
                "The exact native worker has not become signaled.")
        require(getattr(self.owner, "_carr_family_quiescent", False) is True
                and self.owner._job is None and not self.owner._members
                and not self.owner._verified_members and self.owner.returncode is not None
                and self.owner._process.hProcess is None and self.owner._process.hThread is None,
                "The stock owner has not closed its complete Job and process handles.")
        return {"native_pid": self.pid, "exact_native_handle_signaled": True,
                "stock_family_quiescent": True, "job_handle_closed": True,
                "captured_member_handles_empty": True, "stock_owner_returncode": self.owner.returncode,
                "native_is_owned_worker": True}

    def close(self):
        if self.handle:
            require(self.api.CloseHandle(self.handle), "Cannot close the retained native witness handle.")
            self.handle = None
