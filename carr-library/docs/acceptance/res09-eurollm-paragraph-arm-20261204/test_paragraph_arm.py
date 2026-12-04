import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import paragraph_arm as arm
import probe


class ParagraphTests(unittest.TestCase):
    def setUp(self):
        self.rows = [dict(direction=d, id=i, source='First.\r\n \r\nSecond.',
                          source_sha256=probe.text_sha('First.\r\n \r\nSecond.'))
                     for d, i in sorted(arm.KEYS)]
        self.reader = patch.object(arm, 'READ_CORPUS', return_value=self.rows)
        self.reader.start()
        self.addCleanup(self.reader.stop)

    def test_exact_plan(self):
        parts = arm.plan(b'fixture')
        self.assertEqual(len(parts), 8)
        self.assertEqual([p['source'] for p in parts[:2]], ['First.', 'Second.'])
        self.assertEqual(len({(p['direction'], p['id']) for p in parts}), 8)
        self.assertTrue(all(p['source_sha256'] == probe.text_sha(p['source']) for p in parts))

    def test_missing_source(self):
        self.rows.pop()
        with self.assertRaisesRegex(ValueError, 'inventory'):
            arm.plan(b'fixture')

    def test_bad_boundary(self):
        self.rows[0]['source'] = 'Single paragraph.'
        with self.assertRaisesRegex(ValueError, 'boundaries'):
            arm.plan(b'fixture')

    def fixture(self, path):
        rows = []
        for p in arm.plan(b'fixture'):
            request = probe.wire(p['source'], p['direction'])
            result = '  translated ' + p['source'] + '  '
            settings = dict(max_tokens=512, temperature=0, seed=42, top_k=1,
                            top_p=1, min_p=0, repeat_penalty=1, ignore_eos=False,
                            stream=False, stop=[])
            response = dict(index=0, content=result, model=probe.MODEL_ALIAS,
                            prompt=probe.expected_echo(request['prompt']), stop=True,
                            stop_type='eos', stopping_word='', truncated=False,
                            tokens_evaluated=20, tokens_predicted=10, generation_settings=settings)
            label = p['direction'] + '-' + p['id']
            for kind, value in [('request', request), ('response', response)]:
                (path / (label + '-' + kind + '.json')).write_text(json.dumps(value), encoding='utf-8')
            rows.append(dict(p, status='PASS', derivative=result, derivative_sha256=probe.text_sha(result)))
        report = dict(status='COMPLETE', rows_completed=8, model_revision=probe.MODEL_REVISION,
                      corpus_sha256=probe.CORPUS_SHA, model_after_sha256=probe.MODEL[2],
                      runtime_inventory=['fixture'], runtime_inventory_after=['fixture'], server_exit=0, rows=rows)
        self.save(path, report)
        return report

    def save(self, path, report):
        (path / 'result.json').write_text(json.dumps(report), encoding='utf-8')

    def test_reassemble(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            self.fixture(path)
            result = arm.assemble(b'fixture', path)
            self.assertEqual(len(result['rows']), 4)
            self.assertEqual(result['rows'][0]['derivative'], 'translated First.\r\n \r\ntranslated Second.')
            self.assertEqual(result['professional_quality'], 'NOT_ACCEPTED')

    def test_fail_closed(self):
        for mode, pattern in [('missing', 'Missing'), ('duplicate', 'duplicate'),
                              ('changed_model', 'changed'), ('changed_source', 'source'),
                              ('changed_derivative', 'derivative'), ('changed_request', 'request'),
                              ('changed_inventory', 'changed'), ('extra_paragraph', 'additional paragraph')]:
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp)
                report = self.fixture(path)
                p = report['rows'][0]
                prefix = p['direction'] + '-' + p['id']
                if mode == 'missing': report['rows'].pop()
                if mode == 'duplicate': report['rows'].append(p)
                if mode == 'changed_model': report['model_after_sha256'] = 'bad'
                if mode == 'changed_inventory': report['runtime_inventory_after'] = []
                if mode == 'changed_source': p['source'] = 'bad'
                if mode == 'changed_derivative': p['derivative'] = 'bad'
                if mode == 'changed_request':
                    f = path / (prefix + '-request.json')
                    req = json.loads(f.read_text()); req['temperature'] = 1
                    f.write_text(json.dumps(req))
                if mode == 'extra_paragraph':
                    f = path / (prefix + '-response.json')
                    response = json.loads(f.read_text()); response['content'] = 'x\n\ny'
                    f.write_text(json.dumps(response))
                    p['derivative'] = response['content']; p['derivative_sha256'] = probe.text_sha(p['derivative'])
                self.save(path, report)
                with self.assertRaisesRegex(ValueError, pattern):
                    arm.assemble(b'fixture', path)


if __name__ == '__main__':
    unittest.main()
