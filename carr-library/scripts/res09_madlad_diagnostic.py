"""Experimental MADLAD/M2M/NLLB CPU service for the existing RES-09 loopback probe only.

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

CATALOG = [{'code': 'en', 'name': 'English', 'targets': ['uk']},
           {'code': 'uk', 'name': 'Ukrainian', 'targets': ['en']}]
PAIRS = frozenset({('en', 'uk'), ('uk', 'en')})
MAX_BODY = 65536
MAX_SOURCE_CHARS = 4500
MAX_INPUT_TOKENS = 4096
MAX_OUTPUT_TOKENS = 4096
# Keep the wire request and product job intact. Only this model's internal
# inference units are bounded: a 4500-character beam-search sequence stalled
# beyond the product's 600-second quiet-response allowance on CPU.
MAX_SEGMENT_CHARS = 200
MAX_SEGMENT_TOKENS = 256
MAX_SEGMENT_OUTPUT_TOKENS = 768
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


class M2M100Codec:
    """Only the official M2M language-prefix convention; no text rewriting."""

    def __init__(self, tokenizer):
        self.tokenizer = tokenizer
        self.language_tokens = frozenset(tokenizer.lang_code_to_token.values())
        if tokenizer.eos_token != EOS:
            raise ValueError('unexpected M2M EOS convention')
        for language in ('en', 'uk'):
            if tokenizer.get_lang_token(language) != '__' + language + '__':
                raise ValueError('unexpected M2M language convention')

    def source(self, q, source, target):
        if (source, target) not in PAIRS:
            raise ValueError('unsupported explicit M2M direction')
        self.tokenizer.src_lang = source
        ids = self.tokenizer.encode(q, add_special_tokens=True, truncation=False)
        tokens = self.tokenizer.convert_ids_to_tokens(ids)
        marker = self.tokenizer.get_lang_token(source)
        if (len(tokens) < 3 or tokens[0] != marker or tokens[-1] != EOS
                or any(token == EOS or token in self.language_tokens
                       for token in tokens[1:-1])):
            raise ValueError('unexpected or ambiguous M2M source boundary')
        if not 1 < len(tokens) <= MAX_INPUT_TOKENS:
            raise ValueError('token allowance exceeded; do not truncate')
        return tokens

    def target_prefix(self, target):
        if target not in ('en', 'uk'):
            raise ValueError('explicit M2M target required')
        return self.tokenizer.get_lang_token(target)

    def decode(self, tokens):
        if any(token == EOS or token in self.language_tokens for token in tokens):
            raise RuntimeError('unexpected M2M output control token')
        ids = self.tokenizer.convert_tokens_to_ids(tokens)
        return self.tokenizer.decode(ids, skip_special_tokens=False,
                                     clean_up_tokenization_spaces=False)


class NllbCodec(M2M100Codec):
    """Official modern NLLB language tokens for the same two explicit routes."""
    LANGUAGES = {'en': 'eng_Latn', 'uk': 'ukr_Cyrl'}

    def __init__(self, tokenizer):
        self.tokenizer = tokenizer
        self.language_tokens = frozenset(tokenizer.additional_special_tokens)
        if tokenizer.eos_token != EOS or tokenizer.legacy_behaviour is not False:
            raise ValueError('unexpected modern NLLB tokenizer convention')
        for marker in self.LANGUAGES.values():
            token_id = tokenizer.convert_tokens_to_ids(marker)
            if (marker not in self.language_tokens or token_id == tokenizer.unk_token_id
                    or tokenizer.convert_ids_to_tokens(token_id) != marker):
                raise ValueError('missing official NLLB language token')

    def source(self, q, source, target):
        if (source, target) not in PAIRS:
            raise ValueError('unsupported explicit NLLB direction')
        marker = self.LANGUAGES[source]
        self.tokenizer.src_lang = marker
        ids = self.tokenizer.encode(q, add_special_tokens=True, truncation=False)
        tokens = self.tokenizer.convert_ids_to_tokens(ids)
        if (len(tokens) < 3 or tokens[0] != marker or tokens[-1] != EOS
                or any(token == EOS or token in self.language_tokens
                       for token in tokens[1:-1])):
            raise ValueError('unexpected or ambiguous NLLB source boundary')
        if not 1 < len(tokens) <= MAX_INPUT_TOKENS:
            raise ValueError('token allowance exceeded; do not truncate')
        return tokens

    def target_prefix(self, target):
        if target not in self.LANGUAGES:
            raise ValueError('explicit NLLB target required')
        return self.LANGUAGES[target]


def encoded_source(sp, q, target, *, source=None):
    if isinstance(sp, M2M100Codec):
        return sp.source(q, source, target)
    # Encode the complete text including target marker, not a hand-built token
    # list: this preserves the tokenizer's word boundary behavior.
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
    return tokens


def segments(q):
    """Cover every input character once; retain inter-segment whitespace."""
    result, cursor = [], 0
    while cursor < len(q):
        leading = re.match(r'\s+', q[cursor:])
        if leading:
            gap = leading[0]
            result.append((True, gap))
            cursor += len(gap)
            continue
        remaining = q[cursor:]
        if len(remaining) <= MAX_SEGMENT_CHARS:
            fragment = remaining.rstrip()
        else:
            choices = list(re.finditer(r'\s+', remaining[:MAX_SEGMENT_CHARS + 1]))
            if not choices:
                raise ValueError('model segment allowance would split an unbroken token')
            sentence = [match for match in choices
                        if match.start() >= MAX_SEGMENT_CHARS // 2
                        and remaining[match.start() - 1] in '.!?']
            boundary = (sentence or choices)[-1].start()
            fragment = remaining[:boundary]
        if not fragment:
            raise ValueError('empty model segment')
        result.append((False, fragment))
        cursor += len(fragment)
    if ''.join(fragment for _, fragment in result) != q:
        raise ValueError('model segmentation did not preserve the complete source')
    return result


def infer_segment(sp, translator, tokens, *, target=None):
    limit = min(MAX_SEGMENT_OUTPUT_TOKENS, max(64, 3 * len(tokens)))
    options = {}
    if isinstance(sp, M2M100Codec):
        options['target_prefix'] = [[sp.target_prefix(target)]]
    hypotheses = translator.translate_batch([tokens], beam_size=2,
        max_input_length=0, max_decoding_length=limit, return_end_token=True,
        **options)[0].hypotheses
    if len(hypotheses) != 1 or not hypotheses[0] or hypotheses[0][-1] != EOS:
        raise RuntimeError('translation did not reach EOS')
    if EOS in hypotheses[0][:-1] or len(hypotheses[0]) - 1 >= limit:
        raise RuntimeError('invalid output boundary')
    translated_tokens = hypotheses[0][:-1]
    if isinstance(sp, M2M100Codec):
        if len(translated_tokens) < 2 or translated_tokens[0] != sp.target_prefix(target):
            raise RuntimeError('M2M translation did not retain its required target prefix')
        translated_tokens = translated_tokens[1:]
    output = sp.decode(translated_tokens)
    if not output.strip() or len(output) > 200000 or '\x00' in output:
        raise RuntimeError('invalid translated text')
    output.encode('utf-8')
    return output, len(hypotheses[0]) - 1


def infer(sp, translator, q, source, target, *, cancelled=lambda: False):
    if (source, target) not in PAIRS:
        raise ValueError('unsupported explicit direction')
    if type(q) is not str or not q.strip() or len(q) > MAX_SOURCE_CHARS or '\x00' in q:
        raise ValueError('source outside text allowance')
    q.encode('utf-8')
    # Preflight the complete wire source before any inference. In particular,
    # segmentation must not hide a second language marker, EOS or oversized
    # request in a later fragment after an earlier fragment has already run.
    encoded_source(sp, q, target, source=source)
    prepared = []
    for literal, fragment in segments(q):
        tokens = None if literal else encoded_source(sp, fragment, target, source=source)
        if tokens is not None and len(tokens) > MAX_SEGMENT_TOKENS:
            raise ValueError('model segment token allowance exceeded; do not truncate')
        prepared.append((fragment, tokens))
    output, source_tokens, output_tokens = [], 0, 0
    for fragment, tokens in prepared:
        if cancelled():
            raise InterruptedError('translation client disconnected')
        if tokens is None:
            output.append(fragment)
            continue
        translated, count = infer_segment(sp, translator, tokens, target=target)
        if cancelled():
            raise InterruptedError('translation client disconnected')
        output.append(translated)
        source_tokens += len(tokens)
        output_tokens += count
        if output_tokens > MAX_OUTPUT_TOKENS:
            raise RuntimeError('aggregate output token allowance exceeded')
    result = ''.join(output)
    if not result.strip() or len(result) > 200000 or '\x00' in result:
        raise RuntimeError('invalid combined translated text')
    result.encode('utf-8')
    return result, source_tokens, output_tokens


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
    parser.add_argument('--model-family', choices=('madlad', 'm2m100', 'nllb'), default='madlad')
    parser.add_argument('--tokenizer', type=Path)
    parser.add_argument('--evidence', type=Path, required=True)
    parser.add_argument('--port', type=int, default=5000)
    args = parser.parse_args()
    import ctranslate2
    if args.model_family in ('m2m100', 'nllb'):
        if args.tokenizer is None:
            parser.error('--tokenizer is required for the explicit multilingual route')
        import os
        os.environ['HF_HUB_OFFLINE'] = '1'
        os.environ['TRANSFORMERS_OFFLINE'] = '1'
        os.environ['HF_HUB_DISABLE_TELEMETRY'] = '1'
        os.environ['USE_TORCH'] = '1'
        os.environ['USE_TF'] = '0'
        os.environ['USE_FLAX'] = '0'
        if args.model_family == 'nllb':
            from transformers import NllbTokenizer
            tokenizer = NllbTokenizer.from_pretrained(
                str(args.tokenizer), local_files_only=True, trust_remote_code=False,
                legacy_behaviour=False)
            sp = NllbCodec(tokenizer)
        else:
            from transformers import M2M100Tokenizer
            tokenizer = M2M100Tokenizer.from_pretrained(
                str(args.tokenizer), local_files_only=True, trust_remote_code=False)
            sp = M2M100Codec(tokenizer)
    else:
        if args.tokenizer is not None:
            parser.error('--tokenizer is only used by the explicit multilingual routes')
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
