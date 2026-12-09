"""Conservative voice-identity reconciliation for the public Sherpa diagnostic.

No reference annotation enters this algorithm. Each merge needs real solo
speech embedding evidence and no simultaneous activity. Short labels without
eligible evidence remain distinct. Raw embeddings never leave process memory.
The cosine cutoff is a diagnostic hypothesis, not a release gate.
"""
import ctypes as C
import math
import os
import struct
import wave

RATE = 16000
MIN_SOLO_MS = 1000
MAX_WINDOW_MS = 4000
MAX_WINDOWS = 3
MIN_COSINE = 0.65


def activity(rows, duration_ms):
    if type(duration_ms) is not int or duration_ms <= 0 or not rows:
        raise ValueError("Invalid diarization inventory.")
    points = {0, duration_ms}
    for r in rows:
        if (type(r.get("speaker")) is not str or not r["speaker"]
                or type(r.get("start_ms")) is not int or type(r.get("end_ms")) is not int
                or not 0 <= r["start_ms"] < r["end_ms"] <= duration_ms):
            raise ValueError("Invalid speaker interval.")
        points.update((r["start_ms"], r["end_ms"]))
    p = sorted(points)
    return [(a, b, frozenset(r["speaker"] for r in rows
                           if r["start_ms"] <= a < r["end_ms"]))
            for a, b in zip(p, p[1:])]


def solo_evidence(rows, duration_ms):
    windows = {r["speaker"]: [] for r in rows}
    forbidden = set()
    for a, b, active in activity(rows, duration_ms):
        labels = sorted(active)
        for i, x in enumerate(labels):
            for y in labels[i+1:]:
                forbidden.add((x, y))
        if len(labels) == 1:
            w = windows[labels[0]]
            if w and w[-1][1] == a:
                w[-1] = (w[-1][0], b)
            else:
                w.append((a, b))
    return {k: [(a, min(b, a + MAX_WINDOW_MS)) for a, b in
                sorted((w for w in v if w[1]-w[0] >= MIN_SOLO_MS),
                       key=lambda w: (w[0]-w[1], w[0]))[:MAX_WINDOWS]]
            for k, v in sorted(windows.items())}, forbidden


def normalize(vector):
    if not vector or not all(type(v) in (float, int) and math.isfinite(v) for v in vector):
        raise ValueError("Invalid embedding.")
    n = math.sqrt(math.fsum(v*v for v in vector))
    if not math.isfinite(n) or n <= 0:
        raise ValueError("Invalid embedding norm.")
    return tuple(v/n for v in vector)


def reconcile(rows, duration_ms, extract):
    windows, forbidden = solo_evidence(rows, duration_ms)
    vectors = {label: [normalize(extract(a, b)) for a, b in spans]
               for label, spans in windows.items()}
    dims = {len(v) for vs in vectors.values() for v in vs}
    if len(dims) > 1:
        raise ValueError("Inconsistent embedding dimensions.")
    labels = sorted(windows)
    scores = {}
    for i, x in enumerate(labels):
        for y in labels[i+1:]:
            if (x, y) not in forbidden and vectors[x] and vectors[y]:
                scores[x, y] = min(math.fsum(a*b for a, b in zip(u, v, strict=True))
                                   for u in vectors[x] for v in vectors[y])
    groups = [(x,) for x in labels]
    merges = []
    while True:
        candidates = []
        for i, left in enumerate(groups):
            for j in range(i+1, len(groups)):
                right = groups[j]
                cross = [scores.get(tuple(sorted((x, y)))) for x in left for y in right]
                if all(v is not None and v >= MIN_COSINE for v in cross):
                    candidates.append((min(cross), left, right, i, j))
        if not candidates:
            break
        score, left, right, i, j = min(candidates, key=lambda x: (-x[0], x[1], x[2]))
        joined = tuple(sorted(left+right))
        merges.append({"left": left, "right": right, "min_cosine": score})
        groups = sorted([g for k, g in enumerate(groups) if k not in (i, j)] + [joined])
    mapping = {label: group[0] for group in groups for label in group}
    changed = [{**r, "speaker": mapping[r["speaker"]]} for r in rows]
    for a, b, active in activity(rows, duration_ms):
        if len({mapping[x] for x in active}) != len(active):
            raise ValueError("Active speaker count changed.")
    return sorted(changed, key=lambda r: (r["start_ms"], r["speaker"], r["end_ms"])), {
        "mapping": mapping, "solo_windows_ms": windows,
        "forbidden_pairs": sorted(forbidden), "merges": merges,
        "eligible_pair_min_cosine": [{"labels": key, "min_cosine": val}
                                      for key, val in sorted(scores.items())],
        "embedding_calls": sum(map(len, vectors.values())), "dimension": next(iter(dims), None),
        "min_cosine": MIN_COSINE, "active_speaker_count_preserved": True,
    }


