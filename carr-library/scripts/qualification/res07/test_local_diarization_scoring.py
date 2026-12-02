"""End-to-end qualification glue with synthetic model outputs, not acoustic evidence."""
import json
from pathlib import Path

import pytest
from test_run_local_diarization import annotation, digest, fixture, run
import run_local_diarization as runner
from rttm_observation import rttm_observation
from score_pcm_observation import score_pcm
from score_speaker_repeatability import score_repeatability


def write_observation(path, value):
    path.write_text(json.dumps(value), encoding='utf-8')
    return path


@pytest.mark.parametrize('observed,expected_der,missed,confusion', [
    ([(0, .8, 'X'), (.4, 1, 'Y')], 0, 0, 0),
    ([(0, 1, 'X')], 600 / 1400, 400, 200),
    ([], 1, 1400, 0),
    ([(0, .4, 'X'), (.4, .8, 'X'), (.4, 1, 'Y')], 0, 0, 0),
])
def test_runner_to_existing_der(fixture, monkeypatch, tmp_path, observed,
                                expected_der, missed, confusion):
    # Independently specified reference, not derived from the runner output.
    reference_rttm = tmp_path / 'reference.rttm'
    reference_rttm.write_bytes(b'SPEAKER recording 1 0.000 0.800 <NA> <NA> A <NA> <NA>\n'
                               b'SPEAKER recording 1 0.400 0.600 <NA> <NA> B <NA> <NA>\n')
    reference = rttm_observation(fixture.media, reference_rttm,
        expected_media_sha256=fixture.media_sha,
        expected_rttm_sha256=digest(reference_rttm.read_bytes()), duration_ms=1000,
        recording_id='recording', role='reference', origin='synthetic_control')
    monkeypatch.setattr(runner, '_infer', lambda *args: (annotation(observed), {'synthetic': True}))
    report = run(fixture, trust_reviewed_checkpoints=True)
    ref = write_observation(tmp_path / 'reference.json', reference)
    hyp = write_observation(tmp_path / 'hypothesis.json', report['observation'])
    score = score_pcm(fixture.media, ref, hyp)
    actual = score['metrics']['der']['result']
    assert actual['der'] == pytest.approx(expected_der)
    assert actual['missed_speaker_ms'] == missed
    assert actual['confusion_speaker_ms'] == confusion
    assert actual['reference_overlap_ms'] == 400
    assert score['metrics']['wer']['status'] == score['metrics']['cue_timing']['status'] == 'NOT_RUN'
    assert score['acceptance'] == report['acceptance'] == 'NOT_CERTIFIED'


def test_two_runner_invocations_to_existing_repeatability(fixture, monkeypatch, tmp_path):
    first_rows = [(0, .8, 'A'), (.4, 1, 'B')]
    second_rows = [(0, .8, 'X'), (.4, 1, 'Y')]
    calls = iter((first_rows, second_rows))
    monkeypatch.setattr(runner, '_infer', lambda *args: (annotation(next(calls)), {'synthetic': True}))
    first = run(fixture, trust_reviewed_checkpoints=True)
    fixture.output = tmp_path / 'second.rttm'
    second = run(fixture, trust_reviewed_checkpoints=True)
    a = write_observation(tmp_path / 'first.json', first['observation'])
    b = write_observation(tmp_path / 'second.json', second['observation'])
    result = score_repeatability(fixture.media, a, b, expected_media_sha256=fixture.media_sha,
        expected_first_sha256=digest(a.read_bytes()), expected_second_sha256=digest(b.read_bytes()))
    assert result['comparison']['aligned_disagreement'] == 0
    assert result['comparison']['literal_disagreement'] == 1
    assert result['independent_runs'] == 'NOT_VERIFIED'
    assert result['accuracy'] == 'NOT_MEASURED'
