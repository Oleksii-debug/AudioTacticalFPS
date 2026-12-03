"""A completed AAC timing upgrade retains verified speech and processed PCM.

The legacy completion uses current audio processing with the historical run
identity only. It is not a reconstruction of the earlier muxer output.
"""
from fractions import Fraction
from hashlib import sha256
from pathlib import Path

import pytest

from carr_library.audio import ffmpeg as audio, production
from tests.audio.test_res04_dsp_cache_convergence import SpeechFixture, observe_processing
from tests.audio.test_res08_aac_mov_timescale import FFMPEG, FFPROBE, probe


@pytest.mark.parametrize('format', ('m4a', 'm4b', 'mp3', 'flac', 'wav'))
def test_only_aac_completed_exports_change_identity_without_resynthesis(
        tmp_path, monkeypatch, format):
    assert FFMPEG.is_file() and FFPROBE.is_file(), 'This regression requires real FFmpeg and FFprobe.'
    plan = production.parse_script(
        f'[output format={format} sample_rate=8000 stems=false]\n'
        '# Початок\nAffected.\n# End\nUnchanged.', voice='local:fixture')
    engine = SpeechFixture(short_first=True)
    processed = observe_processing(monkeypatch)
    current_digest = production.digest

    def historical_digest(value):
        if isinstance(value, dict) and 'aac_mov_timing_revision' in value:
            value = {key: item for key, item in value.items() if key != 'aac_mov_timing_revision'}
        return current_digest(value)

    monkeypatch.setattr(production, 'digest', historical_digest)
    previous = production.render_project(plan, tmp_path, engine=engine, ffmpeg=FFMPEG)
    previous_output = Path(previous['output'])
    previous_bytes = previous_output.read_bytes()
    previous_pcm = previous_output.with_name('master.wav').read_bytes()
    chunks = {path.name: sha256(path.read_bytes()).hexdigest()
              for path in (tmp_path / 'cache').glob('*.wav')}
    assert engine.calls == ['Affected.', 'Unchanged.'] and len(processed) == 2 and chunks

    monkeypatch.setattr(production, 'digest', current_digest)
    processed.clear()
    renewed = production.render_project(plan, tmp_path, engine=engine, ffmpeg=FFMPEG)
    assert (renewed['run_key'] != previous['run_key']) == (format in ('m4a', 'm4b'))
    assert engine.calls == ['Affected.', 'Unchanged.'] and not processed
    assert {path.name: sha256(path.read_bytes()).hexdigest()
            for path in (tmp_path / 'cache').glob('*.wav')} == chunks
    assert previous_output.read_bytes() == previous_bytes
    assert Path(renewed['output']).with_name('master.wav').read_bytes() == previous_pcm
    assert audio.wav_info(previous_output.with_name('master.wav')).frames == renewed['frames'] == 1617

    if format in ('m4a', 'm4b'):
        inventory = probe(renewed['output'])
        stream, = inventory['streams']
        assert Fraction(stream['time_base']) * int(stream['duration_ts']) == Fraction(1617, 8000)
        assert [(Fraction(c['time_base']) * int(c['start']),
                 Fraction(c['time_base']) * int(c['end']), c['tags']['title'])
                for c in inventory['chapters']] == [
                    (Fraction(0), Fraction(17, 8000), 'Початок'),
                    (Fraction(17, 8000), Fraction(1617, 8000), 'End')]

    repeated = production.render_project(plan, tmp_path, engine=engine, ffmpeg=FFMPEG)
    assert repeated['run_key'] == renewed['run_key']
    assert engine.calls == ['Affected.', 'Unchanged.'] and not processed
