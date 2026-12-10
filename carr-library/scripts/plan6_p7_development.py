"""One first, finite P7 joint-score collection on the immutable old 384 pairs.

No held-out corpus, fitting, grid, automatic retry, product qualification or
default activation. Resource acquisition is a separate, explicitly invoked job.
"""
from collections import Counter
from contextlib import ExitStack
from hashlib import sha1, sha256
import argparse
import importlib.metadata
import json
import math
import os
from pathlib import Path
import platform
import re
import subprocess
from tempfile import NamedTemporaryFile
from time import monotonic, perf_counter
from unittest.mock import patch

from carr_library import semantic_p7 as candidate
from carr_library import semantic_p7_registry as registry

ROOT = Path(__file__).resolve().parents[1]
REPOSITORY = ROOT.parent
FIXTURE = 'tests/search/fixtures/res11_threshold_calibration_uk_en_sk.json'
FIXTURE_SHA256 = '3c509f5fd0d5d877807eea942dbe8bc8527828d33e37e518f5bee6e5883cf683'
OLD_DIRECTORY = 'docs/release-control/evidence/plan6-first-p4-development-20261209/first029cf/'
OLD_FEATURES = OLD_DIRECTORY + 'features.json'
OLD_FEATURES_SHA256 = '3f415d80e5ef7f9a9471e3f3e34b93e01906930544d0e6419c9dfc7a5da367bb'
OLD_SELECTION = OLD_DIRECTORY + 'selection.json'
OLD_SELECTION_SHA256 = 'd163b4fc8aa04e00375fdb487d12e6ade78240c89d056a2bcb2d6245d2c8cdce'
PRIOR_P5_DIRECTORY = 'docs/release-control/evidence/plan6-first-p5-development-20261209/first13ebb/'
PRIOR_P5_FEATURES = PRIOR_P5_DIRECTORY + 'features.json'
PRIOR_P5_FEATURES_SHA256 = '1bccebdca32d41e923de8ad0aa059bb16273085d190619f15e10a621447f96c5'
PRIOR_P5_SELECTION = PRIOR_P5_DIRECTORY + 'selection.json'
PRIOR_P5_SELECTION_SHA256 = '0bf7d019e2f429a5fcfb6d2648113adb317dbb62d3cdcfdf1a42ffb1895a21ae'
PRIOR_P5_MODEL_IDENTITY = '7f6b158a51e1e7de0087ecd6f929c8376aeaf6bb4d1025517e93f0016f2bd6b9'
METADATA_RECEIPT = 'docs/release-control/evidence/plan6-first-p6-publisher-metadata-20261209/receipt-from-job-log.json'
PRIOR_P6_DIRECTORY = 'docs/release-control/evidence/plan6-first-p6-development-20261209/first95f4/'
PRIOR_P6_FEATURES = PRIOR_P6_DIRECTORY + 'features.json'
PRIOR_P6_FEATURES_SHA256 = '5eb5b11e237889dcf4fe4085f87af90eb21204477d15a95b64020bd2cc4b937b'
PRIOR_P6_SELECTION = PRIOR_P6_DIRECTORY + 'selection.json'
PRIOR_P6_SELECTION_SHA256 = 'ee84018f50f2abeb12e318156957ea23178c63283c6a331244a7df357f8d23c9'
PRIOR_P6_MODEL_IDENTITY = '414d59cc51b912b1d36504a0632b3bc829b0672dd7db8ce6024e1a75fe75a2c0'
PRIOR_P6_REPLAY = 'docs/release-control/evidence/plan6-first-p6-ordinary-20261209/firstff4a/selected-product-replay.json'
PRIOR_P6_REPLAY_SHA256 = '855c9498947c49c17eb87183b482d898eb1af0397d38a28561c4e6388f964d8e'
PRIOR_P6_QUALIFICATION = 'docs/release-control/evidence/plan6-first-p6-ordinary-20261209/firstff4a/p6-regression-qualification.json'
PRIOR_P6_QUALIFICATION_SHA256 = 'd685eb3271fb67078ad584f6ae25a14a3399770cbe4ea0170c54a42d20022cb5'
PRIOR_P6_DIAGNOSTIC = 'docs/release-control/evidence/plan6-first-p6-native-diagnostic-20261209/first5ade/native-diagnostic.json'
PRIOR_P6_DIAGNOSTIC_SHA256 = '6058ffbe05c8f9a14e1675a2159effea8dae97b7c9dac7d29bd03290ac4dfac8'
GRAPH_INSPECTION_RECEIPT = 'docs/release-control/evidence/plan6-first-p6-graph-inspection-20261209/graph-inspection.json'
GRAPH_INSPECTION_SHA256 = '18fc2d7caef82ffbeba3acebd85c911023ea7903739fdfd02aa4575a5f69039b'
PROSPECTIVE_SELECTION = 'docs/acceptance/res11-p7-development-20261209/resource-selection.json'
PROSPECTIVE_SELECTION_SHA256 = '8a8dbc09a55a8b6ac846d8411d25c9c057103832bcf3f669808c00abb6847e90'
FROZEN_PREREQUISITES = (
    ('graph_inspection_receipt_sha256', GRAPH_INSPECTION_RECEIPT, GRAPH_INSPECTION_SHA256),
    ('prospective_selection_sha256', PROSPECTIVE_SELECTION, PROSPECTIVE_SELECTION_SHA256),
    ('prior_p6_replay_sha256', PRIOR_P6_REPLAY, PRIOR_P6_REPLAY_SHA256),
    ('prior_p6_qualification_sha256', PRIOR_P6_QUALIFICATION, PRIOR_P6_QUALIFICATION_SHA256),
    ('prior_p6_native_diagnostic_sha256', PRIOR_P6_DIAGNOSTIC, PRIOR_P6_DIAGNOSTIC_SHA256),
)
PROTOCOL = 'docs/acceptance/res11-p7-development-20261209/PROTOCOL.json'
WORKFLOW = '.github/workflows/res11-p7-joint-development.yml'
DEADLINE = 1200.0
MAX_REPORT_BYTES = 4 * 1024 * 1024


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(',', ':'), allow_nan=False).encode('utf-8')


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read_bytes(path, maximum=MAX_REPORT_BYTES, *, allow_empty=False):
    require(path.is_file() and not path.is_symlink(), 'Missing regular P7 input: ' + str(path))
    require((0 if allow_empty else 1) <= path.stat().st_size <= maximum, 'P7 input exceeds its fixed byte bound.')
    value = path.read_bytes()
    require((0 if allow_empty else 1) <= len(value) <= maximum, 'P7 input changed size during reading.')
    return value


