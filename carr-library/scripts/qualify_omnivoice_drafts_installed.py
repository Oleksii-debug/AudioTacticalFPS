"""Render the two actual installed Qwen drafts through the ordinary public OmniVoice path.

Acquisition and the fixed Windows egress policy belong to the receiver. This
diagnostic imports only installed product modules, retains the original Qwen
projects/jobs/literals, prepares explicit separate local voice profiles, and
uses ordinary StudioController and Reader operations. It performs no new model
proposal, prompt edit, engine replacement, profile fallback or personal cloning.
"""
from __future__ import annotations

import argparse
from contextlib import ExitStack
from dataclasses import replace
import hashlib
import json
import math
import os
from pathlib import Path
import re
import socket
import sys
import time
import types

# Draft identity only. The receiver must repin this exact source before execution.
PRODUCT = "1771dde9c662e3d781824a70a829d32bdf430300"
PRODUCT_TREE = "a02951d7f2ce4305d91b8dd031ab5960e65d8fd7"
INSTALLED_PYTHON_FILES = 480
IDENTITY_NAME = "res09_installed_hymt3_service.py"
IDENTITY_BLOB = "dccdbc8e1fd2ad90d9ff47a254c0b88e2c65db7f"
IDENTITY_SHA256 = "ff3ae2c2ed27ef9e162388c8ed4be9f351f9cbb8776a8c35b0339060722a9287"
PRIMITIVES_NAME = "qualify_omnivoice_avx2_product.py"
PRIMITIVES_BLOB = "52a12f87da45373ea0bd57b8353b98c86a4f5ec2"
PRIMITIVES_SHA256 = "33e50cd374536d1a60fae5c32297afe4e6105f6d17f8aed3bc1c3e82d3bb8fdf"
REFERENCE_BYTES = 239708
REFERENCE_SHA256 = "afd66ffb4fd029c77c6990ffbed25e0dd2676ab62cbffdf5f19f5a9446ff6b68"
MAX_STUDIO_SEGMENTS = 4
WORKER_SECONDS = 600
FIXED_OVERHEAD_SECONDS = 600
SOURCE_PINS = {
    "src/carr_library/audio/omnivoice_avx2.py": "65840fe0b8e0a386c92ffc4f54f968a407504344",
    "src/carr_library/audio/omnivoice_avx2_contract.py": "14e0fbc6af8969fec161e46a67a233386d0ac73f",
    "src/carr_library/audio/omnivoice_avx2_languages.py": "e24e998eab7f76fd1b38c36e5b94e88779add9f3",
    "src/carr_library/audio/omnivoice_avx2_setup.py": "8f5832aa916d2d5f398d38888ac277e3dc07a6e7",
    "src/carr_library/audio/omnivoice_avx2_worker.py": "24076e4c65463f6969fd1496a73eb2fe4856d4b9",
    "src/carr_library/audio/kx47_omnivoice.py": "f2f9acc3c732a982676f0e77ca9acaeda8a1f7db",
    "src/carr_library/audio/model_manifest.py": "15fb8234f64a53b9261765ef42cde9ce7f66f2d2",
    "src/carr_library/audio/models.py": "2dc03547d827c82df53f18cd834151bd111c6d8e",
    "src/carr_library/audio/engines.py": "2494df057a05e7526cda671c32bb931444e38be4",
    "src/carr_library/audio/production.py": "57754683fe064ac15d83ae1e5b238fc100628e0f",
    "src/carr_library/audio/runtime.py": "6f318d73c57f1fd6e1cfbc1245ff777ea0117088",
    "src/carr_library/audio/jobs.py": "d542630569f30541e30fa628e3f3435fb19f746f",
    "src/carr_library/audio/capture_process.py": "ab51ef39e38ef55577d4c631ef22f66b0cff67f8",
    "src/carr_library/audio/windows_job.py": "64953a31f6949c9f85ff5a2c6426f6126715e473",
    "src/carr_library/audio/export_measurement.py": "a28d3e502bd4a27bce278dc18be68b73f75e32e6",
    "src/carr_library/reader/live_speech.py": "9ce0aa829e2faf5b679fc98f417cf0e439162e32",
    "src/carr_library/runtime_settings.py": "b806a85a7520bd8e5df1b8415b96c3d18737ba7e",
    "src/carr_library/ui/audio_studio.py": "15bd4bf27ef23871e754f2e26b4bb105a66edd4e",
    "src/carr_library/assistant/service.py": "ff9203a0223b673d546b940462882ac9c4a59bdf",
    "src/carr_library/assistant/state.py": "7475995dda031eeb8ef9eb7683ea62036150d968",
    "src/carr_library/operations/broker.py": "a821ff068a60d153bff45fc91f211ec45d449e72",
    "src/carr_library/operations/admission.py": "821b046791e2d247acfce68d283be61119a7e380",
    "src/carr_library/operations/models.py": "1ab16c8dbb2cfb244d04be288f5b78d8e48b6543",
    "src/carr_library/installation_lease.py": "0114cc74398d3846d64babf8eb8cf3996b46e99d"
}

