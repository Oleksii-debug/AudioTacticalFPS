"""Prepare accessible listening inputs from a verified public RES-03 episode.

This produces excerpts, not a listening verdict. It never extracts input paths,
installs an app or invokes a speech engine. Use only public authored fixtures.
"""
import argparse
import csv
from contextlib import contextmanager
import hashlib
from fractions import Fraction
import io
import json
import os
from pathlib import Path
import tempfile
import wave
import zipfile

from res03_stem_receipt import require_pcm_support


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read_pcm(data, rate, frames):
    with wave.open(io.BytesIO(data), 'rb') as w:
        require((w.getframerate(), w.getnchannels(), w.getsampwidth(), w.getnframes())
                == (rate, 2, 2, frames), 'PCM geometry')
        pcm = w.readframes(frames)
    require(len(pcm) == frames * 4, 'PCM length')
    return pcm


def excerpt(pcm, start, end, rate):
    require(type(start) is int and type(end) is int and 0 <= start < end <= len(pcm)//4,
            'invalid excerpt interval')
    raw = pcm[start*4:end*4]
    require(any(raw), 'silent excerpt')
    stream = io.BytesIO()
    with wave.open(stream, 'wb') as w:
        w.setparams((2, 2, rate, 0, 'NONE', 'not compressed'))
        w.writeframes(raw)
    data = stream.getvalue()
    require(read_pcm(data, rate, end-start) == raw, 'excerpt roundtrip')
    return data


def unique_json(data):
    def unique_pairs(pairs):
        result = {}
        for key, value in pairs:
            require(key not in result, 'duplicate JSON key: ' + key)
            result[key] = value
        return result
    return json.loads(data, object_pairs_hook=unique_pairs)


@contextmanager
def verified_archive(source, expected_sha):
    # Parse only the exact bytes that passed the archive digest check.
    # A private temporary snapshot also prevents in-place source mutation.
    with tempfile.TemporaryFile() as snapshot:
        digest = hashlib.sha256()
        with source.open('rb') as f:
            while chunk := f.read(1024 * 1024):
                digest.update(chunk)
                snapshot.write(chunk)
        archive_sha = digest.hexdigest()
        require(archive_sha == expected_sha, 'archive identity')
        snapshot.seek(0)
        with zipfile.ZipFile(snapshot) as z:
            yield z, archive_sha


def subtitle_clock(ms):
    hours, ms = divmod(ms, 3600000)
    minutes, ms = divmod(ms, 60000)
    seconds, ms = divmod(ms, 1000)
    return f'{hours:02}:{minutes:02}:{seconds:02},{ms:03}'


def expected_subtitles(rows, rate):
    # Independent verifier of the measured frame-to-SRT display contract.
    # Fraction retains exact ties-to-even without floating-point drift.
    result = []
    for row in rows:
        start, end = (Fraction(row[key] * 1000, rate)
                      for key in ('start_frame', 'end_frame'))
        a, b = round(start), round(end)
        if a == b:
            a, b = start.numerator // start.denominator, -(-end.numerator // end.denominator)
        payload = ' '.join((row['role'] + ': ' + row['text']).splitlines())
        result.extend([str(row['index']), f'{subtitle_clock(a)} --> {subtitle_clock(b)}', payload, ''])
    return '\n'.join(result).encode('utf-8')


