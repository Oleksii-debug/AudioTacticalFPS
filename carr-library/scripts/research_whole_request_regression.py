"""Frozen nine exposed prerequisites for the ordinary4B compact-audit successor.

The existing qualifier owns every product operation and model attempt. This
module only binds inputs, invokes one unchanged ten-case run, and audits first
artifacts. Audit/aggregate commands never import a model or call the qualifier.
"""
from __future__ import annotations

import argparse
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
           'regression-v5', 'regression-v6', 'regression-v7', 'regression-v8', 'regression-v9')
ROLES = ('REGRESSION',) * 9
QUALIFICATION_SCOPE = 'EXPOSED_REGRESSION_PREREQUISITE_ONLY'
KNOWN_CORPORA = {
    'regression-v1': 'f1dd6e3d8bb494e42bfe506db154b8642d67f17ce98578e4fcf072ce15666fbb',
    'regression-v2': '4d44aff2eada0a1dbbd60970fa100179680e41816719b1f368c5c0a5baa64945',
    'regression-v3': 'b943fa6d7c8bcb3ebe042e30f1bb72230ce839bf3d7d91e2cea2e966f559d5c2',
    'regression-v4': '353a7f6dff29e020581d43ed8be059953d65ed4efc098822cbd20f27b2a04980',
    'regression-v5': 'bc9870ffd692bf77be3b306755b48ee5c20e2a64e4c7d112147510234f065497',
    'regression-v6': '9d9f184530b52c25e9a021caae4931b92070917440dffb306efa3d65132bdefc',
    'regression-v7': '99a365f8f379d297115d98fb6e28c981fec0498a0e3fad7badecb69174d8d35f',
    'regression-v8': 'ec19c8cdfe6cba8e5a0d79f95461d92fa4806eae8862f845cfbd88b4a0a6b23d',
    'regression-v9': '8903fe34bbf9bc3271da76ed5d7cd5dda86ae144900eaa8f2439175e5e8519ac',
}
FIRST70_REVIEW = dict(path='docs/evidence/res11-local-research-answers-20261209/v8/prior-first70-independent-acceptance.json',
    sha256='1c7773127f502bc7a0d41ce7d3a88e516558034637f6c8fa36a1e60647aee51e')
WIRE4_REVIEW = dict(path='docs/release-control/evidence/plan6-first-723-20261209/independent-diagnosis/diagnosis.json',
    sha256='c91637629bbf8c66a655adc9457dd8d59b5aeb2b628a1cf86695b720a5ebc691')
WIRE4_INTAKE = dict(path='docs/release-control/evidence/plan6-first-723-20261209/root-technical-intake.json',
    sha256='3f277ad29cf6e8a32e43242d04190164fcee6d56e2b3259b591d938d14706c7b')
PRIOR_WIRE4 = dict(source_commit='7237059b645e2a57f83e4b4b672bdef45d78bc70',
    run_id=48407839613, run_attempt=1, status='FAIL', requests=70, responses=70,
    automatic_passes=21, saved_drafts=22, saved_answer_or_summary_drafts=0,
    protocol_rejections=48, saved_false_abstentions=1, backup_restores=7,
    archive_commit='5af35ab59ca1e77a529c47edf2902777985282da',
    independent_diagnosis_commit='e338beaa5e0e08510b294662593ae41fc6936154',
    independent_diagnosis_sha256=WIRE4_REVIEW['sha256'], outputs_replaced=False)
WIRE5_REVIEW = dict(path='docs/release-control/evidence/plan6-first-wire5-7aa-20261209/independent-review/independent-semantic-review.json',
    sha256='e26d21c7cf7ace6b7946acd75e734e8b70c5c1e77e1a9cc985d4b5c542093a22')
WIRE5_INTAKE = dict(path='docs/release-control/evidence/plan6-first-wire5-7aa-20261209/root-original-intake.json',
    sha256='b66814318ea65d05d615f54b7f55ea0babd4394ac36cc337b5f5a57b6bfeecee')
