"""Exercise the shared source-admission cancellation callback, no UI required."""
from hashlib import sha256
from types import SimpleNamespace
import sqlite3

import pytest
from carr_library.application import LibraryApp
from carr_library.ingest.retained_assets import SUFFIXES
from carr_library.storage.revisions import SCHEMA_V5


@pytest.mark.parametrize('mime', ['text/plain','application/pdf',
    'application/vnd.openxmlformats-officedocument.wordprocessingml.document','application/epub+zip'])
def test_ordinary_original_passes_stop_to_resolver(tmp_path,mime):
    payload = b'synthetic source identity, not a document parser test'
    digest = sha256(payload).hexdigest()
    p = tmp_path/(digest + SUFFIXES[mime]); p.write_bytes(payload)
    with sqlite3.connect(':memory:') as db:
        db.executescript(SCHEMA_V5)
        db.execute("INSERT INTO workspace VALUES('a')")
        db.execute("INSERT INTO workspace_meta(workspace,name) VALUES('a','Synthetic')")
        db.execute("INSERT INTO catalog_work VALUES('a','w','Synthetic')")
        db.execute('INSERT INTO catalog_asset VALUES(?,?,?)',(digest,mime,len(payload)))
        db.execute("INSERT INTO catalog_edition VALUES('a','e','w',?,NULL,NULL,NULL)",(digest,))
        identity = SimpleNamespace(workspace='a',edition_id='e',asset_sha256=digest)
        state = {'stop': False}
        def stop(): return state['stop']
        def resolve(value, *, cancelled=lambda:False, profile=None):
            assert value==digest and profile is None
            state['stop'] = True
            if cancelled is stop and cancelled():
                raise InterruptedError('cancelled during resolution')
            pytest.fail('ordinary resolver did not receive the original Stop callback')
        app = SimpleNamespace(_authorize=LibraryApp._authorize,assets=SimpleNamespace(resolve=resolve))
        cache={}
        with pytest.raises(InterruptedError,match='during resolution'):
            LibraryApp._retained_source(app,db,'a',identity,checked_assets=cache,cancelled=stop)
        assert cache=={} and p.read_bytes()==payload
