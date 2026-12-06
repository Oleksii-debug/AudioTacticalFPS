"""Run the existing local RES-07 smoke workflow in four independent modes.

No model download or product installation. Reports and transcripts stay in the
new local destination. A PASS is execution/export evidence, not acoustic or
accessibility qualification. An interrupted or failed mode cannot pass the matrix.
"""
import argparse
import json
import stat
from pathlib import Path

import run_product_smoke as smoke

MODES = ('en', 'uk', 'auto', 'multilingual')


def _bind_report(path, report, mode, runtime_pin, fixture_pin, model):
    if (type(report) is not dict or report.get('schema') != 'res07-product-smoke/1'
            or report.get('status') != 'PASS' or report.get('mode') != mode
            or report.get('expected_runtime_manifest_sha256') != runtime_pin
            or report.get('runtime_manifest_sha256') != runtime_pin
            or report.get('fixture_manifest_sha256') != fixture_pin
            or report['settings']['model'] != model
            or report['settings']['language'] != (mode if mode in ('en', 'uk') else 'auto')
            or report['settings']['multilingual'] is not (mode == 'multilingual')
            or type(report.get('exported_files')) is not int
            or report['exported_files'] != 4 * len(smoke.SELECTIONS[mode])
            or sorted(row['file'] for row in report['outputs']) != sorted(smoke.SELECTIONS[mode])
            or report.get('acoustic_quality') != 'NOT_QUALIFIED'):
        raise ValueError('Smoke report does not match the requested matrix case.')
    smoke._reviewed_digest(report['export_receipt_sha256'], 'export receipt')
    digest, raw = smoke.read_bound(path, smoke.MAX_ANNOTATION, lambda: False, retain=True)
    observed = json.loads(raw.decode('utf-8'), object_pairs_hook=smoke._unique_manifest_keys)
    if smoke.canonical(observed) != smoke.canonical(report):
        raise ValueError('Durable smoke report differs from the returned report.')
    return digest


