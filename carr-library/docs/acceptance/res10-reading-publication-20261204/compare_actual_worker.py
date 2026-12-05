"""Replay the saved untouched source and candidate through the real TXT worker."""
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

checkout = Path(__file__).resolve().parents[2] / 'resonance-conversion'
sys.path[:0] = [str(checkout / 'carr-library/src'), str(checkout / 'carr-library')]
from carr_library.conversion import service as fixed

baseline_path = Path(__file__).with_name('baseline-service.py')
identity = json.loads(Path(__file__).with_name('baseline-identity.json').read_text(encoding='utf-8'))
assert sha256(baseline_path.read_bytes()).hexdigest() == identity['source_sha256']
spec = importlib.util.spec_from_file_location('carr_library.conversion.baseline_service', baseline_path)
baseline = importlib.util.module_from_spec(spec)
spec.loader.exec_module(baseline)


def run(module):
    with TemporaryDirectory() as directory:
        root = Path(directory)
        source = root / 'source.txt'
        source.write_bytes(b'ALPHA\n')
        output = root / 'output'
        output.mkdir()
        target = output / 'reading.txt'
        receipt = output / 'reading.txt.provenance.json'
        state = {'observer_mutated': False}

        def observer():
            if target.exists() and not receipt.exists() and not state['observer_mutated']:
                target.write_bytes(b'OMEGA\n')
                state['observer_mutated'] = True
            return False

        converter = module.ConversionService(output, input_roots=(source,))
        try:
            result = converter.extract(source, target.name, cancelled=observer)
        except Exception as error:
            state.update(returned_success=False, error_type=type(error).__name__, error=str(error))
        else:
            state.update(returned_success=True, report_text_sha256=result.report['text_sha256'])
            try:
                state['completed_text'] = module.read_completed_text(result)
            except Exception as error:
                state.update(reopen_error_type=type(error).__name__, reopen_error=str(error))
        state.update(original_unchanged=source.read_bytes() == b'ALPHA\n',
                     output_text=target.read_text(encoding='utf-8') if target.exists() else None,
                     receipt_exists=receipt.exists(),
                     remaining_names=sorted(path.name for path in output.iterdir()))
        return state


result = dict(baseline_head=identity['head'], baseline_sha256=identity['source_sha256'],
              fixed_sha256=sha256(Path(fixed.__file__).read_bytes()).hexdigest(),
              baseline=run(baseline), fixed=run(fixed))
assert result['baseline']['returned_success'] is True
assert result['baseline']['reopen_error_type'] == 'ConversionError'
assert result['fixed']['returned_success'] is False
assert result['fixed']['receipt_exists'] is False
assert result['fixed']['output_text'] == 'OMEGA\n'
assert result['fixed']['remaining_names'] == ['reading.txt']
print(json.dumps(result, indent=2))
