import importlib.util
import math
from pathlib import Path
import sys

import pytest

# The script lives in scripts/ in the repository; local evidence keeps it adjacent.
HERE = Path(__file__).resolve().parent
SCRIPT = HERE / 'public_windows_asr_robustness.py'
if not SCRIPT.is_file():
    SCRIPT = HERE.parents[1] / 'public_windows_asr_robustness.py'
SPEC = importlib.util.spec_from_file_location('public_stress', SCRIPT)
S = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(S)


def samples():
    return ([0.8 * math.sin(i / 11) for i in range(1600)],
            [0.6 * math.cos(i / 17) for i in range(800)])


def test_transformations_have_exact_order_amplitude_and_frames(tmp_path):
    uk, en = samples()
    cases = S.make_cases(uk, en, 'українська мова', 'English speech')
    assert list(cases) == list(S.PLAN)
    clean, quiet, noisy = [cases[key] for key in ('uk-clean', 'uk-quiet', 'uk-noisy')]
    assert len(clean[0]) == len(quiet[0]) == len(noisy[0]) == len(uk)
    assert quiet[2]['measured_gain_db'] == pytest.approx(-20, abs=.01)
    assert noisy[2]['measured_snr_db'] == pytest.approx(10, abs=.2)
    assert max(map(abs, noisy[0])) <= 32767
    assert cases['uk-en'][0] == clean[0] + [0] * 8000 + cases['en-clean'][0]
    assert cases['en-uk'][0] == cases['en-clean'][0] + [0] * 8000 + clean[0]
    assert cases['uk-en'][1] == 'українська мова English speech'
    assert cases['en-uk'][1] == 'English speech українська мова'
    assert cases['silence'][1] == '' and not any(cases['silence'][0])
    assert len(cases['silence'][0]) == 32000
    assert S.make_cases(uk, en, 'українська мова', 'English speech') == cases
    for name, (pcm, _, _) in cases.items():
        path = tmp_path / (name + '.wav')
        S.write_pcm(path, pcm)
        assert S.inspect_pcm(path) == len(pcm)
        with pytest.raises(FileExistsError):
            S.write_pcm(path, pcm)


@pytest.mark.parametrize('bad', [[], [0.0], [float('nan')], [float('inf')], [1.01], [-1.01]])
def test_invalid_source_samples(bad):
    _, en = samples()
    with pytest.raises(ValueError):
        S.make_cases(bad, en, 'текст', 'speech')


def test_truncated_pcm_rejected(tmp_path):
    path = tmp_path / 'fixture.wav'
    S.write_pcm(path, [1, 2, 3])
    path.write_bytes(path.read_bytes()[:-2])
    with pytest.raises(ValueError, match='frame count'):
        S.inspect_pcm(path)


def matrix():
    cases = {name: {'frames': 32000, 'sha256': f'{i:064x}', 'reference': '' if name == 'silence' else 'speech'}
             for i, name in enumerate(S.PLAN)}
    rows = []
    for name, modes in S.PLAN.items():
        for mode in modes:
            transcript = cases[name]['reference']
            rows.append(dict(case=name, selected_language=mode, beam_size=S.BEAM, vad_filter=False, multilingual=False,
                condition_on_previous_text=False, inference_completed=True, duration=2., elapsed_seconds=.5,
                audio_sha256=cases[name]['sha256'], reference=transcript, transcript=transcript,
                detected_language='uk' if mode == 'auto' else mode, language_probability=.9,
                segments=[dict(start=0., end=1., text=transcript)] if transcript else []))
    return cases, rows


def test_nine_inferences_and_independent_boundary_failure():
    cases, rows = matrix()
    rows[0]['segments'][0]['end'] = 2.1
    checked = S.check_observations(cases, rows)
    assert len(checked) == 9
    assert checked[0]['boundary_check'] == 'FAIL'
    assert checked[0]['max_boundary_overrun_seconds'] == pytest.approx(.1)
    assert all(r['boundary_check'] == 'PASS' for r in checked[1:])
    rows[0]['segments'][0]['end'] = 2.02
    assert S.check_observations(cases, rows)[0]['boundary_check'] == 'PASS'


