"""MADLAD7 v2 full-source diagnostic adapter with raw candidate/score evidence.

The admitted-runtime context owns model/site files and native handles.
No acquisition, reference answers, output repair or owner acceptance here.
"""
from hashlib import sha1, sha256
import json
import os
from pathlib import Path
import re
import stat
import time
import types

CORE_BLOB = "981f25b24890e91667d4529238a0a0dfc14e5276"
CORE_BYTES = 14097
CORE_SHA256 = "ced48052532214f63c62468261cd9dd0ebd64b62038fecb74ead1feb094fb508"
MODEL = {
    "repository": "Nextcloud-AI/madlad400-7b-mt-bt-ct2-int8_float32",
    "revision": "3a41f00d28a9018ca7106a47c5bb789f1b237718",
    "bytes": 8312279065,
    "sha256": "028675a47ec8a287161d24c01a62796595124d48e9972eacba4b08150ef09ba5",
}
RUNTIME = {"ctranslate2": "4.9.1", "sentencepiece": "0.2.3", "device": "cpu",
           "compute_type": "int8_float32", "intra_threads": 2, "inter_threads": 1}


def _canonical(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True,
                      separators=(",", ":"), allow_nan=False)


def _source(path):
    path = Path(path).absolute()
    for parent in (path, *path.parents):
        info = parent.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
            raise ValueError("linked core source")
    before = path.stat()
    if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1 or before.st_size != CORE_BYTES:
        raise ValueError("invalid core source")
    with path.open("rb") as stream:
        opened = os.fstat(stream.fileno())
        if (opened.st_dev, opened.st_ino, opened.st_size) != (
                before.st_dev, before.st_ino, before.st_size):
            raise ValueError("core source changed before reading")
        raw = stream.read(CORE_BYTES + 1)
    after = path.stat()
    fields = ("st_dev", "st_ino", "st_size", "st_mtime_ns", "st_ctime_ns")
    if (any(getattr(before, key) != getattr(after, key) for key in fields)
            or sha256(raw).hexdigest() != CORE_SHA256
            or sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest() != CORE_BLOB):
        raise ValueError("core source changed")
    return raw


def load_core(qualification_root):
    path = Path(qualification_root).absolute() / "carr-library/scripts/qualification/madlad7_v2/madlad7_v2_core.py"
    raw = _source(path)
    module = types.ModuleType("_frozen_madlad_v2_diagnostic_core")
    module.__file__ = str(path)
    exec(compile(raw, str(path), "exec"), module.__dict__)
    return module


def _identity(value):
    if (type(value) is not dict
            or value.get("schema") != "resonance-madlad7-admitted-runtime/1"
            or value.get("admission") != "PASS"
            or type(value.get("manifest_sha256")) is not str
            or not re.fullmatch("[0-9a-f]{64}", value["manifest_sha256"])):
        raise ValueError("explicit admitted runtime identity required")
    for key, expected in (("model", MODEL), ("runtime", RUNTIME)):
        actual = value.get(key)
        if type(actual) is not dict or any(actual.get(name) != item for name, item in expected.items()):
            raise ValueError("admitted model or runtime identity changed")
    return json.loads(_canonical(value))


class ObservedTokenizer:
    def __init__(self, tokenizer, emit):
        self.tokenizer, self.emit = tokenizer, emit

    def piece_to_id(self, piece):
        return self.tokenizer.piece_to_id(piece)

    def unk_id(self):
        return self.tokenizer.unk_id()

    def encode(self, source, *, out_type):
        if out_type is not str:
            raise ValueError("stock core tokenizer type changed")
        result = self.tokenizer.encode(source, out_type=out_type)
        if type(result) is not list or any(type(piece) is not str for piece in result):
            raise ValueError("tokenizer did not return string pieces")
        self.emit({"phase": "encode_returned", "source": source,
                   "source_sha256": sha256(source.encode("utf-8")).hexdigest(),
                   "out_type": "str", "pieces": result})
        return result

    def decode(self, pieces):
        result = self.tokenizer.decode(pieces)
        if type(result) is not str:
            raise ValueError("tokenizer did not return text")
        self.emit({"phase": "decode_returned", "pieces": list(pieces),
                   "text": result, "text_sha256": sha256(result.encode("utf-8")).hexdigest()})
        return result


