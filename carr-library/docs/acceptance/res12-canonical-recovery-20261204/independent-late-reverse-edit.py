"""Read-only reproduction of a late edit during deferred-close verification.

Run with PYTHONPATH pointing to the candidate carr-library/src directory.
Exit zero means the undesirable close was reproduced, not that it is fixed.
"""
from types import SimpleNamespace

from carr_library.ui.save_all import SaveCoordinator, SaveResult, defer_close


coordinator = SaveCoordinator()
state = SimpleNamespace(first=True, second=False, armed=False, first_reads=0)
owner = SimpleNamespace()
replies, posted, closed, reports, summaries = [], [], [], [], []


def first_dirty():
    if state.armed:
        state.first_reads += 1
        if state.first_reads == 2:
            state.second = True
    return state.first


coordinator.register('first', 'First', dirty=first_dirty, save=replies.append)
coordinator.register('second', 'Second', dirty=lambda: state.second,
                     save=lambda _: None)
assert coordinator.save_all(summaries.append)
assert defer_close(owner, coordinator, close=lambda: closed.append(True),
                   report=reports.append, alive=lambda: True, post=posted.append)
state.first = False
replies.pop()(SaveResult(True))
assert summaries[0].complete and len(posted) == 1
state.armed = True
posted.pop()()
assert state.second and closed == [True]
print('REPRODUCED: deferred close ran while Second retained a new unsaved edit.')
