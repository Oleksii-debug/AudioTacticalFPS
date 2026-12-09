"""Synthetic contract tests only: these never download or qualify a speech model."""
import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock
import wave
import zipfile

import native_diarization_probe as probe


def wav_bytes(seconds, *, first=b"\x00\x00", second=None):
    raw = first * (16000 * seconds)
    if second is not None:
        raw = first * (16000 * (seconds // 2)) + second * (16000 * (seconds // 2))
    stream = io.BytesIO()
    with wave.open(stream, "wb") as target:
        target.setnchannels(1)
        target.setsampwidth(2)
        target.setframerate(16000)
        target.writeframes(raw)
    return stream.getvalue()


def rttm(rows, name=probe.RECORDING_ID):
    return "".join("SPEAKER " + name + " 1 " + probe._timestamp(a) + " " +
        probe._timestamp(b-a) + " <NA> <NA> " + s + " <NA> <NA>\n"
        for s, a, b in rows).encode("ascii")


class NativeProbeContracts(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name).resolve()
        self.addCleanup(self.temp.cleanup)

    def test_preparation_failure_is_retained_without_claiming_inference(self):
        work, evidence = self.root / "work", self.root / "evidence"
        with mock.patch.object(probe, "_prepare_private", side_effect=ValueError("asset rejected")):
            with self.assertRaisesRegex(ValueError, "asset rejected"):
                probe.prepare(work, evidence, "1"*40)
        report = json.loads((evidence / "prepare-failure.json").read_text())
        self.assertEqual(report["status"], "FAIL")
        self.assertEqual(report["inference"], "NOT_RUN")
        self.assertFalse((evidence / "prepare-report.json").exists())

    def test_asset_pin_checks_actual_bytes_and_materialization(self):
        path = self.root / "asset"
        data = b"GGUFsynthetic-unit-fixture"
        path.write_bytes(data)
        git_blob = hashlib.sha1(b"blob " + str(len(data)).encode() + b"\x00" + data).hexdigest()
        self.assertEqual(probe._verify_asset(path, size=len(data),
            sha256=hashlib.sha256(data).hexdigest(), git_blob=git_blob),
            hashlib.sha256(data).hexdigest())
        for options in (dict(size=len(data)+1), dict(sha256="0"*64), dict(git_blob="0"*40)):
            with self.subTest(options=options), self.assertRaises(ValueError):
                probe._verify_asset(path, **options)
        path.write_bytes(b"version https://git-lfs.github.com/spec/v1\noid sha256:x\n")
        with self.assertRaises(ValueError):
            probe._verify_asset(path)

    def test_inventory_detects_extra_empty_directories(self):
        pack = self.root / "pack"
        pack.mkdir()
        (pack / "runtime.exe").write_bytes(b"test")
        before = probe.inventory(pack)
        (pack / "unreviewed").mkdir()
        after = probe.inventory(pack)
        self.assertNotEqual(before, after)
        self.assertEqual(after["unreviewed"], {"kind": "directory"})

    def test_inventory_detects_content_change(self):
        pack = self.root / "pack"
        pack.mkdir()
        (pack / "model").write_bytes(b"AAAA")
        before = probe.inventory(pack)
        (pack / "model").write_bytes(b"BBBB")
        self.assertNotEqual(before, probe.inventory(pack))

    def test_relative_path_rejects_windows_aliases_and_escape(self):
        for name in ("../outside", "/absolute", "C:/drive", "a\\b", "a/../b", "a//b",
                     "NUL.txt", "a/COM1", "a/trailing.", "a/trailing ", "a/\x01"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                probe._relative(name)

    def test_zip_rejects_escape_duplicate_case_and_link(self):
        cases = [
            [("../outside", b"x")],
            [("A.dll", b"x"), ("a.dll", b"y")],
            [("C:/absolute", b"x")],
        ]
        for number, rows in enumerate(cases):
            archive = self.root / ("bad" + str(number) + ".zip")
            with zipfile.ZipFile(archive, "w") as target:
                for name, data in rows:
                    target.writestr(name, data)
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                probe.extract_runtime(archive, self.root / ("extract" + str(number)))
        linked = self.root / "linked.zip"
        row = zipfile.ZipInfo("link")
        row.create_system = 3
        row.external_attr = (0o120777 << 16)
        with zipfile.ZipFile(linked, "w") as target:
            target.writestr(row, "elsewhere")
        with self.assertRaises(ValueError):
            probe.extract_runtime(linked, self.root / "linked")

    def test_relative_path_rejects_extended_windows_device_aliases(self):
        for name in ("CONIN$", "CONOUT$.txt", "a/COM¹", "a/lpt².dll",
                     "COM³.log", "NUL .txt", "LPT1 .dll", "aux .txt"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                probe._relative(name)

    def test_zip_rejects_ambiguous_path_prefixes_before_extraction(self):
        cases = [
            ("A/x.dll", "a/y.dll"), ("release/B/x", "release/b/y"),
            ("A/", "a/x"), ("A/x", "a/"), ("a", "a/x"),
            ("a/x", "a"), ("a/b", "a/b/"), ("a/b/", "a/b"),
        ]
        for number, names in enumerate(cases):
            archive = self.root / ("prefix" + str(number) + ".zip")
            destination = self.root / ("prefix-extract" + str(number))
            with zipfile.ZipFile(archive, "w") as target:
                for name in names:
                    target.writestr(name, b"" if name.endswith("/") else b"x")
            with self.subTest(names=names):
                with self.assertRaises(ValueError):
                    probe.extract_runtime(archive, destination)
                self.assertFalse(destination.exists())

    def test_zip_accepts_consistent_implicit_and_explicit_directories(self):
        cases = [
            ("a/x", "a/y"), ("a/", "a/x"), ("a/x", "a/"),
            ("a/b/x", "a/b/", "a/"), ("a/b/x", "a/c/y"),
        ]
        for number, names in enumerate(cases):
            archive = self.root / ("valid-prefix" + str(number) + ".zip")
            destination = self.root / ("valid-extract" + str(number))
            with zipfile.ZipFile(archive, "w") as target:
                for name in names:
                    target.writestr(name, b"" if name.endswith("/") else b"x")
            with self.subTest(names=names):
                probe.extract_runtime(archive, destination)
                for name in names:
                    if not name.endswith("/"):
                        self.assertEqual((destination / name).read_bytes(), b"x")

    def test_zip_preserves_plain_native_layout(self):
        archive = self.root / "good.zip"
        with zipfile.ZipFile(archive, "w") as target:
            target.writestr("release/bin/nemo-speech.exe", b"synthetic PE fixture")
            target.writestr("release/share/LICENSE", b"synthetic legal fixture")
        probe.extract_runtime(archive, self.root / "unpacked")
        self.assertEqual((self.root / "unpacked/release/bin/nemo-speech.exe").read_bytes(),
                         b"synthetic PE fixture")

    def test_crop_preserves_three_speakers_and_overlap_without_reference_cherry_picking(self):
        rows = [dict(speaker=s, start_ms=a, end_ms=b) for s, a, b in (
            ("fourth", 26750, 27110), ("a", 28030, 31130),
            ("b", 29000, 33000), ("c", 48550, 51160), ("a", 57620, 59890))]
        crop = probe.crop_reference(rows)
        self.assertEqual({r["speaker"] for r in crop}, {"a", "b", "c"})
        self.assertIn(dict(speaker="a", start_ms=0, end_ms=1130), crop)
        self.assertIn(dict(speaker="b", start_ms=0, end_ms=3000), crop)
        self.assertIn(dict(speaker="c", start_ms=18550, end_ms=21160), crop)

    def test_actual_pcm_crop_matches_same_reference_time_window(self):
        pack = self.root / "pack"
        (pack / "fixture").mkdir(parents=True)
        (pack / "fixture/source.wav").write_bytes(wav_bytes(60, second=b"\x01\x00"))
        original_rows = [("a", 28030, 31130), ("b", 32000, 34000),
                         ("c", 48000, 60000), ("fourth", 10000, 10100)]
        (pack / "fixture/source.rttm").write_bytes(rttm(original_rows, "ami_en2002d_2132"))
        result = probe.derive_fixture(pack)
        with wave.open(str(pack / probe.PCM_FILE), "rb") as audio:
            self.assertEqual(audio.getnframes(), 480000)
            self.assertEqual(audio.readframes(480000), b"\x01\x00" * 480000)
        info = probe.verify_pcm_observation(pack / probe.PCM_FILE,
                                            result["cropped_media_sha256"], 30000)
        self.assertEqual(info["duration_ms"], 30000)
        text = (pack / probe.REFERENCE_FILE).read_text()
        self.assertNotIn("fourth", text)
        self.assertIn("0.000 1.130", text)
        self.assertIn("18.000 12.000", text)

    def test_crop_rejects_source_changed_between_reference_and_retained_pcm(self):
        pack = self.root / "pack"
        (pack / "fixture").mkdir(parents=True)
        source = pack / "fixture/source.wav"
        source.write_bytes(wav_bytes(60))
        rows = [("a", 28030, 31130), ("b", 32000, 34000),
                ("c", 48000, 60000), ("fourth", 10000, 10100)]
        (pack / "fixture/source.rttm").write_bytes(rttm(rows, "ami_en2002d_2132"))
        original_read = probe.read_bound

        def change_before_retention(path, limit, cancelled, **kwargs):
            if path == source and limit == 2 * 1024**2 and kwargs.get("retain"):
                source.write_bytes(wav_bytes(60, first=b"\x01\x00"))
            return original_read(path, limit, cancelled, **kwargs)

        with mock.patch.object(probe, "read_bound", side_effect=change_before_retention):
            with self.assertRaisesRegex(ValueError, "changed before cropping"):
                probe.derive_fixture(pack)
        self.assertFalse((pack / probe.PCM_FILE).exists())
        self.assertFalse((pack / probe.REFERENCE_FILE).exists())

    def test_prepared_evidence_rejects_same_length_changed_member(self):
        pack = self.root / "pack"
        pack.mkdir()
        source, target = pack / "reference.rttm", self.root / "reference.rttm"
        source.write_bytes(b"abc")
        entry = probe.inventory(pack)["reference.rttm"]
        source.write_bytes(b"xyz")
        with self.assertRaisesRegex(ValueError, "differs from inventory"):
            probe._publish_inventory_member(source, target, entry)
        self.assertFalse(target.exists())

    def test_prepared_evidence_publishes_exact_inventory_without_replacement(self):
        pack = self.root / "pack"
        pack.mkdir()
        source, target = pack / "reference.rttm", self.root / "reference.rttm"
        source.write_bytes(b"abc")
        entry = probe.inventory(pack)["reference.rttm"]
        probe._publish_inventory_member(source, target, entry)
        self.assertEqual(target.read_bytes(), b"abc")
        self.assertEqual(probe._digest(target), entry["sha256"])
        with self.assertRaises(FileExistsError):
            probe._publish_inventory_member(source, target, entry)
        self.assertEqual(target.read_bytes(), b"abc")

    def test_prepared_evidence_rejects_wrong_inventory_size(self):
        source, target = self.root / "source", self.root / "target"
        source.write_bytes(b"abc")
        entry = dict(bytes=4, sha256=probe._digest(source))
        with self.assertRaisesRegex(ValueError, "differs from inventory"):
            probe._publish_inventory_member(source, target, entry)
        self.assertFalse(target.exists())

    def test_first_half_preserves_disjoint_pcm_four_speakers_and_boundary(self):
        pack = self.root / "pack"
        (pack / "fixture").mkdir(parents=True)
        (pack / "fixture/source.wav").write_bytes(wav_bytes(60, second=b"\x01\x00"))
        rows = [("a", 0, 15610), ("b", 2500, 2890), ("c", 2860, 3120),
                ("d", 26750, 27110), ("b", 28030, 31130),
                ("a", 48000, 60000), ("c", 32000, 34000)]
        (pack / "fixture/source.rttm").write_bytes(rttm(rows, "ami_en2002d_2132"))
        first = probe.fixture_for("first-half")
        before = probe.derive_fixture(pack, fixture_name="first-half")
        after = probe.derive_fixture(pack)
        with wave.open(str(pack / first["pcm"]), "rb") as audio:
            self.assertEqual(audio.readframes(480000), b"\x00\x00" * 480000)
        self.assertNotEqual(before["cropped_media_sha256"], after["cropped_media_sha256"])
        data = (pack / first["reference"]).read_text()
        self.assertIn("28.030 1.970", data)
        self.assertIn("26.750 0.360", data)
        self.assertIn(first["recording_id"], data)
        self.assertNotIn("48.000", data)
        self.assertIn("0.0--30.0 s PCM frames", probe.attribution_for("first-half"))
        self.assertIn("has four reference speakers", probe.attribution_for("first-half"))

    def test_fixed_fixture_names_and_crop_boundaries_fail_closed(self):
        for start, end in ((-1, 30000), (0, 60001), (30000, 30000), (True, 30000)):
            with self.subTest(start=start, end=end), self.assertRaises(ValueError):
                probe.crop_reference([], start_ms=start, end_ms=end)
        with self.assertRaises(ValueError):
            probe.fixture_for("arbitrary")
        args = probe.inference_args("local.exe", "fixed.wav", "local.gguf",
                                    "full-attention", fixture_name="first-half")
        self.assertEqual(args[-1], probe.fixture_for("first-half")["recording_id"])
        self.assertEqual(probe.fixture_for("baseline"), probe.FIXTURE)

    def test_full_recording_preserves_both_halves_and_one_continuous_reference(self):
        pack, evidence = self.root / "pack", self.root / "evidence"
        (pack / "fixture").mkdir(parents=True)
        evidence.mkdir()
        (pack / "fixture/source.wav").write_bytes(wav_bytes(60, second=b"\x01\x00"))
        rows = [("a", 0, 15610), ("b", 2500, 2890), ("c", 2860, 3120),
                ("d", 26750, 27110), ("b", 28030, 31130),
                ("a", 48000, 60000), ("c", 32000, 34000)]
        (pack / "fixture/source.rttm").write_bytes(rttm(rows, "ami_en2002d_2132"))
        fixture = probe.fixture_for("full-recording")
        derived = probe.derive_fixture(pack, fixture_name="full-recording")
        self.assertEqual(fixture["duration_ms"], 60000)
        with wave.open(str(pack / fixture["pcm"]), "rb") as audio:
            self.assertEqual(audio.getnframes(), 960000)
            self.assertEqual(audio.readframes(480000), b"\x00\x00" * 480000)
            self.assertEqual(audio.readframes(480000), b"\x01\x00" * 480000)
        self.assertEqual(derived["original_media_sha256"], derived["cropped_media_sha256"])
        data = (pack / fixture["reference"]).read_bytes()
        self.assertEqual(data, rttm(rows, fixture["recording_id"]))
        self.assertIn(b"28.030 3.100", data)
        self.assertIn("0.0--60.0 s PCM frames", probe.attribution_for("full-recording"))
        self.assertIn("has four reference speakers", probe.attribution_for("full-recording"))
        report = probe.admit_output(pack, evidence, data, fixture_name="full-recording")
        self.assertEqual(report["duration_ms"], 60000)
        self.assertEqual(report["metrics"]["der"]["result"]["der"], 0)
        self.assertEqual(report["metrics"]["wer"]["status"], "NOT_RUN")

    def test_full_recording_streaming_mode_only(self):
        args = probe.inference_args("local.exe", "fixed.wav", "local.gguf",
                                    "streaming", fixture_name="full-recording")
        self.assertIn("--preset", args)
        self.assertNotIn("--offline", args)
        self.assertEqual(args[-1], probe.fixture_for("full-recording")["recording_id"])
        for profile in ("default", "short-turns"):
            with self.subTest(profile=profile), self.assertRaises(ValueError):
                probe.inference_args("local.exe", "fixed.wav", "local.gguf",
                    "full-attention", segmentation_profile=profile, fixture_name="full-recording")

    def _pack_for_output(self):
        pack, evidence = self.root / "pack", self.root / "evidence"
        (pack / "fixture").mkdir(parents=True)
        evidence.mkdir()
        (pack / probe.PCM_FILE).write_bytes(wav_bytes(30))
        (pack / probe.REFERENCE_FILE).write_bytes(
            rttm([("a", 0, 10000), ("b", 5000, 20000), ("c", 20000, 30000)]))
        return pack, evidence

    def test_admitted_output_reuses_pcm_der_schema_and_keeps_non_asr_scope(self):
        pack, evidence = self._pack_for_output()
        output = rttm([("speaker_7", 0, 10000), ("speaker_1", 5000, 20000),
                       ("speaker_3", 20000, 30000)])
        report = probe.admit_output(pack, evidence, output)
        self.assertEqual(report["schema"], "res07-score-v1")
        self.assertEqual(report["metrics"]["der"]["result"]["der"], 0)
        self.assertEqual(report["metrics"]["der"]["result"]["reference_overlap_ms"], 5000)
        diagnostic = report["metrics"]["der"]["result"]["diagnostics"]
        self.assertEqual(diagnostic["reference_strata"]["overlap"]["der"], 0)
        self.assertEqual(diagnostic["reference_strata"]["overlap"]["wall_ms"], 5000)
        self.assertEqual(diagnostic["per_reference_speaker"]["a"]["recall"], 1)
        self.assertEqual(report["metrics"]["wer"]["status"], "NOT_RUN")
        self.assertEqual(report["metrics"]["cue_timing"]["status"], "NOT_RUN")
        observation = json.loads((evidence / "hypothesis.observation.json").read_text())
        self.assertEqual(observation["origin"], "observed_output")
        self.assertEqual(observation["media_sha256"], probe._digest(pack / probe.PCM_FILE))
        self.assertEqual(observation["duration_ms"], 30000)
        self.assertIsNone(observation["text"])
        self.assertIsNone(observation["cues"])

    def test_malformed_native_output_never_yields_an_accepted_observation(self):
        cases = [b"", b"\n", b"x"*(probe.MAX_RTTM+1),
                 rttm([("speaker_1", 0, 30001)]),
                 rttm([("speaker_1", 0, 1000)], "different-recording"),
                 rttm([("speaker_1", 0, 1000)]).replace(b"0.000", b"0.0001", 1)]
        for number, data in enumerate(cases):
            with self.subTest(number=number):
                base = self.root / ("case" + str(number))
                base.mkdir()
                old_root, self.root = self.root, base
                try:
                    pack, evidence = self._pack_for_output()
                    with self.assertRaises(ValueError):
                        probe.admit_output(pack, evidence, data)
                    self.assertFalse((evidence / "hypothesis.observation.json").exists())
                    self.assertFalse((evidence / "score.json").exists())
                finally:
                    self.root = old_root

    def test_publish_never_replaces_existing_evidence(self):
        path = self.root / "report.json"
        path.write_bytes(b"existing")
        with self.assertRaises(FileExistsError):
            probe._json(path, {"replacement": True})
        self.assertEqual(path.read_bytes(), b"existing")

    def test_avx_preflight_fails_closed_before_native_execution(self):
        queried = []
        def available(feature):
            queried.append(feature)
            return feature != 40
        with self.assertRaises(ValueError):
            probe.require_avx_features(available)
        self.assertEqual(queried, [39, 40])
        self.assertEqual(probe.require_avx_features(lambda feature: True)["verified"],
                         "AVX_AND_AVX2_AVAILABLE")

    def test_firewall_rule_does_not_claim_isolation_with_disabled_profiles(self):
        exe = self.root / "nemo-speech.exe"
        row = dict(program=str(exe), rule_active=True, rule_profile="Any",
                   profiles_enabled={"Domain": True, "Private": True, "Public": True},
                   service_running=True, filters=dict(local_address=["Any"],
                       remote_address=["Any"], protocol="Any", local_port=["Any"],
                       remote_port=["Any"], interface_alias=["Any"], interface_type="Any"))
        self.assertTrue(probe.firewall_claim(row, exe))
        self.assertTrue(probe.firewall_claim(dict(row, profiles_enabled={
            "Public": True, "Domain": True, "Private": True}), exe))
        for delta in (dict(profiles_enabled={"Domain": True, "Private": False, "Public": True}),
                      dict(rule_active="True"), dict(service_running=False),
                      dict(program=str(self.root / "other.exe")),
                      dict(profiles_enabled=[True]), dict(extra=True),
                      dict(profiles_enabled=[True, True, True]),
                      dict(profiles_enabled={"Domain": True, "Private": True}),
                      dict(profiles_enabled={"Domain": True, "Private": True, "Public": 1}),
                      dict(profiles_enabled={"Domain": True, "Private": True, "Other": True}),
                      dict(profiles_enabled={"Domain": True, "Private": True, "Public": True, "Other": True}),
                      *[dict(rule_profile=value) for value in
                        ("Domain", "Private", "Public", "Domain, Private", "", None, 1, True)]):
            with self.subTest(delta=delta):
                self.assertFalse(probe.firewall_claim(dict(row, **delta), exe))
        legacy = dict(row, profiles_enabled=[True, True, True])
        del legacy["rule_profile"]
        self.assertFalse(probe.firewall_claim(legacy, exe))
        legacy = dict(row)
        del legacy["filters"]
        self.assertFalse(probe.firewall_claim(legacy, exe))
        for key, value in (
                ("local_address", ["127.0.0.1"]), ("remote_address", ["LocalSubnet"]),
                ("protocol", "TCP"), ("local_port", ["123"]), ("remote_port", ["443"]),
                ("interface_alias", ["Ethernet"]), ("interface_type", "Wireless"),
                ("remote_address", []), ("local_port", "Any"),
                ("interface_alias", ["Any", "Ethernet"]), ("remote_port", None),
                ("protocol", None), ("interface_type", 1)):
            with self.subTest(key=key, value=value):
                restricted = dict(row, filters=dict(row["filters"], **{key: value}))
                self.assertFalse(probe.firewall_claim(restricted, exe))

    def test_firewall_observer_requests_rule_scope_and_named_active_profiles(self):
        import json
        exe = self.root / "nemo-speech.exe"
        row = dict(program=str(exe), rule_active=True, rule_profile="Any",
                   profiles_enabled={"Domain": True, "Private": True, "Public": True},
                   service_running=True, filters=dict(local_address=["Any"],
                       remote_address=["Any"], protocol="Any", local_port=["Any"],
                       remote_port=["Any"], interface_alias=["Any"], interface_type="Any"))
        with mock.patch.dict(probe.os.environ, {"SystemRoot": str(self.root)}), \
                mock.patch.object(probe, "run_process", return_value=mock.Mock(
                    returncode=0, stdout=json.dumps(row).encode("utf-8"))) as runner:
            result = probe.observe_firewall("RES07-Native-" + "0" * 32, exe)
            self.assertTrue(result["enforced"])
            command = runner.call_args.args[0][-1]
            self.assertIn("rule_profile=[string]$r.Profile", command)
            self.assertIn("$enabled[$name]=($profile.Enabled -eq 'True')", command)
            self.assertIn("$enabled.ContainsKey($name)", command)
            self.assertIn("profiles_enabled=$enabled", command)
            for name in ("Get-NetFirewallAddressFilter", "Get-NetFirewallPortFilter",
                         "Get-NetFirewallInterfaceFilter", "Get-NetFirewallInterfaceTypeFilter"):
                self.assertIn(name, command)
            self.assertIn("$rules.Count -ne 1", command)
            self.assertIn("$kind.Count -ne 1", command)
            self.assertIn("ConvertTo-Json -Depth 5", command)
            row["filters"]["remote_port"] = ["443"]
            runner.return_value.stdout = json.dumps(row).encode("utf-8")
            self.assertFalse(probe.observe_firewall("RES07-Native-" + "0" * 32, exe)["enforced"])
            row["filters"]["remote_port"] = ["Any"]
            self.assertEqual(result["scope"], "ADMITTED_PRIMARY_EXECUTABLE_ONLY")
            row["rule_profile"] = "Private"
            runner.return_value.stdout = json.dumps(row).encode("utf-8")
            self.assertFalse(probe.observe_firewall("RES07-Native-" + "0" * 32, exe)["enforced"])

    def test_workflow_firewall_names_are_admitted_by_the_same_observer(self):
        import re
        workflow = (Path(__file__).resolve().parents[4] /
                    '.github/workflows/res07-native-diarization.yml').read_text('utf-8')
        prefixes = re.findall(r"\$rule = '([^']+)' \+ \[Guid\]::NewGuid\(\)\.ToString\('N'\)", workflow)
        self.assertEqual(len(prefixes), 2)
        with mock.patch.dict(probe.os.environ, {'SystemRoot': str(self.root)}), \
                mock.patch.object(probe, 'run_process', return_value=mock.Mock(returncode=1)) as runner:
            for index, prefix in enumerate(prefixes):
                name = prefix + format(index, '032x')
                result = probe.observe_firewall(name, self.root / 'nemo-speech.exe')
                self.assertEqual(result['reason'], 'RULE_OBSERVATION_FAILED')
                self.assertEqual(runner.call_args.kwargs['env']['RES07_RULE_NAME'], name)
            with self.assertRaisesRegex(ValueError, 'Invalid task-owned firewall'):
                probe.observe_firewall('foreign-' + '0' * 32, self.root / 'nemo-speech.exe')
            self.assertEqual(runner.call_count, 2)

    def test_workflow_retains_anchored_product_hash_and_single_artifact_step(self):
        workflow = (Path(__file__).resolve().parents[4] /
                    '.github/workflows/res07-native-diarization.yml').read_text('utf-8')
        self.assertIn("if ($prepared.product_manifest_sha256 -notmatch '^[0-9a-f]{64}$')", workflow)
        self.assertEqual(workflow.count('uses: actions/upload-artifact@'), 1)

    def test_unavailable_cpu_never_starts_native_and_is_retained_as_preflight_failure(self):
        work, evidence = self.root / "work", self.root / "evidence"
        work.mkdir()
        evidence.mkdir()
        with mock.patch.object(probe, "review_pack", return_value={}), \
                mock.patch.object(probe, "cpu_preflight", side_effect=ValueError("CPU unavailable")), \
                mock.patch.object(probe, "run_process") as runner:
            with self.assertRaisesRegex(ValueError, "CPU unavailable"):
                probe.qualify(work, evidence, "0"*64, "1"*40)
        runner.assert_not_called()
        report = json.loads((evidence / "report.json").read_text())
        self.assertEqual(report["phase"], "preflight")
        self.assertEqual(report["inference"], "NOT_RUN")
        self.assertIsNone(report["child_exit_code"])
        self.assertEqual(report["status"], "FAIL")

    def test_report_write_failure_does_not_replace_primary_admission_error(self):
        work, evidence = self.root / "work", self.root / "evidence"
        work.mkdir()
        evidence.mkdir()
        with mock.patch.object(probe, "review_pack", side_effect=ValueError("manifest rejected")), \
                mock.patch.object(probe, "_json", side_effect=OSError("disk full")):
            with self.assertRaisesRegex(ValueError, "manifest rejected"):
                probe.qualify(work, evidence, "0"*64, "1"*40)


    def _mocked_native_run(self, result, *, admission=None, persistence=None):
        work, evidence = self.root / "work", self.root / "evidence"
        work.mkdir()
        evidence.mkdir()
        patches = [
            mock.patch.object(probe, "review_pack", return_value={}),
            mock.patch.object(probe, "cpu_preflight", return_value={"verified": "TEST_DOUBLE"}),
            mock.patch.object(probe, "observe_firewall", return_value={"enforced": False}),
            mock.patch.object(probe, "run_process", return_value=result),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        if admission is not None:
            patch = mock.patch.object(probe, "admit_output", side_effect=admission)
            patch.start()
            self.addCleanup(patch.stop)
        if persistence is not None:
            patch = mock.patch.object(probe, "_json", side_effect=persistence)
            patch.start()
            self.addCleanup(patch.stop)
        return work, evidence

    def test_negative_native_exit_remains_observed_in_failed_report(self):
        from carr_library.audio.capture_process import ProcessResult
        work, evidence = self._mocked_native_run(ProcessResult(b"", b"bounded", .25, -9))
        with self.assertRaises(RuntimeError):
            probe.qualify(work, evidence, "0"*64, "1"*40)
        report = json.loads((evidence / "report.json").read_text())
        self.assertEqual(report["status"], "FAIL")
        self.assertEqual(report["phase"], "native_inference")
        self.assertEqual(report["child_exit_code"], -9)
        self.assertEqual(report["stderr_bytes"], 7)
        self.assertNotIn("stderr", report)
        self.assertEqual((evidence / "native-stderr.txt").read_bytes(), b"bounded")
        self.assertEqual(report["stderr_evidence"], "native-stderr.txt")

    def test_native_failure_survives_unavailable_stderr_evidence(self):
        from carr_library.audio.capture_process import ProcessResult
        work, evidence = self._mocked_native_run(ProcessResult(b"", b"bounded", .25, -9))
        publish = probe._publish
        def fail_diagnostic(path, data):
            if Path(path).name == "native-stderr.txt":
                raise OSError("diagnostic disk full")
            return publish(path, data)
        with mock.patch.object(probe, "_publish", side_effect=fail_diagnostic):
            with self.assertRaisesRegex(RuntimeError, "did not exit successfully"):
                probe.qualify(work, evidence, "0"*64, "1"*40)
        report = json.loads((evidence / "report.json").read_text())
        self.assertEqual(report["child_exit_code"], -9)
        self.assertEqual(report["error_type"], "RuntimeError")
        self.assertEqual(report["stderr_evidence"], "UNAVAILABLE")
        self.assertEqual(report["stderr_persistence_error"], "OSError")

    def test_zero_native_exit_cannot_hide_invalid_output(self):
        from carr_library.audio.capture_process import ProcessResult
        work, evidence = self._mocked_native_run(
            ProcessResult(b"invalid rows", b"", .25, 0), admission=ValueError("invalid native RTTM"))
        with self.assertRaisesRegex(ValueError, "invalid native RTTM"):
            probe.qualify(work, evidence, "0"*64, "1"*40)
        report = json.loads((evidence / "report.json").read_text())
        self.assertEqual(report["status"], "FAIL")
        self.assertEqual(report["phase"], "observation_admission")
        self.assertEqual(report["child_exit_code"], 0)
        self.assertEqual(report["quality"], "NOT_RUN")

    def test_successful_processing_still_fails_if_receipt_cannot_be_published(self):
        from carr_library.audio.capture_process import ProcessResult
        score = dict(media_sha256="2"*64, duration_ms=30000, reference_sha256="3"*64,
                     hypothesis_sha256="4"*64, metrics={})
        work, evidence = self._mocked_native_run(ProcessResult(b"fixture", b"", .25, 0),
            admission=lambda *a, fixture_name: score, persistence=OSError("report disk full"))
        with self.assertRaisesRegex(OSError, "report disk full"):
            probe.qualify(work, evidence, "0"*64, "1"*40)

    def test_native_inference_modes_are_explicit_and_mutually_exclusive(self):
        for mode, flags in (("streaming", ["--preset", "v3-offline"]),
                            ("full-attention", ["--offline"])):
            with self.subTest(mode=mode):
                args = probe.inference_args("local.exe", "fixed.wav", "local.gguf", mode)
                self.assertEqual(args, ["local.exe", "diarize", "fixed.wav", "--model",
                    "local.gguf", "--backend", "cpu", *flags, "--no-batching",
                    "--format", "rttm", "--recording-id", probe.RECORDING_ID])
        with self.assertRaises(ValueError):
            probe.inference_args("local.exe", "fixed.wav", "local.gguf", "unknown")

    def test_full_attention_mode_reaches_native_process_and_is_recorded(self):
        from carr_library.audio.capture_process import ProcessResult
        score = dict(media_sha256="2"*64, duration_ms=30000, reference_sha256="3"*64,
                     hypothesis_sha256="4"*64, metrics={})
        work, evidence = self._mocked_native_run(ProcessResult(b"fixture", b"", .25, 0),
            admission=lambda *a, fixture_name: score)
        result = probe.qualify(work, evidence, "0"*64, "1"*40,
                               inference_mode="full-attention")
        args = probe.run_process.call_args.args[0]
        self.assertIn("--offline", args)
        self.assertNotIn("--preset", args)
        self.assertEqual(result["inference_mode"], "full-attention")
        self.assertEqual(json.loads((evidence / "report.json").read_text())["inference_mode"],
                         "full-attention")

    def test_development_segmentation_profiles_do_not_change_inference_mode(self):
        for profile, flags in (("short-turns", ["--min-duration-on", "0.1"]),
                               ("lower-threshold", ["--onset", "0.5", "--offset", "0.5"])):
            with self.subTest(profile=profile):
                args = probe.inference_args("local.exe", "fixed.wav", "local.gguf", "full-attention",
                                            segmentation_profile=profile)
                self.assertEqual(args, ["local.exe", "diarize", "fixed.wav", "--model",
                    "local.gguf", "--backend", "cpu", "--offline", *flags, "--no-batching",
                    "--format", "rttm", "--recording-id", probe.RECORDING_ID])
        for mode, profile in (("streaming", "short-turns"), ("streaming", "lower-threshold"),
                              ("full-attention", "arbitrary"), ("full-attention", ["default"])):
            with self.subTest(mode=mode, profile=profile), self.assertRaises(ValueError):
                probe.inference_args("local.exe", "fixed.wav", "local.gguf", mode,
                                     segmentation_profile=profile)

    def test_development_segmentation_options_are_retained_with_actual_command(self):
        from carr_library.audio.capture_process import ProcessResult
        score = dict(media_sha256="2"*64, duration_ms=30000, reference_sha256="3"*64,
                     hypothesis_sha256="4"*64, metrics={})
        work, evidence = self._mocked_native_run(ProcessResult(b"fixture", b"", .25, 0),
            admission=lambda *a, fixture_name: score)
        result = probe.qualify(work, evidence, "0"*64, "1"*40,
                               inference_mode="full-attention", segmentation_profile="short-turns")
        self.assertIn("--min-duration-on", probe.run_process.call_args.args[0])
        self.assertEqual(result["segmentation_profile"], "short-turns")
        self.assertEqual(result["segmentation_options"], ["--min-duration-on", "0.1"])
        self.assertTrue(result["development_only"])
        self.assertEqual(result["quality_gate"], "NOT_DEFINED")
        retained = json.loads((evidence / "report.json").read_text())
        self.assertEqual(retained["segmentation_defaults"]["min_duration_on"], 0.511)
        self.assertEqual(retained["segmentation_options"], result["segmentation_options"])

    def test_incompatible_segmentation_profile_never_launches(self):
        work, evidence = self.root / "work", self.root / "evidence"
        work.mkdir()
        evidence.mkdir()
        with mock.patch.object(probe, "run_process") as runner:
            with self.assertRaisesRegex(ValueError, "segmentation profile"):
                probe.qualify(work, evidence, "0"*64, "1"*40, segmentation_profile="short-turns")
        runner.assert_not_called()
        report = json.loads((evidence / "report.json").read_text())
        self.assertEqual(report["phase"], "preflight")
        self.assertEqual(report["inference"], "NOT_RUN")

    def test_manifest_rejects_an_alternate_engine_even_with_callers_hash(self):
        work = self.root / "work"
        work.mkdir()
        manifest = dict(schema=probe.SCHEMA, source_commit="1"*40,
            runtime=probe.RUNTIME, model=dict(probe.MODEL, repository="unreviewed/model"),
            fixture=probe.FIXTURE, files={})
        probe._json(work / "pack-manifest.json", manifest)
        with self.assertRaises(ValueError):
            probe.review_pack(work, probe._digest(work / "pack-manifest.json"), "1"*40)



class SortformerDiagnosticTests(unittest.TestCase):
    def test_pinned_variant_keeps_default_profile_and_assets_separate(self):
        default, default_assets, _ = probe.model_profile("nemotron")
        alt, assets, attribution = probe.model_profile("sortformer-v2")
        self.assertEqual(default, probe.MODEL)
        self.assertEqual(default_assets, probe.ASSETS)
        self.assertEqual(alt["max_speakers"], 4)
        self.assertEqual(alt["license"], "CC-BY-4.0")
        self.assertEqual(alt["sha256"], "0679cfeb1ce356d0dea9470b31274f4bfc7eb927497d82005483770666da998a")
        self.assertIn(alt["revision"], next(row[1] for row in assets if row[0] == alt["file"]))
        self.assertNotIn(probe.MODEL_FILE, [row[0] for row in assets])
        self.assertNotIn("licenses/OpenMDW-1.1.txt", [row[0] for row in assets])
        self.assertIn("CC BY 4.0", attribution)
        self.assertNotIn("Nemotron", attribution)
        with self.assertRaises(ValueError):
            probe.model_profile("unreviewed")

    def test_variant_commands_use_v2_geometry_and_exact_four_speaker_fixture(self):
        for fixture in ("first-half", "full-recording"):
            args = probe.inference_args("local.exe", "fixed.wav", "local.gguf",
                                        "streaming", fixture_name=fixture,
                                        model_variant="sortformer-v2")
            self.assertEqual(args[args.index("--preset")+1], "offline")
            self.assertEqual(args[args.index("--recording-id")+1],
                             probe.fixture_for(fixture)["recording_id"])
        self.assertIn("--offline", probe.inference_args("local.exe", "fixed.wav", "local.gguf",
                       "full-attention", fixture_name="first-half", model_variant="sortformer-v2"))
        self.assertIn("v3-offline", probe.inference_args("local.exe", "fixed.wav", "local.gguf", "streaming"))
        with self.assertRaises(ValueError):
            probe.inference_args("local.exe", "fixed.wav", "local.gguf", "full-attention",
                                 segmentation_profile="short-turns", model_variant="sortformer-v2")


if __name__ == "__main__":
    unittest.main()
