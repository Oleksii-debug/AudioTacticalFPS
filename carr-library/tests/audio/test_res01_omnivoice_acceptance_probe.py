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
    middle = frames // 2
    chapters = [{'start_frame': 0, 'end_frame': middle, 'sample_rate': 24000},
                {'start_frame': middle, 'end_frame': frames, 'sample_rate': 24000}]
    timeline['chapters'] = chapters
    write_json(folder / 'timeline.json', timeline)
    write_wave(folder / 'stem-001.wav', frames=frames)
    write_wave(folder / 'chapter-000001.wav', frames=middle)
    write_wave(folder / 'chapter-000002.wav', frames=frames-middle)
    (folder / 'chapters.ffmeta').write_text(';FFMETADATA1\n', encoding='utf-8')
    write_json(folder / 'complete.json', {'stem_names': ['stem-001.wav'],
        'stem_labels': {'stem-001.wav': 'Narrator'}, 'chapters': chapters})
    refresh(folder)
    return {'status': 'complete', 'output': str(folder / 'master.mp3'), 'frames': frames}, timeline


def refresh(folder):
    manifest = probe.read_json(folder / 'complete.json')
    manifest['files'] = [{'name': p.name, 'size': p.stat().st_size, 'sha256': probe.sha(p)}
                         for p in sorted(folder.iterdir()) if p.name != 'complete.json']
    write_json(folder / 'complete.json', manifest)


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
    def synthesize_admitted(self, text, output, *, resource_lease, voice, language, **kwargs):
        from carr_library.operations.broker import current_cpu_allowance
        resource_lease.checkpoint()
        assert current_cpu_allowance() == resource_lease.request.cpu_slots == 2
        if kwargs.get('cancelled',lambda:False)(): raise InterruptedError
        Path(output).write_text(text, encoding='utf-8')
        return output


@pytest.mark.parametrize('languages', PAIRS)
def test_registry_is_observer(tmp_path, languages):
    from carr_library.operations import ResourceBroker, ResourceLimits, ResourceRequest, ResourceStateError

    wrapper = probe.CountingRegistry(Registry())
    broker = ResourceBroker(tmp_path/'broker', limits=ResourceLimits(cpu_slots=2))
    v = 'local-abc:voice'
    assert wrapper.segment_limit(v) == 400
    assert wrapper.cache_identity(v, cancelled=None) == (v, {'cancelled':None})
    rejected = tmp_path/'rejected'
    kwargs = {'voice': v, 'language': languages[0]}
    with pytest.raises(ValueError, match='production resource lease'):
        wrapper.synthesize('rejected', rejected, **kwargs)
    with pytest.raises(ValueError, match='Missing production resource lease'):
        wrapper.synthesize_admitted('rejected', rejected, resource_lease=None, **kwargs)
    with broker.reserve(ResourceRequest(cpu_slots=1), operation_id='observer-one-slot') as insufficient:
        with pytest.raises(ValueError, match='both reviewed CPU slots'):
            wrapper.synthesize_admitted('rejected', rejected, resource_lease=insufficient, **kwargs)
    assert not rejected.exists()
    assert wrapper.calls == []

    with broker.reserve(ResourceRequest(cpu_slots=2), operation_id='observer-two-slots') as lease:
        for language in languages:
            text = probe.CASES[language][0]
            dest = tmp_path / (language+'.txt')
            assert wrapper.synthesize_admitted(text, dest, resource_lease=lease,
                                               voice=v, language=language) == dest
            assert dest.read_text(encoding='utf-8') == text
        assert wrapper.calls == [(v, l, probe.CASES[l][0]) for l in languages]
        with pytest.raises(InterruptedError):
            wrapper.synthesize_admitted('cancelled', tmp_path/'failed', resource_lease=lease,
                                        voice=v, language=languages[0], cancelled=lambda: True)
        assert len(wrapper.calls) == 2
        assert not (tmp_path/'failed').exists()
    with pytest.raises(ResourceStateError):
        wrapper.synthesize_admitted('rejected', rejected, resource_lease=lease, **kwargs)
    assert not rejected.exists()
    assert len(wrapper.calls) == 2
    assert broker.snapshot()['leases'] == []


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