PRIOR_WIRE5 = dict(source_commit='7aa886498bc7093987128554f21948fa9963c599',
    run_id=48425583114, run_attempt=1, status='FAIL', requests=70, responses=70,
    automatic_passes=68, independent_accepted=59, meaning_failures=11,
    saved_drafts=70, protocol_rejections=0, backup_restores=7,
    archive_commit='cb92c3dafbb9f9ee2bc43ed27ab4e1293c60e0f7',
    independent_review_sha256=WIRE5_REVIEW['sha256'], outputs_replaced=False)
WIRE6_REVIEW = dict(path='docs/release-control/evidence/plan6-first-wire6-feb5-20261209/semantic-review-summary.json',
    sha256='773ce58b060747ac4d45e88e3af090e76a6be3ebced0c88bc0ddd93faa9234d9')
WIRE6_INTAKE = dict(path='docs/release-control/evidence/plan6-first-wire6-feb5-20261209/root-intake.json',
    sha256='dd0d2d75c22534d5d79baafa643bd76e5b6a5b6727eca80d44f99c80562a7794')
PRIOR_WIRE6 = dict(source_commit='feb5e6c937f8f46bda96fa20cba3630a329f49ed',
    run_id=48440216215, run_attempt=1, status='FAIL', requests=70, responses=70,
    automatic_passes=58, independent_accepted=53, meaning_failures=17,
    saved_drafts=70, protocol_rejections=0, backup_restores=7,
    archive_commit='5e3671eb6f09088306a3afeaedd74aacfdfd5346',
    independent_review_sha256=WIRE6_REVIEW['sha256'], outputs_replaced=False)
WIRE7_INTAKE = dict(path='docs/release-control/evidence/plan6-first-wire7-983a-20261209/root-intake.json',
    sha256='6518d50b2c11ad7b6225cd3a3a17a9b36ea809e3d7a408ee901d215f7e808d9f')
PRIOR_WIRE7 = dict(source_commit='983a7658d9aa910d5a4dcdee1db1e23cbff4b9d6',
    run_id=48450198367, run_attempt=1, status='FAIL', requests=70, responses=70,
    automatic_passes=49, independent_semantic_verdict='NOT_ASSESSED',
    saved_drafts=69, protocol_rejections=1,
    backup_restores=7,
    archive_commit='050d4d26762746964d370c14029d680ab868af5c',
    original_intake_sha256=WIRE7_INTAKE['sha256'], outputs_replaced=False)
