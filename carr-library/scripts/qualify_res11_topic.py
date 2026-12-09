"""Admit frozen prospective inputs and audit source-discovery rank receipts.

No model execution, downloads, ranking changes or threshold selection occurs
here. A numeric PASS still needs independent review of the original execution
and label evidence. All paths in the manifest are relative to carr-library.
"""
import argparse
from collections import Counter
from hashlib import sha256
import json
import math
from pathlib import Path
import re

from evaluate_retrieval import load_gold, score, unique_object
from verify_retrieval_receipt import require, verify


PROTOCOL_SHA256 = 'e7f1bb2efee36f133fd6966f6b8bbe2897ca49a30a45b67f031a9ceb7a822ba0'
PROTOCOL_FREEZE = '25b52e3293d9ed1a8052045d707a704aa909c9a2'
APPROVED_SOURCE_SHA = '27abb23a768aa4c03cc4b100cb4668fe7a89bed3'
# SHA256 of the ten-path map read from APPROVED_SOURCE_SHA, serialized with
# sorted keys, compact separators and ASCII. A manifest cannot reapprove a
# changed runtime merely by replacing its expected file hash.
APPROVED_RUNTIME_BINDINGS_SHA256 = '07705f94d17d07ba04e37e96081dcb02943faae23be2cf4748e43b26b6d77eed'
MODULES = ('carr_library.application', 'carr_library.search.thematic',
           'carr_library.semantic', 'carr_library.semantic_cache',
           'carr_library.search.semantic_windows',
           'carr_library.search.semantic_prominence',
           'carr_library.search.semantic_numeric')
RUNTIME_PATHS = tuple('src/' + m.replace('.', '/') + '.py' for m in MODULES) + (
    'scripts/evaluate_retrieval.py', 'scripts/verify_retrieval_receipt.py',
    'packaging/windows-semantic-cp311.lock')
ROLES = {'protocol', 'protocol_review', 'fixture', 'strata', 'blind_packet',
         'authoring_receipt', 'adjudication'}


def read(path, maximum=4 * 1024 * 1024):
    with path.open('rb') as stream:
        raw = stream.read(maximum + 1)
    require(0 < len(raw) <= maximum, 'Input size outside bound.')
    return raw


def parse(raw):
    def reject(value):
        raise ValueError('Non-finite JSON number: ' + value)
    return json.loads(raw.decode('utf-8-sig'), object_pairs_hook=unique_object,
                      parse_constant=reject)


def digest(value):
    return sha256(value).hexdigest()


def runtime_bindings_digest(bindings):
    return digest(json.dumps(bindings, sort_keys=True, separators=(',', ':'),
                             ensure_ascii=True).encode('ascii'))


def is_hash(value, length=64):
    return type(value) is str and re.fullmatch('[0-9a-f]{' + str(length) + '}', value)


def local_path(root, relative):
    require(type(relative) is str and relative and '\\' not in relative,
            'Invalid input path.')
    path = Path(relative)
    require(not path.is_absolute() and '..' not in path.parts,
            'Input paths must stay inside the declared package.')
    resolved = (root / path).resolve()
    require(resolved.is_relative_to(root.resolve()), 'Input escapes declared package.')
    return resolved


def bound_file(root, record):
    require(type(record) is dict and is_hash(record.get('sha256')),
            'Missing frozen input hash.')
    raw = read(local_path(root, record.get('path')))
    require(digest(raw) == record['sha256'], 'Frozen input changed: ' + record['path'])
    return raw


