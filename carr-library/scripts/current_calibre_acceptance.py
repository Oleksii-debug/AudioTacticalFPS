"""Current installed Calibre acceptance with actual pinned public inputs.

This CI-only wrapper creates six unprotected synthetic fixtures through the
current native owner and retains the two exact public CHM/DjVu inputs. The
unchanged existing calibre_conversion_acceptance.qualify performs all eight
real reading conversions. The calling gate supplies the fixed acquired
runtime and read-back outbound rules; this script downloads nothing.
"""
from contextlib import contextmanager
from hashlib import sha1, sha256
import argparse
import importlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import stat
import struct
import sys
import sysconfig
import tempfile
import time
import traceback
from unittest.mock import patch

MODULE_PINS = {
    "carr_library": {
        "relative": "carr_library/__init__.py",
        "git_blob": "e1c00d8eef35e3406c7bf4240adea8fd61a2793f"
    },
    "carr_library.audio.jobs": {
        "relative": "carr_library/audio/jobs.py",
        "git_blob": "5aa752490ed875aaba4eda1d875d52cb26e3d7b8"
    },
    "carr_library.audio.paths": {
        "relative": "carr_library/audio/paths.py",
        "git_blob": "232c3ab4368962433fa17c4cc2487776cbf76c8f"
    },
    "carr_library.audio.capture_process": {
        "relative": "carr_library/audio/capture_process.py",
        "git_blob": "ddd61338d2c4fa7b3423bf4e7bc05a556483dc78"
    },
    "carr_library.audio.capture_types": {
        "relative": "carr_library/audio/capture_types.py",
        "git_blob": "a94b63e644f800b80b0cb507d52377c8416052bb"
    },
    "carr_library.audio.windows_job": {
        "relative": "carr_library/audio/windows_job.py",
        "git_blob": "64953a31f6949c9f85ff5a2c6426f6126715e473"
    },
    "carr_library.audio.cleanup": {
        "relative": "carr_library/audio/cleanup.py",
        "git_blob": "f73a023a1078cce32138bfe0d8ba88076f40da4c"
    },
    "carr_library.native_file_metadata": {
        "relative": "carr_library/native_file_metadata.py",
        "git_blob": "3f18a718bc05fb0d1c0f148d0fbcde585a9e2d8a"
    },
    "carr_library.conversion": {
        "relative": "carr_library/conversion/__init__.py",
        "git_blob": "50d168925c3f9548ec6b72a234e152301ccea7e6"
    },
    "carr_library.conversion.service": {
        "relative": "carr_library/conversion/service.py",
        "git_blob": "a8d4e91f98020cc1972e8ade631977ea5a0c65b5"
    },
    "carr_library.conversion.office": {
        "relative": "carr_library/conversion/office.py",
        "git_blob": "789b362329970564229bc9dc669c57059953c28a"
    },
    "carr_library.conversion.worker": {
        "relative": "carr_library/conversion/worker.py",
        "git_blob": "024e7415f9a2584ec5c4fd4cc9122a29dde922ad"
    },
    "carr_library.conversion.models": {
        "relative": "carr_library/conversion/models.py",
        "git_blob": "eedd0780c167f101b7493f0186fc406739c95f0e"
    },
    "carr_library.conversion.capabilities": {
        "relative": "carr_library/conversion/capabilities.py",
        "git_blob": "1d0e23a98e2eee6827ec9f4f33e9eb13a314a903"
    },
    "carr_library.conversion.adapters": {
        "relative": "carr_library/conversion/adapters.py",
        "git_blob": "24d33372871b90bf48e2ddf569f3daf9a370bfad"
    },
    "carr_library.extract.document_formats": {
        "relative": "carr_library/extract/document_formats.py",
        "git_blob": "3e788c31efd61c2a1fae06a0f2b6a8849649e346"
    },
    "carr_library.extract.document_formats_xml": {
        "relative": "carr_library/extract/document_formats_xml.py",
        "git_blob": "c7325055e72a2eee4961fb4644eb9d0ec1ed77ab"
    },
    "carr_library.extract.document_formats_text": {
        "relative": "carr_library/extract/document_formats_text.py",
        "git_blob": "4ced9b1b5813b27d6b74db90a3ec3be6e89dece2"
    },
    "carr_library.extract.page_ocr": {
        "relative": "carr_library/extract/page_ocr.py",
        "git_blob": "1e49627cfbe521de1bc57f22986c7efddcb82437"
    },
    "carr_library.ingest.worker": {
        "relative": "carr_library/ingest/worker.py",
        "git_blob": "96318bf135f8df81028323c0dbcd4685827c8cef"
    },
    "carr_library.ingest.pipeline": {
        "relative": "carr_library/ingest/pipeline.py",
        "git_blob": "8b9d03992dfc66fee010723ae1a55eab012d40c3"
    },
    "carr_library.catalog.intake": {
        "relative": "carr_library/catalog/intake.py",
        "git_blob": "6e363c7501a9803551046a01cee0024bf117cdc1"
    },
    "carr_library.data_paths": {
        "relative": "carr_library/data_paths.py",
        "git_blob": "4eaa42c376d501f9d0f8f71e27d6a82724a00600"
    },
    "carr_library.operations": {
        "relative": "carr_library/operations/__init__.py",
        "git_blob": "93c56c0e9a9ed0ce87f9ff8a4a1f46fc1fca05f7"
    },
    "carr_library.operations.broker": {
        "relative": "carr_library/operations/broker.py",
        "git_blob": "7a472bcc07a8f0de289e0f278fd9f7747728a3da"
    },
    "carr_library.operations.models": {
        "relative": "carr_library/operations/models.py",
        "git_blob": "2cbf7ebddfa4492ca2b0774a1cf9e6be42f915af"
    },
    "carr_library.operations._locks": {
        "relative": "carr_library/operations/_locks.py",
        "git_blob": "ba39ee8380c70b8088632a8feda8c2879b568ec2"
    },
    "carr_library.operations._state": {
        "relative": "carr_library/operations/_state.py",
        "git_blob": "b9dbe94ba9f4e2f8dc4a6b637e344f44abceb91b"
    },
    "carr_library.conversion.calibre": {
        "relative": "carr_library/conversion/calibre.py",
        "git_blob": "9c38f72017f962b4ac52d38c2a5cfb99a7c104ed"
    },
    "carr_library.audio.model_manifest": {
        "relative": "carr_library/audio/model_manifest.py",
        "git_blob": "9e2cb3346ff5439e35427bb1ba46236d093fe53d"
    }
}
PREPARER_BLOB = '60a8559e7ce34f568d05806947fe64e01cc9ce76'
ACCEPTANCE_BLOB = '497549f2aead724fc42231594578a6476e69a180'
FORMATS = ('.azw', '.azw3', '.chm', '.djvu', '.lit', '.mobi', '.prc', '.tcr')
TEXT = 'Synthetic selected-format reading document. Exact source remains separate.'
MAX_MODULE_BYTES = 2 * 1024**2
MAX_SOURCE_BYTES = 64 * 1024**2
MAX_REPORT_BYTES = 256 * 1024
REQUIRED_CHECKS = ["source_modules_before","loaded_modules_before","runtime_inputs_before","selected_core_before","actual_calibre_version","actual_pandoc_version","fixture_prc","fixture_mobi","fixture_azw","fixture_azw3","fixture_lit","fixture_tcr","fixture_chm","fixture_djvu","fixture_manifest","actual_calibre_eight","native_owner_settlement","resource_leases_released","selected_core_after","pandoc_after","runtime_inputs_after","source_modules_after","loaded_modules_after","temporary_files_removed"]
WORKER_BOOTSTRAP = ("import sys,runpy; sys.path[:0]=sys.argv[1:]; "
                    "runpy.run_module('carr_library.ingest.worker',run_name='__main__')")

