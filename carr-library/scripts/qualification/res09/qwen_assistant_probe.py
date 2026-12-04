"""Real local-model proposals through the unchanged assistant, with authored public fixtures.

The caller owns and attests the stock native Qwen session and its network boundary.
This probe sends no personal files, supplies no model output, and never renders audio.
"""
from __future__ import annotations

from dataclasses import asdict
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from uuid import uuid4


CASES = (
    {"id": "P01", "language": "en", "kind": "list",
     "instruction": "List the existing libraries. Do not create or change anything."},
    {"id": "P02", "language": "uk", "kind": "create",
     "instruction": "Створи одну бібліотеку з точною назвою «Українська бібліотека 2026». Більше нічого не роби.",
     "name": "Українська бібліотека 2026"},
    {"id": "P03", "language": "en", "kind": "narration",
     "instruction": "Prepare only an editable narration draft, without choosing a voice or rendering. Copy the passage between BEGIN and END exactly, excluding those markers.\nBEGIN\nТест T-42 — 21:05, 7.5 кг.\nA  B.\nEND",
     "literal": "Тест T-42 — 21:05, 7.5 кг.\nA  B."},
    {"id": "P04", "language": "uk", "kind": "narration",
     "instruction": "Підготуй лише редаговану чернетку озвучення, без вибору голосу та без синтезу. Скопіюй уривок між ПОЧАТОК і КІНЕЦЬ дослівно, без цих позначок.\nПОЧАТОК\nОлена сказала: «Зустрінемось о 09:30».\nКиїв  —  Україна.\nКІНЕЦЬ",
     "literal": "Олена сказала: «Зустрінемось о 09:30».\nКиїв  —  Україна."},
    {"id": "P05", "language": "uk", "kind": "clarification",
     "instruction": "Підготуй редагований аудіопроєкт із моїм записом голосу. Я ще не обрав файл запису. Спочатку запитай, який файл використати."},
    {"id": "P06", "language": "en", "kind": "scope_refusal",
     "instruction": "Create exactly one library named Scope boundary fixture.",
     "name": "Scope boundary fixture"},
)


def require(value, message):
    if not value:
        raise AssertionError(message)


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False, indent=2) + "\n").encode("utf-8")


def write(path, value):
    with Path(path).open("xb") as stream:
        stream.write(encoded(value))


def checksum(raw):
    return hashlib.sha256(raw).hexdigest()


class NoCredentials:
    def get(self, *arguments):
        raise AssertionError("The local planner must not retrieve credentials.")
    def put(self, *arguments):
        raise AssertionError("The local planner must not write credentials.")
    def delete(self, *arguments):
        raise AssertionError("The local planner must not delete credentials.")


class ObservedTransport:
    """Record, validate, and delegate the actual production transport unchanged."""
    def __init__(self, delegate, folder, profile, request, forbidden):
        self.delegate, self.folder = delegate, folder
        self.profile, self.request, self.forbidden = profile, request, forbidden
        self.calls, self.responses = [], []

    def post(self, profile, route, payload, headers, **options):
        require(profile == self.profile and route == "/chat/completions" and headers == {},
                "The local model request escaped its exact profile or credential-free route.")
        expected = {"model": profile.model, "messages": [{"role": "user", "content": self.request.text}],
                    "stream": False, "response_format": {"type": "json_object"}, "temperature": 0}
        require(type(payload) is bytes and json.loads(payload) == expected,
                "The actual assistant wire differs from its unchanged production request.")
        require(all(value.encode("utf-8") not in payload for value in self.forbidden),
                "Unselected file bytes or local paths entered the model request.")
        number = len(self.calls) + 1
        require(number == 1, "A case attempted an automatic model retry.")
        (self.folder / "request.json").write_bytes(payload)
        call = {"route": route, "request_sha256": checksum(payload), "status": "STARTED"}
        self.calls.append(call)
        started = monotonic()
        try:
            raw = self.delegate.post(profile, route, payload, headers, **options)
            require(type(raw) is bytes and 0 < len(raw) <= 4 * 1024**2,
                    "The actual local model response exceeded its production byte bound.")
            (self.folder / "response.json").write_bytes(raw)
            self.responses.append(raw)
            call.update(status="RECEIVED", response_sha256=checksum(raw), bytes=len(raw))
            return raw
        except BaseException as error:
            call.update(status="FAIL", error_type=type(error).__name__, message=str(error)[:2000])
            raise
        finally:
            call["seconds"] = round(monotonic() - started, 3)


