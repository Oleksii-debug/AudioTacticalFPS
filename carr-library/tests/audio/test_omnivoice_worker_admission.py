"""Synthetic loader subprocess and catalogue regressions; no model inference."""
import hashlib
import io
from pathlib import Path
import subprocess
import sys
import wave

import pytest
from carr_library.audio.kx47_omnivoice import _WORKER, _catalog

LOADER = '''
from pathlib import Path
import numpy as np
class UnifiedVoiceModel:
    def __init__(self, *args, **kwargs):
        Path('initialized').touch()
    def synthesize(self, speaker, language, text, steps):
        Path('request').write_text(language + ':' + text, encoding='utf-8')
        return np.array([-.5, 0, .5]), 24000
    def close(self):
        Path('closed').touch()
'''


def run_worker(tmp_path, data, source=LOADER, expected=None, language='ja'):
    pytest.importorskip('numpy')
    script = tmp_path / 'loader.py'
    script.write_bytes(source.encode('utf-8'))
    digest = hashlib.sha256(script.read_bytes()).hexdigest()
    return subprocess.run([sys.executable, '-I', '-B', '-c', _WORKER,
                           str(script), expected or digest, str(tmp_path), str(tmp_path),
                           'CPU', language, '1', str(tmp_path / 'speech.wav')],
                          input=data, capture_output=True, cwd=tmp_path, timeout=30)


@pytest.mark.parametrize('data', [b'', b'a'*401, b'a'*1601, b'\xff', ('𐀀'*401).encode()])
def test_invalid_text_rejected_before_model_initialization(tmp_path, data):
    result = run_worker(tmp_path, data)
    assert result.returncode != 0
    assert not (tmp_path/'initialized').exists()
    assert not (tmp_path/'speech.wav').exists()


def test_oversized_loader_rejected_even_with_matching_digest(tmp_path):
    source = LOADER + '\n#' + 'x'*(512*1024)
    result = run_worker(tmp_path, b'test', source)
    assert result.returncode != 0
    assert not (tmp_path/'initialized').exists()
    assert not (tmp_path/'speech.wav').exists()


def test_wrong_loader_hash_rejected(tmp_path):
    result = run_worker(tmp_path, b'test', expected='0'*64)
    assert result.returncode != 0
    assert not (tmp_path/'initialized').exists()


@pytest.mark.parametrize('language,text', [('ja','日本語'), ('pl','Zażółć gęślą jaźń'), ('uk','𐀀'*400)])
def test_valid_text_preserves_language_and_wav(tmp_path, language, text):
    result = run_worker(tmp_path, text.encode(), language=language)
    assert result.returncode == 0, result.stderr.decode(errors='replace')
    assert (tmp_path/'request').read_text(encoding='utf-8') == language + ':' + text
    assert (tmp_path/'closed').exists()
    with wave.open(str(tmp_path/'speech.wav'), 'rb') as stream:
        assert (stream.getnchannels(), stream.getsampwidth(), stream.getframerate(), stream.getnframes()) == (1,2,24000,3)


@pytest.mark.parametrize('raw', [b'', b'name\tcode\nEnglish\ten\n', b'language_id\tlanguage_id\nuk\ten\n', b'language_id\n', b'language_id\tname\tname\nen\tEnglish\tEnglish\n', b'language_id\nuk\n' + b'\n'*(128*1024)], ids=['empty','missing-id','duplicate-id','no-rows','duplicate-field','oversized'])
def test_catalog_rejects_missing_ambiguous_or_truncated_input(raw):
    with pytest.raises(ValueError):
        _catalog(io.BytesIO(raw))


def test_valid_catalog_with_bom_and_extra_columns():
    raw = '\ufefflanguage_id\tname\nuk\tУкраїнська\nja\t日本語\npl\tPolski\n'.encode('utf-8')
    assert _catalog(io.BytesIO(raw)) == {'uk','ja','pl'}


def test_catalog_exact_byte_boundary():
    start = b'language_id\nuk\n'
    assert _catalog(io.BytesIO(start+b'\n'*(128*1024-len(start)))) == {'uk'}


@pytest.mark.parametrize('raw', [
    b'language_id\nuk\nuk\n',
    b'language_id\nuk\nUK\n',
    b'language_id\nuk_ua\n',
    b'language_id\nu\n',
    b'language_id\nuk\x00\n',
    b'language_id\n uk\n',
    b'language_id\tname\nuk\n',
    b'language_id\tname\nuk\tUkrainian\textra\n',
    b'language_id\tname\n\tUnnamed\nuk\tUkrainian\n',
    b'language_id\t\nuk\tUkrainian\n',
    b'language_id\tname\nuk\t"unterminated\n',
    b'language_id\nuk-' + b'a'*34 + b'\n',
], ids=['duplicate','case-alias','underscore','short','nul','space','missing-field','extra-field','empty-id','empty-header','unclosed-quote','long-id'])
def test_catalog_rejects_malformed_rows(raw):
    with pytest.raises(ValueError):
        _catalog(io.BytesIO(raw))
