"""Local provider choices, separate from credentials and task authorization.

Library/workspace preferences only preselect a reviewed task. A task override
is explicit, binds one current account, and never authorizes a fallback. Backup
preserves non-secret choices as inert history until fresh choices are reviewed.
"""
from dataclasses import asdict, dataclass
from hashlib import sha256
from pathlib import Path, PurePosixPath, PureWindowsPath
import os
import re
import secrets

from .providers import (CAPABILITIES, JobApproval, ProfileStore, ProviderError,
                        ProviderProfile, _atomic_json, _json, _plain)
from .provider_audio import AUDIO_CAPABILITIES
from .security._files import directory, json_value, read_bytes
from .ingest.writer_guard import exclusive_writer

SCHEMA = 'carr-provider-preferences/2'
LEGACY_SCHEMA = 'carr-provider-preferences/1'
MODES = ('LOCAL_ONLY', 'APPROVED_REMOTE', 'HYBRID')
TASK_CAPABILITIES = CAPABILITIES | AUDIO_CAPABILITIES | {'translation'}
FILENAME = 'api-preferences.json'
SCOPE_FILENAME = 'api-preference-scope.json'
SCOPE_SCHEMA = 'carr-provider-preference-scope/1'
MAX_BYTES = 256 * 1024
MAX_PROJECTS = 256
MAX_ACCOUNTS = 128
_ID = re.compile(r'[A-Za-z0-9][A-Za-z0-9._-]{0,127}')


def _identity(value):
    if type(value) is not str or _ID.fullmatch(value) is None:
        raise ProviderError('Choose a valid library or project preference scope.')
    return value


def physical_root_scope(root):
    """Read live continuity without creating or restoring any task authority.

    The nonce is excluded from library backups. It distinguishes a replacement
    directory even when the filesystem recycles its former inode/file ID.
    Ordinary edits and restarts retain it; passive inspection never creates it.
    """
    root = directory(Path(root).absolute())
    before = root.stat()
    try:
        raw = read_bytes(root / SCOPE_FILENAME, 256)
    except FileNotFoundError:
        return None
    value = json_value(raw, maximum=256)
    if (type(value) is not dict or set(value) != {'schema', 'nonce'}
            or value['schema'] != SCOPE_SCHEMA or type(value['nonce']) is not str
            or re.fullmatch('[0-9a-f]{64}', value['nonce']) is None):
        raise ProviderError('The current library identity is invalid. Review its settings.')
    after = directory(root).stat()
    if (before.st_dev, before.st_ino) != (after.st_dev, after.st_ino):
        raise ProviderError('The selected library changed during preference review.')
    return sha256(_json({'path': os.path.normcase(str(root)),
                        'device': after.st_dev, 'inode': after.st_ino,
                        'nonce': value['nonce']})).hexdigest()


def _ensure_physical_root_scope(root):
    """Create only live identity, under the caller's existing library writer."""
    scope = physical_root_scope(root)
    if scope is None:
        synchronized = _atomic_json(Path(root) / SCOPE_FILENAME,
            {'schema': SCOPE_SCHEMA, 'nonce': secrets.token_hex(32)})
        if synchronized is False:
            raise ProviderError('The library identity could not be synchronized. Review the settings again.')
        scope = physical_root_scope(root)
    if scope is None:
        raise ProviderError('The selected library changed before review completed.')
    return scope


def _mode(value):
    if type(value) is not str or value not in MODES:
        raise ProviderError('Choose LOCAL ONLY, APPROVED REMOTE or HYBRID.')
    return value


@dataclass(frozen=True)
class ProfileChoice:
    id: str
    fingerprint: str

    def __post_init__(self):
        _identity(self.id)
        if type(self.fingerprint) is not str or re.fullmatch('[0-9a-f]{64}', self.fingerprint) is None:
            raise ProviderError('Choose an exact saved provider account.')

    @classmethod
    def of(cls, profile):
        if type(profile) is not ProviderProfile:
            raise ProviderError('Choose a saved provider account.')
        return cls(profile.id, profile.fingerprint)

    def current(self, profiles):
        profile = next((p for p in profiles if p.id == self.id), None)
        if profile is None or profile.fingerprint != self.fingerprint:
            raise ProviderError('A saved provider choice changed or was removed. Select the account again.')
        return profile


