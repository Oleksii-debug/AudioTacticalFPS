"""Qualify the shipped translation setup and complete installed model path.

This Windows-only caller runs the actual sealed CMD helper once, then the
original full application probe under the installed interpreter and separately
applied OS egress rules. The model data must already carry an independent review.
"""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

from carr_library.assistant import translation_setup
from carr_library.assistant.translation_runtime import validate_runtime
from carr_library.audio.capture_process import start_owned_process, stop_owned_process
from carr_library.audio.model_manifest import LocalModelManifest
from carr_library.runtime_settings import EngineProfileStore

HERE = Path(__file__).resolve().parent


def require(value, message):
    if not value:
        raise RuntimeError(message)


def write(path, value):
    with path.open('x', encoding='utf-8') as stream:
        json.dump(value, stream, ensure_ascii=False, sort_keys=True, indent=2)
        stream.write('\n')


def installed(bundle, commit):
    require(sys.platform == 'win32', 'This qualification requires real Windows.')
    bundle = bundle.resolve(strict=True)
    environment = Path(sys.prefix).resolve(strict=True)
    module = Path(translation_setup.__file__).resolve(strict=True)
    require(environment == bundle / '.venv' and module.is_relative_to(environment)
            and 'site-packages' in module.parts, 'Run from the installed first-party interpreter.')
    manifest = json.loads((bundle / 'bundle-manifest.json').read_text(encoding='utf-8'))
    require(manifest.get('source_commit') == commit, 'The installed source is not the selected candidate.')
    require(translation_setup.available(), 'The installed bundle has no reviewed translation data.')
    return bundle


def prepare(bundle, library, report, commit):
    bundle = installed(bundle, commit)
    library = library.absolute()
    require(not library.exists(), 'Use a new private qualification library.')
    library.mkdir(parents=True)
    reviewed = translation_setup.review(library)
    current, helper, snapshot, _ = translation_setup._capture(library, reviewed.output, lambda: False)
    require(current == reviewed, 'The installed setup review changed.')
    require(not EngineProfileStore(library).snapshot().profiles, 'Qualification registry is not empty.')
    command = Path(os.environ['SystemRoot']) / 'System32/cmd.exe'
    log = report.with_suffix('.log')
    require(not report.exists() and not log.exists(), 'Preserve previous setup evidence.')
    process = None
    with tempfile.TemporaryDirectory(prefix='res09-owner-input-') as temporary:
        input_path = Path(temporary) / 'consent.txt'
        with input_path.open('xb') as writer:
            writer.write(b'YES\r\n\r\n')
        with input_path.open('rb') as incoming, log.open('xb') as output:
            environment = dict(os.environ)
            for name in tuple(environment):
                if name.upper() == 'HIP_PATH' or name.upper().startswith(('PYTHON', 'LD_', 'DYLD_')):
                    environment.pop(name)
            try:
                process = start_owned_process([str(command), '/d', '/c', '.\\SetupLocalTranslation.cmd',
                    '--output', str(reviewed.output), '--library', str(library)],
                    cwd=bundle, env=environment, stdin_file=incoming, stdout=output, stderr=output)
                deadline = time.monotonic() + 1800
                while process.poll() is None:
                    require(os.fstat(output.fileno()).st_size <= 16 * 1024**2, 'Setup log exceeds its allowance.')
                    if time.monotonic() >= deadline:
                        raise TimeoutError('Installed translation setup exceeded its execution allowance.')
                    time.sleep(.1)
                require(process.returncode == 0, 'The shipped translation setup failed; retain its log.')
            finally:
                if process is not None:
                    stop_owned_process(process)
    helper._same_bundle(snapshot)
    registrations = EngineProfileStore(library).snapshot().profiles
    require(len(registrations) == 1, 'The actual CMD did not register exactly one translation runtime.')
    registration = registrations[0]
    path = reviewed.output / 'opus-manifest.json'
    require(Path(registration.manifest_path) == path, 'The actual setup registered another runtime.')
    manifest = LocalModelManifest.load(path, engine='opus-mt',
                                       expected_sha256=registration.manifest_sha256)
    inventory = manifest.verify(require_complete=True, require_unlinked=True)
    runtime = validate_runtime(manifest)
    for pair, files in reviewed.inputs.items():
        for name, record in files.items():
            require(dict(manifest.files).get('opus/models/' + pair + '/' + name) == record['sha256'],
                    'The prepared model differs from the reviewed bundle.')
    value = dict(schema='res09-installed-translation-setup/1', status='PREPARED_REGISTERED',
        source_commit=commit, bundle=str(bundle), library=str(library), manifest=str(path),
        manifest_sha256=manifest.manifest_sha256, interpreter=str(runtime.interpreter),
        registration_id=registration.id, setup='actual SetupLocalTranslation.cmd with explicit YES',
        bundle_sha256=reviewed.bundle_sha256, helper_sha256=reviewed.helper_sha256,
        runtime_inventory=inventory, model_quality='BOUND_TO_RETAINED_INDEPENDENT_REVIEW',
        installed_inference='NOT_RUN', nvda='NOT_RUN')
    write(report, value)
    return value


