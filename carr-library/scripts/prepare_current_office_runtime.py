"""CI-only acquisition of the exact public LibreOffice qualification input.

The actual converter runs later through the current application owners.
Only bounded JSON/text receipts are uploaded; the MSI and expanded runtime
stay in the runner's private temporary directory.
"""
import argparse
from hashlib import sha1, sha256
import importlib.util
import json
import os
from pathlib import Path
import stat
import sys
import time
import urllib.parse
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = json.loads(r'''{"name":"libreoffice","version":"26.8.3.1","upstream_commit":"861effc5289d539f15c4c18d1ba8579ffd78728b","filename":"LibreOffice_26.8.3_Win_x86-64.msi","url":"https://download.documentfoundation.org/libreoffice/stable/26.8.3/win/x86_64/LibreOffice_26.8.3_Win_x86-64.msi","maximum_bytes":536870912,"sha256":"0e6918c273eabbdbbd800ee0dacbbf130a14c13c2e4cec861b06dd59e015bf94","hash_authority":"Microsoft winget-pkgs commit eb172399c084b8b1e06a868d026405291a0cfe37; exact official vendor URL","source":{"git":"https://github.com/LibreOffice/core","commit":"861effc5289d539f15c4c18d1ba8579ffd78728b","tag":"libreoffice-26.8.3.1"},"license":"MPL-2.0 / LGPL-3.0-or-later as applicable; installed LICENSE and third-party notices remain authoritative"}''')
CI_BLOB = 'a384145f94331dc4571c3c7c59c625618f91e62c'
DONOR_LOCK_BLOB = 'c5822c7ff56d5139da911ea153a8fdcd626d70dd'
MAXIMUM_DOWNLOAD = 512 * 1024**2
MAXIMUM_EXTRACTED = 4 * 1024**3
MAXIMUM_MEMBERS = 50000


def require(value, message):
    if not value:
        raise ValueError(message)

def snapshot(path, maximum):
    before = path.stat()
    require(path.is_file() and not path.is_symlink() and before.st_nlink == 1,
            'Qualification input is not an ordinary owned file.')
    require(0 <= before.st_size <= maximum, 'Qualification input exceeds its declared bound.')
    digest = sha256()
    count = 0
    with path.open('rb') as stream:
        while block := stream.read(1024 * 1024):
            count += len(block)
            require(count <= maximum, 'Qualification input grew beyond its declared bound.')
            digest.update(block)
    after = path.stat()
    stable = lambda item: (item.st_dev, item.st_ino, item.st_mode, item.st_nlink,
                           item.st_size, item.st_mtime_ns, item.st_ctime_ns)
    require(stable(after) == stable(before) and count == before.st_size,
            'Qualification input changed while it was read.')
    return {'bytes': count, 'sha256': digest.hexdigest()}

def download(item, target, remaining, deadline):
    started = time.monotonic()
    read_bytes, final_hostname = 0, None
    outcome, exception_type = 'FAIL', None
    try:
        limit = min(item.get('maximum_bytes', item.get('bytes', 0)), remaining)
        require(type(limit) is int and 0 < limit <= MAXIMUM_DOWNLOAD, 'Invalid download budget.')
        require(urllib.parse.urlsplit(item['url']).scheme == 'https', 'Only pinned public HTTPS is allowed.')
        partial = target.with_suffix(target.suffix + '.partial')
        digest = sha256()
        # No caller headers, account token or proxy credential is forwarded.
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        count = 0
        with opener.open(urllib.request.Request(item['url'], headers={
                'User-Agent': 'CARR-public-converter-qualification/1'}), timeout=30) as response:
            final_hostname = urllib.parse.urlsplit(response.geturl()).hostname
            require(urllib.parse.urlsplit(response.geturl()).scheme == 'https', 'Insecure runtime redirect.')
            length = response.headers.get('Content-Length')
            if length is not None:
                require(length.isdecimal() and int(length) <= limit, 'Oversized runtime response.')
            with partial.open('xb') as output:
                while block := response.read(min(1024 * 1024, limit - count + 1)):
                    read_bytes += len(block)
                    require(time.monotonic() < deadline, 'Public acquisition exceeded its total deadline.')
                    count += len(block)
                    require(count <= limit, 'Public download exceeded its declared bound.')
                    digest.update(block)
                    output.write(block)
        require(count > 0 and ('bytes' not in item or count == item['bytes']),
                'Public input has a different exact byte count.')
        if 'sha256' in item:
            require(digest.hexdigest() == item['sha256'], 'Public runtime archive hash differs.')
        else:
            raw = partial.read_bytes()
            require(sha1(b'blob ' + str(len(raw)).encode('ascii') + b'\0' + raw).hexdigest()
                    == item['git_blob_sha1'], 'Public fixture/notice Git blob differs.')
        # Target does not exist in this fresh owned directory.
        require(not target.exists(), 'Public input target already exists.')
        partial.rename(target)
        outcome = 'PASS'
        return {'bytes': count, 'sha256': digest.hexdigest()}
    except BaseException as error:
        exception_type = type(error).__name__[:64]
        raise
    finally:
        # Diagnostic only: no URL path/query, headers, body or exception text.
        # Keep both normal stdout and the final acquisition receipt unchanged.
        try:
            input_id = item.get('filename', item.get('name'))
            value = {
                'schema': 'carr-public-acquisition-diagnostic/1',
                'input_id': input_id[:128] if type(input_id) is str else '<invalid>',
                'elapsed_seconds': round(max(0.0, time.monotonic() - started), 6),
                'read_bytes': read_bytes,
                'final_hostname': final_hostname[:253] if final_hostname else None,
                'outcome': outcome,
                'exception_type': exception_type,
            }
            print('CARR_PUBLIC_ACQUISITION ' + json.dumps(value, ensure_ascii=True, sort_keys=True),
                  file=sys.stderr, flush=True)
        except Exception:
            # A diagnostic write must not replace the original transfer outcome.
            pass

