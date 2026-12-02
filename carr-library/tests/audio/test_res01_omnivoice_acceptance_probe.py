import importlib.util
import itertools
import json
from pathlib import Path
import subprocess
import wave

import pytest

spec = importlib.util.spec_from_file_location(
    "res01_omnivoice_acceptance", Path(__file__).resolve().parents[2] / "scripts" / "res01_omnivoice_acceptance.py")
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)


PAIRS = list(itertools.permutations(probe.CASES, 2))


@pytest.mark.parametrize('languages', PAIRS)
@pytest.mark.parametrize('edited', [False, True])
@pytest.mark.parametrize('extended', [False, True])
def test_script_targets(languages, edited, extended):
    a, b = languages
    text = probe.script_for('local-abc:voice', languages, edited=edited, extended=extended)
    rows = text.splitlines()
    assert rows[2] == f'[role Narrator voice=local-abc:voice language={a}]'
    assert rows[3] == 'Narrator: ' + probe.CASES[a][0]
    assert rows[5] == f'[language {b}]'
    assert rows[6] == 'Narrator: ' + probe.CASES[b][int(edited)]
    assert len(rows) == 7 + 2 * int(extended)
    if extended:
        assert rows[7] == f'[language {b}]'
        assert 400 < len(rows[-1].removeprefix('Narrator: ')) < 7000
        assert rows[-1].endswith('40. ' + probe.CASES[b][0])


def write_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')


