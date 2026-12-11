"""Matrix orchestration with a controlled smoke dependency; no model inference."""
import hashlib
import json
from pathlib import Path
import sys
from unittest import mock

import pytest
# Keep sibling script admission local to these fixture imports.
with mock.patch.object(sys, 'path', [str(Path(__file__).resolve().parent), *sys.path]):
    import run_product_smoke_matrix as matrix

RUNTIME = 'a' * 64
FIXTURE = 'b' * 64


def fixture_run(tmp_path, monkeypatch, bad=None):
    calls = []
    root = tmp_path / 'new matrix'

    def run(runtime, corpus, destination, mode, **kwargs):
        assert runtime == 'runtime' and corpus == 'corpus'
        assert kwargs == dict(model='tiny', expected_runtime_sha256=RUNTIME,
                              expected_fixture_manifest_sha256=FIXTURE)
        assert destination == root / mode
        saved = json.loads((root / 'matrix.json').read_text(encoding='utf-8'))
        assert saved['status'] == 'RUNNING' and saved['cases'][mode]['status'] == 'RUNNING'
        calls.append(mode)
        if mode == 'uk' and bad in ('interrupt', 'interrupt-output-edit'):
            if bad == 'interrupt-output-edit':
                (root / 'en' / 'exports' / 'files' / '0.txt').write_bytes(b'changed')
            raise KeyboardInterrupt
        if mode == 'uk' and bad == 'exception':
            raise RuntimeError('controlled failure')
        destination.mkdir()
        report = dict(schema='res07-product-smoke/1', status='PASS', mode=mode,
                      expected_runtime_manifest_sha256=RUNTIME, runtime_manifest_sha256=RUNTIME,
                      fixture_manifest_sha256=FIXTURE, acoustic_quality='NOT_QUALIFIED',
                      settings=dict(model='tiny', language=mode if mode in ('en', 'uk') else 'auto',
                                    multilingual=mode == 'multilingual'),
                      exported_files=4 * len(matrix.smoke.SELECTIONS[mode]),
                      export_receipt_sha256='c'*64,
                      outputs=[dict(file=name) for name in matrix.smoke.SELECTIONS[mode]])
        files = destination / 'exports' / 'files'
        files.mkdir(parents=True)
        published = []
        for index, name in enumerate(matrix.smoke.SELECTIONS[mode]):
            for fmt in ('txt', 'srt', 'vtt', 'json'):
                relative = f'{index}.{fmt}'
                data = f'{name}:{fmt}'.encode()
                (files / relative).write_bytes(data)
                published.append(dict(path=relative, format=fmt, source_indexes=[index],
                                      bytes=len(data), sha256=hashlib.sha256(data).hexdigest()))
        receipt = json.dumps({'outputs': published}).encode()
        (files.parent / 'transcription-export.json').write_bytes(receipt)
        report.update(published_outputs=published, export_receipt_sha256=hashlib.sha256(receipt).hexdigest())
        if mode == 'uk':
            if bad in ('schema', 'status', 'mode', 'runtime_manifest_sha256',
                       'expected_runtime_manifest_sha256', 'fixture_manifest_sha256',
                       'acoustic_quality', 'export_receipt_sha256'):
                report[bad] = 'wrong'
            elif bad in ('model', 'language', 'multilingual'):
                report['settings'][bad] = 'wrong'
            elif bad == 'count':
                report['exported_files'] -= 1
            elif bad == 'float-count':
                report['exported_files'] = float(report['exported_files'])
            elif bad == 'missing-output':
                report['outputs'].pop()
            elif bad == 'duplicate-output':
                report['outputs'][-1] = report['outputs'][0]
        raw = json.dumps(report).encode()
        if mode == 'uk' and bad == 'duplicate-key':
            raw = b'{"status":"FAIL",' + raw[1:]
        if mode == 'uk' and bad == 'different-disk':
            raw = b'{}'
        if not (mode == 'uk' and bad == 'missing-report'):
            (destination / 'report.json').write_bytes(raw)
        if mode == 'multilingual' and bad == 'earlier-edit':
            (root / 'en' / 'report.json').write_bytes(b'{}')
        if mode == 'multilingual':
            earlier = root / 'en' / 'exports'
            if bad == 'earlier-receipt-edit':
                (earlier / 'transcription-export.json').write_bytes(b'{}')
            elif bad == 'earlier-receipt-delete':
                (earlier / 'transcription-export.json').unlink()
            elif bad == 'earlier-output-edit':
                (earlier / 'files' / '0.txt').write_bytes(b'changed')
            elif bad == 'earlier-output-delete':
                (earlier / 'files' / '0.srt').unlink()
        if mode == 'multilingual' and bad in ('case-link', 'exports-link', 'files-link'):
            target = {'case-link': root / 'en', 'exports-link': root / 'en' / 'exports',
                      'files-link': root / 'en' / 'exports' / 'files'}[bad]
            moved = tmp_path / 'outside-publication'
            target.rename(moved)
            try:
                target.symlink_to(moved, target_is_directory=True)
            except OSError as error:
                pytest.skip(f'Directory symlinks unavailable: {error}')
        return report

    monkeypatch.setattr(matrix.smoke, 'run', run)
    return root, calls


