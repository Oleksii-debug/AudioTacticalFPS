"""Preserve completed outputs while the unchanged four-mode matrix is running.

One-off Linux qualification support, not product code and not an inference runner.
The caller must first admit the exact installed wheel/source/runtime and retain
its existing owned-child timeout and cleanup. Call checkpoint() from that owner's
polling loop, then checkpoint(final=True) after the child has settled.

This helper reads the live matrix and writes only a separate new evidence folder.
It never supplies a PASS verdict for the matrix and never resumes partial runs.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import stat
import uuid


COMMIT = '374ac3110e0d55423675eee9de509d7260c2f60f'
HELPERS = {
    'run_product_smoke_matrix.py': 'fd6917b772dac3ea59e189b7b9f111f321a1a8c1',
    'run_product_smoke.py': '49ddfee1987bec97e7bdc367d23778f693301e69',
    'score_observation.py': '6def34797c7170dc2b1eb417d7d0a3324483d35a',
}


def _plain_directory(path):
    info = path.lstat()
    if (not stat.S_ISDIR(info.st_mode) or stat.S_ISLNK(info.st_mode)
            or getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise ValueError('Evidence paths require ordinary directories.')


def _directory_chain(path):
    for current in (*reversed(path.parents), path):
        _plain_directory(current)


def _sync_directory(path):
    descriptor = os.open(path, os.O_RDONLY | getattr(os, 'O_DIRECTORY', 0))
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _new_file(path, raw):
    # All destinations belong to the fresh evidence tree, never the live run.
    _directory_chain(path.parent)
    with path.open('xb') as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())


def _json_bytes(value):
    return (json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False)
            + '\n').encode('utf-8')


class MatrixOutputPreserver:
    def __init__(self, matrix, source, destination, *, source_commit,
                 wheel_sha256, runtime_sha256, fixture_sha256, model='small'):
        if os.name != 'posix' or source_commit != COMMIT:
            raise ValueError('This preserved-run helper is bound to the reviewed Linux commit.')
        self.matrix = matrix
        self.smoke = matrix.smoke
        self.source = Path(source).absolute()
        self.destination = Path(destination).absolute()
        _directory_chain(self.source.parent)
        _directory_chain(self.destination.parent)
        if (self.source == self.destination or self.source.is_relative_to(self.destination)
                or self.destination.is_relative_to(self.source)):
            raise ValueError('The evidence folder must be separate from the live matrix.')
        self.runtime_pin = self.smoke._reviewed_digest(runtime_sha256, 'runtime manifest')
        self.fixture_pin = self.smoke._reviewed_digest(fixture_sha256, 'fixture manifest')
        self.wheel_pin = self.smoke._reviewed_digest(wheel_sha256, 'installed wheel')
        self.model = model
        # These are the exact unchanged helpers used by the selected matrix.
        helper_root = Path(matrix.__file__).resolve(strict=True).parent
        helper_bindings = {}
        for name, expected in HELPERS.items():
            path = helper_root / name
            raw = path.read_bytes()
            observed = hashlib.sha1(b'blob ' + str(len(raw)).encode('ascii')
                                    + b'\0' + raw).hexdigest()
            if observed != expected:
                raise ValueError('Matrix helper differs from the reviewed source: ' + name)
            helper_bindings[name] = {
                'git_blob': observed, 'sha256': hashlib.sha256(raw).hexdigest()}
        if Path(self.smoke.__file__).resolve(strict=True) != helper_root / 'run_product_smoke.py':
            raise ValueError('The matrix smoke helper resolves outside its reviewed folder.')
        if Path(self.smoke.read_bound.__code__.co_filename).resolve(strict=True) != helper_root / 'score_observation.py':
            raise ValueError('The matrix bounded reader resolves outside its reviewed folder.')
        self.destination.mkdir(exist_ok=False)
        (self.destination / 'matrix-observations').mkdir()
        self.index = {
            'schema': 'resonance-matrix-output-preservation/1',
            'phase': 'OBSERVING',
            'matrix_qualification': 'NOT_ATTESTED_BY_PRESERVER',
            'source_commit': source_commit, 'wheel_sha256': self.wheel_pin,
            'runtime_manifest_sha256': self.runtime_pin,
            'fixture_manifest_sha256': self.fixture_pin,
            'model': model, 'live_matrix': str(self.source),
            'helper_bindings': helper_bindings, 'completed_modes': {},
            'latest_matrix': None,
            'limitations': [
                'A completed mode is only an observed snapshot, not a complete matrix verdict.',
                'The unchanged matrix and the owning process must separately finish successfully.',
                'No runtime, model, input media, live SQLite state or private worker is copied.',
                'Acoustic quality, listening, native Windows and NVDA are not qualified.',
            ],
        }
        self._save_index()

    def _save_index(self):
        _directory_chain(self.destination)
        temporary = self.destination / ('.preservation-' + uuid.uuid4().hex + '.json')
        _new_file(temporary, _json_bytes(self.index))
        os.replace(temporary, self.destination / 'preservation.json')
        _sync_directory(self.destination)

    def _read(self, path):
        return self.smoke.read_bound(path, self.smoke.MAX_ANNOTATION,
                                     lambda: False, retain=True)

    def _record_file(self, root, relative, raw, inventory):
        destination = root / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        _new_file(destination, raw)
        inventory[relative] = {'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}

    def _preserve_mode(self, mode, row):
        if row.get('report') != mode + '/report.json':
            raise ValueError('Matrix report path differs from its fixed mode.')
        case = self.source / mode
        report_digest, raw = self._read(case / 'report.json')
        report = json.loads(raw.decode('utf-8'), object_pairs_hook=self.smoke._unique_manifest_keys)
        admitted = self.matrix._bind_report(case / 'report.json', report, mode,
                                            self.runtime_pin, self.fixture_pin, self.model)
        if (report_digest != admitted or admitted != row.get('report_sha256')
                or report['exported_files'] != row.get('exported_files')):
            raise ValueError('Matrix mode does not bind its durable report.')
        self.matrix._recheck_publication(case, report)
        output = self.destination / mode
        previous = self.index['completed_modes'].get(mode)
        if previous is not None:
            if previous['report_sha256'] != admitted:
                raise ValueError('A previously preserved mode was replaced.')
            if self.matrix._bind_report(output / 'report.json', report, mode,
                                        self.runtime_pin, self.fixture_pin, self.model) != admitted:
                raise ValueError('The preserved mode report changed.')
            self.matrix._recheck_publication(output, report)
            return
        # A marker is written only after every copied byte has been rechecked.
        # Interrupted partial directories never become completed modes.
        output.mkdir(exist_ok=False)
        inventory = {}
        self._record_file(output, 'report.json', raw, inventory)
        receipt_digest, receipt = self._read(case / 'exports/transcription-export.json')
        if receipt_digest != report['export_receipt_sha256']:
            raise ValueError('The source export receipt changed before preservation.')
        self._record_file(output, 'exports/transcription-export.json', receipt, inventory)
        for item in report['published_outputs']:
            relative = item['path']  # Admitted by the existing publication verifier above.
            digest, contents = self._read(case / 'exports/files' / relative)
            if digest != item['sha256'] or len(contents) != item['bytes']:
                raise ValueError('An export changed while it was being preserved.')
            self._record_file(output, 'exports/files/' + relative, contents, inventory)
        if self.matrix._bind_report(output / 'report.json', report, mode,
                                    self.runtime_pin, self.fixture_pin, self.model) != admitted:
            raise ValueError('Copied report bytes differ.')
        self.matrix._recheck_publication(output, report)
        self.matrix._recheck_publication(case, report)
        marker = {
            'schema': 'resonance-preserved-matrix-mode/1',
            'observation': 'COMPLETED_MODE_BYTES_PRESERVED',
            'source_report_status': 'PASS', 'mode': mode,
            'source_commit': COMMIT, 'wheel_sha256': self.wheel_pin,
            'report_sha256': admitted, 'exported_files': report['exported_files'],
            'export_receipt_sha256': receipt_digest, 'job_id': report['job_id'],
            'matrix_qualification': 'NOT_ATTESTED_BY_PRESERVER', 'files': inventory,
        }
        _new_file(output / 'preserved-mode.json', _json_bytes(marker))
        for directory in sorted((path for path in output.rglob('*') if path.is_dir()),
                                key=lambda path: len(path.parts), reverse=True):
            _sync_directory(directory)
        _sync_directory(output)
        _sync_directory(self.destination)
        self.index['completed_modes'][mode] = {
            'report_sha256': admitted, 'exported_files': report['exported_files'],
            'marker': mode + '/preserved-mode.json',
        }
        self._save_index()

    def checkpoint(self, *, final=False):
        """Read a producer snapshot; final=True is called only after owner settlement."""
        try:
            digest, raw = self._read(self.source / 'matrix.json')
        except (OSError, ValueError) as error:
            # A live producer atomically replaces matrix.json. A transient read
            # cannot become evidence; after settlement the same error is fatal.
            if final:
                self.index.update(phase='INCOMPLETE', final_read_error=str(error))
                self._save_index()
                raise
            return False
        if (not final and self.index['latest_matrix'] is not None
                and self.index['latest_matrix']['sha256'] == digest):
            return False
        summary = json.loads(raw.decode('utf-8'), object_pairs_hook=self.smoke._unique_manifest_keys)
        if (summary.get('schema') != 'res07-product-smoke-matrix/1'
                or summary.get('runtime_manifest_sha256') != self.runtime_pin
                or summary.get('fixture_manifest_sha256') != self.fixture_pin
                or summary.get('model') != self.model
                or summary.get('mode_order') != list(self.matrix.MODES)
                or set(summary.get('cases', {})) != set(self.matrix.MODES)
                or summary.get('status') not in ('RUNNING', 'PASS', 'FAIL', 'INTERRUPTED')):
            raise ValueError('Observed matrix differs from the selected run.')
        snapshot = self.destination / 'matrix-observations' / (digest + '.json')
        if snapshot.exists():
            copied_digest, copied = self._read(snapshot)
            if copied_digest != digest or copied != raw:
                raise ValueError('A retained matrix observation changed.')
        else:
            _new_file(snapshot, raw)
            _sync_directory(snapshot.parent)
        self.index['latest_matrix'] = {
            'sha256': digest, 'path': snapshot.relative_to(self.destination).as_posix(),
            'source_status': summary['status'],
            'source_mode_statuses': {mode: summary['cases'][mode]['status']
                                     for mode in self.matrix.MODES},
        }
        for mode in self.matrix.MODES:
            row = summary['cases'][mode]
            if row.get('status') == 'PASS':
                self._preserve_mode(mode, row)
        if final:
            self.index['phase'] = ('FINAL_OBSERVATION' if summary['status'] != 'RUNNING'
                                   else 'SOURCE_INCOMPLETE')
        self._save_index()
        return True
