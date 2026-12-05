import hashlib,json
from pathlib import Path
import sys
import pytest
output, suite = sys.argv[1:]
class Capture:
    def pytest_collection_finish(self, session):
        rows = []
        for item in session.items:
            name = item.nodeid
            value = (name + ' (teardown)').replace('\x00', '(null)')
            rows.append(dict(test_function=name.partition('[')[0], nodeid_prefix=name[:240], nodeid_sha256=hashlib.sha256(name.encode()).hexdigest(), nodeid_utf16_units=len(name.encode('utf-16-le',errors='surrogatepass'))//2, windows_assignment_units_with_nul=len(('PYTEST_CURRENT_TEST='+value).encode('utf-16-le',errors='surrogatepass'))//2+1))
        Path(output).write_text(json.dumps(rows,ensure_ascii=True,indent=2)+'\n')
raise SystemExit(pytest.main(['--collect-only','-qq','-p','no:cacheprovider','-o','addopts=','--',suite],plugins=[Capture()]))
