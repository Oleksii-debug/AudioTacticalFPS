"""Projection must admit exactly the existing evaluator's bounded gold format."""
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
from evaluate_retrieval import load_gold
from project_retrieval_intents import MAX_BYTES, main, project


def fixture():
    return {'schema': 'carr-retrieval-intents/1', 'documents': [
        {'id': 'ed1', 'text': 'Звіт: урожай зріс.'},
        {'id': 'ed2', 'text': 'The revised report found no increase.'},
        {'id': 'background', 'text': 'Teplota nebola zaznamenaná.'}],
        'queries': [dict(language=lang, text=text, topic=topic, answer=answer)
                    for lang, texts in [('uk', ['Який висновок?', 'Яка температура?', 'Де Марс?']),
                                        ('en', ['What finding?', 'What temperature?', 'Where is Mars?']),
                                        ('sk', ['Aký výsledok?', 'Aká teplota?', 'Kde je Mars?'])]
                    for text, topic, answer in zip(texts, [['ed1', 'ed2'], ['background'], []],
                                                   [['ed1', 'ed2'], [], []])]}


def encode(data):
    return json.dumps(data, ensure_ascii=True, separators=(',', ':')).encode()


@pytest.mark.parametrize('axis', ['topic', 'answer'])
@pytest.mark.parametrize('section,index,key,value', [
    ('documents', 0, 'id', 'bad id'),
    ('documents', 0, 'id', ''),
    ('documents', 0, 'text', 123),
    ('documents', 0, 'text', ''),
    ('documents', 0, 'text', 'x' * 1001),
    ('documents', 0, 'text', 'line\nbreak'),
    ('documents', 0, 'text', ' padded '),
    ('queries', 0, 'text', None),
    ('queries', 0, 'text', ''),
    ('queries', 0, 'text', 'q' * 257),
    ('queries', 0, 'text', 'bad\tquery'),
    ('queries', 0, 'text', ' trailing '),
], ids=['invalid-id', 'empty-id', 'nontext-document', 'empty-document', 'long-document',
        'multiline-document', 'padded-document', 'nontext-query', 'empty-query', 'long-query',
        'control-query', 'padded-query'])
def test_invalid_gold_fields(axis, section, index, key, value):
    data = fixture()
    if key == 'id':
        old = data[section][index][key]
        for query in data['queries']:
            for name in ('topic', 'answer'):
                query[name] = [value if item == old else item for item in query[name]]
    data[section][index][key] = value
    with pytest.raises(ValueError):
        project(encode(data), axis)


@pytest.mark.parametrize('axis', ['topic', 'answer'])
@pytest.mark.parametrize('kind', ['document', 'cross-language-query', 'language'])
def test_duplicate_or_invalid_reporting_identity(axis, kind):
    data = fixture()
    if kind == 'document':
        data['documents'][1]['text'] = data['documents'][0]['text']
    elif kind == 'cross-language-query':
        data['queries'][3]['text'] = data['queries'][0]['text']
    else:
        for query in data['queries'][:3]:
            query['language'] = 'bad language'
    with pytest.raises(ValueError):
        project(encode(data), axis)


@pytest.mark.parametrize('make', [bytearray, lambda x: x.decode(), lambda x: None],
                         ids=['mutable-bytes', 'str', 'none'])
def test_immutable_input(make):
    with pytest.raises(ValueError):
        project(make(encode(fixture())), 'topic')


def test_projection_bytes_remain_accepted_and_labels_distinct():
    data = fixture()
    raw = encode(data)
    for axis, negative in [('topic', 3), ('answer', 6)]:
        result, categories = project(raw, axis)
        docs, queries = load_gold(result)
        assert docs == {d['id']: d['text'] for d in data['documents']}
        assert sum(not q[2] for q in queries) == negative
        assert all(row == {'answer': 1, 'topic_only': 1, 'off_topic': 1}
                   for row in categories.values())
        expected = {'schema': 'carr-retrieval-gold/1', 'documents': data['documents'],
                    'queries': [{'language': q['language'], 'text': q['text'], 'relevant': q[axis]}
                                for q in data['queries']]}
        assert result == (json.dumps(expected, ensure_ascii=False, allow_nan=False, indent=2) + '\n').encode()


def test_cli_invalid_projection_never_creates_output(tmp_path, monkeypatch):
    data = fixture()
    data['documents'][0]['text'] = 123
    raw = encode(data)
    source, output = tmp_path / 'input.json', tmp_path / 'output.json'
    source.write_bytes(raw)
    monkeypatch.setattr(sys, 'argv', ['project', '--fixture', str(source), '--axis', 'topic',
                                     '--output', str(output)])
    with pytest.raises(ValueError):
        main()
    assert source.read_bytes() == raw
    assert not output.exists()


def test_output_bound_is_checked_before_publication():
    ids = [f'{i:064d}' for i in range(100)]
    data = {'schema': 'carr-retrieval-intents/1',
            'documents': [{'id': key, 'text': '界' * 995 + f'{i:03d}'} for i, key in enumerate(ids)],
            'queries': [{'language': 'en', 'text': f'Question {i}',
                         'topic': ids if i < 99 else [], 'answer': ids[:1] if i == 0 else []}
                        for i in range(100)]}
    raw = json.dumps(data, ensure_ascii=False, separators=(',', ':')).encode()
    assert len(raw) <= MAX_BYTES
    with pytest.raises(ValueError, match='1 MiB'):
        project(raw, 'topic')
    # The answer projection fits and uses the same documents and query texts.
    result, _ = project(raw, 'answer')
    assert len(result) <= MAX_BYTES
    assert len(load_gold(result)[1]) == 100
