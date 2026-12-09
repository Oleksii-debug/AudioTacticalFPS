"""Read-only snapshots of completed local assistant results for Audio Studio."""
import json


def studio_results(report):
    """Keep an immutable, type-sensitive snapshot rather than live result dicts."""
    if (report.status != 'complete' or report.completed != report.total
            or len(report.results) != report.total):
        return ()
    return tuple((index, report.id, json.dumps(row, ensure_ascii=False,
                 sort_keys=True, separators=(',', ':'), allow_nan=False))
                 for index, row in enumerate(report.results, 1)
                 if type(row) is dict and 'production_plan' in row)


def current_studio_result(service, captured, selected, *, cancelled=lambda: False):
    """Re-read the job on the existing worker; do not approve or resume it."""
    if cancelled():
        raise InterruptedError('Studio result review stopped.')
    if type(selected) is not int or not 0 <= selected < len(captured):
        raise ValueError('Choose a completed audio plan.')
    _, job_id, encoded = captured[selected]
    current = studio_results(service.get(job_id))
    if cancelled():
        raise InterruptedError('Studio result review stopped.')
    # The final cancellation probe can return False after the saved job or
    # its approved paths changed. Re-read all selectable audio rows after
    # that probe, without another external callback before returning.
    # This is a read-only boundary check, not an atomic job/UI transaction.
    if current != captured or studio_results(service.get(job_id)) != captured:
        raise ValueError('The saved audio result changed or needs attention. Select the current job again.')
    return json.loads(encoded)
