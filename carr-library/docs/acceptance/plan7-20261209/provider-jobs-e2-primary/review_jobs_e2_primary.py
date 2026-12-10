"""Read the two fixed e2 original artifacts. No product/native/test execution.

Materializes the already executed UK primary-reading command. The only
locale-dependent inputs are the original artifact/job identities below.
Usage: python review_jobs_e2_primary.py en /path/to/git/repo /path/to/evidence
"""
import ast
import hashlib
import json
import math
import struct
import subprocess
import sys
import zipfile
from pathlib import Path

language, repo_arg, evidence_arg = sys.argv[1:]
identities = {
    "uk": (16314726801, 6024161, "49e0c38774e8202d87ca0a3ff8a958a3355b99460f54790931eb33cef4492477", 148511634815),
    "en": (16314092910, 5863904, "95e19cb7656afc382568d665e9844e878d461d64f6d0bfd403791b4e354a8bda", 148511634010),
}
artifact_id, artifact_bytes, artifact_sha, job_id = identities[language]
repo, out = Path(repo_arg), Path(evidence_arg)
sha = "e2aae2d1feda1aebbd555590ca341fc59ac49d9e"
archive = out / (language + "-original.zip")
digest = lambda value: hashlib.sha256(value).hexdigest()
raw = archive.read_bytes()
assert len(raw) == artifact_bytes and digest(raw) == artifact_sha
z = zipfile.ZipFile(archive)
assert z.testzip() is None
read = z.read
J = lambda path: json.loads(read(path))
reports = {phase: J("jobs-" + language + "-" + phase + "/result.json") for phase in ("initial", "restored")}
terminal = J("jobs-history-acceptance.json")
assert terminal == {"status": "PASS", "source_commit": sha, "language": language,
                    "native_phases": 2, "actual_owned_http_requests": 3, "remote_tls_vendor_acceptance": "NOT_RUN"}
outcomes = J("outcomes.json")
assert outcomes["source_commit"] == sha
for key, value in outcomes.items():
    if key not in ("source_commit", "application_build", "application_install", "installed_application_nvda",
                   "manual_nvda", "physical_keyboard", "physical_hearing", "language_quality"):
        assert value == "success", (key, value)

def git(*args, **kwargs):
    return subprocess.check_output(["git", *args], cwd=repo, **kwargs)

source_tree = git("rev-parse", sha + ":carr-library/src", text=True).strip()
full_tree = git("rev-parse", sha + "^{tree}", text=True).strip()
assert source_tree == "ba58d810ee2df000376692edc4e3031df8148071"
assert full_tree == "d384f6efbb3f25c5ec68acbcf737adafbdda2bf3"
inventory = {}
for line in git("ls-tree", "-r", "-t", sha).decode().splitlines():
    meta, path = line.split("\t", 1)
    mode, kind, oid = meta.split()
    inventory[path] = kind, oid
wanted = {}
for row in reports.values():
    for name, item in row["source_modules"].items():
        path = "carr-library/" + item["path"]
        kind, oid = inventory[path]
        assert item["path"].startswith("src/carr_library")
        if item["kind"] == "python-source":
            assert kind == "blob" and oid == item["git_blob"]
            wanted[path] = item["sha256"]
        else:
            assert item["kind"] == "namespace-package" and kind == "tree"
    for path, value in row["source_helpers"].items():
        wanted["carr-library/" + path] = value
    for path, value in row["loopback_render_audio"]["source_helper_sha256"].items():
        wanted["carr-library/scripts/" + path] = value
    wanted["carr-library/tests/ui/native_provider_jobs_smoke.py"] = row["scenario_sha256"]
    wanted["carr-library/tests/ui/native_api_connections_smoke.py"] = row["probe_sha256"]
for path, value in J("source-contracts.json")["diagnostic_inputs_sha256"].items():
    wanted[path] = value
