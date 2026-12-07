import hashlib,json, pathlib, subprocess, tempfile, unittest, zipfile, xml.etree.ElementTree as ET
from res13_reader_control import controls, sha

ROOT=pathlib.Path(__file__).parent/'fixtures'
ROW=next(r for r in json.loads((ROOT/'manifest.json').read_text())['publications'] if r['format']=='epub' and r['case']=='narrated-from-wav')
ROWS=json.loads((ROOT/'control-manifest.json').read_text())
class Checks(unittest.TestCase):
    def test_exact_source(self):
        self.assertEqual(sha((ROOT/ROW['file']).read_bytes()),ROW['sha256'])
    def test_determinism(self):
        with tempfile.TemporaryDirectory() as p:
            root=pathlib.Path(p);(root/ROW['file']).write_bytes((ROOT/ROW['file']).read_bytes());self.assertEqual(controls(root,ROW),ROWS)
    def test_control_audio_identity_and_decode(self):
        with zipfile.ZipFile(ROOT/ROW['file']) as z:
            original=z.read(next(n for n in z.namelist() if n.endswith('.mp3')))
        for row in ROWS:
            with self.subTest(format=row['format']),zipfile.ZipFile(ROOT/row['file']) as z:
                audio=z.read(next(n for n in z.namelist() if n.endswith('.mp3')))
                self.assertEqual(audio,original);self.assertEqual(sha(audio),row['audio_sha256'])
                decoded=subprocess.run(['ffmpeg','-v','error','-i','pipe:0','-t','18','-f','s16le','-ar','48000','-ac','1','pipe:1'],input=audio,capture_output=True,check=True).stdout
                self.assertEqual(len(decoded),18*48000*2);self.assertTrue(any(decoded))
    def test_epub_container_and_first_target(self):
        with zipfile.ZipFile(ROOT/ROWS[0]['file']) as z:
            self.assertEqual(z.namelist()[0],'mimetype');self.assertEqual(z.infolist()[0].compress_type,zipfile.ZIP_STORED)
            self.assertEqual(z.read('mimetype'),b'application/epub+zip')
            ns={'o':'http://www.idpf.org/2007/opf','s':'http://www.w3.org/ns/SMIL','x':'http://www.w3.org/1999/xhtml'}
            opf=ET.fromstring(z.read('EPUB/package.opf'));self.assertEqual(opf.find('.//o:item[@id="chapter"]',ns).get('media-overlay'),'mo')
            smil=ET.fromstring(z.read('EPUB/overlay.smil'));self.assertEqual(smil.find('.//s:text',ns).get('src'),'chapter.xhtml#start');self.assertEqual(smil.find('.//s:audio',ns).get('clipEnd'),'18s')
            body=ET.fromstring(z.read('EPUB/chapter.xhtml')).find('x:body',ns);self.assertEqual(list(body)[0].get('id'),'start')
    def test_daisy_first_target(self):
        with zipfile.ZipFile(ROOT/ROWS[1]['file']) as z:
            ns={'x':'http://www.w3.org/1999/xhtml'};ncc=ET.fromstring(z.read('ncc.html'));self.assertEqual(ncc.find('.//x:a',ns).get('href'),'book.smil#p')
            smil=ET.fromstring(z.read('book.smil'));self.assertEqual(smil.find('.//par').get('id'),'p');self.assertEqual(smil.find('.//audio').get('clip-end'),'npt=18s');self.assertEqual(smil.find('.//text').get('src'),'content.html#start')
            body=ET.fromstring(z.read('content.html')).find('x:body',ns);self.assertEqual(list(body)[0].get('id'),'start')
    def test_reject_modified_source(self):
        with tempfile.TemporaryDirectory() as p:
            root=pathlib.Path(p);(root/ROW['file']).write_bytes(b'wrong')
            with self.assertRaises(ValueError):controls(root,ROW)
            self.assertFalse((root/'control-minimal.epub').exists())
    def test_no_overwrite(self):
        with tempfile.TemporaryDirectory() as p:
            root=pathlib.Path(p);(root/ROW['file']).write_bytes((ROOT/ROW['file']).read_bytes());target=root/'control-minimal.epub';target.write_bytes(b'keep')
            with self.assertRaises(FileExistsError):controls(root,ROW)
            self.assertEqual(target.read_bytes(),b'keep')
if __name__=='__main__':unittest.main(verbosity=2)
