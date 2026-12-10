import io
import wave
from types import SimpleNamespace
import pytest

import public_windows_asr_robustness as stress
from runtime_language_switch import run_route, verify_route, context_partition_spans

RATE = stress.RATE
FRAMES = 4 * RATE


def pcm(value=1):
    raw = io.BytesIO()
    with wave.open(raw, "wb") as w:
        w.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
        w.writeframes(int(value).to_bytes(2, "little", signed=True) * FRAMES)
    return raw


class Peer:
    def __init__(self, languages=("uk", "en"), probabilities=(0.95, 0.95),
                 spans=None, overrun=False, malformed=False):
        self.languages = iter(languages)
        self.probabilities = iter(probabilities)
        self.spans = spans if spans is not None else [
            {"start": 0, "end": 2 * RATE}, {"start": 2 * RATE, "end": FRAMES}]
        self.calls = []
        self.probe_calls = []
        self.probe_results = iter([])
        self.vad_calls = 0
        self.overrun = overrun
        self.malformed = malformed

    def decode(self, raw, *, sampling_rate):
        assert sampling_rate == RATE
        assert isinstance(raw, io.BytesIO)
        return [0.01] * FRAMES

    def vad(self, decoded):
        self.vad_calls += 1
        return self.spans

    def detect_language(self, *, audio, vad_filter, language_detection_segments):
        assert not vad_filter and language_detection_segments == 1
        self.probe_calls.append(len(audio))
        language, probability = next(self.probe_results)
        return language, probability, [(language, probability)]

    def transcribe(self, audio, **kwargs):
        full = isinstance(audio, io.BytesIO)
        self.calls.append((full, kwargs))
        duration = FRAMES / RATE if full else len(audio) / RATE
        language = kwargs["language"] or ("uk" if full else next(self.languages))
        prob = 0.95 if full else next(self.probabilities)
        info = SimpleNamespace(
            duration=duration, duration_after_vad=duration, language=language,
            language_probability=prob, vad_options=None,
            transcription_options=SimpleNamespace(
                beam_size=1 if self.malformed else kwargs["beam_size"],
                multilingual=kwargs["multilingual"],
                condition_on_previous_text=kwargs["condition_on_previous_text"]))
        end = duration + (0.25 if self.overrun and not full else 0)
        return iter([SimpleNamespace(start=0., end=end, text="word")]), info


def execute(peer, selected="auto", source=None, preflight=False):
    if source is None:
        source = pcm()
    helper = stress.split_helper()
    result = run_route(source, frames=FRAMES, selected=selected, decode_audio=peer.decode,
                       detect_spans=peer.vad, transcribe=peer.transcribe,
                       decode_unsplit=stress.decode_unsplit, helper=helper, beam_size=stress.BEAM,
                       detect_language=peer.detect_language if preflight else None)
    assert verify_route(result, pcm=source, frames=FRAMES, selected=selected, helper=helper,
                        preflight=preflight) == result["decision"]
    assert result["language_probe_calls"] == len(peer.probe_calls)
    assert result["total_decoder_calls"] == len(peer.calls)
    return result


@pytest.mark.parametrize("language", ["uk", "en"])
def test_manual_bypasses_vad_and_keeps_language(language):
    p = Peer()
    assert execute(p, language)["decision"] == "baseline"
    assert p.vad_calls == 0
    assert len(p.calls) == 1 and p.calls[0][1]["language"] == language


def test_exact_digital_silence_never_calls_model_or_vad():
    p = Peer()
    result = execute(p, source=pcm(0))
    assert result["decision"] == "digital-silence"
    assert result["result"]["inference_completed"] is False
    assert not p.calls and p.vad_calls == 0


@pytest.mark.parametrize("spans", [[], [{"start": 0, "end": FRAMES}],
    [{"start": 0, "end": 100}, {"start": RATE, "end": FRAMES}]])
def test_nonzero_speech_with_insufficient_spans_uses_baseline(spans):
    p = Peer(spans=spans)
    assert execute(p, source=pcm(1))["decision"] == "baseline"
    assert [full for full, _ in p.calls] == [True]


def test_confident_mixed_uses_real_split_without_full_decode():
    p = Peer()
    result = execute(p)
    assert result["decision"] == "split"
    assert [full for full, _ in p.calls] == [False, False]
    assert result["result"]["detected_language"] == "mul"
    assert result["result"]["segments"][1]["start"] == 2.


@pytest.mark.parametrize("options", [{"languages": ("uk", "uk")},
    {"probabilities": (0.95, 0.79)}, {"overrun": True}])
