from copy import deepcopy
from pathlib import Path
import sys
import wave

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
from res06_creative_handoff import ASSET
from res06_staged_render import (approved_binding, file_hash, synthetic_clip,
                                 validate_bound_scene, verify_render)
from test_res06_creative_handoff import UK, EN, fixture


def test_fixture_pcm(tmp_path):
    first, second = tmp_path / 'a.wav', tmp_path / 'b.wav'
    assert synthetic_clip(first) == synthetic_clip(second) == file_hash(first)
    with wave.open(str(first), 'rb') as stream:
        assert (stream.getnchannels(), stream.getsampwidth(), stream.getframerate(), stream.getnframes()) == (1, 2, 24000, 9600)
        assert any(stream.readframes(9600))
    with pytest.raises(FileExistsError):
        synthetic_clip(first)


def test_binding_preserves_other_text():
    script = f'Guide: Початок?\r\n[clip "{ASSET}" duration=0.2]\r\nGuest: End.\n'
    key = 'a' * 64
    assert approved_binding(script, key + '.wav', key) == script.replace(ASSET, key + '.wav')


@pytest.mark.parametrize('script,name,key', [
    ('missing', 'a'*64+'.wav', 'a'*64), (ASSET*2, 'a'*64+'.wav', 'a'*64),
    (ASSET, '../'+'a'*64+'.wav', 'a'*64), (ASSET, 'x.wav', 'x'),
    (ASSET, 'g'*64+'.wav', 'g'*64), (ASSET, 'b'*64+'.wav', 'a'*64),
])
def test_reject_binding(script, name, key):
    with pytest.raises(ValueError):
        approved_binding(script, name, key)


def bound():
    data = fixture()
    name = 'a'*64+'.wav'
    data['scenes'][0]['clips'][0]['asset'] = name
    return data, name


def test_bound_oracle_does_not_mutate():
    data, name = bound()
    before = deepcopy(data)
    validate_bound_scene(data, UK, EN, name, ('Що сховано в оранжереї?', 'A rare orchid survived.'))
    assert data == before


@pytest.mark.parametrize('change', ['asset', 'duration', 'dialogue', 'clip_count'])
def test_bound_oracle_rejects_changes(change):
    data, name = bound()
    scene = data['scenes'][0]
    if change == 'asset':
        scene['clips'][0]['asset'] = ASSET
    elif change == 'duration':
        scene['clips'][0]['duration'] = 0.3
    elif change == 'dialogue':
        scene['events'][2]['text'] = 'Different answer.'
    else:
        scene['clips'].append(deepcopy(scene['clips'][0]))
    with pytest.raises(ValueError):
        validate_bound_scene(data, UK, EN, name, ('Що сховано в оранжереї?', 'A rare orchid survived.'))


def receipt(tmp_path):
    names = ['master.wav', *[f'stem-{i:03d}.wav' for i in range(1, 5)], 'timeline.json', 'subtitles.srt']
    records = []
    for name in names:
        path = tmp_path / name
        if name.endswith('.wav'):
            _rewrite_pcm(path)
        else:
            path.write_bytes(b'fixture')
        records.append(dict(name=name, size=path.stat().st_size, sha256=file_hash(path)))
    return dict(status='complete', source_sha256='source', plan_sha256='plan', sample_rate=24000,
                output=str(tmp_path / names[0]), frames=9600, stem_names=names[1:5],
                stem_labels=dict(zip(names[1:5], ('Guide', 'Guest', 'Music (dry)', 'Clip track: ambience'))),
                files=records, measurements={'clipped': False})


def test_verified_receipt(tmp_path):
    result = receipt(tmp_path)
    assert len(verify_render(result, 'source', 'plan')) == 5


@pytest.mark.parametrize('change', ['hash', 'size', 'missing', 'duplicate', 'rate', 'frames', 'labels', 'clipped', 'plan', 'source'])
def test_reject_receipt(tmp_path, change):
    result = receipt(tmp_path)
    if change == 'hash':
        result['files'][0]['sha256'] = 'wrong'
    elif change == 'size':
        result['files'][0]['size'] = 1
    elif change == 'missing':
        (tmp_path / 'subtitles.srt').unlink()
    elif change == 'duplicate':
        result['files'].append(result['files'][0])
    elif change == 'rate':
        result['sample_rate'] = 48000
    elif change == 'frames':
        result['frames'] = 8000
    elif change == 'labels':
        result['stem_labels']['stem-001.wav'] = 'Wrong role'
    elif change == 'clipped':
        result['measurements']['clipped'] = True
    elif change == 'plan':
        result['plan_sha256'] = 'wrong'
    else:
        result['source_sha256'] = 'wrong'
    with pytest.raises(ValueError):
        verify_render(result, 'source', 'plan')


