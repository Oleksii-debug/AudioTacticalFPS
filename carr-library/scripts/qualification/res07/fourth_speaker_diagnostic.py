"""Four serial public-only observations; no model/quality acceptance or tuning.

Acquire the existing pinned pack once, then use four separately verified copies
so outputs and receipts cannot be reused between the fixed baseline/variant.
The existing native runner, scoring and every per-invocation budget are reused.
"""
import argparse
import json
from pathlib import Path
import shutil
import sys

import native_diarization_probe as probe

SCHEMA = "res07-fourth-speaker-diagnostic/1"
CASES = (
    ("first-default", "first-half", "default"),
    ("first-variant", "first-half", "lower-short-turns"),
    ("second-default", "baseline", "default"),
    ("second-variant", "baseline", "lower-short-turns"),
)
MODE = "streaming"
PLAN = "comparison-plan.json"
GEOMETRY_COMPARISON = "model-card-geometry"
GEOMETRY_CASES = (
    ("first-default", "first-half", "default"),
    ("first-model-card", "first-half", "model-card-offline"),
    ("second-default", "baseline", "default"),
    ("second-model-card", "baseline", "model-card-offline"),
)
MODEL_CARD_SHA256 = "5fe88ca4020d2ee134f806a0a02c52c19855b73047bc2e6f25b9171e1abeebfd"


def _comparison(comparison):
    if comparison == "segmentation":
        return (SCHEMA, CASES, dict(onset=0.5, offset=0.5, min_duration_on=0.1),
                "Combined streaming segmentation change on two halves of one meeting")
    if comparison == GEOMETRY_COMPARISON:
        return ("res07-fourth-speaker-model-card-geometry/1", GEOMETRY_CASES,
                dict(geometry=probe.GEOMETRY_PROFILES["model-card-offline"],
                     baseline_geometry=probe.GEOMETRY_PROFILES["default"],
                     unit="80ms encoder frames", model_card_sha256=MODEL_CARD_SHA256,
                     model_card_revision=probe.MODEL_REVISION,
                     left_context_origin="PRESERVED_BASELINE_NOT_SPECIFIED_BY_MODEL_CARD"),
                "Model-card streaming geometry on both unchanged halves of one meeting")
    raise ValueError("Unknown fixed diagnostic comparison.")


def _options(comparison, profile):
    if comparison == GEOMETRY_COMPARISON:
        return probe.geometry_args(MODE, profile)
    return probe.segmentation_args(MODE, profile)


