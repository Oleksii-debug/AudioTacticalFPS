"""Explicit Google and selected loopback translation through the shared gateway.

Source text is immutable; accepted chunks survive restart. A durable request
intent precedes each call. A lost ledger, uncertain charge or missing paid
output blocks resubmission instead of recreating remote authority.
"""
from dataclasses import asdict
from decimal import Decimal, InvalidOperation, ROUND_UP
from hashlib import sha256
import json
import re
import stat
from pathlib import Path
from uuid import uuid4

from .models import canonical, local_path
from .state import now, read_json, regular
from .translation_state import (
    ADVANCED_CACHE_SCHEMA, ADVANCED_SCHEMA, CACHE_SCHEMA, LOCAL_CACHE_SCHEMA, LOCAL_SCHEMA, MAX_CACHE_BYTES,
    QWEN_SCHEMA, QWEN_CACHE_SCHEMA, HYMT_SCHEMA, HYMT_MODEL, HYMT_NEW_CONTEXT_SCHEMA, HYMT_CONTEXT_SCHEMAS, HYMT_TERMINOLOGY_SCHEMA, profile_splitter, job_splitter,
    terminology_inventory, job_request_options, job_section_boundaries, output_increment,
    MAX_OUTPUT_CHARACTERS, SCHEMA, STRUCTURED_SCHEMA, TranslationStore, job_parts, is_advanced_job, is_hymt_job,
    allocations, approval_from_dict, rendered_translation, split_text, text_hash, validate_language_cache)
from .translation_structure import parts_and_mask, structure_hash, validate_structure, export_structure
from ..ingest.writer_guard import exclusive_writer
from ..providers import (
    BudgetLedger, GoogleTranslationRequest, JobApproval, ProfileStore, ProviderError,
    ProviderGateway, ProviderProfile, GOOGLE_TRANSLATION_ENDPOINT,
    GOOGLE_TRANSLATION_PROVIDERS, TRANSLATION_PROVIDERS, LOCAL_TRANSLATION_PROVIDER,
    LOCAL_TRANSLATION_PROVIDERS, QWEN_TRANSLATION_PROVIDER,
    decode_translation_response, decoded_translation_sha256, translation_request)
from ..reader.narration_text import NarrationDraft
from ..audio.jobs import file_identity, regular_file, verified_reader
from ..research.export_file import ExportDestination, _destination, _file_state, _filename, write_export

ENDPOINT = GOOGLE_TRANSLATION_ENDPOINT


def _local_structure(profile, value, structure):
    if isinstance(profile, ProviderProfile) and profile.provider in LOCAL_TRANSLATION_PROVIDERS and structure is None:
        from .translation_structure import capture_text
        return capture_text(value)
    return structure


def _cache_schema(profile):
    return (QWEN_CACHE_SCHEMA if profile.provider == QWEN_TRANSLATION_PROVIDER else
            LOCAL_CACHE_SCHEMA if profile.provider == LOCAL_TRANSLATION_PROVIDER else
            ADVANCED_CACHE_SCHEMA if profile.provider == 'google-translation-v3' else CACHE_SCHEMA)


def _review_parts(profile, value, structure, background, terminology):
    if terminology is not None and background is not None:
        raise ValueError('Review terminology or background separately.')
    schema = (HYMT_TERMINOLOGY_SCHEMA if terminology is not None else
              HYMT_NEW_CONTEXT_SCHEMA if background is not None else None)
    parts, mask = parts_and_mask(value, structure, splitter=profile_splitter(
        profile.provider, profile.model, schema=schema))
    if terminology is not None:
        terminology = terminology_inventory(parts, mask, terminology)
    return parts, mask, terminology


def _review_options(background, terminology, index):
    if terminology is not None:
        item = terminology[index]
        return {'terms': None if item is None else tuple(tuple(pair) for pair in item)}
    return {'background': background}


def terminology_fragments(profile, value, *, structure=None):
    """Local-only exact indexed source fragments for explicit term review."""
    structure = _local_structure(profile, value, structure)
    parts, mask = parts_and_mask(value, structure, splitter=profile_splitter(
        profile.provider, profile.model, schema=HYMT_TERMINOLOGY_SCHEMA))
    return [{'index': i, 'text': part, 'source_sha256': text_hash(part), 'translatable': remote}
            for i, (part, remote) in enumerate(zip(parts, mask))]


