"""Finite inert checks of the independent reader; no product or model imports."""
from copy import deepcopy
from hashlib import sha1, sha256
import io
import json
from pathlib import Path
import tempfile
import unittest
import warnings
import zipfile

import audit_first_p5 as reader


def rows():
    result=[]
    for index in range(384):
        positive=index<36
        result.append(dict(ordinal=index+1,query_ordinal=index//16+1,
            language=('uk','en','sk')[index%3],positive=positive,lexical=False,whole_cosine=.5,
            subgroup='positive' if positive else 'wrong-edition' if index<192 else 'original-negative',
            p3_admitted=positive,p4_admitted=positive,anchors=[{'score':2. if positive else -3.}]))
    return result


class ArithmeticTests(unittest.TestCase):
    def test_one_inclusive_positive_minimum_and_complete_denominator(self):
        data=rows(); data[5]['anchors'][0]['score']=-.75
        data[-1]['anchors'][0]['score']=-.75
        result=reader.arithmetic(data)
        self.assertEqual(result['cutoff'],-.75)
        self.assertEqual(result['cutoff_witness_ordinals'],[6])
        self.assertEqual(result['counts']['overall']['retained_positive'],36)
        self.assertEqual(result['counts']['overall']['admitted_negative'],1)
        self.assertEqual(float.fromhex(result['cutoff_hex']),-.75)

    def test_negative_scores_never_choose_the_threshold(self):
        data=rows(); first=reader.arithmetic(data)
        for row in data[36:]: row['anchors'][0]['score']=1000.
        second=reader.arithmetic(data)
        self.assertEqual(first['cutoff'],second['cutoff'])
        self.assertEqual(second['status'],'NO_FEASIBLE_CANDIDATE')
        self.assertEqual(second['counts']['overall']['admitted_negative'],348)

    def test_lexical_or_does_not_remove_a_positive_from_tau(self):
        data=rows(); data[0].update(lexical=True,whole_cosine=-.5)
        data[0]['anchors'][0]['score']=-10.
        self.assertEqual(reader.arithmetic(data)['cutoff'],-10.)
        data[36].update(lexical=True,whole_cosine=-.5)
        data[36]['anchors'][0]['score']=-100.
        self.assertTrue(reader.arithmetic(data)['predictions'][36])

    def test_partial_or_nonfinite_negative_is_not_selectable(self):
        data=rows()
        with self.assertRaises(reader.AuditError): reader.arithmetic(data[:-1])
        data[-1]['anchors'][0]['score']=float('nan')
        with self.assertRaises(reader.AuditError): reader.arithmetic(data)


class BoundaryTests(unittest.TestCase):
    def test_json_ambiguity_nonfinite_and_bool_integer(self):
        for raw in (b'{"a":1,"a":2}',b'{"a":NaN}',b'{"a":1e9999}',b'"\\ud800"'):
            with self.subTest(raw=raw), self.assertRaises((reader.AuditError,ValueError,UnicodeError)):
                reader.decode(raw)
        with self.assertRaises(reader.AuditError): reader.same(True,1,'count')

    def test_git_merkle_content_is_recomputed(self):
        content=b'inert source\n'; child=reader.blob(content)
        body=b'100644 unit.py\0'+bytes.fromhex(child)
        root=sha1(b'tree '+str(len(body)).encode()+b'\0'+body).hexdigest()
        tree={'sha':root,'truncated':False,'tree':[{'path':'unit.py','mode':'100644','type':'blob','sha':child}]}
        self.assertIn('unit.py',reader.verified_tree(tree,root))
        tree['tree'][0]['sha']='a'*40
        with self.assertRaises(reader.AuditError): reader.verified_tree(tree,root)

    def test_unconfirmed_exit_retry_and_timeout_identity_fail(self):
        value=dict(source_commit=reader.SOURCE,phase='collection',attempts=1,status='COMPLETE',
            process_id=8,exited=True,completed_before_deadline=True,stop_confirmed=True,
            exit_code=0,retry=False,hard_timeout_seconds=1230,maximum_native_pairs=384,elapsed_seconds=11.)
        reader.supervisor(value,'collection',10.)
        for key,bad in [('exited',False),('stop_confirmed',False),('attempts',2),
                        ('hard_timeout_seconds',9999),('exit_code',True)]:
            changed=deepcopy(value); changed[key]=bad
            with self.subTest(key=key),self.assertRaises(reader.AuditError): reader.supervisor(changed,'collection',10.)

    def test_failed_features_cannot_enter_complete_projection(self):
        with self.assertRaises(reader.AuditError):
            reader.complete_features({'schema':'plan6-p5-development-features/1','status':'FAIL'},None)

    def test_graph_shape_rejects_bool_or_wrong_provider(self):
        value={'inputs':[{'name':n,'type':'tensor(int64)','shape':['batch','sequence']}
                          for n in ('input_ids','attention_mask')],
               'outputs':[{'name':'logits','type':'tensor(float)','shape':['batch',1]}],
               'providers':['CPUExecutionProvider']}
        reader.graph_contract(value)
        value['outputs'][0]['shape'][1]=True
        with self.assertRaises(reader.AuditError): reader.graph_contract(value)


class ArchiveTests(unittest.TestCase):
    def original(self,directory,names):
        stream=io.BytesIO()
        with warnings.catch_warnings():
            warnings.simplefilter('ignore',UserWarning)
            with zipfile.ZipFile(stream,'w',compression=zipfile.ZIP_STORED) as archive:
                for name in names: archive.writestr(name,b'inert original')
        raw=stream.getvalue(); path=Path(directory)/'original.zip'; path.write_bytes(raw)
        metadata=dict(id=123,name=reader.ARTIFACT_NAMES['development'],size_in_bytes=len(raw),
                      digest='sha256:'+sha256(raw).hexdigest(),workflow_run=dict(id=reader.RUN,
                      head_sha=reader.SOURCE,head_branch=reader.BRANCH))
        return path,metadata

    def test_archive_api_digest_and_every_member_crc(self):
        with tempfile.TemporaryDirectory() as directory:
            path,metadata=self.original(directory,['plain.json'])
            artifact=reader.OriginalZip('development',path,metadata)
            self.assertEqual(artifact.bytes('plain.json'),b'inert original')
            metadata['digest']='sha256:'+'0'*64
            with self.assertRaises(reader.AuditError): reader.OriginalZip('development',path,metadata)

    def test_corrupted_crc_refused_even_with_matching_outer_api_hash(self):
        with tempfile.TemporaryDirectory() as directory:
            path,metadata=self.original(directory,['plain.json'])
            raw=path.read_bytes().replace(b'inert original',b'wrong original',1); path.write_bytes(raw)
            metadata['digest']='sha256:'+sha256(raw).hexdigest()
            with self.assertRaises(zipfile.BadZipFile): reader.OriginalZip('development',path,metadata)

    def test_duplicate_or_unsafe_names_refused(self):
        for names in (['same','same'],['../escape'],['/absolute'],['a\\b']):
            with self.subTest(names=names),tempfile.TemporaryDirectory() as directory:
                path,metadata=self.original(directory,names)
                with self.assertRaises(reader.AuditError): reader.OriginalZip('development',path,metadata)


if __name__=='__main__': unittest.main(verbosity=2)