@dataclass(frozen=True)
class ProviderPreferences:
    mode: str = 'LOCAL_ONLY'
    allowed: tuple[ProfileChoice, ...] = ()
    defaults: tuple[tuple[str, ProfileChoice], ...] = ()

    def __post_init__(self):
        _mode(self.mode)
        if (type(self.allowed) is not tuple or len(self.allowed) > MAX_ACCOUNTS
                or any(type(p) is not ProfileChoice for p in self.allowed)
                or len({p.id for p in self.allowed}) != len(self.allowed)):
            raise ProviderError('Choose distinct saved accounts for this project.')
        if (type(self.defaults) is not tuple or len(self.defaults) > len(TASK_CAPABILITIES)
                or any(type(row) is not tuple or len(row) != 2 or type(row[0]) is not str
                       or row[0] not in TASK_CAPABILITIES or type(row[1]) is not ProfileChoice
                       for row in self.defaults)
                or len({row[0] for row in self.defaults}) != len(self.defaults)):
            raise ProviderError('Choose one default account for each supported task.')

    def to_dict(self):
        return {'mode': self.mode, 'allowed': [asdict(p) for p in self.allowed],
                'defaults': {name: asdict(p) for name, p in self.defaults}}

    @classmethod
    def from_dict(cls, value):
        if (type(value) is not dict or set(value) != {'mode', 'allowed', 'defaults'}
                or type(value['allowed']) is not list or type(value['defaults']) is not dict):
            raise ProviderError('Unsupported provider preferences.')
        def choice(row):
            if type(row) is not dict or set(row) != {'id', 'fingerprint'}:
                raise ProviderError('Unsupported saved provider choice.')
            return ProfileChoice(**row)
        return cls(value['mode'], tuple(choice(p) for p in value['allowed']),
                   tuple((name, choice(p)) for name, p in sorted(value['defaults'].items())))


@dataclass(frozen=True)
class PreferenceSnapshot:
    project: str
    preferences: ProviderPreferences
    token: str | None
    library_scope: str | None
    restored_inactive: bool = False


def decode_preferences(raw):
    """Strict portable data admission; decoding never activates an account or mode."""
    if type(raw) is not bytes or not 0 < len(raw) <= MAX_BYTES:
        raise ProviderError('Provider preferences exceed their size limit.')
    try:
        value = json_value(raw, maximum=MAX_BYTES)
        if type(value) is not dict or value.get('schema') not in (SCHEMA, LEGACY_SCHEMA):
            raise ValueError
        keys = {'schema', 'library_root', 'projects'}
        if value['schema'] == SCHEMA:
            keys.add('root_scope')
            if type(value.get('root_scope')) is not str or re.fullmatch('[0-9a-f]{64}', value['root_scope']) is None:
                raise ValueError
        if (set(value) != keys or type(value['library_root']) is not str
                or not 0 < len(value['library_root']) <= 32768 or '\x00' in value['library_root']
                or not (PurePosixPath(value['library_root']).is_absolute()
                        or PureWindowsPath(value['library_root']).is_absolute())
                or type(value['projects']) is not dict or len(value['projects']) > MAX_PROJECTS):
            raise ValueError
        value['library_root'].encode('utf-8', errors='strict')
        for project, preferences in value['projects'].items():
            _identity(project)
            ProviderPreferences.from_dict(preferences)
        return value
    except ProviderError:
        raise
    except (ValueError, TypeError, RecursionError, OverflowError):
        raise ProviderError('Provider preferences are invalid. No default account or remote mode was enabled.') from None


