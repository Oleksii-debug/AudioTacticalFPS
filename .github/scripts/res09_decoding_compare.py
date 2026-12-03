#!/usr/bin/env python3
"""Predeclared beam-2/beam-4 experiment; never changes product source or quality verdicts.

Run only on public synthetic fixtures in a loopback-only network namespace.
The current product probe, tokenizer, segmentation, EOS checks and HTTP service
remain unchanged. Only the injected Translator's beam_size differs.
"""
import argparse
import ast
from hashlib import sha1, sha256
from http import client as http_client
import importlib.util
import json
import os
from pathlib import Path
import resource
import signal
import socket
import subprocess
import sys
import time
import traceback

SOURCE = '8f1b3e10468d826575a47f0f221ad9b7c858109f'
TREE = '15fc2596fc9cd5064419f635eb5a0eacce594269'
BEAMS = (2, 4)
PINS = {
    'src/carr_library/assistant/madlad_core.py': '7858ef53320287bd767b1f146a7f1ab4fd1ce036',
    'src/carr_library/assistant/translation_literals.py': 'b3e69fdbc819ee9635e979abe49da454ae74d88e',
    'scripts/res09_madlad_diagnostic.py': '9b2c84bcadb937b6bf02a0a40a8a0ab00204024a',
    'scripts/test_madlad_diagnostic.py': '74118cbec60f9a66a063825874d243dea05e88c5',
    'scripts/res09_local_runtime_probe.py': '48dfc841f65baae52cedc31f51641d00eeddbe2f',
    'scripts/res09_quality_cases.py': '38e65befbed5872258cb8a0da12fa882f98d9a25',
    'src/carr_library/ui/translation_labels.py': 'e18757702e0f6acb691a8cf1ecef71581d1b5b7b',
    'src/carr_library/ui/search_labels.py': 'bc0878618798cf93860fa2d2dd711ad98c558e81',
}
MODEL = {
    'model.bin': (2950208329, '77b9fd9ab97c1259d07089b5f854393dad81bc5fb5647d3f9a5d101c94f40daa'),
    'spiece.model': (4427844, 'ef11ac9a22c7503492f56d48dce53be20e339b63605983e9f27d2cd0e0f3922c'),
    'config.json': (224, '90fb54962455a4e0a0bc7235c0f063d7e46d9c1a1ae003af8059809abd6aeece'),
    'shared_vocabulary.json': (5477099, 'c327551ce3ca6efc7b437e11a267f79979893332dda8a1d146e2c950815193f8'),
    'README.md': (10014, '2eff7bccfc46f4d54591fcc34a0bed496407cfc104df5e5b883b4d5332ee62b0'),
}
LABELS = (
    ('src/carr_library/ui/translation_labels.py', 'UK'),
    ('src/carr_library/ui/search_labels.py', '_UK'),
)
GIB = 1024 ** 3
STARTUP_SECONDS = 180
REQUEST_SECONDS = 600
PROBE_SECONDS = 1800
PORT = 5000


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False) + '\n').encode('utf-8')


def digest(value):
    return sha256(value).hexdigest()


def write(path, value):
    with path.open('xb') as stream:
        stream.write(encoded(value))


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def blob(raw):
    return sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest()


def module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


def verify_source(product):
    def git(*args):
        return subprocess.check_output(['git', '--no-optional-locks', '-C', str(product),
                                        *args], text=True).strip()
    require(git('rev-parse', 'HEAD') == SOURCE, 'Product commit differs from the predeclared source.')
    require(git('rev-parse', 'HEAD^{tree}') == TREE, 'Product repository tree differs.')
    require(not git('status', '--porcelain', '--untracked-files=no'), 'Tracked product source changed.')
    for path, expected in PINS.items():
        require(blob((product / 'carr-library' / path).read_bytes()) == expected, 'Source pin differs: ' + path)


def literal(path, name):
    node = next(item for item in ast.parse(path.read_text(encoding='utf-8')).body
                if isinstance(item, ast.Assign)
                and any(isinstance(target, ast.Name) and target.id == name for target in item.targets))
    return ast.literal_eval(node.value)