class ObservedTranslator:
    def __init__(self, translator, emit):
        self.translator, self.emit = translator, emit
        self.calls = 0
        self.scoring_calls = 0

    def translate_batch(self, sources, **kwargs):
        if (type(sources) is not list or len(sources) != 1
                or type(sources[0]) is not list or not 1 < len(sources[0]) <= 256
                or any(type(piece) is not str for piece in sources[0])):
            raise ValueError("stock single-segment input changed")
        expected = {"beam_size": 4, "num_hypotheses": 4, "max_input_length": 0,
                    "max_decoding_length": min(768, max(64, 3 * len(sources[0]))),
                    "return_end_token": True, "return_scores": True}
        if kwargs != expected:
            raise ValueError("stock core generation arguments changed")
        self.calls += 1
        sequence = self.calls
        self.emit({"phase": "translate_batch_begin", "segment": sequence,
                   "sources": [list(sources[0])], "kwargs": dict(kwargs)})
        started = time.monotonic()
        try:
            result = self.translator.translate_batch(sources, **kwargs)
        except BaseException as exc:
            self.emit({"phase": "translate_batch_error", "segment": sequence,
                       "error_type": type(exc).__name__,
                       "elapsed_seconds": time.monotonic() - started})
            raise
        hypotheses = [item.hypotheses for item in result]
        self.emit({"phase": "translate_batch_returned", "segment": sequence,
                   "hypotheses": hypotheses, "scores": [item.scores for item in result],
                   "elapsed_seconds": time.monotonic() - started})
        return result


    def score_batch(self, sources, targets, **kwargs):
        if (type(sources) is not list or len(sources) != 1
                or type(sources[0]) is not list or not 1 < len(sources[0]) <= 1024
                or type(targets) is not list or len(targets) != 1
                or type(targets[0]) is not list or not 0 < len(targets[0]) < 768
                or any(type(piece) is not str for piece in sources[0] + targets[0])
                or sources[0][-1] != "</s>" or "</s>" in sources[0][:-1]
                or "</s>" in targets[0]):
            raise ValueError("explicit one-pair scoring frame differs")
        expected = {"max_batch_size": 1, "batch_type": "examples",
                    "max_input_length": 0, "offset": 0, "asynchronous": False}
        if kwargs != expected:
            raise ValueError("fixed no-truncation scoring arguments differ")
        self.scoring_calls += 1
        sequence = self.scoring_calls
        self.emit({"phase": "score_batch_begin", "segment": self.calls,
                   "score_call": sequence, "sources": [list(sources[0])],
                   "targets": [list(targets[0])], "kwargs": dict(kwargs)})
        started = time.monotonic()
        try:
            result = self.translator.score_batch(sources, targets, **kwargs)
        except BaseException as exc:
            self.emit({"phase": "score_batch_error", "segment": self.calls,
                       "score_call": sequence, "error_type": type(exc).__name__,
                       "elapsed_seconds": time.monotonic() - started})
            raise
        self.emit({"phase": "score_batch_returned", "segment": self.calls,
                   "score_call": sequence,
                   "results": [{"tokens": list(item.tokens),
                                "log_probs": list(item.log_probs)} for item in result],
                   "elapsed_seconds": time.monotonic() - started})
        return result