def write_wave(path, *, frames=80, rate=24000, channels=2, width=2, silent_line=None):
    with wave.open(str(path), 'wb') as audio:
        audio.setparams((channels, width, rate, frames, 'NONE', 'not compressed'))
        data = b''.join((b'\0' if (silent_line == 0 and i < frames//2) or
                         (silent_line == 1 and i >= frames//2) else b'\x11') * (channels * width)
                        for i in range(frames))
        audio.writeframes(data)


def make_render(folder, texts, frames=80):
    folder.mkdir()
    write_wave(folder / 'master.wav', frames=frames)
    (folder / 'master.mp3').write_bytes(b'fake container for verifier unit test only')
    rows = [{'role': 'Narrator', 'text': t, 'start_frame': i * frames//2, 'end_frame': (i+1)*frames//2}
            for i, t in enumerate(texts)]
    timeline = {'sample_rate': 24000, 'lines': rows,
                'scenes': [{'events': [{'kind': 'line', 'sha256': 'a'*64}, {'kind': 'line', 'sha256': 'b'*64}]}]}
    write_json(folder / 'timeline.json', timeline)
    from carr_library.audio.production import _srt_document
    (folder / 'subtitles.srt').write_text(_srt_document(rows, 24000), encoding='utf-8')
    refresh(folder)
    return {'status': 'complete', 'output': str(folder / 'master.mp3'), 'frames': frames}, timeline


def refresh(folder):
    names = ['master.wav', 'master.mp3', 'timeline.json', 'subtitles.srt']
    write_json(folder / 'complete.json', {'files': [{'name': name, 'size': (folder/name).stat().st_size,
                'sha256': probe.sha(folder/name)} for name in names]})


@pytest.mark.parametrize('languages', PAIRS)
@pytest.mark.parametrize('frames', [2, 80, 4096])
def test_complete_receipt(tmp_path, languages, frames):
    texts = [probe.CASES[lang][0] for lang in languages]
    result, _ = make_render(tmp_path/'render', texts, frames)
    assert probe.verify_render(result, texts) == ['a'*64, 'b'*64]


@pytest.mark.parametrize('languages', PAIRS)
@pytest.mark.parametrize('fault', ['missing','bytes','hash','size','duplicate','path','text','rate','start','end',
                                    'overlap','event','srt','silent-first','silent-second','truncated','channels','width'])
def test_reject_untrustworthy_receipt(tmp_path, languages, fault):
    texts = [probe.CASES[lang][0] for lang in languages]
    folder = tmp_path/'render'
    result, timeline = make_render(folder, texts)
    if fault == 'missing':
        (folder/'master.mp3').unlink()
    elif fault == 'bytes':
        p = folder/'master.mp3'; p.write_bytes(b'X' * p.stat().st_size)
    elif fault in ('hash','size','duplicate','path'):
        manifest = probe.read_json(folder/'complete.json')
        if fault == 'hash': manifest['files'][0]['sha256'] = 'f'*64
        if fault == 'size': manifest['files'][0]['size'] += 1
        if fault == 'duplicate': manifest['files'].append(manifest['files'][0])
        if fault == 'path': manifest['files'][0]['name'] = '../master.wav'
        write_json(folder/'complete.json', manifest)
    elif fault in ('text','rate','start','end','overlap','event'):
        if fault == 'text': timeline['lines'][0]['text'] += '!'
        if fault == 'rate': timeline['sample_rate'] = 8000
        if fault == 'start': timeline['lines'][0]['start_frame'] = -1
        if fault == 'end': timeline['lines'][1]['end_frame'] = 81
        if fault == 'overlap': timeline['lines'][1]['start_frame'] = 39
        if fault == 'event': timeline['scenes'][0]['events'][0]['sha256'] = 'invalid'
        write_json(folder/'timeline.json', timeline); refresh(folder)
    elif fault == 'srt':
        (folder/'subtitles.srt').write_text('incorrect',encoding='utf-8'); refresh(folder)
    else:
        p = folder/'master.wav'
        if fault == 'silent-first': write_wave(p, silent_line=0)
        if fault == 'silent-second': write_wave(p, silent_line=1)
        if fault == 'truncated': p.write_bytes(p.read_bytes()[:-2])
        if fault == 'channels': write_wave(p, channels=1)
        if fault == 'width': write_wave(p, width=1)
        refresh(folder)
    with pytest.raises(ValueError):
        probe.verify_render(result, texts)


class Registry:
    def cache_identity(self, voice, **kwargs): return voice, kwargs
    def segment_limit(self, voice): return 400
    def synthesize(self, text, output, *, voice, language, **kwargs):
        if kwargs.get('cancelled',lambda:False)(): raise InterruptedError
        Path(output).write_text(text, encoding='utf-8')
        return output


@pytest.mark.parametrize('languages', PAIRS)
def test_registry_is_observer(tmp_path, languages):
    wrapper = probe.CountingRegistry(Registry())
    v = 'local-abc:voice'
    assert wrapper.segment_limit(v) == 400
    assert wrapper.cache_identity(v, cancelled=None) == (v, {'cancelled':None})
    for language in languages:
        text = probe.CASES[language][0]
        dest = tmp_path / (language+'.txt')
        assert wrapper.synthesize(text, dest, voice=v, language=language) == dest
        assert dest.read_text(encoding='utf-8') == text
    assert wrapper.calls == [(v, l, probe.CASES[l][0]) for l in languages]
    with pytest.raises(InterruptedError):
        wrapper.synthesize('cancelled',tmp_path/'failed',voice=v,language=languages[0],cancelled=lambda:True)
    assert len(wrapper.calls) == 2
    assert not (tmp_path/'failed').exists()


def test_clean_source_is_real_git(tmp_path):
    def git(*args):
        return subprocess.check_output(['git','-C',str(tmp_path),*args],text=True).strip()
    git('init','-q')
    p = tmp_path/'tracked'; p.write_text('a')
    git('add','tracked')
    git('-c','user.name=Test','-c','user.email=test@example.invalid','commit','-qm','test')
    assert probe.clean_source(tmp_path) == git('rev-parse','HEAD')
    p.write_text('b')
    with pytest.raises(ValueError,match='dirty'):
        probe.clean_source(tmp_path)


@pytest.mark.parametrize('languages', PAIRS)
@pytest.mark.parametrize('edited', [False, True])
@pytest.mark.parametrize('extended', [False, True])
def test_actual_parser_and_segmentation(languages, edited, extended):
    from carr_library.audio.production import parse_script, speech_segments
    from carr_library.audio.models import Line
    a, b = languages
    voice = 'local-abc:voice'
    script = probe.script_for(voice, languages, edited=edited, extended=extended)
    plan = parse_script(script)
    roles = {role.name: role for role in plan.roles}
    lines = [event for scene in plan.scenes for event in scene.events if isinstance(event, Line)]
    assert len(plan.scenes) == 2
    assert len(lines) == 2 + int(extended)
    assert all(roles[line.role].voice == voice for line in lines)
    assert [line.language or roles[line.role].language for line in lines] == [a, b] + ([b] if extended else [])
    assert lines[0].text == probe.CASES[a][0]
    assert lines[1].text == probe.CASES[b][int(edited)]
    if extended:
        pieces = speech_segments(lines[-1].text, 400)
        assert len(pieces) >= 2
        assert all(0 < len(piece) <= 400 for piece in pieces)
        assert ''.join(pieces) == lines[-1].text
        assert len(set(pieces)) == len(pieces)
        assert lines[1].text not in pieces


def prepared_fixture(tmp_path):
    files = {'sample.wav': '1' * 64, 'sample.txt': '2' * 64}
    settings = {'toolkit_root': str(tmp_path / 'toolkit'), 'owner_authorized': True,
                'device': 'CPU', 'languages': ['ja', 'pl'], 'interpreter_sha256': '3' * 64,
                'runtime': '4' * 64}
    return files, settings


@pytest.mark.parametrize('formatting', ['compact', 'pretty', 'crlf'])
def test_prepared_manifest_binds_exact_reviewed_bytes(tmp_path, formatting):
    import hashlib
    files, settings = prepared_fixture(tmp_path)
    manifest = {'engine': 'kx47-omnivoice', 'personal_noncommercial': True,
                'files': files, 'settings': settings}
    raw = json.dumps(manifest, indent=None if formatting == 'compact' else 2).encode()
    if formatting == 'crlf':
        raw = raw.replace(b'\n', b'\r\n')
    path = tmp_path / 'manifest.json'
    path.write_bytes(raw)
    assert probe.prepared_manifest_sha(path, engine='kx47-omnivoice', files=files,
        settings=settings) == hashlib.sha256(raw).hexdigest()


@pytest.mark.parametrize('field', ['engine', 'personal_noncommercial', 'sample.wav', 'sample.txt',
    'toolkit_root', 'owner_authorized', 'device', 'languages', 'interpreter_sha256', 'runtime',
    'extra_file', 'extra_setting', 'missing_file', 'missing_setting'])
def test_prepared_manifest_rejects_replaced_profile(tmp_path, field):
    files, settings = prepared_fixture(tmp_path)
    manifest = {'engine': 'kx47-omnivoice', 'personal_noncommercial': True,
                'files': dict(files), 'settings': dict(settings)}
    if field in ('engine', 'personal_noncommercial'):
        manifest[field] = None
    elif field in files:
        manifest['files'][field] = 'f' * 64
    elif field in settings:
        manifest['settings'][field] = None
    elif field == 'extra_file':
        manifest['files']['other.wav'] = 'f' * 64
    elif field == 'extra_setting':
        manifest['settings']['unreviewed'] = True
    elif field == 'missing_file':
        del manifest['files']['sample.wav']
    else:
        del manifest['settings']['device']
    path = tmp_path / 'manifest.json'
    write_json(path, manifest)
    with pytest.raises(ValueError, match='differs'):
        probe.prepared_manifest_sha(path, engine='kx47-omnivoice', files=files, settings=settings)


@pytest.mark.parametrize('raw', [b'', b' ' * 65537, b'[]', b'null', b'{'],
                         ids=['empty', 'oversized-whitespace', 'array', 'null', 'truncated-object'])
def test_prepared_manifest_rejects_malformed_input(tmp_path, raw):
    files, settings = prepared_fixture(tmp_path)
    path = tmp_path / 'manifest.json'
    path.write_bytes(raw)
    with pytest.raises(ValueError):
        probe.prepared_manifest_sha(path, engine='kx47-omnivoice', files=files, settings=settings)


@pytest.mark.parametrize('languages', [('uk', 'en'), ('ja', 'pl')])
@pytest.mark.parametrize('fault', [
    'swapped-text', 'wrong-role', 'duplicate-index', 'shift-time',
    'extra-text', 'missing-index', 'swapped-cues', 'timeline-role',
    'boolean-frame',
])
def test_exact_subtitle_receipt_rejects_rehashed_corruption(tmp_path, languages, fault):
    texts = [probe.CASES[lang][0] for lang in languages]
    folder = tmp_path / 'render'
    result, timeline = make_render(folder, texts, frames=4096)
    path = folder / 'subtitles.srt'
    rows = path.read_text(encoding='utf-8').split('\n')
    if fault == 'swapped-text':
        rows[2], rows[6] = rows[6], rows[2]
    elif fault == 'wrong-role':
        rows[2] = rows[2].replace('Narrator:', 'Other:', 1)
    elif fault == 'duplicate-index':
        rows[4] = rows[0]
    elif fault == 'shift-time':
        rows[1] = '00:01:00,000 --> 00:01:01,000'
    elif fault == 'extra-text':
        rows[2] += ' extra'
    elif fault == 'missing-index':
        rows[0] = ''
    elif fault == 'swapped-cues':
        rows = rows[4:7] + [''] + rows[:3] + ['']
    elif fault == 'timeline-role':
        timeline['lines'][0]['role'] = 'Other'
        rows[2] = rows[2].replace('Narrator:', 'Other:', 1)
        write_json(folder / 'timeline.json', timeline)
    elif fault == 'boolean-frame':
        timeline['lines'][0]['start_frame'] = False
        write_json(folder / 'timeline.json', timeline)
    path.write_text('\n'.join(rows), encoding='utf-8')
    refresh(folder)
    with pytest.raises(ValueError, match='subtitle'):
        probe.verify_render(result, texts)


@pytest.mark.parametrize('languages', [('uk', 'en'), ('ja', 'pl')])
def test_exact_subtitle_receipt_accepts_windows_newlines(tmp_path, languages):
    texts = [probe.CASES[lang][0] for lang in languages]
    folder = tmp_path / 'render'
    result, _ = make_render(folder, texts, frames=4096)
    path = folder / 'subtitles.srt'
    path.write_bytes(path.read_text(encoding='utf-8').replace('\n', '\r\n').encode('utf-8'))
    refresh(folder)
    assert probe.verify_render(result, texts) == ['a'*64, 'b'*64]