wanted["carr-library/scripts/nvda_pcm_observer.py"] = reports["initial"]["nvda"]["native_feed"]["helper_sha256"]
ids = list(dict.fromkeys(inventory[path][1] for path in wanted))
packed = git("cat-file", "--batch", input=("\n".join(ids) + "\n").encode())
blobs, offset = {}, 0
for oid in ids:
    end = packed.index(b"\n", offset)
    header = packed[offset:end].split()
    assert header[0].decode() == oid and header[1] == b"blob"
    size = int(header[2])
    offset = end + 1
    data = packed[offset:offset + size]
    offset += size
    assert packed[offset:offset + 1] == b"\n"
    offset += 1
    assert hashlib.sha1(b"blob " + str(size).encode() + b"\0" + data).hexdigest() == oid
    blobs[oid] = data
assert offset == len(packed)
source_map = {}
for path, value in sorted(wanted.items()):
    data = blobs[inventory[path][1]]
    assert digest(data) == value, (path, value, digest(data))
    source_map[path] = {"git_blob": inventory[path][1], "sha256": value}

scenario = blobs[inventory["carr-library/tests/ui/native_provider_jobs_smoke.py"][1]]
node = next(n for n in ast.parse(scenario).body if isinstance(n, ast.FunctionDef)
            and n.name == "validate_journey_relationships")
