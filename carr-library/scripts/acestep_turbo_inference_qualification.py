#!/usr/bin/env python3
"""Disposable pinned ACE-Step Turbo model acquisition and actual offline render.

No production settings, customer material, model files or audio are exported.
Preparation is networked; render requires a separate Linux network namespace.
The manifest is temporary test authorization only, not owner redistribution
approval. Do not copy it into a production installation.
"""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import sysconfig
import time
import wave

REPO = "ACE-Music/Ace-Step1.5"
REVISION = "19671f406d603126926c1b7e2adc169acbcade22"
PIN = "ca1e85fe9430179831e6bc6be790c332190a3866"
COMPONENTS = ("acestep-v15-turbo", "vae", "Qwen3-Embedding-0.6B")
PINNED = {
    "acestep-v15-turbo/model.safetensors": "3f6e0797fad420a39bd33979eb6e840e30989e34a3794e843d23b60ec6e422d7",
    "vae/diffusion_pytorch_model.safetensors": "da17edb604c40deaf09e9b24974e590d1ca83a374070e5d0884cfa4bed9a99b0",
    "Qwen3-Embedding-0.6B/model.safetensors": "0437e45c94563b09e13cb7a64478fc406947a93cb34a7e05870fc8dcd48e23fd",
    "acestep-v15-turbo/silence_latent.pt": "a778e9dd942f5e8b2c09c55370782d318834432b03dabbcdf70e6ed49ad6358b",
}
def dump(path, obj):
    path.write_text(json.dumps(obj, indent=2, sort_keys=True) + "\n", encoding="utf-8")

def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()

def checkpoint_code_assets(files, expected):
    """Separate publisher Python from the exact reviewed upstream source."""
    remote = {}
    data = []
    for f in files:
        name = f.rfilename
        if Path(name).suffix.lower() in (".py", ".pyc", ".pyo", ".so", ".dll", ".pyd"):
            if name not in expected:
                raise ValueError("Unreviewed checkpoint executable artifact: " + name)
            if name in remote:
                raise ValueError("Duplicate checkpoint code artifact: " + name)
            remote[name] = dict(blob_id=f.blob_id, size=f.size,
                                lfs_sha256=getattr(f.lfs, "sha256", None))
        else:
            data.append(f)
    return data, remote


def stage_reviewed_code(package, checkpoints, expected):
    """Materialize only hash-pinned code before the immutable manifest exists."""
    staged = {}
    for relative, digest in sorted(expected.items()):
        source = package / "acestep/models/turbo" / Path(relative).name
        target = checkpoints / relative
        if source.is_symlink() or source.stat().st_nlink != 1 or sha(source) != digest:
            raise ValueError("Pinned source code differs: " + relative)
        target.parent.mkdir(parents=True, exist_ok=True)
        with source.open("rb") as src, target.open("xb") as dst:
            shutil.copyfileobj(src, dst)
        if sha(target) != digest:
            raise ValueError("Staged pinned source differs: " + relative)
        staged[relative] = digest
    return staged


