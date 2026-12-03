"""Restore the already measured M2M conversion lock from exact public metadata.

This helper downloads metadata only. It does not acquire wheels or models,
install anything, import a model framework, or execute conversion/inference.
"""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import argparse
import hashlib
import json
import urllib.parse
import urllib.request

EXPECTED_LOCK = "962b8a2135d2a31c0d9047efede46365a5f009e213eda993d7c0903df86f69fc"
EXPECTED_BYTES = 266054507
TORCH_SHA = "7417d8c565f219d3455654cb431c6d892a3eb40246055e14d645422de13b9ea1"
TORCH_URL = "https://download-r2.pytorch.org/whl/cpu/torch-2.9.1%2Bcpu-cp312-cp312-manylinux_2_28_x86_64.whl"
ROWS = [
  [
    "certifi",
    "2026.11.20",
    "certifi-2026.11.20-py3-none-any.whl"
  ],
  [
    "charset-normalizer",
    "3.5.3",
    "charset_normalizer-3.5.3-cp312-cp312-manylinux1_x86_64.manylinux_2_28_x86_64.manylinux_2_5_x86_64.whl"
  ],
  [
    "ctranslate2",
    "4.9.1",
    "ctranslate2-4.9.1-cp312-cp312-manylinux_2_27_x86_64.manylinux_2_28_x86_64.whl"
  ],
  [
    "filelock",
    "4.3.2",
    "filelock-4.3.2-py3-none-any.whl"
  ],
  [
    "fsspec",
    "2026.9.0",
    "fsspec-2026.9.0-py3-none-any.whl"
  ],
  [
    "hf-xet",
    "1.8.0",
    "hf_xet-1.8.0-cp38-abi3-manylinux2014_x86_64.manylinux_2_17_x86_64.whl"
  ],
  [
    "huggingface-hub",
    "0.36.2",
    "huggingface_hub-0.36.2-py3-none-any.whl"
  ],
  [
    "idna",
    "3.20",
    "idna-3.20-py3-none-any.whl"
  ],
  [
    "jinja2",
    "3.1.6",
    "jinja2-3.1.6-py3-none-any.whl"
  ],
  [
    "markupsafe",
    "3.0.4",
    "markupsafe-3.0.4-cp312-cp312-manylinux2014_x86_64.manylinux_2_17_x86_64.manylinux_2_28_x86_64.whl"
  ],
  [
    "mpmath",
    "1.3.0",
    "mpmath-1.3.0-py3-none-any.whl"
  ],
  [
    "networkx",
    "3.7",
    "networkx-3.7-py3-none-any.whl"
  ],
  [
    "numpy",
    "1.26.4",
    "numpy-1.26.4-cp312-cp312-manylinux_2_17_x86_64.manylinux2014_x86_64.whl"
  ],
  [
    "packaging",
    "26.4",
    "packaging-26.4-py3-none-any.whl"
  ],
  [
    "pyyaml",
    "6.0.4",
    "pyyaml-6.0.4-cp312-cp312-manylinux2014_x86_64.manylinux_2_17_x86_64.manylinux_2_28_x86_64.whl"
  ],
  [
    "regex",
    "2026.12.2",
    "regex-2026.12.2-cp312-cp312-manylinux2014_x86_64.manylinux_2_17_x86_64.manylinux_2_28_x86_64.whl"
  ],
  [
    "requests",
    "2.34.2",
    "requests-2.34.2-py3-none-any.whl"
  ],
  [
    "safetensors",
    "0.8.0",
    "safetensors-0.8.0-cp310-abi3-manylinux_2_17_x86_64.manylinux2014_x86_64.whl"
  ],
  [
    "sentencepiece",
    "0.2.3",
    "sentencepiece-0.2.3-cp312-cp312-manylinux_2_27_x86_64.manylinux_2_28_x86_64.whl"
  ],
  [
    "setuptools",
    "84.2.1",
    "setuptools-84.2.1-py3-none-any.whl"
  ],
  [
    "sympy",
    "1.14.0",
    "sympy-1.14.0-py3-none-any.whl"
  ],
  [
    "tokenizers",
    "0.22.2",
    "tokenizers-0.22.2-cp39-abi3-manylinux_2_17_x86_64.manylinux2014_x86_64.whl"
  ],
  [
    "torch",
    "2.9.1+cpu",
    "torch-2.9.1+cpu-cp312-cp312-manylinux_2_28_x86_64.whl"
  ],
  [
    "tqdm",
    "4.70.1",
    "tqdm-4.70.1-py3-none-any.whl"
  ],
  [
    "transformers",
    "4.57.6",
    "transformers-4.57.6-py3-none-any.whl"
  ],
  [
    "typing-extensions",
    "4.16.0",
    "typing_extensions-4.16.0-py3-none-any.whl"
  ],
  [
    "urllib3",
    "2.8.0",
    "urllib3-2.8.0-py3-none-any.whl"
  ]
]

