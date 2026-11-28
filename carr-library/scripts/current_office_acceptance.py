"""Five real selected-LibreOffice conversions through the current owners.

Run with isolated Python, the explicitly prepared office runtime and the exact
checkout source root. Source and installed runs produce separate receipts.
Only synthetic fixtures are created. No GUI, acoustic, NVDA, arbitrary-document
fidelity or quotation qualification follows from this acceptance probe.
"""
from contextlib import contextmanager
from hashlib import sha1, sha256
import argparse
import importlib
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
from xml.sax.saxutils import escape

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
        "git_blob": "28ba40c330b49862a6f43bf93ef1ebb0c8d2dcbf"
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
        "git_blob": "e388e722c87a619fb8a04a9ac935a54e025f8ea8"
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
        "git_blob": "6064e04a74d5c960dc4df0654288dbdf4abcc4c8"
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
        "git_blob": "bb33e919c14fee2fd0fd9d9bd9a0fe0e5768042b"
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
    }
}
FORMATS = ('.doc', '.ppt', '.xls', '.wpd', '.pdb')
TEXT = 'Synthetic selected-format reading document. Exact source remains separate.'
VERSION = 'LibreOffice 26.8.3.1'
MAX_MODULE_BYTES = 2 * 1024**2
MAX_SOURCE_BYTES = 64 * 1024**2
MAX_REPORT_BYTES = 256 * 1024
REQUIRED_CHECKS = (
    'source_modules_before', 'loaded_modules_before', 'selected_runtime_before',
    'selected_runtime_version', 'actual_binary_fixture_doc',
    'actual_binary_fixture_ppt', 'actual_binary_fixture_xls',
    'synthetic_wpd_bytes', 'synthetic_pdb_bytes',
    'conversion_doc', 'conversion_ppt', 'conversion_xls',
    'conversion_wpd', 'conversion_pdb', 'native_owner_settlement',
    'resource_leases_released', 'selected_runtime_after',
    'source_modules_after', 'loaded_modules_after', 'temporary_files_removed',
)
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


def flat_document(kind, text):
    body = {
        'doc': '<office:text><text:p>' + escape(text) + '</text:p></office:text>',
        'ppt': '<office:presentation><draw:page draw:name="Slide1"><draw:frame>'
               '<draw:text-box><text:p>' + escape(text) + '</text:p></draw:text-box>'
               '</draw:frame></draw:page></office:presentation>',
        'xls': '<office:spreadsheet><table:table table:name="Sheet1" table:style-name="PlainSheet"><table:table-row>'
               '<table:table-cell office:value-type="string"><text:p>' + escape(text)
               + '</text:p></table:table-cell></table:table-row></table:table>'
               '</office:spreadsheet>',
    }[kind]
    mime = {'doc': 'text', 'ppt': 'presentation', 'xls': 'spreadsheet'}[kind]
    # An explicit empty sheet page style keeps this synthetic plain-table
    # fixture free of LibreOffice's default retained header/footer text. The
    # real converter and reader still reject populated hidden page variants.
    styles = ('''<office:automatic-styles>
<style:style style:name="PlainSheet" style:family="table" style:master-page-name="PlainPage"/>
<style:page-layout style:name="PlainLayout"/>
</office:automatic-styles><office:master-styles>
<style:master-page style:name="PlainPage" style:page-layout-name="PlainLayout">
<style:header/><style:header-left/><style:header-first/>
<style:footer/><style:footer-left/><style:footer-first/>
</style:master-page></office:master-styles>''' if kind == 'xls' else '')
    return ('''<?xml version="1.0" encoding="UTF-8"?>
<office:document xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0"
 xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0"
 xmlns:draw="urn:oasis:names:tc:opendocument:xmlns:drawing:1.0"
 xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0"
 xmlns:style="urn:oasis:names:tc:opendocument:xmlns:style:1.0"
 office:version="1.3" office:mimetype="application/vnd.oasis.opendocument.'''
            + mime + '">' + styles + '<office:body>' + body + '</office:body></office:document>').encode('utf-8')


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


def wordperfect(text):
    return b'\xffWPC' + struct.pack('<I', 32) + bytes((1, 10, 0, 0)) + b'\0' * 20 + text.encode('ascii')


