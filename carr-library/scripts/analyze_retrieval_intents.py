"""Separate topical discovery from gold-labelled answer support in rank receipts.

This is an offline audit of two verified projections, not an answer classifier,
model execution, citation verification or a release decision. A positive gold
label denotes a document containing evidence, not proof of any generated answer.
"""
import argparse
from hashlib import sha256
import json
from pathlib import Path


CATEGORIES = ('answer', 'topic_only', 'off_topic')


def classify(order, topic, answer, k):
    """Use the same first-k unique-edition ranking as evaluate_retrieval.score."""
    ranks = tuple(dict.fromkeys(order))[:k]
    category = 'answer' if answer else 'topic_only' if topic else 'off_topic'
    answer_rank = next((i for i, n in enumerate(ranks, 1) if n in answer), None)
    topic_rank = next((i for i, n in enumerate(ranks, 1) if n in topic), None)
    return {'category': category, 'returned': len(ranks),
            'answer_hits': sum(n in answer for n in ranks),
            'topic_only_hits': sum(n in topic and n not in answer for n in ranks),
            'off_topic_hits': sum(n not in topic for n in ranks),
            'first_answer_rank': answer_rank, 'first_topic_rank': topic_rank,
            'answer_recall': len(set(ranks) & answer) / len(answer) if answer else None}


def summarize(rows):
    """Denominators are explicit; an absent category never becomes zero rate."""
    result = {}
    for category in CATEGORIES:
        group = [r for r in rows if r['category'] == category]
        count = len(group)
        any_results = sum(r['returned'] > 0 for r in group)
        topic_found = sum(r['first_topic_rank'] is not None for r in group)
        answer_found = sum(r['first_answer_rank'] is not None for r in group)
        background_only = sum(r['topic_only_hits'] > 0 and not r['answer_hits'] for r in group)
        off_topic = sum(r['off_topic_hits'] > 0 for r in group)
        result[category] = {
            'queries': count, 'queries_with_results': any_results,
            'queries_with_topic': topic_found, 'queries_with_answer': answer_found,
            'queries_with_background_without_answer': background_only,
            'queries_with_off_topic_hits': off_topic,
            'result_rate': any_results / count if count else None,
            'topic_coverage': topic_found / count if count else None,
            'answer_coverage': answer_found / count if category == 'answer' and count else None,
            'mean_answer_recall': (sum(r['answer_recall'] for r in group) / count
                                   if category == 'answer' and count else None),
            'off_topic_hit_rate': off_topic / count if count else None,
        }
    return result


def analyze(raw, topic_report, answer_report):
    # Reuse the canonical projection and receipt checks, including stable rank
    # order, exact fixture bytes, metrics, and execution identity across axes.
    from project_retrieval_intents import project
    from evaluate_retrieval import load_gold
    from verify_retrieval_receipt import compare_axes

    topic_raw, _ = project(raw, 'topic')
    answer_raw, _ = project(raw, 'answer')
    differences = compare_axes(topic_raw, topic_report, answer_raw, answer_report)
    if any(differences.values()):
        raise ValueError('Intent axes have different ranks; cannot compare labels.')
    docs, topics = load_gold(topic_raw)
    _, answers = load_gold(answer_raw)
    ordinals = {key: i for i, key in enumerate(docs, 1)}
    labels = [(lang, {ordinals[n] for n in topic}, {ordinals[n] for n in answer})
              for (lang, _, topic), (_, _, answer) in zip(topics, answers)]
    k = topic_report['k']
    modes = {}
    for mode in topic_report['executed_modes']:
        rows = [dict(ordinal=i, language=lang,
                     **classify(case['returned_document_ordinals'], topic, answer, k))
                for i, (case, (lang, topic, answer)) in enumerate(
                    zip(topic_report['modes'][mode]['cases'], labels), 1)]
        modes[mode] = {'overall': summarize(rows), 'cases': rows,
                       'by_language': {lang: summarize([r for r in rows if r['language'] == lang])
                                       for lang in sorted({r['language'] for r in rows})}}
    return {'schema': 'carr-retrieval-intent-analysis/1',
            'fixture_sha256': sha256(raw).hexdigest(),
            'topic_fixture_sha256': sha256(topic_raw).hexdigest(),
            'answer_fixture_sha256': sha256(answer_raw).hexdigest(),
            'k': k, 'axis_rank_identity': 'MATCH', 'engine_execution': 'NOT_REVERIFIED',
            'source_integrity': 'NOT_REVERIFIED', 'qualification': 'NOT_DECIDED',
            'modes': modes}


def main():
    from evaluate_retrieval import unique_object
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--fixture', required=True, type=Path)
    parser.add_argument('--topic-report', required=True, type=Path)
    parser.add_argument('--answer-report', required=True, type=Path)
    args = parser.parse_args()

    def read(path, maximum):
        with path.open('rb') as stream:
            raw = stream.read(maximum + 1)
        if not 0 < len(raw) <= maximum:
            raise ValueError('Input size outside bound.')
        return raw

    def report(path):
        return json.loads(read(path, 4 * 1024 * 1024), object_pairs_hook=unique_object)

    result = analyze(read(args.fixture, 1024 * 1024), report(args.topic_report),
                     report(args.answer_report))
    print(json.dumps(result, allow_nan=False, ensure_ascii=False))


if __name__ == '__main__':
    main()
