"""Run only the exact two-script compile and real pre-GUI NVDA fixture."""
import argparse
import ast
import contextlib
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import platform
import subprocess
import sys
import tempfile
import time
import traceback

parser = argparse.ArgumentParser()
parser.add_argument("--checkout", required=True, type=Path)
parser.add_argument("--output", required=True, type=Path)
args = parser.parse_args()
checkout = args.checkout.resolve(strict=True)
args.output.mkdir(parents=True, exist_ok=True)
report = dict(schema="resonance-nvda-fixture/1", status="FAIL",
              started_utc=datetime.now(timezone.utc).isoformat(),
              platform=platform.platform(), python=sys.version,
              native_catalog_no_selection="NOT_RUN", actual_nvda="NOT_RUN",
              windows="NOT_RUN", compiled_scripts={})
started = time.monotonic()
with (args.output / "run.txt").open("x", encoding="utf-8") as log:
    with contextlib.redirect_stdout(log), contextlib.redirect_stderr(log):
        try:
            def git(*words):
                return subprocess.check_output(["git", "-C", str(checkout), *words], text=True).strip()

            report["source_commit"] = git("rev-parse", "HEAD")
            assert report["source_commit"] == "a78ce815b687c8fbf1bcdf6c3749dcfe26be78d7"
            report["production_tree"] = git("rev-parse", "HEAD:carr-library/src")
            assert report["production_tree"] == "9b898b73280071fc8e550949b54edf6d9c06894b"
            assert not git("status", "--porcelain")
            expected = {
                "windows_nvda_smoke.py": "fc9040e0f1645af70247e97e7ec77b70685fbde3",
                "windows_installed_desktop_smoke.py": "4bf24aed5fc66dc9229cd06abf697a0f637b65e4",
            }
            for name, blob in expected.items():
                path = checkout / "carr-library/scripts" / name
                raw = path.read_bytes()
                assert hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest() == blob
                compile(raw, str(path), "exec")
                report["compiled_scripts"][name] = dict(git_blob=blob, sha256=hashlib.sha256(raw).hexdigest())
                print("COMPILE PASS", name, blob)
            from carr_library.application import LibraryApp
            import carr_library.application as application
            assert Path(application.__file__).resolve() == checkout / "carr-library/src/carr_library/application.py"
            harness = checkout / "carr-library/scripts/windows_nvda_smoke.py"
            parsed = ast.parse(harness.read_bytes())
            scenario = next(node for node in parsed.body if isinstance(node, ast.FunctionDef) and node.name == "run_scenario")
            fixture = next(node for node in scenario.body if isinstance(node, ast.Try) and node.body
                           and isinstance(node.body[0], ast.Assign)
                           and any(isinstance(target, ast.Name) and target.id == "library" for target in node.body[0].targets))
            stop = next(index for index, node in enumerate(fixture.body) if isinstance(node, ast.Assign)
                        and any(isinstance(target, ast.Name) and target.id == "frame" for target in node.targets))
            selected = ast.Module(body=fixture.body[:stop], type_ignores=[])
            with tempfile.TemporaryDirectory(prefix="resonance-e28-nvda-fixture-") as temporary:
                namespace = {"LibraryApp": LibraryApp, "private": Path(temporary)}
                exec(compile(selected, str(harness), "exec"), namespace)
                rows = namespace["ordered"]
                report["imports"] = {key: namespace[key] for key in ("added", "other")}
                report["chooser_order"] = [dict(edition_id=row.edition_id, title=row.title) for row in rows]
                print("REAL FIXTURE PASS", json.dumps(report["chooser_order"], ensure_ascii=False))
                hits = namespace["library"].search(namespace["workspace"], "Resonance fixture", mode="phrase", limit=10)
                assert len(hits) == 1 and hits[0].edition_id == namespace["primary_id"]
                report["phrase_hits"] = [dict(edition_id=hit.edition_id, title=hit.title, quote=hit.quote, verified=hit.verified) for hit in hits]
                assert hits[0].verified is True
                print("DECOY EXCLUSION PASS", json.dumps(report["phrase_hits"], ensure_ascii=False))
            assert not git("status", "--porcelain")
            report["status"] = "PASS"
        except BaseException:
            report["error"] = traceback.format_exc()
            traceback.print_exc()
report["duration_seconds"] = time.monotonic() - started
report["finished_utc"] = datetime.now(timezone.utc).isoformat()
with (args.output / "result.json").open("x", encoding="utf-8") as result:
    json.dump(report, result, ensure_ascii=False, indent=2)
    result.write("\n")
print(json.dumps(report, ensure_ascii=False))
raise SystemExit(0 if report["status"] == "PASS" else 1)
