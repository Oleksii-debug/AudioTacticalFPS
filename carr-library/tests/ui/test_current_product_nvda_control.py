"""Complete consumer/source/controller boundaries; actual native NVDA NOT_RUN."""
from copy import deepcopy
from hashlib import sha256
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


controller = load("_current_product_nvda_control_contract",
                  ROOT / "scripts/qualify_current_product_nvda.py")


def source_fixture():
    methods = ["Example.test_case_" + str(number) for number in range(controller.METHOD_COUNT)]
    methods.sort()
    product = dict(commit="1" * 40, tree="2" * 40, source_tree="3" * 40, bootstrap_tree="4" * 40)
    helpers = dict(commit="5" * 40, tree="6" * 40, source_tree="7" * 40, bootstrap_tree="4" * 40)
    control = "8" * 40
    manifest = dict(schema="resonance-current-product-nvda-source-cases/1",
        product=product, helpers=helpers, required_methods=controller.METHOD_COUNT,
        modules=[dict(path="carr-library/tests/ui/fixture.py", required_methods=controller.METHOD_COUNT,
                      test_methods=methods, git_blob_sha1="9" * 40)],
        compile_files=[dict(root="control", path="fixture.py", git_blob_sha1="a" * 40, bytes=12)],
        interpreted_files=[
            dict(root="control", path=controller.OWNED_SERVICE_CLEANUP_PATH,
                 git_blob_sha1=controller.OWNED_SERVICE_CLEANUP_BLOB,
                 bytes=len((controller.CONTROL / controller.OWNED_SERVICE_CLEANUP_PATH).read_bytes())),
            dict(root="helpers", path="carr-library/scripts/vbcable_audio.ps1",
                 git_blob_sha1="ece0ea4366c1da1a4d83b3744640887bf257cbc7",
                 bytes=len((Path(os.environ["CURRENT_PRODUCT_HELPERS"]) /
                     "carr-library/scripts/vbcable_audio.ps1").read_bytes()))])
    raw_manifest = json.dumps(manifest).encode("utf-8")
    inventories = controller.expected_inventories(manifest)
    raw_log = ("".join(name.rsplit(".", 1)[1] + " (" + name + ") ... ok\n"
                       for name in inventories[0]["test_methods"])
               + "\n----------------------------------------------------------------------\nRan "
               + str(controller.METHOD_COUNT) + " tests in 0.123s\n\nOK\n").encode("utf-8")
    raw_controller = b"complete controller fixture\n"
    before = dict(product=product, helpers=helpers,
                  control=dict(commit=control, tree="b" * 40, source_tree="7" * 40, bootstrap_tree="4" * 40))
    record = dict(schema="resonance-current-product-nvda-source/1", status="PASS", source_only=True,
        required_methods=controller.METHOD_COUNT, run_id="42", run_attempt="1",
        source163=dict(status="PASS", methods=163),
        identity_before=before, identity_after=deepcopy(before),
        tests=dict(run=controller.METHOD_COUNT, failures=0, errors=0, skipped=0,
                   expected_failures=0, unexpected_successes=0),
        controller_sha256=sha256(raw_controller).hexdigest(),
        manifest=dict(bytes=len(raw_manifest), sha256=sha256(raw_manifest).hexdigest(),
                      git_blob_sha1=controller.blob(raw_manifest)),
        original_log=dict(bytes=len(raw_log), sha256=sha256(raw_log).hexdigest()),
        module_inventories=inventories,
        compiled_sources={"control:fixture.py": dict(bytes=12, sha256="c" * 64, git_blob_sha1="a" * 40)},
        interpreted_sources={row["root"] + ":" + row["path"]: dict(
            bytes=row["bytes"], sha256=sha256(((controller.CONTROL if row["root"] == "control"
                else Path(os.environ["CURRENT_PRODUCT_HELPERS"])) / row["path"]).read_bytes()).hexdigest(),
            git_blob_sha1=row["git_blob_sha1"]) for row in manifest["interpreted_files"]})
    return record, raw_log, manifest, raw_controller, raw_manifest, control, product, helpers, "42", "1"


