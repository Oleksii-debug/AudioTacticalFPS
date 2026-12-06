"""Same reviewed project, independent real FFmpeg renders, deterministic test speech.

No model download, private voices, network proposal, native UI or listening claim.
"""
import shutil

from carr_library.assistant.production import LocalProduction
from carr_library.audio.engines import VoiceRegistry
from carr_library.providers import DirectTransport
from tests.assistant.test_res06_local_director_piper import case, response
from tests.assistant.test_res06_registered_profile_handoff import FixtureEngine, VOICE


def test_manual_and_direct_pcm_parity(case, monkeypatch, tmp_path):
    probe, service, scope, profile, _ = case

    class RegionalFixture(FixtureEngine):
        def synthesize(self, text, output, *, language, **kwargs):
            return super().synthesize(text, output, language=language.split('-')[0], **kwargs)

    binary = shutil.which('ffmpeg')
    assert binary, 'This qualification requires actual FFmpeg.'
    engine = RegionalFixture()
    observed = probe.ObservedRegistry(VoiceRegistry([engine]))
    service.production = LocalProduction(service.app.root, registry=observed, ffmpeg=binary)
    script = probe.script_for(VOICE)
    args = probe.exact_arguments(script)
    monkeypatch.setattr(DirectTransport, 'post', lambda *a, **k: response(probe, args))
    reviewed, manual_receipt = probe.propose_fixture(service, scope, script, profile.id,
                                                     selected_voice=VOICE)
    root = tmp_path / 'manual'
    root.mkdir()
    studio, saved, _, _, _ = probe.open_typed_plan(service, reviewed, scope, script, VOICE,
                                                  root, observed, binary)
    before = saved.read_bytes()
    plan = studio.plan()
    assert not observed.calls and not list(scope.output_root.iterdir())
    manual = studio.render()
    manual_proof = probe.verify_render(manual, plan, (probe.FIRST, probe.SECOND), studio.output_dir)
    probe.verify_initial_synthesis(observed.calls, VOICE)

    monkeypatch.setattr(DirectTransport, 'post', lambda *a, **k:
                        response(probe, args, tool='audio.produce'))
    direct_review, direct_receipt = probe.propose_fixture(service, scope, script, profile.id,
                                                          selected_voice=VOICE, tool='audio.produce')
    assert len(observed.calls) == 2 and not list(scope.output_root.iterdir())
    direct = probe.run_direct_fixture(service, scope, direct_review, script, VOICE, observed, plan)

    # A deterministic fixture permits a stronger comparison than a stochastic
    # neural voice: compare the rendered audio bytes and the subtitle file.
    for key in ('source_sha256', 'frames', 'rate', 'channels', 'pcm_sha256', 'stem_labels'):
        assert direct[key] == manual_proof[key], key
    expected = {item['name']: item['sha256'] for item in manual_proof['files']}
    actual = {item['name']: item['sha256'] for item in direct['files']}
    for name in ('master.wav', 'subtitles.srt', *manual_proof['stem_labels']):
        assert actual[name] == expected[name], name
    assert len(engine.calls) == len(observed.calls) == 4
    assert observed.calls[0]['text_sha256'] == observed.calls[2]['text_sha256']
    assert observed.calls[1]['text_sha256'] == observed.calls[3]['text_sha256']
    assert manual_receipt['model_calls'] == direct_receipt['model_calls'] == 1
    assert manual_receipt['operation_id'] != direct_receipt['operation_id']
    assert direct['replay_synthesis_calls'] == 0
    assert saved.read_bytes() == before and studio.plan() == plan
