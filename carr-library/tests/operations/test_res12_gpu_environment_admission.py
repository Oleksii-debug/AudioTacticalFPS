"""A restored/queued job must not reserve a device under inherited remapping."""
import pytest

from carr_library.operations.admission import (
    GPU_REMAPPING, generation_request, transcription_request,
)
from carr_library.operations.models import ResourceLimits, ResourceUnavailable


@pytest.fixture
def clean_gpu_environment(monkeypatch):
    for name in GPU_REMAPPING:
        monkeypatch.delenv(name, raising=False)
    return monkeypatch


def request_for(kind, device, root, limits):
    if kind == 'transcription':
        definition = {'settings': {'device': device, 'parallel_files': 1,
            'output_txt': True, 'output_srt': False, 'output_vtt': False,
            'output_json': False}, 'inputs': [{'bytes': 1024}]}
        return transcription_request(definition, root, limits)
    return generation_request(1, root, limits, music_device=device)


@pytest.mark.parametrize('kind', ['transcription', 'generation'])
@pytest.mark.parametrize('name', GPU_REMAPPING)
@pytest.mark.parametrize('value', ['', '1'])
def test_gpu_remapping_is_refused_even_when_empty(
        tmp_path, clean_gpu_environment, kind, name, value):
    limits = ResourceLimits(gpu_devices=(('cuda:0', 1024 ** 3),))
    clean_gpu_environment.setenv(name, value)
    with pytest.raises(ResourceUnavailable, match='remapping'):
        request_for(kind, 'cuda', tmp_path, limits)
    # Removing the inherited setting allows the same declared job and device
    # to be admitted again; no fallback or policy mutation is needed.
    clean_gpu_environment.delenv(name)
    request = request_for(kind, 'cuda', tmp_path, limits)
    assert request.gpu_device == 'cuda:0'
    assert request.gpu_memory_bytes == 1024 ** 3
    assert request.disk_path == tmp_path
    assert limits.gpu_devices == (('cuda:0', 1024 ** 3),)


@pytest.mark.parametrize('kind', ['transcription', 'generation'])
@pytest.mark.parametrize('name', GPU_REMAPPING)
@pytest.mark.parametrize('value', ['', '1'])
def test_explicit_cpu_is_unaffected_by_gpu_environment(
        tmp_path, clean_gpu_environment, kind, name, value):
    limits = ResourceLimits(gpu_devices=(('cuda:0', 1024 ** 3),))
    expected = request_for(kind, 'cpu', tmp_path, limits)
    clean_gpu_environment.setenv(name, value)
    request = request_for(kind, 'cpu', tmp_path, limits)
    assert request == expected
    assert request.gpu_device is None and request.gpu_memory_bytes == 0
