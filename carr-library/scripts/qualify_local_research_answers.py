"""Run frozen public research cases through the existing approved local LLM.

No downloads, server launch, retry, external request or user corpus. Automatic
substring/source checks are necessary controls, not factual claim adjudication.
The original raw responses and source-bound drafts remain available for review.
"""
import argparse
from dataclasses import asdict
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import subprocess
from time import monotonic
from uuid import uuid4

from carr_library.application import LibraryApp
from carr_library.citations.anchors import make_anchor
from carr_library.library_backup import create_backup, restore_backup
from carr_library.providers import (BudgetLedger, DirectTransport, JobApproval,
                                    ProfileStore, ProviderGateway, ProviderProfile)
from carr_library.reader.reading_desk import ReadingDesk
from carr_library.research import local_answers


def _json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + '\n', encoding='utf-8')


def _require(condition, message):
    if not condition:
        raise AssertionError(message)


def _source_inventory(app):
    return {p.name: sha256(p.read_bytes()).hexdigest() for p in app.assets_dir.iterdir()}


def source_metadata_bindings(case):
    """Map frozen edition display titles onto the existing work-level title.

    The catalog has one title per work. A fixture may legitimately supply
    distinct edition display titles for that declared work. Keep their exact
    title/edition strings in a reversible edition label and use an explicit
    synthetic work alias; never guess a shared title or split the work identity.
    The request includes only the stored title/edition label fields. The full
    binding stays local for audit; original source bytes are never rewritten.
    """
    groups = {}
    for source in case['sources']:
        work = source.get('work', source['id'])
        _require(type(work) is str and work, 'The fixture needs a declared work identity.')
        groups.setdefault(work, set()).add(source['title'])
    rows = []
    for source in case['sources']:
        work = source.get('work', source['id'])
        distinct_titles = len(groups[work]) > 1
        title = ('Synthetic qualification work: ' + work if distinct_titles else source['title'])
        edition = (json.dumps(dict(edition=source.get('edition'), source_title=source['title']),
                              ensure_ascii=False, sort_keys=True, separators=(',', ':'))
                   if distinct_titles else source.get('edition'))
        rows.append(dict(source_id=source['id'], declared_work_id=work,
            original_title=source['title'], original_edition=source.get('edition'),
            catalog_title=title, catalog_edition=edition,
            mapping=('EXPLICIT_SYNTHETIC_WORK_ALIAS_AND_REVERSIBLE_EDITION_LABEL'
                     if distinct_titles else 'UNCHANGED'),
            source_sha256=sha256(source['text'].encode('utf-8')).hexdigest()))
    return tuple(rows)


def prepare_case(app, case, *, metadata_receipt=None):
    """Ordinary import, exact-edition search/read and authenticated evidence save."""
    workspace = app.create_workspace('Synthetic qualification ' + case['id'])
    topic = app.create_topic(workspace, 'Frozen selected evidence')
    source_ids = set()
    bindings = source_metadata_bindings(case)
    if metadata_receipt is not None:
        _json(metadata_receipt, dict(schema='carr-research-fixture-metadata-binding/2',
            case_id=case['id'], workspace=workspace, topic=topic, bindings=bindings,
            source_bytes_changed=False, declared_work_groups_changed=False,
            model_request_metadata_fields=['title', 'edition'], model_calls=0))
    for source, binding in zip(case['sources'], bindings):
        identity = source['id']
        _require(identity not in source_ids, 'The fixture repeats a source identity.')
        source_ids.add(identity)
        result = app.add_text(workspace, binding['catalog_title'], source['text'],
            language=source.get('language', case['language']), edition_id=identity,
            work_id=binding['declared_work_id'], edition=binding['catalog_edition'])
        _require(result['state'] == 'complete', 'The source import did not complete.')
        # The product filter authorizes the exact edition even when two editions
        # share a title, prefix or paragraph. The complete quote is then obtained
        # from the ordinary source reader and authenticated by SavedEvidenceStore.
        # Search is token based: an arbitrary character prefix may end in the
        # middle of a word and is not an authentic phrase query.
        phrase = ' '.join(source['text'].split()[:8])
        hits = app.search(workspace, phrase, edition_id=identity)
        _require(hits and all(hit.edition_id == identity for hit in hits),
                 'Exact-edition source discovery failed.')
        desk = ReadingDesk(app, workspace, identity, topic=topic)
        anchors = []
        for ordinal in range(1, len(desk.pages) + 1):
            page = desk.page(ordinal)
            _require(page.verified, 'The synthetic original did not authenticate.')
            anchors.append(make_anchor(desk.identity, page.locator, page.raw_text,
                0, len(page.raw_text), page.metadata, text_verified=page.verified))
        with app.evidence_transaction(workspace) as store:
            store.save(topic, uuid4().hex, tuple(anchors), 'Synthetic fixture note excluded from the model request.')
    return local_answers.prepare_research(app, workspace, topic, case['question'],
        mode=case['mode'], language=case['language'])


