"""Owned CPU translation over the existing local translation wire protocol.

The fixed worker imports only the reviewed CTranslate2 and SentencePiece
runtime. It does not acquire models, guess source languages or run remote code.
Character spans retain the RES-09 bounded complete-source admission contract.
"""
from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import re
import socket
import sys
from socketserver import TCPServer
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from time import monotonic

CATALOG = [{'code': 'en', 'name': 'English', 'targets': ['uk']},
           {'code': 'uk', 'name': 'Ukrainian', 'targets': ['en']}]
PAIRS = frozenset({('en', 'uk'), ('uk', 'en')})
MAX_BODY = 65536
MAX_SOURCE_CHARS = 4500
MAX_INPUT_TOKENS = 4096
MAX_OUTPUT_TOKENS = 4096
MAX_SEGMENT_CHARS = 400
MAX_SEGMENT_TOKENS = 128
MAX_NATIVE_SEGMENTS = 128
MAX_OUTPUT_CHARS = 200000
EOS = '</s>'
RUNTIME_VERSIONS = {'ctranslate2': '4.9.1', 'sentencepiece': '0.2.3'}


def unique(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError('duplicate JSON key')
        out[key] = value
    return out


def bad_constant(_):
    raise ValueError('nonfinite JSON value')


def request(raw):
    if not 0 < len(raw) <= MAX_BODY:
        raise ValueError('request body outside limit')
    payload = json.loads(raw.decode('utf-8'), object_pairs_hook=unique,
                         parse_constant=bad_constant)
    if type(payload) is not dict or set(payload) != {'q', 'source', 'target', 'format'}:
        raise ValueError('explicit translation request required')
    q, source, target, fmt = (payload[key] for key in ('q', 'source', 'target', 'format'))
    if any(type(value) is not str for value in (q, source, target, fmt)):
        raise ValueError('request values must be strings')
    if (source, target) not in PAIRS or fmt != 'text':
        raise ValueError('unsupported explicit direction or format')
    if not q.strip() or len(q) > MAX_SOURCE_CHARS or '\x00' in q:
        raise ValueError('source outside text allowance')
    q.encode('utf-8')  # reject escaped lone surrogates
    return q, source, target


def source_spans(encode, q):
    """Partition original characters, preferring sentence and word boundaries."""
    sentences = tuple(match.end() for match in re.finditer(r'[.!?](?=\s|$)', q))
    words = tuple(match.start() for match in re.finditer(r'\s+', q))
    spans, cursor = [], 0
    while cursor < len(q):
        if q[cursor].isspace():
            end = cursor + 1
            while end < len(q) and q[end].isspace():
                end += 1
            spans.append((cursor, end, None))
            cursor = end
            continue

        def boundary(before):
            for choices in (sentences, words):
                eligible = [end for end in choices if cursor < end <= before]
                if eligible:
                    return eligible[-1]
            return before

        end = min(len(q), cursor + MAX_SEGMENT_CHARS)
        if end < len(q):
            end = boundary(end)
        while end > cursor:
            while end > cursor and q[end - 1].isspace():
                end -= 1
            tokens = encode(q[cursor:end])
            if 1 < len(tokens) <= MAX_SEGMENT_TOKENS:
                break
            end = boundary(end - 1)
        else:
            raise ValueError('source cannot fit a native segment without truncation')
        spans.append((cursor, end, tokens))
        cursor = end
    return tuple(spans)


def validate_spans(encode, q, spans):
    cursor, native = 0, 0
    for start, end, tokens in spans:
        if start != cursor or not cursor < end <= len(q):
            raise RuntimeError('native source spans do not cover the original in order')
        text = q[start:end]
        if tokens is None:
            if not text.isspace():
                raise RuntimeError('native source span omitted non-whitespace input')
        else:
            if (not text.strip() or text != text.strip() or len(text) > MAX_SEGMENT_CHARS
                    or not 1 < len(tokens) <= MAX_SEGMENT_TOKENS
                    or tokens != encode(text)):
                raise RuntimeError('native source tokens do not match the complete span')
            native += 1
        cursor = end
    if cursor != len(q) or not 1 <= native <= MAX_NATIVE_SEGMENTS:
        raise RuntimeError('native source coverage or segment count is invalid')
    return native


def telemetry(phase, **values):
    print(json.dumps(dict(phase=phase, monotonic_seconds=round(monotonic(), 3), **values),
                     sort_keys=True, allow_nan=False), file=sys.stderr, flush=True)


def _read_model_json(path, maximum):
    with path.open('rb') as stream:
        raw = stream.read(maximum + 1)
    if not 0 < len(raw) <= maximum:
        raise ValueError('model metadata exceeds its allowance')
    return json.loads(raw.decode('utf-8'), object_pairs_hook=unique, parse_constant=bad_constant)


def vocabulary(root, side):
    path = root / (side + '_vocabulary.json')
    shared = root / 'shared_vocabulary.json'
    if path.exists() and shared.exists():
        raise ValueError('ambiguous model vocabulary')
    value = _read_model_json(path if path.exists() else shared, 16 * 1024 * 1024)
    if (type(value) is not list or not 2 <= len(value) <= 300000
            or any(type(token) is not str for token in value) or len(set(value)) != len(value)
            or EOS not in value):
        raise ValueError('invalid model vocabulary')
    return frozenset(value)


class MarianDirection:
    """Keep the official Marian source and target vocabularies distinct."""
    def __init__(self, root, source, target, *, threads=4):
        if (source, target) not in PAIRS or type(threads) is not int or not 1 <= threads <= 4:
            raise ValueError('unsupported explicit direction or CPU budget')
        import importlib.metadata
        for package, version in RUNTIME_VERSIONS.items():
            if importlib.metadata.version(package) != version:
                raise ValueError('the reviewed translation runtime version is required')
        import ctranslate2
        import sentencepiece

        self.root, self.source, self.target = Path(root), source, target
        config = _read_model_json(self.root / 'config.json', 65536)
        if (type(config) is not dict or config.get('add_source_bos') is not False
                or config.get('add_source_eos') is not False or config.get('eos_token') != EOS):
            raise ValueError('unsupported converted Marian special-token contract')
        self.source_vocabulary = vocabulary(self.root, 'source')
        self.target_vocabulary = vocabulary(self.root, 'target')
        self.marker = '>>ukr<<' if target == 'uk' else None
        if self.marker is not None and self.marker not in self.source_vocabulary:
            raise ValueError('explicit Ukrainian target marker is missing')
        self.source_sp = sentencepiece.SentencePieceProcessor(model_file=str(self.root / 'source.spm'))
        self.target_sp = sentencepiece.SentencePieceProcessor(model_file=str(self.root / 'target.spm'))
        self.translator = ctranslate2.Translator(str(self.root), device='cpu', compute_type='int8',
                                               intra_threads=threads, inter_threads=1)

    def encode(self, text):
        # MarianTokenizer extracts this language label before SentencePiece.
        # Encoding >>ukr<< as prose would not select the Ukrainian decoder.
        pieces = self.source_sp.encode(text, out_type=str)
        if (any(token not in self.source_vocabulary for token in pieces)
                or any(token in (EOS, '<pad>', '<s>', '<unk>') or
                       re.fullmatch(r'>>[^<>]+<<', token) for token in pieces)):
            raise ValueError('unsupported or ambiguous source token')
        return tuple(([self.marker] if self.marker is not None else []) + pieces + [EOS])

    def decode(self, tokens):
        if any(token not in self.target_vocabulary or token in ('<pad>', '<s>', '<unk>')
               or re.fullmatch(r'>>[^<>]+<<', token) for token in tokens):
            raise RuntimeError('unsupported translated token')
        return self.target_sp.decode(tokens)


def infer(direction, q):
    if type(q) is not str or not q.strip() or len(q) > MAX_SOURCE_CHARS or '\x00' in q:
        raise ValueError('source outside text allowance')
    q.encode('utf-8')
    source, target = direction.source, direction.target
    whole_tokens = direction.encode(q)
    if not 1 < len(whole_tokens) <= MAX_INPUT_TOKENS:
        raise ValueError('token allowance exceeded; do not truncate')
    spans = source_spans(direction.encode, q)
    native_count = validate_spans(direction.encode, q, spans)
    telemetry('request_ready', source=source, target=target, source_characters=len(q),
              input_tokens=len(whole_tokens), native_segments=native_count)
    outputs, output_chars, output_tokens, native_index = [], 0, 0, 0
    for start, end, tokens in spans:
        if tokens is None:
            output = q[start:end]
        else:
            native_index += 1
            limit = min(MAX_OUTPUT_TOKENS, max(64, 3 * len(tokens)))
            started = monotonic()
            telemetry('segment_start', segment=native_index, native_segments=native_count,
                      source_start=start, source_end=end, input_tokens=len(tokens),
                      decoding_limit=limit)
            batch = direction.translator.translate_batch([list(tokens)], beam_size=4,
                max_input_length=0, max_decoding_length=limit, return_end_token=True)
            if len(batch) != 1:
                raise RuntimeError('unexpected native result count')
            hypotheses = batch[0].hypotheses
            if len(hypotheses) != 1 or not hypotheses[0] or hypotheses[0][-1] != EOS:
                raise RuntimeError('translation did not reach EOS')
            if EOS in hypotheses[0][:-1] or len(hypotheses[0]) - 1 >= limit:
                raise RuntimeError('invalid output boundary')
            output = direction.decode(hypotheses[0][:-1])
            if not output.strip() or '\x00' in output:
                raise RuntimeError('invalid translated text')
            output.encode('utf-8')
            output_tokens += len(hypotheses[0]) - 1
            telemetry('segment_complete', segment=native_index, native_segments=native_count,
                      output_tokens=len(hypotheses[0]) - 1,
                      elapsed_seconds=round(monotonic() - started, 3))
        output_chars += len(output)
        if output_chars > MAX_OUTPUT_CHARS:
            raise RuntimeError('translated text exceeds the complete response allowance')
        outputs.append(output)
    # No partial translation escapes if any native segment fails its boundary.
    output = ''.join(outputs)
    telemetry('request_complete', source=source, target=target, native_segments=native_count,
              output_tokens=output_tokens, output_characters=len(output))
    return output, len(whole_tokens), output_tokens


class OwnedHTTPServer(HTTPServer):
    allow_reuse_address = False

    def server_bind(self):
        if sys.platform == 'win32':
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        # The listener is a fixed numeric address; do not perform reverse DNS.
        TCPServer.server_bind(self)
        self.server_name = '127.0.0.1'
        self.server_port = self.server_address[1]


def serve(paths, port, *, ready_token=None, threads=4):
    directions = {}

    class Handler(BaseHTTPRequestHandler):
        protocol_version = 'HTTP/1.1'
        _owner_verified = False

        def setup(self):
            super().setup()
            self.connection.settimeout(15)

        def log_message(self, fmt, *args):
            # Counts and timings only; never publish source text or HTTP paths.
            pass

        def reply(self, status, value, *, keep_alive=False):
            body = json.dumps(value, ensure_ascii=False, allow_nan=False).encode('utf-8')
            self.send_response(status)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Connection', 'keep-alive' if keep_alive else 'close')
            self.end_headers()
            self.wfile.write(body)
            self.close_connection = not keep_alive

        def admitted(self):
            return (self.headers.get_all('Host') == [f'127.0.0.1:{port}']
                    and self.headers.get('Origin') is None
                    and self.headers.get('Authorization') is None
                    and self.headers.get('Content-Encoding') is None
                    and self.headers.get('Transfer-Encoding') is None)

        def do_GET(self):
            if not self.admitted():
                self.reply(404, {'error': 'unknown route'})
                return
            challenge = re.fullmatch(
                r'/identity\?challenge=([0-9a-f]{32})&proof=([0-9a-f]{64})', self.path)
            lengths = self.headers.get_all('Content-Length') or []
            if (ready_token is not None and challenge is not None
                    and lengths in ([], ['0'])):
                nonce = challenge.group(1).encode('ascii')
                key = bytes.fromhex(ready_token)
                expected = hmac.new(key, b'client:' + nonce, hashlib.sha256).hexdigest()
                if not hmac.compare_digest(challenge.group(2), expected):
                    self.reply(404, {'error': 'unknown route'})
                    return
                proof = hmac.new(key, b'server:' + nonce, hashlib.sha256).hexdigest()
                self._owner_verified = True
                self.reply(200, {'proof': proof}, keep_alive=True)
                return
            if (self.path != '/languages'
                    or ready_token is not None and not self._owner_verified):
                self.reply(404, {'error': 'unknown route'})
                return
            self.reply(200, CATALOG)

        def do_POST(self):
            if (not self.admitted() or self.path != '/translate'
                    or ready_token is not None and not self._owner_verified):
                self.reply(404, {'error': 'unknown route'})
                return
            try:
                lengths = self.headers.get_all('Content-Length') or []
                if (len(lengths) != 1 or not re.fullmatch('[0-9]{1,6}', lengths[0])
                        or self.headers.get_content_type() != 'application/json'):
                    raise ValueError('invalid request framing')
                size = int(lengths[0])
                if not 0 < size <= MAX_BODY:
                    raise ValueError('invalid request size')
                raw = self.rfile.read(size)
                if len(raw) != size:
                    raise ValueError('incomplete request')
                q, source, target = request(raw)
            except (ValueError, UnicodeError, OSError):
                self.reply(400, {'error': 'invalid request'})
                return
            try:
                pair = source, target
                if pair not in directions:
                    directions[pair] = MarianDirection(paths[pair], *pair, threads=threads)
                output, _, _ = infer(directions[pair], q)
            except (ValueError, RuntimeError, UnicodeError, OSError) as exc:
                telemetry('inference_rejected', error=type(exc).__name__)
                self.reply(422, {'error': 'inference rejected'})
                return
            self.reply(200, {'translatedText': output})

    # Bind first. An occupied port never authorizes an unrelated local service.
    with OwnedHTTPServer(('127.0.0.1', port), Handler) as server:
        if ready_token is not None:
            print(json.dumps({'ready': ready_token, 'port': port}), flush=True)
        server.serve_forever()


def restrict_worker():
    """No outbound networking or descendant execution in the fixed worker."""
    def audit(event, args):
        if (event in {'socket.connect', 'socket.connect_ex', 'socket.getaddrinfo',
                      'socket.gethostbyaddr', 'socket.gethostbyname', 'socket.getnameinfo',
                      'socket.sendto', 'urllib.Request', 'subprocess.Popen',
                      'os.system', 'os.posix_spawn'} or event.startswith('os.exec')):
            raise PermissionError('the local translation worker is offline')
    sys.addaudithook(audit)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--en-uk', type=Path, required=True)
    parser.add_argument('--uk-en', type=Path, required=True)
    parser.add_argument('--port', type=int, default=18509)
    parser.add_argument('--threads', type=int, default=4)
    parser.add_argument('--ready-token-stdin', action='store_true')
    args = parser.parse_args(argv)
    if not 1024 <= args.port <= 65535 or not 1 <= args.threads <= 4:
        parser.error('choose a fixed unprivileged local port and one to four CPU threads')
    secret = None
    if args.ready_token_stdin:
        raw = sys.stdin.buffer.read(34)
        if not re.fullmatch(b'[0-9a-f]{32}\n', raw):
            parser.error('invalid owner readiness input')
        secret = raw[:-1].decode('ascii')
    restrict_worker()
    serve({('en', 'uk'): args.en_uk, ('uk', 'en'): args.uk_en}, args.port,
          ready_token=secret, threads=args.threads)


if __name__ == '__main__':
    main()
