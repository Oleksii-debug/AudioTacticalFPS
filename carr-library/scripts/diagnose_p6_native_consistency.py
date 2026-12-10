"""Bounded observation of two exposed P6 mismatches; DIAGNOSTIC_ONLY.

This separate experiment cannot qualify a candidate, select a cutoff, retry an
original attempt, or replace a first FAIL/INVALID receipt. Production modules
are read and temporarily observed in this process; their files remain unchanged.
"""
from __future__ import annotations

import argparse
from contextlib import ExitStack
from hashlib import sha256
import gc
import importlib.metadata
import json
import math
import os
from pathlib import Path
import platform
import re
import socket
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
REPOSITORY = ROOT.parent
SCOPE = 'DIAGNOSTIC_ONLY'
SCHEMA = 'res11-p6-native-consistency-diagnostic/1'
SOURCE_BASE = 'ea2dcc5091a8f6e8f3a443bbfd399e25ba758334'
ORIGINAL_SOURCE = 'ff4a25f0acc23e5b6b62bc8351c54663c0f0d699'
ORIGINAL_RUN = 48448285043
ORIGINAL_JOB = 148819262638
ORDINALS = (155, 267)
TOTAL_SECONDS = 300.0
HARD_TIMEOUT_SECONDS = 330
SEARCH_SECONDS = 60.0
MAX_REPORT_BYTES = 1024 * 1024
MAX_TEXT_CHARACTERS = 200000
MAX_PAIR_TOKENS = 512
MAX_ERROR_CHARACTERS = 600
WORKFLOW = '.github/workflows/res11-p6-native-consistency.yml'
OWN_FILES = (
    'carr-library/scripts/diagnose_p6_native_consistency.py',
    'carr-library/tests/search/test_plan6_p6_native_consistency.py',
    WORKFLOW,
)
DEVELOPMENT = 'docs/release-control/evidence/plan6-first-p6-development-20261209/first95f4/'
ORIGINAL = 'docs/release-control/evidence/plan6-first-p6-ordinary-20261209/firstff4a/'
FROZEN = {
    'fixture': ('tests/search/fixtures/res11_threshold_calibration_uk_en_sk.json',
                '3c509f5fd0d5d877807eea942dbe8bc8527828d33e37e518f5bee6e5883cf683'),
    'features': (DEVELOPMENT + 'features.json',
                 '5eb5b11e237889dcf4fe4085f87af90eb21204477d15a95b64020bd2cc4b937b'),
    'selection': (DEVELOPMENT + 'selection.json',
                  'ee84018f50f2abeb12e318156957ea23178c63283c6a331244a7df357f8d23c9'),
    'replay': (ORIGINAL + 'selected-product-replay.json',
               '855c9498947c49c17eb87183b482d898eb1af0397d38a28561c4e6388f964d8e'),
    'qualification': (ORIGINAL + 'p6-regression-qualification.json',
                      'd685eb3271fb67078ad584f6ae25a14a3399770cbe4ea0170c54a42d20022cb5'),
}
CUTOFF_HEX = '-0x1.525e3a0000000p+1'


def require(condition, message):
    if not condition:
        raise ValueError(message)


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(',', ':'), allow_nan=False).encode('utf-8')


def decode(raw):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            require(key not in result, 'Duplicate JSON key.')
            result[key] = value
        return result

    def invalid(value):
        raise ValueError('Nonfinite JSON constant.')

    value = json.loads(raw, object_pairs_hook=unique, parse_constant=invalid)
    canonical(value)
    return value


def read(path, maximum=4 * 1024 * 1024, *, allow_empty=False):
    path = Path(path)
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and not path.is_symlink()
            and not getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT,
            'A regular unlinked evidence/source file is required.')
    with path.open('rb') as stream:
        raw = stream.read(maximum + 1)
    require((allow_empty or bool(raw)) and len(raw) <= maximum,
            'Evidence/source exceeds its fixed byte bound.')
    return raw