scope = {}
exec(compile(ast.Module(body=[node], type_ignores=[]), "exact_e2_validate_journey_relationships", "exec"), scope)
scope["validate_journey_relationships"](reports["initial"], reports["restored"])
phase_proofs = {}
for phase, row in reports.items():
    prefix = "jobs-" + language + "-" + phase + "/"
    assert row["status"] == "PASS" and row["failures"] == [] and row["phase"] == phase
    assert row["source_commit"] == sha and row["source_tree"] == full_tree and row["ui_language"] == language
    assert row["mode"] == "source" and row["source_uninstalled_required"] is True and row["application_installed"] is False
    assert row["private_library_removed"] is True and row["owned_credential_cleanup"] == "PASS"
    retirement = row["nvda_shutdown"]
    assert retirement["status"] == "PASS" and retirement["exit_code"] == 0
    assert retirement["forced_termination"] is False and retirement["owned_pid"] == row["nvda"]["pid"]
    assert row["keyboard_events"] and all(item["owned_foreground"] for item in row["keyboard_events"])
    assert row["owned_source_runtime"]["run_id"] == "48362232725" and row["owned_source_runtime"]["run_attempt"] == "1"
    for name in ("model_inference", "live_remote_providers", "paid_requests", "physical_keyboard",
                 "manual_listening", "application_build", "application_install"):
        assert row[name] == "NOT_RUN"
    transcript = read(prefix + "profile/resonance-speech.jsonl")
    assert digest(transcript) == row["transcript_sha256"]
    events = [json.loads(line) for line in transcript.decode().splitlines()]
    assert len(events) == row["transcript_records"]
    assert [event["sequence"] for event in events] == list(range(1, len(events) + 1))
    assert all(event["pid"] == row["nvda"]["pid"] for event in events) and events[-1]["kind"] == "observer_stopped"
    byseq = {event["sequence"]: event for event in events}
    speech = []
    for assertion in row["speech_assertions"]:
        actual = [byseq[number] for number in assertion["sequences"]]
        assert actual and all(event["sequence"] > assertion["after_sequence"] and event["kind"] == "synth_speech"
                              and event["synth"] == "espeak" and event["focus"]["process_id"] == row["product_pid"]
                              for event in actual)
        assert [event["text"] for event in actual] == assertion["actual_text"]
        joined = " ".join(" ".join(event["text"] for event in actual).split()).casefold()
        assert all(" ".join(part.split()).casefold() in joined for part in assertion["required_text"])
        speech.append({"name": assertion["name"], "after_sequence": assertion["after_sequence"],
                       "actual_sequences": assertion["sequences"], "required_text": assertion["required_text"]})
    assert len(speech) == (8 if phase == "initial" else 2)
    for stage in row["job_stages"]:
        assert stage["status"] == "PASS" and len(stage["targets"]) == len(stage["rows"])
        for target, observed in zip(stage["targets"], stage["rows"], strict=True):
            assert observed["hwnd"] == target["hwnd"] and observed["control"] == target["control"]
            for layer in ("uia", "msaa"):
                result = observed[layer]
                assert result["result"] == "OBSERVED" and result["name"] == target["expected_name"]
                assert result["role"] == target["expected_" + layer + "_role"]
                if "expected_value" in target:
                    value = result["value_observation"]
                    assert value["result"] == "OBSERVED" and value["complete"] is True
                    assert value["value"].replace("\r\n", "\n") == target["expected_value"]
    reader = row["hybrid_result_keyboard"] if phase == "initial" else row["history_notice_keyboard"]
    held = set()
    for edge in reader:
        assert edge["wx_accepted"] is True and edge["cleanup"] is False
        if edge["event"] == "key_down":
            assert edge["key"] not in held
            held.add(edge["key"])
        else:
            assert edge["event"] == "key_up" and edge["key"] in held
            held.remove(edge["key"])
    assert not held
    audio, endpoint = row["loopback_render_audio"], row["selected_render_endpoint"]
    assert audio["status"] == "PASS" and audio["actual_native"] == "WASAPI_CAPTURED" and audio["backend"] == "wasapi-loopback"
    assert audio["selected_endpoint"] == audio["binding_before"] == audio["binding_after"] == endpoint
    assert audio["binding_status"] == "PASS"
    assert audio["endpoint_id"] == endpoint["endpoint_id"] == row["nvda"]["configured_output_device"]
    assert audio["cleanup"] == "OWNED_RESOURCES_CLOSED" and audio["ended_by"] == "owner_stop"
    assert audio["capture_error"] is None and not audio["capture_errors"]
    assert audio["physical_hearing"] == "NOT_RUN" and audio["speaker_or_process_identity"] == "NOT_ESTABLISHED"
    wav = read(prefix + "synthetic-api-output.wav")
    assert len(wav) == audio["wav_bytes"] and digest(wav) == audio["wav_sha256"]
    assert wav[:4] == b"RIFF" and wav[8:12] == b"WAVE" and struct.unpack_from("<I", wav, 4)[0] + 8 == len(wav)
    chunks, position = {}, 12
    while position < len(wav):
        tag, size = wav[position:position + 4], struct.unpack_from("<I", wav, position + 4)[0]
        assert tag not in chunks
        chunks[tag] = memoryview(wav)[position + 8:position + 8 + size]
        position += 8 + size + (size & 1)
    assert position == len(wav)
    pcm, fmt = chunks[b"data"], audio["format"]
    assert fmt["kind"] == "float" and fmt["container_bits"] == 32 and fmt["channels"] == 2
    assert fmt["block_align"] == 8 and fmt["sample_rate"] == 48000
    assert bytes(chunks[b"fmt "]) == bytes.fromhex(fmt["waveformat_hex"])
    assert digest(bytes(chunks[b"fmt "])) == fmt["waveformat_sha256"]
    assert len(pcm) == audio["audio_bytes"] == audio["captured_bytes"] and digest(pcm) == audio["audio_sha256"]
    position = frames = nonzero = signal = nonzero_packets = 0
    peak = 0.0
    for packet in audio["packets"]:
        size = packet["frames"] * fmt["block_align"]
        part = pcm[position:position + size]
        position += size
        assert len(part) == size and digest(part) == packet["payload_sha256"]
        values = [value[0] for value in struct.iter_unpack("<f", part)]
        assert all(math.isfinite(value) for value in values)
        count, maximum = sum(value != 0 for value in values), max((abs(value) for value in values), default=0)
        assert count == packet["nonzero_samples"] and maximum == packet["peak_normalized"]
        frames += packet["frames"]
        nonzero += count
        signal += maximum >= 1e-5
        nonzero_packets += count > 0
        peak = max(peak, maximum)
    assert position == len(pcm) and frames == audio["frames"] and nonzero == audio["nonzero_samples"]
    assert signal == audio["signal_packets"] and nonzero_packets == audio["nonzero_packets"]
    assert peak == audio["peak_normalized"] and len(audio["packets"]) == audio["packet_count"]
    assert digest(read(prefix + "profile/scratchpad/globalPlugins/resonanceAcceptance.py")) == wanted["carr-library/tests/ui/nvda_capture_plugin.py"]
    assert digest(read(prefix + "profile/scratchpad/nvda_pcm_observer.py")) == wanted["carr-library/scripts/nvda_pcm_observer.py"]
    phase_proofs[phase] = {
        "status": "PASS_INDEPENDENT_PRIMARY_READBACK", "checks": len(row["checks"]),
        "product_pid": row["product_pid"], "nvda_pid": row["nvda"]["pid"],
        "native_keyboard_events": len(row["keyboard_events"]), "reader_key_edges": len(reader), "reader_keys_released": True,
        "python_modules": sum(value["kind"] == "python-source" for value in row["source_modules"].values()),
        "namespace_directories": sum(value["kind"] == "namespace-package" for value in row["source_modules"].values()),
        "source_helpers": len(row["source_helpers"]),
        "source_modules_sha256": digest(json.dumps(row["source_modules"], sort_keys=True, separators=(",", ":")).encode()),
        "transcript_records": len(events), "transcript_sha256": digest(transcript), "speech_assertions": speech,
        "native_accessibility_stages": [{"phase": stage["phase"], "control_pairs": len(stage["targets"]), "status": stage["status"]}
                                        for stage in row["job_stages"]],
        "audio": {"wav_bytes": len(wav), "wav_sha256": digest(wav), "pcm_bytes": len(pcm), "pcm_sha256": digest(pcm),
                  "frames": frames, "packets_independently_recomputed": len(audio["packets"]), "nonzero_samples": nonzero,
                  "nonzero_packets": nonzero_packets, "signal_packets": signal, "peak_normalized": peak,
                  "binding_status": audio["binding_status"], "physical_hearing": "NOT_RUN", "speaker_or_process_identity": "NOT_ESTABLISHED"},
        "nvda_shutdown": retirement, "credential_cleanup": row["owned_credential_cleanup"],
        "private_library_removed": row["private_library_removed"], "result_sha256": digest(read(prefix + "result.json")),
    }