def ui_controls(root):
    """First four eligible existing pairs per pinned file, in dictionary order."""
    result = []
    for path, name in LABELS:
        values = literal(root / path, name)
        selected = [(en, uk) for en, uk in values.items()
                    if isinstance(en, str) and isinstance(uk, str)
                    and 40 <= len(en) <= 180 and 20 <= len(uk) <= 240
                    and en.endswith('.') and uk.endswith('.')
                    and en == en.strip() and uk == uk.strip()
                    and not any(char in en + uk for char in '{}&%\r\n')][:4]
        require(len(selected) == 4, 'Incomplete predeclared UI control selection.')
        for en, uk in selected:
            result.append(dict(id='UI%02d' % (len(result) + 1), path=path, blob=PINS[path],
                               en=en, uk=uk, en_sha256=digest(en.encode()), uk_sha256=digest(uk.encode())))
    require(len({row['en'] for row in result}) == 8, 'Duplicate UI controls.')
    return result


def prepare(args):
    verify_source(args.product)
    root = args.product / 'carr-library'
    cases = literal(root / 'scripts/res09_quality_cases.py', 'CASES')
    require(len(cases) == 32 and len({row[0] for row in cases}) == 32, 'Frozen corpus changed.')
    holdout = ui_controls(root)
    require(not {row['en'] for row in holdout}.intersection(row[1] for row in cases),
            'UI control overlaps the existing English corpus.')
    require(not {row['uk'] for row in holdout}.intersection(row[2] for row in cases),
            'UI control overlaps the existing Ukrainian corpus.')
    probe = module(root / 'scripts/res09_local_runtime_probe.py', 'comparison_product_probe')
    # Separate auxiliary cancellation input; the original 80 requests are untouched.
    cancel_text = probe.FIXTURES['en'][1][:4400].rsplit(' ', 1)[0]
    core = module(root / 'src/carr_library/assistant/madlad_core.py', 'comparison_core')
    units = sum(not whitespace for whitespace, _ in core.segments(cancel_text))
    require(units > 2 and len(cancel_text) < core.MAX_SOURCE_CHARS, 'Cancellation input not bounded.')
    for name, (size, expected) in MODEL.items():
        path = args.model / name
        require(path.is_file() and path.stat().st_size == size, 'Model size differs: ' + name)
        with path.open('rb') as stream:
            actual = sha256()
            for block in iter(lambda: stream.read(1024 * 1024), b''):
                actual.update(block)
        require(actual.hexdigest() == expected, 'Model hash differs: ' + name)
    value = dict(schema='res09-decoding-predeclaration/1', source_commit=SOURCE, source_tree=TREE,
                 beams=list(BEAMS), source_blobs=PINS, model_files=MODEL,
                 model_revision='aa32bbdeba7880eff2096ec044cb155a340a9400',
                 original_pairs=32, original_outputs=64, original_wire_requests=80,
                 original_exports=12, ui_control_domain='application UI; not professional book gold',
                 ui_controls=holdout, ui_outputs=16, controls_fixed_before_inference=True,
                 cancellation=dict(source='en', target='uk', text=cancel_text,
                                   sha256=digest(cancel_text.encode()), full_inference_units=units),
                 candidate_changes={'beam_size': [2, 4]}, linguistic_quality='NOT_RUN',
                 product_change='NONE', target_language_review='REQUIRED_FOR_EVERY_OUTPUT')
    write(args.evidence / 'predeclaration.json', value)
    return value


class BeamAdapter:
    """Proxy the unchanged core's one-batch contract; vary exactly beam_size."""
    def __init__(self, model, beam, trace):
        require(beam in BEAMS and type(beam) is int, 'Undeclared beam.')
        self.model, self.beam, self.trace, self.calls = model, beam, trace, 0

    def record(self, value):
        with self.trace.open('ab') as stream:
            stream.write(encoded(value))
            stream.flush()

    def translate_batch(self, sources, **options):
        require(len(sources) == 1 and isinstance(sources[0], list), 'Unexpected product batch.')
        tokens = sources[0]
        expected = dict(beam_size=2, max_input_length=0,
                        max_decoding_length=min(768, max(64, 3 * len(tokens))), return_end_token=True)
        require(options == expected, 'A generation option besides beam_size changed.')
        effective = dict(options, beam_size=self.beam)
        self.calls += 1
        identity, started = self.calls, time.monotonic()
        self.record(dict(event='start', call=identity, monotonic=started, source_tokens=len(tokens),
                         source_tokens_sha256=digest(encoded(tokens)), requested=options, effective=effective))
        try:
            result = self.model.translate_batch(sources, **effective)
        except BaseException as exc:
            self.record(dict(event='error', call=identity, kind=type(exc).__name__,
                             seconds=time.monotonic() - started))
            raise
        self.record(dict(event='returned', call=identity, seconds=time.monotonic() - started,
                         output_tokens_sha256=digest(encoded([row.hypotheses for row in result])),
                         peak_rss_bytes=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024))
        return result