QWEN3_INTAKE = {"path": "docs/release-control/evidence/plan6-first-qwen3-resource-6306-20261209/root-intake.json", "sha256": "b616b4f14646a3bed166f23db9d8b55cfa93f052013b78d7b3e91646c6e76e58"}
QWEN3_REVIEW = {"path": "docs/release-control/evidence/plan6-first-qwen3-resource-6306-20261209/semantic-review-summary.json", "sha256": "91453eba59b29b85aa605f86aaec6eb776acfa801c2ca9f421218d149369e9fb"}
PRIOR_QWEN3 = {"source_commit": "6306c0c4c623851c77384517ec185875508e3ff9", "run_id": 48457470428, "run_attempt": 1, "status": "FAIL", "requests": 70, "responses": 70, "automatic_passes": 64, "independent_accepted": 61, "meaning_failures": 8, "saved_drafts": 69, "protocol_rejections": 1, "backup_restores": 7, "archive_commit": "e135aec288f2da611245e23caf6c9614f92a443a", "independent_review_sha256": "91453eba59b29b85aa605f86aaec6eb776acfa801c2ca9f421218d149369e9fb", "outputs_replaced": False}
NINE_CAPTURE = {"path": "docs/evidence/res11-local-research-answers-20261209/v13/prior-nine-cohort-capture.json", "sha256": "553045981b5dbc71e121aeb4578a9d265aba3f22998a489a062ab424e1ea9f0d"}
PRIOR_NINE = {"source_commit": "bd277d25982bb1f6baf7d83052ab16211fc20368", "run_id": 48432969555, "run_attempt": 1, "status": "FAIL", "requests": 90, "responses": 90, "automatic_passes": 51, "validated_drafts": 57, "backup_restores": 9, "original_aggregate_artifact_id": 16352660753, "original_aggregate_artifact_sha256": "21e19c2b93c4afcb8f8a96c9754b5f19415576a076894c50ad35cadc7bbc5e53", "original_manifest_sha256": "a179c0ce289c7af03dd4bd752fc7ba39a8a0ef7fa7168b9c62b9ead3a19b1345", "outputs_replaced": False}
REASONED_INTAKE = {"path":"docs/release-control/evidence/plan6-first-reasoned-sourcefix-0ffaf-20261209/root-intake.json","sha256":"2e0af1d1cbd62d8f1ebaa9a2cb8bfb830047c41aec8a8d0bc79645da03441374"}
REASONED_REVIEWS = [{"path":"docs/release-control/evidence/plan6-first-reasoned-sourcefix-0ffaf-20261209/independent-review-v1-v5.json","sha256":"21c1087801d0038fefe1a165fb285e511411a615c40572067f75cae33f7cde94"},{"path":"docs/release-control/evidence/plan6-first-reasoned-sourcefix-0ffaf-20261209/independent-review-v6-v9.json","sha256":"e84784a08c1899d81e845a10b180282943d6d29b11658c606104d6ee0415edf4"}]
PRIOR_REASONED = {"source_commit":"0ffaf1c895e7e71aeb9b3b23def407e016275fd7","run_id":48469461751,"run_attempt":1,"status":"FAIL","requests":90,"responses":90,"automatic_passes":85,"independent_accepted":78,"meaning_failures":12,"saved_drafts":90,"protocol_rejections":0,"backup_restores":9,"archive_commit":"5d6f49208e4d99748da9fd164654cd12a6fbe3d1","original_intake_sha256":"2e0af1d1cbd62d8f1ebaa9a2cb8bfb830047c41aec8a8d0bc79645da03441374","independent_review_sha256":["21c1087801d0038fefe1a165fb285e511411a615c40572067f75cae33f7cde94","e84784a08c1899d81e845a10b180282943d6d29b11658c606104d6ee0415edf4"],"outputs_replaced":False}
MOE_INTAKE = {"path":"docs/release-control/evidence/plan6-first-moe-e68ea-20261210/complete-original-intake.json","sha256":"37c8356c0ab88869eed19779d6f25b4add1720758f9a8a953d443589517a4d08"}
MOE_REVIEW = {"path":"docs/release-control/evidence/plan6-first-moe-e68ea-20261210/independent-first90-review.json","sha256":"733646f15a8156573c3f74ef2fafeb0dcdf026c25954b5711c6b40f9fd443b97"}
PRIOR_MOE = {"source_commit":"e68ea3e1e909eba6a05a8ab0be795bd353012e93","run_id":48479765022,"run_attempt":1,"status":"FAIL","model":"qwen3-30b-a3b-instruct-2507-iq3_xxs","requests":90,"responses":90,"automatic_passes":79,"independent_accepted":76,"meaning_failures":14,"backup_restores":9,"archive_commit":"66784d23df91a03451298dadf8a65e753c28da23","original_intake_sha256":"37c8356c0ab88869eed19779d6f25b4add1720758f9a8a953d443589517a4d08","independent_review_sha256":"733646f15a8156573c3f74ef2fafeb0dcdf026c25954b5711c6b40f9fd443b97","outputs_replaced":False}
V15_INTAKE = {"path": "docs/evidence/proof-48492143013/intake.json", "sha256": "a7d459e1dbba2f013b57e51701b78b584722732831ba81c8d1645902e91d98c2"}
V15_INDEX = {"path": "docs/evidence/proof-48492143013/archive-index.json", "sha256": "5702654771936ccf6274845dbe4db49f3461d713cc6c422fd9aa632d539539d4"}
V15_REVIEWS = [{"path": "docs/evidence/proof-48492143013/independent-v1-v5.json", "sha256": "200a343fb0192a9b4904a7399085ca4a91bb1a7c2252947cb4ca2e6c68a070f3"}, {"path": "docs/evidence/proof-48492143013/independent-v6-v9.json", "sha256": "f7c40895307b92b7f25c0b0d3d3deb409a1a86e2d50774f31c49552aa923634d"}]
V15_MECHANICAL = {"path": "docs/evidence/proof-48492143013/root-mechanical.json", "sha256": "708621b46181a55992135350ee0a99df094db4a3a2c814b574b30d36c0ae8e0b"}
V15_MANIFEST = {"path": "docs/evidence/res11-local-research-answers-20261209/v15/proof-regression-prerequisites.json", "sha256": "556b91e7d7b283842d349c16659965dac33ae630398a21a2624777b360a1f38d"}
PRIOR_V15 = {"source_commit": "ccd236b46335faa05647689a0dedecb7b6124e36", "run_id": 48492143013, "run_attempt": 1, "status": "FAIL", "model": "qwen3-4b-instruct-2507-q8_0", "requests": 90, "responses": 90, "automatic_passes": 86, "independent_accepted": 83, "meaning_failures": 7, "saved_drafts": 90, "protocol_rejections": 0, "backup_restores": 9, "archive_commit": "71bf791b5ab0b83d728f69b97068b089f75d99bd", "original_intake_sha256": "a7d459e1dbba2f013b57e51701b78b584722732831ba81c8d1645902e91d98c2", "archive_index_sha256": "5702654771936ccf6274845dbe4db49f3461d713cc6c422fd9aa632d539539d4", "independent_review_sha256": ["200a343fb0192a9b4904a7399085ca4a91bb1a7c2252947cb4ca2e6c68a070f3", "f7c40895307b92b7f25c0b0d3d3deb409a1a86e2d50774f31c49552aa923634d"], "mechanical_review_sha256": "708621b46181a55992135350ee0a99df094db4a3a2c814b574b30d36c0ae8e0b", "original_manifest_sha256": "556b91e7d7b283842d349c16659965dac33ae630398a21a2624777b360a1f38d", "outputs_replaced": False}
SOURCE_LABEL_CHANGE = {"source_pr": 3770, "source_commit": "ee3c83dbea134f81682584512688187ebeee8bf3", "fields": ["title", "edition"], "combined_source_and_label_bytes": 24000, "max_sources": 32, "private_notes_or_locators_disclosed": False, "ordinary_consent_discloses_labels": True, "frozen_catalog_metadata_binding": True}
PROTOCOL_CHANGE = {"previous_draft_schema": "carr-research-draft/6", "draft_schema": "carr-research-draft/7", "audit_fields": ["reasoning", "verdict"], "reasoning_max_chars": 800, "verdicts": ["answer", "abstain"], "whole_response_validation_before_verdict": True, "stored_draft_schema": "carr-research-draft/1", "provider_model_runtime_unchanged": True, "strict_text_validation_unchanged": True, "findings_and_source_bounds_unchanged": True}
RESOURCE_CHANGE = dict(previous_claims=33, claims=33, max_sources=32,
    max_output_tokens=1536, parsed_output_bytes=24000,
    reason='At most 33 directly displayed findings after a bounded whole-original-request audit; no second inference or rewritten question.')