def product_fixture(base):
    # The full manifest loaded the companion module first. Its fixture executes
    # the real new action and unchanged helper focus/key consumers on inert events.
    wiring = sys.modules["_current_product_nvda_source_0"]
    route, caller = wiring.route, wiring.caller
    scene = wiring.ReaderActionWiring("test_actual_new_action_uses_original_focus_consumer_and_one_owned_gesture")
    scene.setUp()
    try:
        scene.act()
        report, rows = deepcopy(scene.session.report), deepcopy(scene.rows)
    finally:
        scene.tearDown()
    product = wiring.new_repository(base / "current-product-fixture", 1)
    paths = {}
    for name in route.REQUIRED_MODULES:
        prefix = "carr-library/bootstrap" if name == "bootstrap" else "carr-library/src/carr_library"
        suffix = name.split(".")[1:]
        relative = Path(prefix).joinpath(*suffix)
        relative = relative / "__init__.py" if not suffix else relative.with_suffix(".py")
        path = product / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists():
            path.write_text("# complete inert source fixture\n", encoding="utf-8")
        paths[name] = relative.as_posix()
    empty_path = "carr-library/src/carr_library/ui/__init__.py"
    (product / empty_path).write_bytes(b"")
    paths["carr_library.ui"] = empty_path
    wiring.git_command(product, "add", ".")
    wiring.git_command(product, "-c", "user.name=Source contract", "-c", "user.email=source-contract@example.invalid",
                       "commit", "--quiet", "-m", "Complete finite module inventory")
    catalog = route.source_catalog(product)
    origins = {}
    for name, relative in paths.items():
        raw = route.catalog_source_bytes(product / relative, catalog[relative])
        origins[name] = dict(path=relative, bytes=len(raw), sha256=sha256(raw).hexdigest(),
                             git_blob_sha1=route.blob(raw))
    source = report["source_text"].encode("utf-8")
    digest = sha256(source).hexdigest()
    location = dict(workspace="workspace-fixture", edition="edition-fixture", revision="revision-fixture",
                    kind="logical_segment", index=1, text_sha256=digest, asset_sha256=digest)
    state = dict(kind="carr-reading-state", version=1, bookmarks=[],
        positions=[dict(location=location, updated_at="2026-12-04T00:00:00.000001Z")])
    raw_state = (json.dumps(state) + "\n").encode("utf-8")
    snapshot = dict(page=location, persisted=location,
                    state=dict(bytes=len(raw_state), sha256=sha256(raw_state).hexdigest()))
    control = "a" * 40
    identities = dict(product=route.PRODUCT, helpers=route.HELPERS,
                      control=dict(commit=control, tree="b" * 40, source_tree="c" * 40, bootstrap_tree="d" * 40))
    report.update(status="SCRIPT_SYNTH_PROCESS_PCM_OBSERVED",
        binding=dict(status="SCRIPT_SYNTH_PCM_INTERVAL_OBSERVED"),
        product=route.PRODUCT, helpers=route.HELPERS, control=control, source_commit=route.HELPERS["commit"],
        checkout_identity_before=identities, checkout_identity_after=deepcopy(identities),
        product_identity=dict(application_installed=False, source_uninstalled_required=True),
        product_module_origins_before=origins, product_module_origins_after=deepcopy(origins),
        product_owner_lifetime=dict(schema=1, gui="SETTLED", desktop="SETTLED", reader="SETTLED"))
    record = report["current_product_reader"]
    record.update(schema="resonance-current-product-reader/1", status="CURRENT_SOURCE_READER_EXERCISED",
        product=route.PRODUCT, helpers=route.HELPERS, entry="CURRENT_PRODUCTION_CONSTRUCTORS_AND_MODAL_SHOW",
        installed_product_acceptance="NOT_RUN", complete_reader_acceptance="NOT_RUN",
        source_mutation="NONE", modal_before=True, source_widget_readonly=True, reader_modal_closed=True,
        reader_window_closed=True, desktop_window_closed=True, gui_closed=True,
        source_bytes_unchanged=True, state_bytes_unchanged=True,
        actual_reader_type="carr_library.ui.reading_desk.ReadingDialog",
        actual_desk_type="carr_library.reader.reading_desk.ReadingDesk",
        actual_state_type="carr_library.reader.reading_state.ReadingState",
        source_file=dict(bytes=len(source), sha256=digest), before=snapshot, after=deepcopy(snapshot),
        executors={name: dict(owner=name, status="SETTLED", owned_threads=1,
                    requested_by_production_close=True, retained_until_stopped=True, live_threads=0)
                   for name in ("reader", "desktop")},
        focus_departure=dict(after_sequence=1, through_sequence=2, hwnd=201,
            source="Current position fixture.", event=rows[1]))
    originals = {"reader-source.txt": source, "reader-state-before.json": raw_state,
                 "reader-state-after.json": raw_state}
    return route, report, product, catalog, caller, rows, originals, control