def decode(raw):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            require(key not in result, 'Duplicate P7 JSON key: ' + key)
            result[key] = value
        return result

    def numeric(value):
        number = float(value)
        require(math.isfinite(number), 'Nonfinite P7 JSON number.')
        return number

    value = json.loads(raw, object_pairs_hook=unique, parse_float=numeric,
        parse_constant=lambda value: (_ for _ in ()).throw(ValueError('Nonfinite P7 JSON literal.')))
    canonical(value)
    return value


def protocol():
    return {
        "acceptance_policy_sha256": "09aea2fd80e0b92ba57e8af4f9a698e22bbce0bc4683de2db7d3f31082282d62",
        "acquisition": {
            "bundle_bytes": registry.BUNDLE_BYTES,
            "external_hard_timeout_seconds": 330,
            "hard_bound": "The frozen Windows workflow must supervise the acquisition process with a hard timeout and retain the original INCOMPLETE receipt/partial files and separate supervisor outcome on termination.",
            "helper_cooperative_deadline_seconds": 300,
            "model_loads_or_calls": 0,
            "overwrite": False,
            "resource_policy": "Only the exact six publisher files and revision in the sealed registry; verify all bytes before any inference import/load.",
            "retries": False,
        },
        "architecture": "Use one full original query/exact-window GTE multilingual ranking logit; preserve P3 default, P4/P5/P6 history, lexical OR, whole-query gates, first4 anchors, source authorization and final ordering.",
        "candidate": candidate.descriptor(),
        "collection": {
            "catalog_query_floor": 0.435,
            "deadline_seconds_including_load_validation_cleanup": DEADLINE,
            "external_hard_timeout_seconds": 1230,
            "ineligible_pairs": "Also retain their first diagnostic raw joint scores; they never enter selected-scope admission or the eligible document maximum.",
            "maximum_eligible_anchors_in_future_runtime": 4,
            "model_initializations": 1,
            "native_batch": 1,
            "native_isolation": "Required external existing Windows native before/after/cleanup proofs; Python blocking alone is not OS isolation.",
            "order": "Original query-major/source-minor order, one original source window per scope.",
            "padding": False,
            "pair_limit_with_specials": 512,
            "planned_native_pairs": 384,
            "pre_inference_validation": "All384 complete pair encodings are validated before the first score; runtime revalidates every pair before its native call.",
            "python_socket_policy": "BLOCKED",
            "score_every_original_pair": True,
            "selected_query_and_hit_floor": 0.25,
            "timing": "Retain first full scorer-call milliseconds and full collection/load time; these are DEVELOPMENT observations, not product p95 qualification.",
            "truncation": False,
        },
        "counts": {
            "negative": 348,
            "original_negative": 192,
            "positive": 36,
            "positive_per_language": 12,
            "queries": 24,
            "scopes": 384,
            "sources": 16,
            "wrong_edition": 156,
        },
        "empirical_risks": [
            "Publisher multilingual capability does not establish this product's Ukrainian, English or Slovak acceptance.",
            "Raw ranking logits are not answerability probabilities; one global positive-only cutoff may remain infeasible.",
            "At most4 serial CPU pairs must later pass unchanged complete ordinary-search p95<=2000ms; development timings do not establish that gate.",
        ],
        "fixture_sha256": FIXTURE_SHA256,
        "forbidden": [
            "No exposed v1-v4 input or label calibration.",
            "No fresh-v5 authoring or execution.",
            "No default activation, package installation, Torch, remote code or automatic download.",
            "No model/grid retry or selective denominator.",
        ],
        "metadata_archive_commit": "528a4d7e18c4cfd976f6739b724c1c86196a0682",
        "metadata_only_capture_is_model_qualification": False,
        "metadata_receipt": {
            "path": METADATA_RECEIPT,
            "sha256": registry.manifest()['metadata_provenance']['original_receipt_sha256'],
        },
        "metadata_source_commit": registry.manifest()['metadata_provenance']['source_commit'],
        "model_choice": {
            "single_candidate": True,
            "publisher": "onnx-community/gte-multilingual-reranker-base",
            "revision": "5807a06097ed1e68331fec2201751ccaf356d96b",
            "official_base": "Alibaba-NLP/gte-multilingual-reranker-base",
            "graph_path": "onnx/model_uint8.onnx",
            "graph_sha256": "42593339249e2d0c3e3e0a28fe12c0b099d78ebc594e6d710db00d941580063f",
            "basis": "One prospectively selected publisher UINT8 graph at the same immutable revision and exact graph byte size as P6. Same-reader metadata resolves all50 quantized MatMulInteger operand pairs as UINT8/UINT8. This changes only the authenticated graph resource and new identity; no model or threshold sweep.",
            "prospective_selection_path": PROSPECTIVE_SELECTION,
            "prospective_selection_sha256": PROSPECTIVE_SELECTION_SHA256,
            "numeric_or_hardware_cause": "NOT_ESTABLISHED_BY_STRUCTURAL_INSPECTION",
            "official_model_card": "https://huggingface.co/Alibaba-NLP/gte-multilingual-reranker-base",
            "derivative_tree": "https://huggingface.co/onnx-community/gte-multilingual-reranker-base/tree/5807a06097ed1e68331fec2201751ccaf356d96b",
            "quality_claim": False,
        },
        "next": [
            "Independent immutable source/resource review, then one finite old384 collection.",
            "Independent arithmetic over original first outputs.",
            "Freeze tau and explicit P7 runtime/profile; ordinary384 and all old/exposed regressions.",
            "Only after unchanged prerequisites pass, independently freeze fresh qualification.",
            "Production activation remains a separate required accepted product step.",
        ],
        "old_feature_source": "029cf0d5b2d96f5f927485bd6c7d32fbc23bdf66",
        "old_features_sha256": OLD_FEATURES_SHA256,
        "old_model_identity": "5d1d26d946cfc8068133cdc0239b7f47cc31e346bc400ddcb48a494adb7880d8",
        "old_selection_sha256": OLD_SELECTION_SHA256,
        "prior_p5_development": {
            "admitted": 65,
            "admitted_negative": 29,
            "attempt": 1,
            "cutoff_hex": "-0x1.7735e60000000p+2",
            "features_sha256": PRIOR_P5_FEATURES_SHA256,
            "model_identity": PRIOR_P5_MODEL_IDENTITY,
            "outputs_replaced": False,
            "rejected": 319,
            "retained_positive": 36,
            "run_id": 48429811763,
            "selection_sha256": PRIOR_P5_SELECTION_SHA256,
            "source_commit": "13ebb5f303ad571d7b6e1c285562437160563bf1",
            "used_for_new_cutoff": False,
        },
        "prior_p5_ordinary": {
            "attempt": 1,
            "independent_quality_status": "FAIL",
            "new_candidate_tuning_inputs": False,
            "original_final_qualifier": "INVALID",
            "outputs_replaced": False,
            "run_id": 48435583429,
            "source_commit": "e719f0881823f39e42c2c3159e0aa59564d800ad",
            "unchanged_fpr_gate_failures": 4,
        },
        "production_activation": False,
        "publisher_manifest": registry.manifest(),
        "quality_acceptance": "NOT_ASSESSED",
        "schema": "plan6-p7-joint-development-protocol/1",
        "selection": {
            "failure": "Retain NO_FEASIBLE_CANDIDATE or first error; never search another threshold, alter labels, retry model calls or promote this experiment.",
            "fitting": False,
            "grid": False,
            "history": {
                "p3": {
                    "admitted": 89,
                    "negative": 53,
                    "rejected": 295,
                },
                "p4": {
                    "admitted": 88,
                    "negative": 52,
                    "rejected": 296,
                },
                "p5": {
                    "admitted": 65,
                    "negative": 29,
                    "rejected": 319,
                },
                "p6": {
                    "admitted": 75,
                    "rejected": 309,
                    "negative": 39,
                },
            },
            "negative_labels_choose_tau": False,
            "original_negative_bound": 53,
            "projection": "strict lexical OR (whole cosine >= .25 AND eligible maximum joint logit >= tau)",
            "report": "All384 raw scores/anchor identities, every predicted bit, per-language/subgroup counts, cutoff witnesses and every difference from immutable P3, P4, P5 and P6.",
            "required_positive": 36,
            "required_positive_each_language": 12,
            "rule": "One shared inclusive tau = minimum raw logit over all36 fixed positive pairs; the highest cutoff retaining every positive at the scalar gate, including any lexical positive.",
        },
        "source_base": "827aab246bae78f53864f24d1c0901dd799698f8",
        "status": "FROZEN_BEFORE_FIRST_P7_MODEL_INFERENCE",
        "untouched": [
            "P3 default and profiles",
            "P4 .335 historical implementation and originals",
            "P5 source, runtime profile, first384 development and first ordinary failures",
            "P6 source, runtime profile, first384 development, first ordinary FAIL/INVALID and original native diagnostic",
            "all old/exposed labels and first failures",
            "original quality and 2000ms p95 gates",
        ],
        "window_authority": "The hash-pinned first P4 collector validated ordinary source_windows == ((0,len(original)),) for all16 sources before producing these exact old features. Every P7 record binds that same complete source window; no whole-document replacement or new segmentation.",
        "prior_p6_development": {
            "source_commit": "95f4bad3972b6ada189cb73362de92863960ada5",
            "run_id": 48443827886,
            "attempt": 1,
            "features_sha256": PRIOR_P6_FEATURES_SHA256,
            "selection_sha256": PRIOR_P6_SELECTION_SHA256,
            "model_identity": PRIOR_P6_MODEL_IDENTITY,
            "cutoff_hex": "-0x1.525e3a0000000p+1",
            "admitted": 75,
            "rejected": 309,
            "retained_positive": 36,
            "admitted_negative": 39,
            "used_for_new_cutoff": False,
            "outputs_replaced": False,
        },
        "prior_p6_ordinary": {
            "source_commit": "ff4a25f0acc23e5b6b62bc8351c54663c0f0d699",
            "run_id": 48448285043,
            "attempt": 1,
            "replay_status": "FAIL",
            "replay_path": PRIOR_P6_REPLAY,
            "replay_sha256": PRIOR_P6_REPLAY_SHA256,
            "qualification_status": "INVALID",
            "qualification_path": PRIOR_P6_QUALIFICATION,
            "qualification_sha256": PRIOR_P6_QUALIFICATION_SHA256,
            "new_cutoff_tuning_inputs": False,
            "outputs_replaced": False,
        },
        "prior_p6_native_diagnostic": {
            "source_commit": "5ade22c30fba500984320e1b0f0efedcff45cb59",
            "run_id": 48455234191,
            "attempt": 1,
            "receipt_path": PRIOR_P6_DIAGNOSTIC,
            "receipt_sha256": PRIOR_P6_DIAGNOSTIC_SHA256,
            "archive_commit": "827aab246bae78f53864f24d1c0901dd799698f8",
            "scope": "DIAGNOSTIC_ONLY",
            "quality_assessment": "NOT_PERFORMED",
            "cpu_feature_bits": "UNAVAILABLE",
            "native_kernel_dispatch": "UNAVAILABLE",
            "hardware_cause_established": False,
            "outputs_replaced": False,
        },
        "graph_inspection": registry.manifest()['graph_inspection_provenance'],
        "prospective_selection": registry.manifest()['prospective_selection'],
        "prerequisite_evidence": {
            "graph_and_selection_required_before_resource_acquisition": True,
            "graph_receipt_path": GRAPH_INSPECTION_RECEIPT,
            "graph_receipt_sha256": GRAPH_INSPECTION_SHA256,
            "original_p6_failures_bound_before_new_scores": True,
            "metadata_quality_credit": False,
        },
    }