def serve(args):
    verify_source(args.product)
    import ctranslate2
    import sentencepiece
    require(ctranslate2.__version__ == '4.9.1' and sentencepiece.__version__ == '0.2.3',
            'Undeclared translation runtime versions.')
    started = time.monotonic()
    diagnostic = module(args.product / 'carr-library/scripts/res09_madlad_diagnostic.py',
                        'comparison_unchanged_service')
    sp = sentencepiece.SentencePieceProcessor(model_file=str(args.model / 'spiece.model'))
    native = ctranslate2.Translator(str(args.model), device='cpu', compute_type='int8',
                                   intra_threads=4, inter_threads=1)
    adapter = BeamAdapter(native, args.beam, args.evidence / 'inference.jsonl')
    def stop(signum, frame):
        raise SystemExit(0)
    signal.signal(signal.SIGTERM, stop)
    write(args.evidence / 'model-loaded.json',
          dict(source_commit=SOURCE, beam=args.beam, load_seconds=time.monotonic() - started,
               pid=os.getpid(), cpu_count=os.cpu_count(), runtime='CTranslate24.9.1/SentencePiece0.2.3',
               intra_threads=4, inter_threads=1, compute_type='int8'))
    exit_code = 0
    try:
        diagnostic.serve(sp, adapter, PORT)
    except SystemExit as exc:
        exit_code = int(exc.code or 0)
        raise
    except BaseException:
        exit_code = 1
        raise
    finally:
        write(args.evidence / 'server-exit.json',
              dict(exit_code=exit_code, calls=adapter.calls, elapsed_seconds=time.monotonic() - started,
                   peak_rss_bytes=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024))


def http(method, payload=None, *, timeout=REQUEST_SECONDS):
    connection = http_client.HTTPConnection('127.0.0.1', PORT, timeout=timeout)
    try:
        body = None if payload is None else encoded(payload)
        connection.request(method, '/languages' if payload is None else '/translate', body,
                           {} if body is None else {'Content-Type': 'application/json'})
        response = connection.getresponse()
        raw = response.read(1024 * 1024 + 1)
        require(response.status == 200 and len(raw) <= 1024 * 1024, 'Rejected or oversized response.')
        value = json.loads(raw)
        if payload is not None:
            require(set(value) == {'translatedText'} and isinstance(value['translatedText'], str)
                    and bool(value['translatedText'].strip()), 'Invalid translation response.')
        return value, raw
    finally:
        connection.close()


def trace(path):
    if not path.exists():
        return []
    # A writer can be appending the next line during cancellation observation.
    return [json.loads(line) for line in path.read_bytes().splitlines(keepends=True)
            if line.endswith(b'\n')]


