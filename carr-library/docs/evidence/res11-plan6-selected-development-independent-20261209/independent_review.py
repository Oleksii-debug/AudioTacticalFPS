"""Independent frozen development receipt audit; stdlib only, no inference."""
from __future__ import annotations

import ast
from collections import Counter
import hashlib
import json
import math
import os
from pathlib import Path
import posixpath
import re
import subprocess

ROOT = Path(__file__).resolve().parent
ART = ROOT / 'artifact'
REPO = Path('/workspace/scratch/cca6353bd6c7/selected-scope-development')
LOCAL = '32b9ad51455bf89e1943b99145a1de8376fa8c0f'
REMOTE = '87db720a2f28e6bc245813608f9ad3bb3e1a7cec'
TREE = '98eecffee2da52261829054911d1e306d3301303'
ENV = {**os.environ, 'GIT_NO_LAZY_FETCH': '1'}


def git(*args):
    return subprocess.check_output(['git', *args], cwd=REPO, env=ENV)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def encoded(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(',', ':'), allow_nan=False).encode()


def unique(pairs):
    obj = {}
    for key, value in pairs:
        assert key not in obj, ('duplicate JSON key', key)
        obj[key] = value
    return obj


def read(name):
    return json.loads((ART / name).read_text(encoding='utf-8-sig'),
                      object_pairs_hook=unique)


def finite(value, low=-1.000001, high=1.000001):
    assert type(value) in (float, int) and math.isfinite(value)
    assert low <= value <= high
    return value


