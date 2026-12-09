import importlib.util
import os
import sys
import threading
import time
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest

# Run only in a dedicated pytest process; the dependencies below are synthetic.
SOURCE = Path(os.environ['RES14_PROBE_SOURCE'])
FILES = Path(os.environ['RES14_PROBE_FILES'])

def module(name, **values):
    mod = ModuleType(name)
    mod.__dict__.update(values)
    sys.modules[name] = mod
    return mod

def source(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod

module('carr_library', __path__=[])
module('carr_library.security', __path__=[])
files = source('carr_library.security._files', FILES)
module('carr_library.security.credentials', validate_profile_id=lambda x: x, validate_reference=lambda x,y:x)
class ReviewRequired(Exception): pass
module('carr_library.security.entitlements', EntitlementStore=object, ReviewRequired=ReviewRequired)
cap = SimpleNamespace(SIGNED_RENEWAL='renew')
readiness = SimpleNamespace(DECLARED='declared')
module('carr_library.delivery_contract', Capability=cap, ProviderCapabilities=object, Readiness=readiness,
       provider_status=lambda p, family: SimpleNamespace(state='declared',capabilities={'renew'}))
refresh = source('carr_library.security.refresh', SOURCE)
NOW=1800000000
class Store:
    def __init__(self, root):
        self.root=root
        self.grant=SimpleNamespace(needs_refresh=True, issued_at=NOW-604800, refresh_interval=604800,
            product='test', subject='subject', device=None, entitlement_id='test-id', sequence=1)
    def current(self): return self.grant
    def accept(self, raw, expected_nonce, guard):
        guard()
        if raw == b'change': raise ReviewRequired()
        self.grant.sequence += 1
        return self.grant

def worker(store, provider, jitter=.5):
    return refresh.RefreshWorker(store, provider, 'synthetic-reference', profile_id='test', clock=lambda:NOW, jitter=lambda:jitter)

def done(w):
    w._thread.join(2)
    assert not w.running

def wait(pred):
    limit=time.monotonic()+2
    while time.monotonic()<limit and not pred():time.sleep(.002)
    assert pred()

def test_idle_withdrawal(tmp_path):
    s=Store(tmp_path)
    original=s.current
    entered,release,called=threading.Event(),threading.Event(),threading.Event()
    def blocked():
        entered.set();assert release.wait(2);return original()
    s.current=blocked
    def renew(req,cancel):called.set();return b'ok'
    w=worker(s,SimpleNamespace(renew=renew))
    host=refresh.IdleRenewalHost(w,enabled=True,interval=.01)
    try:
        assert host.start();host.set_idle(True);assert entered.wait(1)
        host.set_idle(False);release.set();wait(lambda:not w.running)
        assert not called.is_set()
        assert s.grant.sequence==1
        host.set_idle(True);assert called.wait(1)
        wait(lambda:not w.running)
        assert s.grant.sequence==2
    finally:
        release.set();host.close()

@pytest.mark.parametrize('changed',[False,True])
def test_failed_persistence(tmp_path,monkeypatch,changed):
    s=Store(tmp_path);calls=[]
    def renew(req,cancel):
        calls.append(req)
        if changed:return b'change'
        raise OSError('SYNTHETIC-SECRET')
    def fail(*a,**k):raise OSError('SYNTHETIC-DISK-FAILURE')
    w=worker(s,SimpleNamespace(renew=renew))
    monkeypatch.setattr(refresh,'atomic_write',fail)
    try:
        assert w.tick(manual=True);done(w)
        assert s.grant.sequence==1
        assert w._schedule['failures']==1
        assert w._schedule['review'] is changed
        assert not w.tick(manual=changed)
        assert len(calls)==1
        assert 'SYNTHETIC-' not in w.message
        assert 'could not be saved' in w.message
    finally:w.close()

@pytest.mark.parametrize('jitter',[0.,.5,1.])
def test_max_retry(tmp_path,jitter):
    s=Store(tmp_path)
    def renew(req,cancel):raise OSError('offline')
    p=SimpleNamespace(renew=renew)
    w=worker(s,p,jitter)
    try:
        for _ in range(8):
            assert w.tick(manual=True);done(w)
            delay=w._schedule['next_attempt']-NOW
            assert 0<delay<=3600
        r=worker(s,p)
        assert r._schedule==w._schedule
        assert not r.tick()
    finally:w.close()
