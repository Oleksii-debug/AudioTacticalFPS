"""The assistant's narrow adapter to the application's one audio renderer."""
from contextlib import contextmanager
from dataclasses import replace
import errno
from hashlib import sha256
import os
from pathlib import Path
import re

from ..audio.engines import _cancelled, _invoke
from ..audio.jobs import (_close_stage_resource, _open_payload_file, check_cancelled,
                          file_identity, regular_file, sha256_file)
from ..audio.models import Line, ProductionPlan, speech_language
from ..audio.production import parse_script, plan_narration, render_project
from ..audio.runtime import resolve_ffmpeg
from ..native_file_metadata import path_change_time, stream_change_time
from .models import local_path


_SAPI_DEFAULTS = frozenset(('sapi5:default', 'sapi5-32:default'))


def _review_voice(inventory, identity):
    matches = [voice for voice in inventory if voice.id == identity]
    if not matches and identity in _SAPI_DEFAULTS:
        # Preserve the historical alias for editable plans only. Direct
        # production requires the selected concrete voice identity.
        return None
    if len(matches) != 1 or getattr(matches[0], 'available', True) is not True:
        raise ValueError('Choose a currently available, unambiguous local voice: ' + identity)
    return matches[0]


def _synthesis_voice_ids(plan):
    used = plan.synthesis_roles
    return tuple(dict.fromkeys(role.voice for role in plan.roles if role.name in used))


def _require_bound_text_language(arguments, cancelled, *, cancel_check=_cancelled):
    # Review freezes the parser language of an explicitly selected text voice.
    # Typed projects already carry their own defaults and per-line languages.
    cancel_check(cancelled)
    if ('text' in arguments and arguments.get('voice_ids')
            and not isinstance(arguments.get('language'), str)):
        raise ValueError('Review the audio plan and select its explicit language before execution.')
    cancel_check(cancelled)


def _require_concrete_render_voices(plan, cancelled, *, allow_unselected=False, cancel_check=_cancelled):
    # The OS default may change between review and execution. Both SAPI
    # adapters resolve their own mutable default aliases at synthesis time.
    # Require explicit selection for direct production, without restricting
    # editable plans, unused roles, or voice-free scenes.
    cancel_check(cancelled)
    if plan.synthesis_roles:
        for identity in _synthesis_voice_ids(plan):
            cancel_check(cancelled)
            if allow_unselected and identity == 'sapi5:default':
                continue  # The initial UI draft still needs its voice picker.
            if identity in _SAPI_DEFAULTS:
                raise ValueError('Choose a concrete local voice before production, not the system default: ' + identity)
    cancel_check(cancelled)


def _synthesis_lines(plan, cancelled):
    _cancelled(cancelled)
    roles = {role.name: role for role in plan.roles}
    for scene in plan.scenes:
        for event in scene.events:
            _cancelled(cancelled)
            if isinstance(event, Line) and event.selected_take is None:
                role = roles[event.role]
                yield role.voice, event.language or role.language
    _cancelled(cancelled)


def _primary_language(value):
    return value.lower().replace('_', '-').split('-', 1)[0]


def _review_synthesis_languages(plan, selected, cancelled):
    # Match the renderer's effective line language, not an unused role default.
    # This is catalogue admission, not a guarantee of inference or dialect quality.
    supported = {}
    for identity, voice in selected.items():
        _cancelled(cancelled)
        if voice is None:  # Legacy SAPI default is resolved by its engine.
            continue
        languages = getattr(voice, 'languages', None)
        if not isinstance(languages, (tuple, list)) or not languages:
            raise ValueError('The selected local voice does not advertise a valid language inventory: ' + identity)
        codes = set()
        for value in languages:
            _cancelled(cancelled)
            try:
                speech_language(value)
            except ValueError as exc:
                raise ValueError('The selected local voice does not advertise a valid language inventory: ' + identity) from exc
            codes.add(_primary_language(value))
        supported[identity] = codes
    for identity, language in _synthesis_lines(plan, cancelled):
        if identity in supported and _primary_language(language) not in supported[identity]:
            raise ValueError('The selected local voice does not advertise this language: '
                             + identity + ' / ' + language)


