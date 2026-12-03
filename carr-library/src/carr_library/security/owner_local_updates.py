"""Extend a signed Windows core with the current owner's verified native files.

The transported target stays native-free. Only trusted, sealed code from the
current installation prepares the staged core, before the existing transaction
captures its actual manifest and moves either installed program directory.
"""
from __future__ import annotations

from contextlib import contextmanager, nullcontext
import hashlib
import inspect
import os
from pathlib import Path, PurePosixPath
import shutil
import sys
import tempfile
from types import ModuleType

from .. import native_runtime as native
from ..audio import runtime as audio_runtime
from ..installation_lease import (owner_local_audio_path, owner_local_control, owner_local_lease,
                                  owner_local_phase, owner_local_state)
from ._files import TrustError, atomic_write, directory, file_info, json_bytes, json_value, read_bytes, sync_directory
from .installation import CandidatePreparation, UpdateTransaction, WindowsBundleAdapter
from .updates import _cancel


_MANIFEST = 'bundle-manifest.json'
_HELPERS = 'tools/native-setup/'
_PROVENANCE = {
    'provenance/source-lock.json': _HELPERS + 'native-runtime/source-lock.json',
    'provenance/pe-compatibility.json': _HELPERS + 'native-runtime/pe-compatibility.json',
    'README.txt': _HELPERS + 'native-runtime/README.txt',
}
_BINDING_KEYS = {'schema', 'kind', 'source_commit', 'core_manifest_sha256',
                 'derived_manifest_sha256', 'native_manifest_sha256', 'native_additions'}
_AUDIO_LOCK = 'tools/audio-setup/audio-runtime/source-lock.json'


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _digest(value, length=64):
    return type(value) is str and len(value) == length and all(c in '0123456789abcdef' for c in value)



def _binding_value(raw):
    binding = json_value(raw, maximum=16384)
    keys = _BINDING_KEYS | ({'local_audio'} if type(binding) is dict and binding.get('schema') == 2 else set())
    if (type(binding) is not dict or set(binding) != keys
            or type(binding['schema']) is not int or binding['schema'] not in (1, 2)
            or binding['kind'] != 'owner-local-native-extension'
            or type(binding['native_additions']) is not int
            or binding['native_additions'] != len(native.FILES) + 1
            or not _digest(binding['source_commit'], 40)
            or any(not _digest(binding[name]) for name in
                   ('core_manifest_sha256', 'derived_manifest_sha256', 'native_manifest_sha256'))):
        raise TrustError('Invalid local update binding.')
    value = binding.get('local_audio')
    if value is not None and (type(value) is not dict or set(value) != {'snapshot', 'setup_lock_sha256'}
                              or not _digest(value['setup_lock_sha256'])):
        raise TrustError('Invalid local audio preparation binding.')
    return binding


def _audio_pins(root, manifest, expected):
    if not _digest(expected) or manifest.get('files', {}).get(_AUDIO_LOCK) != expected:
        raise TrustError('The authenticated core requires a different local audio source lock.')
    raw = read_bytes(Path(root) / _AUDIO_LOCK, 65536)
    if _sha(raw) != expected:
        raise TrustError('The admitted local audio source lock changed.')
    value = json_value(raw)
    archive = value.get('archive') if type(value) is dict else None
    upstream = value.get('upstream_source') if type(value) is dict else None
    if (type(archive) is not dict or type(upstream) is not dict
            or archive.get('sha256') != audio_runtime.FFMPEG_ARCHIVE_SHA256
            or archive.get('size_bytes') != audio_runtime.FFMPEG_ARCHIVE_BYTES
            or archive.get('url') != audio_runtime.FFMPEG_ARCHIVE_URL
            or upstream.get('commit') != audio_runtime.FFMPEG_SOURCE_COMMIT):
        raise TrustError('The signed core and reviewed local audio pins differ.')