def require(value, message):
    if not value:
        raise AssertionError(message)


def identity(info):
    return [info.st_dev, info.st_ino, info.st_mode, info.st_nlink,
            info.st_size, info.st_mtime_ns, info.st_ctime_ns]


def directory(path):
    path = Path(path)
    require(path.is_absolute() and not str(path).startswith(('\\\\', '//')),
            'Use an absolute local directory.')
    for item in (*reversed(path.parents), path):
        info = item.lstat()
        require(stat.S_ISDIR(info.st_mode) and not stat.S_ISLNK(info.st_mode)
                and not getattr(info, 'st_file_attributes', 0) & 0x400,
                'Directory ancestry contains a link, reparse point or non-directory.')
    require(path.resolve(strict=True) == path, 'Directory route is not canonical.')
    return path


def read_file(path, maximum):
    path = Path(path)
    directory(path.parent)
    before = path.lstat()
    require(stat.S_ISREG(before.st_mode) and not stat.S_ISLNK(before.st_mode)
            and before.st_nlink == 1
            and not getattr(before, 'st_file_attributes', 0) & 0x400
            and 0 <= before.st_size <= maximum,
            'File is linked, nonregular or exceeds its fixed allowance.')
    with path.open('rb') as stream:
        require(identity(os.fstat(stream.fileno())) == identity(before),
                'Opened descriptor does not match the selected file.')
        raw = stream.read(maximum + 1)
        require(identity(os.fstat(stream.fileno())) == identity(before),
                'Opened file changed during the read.')
    require(len(raw) == before.st_size and len(raw) <= maximum
            and identity(path.lstat()) == identity(before),
            'Selected file changed during the read.')
    return raw, dict(path=str(path), identity=identity(before), bytes=len(raw),
                    sha256=sha256(raw).hexdigest(),
                    git_blob=sha1(b'blob ' + str(len(raw)).encode('ascii') + b'\0' + raw).hexdigest())


def source_snapshot(source_root):
    result = {}
    for name, row in MODULE_PINS.items():
        _, found = read_file(source_root / row['relative'], MAX_MODULE_BYTES)
        require(found['git_blob'] == row['git_blob'], 'Source pin mismatch: ' + name)
        result[name] = found
    return result