def invoke(root):
    return matrix.run_matrix('runtime', 'corpus', root, expected_runtime_sha256=RUNTIME,
                             expected_fixture_manifest_sha256=FIXTURE)


def test_all_modes_are_independent_and_bound(tmp_path, monkeypatch):
    root, calls = fixture_run(tmp_path, monkeypatch)
    summary = invoke(root)
    assert calls == list(matrix.MODES)
    assert summary['status'] == 'PASS'
    assert summary['acoustic_quality'] == 'NOT_QUALIFIED' and summary['nvda'] == 'NOT_RUN'
    assert json.loads((root / 'matrix.json').read_text(encoding='utf-8')) == summary
    for mode, row in summary['cases'].items():
        assert row['status'] == 'PASS'
        assert row['report'] == mode + '/report.json'
        assert row['report_sha256'] == hashlib.sha256((root / row['report']).read_bytes()).hexdigest()


@pytest.mark.parametrize('bad', ['exception', 'schema', 'status', 'mode', 'runtime_manifest_sha256',
                                'expected_runtime_manifest_sha256', 'fixture_manifest_sha256',
                                'acoustic_quality', 'export_receipt_sha256', 'model', 'language',
                                'multilingual', 'count', 'float-count', 'missing-output',
                                'duplicate-output', 'duplicate-key', 'different-disk', 'missing-report'])
def test_failure_is_retained_and_other_modes_continue(tmp_path, monkeypatch, bad):
    root, calls = fixture_run(tmp_path, monkeypatch, bad)
    summary = invoke(root)
    assert calls == list(matrix.MODES)
    assert summary['status'] == 'FAIL'
    assert summary['cases']['uk']['status'] == 'FAIL'
    assert all(summary['cases'][mode]['status'] == 'PASS' for mode in ('en', 'auto', 'multilingual'))
    assert json.loads((root / 'matrix.json').read_text(encoding='utf-8')) == summary


def test_earlier_report_changed_during_later_case(tmp_path, monkeypatch):
    root, _ = fixture_run(tmp_path, monkeypatch, 'earlier-edit')
    summary = invoke(root)
    assert summary['status'] == 'FAIL' and summary['cases']['en']['status'] == 'FAIL'


def test_interrupt_preserves_unrun_modes(tmp_path, monkeypatch):
    root, calls = fixture_run(tmp_path, monkeypatch, 'interrupt')
    summary = invoke(root)
    assert calls == ['en', 'uk']
    assert summary['status'] == 'INTERRUPTED'
    assert [summary['cases'][mode]['status'] for mode in matrix.MODES] == [
        'PASS', 'INTERRUPTED', 'NOT_RUN', 'NOT_RUN']
    assert json.loads((root / 'matrix.json').read_text(encoding='utf-8')) == summary


def test_refuses_existing_destination(tmp_path, monkeypatch):
    root, calls = fixture_run(tmp_path, monkeypatch)
    root.mkdir()
    (root / 'keep').write_bytes(b'untouched')
    with pytest.raises(FileExistsError):
        invoke(root)
    assert not calls and (root / 'keep').read_bytes() == b'untouched'