@pytest.mark.parametrize('field,value', [
    ('case', 'other'), ('selected_language', 'de'), ('beam_size', 1), ('vad_filter', True),
    ('duration', 2.1), ('duration', float('nan')), ('elapsed_seconds', 10**400),
    ('language_probability', 2), ('audio_sha256', 'wrong'), ('reference', 'wrong'),
    ('transcript', 'wrong'), ('inference_completed', 1), ('segments', [{'start': -1, 'end': 1, 'text': 'speech'}]),
])
def test_bad_observations_are_rejected(field, value):
    cases, rows = matrix()
    rows[0][field] = value
    with pytest.raises(ValueError):
        S.check_observations(cases, rows)


def test_duplicate_observation_rejected():
    cases, rows = matrix()
    rows[-1] = rows[0]
    with pytest.raises(ValueError, match='duplicate'):
        S.check_observations(cases, rows)


def test_known_silence_and_bilingual_wer_use_production_scorer():
    # In GitHub use the same production file the stress host loads. Local evidence
    # carries an exact copy of the tested production blob.
    quality_path = HERE / 'transcription_quality.py'
    if not quality_path.is_file():
        quality_path = HERE.parents[2] / 'src/carr_library/transcription_quality.py'
    quality = S.load('quality_for_test', quality_path)
    silence = quality.review_recognized_words('', 'hallucinated text', allow_empty_reference=True)
    assert silence['reference_words'] == 0 and silence['word_error_rate'] is None
    assert silence['insertions'] == 2 and silence['word_errors'] == 2
    bilingual = quality.review_recognized_words('українська мова English speech', 'українська English speech')
    assert bilingual['reference_words'] == 4 and bilingual['deletions'] == 1
    assert bilingual['word_error_rate'] == .25


def vad_pair():
    from copy import deepcopy
    cases, baseline = matrix()
    vad = deepcopy(baseline)
    for row in vad:
        row['vad_filter'] = True
    quality_path = HERE / 'transcription_quality.py'
    if not quality_path.is_file():
        quality_path = HERE.parents[2] / 'src/carr_library/transcription_quality.py'
    return cases, baseline, vad, S.load('quality_for_vad_test', quality_path)


def set_text(row, text):
    row['transcript'] = text
    row['segments'] = [dict(start=0., end=1., text=text)] if text else []


def test_vad_pairs_by_identity_and_keeps_silence_insertions():
    cases, baseline, vad, quality = vad_pair()
    set_text(baseline[-1], 'hallucination')
    set_text(vad[0], '')
    comparison = S.compare_vad(cases, cases, baseline, list(reversed(vad)), quality)
    keyed = {r['case']: r for r in comparison if r['selected_language'] == 'auto'}
    assert len(comparison) == 9
    assert keyed['silence']['delta_errors'] == -1
    assert keyed['silence']['baseline_wer'] is None and keyed['silence']['vad_wer'] is None
    assert keyed['uk-clean']['delta_errors'] == 1
    assert keyed['uk-clean']['vad_wer'] == 1


@pytest.mark.parametrize('field,value', [('vad_filter', False), ('vad_filter', 1), ('audio_sha256', 'other'),
    ('selected_language', 'de'), ('condition_on_previous_text', True), ('beam_size', 1)])
def test_vad_mismatched_decoder_or_input_rejected(field, value):
    cases, baseline, vad, quality = vad_pair()
    vad[0][field] = value
    with pytest.raises(ValueError):
        S.compare_vad(cases, cases, baseline, vad, quality)


def test_vad_different_receipts_rejected():
    from copy import deepcopy
    cases, baseline, vad, quality = vad_pair()
    different = deepcopy(cases)
    different['uk-clean']['frames'] += 1
    with pytest.raises(ValueError, match='receipts differ'):
        S.compare_vad(cases, different, baseline, vad, quality)


def test_vad_missing_or_duplicate_pair_rejected():
    cases, baseline, vad, quality = vad_pair()
    with pytest.raises(ValueError):
        S.compare_vad(cases, cases, baseline, vad[:-1], quality)
    vad[-1] = vad[0]
    with pytest.raises(ValueError):
        S.compare_vad(cases, cases, baseline, vad, quality)


