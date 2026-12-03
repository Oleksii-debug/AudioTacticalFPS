#!/usr/bin/env python3
"""Source-only MusicGen setup contracts with real application filesystem guards.

Small synthetic code/model bytes are never executed or deserialized. Filesystem
cases select a temporary synthetic source lock and original-notice fixtures; a
separate unpatched gate checks the real six qualification assets and five actual
notices. Only the Windows controller admission is bypassed on non-Windows hosts.
No LocalModelManifest, verified_reader or atomic publisher is replaced.
"""
from __future__ import annotations

import copy
from contextlib import redirect_stderr, redirect_stdout
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import ssl
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
# Explicit source-only bootstrap; this script is not an installed-origin probe.
sys.path.insert(0, str(ROOT / "src"))


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


setup = load_module("musicgen_consumer_contract", ROOT / "packaging/setup_musicgen_models.py")
qualification = load_module("musicgen_existing_assets", ROOT / "scripts/musicgen_qualification.py")
from carr_library.audio.model_manifest import LocalModelManifest, ModelManifestError
from carr_library.audio.jobs import verified_reader
from carr_library.file_publication import publish_directory_no_replace

if not Path(sys.modules[LocalModelManifest.__module__].__file__).resolve().is_relative_to(ROOT / "src"):
    raise RuntimeError("These source checks loaded the application from another checkout.")