def original_inputs():
    payloads = {}
    for name, expected in ((FIXTURE, FIXTURE_SHA256), (OLD_FEATURES, OLD_FEATURES_SHA256),
                           (OLD_SELECTION, OLD_SELECTION_SHA256),
                           (PRIOR_P5_FEATURES, PRIOR_P5_FEATURES_SHA256),
                           (PRIOR_P5_SELECTION, PRIOR_P5_SELECTION_SHA256),
                           (PRIOR_P6_FEATURES, PRIOR_P6_FEATURES_SHA256),
                           (PRIOR_P6_SELECTION, PRIOR_P6_SELECTION_SHA256)):
        raw = read_bytes(ROOT / name)
        require(sha256(raw).hexdigest() == expected, 'Only frozen original P7 development inputs are allowed: ' + name)
        payloads[name] = decode(raw)
    fixture, features, selection = (payloads[name] for name in (FIXTURE, OLD_FEATURES, OLD_SELECTION))
    p5_features, p5_selection = (payloads[name] for name in (PRIOR_P5_FEATURES, PRIOR_P5_SELECTION))
    require(p5_features['schema'] == 'plan6-p5-development-features/1'
            and p5_features['status'] == 'COMPLETE'
            and p5_features['source_commit'] == p5_selection['source_commit']
                == '13ebb5f303ad571d7b6e1c285562437160563bf1'
            and p5_features['model_identity'] == p5_selection['model_identity'] == PRIOR_P5_MODEL_IDENTITY
            and p5_features['old_features_sha256'] == OLD_FEATURES_SHA256
            and p5_features['old_selection_sha256'] == OLD_SELECTION_SHA256
            and p5_selection['schema'] == 'plan6-p5-development-selection/1'
            and p5_selection['status'] == 'CANDIDATE_REQUIRES_ACTUAL_REPLAY'
            and p5_selection['features_sha256'] == PRIOR_P5_FEATURES_SHA256
            and len(p5_features['scopes']) == len(p5_selection['predictions']) == 384
            and all(type(value) is bool for value in p5_selection['predictions']),
            'The original complete P5 development history changed.')
    p5_cutoff = finite(p5_selection['cutoff'])
    require(p5_selection['cutoff_hex'] == p5_cutoff.hex() == '-0x1.7735e60000000p+2',
            'The original P5 positive-only scalar selection changed.')
    p6_features, p6_selection = (payloads[name] for name in (PRIOR_P6_FEATURES, PRIOR_P6_SELECTION))
    require(p6_features['schema'] == 'plan6-p6-development-features/1'
            and p6_features['status'] == 'COMPLETE'
            and p6_features['source_commit'] == p6_selection['source_commit']
                == '95f4bad3972b6ada189cb73362de92863960ada5'
            and p6_features['model_identity'] == p6_selection['model_identity'] == PRIOR_P6_MODEL_IDENTITY
            and p6_features['old_features_sha256'] == OLD_FEATURES_SHA256
            and p6_features['old_selection_sha256'] == OLD_SELECTION_SHA256
            and p6_features['prior_p5_features_sha256'] == PRIOR_P5_FEATURES_SHA256
            and p6_features['prior_p5_selection_sha256'] == PRIOR_P5_SELECTION_SHA256
            and p6_features['prior_p5_model_identity'] == PRIOR_P5_MODEL_IDENTITY
            and p6_selection['schema'] == 'plan6-p6-development-selection/1'
            and p6_selection['status'] == 'CANDIDATE_REQUIRES_ACTUAL_REPLAY'
            and p6_selection['features_sha256'] == PRIOR_P6_FEATURES_SHA256
            and len(p6_features['scopes']) == len(p6_selection['predictions']) == 384
            and all(type(value) is bool for value in p6_selection['predictions']),
            'The original complete P6 development history changed.')
    p6_cutoff = finite(p6_selection['cutoff'])
    require(p6_selection['cutoff_hex'] == p6_cutoff.hex() == '-0x1.525e3a0000000p+1',
            'The original P6 positive-only scalar selection changed.')
    docs, queries = fixture['documents'], fixture['queries']
    require(fixture['schema'] == 'carr-retrieval-gold/1' and len(docs) == 16 and len(queries) == 24,
            'Original P7 projection shape changed.')
    require(features['schema'] == 'plan6-p4-development-features/1' and features['status'] == 'COMPLETE'
            and features['source_commit'] == '029cf0d5b2d96f5f927485bd6c7d32fbc23bdf66'
            and features['model_identity'] == protocol()['old_model_identity']
            and features['p3_prediction_parity'] == {'status': 'MATCH', 'complete': 384, 'admitted': 89, 'rejected': 295},
            'Missing original full-token feature/window authority.')
    rows, p5_scores, p6_scores = [], [], []
    for qi, query in enumerate(queries, 1):
        for di, doc in enumerate(docs, 1):
            positive = doc['id'] in query['relevant']
            row = dict(ordinal=len(rows) + 1, query_ordinal=qi, document_ordinal=di,
                document_id=doc['id'], language=query['language'], positive=positive,
                query_sha256=sha256(query['text'].encode()).hexdigest(),
                source_sha256=sha256(doc['text'].encode()).hexdigest(),
                subgroup='positive' if positive else 'wrong-edition' if query['relevant'] else 'original-negative')
            old = features['scopes'][row['ordinal'] - 1]
            require(all(old[key] == value and type(old[key]) is type(value) for key, value in row.items())
                    and old['status'] == 'COMPLETE' and type(old['lexical']) is bool,
                    'Original P7 projection/source binding differs from first feature evidence.')
            row.update(lexical=old['lexical'], whole_cosine=old['whole_cosine'],
                       p3_admitted=bool(old['lexical'] or old['whole_cosine'] >= .25 and old['context_coverage'] >= .21),
                       p4_admitted=bool(old['lexical'] or old['whole_cosine'] >= .25
                                        and old['context_coverage'] >= .21 and old['atomic_coverage'] >= .335))
            p5_old = p5_features['scopes'][row['ordinal'] - 1]
            require(all(p5_old[key] == value and type(p5_old[key]) is type(value)
                        for key, value in row.items()) and p5_old['status'] == 'COMPLETE'
                    and type(p5_old['anchors']) is list and len(p5_old['anchors']) == 1,
                    'P5 historical source/query/label/whole-query binding changed.')
            anchor = p5_old['anchors'][0]
            expected_anchor = anchor_identity(row, doc['text'])
            require(all(anchor[key] == value and type(anchor[key]) is type(value)
                        for key, value in expected_anchor.items()),
                    'P5 historical pair used a different original source window.')
            p5_score = finite(anchor['score'])
            p5_scores.append(p5_score)
            prior_prediction = p5_selection['predictions'][row['ordinal'] - 1]
            require(prior_prediction == bool(row['lexical'] or row['whole_cosine'] >= .25
                                            and p5_score >= p5_cutoff),
                    'The immutable P5 first predicted bit differs from its original raw score.')
            row['p5_admitted'] = prior_prediction
            p6_old = p6_features['scopes'][row['ordinal'] - 1]
            require(all(p6_old[key] == value and type(p6_old[key]) is type(value)
                        for key, value in row.items()) and p6_old['status'] == 'COMPLETE'
                    and type(p6_old['anchors']) is list and len(p6_old['anchors']) == 1,
                    'P6 historical source/query/label/whole-query binding changed.')
            p6_anchor = p6_old['anchors'][0]
            require(all(p6_anchor[key] == value and type(p6_anchor[key]) is type(value)
                        for key, value in expected_anchor.items()),
                    'P6 historical pair used a different original source window.')
            p6_score = finite(p6_anchor['score'])
            p6_scores.append(p6_score)
            p6_prediction = p6_selection['predictions'][row['ordinal'] - 1]
            require(p6_prediction == bool(row['lexical'] or row['whole_cosine'] >= .25
                                         and p6_score >= p6_cutoff),
                    'The immutable P6 first predicted bit differs from its original raw score.')
            row['p6_admitted'] = p6_prediction
            rows.append(row)
    require(Counter(row['subgroup'] for row in rows) == {'positive': 36, 'wrong-edition': 156, 'original-negative': 192}
            and all(sum(row['positive'] and row['language'] == language for row in rows) == 12
                    for language in ('uk', 'en', 'sk')), 'Original P7 denominators changed.')
    require(sum(row['p3_admitted'] for row in rows) == 89 and sum(row['p4_admitted'] for row in rows) == 88
            and [row['p4_admitted'] for row in rows] == selection['selected']['predictions'],
            'P7 cannot rewrite original P3/P4 historical decisions.')
    require(sum(row['p5_admitted'] for row in rows) == 65
            and sum(row['positive'] and row['p5_admitted'] for row in rows) == 36
            and min(score for row, score in zip(rows, p5_scores) if row['positive']) == p5_cutoff,
            'P7 cannot rewrite original P5 historical decisions or its positive-only cutoff.')
    require(sum(row['p6_admitted'] for row in rows) == 75
            and sum(row['positive'] and row['p6_admitted'] for row in rows) == 36
            and min(score for row, score in zip(rows, p6_scores) if row['positive']) == p6_cutoff,
            'P7 cannot rewrite original P6 historical decisions or its positive-only cutoff.')
    return docs, queries, rows


