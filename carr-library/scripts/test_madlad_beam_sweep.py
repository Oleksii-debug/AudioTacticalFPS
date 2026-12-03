import os
from pathlib import Path
import pytest
from res09_madlad_beam_sweep import BEAMS, BeamOverride, digest, frozen_cases, sweep


class Translator:
    def __init__(self):
        self.calls = []

    def translate_batch(self, *args, **kwargs):
        self.calls.append((args, kwargs))
        return 'sentinel'


@pytest.mark.parametrize('beam', BEAMS)
def test_only_beam_changes(beam):
    t = Translator()
    tokens = [['<2uk>', 'x', '</s>']]
    result = BeamOverride(t, beam).translate_batch(tokens, beam_size=2, max_input_length=0,
                                                   max_decoding_length=64, return_end_token=True)
    assert result == 'sentinel'
    assert t.calls == [((tokens,), dict(beam_size=beam, max_input_length=0,
                                       max_decoding_length=64, return_end_token=True))]


def test_refuses_unexpected_baseline_and_width():
    t = Translator()
    with pytest.raises(ValueError):
        BeamOverride(t, 3)
    with pytest.raises(ValueError):
        BeamOverride(t, 4).translate_batch([], beam_size=5)
    assert not t.calls


def test_sweep_records_exact_inputs_outputs_and_rejections():
    t = Translator()
    calls = []
    def infer(sp, translator, text, source, target):
        calls.append((text, source, target))
        translator.translate_batch([[text]], beam_size=2)
        if translator.beam == 8:
            raise RuntimeError('EOS missing')
        return 'output-' + str(translator.beam), 4, 5
    case = dict(id='en-uk/test', source='en', target='uk', text='First, verify the source.')
    rows = sweep([case], None, t, infer)
    assert [r['beam'] for r in rows] == list(BEAMS)
    assert calls == [(case['text'], 'en', 'uk')] * 4
    assert [r['status'] for r in rows] == ['EXECUTED'] * 3 + ['REJECTED']
    assert all(r['source_sha256'] == digest(case['text']) for r in rows)
    assert all(r['output_sha256'] == digest(r['output']) for r in rows[:3])
    assert 'output' not in rows[-1] and rows[-1]['error_type'] == 'RuntimeError'


def test_evidence_archive_exact_selection():
    archive = Path(os.environ.get('RES09_SWEEP_ARCHIVE',
        Path(__file__).resolve().parents[1] / 'docs/acceptance/res09-madlad-runtime-20261203/original-model-evidence.zip'))
    cases = frozen_cases(archive)
    assert len(cases) == 14
    assert len({c['id'] for c in cases}) == 14
    assert {c['source'] for c in cases} == {'en', 'uk'}
    assert next(c['text'] for c in cases if c['id'] == 'en-uk/Q032/1') == 'First, verify the source.'
    assert not any('/Q023/' in c['id'] for c in cases)


def test_rejects_modified_archive(tmp_path):
    path = tmp_path / 'evidence.zip'
    path.write_bytes(b'wrong')
    with pytest.raises(ValueError, match='Unexpected historical evidence archive'):
        frozen_cases(path)