def test_uncertain_split_falls_back_once(options):
    p = Peer(**options)
    assert execute(p)["decision"] == "baseline"
    assert [full for full, _ in p.calls] == [False, False, True]


def test_malformed_engine_receipt_fails_closed():
    p = Peer(malformed=True)
    with pytest.raises(ValueError):
        execute(p)
    assert len(p.calls) == 1


@pytest.mark.parametrize("field,value", [("decision", "baseline"), ("total_decoder_calls", 3),
    ("attempted_spans", [])])
def test_reject_tampered_route(field, value):
    route = execute(Peer())
    route[field] = value
    with pytest.raises(ValueError):
        verify_route(route, pcm=pcm(), frames=FRAMES, selected="auto", helper=stress.split_helper())


def test_nonzero_cannot_claim_digital_silence():
    route = execute(Peer(), source=pcm(0))
    with pytest.raises(ValueError):
        verify_route(route, pcm=pcm(1), frames=FRAMES, selected="auto", helper=stress.split_helper())


@pytest.mark.parametrize("predictions,expected_calls", [
    ([("uk", .95), ("uk", .99)], 2),
    ([("uk", .79)], 1),
    ([("uk", .95), ("en", .79)], 2),
])
def test_preflight_avoids_wasted_decoding(predictions, expected_calls):
    p = Peer()
    p.probe_results = iter(predictions)
    route = execute(p, preflight=True)
    assert route["decision"] == "baseline"
    assert len(p.probe_calls) == expected_calls
    assert [full for full, _ in p.calls] == [True]


def test_preflight_preserves_confident_mixed_path():
    p = Peer()
    p.probe_results = iter([("uk", .95), ("en", .95)])
    assert execute(p, preflight=True)["decision"] == "split"
    assert len(p.probe_calls) == 2
    assert [full for full, _ in p.calls] == [False, False]


def test_preflight_disagreement_falls_back():
    p = Peer(languages=("en", "uk"))
    p.probe_results = iter([("uk", .95), ("en", .95)])
    assert execute(p, preflight=True)["decision"] == "baseline"
    assert [full for full, _ in p.calls] == [False, False, True]


@pytest.mark.parametrize("selected,value", [("uk", 1), ("en", 1), ("auto", 0)])
def test_preflight_bypassed_for_manual_or_exact_zero(selected, value):
    p = Peer()
    execute(p, selected, pcm(value), preflight=True)
    assert not p.probe_calls


def test_preflight_bypassed_for_single_span():
    p = Peer(spans=[{"start": 0, "end": FRAMES}])
    execute(p, preflight=True)
    assert not p.probe_calls


@pytest.mark.parametrize("bad", [("uk", float("nan")), ("", .9), ("uk", 1.1)])
def test_preflight_rejects_malformed_detector_output(bad):
    p = Peer()
    p.probe_results = iter([bad])
    with pytest.raises(ValueError):
        execute(p, preflight=True)
    assert not p.calls


@pytest.mark.parametrize("tamper", ["remove", "count", "bounds", "uncertain"])
def test_verify_rejects_tampered_preflight_receipt(tamper):
    p = Peer()
    p.probe_results = iter([("uk", .95), ("en", .95)])
    route = execute(p, preflight=True)
    if tamper == "remove":
        route["language_probes"].pop()
        route["language_probe_calls"] -= 1
    elif tamper == "count":
        route["language_probe_calls"] += 1
    elif tamper == "bounds":
        route["language_probes"][0]["end"] -= 1
    else:
        route["language_probes"][0]["probability"] = .1
    with pytest.raises(ValueError):
        verify_route(route, pcm=pcm(), frames=FRAMES, selected="auto",
                     helper=stress.split_helper(), preflight=True)


class LazyPeer(Peer):
    def __init__(self, **options):
        super().__init__(**options)
        self.consumed = []
        self.closed = []

    def transcribe(self, audio, **kwargs):
        generated, info = super().transcribe(audio, **kwargs)
        owner = self
        index = len(self.calls) - 1

        class TrackingIterator:
            def __iter__(self):
                return self

            def __next__(self):
                item = next(generated)
                owner.consumed.append(index)
                return item

            def close(self):
                owner.closed.append(index)

        return TrackingIterator(), info


def execute_lazy(peer, selected="auto", source=None):
    if source is None:
        source = pcm()
    helper = stress.split_helper()
    result = run_route(source, frames=FRAMES, selected=selected, decode_audio=peer.decode,
                       detect_spans=peer.vad, transcribe=peer.transcribe,
                       decode_unsplit=stress.decode_unsplit, helper=helper, beam_size=stress.BEAM,
                       lazy_preflight=True)
    assert verify_route(result, pcm=source, frames=FRAMES, selected=selected,
                        helper=helper, preflight=True) == result["decision"]
    assert len(peer.calls) == result["language_probe_calls"] + int(result["decision"] == "baseline")
    assert len(peer.consumed) == result["total_decoder_calls"]
    assert not peer.probe_calls
    return result


