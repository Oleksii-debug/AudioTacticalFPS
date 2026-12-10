"""Unactivated P7 joint query/window scorer for one frozen development experiment.

This module does not replace the P3 default or P4/P5/P6 historical rankers. It loads
only the separately authenticated publisher UINT8 graph and complete tokenizer.
The scalar is a ranking logit, not a probability or factual verification.
"""
from contextlib import ExitStack, contextmanager
from hashlib import sha256
import importlib.metadata
import math
import os
from pathlib import Path
import stat

from . import semantic_p7_registry as registry

MAX_PAIRS = 4
MAX_PAIR_TOKENS = 512
MAX_TEXT_CHARACTERS = 200_000
VOCABULARY_SIZE = 250048
RUNTIME_VERSIONS = {'onnxruntime': '1.32.0', 'tokenizers': '0.23.3', 'numpy': '2.3.5'}


def descriptor():
    """Pure identity; neither imports an inference package nor reads resources."""
    return {
        'schema': 'carr-p7-joint-pair-scorer/1',
        'model_manifest_sha256': registry.manifest_identity(),
        'score': 'publisher single LABEL_0 raw ranking logit; identity activation',
        'pair_order': ['complete original query', 'one complete exact source window'],
        'template': '<s> query </s></s> window </s>',
        'truncation': 'FORBIDDEN; reject an over-budget complete pair before inference',
        'padding': 'NONE; native batch is exactly one pair',
        'maximum_pair_tokens_including_specials': MAX_PAIR_TOKENS,
        'maximum_pairs_per_admission': MAX_PAIRS,
        'native_batch': 1,
        'native_execution': 'CPUExecutionProvider; sequential; intra_threads=2; inter_threads=1',
        'runtime_versions': dict(RUNTIME_VERSIONS),
        'pair_score_cache': 'NONE; existing whole-query embedding cache remains separate',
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
             'P7 resources require unlinked local directories.')
    return info.st_dev, info.st_ino


def _inventory(root):
    expected = {row['local'] for row in registry.manifest()['files']}
    found = set()
    with os.scandir(root) as entries:
        for entry in entries:
            _require(entry.name in expected and entry.name not in found,
                     'Unexpected P7 resource file.')
            found.add(entry.name)
    _require(found == expected, 'Incomplete P7 resource bundle.')


@contextmanager
def verified_bundle(directory):
    """Keep authenticated file handles live across native loading; no network.

    Like the existing MiniLM loader, this requires a private quiescent resource
    directory. A file digest does not defend against a concurrent hostile writer.
    """
    from .audio.jobs import file_identity, verified_reader

    registry.assert_sealed()
    root = Path(directory).absolute()
    _require('..' not in root.parts, 'P7 resource parent traversal is forbidden.')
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
                     'P7 resource must be an exact-size regular unlinked file: ' + row['local'])
            identity = file_identity(info)
            stream = readers.enter_context(verified_reader(path, expected_identity=identity))
            digest = sha256()
            remaining = info.st_size
            while remaining:
                block = stream.read(min(remaining, 1024 * 1024))
                _require(bool(block), 'P7 resource shortened while hashing.')
                remaining -= len(block)
                digest.update(block)
            _require(not stream.read(1) and digest.hexdigest() == row['sha256'],
                     'P7 resource SHA256 mismatch: ' + row['local'])
            identities[row['local']] = identity
        yield root
        _inventory(root)
        _require(tuple(_unlinked_directory(path) for path in ancestors) == directories,
                 'P7 resource directories changed during loading.')
        _require(all(file_identity((root / name).lstat()) == identity
                     for name, identity in identities.items()),
                 'P7 resource identity changed during loading.')


def verify_bundle(directory):
    with verified_bundle(directory) as root:
        return root


def _text(value):
    _require(type(value) is str and bool(value) and len(value) <= MAX_TEXT_CHARACTERS
             and '\x00' not in value, 'Invalid complete P7 input text.')
    value.encode('utf-8', errors='strict')


def _ids(encoding):
    ids = encoding.ids
    _require(not encoding.overflowing and type(ids) is list and bool(ids)
             and all(type(value) is int and 0 <= value < VOCABULARY_SIZE for value in ids),
             'Invalid or overflowing P7 token IDs.')
    _require(encoding.attention_mask == [1] * len(ids)
             and all(type(value) is int for value in encoding.attention_mask)
             and encoding.type_ids == [0] * len(ids)
             and all(type(value) is int for value in encoding.type_ids),
             'P7 token masks must cover the complete unpadded input.')
    return ids


