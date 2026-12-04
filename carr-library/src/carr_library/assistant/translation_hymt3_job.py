"""One explicit Hy3 job: original-before-send journaling and owned adoption.

The service calls this while holding the existing per-job lock. A saved sent
intent never authorizes another request. Native originals and wire bodies use
the unchanged translation snapshot budget; only this task's temporary originals
are removed after matching atomic job adoption.
"""
from copy import deepcopy
from hashlib import sha256

from .models import canonical
from . import translation_hymt3 as hy
from . import translation_hymt3_evidence as evidence
from .translation_hymt3_runtime import open_runtime
from .translation_state import (HYMT3_RECEIPT_RESERVE, HYMT3_WIRE_RESERVE,
    MAX_OUTPUT_CHARACTERS, approval_from_dict, job_parts, text_hash)
from ..providers import ProviderError, decode_translation_response, translation_request

CLOSED = frozenset(('COMPLETE', 'STOPPED', 'CLOSED_WITH_CALLER_FAILURE'))


def retain_error(primary, later, label):
    if primary is None:
        return later
    hy._secondary(primary, later, label)
    return primary


def save_exact(service, job):
    """Read back the complete persisted job before a following send or release."""
    service.jobs.save(job)
    observed = service.jobs.load(job['id'])
    if canonical(observed) != canonical(job):
        raise ValueError('The persisted machine-draft job differs from its exact atomic publication.')
    return observed


def _request(profile, job, chunk):
    return translation_request(profile, chunk, job['source_language'], job['target_language'],
        glossary=job['glossary'], runtime_binding=job['runtime_binding'])


def _known_unsent(job, operations, request):
    pending = job['pending']
    if pending is None:
        return True
    row = operations.get(pending['operation_id'])
    journal = pending['wire']
    return (row is not None and row == {
        'id': pending['operation_id'], 'job': job['id'], 'state': 'cancelled_before_send',
        'request_hash': request.fingerprint(profile_from(job)),
        'estimate_micros': job['allocations'][pending['index']], 'output_sha256': None}
        and journal['tokenize_response'] is None and journal['completion_request'] is None
        and journal['completion_response'] is None)


def profile_from(job):
    from ..providers import ProviderProfile
    return ProviderProfile.from_dict(job['profile'])


def _prior_runtime_checks(job):
    by_id = {entry['originals']['id']: entry['originals'] for entry in job['runtime_attempts']}
    if any(record['status'] == 'PENDING'
           or record['metadata'].get('owned_family_settled') is not True for record in by_id.values()):
        raise ProviderError('A previous owned runtime has unresolved original evidence. '
            'Inspect the saved evidence directory; it was not started again.')
    for row in job['receipts']:
        if row['operation_id'] is not None and by_id[row['runtime_attempt']]['status'] not in CLOSED:
            raise ProviderError('A prior machine chunk lacks fully closed runtime originals. '
                'The original text and machine receipt remain available; no request was repeated.')


