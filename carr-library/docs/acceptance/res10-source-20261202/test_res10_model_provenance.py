"""Independent exact-component probes against installed real traineddata; no private data."""
from hashlib import sha256
from itertools import permutations
from pathlib import Path
import shutil
import subprocess
import pytest
from carr_library.extract.pinned_tessdata import MODELS, OSD_MODEL, stage_pinned_models

EXE = shutil.which('tesseract')
REPORT = subprocess.check_output([EXE, '--list-langs'], text=True)
SOURCE = Path(REPORT.split('"')[1])

def check_bytes(path, pin):
    assert (path.stat().st_size, sha256(path.read_bytes()).hexdigest()) == pin

@pytest.mark.parametrize('order', ['+'.join(p) for p in permutations(MODELS)])
def test_real_pins_all_orders(tmp_path, order):
    dest=tmp_path/'Ґанок ľúbiť'/ 'models'; dest.parent.mkdir()
    args, receipt=stage_pinned_models(REPORT, order, dest, lambda: 60)
    assert args == ['--tessdata-dir', str(dest), '--oem', '1']
    assert list(receipt['model_sha256']) == order.split('+')
    assert set(p.name for p in dest.iterdir()) == {k+'.traineddata' for k in MODELS}
    for k,pin in MODELS.items():
        check_bytes(dest/(k+'.traineddata'),pin)
        check_bytes(SOURCE/(k+'.traineddata'),pin)

@pytest.mark.parametrize('kind', ['missing','short','long','same_size_corrupt'])
def test_reject_real_model_damage(tmp_path, kind):
    src=tmp_path/'untrusted';src.mkdir(); p=src/'ukr.traineddata'
    data=(SOURCE/p.name).read_bytes()
    if kind=='short': p.write_bytes(data[:-1])
    elif kind=='long': p.write_bytes(data+b'\0')
    elif kind=='same_size_corrupt': p.write_bytes(bytes([data[0]^1])+data[1:])
    with pytest.raises(ValueError,match='digest mismatch' if kind=='same_size_corrupt' else 'missing or size mismatch'):
        stage_pinned_models(f'List of available languages in "{src}" (1):\nukr', 'ukr',tmp_path/'out',lambda:60)
    check_bytes(SOURCE/p.name, MODELS['ukr'])

@pytest.mark.parametrize('languages',['ukr+ukr','ukr+','osd','', 'eng+fra'])
def test_reject_invalid_selection(tmp_path,languages):
    with pytest.raises(ValueError,match='unsupported'):
        stage_pinned_models(REPORT,languages,tmp_path/'out',lambda:60)
    assert not (tmp_path/'out').exists()

def test_osd_separate(tmp_path):
    dest=tmp_path/'osd';args,receipt=stage_pinned_models(REPORT,'osd',dest,lambda:60,osd=True)
    assert args[-1]=='0' and receipt['engine_mode']=='legacy_osd'
    check_bytes(dest/'osd.traineddata',OSD_MODEL)
    with pytest.raises(ValueError): stage_pinned_models(REPORT,'eng',tmp_path/'wrong',lambda:60,osd=True)

def test_existing_directory_unchanged(tmp_path):
    dest=tmp_path/'out';dest.mkdir(); sentinel=dest/'keep';sentinel.write_bytes(b'original')
    with pytest.raises(FileExistsError): stage_pinned_models(REPORT,'eng',dest,lambda:60)
    assert list(dest.iterdir())==[sentinel] and sentinel.read_bytes()==b'original'

def test_interrupt_then_fresh_retry(tmp_path):
    calls=0
    def remaining():
        nonlocal calls
        calls+=1
        if calls==3: raise InterruptedError('cancelled')
        return 60
    with pytest.raises(InterruptedError): stage_pinned_models(REPORT,'eng+ukr',tmp_path/'cancelled',remaining)
    dest=tmp_path/'retry';stage_pinned_models(REPORT,'eng+ukr',dest,lambda:60)
    for k in ('eng','ukr'): check_bytes(dest/(k+'.traineddata'),MODELS[k])

def test_unknown_report(tmp_path):
    with pytest.raises(ValueError,match='cannot identify'):
        stage_pinned_models('unknown format','eng',tmp_path/'out',lambda:60)
    assert not (tmp_path/'out').exists()