def loaded_snapshot(source_root, mode):
    root = source_root if mode == 'source' else directory(
        Path(sysconfig.get_paths()['purelib']).absolute())
    result = {}
    for name, row in MODULE_PINS.items():
        module = importlib.import_module(name)
        require(type(getattr(module, '__file__', None)) is str,
                'A required current module has no concrete source origin.')
        found_path = Path(module.__file__).absolute()
        expected = root / row['relative']
        require(found_path == expected, 'Loaded module has an unexpected origin: ' + name)
        if mode == 'installed':
            require(not found_path.is_relative_to(source_root),
                    'Installed execution imported the checkout package.')
        _, found = read_file(found_path, MAX_MODULE_BYTES)
        require(found['git_blob'] == row['git_blob'], 'Loaded module pin mismatch: ' + name)
        result[name] = found
    return result


def palmdoc(text):
    body = text.encode('ascii')
    header = bytearray(78)
    title = b'Synthetic PalmDoc\0'
    header[:len(title)] = title
    header[60:68] = b'TEXtREAd'
    header[76:78] = struct.pack('>H', 2)
    records = struct.pack('>II', 96, 0) + struct.pack('>II', 112, 1) + b'\0\0'
    metadata = struct.pack('>HHIHHI', 1, 0, len(body), 1, 4096, 0)
    return bytes(header) + records + metadata + body


def write_new(path, raw):
    with path.open('xb') as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())


class ObservedJobs:
    """Observe the real current owner without replacing its class or execution."""
    def __init__(self):
        from carr_library.audio.windows_job import JobProcess
        self.job_class = JobProcess
        self.rows = []
        self.phase = 'unselected'
        self.original = JobProcess.__init__

    def __enter__(self):
        observer = self
        def initialize(process, args, *positional, **keywords):
            external = [keywords.get(name) for name in ('stdin_file', 'stdout', 'stderr')]
            source = keywords.get('stdin_file')
            request = getattr(source, 'name', None)
            row = dict(process=process, phase=observer.phase, args=tuple(args),
                       streams=[stream for stream in external if hasattr(stream, 'closed')],
                       request_parent=Path(request).parent if type(request) is str else None,
                       constructed=False)
            observer.rows.append(row)
            observer.original(process, args, *positional, **keywords)
            row['constructed'] = True
            row['streams'] += [stream for stream in
                               (process.stdin, process.stdout, process.stderr)
                               if hasattr(stream, 'closed')]
        self.patch = patch.object(self.job_class, '__init__', initialize)
        self.patch.__enter__()
        return self

    def __exit__(self, *exc):
        return self.patch.__exit__(*exc)

    @staticmethod
    def settled(row):
        process = row['process']
        native = getattr(process, '_process', None)
        return (getattr(process, 'returncode', None) is not None
                and not getattr(process, '_job', None)
                and native is not None and not native.hProcess and not native.hThread
                and not getattr(process, '_members', None)
                and all(stream.closed for stream in row['streams']))

    def settle(self):
        from carr_library.audio.capture_process import stop_owned_process
        for row in self.rows:
            process = row['process']
            if not self.settled(row):
                # The shared synchronous owner retains every pending identity.
                # The enclosing CI process owns the unchanged 1200-second cap.
                if getattr(process, '_job', None) or getattr(
                        getattr(process, '_process', None), 'hProcess', None):
                    stop_owned_process(process)
        require(all(self.settled(row) for row in self.rows),
                'Native owner or its actual streams remain unconfirmed.')

    def receipt(self):
        return [dict(phase=row['phase'], pid=getattr(row['process'], 'pid', None),
                     returncode=getattr(row['process'], 'returncode', None),
                     constructed=row['constructed'],
                     actual_job_and_process_handles_closed=self.settled(row),
                     diagnostic_streams_closed=all(stream.closed for stream in row['streams']),
                     request_directory_removed=(not os.path.lexists(row['request_parent'])
                         if row['request_parent'] is not None else None))
                for row in self.rows]



def load_helper(source_root, name, filename, expected):
    path = source_root.parent / 'scripts' / filename
    raw, row = read_file(path, MAX_MODULE_BYTES)
    require(row['git_blob'] == expected, 'Current acceptance helper source differs: ' + filename)
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module, row