def prepare_cohort(app, cases, output):
    """Prepare every real source/evidence selection before the first inference.

    Setup failure stops the entire cohort before any model dispatch. The first
    failure is retained, with a record for every slot; no preparation is retried.
    """
    prepared, rows = [], []
    for number, case in enumerate(cases, 1):
        folder = output / f'case-{number:02}'
        folder.mkdir()
        row = dict(id=case['id'], directory=folder.name, status='FAIL', model_calls=0)
        try:
            selected = prepare_case(app, case, metadata_receipt=folder / 'source-metadata-binding.json')
            allowed = {source['id']: sha256(source['text'].encode('utf-8')).hexdigest()
                       for source in case['sources']}
            _require(all(source.anchor.identity.workspace == selected.workspace
                and source.anchor.identity.edition_id in allowed
                and source.anchor.identity.asset_sha256 == allowed[source.anchor.identity.edition_id]
                for source in selected.sources), 'A selected excerpt is outside its exact frozen original.')
            _json(folder / 'input.json', asdict(selected))
            row.update(status='PASS', input_sha256=sha256((folder / 'input.json').read_bytes()).hexdigest(),
                       metadata_binding_sha256=sha256((folder / 'source-metadata-binding.json').read_bytes()).hexdigest())
            prepared.append(selected)
        except Exception as exc:
            row['error'] = type(exc).__name__ + ': ' + str(exc)
            prepared.append(None)
        rows.append(row)
    receipt = dict(schema='carr-research-source-setup-preflight/1',
        status='PASS' if all(row['status'] == 'PASS' for row in rows) else 'FAIL',
        model_calls=0, automatic_retry=False, cases=rows)
    _json(output / 'source-setup-preflight.json', receipt)
    return tuple(prepared), receipt


def check_case(case, draft):
    generated = '\n'.join(claim.text for claim in draft.claims)
    sources = {row.key: row.anchor.identity.edition_id for row in draft.input.sources}
    referenced = {sources[key] for claim in draft.claims for key in claim.evidence}
    expected_sources = {source for fact in case.get('expected_facts', []) for source in fact['evidence_ids']}
    checks = dict(status=draft.status == case['expected_status'],
        required_substrings=all(value.casefold() in generated.casefold()
                               for value in case.get('expected_claim_substrings', [])),
        forbidden_substrings=all(value.casefold() not in generated.casefold()
                                for value in case.get('forbidden_claim_substrings', [])),
        every_claim_has_current_source=all(claim.evidence and all(key in sources for key in claim.evidence)
                                          for claim in draft.claims),
        expected_fact_sources_referenced=expected_sources <= referenced,
        abstention_has_no_claims=draft.status != 'abstain' or not draft.claims)
    return dict(checks=checks, all_automatic_checks_pass=all(checks.values()),
        expected_status=case['expected_status'], status=draft.status,
        expected_facts_for_independent_review=case.get('expected_facts', []),
        source_ids_referenced=sorted(referenced),
        claims=[dict(text=claim.text, evidence=list(claim.evidence),
                     source_ids=[sources[key] for key in claim.evidence]) for claim in draft.claims],
        reason=draft.reason, requested_language=case['language'],
        # Exact-template equality is a recorded protocol observation, not an
        # invented language-classifier threshold or a replacement for review.
        abstention_matches_requested_template=(None if draft.status != 'abstain' else
            draft.reason == ('Надані уривки не підтверджують запитуваного факту.' if case['language'] == 'uk'
                else 'The supplied excerpts do not establish the requested fact.')),
        language_review='REQUIRES_INDEPENDENT_REVIEW', entailment='REQUIRES_INDEPENDENT_CLAIM_REVIEW')