initial, restored = reports["initial"], reports["restored"]
assert restored["prior_proof_sha256"] == phase_proofs["initial"]["result_sha256"]
assert initial["product_pid"] != restored["product_pid"] and initial["nvda"]["pid"] != restored["nvda"]["pid"]
prefix = "jobs-" + language + "-initial/library-backup/"
manifest_raw = read(prefix + "manifest.json")
assert digest(manifest_raw) == initial["backup"]["manifest_sha256"]
manifest, backup = json.loads(manifest_raw), {}
for item in [manifest["database"]]:
    backup[item["filename"]] = item
for item in manifest["assets"]:
    backup["originals/" + item["filename"]] = item
for item in manifest["pending"]["files"]:
    backup["pending/" + item["filename"]] = item
for item in manifest["sidecars"]:
    backup["sidecars/" + item["path"]] = item
for path, item in backup.items():
    data = read(prefix + path)
    assert len(data) == item["size_bytes"] and digest(data) == item["sha256"]
assert {item["path"]: item["sha256"] for item in manifest["sidecars"]} == initial["retained_component"] == restored["restored_plan_refusal"]["retained_component"]
history = J(prefix + "sidecars/state/provider-jobs/history.json")
assert len(history["operations"]) == 3
assert [item["recorded_state"] for item in history["operations"]] == ["complete", "complete", "uncertain"]
assert history["operations"][-1]["receipt"] is None
assert len(initial["native_confirmation_controls"]) == len(initial["consent_decisions"]) == 6
for observation, decision in zip(initial["native_confirmation_controls"], initial["consent_decisions"], strict=True):
    assert observation["hwnd"] == decision["owned_handle"] and observation["title"] == decision["title"]
    assert len(observation["buttons"]) == 2 and all(button["owned"] and button["visible"] and button["enabled"] for button in observation["buttons"])
    assert any(button["hwnd"] == decision["button_hwnd"] and button["caption"] == decision["button_caption"]
               and button["id"] == decision["button_id"] for button in observation["buttons"])
