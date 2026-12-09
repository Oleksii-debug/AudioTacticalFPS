from hashlib import sha256
from types import SimpleNamespace
from pathlib import Path
import pytest
import ukrainian_ocr_quality as quality

@pytest.mark.parametrize('profile', ['historic-fast', 'historic-best'])
@pytest.mark.parametrize('wrong_size', [True, False])
def test_invalid_binary_does_not_reach_native_parser(tmp_path, monkeypatch, profile, wrong_size):
    origin = tmp_path / 'model.traineddata'
    size, _ = quality.HISTORIC_PINS[profile]
    origin.write_bytes(b'\x00' * (1 if wrong_size else size))
    monkeypatch.setattr(quality.subprocess, 'run', lambda *a, **k: pytest.fail('unverified native input'))
    with pytest.raises(ValueError, match='byte length mismatch' if wrong_size else 'LFS SHA256'):
        quality.checked_model(profile, origin, tmp_path / 'staged')
    assert not (tmp_path / 'staged').exists()

@pytest.mark.parametrize('profile', ['historic-fast', 'historic-best'])
def test_valid_digest_binding_and_alphabet_receipt(tmp_path, monkeypatch, profile):
    raw = b'synthetic-model-bytes'
    origin = tmp_path / 'source.traineddata'
    origin.write_bytes(raw)
    monkeypatch.setitem(quality.HISTORIC_PINS, profile, (len(raw), sha256(raw).hexdigest()))
    def extract(command, **kwargs):
        assert Path(command[2]).read_bytes() == raw
        assert kwargs['check'] and kwargs['timeout'] == 30
        Path(command[3]).write_text('2\nҐ synthetic\nґ synthetic\n', encoding='utf-8')
        return SimpleNamespace(returncode=0)
    monkeypatch.setattr(quality.subprocess, 'run', extract)
    staged, record = quality.checked_model(profile, origin, tmp_path / 'staged')
    assert staged.read_bytes() == origin.read_bytes() == raw
    assert record['git_blob'] is None
    assert record['model_sha256'] == record['expected_lfs_sha256'] == sha256(raw).hexdigest()
    assert record['target_membership']['Ґ'] and record['target_membership']['ґ']
    assert record['oem'] == 1 and record['revision'] == quality.HISTORIC_REVISION