PENDING = 'AUTOMATIC_CHECKS_PASS_PENDING_INDEPENDENT_CLAIM_REVIEW'
POLICY_SHA256 = 'e610692c6a5bf65c2d2ddddfc654d88641fb12c09ca002b003a27e67c5ad89fc'
RESEARCH_WIRE = dict(draft_schema='carr-research-draft/7',
                     assessment_reference='whole_original_request_reasoned_verdict', max_output_tokens=1536)
SERVER_PARAMETERS = ('--host 127.0.0.1 --port 18089 --ctx-size 4096 --threads 2 '
                     '--n-gpu-layers 0 --temp 0 --seed 42 --n-predict 1536')
MODEL_FILENAME = 'Qwen_Qwen3-4B-Instruct-2507-Q8_0.gguf'
MODEL_IDENTITY = {
    "name": "qwen3-4b-instruct-2507-q8_0",
    "server_version": "6000 (4762ad73)",
    "runtime_sha256": "66244356dd242ae3a2510929ec4a840db65a3f9e7ad712918dbf02a266badfa5",
    "server_executable_sha256": "00382ff58f97161117b86630fcd87991d8b2345ca49e88defcd358ba9b4f9481",
    "weight_sha256": [
        "260b5b5b6ad73e44df81a43ea1f5c11c37007b6bac18eb3cd2016e8667c19662"
    ],
    "server_parameters": "--host 127.0.0.1 --port 18089 --ctx-size 4096 --threads 2 --n-gpu-layers 0 --temp 0 --seed 42 --n-predict 1536",
    "server_n_predict": 1536
}
CHECKS = {'status', 'required_substrings', 'forbidden_substrings',
          'every_claim_has_current_source', 'expected_fact_sources_referenced', 'abstention_has_no_claims'}
