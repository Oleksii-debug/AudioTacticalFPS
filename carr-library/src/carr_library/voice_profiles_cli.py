"""Explicit local consent/reference and prepared voice-package operations."""
import argparse
from getpass import getpass
import json
from pathlib import Path
import sys

from .installation_lease import installed_entrypoint
from .audio.voice_operation import committed_voice_result, settled_voice_call


def _package_review(path, *, for_install=False):
    from .audio.jobs import read_json
    from .audio.voice_references import package_identity
    document = read_json(path, limit=262144)
    if not isinstance(document, dict):
        raise ValueError('Choose one explicitly reviewed package identity.')
    if for_install:
        if (document.get('status') != 'PREPARED_PACKAGE_INSPECTED'
                or type(document.get('protected')) is not bool):
            raise ValueError('Choose the saved result of an explicit package inspection.')
        digest = document.get('source_sha256')
        if not isinstance(digest, str) or len(digest) != 64 or any(
                character not in '0123456789abcdef' for character in digest):
            raise ValueError('The inspected source identity is incomplete.')
    package = package_identity(document.get('package', document))
    return dict(document, package=package)


def _consent(path, attested):
    from .audio.jobs import read_json
    if not attested:
        raise ValueError('An explicit current consent attestation is required.')
    document = read_json(path, limit=16384)
    if not isinstance(document, dict):
        raise ValueError('Consent must be one explicit JSON object.')
    document = dict(document)
    document['attested'] = True
    return document


def _secret(*, confirm=False):
    first = getpass('Protected voice-package passphrase: ')
    if not first:
        raise ValueError('A nonempty passphrase is required.')
    if confirm and getpass('Confirm protected voice-package passphrase: ') != first:
        raise ValueError('The passphrases differ.')
    return first


def _result(value):
    return value.to_dict() if callable(getattr(value, 'to_dict', None)) else value


def _parser():
    parser = argparse.ArgumentParser(
        description='Resonance voice references, recorded consent and prepared-package maintenance')
    parser.add_argument('--data-dir', type=Path, required=True,
                        help='Explicit existing local library directory')
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('list')
    for command in ('get', 'review', 'preview'):
        selected = commands.add_parser(command)
        selected.add_argument('reference_id')
        if command in {'preview', 'review'}:
            selected.add_argument('--reference-sha256', required=True)
        if command == 'review':
            selected.add_argument('--threshold-dbfs', type=float, required=True)
            selected.add_argument('--minimum-seconds', type=float, required=True)

    for command in ('prepare-import', 'prepare-recording'):
        prepare = commands.add_parser(command)
        prepare.add_argument('source', type=Path if command == 'prepare-import' else str)
        prepare.add_argument('--name', required=True)
        prepare.add_argument('--consent', type=Path, required=True,
                             help='Explicit speaker/authority/uses/UTC consent record')
        prepare.add_argument('--attest', action='store_true', required=True,
                             help='Affirm the selected grant for this reference; not a legal verification')
        prepare.add_argument('--threshold-dbfs', type=float, required=True,
                             help='Explicit silence measurement threshold, not a quality verdict')
        prepare.add_argument('--minimum-seconds', type=float, required=True)

    renew = commands.add_parser('renew-consent')
    renew.add_argument('reference_id')
    renew.add_argument('--reference-sha256', required=True)
    renew.add_argument('--consent', type=Path, required=True)
    renew.add_argument('--attest', action='store_true', required=True)

    for command in ('request-revocation', 'delete-reference'):
        selected = commands.add_parser(command)
        selected.add_argument('reference_id')
        selected.add_argument('--reference-sha256', required=True)
        if command == 'request-revocation':
            selected.add_argument('--reason', required=True)
        else:
            selected.add_argument('--approve-delete', action='store_true', required=True,
                                  help='Delete only the owned local reference after completed revocation')

    inspect = commands.add_parser('inspect-package')
    inspect.add_argument('--profile', required=True)
    inspect.add_argument('source', type=Path)
    inspect.add_argument('--protected', action='store_true',
                         help='Read a protected transfer; the secret is requested privately')
    inspect.add_argument('--source-sha256')

    for command in ('list-packages', 'review-runtime'):
        selected = commands.add_parser(command)
        selected.add_argument('--profile', required=True)

    for command in ('install-package', 'activate-package', 'deactivate-package',
                    'delete-package', 'export-package'):
        selected = commands.add_parser(command)
        selected.add_argument('--profile', required=True)
        selected.add_argument('--reference', required=True)
        selected.add_argument('--reference-sha256', required=True)
        selected.add_argument('--package-review', type=Path, required=True,
                              help='Saved inspect-package JSON or one exact installed package identity; rechecked before use')
        if command == 'install-package':
            selected.add_argument('source', type=Path)
        if command == 'export-package':
            selected.add_argument('destination', type=Path)
        if command == 'delete-package':
            selected.add_argument('--approve-delete', action='store_true', required=True,
                                  help='Delete the selected owner package and its retained versions')

    readmit = commands.add_parser('readmit-runtime')
    readmit.add_argument('--profile', required=True)
    readmit.add_argument('--review', type=Path, required=True,
                         help='Saved complete review-runtime result')
    readmit.add_argument('--name', required=True)
    readmit.add_argument('--approve', action='store_true', required=True,
                         help='Approve this exact full inventory and manifest proposal')
    return parser


