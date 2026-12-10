"""Unactivated P8 instruction-aware complete query/window causal scorer.

One frozen local derivation of the official Qwen3 reranker returns only the final
no/yes logits. This module changes no historical/default ranker, downloads no
resource, generates no text and supplies no runtime cutoff or quality approval.
"""
from contextlib import ExitStack, contextmanager
from hashlib import sha256
import importlib.metadata
import math
import os
from pathlib import Path
import stat
import struct

from . import semantic_p8_registry as registry

MAX_PAIRS = 4
MAX_PAIR_TOKENS = 512
MAX_TEXT_CHARACTERS = 200_000
VOCABULARY_SIZE = 151669
RUNTIME_VERSIONS = {'onnxruntime': '1.32.0', 'tokenizers': '0.23.3', 'numpy': '2.3.5'}

NO_TOKEN_ID = 2152
YES_TOKEN_ID = 9693
LAYERS = 28
KV_HEADS = 8
HEAD_DIM = 128
OUTPUT_NAME = '__res11_p8_no_yes__logits'
INSTRUCTION = (
    'Determine whether the document is directly relevant to the whole query or topic, '
    'including its subject and requested relation. Shared vocabulary alone is insufficient. '
    'Relevant evidence may be partial or may contradict the query.'
)
PREFIX = (
    '<|im_start|>system\nJudge whether the Document meets the requirements based on the Query '
    'and the Instruct provided. Note that the answer can only be "yes" or "no".<|im_end|>\n'
    '<|im_start|>user\n'
)
SUFFIX = '<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n'
PAST_NAMES = tuple('past_key_values.%d.%s' % (layer, kind)
                   for layer in range(LAYERS) for kind in ('key', 'value'))


def descriptor():
    """Pure frozen scoring identity; no native package, resource read or cutoff."""
    return {
        'schema': 'carr-p8-causal-no-yes-pair-scorer/1',
        'model_manifest_sha256': registry.manifest_identity(),
        'score': 'float64(yes_logit)-float64(no_logit); no sigmoid or generated token',
        'logit_output_order': ['no', 'yes'],
        'scoring_token_ids': {'no': NO_TOKEN_ID, 'yes': YES_TOKEN_ID},
        'pair_order': ['complete original query', 'one complete exact source window'],
        'instruction': INSTRUCTION,
        'instruction_sha256': sha256(INSTRUCTION.encode('utf-8')).hexdigest(),
        'template': {
            'official_revision': registry.OFFICIAL_REVISION,
            'prefix': PREFIX,
            'body': '<Instruct>: {instruction}\n<Query>: {complete_query}\n<Document>: {complete_window}',
            'suffix': SUFFIX,
            'encoding': 'Separately encode complete prefix, whole formatted body, suffix with add_special_tokens=False; concatenate without truncation or padding.',
            'prefix_sha256': sha256(PREFIX.encode('utf-8')).hexdigest(),
            'suffix_sha256': sha256(SUFFIX.encode('utf-8')).hexdigest(),
        },
        'truncation': 'FORBIDDEN; reject an over-budget complete template before inference',
        'padding': 'NONE; native batch is exactly one complete pair',
        'maximum_pair_tokens_including_specials': MAX_PAIR_TOKENS,
        'maximum_pairs_per_admission': MAX_PAIRS,
        'native_batch': 1,
        'native_execution': 'CPUExecutionProvider; sequential; intra_threads=2; inter_threads=1',
        'runtime_versions': dict(RUNTIME_VERSIONS),
        'causal_inputs': {
            'input_ids': 'int64[1,N]',
            'attention_mask': 'int64[1,N], all ones',
            'position_ids': 'int64[1,N], zero through N-1',
            'past_key_values': '56 fresh float32[1,8,0,128] tensors for each independent complete pair',
        },
        'native_calls_per_pair': 1,
        'generated_tokens': 0,
        'pair_score_cache': 'NONE; existing whole-query embedding cache remains separate',
        'receipt': 'Complete-template token counts, diagnostic separate query/source counts, exact input_ids little-endian int64 SHA256, raw float32 no/yes and their binary64 difference.',
        'development_only': True,
        'production_activation': False,
        'quality_acceptance': 'NOT_ASSESSED',
    }


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _unlinked_directory(path):
    info = path.lstat()
    _require(stat.S_ISDIR(info.st_mode) and not stat.S_ISLNK(info.st_mode)
             and not getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT,
             'P8 resources require unlinked local directories.')
    return info.st_dev, info.st_ino


