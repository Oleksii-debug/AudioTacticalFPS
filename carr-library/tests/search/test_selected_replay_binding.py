"""Receipt arithmetic rejection tests, explicitly not an execution witness."""
from hashlib import sha256
from pathlib import Path
import sys

import pytest
from carr_library.semantic import APPROVED_MANIFEST
from carr_library.semantic_cache import model_identity

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))
import qualify_independent_retrieval as qualification
import replay_selected_query_development as replay


def arithmetic_receipt():
    base = ROOT / 'docs/acceptance/res11-selected-development-20261209'
    fixture = replay.development.FIXTURE
    features, selection = base / 'first87-features.json', base / 'first87-selection.json'
    projected, observed, policies = replay.frozen_inputs(fixture.read_bytes(), features.read_bytes(),
                                                        selection.read_bytes())
    inventory = replay.source_inventory((fixture, features, selection, replay.development.PROTOCOL_PATH))
    rows = []
    for original, feature in zip(projected['scopes'], observed['scopes']):
        admitted = replay.development.predict(feature, .30, .20)[0]
        rows.append(dict(original, status='COMPLETE', admitted=admitted, predicted_admission=admitted,
            returned_document_ids=[original['document_id']] if admitted else [],
            source_verified_hits=int(admitted), search_milliseconds=1.0,
            selected_profile_identity=policies['selected_edition']['identity'],
            edition_id=sha256(('res11-gold-edition\0' + original['document_id']).encode()).hexdigest()[:32],
            revision_id='synthetic-receipt-only'))
    return dict(schema='res11-selected-product-replay/1', status='MATCH',
        source_commit='a' * 40, master_fixture_sha256=replay.development.FIXTURE_SHA256,
        first_feature_sha256=replay.FEATURE_SHA256, selection_sha256=replay.SELECTION_SHA256,
        development_source=replay.DEVELOPMENT_SOURCE, model_manifest=APPROVED_MANIFEST,
        model_identity=model_identity(APPROVED_MANIFEST), model_after_verified=True,
        source_unchanged=True, automatic_retry=False, model_instances=1, rank_observers=0,
        total_deadline_exceeded=False, elapsed_seconds=1.0,
        extra_rank_calls=0, diagnostic_overrides=False, admission_policy_catalog=policies,
        source_sha256=inventory, source_after_sha256=dict(inventory), scopes=rows,
        decision=replay.decision_summary(rows))


def test_frozen_fresh_v2_and_exposed_v1_remain_distinct_complete_inputs():
    fixtures = ROOT / 'tests/search/fixtures'
    policy = qualification.load_policy((fixtures / 'plan6_acceptance_policy_v1.json').read_bytes())
    for cohort in (qualification.COHORTS, qualification.FRESH_COHORTS):
        raws = {key: (fixtures / spec[0]).read_bytes() for key, spec in cohort.items()}
        assert qualification.verify_cohorts(raws, policy, cohorts=cohort) == {
            'works': 12, 'editions': 24, 'topic_queries': 36, 'selected_edition_queries': 36}
    assert set(qualification.COHORTS.values()).isdisjoint(qualification.FRESH_COHORTS.values())


def test_complete_replay_arithmetic_never_claims_independent_quality():
    result = qualification.bind_product_replay(arithmetic_receipt(), ROOT, 'a' * 40)
    assert result['status'] == 'MATCH'
    assert result['scope'] == 'DEVELOPMENT_REPLAY_NOT_INDEPENDENT_QUALITY'
    assert result['decision']['counts']['overall']['negative_false_positive_rate'] == 46 / 348


@pytest.mark.parametrize('mutation', ['missing', 'incomplete', 'foreign', 'changed-decision',
                                    'profile', 'different-source', 'changed-source', 'observer', 'late'])
def test_replay_binding_refuses_missing_foreign_or_relabelled_actual_evidence(mutation):
    report = arithmetic_receipt()
    if mutation == 'missing':
        report['scopes'].pop()
    elif mutation == 'incomplete':
        report['scopes'][0]['status'] = 'INCOMPLETE'
    elif mutation == 'foreign':
        row = next(row for row in report['scopes'] if row['admitted'])
        row['returned_document_ids'] = ['unselected-source']
    elif mutation == 'changed-decision':
        row = next(row for row in report['scopes'] if row['positive'] and row['admitted'])
        row.update(admitted=False, returned_document_ids=[], source_verified_hits=0)
        report['decision'] = replay.decision_summary(report['scopes'])
    elif mutation == 'profile':
        report['scopes'][0]['selected_profile_identity'] = '0' * 64
    elif mutation == 'different-source':
        report['source_commit'] = 'b' * 40
    elif mutation == 'changed-source':
        report['source_after_sha256'][next(iter(report['source_after_sha256']))] = '0' * 64
    elif mutation == 'late':
        report['elapsed_seconds'] = replay.TOTAL_SECONDS
    else:
        report['rank_observers'] = 1
    with pytest.raises(ValueError):
        qualification.bind_product_replay(report, ROOT, 'a' * 40)
