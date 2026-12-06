"""Completion-aware saving for registered desktop drafts; no GUI dependency."""
from dataclasses import dataclass
from collections import deque

from .studio_dialog_language import dialog_translator


_SAVE_UK = {
    'An operation is running. Wait for completion or cancel it before saving.': 'Операція триває. Дочекайтеся її завершення або скасуйте її, перш ніж зберігати зміни.',
    'All changes in the main window are already saved. Open editors have their own Save command.': 'Усі зміни в головному вікні вже збережено. Відкриті редактори мають власну команду збереження.',
    'Save All is already waiting for a durable save result.': 'Команда «Зберегти все» вже очікує підтвердження збереження.',
    'All {count} open drafts saved.': 'Збережено всі відкриті чернетки: {count}.',
    'No unsaved drafts. Completed changes are already stored.': 'Незбережених чернеток немає. Завершені зміни вже збережено.',
    '{count} drafts saved. ': 'Збережено чернеток: {count}. ',
    'Save All cancelled. ': 'Команду «Зберегти все» скасовано. ',
    'No unsaved drafts remain.': 'Незбережених чернеток не залишилося.',
    'Unsaved changes remain: ': 'Залишилися незбережені зміни: ',
    'Research note': 'Дослідницька нотатка',
    'Save All': 'Зберегти все',
    'newer or unsaved edits are retained': 'новіші або незбережені зміни збережено як чернетку',
    'open documents changed during final save verification': 'відкриті документи змінилися під час остаточної перевірки збереження',
    'save completion was not confirmed': 'завершення збереження не підтверджено',
    'save failed; draft retained': 'збереження не вдалося; чернетку залишено',
    'the open document changed during saving': 'відкритий документ змінився під час збереження',
    'The window remains open because a newer Save All superseded the close request.': 'Вікно залишається відкритим, бо новіша команда «Зберегти все» замінила запит на закриття.',
    'The window remains open. ': 'Вікно залишається відкритим. ',
    'The window remains open because newer unsaved changes are retained.': 'Вікно залишається відкритим, бо є новіші незбережені зміни.',
    'The window remains open because saving could not be verified: ': 'Вікно залишається відкритим, бо не вдалося перевірити збереження: ',
    'Waiting for the current saves before closing. A failure or newer edit keeps this window open.': 'Очікуємо завершення поточного збереження перед закриттям. Помилка або новіша зміна залишить вікно відкритим.',
}


def save_translator(owner):
    return dialog_translator(owner, _SAVE_UK)


@dataclass(frozen=True)
class SaveResult:
    saved: bool
    message: str = ''


@dataclass(frozen=True)
class SaveSummary:
    saved: tuple[str, ...]
    remaining: tuple[tuple[str, str], ...]
    cancelled: bool = False

    @property
    def complete(self):
        return not self.remaining and not self.cancelled

    def message(self, *, translate=None):
        # Localize only presentation; the summary remains a durable outcome
        # with unchanged participant labels and raw diagnostic values.
        tr = translate if translate is not None else save_translator(None)
        if self.complete:
            return (tr('All {count} open drafts saved.', count=len(self.saved)) if self.saved else
                    tr('No unsaved drafts. Completed changes are already stored.'))
        prefix = tr('{count} drafts saved. ', count=len(self.saved))
        if self.cancelled:
            prefix += tr('Save All cancelled. ')
        if not self.remaining:
            return prefix + tr('No unsaved drafts remain.')
        return prefix + tr('Unsaved changes remain: ') + '; '.join(
            f'{tr(label)}: {tr(reason)}' for label, reason in self.remaining)


def coordinator_for(window):
    """Find the owning main window's coordinator through native parent links."""
    seen = set()
    while window is not None and id(window) not in seen:
        seen.add(id(window))
        coordinator = getattr(window, '_save_coordinator', None)
        if coordinator is not None:
            return coordinator
        parent = getattr(window, 'GetParent', None)
        window = parent() if callable(parent) else None
    return None


@dataclass(eq=False)
class _Participant:
    label: str
    dirty: object
    save: object
    focus: object
    revision: object = None


def _revision_token(value):
    """Freeze an explicitly pure draft observation without invoking user equality."""
    if type(value) is tuple:
        return (tuple, tuple(_revision_token(item) for item in value))
    if type(value) not in (type(None), bool, int, float, str, bytes):
        raise TypeError('Draft revision must contain only immutable scalar values or tuples.')
    if type(value) is float and value != value:
        raise ValueError('Draft revision cannot contain NaN.')
    return (type(value), value)


