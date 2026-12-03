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
            rows.append(dict(case=name, selected_language=mode, beam_size=S.BEAM, vad_filter=False,
                condition_on_previous_text=False, inference_completed=True, duration=2., elapsed_seconds=.5,
                audio_sha256=cases[name]['sha256'], reference=transcript, transcript=transcript,
                detected_language='uk', language_probability=.9,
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
