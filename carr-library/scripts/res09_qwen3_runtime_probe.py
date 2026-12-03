"""Actual Qwen3 application path: unchanged corpus plus the same fixed holdout.

Only public synthetic source text is transmitted. References and review hints
stay in evidence. Model identity is supplied by the separate owning controller,
never inferred from an HTTP response or a friendly profile label.
"""
from __future__ import annotations

import argparse
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from time import monotonic

import res09_qwen3_assets as models
import res09_quality_cases as quality
from res09_local_runtime_probe import (
    NoCredentials, origin, require, verify_receipts,
    verify_structured_document, verify_wire_responses)
from res09_qwen_runtime_probe import bind_source

HOLDOUT_SHA256 = '01a3f05ece4111748d415671d7de7492c34fab8778289fca3248d56fa09c1ea6'


def save(path, value):
    with Path(path).open('x', encoding='utf-8') as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write('\n')


def holdout(path):
    with Path(path).open('rb') as stream:
        raw = stream.read(16385)
    if len(raw) > 16384 or models.digest(raw) != HOLDOUT_SHA256:
        raise ValueError('The byte-identical previously frozen holdout changed.')
    value = models.decode(raw)
    if (value.get('schema') != 'res09-hplt-independent-holdout/1'
            or value.get('status') != 'FROZEN_BEFORE_HPLT_INFERENCE'
            or [row.get('id') for row in value.get('cases', [])] !=
                ['H' + str(n).zfill(3) for n in range(1, 9)]):
        raise ValueError('The independent holdout inventory changed.')
    return value['cases']


class ObservedTransport:
    def __init__(self, transport, profile, folder):
        self.transport, self.profile, self.folder = transport, profile, folder
        self.calls, self.posts, self.translation_responses, self.observations = [], [], [], []
        self.direction = None

    def get(self, profile, route, headers, **options):
        require(profile == self.profile and profile.local and not headers
                and route == '/v1/models', 'Unexpected Qwen3 discovery request.')
        index = len(self.calls) + 1
        row = {'method': 'GET', 'route': route}
        self.calls.append(row)
        raw = self.transport.get(profile, route, headers, **options)
        (self.folder / ('http-' + str(index) + '.response.json')).write_bytes(raw)
        row['response_sha256'] = models.digest(raw)
        return raw

    def post(self, profile, route, payload, headers, **options):
        from carr_library.assistant import translation_qwen3 as wire
        require(profile == self.profile and profile.local and not headers
                and route == '/completion' and self.direction in (('en', 'uk'), ('uk', 'en')),
                'Unexpected Qwen3 translation request.')
        source, target = self.direction
        body = models.decode(payload)
        original = models.decode(body['prompt'].split('<|im_start|>user\n', 1)[1]
                                  .split('<|im_end|>\n', 1)[0].encode('utf-8'))['source_text']
        # The actual wire is exactly the general instruction plus this source.
        # Corpus references and review checklists cannot enter model requests.
        require(body == wire.wire(original, source, target), 'The actual native prompt or settings changed.')
        index = len(self.calls) + 1
        row = {'index': index, 'method': 'POST', 'route': route,
               'request_sha256': models.digest(payload), 'status': 'STARTED',
               'source_sha256': models.digest(original.encode('utf-8'))}
        self.calls.append(row)
        self.observations.append(row)
        self.posts.append((row['source_sha256'], source, target))
        (self.folder / ('http-' + str(index) + '.request.json')).write_bytes(payload)
        started, primary = monotonic(), None
        try:
            raw = self.transport.post(profile, route, payload, headers, **options)
            (self.folder / ('http-' + str(index) + '.response.json')).write_bytes(raw)
            row.update(status='RECEIVED', response_sha256=models.digest(raw))
            actual = wire.response(raw, operation='text', text=original, source=source, target=target)['text']
            self.translation_responses.append((models.digest(raw), models.digest(actual.encode('utf-8'))))
            return raw
        except BaseException as exc:
            row['error'] = type(exc).__name__ + ': ' + str(exc)
            primary = exc
            raise
        finally:
            try:
                row['seconds'] = monotonic() - started
            except BaseException as exc:
                if primary is None:
                    raise
                models.retain(primary, exc, 'HTTP observation timing')


