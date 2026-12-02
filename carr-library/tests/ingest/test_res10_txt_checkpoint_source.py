"""Ordinary TXT checkpoints must remain exact, including on resume."""
from contextlib import closing
import json
from hashlib import sha256
import os
import subprocess
import sys
import unicodedata

import pytest
from carr_library.catalog.intake import snapshot
from carr_library.catalog.membership import Catalog
from carr_library.ingest.pipeline import Ingest, IngestError, canonical, digest
from carr_library.storage.revisions import Storage


SOURCES = [
    ('uk', 'Ґанок і їжак\r\nПерша строфа.\fДруга строфа\r\nкінцева.\f'),
    ('mixed', '\ufeffČítanie ґанок é e\u0301\r\n\f\fДругий рядок\tта слова.'),
    ('unicode', 'Żółć café ї\r\n𐍈\fДжерело\r\nСторінка\fКінець'),
]


def create_input(tmp_path, text):
    root = tmp_path / 'Бібліотека č'; root.mkdir()
    name = 'оригінал ґ.txt'
    source = root / name
    source.write_bytes(text.encode('utf-8'))
    db_path = tmp_path / 'catalog.sqlite'
    journal = tmp_path / 'journal.sqlite'
    asset = snapshot(root, name)
    with closing(Storage(db_path, schema_version=5)) as storage:
        with storage.transaction():
            storage.db.execute('INSERT INTO workspace VALUES(?)', ('ws',))
            storage.db.execute('INSERT INTO workspace_meta(workspace,name) VALUES(?,?)', ('ws', 'Library'))
            catalog = Catalog(storage.db, 'ws')
            catalog.add_work('work', 'Title')
            catalog.add_edition('edition', 'work', asset.manifest())
            catalog.create_collection('collection', 'Collection')
            catalog.assign('collection', 'edition')
        with closing(Ingest(journal, storage)) as ingest:
            job = ingest.start('ws', 'edition', root, name)
    return root, name, db_path, journal, job


def mutate(record, mode):
    if mode == 'replace':
        record['raw_text'] += ' стороння вставка'
    elif mode == 'newline':
        record['raw_text'] = record['raw_text'].replace('\r\n', '\n')
    elif mode == 'case':
        record['raw_text'] = record['raw_text'].upper()
    elif mode == 'prefix':
        record['raw_text'] = ' ' + record['raw_text']
    elif mode == 'method':
        record['provenance']['method'] = 'native'
    elif mode == 'status':
        record['status'] = 'blank'
    elif mode == 'blocks':
        record['blocks'] = [{'raw': 'fabricated'}]
    elif mode == 'warning':
        record['warnings'] = ['fabricated']
    elif mode == 'field':
        record['provenance']['unapproved'] = True
    elif mode == 'locator_type':
        record['printed_label_verified'] = 0
    elif mode == 'nfd':
        record['raw_text'] = unicodedata.normalize('NFD', record['raw_text'])
    return record


@pytest.mark.parametrize('label,text', SOURCES)
@pytest.mark.parametrize('mode', ['replace', 'newline', 'case', 'prefix', 'method', 'status', 'blocks', 'warning', 'field', 'locator_type', 'nfd'])
@pytest.mark.parametrize('complete_checkpoints', [False, True])
def test_rehashed_checkpoint_cannot_publish(tmp_path, label, text, mode, complete_checkpoints):
    root, name, db_path, journal, job = create_input(tmp_path, text)
    original = (root / name).read_bytes()
    with closing(Storage(db_path, schema_version=5)) as storage:
        with closing(Ingest(journal, storage)) as ingest:
            ingest.run('ws', job, root, name, max_steps=3 if complete_checkpoints else 1)
            row = ingest.db.execute('SELECT payload FROM checkpoint WHERE job=? AND ordinal=1', (job,)).fetchone()
            modified = canonical(mutate(json.loads(row[0]), mode))
            assert modified != row[0]
            with ingest.transaction():
                ingest.db.execute('UPDATE checkpoint SET payload=?, digest=? WHERE job=? AND ordinal=1',
                                  (modified, digest(modified), job))
        with closing(Ingest(journal, storage)) as reopened:
            with pytest.raises(IngestError, match='exact original bytes'):
                reopened.run('ws', job, root, name)
            assert reopened.inspect('ws', job)['state'] == 'failed'
            assert reopened.db.execute('SELECT payload FROM checkpoint WHERE job=? AND ordinal=1', (job,)).fetchone()[0] == modified
        for table in ('revision','page','sealed','active','indexed','import_publication'):
            assert storage.db.execute(f'SELECT count(*) FROM {table}').fetchone()[0] == 0
        storage.check()
    assert (root / name).read_bytes() == original


