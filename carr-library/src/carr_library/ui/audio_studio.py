"""Native, keyboard-first local script production and narration preparation.

The controller has no wx dependency. Native windows delegate synthesis and
mixing to the reviewed local production service, never execute script text,
and preserve original text separately from explicit performance edits.
"""
from collections import Counter
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import ExitStack
from dataclasses import asdict, is_dataclass, replace
import hashlib
from itertools import chain
import json
import os
import queue
from pathlib import Path
import shutil
import threading
import weakref
from tempfile import TemporaryDirectory
from uuid import uuid4

from ..reader.narration_text import NarrationDraft, decode_json, read_document, text_digest
from ..research.export_file import ExportDestination, write_export, capture_export_destination, _destination, _filename
from .export_destination import approve_export_destination
from .studio_labels import SCRIPT_HELP, studio_text
from ..audio.jobs import checked_directory, publish_noreplace
from ..audio.runtime import resolve_ffmpeg
from ..audio.managed import ManagedProjects
from ..audio.studio_document import document_output_settings, is_book_part, validate_output_settings


def _plain(value, label, *, limit=2048, empty=False):
    if (not isinstance(value, str) or (not empty and not value.strip()) or len(value) > limit
            or any(ord(char) < 32 or 127 <= ord(char) < 160 for char in value)):
        raise ValueError(f'Enter a valid {label}.')
    text_digest(value)
    return value


def _local_path(value, label):
    if not isinstance(value, (str, os.PathLike)):
        raise ValueError(f'Choose a local {label}.')
    raw = os.fspath(value)
    if not isinstance(raw, str) or not raw or raw.startswith(('\\\\', '//')) or '://' in raw:
        raise ValueError(f'Choose a local {label}; network locations are not enabled.')
    return Path(raw).absolute()


def _path_digest(path, *, budget=64 * 1024 * 1024):
    return hashlib.sha256(read_document(path, byte_budget=budget)).hexdigest()


