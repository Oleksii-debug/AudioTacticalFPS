"""Frozen ten-cohort orchestration and offline receipt aggregation.

The existing qualifier owns every product operation and model attempt. This
module only binds inputs, invokes one unchanged ten-case run, and audits first
artifacts. Audit/aggregate use frozen parsing and pure check_case logic only;
they never invoke evaluator.run, a provider transport or a model.
"""
from __future__ import annotations

import argparse
from dataclasses import asdict
from datetime import datetime
from hashlib import sha1, sha256
import json
import os
from pathlib import Path
import re
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]
COHORTS = ('regression-v1', 'regression-v2', 'regression-v3', 'regression-v4',
           'regression-v5', 'regression-v6', 'regression-v7', 'regression-v8', 'regression-v9', 'untouched-v10')
ROLES = ('REGRESSION',) * 9 + ('UNTOUCHED',)
PENDING = 'AUTOMATIC_CHECKS_PASS_PENDING_INDEPENDENT_CLAIM_REVIEW'
REVIEW_READY = 'READY_FOR_FIRST_V10_QUALIFICATION_AFTER_FULL_SOURCE_AND_NATIVE_GATES'
POLICY_SHA256 = 'e610692c6a5bf65c2d2ddddfc654d88641fb12c09ca002b003a27e67c5ad89fc'
AUTHOR_INSTRUCTIONS_SHA256 = '42169283a241ab4c875fd42f25ac01be911ca16f65cfafba806f2c9d9938ba4e'
FROZEN_SRC_TREE = 'cc850829f079469a9f871ca08bf5888e93125cb5'
HISTORICAL_V9 = dict(path='docs/evidence/res11-local-research-answers-20261209/campaign-v9.json',
                     sha256='a179c0ce289c7af03dd4bd752fc7ba39a8a0ef7fa7168b9c62b9ead3a19b1345')
FIRST_V9_FAILURE = dict(source_commit='bd277d25982bb1f6baf7d83052ab16211fc20368',
                        run=48432969555, status='FAIL', expected_cases=90,
                        automatic_passes=51, raw_outputs_replaced=False)
RESEARCH_WIRE = dict(draft_schema='carr-research-draft/6',
                     assessment_reference='grouped_source_span_ids_single_table_missing_index',
                     claim_reference='derived_covered_check_source_union', max_output_tokens=1536)
SERVER_PARAMETERS = ('--host 127.0.0.1 --port 18089 --ctx-size 4096 --threads 2 '
                     '--n-gpu-layers 0 --temp 0 --seed 42 --n-predict 1536')
CHECKS = {'status', 'required_substrings', 'forbidden_substrings',
          'every_claim_has_current_source', 'expected_fact_sources_referenced', 'abstention_has_no_claims'}
INVENTORY_PATHS = ('src', 'bootstrap', 'scripts', 'tests/research', 'tests/reader',
    'tests/citations', 'tests/storage', 'tests/catalog', 'tests/ui', 'packaging',
    'tests/e2e/test_provider_research_schema.py', 'tests/e2e/test_provider_capabilities.py',
    'docs/evidence/res11-local-research-answers-20261209',
    'docs/evidence/res11-research-wire5-20261209',
    '../.github/workflows/res11-local-research-answers.yml')


def require(condition, message):
    if not condition:
        raise ValueError(message)


def unique(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, 'Duplicate JSON member: ' + key)
        result[key] = value
    return result


def read_raw(path, limit=128 * 1024 * 1024, *, allow_empty=False):
    require(path.is_file() and not path.is_symlink(), 'Missing or nonregular artifact: ' + str(path))
    with path.open('rb') as stream:
        raw = stream.read(limit + 1)
    require(len(raw) <= limit and (allow_empty or raw), 'Artifact exceeds its bound or is empty: ' + str(path))
    return raw


def decode(raw):
    return json.loads(raw, object_pairs_hook=unique,
        parse_constant=lambda value: (_ for _ in ()).throw(ValueError('Nonfinite JSON: ' + value)))


def read_json(path):
    return decode(read_raw(path))


def write_json(path, value, *, first=False):
    with path.open('x' if first else 'w', encoding='utf-8') as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write('\n')


def bound_file(root, item):
    name = item['path']
    require(type(name) is str and not Path(name).is_absolute() and '..' not in Path(name).parts,
            'A frozen input must use a relative product path.')
    require(re.fullmatch('[0-9a-f]{64}', item['sha256']), 'Unfrozen input digest: ' + name)
    raw = read_raw(root / name)
    require(sha256(raw).hexdigest() == item['sha256'], 'A frozen input changed: ' + name)
    if 'git_blob' in item:
        require(sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest() == item['git_blob'],
                'A frozen source blob changed: ' + name)
    return raw


