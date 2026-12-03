"""Finite persisted numbers across audio, resource and restored document readers."""
import json
import math

import pytest
from carr_library.audio import jobs
from carr_library.operations import _state
from carr_library.reader.narration_text import decode_json


# Valid JSON exponent syntax can overflow a binary64 even without NaN/Infinity.
NONFINITE = ('NaN', 'Infinity', '-Infinity', '1e309', '-1e309', '1E+309',
             '-1E+309', '9.999e308', '-9.999e308', '1e9999', '-1e9999',
             '1.7976931348623159e308')
FINITE = ('0.0', '-0.0', '1e-9999', '-1e-9999', '1.7976931348623157e308',
          '-1.7976931348623157e308', '2.2250738585072014e-308', '5e-324',
          '-5e-324', '1e+20', '-42.125', '1.0E+0')
SHAPES = ('%s', '{"number":%s}', '[0,%s]', '{"state":{"number":%s}}',
          '{"chunks":[{"gain":%s}]}', '{"мова":"uk","rows":[false,null,%s]}')


@pytest.fixture(params=('audio', 'resource', 'document'))
def reader(request, tmp_path):
    path = tmp_path / 'state.json'

    def read(raw):
        path.write_bytes(raw)
        try:
            if request.param == 'audio':
                return jobs.read_json(path, limit=1024)
            if request.param == 'resource':
                return _state.read_json(path, limit=1024)
            return decode_json(path.read_bytes().decode('utf-8'))
        finally:
            # Admission is read-only, including rejection of corrupt data.
            assert path.read_bytes() == raw
    return read


@pytest.mark.parametrize('shape', SHAPES)
@pytest.mark.parametrize('token', NONFINITE)
def test_nonfinite_values_are_rejected(reader, shape, token):
    with pytest.raises(ValueError):
        reader((shape % token).encode('utf-8'))


@pytest.mark.parametrize('shape', SHAPES)
@pytest.mark.parametrize('token', FINITE)
def test_finite_values_preserve_round_trip(reader, shape, token):
    raw = (shape % token).encode('utf-8')
    expected = json.loads(raw)
    result = reader(raw)
    # Strict serialization verifies both finite values and signed zero.
    assert json.dumps(result, allow_nan=False, sort_keys=True) == json.dumps(
        expected, allow_nan=False, sort_keys=True)
    assert math.isfinite(float(token))
