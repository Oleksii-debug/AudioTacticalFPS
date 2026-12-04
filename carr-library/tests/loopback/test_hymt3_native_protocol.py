"""Explicit numeric-loopback fixtures; no real model or language-quality verdict."""
from contextlib import contextmanager, redirect_stdout
from copy import deepcopy
from http.server import BaseHTTPRequestHandler, HTTPServer
import io
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic, sleep
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))
import res09_hymt3_runtime_probe as subject
import res09_hymt3_protocol as wire
import qualify_res09_hymt3_source as owner

META = {'vocabulary_size': 128167, 'control_ids': dict(wire.CONTROL_IDS),
        'raw_special_token_ids': list(range(127957, 128166)),
        'named_runtime_tokens': {**wire.CONTROL_IDS, '<|endoftext|>': 127957, '<|extra_5|>': 127967}}
# Deliberately synthetic ordinary token90/91; no claim to tokenize any sentence.
IDS = [127958, 90, 91, 127962]


class FixtureHandler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        raw = self.rfile.read(int(self.headers['Content-Length']))
        body = wire.decode(raw)
        self.server.records.append((self.path, raw, body))
        if self.server.mode in ('delayed-headers', 'delayed-body', 'partial-body'):
            # Each individual pause is shorter than the injected two-second
            # budget; their sum exceeds it. No indefinite server/child or crash.
            try:
                if self.server.mode == 'delayed-headers':
                    self.connection.sendall(b'HTTP/1.0 200 OK\r\n')
                    sleep(1.5)
                    self.connection.sendall(b'Content-Length: 2\r\n')
                    sleep(1.5)
                    self.connection.sendall(b'\r\n{}')
                elif self.server.mode == 'delayed-body':
                    sleep(1.5)
                    self.connection.sendall(b'HTTP/1.0 200 OK\r\nContent-Length: 2\r\n\r\n')
                    sleep(1.5)
                    self.connection.sendall(b'{}')
                else:
                    self.connection.sendall(b'HTTP/1.0 200 OK\r\nContent-Length: 4\r\n\r\nx')
                    sleep(1.5)
                    self.connection.sendall(b'y')
                    sleep(1.5)
                    self.connection.sendall(b'{}')
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                # The owned client is expected to close at its absolute limit.
                pass
            return
        if self.server.mode == 'redirect':
            self.send_response(302)
            self.send_header('Location', 'https://example.invalid/must-not-be-contacted')
            self.end_headers()
            return
        if self.path == '/tokenize':
            if body['add_special'] is not False or body['parse_special'] is not True:
                raise AssertionError('The caller changed native tokenization controls.')
            self.server.current_prompt = body['content']
            if self.server.current_prompt not in self.server.source_bindings:
                raise AssertionError('The fixture received an undeclared rendered source.')
            self.server.current_source = self.server.source_bindings[self.server.current_prompt]
            ids = list(IDS)
            if self.server.mode == 'duplicate-bos':
                ids.insert(0, 127958)
            if self.server.mode == 'interior-eos':
                ids[1] = 127967
            if self.server.mode == 'interior-extra':
                ids[1] = 128166
            value = {'tokens': ids}
        elif self.path == '/completion':
            if body != wire.request(IDS, META, recipe=self.server.recipe):
                raise AssertionError('The actual completion request changed its selected recipe.')
            identifiers = list(wire.identifiers(self.server.current_source).elements())
            output = 'Synthetic fixture output. ' + ' '.join(identifiers)
            if self.server.mode == 'wrong-id':
                output = 'Synthetic fixture lost the identifier.'
            elif self.server.mode == 'leaked-control-id':
                output += ' extra_0'
            settings = dict(wire.sampling_for(self.server.recipe),
                max_tokens=wire.MAX_OUTPUT_TOKENS, ignore_eos=False, stream=False, stop=[],
                mirostat=0, samplers=['penalties', 'dry', 'top_n_sigma', 'top_k', 'typ_p',
                    'top_p', 'min_p', 'xtc', 'temperature'],
                dynatemp_range=0.0, dynatemp_exponent=1.0, top_n_sigma=-1.0,
                xtc_probability=0.0, typical_p=1.0, dry_multiplier=0.0)
            value = {'index': 0, 'content': output, 'model': wire.FAMILY,
                     'prompt': self.server.current_prompt, 'stop': True, 'stop_type': 'eos',
                     'stopping_word': '', 'truncated': False, 'tokens_evaluated': len(IDS),
                     'tokens_predicted': 10, 'generation_settings': settings,
                     'timings': {'prompt_n': len(IDS), 'prompt_ms': 1.0,
                         'prompt_per_token_ms': 0.25, 'prompt_per_second': 4000.0,
                         'predicted_n': 10, 'predicted_ms': 1.0,
                         'predicted_per_token_ms': 0.1, 'predicted_per_second': 10000.0}}
        else:
            raise AssertionError('The actual probe issued an unexpected route.')
        payload = b'' if self.server.mode == 'empty' else wire.encode(value)
        if self.server.mode == 'oversized' and self.path == '/completion':
            payload = b'x' * (wire.MAX_RESPONSE + 1)
        if self.server.mode == 'malformed' and self.path == '/completion':
            payload = b'{"original incomplete json":'
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


