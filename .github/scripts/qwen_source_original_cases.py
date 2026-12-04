"""Two actual installed Qwen proposals for the already tested fresh Studio fields.

The exact shipped setup helper owns its unchanged Qwen/b6000 runtime and native
family. This diagnostic observes two ordinary one-call approvals, then performs
a separate explicit draft submission and actual Studio save/reopen. It neither
renders audio nor changes a prompt, model parameter, response or product file.
Core acquisition and outer Windows policy belong to the separately reviewed
receiver. No standalone model-quality or whole-product verdict is inferred.
"""
from __future__ import annotations

import argparse
import base64
from contextlib import ExitStack, contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import socket
import sys
import tempfile
import threading
import time
import types
from uuid import uuid4

PRODUCT = "14003785610c18b625a24cdd12f6ce65115f8159"
PRODUCT_TREE = "bb836a361fb1afee0854ca05186c9cfb8a31fb56"
INSTALLED_PYTHON_FILES = 480
IDENTITY_BLOB = "dccdbc8e1fd2ad90d9ff47a254c0b88e2c65db7f"
IDENTITY_SHA256 = "ff3ae2c2ed27ef9e162388c8ed4be9f351f9cbb8776a8c35b0339060722a9287"
IDENTITY_NAME = "res09_installed_hymt3_service.py"
HELPER_NAME = "tools/qwen-setup/setup_local_model.py"
LOCK_SHA256 = "de3bdfb9c60d8e05f356960ac5e62ae6e0ab0b81fe78c86d2b0de1efebd4ba0e"
SERVER_BYTES = 5690880
SERVER_SHA256 = "9691cccc62823a54330bae6564d3ad6a8df20d8cfe0361f49f8a56921ae77699"
MODEL = "qwen2.5-7b-instruct-q4_k_m"
ENDPOINT = "http://127.0.0.1:18089/v1"
MAX_REQUEST = 512 * 1024
MAX_RESPONSE = 4 * 1024**2
QUALIFICATION_SECONDS = 1080
SOURCE_PINS = {
    "packaging/setup_local_model.py": "4368425132eb7ac37d9b7e6fd3889ea1f71b1982",
    "packaging/SetupLocalModel.cmd": "2ee28480a523c5f1e0e2ac9df76dee01eec8c3d4",
    "packaging/StartLocalModel.cmd": "2f6b91bcbcfdb277beaf12294f5b709024e7baf6",
    "packaging/qwen-setup/source-lock.json": "fe41486242086f745062a45c06d460fbad36c749",
    "packaging/qwen-setup/LLAMA_LICENSE.txt": "acb96ce78e0486e9dc7602cdcdd2f491c34f335a",
    "packaging/qwen-setup/LLVM_LICENSE.txt": "fa6ac540007032cbd0ec772a1c72e6cb5527a4fe",
    "packaging/qwen-setup/QWEN_LICENSE.txt": "6634c8cc3133b3848ec74b9f275acaaa1ea618ab",
    "packaging/qwen-setup/QWEN_MODEL_CARD.md": "4e9536cebaeb5cac673952ad5d0eeae469900f81",
    "src/carr_library/assistant/llm.py": "3b1d3cfacf3e883311b21d7b89292cb8afc0dd1b",
    "src/carr_library/providers.py": "61e4569c3f7dd51cedafe1efd1fb0cca9a5cf6ee",
    "src/carr_library/assistant/production.py": "8d9c769d2edd23b3bead4c976629d3ee224d6a5d",
    "src/carr_library/assistant/service.py": "ff9203a0223b673d546b940462882ac9c4a59bdf",
    "src/carr_library/assistant/studio_handoff.py": "703a79fa37b4d5475c71349780830f918cbee886",
    "src/carr_library/ui/audio_studio.py": "15bd4bf27ef23871e754f2e26b4bb105a66edd4e",
    "src/carr_library/audio/capture_process.py": "ab51ef39e38ef55577d4c631ef22f66b0cff67f8",
    "src/carr_library/audio/windows_job.py": "64953a31f6949c9f85ff5a2c6426f6126715e473",
    "src/carr_library/installed_setup.py": "b47167f2a0e2885e47852a4c5a91d52645a41c1d"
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


def instruction_for(arguments):
    return "Prepare an editable draft from these current user fields: " + json.dumps(
        arguments, ensure_ascii=False)


def check_reviewed(plan, scope, arguments):
    require(plan.scope is scope and len(plan.steps) == 1,
            "The model did not return the one scoped editable draft.")
    step = plan.steps[0]
    require(step.tool == "audio.plan" and dict(step.arguments) == arguments
            and type(step.arguments.get("stems")) is bool,
            "The model changed a selected field or proposed another action.")


class OneRequest:
    """Observe one original DirectTransport call; no retry or response rewriting."""
    def __init__(self, profile, request, evidence, locale, delegate=None):
        from carr_library.providers import DirectTransport
        self.profile, self.request = profile, request
        self.evidence, self.locale = evidence, locale
        self.delegate = DirectTransport() if delegate is None else delegate
        self.calls = []

    def post(self, profile, route, payload, headers, **options):
        require(not self.calls and profile == self.profile
                and profile.local and profile.endpoint == ENDPOINT and profile.model == MODEL
                and profile.provider == "openai-compatible" and profile.capabilities == ("llm",)
                and profile.credential_ref is None and not headers and route == "/chat/completions",
                "Only the one exact credential-free local proposal is permitted.")
        require(type(payload) is bytes and 0 < len(payload) <= MAX_REQUEST,
                "The original proposal payload exceeds its fixed bound.")
        expected = {"model": MODEL, "messages": [{"role": "user", "content": self.request.text}],
                    "stream": False, "response_format": {"type": "json_object"}}
        require(json.loads(payload) == expected, "The ordinary local proposal wire contract changed.")
        row = {"status": "RESERVED", "request_bytes": len(payload),
               "request_sha256": digest(payload), "automatic_retry": False}
        self.calls.append(row)  # Even an uncertain failed call consumes this attempt.
        write_bytes(self.evidence / (self.locale + "-request.json"), payload)
        started = time.monotonic()
        row["status"] = "DISPATCH_STARTED"
        try:
            response = self.delegate.post(profile, route, payload, headers, **options)
            require(type(response) is bytes and 0 < len(response) <= MAX_RESPONSE,
                    "The actual local response exceeds its fixed text bound.")
            row.update(status="RECEIVED", response_bytes=len(response),
                       response_sha256=digest(response))
            write_bytes(self.evidence / (self.locale + "-response.bin"), response)
            return response
        except BaseException as error:
            row["error"] = type(error).__name__ + ": " + str(error)
            raise
        finally:
            row["seconds"] = time.monotonic() - started


def actual_case(identity, root, evidence, case, cancelled):
    from carr_library.application import LibraryApp
    from carr_library.assistant import AssistantService, Scope
    from carr_library.assistant.llm import (AudioDraftSelection, SYSTEM,
                                           local_plan_request, propose_local_plan)
    from carr_library.assistant.production import LocalProduction
    from carr_library.assistant.studio_handoff import current_studio_result, studio_results
    from carr_library.audio.models import ProductionPlan
    from carr_library.providers import BudgetLedger, JobApproval, ProfileStore, ProviderGateway, ProviderProfile
    from carr_library.ui.audio_studio import StudioController

    locale, arguments = case["locale"], dict(case["arguments"])
    require(not root.exists(), "Each proposal requires a fresh independent library.")
    app = LibraryApp(root)
    original = app.root / "fresh-user-source.txt"
    literal = arguments["text"].encode("utf-8")
    write_bytes(original, literal)
    output = app.root.parent / ("approved-draft-output-" + locale)
    output.mkdir(mode=0o700)
    scope = Scope(output_root=output, max_bytes=8 * 1024**2)
    service = AssistantService(app, production=LocalProduction(app.root, cancelled=cancelled),
                               validation_cancelled=cancelled)
    profile = ProviderProfile("selected-draft-" + locale, "Explicit local selected draft",
        "openai-compatible", ENDPOINT, MODEL, ("llm",), local=True)
    profiles = ProfileStore(app.root / "api-connections.json")
    profiles.save(profile)
    ledger = BudgetLedger(app.root / "api-operations.sqlite")
    instruction = instruction_for(arguments)
    require(arguments["text"] not in SYSTEM and arguments["title"] not in SYSTEM,
            "Authored selected fields were inserted into the system prompt.")
    selection = AudioDraftSelection(title=arguments["title"], language=arguments["language"],
                                    format=arguments["format"], stems=arguments["stems"],
                                    narration_text=arguments["text"])
    selection_values = selection.to_dict()
    require(selection_values == {
        **{key: arguments[key] for key in ("title", "language", "format", "stems")},
        "narration_text": arguments["text"]},
        "The public typed selection changed an explicit user choice.")
    selected_arguments = {
        **{key: selection_values[key] for key in ("title", "language", "format", "stems")},
        "text": selection_values["narration_text"], "input_kind": "narration"}
    require(selected_arguments == arguments,
            "The explicit narration selection differs from the original authored case.")
    request = local_plan_request(instruction, audio_selection=selection)
    operation = uuid4().hex
    approval = JobApproval(operation, profile.fingerprint,
                           (request.fingerprint(profile),), allow_loopback=True)
    transport = OneRequest(profile, request, evidence, locale)
    gateway = ProviderGateway(ledger, transport=transport)
    row = {"locale": locale, "status": "FAIL", "selected_fields": arguments,
           "operation_id": operation, "profile_fingerprint": profile.fingerprint,
           "request_fingerprint": request.fingerprint(profile),
           "selection_authority": {"source": "EXPLICIT_USER_BEFORE_REQUEST_APPROVAL",
                                   "public_api": "AudioDraftSelection", "values": selection_values,
                                   "derived_argument_authority": selected_arguments},
           "separate_submit": False, "speech_or_audio_render": "NOT_RUN",
           "original_source": {"bytes": len(literal), "sha256": digest(literal)}}
    primary = None
    try:
        require(service.jobs() == (), "A fresh proposal already has an assistant job.")
        reviewed = propose_local_plan(service, gateway, profile, instruction, scope,
            approval=approval, operation_id=operation, cancelled=cancelled, profile_store=profiles,
            audio_selection=selection)
        require(service.jobs() == () and not list(output.iterdir()),
                "Proposal review admitted work before the separate approval.")
        row["jobs_before_separate_submit"] = 0
        check_reviewed(reviewed, scope, arguments)
        rows = ledger.report(operation)
        require(len(rows) == len(transport.calls) == 1
                and transport.calls[0]["status"] == "RECEIVED"
                and rows[0]["state"] == "complete" and rows[0]["estimate_micros"] == 0
                and rows[0]["request_hash"] == request.fingerprint(profile)
                and rows[0]["output_sha256"] == transport.calls[0]["response_sha256"],
                "The actual response and original zero-cost one-call ledger disagree.")
        raw_response = identity.read(evidence / (locale + "-response.bin"), MAX_RESPONSE)
        require(digest(raw_response) == transport.calls[0]["response_sha256"],
                "The original model response changed before provenance observation.")
        raw_wire = json.loads(raw_response.decode("utf-8-sig"))
        raw_plan = json.loads(raw_wire["choices"][0]["message"]["content"])
        raw_arguments = raw_plan["steps"][0]["arguments"]
        reviewed_arguments = dict(reviewed.steps[0].arguments)
        require(type(raw_arguments) is dict, "The original model arguments are not an object.")
        row["selection_provenance"] = {
            "raw_response_sha256": digest(raw_response), "raw_response_modified": False,
            "raw_model_arguments": raw_arguments, "reviewed_arguments": reviewed_arguments,
            "raw_arguments_equal_reviewed": json.dumps(raw_arguments, sort_keys=True,
                separators=(",", ":"), allow_nan=False) == json.dumps(reviewed_arguments,
                sort_keys=True, separators=(",", ":"), allow_nan=False),
            "raw_omitted_selected_fields": [key for key in selected_arguments if key not in raw_arguments],
            "raw_differing_selected_fields": [key for key in selected_arguments
                if key in raw_arguments and (type(raw_arguments[key]) is not type(selected_arguments[key])
                    or raw_arguments[key] != selected_arguments[key])],
            "reviewed_selection_authority": "PUBLIC_AUDIO_DRAFT_SELECTION_API"}
        require(identity.read(original) == literal, "Proposal review changed the authored source.")
        # The operator authorized this separate local draft action. The model
        # never supplies this call or its authority, and no render is requested.
        job = service.submit(reviewed)
        row.update(separate_submit=True, job_id=job)
        require(len(service.jobs()) == 1, "Separate approval admitted an unexpected job count.")
        outcome = service.run(job, cancelled=cancelled)
        require(outcome.status == "complete", "The separately approved draft did not complete: " + outcome.message)
        checkpoint = identity.read(service.store.path(job), 4 * 1024**2)
        snapshot = studio_results(service.get(job))
        result = current_studio_result(service, snapshot, 0)
        typed = ProductionPlan.from_dict(result["production_plan"])
        defaults = {"voice": "sapi5:default", "language": arguments["language"]}
        require(result["rendered"] is False and result["studio_defaults"] == defaults
                and not list(output.iterdir()), "The draft rendered or changed its parser defaults.")
        require(typed.title == arguments["title"] and typed.original_script == arguments["text"]
                and typed.input_kind == "narration"
                and all(role.language == arguments["language"] for role in typed.roles)
                and typed.output_format == "flac" and typed.export_stems is False,
                "The typed production plan lost a literal or selected field.")
        studio = StudioController.from_production_plan(app.root, typed, studio_defaults=defaults)
        require(studio.plan() == typed and studio.title == arguments["title"]
                and studio.language == arguments["language"], "Studio lost the reviewed typed defaults.")
        project = studio.save_in_library()
        reopened = StudioController(private_root=app.root).open(project)
        require(reopened.plan() == typed and reopened.title == arguments["title"]
                and reopened.language == arguments["language"], "Saved Studio fields changed on reopen.")
        require(identity.read(service.store.path(job), 4 * 1024**2) == checkpoint
                and identity.read(original) == literal
                and len(transport.calls) == 1 and len(service.jobs()) == 1,
                "Studio persistence changed its original source, checkpoint or one-call scope.")
        row.update(status="PASS", typed_plan=typed.to_dict(), studio_defaults=defaults,
                   project=str(project), saved_project=write_bytes(
                       evidence / (locale + "-project.json"), identity.read(project, 4 * 1024**2)),
                   original_job=write_bytes(evidence / (locale + "-job.json"), checkpoint),
                   saved_reopened_equal=True, literal_source_unchanged=True,
                   job_checkpoint_unchanged=True, model_calls=1)
    except BaseException as error:
        primary = error
        row["error"] = type(error).__name__ + ": " + str(error)
    finally:
        row["transport"] = transport.calls
        try:
            row["ledger"] = ledger.report(operation)
            row["jobs_after"] = len(service.jobs())
            if row["separate_submit"] is False:
                require(row["jobs_after"] == 0 and not list(output.iterdir()),
                        "A refused proposal created work without the separate approval.")
            write_json(evidence / (locale + "-result.json"), row)
        except BaseException as error:
            primary = retain_error(primary, error, "Actual case evidence")
    return row, primary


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


def owned_policy(command):
    from carr_library.audio.capture_process import run_process, wait_for_cleanup
    from carr_library.audio.capture_types import AudioBudget, AudioCleanupPending
    try:
        return run_process(command, owned_tree=True, allow_failure=True,
            budget=AudioBudget(timeout=30, max_log_bytes=128 * 1024))
    except AudioCleanupPending as error:
        wait_for_cleanup(error)
        raise


class ObservedServer:
    """Guard the original start, then release extra readers after original stop."""
    def __init__(self, identity, helper, args, evidence, policy_script, policy_sha):
        self.identity, self.helper, self.args, self.evidence = identity, helper, args, evidence
        self.policy_script, self.policy_sha = policy_script, policy_sha
        self.original_start, self.original_stop = helper.start_owned_process, helper.stop_owned_process
        self.native_holds = ExitStack()
        self.native_stream = self.observation = self.child = None
        self.starts = self.stops = 0
        self.row = {"status": "NOT_STARTED", "original_start_delegations": 0,
                    "original_stop_delegations": 0, "owned_family_stopped": False,
                    "native_reader_released_after_family": False}

    def admit(self, command, options):
        identity, helper = self.identity, self.helper
        require(type(command) is list and command and all(type(x) is str for x in command)
                and set(options) == {"cwd", "env"}, "The original launch shape changed.")
        program = Path(command[0])
        native = identity.checked_directory(program.parent)
        temporary = identity.checked_directory(native.parent)
        temp_root = identity.checked_directory(self.args.work / "native-temp")
        require(native.name == "native" and temporary.parent == temp_root
                and re.fullmatch(r"resonance-qwen-owned-[a-z0-9_]{8}", temporary.name)
                and program.name == "llama-server.exe"
                and Path(tempfile.gettempdir()).resolve(strict=True) == temp_root,
                "The native image is outside the original fresh TEMP subtree.")
        require(command == helper._command(program, self.args.runtime_manifest.parent)
                and options["cwd"] == native
                and options["env"] == helper._environment(native, temporary),
                "The original server argv, cwd or environment was changed.")
        info = identity.plain(program)
        require(info.st_size == SERVER_BYTES, "The original native executable size changed.")
        self.native_stream = self.native_holds.enter_context(identity.verified_reader(program))
        held_bytes(self.native_stream, SERVER_BYTES, SERVER_SHA256)
        request = {"schema": "resonance.qwen-selected.native-rule-request/1",
            "program": str(program), "size": SERVER_BYTES, "sha256": SERVER_SHA256,
            "native_root": str(native), "temporary_root": str(temp_root),
            "original_lock_sha256": LOCK_SHA256, "qualifier_pid": os.getpid(),
            "policy_prefix": self.args.policy_prefix,
            "outer_phase_record": str(self.args.policy_phase_record),
            "outer_phase_sha256": self.args.policy_phase_sha256}
        request_path = self.evidence / "native-rule-request.json"
        request_row = write_json(request_path, request)
        require(digest(identity.read(self.policy_script, 1024**2)) == self.policy_sha,
                "The admitted policy script changed before the original launch.")
        powershell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        response_path = self.evidence / "native-rule-response.json"
        result = owned_policy([str(powershell), "-NoLogo", "-NoProfile", "-NonInteractive",
            "-ExecutionPolicy", "Bypass", "-File", str(self.policy_script),
            "-Phase", "AdmitServer", "-Bundle", str(self.args.bundle),
            "-Product", str(self.args.product), "-Work", str(self.args.work),
            "-Request", str(request_path), "-RequestSha256", request_row["sha256"],
            "-Response", str(response_path), "-PolicyPrefix", self.args.policy_prefix])
        write_bytes(self.evidence / "native-rule-stdout.txt", result.stdout)
        write_bytes(self.evidence / "native-rule-stderr.txt", result.stderr)
        require(result.returncode == 0, "The dynamic native image policy was not admitted.")
        receipt = json.loads(identity.read(response_path, 128 * 1024))
        require(receipt.get("schema") == "resonance.qwen-selected.native-rule/1"
                and receipt.get("status") == "PASS"
                and receipt.get("program") == str(program)
                and receipt.get("program_sha256") == SERVER_SHA256
                and receipt.get("request_sha256") == request_row["sha256"]
                and receipt.get("policy_prefix") == self.args.policy_prefix,
                "The actual native policy receipt does not bind this exact held launch.")
        held_bytes(self.native_stream, SERVER_BYTES, SERVER_SHA256)
        self.row.update(program=str(program), argv=list(command), cwd=str(native),
                        environment=dict(options["env"]), request=request_row,
                        policy=receipt, original_server_sha256=SERVER_SHA256)
        return program

    def _release(self):
        require(self.child is None or (self.child.poll() is not None
                and getattr(self.child, "_carr_family_quiescent", False)),
                "Do not release the native image while its original family is live.")
        primary = None
        if self.native_stream is not None:
            try:
                held_bytes(self.native_stream, SERVER_BYTES, SERVER_SHA256)
                self.row["original_server_unchanged"] = True
            except BaseException as error:
                primary = error
        if self.observation is not None:
            try:
                self.row["native_observation_after_stop"] = self.observation.settled()
            except BaseException as error:
                primary = retain_error(primary, error, "Retained native process observation")
            try:
                self.observation.close()
            except BaseException as error:
                primary = retain_error(primary, error, "Native observation handle close")
            self.observation = None
        try:
            self.native_holds.close()
        except BaseException as error:
            primary = retain_error(primary, error, "Held native image release")
        self.native_stream = None
        self.row["native_reader_released_after_family"] = True
        if primary is not None:
            raise primary.with_traceback(primary.__traceback__)

    def start(self, command, **options):
        require(self.starts == 0, "A second native model launch is not authorized.")
        self.starts += 1
        try:
            program = self.admit(command, options)
            self.row["original_start_delegations"] += 1
            self.child = self.original_start(command, **options)
            require(type(self.child).__name__ == "JobProcess",
                    "The original Windows native family owner is required.")
            self.observation = self.identity.NativeObservation(self.child.pid, program)
            self.row.update(status="RUNNING", pid=self.child.pid,
                            process_owner=type(self.child).__name__)
            return self.child
        except BaseException as error:
            primary = error
            if self.child is not None:
                try:
                    self.row["original_stop_delegations"] += 1
                    self.original_stop(self.child)
                    self.row["owned_family_stopped"] = bool(
                        getattr(self.child, "_carr_family_quiescent", False))
                except BaseException as cleanup:
                    primary = retain_error(primary, cleanup, "Post-spawn original cleanup")
            try:
                self._release()
            except BaseException as cleanup:
                primary = retain_error(primary, cleanup, "Failed launch reader cleanup")
            raise primary.with_traceback(primary.__traceback__)

    def stop(self, child):
        require(child is self.child and self.stops == 0, "Unexpected original native stop target.")
        self.stops += 1
        primary, result = None, None
        try:
            self.row["original_stop_delegations"] += 1
            result = self.original_stop(child)
            require(result is True and child.poll() is not None
                    and getattr(child, "_carr_family_quiescent", False),
                    "The original owner did not confirm complete family settlement.")
            self.row.update(status="STOPPED", owned_family_stopped=True)
        except BaseException as error:
            primary = error
        try:
            self._release()
        except BaseException as error:
            primary = retain_error(primary, error, "Original stop reader cleanup")
        if primary is not None:
            raise primary.with_traceback(primary.__traceback__)
        return result

    def __enter__(self):
        self.helper.start_owned_process, self.helper.stop_owned_process = self.start, self.stop
        return self

    def __exit__(self, error_type, error, traceback):
        primary = error
        try:
            if self.child is not None and not getattr(self.child, "_carr_family_quiescent", False):
                try:
                    self.row["original_stop_delegations"] += 1
                    self.original_stop(self.child)
                    self.row["owned_family_stopped"] = bool(
                        getattr(self.child, "_carr_family_quiescent", False))
                except BaseException as cleanup:
                    primary = retain_error(primary, cleanup, "Final original family settlement")
            if self.native_stream is not None or self.observation is not None:
                try:
                    self._release()
                except BaseException as cleanup:
                    primary = retain_error(primary, cleanup, "Final native held release")
        finally:
            self.helper.start_owned_process = self.original_start
            self.helper.stop_owned_process = self.original_stop
        if primary is not None and primary is not error:
            raise primary.with_traceback(primary.__traceback__)
        return False


def hold_setup(held, identity, args, manifest):
    from carr_library.installed_setup import MODEL_REQUIRED
    prefix = "tools/qwen-setup/"
    expected = {
        "SetupLocalModel.cmd": "packaging/SetupLocalModel.cmd",
        "StartLocalModel.cmd": "packaging/StartLocalModel.cmd",
        HELPER_NAME: "packaging/setup_local_model.py",
        **{prefix + name: "packaging/qwen-setup/" + name for name in
           ("source-lock.json", "LLAMA_LICENSE.txt", "LLVM_LICENSE.txt",
            "QWEN_LICENSE.txt", "QWEN_MODEL_CARD.md")}}
    selected = {name for name in manifest["files"]
                if name.startswith(prefix) or name in ("SetupLocalModel.cmd", "StartLocalModel.cmd")}
    require(set(expected) == set(MODEL_REQUIRED) == selected,
            "The exact eight shipped Qwen source/notice/command files are required.")
    contents, records, readers = {}, {}, []
    for name, source_name in expected.items():
        source = identity.read(args.product / "carr-library" / source_name, 1024**2)
        require(git_blob(source) == SOURCE_PINS[source_name],
                "An original Qwen source or notice differs from the fixed product.")
        stream = held.enter_context(identity.verified_reader(args.bundle / name))
        raw = held_bytes(stream, len(source), digest(source))
        require(manifest["files"][name] == digest(raw),
                "The shipped helper is not bound by the received core manifest.")
        contents[name] = raw
        readers.append((stream, len(raw), digest(raw)))
        records[name] = {"bytes": len(raw), "sha256": digest(raw), "git_blob": git_blob(raw)}
    helper = identity.load_bytes("canonical_qwen_selected_original_setup",
                                 args.bundle / HELPER_NAME, contents[HELPER_NAME])
    lock, raw = helper.inputs()
    require(helper.LOCK_SHA256 == LOCK_SHA256 and digest(raw) == LOCK_SHA256
            and helper.MODEL == MODEL and helper.ENDPOINT + "/v1" == ENDPOINT
            and helper.START_SECONDS == 300
            and lock["runtime"]["files"]["llama-server.exe"]
                == {"bytes": SERVER_BYTES, "sha256": SERVER_SHA256}
            and len(lock["runtime"]["files"]) == 36,
            "The shipped helper's original native/model authority changed.")
    return helper, records, readers


def run_native(identity, helper, args, evidence, report):
    require(args.authorize_selected_drafts and args.allow_loopback
            and args.runtime_manifest is not None and args.output is None
            and args.policy_script is not None and args.policy_phase_record is not None,
            "The exact prepared runtime and separate two-proposal authorization are required.")
    require(re.fullmatch(r"[A-Za-z0-9-]{1,100}", args.policy_prefix or "")
            and re.fullmatch("[0-9a-f]{64}", args.policy_sha256 or "")
            and re.fullmatch("[0-9a-f]{64}", args.policy_phase_sha256 or "")
            and re.fullmatch("[0-9a-f]{64}", args.runtime_manifest_sha256 or ""),
            "Fixed policy and prepared-runtime identities are required.")
    args.runtime_manifest = Path(helper._external(args.runtime_manifest))
    require(args.runtime_manifest == args.work / "qwen-runtime" / helper.MANIFEST,
            "Use the actual new runtime prepared for this qualification work root.")
    require(args.runtime_manifest.name == helper.MANIFEST
            and digest(identity.read(args.runtime_manifest)) == args.runtime_manifest_sha256,
            "The original preparation receipt manifest changed.")
    phase_raw = identity.read(args.policy_phase_record, 128 * 1024)
    require(digest(phase_raw) == args.policy_phase_sha256,
            "The outer fixed-policy phase changed.")
    policy_script = Path(args.policy_script).absolute()
    require(digest(identity.read(policy_script, 1024**2)) == args.policy_sha256,
            "The independently reviewed policy script changed.")
    report["external_socket_before"] = socket_denial()
    write_json(evidence / "external-socket-before.json", report["external_socket_before"])
    stop = threading.Event()
    started = time.monotonic()
    cancelled = lambda: stop.is_set() or time.monotonic() - started >= QUALIFICATION_SECONDS
    outcomes, failures, ready = [], [], []

    def on_ready(info):
        require(not ready and info["endpoint"] + "/v1" == ENDPOINT
                and info["model_alias"] == MODEL and info["source_lock_sha256"] == LOCK_SHA256
                and info["api_weight_attestation"] is False and info["pid"] == guard.child.pid,
                "Readiness does not belong to this original owned native server.")
        ready.append(dict(info))
        try:
            for case in cases():
                row, error = actual_case(identity, args.work / ("library-" + case["locale"]),
                                         evidence, case, cancelled)
                outcomes.append(row)
                if error is not None:
                    failures.append(error)
                if isinstance(error, (KeyboardInterrupt, SystemExit)):
                    raise error
        finally:
            stop.set()

    def diagnostics(raw):
        report["original_native_output"] = write_bytes(evidence / "native-output.bin", raw)

    primary = None
    guard = ObservedServer(identity, helper, args, evidence, policy_script, args.policy_sha256)
    try:
        with guard:
            try:
                report["original_run"] = helper.run(args.runtime_manifest, cancelled=cancelled,
                                                    on_ready=on_ready, diagnostics=diagnostics)
                require(report["original_run"] == {"status": "STOPPED",
                    "endpoint": helper.ENDPOINT, "owned_family_stopped": True},
                    "The original shipped run did not finish with its native family stopped.")
            except BaseException as error:
                primary = error
    except BaseException as error:
        primary = retain_error(primary, error, "Native observation context exit")
    finally:
        report.update(ready=ready, cases=outcomes, native_owner=guard.row,
                      elapsed_seconds=time.monotonic() - started)
        try:
            write_json(evidence / "native-owner.json", guard.row)
        except BaseException as error:
            primary = retain_error(primary, error, "Native ownership evidence")
    try:
        require(guard.starts == guard.stops == 1 and guard.row["owned_family_stopped"]
                and guard.row["native_reader_released_after_family"],
                "Exactly one original start/stop with settled ownership is required.")
        report["external_socket_after"] = socket_denial()
        write_json(evidence / "external-socket-after.json", report["external_socket_after"])
    except BaseException as error:
        primary = retain_error(primary, error, "Native completion proof")
    for failure in failures:
        primary = retain_error(primary, failure, "Independent selected-field proposal")
    if primary is not None:
        raise primary.with_traceback(primary.__traceback__)
    require(len(ready) == 1 and len(outcomes) == 2
            and [row["locale"] for row in outcomes] == ["en", "uk"]
            and all(row["status"] == "PASS" and row["model_calls"] == 1 for row in outcomes),
            "Both actual one-call proposals and typed persisted drafts are required.")


def execute(args):
    from carr_library.audio.jobs import checked_directory, verified_reader
    from carr_library.installation_lease import plain

    require(args.source_commit == PRODUCT and args.source_tree == PRODUCT_TREE,
            "Use the one fixed original product source.")
    require(re.fullmatch("[0-9a-f]{64}", args.bundle_manifest_sha256)
            and re.fullmatch("[0-9a-f]{64}", args.probe_sha256),
            "Exact core and qualifier identities are required.")
    args.product = checked_directory(args.product)
    args.bundle = checked_directory(args.bundle)
    args.work = checked_directory(args.work)
    require(not args.work.is_relative_to(args.bundle) and not args.work.is_relative_to(args.product)
            and not args.bundle.is_relative_to(args.work) and not args.product.is_relative_to(args.work),
            "Qualification work must be outside the received product and source trees.")
    evidence = args.work / ("selected-fields-" + args.mode)
    require(not evidence.exists(), "Qualification evidence is never overwritten.")
    evidence.mkdir(mode=0o700)
    report = {"schema": "resonance.qwen-selected-fields.installed/1",
              "status": "FAIL", "mode": args.mode, "source_commit": PRODUCT,
              "source_tree": PRODUCT_TREE, "model": MODEL,
              "speech_or_audio_render": "NOT_RUN", "whole_product_acceptance": "NOT_CLAIMED",
              "general_language_quality": "NOT_CLAIMED",
              "firewall": "EXTERNAL_FIXED_POLICY_REQUIRED", "error": None}
    primary = None
    try:
        with ExitStack() as held:
            own_path = Path(__file__).absolute()
            own_info = plain(own_path)
            own_stream = held.enter_context(verified_reader(own_path))
            held_bytes(own_stream, own_info.st_size, args.probe_sha256)
            identity_path = own_path.with_name(IDENTITY_NAME)
            info = plain(identity_path)
            identity_stream = held.enter_context(verified_reader(identity_path))
            raw = held_bytes(identity_stream, info.st_size, IDENTITY_SHA256)
            require(git_blob(raw) == IDENTITY_BLOB, "The reused public installed verifier changed.")
            identity = types.ModuleType("canonical_qwen_selected_identity")
            identity.__file__ = str(identity_path)
            exec(compile(raw, str(identity_path), "exec"), identity.__dict__)
            before = identity.source_identity(args.product, PRODUCT, PRODUCT_TREE)
            manifest, installed = identity.installed_identity(
                args.bundle, args.product, PRODUCT, PRODUCT_TREE, args.bundle_manifest_sha256)
            require(installed["python_files"] == INSTALLED_PYTHON_FILES,
                    "The whole installed application Python inventory changed.")
            for relative, expected in SOURCE_PINS.items():
                require(git_blob(identity.read(args.product / "carr-library" / relative)) == expected,
                        "An independently pinned product dependency changed: " + relative)
            report["installed_before"] = installed
            write_json(evidence / "source-before.json", before)
            readers = []
            try:
                helper, support, readers = hold_setup(held, identity, args, manifest)
                report["shipped_qwen_support"] = support
                if args.mode == "prepare":
                    require(args.accept_licenses and args.output is not None
                            and args.runtime_manifest is None and not args.authorize_selected_drafts
                            and args.output.absolute() == args.work / "qwen-runtime",
                            "Only explicit original download consent prepares this new runtime.")
                    report["preparation"] = helper.prepare(args.output)
                    result = report["preparation"]
                    require(result["status"] == "PREPARED" and result["registered"] is False
                            and result["model_alias"] == MODEL and result["endpoint"] + "/v1" == ENDPOINT,
                            "Original shipped preparation did not finish without registration.")
                    manifest_path = Path(result["manifest"])
                    report["prepared_manifest"] = write_bytes(
                        evidence / "prepared-runtime-manifest.json", identity.read(manifest_path))
                else:
                    with ExitStack() as policy_held:
                        policy_readers = []
                        for path, expected in ((args.policy_script, args.policy_sha256),
                                               (args.policy_phase_record, args.policy_phase_sha256)):
                            require(path is not None and expected is not None,
                                    "The native qualification requires original policy bytes.")
                            item = plain(path)
                            stream = policy_held.enter_context(verified_reader(path))
                            held_bytes(stream, item.st_size, expected)
                            policy_readers.append((stream, item.st_size, expected))
                        try:
                            run_native(identity, helper, args, evidence, report)
                        finally:
                            policy_primary = sys.exc_info()[1]
                            for stream, size, expected in policy_readers:
                                try:
                                    held_bytes(stream, size, expected)
                                except BaseException as error:
                                    if policy_primary is None:
                                        raise
                                    retain_error(policy_primary, error, "Final held policy readback")
                report["loaded_installed_modules"] = identity.loaded_origins(Path(sys.prefix).resolve(strict=True))
            except BaseException as error:
                primary = error
            finally:
                try:
                    after = identity.source_identity(args.product, PRODUCT, PRODUCT_TREE)
                    after_manifest, after_installed = identity.installed_identity(
                        args.bundle, args.product, PRODUCT, PRODUCT_TREE, args.bundle_manifest_sha256)
                    require(before == after and manifest == after_manifest and installed == after_installed,
                            "Source or installed application bytes changed during qualification.")
                    for stream, size, expected in readers:
                        held_bytes(stream, size, expected)
                    held_bytes(own_stream, own_info.st_size, args.probe_sha256)
                    held_bytes(identity_stream, info.st_size, IDENTITY_SHA256)
                    report["installed_after"] = after_installed
                    report["source_after_equal"] = True
                    write_json(evidence / "source-after.json", after)
                except BaseException as error:
                    primary = retain_error(primary, error, "Final installed/source readback")
    except BaseException as error:
        primary = retain_error(primary, error, "Held qualification context")
    report["held_contexts_exited"] = True
    report["status"] = "PASS" if primary is None else "FAIL"
    if primary is not None:
        report["error"] = type(primary).__name__ + ": " + str(primary)
    try:
        write_json(evidence / "qualification.json", report)
    except BaseException as error:
        primary = retain_error(primary, error, "Final qualification evidence")
    if primary is not None:
        raise primary.with_traceback(primary.__traceback__)
    print(json.dumps({"status": report["status"], "mode": args.mode,
                      "source_commit": PRODUCT, "model": MODEL}, sort_keys=True), flush=True)
    return 0


def parser():
    value = argparse.ArgumentParser(description=__doc__)
    value.add_argument("mode", choices=("prepare", "qualify"))
    for name in ("bundle", "product", "work"):
        value.add_argument("--" + name, required=True, type=Path)
    for name in ("source-commit", "source-tree", "bundle-manifest-sha256", "probe-sha256"):
        value.add_argument("--" + name, required=True)
    value.add_argument("--output", type=Path)
    value.add_argument("--runtime-manifest", type=Path)
    value.add_argument("--runtime-manifest-sha256")
    value.add_argument("--accept-licenses", action="store_true")
    value.add_argument("--authorize-selected-drafts", action="store_true")
    value.add_argument("--allow-loopback", action="store_true")
    value.add_argument("--policy-script", type=Path)
    value.add_argument("--policy-sha256")
    value.add_argument("--policy-prefix")
    value.add_argument("--policy-phase-record", type=Path)
    value.add_argument("--policy-phase-sha256")
    return value


def main(argv=None):
    from carr_library.installation_lease import installed_entrypoint

    @installed_entrypoint
    def admitted(arguments):
        return execute(parser().parse_args(arguments))

    return admitted(argv)


if __name__ == "__main__":
    raise SystemExit(main())
