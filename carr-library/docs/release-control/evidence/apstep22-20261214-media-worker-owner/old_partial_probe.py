"""Independent old partial-media snapshot replay of the saved-review worker guard."""
import hashlib
import importlib
import json
import os
from pathlib import Path
import struct
import wave
import pytest
from carr_library.application import LibraryApp
from carr_library.audio.media_conversion import MediaConversionService
from carr_library.audio.media_types import ConversionAllowance, ConversionPreset, MediaChoice
from carr_library.audio.runtime import resolve_ffmpeg
from carr_library.library_backup import restore_backup, verify_backup
from carr_library.operations.broker import ResourceBroker
from carr_library.operations.models import ResourceLimits
check = importlib.import_module(os.environ.get('RES08_TEST_MODULE', 'tests.ui.test_media_conversion'))._check_res08_worker_review_owner


def inventory(root):
    return {p.relative_to(root).as_posix():hashlib.sha256(p.read_bytes()).hexdigest()
            for p in root.rglob('*') if p.is_file()}

@pytest.mark.parametrize('language,operation,boundary,case', [
    ('en','run','service','exact-stop-lookup'),
    ('uk','run','definition','exact-worker-remove'),
    ('en','verify','definition','exact-worker-lookup'),
    ('uk','verify','service','exact-stop-remove'),
])
def test_old_partial_snapshot(tmp_path, monkeypatch, language, operation, boundary, case):
    root = Path(os.environ['RES08_OLD_PARTIAL_ROOT']) / case
    previous = json.loads((root/'setup.json').read_text(encoding='utf-8'))
    archive = root/'snapshot'
    before = inventory(archive)
    assert before == previous['archive_inventory']
    verify_backup(archive, previous['backup_receipt'])
    app = LibraryApp(restore_backup(archive, tmp_path/'restored', previous['backup_receipt']))
    broker = ResourceBroker.for_app(app.root, limits=ResourceLimits(cpu_slots=2,
        memory_bytes=1024**3, disk_bytes=256*1024**2, min_free_disk_bytes=0))
    service = MediaConversionService(app.root, ffmpeg=resolve_ffmpeg(), broker=broker)
    assert service.verify(previous['job']) == previous['first_summary']
    assert inventory(service.root/previous['job']/'results/000001') == previous['first_inventory']
    path = tmp_path/'Інший Ω.wav'
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((1,2,24000,0,'NONE','not compressed'))
        stream.writeframes(struct.pack('<h',4000)*1200)
    item = service.inspect([path])[0]
    other = service.prepare([MediaChoice(item,item.streams[0].index,ConversionPreset())],
        allowance=ConversionAllowance(disk_bytes=32*1024**2))
    assert service.run(other)['status'] == 'complete'
    check(app, service, broker, tmp_path, monkeypatch, language, operation, boundary)
    assert inventory(archive) == before
    assert inventory(service.root/previous['job']/'results/000001') == previous['first_inventory']