@pytest.mark.parametrize('which', ['runtime', 'fixture'])
def test_invalid_pins_create_no_destination(tmp_path, monkeypatch, which):
    root, calls = fixture_run(tmp_path, monkeypatch)
    with pytest.raises(ValueError):
        matrix.run_matrix('runtime', 'corpus', root,
                          expected_runtime_sha256='bad' if which == 'runtime' else RUNTIME,
                          expected_fixture_manifest_sha256='bad' if which == 'fixture' else FIXTURE)
    assert not calls and not root.exists()


@pytest.mark.parametrize('bad', ['earlier-receipt-edit', 'earlier-receipt-delete',
                                'earlier-output-edit', 'earlier-output-delete'])
def test_earlier_publication_changed_during_later_case(tmp_path, monkeypatch, bad):
    root, calls = fixture_run(tmp_path, monkeypatch, bad)
    summary = invoke(root)
    assert calls == list(matrix.MODES)
    assert summary['status'] == 'FAIL' and summary['cases']['en']['status'] == 'FAIL'
    assert all(summary['cases'][mode]['status'] == 'PASS' for mode in ('uk', 'auto', 'multilingual'))


@pytest.mark.parametrize('bad', ['case-link', 'exports-link', 'files-link'])
def test_earlier_publication_redirected_outside_matrix(tmp_path, monkeypatch, bad):
    root, calls = fixture_run(tmp_path, monkeypatch, bad)
    summary = invoke(root)
    assert calls == list(matrix.MODES)
    assert summary['status'] == 'FAIL' and summary['cases']['en']['status'] == 'FAIL'


def test_interrupt_rechecks_prior_success(tmp_path, monkeypatch):
    root, calls = fixture_run(tmp_path, monkeypatch, 'interrupt-output-edit')
    summary = invoke(root)
    assert calls == ['en', 'uk']
    assert summary['status'] == 'INTERRUPTED'
    assert [summary['cases'][mode]['status'] for mode in matrix.MODES] == [
        'FAIL', 'INTERRUPTED', 'NOT_RUN', 'NOT_RUN']
    assert json.loads((root / 'matrix.json').read_text(encoding='utf-8')) == summary


@pytest.mark.parametrize('bad', ['receipt-inventory', 'receipt-duplicate-key', 'duplicate-pair',
                                'wrong-format', 'wrong-index', 'bool-index', 'float-index',
                                'grouped-index', 'float-bytes'])
def test_rejects_consistently_pinned_but_invalid_inventory(tmp_path, monkeypatch, bad):
    root, calls = fixture_run(tmp_path, monkeypatch)
    run = matrix.smoke.run

    def corrupt(runtime, corpus, destination, mode, **kwargs):
        report = run(runtime, corpus, destination, mode, **kwargs)
        if mode == 'auto':
            # The previous malformed case must already be FAIL, not pending recheck.
            saved = json.loads((root / 'matrix.json').read_text(encoding='utf-8'))
            assert saved['cases']['uk']['status'] == 'FAIL'
        if mode != 'uk':
            return report
        outputs = report['published_outputs']
        if bad == 'duplicate-pair':
            outputs[1]['format'] = outputs[0]['format']
        elif bad == 'wrong-format':
            outputs[0]['format'] = 'wav'
        elif bad == 'wrong-index':
            outputs[0]['source_indexes'] = [len(matrix.smoke.SELECTIONS[mode])]
        elif bad == 'bool-index':
            outputs[0]['source_indexes'] = [False]
        elif bad == 'float-index':
            outputs[0]['source_indexes'] = [0.0]
        elif bad == 'grouped-index':
            outputs[0]['source_indexes'] = [0, 1]
        elif bad == 'float-bytes':
            outputs[0]['bytes'] = float(outputs[0]['bytes'])
        receipt = json.dumps({'outputs': outputs[:-1] if bad == 'receipt-inventory' else outputs}).encode()
        if bad == 'receipt-duplicate-key':
            receipt = b'{"outputs":[],' + receipt[1:]
        (destination / 'exports' / 'transcription-export.json').write_bytes(receipt)
        report['export_receipt_sha256'] = hashlib.sha256(receipt).hexdigest()
        (destination / 'report.json').write_text(json.dumps(report), encoding='utf-8')
        return report

    monkeypatch.setattr(matrix.smoke, 'run', corrupt)
    summary = invoke(root)
    assert calls == list(matrix.MODES)
    assert summary['status'] == 'FAIL' and summary['cases']['uk']['status'] == 'FAIL'
    assert all(summary['cases'][mode]['status'] == 'PASS' for mode in ('en', 'auto', 'multilingual'))


