"""Bound cancellation latency during review of exact measured PCM mappings."""
from types import SimpleNamespace
from threading import Event

import pytest
from carr_library.audio import measured_audio


@pytest.mark.parametrize('boundary', ['window-scan', 'expired-cursor', 'encode', 'normal'])
@pytest.mark.parametrize('count', [4, 4096])
def test_measured_mapping_cancellation(monkeypatch, boundary, count):
    stopped = Event()
    accessed_after_stop = []
    frame_count = count * 2
    rate = 8000
    # Keep every line in the first part, then exhaust all expired windows in
    # the second part. The larger fixture uses exactly 1024 ms per part.
    maximum_ms = frame_count * 1000 // rate
    assert maximum_ms * rate // 1000 == frame_count

    class Row(dict):
        end_reads = 0

        def __getitem__(self, key):
            if stopped.is_set():
                accessed_after_stop.append(key)
            result = super().__getitem__(key)
            if super().__getitem__('line') == '0':
                if key == 'kind' and boundary == 'window-scan':
                    stopped.set()
                if key == 'end_frame':
                    self.end_reads += 1
                    if self.end_reads == 3 and boundary == 'expired-cursor':
                        stopped.set()
            return result

    rows = [Row(kind='line', scene='scene', line=str(i), start_frame=i*2,
                end_frame=(i+1)*2, source_start=i, source_end=i+1)
            for i in range(count)]
    source = {'project_sha256': 'p', 'source_script_sha256': 's', 'book': {'part': {'start': 0}}}
    project = SimpleNamespace(sample_rate=rate, title='Book', source_sha256='s', to_dict=lambda: {})
    pcm = {'sample_rate': rate, 'frames': frame_count * 2}
    monkeypatch.setattr(measured_audio, 'options', lambda ms, template: (
        ms, SimpleNamespace(title=lambda index, *_: f'Part {index}')))
    monkeypatch.setattr(measured_audio, 'source_proof', lambda *args: None)
    monkeypatch.setattr(measured_audio, '_pcm', lambda value: value)
    monkeypatch.setattr(measured_audio, '_segments', lambda *args: (None, rows, pcm['frames'] / rate))
    monkeypatch.setattr(measured_audio, 'digest', lambda value: 'p')
    original_encode = measured_audio.encode

    def encode(value):
        encoded = original_encode(value)
        if boundary == 'encode':
            stopped.set()
        return encoded

    monkeypatch.setattr(measured_audio, 'encode', encode)

    def check():
        if stopped.is_set():
            raise measured_audio.PublicationCancelled('stop')

    def review():
        return measured_audio.content_review(project, {}, source, pcm, maximum_ms, '{index}', check)

    if boundary == 'normal':
        content = review()
        assert len(content['parts']) == 2
        assert [p['frames'] for p in content['parts']] == [frame_count, frame_count]
        assert len(content['parts'][0]['source_lines']) == count
        assert content['parts'][1]['source_lines'] == []
    else:
        with pytest.raises(measured_audio.PublicationCancelled, match='stop'):
            review()
        assert stopped.is_set()
        assert accessed_after_stop == []