def test_vad_boundary_fail_kept_separate_from_word_score():
    cases, baseline, vad, quality = vad_pair()
    vad[0]['segments'][0]['end'] = 2.1
    rows = S.compare_vad(cases, cases, baseline, vad, quality)
    assert rows[0]['vad_boundary'] == 'FAIL'
    assert rows[0]['baseline_boundary'] == 'PASS'
    assert rows[0]['delta_errors'] == 0


def multilingual_pair():
    from copy import deepcopy
    cases, baseline, _, quality = vad_pair()
    candidate = deepcopy(baseline)
    for row in candidate:
        row['multilingual'] = row['selected_language'] == 'auto'
    return cases, baseline, candidate, quality


def test_multilingual_auto_only_and_manual_control():
    cases, baseline, candidate, quality = multilingual_pair()
    result = S.compare_modes(cases, cases, baseline, candidate, quality, multilingual=True)
    assert len(result) == 9
    assert all(r['multilingual_errors'] == 0 for r in result)
    assert not S.multilingual_for('uk', True)
    assert not S.multilingual_for('en', True)
    assert S.multilingual_for('auto', True)
    assert not S.multilingual_for('auto', False)


@pytest.mark.parametrize('selected,invalid', [('auto', False), ('auto', 1), ('auto', None), ('uk', True), ('en', True)])
def test_multilingual_option_must_match_each_selected_language(selected, invalid):
    cases, baseline, candidate, quality = multilingual_pair()
    next(r for r in candidate if r['selected_language'] == selected)['multilingual'] = invalid
    with pytest.raises(ValueError, match='decoder settings'):
        S.compare_modes(cases, cases, baseline, candidate, quality, multilingual=True)


@pytest.mark.parametrize('vad,multi', [(True, True), (False, False)])
def test_only_one_option_is_compared(vad, multi):
    cases, baseline, candidate, quality = multilingual_pair()
    with pytest.raises(ValueError, match='exactly one'):
        S.compare_modes(cases, cases, baseline, candidate, quality, vad_filter=vad, multilingual=multi)


def test_multilingual_missing_applied_option_rejected():
    cases, baseline, candidate, quality = multilingual_pair()
    del candidate[0]['multilingual']
    with pytest.raises(ValueError, match='decoder settings'):
        S.compare_modes(cases, cases, baseline, candidate, quality, multilingual=True)


def test_multilingual_boundary_and_word_error_are_independent():
    cases, baseline, candidate, quality = multilingual_pair()
    set_text(baseline[0], '')
    candidate[0]['segments'][0]['end'] = 2.1
    result = S.compare_modes(cases, cases, baseline, candidate, quality, multilingual=True)
    assert result[0]['delta_errors'] == -1
    assert result[0]['multilingual_boundary'] == 'FAIL'


def split_pair():
    from copy import deepcopy
    cases, baseline, _, quality = vad_pair()
    candidate = deepcopy(baseline)
    for row in candidate:
        row['vad_split'] = row['selected_language'] == 'auto'
        if row['vad_split']:
            spans = [] if row['case'] == 'silence' else [dict(start=0, end=16000, duration=1.,
                language='uk', language_probability=.9, segments=[dict(start=0., end=1., text=row['transcript'])])]
            row.update(S.split_helper().summarize_spans(spans, 32000), speech_spans=spans,
                       raw_vad_spans=[] if not spans else [{'start':0, 'end':14080}])
        else:
            row['decoder_calls'] = 1
    return cases, baseline, candidate, quality


def test_split_matrix_preserves_manual_selection_and_real_decoder_counts():
    cases, baseline, candidate, quality = split_pair()
    checked = S.compare_modes(cases, cases, baseline, candidate, quality, vad_split=True)
    assert len(checked) == 9 and sum(r['decoder_calls'] for r in checked) == 8
    assert all(r['split_errors'] == 0 for r in checked)
    assert next(r for r in checked if r['case'] == 'silence')['decoder_calls'] == 0
    assert all(r['chunk_boundary_check'] is None for r in checked if r['selected_language'] != 'auto')


