"""Bind FFmpeg score receipts to the executable throughout local rendering.

Windows can retain the existing deny-write/delete payload reader. POSIX has
no equivalent mandatory share mode here: retain the full digest at every
boundary rather than trusting a timestamp or advisory lock.
"""
from contextlib import contextmanager, ExitStack
import os

from . import jobs
from ..native_file_metadata import stream_change_time


def _windows_lease_enabled():
    return os.name == 'nt'


@contextmanager
def music_binary_guard(binary, *, cancelled):
    def stop(query=cancelled):
        if query():
            raise InterruptedError('Music generation cancelled; verified chunks are saved.')

    stop()
    identity = jobs.file_identity(jobs.regular_file(binary))
    stop()

    def full_read(query=cancelled):
        stop(query)
        try:
            result = jobs.sha256_file(binary, cancelled=query, expected_identity=identity)
        except jobs.RenderCancelled as exc:
            raise InterruptedError('Music generation cancelled; verified chunks are saved.') from exc
        stop(query)
        return result

    with ExitStack() as lease:
        stream = None
        if _windows_lease_enabled():
            # verified_reader uses FILE_SHARE_READ only on Windows and checks
            # the same descriptor, native change time and path at exit.
            stream = lease.enter_context(jobs.verified_reader(binary, expected_identity=identity))
            stop()
            native_time = stream_change_time(stream)
            stop()
            if native_time is None:
                raise RuntimeError('The selected FFmpeg executable has no usable native identity.')
        digest = full_read()
        finished = False

        def changed():
            raise RuntimeError('The selected FFmpeg executable changed during music generation.')

        def check(*, final=False, query=cancelled):
            if finished:
                raise RuntimeError('The music executable guard is already closed.')
            stop(query)
            if stream is not None:
                path_identity = jobs.file_identity(jobs.regular_file(binary))
                stop(query)
                if path_identity != identity:
                    changed()
                descriptor_identity = jobs.file_identity(os.fstat(stream.fileno()))
                stop(query)
                if descriptor_identity != identity:
                    changed()
                observed_time = stream_change_time(stream)
                stop(query)
                if observed_time != native_time:
                    changed()
            if stream is None or final:
                if full_read(query) != digest:
                    changed()
            stop(query)

        def finish():
            nonlocal finished
            # Validate the final digest and close the reader *before* publication.
            # A failed exit check must not turn a published result into a failure.
            check(final=True)
            lease.close()
            finished = True
            stop()

        yield digest, check, finish
        if not finished:
            raise RuntimeError('The music executable guard was not finalized.')