def frozen_originals(root=ROOT):
    records = {}
    for name, (relative, expected) in FROZEN.items():
        raw = read(root / relative)
        require(sha256(raw).hexdigest() == expected, 'Frozen original changed: ' + name)
        records[name] = decode(raw)
    fixture, features, selection, replay = (
        records[name] for name in ('fixture', 'features', 'selection', 'replay'))
    require(replay['source_commit'] == ORIGINAL_SOURCE and replay['status'] == 'FAIL'
            and replay['decision']['prediction_mismatches'] == list(ORDINALS)
            and records['qualification']['status'] == 'INVALID',
            'Original FAIL/INVALID identity changed.')
    require(selection['cutoff_hex'] == CUTOFF_HEX
            and selection['cutoff'] == float.fromhex(CUTOFF_HEX)
            and selection['cutoff_witness_ordinals'] == [155]
            and len(replay['scopes']) == len(features['scopes']) == 384
            and len(selection['predictions']) == 384,
            'Frozen first-development identity changed.')
    require(len(replay['source_sha256']) == 532
            and replay['source_sha256'] == replay['source_after_sha256'],
            'Original source identity map changed.')
    cases = []
    for ordinal in ORDINALS:
        old = replay['scopes'][ordinal - 1]
        first = features['scopes'][ordinal - 1]
        query = fixture['queries'][old['query_ordinal'] - 1]['text']
        source = fixture['documents'][old['document_ordinal'] - 1]
        require(source['id'] == old['document_id'] == 'rail-en'
                and first['ordinal'] == old['ordinal'] == ordinal
                and first['query_sha256'] == old['query_sha256'] == sha256(query.encode()).hexdigest()
                and first['source_sha256'] == old['source_sha256'] == sha256(source['text'].encode()).hexdigest()
                and old['predicted_admission'] == selection['predictions'][ordinal - 1]
                and old['admitted'] != old['predicted_admission'],
                'Exposed mismatch input identity changed.')
        cases.append({
            'ordinal': ordinal, 'document_id': source['id'], 'query': query,
            'source': source['text'], 'first_development_score': first['anchors'][0]['score'],
            'first_development_cosine': first['whole_cosine'],
            'first_development_admitted': old['predicted_admission'],
            'first_ordinary_admitted': old['admitted'],
        })
    require(cases[0]['source'] == cases[1]['source'], 'The fixed edition differs.')
    return records, cases


def source_inventory(original, *, root=ROOT, check=lambda: None):
    result = {}
    for relative, expected in original['source_sha256'].items():
        check()
        require(type(relative) is str and not relative.startswith('/')
                and '..' not in Path(relative).parts and re.fullmatch('[0-9a-f]{64}', expected),
                'Invalid pinned source identity.')
        raw = read(root / relative, allow_empty=True)
        actual = sha256(raw).hexdigest()
        require(actual == expected, 'An original ordinary source file changed: ' + relative)
        result['carr-library/' + relative] = actual
    for relative in OWN_FILES:
        check()
        result[relative] = sha256(read(root.parent / relative)).hexdigest()
    for relative, expected in FROZEN.values():
        check()
        actual = sha256(read(root / relative)).hexdigest()
        require(actual == expected, 'An original evidence file changed.')
        result['carr-library/' + relative] = actual
    return result


def preflight(expected_source, *, root=ROOT, check=lambda: None):
    require(type(expected_source) is str and re.fullmatch('[0-9a-f]{40}', expected_source),
            'An exact diagnostic source commit is required.')
    require(os.environ.get('GITHUB_RUN_ATTEMPT') == '1',
            'This separate diagnostic accepts only its own first workflow attempt.')
    check()
    actual = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=root.parent,
                                     text=True, timeout=15).strip()
    require(actual == expected_source, 'Diagnostic checkout differs from declared source.')
    subprocess.run(['git', 'diff', '--quiet', 'HEAD', '--'], cwd=root.parent,
                   check=True, timeout=15)
    dirty = subprocess.check_output(
        ['git', 'status', '--porcelain', '--untracked-files=all', '--',
         'carr-library/src', 'carr-library/scripts', 'carr-library/tests', '.github/workflows'],
        cwd=root.parent, text=True, timeout=15)
    require(not dirty, 'Tracked source or guarded executable files are dirty.')
    records, cases = frozen_originals(root)
    inventory = source_inventory(records['replay'], root=root, check=check)
    return {
        'schema': SCHEMA, 'scope': SCOPE, 'status': SCOPE,
        'execution_status': 'PREFLIGHT_COMPLETE_NO_MODELS',
        'source_commit': expected_source, 'source_base': SOURCE_BASE,
        'workflow_run_id': os.environ.get('GITHUB_RUN_ID'),
        'workflow_attempt': 1, 'source_sha256': inventory,
        'original_source': ORIGINAL_SOURCE, 'original_run': ORIGINAL_RUN,
        'original_job': ORIGINAL_JOB, 'original_replay_status': 'FAIL',
        'original_qualification_status': 'INVALID',
        'frozen_inputs': {name: {'path': path, 'sha256': digest}
                          for name, (path, digest) in FROZEN.items()},
        'fixed_ordinals': list(ORDINALS), 'cutoff_hex_unchanged': CUTOFF_HEX,
        'model_calls': 0, 'evaluation_calls': 0, 'automatic_retry': False,
        'quality_assessment': 'NOT_PERFORMED', 'production_activation': False,
        'replaces_original_results': False, 'whole_plan_acceptance': 'NOT_DECIDED',
    }, records, cases


def error_value(exc):
    return {'type': type(exc).__name__[:80], 'message': str(exc)[:MAX_ERROR_CHARACTERS]}


def text_snapshot(value):
    require(type(value) is str and 0 < len(value) <= MAX_TEXT_CHARACTERS,
            'Diagnostic text exceeds the fixed capture bound.')
    raw = value.encode('utf-8', errors='strict')
    return {'characters': len(value), 'utf8_bytes': len(raw),
            'utf8_sha256': sha256(raw).hexdigest(),
            'text': value if len(value) <= 4096 else None,
            'text_capture': 'COMPLETE' if len(value) <= 4096 else 'HASH_ONLY_OVER_4096_CHARACTERS'}


