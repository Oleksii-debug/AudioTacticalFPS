"""Public pinned Qwen tokenizer-only qualification; no model weights or app build."""
import argparse
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import re
import shutil
import time
from urllib.request import urlopen

MODEL = "ACE-Step/Ace-Step1.5"
REVISION = "dac790fa41a3e38698bd21368db8993453d84f36"
COMPONENT = "Qwen3-Embedding-0.6B"
ORIGIN = "https://huggingface.co"
REQUIRED = {
    "config.json", "tokenizer_config.json", "tokenizer.json",
    "vocab.json", "merges.txt",
}
OPTIONAL = {"special_tokens_map.json", "added_tokens.json"}
CORPUS = (
    "Instrumental piano and strings, 90 BPM, gentle and spacious.",
    "Українська інструментальна музика: бандура, флейта, 120 BPM.",
    "Тиха фортепіанна тема — без вокалу, 4/4.",
    "A soft ambient pad; no vocals. 60 BPM.",
    "Ритм: 7/8; темп 105; динаміка від тихої до гучної.",
    "Gentle rain, thunder, footsteps, and a closing door.",
    "Шурхіт листя, кроки, шум дощу та грім.",
    "Piano\tbass\n  strings  \n",
    "ґ, є, ї, і, й; п'ять, п’ять; Ґанок.",
    "café, cafe\u0301, 𝄞, 🎵",
    "1234567890, -0.5 dB, 48 kHz, 0.125 s",
    "English / Українська / 日本語 / العربية",
)


def fetch(url, maximum):
    with urlopen(url, timeout=60) as response:
        payload = response.read(maximum + 1)
    if len(payload) > maximum:
        raise ValueError(f"Download exceeded {maximum} bytes")
    return payload


def identity(payload, item):
    if len(payload) != item["size"]:
        raise ValueError("Pinned artifact size mismatch")
    sha256 = hashlib.sha256(payload).hexdigest()
    lfs = item.get("lfs")
    if lfs:
        expected = lfs.get("oid") or lfs.get("sha256")
        if not isinstance(expected, str) or not re.fullmatch(r"[a-f0-9]{64}", expected):
            raise ValueError("Missing LFS SHA-256")
        if sha256 != expected:
            raise ValueError("Pinned LFS SHA-256 mismatch")
    else:
        expected = item.get("oid")
        git_blob = hashlib.sha1(f"blob {len(payload)}\0".encode() + payload).hexdigest()
        if git_blob != expected:
            raise ValueError("Pinned Git blob identity mismatch")
    return {"size": len(payload), "sha256": sha256, "upstream_oid": expected}


def write_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def prepare(root, evidence):
    root.mkdir(parents=True, exist_ok=False)
    evidence.mkdir(parents=True, exist_ok=True)
    metadata = json.loads(fetch(
        f"{ORIGIN}/api/models/{MODEL}/tree/{REVISION}/{COMPONENT}", 1024**2))
    if not isinstance(metadata, list):
        raise ValueError("Unexpected repository tree metadata")
    selected = {}
    for item in metadata:
        path = item.get("path", "")
        for name in REQUIRED | OPTIONAL:
            if path == f"{COMPONENT}/{name}" and item.get("type") == "file":
                if name in selected:
                    raise ValueError("Duplicate pinned tree entry")
                selected[name] = item
    if not REQUIRED <= set(selected):
        raise ValueError(f"Missing tokenizer artifacts: {sorted(REQUIRED - set(selected))}")
    fast = root / "fast"
    slow = root / "slow"
    fast.mkdir()
    slow.mkdir()
    assets = {}
    for name, item in sorted(selected.items()):
        maximum = 1024**2 if name in {"config.json", "tokenizer_config.json",
                                     "special_tokens_map.json", "added_tokens.json"} else 16*1024**2
        if type(item.get("size")) is not int or not 0 < item["size"] <= maximum:
            raise ValueError(f"Invalid bounded artifact size: {name}")
        payload = fetch(f"{ORIGIN}/{MODEL}/resolve/{REVISION}/{COMPONENT}/{name}", maximum)
        assets[name] = identity(payload, item)
        (fast / name).write_bytes(payload)
        if name != "tokenizer.json":
            shutil.copyfile(fast / name, slow / name)
    write_json(evidence / "assets.json", {
        "model": MODEL, "revision": REVISION, "component": COMPONENT, "assets": assets,
        "identity": "pinned upstream tree OID plus computed SHA-256; no weights",
    })


