"""Frozen 80-pair-calibrated OR admission, preserving every original MiniLM hit.

This is an isolated development diagnostic. The OR rule only admits a query;
it never reranks, filters individual hits, verifies an answer or enables a
production model. Actual normalized cache vectors are observed, including warm
hits, so admission does not depend on which texts happened to need embedding.
"""
from hashlib import sha256
import json
import math
from pathlib import Path
from time import monotonic
from unittest.mock import patch

import evaluate_retrieval
import evaluate_retrieval_cascade as pair_cascade
from carr_library import semantic, semantic_cache


MINILM_CLASS = semantic.OfflineSemanticRanker
MODEL_IDENTITY = semantic_cache.model_identity(semantic.APPROVED_MANIFEST)
QUERY_PROFILE = {
    **pair_cascade.PROFILE,
    'minimum_logit': -3.7381036281585693,
    'query_minimum_cosine': 0.6326559498999541,
    'batch_size': 1,
    'admission': 'any original eligible full pair: BGE >= b OR MiniLM >= m',
    'ordering': 'all original MiniLM .25 eligible windows in unchanged order',
    'early_stop': 'MiniLM cosine witness first; otherwise first passing BGE pair',
    'cosine_source': 'actual normalized vectors observed at cache reads and writes',
}
PROVENANCE = {
    'calibration_source_commit': '364a57ff3c99a4821ac87832e14866ea8298a6fb',
    'calibration_workflow_run': 48326908810,
    'calibration_fixture_sha256': '78274c387534456dd0c4c2ef6d9e15ac762a92d2ea97f98a0dddbfd4b387526e',
    'bge_scores_sha256': '5bc734f54c6f24a867986ec2902d21c171ac88ac76240749a3ba99b8695d5a4f',
    'minilm_scores_sha256': 'a89388f2c3c7b91afc3a7f59b56afdf12da6b06c56bcaef0e21230e942063a01',
    'selection_sha256': 'af15753e1eb1411823e2a2ca84660572763de4ce74dbe03f54606a0e6d3f0212',
    'protocol_sha256': '79aa625036d8224cfa8a542df507a01739cdd109f0f624d3bd0e8535da5a8cbd',
    'whole_query_negative_examples_in_calibration': 0,
}
PINNED_SOURCE = {
    'src/carr_library/semantic.py': '10e42f2f2a41e7365d0109f830a130225178b4b6fae60b7fdeb51200f1c6967a',
    'src/carr_library/semantic_cache.py': '79939044d8d8c35fb127ad89eb077f789918d348c9a6104e16a1540334e38e86',
    'src/carr_library/search/semantic_windows.py': '6c82c8b729cf762f2bdffa6c7486e9b724e7461bdb3fa4b94e7eedc164ce868d',
    'scripts/evaluate_retrieval.py': '8efea9f5e9eab85b9cc46f16fada2296c1fe476f9c2a2f85632c347f3d19c2f3',
    'scripts/evaluate_retrieval_cascade.py': '5751e08ba53845b43cd403dfed072f32b7c3ab545f3683aa418884ff12e1527e',
}


class ObservedCache:
    """Transient tap of exact vectors used by one unchanged rank invocation.

    A missing/foreign cache remains unavailable and receives no operations.
    With no real cache, writes only record the already computed vectors in RAM.
    No embedding vector or cache identity is written to diagnostic evidence.
    """
    model = MODEL_IDENTITY

    def __init__(self, selected):
        self.delegate = selected if selected is not None and selected.model == self.model else None
        self.mode = ('none' if selected is None else
                     'foreign_ignored' if self.delegate is None else 'delegated')
        self.vectors = {}
        self.read_hits = 0
        self.writes = 0

    @property
    def available(self):
        return bool(self.delegate is not None and self.delegate.available)

    def get_many(self, identities):
        values = {} if self.delegate is None else self.delegate.get_many(identities)
        for identity in identities:
            value = values.get(identity)
            if value is not None:
                self.vectors[identity] = tuple(value)
                self.read_hits += 1
        return values

    def put_many(self, values):
        for identity, value in values.items():
            self.vectors[identity] = tuple(value)
            self.writes += 1
        return False if self.delegate is None else self.delegate.put_many(values)

    def vector(self, identity):
        value = self.vectors[identity]
        # Validate but use the original values: never normalize warm vectors again.
        semantic_cache._vector(value)
        return value