class MadladV2Backend:
    def __init__(self, core, tokenizer, translator, runtime_identity):
        _source(core.__file__)
        if (core.MAX_SOURCE_CHARS, core.MAX_SEGMENT_CHARS, core.MAX_SEGMENT_TOKENS,
                core.MAX_SEGMENT_OUTPUT_TOKENS, core.MAX_INPUT_TOKENS,
                core.MAX_OUTPUT_TOKENS, core.EOS) != (4500, 200, 256, 768, 4096, 4096, "</s>"):
            raise ValueError("qualified core constants changed")
        self.core, self.tokenizer, self.translator = core, tokenizer, translator
        self.closed = False
        if (core.CANDIDATES != 4 or core.MAX_REVERSE_INPUT_TOKENS != 1024
                or core.RECIPE_ID != "madlad7b-bt-sentence-beam4-dual-score-v2"
                or core.PROTOCOL != "madlad7b-ct2-translation/2"
                or core.MODEL_ALIAS != "madlad7b-mt-bt-int8_float32-3a41f00-translation-v1"
                or core.PROFILE_ID != "madlad7-local-v2"
                or core.PROFILE_NAME != "Local MADLAD7 translation v2"):
            raise ValueError("v2 recipe or distinct profile identity differs")
        self.identity = {
            "schema": "resonance-translation-diagnostic-backend/1",
            "backend": "madlad7b-mt-bt-ct2-int8_float32/2",
            "runtime_admission": _identity(runtime_identity),
            "recipe": {"core_blob": CORE_BLOB, "core_sha256": CORE_SHA256,
                       "engine": core.ENGINE, "protocol": core.PROTOCOL,
                       "profile": {"id": core.PROFILE_ID, "name": core.PROFILE_NAME,
                                   "model": core.MODEL_ALIAS},
                       "policy": json.loads(_canonical(core.RECIPE)),
                       "policy_sha256": sha256(_canonical(core.RECIPE).encode("ascii")).hexdigest(),
                       "input_protocol": "explicit q/source/target/format=text",
                       "outer_source_limit_characters": 1000,
                       "outer_native_deadline_seconds": 570,
                       "source_geometry_changed": False, "output_repair": False,
                       "native_defaults": "Remaining exact CTranslate2 4.9.1 defaults"}}


    def _open(self):
        if self.closed:
            raise RuntimeError("diagnostic backend is closed")

    def _request(self, body):
        if type(body) is not dict or set(body) != {"q", "source", "target", "format"}:
            raise ValueError("only the four source protocol fields are admitted")
        q, source, target = self.core.request(
            json.dumps(body, ensure_ascii=False, allow_nan=False).encode("utf-8"))
        if len(q) > 1000:
            raise ValueError("frozen diagnostic request exceeds1000")
        return q, source, target

    def preflight(self, bodies, *, emit, cancelled):
        self._open()
        if len(bodies) != 93:
            raise ValueError("complete93 preflight required")
        rows = []
        for ordinal, body in enumerate(bodies, 2):
            if cancelled():
                raise InterruptedError("diagnostic preflight cancelled")
            q, source, target = self._request(body)
            full = self.core.encoded_source(self.tokenizer, q, target)
            segments = []
            for literal, fragment in self.core.segments(q):
                tokens = None if literal else self.core.encoded_source(self.tokenizer, fragment, target)
                if tokens is not None and len(tokens) > self.core.MAX_SEGMENT_TOKENS:
                    raise ValueError("preflight segment exceeds existing token allowance")
                segments.append({"literal": literal, "source": fragment, "tokens": tokens})
            if "".join(row["source"] for row in segments) != q:
                raise ValueError("preflight lost source characters")
            row = {"outer_index": ordinal, "source": source, "target": target,
                   "source_sha256": sha256(q.encode("utf-8")).hexdigest(),
                   "complete_source_tokens": full, "segments": segments}
            rows.append(row)
            emit({"phase": "source_preflight", "outer_index": ordinal,
                  "source_tokens": len(full),
                  "inference_segments": sum(not row["literal"] for row in segments)})
        units = sum(sum(not unit["literal"] for unit in row["segments"]) for row in rows)
        return {"status": "PASS", "requests": 93, "model_inference_calls": 0,
                "whole_source_preflight_and_all_segment_bounds": True,
                "native_translate_calls_expected": units,
                "native_score_calls_expected": 8 * units, "rows": rows}

    def translate(self, body, *, emit, cancelled):
        self._open()
        q, source, target = self._request(body)
        deadline = time.monotonic() + 570

        def admitted_cancelled():
            if cancelled():
                return True
            if time.monotonic() >= deadline:
                raise TimeoutError("the shared outer request deadline expired")
            return False

        selections = []

        def observe(event):
            if event.get("phase") != "candidate_selection":
                raise ValueError("unexpected v2 core observation")
            selections.append(event)
            emit(event)

        tokenizer = ObservedTokenizer(self.tokenizer, emit)
        translator = ObservedTranslator(self.translator, emit)
        result, source_tokens, output_tokens = self.core.infer(
            tokenizer, translator, q, source, target,
            cancelled=admitted_cancelled, observe=observe)
        if (translator.scoring_calls != 8 * translator.calls
                or len(selections) != translator.calls):
            raise RuntimeError("incomplete v2 candidate/scoring journal")
        if admitted_cancelled():
            raise InterruptedError("diagnostic request cancelled before publication")
        emit({"phase": "core_infer_returned", "segment_calls": translator.calls,
              "score_calls": translator.scoring_calls,
              "candidate_selections": len(selections),
              "source_tokens": source_tokens, "output_tokens": output_tokens,
              "derivative_sha256": sha256(result.encode("utf-8")).hexdigest()})
        return result

    def close(self, *, emit):
        if not self.closed:
            self.closed = True
            emit({"phase": "backend_close", "status": "OBSERVER_CLOSED",
                  "owned_child": False,
                  "native_input_handle_settlement": "SURROUNDING_ADMITTED_RUNTIME_CONTEXT"})