INVENTORY_PATHS = ('src', 'bootstrap', 'scripts', 'tests/research', 'tests/reader',
    'tests/citations', 'tests/storage', 'tests/catalog', 'tests/ui', 'packaging',
    'tests/e2e/test_provider_research_schema.py', 'tests/e2e/test_provider_capabilities.py',
    'docs/evidence/res11-local-research-answers-20261209',
    '../.github/workflows/res11-local-research-answers.yml',
    '../.github/workflows/res11-source-group-research.yml',
    '../.github/workflows/res11-part-grounded-research.yml',
    '../.github/workflows/res11-whole-request-research.yml',
    '../.github/workflows/res11-request-scope-research.yml',
    '../.github/workflows/res11-qwen3-research-regression.yml',
    '../.github/workflows/res11-reasoned-research-regression.yml',
    '../.github/workflows/res11-moe-research-regression.yml',
    '../.github/workflows/res11-proof-research-regression.yml',
    '../.github/workflows/res11-decision-research-regression.yml')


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
    require(campaign['schema'] == 'carr-whole-request-research-regressions/1', 'Unknown campaign schema.')
    cohorts = campaign['cohorts']
    require(tuple(c['id'] for c in cohorts) == COHORTS and tuple(c['role'] for c in cohorts) == ROLES,
            'Require exactly nine exposed regressions; no untouched claim is allowed.')
    require(len({c['sha256'] for c in cohorts}) == 9 and all(c['case_count'] == 10 for c in cohorts),
            'Every ten-case cohort needs a distinct frozen identity.')
    schedule = campaign['schedule']
    require(schedule['kind'] == 'fixed_nine_regression_matrix'
        and schedule['fail_fast'] is False and schedule['automatic_retry'] is False
        and schedule['max_parallel'] == 7 and schedule['cases_per_cohort'] == 10
        and schedule['maximum_first_dispatches'] == 90
        and schedule['maximum_restore_receipts'] == 9
        and schedule['qualifier_seconds_per_cohort'] == 3600
        and schedule['process_wrapper_seconds_per_cohort'] == 3630
        and schedule['kill_grace_seconds'] == 30
        and schedule['inference_step_minutes'] == 65 and schedule['job_minutes'] == 90
        and schedule['maximum_sum_of_qualifier_seconds'] == 32400,
        'The declared finite cohort partition changed.')
    require(campaign['preserved_product_bounds'] == dict(local_llm_total_seconds=600,
        io_seconds=30, parsed_output_bytes=24000, claims=33),
        'The explicit whole-request resource bounds changed.')
    require(campaign['research_wire'] == RESEARCH_WIRE,
            'The whole-request wire protocol or approved research output budget changed.')
    require(campaign['model']['server_parameters'] == SERVER_PARAMETERS
            and campaign['model']['server_n_predict'] == 1536,
            'The research server cap or frozen execution parameters changed.')
    require(campaign['model'] == MODEL_IDENTITY,
            'The single fixed Qwen3 resource or approved b6000 runtime identity changed.')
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
    preserved = campaign['preserved_evidence']
    require(len({item['path'] for item in preserved}) == len(preserved)
            and any(item['path'] == FIRST70_REVIEW['path']
                    and item['sha256'] == FIRST70_REVIEW['sha256'] for item in preserved),
            'The original complete first70 independent review bytes must remain bound.')
    for required in (WIRE4_REVIEW, WIRE4_INTAKE):
        require(any(item['path'] == required['path'] and item['sha256'] == required['sha256']
                    for item in preserved),
                'The complete original wire4 failure and independent diagnosis must remain bound.')
    require(campaign['prior_wire4_first70'] == PRIOR_WIRE4,
            'The original wire4 first70 failure may not be replaced or relabelled.')
    for required in (WIRE5_REVIEW, WIRE5_INTAKE):
        require(any(item['path'] == required['path'] and item['sha256'] == required['sha256']
                    for item in preserved),
                'The complete original wire5 failure and independent review must remain bound.')
    require(campaign['prior_wire5_first70'] == PRIOR_WIRE5,
            'The original wire5 first70 failure may not be replaced or relabelled.')
    for required in (WIRE6_REVIEW, WIRE6_INTAKE):
        require(any(item['path'] == required['path'] and item['sha256'] == required['sha256']
                    for item in preserved),
                'The complete original wire6 failure and independent review must remain bound.')
    require(campaign['prior_wire6_first70'] == PRIOR_WIRE6,
            'The original wire6 first70 failure may not be replaced or relabelled.')
    require(any(item['path'] == WIRE7_INTAKE['path'] and item['sha256'] == WIRE7_INTAKE['sha256']
                for item in preserved),
            'The complete original wire7 failure and intake must remain bound.')
    require(campaign['prior_wire7_first70'] == PRIOR_WIRE7,
            'The original wire7 first70 failure may not be replaced or relabelled.')
    for required in (QWEN3_INTAKE, QWEN3_REVIEW):
        require(any(item['path'] == required['path'] and item['sha256'] == required['sha256']
                    for item in preserved),
                'The complete first Qwen3 original failure and independent review must remain bound.')
    require(campaign['prior_qwen3_first70'] == PRIOR_QWEN3,
            'The original Qwen3 first70 failure may not be replaced or relabelled.')
    require(any(item['path'] == NINE_CAPTURE['path'] and item['sha256'] == NINE_CAPTURE['sha256']
                for item in preserved),
            'The original completed nine-cohort failure and exposure must remain bound.')
    require(campaign['prior_nine_cohorts'] == PRIOR_NINE,
            'The original nine-cohort first failure may not be replaced or relabelled.')
    for required in (REASONED_INTAKE, *REASONED_REVIEWS):
        require(any(item['path'] == required['path'] and item['sha256'] == required['sha256']
                    for item in preserved),
                'The complete original reasoned first90 failure and both independent reviews must remain bound.')
    require(campaign['prior_reasoned_first90'] == PRIOR_REASONED,
            'The original reasoned first90 failure may not be replaced or relabelled.')
    for required in (MOE_INTAKE, MOE_REVIEW):
        require(any(item['path'] == required['path'] and item['sha256'] == required['sha256']
                    for item in preserved),
                'The complete first30B originals and final independent review must remain bound.')
    require(campaign['prior_moe_first90'] == PRIOR_MOE,
            'The original first30B failure may not be replaced or relabelled.')
    for required in (V15_INTAKE, V15_INDEX, *V15_REVIEWS, V15_MECHANICAL, V15_MANIFEST):
        require(any(item['path'] == required['path'] and item['sha256'] == required['sha256']
                    for item in preserved),
                'The complete original V15 first90 failure, index and independent reviews must remain bound.')
    require(campaign['prior_v15_first90'] == PRIOR_V15,
            'The original V15 first90 failure may not be replaced or relabelled.')
    require(campaign['source_label_change'] == SOURCE_LABEL_CHANGE,
            'Authenticated title and edition labels need the exact reviewed request and consent scope.')
    require(campaign['protocol_change'] == PROTOCOL_CHANGE,
            'The reasoned-verdict wire change must retain its fixed scope and bounds.')
    for item in preserved:
        bound_file(root, item)
    require(campaign['qualification_scope'] == QUALIFICATION_SCOPE
            and campaign['fresh_cases'] == 0 and campaign['production_acceptance'] is False,
            'Exposed prerequisites must never claim untouched or product acceptance.')
    require(campaign['resource_change'] == RESOURCE_CHANGE,
            'The explicit whole-request resource change is not the reviewed bound.')
    require({c['id']: c['sha256'] for c in cohorts} == KNOWN_CORPORA,
            'An exposed original corpus or label changed.')
    prior = campaign['prior_first70']
    require(prior['source_commit'] == '0aabd47d669eb08b510648dc3fe7056c9815f007'
            and prior['run_id'] == 48391975356 and prior['status'] == 'FAIL'
            and prior['independent_accepted'] == 51 and prior['automatic_passes'] == 58
            and prior['requests'] == prior['responses'] == 70
            and prior['archive_commit'] == '0cb559abcc5c91665ead0df5a7a0b4af38d3f6ef'
            and prior['independent_review_sha256'] == '1c7773127f502bc7a0d41ce7d3a88e516558034637f6c8fa36a1e60647aee51e'
            and prior['outputs_replaced'] is False,
            'The complete original first70 failure must remain explicit and immutable.')
    return campaign, fixtures, raw


