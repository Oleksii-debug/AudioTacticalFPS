import hashlib
from pathlib import Path
import tempfile
import unittest
from ocr_retained_checkpoint import recovery_command, validate_recovery


class RetainedCheckpointTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.network, self.model, self.train_list = [self.root / p for p in ('network', 'model', 'list')]
        self.prefix = self.root / 'adapt'
        self.checkpoint = Path(str(self.prefix) + '_checkpoint')
        for p in (self.network, self.model, self.train_list, self.checkpoint):
            p.write_bytes(b'fixture')
        self.digest = hashlib.sha256(b'fixture').hexdigest()
        self.log = f'Successfully restored trainer from {self.checkpoint}\n'

    def command(self, **kw):
        args = dict(checkpoint_sha256=self.digest, previous_iteration=200, max_iteration=300)
        args.update(kw)
        return recovery_command(self.network, self.model, self.train_list, self.prefix, **args)

    def validate(self, iteration=300, log=None):
        return validate_recovery(self.log if log is None else log, self.prefix,
                                 {'reported_training_iteration': iteration},
                                 previous_iteration=200, max_iteration=300)

    def test_existing_prefix_and_no_reset(self):
        cmd = self.command()
        self.assertEqual(cmd[cmd.index('--model_output') + 1], str(self.prefix))
        self.assertNotIn('--reset_learning_rate', cmd)
        self.assertEqual(cmd[cmd.index('--max_iterations') + 1], '300')

    def test_missing_checkpoint(self):
        self.checkpoint.unlink()
        with self.assertRaises(ValueError):
            self.command()

    def test_changed_checkpoint(self):
        self.checkpoint.write_bytes(b'changed')
        with self.assertRaises(ValueError):
            self.command()

    def test_invalid_budget(self):
        for previous, maximum in ((200, 200), (0, 300), (True, 300), (300, 200)):
            with self.subTest(previous=previous, maximum=maximum), self.assertRaises(ValueError):
                self.command(previous_iteration=previous, max_iteration=maximum)

    def test_native_restoration(self):
        self.assertEqual(self.validate()['additional_iterations'], 100)

    def test_false_restoration_marker(self):
        for log in ('Continuing from checkpoint\n', self.log + self.log, self.log.replace('adapt', 'foreign')):
            with self.subTest(log=log), self.assertRaises(ValueError):
                self.validate(log=log)

    def test_reset_or_nonprogress_or_overrun(self):
        for value in (100, 200, 301, True):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.validate(iteration=value)


if __name__ == '__main__':
    unittest.main()