def load_campaign(root, path, digest):
    raw = read_raw(path)
    require(sha256(raw).hexdigest() == digest, 'The frozen campaign changed.')
    campaign = decode(raw)
    require(campaign['schema'] == 'carr-local-research-campaign/5', 'Unknown campaign schema.')
    require(campaign['preparation_status'] == 'FROZEN_INPUTS_READY_FOR_REQUIRED_SOURCE_AND_NATIVE_GATES',
            'The reviewed frozen input preparation is incomplete.')
    require(campaign['frozen_src_tree'] == FROZEN_SRC_TREE,
            'The public wire/6 production source freeze changed.')
    cohorts = campaign['cohorts']
    require(tuple(c['id'] for c in cohorts) == COHORTS and tuple(c['role'] for c in cohorts) == ROLES,
            'Require exactly nine frozen regressions and the new untouched tenth cohort.')
    require(len({c['sha256'] for c in cohorts}) == 10 and all(c['case_count'] == 10 for c in cohorts),
            'Every ten-case cohort needs a distinct frozen identity.')
    # A new distinct digest is not sufficient: all nine exposed fixtures and
    # the original acceptance inputs must be exactly the previous frozen ones.
    historical = decode(bound_file(root, HISTORICAL_V9))
    require(len(historical['cohorts']) == 9, 'Invalid historical cohort inventory.')
    require(all(new['id'] == 'regression-v' + str(number)
                and new['role'] == 'REGRESSION'
                and all(new[key] == old[key] for key in ('path', 'sha256', 'case_count'))
                for number, (new, old) in enumerate(zip(cohorts[:-1], historical['cohorts']), 1)),
            'An exposed historical fixture changed.')
    require(all(campaign[key] == historical[key] for key in
                ('policy', 'model', 'preserved_product_bounds')),
            'The original acceptance inputs changed.')
    prior = campaign['prior_first_outputs']
    require(prior[:-1] == historical['prior_first_outputs'] and len(prior) == len(historical['prior_first_outputs']) + 1
            and all(prior[-1].get(key) == value for key, value in FIRST_V9_FAILURE.items()),
            'The original first failures must remain in the successor.')
    require(all(item in campaign['preserved_evidence'] for item in historical['preserved_evidence']),
            'The historical evidence inventory was reduced.')
    schedule = campaign['schedule']
    require(schedule['kind'] == 'fixed_ten_cohort_matrix'
        and schedule['fail_fast'] is False and schedule['automatic_retry'] is False
        and schedule['max_parallel'] == 5 and schedule['cases_per_cohort'] == 10
        and schedule['maximum_first_dispatches'] == 100
        and schedule['maximum_restore_receipts'] == 10
        and schedule['qualifier_seconds_per_cohort'] == 3600
        and schedule['process_wrapper_seconds_per_cohort'] == 3630
        and schedule['kill_grace_seconds'] == 30
        and schedule['inference_step_minutes'] == 65 and schedule['job_minutes'] == 90
        and schedule['maximum_sum_of_qualifier_seconds'] == 36000,
        'The declared finite cohort partition changed.')
    require(campaign['preserved_product_bounds'] == dict(local_llm_total_seconds=600,
        io_seconds=30, parsed_output_bytes=24000, claims=8),
        'The original product request and output limits changed.')
    require(campaign['research_wire'] == RESEARCH_WIRE,
            'The compact-span wire protocol or approved research output budget changed.')
    require(campaign['model']['server_parameters'] == SERVER_PARAMETERS
            and campaign['model']['server_n_predict'] == 1536,
            'The research server cap or frozen execution parameters changed.')
    require(campaign['policy']['sha256'] == POLICY_SHA256, 'The original acceptance policy changed.')
    policy = decode(bound_file(root, campaign['policy']))
    require(policy['required_case_count'] == 10 and set(policy['required_languages']) == {'en', 'uk'},
            'The original case count or language requirement changed.')
    require(set(campaign['source_components']) == {'prompt', 'qualifier'}, 'Both source freezes are required.')
    require({'src/carr_library/research/local_answers.py', 'src/carr_library/providers.py',
             'src/carr_library/provider_capabilities.py'}
            <= set(campaign['source_components']['prompt']['files']),
            'The assessed protocol and typed provider must share the selected source freeze.')
    for component in campaign['source_components'].values():
        require(re.fullmatch('[0-9a-f]{40}', component['commit'])
                and re.fullmatch('[0-9a-f]{40}', component['tree']), 'Invalid source freeze identity.')
        for name, binding in component['files'].items():
            bound_file(root, dict(binding, path=name))
    prompts = campaign['prompt_sha256_by_language_and_mode']
    require(set(prompts) == {'en', 'uk'} and all(set(m) == {'answer', 'summary'} for m in prompts.values())
            and all(re.fullmatch('[0-9a-f]{64}', h) for m in prompts.values() for h in m.values()),
            'All four frozen language/mode prompt identities are required.')
    fixtures = {}
    for cohort in cohorts:
        fixture = decode(bound_file(root, cohort))
        cases = fixture['cases']
        require(len(cases) == 10 and len({c['id'] for c in cases}) == 10
                and {c['language'] for c in cases} == {'en', 'uk'}
                and all(c['mode'] in ('answer', 'summary') for c in cases),
                'A frozen cohort does not meet the unchanged policy dimensions.')
        fixtures[cohort['id']] = cases
    for item in campaign['preserved_evidence']:
        bound_file(root, item)
    provenance = {name: decode(bound_file(root, item)) for name, item in campaign['provenance'].items()}
    author, self_review, review = (provenance[name] for name in
        ('author', 'author_label_review', 'independent_label_review'))
    freeze = campaign['source_components']['prompt']
    service = freeze['files']['src/carr_library/research/local_answers.py']['sha256']
    require(author['schema'] == 'carr-fresh-corpus-author-provenance/1',
            'Unknown fresh-author provenance schema.')
    authorship, attestation = author['authorship'], author['unexposed_attestation']
    author_freeze = authorship['source_freeze']
    # Repository instructions are an explicit permitted input, not a corpus or
    # implementation exposure. Keep that read visible instead of asking the
    # author to omit it from a truthful access manifest. No other extra read is
    # admitted, and the original policy-only provenance remains valid.
    reads = author['allowed_content_reads']
    require(type(reads) is list and 1 <= len(reads) <= 2
            and reads[0]['path'] == campaign['policy']['path']
            and reads[0]['sha256'] == campaign['policy']['sha256']
            and (len(reads) == 1 or (reads[1]['path'] == 'AGENTS.md'
                and reads[1]['sha256'] == AUTHOR_INSTRUCTIONS_SHA256)),
            'Fresh author read manifest contains an unbound or unpermitted input.')
    require(author_freeze['source_commit'] == freeze['commit']
            and author_freeze['full_tree'] == freeze['tree']
            and author_freeze['production_source_tree'] == campaign['frozen_src_tree']
            and author_freeze['service_sha256'] == service
            and authorship['generic_policy_sha256'] == campaign['policy']['sha256'],
            'Fresh author provenance does not bind the public source and unchanged policy.')
    require(all(authorship[key] is False for key in
                ('production_implementation_or_prompt_inspected',
                 'prior_v1_through_v9_corpora_outputs_results_or_reviewer_notes_inspected', 'target_model_called'))
            and authorship['synthetic_subjects_and_sources_authored_for_this_cohort'] is True
            and authorship['first_model_execution'] == author['first_model_execution'] == 'NOT_RUN'
            and all(attestation[key] == expected for key, expected in {
                'production_implementation': 'NOT_INSPECTED', 'production_prompt': 'NOT_INSPECTED',
                'prior_cohorts_v1_through_v9': 'NOT_INSPECTED', 'prior_model_outputs_or_results': 'NOT_INSPECTED',
                'prior_reviewer_notes': 'NOT_INSPECTED', 'other_agents_factual_examples': 'NOT_RECEIVED_OR_COPIED',
                'target_model': 'NOT_CALLED', 'external_factual_sources': 'NONE_USED',
                'synthetic_names_facts_values_and_excerpts': 'NEWLY_AUTHORED_FOR_V10',
                'repo_or_remote_mutations_by_author': 'NONE'}.items()),
            'The fresh author access/execution attestation changed.')
    timestamps = [datetime.fromisoformat(value) for value in (
        author_freeze['public_immutable_readback_utc'], authorship['authorship_started_utc'],
        author['case_content_finalized_utc'], authorship['authorship_finished_utc'],
        review['review_started_at'], review['review_completed_at'])]
    require(all(value.tzinfo is not None for value in timestamps)
            and timestamps[0] < timestamps[1] <= timestamps[2] <= timestamps[3] <= timestamps[4] <= timestamps[5],
            'Fresh authoring and independent review must follow the public source freeze in order.')
    fresh_cases = fixtures[cohorts[-1]['id']]
    case_payload = json.dumps(fresh_cases, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()
    adjustment = author['format_compatibility_adjustment']
    require(adjustment['case_payload_changed'] is False
            and adjustment['finalized_utc'] == authorship['authorship_finished_utc']
            and adjustment['canonical_case_payload_sha256_before_and_after'] == sha256(case_payload).hexdigest(),
            'The authored case payload or its format-only adjustment proof changed.')
    expected_counts = dict(cases=10, en=sum(c['language'] == 'en' for c in fresh_cases),
        uk=sum(c['language'] == 'uk' for c in fresh_cases),
        answer_status=sum(c['expected_status'] == 'answer' for c in fresh_cases),
        abstain_status=sum(c['expected_status'] == 'abstain' for c in fresh_cases),
        answer_mode=sum(c['mode'] == 'answer' for c in fresh_cases),
        summary_mode=sum(c['mode'] == 'summary' for c in fresh_cases), sources=sum(len(c['sources']) for c in fresh_cases))
    self_cases = self_review['cases']
    require(self_review['schema'] == 'carr-synthetic-author-label-review/1'
            and self_review['corpus_id'] == author['corpus_id']
            and self_review['source_freeze'] == author_freeze
            and self_review['authorship_started_utc'] == authorship['authorship_started_utc']
            and self_review['authorship_finished_utc'] == authorship['authorship_finished_utc']
            and self_review['model_output_seen'] is self_review['target_model_called'] is False
            and self_review['expected_counts'] == expected_counts
            and len(self_cases) == 10 and {c['id'] for c in self_cases} == {c['id'] for c in fresh_cases}
            and all(any(r['id'] == c['id'] and r['expected_status'] == c['expected_status']
                    and r['expected_fact_count'] == len(c['expected_facts']) for r in self_cases) for c in fresh_cases),
            'Author self-review does not bind all ten unchanged fresh case labels.')
    require(review['schema'] == 'carr-independent-pre-inference-data-review/1'
            and review['verdict'] == REVIEW_READY
            and review['labels_passed'] == 10 and review['labels_failed'] == 0
            and not review['unresolved_authoring_ambiguities']
            and review['preserved_inputs'] is True and review['product_or_prompt_changed'] is False
            and all(type(review[key]) is int and review[key] == 0 for key in
                    ('target_model_calls', 'tests_run', 'remote_mutations')),
            'Independent pre-inference data review is not complete.')
    reviewed = review['provenance_review']
    reviewed_freeze = reviewed['implementation_freeze']
    require(all(reviewed_freeze[key] == expected for key, expected in {
                'commit': freeze['commit'], 'tree': freeze['tree'], 'src_tree': campaign['frozen_src_tree'],
                'service_path': 'src/carr_library/research/local_answers.py', 'service_sha256': service,
                'remote_readback_completed_at': author_freeze['public_immutable_readback_utc']}.items())
            and reviewed['actual_begin_at'] == authorship['authorship_started_utc']
            and reviewed['authoring_end_at'] == authorship['authorship_finished_utc']
            and all(reviewed[key] is True for key in ('chronology_consistent_with_policy',
                'facts_withheld_from_implementation_agents_until_public_source_freeze',
                'fresh_context_author_did_not_inspect_production_or_prior_corpora'))
            and all(review['unchanged_policy'][key] == campaign['policy'][key] for key in ('path', 'sha256'))
            and len(review['input_artifacts']) == 3
            and {(r['role'], r['path'], r['sha256']) for r in review['input_artifacts']} == {
                (role, record['path'], record['sha256']) for role, record in (
                    ('corpus', cohorts[-1]), ('author', campaign['provenance']['author']),
                    ('author_label_review', campaign['provenance']['author_label_review']))}
            and all(review['obligations_artifact'][key] == campaign['provenance']['frozen_obligations'][key]
                    for key in ('path', 'sha256')),
            'Independent review input/source bindings changed.')
    return campaign, fixtures, raw


def current_source(root, expected):
    actual = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=root, text=True).strip()
    require(actual == expected and re.fullmatch('[0-9a-f]{40}', actual), 'Wrong source checkout.')
    source_tree = subprocess.check_output(['git', 'rev-parse', 'HEAD:carr-library/src'], cwd=root, text=True).strip()
    require(source_tree == FROZEN_SRC_TREE, 'The public wire/6 production source tree changed.')
    subprocess.run(['git', 'diff', '--exit-code', 'HEAD', '--'], cwd=root, check=True)
    require(os.environ.get('GITHUB_RUN_ATTEMPT', '1') == '1', 'Campaign rerun attempts are refused.')
    return actual


