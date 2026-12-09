import copy
import json
from pathlib import Path
import unittest
import zipfile
import audit_paired_actual as audit

ARCHIVE = Path(__file__).with_name('github-actions-artifact-16038804040.zip')


def encoded(value):
    return json.dumps(value,ensure_ascii=False).encode()


class Actual(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw=ARCHIVE.read_bytes()
        with zipfile.ZipFile(ARCHIVE) as z:
            cls.files={n:z.read(n) for n in z.namelist()}
        cls.rows=[json.loads(line) for line in cls.files['pair/wire.jsonl'].splitlines()]

    def test_exact_archive(self):
        result=audit.verify(self.raw)
        self.assertEqual((result['responses'],result['pairs'],result['asset_records_before_after'],result['firewall_rules']),(16,8,10,24))
        self.assertEqual(result['quality']['release_quality'],'FAIL')
        self.assertEqual(result['quality']['automatic_activation'],'NOT_APPROVED')
        self.assertEqual(result['identical_outputs'],0)

    def test_actual_quality_delta(self):
        q=audit.quality(self.rows)['arms']
        self.assertTrue(q['baseline']['old_infinitive_seam'])
        self.assertFalse(q['context']['old_infinitive_seam'])
        for arm in q.values():
            for k in ('sentence_infinitive_seam','sentence_season_error','whole_identifier_exact_once','whole_identifier_predicate','numeric_fidelity','control_medical_negation','control_castle_lock'):
                self.assertTrue(arm[k],k)
        self.assertTrue(q['context']['literal_extra_subject'])
        self.assertTrue(q['context']['sentence_resonance_agreement_error'])
        self.assertTrue(q['baseline']['literal_wrong_technical_term'])

    def test_wire_mutations(self):
        variants=[]
        for key,value in [('id','OTHER'),('direction','uk-en'),('arm','context'),('source','changed'),('background','changed'),('source_sha256','0'*64),('request_sha256','0'*64),('message_sha256','0'*64),('response_sha256','0'*64),('response_hex','ab'),('translation','changed'),('prompt_sha256','invalid')]:
            rows=copy.deepcopy(self.rows); rows[0][key]=value; variants.append((key,rows))
        rows=copy.deepcopy(self.rows); rows[1]['prompt_sha256']=rows[0]['prompt_sha256']; variants.append(('same arm prompt',rows))
        rows=copy.deepcopy(self.rows); rows[2]['prompt_sha256']=rows[0]['prompt_sha256']; variants.append(('duplicate case prompt',rows))
        rows=copy.deepcopy(self.rows); rows[0],rows[1]=rows[1],rows[0]; variants.append(('wrong order',rows))
        variants.extend([('missing row',self.rows[:-1]),('extra row',self.rows+self.rows[:1])])
        rows=copy.deepcopy(self.rows); raw=b'{"translatedText":"x","translatedText":"y"}'; rows[0].update(response_hex=raw.hex(),response_sha256=audit.donor.digest(raw),translation='y'); variants.append(('duplicate JSON key',rows))
        for name,rows in variants:
            with self.subTest(name=name):
                files=dict(self.files); files['pair/wire.jsonl']=b'\n'.join(encoded(r) for r in rows)
                with self.assertRaises(ValueError): audit.verify_records(files)
        self.assertEqual(len(variants),18)

    def test_runtime_mutations(self):
        mutations=[('pair/summary.json',lambda d:d.update(rows=15)),('pair/summary.json',lambda d:d['ready'].update(model_sha256='0'*64)),('pair/summary.json',lambda d:d['ready'].update(native_pid=d['ready']['bridge_pid'])),('pair/summary.json',lambda d:d['ready'].update(manifest_sha256='0'*64)),('pair/summary.json',lambda d:d['ready'].update(api_weight_attestation=True)),('asset-hashes-before.json',lambda d:d[1].update(bytes=1)),('asset-hashes-after.json',lambda d:d['files'][3].update(sha256='0'*64)),('asset-hashes-after.json',lambda d:d.update(status='FAIL')),('firewall-after.json',lambda d:d['rules'].pop()),('firewall-owned.json',lambda d:d.pop()),('firewall-cleanup.json',lambda d:d.update(status='FAIL')),('preparation.txt',lambda d:d.update(registered=True)),('firewall-profiles-before.json',lambda d:d[0].update(Enabled=2))]
        for name,mutate in mutations:
            with self.subTest(name=name):
                files=dict(self.files); obj=audit.donor.load(files[name]); mutate(obj); files[name]=encoded(obj)
                with self.assertRaises(ValueError): audit.verify_records(files)
        self.assertEqual(len(mutations),13)

    def test_archive_pin(self):
        with self.assertRaises(ValueError): audit.verify(self.raw+b'changed')

    def test_whole_identifier_not_automatically_approved(self):
        for bad in ('A_B-90','A_B-09 A_B-09','X_A_B-09','A_B-09.pdf','/A_B-09'):
            with self.subTest(bad=bad):
                rows=copy.deepcopy(self.rows)
                row=next(r for r in rows if r['id']=='WHOLE' and r['arm']=='context')
                row['translation']=row['translation'].replace('A_B-09',bad)
                q=audit.quality(rows)
                self.assertFalse(q['arms']['context']['whole_identifier_exact_once'])
                self.assertEqual(q['automatic_activation'],'NOT_APPROVED')

if __name__=='__main__': unittest.main()