def _json_text(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + '\n'


def _voice_dict(voice):
    if is_dataclass(voice):
        return asdict(voice)
    if isinstance(voice, dict):
        return voice
    return {name: getattr(voice, name, '') for name in ('id', 'name', 'languages', 'engine', 'available', 'reason')}


def _draft_edit_blocked(view):
    # Only the current read-only discovery may coexist with draft editing.
    # A previous discovery token cannot admit a save during a later render.
    token = getattr(view, '_discovery_edit_token', None)
    return view.busy and (token is None or token is not getattr(view, '_job_token', None))


def _runtime_description(selected):
    try:
        return 'FFmpeg: ' + str(resolve_ffmpeg(selected) or 'not found')
    except (OSError, ValueError, RuntimeError) as exc:
        return 'FFmpeg unavailable: ' + str(exc) + '. Choose a verified local executable to continue.'


def plan_description(plan):
    """Readable plan plus exact validated directions; no source quote claims."""
    value = plan.to_dict() if hasattr(plan, 'to_dict') else asdict(plan)
    lines = ['Local production plan', 'The script is a performance copy. Original source text stays unchanged.',
             'Review voices, pauses and music before choosing Render / resume.', '']

    def explain(item, depth=0, label=None):
        prefix = '  ' * depth
        if isinstance(item, dict):
            if label:
                lines.append(prefix + label.replace('_', ' ').capitalize() + ':')
            for key, child in item.items():
                # Opaque identifiers are retained in the saved plan; users need
                # the actual performance decisions in this preview.
                if key in ('id', 'schema', 'version', 'sha256', 'source_sha256', 'script_sha256'):
                    continue
                explain(child, depth + bool(label), key)
        elif isinstance(item, (list, tuple)):
            if label:
                lines.append(prefix + label.replace('_', ' ').capitalize() + ':')
            if not item:
                lines.append(prefix + '  None')
            for index, child in enumerate(item, 1):
                explain(child, depth + 1, str(index))
        else:
            display = 'yes' if item is True else 'no' if item is False else str(item)
            lines.append(prefix + ((label.replace('_', ' ').capitalize() + ': ') if label else '') + display)
    explain(value)
    if value.get('output_format') in ('opus', 'wma') and value.get('sample_rate') != 48000:
        lines.append(f"The {value['output_format'].upper()} encoded file uses 48,000 Hz. "
                     f"The WAV master and timeline retain {value['sample_rate']} Hz.")
    if value.get('output_format') == 'mp3':
        lines.append('MP3 is a compressed listening copy. Encoder delay, padding and decoder '
                     'behavior can change the decoded frame count; sample rate may also change. '
                     'Use master.wav and WAV stems for exact frame editing and synchronization.')
    return '\n'.join(lines)


def _validate_script_stress_selection(source, start, end):
    """Use the production parser's splitlines boundaries, not only CR/LF."""
    if 0 <= start < end <= len(source):
        offset = 0
        for line in source.splitlines(keepends=True):
            body = line.splitlines()[0]
            if offset <= start < offset + len(line):
                prefix = body[:start - offset].lstrip()
                if (end <= offset + len(body) and source[start:end].strip()
                        and ':' in prefix and not prefix.startswith(('[', '#'))):
                    return
                break
            offset += len(line)
    raise ValueError('In a structured script select spoken words of one role after its colon.')


class StudioController:
    """Project lifecycle, explicit reading changes and cancellable local renders."""

    def __init__(self, *, private_root, registry=None, parser=None, renderer=None,
                 ffmpeg=None, loading_budget=64 * 1024 * 1024):
        self.private_root = Path(private_root).absolute()
        self.registry = registry
        self._owns_registry = registry is None
        self.parser, self.renderer = parser, renderer
        self.ffmpeg = Path(ffmpeg) if ffmpeg else None
        self.loading_budget = loading_budget
        self.project_path = None
        self.output_dir = None
        self._file_hash = None
        self._saved_value = None
        self._recovery_hash = None
        self._render_lock = threading.Lock()
        self.result = None
        self.new()

    def new(self, script='', *, title='Audio project', source_id='independent-script', source_reference=None,
            input_kind='narration'):
        if input_kind not in ('narration', 'script'):
            raise ValueError('Choose literal narration or a structured production script.')
        draft = NarrationDraft(script, source_id=source_id)
        title = _plain(title, 'project title', limit=256)
        self.draft, self.title = draft, title
        self.input_kind = input_kind
        self.voice, self.language = 'sapi5:default', 'en'
        self.output_settings = {}
        self.asset_favorites = []
        self.span_voices = None
        self.project_id = uuid4().hex
        self.source_reference = source_reference
        self.project_path = self.output_dir = self.result = None
        self._file_hash = self._saved_value = self._recovery_hash = None
        self._clip_clipboard = None
        if (not script and title == 'Audio project' and source_id == 'independent-script'
                and source_reference is None and input_kind == 'narration'):
            self._saved_value = _json_text(self.to_dict())

    def from_reading_project(self, project, *, saved_digest):
        """Take one saved derivative into literal narration without writing back."""
        from ..reader.narration import reading_project_reference
        reference = reading_project_reference(project, saved_digest=saved_digest)
        source_id = f"reading-project:{project.id}:revision:{reference['revision']}"
        draft = NarrationDraft(project.original_text, source_id=source_id)
        draft.edit_text(project.current_text, reason=f"Saved reading-copy revision {reference['revision']}")
        self.new(project.original_text, title=project.title, source_id=source_id,
                 source_reference=reference, input_kind='narration')
        self.draft = draft
        return self

    @classmethod
    def from_production_plan(cls, private_root, plan, *, studio_defaults=None):
        """Open a detached editable copy when its source reconstructs the exact typed plan."""
        from ..audio.studio_document import reconstruct_studio_settings
        voice, language, settings = reconstruct_studio_settings(plan, studio_defaults=studio_defaults)
        controller = cls(private_root=private_root)
        controller.new(plan.original_script, title=plan.title, input_kind=plan.input_kind)
        controller.configure(voice=voice, language=language, output_options=settings)
        if controller.plan() != plan:
            raise ValueError('The source script does not reconstruct all typed plan edits. '
                             'Include the edits in the structured script before opening it in Studio.')
        return controller

    def _protect_original(self, selected):
        from ..reader.narration import READING_REFERENCE_KIND, protect_original_path
        from ..audio.legacy_project import KIND as CANONICAL_STUDIO
        reference = self.source_reference
        if isinstance(reference, dict) and reference.get('kind') in ('local-text', READING_REFERENCE_KIND, CANONICAL_STUDIO):
            protect_original_path(reference.get('original_path'), selected)

    @property
    def script(self):
        return self.draft.text

    def _preserve_markers(self, text):
        if self.input_kind != 'script' or text == self.script:
            return
        from ..audio.markers import has_markers, preserve_marker_bindings
        if not has_markers(text):
            return
        if is_book_part(self.source_reference):
            raise ValueError('Use an independent structured project to edit scene markers.')
        from ..audio.production import parse_script
        settings = dict(title=self.title, voice=self.voice, language=self.language)
        try:
            parse_script(text, **settings)
        except ValueError:
            # The ordinary draft can retain incomplete text while the user edits.
            return
        remaining = self.loading_budget
        unresolved = False
        for candidate in chain((self.script,), self.draft.previous_texts()):
            remaining -= len(candidate.encode('utf-8'))
            if remaining < 0:
                raise ValueError('Remove and review the markers before changing this scene structure.')
            try:
                parse_script(candidate, **settings)
            except ValueError:
                unresolved = unresolved or has_markers(candidate)
                continue
            preserve_marker_bindings(candidate, text, **settings)
            return
        if unresolved:
            raise ValueError('Remove unresolved markers, correct the script, then add the reviewed markers again.')

    def edit_script(self, text, *, reason='Explicit script edit'):
        if self.span_voices is not None and text != self.script:
            self.guard_span_voice_edit()
        self._preserve_markers(text)
        changed = self.draft.edit_text(text, reason=reason)
        if changed:
            self.result = None
        return changed

    def dialogue_suggestions(self):
        from ..audio.dialogue_suggestions import suggest
        self.draft.assert_source()
        if (self.input_kind != 'narration' or self.script != self.draft.source_text
                or self.draft.edits or is_book_part(self.source_reference)):
            raise ValueError('Review dialogue in the unchanged original narration before preparation edits.')
        return suggest(self.draft.source_text)

    def approve_dialogue_suggestions(self, proposal, roles):
        self.guard_span_voice_edit()
        from ..audio.dialogue_suggestions import approved_script, REVIEW_REASON
        if self.dialogue_suggestions() != proposal:
            raise ValueError('The original text or dialogue suggestions changed. Review again.')
        script = approved_script(self.draft.source_text, proposal, roles,
                                 title=self.title, voice=self.voice, language=self.language)
        self.edit_script(script, reason=REVIEW_REASON)
        self.configure(input_kind='script')

    def undo_preparation(self):
        if self.draft.can_undo:
            self.guard_span_voice_edit()
        from ..audio.dialogue_suggestions import REVIEW_REASON
        reviewed = self.draft.edits and self.draft.edits[-1].reason == REVIEW_REASON
        changed = self.draft.undo()
        if changed:
            self.result = None
            if reviewed:
                self.configure(input_kind='narration')
        return changed

    def redo_preparation(self):
        if self.draft.can_redo:
            self.guard_span_voice_edit()
        from ..audio.dialogue_suggestions import REVIEW_REASON
        changed = self.draft.redo()
        if changed:
            self.result = None
            if self.draft.edits[-1].reason == REVIEW_REASON:
                self.configure(input_kind='script')
        return changed

    def replace_literal(self, needle, replacement, *, all_occurrences=True):
        if self.span_voices is not None and needle != replacement and needle and needle in self.script:
            self.guard_span_voice_edit()
        from ..audio.markers import has_markers
        if self.input_kind == 'script' and has_markers(self.script):
            preview = NarrationDraft.from_dict(self.draft.to_dict())
            preview.replace_literal(needle, replacement, all_occurrences=all_occurrences)
            self._preserve_markers(preview.text)
        count = self.draft.replace_literal(needle, replacement, all_occurrences=all_occurrences)
        if count:
            self.result = None
        return count

    def configure(self, *, title=None, voice=None, language=None, input_kind=None,
                  output_dir=None, ffmpeg=None, output_options=None):
        # Validate every supplied field before changing any state.
        values = {}
        if title is not None:
            values['title'] = _plain(title, 'project title', limit=256)
        if voice is not None:
            values['voice'] = _plain(voice, 'local voice', limit=2048)
        if language is not None:
            values['language'] = _plain(language, 'language code', limit=80)
        if input_kind is not None:
            if input_kind not in ('narration', 'script'):
                raise ValueError('Choose literal narration or a structured production script.')
            if input_kind != 'narration' and self.span_voices is not None:
                self.guard_span_voice_edit()
            values['input_kind'] = input_kind
        if output_dir is not None:
            values['output_dir'] = self._output_folder(output_dir)
        if output_options is not None:
            values['output_settings'] = validate_output_settings(output_options, source_reference=self.source_reference)
        if ffmpeg is not None:
            candidate = _local_path(ffmpeg, 'FFmpeg executable')
            if not candidate.is_file():
                raise ValueError('The selected FFmpeg executable does not exist.')
            values['ffmpeg'] = candidate
        for key, value in values.items():
            # Every changed setting affects the current result's plan,
            # destination or runtime. Retain the completed files on disk.
            if getattr(self, key) != value:
                self.result = None
            if key == 'ffmpeg' and self.ffmpeg != value and self._owns_registry:
                # Installed Flite capabilities belong to the selected runtime.
                # An earlier discovery must not retain the previous binary.
                self.registry = None
            setattr(self, key, value)

    def _output_folder(self, path):
        candidate = _local_path(path, 'output folder')
        checked_directory(candidate)
        if candidate.resolve().is_relative_to(self.private_root.resolve()):
            managed = (ManagedProjects(self.private_root).locate(self.project_path, self.project_id)
                       if self.project_path is not None else None)
            if managed is None or candidate.absolute() != managed / 'audio':
                raise ValueError('Choose an audio output folder outside the private library or use this managed project audio folder.')
        elif self.project_path is not None and ManagedProjects(self.private_root).locate(self.project_path, self.project_id):
            raise ValueError('This project saves audio with its library backup. Use Save As for a standalone project before choosing an external audio folder.')
        for parent in (candidate, *candidate.parents):
            info = parent.lstat()
            if parent.is_symlink() or getattr(info, 'st_file_attributes', 0) & 0x400:
                raise ValueError('Choose an output folder without links or reparse points.')
        return candidate

    def _registry(self):
        if self.registry is None:
            from ..runtime_settings import configured_voice_registry
            self.registry = configured_voice_registry(self.private_root, ffmpeg=resolve_ffmpeg(self.ffmpeg))
        return self.registry

    def voices(self, *, reload=False, cancelled=None):
        if reload:
            from ..runtime_settings import configured_voice_registry
            registry = configured_voice_registry(self.private_root, ffmpeg=resolve_ffmpeg(self.ffmpeg))
        else:
            registry = self._registry()
        voices = registry.voices() if cancelled is None else registry.voices(cancelled=cancelled)
        rows = tuple(_voice_dict(voice) for voice in voices)
        if cancelled is not None and cancelled():
            raise InterruptedError('Local voice discovery cancelled.')
        if reload:
            self.registry = registry
            self._owns_registry = True
        return rows

    def voice_status(self):
        registry = self._registry()
        if not hasattr(registry, 'capabilities'):
            return ''
        return '\n'.join(f"{item.get('engine', 'Voice engine')}: " +
                         ('available' if item.get('available') else item.get('reason', 'not installed'))
                         for item in registry.capabilities())

    def guard_span_voice_edit(self):
        if self.span_voices is not None:
            raise ValueError('Remove selected-span voice overrides before changing the reading text or mode.')

    def assign_span_voice(self, start, end, voice, *, language=None, rate=None, pitch=None, volume=None):
        from ..audio.span_voices import SpanVoices
        if self.input_kind != 'narration' or is_book_part(self.source_reference) or self.parser is not None:
            raise ValueError('Selected-span voices require an independent literal narration.')
        previous = self.span_voices
        record = previous if previous is not None else SpanVoices.empty(self.draft)
        updated = record.assign(self.draft, start, end, voice, language=language,
                                rate=rate, pitch=pitch, volume=volume)
        value = updated if updated.selections else None
        if value == previous:
            return False
        self.span_voices = value
        self.result = None
        return True

    def clear_span_voices(self):
        if self.span_voices is None:
            return False
        self.span_voices = None
        self.result = None
        return True

    def plan(self):
        if not self.script.strip():
            raise ValueError('Enter or import a script before previewing or rendering.')
        if is_book_part(self.source_reference):
            from ..audio.book_store import part_plan
            plan, index = part_plan(self.private_root, self.to_dict(), current=True)
            return plan.project(index)
        parser = self.parser
        if parser is None:
            from ..audio.production import parse_script, plan_narration
            parser = plan_narration if self.input_kind == 'narration' else parse_script
        self.draft.assert_source()
        if self.span_voices is not None:
            from ..audio.span_voices import plan_with_span_voices
            if self.input_kind != 'narration' or self.parser is not None:
                raise ValueError('Selected-span voices require an independent literal narration.')
            plan = plan_with_span_voices(self.draft, self.span_voices, title=self.title,
                                         voice=self.voice, language=self.language)
        else:
            plan = parser(self.script, title=self.title, voice=self.voice, language=self.language)
        return replace(plan, **self.output_settings) if self.output_settings else plan

    def preview(self):
        return plan_description(self.plan())

    def to_dict(self):
        # Runtime executable paths and credentials are deliberately not imported
        # from projects. A project cannot choose a helper program on reopening.
        value = {'kind': 'research-audio-studio', 'version': 2, 'mode': 'LOCAL ONLY',
                 'project_id': self.project_id, 'title': self.title, 'voice': self.voice,
                 'language': self.language, 'input_kind': self.input_kind,
                 'output_dir': str(self.output_dir) if self.output_dir else None,
                 'source_reference': self.source_reference, 'draft': self.draft.to_dict()}
        if self.output_settings:
            value.update(version=3, output_settings=dict(self.output_settings))
        if self.asset_favorites:
            from ..audio.asset_favorites import validate_favorites
            value.update(version=4, output_settings=dict(self.output_settings),
                         asset_favorites=validate_favorites(self.asset_favorites))
        if self.span_voices is not None:
            if self.input_kind != 'narration' or is_book_part(self.source_reference):
                raise ValueError('Selected-span voices require an independent literal narration.')
            from ..audio.asset_favorites import validate_favorites
            self.span_voices.validate(self.draft)
            value.update(version=5, output_settings=dict(self.output_settings),
                         asset_favorites=validate_favorites(self.asset_favorites),
                         span_voices=self.span_voices.to_dict())
        return value

    @property
    def dirty(self):
        return self._saved_value != _json_text(self.to_dict())

    def _write_checked(self, selected, value, expected, *, cancelled=lambda: False, approval=None):
        if cancelled():
            raise TimeoutError('Export cancelled; the destination was not changed.')
        if expected is not None or approval is not None:
            if approval is None:
                approval = capture_export_destination(selected, private_root=self.private_root, cancelled=cancelled)
            if type(approval) is not ExportDestination or approval.content_sha256 != expected:
                raise ValueError('The save destination changed. Choose the destination again.')
            # The exporter verifies this snapshot again at publication.
            # Its cancellation callback can now check only for cancellation.
            write_export(selected, value, private_root=self.private_root,
                         cancelled=cancelled, approval=approval)
            return

        def unchanged():
            if cancelled():
                return True
            if os.path.lexists(selected):
                raise FileExistsError('The destination appeared while saving. Choose another filename.')
            return False
        # A new project/recovery/export must never replace a file that appears
        # after the last preflight check. Validate the real filename and route,
        # then stage through the existing text-export safeguards and publish
        # with the OS's atomic no-replace operation.
        _filename(selected.name)
        target, parent_identity, previous = _destination(
            selected, self.private_root, reject_existing=FileExistsError(
                'The destination appeared while saving. Choose another filename.'))
        if previous is not None:
            raise FileExistsError('The destination appeared while saving. Choose another filename.')
        if cancelled():
            raise TimeoutError('Export cancelled; the destination was not changed.')

        def final_check():
            if unchanged():
                raise TimeoutError('Export cancelled; the destination was not changed.')
            checked, parent, current = _destination(
                selected, self.private_root, reject_existing=FileExistsError(
                    'The destination appeared while saving. Choose another filename.'),
                expected=(target, parent_identity, None))
            if checked != target or parent != parent_identity or current is not None:
                raise ValueError('The save destination changed. Choose another filename.')
            if cancelled():
                raise TimeoutError('Export cancelled; the destination was not changed.')
            return False

        with TemporaryDirectory(prefix='.audio-save-', dir=target.parent) as folder:
            stage = Path(folder) / 'document.json'
            write_export(stage, value, private_root=self.private_root, cancelled=unchanged)
            publish_noreplace(stage, target, cancelled=final_check)

    def save(self, path=None, *, overwrite=False, cancelled=lambda: False, approval=None):
        def check_stop():
            if cancelled():
                raise TimeoutError('Export cancelled; the destination was not changed.')

        check_stop()
        selected = _local_path(path or self.project_path or '', 'project file')
        # Windows device names can appear to exist before any file is created.
        # Reject unsafe names before asking the filesystem about a destination.
        _filename(selected.name)
        self._protect_original(selected)
        check_stop()
        same = self.project_path is not None and selected == self.project_path
        expected = None
        if selected.exists():
            if not same and not overwrite:
                raise FileExistsError('Choose a new project filename or confirm replacement.')
            check_stop()
            expected = _path_digest(selected, budget=self.loading_budget)
            check_stop()
            if same:
                if self._file_hash != expected:
                    raise ValueError('The saved project changed outside Audio Studio. Use Save As to preserve both versions.')
        elif same and self._file_hash is not None:
            raise ValueError('The saved project was removed. Use Save As to choose a destination.')
        check_stop()
        managed = ManagedProjects(self.private_root)
        selected_root = managed.locate(selected, self.project_id)
        if selected_root is not None and approval is not None:
            raise ValueError('Save As requires a destination outside the private library. Use Save project for the managed copy.')
        check_stop()
        value_data = self.to_dict()
        detach_output = (selected_root is None and self.project_path is not None
                         and managed.locate(self.project_path, self.project_id) is not None)
        if detach_output:
            value_data['output_dir'] = None
        value = _json_text(value_data)
        value_hash = hashlib.sha256(value.encode('utf-8')).hexdigest()
        check_stop()
        if same and expected != value_hash:
            recovery = selected.with_name(selected.name + '.recovery.json')
            if recovery.exists():
                raw = read_document(recovery, byte_budget=self.loading_budget)
                check_stop()
                self._review_recovery_replacement(raw, value)
        check_stop()
        if selected_root is not None:
            managed.write(self.project_id, selected, value,
                          expected_sha256=expected, cancelled=cancelled)
        else:
            self._write_checked(selected, value, expected, cancelled=cancelled, approval=approval)
        if detach_output:
            self.output_dir = None
            self.result = None
        if not same:
            self._recovery_hash = None
        self.project_path = selected
        self._file_hash = value_hash
        self._saved_value = value
        return selected

    def save_in_library(self, *, cancelled=lambda: False):
        """Save a new project and its output in the complete-backup namespace."""
        managed = ManagedProjects(self.private_root)
        _, path, output = managed.paths(self.project_id)
        if self.project_path is not None and managed.locate(self.project_path, self.project_id) is None:
            raise ValueError('An external project remains standalone. Open or create a library project to use complete library backups.')
        if self.output_dir is not None and self.output_dir.absolute() != output:
            raise ValueError('Use Save As for the selected external output folder, or clear it to save this project inside the library.')
        previous = self.output_dir
        self.output_dir = output
        try:
            saved = self.save(path, cancelled=cancelled)
        except BaseException:
            self.output_dir = previous
            raise
        if previous != output:
            self.result = None
        return saved

    def _rebind_managed_output(self, path, values):
        root = ManagedProjects(self.private_root).locate(path, values['project_id'])
        if root is not None:
            # A portable library never follows the old absolute output path.
            # Keep original saved bytes/hash for recovery-base authentication.
            values['output_dir'] = root / 'audio'
        return values

    def _validated(self, payload):
        settings = document_output_settings(
            payload, invalid_message='This is not a supported local Audio Studio project.')
        identity = payload['project_id']
        if not isinstance(identity, str) or len(identity) != 32 or any(c not in '0123456789abcdef' for c in identity):
            raise ValueError('The project identity is invalid.')
        values = {'project_id': identity,
                  'title': _plain(payload['title'], 'project title', limit=256),
                  'voice': _plain(payload['voice'], 'local voice'),
                  'language': _plain(payload['language'], 'language code', limit=80),
                  'draft': NarrationDraft.from_dict(payload['draft']),
                  'output_settings': settings}
        from ..audio.asset_favorites import validate_favorites
        values['asset_favorites'] = validate_favorites(payload.get('asset_favorites', []))
        from ..audio.span_voices import SpanVoices
        values['span_voices'] = (SpanVoices.from_dict(payload['span_voices'], values['draft'])
                                 if payload.get('version') == 5 else None)
        output = payload['output_dir']
        # Saved destinations are suggestions until Render revalidates them. The
        # project remains readable when an external drive is disconnected.
        values['output_dir'] = _local_path(output, 'output folder') if output else None
        reference = payload['source_reference']
        if reference is not None:
            if not isinstance(reference, dict) or len(_json_text(reference)) > self.loading_budget:
                raise ValueError('The source reference is invalid.')
            from ..reader.narration import READING_REFERENCE_KIND, validate_reading_project_reference
            from ..audio.legacy_project import KIND as CANONICAL_STUDIO, validate_reference
            if reference.get('kind') == CANONICAL_STUDIO:
                validate_reference(reference, values['draft'])
            if is_book_part(reference):
                from ..audio.book_plan import validate_reference as validate_book_reference
                validate_book_reference(reference, values['draft'])
            if reference.get('kind') == READING_REFERENCE_KIND:
                validate_reading_project_reference(reference, original_text=values['draft'].source_text,
                                                   source_id=values['draft'].source_id)
        values['source_reference'] = reference
        # Legacy independent scripts retain their established interpretation.
        # Imported sources use literal narration, including legacy page breaks.
        legacy_kind = 'narration' if reference is not None else 'script'
        values['input_kind'] = payload.get('input_kind', legacy_kind)
        return values

    def open(self, path):
        selected = _local_path(path, 'project file')
        data = read_document(selected, byte_budget=self.loading_budget)
        payload = decode_json(data.decode('utf-8'))
        values = self._rebind_managed_output(selected, self._validated(payload))
        for key, value in values.items():
            setattr(self, key, value)
        self.project_path = selected
        self._file_hash = hashlib.sha256(data).hexdigest()
        self._saved_value = _json_text(self.to_dict())
        self._recovery_hash = None
        self.result = None
        self._clip_clipboard = None
        return self

    def _review_recovery_replacement(self, raw, proposed):
        """Only replace a recovery copy already reviewed or represented in saved/proposed bytes."""
        actual = hashlib.sha256(raw).hexdigest()
        if self._recovery_hash is not None:
            if actual != self._recovery_hash:
                raise ValueError('The recovery draft changed outside Audio Studio.')
            return actual
        previous = decode_json(raw.decode('utf-8'))
        if (type(previous) is not dict
                or set(previous) != {'kind', 'version', 'project_id', 'base_sha256', 'project'}
                or previous['kind'] != 'audio-studio-recovery'
                or type(previous['version']) is not int or previous['version'] != 1
                or previous['project_id'] != self.project_id
                or type(previous['project']) is not dict
                or previous['project'].get('project_id') != self.project_id
                or type(previous['base_sha256']) is not str
                or len(previous['base_sha256']) != 64
                or any(c not in '0123456789abcdef' for c in previous['base_sha256'])):
            raise ValueError('The recovery filename is already used by another document.')
        if _json_text(previous['project']) not in (self._saved_value, proposed):
            raise ValueError('A different recovery draft is already saved. Recover it or use Save As.')
        return actual

    def save_recovery(self, *, cancelled=lambda: False):
        if self.project_path is None or self._file_hash is None:
            return None
        path = self.project_path.with_name(self.project_path.name + '.recovery.json')
        self._protect_original(path)
        if cancelled():
            raise TimeoutError('Export cancelled; the destination was not changed.')
        if _path_digest(self.project_path, budget=self.loading_budget) != self._file_hash:
            raise ValueError('The saved project changed outside Audio Studio. Use Save As to preserve both versions.')
        if cancelled():
            raise TimeoutError('Export cancelled; the destination was not changed.')
        project = self.to_dict()
        expected = None
        if path.exists():
            raw = read_document(path, byte_budget=self.loading_budget)
            if cancelled():
                raise TimeoutError('Export cancelled; the destination was not changed.')
            expected = self._review_recovery_replacement(raw, _json_text(project))
        payload = {'kind': 'audio-studio-recovery', 'version': 1, 'project_id': self.project_id,
                   'base_sha256': self._file_hash, 'project': project}
        text = _json_text(payload)
        managed = ManagedProjects(self.private_root)
        if managed.locate(path, self.project_id) is not None:
            managed.write(self.project_id, path, text,
                expected_sha256=expected,
                cancelled=cancelled)
        else:
            self._write_checked(path, text, expected, cancelled=cancelled)
        self._recovery_hash = hashlib.sha256(text.encode('utf-8')).hexdigest()
        return path

    def recover(self):
        if self.project_path is None:
            raise ValueError('Open the saved project before recovering its draft.')
        path = self.project_path.with_name(self.project_path.name + '.recovery.json')
        raw = read_document(path, byte_budget=self.loading_budget)
        payload = decode_json(raw.decode('utf-8'))
        if (type(payload) is not dict or set(payload) != {'kind', 'version', 'project_id', 'base_sha256', 'project'}
                or payload['kind'] != 'audio-studio-recovery' or type(payload['version']) is not int
                or payload['version'] != 1 or payload['project_id'] != self.project_id
                or payload['base_sha256'] != self._file_hash
                or _path_digest(self.project_path, budget=self.loading_budget) != self._file_hash):
            raise ValueError('This recovery draft belongs to a different saved project revision.')
        values = self._rebind_managed_output(self.project_path, self._validated(payload['project']))
        if values['project_id'] != self.project_id:
            raise ValueError('The recovery draft belongs to a different project.')
        for key, value in values.items():
            setattr(self, key, value)
        self._recovery_hash = hashlib.sha256(raw).hexdigest()
        self.result = None

    def _resource_broker(self, *, cancelled=lambda: False):
        from ..operations import ResourceBroker
        if cancelled():
            raise InterruptedError('Studio operation cancelled before resource admission.')
        root = checked_directory(self.private_root, create=True)
        return ResourceBroker.for_app(root, cancelled=cancelled)

    def marker_snapshot(self):
        if self.input_kind != 'script' or is_book_part(self.source_reference):
            raise ValueError('Choose an independent structured project before editing scene markers.')
        from ..audio.models import digest
        self.draft.assert_source()
        scope = digest({'project_id': self.project_id, 'source_reference': self.source_reference,
                        'source_sha256': self.draft.source_sha256, 'source_id': self.draft.source_id})
        return {'script': self.script, 'title': self.title, 'voice': self.voice,
                'language': self.language, 'input_kind': self.input_kind, 'scope': scope}

    def marker_editor(self, snapshot, *, cancelled=lambda: False):
        from ..audio.markers import MarkerEditor
        return MarkerEditor(**snapshot, cancelled=cancelled)

    def _assert_marker_snapshot(self, fingerprint):
        from ..audio.markers import marker_fingerprint
        if marker_fingerprint(**self.marker_snapshot()) != fingerprint:
            raise ValueError('The Studio draft changed during marker editing. Review the current markers and retry.')

    def prepare_marker_edit(self, editor, request, *, cancelled=lambda: False):
        if not self._render_lock.acquire(blocking=False):
            raise ValueError('Wait for the active Studio operation before editing a marker.')
        try:
            self._assert_marker_snapshot(editor.fingerprint)
            result = editor.apply(request, cancelled=cancelled)
            self._assert_marker_snapshot(editor.fingerprint)
            return result
        finally:
            self._render_lock.release()

    def accept_marker_edit(self, result):
        self._assert_marker_snapshot(result['fingerprint'])
        return self.edit_script(result['script'], reason='Explicit scene marker edit')

    def clip_snapshot(self):
        if self.input_kind != 'script':
            raise ValueError('Choose Structured production script explicitly before editing audio clips.')
        if self.output_dir is None:
            raise ValueError('Choose the project audio folder before retaining clips.')
        self.draft.assert_source()
        from ..audio.models import digest
        folder = self._output_folder(self.output_dir)
        info = folder.stat()
        scope = digest({'project_id': self.project_id, 'source_reference': self.source_reference,
                        'source_sha256': self.draft.source_sha256, 'source_id': self.draft.source_id,
                        'root_identity': (info.st_dev, info.st_ino),
                        'asset_favorites': self.asset_favorites})
        return {'script': self.script, 'title': self.title, 'voice': self.voice,
                'language': self.language, 'input_kind': self.input_kind,
                'project_dir': folder, 'scope': scope,
                'output_settings': dict(self.output_settings)}

    def clip_editor(self, snapshot):
        from ..audio.clips import ClipEditor
        return ClipEditor(**snapshot)

    def _assert_clip_snapshot(self, fingerprint):
        from ..audio.clips import script_fingerprint
        if self.output_dir is None or script_fingerprint(**self.clip_snapshot()) != fingerprint:
            raise ValueError('The Studio draft changed during clip editing. Review the current chapter and retry.')

    def prepare_clip_edit(self, editor, request, *, cancelled=lambda: False):
        if not self._render_lock.acquire(blocking=False):
            raise ValueError('Wait for the active Studio operation before editing a clip.')
        try:
            self._assert_clip_snapshot(editor.fingerprint)
            if self.output_dir is None or self._output_folder(self.output_dir) != editor.root:
                raise ValueError('The clip destination changed. Open the current project again.')
            if request.get('action') in ('favorite', 'remove_favorite', 'browse_favorites', 'add_favorite'):
                result = self._prepare_favorite_edit(editor, request, cancelled=cancelled)
            elif request.get('action') == 'consolidate':
                ffmpeg = resolve_ffmpeg(self.ffmpeg)
                if ffmpeg is None:
                    raise ValueError('Configure the reviewed local FFmpeg runtime before consolidating clips.')
                result = editor.consolidate(request['clip_id'], request['other_id'],
                    ffmpeg=ffmpeg, cancelled=cancelled,
                    broker=self._resource_broker(cancelled=cancelled),
                    operation_id='studio:' + self.project_id)
            elif request.get('action') == 'preview':
                ffmpeg = resolve_ffmpeg(self.ffmpeg)
                if ffmpeg is None:
                    raise ValueError('Configure the reviewed local FFmpeg runtime before previewing a clip.')
                path = editor.preview(request['clip_id'], ffmpeg=ffmpeg, cancelled=cancelled,
                    broker=self._resource_broker(cancelled=cancelled),
                    operation_id='studio:' + self.project_id)
                result = {'preview': str(path), 'fingerprint': editor.fingerprint,
                          'clip_id': request['clip_id']}
            else:
                if request.get('action') == 'paste':
                    request = {**request, 'clipboard': getattr(self, '_clip_clipboard', None)}
                result = editor.apply(request, cancelled=cancelled)
            self._assert_clip_snapshot(editor.fingerprint)
            return result
        finally:
            self._render_lock.release()

    def accept_clip_edit(self, result):
        self._assert_clip_snapshot(result['fingerprint'])
        from ..audio.asset_favorites import validate_favorites
        favorites = (validate_favorites(result['asset_favorites'])
                     if 'asset_favorites' in result else None)
        if 'script' in result:
            # Use the existing source-preserving draft undo/recovery mechanism.
            self.edit_script(result['script'])
        if 'clipboard' in result:
            self._clip_clipboard = result['clipboard']
        if favorites is not None:
            self.asset_favorites = favorites
        return result

    def _prepare_favorite_edit(self, editor, request, *, cancelled):
        from ..audio.asset_favorites import make_favorite, validate_favorites, favorite_encoding
        from ..audio.jobs import check_cancelled
        action = request['action']
        allowed = {'favorite': {'action', 'scene_id', 'clip_id', 'fields'},
                   'remove_favorite': {'action', 'scene_id', 'favorite_id'},
                   'browse_favorites': {'action', 'scene_id', 'position'},
                   'add_favorite': {'action', 'scene_id', 'position', 'selected'}}
        if set(request) != allowed[action]:
            raise ValueError('Invalid saved audio favorite request.')
        favorites = validate_favorites(self.asset_favorites)
        managed = ManagedProjects(self.private_root)
        check_cancelled(cancelled)
        if action == 'browse_favorites':
            return {'favorites': managed.audio_favorites(cancelled=cancelled),
                    'scene_id': request['scene_id'], 'position': request['position'],
                    'fingerprint': editor.fingerprint}
        if action == 'favorite':
            copy_request = {'action': 'copy', 'scene_id': request['scene_id'], 'clip_id': request['clip_id']}
            copied = editor.apply(copy_request, cancelled=cancelled)['clipboard']
            value = make_favorite(copied, request['fields'], cancelled=cancelled)
            favorites = validate_favorites([*favorites, value])
            # Recipe selection may have yielded or read another file. Verify
            # the original PCM again before acknowledging the saved metadata.
            if editor.apply(copy_request, cancelled=cancelled)['clipboard'] != copied:
                raise ValueError('The selected clip changed while saving its favorite.')
            result = {'clip_id': request['clip_id']}
        elif action == 'remove_favorite':
            if not any(row['id'] == request['favorite_id'] for row in favorites):
                raise ValueError('Choose a favorite saved in this project.')
            favorites = [row for row in favorites if row['id'] != request['favorite_id']]
            result = {}
        else:
            selected = request['selected']
            source, value = managed.resolve_audio_favorite(selected, cancelled=cancelled)
            # Keep rights and the exact recipe with the independent copied PCM.
            value = {**value, 'clip': {**value['clip'], 'asset': value['sha256'] + '.wav'}}
            encoded = favorite_encoding(value)
            if not any(favorite_encoding(row) == encoded for row in favorites):
                collision = any(row['id'] == value['id'] for row in favorites)
                # A prior import may have remapped this exact conflicting
                # variant to another ID. Reuse its retained metadata on
                # subsequent imports, including after saving and reopening.
                if not collision or not any(favorite_encoding({**row, 'id': value['id']}) == encoded
                                            for row in favorites):
                    if collision:
                        value = {**value, 'id': uuid4().hex}
                    favorites = validate_favorites([*favorites, value])
            controls = {key: item for key, item in value['clip'].items() if key not in ('id', 'asset')}
            controls['start'] = request['position']
            result = editor.apply({'action': 'add', 'scene_id': request['scene_id'],
                'source': source, 'source_sha256': value['sha256'], 'values': controls}, cancelled=cancelled)
            # A favorite revoked or changed during the copy cannot authorize it.
            managed.resolve_audio_favorite(selected, cancelled=cancelled)
        check_cancelled(cancelled)
        return {**result, 'asset_favorites': favorites, 'favorite_update': True,
                'fingerprint': editor.fingerprint}

    def render(self, *, cancelled=lambda: False, on_status=lambda status: None, pause_requested=None):
        if not self._render_lock.acquire(blocking=False):
            raise ValueError('A render is already running in this studio.')
        try:
            if cancelled():
                raise InterruptedError('Render cancelled before starting.')
            plan = self.plan()
            if self.output_dir is None:
                raise ValueError('Choose the audio output folder first.')
            folder = self._output_folder(self.output_dir)
            ffmpeg = resolve_ffmpeg(self.ffmpeg)
            if ffmpeg is None or not ffmpeg.is_file():
                raise ValueError('Install a reviewed local FFmpeg build or choose its executable in Production.')
            renderer, options = self.renderer, {}
            if renderer is None:
                from ..audio.production import render_project
                from ..runtime_settings import EngineProfileStore
                renderer = render_project
                # Project scripts retain only a stable profile reference. Local
                # executable installations come from explicit machine settings.
                def music_profile(reference, engine, *, cancelled):
                    return EngineProfileStore(self.private_root).music_manifest(
                        reference, engine, cancelled=cancelled)
                options['music_manifest_resolver'] = music_profile
                options['broker'] = self._resource_broker(cancelled=cancelled)
                options['operation_id'] = 'studio:' + self.project_id
                if pause_requested is not None:
                    options['pause_requested'] = pause_requested
            if is_book_part(self.source_reference):
                from ..audio.book_store import part_plan
                from ..audio.models import digest
                expected = digest(plan.to_dict())
                def book_source_guard():
                    current, index = part_plan(self.private_root, self.to_dict(), current=True, cancelled=cancelled)
                    if digest(current.project(index).to_dict()) != expected:
                        raise ValueError('The immutable book part changed during production.')
                options['source_guard'] = book_source_guard
            engine = self._registry() if self.renderer is not None or plan.synthesis_roles else None
            result = renderer(plan, folder, engine=engine, ffmpeg=ffmpeg,
                              cancelled=cancelled, on_status=on_status, **options)
            if not isinstance(result, dict) or result.get('status') != 'complete':
                raise ValueError('The production service did not confirm a complete audio render.')
            output = _local_path(result.get('output', ''), 'rendered audio file')
            if not output.is_file() or not output.resolve().is_relative_to(folder.resolve()):
                raise ValueError('The render did not produce its expected file in the selected output folder.')
            self.result = result
            return result
        finally:
            self._render_lock.release()

    def _publication_service(self, *, bind_plan=False, resources=False, cancelled=lambda: False):
        from ..audio.publishing import PublicationService
        from ..audio.models import digest
        if self.output_dir is None:
            raise ValueError('Choose the existing audio output folder first.')
        folder = self._output_folder(self.output_dir)
        plan = self.plan() if bind_plan else None
        broker = None
        if resources:
            broker = self._resource_broker(cancelled=cancelled)
        return PublicationService(folder, private_root=self.private_root, ffmpeg=self.ffmpeg,
            max_bytes=plan.disk_budget_bytes if plan is not None else 32 * 1024**3,
            broker=broker, operation_id='studio:' + self.project_id,
            expected_plan_sha256=digest(plan.to_dict()) if plan is not None else None)

    def publish_book(self, path, *, book_format, language, creator='', publisher='',
                     approval=None, cancelled=lambda: False, on_status=lambda message: None):
        """Export this exact reviewed plan through the existing render receipt."""
        if not self._render_lock.acquire(blocking=False):
            raise RuntimeError('Wait for the current Studio operation before publishing.')
        try:
            from ..audio.jobs import read_json
            service = self._publication_service(bind_plan=True, resources=True, cancelled=cancelled)
            result = self.result
            if result is None:
                result = read_json(service.root / 'render-journal.json', limit=1024 * 1024)
            run_key = result.get('run_key') if isinstance(result, dict) else None
            kwargs = {'language': language, 'creator': creator, 'approval': approval,
                      'cancelled': cancelled, 'progress': on_status}
            if book_format == 'epub':
                return service.export_epub(run_key, path, **kwargs)
            if book_format == 'daisy-2.02':
                return service.export_daisy(run_key, path, publisher=publisher, **kwargs)
            raise ValueError('Choose EPUB or DAISY publication.')
        finally:
            self._render_lock.release()

    def publication_receipts(self, *, cancelled=lambda: False):
        if cancelled():
            raise InterruptedError('Publication receipt discovery cancelled.')
        result = self._publication_service(cancelled=cancelled).publications()
        if cancelled():
            raise InterruptedError('Publication receipt discovery cancelled.')
        return result

    def verify_publication(self, identity, path, *, cancelled=lambda: False):
        return self._publication_service(cancelled=cancelled).verify(identity, output=path, cancelled=cancelled)

    def export_reading_copy(self, path, *, overwrite=False, approval=None):
        selected = _local_path(path, 'reading-copy filename')
        self._protect_original(selected)
        if approval is None:
            approval = capture_export_destination(selected, private_root=self.private_root)
        if selected.exists() and not overwrite:
            raise FileExistsError('Choose a new reading-copy filename or confirm replacement.')
        expected = _path_digest(selected, budget=self.loading_budget) if selected.exists() else None
        self.draft.assert_source()
        self._write_checked(selected, self.script, expected, approval=approval)


# Preserve the desktop import name while every caller shares one playback adapter.
from ..audio.player import WavePlayer as LocalPlayback

def _studio_text(studio, message, **values):
    language = getattr(getattr(studio, 'parent', None), 'ui_language', 'en')
    return studio_text(language, message, **values)


class _DaemonSingleWorkerExecutor:
    """Single daemon worker for native inventory calls that may not be interruptible."""

    def __init__(self, *, thread_name_prefix):
        self._tasks = queue.Queue()
        self._lock = threading.Lock()
        self._shutdown = False
        self._thread = None
        self._thread_name_prefix = thread_name_prefix

    def submit(self, operation):
        future = Future()
        with self._lock:
            if self._shutdown:
                raise RuntimeError('Cannot schedule new futures after shutdown.')
            if self._thread is None:
                self._thread = threading.Thread(
                    target=self._worker, name=self._thread_name_prefix, daemon=True)
                try:
                    self._thread.start()
                except Exception:
                    self._thread = None
                    raise
            self._tasks.put((future, operation))
        return future

    def _worker(self):
        while True:
            task = self._tasks.get()
            if task is None:
                return
            future, operation = task
            if not future.set_running_or_notify_cancel():
                continue
            try:
                result = operation()
            except BaseException as exc:
                future.set_exception(exc)
            else:
                future.set_result(result)

    def shutdown(self, wait=False, cancel_futures=True):
        with self._lock:
            if self._shutdown:
                thread = self._thread
            else:
                self._shutdown = True
                if cancel_futures:
                    while True:
                        try:
                            task = self._tasks.get_nowait()
                        except queue.Empty:
                            break
                        if task is not None:
                            task[0].cancel()
                if self._thread is not None:
                    self._tasks.put(None)
                thread = self._thread
        if wait and thread is not None:
            thread.join()


class AudioStudioDialog:
    """Native notebook and readable job status, with one cancellable worker."""

    def __init__(self, parent, controller):
        import wx
        self.wx, self.parent, self.controller = wx, parent, controller
        self.dialog = wx.Dialog(parent, title=_studio_text(self, 'Audio Studio — Local only'), size=(940, 760),
                                style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix='audio-studio')
        # WinMM enumeration is synchronous and cannot be interrupted mid-call. Keep it off
        # the GUI and audio-operation executors so a slow driver cannot freeze Studio work.
        self._playback_inventory_executor = _DaemonSingleWorkerExecutor(
            thread_name_prefix='audio-playback-inventory')
        self._playback_device_generation = 0
        self._playback_inventory_future = None
        self.cancelled = threading.Event()
        self._active_render_pause = None
        self.busy = self.closed = self.close_pending = False
        self.editing_dirty = False
        self._save_edit_generation = 0
        self._script_dirty = False
        self.playback = LocalPlayback()
        from .operation_progress import operation_progress_for
        self.operation_progress = operation_progress_for(parent)
        self._content_request = None
        self._progress_unregister_player = (self.operation_progress.register_player(self.playback)
            if self.operation_progress is not None else lambda: None)
        self.voice_rows = []
        self.controls = []
        self._draft_controls = []
        self.windows_playback_controls = []
        self._loading = True
        outer = wx.BoxSizer(wx.VERTICAL)
        self.notebook = wx.Notebook(self.dialog)
        self.notebook.SetName(_studio_text(self, 'Audio Studio pages: Script, Preparation, Production, Playback'))
        script_page, preparation_page, production_page, playback_page = (wx.Panel(self.notebook) for _ in range(4))
        for page, title in ((script_page, 'Script'), (preparation_page, 'Preparation'),
                            (production_page, 'Production'), (playback_page, 'Playback')):
            self.notebook.AddPage(page, _studio_text(self, title))
        outer.Add(self.notebook, 1, wx.EXPAND | wx.ALL, 8)

        script_layout = wx.BoxSizer(wx.VERTICAL)
        self.title = self._text(script_page, script_layout, 'Project title', controller.title)
        script_layout.Add(wx.StaticText(script_page, label=_studio_text(self, 'Text interpretation')), 0, wx.ALL, 5)
        self.input_kind = wx.Choice(script_page, choices=[_studio_text(self, 'Literal narration — read every line'),
                                                        _studio_text(self, 'Structured production script — interpret directions')])
        self.input_kind.SetName(_studio_text(self, 'Text interpretation: literal narration or structured production script'))
        self.input_kind.SetSelection(0 if controller.input_kind == 'narration' else 1)
        self.controls.append(self.input_kind)
        script_layout.Add(self.input_kind, 0, wx.EXPAND | wx.ALL, 5)
        voice_row = wx.BoxSizer(wx.HORIZONTAL)
        voice_row.Add(wx.StaticText(script_page, label=_studio_text(self, 'Default local voice')), 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 8)
        self.voice = wx.Choice(script_page)
        self.voice.SetName(_studio_text(self, 'Default local voice; includes voice identifier for script roles'))
        self.controls.append(self.voice)
        voice_row.Add(self.voice, 1, wx.RIGHT, 8)
        self._button(script_page, voice_row, 'Reload local voices', self.reload_voices)
        script_layout.Add(voice_row, 0, wx.EXPAND | wx.ALL, 5)
        self.language = self._text(script_page, script_layout, 'Language code, for example uk, sk or en', controller.language)
        script_layout.Add(wx.StaticText(script_page, label=_studio_text(self, 'Editable narration or dialogue script')), 0, wx.ALL, 5)
        self.script = wx.TextCtrl(script_page, value=controller.script, style=wx.TE_MULTILINE | wx.TE_RICH2)
        self.script.SetName(_studio_text(self, 'Editable narration or dialogue script'))
        self.controls.append(self.script)
        self._draft_controls.extend((self.title, self.input_kind, self.language, self.script))
        script_layout.Add(self.script, 1, wx.EXPAND | wx.ALL, 5)
        script_buttons = wx.WrapSizer(wx.HORIZONTAL)
        self._button(script_page, script_buttons, 'Import text', self.import_text)
        from .legacy_studio_import import import_canonical_project
        self._button(script_page, script_buttons, 'Import canonical project',
                     lambda event: import_canonical_project(self, event))
        self._button(script_page, script_buttons, 'Role and master effect chains', self.add_effect)
        self._button(script_page, script_buttons, 'Voice for selected text...', self.choose_span_voice)
        self._button(script_page, script_buttons, 'Speech settings for selected text...', self.edit_span_speech)
        self._button(script_page, script_buttons, 'Manage selected-text voices...', self.manage_span_voices)
        self._button(script_page, script_buttons, 'Script and keyboard help', self.help)
        script_layout.Add(script_buttons, 0, wx.ALL, 5)
        script_page.SetSizer(script_layout)

        prep_layout = wx.BoxSizer(wx.VERTICAL)
        self.find = self._text(preparation_page, prep_layout, 'Exact word or phrase to replace', '')
        self.replacement = self._text(preparation_page, prep_layout, 'Pronunciation or reading replacement', '')
        self.replace_all = wx.CheckBox(preparation_page, label=_studio_text(self, 'Replace all matching occurrences'))
        self.replace_all.SetName(_studio_text(self, 'Replace all matching occurrences'))
        self.replace_all.SetValue(True)
        self.controls.append(self.replace_all)
        prep_layout.Add(self.replace_all, 0, wx.ALL, 5)
        prep_buttons = wx.WrapSizer(wx.HORIZONTAL)
        for label, handler in (('Apply literal replacement', self.replace_literal),
                               ('Review local dialogue suggestions...', self.review_dialogue),
                               ('Suggest Ukrainian stress...', self.ukrainian_stress),
                               ('Undo preparation edit', self.undo), ('Redo preparation edit', self.redo),
                               ('Read immutable original', self.show_original), ('Export reading copy', self.export_copy)):
            self._button(preparation_page, prep_buttons, label, handler)
        prep_layout.Add(prep_buttons, 0, wx.EXPAND | wx.ALL, 5)
        self.differences = wx.TextCtrl(preparation_page, style=wx.TE_MULTILINE | wx.TE_READONLY)
        self.differences.SetName(_studio_text(self, 'Reading-copy changes; original source remains unchanged'))
        prep_layout.Add(self.differences, 1, wx.EXPAND | wx.ALL, 5)
        preparation_page.SetSizer(prep_layout)

        prod_layout = wx.BoxSizer(wx.VERTICAL)
        self.output = self._text(production_page, prod_layout, 'Audio output folder', str(controller.output_dir or ''))
        output_row = wx.BoxSizer(wx.HORIZONTAL)
        self._button(production_page, output_row, 'Choose output folder', self.choose_output)
        self._button(production_page, output_row, 'Choose FFmpeg executable', self.choose_ffmpeg)
        self._button(production_page, output_row, 'Output format and stems...', self.choose_audio_output)
        prod_layout.Add(output_row, 0, wx.ALL, 5)
        self.runtime = wx.StaticText(production_page, label=_runtime_description(controller.ffmpeg))
        self.runtime.SetName(_studio_text(self, 'Local FFmpeg runtime path'))
        prod_layout.Add(self.runtime, 0, wx.ALL, 5)
        # Native Windows edit controls derive their MSAA Name from the preceding
        # static caption. SetName alone can leave the FFmpeg status as that name.
        plan_label = _studio_text(self, 'Production plan; exact roles, directions and local output')
        prod_layout.Add(wx.StaticText(production_page, label=plan_label), 0, wx.ALL, 5)
        self.plan_text = wx.TextCtrl(production_page, style=wx.TE_MULTILINE | wx.TE_READONLY)
        self.plan_text.SetName(plan_label)
        prod_layout.Add(self.plan_text, 1, wx.EXPAND | wx.ALL, 5)
        production_buttons = wx.WrapSizer(wx.HORIZONTAL)
        self._draft_controls.append(self._button(production_page, production_buttons, 'Preview plan', self.preview))
        self._button(production_page, production_buttons, 'Edit chapter clips', self.edit_clips)
        self._button(production_page, production_buttons, 'Edit scene markers...', self.edit_markers)
        from .scene_music import show_scene_music_description
        self._button(production_page, production_buttons, 'Scene music description at script cursor...',
                     lambda event: show_scene_music_description(self))
        from .dialogue_take import (export_rendered_line, play_rendered_line,
                                    show_dialogue_take, show_line_delivery, show_line_language,
                                    show_role_stem_layout, show_role_voice)
        self._button(production_page, production_buttons, 'Role voice at script cursor...',
                     lambda event: show_role_voice(self))
        self._button(production_page, production_buttons, 'Role stem channels at script cursor...',
                     lambda event: show_role_stem_layout(self))
        self._button(production_page, production_buttons, 'Dialogue language at script cursor...',
                     lambda event: show_line_language(self))
        self._button(production_page, production_buttons, 'Dialogue take at script cursor...',
                     lambda event: show_dialogue_take(self))
        self._button(production_page, production_buttons, 'Dialogue delivery at script cursor...',
                     lambda event: show_line_delivery(self))
        self._button(production_page, production_buttons, 'Play rendered dialogue line at script cursor...',
                     lambda event: play_rendered_line(self))
        self._button(production_page, production_buttons, 'Export rendered dialogue line at script cursor...',
                     lambda event: export_rendered_line(self))
        self._button(production_page, production_buttons, 'KX-47 voice profiles and transfer...', self.kx47_voice)
        from .voice_corpus_dialog import show_voice_corpus
        self._button(production_page, production_buttons, 'VoiceWorkshop corpus...', lambda event: show_voice_corpus(self))
        from .audio_generation import show_generation
        self._button(production_page, production_buttons, 'Generate local audio...', lambda event: show_generation(self))
        self.render_button = self._button(production_page, production_buttons, 'Render / resume', self.render)
        self.pause_render_button = self._button(production_page, production_buttons, 'Pause production',
                                                self.toggle_render_pause, busy_safe=True)
        self.pause_render_button.Disable()
        self.cancel_button = self._button(production_page, production_buttons, 'Cancel studio operation', self.cancel, busy_safe=True)
        self.cancel_button.Disable()
        self._button(production_page, production_buttons, 'Export synchronized EPUB',
                     lambda event: self.export_book('epub'))
        self._button(production_page, production_buttons, 'Export DAISY 2.02',
                     lambda event: self.export_book('daisy-2.02'))
        self._button(production_page, production_buttons, 'Verify saved audiobook', self.verify_book)
        self._button(production_page, production_buttons, 'Play rendered master', self.play)
        self._button(production_page, production_buttons, 'Playback controls for rendered master',
            lambda event: self.independent_playback(event, rendered=True))
        self.windows_playback_controls.append(self._button(production_page, production_buttons,
            'Pause / resume playback', self.pause_resume))
        self._button(production_page, production_buttons, 'Stop playback', self.stop_playback, busy_safe=True)
        prod_layout.Add(production_buttons, 0, wx.ALL, 5)
        device_row = wx.BoxSizer(wx.HORIZONTAL)
        device_row.Add(wx.StaticText(production_page, label=_studio_text(self, 'Playback output device')), 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 8)
        self.playback_device = wx.Choice(production_page, choices=[_studio_text(self, 'Windows default output')])
        self.playback_device.SetName(_studio_text(self, 'Playback output device; changes apply on the next Play'))
        self.playback_device.SetSelection(0)
        self.playback_device_ids = [None]
        self.playback_device_bindings = [None]
        self.controls.append(self.playback_device)
        self.windows_playback_controls.append(self.playback_device)
        device_row.Add(self.playback_device, 1, wx.RIGHT, 8)
        self.windows_playback_controls.append(self._button(production_page, device_row,
            'Reload playback devices', self.reload_playback_devices))
        prod_layout.Add(device_row, 0, wx.EXPAND | wx.ALL, 5)
        timeline = wx.WrapSizer(wx.HORIZONTAL)
        timeline.Add(wx.StaticText(production_page, label=_studio_text(self, 'Seek to seconds')), 0, wx.ALIGN_CENTER_VERTICAL | wx.ALL, 3)
        self.seek_seconds = wx.TextCtrl(production_page, value='0')
        self.seek_seconds.SetName(_studio_text(self, 'Playback position in seconds'))
        self.controls.append(self.seek_seconds)
        self.windows_playback_controls.append(self.seek_seconds)
        timeline.Add(self.seek_seconds, 0, wx.ALL, 3)
        for label, handler in (('Go to playback position', self.seek_playback),
                               ('Back 10 seconds', lambda event: self.seek_relative(-10)),
                               ('Forward 10 seconds', lambda event: self.seek_relative(10)),
                               ('Read playback status', self.read_playback_status)):
            control = self._button(production_page, timeline, label, handler)
            if handler != self.read_playback_status:
                self.windows_playback_controls.append(control)
        prod_layout.Add(timeline, 0, wx.EXPAND | wx.ALL, 5)
        self.playback_status = wx.TextCtrl(production_page, value=_studio_text(self, 'Playback stopped.'), style=wx.TE_READONLY)
        self.playback_status.SetName(_studio_text(self, 'Playback state, current time, duration and output device'))
        prod_layout.Add(self.playback_status, 0, wx.EXPAND | wx.ALL, 5)
        self._last_playback_error = None
        production_page.SetSizer(prod_layout)

        playback_layout = wx.BoxSizer(wx.VERTICAL)
        playback_layout.Add(wx.StaticText(playback_page, label=_studio_text(self, 'Local WAV playlist — up to 256 recordings')), 0, wx.ALL, 5)
        self.playlist_choice = wx.Choice(playback_page)
        self.playlist_choice.SetName(_studio_text(self, 'Local playback playlist'))
        self.controls.append(self.playlist_choice)
        playback_layout.Add(self.playlist_choice, 0, wx.EXPAND | wx.ALL, 5)
        queue_buttons = wx.WrapSizer(wx.HORIZONTAL)
        for label, handler in (('Add WAV recordings', self.add_recordings), ('Clear playlist', self.clear_playlist),
                               ('Play selected recording', self.play_selected), ('Previous recording', self.previous_recording),
                               ('Next recording', self.next_recording)):
            self._button(playback_page, queue_buttons, label, handler)
        playback_layout.Add(queue_buttons, 0, wx.ALL, 5)
        self._button(playback_page, playback_layout, 'Independent playback controls for selected recording...',
                     self.independent_playback)
        from .playback_queue import install_queue_controls
        self.queue_state = install_queue_controls(self, playback_page, playback_layout)
        self.loop_start = self._text(playback_page, playback_layout, 'A–B repeat start, seconds', '0')
        self.loop_end = self._text(playback_page, playback_layout, 'A–B repeat end, seconds', '1')
        loop_buttons = wx.WrapSizer(wx.HORIZONTAL)
        self._button(playback_page, loop_buttons, 'Repeat A–B range', self.apply_loop)
        self._button(playback_page, loop_buttons, 'Clear A–B repeat', self.clear_loop)
        playback_layout.Add(loop_buttons, 0, wx.ALL, 5)
        self.sleep_minutes = self._text(playback_page, playback_layout, 'Sleep timer minutes; zero turns it off', '0')
        sleep_buttons = wx.WrapSizer(wx.HORIZONTAL)
        self._button(playback_page, sleep_buttons, 'Apply sleep timer', self.apply_sleep)
        self._button(playback_page, sleep_buttons, 'Read playback controls', self.read_playback_status, busy_safe=True)
        playback_layout.Add(sleep_buttons, 0, wx.ALL, 5)
        playback_layout.Add(wx.StaticText(playback_page, label=_studio_text(self, 'Rendered chapters and scene markers')), 0, wx.ALL, 5)
        self.segment_choice = wx.Choice(playback_page)
        self.segment_choice.SetName(_studio_text(self, 'Playback chapters and segments'))
        self.controls.append(self.segment_choice)
        playback_layout.Add(self.segment_choice, 0, wx.EXPAND | wx.ALL, 5)
        segment_buttons = wx.WrapSizer(wx.HORIZONTAL)
        for label, handler in (('Go to selected segment', self.selected_segment),
                               ('Previous segment', self.previous_segment), ('Next segment', self.next_segment)):
            self.windows_playback_controls.append(self._button(playback_page, segment_buttons, label, handler))
        playback_layout.Add(segment_buttons, 0, wx.ALL, 5)
        playback_page.SetSizer(playback_layout)

        status_label = _studio_text(self, 'Audio Studio status and render progress')
        outer.Add(wx.StaticText(self.dialog, label=status_label), 0, wx.LEFT | wx.RIGHT | wx.TOP, 8)
        self.status = wx.TextCtrl(self.dialog, value=_studio_text(self, 'Local only. Enter or import a script and choose an output folder. Assign a voice to lines you want to synthesize.'),
                                  style=wx.TE_MULTILINE | wx.TE_READONLY)
        self.status.SetName(status_label)
        self.status.SetMinSize((-1, 80))
        outer.Add(self.status, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)
        file_buttons = wx.WrapSizer(wx.HORIZONTAL)
        for label, handler in (('New project', self.new), ('Saved library projects', self.open_library),
                               ('Open project', self.open), ('Save project', self.save),
                               ('Save project as', self.save_as), ('Recover draft', self.recover),
                               ('Back up audio project', self.backup), ('Restore audio snapshot', self.restore)):
            button = self._button(self.dialog, file_buttons, label, handler)
            if label in ('Save project', 'Save project as'):
                self._draft_controls.append(button)
        self._button(self.dialog, file_buttons, 'Save all open drafts', self.save_all, busy_safe=True)
        close_button = wx.Button(self.dialog, wx.ID_CANCEL, _studio_text(self, 'Close Audio Studio'))
        close_button.SetName(_studio_text(self, 'Close Audio Studio'))
        close_button.Bind(wx.EVT_BUTTON, self.close)
        file_buttons.Add(close_button, 0, wx.ALL, 3)
        outer.Add(file_buttons, 0, wx.ALL, 5)
        self.dialog.SetSizer(outer)
        self.dialog.SetMinSize((740, 580))
        self.dialog.SetEscapeId(wx.ID_CANCEL)
        self.dialog.Bind(wx.EVT_CLOSE, self.close)
        self._accelerators()
        for field in (self.title, self.language, self.script, self.output):
            field.Bind(wx.EVT_TEXT, self._changed)
        self.voice.Bind(wx.EVT_CHOICE, self._changed)
        self.input_kind.Bind(wx.EVT_CHOICE, self._changed)
        self.timer = wx.Timer(self.dialog)
        self.dialog.Bind(wx.EVT_TIMER, self.autosave, self.timer)
        self.timer.Start(5000)
        self.playback_timer = wx.Timer(self.dialog)
        self.dialog.Bind(wx.EVT_TIMER, self.refresh_playback, self.playback_timer)
        self.playback_timer.Start(500)
        self.reload_playback_devices()
        if self.playback.native is None:
            for control in self.windows_playback_controls:
                control.Disable()
        self._loading = False
        self._refresh_text()
        self._register_save_participant()
        self.queue_state.register(self._save_coordinator)

    def _text(self, parent, layout, label, value):
        wx = self.wx
        label = _studio_text(self, label)
        layout.Add(wx.StaticText(parent, label=label), 0, wx.LEFT | wx.RIGHT | wx.TOP, 5)
        control = wx.TextCtrl(parent, value=value)
        control.SetName(label)
        layout.Add(control, 0, wx.EXPAND | wx.ALL, 5)
        self.controls.append(control)
        return control

    def _button(self, parent, layout, label, handler, *, busy_safe=False):
        wx = self.wx
        label = _studio_text(self, label)
        button = wx.Button(parent, label=label)
        button.SetName(label)
        button.Bind(wx.EVT_BUTTON, handler)
        layout.Add(button, 0, wx.ALL, 3)
        if not busy_safe:
            self.controls.append(button)
        return button

    def _accelerators(self):
        wx = self.wx
        entries = []
        for flags, key, handler in ((wx.ACCEL_CTRL, ord('S'), self.save),
                                    (wx.ACCEL_CTRL | wx.ACCEL_SHIFT, ord('S'), self.save_as),
                                    (wx.ACCEL_CTRL, ord('O'), self.open),
                                    (wx.ACCEL_CTRL, wx.WXK_RETURN, self.preview),
                                    (wx.ACCEL_CTRL | wx.ACCEL_ALT, ord('P'), self.pause_resume),
                                    (wx.ACCEL_CTRL | wx.ACCEL_ALT, wx.WXK_LEFT, lambda event: self.seek_relative(-10)),
                                    (wx.ACCEL_CTRL | wx.ACCEL_ALT, wx.WXK_RIGHT, lambda event: self.seek_relative(10)),
                                    (wx.ACCEL_CTRL | wx.ACCEL_ALT, ord('T'), self.read_playback_status),
                                    (wx.ACCEL_NORMAL, wx.WXK_F6, lambda event: self.notebook.SetSelection(2)),
                                    (wx.ACCEL_NORMAL, wx.WXK_F1, self.help)):
            identity = int(wx.NewIdRef())
            self.dialog.Bind(wx.EVT_MENU, handler, id=identity)
            entries.append((flags, key, identity))
        self.dialog.SetAcceleratorTable(wx.AcceleratorTable(entries))

    def _changed(self, event=None):
        if not self._loading:
            self._save_edit_generation = getattr(self, '_save_edit_generation', 0) + 1
            self.editing_dirty = True
            if event is not None and event.GetEventObject() is self.script:
                self._script_dirty = True
            self.dialog.SetTitle(_studio_text(self, 'Audio Studio — Local only — unsaved changes'))
        if event is not None:
            event.Skip()

    def _message(self, text, *, focus=False):
        if self.closed:
            return
        self.status.ChangeValue(str(text))
        if focus:
            self.status.SetFocus()

    def _error(self, exc):
        self._message(_studio_text(self, str(exc)), focus=True)

    def _capture(self):
        if _draft_edit_blocked(self):
            raise ValueError('Wait for the current operation or choose Cancel render.')
        index = self.voice.GetSelection()
        voice = self.voice_rows[index]['id'] if 0 <= index < len(self.voice_rows) else self.controller.voice
        output = self.output.GetValue().strip()
        self.controller.configure(title=self.title.GetValue(), voice=voice, language=self.language.GetValue(),
                                  input_kind='narration' if self.input_kind.GetSelection() == 0 else 'script',
                                  output_dir=output if output else None)
        if not output:
            self.controller.output_dir = None
            self.controller.result = None
        # Native multiline controls normalize displayed line endings. Merely
        # saving a source must not turn that display normalization into an edit.
        if self._script_dirty:
            self.controller.edit_script(self.script.GetValue())
            self._script_dirty = False
        self.differences.ChangeValue(self.controller.draft.difference_text())

    def _refresh_text(self):
        self._loading = True
        self.title.ChangeValue(self.controller.title)
        self.language.ChangeValue(self.controller.language)
        self.input_kind.SetSelection(0 if self.controller.input_kind == 'narration' else 1)
        self.script.ChangeValue(self.controller.script)
        self.output.ChangeValue(str(self.controller.output_dir or ''))
        self.differences.ChangeValue(self.controller.draft.difference_text())
        for index, item in enumerate(self.voice_rows):
            if item['id'] == self.controller.voice:
                self.voice.SetSelection(index)
                break
        else:
            self.voice.SetSelection(self.wx.NOT_FOUND)
        self.editing_dirty = self.controller.dirty
        self._script_dirty = False
        self.dialog.SetTitle(_studio_text(self, 'Audio Studio — Local only — unsaved changes'
            if self.editing_dirty else 'Audio Studio — Local only'))
        self._loading = False
        if getattr(self, 'queue_state', None) is not None:
            self.queue_state.bind()

    def _run(self, label, action, done, *, failed=None, stop_playback=True, quiet=False,
             allow_draft_edits=False, still_current=None):
        if self.busy or self.closed:
            if failed is not None:
                failed(RuntimeError('Audio Studio is busy or closed.'))
            return False
        # Playback preflight may synchronously reenter Studio. Even an
        # already settled replacement job invalidates the old admission.
        previous_job = getattr(self, '_job_token', None)

        def admission_current():
            return (not self.closed and not self.busy
                    and getattr(self, '_job_token', None) is previous_job)

        def require_admission():
            if not admission_current():
                raise InterruptedError('The Audio Studio changed before worker admission.')

        try:
            if stop_playback:
                if getattr(self, 'queue_state', None) is not None:
                    self.queue_state.observe()
                    require_admission()
                self._cancel_content_request()
                require_admission()
                self.playback.stop()
                require_admission()
        except Exception as exc:
            if admission_current():
                self._error(exc)
            if failed is not None:
                failed(exc)
            return False
        self.busy = True
        job_token = self._job_token = object()
        self._discovery_edit_token = job_token if allow_draft_edits else None
        self.cancelled.clear()
        editable = getattr(self, '_draft_controls', ()) if allow_draft_edits else ()
        for control in self.controls:
            if control not in editable:
                control.Disable()
        self.cancel_button.Enable()
        if not quiet:
            self._message(_studio_text(self, label))
        progress = None if quiet else getattr(self, 'operation_progress', None)
        token = progress.start(label, unit='steps').token if progress is not None else None
        admission, accepted = threading.Event(), [False]
        def observed_action():
            admission.wait()
            if not accepted[0]:
                raise InterruptedError('Audio Studio worker admission failed; no operation was dispatched.')
            if still_current is not None and (getattr(self, '_job_token', None) is not job_token
                                              or not still_current()):
                raise InterruptedError('The reviewed Audio Studio operation is no longer current.')
            if self.cancelled.is_set():
                raise InterruptedError('Audio Studio operation cancelled before worker dispatch.')
            if progress is None:
                return action()
            with progress.bind(token):
                return action()
        try:
            future = self.executor.submit(observed_action)
            accepted[0] = True
        except Exception as exc:
            self.busy = False
            self._discovery_edit_token = None
            for control in self.controls:
                control.Enable(self.playback.native is not None or control not in self.windows_playback_controls)
            self.cancel_button.Disable()
            if progress is not None:
                progress.fail(exc, token=token)
            self._error(exc)
            if failed is not None:
                failed(exc)
            return False
        finally:
            admission.set()

        settled = [False]
        def complete(completed):
            def apply():
                if settled[0]:
                    return
                settled[0] = True
                current = getattr(self, '_job_token', None) is job_token
                alive = not self.closed and current and (still_current is None or still_current())
                if alive:
                    window = getattr(self, 'dialog', None)
                    try:
                        deleted = getattr(window, 'IsBeingDeleted', None)
                        alive = window is None or (bool(window) and
                            (not callable(deleted) or not deleted()))
                    except (RuntimeError, ReferenceError):
                        alive = False
                if not alive:
                    # The accepted Future is now settled. A lost presentation
                    # owner must still release Save All, without touching native
                    # controls or clearing a newer operation's busy state.
                    if current:
                        self.busy = False
                        self._discovery_edit_token = None
                    if failed is not None:
                        failed(InterruptedError('The Audio Studio window changed before the worker result '
                                                'could be accepted. The worker has finished; reopen the '
                                                'saved project to review any committed changes.'))
                    return
                self.busy = False
                self._discovery_edit_token = None

                def delivery_active():
                    # Enabling native controls and announcing completion may
                    # reenter Studio, close it or admit a replacement job.
                    if (self.closed or self.busy
                            or getattr(self, '_job_token', None) is not job_token):
                        return False
                    window = getattr(self, 'dialog', None)
                    try:
                        deleted = getattr(window, 'IsBeingDeleted', None)
                        alive = window is None or (bool(window) and
                            (not callable(deleted) or not deleted()))
                    except (RuntimeError, ReferenceError):
                        return False
                    return (alive and not self.closed and not self.busy
                            and getattr(self, '_job_token', None) is job_token)

                def require_delivery(*, scope=False):
                    if (not delivery_active()
                            or scope and still_current is not None and not still_current()
                            or not delivery_active()):
                        raise InterruptedError('The Audio Studio window changed before the worker result '
                                               'could be accepted. The worker has finished; reopen the '
                                               'saved project to review any committed changes.')

                try:
                    for control in self.controls:
                        control.Enable(self.playback.native is not None or control not in self.windows_playback_controls)
                        require_delivery()
                    self.cancel_button.Disable()
                    require_delivery(scope=True)
                    result = completed.result()
                    if progress is not None:
                        progress.finish_result(result, cancelled=self.cancelled.is_set(), token=token)
                        require_delivery()
                        progress.tick()
                    require_delivery(scope=True)
                    done(result)
                except Exception as exc:
                    try:
                        # The accepted Future still settles its caller (Save
                        # All included), but must not overwrite a newer job's
                        # controls, progress or visible error.
                        if (delivery_active() and (still_current is None or still_current())
                                and delivery_active()):
                            if progress is not None:
                                if isinstance(exc, InterruptedError):
                                    progress.cancel(str(exc), token=token)
                                else:
                                    progress.fail(exc, token=token)
                            if delivery_active():
                                self._error(exc)
                    finally:
                        if failed is not None:
                            failed(exc)
                if (self.close_pending and not self.closed and not self.busy
                        and getattr(self, '_job_token', None) is job_token):
                    self.close_pending = False
                    self.close()
            self.wx.CallAfter(apply)
        future.add_done_callback(complete)
        return True

    def reload_voices(self, event=None):
        controller = self.controller
        generation = getattr(self, '_save_edit_generation', 0)
        selected_voice = controller.voice
        index = self.voice.GetSelection()
        if 0 <= index < len(self.voice_rows):
            selected_voice = self.voice_rows[index]['id']
        previous_voice = controller.voice

        def loaded(value):
            if self.cancelled.is_set() or self.controller is not controller:
                return
            rows, details = value
            self.voice_rows = [item for item in rows if item.get('available', True)]
            self.voice.SetItems([f"{item['name']} — {', '.join(item.get('languages') or ())} — {item['id']}"
                                 for item in self.voice_rows])
            # Saving during discovery can commit the user's current selection.
            # Discovery itself never replaces the saved voice or editable text.
            desired = controller.voice if controller.voice != previous_voice else selected_voice
            chosen = next((index for index, item in enumerate(self.voice_rows)
                           if item['id'] == desired), None)
            if chosen is not None:
                self.voice.SetSelection(chosen)
            elif self.voice_rows:
                # Discovery is an explicit setup action; show the choice and
                # mark it as unsaved, never silently switch a saved voice.
                self.voice.SetSelection(self.wx.NOT_FOUND)
            self._message(_studio_text(self, 'Local voices loaded. Choose a voice for this project.' if rows else
                           'No local voice is available. Install/configure a supported local voice and reload.') +
                          ('\n' + details if details else ''),
                          focus=event is not None and generation == getattr(self, '_save_edit_generation', 0))
        self._run('Discovering installed local voices',
                  lambda: (controller.voices(reload=event is not None,
                      cancelled=self.cancelled.is_set), controller.voice_status()), loaded,
                  allow_draft_edits=True)

    def _file(self, title, *, save=False, text=False):
        wx = self.wx
        dialog = wx.FileDialog(self.dialog, title,
            wildcard=_studio_text(self, 'Text (*.txt)|*.txt|All files (*.*)|*.*'
                                  if text else 'Audio project (*.json)|*.json'),
            defaultFile='audio-project.json' if save and not text else '',
            # Replacement consent follows selection, after its exact state is captured.
            style=wx.FD_SAVE if save else (wx.FD_OPEN | wx.FD_FILE_MUST_EXIST))
        try:
            return Path(dialog.GetPath()) if dialog.ShowModal() == wx.ID_OK else None
        finally:
            dialog.Destroy()

    def _register_save_participant(self):
        from .save_all import SaveCoordinator, coordinator_for
        coordinator = coordinator_for(self.parent) or SaveCoordinator()
        self._save_coordinator = self.dialog._save_coordinator = coordinator
        self._save_unregister = coordinator.register(
            f'studio.{id(self)}', 'Audio Studio — ' + self.controller.title,
            dirty=lambda: not self.closed and (self.editing_dirty or self.controller.dirty),
            save=self._save_for_all, focus=self.script.SetFocus,
            revision=lambda: (self.closed, getattr(self, '_save_edit_generation', 0), self.editing_dirty,
                              getattr(self, '_script_dirty', False), self.controller._saved_value,
                              _json_text(self.controller.to_dict())))

    def _save_for_all(self, completed):
        from .save_all import SaveResult
        if self.closed:
            completed(SaveResult(False, 'The Audio Studio window is closed.'))
        elif _draft_edit_blocked(self):
            completed(SaveResult(False, 'An Audio Studio operation is running; the draft remains open.'))
        else:
            saved = self.save()
            completed(SaveResult(saved, '' if saved else
                                 'The project save was not completed; the draft remains open.'))

    def save_all(self, event=None):
        if self.closed:
            return
        def completed(summary):
            if not self.closed:
                self._message(summary.message(), focus=True)
        if not self._save_coordinator.save_all(completed, cancelled=lambda: self.closed):
            self._message(_studio_text(self, 'Save All is already waiting for a durable save result.'), focus=True)

    def _unsaved(self):
        if not self.editing_dirty and not self.controller.dirty:
            return True
        wx = self.wx
        prompt = wx.MessageDialog(self.dialog, _studio_text(self, 'Save this project before continuing?'),
                                  _studio_text(self, 'Unsaved Audio Studio changes'),
                                  wx.YES_NO | wx.CANCEL | wx.CANCEL_DEFAULT | wx.ICON_QUESTION)
        try:
            prompt.SetYesNoCancelLabels(_studio_text(self, 'Save changes'),
                                        _studio_text(self, 'Discard changes'),
                                        _studio_text(self, 'Cancel'))
            choice = prompt.ShowModal()
        finally:
            prompt.Destroy()
        if choice == wx.ID_YES:
            return self.save()
        return choice == wx.ID_NO

    def new(self, event=None):
        if self.busy or not self._unsaved():
            return
        if not self._stop_for_project_change():
            return
        self.controller.new()
        self.plan_text.ChangeValue('')
        self._refresh_text()
        self.script.SetFocus()

    def open(self, event=None):
        if self.busy or not self._unsaved():
            return
        path = self._file(_studio_text(self, 'Open local Audio Studio project'))
        if path is None:
            return
        try:
            if not self._stop_for_project_change():
                return
            self.controller.open(path)
            self._refresh_text()
            self.plan_text.ChangeValue('')
            self._message(_studio_text(self, 'Project opened. Choose Recover draft if you want its saved recovery copy.'), focus=True)
        except Exception as exc:
            self._error(exc)

    def save(self, event=None):
        if _draft_edit_blocked(self):
            return False
        try:
            self._capture()
            if self.controller.project_path is None:
                if self.controller.output_dir is not None:
                    return self.save_as()
                self.controller.save_in_library()
            else:
                self.controller.save()
            self._refresh_text()
            self._message(_studio_text(self, 'Project saved, including the original and current reading copy.'), focus=True)
            return True
        except Exception as exc:
            self._error(exc)
            return False

    def open_library(self, event=None):
        from .research_actions import localize_dialog_buttons

        if self.busy or not self._unsaved():
            return
        try:
            projects = ManagedProjects(self.controller.private_root).projects()
            if not projects:
                self._message(_studio_text(self, 'There are no saved audio projects in this library yet.'), focus=True)
                return
            labels = [_studio_text(self, '{title} — project {index}', title=title, index=index) for index, (title, _path) in enumerate(projects, 1)]
            chooser = self.wx.SingleChoiceDialog(self.dialog, _studio_text(self, 'Choose a saved audio project.'),
                                                _studio_text(self, 'Library audio projects'), labels)
            try:
                localize_dialog_buttons(chooser, self.parent, self.wx)
                if chooser.ShowModal() != self.wx.ID_OK:
                    return
                selected = chooser.GetSelection()
            finally:
                chooser.Destroy()
            if not 0 <= selected < len(projects):
                self._message(_studio_text(self, 'Choose one saved audio project.'), focus=True)
                return
            if not self._stop_for_project_change():
                return
            self.controller.open(projects[selected][1])
            self._refresh_text()
            self.plan_text.ChangeValue('')
            self._message(_studio_text(self, 'Library audio project opened. Its output stays with this library.'), focus=True)
        except Exception as exc:
            self._error(exc)

    def save_as(self, event=None):
        if _draft_edit_blocked(self):
            return False
        try:
            self._capture()
            path = self._file(_studio_text(self, 'Save Audio Studio project as'), save=True)
            if path is None:
                return False
            approval = approve_export_destination(self.dialog, path, private_root=self.controller.private_root)
            if approval is None:
                return False
            # The old managed queue belongs to the old project path. Flush its
            # measured cursor before Save As can rebind the controller.
            queue = getattr(self, 'queue_state', None)
            if queue is not None and not queue.save_now():
                return False
            self.controller.save(path, overwrite=True, approval=approval)
            self._refresh_text()
            self._message(_studio_text(self, 'Project saved to {path}', path=path), focus=True)
            return True
        except Exception as exc:
            self._error(exc)
            return False

    def recover(self, event=None):
        if self.busy:
            return
        try:
            if self.editing_dirty and not self._unsaved():
                return
            self.controller.recover()
            self._refresh_text()
            self._message(_studio_text(self, 'Recovery draft restored. Review it and press Ctrl+S to commit it.'), focus=True)
        except Exception as exc:
            self._error(exc)

    def backup(self, event=None):
        if self.busy or not self.save():
            return
        wx = self.wx
        chooser = wx.FileDialog(self.dialog, _studio_text(self, 'Create a new Audio Studio snapshot'),
            defaultFile='audio-project-snapshot.zip', wildcard=_studio_text(self, 'Audio snapshot (*.zip)|*.zip'), style=wx.FD_SAVE)
        try:
            if chooser.ShowModal() != wx.ID_OK:
                return
            destination = Path(chooser.GetPath())
        finally:
            chooser.Destroy()
        from ..audio.backup import backup_project
        source, folder = self.controller.project_path, self.controller.output_dir
        self._run('Backing up the idle audio project, recovery draft, assets, cache and completed output.',
            lambda: backup_project(source, destination, project_dir=folder, cancelled=self.cancelled.is_set,
                content_cancelled=self.cancelled.is_set,
                on_status=lambda message: self.wx.CallAfter(self._message, message)),
            lambda result: self._message(_studio_text(self,
                'Audio project snapshot saved: {snapshot}\n{files} files; {bytes} bytes.\n'
                'Research libraries, API profiles and installed voice/music models require their separate backups.',
                snapshot=result['snapshot'], files=result['files'], bytes=result['bytes']), focus=True))

    def restore(self, event=None):
        from .research_actions import localize_dialog_buttons

        if self.busy or not self._unsaved():
            return
        wx = self.wx
        chooser = wx.FileDialog(self.dialog, _studio_text(self, 'Choose an Audio Studio snapshot'),
            wildcard=_studio_text(self, 'Audio snapshot (*.zip)|*.zip'), style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST)
        try:
            if chooser.ShowModal() != wx.ID_OK:
                return
            snapshot = Path(chooser.GetPath())
        finally:
            chooser.Destroy()
        parent = wx.DirDialog(self.dialog, _studio_text(self, 'Choose the parent folder for a new restored project'),
                              style=wx.DD_DEFAULT_STYLE | wx.DD_DIR_MUST_EXIST)
        try:
            if parent.ShowModal() != wx.ID_OK:
                return
            directory = Path(parent.GetPath())
        finally:
            parent.Destroy()
        name = wx.TextEntryDialog(self.dialog, _studio_text(self, 'Name of a new folder; existing folders cannot be replaced.'),
                                  _studio_text(self, 'Restored audio project folder'), 'restored-audio-project')
        try:
            localize_dialog_buttons(name, self.parent, wx)
            if name.ShowModal() != wx.ID_OK:
                return
            basename = name.GetValue()
        finally:
            name.Destroy()
        try:
            from ..research.export_file import _filename
            _filename(basename)
            destination = directory / basename
            if destination.resolve().is_relative_to(self.controller.private_root.resolve()):
                raise ValueError('Restore the audio project outside the private research-library folder.')
        except Exception as exc:
            self._error(exc)
            return
        from ..audio.backup import restore_project

        def restored(result):
            self.controller.open(result['project_file'])
            self._refresh_text()
            self.plan_text.ChangeValue('')
            self._message(_studio_text(self,
                'Audio project verified and restored: {directory}\n'
                'Output now points to the restored audio folder. Render / resume verifies reusable completed chunks. '
                'Use Recover draft for any saved recovery copy. Installed voices and models must be configured locally.',
                directory=result['directory']), focus=True)
        self._run('Verifying the snapshot before restoring into a new folder.',
            lambda: restore_project(snapshot, destination, cancelled=self.cancelled.is_set,
                on_status=lambda message: self.wx.CallAfter(self._message, message)), restored)

    def autosave(self, event=None):
        if not self.closed and getattr(self, 'queue_state', None) is not None:
            self.queue_state.autosave()
        if _draft_edit_blocked(self) or self.closed or not self.editing_dirty:
            return
        try:
            self._capture()
            # Keep the command feedback that the keyboard user or assistive
            # reader is currently reading. Persistence still runs; failures
            # and unsaved standalone-output guidance must still be reported.
            status = getattr(self, 'status', None)
            previous_error = getattr(self, '_recovery_status_error', None)
            reading_status = status is not None and status.HasFocus()
            current = status.GetValue() if reading_status else None
            preserve_status = bool(current and current != previous_error)
            if self.controller.project_path is None:
                if self.controller.output_dir is not None:
                    self._message(_studio_text(self, 'Use Save As to keep the draft for the selected standalone output folder.'))
                    return
                self.controller.save_in_library()
                self._refresh_text()
                self._recovery_status_error = None
                if not preserve_status:
                    self._message(_studio_text(self, 'New audio project saved in the library, including its current draft.'))
                return
            self.controller.save_recovery()
            self._recovery_status_error = None
            if not preserve_status:
                self._message(_studio_text(self, 'Recovery draft saved. Ctrl+S commits the project.'))
        except Exception as exc:
            self._recovery_status_error = _studio_text(self, 'Recovery draft was not saved: {error}',
                                                       error=_studio_text(self, str(exc)))
            self._message(self._recovery_status_error)

    def import_text(self, event=None):
        if self.busy or not self._unsaved():
            return
        path = self._file(_studio_text(self, 'Import original UTF-8 or Unicode text for narration'), text=True)
        if path is None:
            return
        try:
            payload = read_document(path, byte_budget=self.controller.loading_budget)
            # UTF-32 LE shares the first two BOM bytes with UTF-16 LE.
            # Match the longest BOM first or a valid file becomes NUL-filled text.
            if payload.startswith((b'\xff\xfe\x00\x00', b'\x00\x00\xfe\xff')):
                encoding = 'utf-32'
            elif payload.startswith((b'\xff\xfe', b'\xfe\xff')):
                encoding = 'utf-16'
            else:
                encoding = 'utf-8-sig'
            try:
                source = payload.decode(encoding)
            except UnicodeError as exc:
                raise ValueError('Choose valid UTF-8, UTF-16 or UTF-32 text.') from exc
            if '\x00' in source:
                raise ValueError('Imported text contains a NUL character. Choose a plain Unicode text file.')
            if not self._stop_for_project_change():
                return
            self.controller.new(source, title=path.stem, source_id='text-file:' + text_digest(source),
                                source_reference={'kind': 'local-text', 'filename': path.name,
                                                  'original_path': str(path.absolute()),
                                                  'bytes_sha256': hashlib.sha256(payload).hexdigest()})
            self._refresh_text()
            self._message(_studio_text(self, 'Text imported as an immutable original with a separate editable reading copy.'), focus=True)
        except Exception as exc:
            self._error(exc)

    def replace_literal(self, event=None):
        try:
            self._capture()
            count = self.controller.replace_literal(self.find.GetValue(), self.replacement.GetValue(),
                                                    all_occurrences=self.replace_all.GetValue())
            self._refresh_text()
            self._message(_studio_text(self, '{count} literal replacement(s) applied to the reading copy. Original text unchanged.', count=count), focus=True)
        except Exception as exc:
            self._error(exc)

    def review_dialogue(self, event=None):
        from .research_actions import NativeDialogs, localize_dialog_buttons
        from ..audio.dialogue_suggestions import approved_script
        try:
            self._capture()
            controller, draft = self.controller, self.controller.draft
            proposal = controller.dialogue_suggestions()
            if not proposal.turns:
                self._message(_studio_text(self, 'No explicit local dialogue markers were found.'), focus=True)
                return
            binding = (controller.project_id, controller.title, controller.voice, controller.language,
                       controller.input_kind, draft.source_id, draft.source_sha256, draft.edits, controller.span_voices,
                       getattr(self, '_save_edit_generation', 0))

            def current():
                if (self.closed or self.close_pending or self.busy or self.controller is not controller
                        or controller.draft is not draft or self._script_dirty
                        or binding != (controller.project_id, controller.title, controller.voice,
                            controller.language, controller.input_kind, draft.source_id,
                            draft.source_sha256, draft.edits, controller.span_voices, getattr(self, '_save_edit_generation', 0))):
                    raise ValueError('The original text or dialogue suggestions changed. Review again.')

            wx = self.wx
            heading = _studio_text(self, 'Review local dialogue suggestions')
            dlg = wx.Dialog(self.dialog, title=heading, size=(780, 580),
                            style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
            layout = wx.BoxSizer(wx.VERTICAL)
            multiple_segments = (len({turn.line for turn in proposal.turns}) < len(proposal.turns)
                                 or any('\r' in turn.raw or '\n' in turn.raw
                                        for turn in proposal.turns))
            label = _studio_text(self, (
                'Source segments and suggested roles; literary dashes do not identify a speaker.'
                if multiple_segments else
                'Source lines and suggested roles; literary dashes do not identify a speaker.'))
            layout.Add(wx.StaticText(dlg, label=label), 0, wx.ALL, 8)
            review = wx.TextCtrl(dlg, value='\n'.join(
                f'{index}. {turn.review_role}: {turn.raw}'
                for index, turn in enumerate(proposal.turns, 1)), style=wx.TE_MULTILINE | wx.TE_READONLY)
            review.SetName(label)
            layout.Add(review, 1, wx.EXPAND | wx.ALL, 8)
            label = _studio_text(self, (
                'One role per numbered source segment. Leave the text after the colon empty to keep its original narration.'
                if multiple_segments else
                'One role per numbered source line. Leave the text after the colon empty to keep its original narration.'))
            layout.Add(wx.StaticText(dlg, label=label), 0, wx.ALL, 8)
            # Keep each row explicitly numbered; trailing rejected rows must
            # survive native multiline normalization and cannot shift identities.
            field = wx.TextCtrl(dlg, value='\n'.join(
                f'{index}: {turn.review_role}' for index, turn in enumerate(proposal.turns, 1)),
                style=wx.TE_MULTILINE)
            field.SetName(label)
            layout.Add(field, 1, wx.EXPAND | wx.ALL, 8)
            layout.Add(dlg.CreateStdDialogButtonSizer(wx.OK | wx.CANCEL), 0, wx.EXPAND | wx.ALL, 8)
            localize_dialog_buttons(dlg, self.parent, wx)
            dlg.SetSizer(layout)
            dlg.SetEscapeId(wx.ID_CANCEL)
            review.SetFocus()
            try:
                if dlg.ShowModal() != wx.ID_OK:
                    return
                rows = field.GetValue().splitlines()
            finally:
                dlg.Destroy()
            current()
            if len(rows) != len(proposal.turns) or any(
                    not row.startswith(f'{index}:') for index, row in enumerate(rows, 1)):
                raise ValueError('Keep every numbered role row in its original order.')
            roles = tuple(row.split(':', 1)[1].strip() for row in rows)
            preview = approved_script(draft.source_text, proposal, roles, title=controller.title,
                                      voice=controller.voice, language=controller.language)
            self._show_text(_studio_text(self, 'Reviewed structured dialogue copy'), preview)
            current()
            if NativeDialogs().choose(self.dialog, heading,
                    _studio_text(self, 'Use this reviewed structured copy? Original source stays unchanged; outer line whitespace is normalized for speech.'),
                    (_studio_text(self, 'Apply'), _studio_text(self, 'Cancel'))) != 0:
                return
            current()
            controller.approve_dialogue_suggestions(proposal, roles)
            self._refresh_text()
            self._message(_studio_text(self, 'Reviewed dialogue copy applied. Assign local role voices and save the project.'), focus=True)
        except Exception as exc:
            self._error(exc)

    def ukrainian_stress(self, event=None):
        from ..reader.speech_normalization import prepare_ukrainian_stress
        from .live_reading import selected_source_offsets
        from .research_actions import NativeDialogs
        from .speech_preparation import choose_kx47_installation

        try:
            self._capture()
            controller, draft = self.controller, self.controller.draft
            original, mode = controller.script, controller.input_kind
            start, end = selected_source_offsets(self.script, original)
            if mode == 'script':
                _validate_script_stress_selection(original, start, end)
            elif start == end:
                start, end = 0, len(original)
            root = choose_kx47_installation(self.dialog, self.wx)
            if root is None:
                return

            def ensure_current():
                if self.cancelled.is_set():
                    raise InterruptedError('Ukrainian stress review cancelled.')
                if (self.closed or self.controller is not controller or controller.draft is not draft
                        or controller.script != original or controller.input_kind != mode or self._script_dirty):
                    raise ValueError('The Studio text or project changed. Preview stress again.')

            def finished(proposal):
                ensure_current()
                if not proposal.changed:
                    self._message(_studio_text(self, 'The dictionary has no additional unambiguous stress suggestions here.'), focus=True)
                    return
                self._show_text(_studio_text(self, 'Reviewed Ukrainian stress proposal'), proposal.text)
                ensure_current()
                if NativeDialogs().choose(self.dialog, _studio_text(self, 'Apply Ukrainian stress'),
                        _studio_text(self, 'Apply these accents to the current reading text?'), (_studio_text(self, 'Apply'), _studio_text(self, 'Cancel'))) != 0:
                    return
                ensure_current()
                controller.edit_script(original[:start] + proposal.text + original[end:])
                self._refresh_text()
                self._message(_studio_text(self, 'Reviewed accents applied. Ctrl+S saves the Studio project. Undo is available.'), focus=True)

            self._run('Reviewing Ukrainian word stress', lambda: prepare_ukrainian_stress(
                original[start:end], root, cancelled=self.cancelled.is_set), finished)
        except Exception as exc:
            self._error(exc)

    def undo(self, event=None):
        try:
            self._capture()
            changed = self.controller.undo_preparation()
            self._refresh_text()
            self._message(_studio_text(self, 'Reading edit undone.' if changed else 'No reading edit to undo.'), focus=True)
        except Exception as exc:
            self._error(exc)

    def redo(self, event=None):
        try:
            self._capture()
            changed = self.controller.redo_preparation()
            self._refresh_text()
            self._message(_studio_text(self, 'Reading edit restored.' if changed else 'No reading edit to redo.'), focus=True)
        except Exception as exc:
            self._error(exc)

    def _show_text(self, title, value):
        wx = self.wx
        dialog = wx.Dialog(self.dialog, title=title, size=(800, 600),
                           style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        layout = wx.BoxSizer(wx.VERTICAL)
        # MSAA/UIA may derive the native edit name from its preceding sibling.
        # Escape literal ampersands: this caption must not introduce Alt mnemonics.
        layout.Add(wx.StaticText(dialog, label=title.replace('&', '&&')), 0, wx.ALL, 8)
        reader = wx.TextCtrl(dialog, value=value, style=wx.TE_READONLY | wx.TE_MULTILINE)
        reader.SetName(title)
        layout.Add(reader, 1, wx.EXPAND | wx.ALL, 8)
        button = wx.Button(dialog, wx.ID_CANCEL, _studio_text(self, 'Close'))
        button.SetName(_studio_text(self, 'Close {title}', title=title))
        layout.Add(button, 0, wx.ALL, 8)
        dialog.SetSizer(layout)
        dialog.SetEscapeId(wx.ID_CANCEL)
        reader.SetInsertionPoint(0)
        reader.SetFocus()
        try:
            dialog.ShowModal()
        finally:
            dialog.Destroy()

    def choose_span_voice(self, event=None):
        from .live_reading import selected_source_offsets
        from .research_actions import NativeDialogs
        from .span_speech import require_speech_controls, voice_snapshot
        try:
            self._capture()
            controller, draft = self.controller, self.controller.draft
            source = controller.script
            start, end = selected_source_offsets(self.script, source)
            if start == end:
                raise ValueError('Select spoken text before choosing its voice.')
            from ..audio.span_voices import SpanVoices
            record = controller.span_voices or SpanVoices.empty(draft)
            # Validate the selected source range before opening the native choice.
            record.assign(draft, start, end, controller.voice)
            rows = tuple((item['id'], item['name'], tuple(item.get('languages') or ()))
                         for item in self.voice_rows if item.get('available', True))
            if not rows:
                raise ValueError('No local voice is available. Install/configure a supported local voice and reload.')
            binding = (controller.project_id, controller.input_kind, controller.span_voices,
                       controller.voice, controller.language,
                       getattr(self, '_save_edit_generation', 0))
            capabilities = voice_snapshot(self.voice_rows)

            def current():
                current_rows = tuple((item['id'], item['name'], tuple(item.get('languages') or ()))
                                     for item in self.voice_rows if item.get('available', True))
                if (self.closed or self.close_pending or self.busy or self.controller is not controller
                        or controller.draft is not draft or controller.script != source
                        or self._script_dirty or rows != current_rows
                        or capabilities != voice_snapshot(self.voice_rows)
                        or selected_source_offsets(self.script, source) != (start, end)
                        or binding != (controller.project_id, controller.input_kind, controller.span_voices,
                                       controller.voice, controller.language,
                                       getattr(self, '_save_edit_generation', 0))):
                    raise ValueError('The Studio text or project changed. Review selected voices again.')

            title = _studio_text(self, 'Voice for selected text')
            selected = source[start:end]
            caption = _studio_text(self, 'Choose a local voice for the selected text. The original and default voice remain unchanged.')
            preview = selected[:160]
            if len(selected) > 160:
                preview += '…'
            index = NativeDialogs().choose(self.dialog, title, caption + '\n' + preview,
                          [f"{name} — {', '.join(languages)} — {voice}" for voice, name, languages in rows])
            if index is None:
                return
            current()
            languages = tuple(dict.fromkeys(rows[index][2]))
            language_index = NativeDialogs().choose(self.dialog, _studio_text(self, 'Language for selected text'),
                _studio_text(self, 'Choose the language requested from this voice. A fixed language remains unchanged when the project language changes.'),
                [_studio_text(self, 'Project language ({code})', code=controller.language), *languages])
            if language_index is None:
                return
            current()
            language = None if language_index == 0 else languages[language_index - 1]
            selected_voice = rows[index][0]
            revised = record.assign(draft, start, end, selected_voice, language=language)
            selected_span = next(item for item in revised.selections
                                 if (item.start, item.end) == (start, end))
            metadata = next(item for item in self.voice_rows if item['id'] == selected_voice)
            require_speech_controls(selected_span, metadata.get('controls') or (),
                                    tr=lambda message, **values: _studio_text(self, message, **values))
            controller.assign_span_voice(start, end, selected_voice, language=language)
            self._changed()
            self._message(_studio_text(self, 'Selected-text voice and language assigned. Save the project to retain them.'), focus=True)
        except Exception as exc:
            self._error(exc)

    def edit_span_speech(self, event=None):
        from .span_speech import show_span_speech
        show_span_speech(self)

    def manage_span_voices(self, event=None):
        from .research_actions import NativeDialogs
        try:
            if self.closed or self.close_pending or self.busy:
                return
            controller, draft = self.controller, self.controller.draft
            record = controller.span_voices
            if record is None:
                self._message(_studio_text(self, 'No selected-text voice overrides are saved.'), focus=True)
                return
            # Clearing remains available even if a pending native text edit
            # has not yet been accepted. Never refresh away that text.
            rows = [_studio_text(self, 'Remove all selected-text voices')]
            for item in record.selections:
                language = (item.language if item.language is not None else
                            _studio_text(self, 'Project language ({code})', code=controller.language))
                settings = ''
                if item.has_speech_settings:
                    settings = ' — ' + _studio_text(self, 'Rate {rate}; pitch {pitch}; volume {volume}%',
                        rate=item.rate, pitch=item.pitch, volume=format(item.volume * 100, '.12g'))
                rows.append(f'{item.start}–{item.end}: {draft.text[item.start:item.end][:80]} — {item.voice} — {language}{settings}')
            binding = (controller.project_id, record, getattr(self, '_save_edit_generation', 0))
            index = NativeDialogs().choose(self.dialog, _studio_text(self, 'Manage selected-text voices'),
                      _studio_text(self, 'Choose which saved voice assignment to remove.'), rows)
            if index is None:
                return
            if (self.closed or self.close_pending or self.busy or self.controller is not controller
                    or controller.draft is not draft
                    or binding != (controller.project_id, controller.span_voices,
                                   getattr(self, '_save_edit_generation', 0))):
                raise ValueError('The Studio text or project changed. Review selected voices again.')
            if index == 0:
                controller.clear_span_voices()
            else:
                item = record.selections[index - 1]
                controller.assign_span_voice(item.start, item.end, None)
            self._changed()
            self._message(_studio_text(self, 'Selected-text voice assignment removed. Save the project.'), focus=True)
        except Exception as exc:
            self._error(exc)

    def show_original(self, event=None):
        self._show_text(_studio_text(self, 'Immutable original text — not edited by narration preparation'),
                        self.controller.draft.source_text)

    def choose_audio_output(self, event=None):
        from ..audio.models import FORMATS
        from .research_actions import localize_dialog_buttons

        try:
            self._capture()
            if is_book_part(self.controller.source_reference):
                raise ValueError(_studio_text(self, 'Review a new book plan to change output for this saved book part.'))
        except ValueError as exc:
            self._error(exc)
            return

        wx = self.wx
        previous = self.controller.output_settings
        dialog = wx.Dialog(self.dialog, title=_studio_text(self, 'Output format and stems'))
        layout = wx.BoxSizer(wx.VERTICAL)
        layout.Add(wx.StaticText(dialog, label=_studio_text(self, 'The WAV master is always kept.')), 0, wx.ALL, 8)
        fields = (
            ('output_format', 'Audio output format', (None, *FORMATS),
             ('From script or project default', *(value.upper() for value in FORMATS))),
            ('export_stems', 'Separate WAV stems', (None, True, False),
             ('From script or project default', 'Keep separate WAV stems', 'Master only')),
        )
        controls = []
        for key, label, values, labels in fields:
            label = _studio_text(self, label)
            layout.Add(wx.StaticText(dialog, label=label), 0, wx.LEFT | wx.RIGHT | wx.TOP, 8)
            choice = wx.Choice(dialog, choices=[_studio_text(self, item) for item in labels])
            choice.SetName(label)
            choice.SetSelection(values.index(previous.get(key)))
            layout.Add(choice, 0, wx.EXPAND | wx.ALL, 8)
            controls.append(choice)
        layout.Add(dialog.CreateStdDialogButtonSizer(wx.OK | wx.CANCEL), 0, wx.EXPAND | wx.ALL, 8)
        localize_dialog_buttons(dialog, self.parent, wx)
        dialog.SetSizerAndFit(layout)
        dialog.SetEscapeId(wx.ID_CANCEL)
        controls[0].SetFocus()
        try:
            if dialog.ShowModal() != wx.ID_OK:
                return
            # The dialog owns only format and stems. Retain the sample rate
            # and disk budget of a reopened or assistant-provided plan.
            options = dict(previous)
            for (key, _, values, _), choice in zip(fields, controls):
                selection = choice.GetSelection()
                if selection > 0:
                    options[key] = values[selection]
                else:
                    options.pop(key, None)
        finally:
            dialog.Destroy()
        if options != previous:
            self.controller.configure(output_options=options)
            self.plan_text.ChangeValue('')
            self._changed()
            self._message(_studio_text(self, 'Output settings changed. Preview the plan to review them or press Ctrl+S to save.'), focus=True)

    def help(self, event=None):
        from .audio_effects import effect_reference
        self._show_text(_studio_text(self, 'Audio Studio script and keyboard guide'),
                        _studio_text(self, SCRIPT_HELP) + '\n\n' + effect_reference(
                            getattr(getattr(self, 'parent', None), 'ui_language', 'en')))

    def edit_markers(self, event=None):
        try:
            self._capture()
            controller, draft = self.controller, self.controller.draft
            snapshot = controller.marker_snapshot()
        except Exception as exc:
            self._error(exc)
            return

        def select(editor):
            def current():
                if (self.closed or self.close_pending or self.cancelled.is_set()
                        or self.controller is not controller or controller.draft is not draft):
                    raise InterruptedError('The marker editor no longer belongs to the current open Studio draft.')
                controller._assert_marker_snapshot(editor.fingerprint)

            current()
            from .audio_markers import show_marker_editor
            request = show_marker_editor(self.dialog, editor.plan,
                selected_id=getattr(self, '_selected_marker_id', None), current=current)
            if request is None:
                return
            current()

            def accept(result):
                current()
                changed = controller.accept_marker_edit(result)
                self._selected_marker_id = result['marker_id']
                self._refresh_text()
                self._message(_studio_text(self, 'Scene marker updated. Save the project to keep it.'
                              if changed else 'The scene marker is unchanged.'), focus=True)

            self._run('Applying the scene marker edit',
                lambda: controller.prepare_marker_edit(editor, request,
                    cancelled=self.cancelled.is_set), accept)

        self._run('Reading current scene markers',
            lambda: controller.marker_editor(snapshot, cancelled=self.cancelled.is_set), select)

    def edit_clips(self, event=None):
        try:
            self._capture()
            controller, draft = self.controller, self.controller.draft
            snapshot = controller.clip_snapshot()
        except Exception as exc:
            self._error(exc)
            return

        def selected(editor):
            def current():
                if (self.closed or self.close_pending or self.cancelled.is_set()
                        or self.controller is not controller or controller.draft is not draft):
                    raise InterruptedError('The clip editor no longer belongs to the current open Studio draft.')
                controller._assert_clip_snapshot(editor.fingerprint)

            current()
            from .audio_clips import show_clip_editor
            request = show_clip_editor(self.dialog, editor.plan,
                selected_id=getattr(self, '_selected_clip_id', None),
                clipboard_available=getattr(controller, '_clip_clipboard', None) is not None,
                local_favorites=getattr(controller, 'asset_favorites', ()))
            if request is None:
                return
            current()

            def accepted(value):
                current()
                if 'favorites' in value:
                    from .audio_clips import choose_saved_favorite
                    selected_favorite = choose_saved_favorite(self.dialog, value['favorites'])
                    if selected_favorite is None:
                        return
                    current()
                    request = {'action': 'add_favorite', 'scene_id': value['scene_id'],
                               'position': value['position'], 'selected': selected_favorite}
                    self._run('Retaining and checking the clip edit',
                        lambda: controller.prepare_clip_edit(editor, request, cancelled=self.cancelled.is_set), accepted)
                    return
                controller.accept_clip_edit(value)
                self._selected_clip_id = value.get('clip_id')
                if 'preview' in value:
                    path = Path(value['preview'])
                    def play():
                        try:
                            current()
                            controller._assert_clip_snapshot(value['fingerprint'])
                            index = self.playback_device.GetSelection()
                            device = self._selected_playback_binding(index)
                            self.playback.play(path, device_id=device)
                            self.playback.set_segments([])
                            self._refresh_playback_choices()
                            self._last_playback_error = None
                            self.refresh_playback()
                            self._message(_studio_text(self, 'Playing the selected saved clip. Stop playback is available in Production.'), focus=True)
                        except Exception as exc:
                            self._error(exc)
                    self._with_quiet_output(play)
                else:
                    self._refresh_text()
                    self.script.SetFocus()
                    message = ('Audio favorites updated in this draft. Save the project to update the library; original audio is retained.'
                               if value.get('favorite_update') else
                               'Clip copied. Choose a chapter and Start, then Paste clip.'
                               if 'clipboard' in value and 'script' not in value else
                               'Clip edit applied to the draft. Undo keeps the previous script; save and render to update the master.')
                    self._message(_studio_text(self, message), focus=True)
            label = 'Preparing selected clip preview' if request['action'] == 'preview' else 'Retaining and checking the clip edit'
            self._run(label, lambda: controller.prepare_clip_edit(
                editor, request, cancelled=self.cancelled.is_set), accepted)

        self._run('Reading chapter clip settings',
                  lambda: controller.clip_editor(snapshot), selected)

    def add_effect(self, event=None):
        try:
            self._capture()
            controller = self.controller
            if controller.input_kind != 'script':
                raise ValueError(_studio_text(self, 'Choose Structured production script before editing role or master effects.'))
            from ..audio.effect_editing import RoleEffectEditor
            from ..reader.narration import protect_original_path
            from .audio_effects import show_effect_editor
            editor = RoleEffectEditor(controller.script, voice=controller.voice, language=controller.language)
            draft = controller.draft
            binding = (controller.project_id, controller.voice, controller.language, controller.input_kind)

            def protect(destination):
                controller._protect_original(destination)
                if controller.project_path is not None:
                    protect_original_path(str(controller.project_path), destination)
                    recovery = controller.project_path.with_name(controller.project_path.name + '.recovery.json')
                    protect_original_path(str(recovery), destination)

            updated = show_effect_editor(self.dialog, editor, private_root=controller.private_root,
                                         protect_destination=protect,
                                         language=getattr(getattr(self, 'parent', None), 'ui_language', 'en'))
            if updated is None:
                return
            if (self.closed or self.controller is not controller or controller.draft is not draft
                    or controller.script != editor.original_script
                    or (controller.project_id, controller.voice, controller.language, controller.input_kind) != binding):
                raise ValueError(_studio_text(self, 'The project changed while effect settings were open. Review its current chain again.'))
            controller.edit_script(updated)
            self._refresh_text()
            self.script.SetFocus()
            self._message(_studio_text(self, 'Role and master effects updated in the draft. Save and preview before rendering.'), focus=True)
        except Exception as exc:
            self._error(exc)

    def export_copy(self, event=None):
        try:
            self._capture()
            path = self._file(_studio_text(self, 'Export separate reading copy'), save=True, text=True)
            if path is not None:
                approval = approve_export_destination(self.dialog, path, private_root=self.controller.private_root)
                if approval is None:
                    return
                self.controller.export_reading_copy(path, overwrite=True, approval=approval)
                self._message(_studio_text(self, 'Reading copy exported. Original sources and quotations are unchanged.'), focus=True)
        except Exception as exc:
            self._error(exc)

    def export_book(self, book_format):
        if (getattr(self, 'busy', False) or self.closed or self.close_pending
                or getattr(self, '_publication_request', None) is not None):
            return
        request = self._publication_request = object()
        controller, frame, window = self.controller, self.parent, self.dialog
        library = getattr(frame, 'library', None)
        scope, library_root = getattr(frame, 'active', None), getattr(library, 'root', None)
        private_root, draft, result = controller.private_root, controller.draft, controller.result
        initial_job = getattr(self, '_job_token', None)
        stop, snapshot, started, worker_token = self.cancelled, None, False, [None]
        # A fresh explicit request may follow an older cancelled operation.
        stop.clear()

        def revision():
            # These public draft values bind all plan inputs without reparsing
            # source text or replaying its edit history at each native boundary.
            return (controller.project_id, controller.title, controller.voice, controller.language,
                    controller.input_kind, controller.project_path, controller.output_dir,
                    controller.ffmpeg, controller.parser, draft.source_id, draft.source_sha256,
                    draft.source_text, draft.edits, _json_text(controller.source_reference),
                    _json_text(controller.output_settings), _json_text(controller.result),
                    getattr(controller, 'span_voices', None),
                    getattr(self, '_save_edit_generation', 0), getattr(self, '_script_dirty', False))

        def current():
            if (self.closed or self.parent is not frame or self.dialog is not window
                    or self.controller is not controller or self.cancelled is not stop
                    or getattr(self, '_publication_request', None) is not request
                    or getattr(frame, '_closing', False) or getattr(frame, 'library', None) is not library
                    or getattr(frame, 'active', None) != scope or getattr(library, 'root', None) != library_root
                    or controller.private_root != private_root or controller.draft is not draft
                    or snapshot is not None and controller.result is not result):
                return False
            try:
                return snapshot is None or revision() == snapshot
            except (AttributeError, TypeError, ValueError):
                return False

        def visible_current():
            # Pending Close revokes presentation, but the same accepted worker
            # must still settle through _run and reach its ordinary close path.
            if self.close_pending or not current():
                return False
            try:
                deleted = getattr(window, 'IsBeingDeleted', None)
                return bool(window) and (not callable(deleted) or not deleted())
            except (RuntimeError, ReferenceError):
                return False

        def modal_current():
            return (visible_current() and not getattr(self, 'busy', False) and not stop.is_set()
                    and getattr(self, '_job_token', None) is initial_job)

        def retire(_error=None):
            if getattr(self, '_publication_request', None) is request:
                self._publication_request = None

        try:
            self._capture()
            if not modal_current():
                return
            result = controller.result
            snapshot = revision()
            from .audio_publication import show_publication_options
            from ..research.export_file import capture_export_destination
            options = show_publication_options(window, book_format, language=controller.language)
            if not modal_current() or options is None:
                return
            options = dict(options)
            wx = self.wx
            picker = wx.FileDialog(window, _studio_text(self, 'Choose a new synchronized audiobook filename'),
                wildcard='EPUB (*.epub)|*.epub' if book_format == 'epub' else 'DAISY ZIP (*.zip)|*.zip',
                defaultFile='audiobook.epub' if book_format == 'epub' else 'audiobook-daisy.zip',
                style=wx.FD_SAVE)
            try:
                if not modal_current():
                    return
                accepted = picker.ShowModal()
                if not modal_current() or accepted != wx.ID_OK:
                    return
                path = Path(picker.GetPath())
                if not modal_current():
                    return
            finally:
                picker.Destroy()
            if not modal_current():
                return
            approval = capture_export_destination(path, private_root=private_root)
            if not modal_current():
                return
            if not approval.require_absent:
                raise FileExistsError('Choose a new audiobook filename. Existing books are not overwritten.')

            def progress(message):
                token = worker_token[0]
                if not current() or getattr(self, '_job_token', None) is not token:
                    return
                from ..progress import report_progress
                report_progress(phase=str(message))
                def apply():
                    if visible_current() and getattr(self, '_job_token', None) is token:
                        self._message(str(message))
                wx.CallAfter(apply)

            def finished(record):
                try:
                    if not visible_current():
                        return
                    message = _studio_text(self, 'Synchronized audiobook saved and verified.\n{output}'
                        '\nRecovery receipt: {receipt}'
                        '\nMeasured line boundaries; word alignment and reader qualification are not claimed.',
                        output=record['output'], receipt=record['id'])
                    if record.get('cleanup_warning'):
                        message += '\n' + record['cleanup_warning']
                    self._message(message, focus=True)
                finally:
                    retire()

            def work():
                worker_token[0] = getattr(self, '_job_token', None)
                return controller.publish_book(path, book_format=book_format, **options,
                    approval=approval, cancelled=lambda: stop.is_set() or not current()
                        or getattr(self, '_job_token', None) is not worker_token[0], on_status=progress)

            started = self._run('Verifying and publishing the completed audiobook', work, finished,
                                failed=retire, still_current=current)
        except Exception as exc:
            if visible_current() and getattr(self, '_job_token', None) is initial_job:
                self._error(exc)
        finally:
            if not started:
                retire()

    def kx47_voice(self, event=None):
        if (self.busy or self.closed or getattr(self, 'close_pending', False)
                or getattr(self, '_omnivoice_setup_active', False)):
            return
        from .research_actions import localize_dialog_buttons

        wx, window = self.wx, self.dialog
        controller = getattr(self, 'controller', None)
        job_token = getattr(self, '_job_token', None)
        # A new explicit command may follow a previously cancelled job.
        # Clear its old signal only here, never between the modal steps.
        self.cancelled.clear()

        def abandoned():
            return (self.cancelled.is_set() or self.closed or self.busy
                    or getattr(self, 'close_pending', False)
                    or self.dialog is not window
                    or getattr(self, 'controller', None) is not controller
                    or getattr(self, '_job_token', None) is not job_token)

        def choose_file(title, wildcard, style, default_file=''):
            if abandoned():
                return ()
            picker = wx.FileDialog(window, _studio_text(self, title), wildcard=wildcard, style=style, defaultFile=default_file)
            try:
                if picker.ShowModal() != wx.ID_OK or abandoned():
                    return ()
                if style & wx.FD_MULTIPLE:
                    return tuple(map(Path, picker.GetPaths()))
                return (Path(picker.GetPath()),)
            finally:
                picker.Destroy()

        try:
            mode = wx.SingleChoiceDialog(window, _studio_text(self, 'Choose a local voice operation.'), _studio_text(self, 'KX-47 voices'),
                [_studio_text(self, 'Create a profile from same-speaker PCM WAV references'), _studio_text(self, 'Transfer a profile to recorded speech'),
                 _studio_text(self, 'Register an OpenVoice profile as a local speaking voice'),
                 _studio_text(self, 'Create and register a local speaking voice from WAV recordings'),
                 _studio_text(self, 'Register a multilingual OmniVoice GGUF voice from a WAV and transcript'),
                 _studio_text(self, 'Set up local OmniVoice from supplied files'),
                 _studio_text(self, 'Retry retained KX-47 private scratch cleanup')])
            try:
                localize_dialog_buttons(mode, self.parent, wx)
                if mode.ShowModal() != wx.ID_OK or abandoned():
                    return
                selected = mode.GetSelection()
            finally:
                mode.Destroy()
            if abandoned() or type(selected) is not int or selected not in (0, 1, 2, 3, 4, 5, 6):
                return
            if selected == 5:
                from .omnivoice_toolkit_dialog import show_toolkit_setup
                show_toolkit_setup(self, continued=True)
                return
            if selected == 6:
                from ..audio.cleanup import retry_retained_private_cleanup

                def retried(remaining):
                    self._message(_studio_text(
                        self, 'KX-47 private scratch cleanup retry finished. Remaining cleanup owners: {count}.',
                        count=remaining), focus=True)

                self._run(
                    'Retrying retained KX-47 private scratch cleanup',
                    retry_retained_private_cleanup,
                    retried,
                    stop_playback=False,
                )
                return
            from ..audio.kx47_voice_profile import create_voice_profile, transfer_voice_profile
            from ..operations import ResourceRequest
            from ..progress import report_progress
            from .speech_preparation import choose_kx47_installation
            from uuid import uuid4
            enroll = selected == 0
            root = choose_kx47_installation(window, wx)
            if root is None or abandoned():
                return
            wav, npz = 'PCM WAV (*.wav)|*.wav', 'OpenVoice profile (*.npz)|*.npz'
            load = wx.FD_OPEN | wx.FD_FILE_MUST_EXIST
            if selected == 4:
                recording = choose_file('Select the authorized mono 24 kHz PCM16 voice WAV', wav, load)
                if recording and not abandoned():
                    from .kx47_omnivoice_dialog import show_omnivoice
                    show_omnivoice(self, root, recording[0])
                return
            if selected == 2:
                profile = choose_file('Select the authorized local OpenVoice profile', npz, load)
                if profile and not abandoned():
                    from .kx47_named_voice_dialog import show_named_voice
                    show_named_voice(self, root, profile[0])
                return
            if selected == 3:
                recordings = choose_file('Select WAV references of one authorized speaker', wav, load | wx.FD_MULTIPLE)
                if recordings and not abandoned():
                    from .kx47_named_voice_dialog import show_named_voice
                    show_named_voice(self, root, recordings=recordings)
                return
            reference = choose_file('Select WAV references of one authorized speaker' if enroll else 'Select a PCM speech WAV',
                                    wav, load | wx.FD_MULTIPLE if enroll else load)
            if not reference or abandoned():
                return
            profile = () if enroll else choose_file('Select the local OpenVoice profile', npz, load)
            if abandoned() or (not enroll and not profile):
                return
            destination = choose_file('Save a new voice profile' if enroll else 'Save a new transferred WAV',
                                      npz if enroll else wav, wx.FD_SAVE, 'voice.npz' if enroll else 'take.wav')
            if not destination or abandoned():
                return

            def work():
                cancelled = self.cancelled.is_set
                broker = self.controller._resource_broker(cancelled=cancelled)
                budget = ResourceRequest(cpu_slots=1, memory_bytes=broker.limits.memory_bytes,
                                         disk_path=destination[0].parent, disk_bytes=384 * 1024**2)
                with broker.reserve(budget, operation_id='kx47:' + uuid4().hex, cancelled=cancelled) as lease:
                    options = {'cancelled': lease.cancelled, 'progress': lambda phase: report_progress(phase=phase)}
                    if enroll:
                        return create_voice_profile(root, reference, destination[0], **options)
                    return transfer_voice_profile(root, reference[0], profile[0], destination[0], **options)

            def finished(result):
                message = _studio_text(self, 'OpenVoice profile saved.\n{output}' if enroll else
                                       'Transferred speech WAV saved.\n{output}', output=result['output'])
                if not enroll:
                    message += '\n' + _studio_text(self, 'Open the WAV in Playback or select it with Dialogue take at script cursor.')
                self._message(message, focus=True)

            self._run('Preparing local KX-47 voice processing', work, finished)
        except Exception as exc:
            self._error(exc)

    def verify_book(self, event=None):
        from .research_actions import localize_dialog_buttons

        try:
            self._capture()

            def choose(rows):
                wx = self.wx
                if not rows:
                    self._message(_studio_text(self, 'No saved audiobook publication receipt is available.'), focus=True)
                    return
                picker = wx.SingleChoiceDialog(self.dialog,
                    _studio_text(self, 'Choose the saved content receipt, then its existing audiobook file.'),
                    _studio_text(self, 'Verify saved audiobook'), [row['id'] + '; ' + row['format'] + '; ' + row['status'] for row in rows])
                try:
                    localize_dialog_buttons(picker, self.parent, wx)
                    if picker.ShowModal() != wx.ID_OK:
                        return
                    index = picker.GetSelection()
                finally:
                    picker.Destroy()
                if not 0 <= index < len(rows):
                    return
                book = wx.FileDialog(self.dialog, _studio_text(self, 'Select the existing audiobook to verify'),
                    wildcard=_studio_text(self, 'Audiobooks (*.epub;*.zip)|*.epub;*.zip|All files (*.*)|*.*'),
                    style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST)
                try:
                    path = Path(book.GetPath()) if book.ShowModal() == wx.ID_OK else None
                finally:
                    book.Destroy()
                if path is None:
                    return
                identity = rows[index]['id']
                self._run('Verifying saved audiobook bytes and provenance',
                    lambda: self.controller.verify_publication(identity, path, cancelled=self.cancelled.is_set),
                    lambda record: self._message(_studio_text(self,
                        'Saved audiobook content verified.\n{output}\nReceipt: {receipt}\nNo speech or model was run.',
                        output=record['output'], receipt=record['id']), focus=True))

            self._run('Loading saved audiobook receipts',
                lambda: self.controller.publication_receipts(cancelled=self.cancelled.is_set), choose)
        except Exception as exc:
            self._error(exc)

    def choose_output(self, event=None):
        wx = self.wx
        dialog = wx.DirDialog(self.dialog, _studio_text(self, 'Choose local audio output folder'), style=wx.DD_DEFAULT_STYLE | wx.DD_DIR_MUST_EXIST)
        try:
            if dialog.ShowModal() == wx.ID_OK:
                self.output.SetValue(dialog.GetPath())
        finally:
            dialog.Destroy()

    def choose_ffmpeg(self, event=None):
        wx = self.wx
        dialog = wx.FileDialog(self.dialog, _studio_text(self, 'Choose reviewed local FFmpeg executable'), style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST)
        try:
            if dialog.ShowModal() == wx.ID_OK:
                self.controller.configure(ffmpeg=dialog.GetPath())
                self.runtime.SetLabel('FFmpeg: ' + str(self.controller.ffmpeg))
        except Exception as exc:
            self._error(exc)
        finally:
            dialog.Destroy()

    def preview(self, event=None):
        try:
            self._capture()
            self.plan_text.ChangeValue(self.controller.preview())
            self.notebook.SetSelection(2)
            self.plan_text.SetInsertionPoint(0)
            self.plan_text.SetFocus()
        except Exception as exc:
            self._error(exc)

    def render(self, event=None):
        try:
            self._capture()
            preview = self.controller.preview()
            self.plan_text.ChangeValue(preview)
            self.notebook.SetSelection(2)
            if self.controller.project_path is None and self.controller.output_dir is None:
                if not self.save():
                    return
            if self.controller.output_dir is None:
                self.choose_output()
                self._capture()
            if self.controller.output_dir is None:
                return
            if not self.save():
                return

            def progress(status):
                from ..progress import report_progress
                report_progress(phase=str(status))
                token = getattr(self, '_job_token', None)
                def apply():
                    from .studio_render_summary import apply_render_progress
                    apply_render_progress(self, token, status)
                self.wx.CallAfter(apply)

            pause = threading.Event()

            def clear_pause():
                if self._active_render_pause is not pause:
                    return
                self._active_render_pause = None
                if self.dialog and not self.closed and not self.dialog.IsBeingDeleted():
                    self.pause_render_button.SetLabel(_studio_text(self, 'Pause production'))
                    self.pause_render_button.SetName(_studio_text(self, 'Pause production'))
                    self.pause_render_button.Disable()

            def finished(result):
                clear_pause()
                from .studio_render_summary import show_render_completion
                show_render_completion(self, result)
            if self._run('Rendering locally. Completed chunks can be reused after cancellation or restart.',
                         lambda: self.controller.render(cancelled=self.cancelled.is_set, on_status=progress,
                                                        pause_requested=pause.is_set),
                         finished, failed=lambda _error: clear_pause()):
                self._active_render_pause = pause
                self.pause_render_button.Enable()
        except Exception as exc:
            self._error(exc)

    def toggle_render_pause(self, event=None):
        pause = self._active_render_pause
        if pause is None or not self.busy or self.cancelled.is_set():
            return
        if pause.is_set():
            pause.clear()
            label = 'Pause production'
            status = 'Continuation requested. Production will resume at its saved position.'
        else:
            pause.set()
            label = 'Continue production'
            status = 'Pause requested. The current audio step will finish and save first.'
        label = _studio_text(self, label)
        self.pause_render_button.SetLabel(label)
        self.pause_render_button.SetName(label)
        self._message(_studio_text(self, status))

    def cancel(self, event=None):
        self.cancelled.set()
        progress = getattr(self, 'operation_progress', None)
        if progress is not None:
            progress.request_cancel()
        self._message(_studio_text(self, 'Cancellation requested. Waiting for the local worker to checkpoint and stop.'), focus=True)

    def _cancel_content_request(self):
        # Also revoke an action whose synchronous media_action call has not
        # returned its request yet.
        self._content_token = None
        request = getattr(self, '_content_request', None)
        if request is not None:
            request.close()
            if self._content_request is request:
                self._content_request = None

    def _with_quiet_output(self, action, *, retained=None):
        with ExitStack() as pending:
            if retained is not None:
                pending.callback(retained.close)
            self._cancel_content_request()
            progress = getattr(self, 'operation_progress', None)
            if progress is None:
                action()
                return
            controller = self.controller
            result = controller.result
            token = self._content_token = object()
            request = None

            def current():
                return (self._content_token is token and not self.closed
                        and self.controller is controller and controller.result is result
                        and self.operation_progress is progress
                        and not getattr(progress, 'closed', False)
                        and getattr(progress, 'scope_current', True))

            def invoke():
                if not current() or request is not None and request.closed:
                    return
                self._content_token = None
                self._content_request = None
                action()

            def failed(exc):
                if self._content_token is token:
                    self._content_token = None
                    self._content_request = None
                self._error(exc)

            options = {} if retained is None else {'on_close': retained.close}
            request = progress.media_action(invoke, alive=current, failed=failed, **options)
            if self._content_token is token:
                if request is not None and not request.closed:
                    self._content_request = request
                else:
                    self._content_token = None
            elif request is not None:
                # An immediate action may have scheduled a newer request. Never
                # overwrite that request with this already-consumed one.
                request.close()
            if request is not None:
                pending.pop_all()  # The request owns the retained source now.

    def play(self, event=None):
        try:
            selector, inventory = self.playback_device, self.playback_device_ids
            binding_inventory = self.playback_device_bindings
            devices = tuple(inventory)
            bindings = tuple(binding_inventory)
            selected = selector.GetSelection()
            if type(selected) is not int or not 0 <= selected < len(devices):
                raise ValueError('Choose an available playback output.')
            player, native = self.playback, self.playback.native

            def play_current():
                try:
                    if (self.closed or self.playback is not player or player.native is not native
                            or self.playback_device is not selector
                            or self.playback_device_ids is not inventory
                            or tuple(inventory) != devices
                            or self.playback_device_bindings is not binding_inventory
                            or tuple(binding_inventory) != bindings
                            or selector.GetSelection() != selected):
                        raise ValueError('Playback changed while this command was waiting. Choose the command again.')
                    self._play_after_progress(event)
                except Exception as exc:
                    self._error(exc)

            self._with_quiet_output(play_current)
        except Exception as exc:
            self._cancel_content_request()
            self._error(exc)

    def _play_after_progress(self, event=None):
        try:
            if self.controller.result is None:
                raise ValueError('Render or resume the current script before playing its master.')
            if self.editing_dirty:
                raise ValueError('The script has unsaved edits. Preview and render it before playing a current result.')
            result_file = Path(self.controller.result['output'])
            selected = self.playback_device.GetSelection()
            device = self._selected_playback_binding(selected)
            labels = {}
            chapters = self.controller.result.get('chapters', ())
            if chapters:
                for row in chapters:
                    frame, title = row['start_frame'], row['title']
                    if (type(frame) is not int or not isinstance(title, str)
                            or not title.strip() or '\x00' in title):
                        raise ValueError('Invalid chapter navigation metadata.')
                    labels.setdefault(frame, []).append(title)
                for marker in self.controller.result.get('playback_markers', ()):
                    frame, title = marker['frame'], marker['label']
                    if (type(frame) is not int or not isinstance(title, str)
                            or not title.strip() or '\x00' in title):
                        raise ValueError('Invalid marker navigation metadata.')
                    labels.setdefault(frame, []).append(_studio_text(self, 'Marker: {title}', title=title))
            self.playback.play(result_file.parent / 'master.wav' if result_file.suffix.lower() != '.wav' else result_file,
                               device_id=device, segment_frames=[
                                   (frame, ' — '.join(names)[:500])
                                   for frame, names in sorted(labels.items())
                               ])
            self._refresh_playback_choices()
            self._last_playback_error = None
            self.refresh_playback()
            self._message(_studio_text(self, 'Starting the rendered master. Use Pause / resume, timeline controls or Stop playback.'), focus=True)
        except Exception as exc:
            self._error(exc)

    def independent_playback(self, event=None, *, rendered=False):
        """Borrow this exact player; preserve the existing Studio queue on return."""
        if self.busy or self.closed:
            return
        from .playback_controls import PlaybackWorkspace, show_playback_controls
        from ..audio.capture_types import AudioCleanupPending
        controller, frame = self.controller, self.parent
        library = getattr(frame, 'library', None)
        result = controller.result
        original_choices = tuple(self.playback.playlist)
        original_selection = self.playlist_choice.GetSelection()
        timers, settled = [], [False]
        pending_owner = None

        def settle():
            if settled[0] or pending_owner is not None and not pending_owner.quiescent_event.is_set():
                return
            settled[0] = True
            self._playback_cleanup_owner = None
            self.busy = False
            if not self.closed:
                for timer, interval in timers:
                    timer.Start(interval)
                self._refresh_playback_choices()
                if (tuple(self.playback.playlist) == original_choices
                        and 0 <= original_selection < len(original_choices)):
                    self.playlist_choice.SetSelection(original_selection)
                self.refresh_playback()
                if self.close_pending:
                    self.close_pending = False
                    self.close()

        try:
            if rendered:
                if result is None or self.editing_dirty:
                    raise ValueError('Render the current saved script before preparing its playback controls.')
                output = Path(result['output'])
                source = output if output.suffix.lower() == '.wav' else output.parent / 'master.wav'
            else:
                if not 0 <= original_selection < len(original_choices):
                    raise ValueError('Choose an explicit local playlist recording first.')
                source = original_choices[original_selection]
            selected = self.playback_device.GetSelection()
            device = self._selected_playback_binding(selected)
            self.cancelled.clear()
            def current():
                return (not self.closed and self.controller is controller
                        and not getattr(frame, '_closing', False)
                        and (library is None or getattr(frame, 'library', None) is library)
                        and not self.cancelled.is_set()
                        and (not rendered or controller.result is result and not self.editing_dirty))
            if getattr(self, 'queue_state', None) is not None:
                self.queue_state.observe()
            workspace = PlaybackWorkspace(self.playback, source, library_root=controller.private_root,
                                          current=current, ffmpeg=controller.ffmpeg, device_id=device)
            if getattr(self, 'queue_state', None) is not None:
                workspace.preferred_controls = self.queue_state.controls
            self._cancel_content_request()
            for timer in (self.timer, self.playback_timer):
                if timer.IsRunning():
                    timers.append((timer, timer.GetInterval()))
                    timer.Stop()
            self.busy = True
            show_playback_controls(self.dialog, workspace, executor=self.executor,
                progress=getattr(self, 'operation_progress', None), alive=current,
                language=getattr(frame, 'ui_language', 'en'))
            if getattr(self, 'queue_state', None) is not None:
                self.queue_state.controls = workspace.preferred_controls
        except AudioCleanupPending as exc:
            pending_owner = self._playback_cleanup_owner = exc.cleanup_owner
            def ready():
                try:
                    self.wx.CallAfter(settle)
                except RuntimeError:
                    # A destroyed Studio cannot reuse the player. The actual
                    # native owner has already completed before this callback.
                    if self.closed:
                        self._playback_cleanup_owner = None
                        self.busy = False
            pending_owner.add_quiescent_callback(ready)
            try:
                self._error(exc)
            except RuntimeError:
                pass  # A destroyed observer cannot undo the retained handoff.
        except Exception as exc:
            self._error(exc)
        finally:
            if pending_owner is None or pending_owner.quiescent_event.is_set():
                settle()

    def stop_playback(self, event=None):
        if getattr(self, 'queue_state', None) is not None:
            self.queue_state.observe()
        self._cancel_content_request()
        try:
            self.playback.stop()
            self.refresh_playback()
            self._message(_studio_text(self, 'Studio playback stopped.'), focus=True)
        except Exception as exc:
            self._error(exc)

    def _selected_playback_binding(self, selected):
        bindings = self.playback_device_bindings
        if type(selected) is not int or not 0 <= selected < len(bindings):
            raise ValueError('Choose an available playback output.')
        return bindings[selected]

    def _playback_inventory_focus(self):
        # Only the still-live focus owner in this Studio can authorize delayed
        # focus transfer. This helper is called on the GUI thread only.
        try:
            focus = self.wx.Window.FindFocus()
            window = self.dialog
            if (focus is not None and bool(focus) and not focus.IsBeingDeleted()
                    and self.wx.GetTopLevelParent(focus) is window):
                return focus
        except (AttributeError, RuntimeError, ReferenceError, TypeError):
            pass
        return None

    def _apply_playback_device_inventory(self, *, available, reason, identified, identity_error,
                                         show_message, focus_check=None):
        self.playback_device_bindings = [None, *identified]
        self.playback_device_ids = [None, *[row.index for row in identified]]
        self.playback_device.SetItems([_studio_text(self, 'Windows default output')] +
            [_studio_text(self, 'Output {number}: {name}', number=row.index + 1, name=row.name)
             for row in identified])
        self.playback_device.SetSelection(0)
        if show_message:
            if not available:
                message = reason
            elif identity_error:
                message = _studio_text(self,
                    'Explicit output selection is unavailable. Windows default output remains available. {reason}',
                    reason=identity_error)
            elif not identified:
                message = _studio_text(self,
                    'No playback output with a stable identity is available. Windows default output remains available.')
            else:
                message = _studio_text(self, 'Playback devices refreshed. Select an output before Play.')
            # Evaluate after updating the native choice: callbacks can reenter
            # wx and move focus. Status publication is independent of focus.
            self._message(message, focus=True if focus_check is None else focus_check())

    def _shutdown_playback_inventory(self):
        # Invalidate callbacks before cancelling queued work. A running WinMM call
        # may not be interruptible, but it must never update a closed/reopened dialog.
        self._playback_device_generation = getattr(self, '_playback_device_generation', 0) + 1
        future = getattr(self, '_playback_inventory_future', None)
        if future is not None:
            future.cancel()
        executor = getattr(self, '_playback_inventory_executor', None)
        if executor is not None:
            executor.shutdown(wait=False, cancel_futures=True)

    def reload_playback_devices(self, event=None):
        from ..audio.playback import playback_capabilities
        from ..audio.playback_devices import IS_WINDOWS, output_devices as identified_output_devices
        if getattr(self, 'closed', False) or getattr(self, 'close_pending', False):
            return
        self._playback_device_generation = getattr(self, '_playback_device_generation', 0) + 1
        generation = self._playback_device_generation
        show_message = event is not None
        if IS_WINDOWS:
            focus_ref = None
            if show_message:
                focus = self._playback_inventory_focus()
                if focus is not None:
                    try:
                        focus_ref = weakref.ref(focus)
                    except TypeError:
                        pass
            # Keep Windows default usable immediately; the potentially blocking
            # WinMM inventory runs on a dedicated worker, never in the wx thread.
            self.playback_device_bindings = [None]
            self.playback_device_ids = [None]
            self.playback_device.SetItems([_studio_text(self, 'Windows default output')])
            self.playback_device.SetSelection(0)
            previous = getattr(self, '_playback_inventory_future', None)
            if previous is not None:
                previous.cancel()
            # The completion closure must not keep a closed dialog alive while an
            # uninterruptible native WinMM call remains in flight.
            dialog_ref = weakref.ref(self)
            call_after = self.wx.CallAfter
            try:
                future = self._playback_inventory_executor.submit(identified_output_devices)
            except RuntimeError as exc:
                if not getattr(self, 'closed', False):
                    self._apply_playback_device_inventory(
                        available=True, reason=None, identified=(), identity_error=str(exc),
                        show_message=show_message)
                return
            self._playback_inventory_future = future

            def completed(done):
                try:
                    inventory = tuple(done.result())
                    error = None
                except Exception as exc:
                    inventory, error = (), exc

                def apply():
                    dialog = dialog_ref()
                    if dialog is None:
                        return
                    if (getattr(dialog, 'closed', False) or getattr(dialog, 'close_pending', False)
                            or generation != dialog._playback_device_generation):
                        return
                    window = getattr(dialog, 'dialog', None)
                    try:
                        if window is not None and window.IsBeingDeleted():
                            return
                    except Exception:
                        return
                    if getattr(dialog, '_playback_inventory_future', None) is done:
                        dialog._playback_inventory_future = None
                    if error is None:
                        available = bool(inventory)
                        reason = None if available else 'Windows reports no audio output device.'
                        identified = tuple(row for row in inventory if row.selectable)
                        identity_error = None
                    elif isinstance(error, InterruptedError):
                        return
                    elif isinstance(error, TimeoutError):
                        available, reason, identified, identity_error = True, None, (), str(error)
                    elif isinstance(error, OSError):
                        available, reason, identified, identity_error = False, str(error), (), None
                    elif isinstance(error, (RuntimeError, ValueError)):
                        available, reason, identified, identity_error = True, None, (), str(error)
                    else:
                        available, reason, identified, identity_error = True, None, (), str(error)
                    def focus_current():
                        original = focus_ref() if focus_ref is not None else None
                        return (original is not None
                                and not getattr(dialog, 'closed', False)
                                and not getattr(dialog, 'close_pending', False)
                                and generation == dialog._playback_device_generation
                                and dialog._playback_inventory_focus() is original)

                    dialog._apply_playback_device_inventory(
                        available=available, reason=reason, identified=identified,
                        identity_error=identity_error, show_message=show_message,
                        focus_check=focus_current)

                if dialog_ref() is None:
                    return
                try:
                    call_after(apply)
                except Exception:
                    # The native window may be shutting down; the generation
                    # and closed checks above remain the authority for updates.
                    return

            future.add_done_callback(completed)
            return

        capabilities = playback_capabilities()
        self._apply_playback_device_inventory(
            available=capabilities['available'], reason=capabilities['reason'],
            identified=(), identity_error=None, show_message=show_message)

    def _stop_for_project_change(self):
        self._cancel_content_request()
        try:
            if getattr(self, 'queue_state', None) is not None:
                self.queue_state.save_now()
            self.playback.stop()
            self.refresh_playback()
            return True
        except Exception as exc:
            self._error(exc)
            return False

    def pause_resume(self, event=None):
        try:
            player = self.playback
            native = player.native
            status = player.status()
            if native is None:
                raise ValueError('Pause and resume use the native Windows player.')
            if status.state == 'paused':
                # The same path and output can belong to a newer PCM worker.
                # Bind resume to the original paused session, not its filename.
                player, require_current = self._selected_playback_context()

                def resume():
                    try:
                        require_current()
                        current = player.status()
                        if (current.state == 'paused' and current.path == status.path
                                and current.device_id == status.device_id and player.resume()):
                            self._message(_studio_text(self, 'Playback resume requested.'))
                    except Exception as exc:
                        self._error(exc)

                self._with_quiet_output(resume)
            elif status.state in ('playing', 'starting'):
                self._cancel_content_request()
                if player.pause():
                    self._message(_studio_text(self, 'Playback pause requested.'))
            else:
                raise ValueError('Start playback before pausing or resuming.')
        except Exception as exc:
            self._error(exc)

    def seek_playback(self, event=None):
        try:
            seconds = float(self.seek_seconds.GetValue().strip())
            self._cancel_content_request()
            self.playback.seek(seconds)
            self._message(_studio_text(self, 'Playback position change requested.'))
        except Exception as exc:
            self._error(exc)

    def seek_relative(self, delta):
        try:
            status = self.playback.status()
            if status is None or status.state not in ('playing', 'paused', 'starting'):
                raise ValueError('Start playback before moving through the audio.')
            target = min(status.duration_seconds, max(0, status.position_seconds + delta))
            self._cancel_content_request()
            self.playback.seek(target)
            self.seek_seconds.ChangeValue(str(round(target, 3)))
            self._message(_studio_text(self, 'Playback position change requested.'))
        except Exception as exc:
            self._error(exc)

    def refresh_playback(self, event=None):
        if self.closed:
            return
        try:
            if getattr(self, 'queue_state', None) is not None:
                self.queue_state.observe()
            action = self.playback.poll()
            if action == 'next':
                self._refresh_playback_choices()
            status = self.playback.status()
            if status is None:
                return
            def clock(seconds):
                hours, remainder = divmod(int(seconds), 3600)
                minutes, seconds = divmod(remainder, 60)
                return f'{hours:02}:{minutes:02}:{seconds:02}'
            state = _studio_text(self, status.state.capitalize())
            text = _studio_text(self, '{state}: {position} / {duration}. Output: {device}.',
                                state=state, position=clock(status.position_seconds),
                                duration=clock(status.duration_seconds),
                                device=status.device_name or _studio_text(self, 'Windows default'))
            if status.position_accuracy == 'external_player':
                text = _studio_text(self, '{state}. Duration: {duration}. The local external player does not report its playback position. Output: system default.',
                                    state=state, duration=clock(status.duration_seconds))
            if self.playback.playlist_index is not None:
                text += _studio_text(self, ' Playlist {index} of {total}.', index=self.playback.playlist_index + 1, total=len(self.playback.playlist))
            if self.playback.ab_loop is not None:
                text += _studio_text(self, ' Repeating {start:.2f} to {end:.2f} seconds.', start=self.playback.ab_loop[0], end=self.playback.ab_loop[1])
            remaining = self.playback.sleep_remaining_seconds
            if remaining is not None:
                text += _studio_text(self, ' Sleep in {remaining:.0f} seconds.', remaining=remaining)
            if action == 'sleep':
                text += _studio_text(self, ' Sleep timer stopped playback.')
            error = status.error
            if error:
                text += ' ' + error
        except Exception as exc:
            error = str(exc)
            text = _studio_text(self, 'Playback device error: {error}', error=error)
        if error and self._last_playback_error != error:
            self._last_playback_error = error
            self._message(error)
        if self.playback_status.GetValue() != text:
            self.playback_status.ChangeValue(text)

    def read_playback_status(self, event=None):
        self.refresh_playback()
        self._message(self.playback_status.GetValue(), focus=True)

    def _refresh_playback_choices(self):
        player = self.playback
        playlist = tuple(player.playlist)
        queue = getattr(player, '_queue', None)
        active = player.playlist_index
        labels = [f'{index + 1}. {path.name}' for index, path in enumerate(playlist)]
        previous = getattr(self, '_displayed_playlist_binding', None)
        same = (previous is not None and previous[0] is player
                and previous[1] is queue and previous[2] == playlist
                and previous[3] == active)
        default = active if type(active) is int and 0 <= active < len(playlist) else 0
        selection = self.playlist_choice.GetSelection() if same else default
        # An unrelated playback refresh must not overwrite the user's pending
        # recording choice or rebuild an unchanged native list. A changed queue
        # owner or active recording, however, requires a fresh selection.
        if not same or list(self.playlist_choice.GetItems()) != labels:
            self.playlist_choice.SetItems(labels)
        if playlist:
            selection = selection if 0 <= selection < len(playlist) else default
            if self.playlist_choice.GetSelection() != selection:
                self.playlist_choice.SetSelection(selection)
        self._displayed_playlist_binding = (player, queue, playlist, active)
        segments = self.playback.segments
        path = self.playback.path
        labels = [_studio_text(self, '{seconds:.2f} seconds — {title}', seconds=seconds, title=title)
                  for seconds, title in segments]
        # Distinguish adjacent frames with identical rounded, localized labels.
        counts = Counter(labels)
        labels = [f'{index + 1}. {label}' if counts[label] > 1 else label
                  for index, label in enumerate(labels)]
        previous = getattr(self, '_displayed_segment_binding', None)
        same = previous is not None and previous[0] == path and previous[1] is segments
        selection = self.segment_choice.GetSelection() if same else 0
        # Do not rebuild an unchanged native choice or silently jump to the first
        # chapter when another playback action merely refreshes the controls.
        if not same or list(self.segment_choice.GetItems()) != labels:
            self.segment_choice.SetItems(labels)
        if segments:
            selection = selection if 0 <= selection < len(segments) else 0
            if self.segment_choice.GetSelection() != selection:
                self.segment_choice.SetSelection(selection)
        self._displayed_segment_binding = (path, segments)

    def add_recordings(self, event=None):
        wx = self.wx
        dialog = wx.FileDialog(self.dialog, _studio_text(self, 'Add local WAV recordings to the playlist'),
                               wildcard='PCM WAV (*.wav)|*.wav', style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST | wx.FD_MULTIPLE)
        try:
            if dialog.ShowModal() == wx.ID_OK:
                self.queue_state.append([Path(path) for path in dialog.GetPaths()])
        except Exception as exc:
            self._error(exc)
        finally:
            dialog.Destroy()

    def _playback_action(self, action, *, retained=None, require_current=None):
        invoke = (lambda: self._playback_action_after_progress(action)) if require_current is None else (
            lambda: self._playback_action_after_progress(action, require_current=require_current))
        if retained is None:
            self._with_quiet_output(invoke)
        else:
            self._with_quiet_output(invoke, retained=retained)

    def _playback_action_after_progress(self, action, *, require_current=None):
        try:
            if require_current is not None:
                require_current()
            result = action()
            self._refresh_playback_choices()
            self.read_playback_status()
            if result is False or result is None and action in (self.playback.next_segment, self.playback.previous_segment):
                self._message(_studio_text(self, 'No further recording or segment in that direction.'), focus=True)
        except Exception as exc:
            self._error(exc)

    def clear_playlist(self, event=None):
        self.queue_state.clear(event)

    def _selected_playback_context(self):
        """Bind one explicit choice to its existing queue and playback session."""
        player, controller = self.playback, self.controller
        queue, path, index = player._queue, player.path, player.playlist_index
        segments, device = player.segments, player._device_id
        native, process = player.native, player.process
        result = controller.result
        project = (getattr(controller, 'project_id', None),
                   getattr(controller, 'project_path', None))

        def session():
            if native is None:
                return None
            # Read only the session identity under the PCM lock. Progress
            # callbacks and play/seek acquire this lock themselves.
            with native._lock:
                return native._thread, native._stop_generation

        original_session = session()

        def require_current():
            if (self.closed or self.busy or getattr(self, 'close_pending', False)
                    or self.playback is not player or self.controller is not controller
                    or controller.result is not result
                    or (getattr(controller, 'project_id', None),
                        getattr(controller, 'project_path', None)) != project
                    or player._queue is not queue or player.path != path
                    or player.playlist_index != index or player.segments is not segments
                    or player._device_id != device or player.native is not native
                    or player.process is not process or session() != original_session):
                raise ValueError('Playback changed while this command was waiting. Choose the command again.')

        return player, require_current

    def play_selected(self, event=None):
        try:
            player, require_current = self._selected_playback_context()
            index = self.playlist_choice.GetSelection()
            if type(index) is not int or not 0 <= index < len(player._queue):
                raise ValueError('Choose a recording in the current playlist.')
            devices = self.playback_device_ids
            inventory = tuple(devices)
            bindings = self.playback_device_bindings
            binding_inventory = tuple(bindings)
            selected = self.playback_device.GetSelection()
            device = self._selected_playback_binding(selected)

            def play():
                require_current()
                if (self.playback_device_ids is not devices or tuple(devices) != inventory
                        or self.playback_device_bindings is not bindings
                        or tuple(bindings) != binding_inventory):
                    raise ValueError('Playback changed while this command was waiting. Choose the command again.')
                return player.play_index(index, device_id=device)

            # Keep the exact selected PCM source read-only on Windows while
            # progress audio releases its device. Metadata alone may miss a
            # same-size write with a deferred filesystem timestamp.
            retained = player.retain_playlist_recording(index)
            self._playback_action(play, retained=retained)
        except Exception as exc:
            self._cancel_content_request()
            self._error(exc)

    def _relative_playback_action(self, method):
        # A deferred bound command may follow cursor progress within the
        # same session, but must never affect a replacement queue or recording.
        try:
            player, require_current = self._selected_playback_context()
            self._playback_action(getattr(player, method), require_current=require_current)
        except Exception as exc:
            self._cancel_content_request()
            self._error(exc)

    def previous_recording(self, event=None):
        self._relative_playback_action('previous_track')

    def next_recording(self, event=None):
        self._relative_playback_action('next_track')

    def apply_loop(self, event=None):
        try:
            player, require_current = self._selected_playback_context()
            start, end = float(self.loop_start.GetValue()), float(self.loop_end.GetValue())
            self._playback_action(lambda: player.set_ab_loop(start, end), require_current=require_current)
        except Exception as exc:
            self._cancel_content_request()
            self._error(exc)

    def clear_loop(self, event=None):
        self._relative_playback_action('clear_ab_loop')

    def apply_sleep(self, event=None):
        try:
            player, require_current = self._selected_playback_context()
            minutes = float(self.sleep_minutes.GetValue())
            seconds = None if minutes == 0 else minutes * 60
            self._playback_action(lambda: player.set_sleep_timer(seconds), require_current=require_current)
        except Exception as exc:
            self._cancel_content_request()
            self._error(exc)

    def selected_segment(self, event=None):
        try:
            player, require_current = self._selected_playback_context()
            index = self.segment_choice.GetSelection()
            if type(index) is not int or not 0 <= index < len(player.segments):
                raise ValueError('Choose an available segment.')

            def seek():
                require_current()
                return player.seek_segment(index)

            self._playback_action(seek)
        except Exception as exc:
            self._cancel_content_request()
            self._error(exc)

    def previous_segment(self, event=None):
        self._relative_playback_action('previous_segment')

    def next_segment(self, event=None):
        self._relative_playback_action('next_segment')

    def close(self, event=None):
        if self.closed:
            return
        coordinator = getattr(self, '_save_coordinator', None)
        if coordinator is not None and coordinator.busy:
            from .save_all import defer_close
            if defer_close(self, coordinator, close=self.close,
                           report=lambda message: self._message(message, focus=True),
                           alive=lambda: not self.closed, post=self.wx.CallAfter, event=event):
                return
        if self.busy:
            self.close_pending = True
            self.cancel()
            if event is not None and hasattr(event, 'CanVeto') and event.CanVeto():
                event.Veto()
            return
        if not self._unsaved():
            if event is not None and hasattr(event, 'CanVeto') and event.CanVeto():
                event.Veto()
            return
        self._cancel_content_request()
        try:
            if getattr(self, 'queue_state', None) is not None:
                self.queue_state.save_now(closing=True)
            self.playback.close()
        except Exception as exc:
            self._error(exc)
            if event is not None and hasattr(event, 'CanVeto') and event.CanVeto():
                event.Veto()
            return
        self.closed = True
        self._shutdown_playback_inventory()
        getattr(self, '_progress_unregister_player', lambda: None)()
        getattr(self, '_save_unregister', lambda: None)()
        if getattr(self, 'queue_state', None) is not None:
            self.queue_state.unregister()
        self.cancelled.set()
        self.timer.Stop()
        self.playback_timer.Stop()
        self.executor.shutdown(wait=False, cancel_futures=True)
        if self.dialog.IsModal():
            self.dialog.EndModal(self.wx.ID_CANCEL)
        else:
            self.dialog.Hide()

    def show(self):
        try:
            self.reload_voices()
            self.script.SetFocus()
            self.dialog.ShowModal()
        finally:
            self.closed = True
            self._shutdown_playback_inventory()
            self._cancel_content_request()
            getattr(self, '_progress_unregister_player', lambda: None)()
            getattr(self, '_save_unregister', lambda: None)()
            if getattr(self, 'queue_state', None) is not None:
                self.queue_state.unregister()
            self.cancelled.set()
            self.timer.Stop()
            self.playback_timer.Stop()
            try:
                self.playback.close()
            finally:
                self.executor.shutdown(wait=False, cancel_futures=True)
                self.dialog.Destroy()


_STUDIO_ENTRY_UK = {
    'Wait for the library operation or cancel it before opening Audio Studio.':
        'Дочекайтеся завершення операції бібліотеки або скасуйте її, перш ніж відкривати аудіостудію.',
    'Audio Studio could not open: {error}': 'Не вдалося відкрити аудіостудію: {error}',
    'Wait for the library operation or cancel it first.':
        'Спочатку дочекайтеся завершення операції бібліотеки або скасуйте її.',
    'Select a book in Books and Collections first.':
        'Спочатку виберіть книжку в розділі «Книжки й колекції».',
    'Narration import cancelled.': 'Імпорт тексту для озвучення скасовано.',
    'Search cancelled or timed out.': 'Пошук скасовано або час очікування вичерпано.',
    'missing or ambiguous retained asset':
        'збережений ресурс відсутній або його неможливо однозначно визначити',
    'Narration import discarded because the selected source changed or was cancelled.':
        'Імпорт тексту для озвучення відхилено, оскільки вибране джерело змінилося або операцію скасовано.',
    'Narration source was not opened: {error}': 'Джерело для озвучення не відкрито: {error}',
}


class AudioStudioActions:
    def __init__(self, frame, *, studio_factory=AudioStudioDialog):
        self.frame, self.studio_factory = frame, studio_factory

    def open(self, event=None):
        from .studio_dialog_language import dialog_translator
        frame = self.frame
        tr = dialog_translator(frame, _STUDIO_ENTRY_UK)
        if getattr(frame, '_closing', False):
            return
        if getattr(frame, 'working', False) or getattr(frame, 'busy', False):
            frame.report(tr('Wait for the library operation or cancel it before opening Audio Studio.'))
            return
        try:
            controller = StudioController(private_root=frame.library.root)
            self.studio_factory(frame, controller).show()
        except Exception as exc:
            frame.report(tr('Audio Studio could not open: {error}', error=tr(str(exc))))

    def open_plan(self, plan, *, studio_defaults=None):
        frame = self.frame
        if getattr(frame, '_closing', False) or getattr(frame, 'working', False) or getattr(frame, 'busy', False):
            raise ValueError('Wait for the library operation before opening this plan in Audio Studio.')
        controller = StudioController.from_production_plan(frame.library.root, plan,
                                                           studio_defaults=studio_defaults)
        self.studio_factory(frame, controller).show()

    def from_selected_book(self, event=None):
        from ..reader.reading_desk import ReadingDesk
        from .studio_dialog_language import dialog_translator
        frame = self.frame
        tr = dialog_translator(frame, _STUDIO_ENTRY_UK)
        def failed(exc):
            frame.report(tr('Narration source was not opened: {error}', error=tr(str(exc))))
        try:
            if getattr(frame, '_closing', False) or frame.working or getattr(frame, 'busy', False):
                raise ValueError('Wait for the library operation or cancel it first.')
            workspace = frame._workspace()
            library = frame.library
            panel = frame.book.GetPage(1) if frame.book is not None else None
            if panel is None or panel.workspace != workspace or not panel.ready:
                raise ValueError('Select a book in Books and Collections first.')
            selection = panel._selection()
            edition = selection[2]
            if edition is None:
                raise ValueError('Select a book in Books and Collections first.')

            def current():
                return (not getattr(frame, '_closing', False) and frame.library is library
                        and frame.active is not None and frame.active[0] == workspace
                        and frame.book is not None and frame.book.GetPage(1) is panel
                        and panel._selection() == selection)

            def read():
                desk = ReadingDesk(library, workspace, edition, cancelled=frame.cancel_event.is_set)
                texts, references, offset = [], [], 0
                for ordinal in range(1, len(desk.pages) + 1):
                    if frame.cancel_event.is_set():
                        raise InterruptedError('Narration import cancelled.')
                    page = desk.page(ordinal)
                    references.append({'location': asdict(page.location), 'source_start': offset,
                                       'source_end': offset + len(page.raw_text), 'verified': page.verified})
                    texts.append(page.raw_text)
                    offset += len(page.raw_text) + 1
                text = '\f'.join(texts)
                controller = StudioController(private_root=library.root)
                controller.new(text, title=desk.title,
                    source_id=f'library:{workspace}:edition:{edition}:revision:{desk.revision}',
                    source_reference={'kind': 'library-source-reading-copy', 'workspace': workspace,
                                      'edition': edition, 'revision': desk.revision, 'pages': references,
                                      'separator': 'form-feed between exact source pages or text segments'})
                return controller

            def show(controller):
                if not current() or frame.cancel_event.is_set():
                    frame.report(tr('Narration import discarded because the selected source changed or was cancelled.'))
                    return
                self.studio_factory(frame, controller).show()
            frame.run_job('Preparing a separate narration copy of the selected source', read, show, failed=failed)
        except Exception as exc:
            failed(exc)


def install_audio_studio_actions(frame):
    import wx
    actions = AudioStudioActions(frame)
    menu = wx.Menu()
    for label, handler in (('Open Audio Studio...\tCtrl+Alt+A', actions.open),
                           ('Prepare selected book for narration...', actions.from_selected_book)):
        item = menu.Append(wx.ID_ANY, label)
        frame.Bind(wx.EVT_MENU, handler, item)
    frame.menu_bar.Append(menu, 'A&udio')
    frame.audio_studio_actions = actions
    return actions