def tensor_snapshot(value):
    """Copy only bounded primitive observations; never modify the native tensor."""
    shape = getattr(value, 'shape', None)
    dtype = getattr(value, 'dtype', None)
    if (not isinstance(shape, (tuple, list)) or len(shape) != 2
            or any(type(v) is not int for v in shape) or shape[0] != 1
            or not 1 <= shape[1] <= MAX_PAIR_TOKENS
            or str(dtype) not in ('int64', 'float32')):
        return {'capture': 'UNAVAILABLE_UNSUPPORTED_TENSOR',
                'type': type(value).__name__[:80],
                'reason': 'Only bounded batch1 int64/float32 tensors are captured.'}
    expected_bytes = shape[1] * (8 if str(dtype) == 'int64' else 4)
    raw = value.tobytes(order='C')
    require(type(raw) is bytes and len(raw) == expected_bytes,
            'Native tensor byte length differs from its bounded shape.')
    values = value.tolist()
    require(type(values) is list and len(values) == 1
            and type(values[0]) is list and len(values[0]) == shape[1],
            'Native tensor list differs from its bounded shape.')
    serial = []
    for item in values[0]:
        if type(item) is float and not math.isfinite(item):
            serial.append({'nonfinite': repr(item)})
        else:
            require(type(item) in (int, float), 'Unsupported native tensor scalar.')
            serial.append(item)
    return {'capture': 'COMPLETE', 'shape': list(shape), 'dtype': str(dtype),
            'dtype_string': str(getattr(dtype, 'str', dtype)),
            'host_byte_order': sys.byteorder, 'order': 'C',
            'bytes': len(raw), 'raw_bytes_sha256': sha256(raw).hexdigest(),
            'raw_bytes_hex': raw.hex(), 'values': [serial]}


class Recorder:
    def __init__(self, report, cases, checkpoint=lambda value: None, *, clock=monotonic):
        self.report, self.cases, self.checkpoint, self.clock = report, cases, checkpoint, clock
        self.began = clock()
        self.current = None
        self.next_index = 0
        report.update(scope=SCOPE, status=SCOPE, execution_status='INCOMPLETE',
            original_replay_status='FAIL', original_qualification_status='INVALID',
            quality_assessment='NOT_PERFORMED', production_activation=False,
            replaces_original_results=False, whole_plan_acceptance='NOT_DECIDED',
            automatic_retry=False, evaluation_calls=0,
            cooperative_seconds=TOTAL_SECONDS, required_external_hard_seconds=HARD_TIMEOUT_SECONDS,
            native_pair_calls=0, pair_calls=0, ordinary_searches_started=0,
            direct_pair_constructors=0, ordinary_ranker_constructors=0,
            releases={'direct_pair': False, 'ordinary_references': False},
            slots=[{'scope': SCOPE, 'mode': mode, 'ordinal': case['ordinal'],
                    'execution_status': 'NOT_RUN', 'pair_calls': 0, 'native_calls': 0,
                    'rank_calls': 0, 'cosine_calls': 0}
                   for mode in ('direct', 'ordinary') for case in cases])
        report['first_error'] = None
        report['secondary_errors'] = []

    def check(self):
        if self.clock() - self.began >= TOTAL_SECONDS:
            raise TimeoutError('The fixed300s diagnostic deadline was reached.')

    def flush(self):
        self.report['elapsed_seconds'] = self.clock() - self.began
        self.checkpoint(self.report)

    def error(self, phase, exc):
        item = {'phase': phase, 'ordinal': self.current['ordinal'] if self.current else None,
                **error_value(exc)}
        if self.report['first_error'] is None:
            self.report['first_error'] = item
        elif item != self.report['first_error'] and len(self.report['secondary_errors']) < 8:
            self.report['secondary_errors'].append(item)
        self.report['execution_status'] = 'ERROR'
        if self.current is not None:
            self.current['execution_status'] = 'ERROR'
        self.flush()

    def begin(self, mode, case):
        self.check()
        require(self.current is None and self.next_index < 4, 'Diagnostic slot budget exceeded.')
        slot = self.report['slots'][self.next_index]
        require(slot['mode'] == mode and slot['ordinal'] == case['ordinal'],
                'Diagnostic slot order changed.')
        require(mode != 'ordinary' or self.report['releases']['direct_pair'],
                'The direct scorer must be released before ordinary searches.')
        self.current = slot
        slot['execution_status'] = 'STARTED'
        self.next_index += 1
        self.flush()
        return slot

    def finish(self):
        self.check()
        require(self.current is not None, 'No active diagnostic slot.')
        if self.current['mode'] == 'direct':
            require(self.current['pair_calls'] == self.current['native_calls'] == 1,
                    'A direct slot must contain exactly one native pair call.')
        require(self.current['pair_calls'] <= 1 and self.current['native_calls'] <= 1,
                'A diagnostic slot exceeded one pair call.')
        self.current['execution_status'] = 'COMPLETE'
        self.current = None
        self.flush()


