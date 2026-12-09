"""One fixed development-only MiniLM/BGE query calibration; no holdout input.

Score once, save complete features, then select without further inference.
This neither changes production search nor certifies independent quality.
"""
import argparse
from hashlib import sha256
import importlib.metadata
import json
import math
import os
from pathlib import Path
import re
import subprocess
from time import monotonic, perf_counter
from unittest.mock import patch

import evaluate_retrieval
import evaluate_retrieval_cascade as cascade
from verify_retrieval_receipt import verify
from carr_library import semantic


CALIBRATION_SHA256 = '3c509f5fd0d5d877807eea942dbe8bc8527828d33e37e518f5bee6e5883cf683'
LANGUAGES = ('uk', 'en', 'sk')
FALLBACK_FLOORS = (.45, .50, .55, .60, .65)
RUNTIME_VERSIONS = {'fastembed': '0.9.1', 'onnxruntime': '1.32.0',
                    'tokenizers': '0.23.3', 'numpy': '2.3.5'}
MINILM_CLASS = semantic.OfflineSemanticRanker
ROOT = Path(__file__).resolve().parents[1]
PROTOCOL_PATH = ROOT / 'docs/evidence/res11-relevance-cascade-20261209/joint-query-calibration/PROTOCOL.md'
FROZEN_SOURCES = {
    'src/carr_library/semantic.py': '10e42f2f2a41e7365d0109f830a130225178b4b6fae60b7fdeb51200f1c6967a',
    'scripts/evaluate_retrieval.py': '8efea9f5e9eab85b9cc46f16fada2296c1fe476f9c2a2f85632c347f3d19c2f3',
    'scripts/evaluate_retrieval_cascade.py': '5751e08ba53845b43cd403dfed072f32b7c3ab545f3683aa418884ff12e1527e',
}
PROFILE = {
    'id': 'minilm-bge-whole-query-or-calibration-v1',
    'minimum_similarity': .25, 'maximum_pair_tokens': 512,
    'batch_size': 1, 'threads': 2, 'provider': 'CPUExecutionProvider',
    'decision': 'eligible_nonempty AND (max eligible BGE >= t OR max eligible MiniLM >= u)',
    'collection': 'all eligible pairs exactly once; no early stop',
    'ranking': 'preserve the complete original MiniLM .25 order',
    'minilm_fallback_candidates': list(FALLBACK_FLOORS) + [None],
    'bge_candidates': 'distinct observed finite query maxima plus disabled',
    'disabled_channel': None, 'minimum_positive_retention': 1.0,
    'retention_scope': ['overall', *LANGUAGES],
    'objective': 'minimum negative query count; highest u; highest t; disabled sorts highest',
    'production_activation': False,
}


def finite(value):
    return type(value) in (int, float) and math.isfinite(value)


def fixed_fixture(raw):
    if type(raw) is not bytes or sha256(raw).hexdigest() != CALIBRATION_SHA256:
        raise ValueError('Only the unchanged 24-query development fixture is permitted.')
    docs, queries = evaluate_retrieval.load_gold(raw)
    if len(docs) != 16 or len(queries) != 24:
        raise ValueError('Development scope changed.')
    for language in LANGUAGES:
        rows = [bool(relevant) for lang, _, relevant in queries if lang == language]
        if len(rows) != 8 or sum(rows) != 4:
            raise ValueError('Development language/label counts changed.')
    return docs, queries


def source_identity():
    hashes = {name: sha256((ROOT / name).read_bytes()).hexdigest()
              for name in (*FROZEN_SOURCES, 'scripts/verify_retrieval_receipt.py',
                           'scripts/calibrate_joint_query_admission.py',
                           'packaging/windows-semantic-cp311.lock')}
    if any(hashes[name] != expected for name, expected in FROZEN_SOURCES.items()):
        raise ValueError('The pinned original scoring path changed.')
    hashes['protocol'] = sha256(PROTOCOL_PATH.read_bytes()).hexdigest()
    return hashes


