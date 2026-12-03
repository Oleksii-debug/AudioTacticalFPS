"""Read the actual per-user Start-menu link after a fresh Windows installation.

The probe does not create, save or repair a shortcut. It checks the exact newly
published bytes recorded by setup and uses WScript.Shell to read the link's
native target, working directory and arguments before publishing its evidence.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile


HERE = Path(__file__).absolute().parent
LINK_HEADER = b'\x4c\0\0\0' + bytes.fromhex('0114020000000000c000000000000046')


def require(condition, message):
    if not condition:
        raise ValueError(message)


def verifier_module():
    path = HERE.parent / 'packaging/install_windows.py'
    spec = importlib.util.spec_from_file_location('resonance_shortcut_verifier', path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


def directory(path, verifier):
    require(path.is_absolute() and '..' not in path.parts
            and not path.drive.startswith('\\\\'), 'Use an absolute local shortcut path.')
    for parent in (path, *path.parents):
        verifier._plain(parent, directory=True)


def link_bytes(path, verifier):
    directory(path.parent, verifier)
    raw = verifier._read_metadata(path.parent, path, 1024 * 1024)
    require(len(raw) >= 76 and raw[:20] == LINK_HEADER,
            'The installed shortcut is not a complete Windows Shell Link.')
    return raw


def _same_path(actual, expected):
    return (type(actual) is str and Path(actual).is_absolute()
            and os.path.normcase(str(Path(actual).absolute()))
                == os.path.normcase(str(expected.absolute())))


def admit_readback(record, installed):
    require(type(record) is dict
            and set(record) == {'target', 'working_directory', 'arguments', 'window_style'},
            'The native shortcut read-back has an unexpected shape.')
    require(_same_path(record['target'], installed / 'ResearchLibrary.exe'),
            'The Start-menu shortcut does not target this exact native launcher.')
    require(_same_path(record['working_directory'], installed),
            'The Start-menu shortcut has another working directory.')
    require(record['arguments'] == '' and type(record['arguments']) is str,
            'The Start-menu shortcut contains unexpected arguments.')
    require(type(record['window_style']) is int and record['window_style'] == 1,
            'The Start-menu shortcut does not open a normal application window.')
    return record


def native_readback(path, installed):
    windows = os.environ.get('SystemRoot')
    require(windows is not None and Path(windows).is_absolute(),
            'Windows did not provide its system directory.')
    executable = Path(windows) / 'System32/WindowsPowerShell/v1.0/powershell.exe'
    quote = lambda value: "'" + str(value).replace("'", "''") + "'"
    script = ("$ErrorActionPreference='Stop'; "
              "$env:PSModulePath=[IO.Path]::Combine($PSHOME,'Modules'); "
              "[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false); "
              "$s=(New-Object -ComObject WScript.Shell).CreateShortcut(" + quote(path) + "); "
              "@{target=$s.TargetPath;working_directory=$s.WorkingDirectory;"
              "arguments=$s.Arguments;window_style=[int]$s.WindowStyle}|ConvertTo-Json -Compress")
    command = [str(executable), '-NoLogo', '-NoProfile', '-NonInteractive',
               '-EncodedCommand', base64.b64encode(script.encode('utf-16-le')).decode('ascii')]
    result = subprocess.run(command, cwd=installed, stdin=subprocess.DEVNULL,
                            capture_output=True, timeout=30, check=False)
    require(result.returncode == 0,
            'Windows could not read the shortcut: ' + result.stderr[:8192].decode('utf-8', 'replace'))
    require(len(result.stdout) <= 1024 * 1024, 'The native shortcut read-back exceeds its limit.')
    return json.loads(result.stdout.decode('utf-8-sig'))


def write_report(path, value, verifier):
    directory(path.parent, verifier)
    descriptor, name = tempfile.mkstemp(prefix='.shortcut-evidence-', dir=path.parent)
    temporary = Path(name)
    try:
        with os.fdopen(descriptor, 'wb') as stream:
            stream.write((json.dumps(value, ensure_ascii=False, indent=2) + '\n').encode('utf-8'))
            stream.flush()
            os.fsync(stream.fileno())
        if os.name == 'nt':
            os.rename(temporary, path)
        else:
            os.link(temporary, path)
            temporary.unlink()
    finally:
        temporary.unlink(missing_ok=True)


def probe(setup_report, report):
    require(sys.platform == 'win32', 'This probe requires actual Windows shortcut services.')
    verifier = verifier_module()
    setup_report, report = Path(setup_report).absolute(), Path(report).absolute()
    directory(setup_report.parent, verifier)
    original_setup = verifier._read_metadata(setup_report.parent, setup_report, 65536)
    setup = verifier._decode_metadata(original_setup)
    require(type(setup) is dict and type(setup.get('schema')) is int and setup['schema'] == 1
            and setup.get('status') == 'PASS' and setup.get('shortcut_status') == 'PASS'
            and setup.get('shortcut_created') is True
            and type(setup.get('source_commit')) is str
            and re.fullmatch('[0-9a-f]{40}', setup['source_commit'])
            and type(setup.get('installed_root')) is str
            and type(setup.get('shortcut')) is str
            and type(setup.get('derived_manifest_sha256')) is str
            and re.fullmatch('[0-9a-f]{64}', setup['derived_manifest_sha256'])
            and setup.get('native_preparation') == 'PASS' and setup.get('offline_install') == 'PASS',
            'A fresh successful setup receipt with a newly created shortcut is required.')
    installed, shortcut = Path(setup['installed_root']), Path(setup['shortcut'])
    directory(installed, verifier)
    require(shortcut.is_absolute(), 'The setup shortcut path is not absolute.')
    appdata = os.environ.get('APPDATA')
    require(appdata is not None and Path(appdata).is_absolute(),
            'Windows did not provide its per-user Start menu.')
    programs = Path(appdata) / 'Microsoft/Windows/Start Menu/Programs'
    directory(programs, verifier)
    require(shortcut.parent == programs and shortcut.suffix.lower() == '.lnk'
            and shortcut.name.startswith('Резонанс — Resonance (' + setup['source_commit'][:12] + ')'),
            'The setup shortcut is not in this user Start menu under its versioned product name.')
    require(not report.is_relative_to(installed) and not report.is_relative_to(programs)
            and not os.path.lexists(report), 'Use a new evidence file outside the program and Start menu.')
    manifest_raw = verifier._read_metadata(installed, installed / 'bundle-manifest.json',
                                           verifier.MAX_MANIFEST,
                                           expected=setup.get('derived_manifest_sha256'))
    manifest = verifier._manifest(installed, manifest_raw)
    require(manifest.get('source_commit') == setup['source_commit']
            and manifest.get('bundled_launcher') is True
            and manifest.get('bundled_native_runtime') is True
            and 'ResearchLibrary.exe' in manifest['files'],
            'The shortcut must name the exact installed first-party launcher profile.')
    verifier.verify(installed, manifest_bytes=manifest_raw)
    require(verifier._file_info(installed, installed / '.venv/.installation-complete').st_size == 0,
            'The installed program has no valid completion marker.')
    verifier._file_info(installed, installed / '.venv/Scripts/python.exe')
    raw = link_bytes(shortcut, verifier)
    require(type(setup.get('shortcut_bytes')) is int and setup['shortcut_bytes'] == len(raw)
            and setup.get('shortcut_sha256') == hashlib.sha256(raw).hexdigest(),
            'The shortcut differs from the fresh bytes recorded by setup.')
    readback = admit_readback(native_readback(shortcut, installed), installed)
    require(link_bytes(shortcut, verifier) == raw,
            'The shortcut changed during the native read-back.')
    require(verifier._read_metadata(setup_report.parent, setup_report, 65536) == original_setup,
            'The setup receipt changed during the shortcut probe.')
    verifier.verify(installed, manifest_bytes=manifest_raw)
    result = dict(schema=1, status='PASS', source_commit=setup['source_commit'],
                  installed_root=str(installed), shortcut_path=str(shortcut),
                  target=readback['target'], working_directory=readback['working_directory'],
                  arguments=readback['arguments'], window_style=readback['window_style'],
                  shortcut_sha256=hashlib.sha256(raw).hexdigest(), shortcut_bytes=len(raw),
                  setup_report_sha256=hashlib.sha256(original_setup).hexdigest(),
                  wscript_readback='PASS', new_link_file=True,
                  scope='Actual Windows Start-menu shortcut byte identity and native Shell Link read-back')
    write_report(report, result, verifier)
    print(json.dumps(result, ensure_ascii=False))
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--setup-report', required=True, type=Path)
    parser.add_argument('--report', required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        probe(args.setup_report, args.report)
        return 0
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print('Start-menu shortcut qualification failed: ' + str(error), file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
