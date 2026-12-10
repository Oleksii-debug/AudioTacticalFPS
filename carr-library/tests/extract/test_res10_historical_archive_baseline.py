"""Offline receipt admission for the quarantined historical-model diagnostic.

No model, native OCR process, network request, or quality-threshold adjustment.
The workflow's exact helper is evaluated independently of its executable body.
"""
import ast
import copy
import hashlib
from pathlib import Path
import textwrap

import pytest


WORKFLOW = (Path(__file__).resolve().parents[3] / '.github' / 'workflows'
            / 'res10-historic-model-preflight.yml')


def _source():
    value = WORKFLOW.read_text(encoding='utf-8')
    return textwrap.dedent(value.split("python -B - <<'PY'\n", 1)[1]
                          .split('\n          PY', 1)[0])


def _helper():
    module = ast.parse(_source())
    names = {'digest', 'normalize', 'align', 'archived_stock_baseline'}
    body = [node for node in module.body
            if isinstance(node, ast.FunctionDef) and node.name in names]
    assert {node.name for node in body} == names
    namespace = {'hashlib': hashlib}
    exec(compile(ast.Module(body=body, type_ignores=[]), str(WORKFLOW), 'exec'), namespace)
    return namespace['archived_stock_baseline']


def _digest(value):
    return hashlib.sha256(value).hexdigest()


def _controls(tmp_path):
    scans, admitted = [], {}
    for index, reference in enumerate(('Ґедзь — пʼять.\nSecond line.\n', 'A measured report.\n')):
        root = tmp_path / str(index)
        root.mkdir()
        scan = root / 'scan.png'
        scan.write_bytes(b'opaque raster identity ' + str(index).encode())
        raw_reference = reference.encode('utf-8')
        (root / 'reference.txt').write_bytes(raw_reference)
        observations = []
        for psm in (3, 6):
            output = reference.replace('Ґ', 'Г')
            if psm == 6:
                output = output.replace('—', '-')
            raw = output.encode('utf-8')
            (root / f'psm{psm}.txt').write_bytes(raw)
            observations.append(dict(psm=psm, errors=(1 if psm == 3 else 2) if index == 0 else 0,
                                     characters=len(' '.join(reference.split())),
                                     actual_sha256=_digest(raw)))
        admitted[root.name] = dict(scan_sha256=_digest(scan.read_bytes()),
                                   reference_sha256=_digest(raw_reference),
                                   observations=observations)
        scans.append(scan)
    return scans, admitted


def test_original_rows_determine_totals_without_manual_baseline(tmp_path):
    scans, admitted = _controls(tmp_path)
    assert _helper()(scans, admitted) == {
        3: {'edits': 1, 'codepoints': 45},
        6: {'edits': 2, 'codepoints': 45},
    }


def test_observation_order_does_not_change_frozen_baseline(tmp_path):
    scans, admitted = _controls(tmp_path)
    for source in admitted.values():
        source['observations'].reverse()
    assert _helper()(scans, admitted)[3] == {'edits': 1, 'codepoints': 45}


@pytest.mark.parametrize('field', ['errors', 'characters'])
@pytest.mark.parametrize('observation', [0, 1])
def test_wrong_archived_metric_is_refused_before_candidate_work(tmp_path, field, observation):
    scans, admitted = _controls(tmp_path)
    admitted['1']['observations'][observation][field] += 1
    with pytest.raises(AssertionError, match='retained row metrics differ'):
        _helper()(scans, admitted)


@pytest.mark.parametrize('name,message', [
    ('scan.png', 'retained raster changed'),
    ('reference.txt', 'retained reference changed'),
    ('psm3.txt', 'retained output changed'),
    ('psm6.txt', 'retained output changed'),
])
def test_changed_last_source_payload_is_refused(tmp_path, name, message):
    scans, admitted = _controls(tmp_path)
    file = scans[-1].parent / name
    file.write_bytes(file.read_bytes() + b' changed')
    with pytest.raises(AssertionError, match=message):
        _helper()(scans, admitted)


@pytest.mark.parametrize('kind', ['missing', 'duplicate', 'extra', 'wrong_type'])
def test_psm_inventory_requires_exactly_one_of_each_mode(tmp_path, kind):
    scans, admitted = _controls(tmp_path)
    observations = admitted['1']['observations']
    if kind == 'missing':
        observations.pop()
    elif kind == 'duplicate':
        observations[1] = copy.deepcopy(observations[0])
    elif kind == 'extra':
        observations.append(copy.deepcopy(observations[0]))
    else:
        observations[0]['psm'] = 3.0
    with pytest.raises(AssertionError, match='retained PSM observations differ'):
        _helper()(scans, admitted)


@pytest.mark.parametrize('field,value', [
    ('errors', True), ('errors', -1), ('errors', 0.0),
    ('characters', True), ('characters', 0), ('characters', 1.0),
])
def test_original_metric_counts_are_exact_nonnegative_integers(tmp_path, field, value):
    scans, admitted = _controls(tmp_path)
    admitted['1']['observations'][0][field] = value
    with pytest.raises(AssertionError, match='invalid retained counts'):
        _helper()(scans, admitted)


def test_all_baseline_admission_precedes_download_and_native_execution():
    module = ast.parse(_source())
    call = next(node for node in module.body if isinstance(node, ast.Assign)
                and isinstance(node.value, ast.Call)
                and isinstance(node.value.func, ast.Name)
                and node.value.func.id == 'archived_stock_baseline')
    native_or_network_calls = [node for node in ast.walk(module)
                              if isinstance(node, ast.Call) and (
                                  isinstance(node.func, ast.Name) and node.func.id == 'get'
                                  or isinstance(node.func, ast.Attribute)
                                  and isinstance(node.func.value, ast.Name)
                                  and node.func.value.id == 'subprocess'
                                  and node.func.attr == 'run')]
    assert native_or_network_calls
    assert all(call.lineno < node.lineno for node in native_or_network_calls)