def _review_synthesis_controls(plan, selected, cancelled):
    # Native role settings are passed unchanged to engine.synthesize(). Delivery
    # and effects are separate DSP operations and must not require engine controls.
    used = plan.synthesis_roles
    for role in plan.roles:
        _cancelled(cancelled)
        if role.name not in used:
            continue
        voice = selected.get(role.voice)
        if voice is None or not hasattr(voice, 'controls'):
            continue  # Historical SAPI alias or legacy custom catalogue.
        controls = voice.controls
        if (not isinstance(controls, (tuple, list))
                or any(not isinstance(value, str) or not value for value in controls)):
            raise ValueError('The selected local voice does not advertise a valid native control inventory: '
                             + role.voice)
        for control, default in (('rate', 0), ('pitch', 0), ('volume', 1)):
            if getattr(role, control) != default and control not in controls:
                raise ValueError('The selected local voice does not advertise this native control: '
                                 + role.voice + ' / ' + control)
    _cancelled(cancelled)


def _voice_inventory(rows, cancelled):
    inventory = []
    for row in rows:
        _cancelled(cancelled)
        inventory.append(row)
    _cancelled(cancelled)
    return tuple(inventory)


def _require_studio_assets(plan, cancelled):
    # A new assistant job has no staged project assets or asset-import tool.
    # Asset filenames are not authority to find/copy files elsewhere.
    for scene in plan.scenes:
        for event in (*scene.events, *scene.clips):
            _cancelled(cancelled)
            if (getattr(event, 'asset', None) is not None
                    or getattr(event, 'selected_take', None) is not None):
                raise ValueError('Open an editable audio.plan in Audio Studio and import its local assets before rendering.')


def _refresh_render_voices(plan, registry, cancelled):
    from ..audio.engines import VoiceRegistry
    _cancelled(cancelled)
    if not isinstance(registry, VoiceRegistry):
        return  # Keep older/custom adapters compatible.
    identities = _synthesis_voice_ids(plan)
    if not identities:
        return  # Do not enumerate speech for voice-free rendering.
    inventory = _voice_inventory(registry.voices(refresh=True, cancelled=cancelled), cancelled)
    selected = {}
    for voice in identities:
        _cancelled(cancelled)
        selected[voice] = _review_voice(inventory, voice)
    _review_synthesis_languages(plan, selected, cancelled)
    _review_synthesis_controls(plan, selected, cancelled)


@contextmanager
def _renderer_artifact_authority(path):
    """Keep the Windows writer-excluding handle through budget admission."""
    from ..audio.paths import filename_component

    filename_component(path.name)
    native_before = path_change_time(path)
    try:
        with _close_stage_resource(_open_payload_file(path), label='Renderer artifact reader') as authority:
            if stream_change_time(authority) != native_before:
                raise RuntimeError('A renderer artifact changed before admission.')
            info = regular_file(path)
            identity = file_identity(info)
            if file_identity(os.fstat(authority.fileno())) != identity:
                raise RuntimeError('A renderer artifact changed while its budget was checked.')
            yield info, identity, native_before
    except PermissionError as error:
        # Windows can refuse an attempted in-place write or rename even when
        # ChangeTime coincides. Report a verification failure, never accept.
        winerror = getattr(error, 'winerror', None)
        if os.name == 'nt' and (winerror in (5, 32, 33) or
                (winerror is None and error.errno == errno.EACCES)):
            raise RuntimeError('A renderer artifact changed or conflicts with verification.') from error
        raise


