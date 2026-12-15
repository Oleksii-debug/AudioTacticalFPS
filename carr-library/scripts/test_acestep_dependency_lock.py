"""Offline version-inventory regression tests for the qualification lock."""
import unittest
import acestep_dependency_lock as lock


class DependencyLock(unittest.TestCase):
    def rows(self, platform):
        return [dict(name=k.upper().replace("-", "_"), version=v) for k, v in lock.expected(platform).items()]

    def test_exact_profiles(self):
        for platform, size in (("linux", 57), ("windows", 58)):
            with self.subTest(platform=platform):
                self.assertEqual(lock.verify(platform, self.rows(platform)), size)

    def test_hf_xet_drift(self):
        rows = self.rows("linux")
        next(x for x in rows if x["name"] == "HF_XET")["version"] = "1.8.0"
        with self.assertRaisesRegex(ValueError, "hf-xet"):
            lock.verify("linux", rows)

    def test_wrong_platform(self):
        with self.assertRaisesRegex(ValueError, "missing"):
            lock.verify("windows", self.rows("linux"))

    def test_missing_extra_and_duplicate(self):
        rows = self.rows("linux")
        with self.assertRaisesRegex(ValueError, "missing"):
            lock.verify("linux", rows[:-1])
        with self.assertRaisesRegex(ValueError, "extra"):
            lock.verify("linux", rows + [dict(name="unknown-package", version="1")])
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            lock.verify("linux", rows + [dict(name="HF-XET", version="1.8.2")])

    def test_bad_inventory(self):
        for rows in ({}, [dict(name="invalid name", version="1")], [dict(name="name", version="")]):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                lock.verify("linux", rows)


if __name__ == "__main__":
    unittest.main()