def write_new(path, raw):
    with path.open('xb') as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())


def profile(stage, raw):
    selected = stage / 'profile'
    (selected / 'user').mkdir(parents=True)
    write_new(selected / 'user/registrymodifications.xcu', raw)
    return selected


def environment(office, stage):
    result = {key: os.environ[key] for key in ('SYSTEMROOT', 'WINDIR') if key in os.environ}
    system = Path(os.environ['SYSTEMROOT']) / 'System32'
    result.update(PATH=os.pathsep.join((str(office.parent), str(system))),
                  SAL_USE_VCLPLUGIN='svp', SAL_DISABLE_OPENCL='1', MAX_CONCURRENCY='1',
                  TMPDIR=str(stage), TEMP=str(stage), TMP=str(stage),
                  PYTHONUTF8='1', PYTHONIOENCODING='utf-8')
    return result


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
                # The enclosing CI process owns the unchanged 900-second cap.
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


def native(office, arguments, stage, broker, seconds):
    from carr_library.audio.capture_process import run_process, wait_for_cleanup
    from carr_library.audio.capture_types import AudioBudget, AudioCleanupPending
    from carr_library.operations.models import ResourceRequest
    request = ResourceRequest(cpu_slots=2, memory_bytes=3 * 1024**3,
                              disk_path=stage, disk_bytes=256 * 1024**2)
    with broker.reserve(request, operation_id='office-acceptance:' + stage.name,
                        timeout=60) as lease:
        try:
            return run_process([str(office), *arguments], owned_tree=True,
                budget=AudioBudget(timeout=seconds, max_output_bytes=256 * 1024**2,
                    max_log_bytes=1024**2, reserve_disk_bytes=32 * 1024**2),
                cancelled=lease.cancelled, watch=(stage,), cwd=stage,
                env=environment(office, stage))
        except AudioCleanupPending as error:
            wait_for_cleanup(error)
            raise


def fixture(root, suffix, office, broker, observer, checks, raw_profile):
    kind = suffix[1:]
    stage = root / ('fixture-' + kind)
    stage.mkdir()
    source = stage / ('original' + suffix)
    if suffix in ('.doc', '.ppt', '.xls'):
        selected = profile(stage, raw_profile)
        flat = stage / ('original.' + {'doc': 'fodt', 'ppt': 'fodp', 'xls': 'fods'}[kind])
        flat_bytes = flat_document(kind, TEXT)
        write_new(flat, flat_bytes)
        _, flat_before = read_file(flat, MAX_SOURCE_BYTES)
        filter_name = {'doc': 'MS Word 97', 'ppt': 'MS PowerPoint 97', 'xls': 'MS Excel 97'}[kind]
        observer.phase = 'fixture_' + kind
        native(office, ['-env:UserInstallation=' + selected.as_uri(), '--headless',
            '--nologo', '--nodefault', '--nofirststartwizard', '--norestore',
            '--convert-to', kind + ':' + filter_name, '--outdir', str(stage), str(flat)],
            stage, broker, 40)
        observer.settle()
        current, flat_after = read_file(flat, MAX_SOURCE_BYTES)
        require(current == flat_bytes and flat_before == flat_after,
                'Native fixture generation modified its flat original.')
        generated, _ = read_file(source, MAX_SOURCE_BYTES)
        require(generated.startswith(bytes.fromhex('d0cf11e0a1b11ae1')),
                'Actual native export did not produce its binary compound format.')
        checks.append('actual_binary_fixture_' + kind)
    else:
        expected = wordperfect(TEXT) if suffix == '.wpd' else palmdoc(TEXT)
        write_new(source, expected)
        actual, _ = read_file(source, MAX_SOURCE_BYTES)
        require(actual == expected, 'Synthetic legacy fixture bytes changed.')
        if suffix == '.pdb':
            require(actual[60:68] == b'TEXtREAd'
                    and struct.unpack('>H', actual[76:78])[0] == 2
                    and struct.unpack('>I', actual[78:82])[0] == 96
                    and struct.unpack('>I', actual[86:90])[0] == 112
                    and actual[112:] == TEXT.encode('ascii'),
                    'PalmDoc header, record offsets or payload differ.')
        else:
            require(actual[:4] == b'\xffWPC'
                    and struct.unpack('<I', actual[4:8])[0] == 32
                    and actual[32:] == TEXT.encode('ascii'), 'WordPerfect fixture header differs.')
        checks.append('synthetic_' + kind + '_bytes')
    return source