def prepare(work, evidence, source_commit, *, comparison="segmentation"):
    schema, cases, intervention, _ = _comparison(comparison)
    work, evidence = Path(work).absolute(), Path(evidence).absolute()
    probe._ordinary(work.parent, directory=True)
    probe._ordinary(evidence.parent, directory=True)
    if work == evidence or work in evidence.parents or evidence in work.parents:
        raise ValueError("Separate new diagnostic work and evidence roots are required.")
    work.mkdir(mode=0o700)
    evidence.mkdir(mode=0o700)
    try:
        seed = work / "seed"
        prepared = probe.prepare(seed, evidence / "preparation", source_commit,
                                 fixture_name="first-half")
        source = probe.review_pack(seed, prepared["manifest_sha256"], source_commit,
                                   fixture_name="first-half")
        if comparison == GEOMETRY_COMPARISON:
            probe._verify_asset(seed / "pack/licenses/model-card.md", sha256=MODEL_CARD_SHA256)
        plan = dict(schema=schema, source_commit=source_commit,
            seed_manifest_sha256=prepared["manifest_sha256"], mode=MODE,
            defaults=probe.SEGMENTATION_DEFAULTS,
            intervention=intervention,
            quality_gate="NOT_DEFINED", acceptance="NOT_CERTIFIED", cases=[])
        executables = []
        for name, fixture_name, profile in cases:
            target, retained = work / name, evidence / name
            target.mkdir(mode=0o700)
            retained.mkdir(mode=0o700)
            # Preserve a link as a link so the ordinary-file inventory rejects
            # it; never follow a link out of the verified private seed pack.
            shutil.copytree(seed / "pack", target / "pack", symlinks=True)
            pack = target / "pack"
            if probe.inventory(pack) != source["files"]:
                raise ValueError("The copied public pack differs from its verified seed.")
            if fixture_name != "first-half":
                probe.derive_fixture(pack, fixture_name=fixture_name)
                (pack / "licenses/ATTRIBUTION.txt").unlink()
                probe._publish(pack / "licenses/ATTRIBUTION.txt",
                               probe.attribution_for(fixture_name).encode("utf-8"))
            fixture = probe.fixture_for(fixture_name)
            manifest = dict(source, fixture=fixture, files=probe.inventory(pack))
            probe._json(target / "pack-manifest.json", manifest)
            manifest_sha = probe._digest(target / "pack-manifest.json", 1024**2)
            probe.review_pack(target, manifest_sha, source_commit, fixture_name=fixture_name)
            for entry in sorted(p for p in manifest["files"] if p.startswith("licenses/")):
                probe._publish(retained / Path(entry).name, (pack / entry).read_bytes())
            probe._publish(retained / "public-input.wav", (pack / fixture["pcm"]).read_bytes())
            probe._publish(retained / "reference.rttm", (pack / fixture["reference"]).read_bytes())
            probe._json(retained / "pack-manifest.json", manifest)
            plan["cases"].append(dict(name=name, fixture=fixture_name, profile=profile,
                manifest_sha256=manifest_sha,
                options=_options(comparison, profile)))
            executables.append(str(pack / probe.EXE))
        if probe.review_pack(seed, prepared["manifest_sha256"], source_commit,
                             fixture_name="first-half") != source:
            raise ValueError("The verified public seed changed during diagnostic preparation.")
        probe._json(work / PLAN, plan)
        probe._json(evidence / PLAN, plan)
        return dict(manifest_sha256=probe._digest(work / PLAN, 65536),
                    executable=executables[0], executables=executables)
    except BaseException as error:
        try:
            probe._json(evidence / "prepare-failure.json", dict(schema=schema,
                source_commit=source_commit, status="FAIL", inference="NOT_RUN",
                error_type=type(error).__name__, acceptance="NOT_CERTIFIED"))
        except Exception:
            pass
        raise


def _plan(work, manifest_sha256, source_commit, *, comparison="segmentation"):
    schema, cases, intervention, _ = _comparison(comparison)
    actual, raw = probe.read_bound(work / PLAN, 65536, lambda: False, retain=True)
    if actual != manifest_sha256:
        raise ValueError("The predeclared diagnostic plan changed.")
    plan = json.loads(raw, object_pairs_hook=probe._unique)
    if (type(plan) is not dict or set(plan) != {"schema", "source_commit", "seed_manifest_sha256",
            "mode", "defaults", "intervention", "quality_gate", "acceptance", "cases"}
            or plan.get("schema") != schema or plan.get("source_commit") != source_commit
            or plan.get("mode") != MODE or plan.get("defaults") != probe.SEGMENTATION_DEFAULTS
            or plan.get("intervention") != intervention
            or plan.get("quality_gate") != "NOT_DEFINED" or plan.get("acceptance") != "NOT_CERTIFIED"
            or type(plan.get("cases")) is not list or len(plan["cases"]) != len(cases)):
        raise ValueError("Require the fixed four-case public diagnostic plan.")
    for row, (name, fixture, profile) in zip(plan["cases"], cases):
        if (type(row) is not dict or set(row) != {"name", "fixture", "profile", "options", "manifest_sha256"}
                or (row.get("name"), row.get("fixture"), row.get("profile"), row.get("options")) != (
                name, fixture, profile, _options(comparison, profile))):
            raise ValueError("A diagnostic case differs from its predeclared arguments.")
    return plan