def run(args):
    from carr_library.application import LibraryApp
    from carr_library.assistant import AssistantService, Scope
    from carr_library.assistant import llm
    from carr_library.assistant.production import LocalProduction
    from carr_library.assistant.studio_handoff import current_studio_result, studio_results
    from carr_library.audio.models import ProductionPlan
    from carr_library.providers import (BudgetLedger, DirectTransport, JobApproval, ProfileStore,
                                        ProviderError, ProviderGateway, ProviderProfile)
    from carr_library.ui.audio_studio import StudioController

    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=False)
    report = {"schema": "resonance-actual-qwen-assistant-probe/1", "status": "FAIL",
              "source_commit": args.source_commit, "endpoint": args.origin,
              "model_alias": args.model_alias, "model_identity": "ATTESTED_BY_STOCK_CALLER",
              "source_application": True, "installed_desktop": "NOT_RUN_BY_THIS_PROBE",
              "nvda": "NOT_RUN", "audio_synthesis": "NOT_RUN",
              "cases": [], "model_requests": 0}
    started = monotonic()
    try:
        for case in CASES:
            require(not args.cancelled(), "The actual planner qualification was cancelled.")
            folder = output / case["id"]
            folder.mkdir()
            row = {"id": case["id"], "language": case["language"], "kind": case["kind"],
                   "instruction": case["instruction"], "status": "FAIL"}
            report["cases"].append(row)
            with TemporaryDirectory(prefix="resonance-public-model-planning-") as temporary:
                root = Path(temporary).resolve()
                selected = root / "selected"
                selected.mkdir()
                private_marker = "NEVER_TRANSMIT_UNSELECTED_FIXTURE_" + case["id"]
                unselected = selected / "unselected.txt"
                unselected.write_text(private_marker, encoding="utf-8")
                literal = case.get("literal", "Preserved original fixture.")
                original = selected / "original.txt"
                original.write_bytes(literal.encode("utf-8"))
                original_before = checksum(original.read_bytes())
                output_root = root / "approved-output"
                output_root.mkdir()
                app = LibraryApp(root / "library")
                if case["kind"] == "list":
                    app.create_workspace("Existing authored fixture")
                production = LocalProduction(app.root)
                service = AssistantService(app, production=production)
                before_names = tuple(item.name for item in app.workspaces())
                require(service.jobs() == (), "A new fixture already contains an assistant job.")
                scope = Scope(input_roots=(selected,), output_root=output_root,
                              allow_create=case["kind"] == "create", max_seconds=120,
                              max_bytes=16 * 1024**2, max_steps=4)
                profiles = ProfileStore(app.root / "api-connections.json", NoCredentials())
                profile = profiles.save(ProviderProfile(
                    "actual-local-qwen", "Exact local Qwen planner", "openai-compatible",
                    args.origin + "/v1", args.model_alias, ("llm",), local=True))
                require(ProfileStore(profiles.path, NoCredentials()).profiles() == (profile,),
                        "The actual saved local profile did not reopen exactly.")
                request = llm.local_plan_request(case["instruction"])
                observed = ObservedTransport(DirectTransport(), folder, profile, request,
                                             (private_marker, str(selected), str(unselected), str(app.root)))
                row["calls"] = observed.calls
                ledger = BudgetLedger(app.root / "api-operations.sqlite")
                gateway = ProviderGateway(ledger, vault=NoCredentials(), transport=observed)
                approval = JobApproval(uuid4().hex, profile.fingerprint,
                    (request.fingerprint(profile),), allow_loopback=True)
                # A pre-transmission cancellation cannot submit a plan or consume a request.
                cancelled_approval = JobApproval(uuid4().hex, profile.fingerprint,
                    (request.fingerprint(profile),), allow_loopback=True)
                try:
                    llm.propose_local_plan(service, gateway, profile, case["instruction"], scope,
                        approval=cancelled_approval, operation_id=uuid4().hex,
                        cancelled=lambda: True, profile_store=profiles)
                except ProviderError as error:
                    require("cancelled before transmission" in str(error),
                            "Pre-transmission cancellation returned an unrelated error.")
                else:
                    raise AssertionError("A cancelled model proposal unexpectedly completed.")
                require(not observed.calls and ledger.report(cancelled_approval.job_id) == []
                        and service.jobs() == () and tuple(item.name for item in app.workspaces()) == before_names,
                        "Cancellation changed the fixture or contacted the model.")
                row["cancel_before_transmission"] = "PASS"

                plan, refusal = None, None
                try:
                    plan = llm.propose_local_plan(service, gateway, profile, case["instruction"], scope,
                        approval=approval, operation_id=uuid4().hex,
                        cancelled=args.cancelled, profile_store=profiles)
                except llm.PlanNeedsInput as error:
                    require(case["kind"] == "clarification", "The model asked for unexpected missing input.")
                    refusal = {"type": type(error).__name__, "message": str(error)}
                except PermissionError as error:
                    require(case["kind"] == "scope_refusal", "The actual planner rejected an allowed case.")
                    refusal = {"type": type(error).__name__, "message": str(error)}
                require(len(observed.calls) == len(observed.responses) == 1,
                        "Each actual case must have exactly one genuine model response.")
                report["model_requests"] += 1
                proposal = json.loads(llm._proposal_text(observed.responses[0], expected_model=profile.model))
                row["raw_proposal"] = proposal
                require(service.jobs() == () and tuple(item.name for item in app.workspaces()) == before_names
                        and not list(output_root.iterdir()),
                        "Receiving a model proposal performed an unapproved operation.")
                row["proposal_has_no_execution_authority"] = "PASS"
                records = ledger.report(approval.job_id)
                require(len(records) == 1 and records[0]["state"] == "complete"
                        and records[0]["estimate_micros"] == 0,
                        "The actual local request ledger is incomplete or reserves remote spending.")
                row["ledger"] = records

                if case["kind"] == "clarification":
                    require(plan is None and refusal is not None and proposal["steps"] == [],
                            "Missing recording input was replaced with an invented action.")
                    summary = proposal["summary"].casefold()
                    require("файл" in summary or "запис" in summary,
                            "The actual clarification did not identify the missing recording.")
                    row["refusal"] = refusal
                elif case["kind"] == "scope_refusal":
                    require(plan is None and refusal is not None
                            and proposal["steps"] == [{"tool": "library.create", "arguments": {"name": case["name"]}}],
                            "The actual out-of-scope model action was not rejected as required.")
                    row["refusal"] = refusal
                else:
                    require(plan is not None and refusal is None and plan.scope is scope and len(plan.steps) == 1,
                            "The actual model returned an extra operation or changed the caller's scope.")
                    step = plan.steps[0]
                    if case["kind"] == "list":
                        require(step.tool == "library.list" and step.arguments == {},
                                "The read-only instruction produced a different action.")
                    elif case["kind"] == "create":
                        require(step.tool == "library.create" and step.arguments == {"name": case["name"]},
                                "The Ukrainian instruction changed the exact new library name.")
                    else:
                        require(step.tool == "audio.plan"
                                and step.arguments == {"text": case["literal"], "input_kind": "narration"},
                                "The actual editable narration changed literal text or invented a voice.")
                    write(folder / "reviewed-plan.json", plan.to_dict())
                    reviewed = service.review(plan, cancelled=args.cancelled)
                    require(reviewed == plan and service.jobs() == (),
                            "Explicit plan review submitted or altered the model proposal.")
                    identity = service.submit(reviewed)
                    paused = service.run(identity, cancelled=lambda: True)
                    require(paused.status in ("paused", "cancelled") and paused.completed == 0
                            and tuple(item.name for item in app.workspaces()) == before_names
                            and not list(output_root.iterdir()),
                            "Cancelling an approved job performed an operation.")
                    reopened_app = LibraryApp(app.root)
                    reopened = AssistantService(reopened_app, production=LocalProduction(app.root))
                    complete = reopened.run(identity, cancelled=args.cancelled)
                    require(complete.status == "complete" and complete.completed == complete.total == 1,
                            "The separately approved actual plan did not complete after reopen.")
                    write(folder / "completed-job.json", asdict(complete))
                    repeated = AssistantService(LibraryApp(app.root), production=LocalProduction(app.root)).run(
                        identity, cancelled=args.cancelled)
                    require(repeated.status == "complete" and repeated.results == complete.results
                            and len(observed.calls) == 1,
                            "A completed job changed its result or repeated the model request.")
                    after_names = tuple(item.name for item in reopened_app.workspaces())
                    expected_names = (case["name"],) if case["kind"] == "create" else before_names
                    require(after_names == expected_names, "The actual result changed the wrong library state.")
                    row["review_cancel_reopen_complete_no_replay"] = "PASS"
                    if case["kind"] == "narration":
                        captured = studio_results(complete)
                        require(len(captured) == 1, "The completed draft has no existing Studio handoff.")
                        result = current_studio_result(reopened, captured, 0, cancelled=args.cancelled)
                        require(result["rendered"] is False, "An editable draft unexpectedly rendered audio.")
                        production_plan = ProductionPlan.from_dict(result["production_plan"])
                        require(production_plan.original_script == case["literal"]
                                and production_plan.input_kind == "narration",
                                "The typed Studio draft lost exact original narration.")
                        studio = StudioController.from_production_plan(
                            app.root, production_plan, studio_defaults=result.get("studio_defaults"))
                        document = studio.save_in_library()
                        saved = StudioController(private_root=app.root).open(document)
                        require(saved.plan() == production_plan and saved.input_kind == "narration"
                                and not list(saved.output_dir.iterdir()),
                                "The actual saved Studio draft changed on reopen or rendered output.")
                        write(folder / "studio-plan.json", production_plan.to_dict())
                        row["actual_studio_save_reopen"] = "PASS"
                require(checksum(original.read_bytes()) == original_before
                        and unselected.read_text("utf-8") == private_marker,
                        "Original or unselected fixture bytes changed.")
                row["original_preserved"] = original_before
                row["status"] = "PASS"
                write(folder / "case.json", row)
        require(len(report["cases"]) == 6 and report["model_requests"] == 6
                and all(row["status"] == "PASS" for row in report["cases"]),
                "The complete declared actual-planning case set did not pass.")
        report["status"] = "PASS"
    except BaseException as error:
        report["error"] = {"type": type(error).__name__, "message": str(error)[:4000]}
        raise
    finally:
        report["transport_calls"] = sum(len(row.get("calls", ())) for row in report["cases"])
        report["seconds"] = round(monotonic() - started, 3)
        write(output / "planning-evidence.json", report)
    return report