def _odf_visibility_rows(raw):
    """Bounded structural observations only; no extraction or guard override."""
    from defusedxml.ElementTree import DefusedXMLParser
    deadline = time.monotonic() + 5
    text_ns = '{urn:oasis:names:tc:opendocument:xmlns:text:1.0}'
    style_ns = '{urn:oasis:names:tc:opendocument:xmlns:style:1.0}'
    fo_ns = '{urn:oasis:names:tc:opendocument:xmlns:xsl-fo-compatible:1.0}'
    context_names = {'name', 'family', 'master-page-name', 'page-layout-name',
                     'display', 'visibility'}

    class Collector:
        def __init__(self):
            self.stack, self.rows = [], []
            self.nodes = self.attributes = self.hidden = self.omitted = 0

        def start(self, tag, attributes):
            require(time.monotonic() < deadline, 'XML diagnostic exceeded its finite observation time.')
            self.nodes += 1
            require(self.nodes <= 100000 and len(self.stack) < 96,
                    'XML diagnostic exceeded its node or depth bound.')
            require(type(tag) is str and len(tag) <= 512 and len(attributes) <= 256,
                    'XML diagnostic element metadata exceeds its bound.')
            interesting = {key: value for key, value in attributes.items()
                           if key.rsplit('}', 1)[-1] in context_names}
            require(len(interesting) <= 16 and all(len(key) <= 512 and len(value) <= 512
                    for key, value in interesting.items()),
                    'XML diagnostic attributes exceed their exact-value bound.')
            current = dict(tag=tag, attributes=interesting)
            visible = {key: value for key, value in attributes.items()
                       if key.rsplit('}', 1)[-1] in {'display', 'visibility'}}
            if visible:
                self.attributes += len(visible)
                matches = (attributes.get(text_ns + 'display') in ('none', 'false')
                    or attributes.get(fo_ns + 'visibility') in ('hidden', 'collapse')
                    or attributes.get(style_ns + 'display') == 'false')
                self.hidden += int(matches)
                row = dict(node=self.nodes, tag=tag, attributes=visible,
                    hidden_attribute_matches=matches,
                    ancestors=self.stack[-8:], ancestor_depth=len(self.stack),
                    ancestor_context_truncated=len(self.stack) > 8,
                    identity_attributes=interesting)
                proposed = self.rows + [row]
                if (len(proposed) <= 32 and len(json.dumps(proposed,
                        ensure_ascii=True, sort_keys=True).encode('ascii')) <= 8192):
                    self.rows.append(row)
                else:
                    self.omitted += 1
            self.stack.append(current)

        def end(self, tag):
            require(self.stack and self.stack[-1]['tag'] == tag,
                    'XML diagnostic ancestry did not settle.')
            self.stack.pop()

        def data(self, text):
            pass

        def close(self):
            require(not self.stack, 'XML diagnostic ended with incomplete ancestry.')
            return dict(nodes=self.nodes, visibility_attribute_count=self.attributes,
                matching_hidden_attribute_element_count=self.hidden,
                retained_rows=len(self.rows), omitted_rows=self.omitted, rows=self.rows)

    parser = DefusedXMLParser(target=Collector(), forbid_dtd=True,
                             forbid_entities=True, forbid_external=True)
    for start in range(0, len(raw), 64 * 1024):
        require(time.monotonic() < deadline, 'XML diagnostic exceeded its finite observation time.')
        parser.feed(raw[start:start + 64 * 1024])
    return parser.close()


