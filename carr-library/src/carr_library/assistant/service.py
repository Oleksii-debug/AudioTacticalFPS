"""Bounded, durable execution of approved typed local assistant plans."""
from dataclasses import asdict, is_dataclass
import errno
from hashlib import sha256
import json
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile, TemporaryDirectory
from time import perf_counter_ns
from uuid import NAMESPACE_URL, uuid4, uuid5

from .models import JobReport, Plan, Scope, canonical, local_path, text
from .planner import preview
from .state import JobStore, now, regular
from .backup_receipt import capture_backup_receipt, verify_backup_receipt


from .validation import validate_arguments as _check_arguments
from .local_tools import LOCAL_TOOLS, INDEPENDENT_TOOLS, validate_admission, plan_production, execute as execute_local


def _hash_file(path, cancelled=lambda: False):
    digest = sha256()
    with path.open('rb') as stream:
        while block := stream.read(1024 * 1024):
            if cancelled():
                raise InterruptedError('Assistant operation was stopped.')
            digest.update(block)
    return digest.hexdigest()


def _plain(value):
    if is_dataclass(value):
        return _plain(asdict(value))
    if isinstance(value, dict):
        return {str(k): _plain(v) for k, v in value.items()}
    if isinstance(value, (tuple, list)):
        return [_plain(v) for v in value]
    if isinstance(value, Path):
        return str(value)
    return value


