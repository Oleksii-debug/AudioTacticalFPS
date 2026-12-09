"""One fixed, independently calibrated BGE diagnostic; no threshold options.

This remains a development candidate, not an activated production model. The
separate calibration's predeclared selector retained .95 recall per query
language at negative-pair FPR .30. Its failure modes remain visible. Evaluate the
complete application on unchanged regression inputs before independent quality
acceptance. This command never reads gold labels to decide model admission.
"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from unittest.mock import patch

import evaluate_retrieval_cascade as cascade


CALIBRATION = {
    'fixture_sha256': '78274c387534456dd0c4c2ef6d9e15ac762a92d2ea97f98a0dddbfd4b387526e',
    'protocol_sha256': '9cf02a6a0f85643035d8c0c45b1ca617663cbedc4b029eaa91ee883b81302a02',
    'scorer_sha256': '64bc240b12ff3c602df0d3c4e50d56a798eb83f9dfedc13cd2a7cccc9187750b',
    'scores_sha256': '5bc734f54c6f24a867986ec2902d21c171ac88ac76240749a3ba99b8695d5a4f',
    'selector_sha256': '261fdb4251fb1cd9e6db2cc1a9f7e5a079aaee35d4eec300bf029fbf62222014',
    'selection_sha256': 'ebd11db879e8f90876cfd87bf47da3fecbc04cb3fc1d77882b0d77ed97242702',
    'cascade_sha256': '5751e08ba53845b43cd403dfed072f32b7c3ab545f3683aa418884ff12e1527e',
    'minimum_logit': -4.850573539733887,
    'batch_size': 1,
    'rule': 'recall>=.95 per query language; min FPR; tie highest observed threshold; logit>=threshold',
    'acceptance': 'NOT_DECIDED',
}


def evaluate(raw, minilm_directory, reranker_directory, k=5):
    if sha256(Path(cascade.__file__).read_bytes()).hexdigest() != CALIBRATION['cascade_sha256']:
        raise ValueError('The independently calibrated cascade implementation changed.')
    # This isolated CLI process reuses the exact frozen implementation and
    # original source-verifying evaluator. It is not a concurrent application
    # adapter. Neither the inference engine nor the metric functions are mocked.
    with patch.dict(cascade.PROFILE, {'minimum_logit': CALIBRATION['minimum_logit'],
                                     'batch_size': CALIBRATION['batch_size']}):
        report = cascade.evaluate(raw, minilm_directory, reranker_directory, k)
        # Preserve the actual executed profile before restoring diagnostic defaults.
        report['diagnostic_cascade']['profile'] = dict(cascade.PROFILE)
    report['diagnostic_cascade']['calibration'] = dict(CALIBRATION)
    report['diagnostic_cascade']['calibrated_runner_sha256'] = sha256(Path(__file__).read_bytes()).hexdigest()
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