def inputs(preparer, runtime_path):
    raw, receipt = read_file(runtime_path, MAX_REPORT_BYTES)
    value = json.loads(raw)
    require(value['schema'] == 'carr-current-selected-runtime/1'
            and value['status'] == 'PASS'
            and value['runtimes'] == preparer.RUNTIMES
            and value['fixtures'] == preparer.FIXTURES
            and value['donor_lock_git_blob'] == preparer.DONOR_LOCK_BLOB
            and value['cleanup_helper_git_blob'] == preparer.CI_BLOB,
            'Pinned public acquisition receipt differs.')
    root = directory(Path(value['root']))
    require(root.parent == directory(Path(os.environ['RUNNER_TEMP']))
            and [root.stat().st_dev, root.stat().st_ino] == value['root_identity'],
            'Acquired runtime root identity differs.')
    downloads = directory(root / 'downloads')
    require(str(downloads) == value['downloads'], 'Downloaded input root differs.')
    found = {}
    for item in (*preparer.RUNTIMES, *preparer.FIXTURES):
        name = item.get('filename', item.get('name'))
        path = downloads / name
        maximum = item.get('maximum_bytes', item['bytes'])
        row = preparer.snapshot(path, maximum)
        require(row == value['inputs'][name] and row['bytes'] == item['bytes'],
                'The exact public input bytes changed: ' + name)
        if 'sha256' in item:
            require(row['sha256'] == item['sha256'], 'Runtime archive hash differs: ' + name)
        else:
            raw, observed = read_file(path, maximum)
            require(observed['git_blob'] == item['git_blob_sha1']
                    and observed['sha256'] == row['sha256'], 'Public fixture or notice differs: ' + name)
        found[name] = row
    require(set(found) == set(value['inputs']) and set(value['selected']) == {'calibre', 'pandoc'},
            'The closed six-input/dual-runtime inventory differs.')
    for name, executable in value['selected'].items():
        selected = Path(executable)
        directory(selected.parent)
        require(selected.is_relative_to(root / 'expanded' / name)
                and selected.name == {'calibre': 'ebook-convert.exe', 'pandoc': 'pandoc.exe'}[name],
                'The selected native executable escapes its acquired root.')
        preparer.snapshot(selected, 256 * 1024**2)
    return value, dict(receipt=receipt, inputs=found)


@contextmanager
def observed_releases(observer, rows):
    """Observe actual lease release after real native settlement; never replace it."""
    from carr_library.operations.broker import ResourceLease
    original = ResourceLease.release
    def release(lease):
        was_released = lease._released
        quiet_before = all(observer.settled(row) for row in observer.rows)
        result = original(lease)
        if not was_released:
            rows.append(dict(id=lease.id, native_family_quiet_before_release=quiet_before,
                             released=lease._released, lock_held=lease._lock.held,
                             cleanup_pending=lease.cleanup_pending,
                             record_remaining=os.path.lexists(
                                 lease.broker.leases_root / (lease.id + '.json'))))
        return result
    with patch.object(ResourceLease, 'release', release):
        yield


def native(executable, arguments, stage, broker, *, selection=None, seconds=120):
    from contextlib import nullcontext
    from carr_library.audio.capture_process import run_process, wait_for_cleanup
    from carr_library.audio.capture_types import AudioBudget, AudioCleanupPending
    from carr_library.conversion.calibre import _environment
    from carr_library.operations.models import ResourceRequest
    request = ResourceRequest(cpu_slots=2, memory_bytes=3 * 1024**3,
                              disk_path=stage, disk_bytes=256 * 1024**2)
    if selection is not None:
        for name in ('home', 'config', 'cache', 'temporary'):
            (stage / name).mkdir()
        environment = _environment(stage, executable.parent)
        held = selection.lease(selection.snapshot())
    else:
        environment = {key: os.environ[key] for key in ('SYSTEMROOT', 'WINDIR') if key in os.environ}
        environment.update(PATH=str(Path(os.environ['SYSTEMROOT']) / 'System32'),
                           TEMP=str(stage), TMP=str(stage), TMPDIR=str(stage),
                           LANG='C.UTF-8', LC_ALL='C.UTF-8')
        held = nullcontext()
    with broker.reserve(request, operation_id='selected-fixture:' + stage.name, timeout=60) as lease:
        with held:
            try:
                return run_process([str(executable), *map(str, arguments)],
                    owned_tree=True, cwd=stage, watch=(stage,), env=environment,
                    cancelled=lease.cancelled, budget=AudioBudget(timeout=seconds,
                        max_log_bytes=512 * 1024, max_output_bytes=256 * 1024**2,
                        max_staging_files=10000, reserve_disk_bytes=32 * 1024**2))
            except AudioCleanupPending as error:
                wait_for_cleanup(error)
                raise