def run_job(app, profiles, profile, transport, original, source, target, folder):
    from carr_library.assistant import translation, translation_state, translation_structure
    from carr_library.providers import BudgetLedger, ProviderGateway
    transport.direction = source, target
    before_calls, before_posts = len(transport.calls), len(transport.posts)
    before_responses = len(transport.translation_responses)

    def reopen():
        return translation.TranslationService(app.root, profiles=profiles,
            gateway=ProviderGateway(BudgetLedger(app.root / 'api-operations.sqlite'),
                                    vault=NoCredentials(), transport=transport))

    service = reopen()
    structure = translation_structure.capture_text(original, markdown=True)
    identity = service.submit(profile, original, source, target, title='Explicit public Qwen3 qualification',
        structure=structure, approval=translation.translation_approval(
            profile, original, source, target, 0, structure=structure))
    stopped = Event()
    first = service.resume(identity, cancelled=stopped.is_set,
        progress=lambda *unused: stopped.set()
            if len(transport.translation_responses) > before_responses else None)
    accepted = deepcopy(service.jobs.load(identity)['receipts'])
    require(first['status'] in ('paused', 'complete')
            and any(row['operation_id'] for row in accepted),
            'No durable real model receipt before reopening.')
    service = reopen()
    require(service.resume(identity)['status'] == 'complete', 'Reopened Qwen3 job did not complete.')
    job = service.jobs.load(identity)
    require(job['source_text'] == original and job['structure'] == structure,
            'Qwen3 job changed its retained source or structure.')
    parts, mask = translation_state.job_parts(job)
    verify_receipts(parts, mask, accepted, job, service.charge_report(identity)['operations'],
                    transport.posts[before_posts:])
    verify_wire_responses(job, mask, transport.translation_responses[before_responses:], source, target)
    calls = len(transport.calls)
    require(service.resume(identity)['status'] == 'complete' and len(transport.calls) == calls,
            'A completed Qwen3 job repeated a request.')
    exported = folder / 'export'
    service.export(identity, exported)
    require((exported / 'original.txt').read_bytes() == original.encode('utf-8'),
            'The exported original changed.')
    payload = models.decode((exported / 'structured-translation.json').read_bytes())
    translated = (exported / 'translated.txt').read_bytes()
    verify_structured_document(payload, structure, translated)
    return payload, translated.decode('utf-8'), {
        'source_sha256': models.digest(original.encode('utf-8')),
        'derivative_sha256': models.digest(translated),
        'accepted_before_reopen': sum(row['operation_id'] is not None for row in accepted),
        'actual_posts': len(transport.posts) - before_posts,
        'calls': transport.calls[before_calls:]}


