import copy
import unittest
from language_switch_policy import select_switch

class SwitchTests(unittest.TestCase):
    def setUp(self):
        self.base = dict(audio_sha256='a'*64, selected_language='auto', case='x')
        self.split = {**self.base, 'boundary_check':'PASS', 'chunk_boundary_check':'PASS',
                      'speech_spans':[dict(start=0,end=16000,language='uk',language_probability=.9,segments=[dict(text='a')]),
                                      dict(start=17000,end=33000,language='en',language_probability=.9,segments=[dict(text='b')])]}
    def test_confident_switch(self):
        self.assertTrue(select_switch(self.base,self.split))
    def test_preserve_baseline(self):
        for change in ('same','low','short','empty','nan','manual','boundary','one'):
            with self.subTest(change=change):
                b,s=copy.deepcopy(self.base),copy.deepcopy(self.split)
                if change=='same': s['speech_spans'][1]['language']='uk'
                elif change=='low': s['speech_spans'][1]['language_probability']=.79
                elif change=='short': s['speech_spans'][1]['end']=17001
                elif change=='empty': s['speech_spans'][1]['segments']=[]
                elif change=='nan': s['speech_spans'][1]['language_probability']=float('nan')
                elif change=='manual': b['selected_language']=s['selected_language']='uk'
                elif change=='boundary': s['chunk_boundary_check']='FAIL'
                elif change=='one': s['speech_spans'].pop()
                self.assertFalse(select_switch(b,s))
    def test_different_pcm_rejected(self):
        self.split['audio_sha256']='b'*64
        with self.assertRaises(ValueError): select_switch(self.base,self.split)