class AssistantService:
    def __init__(self, app, *, state_dir=None, production=None, validation_cancelled=lambda: False):
        if not callable(validation_cancelled):
            raise TypeError('Plan validation needs a callable cancellation signal.')
        self.validation_cancelled = validation_cancelled
        self.app = app
        managed = app.root / 'state' / 'assistant'
        if state_dir is not None and local_path(state_dir, must_exist=False) != managed:
            raise ValueError('Assistant state must use this library\'s managed state/assistant directory.')
        self.store = JobStore(managed, writer_root=app.root)
        self.production = production

    def workflow_templates(self):
        """Current named inert settings; loading never carries execution scope."""
        from .templates import WorkflowTemplateStore
        return WorkflowTemplateStore(self.app.root)

    def preview(self, instruction, scope, *, cancelled=None):
        if cancelled is None:
            return self.review(preview(instruction, scope))
        if not callable(cancelled):
            raise TypeError('Plan preview needs a callable cancellation signal.')
        if cancelled() or self.validation_cancelled():
            raise InterruptedError('Assistant plan preview stopped; no assistant plan was approved.')
        candidate = preview(instruction, scope)
        if cancelled() or self.validation_cancelled():
            raise InterruptedError('Assistant plan preview stopped; no assistant plan was approved.')
        return self.review(candidate, cancelled=cancelled)

    def review(self, plan, *, cancelled=None):
        """Return the exact plan shown for separate, explicit approval."""
        from .models import Step

        def stopped():
            return ((cancelled is not None and cancelled())
                    or getattr(self, 'validation_cancelled', lambda: False)())

        def validate_review(candidate):
            # Keep custom validators with the original one-argument contract.
            # The current validator receives both the caller and service signals.
            if cancelled is None:
                return self.validate(candidate)
            from ..audio.engines import _invoke
            try:
                return _invoke(self.validate, candidate, cancelled=cancelled)
            except InterruptedError as exc:
                if stopped():
                    raise InterruptedError('Assistant plan review stopped; no assistant plan was approved.') from exc
                raise

        if stopped():
            raise InterruptedError('Assistant plan review stopped; no assistant plan was approved.')
        validate_review(plan)
        if stopped():
            raise InterruptedError('Assistant plan review stopped; no assistant plan was approved.')
        bind = getattr(getattr(self, 'production', None), 'review_audio_choices', None)
        if not callable(bind):
            return plan
        steps = []
        for step in plan.steps:
            if stopped():
                raise InterruptedError('Assistant plan review stopped; no assistant plan was approved.')
            if step.tool in ('audio.plan', 'audio.produce'):
                args = bind(step.arguments, max_bytes=plan.scope.max_bytes,
                            render=step.tool == 'audio.produce', cancelled=stopped)
                if args != step.arguments:
                    step = Step(step.tool, args)
            steps.append(step)
        if stopped():
            raise InterruptedError('Assistant plan review stopped; no assistant plan was approved.')
        if tuple(steps) != plan.steps:
            plan = Plan(plan.scope, tuple(steps), plan.summary, plan.schema)
            validate_review(plan)
        if stopped():
            raise InterruptedError('Assistant plan review stopped; no assistant plan was approved.')
        return plan

    def validate(self, plan, *, cancelled=None):
        if cancelled is None:
            stopped = self.validation_cancelled
        else:
            if not callable(cancelled):
                raise TypeError('Plan validation needs a callable cancellation signal.')

            def stopped():
                return self.validation_cancelled() or cancelled()

        if stopped():
            raise InterruptedError('Assistant plan validation stopped; no job was approved.')
        if not isinstance(plan, Plan):
            raise TypeError('A typed plan is required.')
        workspace = plan.scope.workspace_id
        if plan.scope.output_root is not None and plan.scope.output_root.is_relative_to(self.app.root):
            raise PermissionError('Choose an output folder outside the private library.')
        if workspace is not None:
            with self.app.read(workspace):
                pass
        for i, step in enumerate(plan.steps):
            if stopped():
                raise InterruptedError('Assistant plan validation stopped; no job was approved.')
            _check_arguments(step)
            if step.tool == 'library.create':
                if i != 0:
                    raise ValueError('Create a new library as the first step.')
                workspace = '<new>'
            if (step.tool not in ('library.create', 'library.list', 'library.backup', 'audio.produce', 'audio.transcribe')
                    and step.tool not in INDEPENDENT_TOOLS and not workspace):
                raise PermissionError('Choose a library before this operation.')
            if step.tool in LOCAL_TOOLS:
                validate_admission(self, step, plan.scope, cancelled=stopped)
            if step.tool == 'audio.transcribe':
                from .transcription import validate_admission as validate_transcription
                validate_transcription(self, step, plan.scope)
            if step.tool.startswith('library.import'):
                path = plan.scope.input(step.arguments['path'])
                if step.tool.endswith('_folder') != path.is_dir():
                    raise ValueError('The selected input does not match the import operation.')
            if step.tool in ('library.extract', 'library.backup'):
                target = plan.scope.output(step.arguments['name'])
                if target.exists():
                    raise FileExistsError('The selected output already exists; choose another name.')
            if step.tool == 'library.backup' and not plan.scope.allow_full_backup:
                raise PermissionError('Complete backup includes all libraries; enable that explicit permission first.')
            if step.tool == 'audio.produce':
                if plan.scope.output_root is None:
                    raise PermissionError('Choose the audio output directory.')
                if self.production is None:
                    raise RuntimeError('The audio production runtime is not configured.')
                if callable(getattr(self.production, 'plan', None)):
                    plan_production(self, step.arguments, plan.scope,
                                    cancelled=stopped)
        if stopped():
            raise InterruptedError('Assistant plan validation stopped; no job was approved.')
        return plan

    def submit(self, plan):
        if not isinstance(plan, Plan):
            raise TypeError('A typed plan is required.')
        # Step arguments are mutable even though Plan and Step are frozen.
        # Validate a detached copy and persist only the original reviewed bytes.
        approved = plan.to_dict()
        approved_digest = sha256(canonical(approved).encode('utf-8')).hexdigest()
        candidate = Plan.from_dict(approved, scope=plan.scope)
        self.validate(candidate)
        # A text preview without a voice remains a draft for the UI picker.
        # Never persist such a draft as an executable audio job.
        production = getattr(self, 'production', None)
        authority = getattr(production, 'require_render_authority', None)
        plan_authority = getattr(production, 'require_plan_authority', None)
        for step in candidate.steps:
            if self.validation_cancelled():
                raise InterruptedError('Assistant stopped before saving its reviewed plan.')
            if step.tool == 'audio.produce' and callable(authority):
                authority(step.arguments, max_bytes=candidate.scope.max_bytes,
                          cancelled=self.validation_cancelled)
            elif step.tool == 'audio.plan' and callable(plan_authority):
                plan_authority(step.arguments, cancelled=self.validation_cancelled)
        identity = uuid4().hex
        record = {'schema': 'carr-assistant-job/1', 'id': identity, 'data_dir': str(self.app.root),
                  'plan': approved, 'plan_sha256': approved_digest, 'created': now(), 'updated': now(),
                  'status': 'queued', 'message': '', 'workspace': candidate.scope.workspace_id,
                  'steps': [{'status': 'pending', 'intent': {}, 'result': None, 'message': ''}
                            for _ in candidate.steps]}
        if self.validation_cancelled():
            raise InterruptedError('Assistant stopped before saving its reviewed plan.')
        if candidate.digest != approved_digest or plan.digest != approved_digest:
            raise ValueError('The reviewed assistant plan changed before saving; review it again.')
        self.store.save(record)
        return identity

    def _load(self, identity):
        record = self.store.load(identity)
        if record.get('requires_reapproval') or record.get('data_dir') != str(self.app.root):
            raise PermissionError('This job belongs to another data directory; review and submit its plan again.')
        plan = Plan.from_dict(record['plan'])
        if record.get('plan_sha256') != plan.digest or len(record.get('steps', [])) != len(plan.steps):
            raise ValueError('The approved assistant plan has changed.')
        if record.get('status') not in ('queued', 'running', 'paused', 'cancelled', 'complete', 'attention', 'failed'):
            raise ValueError('Invalid assistant job status.')
        workspace = record.get('workspace')
        if plan.scope.workspace_id is not None and workspace != plan.scope.workspace_id:
            raise PermissionError('Assistant workspace permission changed.')
        if plan.scope.workspace_id is None and workspace is not None:
            expected = uuid5(NAMESPACE_URL, 'carr-assistant:' + identity + ':library').hex
            if not plan.scope.allow_create or workspace != expected:
                raise PermissionError('Assistant cannot select another workspace from a checkpoint.')
        for step, checkpoint in zip(plan.steps, record['steps']):
            _check_arguments(step)
            if type(checkpoint) is not dict or checkpoint.get('status') not in ('pending', 'running', 'complete', 'failed'):
                raise ValueError('Invalid assistant step checkpoint.')
        return record, plan

    @staticmethod
    def _report(record):
        done = sum(s['status'] == 'complete' for s in record['steps'])
        return JobReport(record['id'], record['status'], done, len(record['steps']),
                         tuple(s['result'] for s in record['steps'] if s['status'] == 'complete'),
                         record.get('message', ''))

    def get(self, identity):
        record = self.store.load(identity)
        if record.get('requires_reapproval') or record.get('data_dir') != str(self.app.root):
            return JobReport(identity, 'attention', 0, len(record['steps']), (),
                'Restored plan requires review and a new approval; its original paths were preserved.')
        try:
            record, _ = self._load(identity)
        except (OSError, ValueError) as exc:
            # Listing does not grant execution authority. Keep a structurally
            # validated checkpoint visible when its saved paths disappear or
            # become unsafe; run/resume still require the unchanged _load.
            return self._report({**record, 'status': 'attention', 'message': (
                'Saved paths are unavailable or no longer permitted. Restore the original '
                'folders or review and submit a new plan. ' + str(exc))[:2000]})
        return self._report(record)

    def jobs(self):
        reports = []
        for identity in self.store.identities():
            try:
                reports.append(self.get(identity))
            except (ValueError, OSError) as exc:
                # One damaged checkpoint must not hide the other saved jobs.
                reports.append(JobReport(identity, 'attention', 0, 0, (),
                    'Saved job is damaged or unavailable; it was not run. ' + str(exc)[:1000]))
        return tuple(reports)

    def review_instruction(self, identity):
        """Copy saved steps into an unapproved draft, without transferring scope.

        The caller must select current input/output/library permissions and run
        the normal preview/submit flow. Original path arguments remain literal;
        this does not edit a checkpoint or authorize resuming it elsewhere.
        """
        saved = self.store.load(identity)['plan']
        return json.dumps({key: saved[key] for key in ('schema', 'steps', 'summary')},
                          ensure_ascii=False, indent=2)

    def pause(self, identity):
        self._load(identity)
        self.store.control(identity, 'pause')

    def cancel(self, identity):
        self._load(identity)
        self.store.control(identity, 'cancel')

    def resume(self, identity, **kwargs):
        return self.run(identity, _resume=True, **kwargs)

    def _artifacts(self, result, scope, cancelled, *, content_cancelled=None):
        from ..audio.jobs import (RenderCancelled, _close_stage_resource, _open_payload_file,
                                  file_identity, regular_file, sha256_file)
        from ..audio.media_conversion import _cancellation_queries
        from ..audio.paths import filename_component
        from ..native_file_metadata import path_change_time, stream_change_time

        _, content_cancelled = _cancellation_queries(cancelled, content_cancelled)

        def check_stopped():
            if cancelled():
                raise InterruptedError('Assistant artifact verification was stopped.')
            return False

        def check_content_stopped():
            if content_cancelled():
                raise InterruptedError('Assistant artifact verification was stopped.')
            return False

        check_stopped()
        if not isinstance(result, dict):
            raise ValueError('Tool artifact manifest is invalid.')
        raw = result.get('artifacts', [])
        if not isinstance(raw, (list, tuple)) or len(raw) > scope.max_files:
            raise ValueError('Tool artifact manifest is invalid.')
        records, seen, snapshots = [], set(), []
        total = 0
        for item in raw:
            check_stopped()
            value = item.get('path') if isinstance(item, dict) else item
            if not isinstance(value, (str, Path)) or not str(value).strip():
                raise ValueError('A tool returned an invalid artifact path.')
            path = local_path(value)
            if (scope.output_root is None or not path.is_relative_to(local_path(scope.output_root))
                    or path.is_relative_to(local_path(self.app.root))):
                raise PermissionError('A tool returned an artifact outside the selected output folder or inside the private library.')
            if path in seen:
                raise ValueError('A tool repeated an artifact path.')
            seen.add(path)
            # Distinct read-only render/cache artifacts may be intentional hard links.
            # Bind the byte budget to the same file identity that is hashed.
            filename_component(path.name)
            native_before = path_change_time(path)
            try:
                # Windows ChangeTime can coincide even before the budget stat.
                # Keep one existing write-excluding reader through admission;
                # release it before the final external observer is invoked.
                with _close_stage_resource(_open_payload_file(path), label='Assistant artifact reader') as authority:
                    if stream_change_time(authority) != native_before:
                        raise RuntimeError('An assistant artifact changed before its budget was checked.')
                    try:
                        info = regular_file(path)
                    except PermissionError as error:
                        winerror = getattr(error, 'winerror', None)
                        if os.name == 'nt' and (winerror == 5 or
                                (winerror is None and error.errno == errno.EACCES)):
                            raise RuntimeError('Windows denied artifact access during verification.') from error
                        raise
                    total += info.st_size
                    if total > scope.max_bytes:
                        raise ValueError('Produced artifacts exceed the approved byte budget.')
                    identity = file_identity(info)
                    if file_identity(os.fstat(authority.fileno())) != identity:
                        raise RuntimeError('An assistant artifact changed while its budget was checked.')
                    checksum = sha256_file(path, cancelled=check_stopped, expected_identity=identity,
                                           expected_change_time=native_before)
            except PermissionError as error:
                if os.name == 'nt' and getattr(error, 'winerror', None) in (32, 33):
                    raise RuntimeError('An assistant artifact writer conflicts with verification.') from error
                raise
            snapshots.append((path, identity, native_before, checksum))
            records.append({'path': str(path), 'size': info.st_size, 'sha256': checksum})
        check_stopped()
        # The last stop probe or verification of a later file may have changed
        # an earlier file without changing any timestamp. Recheck its admitted
        # bytes with only a pure Stop query, never another external observer.
        check_content_stopped()
        for path, identity, native_before, checksum in snapshots:
            check_content_stopped()
            if (file_identity(regular_file(path)) != identity
                    or path_change_time(path) != native_before):
                raise PermissionError('A verified assistant artifact changed before acceptance.')
            try:
                current = sha256_file(path, cancelled=check_content_stopped, expected_identity=identity,
                                      expected_change_time=native_before)
            except (InterruptedError, RenderCancelled):
                raise
            except RuntimeError as error:
                raise PermissionError('A verified assistant artifact changed before acceptance.') from error
            if current != checksum:
                raise PermissionError('A verified assistant artifact changed before acceptance.')
        check_content_stopped()
        return records

    def _verify_completed(self, result, scope, cancelled, *, checkpoint=None, content_cancelled=None):
        if not isinstance(result, dict):
            raise ValueError('Completed tool result is damaged.')
        before = result.get('artifacts', [])
        current = self._artifacts(result, scope, cancelled, content_cancelled=content_cancelled)
        if current != before:
            raise ValueError('A completed artifact changed; the job was not silently re-rendered.')
        if 'backup_receipt' in result:
            directory = local_path(result.get('directory', ''))
            if scope.output_root is None or not directory.is_relative_to(local_path(scope.output_root)):
                raise PermissionError('The completed backup is outside the approved output directory.')
            verify_backup_receipt(directory, result['backup_receipt'], max_bytes=scope.max_bytes,
                                  max_files=scope.max_files, cancelled=cancelled)
        if checkpoint is not None and 'transcription_export' in checkpoint['intent']:
            from .transcription import verify_completed
            verify_completed(self, checkpoint['intent'], result, scope, cancelled)

    def run(self, identity, *, cancelled=lambda: False, content_cancelled=None,
            progress=None, _schedule_ticket=None, _resume=False):
        from ..audio.media_conversion import _cancellation_queries
        _, content_cancelled = _cancellation_queries(cancelled, content_cancelled)
        with self.store.lock(identity):
            record, plan = self._load(identity)
            from .scheduling import prepare_run, settle_run
            prepare_run(self, record, _schedule_ticket)
            if _resume:
                # Only the admitted execution may release its previous Stop.
                # A concurrent or invalid Resume must not clear the active
                # owner's durable pause/cancel request before lock admission.
                self.store.clear_control(identity)
            # Integer high-resolution time avoids a same-tick admission on
            # Windows and float rounding of very small explicit budgets. Round
            # down: a sub-nanosecond allowance cannot authorize a new step.
            numerator, denominator = plan.scope.max_seconds.as_integer_ratio()
            deadline = perf_counter_ns() + numerator * 1_000_000_000 // denominator
            def content_stopped():
                # Only known pure queries and this execution's own controls may
                # run inside the canonical media content-validation fence.
                return (bool(content_cancelled()) or perf_counter_ns() >= deadline
                        or self.store.control(identity) != 'run')
            def stopped():
                return bool(cancelled()) or content_stopped()
            def collect_artifacts(result, scope, cancelled):
                return self._artifacts(result, scope, cancelled, content_cancelled=content_stopped)
            def persist():
                self.store.save(record)
            if record['status'] == 'complete' and record.get('schedule', {}).get('state') == 'complete':
                # A completed one-shot schedule is historical evidence. Verify
                # current output bytes under this same job lock without first
                # publishing an impossible running-job/complete-schedule pair.
                # Failure is an explicit verification error, never a new run.
                for checkpoint in record['steps']:
                    if stopped():
                        raise InterruptedError('Completed schedule verification stopped; the saved result is retained.')
                    if record['workspace']:
                        with self.app.read(record['workspace']):
                            pass
                    self._verify_completed(checkpoint['result'], plan.scope, stopped, checkpoint=checkpoint,
                                           content_cancelled=content_stopped)
                if progress:
                    progress(len(plan.steps), len(plan.steps), 'complete')
                return self._report(record)
            record['status'] = 'running'
            record['message'] = ''
            persist()
            try:
                for index, (step, checkpoint) in enumerate(zip(plan.steps, record['steps'])):
                    if stopped():
                        raise InterruptedError('Assistant job stopped; completed steps are preserved.')
                    if record['workspace']:
                        with self.app.read(record['workspace']):
                            pass
                    if checkpoint['status'] == 'complete' or (checkpoint['status'] == 'failed'
                            and checkpoint['result'] is not None):
                        # Older versions marked a completed step failed when receipt
                        # verification stopped. Such retained results are verification-
                        # only: never dispatch them again, even after repeated Resume.
                        try:
                            self._verify_completed(checkpoint['result'], plan.scope, stopped, checkpoint=checkpoint,
                                                   content_cancelled=content_stopped)
                        except InterruptedError:
                            raise
                        except Exception as exc:
                            if stopped():
                                raise InterruptedError('Completed verification stopped; its receipt is retained.') from exc
                            raise PermissionError('A previously completed step could not be verified; '
                                'its receipt is retained. Restore the original output before resuming. '
                                + str(exc)) from exc
                        if checkpoint['status'] != 'complete':
                            checkpoint['status'] = 'complete'
                            checkpoint['message'] = ''
                            persist()
                        continue
                    if checkpoint['result'] is not None:
                        raise PermissionError('An unfinished step already has a result. Review the saved job.')
                    checkpoint['status'] = 'running'
                    checkpoint['message'] = ''
                    persist()
                    if progress:
                        progress(index, len(plan.steps), step.tool)
                    if stopped():
                        raise InterruptedError('Assistant job stopped before dispatch; completed steps are preserved.')
                    accepts_content_query = step.tool == 'library.backup'
                    if step.tool == 'audio.produce':
                        from .production import LocalProduction
                        accepts_content_query = (isinstance(getattr(self, 'production', None), LocalProduction)
                            and type(self.production).__call__ is LocalProduction.__call__)
                    execution_options = ({'content_cancelled': content_stopped}
                                         if accepts_content_query else {})
                    result = self._execute(step, plan.scope, record, checkpoint, persist,
                                           stopped, progress, index, **execution_options)
                    result = _plain(result)
                    if not isinstance(result, dict):
                        raise RuntimeError('Tool returned an invalid result.')
                    if step.tool == 'audio.produce' and '_renderer_receipts' in result:
                        from .render_receipt import bind_render_receipts
                        expected = result.pop('_renderer_receipts')
                        result['artifacts'] = bind_render_receipts(
                            result, expected, plan.scope, stopped, collect_artifacts)
                    elif (isinstance(result.get('artifacts', []), (list, tuple))
                          and not result.get('artifacts', [])):
                        # A successfully returned local operation with no files has
                        # no further artifact I/O to cancel. Record its result before
                        # applying Stop/deadline to admission of the next operation.
                        result['artifacts'] = []
                    else:
                        result['artifacts'] = collect_artifacts(result, plan.scope, stopped)
                    checkpoint['result'] = result
                    checkpoint['status'] = 'complete'
                    persist()
                record['status'] = 'complete'
                record['message'] = 'All selected operations completed and returned artifacts were verified.'
            except InterruptedError as exc:
                command = self.store.control(identity)
                record['status'] = 'cancelled' if command == 'cancel' else 'paused'
                record['message'] = ('The selected time allowance expired. Completed steps and retained inputs are available for resume.'
                    if command == 'run' and perf_counter_ns() >= deadline and not cancelled() else str(exc))
            except Exception as exc:
                record['status'] = 'attention' if isinstance(exc, (FileExistsError, PermissionError)) else 'failed'
                # No credentials enter local tools or exceptions; remote adapters redact separately.
                record['message'] = str(exc)[:2000]
                for checkpoint in record['steps']:
                    if checkpoint['status'] == 'running' and checkpoint['result'] is None:
                        checkpoint['status'] = 'failed'
                        checkpoint['message'] = record['message']
            settle_run(record, _schedule_ticket)
            persist()
            if progress:
                progress(sum(s['status'] == 'complete' for s in record['steps']), len(plan.steps), record['status'])
            return self._report(record)

    def _input_files(self, path, scope, cancelled):
        accepted = []
        total = 0
        # The shared intake registry includes additional document formats when
        # that component is installed. There is no independent suffix catalogue.
        from ..ingest.retained_assets import SUFFIXES
        suffixes = set(SUFFIXES.values())
        try:
            from ..extract.document_formats import FORMAT_BY_SUFFIX
        except ModuleNotFoundError as exc:
            if exc.name != 'carr_library.extract.document_formats':
                raise
        else:
            suffixes.update(FORMAT_BY_SUFFIX)
        def add(candidate):
            nonlocal total
            candidate = scope.input(candidate)
            if candidate.suffix.lower() not in suffixes:
                return
            size = regular(candidate).st_size
            total += size
            if total > scope.max_bytes or len(accepted) >= scope.max_files:
                raise ValueError('Import exceeds the selected file or byte budget; narrow the folder or raise its explicit budget.')
            accepted.append(candidate)
        if path.is_file():
            add(path)
        else:
            for directory, dirs, files in os.walk(path, followlinks=False):
                if cancelled():
                    raise InterruptedError('Folder scan stopped.')
                scope.input(directory)
                for name in dirs:
                    scope.input(Path(directory) / name)
                for name in sorted(files):
                    if cancelled():
                        raise InterruptedError('Folder scan stopped.')
                    add(Path(directory) / name)
        if not accepted:
            raise ValueError('No supported local document files were found in the selected scope.')
        return tuple(sorted(accepted))

    def _execute(self, step, scope, record, checkpoint, persist, cancelled, progress, index,
                 *, content_cancelled=None):
        args = step.arguments
        workspace = record['workspace']
        intent = checkpoint['intent']
        if step.tool == 'audio.transcribe':
            from .transcription import execute
            return execute(self, step, scope, record, checkpoint, persist, cancelled, progress, index)
        if step.tool in LOCAL_TOOLS:
            return execute_local(self, step, scope, workspace=workspace, cancelled=cancelled)
        if step.tool == 'library.create':
            from ..application import _name
            from ..catalog.membership import _metadata
            identity = uuid5(NAMESPACE_URL, 'carr-assistant:' + record['id'] + ':library').hex
            name = _name(args['name'])
            description = _metadata(args.get('description', '')) or ''
            # Same application-authorized transaction and invariants as create_workspace,
            # with a deterministic identity to close the action/checkpoint crash window.
            with self.app.write() as db:
                row = db.execute('SELECT name,description,archived FROM workspace_meta WHERE workspace=?', (identity,)).fetchone()
                if row is None:
                    db.execute('INSERT INTO workspace(id) VALUES(?)', (identity,))
                    db.execute('INSERT INTO workspace_meta(workspace,name,description,archived) VALUES(?,?,?,0)',
                               (identity, name, description))
                elif tuple(row) != (name, description, 0):
                    raise ValueError('The previously created library changed; review this job.')
            record['workspace'] = identity
            persist()
            return {'workspace': identity, 'name': name}
        if step.tool == 'library.list':
            if scope.workspace_id:
                return {'libraries': [_plain(x) for x in self.app.workspaces() if x.id == scope.workspace_id]}
            return {'libraries': [_plain(x) for x in self.app.workspaces()]}
        if step.tool == 'library.catalog':
            rows = self.app.browse(workspace, **args)
            return {'books': _plain(rows), 'next_after': rows[-1].edition_id if rows else None}
        if step.tool.startswith('library.import'):
            path = scope.input(args['path'])
            if 'batch' not in intent:
                files = self._input_files(path, scope, cancelled)
                batch = self.app.plan_import_batch(workspace, files, recursive=False, cancelled=cancelled)
                intent['batch'] = batch['batch_id']
                persist()
            # A checkpoint may name an existing queue, but it may never enlarge
            # the file/folder authorization of the original reviewed plan.
            saved_batch = self.app.import_batch(workspace, intent['batch'])
            if len(saved_batch['rows']) > scope.max_files:
                raise PermissionError('The resumed queue exceeds this plan\'s file budget.')
            size = 0
            for row in saved_batch['rows']:
                source = scope.input(row['source'])
                if source != path and (not path.is_dir() or not source.is_relative_to(path)):
                    raise PermissionError('The resumed import queue contains a file outside the selected input.')
                manifest = row.get('manifest')
                if manifest:
                    size += manifest['size']
            if size > scope.max_bytes:
                raise PermissionError('The resumed queue exceeds this plan\'s byte budget.')
            batch = self.app.run_import_batch(workspace, intent['batch'], cancelled=cancelled,
                                             timeout=min(120.0, scope.max_seconds), retry_failed=True)
            if batch['state'] != 'complete':
                if cancelled():
                    raise InterruptedError('Import paused; its durable queue will resume.')
                raise RuntimeError('Import requires attention in Import Center; no unreviewed text was approved. Batch ' + intent['batch'])
            return {'batch_id': intent['batch'], 'counts': batch['counts'],
                    'editions': [r['edition_id'] for r in batch['rows'] if r['state'] == 'complete']}
        if step.tool == 'library.search':
            try:
                page = self.app.search_page(workspace, cancelled=cancelled,
                                            timeout=min(60.0, scope.max_seconds), **args)
            except TimeoutError as exc:
                # The shared search service reports its cooperative Stop and
                # deadline with TimeoutError. Preserve the assistant's durable
                # pause/Cancel state only when its own stop signal is active.
                if cancelled():
                    raise InterruptedError('Search stopped before its page was published.') from exc
                raise
            notice = ('Search excerpts retain source verification status; '
                      'assistant output does not approve quotations. ')
            notice += ('More sources remain. An empty page does not mean there are no matches. '
                       'To continue, review another library.search step with the same query, '
                       'mode and filters and the returned next_cursor as cursor.'
                       if not page.complete else 'The selected source search is complete.')
            return {'results': _plain(page.results), 'next_cursor': page.next_cursor,
                    'complete': page.complete, 'scanned_segments': page.scanned_segments,
                    'scope_editions': page.scope_editions, 'ordering': page.ordering,
                    'notice': notice}
        if step.tool == 'library.extract':
            from ..reader.reading_desk import ReadingDesk
            desk = ReadingDesk(self.app, workspace, args['edition'], cancelled=cancelled)
            target = scope.output(args['name'])
            target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            local_path(target.parent)
            if target.exists():
                expected = intent.get('sha256')
                if expected and _hash_file(target, cancelled) == expected:
                    return {'artifacts': [str(target)], 'source_revision': desk.revision, 'reading_copy': True}
                raise FileExistsError('The extraction destination exists and is not this completed job output.')
            with NamedTemporaryFile(dir=target.parent, prefix='.assistant-extract-', suffix='.tmp', delete=False) as stream:
                temporary = Path(stream.name)
                try:
                    total = 0
                    for i in range(1, len(desk.pages) + 1):
                        raw = desk.page(i).raw_text.encode('utf-8')
                        total += len(raw) + (2 if i > 1 else 0)
                        if total > scope.max_bytes:
                            raise ValueError('Reading copy exceeds the approved output budget.')
                        if i > 1:
                            stream.write(b'\n\n')
                        stream.write(raw)
                    stream.flush()
                    os.fsync(stream.fileno())
                    intent['sha256'] = _hash_file(temporary, cancelled)
                    persist()
                except BaseException:
                    stream.close()
                    temporary.unlink(missing_ok=True)
                    raise
            try:
                from ..audio.jobs import publish_noreplace
                publish_noreplace(temporary, target, cancelled=cancelled)
            finally:
                temporary.unlink(missing_ok=True)
            return {'artifacts': [str(target)], 'source_revision': desk.revision,
                    'reading_copy': True, 'notice': 'Exact extracted segments joined by blank lines; quotation approval is unchanged.'}
        if step.tool == 'library.backup':
            if not scope.allow_full_backup:
                raise PermissionError('Full-library backup was not authorized.')
            target = scope.output(args['name'])
            if target.exists():
                raise FileExistsError('Backup output already exists. Review its manifest before submitting a new backup.')
            target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            local_path(target.parent)
            # The existing complete backup service owns the database, reader
            # state and future sidecars. Stage its full result and verify every
            # byte before publishing inside the approved output directory.
            with TemporaryDirectory(prefix='.assistant-backup-', dir=target.parent) as temporary:
                staged = Path(temporary) / 'backup'
                if cancelled():
                    raise InterruptedError('Backup cancelled before creation.')
                checksum = self.app.backup(staged, cancelled=cancelled,
                                           content_cancelled=content_cancelled)
                receipt = capture_backup_receipt(staged, checksum, max_bytes=scope.max_bytes,
                    max_files=scope.max_files, cancelled=cancelled)
                if cancelled():
                    raise InterruptedError('Backup cancelled before publication.')
                from ..library_backup import _sync_directory
                target.mkdir(mode=0o700)
                # Exclusive mkdir reserves the new directory; manifest last
                # remains the existing backup service's completion boundary.
                for child in sorted(staged.iterdir()):
                    if child.name != 'manifest.json':
                        child.rename(target / child.name)
                _sync_directory(target)
                (staged / 'manifest.json').rename(target / 'manifest.json')
                _sync_directory(target)
                _sync_directory(target.parent)
            return {'directory': str(target), 'manifest_sha256': checksum,
                    'backup_receipt': receipt.to_dict(),
                    'artifacts': [str(target / 'manifest.json')], 'includes': 'All workspaces in this application data directory'}
        if step.tool == 'audio.produce':
            if self.production is None:
                raise RuntimeError('Audio production is unavailable.')
            settings = dict(args)
            settings['operation_id'] = uuid5(NAMESPACE_URL, 'carr-assistant:' + record['id'] + ':' + str(index)).hex
            settings['_artifact_budget_bytes'] = scope.max_bytes
            def production_progress(message):
                if progress:
                    progress(index, len(record['steps']), message)
            # The shared renderer uses its own cancellation exception so Studio
            # can distinguish interrupted rendering from an ordinary failure.
            # At the assistant boundary retain the resumable job checkpoint.
            from ..audio.jobs import RenderCancelled
            from .production import LocalProduction
            # Only the built-in adapter owns the optional pure-content query.
            # Injected legacy adapters keep their four positional arguments.
            production_options = ({'content_cancelled': content_cancelled}
                if isinstance(self.production, LocalProduction)
                and type(self.production).__call__ is LocalProduction.__call__ else {})
            try:
                result = self.production(settings, local_path(scope.output_root), cancelled,
                                         production_progress, **production_options)
            except RenderCancelled as exc:
                raise InterruptedError(str(exc)) from exc
            if not isinstance(result, dict) or not result.get('artifacts'):
                raise RuntimeError('Audio production did not return completed audio artifacts.')
            return result
        raise ValueError('Unknown assistant tool.')
