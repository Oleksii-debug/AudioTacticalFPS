"""Run exact replay and retain all imported first-party source file identities."""
import hashlib
import json
from pathlib import Path
import sys
import pytest

root = Path(sys.argv[1]).resolve()
out = Path(sys.argv[2]).resolve()
sys.path.insert(0, str(root))
code = pytest.main(sys.argv[3:])
files = {}
for name, module in tuple(sys.modules.items()):
    if name == 'carr_library' or name.startswith('carr_library.'):
        f = getattr(module, '__file__', None)
        if f:
            path = Path(f).resolve()
            assert path.is_relative_to(root), (name, f)
            b = path.read_bytes()
            files[path.relative_to(root).as_posix()] = hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest()
assert files
out.write_text(json.dumps(files, ensure_ascii=True, indent=2, sort_keys=True)+'\n')
sys.exit(code)