@dataclass(frozen=True)
class TaskPolicy:
    library_root: str
    project: str
    mode: str
    allowed: tuple[ProfileChoice, ...]
    preference_token: str | None
    library_scope: str
    explicit_override: bool = False

    def __post_init__(self):
        _identity(self.project)
        _mode(self.mode)
        if (type(self.library_root) is not str or not self.library_root
                or type(self.allowed) is not tuple or len(self.allowed) != 1
                or type(self.allowed[0]) is not ProfileChoice
                or type(self.explicit_override) is not bool):
            raise ProviderError('Review one exact account for this provider task.')
        if type(self.library_scope) is not str or re.fullmatch('[0-9a-f]{64}', self.library_scope) is None:
            raise ProviderError('Review the current physical library for this provider task.')
        if self.preference_token is not None and (type(self.preference_token) is not str
                or re.fullmatch('[0-9a-f]{64}', self.preference_token) is None):
            raise ProviderError('Reopen the provider task preferences.')

    def check(self, store, profile):
        snapshot = store.load(self.project)
        if (str(store.root) != self.library_root or snapshot.library_scope != self.library_scope
                or snapshot.token != self.preference_token):
            raise ProviderError('Provider preferences changed after review. Review the task again.')
        selected = self.allowed[0].current(store.profiles.profiles())
        if selected != profile:
            raise ProviderError('This account is outside the reviewed provider task.')
        if self.mode == 'LOCAL_ONLY' and not profile.local:
            raise ProviderError('LOCAL ONLY blocks remote accounts. Explicitly review a task mode override.')
        return selected

    def approval(self, store, profile, request, *, job_id, budget_micros, max_calls=1):
        self.check(store, profile)
        return JobApproval(job_id, profile.fingerprint, (request.fingerprint(profile),),
                           budget_micros=budget_micros, max_calls=max_calls,
                           mode=self.mode, allow_loopback=profile.local)


