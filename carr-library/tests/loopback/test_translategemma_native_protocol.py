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
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))
import res09_translategemma_runtime_probe as subject
import res09_translategemma_protocol as wire
import qualify_res09_translategemma_source as owner

META = {'vocabulary_size': 100, 'control_ids': {
    '<bos>': 2, '<eos>': 1, '<start_of_turn>': 3, '<end_of_turn>': 4},
    'add_bos_token': True, 'add_eos_token': False}
IDS = [2, 3, 10, 4, 3, 11]


class FixtureHandler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        raw = self.rfile.read(int(self.headers['Content-Length']))
        body = wire.decode(raw)
        self.server.records.append((self.path, raw, body))
        if self.server.mode == 'redirect':
            self.send_response(302)
            self.send_header('Location', 'https://example.invalid/must-not-be-contacted')
            self.end_headers()
            return
        if self.path == '/tokenize':
            ids = list(IDS if body['add_special'] else IDS[1:])
            if self.server.mode == 'duplicate-bos' and body['add_special']:
                ids.insert(0, 2)
            value = {'tokens': ids}
        elif self.path == '/completion':
            _, separator, source_and_suffix = body['prompt'].partition('\n\n\n')
            suffix = '<end_of_turn>\n<start_of_turn>model\n'
            assert separator and source_and_suffix.endswith(suffix)
            source_text = source_and_suffix[:-len(suffix)]
            identifiers = list(wire.identifiers(source_text).elements())
            output = 'Synthetic fixture output. ' + ' '.join(identifiers)
            if self.server.mode == 'wrong-id':
                output = 'Synthetic fixture lost the identifier.'
            settings = dict(wire.SAMPLING, max_tokens=wire.MAX_OUTPUT_TOKENS,
                            ignore_eos=False, stream=False, stop=[])
            value = {'index': 0, 'content': output, 'model': wire.FAMILY,
                     'prompt': '<bos>' + body['prompt'], 'stop': True, 'stop_type': 'eos',
                     'stopping_word': '', 'truncated': False, 'tokens_evaluated': len(IDS),
                     'tokens_predicted': 10, 'generation_settings': settings,
                     'timings': {'prompt_n': len(IDS), 'predicted_n': 10, 'predicted_ms': 1.0}}
        else:
            raise AssertionError('The actual probe issued an unexpected route.')
        payload = wire.encode(value)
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
def server(mode='ordinary'):
    native = HTTPServer(('127.0.0.1', 0), FixtureHandler)
    native.mode, native.records = mode, []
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


class TranslateGemmaLoopbackContracts(unittest.TestCase):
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
            self.assertEqual(len(native.records), 288)
            completions = [row for row in native.records if row[0] == '/completion']
            for row, (_, raw, body), result in zip(rows, completions, results, strict=True):
                self.assertEqual(body, wire.request(row['source'], row['source_language'], row['target_language']))
                self.assertEqual(raw, wire.encode(body))
                self.assertNotIn(row['reference'], body['prompt'])
                self.assertNotIn(row['checklist'], body['prompt'])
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
            self.assertEqual(len(native.records), 6)

    def test_actual_ambiguous_tokenizer_refuses_before_any_completion(self):
        with TemporaryDirectory() as temporary, server('duplicate-bos') as (native, origin):
            folder = Path(temporary).resolve()
            with self.assertRaisesRegex(ValueError, 'one BOS'):
                subject.one_case(subject.inventory(ROOT / 'scripts')[0], folder / 'case', META,
                                 lambda destination: subject.Exchange(origin, destination))
            self.assertEqual([route for route, _, _ in native.records], ['/tokenize', '/tokenize'])
            self.assertTrue((folder / 'case/token_with.response.json').exists())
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
            return ''.join('TRANSLATEGEMMA_ORIGINAL_PAIR ' + json.dumps(row, ensure_ascii=True) + '\n'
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


if __name__ == '__main__':
    unittest.main()