@pytest.mark.parametrize('languages', [('uk','en'), ('ja','pl')])
@pytest.mark.parametrize('fault', ['missing-stem', 'wrong-label', 'extra-stem', 'stem-rate',
    'stem-length', 'stem-silent-first', 'stem-silent-second', 'missing-chapter', 'chapter-length',
    'chapter-silence', 'chapter-content', 'partition-gap', 'chapter-mismatch', 'missing-ffmeta'])
def test_rehashed_export_receipt(tmp_path, languages, fault):
    folder = tmp_path / 'render'
    texts = [probe.CASES[l][0] for l in languages]
    result, timeline = make_render(folder, texts, frames=80)
    manifest = probe.read_json(folder / 'complete.json')
    stem = folder / 'stem-001.wav'
    chapter = folder / 'chapter-000001.wav'
    if fault == 'missing-stem': stem.unlink()
    elif fault == 'wrong-label': manifest['stem_labels'][stem.name] = 'Other'
    elif fault == 'extra-stem': write_wave(folder / 'stem-002.wav')
    elif fault == 'stem-rate': write_wave(stem, rate=8000)
    elif fault == 'stem-length': write_wave(stem, frames=79)
    elif fault == 'stem-silent-first': write_wave(stem, silent_line=0)
    elif fault == 'stem-silent-second': write_wave(stem, silent_line=1)
    elif fault == 'missing-chapter': chapter.unlink()
    elif fault == 'chapter-length': write_wave(chapter, frames=39)
    elif fault == 'chapter-content':
        with wave.open(str(chapter), 'wb') as audio:
            audio.setparams((2, 2, 24000, 40, 'NONE', 'not compressed'))
            audio.writeframes(b'\x22' * 160)
    elif fault == 'chapter-silence':
        with wave.open(str(chapter), 'wb') as audio:
            audio.setparams((2, 2, 24000, 40, 'NONE', 'not compressed'))
            audio.writeframes(b'\0' * 160)
    elif fault == 'partition-gap':
        manifest['chapters'][1]['start_frame'] = 41
        timeline['chapters'] = manifest['chapters']
        write_json(folder / 'timeline.json', timeline)
    elif fault == 'chapter-mismatch':
        manifest['chapters'][0]['end_frame'] = 39
    elif fault == 'missing-ffmeta': (folder / 'chapters.ffmeta').unlink()
    write_json(folder / 'complete.json', manifest)
    refresh(folder)
    with pytest.raises(ValueError, match='stem|chapter|Chapter|Chapters'):
        probe.verify_render(result, texts)


@pytest.mark.parametrize('frames', [2, 80, 16385])
@pytest.mark.parametrize('fault', [
    None, 'first-sample', 'last-sample', 'second-chapter', 'swapped-channels', 'swapped-chapters',
])
def test_exact_chapter_master_pcm(tmp_path, frames, fault):
    import struct

    def pcm(path, data):
        with wave.open(str(path), 'wb') as audio:
            audio.setparams((2, 2, 24000, 0, 'NONE', 'not compressed'))
            audio.writeframes(data)

    a = struct.pack('<hh', 101, -202) * frames
    b = struct.pack('<hh', 301, -402) * frames
    pcm(tmp_path/'master.wav', a+b)
    if fault == 'first-sample':
        a = struct.pack('<h', 102) + a[2:]
    if fault == 'last-sample':
        a = a[:-2] + struct.pack('<h', -203)
    if fault == 'second-chapter':
        b = b[:-2] + struct.pack('<h', -403)
    if fault == 'swapped-channels':
        a = struct.pack('<hh', -202, 101) * frames
    if fault == 'swapped-chapters':
        a, b = b, a
    pcm(tmp_path/'chapter-000001.wav', a)
    pcm(tmp_path/'chapter-000002.wav', b)

    def verify():
        with wave.open(str(tmp_path/'master.wav'), 'rb') as master:
            for index in (1, 2):
                probe._verify_export_pcm(tmp_path/f'chapter-{index:06d}.wav', frames,
                                         [(0, frames)], master=master)
            assert master.tell() == frames * 2

    if fault is None:
        verify()
    else:
        with pytest.raises(ValueError, match='Chapter PCM differs'):
            verify()


