#!/usr/bin/env python3
"""Source-only deferred native acquisition checks; no runtime/model execution."""
from __future__ import annotations

import copy
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import stat
import tempfile
import unittest
from unittest.mock import Mock, patch
import urllib.request
import warnings
import zipfile

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "musicgen_consumer_existing_contracts", ROOT / "scripts/check_musicgen_model_setup.py")
baseline = importlib.util.module_from_spec(spec)
spec.loader.exec_module(baseline)
setup = baseline.setup
sha, encoded, write, snapshot = baseline.sha, baseline.encoded, baseline.write, baseline.snapshot


def wheel_bytes(entries):
    target = io.BytesIO()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        with zipfile.ZipFile(target, "w") as archive:
            for name, data, mode in entries:
                info = zipfile.ZipInfo(name, date_time=(2020, 1, 1, 0, 0, 0))
                info.create_system = 3
                info.external_attr = mode << 16
                info.compress_type = zipfile.ZIP_DEFLATED
                archive.writestr(info, data)
    return target.getvalue()


class RealNativeLockTests(unittest.TestCase):
    def test_reviewed_lock_is_present_compiled_and_exactly_three_native_distributions(self):
        # A missing or placeholder draft lock must fail; there is no skip/fallback.
        lock, raw, deferred = setup.native_inputs()
        self.assertEqual(sha(raw), setup.NATIVE_LOCK_SHA256)
        self.assertEqual({row["name"] for row in lock["distributions"]},
                         {"soundfile", "lameenc", "soxr"})
        self.assertEqual((lock["platform"], lock["python"]), ("win_amd64", "3.11.18"))
        self.assertTrue(deferred)
        for distribution in lock["distributions"]:
            with self.subTest(distribution=distribution["name"]):
                self.assertTrue(distribution["metadata"].endswith(".dist-info/METADATA"))
                self.assertEqual(urllib.parse.urlsplit(distribution["wheel"]["url"]).hostname,
                                 "files.pythonhosted.org")
                for row in distribution["members"]:
                    self.assertIn(Path(row["destination"]).suffix.lower(), (".dll", ".pyd"))
                    self.assertEqual(row["destination"], "runtime/Lib/site-packages/" + row["member"])


