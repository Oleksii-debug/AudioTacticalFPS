"""Receipt-only regression: explicit guidance, not hidden mastering."""
from copy import deepcopy
import pytest
from carr_library.ui.studio_render_summary import render_completion_text


@pytest.mark.parametrize('language,over,clipped,unknown,headroom,action,remeasure', [
    ('en', 'PCM master true peak exceeds 0 dBTP', 'PCM master contains clipped samples',
     'PCM master true peak was not established', 'less than 1 dB of true-peak headroom',
     'lower the mix levels', 'measure the PCM master again'),
    ('uk', 'істинний пік PCM-майстра перевищує 0 dBTP', 'PCM-майстер містить кліповані семпли',
     'істинний пік PCM-майстра не встановлено', 'запас за істинним піком менший за 1 дБ',
     'зменште рівні міксу', 'повторно виміряйте PCM-майстер'),
])
@pytest.mark.parametrize('peak,rails,expected', [
    (2.65, False, 'over'), (0.01, False, 'over'),
    (0.0, False, 'headroom'), (-0.5, False, 'headroom'),
    (-1.0, False, 'safe'), (-9.0, False, 'safe'),
    (None, False, 'unknown'), (float('nan'), False, 'unknown'),
    (float('inf'), False, 'unknown'), (True, False, 'unknown'),
    ('0.5', False, 'unknown'), (10**400, False, 'unknown'),
    (-3.0, True, 'clipped'), (None, True, 'clipped_unknown'),
])
def test_pcm_headroom_guidance(language, over, clipped, unknown, headroom, action,
                               remeasure, peak, rails, expected):
    r = {'output': 'master.wav', 'output_name': 'master.wav', 'duration_seconds': 3,
         'measurements': {'integrated_lufs': -18.0, 'true_peak_dbfs': peak, 'clipped': rails}}
    before = deepcopy(r)
    text = render_completion_text(r, language=language)
    assert (over in text) == (expected == 'over')
    assert (clipped in text) == (expected in ('clipped', 'clipped_unknown'))
    assert (unknown in text) == (expected in ('unknown', 'clipped_unknown'))
    assert (headroom in text) == (expected == 'headroom')
    assert (action in text) == (expected in ('over', 'clipped', 'clipped_unknown', 'headroom'))
    assert (remeasure in text) == (expected in ('unknown', 'clipped_unknown'))
    assert 'master.wav' in text and 'Decoded listening copy' not in text
    assert r == before


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_corrected_listening_copy_does_not_hide_pcm_overload(language):
    r = {'output': 'master.mp3', 'output_name': 'master.mp3',
         'measurements': {'integrated_lufs': 3.2, 'true_peak_dbfs': 2.65, 'clipped': False},
         'encoded_measurements': {'artifact': 'master.mp3', 'true_peak_dbfs': -0.3},
         'encoded_peak_guard': {'status': 'corrected', 'gain_db': -3.1,
                                'initial_true_peak_dbfs': 2.8, 'attempts': 2}}
    text = render_completion_text(r, language=language)
    assert '2.65 dBTP' in text and '-0.30 dBTP' in text
    assert ('PCM master true peak exceeds 0 dBTP' if language == 'en' else
            'істинний пік PCM-майстра перевищує 0 dBTP') in text
    assert ('PCM master unchanged' if language == 'en' else 'PCM-майстер не змінено') in text
