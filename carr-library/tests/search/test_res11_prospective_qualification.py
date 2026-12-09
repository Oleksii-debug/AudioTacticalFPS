"""Audit-contract tests only; no prospective source texts or model inference.

Artificial IDs, annotations and numbers exercise admission and arithmetic.
They are not a retrieval-quality corpus or an execution receipt.
"""
import copy
import json
import math
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))
import qualify_res11_topic as audit


def protocol():
    return audit.parse((ROOT / 'docs/acceptance/res11-topic-prospective-20261209/protocol.json').read_bytes())


def artificial_admission_inputs():
    documents, document_metadata = [], []
    for i in range(64):
        documents.append({'id': 'd' + str(i), 'text': 'Admission-only text ' + str(i),
                          'work': 'work' + str(i % 16), 'edition': None})
        document_metadata.append({'id': 'd' + str(i), 'language': 'uk' if i < 32 else 'en',
                                  'subject_area': 'area' + str(i % 8)})
    queries, metadata = [], []
    for lang in ('uk', 'en'):
        local_index = 0
        for cardinality in ('one_or_two', 'three_to_five'):
            for relation in ('same_language', 'cross_language'):
                for case in range(5):
                    source_lang = lang if relation == 'same_language' else {'uk': 'en', 'en': 'uk'}[lang]
                    offset = 0 if source_lang == 'uk' else 32
                    relevant = ['d' + str(offset + case * 3 + n)
                                for n in range(1 if cardinality == 'one_or_two' else 3)]
                    ordinal = len(queries)
                    queries.append({'language': lang, 'text': 'Admission-only query ' + str(ordinal),
                                    'relevant': relevant})
                    metadata.append({'ordinal': ordinal, 'information_need_id': 'need' + str(ordinal),
                                     'language': lang, 'cardinality': cardinality, 'relation': relation,
                                     'negative_kind': None, 'topic_only': local_index < 4,
                                     'forms': ['keywords', 'question', 'paraphrase'],
                                     'no_copied_identifiers': relation == 'cross_language'})
                    local_index += 1
        for kind in ('near_domain', 'unrelated'):
            for _ in range(10):
                ordinal = len(queries)
                queries.append({'language': lang, 'text': 'Admission-only query ' + str(ordinal),
                                'relevant': []})
                metadata.append({'ordinal': ordinal, 'information_need_id': 'need' + str(ordinal),
                                 'language': lang, 'cardinality': None, 'relation': None,
                                 'negative_kind': kind, 'topic_only': False,
                                 'forms': ['keywords'], 'no_copied_identifiers': False})
    fixture = {'schema': 'carr-retrieval-gold/2', 'documents': documents, 'queries': queries}
    strata = {'schema': 'res11-topic-prospective-strata/1', 'documents': document_metadata,
              'queries': metadata}
    return fixture, strata


def encoded(value):
    return json.dumps(value, ensure_ascii=False).encode()


def artificial_authoring_receipt():
    return encoded({'schema': 'res11-topic-authoring/1', 'author': 'artificial-author',
                    'protocol_commit': audit.PROTOCOL_FREEZE,
                    'protocol_sha256': audit.PROTOCOL_SHA256,
                    'candidate_inference_performed': False,
                    'prior_corpora_seen': False, 'prior_rankings_seen': False,
                    'test_only': True})


def passing_groups():
    values = dict(topic_hit_at_5=1., mrr_at_5=1., recall_at_5=1.,
                  ndcg_at_5=1., precision_at_5=1., negative_false_positive_rate=0.)
    return {name: dict(values) for name in
            ('overall', 'uk', 'en', 'cross_language', 'multi_source', 'near_domain_negative')}


def test_frozen_protocol_identity_and_exact_gate_inventory():
    raw = (ROOT / 'docs/acceptance/res11-topic-prospective-20261209/protocol.json').read_bytes()
    assert audit.digest(raw) == audit.PROTOCOL_SHA256
    verdicts = audit.judge(protocol()['proposed_gates'], passing_groups())
    assert len(verdicts) == 19
    assert {v['verdict'] for v in verdicts} == {'PASS'}


def test_good_aggregate_cannot_hide_a_language_failure():
    groups = passing_groups()
    groups['uk']['mrr_at_5'] = .74
    failed = [v for v in audit.judge(protocol()['proposed_gates'], groups) if v['verdict'] == 'FAIL']
    assert failed == [{'metric': 'mrr_at_5', 'scope': 'uk', 'value': .74, 'min': .75, 'verdict': 'FAIL'}]


