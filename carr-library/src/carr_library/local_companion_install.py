"""Small shared acquisition/setup bridge for verified first-party companions.

Only a trusted installed recipe may supply records, interpreters or argument
vectors. A supplied SHA is an input to that recipe, not independently granted
execution authority. Model identity, consent, final qualification and publication
remain in each existing model-specific installer.
"""
from __future__ import annotations

from contextlib import ExitStack
import hashlib
import os
from pathlib import Path
import re
import stat
import tempfile
import time
import urllib.parse
import urllib.request
from zipfile import ZipFile

from .audio.capture_process import run_process
from .audio.capture_types import AudioBudget, AudioCancelled
from .audio.jobs import (_replacement_identity, checked_directory, publish_noreplace,
                         regular_file, verified_reader)
from .audio.model_manifest import _complete_inventory, _digest_snapshot, _relative, local_path

MAX_INPUT_BYTES = 16 * 1024**3
MAX_SETUP_WHEEL_BYTES = 8 * 1024**2
MAX_SETUP_FILES = 8192
MAX_SETUP_EXPANDED_BYTES = 64 * 1024**2
MAX_SETUP_LOG = 1024**2


def _cancel(cancelled):
    if cancelled():
        raise InterruptedError("Local component setup cancelled.")


def _pin(record, *, source):
    required = {"sha256", "maximum_bytes", source}
    if (type(record) is not dict or not required <= record.keys()
            or record.keys() - required - {"bytes"}
            or type(record["sha256"]) is not str
            or re.fullmatch(r"[0-9a-f]{64}", record["sha256"]) is None
            or type(record["maximum_bytes"]) is not int
            or not 1 <= record["maximum_bytes"] <= MAX_INPUT_BYTES):
        raise ValueError("A setup input needs a reviewed source, SHA256 and byte allowance.")
    exact = record.get("bytes")
    if "bytes" in record and (type(exact) is not int or not 1 <= exact <= record["maximum_bytes"]):
        raise ValueError("An exact setup input size must fit its byte allowance.")
    return exact, record["maximum_bytes"], record["sha256"]


def _https(value):
    if type(value) is not str or not 1 <= len(value) <= 16384 or any(ord(c) < 32 for c in value):
        raise ValueError("Setup downloads require a bounded HTTPS URL.")
    parsed = urllib.parse.urlsplit(value)
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username is not None
            or parsed.password is not None or parsed.fragment or parsed.port not in (None, 443)):
        raise ValueError("Setup downloads require HTTPS without embedded credentials.")
    return value


class _HTTPSRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, file, code, message, headers, newurl):
        _https(newurl)
        return super().redirect_request(request, file, code, message, headers, newurl)


def _progress(callback, phase, name, count, exact, maximum):
    if callback is not None:
        callback({"phase": phase, "filename": name, "received_bytes": count,
                  "total_bytes": exact, "maximum_bytes": maximum})


