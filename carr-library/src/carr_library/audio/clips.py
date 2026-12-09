"""Non-destructive clip edits in the existing Studio script and PCM cache.

The directive contract and native controls adapt canonical PR152 ClipEditor.
There is no second project store, runtime, renderer or history implementation.
"""
from contextlib import ExitStack
from dataclasses import asdict, dataclass, replace
from pathlib import Path
import math
import shlex
import shutil
import tempfile
from uuid import uuid4

from . import ffmpeg as audio
from .clip_audio import CLIP_MIX_REVISION, clip_window, process_clip
from .jobs import (ChunkCache, check_cancelled, checked_directory, file_identity,
                   project_lock, publish_new, regular_file, sha256_file, verified_reader, _sync_directory)
from .models import Clip, digest, number, MAX_CLIP_SECONDS
from .production import PIPELINE_VERSION, parse_script
from .studio_document import validate_output_settings


MAX_SOURCE_BYTES = 8 * 1024 ** 3
CLIP_FIELDS = ('start', 'gain_db', 'pan', 'track', 'trim_start', 'duration',
               'fade_in', 'fade_out', 'title')


@dataclass(frozen=True)
class ClipClipboard:
    """One process-local copy bound to an unchanged retained project asset."""
    root: str
    root_identity: tuple
    clip: Clip
    source_identity: tuple
    source_sha256: str
    scope: str | None = None

    def __post_init__(self):
        if (not isinstance(self.root, str) or not isinstance(self.clip, Clip)
                or not isinstance(self.root_identity, tuple) or len(self.root_identity) != 2
                or not isinstance(self.source_identity, tuple) or not self.source_identity
                or not isinstance(self.source_sha256, str) or len(self.source_sha256) != 64
                or any(char not in '0123456789abcdef' for char in self.source_sha256)):
            raise ValueError('Choose a clip copied in this project session.')


def script_fingerprint(script, *, title, voice, language, input_kind, project_dir,
                       scope=None, output_settings=None):
    value = {'script': script, 'title': title, 'voice': voice,
             'language': language, 'input_kind': input_kind, 'project_dir': str(Path(project_dir).absolute())}
    if scope is not None:
        value['scope'] = scope
    if output_settings:
        value['output_settings'] = output_settings
    return digest(value)


def clip_directive(clip):
    if not isinstance(clip, Clip):
        raise ValueError('Choose a validated clip.')
    tokens = ['clip', shlex.quote(clip.asset), 'id=' + clip.id]
    for key in CLIP_FIELDS:
        value = getattr(clip, key)
        if value is not None and not (key == 'title' and value == ''):
            tokens.append(key + '=' + shlex.quote(str(value)))
    return '[' + ' '.join(tokens) + ']'


def retain_pcm_asset(source, project_dir, *, cancelled=lambda: False, expected_sha256=None,
                     disk_budget_bytes=32 * 1024 ** 3):
    """Retain one checked independent PCM copy under the existing project lock."""
    check_cancelled(cancelled)
    root = checked_directory(project_dir)
    check_cancelled(cancelled)
    with project_lock(root):
        check_cancelled(cancelled)
        return _retain_pcm_asset(source, root, cancelled=cancelled,
                                 expected_sha256=expected_sha256, disk_budget_bytes=disk_budget_bytes)