def test_display_rounding_cannot_turn_negative_failure_into_pass():
    groups = passing_groups()
    groups['overall']['negative_false_positive_rate'] = .1
    assert all(v['verdict'] == 'PASS' for v in audit.judge(protocol()['proposed_gates'], groups))
    groups['overall']['negative_false_positive_rate'] = math.nextafter(.1, 1.)
    failed = [v for v in audit.judge(protocol()['proposed_gates'], groups) if v['verdict'] == 'FAIL']
    assert len(failed) == 1 and failed[0]['metric'] == 'negative_false_positive_rate'


def test_precision_floor_only_uses_the_predeclared_multiple_source_stratum():
    groups = passing_groups()
    for name in ('overall', 'uk', 'en', 'cross_language'):
        groups[name]['precision_at_5'] = .2
    assert all(v['verdict'] == 'PASS' for v in audit.judge(protocol()['proposed_gates'], groups))
    groups['multi_source']['precision_at_5'] = .49
    failed = [v for v in audit.judge(protocol()['proposed_gates'], groups) if v['verdict'] == 'FAIL']
    assert len(failed) == 1 and failed[0]['scope'] == 'multi_source'


def test_empty_positives_and_negative_denominators_are_retained():
    good = dict(positive=True, topic_hit_at_5=1, mrr_at_5=1., recall_at_5=1.,
                precision_at_5=.2, ndcg_at_5=1., precision_ceiling_at_5=.2, false_positive=None)
    empty = dict(good, topic_hit_at_5=0, mrr_at_5=0., recall_at_5=0., precision_at_5=0., ndcg_at_5=0.)
    negative = dict(positive=False, false_positive=True)
    summary = audit.summarize([good, empty, negative, dict(negative, false_positive=False)])
    assert summary['positive_queries'] == summary['negative_queries'] == 2
    assert summary['topic_hit_at_5'] == summary['mrr_at_5'] == summary['recall_at_5'] == .5
    assert summary['precision_at_5'] == .1 and summary['precision_ceiling_at_5'] == .2
    assert summary['negative_false_positive_rate'] == .5
    assert summary['hit_95_percent_wilson'][0] < .5 < summary['hit_95_percent_wilson'][1]
    assert audit.summarize([])['negative_false_positive_rate'] is None


def test_all_declared_quotas_are_admitted_without_model_access():
    fixture, strata = artificial_admission_inputs()
    docs, queries, works, rows = audit.admit_strata(encoded(fixture), strata)
    assert (len(docs), len(queries), len(set(w for w, _ in works.values())), len(rows)) == (64, 80, 16, 80)


@pytest.mark.parametrize('defect', ['wrong_cross_language', 'gold_truncation',
                                   'duplicate_need', 'missing_no_identifier_cases', 'missing_query'])
def test_invalid_or_diluted_corpus_cannot_reach_inference(defect):
    fixture, strata = artificial_admission_inputs()
    if defect == 'wrong_cross_language':
        fixture['queries'][5]['relevant'] = ['d0']
    elif defect == 'gold_truncation':
        fixture['queries'][10]['relevant'].pop()
    elif defect == 'duplicate_need':
        strata['queries'][1]['information_need_id'] = strata['queries'][0]['information_need_id']
    elif defect == 'missing_no_identifier_cases':
        for row in strata['queries']:
            row['no_copied_identifiers'] = False
    else:
        fixture['queries'].pop()
    with pytest.raises(ValueError):
        audit.admit_strata(encoded(fixture), strata)


def test_manifest_requires_two_distinct_reviewers_before_runtime_or_inference(tmp_path):
    files = {}
    package = ROOT / 'docs/acceptance/res11-topic-prospective-20261209'
    for role in audit.ROLES:
        raw = ((package / 'protocol.json').read_bytes() if role == 'protocol' else
               (package / 'protocol-review-candidate-convergence.json').read_bytes()
               if role == 'protocol_review' else artificial_authoring_receipt()
               if role == 'authoring_receipt' else b'{}\n')
        path = tmp_path / (role + '.json')
        path.write_bytes(raw)
        files[role] = {'path': path.name, 'sha256': audit.digest(raw)}
    manifest = {'schema': 'res11-topic-qualification-manifest/1', 'files': files,
                'freeze': {'protocol_commit': audit.PROTOCOL_FREEZE, 'corpus_commit': 'a' * 40},
                'label_reviews': [{'reviewer': 'one'}, {'reviewer': 'one'}]}
    with pytest.raises(ValueError, match='Two distinct'):
        audit.admit(tmp_path, manifest)
    changed = (tmp_path / 'protocol.json').read_bytes() + b'\n'
    (tmp_path / 'protocol.json').write_bytes(changed)
    manifest['files']['protocol']['sha256'] = audit.digest(changed)
    with pytest.raises(ValueError, match='Approved protocol bytes changed'):
        audit.admit(tmp_path, manifest)