class Config(C.Structure):
    _fields_ = [("model", C.c_char_p), ("num_threads", C.c_int32),
                ("debug", C.c_int32), ("provider", C.c_char_p)]


class NativeExtractor:
    """Pinned C ABI from sherpa-onnx commit 1cb484af..."""
    def __init__(self, library, dll_dirs, model):
        self._dirs = []
        self._handle = None
        try:
            for d in dll_dirs:
                self._dirs.append(os.add_dll_directory(str(d)))
            self.lib = C.CDLL(str(library))
            handle, fp = C.c_void_p, C.POINTER(C.c_float)
            signatures = {
                "CreateSpeakerEmbeddingExtractor": ([C.POINTER(Config)], handle),
                "DestroySpeakerEmbeddingExtractor": ([handle], None),
                "SpeakerEmbeddingExtractorDim": ([handle], C.c_int32),
                "SpeakerEmbeddingExtractorCreateStream": ([handle], handle),
                "OnlineStreamAcceptWaveform": ([handle, C.c_int32, fp, C.c_int32], None),
                "OnlineStreamInputFinished": ([handle], None),
                "SpeakerEmbeddingExtractorIsReady": ([handle, handle], C.c_int32),
                "SpeakerEmbeddingExtractorComputeEmbedding": ([handle, handle], fp),
                "SpeakerEmbeddingExtractorDestroyEmbedding": ([fp], None),
                "DestroyOnlineStream": ([handle], None),
            }
            for name, (args, ret) in signatures.items():
                fn = getattr(self.lib, "SherpaOnnx"+name)
                fn.argtypes, fn.restype = args, ret
                setattr(self, name, fn)
            config = Config(str(model).encode("utf-8"), 2, 0, b"cpu")
            self._handle = self.CreateSpeakerEmbeddingExtractor(C.byref(config))
            if not self._handle:
                raise RuntimeError("Could not initialize pinned embedding model.")
            self.dim = self.SpeakerEmbeddingExtractorDim(self._handle)
            if not 1 <= self.dim <= 4096:
                raise ValueError("Invalid embedding dimension.")
        except BaseException:
            self.close()
            raise

    def close(self):
        if self._handle:
            self.DestroySpeakerEmbeddingExtractor(self._handle)
            self._handle = None
        for directory in reversed(self._dirs):
            directory.close()
        self._dirs.clear()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def extract(self, media, start, end):
        with wave.open(str(media), "rb") as wav:
            if (wav.getnchannels(), wav.getsampwidth(), wav.getframerate(), wav.getcomptype()) != (1, 2, RATE, "NONE"):
                raise ValueError("Expected admitted mono PCM16.")
            wav.setpos(start * 16)
            count = (end-start)*16
            data = wav.readframes(count)
        if len(data) != 2*count or not MIN_SOLO_MS <= end-start <= MAX_WINDOW_MS:
            raise ValueError("Invalid bound solo PCM.")
        samples = (C.c_float * count)(*(v[0]/32768.0 for v in struct.iter_unpack("<h", data)))
        stream = self.SpeakerEmbeddingExtractorCreateStream(self._handle)
        if not stream:
            raise RuntimeError("Could not allocate embedding stream.")
        embedding = None
        try:
            self.OnlineStreamAcceptWaveform(stream, RATE, samples, count)
            self.OnlineStreamInputFinished(stream)
            if self.SpeakerEmbeddingExtractorIsReady(self._handle, stream) != 1:
                raise RuntimeError("Insufficient embedding features for admitted window.")
            embedding = self.SpeakerEmbeddingExtractorComputeEmbedding(self._handle, stream)
            if not embedding:
                raise RuntimeError("No embedding from pinned model.")
            return [embedding[i] for i in range(self.dim)]
        finally:
            if embedding:
                self.SpeakerEmbeddingExtractorDestroyEmbedding(embedding)
            self.DestroyOnlineStream(stream)
