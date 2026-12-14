"""Settle SQLite progress-handler cleanup without hiding the primary failure."""

_PROCESS_CONTROL = (KeyboardInterrupt, SystemExit, GeneratorExit)


def clear_progress_handler(db, primary):
    """Remove a progress handler, preserving the active operation failure.

    A cleanup failure is raised when it is the only failure. If the operation
    already failed, ordinary cleanup errors become notes on that primary error.
    A new process-control signal still interrupts an ordinary operation error.
    """
    try:
        db.set_progress_handler(None, 0)
    except BaseException as cleanup:
        if primary is None:
            raise
        if (isinstance(cleanup, _PROCESS_CONTROL)
                and not isinstance(primary, _PROCESS_CONTROL)):
            cleanup.add_note(
                'Catalog operation also failed before progress-handler cleanup: '
                + type(primary).__name__
            )
            raise
        if cleanup is not primary:
            primary.add_note(
                'SQLite progress-handler cleanup also failed: '
                + type(cleanup).__name__
            )
