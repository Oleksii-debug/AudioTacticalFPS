from contextlib import contextmanager
from hashlib import sha256
import os
import pytest
from carr_library.ingest import streamed_text as text
from carr_library.ingest.source_profiles import LargeTextProfile

pytestmark = pytest.mark.skipif(os.name != "posix", reason="POSIX open-file mutation; Windows denies concurrent writer sharing")

@pytest.mark.parametrize('profile', [text.TextProfile(), LargeTextProfile()], ids=['v1','v2'])
@pytest.mark.parametrize('mutation', ['grow', 'shrink'])
def test_real_file_size_changes(tmp_path, monkeypatch, profile, mutation):
    path = tmp_path / 'Ґанок.txt'
    raw = 'Ґанок ľšč'.encode()
    path.write_bytes(raw)
    original_reader = text.verified_reader
    @contextmanager
    def mutate_reader(*args, **kwargs):
        with original_reader(*args, **kwargs) as stream:
            if mutation == 'grow':
                with path.open('ab') as out:
                    out.write(b'x' * (2 * text.BLOCK_BYTES))
            else:
                with path.open('r+b') as out:
                    out.truncate(len('Ґ'.encode()))
            yield stream
    monkeypatch.setattr(text, 'verified_reader', mutate_reader)
    delivered, summary = [], {}
    with pytest.raises(ValueError, match='changed while it was read'):
        for f in text.fragments(path, profile, _summary=summary):
            delivered.append(f.text)
    assert summary == {}
    assert len(delivered) == 0
    monkeypatch.setattr(text, 'verified_reader', original_reader)
    path.write_bytes(raw)
    assert text.inspect_text(path, profile).digest == sha256(raw).hexdigest()
