"""Fixed b6100 Windows CPU inventory. No model acquisition or admission."""
from __future__ import annotations
import argparse
import base64
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import struct
import sys
import time
import urllib.parse
import urllib.request
import zipfile

ARCHIVE_URL = 'https://github.com/ggml-org/llama.cpp/releases/download/b6100/llama-b6100-bin-win-cpu-x64.zip'
ARCHIVE_BYTES = 14492758
ARCHIVE_SHA256 = '131a55fa81969165bbfef15a7f95466655b6ae4b201a088ee316b52074c60bd2'
UPSTREAM = '65c797c4fad4d9966695ac4b4a1560be44109267'
MAX_FILES, MAX_FILE, MAX_TOTAL = 128, 32 * 1024**2, 128 * 1024**2
ALLOWED_HOSTS = frozenset(('github.com', 'release-assets.githubusercontent.com',
    'objects.githubusercontent.com', 'github-releases.githubusercontent.com'))
SOURCE_PINS = {
    "src/carr_library/__init__.py": "e1c00d8eef35e3406c7bf4240adea8fd61a2793f",
    "src/carr_library/audio/__init__.py": "fa4f87daacff1691f322fa3f67ea92bf0983dd50",
    "src/carr_library/audio/capture_process.py": "5f51c4c5ae0d1f6a067ce2ba5c690df4cafcaa27",
    "src/carr_library/audio/capture_types.py": "a94b63e644f800b80b0cb507d52377c8416052bb",
    "src/carr_library/audio/cleanup.py": "f73a023a1078cce32138bfe0d8ba88076f40da4c",
    "src/carr_library/audio/windows_job.py": "64953a31f6949c9f85ff5a2c6426f6126715e473",
    "src/carr_library/offline_policy.py": "8af7970729ebdbad82c2ebc6888b78efd140bbe5"
}
def require(value, message):
    if not value:
        raise ValueError(message)

def sha(raw):
    return hashlib.sha256(raw).hexdigest()

def checked_url(url):
    parsed = urllib.parse.urlsplit(url)
    require(parsed.scheme == 'https' and parsed.hostname in ALLOWED_HOSTS
            and parsed.port in (None, 443) and not parsed.username and not parsed.password
            and not parsed.fragment, 'Unapproved fixed-input URL.')
    return url

class Redirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, msg, headers, url):
        destination = checked_url(urllib.parse.urljoin(request.full_url, url))
        count = getattr(request, '_redirect_count', 0) + 1
        require(count <= 5, 'Redirect bound exceeded.')
        # A newly constructed GET never forwards credentials or ambient headers.
        result = urllib.request.Request(destination,
            headers={'User-Agent': 'Resonance-fixed-runtime-inventory', 'Accept-Encoding': 'identity'})
        result._redirect_count = count
        return result

def fetch(url, maximum, *, size=None, digest=None):
    started = time.monotonic()
    opener = urllib.request.build_opener(Redirect())
    request = urllib.request.Request(checked_url(url),
        headers={'User-Agent': 'Resonance-fixed-runtime-inventory', 'Accept-Encoding': 'identity'})
    with opener.open(request, timeout=20) as response:
        checked_url(response.url)
        require(response.status == 200, 'Fixed input did not return HTTP 200.')
        require(response.headers.get('Content-Encoding', 'identity') == 'identity',
                'Encoded fixed input refused.')
        declared = response.headers.get('Content-Length')
        if declared is not None:
            require(declared.isdecimal() and int(declared) <= maximum, 'Declared input is too large.')
            if size is not None:
                require(int(declared) == size, 'Declared original size changed.')
        result = bytearray()
        while True:
            require(time.monotonic() - started < 90, 'Fixed-input deadline exceeded.')
            block = response.read(min(1024**2, maximum + 1 - len(result)))
            if not block:
                break
            result.extend(block)
            require(len(result) <= maximum, 'Fixed input exceeded its byte bound.')
    raw = bytes(result)
    if size is not None:
        require(len(raw) == size, 'Original fixed-input size differs.')
    if digest is not None:
        require(sha(raw) == digest, 'Original fixed-input digest differs.')
    return raw

def member_name(row):
    name = row.filename
    require(row.orig_filename == name and '\x00' not in name and '\\' not in name
            and re.fullmatch(r'[A-Za-z0-9_.+/\-]+', name) is not None,
            'Archive raw member spelling is not ordinary.')
    normalized = name[:-1] if row.is_dir() else name
    path = PurePosixPath(normalized)
    require(not path.is_absolute() and normalized == path.as_posix()
            and all(part not in ('.', '..') and not part.endswith(('.', ' '))
                    and ':' not in part for part in path.parts), 'Unsafe archive member.')
    require(row.flag_bits & ~0x808 == 0
            and row.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED),
            'Archive member flags or compression refused.')
    mode = row.external_attr >> 16
    require(stat.S_IFMT(mode) in ((0, stat.S_IFDIR) if row.is_dir() else (0, stat.S_IFREG)),
            'Archive links or special files refused.')
    require(not row.is_dir() or row.file_size == 0, 'Directory member has payload bytes.')
    reserved = {'con', 'aux', 'nul', 'prn'} | {prefix + str(i)
        for prefix in ('com', 'lpt') for i in range(1, 10)}
    require(all(part.split('.', 1)[0].casefold() not in reserved for part in path.parts),
            'Reserved Windows path refused.')
    require(0 <= row.file_size <= MAX_FILE, 'Archive member is too large.')
    return path

