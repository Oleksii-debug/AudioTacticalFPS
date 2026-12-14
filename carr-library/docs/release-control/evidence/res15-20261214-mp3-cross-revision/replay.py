"""Independent local RES-08 / D17-B evidence, 2026-12-14.

Run from repository root with the four commits available:
    python carr-library/docs/release-control/evidence/res15-20261214-mp3-cross-revision/replay.py

Requires actual ffmpeg/ffprobe with libmp3lame. No product install or final build.
Exact Python helper excerpts, standard os, stand-in AudioError; not full module,
Windows, NVDA, quality, rights, or release acceptance. Only synthetic audio.
Observed local CPython 3.13.5 / FFmpeg 7.1.5:
  cross-revision: 84 distinct scenarios per revision,
    canonical 66 PASS/18 FAIL; #3006 72 PASS/12 FAIL; product 84 PASS/0 FAIL.
  first frame: 72 distinct cases + 24 identical recovery repetitions,
    product 24 PASS/48 FAIL (+24 repeat PASS);
    #4180 72 PASS/0 FAIL (+24 repeat PASS).
The 48 false accepts are reproduced on real encoder output with controlled
Info/Xing metadata edits, not a second implementation. #4180 fixes them.
Current product advanced to 74deec38f011a9599051644252ec59857bea23b6:
only transcription_exports.py and its tests changed, MP3 blobs identical.
No new CEU DONE. #4180 remains draft; existing run 49209542048 queued.
"""
import json
import os
import subprocess
import tempfile
from hashlib import sha256
from pathlib import Path

PATH = "carr-library/src/carr_library/audio/media_worker.py"
VERSIONS = {
    "canonical": ("c03bda07538abcb40fefd5f7d52c33bffacfab98", "68063fc4900c4eceb2e07902cd2f269ea5035791", "bc11f582c1d323ef392664d55e315db1c7a9702593d513124aa63b4557e9fa91"),
    "donor3006": ("4cf231eb2c3143fe894aea068e99b10e0601ce08", "0bb3578ed5a9f10fec987ba06460c97f581948a9", "d7e600eb03ff2de948c16dc8880bf3ab287f63057aea8874af0f06be8c42e984"),
    "product": ("56796a22a49833df420f08307218895e67f56e34", "94169e828d4f7b1cd222bd462fee111861009703", "7e873fba9c9ac6b9c0536067192e6a2f0f920691cff38735867b8dcf4f1c59d6"),
    "candidate4180": ("33053a4038a0c7267efa540b3609454f34f26269", "405abe67b8212870b64ba4926968e0c886a4c91a", "005efce0291a18cb003a54773c604c92a83e5b40742f13a8f6a6be4484988380"),
}

class AudioError(Exception):
    pass

def check(cancelled):
    if cancelled():
        raise InterruptedError("Media conversion stopped; completed results are retained.")

def run(*args):
    return subprocess.run(args, check=True, capture_output=True).stdout

def load():
    funcs = {}
    for key, (rev, blob, digest) in VERSIONS.items():
        assert run("git", "rev-parse", rev + ":" + PATH).decode().strip() == blob
        raw = run("git", "show", rev + ":" + PATH)
        start = raw.index(b"def _mp3_frame_size")
        end = raw.index(b"def lossless_pcm_recipe")
        source = raw[start:end]
        assert sha256(source).hexdigest() == digest, key
        authority = raw[raw.index(b"def check(cancelled)"):raw.index(b"def stream_hash")]
        assert authority == b"def check(cancelled):\n    if cancelled():\n        raise InterruptedError('Media conversion stopped; completed results are retained.')\n\n\n"
        scope = {"os": os, "AudioError": AudioError}
        exec(authority + source, scope)
        funcs[key] = scope["check_mp3_extent"]
    return funcs

