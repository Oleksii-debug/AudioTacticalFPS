"""Bounded, data-only PE import/export inspection of one pinned native ZIP.

No DLL, executable, model, installation or external module is executed. The
already reviewed input helper supplies only its exact native-archive transfer.
"""
from __future__ import annotations
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import struct
import tempfile
import zipfile

INPUT_SOURCE_SHA256 = 'ec4be2a733c64dd9bd6e70ab1c51847e27a8ea061e55072b512e8083392680a8'
EXPECTED_INVENTORY_SHA256 = 'c87d3b1c119b8e66bb066ec67aaa01552d7c611b507d73d342436bd92b91cc0c'
ARCHIVE_BYTES = 25288075
ARCHIVE_SHA256 = '44b70b20f3374eec3d16a002beceefef33cc3565678caeb3eea5f6cacba61836'
MAX_REPORT = 8 * 1024**2
MAX_FILE = 128 * 1024**2
MAX_SYMBOLS = 65536
# Exported C++ template names exceed short DLL and forwarder strings.
MAX_EXPORT_NAME = 4096


def require(value, message):
    if not value:
        raise ValueError(message)


def canonical(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True,
                      separators=(',', ':'), allow_nan=False).encode('ascii')


class PEStringError(ValueError):
    def __init__(self, context):
        super().__init__('PE string is empty, unterminated or exceeds its bound.')
        self.context = context


