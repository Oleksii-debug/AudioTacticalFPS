"""Portable fixed-model data boundaries; no network, native DLL or inference.

The network opener and source-admission boundary use explicit synthetic fixtures.
All download loops, held-file hashing/inventory, cancellation and atomic
directory publication below are the shipped implementations.
"""
from __future__ import annotations

from contextlib import contextmanager
from hashlib import sha256
import importlib.util
import io
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


models = load('res02_public_models_contract', ROOT / 'scripts/prepare_res02_omnivoice_models.py')
setup = load('res02_actual_setup_contract', ROOT / 'packaging/setup_local_model.py')


class PublicSelectionTests(unittest.TestCase):
    def test_inert_plan_selects_only_the_two_literal_upstream_files(self):
        with mock.patch.object(models, '_admit', side_effect=AssertionError('Plan imported a product')):
            plan = models.plan()
        self.assertEqual(plan['repository'], 'Serveurperso/OmniVoice-GGUF')
        self.assertEqual(plan['revision'], '361609388ae572a820d085185bbbe2a2aac4b30e')
        self.assertEqual(plan['download_bytes'], 659959328)
        self.assertEqual(plan['files'], {
            'base': {
                'name': 'omnivoice-base-Q4_K_M.gguf', 'bytes': 407485216,
                'sha256': '4836ba5affcb83c04d08b3e96b6e48ac839947ee3864188739807b68e0e159c6',
                'url': 'https://huggingface.co/Serveurperso/OmniVoice-GGUF/resolve/'
                       '361609388ae572a820d085185bbbe2a2aac4b30e/omnivoice-base-Q4_K_M.gguf'},
            'tokenizer': {
                'name': 'omnivoice-tokenizer-Q4_K_M.gguf', 'bytes': 252474112,
                'sha256': '988fc32bc699bce361c44e9af8383be9811960441f293eb5ab4ec6bf6386378d',
                'url': 'https://huggingface.co/Serveurperso/OmniVoice-GGUF/resolve/'
                       '361609388ae572a820d085185bbbe2a2aac4b30e/omnivoice-tokenizer-Q4_K_M.gguf'}})
        self.assertEqual(plan['status'], 'PLAN_ONLY')
        self.assertEqual(plan['model_inference'], 'NOT_RUN')
        self.assertIs(plan['dll_admission'], False)
        self.assertIs(plan['profile_registration'], False)

    def test_only_explicit_true_allows_source_or_filesystem_access(self):
        for selected in (False, None, 1, 'yes', object()):
            with self.subTest(selected=type(selected).__name__):
                with mock.patch.object(models, '_admit') as admitted:
                    with mock.patch.object(models.tempfile, 'mkdtemp') as temporary:
                        with self.assertRaisesRegex(ValueError, 'Explicit personal/noncommercial'):
                            models.prepare('unused', product='unused', control_commit='0' * 40,
                                accept_personal_noncommercial_public=selected)
                admitted.assert_not_called()
                temporary.assert_not_called()

    def test_invalid_or_unbounded_deadline_is_refused(self):
        for seconds in (0, -1, 3601, True, float('nan'), float('inf'), '60'):
            with self.subTest(seconds=seconds):
                with self.assertRaisesRegex(ValueError, 'finite'):
                    models._budget(seconds, lambda: False)


