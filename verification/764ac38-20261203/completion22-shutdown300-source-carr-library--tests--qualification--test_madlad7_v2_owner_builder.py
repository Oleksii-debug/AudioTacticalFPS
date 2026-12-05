"""Finite whole-wheel and complete-owner-kit contracts; no installation or inference.

The actual five runtime sources, current application sources, metadata, notices
and persistent Setup are copied as data. Only four tiny synthetic Windows wheels
and their explicitly finite notice identities replace the expensive original
wheel bytes. The real pinned auditor checks ZIP CRC, owning RECORD and dependency
closure. No wheel package, model, DLL, Setup or launcher is executed.
"""
from __future__ import annotations

import base64
from contextlib import ExitStack, contextmanager
import copy
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import stat
import struct
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[2]
PATH = ROOT / "packaging/build_madlad7_v2_owner_kit.py"
SPEC = importlib.util.spec_from_file_location("_madlad7_v2_builder_contract_subject", PATH)
assert SPEC is not None and SPEC.loader is not None
subject = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(subject)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def git_blob(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()


def identity(raw):
    return {"bytes": len(raw), "sha256": sha(raw)}


def write(root, name, raw):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
    return path


def archive_bytes(members, *, compression=zipfile.ZIP_STORED):
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression=compression) as archive:
        for name, raw in members.items():
            archive.writestr(name, raw)
    return output.getvalue()


def raw_named_archive(name, raw, *, mode=stat.S_IFREG | 0o644,
                      compression=zipfile.ZIP_STORED):
    output = io.BytesIO()
    info = zipfile.ZipInfo("placeholder")
    # Set the actual serialized name after Windows ZipInfo normalization.
    info.filename = name
    info.orig_filename = name
    info.create_system = 3
    info.external_attr = mode << 16
    info.compress_type = compression
    with zipfile.ZipFile(output, "w") as archive:
        archive.writestr(info, raw)
    return output.getvalue()


def wheel_bytes(name, version, notices):
    package = "yaml" if name == "pyyaml" else name
    dist = name.replace("-", "_") + "-" + version + ".dist-info"
    requirements = "Requires-Dist: numpy\nRequires-Dist: pyyaml<7,>=5.3\n" if name == "ctranslate2" else ""
    if name == "sentencepiece":
        requirements = "".join("Requires-Dist: " + value + "\n" for value in (
            'numpy; extra == "numpy"', 'protobuf; extra == "protobuf"',
            'pytest; extra == "test"', 'numpy; extra == "test"', 'protobuf; extra == "test"'))
    files = {
        package + "/__init__.py": b"# finite package bytes; never imported\n",
        dist + "/METADATA": ("Metadata-Version: 2.1\nName: " + name
            + "\nVersion: " + version + "\nRequires-Python: >=3.9\n" + requirements + "\n").encode(),
        dist + "/WHEEL": b"Wheel-Version: 1.0\nRoot-Is-Purelib: false\nTag: cp311-cp311-win_amd64\n",
    }
    if name in ("ctranslate2", "sentencepiece"):
        files[package + "/finite.cp311-win_amd64.pyd"] = b"public non-executable native-image fixture"
    for number in range(notices):
        member = dist + "/licenses/LICENSE-" + str(number + 1).zfill(2) + ".txt"
        files[member] = ("Finite complete notice " + name + " " + str(number) + "\n").encode()
    record = "".join(member + ",sha256="
        + base64.urlsafe_b64encode(hashlib.sha256(raw).digest()).decode().rstrip("=")
        + "," + str(len(raw)) + "\n" for member, raw in files.items())
    files[dist + "/RECORD"] = (record + dist + "/RECORD,,\n").encode()
    return archive_bytes(files), files, dist


