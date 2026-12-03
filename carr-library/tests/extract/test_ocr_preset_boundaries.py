"""OCR preset file ownership, inventory input boundaries and real directory reports."""
from itertools import permutations
from pathlib import Path
from types import SimpleNamespace
import os
import shutil
import subprocess

import pytest
from carr_library.extract import ocr_languages as ocr

ORDERS = ['+'.join(p) for p in permutations(('eng', 'ukr', 'slk'))]
SHAPES = ({}, {'automatic_languages': True}, {'model_profile': 'fast'},
          {'model_profile': 'best', 'automatic_languages': True})


def preset(order, shape, name='Мова – ľščťž'):
    return dict(name=name, languages=order, orientation=True, model_policy='default', **shape)


@pytest.mark.parametrize('order', ORDERS)
@pytest.mark.parametrize('shape', SHAPES, ids=['legacy', 'auto', 'fast', 'best-auto'])
@pytest.mark.parametrize('mode', ['first', 'update'])
@pytest.mark.parametrize('fault', ['collision', 'replacement', 'fsync', 'normal'])
def test_preset_publication_ownership(tmp_path, monkeypatch, order, shape, mode, fault):
    root = tmp_path / 'Бібліотека č. 1'
    root.mkdir()
    old = preset('eng', {}, 'Старий профіль')
    new = preset(order, shape)
    if mode == 'update':
        ocr._write_presets(root, [old])
    target = root / ocr.PRESET_FILE
    before = target.read_bytes() if target.exists() else None
    monkeypatch.setattr(ocr, 'uuid4', lambda: SimpleNamespace(hex='a' * 32))
    stage = root / ('.ocr-language-presets-' + 'a' * 32 + '.tmp')
    foreign = b'foreign bytes not owned by this writer'
    if fault == 'collision':
        stage.write_bytes(foreign)
        with pytest.raises(FileExistsError):
            ocr._write_presets(root, [new])
        assert stage.is_file() and stage.read_bytes() == foreign
    elif fault == 'replacement':
        original = ocr._preset_path
        calls = 0
        def swap(path):
            nonlocal calls
            calls += 1
            if calls == 2:
                stage.rename(root / 'displaced.tmp')
                stage.write_bytes(foreign)
            return original(path)
        monkeypatch.setattr(ocr, '_preset_path', swap)
        with pytest.raises(ocr.OcrLanguageError):
            ocr._write_presets(root, [new])
        assert stage.read_bytes() == foreign
    elif fault == 'fsync':
        def fail(fd):
            raise OSError('injected staging fsync failure')
        monkeypatch.setattr(ocr.os, 'fsync', fail)
        with pytest.raises(OSError, match='injected'):
            ocr._write_presets(root, [new])
        assert not stage.exists()
    else:
        ocr._write_presets(root, [new])
        assert not stage.exists()
        assert ocr.load_presets(root) == (new,)
        return
    assert (target.read_bytes() if target.exists() else None) == before


@pytest.mark.parametrize('value', [10**400, -(10**400), 10**1000, -(10**1000),
    float('inf'), -float('inf'), float('nan'), 0, -1, 31, 30.01, True, False, None, '10', []],
    ids=['huge-pos', 'huge-neg', 'larger-pos', 'larger-neg', 'inf', 'neg-inf', 'nan', 'zero',
         'negative', '31', '30.01', 'true', 'false', 'none', 'text', 'list'])
def test_invalid_discovery_deadline_is_domain_error(value):
    with pytest.raises(ocr.OcrLanguageError, match='timeout'):
        ocr.discover_languages(timeout=value)


@pytest.mark.parametrize('directory', ['/tmp/\x00models', '/tmp/\ud800models', '/tmp/\udfffmodels',
    '/tmp/'+'ї'*ocr.MAX_REPORT_BYTES], ids=['nul', 'high-surrogate', 'low-surrogate', 'oversize'])
