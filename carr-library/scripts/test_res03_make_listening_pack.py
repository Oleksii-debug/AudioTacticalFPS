import copy
import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
import warnings
import wave
import zipfile

from res03_make_listening_pack import build, excerpt, sha


def wav(frames=12, sample=1, rate=24000):
    out = io.BytesIO()
    with wave.open(out, 'wb') as w:
        w.setparams((2, 2, rate, 0, 'NONE', 'not compressed'))
        w.writeframes(sample.to_bytes(2, 'little', signed=True)*2*frames)
    return out.getvalue()


class ListeningPackTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.src, self.dst = self.root/'in.zip', self.root/'out.zip'
        self.receipt = dict(status='complete', sample_rate=24000, frames=12,
            stem_labels={'a.wav':'Lada (pre-master)', 'b.wav':'Mykyta (pre-master)',
                         'c.wav':'Clip track: sfx (pre-master)'})
        self.timeline = dict(sample_rate=24000, chapters=[], scenes=[], lines=[])
        for i, role in enumerate(('Lada','Mykyta')):
            cid, eid = f'scene-{i}', f'event-{i}'
            base = i*6
            self.timeline['chapters'].append(dict(id=cid,title=f'Chapter {i}',start_frame=base,end_frame=base+6))
            self.timeline['scenes'].append(dict(scene_id=cid, events=[dict(kind='line',event_id=eid,
                start_frame=0,frames=4,delivery={'profile':'question'})],clips=[dict(clip_id='reaction',start_frame=1,frames=2)] if i==0 else []))
            self.timeline['lines'].append(dict(event_id=eid,role=role,text=f'Line {i}',start_frame=base,end_frame=base+4))
        self.files = {name:wav() for name in ('master.wav','a.wav','b.wav','c.wav')}
        self.report = dict(status='PASS', source_commit='a'*40, sample_rate=24000,frames=12,chapters=2,lines=2,
                           engine_route='public_piper', private_artifacts=False, voice_cloning='NOT_RUN')

    def prepare(self, wrong_digest=False, duplicate=False, extra_report=False):
        files = self.files | {'complete.json':json.dumps(self.receipt).encode(),
                              'timeline.json':json.dumps(self.timeline).encode()}
        self.report['delivery_sha256'] = {name:sha(data) for name,data in files.items()}
        if wrong_digest:
            self.report['delivery_sha256']['master.wav'] = '0'*64
        with zipfile.ZipFile(self.src,'w') as z:
            for name,data in files.items(): z.writestr('delivery/'+name,data)
            z.writestr('result.json',json.dumps(self.report))
            if extra_report: z.writestr('piper-result.json',json.dumps(self.report))
            if duplicate:
                with warnings.catch_warnings():
                    warnings.simplefilter('ignore', UserWarning)
                    z.writestr('delivery/master.wav',files['master.wav'])
        return sha(self.src.read_bytes())

    def reject(self, message, **kwargs):
        identity = self.prepare(**kwargs)
        with self.assertRaisesRegex((ValueError, KeyError), message):
            build(self.src,self.dst,identity,'a'*40)
        self.assertFalse(self.dst.exists())

    def test_valid(self):
        result=build(self.src,self.dst,self.prepare(),'a'*40)
        self.assertEqual(result['audio_files'],5)
        with zipfile.ZipFile(self.dst) as z:
            manifest=json.loads(z.read('manifest.json'))
            self.assertEqual(manifest['human_listening'],'NOT_RUN')
            self.assertEqual(manifest['reaction_frames'],[1,3])
            self.assertEqual(len(manifest['lines']),2)
            self.assertEqual(len(manifest['stem_sha256']),3)
            self.assertIn('NOT_RUN',z.read('listening-review.csv').decode('utf-8-sig'))
            for name,digest in manifest['files'].items(): self.assertEqual(sha(z.read(name)),digest)

    def test_private_clone_report(self):
        self.report.update(engine_route='private_omnivoice', private_artifacts=True,
                           voice_cloning='PASS')
        self.reject('public Piper provenance')

    def test_missing_or_invalid_public_provenance(self):
        original = self.report.copy()
        for key, invalid in [('engine_route', None), ('engine_route', 'other'),
                             ('private_artifacts', None), ('private_artifacts', True),
                             ('private_artifacts', 0), ('private_artifacts', 'false'),
                             ('voice_cloning', None), ('voice_cloning', 'PASS')]:
            with self.subTest(key=key, invalid=invalid):
                self.report = original.copy()
                if invalid is None:
                    del self.report[key]
                else:
                    self.report[key] = invalid
                self.reject('public Piper provenance')

    def test_private_manifest_even_with_public_flags(self):
        self.report['private_manifest_sha256'] = ['a'*64, 'b'*64]
        self.reject('public Piper provenance')

    def test_bad_archive_identity(self):
        self.prepare()
        with self.assertRaisesRegex(ValueError,'archive identity'): build(self.src,self.dst,'0'*64,'a'*40)
        self.assertFalse(self.dst.exists())

    def test_bad_commit(self):
        self.report['source_commit']='b'*40
        self.reject('source/run identity')

    def test_failed_run(self):
        self.report['status']='FAIL'
        self.reject('source/run identity')

    def test_incomplete_publication(self):
        self.receipt['status']='cancelled'
        self.reject('publication status')

    def test_bad_delivery_digest(self): self.reject('delivery digest',wrong_digest=True)
    def test_duplicate_archive_member(self): self.reject('duplicate archive member',duplicate=True)
    def test_duplicate_report(self): self.reject('unique run report',extra_report=True)

    def test_chapter_gap(self):
        self.timeline['chapters'][1]['start_frame']=7
        self.reject('chapter geometry')

    def test_duplicate_event(self):
        self.timeline['scenes'][1]['events'][0]['event_id']='event-0'
        self.reject('duplicate event ID')

    def test_line_geometry(self):
        self.timeline['lines'][0]['end_frame']=3
        self.reject('line geometry/order')

    def test_bad_profile(self):
        self.timeline['scenes'][0]['events'][0]['delivery']['profile']='../../escape'
        self.reject('delivery profile')

    def test_missing_role(self):
        del self.receipt['stem_labels']['a.wav']
        self.reject('dialogue role')

    def test_silent_stem(self):
        self.files['a.wav']=wav(sample=0)
        self.reject('silent excerpt')

    def test_bad_wav(self):
        self.files['master.wav']=wav(rate=22050)
        self.reject('PCM geometry')

    def test_reaction_outside_chapter(self):
        self.timeline['scenes'][0]['clips'][0]['frames']=10
        self.reject('reaction outside chapter')

    def test_missing_line(self):
        self.timeline['lines'].pop()
        self.reject('line coverage')

    def test_duplicate_stem_label(self):
        self.receipt['stem_labels']['b.wav']='Lada (pre-master)'
        self.reject('duplicate stem label')

    def test_existing_destination(self):
        identity=self.prepare()
        self.dst.write_bytes(b'preserve')
        with self.assertRaises(FileExistsError): build(self.src,self.dst,identity,'a'*40)
        self.assertEqual(self.dst.read_bytes(),b'preserve')

    def test_invalid_excerpt_bounds(self):
        for start,end in ((-1,2),(1,1),(0,13),(False,2),(1.0,2)):
            with self.subTest(start=start,end=end),self.assertRaisesRegex(ValueError,'invalid excerpt interval'):
                excerpt(b'\x01\x00\x01\x00'*12,start,end,24000)


if __name__=='__main__': unittest.main()