def translation_approval(profile, value, source, target, budget_micros, *, glossary='', structure=None, background=None, terminology=None):
    """Only call after the user reviews these exact data and integer USD bound."""
    if not isinstance(profile, ProviderProfile) or profile.provider not in TRANSLATION_PROVIDERS:
        raise ValueError('Choose an installed translation adapter and explicit connection profile.')
    local = profile.provider in LOCAL_TRANSLATION_PROVIDERS
    if local and (type(budget_micros) is not int or budget_micros != 0):
        raise ValueError('The local translator uses zero remote reservation; enter a zero budget.')
    structure = _local_structure(profile, value, structure)
    parts, mask, terminology = _review_parts(profile, value, structure, background, terminology)
    hashes = tuple(translation_request(profile, part, source, target, glossary=glossary,
                   **_review_options(background, terminology, index)).fingerprint(profile)
                   for index, (part, remote) in enumerate(zip(parts, mask)) if remote)
    return JobApproval(uuid4().hex, profile.fingerprint, hashes,
                       budget_micros=budget_micros, max_calls=len(hashes),
                       currency='USD', mode='LOCAL_ONLY' if local else 'APPROVED_REMOTE',
                       allow_loopback=local)


def language_approval(profile):
    request = translation_request(profile, operation='languages')
    return JobApproval(uuid4().hex, profile.fingerprint, (request.fingerprint(profile),),
                       budget_micros=0, max_calls=1, currency='USD',
                       mode='LOCAL_ONLY' if profile.local else 'APPROVED_REMOTE',
                       allow_loopback=profile.local)


def _json_value(value):
    return json.loads(canonical(value))


