"""Independent audit of PR 2990 public full-episode artifacts; no product import.

Usage: python res03_verify_routing.py PATH_TO_WINDOWS_ZIP PATH_TO_LINUX_ZIP
Only historical artifacts are qualified, not a new inference or installed build.
"""
import argparse
import hashlib
import io
import json
from pathlib import Path
import sys
import wave
import zipfile
from array import array

SOURCE = 'b7970820f6e64e76bc55ab59d85c679513d83ca8'
ARCHIVES = {
    '1c483fce327a3726e7344b2577344dfd5c611046796ae0affe3dcb866db6205a': ('Windows', 'piper-result.json'),
    '5973d7861db6e943ff69f04c4b87140223583ff24d241c6bd346381632fcddab': ('Linux', 'result.json'),
}
ROLES = ('Lada', 'Mykyta')
PROFILES = ('question', 'statement', 'dry', 'exclamation', 'ironic', 'statement')


def digest(data):
    return hashlib.sha256(data).hexdigest()


def require(condition, label):
    if not condition:
        raise ValueError(label)


def audio(data, frames):
    with wave.open(io.BytesIO(data), 'rb') as wav:
        require((wav.getframerate(), wav.getnchannels(), wav.getsampwidth(), wav.getnframes())
                == (24000, 2, 2, frames), 'PCM geometry')
        samples = wav.readframes(frames)
    require(len(samples) == frames * 4, 'PCM truncation')
    return samples


def isolated_channel(pcm, channel, intervals):
    values = array('h', pcm)[channel::2]
    other = array('h', pcm)[1-channel::2]
    if sys.byteorder != 'little':
        values.byteswap()
        other.byteswap()
    require(not any(other), 'opposite channel leakage')
    end = 0
    for start, stop in intervals:
        require(end <= start < stop <= len(values), 'invalid role interval')
        require(not any(values[end:start]), 'role outside scheduled interval')
        require(any(values[start:stop]), 'silent scheduled role')
        end = stop
    require(not any(values[end:]), 'role after final interval')


