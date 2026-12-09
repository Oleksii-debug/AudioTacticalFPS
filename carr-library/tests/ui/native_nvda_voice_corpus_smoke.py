"""Actual NVDA/eSpeak on disposable VoiceWorkshop corpus review; diagnostic only.

Reuses the signed owned source runtime, isolated profile, native corpus probe,
audio capture, session observer and cleanup from the existing reader/research routes.
No installed product, physical keyboard, microphone, candidate playback or hearing claim.
"""
from argparse import ArgumentParser
from contextlib import ExitStack
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import traceback

sys.path.insert(0, str(Path(__file__).resolve().parent))
import native_nvda_research_smoke as research


class SpeechObserver:
    def __init__(self, support, path, pid, report):
        self.support, self.path, self.pid, self.report = support, path, pid, report

    def mark(self):
        return len(self.support.read_events(self.path))

    def await_focus(self, marker, hwnd, name, pump):
        """Require a fresh NVDA focus visit before issuing the next OS command."""
        def ready():
            rows = self.support.read_events(self.path)[marker:]
            visits = [row for row in rows if row.get("kind") == "focus"]
            if not visits:
                return False
            last = visits[-1]
            return (last.get("pid") == self.pid
                    and last.get("process_id") == os.getpid()
                    and last.get("window_handle") == hwnd
                    and last.get("name") == name)
        if not pump(ready, 10):
            raise AssertionError("No fresh owned NVDA action focus for " + repr(name))

    def require(self, marker, hwnd, name, phrases, pump):
        evidence = {}
        def same_focus(obj):
            return (obj.get("process_id") == os.getpid()
                    and obj.get("window_handle") == hwnd and obj.get("name") == name)
        def norm(value):
            return " ".join(value.casefold().split())
        def ready():
            rows = self.support.read_events(self.path)[marker:]
            for index, focus in enumerate(rows):
                if (focus.get("kind") != "focus" or focus.get("pid") != self.pid
                        or not same_focus(focus)):
                    continue
                speech = []
                # Never assemble an utterance across a different focus visit or
                # credit another action's synthesis completion.
                for row in rows[index + 1:]:
                    if row.get("pid") != self.pid:
                        break
                    kind = row.get("kind")
                    if kind in ("focus", "observer_stopped"):
                        break
                    if kind == "synth_speech":
                        if row.get("synth") != "espeak" or not same_focus(row.get("focus", {})):
                            break
                        speech.append(row)
                    if kind == "synth_done":
                        if row.get("synth") != "espeak":
                            break
                        if not speech:
                            continue
                        joined = norm(" ".join(item["text"] for item in speech))
                        if all(norm(phrase) in joined for phrase in phrases):
                            evidence.update(marker=marker, hwnd=hwnd, name=name, phrases=phrases,
                                            focus_sequences=[focus["sequence"]],
                                            speech_sequences=[item["sequence"] for item in speech],
                                            synth_done_sequence=row["sequence"])
                            return True
                        # A completed but nonmatching batch cannot contribute
                        # words to a later completion in the same focus visit.
                        speech.clear()
            return False
        if not pump(ready, 20):
            raise AssertionError("No fresh owned NVDA/eSpeak completion for " + repr(phrases))
        self.report["speech_checks"].append(evidence)
        print("PASS actual NVDA speech: " + repr(phrases), flush=True)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--receipt", type=Path, required=True)
    parser.add_argument("--source-commit", required=True)
    parser.add_argument("--language", choices=("en", "uk"), required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    report = dict(status="FAIL", source_commit=args.source_commit, language=args.language,
                  physical_keyboard="NOT_RUN", manual_listening="NOT_RUN",
                  tactile_braille="NOT_RUN", candidate_audio="NOT_RUN",
                  native_file_picker="NOT_RUN", application_install="NOT_RUN",
                  application_build="NOT_RUN", speech_checks=[], failures=[])
    resources = ExitStack()
    support = research.owned_source_support()
    process = native = capture = sampler = events = endpoint = None
    capture_started = False

    def failed():
        report["failures"].append(traceback.format_exc())

    try:
        receipt, runner_temp, executable = support.admit_owned_runtime(
            args.receipt, args.source_commit)
        endpoint = support.selected_render_endpoint(receipt)
        report.update(support.application_identity("source", require_uninstalled=True))
        private = Path(resources.enter_context(
            TemporaryDirectory(prefix="resonance-nvda-corpus-", dir=runner_temp)))
        resources.enter_context(support.isolated_product_locations(private))
        native = support.native_functions()
        support.require_no_nvda(native)
        report["initial_product_modules"] = research.bind_owned_imports(support, "source")
        report.update(runtime_receipt=receipt, selected_render_endpoint=endpoint,
                      product_pid=os.getpid(), probe_sha256=sha256(Path(__file__).read_bytes()).hexdigest())
        from probe_native_voice_corpus import test_native_corpus_review_provider_and_keys
        process, events, identity = research.start_nvda(
            executable.parent, output / "profile", output / "nvda.log", "espeak",
            event_reader=support.read_events, output_device=endpoint["endpoint_id"],
            ui_language=args.language)
        report["nvda"] = identity
        report["profile_sha256"] = sha256((output / "profile" / "nvda.ini").read_bytes()).hexdigest()
        capture = support.create_render_capture(receipt, output / "corpus-nvda.wav")
        capture.__enter__()
        capture_started = True
        support.record_capture_boundary(report, "start")
        sampler = support.start_audio_sampler(process, endpoint["endpoint_id"], private, output, report)
        fixture = private / "synthetic-corpus"
        fixture.mkdir()
        observer = SpeechObserver(support, events, process.pid, report)
        test_native_corpus_review_provider_and_keys(fixture, args.language, speech_observer=observer)
        support.require(len(report["speech_checks"]) == 8, "All eight fresh native status/state utterances required (including controlled media refusal, Stop and timeout).")
        report["product_modules"] = support.module_origins(
            "source", required_modules=("bootstrap", "carr_library.audio.voiceworkshop_review",
                                        "carr_library.ui.voice_corpus_dialog",
                                        "carr_library.ui.operation_progress",
                                        "carr_library.audio.player"))
        report["native_corpus_route"] = "PASS"
        report["controlled_media_admission"] = "PASS"
    except BaseException:
        failed()
    finally:
        if capture is not None:
            try:
                if capture_started:
                    support.record_capture_boundary(report, "end")
                    capture.__exit__(None, None, None)
                report["loopback_render_audio"] = capture.evidence()
                support.require(capture_started and capture.error is None
                                and capture.packet_count >= 10 and capture.nonzero_packets >= 10
                                and capture.path.is_file(), "No qualified non-silent loopback PCM.")
            except BaseException:
                failed()
        if sampler is not None:
            try:
                sampler.collect()
            except BaseException:
                failed()
        if process is not None:
            try:
                report["nvda_shutdown"] = {}
                support.shutdown_owned_nvda(process, native, report["nvda_shutdown"])
            except BaseException:
                failed()
            finally:
                try:
                    from carr_library.audio.capture_process import stop_owned_process
                    stop_owned_process(process)
                except BaseException:
                    failed()
        if events is not None:
            try:
                rows = support.read_events(events, complete=True)
                support.require(rows and rows[-1].get("kind") == "observer_stopped"
                                and all(row.get("pid") == process.pid for row in rows),
                                "Incomplete or foreign NVDA transcript.")
                support.require(rows[-1].get("configured_output_device") == endpoint["endpoint_id"],
                                "The selected endpoint changed.")
                support.validate_voice(rows[-1], args.language)
                report.update(transcript_sha256=sha256(events.read_bytes()).hexdigest(),
                              transcript_records=len(rows))
                support.application_identity("source", require_uninstalled=True)
            except BaseException:
                failed()
        try:
            resources.close()
        except BaseException:
            failed()
        if not report["failures"] and report.get("native_corpus_route") == "PASS":
            report["status"] = "PASS"
        (output / "result.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                                            encoding="utf-8")
        print(json.dumps({"status": report["status"], "language": args.language,
                          "speech_checks": len(report["speech_checks"]),
                          "failures": report["failures"]}, ensure_ascii=False), flush=True)
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