@pytest.mark.parametrize('change', ['duplicate_stem', 'master_as_stem', 'unrelated_label_keys',
                                    'nonwave_stem', 'nonwave_stem_with_matching_label',
                                    'missing_label', 'extra_label', 'wrong_label_container'])
def test_reject_inconsistent_stem_identity(tmp_path, change):
    result = receipt(tmp_path)
    names = result['stem_names']
    labels = result['stem_labels']
    if change == 'duplicate_stem':
        names[-1] = names[0]
    elif change == 'master_as_stem':
        labels['master.wav'] = labels.pop(names[-1])
        names[-1] = 'master.wav'
    elif change == 'unrelated_label_keys':
        result['stem_labels'] = {f'unrelated-{i}.wav': value
                                 for i, value in enumerate(labels.values())}
    elif change in ('nonwave_stem', 'nonwave_stem_with_matching_label'):
        if change == 'nonwave_stem_with_matching_label':
            labels['timeline.json'] = labels.pop(names[-1])
        names[-1] = 'timeline.json'
    elif change == 'missing_label':
        labels.pop(names[-1])
    elif change == 'extra_label':
        labels['extra.wav'] = 'Guest'
    else:
        result['stem_labels'] = list(labels.values())
    with pytest.raises(ValueError):
        verify_render(result, 'source', 'plan')


def _rewrite_pcm(path, *, channels=2, width=2, sample=1000, truncated=False):
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((channels, width, 24000, 0, 'NONE', 'not compressed'))
        stream.writeframes(int(sample).to_bytes(width, 'little', signed=True) * channels * 9600)
    if truncated:
        with path.open('r+b') as handle:
            handle.truncate(path.stat().st_size - 4)


def _refresh_record(result, path):
    record = next(record for record in result['files'] if record['name'] == path.name)
    record.update(size=path.stat().st_size, sha256=file_hash(path))


@pytest.mark.parametrize('name,change', [
    ('master.wav', 'mono'), ('stem-001.wav', 'mono'),
    ('master.wav', 'width'), ('stem-002.wav', 'width'),
    ('master.wav', 'truncated'), ('stem-003.wav', 'truncated'),
    ('master.wav', 'silent'), ('stem-004.wav', 'silent'),
    ('master.wav', 'positive_clip'), ('master.wav', 'negative_clip'),
])
def test_reject_invalid_pcm_even_with_matching_hash(tmp_path, name, change):
    result = receipt(tmp_path)
    # All other files genuinely satisfy the stereo signed-16-bit contract.
    for wav in tmp_path.glob('*.wav'):
        _rewrite_pcm(wav)
        _refresh_record(result, wav)
    path = tmp_path / name
    _rewrite_pcm(path, channels=1 if change == 'mono' else 2,
                 width=3 if change == 'width' else 2,
                 sample={'silent': 0, 'positive_clip': 32767, 'negative_clip': -32768}.get(change, 1000),
                 truncated=change == 'truncated')
    _refresh_record(result, path)
    with pytest.raises(ValueError):
        verify_render(result, 'source', 'plan')


def _timeline_fixture(tmp_path):
    import json
    data, name = bound()
    scene = data['scenes'][0]
    scene.update(id='scene', title='Greenhouse')
    for index, event in enumerate(scene['events']):
        event['id'] = f'event-{index}'
    scene['clips'][0]['id'] = 'clip'
    pauses = {'event-0': 3840, 'event-2': 0}
    lines = [dict(event_id='event-0', role='Guide', text=scene['events'][0]['text'], start_frame=0, end_frame=12000),
             dict(event_id='event-2', role='Guest', text=scene['events'][2]['text'], start_frame=21840, end_frame=33840)]
    chapter = dict(id='scene', title='Greenhouse', start_frame=0, end_frame=33840, sample_rate=24000)
    timeline = dict(source_sha256='source', sample_rate=24000, chapters=[chapter.copy()], lines=lines,
        scenes=[dict(scene_id='scene', events=[
            dict(event_id='event-0', kind='line', start_frame=0, frames=12000,
                 delivery=scene['events'][0]['delivery'], pause_after_frames=3840),
            dict(event_id='event-1', kind='pause', start_frame=15840, frames=6000),
            dict(event_id='event-2', kind='line', start_frame=21840, frames=12000,
                 delivery=scene['events'][2]['delivery'], pause_after_frames=0)],
            clips=[dict(clip_id='clip', asset=name, track='ambience', source_sha256='a'*64,
                        start_frame=0, frames=4800, source_rate=24000, source_frames=9600,
                        source_start=0, source_end=4800, fade_in=0, fade_out=0)])])
    result = dict(output=str(tmp_path / 'master.wav'), source_sha256='source', sample_rate=24000,
                  frames=33840, chapters=[chapter])
    srt = ('1\n00:00:00,000 --> 00:00:00,500\nGuide: ' + lines[0]['text'] + '\n\n'
           '2\n00:00:00,910 --> 00:00:01,410\nGuest: ' + lines[1]['text'] + '\n')
    (tmp_path / 'subtitles.srt').write_bytes(srt.encode('utf-8'))
    (tmp_path / 'timeline.json').write_text(json.dumps(timeline), encoding='utf-8')
    return result, scene, pauses, timeline, srt


