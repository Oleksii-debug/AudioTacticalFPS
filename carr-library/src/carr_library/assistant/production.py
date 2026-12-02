"""The assistant's narrow adapter to the application's one audio renderer."""
from dataclasses import replace
from pathlib import Path
import re

from ..audio.engines import _cancelled, _invoke
from ..audio.jobs import regular_file, sha256_file
from ..audio.models import ProductionPlan
from ..audio.production import parse_script, plan_narration, render_project
from ..audio.runtime import resolve_ffmpeg
from .models import local_path


def _review_voice(inventory, identity):
    matches = [voice for voice in inventory if voice.id == identity]
    if not matches and identity == 'sapi5:default':
        # This historical alias is not listed as a concrete SAPI voice. The
        # existing engine resolves it and fails if no default is available.
        return None
    if len(matches) != 1 or not getattr(matches[0], 'available', True):
        raise ValueError('Choose a currently available, unambiguous local voice: ' + identity)
    return matches[0]


def _synthesis_voice_ids(plan):
    used = plan.synthesis_roles
    return tuple(dict.fromkeys(role.voice for role in plan.roles if role.name in used))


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
    for voice in identities:
        _cancelled(cancelled)
        _review_voice(inventory, voice)
    _cancelled(cancelled)


class LocalProduction:
    def __init__(self, private_root, *, registry=None, ffmpeg=None, renderer=None,
                 cancelled=lambda: False):
        self.private_root = local_path(private_root)
        self.registry = registry
        self.ffmpeg = Path(ffmpeg) if ffmpeg else None
        self.renderer = render_project if renderer is None else renderer
        self._default_renderer = renderer is None or renderer is render_project
        self.cancelled = cancelled

    def _registry(self):
        if self.registry is None:
            from ..runtime_settings import configured_voice_registry
            self.registry = configured_voice_registry(self.private_root, ffmpeg=resolve_ffmpeg(self.ffmpeg))
        return self.registry

    def voices(self, *, cancelled=None):
        return _invoke(self._registry().voices, cancelled=self.cancelled if cancelled is None else cancelled)

    def plan(self, arguments, *, max_bytes, cancelled=None):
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
                selected = next((item for item in self.voices(cancelled=cancelled) if item.id == voice), None)
                language = selected.languages[0] if selected and selected.languages else 'en'
            kind = arguments.get('input_kind', 'narration')
            if kind not in ('narration', 'script'):
                raise ValueError('Choose literal narration or an explicit structured script.')
            parser = plan_narration if kind == 'narration' else parse_script
            plan = parser(arguments['text'], title=arguments.get('title', 'Assistant narration'),
                          voice=voice, language=language)
        overrides = {'disk_budget_bytes': min(plan.disk_budget_bytes, max_bytes)
                     if 'script' in arguments else max_bytes}
        if 'format' in arguments:
            overrides['output_format'] = arguments['format']
        if 'stems' in arguments:
            overrides['export_stems'] = arguments['stems']
        if 'title' in arguments:
            overrides['title'] = arguments['title']
        return replace(plan, **overrides)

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
            if selected is None:  # Existing SAPI default alias is resolved at render.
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
            identities = tuple(voice for voice in _synthesis_voice_ids(plan)
                               if voice != 'sapi5:default')
            if identities:
                if inventory is None:
                    inventory = _voice_inventory(self.voices(cancelled=cancelled), cancelled)
                for voice in identities:
                    _cancelled(cancelled)
                    _review_voice(inventory, voice)
        _cancelled(cancelled)
        return args

    def __call__(self, arguments, output_directory, cancelled, progress):
        identity = arguments.get('operation_id')
        if not isinstance(identity, str) or re.fullmatch('[0-9a-f]{32}', identity) is None:
            raise ValueError('Audio production requires the executor-assigned operation identity.')
        budget = arguments.get('_artifact_budget_bytes')
        plan = self.plan(arguments, max_bytes=budget, cancelled=cancelled)
        root = local_path(output_directory)
        project = local_path(root / ('audio-' + identity), must_exist=False)
        if project.is_relative_to(self.private_root) or self.private_root.is_relative_to(project):
            raise PermissionError('Choose an audio destination outside the private library.')
        binary = resolve_ffmpeg(self.ffmpeg)
        if binary is None:
            raise ValueError('Install or configure the reviewed local FFmpeg runtime before production.')
        options = {}
        if self._default_renderer:
            from ..operations import ResourceBroker
            from ..runtime_settings import EngineProfileStore
            def music_profile(reference, engine, *, cancelled):
                return EngineProfileStore(self.private_root).music_manifest(
                    reference, engine, cancelled=cancelled)
            options['music_manifest_resolver'] = music_profile
            options['broker'] = ResourceBroker.for_app(self.private_root, cancelled=cancelled)
            options['operation_id'] = 'assistant:' + identity
        engine = self._registry()
        _refresh_render_voices(plan, engine, cancelled)
        result = self.renderer(plan, project, engine=engine, ffmpeg=binary,
                               cancelled=cancelled, on_status=progress, **options)
        if not isinstance(result, dict) or result.get('status') != 'complete':
            raise RuntimeError('The audio renderer did not complete its verified output.')
        output = local_path(result['output'])
        if not output.is_relative_to(project):
            raise PermissionError('The audio renderer returned a file outside its operation directory.')
        records = result.get('files')
        if not isinstance(records, list) or not records:
            raise ValueError('The audio renderer returned no artifact inventory.')
        artifacts, total = [], 0
        for record in records:
            name = record.get('name') if isinstance(record, dict) else None
            if not isinstance(name, str) or Path(name).name != name or '/' in name or '\\' in name:
                raise ValueError('The audio renderer returned an invalid artifact name.')
            path = local_path(output.parent / name)
            size = regular_file(path).st_size
            total += size
            if total > budget:
                raise ValueError('Rendered artifacts exceed the approved byte budget.')
            if size != record.get('size') or sha256_file(path, cancelled=cancelled) != record.get('sha256'):
                raise ValueError('A completed audio artifact failed its renderer checksum.')
            artifacts.append(str(path))
        if str(output) not in artifacts:
            raise ValueError('The audio inventory omits the selected master.')
        return {'artifacts': artifacts, 'output': str(output), 'operation_id': identity,
                'source_sha256': plan.source_sha256, 'input_kind': plan.input_kind,
                'duration_seconds': result.get('duration_seconds'), 'run_key': result.get('run_key')}