def prepare(a):
    from huggingface_hub import HfApi, hf_hub_download
    from carr_library.audio import music
    from carr_library.audio.model_manifest import LocalModelManifest
    if music.ACESTEP_SOURCE != PIN:
        raise ValueError("Product upstream pin changed.")
    checkpoints = a.root / "checkpoints"
    checkpoints.mkdir()
    info = HfApi().model_info(REPO, revision=REVISION, files_metadata=True, token=False)
    if info.sha != REVISION or info.card_data is None or info.card_data.license != "mit":
        raise ValueError("Exact model revision or declared MIT card license differs.")
    files = [f for f in info.siblings if f.rfilename.split("/")[0] in COMPONENTS]
    # Only flat regular model artifacts, no unbounded downloads or extra LM.
    if not files or len(files) > 80 or any(
        len(f.rfilename.split("/")) != 2 or not f.size or
        any(p in ("", ".", "..") or "\\" in p or ":" in p for p in f.rfilename.split("/"))
        for f in files
    ):
        raise ValueError("Unexpected checkpoint inventory.")
    expected_code = {COMPONENTS[0] + "/" + name: digest
                     for name, digest in music._ACESTEP_VARIANT_CODE["turbo"].items()}
    files, remote_code = checkpoint_code_assets(files, expected_code)
    dump(a.results / "publisher-code-metadata.json", dict(
        revision=REVISION, excluded_from_download=remote_code,
        reason="Pinned upstream synchronizes checkpoint Python from its source tree."))
    total = sum(f.size for f in files)
    if total > 7_000_000_000 or shutil.disk_usage(a.root).free < total + 1_000_000_000:
        raise ValueError("Model download exceeds disposable disk budget.")
    by_name = {f.rfilename: f for f in files}
    if not set(PINNED) <= set(by_name):
        raise ValueError("Required reviewed weights are missing.")
    for name, expected in PINNED.items():
        if getattr(by_name[name].lfs, "sha256", None) != expected:
            raise ValueError("Published pinned weight identity changed: " + name)
    acquired = {}
    for f in sorted(files, key=lambda x: x.rfilename):
        # Do not execute extra checkpoint code or deserialize extra pickles.
        name = f.rfilename
        if Path(name).suffix in (".pt", ".bin", ".pkl", ".pickle", ".pth", ".ckpt") and name not in PINNED:
            raise ValueError("Unreviewed serialized model artifact: " + name)
        p = Path(hf_hub_download(REPO, name, revision=REVISION, local_dir=checkpoints, token=False))
        if p != checkpoints / name or p.is_symlink() or p.stat().st_nlink != 1 or p.stat().st_size != f.size:
            raise ValueError("Materialized asset geometry differs: " + name)
        digest = sha(p)
        if f.lfs:
            if digest != f.lfs.sha256:
                raise ValueError("LFS hash mismatch: " + name)
        else:
            h = hashlib.sha1(usedforsecurity=False)
            h.update(("blob %d\0" % f.size).encode())
            with p.open("rb") as stream:
                for block in iter(lambda: stream.read(1024 * 1024), b""):
                    h.update(block)
            if h.hexdigest() != f.blob_id:
                raise ValueError("Git blob mismatch: " + name)
        acquired[name] = digest
        dump(a.results / "acquired-assets.json", acquired)
    # Local-dir download bookkeeping is not part of the installed runtime.
    cache = checkpoints / ".cache"
    if cache.exists():
        shutil.rmtree(cache)
    # Use the actual venv layout, not a Linux path on Windows. The
    # manifest still binds the exact interpreter and independent runtime files.
    if Path(sys.prefix).resolve() != a.root.resolve():
        raise ValueError("Preparation must run in the selected isolated venv.")
    package = Path(sysconfig.get_path("purelib")).absolute()
    python_relative = Path(sys.executable).absolute().relative_to(a.root).as_posix()
    package_relative = package.relative_to(a.root).as_posix()
    if sys.platform == "win32":
        expected_layout = ("Scripts/python.exe", "Lib/site-packages")
    else:
        expected_layout = ("bin/python", "lib/python3.11/site-packages")
    if (python_relative, package_relative) != expected_layout:
        raise ValueError("Unexpected qualification runtime layout.")
    # Upstream _sync_model_code_files explicitly overwrites publisher Python.
    # Perform the same reconciliation before manifest creation, from the exact
    # source pin only; the worker's runtime read-only admission is unchanged.
    staged = stage_reviewed_code(package, checkpoints, expected_code)
    dump(a.results / "staged-reviewed-code.json", dict(source_revision=PIN, files=staged))
    # CPython venv on Linux creates a lib64 alias even with --copies.
    alias = a.root / "lib64"
    if alias.is_symlink() and alias.resolve() == a.root / "lib":
        alias.unlink()
    inventory = {}
    size = 0
    for p in sorted(a.root.rglob("*")):
        st = p.lstat()
        if stat.S_ISDIR(st.st_mode):
            continue
        if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
            raise ValueError("Non-independent runtime file: " + str(p.relative_to(a.root)))
        inventory[p.relative_to(a.root).as_posix()] = sha(p)
        size += st.st_size
    manifest_path = a.root / "manifest.json"
    dump(manifest_path, dict(schema_version=1, engine="ace-step", model_id=REPO,
        revision=REVISION, license="MIT", license_accepted=True, trusted_weights=True,
        personal_noncommercial=True, files=inventory, settings=dict(
            source_revision=PIN, python=python_relative, package_dir=package_relative,
            model_name=COMPONENTS[0], device="cpu", threads=4, inference_steps=8,
            chunk_seconds=10, timeout_seconds=1800,
            output_rights_notice="Disposable synthetic evaluation only; no redistribution approval.")))
    m = LocalModelManifest.load(manifest_path, engine="ace-step")
    music._verify_music_manifest(m, lambda: False)
    music._music_profile(m, "ace-step")
    dump(a.results / "preflight.json", dict(status="PASS", revision=REVISION,
        source_revision=PIN, files=len(inventory), bytes=size, manifest_sha256=m.manifest_sha256,
        rights="Test-only; full redistribution NOT_RUN"))
    print("Exact independent runtime preflight PASS", flush=True)

