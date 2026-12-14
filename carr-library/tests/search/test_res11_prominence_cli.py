"""Exercise the existing retrieval evaluator's CLI without loading a model."""
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
import evaluate_retrieval as cli


@pytest.mark.parametrize('value', ['0', '0.05', '0.25', '1', '2'])
def test_prominence_forwarded(monkeypatch, tmp_path, capsys, value):
    fixture = tmp_path / 'gold.json'
    fixture.write_bytes(b'gold')
    model = tmp_path / 'model'
    calls = []

    def evaluate(raw, directory, k, **kwargs):
        calls.append((raw, directory, k, kwargs))
        return {'minimum_prominence': kwargs['minimum_prominence']}

    monkeypatch.setattr(cli, 'evaluate', evaluate)
    monkeypatch.setattr(sys, 'argv', ['evaluate_retrieval.py', '--fixture', str(fixture),
                                     '--model-dir', str(model), '--k', '3',
                                     '--minimum-similarity', '0.25', '--minimum-prominence', value])
    cli.main()
    assert calls == [(b'gold', model, 3, {'thematic_only': False,
                    'minimum_similarity': 0.25, 'diagnostic_numeric_evidence': False,
                    'ranking': 'diverse', 'minimum_prominence': float(value)})]
    assert json.loads(capsys.readouterr().out) == {'minimum_prominence': float(value)}


@pytest.mark.parametrize('value', ['-0.01', '2.01', 'nan', 'inf', '-inf', '1e999'])
def test_invalid_prominence_rejected_before_io(monkeypatch, tmp_path, capsys, value):
    monkeypatch.setattr(sys, 'argv', ['evaluate_retrieval.py', '--fixture', str(tmp_path / 'absent'),
                                     '--model-dir', str(tmp_path / 'model'),
                                     '--minimum-prominence=' + value])
    with pytest.raises(SystemExit) as exc:
        cli.main()
    assert exc.value.code == 2
    assert 'requires --model-dir and a finite number from 0 to 2' in capsys.readouterr().err


@pytest.mark.parametrize('value', ['0', '0.25', '2'])
def test_thematic_mode_rejects_prominence(monkeypatch, tmp_path, capsys, value):
    monkeypatch.setattr(sys, 'argv', ['evaluate_retrieval.py', '--fixture', str(tmp_path / 'absent'),
                                     '--thematic-only', '--minimum-prominence', value])
    with pytest.raises(SystemExit) as exc:
        cli.main()
    assert exc.value.code == 2
    assert 'requires --model-dir and a finite number from 0 to 2' in capsys.readouterr().err


@pytest.mark.parametrize('thematic_only', [True, False])
def test_omitted_prominence_preserves_default(monkeypatch, tmp_path, capsys, thematic_only):
    fixture = tmp_path / 'gold.json'
    fixture.write_bytes(b'gold')
    calls = []

    def evaluate(raw, model, k, **kwargs):
        calls.append((raw, model, k, kwargs))
        return {'ok': True}

    monkeypatch.setattr(cli, 'evaluate', evaluate)
    model = tmp_path / 'model'
    mode = ['--thematic-only'] if thematic_only else ['--model-dir', str(model)]
    monkeypatch.setattr(sys, 'argv', ['evaluate_retrieval.py', '--fixture', str(fixture), *mode])
    cli.main()
    assert calls == [(b'gold', None if thematic_only else model, 5,
                     {'thematic_only': thematic_only, 'minimum_similarity': None,
                      'diagnostic_numeric_evidence': False, 'ranking': 'diverse'})]
    assert json.loads(capsys.readouterr().out) == {'ok': True}


@pytest.mark.parametrize('with_prominence', [False, True])
@pytest.mark.parametrize('ranking', ['diverse', 'relevance'])
def test_numeric_diagnostic_is_explicit_and_preserves_prominence(monkeypatch, tmp_path, capsys, with_prominence, ranking):
    fixture = tmp_path / 'gold.json'
    fixture.write_bytes(b'gold')
    model = tmp_path / 'model'
    calls = []

    def evaluate(raw, directory, k, **kwargs):
        calls.append((raw, directory, k, kwargs))
        return {'ok': True}

    monkeypatch.setattr(cli, 'evaluate', evaluate)
    args = ['evaluate_retrieval.py', '--fixture', str(fixture), '--model-dir', str(model),
            '--diagnostic-numeric-evidence', '--ranking', ranking]
    expected = {'thematic_only': False, 'minimum_similarity': None,
                'diagnostic_numeric_evidence': True, 'ranking': ranking}
    if with_prominence:
        args += ['--minimum-prominence', '0.25']
        expected['minimum_prominence'] = 0.25
    monkeypatch.setattr(sys, 'argv', args)
    cli.main()
    assert calls == [(b'gold', model, 5, expected)]
    assert json.loads(capsys.readouterr().out) == {'ok': True}


def test_numeric_diagnostic_rejected_in_thematic_mode_before_io(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(sys, 'argv', ['evaluate_retrieval.py', '--fixture', str(tmp_path / 'absent'),
                                     '--thematic-only', '--diagnostic-numeric-evidence'])
    with pytest.raises(SystemExit) as exc:
        cli.main()
    assert exc.value.code == 2
    assert '--diagnostic-numeric-evidence requires --model-dir' in capsys.readouterr().err