def require(value, message):
    if not value:
        raise ValueError(message)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def git_blob(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()


def document(value):
    return (json.dumps(value, ensure_ascii=True, sort_keys=True, indent=2,
                       allow_nan=False) + "\n").encode("utf-8")


def write_bytes(path, raw):
    require(type(raw) is bytes and len(raw) <= 8 * 1024**2,
            "A fixed diagnostic record exceeds its byte allowance.")
    with Path(path).open("xb") as stream:
        stream.write(raw)
    return {"bytes": len(raw), "sha256": digest(raw)}


def write_json(path, value):
    return write_bytes(path, document(value))


def retain_error(primary, error, label):
    if primary is None:
        return error
    primary.add_note((label + ": " + type(error).__name__ + ": " + str(error))[:2048])
    return primary


def held_bytes(stream, expected_size, expected_sha):
    """Reread the same descriptor, including after an earlier buffered read."""
    require(type(expected_size) is int and 0 <= expected_size <= 16 * 1024**2
            and re.fullmatch("[0-9a-f]{64}", expected_sha),
            "A bounded exact held-input identity is required.")
    primary, raw = None, None
    try:
        stream.seek(0, os.SEEK_END)
        os.lseek(stream.fileno(), 0, os.SEEK_SET)
        result = bytearray()
        while True:
            block = os.read(stream.fileno(), min(65536, expected_size + 1 - len(result)))
            if not block:
                break
            result.extend(block)
            require(len(result) <= expected_size, "A held input grew.")
        raw = bytes(result)
        require(len(raw) == expected_size and digest(raw) == expected_sha,
                "The same held input changed its exact bytes.")
    except BaseException as error:
        primary = error
    finally:
        try:
            stream.seek(0, os.SEEK_END)
            stream.seek(0)
        except BaseException as error:
            primary = retain_error(primary, error, "Held reader reset")
    if primary is not None:
        raise primary.with_traceback(primary.__traceback__)
    return raw


def cases():
    # These are the exact fresh narration rows of the existing public source
    # contracts, not expected model responses or text added to the system prompt.
    return (
        {"locale": "en", "arguments": {
            "text": "A  fresh note.\nKeep its punctuation — 29!",
            "input_kind": "narration", "title": "Archive draft — 29 Ω",
            "language": "en", "format": "flac", "stems": False}},
        {"locale": "uk", "arguments": {
            "text": "Новий  уривок.\nЗбережіть розділові знаки — 43!",
            "input_kind": "narration", "title": "Новий нарис — 43 Ж",
            "language": "uk", "format": "flac", "stems": False}},
    )



def json_value(raw):
    def pairs(items):
        result = {}
        for key, value in items:
            require(key not in result, "A retained JSON record repeats a field.")
            result[key] = value
        return result

    def nonfinite(value):
        raise ValueError("A retained JSON record contains a nonfinite number.")

    return json.loads(raw.decode("utf-8"), object_pairs_hook=pairs, parse_constant=nonfinite)


def held_digest(stream, size, expected=None):
    """Stream the original descriptor afresh; never hash an old BufferedReader cache."""
    require(type(size) is int and 0 <= size <= 1024**3,
            "A held file exceeds the fixed one-GiB input bound.")
    if expected is not None:
        require(type(expected) is str and re.fullmatch("[0-9a-f]{64}", expected),
                "A held file requires an exact SHA256.")
    primary, result = None, None
    try:
        stream.seek(0, os.SEEK_END)
        os.lseek(stream.fileno(), 0, os.SEEK_SET)
        total, checksum = 0, hashlib.sha256()
        while True:
            block = os.read(stream.fileno(), min(65536, size + 1 - total))
            if not block:
                break
            total += len(block)
            require(total <= size, "A held file grew.")
            checksum.update(block)
        result = checksum.hexdigest()
        require(total == size and (expected is None or result == expected),
                "The original held file changed its complete bytes.")
    except BaseException as error:
        primary = error
    finally:
        try:
            stream.seek(0, os.SEEK_END)
            stream.seek(0)
        except BaseException as error:
            primary = retain_error(primary, error, "Held streaming reader reset")
    if primary is not None:
        raise primary.with_traceback(primary.__traceback__)
    return result


class HeldInputs:
    def __init__(self, stack):
        self.stack, self.rows = stack, []

    def add(self, path, *, sha256=None, size=None, maximum=16 * 1024**2):
        from carr_library.audio.jobs import checked_directory, verified_reader
        from carr_library.installation_lease import plain

        path = Path(path).absolute()
        checked_directory(path.parent)
        info = plain(path)
        require(info.st_size <= maximum and (size is None or info.st_size == size),
                "A retained input has another size: " + str(path))
        stream = self.stack.enter_context(verified_reader(path))
        checksum = held_digest(stream, info.st_size, sha256)
        row = {"path": str(path), "bytes": info.st_size, "sha256": checksum}
        self.rows.append((path, stream, row))
        return stream, row

    def read(self, path, *, sha256=None, size=None, maximum=16 * 1024**2):
        stream, row = self.add(path, sha256=sha256, size=size, maximum=maximum)
        return held_bytes(stream, row["bytes"], row["sha256"]), row

    def check(self):
        from carr_library.audio.jobs import checked_directory
        from carr_library.installation_lease import plain

        for path, stream, row in self.rows:
            checked_directory(path.parent)
            require(plain(path).st_size == row["bytes"], "A retained input changed its size.")
            held_digest(stream, row["bytes"], row["sha256"])


class QualificationDeadline:
    def __init__(self):
        self.started = time.monotonic()
        self.seconds = MAX_STUDIO_SEGMENTS * WORKER_SECONDS + 2 * WORKER_SECONDS + FIXED_OVERHEAD_SECONDS

    def bind_segments(self, count):
        require(type(count) is int and 1 <= count <= MAX_STUDIO_SEGMENTS,
                "The two unchanged drafts exceed the four-segment qualification allowance.")
        self.seconds = count * WORKER_SECONDS + 2 * WORKER_SECONDS + FIXED_OVERHEAD_SECONDS
        self()
        return {"studio_segments": count, "seconds_per_worker": WORKER_SECONDS,
                "reader_allowance_seconds": WORKER_SECONDS,
                "stop_allowance_seconds": WORKER_SECONDS,
                "fixed_overhead_seconds": FIXED_OVERHEAD_SECONDS,
                "total_seconds": self.seconds}

    def __call__(self):
        if time.monotonic() - self.started >= self.seconds:
            raise TimeoutError("The bounded installed draft/Reader qualification deadline expired.")
        return False


def require_declaration(value, path, *, maximum):
    require(type(value) is dict and set(value) == {"path", "bytes", "sha256"}
            and type(value["path"]) is str and Path(value["path"]) == path
            and type(value["bytes"]) is int and 0 < value["bytes"] <= maximum
            and type(value["sha256"]) is str and re.fullmatch("[0-9a-f]{64}", value["sha256"]),
            "A fixed original input declaration differs.")
    return value


def checked_layout(args):
    from carr_library.audio.jobs import checked_directory

    args.product = checked_directory(args.product)
    args.bundle = checked_directory(args.bundle)
    args.work = checked_directory(args.work)
    outer = checked_directory(args.work.parent)
    require(args.work.name == "voice-selected"
            and args.bundle == outer / "received" / "Universal-Research-Library",
            "Voice work and the received bundle must have the fixed sibling layout.")
    require(not args.work.is_relative_to(args.product) and not args.product.is_relative_to(args.work)
            and not args.bundle.is_relative_to(args.product) and not args.product.is_relative_to(args.bundle),
            "The source, installed application and diagnostic work must remain independent.")
    return outer


def admit_qwen(value, installed):
    require(type(value) is dict and value.get("schema") == "resonance.qwen-selected-fields.installed/1"
            and value.get("status") == "PASS" and value.get("mode") == "qualify"
            and value.get("source_commit") == PRODUCT and value.get("source_tree") == PRODUCT_TREE
            and value.get("model") == "qwen2.5-7b-instruct-q4_k_m"
            and value.get("installed_before") == installed == value.get("installed_after")
            and value.get("held_contexts_exited") is True and value.get("source_after_equal") is True
            and value.get("speech_or_audio_render") == "NOT_RUN",
            "The prior actual installed two-proposal qualification is absent or belongs to another source.")
    require(value.get("original_run") == {"status": "STOPPED",
                "endpoint": "http://127.0.0.1:18089", "owned_family_stopped": True},
            "The prior original Qwen server has not positively settled.")
    owner = value.get("native_owner", {})
    require(type(owner) is dict and owner.get("original_start_delegations") == 1
            and type(owner.get("original_start_delegations")) is int
            and owner.get("original_stop_delegations") == 1
            and type(owner.get("original_stop_delegations")) is int
            and owner.get("owned_family_stopped") is True
            and owner.get("native_reader_released_after_family") is True,
            "The prior Qwen family and held native reader must settle before voice work.")
    rows = value.get("cases")
    require(type(rows) is list and len(rows) == 2
            and [row.get("locale") for row in rows if type(row) is dict] == ["en", "uk"],
            "Both original English and Ukrainian draft rows are required.")
    for row, case in zip(rows, cases(), strict=True):
        require(row.get("status") == "PASS" and row.get("selected_fields") == case["arguments"]
                and row["selected_fields"].get("stems") is False
                and row.get("separate_submit") is True and row.get("jobs_before_separate_submit") == 0
                and type(row.get("jobs_before_separate_submit")) is int
                and row.get("model_calls") == 1 and type(row.get("model_calls")) is int
                and row.get("jobs_after") == 1 and type(row.get("jobs_after")) is int
                and row.get("saved_reopened_equal") is True
                and row.get("literal_source_unchanged") is True
                and row.get("job_checkpoint_unchanged") is True
                and row.get("speech_or_audio_render") == "NOT_RUN",
                "A prior draft lost its actual one-call, selected-field or separate-approval proof.")
    return rows


def original_qwen_inputs(args, installed, held, evidence):
    from carr_library.application import LibraryApp
    from carr_library.assistant import AssistantService
    from carr_library.assistant.studio_handoff import current_studio_result, studio_results
    from carr_library.audio.models import ProductionPlan
    from carr_library.audio.jobs import checked_directory
    from carr_library.ui.audio_studio import StudioController

    qwen = checked_directory(args.work.parent / "qwen-selected")
    prior = checked_directory(qwen / "selected-fields-qualify")
    raw, declaration = held.read(prior / "qualification.json", sha256=args.qwen_qualification_sha256,
                                 maximum=2 * 1024**2)
    value = json_value(raw)
    rows = admit_qwen(value, installed)
    write_bytes(evidence / "original-qwen-qualification.json", raw)
    selected = []
    for row, case in zip(rows, cases(), strict=True):
        locale, fields = case["locale"], case["arguments"]
        library = checked_directory(qwen / ("library-" + locale))
        app = LibraryApp(library)
        service = AssistantService(app)
        project = Path(row["project"])
        require(project.is_absolute() and project.is_relative_to(library),
                "The actual saved Qwen project is outside its corresponding original library.")
        project_raw, project_identity = held.read(project, maximum=4 * 1024**2)
        job_raw, job_identity = held.read(service.store.path(row["job_id"]), maximum=4 * 1024**2)
        literal, literal_identity = held.read(library / "fresh-user-source.txt", maximum=65536)
        for original, record, name in ((project_raw, row["saved_project"], "project"),
                                       (job_raw, row["original_job"], "job")):
            require(type(record) is dict and set(record) == {"bytes", "sha256"}
                    and type(record["bytes"]) is int and record["bytes"] == len(original)
                    and record["sha256"] == digest(original),
                    "The retained actual Qwen " + name + " changed.")
            copy, _ = held.read(prior / (locale + "-" + name + ".json"),
                                sha256=record["sha256"], size=record["bytes"], maximum=4 * 1024**2)
            require(copy == original, "The original Qwen evidence and actual saved file disagree.")
            write_bytes(evidence / ("original-" + locale + "-" + name + ".json"), original)
        require(literal == fields["text"].encode("utf-8")
                and row.get("original_source") == {"bytes": len(literal), "sha256": digest(literal)},
                "The original literal selected for Qwen changed.")
        typed = ProductionPlan.from_dict(row["typed_plan"])
        current = current_studio_result(service, studio_results(service.get(row["job_id"])), 0)
        require(current["rendered"] is False and current["studio_defaults"] == row["studio_defaults"]
                and ProductionPlan.from_dict(current["production_plan"]) == typed,
                "The original approved job no longer contains this exact unrendered typed draft.")
        studio = StudioController(private_root=library).open(project)
        require(studio.plan() == typed and typed.title == fields["title"]
                and typed.original_script == fields["text"] and typed.input_kind == "narration"
                and typed.output_format == fields["format"] and typed.export_stems is False
                and studio.language == locale and row["studio_defaults"] ==
                    {"voice": "sapi5:default", "language": locale}
                and all(role.language == locale and role.voice == "sapi5:default" for role in typed.roles),
                "The actual saved project no longer reconstructs the approved selected fields.")
        selected.append({"locale": locale, "app": app, "service": service, "row": row,
                         "typed": typed, "project": project, "project_raw": project_raw,
                         "project_identity": project_identity, "job_identity": job_identity,
                         "literal_identity": literal_identity})
    held.check()
    return declaration, selected

def socket_denial():
    value = socket.socket()
    value.settimeout(3)
    try:
        value.connect(("1.1.1.1", 443))
    except OSError as error:
        row = {"external_socket": "DENIED", "winerror": getattr(error, "winerror", None),
               "errno": error.errno}
        require(type(row["winerror"]) is int and row["winerror"] == 10013,
                "The actual installed external socket did not return Windows access denied.")
        return row
    else:
        raise ValueError("The actual installed interpreter reached an external socket.")
    finally:
        value.close()


def policy_inputs(args, held, qwen, toolkit, media):
    outer = args.work.parent
    phase_path = outer / "evidence" / "firewall-omnivoice-drafts-before.json"
    require(args.policy_phase_record == phase_path
            and args.policy_script is not None
            and args.policy_script.name == "invoke-canonical-receiver-offline.ps1",
            "The fixed receiver policy and voice phase are required.")
    script_raw, policy = held.read(args.policy_script, sha256=args.policy_sha256, maximum=1024**2)
    phase_raw, phase_identity = held.read(phase_path, sha256=args.policy_phase_sha256, maximum=128 * 1024)
    phase = json_value(phase_raw)
    expected_run = {key: os.environ.get(name) for key, name in
                    (("workflow_commit", "GITHUB_SHA"), ("run_id", "GITHUB_RUN_ID"),
                     ("run_attempt", "GITHUB_RUN_ATTEMPT"))}
    require(re.fullmatch("[0-9a-f]{40}", expected_run["workflow_commit"] or "")
            and re.fullmatch("[0-9]+", expected_run["run_id"] or "")
            and re.fullmatch("[0-9]+", expected_run["run_attempt"] or ""),
            "The original receiver run identity is required.")
    require(type(phase) is dict
            and phase.get("schema") == "resonance.canonical-receiver.firewall-phase/1"
            and phase.get("status") == "ENFORCED_BEFORE"
            and phase.get("operation") == "omnivoice-drafts"
            and phase.get("source_commit") == PRODUCT and phase.get("source_tree") == PRODUCT_TREE
            and phase.get("work") == str(outer) and phase.get("bundle") == str(args.bundle)
            and phase.get("prefix") == args.policy_prefix and phase.get("policy_sha256") == policy["sha256"]
            and all(phase.get(key) == value for key, value in expected_run.items()),
            "The observed fixed voice policy belongs to another source, plan or run.")
    prefix = "resonance-canonical-receiver-" + expected_run["run_id"] + "-" + expected_run["run_attempt"] + "-"
    require(re.fullmatch(re.escape(prefix) + "[0-9a-f]{32}", args.policy_prefix or ""),
            "The owned policy prefix is not this receiver attempt.")
    plan_path = outer / "omnivoice-drafts-plan.json"
    require(phase.get("plan_path") == str(plan_path), "The voice phase names another immutable plan.")
    plan_raw, plan_identity = held.read(plan_path, sha256=phase.get("plan_sha256"), maximum=2 * 1024**2)
    plan = json_value(plan_raw)
    require(type(plan) is dict and plan.get("schema") == "resonance.canonical-core-receiver-plan/1"
            and plan.get("operation") == "omnivoice-drafts"
            and plan.get("application_commit") == PRODUCT and plan.get("application_tree") == PRODUCT_TREE
            and plan.get("product") == str(args.product) and plan.get("work") == str(outer)
            and plan.get("bundle") == str(args.bundle) and plan.get("voice_work") == str(args.work)
            and plan.get("bundle_manifest_sha256") == args.bundle_manifest_sha256
            and all(plan.get(key) == value for key, value in expected_run.items()),
            "The held voice plan is not this received core and receiver attempt.")
    require(require_declaration(plan.get("policy"), args.policy_script, maximum=1024**2) == policy
            and require_declaration(plan.get("qwen_qualification"), Path(qwen["path"]), maximum=2 * 1024**2) == qwen
            and require_declaration(plan.get("toolkit_manifest"), Path(toolkit["path"]), maximum=65536) == toolkit
            and require_declaration(plan.get("ffmpeg_manifest"), Path(media["path"]), maximum=1024**2) == media,
            "The held voice plan differs from the exact original Qwen/toolkit/media inputs.")
    programs = [str(args.bundle / relative) for relative in
                ("runtime/python.exe", "runtime/pythonw.exe", ".venv/Scripts/python.exe",
                 ".venv/Scripts/pythonw.exe")]
    if plan.get("nvda") is not None:
        nvda = require_declaration(plan["nvda"], outer / "nvda" / "nvda.exe", maximum=128 * 1024**2)
        programs.append(nvda["path"])
    programs.extend(str(args.work / relative) for relative in
                    ("toolkit/native/capability.exe", "ffmpeg/ffmpeg.exe", "ffmpeg/ffplay.exe", "ffmpeg/ffprobe.exe"))
    require(phase.get("programs") == programs and len(set(programs)) == len(programs)
            and phase.get("names") == [args.policy_prefix + "-fixed-" + str(i) for i in range(len(programs))]
            and phase.get("server_rule_name") == args.policy_prefix + "-qwen-server",
            "The observed policy does not cover exactly the original native image set.")
    return {"policy": policy, "phase": phase_identity, "plan": plan_identity,
            "operation": "omnivoice-drafts", "programs": programs,
            "scope": "Original outer Windows policy; separate actual installed socket observations."}


def hold_media(args, held):
    from carr_library.audio import runtime

    root = args.work / "ffmpeg"
    raw, manifest = held.read(root / "ffmpeg-runtime.json", sha256=args.ffmpeg_manifest_sha256,
                              maximum=1024**2)
    original = runtime.verify_runtime(root)
    require(json_value(raw) == original, "The held FFmpeg manifest and original verifier disagree.")
    for relative, (_, size, checksum) in runtime.ARCHIVE_MEMBERS.items():
        held.add(root / relative, sha256=checksum, size=size, maximum=size)
    require(runtime.verify_runtime(root) == original, "The full original FFmpeg inventory changed.")
    return manifest, original


def prepare_toolkit(args, held, report, check):
    from carr_library.audio import omnivoice_avx2_contract as contract, omnivoice_avx2_setup as setup

    require(args.accept_public_inputs and not args.authorize_selected_drafts
            and all(getattr(args, name) is None for name in
                    ("policy_script", "policy_sha256", "policy_prefix", "policy_phase_record",
                     "policy_phase_sha256", "qwen_qualification_sha256", "toolkit_manifest_sha256",
                     "ffmpeg_manifest_sha256")),
            "Only explicit public personal-noncommercial input acceptance prepares the fresh toolkit.")
    artifact = args.work / "input-observations" / "producer-original.zip"
    model = args.work / "inputs" / "public-models" / "omnivoice-base-Q4_K_M.gguf"
    tokenizer = args.work / "inputs" / "public-models" / "omnivoice-tokenizer-Q4_K_M.gguf"
    destination = args.work / "toolkit"
    require(not os.path.lexists(destination), "The installed preparation never replaces a toolkit.")
    records = []
    for path, pin in ((artifact, contract.PRODUCER_ARTIFACT),
                      (model, contract.ASSETS["models/omnivoice-base-Q4_K_M.gguf"]),
                      (tokenizer, contract.ASSETS["models/omnivoice-tokenizer-Q4_K_M.gguf"])):
        _, row = held.add(path, sha256=pin["sha256"], size=pin["bytes"], maximum=pin["bytes"])
        records.append(row)
    report["fixed_public_inputs"] = records
    result = setup.prepare(artifact, model, tokenizer, destination,
                           personal_noncommercial=True, cancelled=check)
    require(type(result) is dict and result.get("status") == "LOCAL_TOOLKIT_PREPARED"
            and result.get("manifest") == str(destination / contract.TOOLKIT_MANIFEST)
            and result.get("runtime_family") == contract.FAMILY
            and result.get("native_execution") == result.get("profile_registration") == "NOT_RUN",
            "The original installed setup did not finish its acquisition-free preparation.")
    # The original return value remains intact; the receiver binds the actual manifest.
    report["toolkit_preparation"] = result
    held.read(destination / contract.TOOLKIT_MANIFEST, sha256=result["manifest_sha256"], maximum=65536)
    for relative, pin in contract.ASSETS.items():
        held.add(destination / relative, sha256=pin["sha256"], size=pin["bytes"], maximum=pin["bytes"])
    held.check()


def diagnostic_broker(app, held, check):
    from carr_library.operations import ResourceBroker, ResourceLimits

    policy = app.root / "state" / "operations" / "resources.json"
    require(not os.path.lexists(policy), "A fresh Qwen draft already has a resource policy; do not replace it.")
    limits = ResourceLimits(cpu_slots=2, memory_bytes=4 * 1024**3, disk_bytes=4 * 1024**3,
                            min_free_disk_bytes=256 * 1024**2)
    broker = ResourceBroker.for_app(app.root, limits=limits, cancelled=check)
    raw, declaration = held.read(policy, maximum=65536)
    require(json_value(raw) == {"schema": "carr-resource-policy/1", "limits": limits.to_dict()}
            and broker.limits == limits and broker.snapshot()["leases"] == [],
            "The exact explicit diagnostic resource policy was not created without active work.")
    return broker, {"before": "ABSENT", "after": declaration, "limits": limits.to_dict(),
                    "scope": "Explicit diagnostic library policy; product defaults unchanged."}


def fresh_profile(item, args, held, primitives, check, interpreter_sha):
    from carr_library.audio import kx47_omnivoice, omnivoice_avx2 as adapter
    from carr_library.audio import omnivoice_avx2_contract as contract
    from carr_library.audio.model_manifest import LocalModelManifest
    from carr_library.runtime_settings import EngineProfileStore, configured_voice_registry

    locale, app = item["locale"], item["app"]
    store = EngineProfileStore(app.root)
    require(not os.path.lexists(store.path) and store.snapshot().profiles == (),
            "Voice qualification must not replace an existing local engine registry.")
    reference = args.work / "input-observations" / "original-public-reference" / "public_piper_reference_24000.wav"
    raw, reference_identity = held.read(reference, sha256=REFERENCE_SHA256, size=REFERENCE_BYTES,
                                        maximum=REFERENCE_BYTES)
    destination = args.work / "profiles" / locale
    require(not os.path.lexists(destination), "A voice profile destination already exists.")
    manifest_path, manifest_sha = kx47_omnivoice.prepare_profile(
        reference, primitives.REFERENCE_TEXT, args.work / "toolkit", destination,
        name="Public installed OmniVoice " + locale.upper(), languages=(locale,),
        device="CPU-AVX2", authorized=True, cancelled=check, return_manifest_sha=True)
    profile = store.register(manifest_path, expected_sha256=manifest_sha, cancelled=check)
    manifest = LocalModelManifest.load(manifest_path, expected_sha256=manifest_sha)
    before = manifest.verify(require_complete=True, require_unlinked=True, cancelled=check)
    require(manifest.settings["runtime_family"] == contract.FAMILY
            and manifest.settings["interpreter_sha256"] == interpreter_sha
            and manifest.settings["toolkit_manifest_sha256"] == args.toolkit_manifest_sha256
            and manifest.settings["languages"] == [locale]
            and manifest.settings["owner_authorized"] is True
            and manifest.personal_noncommercial is True
            and manifest.license_accepted is True and manifest.trusted_weights is True,
            "The explicit new profile does not bind this installed interpreter and language subset.")
    held.read(manifest_path, sha256=manifest_sha, maximum=65536)
    for relative, checksum in manifest.files:
        held.add(manifest.asset(relative), sha256=checksum, maximum=2 * 1024**2)
    _, registration = held.read(store.path, maximum=512 * 1024)
    registry = configured_voice_registry(app.root, ffmpeg=args.work / "ffmpeg" / "ffmpeg.exe")
    engine_id, voice = "local-" + profile.id, "local-" + profile.id + ":voice"
    require(type(registry.engines[engine_id]) is kx47_omnivoice.OmniVoiceEngine,
            "Ordinary registry admission selected another speech engine.")
    require(sum(v.id == voice and v.languages == (locale,)
                for v in registry.voices(cancelled=check)) == 1,
            "The fresh language-specific voice is absent from the ordinary registry.")
    cache_identity = registry.cache_identity(voice, cancelled=check)
    return {"manifest": manifest, "manifest_before": before, "registry": registry, "voice": voice,
            "cache_identity": cache_identity, "store": store,
            "receipt": {"profile_id": profile.id, "voice": voice, "manifest": str(manifest_path),
                        "manifest_sha256": manifest_sha, "reference": reference_identity,
                        "reference_provenance": primitives.REFERENCE_PROVENANCE,
                        "registration": registration, "runtime_family": contract.FAMILY,
                        "interpreter_sha256": interpreter_sha, "languages": [locale],
                        "cache_identity": cache_identity}}

def derivative_project(item, profile, args, evidence, check):
    from carr_library.ui.audio_studio import StudioController

    source = item["typed"]
    controller = StudioController.from_production_plan(item["app"].root, source,
                                                        studio_defaults=item["row"]["studio_defaults"])
    controller.configure(voice=profile["voice"], ffmpeg=args.work / "ffmpeg" / "ffmpeg.exe")
    expected = replace(source, roles=tuple(replace(role, voice=profile["voice"]) for role in source.roles))
    require(controller.plan() == expected, "Voice selection changed fields other than the explicitly chosen voice.")
    path = controller.save_in_library(cancelled=check)
    require(path != item["project"] and controller.project_id != json_value(item["project_raw"])["project_id"],
            "The voice derivative replaced its original saved Qwen project.")
    original = json_value(item["project_raw"])
    derivative = controller.to_dict()
    unchanged = lambda value: {key: entry for key, entry in value.items()
                               if key not in ("project_id", "output_dir", "voice")}
    require(unchanged(original) == unchanged(derivative),
            "The separate saved derivative changed original literal, title, language or format settings.")
    reopened = StudioController(private_root=item["app"].root,
                                ffmpeg=args.work / "ffmpeg" / "ffmpeg.exe").open(path)
    require(reopened.plan() == expected and reopened.to_dict() == derivative
            and reopened.project_path == path and reopened.ffmpeg == args.work / "ffmpeg" / "ffmpeg.exe",
            "The ordinary saved voice derivative failed to reopen unchanged.")
    write_json(evidence / (item["locale"] + "-voice-plan.json"), expected.to_dict())
    return reopened, expected


def speech_recipe(plan, registry, check):
    from carr_library.audio import production
    from carr_library.audio.engines import speech_segment_limit
    from carr_library.audio.models import Line, Pause

    roles = {role.name: role for role in plan.roles}
    rows = []
    for scene in plan.scenes:
        require(scene.music is None and not scene.clips,
                "The selected narration unexpectedly requires another audio source.")
        for event in scene.events:
            check()
            if isinstance(event, Pause):
                continue
            require(type(event) is Line and event.selected_take is None,
                    "Only the original literal narration lines may request speech.")
            role = roles[event.role]
            limit = speech_segment_limit(registry, role.voice, cancelled=check)
            maximum = production.DEFAULT_SPEECH_SEGMENT_LIMIT
            if limit is not None and limit < maximum:
                maximum = limit
            pieces = production.speech_segments(event.text, maximum) or ("",)
            require("".join(pieces) == event.text, "The original segmentation changed literal source text.")
            for number, piece in enumerate(pieces, 1):
                if piece.strip():
                    rows.append({"scene": scene.id, "event": event.id, "part": number,
                                 "characters": len(piece), "text_sha256": digest(piece.encode("utf-8")),
                                 "language": event.language or role.language,
                                 "voice": role.voice, "segment_limit": maximum})
    require(rows and len(rows) <= MAX_STUDIO_SEGMENTS,
            "The unchanged typed narration exceeds this bounded qualification.")
    return rows


def observed_studio(primitives, controller, broker, policy, adapter, capture, job_type):
    """Extend only the read-only observer with the actual ordinary broker return."""
    from carr_library.operations import ResourceBroker
    from carr_library.ui.audio_studio import StudioController

    class ActualStudioObservation(primitives.NativeObservation):
        def __init__(self):
            super().__init__(adapter, capture, job_type, broker, adapter.WORKER)
            self.broker_returns = []

        def profile(self, frame, event, value):
            if frame.f_code is StudioController._resource_broker.__code__ and event == "return":
                try:
                    require(frame.f_locals.get("self") is controller
                            and type(value) is ResourceBroker
                            and value.root == controller.private_root / "runtime" / "resources"
                            and value.policy_path == Path(policy["after"]["path"])
                            and value.limits.to_dict() == policy["limits"],
                            "Ordinary Studio returned another library or resource policy.")
                    snapshot = value.snapshot()
                    require(snapshot["limits"] == policy["limits"] and snapshot["leases"] == [],
                            "The actual returned Studio broker is not initially idle.")
                    self.broker = value
                    self.broker_returns.append({"root": str(value.root), "policy": str(value.policy_path),
                                                "limits": snapshot["limits"],
                                                "actual_returned_object": True, "initial_leases": []})
                except BaseException as error:
                    self.errors.append({"type": type(error).__name__, "message": str(error)})
            super().profile(frame, event, value)

    return ActualStudioObservation()


def studio_call(primitives, controller, broker, policy, adapter, capture, job_type, evidence, label, check):
    observer = observed_studio(primitives, controller, broker, policy, adapter, capture, job_type)
    primary, result, observed = None, None, None
    try:
        result, observed = observer.invoke(label, lambda: controller.render(cancelled=check), evidence)
        require(len(observer.broker_returns) == 1, "One actual ordinary Studio broker return is required.")
    except BaseException as error:
        primary = error
    finally:
        try:
            write_json(evidence / (label + "-broker.json"), {
                "scope": "Read-only actual StudioController._resource_broker return; no injection.",
                "returns": observer.broker_returns})
        except BaseException as error:
            primary = retain_error(primary, error, "Actual Studio broker evidence")
    if primary is not None:
        raise primary.with_traceback(primary.__traceback__)
    return result, observed


def measured_render(item, plan, controller, result, args, held, primitives, evidence, check):
    from carr_library.audio.models import Line, digest as model_digest
    from carr_library.audio.export_measurement import measure_encoded_output

    require(type(result) is dict and result.get("status") == "complete"
            and result.get("source_sha256") == plan.source_sha256
            and result.get("plan_sha256") == model_digest(plan.to_dict())
            and result.get("input_kind") == "narration" and result.get("output_name") == "master.flac"
            and result.get("sample_rate") == plan.sample_rate and result.get("stem_names") == []
            and type(result.get("frames")) is int and result["frames"] > 0
            and type(result.get("run_key")) is str and re.fullmatch("[0-9a-f]{64}", result["run_key"]),
            "The original Studio render did not complete the exact selected lossless narration.")
    root = controller.output_dir / "renders" / result["run_key"]
    require(Path(result["output"]) == root / "master.flac"
            and Path(result["manifest"]) == root / "complete.json",
            "The actual result escaped its original managed render directory.")
    complete_raw, complete = held.read(root / "complete.json", maximum=2 * 1024**2)
    value = json_value(complete_raw)
    public = {**value, "output": str(root / value["output_name"]),
              "manifest": str(root / "complete.json"), "subtitles": str(root / "subtitles.srt"),
              "stems": [str(root / name) for name in value["stem_names"]]}
    require(public == result, "The returned original result differs from its actual complete receipt.")
    rows = value.get("files")
    require(type(rows) is list and 5 <= len(rows) <= 64,
            "The original completed artifact inventory is absent or excessive.")
    files = {}
    for row in rows:
        require(type(row) is dict and set(row) == {"name", "size", "sha256"}
                and type(row["name"]) is str and re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", row["name"])
                and row["name"] not in files and type(row["size"]) is int and 0 <= row["size"] <= 64 * 1024**2,
                "An original output member has an invalid declaration.")
        _, declared = held.add(root / row["name"], sha256=row["sha256"], size=row["size"], maximum=64 * 1024**2)
        files[row["name"]] = declared
    require({"master.wav", "master.flac", "timeline.json", "subtitles.srt", "chapters.ffmeta"} <= files.keys()
            and {path.name for path in root.iterdir()} == set(files) | {"complete.json"},
            "The complete output inventory has an extra or missing artifact.")
    pcm_raw, pcm = primitives.pcm_snapshot(root / "master.wav", channels=2, rate=plan.sample_rate)
    require(pcm["frames"] == result["frames"] and pcm["sha256"] == files["master.wav"]["sha256"],
            "The actual measured PCM geometry differs from the original completed result.")
    timeline_raw, timeline_identity = held.read(root / "timeline.json", maximum=2 * 1024**2)
    timeline = json_value(timeline_raw)
    events = [event for scene in plan.scenes for event in scene.events if isinstance(event, Line)]
    lines = timeline.get("lines")
    require(timeline.get("source_sha256") == plan.source_sha256
            and timeline.get("sample_rate") == plan.sample_rate
            and timeline.get("chapters") == result["chapters"]
            and type(lines) is list and len(lines) == len(events),
            "The actual timeline lost the selected source or measured chapter geometry.")
    previous = 0
    for line, event in zip(lines, events, strict=True):
        require(line.get("event_id") == event.id and line.get("role") == event.role
                and line.get("text") == event.text and line.get("literal_narration") is True
                and line.get("source_start") == event.source_start
                and line.get("source_end") == event.source_end
                and type(line.get("start_frame")) is int and type(line.get("end_frame")) is int
                and previous <= line["start_frame"] < line["end_frame"] <= pcm["frames"]
                and plan.original_script[event.source_start:event.source_end] == event.text,
                "The measured line boundaries or exact literal offsets changed.")
        previous = line["end_frame"]
    measurement = measure_encoded_output(root / "master.flac", format="flac",
                                         ffmpeg=args.work / "ffmpeg" / "ffmpeg.exe", cancelled=check)
    require(measurement.get("status") == "measured"
            and measurement.get("sha256") == files["master.flac"]["sha256"]
            and all(type(measurement.get(name)) in (int, float) and math.isfinite(measurement[name])
                    for name in ("integrated_lufs", "true_peak_dbfs", "loudness_range_lu")),
            "The actual FLAC cannot be decoded into finite non-silent measured audio.")
    locale = item["locale"]
    write_bytes(evidence / (locale + "-complete.json"), complete_raw)
    write_bytes(evidence / (locale + "-timeline.json"), timeline_raw)
    audio = {name: primitives.copy_evidence(root / name, evidence / (locale + "-" + name))
             for name in ("master.wav", "master.flac")}
    return {"complete": complete, "timeline": timeline_identity, "pcm": pcm,
            "encoded_measurement": measurement, "files": files, "retained_audio": audio}


def render_draft(item, profile, controller, plan, recipe, broker, policy, args,
                 held, primitives, evidence, report, check):
    from carr_library.audio import capture_process, omnivoice_avx2 as adapter
    from carr_library.audio.windows_job import JobProcess
    from carr_library.ui.audio_studio import StudioController

    locale = item["locale"]
    row = {"locale": locale, "status": "FAIL", "source_project": item["project_identity"],
           "source_job": item["job_identity"], "literal_source": item["literal_identity"],
           "voice_profile": profile["receipt"], "resource_policy": policy,
           "speech_segments": recipe, "render_completed": False,
           "cached_reopen_no_native": False, "source_project_unchanged": False}
    report["drafts"].append(row)
    raw, declaration = held.read(controller.project_path, maximum=4 * 1024**2)
    row["derivative_project"] = declaration
    write_bytes(evidence / (locale + "-voice-project.json"), raw)
    result, observed = studio_call(primitives, controller, broker, policy, adapter, capture_process,
                                  JobProcess, evidence, locale + "-studio", check)
    primitives.require_calls(observed, len(recipe))
    row["native"] = observed
    row["result"] = result
    row["measured"] = measured_render(item, plan, controller, result, args, held, primitives, evidence, check)
    require(broker.snapshot()["leases"] == [], "Studio has not released its actual shared reservation.")
    reopened = StudioController(private_root=item["app"].root,
                                ffmpeg=args.work / "ffmpeg" / "ffmpeg.exe").open(controller.project_path)
    require(reopened.plan() == plan, "The voice derivative changed on cached reopen.")
    repeated, cached = studio_call(primitives, reopened, broker, policy, adapter, capture_process,
                                   JobProcess, evidence, locale + "-studio-cached", check)
    require(cached["calls"] == [] and repeated == result and broker.snapshot()["leases"] == [],
            "The reopened ordinary Studio render repeated native work or changed its result.")
    held.check()
    row.update(status="PASS", render_completed=True, cached_reopen_no_native=True,
               source_project_unchanged=True, cached_native=cached)
    return row


def qualify_drafts(args, held, primitives, installed, evidence, report, check):
    from carr_library.audio import capture_process, omnivoice_avx2 as adapter, runtime
    from carr_library.audio.windows_job import JobProcess

    require(args.authorize_selected_drafts and not args.accept_public_inputs,
            "The saved drafts require separate explicit local voice authorization.")
    for name in ("policy_sha256", "policy_phase_sha256", "qwen_qualification_sha256",
                 "toolkit_manifest_sha256", "ffmpeg_manifest_sha256"):
        require(type(getattr(args, name)) is str and re.fullmatch("[0-9a-f]{64}", getattr(args, name)),
                "Every original policy and prepared-input identity is required.")
    qwen, selected = original_qwen_inputs(args, installed, held, evidence)
    report["qwen_qualification"] = qwen
    toolkit_raw, toolkit = held.read(args.work / "toolkit" / "toolkit.json",
                                     sha256=args.toolkit_manifest_sha256, maximum=65536)
    media, media_before = hold_media(args, held)
    report["policy_binding"] = policy_inputs(args, held, qwen, toolkit, media)
    report["external_socket_before"] = socket_denial()
    write_json(evidence / "external-socket-before.json", report["external_socket_before"])
    profiles_root = args.work / "profiles"
    require(not os.path.lexists(profiles_root), "Explicit voice profiles already exist for this attempt.")
    profiles_root.mkdir(mode=0o700)
    report["drafts"] = []
    primary = None
    try:
        with adapter.runtime(args.work / "toolkit", check, manifest_sha=args.toolkit_manifest_sha256) as (_, python, python_sha, _):
            require(Path(python) == Path(sys.executable).resolve(strict=True),
                    "Fresh profiles must bind the actual installed interpreter.")
            preparations = []
            for item in selected:
                check()
                broker, policy = diagnostic_broker(item["app"], held, check)
                profile = fresh_profile(item, args, held, primitives, check, python_sha)
                controller, plan = derivative_project(item, profile, args, evidence, check)
                recipe = speech_recipe(plan, profile["registry"], check)
                preparations.append((item, profile, controller, plan, recipe, broker, policy))
            report["cooperative_budget"] = check.bind_segments(sum(len(row[4]) for row in preparations))
            report["memory_boundary"] = "Cooperative whole configured pool; no measured RSS or physical-memory cap."
            for item, profile, controller, plan, recipe, broker, policy in preparations:
                render_draft(item, profile, controller, plan, recipe, broker, policy,
                             args, held, primitives, evidence, report, check)
            uk, profile, _, _, _, broker, _ = preparations[1]
            reader_work = args.work / "reader"
            require(not os.path.lexists(reader_work), "The original Reader work directory already exists.")
            reader_work.mkdir(mode=0o700)
            observer = primitives.NativeObservation(adapter, capture_process, JobProcess, broker, adapter.WORKER)
            reader = primitives.run_reader(uk["app"], reader_work, evidence, profile["registry"],
                                            profile["voice"], broker, observer, check)
            require(reader["bookmark_reopen"] == reader["cursor_reopen"] == "PASS"
                    and reader["retained_original"] == "UNCHANGED"
                    and reader["stop"]["owned_worker_alive"] is True
                    and observer.retention_failure is None and not observer.errors
                    and broker.snapshot()["leases"] == [],
                    "The original Reader reopen, actual Stop or family settlement did not pass.")
            report["reader"] = {**reader, "status": "PASS", "stop_owned_family_settled": True,
                                "state_reopen_without_synthesis": True}
            for item, profile, controller, plan, recipe, broker, policy in preparations:
                require(profile["manifest"].verify(require_complete=True, require_unlinked=True) ==
                            profile["manifest_before"]
                        and profile["registry"].cache_identity(profile["voice"]) == profile["cache_identity"]
                        and broker.snapshot()["leases"] == [],
                        "A fresh voice profile, cache identity or resource reservation changed.")
            held.check()
            require(runtime.verify_runtime(args.work / "ffmpeg") == media_before,
                    "The full original media runtime changed during the actual voice work.")
            check()
    except BaseException as error:
        primary = error
    finally:
        try:
            report["external_socket_after"] = socket_denial()
            write_json(evidence / "external-socket-after.json", report["external_socket_after"])
        except BaseException as error:
            primary = retain_error(primary, error, "Final installed socket observation")
    if primary is not None:
        raise primary.with_traceback(primary.__traceback__)
    held.check()
    report.update(prior_qwen_projects_unchanged=True, owned_families_settled=True,
                  toolkit_unchanged=True, ffmpeg_unchanged=True,
                  elapsed_seconds=time.monotonic() - check.started)

def evidence_inventory(evidence, mode):
    from carr_library.audio.jobs import verified_reader
    from carr_library.installation_lease import plain

    names = {"source-before.json", "source-after.json"}
    if mode == "qualify":
        names |= {"original-qwen-qualification.json", "external-socket-before.json",
                  "external-socket-after.json", "reader.wav"}
        for locale in ("en", "uk"):
            names |= {"original-" + locale + "-" + suffix for suffix in ("project.json", "job.json")}
            names |= {locale + "-" + suffix for suffix in
                      ("voice-plan.json", "voice-project.json", "complete.json", "timeline.json",
                       "master.wav", "master.flac")}
        studio_labels = ("en-studio", "en-studio-cached", "uk-studio", "uk-studio-cached")
        for label in (*studio_labels, "reader", "reader-en-refused", "reader-stop"):
            names.add(label + "-native.json")
            for ordinal in range(1, MAX_STUDIO_SEGMENTS + 1):
                for suffix in ("request.json", "stdout.bin", "stderr.bin"):
                    names.add(label + "-" + str(ordinal) + "-" + suffix)
        names |= {label + "-broker.json" for label in studio_labels}
    rows, total = {}, 0
    for path in sorted(evidence.iterdir()):
        require(path.name in names, "Unexpected qualification evidence: " + path.name)
        info = plain(path)
        maximum = 16 * 1024**2 if path.suffix in (".wav", ".flac") else 8 * 1024**2
        require(0 <= info.st_size <= maximum, "An original evidence file exceeds its bound.")
        total += info.st_size
        require(len(rows) < 63 and total <= 64 * 1024**2,
                "The complete fixed qualification evidence exceeds its original allowance.")
        with verified_reader(path) as stream:
            checksum = held_digest(stream, info.st_size)
        rows[path.name] = {"bytes": info.st_size, "sha256": checksum}
    return {"files": rows, "total_bytes": total, "max_files": 64, "max_bytes": 64 * 1024**2}


def load_support(held, path, name, blob, checksum):
    raw, declaration = held.read(path, sha256=checksum, maximum=1024**2)
    require(git_blob(raw) == blob, "An exact reused public diagnostic dependency changed.")
    module = types.ModuleType(name)
    module.__file__ = str(path)
    exec(compile(raw, str(path), "exec"), module.__dict__)
    return module, declaration


def execute(args):
    require(args.source_commit == PRODUCT and args.source_tree == PRODUCT_TREE,
            "Use the one independently reviewed final product source.")
    for value in (args.bundle_manifest_sha256, args.probe_sha256):
        require(type(value) is str and re.fullmatch("[0-9a-f]{64}", value),
                "Exact received-core and qualifier SHA256 identities are required.")
    checked_layout(args)
    evidence = args.work / ("voice-" + args.mode)
    require(not os.path.lexists(evidence), "Qualification evidence is never overwritten.")
    evidence.mkdir(mode=0o700)
    report = {"schema": "resonance.omnivoice-drafts.installed/1",
              "status": "FAIL", "mode": args.mode, "source_commit": PRODUCT,
              "source_tree": PRODUCT_TREE, "error": None, "held_contexts_exited": False,
              "source_after_equal": False, "new_qwen_proposals": 0,
              "personal_recording": "NOT_USED", "playback_or_listening": "NOT_RUN",
              "general_voice_quality": "NOT_DECIDED", "whole_product_acceptance": "NOT_CLAIMED",
              "distribution": "NOT_CLEARED",
              "firewall": "EXTERNAL_FIXED_POLICY_REQUIRED_FOR_QUALIFY"}
    primary, check = None, QualificationDeadline()
    try:
        with ExitStack() as stack:
            held = HeldInputs(stack)
            own_path = Path(__file__).absolute()
            held.read(own_path, sha256=args.probe_sha256, maximum=1024**2)
            identity, identity_row = load_support(held, own_path.with_name(IDENTITY_NAME),
                                                  "canonical_voice_installed_identity",
                                                  IDENTITY_BLOB, IDENTITY_SHA256)
            primitives, primitives_row = load_support(held, own_path.with_name(PRIMITIVES_NAME),
                                                      "canonical_voice_original_primitives",
                                                      PRIMITIVES_BLOB, PRIMITIVES_SHA256)
            report["diagnostic_dependencies"] = {"installed_identity": identity_row,
                                                  "original_native_reader_primitives": primitives_row}
            before = identity.source_identity(args.product, PRODUCT, PRODUCT_TREE)
            manifest, installed = identity.installed_identity(
                args.bundle, args.product, PRODUCT, PRODUCT_TREE, args.bundle_manifest_sha256)
            require(type(installed["python_files"]) is int
                    and installed["python_files"] == INSTALLED_PYTHON_FILES,
                    "The complete installed 480-file Python inventory differs.")
            for relative, expected in SOURCE_PINS.items():
                raw, _ = held.read(args.product / "carr-library" / relative, maximum=2 * 1024**2)
                require(git_blob(raw) == expected, "An independently pinned product dependency changed: " + relative)
            report["installed_before"] = installed
            write_json(evidence / "source-before.json", before)
            try:
                if args.mode == "prepare":
                    prepare_toolkit(args, held, report, check)
                else:
                    qualify_drafts(args, held, primitives, installed, evidence, report, check)
                report["loaded_installed_modules"] = identity.loaded_origins(Path(sys.prefix).resolve(strict=True))
            except BaseException as error:
                primary = error
            finally:
                try:
                    after = identity.source_identity(args.product, PRODUCT, PRODUCT_TREE)
                    after_manifest, after_installed = identity.installed_identity(
                        args.bundle, args.product, PRODUCT, PRODUCT_TREE, args.bundle_manifest_sha256)
                    require(before == after and manifest == after_manifest and installed == after_installed,
                            "Source or installed application bytes changed during the actual voice operation.")
                    held.check()
                    report["installed_after"] = after_installed
                    report["source_after_equal"] = True
                    write_json(evidence / "source-after.json", after)
                except BaseException as error:
                    primary = retain_error(primary, error, "Final installed/source/held-input readback")
        report["held_contexts_exited"] = True
    except BaseException as error:
        primary = retain_error(primary, error, "Held installed voice qualification context")
    try:
        report["retained_originals"] = evidence_inventory(evidence, args.mode)
    except BaseException as error:
        primary = retain_error(primary, error, "Final bounded original evidence inventory")
    report["elapsed_seconds"] = time.monotonic() - check.started
    report["status"] = "PASS" if primary is None else "FAIL"
    if primary is not None:
        report["error"] = type(primary).__name__ + ": " + str(primary)
        report["error_notes"] = list(getattr(primary, "__notes__", ()))[:16]
    try:
        encoded = document(report)
        inventory = report.get("retained_originals")
        if inventory is not None:
            require(len(inventory["files"]) + 1 <= 64
                    and inventory["total_bytes"] + len(encoded) <= 64 * 1024**2,
                    "The final receipt and all original evidence exceed their total bound.")
        write_bytes(evidence / "qualification.json", encoded)
    except BaseException as error:
        primary = retain_error(primary, error, "Final installed voice qualification receipt")
    if primary is not None:
        raise primary.with_traceback(primary.__traceback__)
    print(json.dumps({"status": report["status"], "mode": args.mode,
                      "source_commit": PRODUCT, "new_qwen_proposals": 0}, sort_keys=True), flush=True)
    return 0


def parser():
    value = argparse.ArgumentParser(description=__doc__)
    value.add_argument("mode", choices=("prepare", "qualify"))
    for name in ("bundle", "product", "work"):
        value.add_argument("--" + name, required=True, type=Path)
    for name in ("source-commit", "source-tree", "bundle-manifest-sha256", "probe-sha256"):
        value.add_argument("--" + name, required=True)
    value.add_argument("--accept-public-inputs", action="store_true")
    value.add_argument("--authorize-selected-drafts", action="store_true")
    value.add_argument("--policy-script", type=Path)
    value.add_argument("--policy-sha256")
    value.add_argument("--policy-prefix")
    value.add_argument("--policy-phase-record", type=Path)
    value.add_argument("--policy-phase-sha256")
    value.add_argument("--qwen-qualification-sha256")
    value.add_argument("--toolkit-manifest-sha256")
    value.add_argument("--ffmpeg-manifest-sha256")
    return value


def main(argv=None):
    from carr_library.installation_lease import installed_entrypoint

    @installed_entrypoint
    def admitted(arguments):
        return execute(parser().parse_args(arguments))

    return admitted(argv)


if __name__ == "__main__":
    raise SystemExit(main())
