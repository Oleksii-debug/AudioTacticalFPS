"""Execute one of three frozen historical cases, recording native process peak RSS.

The caller supplies the existing native outbound firewall boundary. This command
does not acquire models or turn a quality metric into an acceptance verdict.
"""
import argparse
from hashlib import sha256
import importlib.metadata
import json
from pathlib import Path
from time import perf_counter

from benchmark_semantic_cache import peak_rss_bytes, rss_method
from evaluate_query_relevance_cascade import evaluate, QUERY_PROFILE
from verify_retrieval_receipt import verify


FIXTURES = {
    'fcec3da96b0c744a10ca81f49f6737b077a4e1567e405037330e5a64c9389217': 'gold',
    '38105e6d93062767fea9efd87e5668a0c7f3055ddb2963bfc1846f6ea791b287': 'morphology-topic',
    '6c00f0189df8bf0365fcfb952b573461800510d72a54b236bef1bf5f95994101': 'frozen-edition-topic',
}
FROZEN_RUNNER_SHA256 = '2508d71bf0225540c3406cab8d5111b2b538171ff026669c28d1324bcfd04419'
RUNTIME_VERSIONS = {'fastembed': '0.9.1', 'onnxruntime': '1.32.0',
                    'tokenizers': '0.23.3', 'numpy': '2.3.5'}


def run(raw, model_directory, reranker_directory):
    fixture_sha256 = sha256(raw).hexdigest()
    if fixture_sha256 not in FIXTURES:
        raise ValueError('This diagnostic permits only the three frozen historical topic fixtures.')
    versions = {name: importlib.metadata.version(name) for name in RUNTIME_VERSIONS}
    if versions != RUNTIME_VERSIONS:
        raise ValueError('The independently calibrated model runtime versions differ.')
    started = perf_counter()
    report = evaluate(raw, model_directory, reranker_directory, 5)
    elapsed = perf_counter() - started
    verify(raw, report)
    diagnostic = report['diagnostic_query_cascade']
    if (report['source_checks'] != 'PASS' or report['versions'] != RUNTIME_VERSIONS
            or diagnostic['profile'] != QUERY_PROFILE
            or diagnostic['script_sha256'] != FROZEN_RUNNER_SHA256):
        raise ValueError('Query cascade source, profile or exact quotation checks differ.')
    peak = peak_rss_bytes()
    if type(peak) is not int or peak <= 0:
        raise ValueError('Native process peak RSS was not measured.')
    report['diagnostic_execution'] = {
        'fixture': FIXTURES[fixture_sha256], 'elapsed_seconds': elapsed,
        'process_peak_rss_bytes': peak, 'peak_rss_method': rss_method(),
        'rss_scope': 'whole current inference process high-water mark, including model load',
        'metric_audit': 'MATCH', 'qualification': 'NOT_DECIDED',
        'qualification_script_sha256': sha256(Path(__file__).read_bytes()).hexdigest(),
        'rss_helper_sha256': sha256((Path(__file__).parent / 'benchmark_semantic_cache.py').read_bytes()).hexdigest(),
    }
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--fixture', required=True, type=Path)
    parser.add_argument('--model-dir', required=True, type=Path)
    parser.add_argument('--reranker-dir', required=True, type=Path)
    args = parser.parse_args()
    with args.fixture.open('rb') as stream:
        raw = stream.read(1024 * 1024 + 1)
    print(json.dumps(run(raw, args.model_dir, args.reranker_dir), ensure_ascii=False, allow_nan=False))


if __name__ == '__main__':
    main()
