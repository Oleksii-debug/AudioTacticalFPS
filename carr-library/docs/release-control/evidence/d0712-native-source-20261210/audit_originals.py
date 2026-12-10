"""Offline independent intake of original D12 receipts; never runs a model."""
import argparse
import ast
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import zipfile

HERE = Path(__file__).parent
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--repository', type=Path, default=next(
    (p for p in (HERE, *HERE.parents) if (p / '.git').exists() and
     (p / 'carr-library/src/carr_library').is_dir()), HERE.parent / 'd0712-work'))
REPO = parser.parse_args().repository
BASE = 'c21f5a144cf78ee9db4777fb8c4243b98d89a775'
DONOR = '22cc52c857de60a6ffe542d3eca80b6d3e693cf1'
PUBLIC = 'dd4c3483ee868a327052b5abb86b6ef147c94621'
ANSWER = 'ccd236b46335faa05647689a0dedecb7b6124e36'


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def obj(ref, path):
    return subprocess.check_output(['git', 'show', ref + ':' + path], cwd=REPO)


def read(z, suffix):
    names = [name for name in z.namelist() if name == suffix or name.endswith('/' + suffix)]
    assert len(names) == 1, (suffix, names)
    return z.read(names[0])


def data(z, suffix):
    return json.loads(read(z, suffix))


inventory = []
for meta in json.loads((HERE / 'artifact-index.json').read_text()):
    path = HERE / meta['local_name']
    raw = path.read_bytes()
    assert len(raw) == meta['size_in_bytes']
    assert sha(raw) == meta['digest'].removeprefix('sha256:')
    with zipfile.ZipFile(path) as z:
        assert z.testzip() is None
        assert len(z.namelist()) == len(set(z.namelist()))
        members = [{ 'original_name': item.filename, 'bytes': item.file_size,
                     'sha256': sha(z.read(item)) } for item in z.infolist()]
    inventory.append(dict(artifact_id=meta['id'], original_artifact_name=meta['name'],
        local_name=path.name, bytes=len(raw), sha256=sha(raw), members=members))

source_ci = {}
for platform, artifact_id, job_id in [('linux', 16382385881, 148999535683), ('windows', 16381512539, 148999536107)]:
    with zipfile.ZipFile(HERE / ('source-%s-%s.zip' % (platform, artifact_id))) as z:
        assert read(z, 'source-commit.txt').decode('utf-8-sig').strip() == PUBLIC
        offline = read(z, 'source-tests.txt').decode('utf-8-sig')
        setup = read(z, 'setup-tests.txt').decode('utf-8-sig')
        for expected in [
            'tests/test_installed_setup.py: junit_passed=84, failed=0, skipped=0, pytest_exit=0',
            'tests/packaging/test_windows_bundle.py: junit_passed=30, failed=0, skipped=0, pytest_exit=0',
            '64 subtests passed', 'Required suites complete: 2; passed=2; failed=0',
        ]:
            assert expected in offline, (platform, expected)
        assert 'junit_passed=47, failed=0, skipped=0, pytest_exit=0' in setup
        assert 'Required suites complete: 1; passed=1; failed=0' in setup
        source_ci[platform] = dict(run_id=48502359743, job_id=job_id, artifact_id=artifact_id,
            source=PUBLIC, status='PASS', tests=161, subtests=64, failed=0, skipped=0)