def inventory(root):
    entries, size, files = 0, 0, []
    for parent, directories, names in os.walk(root, followlinks=False):
        for name in (*directories, *names):
            path = Path(parent) / name
            info = path.lstat()
            entries += 1
            require(entries <= MAXIMUM_MEMBERS, 'Expanded runtime inventory exceeds its bound.')
            require(not path.is_symlink() and not getattr(info, 'st_file_attributes', 0) & 0x400,
                    'Expanded runtime contains a link or reparse point.')
            require(stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode),
                    'Expanded runtime contains an unsupported filesystem entry.')
            if stat.S_ISREG(info.st_mode):
                require(info.st_nlink == 1, 'Expanded runtime file has multiple links.')
                size += info.st_size
                require(size <= MAXIMUM_EXTRACTED, 'Expanded runtime exceeds its byte bound.')
                files.append(path)
    return files, entries, size

def extract_msi(archive, destination, log, ci):
    """Use the current native-family owner, including an exited MSI leader."""
    executable = Path(os.environ['SystemRoot']) / 'System32/msiexec.exe'
    require(executable.is_file(), 'The existing Windows MSI interpreter is unavailable.')
    code = ci._run_test_process(
        [str(executable), '/a', str(archive), '/qn',
         'TARGETDIR=' + str(destination), '/lwe', str(log)],
        env=dict(os.environ), cwd=archive.parent.parent, timeout=600)
    require(code == 0, 'Verified LibreOffice MSI administrative extraction failed.')
    require(not log.exists() or log.stat().st_size <= 8 * 1024**2,
            'Administrative extraction diagnostics exceed their bound.')


def main():
    sys.stdout.reconfigure(encoding='utf-8', errors='backslashreplace')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--receipt', type=Path, required=True)
    args = parser.parse_args()
    require(os.name == 'nt' and __debug__, 'Actual Windows and assertions are required.')
    temporary = Path(os.environ['RUNNER_TEMP']).resolve(strict=True)
    root = args.root.resolve()
    require(root.parent == temporary and not root.exists(),
            'Qualification acquisition needs a fresh direct child of RUNNER_TEMP.')
    receipt = args.receipt.resolve()
    require(not receipt.exists() and receipt.parent.is_dir(),
            'Acquisition receipt must be fresh.')
    ci_path = ROOT / 'scripts/ci_check.py'
    ci_raw = ci_path.read_bytes()
    require(sha1(b'blob ' + str(len(ci_raw)).encode('ascii') + b'\0' + ci_raw).hexdigest()
            == CI_BLOB, 'Current native-family cleanup helper source differs.')
    spec = importlib.util.spec_from_file_location('_current_office_prepare_ci', ci_path)
    ci = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = ci
    spec.loader.exec_module(ci)
    root.mkdir()
    downloads, expanded = root / 'downloads', root / 'expanded'
    downloads.mkdir()
    expanded.mkdir()
    archive = downloads / RUNTIME['filename']
    admitted = download(RUNTIME, archive, MAXIMUM_DOWNLOAD, time.monotonic() + 600)
    require(snapshot(archive, RUNTIME['maximum_bytes']) == admitted,
            'Verified runtime archive changed before extraction.')
    extract_msi(archive, expanded, root / 'libreoffice-extraction.msi.txt', ci)
    files, entries, size = inventory(expanded)
    selected = [path for path in files if path.name.casefold() == 'soffice.com']
    require(len(selected) == 1, 'A unique selected LibreOffice executable is required.')
    office = selected[0].resolve(strict=True)
    require(office.parent.name == 'program'
            and (office.parent / 'soffice.exe').is_file()
            and (office.parent / 'soffice.bin').is_file(),
            'The selected LibreOffice program inventory is incomplete.')
    require(snapshot(archive, RUNTIME['maximum_bytes']) == admitted,
            'Verified runtime archive changed during extraction.')
    value = {
        'schema': 'carr-current-office-runtime/1',
        'status': 'PASS',
        'scope': 'Pinned public CI acquisition only; conversion acceptance remains NOT_RUN.',
        'runtime': RUNTIME,
        'donor_lock_git_blob': DONOR_LOCK_BLOB,
        'cleanup_helper_git_blob': CI_BLOB,
        'root': str(root),
        'root_identity': [root.stat().st_dev, root.stat().st_ino],
        'selected': str(office),
        'archive': admitted,
        'expanded_entries': entries,
        'expanded_bytes': size,
    }
    with receipt.open('x', encoding='utf-8') as output:
        json.dump(value, output, ensure_ascii=True, indent=2)
        output.write('\n')
    print(json.dumps(value, ensure_ascii=True), flush=True)


if __name__ == '__main__':
    main()
