"""MADLAD7 v2: sentence units and fixed bidirectional candidate scoring.

Pure inference policy. No model loading, downloads, reference answers,
source rewriting, output repair, random sampling or retry paths.
"""
import json
import math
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

# The existing application alias binds unchanged weights and outer geometry.
# Fresh v2 profiles and engine receipts distinguish this inference recipe.
MODEL_ALIAS = 'madlad7b-mt-bt-int8_float32-3a41f00-translation-v1'
PROFILE_ID = 'madlad7-local-v2'
PROFILE_NAME = 'Local MADLAD7 translation v2'
ENGINE = 'madlad7-ct2-cpu-v2'
PROTOCOL = 'madlad7b-ct2-translation/2'
RECIPE_ID = 'madlad7b-bt-sentence-beam4-dual-score-v2'
CANDIDATES = 4
MAX_REVERSE_INPUT_TOKENS = 1024
RECIPE = {
    'id': RECIPE_ID,
    'segmentation': 'sentence-first-existing-generic-boundaries-v2',
    'segment_characters': MAX_SEGMENT_CHARS,
    'segment_input_tokens': MAX_SEGMENT_TOKENS,
    'reverse_input_tokens': MAX_REVERSE_INPUT_TOKENS,
    'beam_size': CANDIDATES,
    'num_hypotheses': CANDIDATES,
    'max_input_length': 0,
    'return_end_token': True,
    'return_scores': True,
    'max_decoding_length': 'min(768,max(64,3*segment_input_tokens))',
    'forward_weight': 0.5,
    'reverse_weight': 0.5,
    'normalization': 'mean native per-token log-probabilities including one EOS',
    'tie_break': 'first original native candidate index',
    'scoring_batch_size': 1,
    'aggregate_selected_output_tokens': MAX_OUTPUT_TOKENS,
    'sampling': False,
    'output_repair': False,
}

# Generic EN/UK abbreviation and initial rules from the current APP016 outer
# splitter. These are boundary heuristics, not a full language parser.
_ABBREVIATIONS = frozenset((
    'mr', 'mrs', 'ms', 'dr', 'prof', 'sr', 'jr', 'st', 'etc', 'vs', 'no',
    'fig', 'vol', 'pp', 'inc', 'ltd', 'ім', 'вул', 'буд', 'кв', 'ст', 'рр',
    'тис', 'млн', 'млрд', 'грн', 'коп', 'див', 'напр', 'обл', 'рай', 'пл',
    'пров', 'просп', 'акад', 'проф', 'доц'))


def _sentence_end(value, start, end):
    while end > start and value[end - 1] in '"\'”’»)]}':
        end -= 1
    if end <= start or value[end - 1] not in '.!?…':
        return False
    if value[end - 1] != '.' or value[max(start, end - 3):end] == '...':
        return True
    match = re.search(r'([\w.]+)\.$', value[max(start, end - 40):end])
    if match is None:
        return True
    token = match.group(1).casefold()
    initials = token.split('.')
    return not (token in _ABBREVIATIONS
                or all(len(item) == 1 and item.isalpha() for item in initials))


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
    """Cover every character once, isolating each recognized sentence.

    Choose the first generic sentence/paragraph boundary even when the entire
    request is shorter than 200 characters. Only an oversized sentence falls
    back to a whole-word gap. All intervening whitespace stays literal.
    """
    result, cursor = [], 0
    while cursor < len(q):
        leading = re.match(r'\s+', q[cursor:])
        if leading:
            gap = leading[0]
            result.append((True, gap))
            cursor += len(gap)
            continue
        remaining = q[cursor:]
        choices = list(re.finditer(r'\s+', remaining[:MAX_SEGMENT_CHARS + 1]))
        boundary = None
        for gap in choices:
            whitespace = gap[0].replace('\r\n', '\n').replace('\r', '\n')
            if (whitespace.count('\n') >= 2 or '\u2029' in whitespace
                    or _sentence_end(remaining, 0, gap.start())):
                boundary = gap.start()
                break
        if boundary is None:
            if len(remaining) <= MAX_SEGMENT_CHARS:
                boundary = len(remaining.rstrip())
            elif choices:
                boundary = choices[-1].start()
            else:
                raise ValueError('model segment allowance would split an unbroken token')
        fragment = remaining[:boundary]
        if not fragment or len(fragment) > MAX_SEGMENT_CHARS:
            raise ValueError('empty or oversized model segment')
        result.append((False, fragment))
        cursor += len(fragment)
    if ''.join(fragment for _, fragment in result) != q:
        raise ValueError('model segmentation did not preserve the complete source')
    return result


def _check_cancelled(cancelled):
    if cancelled():
        raise InterruptedError('translation client disconnected')


def _pieces(value, *, maximum, label):
    if (type(value) is not list or not 0 < len(value) <= maximum
            or any(type(piece) is not str or not piece for piece in value)):
        raise RuntimeError(label + ' token shape differs')
    for piece in value:
        piece.encode('utf-8')
    return list(value)