def _completed_renderer_marker(result, project, output, plan, cancelled):
    """Bind the default renderer's published completion marker to its return value.

    The marker is written after the payload inventory and is deliberately not a
    user export. A final progress callback can still change it before this
    adapter receives the result. Reuse the renderer's public-result projection.
    """
    from ..audio.jobs import decode_json_bytes, read_json_bytes, verified_reader
    from ..audio.models import digest
    from ..audio.production import _public_result
    from .models import canonical

    check_cancelled(cancelled)
    run_key = result.get('run_key')
    if (not isinstance(run_key, str) or re.fullmatch('[0-9a-f]{64}', run_key) is None
            or output != project / 'renders' / run_key / ('master.' + plan.output_format)):
        raise ValueError('The completed audio result has an inconsistent render directory.')
    marker = output.parent / 'complete.json'
    if result.get('manifest') != str(marker):
        raise ValueError('The completed audio result has an inconsistent completion marker.')
    with _renderer_artifact_authority(marker) as (_, identity, native_before):
        check_cancelled(cancelled)
        with verified_reader(marker, expected_identity=identity, expected_change_time=native_before):
            raw = read_json_bytes(marker, limit=16 * 1024 ** 2)
            published = decode_json_bytes(raw)
            if (type(published) is not dict
                    or type(published.get('schema_version')) is not int
                    or published['schema_version'] != 1
                    or published.get('status') != 'complete'
                    or published.get('run_key') != run_key
                    # The shared renderer always binds the exact plan hash, even
                    # when it reopens a legacy receipt. Source/mode may be absent
                    # in those older receipts, but must agree if present.
                    or published.get('plan_sha256') != digest(plan.to_dict())
                    or ('source_sha256' in published and published['source_sha256'] != plan.source_sha256)
                    or ('input_kind' in published and published['input_kind'] != plan.input_kind)
                    or published.get('output_name') != output.name
                    or not isinstance(published.get('stem_names'), list)
                    or any(not isinstance(name, str) for name in published['stem_names'])
                    or canonical(_public_result(published, output.parent)) != canonical(result)):
                raise ValueError('The published audio completion marker does not match the renderer result.')
            check_cancelled(cancelled)
    return marker, (identity, native_before, sha256(raw).hexdigest())