def prepare_fixtures(root, calibre, broker, selected, downloads, observer, report):
    inputs_root = root / 'inputs'
    inputs_root.mkdir()
    rows = {}
    source = inputs_root / 'synthetic.prc'
    write_new(source, palmdoc(TEXT))
    rows['.prc'] = (source, [TEXT], 'synthetic uncompressed PalmDoc records')
    report['checks'].append('fixture_prc')
    for kind in ('mobi', 'azw3', 'lit', 'tcr'):
        stage = inputs_root / kind
        stage.mkdir()
        original = stage / 'synthetic.html'
        write_new(original, ('<html><head><title>Synthetic reading document</title></head>'
            '<body><h1>Synthetic reading document</h1><p>' + TEXT +
            '</p></body></html>').encode('ascii'))
        original_before = read_file(original, MAX_SOURCE_BYTES)[1]
        output = stage / ('synthetic.' + kind)
        arguments = [original, output, '--input-encoding', 'utf-8']
        if kind == 'mobi':
            arguments += ['--mobi-file-type', 'old']
        observer.phase = 'fixture_' + kind
        native(calibre, arguments, stage, broker, selection=selected)
        observer.settle()
        raw, found = read_file(output, MAX_SOURCE_BYTES)
        require(0 < len(raw) <= MAX_SOURCE_BYTES, 'Actual native fixture is empty or oversized.')
        require(read_file(original, MAX_SOURCE_BYTES)[1] == original_before,
                'Native fixture generation changed its selected synthetic HTML.')
        from carr_library.conversion.calibre import _input_header
        _input_header(raw[:128], '.' + kind)
        rows['.' + kind] = (output, [TEXT], 'actual synthetic native Calibre export')
        report['checks'].append('fixture_' + kind)
        if kind == 'mobi':
            azw = stage / 'synthetic.azw'
            write_new(azw, raw)
            rows['.azw'] = (azw, [TEXT], 'same actual unprotected MOBI container under its AZW suffix')
            report['checks'].append('fixture_azw')
    for name, suffix, needles in (('putty.chm', '.chm', ['PuTTY', 'SSH']),
                                  ('djvulibre-book-en.djvu', '.djvu', ['DjVu'])):
        original, _ = read_file(downloads / name, MAX_SOURCE_BYTES)
        target = inputs_root / ('public' + suffix)
        write_new(target, original)
        rows[suffix] = (target, needles, 'exact pinned public document; not synthetic or OCR evidence')
        report['checks'].append('fixture_' + suffix[1:])
    require(set(rows) == set(FORMATS), 'Eight actual fixture formats are required.')
    manifest_rows, descriptions = [], []
    for suffix in FORMATS:
        path, needles, classification = rows[suffix]
        raw, found = read_file(path, MAX_SOURCE_BYTES)
        manifest_rows.append(dict(format=suffix, path=path.relative_to(inputs_root).as_posix(),
                                  sha256=found['sha256'], contains=needles))
        descriptions.append(dict(format=suffix, bytes=found['bytes'], sha256=found['sha256'],
                                 classification=classification))
    manifest = inputs_root / 'fixtures.json'
    raw = (json.dumps(dict(schema='carr-calibre-fixtures/1', files=manifest_rows),
                      ensure_ascii=True, sort_keys=True) + '\n').encode('ascii')
    require(len(raw) <= 64 * 1024, 'Fixture inventory exceeds the existing finite bound.')
    write_new(manifest, raw)
    report['fixtures'] = descriptions
    report['checks'].append('fixture_manifest')
    return manifest


