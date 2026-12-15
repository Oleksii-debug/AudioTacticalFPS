"""Qualification-only ACE-Step CPU dependency identity (not a release lock)."""
import argparse
import json
from pathlib import Path
import re

# Common versions observed in Linux #3400 and Windows #3408 actual inference.
COMMON = """
accelerate==1.12.0
anyio==4.16.0
certifi==2026.11.20
cffi==2.1.1
charset-normalizer==3.5.3
diffusers==0.37.0
einops==0.8.1
einx==0.4.3
filelock==4.2.4
frozendict==2.5.1
fsspec==2026.9.0
h11==0.16.0
httpcore==1.0.9
httpx==0.29.0
huggingface-hub==0.36.2
idna==3.21
importlib-metadata==10.2.0
jinja2==3.1.6
lazy-importer==0.1.0
llvmlite==0.46.0
loguru==0.7.3
markupsafe==3.0.3
mpmath==1.3.0
networkx==3.6.1
numba==0.63.1
numpy==2.2.6
packaging==26.4
peft==0.18.0
pillow==13.0.0
pip==24.0
pycparser==3.12
pytorch-wavelets==1.3.0
pywavelets==1.9.0
pyyaml==6.0.4
regex==2026.12.6
requests==2.34.2
safetensors==0.8.0
scipy==1.15.3
setuptools==71.1.0
six==1.17.0
soundfile==0.13.1
sympy==1.14.0
tokenizers==0.22.1
toml==0.10.2
torch==2.10.0+cpu
torchao==0.16.0
torchaudio==2.10.0+cpu
torchcodec==0.9.1
torchvision==0.25.0+cpu
tqdm==4.70.1
transformers==4.57.1
typing-extensions==4.16.0
urllib3==2.8.0
vector-quantize-pytorch==1.27.15
zipp==4.1.2
"""
PLATFORM = {
    "linux": "hf-xet==1.8.2\npsutil==7.2.2",
    "windows": "colorama==0.4.6\npsutil==7.0.0\nwin32-setctime==1.2.1",
}


def expected(platform):
    return dict(line.split("==") for line in (COMMON.strip() + "\n" + PLATFORM[platform]).splitlines())


def inventory(rows):
    if not isinstance(rows, list):
        raise ValueError("Expected pip list JSON array")
    result = {}
    for row in rows:
        name, version = row["name"], row["version"]
        if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", name):
            raise ValueError("Invalid dependency name")
        if not isinstance(version, str) or not version:
            raise ValueError("Invalid dependency version")
        key = re.sub(r"[-_.]+", "-", name).lower()
        if key in result:
            raise ValueError("Duplicate dependency: " + key)
        result[key] = version
    return result


def verify(platform, rows):
    want = expected(platform)
    got = inventory(rows)
    missing = sorted(want.keys() - got.keys())
    extra = sorted(got.keys() - want.keys())
    changed = {k: [want[k], got[k]] for k in sorted(want.keys() & got.keys()) if want[k] != got[k]}
    if missing or extra or changed:
        raise ValueError(json.dumps(dict(missing=missing, extra=extra, changed=changed), sort_keys=True))
    return len(want)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("constraints", "verify"))
    parser.add_argument("platform", choices=tuple(PLATFORM))
    parser.add_argument("file", type=Path)
    args = parser.parse_args()
    if args.action == "constraints":
        args.file.write_text("".join(f"{k}=={v}\n" for k, v in sorted(expected(args.platform).items())), encoding="utf-8")
    else:
        count = verify(args.platform, json.loads(args.file.read_text(encoding="utf-8-sig")))
        print(f"ACE-Step {args.platform} dependency inventory: {count} exact versions PASS")


if __name__ == "__main__":
    main()
