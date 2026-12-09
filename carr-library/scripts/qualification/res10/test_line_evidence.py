"""Qualification fixture tests; no production registration or model inference claims."""
import tempfile
from pathlib import Path
from unittest import TestCase, main, mock
import subprocess
import ocr_charset_balanced_probe as probe


class EvidenceTests(TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.out = Path(self.tmp.name)
        self.old = self.out / 'base' / 'ukr.traineddata'
        self.new = self.out / 'candidate' / 'ukr_res10.traineddata'
        self.font = probe.font_path('DejaVu Serif')
        for name, value in [('TRAIN_FONTS', ()), ('EVAL_FONTS', ('DejaVu Serif',)),
                            ('TRAIN', {'ukr': ['Інший текст.']}),
                            ('HOLDOUT', {'ukr': ['Ґрунт.', 'ґанок.']})]:
            patch=mock.patch.object(probe,name,value); patch.start(); self.addCleanup(patch.stop)

    def run_fake(self, cmd, **kwargs):
        return subprocess.CompletedProcess(cmd,0,b'\n',b'')

    def test_retains_every_input(self):
        with mock.patch.object(probe.subprocess,'run',side_effect=self.run_fake):
            with mock.patch.object(probe,'font_path',return_value=self.font):
                rows,_,_=probe.evaluate('ukr',self.old,self.new,self.out)
        paths=list((self.out/'line-images').glob('*.png'))
        self.assertEqual(len(paths),4)
        self.assertEqual(len(rows),8)
        self.assertEqual({probe.sha(p) for p in paths},{r['image_sha256'] for r in rows})

    def test_mutated_input_is_rejected(self):
        def mutate(cmd,**kwargs):
            Path(cmd[1]).write_bytes(b'changed')
            return self.run_fake(cmd,**kwargs)
        with mock.patch.object(probe,'font_path',return_value=self.font), mock.patch.object(probe.subprocess,'run',side_effect=mutate):
            with self.assertRaisesRegex(ValueError,'line input mutated'):
                probe.evaluate('ukr',self.old,self.new,self.out)

    def test_clipped_fixture_rejected_before_inference(self):
        probe.HOLDOUT['ukr']=['Ґ'*300]
        with mock.patch.object(probe,'font_path',return_value=self.font), mock.patch.object(probe.subprocess,'run',side_effect=self.run_fake) as native:
            with self.assertRaisesRegex(ValueError,'clipped line fixture'):
                probe.evaluate('ukr',self.old,self.new,self.out)
            native.assert_not_called()

    def test_existing_evidence_is_not_overwritten(self):
        d=self.out/'line-images';d.mkdir();p=d/'0-0-0.png';p.write_bytes(b'original')
        with mock.patch.object(probe,'font_path',return_value=self.font), mock.patch.object(probe.subprocess,'run',side_effect=self.run_fake) as native:
            with self.assertRaises(FileExistsError):
                probe.evaluate('ukr',self.old,self.new,self.out)
            native.assert_not_called()
        self.assertEqual(p.read_bytes(),b'original')

class TargetCoverageTests(TestCase):
    def test_every_target_present_in_each_new_holdout(self):
        import ocr_charset_context_probe as context
        for lang in probe.TARGET:
            context.require_target_coverage(lang, context.NEW_LINES[lang],
                [line for page in context.NEW_PAGES[lang] for line in page])

    def test_missing_lowercase_target_rejected(self):
        import ocr_charset_context_probe as context
        with self.assertRaisesRegex(ValueError,'cover every target'):
            context.require_target_coverage('slk', ['ĹĺŔŕ'], ['ĹĺŔ'])

if __name__=='__main__':main()