def _inventory(root, manifest):
    """Allow only the sealed program tree and its separately installed venv."""
    expected = set(manifest['files']) | {_MANIFEST}
    directories = {parent.as_posix() for name in expected
                   for parent in PurePosixPath(name).parents if parent.parts}
    pending, seen, seen_dirs = [root], set(), set()
    while pending:
        current = pending.pop()
        directory(current)
        for path in current.iterdir():
            name = path.relative_to(root).as_posix()
            if name == '.venv':
                directory(path)
            elif name in directories:
                directory(path)
                seen_dirs.add(name)
                pending.append(path)
            elif name in expected:
                file_info(path)
                seen.add(name)
            else:
                raise TrustError('Unexpected owner-local program object: ' + name)
    if seen != expected or seen_dirs != directories:
        raise TrustError('The owner-local program inventory is incomplete.')


def _candidate_pins(core, native_files):
    if core.get('files', {}).get(_PROVENANCE['provenance/source-lock.json']) != native.SOURCE_LOCK_SHA256:
        raise TrustError('The signed core requires a different native source lock.')
    if any(core['files'].get(candidate) != native_files.get(carried)
           for carried, candidate in _PROVENANCE.items()):
        raise TrustError('The signed core and local native provenance differ.')


def trusted_installer_verifier(path, reviewed_sha256):
    """Load an explicitly pinned host verifier, never proposed target code."""
    if not _digest(reviewed_sha256):
        raise TrustError('An independently reviewed installer-verifier digest is required.')
    path = Path(path).absolute()
    raw = read_bytes(path, 2 * 1024**2)
    if _sha(raw) != reviewed_sha256:
        raise TrustError('The trusted installer verifier changed after review.')
    module = OwnerLocalWindowsBundleAdapter._module(path, raw)
    if not callable(getattr(module, 'verify', None)):
        raise TrustError('The configured installer verifier is unavailable.')
    return module.verify


def owner_local_transaction(app, program, work, policy, anchor, verify_bundle, *, timeout=900):
    """Select the existing portable transaction for an external trusted host.

    The native adapter owns real cross-process exclusion. This external worker
    has no desktop jobs; it must not use an interpreter or imported application
    inside the directory it is about to replace. The protected anchor must
    already exist: this entrypoint never provisions or resets it.
    """
    if os.name != 'nt':
        raise TrustError('Owner-local application maintenance requires native Windows.')
    program = Path(program).absolute()
    for location in (Path(sys.executable).absolute(), Path(sys.prefix).absolute(), Path(__file__).absolute()):
        if location.is_relative_to(program):
            raise TrustError('Close Resonance and run maintenance from the reviewed external host, outside this program folder.')
    WindowsBundleAdapter._require_portable(program)
    anchor.load()
    adapter = OwnerLocalWindowsBundleAdapter(verify_bundle, host_bundle=program, timeout=timeout)
    return UpdateTransaction(app, program, work, policy, anchor, adapter, idle_lease=nullcontext)