def qualify(root, evidence):
    import resource
    from transformers import AutoTokenizer
    from tokenizers import Tokenizer

    if os.environ.get("HF_HUB_OFFLINE") != "1" or os.environ.get("TRANSFORMERS_OFFLINE") != "1":
        raise RuntimeError("Explicit offline flags required")
    current_ns = os.readlink("/proc/self/ns/net")
    if current_ns == os.environ.get("RES05_PARENT_NETNS") or not os.environ.get("RES05_PARENT_NETNS"):
        raise RuntimeError("Expected distinct network namespace")
    recorded = json.loads((evidence / "assets.json").read_text(encoding="utf-8"))
    for name, item in recorded["assets"].items():
        for directory in ("fast", "slow"):
            p = root / directory / name
            if directory == "slow" and name == "tokenizer.json":
                if p.exists():
                    raise RuntimeError("Slow tokenizer unexpectedly has fast artifact")
                continue
            payload = p.read_bytes()
            if len(payload) != item["size"] or hashlib.sha256(payload).hexdigest() != item["sha256"]:
                raise RuntimeError(f"Asset changed before offline execution: {name}")
    result = {
        "tested_sha": os.environ.get("RES05_TESTED_SHA"),
        "network_namespace": current_ns,
        "parent_network_namespace": os.environ["RES05_PARENT_NETNS"],
        "versions": {p: importlib.metadata.version(p) for p in ("transformers", "tokenizers")},
        "cases": [],
    }
    start = time.perf_counter()
    try:
        native = Tokenizer.from_file(str(root / "fast" / "tokenizer.json"))
        fast = AutoTokenizer.from_pretrained(str(root / "fast"), use_fast=True,
                                             local_files_only=True, trust_remote_code=False)
        slow = AutoTokenizer.from_pretrained(str(root / "slow"), use_fast=False,
                                             local_files_only=True, trust_remote_code=False)
        if not fast.is_fast or slow.is_fast:
            raise RuntimeError("Fast/slow backend selection did not match request")
        result["classes"] = [type(fast).__name__, type(slow).__name__]
        for prompt in CORPUS:
            direct_ids = native.encode(prompt, add_special_tokens=False).ids
            fast_ids = fast.encode(prompt, add_special_tokens=False)
            slow_ids = slow.encode(prompt, add_special_tokens=False)
            repeat = (fast_ids == fast.encode(prompt, add_special_tokens=False)
                      and slow_ids == slow.encode(prompt, add_special_tokens=False))
            row = {
                "text": prompt, "fast_ids": fast_ids, "slow_ids": slow_ids,
                "native_ids": direct_ids, "repeat": repeat,
                "nonempty": bool(fast_ids and slow_ids and direct_ids),
                "equal_ids": direct_ids == fast_ids == slow_ids,
                "fast_roundtrip": fast.decode(fast_ids, skip_special_tokens=False,
                                              clean_up_tokenization_spaces=False) == prompt,
                "slow_roundtrip": slow.decode(slow_ids, skip_special_tokens=False,
                                              clean_up_tokenization_spaces=False) == prompt,
            }
            row["pass"] = all(row[key] for key in ("repeat", "nonempty", "equal_ids",
                                                    "fast_roundtrip", "slow_roundtrip"))
            result["cases"].append(row)
        result["passed"] = sum(row["pass"] for row in result["cases"])
        result["failed"] = len(result["cases"]) - result["passed"]
        if result["failed"]:
            raise RuntimeError(f"{result['failed']} tokenizer parity/roundtrip cases failed")
    except Exception as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"
        raise
    finally:
        result["seconds"] = time.perf_counter() - start
        result["peak_rss_kib"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        write_json(evidence / "tokenizer-results.json", result)
        print(json.dumps({key: value for key, value in result.items() if key != "cases"},
                         ensure_ascii=False), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("prepare", "qualify"))
    parser.add_argument("root", type=Path)
    parser.add_argument("evidence", type=Path)
    args = parser.parse_args()
    (prepare if args.phase == "prepare" else qualify)(args.root, args.evidence)
