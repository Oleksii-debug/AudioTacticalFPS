#!/usr/bin/env python3
"""Installed Qwen3 probe of the unchanged public EN/UK corpus; no quality verdict.

Derived from the frozen stock Qwen probe. The only workload change is the
separately selected Qwen3 typed adapter; installed origin and raw request
observations are explicit, and every original model/receipt/export check stays.
"""
import argparse
from copy import deepcopy
from hashlib import sha1, sha256
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
from threading import Event
from time import monotonic

from res09_local_runtime_probe import (
    NoCredentials, origin, require, verify_receipts, verify_structured_document)
import res09_quality_cases as quality


def digest(raw):
    return sha256(raw).hexdigest()


def save(path, value):
    with path.open('x', encoding='utf-8') as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write('\n')


def bind_source(product, commit, modules):
    """Bind real installed modules and the one frozen public corpus source."""
    import sys
    product = product.resolve(strict=True)
    require(commit == 'f07e394bbcdb731d62d7df84d6f918a5e4bef162',
            'Use the exact current installed application.')
    head = subprocess.check_output(
        ['git', '--no-replace-objects', '-C', str(product), 'rev-parse', 'HEAD'], timeout=20).decode().strip()
    require(head == commit, 'The selected product checkout is not the requested commit.')
    site = (Path(sys.prefix) / 'Lib/site-packages').resolve(strict=True)
    require(str(product / 'carr-library') not in sys.path
            and str(product / 'carr-library/src') not in sys.path,
            'The source checkout must not shadow the installed application.')
    hashes = {}
    for module in modules:
        path = Path(module.__file__).resolve(strict=True)
        if module is quality:
            relative = 'carr-library/scripts/res09_quality_cases.py'
            require(path == (product / relative).resolve(strict=True),
                    'The frozen public corpus came from another source.')
        else:
            require(module.__name__ == 'carr_library' or module.__name__.startswith('carr_library.'),
                    'An unexpected application module was supplied.')
            expected = site.joinpath(*module.__name__.split('.'))
            expected = expected / '__init__.py' if hasattr(module, '__path__') else expected.with_suffix('.py')
            require(path == expected.resolve(strict=True),
                    'The application module is outside its exact installed location.')
            relative = 'carr-library/src/' + path.relative_to(site).as_posix()
        raw = path.read_bytes()
        expected_blob = subprocess.check_output(
            ['git', '--no-replace-objects', '-C', str(product), 'rev-parse', commit + ':' + relative],
            timeout=20).decode().strip()
        actual = sha1(b'blob ' + str(len(raw)).encode('ascii') + b'\0' + raw).hexdigest()
        require(actual == expected_blob, 'The loaded module differs from the selected commit: ' + relative)
        hashes[relative] = digest(raw)
    return hashes

class ObservedTransport:
    def __init__(self, transport, folder):
        self.transport, self.folder = transport, folder
        self.calls, self.raw = [], []

    def get(self, profile, route, headers, **options):
        require(route == '/v1/models' and not headers and profile.local, 'Unexpected readiness route.')
        raw = self.transport.get(profile, route, headers, **options)
        self.calls.append({'method': 'GET', 'route': route, 'response_sha256': digest(raw)})
        (self.folder / ('response-' + str(len(self.calls)) + '.json')).write_bytes(raw)
        return raw

    def post(self, profile, route, payload, headers, **options):
        require(route == '/completion' and not headers and profile.local, 'Unexpected translation route.')
        body = json.loads(payload)
        original = json.loads(body['prompt'].split('<|im_start|>user\n', 1)[1]
                              .split('<|im_end|>\n', 1)[0])['source_text']
        self.calls.append({'method': 'POST', 'route': route, 'request_sha256': digest(payload),
                           'source_sha256': digest(original.encode('utf-8'))})
        (self.folder / ('request-' + str(len(self.calls)) + '.json')).write_bytes(payload)
        raw = self.transport.post(profile, route, payload, headers, **options)
        self.calls[-1]['response_sha256'] = digest(raw)
        self.raw.append(raw)
        (self.folder / ('response-' + str(len(self.calls)) + '.json')).write_bytes(raw)
        return raw