def archive_members(raw):
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        rows = archive.infolist()
        require(0 < len(rows) <= MAX_FILES, 'Archive member count differs from the bound.')
        names, total, output = set(), 0, []
        for row in rows:
            path = member_name(row)
            key = str(path).casefold()
            require(key not in names, 'Case-insensitive duplicate archive member.')
            names.add(key)
            total += row.file_size
            require(total <= MAX_TOTAL, 'Expanded archive exceeds its total bound.')
            if row.is_dir():
                output.append((path, None))
            else:
                with archive.open(row) as stream:
                    content = stream.read(MAX_FILE + 1)
                require(len(content) == row.file_size, 'Expanded member byte count differs.')
                output.append((path, content))
    return output

def ordinary(path):
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and not path.is_symlink() and info.st_nlink == 1
            and not getattr(info, 'st_file_attributes', 0) & 0x400,
            'An ordinary single-link file is required.')
    return info

def write_new(path, raw):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('xb') as stream:
        stream.write(raw)

def record(raw, **extra):
    return dict(bytes=len(raw), sha256=sha(raw), **extra)

def save(path, value):
    write_new(path, (json.dumps(value, ensure_ascii=True, sort_keys=True) + '\n').encode())

def pe_imports(raw):
    def read(fmt, offset):
        require(0 <= offset <= len(raw) - struct.calcsize(fmt), 'PE field outside original bytes.')
        return struct.unpack_from(fmt, raw, offset)
    require(raw[:2] == b'MZ', 'Not a PE file.')
    pe, = read('<I', 0x3c)
    require(raw[pe:pe+4] == b'PE\0\0', 'Invalid PE signature.')
    machine, sections, stamp, _, _, optional, _ = read('<HHIIIHH', pe + 4)
    require(machine == 0x8664 and 0 < sections <= 96, 'Expected bounded AMD64 PE.')
    op = pe + 24
    require(read('<H', op)[0] == 0x20b and optional >= 240, 'Expected PE32+ headers.')
    require(read('<I', op + 108)[0] >= 14, 'Required PE directories are absent.')
    image_base, = read('<Q', op + 24)
    table = op + optional
    mapping = []
    for index in range(sections):
        at = table + index * 40
        virtual_size, virtual, raw_size, offset = read('<IIII', at + 8)
        require(offset + raw_size <= len(raw), 'PE section exceeds original bytes.')
        mapping.append((virtual, raw_size, offset))
    def rva(value, size):
        for virtual, raw_size, offset in mapping:
            if virtual <= value and value - virtual + size <= raw_size:
                return offset + value - virtual
        raise ValueError('PE import address outside a stored section.')
    def name_at(value):
        at = rva(value, 1)
        end = raw.find(b'\0', at, min(len(raw), at + 257))
        require(end >= 0, 'Unterminated dependency name.')
        name = raw[at:end].decode('ascii')
        require(re.fullmatch(r'[A-Za-z0-9_.+\-]{1,128}\.dll', name, re.I) is not None,
                'Unexpected dependency name.')
        return name
    result = {}
    for index, label, stride in ((1, 'imports', 20), (13, 'delay_imports', 32)):
        address, length = read('<II', op + 112 + index * 8)
        names = []
        if address:
            require(stride <= length <= 1024**2, 'Import directory bound refused.')
            for count in range(256):
                require((count + 1) * stride <= length, 'Unterminated PE import directory.')
                values = read('<' + 'I' * (stride // 4), rva(address + count * stride, stride))
                if not any(values):
                    break
                if index == 1:
                    name_rva = values[3]
                else:
                    require(values[0] in (0, 1), 'Unknown delay-import attributes.')
                    name_rva = values[1] if values[0] else values[1] - image_base
                names.append(name_at(name_rva))
            else:
                raise ValueError('PE dependency count exceeds its bound.')
        result[label] = sorted(set(names), key=str.casefold)
    return dict(machine='AMD64', bits=64, timestamp=stamp, **result)

def sources(product):
    root = product.resolve(strict=True)
    result = {}
    for name, expected in SOURCE_PINS.items():
        path = root / name
        ordinary(path)
        raw = path.read_bytes()
        require(hashlib.sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest()
                == expected, 'Pinned original owned-process source changed: ' + name)
        result[name] = expected
    return result

def inventory(args):
    require(sys.platform == 'win32' and sys.maxsize > 2**32, 'Ordinary Windows x64 is required.')
    work = args.work.absolute()
    require(not work.exists(), 'A fresh runtime-only directory is required.')
    work.mkdir(parents=True)
    report = {'schema': 'resonance-llama-cpu-runtime-inventory/1', 'status': 'FAIL',
        'product_admission': False, 'model_acquisition': 'NOT_RUN', 'model_inference': 'NOT_RUN',
        'runtime_source': UPSTREAM, 'versions': [], 'owned_cleanup': 'NOT_RUN'}
    try:
        bound = sources(args.product)
        raw = fetch(ARCHIVE_URL, ARCHIVE_BYTES, size=ARCHIVE_BYTES, digest=ARCHIVE_SHA256)
        report['archive'] = record(raw, url=ARCHIVE_URL)
        write_new(work / 'original.zip', raw)
        destination = work / 'runtime'
        destination.mkdir()
        before, files = [], {}
        for path, content in archive_members(raw):
            target = destination.joinpath(*path.parts)
            if content is None:
                target.mkdir(parents=True, exist_ok=True)
                before.append({'path': str(path), 'kind': 'directory'})
                continue
            write_new(target, content)
            ordinary(target)
            row = record(content, path=str(path), kind='file')
            if target.suffix.lower() in ('.exe', '.dll'):
                row['pe'] = pe_imports(content)
            before.append(row)
            files[str(path)] = target
        report['members'] = before
        require(all(name in files for name in ('llama-cli.exe', 'llama-server.exe')),
                'Expected original CLI and server executables are absent.')
        save(work / 'archive-inventory.json', report)
        sys.path.insert(0, str(args.product.resolve(strict=True) / 'src'))
        from carr_library.audio.capture_process import run_process, wait_for_cleanup
        from carr_library.audio.capture_types import AudioBudget, AudioCleanupPending
        environment = {key: value for key, value in os.environ.items()
            if not key.upper().startswith(('LLAMA_', 'GGML_', 'HF_'))}
        system = Path(os.environ['SystemRoot']) / 'System32'
        environment['PATH'] = os.pathsep.join((str(destination), str(system), str(Path(sys.executable).parent)))
        host = []
        for name in ('vcruntime140.dll', 'vcruntime140_1.dll'):
            path = Path(sys.executable).parent / name
            if path.exists():
                ordinary(path)
                host.append(record(path.read_bytes(), path=str(path), source='unchanged control Python directory'))
        report['host_vc_files'] = host
        for name in ('llama-cli.exe', 'llama-server.exe'):
            try:
                result = run_process([str(files[name].resolve(strict=True)), '--version'],
                    cwd=destination, env=environment, owned_tree=True, allow_failure=True,
                    budget=AudioBudget(timeout=10, max_log_bytes=64*1024, reserve_disk_bytes=0))
            except AudioCleanupPending as error:
                wait_for_cleanup(error)
                raise
            row = {'program': name, 'exit_code': result.returncode, 'elapsed_seconds': result.elapsed,
                'stdout': result.stdout.decode('utf-8', errors='backslashreplace'),
                'stderr': result.stderr.decode('utf-8', errors='backslashreplace'),
                'stdout_sha256': sha(result.stdout), 'stderr_sha256': sha(result.stderr),
                'stdout_base64': base64.b64encode(result.stdout).decode('ascii'),
                'stderr_base64': base64.b64encode(result.stderr).decode('ascii'),
                'owned_cleanup': 'PASS'}
            report['versions'].append(row)
            require(result.returncode == 0, 'Original --version failed for ' + name)
            text = row['stdout'] + row['stderr']
            require(re.search(r'version:\s*6100\b', text) is not None and '65c797c' in text,
                    'Actual native build identity differs.')
        actual = {p.relative_to(destination).as_posix() for p in destination.rglob('*') if p.is_file()}
        require(actual == set(files), 'Runtime inverse file inventory changed.')
        for row in before:
            if row['kind'] == 'directory':
                require((destination / row['path']).is_dir(), 'Original directory disappeared.')
                continue
            path = files[row['path']]
            ordinary(path)
            require(record(path.read_bytes()) == {key: row[key] for key in ('bytes', 'sha256')},
                    'An original runtime file changed.')
        require(sources(args.product) == bound, 'Owned-process source changed.')
        report.update(status='OBSERVED_RUNTIME_ONLY', owned_cleanup='PASS',
                      runtime_bytes_unchanged=True, source_pins=bound)
    except BaseException as error:
        report['error'] = str(error)[:4096]
        raise
    finally:
        save(work / 'runtime-report.json', report)
        print(json.dumps(report, ensure_ascii=True, sort_keys=True), flush=True)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--product', required=True, type=Path)
    parser.add_argument('--work', required=True, type=Path)
    args = parser.parse_args()
    inventory(args)

if __name__ == '__main__':
    main()