def _sections(payload):
    return [[(row['kind'], row.get('level'), row['text'], row['translated'])
             for row in document['sections']] for document in payload['documents']]


def probe(bundle, preparation, output, commit):
    bundle = installed(bundle, commit)
    prepared = json.loads(preparation.read_text(encoding='utf-8'))
    require(prepared.get('status') == 'PREPARED_REGISTERED' and prepared.get('source_commit') == commit
            and prepared.get('bundle') == str(bundle), 'Choose the exact installed preparation receipt.')
    manifest = LocalModelManifest.load(prepared['manifest'], engine='opus-mt',
                                       expected_sha256=prepared['manifest_sha256'])
    before = manifest.verify(require_complete=True, require_unlinked=True)
    validate_runtime(manifest)
    spec = importlib.util.spec_from_file_location('res09_installed_owned_probe',
                                                 HERE / 'res09_local_runtime_probe.py')
    application_probe = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(application_probe)
    result = application_probe.run('http://127.0.0.1:' + str(manifest.settings['port']),
        'installed-opus-mt-reviewed-cpu-int8', output, quality_review=True,
        model_manifest=manifest.path)
    require(result['status'] == 'APPLICATION_PATH_PASS', 'The full owned application path failed.')
    reference = bundle / translation_setup.EVIDENCE
    exact = {}
    for pair in ('en-uk', 'uk-en'):
        expected = json.loads((reference / 'probe' / pair / 'structured-translation.json').read_text(encoding='utf-8'))
        actual_path = output / pair / 'structured-translation.json'
        actual = json.loads(actual_path.read_text(encoding='utf-8'))
        require(_sections(actual) == _sections(expected),
                'Installed CPU output differs from the independently reviewed complete fixture: ' + pair)
        exact[pair] = dict(reference_sha256=hashlib.sha256(
            (reference / 'probe' / pair / 'structured-translation.json').read_bytes()).hexdigest(),
            installed_sha256=hashlib.sha256(actual_path.read_bytes()).hexdigest(),
            all_case_note_and_long_document_sections_equal=True)
    after = LocalModelManifest.load(prepared['manifest'], engine='opus-mt',
        expected_sha256=prepared['manifest_sha256']).verify(require_complete=True, require_unlinked=True)
    require(before == after == prepared['runtime_inventory'], 'Installed runtime changed during inference.')
    receipt = dict(schema='res09-installed-owned-translation/1', status='PASS', source_commit=commit,
        manifest=prepared['manifest'], manifest_sha256=prepared['manifest_sha256'],
        actual_model_inference='PASS', complete_frozen_derivative_match=exact,
        quality_receipt_sha256=hashlib.sha256((reference / 'quality-review.json').read_bytes()).hexdigest(),
        linguistic_quality='INHERITED_ONLY_FROM_EXACT_REVIEWED_DERIVATIVES',
        os_egress='REQUIRES_SEPARATE_ACTIVE_FIREWALL_RECORD', nvda='NOT_RUN')
    write(output / 'installed-translation.json', receipt)
    return receipt


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='operation', required=True)
    prepare_parser = commands.add_parser('prepare')
    for name in ('bundle', 'library', 'report'):
        prepare_parser.add_argument('--' + name, required=True, type=Path)
    prepare_parser.add_argument('--source-commit', required=True)
    probe_parser = commands.add_parser('probe')
    for name in ('bundle', 'preparation', 'output'):
        probe_parser.add_argument('--' + name, required=True, type=Path)
    probe_parser.add_argument('--source-commit', required=True)
    args = parser.parse_args(argv)
    result = (prepare(args.bundle, args.library, args.report, args.source_commit)
              if args.operation == 'prepare' else
              probe(args.bundle, args.preparation, args.output, args.source_commit))
    print(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