def validate_rows(rows):
    fields = {'ordinal', 'language', 'positive', 'eligible_windows', 'minilm_top', 'bge_top'}
    if type(rows) is not list or len(rows) != 24:
        raise ValueError('The selector requires all 24 development queries.')
    seen = set()
    for row in rows:
        if (type(row) is not dict or set(row) != fields
                or type(row['ordinal']) is not int or not 1 <= row['ordinal'] <= 24
                or row['ordinal'] in seen or row['language'] not in LANGUAGES
                or type(row['positive']) is not bool
                or type(row['eligible_windows']) is not int
                or not 0 <= row['eligible_windows'] <= 500):
            raise ValueError('Invalid or duplicate development query evidence.')
        seen.add(row['ordinal'])
        if row['eligible_windows']:
            if (not finite(row['minilm_top']) or row['minilm_top'] < .25
                    or not finite(row['bge_top'])):
                raise ValueError('Every eligible query needs both complete finite scores.')
        elif row['minilm_top'] is not None or row['bge_top'] is not None:
            raise ValueError('An empty eligible scope cannot supply an admission score.')
    for language in LANGUAGES:
        scoped = [r for r in rows if r['language'] == language]
        if len(scoped) != 8 or sum(r['positive'] for r in scoped) != 4:
            raise ValueError('The selector cannot omit or rebalance a language.')


def admits(row, bge_floor, minilm_floor):
    return bool(row['eligible_windows'] and (
        (bge_floor is not None and row['bge_top'] >= bge_floor)
        or (minilm_floor is not None and row['minilm_top'] >= minilm_floor)))


def select(rows):
    """Exhaustive fixed two-score rule; labels never become an inference input."""
    validate_rows(rows)
    bge_floors = sorted({r['bge_top'] for r in rows if r['eligible_windows']}) + [None]
    candidates = []
    for bge_floor in bge_floors:
        for minilm_floor in (*FALLBACK_FLOORS, None):
            counts = {}
            for language in ('overall', *LANGUAGES):
                group = [r for r in rows if language == 'overall' or r['language'] == language]
                counts[language] = {
                    'positives': sum(r['positive'] for r in group),
                    'retained_positives': sum(r['positive'] and admits(r, bge_floor, minilm_floor)
                                              for r in group),
                    'negatives': sum(not r['positive'] for r in group),
                    'admitted_negatives': sum(not r['positive'] and admits(r, bge_floor, minilm_floor)
                                             for r in group),
                }
            feasible = all(c['retained_positives'] == c['positives'] for c in counts.values())
            candidates.append({'bge_floor': bge_floor, 'minilm_floor': minilm_floor,
                               'feasible': feasible, 'counts': counts})
    eligible = [row for row in candidates if row['feasible']]
    def priority(row):
        high = lambda x: float('inf') if x is None else x
        return (row['counts']['overall']['admitted_negatives'],
                -high(row['minilm_floor']), -high(row['bge_floor']))
    chosen = min(eligible, key=priority) if eligible else None
    return {'selected': chosen, 'candidates': candidates,
            'selection_status': 'SELECTED_DEVELOPMENT_CANDIDATE' if chosen else 'NO_FEASIBLE_CANDIDATE',
            'selection_scope': 'DECLARED_DEVELOPMENT_QUERIES_ONLY',
            'qualification': 'NOT_DECIDED', 'independent_cohort': 'NOT_RUN',
            'production_activation': False}


class ObservedMath:
    """Observe only this module's original fsum; all numeric work is unchanged."""
    def __init__(self, original, check):
        self.original, self.check, self.scores = original, check, []

    def __getattr__(self, name):
        return getattr(self.original, name)

    def fsum(self, values):
        self.check()
        result = self.original.fsum(values)
        if not finite(result):
            raise ValueError('Non-finite MiniLM score.')
        self.scores.append(result)
        self.check()
        return result