def qualify(work, evidence, manifest_sha256, source_commit, firewall_rules, *, comparison="segmentation"):
    schema, cases, _, scope = _comparison(comparison)
    work, evidence = Path(work).absolute(), Path(evidence).absolute()
    plan = _plan(work, manifest_sha256, source_commit, comparison=comparison)
    if (type(firewall_rules) not in (list, tuple) or len(firewall_rules) != len(cases)
            or any(type(rule) is not str or probe.re.fullmatch(r"RES07-Native-[0-9a-f]{32}", rule) is None
                   for rule in firewall_rules) or len(set(firewall_rules)) != len(cases)):
        raise ValueError("Require four distinct task-owned firewall rule names.")
    report = dict(schema=schema, source_commit=source_commit, manifest_sha256=manifest_sha256,
        status="FAIL", scope=scope,
        quality_gate="NOT_DEFINED", acceptance="NOT_CERTIFIED", cases=[
            dict(name=row["name"], fixture=row["fixture"], profile=row["profile"],
                 status="NOT_RUN", report=row["name"] + "/report.json") for row in plan["cases"]])
    try:
        for index, row in enumerate(plan["cases"]):
            outcome = report["cases"][index]
            outcome["status"] = "FAIL"
            try:
                observed = probe.qualify(work / row["name"], evidence / row["name"],
                    row["manifest_sha256"], source_commit, firewall_rules[index],
                    inference_mode=MODE,
                    segmentation_profile="default" if comparison == GEOMETRY_COMPARISON else row["profile"],
                    geometry_profile=row["profile"] if comparison == GEOMETRY_COMPARISON else "default",
                    fixture_name=row["fixture"])
                observation = json.loads((evidence / row["name"] /
                    "hypothesis.observation.json").read_text(encoding="utf-8"))
                intervals = observation["speakers"]
                outcome.update(status=observed["status"],
                    media_sha256=observed["media_sha256"],
                    hypothesis_sha256=observed["hypothesis_sha256"],
                    metrics=observed["metrics"], interval_count=len(intervals),
                    duration_ms_sorted=sorted(r["end_ms"] - r["start_ms"] for r in intervals))
            except Exception as error:
                # Preserve this case's original FAIL and still observe the other
                # fixed cases. Interrupt/termination does not launch more work.
                outcome.update(error_type=type(error).__name__, error=str(error)[:512])
                if isinstance(error, probe.AudioCleanupPending):
                    # The existing runner has already waited for quiescence. A
                    # deferred cleanup wrapper can retain the original interrupt
                    # through either its cause or the cleanup error's context.
                    pending, seen = [error], set()
                    while pending:
                        current = pending.pop()
                        if id(current) in seen:
                            continue
                        seen.add(id(current))
                        if isinstance(current, (KeyboardInterrupt, SystemExit)):
                            outcome["interrupted_by"] = type(current).__name__
                            raise current
                        pending.extend(e for e in (current.__cause__, current.__context__) if e is not None)
        if all(row["status"] == "PASS" for row in report["cases"]):
            report["status"] = "PASS"
    finally:
        primary_error = sys.exc_info()[0] is not None
        try:
            probe._json(evidence / "comparison.json", report)
        except Exception:
            if not primary_error:
                raise
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("prepare", "qualify"))
    parser.add_argument("--work-dir", type=Path, required=True)
    parser.add_argument("--evidence-dir", type=Path, required=True)
    parser.add_argument("--source-commit", required=True)
    parser.add_argument("--manifest-sha256")
    parser.add_argument("--firewall-rules", nargs=4)
    parser.add_argument("--comparison", choices=("segmentation", GEOMETRY_COMPARISON),
                        default="segmentation")
    args = parser.parse_args()
    if args.mode == "prepare":
        result = prepare(args.work_dir, args.evidence_dir, args.source_commit, comparison=args.comparison)
    else:
        if not args.manifest_sha256:
            parser.error("--manifest-sha256 is required for qualification")
        result = qualify(args.work_dir, args.evidence_dir, args.manifest_sha256,
                         args.source_commit, args.firewall_rules, comparison=args.comparison)
    print(json.dumps(result, ensure_ascii=True, allow_nan=False, sort_keys=True))
    return 0 if args.mode == "prepare" or result["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
