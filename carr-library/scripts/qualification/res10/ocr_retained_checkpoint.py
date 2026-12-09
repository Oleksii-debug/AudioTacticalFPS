"""Diagnostic-only Tesseract trainer recovery using an existing full checkpoint.

An exported recognizer or a checkpoint supplied only as --continue_from may
restart training counters. Restore through the existing output prefix instead.
The existing ocr_training_contract.training_receipt remains the receipt parser.
"""
import hashlib
from pathlib import Path


def recovery_command(network, traineddata, train_list, prefix, *, checkpoint_sha256,
                     previous_iteration, max_iteration):
    if (type(previous_iteration) is not int or type(max_iteration) is not int or
            not 0 < previous_iteration < max_iteration):
        raise ValueError('invalid recovery iteration bounds')
    network, traineddata, train_list, prefix = map(Path, (network, traineddata, train_list, prefix))
    checkpoint = Path(str(prefix) + '_checkpoint')
    for path in (network, traineddata, train_list, checkpoint):
        if not path.is_file() or path.stat().st_size == 0:
            raise ValueError(f'missing recovery input: {path}')
    with checkpoint.open('rb') as stream:
        if hashlib.file_digest(stream, 'sha256').hexdigest() != checkpoint_sha256:
            raise ValueError('recovery checkpoint digest mismatch')
    return ['lstmtraining', '--continue_from', str(network), '--traineddata', str(traineddata),
            '--train_listfile', str(train_list), '--max_iterations', str(max_iteration),
            '--target_error_rate', '0.0001', '--max_image_MB', '128', '--model_output', str(prefix)]


def validate_recovery(log, prefix, receipt, *, previous_iteration, max_iteration):
    """Reject counter resets and false success after the native receipt parser."""
    marker = f'Successfully restored trainer from {Path(str(prefix) + "_checkpoint")}'
    if sum(line.strip() == marker for line in log.splitlines()) != 1:
        raise ValueError('native trainer restoration not proven')
    iteration = receipt['reported_training_iteration']
    if (type(previous_iteration) is not int or type(max_iteration) is not int or
            type(iteration) is not int or not 0 < previous_iteration < iteration <= max_iteration):
        raise ValueError('recovery counter reset or out of bounds')
    return {'recovery': 'PASS', 'previous_iteration': previous_iteration,
            'reported_training_iteration': iteration, 'additional_iterations': iteration - previous_iteration}