@pytest.mark.parametrize('variant', ['exact', 'wrong-source', 'wrong-text', 'wrong-role', 'wrong-cue-id',
    'reordered-cues', 'bool-frame', 'wrong-pause', 'wrong-delivery', 'wrong-delivery-pause',
    'wrong-clip-hash', 'wrong-clip-window', 'wrong-chapter', 'wrong-srt', 'broken-json', 'extra-cue'])
def test_creative_timeline_checks_reviewed_source_not_only_hashes(tmp_path, variant):
    import json
    from res06_staged_render import verify_staged_timeline

    result, scene, pauses, timeline, srt = _timeline_fixture(tmp_path)
    if variant == 'wrong-source':
        timeline['source_sha256'] = 'other'
    elif variant == 'wrong-text':
        timeline['lines'][0]['text'] = 'Other question?'
    elif variant == 'wrong-role':
        timeline['lines'][0]['role'] = 'Guest'
    elif variant == 'wrong-cue-id':
        timeline['lines'][0]['event_id'] = 'event-2'
    elif variant == 'reordered-cues':
        timeline['lines'].reverse()
    elif variant == 'bool-frame':
        timeline['lines'][0]['start_frame'] = False
    elif variant == 'wrong-pause':
        timeline['scenes'][0]['events'][1]['frames'] = 1
    elif variant == 'wrong-delivery':
        timeline['scenes'][0]['events'][0]['delivery'] = {'profile': 'dry'}
    elif variant == 'wrong-delivery-pause':
        timeline['scenes'][0]['events'][0]['pause_after_frames'] = 0
    elif variant == 'wrong-clip-hash':
        timeline['scenes'][0]['clips'][0]['source_sha256'] = 'b'*64
    elif variant == 'wrong-clip-window':
        timeline['scenes'][0]['clips'][0]['source_end'] = 4799
    elif variant == 'wrong-chapter':
        timeline['chapters'][0]['end_frame'] = 123
    elif variant == 'wrong-srt':
        (tmp_path / 'subtitles.srt').write_bytes(b'Not the measured subtitles')
    elif variant == 'extra-cue':
        timeline['lines'].append(timeline['lines'][0].copy())
    (tmp_path / 'timeline.json').write_text('{' if variant == 'broken-json' else json.dumps(timeline),
                                           encoding='utf-8')
    before = deepcopy(scene)
    # The application path supplies its existing _srt_document formatter.
    # The isolated fixture uses a fixed, independently authored reference.
    render_subtitles = lambda lines, rate: srt
    if variant == 'exact':
        assert verify_staged_timeline(result, scene, 'a'*64, pauses,
                                      render_subtitles=render_subtitles) == timeline['lines']
    else:
        with pytest.raises(ValueError):
            verify_staged_timeline(result, scene, 'a'*64, pauses, render_subtitles=render_subtitles)
    assert scene == before