@pytest.mark.parametrize('label,text', SOURCES)
@pytest.mark.parametrize('mode', ['method','status','blocks','warning','field','locator_type'])
def test_rehashed_metadata_cannot_pass_completed_replay(tmp_path, label, text, mode):
    root, name, db_path, journal, job = create_input(tmp_path, text)
    with closing(Storage(db_path, schema_version=5)) as storage:
        with closing(Ingest(journal, storage)) as ingest:
            assert ingest.run('ws', job, root, name)['state'] == 'complete'
            row = ingest.db.execute('SELECT payload FROM checkpoint WHERE job=? AND ordinal=1', (job,)).fetchone()
            changed = canonical(mutate(json.loads(row[0]), mode))
            with ingest.transaction():
                ingest.db.execute('UPDATE checkpoint SET payload=?, digest=? WHERE job=? AND ordinal=1', (changed, digest(changed), job))
        with closing(Ingest(journal, storage)) as reopened:
            with pytest.raises(IngestError, match='exact original bytes'):
                reopened.run('ws', job, root, name)
        assert storage.db.execute('SELECT count(*) FROM revision').fetchone()[0] == 1
        assert [r[0] for r in storage.db.execute('SELECT raw FROM page ORDER BY ordinal')] == text.removeprefix('\ufeff').split('\f')
        storage.check()


@pytest.mark.parametrize('label,text', SOURCES)
@pytest.mark.parametrize('cut', [1,2,3])
def test_cancel_resume_exact_source(tmp_path, label, text, cut):
    root, name, db_path, journal, job = create_input(tmp_path, text)
    expected = text.removeprefix('\ufeff').split('\f')
    with closing(Storage(db_path, schema_version=5)) as storage:
        with closing(Ingest(journal, storage)) as ingest:
            ingest.run('ws', job, root, name, max_steps=cut)
            assert ingest.run('ws', job, root, name, cancelled=lambda: True)['state'] == 'cancelled'
        with closing(Ingest(journal, storage)) as reopened:
            reopened.retry('ws', job)
            assert reopened.run('ws', job, root, name)['state'] == 'complete'
            assert reopened.run('ws', job, root, name)['state'] == 'complete'
            assert reopened.inspect('ws', job)['completed'] == len(expected)
        assert [r[0] for r in storage.db.execute('SELECT raw FROM page ORDER BY ordinal')] == expected
        assert storage.db.execute('SELECT count(*) FROM revision').fetchone()[0] == 1
        assert storage.db.execute('SELECT count(*) FROM indexed').fetchone()[0] == len(expected)
        storage.check()
    assert (root / name).read_bytes() == text.encode('utf-8')


@pytest.mark.parametrize('label,text', SOURCES)
@pytest.mark.parametrize('after_commit', [False, True])
def test_real_process_exit_and_retry(tmp_path, label, text, after_commit, source_child_env):
    root, name, db_path, journal, job = create_input(tmp_path, text)
    expected = text.removeprefix('\ufeff').split('\f')
    child = '''
import os,sys
from carr_library.storage.revisions import Storage
from carr_library.ingest.pipeline import Ingest
root,name,db,journal,job,after=sys.argv[1:]
s=Storage(db,schema_version=5)
i=Ingest(journal,s)
original=s.publish_revision
def stop(*a,**kw):
    if after=='1': original(*a,**kw)
    os._exit(73)
s.publish_revision=stop
i.run('ws',job,root,name)
'''
    proc = subprocess.run([sys.executable,'-c',child,str(root),name,str(db_path),str(journal),job,str(int(after_commit))], env=source_child_env, timeout=30)
    assert proc.returncode == 73
    with closing(Storage(db_path, schema_version=5)) as storage:
        assert storage.db.execute('SELECT count(*) FROM revision').fetchone()[0] == int(after_commit)
        with closing(Ingest(journal, storage)) as reopened:
            assert reopened.run('ws', job, root, name)['state'] == 'complete'
            assert reopened.run('ws', job, root, name)['state'] == 'complete'
        assert [r[0] for r in storage.db.execute('SELECT raw FROM page ORDER BY ordinal')] == expected
        assert storage.db.execute('SELECT count(*) FROM revision').fetchone()[0] == 1
        assert storage.db.execute('SELECT count(*) FROM indexed').fetchone()[0] == len(expected)
        storage.check()
    assert (root / name).read_bytes() == text.encode('utf-8')