def inventory(root):
    names = subprocess.check_output(['git', 'ls-files', '-z', '--', *INVENTORY_PATHS], cwd=root).decode().split('\0')
    result = {name: sha256(read_raw(root / name, allow_empty=True)).hexdigest() for name in names if name}
    require(result and 'scripts/research_answer_campaign.py' in result, 'Incomplete campaign source inventory.')
    return result


def binding(campaign, digest, source, cohort):
    return dict(campaign_id=campaign['campaign_id'], campaign_sha256=digest, source_commit=source,
        frozen_src_tree=campaign['frozen_src_tree'],
        cohort_id=cohort['id'], role=cohort['role'], fixture_sha256=cohort['sha256'],
        policy_sha256=campaign['policy']['sha256'], source_components=campaign['source_components'],
        service_sha256=campaign['source_components']['prompt']['files']['src/carr_library/research/local_answers.py']['sha256'],
        qualifier_sha256=campaign['source_components']['qualifier']['files']['scripts/qualify_local_research_answers.py']['sha256'],
        prompt_sha256_by_language_and_mode=campaign['prompt_sha256_by_language_and_mode'],
        model=campaign['model'], qualifier_seconds=3600, maximum_model_calls=10,
        wire_protocol=RESEARCH_WIRE['draft_schema'], max_output_tokens=RESEARCH_WIRE['max_output_tokens'],
        automatic_retry=False, first_failed_attempt_replaced=False)