class SourceBoundaryTests(unittest.TestCase):
    def helpers(self):
        producer = SimpleNamespace(
            PRODUCT_COMMIT=models.PRODUCT_COMMIT, PRODUCT_TREE=models.PRODUCT_TREE,
            PRODUCT_SOURCE=models.PRODUCT_SOURCE)
        identity = {'control': {'tree': 'c' * 40}, 'product': {'tree': models.PRODUCT_TREE}}
        producer.source_admission = mock.Mock(return_value=(
            models.HERE.parents[1], models.HERE.parents[1] / 'synthetic-product', identity))
        reader = SimpleNamespace(loaded_origins=mock.Mock(return_value={'accepted': 'fixture'}),
                                 checked_source=mock.Mock(return_value='d' * 64))
        return producer, reader

    def test_foreign_preloaded_origin_is_refused_before_loading_product_helper(self):
        producer, reader = self.helpers()
        reader.loaded_origins.side_effect = ValueError('foreign preloaded origin')
        with mock.patch.object(models, '_control_helpers', return_value=(producer, reader)):
            with mock.patch.object(models, '_load') as loader:
                with self.assertRaisesRegex(ValueError, 'foreign preloaded'):
                    models._admit('selected-product', 'a' * 40)
        loader.assert_not_called()

    def test_already_admitted_product_module_is_rechecked_and_can_be_reused(self):
        producer, reader = self.helpers()
        existing = SimpleNamespace(__file__='source-admission fixture')
        before = list(sys.path)
        self.addCleanup(lambda: sys.path.__setitem__(slice(None), before))
        with mock.patch.dict(sys.modules, {'carr_library.source_boundary_fixture': existing}):
            with mock.patch.object(models, '_control_helpers', return_value=(producer, reader)):
                with mock.patch.object(models, '_load', return_value=setup) as loader:
                    admitted = models._admit('selected-product', 'a' * 40)
        self.assertIs(admitted.setup, setup)
        self.assertEqual(reader.loaded_origins.call_count, 2)
        producer.source_admission.assert_called_once_with(Path('selected-product'), 'a' * 40,
            expected_product=(models.PRODUCT_COMMIT, models.PRODUCT_TREE, models.PRODUCT_SOURCE))
        self.assertEqual(loader.call_args.args[0], admitted.product / 'carr-library/packaging/setup_local_model.py')

    def test_consumer_binding_is_delegated_again_without_changing_legacy_producer(self):
        producer, reader = self.helpers()
        producer.PRODUCT_COMMIT = '151c05e14ad5a0a75da7a3286c5ba9804e9cb3e1'
        before = list(sys.path)
        self.addCleanup(lambda: sys.path.__setitem__(slice(None), before))
        with mock.patch.object(models, '_control_helpers', return_value=(producer, reader)):
            with mock.patch.object(models, '_load', return_value=setup):
                admitted = models._admit('selected-product', 'a' * 40)
                models._readmit(admitted)
        expected = ('4fb660975d74a13e4d20b484bfb60d2715fb83b4',
                    'b2bfcb0af1de76898336dca9b1e9c1aa2c60d42c',
                    'c0bbd74f553e238af8c39d2030144f75dd8e7620')
        self.assertEqual(producer.source_admission.call_count, 2)
        self.assertTrue(all(call.kwargs == {'expected_product': expected}
                            for call in producer.source_admission.call_args_list))
        self.assertEqual(producer.PRODUCT_COMMIT, '151c05e14ad5a0a75da7a3286c5ba9804e9cb3e1')


class Reply(io.BytesIO):
    status = 200

    def __init__(self, raw, url, after_read=None):
        super().__init__(raw)
        self.url, self.after_read = url, after_read

    def geturl(self):
        return self.url

    def read1(self, maximum=-1):
        result = super().read(maximum)
        if self.after_read is not None:
            self.after_read(result)
        return result


class AcquisitionTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve(strict=True)
        self.product, self.control = self.root / 'product', self.root / 'control'
        self.product.mkdir()
        self.control.mkdir()
        self.output = self.root / 'prepared'
        self.source = {'product_commit': models.PRODUCT_COMMIT, 'control_commit': 'a' * 40}
        self.admitted = SimpleNamespace(setup=setup, product=self.product,
                                       control=self.control, source=self.source)
        self.payloads = {'base': b'GGUF base public synthetic data',
                         'tokenizer': b'GGUF tokenizer public synthetic data'}
        self.rows = tuple((role, name, len(self.payloads[role]),
                           sha256(self.payloads[role]).hexdigest())
                          for role, name, size, checksum in models.MODELS)
        self.patches = [
            mock.patch.object(models, 'MODELS', self.rows),
            mock.patch.object(models, '_admit', return_value=self.admitted),
            mock.patch.object(models, '_readmit', return_value=dict(self.source)),
            mock.patch.object(setup.shutil, 'disk_usage', return_value=SimpleNamespace(free=8 * 1024**3)),
        ]
        for patcher in self.patches:
            patcher.start()
            self.addCleanup(patcher.stop)
        self.requests, self.responses = [], []
        self.after_read = None
        self.transform = lambda role, payload: payload
        self.response_url = lambda url: url
        self.response_status = 200
        self.opener = mock.Mock()
        self.opener.open.side_effect = self.open_response
        patcher = mock.patch.object(setup.urllib.request, 'build_opener', return_value=self.opener)
        patcher.start()
        self.addCleanup(patcher.stop)

    def open_response(self, request, timeout):
        url = request.full_url
        self.requests.append((url, timeout))
        role = next(role for role, row in models.model_rows().items() if row['url'] == url)
        response = Reply(self.transform(role, self.payloads[role]), self.response_url(url), self.after_read)
        response.status = self.response_status
        self.responses.append(response)
        return response

    def prepare(self, **options):
        return models.prepare(self.output, product=self.product, control_commit='a' * 40,
                              accept_personal_noncommercial_public=True, **options)

    def verify(self, **options):
        return models.verified_models(self.output, product=self.product,
                                      control_commit='a' * 40, **options)

    def assert_no_admitted_output(self):
        self.assertFalse(self.output.exists())
        self.assertFalse(list(self.root.glob(models.STAGE_PREFIX + '*')))
        self.assertTrue(all(response.closed for response in self.responses))

    def test_actual_downloader_and_publisher_prepare_only_the_fixed_pair(self):
        result = self.prepare()
        rows = models.model_rows()
        self.assertEqual(self.requests, [(row['url'], 30) for row in rows.values()])
        self.assertEqual({path.name for path in self.output.iterdir()},
                         {row['name'] for row in rows.values()})
        for role, row in rows.items():
            self.assertEqual((self.output / row['name']).read_bytes(), self.payloads[role])
            self.assertEqual(result['before'][role], {
                'name': row['name'], 'bytes': row['bytes'], 'sha256': row['sha256']})
        self.assertEqual(result['before'], result['after'])
        self.assertEqual(result['status'], 'PREPARED')
        self.assertEqual(result['model_inference'], 'NOT_RUN')
        self.assertFalse(result['dll_admission'])
        self.assertFalse(result['profile_registration'])
        self.assertFalse(list(self.root.glob(models.STAGE_PREFIX + '*')))

    def test_hash_length_and_overflow_failures_leave_no_partial_admission(self):
        for mode in ('truncated', 'overflow', 'wrong-digest'):
            with self.subTest(mode=mode):
                self.requests.clear()
                if mode == 'truncated':
                    self.transform = lambda role, payload: payload[:-1] if role == 'tokenizer' else payload
                elif mode == 'overflow':
                    self.transform = lambda role, payload: payload + b'!' if role == 'tokenizer' else payload
                else:
                    self.transform = lambda role, payload: b'X' * len(payload) if role == 'tokenizer' else payload
                with self.assertRaises((ValueError, OSError)):
                    self.prepare()
                self.assert_no_admitted_output()
                self.assertEqual(len(self.requests), 2)

    def test_partial_http_or_foreign_final_url_is_refused(self):
        for status, url in ((206, None), (200, 'https://unreviewed.invalid/model.gguf')):
            with self.subTest(status=status, url=url):
                self.response_status = status
                self.response_url = (lambda original: original) if url is None else (lambda original: url)
                with self.assertRaises(ValueError):
                    self.prepare()
                self.assert_no_admitted_output()

    def test_existing_destination_is_preserved_before_network(self):
        self.output.mkdir()
        sentinel = self.output / 'owner.txt'
        sentinel.write_bytes(b'original unrelated owner')
        with self.assertRaises(FileExistsError):
            self.prepare()
        self.assertEqual(sentinel.read_bytes(), b'original unrelated owner')
        self.assertFalse(self.requests)

    def test_product_control_and_parent_traversal_destinations_are_refused(self):
        for output in (self.product / 'models', self.control / 'models',
                       self.root / 'absent' / '..' / 'models', Path('relative-models')):
            with self.subTest(output=str(output)):
                with self.assertRaises(ValueError):
                    models.prepare(output, product=self.product, control_commit='a' * 40,
                                   accept_personal_noncommercial_public=True)
        self.assertFalse(self.requests)
        self.assertFalse(list(self.root.glob(models.STAGE_PREFIX + '*')))

    def test_cancellation_after_first_packet_stops_before_second_file(self):
        state = {'cancelled': False}
        self.after_read = lambda block: state.update(cancelled=bool(block))
        with self.assertRaises(InterruptedError):
            self.prepare(cancelled=lambda: state['cancelled'])
        self.assertEqual(len(self.requests), 1)
        self.assert_no_admitted_output()

    def test_operation_deadline_interrupts_the_reused_download_loop(self):
        clock = {'now': 10.0}
        self.after_read = lambda block: clock.update(now=30.0)
        with mock.patch.object(models.time, 'monotonic', side_effect=lambda: clock['now']):
            with self.assertRaisesRegex(TimeoutError, 'deadline'):
                self.prepare(seconds=5)
        self.assertEqual(len(self.requests), 1)
        self.assert_no_admitted_output()

    def test_cleanup_failure_cannot_replace_the_original_download_error(self):
        primary = RuntimeError('original public download failure')
        cleanup = OSError('secondary owned stage failure')
        with mock.patch.object(setup, '_download', side_effect=primary):
            with mock.patch.object(models.shutil, 'rmtree', side_effect=cleanup):
                with self.assertRaises(RuntimeError) as caught:
                    self.prepare()
        self.assertIs(caught.exception, primary)
        self.assertTrue(any('secondary owned stage failure' in note for note in primary.__notes__))
        self.assertFalse(self.output.exists())
        self.assertEqual(len(list(self.root.glob(models.STAGE_PREFIX + '*'))), 1)

    def test_atomic_publication_preserves_a_destination_created_after_download(self):
        publish = setup.publish_directory_no_replace
        def compete(stage, destination):
            destination.mkdir()
            (destination / 'other-owner.txt').write_bytes(b'preserve racing owner')
            publish(stage, destination)
        with mock.patch.object(setup, 'publish_directory_no_replace', side_effect=compete):
            with self.assertRaises((FileExistsError, OSError)):
                self.prepare()
        self.assertEqual((self.output / 'other-owner.txt').read_bytes(), b'preserve racing owner')
        self.assertEqual({path.name for path in self.output.iterdir()}, {'other-owner.txt'})
        self.assertFalse(list(self.root.glob(models.STAGE_PREFIX + '*')))

    def test_source_change_before_publication_keeps_destination_absent(self):
        with mock.patch.object(models, '_readmit', side_effect=ValueError('source changed')):
            with self.assertRaisesRegex(ValueError, 'source changed'):
                self.prepare()
        self.assert_no_admitted_output()

    def test_held_verification_is_offline_and_checks_both_complete_snapshots(self):
        self.prepare()
        self.requests.clear()
        with self.verify() as record:
            self.assertEqual(record['status'], 'HELD')
            self.assertIsNone(record['after'])
            self.assertEqual(set(record['paths']), {'base', 'tokenizer'})
        self.assertEqual(record['status'], 'VERIFIED')
        self.assertEqual(record['before'], record['after'])
        self.assertFalse(self.requests)

    def test_wrong_bytes_or_unlisted_runtime_file_cannot_be_admitted(self):
        self.prepare()
        base = self.output / models.model_rows()['base']['name']
        original = base.read_bytes()
        base.write_bytes(b'X' * len(original))
        with self.assertRaisesRegex(ValueError, 'pinned upstream'):
            with self.verify():
                self.fail('Changed model yielded an admitted context.')
        base.write_bytes(original)
        (self.output / 'untrusted.dll').write_bytes(b'never execute')
        with self.assertRaisesRegex(ValueError, 'unlisted'):
            with self.verify():
                self.fail('An executable sidecar was admitted.')

    def test_new_empty_directory_is_rejected_after_the_held_operation(self):
        self.prepare()
        with self.assertRaisesRegex(ValueError, 'exactly the two flat'):
            with self.verify() as record:
                (self.output / 'unexpected').mkdir()
        self.assertEqual(record['status'], 'FAILED')

    def test_body_error_remains_primary_when_post_inventory_also_fails(self):
        self.prepare()
        primary = RuntimeError('original owned worker failure')
        with self.assertRaises(RuntimeError) as caught:
            with self.verify() as record:
                (self.output / 'unexpected').mkdir()
                raise primary
        self.assertIs(caught.exception, primary)
        self.assertEqual(record['status'], 'FAILED')
        self.assertTrue(any('post-verification' in note for note in primary.__notes__))

    def test_owned_reader_close_failure_cannot_publish_a_successful_pair(self):
        original = setup.verified_reader
        @contextmanager
        def failing_close(path, **options):
            with original(path, **options) as stream:
                yield stream
            raise OSError('owned reader close failed')
        with mock.patch.object(setup, 'verified_reader', failing_close):
            with self.assertRaisesRegex(OSError, 'owned reader close failed'):
                self.prepare()
        self.assert_no_admitted_output()

    def test_deadline_expiring_during_final_source_check_cannot_be_verified(self):
        self.prepare()
        clock = {'now': 10.0}
        def finish_source(admitted):
            clock['now'] = 30.0
            return dict(self.source)
        with mock.patch.object(models.time, 'monotonic', side_effect=lambda: clock['now']):
            with mock.patch.object(models, '_readmit', side_effect=finish_source):
                with self.assertRaisesRegex(TimeoutError, 'deadline'):
                    with self.verify(seconds=5) as record:
                        pass
        self.assertEqual(record['status'], 'FAILED')


if __name__ == '__main__':
    unittest.main()