def controls(folder, plan):
    results = []
    for row in plan['ui_controls']:
        for source, target in (('en', 'uk'), ('uk', 'en')):
            payload = dict(q=row[source], source=source, target=target, format='text')
            started = time.monotonic()
            value, raw = http('POST', payload)
            identity = row['id'] + '-' + source + '-' + target
            (folder / (identity + '-response.json')).write_bytes(raw)
            result = dict(id=identity, source=row[source], reference=row[target],
                          derivative=value['translatedText'], seconds=time.monotonic() - started,
                          response_sha256=digest(raw), source_blob=row['blob'], source_path=row['path'],
                          target_language_review='NOT_RUN', semantic_review='NOT_RUN')
            results.append(result)
            with (folder / 'ui-control-results.jsonl').open('ab') as stream:
                stream.write(encoded(result))
    require(len(results) == 16, 'Incomplete UI control set.')
    before = len([row for row in trace(folder / 'inference.jsonl') if row['event'] == 'start'])
    log_offset = (folder / 'server.stdout.log').stat().st_size
    payload = dict(q=plan['cancellation']['text'], source='en', target='uk', format='text')
    connection = http_client.HTTPConnection('127.0.0.1', PORT, timeout=REQUEST_SECONDS)
    try:
        connection.request('POST', '/translate', encoded(payload), {'Content-Type': 'application/json'})
        deadline = time.monotonic() + 30
        while len([row for row in trace(folder / 'inference.jsonl') if row['event'] == 'start']) == before:
            require(time.monotonic() < deadline, 'Cancellation did not observe actual inference start.')
            time.sleep(.05)
        cancelled_at = time.monotonic()
        connection.sock.shutdown(socket.SHUT_RDWR)
    finally:
        connection.close()
    http('GET')
    stopped_after = time.monotonic() - cancelled_at
    calls = len([row for row in trace(folder / 'inference.jsonl') if row['event'] == 'start']) - before
    with (folder / 'server.stdout.log').open('rb') as stream:
        stream.seek(log_offset)
        observed = stream.read()
    require(b'Inference cancelled after client disconnect' in observed, 'Actual disconnect was not acknowledged.')
    require(1 <= calls < plan['cancellation']['full_inference_units'], 'Cancellation consumed the full document.')
    require(stopped_after <= REQUEST_SECONDS, 'Cancellation exceeded the unchanged quiet-response allowance.')
    first = plan['ui_controls'][0]
    recovered, _ = http('POST', dict(q=first['en'], source='en', target='uk', format='text'))
    require(recovered['translatedText'] == results[0]['derivative'], 'Recovery changed the same-input result.')
    value = dict(status='MECHANICAL_CONTROLS_COMPLETE', ui_outputs=16,
                 cancellation=dict(actual_disconnect=True, completed_inference_units=calls,
                                   full_inference_units=plan['cancellation']['full_inference_units'],
                                   stop_seconds=stopped_after, recovery_same_input_equal=True),
                 linguistic_quality='NOT_RUN')
    write(folder / 'controls.json', value)
    return value


