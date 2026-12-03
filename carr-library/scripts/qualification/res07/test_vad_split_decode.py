from pathlib import Path
import importlib.util
from types import SimpleNamespace
import pytest

SPEC = importlib.util.spec_from_file_location('split', Path(__file__).with_name('vad_split_decode.py'))
S = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(S)


def fake_span(start=0, end=16000, language='uk', probability=.8, segment_end=.9):
    return dict(start=start, end=end, language=language, language_probability=probability,
                duration=(end-start)/S.RATE, segments=[dict(start=.1, end=segment_end, text=language)])


def test_independent_language_detection_and_absolute_times():
    calls = []
    def transcribe(audio, **kwargs):
        calls.append((audio, kwargs))
        language = 'uk' if len(calls) == 1 else 'en'
        return iter([SimpleNamespace(start=.1, end=.9, text=language)]), SimpleNamespace(
            duration=len(audio)/S.RATE, language=language, language_probability=.9,
            duration_after_vad=len(audio)/S.RATE, vad_options=None,
            transcription_options=SimpleNamespace(multilingual=False, condition_on_previous_text=False, beam_size=5))
    audio = list(range(40000))
    spans = S.decode_spans(audio, [{'start':0,'end':16000}, {'start':24000,'end':40000}], transcribe, beam_size=5)
    assert [a for a,_ in calls] == [audio[:16000], audio[24000:]]
    assert all(k == dict(language=None, task='transcribe', beam_size=5, vad_filter=False,
                         multilingual=False, condition_on_previous_text=False) for _,k in calls)
    out = S.summarize_spans(spans, len(audio))
    assert out['decoder_calls'] == 2 and out['inference_completed'] is True
    assert out['detected_language'] == 'mul' and out['duration'] == 2.5
    assert out['segments'][1]['start'] == pytest.approx(1.6)
    assert out['segments'][1]['end'] == pytest.approx(2.4)
    assert out['chunk_boundary_check'] == 'PASS'


def test_no_speech_does_not_claim_decoder_execution():
    def forbidden(*args, **kwargs):
        pytest.fail('A VAD-empty result must not invoke ASR.')
    spans = S.decode_spans([0]*16000, [], forbidden, beam_size=5)
    out = S.summarize_spans(spans, 16000)
    assert out['segments'] == [] and out['decoder_calls'] == 0
    assert out['inference_completed'] is False and out['detected_language'] == 'und'
    assert out['language_probability'] == 0 and out['duration'] == 1


@pytest.mark.parametrize('bad', [[{'start':0,'end':0}], [{'start':-1,'end':3}], [{'start':0,'end':16001}],
    [{'start':0,'end':1.0}], [{'start':False,'end':3}], [{'start':0,'end':9},{'start':8,'end':10}],
    [{'start':5,'end':9},{'start':0,'end':3}], [{'start':0,'end':3,'language':'uk'}],
    [{'start':i,'end':i+1} for i in range(S.MAX_SPANS+1)]])
def test_bad_spans_rejected_before_decoder(bad):
    with pytest.raises(ValueError):
        S.decode_spans([0]*16000, bad, lambda *a, **k: pytest.fail('Unexpected inference'), beam_size=5)


@pytest.mark.parametrize('field,value', [('duration',2.), ('language',''), ('language_probability',1.1),
    ('language_probability',10**400), ('segments',[dict(start=-.1,end=.1,text='bad')]),
    ('segments',[dict(start=.3,end=.1,text='bad')]), ('segments',[dict(start=.1,end=.2,text=None)])])
def test_bad_chunk_metadata_rejected(field,value):
    span = fake_span()
    span[field] = value
    with pytest.raises(ValueError):
        S.summarize_spans([span], 16000)


def test_chunk_overrun_remains_visible_inside_recording():
    out = S.summarize_spans([fake_span(segment_end=1.1),fake_span(24000,40000,'en')],40000)
    assert out['segments'][0]['end'] == 1.1
    assert out['chunk_boundary_check'] == 'FAIL'
    assert out['max_chunk_overrun_seconds'] == pytest.approx(.1)


def test_single_language_and_minimum_probability():
    out = S.summarize_spans([fake_span(probability=.8),fake_span(24000,40000,probability=.2)],40000)
    assert out['detected_language'] == 'uk' and out['language_probability'] == .2


@pytest.mark.parametrize('field,value', [('multilingual',True), ('condition_on_previous_text',True),
    ('beam_size',1), ('vad_options',{}), ('duration_after_vad',.5)])
def test_runtime_option_drift_fails_closed(field,value):
    def transcribe(audio, **kwargs):
        options = SimpleNamespace(multilingual=False, condition_on_previous_text=False, beam_size=5)
        info = SimpleNamespace(duration=1., duration_after_vad=1., vad_options=None,
            transcription_options=options, language='uk', language_probability=.9)
        setattr(options if hasattr(options,field) else info,field,value)
        return iter([]), info
    with pytest.raises(ValueError, match='runtime did not apply'):
        S.decode_spans([0]*16000,[{'start':0,'end':16000}],transcribe,beam_size=5)


@pytest.mark.parametrize('spans,frames,expected', [
    ([], 32000, []),
    ([{'start': 100, 'end': 1000}], 4000, [{'start': 100, 'end': 2920}]),
    ([{'start': 100, 'end': 1000}], 1100, [{'start': 100, 'end': 1100}]),
    ([{'start': 0, 'end': 1000}, {'start': 1400, 'end': 2000}], 4000,
     [{'start': 0, 'end': 1400}, {'start': 1400, 'end': 3920}]),
    ([{'start': 0, 'end': 1000}, {'start': 1000, 'end': 2000}], 2000,
     [{'start': 0, 'end': 1000}, {'start': 1000, 'end': 2000}]),
])
def test_bounded_context_uses_only_original_disjoint_pcm(spans, frames, expected):
    from copy import deepcopy
    original = deepcopy(spans)
    assert S.extend_span_tails(spans, frames) == expected
    assert spans == original


@pytest.mark.parametrize('start,end,reported_end', [(9152,104000,6.), (9664,104000,6.),
    (133056,227392,6.)])
def test_observed_whisper_overrun_fits_available_context(start,end,reported_end):
    # Geometry from Windows job 144578293560; this is not a second model inference.
    raw = [{'start':start,'end':end}]
    actual = S.extend_span_tails(raw, end + 5000)[0]
    assert reported_end - (end-start)/S.RATE > S.TOLERANCE
    assert reported_end <= (actual['end']-start)/S.RATE


def test_context_does_not_hide_unresolved_model_overrun():
    raw = [{'start':0,'end':16000}]
    span = S.extend_span_tails(raw, 32000)[0]
    out = S.summarize_spans([fake_span(end=span['end'], segment_end=1.3)],32000)
    assert out['chunk_boundary_check'] == 'FAIL' and out['segments'][0]['end'] == 1.3
