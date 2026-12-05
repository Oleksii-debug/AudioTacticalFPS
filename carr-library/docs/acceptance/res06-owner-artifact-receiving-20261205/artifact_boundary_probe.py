"""Real file rewrite with simulated colliding Windows timestamp identities.

This is a portable regression probe, not native Windows qualification.
Run against the complete unmodified base source and the receiver separately.
"""
import hashlib
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace

source = Path(sys.argv[1]).resolve(strict=True)
sys.path.insert(0, str(source))
from carr_library import native_file_metadata
from carr_library.assistant.models import Scope
from carr_library.assistant.service import AssistantService
from carr_library.audio import jobs

assert Path(sys.modules[AssistantService.__module__].__file__).resolve().is_relative_to(source)
jobs.identity_timestamp_ns = lambda info: 1
native_file_metadata.stream_change_time = lambda stream: 1
native_file_metadata.path_change_time = lambda path: 1
original_hash = jobs.sha256_file
state = {'hashed': False, 'changed': False}

def finish_hash(*args, **kwargs):
    result = original_hash(*args, **kwargs)
    state['hashed'] = True
    return result

jobs.sha256_file = finish_hash
with TemporaryDirectory(prefix='assistant-receipt-cbf719-') as name:
    root = Path(name)
    private, output = root / 'private', root / 'output'
    private.mkdir()
    output.mkdir()
    path = output / 'master.wav'
    path.write_bytes(b'1234')
    service = AssistantService.__new__(AssistantService)
    service.app = SimpleNamespace(root=private)

    def observe():
        if state['hashed'] and not state['changed']:
            stamp = path.stat()
            path.write_bytes(b'5678')
            os.utime(path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
            state['changed'] = True
        return False

    error, accepted = None, None
    try:
        accepted = service._artifacts({'artifacts': [str(path)]},
                                     Scope(output_root=output, max_bytes=4), observe)
    except Exception as exc:
        error = {'type': type(exc).__name__, 'message': str(exc)}
    actual = hashlib.sha256(path.read_bytes()).hexdigest()
    print(json.dumps({
        'source': str(source), 'platform': sys.platform, 'python': sys.version,
        'timestamp_identities': 'simulated collision; actual file rewrite and restored mtime',
        'rewrite_performed': state['changed'], 'error': error,
        'accepted': accepted, 'actual_sha256': actual,
        'stale_receipt_accepted': bool(accepted and accepted[0]['sha256'] != actual),
    }, ensure_ascii=False, indent=2))
    if not state['changed']:
        raise SystemExit('Fixture did not reach the actual rewrite.')
    raise SystemExit(0 if error and error['type'] == 'PermissionError' else 1)
