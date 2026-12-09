"""Objective PCM audit of public RES-03 archives. No perceptual speech grading."""
import argparse
from array import array
import hashlib
import io
import json
import math
from pathlib import Path
import sys
import wave
import zipfile

EXPECTED = {
    'dc9e636426ed3235ae179867de5e926d666a43fc985c939b37baef425e85f86c': 'Windows',
    'f19c58c219d6b6c34844c490c3cb3f859c9fdfea877761207d44bfbdf14931b4': 'Linux',
}
SOURCE = 'ed7891fdadda6cd8164c4c2252e8f4e55f0bca6b'


def db(value):
    return round(20 * math.log10(value / 32768), 3) if value > 0 else None


def metrics(samples, rate):
    if not samples or rate < 50:
        raise ValueError('empty or invalid PCM')
    n = len(samples)
    power = sum(v*v for v in samples)
    peak = max(abs(min(samples)), abs(max(samples)))
    full_scale = sum(v in (-32768, 32767) for v in samples)
    # 20 ms RMS below -50 dBFS is an objective low-energy proxy, not VAD.
    block = rate // 50
    low = longest = run = 0
    for pos in range(0, n, block):
        x = samples[pos:pos+block]
        if sum(v*v for v in x) < len(x) * 32768**2 * 1e-5:
            low += len(x)
            run += len(x)
            longest = max(longest, run)
        else:
            run = 0
    return {'frames': n, 'peak_dbfs': db(peak), 'rms_dbfs': db(math.sqrt(power/n)),
            'full_scale_samples': full_scale, 'dc_offset_pcm': round(sum(samples)/n, 3),
            'low_energy_fraction': round(low/n, 6), 'longest_low_energy_ms': round(longest*1000/rate, 3)}


def stereo(data, rate, frames):
    with wave.open(io.BytesIO(data), 'rb') as w:
        if (w.getnchannels(),w.getsampwidth(),w.getframerate(),w.getnframes()) != (2,2,rate,frames):
            raise ValueError('unexpected WAV geometry')
        raw = w.readframes(frames)
    if len(raw) != frames*4:
        raise ValueError('truncated WAV')
    a = array('h', raw)
    if sys.byteorder != 'little':
        a.byteswap()
    return a[::2],a[1::2]


def audit(path):
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if digest not in EXPECTED:
        raise ValueError('unrecognized public artifact')
    with zipfile.ZipFile(path) as z:
        t=json.loads(z.read('delivery/timeline.json'))
        r=json.loads(z.read('result.json' if EXPECTED[digest]=='Linux' else 'piper-result.json'))
        if r['source_commit'] != SOURCE:
            raise ValueError('source mismatch')
        rate, frames = t['sample_rate'],r['frames']
        master=stereo(z.read('delivery/master.wav'),rate,frames)
        stems={role:stereo(z.read('delivery/'+name),rate,frames)[channel] for role,name,channel in [('Lada','stem-001.wav',0),('Mykyta','stem-002.wav',1)]}
        rows=[]
        for line in t['lines']:
            a,b=line['start_frame'],line['end_frame']
            if not 0 <= a < b <= frames:
                raise ValueError('invalid line bounds')
            m=metrics(stems[line['role']][a:b],rate)
            rows.append({'event_id':line['event_id'],'role':line['role'],**m})
        clip=t['scenes'][0]['clips'][0]
        reaction=stereo(z.read('delivery/stem-004.wav'),rate,frames)
        a,b=clip['start_frame'],clip['start_frame']+clip['frames']
        # Two channels are separate measurements, so cancellation cannot hide energy.
        return {'platform':EXPECTED[digest],'source':SOURCE,'artifact_sha256':digest,
                'lines':rows,'master_channels':[metrics(x,rate) for x in master],
                'reaction_channels':[metrics(x[a:b],rate) for x in reaction],
                'all_lines_nonzero':all(x['peak_dbfs'] is not None for x in rows),
                'line_full_scale_samples':sum(x['full_scale_samples'] for x in rows),
                'status':'MEASURED_NOT_LISTENED'}

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('archives',nargs='+',type=Path)
    for path in p.parse_args().archives:
        print(json.dumps(audit(path),ensure_ascii=False))