@pytest.mark.parametrize('field,value', [('decoder_calls', 2), ('inference_completed', False),
    ('detected_language', 'en'), ('vad_split', False), ('chunk_boundary_check','FAIL'),
    ('speech_spans', [{'start':0,'end':999999}])])
def test_forged_split_receipt_rejected(field,value):
    cases, baseline, candidate, quality = split_pair()
    candidate[0][field] = value
    with pytest.raises(ValueError):
        S.compare_modes(cases, cases, baseline, candidate, quality, vad_split=True)


@pytest.mark.parametrize('field,value', [('vad_split', True), ('decoder_calls', 0), ('decoder_calls', True),
    ('speech_spans', [])])
def test_manual_rows_must_remain_unsplit(field,value):
    cases, baseline, candidate, quality = split_pair()
    next(r for r in candidate if r['selected_language'] == 'uk')[field] = value
    with pytest.raises(ValueError):
        S.compare_modes(cases, cases, baseline, candidate, quality, vad_split=True)


def test_split_reports_chunk_overrun_even_within_source_duration():
    cases, baseline, candidate, quality = split_pair()
    row = candidate[0]
    row['speech_spans'][0]['segments'][0]['end'] = 1.1
    row.update(S.split_helper().summarize_spans(row['speech_spans'], 32000))
    result = S.compare_modes(cases, cases, baseline, candidate, quality, vad_split=True)
    assert result[0]['split_boundary'] == 'PASS' and result[0]['chunk_boundary_check'] == 'FAIL'


def test_split_rejects_receipt_not_bound_to_raw_vad_geometry():
    cases, baseline, candidate, quality = split_pair()
    candidate[0]['raw_vad_spans'][0]['end'] -= 1
    with pytest.raises(ValueError, match='bounded PCM context'):
        S.compare_modes(cases, cases, baseline, candidate, quality, vad_split=True)


def test_manual_rows_cannot_claim_raw_vad_geometry():
    cases, baseline, candidate, quality = split_pair()
    next(r for r in candidate if r['selected_language'] == 'uk')['raw_vad_spans'] = []
    with pytest.raises(ValueError, match='unsplit'):
        S.compare_modes(cases, cases, baseline, candidate, quality, vad_split=True)


def decoder_info(**changes):
    from types import SimpleNamespace
    options = dict(multilingual=False, condition_on_previous_text=False, beam_size=S.BEAM)
    metadata = dict(duration=2., duration_after_vad=2., vad_options=None, language='uk')
    for key, value in changes.items():
        (options if key in options else metadata)[key] = value
    return SimpleNamespace(transcription_options=SimpleNamespace(**options), **metadata)


@pytest.mark.parametrize('selected,detected', [('uk', 'en'), ('en', 'uk'), ('en', 'mul')])
def test_manual_language_receipt_cannot_be_overridden(selected, detected):
    cases, rows = matrix()
    next(r for r in rows if r['selected_language'] == selected)['detected_language'] = detected
    with pytest.raises(ValueError, match='manual language'):
        S.check_observations(cases, rows)


@pytest.mark.parametrize('changes', [dict(beam_size=1), dict(beam_size=True),
    dict(condition_on_previous_text=True), dict(multilingual=True), dict(vad_options={}),
    dict(duration_after_vad=1.), dict(duration_after_vad=float('nan')), dict(duration=-1.),
    dict(language='en')])
def test_unsplit_runtime_applied_options_fail_closed(changes):
    with pytest.raises(ValueError, match='runtime did not apply'):
        S.verify_unsplit_runtime(decoder_info(**changes), selected='uk', vad_filter=False, multilingual=False)


def test_unsplit_runtime_accepts_manual_auto_and_vad():
    S.verify_unsplit_runtime(decoder_info(), selected='uk', vad_filter=False, multilingual=False)
    S.verify_unsplit_runtime(decoder_info(language='en', multilingual=True), selected='auto', vad_filter=False, multilingual=True)
    S.verify_unsplit_runtime(decoder_info(vad_options=object(), duration_after_vad=0.), selected='auto', vad_filter=True, multilingual=False)


