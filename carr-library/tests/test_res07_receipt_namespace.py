"""Live/historical result admission must agree on portable names and depth."""
import pytest
from carr_library import transcription_receipt as receipt
from carr_library.transcription_backup import _output_path
from carr_library.transcription_state import relative_path
from tests.test_transcription_receipt import SyntheticJob
from tests.test_res07_receipt_portability import rename_outputs


@pytest.mark.parametrize('name', [
    'owner.json', 'OWNER.JSON', '.receipts/out.txt', '.transactions/out.txt',
    '.hidden/out.txt', 'nested/.receipts/result.txt', 'nested/.RECEIPTS/result.txt',
    'nested/.transactions/result.txt', 'nested/.TRANSACTIONS/result.txt',
])
def test_reserved_control_namespace_is_not_output_data(tmp_path, name):
    format = name.rsplit('.', 1)[-1].lower()
    job = SyntheticJob(tmp_path, formats=(format,))
    rename_outputs(job, [name])
    with pytest.raises(receipt.TranscriptionReceiptError, match='text-output namespace'):
        job.verify()
    with pytest.raises(ValueError, match='text-output namespace'):
        _output_path(name)


@pytest.mark.parametrize('name', ['nested/.RECEIPTS/out.txt', 'nested/.TRANSACTIONS/out.txt', 'OWNER.JSON'])
def test_historical_rejection_is_case_independent(name):
    with pytest.raises(ValueError, match='text-output namespace'):
        _output_path(name)


@pytest.mark.parametrize('name', ['nested/owner.json', 'nested/OWNER.JSON', 'Україна/Розділ.TXT', 'nested/.other/out.txt'])
def test_normal_nested_data_remains_accepted(tmp_path, name):
    format = name.rsplit('.', 1)[-1].lower()
    job = SyntheticJob(tmp_path, formats=(format,))
    rename_outputs(job, [name])
    assert job.verify()['outputs'] == job.payload['outputs']
    assert _output_path(name).as_posix() == name


def move_results(job, root):
    root.parent.mkdir(parents=True, exist_ok=True)
    old = job.result_root
    old.rename(root)
    job.output_paths = [root / path.relative_to(old) for path in job.output_paths]
    job.result_root = root
    job.payload['results_root'] = str(root)
    job.seal()


@pytest.mark.parametrize('prefix,depth', [(2, 11), (2, 12), (3, 10), (3, 11), (3, 12)])
def test_managed_result_must_fit_complete_job_relative_path(tmp_path, prefix, depth):
    job = SyntheticJob(tmp_path, formats=('txt',))
    if prefix == 3:
        move_results(job, job.job / 'results' / 'verified-v43' / 'owner')
    name = '/'.join(['d'] * (depth - 1) + ['end.txt'])
    rename_outputs(job, [name])
    # The relative output alone fits, but the existing backup traversal rejects
    # the complete job-relative path. Refuse it before declaring completion.
    assert relative_path(name).as_posix() == name
    with pytest.raises(ValueError):
        relative_path((job.result_root.relative_to(job.job) / name).as_posix())
    with pytest.raises(receipt.TranscriptionReceiptError, match='managed name'):
        job.verify()


@pytest.mark.parametrize('prefix,depth', [(2, 10), (3, 9)])
def test_exact_managed_depth_boundary_is_retained(tmp_path, prefix, depth):
    job = SyntheticJob(tmp_path, formats=('txt',))
    if prefix == 3:
        move_results(job, job.job / 'results' / 'verified-v43' / 'owner')
    name = '/'.join(['d'] * (depth - 1) + ['end.txt'])
    rename_outputs(job, [name])
    assert job.verify()['outputs'] == job.payload['outputs']
    assert len(relative_path((job.result_root.relative_to(job.job) / name).as_posix()).parts) == 12


def test_explicit_external_result_root_keeps_relative_depth_contract(tmp_path):
    job = SyntheticJob(tmp_path, formats=('txt',))
    root = tmp_path / 'external-results'
    move_results(job, root / 'worker-child')
    job.config['results_root'] = str(root)
    job.write_config()
    name = '/'.join(['d'] * 11 + ['end.txt'])
    rename_outputs(job, [name])
    assert job.verify()['outputs'] == job.payload['outputs']
    assert len(relative_path(name).parts) == 12
