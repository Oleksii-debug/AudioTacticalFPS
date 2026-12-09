"""Completion-aware queue saves on the existing Audio Studio worker."""
from ..audio.managed import ManagedProjects
from ..audio.playlist import PlaylistStore, QueueChangeCommittedError
from ..audio.playback_processing import PlaybackControls
from .save_all import SaveResult
from .studio_labels import studio_text


class StudioQueue:
    def __init__(self, owner):
        self.owner = owner
        self.library = getattr(getattr(owner, 'parent', None), 'library', None)
        self.key = None
        self.store = self.review = None
        self._save_warning = None
        self.cursor = (None, None, 'not_started')
        self.controls = PlaybackControls()
        self.unregister = lambda: None

    def _text(self, message, **values):
        language = getattr(getattr(self.owner, 'parent', None), 'ui_language', 'en')
        return studio_text(language, message, **values)

    def bind(self):
        controller = self.owner.controller
        key = (controller.project_id, controller.project_path)
        if key != self.key:
            changed = self.key is not None and self.key[0] != key[0]
            self.key, self.store, self.review = key, None, None
            self._save_warning = None
            self.cursor = (None, None, 'not_started')
            self.controls = PlaybackControls()
            if changed:
                self.owner.playback.set_playlist([])
                self.owner._refresh_playback_choices()

    def _current(self):
        if self.owner.closed or (self.library is not None and
                getattr(getattr(self.owner, 'parent', None), 'library', None) is not self.library):
            raise InterruptedError('The library changed. Close this queue window and reopen its saved project.')

    def _bound(self, store, key):
        self._current()
        controller = self.owner.controller
        if (store is None or store is not self.store or key != self.key
                or key != (controller.project_id, controller.project_path)):
            raise InterruptedError('The playback queue project changed. Reopen its saved project.')

    def _bound_cancelled(self, store, key):
        self._bound(store, key)
        return self.owner.cancelled.is_set()

    def _accept_committed(self, error, *, reset=False):
        """Retain an exact receipt without another write or device activation."""
        if (not isinstance(error, QueueChangeCommittedError)
                or error.review.owner is not self.store):
            return False
        try:
            self._bound(error.review.owner, self.key)
        except InterruptedError:
            return False
        self.review = error.review
        self._save_warning = error
        if reset:
            state = error.review.state
            self.cursor = (state.index, state.frame, state.accuracy)
            self.controls = state.controls
        return True

    def _cancelled(self):
        self._current()
        return self.owner.cancelled.is_set()

    def _managed(self):
        self._current()
        controller = self.owner.controller
        if controller.project_path is None:
            if not self.owner.save():
                raise ValueError('Save the current Audio Studio project before retaining a playlist.')
        manager = ManagedProjects(controller.private_root)
        if manager.locate(controller.project_path, controller.project_id) is None:
            raise ValueError('Durable playlists use a saved library project. Save a library copy first.')
        self.bind()
        if self.store is None:
            self.store = PlaylistStore(controller.private_root, controller.project_id)
        return self.store

    def register(self, coordinator):
        def revision():
            # Observation itself is pure: only dirty() may ask the player for
            # a new measured cursor. Snapshot every retained queue field.
            return (self.owner.closed,
                    None if self.key is None else (self.key[0], str(self.key[1])),
                    None if self.review is None else self.review.digest,
                    self.cursor,
                    (self.controls.speed, self.controls.pitch_semitones,
                     self.controls.volume, self.controls.pan),
                    self._save_warning is not None)

        def focus():
            try:
                self._current()
                window = getattr(self.owner, 'dialog', None)
                deleted = getattr(window, 'IsBeingDeleted', None)
                if window is not None and (not bool(window) or
                        (callable(deleted) and deleted())):
                    return
            except (InterruptedError, RuntimeError, ReferenceError):
                return
            self.owner.playlist_choice.SetFocus()
        self.unregister = coordinator.register(
            'studio.queue.' + str(id(self)), self._text('Audio Studio playback queue'),
            dirty=lambda: not self.owner.closed and self.dirty(),
            save=self.save_for_all, focus=focus, revision=revision)

    def observe(self):
        if self.review is None:
            return
        try:
            self._bound(self.store, self.key)
        except InterruptedError:
            return
        player = self.owner.playback
        index, status = player.playlist_index, player.status()
        paths = tuple(self.store.audio / 'assets' / item.asset for item in self.review.state.items)
        if (tuple(player.playlist) != paths or type(index) is not int
                or not 0 <= index < len(paths) or player.path != paths[index]
                or status.state not in ('playing', 'starting', 'paused', 'completed')):
            return
        item = self.review.state.items[index]
        if (status.path != str(paths[index])
                or type(status.total_frames) is not int or status.total_frames != item.frames
                or type(status.sample_rate) is not int or status.sample_rate != item.sample_rate
                or type(status.channels) is not int or status.channels != item.channels):
            return
        if status.position_accuracy in ('driver_reported', 'completed_buffers'):
            if type(status.position_frames) is not int or not 0 <= status.position_frames <= item.frames:
                return
            self.cursor = (index, status.position_frames, status.position_accuracy)
        elif status.position_accuracy == 'external_player':
            self.cursor = (index, None, 'external_player')

    def dirty(self):
        self.observe()
        if self.review is None:
            return False
        state = self.review.state
        return (self._save_warning is not None or
                self.cursor != (state.index, state.frame, state.accuracy) or self.controls != state.controls)

    def _apply(self, review, *, install=False):
        store, key = self.store, self.key
        self._bound(store, key)
        if review.owner is not store:
            raise InterruptedError('The playback queue review belongs to another project.')
        if install:
            paths = store.paths(review)
            self._bound(store, key)
            self.owner.playback.set_playlist(paths)
            self._bound(store, key)
        self.review = review
        self._save_warning = None
        if install:
            self.cursor = (review.state.index, review.state.frame, review.state.accuracy)
            self.controls = review.state.controls
            self.owner._refresh_playback_choices()
            if review.state.index is not None:
                self.owner.playlist_choice.SetSelection(review.state.index)

    def append(self, paths):
        if self.owner.busy or self.owner.closed:
            return
        try:
            store = self._managed()
            key = self.key
            self._bound(store, key)
            if type(paths) in (tuple, list):
                paths = tuple(paths)
            self.observe()
            if not self.save_now():
                return
            self._bound(store, key)
            review = self.review
            def cancelled():
                return self._bound_cancelled(store, key)
            def append():
                if cancelled():
                    raise InterruptedError('Retaining playback recordings was cancelled.')
                return store.append(paths, review=review, cancelled=cancelled)
            def saved(value):
                self._bound(store, key)
                self._apply(value, install=True)
                self.owner._message(
                    self._text('Saved {count} retained recordings. '
                               'Choose Play selected recording or Resume saved position.',
                               count=len(value.state.items)), focus=True)
            def failed(error):
                if self.key == key and self.store is store:
                    return self._accept_committed(error, reset=True)
                return False
            self.owner._run('Retaining verified playlist recordings', append, saved, failed=failed)
        except Exception as error:
            self.owner._error(error)

    def restore(self, event=None, *, resume=False):
        if self.owner.busy or self.owner.closed:
            return
        try:
            store = self._managed()
            key = self.key
            self._bound(store, key)

            def selected_output():
                selector = self.owner.playback_device
                ids = self.owner.playback_device_ids
                inventory = tuple(ids)
                selected = selector.GetSelection()
                if type(selected) is not int or not 0 <= selected < len(inventory):
                    raise ValueError('Choose an output device before resuming the saved position.')
                return selector, ids, inventory, selected

            output = selected_output() if resume else None

            def cancelled():
                return self._bound_cancelled(store, key)

            def restored(value):
                if cancelled():
                    raise InterruptedError('Playback queue restoration was cancelled.')
                self._apply(value, install=True)
                if resume:
                    state = value.state
                    if state.index is None or state.frame is None:
                        raise ValueError('No measured cursor is saved. Choose a recording and Play from its beginning.')
                    if state.frame == state.items[state.index].frames:
                        self.owner._message(self._text('The saved position is at the end of the recording. '
                                                       'Choose a recording and Play explicitly.'), focus=True)
                        return

                    # Restoring a receipt installs a stopped queue. Bind its
                    # subsequent activation to that exact player/session, not
                    # just to the saved receipt or a numeric device ID.
                    player, require_current = self.owner._selected_playback_context()

                    def activate():
                        if cancelled() or self.owner.busy or self.review is not value:
                            raise InterruptedError('The saved playback request is no longer current.')
                        require_current()
                        current = selected_output()
                        if (current[0] is not output[0] or current[1] is not output[1]
                                or current[2:] != output[2:]):
                            raise ValueError('The output device selection changed. Choose Resume again.')
                        result = player.play_index(
                            state.index, device_id=output[2][output[3]],
                            start_seconds=state.frame / state.items[state.index].sample_rate)
                        if state.accuracy == 'historical_cursor' and result:
                            self.owner._message(self._text('Resuming the historical saved coordinate; it is not a newly '
                                                           'measured playback position.'), focus=True)
                        return result

                    self.owner._playback_action(activate)
                else:
                    self.owner._message(
                        self._text('Saved queue verified and restored in a stopped state. '
                                   'Choose the current output device and an explicit Play or Resume action.') +
                        (self._text(' The saved position is a historical coordinate, not new device evidence.')
                         if value.state.accuracy == 'historical_cursor' else ''), focus=True)
            def load():
                if cancelled():
                    raise InterruptedError('Playback queue restoration was cancelled.')
                return store.review(cancelled=cancelled)
            self.owner._run('Verifying the retained playback queue', load, restored)
        except Exception as error:
            self.owner._error(error)

    def clear(self, event=None):
        if self.owner.busy or self.owner.closed:
            return
        try:
            store = self._managed()
            key, review = self.key, self.review
            self._bound(store, key)
            def cancelled():
                return self._bound_cancelled(store, key)
            def clear():
                if cancelled():
                    raise InterruptedError('Clearing the playback queue was cancelled.')
                current = review or store.review(cancelled=cancelled)
                if cancelled():
                    raise InterruptedError('Clearing the playback queue was cancelled.')
                return store.checkpoint(current, clear=True, cancelled=cancelled)
            def saved(value):
                self._bound(store, key)
                self._apply(value, install=True)
            def failed(error):
                if self.key == key and self.store is store:
                    return self._accept_committed(error, reset=True)
                return False
            self.owner._run('Saving an empty playback queue', clear, saved, failed=failed)
        except Exception as error:
            self.owner._error(error)

    def _save(self, completed=None, *, quiet=False):
        if self.owner.closed or self.owner.busy:
            if completed is not None:
                completed(SaveResult(False, self._text('The playback queue has a running operation; keep its window open.')))
            return False
        try:
            self._current()
        except Exception as error:
            if completed is not None:
                completed(SaveResult(False, str(error)))
            else:
                self.owner._error(error)
            return False
        if self._save_warning is not None:
            if completed is not None:
                completed(SaveResult(False, str(self._save_warning)))
            elif not quiet:
                self.owner._error(self._save_warning)
            return False
        self.observe()
        if self.review is None:
            if completed is not None:
                completed(SaveResult(True))
            return True
        review, cursor, controls = self.review, self.cursor, self.controls
        store, key = self.store, self.key
        replied = [False]
        def reply(result):
            if completed is not None and not replied[0]:
                replied[0] = True
                completed(result)
        def saved(value):
            self._bound(store, key)
            self._apply(value)
            if not quiet:
                self.owner._message(self._text('Playback queue, measured position and playback settings saved.'), focus=True)
            reply(SaveResult(True))
        def failed(error):
            try:
                self._bound(store, key)
            except InterruptedError:
                pass
            else:
                self._accept_committed(error)
            reply(SaveResult(False, str(error)))
        def cancelled():
            return self._bound_cancelled(store, key)
        def write():
            if cancelled():
                raise InterruptedError('Playback queue saving was cancelled.')
            return store.checkpoint(review, index=cursor[0], frame=cursor[1], accuracy=cursor[2],
                                    controls=controls, cancelled=cancelled)
        return self.owner._run('Saving playback queue and measured position',
            write,
            saved, failed=failed, stop_playback=False, quiet=quiet)

    def save(self, event=None):
        return self._save()

    def save_for_all(self, completed):
        return self._save(completed)

    def autosave(self):
        if not self.owner.busy and self._save_warning is None and self.dirty():
            self._save(quiet=True)

    def save_now(self, *, closing=False):
        """Bounded metadata only, before switching/closing this project."""
        self.observe()
        if not self.dirty():
            return True
        store, key = self.store, self.key
        try:
            self._bound(store, key)
        except InterruptedError:
            if not closing:
                raise
            message = self._text('The library or project changed. The last saved queue remains intact; '
                                 'the unsaved playback position was not written.')
            report = getattr(getattr(self.owner, 'parent', None), 'report', None)
            if callable(report):
                report(message)
            else:
                self.owner._message(message)
            return False
        if self._save_warning is not None:
            if closing:
                report = getattr(getattr(self.owner, 'parent', None), 'report', None)
                if callable(report):
                    report(str(self._save_warning))
                else:
                    self.owner._message(str(self._save_warning))
                return False
            raise self._save_warning
        if self.owner.busy:
            raise RuntimeError('The playback queue has a running operation; wait before saving.')
        self._bound(store, key)
        self.owner.cancelled.clear()
        try:
            value = store.checkpoint(self.review, index=self.cursor[0],
                frame=self.cursor[1], accuracy=self.cursor[2], controls=self.controls,
                cancelled=lambda: self._bound_cancelled(store, key))
            self._bound(store, key)
            self._apply(value)
        except QueueChangeCommittedError as error:
            self._accept_committed(error)
            raise
        return True


def install_queue_controls(owner, page, layout):
    manager = StudioQueue(owner)
    row = owner.wx.WrapSizer(owner.wx.HORIZONTAL)
    for label, action in (
        ('Save queue and position', manager.save),
        ('Restore saved queue', manager.restore),
        ('Resume saved position', lambda event: manager.restore(event, resume=True))):
        owner._button(page, row, label, action)
    layout.Add(row, 0, owner.wx.ALL, 5)
    from .legacy_playlist import install_legacy_queue_controls
    install_legacy_queue_controls(owner, page, layout)
    return manager
