"""Explicit HTTPS TUF transport with bounded owned requests and resumable bytes.

Publisher identity is still UpdatePolicy's independently pinned root. The site
address is owner configuration, never release metadata or a fallback. Redirects,
environment proxies and credentials are not used. Cancellation retains only an
unverified private prefix; every resumed target is fully reauthenticated by TUF.
"""
from __future__ import annotations

from contextlib import contextmanager
from hashlib import sha256
import os
from pathlib import Path
import re
import sys
import tempfile
import time

from ._files import (TrustError, atomic_write, directory, file_info, json_bytes,
                     json_value, read_bytes, sync_directory,
                     snapshot_reader, require_snapshot, _publication_stamp)
from .updates import LocalRepositoryClient, UpdateCancelled, _cancel, _release
from .update_http_worker import _directories, _endpoint, _file_identity


def _validate_transfer_receipt(reply, *, offset, maximum, total, observed):
    """Bind the isolated worker receipt to the request and actual file size."""
    if (type(reply) is not dict
            or set(reply) != {'schema', 'status', 'bytes', 'start'}
            or type(reply['schema']) is not int or reply['schema'] != 1
            or any(type(reply[name]) is not int for name in ('status', 'bytes', 'start'))
            or not 0 <= reply['start'] <= reply['bytes'] <= maximum
            or reply['bytes'] != observed):
        raise TrustError('The isolated HTTPS request returned an invalid receipt.')
    status, start, size = reply['status'], reply['start'], reply['bytes']
    if status == 404:
        if start != offset or size != offset:
            raise TrustError('The absent HTTPS object changed its private prefix.')
        return status
    if (status not in (200, 206)
            or (status == 200 and start != 0)
            or (status == 206 and (not total or not offset or start != offset))
            or size <= start or (total and size != total)):
        raise TrustError('The HTTPS receipt differs from the admitted transfer range.')
    return status


class _OperationGuard:
    """One cooperative deadline from admission through the last reversible check."""

    def __init__(self, timeout, cancelled):
        if type(timeout) not in (int, float) or not 1 <= timeout <= 3600:
            raise TrustError('Invalid signed-update transfer deadline.')
        self.deadline = time.monotonic() + timeout
        self.cancelled = cancelled

    def __call__(self):
        if time.monotonic() >= self.deadline:
            raise TimeoutError('The signed update reached its operation deadline.')
        stopped = self.cancelled()
        if time.monotonic() >= self.deadline:
            raise TimeoutError('The signed update reached its operation deadline.')
        return stopped


class HttpsRepositoryClient(LocalRepositoryClient):
    """One explicitly configured site; no contact occurs during construction."""
    def __init__(self, cache, policy, *, endpoint, timeout=1800, ca_pem=None):
        _endpoint(endpoint)
        if type(timeout) not in (int, float) or not 1 <= timeout <= 3600:
            raise TrustError('Invalid signed-update transfer deadline.')
        if ca_pem is not None:
            if type(ca_pem) is not str or not 1 <= len(ca_pem) <= 16384:
                raise TrustError('Invalid configured TLS certificate authority.')
            import ssl
            # Parsing configured trust must not open an ambient SSLKEYLOGFILE.
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
            context.load_verify_locations(cadata=ca_pem)
        super().__init__(cache, policy)
        self.endpoint, self.timeout, self.ca_pem = endpoint, float(timeout), ca_pem
        self.partials = directory(self.downloads / 'partial', create=True)
        self._active_fetcher = None
        self.notice = None

    def check(self, repository, target, *, cancelled=lambda: False):
        guard = _OperationGuard(self.timeout, cancelled)
        return super().check(repository, target, cancelled=guard)

    def download(self, repository, target, *, reviewed_sha256, reviewed_release=None,
                 cancelled=lambda: False, progress=None):
        guard = _OperationGuard(self.timeout, cancelled)
        # The common publisher deliberately disables cancellation after commit.
        # Do not add a late deadline check that would report a saved package as failed.
        return super().download(repository, target, reviewed_sha256=reviewed_sha256,
                                reviewed_release=reviewed_release, cancelled=guard,
                                progress=progress)

    def _updater(self, repository, cancelled):
        if repository != self.endpoint:
            raise TrustError('Online checks require the exact configured repository.')
        self._active_fetcher = _fetcher(self, cancelled)
        return self._new_updater(self.endpoint + 'metadata/',
                                 self.endpoint + 'targets/', self._active_fetcher)

    def _transfer_bytes(self, release):
        # The unverified private prefix coexists with TUF's verified staging copy.
        return 2 * release.length

    def _prepare_transfer(self, info, progress):
        self._active_fetcher.admit(info, progress)

    def _finish_transfer(self):
        try:
            self._active_fetcher.forget_prefix()
        except Exception:
            self.notice = 'The signed package is verified and saved. Its unverified download prefix needs cleanup.'


