"""Run conservative language switching on the live decoder, for qualification.

No corpus label, reference, or expected language is passed to the policy.
The supplied private worker remains unchanged pending its own qualification.
"""
from contextlib import ExitStack
import io
import math
import wave

RATE = 16000
MIN_CONFIDENCE = 0.8
MIN_SPAN_FRAMES = RATE
TOLERANCE = 0.020000001


def digital_silence(pcm, frames):
    """Only exact zero PCM qualifies; quiet or VAD-negative speech does not."""
    if type(pcm) is not bytes or type(frames) is not int or frames <= 0:
        raise ValueError("Invalid bound PCM.")
    with wave.open(io.BytesIO(pcm), "rb") as source:
        if (source.getnchannels(), source.getsampwidth(), source.getframerate(),
                source.getcomptype(), source.getnframes()) != (1, 2, RATE, "NONE", frames):
            raise ValueError("Invalid bound PCM geometry.")
        raw = source.readframes(frames)
    if len(raw) != 2 * frames:
        raise ValueError("Incomplete bound PCM.")
    return not any(raw)


def context_partition_spans(raw, frames, helper):
    """Preserve all PCM around a plausible language transition.

    Select the largest actual inter-VAD pause with enough detected speech
    on both sides. Retain every original sample in two contiguous chunks,
    rather than cutting each utterance to the VAD start/end. No transcript,
    language label, known concatenation gap, or reference enters selection.
    If no eligible gap exists, return no split and keep the original route.
    """
    helper.validate_spans(raw, frames)
    total = sum(span["end"] - span["start"] for span in raw)
    left = 0
    best_gap = 0
    boundary = None
    for before, after in zip(raw, raw[1:]):
        left += before["end"] - before["start"]
        gap = after["start"] - before["end"]
        if left < MIN_SPAN_FRAMES or total - left < MIN_SPAN_FRAMES:
            continue
        if gap > best_gap:
            best_gap = gap
            boundary = before["end"] + gap // 2
    if boundary is None:
        return []
    return [{"start": 0, "end": boundary}, {"start": boundary, "end": frames}]


def eligible_spans(spans):
    return len(spans) >= 2 and all(
        s["end"] - s["start"] >= MIN_SPAN_FRAMES for s in spans
    )


def accept_switch(receipt, summary, frames):
    if not eligible_spans(receipt) or summary["chunk_boundary_check"] != "PASS":
        return False
    if any(s["end"] > frames / RATE + TOLERANCE for s in summary["segments"]):
        return False
    languages = set()
    for span in receipt:
        prob = span["language_probability"]
        if (type(prob) not in (int, float) or not math.isfinite(prob)
                or not MIN_CONFIDENCE <= prob <= 1
                or not any(s["text"].strip() for s in span["segments"])):
            return False
        languages.add(span["language"])
    return len(languages) > 1


def silence_result(frames):
    return {"segments": [], "duration": frames / RATE, "detected_language": "und",
            "language_probability": 0.0, "inference_completed": False, "decoder_calls": 0}


def _probe_value(language, probability):
    if (type(language) is not str or not language or type(probability) not in (int, float)
            or not math.isfinite(probability) or not 0 <= probability <= 1):
        raise ValueError("Invalid language-detection metadata.")


def probe_spans(decoded, bounded, detect_language):
    """Use only the language head, stopping at the first uncertain span."""
    probes = []
    for span in bounded:
        language, probability, _distribution = detect_language(
            audio=decoded[span["start"]:span["end"]], vad_filter=False,
            language_detection_segments=1)
        _probe_value(language, probability)
        probes.append({**span, "language": language, "probability": probability})
        if probability < MIN_CONFIDENCE:
            break
    return probes


def probe_allows_split(probes, bounded):
    """Validate the exact prefix and stopping rule independently of the model."""
    if type(probes) is not list or len(probes) > len(bounded):
        raise ValueError("Invalid language-probe inventory.")
    for i, probe in enumerate(probes):
        if (type(probe) is not dict or set(probe) != {"start", "end", "language", "probability"}
                or {k: probe[k] for k in ("start", "end")} != bounded[i]):
            raise ValueError("Invalid language-probe span.")
        _probe_value(probe["language"], probe["probability"])
        if probe["probability"] < MIN_CONFIDENCE:
            if i != len(probes) - 1:
                raise ValueError("Detection continued after uncertainty.")
            return False
    if len(probes) != len(bounded):
        raise ValueError("Incomplete confident language-probe inventory.")
    return len({p["language"] for p in probes}) > 1


def lazy_split(decoded, bounded, transcribe, helper, beam_size):
    """Reuse the eager metadata and the original lazy segment iterator.

    On rejection, close all unconsumed iterators before the full-file fallback.
    This is qualification-only; the pinned model implementation must be lazy.
    """
    probes, prepared = [], []
    with ExitStack() as cleanup:
        for span in bounded:
            start, end = span["start"], span["end"]
            generated, info = transcribe(decoded[start:end], language=None, task="transcribe",
                beam_size=beam_size, vad_filter=False, multilingual=False,
                condition_on_previous_text=False)
            close = getattr(generated, "close", None)
            if callable(close):
                cleanup.callback(close)
            helper.validate_span_info(info, start, end, beam_size)
            _probe_value(info.language, info.language_probability)
            probes.append({**span, "language": info.language, "probability": info.language_probability})
            prepared.append((generated, info))
            if info.language_probability < MIN_CONFIDENCE:
                break
        if not probe_allows_split(probes, bounded):
            return probes, []
        ready = iter(prepared)

        def reuse_prepared(audio, **kwargs):
            # decode_spans traverses the same bounded inventory in order and
            # validates original decoder metadata again before consumption.
            return next(ready)

        attempted = helper.decode_spans(decoded, bounded, reuse_prepared, beam_size=beam_size)
        return probes, attempted


