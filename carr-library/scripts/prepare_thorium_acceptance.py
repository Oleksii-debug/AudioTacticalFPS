"""Admit an unchanged official reader payload and exact synthetic publications.

This test-only preparation never installs the application or changes the reader.
The immutable published fixtures qualify the current byte-identical EPUB/DAISY
writers and their current inspection contract. Rendering those fixtures again
and real speech quality are deliberately not asserted.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import stat
import subprocess
import sys
import zipfile


ROOT = Path(__file__).resolve().parents[1]
PIN = json.loads((ROOT / 'scripts/thorium-runtime.json').read_text(encoding='utf-8'))
FILES = ('manifest.json', 'epub-narrated-from-wav.epub', 'daisy-2.02-narrated-from-wav.zip')


def require(value, message):
    if not value:
        raise ValueError(message)


def digest(path):
    with Path(path).open('rb') as stream:
        import hashlib
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def file_inventory(root):
    root = Path(root).resolve(strict=True)
    rows = {}
    total = 0
    for path in sorted(root.rglob('*')):
        info = path.lstat()
        require(not stat.S_ISLNK(info.st_mode) and not getattr(info, 'st_file_attributes', 0) & 0x400,
                'The reader payload contains a linked or reparse-point entry.')
        if path.is_dir():
            continue
        require(stat.S_ISREG(info.st_mode), 'The reader payload contains a non-file entry.')
        total += info.st_size
        require(len(rows) < 10000 and total <= 1024 ** 3, 'The reader payload exceeds its fixed inventory bounds.')
        rows[path.relative_to(root).as_posix()] = dict(bytes=info.st_size, sha256=digest(path))
    require(rows, 'The reader payload is empty.')
    return rows


def prepare_runtime(archive, destination, seven_zip):
    archive = Path(archive).resolve(strict=True)
    destination = Path(destination).absolute()
    require(archive.stat().st_size == PIN['bytes'] and digest(archive) == PIN['sha256'],
            'The official Thorium 3.5.1 asset does not match its exact size and SHA256.')
    require(not destination.exists(), 'The reader payload directory must be new.')
    unpack = destination.with_name(destination.name + '-nsis')
    require(not unpack.exists(), 'The NSIS unpack directory must be new.')
    seven_zip = Path(seven_zip).resolve(strict=True)
    subprocess.run([str(seven_zip), 'x', str(archive), '-o' + str(unpack), '-y'], check=True, timeout=120)
    payloads = list(unpack.rglob('app-64.7z'))
    require(len(payloads) == 1, 'The pinned NSIS asset did not contain exactly one x64 payload.')
    payload = payloads[0]
    subprocess.run([str(seven_zip), 'x', str(payload), '-o' + str(destination), '-y'], check=True, timeout=120)
    binaries = [p for p in destination.glob('*.exe') if p.name.casefold() == 'thorium.exe']
    require(len(binaries) == 1 and (destination / 'resources/app.asar').is_file(),
            'The exact original Thorium executable and application archive were not unpacked.')
    inventory = file_inventory(destination)
    return dict(status='PASS', reader='Thorium Reader', version=PIN['version'],
                upstream_commit=PIN['upstream_commit'], asset=PIN, executable=str(binaries[0].resolve()),
                payload_sha256=digest(payload), archive_sha256=digest(archive),
                seven_zip_sha256=digest(seven_zip), files=inventory,
                reader_installation='NOT_RUN', packaged_program_modified=False)


def prepare_fixtures(archive, destination, source_commit):
    archive = Path(archive).resolve(strict=True)
    pin = PIN['fixture_artifact']
    require(archive.stat().st_size == pin['bytes'] and digest(archive) == pin['sha256'],
            'The retained synthetic artifact does not match its exact original bytes.')
    destination = Path(destination).absolute()
    require(not destination.exists(), 'The fixture directory must be new.')
    destination.mkdir()
    with zipfile.ZipFile(archive) as source:
        require(source.testzip() is None, 'The retained fixture artifact failed its CRC check.')
        for name in FILES:
            require(source.getinfo(name).file_size <= 8 * 1024 ** 2, 'The selected fixture exceeds its byte bound.')
            (destination / name).write_bytes(source.read(name))
    manifest = json.loads((destination / 'manifest.json').read_text(encoding='utf-8'))
    require(manifest['status'] == 'PASS' and manifest['source_commit'] == pin['source_commit'],
            'The retained fixture manifest has a different original source or outcome.')
    sys.path[:0] = [str(ROOT / 'src'), str(ROOT), str(ROOT / 'scripts')]
    from carr_library.audio import daisy, publishing
    from res13_reader_control import controls
    writers = {}
    for module in (publishing, daisy):
        current = digest(module.__file__)
        require(current == manifest['application_module_sha256'][module.__name__],
                'A publication writer changed; regenerate and validate fixtures before reader acceptance.')
        writers[module.__name__] = current
    products = [dict(row, role='product') for row in manifest['publications']
                if row['case'] == 'narrated-from-wav']
    require(len(products) == 2 and {r['format'] for r in products} == {'epub', 'daisy-2.02'},
            'Exactly two original narrated fixtures are required.')
    for row in products:
        path = destination / row['file']
        require(path.name in FILES and path.stat().st_size == row['bytes'] and digest(path) == row['sha256'],
                'The selected publication differs from its original validated bytes.')
        observed = (publishing.inspect_epub if row['format'] == 'epub' else daisy.inspect_daisy)(path)
        require(observed['original_script'] == row['original_script']
                and observed['intervals'] == row['intervals'],
                'The current inspector does not preserve the exact retained source and measured intervals.')
        with zipfile.ZipFile(path) as book:
            audio = [n for n in book.namelist() if n.endswith('.mp3')]
            require(len(audio) == 1 and sha256(book.read(audio[0])).hexdigest() == pin['audio_sha256'],
                    'The fixture does not retain the exact common authored audio.')
    epub_row = next(row for row in products if row['format'] == 'epub')
    control_rows = controls(destination, epub_row)
    (destination / 'control-manifest.json').write_text(json.dumps(control_rows, indent=2), encoding='utf-8')
    receipt = dict(status='PASS', fixture_source_commit=pin['source_commit'],
                   current_source_commit=source_commit, publication_writers=writers,
                   current_inspection='EXACT_SOURCE_AND_INTERVALS',
                   current_audio_render='NOT_RUN_RETAINED_IMMUTABLE_PUBLICATIONS',
                   original_artifact_sha256=pin['sha256'],
                   audio_sha256=pin['audio_sha256'],
                   rows=[control_rows[0], products[0], control_rows[1], products[1]])
    require(len(receipt['rows']) == 4, 'Four explicit product/control cases are required.')
    (destination / 'admission.json').write_text(json.dumps(receipt, ensure_ascii=False, indent=2), encoding='utf-8')
    return receipt


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--runtime-archive', type=Path)
    parser.add_argument('--seven-zip', type=Path)
    parser.add_argument('--fixture-archive', type=Path)
    parser.add_argument('--destination', type=Path, required=True)
    parser.add_argument('--report', type=Path, required=True)
    parser.add_argument('--source-commit', required=True)
    args = parser.parse_args(argv)
    report = dict(status='FAIL')
    try:
        require(bool(args.runtime_archive) != bool(args.fixture_archive), 'Select exactly one preparation stage.')
        actual = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True, timeout=10).strip()
        require(actual == args.source_commit, 'The current checkout differs from the requested source.')
        report = (prepare_runtime(args.runtime_archive, args.destination, args.seven_zip)
                  if args.runtime_archive else prepare_fixtures(args.fixture_archive, args.destination, args.source_commit))
    except Exception:
        import traceback
        report['error'] = traceback.format_exc()
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({key: value for key, value in report.items() if key not in ('files', 'rows')}, ensure_ascii=True))
    return 0 if report['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