def current_source(root, expected):
    actual = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=root, text=True).strip()
    require(actual == expected and re.fullmatch('[0-9a-f]{40}', actual), 'Wrong source checkout.')
    subprocess.run(['git', 'diff', '--exit-code'], cwd=root, check=True)
    require(os.environ.get('GITHUB_RUN_ATTEMPT', '1') == '1', 'Campaign rerun attempts are refused.')
    return actual


def inventory(root):
    names = subprocess.check_output(['git', 'ls-files', '-z', '--', *INVENTORY_PATHS], cwd=root).decode().split('\0')
    result = {name: sha256(read_raw(root / name, allow_empty=True)).hexdigest() for name in names if name}
    require(result and 'scripts/research_whole_request_regression.py' in result, 'Incomplete campaign source inventory.')
    return result


def binding(campaign, digest, source, cohort):
    return dict(campaign_id=campaign['campaign_id'], campaign_sha256=digest, source_commit=source,
        cohort_id=cohort['id'], role=cohort['role'], fixture_sha256=cohort['sha256'],
        policy_sha256=campaign['policy']['sha256'], source_components=campaign['source_components'],
        service_sha256=campaign['source_components']['prompt']['files']['src/carr_library/research/local_answers.py']['sha256'],
        qualifier_sha256=campaign['source_components']['qualifier']['files']['scripts/qualify_local_research_answers.py']['sha256'],
        prompt_sha256_by_language_and_mode=campaign['prompt_sha256_by_language_and_mode'],
        model=campaign['model'], qualifier_seconds=3600, maximum_model_calls=10,
        wire_protocol='carr-research-draft/7', max_output_tokens=1536, automatic_retry=False,
        qualification_scope=QUALIFICATION_SCOPE, production_acceptance=False, first_failed_attempt_replaced=False)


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
            and proof['campaign_sha256'] == digest and proof['source_components'] == campaign['source_components'],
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
            source_components=campaign['source_components'], ancestry_receipts=ancestry(campaign, source, output),
            regression_corpus_sha256=dict(KNOWN_CORPORA), qualification_scope=QUALIFICATION_SCOPE,
            production_acceptance=False,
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
        MODEL_FILENAME: expected['weight_sha256'][0]}, 'Actual model input hashes changed.')
    after = read_raw(output / 'model-after.txt').decode().splitlines()
    require(len(after) == 2 and all(line.endswith(': OK') for line in after)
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
            'The selected whole-request protocol or typed output budget changed.')
    profile = ProviderProfile('qualified-public-qwen', 'Existing approved local Qwen',
        'openai-compatible', 'http://127.0.0.1:18089/v1', model, ('llm',), local=True)
    wire = dict(model=model, stream=False,
        messages=[dict(role='system', content=request.system_text), dict(role='user', content=request.text)],
        response_format=dict(type='json_object', schema=decode(request.response_schema)),
        max_tokens=request.max_output_tokens)
    return wire, request.fingerprint(profile)