assert [item["credential_present"] for item in initial["protocol_fixture"]["requests"]] == [False, True, True]
assert [item["response_written"] for item in initial["protocol_fixture"]["requests"]] == [True, True, False]
proof = {
    "schema": "resonance-independent-native-primary-review/1",
    "review": language.upper() + " complete provider jobs initial and fresh restored primary", "status": "PASS_SCOPED",
    "source_commit": sha, "full_tree": full_tree, "production_tree": source_tree, "run_id": 48362232725, "job_id": job_id,
    "job_url": "https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48362232725/job/" + str(job_id),
    "artifact": {"id": artifact_id, "bytes": len(raw), "sha256": digest(raw), "zip_crc": "PASS", "members": len(z.infolist())},
    "original_windows_terminal_gate": terminal, "original_workflow_outcomes": outcomes,
    "method": [
        "Original Windows terminal gate completed; this readback does not rerun or rewrite platform-bound validate_reports.",
        "Exact unchanged validate_journey_relationships extracted from immutable scenario AST and applied to original initial/restored JSON.",
        "All recorded Python modules/helpers bound to immutable Git blobs and independently SHA256 checked; namespace paths bound to Git trees.",
        "Original transcripts, fresh owned eSpeak assertions, native UIA/MSAA targets, all WASAPI PCM packets and every backup-manifest member independently checked.",
        "No product, native, model, transport or test cohort executed during this review.",
    ],
    "phases": phase_proofs,
    "relationships": {"status": "PASS", "original_source_function": "validate_journey_relationships",
                      "original_source_ast_sha256": digest(ast.dump(node, include_attributes=False).encode()),
                      "initial_requests": 3, "restored_requests": 0,
                      "consent_approved": [decision["approved"] for decision in initial["consent_decisions"]],
                      "restored_consent_decisions": restored["consent_decisions"], "fresh_product_process": True,
                      "fresh_nvda_process": True, "restored_profiles": restored["restored_plan_refusal"]["profile_count"],
                      "restored_ledger_operations": restored["restored_plan_refusal"]["ledger_operations"]},
    "backup": {"manifest_sha256": digest(manifest_raw), "version": manifest["version"], "verified_members": len(backup),
               "retained_typed_sidecars": len(manifest["sidecars"]), "all_initial_restored_hashes_equal": True,
               "states_at_snapshot": ["complete", "complete", "uncertain"], "authority_exported": False,
               "originals": len(manifest["assets"])},
    "source_bindings": source_map, "source_binding_paths": len(source_map),
    "original_source_prerequisites": {"provider_modules": 47, "loopback_modules": 4,
                                      "nvda_source_contracts": J("source-contracts.json")["tests"], "failures": 0, "skipped": 0},
    "limits": {"model_inference": "NOT_RUN", "vendor_remote_tls_acceptance": "NOT_RUN", "paid_requests": "NOT_RUN",
               "physical_keyboard": "NOT_RUN", "manual_listening": "NOT_RUN", "physical_hearing": "NOT_RUN",
               "application_build": "NOT_RUN", "application_install": "NOT_RUN"},
    "preserved_previous_failures": {"run48350971142": "FAIL at completion selection, restored NOT_RUN",
                                   "run48354223180": "FAIL at first confirmation101, later path NOT_REACHED",
                                   "e2_failure_only_diagnostic_order": "Known unguarded print-before-checkpoint; separate source-only correction pending; this successful route did not execute fail()"},
    "target_common_projection": "Separate existing22-path receipt; no claim that ba58 source tree equals accepted common a094.",
}
path = out / (language + "-primary-review.json")
path.write_text(json.dumps(proof, ensure_ascii=False, indent=2) + "\n")
print(json.dumps({"receipt": str(path), "bytes": path.stat().st_size, "sha256": digest(path.read_bytes()),
                  "source_paths": len(source_map), "phases": {key: {"checks": value["checks"], "modules": value["python_modules"],
                  "namespaces": value["namespace_directories"], "speech": len(value["speech_assertions"]),
                  "pcm_packets": value["audio"]["packets_independently_recomputed"]} for key, value in phase_proofs.items()},
                  "backup_members": len(backup), "result": "PASS"}))