def test_malformed_report_directory_is_domain_error(directory):
    report = f'List of available languages in "{directory}" (1):\neng\n'
    with pytest.raises(ocr.OcrLanguageError):
        ocr.parse_language_report(report)


@pytest.mark.parametrize('order', ORDERS)
@pytest.mark.parametrize('lineending', ['\n', '\r\n'])
@pytest.mark.parametrize('directory', ['/tmp/Моделі', '/tmp/Slovenské písmo', '/tmp/ASCII'])
def test_report_preserves_order_and_unicode_directory(order, lineending, directory):
    report = lineending.join([f'List of available languages in "{directory}" (3):', *order.split('+'), ''])
    assert ocr.parse_language_report(report, expected_directory=directory) == tuple(order.split('+'))


def test_real_local_tesseract_inventory():
    exe = shutil.which('tesseract')
    if exe is None:
        pytest.skip('Tesseract not installed')
    p = subprocess.run([exe, '--list-langs'], check=True, capture_output=True, timeout=30)
    report = p.stdout.decode('utf-8')
    advertised = report.lstrip('\ufeff').splitlines()[1:]
    if len({code.casefold() for code in advertised}) != len(advertised):
        with pytest.raises(ocr.OcrLanguageError, match='invalid model inventory'):
            ocr.parse_language_report(report)
    else:
        assert ocr.parse_language_report(report) == tuple(
            'script/' + code[len('script\\'):] if os.name == 'nt' and code.startswith('script\\') else code
            for code in advertised)


@pytest.mark.parametrize('point', ['before-replace', 'after-replace'])
@pytest.mark.parametrize('mode', ['first', 'update'])
@pytest.mark.parametrize('shape', [{}, {'model_profile': 'best', 'automatic_languages': True}],
                         ids=['legacy', 'version4'])
def test_real_process_interruption_does_not_publish_partial_presets(tmp_path, point, mode, shape):
    import json
    import sys
    root = tmp_path / 'Окрема бібліотека č. 2'
    root.mkdir()
    other = tmp_path / 'Незалежна бібліотека'
    other.mkdir()
    old = preset('eng', {}, 'Старий профіль')
    new = preset('slk+ukr+eng', shape)
    ocr._write_presets(other, [old])
    other_bytes = (other / ocr.PRESET_FILE).read_bytes()
    if mode == 'update':
        ocr._write_presets(root, [old])
    script = '''
import json, os, sys
from pathlib import Path
from carr_library.extract import ocr_languages as ocr
original = os.replace
point = sys.argv[2]
def crash(source, target):
    if point == 'after-replace':
        original(source, target)
    os._exit(73)
ocr.os.replace = crash
ocr._write_presets(Path(sys.argv[1]), json.loads(sys.argv[3]))
'''
    env = os.environ.copy()
    source_root = str(Path(ocr.__file__).resolve().parents[2])
    env['PYTHONPATH'] = source_root + os.pathsep + env.get('PYTHONPATH', '')
    proc = subprocess.run([sys.executable, '-c', script, str(root), point,
                           json.dumps([new], ensure_ascii=True)], env=env, timeout=30)
    assert proc.returncode == 73
    expected = (new,) if point == 'after-replace' else (old,) if mode == 'update' else ()
    assert ocr.load_presets(root) == expected
    assert (other / ocr.PRESET_FILE).read_bytes() == other_bytes
    ocr._write_presets(root, [new])
    assert ocr.load_presets(root) == (new,)
    assert (other / ocr.PRESET_FILE).read_bytes() == other_bytes


def test_real_isolated_three_model_inventory(tmp_path):
    import re
    exe = shutil.which('tesseract')
    if exe is None:
        pytest.skip('Tesseract not installed')
    report = subprocess.run([exe, '--list-langs'], check=True, capture_output=True,
                            timeout=30).stdout.decode('utf-8')
    header = re.search(r'^List of available languages in "([^"\r\n]+)"', report)
    assert header is not None
    source = Path(header[1])
    codes = ('eng', 'ukr', 'slk')
    if any(not (source / (code + '.traineddata')).is_file() for code in codes):
        pytest.skip('The local engine does not have all three test models')
    root = tmp_path / 'Моделі č. 3'
    root.mkdir()
    for code in codes:
        shutil.copyfile(source / (code + '.traineddata'), root / (code + '.traineddata'))
    isolated = subprocess.run([exe, '--tessdata-dir', '.', '--list-langs'], cwd=root,
                              check=True, capture_output=True, timeout=30).stdout.decode('utf-8')
    assert set(ocr.parse_language_report(isolated)) == set(codes)


