"""Score independently frozen calibration pairs with the pinned local BGE model.

No threshold selection or release verdict occurs here. The label is reporting
data and is never passed to inference. Single-pair batches keep dynamic INT8
scores independent of the order and padding of other pairs. Raw logits are
not probabilities. This source diagnostic cannot acquire or activate a model.
"""
import argparse
from hashlib import sha256
import importlib.metadata
import json
import math
from pathlib import Path
import re
from time import perf_counter
from unittest.mock import patch

import evaluate_retrieval
from evaluate_retrieval_cascade import PROFILE, RERANKER, verified_bundle, verify_pair


SCORING_PROFILE = {**PROFILE, 'batch_size': 1}
SCORING_PROFILE.pop('minimum_logit')


def load_pairs(raw):
    if type(raw) is not bytes or not 0 < len(raw) <= 1024 * 1024:
        raise ValueError('Calibration input must be immutable bytes within 1 MiB.')
    data = json.loads(raw, object_pairs_hook=evaluate_retrieval.unique_object)
    if (type(data) is not dict or set(data) != {'schema', 'pairs'}
            or data['schema'] != 'carr-relevance-calibration/1'
            or type(data['pairs']) is not list or not 1 <= len(data['pairs']) <= 200):
        raise ValueError('Invalid calibration pair schema.')
    pairs, identities, texts = [], set(), set()
    for pair in data['pairs']:
        if (type(pair) is not dict or set(pair) != {'id', 'query', 'document',
                'query_language', 'document_language', 'relevant'}
                or type(pair['id']) is not str or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', pair['id'])
                or pair['id'] in identities
                or not evaluate_retrieval.valid_text(pair['query'], 256)
                or not evaluate_retrieval.valid_text(pair['document'], 1000)
                or pair['query_language'] not in ('uk', 'en')
                or pair['document_language'] not in ('uk', 'en')
                or type(pair['relevant']) is not bool):
            raise ValueError('Invalid or duplicate calibration pair.')
        key = pair['query'], pair['document']
        if key in texts:
            raise ValueError('Duplicate calibration pair text.')
        identities.add(pair['id'])
        texts.add(key)
        pairs.append(pair)
    return pairs


def score(raw, directory):
    pairs = load_pairs(raw)
    if importlib.metadata.version('fastembed') != SCORING_PROFILE['fastembed']:
        raise ValueError('Calibration requires the pinned FastEmbed runtime.')
    from carr_library.offline_policy import disable_native_telemetry
    disable_native_telemetry()
    from fastembed.rerank.cross_encoder.text_cross_encoder import TextCrossEncoder
    from fastembed.common.preprocessor_utils import load_tokenizer

    blocked = AssertionError('Network is forbidden during calibration inference.')
    with patch('socket.socket.connect', side_effect=blocked), \
            patch('socket.socket.connect_ex', side_effect=blocked), \
            patch('socket.create_connection', side_effect=blocked), \
            patch('socket.getaddrinfo', side_effect=blocked):
        with verified_bundle(directory) as root:
            coverage, _ = load_tokenizer(root)
            coverage.no_truncation()
            coverage.no_padding()
            encoder = TextCrossEncoder(
                model_name=RERANKER['model'], specific_model_path=str(root),
                local_files_only=True, providers=[SCORING_PROFILE['provider']],
                threads=SCORING_PROFILE['threads'])
            if encoder.model.model.get_providers() != [SCORING_PROFILE['provider']]:
                raise ValueError('Calibration did not select the fixed CPU provider.')
        rows = []
        for pair in pairs:
            verify_pair(coverage, encoder.model.tokenizer, pair['query'], pair['document'])
            started = perf_counter()
            logits = list(encoder.rerank(pair['query'], [pair['document']], batch_size=1))
            elapsed = (perf_counter() - started) * 1000
            if len(logits) != 1 or type(logits[0]) not in (int, float) or not math.isfinite(logits[0]):
                raise ValueError('Invalid calibration score or count.')
            rows.append({key: pair[key] for key in ('id', 'query_language', 'document_language', 'relevant')}
                        | {'logit': float(logits[0]), 'milliseconds': elapsed})
        with verified_bundle(directory):
            pass
    return {'schema': 'carr-relevance-calibration-scores/1',
            'fixture_sha256': sha256(raw).hexdigest(),
            'script_sha256': sha256(Path(__file__).read_bytes()).hexdigest(),
            'cascade_script_sha256': sha256((Path(__file__).parent / 'evaluate_retrieval_cascade.py').read_bytes()).hexdigest(),
            'reranker': RERANKER, 'profile': SCORING_PROFILE, 'pairs': rows,
            'versions': {name: importlib.metadata.version(name) for name in
                         ('fastembed', 'onnxruntime', 'tokenizers', 'numpy')},
            'python_socket_policy': 'BLOCKED', 'native_egress': 'NOT_MEASURED',
            'qualification': 'NOT_DECIDED'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--fixture', required=True, type=Path)
    parser.add_argument('--reranker-dir', required=True, type=Path)
    args = parser.parse_args()
    with args.fixture.open('rb') as stream:
        raw = stream.read(1024 * 1024 + 1)
    print(json.dumps(score(raw, args.reranker_dir), ensure_ascii=False, allow_nan=False))


if __name__ == '__main__':
    main()
