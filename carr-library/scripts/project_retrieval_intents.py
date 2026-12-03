"""Project synthetic dual-intent labels onto the existing retrieval evaluator.

Topic = useful material on the subject; answer = material supplying the
requested fact or comparative finding (including contradictory findings).
Explicitly unknown values are topical, not supplied facts. This is not a
claim-entailment or answer-generation test.
A topic-only query is not an off-topic negative. No inference or tuning here.
Run the two projected v1 fixtures with scripts/evaluate_retrieval.py separately.
"""
import argparse
import json
from hashlib import sha256
from pathlib import Path

from evaluate_retrieval import load_gold


MAX_BYTES = 1024 * 1024
AXES = ('topic', 'answer')


def _unique(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError('Duplicate JSON key.')
        obj[key] = value
    return obj


def project(raw, axis):
    if type(raw) is not bytes or axis not in AXES or not 0 < len(raw) <= MAX_BYTES:
        raise ValueError('Invalid axis or fixture size.')
    data = json.loads(raw, object_pairs_hook=_unique)
    if (type(data) is not dict or set(data) != {'schema', 'documents', 'queries'}
            or data['schema'] != 'carr-retrieval-intents/1'
            or type(data['documents']) is not list or not 2 <= len(data['documents']) <= 100
            or type(data['queries']) is not list or not 1 <= len(data['queries']) <= 100):
        raise ValueError('Invalid intent fixture schema.')
    ids = set()
    for d in data['documents']:
        if (type(d) is not dict or set(d) != {'id', 'text'}
                or type(d['id']) is not str or d['id'] in ids):
            raise ValueError('Invalid document identity.')
        ids.add(d['id'])
    categories = {}
    queries = []
    for q in data['queries']:
        if (type(q) is not dict or set(q) != {'language', 'text', 'topic', 'answer'}
                or type(q['language']) is not str):
            raise ValueError('Invalid intent query.')
        labels = {}
        for name in AXES:
            values = q[name]
            if (type(values) is not list or any(type(v) is not str or v not in ids for v in values)
                    or len(values) != len(set(values))):
                raise ValueError('Invalid or repeated relevance identity.')
            labels[name] = set(values)
        if not labels['answer'] <= labels['topic']:
            raise ValueError('Answer evidence must also be topical.')
        lang = q['language'].lower()
        category = 'answer' if labels['answer'] else 'topic_only' if labels['topic'] else 'off_topic'
        counts = categories.setdefault(lang, {'answer': 0, 'topic_only': 0, 'off_topic': 0})
        counts[category] += 1
        queries.append({'language': q['language'], 'text': q['text'], 'relevant': q[axis]})
    if any(not all(counts.values()) for counts in categories.values()):
        raise ValueError('Every language needs all three intent categories.')
    # Admit the exact serialized projection using the existing evaluator
    # before publication, including its byte bound and unique query inputs.
    result = {'schema': 'carr-retrieval-gold/1', 'documents': data['documents'], 'queries': queries}
    projected = (json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2) + '\n').encode('utf-8')
    load_gold(projected)
    return projected, categories


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--fixture', required=True, type=Path)
    parser.add_argument('--axis', choices=AXES, required=True)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    with args.fixture.open('rb') as stream:
        raw = stream.read(MAX_BYTES + 1)
    result, categories = project(raw, args.axis)
    # Never overwrite the input or another projection.
    with args.output.open('xb') as stream:
        stream.write(result)
    print(json.dumps({'fixture_sha256': sha256(raw).hexdigest(),
                      'projection_sha256': sha256(result).hexdigest(),
                      'axis': args.axis, 'categories': categories,
                      'inference': 'NOT_RUN'}, ensure_ascii=False))


if __name__ == '__main__':
    main()