def _require_directory(path):
    info = path.lstat()
    if (not stat.S_ISDIR(info.st_mode)
            or getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise ValueError('Expected an ordinary matrix publication directory.')


def _recheck_publication(case, report):
    """Re-read accepted export bytes after all independent cases have run."""
    exports = case / 'exports'
    for directory in (case.parent, case, exports, exports / 'files'):
        _require_directory(directory)
    digest, receipt_raw = smoke.read_bound(exports / 'transcription-export.json',
                                           smoke.MAX_ANNOTATION, lambda: False, retain=True)
    if digest != report['export_receipt_sha256']:
        raise ValueError('Smoke export receipt changed during matrix execution.')
    outputs = report['published_outputs']
    if type(outputs) is not list or len(outputs) != report['exported_files']:
        raise ValueError('Smoke export inventory is incomplete.')
    receipt = json.loads(receipt_raw.decode('utf-8'), object_pairs_hook=smoke._unique_manifest_keys)
    if (type(receipt) is not dict or 'outputs' not in receipt
            or smoke.canonical(receipt['outputs']) != smoke.canonical(outputs)):
        raise ValueError('Smoke export receipt inventory differs from the report.')
    expected_pairs = {(index, fmt) for index in range(len(smoke.SELECTIONS[report['mode']]))
                      for fmt in ('txt', 'srt', 'vtt', 'json')}
    files = (exports / 'files').resolve(strict=True)
    seen, seen_pairs = set(), set()
    expected_children = {files: set()}
    for output in outputs:
        indexes = output['source_indexes']
        if (type(indexes) is not list or len(indexes) != 1 or type(indexes[0]) is not int
                or type(output['format']) is not str or type(output['bytes']) is not int
                or output['bytes'] < 0):
            raise ValueError('Invalid separate smoke export metadata.')
        pair = (indexes[0], output['format'])
        if pair not in expected_pairs or pair in seen_pairs:
            raise ValueError('Unexpected or duplicate smoke export source/format.')
        seen_pairs.add(pair)
        relative = output['path']
        if (type(relative) is not str or '\\' in relative or ':' in relative
                or any(part in ('', '.', '..') for part in relative.split('/'))):
            raise ValueError('Invalid smoke export path.')
        path = files / relative
        child = path
        while child != files:
            parent = child.parent
            _require_directory(parent)
            expected_children.setdefault(parent, set()).add(child.name)
            child = parent
        resolved = path.resolve(strict=True)
        if not resolved.is_relative_to(files) or resolved in seen:
            raise ValueError('Unexpected or duplicate smoke export path.')
        seen.add(resolved)
        digest, raw = smoke.read_bound(path, smoke.MAX_ANNOTATION, lambda: False, retain=True)
        if digest != output['sha256'] or len(raw) != output['bytes']:
            raise ValueError('Smoke export changed during matrix execution.')
    if seen_pairs != expected_pairs:
        raise ValueError('Smoke export source/format inventory is incomplete.')
    for directory, children in expected_children.items():
        _require_directory(directory)
        remaining = children.copy()
        for child in directory.iterdir():
            if child.name not in remaining:
                raise ValueError('Unexpected smoke export namespace.')
            remaining.remove(child.name)
        if remaining:
            raise ValueError('Incomplete smoke export namespace.')


def run_matrix(runtime_manifest, corpus, destination, *, expected_runtime_sha256,
               expected_fixture_manifest_sha256, model='tiny'):
    runtime_pin = smoke._reviewed_digest(expected_runtime_sha256, 'runtime manifest')
    fixture_pin = smoke._reviewed_digest(expected_fixture_manifest_sha256, 'fixture manifest')
    destination = Path(destination).absolute()
    destination.mkdir(parents=True, exist_ok=False)
    path = destination / 'matrix.json'
    cases = {mode: {'status': 'NOT_RUN'} for mode in MODES}
    summary = dict(schema='res07-product-smoke-matrix/1', status='RUNNING',
                   runtime_manifest_sha256=runtime_pin, fixture_manifest_sha256=fixture_pin,
                   model=model, mode_order=list(MODES), cases=cases,
                   acoustic_quality='NOT_QUALIFIED', diarization='NOT_RUN', listening='NOT_RUN',
                   native_windows='NOT_RUN', nvda='NOT_RUN', system_network_isolation='NOT_RUN')

    def save():
        _require_directory(destination)
        smoke.atomic_json(path, summary)

    def recheck_completed():
        # Detect ordinary edits to earlier reports during subsequent cases. This
        # identifies observed snapshots, not an OS filesystem transaction.
        for mode, row in cases.items():
            if row['status'] == 'PASS':
                try:
                    _require_directory(destination)
                    _require_directory(destination / mode)
                    observed, raw = smoke.read_bound(destination / mode / 'report.json',
                                                     smoke.MAX_ANNOTATION, lambda: False, retain=True)
                    if observed != row['report_sha256']:
                        raise ValueError('Smoke report changed during matrix execution.')
                    report = json.loads(raw.decode('utf-8'), object_pairs_hook=smoke._unique_manifest_keys)
                    _recheck_publication(destination / mode, report)
                except Exception as error:
                    row.update(status='FAIL', error_type=type(error).__name__, error=str(error))

    save()
    for mode in MODES:
        row = cases[mode]
        row['status'] = 'RUNNING'
        save()
        report_path = destination / mode / 'report.json'
        try:
            report = smoke.run(runtime_manifest, corpus, destination / mode, mode, model=model,
                               expected_runtime_sha256=runtime_pin,
                               expected_fixture_manifest_sha256=fixture_pin)
            digest = _bind_report(report_path, report, mode, runtime_pin, fixture_pin, model)
            _recheck_publication(destination / mode, report)
            row.update(status='PASS', report=str(report_path.relative_to(destination).as_posix()),
                       report_sha256=digest, exported_files=report['exported_files'])
        except KeyboardInterrupt:
            row['status'] = 'INTERRUPTED'
            summary['status'] = 'INTERRUPTED'
            recheck_completed()
            save()
            return summary
        except Exception as error:
            row.update(status='FAIL', error_type=type(error).__name__, error=str(error))
        save()
    recheck_completed()
    summary['status'] = 'PASS' if all(row['status'] == 'PASS' for row in cases.values()) else 'FAIL'
    save()
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--runtime-manifest', required=True, type=Path)
    parser.add_argument('--reviewed-sha256', required=True)
    parser.add_argument('--fixture-manifest-sha256', required=True)
    parser.add_argument('--corpus', required=True, type=Path)
    parser.add_argument('--destination', required=True, type=Path)
    parser.add_argument('--model', default='tiny')
    args = parser.parse_args()
    summary = run_matrix(args.runtime_manifest, args.corpus, args.destination, model=args.model,
                         expected_runtime_sha256=args.reviewed_sha256,
                         expected_fixture_manifest_sha256=args.fixture_manifest_sha256)
    print(json.dumps({'status': summary['status'],
                      'cases': {mode: row['status'] for mode, row in summary['cases'].items()}}))
    return {'PASS': 0, 'FAIL': 1, 'INTERRUPTED': 130}[summary['status']]


if __name__ == '__main__':
    raise SystemExit(main())