@contextmanager
def server(mode='ordinary', *, recipe=wire.BASELINE_RECIPE):
    wire.sampling_for(recipe)
    # Bind the actual rendered request to its explicit original source. Prompt
    # instructions and wrapper markers must not supply synthetic identifiers.
    source_bindings = {
        wire.prompt(row['source'], row['source_language'], row['target_language']): row['source']
        for row in subject.inventory(ROOT / 'scripts')
    }
    source_bindings[wire.prompt('public', 'en', 'uk')] = 'public'
    native = HTTPServer(('127.0.0.1', 0), FixtureHandler)
    native.mode, native.records, native.recipe = mode, [], recipe
    native.source_bindings = source_bindings
    thread = Thread(target=native.serve_forever, kwargs={'poll_interval': .01}, daemon=True)
    started = False
    try:
        thread.start()
        started = True
        yield native, 'http://127.0.0.1:' + str(native.server_address[1])
    finally:
        if started:
            native.shutdown()
            thread.join(5)
        native.server_close()
        if started and thread.is_alive():
            raise AssertionError('The test-owned loopback server did not settle.')


class HyMT3LoopbackContracts(unittest.TestCase):
    def test_real_http_all_96_cases_keep_raw_requests_outputs_and_no_references(self):
        rows = subject.inventory(ROOT / 'scripts')
        with TemporaryDirectory() as temporary, server() as (native, origin):
            folder = Path(temporary).resolve()
            output = io.StringIO()
            results = []
            with redirect_stdout(output):
                for row in rows:
                    result = subject.one_case(row, folder / (row['direction'] + '-' + row['id']),
                        META, lambda destination: subject.Exchange(origin, destination))
                    results.append(result)
            self.assertEqual(len(results), 96)
            self.assertTrue(all(row['response_admitted'] for row in results))
            self.assertEqual(len(native.records), 192)
            tokenizations = [row for row in native.records if row[0] == '/tokenize']
            completions = [row for row in native.records if row[0] == '/completion']
            for row, (_, raw, body), (_, token_raw, token_body), result in zip(
                    rows, completions, tokenizations, results, strict=True):
                self.assertEqual(body, wire.request(IDS, META))
                self.assertEqual(token_body, wire.tokenize_request(
                    row['source'], row['source_language'], row['target_language']))
                self.assertEqual(token_raw, wire.encode(token_body))
                self.assertEqual(raw, wire.encode(body))
                self.assertNotIn(row['reference'], token_body['content'])
                self.assertNotIn(row['checklist'], token_body['content'])
                self.assertEqual(result['source'], row['source'])
                self.assertEqual(result['reference'], row['reference'])
                self.assertEqual(result['quality_acceptance'], 'NOT_ACCEPTED')
                case = folder / (row['direction'] + '-' + row['id'])
                self.assertEqual((case / 'completion.request.json').read_bytes(), raw)
                self.assertEqual((case / 'source.txt').read_bytes(), row['source'].encode('utf-8'))
                self.assertEqual(result['derivative_sha256'], wire.digest((case / 'output.txt').read_bytes()))
                exchange = json.loads((case / 'completion.exchange.json').read_bytes())
                self.assertIs(exchange['response_complete'], True)
            frames = [json.loads(line.split(' ', 1)[1]) for line in output.getvalue().splitlines()]
            self.assertEqual(frames, results)

    def test_identifier_refusal_retains_original_response_and_next_case(self):
        rows = subject.inventory(ROOT / 'scripts')
        selected = next(row for row in rows if row['id'] == 'T007' and row['direction'] == 'en-uk')
        with TemporaryDirectory() as temporary, server('wrong-id') as (native, origin), redirect_stdout(io.StringIO()):
            folder = Path(temporary).resolve()
            result = subject.one_case(selected, folder / 'bad', META,
                                      lambda destination: subject.Exchange(origin, destination))
            self.assertIs(result['response_admitted'], False)
            self.assertEqual(result['derivative'], 'Synthetic fixture lost the identifier.')
            self.assertIn('exact source identifier', result['refusal'])
            self.assertEqual(json.loads((folder / 'bad/completion.response.json').read_bytes())['content'],
                             result['derivative'])
            native.mode = 'ordinary'
            next_result = subject.one_case(rows[0], folder / 'next', META,
                                          lambda destination: subject.Exchange(origin, destination))
            self.assertIs(next_result['response_admitted'], True)
            self.assertEqual(len(native.records), 4)
            native.mode = 'leaked-control-id'
            leaked = subject.one_case(rows[0], folder / 'control-marker', META,
                                      lambda destination: subject.Exchange(origin, destination))
            self.assertIs(leaked['response_admitted'], False)
            self.assertIn('exact source identifier', leaked['refusal'])
            self.assertTrue(leaked['derivative'].endswith(' extra_0'))
            original = (folder / 'control-marker/completion.response.json').read_bytes()
            self.assertEqual(wire.decode(original)['content'], leaked['derivative'])
            self.assertEqual((folder / 'control-marker/output.txt').read_bytes(),
                             leaked['derivative'].encode('utf-8'))
            self.assertEqual(len(native.records), 6)

    def test_actual_ambiguous_tokenizer_refuses_before_any_completion(self):
        with TemporaryDirectory() as temporary, server('duplicate-bos') as (native, origin):
            folder = Path(temporary).resolve()
            with self.assertRaisesRegex(ValueError, 'one complete official user turn'):
                subject.one_case(subject.inventory(ROOT / 'scripts')[0], folder / 'case', META,
                                 lambda destination: subject.Exchange(origin, destination))
            self.assertEqual([route for route, _, _ in native.records], ['/tokenize'])
            self.assertTrue((folder / 'case/token_without.response.json').exists())
            self.assertFalse((folder / 'case/completion.request.json').exists())

    def test_second_official_eos_inside_token_vector_stops_before_completion(self):
        with TemporaryDirectory() as temporary, server('interior-eos') as (native, origin):
            folder = Path(temporary).resolve()
            row = subject.inventory(ROOT / 'scripts')[0]
            with self.assertRaises(ValueError):
                subject.one_case(row, folder / 'case', META,
                                 lambda destination: subject.Exchange(origin, destination))
            self.assertEqual([route for route, _, _ in native.records], ['/tokenize'])
            self.assertEqual(json.loads((folder / 'case/original-case.json').read_bytes()), row)
            self.assertEqual((folder / 'case/source.txt').read_bytes(), row['source'].encode('utf-8'))
            self.assertFalse((folder / 'case/completion.request.json').exists())

    def test_actual_redirect_refuses_and_records_original_failure(self):
        with TemporaryDirectory() as temporary, server('redirect') as (native, origin):
            folder = Path(temporary).resolve()
            exchange = subject.Exchange(origin, folder)
            with self.assertRaisesRegex(ValueError, 'redirected'):
                exchange.call('request', '/tokenize', {'content': 'public'})
            self.assertEqual(len(native.records), 1)
            self.assertEqual((folder / 'request.response.json').read_bytes(), b'')
            receipt = json.loads((folder / 'request.exchange.json').read_bytes())
            self.assertEqual(receipt['status'], 'FAIL')
            self.assertIs(receipt['response_complete'], False)

    def test_actual_oversized_and_malformed_response_keeps_observed_bytes(self):
        row = subject.inventory(ROOT / 'scripts')[0]
        with TemporaryDirectory() as temporary, server('oversized') as (native, origin):
            folder = Path(temporary).resolve()
            with self.assertRaisesRegex(ValueError, 'byte allowance'):
                subject.one_case(row, folder / 'large', META,
                                 lambda destination: subject.Exchange(origin, destination))
            self.assertEqual((folder / 'large/completion.response.json').stat().st_size,
                             wire.MAX_RESPONSE + 1)
            receipt = json.loads((folder / 'large/completion.exchange.json').read_bytes())
            self.assertIs(receipt['response_complete'], False)
            native.mode = 'malformed'
            with redirect_stdout(io.StringIO()):
                result = subject.one_case(row, folder / 'malformed', META,
                                          lambda destination: subject.Exchange(origin, destination))
            self.assertIs(result['response_admitted'], False)
            self.assertIsNone(result['derivative'])
            self.assertEqual((folder / 'malformed/completion.response.json').read_bytes(),
                             b'{"original incomplete json":')

    def test_delayed_headers_body_and_partial_bytes_share_one_absolute_deadline(self):
        for mode in ('delayed-headers', 'delayed-body', 'partial-body'):
            with self.subTest(mode=mode), TemporaryDirectory() as temporary, server(mode) as (native, origin):
                folder = Path(temporary).resolve()
                started = monotonic()
                with patch.object(subject, 'REQUEST_SECONDS', 2), self.assertRaises(TimeoutError):
                    subject.Exchange(origin, folder).call('request', '/tokenize', {'content': 'public'})
                elapsed = monotonic() - started
                # The old per-read timeout returns at/after three seconds for
                # these finite fixtures. Leave scheduler margin above two.
                self.assertLess(elapsed, 2.7)
                receipt = json.loads((folder / 'request.exchange.json').read_bytes())
                self.assertEqual(receipt['status'], 'FAIL')
                self.assertIs(receipt['response_complete'], False)
                original = (folder / 'request.response.json').read_bytes()
                if mode == 'partial-body':
                    self.assertIn(original, (b'x', b'xy'))
                else:
                    self.assertEqual(original, b'')
                self.assertEqual(receipt['response_sha256'], wire.digest(original))
                self.assertEqual(len(native.records), 1)

    def test_post_read_deadline_refuses_late_data_and_eof_before_complete_receipt(self):
        original_read = subject.http.client.HTTPResponse.read1
        for mode in ('ordinary', 'empty'):
            with self.subTest(mode=mode), TemporaryDirectory() as temporary, server(mode) as (native, origin):
                folder = Path(temporary).resolve()
                advance = [0.0]
                def late_read(response, amount=-1):
                    block = original_read(response, amount)
                    # A scheduling pause after a real local read must not turn
                    # late data or EOF into an admitted complete response.
                    advance[0] = 3.0
                    return block
                def clock():
                    return monotonic() + advance[0]
                token_body = wire.tokenize_request('public', 'en', 'uk')
                with patch.object(subject, 'REQUEST_SECONDS', 2), \
                        patch.object(subject, 'monotonic', side_effect=clock), \
                        patch.object(subject.http.client.HTTPResponse, 'read1', late_read), \
                        self.assertRaisesRegex(TimeoutError, 'fixed deadline'):
                    subject.Exchange(origin, folder).call('request', '/tokenize', token_body)
                original = (folder / 'request.response.json').read_bytes()
                self.assertEqual(original, b'' if mode == 'empty' else wire.encode({'tokens': IDS}))
                receipt = json.loads((folder / 'request.exchange.json').read_bytes())
                self.assertIs(receipt['response_complete'], False)
                self.assertEqual(receipt['status'], 'FAIL')
                self.assertEqual(receipt['response_sha256'], wire.digest(original))
                self.assertEqual(len(native.records), 1)

    def test_raw_write_and_close_faults_preserve_first_error_and_short_write(self):
        class Stream:
            def __init__(self, write_error=None, close_error=None, short=False):
                self.write_error, self.close_error, self.short = write_error, close_error, short
                self.closed_count = 0
            def write(self, raw):
                if self.write_error:
                    raise self.write_error
                return len(raw) - 1 if self.short else len(raw)
            def flush(self):
                pass
            def close(self):
                self.closed_count += 1
                if self.close_error:
                    raise self.close_error
        first, later = OSError('first write'), OSError('later close')
        stream = Stream(first, later)
        with patch.object(Path, 'open', return_value=stream), self.assertRaises(OSError) as caught:
            subject.write_raw(Path('unused'), b'original')
        self.assertIs(caught.exception, first)
        self.assertEqual(stream.closed_count, 1)
        self.assertTrue(any('later close' in note for note in first.__notes__))
        stream = Stream(close_error=later, short=True)
        with patch.object(Path, 'open', return_value=stream), self.assertRaisesRegex(OSError, 'Incomplete') as caught:
            subject.write_raw(Path('unused'), b'original')
        self.assertEqual(stream.closed_count, 1)
        self.assertTrue(any('later close' in note for note in caught.exception.__notes__))
        stream = Stream(close_error=later)
        with patch.object(Path, 'open', return_value=stream), self.assertRaises(OSError) as caught:
            subject.write_raw(Path('unused'), b'original')
        self.assertIs(caught.exception, later)

    def test_original_frame_gate_refuses_missing_changed_or_duplicate_evidence(self):
        rows = subject.inventory(ROOT / 'scripts')
        results = [dict(row, source_sha256=wire.digest(row['source'].encode('utf-8')),
                        derivative='Explicit synthetic fixture.', derivative_sha256=wire.digest(
                            b'Explicit synthetic fixture.')) for row in rows]
        def frames(selected):
            return ''.join('HYMT3_ORIGINAL_PAIR ' + json.dumps(row, ensure_ascii=True) + '\n'
                           for row in selected).encode('utf-8')
        with TemporaryDirectory() as temporary:
            folder = Path(temporary).resolve()
            (folder / 'probe').mkdir()
            log = folder / 'probe.stdout.log'
            receipt = folder / 'probe/runtime-evidence.json'
            log.write_bytes(frames(results))
            receipt.write_bytes(wire.encode({'cases': results}))
            with redirect_stdout(io.StringIO()):
                counts = owner.emit_original_pairs(folder, {'native_protocol': 'PASS'})
            self.assertEqual(counts, {'frozen64': 64, 'previous16': 16, 'fresh16': 16})
            for invalid in (results[:-1], results + results[:1],
                            [dict(results[0], source='changed')] + results[1:],
                            [dict(results[0], derivative_sha256='0' * 64)] + results[1:]):
                log.write_bytes(frames(invalid))
                with redirect_stdout(io.StringIO()), self.assertRaises(ValueError):
                    owner.emit_original_pairs(folder, {'native_protocol': 'PASS'})

    def test_actual_extra_raw_special_and_native_role_refuse_before_completion(self):
        row = subject.inventory(ROOT / 'scripts')[0]
        for declared_by in ('raw-special', 'native-EOG'):
            with self.subTest(declared_by=declared_by), TemporaryDirectory() as temporary, \
                    server(mode='interior-extra') as (native, origin):
                metadata = deepcopy(META)
                if declared_by == 'raw-special':
                    metadata['raw_special_token_ids'].append(128166)
                else:
                    metadata['named_runtime_tokens']['<end_of_utterance>'] = 128166
                folder = Path(temporary).resolve() / 'case'
                with self.assertRaises(ValueError):
                    subject.one_case(row, folder, metadata,
                        lambda destination: subject.Exchange(origin, destination))
                self.assertEqual([call[0] for call in native.records], ['/tokenize'])
                original = wire.decode((folder / 'tokenize.response.json').read_bytes())
                self.assertEqual(original['tokens'][1], 128166)
                self.assertFalse((folder / 'completion.request.json').exists())


if __name__ == '__main__':
    unittest.main()