class ProviderPreferenceStore:
    def __init__(self, root, profiles=None):
        self.root = _plain(Path(root).absolute(), directory=True)
        self.path = self.root / FILENAME
        self.profiles = profiles or ProfileStore(self.root / 'api-connections.json')
        if Path(self.profiles.path).absolute() != self.root / 'api-connections.json':
            raise ProviderError('Provider preferences require this library\'s connection profiles.')
        self.warning = ''

    def _scope(self):
        return physical_root_scope(self.root)

    def _read(self):
        _plain(self.path)
        try:
            raw = read_bytes(self.path, MAX_BYTES)
        except FileNotFoundError:
            return {}, None, False, self._scope()
        value = decode_preferences(raw)
        scope = self._scope()
        inactive = (value['schema'] != SCHEMA or value['library_root'] != str(self.root)
                    or value['root_scope'] != scope)
        # Preserve every byte on read. Historical v1 has no physical-root
        # identity, so it remains inspectable data until an explicit fresh save.
        projects = ({} if inactive else
                    {_identity(k): ProviderPreferences.from_dict(v) for k, v in value['projects'].items()})
        return projects, sha256(raw).hexdigest(), inactive, scope

    def load(self, project='library'):
        _identity(project)
        projects, token, inactive, scope = self._read()
        return PreferenceSnapshot(project, projects.get(project, ProviderPreferences()), token, scope, inactive)

    def save(self, preferences, *, project='library', expected_token=None):
        if type(preferences) is not ProviderPreferences:
            raise ProviderError('Choose reviewed provider preferences.')
        _identity(project)
        self.warning = ''
        with exclusive_writer(self.root, timeout=10):
            projects, token, inactive, scope = self._read()
            if inactive:
                raise ProviderError('Restored provider choices are inactive. Use Review restored choices before saving settings.')
            if token != expected_token:
                raise ProviderError('Provider preferences changed. Reopen them before saving.')
            if scope is None:
                scope = _ensure_physical_root_scope(self.root)
                current_projects, current_token, current_inactive, current_scope = self._read()
                if (current_token != token or current_projects != projects
                        or current_inactive or current_scope != scope):
                    raise ProviderError('The selected library changed before settings were saved.')
            profiles = self.profiles.profiles()
            for choice in preferences.allowed:
                choice.current(profiles)
            for capability, choice in preferences.defaults:
                if capability not in choice.current(profiles).capabilities:
                    raise ProviderError('The chosen default account does not support this task.')
            projects[project] = preferences
            if len(projects) > MAX_PROJECTS:
                raise ProviderError('Too many saved provider preference scopes.')
            value = {'schema': SCHEMA, 'library_root': str(self.root), 'root_scope': scope,
                     'projects': {k: v.to_dict() for k, v in sorted(projects.items())}}
            if len(_json(value)) > MAX_BYTES:
                raise ProviderError('Provider preferences exceed their size limit.')
            if self._scope() != scope:
                raise ProviderError('The selected library changed before settings were saved.')
            published = _atomic_json(self.path, value)
            if published is False:
                self.warning = 'Preferences were published, but directory synchronization failed. Review them before use.'
            return self.load(project)

    def task(self, capability, *, project='library', override=None, mode=None):
        snapshot = self.load(project)
        preferences = snapshot.preferences
        profiles = self.profiles.profiles()
        if override is None:
            chosen = dict(preferences.defaults).get(capability)
            if chosen is None:
                raise ProviderError('No default account is saved for this task. Choose an account explicitly.')
        else:
            chosen = ProfileChoice.of(override)
        profile = chosen.current(profiles)
        if capability not in profile.capabilities:
            raise ProviderError('The chosen account does not support this task.')
        selected_mode = preferences.mode if mode is None else _mode(mode)
        if selected_mode == 'LOCAL_ONLY' and not profile.local:
            raise ProviderError('LOCAL ONLY blocks remote accounts. Explicitly review a task mode override.')
        if override is None and (not profile.local or preferences.allowed) and chosen not in preferences.allowed:
            raise ProviderError('The default account is not allowed for this project. Review its account list.')
        if snapshot.library_scope is None:
            # An explicit task can be prepared before preferences were saved.
            # Give its review stable live continuity before obtaining consent.
            with exclusive_writer(self.root, timeout=10):
                if self.load(project) != snapshot:
                    raise ProviderError('Provider preferences changed. Review the task again.')
                scope = _ensure_physical_root_scope(self.root)
                snapshot = self.load(project)
                if snapshot.library_scope != scope:
                    raise ProviderError('The selected library changed before review completed.')
        policy = TaskPolicy(str(self.root), project, selected_mode, (chosen,), snapshot.token,
                            snapshot.library_scope, explicit_override=override is not None or mode is not None)
        return profile, policy

    def record_review(self, policy, profile, request, approval, operation):
        """Retain readable per-job choices without content, credentials or grants."""
        if (type(approval) is not JobApproval
                or approval.request_hashes != (request.fingerprint(profile),)
                or approval.max_calls != 1):
            raise ProviderError('The task review must match its exact approved request.')
        return self.record_job_review(policy, profile, request.capability, approval, operation)

    def record_job_review(self, policy, profile, capability, approval, operation=None):
        """Record an existing typed job's approval without creating new authority.

        Translation keeps its established LOCAL_ONLY/APPROVED_REMOTE call
        schema. A HYBRID project policy only selects that exact local or remote
        account; it never broadens the saved call approval or enables fallback.
        """
        from .provider_capabilities import capability_record
        if (type(policy) is not TaskPolicy or type(approval) is not JobApproval
                or approval.profile_fingerprint != profile.fingerprint
                or approval.allow_loopback is not profile.local
                or approval.mode == 'LOCAL_ONLY' and not profile.local
                or policy.mode == 'LOCAL_ONLY' and approval.mode != 'LOCAL_ONLY'):
            raise ProviderError('The task policy must match its exact approved account and mode.')
        _identity(approval.job_id)
        if operation is not None:
            _identity(operation)
        manifest = capability_record(profile, capability)
        value = {'schema': 'carr-provider-task-review/1', 'library_root': str(self.root),
                 'project': policy.project, 'job_id': approval.job_id, 'operation_id': operation,
                 'mode': policy.mode, 'explicit_override': policy.explicit_override,
                 'call_approval_mode': approval.mode,
                 'allowed_profiles': [asdict(p) for p in policy.allowed],
                 'provider': profile.provider, 'model': profile.model, 'capability': capability,
                 'request_hashes': list(approval.request_hashes), 'max_calls': approval.max_calls,
                 'budget_micros': approval.budget_micros, 'currency': approval.currency,
                 'billed_cost': 'unknown', 'usage': 'not supplied',
                 'capability_manifest': manifest,
                 'execution_authority': 'not portable; explicit task approval and current ledger required'}
        # Share the profile/preference writer boundary so two tasks cannot
        # replace an earlier durable review under the same saved job identity.
        with exclusive_writer(self.root, timeout=10):
            policy.check(self, profile)
            folder = directory(self.root / 'api-task-reviews', create=True)
            path = folder / (approval.job_id + '.json')
            if path.exists():
                raise ProviderError('This reviewed provider job already exists. Review its operation before retrying.')
            if _atomic_json(path, value) is False:
                raise ProviderError('Task review was published but not synchronized. No request was sent.')
            return path