class LocalProduction:
    def __init__(self, private_root, *, registry=None, ffmpeg=None, renderer=None,
                 cancelled=lambda: False):
        self.private_root = local_path(private_root)
        self.registry = registry
        self.ffmpeg = Path(ffmpeg) if ffmpeg else None
        self.renderer = render_project if renderer is None else renderer
        self._default_renderer = renderer is None or renderer is render_project
        self.cancelled = cancelled

    def _registry(self, *, binary=None):
        if self.registry is None:
            from ..runtime_settings import configured_voice_registry
            # Configured registrations can change while the Assistant remains open.
            # Keep one registry for each dispatch, not a stale application snapshot.
            return configured_voice_registry(self.private_root, ffmpeg=(resolve_ffmpeg(self.ffmpeg)
                                                                         if binary is None else binary))
        return self.registry

    def voices(self, *, cancelled=None):
        cancelled = self.cancelled if cancelled is None else cancelled
        _cancelled(cancelled)
        registry = self._registry()
        _cancelled(cancelled)
        from ..audio.engines import VoiceRegistry
        if isinstance(registry, VoiceRegistry):
            voices = registry.voices(refresh=True, cancelled=cancelled)
        else:
            voices = _invoke(registry.voices, cancelled=cancelled)
        _cancelled(cancelled)
        return voices

    def plan(self, arguments, *, max_bytes, cancelled=None):
        plan, _ = self.plan_for_studio(arguments, max_bytes=max_bytes, cancelled=cancelled)
        return plan

    def plan_for_studio(self, arguments, *, max_bytes, cancelled=None):
        """Return the ordinary plan and exact parser defaults when they are known."""
        defaults = None
        cancelled = self.cancelled if cancelled is None else cancelled
        _cancelled(cancelled)
        if type(max_bytes) is not int or max_bytes < 1024 ** 2:
            raise ValueError('Audio production needs an explicit disk budget of at least one MiB.')
        if 'script' in arguments:
            if 'input_kind' in arguments or 'voice_ids' in arguments or 'language' in arguments:
                raise ValueError('A structured production project already specifies its voices and input mode.')
            plan = ProductionPlan.from_dict(arguments['script'])
        else:
            voices = arguments.get('voice_ids', ('sapi5:default',))
            if len(voices) != 1:
                raise ValueError('Plain narration has one default voice; use an explicit structured project for multiple roles.')
            voice = voices[0]
            language = arguments.get('language')
            if language is None:
                # An unselected draft has no catalogue authority. Its parser
                # default must not change with a mutable system-voice alias.
                selected = (next((item for item in self.voices(cancelled=cancelled) if item.id == voice), None)
                            if arguments.get('voice_ids') else None)
                language = selected.languages[0] if selected and selected.languages else 'en'
            defaults = dict(voice=voice, language=language)
            kind = arguments.get('input_kind', 'narration')
            if kind not in ('narration', 'script'):
                raise ValueError('Choose literal narration or an explicit structured script.')
            parser = plan_narration if kind == 'narration' else parse_script
            _cancelled(cancelled)
            plan = parser(arguments['text'], title=arguments.get('title', 'Assistant narration'),
                          voice=voice, language=language)
        _cancelled(cancelled)
        # The reviewed scope is a ceiling, not permission to enlarge the
        # project budget selected by the parser or the typed plan. Text and
        # structured inputs must preserve the same resource contract.
        overrides = {'disk_budget_bytes': min(plan.disk_budget_bytes, max_bytes)}
        if 'format' in arguments:
            overrides['output_format'] = arguments['format']
        if 'stems' in arguments:
            overrides['export_stems'] = arguments['stems']
        if 'title' in arguments:
            overrides['title'] = arguments['title']
        plan = replace(plan, **overrides)
        # The renderer uses this same language-code contract for synthesis.
        # A detached editable plan may use an uninstalled voice, not invalid syntax.
        for _, language in _synthesis_lines(plan, cancelled):
            speech_language(language)
        _cancelled(cancelled)
        return plan, defaults

    def editable_plan(self, arguments, *, max_bytes, cancelled=None):
        """Admit only results the existing Studio can open without losing edits."""
        from ..audio.studio_document import reconstruct_studio_settings
        cancelled = self.cancelled if cancelled is None else cancelled
        plan, defaults = self.plan_for_studio(arguments, max_bytes=max_bytes, cancelled=cancelled)
        reconstruct_studio_settings(plan, studio_defaults=defaults, cancelled=cancelled)
        _cancelled(cancelled)
        return plan, defaults

    def _review_music_profiles(self, plan, cancelled):
        # Only the shared renderer uses this application's saved profile store.
        # A detached editable plan and explicitly injected renderer retain their
        # existing authority boundaries. Do not initialize music for other plans.
        if not self._default_renderer:
            return
        store = None
        seen = set()
        for scene in plan.scenes:
            _cancelled(cancelled)
            cue = getattr(scene, 'music', None)
            if cue is None or cue.model_manifest is None:
                continue
            key = (cue.model_manifest, cue.engine)
            if key in seen:
                continue
            if store is None:
                from ..runtime_settings import EngineProfileStore
                store = EngineProfileStore(self.private_root)
            _cancelled(cancelled)
            store.music_manifest(*key, cancelled=cancelled)
            _cancelled(cancelled)
            seen.add(key)
        _cancelled(cancelled)

    def review_audio_choices(self, arguments, *, max_bytes, render, cancelled=None):
        """Freeze a chosen text default before review; never synthesize here."""
        cancelled = self.cancelled if cancelled is None else cancelled
        _cancelled(cancelled)
        args = arguments
        inventory = None
        if 'script' not in args and args.get('voice_ids') and 'language' not in args:
            # The existing text parser takes exactly one default. Do not silently
            # choose a different language from a changed catalogue after approval.
            if len(args['voice_ids']) != 1:
                raise ValueError('Choose exactly one default voice before review.')
            voice = args['voice_ids'][0]
            inventory = _voice_inventory(self.voices(cancelled=cancelled), cancelled)
            selected = _review_voice(inventory, voice)
            if selected is None:  # Historical alias remains only for editable drafts.
                language = 'en'
            else:
                languages = selected.languages
                if not isinstance(languages, (tuple, list)) or not languages:
                    raise ValueError('Select an explicit language for the reviewed voice.')
                language = languages[0]
            args = {**args, 'language': language}
        _cancelled(cancelled)
        # A detached editable plan may intentionally contain not-yet-installed
        # voices. A direct production with explicit choices must not pretend
        # those voices are present. Validate only roles that actually synthesize.
        if render:
            plan = self.plan(args, max_bytes=max_bytes, cancelled=cancelled)
            _require_studio_assets(plan, cancelled)
            # Initial text previews without a voice selection remain inert so
            # the existing UI picker can bind the voice and review again.
            unselected = 'script' not in args and not args.get('voice_ids')
            _require_concrete_render_voices(plan, cancelled, allow_unselected=unselected)
            self._review_music_profiles(plan, cancelled)
            identities = tuple(voice for voice in _synthesis_voice_ids(plan)
                               if not (unselected and voice == 'sapi5:default'))
            if identities:
                if inventory is None:
                    inventory = _voice_inventory(self.voices(cancelled=cancelled), cancelled)
                selected = {}
                for voice in identities:
                    _cancelled(cancelled)
                    selected[voice] = _review_voice(inventory, voice)
                _review_synthesis_languages(plan, selected, cancelled)
                _review_synthesis_controls(plan, selected, cancelled)
        _cancelled(cancelled)
        return args

    def require_plan_authority(self, arguments, *, cancelled):
        """Do not re-infer an explicitly selected voice's language after review."""
        _require_bound_text_language(arguments, cancelled)

    def require_render_authority(self, arguments, *, max_bytes, cancelled):
        """Reject unresolved language, system aliases and unstaged assets before queueing."""
        self.require_plan_authority(arguments, cancelled=cancelled)
        plan = self.plan(arguments, max_bytes=max_bytes, cancelled=cancelled)
        _require_studio_assets(plan, cancelled)
        _require_concrete_render_voices(plan, cancelled)
        self._review_music_profiles(plan, cancelled)
        # Submission is an independent authority boundary: a reviewed voice
        # may disappear or lose a language/control before the job is saved.
        # Use the same fresh registry admission as dispatch, without invoking
        # the renderer or discovering speech for voice-free projects.
        if plan.synthesis_roles:
            _cancelled(cancelled)
            registry = self._registry()
            _refresh_render_voices(plan, registry, cancelled)
        _cancelled(cancelled)
        return plan

    def __call__(self, arguments, output_directory, cancelled, progress, *, content_cancelled=None):
        from ..audio.media_conversion import _cancellation_queries
        cancelled, content_cancelled = _cancellation_queries(cancelled, content_cancelled)
        check_cancelled(cancelled)
        identity = arguments.get('operation_id')
        if not isinstance(identity, str) or re.fullmatch('[0-9a-f]{32}', identity) is None:
            raise ValueError('Audio production requires the executor-assigned operation identity.')
        budget = arguments.get('_artifact_budget_bytes')
        # A persisted pre-fix job is not permission to guess a new language.
        _require_bound_text_language(arguments, cancelled, cancel_check=check_cancelled)
        plan = self.plan(arguments, max_bytes=budget, cancelled=cancelled)
        check_cancelled(cancelled)
        # Dispatch also covers explicitly submitted or older persisted plans.
        # Only the manual Studio can stage and review external project assets.
        _require_studio_assets(plan, cancelled)
        _require_concrete_render_voices(plan, cancelled, cancel_check=check_cancelled)
        check_cancelled(cancelled)
        root = local_path(output_directory)
        check_cancelled(cancelled)
        project = local_path(root / ('audio-' + identity), must_exist=False)
        check_cancelled(cancelled)
        if project.is_relative_to(self.private_root) or self.private_root.is_relative_to(project):
            raise PermissionError('Choose an audio destination outside the private library.')
        check_cancelled(cancelled)
        binary = resolve_ffmpeg(self.ffmpeg)
        check_cancelled(cancelled)
        if binary is None:
            raise ValueError('Install or configure the reviewed local FFmpeg runtime before production.')
        options = {}
        if self.renderer is render_project:
            options['content_cancelled'] = content_cancelled
        if self._default_renderer:
            from ..operations import ResourceBroker
            from ..runtime_settings import EngineProfileStore
            def music_profile(reference, engine, *, cancelled):
                return EngineProfileStore(self.private_root).music_manifest(
                    reference, engine, cancelled=cancelled)
            options['music_manifest_resolver'] = music_profile
            check_cancelled(cancelled)
            options['broker'] = ResourceBroker.for_app(self.private_root, cancelled=cancelled)
            options['operation_id'] = 'assistant:' + identity
        check_cancelled(cancelled)
        # A retained-take, clip or pause-only project needs no speech runtime.
        engine = self._registry(binary=binary) if plan.synthesis_roles else None
        check_cancelled(cancelled)
        _refresh_render_voices(plan, engine, cancelled)
        result = self.renderer(plan, project, engine=engine, ffmpeg=binary,
                               cancelled=cancelled, on_status=progress, **options)
        check_cancelled(cancelled)
        if not isinstance(result, dict) or result.get('status') != 'complete':
            raise RuntimeError('The audio renderer did not complete its verified output.')
        output = local_path(result['output'])
        check_cancelled(cancelled)
        if not output.is_relative_to(project):
            raise PermissionError('The audio renderer returned a file outside its operation directory.')
        records = result.get('files')
        if not isinstance(records, list) or not records:
            raise ValueError('The audio renderer returned no artifact inventory.')
        artifacts, seen, identities, total = [], set(), {}, 0
        renderer_receipts = []
        for record in records:
            check_cancelled(cancelled)
            name = record.get('name') if isinstance(record, dict) else None
            if not isinstance(name, str) or Path(name).name != name or '/' in name or '\\' in name:
                raise ValueError('The audio renderer returned an invalid artifact name.')
            path = local_path(output.parent / name)
            check_cancelled(cancelled)
            if path in seen:
                raise ValueError('The audio renderer repeated an artifact path.')
            seen.add(path)
            with _renderer_artifact_authority(path) as (info, verified_identity, native_before):
                check_cancelled(cancelled)
                size = info.st_size
                total += size
                if total > budget:
                    raise ValueError('Rendered artifacts exceed the approved byte budget.')
                if (type(record.get('size')) is not int or size != record['size']
                        or sha256_file(path, cancelled=cancelled, expected_identity=verified_identity,
                                       expected_change_time=native_before) != record.get('sha256')):
                    raise ValueError('A completed audio artifact failed its renderer checksum.')
            identities[path] = (verified_identity, native_before, record['sha256'])
            artifacts.append(str(path))
            renderer_receipts.append({'path': str(path), 'size': size, 'sha256': record['sha256']})
        check_cancelled(cancelled)
        if output not in seen:
            raise ValueError('The audio inventory omits the selected master.')
        # Only the actual shared renderer owns this publication format.
        # An injected adapter can use the default broker without adopting it.
        if self.renderer is render_project:
            marker, marker_identity = _completed_renderer_marker(result, project, output, plan, cancelled)
            if marker in seen:
                raise ValueError('The completion marker cannot be a renderer payload.')
            identities[marker] = marker_identity
        # Boundary recheck, not an atomic multi-file snapshot.
        for path, (verified_identity, native_before, _) in identities.items():
            check_cancelled(cancelled)
            if (file_identity(regular_file(path)) != verified_identity
                    or path_change_time(path) != native_before):
                raise RuntimeError('A verified renderer artifact changed before acceptance.')
        check_cancelled(cancelled)
        # Earlier observers can change previously read bytes with identical
        # timestamps. Rehash every admitted payload and the exact marker bytes
        # after the final arbitrary callback; use only the pure Stop query.
        for path, (verified_identity, native_before, checksum) in identities.items():
            check_cancelled(content_cancelled)
            if (file_identity(regular_file(path)) != verified_identity
                    or path_change_time(path) != native_before
                    or sha256_file(path, cancelled=content_cancelled,
                                   expected_identity=verified_identity,
                                   expected_change_time=native_before) != checksum):
                raise RuntimeError('A verified renderer artifact changed before acceptance.')
        check_cancelled(content_cancelled)
        return {'artifacts': artifacts, 'output': str(output), 'operation_id': identity,
                '_renderer_receipts': renderer_receipts,
                'source_sha256': plan.source_sha256, 'input_kind': plan.input_kind,
                'duration_seconds': result.get('duration_seconds'), 'run_key': result.get('run_key')}