def ancestry(campaign, source, output):
    import urllib.request

    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):
            raise RuntimeError('Refusing a redirected freeze proof.')

    token = os.environ.pop('CARR_FREEZE_PROOF_TOKEN')
    receipts = {}
    for name, frozen in campaign['source_components'].items():
        freeze = frozen['commit']
        url = ('https://api.github.com/repos/Oleksii-debug/AudioTacticalFPS/compare/'
               + freeze + '...' + source + '?per_page=1&page=2')
        request = urllib.request.Request(url, headers={'Authorization': 'Bearer ' + token,
            'Accept': 'application/vnd.github+json', 'X-GitHub-Api-Version': '2022-11-28'})
        with urllib.request.build_opener(NoRedirect).open(request, timeout=30) as response:
            raw = response.read(1024 * 1024 + 1)
        require(0 < len(raw) <= 1024 * 1024, 'Freeze ancestry metadata exceeds its bound.')
        record = decode(raw)
        require(record['status'] in ('ahead', 'identical') and record['behind_by'] == 0
                and record['base_commit']['sha'] == record['merge_base_commit']['sha'] == freeze
                and record['base_commit']['commit']['tree']['sha'] == frozen['tree'],
                'The selected source component is not an immutable ancestor.')
        filename = 'freeze-ancestry-' + name + '.json'
        (output / filename).write_bytes(raw)
        receipts[name] = dict(path=filename, sha256=sha256(raw).hexdigest())
    return receipts


def validate_integrity(path, digest, source):
    integrity = read_json(path / 'source-integrity.json')
    require(integrity['status'] == 'PASS' and integrity['source_commit'] == source
            and integrity['campaign_sha256'] == digest and not integrity['changed'],
            'Source is not proven unchanged.')
    before, after = read_json(path / 'source-before.json'), read_json(path / 'source-after.json')
    require(before and before == after and len(before) == integrity['files'],
            'The retained source inventories differ or are incomplete.')
    return integrity


def validate_source_proof(path, campaign, digest, source):
    proof = read_json(path / 'preflight.json')
    integrity = validate_integrity(path, digest, source)
    require(proof['status'] == 'FROZEN_BEFORE_INFERENCE' and proof['source_commit'] == source
            and proof['campaign_sha256'] == digest and proof['source_components'] == campaign['source_components']
            and proof['frozen_src_tree'] == campaign['frozen_src_tree'],
            'The common source proof does not bind this campaign.')
    require(integrity['source_tests_sha256'] == sha256(read_raw(path / 'source-tests.txt')).hexdigest(),
            'The common source-test log changed.')
    return proof


def prepare(root, campaign, digest, raw, source, output, *, cohort_id=None, source_proof=None):
    current_source(root, source)
    output.mkdir(parents=True, exist_ok=False)
    (output / 'campaign.json').write_bytes(raw)
    write_json(output / 'source-before.json', inventory(root), first=True)
    (output / 'source-commit.txt').write_text(source + '\n', encoding='utf-8')
    tree = subprocess.check_output(['git', 'rev-parse', 'HEAD:carr-library'], cwd=root, text=True)
    (output / 'product-tree.txt').write_text(tree, encoding='utf-8')
    if cohort_id is None:
        proof = dict(status='FROZEN_BEFORE_INFERENCE', source_commit=source, campaign_sha256=digest,
            frozen_src_tree=campaign['frozen_src_tree'],
            source_components=campaign['source_components'], ancestry_receipts=ancestry(campaign, source, output),
            independent_data_review_sha256=campaign['provenance']['independent_label_review']['sha256'],
            model_execution='NOT_STARTED')
        write_json(output / 'preflight.json', proof, first=True)
    else:
        require(cohort_id in COHORTS, 'Unassigned cohort.')
        proof = validate_source_proof(source_proof, campaign, digest, source)
        write_json(output / 'preflight.json', proof, first=True)
        cohort = next(c for c in campaign['cohorts'] if c['id'] == cohort_id)
        write_json(output / 'artifact-info.json', binding(campaign, digest, source, cohort), first=True)


def finish_source(root, output, source, digest):
    report = dict(status='FAIL', source_commit=source, campaign_sha256=digest, changed=[], errors=[],
                  source_tests_sha256=None)
    try:
        current_source(root, source)
        before, after = read_json(output / 'source-before.json'), inventory(root)
        write_json(output / 'source-after.json', after)
        report['changed'] = sorted(p for p in set(before) | set(after) if before.get(p) != after.get(p))
        require(not report['changed'], 'Tracked source changed during this job.')
        report['files'] = len(before)
        if (output / 'source-tests.txt').is_file():
            report['source_tests_sha256'] = sha256(read_raw(output / 'source-tests.txt')).hexdigest()
        report['status'] = 'PASS'
    except Exception as exc:
        report['errors'].append(type(exc).__name__ + ': ' + str(exc))
    output.mkdir(parents=True, exist_ok=True)
    write_json(output / 'source-integrity.json', report)
    return report