class PE:
    def __init__(self, raw):
        require(type(raw) is bytes and 64 <= len(raw) <= MAX_FILE, 'PE file size is invalid.')
        self.raw = raw
        require(raw[:2] == b'MZ', 'DOS signature is absent.')
        pe = self.number(0x3c, 'I')
        require(64 <= pe <= len(raw) - 24 and raw[pe:pe + 4] == b'PE\0\0',
                'PE signature offset is invalid.')
        self.machine = self.number(pe + 4, 'H')
        count = self.number(pe + 6, 'H')
        optional_size = self.number(pe + 20, 'H')
        optional = pe + 24
        require(self.machine == 0x8664 and 1 <= count <= 96,
                'Only bounded Windows x64 images are inspected.')
        require(112 <= optional_size <= 4096 and optional + optional_size <= len(raw),
                'PE optional header size is invalid.')
        require(self.number(optional, 'H') == 0x20b, 'Only PE32+ images are inspected.')
        self.image_base = self.number(optional + 24, 'Q')
        self.headers = self.number(optional + 60, 'I')
        require(optional + optional_size + 40 * count <= self.headers <= len(raw),
                'PE header extent is invalid.')
        directories = self.number(optional + 108, 'I')
        require(directories <= 16 and 112 + directories * 8 <= optional_size,
                'PE data directories exceed the optional header.')
        self.directories = [self.values(optional + 112 + index * 8, 'II')
                            for index in range(directories)]
        self.sections = []
        for index in range(count):
            start = optional + optional_size + 40 * index
            virtual_size, rva, raw_size, offset = self.values(start + 8, 'IIII')
            require(rva >= self.headers and rva + max(virtual_size, raw_size) <= 0x100000000,
                    'PE section virtual extent is invalid.')
            require(raw_size == 0 or (offset >= self.headers and offset + raw_size <= len(raw)),
                    'PE section raw extent is invalid.')
            self.sections.append((rva, max(virtual_size, raw_size), offset, raw_size))
        ranges = sorted((rva, rva + size) for rva, size, _, _ in self.sections if size)
        require(all(left[1] <= right[0] for left, right in zip(ranges, ranges[1:])),
                'Overlapping virtual sections are refused.')

    def values(self, offset, fmt):
        size = struct.calcsize('<' + fmt)
        require(type(offset) is int and 0 <= offset <= len(self.raw) - size,
                'PE scalar exceeds the file.')
        return struct.unpack_from('<' + fmt, self.raw, offset)

    def number(self, offset, fmt):
        return self.values(offset, fmt)[0]

    def span(self, rva, size):
        require(type(rva) is int and type(size) is int and rva > 0 and size >= 0,
                'PE RVA is invalid.')
        matches = []
        if rva < self.headers and rva + size <= self.headers:
            matches.append((rva, self.headers))
        for start, _, offset, raw_size in self.sections:
            if start <= rva and rva + size <= start + raw_size:
                matches.append((offset + rva - start, offset + raw_size))
        require(len(matches) == 1, 'PE RVA is not one complete file-backed span.')
        offset, end = matches[0]
        require(offset + size <= len(self.raw), 'PE RVA exceeds the file.')
        return offset, end

    def rnumber(self, rva, fmt):
        offset, _ = self.span(rva, struct.calcsize('<' + fmt))
        return self.number(offset, fmt)

    def string(self, rva, *, maximum=1024, rva_end=None):
        offset, end = self.span(rva, 1)
        if rva_end is not None:
            require(rva < rva_end, 'PE string is outside its directory.')
            end = min(end, offset + rva_end - rva)
        end = min(end, offset + maximum + 1)
        terminator = self.raw.find(b'\0', offset, end)
        if terminator <= offset:
            # Observation only: the original acceptance bound is unchanged.
            _, mapped_end = self.span(rva, 1)
            scan_end = min(mapped_end, offset + 65536 + 1)
            if rva_end is not None:
                scan_end = min(scan_end, offset + rva_end - rva)
            observed_end = self.raw.find(b'\0', offset, scan_end)
            observed = self.raw[offset:observed_end] if observed_end >= 0 else self.raw[offset:scan_end]
            context = dict(rva=rva, file_offset=offset, maximum=maximum,
                file_backed_remaining=mapped_end - offset,
                observed_terminator_distance=None if observed_end < 0 else observed_end - offset,
                observation_bytes=len(observed), observation_sha256=hashlib.sha256(observed).hexdigest(),
                observation_complete=observed_end >= 0, prefix_hex=observed[:128].hex())
            if observed_end >= 0 and all(32 <= item < 127 for item in observed):
                context['observed_ascii'] = observed.decode('ascii')
            raise PEStringError(context)
        raw = self.raw[offset:terminator]
        require(all(32 <= value < 127 for value in raw), 'PE string is not printable ASCII.')
        return raw.decode('ascii')

    def directory(self, index):
        if index >= len(self.directories):
            return 0, 0
        rva, size = self.directories[index]
        require(bool(rva) == bool(size), 'Incomplete PE directory identity.')
        if rva:
            self.span(rva, size)
        return rva, size

    def thunks(self, rva):
        names, ordinals = [], []
        for index in range(MAX_SYMBOLS + 1):
            value = self.rnumber(rva + index * 8, 'Q')
            if value == 0:
                return {'names': names, 'ordinals': ordinals}
            require(index < MAX_SYMBOLS, 'PE import symbol count exceeds its bound.')
            if value & (1 << 63):
                require(value & ~((1 << 63) | 0xffff) == 0,
                        'PE ordinal contains unreviewed high bits.')
                ordinals.append(value & 0xffff)
            else:
                require(value <= 0x7fffffff, 'PE named import RVA exceeds its field.')
                self.span(value, 3)
                names.append(self.string(value + 2))
        raise ValueError('PE import table has no terminator.')

    def imports(self, delayed=False):
        rva, size = self.directory(13 if delayed else 1)
        if not rva:
            return []
        width = 32 if delayed else 20
        require(width <= size <= MAX_FILE, 'PE import directory exceeds its bound.')
        rows = []
        for index in range(min(size // width, 257)):
            offset, _ = self.span(rva + index * width, width)
            values = self.values(offset, 'IIIIIIII' if delayed else 'IIIII')
            if not any(values):
                return rows
            require(index < 256, 'PE imported DLL count exceeds its bound.')
            if delayed:
                attributes, name, _, iat, lookup, _, _, _ = values
                require(attributes == 1, 'Only explicit RVA-based PE32+ delay imports are inspected.')
            else:
                lookup, _, _, name, iat = values
            require(name and (lookup or iat), 'PE import identity is incomplete.')
            dll = self.string(name, maximum=260)
            require(re.fullmatch(r'[A-Za-z0-9_.+-]+\.dll', dll, re.I) is not None,
                    'PE import DLL name is not an ordinary basename.')
            rows.append({'dll': dll, **self.thunks(lookup or iat)})
        raise ValueError('PE import directory has no complete null descriptor.')

    def exports(self):
        rva, size = self.directory(0)
        if not rva:
            return []
        require(size >= 40, 'PE export directory is too short.')
        offset, _ = self.span(rva, 40)
        flags, _, _, _, _, base, count, name_count, addresses, names, ordinals = self.values(
            offset, 'IIHHIIIIIII')
        require(flags == 0 and count <= MAX_SYMBOLS and name_count <= MAX_SYMBOLS
                and base + count <= 0x100000000, 'PE export inventory exceeds its bound.')
        if count:
            self.span(addresses, count * 4)
        if name_count:
            self.span(names, name_count * 4)
            self.span(ordinals, name_count * 2)
        aliases = {}
        for index in range(name_count):
            ordinal = self.rnumber(ordinals + 2 * index, 'H')
            require(ordinal < count, 'PE export name points outside its address table.')
            name = self.string(self.rnumber(names + 4 * index, 'I'), maximum=MAX_EXPORT_NAME)
            aliases.setdefault(ordinal, []).append(name)
        rows = []
        for index in range(count):
            address = self.rnumber(addresses + 4 * index, 'I')
            if not address:
                require(index not in aliases, 'Named PE export has a null address.')
                continue
            forwarder = (self.string(address, rva_end=rva + size)
                         if rva <= address < rva + size else None)
            rows.append({'ordinal': base + index, 'names': aliases.get(index, []),
                         'forwarder': forwarder})
        return rows

    def report(self):
        return {'machine': self.machine, 'format': 'PE32+', 'image_base': self.image_base,
                'section_count': len(self.sections), 'imports': self.imports(),
                'delay_imports': self.imports(delayed=True), 'exports': self.exports(),
                'execution': 'NOT_RUN'}


def requirement_map(images):
    result = {}
    for name, image in images.items():
        for kind in ('imports', 'delay_imports'):
            for row in image[kind] or []:
                key = row['dll'].casefold()
                current = result.setdefault(key, dict(names=set(), ordinals=set(),
                                                       importers=set(), kinds=set()))
                current['names'].update(row['names'])
                current['ordinals'].update(row['ordinals'])
                current['importers'].add(name)
                current['kinds'].add(kind)
    return {name: {key: sorted(value) for key, value in row.items()}
            for name, row in sorted(result.items())}


def inspect_archive(path, helper):
    with path.open('rb') as stream:
        inventory = helper.inspect_native(stream)
    require(hashlib.sha256(canonical(inventory)).hexdigest() == EXPECTED_INVENTORY_SHA256,
            'Native inventory differs from the original measured52 files.')
    images, errors = {}, []
    with zipfile.ZipFile(path) as archive:
        for name, row in inventory['files'].items():
            with archive.open(name) as stream:
                raw = stream.read(row['bytes'] + 1)
            require(len(raw) == row['bytes'] and hashlib.sha256(raw).hexdigest() == row['sha256'],
                    'Native file changed during PE inspection.')
            if name.lower().endswith(('.exe', '.dll')):
                parsed = PE(raw)
                image = {'machine': parsed.machine, 'format': 'PE32+',
                    'image_base': parsed.image_base, 'section_count': len(parsed.sections),
                    'execution': 'NOT_RUN'}
                for part, read in (
                        ('imports', parsed.imports),
                        ('delay_imports', lambda: parsed.imports(delayed=True)),
                        ('exports', parsed.exports)):
                    try:
                        image[part] = read()
                    except PEStringError as failure:
                        image[part] = None
                        errors.append(dict(member=name, part=part, **failure.context))
                images[name] = image
    requirements = requirement_map(images)
    bundled = {Path(name).name.casefold() for name in inventory['files']}
    return {'native_inventory': inventory, 'images': images,
            'inspection_complete': not errors, 'bounded_string_refusals': errors,
            'required_dlls': requirements,
            'not_in_native_archive': sorted(set(requirements) - bundled),
            'external_resolution': 'NOT_ESTABLISHED; compare exact CORE or Windows system providers',
            'native_execution': 'NOT_RUN'}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input-helper', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args(argv)
    raw = args.input_helper.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == INPUT_SOURCE_SHA256,
            'The original native-only transfer helper changed.')
    spec = importlib.util.spec_from_file_location('_hymt_fixed_native_inputs', args.input_helper)
    require(spec is not None and spec.loader is not None, 'Input module specification is absent.')
    helper = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(helper)
    require(helper.NATIVE['archive_bytes'] == ARCHIVE_BYTES
            and helper.NATIVE['archive_sha256'] == ARCHIVE_SHA256, 'Native source identity changed.')
    require(not args.output.exists(), 'PE output must be a new file.')
    report = {'schema': 'resonance-hymt3-native-pe-inspection/1', 'status': 'FAIL',
              'input_helper_sha256': INPUT_SOURCE_SHA256, 'native': helper.NATIVE,
              'model_acquisition': 'NOT_RUN', 'native_execution': 'NOT_RUN'}
    stage = 'download_native_only'
    try:
        with tempfile.TemporaryDirectory(prefix='hymt-native-pe-') as temporary:
            native = Path(temporary) / helper.NATIVE['archive']
            report['download'] = helper.transfer(helper.NATIVE_ROW, native, seconds=180)
            stage = 'pe_data_only'
            report.update(inspect_archive(native, helper))
            report['status'] = 'PASS_DATA_ONLY' if report['inspection_complete'] else 'PARTIAL_DATA_ONLY'
    except BaseException as error:
        report['failure'] = {'stage': stage, 'class': type(error).__name__}
        raise
    finally:
        encoded = canonical(report)
        require(len(encoded) <= MAX_REPORT, 'PE report exceeds its complete-output bound.')
        with args.output.open('xb') as output:
            output.write(encoded + b'\n')
    return 0 if report['status'] == 'PASS_DATA_ONLY' else 1


if __name__ == '__main__':
    raise SystemExit(main())