def admit_strata(raw, strata):
    docs, queries, works = load_gold(raw, with_works=True)
    require(len(docs) == 64 and len(queries) == 80,
            'Prospective corpus size or work count differs from protocol.')
    require(len({work for work, _ in works.values()}) >= 16,
            'At least sixteen distinct works are required.')
    require(type(strata) is dict and strata.get('schema') == 'res11-topic-prospective-strata/1',
            'Invalid prospective strata schema.')
    document_rows = strata.get('documents')
    require(type(document_rows) is list and len(document_rows) == len(docs),
            'Missing document metadata.')
    document_info = {}
    for row in document_rows:
        require(type(row) is dict and row.get('id') in docs and row['id'] not in document_info
                and row.get('language') in ('uk', 'en')
                and type(row.get('subject_area')) is str and row['subject_area'].strip(),
                'Invalid or duplicate document metadata.')
        document_info[row['id']] = row
    require(Counter(r['language'] for r in document_info.values()) == {'uk': 32, 'en': 32}
            and len({r['subject_area'] for r in document_info.values()}) >= 8,
            'Document language or subject-area quotas differ from protocol.')
    rows = strata.get('queries')
    require(type(rows) is list and len(rows) == len(queries), 'Missing query strata.')
    quotas, information_needs = Counter(), set()
    for ordinal, (row, (lang, _, relevant)) in enumerate(zip(rows, queries)):
        require(type(row) is dict and type(row.get('ordinal')) is int
                and row['ordinal'] == ordinal and row.get('language') == lang
                and lang in ('uk', 'en'), 'Query identity mismatch.')
        need = row.get('information_need_id')
        require(type(need) is str and need.strip() and need not in information_needs,
                'Information needs must be distinct and nonempty.')
        information_needs.add(need)
        forms = row.get('forms')
        require(type(forms) is list and len(forms) == len(set(forms))
                and set(forms) <= {'keywords', 'question', 'paraphrase'},
                'Invalid query forms.')
        require(type(row.get('topic_only')) is bool
                and type(row.get('no_copied_identifiers')) is bool,
                'Overlay annotations must be explicit booleans.')
        quotas.update((lang, 'form', form) for form in forms)
        cardinality, relation = row.get('cardinality'), row.get('relation')
        negative_kind = row.get('negative_kind')
        if relevant:
            require(1 <= len(relevant) <= 5 and negative_kind is None,
                    'Positive gold must be complete and contain one to five editions.')
            expected = 'one_or_two' if len(relevant) <= 2 else 'three_to_five'
            require(cardinality == expected and relation in ('same_language', 'cross_language'),
                    'Positive stratum does not match gold.')
            expected_language = lang if relation == 'same_language' else {'uk': 'en', 'en': 'uk'}[lang]
            require(all(document_info[key]['language'] == expected_language for key in relevant),
                    'Relevant source languages differ from the declared stratum.')
            if cardinality == 'three_to_five':
                require(len({works[key][0] for key in relevant}) >= 2,
                        'Multiple-source queries require at least two works.')
            quotas[(lang, cardinality, relation)] += 1
            quotas[(lang, 'topic_only')] += row['topic_only']
            if relation == 'cross_language':
                quotas[(lang, 'cross_no_identifiers')] += row['no_copied_identifiers']
        else:
            require(cardinality is None and relation is None
                    and negative_kind in ('near_domain', 'unrelated')
                    and row['topic_only'] is False, 'Invalid negative stratum.')
            quotas[(lang, 'negative', negative_kind)] += 1
    for lang in ('uk', 'en'):
        require(all(quotas[(lang, size, relation)] == 5
                    for size in ('one_or_two', 'three_to_five')
                    for relation in ('same_language', 'cross_language'))
                and all(quotas[(lang, 'negative', kind)] == 10
                        for kind in ('near_domain', 'unrelated'))
                and quotas[(lang, 'topic_only')] == 4
                and quotas[(lang, 'cross_no_identifiers')] >= 6
                and all(quotas[(lang, 'form', form)] >= 4
                        for form in ('keywords', 'question', 'paraphrase')),
                'Query quotas differ from the approved protocol.')
    return docs, queries, works, rows