with zipfile.ZipFile(HERE / 'native-16376640908.zip') as z:
    execution = data(z, 'ordinary-route/execution.json')
    native = data(z, 'ordinary-route/native-route.json')
    assert execution['status'] == native['status'] == 'PASS'
    assert execution['source_before'] == execution['source_after']
    assert execution['source_before']['source_commit'] == DONOR
    assert sha(read(z, 'ordinary-route/native-route.json')) == execution['native_report_sha256']
    for path, digest in execution['source_before']['source_sha256'].items():
        assert sha(obj(DONOR, 'carr-library/' + path)) == digest, path
    assert execution['model_posts'] == execution['model_posts_sent'] == 2
    assert not execution['observer_violations'] and not execution['automatic_retry']
    for call in execution['original_calls']:
        for field in ('request', 'response'):
            record = call[field]
            if isinstance(record, dict):
                raw = read(z, 'ordinary-route/' + record['file'])
                assert len(raw) == record['bytes'] and sha(raw) == record['sha256']
    saved = data(z, 'ordinary-route/save-and-reopen.json')
    assert saved['model_posts_after_reopen'] == saved['model_posts_before_reopen'] == 1
    assert saved['original_note_preserved'] and saved['reopened_rows_equal']
    stopped = data(z, 'ordinary-route/first-stop-outcome.json')
    assert stopped['call']['cancelled_observed'] and not stopped['retry']
    assert stopped['saved_note_count'] == saved['saved_note_count'] == 2
    assert data(z, 'ordinary-route/firewall-cleanup-worker.json')['status'] == 'PASS'
    assert data(z, 'ordinary-route/firewall-cleanup-liveness-worker.json')['status'] == 'QUIESCENT'
    assert data(z, 'ordinary-route/ordinary-controller-cleanup.json')['status'] == 'PASS'
    native_summary = dict(source=DONOR, run_id=48494028950, status='PASS_SCOPED_NATIVE_ROUTE',
        source_hashes_verified=len(execution['source_before']['source_sha256']),
        actual_uk_checks=len(native['checks']), original_posts=2, retry=False,
        source_integration='ONLY_OPTIONAL_RUNTIME_SETUP_IN_PR_3877',
        generated_answer_quality='NOT_ASSESSED', installed_application=False,
        human_nvda='NOT_RUN', physical_keyboard='NOT_RUN')

with zipfile.ZipFile(HERE / 'native-16376121636.zip') as z:
    native_summary['prerequisite_source_tests'] = 70
    native_summary['synthetic_native_checks'] = {}
    for language in ('en', 'uk'):
        report = data(z, 'native-' + language + '.json')
        assert report['status'] == 'PASS' and not report['errors']
        native_summary['synthetic_native_checks'][language] = len(report['checks'])

paths = json.loads((HERE / 'integration-paths.json').read_text())
closure = []
for path in paths:
    raw = (REPO / path).read_bytes()
    assert raw == obj(DONOR, path)
    closure.append(dict(path=path, sha256=sha(raw), donor_blob=subprocess.check_output(
        ['git', 'rev-parse', DONOR + ':' + path], cwd=REPO, text=True).strip()))
dependencies = ['audio/capture_process.py', 'audio/jobs.py', 'audio/model_manifest.py',
    'file_publication.py', 'installation_lease.py', 'native_checks.py', 'audio/paths.py',
    'provider_audio.py', 'provider_ocr.py']
for path in dependencies:
    p = 'carr-library/src/carr_library/' + path
    assert obj(BASE, p) == obj(DONOR, p)
provider_path = 'carr-library/src/carr_library/providers.py'
def node(raw, name):
    return ast.dump(next(n for n in ast.parse(raw).body if getattr(n, 'name', '') == name),
                    include_attributes=False)
assert node(obj(BASE, provider_path), 'ProviderProfile') == node(obj(DONOR, provider_path), 'ProviderProfile')
metadata_path = 'carr-library/src/carr_library/native_file_metadata.py'
for n in ast.parse(obj(DONOR, metadata_path)).body:
    if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        assert ast.dump(n, include_attributes=False) == node(obj(BASE, metadata_path), n.name)

