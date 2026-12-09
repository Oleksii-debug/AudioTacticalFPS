"""Exact pinned loader; simulated DLL peer, real ctypes callback and NumPy data."""
from contextlib import nullcontext
import ctypes as C
import hashlib
from pathlib import Path
import wave
import pytest
np = pytest.importorskip("numpy")
import importlib.util

LOADER = Path(__file__).resolve().parents[2] / "docs/reference/kx47/unified_model.py"
spec = importlib.util.spec_from_file_location("kx47_reference_loader", LOADER)
u = importlib.util.module_from_spec(spec)
spec.loader.exec_module(u)

class Function:
    def __init__(self, f): self.f=f
    def __call__(self,*args): return self.f(*args)

class Peer:
    def __init__(self):
        self.extracts=0; self.freed_refs=0; self.freed_audio=0; self.freed_context=0; self.calls=[]
        self.codes=(C.c_int32*6)(1,2,3,4,5,6); self.signal=(C.c_float*3)(.25,-.5,.75)
        self.fail_extract=False; self.fail_speech=False
        for name in ('init_default_params','init','free','last_error','tts_default_params','extract_voice_ref','voice_ref_free','audio_free','synthesize','duration_sec_to_tokens'):
            setattr(self,'ov_'+name,Function(getattr(self,name)))
    def init_default_params(self,p): p.abi=1
    def init(self,p):
        assert p.device==b'CPU' and p.model.endswith(b'omnivoice-base-Q4_K_M.gguf') and p.codec.endswith(b'omnivoice-tokenizer-Q4_K_M.gguf'); return 42
    def free(self,ctx): assert ctx==42; self.freed_context+=1
    def last_error(self): return b'fixture error'
    def tts_default_params(self,r): r.abi=1
    def extract_voice_ref(self,ctx,data,n,ref):
        assert ctx==42 and n==24000 and data[0]==.25
        self.extracts+=1
        if self.fail_extract: return 1
        ref.codes=self.codes; ref.frames=3; ref.codebooks=2; return 0
    def voice_ref_free(self,ref):
        self.freed_refs+=1
        # Native token memory is released; loader must have copied it.
        for i in range(6): self.codes[i]=99
    def audio_free(self,a): self.freed_audio+=1
    def duration_sec_to_tokens(self,ctx,d): return 12
    def synthesize(self,ctx,r,a):
        stopped=C.cast(r.cancel,u.CANCEL)(None)
        self.calls.append((r.lang.decode(),r.text.decode(),r.ref_text.decode(),r.seed,r.target,stopped,list(r.ref_codes[:6])))
        if stopped or self.fail_speech: return 1
        a.samples=self.signal; a.count=3; a.rate=24000; a.channels=1; return 0

@pytest.fixture
def setup(tmp_path,monkeypatch):
    with wave.open(str(tmp_path/'reference.wav'),'wb') as w:
        w.setparams((1,2,24000,0,'NONE','not compressed')); w.writeframes(b'\x00\x20'*24000)
    (tmp_path/'reference.txt').write_text('Український еталон.',encoding='utf8')
    peer=Peer(); monkeypatch.setattr(u.os,'add_dll_directory',lambda _:nullcontext(),raising=False)
    monkeypatch.setattr(u,'CDLL',lambda _:peer)
    return tmp_path,peer

def test_reference_loader_revision():
    # The source checkout can normalize line endings; this test pins source text,
    # not an installed runtime's required exact file bytes.
    data = LOADER.read_bytes().replace(b'\r\n', b'\n').replace(b'\n', b'\r\n')
    assert hashlib.sha256(data).hexdigest() == 'cbb8c5bcaab838b5a53c6a2662e81e19be71b93149e2302d83bb24a40fe311dc'

def test_same_reference_multiple_languages(setup):
    root,p=setup; m=u.UnifiedVoiceModel(root,root,root)
    for lang,text in [('ja','試験'),('pl','Próba'),('en','test'),('uk','Тест')]*5:
        audio,rate=m.synthesize('reference',lang,text,duration=1)
        assert rate==24000 and np.array_equal(audio,[.25,-.5,.75])
    assert p.extracts==p.freed_refs==1 and p.freed_audio==20
    assert all(c[2]=='Український еталон.' and c[3:]==(19,12,False,[1,2,3,4,5,6]) for c in p.calls)
    m.close();m.close();assert p.freed_context==1

def test_cancel_callback_and_release(setup):
    root,p=setup; m=u.UnifiedVoiceModel(root,root,root)
    samples,rate=m.synthesize('reference','ja','試験',cancelled=lambda:True)
    assert samples.size==0 and rate==24000 and p.calls[0][5] is True and p.freed_audio==1
    m.close();assert p.freed_context==1

def test_non_cancel_error_and_release(setup):
    root,p=setup;p.fail_speech=True;m=u.UnifiedVoiceModel(root,root,root)
    with pytest.raises(RuntimeError,match='fixture error'): m.synthesize('reference','ja','試験')
    assert p.freed_audio==1; m.close()

def test_extract_failure_does_not_cache(setup):
    root,p=setup;p.fail_extract=True;m=u.UnifiedVoiceModel(root,root,root)
    with pytest.raises(RuntimeError,match='fixture error'): m.synthesize('reference','ja','試験')
    assert p.freed_refs==1 and not m.cached_references and not p.calls
    m.close()

def test_cache_is_instance_local(setup):
    root,p=setup
    for _ in range(2):
        m=u.UnifiedVoiceModel(root,root,root);m.synthesize('reference','pl','test');m.close()
    assert p.extracts==p.freed_refs==p.freed_context==2