def prerequisite_evidence():
    """Bind the prospectively selected graph and preserved failures before any acquisition."""
    payloads, identities = {}, {}
    for key, name, expected in FROZEN_PREREQUISITES:
        raw = read_bytes(ROOT / name)
        require(sha256(raw).hexdigest() == expected, 'Frozen P7 prerequisite bytes changed: ' + name)
        payloads[key] = decode(raw)
        identities[key] = expected
    graph = payloads['graph_inspection_receipt_sha256']
    require(graph['schema'] == 'res11-p6-published-graph-inspection/1'
            and graph['status'] == 'DIAGNOSTIC_ONLY' and graph['execution_status'] == 'COMPLETE'
            and graph['source_commit'] == '23f737d99801eece92fa6ad18afc1fa847a47580'
            and graph['source_unchanged'] is True and graph['model_calls'] == 0
            and graph['operator_executions'] == 0 and graph['quality_assessment'] == 'NOT_PERFORMED'
            and graph['production_activation'] is False,
            'The required original graph inspection is incomplete or has a changed scope.')
    choice = payloads['prospective_selection_sha256']
    resource = choice['resource']
    graph_row = next(row for row in registry.manifest()['files'] if row['local'] == registry.GRAPH_LOCAL)
    require(choice['schema'] == 'res11-p7-prospective-single-resource-selection/1'
            and choice['status'] == 'SELECTED_FOR_ONE_DEVELOPMENT_CANDIDATE_SUBJECT_TO_GRAPH_METADATA_GATE'
            and choice['selection_before_candidate_inference'] is True
            and resource['repository'] == registry.REPO and resource['revision'] == registry.REVISION
            and resource['graph_path'] == graph_row['path'] and resource['graph_local'] == graph_row['local']
            and resource['graph_bytes'] == graph_row['bytes'] and resource['graph_sha256'] == graph_row['sha256']
            and resource['total_bundle_bytes'] == registry.BUNDLE_BYTES
            and resource['weight_versions_selected'] == 1 and resource['variant_sweep'] is False
            and choice['execution_at_selection']['P7_native_calls'] == 0
            and choice['execution_at_selection']['P7_quality_evaluations'] == 0,
            'P7 differs from the original prospectively selected resource.')
    replay = payloads['prior_p6_replay_sha256']
    qualification = payloads['prior_p6_qualification_sha256']
    diagnostic = payloads['prior_p6_native_diagnostic_sha256']
    require(replay['schema'] == 'res11-p6-selected-product-replay/1' and replay['status'] == 'FAIL'
            and replay['source_commit'] == 'ff4a25f0acc23e5b6b62bc8351c54663c0f0d699'
            and qualification['schema'] == 'res11-p6-regression-qualification/1'
            and qualification['status'] == 'INVALID'
            and qualification['expected_source'] == replay['source_commit']
            and diagnostic['schema'] == 'res11-p6-native-consistency-diagnostic/1'
            and diagnostic['status'] == 'DIAGNOSTIC_ONLY'
            and diagnostic['original_replay_status'] == 'FAIL'
            and diagnostic['original_qualification_status'] == 'INVALID'
            and diagnostic['replaces_original_results'] is False
            and diagnostic['production_activation'] is False,
            'Original P6 failure and diagnostic states must remain unchanged.')
    return identities


