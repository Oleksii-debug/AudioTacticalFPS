"""Final query-only diagnostic with the already selected local BGE threshold.

A single complete admitted query/source pair can admit the query. Once admitted,
the original MiniLM .25 ordering and all its eligible source windows are kept.
The model does not filter or verify individual returned passages. Threshold,
weights, token bounds and CPU profile are unchanged from independent calibration.
The previous pair-calibration metrics do not certify this new query-level rule.
There is no production activation, acceptance verdict, new fixture or tuning CLI.
"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from time import monotonic
from unittest.mock import patch

import evaluate_retrieval
import evaluate_retrieval_cascade as pair_cascade
from evaluate_calibrated_retrieval_cascade import CALIBRATION
from carr_library import semantic


MINILM_CLASS = semantic.OfflineSemanticRanker
QUERY_PROFILE = {**pair_cascade.PROFILE,
    'minimum_logit': CALIBRATION['minimum_logit'], 'batch_size': 1,
    'admission': 'whole query: any complete MiniLM-admitted pair meets the fixed logit floor',
    'ordering': 'unchanged MiniLM ordering; every original eligible window is preserved',
    'early_stop': 'first admitted pair; all supplied candidates already validated by MiniLM',
}


class DiagnosticQueryCascade(pair_cascade.DiagnosticCascade):
    def rank(self, query, candidates, *, cancelled=lambda: False, timeout=60.0, cache=None):
        if not callable(cancelled) or type(timeout) not in (int, float) or not 0 < timeout <= 60:
            raise ValueError('Invalid semantic runtime budget.')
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
            if len(bounded) >= 500:
                raise semantic.SemanticCapacityExceeded('Semantic candidate budget exceeded.')
            bounded.append(candidate)
        candidates = tuple(bounded)
        check()
        admitted = MINILM_CLASS.rank(
            self, query, candidates, cancelled=cancelled,
            timeout=min(timeout, max(0.000001, deadline - monotonic())), cache=cache)
        check()
        source = dict(candidates)
        scored = 0
        query_admitted = False
        for key in admitted:
            check()
            document = source[key]
            pair_cascade.verify_pair(self.coverage, self.reranker.model.tokenizer, query, document)
            check()
            values = []
            for value in self.reranker.rerank(query, [document], batch_size=1):
                check()
                if values or type(value) not in (int, float) or not pair_cascade.math.isfinite(value):
                    raise ValueError('Invalid reranker score or result count.')
                values.append(float(value))
            check()
            if len(values) != 1:
                raise ValueError('Reranker result count mismatch.')
            scored += 1
            if values[0] >= QUERY_PROFILE['minimum_logit']:
                query_admitted = True
                break
        check()
        self.reranker_cases.append({
            'minilm_admitted_windows': len(admitted), 'reranker_executed_pairs': scored,
            'query_admitted': query_admitted,
            'returned_minilm_windows': len(admitted) if query_admitted else 0,
        })
        return admitted if query_admitted else []


def evaluate(raw, minilm_directory, reranker_directory, k=5):
    if sha256(Path(pair_cascade.__file__).read_bytes()).hexdigest() != CALIBRATION['cascade_sha256']:
        raise ValueError('The pinned cascade runtime implementation changed.')
    instances = []

    class SelectedCascade(DiagnosticQueryCascade):
        def __init__(self, directory):
            super().__init__(directory, reranker_directory)
            instances.append(self)

    with patch.object(semantic, 'OfflineSemanticRanker', SelectedCascade):
        report = evaluate_retrieval.evaluate(raw, minilm_directory, k)
    if len(instances) != 1:
        raise RuntimeError('Expected exactly one diagnostic query cascade.')
    with pair_cascade.verified_bundle(reranker_directory):
        pass
    report['diagnostic_query_cascade'] = {
        'reranker': pair_cascade.RERANKER, 'profile': QUERY_PROFILE,
        'calibration_provenance': CALIBRATION,
        'script_sha256': sha256(Path(__file__).read_bytes()).hexdigest(),
        'cases': instances[0].reranker_cases,
        'claim': 'Development query-admission diagnostic; production and quality acceptance remain undecided.',
    }
    report['runtime_profile']['diagnostic_query_relevance_cascade'] = True
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--fixture', required=True, type=Path)
    parser.add_argument('--model-dir', required=True, type=Path)
    parser.add_argument('--reranker-dir', required=True, type=Path)
    parser.add_argument('--k', type=int, default=5, choices=(5,))
    args = parser.parse_args()
    with args.fixture.open('rb') as stream:
        raw = stream.read(1024 * 1024 + 1)
    print(json.dumps(evaluate(raw, args.model_dir, args.reranker_dir, args.k),
                     ensure_ascii=False, allow_nan=False))


if __name__ == '__main__':
    main()
