"""Deterministic reuse of the two existing Windows callback scenarios.

This is portable controlled-stamp evidence, not native Windows qualification.
The original fixture body is unchanged; production is the candidate below.
"""
import hashlib
import importlib.util
import json
from pathlib import Path
import zipfile

import pytest

HERE = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location(
    "original_native_snapshot_fixture_24e39b4a",
    HERE / "native_snapshot_fixture_24e39b4a.py",
)
fixture = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixture)

EXPECTED_SOURCE = HERE / "source" / "carr-library" / "src"


@pytest.mark.parametrize("member", fixture.MEMBERS[:2])
def test_existing_callback_with_stable_native_stamp(tmp_path, monkeypatch, member):
    # Reuse the identity normalization from the existing portable snapshot tests.
    # It models the unchanged ordinary Windows identity already demonstrated by
    # the original native failure; it does not replace any filesystem operation.
    def ordinary(info):
        return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, 0

    assert Path(fixture.backup.__file__).resolve().is_relative_to(EXPECTED_SOURCE)
    assert Path(fixture.jobs.__file__).resolve().is_relative_to(EXPECTED_SOURCE)
    monkeypatch.setattr(fixture.jobs, "file_identity", ordinary)
    monkeypatch.setattr(fixture.backup, "file_identity", ordinary)
    stable = lambda stream: 7
    monkeypatch.setattr(fixture.backup, "stream_change_time", stable)
    monkeypatch.setattr(fixture.native_file_metadata, "stream_change_time", stable)

    completed = False
    failure = None
    try:
        # Keep the original callback, required ValueError and complete
        # cleanup/retry/archive assertions exactly as published in #2506.
        fixture.test_snapshot_native_windows_timestamp_preserved_edit(
            tmp_path, monkeypatch, member
        )
        completed = True
    except BaseException as error:
        failure = {"type": type(error).__name__, "message": str(error)}
        raise
    finally:
        # Observe the actual result without masking the original assertion.
        observation = {
            "member": member,
            "base_source": "41287d861d2d4c62085d4d04096d5d8a7d818eef",
            "candidate_backup_blob": '740eae65d48110084d121fd92af294f60a382f75',
            "production_changed": True,
            "stable_native_stamp": 7,
            "original_fixture_completed": completed,
            "original_failure": failure,
        }
        try:
            asset = tmp_path / "input.wav"
            target = tmp_path / "snapshot.zip"
            pristine = b"PCM test payload" * 32
            changed = asset.read_bytes()
            observation.update(
                actual_bytes_changed=changed == pristine[::-1],
                original_sha256=hashlib.sha256(pristine).hexdigest(),
                current_source_sha256=hashlib.sha256(changed).hexdigest(),
                target_exists=target.exists(),
                staging_names=sorted(x.name for x in tmp_path.glob(".audio-snapshot-*")),
            )
            if target.exists():
                with zipfile.ZipFile(target) as archive:
                    payload = archive.read(member)
                    observation.update(
                        archive_crc_error=archive.testzip(),
                        archived_sha256=hashlib.sha256(payload).hexdigest(),
                        archive_matches_original=payload == pristine,
                        archive_matches_current_source=payload == changed,
                    )
        except Exception as observation_error:
            observation["observation_error"] = repr(observation_error)
        print("STABLE_STAMP_OBSERVATION " + json.dumps(observation, sort_keys=True), flush=True)
