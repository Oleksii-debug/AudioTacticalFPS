"""Selected local documents to new reading text, using the current worker."""
from contextlib import ExitStack
from dataclasses import asdict
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
from tempfile import TemporaryDirectory
from time import monotonic
from uuid import uuid4

from ..audio.jobs import (
    checked_directory, regular_file, file_identity, verified_reader, publish_noreplace, read_json,
)
from ..audio.paths import filename_component
from ..data_paths import guard_data_directory
from ..extract.page_ocr import Config, config_dict
from ..ingest.worker import _invoke
from .capabilities import CALIBRE_SUFFIXES, CONVERSION_SUFFIXES, IMAGES, capabilities
from .models import (ConversionBudget, ConversionError, ConversionResult, ConversionUnavailable,
                     MAX_REPORT_BYTES, MAX_TEXT_BYTES)


def _check(cancelled):
    if cancelled():
        raise InterruptedError('Document conversion cancelled; no new completed derivative was published.')


def _hash(path, cancelled, expected=None):
    _check(cancelled)
    digest = sha256()
    with verified_reader(path, expected_identity=expected) as stream:
        while True:
            _check(cancelled)
            block = stream.read(1024 * 1024)
            _check(cancelled)
            if not block:
                break
            digest.update(block)
    _check(cancelled)
    return digest.hexdigest()


def _read_completed_bytes(stream, size, cancelled):
    # Keep the existing size + one sentinel while polling Stop between
    # bounded reads, including EOF and before classifying a changed result.
    raw = bytearray()
    while len(raw) <= size:
        _check(cancelled)
        block = stream.read(min(65536, size + 1 - len(raw)))
        _check(cancelled)
        if not block:
            break
        raw.extend(block)
    return raw


def read_completed_text(result, *, max_bytes=MAX_TEXT_BYTES, cancelled=lambda: False):
    """Open a completed derivative only while its report and text still agree.

    The caller retains the actual ConversionResult returned by this operation.
    A file picker or a report found beside arbitrary text grants no authority.
    Reading the verified bytes does not approve their source fidelity.
    """
    _check(cancelled)
    if (type(result) is not ConversionResult or type(result.report) is not dict
            or type(max_bytes) is not int or not 1 <= max_bytes <= MAX_TEXT_BYTES):
        raise ConversionError('Choose a completed reading document from this conversion.')
    report = result.report
    size = report.get('text_size')
    if (report.get('schema') != 'carr-reading-derivative/1'
            or report.get('verified_for_quotation') is not False
            or type(size) is not int or not 0 < size <= max_bytes
            or not isinstance(report.get('text_sha256'), str)
            or not re.fullmatch('[0-9a-f]{64}', report['text_sha256'])):
        raise ConversionError('This completed document exceeds the reading-copy budget or has invalid provenance.')
    path, receipt = Path(result.path), Path(result.report_path)
    if (not path.is_absolute() or path.suffix.casefold() != '.txt'
            or receipt != path.with_name(path.name + '.provenance.json')):
        raise ConversionError('The completed reading document and its report must remain together.')
    checked_directory(path.parent)
    expected = (json.dumps(report, ensure_ascii=False, sort_keys=True, allow_nan=False) + '\n').encode('utf-8')
    text_info, receipt_info = regular_file(path), regular_file(receipt)
    if (text_info.st_nlink != 1 or receipt_info.st_nlink != 1
            or text_info.st_size != size or not 0 < len(expected) <= MAX_REPORT_BYTES
            or receipt_info.st_size != len(expected)):
        raise ConversionError('The completed reading document or its provenance report changed.')
    # Keep both existing immutable-reader leases until their bytes are checked.
    with verified_reader(receipt, expected_identity=file_identity(receipt_info)) as proof, \
            verified_reader(path, expected_identity=file_identity(text_info)) as source:
        if _read_completed_bytes(proof, len(expected), cancelled) != expected:
            raise ConversionError('The completed reading document or its provenance report changed.')
        _check(cancelled)
        raw = _read_completed_bytes(source, size, cancelled)
        actual_digest = sha256(raw).hexdigest()
        _check(cancelled)
        if len(raw) != size or actual_digest != report['text_sha256']:
            raise ConversionError('The completed reading document or its provenance report changed.')
    _check(cancelled)
    text = raw.decode('utf-8', errors='strict')
    _check(cancelled)
    return text


