"""Finite pending-import journal merge with immutable checkpoint identities.

The caller supplies independently verified private restored roots. Request and
review files remain typed atomic components; the final complete-backup producer
checks their exact relations to these jobs and the merged catalog.
"""
from contextlib import closing
from hashlib import sha256
from pathlib import Path
import sqlite3

from . import pending_backup
from .backup_files import optional_present
from .backup_merge_catalog import (Table, paired, read_database, conflict_id,
                                   immutable_diff, display_value, MAX_CONFLICTS,
                                   close_merge_database)
from .backup_merge_history import canonical, check_stop, stage_record

TABLES = (
    Table('job', ('id',), ('state', 'error')),
    Table('checkpoint', ('job', 'ordinal')),
)


def ensure_journal(root):
    path = Path(root) / 'imports.sqlite'
    if not optional_present(path):
        with closing(sqlite3.connect(path)) as db:
            db.executescript(pending_backup._SCHEMA)
    return path


def preview(first, second, *, cancelled=lambda: False):
    conflicts, blockers, counts = [], [], {}
    identities = [sha256(), sha256()]
    check_stop(cancelled)
    with close_merge_database(read_database(first), cancelled=cancelled) as a, \
            close_merge_database(read_database(second), cancelled=cancelled) as b:
        for table in TABLES:
            totals = [0, 0, 0]
            for key, left, right in paired(a, b, table, cancelled):
                totals[2] += 1
                for position, row in enumerate((left, right)):
                    if row is not None:
                        totals[position] += 1
                        identities[position].update(canonical([table.name, row]))
                if left is None or right is None or left == right:
                    continue
                if len(conflicts) + len(blockers) >= MAX_CONFLICTS:
                    raise ValueError('Too many pending-import conflicts for one merge review.')
                item = {'id': conflict_id('pending', table.name, key), 'kind': 'pending',
                    'label': 'Pending ' + table.name + ': ' + ' / '.join(map(str, key)),
                    'first_sha256': sha256(canonical(left)).hexdigest(),
                    'second_sha256': sha256(canonical(right)).hexdigest()}
                changed = immutable_diff(table, left, right)
                if changed:
                    blockers.append(dict(item, reason='Contradictory immutable pending identity: ' + ', '.join(changed)))
                else:
                    for side, row in (('first', left), ('second', right)):
                        item[side + '_preview'] = {name: display_value(row[name])
                            for name in table.mutable if left[name] != right[name]}
                    conflicts.append(item)
            counts[table.name] = dict(zip(('first', 'second', 'merged'), totals))
    check_stop(cancelled)
    return {'conflicts': conflicts, 'blockers': blockers, 'tables': counts,
        'first_sha256': identities[0].hexdigest(), 'second_sha256': identities[1].hexdigest()}


def merge(first, second, destination, decisions, *, history_directory, cancelled=lambda: False):
    lost = []
    with closing(read_database(first)) as a, closing(read_database(second)) as b, \
            closing(sqlite3.connect(destination)) as target:
        target.executescript(pending_backup._SCHEMA)
        target.execute('PRAGMA foreign_keys=ON')
        target.set_progress_handler(lambda: int(bool(cancelled())), 10000)
        try:
            with target:
                for table in TABLES:
                    for key, left, right in paired(a, b, table, cancelled):
                        selected = left if left is not None else right
                        if left is not None and right is not None and left != right:
                            if immutable_diff(table, left, right):
                                raise ValueError('Contradictory immutable pending identity.')
                            choice = decisions[conflict_id('pending', table.name, key)]
                            selected = left if choice == 'first' else right
                            losing = right if choice == 'first' else left
                            lost.append(stage_record(history_directory,
                                'imports.sqlite / ' + table.name + ': ' + ' / '.join(map(str, key)),
                                'second' if choice == 'first' else 'first', 'component',
                                {'table': table.name, 'key': list(key), 'record': losing}))
                        names = tuple(selected)
                        target.execute('INSERT INTO ' + table.name + '(' + ','.join(names) + ') VALUES('
                            + ','.join('?' for _ in names) + ')', tuple(selected[name] for name in names))
                if target.execute('PRAGMA foreign_key_check').fetchone():
                    raise ValueError('Merged pending journal has a broken job reference.')
        except sqlite3.Error:
            check_stop(cancelled)
            raise
        finally:
            target.set_progress_handler(None, 0)
    check_stop(cancelled)
    return lost