class DevelopmentCollector(cascade.DiagnosticCascade):
    """Use real pinned models; preserve the ordinary application ranking."""
    def rank(self, query, candidates, *, cancelled=lambda: False, timeout=60.0, cache=None):
        if not callable(cancelled) or type(timeout) not in (int, float) or not 0 < timeout <= 60:
            raise ValueError('Invalid semantic runtime budget.')
        deadline, latched = monotonic() + timeout, False
        def check():
            nonlocal latched
            latched = latched or cancelled() or monotonic() >= deadline
            if latched:
                raise TimeoutError('Joint calibration cancelled or timed out.')
        check()
        bounded = []
        for candidate in candidates:
            check()
            if len(bounded) >= 500:
                raise semantic.SemanticCapacityExceeded('Semantic candidate budget exceeded.')
            bounded.append(candidate)
        candidates = tuple(bounded)
        observation = ObservedMath(semantic.math, check)
        with patch.object(semantic, 'math', observation):
            admitted = MINILM_CLASS.rank(
                self, query, candidates, cancelled=cancelled,
                timeout=min(timeout, max(.000001, deadline - monotonic())), cache=cache)
        check()
        if len(observation.scores) != len(candidates):
            raise ValueError('MiniLM did not expose exactly one score per original candidate.')
        scored = [(key, value) for (key, _), value in zip(candidates, observation.scores)]
        expected = [key for key, value in sorted(scored, key=lambda x: (-x[1], x[0])) if value >= .25]
        if admitted != expected or self.minimum_similarity != .25 or getattr(self, 'minimum_prominence', None) is not None:
            raise ValueError('The original MiniLM .25 ordering or eligibility changed.')
        source = dict(candidates)
        pairs = []
        for key in admitted:
            check()
            document = source[key]
            cascade.verify_pair(self.coverage, self.reranker.model.tokenizer, query, document)
            check()
            values = []
            started = perf_counter()
            for value in self.reranker.rerank(query, [document], batch_size=1):
                check()
                if values or not finite(value):
                    raise ValueError('Each eligible pair must produce one finite BGE score.')
                values.append(float(value))
            check()
            if len(values) != 1:
                raise ValueError('Missing BGE score; no pair may be dropped.')
            pairs.append({'window': list(key), 'logit': values[0],
                          'milliseconds': (perf_counter() - started) * 1000})
        check()
        self.reranker_cases.append({
            'query_sha256': sha256(query.encode('utf-8')).hexdigest(),
            'candidate_scores': [
                {'window': list(key), 'source_sha256': sha256(text.encode('utf-8')).hexdigest(),
                 'cosine': value}
                for (key, text), value in zip(candidates, observation.scores)],
            'pairs': pairs,
        })
        check()
        return admitted


