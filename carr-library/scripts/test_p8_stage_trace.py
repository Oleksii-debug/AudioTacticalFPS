import json
import socket
from types import SimpleNamespace
import unittest
from observe_p8_ordinary_stages import digest, trace_search, compare_first_pair
from run_p8_stage_trace import block_python_connection_paths, reproduction_summary


class StageTrace(unittest.TestCase):
    def run_pipeline(self, *, admit_pair=True, fail=False, request_fallback=False, actual_fallback=False):
        query, source = 'private-query', 'private-window'
        key = ('workspace', 'edition', 'revision', 'window')
        hit = dict(edition_id='edition', revision_id='revision', passage_id='window',
                   start=0, end=len(source), raw_quote=source)
        if actual_fallback:
            hit['question_fallback'] = True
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
            thematic.search(workspace, (), q, question_fallback=request_fallback)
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
        self.assertEqual(trace['lexical_calls'][0], dict(question_fallback=request_fallback,
            hits=[dict(edition_id='edition', revision_id='revision', passage_id='window',
                       question_fallback=actual_fallback, start=0, end=len(source), quote_sha256=digest(source))]))

    def test_requested_fallback_is_not_actual_fallback(self):
        self.run_pipeline(request_fallback=True, actual_fallback=False)
        self.run_pipeline(request_fallback=True, actual_fallback=True)

    def test_exact_calls_and_unmodified_result(self):
        self.run_pipeline()

    def test_no_pair_invocation_on_refusal(self):
        self.run_pipeline(admit_pair=False)

    def test_original_failure_restores_every_wrapper(self):
        self.run_pipeline(fail=True)


class FirstPairComparison(unittest.TestCase):
    def test_all_stage_classifications(self):
        from copy import deepcopy
        anchor = dict(whole_cosine=.5, selected_eligible=True, score=1., query_sha256='q',
                      window_sha256='s', input_ids_sha256='i', pair_tokens=4,
                      no_logit_f32_hex='0', yes_logit_f32_hex='1')
        first = dict(anchors=[anchor], lexical=False)
        stages = dict(rank=[dict(query_sha256='q', windows=[dict(key=['w'], source_sha256='s')],
                                 returned_keys=[['w']])],
                      cosine=[[dict(key=['w'], score_hex=(.5).hex())]],
                      pair_calls=[dict(pairs=[dict(query_sha256='q', source_sha256='s')],
                                       results=[dict(input_ids_sha256='i', pair_tokens=4, score=1.,
                                                     no_logit_f32_hex='0', yes_logit_f32_hex='1')])],
                      lexical_calls=[dict(hits=[])], final=[{}])
        for expected, change in (
                ('NONE', lambda t: None),
                ('QUERY_OR_WINDOW_IDENTITY', lambda t: t['rank'][0].update(query_sha256='x')),
                ('PAIR_ELIGIBILITY', lambda t: t.update(pair_calls=[])),
                ('PAIR_TEXT_IDENTITY', lambda t: t['pair_calls'][0]['pairs'][0].update(source_sha256='x')),
                ('PAIR_TOKEN_IDENTITY', lambda t: t['pair_calls'][0]['results'][0].update(input_ids_sha256='x')),
                ('NATIVE_PAIR_OUTPUT', lambda t: t['pair_calls'][0]['results'][0].update(score=-1.)),
                ('RANK_ADMISSION', lambda t: t['rank'][0].update(returned_keys=[])),
                ('LEXICAL_MATCH', lambda t: t['lexical_calls'][0].update(hits=[{}])),
                ('FINAL_FUSION', lambda t: t.update(final=[])),
                ('COSINE_ONLY', lambda t: t['cosine'][0][0].update(score_hex=(.51).hex()))):
            with self.subTest(stage=expected):
                live = deepcopy(stages)
                change(live)
                self.assertEqual(compare_first_pair(live, first, 0.)['first_difference'], expected)

        for actual_marker in (False, True):
            with self.subTest(actual_marker=actual_marker):
                live = deepcopy(stages)
                live['lexical_calls'].append(dict(question_fallback=True, hits=[dict(question_fallback=actual_marker)]))
                compared = compare_first_pair(live, first, 0.)
                self.assertIs(compared['live_corroborated'], actual_marker)
                self.assertFalse(compared['live_lexical'])


