"""Synthetic MusicGen worker; actual WAV/FFmpeg conversion, not inference."""
import json
from pathlib import Path
import shutil
import subprocess
from types import SimpleNamespace
import wave
import pytest
from carr_library.audio import music
from tests.audio.musicgen_float_fixture import float_wave

GOOD = b'{"engine":"musicgen","frames":8000,"sample_rate":8000,"channels":1}'

@pytest.mark.parametrize('reply', [
    b'{"engine":"wrong",'+GOOD[1:],
    GOOD[:-1]+b',"frames":8000}',
    GOOD[:-1]+b',"sample_rate":8000}',
    GOOD[:-1]+b',"channels":1}',
    GOOD+b' '*1024,
    GOOD.decode(),
    bytearray(GOOD),
    GOOD.replace(b'8000,',b'8000.0,',1),
    GOOD.replace(b'"channels":1',b'"channels":true'),
    GOOD.replace(b'"channels":1',b'"channels":2'),
    GOOD.replace(b'"engine":"musicgen"',b'"engine":"ace-step"'),
    GOOD[:-1]+b',"extra":1}',
    b'[]', b'\xff', b'', b'['*1100+b']'*1100,
    None,
])
def test_invalid_receipt(monkeypatch, tmp_path, reply):
    with pytest.raises(ValueError, match='MusicGen worker receipt does not match'):
        run_chunk(monkeypatch,tmp_path,reply)
    assert not (tmp_path/'out.wav').exists()
    assert not list(tmp_path.glob('.musicgen-*'))
    assert (tmp_path/'out.neural.wav').read_bytes()==b'untouched sibling'

@pytest.mark.parametrize('reply', [GOOD, b'\n'+GOOD+b'\n', b'{"channels":1,"sample_rate":8000,"frames":8000,"engine":"musicgen"}'])
def test_valid_receipt(monkeypatch,tmp_path,reply):
    out,calls=run_chunk(monkeypatch,tmp_path,reply)
    with wave.open(str(out),'rb') as wav:
        assert (wav.getnframes(),wav.getframerate(),wav.getnchannels())==(8000,8000,1)
    assert len(calls)==3  # worker, native true-peak measurement, conversion
    assert (tmp_path/'out.neural.wav').read_bytes()==b'untouched sibling'
    assert not list(tmp_path.glob('.musicgen-*'))

@pytest.mark.parametrize('case', ['cancel','truncated','too_short'])
def test_worker_boundaries(monkeypatch,tmp_path,case):
    exc=InterruptedError if case=='cancel' else ValueError
    with pytest.raises(exc):
        run_chunk(monkeypatch,tmp_path,GOOD if case!='too_short' else GOOD.replace(b'"frames":8000',b'"frames":100'),case=case)
    assert not (tmp_path/'out.wav').exists()
    assert not list(tmp_path.glob('.musicgen-*'))

def run_chunk(monkeypatch,tmp_path,reply,case=None):
    ffmpeg=shutil.which('ffmpeg')
    if ffmpeg is None: pytest.skip('local FFmpeg not installed')
    root=tmp_path/'model';root.mkdir();(root/'hf-cache').mkdir()
    out=tmp_path/'out.wav';(tmp_path/'out.neural.wav').write_bytes(b'untouched sibling')
    profile=SimpleNamespace(root=root,files=(),settings={'source_revision':music.MUSICGEN_SOURCE,'python':'python.exe','device':'cpu'},asset=lambda name:root/name)
    (root/'python.exe').write_bytes(b'synthetic worker placeholder')
    # A caller's cache selectors must not redirect the verified model worker.
    aliases = ('HF_HOME', 'HF_HUB_CACHE', 'HUGGINGFACE_HUB_CACHE', 'TRANSFORMERS_CACHE',
               'PYTORCH_TRANSFORMERS_CACHE', 'PYTORCH_PRETRAINED_BERT_CACHE',
               'HF_MODULES_CACHE', 'HF_ASSETS_CACHE', 'HUGGINGFACE_ASSETS_CACHE', 'HF_XET_CACHE')
    for key in aliases:
        monkeypatch.setenv(key, str(tmp_path / 'outside-cache'))
    calls=[];stopped=False
    def run(command,**kwargs):
        nonlocal stopped
        calls.append(command)
        if 'data' in kwargs:
            request=json.loads(kwargs['data']);raw=Path(request['output'])
            assert raw.parent!=tmp_path and request['previous'] is None
            env = kwargs['env']
            cache = root / 'hf-cache'
            assert env['HF_HOME'] == str(cache)
            for key in ('HF_HUB_CACHE', 'HUGGINGFACE_HUB_CACHE', 'TRANSFORMERS_CACHE',
                        'PYTORCH_TRANSFORMERS_CACHE', 'PYTORCH_PRETRAINED_BERT_CACHE'):
                assert env[key] == str(cache / 'hub')
            for key, leaf in (('HF_MODULES_CACHE', 'modules'), ('HF_ASSETS_CACHE', 'assets'),
                              ('HUGGINGFACE_ASSETS_CACHE', 'assets'), ('HF_XET_CACHE', 'xet')):
                assert env[key] == str(cache / leaf)
            assert all(env[key] != str(tmp_path / 'outside-cache') for key in aliases)
            assert __import__('os').environ['HF_HUB_CACHE'] == str(tmp_path / 'outside-cache')
            assert request['duration']==1.0 and request['seed']==17
            float_wave(raw, [.125] * (100 if case=='too_short' else 8000), 1)
            if case=='truncated':raw.write_bytes(raw.read_bytes()[:-2])
            stopped=case=='cancel'
            return reply
        assert not stopped
        result = subprocess.run([str(x) for x in command],capture_output=True,check=True,timeout=10)
        return result.stderr if kwargs.get('return_stderr') else result.stdout
    monkeypatch.setattr(music,'_run',run)
    music._render_musicgen_chunk(out,frame_count=8000,sample_rate=8000,mood='calm',tempo=90,seed=17,gain=.5,ffmpeg=ffmpeg,manifest=profile,previous=None,cancelled=lambda:stopped)
    return out,calls