def diagnose_xls_intermediate(root, source, original, before, office, broker, observer, raw_profile):
    """Re-export only this failed synthetic XLS, retaining the original failure."""
    from io import BytesIO
    from zipfile import ZipFile, ZIP_STORED, ZIP_DEFLATED
    from carr_library.conversion.office import FILTERS
    require(FILTERS['.xls'] == ('MS Excel 97', 'calc.xcd', 'ods', 'calc8'),
            'The selected XLS filter contract changed.')
    observer.settle()
    current, snapshot = read_file(source, MAX_SOURCE_BYTES)
    require(source.suffix == '.xls' and current == original and snapshot == before,
            'The original failed synthetic XLS changed before diagnostic export.')
    stage = root / 'xls-intermediate-diagnostic'
    stage.mkdir()
    directory(stage)
    selected = profile(stage, raw_profile)
    initial_profile, _ = read_file(selected / 'user/registrymodifications.xcu', 65536)
    require(initial_profile == raw_profile, 'The diagnostic profile differs from the selected policy.')
    output = stage / 'office-output'
    output.mkdir()
    observer.phase = 'diagnostic_xls_intermediate'
    result = native(office, ['-env:UserInstallation=' + selected.as_uri(), '--headless',
        '--nologo', '--nodefault', '--nofirststartwizard', '--norestore',
        '--infilter=MS Excel 97', '--convert-to', 'ods:calc8',
        '--outdir', str(output), str(source)], stage, broker, 40)
    observer.settle()
    require(result.returncode == 0, 'The actual diagnostic XLS export failed.')
    converted = output / (source.stem + '.ods')
    require({path.name for path in output.iterdir()} == {converted.name},
            'Diagnostic export did not produce its one declared intermediate.')
    raw, archive = read_file(converted, MAX_SOURCE_BYTES)
    final, after = read_file(source, MAX_SOURCE_BYTES)
    require(final == original and after == before,
            'The diagnostic export changed the original failed XLS.')
    members = {}
    with ZipFile(BytesIO(raw)) as zipped:
        entries = zipped.infolist()
        names = [entry.filename for entry in entries]
        require(0 < len(entries) <= 256 and len(names) == len(set(names))
                and len({name.casefold() for name in names}) == len(names),
                'Diagnostic ODS has an excessive or duplicate ZIP inventory.')
        require(sum(entry.file_size for entry in entries) <= 32 * 1024**2
                and all(not entry.flag_bits & 1
                    and entry.compress_type in (ZIP_STORED, ZIP_DEFLATED) for entry in entries),
                'Diagnostic ODS exceeds its expanded-byte or compression policy.')
        for name in ('content.xml', 'styles.xml'):
            entry = zipped.getinfo(name)
            require(0 < entry.file_size <= 4 * 1024**2 and entry.compress_size > 0,
                    'Diagnostic XML exceeds its fixed member bound.')
            xml = zipped.read(entry)
            require(len(xml) == entry.file_size, 'Diagnostic XML member size differs.')
            members[name] = dict(bytes=len(xml), sha256=sha256(xml).hexdigest(),
                                 observations=_odf_visibility_rows(xml))
            # This input is the failed synthetic fixture, never a user document.
            # Retain complete XML only when its escaped report representation fits
            # the fixed 32 KiB/member cap; no truncation implies absent text.
            if len(xml) <= 32 * 1024:
                text = xml.decode('utf-8', 'strict')
                if len(json.dumps(text, ensure_ascii=True).encode('ascii')) <= 32 * 1024:
                    members[name]['complete_utf8_xml'] = text
                else:
                    members[name]['complete_xml_omitted'] = 'escaped-report-byte-cap'
            else:
                members[name]['complete_xml_omitted'] = 'raw-member-byte-cap'
    return dict(status='OBSERVED_ONLY', source_before=before, source_after=after,
        native_export_seconds=40, fixed_input_filter='MS Excel 97', fixed_output_filter='calc8',
        private_profile_sha256=sha256(raw_profile).hexdigest(), archive=archive,
        zip_members=len(entries), xml=members,
        visibility_attribute_reference_git_blob='c7325055e72a2eee4961fb4644eb9d0ec1ed77ab',
        qualification='No conversion success or document-visibility approval is inferred.')