class AcquisitionContracts(unittest.TestCase):
    write_receipt = baseline.SmallOfflineSetupTests.write_receipt
    prepare = baseline.SmallOfflineSetupTests.prepare
    no_stage_or_final = baseline.SmallOfflineSetupTests.no_stage_or_final
    original_inputs_unchanged = baseline.SmallOfflineSetupTests.original_inputs_unchanged
    invoke = baseline.SmallOfflineSetupTests.invoke

    def setUp(self):
        baseline.SmallOfflineSetupTests.setUp(self)
        self.native_lock = {
            "schema": "resonance.musicgen-native-acquisitions/1",
            "platform": "win_amd64", "python": "3.11.18", "distributions": []}
        self.native_payloads, self.archive_entries = {}, {}
        specifications = (
            ("soundfile", "0.12.1", "_soundfile_data/libsndfile_x64.dll"),
            ("lameenc", "1.9.0", "lameenc.cp311-win_amd64.pyd"),
            ("soxr", "1.2.0", "soxr/soxr_ext.cp311-win_amd64.pyd"),
        )
        for name, version, member in specifications:
            payload = ("MZ synthetic native member for " + name + "; never executed.").encode()
            destination = "runtime/Lib/site-packages/" + member
            metadata_member = name + "-" + version + ".dist-info/METADATA"
            metadata = ("Metadata-Version: 2.1\nName: " + name + "\nVersion: " + version + "\n\n").encode()
            metadata_destination = "runtime/Lib/site-packages/" + metadata_member
            write(self.code / metadata_destination, metadata)
            self.receipt["files"][metadata_destination] = {"bytes": len(metadata), "sha256": sha(metadata)}
            self.receipt["files"][destination] = {"bytes": len(payload), "sha256": sha(payload)}
            self.native_payloads[destination] = payload
            filename = name + "-" + version + ("-py2.py3-none-win_amd64.whl"
                if name == "soundfile" else "-cp311-cp311-win_amd64.whl")
            entries = [(member, payload, stat.S_IFREG | 0o600),
                       (metadata_member, metadata, stat.S_IFREG | 0o600),
                       ("unused-source.py", b"# not extracted and never imported\n", stat.S_IFREG | 0o600)]
            data = wheel_bytes(entries)
            write(self.assets / "native-wheels" / filename, data)
            distribution = {"name": name, "version": version, "metadata": metadata_destination,
                "wheel": {"filename": filename,
                          "url": "https://files.pythonhosted.org/packages/00/reviewed/" + filename,
                          "bytes": len(data), "sha256": sha(data)},
                "members": [{"member": member, "destination": destination,
                             "bytes": len(payload), "sha256": sha(payload)}]}
            self.native_lock["distributions"].append(distribution)
            self.archive_entries[name] = entries
        self.write_receipt()
        self.enterContext(patch.object(setup, "NATIVE_LOCK_SHA256", "0" * 64))
        self.reseal_lock()
        self.original_inputs = {p: snapshot(p) for p in (self.companion, self.support, self.assets)}

    def reseal_lock(self):
        raw = encoded(self.native_lock)
        setup.NATIVE_LOCK_SHA256 = sha(raw)
        write(self.support / "native-acquisitions.json", raw)
        write(self.companion / "native-acquisitions.json", raw)

    def replace_wheel(self, distribution, entries):
        data = wheel_bytes(entries)
        distribution["wheel"].update(bytes=len(data), sha256=sha(data))
        write(self.assets / "native-wheels" / distribution["wheel"]["filename"], data)
        self.reseal_lock()

    def test_plan_is_inert_and_reports_native_download_and_peak_wheel_space(self):
        before = snapshot(self.root)
        with patch.object(setup, "_download", side_effect=AssertionError("Plan downloaded")), \
             patch.object(setup, "_extract_native", side_effect=AssertionError("Plan extracted")), \
             patch.object(setup, "publish_directory_no_replace", side_effect=AssertionError("Plan published")):
            result = setup.plan(self.companion)
            code, text, error = self.invoke([])
        wheel_sizes = [row["wheel"]["bytes"] for row in self.native_lock["distributions"]]
        models = sum(row["bytes"] for row in self.lock["assets"])
        code_bytes = sum(row["bytes"] for row in self.receipt["files"].values())
        self.assertEqual((code, error), (0, ""))
        self.assertEqual(json.loads(text), result)
        self.assertEqual(result["native_download_bytes"], sum(wheel_sizes))
        self.assertEqual(result["download_bytes"], models + sum(wheel_sizes))
        self.assertEqual(result["free_bytes_required"], code_bytes + models + max(wheel_sizes) + setup.RESERVE)
        self.assertEqual(result["inference"], "NOT_RUN")
        self.assertEqual(snapshot(self.root), before)
        self.network.assert_not_called()

    def test_decline_never_downloads_or_extracts_and_names_original_components(self):
        before = snapshot(self.root)
        with patch("builtins.input", side_effect=(str(self.output), "NO")), \
             patch.object(setup, "_acquire_native", side_effect=AssertionError("Decline acquired")) as acquire:
            code, out, err = self.invoke(["--interactive", "--assets", str(self.assets)])
        self.assertEqual((code, err), (0, ""))
        self.assertIn("Exact original PyPI wheels", out)
        self.assertIn("soundfile 0.12.1", out)
        self.assertIn("Cancelled", out)
        acquire.assert_not_called()
        self.assertEqual(snapshot(self.root), before)

    def test_offline_reconstructs_exact_original_code_before_real_atomic_publication(self):
        original_receipt = (self.companion / "runtime-code.json").read_bytes()
        phases = []
        def status(message):
            self.assertFalse(self.output.exists())
            phases.append(message)
        with patch.object(setup, "_download", side_effect=AssertionError("Offline setup downloaded")), \
             patch.object(setup, "publish_directory_no_replace", wraps=baseline.publish_directory_no_replace) as publish:
            result = self.prepare(on_status=status)
        publish.assert_called_once()
        self.assertEqual(result["status"], "PREPARED")
        for name, row in self.receipt["files"].items():
            with self.subTest(name=name):
                data = (self.output / name).read_bytes()
                self.assertEqual((len(data), sha(data)), (row["bytes"], row["sha256"]))
        self.assertEqual((self.output / "model-setup/runtime-code.json").read_bytes(), original_receipt)
        self.assertEqual((self.output / "model-setup/native-acquisitions.json").read_bytes(),
                         (self.support / "native-acquisitions.json").read_bytes())
        self.assertFalse(list(self.output.rglob("*.whl")))
        self.assertFalse(list(self.output.rglob("unused-source.py")))
        self.assertEqual(sum(message.startswith("Нативний компонент") for message in phases), 3)
        manifest = baseline.LocalModelManifest.load(self.output / "local-model.json", engine="musicgen")
        manifest.verify(require_complete=True, require_unlinked=True)
        self.assertEqual(setup.verify(manifest.path)["status"], "VERIFIED")
        self.assertEqual(list(self.root.glob(".musicgen-prepare-*")), [])
        self.original_inputs_unchanged()
        self.network.assert_not_called()

    def test_missing_offline_original_never_falls_back_to_network(self):
        row = self.native_lock["distributions"][0]["wheel"]
        (self.assets / "native-wheels" / row["filename"]).unlink()
        with self.assertRaises((OSError, ValueError)):
            self.prepare()
        self.no_stage_or_final()
        self.network.assert_not_called()

    def test_explicit_marker_cannot_be_removed_or_changed_to_infer_partial_code(self):
        path = self.companion / "native-acquisitions.json"
        original = path.read_bytes()
        path.unlink()
        with self.assertRaisesRegex(ValueError, "unlisted"):
            self.prepare()
        path.write_bytes(original + b"\n")
        with self.assertRaisesRegex(ValueError, "marker"):
            self.prepare()
        self.no_stage_or_final()

    def test_changed_support_lock_is_rejected_before_native_bytes(self):
        path = self.support / "native-acquisitions.json"
        path.write_bytes(path.read_bytes() + b"\n")
        with self.assertRaisesRegex(ValueError, "lock changed"):
            self.prepare()
        self.no_stage_or_final()

    def test_deferred_rows_and_kept_metadata_must_match_original_code_and_version(self):
        distribution = self.native_lock["distributions"][0]
        destination = distribution["members"][0]["destination"]
        old = self.receipt["files"][destination]["sha256"]
        self.receipt["files"][destination]["sha256"] = "f" * 64
        self.write_receipt()
        with self.assertRaisesRegex(ValueError, "original complete code"):
            self.prepare()
        self.receipt["files"][destination]["sha256"] = old
        name = distribution["metadata"]
        data = (self.code / name).read_bytes().replace(b"Version: 0.12.1", b"Version: 0.12.2")
        write(self.code / name, data)
        self.receipt["files"][name] = {"bytes": len(data), "sha256": sha(data)}
        self.write_receipt()
        with self.assertRaisesRegex(ValueError, "version differs"):
            self.prepare()
        self.no_stage_or_final()

    def test_only_regular_native_members_can_be_deferred_never_source_or_startup_hooks(self):
        original = copy.deepcopy(self.native_lock)
        for relative in ("startup.pth", "soundfile.py", "soundfile-0.12.1.dist-info/injected.pyd",
                         "package.data/native.dll", "../escape.dll", "package:stream.dll"):
            with self.subTest(relative=relative):
                self.native_lock = copy.deepcopy(original)
                row = self.native_lock["distributions"][0]["members"][0]
                row.update(member=relative, destination="runtime/Lib/site-packages/" + relative)
                self.reseal_lock()
                with self.assertRaises((ValueError, baseline.ModelManifestError)):
                    setup.native_inputs()
        self.no_stage_or_final()

    def test_bad_original_wheel_and_bad_selected_member_never_publish(self):
        distribution = self.native_lock["distributions"][0]
        path = self.assets / "native-wheels" / distribution["wheel"]["filename"]
        data = path.read_bytes()
        path.write_bytes(b"!" * len(data))
        with patch.object(setup, "_extract_native", side_effect=AssertionError("Unverified wheel was opened")), \
             self.assertRaisesRegex(ValueError, "identity"):
            self.prepare()
        self.no_stage_or_final()
        entries = list(self.archive_entries[distribution["name"]])
        name, payload, mode = entries[0]
        entries[0] = (name, b"!" * len(payload), mode)
        self.replace_wheel(distribution, entries)
        with self.assertRaisesRegex(ValueError, "member failed"):
            self.prepare()
        self.no_stage_or_final()

    def test_archives_reject_duplicate_alias_traversal_link_and_unlisted_native_member(self):
        distribution = self.native_lock["distributions"][0]
        original_entries = self.archive_entries[distribution["name"]]
        dangerous = [
            original_entries[0],
            (original_entries[0][0].upper(), original_entries[0][1], stat.S_IFREG | 0o600),
            ("../escape.dll", b"synthetic", stat.S_IFREG | 0o600),
            ("linked.dll", b"outside", stat.S_IFLNK | 0o777),
            ("extra.dll", b"unreviewed native bytes", stat.S_IFREG | 0o600),
        ]
        for entry in dangerous:
            with self.subTest(name=entry[0]):
                self.replace_wheel(distribution, [*original_entries, entry])
                with self.assertRaises((ValueError, baseline.ModelManifestError)):
                    self.prepare()
                self.no_stage_or_final()
        self.network.assert_not_called()

    def test_original_wheel_metadata_must_equal_preserved_qualified_metadata(self):
        distribution = self.native_lock["distributions"][0]
        entries = list(self.archive_entries[distribution["name"]])
        name, payload, mode = entries[1]
        entries[1] = (name, payload.replace(b"Version: 0.12.1", b"Version: 9.99.9"), mode)
        self.replace_wheel(distribution, entries)
        with self.assertRaisesRegex(ValueError, "member failed"):
            self.prepare()
        self.no_stage_or_final()

    def test_cancellation_with_a_native_output_present_cleans_owned_stage(self):
        observed = []
        def cancelled():
            paths = list(self.root.glob(".musicgen-prepare-*/prepared/runtime/Lib/site-packages/_soundfile_data/*.dll"))
            if any(path.stat().st_size for path in paths):
                observed.append(True)
                return True
            return False
        with self.assertRaises(InterruptedError):
            self.prepare(cancelled=cancelled)
        self.assertTrue(observed)
        self.no_stage_or_final()
        self.original_inputs_unchanged()

    def test_final_full_original_code_digest_is_not_replaced_by_a_new_self_hash(self):
        modified = []
        def status(message):
            if message.startswith("Модель / Model ") and not modified:
                stage = next(self.root.glob(".musicgen-prepare-*/prepared"))
                name = self.native_lock["distributions"][0]["members"][0]["destination"]
                path = stage / name
                path.write_bytes(b"!" * path.stat().st_size)
                modified.append(name)
        with self.assertRaisesRegex(ValueError, "exact original code"):
            self.prepare(on_status=status)
        self.assertEqual(len(modified), 1)
        self.no_stage_or_final()
        self.original_inputs_unchanged()

    def test_rehashed_extra_pth_does_not_become_part_of_the_reviewed_prepared_runtime(self):
        self.prepare()
        path = self.output / "local-model.json"
        record = json.loads(path.read_bytes())
        name = "runtime/Lib/site-packages/unreviewed.pth"
        data = b"import unreviewed_source\n"
        write(self.output / name, data)
        record["files"][name] = sha(data)
        path.write_bytes(encoded(record))
        baseline.LocalModelManifest.load(path, engine="musicgen").verify(
            require_complete=True, require_unlinked=True)
        with self.assertRaisesRegex(ValueError, "exact reviewed code"):
            setup.verify(path)

    def test_existing_destination_is_preserved_with_original_native_sources_untouched(self):
        write(self.output / "owner.txt", b"owner bytes")
        with self.assertRaises(FileExistsError):
            self.prepare()
        self.assertEqual(snapshot(self.output), {"owner.txt": b"owner bytes"})
        self.assertEqual(list(self.root.glob(".musicgen-prepare-*")), [])
        self.original_inputs_unchanged()


