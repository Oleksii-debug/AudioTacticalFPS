#!/usr/bin/env python3
"""Real Windows CPU ACE-Step qualification, reusing the production renderer.

Run only in the disposable, pinned qualification venv and under verified
per-program outbound firewall rules. No audio, weights, or private data leave
the runner. The sampled tree RSS is not a guaranteed process memory ceiling.
"""
import argparse
from array import array
import ipaddress
import json
import math
import os
from pathlib import Path
import socket
import sys
import threading
import time

from acestep_turbo_inference_qualification import dump, sha, PIN, REVISION


def require_blocked(ip):
    address = ipaddress.IPv4Address(ip)
    if not address.is_global:
        raise ValueError("Expected the public IPv4 address used by the pre-block probe.")
    try:
        connection = socket.create_connection((str(address), 443), timeout=5)
    except OSError as exc:
        return {"status": "BLOCKED", "error": type(exc).__name__}
    with connection:
        raise RuntimeError("The direct external TCP probe unexpectedly connected.")


class TreeRSS:
    def __init__(self):
        import psutil
        self.psutil = psutil
        self.root = psutil.Process()
        self.stop = threading.Event()
        self.peak = 0
        self.samples = 0
        self.missed = 0
        self.thread = threading.Thread(target=self.sample, daemon=True)

    def sample(self):
        while not self.stop.is_set():
            processes = [self.root, *self.root.children(recursive=True)]
            rss = 0
            for proc in processes:
                try:
                    rss += proc.memory_info().rss
                except (self.psutil.NoSuchProcess, self.psutil.AccessDenied):
                    self.missed += 1
            self.peak = max(self.peak, rss)
            self.samples += 1
            self.stop.wait(.5)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *_):
        self.stop.set()
        self.thread.join()

    def receipt(self):
        if not self.samples or not self.peak:
            raise RuntimeError("No memory samples were collected.")
        return dict(sample_interval_seconds=.5, samples=self.samples,
                    missed_process_reads=self.missed, sampled_tree_peak_rss_bytes=self.peak)


def pcm(path, frames, wav_info):
    info = wav_info(path)
    if (info.frames, info.rate, info.channels, info.data_size) != (frames, 48000, 1, frames * 2):
        raise ValueError("Unexpected final PCM geometry.")
    with path.open("rb") as stream:
        stream.seek(info.data_offset)
        samples = array("h", stream.read(info.data_size))
    if sys.byteorder != "little":
        samples.byteswap()
    if len(samples) != frames or not any(samples):
        raise ValueError("Empty, truncated, or silent actual audio.")
    rails = sum(s in (-32768, 32767) for s in samples)
    if rails:
        raise ValueError("Actual PCM includes rail samples.")
    return dict(frames=frames, sample_rate=48000, channels=1, sample_peak=max(map(abs, samples)),
                rail_samples=rails, sha256=sha(path))