def admit(root, manifest):
    require(type(manifest) is dict
            and manifest.get('schema') == 'res11-topic-qualification-manifest/1',
            'A frozen qualification manifest is required before inference.')
    files = manifest.get('files')
    require(type(files) is dict and set(files) == ROLES, 'Incomplete frozen input inventory.')
    inputs = {role: bound_file(root, record) for role, record in files.items()}
    require(digest(inputs['protocol']) == PROTOCOL_SHA256, 'Approved protocol bytes changed.')
    protocol = parse(inputs['protocol'])
    approval = parse(inputs['protocol_review'])
    require(approval.get('decision') == 'APPROVE_BEFORE_AUTHORING'
            and approval.get('protocol_sha256') == PROTOCOL_SHA256
            and approval.get('future_corpus_seen') is False
            and approval.get('candidate_inference_performed') is False,
            'Missing independent approval before authoring.')
    freeze = manifest.get('freeze', {})
    require(freeze.get('protocol_commit') == PROTOCOL_FREEZE
            and is_hash(freeze.get('corpus_commit'), 40), 'Missing publication freeze identities.')
    authoring = parse(inputs['authoring_receipt'])
    require(type(authoring) is dict and authoring.get('schema') == 'res11-topic-authoring/1'
            and type(authoring.get('author')) is str and authoring['author'].strip()
            and authoring['author'] == authoring['author'].strip()
            and authoring.get('protocol_commit') == PROTOCOL_FREEZE
            and authoring.get('protocol_sha256') == PROTOCOL_SHA256
            and authoring.get('candidate_inference_performed') is False
            and authoring.get('prior_corpora_seen') is False
            and authoring.get('prior_rankings_seen') is False,
            'Authoring receipt lacks author identity, protocol binding or no-inference declaration.')
    reviews = manifest.get('label_reviews')
    require(type(reviews) is list and len(reviews) == 2
            and len({r.get('reviewer') for r in reviews if type(r) is dict}) == 2
            and all(type(r.get('reviewer')) is str and r['reviewer'].strip()
                    and r['reviewer'] == r['reviewer'].strip() for r in reviews),
            'Two distinct independent label reviewers are required.')
    require(all(r['reviewer'] != authoring['author'] for r in reviews),
            'The corpus author cannot count as an independent label reviewer.')
    fixture = parse(inputs['fixture'])
    strata = parse(inputs['strata'])
    admitted = admit_strata(inputs['fixture'], strata)
    docs, queries, _, _ = admitted
    blind = parse(inputs['blind_packet'])
    require(type(blind) is dict and set(blind) == {'schema', 'documents', 'queries'}
            and blind['schema'] == 'res11-topic-blind-review/1'
            and blind['documents'] == fixture['documents']
            and blind['queries'] == [dict(ordinal=i, language=q['language'], text=q['text'])
                                    for i, q in enumerate(fixture['queries'])],
            'Blind packet differs from the corpus or exposes labels/strata.')
    review_hashes = []
    needs_resolution = set()
    for review in reviews:
        raw_review = bound_file(root, review)
        judgment = parse(raw_review)
        require(type(judgment) is dict and judgment.get('schema') == 'res11-topic-label-review/1'
                and judgment.get('reviewer') == review['reviewer']
                and judgment.get('blind_packet_sha256') == digest(inputs['blind_packet'])
                and judgment.get('labels_seen') is False and judgment.get('rankings_seen') is False
                and type(judgment.get('judgments')) is list and len(judgment['judgments']) == 80,
                'Incomplete or unbound independent label review.')
        for i, (row, (_, _, gold)) in enumerate(zip(judgment['judgments'], queries)):
            require(type(row) is dict and type(row.get('ordinal')) is int and row['ordinal'] == i
                    and type(row.get('reason')) is str and row['reason'].strip(),
                    'Missing per-query independent judgment.')
            for key in ('relevant', 'ambiguous'):
                require(type(row.get(key)) is list
                        and all(type(value) is str and value in docs for value in row[key])
                        and len(set(row[key])) == len(row[key]), 'Invalid independent relevance IDs.')
            require(not set(row['relevant']) & set(row['ambiguous']), 'Ambiguous relevance overlaps clear relevance.')
            if set(row['relevant']) != gold or row['ambiguous']:
                needs_resolution.add(i)
        review_hashes.append(digest(raw_review))
    require(len(set(review_hashes)) == 2, 'The same review cannot count twice.')
    adjudication = parse(inputs['adjudication'])
    require(adjudication.get('decision') == 'ACCEPT_LABELS_BEFORE_INFERENCE'
            and adjudication.get('fixture_sha256') == digest(inputs['fixture'])
            and adjudication.get('strata_sha256') == digest(inputs['strata'])
            and adjudication.get('blind_packet_sha256') == digest(inputs['blind_packet'])
            and adjudication.get('review_sha256') == review_hashes
            and adjudication.get('unresolved_disagreements') == [],
            'Unresolved or unbound independent label adjudication.')
    resolutions = adjudication.get('resolved_disagreements')
    require(type(resolutions) is list, 'Missing adjudication resolution inventory.')
    resolved = set()
    for row in resolutions:
        require(type(row) is dict and type(row.get('ordinal')) is int
                and 0 <= row['ordinal'] < len(queries) and row['ordinal'] not in resolved
                and type(row.get('final_relevant')) is list
                and all(type(key) is str for key in row['final_relevant'])
                and len(set(row['final_relevant'])) == len(row['final_relevant'])
                and set(row['final_relevant']) == queries[row['ordinal']][2]
                and type(row.get('reason')) is str and row['reason'].strip(),
                'Invalid or incomplete label adjudication resolution.')
        resolved.add(row['ordinal'])
    require(needs_resolution == resolved, 'Label disagreements and adjudication resolutions do not match.')
    bindings = manifest.get('runtime_bindings')
    require(type(bindings) is dict and set(bindings) == set(RUNTIME_PATHS)
            and all(is_hash(value) for value in bindings.values()),
            'Incomplete exact runtime binding.')
    require(protocol['source']['receiver_sha'] == APPROVED_SOURCE_SHA
            and runtime_bindings_digest(bindings) == APPROVED_RUNTIME_BINDINGS_SHA256,
            'Runtime bindings differ from the approved protocol receiver.')
    for relative, expected in bindings.items():
        require(digest(read(local_path(root, relative))) == expected,
                'Runtime differs from frozen qualification source: ' + relative)
    require(bindings['packaging/windows-semantic-cp311.lock']
            == protocol['engine']['windows_lock_sha256'], 'Approved Windows lock changed.')
    return protocol, inputs, admitted


