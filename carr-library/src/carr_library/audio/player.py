"""One local PCM/RF64 player shared by the desktop and public audio API.

Windows streams a bounded queue through WinMM, including exact A–B endpoints.
The optional POSIX ffplay fallback exposes observed process state and file
metadata; it does not manufacture a playhead position from elapsed wall time.
"""
from bisect import bisect_left, bisect_right
from dataclasses import dataclass, replace
import math
import os
from pathlib import Path
import shutil
import subprocess
import time

from .ffmpeg import wav_info
from .jobs import check_cancelled
from .model_manifest import local_path
from .playback_devices import PlaybackDevice
from .playback import PlaybackStatus

_DEVICE_UNSET = object()


@dataclass(frozen=True)
class _QueueItem:
    path: Path
    duration: float
    identity: tuple


def _queue_item(path):
    target = local_path(path)
    from os import fstat
    from .jobs import file_identity, verified_reader
    from ..native_file_metadata import stream_change_time
    with verified_reader(target) as stream:
        duration = wav_info(target).seconds
        identity = file_identity(fstat(stream.fileno())) + (stream_change_time(stream),)
    return _QueueItem(target, duration, identity)


@dataclass(frozen=True)
class PlaybackConfiguration:
    """In-memory settings for borrowing this exact player; never an audio start."""
    owner: object
    queue: tuple
    current: object
    index: int | None
    loop: object
    segments: tuple
    device: object
    sleep_deadline: object


def _finite_number(value):
    if type(value) not in (int, float):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def _snapshot_item(path, *, cancelled=lambda: False):
    from .jobs import file_identity, regular_file, sha256_file, verified_reader
    from ..native_file_metadata import stream_change_time
    with verified_reader(path) as stream:
        item = _queue_item(path)
        identity = file_identity(regular_file(path))
        change = stream_change_time(stream)
        digest = sha256_file(path, expected_identity=identity, cancelled=cancelled)
    return item, identity, change, digest


