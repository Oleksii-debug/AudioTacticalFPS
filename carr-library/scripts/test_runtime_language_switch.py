import io
import wave
from types import SimpleNamespace
import pytest

import public_windows_asr_robustness as stress
from runtime_language_switch import run_route, verify_route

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


def execute(peer, selected="auto", source=None):
    if source is None:
        source = pcm()
    helper = stress.split_helper()
    result = run_route(source, frames=FRAMES, selected=selected, decode_audio=peer.decode,
                       detect_spans=peer.vad, transcribe=peer.transcribe,
                       decode_unsplit=stress.decode_unsplit, helper=helper, beam_size=stress.BEAM)
    assert verify_route(result, pcm=source, frames=FRAMES, selected=selected, helper=helper) == result["decision"]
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