def source_inventory():
    files = set((ROOT / 'src/carr_library').rglob('*.py'))
    files.update(ROOT / path for path in (FIXTURE, OLD_FEATURES, OLD_SELECTION,
        PRIOR_P5_FEATURES, PRIOR_P5_SELECTION, PRIOR_P6_FEATURES, PRIOR_P6_SELECTION,
        METADATA_RECEIPT, PROTOCOL,
        'scripts/plan6_p5_development.py', 'scripts/acquire_p5_development.py',
        'tests/search/test_plan6_p5_pair_scorer.py', 'tests/search/test_plan6_p5_development.py',
        'tests/search/test_plan6_p5_acquisition.py',
        'docs/acceptance/res11-p5-development-20261209/PROTOCOL.json',
        'scripts/plan6_p6_development.py', 'scripts/acquire_p6_development.py',
        'tests/search/test_plan6_p6_pair_scorer.py', 'tests/search/test_plan6_p6_development.py',
        'tests/search/test_plan6_p6_acquisition.py',
        'docs/acceptance/res11-p6-development-20261209/PROTOCOL.json',
        'scripts/plan6_p7_development.py', 'scripts/acquire_p7_development.py',
        'scripts/plan6_p4_development.py', 'scripts/observe_selected_query_development.py',
        'tests/search/test_plan6_p7_pair_scorer.py', 'tests/search/test_plan6_p7_development.py',
        'tests/search/test_plan6_p7_acquisition.py'))
    files.update(ROOT / name for _, name, _ in FROZEN_PREREQUISITES)
    files.add(REPOSITORY / '.github/workflows/res11-p6-joint-development.yml')
    files.add(REPOSITORY / WORKFLOW)
    return {path.relative_to(REPOSITORY).as_posix(): sha256(read_bytes(path, allow_empty=path.suffix == '.py')).hexdigest()
            for path in sorted(files)}


