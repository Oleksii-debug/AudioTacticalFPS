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
     [{'start': 0, 'end': 1400}, {'start': 1400, 'end': 4000}]),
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


def test_observed_terminal_176ms_overrun_has_real_pcm_context():
    # Windows 47227654591 / 144686111381, UK→EN auto. Original VAD
    # geometry and decoded end (3.6 s), not a new inference result.
    raw = [{'start': 9152, 'end': 104000},
           {'start': 126400, 'end': 166464},
           {'start': 178112, 'end': 230976}]
    actual = S.extend_span_tails(raw, 241920)
    assert actual[:2] == [{'start': 9152, 'end': 105920},
                          {'start': 126400, 'end': 168384}]
    assert actual[2] == {'start': 178112, 'end': 236096}
    old_duration = (232896 - 178112) / S.RATE
    assert 3.6 - old_duration == pytest.approx(.176)
    out = S.summarize_spans([fake_span(start=178112, end=236096,
                                      language='en', segment_end=3.6)], 241920)
    assert out['chunk_boundary_check'] == 'PASS'
    assert out['segments'][0]['end'] == pytest.approx(178112 / S.RATE + 3.6)


@pytest.mark.parametrize('frames,expected_end', [(26000, 22120), (20000, 20000), (17000, 17000)])
def test_final_multi_span_tail_is_limited_by_actual_recording(frames, expected_end):
    spans = [{'start': 0, 'end': 1000}, {'start': 10000, 'end': 17000}]
    actual = S.extend_span_tails(spans, frames)
    assert actual[0] == {'start': 0, 'end': 2920}
    assert actual[1] == {'start': 10000, 'end': expected_end}


def test_single_span_tail_keeps_original_noise_control_geometry():
    assert S.extend_span_tails([{'start': 100, 'end': 1000}], 10000) == [
        {'start': 100, 'end': 2920}]


def test_insufficient_final_context_retains_explicit_failure():
    spans = S.extend_span_tails([{'start': 0, 'end': 1000},
                                 {'start': 10000, 'end': 17000}], 17500)
    assert spans[-1]['end'] == 17500
    out = S.summarize_spans([fake_span(start=10000, end=17500, segment_end=.7)], 17500)
    assert out['chunk_boundary_check'] == 'FAIL'
    assert out['max_chunk_overrun_seconds'] == pytest.approx(.7 - 7500/S.RATE)



@pytest.mark.parametrize('bad_beam', [True, 5.0, 0, -1, None])
def test_invalid_requested_beam_rejected_before_decoder(bad_beam):
    with pytest.raises(ValueError, match='beam size'):
        S.decode_spans([0]*16000, [{'start':0,'end':16000}],
                       lambda *a, **k: pytest.fail('Unexpected decoder call'), beam_size=bad_beam)


@pytest.mark.parametrize('changes', [dict(beam_size=5.0), dict(duration=True, duration_after_vad=True),
    dict(duration=float('inf'), duration_after_vad=float('inf')), dict(duration=2., duration_after_vad=2.),
    dict(duration_after_vad=True), dict(language=''), dict(language_probability=float('nan')),
    dict(language_probability=True), dict(multilingual=True)])
def test_split_invalid_runtime_metadata_rejected_before_lazy_decode(changes):
    def transcribe(audio, **kwargs):
        options = SimpleNamespace(multilingual=False, condition_on_previous_text=False, beam_size=5)
        info = SimpleNamespace(duration=1., duration_after_vad=1., vad_options=None,
            transcription_options=options, language='uk', language_probability=.9)
        for field, value in changes.items():
            setattr(options if hasattr(options, field) else info, field, value)
        def segments():
            pytest.fail('Invalid metadata must not consume the lazy decoder')
            yield
        return segments(), info
    with pytest.raises(ValueError, match='runtime did not apply'):
        S.decode_spans([0]*16000, [{'start':0,'end':16000}], transcribe, beam_size=5)


@pytest.mark.parametrize('bad_segment', [dict(start=-.1,end=.1,text='bad'),
    dict(start=.1,end=float('inf'),text='bad'), dict(start=.1,end=.2,text=None)])
def test_invalid_decoded_span_stops_before_next_decoder(bad_segment):
    calls = []
    def transcribe(audio, **kwargs):
        calls.append(len(audio))
        options = SimpleNamespace(multilingual=False, condition_on_previous_text=False, beam_size=5)
        info = SimpleNamespace(duration=1., duration_after_vad=1., vad_options=None,
            transcription_options=options, language='uk', language_probability=.9)
        return iter([SimpleNamespace(**bad_segment)]), info
    with pytest.raises(ValueError, match='segment metadata'):
        S.decode_spans([0]*32000, [{'start':0,'end':16000}, {'start':16000,'end':32000}], transcribe, beam_size=5)
    assert calls == [16000]