def run_route(pcm, *, frames, selected, decode_audio, detect_spans, transcribe,
              decode_unsplit, helper, beam_size, detect_language=None, lazy_preflight=False):
    """Select a path while decoding, rather than choosing an offline scored result.

    Manual selection gets one original call; automatic split is attempted only
    for bounded multi-span input. An accepted split skips the full-file decode.
    Ambiguous or unsuitable split output falls back to one full-file decode.
    Invalid engine metadata propagates as a failure, never silently retries.
    """
    if lazy_preflight and detect_language is not None:
        raise ValueError("Choose only one language preparation strategy.")
    raw = pcm.getvalue()
    if type(selected) is not str or not selected:
        raise ValueError("Invalid selected language.")
    zero = digital_silence(raw, frames)
    receipt = {"decision": "baseline", "raw_vad_spans": [], "attempted_spans": [],
               "total_decoder_calls": 0, "language_probes": [], "language_probe_calls": 0}
    if selected == "auto":
        if zero:
            return {**receipt, "decision": "digital-silence", "result": silence_result(frames)}
        decoded = decode_audio(io.BytesIO(raw), sampling_rate=RATE)
        if len(decoded) != frames:
            raise ValueError("Decoded PCM geometry changed.")
        spans = detect_spans(decoded)
        receipt["raw_vad_spans"] = spans
        bounded = helper.extend_span_tails(spans, frames)
        eligible = eligible_spans(bounded)
        prepared_attempts = None
        if eligible and lazy_preflight:
            probes, prepared_attempts = lazy_split(decoded, bounded, transcribe, helper, beam_size)
            receipt["language_probes"] = probes
            receipt["language_probe_calls"] = len(probes)
            eligible = probe_allows_split(probes, bounded)
        if eligible and detect_language is not None:
            probes = probe_spans(decoded, bounded, detect_language)
            receipt["language_probes"] = probes
            receipt["language_probe_calls"] = len(probes)
            eligible = probe_allows_split(probes, bounded)
        if eligible:
            attempted = (prepared_attempts if lazy_preflight else
                         helper.decode_spans(decoded, bounded, transcribe, beam_size=beam_size))
            summary = helper.summarize_spans(attempted, frames)
            receipt["attempted_spans"] = attempted
            receipt["total_decoder_calls"] = len(attempted)
            if (accept_switch(attempted, summary, frames)
                    and ((detect_language is None and not lazy_preflight) or
                         [p["language"] for p in receipt["language_probes"]] ==
                         [s["language"] for s in attempted])):
                return {**receipt, "decision": "split", "result": summary}
    baseline = decode_unsplit(transcribe, io.BytesIO(raw), frames=frames,
                              selected=selected, vad_filter=False, multilingual=False)
    return {**receipt, "total_decoder_calls": receipt["total_decoder_calls"] + 1,
            "result": baseline}


def verify_route(route, *, pcm, frames, selected, helper, preflight=False):
    """Reconstruct selection and call accounting from the actual runtime receipt.

    The caller independently validates full-file decoder observations using
    the existing unsplit observation contract; no acoustic score is used here.
    """
    if type(route) is not dict or set(route) != {
            "decision", "raw_vad_spans", "attempted_spans", "total_decoder_calls", "result",
            "language_probes", "language_probe_calls"}:
        raise ValueError("Invalid runtime route receipt.")
    raw, attempted = route["raw_vad_spans"], route["attempted_spans"]
    if type(raw) is not list or type(attempted) is not list:
        raise ValueError("Invalid runtime span receipt.")
    probes = route["language_probes"]
    if (type(probes) is not list or type(route["language_probe_calls"]) is not int
            or route["language_probe_calls"] != len(probes)):
        raise ValueError("Invalid language-probe call accounting.")
    result = route["result"]
    zero = digital_silence(pcm.getvalue(), frames)
    decision, calls = "baseline", 1
    if selected != "auto":
        if raw or attempted or probes:
            raise ValueError("Manual language must not run VAD switching.")
    elif zero:
        if raw or attempted or probes or result != silence_result(frames):
            raise ValueError("Digital silence must not fabricate inference.")
        decision, calls = "digital-silence", 0
    else:
        bounded = helper.extend_span_tails(raw, frames)
        eligible = eligible_spans(bounded)
        if eligible and preflight:
            eligible = probe_allows_split(probes, bounded)
        elif probes:
            raise ValueError("Unexpected language-probe inventory.")
        if eligible:
            if bounded != [{"start": s["start"], "end": s["end"]} for s in attempted]:
                raise ValueError("Runtime did not decode the bounded spans.")
            summary = helper.summarize_spans(attempted, frames)
            if (accept_switch(attempted, summary, frames)
                    and (not preflight or [p["language"] for p in probes] ==
                         [s["language"] for s in attempted])):
                if result != summary:
                    raise ValueError("Selected split differs from its receipt.")
                decision, calls = "split", len(attempted)
            else:
                calls += len(attempted)
        elif attempted:
            raise ValueError("Ineligible spans must not trigger decoding.")
    if (route["decision"] != decision or type(route["total_decoder_calls"]) is not int
            or route["total_decoder_calls"] != calls):
        raise ValueError("Runtime decision or call accounting differs from its receipt.")
    if decision == "baseline" and (result.get("inference_completed") is not True
            or type(result.get("decoder_calls")) is not int or result["decoder_calls"] != 1):
        raise ValueError("Full-file decoder result is incomplete.")
    return decision