class WavePlayer:
    MAX_PLAYLIST = 256
    MAX_SEGMENTS = 10000

    def __init__(self, *, clock=time.monotonic):
        from .playback import PCMPlayer
        self.process = None
        self.native = PCMPlayer() if os.name == 'nt' else None
        self._external_status = PlaybackStatus()
        self._clock = clock
        self._queue, self.playlist_index = (), None
        self._path, self._duration, self._device_id = None, 0, None
        self._selection_cleared = False
        self._auto_advance, self._ended = False, False
        self._repeat_armed = False
        self._explicit_endpoint = False
        self._end_seconds, self._ab, self._sleep_deadline = 0, None, None
        self.segments = ()

    @property
    def available(self):
        return self.native is not None or shutil.which('ffplay') is not None

    @property
    def backend(self):
        return 'Windows WinMM waveOut' if self.native is not None else 'ffplay'

    @property
    def state(self):
        state = self.status().state
        if state == 'completed':
            self._ended = True
            return 'stopped'
        return state

    @property
    def path(self):
        return self._path

    @property
    def duration_seconds(self):
        return self._duration

    @property
    def position_seconds(self):
        return self.status().position_seconds

    @property
    def position_is_approximate(self):
        return self.native is None

    def play(self, path, *, start_seconds=0, end_seconds=None, device_id=None, segment_frames=()):
        """Start a recording and its preflighted PCM-frame navigation as one operation."""
        item = _queue_item(path)
        checked = self._start(item.path, start_seconds=start_seconds, end_seconds=end_seconds,
                              device_id=device_id, segment_frames=segment_frames)
        self._queue, self.playlist_index = (item,), 0
        self._ab, self.segments, self._auto_advance = None, checked, end_seconds is None
        self._repeat_armed = False

    def _start(self, path, *, start_seconds=0, end_seconds=None, device_id=_DEVICE_UNSET, segment_frames=(), start_paused=False):
        from .playback import PCMPlayer
        selected = local_path(path)
        # Validate all bounds before interrupting an existing valid recording.
        info = wav_info(selected)
        start, end = PCMPlayer._bounds(start_seconds, end_seconds, info.rate, info.frames)
        checked_segments = self._checked_frame_segments(segment_frames, info)
        selected_device = self._device_id if device_id is _DEVICE_UNSET else device_id
        if self.native is not None:
            self.native.play(selected, start_seconds=start_seconds, end_seconds=end_seconds,
                             device_id=selected_device,
                             **({'start_paused': True} if start_paused else {}))
        else:
            if start_paused:
                raise ValueError('Paused playback requires native Windows playback.')
            if selected_device is not None:
                raise ValueError('Selecting an output device requires native Windows playback.')
            executable = shutil.which('ffplay')
            if executable is None:
                raise ValueError('Local playback is unavailable. Open the exported WAV in your audio player.')
            self._halt()
            limit = [] if end_seconds is None else ['-t', str(float(end_seconds - start_seconds))]
            self.process = subprocess.Popen([executable, '-hide_banner', '-nodisp', '-autoexit',
                '-loglevel', 'error', '-nostats', '-ss', str(float(start_seconds)),
                '-protocol_whitelist', 'file,pipe', '-i', str(selected), *limit],
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                shell=False, start_new_session=True)
            self._external_status = PlaybackStatus(state='playing', path=str(selected),
                position_frames=start, total_frames=info.frames, sample_rate=info.rate, channels=info.channels,
                device_name='System output through local ffplay', position_accuracy='external_player')
        self._path, self._duration, self._device_id = selected, info.seconds, selected_device
        self._explicit_endpoint = end_seconds is not None
        self._end_seconds, self._ended, self._selection_cleared = end / info.rate, False, False
        return checked_segments

    def status(self):
        if self.native is not None:
            snapshot = self.native.status()
        else:
            if self.process is not None and self.process.poll() is not None:
                code = self.process.returncode
                self._external_status = replace(self._external_status, state='completed' if code == 0 else 'error',
                    error=None if code == 0 else f'The local audio player exited with code {code}.')
            snapshot = self._external_status
        if getattr(self, '_selection_cleared', False) and snapshot.state not in ('error', 'unavailable', 'closed'):
            return PlaybackStatus()
        return snapshot

    def _check_current_recording(self):
        index = self.playlist_index
        if (type(index) is not int or not 0 <= index < len(self._queue)
                or self._queue[index].path != self.path):
            raise ValueError('Review the current recording before changing playback.')
        if _queue_item(self.path) != self._queue[index]:
            raise ValueError('The queued recording changed. Restore and review it before playback.')
        return self._queue[index]

    def _native_control(self, operation, *args):
        if self.native is None:
            raise ValueError('Pause, resume and timeline seeking use the native Windows player.')
        return getattr(self.native, operation)(*args)

    def pause(self):
        if self.status().state not in ('playing', 'starting'):
            return False
        self._native_control('pause')
        return True

    def resume(self):
        if self.status().state != 'paused':
            return False
        self._check_current_recording()
        self._native_control('resume')
        return True

    def seek(self, seconds):
        if self.path is None:
            raise ValueError('Open a recording before seeking.')
        if type(seconds) not in (int, float) or not 0 <= seconds <= self.duration_seconds:
            raise ValueError('Choose a playback position within the recording.')
        if self.native is None:
            raise ValueError('Timeline seeking uses the native Windows player.')
        # Seeking must not silently widen an explicitly bounded playback.
        # A restored selection is stopped and has no active one-shot endpoint.
        end = None
        if self._ab is not None:
            start, end = self._ab
            from .playback import PCMPlayer
            info = wav_info(self.path)
            # Navigation and native endpoints use the same rounded PCM frames.
            seconds = PCMPlayer._frame(seconds, info.rate, info.frames) / info.rate
            if not start <= seconds <= end:
                raise ValueError('Choose a position within A–B, or clear the repeat range first.')
        elif not self._selection_cleared and (
                self._end_seconds < self.duration_seconds or self._explicit_endpoint):
            end = self._end_seconds
            if seconds > end:
                raise ValueError('Choose a position within the active playback endpoint.')
        self._check_current_recording()
        paused = self.state == 'paused'
        self._start(self.path, start_seconds=seconds, end_seconds=end,
                    **({'start_paused': True} if paused else {}))
        self._repeat_armed = self._ab is not None
        # Seek is an explicit playback start, including after Stop or return
        # from a borrowed player. Resume natural queue progression only after
        # that start succeeds; a bounded one-shot still stops at its endpoint.
        self._auto_advance = self._repeat_armed or end is None

    def _halt(self):
        if self.native is not None:
            self.native.stop()
        if self.process is not None:
            if self.process.poll() is None:
                self.process.terminate()
                try:
                    self.process.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    self.process.kill()
                    self.process.wait(timeout=1)
            self.process = None
            self._external_status = replace(self._external_status, state='stopped', position_frames=0)
        self._ended = False

    def stop(self):
        self._auto_advance, self._sleep_deadline = False, None
        self._repeat_armed = False
        self._halt()

    def close(self):
        self._auto_advance, self._sleep_deadline = False, None
        self._repeat_armed = False
        if self.native is not None:
            self.native.close()
            self._ended = False
        else:
            self._halt()

    @property
    def playlist(self):
        return tuple(item.path for item in self._queue)

    def _checked_queue(self, paths, existing=()):
        if not isinstance(paths, (list, tuple)) or len(existing) + len(paths) > self.MAX_PLAYLIST:
            raise ValueError(f'Select a bounded playlist of at most {self.MAX_PLAYLIST} recordings.')
        selected = tuple(paths)
        if len(existing) + len(selected) > self.MAX_PLAYLIST:
            raise ValueError(f'Select a bounded playlist of at most {self.MAX_PLAYLIST} recordings.')
        return tuple(existing) + tuple(_queue_item(path) for path in selected)

    def set_playlist(self, paths):
        """Validate the entire replacement before changing the current queue."""
        items = self._checked_queue(paths)
        self.stop()
        self._queue, self.playlist_index = items, None
        self._path, self._duration, self._selection_cleared = None, 0, True
        self._ab, self.segments = None, ()

    def capture_configuration(self, *, cancelled=lambda: False):
        """Stop and capture existing queue/selection settings without a resume.

        Byte readers for a new derivative are separate caller-owned resources.
        Run on an operation worker: every saved recording is byte-hashed under
        its native reader. Cancellation stays active during each bounded read.
        """
        check_cancelled(cancelled)
        queue, path, index = self._queue, self.path, self.playlist_index
        loop, segments = self._ab, tuple(self.segments)
        device, sleep_deadline = self._device_id, self._sleep_deadline
        self.stop()
        check_cancelled(cancelled)
        states = tuple(_snapshot_item(item.path, cancelled=cancelled) for item in queue)
        if any(state[0] != item for state, item in zip(states, queue)):
            raise ValueError('A queued recording changed. Review the playlist before opening playback controls.')
        current = _snapshot_item(path, cancelled=cancelled) if path is not None else None
        if ((index is None) != (current is None)
                or index is not None and (type(index) is not int
                    or not 0 <= index < len(states) or states[index] != current)):
            raise ValueError('The current playback selection changed.')
        check_cancelled(cancelled)
        return PlaybackConfiguration(self, states, current, index, loop, segments, device, sleep_deadline)

    def restore_configuration(self, saved, *, cancelled=lambda: False):
        """Restore checked settings in a stopped state, never open an output.

        The original sleep deadline continues to elapse while another playback
        view borrows the player. An expired timer is not renewed on return.
        """
        check_cancelled(cancelled)
        if type(saved) is not PlaybackConfiguration or saved.owner is not self:
            raise ValueError('Playback settings belong to another player.')
        if (type(saved.queue) is not tuple or len(saved.queue) > self.MAX_PLAYLIST
                or any(type(row) is not tuple or len(row) != 4
                       or type(row[0]) is not _QueueItem for row in saved.queue)):
            raise ValueError('Invalid captured playback queue.')
        checked = tuple(_snapshot_item(row[0].path, cancelled=cancelled) for row in saved.queue)
        if checked != saved.queue:
            raise ValueError('A saved playlist recording changed while playback controls were open.')
        if saved.current is not None and (type(saved.current) is not tuple or len(saved.current) != 4
                or type(saved.current[0]) is not _QueueItem):
            raise ValueError('Invalid saved current recording.')
        current = None if saved.current is None else _snapshot_item(saved.current[0].path, cancelled=cancelled)
        if current != saved.current:
            raise ValueError('The saved current recording changed while playback controls were open.')
        if ((saved.index is None) != (current is None)
                or saved.index is not None and (type(saved.index) is not int
                    or not 0 <= saved.index < len(checked) or checked[saved.index] != current)):
            raise ValueError('Invalid saved playback selection.')
        duration = current[0].duration if current is not None else 0
        info = wav_info(current[0].path) if current is not None else None
        if saved.loop is not None:
            if info is None or not isinstance(saved.loop, tuple) or len(saved.loop) != 2:
                raise ValueError('Invalid saved A–B range.')
            try:
                loop = self._checked_ab_loop(*saved.loop, info)
            except ValueError as exc:
                raise ValueError('Invalid saved A–B range.') from exc
            if loop != saved.loop:
                raise ValueError('Invalid saved A–B frame mapping.')
        if (type(saved.segments) is not tuple or len(saved.segments) > self.MAX_SEGMENTS
                or saved.sleep_deadline is not None and (
                    not _finite_number(saved.sleep_deadline))):
            raise ValueError('Invalid saved playback navigation.')
        if current is None:
            if saved.segments:
                raise ValueError('Invalid saved playback segment.')
            segments = ()
        else:
            segments = self._checked_segments(saved.segments, info)
            if segments != saved.segments:
                raise ValueError('Invalid saved playback segment frame mapping.')
        if saved.device is not None and not (
                type(saved.device) is int and 0 <= saved.device <= 4095
                or type(saved.device) is PlaybackDevice and saved.device.selectable):
            raise ValueError('Invalid saved playback output.')
        check_cancelled(cancelled)
        self.stop()
        check_cancelled(cancelled)
        self._queue, self.playlist_index = tuple(row[0] for row in checked), saved.index
        self._path, self._duration = (None, 0) if current is None else (current[0].path, duration)
        self._ab, self.segments, self._device_id = saved.loop, segments, saved.device
        self._sleep_deadline = (saved.sleep_deadline if saved.sleep_deadline is not None
                               and saved.sleep_deadline > self._clock() else None)
        self._auto_advance, self._ended, self._selection_cleared = False, False, True

    def enqueue(self, paths):
        self._queue = self._checked_queue(paths, self._queue)

    def retain_playlist_recording(self, index):
        """Own one verified read handle until a deferred selection is consumed.

        Windows payload handles deny writers and renames while retained.
        POSIX still requires the ordinary identity check at dispatch.
        The caller owns the returned stream, including cancellation paths.
        """
        if type(index) is not int or not 0 <= index < len(self._queue):
            raise ValueError('Choose a recording in the current playlist.')
        from .jobs import _open_payload_file, file_identity
        from ..native_file_metadata import stream_change_time
        item = self._queue[index]
        stream = _open_payload_file(item.path)
        try:
            identity = file_identity(os.fstat(stream.fileno())) + (stream_change_time(stream),)
            if identity != item.identity or _queue_item(item.path) != item:
                raise ValueError('The queued recording changed. Add its current version to the playlist again.')
            return stream
        except BaseException:
            stream.close()
            raise

    def play_index(self, index, *, device_id=_DEVICE_UNSET, start_seconds=None):
        if type(index) is not int or not 0 <= index < len(self._queue):
            raise ValueError('Choose a recording in the current playlist.')
        item = self._queue[index]
        if _queue_item(item.path) != item:
            raise ValueError('The queued recording changed. Add its current version to the playlist again.')
        # Navigation belongs to the reviewed recording identity, not merely
        # its filename. A re-enqueued replacement may have a shorter timeline.
        previous = self.playlist_index
        same_file = (self.path == item.path and type(previous) is int
                     and 0 <= previous < len(self._queue)
                     and self._queue[previous] == item)
        loop = self._ab if same_file and start_seconds is None else None
        start = (loop[0] if loop else 0) if start_seconds is None else start_seconds
        self._start(item.path, start_seconds=start,
                    end_seconds=loop[1] if loop else None, device_id=device_id)
        if not same_file or start_seconds is not None:
            self._ab, self.segments = None, ()
        self.playlist_index, self._auto_advance = index, True
        self._repeat_armed = loop is not None
        return True

    def next_track(self):
        index = 0 if self.playlist_index is None else self.playlist_index + 1
        return self.play_index(index) if index < len(self._queue) else False

    def previous_track(self):
        index = 0 if self.playlist_index is None else self.playlist_index - 1
        return self.play_index(index) if self._queue and index >= 0 else False

    @staticmethod
    def _checked_ab_loop(start, end, info):
        from .playback import PCMPlayer
        if (any(not _finite_number(v) for v in (start, end))
                or not 0 <= start < end <= info.seconds):
            raise ValueError('Choose A and B inside the opened recording, at least 0.05 seconds apart.')
        first = PCMPlayer._frame(start, info.rate, info.frames)
        last = PCMPlayer._frame(end, info.rate, info.frames)
        # Compare integer frames, not a subtraction of binary floats. The
        # effective range must last at least 50 ms, even at odd sample rates.
        if last - first < (info.rate + 19) // 20:
            raise ValueError('Choose A and B inside the opened recording, at least 0.05 seconds apart.')
        return first / info.rate, last / info.rate

    def set_ab_loop(self, start, end):
        if (self.path is None or any(not _finite_number(v) for v in (start, end))
                or not 0 <= start < end <= self.duration_seconds):
            raise ValueError('Choose A and B inside the opened recording, at least 0.05 seconds apart.')
        self._check_current_recording()
        start, end = self._checked_ab_loop(start, end, wav_info(self.path))
        state, position = self.state, self.position_seconds
        if state in ('starting', 'playing', 'paused'):
            self._start(self.path, start_seconds=position if start <= position < end else start, end_seconds=end,
                        **({'start_paused': True} if state == 'paused' else {}))
        self._ab = float(start), float(end)
        # Configuring a stopped/completed recording must not start audio on
        # the next timer tick. Explicit play/seek arms the saved range.
        self._repeat_armed = state in ('starting', 'playing', 'paused')
        if not self._repeat_armed:
            self._auto_advance = False

    def clear_ab_loop(self):
        if self._ab is None:
            return
        if self.path is not None:
            self._check_current_recording()
        state, position = self.state, self.position_seconds
        if state in ('starting', 'playing', 'paused'):
            self._start(self.path, start_seconds=position,
                        **({'start_paused': True} if state == 'paused' else {}))
            # Clearing an active range starts unbounded playback. Commit queue
            # advancement only after that start succeeds, even when the range
            # replaced an explicitly bounded one-shot.
            self._auto_advance = True
        self._ab = None
        self._repeat_armed = False
        if state not in ('starting', 'playing', 'paused'):
            self._end_seconds = self.duration_seconds
            self._explicit_endpoint = False

    @property
    def ab_loop(self):
        return self._ab

    def set_sleep_timer(self, seconds=None):
        if seconds is None:
            self._sleep_deadline = None
        elif type(seconds) not in (int, float) or not 0 < seconds <= 7 * 86400:
            raise ValueError('Choose a sleep timer between zero and seven days, or turn it off.')
        else:
            started = self._clock()
            deadline = started + seconds
            # A same-tick read can otherwise return 60.00000000000001 for
            # a requested sixty seconds when addition crosses a float binade.
            # Correct only upward rounding; retain exact ordinary deadlines
            # and the original deadline when another view borrows the player.
            if deadline - started > seconds:
                deadline = math.nextafter(deadline, -math.inf)
            self._sleep_deadline = deadline

    @property
    def sleep_remaining_seconds(self):
        return None if self._sleep_deadline is None else max(0, self._sleep_deadline - self._clock())

    @classmethod
    def _checked_segments(cls, segments, info):
        from .playback import PCMPlayer
        if not isinstance(segments, (list, tuple)) or len(segments) > cls.MAX_SEGMENTS:
            raise ValueError('Supply a bounded segment list.')
        checked = []
        previous = -1
        for row in segments:
            if not isinstance(row, (list, tuple)) or len(row) != 2:
                raise ValueError('Each segment needs a start time and readable title.')
            start, title = row
            if (not _finite_number(start)
                    or not 0 <= start < info.seconds
                    or not isinstance(title, str) or not title.strip() or len(title) > 500 or '\x00' in title):
                raise ValueError('Segments need strictly ordered in-range times and bounded titles.')
            frame = PCMPlayer._frame(start, info.rate, info.frames)
            if not previous < frame < info.frames:
                raise ValueError('Segments must identify distinct ordered playable PCM frames.')
            checked.append((frame / info.rate, title))
            previous = frame
        return tuple(checked)

    @classmethod
    def _checked_frame_segments(cls, segments, info):
        if not isinstance(segments, (list, tuple)) or len(segments) > cls.MAX_SEGMENTS:
            raise ValueError('Supply a bounded segment list.')
        seconds = []
        for row in segments:
            if (not isinstance(row, (list, tuple)) or len(row) != 2
                    or type(row[0]) is not int or not 0 <= row[0] < info.frames):
                raise ValueError('Segments need in-range integer PCM frames and readable titles.')
            seconds.append((row[0] / info.rate, row[1]))
        return cls._checked_segments(seconds, info)

    def set_segments(self, segments):
        if self.path is None:
            raise ValueError('Open a recording and supply a bounded segment list.')
        self._check_current_recording()
        self.segments = self._checked_segments(segments, wav_info(self.path))

    def seek_segment(self, index):
        if type(index) is not int or not 0 <= index < len(self.segments):
            raise ValueError('Choose an available segment.')
        self.seek(self.segments[index][0])
        return self.segments[index][1]

    def next_segment(self):
        index = bisect_right([row[0] for row in self.segments], self.position_seconds)
        return self.seek_segment(index) if index < len(self.segments) else None

    def previous_segment(self):
        index = bisect_left([row[0] for row in self.segments], self.position_seconds) - 1
        return self.seek_segment(index) if index >= 0 else None

    def poll(self):
        """Advance controls from the caller's timer; never create a device thread.

        The Studio calls this every 500 ms. Native A–B endpoints prevent audio
        overshoot; restart/playlist/sleep actions follow the next timer tick.
        """
        if self._sleep_deadline is not None and self._clock() >= self._sleep_deadline:
            self.stop()
            return 'sleep'
        state = self.state
        if (self._repeat_armed and self._ab is not None
                and (state == 'stopped' and self._ended
                     or state == 'playing' and self.position_seconds >= self._ab[1])):
            try:
                self._check_current_recording()
                self._start(self.path, start_seconds=self._ab[0], end_seconds=self._ab[1])
            except Exception:
                # Disarm failed replay rather than retrying every timer tick.
                self._repeat_armed, self._auto_advance = False, False
                raise
            return 'repeat'
        if self._ended and self._auto_advance:
            self._ended, self._auto_advance = False, False
            if self.next_track():
                return 'next'
        return None