class TranslationService:
    def __init__(self, library_root, *, gateway=None, profiles=None):
        self.jobs = TranslationStore(library_root)
        self.root, self.directory = self.jobs.root, self.jobs.directory
        self.profiles = profiles or ProfileStore(self.root / 'api-connections.json')
        if Path(self.profiles.path).absolute() != self.root / 'api-connections.json':
            raise ValueError('Translation must use this library\'s existing connection profiles.')
        if gateway is None:
            with exclusive_writer(self.root):
                gateway = ProviderGateway(BudgetLedger(self.root / 'api-operations.sqlite'),
                                          vault=self.profiles.vault)
        if Path(gateway.ledger.path).absolute() != self.root / 'api-operations.sqlite':
            raise ValueError('Translation must use this library\'s existing provider ledger.')
        self.gateway = gateway
        self._ledger_identity()

    def _ledger_identity(self):
        info = regular(self.gateway.ledger.path)
        return [info.st_dev, info.st_ino]

    def available_profiles(self):
        return tuple(profile for profile in self.profiles.profiles()
                     if profile.provider in TRANSLATION_PROVIDERS)

    def _current_profile(self, profile):
        if not isinstance(profile, ProviderProfile) or profile.provider not in TRANSLATION_PROVIDERS:
            raise ValueError('Choose an installed translation adapter and explicit connection profile.')
        current = next((item for item in self.available_profiles() if item.id == profile.id), None)
        if (current is None or current.fingerprint != profile.fingerprint
                or not current.local and not current.credential_ref):
            raise PermissionError('This account changed or was disconnected. Review the current profile before sending text.')
        return current

    def _languages_path(self, profile):
        return self.jobs.cache_path(profile)

    def languages(self, profile):
        self._current_profile(profile)
        path = self._languages_path(profile)
        if not path.exists():
            return ()
        value = validate_language_cache(read_json(path, maximum=MAX_CACHE_BYTES), profile_id=profile.id)
        expected_schema = _cache_schema(profile)
        if (value['profile_fingerprint'] != profile.fingerprint or value['schema'] != expected_schema
                or value['endpoint'] != profile.endpoint or value['model'] != profile.model
                or value['request_hash'] != translation_request(
                    profile, operation='languages').fingerprint(profile)):
            raise ValueError('Explicitly refresh languages for this exact account and model.')
        # A shape-valid historical cache is inspectable by the state/backup
        # validator, but live admission requires the matching completed
        # discovery operation in the current provider ledger. Never refresh
        # implicitly or replay the previous approval to repair this mismatch.
        operation = value['operation_id']
        expected = {'id': operation, 'job': operation, 'state': 'complete',
                    'request_hash': value['request_hash'], 'estimate_micros': 0,
                    'output_sha256': value['response_sha256']}
        if self.gateway.ledger.report(operation) != [expected]:
            raise ValueError('Explicitly refresh languages; the live discovery receipt is missing or changed.')
        return tuple(value['languages'])

    def refresh_languages(self, profile, *, approval, cancelled=lambda: False):
        if cancelled():
            raise InterruptedError('Language inventory refresh cancelled.')
        self._current_profile(profile)
        request = translation_request(profile, operation='languages')
        if (not isinstance(approval, JobApproval) or approval.profile_fingerprint != profile.fingerprint
                or approval.request_hashes != (request.fingerprint(profile),)
                or approval.max_calls != 1 or approval.budget_micros != 0
                or approval.currency != 'USD'
                or approval.mode != ('LOCAL_ONLY' if profile.local else 'APPROVED_REMOTE')
                or approval.allow_loopback is not profile.local
                or not re.fullmatch('[0-9a-f]{32}', approval.job_id)):
            raise PermissionError('Approve only this account\'s supported-language query; no selected text is sent.')
        def admit():
            if cancelled():
                raise InterruptedError('Language inventory refresh cancelled.')
            self._current_profile(profile)
            if cancelled():
                raise InterruptedError('Language inventory refresh cancelled.')

        admit()
        raw = self.gateway.perform(profile, request, approval=approval, operation_id=approval.job_id,
                                   estimated_micros=0, cancelled=cancelled)
        if cancelled():
            raise InterruptedError('Language inventory refresh cancelled.')
        rows = decode_translation_response(request, raw, profile=profile)['languages']
        schema = _cache_schema(profile)
        value = {'schema': schema, 'profile_id': profile.id,
            'profile_fingerprint': profile.fingerprint, 'endpoint': profile.endpoint, 'model': profile.model,
            'fetched_at': now(), 'languages': rows, 'languages_sha256': text_hash(canonical(rows)),
            'operation_id': approval.job_id, 'request_hash': request.fingerprint(profile),
            'response_sha256': sha256(raw).hexdigest()}
        self.jobs.save_cache(profile, value, before_publish=admit)
        return tuple(rows)

    def preview(self, profile, value, source, target, *, rate_per_million=None, glossary='', structure=None, background=None, terminology=None):
        self._current_profile(profile)
        structure = _local_structure(profile, value, structure)
        parts, mask, terminology = _review_parts(profile, value, structure, background, terminology)
        billable = sum(len(part) for part, remote in zip(parts, mask) if remote)
        if not any(mask):
            raise ValueError('Choose at least one nonempty translation fragment.')
        for index, (part, remote) in enumerate(zip(parts, mask)):
            if remote:
                translation_request(profile, part, source, target, glossary=glossary,
                                    **_review_options(background, terminology, index))
        context = {'background': background} if background is not None else {}
        if terminology is not None:
            context.update(terminology=terminology, terminology_sha256=text_hash(canonical(terminology)))
        rows = self.languages(profile)
        sources = {row['language'] for row in rows if row.get('source', True)}
        targets = {row['language'] for row in rows if row.get('target', True)}
        if not rows:
            raise ValueError('Explicitly fetch the supported language list before translating.')
        if target not in targets or (source != 'auto' and source not in sources):
            raise ValueError('This source/target pair is not declared supported by this account\'s NMT model.')
        local = profile.provider in LOCAL_TRANSLATION_PROVIDERS
        if local:
            from .translation_local import require_pair
            require_pair(list(rows), source, target)
            if rate_per_million not in (None, ''):
                raise ValueError('The local translator has no remote price; leave the contract price empty.')
        estimate = '0' if local else None
        if rate_per_million not in (None, ''):
            try:
                rate = Decimal(rate_per_million)
                if not rate.is_finite() or not 0 <= rate <= Decimal('1000000'):
                    raise ValueError
                estimate = str((rate * billable / Decimal(1_000_000)).quantize(
                    Decimal('0.000001'), rounding=ROUND_UP))
            except (InvalidOperation, ValueError, TypeError):
                raise ValueError('Enter a finite nonnegative price per million characters in USD.') from None
        return {**context, 'source_sha256': text_hash(value), 'characters': len(value),
            'calls': sum(mask), 'chunks': len(parts), 'billable_characters': billable,
            'structure_sha256': None if structure is None else structure_hash(structure),
            'documents': 1 if structure is None else len(structure['documents']),
            'source': source, 'target': target, 'estimated_cost': estimate,
            'language_catalog_sha256': text_hash(canonical(list(rows))),
            'estimate_basis': ('local endpoint; zero remote reservation, no runtime or quality attestation' if local
                               else 'owner-entered rate; not a provider quote or a provider-enforced spending cap'),
            'glossary': glossary, 'provider': profile.provider, 'endpoint': profile.endpoint, 'model': profile.model,
            'preservation': ('plain-text derivative; original text is retained; document layout and translation quality are not guaranteed'
                if structure is None else 'ordered documents, exact original sections, paragraph boundaries and explicit heading levels; other layout and translation quality are not qualified')}

    def submit(self, profile, value, source, target, *, approval, title='Translation', glossary='',
               structure=None, cancelled=lambda: False, expected_language_catalog_sha256=None, background=None, terminology=None):
        if cancelled():
            raise InterruptedError('Translation preparation cancelled before a job was committed.')
        structure = _local_structure(profile, value, structure)
        if structure is not None:
            structure = _json_value(validate_structure(structure, value))
            self._verify_structure_sources(structure, cancelled=cancelled)
        preview = self.preview(profile, value, source, target, glossary=glossary, structure=structure, background=background, terminology=terminology)
        if (expected_language_catalog_sha256 is not None
                and preview['language_catalog_sha256'] != expected_language_catalog_sha256):
            raise PermissionError('The reviewed translation language inventory changed. Preview it again.')
        if not isinstance(approval, JobApproval):
            raise PermissionError('Review a fresh exact translation approval.')
        parts, mask, terminology = _review_parts(profile, value, structure, background, terminology)
        stamp = now()
        schema = (HYMT_TERMINOLOGY_SCHEMA if terminology is not None else
                  HYMT_NEW_CONTEXT_SCHEMA if background is not None else
                  HYMT_SCHEMA if profile.provider == LOCAL_TRANSLATION_PROVIDER and profile.model == HYMT_MODEL else
                  QWEN_SCHEMA if profile.provider == QWEN_TRANSLATION_PROVIDER else
                  LOCAL_SCHEMA if profile.provider == LOCAL_TRANSLATION_PROVIDER else
                  STRUCTURED_SCHEMA if structure is not None else
                  ADVANCED_SCHEMA if profile.provider == 'google-translation-v3' else SCHEMA)
        job = {'schema': schema, 'id': approval.job_id, 'library_root': str(self.root),
            'ledger_identity': self._ledger_identity(), 'created': stamp, 'updated': stamp, 'status': 'queued',
            'profile': _json_value(asdict(profile)), 'title': title, 'source_text': value,
            'source_sha256': preview['source_sha256'], 'source_language': source, 'target_language': target,
            'language_catalog_sha256': preview['language_catalog_sha256'],
            'approval': _json_value(asdict(approval)), 'allocations': allocations(parts, approval.budget_micros, mask=mask),
            'receipts': [], 'pending': None}
        if schema in HYMT_CONTEXT_SCHEMAS:
            job['background'] = background
        if schema == HYMT_TERMINOLOGY_SCHEMA:
            job['terminology'] = terminology
        if schema in (ADVANCED_SCHEMA, STRUCTURED_SCHEMA, LOCAL_SCHEMA, QWEN_SCHEMA, HYMT_SCHEMA, *HYMT_CONTEXT_SCHEMAS, HYMT_TERMINOLOGY_SCHEMA):
            job['glossary'] = glossary
        if structure is not None:
            job['structure'] = structure
        # Validation proves exact profile/request hashes, call count and budget.
        # It precedes publication and every possible provider call.
        def admit():
            if cancelled():
                raise InterruptedError('Translation preparation cancelled before a job was committed.')

        admit()
        # The store may wait for writers and scan/validate the retained state.
        # A Stop during that work must still prevent first publication.
        self.jobs.save(job, new=True, before_publish=admit)
        return job['id']

    def _verify_structure_sources(self, structure, *, cancelled=lambda: False):
        if structure is None:
            return
        validate_structure(structure, cancelled=cancelled)
        if cancelled():
            raise InterruptedError('Translation source validation cancelled.')
        if any(item['context'] is not None for item in structure['documents']):
            # Never create a new empty source library merely to resume a
            # historical remote approval. Existing source identity is required.
            regular(self.root / 'library.sqlite')
            if cancelled():
                raise InterruptedError('Translation source validation cancelled.')
            from ..application import open_existing_library
            from .translation_structure import validate_current_sources
            library = open_existing_library(self.root, cancelled=cancelled)
            if cancelled():
                raise InterruptedError('Translation source validation cancelled.')
            validate_current_sources(library, structure, cancelled=cancelled)

    def _binding(self, job):
        if job['library_root'] != str(self.root) or job['ledger_identity'] != self._ledger_identity():
            raise PermissionError('The library or provider ledger was moved/restored. Review a new job; saved remote permission was not rebound.')
        profile = self._current_profile(ProviderProfile.from_dict(job['profile']))
        if profile.provider in GOOGLE_TRANSLATION_PROVIDERS:
            # Like the local adapter, remote jobs must not silently use a
            # changed or missing reviewed language inventory on continuation.
            # This reads the existing cache only; no discovery request is sent.
            rows = self.languages(profile)
            if not rows or text_hash(canonical(list(rows))) != job['language_catalog_sha256']:
                raise ValueError('The remote language inventory changed. Review a new translation job.')
            sources = {row['language'] for row in rows if row.get('source', True)}
            targets = {row['language'] for row in rows if row.get('target', True)}
            if (job['target_language'] not in targets or
                    job['source_language'] != 'auto' and job['source_language'] not in sources):
                raise ValueError('The remote language inventory no longer declares this source/target pair.')
        return profile

    def _local_catalog(self, job, profile):
        from .translation_local import require_pair
        rows = list(self.languages(profile))
        if not rows or text_hash(canonical(rows)) != job['language_catalog_sha256']:
            raise ValueError('The local language inventory changed. Review a new translation job.')
        require_pair(rows, job['source_language'], job['target_language'])
        return rows

    def _check_local_receipt_directions(self, job, rows):
        source, target = job['source_language'], job['target_language']
        # The catalog has already passed require_pair and its full shape check.
        # Build once rather than revalidating the entire catalog for every chunk.
        allowed = {row['language'] for row in rows
                   if row['language'] != target and target in row['targets']}
        for receipt in job['receipts']:
            if receipt['operation_id'] is None:
                continue
            detected = receipt['detected_source']
            if (source == 'auto' and detected not in allowed
                    or source != 'auto' and detected is not None):
                raise ValueError('An accepted local receipt does not match the reviewed language direction.')

    def _operations(self, job):
        return {row['id']: row for row in self.gateway.ledger.report(job['id'])}

    def _check_receipts(self, job, operations):
        decoded = self.gateway.ledger.translation_receipts(job['id'])
        bound = set()
        for receipt in job['receipts']:
            if receipt['operation_id'] is None:
                continue
            row = operations.get(receipt['operation_id'])
            if (row is None or row['state'] != 'complete' or row['job'] != job['id']
                    or row['request_hash'] != receipt['request_hash']
                    or row['output_sha256'] != receipt['response_sha256']
                    or row['estimate_micros'] != job['allocations'][receipt['index']]):
                raise PermissionError('Accepted translation receipts disagree with the live provider ledger. No request was repeated.')
            proof = receipt.get('decoded_sha256')
            independent = decoded.get(receipt['operation_id'])
            if proof is not None or independent is not None:
                expected = decoded_translation_sha256(receipt['text'], receipt['detected_source'])
                if proof != expected or independent != expected:
                    raise PermissionError('Decoded translation receipt disagrees with the live provider ledger. No request was repeated.')
                bound.add(receipt['operation_id'])
        # Every operation for this job must have an accepted receipt or the
        # one durable pending intent. Otherwise a lost/stale checkpoint could
        # silently skip an earlier provider call (even with a literal tail).
        expected = {receipt['operation_id'] for receipt in job['receipts']
                    if receipt['operation_id'] is not None}
        if job['pending'] is not None:
            expected.add(job['pending']['operation_id'])
        if set(operations) - expected:
            raise PermissionError('The provider ledger contains untracked translation operations. Review the saved job; no request was repeated.')
        return bound

    def _has_original_ledger(self, job):
        return job['library_root'] == str(self.root) and job['ledger_identity'] == self._ledger_identity()

    @staticmethod
    def _summary(job):
        return {'id': job['id'], 'title': job['title'], 'status': job['status'],
                'completed': len(job['receipts']), 'total': len(job_parts(job)[0]),
                'source': job['source_language'], 'target': job['target_language'],
                'billed_cost': ('zero remote reservation; runtime operating costs not measured'
                                if job['profile']['provider'] in LOCAL_TRANSLATION_PROVIDERS else
                                'unknown; local amounts are reservations only')}

    def resume(self, identity, *, cancelled=lambda: False, progress=lambda *args: None,
               expected_job_sha256=None):
        with self.jobs.lock(identity):
            job = self.jobs.load(identity)
            if expected_job_sha256 is not None and (
                    not isinstance(expected_job_sha256, str)
                    or not re.fullmatch('[0-9a-f]{64}', expected_job_sha256)
                    or sha256(canonical(job).encode('utf-8')).hexdigest() != expected_job_sha256):
                raise PermissionError('The reviewed translation job changed before run. Inspect and approve it again.')
            if job['status'] == 'complete':
                if self._has_original_ledger(job):
                    self._check_receipts(job, self._operations(job))
                return self._summary(job)
            profile = self._binding(job)
            operations = self._operations(job)
            self._check_receipts(job, operations)
            if job['pending'] is not None:
                pending = job['pending']
                row = operations.get(pending['operation_id'])
                index = pending['index']
                expected = translation_request(
                    profile, job_parts(job)[0][index], job['source_language'],
                    job['target_language'], glossary=job.get('glossary', ''),
                    **job_request_options(job, index))
                if (row is None or row['state'] != 'cancelled_before_send' or row['job'] != identity
                        or row['request_hash'] != expected.fingerprint(profile)
                        or row['estimate_micros'] != job['allocations'][index]):
                    raise ProviderError('A previous translation request is unresolved or its paid output is missing. Review the charge; it was not retried.')
            if profile.provider in LOCAL_TRANSLATION_PROVIDERS:
                try:
                    rows = self._local_catalog(job, profile)
                    self._check_local_receipt_directions(job, rows)
                except (ValueError, PermissionError) as exc:
                    # Normal preflight rejection is read-only. If Stop arrived
                    # concurrently, record attention rather than presenting the
                    # invalid reviewed inventory as an ordinary pause. Binding
                    # and ledger admission have already succeeded.
                    if cancelled() and job['status'] != 'attention':
                        job['status'] = 'attention'
                        try:
                            self.jobs.save(job)
                        except Exception as settlement_error:
                            # Keep the original admission rejection observable; a
                            # full disk must not disguise the invalid reviewed inventory.
                            exc.add_note('Could not persist translation attention state: ' + type(settlement_error).__name__)
                    raise
            approval = approval_from_dict(job['approval'])
            parts, mask = job_parts(job)
            job['status'] = 'running'
            self.jobs.save(job)
            try:
                # Stop also applies to preparation of a resumed checkpoint.
                # Settle through the same no-replay path as chunk processing.
                boundaries = job_section_boundaries(job, cancelled=cancelled)
                output_size = 0
                for index, row in enumerate(job['receipts']):
                    if cancelled():
                        raise InterruptedError('Translation checkpoint preparation cancelled.')
                    output_size += output_increment(parts, job['receipts'], index, row['text'], boundaries)
                # A retained prefix can already contain every receipt. No
                # request loop remains to observe Stop after its last increment.
                if cancelled():
                    raise InterruptedError('Translation checkpoint preparation cancelled.')
                for index in range(len(job['receipts']), len(parts)):
                    if cancelled():
                        job['status'] = 'paused'
                        self.jobs.save(job)
                        return self._summary(job)
                    chunk = parts[index]
                    if mask[index]:
                        self._verify_structure_sources(job.get('structure'), cancelled=cancelled)
                        profile = self._binding(job)
                        local_pairs = None
                        if profile.provider in LOCAL_TRANSLATION_PROVIDERS:
                            from .translation_local import require_pair
                            local_pairs = self._local_catalog(job, profile)
                        request = translation_request(profile, chunk, job['source_language'],
                                                      job['target_language'], glossary=job.get('glossary', ''),
                    **job_request_options(job, index))
                        if cancelled():
                            raise InterruptedError('Translation cancelled before request intent.')
                        operation = identity + '_' + str(index)
                        job['pending'] = {'index': index, 'operation_id': operation}
                        self.jobs.save(job)  # Durable intent before reservation, credentials or HTTP.
                        raw = self.gateway.perform(profile, request, approval=approval, operation_id=operation,
                            estimated_micros=job['allocations'][index], cancelled=cancelled)
                        result = decode_translation_response(request, raw, profile=profile)
                        if local_pairs is not None:
                            require_pair(list(local_pairs), job['source_language'], job['target_language'],
                                         detected=result['detected_source'])
                        row = {'index': index, 'source_sha256': text_hash(chunk), 'text': result['text'],
                            'translation_sha256': text_hash(result['text']), 'detected_source': result['detected_source'],
                            'operation_id': operation, 'request_hash': request.fingerprint(profile),
                            'response_sha256': sha256(raw).hexdigest(),
                            'decoded_sha256': decoded_translation_sha256(result['text'], result['detected_source'])}
                    else:
                        row = {'index': index, 'source_sha256': text_hash(chunk), 'text': chunk,
                            'translation_sha256': text_hash(chunk), 'detected_source': None,
                            'operation_id': None, 'request_hash': None, 'response_sha256': None}
                    if is_advanced_job(job):
                        row.update(reported_model=result['reported_model'] if mask[index] else None,
                                   glossary=result['glossary'] if mask[index] else None)
                    output_size += output_increment(parts, job['receipts'], index, row['text'], boundaries)
                    if output_size > MAX_OUTPUT_CHARACTERS:
                        raise ValueError('The accepted output exceeds the translation storage budget. Do not repeat this request.')
                    job['receipts'].append(row)
                    job['pending'] = None
                    self.jobs.save(job)  # Accepted output is durable before cancellation/progress.
                    try:
                        progress(index + 1, len(parts), 'Accepted translation chunks')
                    except Exception:
                        # Observers cannot undo durable accepted output or
                        # manufacture unresolved provider work.
                        pass
                job['status'] = 'complete'
                self.jobs.save(job)
            except BaseException as exc:
                try:
                    pending = job['pending']
                    # Source validation precedes request intent. Cancellation at
                    # that boundary has no uncertain remote work to reconcile.
                    unsent = pending is None
                    if pending is not None and self._ledger_identity() == job['ledger_identity']:
                        row = self._operations(job).get(pending['operation_id'])
                        unsent = row is None or row['state'] == 'cancelled_before_send'
                        if row is None:
                            job['pending'] = None
                    # A concurrent stop signal must not hide a changed source,
                    # invalid inventory or failed checkpoint write. The gateway
                    # reports known-unsent cancellation as ProviderError.
                    stopped = (isinstance(exc, InterruptedError)
                               or pending is not None and isinstance(exc, ProviderError))
                    job['status'] = 'paused' if stopped and cancelled() and unsent else 'attention'
                    self.jobs.save(job)
                except Exception as settlement_error:
                    # A second filesystem/ledger failure must not mask the first.
                    # Keep the last durable intent/receipts; do not retry a request.
                    exc.add_note('Could not settle translation checkpoint: ' + type(settlement_error).__name__)
                else:
                    if job['status'] == 'paused':
                        return self._summary(job)
                raise
            return self._summary(job)

    def charge_report(self, identity):
        job = self.jobs.load(identity)
        if job['library_root'] != str(self.root) or job['ledger_identity'] != self._ledger_identity():
            raise ValueError('The original provider ledger is unavailable; saved receipts remain inspectable offline.')
        return {'job': self._summary(job), 'operations': self.gateway.ledger.report(job['id']),
                'qualification': ('zero remote reservation; local runtime operating costs not measured'
                                  if job['profile']['provider'] in LOCAL_TRANSLATION_PROVIDERS else
                                  'local reservations and response hashes, not independently verified provider bills')}

    def export(self, identity, output, *, cancelled=lambda: False):
        with self.jobs.lock(identity):
            job = self.jobs.load(identity)
            if job['status'] != 'complete':
                raise ValueError('Finish every translation chunk before exporting.')
            if cancelled():
                raise InterruptedError('Translation export cancelled.')
            live = self._has_original_ledger(job)
            bound = self._check_receipts(job, self._operations(job)) if live else set()
            target = local_path(output, must_exist=False)
            _filename(target.name)
            local_path(target.parent)
            conflict = FileExistsError('Choose a new translation export folder.')
            destination = _destination(target, self.root, reject_existing=conflict)
            translated = rendered_translation(job, cancelled=cancelled)
            draft = NarrationDraft(job['source_text'], source_id='translation-source:' + job['source_sha256'])
            draft.replace_range(0, len(draft.text), translated,
                                reason='Machine translation derivative; not a source quotation')
            bilingual = 'MACHINE TRANSLATION DERIVATIVE; NOT SOURCE QUOTATION AUTHORITY\n\n' + '\n\n'.join(
                'ORIGINAL\n' + chunk + '\nTRANSLATION\n' + row['text']
                for chunk, row in zip(job_parts(job)[0], job['receipts']))
            payloads = {'translation.narration.json': canonical(draft.to_dict()) + '\n',
                        'translated.txt': translated, 'original.txt': job['source_text'], 'bilingual.txt': bilingual}
            if job.get('structure') is not None:
                payloads.update(export_structure(job['structure'], job['receipts'], cancelled=cancelled,
                    splitter=job_splitter(job),
                    source_language=job['source_language'], target_language=job['target_language']))
            hashes, sizes = {}, {}
            for name, value in payloads.items():
                if cancelled():
                    raise InterruptedError('Translation export cancelled.')
                encoded = value.encode('utf-8')
                sizes[name] = len(encoded)
                hashes[name] = sha256(encoded).hexdigest()
            report = {'schema': 'carr-translation-export/1', 'job_id': identity,
                'source_sha256': job['source_sha256'], 'source_language': job['source_language'],
                'target_language': job['target_language'], 'provider': job['profile']['provider'],
                'endpoint': job['profile']['endpoint'], 'model': job['profile']['model'],
                'source_is_immutable': True, 'quotation_authority': False,
                'chunk_join_policy': 'restore missing source whitespace at artificial chunk seams; stored receipts unchanged',
                'automated_translation_quality': 'not independently qualified',
                'billed_cost': 'unknown; local amounts are reservations only',
                'chunks': [{key: value for key, value in row.items() if key != 'text'} for row in job['receipts']],
                'decoded_receipt_evidence': [
                    'literal' if row['operation_id'] is None else
                    'ledger-bound' if row['operation_id'] in bound else
                    'legacy-wire-only' if live else
                    'checkpoint-only' if 'decoded_sha256' in row else 'legacy-checkpoint-only'
                    for row in job['receipts']],
                'files': hashes}
            if is_advanced_job(job):
                report.update(schema='carr-translation-export/2', glossary=job['glossary'])
            if job.get('structure') is not None:
                report.update(schema='carr-translation-export/3', structure_sha256=structure_hash(job['structure']),
                    documents=len(job['structure']['documents']), structure_profile='exact-sections-and-heading-levels')
            if job['profile']['provider'] in LOCAL_TRANSLATION_PROVIDERS:
                report.update(schema='carr-translation-export/4',
                    local_runtime_identity='not attested by the local API',
                    local_protocol=('Qwen 2.5 / llama.cpp b6000 native ChatML translation v1; adapter-defined en/uk directions'
                        if job['profile']['provider'] == QWEN_TRANSLATION_PROVIDER else
                        'Hy-MT3 selected loopback /translate; source-only request' if is_hymt_job(job) else
                        'LibreTranslate selected loopback origin; credentials forbidden'),
                    billed_cost='zero remote reservation; runtime operating costs not measured')
            if job['schema'] in HYMT_CONTEXT_SCHEMAS:
                # The exact background remains in the local checkpoint; export
                # records its identity without exposing it as a new document.
                report.update(schema='carr-translation-export/5',
                    local_protocol='Hy-MT3 explicit background /translate-context',
                    background_sha256=text_hash(job['background']))
            if job['schema'] == HYMT_TERMINOLOGY_SCHEMA:
                report.update(schema='carr-translation-export/6',
                    local_protocol='Hy-MT3 explicit per-chunk /translate-terminology-v1',
                    terminology_sha256=text_hash(canonical(job['terminology'])))
            # A provenance manifest is the final complete-export marker.
            marker = 'translation-provenance.json'
            payloads[marker] = canonical(report) + '\n'
            if cancelled():
                raise InterruptedError('Translation export cancelled.')
            _destination(target, self.root, reject_existing=conflict, expected=destination)
            target.mkdir(mode=0o700)  # Exclusive, never reuse an original/prior export folder.
            folder = target.stat()
            folder_identity = (folder.st_dev, folder.st_ino)
            published = {}
            changed = 'The translation export files changed before completion; choose a new folder.'

            def check_folder():
                current = local_path(target)
                info = current.lstat()
                if (current != target or not stat.S_ISDIR(info.st_mode)
                        or (info.st_dev, info.st_ino) != folder_identity):
                    raise ValueError(changed)

            def marker_cancelled():
                # The shared writer polls immediately before publication. A
                # caller's cancellation callback can reenter application code:
                # verify after each false result, with no further caller code
                # during this admission. Never poll again after marker commit.
                if cancelled():
                    return True
                try:
                    check_folder()
                    for name, expected in published.items():
                        path = target / name
                        info = regular_file(path)
                        if _file_state(info) != expected or info.st_size != sizes[name]:
                            raise ValueError(changed)
                        digest, remaining = sha256(), sizes[name]
                        # Reuse the native no-follow reader and exact path/handle
                        # identity checks. Bound reads by this payload's prepared
                        # size, without the unrelated overwrite-approval limits.
                        with verified_reader(path, expected_identity=file_identity(info)) as stream:
                            while remaining:
                                block = stream.read(min(1024 * 1024, remaining))
                                if not block:
                                    raise ValueError(changed)
                                digest.update(block)
                                remaining -= len(block)
                            if stream.read(1) or digest.hexdigest() != hashes[name]:
                                raise ValueError(changed)
                    check_folder()
                    for name, expected in published.items():
                        if _file_state(regular_file(target / name)) != expected:
                            raise ValueError(changed)
                except (OSError, RuntimeError) as error:
                    raise ValueError(changed) from error
                return False

            for name, value in payloads.items():
                path = target / name
                # Bind all create-only writes to the same newly created folder.
                # The shared writer verifies this snapshot before reading or publishing.
                approval = ExportDestination(path, self.root, path, folder_identity, None)
                receipt = write_export(path, value, private_root=self.root,
                    cancelled=marker_cancelled if name == marker else cancelled,
                    require_absent=True, approval=approval)
                if name != marker:
                    try:
                        check_folder()
                        info = regular_file(path)
                        # A reported POSIX staging cleanup failure may leave
                        # its one known hard-link alias. Keep that completed
                        # publication, but admit no other link-count changes.
                        allowed_links = (1, 2) if getattr(receipt, 'cleanup_warning', None) else (1,)
                        if info.st_size != sizes[name] or info.st_nlink not in allowed_links:
                            raise ValueError(changed)
                        published[name] = _file_state(info)
                    except (OSError, RuntimeError) as error:
                        raise ValueError(changed) from error
            return {'status': 'complete', 'path': str(target), 'files': hashes}

    def list(self):
        return tuple(self._summary(self.jobs.load(identity)) for identity in self.jobs.identities())
