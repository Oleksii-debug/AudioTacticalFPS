#!/usr/bin/env python3
"""Diagnostic: transplant only FFmpeg's leading ID3v2.3 chapter tag; keep LAME's MPEG payload exact.
Not a production metadata parser or approved runtime dependency.
"""
import argparse
import concurrent.futures
from fractions import Fraction
import json
from pathlib import Path
import tempfile
import wave
from qualify_lame import RATES, OFFSETS, run, sha


def id3v23_prefix(data):
    if len(data) < 10 or data[:5] != b'ID3\x03\x00' or data[5] != 0:
        raise ValueError('Expected ordinary ID3v2.3 header, no extra flags')
    size = 0
    for b in data[6:10]:
        if b & 128:
            raise ValueError('Not syncsafe')
        size = (size << 7) | b
    end = 10 + size
    if not 10 < end < len(data):
        raise ValueError('Invalid ID3 boundary')
    return data[:end]


def case(item):
    rate, channels, frames = item
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        src = d / 'джерело.wav'; lame = d / 'lame.mp3'; remux = d / 'remux.mp3'; output = d / 'chapters.mp3'
        with wave.open(str(src), 'wb') as w:
            w.setparams((channels, 2, rate, 0, 'NONE', 'not compressed'))
            w.writeframes((b'\x11\x01\x22\xff'*((frames*channels+1)//2))[:frames*channels*2])
        original = sha(src)
        bitrate = 64 if rate <= 24000 else 128
        run('lame', '--silent', '-T', '-m', 'm' if channels == 1 else 's', '--resample', str(rate/1000), '-b', bitrate, src, lame)
        meta = d / 'chapters.txt'; split = frames // 2
        meta.write_text(f';FFMETADATA1\n[CHAPTER]\nTIMEBASE=1/{rate}\nSTART=0\nEND={split}\ntitle=Розділ 1\n[CHAPTER]\nTIMEBASE=1/{rate}\nSTART={split}\nEND={frames}\ntitle=Chapter 2\n')
        run('ffmpeg', '-v', 'error', '-nostdin', '-i', lame, '-f', 'ffmetadata', '-i', meta,
            '-map', '0:a:0', '-map_chapters', '1', '-id3v2_version', '3', '-c:a', 'copy', remux)
        raw = lame.read_bytes()
        assert raw[:2][0] == 255 and raw[1] & 224 == 224, 'No leading MPEG sync'
        tag = id3v23_prefix(remux.read_bytes())
        output.write_bytes(tag + raw)
        assert output.read_bytes()[len(tag):] == raw
        decoded = d / 'decoded.wav'
        run('ffmpeg', '-v', 'error', '-nostdin', '-i', output, '-map', '0:a:0', '-c:a', 'pcm_s16le', decoded)
        with wave.open(str(decoded), 'rb') as w:
            observed = w.getnframes(); assert (w.getframerate(), w.getnchannels()) == (rate, channels)
        chapters = json.loads(run('ffprobe', '-v', 'error', '-show_chapters', '-of', 'json', output))['chapters']
        assert len(chapters) == 2
        expected = [(0,split,'Розділ 1'),(split,frames,'Chapter 2')]
        offsets = []
        for ch, (start,end,title) in zip(chapters, expected):
            assert ch['tags']['title'] == title
            tb = Fraction(ch['time_base'])
            for k, expected_sample in [('start',start),('end',end)]:
                delta = abs(Fraction(ch[k])*tb - Fraction(expected_sample,rate))
                assert delta <= Fraction(1,1000)
                offsets.append(float(delta*1000))
        assert sha(src) == original
        return dict(rate=rate,channels=channels,frames=frames,decoded_frames=observed,delta=observed-frames,chapter_count=2,chapter_max_error_ms=max(offsets),mpeg_payload_unchanged=True,source_unchanged=True)


def main():
    p=argparse.ArgumentParser();p.add_argument('--output',type=Path,required=True);p.add_argument('--workers',type=int,default=4);a=p.parse_args()
    items=[(r,c,2304+o) for r in RATES for c in (1,2) for o in OFFSETS]
    with concurrent.futures.ThreadPoolExecutor(max_workers=a.workers) as pool: rows=list(pool.map(case,items))
    summary=dict(cases=len(rows),exact=sum(r['delta']==0 for r in rows),mismatch=sum(r['delta']!=0 for r in rows),chapters=sum(r['chapter_count'] for r in rows),chapter_max_error_ms=max(r['chapter_max_error_ms'] for r in rows),mpeg_payload_unchanged=sum(r['mpeg_payload_unchanged'] for r in rows),source_unchanged=sum(r['source_unchanged'] for r in rows))
    a.output.write_text(json.dumps(dict(summary=summary,rows=rows),indent=2,ensure_ascii=False)+'\n');print(json.dumps(summary,indent=2));return 1 if summary['mismatch'] else 0


if __name__ == '__main__': raise SystemExit(main())