def run(args):
    from carr_library import application, providers
    from carr_library.assistant import (translation, translation_state, translation_structure,
                                        translation_qwen3, translation_literals)
    selected_modules = (application, providers, translation, translation_state,
                        translation_structure, translation_qwen3, translation_literals, quality, models)
    initial_hashes = bind_source(args.product, args.source_commit, selected_modules)
    held_cases = holdout(Path(__file__).with_name('res09_hplt_holdout.json'))
    output = args.output.resolve()
    output.mkdir(mode=0o700)
    report = {'schema': 'res09-qwen3-runtime-probe/1', 'status': 'APPLICATION_PATH_FAIL',
              'source_commit': args.source_commit, 'family': models.FAMILY,
              'endpoint': args.origin, 'module_sha256': initial_hashes,
              'holdout_sha256': HOLDOUT_SHA256,
              'holdout_scope': 'Same sixteen previously reviewed HPLT pairs; no longer a fresh model holdout.',
              'protocol': translation_qwen3.PROTOCOL, 'quality_acceptance': 'NOT_ACCEPTED',
              'frozen_cases': [], 'holdout_cases': [],
              'linguistic_quality': 'NOT_REVIEWED', 'model_identity': 'NOT_ATTESTED_BY_API'}
    primary, transport = None, None
    try:
        with TemporaryDirectory(prefix='res09-qwen3-public-fixtures-') as temporary:
            app = application.LibraryApp(Path(temporary) / 'library')
            profiles = providers.ProfileStore(app.root / 'api-connections.json', NoCredentials())
            profile = profiles.save(providers.ProviderProfile(
                'qwen3-public-qualification', 'Qwen3 Q6_K public qualification',
                translation_qwen3.ADAPTER, args.origin, models.FAMILY, ('translation',), local=True))
            transport = ObservedTransport(providers.DirectTransport(), profile, output)
            service = translation.TranslationService(app.root, profiles=profiles,
                gateway=providers.ProviderGateway(providers.BudgetLedger(app.root / 'api-operations.sqlite'),
                                                    vault=NoCredentials(), transport=transport))
            catalog = service.refresh_languages(profile, approval=translation.language_approval(profile))
            require(list(catalog) == translation_qwen3.languages(),
                    'Qwen3 declared a different direction inventory.')
            for source, target in (('en', 'uk'), ('uk', 'en')):
                direction = source + '-' + target
                folder = output / ('frozen-' + direction)
                folder.mkdir()
                payload, _, receipts = run_job(app, profiles, profile, transport,
                    quality.render_cases(source), source, target, folder)
                review = quality.collect_review(payload['documents'][0]['sections'], source)
                require([row['id'] for row in review['cases']] ==
                        ['Q' + str(n).zfill(3) for n in range(1, 33)],
                        'The unchanged 32-case directional inventory differs.')
                save(folder / 'quality-review.json', review)
                for row in review['cases']:
                    observed = dict(row, direction=direction,
                        source_sha256=models.digest(row['source'].encode('utf-8')),
                        derivative_sha256=models.digest(row['derivative'].encode('utf-8')))
                    report['frozen_cases'].append(observed)
                    print('PUBLIC_QUALITY_PAIR ' + json.dumps(observed, ensure_ascii=False), flush=True)
                save(folder / 'application-receipts.json', receipts)

                for case in held_cases:
                    case_folder = output / ('holdout-' + direction + '-' + case['id'])
                    case_folder.mkdir()
                    # This exact source is the whole service input. The reference
                    # and checklist are first accessed after the wire call.
                    source_text = case[source]
                    _, derivative, receipts = run_job(app, profiles, profile, transport,
                        source_text, source, target, case_folder)
                    observed = {'id': case['id'], 'direction': direction, 'source': source_text,
                        'derivative': derivative, 'reference': case[target],
                        'checklist': case['checklist'],
                        'source_sha256': models.digest(source_text.encode('utf-8')),
                        'derivative_sha256': models.digest(derivative.encode('utf-8')),
                        'semantic_review': 'NOT_RUN', 'fluency_review': 'NOT_RUN'}
                    report['holdout_cases'].append(observed)
                    save(case_folder / 'quality-review.json', observed)
                    save(case_folder / 'application-receipts.json', receipts)
                    print('PUBLIC_HOLDOUT_PAIR ' + json.dumps(observed, ensure_ascii=False), flush=True)
            require(len(report['frozen_cases']) == 64 and len(report['holdout_cases']) == 16,
                    'A source case or direction is missing.')
            report['http_observations'] = transport.observations
            report['status'] = 'APPLICATION_PATH_PASS'
    except BaseException as exc:
        primary = exc
        report['error'] = type(exc).__name__ + ': ' + str(exc)
    finally:
        if transport is not None:
            report['http_observations'] = transport.observations
            report['actual_calls'] = transport.calls
        try:
            require(bind_source(args.product, args.source_commit, selected_modules) == initial_hashes,
                    'Loaded product source changed during qualification.')
        except BaseException as exc:
            primary = models.retain(primary, exc, 'Final source identity')
            report['status'] = 'APPLICATION_PATH_FAIL'
        try:
            save(output / 'runtime-evidence.json', report)
        except BaseException as exc:
            primary = models.retain(primary, exc, 'Runtime evidence publication')
    if primary is not None:
        raise primary.with_traceback(primary.__traceback__)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--product', type=Path, required=True)
    parser.add_argument('--source-commit', required=True)
    parser.add_argument('--origin', type=origin, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--allow-loopback', action='store_true', required=True)
    args = parser.parse_args(argv)
    report = run(args)
    print(json.dumps({'status': report['status'], 'frozen_cases': 64, 'holdout_cases': 16,
                      'linguistic_quality': 'NOT_REVIEWED'}, ensure_ascii=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