@pytest.mark.parametrize('fault', [
    None, 'case-alias', 'alternate-stream', 'trailing-dot', 'trailing-space',
    'device', 'duplicate', 'marker', 'boolean-size', 'negative-size',
    'uppercase-hash', 'bad-row', 'missing-on-disk', 'unlisted-on-disk',
    'non-list',
])
def test_portable_completion_inventory(tmp_path, fault):
    (tmp_path / 'complete.json').write_text('{}', encoding='utf-8')
    (tmp_path / 'master.wav').write_bytes(b'PCM')
    (tmp_path / 'master.mp3').write_bytes(b'copy')
    records = [{'name': name, 'size': (tmp_path / name).stat().st_size,
                'sha256': probe.sha(tmp_path / name)}
               for name in ('master.wav', 'master.mp3')]
    aliases = {'case-alias': 'MASTER.WAV', 'alternate-stream': 'master.wav:other',
               'trailing-dot': 'master.wav.', 'trailing-space': 'master.wav ',
               'device': 'NUL.wav', 'duplicate': 'master.wav', 'marker': 'complete.json'}
    if fault in aliases:
        records.append(dict(records[0], name=aliases[fault]))
    elif fault == 'boolean-size':
        records[0]['size'] = True
    elif fault == 'negative-size':
        records[0]['size'] = -1
    elif fault == 'uppercase-hash':
        records[0]['sha256'] = records[0]['sha256'].upper()
    elif fault == 'bad-row':
        records.append('not a file identity')
    elif fault == 'missing-on-disk':
        (tmp_path / 'master.mp3').unlink()
    elif fault == 'unlisted-on-disk':
        (tmp_path / 'unexpected.wav').write_bytes(b'extra')
    elif fault == 'non-list':
        records = {'files': records}
    if fault is None:
        assert probe._completion_names(tmp_path, records) == {'master.wav', 'master.mp3'}
    else:
        with pytest.raises(ValueError):
            probe._completion_names(tmp_path, records)


@pytest.mark.parametrize('when', ['never', 'before', 'during'])
def test_observer_forwards_segment_cancellation(when):
    state = {'stop': when == 'before'}
    calls = []

    def cancelled():
        return state['stop']

    class RegistryWithCancellation:
        def segment_limit(self, voice, *, cancelled):
            calls.append(voice)
            assert cancelled is callback
            if when == 'during':
                state['stop'] = True
                assert cancelled()
            return 400

    callback = cancelled
    wrapper = probe.CountingRegistry(RegistryWithCancellation())
    if when == 'never':
        assert wrapper.segment_limit('local-abc:voice', cancelled=callback) == 400
    else:
        with pytest.raises(InterruptedError, match='cancelled'):
            wrapper.segment_limit('local-abc:voice', cancelled=callback)
    assert calls == ([] if when == 'before' else ['local-abc:voice'])
    assert wrapper.calls == []


@pytest.mark.parametrize('device,installed,required,expected', [
    ('CPU', False, False, 'legacy'),
    ('CPU', True, False, 'cpu'),
    ('CPU', False, True, None),
    ('CPU', True, True, 'cpu'),
    ('Vulkan0', False, False, 'legacy'),
    ('Vulkan0', True, False, 'legacy'),
    ('Vulkan0', False, True, None),
    ('Vulkan0', True, True, None),
])
def test_select_runtime_pack_uses_product_inventory(tmp_path, device, installed, required, expected):
    from carr_library.audio import kx47_omnivoice as omni

    if installed:
        (tmp_path / omni._CPU_NATIVE).mkdir(parents=True)
    if expected is None:
        with pytest.raises(ValueError, match='dedicated.*CPU pack'):
            probe.select_runtime_pack(omni, device, tmp_path, require_cpu_pack=required)
        return
    native, assets = probe.select_runtime_pack(omni, device, tmp_path, require_cpu_pack=required)
    if expected == 'cpu':
        assert native == omni._CPU_NATIVE
        assert assets[native + '/libomnivoice.dll'] == omni._CPU_DLL_SHA256
        assert not any(name.startswith(omni._NATIVE + '/') for name in assets)
    else:
        assert native == omni._NATIVE and assets == omni._ASSETS
    assert omni._runtime_spec(device, runtime_sha=omni.digest(assets)) == (native, assets)


