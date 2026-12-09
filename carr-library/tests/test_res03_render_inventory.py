"""Preflight cancellation and per-run identity inventory (no model inference)."""
import hashlib
import wave
from types import SimpleNamespace
import pytest
from carr_library.audio import production as p


def plan_for(count=24, music=False):
    lines = ['[role A voice="local:a"]', '[role B voice="local:b"]']
    for i in range(count):
        lines.append(f'# Chapter {i+1}')
        if music:
            lines.append('[music engine=musicgen model_manifest=musicgen/manifest.json]')
        lines.extend(['[take take.wav]', 'A: Приві́т?', 'B: Yes!',
                      f'[clip reaction.wav id=reaction-{i} start=0 track=sfx]', '[pause 0.1]'])
    return p.parse_script('\n'.join(lines))


@pytest.mark.parametrize('stop_at', [1, 2, 5, 23, 90])
def test_role_scan_stops(stop_at):
    plan = plan_for()
    count = 0
    def cancelled():
        nonlocal count
        count += 1
        return count >= stop_at
    with pytest.raises(p.RenderCancelled):
        p._render_role_usage(plan, cancelled=cancelled)
    assert count == stop_at


def test_role_usage_compatible():
    plan = plan_for()
    assert p._render_role_usage(plan, cancelled=lambda: False) == ({'A', 'B'}, plan.synthesis_roles)


@pytest.mark.parametrize('stop_at', [1, 2, 7, 23, 80])
def test_inventory_stops_even_with_repeated_inputs(tmp_path, monkeypatch, stop_at):
    exercise(tmp_path, monkeypatch, stop_at=stop_at)


@pytest.mark.parametrize('phase', ['regular', 'wav', 'model-load', 'model-identity', 'composer'])
def test_no_next_operation_after_stop(tmp_path, monkeypatch, phase):
    exercise(tmp_path, monkeypatch, phase=phase)


@pytest.mark.parametrize('music', [False, True])
def test_inventory_reuses_exact_input_hashes(tmp_path, monkeypatch, music):
    exercise(tmp_path, monkeypatch, music=music)


def exercise(root, monkeypatch, *, stop_at=None, phase=None, music=True):
    plan = plan_for(music=music)
    assets = root / 'assets'; assets.mkdir()
    for name in ('take.wav', 'reaction.wav'):
        with wave.open(str(assets/name), 'wb') as w:
            w.setparams((1, 2, 8000, 0, 'NONE', 'not compressed'))
            w.writeframes(b'\x00\x00' * (80 if name=='take.wav' else 120))
    initial = {x.name: hashlib.sha256(x.read_bytes()).hexdigest() for x in assets.iterdir()}
    from carr_library.audio import music as local_music
    calls = []; polls = 0; stopped = False
    def hit(label):
        nonlocal stopped
        calls.append(label)
        if phase == label:
            stopped = True
    def cancelled():
        nonlocal polls
        polls += 1
        return stopped or (stop_at is not None and polls >= stop_at)
    def regular(path):
        hit('regular'); return path
    def wav(path):
        hit('wav')
        with wave.open(str(path), 'rb') as w:
            assert w.getnframes() > 0
    def sha(path, *, cancelled=lambda: False, expected_identity=None):
        path = str(path)
        hit('composer' if path == local_music.__file__ else 'hash')
        p.check_cancelled(cancelled)
        with open(path, 'rb') as f:
            return hashlib.sha256(f.read()).hexdigest()
    def model_identity():
        hit('model-identity'); return {'version': 1}
    def selected(reference, engine):
        hit('model-load'); return SimpleNamespace(engine=engine, cache_identity=model_identity)
    monkeypatch.setattr(p, 'regular_file', regular)
    monkeypatch.setattr(p, 'checked_directory', lambda path: path)
    monkeypatch.setattr(p, 'file_identity', lambda path: path.stat().st_ino)
    monkeypatch.setattr(p.audio, 'wav_info', wav)
    monkeypatch.setattr(p, 'sha256_file', sha)
    if stop_at is not None or phase is not None:
        with pytest.raises(p.RenderCancelled):
            p._render_input_inventory(plan, root, cancelled=cancelled, selected_music_model=selected)
        if phase:
            assert calls[-1] == phase
        else:
            assert polls == stop_at
    else:
        hashes, identities, models, model_ids, composer = p._render_input_inventory(
            plan, root, cancelled=cancelled, selected_music_model=selected)
        assert hashes == initial and set(identities) == set(initial)
        assert calls.count('hash') == calls.count('wav') == 2
        assert calls.count('composer') == calls.count('model-load') == calls.count('model-identity') == int(music)
        assert bool(models) == bool(model_ids) == bool(composer) == music
    assert {x.name: hashlib.sha256(x.read_bytes()).hexdigest() for x in assets.iterdir()} == initial