def _retain_pcm_asset(source, root, *, cancelled, expected_sha256=None, disk_budget_bytes, validate_pcm=None):
    check_cancelled(cancelled)
    path = Path(source).absolute()
    info = regular_file(path)
    if not 0 < info.st_size <= MAX_SOURCE_BYTES:
        raise ValueError('Choose a local PCM WAV/RF64 file of at most eight GiB.')
    stamp = file_identity(info)
    # Keep both the selected source and the independent retained copy stable
    # until the directory entry is durable and cancellation has been checked.
    with ExitStack() as readers:
        readers.enter_context(verified_reader(path, expected_identity=stamp))
        pcm = audio.wav_info(path)
        if validate_pcm is not None:
            validate_pcm(pcm)
        check_cancelled(cancelled)
        content = sha256_file(path, cancelled=cancelled, expected_identity=stamp)
        if expected_sha256 is not None and content != expected_sha256:
            raise ValueError('The selected saved recording no longer has its verified content.')
        check_cancelled(cancelled)
        assets = checked_directory(root / 'assets', create=True)
        target = assets / (content + '.wav')
        if not (target.exists() or target.is_symlink()):
            cache = ChunkCache(root / 'cache', cancelled=cancelled,
                               budget_root=root, disk_budget_bytes=disk_budget_bytes)
            cache.reserve(info.st_size + 64 * 1024 ** 2)
            if shutil.disk_usage(assets).free < info.st_size + 64 * 1024 ** 2:
                raise OSError('There is not enough free space to retain this clip independently.')
            publish_new(path, target, cancelled=cancelled, expected_identity=stamp)
        actual = regular_file(target)
        target_stamp = file_identity(actual)
        readers.enter_context(verified_reader(target, expected_identity=target_stamp))
        if (actual.st_nlink != 1 or actual.st_size != info.st_size
                or sha256_file(target, cancelled=cancelled, expected_identity=target_stamp) != content):
            raise ValueError('A retained clip filename already has different or aliased content.')
        if file_identity(regular_file(path)) != stamp:
            raise ValueError('A clip input changed while retaining the independent project copy.')
        # A prior publish may have moved the bytes before its directory flush
        # failed. Matching content alone must not acknowledge that uncertain entry.
        check_cancelled(cancelled)
        _sync_directory(assets)
        check_cancelled(cancelled)
    return target.name, pcm


def _line_ending(line):
    if line.endswith('\r\n'):
        return '\r\n'
    if line and line[-1] in '\n\r\v\f\x1c\x1d\x1e\x85\u2028\u2029':
        return line[-1]
    return ''