REAL_SUPPORT = setup.SUPPORT
REAL_LOCK_RAW = (REAL_SUPPORT / "source-lock.json").read_bytes()
REAL_LOCK = json.loads(REAL_LOCK_RAW)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def encoded(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def snapshot(root):
    return {p.relative_to(root).as_posix(): p.read_bytes()
            for p in sorted(root.rglob("*")) if p.is_file()}


class RealSourceInputsTests(unittest.TestCase):
    def test_actual_source_lock_is_hash_bound_to_the_current_adapter(self):
        self.assertEqual(sha(REAL_LOCK_RAW), setup.LOCK_SHA256)
        self.assertEqual(REAL_LOCK["schema"], "resonance.musicgen-assets/1")
        self.assertEqual(REAL_LOCK["audiocraft_revision"], qualification.AUDIOCRAFT_REVISION)
        self.assertEqual(setup.AUDIOCRAFT_REVISION, setup.MUSICGEN_SOURCE)
        self.assertEqual(REAL_LOCK["model_revision"], qualification.MODEL_REVISION)
        self.assertEqual(REAL_LOCK["t5_revision"], qualification.T5_REVISION)
        self.assertEqual(REAL_LOCK["model_license"], "CC-BY-NC-4.0")

    def test_all_six_assets_are_the_existing_qualification_pins_and_exact_destinations(self):
        expected = []
        for repository, revision, name, prior_destination, size, digest in qualification.ASSETS:
            destination = (f"hf-cache/hub/models--t5-base/snapshots/{revision}/{name}"
                           if repository == "google-t5/t5-base" else prior_destination)
            expected.append({"repository": repository, "revision": revision,
                "file": name, "destination": destination, "bytes": size, "sha256": digest,
                "url": f"https://huggingface.co/{repository}/resolve/{revision}/{name}"})
        self.assertEqual(len(expected), 6)
        self.assertEqual(REAL_LOCK["assets"], expected)

    def test_all_five_actual_original_notices_are_present_and_verified(self):
        # Deliberately fails if a draft has not yet restored its original notices.
        # A missing file is not skipped or replaced with synthetic license text.
        self.assertEqual(set(REAL_LOCK["notices"]), {
            "APACHE_2_LICENSE.txt", "AUDIOCRAFT_LICENSE.txt", "MUSICGEN_MODEL_CARD.md",
            "MUSICGEN_WEIGHTS_LICENSE.txt", "T5_MODEL_CARD.md"})
        lock, raw = setup.inputs()
        self.assertEqual(raw, REAL_LOCK_RAW)
        self.assertEqual(lock, REAL_LOCK)
        for name, row in lock["notices"].items():
            with self.subTest(name=name):
                data = (REAL_SUPPORT / name).read_bytes()
                self.assertEqual(len(data), row["bytes"])
                self.assertEqual(sha(data), row["sha256"])


class SmallOfflineSetupTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="resonance-musicgen-contract-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.companion = self.root / "companion"
        self.code = self.companion / "code"
        self.support = self.root / "support"
        self.assets = self.root / "already-acquired"
        self.output = self.root / "prepared"
        self.lock = copy.deepcopy(REAL_LOCK)
        self.profile = {
            "schema": "resonance.audiocraft-inference-profile/1",
            "source_revision": setup.AUDIOCRAFT_REVISION,
            "source_package_tree": setup.PACKAGE_TREE,
            "distribution": {"name": "carr-audiocraft-inference", "version": setup.PROFILE_VERSION},
            "omitted_requirements": ["pesq"],
            "package_source_modified": False,
        }
        payloads = {
            "runtime/python.exe": b"Synthetic controller bytes; never executable.",
            "runtime/Lib/site-packages/audiocraft/__init__.py": b"# synthetic source; never imported\n",
            "runtime/LICENSE.txt": b"Synthetic code notice, not a real runtime distribution.",
            setup.PROFILE_PATH: encoded(self.profile),
        }
        for name, data in payloads.items():
            write(self.code / name, data)
        self.receipt = {
            "schema": "resonance.musicgen-code/1", "platform": "win_amd64", "python": "3.11.18",
            "audiocraft_revision": setup.AUDIOCRAFT_REVISION, "source_commit": "1" * 40,
            "files": {name: {"bytes": len(data), "sha256": sha(data)} for name, data in payloads.items()},
        }
        self.write_receipt()
        for index, row in enumerate(self.lock["assets"], 1):
            data = (f"Synthetic asset {index}: " + row["file"]).encode()
            row.update(bytes=len(data), sha256=sha(data))
            relative = "t5/" + row["file"] if row["repository"] == "google-t5/t5-base" else row["file"]
            write(self.assets / relative, data)
        for name, row in self.lock["notices"].items():
            data = ("Synthetic notice fixture only: " + name).encode()
            row.update(bytes=len(data), sha256=sha(data))
            write(self.support / name, data)
        raw = encoded(self.lock)
        write(self.support / "source-lock.json", raw)
        self.enterContext(patch.object(setup, "SUPPORT", self.support))
        self.enterContext(patch.object(setup, "LOCK_SHA256", sha(raw)))
        if sys.platform != "win32":
            # Exercise actual Linux filesystem contracts, without pretending the
            # synthetic .exe is a working Windows runtime or running its bytes.
            self.enterContext(patch.object(setup, "_windows", return_value=None))
        self.network = self.enterContext(patch.object(urllib.request.OpenerDirector, "open",
            side_effect=AssertionError("Source filesystem contract attempted real network access.")))
        self.original_inputs = {p: snapshot(p) for p in (self.companion, self.support, self.assets)}

    def write_receipt(self):
        write(self.companion / "runtime-code.json", encoded(self.receipt))

    def update_profile(self):
        data = encoded(self.profile)
        write(self.code / setup.PROFILE_PATH, data)
        self.receipt["files"][setup.PROFILE_PATH] = {"bytes": len(data), "sha256": sha(data)}
        self.write_receipt()

    def prepare(self, **kwargs):
        return setup.prepare(self.companion, self.output, accepted=True, assets=self.assets, **kwargs)

    def no_stage_or_final(self):
        self.assertFalse(self.output.exists())
        self.assertEqual(list(self.root.glob(".musicgen-prepare-*")), [])

    def original_inputs_unchanged(self):
        for path, before in self.original_inputs.items():
            self.assertEqual(snapshot(path), before)

    def invoke(self, args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            result = setup.main(["--companion", str(self.companion), *args])
        return result, out.getvalue(), err.getvalue()

    def test_plan_and_plain_cli_are_inert_without_downloader_or_publisher(self):
        before = snapshot(self.root)
        with patch.object(setup, "_download", side_effect=AssertionError("Plan downloaded")), \
             patch.object(setup, "publish_directory_no_replace", side_effect=AssertionError("Plan published")):
            result = setup.plan(self.companion)
            code, out, err = self.invoke([])
        self.assertEqual(result["action"], "PLAN_ONLY")
        self.assertEqual(result["download_bytes"], sum(row["bytes"] for row in self.lock["assets"]))
        self.assertEqual(result["inference"], "NOT_RUN")
        self.assertIs(result["registered"], False)
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(json.loads(out), result)
        self.assertEqual(snapshot(self.root), before)
        self.network.assert_not_called()

    def test_exact_boolean_consent_precedes_platform_input_and_filesystem_effects(self):
        before = snapshot(self.root)
        with patch.object(setup, "_windows", side_effect=AssertionError("Platform guard reached")) as windows, \
             patch.object(setup, "inputs", side_effect=AssertionError("Inputs read")) as inputs, \
             patch.object(setup, "publish_directory_no_replace", side_effect=AssertionError("Publication reached")) as publish:
            for accepted in (False, None, 1, "YES"):
                with self.subTest(accepted=accepted), self.assertRaisesRegex(ValueError, "Explicit"):
                    setup.prepare(self.companion, self.output, accepted=accepted, assets=self.assets)
        windows.assert_not_called()
        inputs.assert_not_called()
        publish.assert_not_called()
        self.assertEqual(snapshot(self.root), before)

    def test_interactive_decline_and_eof_never_prepare_or_change_bytes(self):
        before = snapshot(self.root)
        for responses in ((str(self.output), "NO"), (str(self.output), "yes"), (EOFError(),)):
            with self.subTest(responses=tuple(map(str, responses))), \
                 patch("builtins.input", side_effect=responses), \
                 patch.object(setup, "prepare", side_effect=AssertionError("Decline prepared")) as prepared:
                code, out, err = self.invoke(["--interactive", "--output", str(self.output), "--assets", str(self.assets)])
            self.assertEqual((code, err), (0, ""))
            prepared.assert_not_called()
            self.assertIn("Cancelled", out)
            self.assertEqual(snapshot(self.root), before)

    def test_offline_prepare_uses_real_readers_atomic_publication_and_complete_manifest(self):
        self.assertIs(setup.verified_reader, verified_reader)
        self.assertIs(setup.publish_directory_no_replace, publish_directory_no_replace)
        phases = []
        def status(message):
            phases.append(message)
            self.assertFalse(self.output.exists(), "Final destination became visible before the commit point.")
        with patch.object(setup, "_download", side_effect=AssertionError("Offline setup downloaded")), \
             patch.object(setup, "verified_reader", wraps=verified_reader) as readers, \
             patch.object(setup, "publish_directory_no_replace", wraps=publish_directory_no_replace) as publisher:
            result = self.prepare(on_status=status)
        self.assertEqual(result["status"], "PREPARED")
        self.assertEqual(result["inference"], "NOT_RUN")
        self.assertIs(result["registered"], False)
        self.assertGreater(readers.call_count, 6)
        publisher.assert_called_once()
        stage, destination = publisher.call_args.args
        self.assertEqual(destination, self.output)
        self.assertFalse(stage.exists())
        checked = LocalModelManifest.load(self.output / "local-model.json", engine="musicgen")
        verification = checked.verify(require_complete=True, require_unlinked=True)
        self.assertEqual(verification["files"], result["files"])
        self.assertEqual(checked.settings["timeout_seconds"], 3600)
        self.assertTrue(checked.license_accepted and checked.trusted_weights and checked.personal_noncommercial)
        self.assertEqual(setup.verify(checked.path)["status"], "VERIFIED")
        self.assertTrue(any("Verifying every installed file" in message for message in phases))
        self.assertEqual(list(self.root.glob(".musicgen-prepare-*")), [])
        self.original_inputs_unchanged()
        self.network.assert_not_called()

    def test_interactive_exact_yes_runs_the_real_offline_prepare_then_verify(self):
        with patch("builtins.input", side_effect=(str(self.output), "YES")), \
             patch.object(setup, "_download", side_effect=AssertionError("Offline CLI downloaded")):
            code, out, err = self.invoke(["--interactive", "--assets", str(self.assets)])
        self.assertEqual((code, err), (0, ""))
        self.assertIn("Ready model manifest", out)
        self.assertEqual(setup.verify(self.output / "local-model.json")["status"], "VERIFIED")
        self.original_inputs_unchanged()

    def test_same_size_bad_code_digest_cleans_private_stage_without_final(self):
        path = self.code / "runtime/python.exe"
        original = path.read_bytes()
        path.write_bytes(b"X" * len(original))
        with self.assertRaisesRegex(ValueError, "identity"):
            self.prepare()
        self.no_stage_or_final()
        self.assertEqual(path.read_bytes(), b"X" * len(original))
        self.network.assert_not_called()

    def test_same_size_bad_model_digest_cleans_private_stage_without_final(self):
        path = self.assets / "state_dict.bin"
        original = path.read_bytes()
        path.write_bytes(b"Z" * len(original))
        with self.assertRaisesRegex(ValueError, "identity"):
            self.prepare()
        self.no_stage_or_final()
        self.network.assert_not_called()

    def test_unlisted_code_never_enters_a_prepared_runtime(self):
        write(self.code / "runtime/Lib/site-packages/startup.pth", b"import unwanted\n")
        with self.assertRaisesRegex(ValueError, "unlisted"):
            self.prepare()
        self.no_stage_or_final()

    def test_previous_in_tree_sentinel_cannot_hide_unlisted_input(self):
        write(self.code / ".unused-manifest-name", b"unlisted synthetic file\n")
        with self.assertRaisesRegex(ValueError, "unlisted"):
            self.prepare()
        self.no_stage_or_final()

    def test_full_pesq_or_modified_source_profile_is_not_the_reviewed_inference_profile(self):
        for field, value in (("omitted_requirements", []), ("package_source_modified", True)):
            with self.subTest(field=field):
                original = self.profile[field]
                self.profile[field] = value
                self.update_profile()
                with self.assertRaisesRegex(ValueError, "inference profile"):
                    self.prepare()
                self.no_stage_or_final()
                self.profile[field] = original
                self.update_profile()

    def test_existing_destination_is_preserved_before_any_publication(self):
        write(self.output / "retained.txt", b"existing owner bytes")
        with self.assertRaises(FileExistsError):
            self.prepare()
        self.assertEqual(snapshot(self.output), {"retained.txt": b"existing owner bytes"})
        self.assertEqual(list(self.root.glob(".musicgen-prepare-*")), [])

    def test_real_no_replace_commit_preserves_a_destination_created_after_admission(self):
        reached = []
        def status(message):
            if "Verifying every installed file" in message:
                write(self.output / "retained.txt", b"concurrent owner bytes")
                reached.append(message)
        with self.assertRaises(FileExistsError):
            self.prepare(on_status=status)
        self.assertEqual(len(reached), 1)
        self.assertEqual(snapshot(self.output), {"retained.txt": b"concurrent owner bytes"})
        self.assertEqual(list(self.root.glob(".musicgen-prepare-*")), [])
        self.original_inputs_unchanged()

    def test_cancellation_after_code_copy_cleans_stage_and_keeps_inputs(self):
        stopping = [False]
        def status(message):
            if message.startswith("Модель / Model "):
                stopping[0] = True
        with self.assertRaises(InterruptedError):
            self.prepare(cancelled=lambda: stopping[0], on_status=status)
        self.assertTrue(stopping[0])
        self.no_stage_or_final()
        self.original_inputs_unchanged()
        self.network.assert_not_called()

    def test_rehashed_extra_and_same_count_pth_cannot_replace_the_exact_code_inventory(self):
        for replacement in (False, True):
            with self.subTest(replacement=replacement):
                self.output = self.root / ("replaced-code" if replacement else "extra-code")
                self.prepare()
                path = self.output / "local-model.json"
                raw = json.loads(path.read_bytes())
                before_count = len(raw["files"])
                injected = "runtime/Lib/site-packages/unreviewed.pth"
                if replacement:
                    old = "runtime/Lib/site-packages/audiocraft/__init__.py"
                    (self.output / old).unlink()
                    del raw["files"][old]
                payload = b"import code_not_in_the_reviewed_companion\n"
                write(self.output / injected, payload)
                raw["files"][injected] = sha(payload)
                path.write_bytes(encoded(raw))
                self.assertEqual(len(raw["files"]), before_count + (0 if replacement else 1))
                # A generic, complete, freshly hashed manifest is insufficient:
                # the exact setup verifier must still enforce the source receipt.
                LocalModelManifest.load(path, engine="musicgen").verify(
                    require_complete=True, require_unlinked=True)
                with self.assertRaisesRegex(ValueError, "exact reviewed code"):
                    setup.verify(path)

    def test_original_notice_tampering_fails_before_publication(self):
        name = next(iter(self.lock["notices"]))
        path = self.support / name
        path.write_bytes(b"!" * path.stat().st_size)
        with self.assertRaisesRegex(ValueError, "license or model card"):
            self.prepare()
        self.no_stage_or_final()

    def test_download_failure_is_cleaned_by_real_prepare_without_final(self):
        row = self.lock["assets"][0]
        response = Response(b"!" * row["bytes"])
        opener = Mock()
        opener.open.return_value = response
        with patch.object(setup.urllib.request, "build_opener", return_value=opener), \
             self.assertRaisesRegex(ValueError, "identity"):
            setup.prepare(self.companion, self.output, accepted=True)
        self.assertTrue(response.closed)
        self.no_stage_or_final()
        self.original_inputs_unchanged()


class Response(io.BytesIO):
    def __init__(self, payload, *, url="https://huggingface.co/model/file",
                 status=200, headers=None, chunk=None):
        super().__init__(payload)
        self.url, self.status, self.chunk = url, status, chunk
        self.headers = {"Content-Length": str(len(payload))} if headers is None else headers
        self.requests = []

    def geturl(self):
        return self.url

    def read1(self, size=-1):
        self.requests.append(size)
        return super().read(size if self.chunk is None else min(size, self.chunk))


class DownloadBoundaryTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="resonance-musicgen-download-contract-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.payload = b"small pinned public-response fixture"
        self.row = {"url": "https://huggingface.co/model/resolve/" + "a" * 40 + "/weights.bin",
                    "bytes": len(self.payload), "sha256": sha(self.payload)}
        self.path = self.root / "owned-stage/asset.bin"

    def fetch(self, response, *, cancelled=lambda: False, progress=lambda a, b: None):
        opener = Mock()
        opener.open.return_value = response
        with patch.object(setup.urllib.request, "build_opener", return_value=opener) as factory:
            setup._download(self.row, self.path, cancelled, on_progress=progress)
        return opener, factory

    def test_success_is_bounded_identity_https_without_ambient_proxy(self):
        response = Response(self.payload, chunk=5)
        progress = []
        opener, factory = self.fetch(response, progress=lambda a, b: progress.append((a, b)))
        self.assertTrue(response.closed)
        self.assertEqual(self.path.read_bytes(), self.payload)
        self.assertTrue(all(0 < count <= 1024**2 for count in response.requests))
        self.assertEqual(progress, [(len(self.payload), len(self.payload))])
        request = opener.open.call_args.args[0]
        self.assertEqual(request.get_header("Accept-encoding"), "identity")
        self.assertEqual(opener.open.call_args.kwargs, {"timeout": 30})
        handlers = factory.call_args.args
        self.assertEqual(next(x for x in handlers if isinstance(x, urllib.request.ProxyHandler)).proxies, {})
        self.assertIsInstance(next(x for x in handlers if isinstance(x, setup._Redirects)), setup._Redirects)
        context = next(x for x in handlers if isinstance(x, urllib.request.HTTPSHandler))._context
        self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(context.check_hostname)

    def test_redirects_require_the_same_reviewed_https_boundary(self):
        handler = setup._Redirects()
        request = urllib.request.Request(self.row["url"])
        for target in ("http://huggingface.co/file", "https://example.org/file",
                       "https://user:password@huggingface.co/file", "https://huggingface.co:8443/file",
                       "https://huggingface.co/file#fragment"):
            with self.subTest(target=target), self.assertRaises(ValueError):
                handler.redirect_request(request, None, 302, "Found", {}, target)
        target = "https://cas-bridge.xethub.hf.co/pinned-object"
        redirected = handler.redirect_request(request, None, 302, "Found", {}, target)
        self.assertEqual(redirected.full_url, target)
        self.assertEqual((handler.max_redirections, handler.max_repeats), (4, 2))

    def test_response_redirect_encoding_status_and_declared_size_rejected_before_body(self):
        bad = [
            {"url": "https://example.org/escaped"},
            {"status": 206},
            {"headers": {"Content-Encoding": "gzip"}},
            {"headers": {"Content-Length": str(len(self.payload) + 1)}},
            {"headers": {"Content-Length": "-1"}},
        ]
        for index, options in enumerate(bad):
            with self.subTest(options=options):
                self.path = self.root / str(index) / "asset.bin"
                response = Response(self.payload, **options)
                with self.assertRaises(ValueError):
                    self.fetch(response)
                self.assertTrue(response.closed)
                self.assertEqual(response.requests, [])

    def test_short_long_and_same_size_wrong_digest_responses_never_verify(self):
        for index, payload in enumerate((self.payload[:-1], self.payload + b"!", b"!" * len(self.payload))):
            with self.subTest(size=len(payload)):
                self.path = self.root / str(index) / "asset.bin"
                response = Response(payload, headers={})
                with self.assertRaises((OSError, ValueError)):
                    self.fetch(response)
                self.assertTrue(response.closed)
                self.assertTrue(all(0 < size <= len(self.payload) + 1 for size in response.requests))
                self.assertLessEqual(self.path.stat().st_size, len(self.payload))

    def test_download_deadline_refuses_before_any_body_read(self):
        response = Response(self.payload)
        with patch.object(setup.time, "monotonic", side_effect=(0.0, 3601.0)), \
             self.assertRaises(TimeoutError):
            self.fetch(response)
        self.assertTrue(response.closed)
        self.assertEqual(response.requests, [])

    def test_download_cancellation_stops_after_the_first_bounded_chunk(self):
        response = Response(self.payload, chunk=5)
        with self.assertRaises(InterruptedError):
            self.fetch(response, cancelled=lambda: bool(response.requests))
        self.assertTrue(response.closed)
        self.assertEqual(len(response.requests), 1)
        self.assertLessEqual(self.path.stat().st_size, 5)


if __name__ == "__main__":
    unittest.main(verbosity=2)
