"""Settle exact retained owners before UI/CLI voice-operation scopes unwind."""
from dataclasses import dataclass

from .cleanup import AudioCleanupPending, wait_for_cleanup


@dataclass(frozen=True)
class CommittedVoiceOutcome:
    result: dict
    cancelled: bool = False

    @property
    def status(self):
        return 'review_required'


def committed_voice_result(error):
    """Read a proved outcome without interpreting an unconfirmed error as success."""
    seen, queue = set(), [error]
    while queue:
        current = queue.pop(0)
        if id(current) in seen:
            continue
        seen.add(id(current))
        result = getattr(current, 'result', None)
        if result is None:
            result = getattr(current, 'committed_result', None)
        convert = getattr(result, 'to_dict', None)
        if callable(convert):
            result = convert()
        if isinstance(result, dict):
            return dict(result)
        for nested in (current.__cause__, current.__context__):
            if nested is not None:
                queue.append(nested)
    return None

def settled_voice_call(operation, *, on_status=None):
    """Run on the owned worker; keep its enclosing leases until actual cleanup."""
    try:
        return operation()
    except BaseException as failure:
        pending, seen, queue = [], set(), [failure]
        while queue:
            error = queue.pop()
            if id(error) in seen:
                continue
            seen.add(id(error))
            if isinstance(error, AudioCleanupPending):
                pending.append(error)
            for nested in (error.__cause__, error.__context__):
                if nested is not None:
                    queue.append(nested)
        interrupted = None
        owners = set()
        for error in pending:
            if id(error.cleanup_owner) in owners:
                continue
            owners.add(id(error.cleanup_owner))
            if on_status is not None:
                try:
                    on_status('Waiting for the exact retained voice worker or player to close.')
                except Exception:
                    pass
            try:
                wait_for_cleanup(error)
            except (KeyboardInterrupt, SystemExit) as exc:
                if interrupted is None:
                    interrupted = exc
        if interrupted is not None:
            result = committed_voice_result(failure)
            if result is not None:
                interrupted.committed_result = result
            raise interrupted from failure
        raise
