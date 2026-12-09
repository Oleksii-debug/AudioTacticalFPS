"""CI-only A/B launcher; never modifies production files or publishes voices."""
import hashlib
import json
import os
from pathlib import Path
import runpy
import sys
import time
import unittest

ARMS = {"auto": None, "uk-2.8s": 2.8}
NEEDLE = "model.synthesize('sample', language, text, steps=(16 if optimized else 8))"
REPLACEMENT = "model.synthesize('sample', language, text, steps=(16 if optimized else 8), duration=(2.8 if optimized and language == 'uk' and len(text) <= 40 else None))"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def build_worker(source, arm):
    require(arm in ARMS, "Unknown duration arm.")
    require(source.count(NEEDLE) == 1, "Expected exact production synthesis boundary once.")
    require(REPLACEMENT not in source, "Worker already patched.")
    result = source if ARMS[arm] is None else source.replace(NEEDLE, REPLACEMENT)
    compile(result, "<res01-duration-worker>", "exec")
    return result


def target_duration(arm, language, text):
    require(arm in ARMS and language in ("en", "uk"), "Unexpected arm or language.")
    require(type(text) is str and 0 < len(text) <= 40, "Expected short control text.")
    return ARMS[arm] if language == "uk" else None


def validate_calls(rows, arm):
    require(len(rows) == 3 and [r["language"] for r in rows] == ["en", "uk", "uk"], "Unexpected synthesis sequence.")
    require(all(r["status"] == "PASS" and 0 <= r["elapsed_seconds"] <= 610 for r in rows), "A synthesis call failed or exceeded its budget.")
    require([r["target_duration_seconds"] for r in rows] == [None, ARMS[arm], ARMS[arm]], "Wrong target duration.")
    require(len({r["text_sha256"] for r in rows}) == 3, "Expected three distinct text inputs.")


def launch(args):
    # Import the actual existing adapter in a fresh child interpreter.
    from carr_library.audio import kx47_omnivoice as omni
    arm = os.environ["RES01_DURATION_ARM"]
    evidence = Path(os.environ["RUNNER_TEMP"]) / "res01-public-gguf" / "evidence"
    record = json.loads((evidence / "worker-variant.json").read_text(encoding="utf-8"))
    original, original_run = omni._WORKER, omni._run
    worker = build_worker(original, arm)
    require(record["arm"] == arm and record["worker_sha256"] == digest(original)
            and record["executed_worker_sha256"] == digest(worker), "Parent/child worker mismatch.")
    rows = []
    def observed_run(argv, *pos, **kw):
        require(len(argv) == 13 and argv[1:4] == ['-I', '-B', '-c'] and argv[4] == worker
                and argv[9] == 'CPU' and kw.get('timeout') == 600, "Unexpected native invocation.")
        language = argv[10]
        text = kw['data'].decode('utf-8')
        duration = target_duration(arm, language, text)
        start = time.monotonic()
        status = 'FAIL'
        try:
            value = original_run(argv, *pos, **kw)
            status = 'PASS'
            return value
        finally:
            rows.append({'index': len(rows), 'language': language, 'text_sha256': digest(text),
                         'target_duration_seconds': duration, 'status': status,
                         'elapsed_seconds': round(time.monotonic() - start, 3)})
    old_argv = sys.argv
    status = 'FAIL'
    try:
        omni._WORKER, omni._run = worker, observed_run
        sys.argv = args
        runpy.run_path(args[0], run_name='__main__')
        validate_calls(rows, arm)
        status = 'PASS'
    finally:
        sys.argv = old_argv
        omni._WORKER, omni._run = original, original_run
        path = evidence / 'duration-calls.json'
        path.write_text(json.dumps({'status': status, 'source_sha': record['source_sha'],
                         'candidate_sha': record['candidate_sha'], 'arm': arm,
                         'executed_worker_sha256': digest(worker), 'calls': rows}, indent=2), encoding='utf-8')


class Contract(unittest.TestCase):
    def test_auto_exact(self):
        self.assertEqual(build_worker(NEEDLE, 'auto'), NEEDLE)
    def test_variant_exact(self):
        self.assertEqual(build_worker(NEEDLE, 'uk-2.8s'), REPLACEMENT)
    def test_bad_arm(self):
        with self.assertRaises(ValueError): build_worker(NEEDLE, 'other')
    def test_missing_needle(self):
        with self.assertRaises(ValueError): build_worker('pass', 'auto')
    def test_duplicate_needle(self):
        with self.assertRaises(ValueError): build_worker(NEEDLE+'\n'+NEEDLE, 'uk-2.8s')
    def test_already_patched(self):
        with self.assertRaises(ValueError): build_worker(NEEDLE+'\n'+REPLACEMENT, 'auto')
    def test_english_control(self):
        self.assertIsNone(target_duration('uk-2.8s', 'en', 'It is quiet.'))
    def test_uk_duration(self):
        self.assertEqual(target_duration('uk-2.8s', 'uk', 'Сьогодні тихий ранок.'), 2.8)
    def test_auto_duration(self):
        self.assertIsNone(target_duration('auto', 'uk', 'Сьогодні тихий ранок.'))
    def test_long_text(self):
        with self.assertRaises(ValueError): target_duration('uk-2.8s', 'uk', 'а'*41)
    def test_empty_text(self):
        with self.assertRaises(ValueError): target_duration('uk-2.8s', 'uk', '')
    def test_bad_language(self):
        with self.assertRaises(ValueError): target_duration('uk-2.8s', 'pl', 'tekst')
    def test_calls(self):
        rows = [dict(language=l,status='PASS',elapsed_seconds=2,target_duration_seconds=d,text_sha256=str(i)) for i,(l,d) in enumerate([('en',None),('uk',2.8),('uk',2.8)])]
        validate_calls(rows,'uk-2.8s')
        for changes in [{'language':'en'},{'status':'FAIL'},{'elapsed_seconds':611},{'target_duration_seconds':None},{'text_sha256':'0'}]:
            with self.subTest(changes=changes), self.assertRaises(ValueError): validate_calls([rows[0], dict(rows[1],**changes), rows[2]],'uk-2.8s')
        with self.assertRaises(ValueError): validate_calls(rows[:2],'uk-2.8s')


if __name__ == '__main__':
    if sys.argv[1:] == ['--self-test']:
        unittest.main(argv=[sys.argv[0]], verbosity=2)
    else:
        require(len(sys.argv) > 2 and sys.argv[1] == 'scripts/res01_omnivoice_acceptance.py', 'Expected existing acceptance script.')
        launch(sys.argv[1:])