def test_valid_split_overrun_remains_evidence_not_exception():
    def transcribe(audio, **kwargs):
        options = SimpleNamespace(multilingual=False, condition_on_previous_text=False, beam_size=5)
        info = SimpleNamespace(duration=1., duration_after_vad=1., vad_options=None,
            transcription_options=options, language='uk', language_probability=.9)
        return iter([SimpleNamespace(start=.1,end=1.1,text='текст')]), info
    spans = S.decode_spans([0]*16000, [{'start':0,'end':16000}], transcribe, beam_size=5)
    result = S.summarize_spans(spans, 16000)
    assert result['chunk_boundary_check'] == 'FAIL'
    assert result['segments'][0]['end'] == 1.1


@pytest.mark.parametrize('bad_segment', [
    dict(start=-.1, end=.2, text='bad'),
    dict(start=.1, end=float('inf'), text='bad'),
    dict(start=.1, end=.2, text=None),
    dict(end=.2, text='missing start'),
    dict(start=.1, text='missing end'),
    dict(start=.1, end=.2),
    dict(start=.1, end=.2, text='out of order'),
])
def test_invalid_lazy_segment_stops_before_reading_next(bad_segment):
    def transcribe(audio, **kwargs):
        options = SimpleNamespace(multilingual=False, condition_on_previous_text=False, beam_size=5)
        info = SimpleNamespace(duration=1., duration_after_vad=1., vad_options=None,
            transcription_options=options, language='uk', language_probability=.9)
        def segments():
            if bad_segment.get('text') == 'out of order':
                yield SimpleNamespace(start=.3, end=.4, text='first')
            yield SimpleNamespace(**bad_segment)
            pytest.fail('Malformed receipt must not request the next segment')
        return segments(), info
    with pytest.raises(ValueError, match='segment metadata'):
        S.decode_spans([0]*16000, [{'start':0,'end':16000}], transcribe, beam_size=5)


def test_valid_lazy_overlap_and_overrun_remain_visible():
    def transcribe(audio, **kwargs):
        options = SimpleNamespace(multilingual=False, condition_on_previous_text=False, beam_size=5)
        info = SimpleNamespace(duration=1., duration_after_vad=1., vad_options=None,
            transcription_options=options, language='uk', language_probability=.9)
        return iter([SimpleNamespace(start=.1,end=.8,text='first'),
                     SimpleNamespace(start=.5,end=1.1,text='second')]), info
    spans = S.decode_spans([0]*32000, [{'start':16000,'end':32000}], transcribe, beam_size=5)
    result = S.summarize_spans(spans, 32000)
    assert result['chunk_boundary_check'] == 'FAIL'
    assert result['segments'] == [dict(start=1.1,end=1.8,text='first'),
                                  dict(start=1.5,end=2.1,text='second')]


@pytest.mark.parametrize('start,end,frames,expected_start,expected_end', [
    (9152, 104000, 110000, 7232, 105920),
    (100, 1000, 4000, 0, 2920),
    (0, 16000, 16000, 0, 16000),
    (100, 1000, 1100, 0, 1100),
])
def test_single_span_head_context_uses_only_original_pcm(start, end, frames, expected_start, expected_end):
    raw = [{'start': start, 'end': end}]
    result = S.extend_span_tails(raw, frames, single_span_head_context=True)
    assert result == [{'start': expected_start, 'end': expected_end}]
    assert raw == [{'start': start, 'end': end}]
    assert S.extend_span_tails(raw, frames)[0]['start'] == start


@pytest.mark.parametrize('raw,frames', [([], 16000),
    ([{'start': 100, 'end': 1000}, {'start': 1400, 'end': 2000}], 4000),
    ([{'start': 100, 'end': 1000}, {'start': 1000, 'end': 2000},
      {'start': 3000, 'end': 3100}], 10000)])
def test_head_context_never_changes_empty_or_multispan_geometry(raw, frames):
    assert S.extend_span_tails(raw, frames, single_span_head_context=True) == S.extend_span_tails(raw, frames)


@pytest.mark.parametrize('invalid', [1, 0, None, 'true', 120])
def test_head_context_mode_requires_explicit_boolean(invalid):
    with pytest.raises(ValueError, match='head context'):
        S.extend_span_tails([{'start': 100, 'end': 1000}], 4000, single_span_head_context=invalid)


def test_single_span_head_context_keeps_original_absolute_time_and_actual_input():
    audio = list(range(32000))
    raw = [{'start': 8000, 'end': 24000}]
    spans = S.extend_span_tails(raw, len(audio), single_span_head_context=True)
    def decode(chunk, **kwargs):
        assert chunk == audio[6080:25920]
        assert kwargs['language'] is None
        options = SimpleNamespace(multilingual=False, condition_on_previous_text=False, beam_size=5)
        duration = len(chunk) / S.RATE
        info = SimpleNamespace(duration=duration, duration_after_vad=duration, vad_options=None,
            transcription_options=options, language='uk', language_probability=.9)
        return iter([SimpleNamespace(start=.12, end=1.12, text='текст')]), info
    receipt = S.decode_spans(audio, spans, decode, beam_size=5)
    result = S.summarize_spans(receipt, len(audio))
    assert result['decoder_calls'] == 1
    assert result['segments'][0]['start'] == pytest.approx(.5)
    assert result['segments'][0]['end'] == pytest.approx(1.5)
    assert result['chunk_boundary_check'] == 'PASS'