def encode(path, rate, channels, indexed):
    run("ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
        f"sine=frequency=523:sample_rate={rate}:duration=1.3", "-ac", str(channels),
        "-c:a", "libmp3lame", "-b:a", "32k" if rate < 32000 else "96k",
        "-write_xing", str(indexed), str(path))
    data = path.read_bytes()
    packets = json.loads(run("ffprobe", "-v", "error", "-select_streams", "a:0",
        "-show_packets", "-show_entries", "packet=pos,size", "-of", "json", str(path)))["packets"]
    assert int(packets[-1]["pos"]) + int(packets[-1]["size"]) == len(data)
    start = 10 + sum(b << (7 * (3 - i)) for i, b in enumerate(data[6:10])) if data[:3] == b"ID3" else 0
    marker = next((i for i in range(start, start + 40) if data[i:i+4] in (b"Info", b"Xing")), None)
    return data, packets, marker

def observe(path, data, expected, funcs):
    path.write_bytes(data)
    digest = sha256(data).hexdigest()
    results = {}
    for key, func in funcs.items():
        try:
            with path.open("rb") as stream:
                stream.seek(2)
                try:
                    func(stream, cancelled=lambda: expected == "cancel")
                finally:
                    assert stream.tell() == 2
            result = "accept"
        except AudioError:
            result = "reject"
        except InterruptedError:
            result = "cancel"
        assert sha256(path.read_bytes()).hexdigest() == digest
        results[key] = result == expected
    return results

def tally(rows):
    return {key: {"pass": sum(row[key] for row in rows), "fail": sum(not row[key] for row in rows)}
            for key in rows[0]}

def main():
    funcs = load()
    cross, first, retry = [], [], []
    with tempfile.TemporaryDirectory() as td:
        path = Path(td) / "перевірка Ω.mp3"
        for rate in (8000, 16000, 48000):
            for channels in (1, 2):
                for indexed in (0, 1):
                    raw, packets, marker = encode(path, rate, channels, indexed)
                    pos = int(packets[-1]["pos"])
                    assert int(packets[-1]["size"]) > 4
                    cases = [(raw, "accept"), (raw[:-1], "reject"),
                        (raw[:pos], "reject" if indexed else "accept"),
                        (raw + b"TAG" + bytes(125), "accept"), (raw, "cancel")]
                    if indexed:
                        assert marker is not None
                        for flags in (1, 16):
                            for partial in (False, True):
                                changed = bytearray(raw[:-1] if partial else raw)
                                changed[marker+4:marker+8] = flags.to_bytes(4, "big")
                                changed[marker+8:marker+12] = bytes(4)
                                cases.append((bytes(changed), "reject" if partial else "accept"))
                    for data, expected in cases:
                        cross.append(observe(path, data, expected,
                            {k: funcs[k] for k in ("canonical", "donor3006", "product")}))
        comparison = {k: funcs[k] for k in ("product", "candidate4180")}
        for rate in (8000, 16000, 22050, 32000, 44100, 48000):
            for channels in (1, 2):
                raw, packets, marker = encode(path, rate, channels, 1)
                end = int(packets[0]["pos"])
                assert marker is not None and marker + 16 < end
                for flags in (1, 3):
                    changed = bytearray(raw)
                    changed[marker+4:marker+8] = flags.to_bytes(4, "big")
                    changed[marker+8:marker+12] = (1).to_bytes(4, "big")
                    changed[marker+12:marker+16] = bytes(4)
                    first.append(observe(path, changed, "accept", comparison))
                    first.append(observe(path, changed[:marker+16], "reject", comparison))
                    first.append(observe(path, changed[:end-1], "reject", comparison))
                    retry.append(observe(path, changed, "accept", comparison))
    result = {"cross": tally(cross), "first": tally(first), "repeat": tally(retry)}
    print(json.dumps(result, indent=2))
    assert result == {
        "cross": {"canonical": {"pass": 66, "fail": 18}, "donor3006": {"pass": 72, "fail": 12}, "product": {"pass": 84, "fail": 0}},
        "first": {"product": {"pass": 24, "fail": 48}, "candidate4180": {"pass": 72, "fail": 0}},
        "repeat": {"product": {"pass": 24, "fail": 0}, "candidate4180": {"pass": 24, "fail": 0}},
    }

if __name__ == "__main__":
    main()
