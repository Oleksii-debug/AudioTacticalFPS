import json
import hashlib
from unittest.mock import patch
import ocr_checkpoint_archive as impl
from pathlib import Path
import tempfile
import unittest
from zipfile import ZipFile
from ocr_checkpoint_archive import retain, digest


class RetentionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name).resolve()
        self.root = self.base / 'pilot'
        self.root.mkdir()
        self.baseline = self.base / 'ukr.traineddata'
        self.baseline.write_bytes(b'baseline')
        self.target = self.base / 'retained.zip'
        self.provenance = self.base / 'provenance'
        self.provenance.mkdir()
        (self.provenance/'source.txt').write_text('a'*40)
        for name in ('upstream-blobs.txt', 'upstream-sha256.txt', 'context-source.txt', 'donor-source.txt', 'coverage-source.txt', 'engine.txt'):
            (self.provenance/name).write_text(name)
        hashes = {}
        for name in impl.LICENSE_BLOBS:
            raw = name.encode()
            (self.provenance/name).write_bytes(raw)
            hashes[name] = hashlib.sha1(f'blob {len(raw)}\0'.encode()+raw).hexdigest()
        patcher = patch.object(impl, 'LICENSE_BLOBS', hashes)
        patcher.start()
        self.addCleanup(patcher.stop)
        for name in ('adapt_checkpoint', 'candidate/ukr_res10.traineddata',
                     'starter/ukr_res10/ukr_res10.traineddata', 'base.lstm', 'training.log',
                     'train-0-10-0000.lstmf', 'train-0-10-0016.lstmf'):
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(name.encode())
        self.names = ['train-0-10-0016.lstmf', 'train-0-10-0000.lstmf']
        self.samples = {name: digest(self.root / name) for name in self.names}
        self.report = dict(lang='ukr', training='PASS', reported_training_iteration=200,
                           reported_learning_iteration=25, base_sha256=digest(self.baseline),
                           checkpoint_sha256=digest(self.root/'adapt_checkpoint'),
                           candidate_sha256=digest(self.root/'candidate/ukr_res10.traineddata'), sample_sha256=self.samples)
        self.save()
        self.list(self.names)
        (self.root/'sample-receipts.json').write_text(json.dumps([{'sample': n, 'sha256': h} for n,h in self.samples.items()]))

    def list(self, names):
        (self.root/'train.list').write_text('\n'.join(str(self.root / n) for n in names)+'\n')

    def save(self):
        (self.root/'report.json').write_text(json.dumps(self.report))

    def retain(self):
        return retain(self.root,self.baseline,self.target,'a'*40,self.provenance)

    def rejected(self):
        with self.assertRaises((ValueError, KeyError)):
            self.retain()
        self.assertFalse(self.target.exists())

    def test_exact_checkpoint_and_order(self):
        result=self.retain()
        self.assertEqual(result['status'],'QUARANTINED_NOT_QUALIFIED')
        self.assertEqual(result['training_iteration'],200)
        with ZipFile(self.target) as z:
            self.assertEqual(z.read('training/adapt_checkpoint'),(self.root/'adapt_checkpoint').read_bytes())
            self.assertEqual(z.read('training/train.list').decode(),'\n'.join('samples/'+n for n in self.names)+'\n')
            self.assertEqual(len(result['files']),22)

    def test_missing_checkpoint(self):
        (self.root/'adapt_checkpoint').unlink();self.rejected()

    def test_changed_checkpoint(self):
        (self.root/'adapt_checkpoint').write_bytes(b'other');self.rejected()

    def test_missing_starter(self):
        (self.root/'starter/ukr_res10/ukr_res10.traineddata').unlink();self.rejected()

    def test_changed_baseline(self):
        self.baseline.write_bytes(b'other');self.rejected()

    def test_changed_candidate(self):
        (self.root/'candidate/ukr_res10.traineddata').write_bytes(b'other');self.rejected()

    def test_changed_sample(self):
        (self.root/self.names[0]).write_bytes(b'other');self.rejected()

    def test_extra_sample(self):
        (self.root/'train-0-10-0032.lstmf').write_bytes(b'extra');self.rejected()

    def test_duplicate_training_list(self):
        self.list([self.names[0]]*2);self.rejected()

    def test_reordered_training_list(self):
        self.list(list(reversed(self.names)));self.rejected()

    def test_reordered_sample_receipts(self):
        path=self.root/'sample-receipts.json'
        path.write_text(json.dumps(list(reversed(json.loads(path.read_text())))))
        self.rejected()

    def test_foreign_training_path(self):
        self.list([Path('..')/self.names[0],self.names[1]]);self.rejected()

    def test_changed_receipt(self):
        (self.root/'sample-receipts.json').write_text('[]');self.rejected()

    def test_false_complete(self):
        self.report['training']='NOT_RUN';self.save();self.rejected()

    def test_zero_counter(self):
        self.report['reported_training_iteration']=0;self.save();self.rejected()

    def test_no_learning_still_quarantined(self):
        self.report['reported_learning_iteration']=0;self.save()
        self.assertEqual(self.retain()['status'],'QUARANTINED_NOT_QUALIFIED')

    def test_wrong_source(self):
        (self.provenance/'source.txt').write_text('b'*40);self.rejected()

    def test_changed_license(self):
        (self.provenance/'tessdata-best-LICENSE').write_bytes(b'changed');self.rejected()

    def test_missing_provenance(self):
        (self.provenance/'engine.txt').unlink();self.rejected()

    def test_no_overwrite(self):
        self.target.write_bytes(b'preserve')
        with self.assertRaises(FileExistsError):self.retain()
        self.assertEqual(self.target.read_bytes(),b'preserve')


if __name__=='__main__':unittest.main()
