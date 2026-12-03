"""Experimental MADLAD CPU service for the existing RES-09 loopback probe only.

Not LibreTranslate, not a production server, not a new job or storage engine.
Use only public synthetic fixtures in a network namespace with loopback alone.
"""
import argparse
import json
import re
from select import select
import socket
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from time import monotonic

# The installed worker and diagnostic service execute the same bounded core.
# Load this first-party file directly: the diagnostic server environment needs
# only CTranslate2/SentencePiece, not the desktop application's dependencies.
import importlib.util
_core_path = Path(__file__).resolve().parents[1] / 'src/carr_library/assistant/madlad_core.py'
_core_spec = importlib.util.spec_from_file_location('res09_shared_madlad_core', _core_path)
core = importlib.util.module_from_spec(_core_spec)
_core_spec.loader.exec_module(core)
for _name in ('CATALOG', 'PAIRS', 'MAX_BODY', 'MAX_SOURCE_CHARS', 'MAX_INPUT_TOKENS',
              'MAX_OUTPUT_TOKENS', 'MAX_SEGMENT_CHARS', 'MAX_SEGMENT_TOKENS',
              'MAX_SEGMENT_OUTPUT_TOKENS', 'EOS', 'unique', 'bad_constant', 'request',
              'encoded_source', 'segments', 'infer_segment', 'infer'):
    globals()[_name] = getattr(core, _name)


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

        def disconnected(self):
            # The complete bounded request has already been consumed. EOF while
            # the model is working means there is no client left to accept this
            # response; stop before starting another inference unit.
            readable, _, _ = select([self.connection], [], [], 0)
            return bool(readable) and self.connection.recv(1, socket.MSG_PEEK) == b''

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
                output, source_tokens, output_tokens = infer(
                    sp, translator, q, source, target, cancelled=self.disconnected)
                print('Inference', source, target, source_tokens, output_tokens,
                      round(monotonic() - started, 3), flush=True)
            except InterruptedError:
                print('Inference cancelled after client disconnect', flush=True)
                return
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
