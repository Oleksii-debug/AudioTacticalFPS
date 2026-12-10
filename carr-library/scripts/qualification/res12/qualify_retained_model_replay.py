"""Replay the four exact Windows graph artifacts on Linux without model engines."""
import json
import os
from pathlib import Path
import sys

import pytest

from scripts.qualification.res12.retained_model_graph import CASES, replay, write


@pytest.mark.parametrize('case', CASES)
def test_retained_actual_model_graph_on_linux(case, tmp_path, monkeypatch):
    assert sys.platform == 'linux'
    root = Path(os.environ['CARR_RES12_RETAINED_RESULTS']).resolve(strict=True)
    assert sorted(path.name for path in (root / 'graphs').iterdir()) == sorted(CASES)
    directory = root / 'graphs' / case
    windows = json.loads((directory / 'windows-result.json').read_bytes())
    assert windows['status'] == 'PASS' and windows['platform'] == 'win32'
    assert windows['actual_translation_calls'] >= 3 and windows['actual_piper_calls'] == 2
    assert windows['model_shutdown'] == 'PASS' and windows['source_detached'] is True
    for key in ('CARR_RES12_HYMT_MANIFEST', 'CARR_RES12_PUBLIC_PIPER_MANIFEST', 'CARR_FFMPEG'):
        assert key not in os.environ, 'Replay must not receive native engine installations'
    result = replay(directory, tmp_path / 'replayed-library', monkeypatch)
    assert all(result[key] == windows[key] for key in result)
    result.update(platform='linux', model_engines_installed_by_workflow=False,
                  source_windows_case=case, fresh_inference='NOT_RUN')
    destination = Path(os.environ['CARR_RES12_REPLAY_RESULTS']) / (case + '.json')
    write(destination, result)
    print('RETAINED_MODEL_REPLAY: ' + json.dumps(result, ensure_ascii=False), flush=True)
