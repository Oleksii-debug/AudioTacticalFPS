import pathlib
import shutil
import subprocess
import tempfile
import unittest
from ocr_training_contract import training_command, training_receipt

LOG = ('At iteration 58/100/100, mean rms=0.1%, delta=0.1%, BCER train=0.5%, BWER train=1%, skip ratio=0.000%, wrote checkpoint.\n'
       'At iteration 60/200/200, mean rms=0.1%, delta=0.1%, BCER train=0.1%, BWER train=1%, skip ratio=0.000%, wrote checkpoint.\n'
       'Finished! Selected model with minimal training error rate (BCER) = 0.1\n')

class TrainingContract(unittest.TestCase):
    def test_command(self):
        args = training_command('base', 'old', 'starter', 'list', 'adapt', 5000, .001)
        self.assertEqual(args[-1], '--reset_learning_rate')
        self.assertNotIn('true', args)
        for name, value in [('--model_output','adapt'),('--max_iterations','5000'),('--max_image_MB','128'),('--target_error_rate','0.0001')]:
            self.assertEqual(args[args.index(name)+1], value)

    def test_native_boolean_suffix(self):
        self.assertIsNotNone(shutil.which('lstmtraining'), 'native trainer required')
        sentinel = '--res10_invalid_flag_sentinel'
        for args in [['--reset_learning_rate', sentinel], ['--reset_learning_rate=true', sentinel]]:
            proc = subprocess.run(['lstmtraining', *args], capture_output=True, text=True, timeout=10)
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn(sentinel, proc.stderr + proc.stdout)
        # Reproduce historical truncation without running a model.
        proc = subprocess.run(['lstmtraining','--reset_learning_rate','true',sentinel], capture_output=True, text=True, timeout=10)
        self.assertNotEqual(proc.returncode, 0)
        self.assertNotIn(sentinel, proc.stderr + proc.stdout)

    def test_receipt(self):
        with tempfile.TemporaryDirectory() as directory:
            p = pathlib.Path(directory)/'adapt_checkpoint'
            p.write_bytes(b'fixture')
            self.assertEqual(training_receipt(LOG,p)['reported_training_iteration'], 200)
            self.assertEqual(training_receipt(LOG,p)['selected_train_bcer_percent'], .1)

    def test_missing_checkpoint(self):
        with tempfile.TemporaryDirectory() as directory:
            p = pathlib.Path(directory)/'adapt_checkpoint'
            with self.assertRaises(ValueError): training_receipt(LOG,p)
            p.touch()
            with self.assertRaises(ValueError): training_receipt(LOG,p)

    def test_invalid_logs(self):
        with tempfile.TemporaryDirectory() as directory:
            p = pathlib.Path(directory)/'adapt_checkpoint'
            p.write_bytes(b'fixture')
            cases = [LOG.replace('Finished!', 'Interrupted!'), LOG+LOG, LOG+'Encoding of string failed', LOG.replace('0.000%', '2.000%'), LOG.replace('60/200/200','50/90/90'), 'Finished! Selected model with minimal training error rate (BCER) = 0.1']
            for log in cases:
                with self.subTest(log=log), self.assertRaises(ValueError): training_receipt(log,p)

if __name__ == '__main__': unittest.main()