def test_two_catalogs_bulk_replay(tmp_path):
    """64 distinct source byte sets, two isolated V5 catalogs, two editions per work."""
    corpus = [(f'видання-{i:03d}-ґ.txt',
               f'Ґанок і їжак. Видання {i:03d}\r\nСлова č é e\u0301\fДруга частина {i:03d}.')
              for i in range(64)]
    for scope in ('library-A', 'library-B'):
        folder = tmp_path / scope
        folder.mkdir()
        for name, text in corpus:
            (folder / name).write_bytes(text.encode('utf-8'))
        db_path = folder / 'catalog.sqlite'
        journal = folder / 'journal.sqlite'
        with closing(Storage(db_path, schema_version=5)) as storage:
            with storage.transaction():
                storage.db.execute('INSERT INTO workspace VALUES(?)', (scope,))
                storage.db.execute('INSERT INTO workspace_meta(workspace,name) VALUES(?,?)', (scope, scope))
                catalog = Catalog(storage.db, scope)
                catalog.create_collection('all', 'All editions')
                catalog.create_collection('second', 'Second editions')
                for i, (name, text) in enumerate(corpus):
                    asset = snapshot(folder, name)
                    work = f'work-{i//2:03d}'
                    edition = f'edition-{i:03d}'
                    if i % 2 == 0:
                        catalog.add_work(work, work)
                    catalog.add_edition(edition, work, asset.manifest(), edition=str(1 + i % 2))
                    catalog.assign('all', edition)
                    if i % 2:
                        catalog.assign('second', edition)
            with closing(Ingest(journal, storage)) as ingest:
                jobs = [(name, text, ingest.start(scope, f'edition-{i:03d}', folder, name))
                        for i, (name, text) in enumerate(corpus)]
                for name, text, job in jobs:
                    ingest.run(scope, job, folder, name, max_steps=1)
            with closing(Ingest(journal, storage)) as resumed:
                for name, text, job in jobs:
                    assert resumed.run(scope, job, folder, name)['state'] == 'complete'
                    assert resumed.run(scope, job, folder, name)['state'] == 'complete'
                    rows = storage.db.execute('SELECT raw,physical,printed,verified,digest FROM page WHERE revision=? ORDER BY ordinal', (job,)).fetchall()
                    assert [tuple(row) for row in rows] == [(part, None, None, 0, sha256(part.encode()).hexdigest()) for part in text.split('\f')]
                    assert (folder / name).read_bytes() == text.encode('utf-8')
                assert resumed.db.execute('SELECT count(*) FROM job').fetchone()[0] == 64
                assert resumed.db.execute('SELECT count(*) FROM checkpoint').fetchone()[0] == 128
            assert storage.db.execute('SELECT count(*) FROM revision').fetchone()[0] == 64
            assert storage.db.execute('SELECT count(*) FROM active').fetchone()[0] == 64
            assert storage.db.execute('SELECT count(*) FROM indexed').fetchone()[0] == 128
            assert storage.db.execute('SELECT count(DISTINCT workspace) FROM revision').fetchone()[0] == 1
            assert storage.db.execute('SELECT DISTINCT workspace FROM revision').fetchone()[0] == scope
            assert storage.db.execute('SELECT count(*) FROM catalog_work').fetchone()[0] == 32
            assert storage.db.execute('SELECT count(*) FROM catalog_edition').fetchone()[0] == 64
            storage.check()
    assert len({sha256(text.encode()).hexdigest() for _, text in corpus}) == 64
