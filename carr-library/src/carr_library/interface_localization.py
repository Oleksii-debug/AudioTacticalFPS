"""English-first presentation messages and an inert selected-library locale.

The stdlib gettext interface resolves only application-owned message keys.
Current non-English packs are passive candidates: unconverted application
surfaces prevent activation even when every declared key is present.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import gettext
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import re
import string
import tempfile
from types import MappingProxyType

from .audio import jobs as _files
from .ingest.writer_guard import exclusive_writer
from .language_qualification.catalog import canonical_language_tag, load_catalog

PREFERENCE_FILENAME = 'interface-language.json'
MAX_PREFERENCE_BYTES = 4096
MAX_PACK_BYTES = 512 * 1024
MAX_MESSAGE_BYTES = 4096
PACK_SCHEMA = 'carr-interface-pack/1'
PREFERENCE_SCHEMA = 'carr-interface-preference/1'
INVENTORY_VERSION = 'keyboard-tools-and-interface-language/1'
# A pack cannot override this source-owned migration boundary. This foundation
# does not advertise translated application UI while these owners remain.
UNCONVERTED_SURFACES = (
    'desktop-and-module-dialogs', 'reader-and-source-review',
    'command-metadata-and-domain-errors', 'installed-help-and-accessibility-review',
)
_ENGLISH = MappingProxyType({
    "context.main": "Main window",
    "context.reader": "Reading Desk",
    "keyboard.title": "Keyboard shortcuts",
    "keyboard.explanation": "Choose a context and command. Type a combination such as Ctrl+Shift+J; leave it empty to remove it. Changes take effect only when you choose Save.",
    "keyboard.context": "Command context",
    "keyboard.filter": "Filter commands",
    "keyboard.filter_name": "Filter keyboard commands",
    "keyboard.commands_name": "Commands and their current shortcuts",
    "keyboard.shortcut": "Shortcut for selected command",
    "keyboard.shortcut_name": "Shortcut for selected command; leave empty to unassign",
    "keyboard.assign": "&Assign shortcut",
    "keyboard.reset_selected": "Reset se&lected",
    "keyboard.reset_all": "Reset all &defaults",
    "keyboard.import": "&Import keymap...",
    "keyboard.export": "&Export keymap...",
    "keyboard.status_name": "Keyboard settings status",
    "common.save": "&Save",
    "common.cancel": "Cancel",
    "common.unassigned": "Not assigned",
    "keyboard.choose_command": "Choose a command first.",
    "keyboard.assigned": "Shortcut assigned in this draft. Choose Save to apply the changes.",
    "keyboard.selected_reset": "Default restored for this command in the draft. Choose Save to apply.",
    "keyboard.all_reset": "All default shortcuts are selected in this draft. Choose Save to apply.",
    "keyboard.import_title": "Import keyboard shortcuts",
    "keyboard.export_title": "Export keyboard shortcuts",
    "keyboard.imported": "Keymap imported into the draft. Review it and choose Save to apply.",
    "keyboard.import_failed": "Keymap not imported; the current draft was kept. {error}",
    "keyboard.exported": "The draft keymap was exported. Application shortcuts change only after Save.",
    "keyboard.export_failed": "Keymap not exported. {error}",
    "keyboard.root_changed": "The active library folder changed. Close and reopen keyboard settings.",
    "keyboard.save_failed": "Shortcuts were not saved. {error}",
    "keyboard.row": "{label} — {shortcut}",
    "launcher.title": "Find a command",
    "launcher.explanation": "Search commands. Use Tab to choose a result, then Run command.",
    "launcher.search_name": "Search commands by name",
    "launcher.results_name": "Matching commands and shortcuts",
    "launcher.status_name": "Command availability",
    "launcher.run": "&Run command",
    "launcher.ready": "Ready to run.",
    "launcher.unavailable": "This command is unavailable in the current view.",
    "launcher.unavailable_suffix": " — unavailable",
    "menu.options": "&Options",
    "menu.find": "&Find a command...",
    "menu.keyboard": "&Keyboard shortcuts...",
    "menu.language": "&Interface language...",
    "locale.command_label": "Interface language",
    "help.navigation": "Alt opens the native menus. Alt+O opens Options. Tab and Shift+Tab move between controls.",
    "help.launcher": "Use Options, Find a command to search commands by name and run the selected action.",
    "help.keyboard": "Options, Keyboard shortcuts edits separate Main window and Reading Desk bindings.",
    "help.scope": "These shortcuts work inside this application. Your usual text-editing and screen-reader keys remain available.",
    "help.main": "Current Main window shortcuts:",
    "help.row": "{shortcut}: {label}",
    "help.reader": "Within the Reading Desk, open Reader keyboard guide for its current contextual bindings.",
    "help.selections": "Choose a library or research topic before running scoped actions. The original handlers still check access and selections.",
    "help.import": "Library, Import Center manages files, folders and resumable import queues.",
    "help.academic": "Academic library manages references, reading progress, tags and notes. Bibliography exports references.",
    "help.search": "Research Search Center searches only the libraries you explicitly select.",
    "help.originals": "Original source text stays read-only. Put your commentary in Evidence and Notes.",
    "help.quotations": "Reading or bookmarks do not approve quotations. Unknown printed pagination remains unknown.",
    "locale.title": "Interface language",
    "locale.explanation": "English is the active interface language. Ukrainian and Slovak interface resources are planned. Reading, pronunciation and progress-notice languages are separate.",
    "locale.coverage": "The message boundary currently covers keyboard tools and this form. Other application messages and help still require migration. Non-English packs cannot be activated for this build.",
    "locale.selection": "Interface language for the next window",
    "locale.english": "English (current complete default)",
    "locale.status_name": "Interface language status",
    "locale.review": "&Review local pack...",
    "locale.reset": "Reset to &English",
    "locale.save": "&Save preference",
    "locale.close": "&Close",
    "locale.review_title": "Review interface language pack",
    "locale.reviewed": "Candidate pack {locale}: {messages} messages match this inventory. SHA-256: {sha256}. It remains inactive because application message migration is incomplete.",
    "locale.review_failed": "Language pack was not admitted. {error}",
    "locale.saved": "English preference saved. Existing editors and jobs keep their current presentation.",
    "locale.save_failed": "Interface language preference was not saved. {error}",
    "locale.committed": "The preference was published, but final confirmation failed. Reopen this form to read the saved state. {error}",
    "locale.fallback": "The requested interface language is unavailable for this build. English is active for the entire interface; the saved request was kept. {reason}",
    "locale.changed": "The active library or interface preference changed. Close and reopen this form.",
    "locale.default": "No interface language preference is saved. English is active.",
    "locale.active": "English is active. Saved preferences do not change reading text or voice languages.",
    "locale.invalid": "The saved interface preference could not be loaded. English is active and the original file was kept. {error}",
    "keyboard.file_filter": "Keymap JSON",
    "locale.file_filter": "Interface pack JSON"
})
_MNEMONIC_GROUPS = MappingProxyType({
    "keyboard.actions": [
        "keyboard.assign",
        "keyboard.reset_selected",
        "keyboard.reset_all",
        "keyboard.import",
        "keyboard.export",
        "common.save"
    ],
    "locale.actions": [
        "locale.review",
        "locale.reset",
        "locale.save",
        "locale.close"
    ],
    "options.menu": [
        "menu.find",
        "menu.keyboard",
        "menu.language"
    ]
})
_FORMATTER = string.Formatter()
_UNOBSERVED = object()
_HEX = re.compile(r'[0-9a-f]{64}\Z')
_LANGUAGE_ID = re.compile(r'selected-[0-9a-f]{24}\Z')


class InterfaceLanguageError(ValueError):
    pass


class InterfaceLanguageChanged(InterfaceLanguageError):
    pass


class InterfaceLanguageCancelled(InterfaceLanguageError):
    pass


def _json(value):
    return (json.dumps(value, sort_keys=True, ensure_ascii=False,
                       separators=(',', ':'), allow_nan=False) + '\n').encode('utf-8')


def _decode(raw, maximum):
    if type(raw) is not bytes or not 0 < len(raw) <= maximum:
        raise InterfaceLanguageError('Interface language data is empty or exceeds its byte allowance.')
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise InterfaceLanguageError('Duplicate interface language field.')
            result[key] = value
        return result
    def constant(_):
        raise InterfaceLanguageError('Nonfinite interface language value.')
    try:
        return json.loads(raw.decode('utf-8'), object_pairs_hook=unique,
                          parse_constant=constant)
    except (json.JSONDecodeError, UnicodeError, RecursionError) as exc:
        raise InterfaceLanguageError('Interface language data must be bounded UTF-8 JSON.') from exc


def _contract(template):
    if (type(template) is not str or not template or
            len(template.encode('utf-8')) > MAX_MESSAGE_BYTES or
            any(ord(c) < 32 and c != '\n' or ord(c) == 127 for c in template)):
        raise InterfaceLanguageError('An interface message is empty, invalid or too large.')
    fields = []
    try:
        for _, name, specification, conversion in _FORMATTER.parse(template):
            if name is not None:
                if (re.fullmatch(r'[a-z][a-z0-9_]*', name) is None
                        or specification or conversion):
                    raise InterfaceLanguageError('Interface messages use named data fields without expressions or format conversions.')
                fields.append(name)
    except ValueError as exc:
        raise InterfaceLanguageError('Invalid interface message format.') from exc
    return Counter(fields)


def _mnemonic(label):
    if '\n' in label or '\t' in label:
        raise InterfaceLanguageError('Menu and button labels must be single-line text.')
    result, index = [], 0
    while index < len(label):
        if label[index] == '&':
            index += 1
            if index >= len(label):
                raise InterfaceLanguageError('A mnemonic must name a character.')
            if label[index] != '&':
                if not label[index].isalnum():
                    raise InterfaceLanguageError('A mnemonic must be a letter or digit.')
                result.append(label[index].casefold())
        index += 1
    if len(result) != 1:
        raise InterfaceLanguageError('Each declared mnemonic label needs exactly one mnemonic.')
    return result[0]


def _validate_messages(messages):
    if type(messages) is not dict or set(messages) != set(_ENGLISH):
        raise InterfaceLanguageError('The language pack must contain every exact inventory key, without extras.')
    for key, original in _ENGLISH.items():
        if _contract(messages[key]) != _contract(original):
            raise InterfaceLanguageError('A translated message changed its named data fields.')
    for keys in _MNEMONIC_GROUPS.values():
        mnemonics = [_mnemonic(messages[key]) for key in keys]
        if len(set(mnemonics)) != len(mnemonics):
            raise InterfaceLanguageError('The language pack repeats a mnemonic in one control group.')
    for key, value in messages.items():
        if key.endswith('_name') and ('\n' in value or '\t' in value or '&' in value):
            raise InterfaceLanguageError('Accessible names must be explicit plain single-line text.')
    return dict(messages)


INVENTORY_SHA256 = sha256(_json({
    'version': INVENTORY_VERSION, 'messages': dict(_ENGLISH),
    'mnemonic_groups': dict(_MNEMONIC_GROUPS),
    'unconverted_surfaces': UNCONVERTED_SURFACES,
})).hexdigest()
ENGLISH_LANGUAGE_ID = 'selected-' + sha256('Англійська'.encode('utf-8')).hexdigest()[:24]
_ENGLISH_PACK = {
    'schema': PACK_SCHEMA, 'locale': 'en', 'language_id': ENGLISH_LANGUAGE_ID,
    'inventory_sha256': INVENTORY_SHA256, 'messages': dict(_ENGLISH),
    'provenance': 'Application source English messages; translation coverage is not implied.',
    'license': 'Same license as the containing application source.',
}
ENGLISH_PACK_SHA256 = sha256(_json(_ENGLISH_PACK)).hexdigest()


@dataclass(frozen=True)
class InterfacePack:
    locale: str
    language_id: str
    sha256: str
    messages: tuple[tuple[str, str], ...]
    raw: bytes


def validate_pack(raw):
    """Admit bounded passive data; admission is not activation or language review."""
    value = _decode(raw, MAX_PACK_BYTES)
    if (type(value) is not dict or set(value) != set(_ENGLISH_PACK)
            or value['schema'] != PACK_SCHEMA
            or value['inventory_sha256'] != INVENTORY_SHA256):
        raise InterfaceLanguageError('The language pack has an incompatible schema or message inventory.')
    locale = canonical_language_tag(value['locale'])
    if locale != value['locale']:
        raise InterfaceLanguageError('Use the canonical interface language tag spelling.')
    if type(value['language_id']) is not str or _LANGUAGE_ID.fullmatch(value['language_id']) is None:
        raise InterfaceLanguageError('The pack needs an explicit canonical language entry.')
    load_catalog().get(value['language_id'])
    if locale == 'en' and value != _ENGLISH_PACK:
        raise InterfaceLanguageError('The source English pack cannot be overridden.')
    for key in ('provenance', 'license'):
        text = value[key]
        if (type(text) is not str or not text.strip() or len(text) > 2000
                or any(ord(c) < 32 or ord(c) == 127 for c in text)):
            raise InterfaceLanguageError('A language pack needs bounded provenance and license text.')
    messages = _validate_messages(value['messages'])
    return InterfacePack(locale, value['language_id'], sha256(raw).hexdigest(),
                         tuple(sorted(messages.items())), raw)


def english_pack():
    return validate_pack(_json(_ENGLISH_PACK))


def read_pack(path):
    """Read one selected local candidate without installing or changing a locale."""
    path = Path(path).absolute()
    before = _files.regular_file(path)
    if before.st_nlink != 1 or not 0 < before.st_size <= MAX_PACK_BYTES:
        raise InterfaceLanguageError('The language pack must be one bounded regular local file.')
    with _files.verified_reader(path, expected_identity=_files.file_identity(before)) as stream:
        raw = stream.read(MAX_PACK_BYTES + 1)
    if len(raw) != before.st_size:
        raise InterfaceLanguageChanged('The language pack changed during admission.')
    return validate_pack(raw)


class InterfaceMessages(gettext.NullTranslations):
    """The gettext presentation boundary for the active English-first build."""
    def text(self, key, **values):
        if type(key) is not str or key not in _ENGLISH:
            raise InterfaceLanguageError('Unknown application message key.')
        expected = _contract(_ENGLISH[key])
        if set(values) != set(expected):
            raise InterfaceLanguageError('Message data does not match its named fields.')
        for value in values.values():
            if type(value) not in (str, int, float, bool) or (
                    type(value) is float and not math.isfinite(value)):
                raise InterfaceLanguageError('Message substitutions must be plain finite data.')
        # User/source text is substituted after gettext; it is never a lookup
        # key, template, expression, or a value passed to another translator.
        template = self.pgettext(key, _ENGLISH[key])
        return _FORMATTER.vformat(template, (), values)


MESSAGES = InterfaceMessages()


@dataclass(frozen=True)
class InterfacePreference:
    locale: str = 'en'
    language_id: str = ENGLISH_LANGUAGE_ID
    inventory_sha256: str = INVENTORY_SHA256
    pack_sha256: str = ENGLISH_PACK_SHA256

    def to_dict(self):
        return {'schema': PREFERENCE_SCHEMA, 'locale': self.locale,
                'language_id': self.language_id,
                'inventory_sha256': self.inventory_sha256,
                'pack_sha256': self.pack_sha256}


def validate_preference(raw):
    """Validate passive backup data without acquiring or activating a pack."""
    value = _decode(raw, MAX_PREFERENCE_BYTES)
    fields = {'schema', 'locale', 'language_id', 'inventory_sha256', 'pack_sha256'}
    if type(value) is not dict or set(value) != fields or value['schema'] != PREFERENCE_SCHEMA:
        raise InterfaceLanguageError('Unsupported interface language preference.')
    if canonical_language_tag(value['locale']) != value['locale']:
        raise InterfaceLanguageError('Invalid interface locale spelling.')
    if type(value['language_id']) is not str or _LANGUAGE_ID.fullmatch(value['language_id']) is None:
        raise InterfaceLanguageError('Invalid interface language identity.')
    load_catalog().get(value['language_id'])
    for key in ('inventory_sha256', 'pack_sha256'):
        if type(value[key]) is not str or _HEX.fullmatch(value[key]) is None:
            raise InterfaceLanguageError('Invalid interface pack identity.')
    return InterfacePreference(**{key: value[key] for key in fields - {'schema'}})


def preference_for_pack(pack):
    """Select only the exact built-in English pack in this incomplete build."""
    if not isinstance(pack, InterfacePack):
        raise InterfaceLanguageError('Admit an exact interface pack before selecting it.')
    checked = validate_pack(pack.raw)
    if checked != pack:
        raise InterfaceLanguageChanged('The admitted interface pack changed.')
    if pack.locale != 'en' and UNCONVERTED_SURFACES:
        raise InterfaceLanguageError('Application message migration is incomplete; this candidate cannot be activated.')
    if pack.locale != 'en' or pack.sha256 != ENGLISH_PACK_SHA256:
        raise InterfaceLanguageError('This build ships only the exact source English interface.')
    return InterfacePreference()


def resolve_preference(preference):
    """Return whole-English presentation and an explicit unavailable-request notice."""
    if not isinstance(preference, InterfacePreference):
        raise InterfaceLanguageError('Use a typed interface preference.')
    checked = validate_preference(_json(preference.to_dict()))
    if checked == InterfacePreference():
        return MESSAGES, ''
    reason = ('Application message migration is incomplete.' if checked.locale != 'en'
              else 'The saved pack or message inventory is unavailable.')
    return MESSAGES, MESSAGES.text('locale.fallback', reason=reason)


def _root_identity(root):
    selected = _files.checked_directory(root)
    info = selected.lstat()
    return str(selected), info.st_dev, info.st_ino


def _identity(info):
    return (info.st_dev, info.st_ino, info.st_mode, info.st_nlink,
            info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def _check(cancelled):
    if cancelled():
        raise InterfaceLanguageCancelled('Interface language change cancelled.')


class InterfacePreferenceStore:
    """One current-library preference using the existing writer/publication owner."""
    def __init__(self, root):
        self.root = _files.checked_directory(root)
        self.path = self.root / PREFERENCE_FILENAME
        self.root_identity = _root_identity(self.root)
        self._observed = _UNOBSERVED

    def _current_root(self):
        if _root_identity(self.root) != self.root_identity:
            raise InterfaceLanguageChanged('The interface preference library changed.')

    def _snapshot(self):
        self._current_root()
        try:
            before = _files.regular_file(self.path)
        except FileNotFoundError:
            self._current_root()
            return None, None
        if before.st_nlink != 1 or not 0 < before.st_size <= MAX_PREFERENCE_BYTES:
            raise InterfaceLanguageError('The interface preference must be one bounded regular file.')
        with _files.verified_reader(self.path, expected_identity=_files.file_identity(before)) as stream:
            raw = stream.read(MAX_PREFERENCE_BYTES + 1)
        self._current_root()
        after = _files.regular_file(self.path)
        if _identity(before) != _identity(after) or len(raw) != before.st_size:
            raise InterfaceLanguageChanged('The interface preference changed while reading.')
        return raw, _identity(before)

    def load(self):
        self._observed = self._snapshot()
        raw, _ = self._observed
        return InterfacePreference() if raw is None else validate_preference(raw)

    def save(self, pack, *, cancelled=lambda: False):
        preference = preference_for_pack(pack)
        raw = _json(preference.to_dict())
        if self._observed is _UNOBSERVED:
            raise InterfaceLanguageChanged('Load the current interface preference before saving.')
        _check(cancelled)
        stage = None
        stage_identity = None
        stage_stamp = None
        pending = None
        with exclusive_writer(self.root):
            def unchanged():
                _check(cancelled)
                self._current_root()
                # The returning observer runs before ALL publication guards.
                # Bind the flushed payload as well as the destination: a valid
                # replacement stage must never become authority to overwrite.
                if stage is not None:
                    staged = _files.regular_file(stage)
                    if (stage_identity != (staged.st_dev, staged.st_ino)
                            or stage_stamp != _identity(staged) or staged.st_nlink != 1):
                        raise InterfaceLanguageChanged('The private interface preference stage changed.')
                    with _files.verified_reader(stage,
                            expected_identity=_files.file_identity(staged)) as stream:
                        if stream.read(MAX_PREFERENCE_BYTES + 1) != raw:
                            raise InterfaceLanguageChanged('The private interface preference bytes changed.')
                self._current_root()
                if self._snapshot() != self._observed:
                    raise InterfaceLanguageChanged('The interface preference changed in another window.')
                return False
            unchanged()
            if self._observed[0] == raw:
                return preference
            try:
                descriptor, name = tempfile.mkstemp(prefix='.interface-language-', suffix='.tmp', dir=self.root)
                stage = Path(name)
                opened_stage = os.fstat(descriptor)
                stage_identity = (opened_stage.st_dev, opened_stage.st_ino)
                with os.fdopen(descriptor, 'wb') as stream:
                    stream.write(raw)
                    stream.flush()
                    os.fsync(stream.fileno())
                stage_stamp = _identity(_files.regular_file(stage))
                unchanged()
                if self._observed[0] is None:
                    _files.publish_noreplace(stage, self.path, cancelled=unchanged)
                else:
                    _files.replace_json_file(stage, self.path)
                    _files._sync_directory(self.root)
                self._observed = self._snapshot()
                if self._observed[0] != raw:
                    raise InterfaceLanguageChanged('The interface preference publication could not be confirmed.')
            except BaseException as error:
                pending = error
                # A post-rename sync/confirmation error cannot truthfully mean
                # that the prior file survived. Keep the original exception.
                try:
                    snapshot = self._snapshot()
                    if stage is not None and not os.path.lexists(stage) and snapshot[0] == raw:
                        self._observed = snapshot
                        error.interface_preference_committed = True
                        error.add_note('The interface preference was published before this error.')
                except Exception:
                    pass
                raise
            finally:
                if stage is not None and os.path.lexists(stage):
                    try:
                        self._current_root()
                        current = _files.regular_file(stage)
                        if (stage_identity is None or (current.st_dev, current.st_ino) != stage_identity
                                or current.st_nlink != 1):
                            raise InterfaceLanguageChanged('The private interface preference stage changed.')
                        stage.unlink()
                    except Exception as cleanup_error:
                        if pending is None:
                            raise
                        pending.add_note('The private preference stage was retained because its ownership could not be confirmed: '
                                         + type(cleanup_error).__name__)
        return preference