class SaveCoordinator:
    """UI-thread coordinator; participant completion must run on that thread.

    A participant calls completion(SaveResult(...)) only after its durable write
    and visible saved baseline are updated. Its dirty predicate remains true
    when newer edits exist. No truthy return value is treated as a completed save.
    """
    def __init__(self):
        self.participants = {}
        self.busy = False
        self._completion_observers = []
        self._save_generation = 0

    def register(self, key, label, *, dirty, save, focus=None, revision=None):
        """Register a draft and, optionally, its side-effect-free revision snapshot.

        Revision reads must never dispatch UI events or call dirty/save handlers.
        Their immutable value must cover pending edits, context and saved baseline.
        Native adapters also include an edit counter, so edit/undo reentry cannot
        reuse a prior observation. Legacy participants retain bounded dirty checks.
        """
        if not isinstance(key, str) or not key or not isinstance(label, str) or not label:
            raise ValueError('A named save participant is required.')
        if not callable(dirty) or not callable(save) or (focus is not None and not callable(focus)):
            raise ValueError('Save participants require callable draft and save handlers.')
        if revision is not None and not callable(revision):
            raise ValueError('Draft revision must be a callable snapshot reader.')
        participant = _Participant(label, dirty, save, focus, revision)
        self.participants[key] = participant

        def unregister():
            if self.participants.get(key) is participant:
                self.participants.pop(key, None)
        return unregister

    def has_unsaved(self):
        """Check current drafts without starting a write or approving a job.

        Validation failures propagate so callers keep the window open.
        """
        snapshot = tuple(self.participants.items())
        generation = self._save_generation
        revisions = {participant: _revision_token(participant.revision())
                     for _, participant in snapshot if participant.revision is not None}
        # A later predicate can dispatch an edit in an earlier draft without
        # changing its registration. Revisit the snapshot in reverse once;
        # never spin waiting for callbacks or UI state to become stable.
        for participants in (snapshot, reversed(snapshot)):
            if any(participant.dirty() for _, participant in participants):
                return True
            # A callback may finish a newer save synchronously. Its clean
            # result cannot authorize a close based on this older observation.
            if (snapshot != tuple(self.participants.items())
                    or self._save_generation != generation):
                return True
        changed = any(_revision_token(participant.revision()) != revision
                      for participant, revision in revisions.items())
        return (changed or snapshot != tuple(self.participants.items())
                or self._save_generation != generation)

    def after_current(self, completed):
        """Observe the active save once; do not start or repeat any write."""
        if not callable(completed):
            raise ValueError('A save completion handler is required.')
        if not self.busy:
            return False
        self._completion_observers.append(completed)
        return True

    def save_all(self, completed, *, cancelled=lambda: False):
        if not callable(completed) or not callable(cancelled):
            raise ValueError('Save completion and cancellation handlers must be callable.')
        if self.busy:
            return False
        self.busy = True
        self._save_generation += 1
        generation = self._save_generation
        pending = deque(self.participants.items())
        # Keep failures by registration identity, not just the reusable key.
        saved, failures = [], {}
        stopped = False
        waiting = False
        draining = False
        finished = False

        def finish():
            nonlocal finished
            if finished:
                return
            finished = True
            # Recheck every live draft, including newly registered documents.
            snapshot = tuple(self.participants.items())
            revisions = {}
            for key, participant in snapshot:
                if participant.revision is not None:
                    try:
                        revisions[(key, participant)] = _revision_token(participant.revision())
                    except Exception as exc:
                        failures.setdefault((key, participant), (participant.label, str(exc)))

            def check_revisions():
                # This final observation invokes only pure snapshot readers.
                # A last dirty/cancellation callback cannot edit an already
                # checked draft and then certify the obsolete clean result.
                for (key, participant), revision in revisions.items():
                    try:
                        changed = _revision_token(participant.revision()) != revision
                    except Exception as exc:
                        failures.setdefault((key, participant), (participant.label, str(exc)))
                    else:
                        if changed:
                            failures.setdefault((key, participant),
                                (participant.label, 'newer or unsaved edits are retained'))

            def check_drafts(participants):
                for key, participant in participants:
                    try:
                        dirty = bool(participant.dirty())
                    except Exception as exc:
                        failures.setdefault((key, participant), (participant.label, str(exc)))
                        continue
                    if dirty:
                        failures.setdefault((key, participant), (participant.label, 'newer or unsaved edits are retained'))

            check_drafts(snapshot)
            # A final dirty predicate may pump UI events and receive Stop.
            # Preserve a confirmed complete write, but do not report an
            # unconfirmed/no-write or incomplete transaction as uncancelled.
            if not stopped and (not saved or failures
                                or snapshot != tuple(self.participants.items())):
                stop_requested()
            # Either the final predicate or cancellation callback can edit a
            # previously checked draft. One reverse pass observes that edit
            # without dispatching another write or an unbounded retry loop.
            if snapshot == tuple(self.participants.items()):
                check_drafts(reversed(snapshot))
            check_revisions()
            # The reverse sweep can itself dispatch Stop after an earlier
            # negative probe. Recheck incomplete/no-write results, but keep
            # the confirmed durable-write precedence for a clean summary.
            if not stopped and (not saved or failures
                    or snapshot != tuple(self.participants.items())):
                stop_requested()
                # Legacy drafts have no pure revision token. Recheck them
                # once if the last callback could otherwise certify a stale
                # clean result; never dispatch another write or spin.
                if not failures and snapshot == tuple(self.participants.items()):
                    check_drafts((key, participant) for key, participant in snapshot
                                 if participant.revision is None)
                check_revisions()
            if snapshot != tuple(self.participants.items()):
                failures.setdefault((None, None), ('Save All', 'open documents changed during final save verification'))
            observers, self._completion_observers = self._completion_observers, []
            self.busy = False
            # A late stop cannot undo already confirmed durable writes.
            # Keep cancellation when work remains or no write was confirmed.
            summary = SaveSummary(tuple(saved), tuple(failures.values()),
                                  stopped and (bool(failures) or not saved))
            # One failed UI notification must not strand another pending close
            # or suppress focus recovery. Preserve the first error for callers
            # without changing the already established durable save summary.
            notification_error = None
            for notify in (completed, *observers):
                try:
                    notify(summary)
                except Exception as exc:
                    if notification_error is None:
                        notification_error = exc
            # A late reply belongs to its original registration, not a new
            # document that happens to reuse the same key. Focus only a live
            # failed registration after both completion and close observers.
            for key, participant in failures:
                # A notification or focus callback may start another save,
                # even one that finishes synchronously. Its result owns focus.
                if self._save_generation != generation:
                    break
                if participant is None or self.participants.get(key) is not participant:
                    continue
                if participant.focus is None:
                    continue
                try:
                    participant.focus()
                except Exception:
                    continue
                break
            if notification_error is not None:
                raise notification_error

        def dispatch(key, participant):
            nonlocal waiting
            waiting = True
            replied = False

            def receive(result):
                nonlocal replied, waiting
                if replied or finished:
                    return
                replied = True
                waiting = False
                if (not isinstance(result, SaveResult) or type(result.saved) is not bool
                        or not isinstance(result.message, str)):
                    failures[(key, participant)] = (participant.label, 'save completion was not confirmed')
                elif not result.saved:
                    failures[(key, participant)] = (participant.label, result.message or 'save failed; draft retained')
                else:
                    saved.append(participant.label)
                advance()

            try:
                participant.save(receive)
            except Exception as exc:
                receive(SaveResult(False, str(exc)))

        def stop_requested():
            nonlocal stopped
            try:
                stopped = bool(cancelled())
            except Exception as exc:
                stopped = True
                failures[(None, None)] = ('Save All', f'Cancellation status could not be read: {exc}')
            return stopped

        def advance():
            # A save handler may complete synchronously or asynchronously. The
            # trampoline keeps both paths on one queue without nesting Python
            # calls once per document, including already-clean documents.
            nonlocal draining
            if draining or finished:
                return
            draining = True
            try:
                while not waiting and not finished:
                    if stop_requested():
                        finish()
                        break
                    if not pending:
                        finish()
                        break
                    key, participant = pending.popleft()
                    if self.participants.get(key) is not participant:
                        failures[(key, participant)] = (participant.label, 'the open document changed during saving')
                        continue
                    try:
                        dirty = bool(participant.dirty())
                    except Exception as exc:
                        failures[(key, participant)] = (participant.label, str(exc))
                        continue
                    if dirty:
                        # Recheck Stop and ownership immediately before handing
                        # control to the writer, after potentially reentrant UI
                        # callbacks. Neither callback may authorize a stale write.
                        if stop_requested():
                            finish()
                            break
                        if self.participants.get(key) is not participant:
                            failures[(key, participant)] = (participant.label, 'the open document changed during saving')
                            continue
                        dispatch(key, participant)
            finally:
                draining = False

        advance()
        return True



