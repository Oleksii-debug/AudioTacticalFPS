"""One actual MiniLM scoring pass for fixed v2 pair calibration; no selection."""
import argparse
from hashlib import sha256
import importlib.metadata
import json
import math
from pathlib import Path
import subprocess
import sys
from time import perf_counter
from unittest.mock import patch

from carr_library import semantic
from carr_library.search import semantic_windows
from benchmark_semantic_cache import peak_rss_bytes, rss_method

FIXTURE = '78274c387534456dd0c4c2ef6d9e15ac762a92d2ea97f98a0dddbfd4b387526e'
VERSIONS = {'fastembed': '0.9.1', 'onnxruntime': '1.32.0', 'tokenizers': '0.23.3', 'numpy': '2.3.5'}
MODULES = {'semantic': '10e42f2f2a41e7365d0109f830a130225178b4b6fae60b7fdeb51200f1c6967a',
           'semantic_windows': '6c82c8b729cf762f2bdffa6c7486e9b724e7461bdb3fa4b94e7eedc164ce868d'}
PROFILE = {'provider': 'CPUExecutionProvider', 'threads': 2, 'embedding_batch_size': 16,
           'texts_per_rank_call': 2, 'cache': 'cold_disabled', 'token_limit': 128,
           'original_window_cutoff': 0.25, 'full_pair_span': 'one complete unchanged source window',
           'score': 'production _unit and math.fsum cosine', 'overall_timeout_seconds': 180}


class RecordingEngine:
    """Record real engine output without changing inputs, values or rank logic."""
    def __init__(self, engine):
        self.delegate = engine
        self.model = engine.model
        self.expected = None
        self.recorded = []

    def embed(self, texts, *, batch_size):
        if list(texts) != self.expected or batch_size != 16 or self.recorded:
            raise ValueError('Production embedding call differs from the frozen two-text profile.')
        for value in self.delegate.embed(texts, batch_size=batch_size):
            self.recorded.append(tuple(float(v) for v in value))
            yield value


def score(raw, directory, manifest):
    if sha256(raw).hexdigest() != FIXTURE:
        raise ValueError('Only the unchanged independent calibration corpus is allowed.')
    pairs = json.loads(raw)['pairs']
    if len(pairs) != 80 or len({p['id'] for p in pairs}) != 80:
        raise ValueError('Calibration pair count or identity mismatch.')
    versions = {name: importlib.metadata.version(name) for name in VERSIONS}
    if versions != VERSIONS:
        raise ValueError('Pinned runtime versions differ.')
    for name, module in (('semantic', semantic), ('semantic_windows', semantic_windows)):
        if sha256(Path(module.__file__).read_bytes()).hexdigest() != MODULES[name]:
            raise ValueError('Production scoring/window source differs: ' + name)
    source = subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True).strip()
    source_tree = subprocess.check_output(['git', 'rev-parse', 'HEAD^{tree}'], text=True).strip()
    started = perf_counter()
    deadline = started + PROFILE['overall_timeout_seconds']

    def check():
        if perf_counter() >= deadline:
            raise TimeoutError('The single calibration run exceeded its declared total budget.')

    blocked = AssertionError('Network is forbidden during MiniLM calibration inference.')
    with patch('socket.socket.connect', side_effect=blocked), \
            patch('socket.socket.connect_ex', side_effect=blocked), \
            patch('socket.create_connection', side_effect=blocked), \
            patch('socket.getaddrinfo', side_effect=blocked):
        ranker = semantic.OfflineSemanticRanker(directory, manifest)
        load_ms = (perf_counter() - started) * 1000
        if ranker.engine.model.model.get_providers() != ['CPUExecutionProvider']:
            raise ValueError('The actual MiniLM session did not select the fixed CPU provider.')
        recorder = RecordingEngine(ranker.engine)
        ranker.engine = recorder
        results = []
        for pair in pairs:
            check()
            query, document = pair['query'], pair['document']
            spans = semantic_windows.source_windows(ranker.tokenizer, document, check=check)
            query_tokens, _ = semantic_windows._encoding(ranker.tokenizer, query)
            document_tokens, _ = semantic_windows._encoding(ranker.tokenizer, document)
            if spans != ((0, len(document)),) or query_tokens > 128 or document_tokens > 128:
                raise ValueError('Cached BGE full pair does not match one complete MiniLM source window.')
            recorder.expected = [query, document]
            recorder.recorded = []
            before = perf_counter()
            admitted = ranker.rank(query, ((pair['id'], document),), cache=None,
                                  timeout=min(60.0, max(0.000001, deadline - perf_counter())))
            elapsed_ms = (perf_counter() - before) * 1000
            check()
            if len(recorder.recorded) != 2 or ranker.minimum_similarity != .25 or ranker.cache is not None:
                raise ValueError('Frozen cold scoring execution differs.')
            qvec, dvec = (semantic._unit(value) for value in recorder.recorded)
            cosine = math.fsum(a * b for a, b in zip(qvec, dvec))
            if not math.isfinite(cosine) or not -1.000000000001 <= cosine <= 1.000000000001:
                raise ValueError('Invalid native cosine.')
            expected = [pair['id']] if cosine >= .25 else []
            if admitted != expected:
                raise ValueError('Recorded cosine differs from actual production admission.')
            results.append({key: pair[key] for key in ('id', 'query_language', 'document_language', 'relevant')} |
                           {'cosine': cosine, 'milliseconds': elapsed_ms, 'query_tokens': query_tokens,
                            'document_tokens': document_tokens, 'source_start': 0, 'source_end': len(document),
                            'original_minilm_admitted': bool(admitted)})
        semantic.verify_model_bundle(directory, manifest)
        check()
    return {'schema': 'carr-query-admission-calibration-minilm/2', 'fixture_sha256': FIXTURE,
            'source_commit': source, 'source_tree': source_tree, 'module_sha256': MODULES,
            'scorer_sha256': sha256(Path(__file__).read_bytes()).hexdigest(),
            'model': semantic.APPROVED_MANIFEST, 'profile': PROFILE, 'versions': versions,
            'model_load_ms': load_ms, 'elapsed_seconds': perf_counter() - started,
            'process_peak_rss_bytes': peak_rss_bytes(), 'peak_rss_method': rss_method(),
            'python_socket_policy': 'BLOCKED', 'native_egress': 'NOT_MEASURED',
            'production_activation': False, 'quality_qualification': 'NOT_DECIDED', 'pairs': results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--fixture', required=True, type=Path)
    parser.add_argument('--model-dir', required=True, type=Path)
    parser.add_argument('--model-manifest', required=True, type=Path)
    args = parser.parse_args()
    print('Starting the single frozen MiniLM-only calibration scoring pass.', file=sys.stderr, flush=True)
    raw = args.fixture.read_bytes()
    print(json.dumps(score(raw, args.model_dir, args.model_manifest), ensure_ascii=False, allow_nan=False))


if __name__ == '__main__':
    main()