def preflight(expected_source):
    require(type(expected_source) is str and re.fullmatch('[0-9a-f]{40}', expected_source),
            'P7 requires an exact published source commit.')
    actual = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=REPOSITORY, text=True).strip()
    require(actual == expected_source, 'P7 execution source differs from its publication.')
    registry.assert_sealed()
    require(sha256(read_bytes(ROOT / METADATA_RECEIPT)).hexdigest()
            == registry.manifest()['metadata_provenance']['original_receipt_sha256'],
            'The original P6 companion-file publisher metadata receipt changed.')
    prerequisites = prerequisite_evidence()
    require(decode(read_bytes(ROOT / PROTOCOL)) == protocol(), 'Frozen P7 protocol differs from source.')
    _, _, rows = original_inputs()
    inventory = source_inventory()
    entries = subprocess.check_output(['git', 'ls-tree', '-rz', 'HEAD'], cwd=REPOSITORY)
    blobs = {}
    for entry in entries.split(b'\0'):
        if entry:
            meta, name = entry.split(b'\t', 1)
            blobs[name.decode()] = meta.split()[2].decode()
    for name, digest in inventory.items():
        raw = read_bytes(REPOSITORY / name, allow_empty=name.endswith('.py'))
        require(sha256(raw).hexdigest() == digest
                and blobs.get(name) == sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest(),
                'Uncommitted or altered P7 source/input: ' + name)
    return dict(schema='plan6-p7-preflight/1', status='PASS_PRE_MODEL', source_commit=actual,
        source_sha256=inventory, protocol_sha256=sha256(read_bytes(ROOT / PROTOCOL)).hexdigest(),
        fixture_sha256=FIXTURE_SHA256, old_features_sha256=OLD_FEATURES_SHA256,
        old_selection_sha256=OLD_SELECTION_SHA256,
        prior_p5_features_sha256=PRIOR_P5_FEATURES_SHA256,
        prior_p5_selection_sha256=PRIOR_P5_SELECTION_SHA256,
        prior_p5_model_identity=PRIOR_P5_MODEL_IDENTITY,
        prior_p6_features_sha256=PRIOR_P6_FEATURES_SHA256,
        prior_p6_selection_sha256=PRIOR_P6_SELECTION_SHA256,
        prior_p6_model_identity=PRIOR_P6_MODEL_IDENTITY,
        projection_sha256=sha256(canonical(rows)).hexdigest(),
        candidate=candidate.descriptor(), model_manifest=registry.manifest(),
        model_identity=registry.manifest_identity(), model_initializations_attempted=0, model_instances=0,
        production_activation=False, quality_acceptance='NOT_ASSESSED', **prerequisites)


def finite(value, *, minimum=None, maximum=None):
    require(type(value) in (int, float) and math.isfinite(value)
            and (minimum is None or value >= minimum) and (maximum is None or value <= maximum),
            'Invalid finite P7 observation.')
    return float(value)


def anchor_identity(row, source):
    return dict(window_ordinal=1, start=0, end=len(source), window_sha256=row['source_sha256'],
                query_sha256=row['query_sha256'], whole_cosine=row['whole_cosine'],
                selected_eligible=row['whole_cosine'] >= .25)


def validate_features(report, expected_source):
    expected = preflight(expected_source)
    require(type(report) is dict and report.get('schema') == 'plan6-p7-development-features/1'
            and report.get('status') == 'COMPLETE', 'Only a complete first P7 feature receipt can be selected.')
    for key in ('source_commit', 'source_sha256', 'protocol_sha256', 'fixture_sha256', 'old_features_sha256',
                'old_selection_sha256', 'prior_p5_features_sha256', 'prior_p5_selection_sha256',
                'prior_p5_model_identity', 'prior_p6_features_sha256', 'prior_p6_selection_sha256',
                'prior_p6_model_identity', 'projection_sha256', 'candidate', 'model_manifest', 'model_identity',
                *(key for key, _, _ in FROZEN_PREREQUISITES)):
        require(report.get(key) == expected[key], 'P7 feature provenance mismatch: ' + key)
    for name, number in (('model_initializations_attempted', 1), ('model_instances', 1),
                         ('scorer_calls_started', 384), ('complete_prevalidated_pairs', 384)):
        require(type(report.get(name)) is int and report[name] == number, 'Incomplete P7 count: ' + name)
    require(report.get('source_after_sha256') == expected['source_sha256']
            and report.get('source_unchanged') is True and report.get('model_after_verified') is True
            and report.get('runtime_released') is True and report.get('automatic_retry') is False
            and report.get('production_activation') is False and report.get('quality_acceptance') == 'NOT_ASSESSED'
            and report.get('versions') == candidate.RUNTIME_VERSIONS
            and report.get('python_socket_policy') == 'BLOCKED'
            and report.get('native_egress') == 'NOT_MEASURED'
            and report.get('timing_scope') == 'DEVELOPMENT_NOT_PRODUCT_LATENCY', 'P7 completion/resource contract changed.')
    require(not any(name in report for name in ('error', 'resource_cleanup_error', 'source_after_error',
                                                'completion_validation_error', 'deadline_error')),
            'A retained first P7 failure cannot be promoted to complete.')
    candidate.validate_graph_contract(report.get('graph_contract'))
    resources = report.get('resource_sizes')
    require(type(resources) is dict and set(resources) == {row['local'] for row in registry.manifest()['files']},
            'P7 resource size inventory differs from the sealed bundle.')
    for row in registry.manifest()['files']:
        size = resources[row['local']]
        require(type(size) is int and 0 < size <= row['maximum_bytes']
                and (row['bytes'] is None or size == row['bytes']), 'P7 resource byte size changed.')
    host = report.get('host')
    require(type(host) is dict and set(host) == {'system', 'machine', 'logical_cpu_count'}
            and host['system'] == 'Windows' and host['machine'] in ('AMD64', 'x86_64')
            and type(host['logical_cpu_count']) is int and 1 <= host['logical_cpu_count'] <= 256,
            'First P7 development requires the declared Windows CPU host.')
    elapsed = finite(report.get('elapsed_seconds'), minimum=0)
    require(elapsed < DEADLINE, 'Late P7 completion is not a complete finite run.')
    finite(report.get('load_seconds'), minimum=0, maximum=elapsed)
    docs, _, original = original_inputs()
    rows = report.get('scopes')
    require(type(rows) is list and len(rows) == 384, 'P7 must retain all384 first pair records.')
    measured = 0.0
    for row, old in zip(rows, original):
        require(type(row) is dict and set(row) == set(old) | {'status', 'anchors', 'eligible_max_score'}
                and all(row.get(key) == value and type(row.get(key)) is type(value)
                                         for key, value in old.items()) and row.get('status') == 'COMPLETE',
                'P7 source/query/label/history changed or a first pair is incomplete.')
        anchors = row.get('anchors')
        require(type(anchors) is list and len(anchors) == 1 and type(anchors[0]) is dict,
                'P7 frozen source must retain its one exact original window.')
        anchor = anchors[0]
        expected_anchor = anchor_identity(old, docs[old['document_ordinal'] - 1]['text'])
        require(set(anchor) == set(expected_anchor) | {'score', 'query_tokens', 'source_tokens',
                                                     'pair_tokens', 'elapsed_milliseconds'}
                and all(anchor.get(key) == value and type(anchor.get(key)) is type(value)
                    for key, value in expected_anchor.items()), 'P7 scored a different query/source window.')
        score = finite(anchor.get('score'))
        for name in ('query_tokens', 'source_tokens', 'pair_tokens'):
            require(type(anchor.get(name)) is int and 0 < anchor[name] <= candidate.MAX_PAIR_TOKENS,
                    'Invalid complete P7 pair token count.')
        require(anchor['pair_tokens'] == anchor['query_tokens'] + anchor['source_tokens'] + 4,
                'P7 pair template count lost complete component tokens.')
        measured += finite(anchor.get('elapsed_milliseconds'), minimum=0, maximum=elapsed * 1000)
        expected_max = score if expected_anchor['selected_eligible'] else None
        require(row.get('eligible_max_score') == expected_max
                and (expected_max is None or type(row.get('eligible_max_score')) in (int, float)),
                'P7 document maximum included an ineligible anchor or altered its score.')
    require(measured <= elapsed * 1000 + .001, 'P7 scorer-call time exceeds complete collection time.')
    return rows


