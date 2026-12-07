import json
from pathlib import Path
import unittest
from audit_hymt3 import audit, load_archive, digest, PREFIX

ARCHIVE = Path(__file__).resolve().parent.parent / 'hymt3-installed-47614854688.zip'


class EvidenceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.original = load_archive(ARCHIVE)

    def test_exact_archive(self):
        result = audit(self.original)
        self.assertEqual(result['native_completions'], 45)
        self.assertEqual(result['directions']['en-uk']['unique_sources'], 8)
        self.assertEqual(result['directions']['uk-en']['unique_sources'], 5)
        self.assertFalse(result['quality_accepted'])
        self.assertFalse(result['model_bytes_independently_rehashed'])

    def changed(self, path, transform, reseal_wire=False):
        files = self.original.copy()
        obj = json.loads(files[path]); transform(obj)
        files[path] = json.dumps(obj, ensure_ascii=False).encode()
        if reseal_wire:
            index = json.loads(files[PREFIX+'index.json'])
            index['files'][path.removeprefix(PREFIX)].update(bytes=len(files[path]), sha256=digest(files[path]))
            files[PREFIX+'index.json'] = json.dumps(index).encode()
        retention = json.loads(files['text-retention.json'])
        for name in retention['files']:
            retention['files'][name].update(bytes=len(files[name]), sha256=digest(files[name]))
        retention['bytes'] = sum(x['bytes'] for x in retention['files'].values())
        files['text-retention.json'] = json.dumps(retention).encode()
        return files

    def test_missing_member(self):
        files = self.original.copy(); del files[PREFIX+'events.log']
        with self.assertRaisesRegex(ValueError, 'retention membership'): audit(files)

    def test_changed_member(self):
        files = self.original.copy(); files[PREFIX+'events.log'] += b'!'
        with self.assertRaisesRegex(ValueError, 'retention bytes'): audit(files)

    def test_resealed_wire(self):
        files = self.changed(PREFIX+'application-001.response.json', lambda x:x.update(translatedText='other'))
        with self.assertRaisesRegex(ValueError, 'wire hash'): audit(files)

    def test_resealed_native_prompt(self):
        path = PREFIX+'native-002.request.json'
        files = self.changed(path, lambda x:x['body']['messages'][0].update(content='wrong'), True)
        with self.assertRaisesRegex(ValueError, 'prompt source'): audit(files)

    def test_resealed_template(self):
        files = self.changed(PREFIX+'native-002.response.json', lambda x:x.update(prompt='wrong'), True)
        with self.assertRaisesRegex(ValueError, 'template linkage'): audit(files)

    def test_resealed_tokenizer(self):
        files = self.changed(PREFIX+'native-003.response.json', lambda x:x.update(tokens=[1]), True)
        with self.assertRaisesRegex(ValueError, 'token linkage'): audit(files)

    def test_resealed_completion(self):
        files = self.changed(PREFIX+'native-004.response.json', lambda x:x.update(content='wrong'), True)
        with self.assertRaisesRegex(ValueError, 'completion linkage'): audit(files)

    def test_resealed_truncation(self):
        files = self.changed(PREFIX+'native-004.response.json', lambda x:x.update(truncated=True), True)
        with self.assertRaisesRegex(ValueError, 'completion status'): audit(files)

    def test_resealed_receipt(self):
        path = 'qualify/ordinary-application/uk-en/translation-provenance.json'
        files = self.changed(path, lambda x:x['chunks'][1].update(source_sha256='0'*64))
        with self.assertRaisesRegex(ValueError, 'receipt linkage'): audit(files)

    def test_resealed_literal_receipt(self):
        path = 'qualify/ordinary-application/en-uk/translation-provenance.json'
        files = self.changed(path, lambda x:x['chunks'][0].update(translation_sha256='0'*64))
        with self.assertRaisesRegex(ValueError, 'local literal receipt'): audit(files)

    def test_resealed_source_authority(self):
        path = 'qualify/ordinary-application/en-uk/translation-provenance.json'
        files = self.changed(path, lambda x:x.update(quotation_authority=True))
        with self.assertRaisesRegex(ValueError, 'source authority'): audit(files)

    def test_resealed_export_hash(self):
        path = 'qualify/ordinary-application/en-uk/translation-provenance.json'
        files = self.changed(path, lambda x:x['files'].update({'translated.txt':'0'*64}))
        with self.assertRaisesRegex(ValueError, 'export membership'): audit(files)

    def test_resealed_inventory(self):
        files = self.changed('source-after.json', lambda x:x.update(file_count=0))
        with self.assertRaisesRegex(ValueError, 'source inventories'): audit(files)

    def test_resealed_model_readback(self):
        files = self.changed('preparation.json', lambda x:x['original_readback']['Hy-MT3-7B-Q8_0.gguf'].update(bytes=1))
        with self.assertRaisesRegex(ValueError, 'original readback metadata'): audit(files)

    def test_model_semantics_defect_is_in_native_output(self):
        result = audit(self.original)
        pair = next(x for x in result['pairs'] if x['id']==21)
        self.assertIn('У замку є замок', pair['source'])
        self.assertIn('There is a lock in the lock', pair['translation'])
        self.assertFalse(result['quality_accepted'])

    def test_repeat_seams_in_real_exports(self):
        path = 'qualify/ordinary-application/'
        en_uk = json.loads(self.original[path+'en-uk/structured-translation.json'])['documents'][1]['sections'][0]['translated']
        uk_en = json.loads(self.original[path+'uk-en/structured-translation.json'])['documents'][1]['sections'][0]['translated']
        self.assertEqual(en_uk.count('17 спостереження'), 4)
        self.assertEqual(en_uk.count('згадується в джерело'), 4)
        self.assertEqual(uk_en.count('source; The technical'), 12)
        self.assertEqual(en_uk.count('термін «резонанс»'), 41)
        self.assertEqual(en_uk.count('термін резонанс'), 19)


if __name__ == '__main__':
    unittest.main()