def acquire_pinned(record, destination, *, cancelled=lambda: False, progress=None, timeout=1800):
    """Stream a pinned original, or verify an already present exact local copy.

    The final name is never exposed before size/hash/cancellation checks. Failed
    or cancelled temporary bytes are removed only from this call's own stage.
    No automatic retry can repeat a model request or replace an existing file.
    """
    exact, maximum, expected = _pin(record, source="url")
    url = _https(record["url"])
    if type(timeout) not in (int, float) or not 0 < timeout <= 3600:
        raise ValueError("Use a bounded setup acquisition timeout.")
    _cancel(cancelled)
    destination = local_path(destination, must_exist=False)
    parent = checked_directory(destination.parent)
    info = parent.stat()
    parent_identity = (info.st_dev, info.st_ino)
    if os.path.lexists(destination):
        checksum, size = _digest_snapshot(destination, cancelled=cancelled,
            max_bytes=maximum, require_unlinked=True)
        if checksum != expected or exact is not None and size != exact:
            raise ValueError("The existing setup input differs from the reviewed original.")
        _progress(progress, "verified", destination.name, size, exact, maximum)
        return {"path": destination, "bytes": size, "sha256": checksum, "source": "existing"}
    descriptor, temporary = tempfile.mkstemp(prefix=".companion-input-", dir=parent)
    stage = Path(temporary)
    owned_info = os.fstat(descriptor)
    owned_identity = (owned_info.st_dev, owned_info.st_ino)
    started, last_progress = time.monotonic(), 0.0
    count, digest = 0, hashlib.sha256()
    try:
        _progress(progress, "download", destination.name, 0, exact, maximum)
        opener = urllib.request.build_opener(_HTTPSRedirect())
        request = urllib.request.Request(url, headers={"User-Agent": "Resonance-local-setup/1"})
        try:
            with os.fdopen(descriptor, "wb") as output:
                descriptor = None
                with opener.open(request, timeout=min(10, timeout)) as response:
                    _https(response.geturl())
                    if response.status != 200:
                        raise ValueError("The original setup input did not return a complete response.")
                    while True:
                        _cancel(cancelled)
                        if time.monotonic() - started >= timeout:
                            raise TimeoutError("The original setup download exceeded its time allowance.")
                        block = response.read(min(1024**2, maximum - count + 1))
                        if not block:
                            break
                        count += len(block)
                        if count > maximum or exact is not None and count > exact:
                            raise ValueError("The setup input exceeds its reviewed size.")
                        digest.update(block)
                        output.write(block)
                        now = time.monotonic()
                        if now - last_progress >= .2:
                            _progress(progress, "download", destination.name, count, exact, maximum)
                            last_progress = now
        except (OSError, TimeoutError):
            _cancel(cancelled)
            raise
        _cancel(cancelled)
        if time.monotonic() - started >= timeout:
            raise TimeoutError("The original setup download exceeded its time allowance.")
        if digest.hexdigest() != expected or exact is not None and count != exact:
            raise ValueError("The original setup input differs from its reviewed SHA256 or size.")
        stage_identity = _replacement_identity(stage.lstat())
        checksum, size = _digest_snapshot(stage, cancelled=cancelled, max_bytes=maximum, require_unlinked=True)
        if checksum != expected or size != count:
            raise ValueError("The completed private setup input changed before publication.")
        def publication_cancelled():
            _cancel(cancelled)
            if time.monotonic() - started >= timeout:
                raise TimeoutError("The original setup download exceeded its time allowance.")
            return False
        publish_noreplace(stage, destination, cancelled=publication_cancelled,
                          expected_stage_identity=stage_identity, expected_parent_identity=parent_identity)
        # A progress observer cannot turn a completed download into another
        # download: a later retry verifies this exact final file above.
        _progress(progress, "verified", destination.name, count, exact, maximum)
        return {"path": destination, "bytes": count, "sha256": expected, "source": "download"}
    finally:
        if descriptor is not None:
            os.close(descriptor)
        try:
            remaining = stage.lstat()
        except FileNotFoundError:
            pass
        else:
            if (remaining.st_dev, remaining.st_ino) == owned_identity:
                stage.unlink()


def run_setup(argv, *, cwd, env, cancelled=lambda: False, timeout, max_output_bytes,
              watch=(), max_staging_files=40960, on_status=None):
    """Delegate fixed reviewed argv to the existing bounded owned-family runner."""
    if on_status is not None:
        on_status("setup_started")
    try:
        result = run_process(argv, cwd=cwd, env=env, cancelled=cancelled, watch=watch,
            budget=AudioBudget(timeout=timeout, max_log_bytes=MAX_SETUP_LOG,
                               max_output_bytes=max_output_bytes, max_staging_files=max_staging_files),
            owned_tree=True, allow_failure=True)
    except AudioCancelled as error:
        raise InterruptedError("Local component setup cancelled after owned process cleanup.") from error
    if result.returncode:
        error = RuntimeError("The verified local setup worker failed (exit " + str(result.returncode) + ").")
        error.diagnostics = {"stdout": result.stdout, "stderr": result.stderr, "elapsed": result.elapsed}
        raise error
    if on_status is not None:
        on_status("setup_finished")
    return result


