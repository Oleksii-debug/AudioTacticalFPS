"""Installed Windows live-reader fresh and retained-choice qualification.

Uses the existing native scenario unchanged after its reviewed readiness repair.
This is not hardware playback, NVDA, or speech-quality acceptance.
"""
from __future__ import annotations

import argparse
from hashlib import sha1, sha256
import json
import os
from pathlib import Path
import runpy
import sys
import traceback
from types import SimpleNamespace

APP_COMMIT = "40a08a18e8a8e3a0015772be4c4caa520f004896"
APP_TREE = "23588b5dc40f56c55212aa80db1ff586567489ee"
ADMISSION = "carr-library/scripts/qualify_live_reader_installed_identity.py"
ADMISSION_BLOB = "019f42b2cd83e7219fecc2443bbc811bab238113"
PROBE = "carr-library/scripts/windows_live_reading_smoke.py"
PROBE_BLOB = "208720cb3ee06e08973ca334939307250b45ff9a"
POLICY = "carr-library/tests/ui/test_audio_native_probe_policy.py"
POLICY_BLOB = "d451a35982769876226703b68162d43ff48bbcde"
ORIGINAL_PROBE = "a1445f26dfaae2dfa9c06a5d7aedfbbfc466d15e"
SEQUENCE = (("fresh-en", "en", "fresh"), ("retained-en", "en", "restored"),
            ("retained-uk", "uk", "restored"))


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def blob(raw):
    return sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()


def save(path, value):
    raw = (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")
    require(len(raw) <= 4 * 1024 * 1024, "Evidence exceeds its bound.")
    with Path(path).open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())


def tools(args):
    path = args.qualification_root / ADMISSION
    require(blob(path.read_bytes()) == ADMISSION_BLOB, "Installed admission source changed.")
    shared = runpy.run_path(str(path), run_name="live_reader_installed_admission")
    shared["source_identity"](args)
    shared["committed"](args.qualification_root, args.qualification_commit,
                        Path(__file__).resolve().relative_to(args.qualification_root).as_posix())
    for name, expected in ((PROBE, PROBE_BLOB), (POLICY, POLICY_BLOB)):
        raw = shared["committed"](args.qualification_root, args.qualification_commit, name)
        require(blob(raw) == expected, "The native probe or complete source contracts changed.")
    original = shared["committed"](args.source_root.parent, APP_COMMIT, PROBE)
    require(blob(original) == ORIGINAL_PROBE, "The original application qualification helper changed.")
    return shared


def origins(args):
    site = (args.bundle / ".venv/Lib/site-packages").resolve(strict=True)
    rows = {}
    for name, module in tuple(sys.modules.items()):
        if not (name == "carr_library" or name.startswith("carr_library.")
                or name == "bootstrap" or name.startswith("bootstrap.")):
            continue
        file = getattr(module, "__file__", None)
        if file is None:
            paths = [Path(value).resolve(strict=True) for value in getattr(module, "__path__", ())]
            require(paths == [site.joinpath(*name.split("."))],
                    "A namespace origin escaped the exact installed directory.")
            rows[name] = {"namespace": paths[0].relative_to(site).as_posix()}
        else:
            path = Path(file).resolve(strict=True)
            require(path.is_relative_to(site), "A loaded application module escaped installed CORE.")
            rows[name] = {"path": path.relative_to(site).as_posix(),
                          "sha256": sha256(path.read_bytes()).hexdigest()}
    require("carr_library.ui.live_reading" in rows, "The actual installed live-reader UI was not imported.")
    return rows


def child(args, shared):
    before = shared["installed_identity"](args)
    from carr_library.native_runtime import activate_bundled_runtime
    handle = activate_bundled_runtime()
    require(handle is not None, "The verified private native runtime is required.")
    from carr_library.audio.runtime import resolve_ffmpeg
    from carr_library import preferences
    require(resolve_ffmpeg().samefile(args.ffmpeg), "The native scenario selected another FFmpeg.")
    prior = preferences.selected_live_reader()
    require((prior is None) == (args.expected_state == "fresh"),
            "The fresh or retained native preference precondition differs.")
    arguments = sys.argv
    try:
        sys.argv = [str(args.qualification_root / PROBE), "--native", "--ui-language", args.locale]
        try:
            runpy.run_path(sys.argv[0], run_name="__main__")
        except SystemExit as error:
            require(error.code in (None, 0), "The complete native live-reader scenario failed.")
    finally:
        sys.argv = arguments
    selected = preferences.selected_live_reader()
    require(selected is not None, "The explicit native choice was not persisted.")
    if prior is not None:
        require(selected == prior, "Repeated native qualification changed the saved explicit choice.")
    after = shared["installed_identity"](args)
    require(after == before, "The installed application changed during native use.")
    save(args.output / (args.case + "-binding.json"),
         {"status": "PASS", "case": args.case, "locale": args.locale,
          "expected_initial_choice": args.expected_state, "installed": before,
          "preference_before": prior, "preference_after": selected,
          "loaded_origins": origins(args)})
    print("PASS: complete installed live-reader byte binding before and after", flush=True)