def _probabilities(value, expected, label):
    if (type(value) is not list or len(value) != expected
            or any(type(number) not in (float, int) or not math.isfinite(number)
                   or number > 0 for number in value)):
        raise RuntimeError(label + ' log-probabilities differ')
    return list(value)


def _score(translator, source, target, *, cancelled):
    """The pinned CT2 scorer adds decoder-start and EOS to target itself."""
    _check_cancelled(cancelled)
    results = translator.score_batch([source], [target], max_batch_size=1,
        batch_type='examples', max_input_length=0, offset=0, asynchronous=False)
    _check_cancelled(cancelled)
    if type(results) is not list or len(results) != 1:
        raise RuntimeError('scoring result cardinality differs')
    tokens = _pieces(results[0].tokens, maximum=MAX_SEGMENT_OUTPUT_TOKENS,
                     label='scored target')
    if tokens != target + [EOS]:
        raise RuntimeError('scorer did not return exact target and one EOS')
    log_probs = _probabilities(results[0].log_probs, len(tokens), 'scored target')
    return {'tokens': tokens, 'log_probs': log_probs,
            'mean_log_probability': math.fsum(log_probs) / len(log_probs)}


def infer_segment(sp, translator, q, source, target, tokens, *,
                  cancelled=lambda: False, observe=lambda _: None):
    limit = min(MAX_SEGMENT_OUTPUT_TOKENS, max(64, 3 * len(tokens)))
    _check_cancelled(cancelled)
    results = translator.translate_batch([tokens], beam_size=CANDIDATES,
        num_hypotheses=CANDIDATES, max_input_length=0,
        max_decoding_length=limit, return_end_token=True, return_scores=True)
    _check_cancelled(cancelled)
    if type(results) is not list or len(results) != 1:
        raise RuntimeError('translation result cardinality differs')
    hypotheses = results[0].hypotheses
    if type(hypotheses) is not list or len(hypotheses) != CANDIDATES:
        raise RuntimeError('translation did not return all four candidates')
    native_scores = _probabilities(results[0].scores, CANDIDATES, 'native beam')
    # Score targets omit language marker and EOS. The actual model config
    # chooses decoder_start='<unk>'; the pinned native scorer adds it itself.
    reverse_target = _pieces(sp.encode(q, out_type=str),
                             maximum=MAX_SEGMENT_TOKENS, label='reverse target')
    if EOS in reverse_target or any(re.fullmatch(r'<2[A-Za-z0-9_-]+>', t)
                                    for t in reverse_target):
        raise RuntimeError('reverse target contains a control marker')
    candidates = []
    # Validate every complete candidate and reverse frame before any scoring.
    for index, hypothesis in enumerate(hypotheses):
        hypothesis = _pieces(hypothesis, maximum=MAX_SEGMENT_OUTPUT_TOKENS,
                             label='candidate')
        if (hypothesis[-1] != EOS or EOS in hypothesis[:-1]
                or len(hypothesis) - 1 >= limit):
            raise RuntimeError('candidate did not finish at a valid EOS boundary')
        output = sp.decode(hypothesis[:-1])
        if type(output) is not str or not output.strip() or len(output) > 200000 or '\x00' in output:
            raise RuntimeError('invalid candidate text')
        output.encode('utf-8')
        reverse_source = encoded_source(sp, output, source)
        if len(reverse_source) > MAX_REVERSE_INPUT_TOKENS:
            raise RuntimeError('reverse input exceeds scoring allowance')
        candidates.append({'index': index, 'hypothesis': hypothesis,
            'text': output, 'native_beam_score': native_scores[index],
            'reverse_source_tokens': reverse_source})
    for row in candidates:
        forward = _score(translator, tokens, row['hypothesis'][:-1], cancelled=cancelled)
        reverse = _score(translator, row['reverse_source_tokens'], reverse_target,
                         cancelled=cancelled)
        row['forward'] = forward
        row['reverse'] = reverse
        row['selection_score'] = (0.5 * forward['mean_log_probability']
                                  + 0.5 * reverse['mean_log_probability'])
    _check_cancelled(cancelled)
    selected = max(range(CANDIDATES),
                   key=lambda index: (candidates[index]['selection_score'], -index))
    observe({'phase': 'candidate_selection', 'recipe': RECIPE_ID,
        'source': q, 'source_language': source, 'target_language': target,
        'source_tokens': list(tokens), 'reverse_target_tokens': reverse_target,
        'max_decoding_length': limit, 'candidates': candidates,
        'selected_index': selected})
    _check_cancelled(cancelled)
    chosen = candidates[selected]
    return chosen['text'], len(chosen['hypothesis']) - 1


def infer(sp, translator, q, source, target, *, cancelled=lambda: False,
          observe=lambda _: None):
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
        translated, count = infer_segment(sp, translator, fragment, source, target,
                                          tokens, cancelled=cancelled, observe=observe)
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

