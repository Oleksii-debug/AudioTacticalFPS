import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
import paired_hymt3 as p


class Contracts(unittest.TestCase):
    def test_scoped_writer(self):
        def original(provider, model=None, *, schema=None):
            return schema
        writer = SimpleNamespace(HYMT_SCHEMA=p.OLD, profile_splitter=original)
        state = SimpleNamespace(HYMT_SENTENCE_SCHEMA=p.NEW, profile_splitter=original,
                                LOCAL_TRANSLATION_PROVIDER='local')
        with self.assertRaises(RuntimeError):
            with p.selected_schema(writer, state, True):
                self.assertEqual(writer.HYMT_SCHEMA, p.NEW)
                self.assertEqual(writer.profile_splitter('local', p.FAMILY), p.NEW)
                self.assertEqual(writer.profile_splitter('local', p.FAMILY, schema=p.OLD), p.OLD)
                self.assertIsNone(writer.profile_splitter('other', p.FAMILY))
                self.assertIsNone(writer.profile_splitter('local', 'different-model'))
                raise RuntimeError('deliberate')
        self.assertEqual(writer.HYMT_SCHEMA, p.OLD)
        self.assertIs(writer.profile_splitter, original)

    def test_wrong_authority(self):
        writer = SimpleNamespace(HYMT_SCHEMA='wrong', profile_splitter=lambda: None)
        with self.assertRaisesRegex(ValueError, 'authority'):
            with p.selected_schema(writer, SimpleNamespace(), True):
                self.fail('unexpected writer admitted')

    def make_pair(self, root):
        reports, schemas = {}, {}
        for arm, schema in (('baseline', p.OLD), ('candidate', p.NEW)):
            rows = []
            for direction in p.DIRECTIONS:
                folder = root / arm / direction
                folder.mkdir(parents=True)
                source = direction.encode()
                translated = (arm + direction).encode()
                (folder / 'original.txt').write_bytes(source)
                (folder / 'translated.txt').write_bytes(translated)
                rows.append(dict(direction=direction, source_sha256=p.digest(source),
                                 posts=2, accepted_before_resume=1,
                                 observed_response_sha256=['a', 'b'],
                                 files={'translated.txt': p.digest(translated)}))
            reports[arm] = dict(status='APPLICATION_PATH_PASS', directions=rows)
            schemas[arm] = [schema, schema]
        return reports, schemas

    def test_pair_accepts_different_output_without_quality_claim(self):
        with TemporaryDirectory() as temp:
            reports, schemas = self.make_pair(Path(temp))
            result = p.verify_pair(Path(temp), reports, schemas)
            self.assertEqual([x['direction'] for x in result], list(p.DIRECTIONS))
            self.assertTrue(all(not x['outputs_equal'] for x in result))

    def test_negative_pair_mutations(self):
        for mutation in ('source', 'derivative', 'schema', 'count', 'pause', 'direction', 'status'):
            with self.subTest(mutation=mutation), TemporaryDirectory() as temp:
                root = Path(temp)
                reports, schemas = self.make_pair(root)
                row = reports['candidate']['directions'][0]
                if mutation == 'source':
                    (root / 'candidate/en-uk/original.txt').write_bytes(b'changed')
                elif mutation == 'derivative':
                    (root / 'candidate/en-uk/translated.txt').write_bytes(b'changed')
                elif mutation == 'schema':
                    schemas['candidate'][0] = p.OLD
                elif mutation == 'count':
                    row['posts'] = 3
                elif mutation == 'pause':
                    row['accepted_before_resume'] = 0
                elif mutation == 'direction':
                    row['direction'] = 'uk-en'
                else:
                    reports['candidate']['status'] = 'FAIL'
                with self.assertRaises(ValueError):
                    p.verify_pair(root, reports, schemas)

    def test_wire_rejects_reorder_tamper_and_extra(self):
        with TemporaryDirectory() as temp:
            path = Path(temp) / 'wire.jsonl'
            def row(q, source, target, response):
                return dict(request=dict(q=q, source=source, target=target, format='text'),
                            response_hex=response.hex(), response_sha256=p.digest(response))
            rows = [row('Hi', 'en', 'uk', b'first'), row('Hi', 'uk', 'en', b'second')]
            report = dict(directions=[dict(direction='en-uk', observed_response_sha256=[p.digest(b'first')]),
                                      dict(direction='uk-en', observed_response_sha256=[p.digest(b'second')])])
            def write(values):
                path.write_text(''.join(json.dumps(value) + '\n' for value in values), encoding='utf-8')
            write(rows)
            self.assertEqual(p.verify_wire(path, report), 2)
            for changed in (rows[::-1], rows + rows, [dict(rows[0], response_hex='00'), rows[1]]):
                write(changed)
                with self.assertRaises(ValueError):
                    p.verify_wire(path, report)

    def test_evidence_no_overwrite(self):
        with TemporaryDirectory() as temp:
            path = Path(temp) / 'record.json'
            p.write_json(path, {'value': 1})
            with self.assertRaises(FileExistsError):
                p.write_json(path, {'value': 2})
            self.assertEqual(json.loads(path.read_text()), {'value': 1})


if __name__ == '__main__':
    unittest.main()
