"""Real stdlib metadata/HTTP/path contracts; no network or model execution."""
import copy
from email.message import Message
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
PATH = ROOT / 'scripts/qualification/madlad7/inspect_madlad7_metadata.py'
SPEC = importlib.util.spec_from_file_location('madlad7_metadata_under_test', PATH)
M = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(M)


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True) + '\n').encode()


def fixture(changes=None, metadata_change=None):
    words = ['<unk>', '<s>', '</s>', '<2en>', '<2uk>'] + [
        'v' + str(number) for number in range(255995)]
    bodies = {name: (name + '\n').encode() for name in M.FILES}
    bodies['config.json'] = encoded(M.CONFIG)
    bodies['shared_vocabulary.json'] = encoded(words)
    bodies['README.md'] = (b'---\nlicense: apache-2.0\n---\n'
        b'# MADLAD-400-7B-MT-BT\n--quantization int8_float32\n')
    for name, (size, sha) in M.LFS.items():
        bodies[name] = ('version https://git-lfs.github.com/spec/v1\n'
                        'oid sha256:' + sha + '\nsize ' + str(size) + '\n').encode()
    if changes:
        bodies.update(changes)
    rows = []
    for name, body in bodies.items():
        row = {'rfilename': name, 'size': len(body), 'blobId': M.git_blob(body)}
        if name in M.LFS:
            row['size'] = M.LFS[name][0]
            row['lfs'] = {'size': M.LFS[name][0], 'sha256': M.LFS[name][1]}
        rows.append(row)
    metadata = {'id': M.REPOSITORY, 'sha': M.REVISION, 'private': False,
                'gated': False, 'cardData': {'license': 'apache-2.0'}, 'siblings': rows}
    if metadata_change:
        metadata_change(metadata)
    return bodies, metadata


class Response:
    def __init__(self, body=b'abc', status=200, headers=()):
        self.status, self.body, self.closed = status, io.BytesIO(body), False
        self.headers = Message()
        for name, value in headers:
            self.headers[name] = value

    def read1(self, maximum):
        return self.body.read(maximum)

    def close(self):
        self.closed = True
        self.body.close()


class Connections:
    def __init__(self, responses):
        self.responses, self.created, self.requests = list(responses), [], []

    def __call__(self, host, **kwargs):
        owner = self
        response = self.responses.pop(0)
        class Connection:
            closed = False
            def request(self, method, target, headers):
                owner.requests.append((host, method, target, dict(headers), kwargs))
            def getresponse(self):
                return response
            def close(self):
                self.closed = True
        connection = Connection()
        self.created.append(connection)
        return connection


class MetadataTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bodies, cls.metadata = fixture()

    def collect(self, bodies=None, metadata=None):
        bodies = bodies if bodies is not None else self.bodies
        metadata = metadata if metadata is not None else self.metadata
        calls = []
        def getter(path, maximum, deadline):
            calls.append((path, maximum, deadline))
            return encoded(metadata) if path == M.API_PATH else bodies[path[len(M.RAW_PREFIX):]]
        return M.collect(getter=getter, clock=lambda: 10.0), calls

    def test_complete_original_metadata_and_five_input_contract(self):
        report, calls = self.collect()
        self.assertEqual(len(calls), 13)
        self.assertEqual(calls[0][0], M.API_PATH)
        self.assertEqual({row[0] for row in calls[1:]},
                         {M.RAW_PREFIX + name for name in M.FILES})
        self.assertTrue(all('/resolve/' not in row[0] for row in calls))
        self.assertEqual(set(report['input_contract']['files']), M.SELECTED)
        self.assertEqual(report['input_contract']['files']['model.bin'],
            {'bytes': 8312279065, 'sha256': M.LFS['model.bin'][1]})
        self.assertEqual(report['model_tensor_bytes_downloaded'], 0)
        self.assertEqual(report['inference'], 'NOT_RUN')
        self.assertEqual(len(report['assets']), 12)
        self.assertEqual(sum(row['payload_read'] for row in report['assets']), 9)
        self.assertEqual(report['original_model_card_utf8'], self.bodies['README.md'].decode())
        self.assertEqual(report['vocabulary'], {'count': 256000, 'en_token_id': 3, 'uk_token_id': 4})
        self.assertEqual(report['request_body_bytes'],
                         len(encoded(self.metadata)) + sum(map(len, self.bodies.values())))

    def test_immutable_inventory_refuses_identity_access_and_tree_changes(self):
        mutations = [
            lambda v: v.update(id='elsewhere/model'),
            lambda v: v.update(sha='0' * 40),
            lambda v: v.update(private=True),
            lambda v: v.update(gated='auto'),
            lambda v: v['cardData'].update(license='unknown'),
            lambda v: v['siblings'].pop(),
            lambda v: v['siblings'].__setitem__(0, v['siblings'][1]),
            lambda v: v['siblings'][0].update(rfilename='../model.bin'),
            lambda v: v['siblings'][0].update(blobId='0' * 39),
            lambda v: next(x for x in v['siblings'] if x['rfilename']=='model.bin')['lfs'].update(size=1),
            lambda v: next(x for x in v['siblings'] if x['rfilename']=='config.json').update(lfs={}),
            lambda v: next(x for x in v['siblings'] if x['rfilename']=='config.json').update(size=M.MAX_FILE+1),
        ]
        for mutate in mutations:
            with self.subTest(mutation=mutations.index(mutate)):
                value = copy.deepcopy(self.metadata)
                mutate(value)
                with self.assertRaises((ValueError, TypeError)):
                    M.inventory(encoded(value))

    def test_duplicate_and_nonfinite_json_are_refused(self):
        for raw in (b'{"x":1,"x":2}', b'{"x":NaN}', b'{"x":Infinity}', b'\xff'):
            with self.subTest(raw=raw), self.assertRaises((ValueError, UnicodeError)):
                M.decode(raw)

    def test_complete_git_identity_and_exact_pointer_are_required(self):
        rows = M.inventory(encoded(self.metadata))
        for name in ('config.json', 'model.bin', 'spiece.model', 'tokenizer.json'):
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    M.asset(rows[name], self.bodies[name] + b'x')
        changed = self.bodies['model.bin'].replace(b'8312279065', b'8312279064')
        row = dict(rows['model.bin'], blobId=M.git_blob(changed))
        with self.assertRaises(ValueError):
            M.asset(row, changed)
        wrong_size = dict(rows['config.json'], size=rows['config.json']['size'] + 1)
        with self.assertRaises(ValueError):
            M.asset(wrong_size, self.bodies['config.json'])

    def test_control_configuration_exact_types_and_decoder(self):
        for key, value in (('decoder_start_token', '<s>'), ('add_source_eos', True),
                           ('add_source_bos', 0), ('layer_norm_epsilon', 0.0),
                           ('unknown', 1)):
            with self.subTest(key=key):
                config = dict(M.CONFIG)
                config[key] = value
                bodies, metadata = fixture({'config.json': encoded(config)})
                with self.assertRaises(ValueError):
                    self.collect(bodies, metadata)

    def test_whole_vocabulary_cardinality_uniqueness_and_directions(self):
        base = M.decode(self.bodies['shared_vocabulary.json'])
        variants = (base[:-1], ['wrong'] + base[1:],
                    base[:3] + ['wrong'] + base[4:], base[:-1] + [base[-2]])
        for number, value in enumerate(variants):
            with self.subTest(number=number):
                bodies, metadata = fixture({'shared_vocabulary.json': encoded(value)})
                with self.assertRaises(ValueError):
                    self.collect(bodies, metadata)

    def test_original_card_license_and_conversion_recipe(self):
        for old, new in ((b'apache-2.0', b'unknown'), (b'MADLAD-400-7B-MT-BT', b'3B'),
                         (b'int8_float32', b'float16')):
            with self.subTest(old=old):
                bodies, metadata = fixture({'README.md': self.bodies['README.md'].replace(old, new)})
                with self.assertRaises(ValueError):
                    self.collect(bodies, metadata)

    def test_url_policy_cannot_reach_model_payload_or_other_authority(self):
        self.assertEqual(M.allowed('https://huggingface.co' + M.RAW_PREFIX + 'model.bin'),
                         M.RAW_PREFIX + 'model.bin')
        self.assertEqual(M.allowed('https://huggingface.co' + M.CACHE_PREFIX + 'config.json?x=1'),
                         M.CACHE_PREFIX + 'config.json?x=1')
        invalid = [
            'http://huggingface.co' + M.API_PATH,
            'https://user@huggingface.co' + M.API_PATH,
            'https://huggingface.co.evil.invalid' + M.API_PATH,
            'https://huggingface.co:444' + M.API_PATH,
            'https://huggingface.co/' + M.REPOSITORY + '/resolve/' + M.REVISION + '/model.bin',
            'https://huggingface.co' + M.RAW_PREFIX + '../model.bin',
            'https://huggingface.co' + M.API_PATH + '&token=x',
            'https://huggingface.co' + M.RAW_PREFIX + 'config.json#fragment',
        ]
        for url in invalid:
            with self.subTest(url=url), self.assertRaises(ValueError):
                M.allowed(url)

    def test_actual_http_path_closes_all_connections_and_has_no_auth(self):
        redirect = Response(status=307, headers=[('Location', M.CACHE_PREFIX+'config.json')])
        complete = Response(b'abc', headers=[('Content-Length', '3')])
        connections = Connections([redirect, complete])
        self.assertEqual(M.fetch(M.RAW_PREFIX+'config.json', 3, 100,
            connection=connections, clock=lambda: 1), b'abc')
        self.assertTrue(redirect.closed and complete.closed)
        self.assertTrue(all(item.closed for item in connections.created))
        self.assertEqual(len(connections.requests), 2)
        for host, method, target, headers, kwargs in connections.requests:
            self.assertEqual((host, method), ('huggingface.co', 'GET'))
            self.assertEqual(set(headers), {'Accept-Encoding', 'User-Agent'})
            self.assertEqual(headers['Accept-Encoding'], 'identity')
            self.assertLessEqual(kwargs['timeout'], 30)

    def test_actual_http_framing_status_and_complete_bounds(self):
        cases = [
            Response(status=403), Response(status=206), Response(b''),
            Response(b'abcd'), Response(b'ab', headers=[('Content-Length', '3')]),
            Response(b'abc', headers=[('Content-Length', '4')]),
            Response(headers=[('Content-Length', '3'), ('Content-Length', '3')]),
            Response(headers=[('Content-Encoding', 'gzip')]),
            Response(headers=[('Content-Range', 'bytes 0-2/3')]),
            Response(status=307, headers=[('Location', 'https://other.invalid/raw')]),
        ]
        for number, response in enumerate(cases):
            with self.subTest(number=number):
                connections = Connections([response])
                with self.assertRaises(ValueError):
                    M.fetch(M.RAW_PREFIX+'config.json', 3, 100,
                            connection=connections, clock=lambda: 1)
                self.assertTrue(response.closed)
                self.assertTrue(all(item.closed for item in connections.created))

    def test_deadline_redirect_and_aggregate_limits(self):
        connections = Connections([])
        with self.assertRaises(ValueError):
            M.fetch(M.RAW_PREFIX+'config.json', 3, 1, connection=connections, clock=lambda: 1)
        self.assertEqual(connections.created, [])
        redirects = [Response(status=307, headers=[('Location', M.RAW_PREFIX+'config.json')])
                     for _ in range(5)]
        connections = Connections(redirects)
        with self.assertRaises(ValueError):
            M.fetch(M.RAW_PREFIX+'config.json', 3, 100, connection=connections, clock=lambda: 1)
        self.assertTrue(all(item.closed for item in redirects + connections.created))
        clock = iter([0, 240])
        with self.assertRaises(ValueError):
            M.collect(getter=lambda path, maximum, deadline:
                encoded(self.metadata) if path == M.API_PATH else self.bodies[path[len(M.RAW_PREFIX):]],
                clock=lambda: next(clock))
        with self.assertRaises(ValueError):
            M.collect(getter=lambda *args: b'x' * (M.MAX_API + 1), clock=lambda: 1)

    def test_exclusive_complete_report_write_and_refusal(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory).resolve()/'metadata.json'
            value = {'source': 'Україна', 'complete': True}
            row = M.write_new(path, value)
            self.assertEqual(row, {'bytes': len(path.read_bytes()),
                                  'sha256': hashlib.sha256(path.read_bytes()).hexdigest()})
            self.assertEqual(json.loads(path.read_bytes()), value)
            before = path.read_bytes()
            with self.assertRaises(ValueError):
                M.write_new(path, {'replacement': True})
            self.assertEqual(path.read_bytes(), before)
            with self.assertRaises(ValueError):
                M.write_new(path.parent/'oversized.json', {'x':'x' * M.MAX_OUTPUT})
            self.assertFalse((path.parent/'oversized.json').exists())


if __name__ == '__main__':
    unittest.main()