def resume_owned(service, job, *, cancelled=lambda: False, progress=lambda *args: None):
    profile = service._binding(job)
    operations = service._operations(job)
    service._check_receipts(job, operations)
    _prior_runtime_checks(job)
    rows = service._local_catalog(job, profile)
    service._check_local_receipt_directions(job, rows)
    parts, mask = job_parts(job)
    previous_unsent = None
    if job['pending'] is not None:
        request = _request(profile, job, parts[job['pending']['index']])
        if not _known_unsent(job, operations, request):
            raise ProviderError('The original two-wire operation is sent, uncertain or lacks its exact '
                'output checkpoint. Review the retained originals; it was not replayed.')
        # Only an exact ledger-declared unsent operation has no received body.
        # The explicit Resume action may replace that unsent intent.
        previous_unsent = deepcopy(job['pending'])
        job['pending'] = None
    if len(job['receipts']) == len(parts):
        job.update(status='complete', wire_reserve='')
        save_exact(service, job)
        return service._summary(job)
    if cancelled():
        job.update(status='attention' if previous_unsent is not None else 'paused',
                   pending=previous_unsent, wire_reserve='')
        save_exact(service, job)
        return service._summary(job)
    approval = approval_from_dict(job['approval'])
    runtime = open_runtime(service.root, job['runtime_binding'], cancelled=cancelled, progress=progress)
    attempt = evidence.padded(deepcopy(runtime.originals))
    job['runtime_attempts'].append(attempt)
    # The owned location is durable before model hash, process or wire admission.
    job.update(status='running', wire_reserve='0' * HYMT3_WIRE_RESERVE)
    try:
        save_exact(service, job)  # locked64MiB accounting reserves both complete envelopes
    except BaseException as first:
        # The runtime context has not been entered: no reader, model, process
        # or wire was admitted. Retain that exact failed publication separately.
        try:
            record = evidence.completed(attempt['originals'],
                metadata={'owned_family_settled': True, 'native_admitted': False,
                          'launch_attempted': False},
                before=dict.fromkeys(evidence.KINDS), final=dict.fromkeys(evidence.KINDS),
                failure=type(first).__name__)
            attempt.update(originals=record, padding='')
            job.update(status='attention', pending=previous_unsent, wire_reserve='')
            save_exact(service, job)
        except BaseException as later:
            retain_error(first, later, 'Could not retain the unsent runtime admission failure')
        raise
    primary, last_wire, gateway_entered = None, None, False
    try:
        with runtime as context:
            for index in range(len(job['receipts']), len(parts)):
                runtime.checkpoint()
                chunk = parts[index]
                if mask[index]:
                    service._verify_structure_sources(job.get('structure'), cancelled=runtime.checkpoint)
                    profile = service._binding(job)
                    service._local_catalog(job, profile)
                    request = _request(profile, job, chunk)
                    if not job['wire_reserve']:
                        job['wire_reserve'] = '0' * HYMT3_WIRE_RESERVE
                        save_exact(service, job)  # capacity refusal precedes the next send
                    journal = hy.new_journal(profile_sha256=profile.fingerprint,
                        request_sha256=request.fingerprint(profile), binding=context.binding,
                        metadata=context.metadata, text=chunk, source=job['source_language'],
                        target=job['target_language'])
                    operation = job['id'] + '_' + str(index)
                    reserved_size = len(canonical(job).encode('utf-8'))
                    gateway_entered, last_wire = False, None
                    job['pending'] = {'index': index, 'operation_id': operation,
                        **hy.padded_journal(journal), 'receipt_reserve': '0' * HYMT3_RECEIPT_RESERVE,
                        'settled': False, 'runtime_attempt': runtime.identity}
                    job['wire_reserve'] = ''
                    if len(canonical(job).encode('utf-8')) > reserved_size:
                        raise ValueError('The complete encoded intent exceeds its pre-send wire reservation.')
                    save_exact(service, job)

                    def retain(journal):
                        nonlocal last_wire
                        last_wire = deepcopy(journal)
                        job['pending'].update(hy.padded_journal(journal))
                        runtime.retain_wire(journal,
                            lambda: save_exact(service, job)['pending']['wire'])

                    runtime.checkpoint()
                    gateway_entered = True
                    raw = service.gateway.perform(profile, request, approval=approval,
                        operation_id=operation, estimated_micros=job['allocations'][index],
                        cancelled=runtime.checkpoint, local_context=context, retain_original=retain)
                    result = decode_translation_response(request, raw, profile=profile)
                    row = {'index': index, 'source_sha256': text_hash(chunk),
                        'text': result['text'], 'translation_sha256': text_hash(result['text']),
                        'detected_source': result['detected_source'], 'operation_id': operation,
                        'request_hash': request.fingerprint(profile), 'response_sha256': sha256(raw).hexdigest(),
                        'originals': result['originals'], 'runtime_attempt': runtime.identity}
                    # Replacing pending by null costs four bytes; appending to
                    # a nonempty receipt array also costs its comma.
                    receipt_size = len(canonical(row).encode('utf-8')) + 4 + bool(job['receipts'])
                    if receipt_size > len(canonical(job['pending']).encode('utf-8')):
                        raise ValueError('The original machine receipt exceeds its pre-send reservation.')
                else:
                    row = {'index': index, 'source_sha256': text_hash(chunk), 'text': chunk,
                        'translation_sha256': text_hash(chunk), 'detected_source': None,
                        'operation_id': None, 'request_hash': None, 'response_sha256': None,
                        'originals': None, 'runtime_attempt': None}
                if sum(len(item['text']) for item in job['receipts']) + len(row['text']) > MAX_OUTPUT_CHARACTERS:
                    raise ValueError('Machine output exceeds the unchanged translation job budget.')
                job['receipts'].append(row)
                job['pending'] = None
                save_exact(service, job)  # exact wire receipt before progress or Stop
                if previous_unsent is not None and index == previous_unsent['index']:
                    previous_unsent = None  # its replacement receipt is now durably adopted
                try:
                    progress(index + 1, len(parts), 'Saved machine-draft chunks; human review is still required')
                except Exception:
                    pass
    except BaseException as exc:
        primary = exc

    # The actual owner never leaves this scope before positive family settlement.
    if runtime.settled is not True:
        error = RuntimeError('The exact native owner has not confirmed whole-family settlement.')
        if primary is not None:
            hy._secondary(primary, error, 'Runtime ownership still pending')
            raise primary.with_traceback(primary.__traceback__)
        raise error

    adopted = False
    try:
        evidence.validate(runtime.originals)
        if runtime.originals['status'] == 'PENDING':
            raise ValueError('The owned runtime did not retain a settled original record.')
        attempt['originals'] = deepcopy(runtime.originals)
        attempt['padding'] = ''
        job['wire_reserve'] = ''
        if not gateway_entered and last_wire is None:
            # A previously proven unsent ledger row still exists. Restore its
            # original binding if this new owner failed before gateway entry.
            job['pending'] = previous_unsent
        elif job['pending'] is not None:
            job['pending'].update(settled=True, padding='', receipt_reserve='')
        job['status'] = 'attention' if primary is not None or job['pending'] is not None else 'paused'
        persisted = save_exact(service, job)
        adopted_originals = next(entry['originals'] for entry in persisted['runtime_attempts']
                                 if entry['originals']['id'] == runtime.identity)
        runtime.adopt(adopted_originals=adopted_originals, wire_originals=last_wire)
        adopted = True
    except BaseException as exc:
        primary = retain_error(primary, exc, 'Could not adopt the original owned-runtime evidence')

    if primary is None:
        job['status'] = 'complete'
        save_exact(service, job)
        return service._summary(job)

    stopped = (adopted and runtime.originals['status'] == 'STOPPED'
               and type(primary).__name__ in ('InterruptedError', 'ResourceCancelled')
               and job['pending'] is None)
    try:
        job['status'] = 'paused' if stopped else 'attention'
        save_exact(service, job)
    except BaseException as later:
        primary = retain_error(primary, later, 'Could not retain machine-draft attention state')
        stopped = False
    if stopped:
        return service._summary(job)
    raise primary.with_traceback(primary.__traceback__)
