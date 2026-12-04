"""Real owned-process and held-byte contracts for the fixed MusicGen carrier.

No model, native runtime archive, SDK build or network request is made.
"""
import hashlib
import importlib.util
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[3]
SPEC = importlib.util.spec_from_file_location("musicgen_carrier_contract",
    ROOT / ".github/scripts/musicgen_continuation_carrier.py")
API = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(API)


def workspace(tmp_path):
    work = tmp_path / "owned"
    (work / "evidence").mkdir(parents=True)
    return work


def test_expected_original_exit_retains_both_exact_streams_after_owned_settlement(tmp_path):
    work = workspace(tmp_path)
    report = {}
    code = "import sys;sys.stdout.buffer.write(bytes([255,0])+b'phase\\n');sys.stderr.buffer.write(b'original stderr\\n');sys.exit(130)"
    result = API.owned([str(Path(sys.executable).resolve(strict=True)), "-I", "-B", "-X", "utf8", "-c", code],
                       "first", work, report, timeout=10, expected=130)
    assert result.returncode == 130 and result.stopped is False
    row, = report["commands"]
    assert row["status"] == "PASS" and row["family_quiescent"] is True
    assert (work / "evidence/first.stdout").read_bytes() == result.stdout == bytes([255, 0]) + b"phase\n"
    assert (work / "evidence/first.stderr").read_bytes() == result.stderr == b"original stderr\n"
    assert row["stdout"]["sha256"] == hashlib.sha256(result.stdout).hexdigest()
    assert row["stderr"]["sha256"] == hashlib.sha256(result.stderr).hexdigest()


def test_actual_bad_exit_stays_primary_and_other_stream_survives_exclusive_write_refusal(tmp_path):
    work = workspace(tmp_path)
    retained = work / "evidence/failure.stdout"
    retained.write_bytes(b"earlier original must not be overwritten")
    report = {}
    code = "import sys;sys.stdout.buffer.write(b'new stdout');sys.stderr.buffer.write(b'actual failed stderr');sys.exit(7)"
    with pytest.raises(ValueError, match="different exit: failure") as caught:
        API.owned([str(Path(sys.executable).resolve(strict=True)), "-I", "-B", "-X", "utf8", "-c", code],
                  "failure", work, report, timeout=10)
    assert any("Original stream retention also failed:" in note for note in caught.value.__notes__)
    row, = report["commands"]
    assert row["status"] == "FAIL" and row["returncode"] == 7 and row["family_quiescent"] is True
    assert retained.read_bytes() == b"earlier original must not be overwritten"
    assert (work / "evidence/failure.stderr").read_bytes() == b"actual failed stderr"
    assert row["stderr"]["sha256"] == hashlib.sha256(b"actual failed stderr").hexdigest()


def test_actual_same_descriptor_hash_ignores_primed_buffer_and_restores_stream_position(tmp_path):
    path = tmp_path / "held.bin"
    path.write_bytes(b"original")
    with path.open("rb") as held:
        assert held.read(1) == b"o"
        path.write_bytes(b"modified")
        assert API.held_hash(held, 8) == hashlib.sha256(b"modified").hexdigest()
        assert held.tell() == 0 and not held.closed
        assert held.read() == b"modified"
    assert path.read_bytes() == b"modified"