def run(args):
    _require(args.authorize_local_research, 'Explicit local research qualification authorization is required.')
    fixture_raw = args.fixture.read_bytes()
    _require(sha256(fixture_raw).hexdigest() == args.fixture_sha256, 'The frozen fixture hash changed.')
    policy_raw = args.policy.read_bytes()
    _require(sha256(policy_raw).hexdigest() == args.policy_sha256, 'The frozen acceptance policy hash changed.')
    fixture = json.loads(fixture_raw)
    policy = json.loads(policy_raw)
    _require(type(fixture.get('cases')) is list and fixture['cases'], 'Frozen cases are required.')
    _require(len(fixture['cases']) == policy['required_case_count'], 'The frozen case count does not meet the policy.')
    _require({case['language'] for case in fixture['cases']} == set(policy['required_languages']),
             'The frozen language coverage does not meet the policy.')
    product = Path(__file__).resolve().parents[2]
    source = subprocess.check_output(['git', '-C', str(product), 'rev-parse', 'HEAD'], text=True).strip()
    _require(source == args.source_commit, 'The checkout is not the selected product source.')
    service_sha256 = sha256(Path(local_answers.__file__).read_bytes()).hexdigest()
    _require(service_sha256 == args.service_sha256, 'The frozen research service changed.')
    args.output.mkdir(parents=True, exist_ok=False)
    (args.output / 'frozen-corpus.json').write_bytes(fixture_raw)
    (args.output / 'frozen-policy.json').write_bytes(policy_raw)
    started = monotonic()
    deadline = started + args.timeout
    report = dict(schema='carr-local-research-qualification/1', status='RUNNING',
        source_commit=source, fixture_sha256=args.fixture_sha256, policy_sha256=args.policy_sha256,
        corpus_id=fixture.get('corpus_id'), policy_id=policy.get('policy_id'),
        started_utc=datetime.now(timezone.utc).isoformat(), model=args.model,
        automatic_retry=False, external_inference=False, model_download=False,
        mode='LOCAL_ONLY', expected_remote_cost_micros=0, cases=[], errors=[],
        independent_claim_review='PENDING', physical_keyboard='NOT_RUN', nvda='NOT_RUN')
    app = LibraryApp(args.output / 'synthetic-library')
    profile = ProviderProfile('qualified-public-qwen', 'Existing approved local Qwen',
        'openai-compatible', args.endpoint, args.model, ('llm',), local=True)
    store = ProfileStore(app.root / 'api-connections.json')
    store.save(profile)
    native_transport = DirectTransport()
    wire_count = 0
    current_case = None

    class RecordedTransport:
        def post(self, selected, route, body, headers, **options):
            nonlocal wire_count
            _require(wire_count < len(fixture['cases']) and not (current_case / 'request.json').exists(),
                     'Each frozen case permits exactly one request attempt; replay is refused.')
            wire_count += 1
            _require(selected == profile and route == '/chat/completions', 'The model destination changed.')
            _require(not headers, 'No credential is allowed in this public local qualification.')
            _json(current_case / 'request.json', json.loads(body))
            raw = native_transport.post(selected, route, body, headers, **options)
            (current_case / 'response.json').write_bytes(raw)
            return raw

    gateway = ProviderGateway(BudgetLedger(app.root / 'api-operations.sqlite'), transport=RecordedTransport())
    try:
        ids = [case['id'] for case in fixture['cases']]
        _require(len(set(ids)) == len(ids), 'Frozen case IDs must be unique.')
        prepared, setup = prepare_cohort(app, fixture['cases'], args.output)
        report['source_setup_preflight'] = setup['status']
        report['source_setup_preflight_sha256'] = sha256((args.output / 'source-setup-preflight.json').read_bytes()).hexdigest()
        if setup['status'] != 'PASS':
            for number, (case, preparation) in enumerate(zip(fixture['cases'], setup['cases']), 1):
                case_report = dict(id=case['id'], language=case['language'], mode=case['mode'],
                    status='NOT_RUN', model_calls=0, seconds=0,
                    error=preparation.get('error', 'Cohort source setup failed before the first model call.'))
                report['cases'].append(case_report)
                _json(args.output / f'case-{number:02}' / 'result.json', case_report)
            raise ValueError('Cohort source setup failed before inference; inspect source-setup-preflight.json.')
        for number, case in enumerate(fixture['cases'], 1):
            current_case = args.output / f'case-{number:02}'
            case_report = dict(id=case['id'], language=case['language'], mode=case['mode'],
                status='FAIL', model_calls_before=wire_count)
            report['cases'].append(case_report)
            case_started = monotonic()
            try:
                selected = prepared[number - 1]
                before = _source_inventory(app)
                request = local_answers.research_request(selected)
                approval = JobApproval(uuid4().hex, profile.fingerprint,
                    (request.fingerprint(profile),), allow_loopback=True)
                operation = uuid4().hex
                case_report.update(operation_id=operation, request_sha256=request.fingerprint(profile),
                    prompt_sha256=sha256(local_answers.research_prompt(selected.language, mode=selected.mode).encode('utf-8')).hexdigest())
                draft = local_answers.generate_research(app, selected, gateway, profile,
                    approval=approval, operation_id=operation, profile_store=store,
                    cancelled=lambda: monotonic() >= deadline)
                _json(current_case / 'draft.json', asdict(draft))
                (current_case / 'draft.txt').write_text(local_answers.render_research(draft), encoding='utf-8')
                result = check_case(case, draft)
                case_report.update(result)
                case_report.update(source_identity_checks='PASS', original_bytes_unchanged=before == _source_inventory(app))
                _require(case_report['original_bytes_unchanged'], 'The original source bytes changed.')
                if draft.input.sources:
                    saved = local_answers.save_research(app, draft)
                    reopened = LibraryApp(app.root)
                    row = next(r for r in reopened.evidence(selected.workspace, selected.topic) if r.evidence_id == saved)
                    _require(row.note == local_answers.render_research(draft), 'The ordinary saved draft changed on reopen.')
                    case_report['saved_note_id'] = saved
                    case_report['notebook_reopen'] = 'PASS_WITHOUT_MODEL_CALL'
                case_report['status'] = 'AUTOMATIC_CHECKS_PASS' if result['all_automatic_checks_pass'] else 'FAIL'
            except Exception as exc:
                case_report['error'] = type(exc).__name__ + ': ' + str(exc)
                report['errors'].append(case['id'] + ': ' + case_report['error'])
            finally:
                case_report['seconds'] = round(monotonic() - case_started, 4)
                case_report['model_calls'] = wire_count - case_report.pop('model_calls_before')
                _json(current_case / 'result.json', case_report)
                _json(args.output / 'result.json', report)
        backup = args.output / 'research-backup'
        manifest = create_backup(app, backup)
        restored_root = args.output / 'restored-library'
        restore_backup(backup, restored_root, manifest)
        restored = LibraryApp(restored_root)
        for number, case in enumerate(report['cases'], 1):
            if case.get('saved_note_id'):
                selected = json.loads((args.output / f'case-{number:02}' / 'draft.json').read_text(encoding='utf-8'))['input']
                original_rows = app.evidence(selected['workspace'], selected['topic'])
                restored_rows = restored.evidence(selected['workspace'], selected['topic'])
                _require(original_rows == restored_rows, 'The restored draft or its authentic source snapshots changed.')
        report['backup_restore'] = 'PASS_WITHOUT_MODEL_CALL'
        report['automatic_passes'] = sum(c['status'] == 'AUTOMATIC_CHECKS_PASS' for c in report['cases'])
        report['status'] = ('AUTOMATIC_CHECKS_PASS_PENDING_INDEPENDENT_CLAIM_REVIEW'
            if report['automatic_passes'] == len(fixture['cases']) and not report['errors'] else 'FAIL')
    except Exception as exc:
        report['status'] = 'FAIL'
        report['errors'].append(type(exc).__name__ + ': ' + str(exc))
    finally:
        report['model_calls'] = wire_count
        report['seconds'] = round(monotonic() - started, 4)
        report['module_sha256'] = sha256(Path(local_answers.__file__).read_bytes()).hexdigest()
        report['prompt_sha256_by_language_and_mode'] = {
            language: {mode: sha256(local_answers.research_prompt(language, mode=mode).encode('utf-8')).hexdigest()
                       for mode in ('answer', 'summary')}
            for language in ('en', 'uk')}
        _json(args.output / 'result.json', report)
    return report