def verify_conversion(result, suffix, source, original, before, selected_hash, version, raw_profile):
    actual, after = read_file(source, MAX_SOURCE_BYTES)
    raw_text, text_snapshot = read_file(result.path, 32 * 1024**2)
    raw_report, report_snapshot = read_file(result.report_path, 16 * 1024**2)
    report = json.loads(raw_report.decode('utf-8', 'strict'))
    require(actual == original and before == after, 'Original identity or bytes changed.')
    require(report == result.report and report['schema'] == 'carr-reading-derivative/1',
            'Published provenance is not the actual returned report.')
    require(report['source_name'] == source.name and report['source_format'] == suffix
            and report['source_sha256'] == before['sha256']
            and report['source_size'] == len(original)
            and report['text_sha256'] == text_snapshot['sha256']
            and report['text_size'] == len(raw_text)
            and report['engine'] == 'selected-libreoffice-' + suffix[1:]
            and report['verified_for_quotation'] is False
            and report['original_modified'] is False
            and report['printed_pages_reconstructed'] is False,
            'Native result lost its exact source, output or qualification binding.')
    text = raw_text.decode('utf-8', 'strict')
    require(TEXT in text and '\0' not in text, 'Actual conversion did not retain the synthetic text.')
    require({'macros_active_content_and_untrusted_links_disabled',
             'selected_native_tool_is_not_an_os_sandbox',
             'converted_layout_and_printed_pages_not_retained'} <= set(report['warnings']),
            'Native conversion omitted its required limitations.')
    filters = {'.doc': ('MS Word 97', 'writer8'), '.ppt': ('MS PowerPoint 97', 'impress8'),
               '.xls': ('MS Excel 97', 'calc8'), '.wpd': ('WordPerfect', 'writer8'),
               '.pdb': ('PalmDoc', 'writer8')}
    require(0 < len(report['segments']) <= 10000, 'Native provenance has no bounded segments.')
    intermediates = set()
    for index, segment in enumerate(report['segments'], 1):
        locator = segment['logical_locator']
        start, end = segment['output_characters']
        require(segment['ordinal'] == index and segment['physical_index'] is None
                and segment['printed_label'] is None
                and segment['printed_label_verified'] is False
                and segment['status'] == 'review_required'
                and type(start) is int and type(end) is int and 0 <= start <= end <= len(text)
                and sha256(text[start:end].encode('utf-8')).hexdigest() == segment['text_sha256'],
                'Native segment provenance does not describe the exact output range.')
        require(locator['converter'] == version
                and locator['selected_components_sha256'] == selected_hash
                and locator['private_profile_sha256'] == sha256(raw_profile).hexdigest()
                and (locator['fixed_input_filter'], locator['fixed_output_filter']) == filters[suffix]
                and re.fullmatch('[0-9a-f]{64}', locator['intermediate_sha256']),
                'Native segment lost its selected runtime, profile, filter or intermediate binding.')
        intermediates.add(locator['intermediate_sha256'])
    require(len(intermediates) == 1, 'One input unexpectedly used multiple intermediates.')
    require({item.name for item in result.path.parent.iterdir()} ==
            {result.path.name, result.report_path.name}, 'Private conversion staging was not removed.')
    return dict(format=suffix, result='PASS', original_before=before, original_after=after,
                text=text_snapshot, provenance=report_snapshot, segments=len(report['segments']),
                intermediate_sha256=next(iter(intermediates)), converter=version,
                source_sha256=before['sha256'], text_sha256=text_snapshot['sha256'])