def execute_one(root, campaign, digest, source, cohort_id, output, *, evaluator=None):
    current_source(root, source)
    cohort = next(c for c in campaign['cohorts'] if c['id'] == cohort_id)
    require(read_json(output / 'artifact-info.json') == binding(campaign, digest, source, cohort),
            'The prepared cohort identity changed.')
    require(not (output / 'actual').exists(), 'A first output directory may not be reused.')
    if evaluator is None:
        from scripts import qualify_local_research_answers as evaluator
    prompts = {lang: {mode: sha256(evaluator.local_answers.research_prompt(lang, mode).encode()).hexdigest()
                     for mode in ('answer', 'summary')} for lang in ('en', 'uk')}
    require(prompts == campaign['prompt_sha256_by_language_and_mode'], 'The selected assessed prompt prefixes changed.')
    args = argparse.Namespace(authorize_local_research=True, fixture=root / cohort['path'],
        fixture_sha256=cohort['sha256'], policy=root / campaign['policy']['path'],
        policy_sha256=campaign['policy']['sha256'], source_commit=source,
        service_sha256=binding(campaign, digest, source, cohort)['service_sha256'], output=output / 'actual',
        endpoint='http://127.0.0.1:18089/v1', model=campaign['model']['name'], timeout=3600)
    # One existing qualifier invocation; no retry or replacement path exists.
    return evaluator.run(args)


def audit_runtime(output, campaign):
    expected = campaign['model']
    require(read_raw(output / 'server-parameters.txt').decode().strip() == expected['server_parameters'],
            'Actual server parameters differ from the frozen campaign.')
    require(read_raw(output / 'server-executable.sha256').decode().split()[0] == expected['server_executable_sha256'],
            'Actual server executable differs from the approved runtime.')
    before = {}
    for line in read_raw(output / 'model-before.sha256').decode().splitlines():
        value, name = line.split(maxsplit=1)
        require(Path(name).name not in before, 'Duplicate model input checksum.')
        before[Path(name).name] = value
    require(before == {'runtime.zip': expected['runtime_sha256'],
        'model-00001-of-00002.gguf': expected['weight_sha256'][0],
        'model-00002-of-00002.gguf': expected['weight_sha256'][1]}, 'Actual model input hashes changed.')
    after = read_raw(output / 'model-after.txt').decode().splitlines()
    require(len(after) == 3 and all(line.endswith(': OK') for line in after)
            and {Path(line[:-4]).name for line in after} == set(before), 'Model inputs did not verify unchanged.')
    namespace = read_raw(output / 'network-namespace.txt').decode()
    match = re.match(r'namespace=(net:\[\d+\]), host=(net:\[\d+\])', namespace)
    require(match and match[1] != match[2], 'Actual isolated loopback namespace proof is missing.')


def retained_research_request(raw_input, frozen, model):
    """Rebuild only the inert approved request, without a gateway or inference.

    The saved input supplies the exact source ordering used for opaque IDs.
    Corpus membership is checked before invoking the frozen request builder.
    This proves the wire data/schema binding, not semantic entailment or a new
    authentication of the database; those original product receipts remain
    separate requirements.
    """
    from carr_library.citations.anchors import Anchor, Identity, Locator, Metadata, _validate_anchor
    from carr_library.providers import ProviderProfile
    from carr_library.research import local_answers

    saved = decode(raw_input)
    require(type(saved) is dict and set(saved) ==
            {'workspace', 'topic', 'question', 'language', 'mode', 'sources'},
            'The retained selected input has an unexpected shape.')
    require(all(saved[key] == frozen[key] for key in ('question', 'language', 'mode')),
            'The selected input does not match the frozen case.')
    originals = {row['id']: row for row in frozen['sources']}
    require(len(originals) == len(frozen['sources']), 'Repeated frozen source identity.')
    # The retained input and request may be internally consistent yet attach a
    # different title or edition to the same original bytes. Bind the only
    # model-disclosed metadata fields to the frozen catalog import mapping.
    from scripts.qualify_local_research_answers import source_metadata_bindings
    labels = {row['source_id']: (row['catalog_title'], row['catalog_edition'])
              for row in source_metadata_bindings(frozen)}
    require(type(saved['sources']) is list and 1 <= len(saved['sources']) <= local_answers.MAX_SOURCES,
            'The selected input has an invalid source count.')
    sources, editions = [], set()
    for number, item in enumerate(saved['sources'], 1):
        require(type(item) is dict and set(item) == {'key', 'evidence_id', 'evidence_checksum', 'anchor'}
                and item['key'] == 'E' + str(number), 'The selected opaque source identity changed.')
        anchor = dict(item['anchor'])
        anchor['identity'] = Identity(**anchor['identity'])
        anchor['locator'] = Locator(**anchor['locator'])
        anchor['metadata'] = Metadata(**anchor['metadata'])
        anchor = Anchor(**anchor)
        _validate_anchor(anchor)
        identity = anchor.identity
        require(identity.workspace == saved['workspace'] and identity.edition_id in originals,
                'A selected input source belongs to a different edition or workspace.')
        original = originals[identity.edition_id]
        require((anchor.metadata.title, anchor.metadata.edition) == labels[identity.edition_id],
                'A selected source title or edition differs from its frozen catalog binding.')
        require(identity.asset_sha256 == sha256(original['text'].encode('utf-8')).hexdigest()
                and anchor.quote and anchor.quote in original['text'],
                'A selected excerpt differs from its frozen source.')
        editions.add(identity.edition_id)
        sources.append(local_answers.ResearchSource(item['key'], item['evidence_id'],
            item['evidence_checksum'], anchor))
    require(editions == set(originals), 'A frozen source is missing from the selected input.')
    selected = local_answers.ResearchInput(**dict(saved, sources=tuple(sources)))
    request = local_answers.research_request(selected)
    require(local_answers.SCHEMA == RESEARCH_WIRE['draft_schema']
            and request.max_output_tokens == RESEARCH_WIRE['max_output_tokens'],
            'The selected compact-span protocol or typed output budget changed.')
    profile = ProviderProfile('qualified-public-qwen', 'Existing approved local Qwen',
        'openai-compatible', 'http://127.0.0.1:18089/v1', model, ('llm',), local=True)
    wire = dict(model=model, stream=False,
        messages=[dict(role='system', content=request.system_text), dict(role='user', content=request.text)],
        response_format=dict(type='json_object', schema=decode(request.response_schema)),
        max_tokens=request.max_output_tokens)
    return wire, request.fingerprint(profile), selected


