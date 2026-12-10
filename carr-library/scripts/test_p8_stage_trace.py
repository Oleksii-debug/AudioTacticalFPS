import json
from types import SimpleNamespace
import unittest
from observe_p8_ordinary_stages import digest, trace_search


class StageTrace(unittest.TestCase):
    def run_pipeline(self, *, admit_pair=True, fail=False):
        query, source = 'private-query', 'private-window'
        key = ('workspace', 'edition', 'revision', 'window')
        hit = dict(edition_id='edition', revision_id='revision', passage_id='window')
        # Match the actual public SearchResult attribute contract, separate
        # from the internal thematic dictionary contract.
        public_hit = SimpleNamespace(edition_id='edition', revision='revision',
                                     quote=source, verified=True, ref='random-ref')
        hits, calls = (public_hit,), []
        result = dict(input_ids_sha256='a'*64, pair_tokens=4, no_logit_f32_hex='00000000',
                      yes_logit_f32_hex='0000803f', score=1.0)
        def cosine(*args):
            calls.append('cosine'); return [(key, .5)]
        def pair(pairs, **options):
            calls.append('pair'); return [result]
        def admit(q, scored, by_key, scorer, cutoff, **options):
            calls.append('admit')
            return bool(scorer.score_pairs([(q, by_key[key])])[0]['score'] >= cutoff) if admit_pair else False
        def lexical(*args, **options):
            calls.append('lexical'); return [hit]
        semantic = SimpleNamespace(cosine_scores=cosine)
        joint = SimpleNamespace(admit_same_anchor=admit)
        thematic = SimpleNamespace(search=lexical)
        scorer = SimpleNamespace(score_pairs=pair)
        def rank(q, candidates, **options):
            calls.append('rank')
            scores = semantic.cosine_scores(q, candidates)
            if fail:
                raise RuntimeError('original failure')
            return [key] if joint.admit_same_anchor(q, scores, dict(candidates), scorer, .0,
                                                     selected_edition=True) else []
        ranker = SimpleNamespace(rank=rank, pair_scorer=scorer)
        def search(workspace, q, **options):
            thematic.search(workspace, (), q)
            return hits if ranker.rank(q, ((key, source),), selected_edition_id=options['edition_id']) else ()
        app = SimpleNamespace(semantic_ranker=ranker, search=search)
        run = lambda: trace_search(app, 'workspace', 'edition', query, timeout=1,
                                   semantic=semantic, joint=joint, thematic=thematic)
        if fail:
            with self.assertRaisesRegex(RuntimeError, 'original failure'):
                run()
            self.assertIs(ranker.rank, rank)
            self.assertIs(scorer.score_pairs, pair)
            self.assertIs(semantic.cosine_scores, cosine)
            self.assertIs(joint.admit_same_anchor, admit)
            self.assertIs(thematic.search, lexical)
            return
        actual, trace = run()
        self.assertEqual(calls, ['lexical', 'rank', 'cosine', 'admit'] + (['pair'] if admit_pair else []))
        self.assertEqual(trace['rank'][0]['windows'][0]['source_sha256'], digest(source))
        self.assertEqual(trace['rank'][0]['query_sha256'], digest(query))
        self.assertEqual(len(trace['pair_calls']), int(admit_pair))
        self.assertNotIn(query, json.dumps(trace))
        self.assertNotIn(source, json.dumps(trace))
        if admit_pair:
            self.assertIs(actual, hits)
            self.assertEqual(trace['pair_calls'][0]['results'], [result])
            self.assertEqual(trace['final'], [dict(edition_id='edition', revision_id='revision',
                                                 quote_sha256=digest(source), verified=True)])
            self.assertNotIn('random-ref', json.dumps(trace))
        else:
            self.assertEqual(actual, ())
            self.assertEqual(trace['final'], [])
        self.assertEqual(trace['lexical_calls'][0]['hits'], [hit])

    def test_exact_calls_and_unmodified_result(self):
        self.run_pipeline()

    def test_no_pair_invocation_on_refusal(self):
        self.run_pipeline(admit_pair=False)

    def test_original_failure_restores_every_wrapper(self):
        self.run_pipeline(fail=True)


if __name__ == '__main__':
    unittest.main()