class NativeObserver:
    def __init__(self, native, recorder):
        self.native, self.recorder = native, recorder

    def __getattr__(self, name):
        return getattr(self.native, name)

    def run(self, output_names, input_feed, *args, **kwargs):
        rec, slot = self.recorder, self.recorder.current
        rec.check()
        require(self.native is not None and slot is not None
                and slot['pair_calls'] == 1 and slot['native_calls'] == 0
                and rec.report['native_pair_calls'] < 4,
                'An extra native pair call is forbidden.')
        require(type(input_feed) is dict and set(input_feed) ==
                {'input_ids', 'attention_mask', 'token_type_ids'},
                'Unexpected native pair tensor names.')
        observed = {'scope': SCOPE, 'execution_status': 'STARTED',
                    'output_names': list(output_names),
                    'feed': {name: tensor_snapshot(value) for name, value in input_feed.items()}}
        slot['native'] = observed
        slot['native_calls'] += 1
        rec.report['native_pair_calls'] += 1
        rec.flush()
        try:
            # Original objects and every optional argument reach the same native call.
            result = self.native.run(output_names, input_feed, *args, **kwargs)
            observed['outputs'] = ([tensor_snapshot(value) for value in result]
                                   if type(result) is list and len(result) <= 1
                                   else [{'capture': 'UNAVAILABLE_UNEXPECTED_OUTPUT_CONTAINER',
                                          'type': type(result).__name__[:80]}])
            observed['execution_status'] = 'RETURNED'
            rec.flush()
            rec.check()
            return result
        except (Exception, KeyboardInterrupt) as exc:
            observed['error'] = error_value(exc)
            rec.error('native_pair', exc)
            raise

    def release(self):
        self.native = None


class PairObserver:
    def __init__(self, scorer, recorder):
        self.scorer, self.recorder = scorer, recorder
        self.native_observer = NativeObserver(scorer.session, recorder)
        scorer.session = self.native_observer

    def __getattr__(self, name):
        return getattr(self.scorer, name)

    def score_pairs(self, pairs, *args, **kwargs):
        rec, slot = self.recorder, self.recorder.current
        rec.check()
        require(self.scorer is not None and slot is not None
                and slot['pair_calls'] == 0 and rec.report['pair_calls'] < 4,
                'An extra scorer call is forbidden.')
        require(type(pairs) in (list, tuple) and len(pairs) == 1
                and type(pairs[0]) in (list, tuple) and len(pairs[0]) == 2,
                'Each diagnostic slot allows exactly one complete pair.')
        slot['pair_input'] = {'query': text_snapshot(pairs[0][0]),
                              'window': text_snapshot(pairs[0][1])}
        slot['pair_calls'] += 1
        rec.report['pair_calls'] += 1
        rec.flush()
        try:
            result = self.scorer.score_pairs(pairs, *args, **kwargs)
            slot['pair_result'] = decode(canonical(result))
            rec.flush()
            rec.check()
            return result
        except (Exception, KeyboardInterrupt) as exc:
            rec.error('pair_scorer', exc)
            raise

    def close(self):
        scorer = self.scorer
        try:
            if scorer is not None:
                scorer.close()
                require(scorer.session is None and scorer.tokenizer is None,
                        'The direct/native scorer did not release its references.')
        finally:
            self.native_observer.release()
            self.scorer = None


def rank_observer(original, recorder):
    def observed(query, candidates, *args, **kwargs):
        rec, slot = recorder, recorder.current
        rec.check()
        require(slot is not None and slot['mode'] == 'ordinary' and slot['rank_calls'] == 0,
                'An extra ordinary rank call is forbidden.')
        require(type(candidates) in (tuple, list) and len(candidates) <= 500,
                'The ordinary candidate capture exceeds its bound.')
        slot['rank_input'] = {'query': text_snapshot(query),
            'candidates': [{'locator': list(key), 'window': text_snapshot(text)}
                           for key, text in candidates],
            'selected_edition_id': kwargs.get('selected_edition_id')}
        slot['rank_calls'] += 1
        rec.flush()
        return original(query, candidates, *args, **kwargs)
    return observed


def cosine_observer(original, recorder):
    def observed(*args, **kwargs):
        rec, slot = recorder, recorder.current
        rec.check()
        require(slot is not None and slot['mode'] == 'ordinary' and slot['cosine_calls'] == 0,
                'An extra whole-query cosine computation is forbidden.')
        result = original(*args, **kwargs)
        require(type(result) in (list, tuple) and len(result) <= 500,
                'The whole-query observation exceeds its bound.')
        slot['whole_query_cosines'] = [{'locator': list(key), 'cosine': value}
                                      for key, value in result]
        slot['cosine_calls'] += 1
        rec.flush()
        return result
    return observed


