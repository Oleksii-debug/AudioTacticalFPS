import unittest
from audit import measured_coverage, capture_metrics

class MeasuredCoverageTest(unittest.TestCase):
    def setUp(self):
        self.data = bytes(2*48000*16)
        self.receipt = dict(post_trigger_frames=720000, minimum_post_seconds=15, status='PASS')
    def test_exact_boundary(self):
        self.assertEqual(measured_coverage(self.data,self.receipt),15)
    def test_above_boundary(self):
        self.assertEqual(measured_coverage(self.data,dict(self.receipt,post_trigger_frames=768000)),16)
    def test_invalid_claims(self):
        for changes in [dict(post_trigger_frames=719999),dict(post_trigger_frames=768001),dict(post_trigger_frames=-1),dict(post_trigger_frames=True),dict(post_trigger_frames=720000.0),dict(minimum_post_seconds=14),dict(status='INSUFFICIENT_CAPTURE')]:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                measured_coverage(self.data,dict(self.receipt,**changes))
    def test_silence_receipt(self):
        self.assertEqual(capture_metrics(b'\x00\x00'*2,dict(frames=2,nonzero=0,peak=0))['nonzero'],0)
    def test_forged_pcm_receipt(self):
        for receipt in [dict(frames=1,nonzero=0,peak=0),dict(frames=2,nonzero=1,peak=0),dict(frames=2,nonzero=0,peak=1)]:
            with self.subTest(receipt=receipt),self.assertRaises(ValueError):
                capture_metrics(b'\x00\x00'*2,receipt)
if __name__=='__main__': unittest.main()
