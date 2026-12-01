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