def metadata(url):
    request = urllib.request.Request(url, headers={"Accept-Encoding": "identity",
                                                   "User-Agent": "Resonance-pin-recovery/1"})
    with urllib.request.urlopen(request, timeout=30) as response:
        raw = response.read(8 * 1024**2 + 1)
    if len(raw) > 8 * 1024**2:
        raise ValueError("Metadata exceeds the bounded receipt allowance")
    return raw

def recover(item):
    name, version, filename = item
    if name == "torch":
        index_url = "https://download.pytorch.org/whl/cpu/torch/index.html"
        raw = metadata(index_url)
        required = 'href="' + TORCH_URL + "#sha256=" + TORCH_SHA + '"'
        if required not in raw.decode("utf-8"):
            raise ValueError("The exact official CPU wheel pin is no longer present")
        return dict(name=name, version=version, filename=filename, url=TORCH_URL,
                    bytes=184378187, sha256=TORCH_SHA, metadata_url=index_url,
                    metadata_sha256=hashlib.sha256(raw).hexdigest())
    url = "https://pypi.org/pypi/" + name + "/" + version + "/json"
    raw = metadata(url)
    data = json.loads(raw)
    if data["info"]["version"] != version:
        raise ValueError("Exact release metadata changed")
    files = [x for x in data["urls"] if x["filename"] == filename]
    if len(files) != 1 or files[0].get("yanked") or files[0]["packagetype"] != "bdist_wheel":
        raise ValueError("The exact ordinary selected wheel is unavailable: " + filename)
    row = files[0]
    parsed = urllib.parse.urlsplit(row["url"])
    if parsed.scheme != "https" or parsed.hostname != "files.pythonhosted.org":
        raise ValueError("The selected release row left the official wheel host")
    return dict(name=name, version=version, filename=filename, url=row["url"],
                bytes=row["size"], sha256=row["digests"]["sha256"],
                metadata_url=url, metadata_sha256=hashlib.sha256(raw).hexdigest())

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    with ThreadPoolExecutor(max_workers=4) as pool:
        rows = list(pool.map(recover, ROWS))
    rows.sort(key=lambda row: row["name"])
    text = "".join(f"{r['name']} @ {r['url']} --hash=sha256:{r['sha256']}\n" for r in rows)
    raw = text.encode("utf-8")
    actual = hashlib.sha256(raw).hexdigest()
    if actual != EXPECTED_LOCK or len(rows) != 27 or sum(r["bytes"] for r in rows) != EXPECTED_BYTES:
        raise ValueError("Restoration differs from the original measured complete lock")
    (args.output / "conversion-input-wheels.lock").write_bytes(raw)
    receipt = dict(status="EXACT_ORIGINAL_LOCK_RESTORED", count=27, bytes=EXPECTED_BYTES,
                   lock_sha256=actual, files=rows, wheel_download="NOT_RUN",
                   model_download="NOT_RUN", installation="NOT_RUN",
                   conversion="NOT_RUN", inference="NOT_RUN")
    (args.output / "lock-recovery.json").write_text(
        json.dumps(receipt, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print("EXACT_LOCK_BEGIN", flush=True)
    print(text, end="", flush=True)
    print("EXACT_LOCK_END", flush=True)
    print("EXACT_METADATA_BEGIN", flush=True)
    print(json.dumps(receipt, indent=2, sort_keys=True), flush=True)
    print("EXACT_METADATA_END", flush=True)
    print(json.dumps({k:v for k,v in receipt.items() if k != "files"}), flush=True)

if __name__ == "__main__":
    main()