def test_staged_timeline_against_real_studio_and_ffmpeg(tmp_path):
    """Run the actual staged diagnostic; only the two speech engines are synthetic."""
    import json
    import shutil
    from carr_library.application import LibraryApp
    from carr_library.audio.engines import Voice, VoiceRegistry
    from carr_library.audio.production import _srt_document
    from carr_library.ui.audio_studio import StudioController
    from tests.assistant.test_res06_registered_profile_handoff import FixtureEngine, VOICE
    from res06_staged_render import run_staged_render, verify_staged_timeline

    class BilingualFixture(FixtureEngine):
        def __init__(self, identity, locale):
            super().__init__()
            self.id, self.locale = identity.split(':')[0], locale
            self.identity = identity

        def voices(self, *, cancelled=lambda: False):
            return (Voice(self.identity, 'Synthetic ' + self.locale,
                          (self.locale,), self.id, controls=('volume',)),)

        def cache_identity(self, voice, *, cancelled=lambda: False):
            assert voice == self.identity and not cancelled()
            return {'engine': self.id, 'revision': 'synthetic-only', 'voice': voice}

        def synthesize(self, text, output, *, voice, language, **kwargs):
            assert voice == self.identity and language == self.locale
            return super().synthesize(text, output, voice=VOICE, language=language, **kwargs)

    binary = shutil.which('ffmpeg')
    assert binary, 'This qualification requires actual FFmpeg.'
    app = LibraryApp(tmp_path / 'library')
    uk, en = BilingualFixture(UK, 'uk'), BilingualFixture(EN, 'en')
    registry = VoiceRegistry([uk, en])
    creative = tmp_path / 'creative'
    creative.mkdir()
    script = (f'[output format=wav sample_rate=24000 stems=true]\n'
              f'[role Guide voice="{UK}" language=uk pan=left]\n'
              f'[role Guest voice="{EN}" language=en pan=right]\n'
              '[music mood=calm tempo=90 gain=0.1 seed=7]\n'
              '[delivery profile=question]\nGuide: Що сховано в оранжереї?\n'
              '[pause 0.25]\n[delivery profile=statement]\nGuest: A rare orchid survived.\n'
              f'[clip "{ASSET}" start=0 duration=0.2 gain_db=-18 track=ambience]')
    studio = StudioController(private_root=app.root, registry=registry, ffmpeg=binary)
    studio.new(script, title='Greenhouse', input_kind='script')
    original = studio.save(creative / 'edited-project.json')
    before = original.read_bytes()
    phases = []
    output = tmp_path / 'staged'
    result = run_staged_render(app, registry, binary, UK, EN, creative, output,
                               lambda phase, proof: phases.append((phase, proof)))
    assert [phase for phase, _ in phases] == ['STAGED_CLIP_REOPEN_PASS', 'REAL_STAGED_STUDIO_RENDER_PASS']
    assert phases[0][1]['cancelled_before_render'] == 'PASS'
    assert phases[1][1]['manual_render'] == 'PASS'
    assert original.read_bytes() == before
    assert len(uk.calls) == len(en.calls) == 1
    assert uk.calls[0][1:] == ('uk', 'Що сховано в оранжереї?')
    assert en.calls[0][1:] == ('en', 'A rare orchid survived.')

    reopened = StudioController(private_root=app.root, registry=registry, ffmpeg=binary).open(
        output / 'staged-project.json')
    plan = reopened.plan()
    scene = plan.to_dict()['scenes'][0]
    pauses = {event.id: round(event.delivery.settings()[3] * plan.sample_rate)
              for event in plan.scenes[0].events if getattr(event, 'delivery', None) is not None}
    clip_hash = phases[0][1]['retained_sha256']
    folder = Path(result['output']).parent
    timeline_path, srt_path = folder / 'timeline.json', folder / 'subtitles.srt'
    timeline_bytes, srt_bytes = timeline_path.read_bytes(), srt_path.read_bytes()
    original_result = deepcopy(result)
    assert verify_staged_timeline(result, scene, clip_hash, pauses,
                                  render_subtitles=_srt_document) == json.loads(timeline_bytes)['lines']

    # Rehash altered artifacts so the byte-receipt checks alone still pass.
    for variant in ('wrong-text', 'wrong-clip-window', 'wrong-srt'):
        changed = deepcopy(original_result)
        try:
            if variant == 'wrong-srt':
                srt_path.write_bytes(b'Not the measured subtitles')
                path = srt_path
            else:
                timeline = json.loads(timeline_bytes)
                if variant == 'wrong-text':
                    timeline['lines'][0]['text'] = 'Different question?'
                else:
                    timeline['scenes'][0]['clips'][0]['source_end'] -= 1
                timeline_path.write_text(json.dumps(timeline), encoding='utf-8')
                path = timeline_path
            _refresh_record(changed, path)
            assert len(verify_render(changed, result['source_sha256'], result['plan_sha256'])) == 5
            with pytest.raises(ValueError):
                verify_staged_timeline(changed, scene, clip_hash, pauses,
                                       render_subtitles=_srt_document)
        finally:
            timeline_path.write_bytes(timeline_bytes)
            srt_path.write_bytes(srt_bytes)
    assert original.read_bytes() == before and result == original_result