def run(args):
    from carr_library import application, providers
    from carr_library.assistant import translation, translation_state, translation_structure
    from carr_library.assistant import translation_qwen3 as translation_qwen
    modules = (application, providers, translation, translation_state, translation_structure, translation_qwen, quality)
    hashes = bind_source(args.product, args.source_commit, modules)
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    report = {'schema': 'res09-qwen3-installed-runtime-probe/1', 'status': 'APPLICATION_PATH_FAIL',
              'source_commit': args.source_commit, 'module_sha256': hashes,
              'endpoint': args.origin, 'protocol': translation_qwen.PROTOCOL,
              'model_alias': translation_qwen.MODEL, 'model_identity': 'NOT_ATTESTED_BY_API',
              'server_egress': 'NOT_RUN_BY_THIS_PROBE', 'linguistic_quality': 'NOT_REVIEWED',
              'nvda': 'NOT_RUN', 'directions': []}
    try:
        directions = ('en-uk', 'uk-en') if args.direction == 'both' else (args.direction,)
        for direction in directions:
            source, target = direction.split('-')
            started = monotonic()
            folder = output / direction
            folder.mkdir()
            observed = ObservedTransport(providers.DirectTransport(), folder)
            row = {'direction': direction, 'status': 'FAIL', 'calls': observed.calls}
            report['directions'].append(row)
            with TemporaryDirectory(prefix='res09-qwen-public-fixture-') as temporary:
                app = application.LibraryApp(Path(temporary) / 'library')
                profiles = providers.ProfileStore(app.root / 'api-connections.json', NoCredentials())
                selected = profiles.save(providers.ProviderProfile(
                    'qwen-review', 'Explicit public corpus', translation_qwen.ADAPTER,
                    args.origin, translation_qwen.MODEL, ('translation',), local=True))
                def service():
                    return translation.TranslationService(app.root, profiles=profiles,
                        gateway=providers.ProviderGateway(
                            providers.BudgetLedger(app.root / 'api-operations.sqlite'),
                            vault=NoCredentials(), transport=observed))
                current = service()
                catalog = current.refresh_languages(selected, approval=translation.language_approval(selected))
                require(list(catalog) == translation_qwen.languages(), 'Wrong adapter directions.')
                if args.case:
                    case = next(case for case in quality.CASES if case[0] == args.case)
                    original = case[1 if source == 'en' else 2]
                else:
                    original = quality.render_cases(source)
                structure = translation_structure.capture_text(original, markdown=True)
                approval = translation.translation_approval(selected, original, source, target, 0, structure=structure)
                identity = current.submit(selected, original, source, target,
                    approval=approval, title='Public Qwen qualification', structure=structure)
                stopped = Event()
                first = current.resume(identity, cancelled=stopped.is_set,
                    progress=lambda *unused: stopped.set() if observed.raw else None)
                accepted = deepcopy(current.jobs.load(identity)['receipts'])
                require(any(item['operation_id'] for item in accepted), 'No durable real model response before reopen.')
                require(first['status'] in ('paused', 'complete'), 'The first pass did not pause or complete.')
                current = service()
                require(current.resume(identity)['status'] == 'complete', 'Reopened translation did not complete.')
                job = current.jobs.load(identity)
                parts, mask = translation_state.job_parts(job)
                posts = [(call['source_sha256'], source, target)
                         for call in observed.calls if call['method'] == 'POST']
                verify_receipts(parts, mask, accepted, job, current.charge_report(identity)['operations'], posts)
                accepted_remote = [item for item in job['receipts'] if item['operation_id']]
                require(len(accepted_remote) == len(observed.raw), 'Missing observed model response.')
                for receipt, raw in zip(accepted_remote, observed.raw, strict=True):
                    actual = json.loads(json.loads(raw)['content'])['translation']
                    require(receipt['response_sha256'] == digest(raw)
                            and receipt['translation_sha256'] == digest(actual.encode('utf-8')),
                            'The accepted text differs from the real model response.')
                count = len(observed.calls)
                require(current.resume(identity)['status'] == 'complete' and len(observed.calls) == count,
                        'A completed translation repeated a request.')
                exported = folder / 'export'
                current.export(identity, exported)
                require((exported / 'original.txt').read_bytes() == original.encode('utf-8'),
                        'The exported original changed.')
                payload = json.loads((exported / 'structured-translation.json').read_bytes())
                translated = (exported / 'translated.txt').read_bytes()
                verify_structured_document(payload, structure, translated)
                if args.case:
                    review = {'direction': direction, 'linguistic_quality': 'NOT_REVIEWED',
                              'cases': [{'id': case[0], 'source': original,
                                         'derivative': translated.decode('utf-8'),
                                         'reference': case[2 if source == 'en' else 1],
                                         'semantic_review': 'NOT_RUN', 'fluency_review': 'NOT_RUN'}]}
                else:
                    review = quality.collect_review(payload['documents'][0]['sections'], source)
                    require(len(review['cases']) == 32, 'The frozen review case inventory changed.')
                save(folder / 'quality-review.json', review)
                row.update(status='APPLICATION_PATH_PASS', cases=len(review['cases']),
                    source_sha256=digest(original.encode('utf-8')),
                    accepted_before_reopen=len([r for r in accepted if r['operation_id']]),
                    translation_posts=len(observed.raw), seconds=round(monotonic()-started, 3),
                    review_sha256=digest((folder / 'quality-review.json').read_bytes()))
        report['status'] = 'APPLICATION_PATH_PASS'
    except BaseException as exc:
        report['error'] = type(exc).__name__ + ': ' + str(exc)
        raise
    finally:
        save(output / 'runtime-evidence.json', report)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--product', type=Path, required=True)
    parser.add_argument('--source-commit', required=True)
    parser.add_argument('--origin', type=origin, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--allow-loopback', action='store_true', required=True)
    parser.add_argument('--direction', choices=('both', 'en-uk', 'uk-en'), default='both')
    parser.add_argument('--case', choices=tuple(case[0] for case in quality.CASES))
    args = parser.parse_args(argv)
    print(json.dumps(run(args), ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