with zipfile.ZipFile(HERE / 'p8_first_development.zip') as z:
    raw = read(z, 'features.json')
    features, selection = json.loads(raw), data(z, 'selection.json')
    assert sha(raw) == selection['features_sha256']
    rows = features['scopes']
    assert len(rows) == 384
    scored = 0
    for row in rows:
        for anchor in row['anchors']:
            for label in ('no', 'yes'):
                assert struct.unpack('<f', bytes.fromhex(anchor[label + '_logit_f32_hex']))[0] == anchor[label + '_logit']
            assert anchor['score'] == anchor['yes_logit'] - anchor['no_logit']
            assert anchor['pair_tokens'] == anchor['prefix_tokens'] + anchor['body_tokens'] + anchor['suffix_tokens'] <= 512
            scored += 1
        values = [a['score'] for a in row['anchors'] if a['selected_eligible']]
        assert (max(values) if values else None) == row['eligible_max_score']
    interval = selection['interval']
    cutoff = (interval['low'] + interval['high']) / 2
    assert interval['low'] < cutoff < interval['high'] and cutoff == selection['cutoff']
    predictions = [r['lexical'] or r['eligible_max_score'] is not None and r['eligible_max_score'] >= cutoff for r in rows]
    assert predictions == selection['predictions'] == selection['midpoint_predictions']
    counts = {}
    for language in ('overall', 'en', 'uk', 'sk'):
        selected = [(r, p) for r, p in zip(rows, predictions) if language == 'overall' or r['language'] == language]
        counts[language] = dict(positive=sum(r['positive'] for r, p in selected),
            retained_positive=sum(r['positive'] and p for r, p in selected),
            negative=sum(not r['positive'] for r, p in selected),
            admitted_negative=sum(not r['positive'] and p for r, p in selected))
    assert counts == selection['counts']
    p8_development = dict(run_id=48492342637, scopes=384, raw_logit_pairs_verified=scored,
        counts=counts, cutoff=cutoff, status=selection['status'], quality_acceptance='NOT_ASSESSED')

with zipfile.ZipFile(HERE / 'p8_first_ordinary.zip') as z:
    p8_quality = data(z, 'p8-regression-qualification.json')
    replay_raw = read(z, 'selected-product-replay.json')
    assert sha(replay_raw) == p8_quality['selected_development_replay_sha256']
    replay = json.loads(replay_raw)
    assert len(replay['scopes']) == 384
    differences = [row['ordinal'] for row in replay['scopes'] if row['admitted'] != row['predicted_admission']]
    assert differences == replay['decision']['prediction_mismatches']
    assert len(p8_quality['all_primary_execution']['reports']) == 21
    assert p8_quality['source_execution']['source_commit'] == '2e855b2d8e508af237b3d2542f870d8b8510292a'
    for name, qualification in p8_quality['all_primary_execution']['reports'].items():
        assert qualification['identity'] == 'MATCH'
        assert data(z, name)['harness_sha256'] == p8_quality['source_execution']['harness_sha256']
    p8_ordinary = dict(run_id=48499847329, source='2e855b2d8e508af237b3d2542f870d8b8510292a',
        status=p8_quality['status'], primary_reports=21, quality_reports=p8_quality['quality_report_count'],
        decision=p8_quality['decision'], replay_mismatches=differences,
        replay_counts=replay['decision']['counts'], fresh_cohorts=0, production_activation=False)

with zipfile.ZipFile(HERE / 'proof_first90_aggregate.zip') as z:
    aggregate = data(z, 'result.json')
