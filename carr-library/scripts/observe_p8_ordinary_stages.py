"""Development-only passive stage observations; never a quality receipt.

Use only with the existing ordinary P8 replay's sealed synthetic development
fixture. No extra rank, tokenizer, or model calls; no source text in receipts.
"""
from hashlib import sha256
from math import isfinite
from unittest.mock import patch


def digest(text):
    return sha256(text.encode('utf-8', errors='strict')).hexdigest()


def trace_search(app, workspace, edition, query, *, timeout, semantic, joint, thematic):
    """Return the unmodified ordinary hits and a separate diagnostic receipt."""
    ranker = app.semantic_ranker
    rank, cosine = ranker.rank, semantic.cosine_scores
    admit, score_pairs, search = joint.admit_same_anchor, ranker.pair_scorer.score_pairs, thematic.search
    stages = {'rank': [], 'cosine': [], 'admission': [], 'pair_calls': [], 'lexical_calls': []}

    def observe_rank(q, candidates, **options):
        row = {'query_sha256': digest(q), 'selected_edition_id': options.get('selected_edition_id'),
               'windows': [{'key': list(key), 'source_sha256': digest(value)} for key, value in candidates]}
        stages['rank'].append(row)
        result = rank(q, candidates, **options)
        row['returned_keys'] = [list(key) for key in result]
        return result

    def observe_cosine(*args, **kwargs):
        result = cosine(*args, **kwargs)
        stages['cosine'].append([{'key': list(key), 'score_hex': float(value).hex()} for key, value in result])
        return result

    def observe_admit(q, scored, by_key, scorer, cutoff, **options):
        row = {'query_sha256': digest(q), 'selected_edition': options['selected_edition'],
               'cutoff_hex': float(cutoff).hex(),
               'candidates': [{'key': list(key), 'cosine_hex': float(value).hex(),
                               'source_sha256': digest(by_key[key])} for key, value in scored]}
        stages['admission'].append(row)
        result = admit(q, scored, by_key, scorer, cutoff, **options)
        row['admitted'] = result
        return result

    def observe_pairs(pairs, **options):
        row = {'pairs': [{'query_sha256': digest(q), 'source_sha256': digest(s)} for q, s in pairs]}
        stages['pair_calls'].append(row)
        result = score_pairs(pairs, **options)
        row['results'] = [{k: value[k] for k in ('input_ids_sha256', 'pair_tokens', 'no_logit_f32_hex',
                                                'yes_logit_f32_hex', 'score')} for value in result]
        return result

    def observe_lexical(*args, **options):
        result = search(*args, **options)
        stages['lexical_calls'].append({'question_fallback': options.get('question_fallback', False),
            'hits': [{'edition_id': hit['edition_id'], 'revision_id': hit['revision_id'],
                      'passage_id': hit['passage_id']} for hit in result]})
        return result

    statuses = []
    with patch.object(ranker, 'rank', observe_rank), patch.object(semantic, 'cosine_scores', observe_cosine), \
            patch.object(joint, 'admit_same_anchor', observe_admit), \
            patch.object(ranker.pair_scorer, 'score_pairs', observe_pairs), patch.object(thematic, 'search', observe_lexical):
        hits = app.search(workspace, query, mode='semantic', edition_id=edition, limit=100,
                          timeout=timeout, on_status=statuses.append)
    if statuses or len(stages['rank']) != 1 or len(stages['cosine']) != 1:
        raise ValueError('Ordinary semantic route degraded or did not make exactly one rank and cosine call.')
    observed = stages['rank'][0]
    if observed['selected_edition_id'] != edition or observed['query_sha256'] != digest(query):
        raise ValueError('Observed ordinary rank changed the explicit query/edition identity.')
    if [v['key'] for v in observed['windows']] != [v['key'] for v in stages['cosine'][0]]:
        raise ValueError('Observed cosine inventory differs from the original ordinary window inventory.')
    if len(stages['admission']) > 1 or len(stages['pair_calls']) > 1:
        raise ValueError('Unexpected repeated admission or pair invocation.')
    for row in stages['pair_calls']:
        if len(row['pairs']) != len(row['results']) or not 1 <= len(row['pairs']) <= 4:
            raise ValueError('Incomplete bounded native pair receipt.')
        if any(not isfinite(item['score']) for item in row['results']):
            raise ValueError('Nonfinite observed pair score.')
    # LibraryApp.search returns immutable SearchResult objects, not the
    # dictionaries used by thematic.search. The public result has no passage_id.
    # Preserve stable edition/revision and exact quotation digest, not random
    # selection refs, bibliographic metadata, or private source text.
    stages['final'] = [{'edition_id': hit.edition_id, 'revision_id': hit.revision,
                        'quote_sha256': digest(hit.quote), 'verified': hit.verified}
                       for hit in hits]
    return hits, stages