def session_facts(session):
    result = {'scope': SCOPE}
    for name in ('get_providers', 'get_provider_options'):
        try:
            result[name] = {'availability': 'AVAILABLE',
                            'value': decode(canonical(getattr(session, name)()))}
        except Exception as exc:
            result[name] = {'availability': 'UNAVAILABLE', 'reason': type(exc).__name__}
    try:
        options = session.get_session_options()
        fields = {}
        for name in ('intra_op_num_threads', 'inter_op_num_threads', 'execution_mode',
                     'graph_optimization_level', 'use_deterministic_compute',
                     'enable_cpu_mem_arena', 'enable_mem_pattern'):
            try:
                fields[name] = {'availability': 'AVAILABLE', 'value': str(getattr(options, name))}
            except Exception as exc:
                fields[name] = {'availability': 'UNAVAILABLE', 'reason': type(exc).__name__}
        result['session_options'] = {'availability': 'AVAILABLE', 'fields': fields}
    except Exception as exc:
        result['session_options'] = {'availability': 'UNAVAILABLE', 'reason': type(exc).__name__}
    result['selected_native_kernel_isa'] = {
        'availability': 'UNAVAILABLE', 'reason': 'Not exposed by the retained public session API.'}
    return result



def runtime_facts(ort):
    result = {'scope': SCOPE}
    for name in ('get_build_info', 'get_available_providers', 'get_device'):
        try:
            value = getattr(ort, name)()
            raw = canonical(value)
            if len(raw) > 16384:
                result[name] = {'availability': 'UNAVAILABLE', 'reason': 'Metadata exceeds16KiB.',
                                'sha256': sha256(raw).hexdigest(), 'bytes': len(raw)}
            else:
                result[name] = {'availability': 'AVAILABLE', 'value': decode(raw)}
        except Exception as exc:
            result[name] = {'availability': 'UNAVAILABLE', 'reason': type(exc).__name__}
    return result

def host_facts():
    processor = platform.processor()
    identifier = os.environ.get('PROCESSOR_IDENTIFIER')
    return {
        'scope': SCOPE, 'system': platform.system(), 'release': platform.release(),
        'version': platform.version(), 'machine': platform.machine(),
        'logical_cpu_count': os.cpu_count(), 'python': platform.python_version(),
        'byte_order': sys.byteorder,
        'processor': {'availability': 'AVAILABLE' if processor else 'UNAVAILABLE',
                      'value': processor or None, 'source': 'platform.processor'},
        'processor_identifier': {'availability': 'AVAILABLE' if identifier else 'UNAVAILABLE',
                                 'value': identifier, 'source': 'PROCESSOR_IDENTIFIER'},
        'processor_architecture': os.environ.get('PROCESSOR_ARCHITECTURE'),
        'environment_threads': {name: os.environ.get(name) for name in
                               ('OMP_NUM_THREADS', 'MKL_NUM_THREADS', 'OPENBLAS_NUM_THREADS')},
        'cpu_feature_bits': {'availability': 'UNAVAILABLE',
                             'reason': 'No extra native probes or subprocess benchmarks are run.'},
        'native_kernel_dispatch': {'availability': 'UNAVAILABLE',
                                   'reason': 'No kernel instrumentation is installed.'},
    }


class DirectContext:
    def __init__(self, recorder, pair_directory):
        from carr_library import semantic_p6
        self.recorder = recorder
        recorder.report['direct_pair_constructors'] += 1
        recorder.report['direct_constructor_state'] = 'STARTED'
        recorder.flush()
        scorer = semantic_p6.P6PairScorer(pair_directory)
        recorder.report['direct_constructor_state'] = 'COMPLETE'
        recorder.report['direct_graph_contract'] = scorer.graph_contract
        recorder.report['direct_session'] = session_facts(scorer.session)
        self.scorer = PairObserver(scorer, recorder)

    def observe(self, case):
        self.scorer.score_pairs([(case['query'], case['source'])], check=self.recorder.check)

    def close(self):
        self.scorer.close()
        self.scorer = None
        gc.collect()


