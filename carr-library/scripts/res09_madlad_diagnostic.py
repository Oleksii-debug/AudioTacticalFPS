"""Experimental MADLAD CPU service for the existing RES-09 loopback probe only.

Not LibreTranslate, not a production server, not a new job or storage engine.
Use only public synthetic fixtures in a network namespace with loopback alone.
"""
import argparse
import json
import re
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
EOS = '</s>'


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


def infer(sp, translator, q, source, target):
    if (source, target) not in PAIRS:
        raise ValueError('unsupported explicit direction')
    # Encode the complete source including target marker, not a hand-built
    # token list: this preserves the tokenizer's word boundary behavior.
    marker = '<2' + target + '>'
    if sp.piece_to_id(marker) == sp.unk_id():
        raise ValueError('target marker missing from tokenizer')
    tokens = sp.encode(marker + ' ' + q, out_type=str)
    markers = [token for token in tokens if re.fullmatch(r'<2[A-Za-z0-9_-]+>', token)]
    if marker not in tokens[:2] or markers != [marker]:
        raise ValueError('unexpected or ambiguous target marker')
    if EOS in tokens:
        raise ValueError('unexpected source EOS')
    tokens.append(EOS)
    if not 1 < len(tokens) <= MAX_INPUT_TOKENS:
        raise ValueError('token allowance exceeded; do not truncate')
    limit = min(MAX_OUTPUT_TOKENS, max(64, 3 * len(tokens)))
    hypotheses = translator.translate_batch([tokens], beam_size=2,
        max_input_length=0, max_decoding_length=limit, return_end_token=True)[0].hypotheses
    if len(hypotheses) != 1 or not hypotheses[0] or hypotheses[0][-1] != EOS:
        raise RuntimeError('translation did not reach EOS')
    if EOS in hypotheses[0][:-1] or len(hypotheses[0]) - 1 >= limit:
        raise RuntimeError('invalid output boundary')
    output = sp.decode(hypotheses[0][:-1])
    if not output.strip() or len(output) > 200000 or '\x00' in output:
        raise RuntimeError('invalid translated text')
    output.encode('utf-8')
    return output, len(tokens), len(hypotheses[0]) - 1


def serve(sp, translator, port):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            # Never include request payloads in logs.
            print('HTTP', fmt % args, flush=True)

        def reply(self, status, value):
            body = json.dumps(value, ensure_ascii=False, allow_nan=False).encode('utf-8')
            self.send_response(status)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path != '/languages':
                self.reply(404, {'error': 'unknown route'})
                return
            self.reply(200, CATALOG)

        def do_POST(self):
            if self.path != '/translate':
                self.reply(404, {'error': 'unknown route'})
                return
            try:
                lengths = self.headers.get_all('Content-Length') or []
                if (len(lengths) != 1 or not lengths[0].isascii() or not lengths[0].isdigit()
                        or self.headers.get('Transfer-Encoding') is not None
                        or self.headers.get_content_type() != 'application/json'):
                    raise ValueError('invalid request framing')
                size = int(lengths[0])
                if not 0 < size <= MAX_BODY:
                    raise ValueError('invalid request size')
                self.connection.settimeout(15)
                raw = self.rfile.read(size)
                if len(raw) != size:
                    raise ValueError('incomplete request')
                q, source, target = request(raw)
            except (ValueError, UnicodeError, OSError):
                self.reply(400, {'error': 'invalid request'})
                return
            try:
                started = monotonic()
                print('Inference start', source, target, 'characters', len(q), flush=True)
                output, source_tokens, output_tokens = infer(sp, translator, q, source, target)
                print('Inference', source, target, source_tokens, output_tokens,
                      round(monotonic() - started, 3), flush=True)
            except (ValueError, RuntimeError, UnicodeError) as exc:
                print('Inference rejected', type(exc).__name__, flush=True)
                self.reply(422, {'error': 'inference rejected'})
                return
            self.reply(200, {'translatedText': output})

    with HTTPServer(('127.0.0.1', port), Handler) as server:
        server.serve_forever()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--model', type=Path, required=True)
    parser.add_argument('--evidence', type=Path, required=True)
    parser.add_argument('--port', type=int, default=5000)
    args = parser.parse_args()
    import ctranslate2
    import sentencepiece
    sp = sentencepiece.SentencePieceProcessor(model_file=str(args.model / 'spiece.model'))
    translator = ctranslate2.Translator(str(args.model), device='cpu', compute_type='int8',
                                       intra_threads=4, inter_threads=1)
    samples = [('en', 'uk', 'Olena read 17 books in Kyiv.'),
               ('uk', 'en', 'Олена прочитала 17 книжок у Києві.')]
    rows = []
    for source, target, text in samples:
        started = monotonic()
        output, n_in, n_out = infer(sp, translator, text, source, target)
        if output == text:
            raise RuntimeError('unchanged bilingual smoke')
        rows.append(dict(source=source, target=target, original=text, output=output,
                         source_tokens=n_in, output_tokens=n_out, seconds=round(monotonic() - started, 3)))
    with args.evidence.open('x', encoding='utf-8') as stream:
        json.dump(rows, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write('\n')
    serve(sp, translator, args.port)


if __name__ == '__main__':
    main()