def test_diagnostic_profile_cannot_be_promoted_to_qualification(tmp_path):
    from carr_library.semantic import APPROVED_MANIFEST
    report = {'model': copy.deepcopy(APPROVED_MANIFEST),
              'model_identity': protocol()['engine']['model_identity'],
              'runtime_profile': {'requested_provider': 'CPUExecutionProvider', 'threads': 2,
                                  'minimum_similarity': .25, 'diagnostic_threshold_override': True,
                                  'minimum_prominence': None, 'diagnostic_numeric_evidence': False}}
    with pytest.raises(ValueError, match='Diagnostic override'):
        audit.verify_execution(tmp_path, {}, protocol(), report, tmp_path)


def complete_artificial_manifest(tmp_path):
    fixture, strata = artificial_admission_inputs()
    package = ROOT / 'docs/acceptance/res11-topic-prospective-20261209'
    blind = {'schema': 'res11-topic-blind-review/1', 'documents': fixture['documents'],
             'queries': [dict(ordinal=i, language=q['language'], text=q['text'])
                         for i, q in enumerate(fixture['queries'])]}
    values = {'protocol': (package / 'protocol.json').read_bytes(),
              'protocol_review': (package / 'protocol-review-candidate-convergence.json').read_bytes(),
              'fixture': encoded(fixture), 'strata': encoded(strata),
              'blind_packet': encoded(blind), 'authoring_receipt': artificial_authoring_receipt()}
    reviews = []
    for reviewer in ('one', 'two'):
        raw = encoded({'schema': 'res11-topic-label-review/1', 'reviewer': reviewer,
                       'blind_packet_sha256': audit.digest(values['blind_packet']),
                       'labels_seen': False, 'rankings_seen': False, 'test_only': True,
                       'judgments': [dict(ordinal=i, relevant=q['relevant'], ambiguous=[],
                                          reason='Artificial admission contract only.')
                                     for i, q in enumerate(fixture['queries'])]})
        path = tmp_path / ('review-' + reviewer + '.json')
        path.write_bytes(raw)
        reviews.append({'reviewer': reviewer, 'path': path.name, 'sha256': audit.digest(raw)})
    values['adjudication'] = encoded({
        'decision': 'ACCEPT_LABELS_BEFORE_INFERENCE',
        'fixture_sha256': audit.digest(values['fixture']),
        'strata_sha256': audit.digest(values['strata']),
        'blind_packet_sha256': audit.digest(values['blind_packet']),
        'review_sha256': [r['sha256'] for r in reviews], 'unresolved_disagreements': [],
        'resolved_disagreements': []})
    files = {}
    for role, raw in values.items():
        path = tmp_path / (role + '.json')
        path.write_bytes(raw)
        files[role] = {'path': path.name, 'sha256': audit.digest(raw)}
    bindings = {}
    for relative in audit.RUNTIME_PATHS:
        raw = (ROOT / relative).read_bytes()
        target = tmp_path / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)
        bindings[relative] = audit.digest(raw)
    return {'schema': 'res11-topic-qualification-manifest/1', 'files': files,
            'freeze': {'protocol_commit': audit.PROTOCOL_FREEZE, 'corpus_commit': 'b' * 40},
            'label_reviews': reviews, 'runtime_bindings': bindings}


def test_complete_frozen_input_admission_and_source_mutation_refusal(tmp_path):
    manifest = complete_artificial_manifest(tmp_path)
    frozen, inputs, admitted = audit.admit(tmp_path, manifest)
    assert frozen['engine']['minimum_similarity'] == .25
    assert len(admitted[1]) == 80 and audit.digest(inputs['protocol']) == audit.PROTOCOL_SHA256
    source = tmp_path / 'src/carr_library/semantic.py'
    source.write_bytes(source.read_bytes() + b'\n')
    with pytest.raises(ValueError, match='Runtime differs'):
        audit.admit(tmp_path, manifest)


