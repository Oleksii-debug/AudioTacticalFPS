"""Bounded bilingual Marian pair core, source-only and unqualified.

No acquisition, model loading, networking, source rewriting or model fallback.
The owner supplies two exact local tokenizer/translator pairs. This module
uses the existing generic q/source/target/format=text application contract.
"""
import json
import re

CATALOG = [{'code': 'en', 'name': 'English', 'targets': ['uk']},
           {'code': 'uk', 'name': 'Ukrainian', 'targets': ['en']}]
PAIRS = frozenset({('en', 'uk'), ('uk', 'en')})
PROTOCOL = 'opus-marian-pair-ct2/1'
BEAMS = {('en', 'uk'): 4, ('uk', 'en'): 6}
MAX_BODY = 65536
MAX_SOURCE_CHARS = 4500
MAX_INPUT_TOKENS = 512
MAX_OUTPUT_TOKENS = 4096
MAX_SEGMENT_CHARS = 1024
MAX_SEGMENT_OUTPUT_TOKENS = 512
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


def source_tokens(tokenizer, q):
    ids = tokenizer.encode(q, add_special_tokens=True, truncation=False)
    if (type(ids) is not list or not ids or any(type(i) is not int for i in ids)
            or ids[-1] != tokenizer.eos_token_id
            or tokenizer.eos_token_id in ids[:-1]
            or tokenizer.pad_token_id in ids):
        raise ValueError('invalid explicit Marian source boundary')
    tokens = tokenizer.convert_ids_to_tokens(ids)
    if (type(tokens) is not list or len(tokens) != len(ids)
            or any(type(token) is not str or not token for token in tokens)
            or tokens[-1] != EOS or EOS in tokens[:-1]):
        raise ValueError('invalid Marian source token mapping')
    return tokens


def prepared_segments(tokenizer, q):
    # Validate the complete wire source before any translation. An EOS/control
    # token in a later fragment must not be discovered after an earlier POST unit.
    source_tokens(tokenizer, q)
    result, cursor = [], 0
    while cursor < len(q):
        leading = re.match(r'\s+', q[cursor:])
        if leading:
            gap = leading[0]
            result.append((gap, None))
            cursor += len(gap)
            continue
        remaining = q[cursor:]
        candidates = [m.start() for m in re.finditer(r'\s+', remaining[:MAX_SEGMENT_CHARS + 1])]
        if len(remaining.rstrip()) <= MAX_SEGMENT_CHARS:
            candidates.append(len(remaining.rstrip()))
        chosen = None
        for boundary in sorted(set(candidates), reverse=True):
            fragment = remaining[:boundary]
            if not fragment or fragment[-1].isspace():
                continue
            tokens = source_tokens(tokenizer, fragment)
            if 1 < len(tokens) <= MAX_INPUT_TOKENS:
                chosen = (fragment, tokens)
                break
        if chosen is None:
            raise ValueError('model allowance would split an unbroken token; do not truncate')
        result.append(chosen)
        cursor += len(chosen[0])
    if ''.join(fragment for fragment, _ in result) != q:
        raise ValueError('Marian segmentation did not preserve the complete source')
    return result


def infer_segment(tokenizer, translator, tokens, pair):
    results = translator.translate_batch(
        [tokens], beam_size=BEAMS[pair], patience=1, num_hypotheses=1,
        length_penalty=1, coverage_penalty=0, repetition_penalty=1,
        no_repeat_ngram_size=0, sampling_topk=1, sampling_topp=1,
        sampling_temperature=1, replace_unknowns=False,
        max_input_length=0, max_decoding_length=MAX_SEGMENT_OUTPUT_TOKENS,
        return_end_token=True)
    if len(results) != 1:
        raise RuntimeError('unexpected Marian result count')
    hypotheses = results[0].hypotheses
    if (len(hypotheses) != 1 or not hypotheses[0] or hypotheses[0][-1] != EOS
            or EOS in hypotheses[0][:-1]
            or len(hypotheses[0]) > MAX_SEGMENT_OUTPUT_TOKENS):
        raise RuntimeError('Marian translation did not finish at one real EOS')
    tokens_out = hypotheses[0][:-1]
    if any(type(token) is not str or not token or token == tokenizer.pad_token
           for token in tokens_out):
        raise RuntimeError('invalid Marian target token')
    ids = tokenizer.convert_tokens_to_ids(tokens_out)
    if (type(ids) is not list or len(ids) != len(tokens_out)
            or any(type(i) is not int for i in ids)):
        raise RuntimeError('invalid Marian target mapping')
    output = tokenizer.decode(ids, skip_special_tokens=False,
                              clean_up_tokenization_spaces=False,
                              use_source_tokenizer=False)
    if type(output) is not str or not output.strip() or len(output) > 200000 or '\x00' in output:
        raise RuntimeError('invalid translated text')
    output.encode('utf-8')
    return output, len(tokens_out)


def infer(tokenizers, translators, q, source, target, *, cancelled=lambda: False):
    pair = (source, target)
    if pair not in PAIRS or set(tokenizers) != PAIRS or set(translators) != PAIRS:
        raise ValueError('the exact bilingual pair is required')
    if type(q) is not str or not q.strip() or len(q) > MAX_SOURCE_CHARS or '\x00' in q:
        raise ValueError('source outside text allowance')
    q.encode('utf-8')
    tokenizer, translator = tokenizers[pair], translators[pair]
    prepared = prepared_segments(tokenizer, q)
    output, input_count, output_count = [], 0, 0
    for fragment, tokens in prepared:
        if cancelled():
            raise InterruptedError('translation client disconnected')
        if tokens is None:
            output.append(fragment)
            continue
        translated, count = infer_segment(tokenizer, translator, tokens, pair)
        if cancelled():
            raise InterruptedError('translation client disconnected')
        output.append(translated)
        input_count += len(tokens)
        output_count += count
        if output_count > MAX_OUTPUT_TOKENS:
            raise RuntimeError('aggregate output token allowance exceeded')
    result = ''.join(output)
    if not result.strip() or len(result) > 200000 or '\x00' in result:
        raise RuntimeError('invalid combined translated text')
    result.encode('utf-8')
    return result, input_count, output_count
