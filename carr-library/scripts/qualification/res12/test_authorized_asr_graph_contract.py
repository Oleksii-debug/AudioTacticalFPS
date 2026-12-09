import ast
import copy
from hashlib import sha256
import os
from pathlib import Path
import subprocess
import sys

import pytest

SOURCE = Path(__file__).with_name('qualify_authorized_asr_hymt_graph.py')
TREE = ast.parse(SOURCE.read_text(encoding='utf-8'))
# Run exact, isolated pure file inventory code: no fake ASR execution.
module = ast.Module(body=[node for node in TREE.body if isinstance(node, ast.FunctionDef)
                          and node.name in ('sha', 'output_inventory')], type_ignores=[])
ns = {'Path': Path, 'sha256': sha256}
exec(compile(module, str(SOURCE), 'exec'), ns)
output_inventory = ns['output_inventory']

@pytest.mark.parametrize('environment', [{}, {'CARR_RES12_AUTHORIZED_ASR_LOCAL_ONLY':'0'},
    {'CARR_RES12_AUTHORIZED_ASR_LOCAL_ONLY':'1','GITHUB_ACTIONS':'true'},
    {'CARR_RES12_AUTHORIZED_ASR_LOCAL_ONLY':'1','GITHUB_ACTIONS':'TRUE'}])
def test_refuses_unapproved_or_github_execution(environment):
    env = dict(os.environ)
    for key in ('CARR_RES12_AUTHORIZED_ASR_LOCAL_ONLY', 'GITHUB_ACTIONS'):
        env.pop(key, None)
    env.update(environment)
    p = subprocess.run([sys.executable, '-B', str(SOURCE)], env=env,
                       capture_output=True, text=True, timeout=10)
    assert p.returncode != 0
    assert 'requires an explicitly authorized local-only runner' in p.stderr
    assert 'ModuleNotFoundError' not in p.stderr

@pytest.fixture
def accepted(tmp_path):
    outputs = []
    for i in range(2):
        for kind in ('txt', 'srt', 'vtt', 'json'):
            name = f'chapter-{i}.{kind}'
            raw = f'Репліка {i} {kind}\r\n'.encode()
            (tmp_path / name).write_bytes(raw)
            outputs.append(dict(path=name, format=kind, source_indexes=[i],
                                bytes=len(raw), sha256=sha256(raw).hexdigest()))
    return {'results_root':str(tmp_path),'outputs':outputs}

def test_eight_outputs_exact(accepted):
    assert len(output_inventory(accepted)) == 8
    reverse = copy.deepcopy(accepted)
    reverse['outputs'].reverse()
    assert output_inventory(reverse) == output_inventory(accepted)

@pytest.mark.parametrize('defect', ['missing','duplicate','wrong-source','wrong-format','wrong-size',
                                    'wrong-hash','changed-file','empty-txt','blank-txt'])
def test_inventory_rejects_bad_receipt_or_file(accepted, defect):
    rows = accepted['outputs']
    row = rows[0]
    path = Path(accepted['results_root']) / row['path']
    if defect == 'missing': rows.pop()
    elif defect == 'duplicate': rows.append(dict(row))
    elif defect == 'wrong-source': row['source_indexes'] = [2]
    elif defect == 'wrong-format': row['format'] = 'wav'
    elif defect == 'wrong-size': row['bytes'] += 1
    elif defect == 'wrong-hash': row['sha256'] = '0'*64
    elif defect == 'changed-file':
        old = path.read_bytes(); path.write_bytes(bytes([old[0]^1])+old[1:])
    elif defect in ('empty-txt','blank-txt'):
        raw = b'' if defect == 'empty-txt' else b' \r\n'
        path.write_bytes(raw); row.update(bytes=len(raw),sha256=sha256(raw).hexdigest())
    with pytest.raises(AssertionError): output_inventory(accepted)