@pytest.mark.parametrize('bad', ['extra-file', 'extra-dir', 'extra-nested-file', 'extra-before-pass',
                                'extra-before-interrupt'])
def test_rejects_unlisted_export_namespace(tmp_path, monkeypatch, bad):
    root, calls = fixture_run(tmp_path, monkeypatch)
    run = matrix.smoke.run

    def corrupt(runtime, corpus, destination, mode, **kwargs):
        if mode == 'uk' and bad == 'extra-before-interrupt':
            (root / 'en' / 'exports' / 'files' / 'unexpected.txt').write_bytes(b'extra')
            raise KeyboardInterrupt
        report = run(runtime, corpus, destination, mode, **kwargs)
        if mode == 'en' and bad == 'extra-nested-file':
            files = destination / 'exports' / 'files'
            (files / 'nested').mkdir()
            (files / '0.txt').rename(files / 'nested' / '0.txt')
            report['published_outputs'][0]['path'] = 'nested/0.txt'
            receipt = json.dumps({'outputs': report['published_outputs']}).encode()
            (files.parent / 'transcription-export.json').write_bytes(receipt)
            report['export_receipt_sha256'] = hashlib.sha256(receipt).hexdigest()
            (destination / 'report.json').write_text(json.dumps(report), encoding='utf-8')
        if mode == 'en' and bad == 'extra-before-pass':
            (destination / 'exports' / 'files' / 'unexpected.txt').write_bytes(b'extra')
        if mode == 'multilingual':
            files = root / 'en' / 'exports' / 'files'
            if bad == 'extra-file':
                (files / 'unexpected.txt').write_bytes(b'extra')
            elif bad == 'extra-dir':
                (files / 'unexpected').mkdir()
            elif bad == 'extra-nested-file':
                (files / 'nested' / 'unexpected.txt').write_bytes(b'extra')
        return report

    monkeypatch.setattr(matrix.smoke, 'run', corrupt)
    summary = invoke(root)
    assert summary['cases']['en']['status'] == 'FAIL'
    if bad == 'extra-before-interrupt':
        assert calls == ['en'] and summary['status'] == 'INTERRUPTED'
        assert summary['cases']['auto']['status'] == 'NOT_RUN'
    else:
        assert calls == list(matrix.MODES) and summary['status'] == 'FAIL'
        assert all(summary['cases'][mode]['status'] == 'PASS' for mode in ('uk', 'auto', 'multilingual'))


def test_accepts_exact_nested_namespace(tmp_path, monkeypatch):
    root, calls = fixture_run(tmp_path, monkeypatch)
    run = matrix.smoke.run

    def nest(runtime, corpus, destination, mode, **kwargs):
        report = run(runtime, corpus, destination, mode, **kwargs)
        files = destination / 'exports' / 'files'
        (files / 'nested').mkdir()
        for output in report['published_outputs']:
            old = output['path']
            (files / old).rename(files / 'nested' / old)
            output['path'] = 'nested/' + old
        receipt = json.dumps({'outputs': report['published_outputs']}).encode()
        (files.parent / 'transcription-export.json').write_bytes(receipt)
        report['export_receipt_sha256'] = hashlib.sha256(receipt).hexdigest()
        (destination / 'report.json').write_text(json.dumps(report), encoding='utf-8')
        return report

    monkeypatch.setattr(matrix.smoke, 'run', nest)
    assert invoke(root)['status'] == 'PASS'
    assert calls == list(matrix.MODES)