def audit_cohort(campaign, fixtures, digest, source, cohort_id, output, *, execution_outcome):
    cohort = next(c for c in campaign['cohorts'] if c['id'] == cohort_id)
    expected = binding(campaign, digest, source, cohort)
    report = dict(schema='carr-local-research-cohort-audit/4', **expected, status='FAIL',
        execution_outcome=execution_outcome, errors=[], wire_audit=[], model_calls=None,
        observed_request_artifacts=0, observed_response_artifacts=0,
        retained_response_envelopes=0, validated_response_drafts=0, automatic_passes=0,
        backup_restore=None, independent_claim_review='PENDING')
    errors = report['errors']

    def audit_error(exc):
        # Artifact downloads move the same originals to another runner path.
        # Keep recorded/recomputed diagnostics identical without losing errors.
        return (type(exc).__name__ + ': ' + str(exc)).replace(str(output) + os.sep, '<cohort>/')

    def check(action, label):
        try:
            return action()
        except Exception as exc:
            errors.append(label + ': ' + audit_error(exc))
            return None

    check(lambda: require(read_json(output / 'artifact-info.json') == expected, 'Prepared identity changed.'), 'artifact identity')
    result = check(lambda: read_json(output / 'actual/result.json'), 'original qualifier result')
    if result is None:
        result = {}
    errors.extend('qualifier: ' + e for e in result.get('errors', []))
    report['model_calls'], report['backup_restore'] = result.get('model_calls'), result.get('backup_restore')
    expected_result = {'source_commit': source, 'fixture_sha256': cohort['sha256'],
        'policy_sha256': campaign['policy']['sha256'], 'module_sha256': expected['service_sha256'],
        'prompt_sha256_by_language_and_mode': expected['prompt_sha256_by_language_and_mode'],
        'model': campaign['model']['name'], 'automatic_retry': False, 'external_inference': False,
        'model_download': False, 'mode': 'LOCAL_ONLY', 'expected_remote_cost_micros': 0}
    check(lambda: require(all(result.get(k) == v for k, v in expected_result.items()),
                          'Original qualifier source/fixture/policy/model/prompt identities changed.'), 'qualifier identity')
    check(lambda: require(sha256(read_raw(output / 'actual/frozen-corpus.json')).hexdigest() == cohort['sha256']
            and sha256(read_raw(output / 'actual/frozen-policy.json')).hexdigest() == campaign['policy']['sha256'],
            'The actual qualifier did not retain its exact frozen inputs.'), 'retained inputs')
    records = result.get('cases', [])
    check(lambda: require(type(records) is list and len(records) == 10, 'The qualifier did not finish ten case records.'), 'case count')
    if type(records) is not list:
        records = []
    for number, frozen in enumerate(fixtures[cohort_id], 1):
        directory = output / 'actual' / f'case-{number:02}'
        row = records[number - 1] if number <= len(records) and type(records[number - 1]) is dict else {}
        wire = dict(case_number=number, id=frozen['id'], language=frozen['language'], mode=frozen['mode'],
            model_calls=row.get('model_calls'), prepared_request_fingerprint=row.get('request_sha256'),
            request_artifact_sha256=None, response_artifact_sha256=None, status='ATTEMPT_RECORD_INCOMPLETE',
            selected_input_sha256=None, response_schema_sha256=None,
            parsed_response_sha256=None, response_protocol_audit='NOT_APPLICABLE_NO_RESPONSE',
            prompt_identity_audit='NOT_APPLICABLE_NO_REQUEST', errors=[])
        report['wire_audit'].append(wire)
        case_errors = wire['errors']
        def case_check(action, label):
            try:
                return action()
            except Exception as exc:
                message = label + ': ' + audit_error(exc)
                case_errors.append(message)
                errors.append(frozen['id'] + ': ' + message)
                return None
        case_check(lambda: require(read_json(directory / 'result.json') == row,
                                  'The retained case result differs from the original cohort report.'), 'case result')
        case_check(lambda: require(all(row.get(k) == frozen[k] for k in ('id', 'language', 'mode')),
                                  'Wrong or unfinished original case identity.'), 'case identity')
        calls = row.get('model_calls')
        valid_calls = type(calls) is int and calls in (0, 1)
        case_check(lambda: require(valid_calls, 'Missing or invalid attempt count.'), 'attempt count')
        request_path, response_path = directory / 'request.json', directory / 'response.json'
        selected = None
        if valid_calls and calls == 0:
            wire['status'] = 'NOT_SENT'
            case_check(lambda: require(not request_path.exists() and not response_path.exists(),
                                      'A zero-call case has a wire artifact.'), 'zero-call evidence')
        if request_path.exists():
            raw = case_check(lambda: read_raw(request_path), 'original request')
            if raw is not None:
                report['observed_request_artifacts'] += 1
                wire['request_artifact_sha256'] = sha256(raw).hexdigest()
                wire['status'], wire['prompt_identity_audit'] = 'REQUEST_RECORDED_NO_RESPONSE', 'NOT_CHECKED'
                def verify_request():
                    from carr_library.assistant.models import canonical

                    request = decode(raw)
                    raw_input = read_raw(directory / 'input.json')
                    wire['selected_input_sha256'] = sha256(raw_input).hexdigest()
                    selected_wire, fingerprint, retained_input = retained_research_request(raw_input, frozen, campaign['model']['name'])
                    # Exact field comparison also rejects extra instructions, private
                    # data, alternate roles, missing constraints and token overrides.
                    # The typed research output budget is approval-bound and
                    # matches this qualification server's explicit1536-token cap.
                    require(canonical(request) == canonical(selected_wire)
                        and row.get('request_sha256') == fingerprint,
                        'Original request does not match its exact typed selected input and schema.')
                    prompt = sha256(request['messages'][0]['content'].encode('utf-8')).hexdigest()
                    require(prompt == row.get('prompt_sha256')
                        == expected['prompt_sha256_by_language_and_mode'][frozen['language']][frozen['mode']],
                        'Original request does not match the frozen case and language/mode prompt.')
                    wire['response_schema_sha256'] = sha256(
                        canonical(request['response_format']['schema']).encode('utf-8')).hexdigest()
                    wire['prompt_identity_audit'] = 'MATCH_ORIGINAL_REQUEST'
                    return retained_input
                selected = case_check(verify_request, 'request identity')
        elif valid_calls and calls == 1:
            wire['status'] = 'ATTEMPT_RECORD_INCOMPLETE'
            case_errors.append('An attempted case has no recorded request.')
            errors.append(frozen['id'] + ': An attempted case has no recorded request.')
        if response_path.exists():
            response_raw = case_check(lambda: read_raw(response_path), 'original response')
            if response_raw is not None:
                report['observed_response_artifacts'] += 1
                wire['response_artifact_sha256'] = sha256(response_raw).hexdigest()
                wire['status'] = 'RESPONSE_RECORDED' if request_path.exists() else 'RESPONSE_WITHOUT_REQUEST'
                wire['response_protocol_audit'] = 'FAIL'
                def verify_envelope():
                    from carr_library.assistant.models import canonical
                    from carr_library.research import local_answers
                    from scripts.qualify_local_research_answers import check_case

                    response = decode(response_raw)
                    choice, = response['choices']
                    require(choice['message']['role'] == 'assistant'
                        and type(choice['message']['content']) is str and choice['message']['content'],
                        'A retained response is not a completed model envelope.')
                    require(request_path.exists() and valid_calls and calls == 1,
                            'Response has no exact first request attempt.')
                    # Preserve the physical first envelope even when completion,
                    # wire parsing or comparison below rejects the result.
                    report['retained_response_envelopes'] += 1
                    require(type(choice.get('index')) is int and choice['index'] == 0
                            and choice.get('finish_reason') == 'stop',
                            'The first response did not complete with a normal stop.')
                    require(selected is not None, 'The response has no verified frozen selected-input request.')
                    status, claims, reason = local_answers._parse(choice['message']['content'], selected)
                    draft = local_answers.ResearchDraft(selected, status, claims, reason,
                        campaign['model']['name'], row['operation_id'], row['request_sha256'])
                    parsed = canonical(asdict(draft))
                    wire['parsed_response_sha256'] = sha256(parsed.encode('utf-8')).hexdigest()
                    require(parsed == canonical(read_json(directory / 'draft.json')),
                            'The parsed first response differs from the original source-bound draft.')
                    checked = check_case(frozen, draft)
                    # The qualifier replaces its draft status with an operation
                    # verdict. Compare every other unchanged pure check/result;
                    # original criteria below retain that outer verdict.
                    require(all(row.get(key) == value for key, value in checked.items() if key != 'status'),
                            'The parsed first response differs from the original qualifier result or derived references.')
                    report['validated_response_drafts'] += 1
                    wire['response_protocol_audit'] = 'MATCH_FROZEN_PARSER_AND_ORIGINAL_RESULT'
                case_check(verify_envelope, 'response envelope')
        if row.get('status') == 'AUTOMATIC_CHECKS_PASS':
            report['automatic_passes'] += 1
        case_check(lambda: require(row.get('status') == 'AUTOMATIC_CHECKS_PASS'
            and row.get('all_automatic_checks_pass') is True and set(row.get('checks', {})) == CHECKS
            and all(value is True for value in row['checks'].values())
            and row.get('source_identity_checks') == 'PASS' and row.get('original_bytes_unchanged') is True
            and row.get('notebook_reopen') == 'PASS_WITHOUT_MODEL_CALL',
            'Original automatic/source/save-and-reopen criteria did not all pass.'), 'original criteria')
    known = {f'case-{n:02}' for n in range(1, 11)}
    extra = {p.name for p in (output / 'actual').glob('case-*')} - known
    check(lambda: require(not extra, 'Unexpected case directories: ' + str(sorted(extra))), 'case inventory')
    check(lambda: require(result.get('status') == PENDING and result.get('model_calls') == 10
        and result.get('automatic_passes') == report['automatic_passes'] == 10
        and report['observed_request_artifacts'] == report['observed_response_artifacts']
            == report['retained_response_envelopes'] == report['validated_response_drafts'] == 10
        and all(w['model_calls'] == 1 and not w['errors'] for w in report['wire_audit'])
        and report['backup_restore'] == 'PASS_WITHOUT_MODEL_CALL',
        'The cohort is incomplete or contains a retained failure.'), 'complete first output')
    check(lambda: require(execution_outcome == 'success', 'The original execution step did not succeed.'), 'execution outcome')
    check(lambda: validate_integrity(output, digest, source), 'source integrity')
    check(lambda: audit_runtime(output, campaign), 'actual runtime')
    if not errors:
        report['status'] = PENDING
    report['prompt_identity_audit'] = ('NOT_APPLICABLE_NO_REQUEST' if not report['observed_request_artifacts']
        else 'MATCH_ORIGINAL_REQUESTS' if all(
        w['prompt_identity_audit'] == 'MATCH_ORIGINAL_REQUEST' for w in report['wire_audit'] if w['request_artifact_sha256'])
        else 'FAIL')
    report['response_protocol_audit'] = ('NOT_APPLICABLE_NO_RESPONSE' if not report['observed_response_artifacts']
        else 'MATCH_FROZEN_PARSER_AND_ORIGINAL_RESULTS' if all(
        w['response_protocol_audit'] == 'MATCH_FROZEN_PARSER_AND_ORIGINAL_RESULT'
        for w in report['wire_audit'] if w['response_artifact_sha256']) else 'FAIL')
    return report