def _wheel_inventory(archive, expected, generated):
    expanded = 0
    infos = archive.infolist()
    if len(infos) > MAX_SETUP_FILES:
        raise ValueError("A temporary setup wheel exceeds its file allowance.")
    folded, metadata = set(), set()
    for member in infos:
        name = member.filename.rstrip("/")
        _relative(name)
        mode = stat.S_IFMT(member.external_attr >> 16)
        if (member.orig_filename != member.filename or name.casefold() in folded
                or member.create_system == 3 and mode not in (0, stat.S_IFDIR, stat.S_IFREG)
                or any(part.endswith(".data") for part in Path(name).parts)):
            raise ValueError("The temporary setup wheel contains an unsupported path or alias.")
        folded.add(name.casefold())
        if member.is_dir():
            continue
        expanded += member.file_size
        if expanded > MAX_SETUP_EXPANDED_BYTES:
            raise ValueError("A temporary setup wheel exceeds its expanded byte allowance.")
        if name.count("/") == 1 and name.endswith(".dist-info/METADATA"):
            metadata.add(name.split("/")[0])
        raw = archive.read(member)
        checksum = hashlib.sha256(raw).hexdigest()
        if name in expected and expected[name] != (checksum, len(raw)):
            raise ValueError("Two temporary setup wheels overlap different payload bytes.")
        expected[name] = (checksum, len(raw))
    if len(metadata) != 1:
        raise ValueError("Each temporary setup wheel must have one exact metadata directory.")
    prefix = next(iter(metadata)) + "/"
    generated.update(prefix + name for name in ("RECORD", "INSTALLER", "REQUESTED", "direct_url.json"))


def install_setup_wheels(python, wheel_records, target, *, cancelled=lambda: False):
    """Install only verified local wheels into a new private temporary target.

    This follows the existing native setup's offline pip/retained-wheel-byte
    check. Nothing is installed into or imported by the running application.
    The model-specific owned child alone adds the returned target to sys.path.
    """
    if type(wheel_records) not in (list, tuple) or not 1 <= len(wheel_records) <= 8:
        raise ValueError("Choose a bounded explicitly pinned setup-tool closure.")
    target = local_path(target, must_exist=False)
    checked_directory(target.parent)
    if os.path.lexists(target):
        raise FileExistsError("The temporary setup dependency target already exists.")
    expected, generated, paths, receipts = {}, set(), [], []
    with ExitStack() as held:
        for record in wheel_records:
            exact, maximum, checksum = _pin(record, source="path")
            if maximum > MAX_SETUP_WHEEL_BYTES:
                raise ValueError("A temporary setup wheel exceeds its input allowance.")
            path = local_path(record["path"])
            if path.suffix != ".whl" or regular_file(path).st_nlink != 1:
                raise ValueError("Use independent reviewed wheel files for setup tools.")
            stream = held.enter_context(verified_reader(path))
            actual, size = _digest_snapshot(path, cancelled=cancelled, max_bytes=maximum, require_unlinked=True)
            if actual != checksum or exact is not None and size != exact:
                raise ValueError("A temporary setup wheel differs from its approved hash or size.")
            with ZipFile(stream) as archive:
                _wheel_inventory(archive, expected, generated)
            paths.append(path)
            receipts.append({"filename": path.name, "sha256": checksum, "bytes": size})
        environment = {key: value for key, value in os.environ.items()
                       if not key.upper().startswith(("PYTHON", "PIP_"))}
        environment.update(PIP_CONFIG_FILE=os.devnull, PIP_NO_INDEX="1",
                           PIP_DISABLE_PIP_VERSION_CHECK="1")
        command = [str(Path(python).absolute()), "-I", "-B", "-X", "utf8", "-m", "pip",
                   "--isolated", "--disable-pip-version-check", "install", "--no-index",
                   "--no-deps", "--no-compile", "--no-cache-dir", "--target", str(target),
                   *map(str, paths)]
        run_setup(command, cwd=target.parent, env=environment, cancelled=cancelled,
                  timeout=180, max_output_bytes=MAX_SETUP_EXPANDED_BYTES,
                  watch=(target,))
        actual_names = _complete_inventory(target, target / ".no-manifest", cancelled=cancelled)
        if not expected.keys() <= actual_names or actual_names - expected.keys() - generated:
            raise ValueError("The temporary setup target contains unlisted executable input.")
        for name, (checksum, size) in expected.items():
            if name.endswith(".dist-info/RECORD"):
                continue  # Pip records its four known non-executable metadata additions.
            actual, actual_size = _digest_snapshot(target / name, cancelled=cancelled,
                max_bytes=size, expected_root=target, require_unlinked=True)
            if (actual, actual_size) != (checksum, size):
                raise ValueError("The temporary setup package differs from the exact wheel: " + name)
        for name in actual_names & generated:
            _digest_snapshot(target / name, cancelled=cancelled, max_bytes=1024**2,
                             expected_root=target, require_unlinked=True)
        _cancel(cancelled)
    return {"target": target, "wheels": receipts, "files": len(actual_names)}
