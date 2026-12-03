"""Inert standard-library contracts for original binary diagnostics only."""
from pathlib import Path
import hashlib
import importlib.util
import struct
import unittest

PATH = Path(__file__).resolve().parents[2] / "scripts/collect_original_omnivoice_configure.py"
SPEC = importlib.util.spec_from_file_location("original_binary_diagnostics", PATH)
M = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(M)


class OriginalBinaryDiagnostics(unittest.TestCase):
    def test_raw_equality_and_eof_remain_exact(self):
        left, right = b"a\x00same\x00", b"b\x00same\x00tail"
        row = M.binary_differences(left, right)
        self.assertFalse(row["equal"])
        self.assertEqual(5, row["differing_byte_positions"])
        self.assertEqual([(0, 1), (7, 11)], [(item["offset"], item["end"]) for item in row["ranges"]])
        self.assertEqual(hashlib.sha256(left).hexdigest(), row["a_sha256"])
        self.assertEqual(hashlib.sha256(right).hexdigest(), row["b_sha256"])
        self.assertEqual(0, row["ranges"][1]["a_bytes"])
        same = M.binary_differences(left, left)
        self.assertTrue(same["equal"])
        self.assertEqual(0, same["range_count"])
        self.assertEqual([], same["ranges"])

    def test_report_bound_never_discards_actual_difference_count(self):
        row = M.binary_differences(b"\x00\x00" * 100, b"\x01\x00" * 100)
        self.assertEqual(100, row["differing_byte_positions"])
        self.assertEqual(100, row["range_count"])
        self.assertEqual(M.MAX_RANGES, len(row["ranges"]))
        self.assertEqual(100 - M.MAX_RANGES, row["omitted_ranges"])
        self.assertFalse(row["equal"])

    def test_ascii_and_utf16_paths_are_observed_with_literal_identity(self):
        a = b"D:\\work\\build-a\\library.pdb"
        b = "D:\\work\\build-b\\library.pdb".encode("utf-16-le")
        raw = a + b"\0\0\0" + b + b"\0\0"
        row = M.path_strings(raw)
        ascii_row = next(item for item in row["reported"] if item["encoding"] == "ascii")
        wide_row = next(item for item in row["reported"] if item["encoding"] == "utf-16-le")
        self.assertEqual(a.decode("ascii"), ascii_row["text"])
        self.assertEqual(hashlib.sha256(a).hexdigest(), ascii_row["sha256"])
        self.assertEqual(b.decode("utf-16-le"), wide_row["text"])
        self.assertEqual(len(a) + 3, wide_row["offset"])
        many = M.path_strings((b"D:\\build-a\\x.pdb\0") * (M.MAX_PATH_STRINGS + 3))
        self.assertEqual(M.MAX_PATH_STRINGS + 3, many["matches"])
        self.assertEqual(M.MAX_PATH_STRINGS, len(many["reported"]))
        self.assertEqual(3, many["omitted"])

    def test_pe_debug_regions_and_pointer_bounds(self):
        raw = bytearray(2048)
        pe, optional, section = 128, 152, 392
        raw[:2] = b"MZ"
        raw[pe:pe + 4] = b"PE\0\0"
        struct.pack_into("<HHIIIHH", raw, pe + 4, 0x8664, 1, 9, 0, 0, 240, 0x2000)
        struct.pack_into("<H", raw, optional, 0x20b)
        struct.pack_into("<HH", raw, optional + 68, 3, 0x160)
        struct.pack_into("<I", raw, optional + 108, 16)
        struct.pack_into("<I", raw, 0x3c, pe)
        struct.pack_into("<H", raw, pe + 6, 1)
        struct.pack_into("<H", raw, pe + 20, 240)
        struct.pack_into("<I", raw, optional + 60, 512)
        raw[section:section + 8] = b".rdata\0\0"
        struct.pack_into("<IIII", raw, section + 8, 1536, 0x1000, 1536, 512)
        struct.pack_into("<II", raw, optional + 112 + 6 * 8, 0x1020, 28)
        payload = b"RSDS" + bytes(range(16)) + struct.pack("<I", 1) + b"D:\\build-a\\observed.pdb\0"
        raw[768:768 + len(payload)] = payload
        struct.pack_into("<IIHHIIII", raw, 544, 0, 17, 0, 0, 2, len(payload), 0x1100, 768)
        parser, _ = M.load_pe_parser()
        observed = M.pe_regions(bytes(raw), parser.inspect_bytes(bytes(raw)))
        self.assertEqual(".rdata", observed["sections"][0]["name"])
        self.assertEqual(hashlib.sha256(bytes(raw[512:])).hexdigest(), observed["sections"][0]["sha256"])
        self.assertEqual(9, observed["timestamp"]["value"])
        self.assertEqual("D:\\build-a\\observed.pdb", observed["debug"][0]["codeview"]["path_utf8"])
        self.assertEqual(17, observed["debug"][0]["timestamp"])
        struct.pack_into("<I", raw, 544 + 24, len(raw) + 1)
        with self.assertRaisesRegex(ValueError, "debug payload"):
            M.pe_regions(bytes(raw), {"timestamp": 9})


if __name__ == "__main__":
    unittest.main(verbosity=2)
