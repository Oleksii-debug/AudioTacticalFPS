import json
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))
from project_retrieval_intents import project, main, MAX_BYTES

RAW = (Path(__file__).parent / 'fixtures' / 'res11_dual_intent_uk_en_sk.json').read_bytes()


def test_projection_preserves_search_input():
    a, counts = project(RAW, 'topic')
    b, other = project(RAW, 'answer')
    a, b = json.loads(a), json.loads(b)
    assert counts == other == {l: {'answer': 3, 'topic_only': 3, 'off_topic': 2} for l in ('uk', 'en', 'sk')}
    assert a['schema'] == b['schema'] == 'carr-retrieval-gold/1'
    assert a['documents'] == b['documents']
    assert len(a['documents']) == 15
    assert len(a['queries']) == len(b['queries']) == 24
    for x, y in zip(a['queries'], b['queries']):
        assert (x['language'], x['text']) == (y['language'], y['text'])
        assert set(y['relevant']) <= set(x['relevant'])
    assert sum(not q['relevant'] for q in a['queries']) == 6
    assert sum(not q['relevant'] for q in b['queries']) == 15


@pytest.mark.parametrize('bad', ['unknown', 'duplicate', 'outside', 'missing', 'wrongtype', 'category'])
def test_reject_invalid_labels(bad):
    d = json.loads(RAW)
    q = d['queries'][0]
    if bad == 'unknown':
        q['topic'].append('missing')
    elif bad == 'duplicate':
        q['answer'].append(q['answer'][0])
    elif bad == 'outside':
        q['answer'].append('other-a')
    elif bad == 'missing':
        del q['answer']
    elif bad == 'wrongtype':
        q['answer'] = 'seed-ed1-uk'
    else:
        for q in d['queries']:
            if q['language'] == 'uk' and q['topic'] and not q['answer']:
                q['answer'] = q['topic']
    with pytest.raises(ValueError):
        project(json.dumps(d).encode(), 'topic')


@pytest.mark.parametrize('raw,axis', [(b'', 'topic'), (b' '* (MAX_BYTES+1), 'topic'), (RAW, 'other'), (b'{"schema":1,"schema":2}', 'answer')], ids=['empty','oversize','axis','duplicate-key'])
def test_reject_bad_envelope(raw, axis):
    with pytest.raises(ValueError):
        project(raw, axis)


def test_cli_preserves_existing_files(tmp_path, monkeypatch):
    src = tmp_path / 'source.json'
    src.write_bytes(RAW)
    out = tmp_path / 'output.json'
    monkeypatch.setattr(sys, 'argv', ['project', '--fixture', str(src), '--axis', 'answer', '--output', str(out)])
    main()
    assert out.read_bytes() == project(RAW, 'answer')[0]
    with pytest.raises(FileExistsError):
        main()
    assert src.read_bytes() == RAW
    assert out.read_bytes() == project(RAW, 'answer')[0]


def test_independent_axis_imports_preserve_real_bm25_ties(monkeypatch):
    """Regression from Windows run 47194865737, queries 13 and 15."""
    from carr_library.application import LibraryApp
    from evaluate_retrieval import evaluate
    from verify_retrieval_receipt import compare_axes

    fixture = (Path(__file__).parent / 'fixtures' /
               'res11_lexical_cross_language_uk_en_sk.json').read_bytes()
    topic, _ = project(fixture, 'topic')
    answer, _ = project(fixture, 'answer')
    real_add = LibraryApp.add_text
    imports = []

    def observe(self, workspace, title, raw, **metadata):
        result = real_add(self, workspace, title, raw, **metadata)
        imports.append((workspace, title, metadata.get('work_id'),
                        metadata.get('edition_id'), result['edition']))
        return result

    monkeypatch.setattr(LibraryApp, 'add_text', observe)
    a = evaluate(topic, None, 5, thematic_only=True)
    b = evaluate(answer, None, 5, thematic_only=True)
    assert len(imports) == 24
    assert imports[0][0] != imports[12][0]
    assert [row[1:] for row in imports[:12]] == [row[1:] for row in imports[12:]]
    assert len({row[2] for row in imports[:12]}) == 12
    assert len({row[3] for row in imports[:12]}) == 12
    assert all(row[2] and row[3] and row[2] != row[3] and row[3] == row[4]
               for row in imports)
    assert compare_axes(topic, a, answer, b) == {'thematic': []}
    expected = sorted((9, 10), key=lambda n: imports[n - 1][3])
    for receipt in (a, b):
        for ordinal in (13, 15):
            assert receipt['modes']['thematic']['cases'][ordinal - 1][
                'returned_document_ordinals'] == expected


def test_evaluator_rejects_replaced_explicit_edition(monkeypatch):
    from carr_library.application import LibraryApp
    from evaluate_retrieval import evaluate

    real_add = LibraryApp.add_text

    def replace(self, workspace, title, raw, **metadata):
        result = real_add(self, workspace, title, raw, **metadata)
        return dict(result, edition='unexpected-edition')

    monkeypatch.setattr(LibraryApp, 'add_text', replace)
    with pytest.raises(RuntimeError, match='explicit edition identity'):
        evaluate(project(RAW, 'topic')[0], None, 5, thematic_only=True)