class OrdinaryContext:
    def __init__(self, recorder, model_directory, pair_directory):
        from carr_library import semantic_p6_runtime
        from carr_library.application import LibraryApp
        self.recorder = recorder
        self.ranker = self.app = self.temporary = None
        recorder.report['ordinary_ranker_constructors'] += 1
        recorder.report['ordinary_constructor_state'] = 'STARTED'
        recorder.flush()
        try:
            self.ranker = semantic_p6_runtime.P6OfflineSemanticRanker(
                model_directory, pair_model_dir=pair_directory)
            recorder.report['ordinary_constructor_state'] = 'COMPLETE_TWO_RESOURCES'
            recorder.report['ordinary_graph_contract'] = self.ranker.pair_scorer.graph_contract
            recorder.report['ordinary_session'] = session_facts(self.ranker.pair_scorer.session)
            self.ranker.pair_scorer = PairObserver(self.ranker.pair_scorer, recorder)
            self.temporary = TemporaryDirectory(prefix='res11-p6-diagnostic-')
            self.app = LibraryApp(Path(self.temporary.name) / 'library', semantic_ranker=self.ranker)
            self.workspace = self.app.create_workspace('P6 native consistency diagnostic only')
            first = recorder.cases[0]
            self.edition = sha256(('res11-gold-edition\0' + first['document_id']).encode()).hexdigest()[:32]
            work = sha256(('res11-gold-work\0' + first['document_id']).encode()).hexdigest()[:32]
            imported = self.app.add_text(self.workspace, first['document_id'], first['source'],
                                        work_id=work, edition_id=self.edition)
            require(imported['edition'] == self.edition
                    and imported['asset'] == sha256(first['source'].encode()).hexdigest(),
                    'Diagnostic source import changed the original bytes.')
            self.revision = imported['id']
            recorder.report['ordinary_population'] = {
                'scope': SCOPE, 'documents': [first['document_id']],
                'edition_id': self.edition, 'sequential_searches': 2,
                'preceding_original384_searches_replayed': False,
                'cache_history': 'Fresh temporary library; original source populated once; two fixed searches.',
                'candidate_class': 'carr_library.semantic_p6_runtime.P6OfflineSemanticRanker',
                'admission_policy_catalog': semantic_p6_runtime.admission_policy_catalog(),
            }
        except (Exception, KeyboardInterrupt) as exc:
            recorder.report['ordinary_constructor_state'] = ('ERROR_AFTER_CONSTRUCTION' if self.ranker is not None
                                                              else 'ERROR_UNKNOWN_PARTIAL_RESOURCE_COUNT')
            recorder.error('ordinary_constructor', exc)
            try:
                self.close()
            except Exception as cleanup:
                recorder.error('ordinary_constructor_cleanup', cleanup)
            raise

    def observe(self, case):
        from carr_library import semantic
        import observe_selected_query_development as original_verifier
        rec, slot = self.recorder, self.recorder.current
        rec.check()
        rec.report['ordinary_searches_started'] += 1
        rec.flush()
        statuses = []
        with patch.object(self.ranker, 'rank', rank_observer(self.ranker.rank, rec)), \
                patch.object(semantic, 'cosine_scores', cosine_observer(semantic.cosine_scores, rec)):
            hits = self.app.search(
                self.workspace, case['query'], mode='semantic', edition_id=self.edition,
                limit=100, on_status=statuses.append,
                timeout=min(SEARCH_SECONDS, TOTAL_SECONDS - (rec.clock() - rec.began)))
        slot['status_notices'] = statuses
        result = original_verifier._hits(
            self.app, self.workspace, {case['document_id']: case['source']},
            {self.edition: case['document_id']}, {self.edition: self.revision}, self.edition, hits)
        slot['search_result'] = {**result, 'admitted': bool(result['returned_document_ids']),
                                 'scope': SCOPE}
        slot['cache_statistics_after_search'] = dict(self.ranker.cache_statistics)
        rec.flush()

    def close(self):
        primary = None
        try:
            if self.ranker is not None:
                self.ranker.pair_scorer.close()
        except Exception as exc:
            primary = exc
        finally:
            if self.app is not None:
                self.app.semantic_ranker = None
            if self.ranker is not None:
                self.ranker.engine = None
                self.ranker.tokenizer = None
                self.ranker.cache = None
            self.app = self.ranker = None
            gc.collect()
            if self.temporary is not None:
                try:
                    self.temporary.cleanup()
                except Exception as exc:
                    self.recorder.error('temporary_library_cleanup', exc)
                    if primary is None:
                        raise
                finally:
                    self.temporary = None
        if primary is not None:
            raise primary


def run_schedule(recorder, direct_factory, ordinary_factory):
    """One fixed schedule; a failure aborts later slots and never retries."""
    for mode, factory, release_key in (
            ('direct', direct_factory, 'direct_pair'),
            ('ordinary', ordinary_factory, 'ordinary_references')):
        context = None
        try:
            recorder.check()
            context = factory()
            for case in recorder.cases:
                recorder.begin(mode, case)
                context.observe(case)
                recorder.finish()
        except (Exception, KeyboardInterrupt) as exc:
            recorder.error(mode, exc)
            raise
        finally:
            if context is not None:
                try:
                    context.close()
                    recorder.report['releases'][release_key] = True
                    recorder.flush()
                except (Exception, KeyboardInterrupt) as exc:
                    recorder.error(mode + '_release', exc)
                    raise
    recorder.report['execution_status'] = 'COMPLETE'
    recorder.flush()



def tensor_bytes_equal(left, right):
    """Missing observations are unknown, never equal evidence."""
    for value in (left, right):
        if (type(value) is not dict or value.get('capture') != 'COMPLETE'
                or type(value.get('raw_bytes_sha256')) is not str
                or re.fullmatch('[0-9a-f]{64}', value['raw_bytes_sha256']) is None):
            return None
    return left['raw_bytes_sha256'] == right['raw_bytes_sha256']