class NativeDownloadContracts(unittest.TestCase):
    def test_fixed_original_wheel_download_uses_real_tls_bounds_and_no_proxy(self):
        payload = b"synthetic pinned wheel response; not an actual ZIP"
        url = "https://files.pythonhosted.org/packages/00/reviewed/soundfile-0.12.1-py2.py3-none-win_amd64.whl"
        row = {"url": url, "bytes": len(payload), "sha256": sha(payload)}
        with tempfile.TemporaryDirectory(prefix="musicgen-native-response-") as temporary:
            target = Path(temporary) / "original.whl"
            response = baseline.Response(payload, url=url, chunk=7)
            opener = Mock()
            opener.open.return_value = response
            with patch.object(setup.urllib.request, "build_opener", return_value=opener) as factory:
                setup._download(row, target, lambda: False, native=True)
            self.assertEqual(target.read_bytes(), payload)
            self.assertTrue(response.closed)
            self.assertTrue(all(0 < size <= 1024**2 for size in response.requests))
            handlers = factory.call_args.args
            self.assertEqual(next(x for x in handlers if isinstance(x, urllib.request.ProxyHandler)).proxies, {})
            self.assertTrue(any(isinstance(x, setup._WheelRedirects) for x in handlers))
            request = opener.open.call_args.args[0]
            self.assertEqual(request.full_url, url)
            self.assertEqual(request.get_header("Accept-encoding"), "identity")
            self.assertIsNone(request.get_header("Authorization"))

    def test_redirects_cannot_leave_original_static_wheel_origin(self):
        original = "https://files.pythonhosted.org/packages/00/reviewed/a.whl"
        handler, request = setup._WheelRedirects(), urllib.request.Request(original)
        for url in ("https://huggingface.co/x.whl", "http://files.pythonhosted.org/packages/a.whl",
                    "https://files.pythonhosted.org/packages/a.whl?token=abc",
                    "https://user:pass@files.pythonhosted.org/packages/a.whl",
                    "https://files.pythonhosted.org:8443/packages/a.whl"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                handler.redirect_request(request, None, 302, "Found", {}, url)
        target = "https://files.pythonhosted.org/packages/00/reviewed/b.whl"
        self.assertEqual(handler.redirect_request(request, None, 302, "Found", {}, target).full_url, target)


if __name__ == "__main__":
    unittest.main(verbosity=2)
