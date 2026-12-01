"""Exercise hash vocabulary, exact wheel binding and readable notice screening."""
from copy import deepcopy
import importlib.util
from pathlib import Path
from types import SimpleNamespace

import pytest

spec = importlib.util.spec_from_file_location('res14_hash_builder', Path(__file__).parents[2] / 'packaging/build_windows_bundle.py')
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)

LENGTHS = {'MD5': 32, 'SHA-1': 40, 'SHA-256': 64, 'SHA-384': 96, 'SHA-512': 128,
           'SHA3-256': 64, 'SHA3-384': 96, 'SHA3-512': 128, 'BLAKE2b-256': 64,
           'BLAKE2b-384': 96, 'BLAKE2b-512': 128, 'BLAKE3': 64}
PINS = {'fixture': ('1.0', {'a' * 64, 'b' * 64})}


def inventory(*rows):
    return {'bomFormat': 'CycloneDX', 'specVersion': '1.5', 'components': [
        {'name': 'fixture', 'version': '1.0', 'hashes': list(rows)}]}


@pytest.mark.parametrize('alg,n', LENGTHS.items())
@pytest.mark.parametrize('defect', ['short', 'long', 'nonhex', 'whitespace', 'unicode', 'newline', 'extra_field'])
def test_invalid_hash_record_is_rejected(alg, n, defect):
    digest = 'a' * n
    row = {'alg': alg, 'content': digest}
    if defect == 'short': row['content'] = digest[:-1]
    elif defect == 'long': row['content'] += 'a'
    elif defect == 'nonhex': row['content'] = 'g' + digest[1:]
    elif defect == 'whitespace': row['content'] = ' ' + digest[1:]
    elif defect == 'unicode': row['content'] = 'ａ' + digest[1:]
    elif defect == 'newline': row['content'] += '\n'
    elif defect == 'extra_field': row['unexpected'] = True
    with pytest.raises(ValueError, match='SBOM'):
        builder.validate_runtime_sbom(inventory(row), PINS)


@pytest.mark.parametrize('alg', ['', 'SHA256', 'sha-256', 'SHA-256 ', ' SHA-256', 'SHA-256\n',
                                 'SHA_256', 'sha256', 'SHA-224', 'sha3-256', 'BLAKE2B-256', 'unknown'])
def test_unknown_algorithm_cannot_hide_claim(alg):
    with pytest.raises(ValueError, match='SBOM'):
        builder.validate_runtime_sbom(inventory({'alg': alg, 'content': 'f' * 64}), PINS)


@pytest.mark.parametrize('alg,n', LENGTHS.items())
@pytest.mark.parametrize('upper', [False, True])
def test_valid_digest_spelling_preserves_source_inventory(alg, n, upper):
    digest = ('A' if upper else 'a') * n
    bom = inventory({'alg': alg, 'content': digest})
    original = deepcopy(bom)
    builder.validate_runtime_sbom(bom, PINS)
    assert bom == original


@pytest.mark.parametrize('digest,admitted', [('A' * 64, True), ('a' * 64, True),
                                            ('B' * 64, False), ('b' * 64, False)])
def test_selected_wheel_uses_same_case_independent_hash_authority(digest, admitted):
    bom = inventory({'alg': 'SHA-256', 'content': digest})
    builder.validate_runtime_sbom(bom, PINS)
    path = SimpleNamespace(name='fixture.whl')
    selected = {'fixture': (path, '1.0', None)}
    hashes = {'fixture.whl': 'a' * 64}
    if admitted:
        builder.validate_selected_sbom(bom, selected, hashes)
    else:
        with pytest.raises(ValueError, match='selected wheel'):
            builder.validate_selected_sbom(bom, selected, hashes)


@pytest.mark.parametrize('cp', [*range(0x202a, 0x202f), 0xfffd, *range(0xfdd0, 0xfdf0),
                                *(plane * 0x10000 + tail for plane in range(17) for tail in (0xfffe, 0xffff))])
def test_corrupt_or_direction_overridden_notice_needs_review(cp):
    assert not builder.notice_text_candidate('Permission ' + chr(cp) + ' granted')


@pytest.mark.parametrize('text', ['Permission granted', 'Ліцензія', '\u200fرخصة', '许可证',
                                  'licence\u0301', 'a\u200db', '\u2067رخصة\u2069', '© Permission\nGranted'])
def test_ordinary_multilingual_notices_remain_eligible(text):
    assert builder.notice_text_candidate(text)