def comparisons(report, cases):
    result = []
    for case in cases:
        slots = {row['mode']: row for row in report['slots'] if row['ordinal'] == case['ordinal']}
        direct, ordinary = slots['direct'], slots['ordinary']
        def score(row):
            value = row.get('pair_result')
            return value[0].get('score') if type(value) is list and len(value) == 1 else None
        direct_score, ordinary_score = score(direct), score(ordinary)
        native_direct = direct.get('native', {}).get('feed')
        native_ordinary = ordinary.get('native', {}).get('feed')
        tensor_equal = (None if native_direct is None or native_ordinary is None else
                        {name: tensor_bytes_equal(native_direct.get(name), native_ordinary.get(name))
                         for name in ('input_ids', 'attention_mask', 'token_type_ids')})
        result.append({
            'scope': SCOPE, 'ordinal': case['ordinal'],
            'first_development_logit': case['first_development_score'],
            'first_development_cosine': case['first_development_cosine'],
            'first_development_admitted': case['first_development_admitted'],
            'first_ordinary_admitted': case['first_ordinary_admitted'],
            'direct_diagnostic_logit': direct_score, 'ordinary_diagnostic_logit': ordinary_score,
            'ordinary_diagnostic_admitted': ordinary.get('search_result', {}).get('admitted'),
            'native_tensor_bytes_equal_direct_to_ordinary': tensor_equal,
            'first_results_replaced': False, 'quality_assessed': False,
        })
    return result


def diagnose(expected_source, model_directory, pair_directory, checkpoint, *, report=None):
    if report is None:
        report = {}
    report.update(schema=SCHEMA, scope=SCOPE, status=SCOPE, source_commit=expected_source)
    recorder = Recorder(report, [], checkpoint)
    records = cases = None
    before = None
    resources_loaded = False
    def no_network(*args, **kwargs):
        raise AssertionError('Network is prohibited during the native diagnostic.')
    try:
        recorder.flush()
        pre, records, cases = preflight(expected_source, check=recorder.check)
        report['preflight'] = pre
        before = pre['source_sha256']
        recorder.cases = cases
        report['slots'] = [{'scope': SCOPE, 'mode': mode, 'ordinal': case['ordinal'],
                           'execution_status': 'NOT_RUN', 'pair_calls': 0, 'native_calls': 0,
                           'rank_calls': 0, 'cosine_calls': 0}
                          for mode in ('direct', 'ordinary') for case in cases]
        report['host'] = host_facts()
        report['versions'] = {name: importlib.metadata.version(name)
                              for name in ('fastembed', 'onnxruntime', 'tokenizers', 'numpy')}
        with ExitStack() as blocked:
            for name in ('socket.connect', 'socket.connect_ex', 'create_connection', 'getaddrinfo'):
                blocked.enter_context(patch('socket.' + name, no_network))
            from carr_library import semantic, semantic_p6, semantic_p6_registry, semantic_p6_runtime
            require(semantic_p6_runtime.PAIR_SCORE_CUTOFF_HEX == CUTOFF_HEX
                    and semantic.APPROVED_MANIFEST == records['replay']['model']
                    and semantic_p6_registry.manifest() == records['replay']['pair_model'],
                    'A diagnostic cannot alter the frozen cutoff or approved resources.')
            recorder.check()
            semantic.verify_model_bundle(model_directory)
            semantic_p6.verify_bundle(pair_directory)
            report['models_before_verified'] = True
            report['model_manifest'] = semantic.APPROVED_MANIFEST
            report['pair_model_manifest'] = semantic_p6_registry.manifest()
            report['pair_model_identity'] = semantic_p6_registry.manifest_identity()
            from carr_library.semantic_cache import model_identity
            report['whole_query_model_identity'] = model_identity(semantic.APPROVED_MANIFEST)
            require(report['whole_query_model_identity'] == records['replay']['model_identity'],
                    'Approved whole-query model identity changed.')
            import onnxruntime as ort
            report['onnxruntime_build'] = runtime_facts(ort)
            report['whole_query_native_call_count'] = 'NOT_INTERCEPTED; only two ordinary app.search calls'
            report['resource_paths'] = {'whole_query': str(Path(model_directory).absolute()),
                                        'joint_pair': str(Path(pair_directory).absolute())}
            resources_loaded = True
            recorder.flush()
            run_schedule(recorder,
                lambda: DirectContext(recorder, pair_directory),
                lambda: OrdinaryContext(recorder, model_directory, pair_directory))
    except (Exception, KeyboardInterrupt) as exc:
        recorder.error('diagnostic', exc)
    finally:
        if resources_loaded:
            for name, verify, directory in (
                    ('whole_query', semantic.verify_model_bundle, model_directory),
                    ('joint_pair', semantic_p6.verify_bundle, pair_directory)):
                try:
                    verify(directory)
                    report[name + '_after_verified'] = True
                except (Exception, KeyboardInterrupt) as exc:
                    report[name + '_after_verified'] = False
                    recorder.error(name + '_after', exc)
        if records is not None:
            try:
                after = source_inventory(records['replay'])
                report['source_after_sha256'] = after
                report['source_unchanged'] = before == after
                require(report['source_unchanged'], 'Diagnostic source/evidence changed during observation.')
            except (Exception, KeyboardInterrupt) as exc:
                report['source_unchanged'] = False
                recorder.error('source_after', exc)
        if cases is not None:
            report['diagnostic_comparisons'] = comparisons(report, cases)
        try:
            recorder.check()
        except TimeoutError as exc:
            recorder.error('deadline', exc)
        report['external_process_exit_and_quiescence'] = 'REQUIRED_SEPARATE_WORKFLOW_RECEIPT'
        report['native_egress_attempt_measurement'] = 'NOT_MEASURED'
        recorder.flush()
        if recorder.clock() - recorder.began >= TOTAL_SECONDS:
            recorder.error('final_checkpoint_deadline',
                           TimeoutError('Final diagnostic checkpoint exceeded300s.'))
    return report