class CurrentProductControlContracts(unittest.TestCase):
    def test_complete_original_source_methods_are_required_with_no_skips_or_relabelled_ids(self):
        values = source_fixture()
        self.assertEqual(controller.require_product_source(*values)["methods"], controller.METHOD_COUNT)
        for mutation in (
            lambda record: record["tests"].update(skipped=1),
            lambda record: record["tests"].update(run=controller.METHOD_COUNT - 1),
            lambda record: record["module_inventories"][0]["test_methods"].pop(),
            lambda record: record.update(status="FAIL"),
        ):
            changed = deepcopy(values)
            mutation(changed[0])
            with self.assertRaises(ValueError):
                controller.require_product_source(*changed)
        changed = list(deepcopy(values))
        changed[1] = changed[1].replace(b"... ok", b"... skipped 'fixture'", 1)
        changed[0]["original_log"] = dict(bytes=len(changed[1]), sha256=sha256(changed[1]).hexdigest())
        with self.assertRaisesRegex(ValueError, "original unittest stream"):
            controller.require_product_source(*changed)

    def test_source_receipt_cannot_rebind_product_helpers_controller_or_current_attempt(self):
        values = source_fixture()
        for mutation in (
            lambda record: record["identity_before"]["product"].update(source_tree="f" * 40),
            lambda record: record["identity_before"]["helpers"].update(commit="f" * 40),
            lambda record: record["identity_before"]["control"].update(commit="f" * 40),
            lambda record: record.update(run_id="43"),
            lambda record: record.update(run_attempt="2"),
        ):
            changed = deepcopy(values)
            mutation(changed[0])
            with self.assertRaisesRegex(ValueError, "another product/helper/control/run"):
                controller.require_product_source(*changed)

    def test_source_compilation_and_original_driver_manifest_and_log_are_bound(self):
        values = source_fixture()
        for mutation in (
            lambda record: record["compiled_sources"].clear(),
            lambda record: record["compiled_sources"]["control:fixture.py"].update(bytes=11),
            lambda record: record["compiled_sources"]["control:fixture.py"].update(git_blob_sha1="d" * 40),
            lambda record: record.update(controller_sha256="d" * 64),
            lambda record: record["manifest"].update(sha256="d" * 64),
            lambda record: record["original_log"].update(sha256="d" * 64),
        ):
            changed = deepcopy(values)
            mutation(changed[0])
            with self.assertRaises(ValueError):
                controller.require_product_source(*changed)

    def test_product_cleanup_requires_positive_actual_windows_and_workers_even_after_native_failure(self):
        empty = dict(product_owner_lifetime=dict(schema=1, gui="NOT_ENTERED",
                                                desktop="NOT_ENTERED", reader="NOT_ENTERED"))
        self.assertEqual(controller.product_settlement(empty)["status"], "CURRENT_PRODUCT_OWNERS_SETTLED")
        with TemporaryDirectory() as tmp:
            route, report, *_ = product_fixture(Path(tmp))
            self.assertEqual(controller.product_settlement(report)["owners"]["reader"], "SETTLED")
            report["status"] = "FAIL"
            report["current_product_reader"]["executors"]["reader"]["status"] = "SETTLED_AFTER_DEADLINE"
            report["current_product_reader"]["executors"]["reader"]["requested_by_production_close"] = False
            self.assertEqual(controller.product_settlement(report)["status"], "CURRENT_PRODUCT_OWNERS_SETTLED")
            report["current_product_reader"]["executors"]["reader"]["live_threads"] = 1
            with self.assertRaisesRegex(ValueError, "remains pending"):
                controller.product_settlement(report)
        for status in ("CREATING", "OWNED", "UNKNOWN"):
            changed = deepcopy(empty)
            changed["product_owner_lifetime"]["gui"] = status
            with self.assertRaisesRegex(ValueError, "pending or unconfirmed"):
                controller.product_settlement(changed)

    def test_complete_current_reader_consumer_rejects_changed_origins_state_focus_or_owner_receipts(self):
        with TemporaryDirectory() as tmp:
            route, report, product, catalog, caller, rows, originals, control = product_fixture(Path(tmp))
            def observe(value=report, source_originals=originals):
                return route.validate_product_observation(value, product, catalog, caller, rows,
                                                          source_originals, control)
            self.assertEqual(observe()["status"], "CURRENT_PRODUCT_READER_SCRIPT_SYNTH_PCM_OBSERVED")
            for mutation in (
                lambda value: value.update(product=route.HELPERS),
                lambda value: value["product_owner_lifetime"].update(reader="OWNED"),
                lambda value: value["current_product_reader"].update(keyboard_gestures=2),
                lambda value: value["current_product_reader"]["executors"]["reader"].update(status="SETTLED_AFTER_DEADLINE"),
                lambda value: value["current_product_reader"]["executors"]["reader"].update(requested_by_production_close=False),
                lambda value: value["current_product_reader"]["focus_departure"].update(after_sequence=2),
                lambda value: value["current_product_reader"]["after"]["persisted"].update(index=2),
                lambda value: value["product_module_origins_after"]["carr_library.application"].update(path="../foreign.py"),
            ):
                changed = deepcopy(report)
                mutation(changed)
                with self.assertRaises(ValueError):
                    observe(changed)
            for name in originals:
                changed = dict(originals)
                changed[name] += b" "
                with self.assertRaises(ValueError):
                    observe(source_originals=changed)
            path = product / report["product_module_origins_after"]["carr_library.application"]["path"]
            path.write_bytes(b"# changed current source\n")
            with self.assertRaisesRegex(ValueError, "exact product tree"):
                observe()


    def test_current_reader_consumer_binds_empty_package_bytes_and_keeps_explicit_loader_nonempty(self):
        with TemporaryDirectory() as tmp:
            route, report, product, catalog, caller, rows, originals, control = product_fixture(Path(tmp))
            def observe(value=report, selected_catalog=catalog):
                return route.validate_product_observation(value, product, selected_catalog, caller,
                                                          rows, originals, control)
            entry = report["product_module_origins_after"]["carr_library.ui"]
            self.assertEqual(entry["bytes"], 0)
            self.assertEqual(entry["git_blob_sha1"], route.blob(b""))
            self.assertEqual(observe()["status"], "CURRENT_PRODUCT_READER_SCRIPT_SYNTH_PCM_OBSERVED")
            path = product / entry["path"]
            with patch.object(Path, "open", side_effect=AssertionError("Empty controller must not open")):
                with self.assertRaisesRegex(ValueError, "empty"):
                    controller.load_file(path, "_empty_current_control_refused", route.blob(b""))
            self.assertNotIn("_empty_current_control_refused", sys.modules)
            for field, value in (("bytes", False), ("bytes", 1), ("sha256", "0" * 64),
                                 ("git_blob_sha1", "0" * 40)):
                changed = deepcopy(report)
                for name in ("product_module_origins_before", "product_module_origins_after"):
                    changed[name]["carr_library.ui"][field] = value
                with self.assertRaises(ValueError):
                    observe(changed)
            changed_catalog = deepcopy(catalog)
            changed_catalog[entry["path"]]["git_blob_sha1"] = route.blob(b"x")
            with self.assertRaises(ValueError):
                observe(selected_catalog=changed_catalog)
            changed_catalog.pop(entry["path"])
            with self.assertRaises(ValueError):
                observe(selected_catalog=changed_catalog)
            path.write_bytes(b"# changed empty tracked product source\n")
            with self.assertRaisesRegex(ValueError, "empty product source"):
                observe()
            path.unlink()
            with self.assertRaises(OSError):
                observe()

    def test_actual_emitted_focus_schema_is_required_without_inventing_names_or_relaxing_boundaries(self):
        with TemporaryDirectory() as tmp:
            route, report, product, catalog, caller, rows, originals, control = product_fixture(Path(tmp))
            def observe(value=report, events=rows):
                return route.validate_product_observation(value, product, catalog, caller,
                                                          events, originals, control)
            self.assertEqual(observe()["status"], "CURRENT_PRODUCT_READER_SCRIPT_SYNTH_PCM_OBSERVED")
            for row in rows:
                if row["kind"] == "focus":
                    self.assertEqual(set(row["focus"]),
                                     {"owned", "process_id", "hwnd", "role", "text_info", "states"})
            for field, value in (("owned", False), ("process_id", report["target_pid"] + 1),
                                 ("hwnd", 999), ("text_info", "different source position"),
                                 ("states", ["FOCUSABLE", "MULTILINE", "READONLY"])):
                changed, events = deepcopy(report), deepcopy(rows)
                events[1]["focus"][field] = value
                events[1]["focus"]["name"] = "Current source location and verification status"
                changed["current_product_reader"]["focus_departure"]["event"] = deepcopy(events[1])
                with self.assertRaises(ValueError):
                    observe(changed, events)
            for mutation in (
                lambda value: value["current_product_reader"]["focus_departure"].update(after_sequence=2),
                lambda value: value["focus_admission"]["checks"][0]["checked_qpc"].update(ticks="1"),
                lambda value: value["focus_admission"]["checks"][1]["checked_qpc"].update(ticks="99999999"),
                lambda value: value["focus_admission"]["checks"][2]["checked_qpc"].update(frequency="1001"),
                lambda value: value["keyboard"].update(sent=False),
            ):
                changed = deepcopy(report)
                mutation(changed)
                with self.assertRaises(ValueError):
                    observe(changed)
            changed, events = deepcopy(report), deepcopy(rows)
            events[1]["kind"] = "observer_error"
            changed["current_product_reader"]["focus_departure"]["event"] = deepcopy(events[1])
            with self.assertRaises(ValueError):
                observe(changed, events)


    def test_final_keeps_original_cleanup_failure_and_still_runs_independent_product_readmission(self):
        calls, original = [], ValueError("original strict endpoint cleanup refusal")
        def old_final(*args):
            calls.append("ordinary")
            raise original
        value = dict(status="CURRENT_PRODUCT_READER_SCRIPT_SYNTH_PCM_OBSERVED")
        support = type("Support", (), {})()
        support.final = old_final
        support.original = lambda *args: json.dumps(value).encode()
        support.decode = json.loads
        with (patch.dict(os.environ, OUTCOME_CURRENT_PRODUCT_SOURCE="success"),
              patch.object(controller, "source_gate", side_effect=lambda *args: calls.append("source") or {}),
              patch.object(controller, "verify_product", side_effect=lambda *args: calls.append("product") or value)):
            with self.assertRaises(ValueError) as caught:
                controller.final(type("Args", (), {"control_commit": "a" * 40})(),
                                 Path("product"), Path("helpers"), Path("evidence"),
                                 object(), support, object(), {})
        self.assertIs(caught.exception, original)
        self.assertEqual(calls, ["ordinary", "source", "product"])

    def test_primary_frames_preserve_binary_empty_and_large_integer_bytes_with_fixed_bounds(self):
        import base64
        raw = b"\0\xff" * 4000 + b'{"ticks":"9007199254740993"}'
        output = io.StringIO()
        with patch.object(sys, "stdout", output):
            metadata = controller.emit_original("fixture.bin", raw, {"fixture.bin": len(raw)})
            controller.emit_original("empty.bin", b"", {"empty.bin": 0})
            with self.assertRaises(ValueError):
                controller.emit_original("foreign.bin", b"x", {"fixture.bin": len(raw)})
            with self.assertRaises(ValueError):
                controller.emit_original("fixture.bin", raw + b"x", {"fixture.bin": len(raw)})
        lines = output.getvalue().splitlines()
        records = [json.loads(line.split(" ", 1)[1]) for line in lines]
        chunks = [row for row in records if "data_base64" in row]
        self.assertEqual(b"".join(base64.b64decode(row["data_base64"]) for row in chunks), raw)
        self.assertEqual(metadata["sha256"], sha256(raw).hexdigest())
        self.assertTrue(all(len(line.encode()) + 1 <= controller.MAX_FRAME for line in lines))
        self.assertEqual(records[-1]["bytes"], 0)
        self.assertEqual(records[-1]["chunks"], 0)

    def test_pinned_controller_loader_refuses_oversized_files_before_open_and_never_executes_wrong_blob(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "fixture.py"
            path.write_bytes(b"x" * (512 * 1024 + 1))
            with patch.object(Path, "open", side_effect=AssertionError("No oversized read")):
                with self.assertRaisesRegex(ValueError, "oversized"):
                    controller.load_file(path, "_oversized_controller_fixture", "0" * 40)
            path.write_bytes(b"raise AssertionError('Wrong bytes must not execute')\n")
            with self.assertRaisesRegex(ValueError, "complete pinned"):
                controller.load_file(path, "_wrong_controller_fixture", "0" * 40)

    def test_incomplete_readonly_data_allows_cleanup_only_after_exact_original_query_family_settlement(self):
        wiring = sys.modules["_current_product_nvda_source_0"]
        runtime = wiring.prepared_fixture()
        audio = deepcopy(runtime["audio_endpoint"])
        spec = wiring.diagnostic.query_spec("device-relations", audio, runtime, wiring.reader_helper,
            wiring.route.HELPERS, runtime["run_id"], runtime["run_attempt"])
        executable = r"C:\Windows\System32\pnputil.exe"
        request = dict(spec, executable=executable)
        request_raw = json.dumps(request).encode()
        report_raw, prepared_raw, audio_raw = b"exact original family-closed report", b"prepared", b"owned-audio"
        streams = dict(stdout=b"observed system query failure", stderr=b"")
        record = dict(schema="resonance-readonly-owned-endpoint-observation/1",
            product=wiring.route.PRODUCT, helpers=wiring.route.HELPERS, control="c" * 40,
            run_id=runtime["run_id"], run_attempt=runtime["run_attempt"], endpoint_cleanup_authority="UNCHANGED",
            request=spec, attempts=1, family_settlement="SETTLED", owned_pid=123, settled_exit_code=17,
            process_family_sources=list(wiring.family.records), status="INCOMPLETE_READ_ONLY_OBSERVATION",
            error="Original bounded diagnostic refusal.", system_executable=dict(
                path=executable, bytes=4096, sha256="a" * 64),
            request_file=dict(path="device-relations.request.json", bytes=len(request_raw),
                              sha256=sha256(request_raw).hexdigest()),
            original_audio_file=dict(path="device-relations.audio.json", bytes=len(audio_raw),
                                     sha256=sha256(audio_raw).hexdigest()))
        for key, raw in (("native_report", report_raw), ("original_preparation", prepared_raw),
                         ("original_audio", audio_raw)):
            record[key] = dict(bytes=len(raw), sha256=sha256(raw).hexdigest())
        for name, raw in streams.items():
            record[name + "_original"] = dict(path="device-relations." + name + ".bin",
                                              bytes=len(raw), sha256=sha256(raw).hexdigest())
            record[name] = dict(observed_total_bytes=len(raw), retained_bytes=len(raw),
                                sha256=sha256(raw).hexdigest(), complete=True)
            record[name + "_complete"] = True
        def observe(value):
            return controller.require_readonly_settlement(value, request, request_raw, streams, spec,
                report_raw, prepared_raw, audio_raw, executable, wiring.route.PRODUCT, wiring.route.HELPERS,
                "c" * 40, runtime["run_id"], runtime["run_attempt"], list(wiring.family.records))
        value = observe(record)
        self.assertEqual(value["status"], "READ_ONLY_QUERY_FAMILY_SETTLED")
        self.assertEqual(value["query_status"], "INCOMPLETE_READ_ONLY_OBSERVATION")
        self.assertEqual(record["error"], "Original bounded diagnostic refusal.")
        for mutation in (
            lambda item: item.update(family_settlement="NOT_CONFIRMED"),
            lambda item: item.update(run_attempt="2"),
            lambda item: item.update(owned_pid=True),
            lambda item: item.update(attempts=True),
            lambda item: item["stderr_original"].update(bytes=False),
            lambda item: item["request_file"].update(sha256="b" * 64),
            lambda item: item["stdout_original"].update(sha256="b" * 64),
            lambda item: item["system_executable"].update(path=r"C:\other\pnputil.exe"),
            lambda item: item.update(process_family_sources=[]),
        ):
            changed = deepcopy(record)
            mutation(changed)
            with self.assertRaises(ValueError):
                observe(changed)


# Exercise the actual retained-file reader/writer and controller final phase.
# Native/source admission is inert only at the explicit context/final boundary.
retention_support = controller.load_file(
    ROOT / "scripts/qualify_process_script_binding_native.py",
    "_current_product_inventory_retention_support", controller.SUPPORT_BLOB)


def retention_fixture(base):
    evidence = (Path(base).resolve(strict=True) / "evidence")
    evidence.mkdir()
    allowed = dict(retention_support.ORIGINALS, **controller.EXTRA_ORIGINALS)
    originals = {}
    empty = "vbcable-prerequisites/vbcable-kernel-0.log.stderr"
    for number, (name, bound) in enumerate(allowed.items()):
        raw = b"" if name == empty else bytes((number % 256,)) + b"\0\xff" * (controller.CHUNK // 2)
        if len(raw) > bound:
            raise AssertionError("The ordinary fixture exceeds a real original-file bound.")
        path = evidence / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
        originals[name] = raw
    return evidence, originals


def retention_context(base, evidence):
    product, helpers = Path(base) / "product", Path(base) / "helpers"
    product.mkdir()
    helpers.mkdir()
    product, helpers = product.resolve(strict=True), helpers.resolve(strict=True)
    control = "a" * 40
    driver = controller.SimpleNamespace(PRODUCT=dict(commit="1" * 40), HELPERS=dict(commit="2" * 40))
    driver.identity = lambda path, expected: dict(expected)
    before = dict(product=driver.PRODUCT, helpers=driver.HELPERS, control=dict(commit=control))
    args = ["--phase", "final", "--product", str(product), "--helpers", str(helpers),
            "--evidence", str(evidence), "--control-commit", control]
    context = (product, helpers, evidence, driver, retention_support, object(), before)
    return args, context


class OneRetentionOutputFailure(io.StringIO):
    def __init__(self, kind, mode):
        super().__init__()
        self.kind, self.mode, self.hit, self.pending_flush = kind, mode, False, False
        self.error = OSError("finite original output fixture failure")

    def write(self, value):
        if not self.hit and value.startswith(self.kind + " "):
            self.hit = True
            if self.mode == "short":
                return 0
            if self.mode == "raise":
                raise self.error
            self.pending_flush = True
        return super().write(value)

    def flush(self):
        if self.pending_flush:
            self.pending_flush = False
            raise self.error
        return super().flush()


class CurrentProductInventoryRetentionContracts(unittest.TestCase):
    def test_all107_originals_and_explicit_absence_reconstruct_with_unchanged_frame_and_file_bounds(self):
        import base64
        missing_path = "vbcable-prerequisites/vbcable-cleanup-pending.json"
        for missing in (None, missing_path):
            with self.subTest(missing=missing), TemporaryDirectory() as tmp:
                evidence, originals = retention_fixture(Path(tmp))
                if missing is not None:
                    (evidence / missing).unlink()
                self.assertEqual(len(originals), 126)
                expected = [
                    dict(path=name, status="ABSENT") if name == missing else
                    dict(path=name, status="PRESENT", bytes=len(raw), sha256=sha256(raw).hexdigest())
                    for name, raw in originals.items()
                ]
                old_frame = "CURRENT_PRODUCT_NVDA_ORIGINAL_INVENTORY " + json.dumps(
                    expected, ensure_ascii=True, allow_nan=False, separators=(",", ":")) + "\n"
                self.assertGreater(len(old_frame.encode("ascii")), 16384)
                record, output = {}, io.StringIO()
                with patch.object(sys, "stdout", output):
                    returned = controller.retain_originals(evidence, retention_support, record)
                self.assertIs(returned, record["original_evidence"])
                self.assertEqual(returned, expected)
                lines = output.getvalue().splitlines(keepends=True)
                self.assertTrue(all(line.endswith("\n") and len(line.encode("ascii")) <= 16384
                                    for line in lines))
                self.assertEqual(controller.MAX_FRAME, 16384)
                self.assertEqual(controller.CHUNK, 6144)
                frames = [(kind, json.loads(payload))
                          for kind, payload in (line.split(" ", 1) for line in lines)]
                headers = [value for kind, value in frames
                           if kind == "CURRENT_PRODUCT_NVDA_ORIGINAL_INVENTORY"]
                self.assertEqual(len(headers), 1)
                header = headers[0]
                self.assertEqual(header["schema"], 1)
                self.assertEqual(header["rows"], 126)
                parts = [value for kind, value in frames if kind == "CURRENT_PRODUCT_NVDA_INVENTORY_CHUNK"]
                self.assertEqual([value["number"] for value in parts], list(range(header["chunks"])))
                raw_inventory = b"".join(base64.b64decode(value["data_base64"], validate=True) for value in parts)
                self.assertEqual(len(raw_inventory), header["bytes"])
                self.assertEqual(sha256(raw_inventory).hexdigest(), header["sha256"])
                self.assertEqual(json.loads(raw_inventory), expected)
                self.assertTrue(all(len(base64.b64decode(value["data_base64"], validate=True)) <= 6144
                                    for value in parts))
                payload_headers = [value for kind, value in frames if kind == "CURRENT_PRODUCT_NVDA_ORIGINAL"]
                self.assertEqual([value["path"] for value in payload_headers],
                                 [name for name in originals if name != missing])
                for value in payload_headers:
                    parts = [part for kind, part in frames
                             if kind == "CURRENT_PRODUCT_NVDA_CHUNK" and part["path"] == value["path"]]
                    self.assertEqual([part["number"] for part in parts], list(range(value["chunks"])))
                    raw = b"".join(base64.b64decode(part["data_base64"], validate=True) for part in parts)
                    self.assertEqual(raw, originals[value["path"]])
                    self.assertEqual(value["bytes"], len(raw))
                    self.assertEqual(value["sha256"], sha256(raw).hexdigest())
                empty = next(value for value in payload_headers if value["bytes"] == 0)
                self.assertEqual(empty["chunks"], 0)

    def test_actual_final_retains_complete_inventory_and_first_cleanup_error_after_output_failure(self):
        for kind in ("CURRENT_PRODUCT_NVDA_ORIGINAL_INVENTORY", "CURRENT_PRODUCT_NVDA_CHUNK"):
            for mode in ("short", "raise", "flush"):
                with self.subTest(kind=kind, mode=mode), TemporaryDirectory() as tmp:
                    evidence, originals = retention_fixture(Path(tmp))
                    args, context = retention_context(Path(tmp), evidence)
                    original = ValueError("original strict endpoint cleanup refusal")
                    output = OneRetentionOutputFailure(kind, mode)
                    with (patch.object(controller, "context", return_value=context),
                          patch.object(controller, "final", side_effect=original),
                          patch.object(sys, "stdout", output)):
                        with self.assertRaises(ValueError) as caught:
                            controller.main(args)
                    self.assertIs(caught.exception, original)
                    self.assertTrue(output.hit)
                    raw = retention_support.original(evidence / "final.json", controller.MAX_JSON)
                    final = retention_support.decode(raw)
                    self.assertEqual(final["status"], "FAIL")
                    self.assertEqual(final["error"], "ValueError: original strict endpoint cleanup refusal")
                    self.assertEqual([row["path"] for row in final["original_evidence"]], list(originals))
                    self.assertEqual(len(final["original_evidence"]), 126)
                    for row in final["original_evidence"]:
                        self.assertEqual(row, dict(path=row["path"], status="PRESENT",
                            bytes=len(originals[row["path"]]), sha256=sha256(originals[row["path"]]).hexdigest()))
                    self.assertTrue(any("Complete original current-product primary retention" in note
                                        for note in final["secondary_notes"]))
                    if mode == "short":
                        self.assertTrue(any("write was short" in note for note in final["secondary_notes"]))
                    else:
                        self.assertTrue(any("finite original output fixture failure" in note
                                            for note in final["secondary_notes"]))
                    summary_kind, payload = output.getvalue().splitlines()[-1].split(" ", 1)
                    self.assertEqual(summary_kind, "CURRENT_PRODUCT_NVDA_QUALIFICATION")
                    summary = json.loads(payload)
                    self.assertEqual(summary["status"], "FAIL")
                    self.assertTrue(summary["complete_original_receipt_emitted"])
                    self.assertEqual(summary["receipt"], dict(bytes=len(raw), sha256=sha256(raw).hexdigest()))

    def test_incomplete_scan_never_retains_partial_inventory_or_emits_inventory_frames(self):
        with TemporaryDirectory() as tmp:
            evidence, _ = retention_fixture(Path(tmp))
            name = "native/reader-source.txt"
            (evidence / name).write_bytes(b"x" * (controller.EXTRA_ORIGINALS[name] + 1))
            args, context = retention_context(Path(tmp), evidence)
            original = ValueError("original strict endpoint cleanup refusal")
            output = io.StringIO()
            with (patch.object(controller, "context", return_value=context),
                  patch.object(controller, "final", side_effect=original),
                  patch.object(sys, "stdout", output)):
                with self.assertRaises(ValueError) as caught:
                    controller.main(args)
            self.assertIs(caught.exception, original)
            final = retention_support.decode(retention_support.original(evidence / "final.json", controller.MAX_JSON))
            self.assertNotIn("original_evidence", final)
            self.assertEqual(final["status"], "FAIL")
            self.assertTrue(any("oversized" in note for note in final["secondary_notes"]))
            self.assertFalse(any(line.startswith(("CURRENT_PRODUCT_NVDA_ORIGINAL_INVENTORY ",
                                                  "CURRENT_PRODUCT_NVDA_INVENTORY_CHUNK "))
                                 for line in output.getvalue().splitlines()))

    def test_changed_original_after_complete_scan_keeps_initial_inventory_and_refuses_payload(self):
        with TemporaryDirectory() as tmp:
            evidence, originals = retention_fixture(Path(tmp))
            name = next(iter(originals))
            class ChangingOutput(io.StringIO):
                changed = False
                def write(self, value):
                    if not self.changed and value.startswith("CURRENT_PRODUCT_NVDA_ORIGINAL_INVENTORY "):
                        self.changed = True
                        (evidence / name).write_bytes(b"changed ordinary original fixture")
                    return super().write(value)
            output, record = ChangingOutput(), {}
            with patch.object(sys, "stdout", output):
                with self.assertRaisesRegex(ValueError, "changed between complete inventory and emission"):
                    controller.retain_originals(evidence, retention_support, record)
            self.assertTrue(output.changed)
            self.assertEqual(len(record["original_evidence"]), 126)
            self.assertEqual(record["original_evidence"][0],
                dict(path=name, status="PRESENT", bytes=len(originals[name]),
                     sha256=sha256(originals[name]).hexdigest()))
            self.assertFalse(any(line.startswith("CURRENT_PRODUCT_NVDA_ORIGINAL ")
                                 for line in output.getvalue().splitlines()))

    def test_actual_final_file_write_failure_preserves_cleanup_error_without_complete_receipt_claim(self):
        for mode in ("short", "raise"):
            with self.subTest(mode=mode), TemporaryDirectory() as tmp:
                evidence, _ = retention_fixture(Path(tmp))
                args, context = retention_context(Path(tmp), evidence)
                original = ValueError("original strict endpoint cleanup refusal")
                actual_open, opened, closed = Path.open, [], []
                secondary = OSError("finite final receipt file failure")
                class FailingReceipt:
                    def __init__(self, stream):
                        self.stream = stream
                    def write(self, raw):
                        self.stream.write(raw[:1])
                        if mode == "raise":
                            raise secondary
                        return 1
                    def close(self):
                        self.stream.close()
                        closed.append(True)
                def open_file(path, *args, **kwargs):
                    stream = actual_open(path, *args, **kwargs)
                    if path == evidence / "final.json" and args[:1] == ("xb",):
                        opened.append(True)
                        return FailingReceipt(stream)
                    return stream
                output = io.StringIO()
                with (patch.object(controller, "context", return_value=context),
                      patch.object(controller, "final", side_effect=original),
                      patch.object(Path, "open", open_file),
                      patch.object(sys, "stdout", output)):
                    with self.assertRaises(ValueError) as caught:
                        controller.main(args)
                self.assertIs(caught.exception, original)
                self.assertEqual(opened, [True])
                self.assertEqual(closed, [True])
                self.assertEqual((evidence / "final.json").read_bytes(), b"{")
                self.assertTrue(any("Complete current-product phase receipt retention" in note
                                    for note in original.__notes__))
                if mode == "raise":
                    self.assertTrue(any("finite final receipt file failure" in note
                                        for note in original.__notes__))
                else:
                    self.assertTrue(any("write was short" in note for note in original.__notes__))
                kind, payload = output.getvalue().splitlines()[-1].split(" ", 1)
                self.assertEqual(kind, "CURRENT_PRODUCT_NVDA_QUALIFICATION")
                summary = json.loads(payload)
                self.assertEqual(summary["status"], "FAIL")
                self.assertIsNone(summary["receipt"])
                self.assertFalse(summary["complete_original_receipt_emitted"])