def diagnose_chm_failure(error, root, calibre, selected, selected_before,
                         acceptance, manifest, broker, observer, report):
    """Capture a fresh fixed CHM command only after the observed failed family."""
    from carr_library.audio.capture_process import run_process, wait_for_cleanup
    from carr_library.audio.capture_types import AudioBudget, AudioCleanupPending
    from carr_library.audio.jobs import file_identity, regular_file
    from carr_library.conversion.calibre import MAX_LOG_BYTES, PRIVATE_BYTES, _environment, _stage_usage, private_input_lease
    from carr_library.conversion.office import _stage_file
    from carr_library.conversion.models import ConversionBudget, ConversionError
    from carr_library.operations.models import ResourceRequest
    expected = ('The existing document reader could not produce a complete derivative. '
                'ConversionUnavailable: Selected Calibre could not convert this '
                'unprotected document (exit 1).')
    failed = [row for row in observer.rows if row['phase'] == 'calibre_eight']
    if (type(error) is not ConversionError or str(error) != expected
            or report.get('stage') != 'calibre_eight' or len(failed) != 3
            or [row['process'].returncode for row in failed] != [0, 0, 2]):
        return
    diagnostic = dict(schema='carr-current-chm-failure-diagnostic/1', status='RUNNING',
        scope='CI_ONLY_FRESH_DIAGNOSTIC_ORIGINAL_FAILURE_RETAINED',
        original_owner_count=len(observer.rows), timeout_seconds=120,
        original_result_unchanged=True, qualification='NOT_QUALIFIED')
    report['chm_failure_diagnostic'] = diagnostic
    observer.settle()
    diagnostic['original_owners_settled_before_diagnostic'] = True
    deadline = time.monotonic() + 120
    def remaining():
        value = deadline - time.monotonic()
        if value <= .05:
            raise TimeoutError('The fixed CHM diagnostic exhausted its 120-second allowance.')
        return value
    def current():
        remaining()
        return False
    rows, manifest_hash = acceptance.fixtures(manifest)
    require(tuple(row['format'] for row, _ in rows) == FORMATS,
            'The original eight-format fixture inventory changed.')
    row, original = rows[2]
    raw, original_before = read_file(original, MAX_SOURCE_BYTES)
    require(row['format'] == '.chm' and original_before['sha256'] == row['sha256']
            == report['runtime_inputs_before']['inputs']['putty.chm']['sha256'],
            'The diagnostic must retain the exact selected public CHM.')
    require(selected.snapshot(cancelled=current) == selected_before,
            'Selected Calibre core changed before failure diagnostics.')
    stage = root / 'failed-chm-diagnostic'
    stage.mkdir(mode=0o700)
    directory(stage)
    source, output = stage / 'source.chm', stage / 'calibre-reading.txt'
    write_new(source, raw)
    source_before = read_file(source, MAX_SOURCE_BYTES)[1]
    private = stage / 'calibre-private'
    private.mkdir(mode=0o700)
    for name in ('home', 'config', 'cache', 'temporary'):
        (private / name).mkdir(mode=0o700)
    arguments = [str(calibre), str(source), str(output), '--txt-output-encoding=utf-8',
                 '--txt-output-formatting=plain', '--newline=unix', '--max-line-length=0']
    environment = _environment(private, calibre.parent)
    budget = ConversionBudget()
    stage_limit = budget.max_source_bytes + budget.max_text_bytes + PRIVATE_BYTES
    diagnostic.update(fixture_inventory_sha256=manifest_hash,
        source_bytes=len(raw), source_sha256=source_before['sha256'],
        arguments=['ebook-convert.exe', 'source.chm', 'calibre-reading.txt', *arguments[3:]],
        environment='CURRENT_CALIBRE_PRIVATE_ENVIRONMENT',
        stage_limit_bytes=stage_limit, text_limit_bytes=budget.max_text_bytes,
        stream_limit_bytes=MAX_LOG_BYTES, printed_prefix_bytes_per_stream=4096)
    request = ResourceRequest(cpu_slots=2, memory_bytes=3 * 1024**3,
                              disk_path=stage, disk_bytes=stage_limit)
    with broker.reserve(request, operation_id='selected-diagnostic:chm',
                        timeout=min(60, remaining())) as lease:
        def check():
            if lease.cancelled():
                return True
            remaining()
            live = any(row['phase'] == 'diagnostic_chm' and row['constructed']
                       and not observer.settled(row) for row in observer.rows)
            _stage_usage(stage, stage_limit, deadline, live=live)
            try:
                info = _stage_file(output, live=live)
            except FileNotFoundError:
                pass
            else:
                if info.st_size > budget.max_text_bytes:
                    raise ConversionError('Selected Calibre output exceeded its text budget.')
            return False
        with private_input_lease(source, expected_identity=file_identity(regular_file(source)),
                expected_sha256=source_before['sha256'], maximum_bytes=budget.max_source_bytes,
                cancelled=check):
            observer.phase = 'diagnostic_chm'
            try:
                try:
                    result = run_process(arguments, owned_tree=True, cwd=stage, watch=(stage,),
                        env=environment, cancelled=check, allow_failure=True,
                        budget=AudioBudget(timeout=remaining(), max_log_bytes=MAX_LOG_BYTES,
                            max_output_bytes=stage_limit, max_staging_files=10000,
                            reserve_disk_bytes=32 * 1024**2))
                except AudioCleanupPending as cleanup:
                    wait_for_cleanup(cleanup)
                    raise
            finally:
                observer.settle()
    diagnostic['returncode'] = result.returncode
    diagnostic['elapsed_seconds'] = result.elapsed
    for name in ('stdout', 'stderr'):
        data = getattr(result, name)
        prefix = data[:4096]
        diagnostic[name] = dict(bytes=len(data), sha256=sha256(data).hexdigest(),
            prefix_hex=prefix.hex(), prefix_utf8=prefix.decode('utf-8', 'replace'),
            prefix_complete=len(data) <= 4096)
    require(read_file(source, MAX_SOURCE_BYTES)[1] == source_before
            and read_file(original, MAX_SOURCE_BYTES)[1] == original_before,
            'The exact public CHM bytes changed during diagnostics.')
    require(acceptance.fixtures(manifest)[1] == manifest_hash
            and selected.snapshot(cancelled=current) == selected_before,
            'Fixture inventory or selected core changed during diagnostics.')
    if os.path.lexists(output):
        _, found = read_file(output, budget.max_text_bytes)
        diagnostic['output'] = dict(bytes=found['bytes'], sha256=found['sha256'])
    diagnostic['status'] = 'CAPTURED'
    diagnostic['all_diagnostic_owners_settled'] = all(observer.settled(row) for row in observer.rows)