class DiagnosticOrQueryCascade(pair_cascade.DiagnosticCascade):
    def rank(self, query, candidates, *, cancelled=lambda: False, timeout=60.0, cache=None):
        if not callable(cancelled) or type(timeout) not in (int, float) or not 0 < timeout <= 60:
            raise ValueError('Invalid semantic runtime budget.')
        if self.minimum_similarity != .25 or getattr(self, 'minimum_prominence', None) is not None:
            raise ValueError('The original MiniLM eligibility profile changed.')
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
        selected = cache if cache is not None else getattr(self, 'cache', None)
        observed = ObservedCache(selected)
        try:
            # LibraryApp supplies exact four-field scope/edition/revision/window keys.
            # The observer also uses those identities when persistence is disabled.
            admitted = MINILM_CLASS.rank(
                self, query, candidates, cancelled=cancelled,
                timeout=min(timeout, max(0.000001, deadline - monotonic())), cache=observed)
            check()
            scored = []
            if candidates:
                query_vector = observed.vector(semantic_cache.content_identity(MODEL_IDENTITY, query))
                for key, text in candidates:
                    check()
                    vector = observed.vector(semantic_cache.content_identity(MODEL_IDENTITY, text, key))
                    score = math.fsum(a * b for a, b in zip(query_vector, vector))
                    if not math.isfinite(score):
                        raise ValueError('Invalid observed MiniLM cosine.')
                    scored.append((key, score))
            ordered = [(key, score) for key, score in sorted(scored, key=lambda pair: (-pair[1], pair[0]))
                       if score >= .25]
            if [key for key, _ in ordered] != admitted:
                raise ValueError('Observed MiniLM scores disagree with the original eligible ordering.')
            check()
            maximum = max((score for _, score in ordered), default=None)
            cosine_witness = maximum is not None and maximum >= QUERY_PROFILE['query_minimum_cosine']
            query_admitted = cosine_witness
            executed = 0
            bge_witness = None
            if not query_admitted:
                source = dict(candidates)
                for key in admitted:
                    check()
                    document = source[key]
                    pair_cascade.verify_pair(self.coverage, self.reranker.model.tokenizer, query, document)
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
                    executed += 1
                    if values[0] >= QUERY_PROFILE['minimum_logit']:
                        query_admitted = True
                        bge_witness = values[0]
                        break
            check()
            self.reranker_cases.append({
                'minilm_admitted_windows': len(admitted), 'minilm_order_audit': 'MATCH',
                'maximum_eligible_cosine': maximum, 'cosine_witness': cosine_witness,
                'reranker_executed_pairs': executed, 'bge_witness_logit': bge_witness,
                'query_admitted': query_admitted,
                'returned_minilm_windows': len(admitted) if query_admitted else 0,
                'observation': {'cache_mode': observed.mode, 'cache_available': observed.available,
                                'read_hits': observed.read_hits, 'normalized_writes': observed.writes},
            })
            return admitted if query_admitted else []
        finally:
            observed.vectors.clear()


def verify_frozen_inputs():
    root = Path(__file__).resolve().parents[1]
    for name, expected in PINNED_SOURCE.items():
        if sha256((root / name).read_bytes()).hexdigest() != expected:
            raise ValueError('The pinned diagnostic source changed: ' + name)
    directory = root / 'docs/evidence/res11-or-query-20261209'
    selected_raw = (directory / 'calibration-v2-selection.json').read_bytes()
    if sha256(selected_raw).hexdigest() != PROVENANCE['selection_sha256']:
        raise ValueError('The frozen calibration selection changed.')
    selected = json.loads(selected_raw)['selected']
    if (selected['bge_threshold'] != QUERY_PROFILE['minimum_logit']
            or selected['minilm_threshold'] != QUERY_PROFILE['query_minimum_cosine']):
        raise ValueError('Query thresholds differ from the frozen calibration selection.')


def evaluate(raw, minilm_directory, reranker_directory, k=5):
    verify_frozen_inputs()
    instances = []

    class SelectedCascade(DiagnosticOrQueryCascade):
        def __init__(self, directory):
            super().__init__(directory, reranker_directory)
            instances.append(self)

    with patch.object(semantic, 'OfflineSemanticRanker', SelectedCascade):
        report = evaluate_retrieval.evaluate(raw, minilm_directory, k)
    if len(instances) != 1:
        raise RuntimeError('Expected exactly one diagnostic OR query cascade.')
    with pair_cascade.verified_bundle(reranker_directory):
        pass
    verify_frozen_inputs()
    report['diagnostic_or_query_cascade'] = {
        'reranker': pair_cascade.RERANKER, 'profile': QUERY_PROFILE,
        'calibration_provenance': PROVENANCE,
        'script_sha256': sha256(Path(__file__).read_bytes()).hexdigest(),
        'pinned_source_sha256': PINNED_SOURCE,
        'cases': instances[0].reranker_cases,
        'claim': 'Three-topic prerequisite diagnostic; no ordinary-profile or full acceptance verdict.',
    }
    report['runtime_profile']['diagnostic_or_query_relevance_cascade'] = True
    return report
