import io
from pathlib import Path
import tarfile
import tempfile
import unittest

import sherpa_diarization_probe as probe

class SherpaAdmission(unittest.TestCase):
    def test_predeclared_profiles(self):
        self.assertEqual(probe.PROFILES, {"baseline-1": "0.5", "cluster-1": "0.7",
            "cluster-2": "0.7", "baseline-2": "0.5"})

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
            "holdout-600": (600000, 660000), "holdout-660": (660000, 720000)})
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
