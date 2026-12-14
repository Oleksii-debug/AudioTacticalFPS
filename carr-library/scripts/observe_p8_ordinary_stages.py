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
                      'passage_id': hit['passage_id'],
                      'question_fallback': hit.get('question_fallback', False) is True,
                      'start': hit['start'], 'end': hit['end'],
                      'quote_sha256': digest(hit['raw_quote'])} for hit in result]})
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


def compare_first_pair(stages, first, cutoff):
    """Compare a live sealed trace with the immutable first direct pair."""
    if len(first['anchors']) != 1 or len(stages['rank']) != 1 or len(stages['cosine']) != 1:
        raise ValueError('Expected one frozen direct anchor and one ordinary rank.')
    anchor = first['anchors'][0]
    rank = stages['rank'][0]
    windows, scores = rank['windows'], stages['cosine'][0]
    out = {'direct_cosine_hex': float(anchor['whole_cosine']).hex(),
           'direct_eligible': anchor['selected_eligible'],
           'direct_score_hex': float(anchor['score']).hex(),
           'direct_lexical': first['lexical'],
           'live_lexical': bool(stages['lexical_calls'] and stages['lexical_calls'][0]['hits']),
           'live_corroborated': any(call['question_fallback'] and
                                    any(hit['question_fallback'] for hit in call['hits'])
                                    for call in stages['lexical_calls'][1:]),
           'live_rank_admitted': bool(rank['returned_keys']),
           'live_final_admitted': bool(stages['final'])}
    if rank['query_sha256'] != anchor['query_sha256'] or len(windows) != 1 or windows[0]['source_sha256'] != anchor['window_sha256']:
        out['first_difference'] = 'QUERY_OR_WINDOW_IDENTITY'
        return out
    if len(scores) != 1 or scores[0]['key'] != windows[0]['key']:
        raise ValueError('Live score does not bind to the observed window.')
    score = float.fromhex(scores[0]['score_hex'])
    if not isfinite(score):
        raise ValueError('Nonfinite live cosine.')
    calls = stages['pair_calls']
    out.update(live_cosine_hex=score.hex(), cosine_equal=score.hex() == out['direct_cosine_hex'],
               live_pair_called=bool(calls))
    if bool(calls) != anchor['selected_eligible']:
        out['first_difference'] = 'PAIR_ELIGIBILITY'
        return out
    if calls:
        if len(calls) != 1 or len(calls[0]['pairs']) != 1 or len(calls[0]['results']) != 1:
            raise ValueError('Unexpected pair count for single-window fixture.')
        pair, actual = calls[0]['pairs'][0], calls[0]['results'][0]
        if pair['query_sha256'] != anchor['query_sha256'] or pair['source_sha256'] != anchor['window_sha256']:
            out['first_difference'] = 'PAIR_TEXT_IDENTITY'
            return out
        if actual['input_ids_sha256'] != anchor['input_ids_sha256'] or actual['pair_tokens'] != anchor['pair_tokens']:
            out['first_difference'] = 'PAIR_TOKEN_IDENTITY'
            return out
        out.update(live_score_hex=float(actual['score']).hex(),
                   native_logits_equal=all(actual[k] == anchor[k] for k in ('no_logit_f32_hex', 'yes_logit_f32_hex')),
                   pair_cutoff_equal=(actual['score'] >= cutoff) == (anchor['score'] >= cutoff))
        if not out['native_logits_equal'] or out['live_score_hex'] != out['direct_score_hex']:
            out['first_difference'] = 'NATIVE_PAIR_OUTPUT'
            return out
    direct_rank = anchor['selected_eligible'] and anchor['score'] >= cutoff
    if out['live_rank_admitted'] != direct_rank:
        out['first_difference'] = 'RANK_ADMISSION'
    elif out['live_lexical'] != first['lexical']:
        out['first_difference'] = 'LEXICAL_MATCH'
    elif out['live_final_admitted'] != (direct_rank or first['lexical']):
        out['first_difference'] = 'FINAL_FUSION'
    elif not out['cosine_equal']:
        out['first_difference'] = 'COSINE_ONLY'
    else:
        out['first_difference'] = 'NONE'
    return out