def _inventory(root):
    expected = {row['local'] for row in registry.manifest()['files']}
    found = set()
    with os.scandir(root) as entries:
        for entry in entries:
            _require(entry.name in expected and entry.name not in found,
                     'Unexpected P8 resource file.')
            found.add(entry.name)
    _require(found == expected, 'Incomplete P8 resource bundle.')


@contextmanager
def verified_bundle(directory):
    """Keep authenticated file handles live across native loading; no network.

    Like the existing MiniLM loader, this requires a private quiescent resource
    directory. A file digest does not defend against a concurrent hostile writer.
    """
    from .audio.jobs import file_identity, verified_reader

    registry.assert_sealed()
    root = Path(directory).absolute()
    _require('..' not in root.parts, 'P8 resource parent traversal is forbidden.')
    ancestors = (*reversed(root.parents), root)
    directories = tuple(_unlinked_directory(path) for path in ancestors)
    _inventory(root)
    with ExitStack() as readers:
        identities = {}
        for row in registry.manifest()['files']:
            path = root / row['local']
            info = path.lstat()
            _require(stat.S_ISREG(info.st_mode) and not stat.S_ISLNK(info.st_mode)
                     and info.st_nlink == 1 and 0 < info.st_size <= row['maximum_bytes']
                     and (row['bytes'] is None or info.st_size == row['bytes'])
                     and not getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT,
                     'P8 resource must be an exact-size regular unlinked file: ' + row['local'])
            identity = file_identity(info)
            stream = readers.enter_context(verified_reader(path, expected_identity=identity))
            digest = sha256()
            remaining = info.st_size
            while remaining:
                block = stream.read(min(remaining, 1024 * 1024))
                _require(bool(block), 'P8 resource shortened while hashing.')
                remaining -= len(block)
                digest.update(block)
            _require(not stream.read(1) and digest.hexdigest() == row['sha256'],
                     'P8 resource SHA256 mismatch: ' + row['local'])
            identities[row['local']] = identity
        yield root
        _inventory(root)
        _require(tuple(_unlinked_directory(path) for path in ancestors) == directories,
                 'P8 resource directories changed during loading.')
        _require(all(file_identity((root / name).lstat()) == identity
                     for name, identity in identities.items()),
                 'P8 resource identity changed during loading.')


def verify_bundle(directory):
    with verified_bundle(directory) as root:
        return root


def _text(value):
    _require(type(value) is str and bool(value) and len(value) <= MAX_TEXT_CHARACTERS
             and '\x00' not in value, 'Invalid complete P8 input text.')
    value.encode('utf-8', errors='strict')


def _ids(encoding):
    ids = encoding.ids
    _require(not encoding.overflowing and type(ids) is list and bool(ids)
             and all(type(value) is int and 0 <= value < VOCABULARY_SIZE for value in ids),
             'Invalid or overflowing P8 token IDs.')
    _require(encoding.attention_mask == [1] * len(ids)
             and all(type(value) is int for value in encoding.attention_mask)
             and encoding.type_ids == [0] * len(ids)
             and all(type(value) is int for value in encoding.type_ids),
             'P8 token masks must cover the complete unpadded input.')
    return ids


