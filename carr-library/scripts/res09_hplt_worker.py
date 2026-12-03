"""Owned HPLT CPU qualification worker; fixed data and numeric loopback only."""
from __future__ import annotations

import argparse
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import re
from select import select
import socket
import sys
from time import monotonic

import res09_hplt_models as models

CATALOG = [{'code': 'en', 'name': 'English', 'targets': ['uk']},
           {'code': 'uk', 'name': 'Ukrainian', 'targets': ['en']}]
MAX_BODY = 65536
MAX_SOURCE_CHARS = 5000
MAX_SOURCE_TOKENS = 8192
# Publisher training configuration uses max-length250 without cropping.
# Source EOS is added by the admitted CT2 config, not duplicated in tokens.
MAX_SEGMENT_TOKENS = 249
MAX_SEGMENTS = 128
MAX_OUTPUT_TOKENS = 16384
EOS = '</s>'


def source_request(raw):
    if type(raw) is not bytes or not 0 < len(raw) <= MAX_BODY:
        raise ValueError('Request size exceeds the allowance.')
    value = models.decode(raw)
    if type(value) is not dict or set(value) != {'q', 'source', 'target', 'format'}:
        raise ValueError('An explicit text/direction request is required.')
    q, source, target = (value[key] for key in ('q', 'source', 'target'))
    if (any(type(item) is not str for item in (q, source, target, value['format']))
            or source + '-' + target not in models.DIRECTIONS or value['format'] != 'text'):
        raise ValueError('Unsupported explicit HPLT direction.')
    validate_text(q)
    return q, source, target


def validate_text(q):
    if type(q) is not str or not q.strip() or len(q) > MAX_SOURCE_CHARS or '\0' in q:
        raise ValueError('Source text exceeds the allowance.')
    q.encode('utf-8')


def tokens(sp, text):
    value = sp.encode(text, out_type=str, enable_sampling=False)
    if (type(value) is not list or not value
            or any(type(item) is not str or not item for item in value)
            or any(item in ('</s>', '<s>', '<unk>') for item in value)):
        raise ValueError('Tokenizer cannot represent this source without a special/unknown token.')
    return value


