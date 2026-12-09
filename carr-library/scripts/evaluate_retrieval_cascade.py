"""Isolated, pinned MiniLM -> BGE relevance diagnostic using the real application.

This command does not activate a production model or decide release acceptance.
It preserves the original evaluator, fixtures, MiniLM 0.25 admission, source
windows and citation verification. A separate local cross encoder can only
remove/rerank already admitted semantic windows. Its fixed zero-logit boundary
is a diagnostic decision rule, not a calibrated probability or answer check.
Neither model is acquired by this command. Python socket blocking is inherited
from evaluate_retrieval; native egress remains NOT_MEASURED.
"""
import argparse
from contextlib import ExitStack, contextmanager
from hashlib import file_digest, sha256
from itertools import islice
import json
import math
from pathlib import Path
import stat
from time import monotonic
from unittest.mock import patch

import evaluate_retrieval
from carr_library import semantic


RERANKER = {
    'model': 'BAAI/bge-reranker-v2-m3-int8',
    'repo': 'onnx-community/bge-reranker-v2-m3-ONNX',
    'revision': '6f5ff65298512715a1e669753bc754d2bc8f367b',
    'base_repo': 'BAAI/bge-reranker-v2-m3',
    'base_revision': '953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e',
    'license_declaration': 'Apache-2.0',
    'base_model_card_sha256': 'c887aa6dd2598f908bf0582ca7068cc816585c7a1b6a07df305b631ede0cb174',
    'hashes': {
        'README.md': '8540f1da639aec1141c936552f63b6860ba8a30fb99f27878ef80d46ed07e81e',
        'config.json': '122e922dcfed6503c8721e6fe1daf090340c3d95ca7f3aa3a72730b321a51cfd',
        'special_tokens_map.json': '8c785abebea9ae3257b61681b4e6fd8365ceafde980c21970d001e834cf10835',
        'tokenizer.json': '8bf8afbfd11306bd872018c53bfdf2e160a56f8edbcf49933324404791c148d3',
        'tokenizer_config.json': 'b87c8703482b0300d3da30e201519aa641f6a450f5eb5bf1e624afbf70c74d80',
        'onnx/model_int8.onnx': '912fc1215c2dbff6499700534bd8d31253af01573861abbfc43afd1fab6cce5d',
    },
}
PROFILE = {
    'minimum_similarity': 0.25,
    'minimum_logit': 0.0,
    'maximum_pair_tokens': 512,
    'batch_size': 4,
    'threads': 2,
    'provider': 'CPUExecutionProvider',
    'fastembed': '0.9.1',
    'purpose': 'query-passage relevance; not answer or citation verification',
    'production_activation': False,
}