def select_rows(rows):
    """One analytic cutoff. Negative outcomes are reported, never optimized."""
    require(type(rows) is list and len(rows) == 384, 'P7 selection requires its full384 denominator.')
    require([row['ordinal'] for row in rows] == list(range(1, 385))
            and all(type(row['positive']) is bool and type(row['lexical']) is bool
                    and row['language'] in ('uk', 'en', 'sk') and type(row['p3_admitted']) is bool
                    and type(row['p4_admitted']) is bool and type(row['p5_admitted']) is bool
                    and type(row['p6_admitted']) is bool
                    and row['subgroup'] in (('positive',) if row['positive'] else ('wrong-edition', 'original-negative'))
                    and type(row['anchors']) is list and len(row['anchors']) == 1 for row in rows)
            and sum(row['positive'] for row in rows) == 36
            and all(sum(row['positive'] and row['language'] == language for row in rows) == 12
                    for language in ('uk', 'en', 'sk')), 'P7 selection labels/order/denominators changed.')
    for row in rows:
        finite(row['whole_cosine'], minimum=-1.000001, maximum=1.000001)
    scores = [finite(row['anchors'][0]['score']) for row in rows]
    cutoff = min(score for row, score in zip(rows, scores) if row['positive'])
    predictions = [bool(row['lexical'] or row['whole_cosine'] >= .25 and score >= cutoff)
                   for row, score in zip(rows, scores)]
    counts = {}
    for group in ('overall', 'uk', 'en', 'sk'):
        pairs = [(row, hit) for row, hit in zip(rows, predictions) if group == 'overall' or row['language'] == group]
        counts[group] = dict(positive=sum(row['positive'] for row, _ in pairs),
            retained_positive=sum(row['positive'] and hit for row, hit in pairs),
            negative=sum(not row['positive'] for row, _ in pairs),
            admitted_negative=sum(not row['positive'] and hit for row, hit in pairs))
    negative_by_subgroup = {group: sum(hit and row['subgroup'] == group for row, hit in zip(rows, predictions))
                            for group in ('original-negative', 'wrong-edition')}
    feasible = counts['overall']['retained_positive'] == 36 and counts['overall']['admitted_negative'] <= 53
    return dict(schema='plan6-p7-development-selection/1',
        status='CANDIDATE_REQUIRES_ACTUAL_REPLAY' if feasible else 'NO_FEASIBLE_CANDIDATE',
        rule='highest inclusive scalar cutoff retaining all36 old positives; no negative-label choice',
        cutoff=cutoff, cutoff_hex=cutoff.hex(),
        cutoff_witness_ordinals=[row['ordinal'] for row, score in zip(rows, scores) if row['positive'] and score == cutoff],
        counts=counts, negative_by_subgroup=negative_by_subgroup,
        original_negative_queries=len({row['query_ordinal'] for row, hit in zip(rows, predictions)
                                       if hit and row['subgroup'] == 'original-negative'}),
        wrong_edition_queries=len({row['query_ordinal'] for row, hit in zip(rows, predictions)
                                  if hit and row['subgroup'] == 'wrong-edition'}),
        predictions=predictions, admitted=sum(predictions), rejected=384 - sum(predictions),
        p3_difference_ordinals=[row['ordinal'] for row, hit in zip(rows, predictions) if row['p3_admitted'] != hit],
        p4_difference_ordinals=[row['ordinal'] for row, hit in zip(rows, predictions) if row['p4_admitted'] != hit],
        p5_difference_ordinals=[row['ordinal'] for row, hit in zip(rows, predictions) if row['p5_admitted'] != hit],
        p6_difference_ordinals=[row['ordinal'] for row, hit in zip(rows, predictions) if row['p6_admitted'] != hit],
        negative_delta_vs_p3=counts['overall']['admitted_negative'] - 53,
        negative_delta_vs_p4=counts['overall']['admitted_negative'] - 52,
        negative_delta_vs_p5=counts['overall']['admitted_negative'] - 29,
        negative_delta_vs_p6=counts['overall']['admitted_negative'] - 39,
        production_readiness='NOT_READY_FOR_PRODUCTION', production_activation=False,
        quality_acceptance='NOT_ASSESSED', model_inference_performed_by_selector=False,
        automatic_retry=False)


