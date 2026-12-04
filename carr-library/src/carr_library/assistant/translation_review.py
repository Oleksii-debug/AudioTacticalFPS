"""Machine-translation reading copies with an immutable source and job binding.

The translation job remains the authority for the original machine receipts.
Opening or editing this separate reading copy does not approve their meaning,
grant quotation authority, or create permission to call a provider again.
"""
from dataclasses import dataclass
from hashlib import sha256
import re

from .models import canonical
from .translation_state import validate_translation_job
from ..reader.narration import NarrationProject, new_project, revise


@dataclass(frozen=True)
class TranslationReadingDraft:
    job_id: str
    job_sha256: str
    source_sha256: str
    machine_sha256: str
    project: NarrationProject

    @property
    def semantic_approval(self):
        return False

    @property
    def quotation_authority(self):
        return False


def job_digest(job):
    """Bind the complete saved logical job, including every original receipt."""
    return sha256(canonical(job).encode('utf-8')).hexdigest()


def _cancel(cancelled):
    if cancelled():
        raise InterruptedError('Translation reading-copy preparation cancelled.')


def reading_draft(job, *, expected_job_sha256=None, cancelled=lambda: False):
    """Create a distinct unsaved reading project; never mutate the input job."""
    _cancel(cancelled)
    validate_translation_job(job)
    digest = job_digest(job)
    if expected_job_sha256 is not None:
        if (type(expected_job_sha256) is not str
                or not re.fullmatch('[0-9a-f]{64}', expected_job_sha256)):
            raise ValueError('An exact reviewed translation job digest is required.')
        if digest != expected_job_sha256:
            raise PermissionError('The displayed translation job changed. Open its current result before reviewing it.')
    if job['status'] != 'complete':
        raise ValueError('Finish every translation chunk before opening a reading copy.')
    _cancel(cancelled)
    machine = ''.join(row['text'] for row in job['receipts'])
    # Existing reading-project limits apply independently of translation storage.
    # This may refuse a large completed job; its original receipts remain intact.
    project = new_project(job['source_text'], title=job['title'][:200])
    project = revise(project, machine,
                     label='Unreviewed machine translation; job ' + job['id'] + '; checkpoint ' + digest)
    machine_digest = sha256(machine.encode('utf-8')).hexdigest()
    _cancel(cancelled)
    return TranslationReadingDraft(
        job['id'], digest, job['source_sha256'], machine_digest, project)
