from array import array
import unittest
from res03_pcm_audit import metrics

class MetricsTests(unittest.TestCase):
    def test_silence(self):
        m=metrics(array('h',[0]*100),1000)
        self.assertIsNone(m['rms_dbfs']); self.assertIsNone(m['peak_dbfs']); self.assertEqual(m['longest_low_energy_ms'],100); self.assertEqual(m['low_energy_fraction'],1)
    def test_full_scale_asymmetry(self):
        m=metrics(array('h',[-32768,32767]*50),1000)
        self.assertEqual(m['full_scale_samples'],100); self.assertEqual(m['peak_dbfs'],0); self.assertEqual(m['dc_offset_pcm'],-.5)
    def test_low_energy_gap(self):
        m=metrics(array('h',[1000]*20+[0]*40+[1000]*20+[0]*5),1000)
        self.assertEqual(m['longest_low_energy_ms'],40);self.assertAlmostEqual(m['low_energy_fraction'],45/85,places=6)
    def test_no_samples(self):
        with self.assertRaises(ValueError): metrics(array('h'),1000)
    def test_invalid_rate(self):
        with self.assertRaises(ValueError): metrics(array('h',[1]),1)
    def test_known_rms(self):
        m=metrics(array('h',[-16384,16384]*10),1000)
        self.assertAlmostEqual(m['rms_dbfs'],-6.021,places=3);self.assertEqual(m['dc_offset_pcm'],0)
if __name__=='__main__': unittest.main()