class OwnerLocalWindowsBundleAdapter(WindowsBundleAdapter):
    """Use the ordinary portable updater with an explicit local preparation step.

    ``host_bundle`` is the current trusted installation. No proposed helper is
    imported, no download runs, and the original TUF target identity is never
    rewritten. An explicit runtime is allowed only as the same verified pinned
    local supplement; otherwise the current installation supplies those files.
    """
    def __init__(self, verify_bundle, *, host_bundle: Path,
                 native_runtime: Path | None = None, bootstrap_python=None, timeout=900):
        super().__init__(verify_bundle, bootstrap_python=bootstrap_python, timeout=timeout)
        self.host_bundle = Path(host_bundle).absolute()
        self.native_runtime = Path(native_runtime).absolute() if native_runtime is not None else None
        self._maintenance_owner = None

    @contextmanager
    def maintenance_lease(self, installed, journal):
        with owner_local_lease(installed, exclusive=True) as held:
            state = owner_local_state(installed)
            if state is not None:
                if os.path.normcase(state['journal']) != os.path.normcase(str(Path(journal).absolute())):
                    raise TrustError('The owner-local installation belongs to a different recovery workspace.')
                if state['state'] == 'pending' and not os.path.lexists(journal):
                    raise TrustError('Pending owner-local maintenance has no recovery journal. Preserve the program and use owner recovery.')
                if state['state'] == 'pending':
                    checkpoint = json_value(read_bytes(journal, 16384), maximum=16384)
                    if type(checkpoint) is not dict or checkpoint.get('transaction') != state['transaction']:
                        raise TrustError('The pending owner-local state belongs to another update transaction.')
            if self._maintenance_owner is not None:
                raise TrustError('Owner-local maintenance is already active.')
            self._maintenance_owner = held
            try:
                yield
            finally:
                self._maintenance_owner = None

    def note_phase(self, installed, journal, record):
        if self._maintenance_owner is None:
            raise TrustError('Owner-local update admission requires the actual exclusive installation lease.')
        audio_digest = None
        if record['phase'] in ('complete', 'rolled-back'):
            try:
                audio_digest = self._terminal_audio_successor(installed, journal, record)
            except (ValueError, OSError) as error:
                raise TrustError('Local audio successor publication refused: ' + str(error)) from error
        owner_local_phase(installed, journal, record, owner=self._maintenance_owner,
                          audio_successor_sha256=audio_digest)
        if audio_digest is not None:
            # A changed proof blocks ordinary entrypoints through the same
            # maintenance-state reader, even after a terminal journal write.
            owner_local_state(installed)

    def _terminal_audio_successor(self, installed, journal, record):
        installed, journal = Path(installed).absolute(), Path(journal).absolute()
        control = owner_local_control(installed)
        self._maintenance_owner.check(control, True)
        if json_value(read_bytes(journal, 16384), maximum=16384) != record:
            raise TrustError('The audio successor differs from the actual terminal update journal.')
        if record.get('version') != 3:
            audio_runtime.verify_local_setup_audio_snapshot(installed, None)
            return None
        token = record['transaction']
        proof_path = journal.parent / ('native-binding-' + token + '.json')
        proof_raw = read_bytes(proof_path, 16384)
        core_raw = read_bytes(journal.parent / ('core-manifest-' + token + '.json'), native.MAX_MANIFEST)
        if (_sha(proof_raw) != record['native_binding_sha256']
                or _sha(core_raw) != record['core_manifest_sha256']):
            raise TrustError('The captured preparation proof changed before audio publication.')
        binding = _binding_value(proof_raw)
        if (binding['source_commit'] != record['release']['source_commit']
                or binding['derived_manifest_sha256'] != record['candidate_manifest_sha256']
                or binding['core_manifest_sha256'] != record['core_manifest_sha256']):
            raise TrustError('The terminal audio proof differs from its authenticated candidate.')
        local_audio = binding.get('local_audio')
        if local_audio is None:
            audio_runtime.verify_local_setup_audio_snapshot(installed, None)
            return None
        snapshot = local_audio['snapshot']
        audio_runtime.verify_local_setup_audio_snapshot(installed, snapshot)
        current_raw = read_bytes(installed / _MANIFEST, native.MAX_MANIFEST)
        current = json_value(current_raw, maximum=native.MAX_MANIFEST)
        expected_manifest = record['candidate_manifest_sha256'] if record['phase'] == 'complete' else record['previous_manifest_sha256']
        expected_source = record['release']['source_commit'] if record['phase'] == 'complete' else snapshot['previous_source_commit']
        if (_sha(current_raw) != expected_manifest or self.verify(installed) != expected_manifest
                or current.get('source_commit') != expected_source
                or snapshot['previous_manifest_sha256'] != record['previous_manifest_sha256']):
            raise TrustError('The terminal audio successor does not match the verified program.')
        _audio_pins(installed, current, local_audio['setup_lock_sha256'])
        if record['phase'] == 'rolled-back' and snapshot['previous_successor'] is None:
            # A predates this protocol. Its immutable original receipt already
            # matches A; keep schema1 readiness readable by its old entrypoint.
            return None
        value = audio_runtime.owner_audio_successor(
            snapshot, program=installed, transaction=token,
            source_commit=expected_source, manifest_sha256=expected_manifest,
            native_binding_sha256=record['native_binding_sha256'], phase=record['phase'],
            preparation=binding)
        raw = json_bytes(value)
        if len(raw) > 8192:
            raise TrustError('The terminal local audio successor exceeds its byte budget.')
        path = owner_local_audio_path(installed, token)
        if os.path.lexists(path):
            if read_bytes(path, 8192) != raw:
                raise TrustError('A different audio successor already occupies this transaction.')
        else:
            atomic_write(path, raw)
        if read_bytes(path, 8192) != raw:
            raise TrustError('The published audio successor changed.')
        return _sha(raw)

    def verify(self, root):
        root = directory(root)
        actual = super().verify(root)
        raw = read_bytes(root / _MANIFEST, native.MAX_MANIFEST)
        manifest = json_value(raw, maximum=native.MAX_MANIFEST)
        _inventory(root, manifest)
        try:
            _, enclosing = native._bundle_admission(root)
        except (ValueError, OSError) as error:
            raise TrustError('The owner-local native inventory is invalid: ' + str(error)) from error
        if _sha(raw) != actual or enclosing != actual:
            raise TrustError('The owner-local manifest changed during verification.')
        return actual

    @staticmethod
    def _helper_bytes(root, manifest, name):
        relative = _HELPERS + name + '.py'
        raw = read_bytes(root / relative, 2 * 1024**2)
        if _sha(raw) != manifest['files'].get(relative):
            raise TrustError('The trusted local preparation helper is outside the installed inventory.')
        return raw

    @staticmethod
    def _module(path, raw):
        # Execute exactly the admitted bytes, avoiding a loader's second open
        # and bytecode writes into the sealed installation.
        module = ModuleType('_carr_owner_update_' + path.stem)
        module.__file__ = str(path)
        exec(compile(raw, module.__file__, 'exec', dont_inherit=True), module.__dict__)
        return module

    def prepare_candidate(self, root, release, *, installed, previous_manifest_sha256, cancelled):
        root, installed = directory(root), directory(installed)
        if directory(self.host_bundle) != installed:
            raise TrustError('Local update helpers must come from the current trusted installation.')
        _cancel(cancelled)
        self._verify_release(root, release)
        core_raw = read_bytes(root / _MANIFEST, native.MAX_MANIFEST)
        core = json_value(core_raw, maximum=native.MAX_MANIFEST)
        if 'application-source.json' not in core['files']:
            raise TrustError('The signed core lacks its exact application wheel source receipt.')
        host_digest = self.verify(installed)
        if host_digest != previous_manifest_sha256:
            raise TrustError('The trusted previous bundle manifest changed before local preparation.')
        host_raw = read_bytes(installed / _MANIFEST, native.MAX_MANIFEST)
        if _sha(host_raw) != host_digest:
            raise TrustError('The trusted installation changed before local preparation.')
        host = json_value(host_raw, maximum=native.MAX_MANIFEST)
        try:
            audio_snapshot = audio_runtime.local_setup_audio_snapshot(installed)
        except (ValueError, OSError) as error:
            raise TrustError('The previous local audio installation is not admitted: ' + str(error)) from error
        local_audio = None
        if audio_snapshot is not None:
            lock_digest = host['files'].get(_AUDIO_LOCK)
            _audio_pins(root, core, lock_digest)
            local_audio = dict(snapshot=audio_snapshot, setup_lock_sha256=lock_digest)
        runtime = directory(self.native_runtime if self.native_runtime is not None
                            else installed / native.DIRECTORY)
        try:
            report, files = native._verify_native_runtime(runtime)
            native_files = dict(files, **{native.MANIFEST: report['manifest_sha256']})
            _candidate_pins(core, native_files)
            # Validate the permitted relationship before copying any program
            # bytes; the actual derived inventory is independently checked below.
            proposed = dict(core, bundled_native_runtime=True,
                            files={**core['files'], **{native.DIRECTORY + '/' + name: checksum
                                                     for name, checksum in native_files.items()}})
            native.bind_core_extension(core, proposed, native_files)
        except (ValueError, OSError) as error:
            raise TrustError('The signed core cannot use this local native supplement: ' + str(error)) from error
        _cancel(cancelled)
        helpers = {name: self._helper_bytes(installed, host, name)
                   for name in ('install_windows', 'add_native_runtime')}
        total = 0
        for name in core['files']:
            _cancel(cancelled)
            total += file_info(root / name).st_size
        if shutil.disk_usage(root.parent).free < total + native.MAX_BYTES + native.MAX_MANIFEST + 16 * 1024**2:
            raise TrustError('Not enough free space to prepare the local update safely.')
        with tempfile.TemporaryDirectory(prefix='.owner-local-update-', dir=root.parent) as scratch:
            scratch = directory(scratch)
            trusted = scratch / 'trusted-helpers'
            trusted.mkdir()
            for name, raw in helpers.items():
                atomic_write(trusted / (name + '.py'), raw)
            installer = self._module(trusted / 'install_windows.py', helpers['install_windows'])
            attachment = self._module(trusted / 'add_native_runtime.py', helpers['add_native_runtime'])
            derived = scratch / 'derived'
            parameters = inspect.signature(attachment.attach_runtime).parameters
            if {'installer', 'cancelled'}.issubset(parameters):
                attachment.attach_runtime(root, runtime, derived, installer=installer, cancelled=cancelled)
            elif tuple(parameters) == ('bundle', 'runtime', 'output'):
                # Already shipped A helpers use this exact three-argument API.
                # Their relative installer import reads only our sealed A
                # snapshot mirror, never the proposed B helper or mutable A
                # pathname. They copy bounded admitted files before any A move.
                previous_path = list(sys.path)
                try:
                    _cancel(cancelled)
                    attachment.attach_runtime(root, runtime, derived)
                finally:
                    sys.path[:] = previous_path
                for name, raw in helpers.items():
                    if read_bytes(trusted / (name + '.py'), 2 * 1024**2) != raw:
                        raise TrustError('The trusted preparation helper snapshot changed.')
            else:
                raise TrustError('The installed local attachment helper has an unsupported interface.')
            _cancel(cancelled)
            derived_digest = self.verify(derived)
            binding = json_bytes(dict(schema=2, kind='owner-local-native-extension',
                source_commit=release.source_commit, core_manifest_sha256=_sha(core_raw),
                derived_manifest_sha256=derived_digest,
                native_manifest_sha256=report['manifest_sha256'], native_additions=len(native_files),
                local_audio=local_audio))
            self.verify_binding(derived, core_raw, binding)
            self._verify_release(root, release)
            if (read_bytes(root / _MANIFEST, native.MAX_MANIFEST) != core_raw
                    or self.verify(installed) != host_digest):
                raise TrustError('The authenticated core or trusted installation changed during local preparation.')
            _cancel(cancelled)
            retained = scratch / 'core'
            os.rename(root, retained)
            try:
                os.rename(derived, root)
                sync_directory(root.parent)
            except BaseException:
                if not os.path.lexists(root):
                    os.rename(retained, root)
                    sync_directory(root.parent)
                raise
        _cancel(cancelled)
        return CandidatePreparation(core_manifest=core_raw, binding=binding)

    def verify_binding(self, root, core_raw, binding_raw):
        root = directory(root)
        core = json_value(core_raw, maximum=native.MAX_MANIFEST)
        binding = _binding_value(binding_raw)
        actual = self.verify(root)
        local_raw = read_bytes(root / _MANIFEST, native.MAX_MANIFEST)
        local = json_value(local_raw, maximum=native.MAX_MANIFEST)
        if (type(core) is not dict or core.get('source_commit') != binding['source_commit']
                or local.get('source_commit') != binding['source_commit']
                or _sha(core_raw) != binding['core_manifest_sha256']
                or actual != binding['derived_manifest_sha256'] or _sha(local_raw) != actual):
            raise TrustError('The locally prepared candidate differs from its authenticated core binding.')
        try:
            report, files = native._verify_native_runtime(root / native.DIRECTORY)
            if report['manifest_sha256'] != binding['native_manifest_sha256']:
                raise TrustError('The local native manifest differs from the captured binding.')
            native_files = dict(files, **{native.MANIFEST: report['manifest_sha256']})
            _candidate_pins(core, native_files)
            native.bind_core_extension(core, local, native_files)
        except (ValueError, OSError) as error:
            raise TrustError('The local update binding failed verification: ' + str(error)) from error
        local_audio = binding.get('local_audio')
        try:
            if local_audio is None:
                audio_runtime.verify_local_setup_audio_snapshot(self.host_bundle, None)
            else:
                _audio_pins(root, core, local_audio['setup_lock_sha256'])
                audio_runtime.verify_local_setup_audio_snapshot(self.host_bundle, local_audio['snapshot'])
        except (ValueError, OSError) as error:
            raise TrustError('The captured local audio binding failed verification: ' + str(error)) from error