@pytest.mark.parametrize("options,decision,consumed,closed", [
    ({}, "split", [0, 1], [1, 0]),
    ({"languages": ("uk", "uk")}, "baseline", [2], [1, 0]),
    ({"probabilities": (.79, .95)}, "baseline", [1], [0]),
    ({"probabilities": (.95, .79)}, "baseline", [2], [1, 0]),
    ({"overrun": True}, "baseline", [0, 1, 2], [1, 0]),
])
def test_lazy_preparation_reuses_and_releases_iterators(options, decision, consumed, closed):
    p = LazyPeer(**options)
    assert execute_lazy(p)["decision"] == decision
    assert p.consumed == consumed
    assert p.closed == closed


@pytest.mark.parametrize("selected,value", [("uk", 1), ("en", 1), ("auto", 0)])
def test_lazy_bypass(selected, value):
    p = LazyPeer()
    result = execute_lazy(p, selected, pcm(value))
    assert result["language_probe_calls"] == 0
    assert p.closed == []


def test_lazy_malformed_metadata_releases_without_decode():
    p = LazyPeer(malformed=True)
    with pytest.raises(ValueError):
        execute_lazy(p)
    assert p.consumed == [] and p.closed == [0] and len(p.calls) == 1


def test_context_partition_preserves_all_original_samples():
    raw = [{"start": 1000, "end": 19000}, {"start": 21000, "end": 29000},
           {"start": 37000, "end": 58000}]
    assert context_partition_spans(raw, FRAMES, stress.split_helper()) == [
        {"start": 0, "end": 33000}, {"start": 33000, "end": FRAMES}]


def test_context_partition_ignores_gap_with_insufficient_speech():
    raw = [{"start": 0, "end": 1000}, {"start": 11000, "end": 31000},
           {"start": 33000, "end": 60000}]
    assert context_partition_spans(raw, FRAMES, stress.split_helper()) == [
        {"start": 0, "end": 32000}, {"start": 32000, "end": FRAMES}]


@pytest.mark.parametrize("raw", [[], [{"start": 0, "end": FRAMES}],
    [{"start": 0, "end": 100}, {"start": 500, "end": FRAMES}],
    [{"start": 0, "end": 32000}, {"start": 32000, "end": FRAMES}]])
def test_context_partition_avoids_unsupported_cut(raw):
    assert context_partition_spans(raw, FRAMES, stress.split_helper()) == []


def test_context_partition_rejects_bad_geometry():
    with pytest.raises(ValueError):
        context_partition_spans([{"start": 0, "end": 30000},
                                 {"start": 29999, "end": FRAMES}], FRAMES, stress.split_helper())


def test_context_partition_keeps_earliest_equal_gap():
    raw = [{"start": 0, "end": 18000}, {"start": 20000, "end": 39000},
           {"start": 41000, "end": 61000}]
    assert context_partition_spans(raw, FRAMES, stress.split_helper()) == [
        {"start": 0, "end": 19000}, {"start": 19000, "end": FRAMES}]


@pytest.mark.parametrize("languages,decision,consumed", [
    (("uk", "en"), "split", [0, 1]),
    (("uk", "uk"), "baseline", [2]),
])
def test_context_partition_actual_route_contract(languages, decision, consumed):
    p = LazyPeer(languages=languages, spans=[{"start": 500, "end": 28000},
                                            {"start": 36000, "end": 62000}])
    helper = stress.split_helper()
    source = pcm()
    receipt = run_route(source, frames=FRAMES, selected="auto", decode_audio=p.decode,
                        detect_spans=lambda decoded: context_partition_spans(p.vad(decoded), FRAMES, helper),
                        transcribe=p.transcribe, decode_unsplit=stress.decode_unsplit,
                        helper=helper, beam_size=stress.BEAM, lazy_preflight=True)
    assert verify_route(receipt, pcm=source, frames=FRAMES, selected="auto",
                        helper=helper, preflight=True) == decision
    assert receipt["raw_vad_spans"] == [{"start": 0, "end": 32000},
                                       {"start": 32000, "end": FRAMES}]
    assert p.consumed == consumed
    assert len(p.calls) == (2 if decision == "split" else 3)
    if decision == "split":
        assert receipt["result"]["segments"][1]["start"] == 2.