@pytest.mark.parametrize('changes', [dict(vad_options=None), dict(vad_options=object(), duration_after_vad=-1.),
    dict(vad_options=object(), duration_after_vad=2.1)])
def test_vad_runtime_cannot_claim_unapplied_or_invalid_duration(changes):
    with pytest.raises(ValueError, match='runtime did not apply'):
        S.verify_unsplit_runtime(decoder_info(**changes), selected='auto', vad_filter=True, multilingual=False)


@pytest.mark.parametrize('bad_digest', [None, '', 'not-a-digest', 'g' * 64, 'A' * 64, 1])
def test_matched_invalid_pcm_digest_cannot_qualify(bad_digest):
    cases, rows = matrix()
    cases['uk-clean']['sha256'] = bad_digest
    rows[0]['audio_sha256'] = bad_digest
    with pytest.raises(ValueError, match='fixture identity'):
        S.check_observations(cases, rows)


@pytest.mark.parametrize('name,reference', [('uk-clean', ''), ('en-clean', '  '), ('silence', 'speech'), ('silence', ' ')])
def test_matched_invalid_reference_cannot_qualify(name, reference):
    cases, rows = matrix()
    cases[name]['reference'] = reference
    for row in rows:
        if row['case'] == name:
            row['reference'] = reference
    with pytest.raises(ValueError, match='fixture identity'):
        S.check_observations(cases, rows)


def test_bound_pcm_keeps_exact_bytes_after_path_changes(tmp_path):
    import hashlib
    path = tmp_path / 'fixture.wav'
    S.write_pcm(path, [1, 2, 3])
    raw = path.read_bytes()
    case = dict(sha256=hashlib.sha256(raw).hexdigest(), frames=3)
    snapshot = S.bound_stress_pcm(path, case)
    path.unlink()
    S.write_pcm(path, [3, 2, 1])
    assert snapshot.read() == raw
    with pytest.raises(ValueError, match='differs from its receipt'):
        S.bound_stress_pcm(path, case)


def test_bound_pcm_rejects_wrong_frames_even_with_matching_hash(tmp_path):
    import hashlib
    path = tmp_path / 'fixture.wav'
    S.write_pcm(path, [1, 2, 3])
    with pytest.raises(ValueError, match='frame count'):
        S.bound_stress_pcm(path, dict(sha256=hashlib.sha256(path.read_bytes()).hexdigest(), frames=2))


