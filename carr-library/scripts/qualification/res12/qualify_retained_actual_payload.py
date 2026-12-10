"""Replay the exact already-produced actual graph; never acquire or run models.

The original Windows run failed at an overbroad PDF-render guard after all four
actual model graph routes had completed and retained their canonical payloads.
That failure is preserved. These are new recovery receipts for those same bytes.
"""
from collections import Counter
import json
import os
from pathlib import Path
import sys
import xml.etree.ElementTree as ET

import pytest

from carr_library.providers import HYMT_CONTEXT_MODEL, decoded_translation_sha256
from scripts.qualification.res12 import retained_model_graph as retained

ORIGINAL_HEAD = '19af54795b964e31cce5337248550e41f63af11c'
ORIGINAL_RUN = 48317896528
ORIGINAL_ARTIFACT = 16296090208
ORIGINAL_SHA256 = 'a113c710ce94f1624bb5c90f81886aff82ee4837354079125664148fedbfb422'
WEIGHTS = 'f116ef733c802630375183ba5f6c8f92506f2d354ed708f5b2b9efb7cf621849'
LOCK = '18a5563388cb5f07fe5c211493d2969b023997ef8de6ef5bb034d80278409e51'


def files(root):
    result = {}
    for path in sorted(root.rglob('*')):
        assert not path.is_symlink()
        if path.is_file():
            name = path.relative_to(root).as_posix()
            result[name] = retained.digest(retained.owned(root, name).read_bytes())
    return result


@pytest.mark.parametrize('case', retained.CASES)
def test_same_actual_payload_without_model_engines(case, tmp_path, monkeypatch):
    assert sys.platform in ('win32', 'linux') and sys.version_info[:3] == (3, 11, 18)
    for key in ('CARR_RES12_HYMT_MANIFEST', 'CARR_RES12_PUBLIC_PIPER_MANIFEST', 'CARR_FFMPEG', 'CARR_OCR_DIR'):
        assert key not in os.environ, 'Replay receives retained data, never native engine installations'
    root = Path(os.environ['CARR_RES12_RETAINED_RESULTS']).resolve(strict=True)
    output = Path(os.environ['CARR_RES12_REPLAY_RESULTS']).resolve(strict=True)
    intake = json.loads((output / 'intake.json').read_bytes())
    assert intake['artifact_id'] == ORIGINAL_ARTIFACT and intake['run_id'] == ORIGINAL_RUN
    assert intake['zip_sha256'] == ORIGINAL_SHA256 and intake['zip_bytes'] == 36087827
    assert intake['file_count'] == 602 and intake['expanded_bytes'] == 60976334
    assert files(root) == intake['files']
    assert (root / 'tested-commit.txt').read_text(encoding='utf-8-sig').strip() == ORIGINAL_HEAD
    assert (root / 'source-tree.txt').read_text(encoding='utf-8-sig').strip() == '73cbe40e7350e6a367efdd2d41273ecd6f84c6c2'
    assert sorted(p.name for p in (root / 'graphs').iterdir()) == sorted(retained.CASES)
    original_cases = list(ET.parse(root / 'piper-graph.xml').iter('testcase'))
    assert len(original_cases) == 4
    expected_names = {f'test_retained_asr_actual_hymt_piper_ocr_graph[{version}-{route}]'
                      for version in (1, 2) for route in ('direct', 'protected')}
    assert {row.attrib['name'] for row in original_cases} == expected_names
    for row in original_cases:
        failure = row.find('failure')
        assert failure is not None and row.find('error') is None and row.find('skipped') is None
        assert failure.attrib['message'] == 'Failed: A restored retained graph must not launch inference, OCR or provider requests'
        assert 'isolated_render_fingerprint' in failure.text and "action': 'render'" in failure.text
    metadata = json.loads((root / 'graphs' / case / 'receipt.json').read_bytes())
    actual = metadata['actual_translation']
    assert actual['model_sha256'] == WEIGHTS and actual['source_lock_sha256'] == LOCK
    assert actual['actual_calls'] == len(actual['responses']) == 3
    assert actual['complete']['status'] == 'complete' and actual['partial']['status'] == 'paused'
    assert metadata['translation_jobs'][actual['identity']] == actual['complete']
    assert metadata['translation_jobs'][actual['unfinished']] == actual['partial']
    assert actual['complete']['profile']['provider'] == 'libretranslate-local'
    assert actual['complete']['profile']['model'] == HYMT_CONTEXT_MODEL
    completed = [row for row in actual['complete']['receipts'] if row['operation_id'] is not None]
    unfinished = [row for row in actual['partial']['receipts'] if row['operation_id'] is not None]
    assert len(completed) == 2 and len(unfinished) == 1
    assert Counter((row['response_sha256'], row['text']) for row in completed + unfinished) == Counter(
        (row[1], row[2]) for row in actual['responses'])
    for row in completed + unfinished:
        assert row['decoded_sha256'] == decoded_translation_sha256(row['text'], row['detected_source'])
    assert metadata['model_shutdown']['status'] == 'PASS' and metadata['model_shutdown']['owned_family_stopped'] is True
    log = (root / 'piper-graph.txt').read_text(encoding='utf-8-sig')
    piper = [json.loads(line.split('PUBLIC_PIPER_COMPLETE_GRAPH: ', 1)[1])
             for line in log.splitlines() if 'PUBLIC_PIPER_COMPLETE_GRAPH: ' in line]
    assert len(piper) == 4
    matching = [row for row in piper if row['output_sha256'] == metadata['audio']['hashes']]
    native, = matching
    assert native['route'] == metadata['route'] and native['actual_piper_calls'] == 2
    assert native['restored_synthesis_calls'] == 0 and native['master_frames'] == metadata['audio']['frames']
    assert native['ocr_replay'] == native['explicit_readmission'] == native['unauthorized_synthesis_refused'] == 'PASS'
    result = retained.replay(root / 'graphs' / case, tmp_path / 'replayed-library', monkeypatch)
    assert files(root) == intake['files'], 'Original actual payload or failure receipt changed'
    result.update(platform=sys.platform, original_head=ORIGINAL_HEAD, original_run=ORIGINAL_RUN,
        original_artifact=ORIGINAL_ARTIFACT, original_zip_sha256=ORIGINAL_SHA256,
        original_replay='FAIL: overly broad guard blocked source PDF rendering; retained unchanged',
        actual_translation_calls_previously_completed=3, actual_piper_calls_previously_completed=2,
        model_engines_installed_by_workflow=False, fresh_inference='NOT_RUN', original_payload_unchanged=True)
    retained.write(output / (case + '.json'), result)
    print('RETAINED_ACTUAL_REPLAY: ' + json.dumps(result, ensure_ascii=False), flush=True)