def encode_pair(tokenizer, query, source, *, check=lambda: None):
    """Use the official full prefix/body/suffix recipe without pair truncation.

    Query and source strings remain exact inside one jointly tokenized body.
    Their separately measured token counts are diagnostic only: BPE merges across
    formatting boundaries need not equal a sum of isolated component counts.
    """
    check()
    _text(query)
    _text(source)
    _require(tokenizer.truncation is None and tokenizer.padding is None,
             'P8 requires an untruncated unpadded tokenizer.')
    body = '<Instruct>: ' + INSTRUCTION + '\n<Query>: ' + query + '\n<Document>: ' + source
    encodings = []
    for text in (PREFIX, body, SUFFIX, query, source):
        encodings.append(tokenizer.encode(text, add_special_tokens=False))
        check()
    _require(tokenizer.truncation is None and tokenizer.padding is None,
             'P8 tokenizer policy changed while encoding.')
    prefix_ids, body_ids, suffix_ids, query_ids, source_ids = map(_ids, encodings)
    pair_ids = prefix_ids + body_ids + suffix_ids
    _require(len(pair_ids) <= MAX_PAIR_TOKENS, 'Complete P8 template exceeds 512 tokens; truncation is forbidden.')
    check()
    return {
        'input_ids': pair_ids, 'attention_mask': [1] * len(pair_ids),
        'position_ids': list(range(len(pair_ids))),
        'prefix_tokens': len(prefix_ids), 'body_tokens': len(body_ids),
        'suffix_tokens': len(suffix_ids), 'pair_tokens': len(pair_ids),
        'query_tokens': len(query_ids), 'source_tokens': len(source_ids),
        'input_ids_sha256': sha256(struct.pack('<' + 'q' * len(pair_ids), *pair_ids)).hexdigest(),
    }


def validate_graph_contract(value):
    """Require the actual immutable 59-input causal graph and its two-logit head."""
    _require(type(value) is dict and set(value) == {'inputs', 'outputs', 'providers'},
             'Invalid P8 graph metadata envelope.')
    expected = registry.graph_contract()
    for group in ('inputs', 'outputs'):
        observed_rows, expected_rows = value[group], expected[group]
        _require(type(observed_rows) is list and len(observed_rows) == len(expected_rows),
                 'Unexpected P8 graph tensor inventory.')
        for observed, wanted in zip(observed_rows, expected_rows):
            _require(type(observed) is dict and set(observed) == {'name', 'type', 'shape'}
                     and type(observed['name']) is str and observed['name'] == wanted['name']
                     and type(observed['type']) is str and observed['type'] == wanted['type']
                     and type(observed['shape']) is list and len(observed['shape']) == len(wanted['shape'])
                     and all(type(actual) is type(frozen) and actual == frozen
                             for actual, frozen in zip(observed['shape'], wanted['shape'])),
                     'P8 graph tensor name, type or complete dynamic shape changed.')
    _require(value['providers'] == ['CPUExecutionProvider'], 'P8 requires CPU-only execution.')
    return value


def _graph_contract(session):
    return validate_graph_contract({
        'inputs': [{'name': row.name, 'type': row.type, 'shape': row.shape} for row in session.get_inputs()],
        'outputs': [{'name': row.name, 'type': row.type, 'shape': row.shape} for row in session.get_outputs()],
        'providers': session.get_providers()})


def _native_feed(item, np):
    """Every independent complete pair starts with genuinely empty fresh caches."""
    feed = {name: np.asarray([item[name]], dtype=np.int64)
            for name in ('input_ids', 'attention_mask', 'position_ids')}
    feed.update({name: np.zeros((1, KV_HEADS, 0, HEAD_DIM), dtype=np.float32) for name in PAST_NAMES})
    return feed