def features(raw, receipt):
    """Bind every collected pair to the fixed query and original source scope."""
    docs, queries = fixed_fixture(raw)
    if (type(receipt) is not dict or receipt.get('schema') != 'carr-joint-query-calibration-scores/1'
            or type(receipt.get('source_commit')) is not str
            or not re.fullmatch('[0-9a-f]{40}', receipt['source_commit'])
            or receipt.get('production_activation') is not False
            or receipt.get('independent_cohort') != 'NOT_RUN'
            or receipt.get('python_socket_policy') != 'BLOCKED'
            or receipt.get('native_egress') != 'NOT_MEASURED'):
        raise ValueError('Invalid development execution receipt.')
    if os.environ.get('EXPECTED_SOURCE', receipt['source_commit']) != receipt['source_commit']:
        raise ValueError('The stored score source differs from the declared checkout.')
    baseline = receipt['baseline']
    verify(raw, baseline)
    if (receipt.get('fixture_sha256') != CALIBRATION_SHA256 or receipt.get('profile') != PROFILE
            or receipt.get('source_sha256') != source_identity()
            or receipt.get('versions') != RUNTIME_VERSIONS
            or receipt.get('reranker') != cascade.RERANKER
            or baseline['executed_modes'] != ['thematic', 'semantic'] or baseline['k'] != 5
            or baseline['semantic_status'] != 'EXECUTED'
            or baseline['runtime_profile']['requested_provider'] != 'CPUExecutionProvider'
            or type(baseline['runtime_profile']['threads']) is not int
            or baseline['runtime_profile']['threads'] != 2
            or baseline['runtime_profile']['minimum_similarity'] != .25
            or baseline['runtime_profile']['diagnostic_threshold_override'] is not False
            or baseline['runtime_profile']['minimum_prominence'] is not None
            or baseline['runtime_profile']['diagnostic_numeric_evidence'] is not False
            or baseline['source_checks'] != 'PASS'
            or baseline['python_socket_policy'] != 'BLOCKED'
            or baseline['native_egress'] != 'NOT_MEASURED'
            or baseline['versions'] != RUNTIME_VERSIONS):
        raise ValueError('Development receipt source, model or execution profile changed.')
    from carr_library.semantic_cache import model_identity
    if (baseline['model'] != semantic.APPROVED_MANIFEST
            or baseline['model_identity'] != model_identity(semantic.APPROVED_MANIFEST)):
        raise ValueError('The approved MiniLM identity changed.')
    for module, expected in baseline['module_sha256'].items():
        if sha256(ROOT.joinpath('src', *module.split('.')).with_suffix('.py').read_bytes()).hexdigest() != expected:
            raise ValueError('The baseline runtime module hash changed.')
    if baseline['harness_sha256'] != FROZEN_SOURCES['scripts/evaluate_retrieval.py']:
        raise ValueError('The original evaluator changed.')
    case_rows = receipt['queries']
    if type(case_rows) is not list or len(case_rows) != len(queries):
        raise ValueError('Missing or extra query collection.')
    editions = {sha256(('res11-gold-edition\0' + identity).encode()).hexdigest()[:32] for identity in docs}
    output = []
    semantic_rows = baseline['modes']['semantic']['cases']
    thematic_rows = baseline['modes']['thematic']['cases']
    for index, ((language, query, relevant), case) in enumerate(zip(queries, case_rows)):
        if (type(case) is not dict or set(case) != {'query_sha256', 'candidate_scores', 'pairs'}
                or case['query_sha256'] != sha256(query.encode('utf-8')).hexdigest()):
            raise ValueError('A collected query differs from the frozen input.')
        if relevant and (semantic_rows[index]['recall'] != 1 or semantic_rows[index]['mrr'] != 1):
            raise ValueError('The baseline failed complete positive calibration retrieval.')
        if not relevant and thematic_rows[index]['returned_document_ordinals']:
            raise ValueError('A lexical-only negative cannot be hidden by an admission selector.')
        scores, seen = [], set()
        if type(case['candidate_scores']) is not list or len(case['candidate_scores']) > 500:
            raise ValueError('Invalid candidate inventory.')
        for entry in case['candidate_scores']:
            if type(entry) is not dict or set(entry) != {'window', 'source_sha256', 'cosine'}:
                raise ValueError('Invalid candidate score record.')
            key = entry['window']
            if (type(key) is not list or len(key) != 4
                    or any(type(v) is not str or not 0 < len(v) <= 256 for v in key)
                    or key[1] not in editions or tuple(key) in seen
                    or not re.fullmatch('window-v1:[0-9a-f]{64}', key[3])
                    or type(entry['source_sha256']) is not str
                    or not re.fullmatch('[0-9a-f]{64}', entry['source_sha256'])
                    or not finite(entry['cosine'])):
                raise ValueError('Invalid, duplicate or foreign candidate window.')
            seen.add(tuple(key))
            scores.append((tuple(key), entry['cosine']))
        eligible = [(key, value) for key, value in sorted(scores, key=lambda x: (-x[1], x[0])) if value >= .25]
        pairs = case['pairs']
        if type(pairs) is not list or len(pairs) != len(eligible):
            raise ValueError('Every eligible source pair must be scored exactly once.')
        for pair, (key, _) in zip(pairs, eligible):
            if (type(pair) is not dict or set(pair) != {'window', 'logit', 'milliseconds'}
                    or pair['window'] != list(key) or not finite(pair['logit'])
                    or not finite(pair['milliseconds']) or pair['milliseconds'] < 0):
                raise ValueError('A BGE pair changed order, scope or score validity.')
        output.append({'ordinal': index + 1, 'language': language, 'positive': bool(relevant),
                       'eligible_windows': len(eligible),
                       'minilm_top': max((v for _, v in eligible), default=None),
                       'bge_top': max((p['logit'] for p in pairs), default=None)})
    validate_rows(output)
    return output


