from copy import deepcopy
import pytest
from carr_library.ui.studio_render_summary import render_completion_text


def receipt():
    return {'output': 'test/master.mp3', 'output_name': 'master.mp3', 'duration_seconds': 24.125,
            'measurements': {'integrated_lufs': -17.97, 'true_peak_dbfs': -8.74, 'loudness_range_lu': 12.6},
            'master_processing': {'loudness_target': {'target_lufs': -18, 'peak_limit_dbtp': -1, 'status': 'within_target'}},
            'encoded_measurements': {'artifact': 'master.mp3', 'integrated_lufs': -18.44,
                                     'true_peak_dbfs': -1.29, 'loudness_range_lu': 12.5},
            'encoded_peak_guard': {'status': 'corrected', 'gain_db': -1.23,
                                   'initial_true_peak_dbfs': 0.23, 'attempts': 2}}


@pytest.mark.parametrize('language,pcm,encoded,corrected', [
    ('en', 'PCM master', 'Decoded listening copy', 'peak correction applied'),
    ('uk', 'PCM-майстер', 'Декодована копія', 'Пік копії для прослуховування скориговано'),
])
def test_distinct_measurements_and_correction(language, pcm, encoded, corrected):
    r = receipt()
    before = deepcopy(r)
    text = render_completion_text(r, language=language)
    assert text.index(pcm) < text.index('-17.97 LUFS') < text.index(encoded) < text.index('-18.44 LUFS')
    assert corrected in text
    assert '-1.23 dB' in text and '0.23 dBTP' in text and '-1.29 dBTP' in text
    assert 'test/master.mp3' in text and '24.125' in text
    assert r == before


@pytest.mark.parametrize('language,warning', [('en', 'exceeds 0 dBTP'), ('uk', 'перевищує 0 dBTP')])
def test_over_full_scale_not_hidden(language, warning):
    r = receipt()
    r['encoded_measurements']['true_peak_dbfs'] = 0.55
    r['encoded_peak_guard'] = {'status': 'over_full_scale'}
    text = render_completion_text(r, language=language)
    assert warning in text and '0.55 dBTP' in text


@pytest.mark.parametrize('peak', [None, float('nan'), float('inf'), True, '0', 10**400])
def test_unknown_peak_is_not_safe(peak):
    r = receipt()
    r['encoded_measurements']['true_peak_dbfs'] = peak
    text = render_completion_text(r)
    assert 'listening-copy true peak was not established' in text
    assert 'correction applied' not in text
    assert 'details are incomplete' in text


def test_old_encoded_receipt_no_false_measurement():
    r = receipt()
    del r['encoded_measurements'], r['encoded_peak_guard']
    text = render_completion_text(r)
    assert '-17.97 LUFS' in text
    assert 'Decoded listening copy: master.mp3' in text
    assert 'listening-copy true peak was not established' in text
    assert 'Peak correction decision is not recorded' in text


def test_wrong_artifact_not_displayed_as_current_export():
    r = receipt()
    r['encoded_measurements']['artifact'] = 'master.m4a'
    text = render_completion_text(r)
    assert '-18.44 LUFS' not in text
    assert 'correction applied' not in text


def test_wav_has_no_invented_encoded_measurement():
    r = receipt()
    r['output_name'] = 'master.wav'
    text = render_completion_text(r)
    assert 'Decoded listening copy' not in text and '-18.44 LUFS' not in text


@pytest.mark.parametrize('status,phrase', [('within_target', 'within the requested limits'),
                                          ('outside_target', 'did not reach'),
                                          ('unmeasurable', 'compliance is not established')])
def test_master_target_status(status, phrase):
    r = receipt()
    r['master_processing']['loudness_target']['status'] = status
    assert phrase in render_completion_text(r)


def test_not_needed_distinct_from_corrected():
    r = receipt()
    r['encoded_peak_guard'] = {'status': 'within_full_scale', 'gain_db': 0, 'attempts': 1}
    text = render_completion_text(r)
    assert 'No listening-copy peak correction was needed' in text
    assert 'correction applied' not in text


def test_minimal_legacy_renderer_result():
    text = render_completion_text({'output': 'test.wav'})
    assert 'test.wav' in text and 'not measured' in text
    assert 'Decoded listening copy' not in text


class Studio:
    def __init__(self):
        from types import SimpleNamespace
        self.parent = SimpleNamespace(ui_language='uk')
        self.busy, self.closed, self._job_token = True, False, object()
        self.messages = []

    def _message(self, text, *, focus=False):
        self.messages.append((text, focus))


def test_completed_report_focus_and_late_progress():
    from carr_library.ui.studio_render_summary import apply_render_progress, show_render_completion
    studio = Studio()
    token = studio._job_token
    apply_render_progress(studio, token, 'working')
    assert studio.messages == [('working', False)]
    studio.busy = False
    show_render_completion(studio, receipt())
    assert studio.messages[-1][1] is True
    assert 'Створення аудіо завершено' in studio.messages[-1][0]
    assert 'Пік копії для прослуховування скориговано' in studio.messages[-1][0]
    apply_render_progress(studio, token, 'late queued event')
    assert len(studio.messages) == 2


@pytest.mark.parametrize('closed,current', [(True, True), (False, False), (True, False)])
def test_closed_or_obsolete_job_does_not_replace_report(closed, current):
    from carr_library.ui.studio_render_summary import apply_render_progress
    studio = Studio()
    studio.closed = closed
    token = studio._job_token if current else object()
    apply_render_progress(studio, token, 'obsolete')
    assert studio.messages == []