def source_bytes(names):
    """Use immutable Git blobs, never execute repository modules."""
    tree = {}
    for entry in git('ls-tree', '-r', '-z', LOCAL).split(b'\0'):
        if not entry:
            continue
        meta, name = entry.split(b'\t', 1)
        mode, kind, oid = meta.split()
        if kind == b'blob':
            tree[name.decode()] = oid.decode()
    lookup = {}
    for name in names:
        full = posixpath.normpath('carr-library/' + name)
        assert full.startswith(('carr-library/', '.github/'))
        assert full in tree, full
        lookup[name] = tree[full]
    oids = list(dict.fromkeys(lookup.values()))
    child = subprocess.Popen(['git', 'cat-file', '--batch'], cwd=REPO,
                             env=ENV, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    raw, _ = child.communicate(('\n'.join(oids) + '\n').encode())
    assert child.returncode == 0
    data = {}
    pos = 0
    for oid in oids:
        end = raw.index(b'\n', pos)
        actual, kind, size = raw[pos:end].split()
        assert actual.decode() == oid and kind == b'blob'
        size = int(size)
        pos = end + 1
        body = raw[pos:pos + size]
        assert len(body) == size and raw[pos + size:pos + size + 1] == b'\n'
        assert hashlib.sha1(b'blob ' + str(size).encode() + b'\0' + body).hexdigest() == oid
        data[oid] = body
        pos += size + 1
    assert pos == len(raw)
    return {name: data[oid] for name, oid in lookup.items()}


def prediction(row, query_floor, coverage_floor):
    anchors = sorted(row['windows'], key=lambda x: (-x['cosine'], tuple(x['key'])))
    anchors = [x for x in anchors if x['cosine'] >= query_floor][:4]
    admitted, calls = False, 0
    for item in anchors:
        if item['coverage_state'] == 'empty-phrases':
            continue
        assert item['coverage_state'] == 'observed'
        calls += 1
        if item['coverage'] >= coverage_floor:
            admitted = True
            break
    return admitted, bool(row['thematic']['returned_document_ids']) or admitted, calls


def main():
    assert git('rev-parse', LOCAL + '^{tree}').decode().strip() == TREE
    report, before, after = read('features.json'), read('source-before.json'), read('source-after.json')
    assert report['source_commit'] == REMOTE
    assert (ART / 'tested-commit.txt').read_text(encoding='utf-8-sig').strip() == REMOTE
    assert report['status'] == 'COMPLETE' and report['source_unchanged'] is True
    assert before == after and len(before) == 1095
    assert report['source_sha256'] == report['source_after_sha256']
    hashes = dict(before)
    for key, value in report['source_sha256'].items():
        assert hashes.get(key, value) == value
        hashes[key] = value
    sources = source_bytes(hashes)
    mismatches = [p for p, expected in hashes.items() if sha(sources[p]) != expected]
    checkout_line_endings = []
    for path in mismatches:
        # This YAML is executed from the GitHub commit by Actions, rather than
        # imported from the Windows checkout. Package sources have * -text.
        # Preserve its exact checked-out hash; accept only this proven LF/CRLF
        # serialization difference, never a production/protocol byte change.
        assert path == '../.github/workflows/res11-selected-development.yml', path
        raw = sources[path]
        assert b'\r\n' not in raw and sha(raw.replace(b'\n', b'\r\n')) == hashes[path]
        checkout_line_endings.append(dict(path=path, git_sha256=sha(raw),
            checkout_sha256=hashes[path], exact_transform='LF to CRLF only',
            server_execution_source='GitHub Actions workflow at immutable87db / blob999edd28516b4e3e86fe6217f46657e8745561ce'))
    integrity = read('source-integrity.json')
    assert integrity['status'] == 'PASS' and integrity['changed'] == []
    assert integrity['candidate_selection'] == integrity['independent_qualification'] == 'NOT_RUN'
    protocol = read('frozen-protocol.json')
    protocol_path = 'docs/acceptance/res11-selected-development-20261209/PROTOCOL.json'
    assert (ART / 'frozen-protocol.json').read_bytes() == sources[protocol_path]
    assert report['protocol'] == protocol
    assert report['protocol_sha256'] == sha(sources[protocol_path]) == 'e11657b3a8894048c213932421a6cc688dfdb3c7d698fedcd2c4d1161068feb1'
    expected_versions = {'fastembed': '0.9.1', 'onnxruntime': '1.32.0',
                         'tokenizers': '0.23.3', 'numpy': '2.3.5'}
    assert report['versions'] == expected_versions
    versions = {x['name'].lower().replace('_', '-'): x['version'] for x in read('dependencies.json')}
    assert all(versions[name] == value for name, value in expected_versions.items())
    assert 'universal-research-library' not in versions
    manifest = None
    for node in ast.parse(sources['src/carr_library/semantic.py']).body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'APPROVED_MANIFEST' for t in node.targets):
            manifest = ast.literal_eval(node.value)
    assert manifest is not None and report['model_manifest'] == manifest
    assert read('model-acquisition.json') == manifest
    assert report['model_identity'] == '5d1d26d946cfc8068133cdc0239b7f47cc31e346bc400ddcb48a494adb7880d8'
    assert report['model_after_verified'] is True
    assert len(manifest['hashes']) == 9
    assert report['production_activation'] is False
    assert report['qualification'] == 'NOT_DECIDED'
    assert report['independent_cohort'] == 'NOT_READ_NOT_RUN'
    assert report['python_socket_policy'] == 'BLOCKED'
    assert report['native_egress'] == 'NOT_MEASURED'
    assert report['timing_scope'] == 'INSTRUMENTED_DEVELOPMENT_NOT_PRODUCT_LATENCY'
    assert finite(report['elapsed_seconds'], 0, 1200) > 0
    fw1, fw2 = read('firewall-before.json'), read('firewall-after.json')
    assert fw1['status'] == fw2['status'] == read('firewall-cleanup.json')['status'] == 'PASS'
    assert sorted(fw1['programs']) == sorted(fw2['programs']) == sorted(read('firewall-programs.json'))
    assert sorted(fw1['rules']) == sorted(fw2['rules']) == sorted(read('firewall-owned.json'))
    assert len(fw1['programs']) == len(fw1['rules']) == 2
    assert all(re.fullmatch(r'RES11-minilm-job-[0-9a-f]{32}-[01]', x) for x in fw1['rules'])
    assert fw1['attempt_measurement'] == fw2['attempt_measurement'] == 'NOT_MEASURED'
    source_gate = (ART / 'strict-diagnostic-source.txt').read_text(encoding='utf-8-sig')
    assert 'junit_passed=31, failed=0, skipped=0, pytest_exit=0' in source_gate
    assert 'Required suites complete: 1; passed=1; failed=0' in source_gate

    fixture_path = 'tests/search/fixtures/res11_threshold_calibration_uk_en_sk.json'
    master_raw = sources[fixture_path]
    assert sha(master_raw) == report['fixture_sha256'] == '3c509f5fd0d5d877807eea942dbe8bc8527828d33e37e518f5bee6e5883cf683'
    master = json.loads(master_raw, object_pairs_hook=unique)
    expected = []
    for qi, query in enumerate(master['queries'], 1):
        for di, doc in enumerate(master['documents'], 1):
            positive = doc['id'] in query['relevant']
            expected.append(dict(ordinal=len(expected) + 1, query_ordinal=qi,
                language=query['language'], document_ordinal=di, document_id=doc['id'],
                query_sha256=sha(query['text'].encode()), source_sha256=sha(doc['text'].encode()),
                positive=positive, scoped_relevant=[doc['id']] if positive else [],
                subgroup='positive' if positive else ('wrong-edition' if query['relevant'] else 'original-negative')))
    projection = dict(schema='res11-selected-development-projection/1',
                      master_fixture_sha256=sha(master_raw), master=master, scopes=expected)
    assert read('projection.json') == projection
    assert sha(encoded(projection)) == report['projection_sha256'] == 'd53900e320a297f3dd0590c224e1767c9e4f78ca5ab4ee54a238c109d2ac950c'
    assert sha((ART / 'projection.json').read_bytes()) == '3d4092126e043d9a18fb161367208df3b14072c94baf53f5aca0f22a850332d8'
    rows = report['scopes']
    assert len(rows) == len(expected) == 384
    by_doc, workspaces = {}, set()
    states, whole_texts = Counter(), 0
    for row, ex in zip(rows, expected):
        assert all(row[k] == v and type(row[k]) is type(v) for k, v in ex.items())
        assert row['status'] == 'COMPLETE'
        scope = tuple(row[k] for k in ('workspace_id', 'edition_id', 'revision_id'))
        assert all(type(v) is str and v for v in scope)
        assert scope[1] == sha(('res11-gold-edition\0' + ex['document_id']).encode())[:32]
        assert by_doc.setdefault(ex['document_id'], scope) == scope
        workspaces.add(scope[0])
        windows = row['windows']
        assert 0 < len(windows) <= 500
        original = master['documents'][ex['document_ordinal'] - 1]['text']
        keys = []
        for window in windows:
            key = window['key']; keys.append(tuple(key))
            assert len(key) == 4 and tuple(key[:3]) == scope
            assert all(type(v) is str and 0 < len(v) <= 256 for v in key)
            assert type(window['text']) is str and window['text'] and window['text'] in original
            assert sha(window['text'].encode()) == window['source_sha256']
            whole_texts += int(window['text'] == original)
            score = finite(window['cosine']); state = window['coverage_state']; states[state] += 1
            if score < .25:
                assert state == 'below-hit-floor' and window['coverage'] is None
            elif state == 'observed':
                finite(window['coverage'])
                assert window['paired_cosine_exact'] is True
                assert type(window['query_phrases']) is int and 1 <= window['query_phrases'] <= 24
                assert type(window['source_phrases']) is int and 1 <= window['source_phrases'] <= 384
            else:
                assert state == 'empty-phrases' and window['coverage'] is None
                assert window['query_phrases'] == 0 or window['source_phrases'] == 0
        assert len(keys) == len(set(keys))
        assert row['ordinary_inputs'] == [dict(key=w['key'], source_sha256=w['source_sha256']) for w in windows]
        assert row['extra_rank_calls'] == sum(w['coverage_state'] == 'observed' for w in windows)
        assert type(row['extra_embedded_texts']) is int and 0 <= row['extra_embedded_texts'] <= row['extra_rank_calls'] * 410
        sem, hybrid, _ = prediction(row, .25, 0)
        expected_keys = [w['key'] for w in sorted(windows, key=lambda x: (-x['cosine'], tuple(x['key']))) if w['cosine'] >= .25] if sem else []
        assert row['ordinary_returned_keys'] == expected_keys
        for mode in ('thematic', 'semantic'):
            item = row[mode]
            assert all(d == ex['document_id'] for d in item['returned_document_ids'])
            assert item['source_verified_hits'] == len(item['returned_document_ids'])
        assert bool(row['semantic']['returned_document_ids']) == hybrid
        finite(row['ordinary_rank_ms'], 0, 60000)
        finite(row['instrumented_scope_ms'], 0, 60000)
    assert len(workspaces) == 1 and len(by_doc) == 16
    assert whole_texts == 384 and sum(states.values()) == 384
    assert states['observed'] == 95 and states['below-hit-floor'] == 289

    grid = []
    for qfloor in protocol['query_grid']:
        for cfloor in protocol['coverage_grid']:
            counts = {name: dict(positive=0, retained_positive=0, negative=0, admitted_negative=0)
                      for name in ('overall', 'uk', 'en', 'sk')}
            groups = {name: dict(negative=0, admitted_negative=0)
                      for name in ('original-negative', 'wrong-edition')}
            calls, negative_queries = 0, set()
            for row in rows:
                _, admitted, cost = prediction(row, qfloor, cfloor)
                calls += cost
                for name in ('overall', row['language']):
                    c = counts[name]
                    if row['positive']:
                        c['positive'] += 1; c['retained_positive'] += int(admitted)
                    else:
                        c['negative'] += 1; c['admitted_negative'] += int(admitted)
                if not row['positive']:
                    c = groups[row['subgroup']]
                    c['negative'] += 1; c['admitted_negative'] += int(admitted)
                    if admitted and row['subgroup'] == 'original-negative':
                        negative_queries.add(row['query_ordinal'])
            feasible = all(c['positive'] > 0 and c['positive'] == c['retained_positive'] for c in counts.values())
            grid.append(dict(query_floor=qfloor, coverage_floor=cfloor, eligible=feasible,
                counts=counts, negative_subgroups=groups,
                original_negative_queries_admitted_any_scope=len(negative_queries),
                original_negative_query_denominator=12,
                predicted_coverage_window_evaluations=calls))
    assert len(grid) == 140
    eligible = [r for r in grid if r['eligible']]
    selected = min(eligible, key=lambda x: (x['counts']['overall']['admitted_negative'],
        x['predicted_coverage_window_evaluations'], x['query_floor'], x['coverage_floor'])) if eligible else None
    (ROOT / 'independent-candidate-table.json').write_bytes(encoded(grid) + b'\n')
    selected_result = dict(schema=1, protocol_sha256=report['protocol_sha256'],
        feature_receipt_sha256=sha((ART / 'features.json').read_bytes()),
        candidate_count=len(grid), feasible_count=len(eligible), selected=selected,
        status='CALIBRATION_CANDIDATE_REQUIRES_ACTUAL_REPLAY' if selected else 'NO_ADMISSIBLE_PROFILE',
        numerical_inputs='Only immutable 24-query/16-document development features; no original or fresh acceptance scores',
        model_inference_performed=False, production_activation=False)
    (ROOT / 'independent-selection.json').write_text(json.dumps(selected_result, indent=2) + '\n')
    audit = dict(schema=1, status='PASS_FOR_DEVELOPMENT_COLLECTION_AND_FROZEN_ARITHMETIC',
        source_commit=REMOTE, source_tree=TREE, source_equivalent_local_commit=LOCAL,
        run=48350811366, job=148470521258, artifact=16308493388,
        archive_sha256=sha((ROOT / 'artifact.zip').read_bytes()),
        feature_receipt_sha256=sha((ART / 'features.json').read_bytes()),
        source_files_compared_with_git=len(hashes), exact_git_bytes=len(hashes)-len(mismatches),
        source_before_after_count=len(before), feature_source_count=len(report['source_sha256']),
        unexplained_source_mismatches=[], checkout_line_endings=checkout_line_endings,
        versions=report['versions'], model_identity=report['model_identity'], model_files=9,
        model_after_verified=True, native_isolation_before_after_cleanup='PASS',
        native_network_attempts='NOT_MEASURED', source_contracts_passed=31,
        scopes=384, complete_original_text_windows=whole_texts, coverage_states=dict(states),
        positive_eligible_scopes=sum(r['positive'] and r['windows'][0]['cosine'] >= .25 for r in rows),
        positive_coverage_observations=sum(r['positive'] and r['windows'][0]['coverage_state'] == 'observed' for r in rows),
        extra_rank_calls=sum(r['extra_rank_calls'] for r in rows),
        elapsed_seconds=report['elapsed_seconds'], timing_scope=report['timing_scope'],
        candidate_count=140, feasible_count=len(eligible), selected=selected,
        reviewer_inference_calls=0, unchanged_policy='09aea2fd80e0b92ba57e8af4f9a698e22bbce0bc4683de2db7d3f31082282d62',
        preserved_first_result='fbdc1acd independent selected recall21/24 FAIL; not rescored or relabelled',
        limitations=['Development features and selector do not qualify production or an independent corpus.',
                    'Selection source uses exact current commit identity; run it in the immutable remote87db checkout.',
                    'Instrumented cached collection timing does not establish product latency.',
                    'All prior failures remain retained; no inference was repeated by this reviewer.'])
    (ROOT / 'independent-audit.json').write_text(json.dumps(audit, indent=2) + '\n')
    print(json.dumps(audit, indent=2))


if __name__ == '__main__':
    main()