def build(source, destination, expected_sha, expected_commit):
    source, destination = Path(source), Path(destination)
    outputs = {}
    with verified_archive(source, expected_sha) as (z, archive_sha):
        names = z.namelist()
        require(len(names) == len(set(names)), 'duplicate archive member')
        report_names = [n for n in ('result.json', 'piper-result.json') if n in names]
        require(len(report_names) == 1, 'unique run report')
        report = unique_json(z.read(report_names[0]))
        require(report['status'] == 'PASS' and report['source_commit'] == expected_commit,
                'source/run identity')
        # Private clone reports may have the same valid delivery geometry.
        # Reject them before reading any delivery member or creating an output.
        require(report.get('engine_route') == 'public_piper'
                and report.get('private_artifacts') is False
                and report.get('voice_cloning') == 'NOT_RUN'
                and 'private_manifest_sha256' not in report, 'public Piper provenance')
        require(z.testzip() is None, 'archive CRC')
        def read(name):
            require(name in report['delivery_sha256'], 'unlisted delivery file')
            data = z.read('delivery/' + name)
            require(sha(data) == report['delivery_sha256'][name], 'delivery digest: ' + name)
            return data
        receipt = unique_json(read('complete.json'))
        records = receipt['files']
        require(type(records) is list and all(type(item) is dict and type(item.get('name')) is str
                for item in records), 'publication file inventory')
        by_name = {item['name']: item for item in records}
        require(len(by_name) == len(records), 'duplicate publication file')

        def published(name):
            data = read(name)
            item = by_name.get(name, {})
            require(item.get('sha256') == sha(data) and type(item.get('size')) is int
                    and item['size'] == len(data), 'publication file identity: ' + name)
            return data
        require(receipt['status'] == 'complete', 'publication status')
        timeline = unique_json(published('timeline.json'))
        require(receipt['source_sha256'] == timeline['source_sha256'] == sha(read('reading-copy.txt')),
                'reading source identity')
        require(receipt['chapters'] == timeline['chapters'], 'publication chapter identity')
        require(type(receipt['stem_names']) is list and len(receipt['stem_names']) == len(receipt['stem_labels'])
                and set(receipt['stem_names']) == set(receipt['stem_labels']), 'publication stem inventory')
        rate, frames = receipt['sample_rate'], receipt['frames']
        require(rate == timeline['sample_rate'] == report['sample_rate'] == 24000
                and frames == report['frames'], 'report geometry')
        master = read_pcm(published('master.wav'), rate, frames)
        roles = {}
        stem_hashes = {}
        for name, label in receipt['stem_labels'].items():
            if label.endswith(' (pre-master)'):
                role = label.removesuffix(' (pre-master)')
                require(role not in roles, 'duplicate stem label')
                roles[role] = read_pcm(published(name), rate, frames)
                stem_hashes[role] = report['delivery_sha256'][name]
        chapters = timeline['chapters']
        scenes = {s['scene_id']: s for s in timeline['scenes']}
        require(len(scenes) == len(chapters) == len(timeline['scenes']) == report['chapters']
                and {c['id'] for c in chapters} == set(scenes),
                'chapter/scene identity')
        events = {}
        reaction = []
        previous = 0
        for number, chapter in enumerate(chapters, 1):
            base, end = chapter['start_frame'], chapter['end_frame']
            require(previous == base < end <= frames, 'chapter geometry')
            previous = end
            chapter_pcm = read_pcm(published(f'chapter-{number:06d}.wav'), rate, end-base)
            require(chapter_pcm == master[base*4:end*4], 'chapter PCM identity')
            scene = scenes[chapter['id']]
            for e in scene['events']:
                if e['kind'] != 'line':
                    continue
                require(e['event_id'] not in events, 'duplicate event ID')
                start = base + e['start_frame']
                stop = start + e['frames']
                require(base <= start < stop <= end, 'event outside chapter')
                events[e['event_id']] = (number, chapter['title'], start, stop, e['delivery']['profile'])
            for clip in scene['clips']:
                if clip['clip_id'] == 'reaction':
                    require(clip.get('track') == 'sfx', 'reaction track identity')
                    start = base + clip['start_frame']
                    stop = start + clip['frames']
                    require(base <= start < stop <= end, 'reaction outside chapter')
                    reaction.append((start, stop))
        require(previous == frames and len(reaction) == 1, 'chapter coverage or reaction identity')
        rows = []
        seen = set()
        previous = 0
        for index, line in enumerate(timeline['lines'], 1):
            event_id = line['event_id']
            require(event_id not in seen and event_id in events, 'line/event identity')
            seen.add(event_id)
            chapter, title, start, stop, profile = events[event_id]
            require((start, stop) == (line['start_frame'], line['end_frame'])
                    and previous <= start < stop, 'line geometry/order')
            previous = stop
            role = line['role']
            require(role in ('Lada', 'Mykyta') and role in roles, 'dialogue role')
            require(profile in ('question', 'statement', 'dry', 'exclamation', 'ironic'),
                    'delivery profile')
            prefix = f'{index:03d}-{role}-{profile}'
            mixed, isolated = 'master/' + prefix + '.wav', 'isolated/' + prefix + '.wav'
            outputs[mixed] = excerpt(master, start, stop, rate)
            outputs[isolated] = excerpt(roles[role], start, stop, rate)
            rows.append(dict(index=index, chapter=chapter, chapter_title=title, role=role,
                             profile=profile, text=line['text'], event_id=event_id,
                             start_frame=start, end_frame=stop, master=mixed, isolated=isolated))
        require(seen == set(events) and len(rows) == report['lines'], 'line coverage')
        require(published('subtitles.srt') == expected_subtitles(rows, rate), 'subtitle text/timing identity')
        # Excerpts alone cannot prove isolation: reject signal elsewhere in a
        # role/SFX stem using the same routing oracle as the episode harness.
        expected = {role: [(row['start_frame'], row['end_frame']) for row in rows
                           if row['role'] == role] for role in ('Lada', 'Mykyta')}
        expected['Clip track: sfx'] = reaction
        for role, intervals in expected.items():
            try:
                require_pcm_support(roles[role], frames, intervals)
            except AssertionError as exc:
                raise ValueError(f'stem routing: {role}: {exc}') from exc
        outputs['reaction.wav'] = excerpt(roles['Clip track: sfx'], *reaction[0], rate)
        index_lines = ['Слухове приймання — NOT_RUN. Не є оцінкою якості.',
                       'master: фрагмент фінального міксу; isolated: доріжка ролі до майстер-обробки.',
                       'reaction.wav: окремий кліп реакції.', '']
        for row in rows:
            index_lines.extend([f"{row['index']:03d}. Глава {row['chapter']}: {row['chapter_title']}",
                                f"{row['role']} — {row['profile']}: {row['text']}",
                                row['master'], row['isolated'], ''])
        outputs['index-uk.txt'] = '\n'.join(index_lines).encode('utf-8-sig')
        review = io.StringIO(newline='')
        writer = csv.writer(review)
        writer.writerow(['index', 'words', 'stress', 'delivery', 'voice_consistency', 'notes'])
        writer.writerows([row['index'], 'NOT_RUN', 'NOT_RUN', 'NOT_RUN', 'NOT_RUN', ''] for row in rows)
        outputs['listening-review.csv'] = review.getvalue().encode('utf-8-sig')
        manifest = dict(source_commit=expected_commit, archive_sha256=archive_sha, rate=rate,
                        master_sha256=report['delivery_sha256']['master.wav'],
                        timeline_sha256=report['delivery_sha256']['timeline.json'],
                        stem_sha256=stem_hashes,
                        status='INPUTS_VERIFIED', human_listening='NOT_RUN', NVDA='NOT_RUN',
                        lines=rows, reaction_frames=reaction[0],
                        files={name: sha(data) for name, data in sorted(outputs.items())})
        outputs['manifest.json'] = (json.dumps(manifest, ensure_ascii=False, indent=2)+'\n').encode()
    # Stage and verify beside the destination, then publish without overwriting
    # any concurrent writer. Hard-link publication is atomic on supporting
    # filesystems; on unsupported filesystems fail closed rather than expose
    # a partially written or unverified archive.
    with tempfile.TemporaryDirectory(prefix='.res03-pack-', dir=destination.parent) as temp:
        staged = Path(temp) / 'verified.zip'
        with zipfile.ZipFile(staged, 'x', compression=zipfile.ZIP_DEFLATED) as out:
            for name, data in sorted(outputs.items()):
                out.writestr(name, data)
        with zipfile.ZipFile(staged) as out:
            require(out.testzip() is None and set(out.namelist()) == set(outputs), 'output inventory')
            require(all(sha(out.read(name)) == sha(data) for name, data in outputs.items()), 'output digest')
        os.link(staged, destination)
    return {'lines': len(rows), 'audio_files': 2*len(rows)+1, 'status': 'INPUTS_VERIFIED'}


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('source')
    p.add_argument('destination')
    p.add_argument('--archive-sha', required=True)
    p.add_argument('--commit', required=True)
    a = p.parse_args()
    print(json.dumps(build(a.source, a.destination, a.archive_sha, a.commit)))
