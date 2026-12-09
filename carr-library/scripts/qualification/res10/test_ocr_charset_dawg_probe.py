import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from ocr_charset_dawg_probe import restore, sha, vocabulary
from ocr_charset_dawg_gate import matching_inputs


class Contract(unittest.TestCase):
    def test_significant_spaces(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'words';p.write_text(' \n .\n.\n',encoding='utf-8')
            self.assertEqual(vocabulary(p),{' ',' .','.'})

    def test_duplicate_words(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'words';p.write_text('a\na\n',encoding='utf-8')
            with self.assertRaisesRegex(ValueError,'duplicate'):vocabulary(p)

    def test_missing_words(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'words';p.write_text('',encoding='utf-8')
            with self.assertRaisesRegex(ValueError,'empty'):vocabulary(p)

    def test_wrong_hash_does_not_create_output(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'base';p.write_bytes(b'base');c=Path(d)/'candidate';c.write_bytes(b'candidate');out=Path(d)/'out'
            with self.assertRaisesRegex(ValueError,'digest'):restore(p,c,out,base_sha='0'*64,candidate_sha=sha(c))
            self.assertFalse(out.exists())

    def test_existing_directory_unchanged(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'base';p.write_bytes(b'base');c=Path(d)/'candidate';c.write_bytes(b'candidate');out=Path(d)/'out';out.mkdir()
            sentinel=out/'sentinel';sentinel.write_text('untouched')
            with self.assertRaises(FileExistsError):restore(p,c,out,base_sha=sha(p),candidate_sha=sha(c))
            self.assertEqual(sentinel.read_text(),'untouched')

    def test_candidate_with_dictionary_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'base';p.write_bytes(b'base');c=Path(d)/'candidate';c.write_bytes(b'candidate');out=Path(d)/'out'
            core={'lstm':p,'lstm-unicharset':p,'lstm-recoder':p}; dictionaries={f'lstm-{k}-dawg':p for k in ('punc','word','number')}
            with patch('ocr_charset_dawg_probe.unpack',side_effect=[{**core,**dictionaries},{**core,'lstm-word-dawg':p}]):
                with self.assertRaisesRegex(ValueError,'dictionary-free'):restore(p,c,out,base_sha=sha(p),candidate_sha=sha(c))
            self.assertFalse((out/'model').exists())

    def test_matching_inputs(self):
        a={'model':'baseline','font':'A','expected':'text','image_sha256':'abc','raw':'one'}
        b={**a,'model':'candidate','raw':'two'}
        matching_inputs([a],[b],('font',),'baseline','candidate')
        with self.assertRaisesRegex(ValueError,'baseline changed'):matching_inputs([a],[b],('font',),'baseline','candidate',same_raw=True)

    def test_changed_image(self):
        a={'model':'baseline','font':'A','expected':'text','image_sha256':'abc','raw':'one'}
        with self.assertRaisesRegex(ValueError,'input'):matching_inputs([a],[{**a,'image_sha256':'def'}],('font',),'baseline','baseline')

    def test_duplicate_case(self):
        a={'model':'baseline','font':'A','expected':'text','image_sha256':'abc','raw':'one'}
        with self.assertRaisesRegex(ValueError,'duplicate'):matching_inputs([a,a],[a],('font',),'baseline','baseline')

    def test_missing_case(self):
        a={'model':'baseline','font':'A','expected':'text','image_sha256':'abc','raw':'one'}
        with self.assertRaisesRegex(ValueError,'matrix changed'):matching_inputs([a,{**a,'font':'B'}],[a],('font',),'baseline','baseline')


if __name__=='__main__':unittest.main()