def encode_pair(tokenizer, query, source, *, check=lambda: None):
    """Validate full pair equality against separately complete component IDs.

    Raw spelling, order, punctuation, numbers and negation are passed unchanged.
    The publisher tokenizer performs its original normalization; no additional
    lowercasing, instruction prefix, query rewriting or stop-word removal occurs.
    """
    check()
    _text(query)
    _text(source)
    _require(tokenizer.truncation is None and tokenizer.padding is None,
             'P7 requires an untruncated unpadded tokenizer.')
    query_encoding = tokenizer.encode(query, add_special_tokens=False)
    check()
    source_encoding = tokenizer.encode(source, add_special_tokens=False)
    check()
    pair_encoding = tokenizer.encode(query, source, add_special_tokens=True)
    check()
    _require(tokenizer.truncation is None and tokenizer.padding is None,
             'P7 tokenizer policy changed while encoding.')
    query_ids, source_ids, pair_ids = map(_ids, (query_encoding, source_encoding, pair_encoding))
    expected = [0, *query_ids, 2, 2, *source_ids, 2]
    _require(pair_ids == expected, 'Publisher P7 pair template changed or lost input tokens.')
    _require(pair_encoding.sequence_ids == [None, *([0] * len(query_ids)), None, None,
                                            *([1] * len(source_ids)), None],
             'P7 query and source sequence identity changed.')
    _require(len(pair_ids) <= MAX_PAIR_TOKENS, 'Complete P7 pair exceeds 512 tokens; truncation is forbidden.')
    check()
    return {'input_ids': pair_ids, 'attention_mask': [1] * len(pair_ids),
            'token_type_ids': [0] * len(pair_ids), 'query_tokens': len(query_ids),
            'source_tokens': len(source_ids), 'pair_tokens': len(pair_ids)}


def validate_graph_contract(value):
    """Pure graph ABI check, also used to validate retained first-run receipts."""
    _require(type(value) is dict and set(value) == {'inputs', 'outputs', 'providers'},
             'Invalid P7 graph metadata envelope.')
    inputs, outputs = value['inputs'], value['outputs']
    _require(type(inputs) is list and type(outputs) is list
             and all(type(row) is dict and set(row) == {'name', 'type', 'shape'}
                     and type(row['name']) is str and type(row['type']) is str
                     and type(row['shape']) is list for row in inputs + outputs),
             'Invalid P7 tensor metadata envelope.')
    names = [row['name'] for row in inputs]
    _require(len(names) == len(set(names)) and set(names) in (
        {'input_ids', 'attention_mask'}, {'input_ids', 'attention_mask', 'token_type_ids'}),
        'Unexpected required P7 graph inputs.')
    for row in inputs:
        _require(row['type'] == 'tensor(int64)' and len(row['shape']) == 2
                 and all(value is None or type(value) is str or type(value) is int and value > 0
                         for value in row['shape']), 'Invalid P7 input tensor metadata.')
        _require(not isinstance(row['shape'][0], int) or row['shape'][0] == 1,
                 'P7 graph does not accept the fixed single-pair batch.')
        _require(not isinstance(row['shape'][1], int), 'P7 graph must accept complete variable-length pairs.')
    _require(len(outputs) == 1 and outputs[0]['name'] == 'logits'
             and outputs[0]['type'] == 'tensor(float)' and len(outputs[0]['shape']) == 2
             and type(outputs[0]['shape'][1]) is int and outputs[0]['shape'][1] == 1
             and (outputs[0]['shape'][0] is None or type(outputs[0]['shape'][0]) is str
                  or type(outputs[0]['shape'][0]) is int and outputs[0]['shape'][0] == 1),
             'P7 requires one raw scalar classification logit.')
    _require(value['providers'] == ['CPUExecutionProvider'], 'P7 requires CPU-only execution.')
    return value


def _graph_contract(session):
    return validate_graph_contract({
        'inputs': [{'name': row.name, 'type': row.type, 'shape': row.shape} for row in session.get_inputs()],
        'outputs': [{'name': row.name, 'type': row.type, 'shape': row.shape} for row in session.get_outputs()],
        'providers': session.get_providers()})