class ConversionService:
    def __init__(self, root, *, input_roots=(), budget=None, ocr_config=None,
                 pandoc=None, image_ocr=False, office=None, calibre=None):
        self.root = checked_directory(guard_data_directory(root, purpose='reading derivative output'))
        info = self.root.stat()
        self._root_identity = (info.st_dev, info.st_ino)
        self.budget = ConversionBudget() if budget is None else budget
        if not isinstance(self.budget, ConversionBudget):
            raise TypeError('A typed conversion budget is required.')
        self.ocr_config = Config() if ocr_config is None else ocr_config
        if not isinstance(self.ocr_config, Config):
            raise TypeError('A typed existing OCR configuration is required.')
        if type(image_ocr) is not bool or image_ocr and ocr_config is None:
            raise ValueError('Raster OCR requires an explicit OCR configuration and selection.')
        self.image_ocr = image_ocr
        from .office import OfficeSelection
        self.office = None if office is None else OfficeSelection.capture(office)
        from .calibre import CalibreSelection
        self.calibre = None if calibre is None else CalibreSelection.capture(calibre)
        self.pandoc = None
        self._pandoc_identity = None
        self._pandoc_parent_identity = None
        if pandoc is not None:
            path = Path(pandoc)
            if not path.is_absolute():
                raise ValueError('Choose an absolute local Pandoc executable path.')
            checked_directory(path.parent)
            info = regular_file(path)
            if info.st_nlink != 1 or not 0 < info.st_size <= 256 * 1024 * 1024:
                raise ValueError('Choose a regular, unlinked, bounded Pandoc executable.')
            self.pandoc = path.resolve(strict=True)
            self._pandoc_identity = file_identity(info)
            parent_info = checked_directory(self.pandoc.parent).stat()
            self._pandoc_parent_identity = (parent_info.st_dev, parent_info.st_ino)
        if not isinstance(input_roots, (tuple, list)) or len(input_roots) > self.budget.max_files:
            raise ValueError('Choose a bounded set of local input files or directories.')
        selected = []
        for value in input_roots:
            path = Path(value).absolute()
            checked_directory(path.parent)
            directory = path.is_dir()
            if directory:
                path = checked_directory(path)
                info = path.stat()
            else:
                info = regular_file(path)
                if info.st_nlink != 1:
                    raise ValueError('Selected source files cannot have external hard-link aliases.')
                path = path.resolve(strict=True)
            selected.append((path, directory, (info.st_dev, info.st_ino)))
        self._input_authorities = tuple(selected)
        self.input_roots = tuple(path for path, _, _ in selected)

    def capabilities(self):
        return capabilities(pandoc_selected=self.pandoc is not None, image_ocr_selected=self.image_ocr,
                            office_selected=self.office is not None, calibre_selected=self.calibre is not None)

    def _input(self, value):
        path = Path(value).absolute()
        checked_directory(path.parent)
        info = regular_file(path)
        path = path.resolve(strict=True)
        for root, directory, identity in self._input_authorities:
            if directory and path != root and path.is_relative_to(root):
                try:
                    current = checked_directory(root).stat()
                except (OSError, ValueError):
                    continue
                if (current.st_dev, current.st_ino) == identity:
                    break
            elif not directory and path == root and (info.st_dev, info.st_ino) == identity:
                break
        else:
            raise PermissionError('The document is outside the explicitly selected conversion inputs or the selected source was replaced.')
        if info.st_nlink != 1 or not 0 < info.st_size <= self.budget.max_source_bytes:
            raise ConversionError('The selected document is linked, empty or exceeds its source-byte budget.')
        return path, info

    def _output(self, value):
        root = checked_directory(self.root)
        root_info = root.stat()
        if (root_info.st_dev, root_info.st_ino) != self._root_identity:
            raise ConversionError('The selected output directory was replaced.')
        path = Path(value)
        if not path.is_absolute():
            path = root / path
        filename_component(path.name)
        parent = checked_directory(path.parent)
        path = parent / path.name
        if not path.is_relative_to(root) or path.suffix.casefold() != '.txt':
            raise PermissionError('Choose a new .txt reading file inside the selected output directory.')
        receipt = path.with_name(path.name + '.provenance.json')
        filename_component(receipt.name)
        if os.path.lexists(path) or os.path.lexists(receipt):
            raise FileExistsError('The reading text or its provenance report already exists. Choose another name.')
        return path, receipt

    def extract(self, source, output, *, cancelled=lambda: False, broker=None):
        """Use the caller's current application broker when supplied.

        The desktop passes its one ResourceBroker; standalone callers keep the
        existing explicit output-root API. A lease outlives native cleanup and
        both publications, including failure paths.
        """
        from .office import OFFICE_SUFFIXES, PROFILE_BYTES
        from .office_profile import short_profile_root
        profile_root = (short_profile_root() if self.office is not None
                        and Path(source).suffix.casefold() in OFFICE_SUFFIXES else None)
        profile_options = {'profile_root': profile_root} if profile_root is not None else {}
        if broker is None:
            return self._extract(source, output, cancelled=cancelled, **profile_options)
        from ..operations import ResourceBroker, ResourceRequest, ResourceCancelled
        if not isinstance(broker, ResourceBroker):
            raise TypeError('Use the shared typed local resource coordinator.')
        request = ResourceRequest(cpu_slots=broker.limits.cpu_slots,
            memory_bytes=3 * 1024**3, disk_path=self.root,
            disk_bytes=2 * self.budget.max_source_bytes + self.budget.max_text_bytes
                       + MAX_REPORT_BYTES + 64 * 1024**2,
            additional_disks=((profile_root, PROFILE_BYTES),) if profile_root is not None else ())
        try:
            with broker.reserve(request, operation_id='conversion:' + uuid4().hex,
                                cancelled=cancelled, timeout=60) as lease:
                return self._extract(source, output, cancelled=lease.cancelled, **profile_options)
        except ResourceCancelled as error:
            raise InterruptedError('Document conversion cancelled before resource admission.') from error

    def _extract(self, source, output, *, cancelled, profile_root=None):
        if not callable(cancelled):
            raise ValueError('A conversion cancellation callback is required.')
        _check(cancelled)
        source, before = self._input(source)
        target, report_path = self._output(output)
        suffix = source.suffix.casefold()
        if suffix not in CONVERSION_SUFFIXES:
            raise ConversionUnavailable('This format is not enabled by the current document reader registry.')
        if suffix == '.rtf' and self.pandoc is None:
            raise ConversionUnavailable('Select an installed compatible Pandoc executable for RTF explicitly.')
        from .office import OFFICE_SUFFIXES
        if suffix in OFFICE_SUFFIXES and self.office is None:
            raise ConversionUnavailable('Select the installed LibreOffice program executable for this format explicitly.')
        if suffix in CALIBRE_SUFFIXES and self.calibre is None:
            raise ConversionUnavailable('Select a complete installed Calibre ebook-convert executable explicitly.')
        if suffix in IMAGES and not self.image_ocr:
            raise ConversionUnavailable('Select OCR and its language/model configuration for raster images explicitly.')
        if source == target or source == report_path:
            raise ValueError('The original document must remain unchanged.')
        capability = next(row for row in self.capabilities() if row['extension'] == suffix)
        if not capability['available']:
            raise ConversionUnavailable('The existing reader dependencies are unavailable: ' +
                                        ', '.join(capability['missing']))
        native_bytes = (self.budget.max_source_bytes + 64 * 1024**2
                        if suffix in OFFICE_SUFFIXES or suffix in CALIBRE_SUFFIXES else 16 * 1024**2)
        if shutil.disk_usage(target.parent).free < (
                before.st_size + self.budget.max_text_bytes + MAX_REPORT_BYTES + native_bytes):
            raise ConversionError('Not enough free disk for the bounded source, reading text and provenance.')
        source_identity = file_identity(before)
        started = monotonic()
        with TemporaryDirectory(prefix='.carr-conversion-', dir=target.parent) as directory:
            stage = Path(directory)
            snapshot = stage / ('source' + suffix)
            converted, details_path = stage / 'reading.txt', stage / 'details.json'
            digest, count = sha256(), 0
            with verified_reader(source, expected_identity=source_identity) as read, snapshot.open('xb') as write:
                while block := read.read(1024 * 1024):
                    _check(cancelled)
                    count += len(block)
                    if count > before.st_size:
                        raise ConversionError('The selected source grew during its private snapshot.')
                    digest.update(block)
                    write.write(block)
                write.flush()
                os.fsync(write.fileno())
            if count != before.st_size:
                raise ConversionError('The selected source was truncated.')
            source_hash = digest.hexdigest()
            message = dict(action='convert', source=str(snapshot), output=str(converted),
                report=str(details_path), sha256=source_hash, source_size=count,
                budget=asdict(self.budget), ocr_config=config_dict(self.ocr_config), timeout=self.budget.timeout)
            if suffix == '.rtf':
                executable_info = regular_file(self.pandoc)
                parent_info = checked_directory(self.pandoc.parent).stat()
                if (executable_info.st_nlink != 1
                        or file_identity(executable_info) != self._pandoc_identity
                        or (parent_info.st_dev, parent_info.st_ino) != self._pandoc_parent_identity
                        or not 0 < executable_info.st_size <= 256 * 1024 * 1024):
                    raise ConversionError('The selected Pandoc executable changed or exceeds its byte budget.')
                message['adapter'] = dict(kind='pandoc-rtf', executable=dict(path=str(self.pandoc),
                    bytes=executable_info.st_size,
                    sha256=_hash(self.pandoc, cancelled, self._pandoc_identity)))
            elif suffix in IMAGES:
                message['adapter'] = dict(kind='raster-ocr')
            elif suffix in OFFICE_SUFFIXES:
                message['adapter'] = dict(kind='libreoffice', runtime=self.office.snapshot(cancelled=cancelled))
            elif suffix in CALIBRE_SUFFIXES:
                message['adapter'] = dict(kind='calibre-book', runtime=self.calibre.snapshot(cancelled=cancelled))
            with ExitStack() as readers:
                if suffix in OFFICE_SUFFIXES and profile_root is not None:
                    from .office_profile import separate_profile
                    receipt = readers.enter_context(separate_profile(profile_root, stage))
                    if receipt is not None:
                        message['adapter']['profile'] = receipt
                if suffix in CALIBRE_SUFFIXES:
                    # The current outer process owner settles the entire family
                    # before these immutable source/core leases can be released.
                    readers.enter_context(self.calibre.lease(message['adapter']['runtime'], cancelled=cancelled))
                    readers.enter_context(verified_reader(snapshot, expected_identity=file_identity(regular_file(snapshot))))
                result = _invoke(message, timeout=self.budget.timeout, cancelled=cancelled)
            _check(cancelled)
            if not isinstance(result, dict) or result.get('state') != 'complete':
                state = result.get('state') if isinstance(result, dict) else None
                if state == 'cancelled':
                    raise InterruptedError('Document conversion stopped before publication.')
                if state == 'timed_out':
                    raise TimeoutError('Document conversion exceeded the selected time limit.')
                raise ConversionError('The existing document reader could not produce a complete derivative. ' +
                                      str(result.get('message', '') if isinstance(result, dict) else '')[:2000])
            details = read_json(details_path, limit=MAX_REPORT_BYTES)
            expected = {'engine', 'separator', 'segments', 'warnings', 'source_sha256', 'source_size'}
            if (not isinstance(details, dict) or set(details) != expected
                    or details['source_sha256'] != source_hash or details['source_size'] != count
                    or not isinstance(details['engine'], str) or not 1 <= len(details['engine']) <= 200
                    or details['separator'] not in ('\f', '\n\n', '\n\f\n')
                    or not isinstance(details['segments'], list)
                    or not 1 <= len(details['segments']) <= self.budget.max_records
                    or not isinstance(details['warnings'], list)
                    or len(details['warnings']) > 100
                    or any(not isinstance(item, str) or len(item) > 256 for item in details['warnings'])):
                raise ConversionError('The conversion worker returned invalid provenance.')
            text_info = regular_file(converted)
            if (text_info.st_nlink != 1 or not 0 < text_info.st_size <= self.budget.max_text_bytes
                    or result.get('text_bytes') != text_info.st_size
                    or result.get('records') != len(details['segments'])):
                raise ConversionError('The conversion worker returned invalid output sizes.')
            # The worker emitted strict UTF-8. Stream again to reject corrupt
            # output before publication without retaining a second full string.
            import codecs
            decoder, visible = codecs.getincrementaldecoder('utf-8')('strict'), False
            with verified_reader(converted) as stream:
                while block := stream.read(1024 * 1024):
                    _check(cancelled)
                    text = decoder.decode(block)
                    if '\x00' in text:
                        raise ConversionError('The reading derivative contains invalid NUL text.')
                    visible |= bool(text.strip())
                visible |= bool(decoder.decode(b'', final=True).strip())
            if not visible:
                raise ConversionError('The converted document has no readable text.')
            # The selected root must still authorize the source after the worker.
            self._input(source)
            if _hash(source, cancelled, source_identity) != source_hash:
                raise ConversionError('The original changed during conversion; no output was published.')
            report = dict(schema='carr-reading-derivative/1', source_name=source.name,
                source_format=suffix, source_sha256=source_hash, source_size=count,
                text_sha256=_hash(converted, cancelled), text_size=text_info.st_size,
                verified_for_quotation=False, original_modified=False,
                printed_pages_reconstructed=False, elapsed_seconds=round(monotonic() - started, 3),
                **{key: details[key] for key in ('engine', 'separator', 'segments', 'warnings')})
            encoded = (json.dumps(report, ensure_ascii=False, sort_keys=True, allow_nan=False) + '\n').encode('utf-8')
            if len(encoded) > MAX_REPORT_BYTES:
                raise ConversionError('The final provenance report exceeds its byte budget.')
            receipt = stage / 'provenance.json'
            with receipt.open('xb') as stream:
                stream.write(encoded)
                stream.flush()
                os.fsync(stream.fileno())
            self._output(target)
            _check(cancelled)
            _, current_source = self._input(source)
            if file_identity(current_source) != source_identity:
                raise ConversionError('The original changed before publication.')
            owned = None
            text_identity = file_identity(regular_file(converted))[:4]
            receipt_identity = file_identity(regular_file(receipt))[:4]
            try:
                publish_noreplace(converted, target)
                owned = file_identity(regular_file(target))
                _check(cancelled)
                # Settle every caller callback before publishing the completion
                # marker. The outer lease also checks _hash's final callback,
                # which runs after its own reader has closed.
                with verified_reader(target, expected_identity=owned):
                    if _hash(target, cancelled, owned) != report['text_sha256']:
                        raise ConversionError('The converted reading text changed before completion.')
                publish_noreplace(receipt, report_path)  # Completion marker.
            except BaseException:
                # Delete only our exact just-published text, never a file that
                # another writer replaced or edited after the first rename.
                # The publisher may move the first file and then raise while
                # syncing its directory, before it returns an ownership stamp.
                if owned is None and not os.path.lexists(converted) and os.path.lexists(target):
                    try:
                        current = file_identity(regular_file(target))
                        if (current[:4] == text_identity
                                and _hash(target, lambda: False, current) == report['text_sha256']):
                            owned = current
                    except (OSError, ValueError, RuntimeError):
                        pass
                receipt_moved = False
                if not os.path.lexists(receipt) and os.path.lexists(report_path):
                    try:
                        receipt_moved = file_identity(regular_file(report_path))[:4] == receipt_identity
                    except (OSError, ValueError):
                        pass
                # A directory fsync can fail after the receipt move succeeded.
                # Keep that matching pair for inspection, and propagate the
                # durability error instead of claiming successful publication.
                if not receipt_moved and owned is not None and os.path.lexists(target):
                    try:
                        # Windows timestamps can match after a same-size edit
                        # with restored mtime. Never delete those external bytes.
                        if (file_identity(regular_file(target)) == owned
                                and _hash(target, lambda: False, owned) == report['text_sha256']
                                and file_identity(regular_file(target)) == owned):
                            target.unlink()
                    except (OSError, ValueError, RuntimeError):
                        pass
                raise
        return ConversionResult(target, report, report_path)

    def extract_many(self, sources, *, cancelled=lambda: False, progress=None, broker=None):
        results = []
        for index, source in enumerate(sources, 1):
            if index > self.budget.max_files:
                raise ConversionError('Conversion batch exceeds its selected file budget.')
            _check(cancelled)
            source, _ = self._input(source)
            name = re.sub(r'[^\w .-]', '_', source.stem, flags=re.UNICODE).strip(' .')[:48] or 'document'
            result = self.extract(source, f'{index:04d}-{name}-reading.txt', cancelled=cancelled, broker=broker)
            results.append(result)
            if progress is not None:
                progress(index, result)
        return tuple(results)