class MadladV2OwnerBuilderContracts(unittest.TestCase):
    def setUp(self):
        self.temporary = TemporaryDirectory(prefix="madlad-v2-builder-contract-")
        self.root = Path(self.temporary.name).resolve(strict=True)
        self.serial = 0

    def tearDown(self):
        self.temporary.cleanup()

    def new(self, label):
        self.serial += 1
        return self.root / (label + "-" + str(self.serial))

    @contextmanager
    def inputs(self):
        workspace = self.new("finite-inputs")
        source = workspace / "qualification/carr-library"
        application = workspace / "application"
        wheels = workspace / "wheels"
        source.mkdir(parents=True)
        application.mkdir()
        wheels.mkdir()
        original_pins = dict(subject.SOURCE_PINS)
        original_application = dict(subject.APPLICATION_PINS)
        for name, pin in original_pins.items():
            raw = (ROOT / name).read_bytes()
            self.assertEqual(git_blob(raw), pin, name)
            write(source, name, raw)
        for name, pin in original_application.items():
            raw = (ROOT / name).read_bytes()
            self.assertEqual(git_blob(raw), pin, name)
            write(application / "carr-library", name, raw)
        packager = write(source, "packaging/build_madlad7_v2_owner_kit.py", PATH.read_bytes())
        rows, declared, wheel_members = [], [], {}
        counts = {"pyyaml": 1, "ctranslate2": 0, "numpy": 20, "sentencepiece": 0}
        for original in subject.WHEELS:
            raw, members, dist = wheel_bytes(original["name"], original["version"], counts[original["name"]])
            item = {**original, **identity(raw)}
            write(wheels, item["filename"], raw)
            rows.append(item)
            wheel_members[item["filename"]] = members
            declared.append({
                "name": item["name"], "version": item["version"], "filename": item["filename"],
                "sha256": item["sha256"],
                "notice_named_members": {name: identity(data) for name, data in members.items()
                                        if "/licenses/LICENSE-" in name},
                "owning_dist_info_members": {name: identity(data) for name, data in members.items()
                                            if name.startswith(dist + "/")},
            })
        notices = {
            "schema": "resonance-madlad7-original-wheel-notice-member-inventory/1",
            "status": "DATA_EXTRACTION_FROM_RETAINED_ACTUAL_AUDIT",
            "fixture_scope": "FINITE_SYNTHETIC_WHEEL_DATA_ONLY_NOT_ORIGINAL_PAYLOAD",
            "wheels": declared,
        }
        notices_path = source / (subject.PREFIX + "original-wheel-notices.json")
        notices_path.write_bytes(subject.encoded(notices))
        origins_path = source / (subject.PREFIX + "runtime-notice-origins.json")
        origins = subject.decode(origins_path.read_bytes())
        origins["wheel_notice_inventory"] = identity(notices_path.read_bytes())
        origins_path.write_bytes(subject.encoded(origins))
        pins = dict(original_pins)
        for name in ("original-wheel-notices.json", "runtime-notice-origins.json"):
            relative = subject.PREFIX + name
            pins[relative] = git_blob((source / relative).read_bytes())

        qualifier = "a" * 40
        args = SimpleNamespace(qualification_source=source, qualification_commit=qualifier,
            application_checkout=application, wheel_sources=wheels,
            output=workspace / "owner-output", receipt=workspace / "receipt.json")
        committed = {}
        for name in pins:
            committed[(str(source.parent), qualifier + ":carr-library/" + name)] = (source / name).read_bytes()
        committed[(str(source.parent), qualifier + ":carr-library/packaging/build_madlad7_v2_owner_kit.py")] = packager.read_bytes()
        for name in original_application:
            committed[(str(application), subject.APP + ":carr-library/" + name)] = (
                application / "carr-library" / name).read_bytes()
        controls = {"qualification_commit": qualifier, "application_commit": subject.APP,
                    "application_tree": subject.TREE, "dirty": False}

        def git(repository, *command):
            repository = str(Path(repository))
            if command == ("rev-parse", "HEAD"):
                value = controls["qualification_commit"] if repository == str(source.parent) else controls["application_commit"]
                return (value + "\n").encode()
            if command == ("rev-parse", "HEAD^{tree}"):
                self.assertEqual(repository, str(application))
                return (controls["application_tree"] + "\n").encode()
            if command == ("diff", "--exit-code", "HEAD", "--"):
                if controls["dirty"]:
                    raise RuntimeError("finite dirty-source refusal")
                return b""
            if len(command) == 2 and command[0] == "show":
                return committed[(repository, command[1])]
            raise AssertionError(("unexpected Git operation", repository, command))

        real_loader = subject.pinned_module
        loaded = []

        def pinned_module(path, pin, name):
            module = real_loader(path, pin, name)
            if path.name == "madlad7_owner_runtime.py":
                # The actual source and complete auditor are unchanged; only
                # explicitly finite original-wheel identities are substituted.
                module.WHEELS = copy.deepcopy(rows)
                module.VERSIONS = {row["name"]: row["version"] for row in rows}
                def no_execution(*args, **kwargs):
                    raise AssertionError("Packaging cannot prepare, import or execute a model.")
                module.prepare = module.admitted_runtime = module.fetch = no_execution
            loaded.append(module)
            return module

        with ExitStack() as stack:
            stack.enter_context(patch.object(subject, "SOURCE_PINS", pins))
            stack.enter_context(patch.object(subject, "WHEELS", rows))
            stack.enter_context(patch.object(subject, "__file__", str(packager)))
            stack.enter_context(patch.object(subject, "git", git))
            stack.enter_context(patch.object(subject, "pinned_module", pinned_module))
            stack.enter_context(patch.object(subject.shutil, "disk_usage", return_value=SimpleNamespace(free=8 * 1024**3)))
            runtime = pinned_module(source / (subject.PREFIX + "madlad7_owner_runtime.py"),
                pins[subject.PREFIX + "madlad7_owner_runtime.py"], "_madlad7_finite_builder_runtime")
            core = pinned_module(source / (subject.PREFIX + "madlad7_v2_core.py"),
                pins[subject.PREFIX + "madlad7_v2_core.py"], "_madlad7_finite_builder_core")
            yield SimpleNamespace(workspace=workspace, args=args, source=source, application=application,
                wheels=wheels, rows=rows, declared=declared, members=wheel_members, pins=pins,
                originals=original_pins, committed=committed, controls=controls, helper=runtime,
                core=core, loaded=loaded, real_loader=real_loader)

    def original(self, fixture):
        return subject.original_inputs(fixture.args, fixture.helper, fixture.core)

    def replace_wheel(self, fixture, name, raw):
        index = next(index for index, row in enumerate(fixture.rows) if row["name"] == name)
        item = {**fixture.rows[index], **identity(raw)}
        fixture.rows[index] = item
        (fixture.wheels / item["filename"]).write_bytes(raw)
        fixture.helper.WHEELS = copy.deepcopy(fixture.rows)
        fixture.declared[index]["sha256"] = item["sha256"]
        return item

    def reseal_kit(self, root, *, lock_change=None, manifest_change=None):
        support = root / subject.DELIVERED_SUPPORT
        manifest = subject.decode((root / subject.KIT_MANIFEST).read_bytes())
        lock = subject.decode((support / "source-lock.json").read_bytes())
        old_sha = sha((support / "source-lock.json").read_bytes())
        if lock_change is not None:
            lock_change(lock, support)
        lock_raw = subject.encoded(lock)
        (support / "source-lock.json").write_bytes(lock_raw)
        new_sha = sha(lock_raw)
        setup_path = support / "setup_madlad7_translation.py"
        setup = setup_path.read_bytes().decode("utf-8")
        self.assertEqual(setup.count("LOCK_SHA256 = '" + old_sha + "'"), 1)
        setup_path.write_bytes(setup.replace("LOCK_SHA256 = '" + old_sha + "'",
                                           "LOCK_SHA256 = '" + new_sha + "'").encode("utf-8"))
        manifest["source_lock_sha256"] = new_sha
        manifest["files"] = {name: row for name, row in subject.inventory(root).items()
                             if name != subject.KIT_MANIFEST}
        if manifest_change is not None:
            manifest_change(manifest)
        (root / subject.KIT_MANIFEST).write_bytes(subject.encoded(manifest))
        return manifest, lock


    def test_fixed_candidate_and_actual_source_inputs_keep_data_only_scope(self):
        self.assertEqual(subject.APPLICATION, {
            "commit": "016373a0dbb7270d5f2da8ba45112a91b4d784fa",
            "tree": "a3f2de3c828f153484be9fb28efb37d6c1051203",
            "wheel_bytes": 2737463,
            "wheel_sha256": "24099299ef97b68aef58129c2f2faab49bb934a9a0e2805cdaba1b6d3a556b46"})
        self.assertEqual((subject.ENGINE, subject.PROTOCOL, subject.ENDPOINT),
            ("madlad7-ct2-cpu-v2", "madlad7b-ct2-translation/2", "http://127.0.0.1:18093"))
        self.assertEqual((subject.KIT_INPUT_COUNT, subject.NOTICE_COUNT, subject.WHEEL_NOTICE_COUNT), (44, 28, 21))
        self.assertEqual(subject.MODEL_FILES["model.bin"], {
            "bytes": 8312279065,
            "sha256": "028675a47ec8a287161d24c01a62796595124d48e9972eacba4b08150ef09ba5"})
        self.assertEqual([row["version"] for row in subject.WHEELS], ["6.0.4", "4.9.1", "2.4.6", "0.2.3"])
        self.assertEqual(subject.SOURCE_PINS[subject.SUPPORT + "setup_madlad7_translation.py.in"],
                         "3635a1ef00cf9f01c4a3158482dbfeaa94522288")
        self.assertEqual(subject.CORE_SHA256, "ced48052532214f63c62468261cd9dd0ebd64b62038fecb74ead1feb094fb508")
        with self.inputs() as fixture:
            original = self.original(fixture)
            self.assertEqual(original["model"], subject.MODEL_INPUT)
            self.assertEqual(original["model_metadata"]["model_tensor_bytes_downloaded"], 0)
            self.assertEqual(original["model_metadata"]["model_import"], "NOT_RUN")
            self.assertEqual(original["model_metadata"]["inference"], "NOT_RUN")
            self.assertEqual(sum(len(row["notice_named_members"]) for row in fixture.declared), 21)
            self.assertFalse(any(path.name == "model.bin" for path in fixture.workspace.rglob("*")))

    def test_source_files_bind_both_complete_committed_namespaces_and_the_packager(self):
        with self.inputs() as fixture:
            records = subject.source_files(fixture.args)
            expected = {"qualification/" + name: pin for name, pin in fixture.pins.items()}
            expected.update({"application/" + name: pin for name, pin in subject.APPLICATION_PINS.items()})
            self.assertEqual(len(records), 29)
            self.assertEqual(set(records), set(expected))
            for name, pin in expected.items():
                self.assertEqual(records[name]["blob"], pin)
                root, relative = ((fixture.source, name.removeprefix("qualification/"))
                    if name.startswith("qualification/") else
                    (fixture.application / "carr-library", name.removeprefix("application/")))
                self.assertEqual({key: records[name][key] for key in ("bytes", "sha256")},
                                 identity((root / relative).read_bytes()))
            self.assertEqual(subject.source_files(fixture.args), records)

    def test_source_revision_tree_worktree_blob_and_self_path_refuse_before_packaging(self):
        with self.inputs() as fixture:
            for key in ("qualification_commit", "application_commit", "application_tree"):
                before = fixture.controls[key]
                fixture.controls[key] = "0" * 40
                with self.subTest(identity=key), self.assertRaises(RuntimeError):
                    subject.source_files(fixture.args)
                fixture.controls[key] = before
            fixture.controls["dirty"] = True
            with self.assertRaises(RuntimeError):
                subject.source_files(fixture.args)
            fixture.controls["dirty"] = False
            for path in (
                fixture.source / (subject.SUPPORT + subject.OWNER_GUIDE),
                fixture.application / "carr-library/src/carr_library/assistant/translation_state.py",
                fixture.source / "packaging/build_madlad7_v2_owner_kit.py",
            ):
                before = path.read_bytes()
                path.write_bytes(b"X" + before[1:])
                with self.subTest(path=path.name), self.assertRaises(RuntimeError):
                    subject.source_files(fixture.args)
                path.write_bytes(before)
            with patch.object(subject, "__file__", str(fixture.source / (subject.PREFIX + "madlad7_owner_runtime.py"))):
                with self.assertRaises((FileNotFoundError, RuntimeError)):
                    subject.source_files(fixture.args)
            self.assertFalse(fixture.args.output.exists())

    def test_runtime_and_core_recipe_identity_refuse_before_any_payload_or_install(self):
        with self.inputs() as fixture:
            self.original(fixture)
            for name, value in (
                ("APPLICATION_COMMIT", "0" * 40),
                ("APPLICATION_TREE", "0" * 40),
                ("APPLICATION_WHEEL_SHA256", "0" * 64),
                ("APPLICATION_WHEEL_BYTES", 1),
                ("REPOSITORY", "foreign/model"),
                ("REVISION", "0" * 40),
                ("RUNTIME", dict(subject.RUNTIME, intra_threads=4)),
            ):
                with self.subTest(runtime=name), patch.object(fixture.helper, name, value):
                    with self.assertRaises(RuntimeError):
                        self.original(fixture)
            wrong_owner = {**fixture.helper.owner_identity(), "port": 18091}
            with patch.object(fixture.helper, "owner_identity", return_value=wrong_owner):
                with self.assertRaises(RuntimeError):
                    self.original(fixture)
            for name, value in (
                ("ENGINE", "old-engine"), ("PROTOCOL", "old-protocol"),
                ("MODEL_ALIAS", "old-model"), ("PROFILE_ID", "old-profile"),
                ("RECIPE", dict(subject.RECIPE, beam_size=2)),
            ):
                with self.subTest(core=name), patch.object(fixture.core, name, value):
                    with self.assertRaises(RuntimeError):
                        self.original(fixture)
            self.assertFalse(fixture.args.output.exists())

    def test_complete_metadata_card_and_notice_origin_bytes_are_required(self):
        with self.inputs() as fixture:
            baseline = self.original(fixture)
            paths = (
                fixture.source / (subject.PREFIX + "runtime-inputs.json"),
                fixture.source / (subject.SUPPORT + "MODEL-CARD.md"),
                fixture.source / (subject.SUPPORT + "CTRANSLATE2-LICENSE.txt"),
            )
            for path in paths:
                raw = path.read_bytes()
                path.write_bytes(b"X" + raw[1:])
                with self.subTest(file=path.name), self.assertRaises(RuntimeError):
                    self.original(fixture)
                path.write_bytes(raw)
            origins_path = fixture.source / (subject.PREFIX + "runtime-notice-origins.json")
            original_raw = origins_path.read_bytes()
            for change in ("revision", "missing_official", "duplicate_official", "notice_hash", "inventory_hash"):
                value = subject.decode(original_raw)
                if change == "revision":
                    value["model"]["conversion_revision"] = "0" * 40
                elif change == "missing_official":
                    value["official_sources"].pop()
                elif change == "duplicate_official":
                    value["official_sources"][-1] = copy.deepcopy(value["official_sources"][0])
                elif change == "notice_hash":
                    value["official_sources"][0]["sha256"] = "0" * 64
                else:
                    value["wheel_notice_inventory"]["sha256"] = "0" * 64
                origins_path.write_bytes(subject.encoded(value))
                with self.subTest(origin=change), self.assertRaises(RuntimeError):
                    self.original(fixture)
            origins_path.write_bytes(original_raw)
            self.assertEqual(self.original(fixture), baseline)

    def test_four_real_finite_wheels_rederive_crc_record_closure_and_all_notice_members(self):
        with self.inputs() as fixture:
            original = self.original(fixture)
            rows, audit, target = subject.audit_inputs(fixture.wheels, fixture.helper, original)
            self.assertEqual(set(rows), {item["filename"] for item in fixture.rows})
            self.assertEqual(audit["status"], "PASS")
            closure = audit["dependency_closure"]
            self.assertEqual(closure["python_version"], "3.11.18")
            self.assertEqual({(row["distribution"], row["selected"]) for row in closure["active_dependencies"]},
                {("ctranslate2", "numpy"), ("ctranslate2", "pyyaml")})
            self.assertEqual(len(closure["inactive_optional_requirements"]), 5)
            self.assertEqual(closure["selected_extras"], [])
            self.assertFalse(closure["optional_or_host_dependencies_used"])
            self.assertTrue(target)
            self.assertEqual(len(audit["wheels"]), 4)
            for row in audit["wheels"]:
                self.assertEqual(row["files"], {name: identity(raw)
                    for name, raw in fixture.members[row["filename"]].items()})
            self.assertFalse((fixture.workspace / "site").exists())

    def test_wheel_directory_missing_foreign_and_whole_byte_tamper_refuse_before_auditor(self):
        with self.inputs() as fixture:
            original = self.original(fixture)
            with patch.object(fixture.helper, "audited_wheels", wraps=fixture.helper.audited_wheels) as audit:
                foreign = write(fixture.wheels, "foreign.txt", b"foreign data")
                with self.assertRaises(RuntimeError):
                    subject.audit_inputs(fixture.wheels, fixture.helper, original)
                foreign.unlink()
                path = fixture.wheels / fixture.rows[0]["filename"]
                raw = path.read_bytes()
                path.unlink()
                with self.assertRaises(RuntimeError):
                    subject.audit_inputs(fixture.wheels, fixture.helper, original)
                path.write_bytes(b"X" + raw[1:])
                with self.assertRaises(RuntimeError):
                    subject.audit_inputs(fixture.wheels, fixture.helper, original)
                path.write_bytes(raw)
                audit.assert_not_called()
                subject.audit_inputs(fixture.wheels, fixture.helper, original)
                self.assertEqual(audit.call_count, 1)

    def test_resealed_wheels_still_require_real_crc_owning_record_raw_names_and_active_closure(self):
        for change in ("crc", "record", "raw_name", "active_dependency"):
            with self.subTest(change=change), self.inputs() as fixture:
                original = self.original(fixture)
                item = next(row for row in fixture.rows if row["name"] == "pyyaml")
                members = dict(fixture.members[item["filename"]])
                if change == "crc":
                    raw = (fixture.wheels / item["filename"]).read_bytes()
                    offset = raw.index(b"# finite package bytes")
                    raw = raw[:offset] + b"!" + raw[offset + 1:]
                elif change == "record":
                    record = next(name for name in members if name.endswith(".dist-info/RECORD"))
                    members[record] = members[record].replace(b"sha256=", b"sha512=", 1)
                    raw = archive_bytes(members)
                elif change == "raw_name":
                    output = io.BytesIO()
                    selected = next(name for name in members if name.endswith("/__init__.py"))
                    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_STORED) as archive:
                        for name, data in members.items():
                            info = zipfile.ZipInfo("placeholder")
                            info.filename = name.replace("/", "\\", 1) if name == selected else name
                            info.orig_filename = info.filename
                            archive.writestr(info, data)
                    raw = output.getvalue()
                    self.assertIn(selected.replace("/", "\\", 1).encode(), raw)
                    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
                        self.assertTrue(any("\\" in info.orig_filename for info in archive.infolist()))
                else:
                    metadata = next(name for name in members if name.endswith(".dist-info/METADATA"))
                    members[metadata] = members[metadata].replace(b"\n\n", b"\nRequires-Dist: foreign-active>=1\n\n")
                    record = next(name for name in members if name.endswith(".dist-info/RECORD"))
                    del members[record]
                    text = "".join(name + ",sha256="
                        + base64.urlsafe_b64encode(hashlib.sha256(data).digest()).decode().rstrip("=")
                        + "," + str(len(data)) + "\n" for name, data in members.items())
                    members[record] = (text + record + ",,\n").encode()
                    raw = archive_bytes(members)
                self.replace_wheel(fixture, "pyyaml", raw)
                with self.assertRaises((RuntimeError, ValueError, zipfile.BadZipFile)):
                    subject.audit_inputs(fixture.wheels, fixture.helper, original)

    def test_notice_audit_refuses_omission_relabelled_owner_or_resealed_member_identity(self):
        with self.inputs() as fixture:
            original = self.original(fixture)
            for change in ("omission", "extra", "wheel_version", "notice_hash", "metadata_hash"):
                altered = copy.deepcopy(original)
                declared = altered["notice_inventory"]["wheels"][0]
                if change == "omission":
                    declared["notice_named_members"].clear()
                elif change == "extra":
                    declared["notice_named_members"]["foreign/LICENSE.txt"] = identity(b"foreign")
                elif change == "wheel_version":
                    declared["version"] = "0.0"
                elif change == "notice_hash":
                    next(iter(declared["notice_named_members"].values()))["sha256"] = "0" * 64
                else:
                    next(iter(declared["owning_dist_info_members"].values()))["sha256"] = "0" * 64
                with self.subTest(change=change), self.assertRaises(RuntimeError):
                    subject.audit_inputs(fixture.wheels, fixture.helper, altered)
            real = fixture.helper.audited_wheels
            def false_scope(*args):
                api, target, audit = real(*args)
                audit["dependency_closure"]["optional_or_host_dependencies_used"] = True
                return api, target, audit
            with patch.object(fixture.helper, "audited_wheels", side_effect=false_scope):
                with self.assertRaises(RuntimeError):
                    subject.audit_inputs(fixture.wheels, fixture.helper, original)

    def test_all_twenty_one_readable_wheel_notices_keep_their_original_bytes_and_wheels(self):
        with self.inputs() as fixture:
            original = self.original(fixture)
            subject.audit_inputs(fixture.wheels, fixture.helper, original)
            output = self.new("notices")
            output.mkdir()
            before = subject.inventory(fixture.wheels)
            selected = subject.copy_wheel_notices(fixture.wheels, original, output)
            self.assertEqual(len(selected), 21)
            self.assertEqual(set(subject.inventory(output)), set(selected))
            for name, row in selected.items():
                raw = fixture.members[row["wheel"]][row["member"]]
                self.assertEqual((output / name).read_bytes(), raw)
                self.assertEqual(identity(raw), {key: row[key] for key in ("bytes", "sha256")})
            self.assertFalse(any("ctranslate2" in name or "sentencepiece" in name for name in selected))
            self.assertEqual(subject.inventory(fixture.wheels), before)
            self.assertEqual(set(subject.SOURCE_NOTICES), {
                "MODEL-CARD.md", "MODEL-LICENSE.txt", "CTRANSLATE2-LICENSE.txt",
                "SENTENCEPIECE-LICENSE.txt", "SENTENCEPIECE-DARTS-LICENSE.txt",
                "SENTENCEPIECE-LIBSAIS-LICENSE.txt"})

    def test_notice_copy_refuses_existing_changed_or_mid_read_replaced_source_bytes(self):
        with self.inputs() as fixture:
            original = self.original(fixture)
            output = self.new("notices")
            output.mkdir()
            sentinel = write(output, "WHEEL-numpy-01.txt", b"keep existing notice")
            with self.assertRaises(FileExistsError):
                subject.copy_wheel_notices(fixture.wheels, original, output)
            self.assertEqual(sentinel.read_bytes(), b"keep existing notice")
            other = self.new("wrong-notice")
            other.mkdir()
            changed = copy.deepcopy(original)
            next(iter(changed["notice_inventory"]["wheels"][0]["notice_named_members"].values()))["sha256"] = "0" * 64
            with self.assertRaises(RuntimeError):
                subject.copy_wheel_notices(fixture.wheels, changed, other)
            final = self.new("mid-read")
            final.mkdir()
            real = zipfile.ZipFile
            changed_paths = []
            class ChangeAfterClose(real):
                def __exit__(inner, *args):
                    result = super().__exit__(*args)
                    path = Path(inner.filename)
                    if not changed_paths:
                        path.write_bytes(path.read_bytes() + b"finite appended change")
                        changed_paths.append(path)
                    return result
            with patch.object(subject.zipfile, "ZipFile", ChangeAfterClose):
                with self.assertRaisesRegex(RuntimeError, "wheel changed"):
                    subject.copy_wheel_notices(fixture.wheels, original, final)
            self.assertEqual(len(changed_paths), 1)

    def test_complete_forty_five_member_build_roundtrips_all_bytes_without_model_or_site(self):
        with self.inputs() as fixture:
            before_wheels = subject.inventory(fixture.wheels)
            before_sources = subject.source_files(fixture.args)
            result = subject.build(fixture.args)
            self.assertEqual(result["status"], "KIT_READY_FOR_INSTALLED_QUALIFICATION")
            self.assertEqual(result["native_setup_start_and_quality"], "NOT_RUN")
            self.assertFalse(result["model_payload_included"])
            self.assertTrue(result["original_inputs_unchanged"])
            self.assertEqual(result["source_before"], before_sources)
            self.assertEqual(result["source_after"], before_sources)
            self.assertEqual(result["archive"]["member_count"], 45)
            self.assertEqual(result["runtime"]["target_site_installation"], "NOT_RUN")
            self.assertEqual(len(result["runtime"]["files"]), 5)
            self.assertEqual(result["runtime"]["wheels"], before_wheels)
            kit = fixture.args.output / "kit"
            extracted = fixture.args.output / "extracted-kit"
            value, expected = subject.verify_kit(kit)
            self.assertEqual(len(expected), 45)
            self.assertEqual(subject.inventory(extracted), expected)
            self.assertEqual(subject.verify_kit(extracted)[1], expected)
            self.assertEqual(value["model_download_bytes"], sum(row["bytes"] for row in subject.MODEL_FILES.values()))
            self.assertGreater(value["model_download_bytes"], 8_000_000_000)
            self.assertEqual(value["linguistic_quality"], "NOT_REVIEWED")
            self.assertEqual(subject.inventory(fixture.wheels), before_wheels)
            self.assertFalse(any(path.name == "model.bin" or path.name == "site"
                                 for path in fixture.args.output.rglob("*")))
            archive = Path(result["archive"]["path"])
            with zipfile.ZipFile(archive) as opened:
                self.assertEqual(len(opened.infolist()), 45)
                self.assertIsNone(opened.testzip())
                for name, row in expected.items():
                    raw = opened.read(name)
                    self.assertEqual(identity(raw), row)
                    self.assertEqual(raw, (kit / name).read_bytes())
            support = kit / subject.DELIVERED_SUPPORT
            lock_raw = (support / "source-lock.json").read_bytes()
            setup = (support / "setup_madlad7_translation.py").read_bytes()
            self.assertIn(("LOCK_SHA256 = '" + sha(lock_raw) + "'").encode(), setup)
            self.assertNotIn(b"__MADLAD7_V2_", setup)
            compile(setup, "delivered-setup-data-only", "exec")

    def test_self_consistent_manifest_cannot_relabel_model_profile_application_or_acceptance(self):
        with self.inputs() as fixture:
            subject.build(fixture.args)
            kit = fixture.args.output / "kit"
            path = kit / subject.KIT_MANIFEST
            raw = path.read_bytes()
            changes = (
                ("engine", "old-engine"), ("protocol", "old-protocol"), ("model_label", "old-model"),
                ("endpoint", "http://127.0.0.1:18091"), ("profile_id", "old-profile"),
                ("profile_name", "Old profile"),
                ("application", dict(subject.APPLICATION, wheel_sha256="0" * 64)),
                ("model", dict(subject.MODEL_INPUT, revision="0" * 40)),
                ("recipe_sha256", "0" * 64), ("core_sha256", "0" * 64),
                ("model_payload_included", True), ("owner_setup_downloads_fixed_model", False),
                ("model_download_bytes", 1), ("native_setup_start", "PASS"), ("linguistic_quality", "PASS"),
            )
            for key, changed in changes:
                value = subject.decode(raw)
                value[key] = changed
                path.write_bytes(subject.encoded(value))
                with self.subTest(field=key), self.assertRaises(RuntimeError):
                    subject.verify_kit(kit)
            path.write_bytes(raw)
            self.assertEqual(subject.verify_kit(kit)[0], subject.decode(raw))


    def test_resealed_lock_still_requires_complete_fixed_recipe_runtime_and_source_provenance(self):
        with self.inputs() as fixture:
            subject.build(fixture.args)
            kit = fixture.args.output / "kit"
            support = kit / subject.DELIVERED_SUPPORT
            retained = {path: path.read_bytes() for path in
                (kit / subject.KIT_MANIFEST, support / "source-lock.json", support / "setup_madlad7_translation.py")}
            for change in ("recipe", "port", "application", "runtime_missing", "runtime_python",
                           "wheel", "provenance_missing", "provenance_blob", "accepted"):
                def alter(lock, ignored):
                    if change == "recipe":
                        lock["recipe"]["beam_size"] = 2
                    elif change == "port":
                        lock["port"] = 18091
                    elif change == "application":
                        lock["application"]["wheel_sha256"] = "0" * 64
                    elif change == "runtime_missing":
                        del lock["runtime"]["files"]["worker.py"]
                    elif change == "runtime_python":
                        lock["runtime"]["python"] = "3.11.9"
                    elif change == "wheel":
                        lock["wheels"][0]["sha256"] = "0" * 64
                    elif change == "provenance_missing":
                        del lock["provenance"]["source_files"][next(iter(lock["provenance"]["source_files"]))]
                    elif change == "provenance_blob":
                        next(iter(lock["provenance"]["source_files"].values()))["blob"] = "0" * 40
                    else:
                        lock["provenance"]["installed_native_acceptance"] = "PASS"
                self.reseal_kit(kit, lock_change=alter)
                with self.subTest(change=change), self.assertRaises(RuntimeError):
                    subject.verify_kit(kit)
                for path, raw in retained.items():
                    path.write_bytes(raw)
            subject.verify_kit(kit)

    def test_coherently_rehashed_runtime_sources_notices_and_launchers_keep_exact_git_identity(self):
        with self.inputs() as fixture:
            subject.build(fixture.args)
            kit = fixture.args.output / "kit"
            support = kit / subject.DELIVERED_SUPPORT
            meta = (kit / subject.KIT_MANIFEST, support / "source-lock.json", support / "setup_madlad7_translation.py")
            for kind, name in (("runtime", "worker.py"), ("runtime", "madlad7_v2_core.py"),
                               ("notice", "MODEL-CARD.md"), ("notice", "MODEL-LICENSE.txt"),
                               ("launcher", "StartMadlad7V2.cmd")):
                path = support / "runtime" / name if kind == "runtime" else (
                    support / name if kind == "notice" else kit / name)
                saved = {selected: selected.read_bytes() for selected in (*meta, path)}
                path.write_bytes(b"X" + saved[path][1:])
                def alter(lock, ignored):
                    if kind == "runtime":
                        lock["runtime"]["files"][name] = identity(path.read_bytes())
                    elif kind == "notice":
                        lock["notices"][name] = identity(path.read_bytes())
                self.reseal_kit(kit, lock_change=alter)
                with self.subTest(kind=kind, name=name), self.assertRaises(RuntimeError):
                    subject.verify_kit(kit)
                for selected, raw in saved.items():
                    selected.write_bytes(raw)
            subject.verify_kit(kit)

    def test_complete_wheels_metadata_generated_notice_scope_and_extra_members_cannot_drift(self):
        with self.inputs() as fixture:
            subject.build(fixture.args)
            kit = fixture.args.output / "kit"
            support = kit / subject.DELIVERED_SUPPORT
            meta = (kit / subject.KIT_MANIFEST, support / "source-lock.json", support / "setup_madlad7_translation.py")
            for path in (support / "wheels" / fixture.rows[0]["filename"], support / "runtime-inputs.json"):
                raw = path.read_bytes()
                path.write_bytes(b"X" + raw[1:])
                with self.subTest(file=path.name), self.assertRaises(RuntimeError):
                    subject.verify_kit(kit)
                path.write_bytes(raw)
            components_path = support / "RUNTIME_COMPONENTS.json"
            saved = {path: path.read_bytes() for path in (*meta, components_path)}
            for change in ("model", "audit", "notices", "import"):
                value = subject.decode(saved[components_path])
                if change == "model":
                    value["model_payload_included"] = True
                elif change == "audit":
                    value["wheel_audit"]["dependency_closure"]["status"] = "FAIL"
                elif change == "notices":
                    value["wheel_notices"].pop(next(iter(value["wheel_notices"])))
                else:
                    value["runtime_import"] = "PASS"
                components_path.write_bytes(subject.encoded(value))
                def alter(lock, ignored):
                    lock["notices"]["RUNTIME_COMPONENTS.json"] = identity(components_path.read_bytes())
                self.reseal_kit(kit, lock_change=alter)
                with self.subTest(scope=change), self.assertRaises(RuntimeError):
                    subject.verify_kit(kit)
                for path, raw in saved.items():
                    path.write_bytes(raw)
            extra = write(kit, "unlisted.txt", b"unlisted")
            with self.assertRaises(RuntimeError):
                subject.verify_kit(kit)
            extra.unlink()
            path = support / "runtime/wheel_admission.py"
            raw = path.read_bytes()
            path.unlink()
            with self.assertRaises(FileNotFoundError):
                subject.verify_kit(kit)
            path.write_bytes(raw)
            subject.verify_kit(kit)

    def test_actual_persistent_setup_compiles_only_with_one_exact_measured_lock_slot(self):
        path = ROOT / (subject.SUPPORT + "setup_madlad7_translation.py.in")
        raw = path.read_bytes()
        self.assertEqual(git_blob(raw), "3635a1ef00cf9f01c4a3158482dbfeaa94522288")
        template = raw.decode("utf-8")
        checksum = sha(b"finite source-lock bytes")
        rendered = subject.render_setup(template, checksum)
        self.assertEqual(rendered, template.replace("__MADLAD7_V2_SOURCE_LOCK_SHA256__", checksum).encode())
        self.assertIn(("LOCK_SHA256 = '" + checksum + "'").encode(), rendered)
        self.assertNotIn(b"__MADLAD7_V2_", rendered)
        compile(rendered, "actual-owner-setup-compile-only", "exec")
        for value in ("", "0" * 63, "G" * 64, "0" * 65):
            with self.subTest(hash=value), self.assertRaises(RuntimeError):
                subject.render_setup(template, value)
        for changed in (template.replace("__MADLAD7_V2_SOURCE_LOCK_SHA256__", "bound"),
                        template + "\n# __MADLAD7_V2_SOURCE_LOCK_SHA256__\n",
                        template + "\n# __MADLAD7_V2_UNKNOWN_SLOT__\n"):
            with self.assertRaises(RuntimeError):
                subject.render_setup(changed, checksum)
        with self.assertRaises(SyntaxError):
            subject.render_setup(template + "\ndef :\n", checksum)

    def test_real_archives_admit_empty_bytes_but_refuse_raw_names_types_crc_and_incomplete_sets(self):
        finite = {"safe.txt": b"public exact bytes", "empty.txt": b""}
        expected = {name: identity(raw) for name, raw in finite.items()}
        for compression in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
            with zipfile.ZipFile(io.BytesIO(archive_bytes(finite, compression=compression))) as archive:
                subject.check_archive(archive, expected)
        for name in ("../escape", "/absolute", "dir\\file.txt", "safe\0tail", "CON.txt",
                     "trailing.", "space ", "a:b", "folder//file"):
            raw = raw_named_archive(name, b"public")
            self.assertIn(name.encode("utf-8"), raw)
            with zipfile.ZipFile(io.BytesIO(raw)) as archive:
                info = archive.infolist()[0]
                self.assertEqual(info.orig_filename, name)
                admitted_names = {info.filename: identity(b"public")}
                with self.subTest(name=repr(name)), self.assertRaises(RuntimeError):
                    subject.check_archive(archive, admitted_names)
        for mode in (stat.S_IFLNK | 0o777, stat.S_IFDIR | 0o755):
            with zipfile.ZipFile(io.BytesIO(raw_named_archive("safe.txt", b"public", mode=mode))) as archive:
                with self.assertRaises(RuntimeError):
                    subject.check_archive(archive, {"safe.txt": identity(b"public")})
        raw = bytearray(raw_named_archive("safe.txt", b"public", compression=zipfile.ZIP_STORED))
        position = raw.index(b"public")
        raw[position] ^= 1
        with zipfile.ZipFile(io.BytesIO(bytes(raw))) as archive:
            with self.assertRaises(zipfile.BadZipFile):
                subject.check_archive(archive, {"safe.txt": identity(b"public")})
        raw = bytearray(raw_named_archive("safe.txt", b"public"))
        central = raw.index(b"PK\x01\x02")
        struct.pack_into("<H", raw, 6, struct.unpack_from("<H", raw, 6)[0] | 1)
        struct.pack_into("<H", raw, central + 8, struct.unpack_from("<H", raw, central + 8)[0] | 1)
        with zipfile.ZipFile(io.BytesIO(bytes(raw))) as archive:
            with self.assertRaises(RuntimeError):
                subject.check_archive(archive, {"safe.txt": identity(b"public")})
        for changed in ({"safe.txt": finite["safe.txt"]}, {**finite, "other.txt": b"other"},
                        {"SAFE.txt": finite["safe.txt"], "empty.txt": b""}):
            with zipfile.ZipFile(io.BytesIO(archive_bytes(changed))) as archive:
                with self.assertRaises(RuntimeError):
                    subject.check_archive(archive, expected)

    def test_exact_copy_and_inventory_refuse_hash_hardlink_overwrite_and_bounded_path_changes(self):
        source = write(self.root, "source.bin", b"finite exact input")
        wanted = identity(source.read_bytes())
        destination = self.root / "new.bin"
        subject.copy_exact(source, destination, wanted)
        self.assertEqual(destination.read_bytes(), source.read_bytes())
        destination.write_bytes(b"keep existing destination")
        with self.assertRaises(FileExistsError):
            subject.copy_exact(source, destination, wanted)
        self.assertEqual(destination.read_bytes(), b"keep existing destination")
        with self.assertRaises(RuntimeError):
            subject.copy_exact(source, self.root / "wrong-hash.bin", dict(wanted, sha256="0" * 64))
        self.assertFalse((self.root / "wrong-hash.bin").exists())
        link = self.root / "hardlink.bin"
        os.link(source, link)
        with self.assertRaises(RuntimeError):
            subject.copy_exact(source, self.root / "hardlink-copy.bin", wanted)
        link.unlink()
        original = source.read_bytes()
        source.write_bytes(b"X" + original[1:])
        with self.assertRaises(RuntimeError):
            subject.copy_exact(source, self.root / "changed-copy.bin", wanted)
        source.write_bytes(original)
        tree = self.root / "inventory"
        write(tree, "a.txt", b"A")
        write(tree, "sub/b.txt", b"B")
        observed = subject.inventory(tree)
        self.assertEqual(set(observed), {"a.txt", "sub/b.txt"})
        for key, value in (("MAX_PATHS", 1), ("MAX_FILES", 1), ("MAX_EXPANDED", 1)):
            with self.subTest(bound=key), patch.object(subject, key, value):
                with self.assertRaises(RuntimeError):
                    subject.inventory(tree)
        self.assertEqual(subject.inventory(tree), observed)

    def test_mid_archive_input_change_and_archive_size_refuse_without_overwriting_existing_outputs(self):
        root = self.root / "archive-input"
        source = write(root, "value.txt", b"unchanged original")
        expected = subject.inventory(root)
        archive = self.root / "owner.zip"
        real_write = zipfile.ZipFile.write
        changed = []
        def changing(opened, filename, *args, **kwargs):
            result = real_write(opened, filename, *args, **kwargs)
            if not changed:
                Path(filename).write_bytes(b"X" + Path(filename).read_bytes()[1:])
                changed.append(str(filename))
            return result
        with patch.object(subject.zipfile.ZipFile, "write", changing):
            with self.assertRaisesRegex(RuntimeError, "input bytes changed"):
                subject.make_archive(root, expected, archive)
        self.assertEqual(len(changed), 1)
        with zipfile.ZipFile(archive) as opened:
            self.assertEqual(opened.read("value.txt"), b"unchanged original")
        source.write_bytes(b"unchanged original")
        before = archive.read_bytes()
        with self.assertRaises(FileExistsError):
            subject.make_archive(root, expected, archive)
        self.assertEqual(archive.read_bytes(), before)
        small = self.root / "oversized.zip"
        with patch.object(subject, "MAX_ARCHIVE", 1):
            with self.assertRaises(RuntimeError):
                subject.make_archive(root, expected, small)

    def test_extraction_uses_complete_forty_five_members_and_refuses_existing_or_incomplete_destination(self):
        with self.inputs() as fixture:
            result = subject.build(fixture.args)
            expected = result["archive"]["members"]
            archive = Path(result["archive"]["path"])
            target = self.new("second-extraction")
            self.assertEqual(subject.extract_kit(archive, expected, target),
                             {key: result["archive"][key] for key in ("bytes", "sha256")})
            self.assertEqual(subject.inventory(target), expected)
            sentinel = write(target, "existing-owner.txt", b"keep prior owner data")
            with self.assertRaises(RuntimeError):
                subject.extract_kit(archive, expected, target)
            self.assertEqual(sentinel.read_bytes(), b"keep prior owner data")
            broken = write(self.root, "incomplete-owner.zip", archive_bytes({"only.txt": b"incomplete"}))
            refused = self.new("never-created")
            with self.assertRaises(RuntimeError):
                subject.extract_kit(broken, expected, refused)
            self.assertFalse(refused.exists())
            link = self.root / "linked-owner.zip"
            os.link(archive, link)
            with self.assertRaises(RuntimeError):
                subject.extract_kit(link, expected, self.new("linked-extraction"))
            link.unlink()

    def test_unadmitted_helper_refuses_before_execution_and_valid_module_stays_private(self):
        path = write(self.root, "untrusted.py", b"raise AssertionError('This source must not execute')\n")
        with self.assertRaises(RuntimeError):
            subject.pinned_module(path, "0" * 40, "_madlad_unadmitted_contract")
        self.assertNotIn("_madlad_unadmitted_contract", sys.modules)
        raw = b"VALUE = ('finite public data', 7)\n"
        path.write_bytes(raw)
        name = "_madlad_finite_private_contract"
        self.assertNotIn(name, sys.modules)
        module = subject.pinned_module(path, git_blob(raw), name)
        self.assertEqual(module.VALUE, ("finite public data", 7))
        self.assertEqual(module.__file__, str(path))
        self.assertNotIn(name, sys.modules)
        path.write_bytes(raw + b"# changed\n")
        with self.assertRaises(RuntimeError):
            subject.pinned_module(path, git_blob(raw), name)

    def test_build_requires_new_separate_capacity_and_rechecks_sources_after_complete_archive(self):
        with self.inputs() as fixture:
            args = fixture.args
            args.output.mkdir()
            sentinel = write(args.output, "prior.txt", b"keep existing owner output")
            with self.assertRaises(RuntimeError):
                subject.build(args)
            self.assertEqual(sentinel.read_bytes(), b"keep existing owner output")
            args.output = fixture.workspace / "no-space"
            with patch.object(subject.shutil, "disk_usage", return_value=SimpleNamespace(free=0)):
                with self.assertRaisesRegex(RuntimeError, "space"):
                    subject.build(args)
            self.assertFalse(args.output.exists())
            for output in (fixture.wheels / "nested-output", fixture.source / "nested-output",
                           fixture.application / "nested-output"):
                args.output = output
                with self.subTest(output=output), self.assertRaises(RuntimeError):
                    subject.build(args)
                self.assertFalse(output.exists())
            args.output = fixture.workspace / "changed-after-archive"
            real = subject.make_archive
            changed = []
            def change_after(root, expected, archive):
                result = real(root, expected, archive)
                source = fixture.source / (subject.SUPPORT + subject.OWNER_GUIDE)
                source.write_bytes(b"X" + source.read_bytes()[1:])
                changed.append(source)
                return result
            with patch.object(subject, "make_archive", side_effect=change_after):
                with self.assertRaisesRegex(RuntimeError, "committed source differs"):
                    subject.build(args)
            self.assertEqual(len(changed), 1)
            self.assertTrue((args.output / subject.KIT_ARCHIVE).is_file())
            self.assertFalse(args.receipt.exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
