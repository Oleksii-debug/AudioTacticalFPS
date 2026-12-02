"""Short fixed-timeline effects must not lose frames at the final rate conversion."""
from hashlib import sha256
import pytest

from carr_library.audio import ffmpeg as audio, production
from carr_library.audio.models import Effect
from test_res04_short_voice_resample import binary, read, write
from test_res04_dsp_cache_convergence import SpeechFixture, observe_processing, identity


FIXED = (
    (Effect('highpass', (('frequency', 300),)),),
    (Effect('lowpass', (('frequency', 3000),)),),
    (Effect('equalizer', (('frequency', 1000), ('gain_db', 6))),),
    (Effect('gate'),),
    (Effect('compressor'),),
    (Effect('lowshelf', (('gain_db', 6),)),),
    (Effect('highshelf', (('frequency', 2500), ('gain_db', -6))),),
    (Effect('notch'),),
    (Effect('limiter'),),
    (Effect('deesser'),),
    (Effect('width', (('factor', 1.5),)),),
    (Effect('declick'),),
    (Effect('declip'),),
    # Telephone delivery: these are existing typed filters, no new preset.
    (Effect('highpass', (('frequency', 300),)),
     Effect('lowpass', (('frequency', 3000),)), Effect('compressor')),
)


@pytest.mark.parametrize('effects', FIXED)
@pytest.mark.parametrize('source_rate,target_rate', ((8000, 48000), (48000, 8000)))
@pytest.mark.parametrize('frames', (1, 17, 31))
def test_short_fixed_effect_chain_has_exact_nonempty_timeline(tmp_path, binary, effects,
                                                               source_rate, target_rate, frames):
    source, same, converted = (tmp_path/(name+'.wav') for name in ('source', 'same', 'converted'))
    write(source, source_rate, frames)
    original = sha256(source.read_bytes()).digest()
    audio.process_voice(source, same, ffmpeg=binary, sample_rate=source_rate, effects=effects)
    same_info = audio.wav_info(same)
    assert (same_info.frames, same_info.rate, same_info.channels) == (frames, source_rate, 2)
    assert any(read(same))
    audio.process_voice(source, converted, ffmpeg=binary, sample_rate=target_rate, effects=effects)
    expected = max(1, round(frames * target_rate / source_rate))
    info = audio.wav_info(converted)
    assert (info.frames, info.rate, info.channels) == (expected, target_rate, 2)
    assert len(read(converted)) == 2 * expected and any(read(converted))
    assert audio.extended_short_voice_resample_chain(effects)
    assert audio.short_voice_resample_cache_identity(source_rate, frames, target_rate, effects) == {
        'short_voice_resample_revision': 1}
    assert sha256(source.read_bytes()).digest() == original


@pytest.mark.parametrize('kind,params', (
    ('tempo', (('factor', .75),)), ('pitch', (('semitones', 1),)),
    ('delay', ()), ('reverb', ()), ('chorus', ()), ('loudness', ()),
))
def test_variable_effects_keep_measured_duration(kind, params):
    effects = (Effect('highpass'), Effect(kind, params))
    assert not audio.extended_short_voice_resample_chain(effects)
    assert audio.short_voice_resample_frames(8000, 17, 48000, effects) is None
    assert audio.short_voice_resample_cache_identity(8000, 17, 48000, effects) == {}


@pytest.mark.parametrize('effects', (
    (), (Effect('gain'),), (Effect('denoise'),), (Effect('tempo'),),
    (Effect('pitch'),), (Effect('highpass', enabled=False),),
))
def test_existing_fixed_or_bypassed_chains_do_not_change_run_identity(effects):
    assert not audio.extended_short_voice_resample_chain(effects)
    assert audio.short_voice_resample_cache_identity(8000, 17, 48000, effects) == {
        'short_voice_resample_revision': 1}


@pytest.mark.parametrize('body,expected', (
    ('A: Affected.', True),
    ('[delivery profile=statement]\nA: Affected.', True),
    ('[delivery profile=question]\nA: Affected.', False),
    ('[delivery profile=question tempo=1 pitch=0]\nA: Affected.', True),
    ('B: Unchanged.', False),
))
def test_completed_run_revision_only_for_actual_eligible_lines(body, expected):
    plan = production.parse_script('[role A voice=local:fixture]\n[role B voice=local:fixture]\n'
                                   '[effect A highpass frequency=300]\n' + body)
    assert production._extended_voice_resample_run(plan, {r.name:r for r in plan.roles},
                                                   cancelled=lambda: False) is expected


def test_new_effect_recipe_revisits_only_affected_processed_chunk(tmp_path, binary, monkeypatch):
    plan = production.parse_script(
        '[output sample_rate=16000 stems=false]\n'
        '[role A voice=local:fixture]\n[role B voice=local:fixture]\n'
        '[effect A highpass frequency=300]\n'
        'A: Affected.\nB: Unchanged.')
    engine = SpeechFixture(short_first=True)
    processed = observe_processing(monkeypatch)
    current_identity = audio.short_voice_resample_cache_identity
    current_chain = audio.extended_short_voice_resample_chain

    # Legacy key simulation with current DSP. The actual old short signal loss
    # is independently reproduced; this fixture tests cache behavior only.
    def legacy_identity(rate, frames, target, effects=()):
        if current_chain(effects):
            return {}
        return current_identity(rate, frames, target, effects)

    monkeypatch.setattr(audio, 'short_voice_resample_cache_identity', legacy_identity)
    monkeypatch.setattr(audio, 'extended_short_voice_resample_chain', lambda effects: False)
    first = production.render_project(plan, tmp_path, engine=engine, ffmpeg=binary)
    first_hash = identity(first['output'])
    assert len(processed) == 2 and engine.calls == ['Affected.', 'Unchanged.']

    monkeypatch.setattr(audio, 'short_voice_resample_cache_identity', current_identity)
    monkeypatch.setattr(audio, 'extended_short_voice_resample_chain', current_chain)
    processed.clear()
    second = production.render_project(plan, tmp_path, engine=engine, ffmpeg=binary)
    assert second['run_key'] != first['run_key']
    assert processed == [(17, ('highpass',))]
    assert engine.calls == ['Affected.', 'Unchanged.']
    assert second['frames'] == 3234
    assert identity(first['output']) == first_hash == identity(second['output'])
    processed.clear()
    assert production.render_project(plan, tmp_path, engine=engine, ffmpeg=binary)['run_key'] == second['run_key']
    assert not processed and len(engine.calls) == 2