@pytest.mark.parametrize('device', ['CPU', 'Vulkan0'])
@pytest.mark.parametrize('baseline', [False, True])
@pytest.mark.parametrize('optimized', [False, True])
def test_require_avx2_pack_uses_product_selection(tmp_path, device, baseline, optimized):
    from carr_library.audio import kx47_omnivoice as omni

    if baseline:
        (tmp_path / omni._CPU_NATIVE).mkdir(parents=True)
    if optimized:
        (tmp_path / omni._AVX2_NATIVE).mkdir(parents=True)
    if device != 'CPU' or baseline or not optimized:
        with pytest.raises(ValueError, match='dedicated.*CPU pack'):
            probe.select_runtime_pack(omni, device, tmp_path, require_avx2_pack=True)
        return
    native, assets = probe.select_runtime_pack(omni, device, tmp_path, require_avx2_pack=True)
    assert native == omni._AVX2_NATIVE
    assert assets[native + '/libomnivoice.dll'] == omni._AVX2_DLL_SHA256
    assert assets[native + '/capability.exe'] == omni._AVX2_OBSERVER_SHA256
    assert omni._runtime_spec(device, runtime_sha=omni.digest(assets)) == (native, assets)


def test_require_cpu_pack_still_rejects_avx2_only(tmp_path):
    from carr_library.audio import kx47_omnivoice as omni

    (tmp_path / omni._AVX2_NATIVE).mkdir(parents=True)
    with pytest.raises(ValueError, match='dedicated.*CPU pack'):
        probe.select_runtime_pack(omni, 'CPU', tmp_path, require_cpu_pack=True)


def test_require_both_cpu_packs_rejected_before_selection(tmp_path, monkeypatch):
    from carr_library.audio import kx47_omnivoice as omni

    def unexpected(*args, **kwargs):
        pytest.fail('Conflicting pack requirements must not inspect runtime paths.')

    monkeypatch.setattr(omni, '_runtime_spec', unexpected)
    with pytest.raises(ValueError, match='only one'):
        probe.select_runtime_pack(omni, 'CPU', tmp_path, require_cpu_pack=True,
                                  require_avx2_pack=True)


@pytest.mark.parametrize('flags,valid', [
    (['--require-avx2-pack'], True),
    (['--require-avx2-pack', '--require-cpu-pack'], False),
])
def test_require_avx2_pack_cli(tmp_path, monkeypatch, flags, valid):
    import sys

    arguments = ['res01_omnivoice_acceptance.py']
    for name in ('toolkit', 'reference', 'transcript', 'ffmpeg', 'output'):
        arguments += ['--' + name, str(tmp_path / name)]
    arguments += ['--reference-language', 'en', '--device', 'CPU', *flags]
    monkeypatch.setattr(sys, 'argv', arguments)
    seen = []
    monkeypatch.setattr(probe, 'run', seen.append)
    if valid:
        probe.main()
        assert len(seen) == 1 and seen[0].require_avx2_pack and not seen[0].require_cpu_pack
    else:
        with pytest.raises(SystemExit) as exc:
            probe.main()
        assert exc.value.code == 2 and not seen


# Objective per-line metrics from real synthetic PCM, not voice quality scores.
def _diagnostic_pcm(path, samples, rate=24000):
    import struct
    with wave.open(str(path), 'wb') as audio:
        audio.setparams((2, 2, rate, 0, 'NONE', 'not compressed'))
        audio.writeframes(b''.join(struct.pack('<hh', *row) for row in samples))


