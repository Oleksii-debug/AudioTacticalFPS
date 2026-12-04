"""Source contracts for installed voice qualification; no model, audio or native launch.

Receipt envelopes and the preparation delegate below are explicit inert fixtures.
Saved assistant jobs, typed Studio projects, resource policies and held-file
readers use the real application. They do not attest an installed/native run.
"""
from contextlib import ExitStack
from copy import deepcopy
from dataclasses import replace
import importlib.util
import json
from pathlib import Path
import sys
import threading
from types import SimpleNamespace

import pytest


ROOT = Path(__file__).resolve().parents[2]


def load_script(name):
    path = ROOT / "scripts" / name
    spec = importlib.util.spec_from_file_location("contract_" + path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def api():
    return load_script("qualify_omnivoice_drafts_installed.py")


@pytest.fixture(scope="module")
def primitives():
    return load_script("qualify_omnivoice_avx2_product.py")


def arguments(api, tmp_path, mode="qualify"):
    outer = tmp_path / "receiver"
    bundle = outer / "received" / "Universal-Research-Library"
    work, product = outer / "voice-selected", tmp_path / "product"
    for path in (bundle, work, product):
        path.mkdir(parents=True, exist_ok=True)
    argv = [mode, "--bundle", str(bundle), "--product", str(product),
            "--work", str(work), "--source-commit", api.PRODUCT,
            "--source-tree", api.PRODUCT_TREE,
            "--bundle-manifest-sha256", "a" * 64, "--probe-sha256", "b" * 64]
    argv.append("--accept-public-inputs" if mode == "prepare" else "--authorize-selected-drafts")
    return api.parser().parse_args(argv)


def installed_fixture():
    # This is deliberately an inert envelope, not a fabricated host attestation.
    return {"python_files": 480, "fixture": "source-contract-only"}


def prior_receipt(api):
    rows = []
    for case in api.cases():
        rows.append({
            "locale": case["locale"], "status": "PASS",
            "selected_fields": deepcopy(case["arguments"]),
            "separate_submit": True, "jobs_before_separate_submit": 0,
            "model_calls": 1, "jobs_after": 1, "saved_reopened_equal": True,
            "literal_source_unchanged": True, "job_checkpoint_unchanged": True,
            "speech_or_audio_render": "NOT_RUN",
        })
    return {
        "schema": "resonance.qwen-selected-fields.installed/1",
        "status": "PASS", "mode": "qualify", "source_commit": api.PRODUCT,
        "source_tree": api.PRODUCT_TREE, "model": "qwen2.5-7b-instruct-q4_k_m",
        "installed_before": installed_fixture(), "installed_after": installed_fixture(),
        "held_contexts_exited": True, "source_after_equal": True,
        "speech_or_audio_render": "NOT_RUN",
        "original_run": {"status": "STOPPED", "endpoint": "http://127.0.0.1:18089",
                         "owned_family_stopped": True},
        "native_owner": {"original_start_delegations": 1, "original_stop_delegations": 1,
                         "owned_family_stopped": True, "native_reader_released_after_family": True},
        "cases": rows,
    }


def forbidden(*args, **kwargs):
    pytest.fail("A source contract must not enumerate native voices or render audio.")


def saved_inputs(api, tmp_path):
    from carr_library.application import LibraryApp
    from carr_library.assistant import AssistantService
    from carr_library.assistant.models import Plan, Scope, Step
    from carr_library.assistant.production import LocalProduction
    from carr_library.assistant.studio_handoff import current_studio_result, studio_results
    from carr_library.audio.models import ProductionPlan
    from carr_library.ui.audio_studio import StudioController

    args = arguments(api, tmp_path)
    qwen = args.work.parent / "qwen-selected"
    prior = qwen / "selected-fields-qualify"
    prior.mkdir(parents=True)
    receipt, originals = prior_receipt(api), {}
    for row, case in zip(receipt["cases"], api.cases(), strict=True):
        locale, fields = case["locale"], deepcopy(case["arguments"])
        app = LibraryApp(qwen / ("library-" + locale))
        service = AssistantService(app, production=LocalProduction(
            app.root, registry=SimpleNamespace(voices=forbidden), renderer=forbidden))
        literal = app.root / "fresh-user-source.txt"
        literal.write_bytes(fields["text"].encode("utf-8"))
        plan = Plan(Scope(max_bytes=8 * 1024**2), (Step("audio.plan", fields),),
                    summary="Explicit inert source fixture; no model request.")
        reviewed = service.review(plan)
        assert service.jobs() == ()
        identity = service.submit(reviewed)
        result = service.run(identity)
        assert result.status == "complete", result.message
        current = current_studio_result(service, studio_results(service.get(identity)), 0)
        typed = ProductionPlan.from_dict(current["production_plan"])
        controller = StudioController.from_production_plan(
            app.root, typed, studio_defaults=current["studio_defaults"])
        project = controller.save_in_library()
        project_raw, job_raw = project.read_bytes(), service.store.path(identity).read_bytes()
        row.update(
            job_id=identity, project=str(project), typed_plan=typed.to_dict(),
            studio_defaults=current["studio_defaults"],
            saved_project={"bytes": len(project_raw), "sha256": api.digest(project_raw)},
            original_job={"bytes": len(job_raw), "sha256": api.digest(job_raw)},
            original_source={"bytes": literal.stat().st_size, "sha256": api.digest(literal.read_bytes())})
        (prior / (locale + "-project.json")).write_bytes(project_raw)
        (prior / (locale + "-job.json")).write_bytes(job_raw)
        for path in (project, service.store.path(identity), literal):
            originals[path] = path.read_bytes()
    raw = api.document(receipt)
    (prior / "qualification.json").write_bytes(raw)
    args.qwen_qualification_sha256 = api.digest(raw)
    evidence = args.work / "voice-qualify"
    evidence.mkdir()
    return args, receipt, originals, evidence


@pytest.mark.parametrize("mode", ["prepare", "qualify"])
def test_parser_matches_fixed_receiver_modes_and_sibling_layout(api, tmp_path, mode):
    args = arguments(api, tmp_path, mode)
    assert api.checked_layout(args) == args.work.parent
    assert args.accept_public_inputs is (mode == "prepare")
    assert args.authorize_selected_drafts is (mode == "qualify")
    assert args.source_commit == api.PRODUCT and args.source_tree == api.PRODUCT_TREE
    assert args.policy_script is None and args.toolkit_manifest_sha256 is None


def test_prior_qwen_envelope_is_read_without_mutation(api):
    value = prior_receipt(api)
    before = api.document(value)
    assert api.admit_qwen(value, installed_fixture()) is value["cases"]
    assert api.document(value) == before


@pytest.mark.parametrize("change", [
    "source", "contexts", "unsettled", "released", "boolean-start",
    "missing-uk", "changed-title", "second-model-call",
])
def test_stale_or_unsettled_prior_qwen_is_refused_before_voice(api, change):
    value = prior_receipt(api)
    if change == "source":
        value["source_commit"] = "0" * 40
    elif change == "contexts":
        value["held_contexts_exited"] = False
    elif change == "unsettled":
        value["original_run"]["status"] = "RUNNING"
    elif change == "released":
        value["native_owner"]["native_reader_released_after_family"] = False
    elif change == "boolean-start":
        value["native_owner"]["original_start_delegations"] = True
    elif change == "missing-uk":
        value["cases"].pop()
    elif change == "changed-title":
        value["cases"][0]["selected_fields"]["title"] += " changed"
    else:
        value["cases"][1]["model_calls"] = 2
    with pytest.raises(ValueError):
        api.admit_qwen(value, installed_fixture())


@pytest.mark.parametrize("raw", [
    b'{"a":1,"a":2}', b'{"a":NaN}', b'{"a":"\xff"}',
], ids=["duplicate-field", "nonfinite", "invalid-utf8"])
def test_retained_json_does_not_normalize_invalid_original_bytes(api, raw):
    original = bytes(raw)
    with pytest.raises(ValueError):
        api.json_value(raw)
    assert raw == original


@pytest.mark.parametrize("replacement", [b"modified", b"original!"], ids=["same-size", "growth"])
def test_same_descriptor_rehash_sees_real_overwrite_after_primed_buffer(api, tmp_path, replacement):
    path = tmp_path / "original.bin"
    path.write_bytes(b"original")
    with path.open("rb") as stream:
        assert stream.read(1) == b"o"  # Prime the actual BufferedReader.
        path.write_bytes(replacement)
        with pytest.raises(ValueError):
            api.held_digest(stream, 8, api.digest(b"original"))
        assert stream.tell() == 0 and not stream.closed
    assert path.read_bytes() == replacement


@pytest.mark.parametrize("locale", ["en", "uk"])
def test_actual_typed_derivative_changes_only_voice_and_new_storage_identity(api, tmp_path, locale):
    from carr_library.ui.audio_studio import StudioController

    args, _, originals, evidence = saved_inputs(api, tmp_path)
    media = args.work / "ffmpeg" / "ffmpeg.exe"
    media.parent.mkdir()
    media.write_bytes(b"inert configure-only media fixture")
    with ExitStack() as stack:
        held = api.HeldInputs(stack)
        _, selected = api.original_qwen_inputs(args, installed_fixture(), held, evidence)
        item = next(item for item in selected if item["locale"] == locale)
        profile = {"voice": "local-explicit-source-contract:voice"}
        controller, plan = api.derivative_project(item, profile, args, evidence, lambda: False)
        assert type(controller) is StudioController
        assert plan == replace(item["typed"], roles=tuple(
            replace(role, voice=profile["voice"]) for role in item["typed"].roles))
        assert plan.original_script == item["row"]["selected_fields"]["text"]
        assert plan.title == item["row"]["selected_fields"]["title"]
        assert plan.output_format == "flac" and plan.export_stems is False
        assert controller.language == locale and controller.ffmpeg == media
        assert controller.project_path != item["project"]
        retained = api.json_value((evidence / (locale + "-voice-plan.json")).read_bytes())
        assert retained == json.loads(api.document(plan.to_dict()))
        held.check()
    assert all(path.read_bytes() == raw for path, raw in originals.items())


def test_actual_qwen_jobs_and_saved_projects_are_read_under_held_originals(api, tmp_path):
    args, receipt, originals, evidence = saved_inputs(api, tmp_path)
    with ExitStack() as stack:
        held = api.HeldInputs(stack)
        declaration, selected = api.original_qwen_inputs(args, installed_fixture(), held, evidence)
        assert declaration["sha256"] == args.qwen_qualification_sha256
        assert [item["locale"] for item in selected] == ["en", "uk"]
        for item, row in zip(selected, receipt["cases"], strict=True):
            assert item["service"].get(row["job_id"]).status == "complete"
            assert item["project_raw"] == originals[item["project"]]
            assert (evidence / ("original-" + item["locale"] + "-project.json")).read_bytes() == item["project_raw"]
        assert len(held.rows) == 11 and all(not stream.closed for _, stream, _ in held.rows)
        held.check()
    assert all(stream.closed for _, stream, _ in held.rows)
    assert all(path.read_bytes() == raw for path, raw in originals.items())


def test_changed_saved_project_cannot_borrow_prior_qwen_receipt(api, tmp_path):
    args, receipt, originals, evidence = saved_inputs(api, tmp_path)
    path = Path(receipt["cases"][0]["project"])
    raw = path.read_bytes()
    # Re-encode a real, still-valid project with another title; do not alter the
    # original receipt or its retained project bytes.
    value = api.json_value(raw)
    value["title"] += " changed"
    path.write_bytes(api.document(value))
    with ExitStack() as stack:
        held = api.HeldInputs(stack)
        with pytest.raises(ValueError, match="retained actual Qwen project changed"):
            api.original_qwen_inputs(args, installed_fixture(), held, evidence)
    assert path.read_bytes() != originals[path]
    assert (args.work.parent / "qwen-selected" / "selected-fields-qualify" /
            "en-project.json").read_bytes() == originals[path]


def observer_fixture(api, primitives, tmp_path):
    from carr_library.application import LibraryApp
    from carr_library.audio import capture_process, omnivoice_avx2
    from carr_library.audio.windows_job import JobProcess
    from carr_library.ui.audio_studio import StudioController

    app = LibraryApp(tmp_path / "library")
    stack = ExitStack()
    try:
        held = api.HeldInputs(stack)
        broker, policy = api.diagnostic_broker(app, held, lambda: False)
        controller = StudioController(private_root=app.root)
        output = tmp_path / "observation"
        output.mkdir()
        observer = api.observed_studio(primitives, controller, broker, policy,
                                       omnivoice_avx2, capture_process, JobProcess)
        return stack, held, broker, policy, controller, output, observer
    except BaseException:
        stack.close()
        raise


def test_observer_binds_actual_ordinary_returned_broker_without_injection(api, primitives, tmp_path):
    stack, held, broker, policy, controller, output, observer = observer_fixture(api, primitives, tmp_path)
    with stack:
        result, native = observer.invoke("source-contract", controller._resource_broker, output)
        assert result is observer.broker and result is not broker
        assert result.root == broker.root and result.limits == broker.limits
        assert len(observer.broker_returns) == 1
        assert observer.broker_returns[0]["actual_returned_object"] is True
        assert observer.broker_returns[0]["limits"] == policy["limits"]
        assert native["calls"] == [] and native["observer_errors"] == []
        assert result.snapshot()["leases"] == []
        assert sys.getprofile() is None and threading.getprofile() is None
        held.check()


def test_observer_refuses_a_different_real_controller_and_preserves_primary(api, primitives, tmp_path):
    from carr_library.ui.audio_studio import StudioController

    stack, held, _, _, controller, output, observer = observer_fixture(api, primitives, tmp_path)
    other = StudioController(private_root=controller.private_root)
    original = RuntimeError("original caller failure after another real broker return")

    def operation():
        actual = other._resource_broker()
        assert actual.root == controller.private_root / "runtime" / "resources"
        raise original

    with stack:
        with pytest.raises(RuntimeError) as caught:
            observer.invoke("source-contract", operation, output)
        assert caught.value is original
        assert any("another library or resource policy" in row["message"] for row in observer.errors)
        assert any("Native observation failed" in note for note in original.__notes__)
        assert observer.broker_returns == []
        assert sys.getprofile() is None and threading.getprofile() is None
        saved = api.json_value((output / "source-contract-native.json").read_bytes())
        assert saved["calls"] == [] and saved["observer_errors"]
        held.check()


def test_explicit_resource_policy_is_create_only_and_preserves_original_limits(api, tmp_path):
    from carr_library.application import LibraryApp

    app = LibraryApp(tmp_path / "library")
    with ExitStack() as stack:
        held = api.HeldInputs(stack)
        broker, row = api.diagnostic_broker(app, held, lambda: False)
        policy = Path(row["after"]["path"])
        before = policy.read_bytes()
        assert row["before"] == "ABSENT"
        assert row["limits"] == {"cpu_slots": 2, "memory_bytes": 4 * 1024**3,
                                "disk_bytes": 4 * 1024**3, "min_free_disk_bytes": 256 * 1024**2,
                                "gpu_devices": [], "max_leases": 64}
        with pytest.raises(ValueError, match="already has a resource policy"):
            api.diagnostic_broker(app, held, lambda: False)
        assert policy.read_bytes() == before and broker.snapshot()["leases"] == []
        held.check()


def test_recipe_uses_original_text_segmentation_and_never_calls_a_renderer(api):
    from carr_library.audio.models import Line
    from carr_library.audio.production import plan_narration, speech_segments

    literal = "First literal  line.\n" + "Another long literal sentence with spaces. " * 2
    plan = plan_narration(literal, voice="source-contract:voice", language="uk", title="Exact literal")
    original = api.document(plan.to_dict())
    calls = []

    def limit(voice, *, cancelled):
        assert voice == "source-contract:voice" and cancelled() is False
        calls.append(voice)
        return 50

    registry = SimpleNamespace(segment_limit=limit, render=forbidden, voices=forbidden)
    result = api.speech_recipe(plan, registry, lambda: False)
    events = [event for scene in plan.scenes for event in scene.events if isinstance(event, Line)]
    expected = [(piece, part) for event in events
                for part, piece in enumerate(speech_segments(event.text, 50), 1) if piece.strip()]
    assert len(result) == len(expected) <= api.MAX_STUDIO_SEGMENTS
    assert [row["text_sha256"] for row in result] == [api.digest(piece.encode("utf-8")) for piece, _ in expected]
    assert [row["part"] for row in result] == [part for _, part in expected]
    assert all(row["language"] == "uk" and row["segment_limit"] == 50 for row in result)
    assert len(calls) == len(events) and api.document(plan.to_dict()) == original


@pytest.mark.parametrize("count,total", [(1, 2400), (4, 4200)])
def test_deadline_uses_actual_segments_without_extending_worker_budget(api, monkeypatch, count, total):
    clock = [10.0]
    monkeypatch.setattr(api.time, "monotonic", lambda: clock[0])
    deadline = api.QualificationDeadline()
    row = deadline.bind_segments(count)
    assert row["total_seconds"] == total and row["seconds_per_worker"] == 600
    assert row["reader_allowance_seconds"] == row["stop_allowance_seconds"] == 600
    for invalid in (0, 5, True, 1.0):
        with pytest.raises(ValueError):
            deadline.bind_segments(invalid)
    clock[0] = 10.0 + total - 0.01
    assert deadline() is False
    clock[0] = 10.0 + total
    with pytest.raises(TimeoutError):
        deadline()


def test_prepare_delegates_original_producer_filenames_and_retains_exact_return(api, tmp_path, monkeypatch):
    from carr_library.audio import omnivoice_avx2_contract as contract, omnivoice_avx2_setup as setup

    args = arguments(api, tmp_path, "prepare")
    artifact = args.work / "input-observations" / "producer-original.zip"
    model = args.work / "inputs" / "public-models" / "omnivoice-base-Q4_K_M.gguf"
    tokenizer = model.with_name("omnivoice-tokenizer-Q4_K_M.gguf")
    payloads = {relative: ("inert source fixture:" + relative).encode("utf-8")
                for relative in contract.ASSETS}
    assets = {relative: {"bytes": len(raw), "sha256": api.digest(raw)}
              for relative, raw in payloads.items()}
    source_bytes = {
        artifact: b"inert artifact; no extraction or native input",
        model: payloads["models/omnivoice-base-Q4_K_M.gguf"],
        tokenizer: payloads["models/omnivoice-tokenizer-Q4_K_M.gguf"],
    }
    for path, raw in source_bytes.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
    monkeypatch.setattr(contract, "ASSETS", assets)
    monkeypatch.setattr(contract, "PRODUCER_ARTIFACT", {
        "bytes": len(source_bytes[artifact]), "sha256": api.digest(source_bytes[artifact])})
    calls, returned = [], {}

    def explicit_inert_prepare(actual_artifact, actual_model, actual_tokenizer, destination,
                               *, personal_noncommercial, cancelled):
        assert (actual_artifact, actual_model, actual_tokenizer) == (artifact, model, tokenizer)
        assert personal_noncommercial is True and cancelled() is False
        assert all(path.read_bytes() == raw for path, raw in source_bytes.items())
        assert all(not stream.closed for _, stream, _ in held.rows)
        calls.append((actual_artifact.name, actual_model.name, actual_tokenizer.name))
        destination.mkdir()
        for relative, raw in payloads.items():
            path = destination / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
        manifest = destination / contract.TOOLKIT_MANIFEST
        manifest.write_bytes(api.document({"explicit_fixture": "source-only", "files": assets}))
        returned.update(
            status="LOCAL_TOOLKIT_PREPARED", manifest=str(manifest),
            manifest_sha256=api.digest(manifest.read_bytes()), runtime_family=contract.FAMILY,
            native_execution="NOT_RUN", profile_registration="NOT_RUN",
            fixture_return_must_remain_untouched={"marker": ["source-only"]})
        return returned

    monkeypatch.setattr(setup, "prepare", explicit_inert_prepare)
    report = {}
    with ExitStack() as stack:
        held = api.HeldInputs(stack)
        api.prepare_toolkit(args, held, report, lambda: False)
        assert report["toolkit_preparation"] is returned
        assert report["toolkit_preparation"]["fixture_return_must_remain_untouched"] == {"marker": ["source-only"]}
        assert calls == [("producer-original.zip", "omnivoice-base-Q4_K_M.gguf",
                          "omnivoice-tokenizer-Q4_K_M.gguf")]
        assert [row["path"] for row in report["fixed_public_inputs"]] == list(map(str, (artifact, model, tokenizer)))
        assert len(held.rows) == 10 and all(not stream.closed for _, stream, _ in held.rows)
        held.check()
    assert all(stream.closed for _, stream, _ in held.rows)
    assert all(path.read_bytes() == raw for path, raw in source_bytes.items())
    assert not (model.parent / "base").exists() and not (model.parent / "tokenizer").exists()


def test_prepare_refuses_without_explicit_acceptance_before_touching_any_input(api, tmp_path, monkeypatch):
    from carr_library.audio import omnivoice_avx2_setup as setup

    args = arguments(api, tmp_path, "prepare")
    args.accept_public_inputs = False
    monkeypatch.setattr(setup, "prepare", forbidden)
    with ExitStack() as stack:
        held = api.HeldInputs(stack)
        with pytest.raises(ValueError, match="explicit public personal-noncommercial"):
            api.prepare_toolkit(args, held, {}, lambda: False)
        assert held.rows == []
    assert list(args.work.iterdir()) == []


def test_evidence_inventory_preserves_bytes_and_reserves_the_final_receipt(api, tmp_path):
    evidence = tmp_path / "evidence"
    evidence.mkdir()
    labels = ("en-studio", "en-studio-cached", "uk-studio", "uk-studio-cached",
              "reader", "reader-en-refused", "reader-stop")
    names = [label + "-" + str(ordinal) + "-" + suffix
             for label in labels for ordinal in range(1, 5)
             for suffix in ("request.json", "stdout.bin", "stderr.bin")]
    for index, name in enumerate(names[:63]):
        (evidence / name).write_bytes(bytes([index, 0, 255]))
    admitted = api.evidence_inventory(evidence, "qualify")
    assert len(admitted["files"]) == 63 and admitted["total_bytes"] == 63 * 3
    assert admitted["max_files"] == 64
    assert all((evidence / name).read_bytes() == bytes([index, 0, 255])
               for index, name in enumerate(names[:63]))
    (evidence / names[63]).write_bytes(b"original extra stream")
    with pytest.raises(ValueError, match="complete fixed qualification evidence"):
        api.evidence_inventory(evidence, "qualify")
    assert (evidence / names[63]).read_bytes() == b"original extra stream"
    (evidence / names[63]).unlink()
    (evidence / "foreign-private.sqlite").write_bytes(b"never selected or removed")
    with pytest.raises(ValueError, match="Unexpected qualification evidence"):
        api.evidence_inventory(evidence, "qualify")
    assert (evidence / "foreign-private.sqlite").read_bytes() == b"never selected or removed"


@pytest.mark.parametrize("kind", ["denied", "missing-winerror", "timeout", "float-winerror", "reachable"])
def test_socket_proof_requires_exact_integer_10013_and_always_closes(api, monkeypatch, kind):
    calls = []
    failure = None
    if kind == "timeout":
        failure = TimeoutError("bounded source fixture")
    elif kind != "reachable":
        failure = OSError(13, "source fixture; no socket opened")
        if kind == "denied":
            failure.winerror = 10013
        elif kind == "float-winerror":
            failure.winerror = 10013.0

    class InertSocket:
        def settimeout(self, value):
            calls.append(("timeout", value))

        def connect(self, address):
            calls.append(("connect", address))
            if failure is not None:
                raise failure

        def close(self):
            calls.append(("close",))

    monkeypatch.setattr(api.socket, "socket", InertSocket)
    if kind == "denied":
        assert api.socket_denial() == {"external_socket": "DENIED", "winerror": 10013, "errno": 13}
    else:
        with pytest.raises(ValueError):
            api.socket_denial()
    assert calls == [("timeout", 3), ("connect", ("1.1.1.1", 443)), ("close",)]


@pytest.mark.parametrize("broaden", [False, True], ids=["exact-plan", "foreign-program"])
def test_policy_binds_fixed_inputs_same_run_and_exact_program_set(api, tmp_path, monkeypatch, broaden):
    args = arguments(api, tmp_path)
    outer = args.work.parent
    current = {"workflow_commit": "c" * 40, "run_id": "123456", "run_attempt": "1"}
    for key, name in (("workflow_commit", "GITHUB_SHA"), ("run_id", "GITHUB_RUN_ID"),
                      ("run_attempt", "GITHUB_RUN_ATTEMPT")):
        monkeypatch.setenv(name, current[key])
    args.policy_prefix = "resonance-canonical-receiver-123456-1-" + "d" * 32
    script = tmp_path / "invoke-canonical-receiver-offline.ps1"
    script.write_bytes(b"# explicit inert source fixture, never executed\n")
    args.policy_script = script
    args.policy_sha256 = api.digest(script.read_bytes())
    paths = (
        outer / "qwen-selected" / "selected-fields-qualify" / "qualification.json",
        args.work / "toolkit" / "toolkit.json",
        args.work / "ffmpeg" / "ffmpeg-runtime.json",
    )
    for index, path in enumerate(paths):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(api.document({"inert_source_fixture": index}))
    declarations = [{"path": str(path), "bytes": path.stat().st_size,
                     "sha256": api.digest(path.read_bytes())} for path in paths]
    policy = {"path": str(script), "bytes": script.stat().st_size, "sha256": args.policy_sha256}
    plan = {
        "schema": "resonance.canonical-core-receiver-plan/1", "operation": "omnivoice-drafts",
        "application_commit": api.PRODUCT, "application_tree": api.PRODUCT_TREE,
        "product": str(args.product), "work": str(outer), "bundle": str(args.bundle),
        "voice_work": str(args.work), "bundle_manifest_sha256": args.bundle_manifest_sha256,
        **current, "policy": policy, "qwen_qualification": declarations[0],
        "toolkit_manifest": declarations[1], "ffmpeg_manifest": declarations[2], "nvda": None,
    }
    plan_path = outer / "omnivoice-drafts-plan.json"
    plan_path.write_bytes(api.document(plan))
    programs = [str(args.bundle / relative) for relative in
                ("runtime/python.exe", "runtime/pythonw.exe", ".venv/Scripts/python.exe",
                 ".venv/Scripts/pythonw.exe")]
    programs.extend(str(args.work / relative) for relative in
                    ("toolkit/native/capability.exe", "ffmpeg/ffmpeg.exe", "ffmpeg/ffplay.exe", "ffmpeg/ffprobe.exe"))
    if broaden:
        programs.append(str(tmp_path / "foreign.exe"))
    phase = {
        "schema": "resonance.canonical-receiver.firewall-phase/1", "status": "ENFORCED_BEFORE",
        "operation": "omnivoice-drafts", "source_commit": api.PRODUCT, "source_tree": api.PRODUCT_TREE,
        "work": str(outer), "bundle": str(args.bundle), "prefix": args.policy_prefix,
        "policy_sha256": policy["sha256"], **current, "plan_path": str(plan_path),
        "plan_sha256": api.digest(plan_path.read_bytes()), "programs": programs,
        "names": [args.policy_prefix + "-fixed-" + str(i) for i in range(len(programs))],
        "server_rule_name": args.policy_prefix + "-qwen-server",
    }
    phase_path = outer / "evidence" / "firewall-omnivoice-drafts-before.json"
    phase_path.parent.mkdir()
    phase_path.write_bytes(api.document(phase))
    args.policy_phase_record = phase_path
    args.policy_phase_sha256 = api.digest(phase_path.read_bytes())
    before = {path: path.read_bytes() for path in (script, plan_path, phase_path, *paths)}
    with ExitStack() as stack:
        held = api.HeldInputs(stack)
        for path, declaration in zip(paths, declarations, strict=True):
            held.read(path, size=declaration["bytes"], sha256=declaration["sha256"])
        if broaden:
            with pytest.raises(ValueError, match="exactly the original native image set"):
                api.policy_inputs(args, held, *declarations)
        else:
            observed = api.policy_inputs(args, held, *declarations)
            assert observed["programs"] == programs and observed["policy"] == policy
            assert observed["phase"]["sha256"] == args.policy_phase_sha256
            assert observed["plan"]["sha256"] == api.digest(plan_path.read_bytes())
        held.check()
    assert all(path.read_bytes() == raw for path, raw in before.items())