def defer_close(owner, coordinator, *, close, report, alive, post, event=None):
    """Keep a user close request pending until an active save really finishes.

    UI adapters supply their existing close action and event dispatcher. A
    failed save, newly typed draft or destroyed window never triggers shutdown.
    Forced operating-system shutdown cannot be vetoed by this helper.
    """
    if coordinator is None or not coordinator.busy:
        return False
    if event is not None:
        can_veto = getattr(event, 'CanVeto', None)
        if callable(can_veto) and not can_veto():
            return False
        veto = getattr(event, 'Veto', None)
        if callable(veto):
            veto()
    if getattr(owner, '_save_close_pending', False):
        return True
    owner._save_close_pending = True
    generation = coordinator._save_generation

    def superseded():
        return coordinator._save_generation != generation

    def report_superseded():
        report(save_translator(owner)('The window remains open because a newer Save All superseded the close request.'))

    def finish(summary):
        owner._save_close_pending = False
        if not alive():
            return
        if not summary.complete:
            tr = save_translator(owner)
            report(tr('The window remains open. ') + summary.message(translate=tr))
            return
        if superseded():
            report_superseded()
            return

        def retry():
            if not alive():
                return
            try:
                # The dirty checks can reenter the UI and start another save.
                if coordinator.busy or coordinator.has_unsaved() or coordinator.busy:
                    report(save_translator(owner)('The window remains open because newer unsaved changes are retained.'))
                    return
            except Exception as exc:
                report(save_translator(owner)('The window remains open because saving could not be verified: ') + str(exc))
                return
            if alive():
                if superseded():
                    report_superseded()
                    return
                close()

        post(retry)

    if not coordinator.after_current(finish):
        owner._save_close_pending = False
        return False
    report(save_translator(owner)('Waiting for the current saves before closing. A failure or newer edit keeps this window open.'))
    return True
