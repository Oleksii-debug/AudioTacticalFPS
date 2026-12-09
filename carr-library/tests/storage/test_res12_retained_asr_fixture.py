"""Genuine supplied-ASR data admission in the existing complete typed graph.

Other model peers here are the original synthetic fixtures. Actual HyMT/Piper/
OCR inference is qualified separately by the opt-in native diagnostic.
"""
import pytest

from scripts.qualification.res12 import retained_model_graph as retained
from tests.storage.test_backup_unified_audio import combined
from tests.storage.test_res12_real_complete_graph import _check_complete_graph


@pytest.mark.parametrize('route', ['direct', 'protected'])
def test_saved_supplied_completion_survives_complete_graph(combined, tmp_path, route):
    app, *_ = combined
    before = retained.admit_asr(app.root)
    _check_complete_graph(combined, tmp_path, route)
    assert retained.verify_asr(tmp_path / 'new-library') == before


def test_changed_packet_is_refused_before_any_owned_job_write(tmp_path, monkeypatch):
    source = retained.ROOT / 'tests/fixtures/res12_retained_asr_uk.zip'
    modified = tmp_path / 'source/tests/fixtures/res12_retained_asr_uk.zip'
    modified.parent.mkdir(parents=True)
    raw = bytearray(source.read_bytes())
    raw[len(raw) // 2] ^= 1
    modified.write_bytes(raw)
    monkeypatch.setattr(retained, 'ROOT', tmp_path / 'source')
    library = tmp_path / 'library'
    library.mkdir()
    with pytest.raises(AssertionError):
        retained.admit_asr(library)
    assert list(library.iterdir()) == []