class _CacheScanFinished(Exception):
    """Stop before worker preparation: these tests exercise real file enumeration only."""


class _CountedCacheInventory:
    def __init__(self, names):
        self.entries = tuple((name, 'a' * 64) for name in names)
        self.iterations = 0

    def __iter__(self):
        self.iterations += 1
        return iter(self.entries)


def _scan_musicgen_cache(monkeypatch, tmp_path, count, *, cancelled=lambda: False,
                         unlisted=False, missing=False):
    cache = tmp_path / 'hf-cache'
    if not missing:
        cache.mkdir()
        for number in range(count):
            (cache / f'{number}.bin').write_bytes(b'fixture')
        if unlisted:
            (cache / 'unexpected.bin').write_bytes(b'unreviewed fixture')
    inventory = _CountedCacheInventory(f'hf-cache/{number}.bin' for number in range(count))
    manifest = SimpleNamespace(root=tmp_path, files=inventory,
        settings={'source_revision': music.MUSICGEN_SOURCE, 'python': 'python.exe'},
        asset=lambda name: tmp_path / name)
    monkeypatch.setattr(music, '_binary', lambda path: path)
    def stop_before_worker():
        raise _CacheScanFinished
    monkeypatch.setattr(music, 'offline_environment', stop_before_worker)
    return inventory, lambda: music._render_musicgen_chunk(
        tmp_path / 'out.wav', frame_count=8000, sample_rate=8000, mood='calm',
        tempo=90, seed=17, gain=.5, ffmpeg='unused', manifest=manifest,
        previous=None, cancelled=cancelled)


@pytest.mark.parametrize('count', [0, 1, 2, 64, 512])
def test_musicgen_cache_inventory_indexed_at_most_once(monkeypatch, tmp_path, count):
    inventory, scan = _scan_musicgen_cache(monkeypatch, tmp_path, count)
    with pytest.raises(_CacheScanFinished):
        scan()
    assert inventory.iterations <= 1
    assert not (tmp_path / 'out.wav').exists()
    assert not list(tmp_path.glob('.musicgen-*'))


@pytest.mark.parametrize('stop_at', [1, 2, 4, 6])
def test_musicgen_cache_scan_observes_cancellation(monkeypatch, tmp_path, stop_at):
    calls = 0
    def cancelled():
        nonlocal calls
        calls += 1
        return calls >= stop_at
    _, scan = _scan_musicgen_cache(monkeypatch, tmp_path, 4, cancelled=cancelled)
    with pytest.raises(InterruptedError, match='Music generation cancelled'):
        scan()
    assert not (tmp_path / 'out.wav').exists()
    assert not list(tmp_path.glob('.musicgen-*'))


@pytest.mark.parametrize('case', ['unlisted', 'missing'])
def test_musicgen_cache_scan_still_rejects_unreviewed_assets(monkeypatch, tmp_path, case):
    _, scan = _scan_musicgen_cache(monkeypatch, tmp_path, 3,
                                    unlisted=case == 'unlisted', missing=case == 'missing')
    with pytest.raises(music.ModelManifestError, match='listed in the verified manifest' if case == 'unlisted'
                       else 'Install the required local text-encoder cache'):
        scan()
    assert not (tmp_path / 'out.wav').exists()
    assert not list(tmp_path.glob('.musicgen-*'))