def run(a):
    if sys.platform != "win32" or Path(sys.prefix).resolve() != a.root.resolve():
        raise RuntimeError("Native Windows isolated venv required.")
    if any(os.environ.get(k) != "1" for k in ("HF_HUB_OFFLINE", "TRANSFORMERS_OFFLINE", "TORCH_FORCE_WEIGHTS_ONLY_LOAD")):
        raise RuntimeError("Offline and safe tensor-load policy required.")
    blocked = require_blocked(a.blocked_ip)
    dump(a.results / "network-probe.json", blocked)
    from carr_library.audio import music
    from carr_library.audio.ffmpeg import wav_info, measure_loudness
    from carr_library.audio.model_manifest import LocalModelManifest
    import psutil

    manifest = LocalModelManifest.load(a.root / "manifest.json", engine="ace-step")
    if manifest.settings.get("chunk_seconds") != 10 or manifest.settings.get("device") != "cpu":
        raise RuntimeError("Unexpected reviewed qualification profile.")
    if music.ACESTEP_SOURCE != PIN:
        raise RuntimeError("Reviewed upstream source changed.")
    music._verify_music_manifest(manifest, lambda: False)
    music._music_profile(manifest, "ace-step")
    a.work.mkdir()
    target = a.work / "native-windows.wav"
    binary = Path(os.environ["CARR_FFMPEG"]).resolve(strict=True)
    kwargs = dict(duration=11, mood="calm", tempo=100, seed=42, engine="ace-step",
                  ffmpeg=str(binary), gain=.18, sample_rate=48000, manifest=manifest,
                  max_output_bytes=4*1024**2,
                  description="Original instrumental piano and strings, no vocals.")
    calls, transports = [], []
    actual = music._render_acestep_chunk
    convert = music._convert_music_chunk

    def observe(*args, **kw):
        calls.append(dict(frames=kw["frame_count"], rate=kw["sample_rate"], seed=kw["seed"]))
        return actual(*args, **kw)

    def observe_convert(raw, output, **kw):
        info = wav_info(raw, allow_float32=True)
        if info.data_size != info.frames * info.channels * 4:
            raise ValueError("Non-float neural transport.")
        transports.append(dict(frames=info.frames, rate=info.rate, channels=info.channels,
                               bytes_per_sample=4))
        return convert(raw, output, **kw)

    stopped = False
    def status(message):
        nonlocal stopped
        print(message, flush=True)
        if message.startswith("Music chunk 1 of 2 verified;"):
            stopped = True

    music._render_acestep_chunk = observe
    music._convert_music_chunk = observe_convert
    first = a.work / "native-windows.music-work" / "part-00000000.wav"
    state_path = first.parent / "state.json"
    baseline = psutil.virtual_memory()
    start = time.monotonic()
    with TreeRSS() as memory:
        try:
            try:
                music.render_music(target, **kwargs, cancelled=lambda: stopped, on_status=status)
            except InterruptedError:
                if not stopped or target.exists():
                    raise
            else:
                raise RuntimeError("Expected cooperative cancellation after first actual chunk.")
            state = json.loads(state_path.read_text(encoding="utf-8"))
            first_pcm = pcm(first, 480000, wav_info)
            if set(state["chunks"]) != {"0"} or state["chunks"]["0"]["sha256"] != first_pcm["sha256"]:
                raise RuntimeError("Verified checkpoint missing after Stop.")
            dump(a.results / "first-chunk.json", dict(status="PASS", pcm=first_pcm,
                calls=calls, transport=transports, elapsed_seconds=time.monotonic()-start))
            result = music.render_music(target, **kwargs, on_status=lambda s: print(s, flush=True))
        finally:
            music._render_acestep_chunk = actual
            music._convert_music_chunk = convert
    elapsed = time.monotonic() - start
    if [c["frames"] for c in calls] != [480000, 48000] or len(transports) != 2:
        raise RuntimeError("Expected one first chunk and one tail, with no first-chunk recomputation.")
    provenance = result["provenance"]
    if (provenance["engine"] != "ace-step" or provenance["chunks"] != 2
            or provenance["reused_chunks"] != 1 or sha(first) != first_pcm["sha256"]):
        raise RuntimeError("Actual resume did not preserve the first neural chunk.")
    final = pcm(target, 528000, wav_info)
    if provenance["sha256"] != final["sha256"]:
        raise RuntimeError("Published PCM hash differs from provenance.")
    loudness = measure_loudness(target, ffmpeg=str(binary))
    lufs, peak = loudness["integrated_lufs"], loudness["true_peak_dbfs"]
    if lufs is None or peak is None or not math.isfinite(lufs) or not math.isfinite(peak) or peak > -1:
        raise ValueError("Measured final audio fails headroom qualification.")
    dump(a.results / "acceptance.json", dict(status="PASS", tested_sha=a.tested_sha,
        actual_windows_ace_step_inference="PASS", cancellation="PASS", resume="PASS",
        first_chunk=first_pcm, final=final, calls=calls, raw_transport=transports,
        elapsed_seconds=elapsed, realtime_factor=elapsed/11, integrated_lufs=lufs,
        true_peak_dbtp=peak, memory=memory.receipt(), system_memory_total_bytes=baseline.total,
        system_memory_available_before_bytes=baseline.available,
        model_revision=REVISION, source_revision=PIN, manifest_sha256=manifest.manifest_sha256,
        scoped_outbound_block_probe=blocked, listening="NOT_RUN", nvda="NOT_RUN",
        long_single_call_windows="NOT_RUN", redistribution="NOT_RUN"))
    print("RES05_WINDOWS_ACTUAL_ACE_STEP_CANCEL_RESUME_PASS", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source-root", "root", "results", "work"):
        parser.add_argument("--"+name, type=Path, required=True)
    parser.add_argument("--blocked-ip", required=True)
    parser.add_argument("--tested-sha", required=True)
    a = parser.parse_args()
    for name in ("source_root", "root", "results", "work"):
        setattr(a, name, getattr(a, name).absolute())
    a.results.mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(a.source_root / "src"))
    run(a)


if __name__ == "__main__":
    main()