def test_blind_packet_cannot_leak_cardinality_even_with_rebound_hashes(tmp_path):
    manifest = complete_artificial_manifest(tmp_path)
    packet_path = tmp_path / manifest['files']['blind_packet']['path']
    packet = audit.parse(packet_path.read_bytes())
    packet['queries'][0]['cardinality'] = 'one_or_two'
    packet_path.write_bytes(encoded(packet))
    new_hash = audit.digest(packet_path.read_bytes())
    manifest['files']['blind_packet']['sha256'] = new_hash
    adjudication_path = tmp_path / manifest['files']['adjudication']['path']
    adjudication = audit.parse(adjudication_path.read_bytes())
    adjudication['blind_packet_sha256'] = new_hash
    adjudication_path.write_bytes(encoded(adjudication))
    manifest['files']['adjudication']['sha256'] = audit.digest(adjudication_path.read_bytes())
    with pytest.raises(ValueError, match='Blind packet'):
        audit.admit(tmp_path, manifest)


def test_complete_reviews_cannot_hide_unresolved_label_disagreement(tmp_path):
    manifest = complete_artificial_manifest(tmp_path)
    record = manifest['label_reviews'][0]
    path = tmp_path / record['path']
    review = audit.parse(path.read_bytes())
    review['judgments'][0]['ambiguous'] = review['judgments'][0]['relevant']
    review['judgments'][0]['relevant'] = []
    path.write_bytes(encoded(review))
    record['sha256'] = audit.digest(path.read_bytes())
    adjudication_path = tmp_path / manifest['files']['adjudication']['path']
    adjudication = audit.parse(adjudication_path.read_bytes())
    adjudication['review_sha256'] = [r['sha256'] for r in manifest['label_reviews']]
    adjudication_path.write_bytes(encoded(adjudication))
    manifest['files']['adjudication']['sha256'] = audit.digest(adjudication_path.read_bytes())
    with pytest.raises(ValueError, match='adjudication resolutions do not match'):
        audit.admit(tmp_path, manifest)
    adjudication['resolved_disagreements'] = [dict(ordinal=0, final_relevant=['d0'],
                                                 reason='Explicit test-only resolution retained.')]
    adjudication_path.write_bytes(encoded(adjudication))
    manifest['files']['adjudication']['sha256'] = audit.digest(adjudication_path.read_bytes())
    assert audit.admit(tmp_path, manifest)[2][1][0][2] == {'d0'}


@pytest.mark.parametrize('author', [None, '', '   '])
def test_authoring_receipt_requires_a_nonempty_author_identity(tmp_path, author):
    manifest = complete_artificial_manifest(tmp_path)
    record = manifest['files']['authoring_receipt']
    path = tmp_path / record['path']
    receipt = audit.parse(path.read_bytes())
    if author is None:
        receipt.pop('author')
    else:
        receipt['author'] = author
    path.write_bytes(encoded(receipt))
    record['sha256'] = audit.digest(path.read_bytes())
    with pytest.raises(ValueError, match='lacks author identity'):
        audit.admit(tmp_path, manifest)


@pytest.mark.parametrize('reviewer_index', [0, 1])
def test_corpus_author_cannot_be_either_independent_reviewer(tmp_path, reviewer_index):
    manifest = complete_artificial_manifest(tmp_path)
    record = manifest['files']['authoring_receipt']
    path = tmp_path / record['path']
    receipt = audit.parse(path.read_bytes())
    receipt['author'] = manifest['label_reviews'][reviewer_index]['reviewer']
    path.write_bytes(encoded(receipt))
    record['sha256'] = audit.digest(path.read_bytes())
    with pytest.raises(ValueError, match='author cannot count as an independent'):
        audit.admit(tmp_path, manifest)


def test_runtime_byte_change_cannot_be_approved_by_rebinding_its_manifest_hash(tmp_path):
    manifest = complete_artificial_manifest(tmp_path)
    relative = 'src/carr_library/semantic.py'
    path = tmp_path / relative
    path.write_bytes(path.read_bytes() + b'\n# Artificial contract-only byte change.\n')
    manifest['runtime_bindings'][relative] = audit.digest(path.read_bytes())
    with pytest.raises(ValueError, match='bindings differ from the approved protocol receiver'):
        audit.admit(tmp_path, manifest)


def test_approved_runtime_binding_map_is_independent_of_json_key_order(tmp_path):
    manifest = complete_artificial_manifest(tmp_path)
    manifest['runtime_bindings'] = dict(reversed(list(manifest['runtime_bindings'].items())))
    assert audit.admit(tmp_path, manifest)[0]['source']['receiver_sha'] == audit.APPROVED_SOURCE_SHA
