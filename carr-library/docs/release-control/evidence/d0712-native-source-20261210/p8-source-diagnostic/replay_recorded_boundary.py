"""Exercise only ordinary text/admission plumbing with frozen recorded scores.

No tokenizer resource or native model is loaded. Single-window synthetic token
coverage and recorded whole-query cosines are explicit diagnostic assumptions.
This cannot establish native numerical or actual-tokenizer parity.
"""
from hashlib import sha256
import argparse
import json
import math
from pathlib import Path
import re
import socket
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
import zipfile

HERE = Path(__file__).parent
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--source-root', type=Path, default=HERE / 'source/carr-library')
parser.add_argument('--artifacts', type=Path, default=(HERE.parent / 'd0712-evidence'
    if (HERE.parent / 'd0712-evidence').is_dir() else HERE.parent))
args = parser.parse_args()
ROOT, ARTIFACTS = args.source_root, args.artifacts
sys.path.insert(0, str(ROOT / 'src'))
sys.path.insert(0, str(ROOT))
from carr_library.application import LibraryApp
from carr_library import semantic, semantic_p8, semantic_p8_runtime as runtime


def forbidden(*args, **kwargs):
    raise AssertionError('No network or model construction is permitted.')


def original(name, suffix):
    with zipfile.ZipFile(ARTIFACTS / name) as z:
        names = [n for n in z.namelist() if n == suffix or n.endswith('/' + suffix)]
        assert len(names) == 1
        return json.loads(z.read(names[0]))


fixture = json.loads((ROOT / 'tests/search/fixtures/res11_threshold_calibration_uk_en_sk.json').read_text())
features = original('p8_first_development.zip', 'features.json')
selection = original('p8_first_development.zip', 'selection.json')
ordinary = original('p8_first_ordinary.zip', 'selected-product-replay.json')


class Tokenizer:
    truncation = padding = None

    def encode(self, text, *, add_special_tokens=True):
        spans = [m.span() for m in re.finditer(r'\S+', text)]
        ids = [101] + [10 + i for i in range(len(spans))] + [102]
        assert len(ids) <= 128
        return SimpleNamespace(ids=ids, attention_mask=[1] * len(ids),
            type_ids=[0] * len(ids), overflowing=[],
            offsets=[(0, 0), *spans, (0, 0)],
            special_tokens_mask=[1, *([0] * len(spans)), 1])


current = {}
pair_calls, outcomes = [], []


def embed(texts, batch_size):
    for text in texts:
        if text == current['query']:
            yield (1., 0.) + (0.,) * 382
        else:
            assert text == current['source'], 'Ordinary source text differs from frozen source.'
            score = current['row']['whole_cosine']
            yield (score, math.sqrt(1 - score * score)) + (0.,) * 382


def recorded_pairs(pairs, *, check=lambda: None):
    assert pairs == [(current['query'], current['source'])], 'Ordinary pair text/window differs.'
    row = current['row']
    query, source = pairs[0]
    assert sha256(query.encode()).hexdigest() == row['query_sha256']
    assert sha256(source.encode()).hexdigest() == row['source_sha256']
    pair_calls.append(row['ordinal'])
    return [{'score': row['anchors'][0]['score']}]


obj = object.__new__(runtime.P8OfflineSemanticRanker)
obj.minimum_similarity, obj.minimum_query_similarity, obj.minimum_concept_coverage = .25, .435, None
obj.tokenizer = Tokenizer()
obj.engine = SimpleNamespace(model=SimpleNamespace(tokenizer=obj.tokenizer), embed=embed)
obj.directory = Path('/inert/whole-query')
obj.pair_scorer = SimpleNamespace(directory=Path('/inert/joint-pair'), score_pairs=recorded_pairs)

with patch.object(socket.socket, 'connect', forbidden), \
     patch.object(socket, 'create_connection', forbidden), \
     patch.object(semantic.OfflineSemanticRanker, '__init__', forbidden), \
     patch.object(semantic_p8.P8PairScorer, '__init__', forbidden), \
     TemporaryDirectory(prefix='p8-recorded-boundary-', dir=HERE) as tmp:
    app = LibraryApp(tmp, semantic_ranker=obj)
    # Recorded vectors vary by pair; no diagnostic vector may enter a persistent
    # production cache or be misrepresented as fresh embedding evidence.
    app.semantic_cache = None
    workspace = app.create_workspace('Inert P8 input-boundary diagnostic')
    editions = {}
    for document in fixture['documents']:
        identity = document['id']
        edition = sha256(('res11-gold-edition\0' + identity).encode()).hexdigest()[:32]
        work = sha256(('res11-gold-work\0' + identity).encode()).hexdigest()[:32]
        imported = app.add_text(workspace, identity, document['text'], work_id=work, edition_id=edition)
        assert imported['asset'] == sha256(document['text'].encode()).hexdigest()
        editions[identity] = edition
    for row, expected in zip(features['scopes'], selection['predictions']):
        current.update(row=row,
            query=fixture['queries'][row['query_ordinal'] - 1]['text'],
            source=fixture['documents'][row['document_ordinal'] - 1]['text'])
        statuses = []
        hits = app.search(workspace, current['query'], mode='semantic',
            edition_id=editions[row['document_id']], limit=100, on_status=statuses.append)
        assert not statuses
        outcomes.append(dict(ordinal=row['ordinal'], expected=expected,
            actual=bool(hits), pair_called=row['ordinal'] in pair_calls))

report = dict(scope='INERT_RECORDED_SCORE_BOUNDARY_DIAGNOSTIC',
    source='2e855b2d8e508af237b3d2542f870d8b8510292a', model_calls=0,
    native_tokenizer_calls=0, native_model_constructions=0,
    synthetic_single_window_token_coverage=True, recorded_whole_query_cosines=True,
    recorded_pair_scores=True, persistent_embedding_cache=False,
    checked_scopes=len(outcomes), exact_query_source_pair_calls=len(pair_calls),
    mismatches=[x['ordinal'] for x in outcomes if x['expected'] != x['actual']],
    original_native_mismatches=ordinary['decision']['prediction_mismatches'],
    quality_acceptance=False, actual_native_parity='NOT_ESTABLISHED', outcomes=outcomes)
(HERE / 'recorded-boundary-result.json').write_text(json.dumps(report, indent=2) + '\n')
print(json.dumps({k:v for k,v in report.items() if k != 'outcomes'}))