def prepare_output(value):
    path = Path(value).absolute()
    require('..' not in path.parts and not path.exists(), 'Use a new diagnostic output path.')
    # Resolve Windows short-name aliases before comparing protected directories.
    path = path.resolve()
    for guarded in (ROOT / 'src', ROOT / 'scripts', ROOT / 'tests', ROOT / 'docs',
                    REPOSITORY / '.github'):
        guarded = guarded.resolve()
        require(path != guarded and guarded not in path.parents,
                'Diagnostic output must not replace source or original evidence.')
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def write_output(path, report):
    raw = json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True,
                     allow_nan=False).encode('utf-8') + b'\n'
    require(len(raw) <= MAX_REPORT_BYTES, 'Diagnostic receipt exceeds1MiB.')
    temporary = path.with_name(path.name + '.partial')
    temporary.write_bytes(raw)
    os.replace(temporary, path)


def summary(report):
    return {
        'schema': SCHEMA, 'scope': SCOPE, 'status': SCOPE,
        'execution_status': report.get('execution_status', 'ERROR'),
        'source_commit': report.get('source_commit'),
        'original_replay_status': 'FAIL', 'original_qualification_status': 'INVALID',
        'first_results_replaced': False, 'quality_assessment': 'NOT_PERFORMED',
        'whole_plan_acceptance': 'NOT_DECIDED', 'production_activation': False,
        'pair_calls': report.get('pair_calls', 0),
        'native_pair_calls': report.get('native_pair_calls', 0),
        'ordinary_searches_started': report.get('ordinary_searches_started', 0),
        'releases': report.get('releases'),
        'diagnostic_comparisons': report.get('diagnostic_comparisons', []),
        'whole_query_cosines': [
            {'ordinal': row['ordinal'], 'values': row.get('whole_query_cosines', [])}
            for row in report.get('slots', []) if row['mode'] == 'ordinary'],
        'first_error': report.get('first_error'), 'elapsed_seconds': report.get('elapsed_seconds'),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='mode', required=True)
    for mode in ('preflight', 'run'):
        child = sub.add_parser(mode)
        child.add_argument('--expected-source', required=True)
        child.add_argument('--output', required=True)
        if mode == 'run':
            child.add_argument('--model-dir', required=True)
            child.add_argument('--pair-model-dir', required=True)
    args = parser.parse_args(argv)
    report = {'schema': SCHEMA, 'scope': SCOPE, 'status': SCOPE,
              'execution_status': 'ERROR', 'source_commit': args.expected_source}
    path = None
    try:
        path = prepare_output(args.output)
        if args.mode == 'preflight':
            report, _, _ = preflight(args.expected_source)
            write_output(path, report)
        else:
            report = diagnose(args.expected_source, args.model_dir, args.pair_model_dir,
                              lambda value: write_output(path, value), report=report)
    except (Exception, KeyboardInterrupt) as exc:
        if report.get('first_error') is None:
            report['first_error'] = {'phase': 'entry', **error_value(exc)}
        report['execution_status'] = 'ERROR'
        if path is not None:
            try:
                write_output(path, report)
            except Exception:
                pass
    compact = json.dumps(summary(report), ensure_ascii=False, sort_keys=True, allow_nan=False)
    if len(compact.encode('utf-8')) > 16384:
        compact = json.dumps({'scope': SCOPE, 'status': SCOPE, 'execution_status': 'ERROR',
                              'first_error': {'type': 'SummaryBound', 'message': 'See full diagnostic receipt.'}})
    print(compact)
    return 0 if report.get('execution_status') in ('COMPLETE', 'PREFLIGHT_COMPLETE_NO_MODELS') else 2


if __name__ == '__main__':
    raise SystemExit(main())