@pytest.mark.parametrize('order', ORDERS)
@pytest.mark.parametrize('shape', SHAPES, ids=['legacy', 'auto', 'fast', 'best-auto'])
def test_public_preset_roundtrip_is_library_local(tmp_path, order, shape):
    first = tmp_path / 'Бібліотека А'
    second = tmp_path / 'Knižnica B'
    first.mkdir()
    second.mkdir()
    name = 'Мовний профіль'
    config = SimpleNamespace(languages=order, orientation=True, model_policy='default', **shape)
    other = SimpleNamespace(languages='eng', orientation=False, model_policy='default')
    ocr.store_preset(first, name, config)
    ocr.store_preset(second, name, other)
    expected_other = ocr.load_presets(second)
    original_other = (second / ocr.PRESET_FILE).read_bytes()
    assert ocr.load_presets(first) == (preset(order, shape, name),)
    with pytest.raises(FileExistsError):
        ocr.store_preset(first, name.upper(), other)
    assert ocr.load_presets(first) == (preset(order, shape, name),)
    ocr.store_preset(first, name.upper(), other, replace=True)
    assert ocr.load_presets(first) == (dict(name=name.upper(), languages='eng', orientation=False,
                                             model_policy='default'),)
    ocr.delete_preset(first, name)
    assert ocr.load_presets(first) == ()
    with pytest.raises(ocr.OcrLanguageError):
        ocr.delete_preset(first, name)
    assert ocr.load_presets(second) == expected_other
    assert (second / ocr.PRESET_FILE).read_bytes() == original_other
    assert not list(first.glob('.ocr-language-presets-*.tmp'))
    assert not list(second.glob('.ocr-language-presets-*.tmp'))


def test_public_preset_writer_contention_preserves_other_library(tmp_path):
    import sys
    from carr_library.ingest.writer_guard import exclusive_writer
    first = tmp_path / 'Бібліотека з блокуванням'
    second = tmp_path / 'Друга бібліотека'
    first.mkdir()
    second.mkdir()
    config = SimpleNamespace(languages='ukr+eng', orientation=False, model_policy='default')
    ocr.store_preset(first, 'Старий', config)
    original = (first / ocr.PRESET_FILE).read_bytes()
    code = '''
import sys
from pathlib import Path
from types import SimpleNamespace
from carr_library.extract import ocr_languages as ocr
from carr_library.ingest.writer_guard import WriterBusy
config = SimpleNamespace(languages='slk', orientation=False, model_policy='default')
try:
    ocr.store_preset(Path(sys.argv[1]), 'Новий', config)
except WriterBusy:
    pass
else:
    raise AssertionError('The occupied writer root admitted a second writer')
ocr.store_preset(Path(sys.argv[2]), 'Інший', config)
'''
    env = os.environ.copy()
    env['PYTHONPATH'] = str(Path(ocr.__file__).resolve().parents[2]) + os.pathsep + env.get('PYTHONPATH', '')
    with exclusive_writer(first):
        proc = subprocess.run([sys.executable, '-c', code, str(first), str(second)],
                              capture_output=True, env=env, timeout=30)
        assert proc.returncode == 0, proc.stderr.decode('utf-8', 'replace')
        assert (first / ocr.PRESET_FILE).read_bytes() == original
    assert ocr.load_presets(second)[0]['languages'] == 'slk'
    ocr.store_preset(first, 'Новий', config)
    assert len(ocr.load_presets(first)) == 2