def render(a):
    import resource  # Linux network-namespace qualification only.
    from carr_library.audio import music
    from carr_library.audio.model_manifest import LocalModelManifest
    if not a.parent_netns or os.readlink("/proc/self/ns/net") == a.parent_netns:
        raise RuntimeError("Distinct OS network namespace required.")
    # Force safe tensor-only torch.load for the pinned silence latent; no pickle
    # fallback if the official asset cannot be loaded with this restriction.
    if os.environ.get("TORCH_FORCE_WEIGHTS_ONLY_LOAD") != "1":
        raise RuntimeError("Explicit safe Torch load policy required.")
    m = LocalModelManifest.load(a.root / "manifest.json", engine="ace-step")
    output = a.work / "synthetic.wav"
    a.work.mkdir()
    args = dict(duration=11, mood="calm", tempo=100, seed=42, engine="ace-step",
        ffmpeg=str(Path(shutil.which("ffmpeg")).resolve()), gain=.8,
        sample_rate=48000, manifest=m, max_output_bytes=4*1024**2,
        description="Original instrumental piano and strings, no vocals.")
    stopped = False
    def status(message):
        nonlocal stopped
        print(message, flush=True)
        if message.startswith("Music chunk 1 of 2 verified;"):
            stopped = True
    start = time.monotonic()
    try:
        music.render_music(output, **args, cancelled=lambda: stopped, on_status=status)
    except InterruptedError:
        if not stopped or output.exists():
            raise
    else:
        raise RuntimeError("Cancellation after first actual chunk was not observed.")
    state = a.work / "synthetic.music-work/state.json"
    first = a.work / "synthetic.music-work/part-00000000.wav"
    state_data = json.loads(state.read_text())
    first_hash = sha(first)
    if set(state_data["chunks"]) != {"0"} or state_data["chunks"]["0"]["sha256"] != first_hash:
        raise RuntimeError("First verified actual checkpoint missing.")
    with wave.open(str(first), "rb") as w:
        if w.getnframes() != 480000 or w.getframerate() != 48000 or w.getnchannels() != 1 or w.getsampwidth() != 2:
            raise ValueError("First native chunk geometry differs.")
        if not any(w.readframes(w.getnframes())):
            raise ValueError("First actual chunk is digital silence.")
    first_seconds = time.monotonic() - start
    dump(a.results / "first-chunk.json", dict(status="PASS", frames=480000,
        sha256=first_hash, cancelled=True, elapsed_seconds=first_seconds,
        peak_child_rss_kib=resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss,
        tested_sha=a.tested_sha, network_isolated=True))
    start = time.monotonic()
    result = music.render_music(output, **args, on_status=lambda s: print(s, flush=True))
    elapsed = time.monotonic() - start
    p = result["provenance"]
    if p["engine"] != "ace-step" or p["chunks"] != 2 or p["reused_chunks"] != 1 or sha(first) != first_hash:
        raise ValueError("Resume did not reuse the actual retained first chunk.")
    with wave.open(str(output), "rb") as w:
        if (w.getnframes(), w.getframerate(), w.getnchannels(), w.getsampwidth()) != (528000, 48000, 1, 2):
            raise ValueError("Final native PCM geometry differs.")
        if not any(w.readframes(w.getnframes())):
            raise ValueError("Final actual output is digital silence.")
    proc = subprocess.run([args["ffmpeg"], "-hide_banner", "-nostdin", "-i", str(output),
        "-af", "loudnorm=I=-18:TP=-1:LRA=11:print_format=json", "-f", "null", "-"],
        capture_output=True, text=True, timeout=60, check=True)
    metrics = json.loads(proc.stderr[proc.stderr.rfind("{"):proc.stderr.rfind("}")+1])
    lufs, peak = float(metrics["input_i"]), float(metrics["input_tp"])
    if not math.isfinite(lufs) or not math.isfinite(peak):
        raise ValueError("Actual PCM loudness or peak is unmeasurable.")
    dump(a.results / "acceptance.json", dict(status="PASS", tested_sha=a.tested_sha,
        actual_ace_step_inference="PASS", cancellation="PASS", resume="PASS",
        first_chunk_sha256=first_hash, final_sha256=sha(output), frames=528000,
        sample_rate=48000, elapsed_first_seconds=first_seconds, elapsed_resume_seconds=elapsed,
        realtime_factor=(first_seconds+elapsed)/11, child_peak_rss_kib=resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss,
        integrated_lufs=lufs, true_peak_dbtp=peak, manifest_sha256=m.manifest_sha256,
        listening="NOT_RUN", windows="NOT_RUN", nvda="NOT_RUN",
        long_neural_composition="NOT_RUN", neural_continuity="NOT_RUN",
        network_isolated=True, model_revision=REVISION, source_revision=PIN))
    print("Actual two-window ACE-Step CPU render and resume PASS", flush=True)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("prepare", "render"))
    for name in ("source-root", "root", "results", "work"):
        parser.add_argument("--"+name, type=Path, required=True)
    parser.add_argument("--parent-netns", default="")
    parser.add_argument("--tested-sha", required=True)
    a = parser.parse_args()
    for name in ("source_root", "root", "results", "work"):
        setattr(a, name, getattr(a, name).absolute())
    a.results.mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(a.source_root / "src"))
    (prepare if a.phase == "prepare" else render)(a)

if __name__ == "__main__":
    main()