def segments(sp, q):
    """Partition every character once; do not crop, invent or replace source."""
    validate_text(q)
    if len(tokens(sp, q)) > MAX_SOURCE_TOKENS:
        raise ValueError('Source token allowance exceeded; no truncation.')
    prepared, cursor = [], 0
    while cursor < len(q):
        gap = re.match(r'\s+', q[cursor:])
        if gap:
            value = gap[0]
            prepared.append((cursor, cursor + len(value), None))
            cursor += len(value)
            continue
        remaining = q[cursor:]
        end = len(remaining.rstrip())
        candidates = [m.start() for m in re.finditer(r'\s+', remaining[:end])] + [end]
        accepted = []
        for boundary in candidates:
            encoded = tokens(sp, remaining[:boundary])
            if len(encoded) > MAX_SEGMENT_TOKENS:
                break
            accepted.append((boundary, encoded))
        if not accepted:
            raise ValueError('An unbroken source token exceeds the segment allowance.')
        # Prefer an actual sentence boundary, but retain every intervening
        # character in literal gaps. This rule is independent of corpus IDs.
        last_boundary, last_tokens = accepted[-1]
        sentences = [(boundary, encoded) for boundary, encoded in accepted
                     if boundary >= last_boundary // 2 and remaining[boundary - 1] in '.!?']
        boundary, encoded = sentences[-1] if sentences else (last_boundary, last_tokens)
        prepared.append((cursor, cursor + boundary, encoded))
        cursor += boundary
        if len([row for row in prepared if row[2] is not None]) > MAX_SEGMENTS:
            raise ValueError('Source segment count exceeds the allowance.')
    if ''.join(q[start:end] for start, end, _ in prepared) != q:
        raise RuntimeError('Source partition changed the original text.')
    return prepared


def infer(sp, translators, q, source, target, *, cancelled=lambda: False):
    direction = source + '-' + target
    if direction not in models.DIRECTIONS:
        raise ValueError('Unsupported explicit direction.')
    prepared = segments(sp, q)  # Complete preflight before any model invocation.
    result, counts, total_output = [], [], 0
    for start, end, encoded in prepared:
        models.check_cancel(cancelled)
        if encoded is None:
            result.append(q[start:end])
            continue
        limit = min(768, max(64, 4 * len(encoded)))
        hypotheses = translators[direction].translate_batch(
            [encoded], beam_size=4, max_input_length=0,
            max_decoding_length=limit, return_end_token=True,
            sampling_topk=1, sampling_temperature=1)[0].hypotheses
        models.check_cancel(cancelled)
        if (type(hypotheses) is not list or len(hypotheses) != 1
                or not hypotheses[0] or hypotheses[0][-1] != EOS
                or EOS in hypotheses[0][:-1] or len(hypotheses[0]) > limit):
            raise RuntimeError('Translation did not reach an intact bounded EOS.')
        output_tokens = hypotheses[0][:-1]
        if any(type(item) is not str or item in ('<s>', '<unk>') for item in output_tokens):
            raise RuntimeError('Invalid output token.')
        translated = sp.decode(output_tokens)
        if (type(translated) is not str or not translated.strip()
                or len(translated) > 200000 or '\0' in translated):
            raise RuntimeError('Invalid model text.')
        translated.encode('utf-8')
        total_output += len(output_tokens)
        if total_output > MAX_OUTPUT_TOKENS:
            raise RuntimeError('Aggregate output token allowance exceeded.')
        result.append(translated)
        counts.append({'start': start, 'end': end,
                       'source_sha256': sha256(q[start:end].encode('utf-8')).hexdigest(),
                       'input_tokens_with_eos': len(encoded) + 1,
                       'output_tokens': len(output_tokens)})
    output = ''.join(result)
    if not output.strip() or len(output) > 200000:
        raise RuntimeError('Combined model output exceeds the allowance.')
    return output, counts


def serve(raw_root, conversion, receipt_digest, ready, nonce, trace):
    if not re.fullmatch('[0-9a-f]{32}', nonce):
        raise ValueError('Invalid current-run nonce.')
    runtime = models.runtime_info()
    report = models.decode((conversion / 'conversion.json').read_bytes())
    models.conversion_files(conversion, receipt_digest)
    if report['runtime'] != runtime:
        raise ValueError('The conversion and inference runtime identities differ.')
    import ctranslate2
    import sentencepiece
    sp = sentencepiece.SentencePieceProcessor(model_file=str(raw_root / 'shared.spm'))
    models.vocabulary(sp)
    translators, primary = {}, None
    try:
        for direction in models.DIRECTIONS:
            models.converted_inventory(conversion / direction, sp)
            translator = ctranslate2.Translator(str(conversion / direction),
                device='cpu', compute_type='float32', intra_threads=4, inter_threads=1)
            translators[direction] = translator
            if translator.device != 'cpu' or translator.compute_type != 'float32':
                raise ValueError('HPLT CPU precision/device changed.')

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, fmt, *args):
                print('HTTP', fmt % args, flush=True)

            def reply(self, status, value):
                raw = json.dumps(value, ensure_ascii=False, allow_nan=False).encode('utf-8')
                self.send_response(status)
                self.send_header('Content-Type', 'application/json; charset=utf-8')
                self.send_header('Content-Length', str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def disconnected(self):
                readable, _, _ = select([self.connection], [], [], 0)
                return bool(readable) and self.connection.recv(1, socket.MSG_PEEK) == b''

            def do_GET(self):
                self.reply(200, CATALOG) if self.path == '/languages' else self.reply(404, {'error': 'unknown route'})

            def do_POST(self):
                if self.path != '/translate':
                    self.reply(404, {'error': 'unknown route'})
                    return
                try:
                    lengths = self.headers.get_all('Content-Length') or []
                    if (len(lengths) != 1 or not lengths[0].isascii() or not lengths[0].isdigit()
                            or len(lengths[0]) > 8 or self.headers.get('Transfer-Encoding') is not None
                            or self.headers.get_content_type() != 'application/json'):
                        raise ValueError('Invalid request framing.')
                    size = int(lengths[0])
                    if not 0 < size <= MAX_BODY:
                        raise ValueError('Request size exceeds the allowance.')
                    self.connection.settimeout(15)
                    raw = self.rfile.read(size)
                    if len(raw) != size:
                        raise ValueError('Incomplete request.')
                    q, source, target = source_request(raw)
                except (ValueError, UnicodeError, OSError):
                    self.reply(400, {'error': 'invalid explicit HPLT request'})
                    return
                started = monotonic()
                try:
                    output, parts = infer(sp, translators, q, source, target,
                                          cancelled=self.disconnected)
                except InterruptedError:
                    print('Inference cancelled after client disconnect', flush=True)
                    return
                except (ValueError, RuntimeError, UnicodeError) as exc:
                    print('Inference refused', type(exc).__name__, str(exc), flush=True)
                    self.reply(422, {'error': 'HPLT inference refused'})
                    return
                row = {'direction': source + '-' + target,
                       'source_sha256': sha256(q.encode('utf-8')).hexdigest(),
                       'output_sha256': sha256(output.encode('utf-8')).hexdigest(),
                       'segments': parts, 'seconds': monotonic() - started}
                line = (json.dumps(row, ensure_ascii=True, allow_nan=False) + '\n').encode('utf-8')
                if trace.tell() + len(line) > 4 * 1024**2:
                    raise RuntimeError('Inference trace exceeded its allowance.')
                trace.write(line)
                trace.flush()
                self.reply(200, {'translatedText': output})

        with HTTPServer(('127.0.0.1', 0), Handler) as server:
            observation = {'schema': 'res09-hplt-owned-server/1', 'status': 'BOUND',
                'family': models.FAMILY, 'nonce': nonce, 'pid': __import__('os').getpid(),
                'endpoint': 'http://127.0.0.1:' + str(server.server_port),
                'conversion_sha256': receipt_digest, 'runtime': runtime}
            from carr_library.file_publication import publish_file_no_replace
            staged_ready = ready.with_name(ready.name + '.pending')
            with staged_ready.open('x', encoding='utf-8') as stream:
                json.dump(observation, stream, ensure_ascii=True, allow_nan=False)
                stream.write('\n')
                stream.flush()
                os.fsync(stream.fileno())
            publish_file_no_replace(staged_ready, ready)
            print('Owned HPLT server bound', observation['endpoint'], flush=True)
            server.serve_forever(poll_interval=.1)
    except BaseException as exc:
        primary = exc
    finally:
        for translator in reversed(list(translators.values())):
            try:
                translator.unload_model()
            except BaseException as exc:
                primary = models.retain(primary, exc, 'HPLT translator cleanup')
    if primary is not None:
        raise primary.with_traceback(primary.__traceback__)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('convert', 'serve'))
    parser.add_argument('--assets', type=Path, required=True)
    parser.add_argument('--conversion', type=Path, required=True)
    parser.add_argument('--lock', type=Path, required=True)
    parser.add_argument('--receipt-sha256')
    parser.add_argument('--ready', type=Path)
    parser.add_argument('--nonce')
    parser.add_argument('--trace', type=Path)
    args = parser.parse_args(argv)
    lock, _ = models.load_lock(args.lock)
    for name, row in lock['assets'].items():
        if models.file_row(args.assets / name, maximum=row['bytes']) != {
                'bytes': row['bytes'], 'sha256': row['sha256']}:
            raise ValueError('The worker did not receive the exact fixed HPLT asset.')
    if args.action == 'convert':
        if any(value is not None for value in (args.receipt_sha256, args.ready, args.nonce, args.trace)):
            parser.error('Conversion accepts no server options.')
        result = models.convert_pair(args.assets, args.conversion, lock)
        print(json.dumps({'status': result['status'], 'family': models.FAMILY}, ensure_ascii=True))
    else:
        if (not args.receipt_sha256 or not re.fullmatch('[0-9a-f]{64}', args.receipt_sha256)
                or args.ready is None or args.trace is None or not args.nonce):
            parser.error('Server startup requires current-run receipt, readiness, nonce and trace.')
        with args.trace.open('xb') as trace:
            serve(args.assets, args.conversion, args.receipt_sha256, args.ready, args.nonce, trace)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
