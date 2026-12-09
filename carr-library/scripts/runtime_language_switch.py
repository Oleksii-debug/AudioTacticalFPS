"""Run conservative language switching on the live decoder, for qualification.

No corpus label, reference, or expected language is passed to the policy.
The supplied private worker remains unchanged pending its own qualification.
"""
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


def run_route(pcm, *, frames, selected, decode_audio, detect_spans, transcribe,
              decode_unsplit, helper, beam_size):
    """Select a path while decoding, rather than choosing an offline scored result.

    Manual selection gets one original call; automatic split is attempted only
    for bounded multi-span input. An accepted split skips the full-file decode.
    Ambiguous or unsuitable split output falls back to one full-file decode.
    Invalid engine metadata propagates as a failure, never silently retries.
    """
    raw = pcm.getvalue()
    if type(selected) is not str or not selected:
        raise ValueError("Invalid selected language.")
    zero = digital_silence(raw, frames)
    receipt = {"decision": "baseline", "raw_vad_spans": [], "attempted_spans": [],
               "total_decoder_calls": 0}
    if selected == "auto":
        if zero:
            return {**receipt, "decision": "digital-silence", "result": silence_result(frames)}
        decoded = decode_audio(io.BytesIO(raw), sampling_rate=RATE)
        if len(decoded) != frames:
            raise ValueError("Decoded PCM geometry changed.")
        spans = detect_spans(decoded)
        receipt["raw_vad_spans"] = spans
        bounded = helper.extend_span_tails(spans, frames)
        if eligible_spans(bounded):
            attempted = helper.decode_spans(decoded, bounded, transcribe, beam_size=beam_size)
            summary = helper.summarize_spans(attempted, frames)
            receipt["attempted_spans"] = attempted
            receipt["total_decoder_calls"] = len(attempted)
            if accept_switch(attempted, summary, frames):
                return {**receipt, "decision": "split", "result": summary}
    baseline = decode_unsplit(transcribe, io.BytesIO(raw), frames=frames,
                              selected=selected, vad_filter=False, multilingual=False)
    return {**receipt, "total_decoder_calls": receipt["total_decoder_calls"] + 1,
            "result": baseline}


def verify_route(route, *, pcm, frames, selected, helper):
    """Reconstruct selection and call accounting from the actual runtime receipt.

    The caller independently validates full-file decoder observations using
    the existing unsplit observation contract; no acoustic score is used here.
    """
    if type(route) is not dict or set(route) != {
            "decision", "raw_vad_spans", "attempted_spans", "total_decoder_calls", "result"}:
        raise ValueError("Invalid runtime route receipt.")
    raw, attempted = route["raw_vad_spans"], route["attempted_spans"]
    if type(raw) is not list or type(attempted) is not list:
        raise ValueError("Invalid runtime span receipt.")
    result = route["result"]
    zero = digital_silence(pcm.getvalue(), frames)
    decision, calls = "baseline", 1
    if selected != "auto":
        if raw or attempted:
            raise ValueError("Manual language must not run VAD switching.")
    elif zero:
        if raw or attempted or result != silence_result(frames):
            raise ValueError("Digital silence must not fabricate inference.")
        decision, calls = "digital-silence", 0
    else:
        bounded = helper.extend_span_tails(raw, frames)
        if eligible_spans(bounded):
            if bounded != [{"start": s["start"], "end": s["end"]} for s in attempted]:
                raise ValueError("Runtime did not decode the bounded spans.")
            summary = helper.summarize_spans(attempted, frames)
            if accept_switch(attempted, summary, frames):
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