class P7PairScorer:
    """Explicit local candidate engine; construction neither installs nor downloads."""

    def __init__(self, directory):
        _require({name: importlib.metadata.version(name) for name in RUNTIME_VERSIONS}
                 == RUNTIME_VERSIONS, 'P7 requires the already pinned inference dependencies.')
        self.session = None
        self.tokenizer = None
        with verified_bundle(directory) as root:
            from .offline_policy import disable_native_telemetry
            ort = disable_native_telemetry()
            from tokenizers import Tokenizer
            options = ort.SessionOptions()
            options.intra_op_num_threads = 2
            options.inter_op_num_threads = 1
            options.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
            options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
            options.log_severity_level = 3
            session = ort.InferenceSession(str(root / registry.GRAPH_LOCAL),
                                           sess_options=options, providers=['CPUExecutionProvider'])
            graph_contract = _graph_contract(session)
            tokenizer = Tokenizer.from_file(str(root / 'tokenizer.json'))
            tokenizer.no_truncation()
            tokenizer.no_padding()
        self.directory = root
        self.session, self.tokenizer = session, tokenizer
        self.graph_contract = graph_contract

    def score_pairs(self, pairs, *, check=lambda: None):
        """Score at most four pairs, serially, with no batch-dependent quantization.

        Validate every complete input before the first native call. No cache can
        hide a changed query, window, resource identity or invalid later pair.
        """
        check()
        _require(self.session is not None and self.tokenizer is not None, 'P7 scorer is closed.')
        _require(type(pairs) in (tuple, list) and 1 <= len(pairs) <= MAX_PAIRS,
                 'P7 admits one to four explicit query/window pairs.')
        for pair in pairs:
            _require(type(pair) in (tuple, list) and len(pair) == 2, 'Invalid P7 pair shape.')
        encoded = [encode_pair(self.tokenizer, *pair, check=check) for pair in pairs]
        import numpy as np
        names = [row['name'] for row in self.graph_contract['inputs']]
        results = []
        for item in encoded:
            check()
            feed = {name: np.asarray([item[name]], dtype=np.int64) for name in names}
            output = self.session.run(['logits'], feed)
            check()
            _require(type(output) is list and len(output) == 1 and isinstance(output[0], np.ndarray)
                     and output[0].dtype == np.dtype('float32') and output[0].shape == (1, 1),
                     'P7 graph returned an invalid scalar tensor.')
            value = float(output[0][0, 0])
            _require(math.isfinite(value), 'P7 graph returned a nonfinite logit.')
            results.append({'score': value, 'query_tokens': item['query_tokens'],
                            'source_tokens': item['source_tokens'], 'pair_tokens': item['pair_tokens']})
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
    _require(type(cutoff) in (int, float) and math.isfinite(cutoff), 'Invalid P7 calibrated cutoff.')
    _require(type(selected_edition) is bool, 'Explicit P7 scope intent required.')
    _require(type(scored) in (tuple, list) and len(scored) <= 500 and type(by_key) is dict,
             'Invalid bounded P7 anchor candidate scope.')
    seen = set()
    for pair in scored:
        _require(type(pair) in (tuple, list) and len(pair) == 2, 'Invalid P7 scored anchor.')
        key, score = pair
        _require(key in by_key and key not in seen and type(score) in (int, float)
                 and math.isfinite(score) and -1.000001 <= score <= 1.000001,
                 'Invalid or repeated P7 scored source anchor.')
        seen.add(key)
    _require(seen == set(by_key), 'P7 anchor scope and exact source table differ.')
    floor = .25 if selected_edition else .435
    anchors = [(key, value) for key, value in sorted(scored, key=lambda pair: (-pair[1], pair[0]))
               if value >= floor][:MAX_PAIRS]
    check()
    if not anchors:
        return False
    values = scorer.score_pairs([(query, by_key[key]) for key, _ in anchors], check=check)
    _require(type(values) is list and len(values) == len(anchors), 'P7 anchor result count mismatch.')
    for value in values:
        _require(type(value) is dict and type(value.get('score')) in (int, float)
                 and math.isfinite(value['score']), 'Invalid P7 joint anchor score.')
    check()
    return any(value['score'] >= cutoff for value in values)
