"""Frozen dev24-selected query gate on the five original diagnostic receipts.

This version preserves the old BGE diagnostic and its failure evidence. It does
not select thresholds, accept an independent cohort, or activate production.
The selected MiniLM fallback is disabled: ordinary MiniLM .25 ranks need no
score observer or numeric patch. One complete eligible BGE witness admits the
whole original list, with its source authority and order unchanged.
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
from benchmark_semantic_cache import peak_rss_bytes, rss_method
from verify_retrieval_receipt import same_execution_identity, verify
from carr_library import semantic


ROOT = Path(__file__).resolve().parents[1]
PROFILE_PATH = ROOT / 'docs/evidence/res11-relevance-cascade-20261209/joint-query-calibration/SELECTED_PROFILE.json'
PROFILE_SHA256 = '5d89e968474d5476e5d78cf99e41278bacb994082c92b2e18c77d68645000857'
MINILM_CLASS = semantic.OfflineSemanticRanker


def load_profile():
    raw = PROFILE_PATH.read_bytes()
    if sha256(raw).hexdigest() != PROFILE_SHA256:
        raise ValueError('The frozen development-selected profile changed.')
    return json.loads(raw, object_pairs_hook=evaluate_retrieval.unique_object)


FROZEN = load_profile()
PROFILE = FROZEN['profile']
RUNTIME_VERSIONS = FROZEN['runtime_versions']
FIXTURES = {digest: axis for axis, digest in FROZEN['legacy']['fixtures'].items()}
EXPECTED_RUNTIME = {
    'requested_provider': 'CPUExecutionProvider', 'gpu_qualification': 'NOT_RUN',
    'threads': 2, 'minimum_similarity': .25, 'diagnostic_threshold_override': False,
    'diagnostic_numeric_evidence': False, 'diagnostic_numeric_cutoff': None,
    'minimum_prominence': None, 'diagnostic_selected_query_cascade': True,
}


def source_identity():
    frozen = load_profile()['unchanged_source_sha256']
    for path, digest in frozen.items():
        if sha256((ROOT / path).read_bytes()).hexdigest() != digest:
            raise ValueError('The frozen scoring or legacy-gate source changed: ' + path)
    paths = (*frozen, 'scripts/evaluate_selected_query_cascade.py',
             'scripts/qualify_selected_query_cascade.py',
             str(PROFILE_PATH.relative_to(ROOT)))
    result = {path: sha256((ROOT / path).read_bytes()).hexdigest() for path in paths}
    # Package files have -text attributes. The workflow is outside that scope:
    # bind its committed blob, independent of host checkout newline conversion.
    workflow = '.github/workflows/res11-query-cascade-diagnostic.yml'
    blob = subprocess.check_output(['git', 'show', 'HEAD:' + workflow], cwd=ROOT)
    result['git:' + workflow] = sha256(blob).hexdigest()
    return result


def source_commit():
    value = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
    if not re.fullmatch('[0-9a-f]{40}', value) or value != os.environ.get('EXPECTED_SOURCE'):
        raise ValueError('EXPECTED_SOURCE must identify the exact qualification checkout.')
    return value


def fixed_fixture(raw):
    if type(raw) is not bytes or sha256(raw).hexdigest() not in FIXTURES:
        raise ValueError('Only the five unchanged original fixtures are permitted.')
    return FIXTURES[sha256(raw).hexdigest()]


class SelectedQueryCascade(cascade.DiagnosticCascade):
    def rank(self, query, candidates, *, cancelled=lambda: False, timeout=60.0, cache=None):
        if (not callable(cancelled) or type(timeout) not in (int, float)
                or not 0 < timeout <= 60 or self.minimum_similarity != .25):
            raise ValueError('Invalid semantic runtime budget or original admission floor.')
        deadline = monotonic() + timeout
        latched = False

        def check():
            nonlocal latched
            latched = latched or cancelled() or monotonic() >= deadline
            if latched:
                raise TimeoutError('Semantic search cancelled or timed out.')

        check()
        bounded = []
        for candidate in candidates:
            check()
            if len(bounded) >= PROFILE['maximum_candidates']:
                raise semantic.SemanticCapacityExceeded('Semantic candidate budget exceeded.')
            bounded.append(candidate)
        candidates = tuple(bounded)
        check()
        admitted = MINILM_CLASS.rank(
            self, query, candidates, cancelled=cancelled,
            timeout=min(timeout, max(0.000001, deadline - monotonic())), cache=cache)
        check()
        source = dict(candidates)
        logits = []
        query_admitted = False
        for key in admitted:
            check()
            document = source[key]
            cascade.verify_pair(self.coverage, self.reranker.model.tokenizer, query, document)
            check()
            values = []
            for value in self.reranker.rerank(query, [document], batch_size=1):
                check()
                if values or type(value) not in (int, float) or not math.isfinite(value):
                    raise ValueError('Invalid reranker score or result count.')
                values.append(float(value))
            check()
            if len(values) != 1:
                raise ValueError('Reranker result count mismatch.')
            logits.append(values[0])
            if values[0] >= PROFILE['minimum_logit']:
                query_admitted = True
                break
        check()
        self.reranker_cases.append({
            'minilm_admitted_windows': len(admitted), 'executed_logits': logits,
            'reranker_executed_pairs': len(logits), 'query_admitted': query_admitted,
            'returned_minilm_windows': len(admitted) if query_admitted else 0,
        })
        return admitted if query_admitted else []


def validate_case_decisions(cases, count):
    fields = {'minilm_admitted_windows', 'executed_logits', 'reranker_executed_pairs',
              'query_admitted', 'returned_minilm_windows'}
    if type(cases) is not list or len(cases) != count:
        raise ValueError('Every original query needs a complete admission receipt.')
    for case in cases:
        if type(case) is not dict or set(case) != fields:
            raise ValueError('Invalid query admission receipt.')
        admitted, executed = case['minilm_admitted_windows'], case['reranker_executed_pairs']
        returned, logits, accepted = case['returned_minilm_windows'], case['executed_logits'], case['query_admitted']
        if (any(type(x) is not int for x in (admitted, executed, returned))
                or not 0 <= executed <= admitted <= PROFILE['maximum_candidates']
                or type(accepted) is not bool or type(logits) is not list or len(logits) != executed
                or any(type(x) not in (int, float) or not math.isfinite(x) for x in logits)):
            raise ValueError('Invalid complete-pair count or score.')
        witnesses = [x >= PROFILE['minimum_logit'] for x in logits]
        if (accepted != any(witnesses) or returned != (admitted if accepted else 0)
                or (accepted and (not witnesses[-1] or any(witnesses[:-1])))
                or (not accepted and executed != admitted)):
            raise ValueError('Query decision differs from the frozen threshold or early stop.')


def validate_report(raw, report, *, commit, identities):
    axis = fixed_fixture(raw)
    verify(raw, report)
    diagnostic = report.get('diagnostic_selected_query_cascade', {})
    checks = (
        (report.get('model'), FROZEN['minilm']),
        (report.get('model_identity'), FROZEN['minilm_identity']),
        (report.get('harness_sha256'), FROZEN['harness_sha256']),
        (report.get('module_sha256'), FROZEN['runtime_module_sha256']),
        (report.get('versions'), RUNTIME_VERSIONS),
        (report.get('runtime_profile'), EXPECTED_RUNTIME),
        (report.get('executed_modes'), ['thematic', 'semantic']),
        (report.get('k'), 5), (report.get('ranking', 'diverse'), 'diverse'),
        (diagnostic.get('profile'), PROFILE), (diagnostic.get('reranker'), FROZEN['reranker']),
        (diagnostic.get('profile_sha256'), PROFILE_SHA256),
        (diagnostic.get('development'), FROZEN['development']),
        (diagnostic.get('source_commit'), commit), (diagnostic.get('source_sha256'), identities),
        (diagnostic.get('fixture'), axis), (diagnostic.get('production_activation'), False),
    )
    if (any(not same_execution_identity(actual, expected) for actual, expected in checks)
            or report.get('semantic_status') != 'EXECUTED'
            or report.get('source_checks') != 'PASS' or report.get('executed_source_checks') != 'PASS'
            or report.get('source_evidence', {}).get('semantic', {}).get('status') != 'PASS'
            or report.get('python_socket_policy') != 'BLOCKED'
            or report.get('native_egress') != 'NOT_MEASURED'):
        raise ValueError('Selected query source, model, profile or exact source checks differ.')
    validate_case_decisions(diagnostic.get('cases'), len(report['modes']['semantic']['cases']))


def run(raw, model_directory, reranker_directory):
    axis = fixed_fixture(raw)
    identities, commit = source_identity(), source_commit()
    versions = {name: importlib.metadata.version(name) for name in RUNTIME_VERSIONS}
    if not same_execution_identity(versions, RUNTIME_VERSIONS):
        raise ValueError('The development-selected model runtime versions differ.')
    if (not same_execution_identity(cascade.RERANKER, FROZEN['reranker'])
            or PROFILE['minimum_fallback_similarity'] is not None):
        raise ValueError('Only the frozen BGE-only selection is executable here.')
    instances = []

    class DiagnosticFactory(SelectedQueryCascade):
        def __init__(self, directory):
            super().__init__(directory, reranker_directory)
            instances.append(self)

    started = perf_counter()
    with patch.object(semantic, 'OfflineSemanticRanker', DiagnosticFactory):
        report = evaluate_retrieval.evaluate(raw, model_directory, 5)
    elapsed = perf_counter() - started
    if len(instances) != 1:
        raise RuntimeError('Expected exactly one selected diagnostic query cascade.')
    with cascade.verified_bundle(reranker_directory):
        pass
    if source_identity() != identities or source_commit() != commit:
        raise ValueError('The qualification source changed during inference.')
    report['runtime_profile']['diagnostic_selected_query_cascade'] = True
    report['diagnostic_selected_query_cascade'] = {
        'profile': PROFILE, 'profile_sha256': PROFILE_SHA256, 'reranker': FROZEN['reranker'],
        'development': FROZEN['development'], 'source_commit': commit, 'source_sha256': identities,
        'fixture': axis, 'cases': instances[0].reranker_cases, 'production_activation': False,
        'claim': 'Frozen diagnostic candidate; original legacy prerequisite and product acceptance are distinct.',
    }
    validate_report(raw, report, commit=commit, identities=identities)
    peak = peak_rss_bytes()
    if type(peak) is not int or peak <= 0:
        raise ValueError('Native process peak RSS was not measured.')
    report['diagnostic_execution'] = {
        'elapsed_seconds': elapsed, 'process_peak_rss_bytes': peak, 'peak_rss_method': rss_method(),
        'rss_scope': 'whole current inference process high-water mark, including model load',
        'metric_audit': 'MATCH', 'qualification': 'NOT_DECIDED', 'independent_cohort': 'NOT_RUN',
        'production_activation': False,
    }
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--fixture', required=True, type=Path)
    parser.add_argument('--model-dir', required=True, type=Path)
    parser.add_argument('--reranker-dir', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    with args.fixture.open('rb') as stream:
        raw = stream.read(1024 * 1024 + 1)
    report = run(raw, args.model_dir, args.reranker_dir)
    with args.output.open('x', encoding='utf-8') as stream:
        json.dump(report, stream, ensure_ascii=False, allow_nan=False, sort_keys=True)
        stream.write('\n')
    print(json.dumps({'fixture_sha256': report['fixture_sha256'],
                      'profile_sha256': PROFILE_SHA256, 'metric_audit': 'MATCH',
                      'qualification': 'NOT_DECIDED', 'independent_cohort': 'NOT_RUN',
                      'production_activation': False}, sort_keys=True))


if __name__ == '__main__':
    main()
