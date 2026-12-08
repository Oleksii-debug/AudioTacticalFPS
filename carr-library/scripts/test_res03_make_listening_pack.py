import copy
import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock
import warnings
import wave
import zipfile

from res03_make_listening_pack import build, excerpt, sha


def wav(frames=12, sample=1, rate=24000, active=None):
    out = io.BytesIO()
    with wave.open(out, 'wb') as w:
        w.setparams((2, 2, rate, 0, 'NONE', 'not compressed'))
        w.writeframes(b''.join((sample if active is None or i in active else 0)
                               .to_bytes(2, 'little', signed=True)*2 for i in range(frames)))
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
                start_frame=0,frames=4,delivery={'profile':'question'})],clips=[dict(clip_id='reaction',start_frame=1,frames=2,track='sfx')] if i==0 else []))
            self.timeline['lines'].append(dict(event_id=eid,role=role,text=f'Line {i}',start_frame=base,end_frame=base+4))
        self.files = {'master.wav': wav(), 'a.wav': wav(active=range(4)),
                      'b.wav': wav(active=range(6,10)), 'c.wav': wav(active=range(1,3)),
                      'chapter-000001.wav': wav(frames=6), 'chapter-000002.wav': wav(frames=6)}
        self.files['reading-copy.txt'] = b'public fixture reading copy'
        self.files['subtitles.srt'] = (b'1\n00:00:00,000 --> 00:00:00,001\nLada: Line 0\n\n'
                                       b'2\n00:00:00,000 --> 00:00:00,001\nMykyta: Line 1\n')
        self.receipt_override = {}
        self.report = dict(status='PASS', source_commit='a'*40, sample_rate=24000,frames=12,chapters=2,lines=2,
                           engine_route='public_piper', private_artifacts=False, voice_cloning='NOT_RUN')

    def prepare(self, wrong_digest=False, duplicate=False, extra_report=False):
        self.timeline['source_sha256'] = sha(self.files['reading-copy.txt'])
        files = self.files | {'timeline.json':json.dumps(self.timeline).encode()}
        self.receipt.update(source_sha256=self.timeline['source_sha256'], chapters=copy.deepcopy(self.timeline['chapters']),
            stem_names=list(self.receipt['stem_labels']), files=[dict(name=name, sha256=sha(data), size=len(data))
                for name,data in files.items() if name != 'reading-copy.txt'])
        self.receipt.update(self.receipt_override)
        files['complete.json'] = json.dumps(self.receipt).encode()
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
        try:
            with self.assertRaisesRegex((ValueError, KeyError), message):
                build(self.src,self.dst,identity,'a'*40)
            self.assertFalse(self.dst.exists())
        finally:
            self.dst.unlink(missing_ok=True)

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


    def test_archive_replacement_after_hash(self):
        identity = self.prepare()
        original = self.root/'original.zip'
        self.src.replace(original)
        self.timeline['lines'][0]['text'] = 'Substituted after hashing'
        self.prepare()
        replacement = self.root/'replacement.zip'
        self.src.replace(replacement)
        original.replace(self.src)
        real_zip = zipfile.ZipFile
        swapped = False

        def swap_then_open(file, *args, **kwargs):
            nonlocal swapped
            if not swapped:
                swapped = True
                replacement.replace(self.src)
            return real_zip(file, *args, **kwargs)

        with mock.patch('res03_make_listening_pack.zipfile.ZipFile', side_effect=swap_then_open):
            build(self.src, self.dst, identity, 'a'*40)
        self.assertTrue(swapped)
        with real_zip(self.dst) as z:
            manifest = json.loads(z.read('manifest.json'))
        self.assertEqual(manifest['archive_sha256'], identity)
        self.assertEqual(manifest['lines'][0]['text'], 'Line 0')

    def test_duplicate_json_keys(self):
        for member, prefix in [('result.json', b'{"private_artifacts":true,'),
                               ('delivery/complete.json', b'{"status":"cancelled",'),
                               ('delivery/timeline.json', b'{"sample_rate":1,')]:
            with self.subTest(member=member):
                self.prepare()
                with zipfile.ZipFile(self.src) as z:
                    files = {name: z.read(name) for name in z.namelist()}
                files[member] = prefix + files[member][1:]
                if member.startswith('delivery/'):
                    report = json.loads(files['result.json'])
                    if member == 'delivery/timeline.json':
                        receipt = json.loads(files['delivery/complete.json'])
                        record = next(row for row in receipt['files'] if row['name'] == 'timeline.json')
                        record.update(sha256=sha(files[member]), size=len(files[member]))
                        files['delivery/complete.json'] = json.dumps(receipt).encode()
                        report['delivery_sha256']['complete.json'] = sha(files['delivery/complete.json'])
                    report['delivery_sha256'][member.removeprefix('delivery/')] = sha(files[member])
                    files['result.json'] = json.dumps(report).encode()
                with zipfile.ZipFile(self.src, 'w') as z:
                    for name, data in files.items():
                        z.writestr(name, data)
                try:
                    with self.assertRaisesRegex(ValueError, 'duplicate JSON key'):
                        build(self.src, self.dst, sha(self.src.read_bytes()), 'a'*40)
                    self.assertFalse(self.dst.exists())
                finally:
                    self.dst.unlink(missing_ok=True)

    def test_duplicate_empty_chapter_hides_scene(self):
        self.timeline['scenes'][1]['events'] = []
        self.timeline['lines'].pop()
        self.report['lines'] = 1
        self.timeline['chapters'][1]['id'] = 'scene-2'
        self.timeline['scenes'].append(dict(scene_id='scene-2', events=[], clips=[]))
        self.timeline['chapters'].append(dict(id='scene-2', title='Duplicate', start_frame=12, end_frame=18))
        self.timeline['chapters'][1]['end_frame'] = 12
        self.report.update(frames=18, chapters=3)
        self.receipt['frames'] = 18
        self.files = {name: wav(frames=18) if name.endswith('.wav') else data for name, data in self.files.items()}
        self.reject('chapter/scene identity')

    def test_inconsistent_reading_copy(self):
        self.receipt_override['source_sha256'] = '0'*64
        self.reject('reading source identity')

    def test_inconsistent_receipt_chapter(self):
        chapters = copy.deepcopy(self.timeline['chapters'])
        chapters[0]['title'] = 'Other chapter'
        self.receipt_override['chapters'] = chapters
        self.reject('publication chapter identity')

    def test_duplicate_receipt_file(self):
        self.prepare()
        self.receipt_override['files'] = self.receipt['files'] + [self.receipt['files'][0]]
        self.reject('duplicate publication file')

    def test_inconsistent_receipt_file(self):
        for field, value in [('sha256', '0'*64), ('size', 1)]:
            with self.subTest(field=field):
                self.receipt_override.clear()
                self.prepare()
                records = copy.deepcopy(self.receipt['files'])
                next(row for row in records if row['name'] == 'master.wav')[field] = value
                self.receipt_override['files'] = records
                self.reject('publication file identity: master.wav')

    def test_inconsistent_stem_inventory(self):
        self.receipt_override['stem_names'] = ['a.wav', 'b.wav', 'b.wav']
        self.reject('publication stem inventory')

    def test_inconsistent_subtitles(self):
        original = self.files['subtitles.srt']
        for old, new in [(b'Lada: Line 0', b'Mykyta: Line 0'), (b'Line 0', b'Wrong words'),
                         (b'00:00:00,001', b'00:00:00,002')]:
            with self.subTest(old=old):
                self.files['subtitles.srt'] = original.replace(old, new, 1)
                self.reject('subtitle text/timing identity')

    def test_chapter_signal_substitution(self):
        self.files['chapter-000002.wav'] = wav(frames=6, sample=2)
        self.reject('chapter PCM identity')

    def test_chapter_wrong_length(self):
        self.files['chapter-000002.wav'] = wav(frames=5)
        self.reject('PCM geometry')

    def test_dialogue_stem_crosstalk(self):
        self.files['a.wav'] = wav(active=[0,1,2,3,7])
        self.reject('stem routing: Lada')

    def test_sfx_stem_crosstalk(self):
        self.files['c.wav'] = wav(active=[1,2,5])
        self.reject('stem routing: Clip track: sfx')

    def test_wrong_reaction_track(self):
        self.timeline['scenes'][0]['clips'][0]['track'] = 'other'
        self.reject('reaction track identity')

    def test_write_failure_does_not_publish_partial_archive(self):
        identity = self.prepare()
        original = zipfile.ZipFile.writestr
        calls = 0
        def fail_second(archive, name, data, *args, **kwargs):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise OSError('simulated output write failure')
            return original(archive, name, data, *args, **kwargs)
        with mock.patch.object(zipfile.ZipFile, 'writestr', fail_second):
            with self.assertRaisesRegex(OSError, 'simulated output write failure'):
                build(self.src, self.dst, identity, 'a'*40)
        self.assertFalse(self.dst.exists())
        self.assertEqual(set(self.root.iterdir()), {self.src})

    def test_output_verification_failure_never_publishes(self):
        identity = self.prepare()
        original = zipfile.ZipFile.testzip
        calls = 0
        def corrupt_output(archive):
            nonlocal calls
            calls += 1
            return 'manifest.json' if calls == 2 else original(archive)
        with mock.patch.object(zipfile.ZipFile, 'testzip', corrupt_output):
            with self.assertRaisesRegex(ValueError, 'output inventory'):
                build(self.src, self.dst, identity, 'a'*40)
        self.assertFalse(self.dst.exists())
        self.assertEqual(set(self.root.iterdir()), {self.src})

    def test_output_is_invisible_until_verified(self):
        identity = self.prepare()
        original = zipfile.ZipFile.testzip
        calls = 0
        def check_visibility(archive):
            nonlocal calls
            calls += 1
            if calls == 2:
                self.assertFalse(self.dst.exists())
            return original(archive)
        with mock.patch.object(zipfile.ZipFile, 'testzip', check_visibility):
            build(self.src, self.dst, identity, 'a'*40)
        self.assertEqual(calls, 2)
        self.assertTrue(self.dst.is_file())
        self.assertEqual(set(self.root.iterdir()), {self.src, self.dst})

    def test_competing_destination_is_not_overwritten(self):
        identity = self.prepare()
        original = zipfile.ZipFile.testzip
        calls = 0
        def competitor(archive):
            nonlocal calls
            calls += 1
            result = original(archive)
            if calls == 2:
                self.dst.write_bytes(b'other writer')
            return result
        with mock.patch.object(zipfile.ZipFile, 'testzip', competitor):
            with self.assertRaises(FileExistsError):
                build(self.src, self.dst, identity, 'a'*40)
        self.assertEqual(self.dst.read_bytes(), b'other writer')
        self.assertEqual(set(self.root.iterdir()), {self.src, self.dst})

if __name__=='__main__': unittest.main()
