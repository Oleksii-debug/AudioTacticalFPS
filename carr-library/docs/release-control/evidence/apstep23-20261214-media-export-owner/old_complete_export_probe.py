import hashlib,importlib,json,os
from pathlib import Path
import pytest
from carr_library.application import LibraryApp
from carr_library.audio.media_conversion import MediaConversionService
from carr_library.audio.runtime import resolve_ffmpeg
from carr_library.library_backup import restore_backup,verify_backup
from carr_library.operations.broker import ResourceBroker
from carr_library.operations.models import ResourceLimits
_check_res08_export_review_owner = importlib.import_module(
    os.environ.get('RES08_EXPORT_TEST_MODULE', 'tests.ui.test_media_conversion')
)._check_res08_export_review_owner

@pytest.mark.parametrize('language,boundary,case', [
    ('en','modal-service','combined-en-stop-lookup'),
    ('uk','admission-definition','combined-uk-worker-remove'),
    ('en','arrival-service','combined-en-worker-lookup'),
    ('uk','report-service','combined-uk-stop-remove'),
])
def test_restored_export(tmp_path,monkeypatch,language,boundary,case):
    root=Path(os.environ['RES08_OLD_COMPLETE_ROOT'])/case
    archive=root/'final-snapshot'
    expected=json.loads((root/'receipt.json').read_text(encoding='utf-8'))['backup_receipt']
    def inventory(root):
        return {p.relative_to(root).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in root.rglob('*') if p.is_file()}
    before=inventory(archive)
    verify_backup(archive,expected)
    app=LibraryApp(restore_backup(archive,tmp_path/'restored',expected))
    broker=ResourceBroker.for_app(app.root,limits=ResourceLimits(cpu_slots=2,memory_bytes=1024**3,disk_bytes=256*1024**2,min_free_disk_bytes=0))
    service=MediaConversionService(app.root,ffmpeg=resolve_ffmpeg(),broker=broker)
    _check_res08_export_review_owner(app,service,broker,tmp_path,monkeypatch,language,boundary)
    assert inventory(archive)==before