campaign_ref = 'carr-library/docs/evidence/res11-local-research-answers-20261209/v15/proof-regression-prerequisites.json'
campaign_original = obj(ANSWER, campaign_ref)
hash_count = asset_count = call_count = automatic_passes = 0
answer_cases, failures = [], []
for archive in sorted(HERE.glob('proof_v*.zip')):
    with zipfile.ZipFile(archive) as z:
        campaign_raw = read(z, 'campaign.json')
        assert campaign_raw == campaign_original
        campaign = json.loads(campaign_raw)
        report = data(z, 'cohort-report.json')
        expected = next(c for c in aggregate['cohorts'] if c['cohort_id'] == report['cohort_id'])
        assert report == expected
        for record in [campaign['policy'], next(c for c in campaign['cohorts'] if c['id'] == report['cohort_id'])]:
            assert sha(obj(ANSWER, 'carr-library/' + record['path'])) == record['sha256']
        raw_result = data(z, 'actual/result.json')
        assert len(raw_result['cases']) == 10
        for i, case in enumerate(raw_result['cases'], 1):
            prefix = 'actual/case-%02d/' % i
            wire = report['wire_audit'][i - 1]
            for name, field in [('request.json', 'request_artifact_sha256'), ('response.json', 'response_artifact_sha256'), ('input.json', 'selected_input_sha256')]:
                assert sha(read(z, prefix + name)) == wire[field]
                hash_count += 1
            response = data(z, prefix + 'response.json')
            assert response['choices'][0]['finish_reason'] == 'stop'
            selected = data(z, prefix + 'input.json')
            for source in selected['sources']:
                anchor = source['anchor']
                digest = anchor['identity']['asset_sha256']
                names = [n for n in z.namelist() if '/synthetic-library/originals/' in n and Path(n).stem == digest]
                assert len(names) == 1, names
                raw = z.read(names[0])
                assert sha(raw) == digest == anchor['raw_sha256']
                text = raw.decode('utf-8')
                assert text[anchor['start']:anchor['end']] == anchor['quote']
                asset_count += 1
            assert case['model_calls'] == 1
            call_count += 1
            automatic_passes += case['all_automatic_checks_pass']
            answer_cases.append(dict(cohort=report['cohort_id'], case=i, id=case['id'], automatic_pass=case['all_automatic_checks_pass']))
            if not case['all_automatic_checks_pass']:
                failures.append(dict(cohort=report['cohort_id'], case=i, id=case['id'],
                    checks=case['checks'], claims=case['claims'], reason=case['reason']))
assert call_count == 90 and automatic_passes == aggregate['automatic_passes'] == 86
review = dict(schema='resonance-d0712-independent-intake/1', status='DONE_SCOPED_INTAKE',
    published_source=PUBLIC, product_scope='OPTIONAL_INERT_RUNTIME_SETUP_ONLY', source_files=closure,
    unchanged_direct_dependency_modules=dependencies, provider_profile_ast='MATCH',
    receiver_native_metadata_original_functions='MATCH_RECEIVER_ADDITIONS_PRESERVED',
    local_strict_tests=dict(packaging=30, packaging_subtests=64, installed_handoff=84, setup=47, failures=0, skips=0),
    first_source_ci=source_ci, native=native_summary, p8_development=p8_development, p8_ordinary=p8_ordinary,
    answer=dict(run_id=48492143013, source=ANSWER, original_status='FAIL', automatic_passes=automatic_passes,
        first_calls=call_count, first_response_envelopes=90, request_response_input_digests=hash_count,
        source_asset_and_anchor_checks=asset_count, reported_restore_receipts=9,
        independent_restore_replay='NOT_RUN', all_claim_semantic_review='NOT_COMPLETED',
        original_failures=failures, cases=answer_cases, fresh_cohorts=0, production_activation=False),
    archives=len(inventory), archived_members=sum(len(x['members']) for x in inventory),
    model_inference_by_this_review=False, D12_B='IN_PROGRESS', whole_Plan6='IN_PROGRESS')
(HERE / 'archive-manifest.json').write_text(json.dumps(inventory, ensure_ascii=False, indent=2) + '\n')
(HERE / 'review.json').write_text(json.dumps(review, ensure_ascii=False, indent=2) + '\n')
print(json.dumps(dict(status='PASS_OFFLINE_INTAKE', archives=len(inventory), members=review['archived_members'],
    source_files=len(closure), raw_calls=call_count, raw_hashes=hash_count, source_anchors=asset_count,
    answer_original_automatic=automatic_passes, p8_original_failures=len(p8_quality['decision']['failures']))))