def collect(model_directory, expected_source, checkpoint):
    began = monotonic()
    result = dict(schema='plan6-p7-development-features/1', status='INCOMPLETE',
        source_commit=expected_source, scopes=[], model_initializations_attempted=0,
        model_instances=0, scorer_calls_started=0, complete_prevalidated_pairs=0,
        automatic_retry=False, production_activation=False, quality_acceptance='NOT_ASSESSED',
        timing_scope='DEVELOPMENT_NOT_PRODUCT_LATENCY', native_egress='NOT_MEASURED',
        python_socket_policy='BLOCKED', runtime_released=False, model_after_verified=False)
    scorer = None

    def check():
        if monotonic() - began >= DEADLINE:
            raise TimeoutError('First finite P7 development deadline exceeded.')

    def failure(exc, field='error'):
        result['status'] = 'FAIL'
        value = dict(type=type(exc).__name__, message=str(exc))
        if 'error' not in result:
            result['error'] = value
        elif field != 'error':
            result[field] = value

    def no_network(*args, **kwargs):
        raise AssertionError('Network prohibited during first P7 score collection.')

    checkpoint(result)
    try:
        checked = preflight(expected_source)
        checked.pop('schema'); checked.pop('status')
        result.update(checked)
        docs, queries, rows = original_inputs()
        result['scopes'] = [{**row, 'status': 'NOT_RUN', 'anchors': [], 'eligible_max_score': None} for row in rows]
        result['host'] = dict(system=platform.system(), machine=platform.machine(), logical_cpu_count=os.cpu_count())
        result['versions'] = {name: importlib.metadata.version(name) for name in candidate.RUNTIME_VERSIONS}
        with ExitStack() as blocked:
            for name in ('socket.connect', 'socket.connect_ex', 'create_connection', 'getaddrinfo'):
                blocked.enter_context(patch('socket.' + name, no_network))
            check()
            result['model_initializations_attempted'] = 1
            started = monotonic()
            scorer = candidate.P7PairScorer(model_directory)
            result['load_seconds'] = monotonic() - started
            result['model_instances'] = 1
            result['graph_contract'] = scorer.graph_contract
            result['resource_sizes'] = {row['local']: (scorer.directory / row['local']).stat().st_size
                                        for row in registry.manifest()['files']}
            # Before ANY score, reject even a late source/query overflow. The
            # scorer then revalidates every actual pair at the native boundary.
            for row in result['scopes']:
                query = queries[row['query_ordinal'] - 1]['text']
                source = docs[row['document_ordinal'] - 1]['text']
                candidate.encode_pair(scorer.tokenizer, query, source, check=check)
                result['complete_prevalidated_pairs'] += 1
            checkpoint(result)
            for row in result['scopes']:
                check()
                query = queries[row['query_ordinal'] - 1]['text']
                source = docs[row['document_ordinal'] - 1]['text']
                row['status'] = 'STARTED'
                result['scorer_calls_started'] += 1
                checkpoint(result)
                started = perf_counter()
                values = scorer.score_pairs([(query, source)], check=check)
                elapsed_ms = (perf_counter() - started) * 1000
                require(type(values) is list and len(values) == 1, 'P7 first pair result missing.')
                anchor = {**anchor_identity(row, source), **values[0], 'elapsed_milliseconds': elapsed_ms}
                row.update(status='COMPLETE', anchors=[anchor],
                           eligible_max_score=anchor['score'] if anchor['selected_eligible'] else None)
                checkpoint(result)
            result['status'] = 'COMPLETE'
    except (Exception, KeyboardInterrupt) as exc:
        failure(exc)
    finally:
        if scorer is not None:
            try:
                scorer.close()
                result['runtime_released'] = True
                candidate.verify_bundle(model_directory)
                result['model_after_verified'] = True
            except Exception as exc:
                failure(exc, 'resource_cleanup_error')
        try:
            result['source_after_sha256'] = source_inventory()
            result['source_unchanged'] = result['source_after_sha256'] == result.get('source_sha256')
            require(result['source_unchanged'], 'P7 source or original inputs changed during collection.')
        except Exception as exc:
            failure(exc, 'source_after_error')
        result['elapsed_seconds'] = monotonic() - began
        try:
            check()
            if result['status'] == 'COMPLETE':
                validate_features(result, expected_source)
            check()
        except Exception as exc:
            failure(exc, 'completion_validation_error')
        result['elapsed_seconds'] = monotonic() - began
        if result['elapsed_seconds'] >= DEADLINE:
            failure(TimeoutError('P7 completion including cleanup/validation exceeded its fixed deadline.'), 'deadline_error')
        checkpoint(result)
        # Publishing a receipt is part of this attempt. A late final write must
        # not leave a selectable COMPLETE result within the outer hard bound.
        if monotonic() - began >= DEADLINE and result['status'] == 'COMPLETE':
            failure(TimeoutError('P7 final receipt publication exceeded its fixed deadline.'), 'deadline_error')
            result['elapsed_seconds'] = monotonic() - began
            checkpoint(result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('preflight', 'collect', 'select'))
    parser.add_argument('--expected-source', required=True)
    parser.add_argument('--model-dir', type=Path)
    parser.add_argument('--features', type=Path)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if (args.action == 'collect') != (args.model_dir is not None) or (args.action == 'select') != (args.features is not None):
        parser.error('Collect takes only model-dir; select takes only features; preflight takes neither.')
    args.output.parent.mkdir(parents=True, exist_ok=True)
    if args.action == 'collect':
        with args.output.open('xb') as stream:
            stream.write(b'{"status":"INCOMPLETE"}\n')

        def checkpoint(value):
            with NamedTemporaryFile(dir=args.output.parent, prefix=args.output.name + '.', delete=False) as stream:
                temporary = Path(stream.name)
                stream.write(canonical(value) + b'\n')
            try:
                os.replace(temporary, args.output)
            finally:
                temporary.unlink(missing_ok=True)

        result = collect(args.model_dir, args.expected_source, checkpoint)
    else:
        require(not args.output.exists(), 'Preserve the original first P7 output.')
        if args.action == 'preflight':
            result = preflight(args.expected_source)
        else:
            raw = read_bytes(args.features)
            rows = validate_features(decode(raw), args.expected_source)
            result = select_rows(rows)
            result.update(source_commit=args.expected_source, features_sha256=sha256(raw).hexdigest(),
                protocol_sha256=sha256(read_bytes(ROOT / PROTOCOL)).hexdigest(),
                model_identity=registry.manifest_identity(), candidate=candidate.descriptor())
        with args.output.open('xb') as stream:
            stream.write(canonical(result) + b'\n')
    print(json.dumps({'status': result['status'], 'output': str(args.output), 'production_activation': False}))
    return 1 if result['status'] in ('FAIL', 'NO_FEASIBLE_CANDIDATE') else 0


if __name__ == '__main__':
    raise SystemExit(main())