def wilson(successes, count):
    if not count:
        return None
    z = 1.959963984540054
    fraction = successes / count
    divisor = 1 + z * z / count
    center = (fraction + z * z / (2 * count)) / divisor
    radius = z * math.sqrt(fraction * (1 - fraction) / count + z * z / (4 * count * count)) / divisor
    return [max(0.0, center - radius), min(1.0, center + radius)]


def summarize(rows):
    positives = [r for r in rows if r['positive']]
    negatives = [r for r in rows if not r['positive']]
    hits = sum(r['topic_hit_at_5'] for r in positives)
    false_positives = sum(r['false_positive'] for r in negatives)
    result = {'queries': len(rows), 'positive_queries': len(positives),
              'negative_queries': len(negatives), 'positive_queries_with_hit': hits,
              'negative_queries_with_results': false_positives}
    for name in ('topic_hit_at_5', 'mrr_at_5', 'recall_at_5', 'precision_at_5',
                 'ndcg_at_5', 'precision_ceiling_at_5'):
        result[name] = math.fsum(r[name] for r in positives) / len(positives) if positives else None
    result['negative_false_positive_rate'] = false_positives / len(negatives) if negatives else None
    result['hit_95_percent_wilson'] = wilson(hits, len(positives))
    result['negative_95_percent_wilson'] = wilson(false_positives, len(negatives))
    return result


def measurements(raw, report, strata):
    rankings = verify(raw, report)
    require(report['k'] == 5 and report['executed_modes'] == ['thematic', 'semantic'],
            'Real semantic execution at k=5 is required.')
    docs, queries, works, metadata = admit_strata(raw, strata)
    identities = tuple(docs)
    modes = {}
    for mode, orders in rankings.items():
        rows = []
        for i, (order, (lang, _, relevant), meta) in enumerate(zip(orders, queries, metadata), 1):
            values = score([identities[n - 1] for n in order], relevant, 5)
            row = {'ordinal': meta['ordinal'], 'report_case_ordinal': i,
                   'language': lang, 'positive': bool(relevant),
                   'information_need_id': meta['information_need_id'],
                   'topic_hit_at_5': int(bool(values['mrr'])),
                   'precision_ceiling_at_5': min(5, len(relevant)) / 5 if relevant else None,
                   'false_positive': values['false_positive']}
            row.update({name + '_at_5': values[name] for name in ('mrr', 'recall', 'precision', 'ndcg')})
            rows.append(row)
        groups = {'overall': rows, **{lang: [r for r in rows if r['language'] == lang] for lang in ('uk', 'en')}}
        selectors = {
            'multi_source': lambda m: m['cardinality'] == 'three_to_five',
            'targeted': lambda m: m['cardinality'] == 'one_or_two',
            'cross_language': lambda m: m['relation'] == 'cross_language',
            'same_language': lambda m: m['relation'] == 'same_language',
            'near_domain_negative': lambda m: m['negative_kind'] == 'near_domain',
            'unrelated_negative': lambda m: m['negative_kind'] == 'unrelated',
            'topic_only_overlay': lambda m: m['topic_only'],
        }
        for name, select in selectors.items():
            groups[name] = [row for row, meta in zip(rows, metadata) if select(meta)]
        modes[mode] = {'groups': {name: summarize(group) for name, group in groups.items()}, 'cases': rows}
    return modes


def judge(gates, groups):
    verdicts = []
    for key, thresholds in gates.items():
        if not key.endswith(('_min', '_max')):
            continue
        metric, comparison = key.rsplit('_', 1)
        for scope, threshold in thresholds.items():
            scopes = ('uk', 'en') if scope == 'each_language' else (scope,)
            for name in scopes:
                group = 'near_domain_negative' if name == 'near_domain' else name
                value = groups[group][metric]
                passes = value is not None and (value >= threshold if comparison == 'min' else value <= threshold)
                verdicts.append({'metric': metric, 'scope': group, 'value': value,
                                 comparison: threshold, 'verdict': 'PASS' if passes else 'FAIL'})
    require(len(verdicts) == 19, 'Approved gate inventory changed.')
    return verdicts