def collect(raw, minilm_directory, reranker_directory):
    fixed_fixture(raw)  # Reject every other corpus before constructing either model.
    identities = source_identity()
    versions = {name: importlib.metadata.version(name) for name in RUNTIME_VERSIONS}
    if versions != RUNTIME_VERSIONS:
        raise ValueError('The pinned native runtime versions differ.')
    source = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
    if source != os.environ.get('EXPECTED_SOURCE'):
        raise ValueError('EXPECTED_SOURCE must identify the exact calibration checkout.')
    instances = []
    class SelectedCollector(DevelopmentCollector):
        def __init__(self, directory):
            super().__init__(directory, reranker_directory)
            instances.append(self)
    started = perf_counter()
    with patch.object(semantic, 'OfflineSemanticRanker', SelectedCollector):
        baseline = evaluate_retrieval.evaluate(raw, minilm_directory, 5)
    if len(instances) != 1:
        raise ValueError('Expected exactly one real calibration model pair.')
    with cascade.verified_bundle(reranker_directory):
        pass
    from benchmark_semantic_cache import peak_rss_bytes, rss_method
    peak = peak_rss_bytes()
    if type(peak) is not int or peak <= 0:
        raise ValueError('Actual process peak RSS was not measured.')
    result = {'schema': 'carr-joint-query-calibration-scores/1',
              'fixture_sha256': CALIBRATION_SHA256, 'source_commit': source,
              'source_sha256': identities, 'versions': versions,
              'profile': PROFILE, 'reranker': cascade.RERANKER,
              'baseline': baseline, 'queries': instances[0].reranker_cases,
              'resources': {'elapsed_seconds': perf_counter() - started,
                            'process_peak_rss_bytes': peak, 'peak_rss_method': rss_method()},
              'python_socket_policy': 'BLOCKED', 'native_egress': 'NOT_MEASURED',
              'qualification': 'NOT_DECIDED', 'independent_cohort': 'NOT_RUN',
              'production_activation': False}
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    for name in ('score', 'select'):
        command = commands.add_parser(name)
        command.add_argument('--fixture', required=True, type=Path)
        command.add_argument('--output', required=True, type=Path)
        if name == 'score':
            command.add_argument('--model-dir', required=True, type=Path)
            command.add_argument('--reranker-dir', required=True, type=Path)
        else:
            command.add_argument('--scores', required=True, type=Path)
    args = parser.parse_args()
    with args.fixture.open('rb') as stream:
        raw = stream.read(1024 * 1024 + 1)
    fixed_fixture(raw)
    if args.command == 'score':
        result = collect(raw, args.model_dir, args.reranker_dir)
    else:
        with args.scores.open('rb') as stream:
            score_raw = stream.read(16 * 1024 * 1024 + 1)
        if not 0 < len(score_raw) <= 16 * 1024 * 1024:
            raise ValueError('Score receipt exceeds its bound.')
        receipt = json.loads(score_raw, object_pairs_hook=evaluate_retrieval.unique_object)
        result = select(features(raw, receipt))
        result.update({'schema': 'carr-joint-query-calibration-selection/1',
                       'fixture_sha256': CALIBRATION_SHA256,
                       'scores_sha256': sha256(score_raw).hexdigest(),
                       'source_commit': receipt['source_commit'],
                       'source_sha256': source_identity(), 'profile': PROFILE})
    with args.output.open('x', encoding='utf-8') as stream:
        json.dump(result, stream, ensure_ascii=False, allow_nan=False, sort_keys=True)
        stream.write('\n')
    if args.command == 'score':
        # Preserve every completed native score before reporting a failed audit.
        features(raw, result)
    summary = {k: result[k] for k in ('schema', 'fixture_sha256', 'source_commit',
                                     'qualification', 'independent_cohort', 'production_activation')}
    if 'selected' in result:
        summary['selected'] = result['selected']
    print(json.dumps(summary, ensure_ascii=False, allow_nan=False))
    if args.command == 'select' and result['selected'] is None:
        raise SystemExit(2)


if __name__ == '__main__':
    main()