class OriginalReportBinding(unittest.TestCase):
    def test_exact_archived_identity_is_pinned(self):
        import run_p8_stage_trace as driver
        self.assertEqual(driver.ORIGINAL_REPORT_BYTES, 518183)
        self.assertEqual(driver.ORIGINAL_REPORT_SHA256,
                         'c51ca5b6c017109f6215b89525c4c2b3942217f361b304fbd43db5eadd55579c')

    def test_receipt_identity_rejects_semantically_equivalent_or_changed_bytes(self):
        from hashlib import sha256
        from unittest.mock import patch
        import run_p8_stage_trace as driver
        original = b'{"status":"FAIL"}\n'
        with patch.object(driver, 'ORIGINAL_REPORT_BYTES', len(original)), \
                patch.object(driver, 'ORIGINAL_REPORT_SHA256', sha256(original).hexdigest()):
            self.assertIs(driver.verify_original_report(original), original)
            for changed in (original[:-1], original.replace(b'FAIL', b'PASS'),
                            original.replace(b'"status"', b'"Status"'), bytearray(original)):
                with self.subTest(changed=changed):
                    with self.assertRaisesRegex(ValueError, 'byte identity differs'):
                        driver.verify_original_report(changed)


class OriginalAdmissionReproduction(unittest.TestCase):
    def rows(self):
        return [dict(ordinal=i, status='COMPLETE', development_admitted=i % 2 == 0,
                     original_ordinary_admitted=(i % 2 == 0) != (i <= 23),
                     admitted=(i % 2 == 0) != (i <= 23)) for i in range(1, 385)]

    def test_exact_reproduction_preserves_all_original_mismatches(self):
        report = reproduction_summary(self.rows(), list(range(1, 24)))
        self.assertEqual(report['status'], 'EXACT_ORIGINAL_ADMISSION_REPRODUCED')
        self.assertEqual(report['reproduced_mismatch_ordinals'], list(range(1, 24)))
        self.assertEqual(report['instrumented_mismatch_ordinals'], list(range(1, 24)))
        self.assertEqual(report['changed_ordinary_admission_ordinals'], [])
        self.assertEqual(report['quality_acceptance'], 'NOT_ASSESSED')

    def test_same_mismatch_count_does_not_hide_changed_ordinals(self):
        rows = self.rows()
        for i in (0, 23):
            rows[i]['admitted'] = not rows[i]['admitted']
        report = reproduction_summary(rows, list(range(1, 24)))
        self.assertEqual(report['status'], 'ORIGINAL_ADMISSION_DRIFT')
        self.assertEqual(len(report['instrumented_mismatch_ordinals']), 23)
        self.assertEqual(report['reproduced_mismatch_ordinals'], list(range(2, 24)))
        self.assertEqual(report['no_longer_reproduced_ordinals'], [1])
        self.assertEqual(report['new_mismatch_ordinals'], [24])
        self.assertEqual(report['changed_ordinary_admission_ordinals'], [1, 24])
        self.assertEqual(report['quality_acceptance'], 'NOT_ASSESSED')

    def test_no_longer_reproduced_is_not_quality_acceptance(self):
        rows = self.rows()
        for row in rows:
            row['admitted'] = row['development_admitted']
        report = reproduction_summary(rows, list(range(1, 24)))
        self.assertEqual(report['status'], 'ORIGINAL_ADMISSION_DRIFT')
        self.assertEqual(report['no_longer_reproduced_ordinals'], list(range(1, 24)))
        self.assertEqual(report['instrumented_mismatch_ordinals'], [])
        self.assertEqual(report['quality_acceptance'], 'NOT_ASSESSED')

    def test_rejects_incomplete_reordered_non_boolean_and_changed_original(self):
        for mutate in (lambda rows: rows.pop(),
                       lambda rows: rows[0].update(ordinal=2),
                       lambda rows: rows[0].update(status='INCOMPLETE'),
                       lambda rows: rows[0].update(admitted=1),
                       lambda rows: rows[0].update(original_ordinary_admitted=rows[0]['development_admitted'])):
            with self.subTest(mutate=mutate):
                rows = self.rows()
                mutate(rows)
                with self.assertRaises(ValueError):
                    reproduction_summary(rows, list(range(1, 24)))
        with self.assertRaises(ValueError):
            reproduction_summary(self.rows(), list(range(2, 25)))


class ConnectionGuard(unittest.TestCase):
    def test_real_socket_targets_are_blocked_and_restored(self):
        targets = [(socket.socket, 'connect'), (socket.socket, 'connect_ex'),
                   (socket, 'create_connection'), (socket, 'getaddrinfo')]
        originals = [getattr(owner, name) for owner, name in targets]
        with socket.socket() as sock:
            with self.assertRaisesRegex(RuntimeError, 'sentinel'):
                with block_python_connection_paths():
                    for (owner, name), original in zip(targets, originals):
                        self.assertIsNot(getattr(owner, name), original)
                    for call in (sock.connect, sock.connect_ex, socket.create_connection, socket.getaddrinfo):
                        with self.assertRaisesRegex(AssertionError, 'Network forbidden'):
                            call(None)
                    raise RuntimeError('sentinel')
        for (owner, name), original in zip(targets, originals):
            self.assertIs(getattr(owner, name), original)


if __name__ == '__main__':
    unittest.main()
