"""Explicit document/batch translation CLI on the current remote and local job owners."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import signal
import sys
from threading import Event

from .assistant.models import canonical, local_path
from .assistant.translation import TranslationService, language_approval, translation_approval, terminology_fragments
from .assistant.translation_state import HYMT_NEW_CONTEXT_SCHEMA, HYMT_TERMINOLOGY_SCHEMA
from .assistant.translation_state import rendered_translation
from .assistant.translation_structure import capture_text, capture_library, source_text, structure_hash
from .assistant.validation import decode_state_json
from .audio.jobs import RenderCancelled, check_cancelled, file_identity, regular_file, verified_reader
from .installation_lease import installed_entrypoint


def _json(value):
    print(json.dumps(value, ensure_ascii=True, indent=2))


def _read(path, maximum, *, cancelled=lambda: False):
    check_cancelled(cancelled)
    source = local_path(path)
    info = regular_file(source)
    if not 0 < info.st_size <= maximum:
        raise ValueError('The selected input exceeds its explicit bounded file allowance.')
    check_cancelled(cancelled)
    with verified_reader(source, expected_identity=file_identity(info)) as stream:
        raw = stream.read(info.st_size + 1)
        if len(raw) != info.st_size or stream.read(1):
            raise ValueError('The selected input changed while it was read.')
    check_cancelled(cancelled)
    return raw


def _profile(service, identity):
    value = next((row for row in service.available_profiles() if row.id == identity), None)
    if value is None:
        raise ValueError('Choose an existing connected local or remote translation profile.')
    service._current_profile(value)
    return value


def _document(arguments, service, *, cancelled=lambda: False):
    check_cancelled(cancelled)
    if arguments.input is not None:
        raw = _read(arguments.input, 8 * 1024**2, cancelled=cancelled)
        document = capture_text(raw.decode('utf-8'), title=arguments.title,
                                markdown=arguments.markdown, cancelled=cancelled)
    else:
        from .application import open_existing_library
        regular_file(service.root / 'library.sqlite')
        selections = decode_state_json(_read(arguments.selection, 128 * 1024, cancelled=cancelled))
        check_cancelled(cancelled)
        document = capture_library(open_existing_library(service.root, cancelled=cancelled), selections,
                                   markdown=arguments.markdown, cancelled=cancelled)
    check_cancelled(cancelled)
    return document


def review(service, profile, document, *, source, target, budget_micros, title, rate='', glossary='', background=None, terminology=None):
    if type(budget_micros) is not int or not 0 <= budget_micros <= 10**12:
        raise ValueError('Choose an explicit bounded integer USD reservation.')
    value = source_text(document)
    context = {} if background is None else {'background': background}
    if terminology is not None:
        if background is not None:
            raise ValueError('Review terminology or background separately.')
        context = {'terminology': terminology}
    preview = service.preview(profile, value, source, target, rate_per_million=rate or None,
                              glossary=glossary, structure=document, **context)
    if background is not None and preview.get('background') != background:
        raise ValueError('The selected translator did not review the exact explicit background.')
    if terminology is not None and (preview.get('terminology') != terminology or
            preview.get('terminology_sha256') != sha256(canonical(terminology).encode('utf-8')).hexdigest()):
        raise ValueError('The selected translator did not review the exact terminology inventory.')
    if preview['estimated_cost'] is not None:
        from decimal import Decimal
        if Decimal(preview['estimated_cost']) * 1000000 > budget_micros:
            raise ValueError('The entered estimate exceeds the selected reservation.')
    record = {'schema': 'carr-translation-review/1', 'profile_fingerprint': profile.fingerprint,
              'profile_id': profile.id, 'source': source, 'target': target, 'title': title,
              'source_sha256': preview['source_sha256'], 'structure_sha256': structure_hash(document),
              'budget_micros': budget_micros, 'currency': 'USD', 'rate': rate, 'glossary': glossary,
              'language_catalog_sha256': preview['language_catalog_sha256']}
    if background is not None:
        record.update(schema='carr-translation-review/3',
                      job_schema=HYMT_NEW_CONTEXT_SCHEMA,
                      background_sha256=sha256(background.encode('utf-8')).hexdigest())
    if terminology is not None:
        record.update(schema='carr-translation-review/4', job_schema=HYMT_TERMINOLOGY_SCHEMA,
                      terminology_sha256=preview['terminology_sha256'])
    return {**preview, **record,
            'review_sha256': sha256(canonical(record).encode('utf-8')).hexdigest(),
            'text_transferred': False, 'network_performed': False}


def parser():
    result = ArgumentParser(description=__doc__)
    result.add_argument('--data-dir', required=True, help='Existing local library directory.')
    commands = result.add_subparsers(dest='command', required=True)
    commands.add_parser('profiles')
    languages = commands.add_parser('languages')
    languages.add_argument('--profile', required=True)
    languages.add_argument('--refresh', action='store_true')
    languages.add_argument('--allow-network', action='store_true')
    languages.add_argument('--approve-profile')
    for name in ('preview', 'queue'):
        command = commands.add_parser(name)
        command.add_argument('--profile', required=True)
        choice = command.add_mutually_exclusive_group(required=True)
        choice.add_argument('--input', help='Explicit bounded UTF-8 TXT or Markdown text file.')
        choice.add_argument('--selection', help='JSON array of explicit retained document/chapter selections.')
        command.add_argument('--markdown', action='store_true',
                             help='Preserve tested ATX headings and fenced code; other layout is unqualified.')
        command.add_argument('--source', default='auto')
        command.add_argument('--target', required=True)
        command.add_argument('--budget-micros', type=int, required=True,
                             help='Total approved integer USD micro-units; use 0 for local translation. No provider spending-cap claim.')
        command.add_argument('--title', default='Translation')
        command.add_argument('--rate', default='')
        command.add_argument('--glossary', default='')
        local_review = command.add_mutually_exclusive_group()
        local_review.add_argument('--background-file',
                                  help='Explicit local Hy-MT3 background as a UTF-8 file (1–2048 bytes). Review before queueing.')
        local_review.add_argument('--terminology-file',
                                  help='Reviewed local JSON object: fragments_sha256 and terminology array indexed by fragment.')
        if name == 'preview':
            local_review.add_argument('--list-fragments', action='store_true',
                                      help='List exact local Hy-MT3 fragments and inventory hash without sending text.')
        if name == 'queue':
            command.add_argument('--approve-profile', required=True)
            command.add_argument('--approve-preview', required=True)
            command.add_argument('--approve-transfer', action='store_true',
                                 help='Approve these exact source bytes and local/remote requests for a later explicit run.')
    commands.add_parser('list')
    for name in ('inspect', 'run', 'read', 'export'):
        command = commands.add_parser(name)
        command.add_argument('--job', required=True)
        if name == 'run':
            command.add_argument('--allow-network', action='store_true')
            command.add_argument('--approve-job-sha256', required=True)
        elif name == 'read':
            command.add_argument('--part', choices=('original', 'translation', 'structure', 'background', 'terminology'), default='translation')
        elif name == 'export':
            command.add_argument('--destination', required=True)
    return result


@installed_entrypoint()
def main(argv=None, *, service_factory=TranslationService):
    arguments = parser().parse_args(argv)
    cancelled = Event()
    previous = None
    try:
        try:
            previous = signal.signal(signal.SIGINT, lambda signum, frame: cancelled.set())
        except ValueError:
            pass  # Non-main callers keep their existing signal owner.
        # The service opens its current typed state/profile/ledger. It does not
        # fetch capabilities or send selected text merely because CLI starts.
        check_cancelled(cancelled.is_set)
        service = service_factory(arguments.data_dir)
        check_cancelled(cancelled.is_set)

        def read_result(value):
            # A read-only command has no committed side effect to report after Stop.
            check_cancelled(cancelled.is_set)
            _json(value)

        command = arguments.command
        if command == 'profiles':
            read_result([{'id': p.id, 'name': p.name, 'provider': p.provider, 'endpoint': p.endpoint,
                    'model': p.model, 'fingerprint': p.fingerprint,
                    'credential_configured': bool(p.credential_ref), 'local': p.local} for p in service.available_profiles()])
        elif command == 'languages':
            profile = _profile(service, arguments.profile)
            if arguments.refresh:
                if not arguments.allow_network or arguments.approve_profile != profile.fingerprint:
                    raise PermissionError('Approve this exact profile and network language discovery explicitly.')
                rows = service.refresh_languages(profile, approval=language_approval(profile),
                                                  cancelled=cancelled.is_set)
                _json({'languages': list(rows), 'refreshed': True})
            else:
                rows = service.languages(profile)
                read_result({'languages': list(rows), 'refreshed': False})
        elif command in ('preview', 'queue'):
            profile = _profile(service, arguments.profile)
            document = _document(arguments, service, cancelled=cancelled.is_set)
            check_cancelled(cancelled.is_set)
            context = {}
            if arguments.background_file is not None:
                if not profile.local or profile.credential_ref:
                    raise PermissionError('Explicit background is available only to an approved local translator without credentials.')
                background = _read(arguments.background_file, 2048, cancelled=cancelled.is_set).decode('utf-8')
                context = {'background': background}
            if getattr(arguments, 'list_fragments', False) or arguments.terminology_file is not None:
                if not profile.local or profile.credential_ref or arguments.budget_micros != 0:
                    raise PermissionError('Terminology requires a local credential-free translator and zero budget.')
                fragments = terminology_fragments(profile, source_text(document), structure=document)
                inventory_hash = sha256(canonical(fragments).encode('utf-8')).hexdigest()
                if getattr(arguments, 'list_fragments', False):
                    read_result({'fragments': fragments, 'fragments_sha256': inventory_hash,
                                 'profile_fingerprint': profile.fingerprint,
                                 'text_transferred': False, 'network_performed': False})
                    return 0
                terms = decode_state_json(_read(arguments.terminology_file, 8 * 1024**2,
                                                cancelled=cancelled.is_set))
                if (type(terms) is not dict or set(terms) != {'fragments_sha256', 'terminology'}
                        or terms['fragments_sha256'] != inventory_hash or type(terms['terminology']) is not list):
                    raise ValueError('The terminology file must match the exact reviewed fragment inventory.')
                context = {'terminology': terms['terminology']}
            selected = review(service, profile, document, source=arguments.source, target=arguments.target,
                budget_micros=arguments.budget_micros, title=arguments.title, rate=arguments.rate,
                glossary=arguments.glossary, **context)
            if command == 'preview':
                read_result(selected)
            else:
                check_cancelled(cancelled.is_set)
                if (not arguments.approve_transfer or arguments.approve_profile != profile.fingerprint
                        or arguments.approve_preview != selected['review_sha256']):
                    raise PermissionError('Preview and approve these exact source bytes, structure, profile and budget.')
                value = source_text(document)
                permit = translation_approval(profile, value, arguments.source, arguments.target,
                    arguments.budget_micros, glossary=arguments.glossary, structure=document, **context)
                identity = service.submit(profile, value, arguments.source, arguments.target,
                    approval=permit, title=arguments.title, glossary=arguments.glossary,
                    structure=document, cancelled=cancelled.is_set, **context,
                    expected_language_catalog_sha256=selected['language_catalog_sha256'])
                # Retain the committed ID even if a later inspection fails.
                response = {'status': 'queued', 'id': identity, 'text_transferred': False}
                try:
                    response['job_sha256'] = sha256(canonical(service.jobs.load(identity)).encode('utf-8')).hexdigest()
                except Exception as exc:
                    response.update(status='queued_inspection_pending', warning=str(exc))
                _json(response)
        elif command == 'list':
            read_result(list(service.list()))
        elif command == 'inspect':
            job = service.jobs.load(arguments.job)
            context = ({'background_sha256': sha256(job['background'].encode('utf-8')).hexdigest()}
                       if 'background' in job else {})
            if 'terminology' in job:
                context['terminology_sha256'] = sha256(canonical(job['terminology']).encode('utf-8')).hexdigest()
            read_result({**service._summary(job), **context,
                'job_sha256': sha256(canonical(job).encode('utf-8')).hexdigest(),
                'source_sha256': job['source_sha256'],
                'structure_sha256': None if job.get('structure') is None else structure_hash(job['structure']),
                'profile_fingerprint': job['approval']['profile_fingerprint'],
                'budget_micros': job['approval']['budget_micros']})
        elif command == 'run':
            if not arguments.allow_network:
                raise PermissionError('Explicitly allow the reviewed translation endpoint, including loopback connections.')
            result = service.resume(arguments.job, cancelled=cancelled.is_set,
                expected_job_sha256=arguments.approve_job_sha256)
            _json(result)
            if result['status'] == 'paused':
                return 130
            if result['status'] != 'complete':
                return 2
        elif command == 'read':
            job = service.jobs.load(arguments.job)
            if arguments.part == 'original':
                value = job['source_text']
            elif arguments.part == 'translation':
                value = rendered_translation(job, cancelled=cancelled.is_set)
            elif arguments.part == 'background':
                if 'background' not in job:
                    raise ValueError('This translation has no explicit background.')
                value = job['background']
            elif arguments.part == 'terminology':
                if 'terminology' not in job:
                    raise ValueError('This translation has no explicit terminology.')
                value = job['terminology']
            else:
                value = job.get('structure')
            read_result({'id': job['id'], 'status': job['status'], 'part': arguments.part,
                   'quotation_authority': False, 'value': value})
        elif command == 'export':
            _json(service.export(arguments.job, arguments.destination, cancelled=cancelled.is_set))
        return 0
    except (KeyboardInterrupt, InterruptedError, RenderCancelled):
        _json({'status': 'cancelled', 'message': 'Translation stopped; inspect saved jobs before resuming.'})
        return 130
    except SystemExit:
        raise
    except Exception as exc:
        _json({'status': 'error', 'message': str(exc)})
        return 1
    finally:
        if previous is not None:
            signal.signal(signal.SIGINT, previous)


if __name__ == '__main__':
    raise SystemExit(main())