def _fetcher(client, cancelled):
    from tuf.api.exceptions import DownloadHTTPError
    from tuf.ngclient.fetcher import FetcherInterface

    class FixedSiteFetcher(FetcherInterface):
        def __init__(self):
            self.deadline = (cancelled.deadline if type(cancelled) is _OperationGuard
                             else time.monotonic() + client.timeout)
            self.target = None
            self.progress = None
            self.prefix = None
            self.prefix_identity = None

        def check(self):
            _cancel(cancelled)
            if time.monotonic() >= self.deadline:
                raise TimeoutError('The signed update reached its transfer deadline.')

        def admit(self, info, progress):
            self.check()
            _release(info, client.policy)
            if not re.fullmatch(r'[A-Za-z0-9._/-]+', info.path):
                raise TrustError('The signed target uses an unsupported URL spelling.')
            self.target, self.progress = info, progress

        def _invoke(self, url, parent, *, maximum, total=0):
            from ..audio.capture_types import AudioBudget, AudioCancelled, AudioCleanupPending, AudioError
            from ..audio.capture_process import run_process, wait_for_cleanup
            self.check()
            rows = _directories(parent)
            response = parent / 'response.part'
            if not os.path.lexists(response):
                descriptor = os.open(response, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
                os.close(descriptor)
            before = file_info(response)
            identity = _file_identity(before)
            offset = before.st_size
            if offset > maximum or not total and offset:
                raise TrustError('The resumable prefix exceeds its reviewed bound.')
            if total and offset == total:
                # A cancelled transfer may have finished, or an earlier bad
                # response may occupy the entire prefix. Never endlessly reuse
                # a complete prefix whose bytes differ from the signed target.
                digest = sha256()
                with snapshot_reader(response, before) as stream:
                    remaining = total
                    while remaining:
                        self.check()
                        block = stream.read(min(1024 * 1024, remaining))
                        if not block:
                            raise TrustError('The resumable prefix was truncated.')
                        digest.update(block)
                        remaining -= len(block)
                        require_snapshot(response, stream, before)
                    if stream.read(1):
                        raise TrustError('The resumable prefix grew while reading.')
                self.check()
                if (_directories(parent) != rows
                        or _publication_stamp(file_info(response)) != _publication_stamp(before)):
                    raise TrustError('The resumable prefix changed before retry.')
                if digest.hexdigest() == self.target.hashes['sha256']:
                    return response, identity
                # Only reset this private, unverified prefix, never a published
                # package or a library. The shared writer refuses changed paths.
                atomic_write(response, b'')
                before = file_info(response)
                identity, offset = _file_identity(before), before.st_size
                if offset or _directories(parent) != rows:
                    raise TrustError('The private retry prefix changed.')
            request = {'schema': 1, 'endpoint': client.endpoint, 'url': url,
                'maximum': maximum, 'total': total, 'offset': offset,
                'timeout': max(.05, self.deadline - time.monotonic()),
                'directories': rows, 'file_identity': identity, 'ca_pem': client.ca_pem}
            raw = json_bytes(request)
            if len(raw) > 32768:
                raise TrustError('The private transfer request exceeds its bound.')
            request_path = parent / 'request.json'
            atomic_write(request_path, raw)
            worker = Path(__file__).with_name('update_http_worker.py')
            worker_before = read_bytes(worker, 65536)
            last = -1

            def control():
                nonlocal last
                self.check()
                if _directories(parent) != rows:
                    raise TrustError('The update staging directory changed.')
                current = file_info(response)
                if _file_identity(current) != identity or current.st_size > maximum:
                    raise TrustError('The private update response changed.')
                if self.progress is not None and total and current.st_size != last:
                    last = current.st_size
                    self.progress(last, total, 'Downloading signed package; bytes are not yet verified')
                return False

            environment = {k: v for k, v in os.environ.items()
                           if not k.upper().startswith(('PYTHON', 'PIP'))}
            environment.update(PYTHONNOUSERSITE='1', PYTHONDONTWRITEBYTECODE='1')
            try:
                result = run_process([str(Path(sys.executable).absolute()), '-I', '-B', str(worker),
                    '--request', str(request_path), '--sha256', sha256(raw).hexdigest()],
                    cwd=str(parent), env=environment, cancelled=control,
                    owned_tree=True, allow_failure=True,
                    watch=(parent,), budget=AudioBudget(
                        timeout=max(.05, self.deadline - time.monotonic()),
                        max_output_bytes=maximum + 65536, max_log_bytes=16384,
                        reserve_disk_bytes=16 * 1024**2, max_staging_files=8, threads=1))
            except AudioCleanupPending as error:
                wait_for_cleanup(error)
                raise
            except AudioCancelled:
                raise UpdateCancelled('Download paused. Its private prefix can be resumed; no application was changed.') from None
            except AudioError as error:
                raise TrustError('The bounded update transfer failed. Its unverified prefix can be retried.') from error
            self.check()
            if read_bytes(worker, 65536) != worker_before or _directories(parent) != rows:
                raise TrustError('The update transfer source or destination changed.')
            after = file_info(response)
            if _file_identity(after) != identity:
                raise TrustError('The private response file changed.')
            reply = json_value(result.stdout, maximum=16384)
            if result.returncode or result.stderr:
                raise TrustError('The isolated HTTPS request failed.')
            status = _validate_transfer_receipt(reply, offset=offset, maximum=maximum,
                                                total=total, observed=after.st_size)
            if status == 404:
                raise DownloadHTTPError('Configured update object is absent.', 404)
            return response, identity

        @contextmanager
        def source(self, url):
            self.check()
            prefix = client.endpoint + 'metadata/'
            if url.startswith(prefix):
                name = url[len(prefix):]
                match = re.fullmatch(r'(?:[1-9][0-9]*\.)?(root|timestamp|snapshot|targets)\.json', name)
                if match is None:
                    raise TrustError('Unsupported signed metadata role.')
                maximum = {'root': 512000, 'timestamp': 16384,
                           'snapshot': 2_000_000, 'targets': 5_000_000}[match[1]]
                with tempfile.TemporaryDirectory(prefix='.https-', dir=client.cache) as temporary:
                    yield self._invoke(url, Path(temporary), maximum=maximum)
                return
            info = self.target
            if info is None:
                raise TrustError('A target must first be authenticated by TUF.')
            directory_part, separator, basename = info.path.rpartition('/')
            allowed = {client.endpoint + 'targets/' + info.path}
            for digest in info.hashes.values():
                if type(digest) is str and re.fullmatch('[0-9a-f]{32,128}', digest):
                    allowed.add(client.endpoint + 'targets/' + directory_part + separator + digest + '.' + basename)
            if url not in allowed:
                raise TrustError('The transfer URL is not the authenticated target.')
            parent = directory(client.partials / info.hashes['sha256'], create=True)
            path, identity = self._invoke(url, parent, maximum=info.length, total=info.length)
            self.prefix, self.prefix_identity = path, identity
            yield path, identity

        def _fetch(self, url):
            with self.source(url) as (path, identity):
                before = file_info(path)
                if _file_identity(before) != identity:
                    raise TrustError('The isolated response changed before verification.')
                with snapshot_reader(path, before) as stream:
                    remaining = before.st_size
                    while remaining:
                        self.check()
                        block = stream.read(min(65536, remaining))
                        if not block:
                            raise TrustError('The isolated response was truncated during verification.')
                        remaining -= len(block)
                        require_snapshot(path, stream, before)
                        yield block
                    self.check()
                    if stream.read(1):
                        raise TrustError('The isolated response grew during verification.')


        def forget_prefix(self):
            if self.prefix is not None and _file_identity(file_info(self.prefix)) == self.prefix_identity:
                self.prefix.unlink()
                request = self.prefix.with_name('request.json')
                if os.path.lexists(request):
                    file_info(request)
                    request.unlink()
                self.prefix.parent.rmdir()
                sync_directory(client.partials)

    return FixedSiteFetcher()
