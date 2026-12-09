"""Settle a failed publication acknowledgement from the existing databases."""
import sqlite3


def settle_publication_error(ingest, row, primary, verify):
    """Return a verified committed result, or leave an unpublished error alone.

    Call only for an exception from this run's publish_revision operation,
    after the caller's journal transaction has rolled back. The normal recovery
    validator remains responsible for exact identity, sealed pages, checkpoints
    and catalog integrity. This does not retry publication or trust job.state.
    """
    try:
        # A still-active catalog transaction is not durable publication. In
        # particular, a failed rollback must never become an accepted import.
        if ingest.storage.db.in_transaction:
            raise RuntimeError('Catalog transaction is still active; reopen storage.')
        if ingest.storage.db.execute('SELECT 1 FROM revision WHERE id=?',
                                     (row['id'],)).fetchone() is None:
            return None
        with ingest.transaction():
            current = ingest._job(row['workspace'], row['id'])
            identity = ('id', 'workspace', 'edition', 'asset', 'config', 'count', 'expected_active')
            if any(current[key] != row[key] for key in identity):
                raise ValueError('Import journal identity changed during publication.')
            if not verify():
                raise ValueError('Published import disappeared during recovery.')
            state = ('complete' if ingest._active(row['workspace'], row['edition']) == row['id']
                     else 'superseded')
            ingest._set(row['id'], state)
        result = ingest.inspect(row['workspace'], row['id'])
        if result['state'] != state or result['completed'] != result['total']:
            raise ValueError('Publication recovery receipt changed.')
    except (OSError, sqlite3.Error, ValueError, RuntimeError, KeyError, TypeError) as secondary:
        # Recovery itself can fail before or after its journal COMMIT. Preserve
        # the original publication error and any durable receipt; the caller
        # must not overwrite an uncertain terminal write as failed/cancelled.
        primary.add_note('Import publication recovery could not be completed '
                         f'({type(secondary).__name__}); reopen and inspect the saved source and journal.')
        raise primary from None
    return dict(result, publication_recovered=True, recovered_publication=True,
                message='Import completed; the saved source and progress were verified.')