def bounded_aux(pcm, start, end):
    require(0 <= start < end <= len(pcm)//4, 'invalid auxiliary interval')
    require(not any(pcm[:start*4]) and not any(pcm[end*4:]), 'auxiliary leakage')
    require(any(pcm[start*4:end*4]), 'silent auxiliary interval')


def audit(path):
    raw = Path(path).read_bytes()
    identity = digest(raw)
    require(identity in ARCHIVES, 'unrecognized artifact identity')
    platform, result_name = ARCHIVES[identity]
    checks = []
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        def read(name):
            return z.read('delivery/' + name)
        result = json.loads(z.read(result_name))
        receipt = json.loads(read('complete.json'))
        timeline = json.loads(read('timeline.json'))
        commit_file = 'tested-commit.txt' if platform == 'Windows' else 'source-commit.txt'
        require(z.read(commit_file).decode('utf-8-sig').strip() == SOURCE
                == result['source_commit'], 'source identity')
        checks.append('source_identity')
        original = read('authored-episode.txt').decode('utf-8-sig').splitlines()
        edited = read('reading-copy.txt').decode('utf-8-sig').splitlines()
        expected = [s.replace('пам’ятаєш', 'пам’ята́єш') for s in original]
        old = 'Lada: Дата зазначена. Назва міста є. Запис зберігся.'
        new = 'Lada: Дата зазначена. Назва міста є. Оригінал надійно збережено.'
        index = expected.index(old)
        expected[index:index+1] = ['[take take-b.wav]', new]
        require(edited == expected, 'unexpected script edit')
        checks.append('exact_script_delta')
        lines = timeline['lines']
        chapters = timeline['chapters']
        scenes = timeline['scenes']
        require(len(lines) == 24 and len(chapters) == len(scenes) == 4, 'inventory')
        authored = [s.split(': ', 1) for s in edited if s.startswith(('Lada: ', 'Mykyta: '))]
        require(authored == [[l['role'], l['text']] for l in lines], 'authored line binding')
        checks.append('authored_line_binding')
        events = []
        for i, (chapter, scene) in enumerate(zip(chapters, scenes)):
            require(chapter['id'] == scene['scene_id'], 'chapter/scene identity')
            ev = scene['events']
            require(len(ev) == 6 and all(e['kind'] == 'line' for e in ev), 'scene event inventory')
            for e, line in zip(ev, lines[i*6:i*6+6]):
                start = chapter['start_frame'] + e['start_frame']
                require(e['event_id'] == line['event_id'] and start == line['start_frame']
                        and start + e['frames'] == line['end_frame'] <= chapter['end_frame'], 'event geometry')
            events.extend(ev)
        require(len({e['event_id'] for e in events}) == 24, 'event identity collision')
        checks.append('event_global_offsets')
        require(tuple(e['delivery']['profile'] for e in events) == PROFILES*4, 'delivery profile order')
        checks.append('delivery_profile_order')
        calls = result['actual_synthesis_calls']
        assets = result['phases'][0]['asset_sha256']
        selected = [(i,e['selected_take']) for i,e in enumerate(events) if 'selected_take' in e]
        require(selected == [(8, {'asset':'take-b.wav','source_sha256':assets['take-b.wav']})]
                and assets['take-a.wav'] != assets['take-b.wav'] == calls[2]['pcm_sha256'], 'selected take provenance')
        checks.append('take_b_provenance')
        original_lines = [s.split(': ',1)[1] for s in original if s.startswith(('Lada: ', 'Mykyta: '))]
        expected_texts = [l['text'] if i != 8 else original_lines[i] for i,l in enumerate(lines)] + [lines[8]['text']]
        require([c['text_sha256'] for c in calls[3:]] == [digest(s.encode()) for s in expected_texts], 'inference text identity')
        require([c['voice'].rsplit(':',1)[1] for c in calls[3:]] == ['0','1']*12+['0']
                and all(c['language']=='uk-UA' for c in calls), 'inference role/language identity')
        checks.append('inference_text_role_binding')
        total = receipt['frames']
        master = audio(read('master.wav'), total)
        for i,ch in enumerate(chapters,1):
            start,end = ch['start_frame'],ch['end_frame']
            require(audio(read(f'chapter-{i:06d}.wav'),end-start) == master[start*4:end*4], 'chapter PCM mismatch')
        checks.append('chapter_pcm_exact')
        labels = receipt['stem_labels']
        require(labels == {'stem-001.wav':'Lada (pre-master)','stem-002.wav':'Mykyta (pre-master)',
                           'stem-003.wav':'Music (dry) (pre-master)','stem-004.wav':'Clip track: sfx (pre-master)'}, 'stem labels')
        for i, role in enumerate(ROLES):
            intervals = [(l['start_frame'],l['end_frame']) for l in lines if l['role']==role]
            require(len(intervals)==12, 'role inventory')
            isolated_channel(audio(read(f'stem-{i+1:03d}.wav'),total), i, intervals)
            checks.append(role+'_channel_and_time_isolation')
        bounded_aux(audio(read('stem-003.wav'),total),0,chapters[0]['end_frame'])
        checks.append('music_scene_isolation')
        require(len(scenes[0]['clips'])==1 and not any(s['clips'] for s in scenes[1:]), 'clip inventory')
        clip = scenes[0]['clips'][0]
        require(clip['source_sha256']==assets['reaction.wav']==calls[0]['pcm_sha256'], 'clip source binding')
        start = clip['start_frame']
        bounded_aux(audio(read('stem-004.wav'),total),start,start+clip['frames'])
        checks.append('reaction_provenance_and_isolation')
    return {'platform':platform,'source':SOURCE,'artifact_sha256':identity,'status':'PASS','checks':checks}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archives',nargs='+',type=Path)
    for path in parser.parse_args().archives:
        print(json.dumps(audit(path),ensure_ascii=False))


if __name__ == '__main__':
    main()