@installed_entrypoint
def main(argv=None, *, trust_controller=None):
    args = _parser().parse_args(argv)
    try:
        from .audio.jobs import read_json
        from .native_runtime import activate_bundled_runtime
        native = activate_bundled_runtime()
        result = None
        try:
            def operation():
                from .audio.voice_references import VoiceReferenceService
                from .audio.voice_package_maintenance import VoicePackageService
                references = VoiceReferenceService(args.data_dir)
                packages = VoicePackageService(args.data_dir)
                operation = args.command
                if operation == 'list':
                    result = references.list()
                elif operation == 'get':
                    result = references.get(args.reference_id, verify_audio=True)
                elif operation == 'review':
                    result = references.review(args.reference_id,
                        expected_sha256=args.reference_sha256,
                        threshold_dbfs=args.threshold_dbfs, minimum_seconds=args.minimum_seconds)
                elif operation == 'preview':
                    result = references.preview(args.reference_id,
                        expected_sha256=args.reference_sha256, cancelled=lambda: False)
                elif operation in {'prepare-import', 'prepare-recording'}:
                    consent = _consent(args.consent, args.attest)
                    method = (references.prepare_import if operation == 'prepare-import'
                              else references.prepare_recording)
                    result = method(args.source, name=args.name, consent=consent,
                        threshold_dbfs=args.threshold_dbfs, minimum_seconds=args.minimum_seconds)
                elif operation == 'renew-consent':
                    result = references.renew_consent(args.reference_id,
                        expected_sha256=args.reference_sha256,
                        consent=_consent(args.consent, args.attest))
                elif operation == 'request-revocation':
                    result = references.request_revocation(args.reference_id,
                        expected_sha256=args.reference_sha256, reason=args.reason)
                elif operation == 'delete-reference':
                    result = references.delete_reference(args.reference_id,
                        expected_sha256=args.reference_sha256, cancelled=lambda: False)
                elif operation == 'inspect-package':
                    result = packages.inspect(args.profile, args.source,
                        passphrase=_secret() if args.protected else None,
                        expected_source_sha256=args.source_sha256)
                elif operation == 'list-packages':
                    result = packages.list(args.profile)
                elif operation == 'review-runtime':
                    result = packages.review(args.profile)
                elif operation == 'readmit-runtime':
                    from .audio.model_manifest import MAX_MODEL_MANIFEST_BYTES
                    review = read_json(args.review, limit=MAX_MODEL_MANIFEST_BYTES + 65536)
                    if not isinstance(review, dict):
                        raise ValueError('A complete reviewed runtime proposal is required.')
                    result = packages.readmit(args.profile,
                        expected_inventory_sha256=review['inventory_sha256'],
                        expected_manifest_sha256=review['proposed_manifest_sha256'],
                        name=args.name)
                else:
                    review = _package_review(args.package_review, for_install=operation == 'install-package')
                    package = review['package']
                    common = dict(expected_reference_sha256=args.reference_sha256,
                                  package=package)
                    if operation == 'install-package':
                        result = packages.install(args.profile, args.reference,
                            source=args.source, expected_source_sha256=review['source_sha256'],
                            passphrase=_secret() if review.get('protected') is True else None,
                            **common)
                    elif operation == 'activate-package':
                        result = packages.activate(args.profile, args.reference, **common)
                    elif operation == 'deactivate-package':
                        result = packages.deactivate(args.profile, args.reference, **common)
                    elif operation == 'delete-package':
                        result = packages.delete(args.profile, args.reference, **common)
                    elif operation == 'export-package':
                        result = packages.export(args.profile, args.reference,
                            destination=args.destination, passphrase=_secret(confirm=True), **common)
                    else:
                        raise ValueError('Unsupported voice-profile operation.')
                return result
            result = settled_voice_call(operation)
        finally:
            if native is not None:
                try:
                    settled_voice_call(native.close)
                except BaseException as cleanup_error:
                    # A normal mutation may already be durable when a later
                    # runtime-scope close fails. Preserve that proved receipt.
                    if args.command in {'prepare-import', 'prepare-recording', 'renew-consent',
                            'request-revocation', 'delete-reference', 'install-package',
                            'activate-package', 'deactivate-package', 'delete-package',
                            'export-package', 'readmit-runtime'}:
                        observed = _result(result)
                        if isinstance(observed, dict):
                            cleanup_error.committed_result = observed
                    raise
        print(json.dumps(_result(result), ensure_ascii=False,
                         indent=None if args.command == 'review-runtime' else 2,
                         separators=(',', ':') if args.command == 'review-runtime' else None,
                         allow_nan=False))
        return 0
    except (KeyboardInterrupt, InterruptedError, EOFError, SystemExit) as exc:
        committed = committed_voice_result(exc)
        if committed is not None:
            print(json.dumps({'status': 'REVIEW_REQUIRED', 'committed_result': committed},
                             ensure_ascii=False, indent=2, allow_nan=False))
        print('Resonance voice profiles: operation cancelled; review retained state before retry.',
              file=sys.stderr)
        return 130
    except (ValueError, TypeError, OSError, RuntimeError, KeyError, LookupError) as exc:
        committed = committed_voice_result(exc)
        if committed is not None:
            print(json.dumps({'status': 'REVIEW_REQUIRED', 'committed_result': committed},
                             ensure_ascii=False, indent=2, allow_nan=False))
        print('Resonance voice profiles: request could not complete; review the selected library, '
              'reference, consent and runtime state.', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
