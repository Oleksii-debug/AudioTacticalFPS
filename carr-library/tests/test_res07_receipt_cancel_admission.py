"""Cooperative cancellation around the existing byte-bound receipt verifier."""
import pytest
from carr_library import transcription_receipt as receipt
from tests.test_transcription_receipt import SyntheticJob


def test_raised_interruption_preserves_its_control_flow(tmp_path):
    job = SyntheticJob(tmp_path)
    def interrupted():
        raise InterruptedError('Owner lease stopped')
    with pytest.raises(InterruptedError, match='Owner lease stopped'):
        job.verify(cancelled=interrupted)


@pytest.mark.parametrize('bad', [None, 0, 'true', [], object()])
def test_non_boolean_cancellation_is_still_refused(tmp_path, bad):
    job = SyntheticJob(tmp_path)
    with pytest.raises(receipt.TranscriptionReceiptError, match='must be boolean'):
        job.verify(cancelled=lambda: bad)


def test_unexpected_callback_error_still_has_neutral_diagnostic(tmp_path):
    job = SyntheticJob(tmp_path)
    def unavailable():
        raise RuntimeError('private-path-test')
    with pytest.raises(receipt.TranscriptionReceiptError, match='state is unavailable') as exc:
        job.verify(cancelled=unavailable)
    assert 'private-path-test' not in str(exc.value)


@pytest.mark.parametrize('boundary', ['job-directory', 'config-snapshot', 'first-folder',
                                     'last-input', 'receipt-snapshot', 'payload-digest',
                                     'first-effective-setting', 'last-output'])
def test_stop_blocks_next_admission_boundary(tmp_path, monkeypatch, boundary):
    job = SyntheticJob(tmp_path)
    stopping = False
    unexpected = []
    counters = {'effective': 0}
    for name in ('_directory', '_json_snapshot', '_verify_file', 'validate_settings', 'digest', 'Counter'):
        original = getattr(receipt, name)
        def observe(*args, _name=name, _original=original, **kwargs):
            nonlocal stopping
            if stopping:
                unexpected.append(_name)
            result = _original(*args, **kwargs)
            if _name == 'validate_settings':
                counters['effective'] += 1
            hit = (
                boundary == 'job-directory' and _name == '_directory' and args[1] == 'job directory'
                or boundary == 'config-snapshot' and _name == '_json_snapshot' and args[1] == 'job configuration'
                or boundary == 'first-folder' and _name == '_directory' and args[0] == str(job.folders[0])
                or boundary == 'last-input' and _name == '_verify_file' and args[0] == job.input_paths[-1]
                or boundary == 'receipt-snapshot' and _name == '_json_snapshot' and args[1] == 'completion receipt'
                or boundary == 'payload-digest' and _name == 'digest'
                or boundary == 'first-effective-setting' and _name == 'validate_settings' and counters['effective'] == 2
                or boundary == 'last-output' and _name == '_verify_file' and args[0] == job.output_paths[-1]
            )
            if hit:
                stopping = True
            return result
        monkeypatch.setattr(receipt, name, observe)
    with pytest.raises(InterruptedError, match='cancelled'):
        job.verify(cancelled=lambda: stopping)
    assert stopping
    assert unexpected == []
    assert job.receipt_path.exists()
    assert all(path.exists() for path in job.input_paths + job.output_paths)