def _directory(path):
    info = path.lstat()
    if (not stat.S_ISDIR(info.st_mode) or stat.S_ISLNK(info.st_mode)
            or getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise ValueError('Reranker directories must be local and unlinked.')


def _inventory(root):
    expected = {name for name in RERANKER['hashes'] if '/' not in name} | {'onnx'}
    _directory(root)
    _directory(root / 'onnx')
    if ({p.name for p in root.iterdir()} != expected
            or {p.name for p in (root / 'onnx').iterdir()} != {'model_int8.onnx'}):
        raise ValueError('Missing or unexpected reranker files.')


@contextmanager
def verified_bundle(directory):
    """Hold authenticated regular files during native initialization, as MiniLM does."""
    from carr_library.audio.jobs import file_identity, verified_reader

    root = Path(directory).absolute()
    if '..' in root.parts:
        raise ValueError('Reranker directory must not contain parent traversal.')
    for path in (*reversed(root.parents), root):
        _directory(path)
    _inventory(root)
    with ExitStack() as readers:
        for name, expected in RERANKER['hashes'].items():
            path = root / name
            info = path.lstat()
            if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                    or getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
                raise ValueError('Reranker files must be regular files without links.')
            stream = readers.enter_context(verified_reader(path, expected_identity=file_identity(info)))
            if file_digest(stream, 'sha256').hexdigest() != expected:
                raise ValueError('Reranker file SHA256 mismatch: ' + name)
        yield root
        _inventory(root)


def verify_pair(coverage, runtime, query, document):
    """Require the entire exact pair; a tokenizer prefix cannot establish relevance."""
    if coverage.truncation is not None or coverage.padding is not None:
        raise ValueError('Untruncated reranker coverage tokenizer required.')
    full = coverage.encode(query, document, add_special_tokens=True)
    if coverage.truncation is not None or coverage.padding is not None:
        raise ValueError('Untruncated reranker coverage tokenizer required.')
    if full.overflowing or not 0 < len(full.ids) <= PROFILE['maximum_pair_tokens']:
        raise semantic.SemanticCapacityExceeded('Reranker pair exceeds complete token budget.')
    if any(type(token) is not int or token < 0 for token in full.ids):
        raise ValueError('Invalid reranker coverage tokens.')
    encoded = runtime.encode(query, document, add_special_tokens=True)
    ids, mask = encoded.ids, encoded.attention_mask
    if (encoded.overflowing or not len(ids) == len(mask) <= PROFILE['maximum_pair_tokens']
            or any(type(token) is not int or token < 0 for token in ids)
            or any(type(active) is not int or active not in (0, 1) for active in mask)):
        raise ValueError('Invalid reranker runtime encoding.')
    active_ids = [token for token, active in zip(ids, mask) if active]
    if active_ids != full.ids:
        raise ValueError('Reranker tokenizer changed or truncated the query or source.')
    start = mask.index(1)
    if mask[start:start + len(active_ids)] != [1] * len(active_ids):
        raise ValueError('Reranker attention mask splits source tokens.')


class DiagnosticCascade(semantic.OfflineSemanticRanker):
    """Actual model inference; never substitutes a mock or broadens source authority."""

    def __init__(self, minilm_directory, reranker_directory):
        super().__init__(minilm_directory)
        from fastembed.rerank.cross_encoder.text_cross_encoder import TextCrossEncoder
        from fastembed.common.preprocessor_utils import load_tokenizer

        with verified_bundle(reranker_directory) as root:
            self.coverage, _ = load_tokenizer(root)
            self.coverage.no_truncation()
            self.coverage.no_padding()
            self.reranker = TextCrossEncoder(
                model_name=RERANKER['model'], specific_model_path=str(root),
                local_files_only=True, providers=[PROFILE['provider']],
                threads=PROFILE['threads'])
            if self.reranker.model.model.get_providers() != [PROFILE['provider']]:
                raise ValueError('Reranker did not select the fixed CPU provider.')
        self.reranker_directory = root
        self.reranker_cases = []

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
        candidates = tuple(islice(candidates, 501))
        check()
        admitted = super().rank(query, candidates, cancelled=cancelled,
                                timeout=min(timeout, max(0.000001, deadline - monotonic())),
                                cache=cache)
        check()
        source = dict(candidates)
        scored = []
        for start in range(0, len(admitted), PROFILE['batch_size']):
            check()
            keys = admitted[start:start + PROFILE['batch_size']]
            documents = [source[key] for key in keys]
            for document in documents:
                check()
                verify_pair(self.coverage, self.reranker.model.tokenizer, query, document)
            check()
            scores = []
            for score in self.reranker.rerank(query, documents, batch_size=PROFILE['batch_size']):
                check()
                if len(scores) >= len(keys) or type(score) not in (int, float) or not math.isfinite(score):
                    raise ValueError('Invalid reranker score or result count.')
                scores.append(float(score))
            check()
            if len(scores) != len(keys):
                raise ValueError('Reranker result count mismatch.')
            scored.extend(zip(keys, scores))
        accepted = [key for key, score in sorted(scored, key=lambda row: (-row[1], row[0]))
                    if score >= PROFILE['minimum_logit']]
        check()
        self.reranker_cases.append({'minilm_admitted_windows': len(admitted),
                                   'reranker_executed_pairs': len(scored),
                                   'reranker_admitted_windows': len(accepted)})
        return accepted


def evaluate(raw, minilm_directory, reranker_directory, k=5):
    """Reuse the unchanged metric/source harness with an explicit diagnostic class."""
    instances = []

    class SelectedCascade(DiagnosticCascade):
        def __init__(self, directory):
            super().__init__(directory, reranker_directory)
            instances.append(self)

    with patch.object(semantic, 'OfflineSemanticRanker', SelectedCascade):
        report = evaluate_retrieval.evaluate(raw, minilm_directory, k)
    if len(instances) != 1:
        raise RuntimeError('Expected exactly one diagnostic cascade.')
    with verified_bundle(reranker_directory):
        pass
    report['diagnostic_cascade'] = {
        'reranker': RERANKER, 'profile': PROFILE,
        'script_sha256': sha256(Path(__file__).read_bytes()).hexdigest(),
        'cases': instances[0].reranker_cases,
        'claim': 'Development diagnostic; production and quality acceptance remain undecided.',
    }
    report['runtime_profile']['diagnostic_relevance_cascade'] = True
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--fixture', required=True, type=Path)
    parser.add_argument('--model-dir', required=True, type=Path)
    parser.add_argument('--reranker-dir', required=True, type=Path)
    parser.add_argument('--k', type=int, default=5, choices=range(1, 21))
    args = parser.parse_args()
    with args.fixture.open('rb') as stream:
        raw = stream.read(1024 * 1024 + 1)
    print(json.dumps(evaluate(raw, args.model_dir, args.reranker_dir, args.k),
                     ensure_ascii=False, allow_nan=False))


if __name__ == '__main__':
    main()
