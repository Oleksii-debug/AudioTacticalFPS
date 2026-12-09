"""Read-only stdlib verification of original ZIPs and review-to-output bindings.

This verifies evidence integrity, not the independently authored semantic judgments.
It imports no product code, makes no network request and executes no model or test.
"""
import argparse
import collections
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import stat
import zipfile

SOURCE = '7aa886498bc7093987128554f21948fa9963c599'
RUN = 48425583114
POLICY = 'e610692c6a5bf65c2d2ddddfc654d88641fb12c09ca002b003a27e67c5ad89fc'

def sha(raw):
    return hashlib.sha256(raw).hexdigest()

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--originals', required=True, type=Path,
        help='Directory containing the ten unchanged source/native/regression-vN/aggregate ZIPs.')
    parser.add_argument('--packet', type=Path, default=Path(__file__).resolve().parent)
    args = parser.parse_args()
    bindings = json.loads((args.packet/'primary-evidence-bindings.json').read_text())
    raw_review = (args.packet/'independent-semantic-review.json').read_bytes()
    raw_api = (args.packet/'api-snapshot.json').read_bytes()
    assert sha(raw_review) == bindings['semantic_review_sha256']
    assert sha(raw_api) == bindings['api_snapshot_sha256']
    review, api = json.loads(raw_review), json.loads(raw_api)
    assert review['source_commit'] == bindings['source_commit'] == api['run']['head_sha'] == SOURCE
    assert review['run_id'] == bindings['run_id'] == api['run']['id'] == RUN
    assert api['run']['run_attempt'] == 1 and api['run']['status'] == 'completed'
    assert api['run']['conclusion'] == 'failure'
    assert len(bindings['original_archives']) == 10 and len(review['cases']) == 70
    verified_members = 0
    for archive in bindings['original_archives']:
        raw = (args.originals/archive['file']).read_bytes()
        assert len(raw) == archive['bytes'] and sha(raw) == archive['sha256']
        assert hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest() == archive['git_blob']
        meta = next(x for x in api['artifacts']['artifacts'] if x['id'] == archive['artifact_id'])
        assert meta['name'] == archive['api_name'] and meta['size_in_bytes'] == len(raw)
        assert meta['digest'] == 'sha256:'+archive['sha256']
        assert meta['workflow_run']['id'] == RUN and meta['workflow_run']['head_sha'] == SOURCE
        with zipfile.ZipFile(args.originals/archive['file']) as z:
            members = z.infolist()
            assert len(members) == archive['members'] and len({x.filename for x in members}) == len(members)
            assert z.testzip() is None
            for member in members:
                name = member.filename
                path = PurePosixPath(name)
                assert name and '\x00' not in name and '\\' not in name and ':' not in name
                assert not path.is_absolute() and '..' not in path.parts and '.' not in path.parts
                assert str(path) == name.rstrip('/') and not member.flag_bits & 1
                assert stat.S_IFMT(member.external_attr >> 16) in (0, stat.S_IFREG, stat.S_IFDIR)
            verified_members += len(members)
            label = archive['label']
            if label.startswith('regression-'):
                group = next(x for x in review['cohorts'] if x['cohort'] == label)
                assert z.read('source-commit.txt').decode().strip() == SOURCE
                assert sha(z.read('actual/frozen-corpus.json')) == group['fixture_sha256']
                assert sha(z.read('actual/frozen-policy.json')) == POLICY
                for item in group['original_bindings']:
                    data = z.read(item['path'])
                    assert len(data) == item['bytes'] and sha(data) == item['sha256']
                for case in [c for c in review['cases'] if c['cohort'] == label]:
                    prefix = f"actual/case-{case['case_number']:02}/"
                    result = json.loads(z.read(prefix+'result.json'))
                    draft = json.loads(z.read(prefix+'draft.json'))
                    request = json.loads(z.read(prefix+'request.json'))
                    response = json.loads(z.read(prefix+'response.json'))
                    wire = json.loads(response['choices'][0]['message']['content'])
                    assert result['claims'] == case['actual_displayed_claims']
                    assert [{k:c[k] for k in ('text','evidence')} for c in result['claims']] == draft['claims']
                    assert draft['input']['question'] == case['original_question']
                    assert draft['status'] == case['observed_draft_status']
                    assert result['model_calls'] == 1 and request['max_tokens'] == 1536
                    assert wire['schema'] == 'carr-research-draft/5'
                    if any(p['verdict'] == 'missing' for p in wire['parts']):
                        assert draft['status'] == 'abstain' and not draft['claims']
                    else:
                        assert [p['finding'] for p in wire['parts']] == [c['text'] for c in draft['claims']]
                    for item in case['original_artifact_bindings']:
                        data = z.read(item['path'])
                        assert len(data) == item['bytes'] and sha(data) == item['sha256']
    assert verified_members == bindings['archive_members']
    counts = collections.Counter(c['reviewer_verdict'] for c in review['cases'])
    assert counts['PASS'] == review['semantic_passes'] == 59
    assert counts['FAIL'] == review['semantic_failures'] == 11
    print(json.dumps({'status':'ORIGINAL_BYTES_AND_REVIEW_BINDINGS_MATCH',
        'archives':10,'members':verified_members,'cases':70,'original_model_calls':70,
        'reviewer_model_calls':0,'reported_semantic_passes':59,'reported_semantic_failures':11,
        'semantic_judgments_recomputed':False,'fresh_cases':0,'production_acceptance':False},sort_keys=True))

if __name__ == '__main__':
    main()