def test_bound_pcm_rejects_oversized_snapshot(tmp_path, monkeypatch):
    import hashlib
    path = tmp_path / 'fixture.wav'
    monkeypatch.setattr(S, 'MAX_FRAMES', 1)
    raw = b'x' * (2 * (2 + S.RATE // 2) + 4097)
    path.write_bytes(raw)
    with pytest.raises(ValueError, match='differs from its receipt'):
        S.bound_stress_pcm(path, dict(sha256=hashlib.sha256(raw).hexdigest(), frames=1))


def test_baseline_pcm_frame_count_requires_its_own_integer_receipt():
    from copy import deepcopy
    cases, baseline, vad, quality = vad_pair()
    baseline_cases = deepcopy(cases)
    baseline_cases['uk-clean']['frames'] = float(cases['uk-clean']['frames'])
    assert baseline_cases == cases  # Python numeric equality is not schema identity.
    with pytest.raises(ValueError, match='fixture identity'):
        S.compare_vad(cases, baseline_cases, baseline, vad, quality)


@pytest.mark.parametrize('changes', [dict(beam_size=1), dict(duration=2.2, duration_after_vad=2.2),
    dict(language=''), dict(language_probability=None), dict(language_probability=float('nan')),
    dict(language_probability=True), dict(language_probability=1.1)])
def test_unsplit_invalid_runtime_does_not_consume_generator(changes):
    info = decoder_info(**changes)
    if 'language_probability' not in changes:
        info.language_probability = .9
    def generate():
        pytest.fail('Invalid runtime receipt must be rejected before lazy decoding.')
        yield
    with pytest.raises(ValueError):
        S.decode_unsplit(lambda *a, **k: (generate(), info), object(), frames=32000,
                         selected='auto', vad_filter=False, multilingual=False)


@pytest.mark.parametrize('bad', [dict(start=-1., end=1., text='a'), dict(start=1., end=.5, text='a'),
    dict(start=float('nan'), end=1., text='a'), dict(start=0., end=1., text=None),
    dict(start=0., text='a'), dict(end=1., text='a')])
def test_unsplit_invalid_segment_stops_lazy_decoding(bad):
    from types import SimpleNamespace
    info = decoder_info(language_probability=.9)
    def generate():
        yield SimpleNamespace(**bad)
        pytest.fail('Invalid segment must stop the iterator immediately.')
    with pytest.raises(ValueError, match='segment metadata'):
        S.decode_unsplit(lambda *a, **k: (generate(), info), object(), frames=32000,
                         selected='auto', vad_filter=False, multilingual=False)


def test_unsplit_retains_overlap_and_overrun_for_independent_scoring():
    from types import SimpleNamespace
    info = decoder_info(language_probability=.9)
    original = [dict(start=0., end=1.5, text='one'), dict(start=1., end=2.1, text='two')]
    pcm = object()
    def transcribe(value, **options):
        assert value is pcm
        assert options == dict(language='uk', task='transcribe', beam_size=S.BEAM,
                               vad_filter=False, multilingual=False, condition_on_previous_text=False)
        return iter(SimpleNamespace(**s) for s in original), info
    result = S.decode_unsplit(transcribe, pcm, frames=32000, selected='uk', vad_filter=False, multilingual=False)
    assert result['segments'] == original
    assert result['decoder_calls'] == 1 and result['inference_completed'] is True


def full_context_pair():
    cases,baseline,candidate,quality=split_pair()
    for row in candidate:
        row['single_span_full_context']=row['vad_split']
        if row['vad_split'] and row['speech_spans']:
            span=row['speech_spans'][0]
            span.update(start=0,end=32000,duration=2.)
            row.update(S.split_helper().summarize_spans(row['speech_spans'],32000))
    return cases,baseline,candidate,quality


def test_full_context_receipt_and_matched_comparison():
    cases,baseline,candidate,quality=full_context_pair()
    rows=S.compare_modes(cases,cases,baseline,candidate,quality,vad_split=True,single_span_full_context=True)
    assert len(rows)==9 and all(r['delta_errors']==0 for r in rows)
    assert next(r for r in rows if r['case']=='silence')['decoder_calls']==0
    assert all(r['chunk_boundary_check'] is None for r in rows if r['selected_language']!='auto')


@pytest.mark.parametrize('value',[False,1,None])
def test_full_context_requires_truthful_requested_marker(value):
    cases,_,candidate,_=full_context_pair()
    candidate[0]['single_span_full_context']=value
    with pytest.raises(ValueError,match='full context mode'):
        S.check_observations(cases,candidate,vad_split=True,single_span_full_context=True)


def test_full_context_rejects_trimmed_geometry():
    cases,_,candidate,_=split_pair()
    for row in candidate:row['single_span_full_context']=row['vad_split']
    with pytest.raises(ValueError,match='bounded PCM context'):
        S.check_observations(cases,candidate,vad_split=True,single_span_full_context=True)


def test_full_context_rejects_manual_marker():
    cases,_,candidate,_=full_context_pair()
    next(r for r in candidate if r['selected_language']=='uk')['single_span_full_context']=True
    with pytest.raises(ValueError,match='full context mode'):
        S.check_observations(cases,candidate,vad_split=True,single_span_full_context=True)


@pytest.mark.parametrize('value',[True,1,None])
def test_full_context_requires_split_mode(value):
    cases,baseline,_,_=split_pair()
    with pytest.raises(ValueError,match='requires the VAD split'):
        S.check_observations(cases,baseline,single_span_full_context=value)


def test_default_split_is_unchanged_by_full_context_option():
    cases,baseline,candidate,quality=split_pair()
    assert len(S.compare_modes(cases,cases,baseline,candidate,quality,vad_split=True))==9
