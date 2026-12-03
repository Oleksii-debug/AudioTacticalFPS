"""Bounded MADLAD inference shared with the qualified RES-09 service.

No model loading, downloads, networking, jobs or source rewriting.
"""
import json
import re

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


def encoded_source(sp, q, target):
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


def infer_segment(sp, translator, tokens):
    limit = min(MAX_SEGMENT_OUTPUT_TOKENS, max(64, 3 * len(tokens)))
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
    encoded_source(sp, q, target)
    prepared = []
    for literal, fragment in segments(q):
        tokens = None if literal else encoded_source(sp, fragment, target)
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
        translated, count = infer_segment(sp, translator, tokens)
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