def qualify(args, report):
    require(os.name == 'nt' and sys.flags.isolated == 1 and __debug__,
            'The actual installed owned-Job gate requires Windows, isolated Python and assertions.')
    source_root = directory(args.source_root)
    source_before = source_snapshot(source_root)
    report['source_modules_before'] = source_before
    report['checks'].append('source_modules_before')
    require(not any(name == 'carr_library' or name.startswith('carr_library.')
                    for name in sys.modules), 'Product code was loaded before installed origin selection.')
    loaded_before = loaded_snapshot(source_root, 'installed')
    report['loaded_modules_before'] = loaded_before
    report['checks'].append('loaded_modules_before')
    preparer, preparer_before = load_helper(source_root, '_current_calibre_acquisition',
        'prepare_current_selected_runtime.py', PREPARER_BLOB)
    acceptance, acceptance_before = load_helper(source_root, '_current_calibre_existing_acceptance',
        'calibre_conversion_acceptance.py', ACCEPTANCE_BLOB)
    runtime, inputs_before = inputs(preparer, args.runtime)
    report['runtime_inputs_before'] = inputs_before
    report['checks'].append('runtime_inputs_before')
    calibre, pandoc = (Path(runtime['selected'][name]) for name in ('calibre', 'pandoc'))
    from carr_library.conversion.calibre import CalibreSelection
    from carr_library.operations import ResourceBroker
    from carr_library.operations.models import ResourceLimits
    selected = CalibreSelection.capture(calibre)
    selected_before = selected.snapshot()
    pandoc_before = preparer.snapshot(pandoc, 256 * 1024**2)
    report['selected_core_before'] = selected_before
    report['pandoc_before'] = pandoc_before
    report['checks'].append('selected_core_before')
    root = Path(tempfile.mkdtemp(prefix='carr-current-calibre-',
                dir=directory(Path(os.environ['RUNNER_TEMP'])))).absolute()
    observer, pending, broker = ObservedJobs(), None, None
    try:
        directory(root)
        library = root / 'library'
        library.mkdir()
        broker = ResourceBroker.for_app(library, limits=ResourceLimits(cpu_slots=2,
            memory_bytes=3 * 1024**3, disk_bytes=512 * 1024**2,
            min_free_disk_bytes=32 * 1024**2))
        with selected.lease(selected_before), observer, observed_releases(observer, report['leases']):
            try:
                report['stage'] = 'actual_versions'
                report['versions'] = {}
                for name, executable, selection in (('calibre', calibre, selected), ('pandoc', pandoc, None)):
                    stage = root / ('version-' + name)
                    stage.mkdir()
                    observer.phase = 'version_' + name
                    result = native(executable, ['--version'], stage, broker,
                                    selection=selection, seconds=30)
                    observer.settle()
                    report.setdefault('version_observations', {})[name] = {
                        'stdout_bytes': len(result.stdout), 'stderr_bytes': len(result.stderr),
                        'stdout_sha256': sha256(result.stdout).hexdigest(),
                        'stderr_sha256': sha256(result.stderr).hexdigest(),
                        'stdout_prefix_hex': result.stdout[:1024].hex(),
                        'stderr_prefix_hex': result.stderr[:1024].hex(),
                    }
                    value = (result.stdout + result.stderr).decode('utf-8', 'strict').strip()
                    pattern = ((r'ebook-convert(?:\.exe)? \(calibre 9\.19(?:\.0)?\)'
                                r'(?:\r?\nCreated by: Kovid Goyal <kovid@kovidgoyal\.net>)?')
                               if name == 'calibre' else r'pandoc 3\.14(?:\r?\n[\s\S]*)?')
                    require(len(value) <= 16384 and re.fullmatch(pattern, value),
                            'Actual selected runtime version differs: ' + name)
                    report['versions'][name] = value
                    report['checks'].append('actual_' + name + '_version')
                report['stage'] = 'fixture_generation'
                manifest = prepare_fixtures(root, calibre, broker, selected,
                    Path(runtime['downloads']), observer, report)
                observer.phase = 'calibre_eight'
                report['stage'] = observer.phase
                previous = len(observer.rows)
                result = acceptance.qualify(calibre, manifest)
                observer.settle()
                require(result['status'] == 'PASS' and result['native_conversions'] == 8
                        and tuple(row['format'] for row in result['fixtures']) == FORMATS
                        and all(row['status'] == 'PASS' for row in result['fixtures']),
                        'The existing eight-format actual acceptance did not pass.')
                require(len(observer.rows) == previous + 8,
                        'The eight conversions did not use eight actual current ingest owners.')
                package_root = Path(importlib.import_module('carr_library.ingest.worker').__file__).resolve().parents[2]
                roots = [str(package_root)]
                if (package_root.parent / 'bootstrap/vendor/cairn_extractors/hasher.py').is_file():
                    roots.append(str(package_root.parent))
                for row in observer.rows[previous:]:
                    require(row['args'] == (sys.executable, '-I', '-B', '-X', 'utf8',
                            '-c', WORKER_BOOTSTRAP, *roots)
                            and row['request_parent'] is not None
                            and not os.path.lexists(row['request_parent']),
                            'An actual conversion owner or removed request directory differs.')
                result['installed_package'] = True
                report['acceptance'] = result
                report['checks'].append('actual_calibre_eight')
                require(len(observer.rows) == 14 and all(row['constructed']
                    and row['process'].returncode == 0 and observer.settled(row) for row in observer.rows),
                    'Six fixture/version plus eight conversion owners must be quiescent.')
                report['checks'].append('native_owner_settlement')
                require(len(report['leases']) == 14
                        and len({row['id'] for row in report['leases']}) == 14
                        and all(row['released'] and row['native_family_quiet_before_release']
                                and not row['lock_held'] and not row['cleanup_pending']
                                and not row['record_remaining'] for row in report['leases'])
                        and not broker.snapshot()['leases'],
                        'Actual native work returned before shared admission release.')
                report['checks'].append('resource_leases_released')
            except BaseException as error:
                pending = error
                try:
                    if report.get('stage') == 'calibre_eight':
                        diagnose_chm_failure(error, root, calibre, selected, selected_before,
                                             acceptance, manifest, broker, observer, report)
                except BaseException as diagnostic_error:
                    diagnostic = report.setdefault('chm_failure_diagnostic', {})
                    diagnostic.update(status='DIAGNOSTIC_FAILED_OR_NOT_STARTED',
                        error_type=type(diagnostic_error).__name__,
                        error_message=str(diagnostic_error)[:2000])
            finally:
                try:
                    observer.settle()
                    report['native_owners'] = observer.receipt()
                except BaseException as cleanup_error:
                    report.setdefault('cleanup_errors', []).append(dict(
                        type=type(cleanup_error).__name__, message=str(cleanup_error)[:2000]))
                    if pending is None:
                        pending = cleanup_error
    except BaseException as error:
        if pending is None:
            pending = error
        else:
            report.setdefault('cleanup_errors', []).append(
                dict(type=type(error).__name__, message=str(error)[:2000]))
    finally:
        try:
            observer.settle()
            report['native_owners'] = observer.receipt()
            shutil.rmtree(root)
            require(not os.path.lexists(root), 'Private generated fixture tree remains.')
            report['checks'].append('temporary_files_removed')
        except BaseException as cleanup_error:
            report.setdefault('cleanup_errors', []).append(
                dict(type=type(cleanup_error).__name__, message=str(cleanup_error)[:2000]))
            if pending is None:
                pending = cleanup_error
        operations = (
            ('selected_core_after', lambda: selected.snapshot(), selected_before),
            ('pandoc_after', lambda: preparer.snapshot(pandoc, 256 * 1024**2), pandoc_before),
            ('runtime_inputs_after', lambda: inputs(preparer, args.runtime)[1], inputs_before),
            ('source_modules_after', lambda: source_snapshot(source_root), source_before),
            ('loaded_modules_after', lambda: loaded_snapshot(source_root, 'installed'), loaded_before),
        )
        for key, operation, before in operations:
            try:
                report[key] = operation()
                require(report[key] == before, key + ' changed during actual execution.')
                report['checks'].append(key)
            except BaseException as final_error:
                report.setdefault('verification_errors', []).append(
                    dict(type=type(final_error).__name__, message=str(final_error)[:2000]))
                if pending is None:
                    pending = final_error
        for filename, before in (('prepare_current_selected_runtime.py', preparer_before),
                                 ('calibre_conversion_acceptance.py', acceptance_before)):
            try:
                require(read_file(source_root.parent / 'scripts' / filename, MAX_MODULE_BYTES)[1] == before,
                        'Source-bound acceptance helper changed: ' + filename)
            except BaseException as final_error:
                report.setdefault('verification_errors', []).append(
                    dict(type=type(final_error).__name__, message=str(final_error)[:2000]))
                if pending is None:
                    pending = final_error
    if pending is not None:
        raise pending
    require(len(report['checks']) == len(set(report['checks'])) == len(REQUIRED_CHECKS)
            and set(report['checks']) == set(REQUIRED_CHECKS),
            'The complete exact native check inventory did not finish.')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--runtime', type=Path, required=True)
    parser.add_argument('--source-root', type=Path, required=True)
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args(argv)
    directory(args.report.parent)
    require(not os.path.lexists(args.report), 'The report destination must be new.')
    started = time.monotonic()
    report = dict(schema='carr-current-calibre-acceptance/1', mode='installed',
        result='FAIL', stage='admission', checks=[], leases=[], native_owners=[],
        limits=dict(parent_seconds=1200, fixture_seconds=120, version_seconds=30,
                    conversion_seconds=120),
        qualification=dict(gui='NOT_RUN', nvda='NOT_RUN',
            arbitrary_document_fidelity='NOT_QUALIFIED', scanned_djvu_ocr='NOT_RUN',
            quotation='NOT_QUALIFIED', decryption_or_drm_removal='NOT_SUPPORTED',
            operating_system_sandbox='NOT_CLAIMED'))
    try:
        qualify(args, report)
        report['result'], report['stage'] = 'PASS', 'complete'
    except BaseException as error:
        report['error'] = dict(type=type(error).__name__, message=str(error)[:4000],
                              traceback=traceback.format_exc()[-8000:])
    report['elapsed_seconds'] = round(time.monotonic() - started, 3)
    raw = (json.dumps(report, ensure_ascii=False, sort_keys=True, allow_nan=False) + '\n').encode('utf-8')
    require(len(raw) <= MAX_REPORT_BYTES, 'Acceptance report exceeds its fixed byte allowance.')
    write_new(args.report, raw)
    print(json.dumps(dict(result=report['result'], mode='installed',
                         formats=report.get('acceptance', {}).get('native_conversions', 0),
                         checks=len(report['checks']), report_sha256=sha256(raw).hexdigest()),
                     sort_keys=True))
    return 0 if report['result'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