def audit_cohort(campaign, fixtures, digest, source, cohort_id, output, *, execution_outcome):
    cohort = next(c for c in campaign['cohorts'] if c['id'] == cohort_id)
    expected = binding(campaign, digest, source, cohort)
    report = dict(schema='carr-whole-request-regression-cohort-audit/1', **expected, status='FAIL',
        execution_outcome=execution_outcome, errors=[], wire_audit=[], model_calls=None,
        observed_request_artifacts=0, retained_response_envelopes=0, automatic_passes=0,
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
        case_check(lambda: require(type(calls) is int and calls in (0, 1), 'Missing or invalid attempt count.'), 'attempt count')
        request_path, response_path = directory / 'request.json', directory / 'response.json'
        if calls == 0:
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
                    selected_wire, fingerprint = retained_research_request(raw_input, frozen, campaign['model']['name'])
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
                case_check(verify_request, 'request identity')
        elif calls == 1:
            wire['status'] = 'ATTEMPT_RECORD_INCOMPLETE'
            case_errors.append('An attempted case has no recorded request.')
            errors.append(frozen['id'] + ': An attempted case has no recorded request.')
        if response_path.exists():
            response_raw = case_check(lambda: read_raw(response_path), 'original response')
            if response_raw is not None:
                wire['response_artifact_sha256'] = sha256(response_raw).hexdigest()
                wire['status'] = 'RESPONSE_RECORDED' if request_path.exists() else 'RESPONSE_WITHOUT_REQUEST'
                def verify_envelope():
                    response = decode(response_raw)
                    choice, = response['choices']
                    require(choice['message']['role'] == 'assistant'
                        and type(choice['message']['content']) is str and choice['message']['content'],
                        'A retained response is not a completed model envelope.')
                    require(request_path.exists() and calls == 1, 'Response has no exact first request attempt.')
                    report['retained_response_envelopes'] += 1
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
        and report['observed_request_artifacts'] == report['retained_response_envelopes'] == 10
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
    return report


def artifact_name(source, cohort_id):
    return 'res11-reasoned-cohort-' + source + '-' + cohort_id


def aggregate(campaign, fixtures, digest, source, artifacts, source_proof, *, source_job_result, matrix_job_result):
    report = dict(schema='carr-whole-request-regression-result/1', campaign_id=campaign['campaign_id'],
        qualification_scope=QUALIFICATION_SCOPE, fresh_cases=0, production_acceptance=False,
        source_commit=source, campaign_sha256=digest, source_components=campaign['source_components'],
        policy_sha256=campaign['policy']['sha256'], prompt_sha256_by_language_and_mode=campaign['prompt_sha256_by_language_and_mode'],
        status='FAIL', maximum_model_calls=90, maximum_restore_receipts=9, cohorts=[], errors=[], automatic_retry=False,
        first_failed_attempt_replaced=False, independent_claim_review='PENDING', model_inference_by_aggregator=False,
        job_results={'source-contracts': source_job_result, 'actual-qwen': matrix_job_result})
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
    report['retained_response_envelopes'] = sum(r.get('retained_response_envelopes', 0) for r in report['cohorts'])
    report['automatic_passes'] = sum(r.get('automatic_passes', 0) for r in report['cohorts'])
    report['case_records'] = sum(len(r.get('wire_audit', [])) for r in report['cohorts'])
    report['actual_restore_receipts'] = sum(r.get('backup_restore') == 'PASS_WITHOUT_MODEL_CALL' for r in report['cohorts'])
    if (not report['errors'] and len(report['cohorts']) == 9
            and report['model_calls'] == report['observed_request_artifacts'] == report['retained_response_envelopes']
            == report['automatic_passes'] == report['case_records'] == 90 and report['actual_restore_receipts'] == 9):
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
    parser.add_argument('--matrix-job-result', choices=('success', 'failure', 'cancelled', 'skipped'))
    args = parser.parse_args(argv)
    if args.action == 'aggregate' and (args.source_job_result is None or args.matrix_job_result is None):
        parser.error('aggregate requires both --source-job-result and --matrix-job-result')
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
                               matrix_job_result=args.matrix_job_result)
            args.output.parent.mkdir(parents=True, exist_ok=True)
            write_json(args.output, result, first=True)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return int(result['status'] == 'FAIL')


if __name__ == '__main__':
    raise SystemExit(main())