class ClipEditor:
    def __init__(self, script, project_dir, *, title='Audio project', voice='sapi5:default',
                 language='en', input_kind='script', scope=None, output_settings=None):
        if input_kind != 'script':
            raise ValueError('Choose Structured production script explicitly before editing clips.')
        self.root = checked_directory(project_dir)
        self.original = script
        self.scope = scope
        self.title, self.voice, self.language, self.input_kind = title, voice, language, input_kind
        self.output_settings = validate_output_settings({} if output_settings is None else output_settings)
        self.fingerprint = script_fingerprint(script, title=title, voice=voice,
            language=language, input_kind=input_kind, project_dir=self.root,
            scope=scope, output_settings=self.output_settings)
        # A deliberately blank structured project can begin as a clip chapter.
        self.script = script if script.strip() else '[duration 1]\n'
        self.ranges = []
        self.plan = parse_script(self.script, title=title, voice=voice, language=language,
                                 _ranges=self.ranges)
        if self.output_settings:
            self.plan = replace(self.plan, **self.output_settings)
        self.lines = self.script.splitlines(keepends=True)
        self.newline = next((_line_ending(line) for line in self.lines if _line_ending(line)), '\n')

    def _scene(self, identity):
        for index, scene in enumerate(self.plan.scenes):
            if scene.id == identity:
                return index, scene
        raise ValueError('The selected chapter no longer exists.')

    def _clip(self, identity):
        for index, scene in enumerate(self.plan.scenes):
            for clip in scene.clips:
                if clip.id == identity:
                    return index, scene, clip
        raise ValueError('The selected clip no longer exists.')

    def _clip_line(self, identity):
        scene_index, scene, wanted = self._clip(identity)
        start, end = self.ranges[scene_index]
        ordinal = 0
        for index in range(start, end):
            line = self.lines[index].strip()
            if not line.startswith('[') or not line.endswith(']'):
                continue
            tokens = shlex.split(line[1:-1], posix=True)
            if tokens and tokens[0] == 'clip':
                clip = scene.clips[ordinal]
                ordinal += 1
                if clip.id == identity:
                    return index
        raise ValueError('The clip directive no longer matches its parsed chapter.')

    def _duration_line(self, scene_index):
        start, end = self.ranges[scene_index]
        for row in range(start, end):
            line = self.lines[row].strip()
            if line.startswith('[') and line.endswith(']'):
                parts = shlex.split(line[1:-1], posix=True)
                if len(parts) == 2 and parts[0] == 'duration':
                    return row
        return None

    def _preserve_implicit_clip_ids(self, edits):
        """Keep parser-derived IDs stable across this captured set of clip edits."""
        def tokens(line):
            value = line.strip()
            if value.startswith('[') and value.endswith(']'):
                parts = shlex.split(value[1:-1], posix=True)
                if parts and parts[0] == 'clip':
                    return parts
            return ()

        def implicit(parts):
            return parts and not any(part.startswith('id=') for part in parts[2:])

        # All existing replacements consume exactly one line; append is a
        # zero-width insertion. Added clips already have explicit identities.
        edits = list(edits)
        changed = {start: index for index, (start, end, _) in enumerate(edits)
                   if end == start + 1}
        if not any(implicit(tokens(self.lines[row])) for row in changed):
            return edits
        shifted = False
        for scene, (start, end) in zip(self.plan.scenes, self.ranges):
            ordinal = 0
            if not scene.clips:
                continue
            for row in range(start, end):
                parts = tokens(self.lines[row])
                if not parts:
                    continue
                clip = scene.clips[ordinal]
                ordinal += 1
                if not implicit(parts):
                    continue
                if row in changed:
                    index = changed[row]
                    _, _, replacement = edits[index]
                    new = tokens(replacement[0]) if replacement else ()
                    identity = 'id=' + clip.id
                    if not shifted and new and identity in new[2:]:
                        # In-place edit/split/crossfade keeps the original
                        # implicit serial slot, including later spoken IDs.
                        kept = '[' + shlex.join([*new[:2], *(p for p in new[2:] if p != identity)]) + ']'
                        edits[index] = (row, row + 1,
                            [kept + _line_ending(replacement[0]), *replacement[1:]])
                        continue
                    shifted = True
                elif shifted:
                    # A removed implicit slot would renumber this untouched
                    # clip. Pin its captured identity without changing other
                    # tokens, whitespace, or the original line ending.
                    line = self.lines[row]
                    close = line.rfind(']')
                    edits.append((row, row + 1, [line[:close] + ' id=' + clip.id + line[close:]]))
        return edits

    def _replace(self, edits):
        # Index edits are computed from one captured parse, never a refreshed UI
        # list index. Preserve unrelated lines except when an implicit clip
        # needs its existing ID pinned after a structural edit.
        lines = list(self.lines)
        for start, end, replacement in sorted(self._preserve_implicit_clip_ids(edits), reverse=True):
            lines[start:end] = replacement
        result = ''.join(lines)
        plan = parse_script(result, title=self.title, voice=self.voice, language=self.language)
        if self.output_settings:
            replace(plan, **self.output_settings)
        return result

    def _append(self, scene_index, directive):
        end = self.ranges[scene_index][1]
        ending = _line_ending(self.lines[end - 1]) if end > 0 else ''
        text = directive + (ending or self.newline)
        if end > 0 and not ending:
            text = self.newline + text
        return end, end, [text]

    def _retained(self, clip, *, cancelled, readers=None):
        path = checked_directory(self.root / 'assets') / clip.asset
        stamp = file_identity(regular_file(path))
        if readers is not None:
            readers.enter_context(verified_reader(path, expected_identity=stamp))
        info = audio.wav_info(path)
        clip_window(clip, info, self.plan.sample_rate)
        check_cancelled(cancelled)
        return path, stamp, info

    def _retain(self, source, *, cancelled, expected_sha256=None, validate_pcm=None):
        return _retain_pcm_asset(source, self.root, cancelled=cancelled,
            expected_sha256=expected_sha256, disk_budget_bytes=self.plan.disk_budget_bytes,
            validate_pcm=validate_pcm)

    def _copy(self, clip, *, cancelled, readers=None):
        path, stamp, _ = self._retained(clip, cancelled=cancelled, readers=readers)
        if regular_file(path).st_size > MAX_SOURCE_BYTES:
            raise ValueError('A copied clip exceeds the retained source budget.')
        source_sha = sha256_file(path, cancelled=cancelled, expected_identity=stamp)
        root = checked_directory(self.root).stat()
        check_cancelled(cancelled)
        return ClipClipboard(str(self.root), (root.st_dev, root.st_ino), clip, stamp, source_sha,
                             scope=self.scope)

    def _pasted(self, clipboard, *, start, cancelled, readers=None):
        root = checked_directory(self.root).stat()
        if (not isinstance(clipboard, ClipClipboard) or clipboard.root != str(self.root)
                or clipboard.root_identity != (root.st_dev, root.st_ino)
                or clipboard.scope != self.scope):
            raise ValueError('Copy a retained clip in this project before pasting.')
        candidate = replace(clipboard.clip, id=uuid4().hex,
                            start=number(start, 0, MAX_CLIP_SECONDS, 'Pasted clip start'))
        path, stamp, _ = self._retained(candidate, cancelled=cancelled, readers=readers)
        if regular_file(path).st_size > MAX_SOURCE_BYTES:
            raise ValueError('A pasted clip exceeds the retained source budget.')
        if stamp != clipboard.source_identity:
            raise ValueError('The copied audio changed. Review it and copy the clip again.')
        if sha256_file(path, cancelled=cancelled, expected_identity=stamp) != clipboard.source_sha256:
            raise ValueError('The copied audio changed. Review it and copy the clip again.')
        return candidate

    def _split(self, clip, at, *, cancelled, readers=None):
        _, _, info = self._retained(clip, cancelled=cancelled, readers=readers)
        window = clip_window(clip, info, self.plan.sample_rate)
        number(at, 0, MAX_CLIP_SECONDS, 'Split position from clip start')
        position = at * info.rate
        count = round(position)
        if not math.isclose(position, count, rel_tol=0,
                            abs_tol=max(1e-7, 4 * math.ulp(position))):
            raise ValueError('Split at a whole source sample strictly inside the selected clip.')
        total = window.source_end - window.source_start
        if not 0 < count < total:
            raise ValueError('Split at a whole source sample strictly inside the selected clip.')
        first = replace(clip, duration=count / info.rate, fade_out=0)
        first_window = clip_window(first, info, self.plan.sample_rate)
        second = replace(clip, id=uuid4().hex,
            start=(window.start_frame + first_window.frames) / self.plan.sample_rate,
            trim_start=(window.source_start + count) / info.rate,
            duration=(total - count) / info.rate, fade_in=0)
        second_window = clip_window(second, info, self.plan.sample_rate)
        if (first_window.frames + second_window.frames != window.frames
                or first_window.source_start != window.source_start
                or first_window.source_end != second_window.source_start
                or second_window.source_end != window.source_end):
            raise ValueError('Choose a split position aligned with both source and project samples.')
        return first, second

    def _joined(self, first, second, *, cancelled, readers=None):
        if first.id == second.id:
            raise ValueError('Choose two different clips to join.')
        _, _, info = self._retained(first, cancelled=cancelled, readers=readers)
        self._retained(second, cancelled=cancelled, readers=readers)
        if first.asset != second.asset:
            raise ValueError('Join consecutive selections of the same retained audio source.')
        a = clip_window(first, info, self.plan.sample_rate)
        b = clip_window(second, info, self.plan.sample_rate)
        if b.start_frame < a.start_frame:
            first, second, a, b = second, first, b, a
        if (a.source_end != b.source_start or a.start_frame + a.frames != b.start_frame
                or (first.gain_db, first.pan, first.track) != (second.gain_db, second.pan, second.track)
                or a.fade_out or b.fade_in):
            raise ValueError('Join adjacent source and timeline selections with matching gain, pan and track, without an interior fade.')
        combined = replace(first, duration=(b.source_end - a.source_start) / info.rate,
                           fade_out=second.fade_out)
        actual = clip_window(combined, info, self.plan.sample_rate)
        if actual.frames != a.frames + b.frames:
            raise ValueError('The joined selections do not share an exact project-sample boundary.')
        return first, second, combined

    def _crossfaded(self, first, second, seconds, *, cancelled, readers):
        """Keep both source selections; overlap only the paired scene boundary."""
        if first.id == second.id:
            raise ValueError('Choose two different clips to crossfade.')
        # Enter each immutable reader before its PCM header or cancellation
        # callback; Windows native ChangeTime must cover those first reads too.
        _, _, first_info = self._retained(first, cancelled=cancelled, readers=readers)
        _, _, second_info = self._retained(second, cancelled=cancelled, readers=readers)
        rate = self.plan.sample_rate

        def aligned(value, label):
            number(value, 0, MAX_CLIP_SECONDS, label)
            position = value * rate
            frame = round(position)
            if not math.isclose(position, frame, rel_tol=0,
                                abs_tol=max(1e-7, 4 * math.ulp(position))):
                raise ValueError(label + ' must lie on the project sample grid.')
            return frame

        a = clip_window(first, first_info, rate)
        b = clip_window(second, second_info, rate)
        aligned(first.start, 'First clip start')
        aligned(second.start, 'Second clip start')
        if b.start_frame < a.start_frame:
            first, second, a, b = second, first, b, a
        if a.start_frame + a.frames != b.start_frame:
            raise ValueError('Crossfade requires two contiguous clips; review gaps or existing overlap.')
        overlap = aligned(seconds, 'Crossfade duration')
        if not 0 < overlap <= min(a.frames, b.frames):
            raise ValueError('Crossfade must contain at least one sample and fit both selected clips.')
        if first.fade_out or second.fade_in:
            raise ValueError('Crossfade cannot replace an existing fade at the selected boundary.')
        if a.fade_in + overlap > a.frames or b.fade_out + overlap > b.frames:
            raise ValueError('Crossfade would overlap an existing outer fade.')
        duration = overlap / rate
        left = replace(first, fade_out=duration)
        right = replace(second, start=(b.start_frame - overlap) / rate, fade_in=duration)
        # Preserve the old scene extent so later chapters, spoken events and
        # navigation points do not move when the right clip starts earlier.
        extent = number((b.start_frame + b.frames) / rate, 0.000001,
                        MAX_CLIP_SECONDS, 'Preserved chapter duration')
        return first, second, left, right, extent

    def apply(self, request, *, cancelled=lambda: False):
        """Return a new script; the existing draft owner performs the final edit."""
        if type(request) is not dict or set(request) - {'action', 'scene_id', 'clip_id', 'source', 'source_sha256', 'values', 'minimum_duration', 'clipboard', 'position', 'split_at', 'other_id', 'crossfade_seconds'}:
            raise ValueError('Invalid clip editing request.')
        action = request.get('action')
        values = request.get('values', {})
        if type(values) is not dict or set(values) - set(CLIP_FIELDS):
            raise ValueError('Unknown clip control.')
        check_cancelled(cancelled)
        copied = None
        # Keep admitted PCM immutable through script validation and the final
        # cancellation/return boundary, as in the crossfade route. A late
        # lease failure must not acknowledge an edit or clipboard receipt.
        with project_lock(self.root), ExitStack() as edit_readers:
            check_cancelled(cancelled)
            if action == 'add':
                index, scene = self._scene(request['scene_id'])
                if len(scene.clips) >= 32:
                    raise ValueError('A chapter supports at most thirty-two clips.')
                # Validate controls and source interval before retaining any bytes.
                candidate = Clip(uuid4().hex, 'pending.wav', **values)
                expected = request.get('source_sha256')
                if expected is not None and (type(expected) is not str or len(expected) != 64
                        or any(char not in '0123456789abcdef' for char in expected)):
                    raise ValueError('A saved audio favorite needs its exact PCM checksum.')
                name, _ = self._retain(request['source'], cancelled=cancelled,
                    expected_sha256=expected,
                    validate_pcm=lambda info: clip_window(candidate, info, self.plan.sample_rate))
                candidate = replace(candidate, asset=name)
                updated = self._replace([self._append(index, clip_directive(candidate))])
                selected = candidate.id
            elif action == 'copy':
                _, _, original = self._clip(request['clip_id'])
                copied = self._copy(original, cancelled=cancelled, readers=edit_readers)
                check_cancelled(cancelled)
                return {'clipboard': copied, 'fingerprint': self.fingerprint, 'clip_id': original.id}
            elif action == 'paste':
                index, scene = self._scene(request['scene_id'])
                if len(scene.clips) >= 32:
                    raise ValueError('A chapter supports at most thirty-two clips.')
                candidate = self._pasted(request.get('clipboard'), start=request.get('position'),
                                         cancelled=cancelled, readers=edit_readers)
                updated = self._replace([self._append(index, clip_directive(candidate))])
                selected = candidate.id
            elif action == 'split':
                _, scene, original = self._clip(request['clip_id'])
                if len(scene.clips) >= 32:
                    raise ValueError('A chapter supports at most thirty-two clips.')
                first, second = self._split(original, request.get('split_at'), cancelled=cancelled, readers=edit_readers)
                line = self._clip_line(original.id)
                ending = _line_ending(self.lines[line])
                updated = self._replace([(line, line + 1,
                    [clip_directive(first) + (ending or self.newline), clip_directive(second) + ending])])
                selected = second.id
            elif action == 'join':
                index, _, original = self._clip(request['clip_id'])
                other_index, _, other = self._clip(request['other_id'])
                if index != other_index:
                    raise ValueError('Choose both clips from the same chapter.')
                first, second, combined = self._joined(original, other, cancelled=cancelled, readers=edit_readers)
                first_line, second_line = self._clip_line(first.id), self._clip_line(second.id)
                ending = _line_ending(self.lines[first_line])
                updated = self._replace([(first_line, first_line + 1, [clip_directive(combined) + ending]),
                                         (second_line, second_line + 1, [])])
                selected = combined.id
            elif action == 'crossfade':
                index, scene, original = self._clip(request['clip_id'])
                other_index, _, other = self._clip(request['other_id'])
                if index != other_index:
                    raise ValueError('Choose both clips from the same chapter.')
                # Keep both current immutable readers through the last cancellation
                # callback and result boundary; their exit checks can still refuse it.
                with ExitStack() as readers:
                    first, second, left, right, extent = self._crossfaded(
                        original, other, request.get('crossfade_seconds'), cancelled=cancelled, readers=readers)
                    edits = []
                    for saved, changed in ((first, left), (second, right)):
                        line = self._clip_line(saved.id)
                        ending = _line_ending(self.lines[line])
                        edits.append((line, line + 1, [clip_directive(changed) + ending]))
                    if scene.minimum_duration < extent:
                        line = self._duration_line(index)
                        directive = '[duration ' + str(extent) + ']'
                        edits.append((line, line + 1, [directive + _line_ending(self.lines[line])])
                                     if line is not None else self._append(index, directive))
                    updated = self._replace(edits)
                    check_cancelled(cancelled)
                    return {'script': updated, 'fingerprint': self.fingerprint, 'clip_id': right.id}
            elif action in ('edit', 'remove', 'move', 'cut'):
                index, scene, original = self._clip(request['clip_id'])
                line = self._clip_line(original.id)
                if action == 'edit':
                    candidate = replace(original, **values)
                    self._retained(candidate, cancelled=cancelled, readers=edit_readers)
                    ending = _line_ending(self.lines[line])
                    updated = self._replace([(line, line + 1, [clip_directive(candidate) + ending])])
                    selected = candidate.id
                else:
                    if action == 'cut':
                        copied = self._copy(original, cancelled=cancelled, readers=edit_readers)
                    replacement = []
                    if len(scene.clips) == 1 and not scene.events and not scene.minimum_duration:
                        replacement = ['[duration 1]' + _line_ending(self.lines[line])]
                    edits = [(line, line + 1, replacement)]
                    if action == 'move':
                        destination, target = self._scene(request['scene_id'])
                        if target.id == scene.id:
                            raise ValueError('Choose another chapter for this clip.')
                        if len(target.clips) >= 32:
                            raise ValueError('The destination chapter already has thirty-two clips.')
                        self._retained(original, cancelled=cancelled, readers=edit_readers)
                        edits.append(self._append(destination, clip_directive(original)))
                    updated = self._replace(edits)
                    selected = original.id if action == 'move' else None
            elif action == 'duration':
                index, scene = self._scene(request['scene_id'])
                seconds = number(request.get('minimum_duration'), 0.000001,
                                 MAX_CLIP_SECONDS, 'Chapter minimum duration')
                line = self._duration_line(index)
                directive = '[duration ' + str(seconds) + ']'
                edit = (line, line + 1, [directive + _line_ending(self.lines[line])]) if line is not None else self._append(index, directive)
                updated, selected = self._replace([edit]), None
            else:
                raise ValueError('Choose add, edit, remove, move, copy, cut, paste, split, join, crossfade or chapter duration.')
            check_cancelled(cancelled)
            result = {'script': updated, 'fingerprint': self.fingerprint, 'clip_id': selected}
            if copied is not None:
                result['clipboard'] = copied
            return result

    def consolidate(self, identity, other_id, *, ffmpeg, cancelled=lambda: False,
                    broker=None, operation_id=None):
        """Bake a reviewed adjacent pair, then return one ordinary draft edit."""
        check_cancelled(cancelled)
        from .clip_consolidation import consolidate_clips

        index, _, first = self._clip(identity)
        check_cancelled(cancelled)
        other_index, _, second = self._clip(other_id)
        check_cancelled(cancelled)
        if index != other_index:
            raise ValueError('Choose both clips from the same chapter.')
        value = consolidate_clips(self.root, first, second, ffmpeg=ffmpeg,
            sample_rate=self.plan.sample_rate, disk_budget_bytes=self.plan.disk_budget_bytes,
            cancelled=cancelled, broker=broker, operation_id=operation_id)
        check_cancelled(cancelled)
        combined = value['clip']
        removed = second if combined.id == first.id else first
        first_line = self._clip_line(combined.id)
        check_cancelled(cancelled)
        second_line = self._clip_line(removed.id)
        check_cancelled(cancelled)
        ending = _line_ending(self.lines[first_line])
        updated = self._replace([
            (first_line, first_line + 1, [clip_directive(combined) + ending]),
            (second_line, second_line + 1, [])])
        check_cancelled(cancelled)
        return {'script': updated, 'fingerprint': self.fingerprint, 'clip_id': combined.id,
                'consolidation_receipt': value['receipt']}

    def preview(self, identity, *, ffmpeg, cancelled=lambda: False, broker=None, operation_id=None):
        """Render only the selected trim/gain/pan/fades through the shared cache."""
        check_cancelled(cancelled)
        with project_lock(self.root):
            check_cancelled(cancelled)
            _, _, clip = self._clip(identity)
            source, stamp, info = self._retained(clip, cancelled=cancelled)
            window = clip_window(clip, info, self.plan.sample_rate)
            source_hash = sha256_file(source, cancelled=cancelled, expected_identity=stamp)
            settings = {'pipeline_version': PIPELINE_VERSION, 'kind': 'clip_processing',
                'source_sha256': source_hash, 'clip': asdict(clip),
                'sample_rate': self.plan.sample_rate, 'processor': audio.ffmpeg_identity(ffmpeg, cancelled=cancelled),
                'clip_revision': CLIP_MIX_REVISION}
            def render(stopping):
                # A warm cache hit is also an admission boundary. Keep the
                # source immutable until the checked preview is returned.
                with ExitStack() as readers:
                    readers.enter_context(verified_reader(source, expected_identity=stamp))
                    if sha256_file(source, cancelled=stopping, expected_identity=stamp) != source_hash:
                        raise ValueError('The retained clip changed while waiting for resources.')
                    cache = ChunkCache(self.root / 'cache', cancelled=stopping,
                        budget_root=self.root, disk_budget_bytes=self.plan.disk_budget_bytes)
                    cache.reserve(0)
                    ready = cache.get(digest(settings))
                    if ready is None:
                        cache.reserve(window.frames * 8 + 65536)
                        with tempfile.TemporaryDirectory(prefix='.clip-preview-', dir=self.root) as temporary:
                            target = Path(temporary) / 'clip.wav'
                            process_clip(source, target, clip, ffmpeg=ffmpeg, sample_rate=self.plan.sample_rate,
                                         cancelled=stopping, expected_identity=stamp)
                            if sha256_file(source, cancelled=stopping, expected_identity=stamp) != source_hash:
                                raise ValueError('The retained input changed during clip preview.')
                            ready = cache.seal(digest(settings), target, provenance={'kind': 'clip_preview',
                                                                                  'source_sha256': source_hash})
                    # The ready file is independently checked again because get/seal
                    # has already released its own readers. Refuse a changed cache
                    # entry instead of acknowledging it as this source selection.
                    ready_stamp = file_identity(regular_file(ready[0]))
                    readers.enter_context(verified_reader(ready[0], expected_identity=ready_stamp))
                    if sha256_file(ready[0], cancelled=stopping, expected_identity=ready_stamp) != ready[1]['sha256']:
                        raise ValueError('The clip preview changed before it could be opened.')
                    check_cancelled(stopping)
                    return ready[0]

            if broker is None:
                return render(cancelled)
            from ..operations import ResourceBroker
            from ..operations.admission import production_request
            from .models import Scene
            if not isinstance(broker, ResourceBroker):
                raise TypeError('Use the shared typed resource coordinator.')
            preview_plan = replace(self.plan, schema_version=2, master_effects=(), master_mix=1.0,
                markers=(), audio_schema_version=None,
                scenes=(Scene('preview', 'Selected clip', (), clips=(replace(clip, start=0),)),))
            request = production_request(preview_plan, self.root, broker.limits,
                                         sound_seconds={clip.asset: info.seconds})
            with broker.reserve(request, operation_id=operation_id or 'studio:' + digest(str(self.root))[:32], cancelled=cancelled, timeout=60) as lease:
                return render(lease.cancelled)
