"""One actual, frozen OR-query topic case; source and resource receipts only."""
import argparse
from hashlib import sha256
import importlib.metadata
import json
from pathlib import Path
import subprocess
from time import perf_counter

from benchmark_semantic_cache import peak_rss_bytes, rss_method
from evaluate_or_query_cascade import evaluate, QUERY_PROFILE, PROVENANCE, verify_frozen_inputs
from qualify_query_cascade_case import FIXTURES, RUNTIME_VERSIONS
from verify_retrieval_receipt import verify


FROZEN_RUNNER_SHA256 = '49d60a82578e095a786ad929a160008bc4d1c7a3e8a3eb02ba673e470c82f794'


def run(raw, model_directory, reranker_directory):
    fixture_sha256 = sha256(raw).hexdigest()
    if fixture_sha256 not in FIXTURES:
        raise ValueError('This diagnostic permits only the three frozen historical topic fixtures.')
    versions = {name: importlib.metadata.version(name) for name in RUNTIME_VERSIONS}
    if versions != RUNTIME_VERSIONS:
        raise ValueError('The independently calibrated model runtime versions differ.')
    runner = Path(__file__).with_name('evaluate_or_query_cascade.py')
    if sha256(runner.read_bytes()).hexdigest() != FROZEN_RUNNER_SHA256:
        raise ValueError('The frozen OR query runtime changed.')
    verify_frozen_inputs()
    source = subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True).strip()
    tree = subprocess.check_output(['git', 'rev-parse', 'HEAD^{tree}'], text=True).strip()
    started = perf_counter()
    report = evaluate(raw, model_directory, reranker_directory, 5)
    elapsed = perf_counter() - started
    verify(raw, report)
    diagnostic = report['diagnostic_or_query_cascade']
    if (report['source_checks'] != 'PASS' or report['versions'] != RUNTIME_VERSIONS
            or diagnostic['profile'] != QUERY_PROFILE
            or diagnostic['calibration_provenance'] != PROVENANCE
            or diagnostic['script_sha256'] != FROZEN_RUNNER_SHA256
            or len(diagnostic['cases']) != len(report['modes']['semantic']['cases'])
            or any(row['minilm_order_audit'] != 'MATCH' for row in diagnostic['cases'])):
        raise ValueError('OR query source, profile, ordering or quotation checks differ.')
    if source != subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True).strip():
        raise ValueError('Source commit changed during the diagnostic.')
    if {name: importlib.metadata.version(name) for name in RUNTIME_VERSIONS} != RUNTIME_VERSIONS:
        raise ValueError('The independently calibrated model runtime versions differ.')
    peak = peak_rss_bytes()
    if type(peak) is not int or peak <= 0:
        raise ValueError('Native process peak RSS was not measured.')
    report['diagnostic_execution'] = {
        'source_commit': source, 'source_tree': tree,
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
