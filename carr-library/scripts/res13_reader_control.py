"""Independent minimal publications for controlled reader diagnostics.
Same authored MP3 as product fixture, different packaging and first SMIL anchor.
Not prequalified by a reader. No private inputs, no application install.
"""
import hashlib
import json
from pathlib import Path
import zipfile


def sha(data):
    return hashlib.sha256(data).hexdigest()


def archive(target, parts):
    with zipfile.ZipFile(target, 'x') as out:
        for name, body in parts:
            info = zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_STORED if name == 'mimetype' else zipfile.ZIP_DEFLATED
            out.writestr(info, body)


def controls(root, source_row):
    """Use exactly one already validated source EPUB; retain its bytes unchanged."""
    source = root / source_row['file']
    if source.resolve().parent != root.resolve() or sha(source.read_bytes()) != source_row['sha256']:
        raise ValueError('source fixture identity mismatch')
    with zipfile.ZipFile(source) as book:
        members = [n for n in book.namelist() if n.endswith('.mp3')]
        if len(members) != 1:
            raise ValueError('expected one embedded MP3')
        audio = book.read(members[0])
    if max(i['end'] for i in source_row['intervals']) < 18:
        raise ValueError('source audio too short')
    epub = root / 'control-minimal.epub'
    daisy = root / 'control-minimal-daisy.zip'
    archive(epub, [
        ('mimetype', 'application/epub+zip'),
        ('META-INF/container.xml', '<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container" version="1.0"><rootfiles><rootfile full-path="EPUB/package.opf" media-type="application/oebps-package+xml"/></rootfiles></container>'),
        ('EPUB/package.opf', '<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="uid"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:identifier id="uid">urn:uuid:3e953dc3-19eb-4e16-ad69-d89aa38824a1</dc:identifier><dc:title>RES13 EPUB control</dc:title><dc:language>en</dc:language><meta property="dcterms:modified">2026-01-01T00:00:00Z</meta><meta property="media:duration">00:00:18</meta><meta property="media:duration" refines="#mo">00:00:18</meta></metadata><manifest><item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/><item id="chapter" href="chapter.xhtml" media-type="application/xhtml+xml" media-overlay="mo"/><item id="mo" href="overlay.smil" media-type="application/smil+xml"/><item id="audio" href="tone.mp3" media-type="audio/mpeg"/></manifest><spine><itemref idref="chapter"/></spine></package>'),
        ('EPUB/nav.xhtml', '<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" lang="en" xml:lang="en"><head><title>Contents</title></head><body><nav epub:type="toc"><h1>Contents</h1><ol><li><a href="chapter.xhtml#start">Control</a></li></ol></nav></body></html>'),
        ('EPUB/chapter.xhtml', '<html xmlns="http://www.w3.org/1999/xhtml" lang="en" xml:lang="en"><head><title>Control</title></head><body><h1 id="start">440 Hz control tone</h1></body></html>'),
        ('EPUB/overlay.smil', '<smil xmlns="http://www.w3.org/ns/SMIL" version="3.0"><body><par id="p"><text src="chapter.xhtml#start"/><audio src="tone.mp3" clipBegin="0s" clipEnd="18s"/></par></body></smil>'),
        ('EPUB/tone.mp3', audio),
    ])
    doctype = '<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.0 Transitional//EN" "http://www.w3.org/TR/xhtml1/DTD/xhtml1-transitional.dtd">'
    uid = 'urn:uuid:881ae4eb-c701-4537-95b3-7c9536c9e24a'
    meta = {'dc:title':'RES13 DAISY control','dc:identifier':uid,'dc:date':'2026-01-01','dc:format':'Daisy 2.02','dc:language':'en','dc:publisher':'Synthetic control','ncc:charset':'utf-8','ncc:tocItems':'1','ncc:totalTime':'00:00:18','ncc:pageFront':'0','ncc:pageNormal':'0','ncc:pageSpecial':'0','ncc:depth':'1','ncc:multimediaType':'audioFullText','ncc:generator':'Independent synthetic control','ncc:files':'4'}
    tags = ''.join(f'<meta name="{k}" content="{v}"/>' for k,v in meta.items())
    archive(daisy, [
        ('ncc.html', doctype+'<html xmlns="http://www.w3.org/1999/xhtml" lang="en" xml:lang="en"><head><title>RES13 DAISY control</title><meta http-equiv="Content-Type" content="text/html; charset=utf-8"/>'+tags+'</head><body><h1 id="title" class="title"><a href="book.smil#p">RES13 DAISY control</a></h1></body></html>'),
        ('content.html', doctype+'<html xmlns="http://www.w3.org/1999/xhtml" lang="en" xml:lang="en"><head><title>Control</title><meta http-equiv="Content-Type" content="text/html; charset=utf-8"/><meta name="dc:identifier" content="'+uid+'"/></head><body><h1 id="start">440 Hz control tone</h1></body></html>'),
        ('book.smil','<!DOCTYPE smil PUBLIC "-//W3C//DTD SMIL 1.0//EN" "http://www.w3.org/TR/REC-SMIL/SMIL10.dtd"><smil><head><meta name="dc:format" content="Daisy 2.02"/><meta name="dc:identifier" content="'+uid+'"/><meta name="dc:title" content="RES13 DAISY control"/><meta name="ncc:totalElapsedTime" content="0s"/><meta name="ncc:timeInThisSmil" content="18s"/><meta name="ncc:generator" content="Independent synthetic control"/><layout><region id="text-view"/></layout></head><body><seq dur="18s"><par id="p" endsync="last"><text id="t" src="content.html#start" region="text-view"/><audio id="a" src="tone.mp3" clip-begin="npt=0s" clip-end="npt=18s"/></par></seq></body></smil>'),
        ('tone.mp3', audio),
    ])
    rows = [dict(case='independent-minimal', format=kind, file=path.name,
                 sha256=sha(path.read_bytes()), audio_sha256=sha(audio),
                 intervals=[dict(end=18)], role='experimental-control',
                 source_fixture_sha256=source_row['sha256'])
            for kind,path in [('epub',epub),('daisy-2.02',daisy)]]
    if sha(source.read_bytes()) != source_row['sha256']:
        raise RuntimeError('source changed')
    return rows


def main(root):
    manifest=json.loads((root/'manifest.json').read_text(encoding='utf-8'))
    source=[r for r in manifest['publications'] if r['format']=='epub' and r['case']=='narrated-from-wav']
    if len(source)!=1:
        raise ValueError('expected exactly one narrated WAV fixture')
    rows=controls(root,source[0])
    with (root/'control-manifest.json').open('x',encoding='utf-8') as out:
        json.dump(rows,out,indent=2)


if __name__=='__main__':
    import sys
    main(Path(sys.argv[1]))