def parent(args, shared):
    require(not args.output.exists(), "The native evidence directory must be new.")
    args.output.mkdir(parents=True)
    before = shared["installed_identity"](args)
    from carr_library.native_runtime import activate_bundled_runtime
    handle = activate_bundled_runtime()
    require(handle is not None, "The verified private native runtime is required.")
    from carr_library.audio.capture_process import run_process
    from carr_library.audio.capture_types import AudioBudget

    network = [shared["network_probe"](path) for path in
               (Path(sys.executable), Path(sys._base_executable))]
    original_audio = {str(path): sha256(path.read_bytes()).hexdigest() for path in
                      (args.ffmpeg, args.ffmpeg.with_name("ffprobe.exe"),
                       args.ffmpeg.with_name("ffmpeg-runtime.json"))}
    environment = {key: value for key, value in os.environ.items()
                   if key.upper() not in ("PYTHONPATH", "PYTHONHOME", "SSLKEYLOGFILE",
                                          "FFREPORT", "GH_TOKEN", "GITHUB_TOKEN")}
    environment["CARR_FFMPEG"] = str(args.ffmpeg)
    results, previous = [], None
    for case, locale, expected in SEQUENCE:
        command = [sys.executable, "-I", "-B", "-X", "utf8", str(Path(__file__).resolve()),
                   "--source-root", str(args.source_root),
                   "--qualification-root", str(args.qualification_root),
                   "--qualification-commit", args.qualification_commit,
                   "--bundle", str(args.bundle), "--source-proof", str(args.source_proof),
                   "--source-proof-sha256", args.source_proof_sha256,
                   "--output", str(args.output), "--ffmpeg", str(args.ffmpeg),
                   "--child", "--case", case, "--locale", locale, "--expected-state", expected]
        result = run_process(command, cwd=str(args.output), env=environment,
                             budget=AudioBudget(timeout=120, max_log_bytes=16 * 1024 * 1024),
                             owned_tree=True, allow_failure=True)
        logs = {}
        for label, data in (("stdout", result.stdout), ("stderr", result.stderr)):
            raw = data if isinstance(data, bytes) else data.encode("utf-8")
            require(len(raw) <= 16 * 1024 * 1024, "Native child evidence exceeded its bound.")
            target = args.output / (case + "-" + label + ".txt")
            with target.open("xb") as stream:
                stream.write(raw)
                stream.flush()
                os.fsync(stream.fileno())
            logs[label] = {"name": target.name, "bytes": len(raw), "sha256": sha256(raw).hexdigest()}
        print((result.stdout.decode("utf-8") if isinstance(result.stdout, bytes) else result.stdout),
              end="", flush=True)
        require(result.returncode == 0, "The owned native scenario failed: " + case)
        raw = result.stdout.decode("utf-8") if isinstance(result.stdout, bytes) else result.stdout
        reports = [json.loads(line) for line in raw.splitlines()
                   if line.startswith("{") and '"native_controls"' in line]
        require(len(reports) == 1, "The native scenario report is missing or ambiguous.")
        report = reports[0]
        require(report["status"] == "PASS" and report["native_controls"] == "EXECUTED"
                and report["ui_language"] == locale
                and report["actual_sapi_pcm"]["initial_choice"] == expected,
                "The actual fresh or retained native state differs.")
        require(report["actual_sapi_pcm"]["frames"] > 0
                and report["actual_sapi_pcm"]["controlled_frames"] > 0,
                "Actual original and transformed SAPI PCM are required.")
        require(all(report[name] == "NOT_RUN" for name in
                    ("physical_playback", "physical_keyboard", "nvda")),
                "The probe broadened its native acceptance claim.")
        binding = json.loads((args.output / (case + "-binding.json")).read_text(encoding="utf-8"))
        require(binding["installed"] == before and binding["preference_before"] == previous,
                "The repeated child did not consume the exact preceding explicit settings.")
        previous = binding["preference_after"]
        results.append({"case": case, "native": report, "binding": binding, "logs": logs})
    require({str(path): sha256(path.read_bytes()).hexdigest() for path in
             (args.ffmpeg, args.ffmpeg.with_name("ffprobe.exe"),
              args.ffmpeg.with_name("ffmpeg-runtime.json"))} == original_audio,
            "The admitted FFmpeg files changed.")
    require(shared["installed_identity"](args) == before, "Installed bytes changed after all native cases.")
    save(args.output / "qualification.json",
         {"status": "PASS", "application_commit": APP_COMMIT, "application_tree": APP_TREE,
          "qualification_commit": args.qualification_commit, "installed": before,
          "network_probes": network, "audio_files": original_audio, "cases": results,
          "original_per_scenario_seconds": 90, "owned_child_seconds": 120,
          "physical_playback": "NOT_RUN", "physical_keyboard": "NOT_RUN", "nvda": "NOT_RUN"})
    print("PASS: installed fresh EN and retained EN/UK live-reader workflows", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source-root", "qualification-root", "qualification-commit", "bundle",
                 "source-proof", "source-proof-sha256", "output", "ffmpeg"):
        parser.add_argument("--" + name, required=True)
    parser.add_argument("--child", action="store_true")
    parser.add_argument("--case", choices=[row[0] for row in SEQUENCE])
    parser.add_argument("--locale", choices=("en", "uk"))
    parser.add_argument("--expected-state", choices=("fresh", "restored"))
    args = parser.parse_args()
    for name in ("source_root", "qualification_root", "bundle", "source_proof", "ffmpeg"):
        setattr(args, name, Path(getattr(args, name)).resolve(strict=True))
    args.output = Path(args.output).absolute()
    if args.child:
        require((args.case, args.locale, args.expected_state) in SEQUENCE,
                "The child case must be one exact declared observation.")
        require(args.output.is_dir(), "The parent evidence directory is missing.")
    else:
        require(args.case is args.locale is args.expected_state is None, "Internal child options are invalid.")
    shared = tools(args)
    try:
        child(args, shared) if args.child else parent(args, shared)
    except BaseException:
        if args.output.is_dir():
            target = args.output / (("failure-" + args.case) if args.child else "failure")
            target = target.with_suffix(".txt")
            with target.open("x", encoding="utf-8") as stream:
                stream.write(traceback.format_exc())
                stream.flush()
                os.fsync(stream.fileno())
        raise
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