def test_dialogue_metrics_exact_channels_and_silence(tmp_path):
    import math
    path = tmp_path / 'signal.wav'
    _diagnostic_pcm(path, [(0, 0), (32767, -32768), (0, 0), (-3, 4), (0, 0), (0, 0), (100, 0)])
    with wave.open(str(path), 'rb') as audio:
        first, second = probe.dialogue_pcm_metrics(audio, [(0, 4), (4, 7)], 7)
    assert first['peak_abs_pcm16'] == [32767, 32768]
    assert first['rail_samples'] == [1, 1]
    assert first['rms_pcm16'] == pytest.approx([math.sqrt((32767**2+9)/4), math.sqrt((32768**2+16)/4)])
    assert first['mean_pcm16'] == [8191, -8191]
    assert first['digital_zero_frames'] == 2
    assert first['leading_digital_zero_frames'] == 1
    assert first['trailing_digital_zero_frames'] == 0
    assert second['longest_digital_zero_run_frames'] == 2
    assert second['leading_digital_zero_frames'] == 2
    assert second['peak_abs_pcm16'] == [100, 0]


def test_dialogue_metrics_cross_block_silence_and_trailing(tmp_path):
    path = tmp_path / 'signal.wav'
    _diagnostic_pcm(path, [(1, -1)] + [(0, 0)] * 17000 + [(1, 1)] + [(0, 0)] * 5)
    with wave.open(str(path), 'rb') as audio:
        row, = probe.dialogue_pcm_metrics(audio, [(0, 17007)], 17007)
    assert row['longest_digital_zero_run_frames'] == 17000
    assert row['trailing_digital_zero_frames'] == 5
    assert row['digital_zero_frames'] == 17005


@pytest.mark.parametrize('intervals,frames,rate', [
    ([], 4, 24000), ([(0, 0)], 4, 24000), ([(0, 5)], 4, 24000),
    ([(0, 3), (2, 4)], 4, 24000), ([(True, 4)], 4, 24000),
    ([(0, 4.0)], 4, 24000), ([(0, 4)], 5, 24000), ([(0, 4)], 4, 16000),
])
def test_dialogue_metrics_invalid_geometry(tmp_path, intervals, frames, rate):
    path = tmp_path / 'signal.wav'
    _diagnostic_pcm(path, [(1, 1)] * 4, rate)
    with wave.open(str(path), 'rb') as audio, pytest.raises(ValueError):
        probe.dialogue_pcm_metrics(audio, intervals, frames)


def test_dialogue_metrics_truncated_pcm(tmp_path):
    path = tmp_path / 'signal.wav'
    _diagnostic_pcm(path, [(1, 1)] * 4)
    path.write_bytes(path.read_bytes()[:-2])
    with wave.open(str(path), 'rb') as audio, pytest.raises(ValueError, match='Incomplete'):
        probe.dialogue_pcm_metrics(audio, [(0, 4)], 4)


@pytest.mark.parametrize('fault', [None, 'master.wav', 'stem-001.wav', 'timeline.json'])
def test_dialogue_metrics_bind_exact_completion_bytes(tmp_path, fault):
    folder = tmp_path / 'render'
    result, _ = make_render(folder, ['first', 'second'])
    if fault:
        path = folder / fault
        path.write_bytes(path.read_bytes() + b'x')
        with pytest.raises(ValueError, match='differs from completion receipt'):
            probe.measure_scene_signal(result)
    else:
        metrics = probe.measure_scene_signal(result)
        assert metrics['timeline_sha256'] == probe.sha(folder / 'timeline.json')
        for key, name in (('master', 'master.wav'), ('dry_stem', 'stem-001.wav')):
            assert metrics[key]['sha256'] == probe.sha(folder / name)
            assert [row['frames'] for row in metrics[key]['lines']] == [40, 40]
            assert all(row['peak_abs_pcm16'] == [4369, 4369] for row in metrics[key]['lines'])