def qualify(args, report):
    require(os.name == 'nt', 'This actual owned-Job acceptance requires Windows.')
    require(sys.flags.isolated == 1, 'Both modes require isolated Python.')
    source_root = directory(args.source_root)
    source_before = source_snapshot(source_root)
    report['source_modules_before'] = source_before
    report['checks'].append('source_modules_before')
    require(not any(name == 'carr_library' or name.startswith('carr_library.')
                    for name in sys.modules), 'Product modules were loaded before origin selection.')
    if args.mode == 'source':
        sys.path.insert(0, str(source_root))
        if (source_root.parent / 'bootstrap/vendor/cairn_extractors/hasher.py').is_file():
            sys.path.insert(1, str(source_root.parent))
    loaded_before = loaded_snapshot(source_root, args.mode)
    report['loaded_modules_before'] = loaded_before
    report['checks'].append('loaded_modules_before')
    from carr_library.conversion import ConversionService
    from carr_library.conversion.office import OfficeSelection, PROFILE, _runtime_lease
    from carr_library.operations import ResourceBroker
    from carr_library.operations.models import ResourceLimits
    office = Path(args.office)
    require(office.is_absolute(), 'Select the prepared office executable explicitly.')
    selected = OfficeSelection.capture(office)
    selected_before = selected.snapshot()
    selected_hash = sha256(json.dumps(selected_before, sort_keys=True,
        separators=(',', ':')).encode('utf-8')).hexdigest()
    report['selected_runtime'] = dict(version=VERSION, selected=str(office),
        components_sha256=selected_hash, inventory=selected_before)
    report['checks'].append('selected_runtime_before')
    temporary_parent = directory(Path(os.environ['RUNNER_TEMP']))
    root = Path(tempfile.mkdtemp(prefix='carr-current-office-', dir=temporary_parent)).absolute()
    broker = None
    observer = ObservedJobs()
    pending = None
    try:
        directory(root)
        library = root / 'library'
        library.mkdir()
        broker = ResourceBroker.for_app(library, limits=ResourceLimits(cpu_slots=2,
            memory_bytes=3 * 1024**3, disk_bytes=512 * 1024**2,
            min_free_disk_bytes=32 * 1024**2))
        with _runtime_lease(selected_before), observer:
            try:
                version_stage = root / 'version'
                version_stage.mkdir()
                version_profile = profile(version_stage, PROFILE)
                observer.phase = 'version'
                result = native(office, ['-env:UserInstallation=' + version_profile.as_uri(),
                    '--headless', '--nologo', '--norestore', '--version'],
                    version_stage, broker, 30)
                observer.settle()
                version = result.stdout.decode('utf-8', 'strict').strip()
                require(version == VERSION or re.fullmatch(re.escape(VERSION) +
                    r' [^\r\n\x00]{1,160}', version), 'Actual runtime is not the exact selected release.')
                report['selected_runtime']['actual_version'] = version
                report['checks'].append('selected_runtime_version')
                for suffix in FORMATS:
                    report['stage'] = 'fixture_' + suffix[1:]
                    source = fixture(root, suffix, office, broker, observer, report['checks'], PROFILE)
                    original, before = read_file(source, MAX_SOURCE_BYTES)
                    output = root / ('reading-' + suffix[1:])
                    output.mkdir()
                    converter = ConversionService(output, input_roots=(source,), office=office)
                    require(converter.budget.timeout == 120, 'The current conversion timeout changed.')
                    observer.phase = 'conversion_' + suffix[1:]
                    report['stage'] = observer.phase
                    previous = len(observer.rows)
                    try:
                        result = converter.extract(source, 'reading.txt', broker=broker)
                    except BaseException as error:
                        if (suffix == '.xls' and isinstance(error, Exception)
                                and 'Hidden document text requires review.' in str(error)):
                            try:
                                report['xls_intermediate_diagnostic'] = diagnose_xls_intermediate(
                                    root, source, original, before, office, broker, observer, PROFILE)
                            except BaseException as diagnostic_error:
                                report['xls_intermediate_diagnostic'] = dict(
                                    status='OBSERVATION_FAILED', error_type=type(diagnostic_error).__name__,
                                    message=str(diagnostic_error)[:2000])
                        raise
                    observer.settle()
                    require(len(observer.rows) == previous + 1,
                            'Conversion did not use exactly one actual current ingest owner.')
                    row = observer.rows[-1]
                    require(row['request_parent'] is not None
                            and not os.path.lexists(row['request_parent']),
                            'The actual ingest request directory remains after conversion.')
                    package_root = Path(importlib.import_module('carr_library.ingest.worker').__file__).resolve().parents[2]
                    roots = [str(package_root)]
                    if (package_root.parent / 'bootstrap/vendor/cairn_extractors/hasher.py').is_file():
                        roots.append(str(package_root.parent))
                    require(row['args'] == (sys.executable, '-I', '-B', '-X', 'utf8',
                            '-c', WORKER_BOOTSTRAP, *roots),
                            'Actual conversion child is not bound to the current package entry.')
                    report['formats'].append(verify_conversion(result, suffix, source, original,
                        before, selected_hash, version, PROFILE))
                    require(not broker.snapshot()['leases'], 'Conversion returned with a retained reservation.')
                    report['checks'].append('conversion_' + suffix[1:])
            except BaseException as error:
                pending = error
            finally:
                try:
                    observer.settle()
                    report['native_owners'] = observer.receipt()
                    if pending is None:
                        require(len(observer.rows) == 9 and all(row['constructed']
                            and row['process'].returncode == 0 for row in observer.rows),
                            'Not all four native fixture/version and five ingest owners completed.')
                        report['checks'].append('native_owner_settlement')
                except BaseException as cleanup_error:
                    report.setdefault('cleanup_errors', []).append(
                        dict(type=type(cleanup_error).__name__, message=str(cleanup_error)[:2000]))
                    if pending is None:
                        pending = cleanup_error
                try:
                    report['broker_after'] = broker.snapshot()
                    require(not report['broker_after']['leases'], 'Resource reservations remain active.')
                    report['checks'].append('resource_leases_released')
                except BaseException as lease_error:
                    report.setdefault('cleanup_errors', []).append(
                        dict(type=type(lease_error).__name__, message=str(lease_error)[:2000]))
                    if pending is None:
                        pending = lease_error
                try:
                    require(selected.snapshot() == selected_before, 'Selected runtime changed during execution.')
                    report['checks'].append('selected_runtime_after')
                except BaseException as selection_error:
                    report.setdefault('verification_errors', []).append(
                        dict(type=type(selection_error).__name__, message=str(selection_error)[:2000]))
                    if pending is None:
                        pending = selection_error
    except BaseException as error:
        if pending is None:
            pending = error
        else:
            report.setdefault('cleanup_errors', []).append(
                dict(type=type(error).__name__, message=str(error)[:2000]))
    finally:
        # Every completed owner is checked before deleting its actual private tree.
        # An uncertain owner retains the tree for the enclosing process owner's cleanup.
        try:
            observer.settle()
            report['native_owners'] = observer.receipt()
            shutil.rmtree(root)
            require(not os.path.lexists(root), 'Private fixture tree still exists.')
            report['checks'].append('temporary_files_removed')
        except BaseException as cleanup_error:
            report.setdefault('cleanup_errors', []).append(
                dict(type=type(cleanup_error).__name__, message=str(cleanup_error)[:2000]))
            if pending is None:
                pending = cleanup_error
        for key, operation, before in (
                ('source_modules_after', lambda: source_snapshot(source_root), source_before),
                ('loaded_modules_after', lambda: loaded_snapshot(source_root, args.mode), loaded_before)):
            try:
                report[key] = operation()
                require(report[key] == before, key + ' changed during actual execution.')
                report['checks'].append(key)
            except BaseException as final_error:
                report.setdefault('verification_errors', []).append(
                    dict(type=type(final_error).__name__, message=str(final_error)[:2000]))
                if pending is None:
                    pending = final_error
    if pending is not None:
        raise pending
    require(tuple(row['format'] for row in report['formats']) == FORMATS,
            'Actual format inventory is incomplete or reordered.')
    require(len(report['checks']) == len(set(report['checks']))
            and set(report['checks']) == set(REQUIRED_CHECKS),
            'The full actual acceptance check set did not complete.')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--office', type=Path, required=True)
    parser.add_argument('--source-root', type=Path, required=True)
    parser.add_argument('--mode', choices=('source', 'installed'), required=True)
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args(argv)
    directory(args.report.parent)
    require(not os.path.lexists(args.report), 'The report destination must be new.')
    started = time.monotonic()
    report = dict(schema='carr-current-office-acceptance/1', mode=args.mode,
        result='FAIL', stage='admission', checks=[], formats=[], native_owners=[],
        limits=dict(parent_seconds=900, native_export_seconds=40,
                    version_seconds=30, conversion_seconds=120),
        qualification=dict(gui='NOT_RUN', nvda='NOT_RUN',
            arbitrary_document_fidelity='NOT_QUALIFIED', quotation='NOT_QUALIFIED',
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
    print(json.dumps(dict(result=report['result'], mode=args.mode, formats=len(report['formats']),
                          checks=len(report['checks']), report_sha256=sha256(raw).hexdigest()),
                     sort_keys=True))
    return 0 if report['result'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