def run_variant(args, beam, plan):
    folder = args.evidence / ('beam' + str(beam))
    folder.mkdir()
    result = dict(beam=beam, source_commit=SOURCE, execution='FAIL', quality='NOT_RUN')
    started = time.monotonic()
    with (folder / 'server.stdout.log').open('wb') as stdout, (folder / 'server.stderr.log').open('wb') as stderr:
        process = subprocess.Popen([sys.executable, '-I', '-B', '-X', 'utf8', str(Path(__file__).resolve()),
                                    'serve', '--product', str(args.product), '--model', str(args.model),
                                    '--evidence', str(folder), '--beam', str(beam)], stdout=stdout, stderr=stderr)
        try:
            deadline = time.monotonic() + STARTUP_SECONDS
            while not (folder / 'model-loaded.json').exists():
                require(process.poll() is None, 'Model process exited during startup.')
                require(time.monotonic() < deadline, 'Model startup exceeded the existing 180-second allowance.')
                time.sleep(.1)
            # The ready file is written just before HTTP bind; bounded retry only of discovery.
            while True:
                try:
                    http('GET', timeout=2)
                    break
                except (OSError, http_client.HTTPException):
                    require(process.poll() is None and time.monotonic() < deadline, 'Model HTTP startup failed.')
                    time.sleep(.1)
            command = [str(args.client_python), '-B', '-X', 'utf8', 'scripts/res09_local_runtime_probe.py',
                       '--origin', 'http://127.0.0.1:5000', '--model-label',
                       'madlad400-3b-mt-ct2-int8-nextcloud-aa32bbd',
                       '--output', str(folder / 'probe'), '--allow-loopback', '--quality-review']
            with (folder / 'probe.stdout.log').open('wb') as output, (folder / 'probe.stderr.log').open('wb') as errors:
                client = subprocess.Popen(command, cwd=args.product / 'carr-library',
                                          stdout=output, stderr=errors)
                try:
                    result['probe_exit_code'] = client.wait(timeout=PROBE_SECONDS)
                    result['probe_timeout'] = False
                except subprocess.TimeoutExpired:
                    client.kill()
                    result['probe_exit_code'] = client.wait(timeout=30)
                    result['probe_timeout'] = True
                    raise
            require(result['probe_exit_code'] == 0, 'Unchanged full product probe failed.')
            report = read(folder / 'probe/runtime-evidence.json')
            require(report['status'] == 'APPLICATION_PATH_PASS' and len(report['directions']) == 2,
                    'Incomplete original product report.')
            require([row['direction'] for row in report['directions']] == ['en-uk', 'uk-en'],
                    'Original direction order changed.')
            require(all(row['posts'] == 40 and row['quality_review']['cases'] == 32
                        and len(row['files']) == 6 for row in report['directions']),
                    'The original 80 requests, 64 cases or 12 exports changed.')
            result['product_inference_calls'] = len([row for row in trace(folder / 'inference.jsonl')
                                                     if row['event'] == 'start'])
            result['controls'] = controls(folder, plan)
            result['execution'] = 'COMPLETE'
        except Exception as exc:
            result['error'] = dict(type=type(exc).__name__, message=str(exc))
            (folder / 'failure.log').write_text(traceback.format_exc(), encoding='utf-8')
        finally:
            if process.poll() is None:
                process.terminate()
            try:
                result['server_exit_code'] = process.wait(timeout=30)
                result['server_shutdown_timeout'] = False
            except subprocess.TimeoutExpired:
                process.kill()
                result['server_exit_code'] = process.wait(timeout=30)
                result['server_shutdown_timeout'] = True
            if result['server_exit_code'] != 0:
                result['execution'] = 'FAIL'
            if (folder / 'server-exit.json').exists():
                result['server'] = read(folder / 'server-exit.json')
                result['fits_existing_4gib_reservation'] = result['server']['peak_rss_bytes'] <= 4 * GIB
            else:
                result['execution'] = 'FAIL'
                result['server'] = 'MISSING'
            result['elapsed_seconds'] = time.monotonic() - started
            write(folder / 'exit-receipt.json', result)
    return result