def verify_execution(root, manifest, protocol, report, firewall_directory):
    from carr_library.semantic import APPROVED_MANIFEST
    require(report.get('model') == APPROVED_MANIFEST
            and report.get('model_identity') == protocol['engine']['model_identity'],
            'Exact approved model identity missing.')
    profile = report.get('runtime_profile', {})
    require(profile.get('requested_provider') == 'CPUExecutionProvider'
            and profile.get('threads') == 2 and profile.get('minimum_similarity') == 0.25
            and profile.get('diagnostic_threshold_override') is False
            and profile.get('minimum_prominence') is None
            and profile.get('diagnostic_numeric_evidence') is False,
            'Diagnostic override or unexpected inference profile.')
    require(report.get('versions') == {'fastembed': '0.9.1', 'onnxruntime': '1.32.0',
                                      'tokenizers': '0.23.3', 'numpy': '2.3.5'},
            'Unexpected model runtime versions.')
    bindings = manifest['runtime_bindings']
    require(report.get('harness_sha256') == bindings['scripts/evaluate_retrieval.py']
            and report.get('module_sha256') == {
                name: bindings['src/' + name.replace('.', '/') + '.py'] for name in MODULES},
            'Reported execution source differs from the frozen source.')
    require(report.get('source_evidence', {}).get('semantic', {}).get('status') == 'PASS',
            'Semantic source integrity was not exercised successfully.')
    before, after, cleanup = (parse(read(firewall_directory / ('firewall-' + part + '.json')))
                              for part in ('before', 'after', 'cleanup'))
    require(before.get('status') == after.get('status') == cleanup.get('status') == 'PASS'
            and len(before.get('programs', [])) == len(after.get('programs', [])) == 2
            and len(before.get('rules', [])) == len(after.get('rules', [])) == 2
            and set(before['programs']) == set(after['programs'])
            and set(before['rules']) == set(after['rules'])
            and len(set(before.get('programs', []))) == 2
            and len(set(before.get('rules', []))) == 2
            and before.get('attempt_measurement') == after.get('attempt_measurement') == 'NOT_MEASURED',
            'Incomplete process firewall execution receipts.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path('.'))
    parser.add_argument('--manifest', required=True, type=Path)
    parser.add_argument('--report', type=Path)
    parser.add_argument('--firewall-directory', type=Path)
    args = parser.parse_args()
    if (args.report is None) != (args.firewall_directory is None):
        parser.error('Supply report and firewall directory together, or neither for preflight.')
    manifest_raw = read(args.manifest)
    manifest = parse(manifest_raw)
    protocol, inputs, _ = admit(args.root, manifest)
    result = {'schema': 'res11-prospective-topic-qualification/1',
              'manifest_sha256': digest(manifest_raw), 'protocol_sha256': PROTOCOL_SHA256,
              'runtime_source_commit': APPROVED_SOURCE_SHA,
              'runtime_bindings_sha256': APPROVED_RUNTIME_BINDINGS_SHA256,
              'auditor_sha256': digest(read(Path(__file__))),
              'fixture_sha256': digest(inputs['fixture']), 'strata_sha256': digest(inputs['strata']),
              'input_admission': 'PASS', 'inference': 'NOT_RUN_BY_THIS_AUDITOR',
              'label_review_scope': 'HASH_BOUND_EXTERNAL_JUDGMENTS; SEMANTIC_CORRECTNESS_NOT_AUTOMATED',
              'numeric_gate_verdict': 'NOT_RUN',
              'final_qualification': 'REQUIRES_INDEPENDENT_PRIMARY_EVIDENCE_REVIEW'}
    if args.report is not None:
        report_raw = read(args.report)
        report = parse(report_raw)
        modes = measurements(inputs['fixture'], report, parse(inputs['strata']))
        verify_execution(args.root, manifest, protocol, report, args.firewall_directory)
        verdicts = judge(protocol['proposed_gates'], modes['semantic']['groups'])
        result.update(original_report_sha256=digest(report_raw), modes=modes, gates=verdicts,
                      numeric_gate_verdict='PASS' if all(v['verdict'] == 'PASS' for v in verdicts) else 'FAIL',
                      process_firewall_receipts='PASS', attempt_measurement='NOT_MEASURED')
    print(json.dumps(result, ensure_ascii=False, allow_nan=False, sort_keys=True))
    if result['numeric_gate_verdict'] == 'FAIL':
        raise SystemExit(1)


if __name__ == '__main__':
    main()