class P8PairScorer:
    """Explicit local derived engine; no installation, network, export or generation."""

    def __init__(self, directory):
        _require({name: importlib.metadata.version(name) for name in RUNTIME_VERSIONS}
                 == RUNTIME_VERSIONS, 'P8 requires the already pinned inference dependencies.')
        self.session = None
        self.tokenizer = None
        with verified_bundle(directory) as root:
            from tokenizers import Tokenizer
            tokenizer = Tokenizer.from_file(str(root / 'tokenizer.json'))
            _require(tokenizer.truncation is None and tokenizer.padding is None,
                     'P8 publisher tokenizer must remain untruncated and unpadded.')
            _require(tokenizer.token_to_id('no') == NO_TOKEN_ID
                     and tokenizer.token_to_id('yes') == YES_TOKEN_ID,
                     'P8 official no/yes scoring token identities changed.')
            from .offline_policy import disable_native_telemetry
            ort = disable_native_telemetry()
            options = ort.SessionOptions()
            options.intra_op_num_threads = 2
            options.inter_op_num_threads = 1
            options.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
            options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
            options.log_severity_level = 3
            session = ort.InferenceSession(str(root / registry.GRAPH_LOCAL),
                                           sess_options=options, providers=['CPUExecutionProvider'])
            graph_contract = _graph_contract(session)
        self.directory = root
        self.session, self.tokenizer = session, tokenizer
        self.graph_contract = graph_contract

    def score_pairs(self, pairs, *, check=lambda: None):
        """Validate all complete inputs before at most four serial single-pair calls."""
        check()
        _require(self.session is not None and self.tokenizer is not None, 'P8 scorer is closed.')
        _require(type(pairs) in (tuple, list) and 1 <= len(pairs) <= MAX_PAIRS,
                 'P8 admits one to four explicit query/window pairs.')
        for pair in pairs:
            _require(type(pair) in (tuple, list) and len(pair) == 2, 'Invalid P8 pair shape.')
        encoded = [encode_pair(self.tokenizer, *pair, check=check) for pair in pairs]
        import numpy as np
        results = []
        for item in encoded:
            check()
            feed = _native_feed(item, np)
            native_ids_hash = sha256(feed['input_ids'].astype('<i8', copy=False).tobytes(order='C')).hexdigest()
            _require(native_ids_hash == item['input_ids_sha256'], 'P8 native input IDs differ from the complete encoding.')
            output = self.session.run([OUTPUT_NAME], feed)
            check()
            _require(type(output) is list and len(output) == 1 and isinstance(output[0], np.ndarray)
                     and output[0].dtype == np.dtype('float32') and output[0].shape == (1, 2),
                     'P8 graph returned an invalid no/yes tensor.')
            no_logit, yes_logit = float(output[0][0, 0]), float(output[0][0, 1])
            _require(math.isfinite(no_logit) and math.isfinite(yes_logit),
                     'P8 graph returned a nonfinite raw logit.')
            score = yes_logit - no_logit
            _require(math.isfinite(score), 'P8 binary64 logit difference is nonfinite.')
            result = {key: item[key] for key in (
                'query_tokens', 'source_tokens', 'prefix_tokens', 'body_tokens',
                'suffix_tokens', 'pair_tokens', 'input_ids_sha256')}
            result.update(score=score, no_logit=no_logit, yes_logit=yes_logit,
                          no_logit_f32_hex=struct.pack('<f', no_logit).hex(),
                          yes_logit_f32_hex=struct.pack('<f', yes_logit).hex())
            results.append(result)
        check()
        return results

    def close(self):
        # Native process isolation/exit remains an external qualification gate.
        self.session = None
        self.tokenizer = None


def admit_same_anchor(query, scored, by_key, scorer, cutoff, *, selected_edition, check=lambda: None):
    """Pure candidate seam for later explicitly qualified runtime integration.

    This does not alter rank ordering or run the old atom/context gates. A future
    frozen profile must supply the single qualified cutoff; there is no default
    cutoff and no caller-facing production threshold knob in this experiment.
    """
    check()
    _require(type(cutoff) in (int, float) and math.isfinite(cutoff), 'Invalid P8 calibrated cutoff.')
    _require(type(selected_edition) is bool, 'Explicit P8 scope intent required.')
    _require(type(scored) in (tuple, list) and len(scored) <= 500 and type(by_key) is dict,
             'Invalid bounded P8 anchor candidate scope.')
    seen = set()
    for pair in scored:
        _require(type(pair) in (tuple, list) and len(pair) == 2, 'Invalid P8 scored anchor.')
        key, score = pair
        _require(key in by_key and key not in seen and type(score) in (int, float)
                 and math.isfinite(score) and -1.000001 <= score <= 1.000001,
                 'Invalid or repeated P8 scored source anchor.')
        seen.add(key)
    _require(seen == set(by_key), 'P8 anchor scope and exact source table differ.')
    floor = .25 if selected_edition else .435
    anchors = [(key, value) for key, value in sorted(scored, key=lambda pair: (-pair[1], pair[0]))
               if value >= floor][:MAX_PAIRS]
    check()
    if not anchors:
        return False
    values = scorer.score_pairs([(query, by_key[key]) for key, _ in anchors], check=check)
    _require(type(values) is list and len(values) == len(anchors), 'P8 anchor result count mismatch.')
    for value in values:
        _require(type(value) is dict and type(value.get('score')) in (int, float)
                 and math.isfinite(value['score']), 'Invalid P8 joint anchor score.')
    check()
    return any(value['score'] >= cutoff for value in values)
