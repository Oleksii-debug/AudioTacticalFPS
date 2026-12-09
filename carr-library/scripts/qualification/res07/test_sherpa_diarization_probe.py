import io
from pathlib import Path
import tarfile
import tempfile
import unittest

import sherpa_diarization_probe as probe

class SherpaAdmission(unittest.TestCase):
    def test_predeclared_profiles(self):
        self.assertEqual(probe.PROFILES, {"baseline-1": "0.5", "baseline-2": "0.5"})

    def test_overlap_preserved(self):
        actual = probe.cli_to_rttm(b"Config\nStarted\n0.100 -- 1.500 speaker_00\n0.300 -- 0.900 speaker_01\n", "r", 2000)
        self.assertEqual(actual, b"SPEAKER r 1 0.100 1.400 <NA> <NA> speaker_00 <NA> <NA>\nSPEAKER r 1 0.300 0.600 <NA> <NA> speaker_01 <NA> <NA>\n")

    def test_reject_bad_outputs(self):
        for text in (b"", b"0.000 -- 1.000 speaker_00", b"Started\n",
                     b"Started\n0.000 -- 2.001 speaker_00",
                     b"Started\n1.000 -- 1.000 speaker_00",
                     b"Started\n0.400 -- 0.900 speaker_00\n0.300 -- 1.000 speaker_01",
                     b"Started\n0.000 -- 1.000 speaker_00 trailing",
                     b"Started\n0.000 -- 1.000 speaker_00\nStarted"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                probe.cli_to_rttm(text, "r", 2000)

    def test_safe_archive_and_rejection(self):
        for names, valid in ((["dir/a", "dir/b"], True),
                             (["../outside"], False),
                             (["dir/a", "DIR/b"], False),
                             (["a", "a/b"], False),
                             (["a", "a"], False)):
            with self.subTest(names=names), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                archive = root / "asset.tar.bz2"
                with tarfile.open(archive, "w:bz2") as out:
                    for name in names:
                        row = tarfile.TarInfo(name)
                        row.size = 3
                        out.addfile(row, io.BytesIO(b"abc"))
                if valid:
                    probe.extract_pinned_tar(archive, root / "out")
                    self.assertEqual((root / "out/dir/a").read_bytes(), b"abc")
                else:
                    with self.assertRaises(ValueError):
                        probe.extract_pinned_tar(archive, root / "out")

    def test_reject_links(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            archive = root / "asset.tar.bz2"
            with tarfile.open(archive, "w:bz2") as out:
                row = tarfile.TarInfo("link")
                row.type = tarfile.SYMTYPE
                row.linkname = "target"
                out.addfile(row)
            with self.assertRaises(ValueError):
                probe.extract_pinned_tar(archive, root / "out")


    def test_independent_windows_are_fixed_and_disjoint(self):
        self.assertEqual(probe.WINDOWS, {"short-four": (300000, 360000), "balanced-four": (540000, 600000),
            "holdout-600": (600000, 660000), "holdout-660": (660000, 720000),
            "holdout-720": (720000, 780000), "holdout-780": (780000, 840000)})
        for name in probe.FIXTURES:
            self.assertEqual(probe.fixture_for(name)["duration_ms"], 60000)
        windows = sorted(probe.WINDOWS.values())
        self.assertTrue(all(a[1] <= b[0] for a, b in zip(windows, windows[1:])))

    def test_clip_preserves_overlap_and_boundary_offsets(self):
        rows = [dict(speaker="A", start_ms=299000, end_ms=300010),
                dict(speaker="B", start_ms=300005, end_ms=301000),
                dict(speaker="C", start_ms=359000, end_ms=361000),
                dict(speaker="D", start_ms=360000, end_ms=361000)]
        self.assertEqual(probe.crop_rows(rows, 300000, 360000),
            [dict(speaker="A", start_ms=0, end_ms=10),
             dict(speaker="B", start_ms=5, end_ms=1000),
             dict(speaker="C", start_ms=59000, end_ms=60000)])


from embedding_identity import reconcile, solo_evidence


def row(s, a, b):
    return {"speaker": s, "start_ms": a, "end_ms": b}


class EmbeddingIdentity(unittest.TestCase):
    def test_merge_compatible_solo_voices_without_count_or_reference(self):
        rows = [row("A", 0, 2000), row("B", 3000, 5000), row("C", 5000, 5300)]
        result, receipt = reconcile(rows, 6000, lambda a, b: [1., 0.])
        self.assertEqual(receipt["mapping"], {"A": "A", "B": "A", "C": "C"})
        self.assertEqual(receipt["embedding_calls"], 2)
        self.assertEqual([(r["start_ms"], r["end_ms"]) for r in result],
                         [(0, 2000), (3000, 5000), (5000, 5300)])

    def test_overlap_is_cannot_link_even_with_identical_vectors(self):
        rows = [row("A", 0, 4000), row("B", 3000, 6000)]
        _, receipt = reconcile(rows, 6000, lambda a, b: [1., 0.])
        self.assertEqual(receipt["mapping"], {"A": "A", "B": "B"})
        self.assertEqual(receipt["forbidden_pairs"], [("A", "B")])

    def test_complete_link_prevents_transitive_bridge(self):
        rows = [row("A", 0, 2000), row("B", 2000, 4000), row("C", 4000, 6000)]
        values = {0: [1., 0.], 2000: [.8, .6], 4000: [.28, .96]}
        _, receipt = reconcile(rows, 6000, lambda a, b: values[a])
        self.assertEqual(len(set(receipt["mapping"].values())), 2)
        self.assertNotEqual(receipt["mapping"]["A"], receipt["mapping"]["C"])

    def test_all_samples_need_positive_evidence(self):
        rows = [row("A", 0, 2000), row("A", 3000, 5000), row("B", 5000, 7000)]
        values = {0: [1., 0.], 3000: [0., 1.], 5000: [1., 0.]}
        _, receipt = reconcile(rows, 7000, lambda a, b: values[a])
        self.assertEqual(receipt["merges"], [])

    def test_solo_window_excludes_overlap_and_bounds_duration(self):
        rows = [row("A", 0, 10000), row("B", 5000, 7000)]
        windows, forbidden = solo_evidence(rows, 10000)
        self.assertEqual(windows, {"A": [(0, 4000), (7000, 10000)], "B": []})
        self.assertEqual(forbidden, {("A", "B")})

    def test_bad_vectors_rejected(self):
        rows = [row("A", 0, 2000), row("B", 2000, 4000)]
        for vector in ([], [0., 0.], [float("nan")]):
            with self.subTest(vector=vector), self.assertRaises(ValueError):
                reconcile(rows, 4000, lambda a, b: vector)

    def test_dimensions_must_match(self):
        rows = [row("A", 0, 2000), row("B", 2000, 4000)]
        with self.assertRaises(ValueError):
            reconcile(rows, 4000, lambda a, b: [1.] if a == 0 else [1., 0.])

    def test_no_solo_evidence_never_calls_model_or_merges(self):
        rows = [row("A", 0, 500), row("B", 500, 1000)]
        def forbidden(a, b):
            self.fail("No extraction expected")
        _, receipt = reconcile(rows, 1000, forbidden)
        self.assertEqual(receipt["embedding_calls"], 0)
        self.assertEqual(receipt["mapping"], {"A": "A", "B": "B"})


class CoherentIdentity(unittest.TestCase):
    def make_rows(self, groups):
        rows, values = [], {}
        start = 0
        for label, vectors in groups.items():
            for vector in vectors:
                rows.append(row(label, start, start+1500))
                values[start] = vector
                start += 2000
        return rows, values, start

    def test_two_independent_coherent_windows_recover_outliers(self):
        rows, values, duration = self.make_rows({
            "A": [[1., 0., 0.], [1., 0., 0.], [0., 1., 0.]],
            "B": [[1., 0., 0.], [1., 0., 0.], [0., 0., 1.]]})
        result, receipt = reconcile(rows, duration, lambda a,b: values[a])
        self.assertEqual(receipt["mapping"], {"A": "A", "B": "A"})
        self.assertEqual(receipt["merges"][0]["basis"], "coherent-reciprocal")
        self.assertEqual(receipt["embedding_calls"], 6)
        self.assertEqual([(r["start_ms"], r["end_ms"]) for r in result],
                         [(r["start_ms"], r["end_ms"]) for r in rows])

    def test_single_window_cannot_gain_new_robust_edge(self):
        rows, values, duration = self.make_rows({
            "A": [[1., 0.], [1., 0.], [0., 1.]], "B": [[1., 0.]]})
        _, receipt = reconcile(rows, duration, lambda a,b: values[a])
        self.assertEqual(receipt["merges"], [])

    def test_crossed_mixed_labels_need_internal_coherence(self):
        rows, values, duration = self.make_rows({
            "A": [[1., 0.], [0., 1.]], "B": [[1., 0.], [0., 1.]]})
        _, receipt = reconcile(rows, duration, lambda a,b: values[a])
        self.assertEqual(receipt["merges"], [])

    def test_ambiguous_equal_robust_candidates_are_not_merged(self):
        rows, values, duration = self.make_rows({
            "A": [[1., 0., 0., 0.], [1., 0., 0., 0.], [0., 1., 0., 0.]],
            "B": [[1., 0., 0., 0.], [1., 0., 0., 0.], [0., 0., 1., 0.]],
            "C": [[1., 0., 0., 0.], [1., 0., 0., 0.], [0., 0., 0., 1.]]})
        _, receipt = reconcile(rows, duration, lambda a,b: values[a])
        self.assertEqual(receipt["merges"], [])
        self.assertEqual(len(receipt["coherent_pair_support"]), 3)
        self.assertTrue(all(not r["reciprocal"] for r in receipt["coherent_pair_support"]))

    def test_new_coherent_edge_cannot_merge_simultaneous_labels(self):
        rows = [row("A", 0, 1500), row("A", 2000, 3500), row("B", 4000, 5500),
                row("B", 6000, 7500), row("A", 8000, 9000), row("B", 8000, 9000)]
        _, receipt = reconcile(rows, 10000, lambda a,b: [1., 0.])
        self.assertEqual(receipt["merges"], [])
        self.assertEqual(receipt["forbidden_pairs"], [("A", "B")])