def artifact_name(source, cohort_id):
    return 'res11-research-cohort-' + source + '-' + cohort_id


def aggregate(campaign, fixtures, digest, source, artifacts, source_proof, *, source_job_result, native_job_result, matrix_job_result):
    report = dict(schema='carr-local-research-campaign-result/5', campaign_id=campaign['campaign_id'],
        source_commit=source, campaign_sha256=digest, source_components=campaign['source_components'],
        frozen_src_tree=campaign['frozen_src_tree'],
        policy_sha256=campaign['policy']['sha256'], prompt_sha256_by_language_and_mode=campaign['prompt_sha256_by_language_and_mode'],
        status='FAIL', maximum_model_calls=100, maximum_restore_receipts=10, cohorts=[], errors=[], automatic_retry=False,
        first_failed_attempt_replaced=False, independent_claim_review='PENDING', model_inference_by_aggregator=False,
        job_results={'source-contracts': source_job_result, 'native-entrypoint': native_job_result,
                     'actual-qwen': matrix_job_result})
    for name, result in report['job_results'].items():
        if result != 'success':
            report['errors'].append('Original job ' + name + ' did not succeed: ' + str(result))
    try:
        validate_source_proof(source_proof, campaign, digest, source)
    except Exception as exc:
        report['errors'].append('common source proof: ' + type(exc).__name__ + ': ' + str(exc))
    expected = {artifact_name(source, c) for c in COHORTS}
    found = {p.name for p in artifacts.iterdir()} if artifacts.is_dir() else set()
    for name in sorted(expected - found):
        report['errors'].append('Missing first cohort artifact: ' + name)
    for name in sorted(found - expected):
        report['errors'].append('Unexpected cohort artifact: ' + name)
    for cohort in campaign['cohorts']:
        path = artifacts / artifact_name(source, cohort['id'])
        if not path.is_dir():
            report['cohorts'].append(dict(cohort_id=cohort['id'], role=cohort['role'], status='MISSING_ARTIFACT'))
            continue
        try:
            recorded = read_json(path / 'cohort-report.json')
            actual = audit_cohort(campaign, fixtures, digest, source, cohort['id'], path,
                                  execution_outcome=recorded.get('execution_outcome'))
            require(recorded == actual, 'Recorded cohort audit differs from the retained original artifacts.')
            report['cohorts'].append(actual)
            if actual['status'] != PENDING:
                report['errors'].append(cohort['id'] + ': original cohort remains FAIL')
        except Exception as exc:
            report['errors'].append(cohort['id'] + ': ' + type(exc).__name__ + ': ' + str(exc))
            report['cohorts'].append(dict(cohort_id=cohort['id'], role=cohort['role'], status='INVALID_OR_INCOMPLETE_ARTIFACT'))
    report['model_calls'] = sum(r.get('model_calls', 0) for r in report['cohorts'] if type(r.get('model_calls')) is int)
    report['observed_request_artifacts'] = sum(r.get('observed_request_artifacts', 0) for r in report['cohorts'])
    report['observed_response_artifacts'] = sum(r.get('observed_response_artifacts', 0) for r in report['cohorts'])
    report['retained_response_envelopes'] = sum(r.get('retained_response_envelopes', 0) for r in report['cohorts'])
    report['validated_response_drafts'] = sum(r.get('validated_response_drafts', 0) for r in report['cohorts'])
    report['automatic_passes'] = sum(r.get('automatic_passes', 0) for r in report['cohorts'])
    report['case_records'] = sum(len(r.get('wire_audit', [])) for r in report['cohorts'])
    report['actual_restore_receipts'] = sum(r.get('backup_restore') == 'PASS_WITHOUT_MODEL_CALL' for r in report['cohorts'])
    if (not report['errors'] and len(report['cohorts']) == 10
            and report['model_calls'] == report['observed_request_artifacts'] == report['observed_response_artifacts']
            == report['retained_response_envelopes'] == report['validated_response_drafts']
            == report['automatic_passes'] == report['case_records'] == 100 and report['actual_restore_receipts'] == 10):
        report['status'] = PENDING
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('preflight', 'prepare', 'execute', 'source-finish', 'audit', 'aggregate'))
    parser.add_argument('--campaign', type=Path, required=True)
    parser.add_argument('--campaign-sha256', required=True)
    parser.add_argument('--source-commit', required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--cohort', choices=COHORTS)
    parser.add_argument('--source-proof', type=Path)
    parser.add_argument('--artifacts', type=Path)
    parser.add_argument('--execution-outcome', choices=('success', 'failure', 'cancelled', 'skipped'))
    parser.add_argument('--source-job-result', choices=('success', 'failure', 'cancelled', 'skipped'))
    parser.add_argument('--native-job-result', choices=('success', 'failure', 'cancelled', 'skipped'))
    parser.add_argument('--matrix-job-result', choices=('success', 'failure', 'cancelled', 'skipped'))
    args = parser.parse_args(argv)
    if args.action == 'aggregate' and any(value is None for value in
            (args.source_job_result, args.native_job_result, args.matrix_job_result)):
        parser.error('aggregate requires --source-job-result, --native-job-result and --matrix-job-result')
    if args.action == 'source-finish':
        result = finish_source(ROOT, args.output, args.source_commit, args.campaign_sha256)
    else:
        campaign, fixtures, raw = load_campaign(ROOT, args.campaign, args.campaign_sha256)
        if args.action in ('preflight', 'prepare'):
            require(args.action == 'preflight' or args.cohort is not None, 'A matrix cohort is required.')
            prepare(ROOT, campaign, args.campaign_sha256, raw, args.source_commit, args.output,
                    cohort_id=args.cohort if args.action == 'prepare' else None, source_proof=args.source_proof)
            return 0
        if args.action == 'execute':
            result = execute_one(ROOT, campaign, args.campaign_sha256, args.source_commit, args.cohort, args.output)
        elif args.action == 'audit':
            result = audit_cohort(campaign, fixtures, args.campaign_sha256, args.source_commit,
                                  args.cohort, args.output, execution_outcome=args.execution_outcome)
            write_json(args.output / 'cohort-report.json', result)
        else:
            result = aggregate(campaign, fixtures, args.campaign_sha256, args.source_commit,
                               args.artifacts, args.source_proof, source_job_result=args.source_job_result,
                               native_job_result=args.native_job_result,
                               matrix_job_result=args.matrix_job_result)
            args.output.parent.mkdir(parents=True, exist_ok=True)
            write_json(args.output, result, first=True)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return int(result['status'] == 'FAIL')


if __name__ == '__main__':
    raise SystemExit(main())