def comparison(evidence):
    input_sequences = []
    for beam in BEAMS:
        folder = evidence / ('beam' + str(beam))
        count = read(folder / 'exit-receipt.json')['product_inference_calls']
        starts = [row for row in trace(folder / 'inference.jsonl') if row['event'] == 'start'][:count]
        require(len(starts) == count and count > 80, 'Incomplete product inference trace.')
        input_sequences.append([(row['source_tokens_sha256'], row['requested']) for row in starts])
    require(input_sequences[0] == input_sequences[1], 'Model inputs or non-beam options changed across variants.')
    rows, sections, holdout = [], [], []
    for direction in ('en-uk', 'uk-en'):
        left = read(evidence / 'beam2/probe' / ('quality-review-' + direction + '.json'))['cases']
        right = read(evidence / 'beam4/probe' / ('quality-review-' + direction + '.json'))['cases']
        require(len(left) == len(right) == 32, 'Incomplete case comparison.')
        for baseline, candidate in zip(left, right, strict=True):
            for key in ('id', 'source', 'reference', 'source_sha256', 'checklist'):
                require(baseline[key] == candidate[key], 'Frozen case identity differs: ' + key)
            rows.append(dict(direction=direction, id=baseline['id'], source=baseline['source'],
                             reference=baseline['reference'], checklist=baseline['checklist'],
                             beam2=baseline['derivative'], beam4=candidate['derivative'],
                             changed=baseline['derivative'] != candidate['derivative'],
                             target_language_review='NOT_RUN', semantic_review='NOT_RUN', fluency_review='NOT_RUN'))
        a = read(evidence / 'beam2/probe' / direction / 'structured-translation.json')['documents']
        b = read(evidence / 'beam4/probe' / direction / 'structured-translation.json')['documents']
        for document, (old, new) in enumerate(zip(a, b, strict=True)):
            for index, (x, y) in enumerate(zip(old['sections'], new['sections'], strict=True)):
                require((x['kind'], x['text']) == (y['kind'], y['text']), 'Original exported section changed.')
                sections.append(dict(direction=direction, document=document, section=index,
                                     kind=x['kind'], source=x['text'], beam2=x['translated'], beam4=y['translated'],
                                     target_language_review='NOT_RUN', semantic_review='NOT_RUN'))
    a = trace(evidence / 'beam2/ui-control-results.jsonl')
    b = trace(evidence / 'beam4/ui-control-results.jsonl')
    require(len(a) == len(b) == 16, 'Incomplete UI comparison.')
    for x, y in zip(a, b, strict=True):
        require((x['id'], x['source'], x['reference'], x['source_blob']) ==
                (y['id'], y['source'], y['reference'], y['source_blob']), 'UI identity differs.')
        holdout.append(dict(id=x['id'], source=x['source'], reference=x['reference'],
                            source_blob=x['source_blob'], beam2=x['derivative'], beam4=y['derivative'],
                            target_language_review='NOT_RUN', semantic_review='NOT_RUN'))
    receipts = {beam: read(evidence / ('beam' + str(beam)) / 'exit-receipt.json') for beam in BEAMS}
    probe_seconds = {beam: sum(row['elapsed_seconds'] for row in
                      read(evidence / ('beam' + str(beam)) / 'probe/runtime-evidence.json')['directions'])
                     for beam in BEAMS}
    cancel_seconds = {beam: receipts[beam]['controls']['cancellation']['stop_seconds'] for beam in BEAMS}
    budgets = dict(beam2_probe_seconds=probe_seconds[2], beam4_probe_seconds=probe_seconds[4],
                   beam4_within_three_times_baseline=probe_seconds[4] <= 3 * probe_seconds[2],
                   beam2_peak_rss_bytes=receipts[2]['server']['peak_rss_bytes'],
                   beam4_peak_rss_bytes=receipts[4]['server']['peak_rss_bytes'],
                   beam4_fits_existing_4gib_reservation=receipts[4]['fits_existing_4gib_reservation'],
                   beam2_cancel_seconds=cancel_seconds[2], beam4_cancel_seconds=cancel_seconds[4],
                   beam4_cancel_within_declared_budget=cancel_seconds[4] <= max(10, 3 * cancel_seconds[2]))
    value = dict(schema='res09-decoding-comparison/1', source_commit=SOURCE, quality='NOT_RUN',
                 production_change='NONE', promotion='BLOCKED_PENDING_FULL_BILINGUAL_REVIEW',
                 original_cases=rows, all_exported_sections=sections,
                 ui_domain_control_only=holdout, resource_comparison=budgets)
    write(evidence / 'full-comparison.json', value)


def run(args):
    args.product = args.product.resolve()
    args.model = args.model.resolve()
    args.client_python = args.client_python.absolute()  # Preserve the venv interpreter symlink path.
    args.evidence = args.evidence.resolve()
    args.evidence.mkdir()
    results, complete, error = [], False, None
    try:
        plan = prepare(args)  # Written before either model is loaded.
        for beam in BEAMS:
            results.append(run_variant(args, beam, plan))
        complete = all(row['execution'] == 'COMPLETE' for row in results)
        if complete:
            comparison(args.evidence)
        verify_source(args.product)
    except Exception as exc:
        complete = False
        error = dict(type=type(exc).__name__, message=str(exc))
        (args.evidence / 'experiment-failure.log').write_text(traceback.format_exc(), encoding='utf-8')
    write(args.evidence / 'experiment.json',
          dict(schema='res09-decoding-experiment/1', source_commit=SOURCE, variants=results,
               complete=complete, error=error, linguistic_quality='NOT_RUN', production_change='NONE',
               promotion='BLOCKED_PENDING_FULL_REVIEW', concurrency='one model process at a time'))
    return 0 if complete else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=('run', 'serve'))
    parser.add_argument('--product', type=Path, required=True)
    parser.add_argument('--model', type=Path, required=True)
    parser.add_argument('--evidence', type=Path, required=True)
    parser.add_argument('--client-python', type=Path)
    parser.add_argument('--beam', type=int, choices=BEAMS)
    args = parser.parse_args()
    if args.mode == 'serve':
        require(args.beam is not None, 'A declared beam is required.')
        serve(args)
        return 0
    require(args.client_python is not None, 'The existing product client environment is required.')
    return run(args)


if __name__ == '__main__':
    raise SystemExit(main())
