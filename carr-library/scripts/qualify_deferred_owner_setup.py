"""Exercise the transferred online setup, then the ordinary installed desktop.

Uses the existing owned-process controller, source/installed verifier and native
desktop probes. Only the exact newly built archive and synthetic libraries are
used. The local installation and its downloaded dependencies are never uploaded.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib
import importlib.util
import json
import os
from pathlib import Path, PurePosixPath
import subprocess
import sys
import time
import zipfile

PROJECT = Path(__file__).resolve().parents[1]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def qualify(args):
    support = load('existing_owner_setup_probe', PROJECT / 'scripts/qualify_owner_setup_cmd.py')
    require = support.require
    require(sys.platform == 'win32', 'This qualification requires actual Windows.')
    commit = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=PROJECT, text=True).strip()
    require(commit == args.source_commit, 'The checkout does not match the requested source.')
    tree = subprocess.check_output(['git', 'rev-parse', 'HEAD^{tree}'], cwd=PROJECT, text=True).strip()
    delivery = json.loads((args.delivery / 'bootstrap-delivery.json').read_text(encoding='utf-8'))
    require(delivery['source_commit'] == commit and delivery['source_tree'] == tree,
            'The bootstrap belongs to a different source.')
    archive_path = args.delivery / delivery['archive']['path']
    with archive_path.open('rb') as stream:
        archive_hash = hashlib.file_digest(stream, 'sha256').hexdigest()
    require(archive_hash == delivery['archive']['sha256'], 'The transfer archive digest differs.')
    require(not args.work.exists() and not args.evidence.exists(), 'Use fresh qualification directories.')
    args.work.mkdir(parents=True)
    args.evidence.mkdir(parents=True)
    report = dict(schema=1, status='FAIL', source_commit=commit,
                  source_tree=delivery['source_tree'], archive_sha256=archive_hash,
                  physical_keyboard='NOT_RUN', manual_nvda='NOT_RUN',
                  model_quality='NOT_RUN', whole_product_acceptance='NOT_CLAIMED')
    deadline = time.monotonic() + 2400
    owner = importlib.import_module('carr_library.audio.capture_process')
    output = None
    try:
        extracted = args.work / 'Extracted Україна'
        extracted.mkdir()
        with zipfile.ZipFile(archive_path) as archive:
            names = archive.namelist()
            require(len(names) == len(set(names)), 'The transfer contains repeated paths.')
            require(all(name.startswith('Universal-Research-Library/')
                        and not PurePosixPath(name).is_absolute()
                        and '..' not in PurePosixPath(name).parts
                        and '\\' not in name and ':' not in name for name in names),
                    'The generated transfer contains a nonportable path.')
            require(archive.testzip() is None, 'The transferred archive failed CRC verification.')
            archive.extractall(extracted)
        root = extracted / 'Universal-Research-Library'
        setup = load('transferred_deferred_setup', root / 'setup_deferred_install.py')
        plan = setup.admit(root)
        require(plan['data']['source_commit'] == commit and plan['data']['source_tree'] == tree,
                'The transferred source differs.')
        output = args.work / 'Installed Україна'
        cmd = str(Path(os.environ['SystemRoot']) / 'System32/cmd.exe')
        command = [cmd, '/d', '/c', '.\\SetupOnThisPC.cmd', '--output', str(output)]
        # CMD opens the retained input file explicitly: inherited stdin reached
        # EOF in the original Windows run despite correct retained NO/YES bytes.
        # Decline the actual shipped consent prompt first; no output is allowed.
        report['decline'] = support.run_owned(
            [*command, '<', str(args.evidence / 'declined-setup.stdin')],
            root, args.evidence, 'declined-setup', 120, deadline, owner,
            input_bytes=b'NO\r\n\r\n')
        declined_text = (args.evidence / 'declined-setup.stdout.log').read_text(encoding='utf-8-sig')
        require('Скасовано. Наявні файли збережено.' in declined_text,
                'The ordinary setup did not read and reject the explicit NO response.')
        require(not output.exists(), 'Declining setup created an installation directory.')
        setup.admit(root)
        # One explicit YES authorizes these disclosed, pinned local downloads.
        report['setup'] = support.run_owned(
            [*command, '<', str(args.evidence / 'accepted-setup.stdin')],
            root, args.evidence, 'accepted-setup', 2100, deadline, owner,
            input_bytes=b'YES\r\n\r\n')
        bootstrap_receipt = json.loads((output / 'owner-bootstrap-receipt.json').read_text(encoding='utf-8'))
        install_receipt = json.loads((output / 'installed/local-install-receipt.json').read_text(encoding='utf-8'))
        require(bootstrap_receipt['status'] == 'PASS' and install_receipt['status'] == 'PASS'
                and bootstrap_receipt['source_commit'] == commit
                and bootstrap_receipt['source_tree'] == tree,
                'The actual owner-local installation did not complete.')
        require(install_receipt['source_commit'] == commit
                and install_receipt['source_tree'] == tree
                and install_receipt['installation'] == 'PASS' and install_receipt['audio'] == 'PASS',
                'The installed source or requested audio runtime did not qualify.')
        bundle = output / 'installed/bundle'
        installed_python = bundle / '.venv/Scripts/python.exe'
        require((bundle / 'ResearchLibrary.exe').is_file(), 'The real desktop launcher is absent.')
        commands = (
            ('pip-check', ['-m', 'pip', 'check']),
            ('native-checks', ['-m', 'carr_library.native_checks', '--bundle-root', str(bundle)]),
            ('self-test', ['-m', 'carr_library', '--self-test']),
            ('launchers', [str(PROJECT / 'scripts/windows_installer_launchers_smoke.py'),
                           '--bundle', str(bundle)]),
            ('desktop', [str(PROJECT / 'scripts/windows_installed_desktop_smoke.py'),
                         '--bundle', str(bundle), '--source-commit', commit,
                         '--report', str(args.evidence / 'installed-desktop.json')]),
        )
        report['installed_checks'] = {}
        for name, arguments in commands:
            report['installed_checks'][name] = support.run_owned(
                [str(installed_python), '-I', '-B', *arguments], PROJECT,
                args.evidence, name, 180, deadline, owner)
        verifier = load('original_bundle_verifier', PROJECT / 'packaging/install_windows.py')
        verifier.verify(bundle)
        setup.admit(root)
        with archive_path.open('rb') as stream:
            require(hashlib.file_digest(stream, 'sha256').hexdigest() == archive_hash,
                    'The transferred archive changed during qualification.')
        report.update(status='PASS', source_transfer_unchanged=True,
                      installed_launcher='ResearchLibrary.exe',
                      deferred_dependency_count=len(setup.DEPENDENCIES),
                      local_audio_runtime='PASS', bootstrap_consent='DECLINE_AND_YES_PASSED')
    except BaseException as error:
        report['error'] = support.error_details(error)
        raise
    finally:
        # Preserve only bounded synthetic setup text, including the failing
        # child stage. Never upload the prepared or installed native trees.
        if output is not None:
            sources = {
                'bootstrap-receipt.json': output / 'owner-bootstrap-receipt.json',
                'installed-receipt.json': output / 'installed/local-install-receipt.json',
                'owner-local-install.log': output / '.setup/owner-local-install.log',
            }
            for name in ('helper-venv', 'helper-pip', 'helper-wheel-install', 'native-prepare',
                         'native-attach', 'offline-install', 'local-audio'):
                sources['install-' + name + '.log'] = output / 'installed/.setup' / (name + '.log')
            report['retained_setup_text'] = {}
            for name, source in sources.items():
                if not os.path.lexists(source):
                    continue
                try:
                    limit = 16 * 1024 * 1024
                    expected = support.digest(source, limit)
                    with source.open('rb') as stream:
                        raw = stream.read(limit + 1)
                    require(len(raw) == expected['bytes']
                            and hashlib.sha256(raw).hexdigest() == expected['sha256'],
                            'A primary setup log changed while being retained.')
                    target = args.evidence / name
                    target.write_bytes(raw)
                    require(support.digest(target, limit) == expected,
                            'A retained setup log differs from its original.')
                    report['retained_setup_text'][name] = expected
                except Exception as error:
                    report.setdefault('diagnostic_retention_errors', []).append(
                        dict(name=name, **support.error_details(error)))
        support.write_json(args.evidence / 'qualification.json', report)
    print(json.dumps(report, ensure_ascii=False, sort_keys=True))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('delivery', 'work', 'evidence'):
        parser.add_argument('--' + name, required=True, type=Path)
    parser.add_argument('--source-commit', required=True)
    qualify(parser.parse_args(argv))


if __name__ == '__main__':
    main()