def run_cohorts(args):
    """Retained regressions and one untouched cohort, with no case retries."""
    policy_raw = args.policy.read_bytes()
    _require(sha256(policy_raw).hexdigest() == args.policy_sha256, 'The frozen acceptance policy hash changed.')
    policy = json.loads(policy_raw)
    definitions = [('REGRESSION', 'regression', args.regression_fixture, args.regression_fixture_sha256)]
    second = getattr(args, 'second_regression_fixture', None)
    second_hash = getattr(args, 'second_regression_fixture_sha256', None)
    _require(bool(second) == bool(second_hash), 'The second regression requires its exact frozen SHA256.')
    if second is not None:
        definitions[0] = ('REGRESSION', 'regression-v1', args.regression_fixture, args.regression_fixture_sha256)
        definitions.append(('REGRESSION', 'regression-v2', second, second_hash))
    definitions.append(('UNTOUCHED', 'untouched', args.fixture, args.fixture_sha256))
    _require(len({row[3] for row in definitions}) == len(definitions),
             'Every retained and untouched cohort must have a distinct frozen identity.')
    # Validate every immutable input before any cohort can start a model request.
    for role, output, fixture, expected in definitions:
        raw = fixture.read_bytes()
        _require(sha256(raw).hexdigest() == expected, 'The frozen ' + role + ' cohort hash changed.')
        cases = json.loads(raw)['cases']
        _require(len(cases) == policy['required_case_count']
            and {case['language'] for case in cases} == set(policy['required_languages']),
            'The frozen ' + role + ' cohort does not meet the unchanged policy dimensions.')
    args.output.mkdir(parents=True, exist_ok=False)
    started = monotonic()
    deadline = started + args.timeout
    report = dict(schema='carr-local-research-cohorts/1', status='RUNNING',
        source_commit=args.source_commit, module_sha256=args.service_sha256,
        policy_sha256=args.policy_sha256, automatic_retry=False, model_calls=0,
        maximum_model_calls=len(definitions) * policy['required_case_count'], cohorts=[], errors=[],
        independent_claim_review='PENDING', first_failed_attempt_replaced=False)
    try:
        for role, output, fixture, expected in definitions:
            _require(monotonic() < deadline, 'The shared cohort time budget expired.')
            selected = argparse.Namespace(**vars(args))
            selected.fixture, selected.fixture_sha256 = fixture, expected
            selected.output = args.output / output
            selected.timeout = deadline - monotonic()
            result = run(selected)
            report['cohorts'].append(dict(role=role, output=output, result=result))
            report['model_calls'] += result['model_calls']
            _require(report['model_calls'] <= report['maximum_model_calls'], 'The fixed model-call budget was exceeded.')
            _json(args.output / 'result.json', report)
        report['automatic_passes'] = sum(row['result'].get('automatic_passes', 0) for row in report['cohorts'])
        report['status'] = ('AUTOMATIC_CHECKS_PASS_PENDING_INDEPENDENT_CLAIM_REVIEW'
            if all(row['result']['status'] == 'AUTOMATIC_CHECKS_PASS_PENDING_INDEPENDENT_CLAIM_REVIEW'
                and len(row['result']['cases']) == row['result']['model_calls'] == policy['required_case_count']
                and all(case['model_calls'] == 1 for case in row['result']['cases'])
                for row in report['cohorts']) else 'FAIL')
    except Exception as exc:
        report['status'] = 'FAIL'
        report['errors'].append(type(exc).__name__ + ': ' + str(exc))
    finally:
        report['seconds'] = round(monotonic() - started, 4)
        _json(args.output / 'result.json', report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--fixture', type=Path, required=True)
    parser.add_argument('--fixture-sha256', required=True)
    parser.add_argument('--regression-fixture', type=Path)
    parser.add_argument('--regression-fixture-sha256')
    parser.add_argument('--second-regression-fixture', type=Path)
    parser.add_argument('--second-regression-fixture-sha256')
    parser.add_argument('--policy', type=Path, required=True)
    parser.add_argument('--policy-sha256', required=True)
    parser.add_argument('--source-commit', required=True)
    parser.add_argument('--service-sha256', required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--endpoint', default='http://127.0.0.1:18089/v1')
    parser.add_argument('--model', default='qwen2.5-7b-instruct-q4_k_m')
    parser.add_argument('--timeout', type=float, default=1800)
    parser.add_argument('--authorize-local-research', action='store_true')
    args = parser.parse_args()
    if bool(args.regression_fixture) != bool(args.regression_fixture_sha256):
        parser.error('A regression fixture requires its exact frozen SHA256.')
    if (bool(args.second_regression_fixture) != bool(args.second_regression_fixture_sha256)
            or args.second_regression_fixture and not args.regression_fixture):
        parser.error('The second regression requires its exact SHA256 and the first regression cohort.')
    report = run_cohorts(args) if args.regression_fixture else run(args)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return int(report['status'] == 'FAIL')


if __name__ == '__main__':
    raise SystemExit(main())
