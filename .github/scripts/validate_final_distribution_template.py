"""Parse the reviewed publication template as inert data; never run its bodies."""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

import yaml

TEMPLATE_BLOB = "7b96d209960075ba355c3e45aa0f594c94a18eb0"
TEMPLATE_PATH = ".github/inputs/final-product-distribution-template.yml"
CHECKOUT = "actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1"
SETUP = "actions/setup-python@6d4fd22b20465ccc0f7354476588e8df7c9ca0e0"
UPLOAD = "actions/upload-artifact@cf430e030ddbb5b0abf93d22962f4752f3646cd9"
DOWNLOAD = "actions/download-artifact@d3f86a106a0bac45b974a628896c90dbdf5c8093"
UNBOUND = {
    ".github/inputs/final-product-distribution.json": "__UNBOUND_FINAL_PLAN_BLOB__",
    ".github/inputs/final-product-start-uk.txt": "__UNBOUND_FINAL_UK_GUIDE_BLOB__",
    ".github/inputs/final-product-release-body.md": "__UNBOUND_FINAL_RELEASE_BODY_BLOB__",
}


def require(value, message):
    if not value:
        raise ValueError(message)


class ActionsLoader(yaml.SafeLoader):
    """Safe YAML constructors with YAML 1.2 booleans and no duplicate/merge keys."""

    yaml_implicit_resolvers = {
        key: [(tag, pattern) for tag, pattern in values
              if tag != "tag:yaml.org,2002:bool"]
        for key, values in yaml.SafeLoader.yaml_implicit_resolvers.items()
    }

    def construct_mapping(self, node, deep=False):
        require(isinstance(node, yaml.MappingNode), "A mapping node is required.")
        result = {}
        for key_node, value_node in node.value:
            require(key_node.tag != "tag:yaml.org,2002:merge", "Merge keys are not used.")
            key = self.construct_object(key_node, deep=deep)
            require(key not in result, "Duplicate YAML mapping key.")
            result[key] = self.construct_object(value_node, deep=deep)
        return result


ActionsLoader.add_implicit_resolver(
    "tag:yaml.org,2002:bool", re.compile(r"^(?:true|True|TRUE|false|False|FALSE)$"),
    list("tTfF"))


def python_bodies(body):
    """Extract only literal Python stdin heredocs; never execute extracted code."""
    lines = body.splitlines(keepends=True)
    selected = []
    index = 0
    while index < len(lines):
        line = lines[index].rstrip("\r\n")
        match = re.fullmatch(r"python -I -B -X utf8 - <<'([A-Z][A-Z0-9_]*)'(.*)", line)
        if match:
            delimiter = match.group(1)
            start = index + 1
            index = start
            while index < len(lines) and lines[index].rstrip("\r\n") != delimiter:
                index += 1
            require(index < len(lines), "Unterminated Python heredoc.")
            selected.append("".join(lines[start:index]))
        else:
            require("<<" not in line, "Unrecognized shell heredoc.")
        index += 1
    return selected


def expression(source):
    return ast.dump(ast.parse(source, mode="eval").body, include_attributes=False)


def predicate_present(body, expected, message=None):
    parsed = ast.parse(body)
    wanted = expression(expected)
    return any(
        isinstance(node, ast.Assert)
        and ast.dump(node.test, include_attributes=False) == wanted
        and (message is None or
             isinstance(node.msg, ast.Constant) and node.msg.value == message)
        for node in parsed.body)


def inspect_template(path, report):
    require(sys.platform == "win32" and sys.version_info[:3] == (3, 11, 9),
            "Use the original Windows 3.11.9 control host.")
    require(sys.flags.isolated and sys.dont_write_bytecode, "Use isolated no-bytecode Python.")
    require(yaml.__version__ == "6.0.2", "The parser version must be exact.")
    require(not os.environ.get("GH_TOKEN") and not os.environ.get("GITHUB_TOKEN"),
            "No API token belongs in this syntax-only process.")
    require(path.as_posix().endswith("/" + TEMPLATE_PATH)
            and ".github/workflows/" not in path.as_posix(),
            "The template must remain data outside the workflows directory.")
    raw = path.read_bytes()
    require(0 < len(raw) <= 128 * 1024, "The fixed template is bounded.")
    actual_blob = hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()
    require(actual_blob == TEMPLATE_BLOB, "Only the reviewed original template is admitted.")
    report["template"] = {"blob": actual_blob, "bytes": len(raw),
                          "sha256": hashlib.sha256(raw).hexdigest()}
    text = raw.decode("utf-8", "strict")
    events = list(yaml.parse(text, Loader=ActionsLoader))
    aliases = [event.anchor for event in events if isinstance(event, yaml.AliasEvent)]
    anchors = [event.anchor for event in events
               if not isinstance(event, yaml.AliasEvent) and getattr(event, "anchor", None)]
    require(len(anchors) == len(set(anchors)) == 9 and sorted(aliases) == sorted(anchors),
            "All nine ordinary cross-job aliases must resolve exactly once.")
    document = yaml.load(text, Loader=ActionsLoader)
    require(document["permissions"] == {} and set(document["jobs"]) == {"stage", "publish"},
            "The template has exactly the two reviewed jobs.")
    require(set(document["on"]) == {"push", "workflow_dispatch"}, "The original triggers changed.")
    stage, publish = document["jobs"]["stage"], document["jobs"]["publish"]
    require(stage["permissions"] == {"contents": "read", "actions": "read"},
            "Stage permissions must remain read-only.")
    require(publish["permissions"] == {"contents": "write", "actions": "read"}
            and publish["needs"] == "stage", "Publication requires the completed stage.")
    require(stage["timeout-minutes"] == 75 and publish["timeout-minutes"] == 90,
            "The two original fail-only time budgets changed.")
    pins = json.loads(document["env"]["DISTRIBUTION_SOURCE_PINS"])
    require(len(pins) == 17, "The complete seventeen-file pin declaration is required.")
    require({name: value for name, value in pins.items() if not re.fullmatch("[0-9a-f]{40}", value)}
            == UNBOUND, "Exactly the three intentionally unbound declaration pins must remain.")
    require(not (len(pins) == 17 and all(re.fullmatch("[0-9a-f]{40}", value) for value in pins.values())),
            "The actual template must fail its unchanged pin predicate.")
    left, right = stage["steps"], publish["steps"]
    require(len(left) == len(right) == 12, "The original step populations changed.")
    for first, second in ((0, 0), (1, 1), (2, 2), (3, 3), (4, 4), (5, 5),
                          (7, 9), (10, 10), (11, 11)):
        require(left[first] is right[second], "The same original alias object was not preserved.")
    pin_predicate = "len(pins) == 17 and all(re.fullmatch('[0-9a-f]{40}', value) for value in pins.values())"
    for steps in (left, right):
        source = next(step for step in steps if step.get("id") == "source")
        bodies = python_bodies(source["run"])
        require(len(bodies) == 1 and predicate_present(
            bodies[0], pin_predicate, "UNBOUND final declaration pins"),
            "The actual pre-execution fail-closed pin assertion changed.")
    assets = next(step for step in left if step.get("id") == "assets_verified")
    require(predicate_present(python_bodies(assets["run"])[0],
                              "type(rows) is dict and len(rows) == 19"),
            "The actual transfer must require all nineteen assets.")
    upload = next(step for step in left if step.get("id") == "assets")
    require(upload["uses"] == UPLOAD and upload["with"]["compression-level"] == 0
            and upload["with"]["path"] == "$" + "{{ env.DISTRIBUTION_WORK }}/assets",
            "Only the admitted nineteen-file directory may be transferred.")
    download = next(step for step in right if step.get("uses") == DOWNLOAD)
    require(download["with"]["artifact-ids"] == "$" + "{{ needs.stage.outputs.artifact_id }}"
            and download["with"]["merge-multiple"] is True
            and download["with"]["path"] == "$" + "{{ env.DISTRIBUTION_WORK }}/assets",
            "The publication job must consume only that exact stage artifact ID.")
    require(stage["outputs"] == {
        "artifact_id": "$" + "{{ steps.assets.outputs['artifact-id'] }}",
        "artifact_digest": "$" + "{{ steps.assets.outputs['artifact-digest'] }}"},
        "The original action ID and digest outputs changed.")
    require(not ({"GH_TOKEN", "GITHUB_TOKEN"} & set(document["env"])),
            "The template may not export a job-wide API credential.")
    bash = shutil.which("bash")
    require(bash is not None, "The original Git for Windows bash is required.")
    child_env = {key: value for key, value in os.environ.items()
                 if key not in {"BASH_ENV", "ENV", "CDPATH", "SHELLOPTS", "BASHOPTS",
                                "GH_TOKEN", "GITHUB_TOKEN"}
                 and not key.startswith("BASH_FUNC_")}
    report["shell_checks"], report["python_checks"] = [], []
    token_steps = []
    with tempfile.TemporaryDirectory(prefix="distribution-template-syntax-") as temporary:
        for job_name, job in document["jobs"].items():
            require(job["runs-on"] == "windows-2022"
                    and job["defaults"]["run"]["shell"] == "bash",
                    "Both jobs must retain their reviewed host and shell.")
            require(not ({"GH_TOKEN", "GITHUB_TOKEN"} & set(job.get("env", {}))),
                    "The template may not export a job-wide API credential.")
            for index, step in enumerate(job["steps"]):
                if "uses" in step:
                    require(step["uses"] in {CHECKOUT, SETUP, UPLOAD, DOWNLOAD},
                            "An unreviewed action is present.")
                token_keys = {"GH_TOKEN", "GITHUB_TOKEN"} & set(step.get("env", {}))
                if token_keys:
                    require(token_keys == {"GH_TOKEN"}
                            and step["env"]["GH_TOKEN"] == "$" + "{{ github.token }}",
                            "Only the original helper step may receive its scoped credential.")
                    token_steps.append((job_name, step.get("id")))
                if "run" not in step:
                    continue
                body = step["run"]
                require(isinstance(body, str) and "$" + "{{" not in body,
                        "Only literal expanded Bash bodies are syntax-checked.")
                name = f"{job_name}-{index:02d}"
                script = Path(temporary) / (name + ".sh")
                script.write_bytes(body.encode("utf-8"))
                result = subprocess.run(
                    [bash, "--noprofile", "--norc", "-n", script.as_posix()],
                    stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                    env=child_env, timeout=15, check=False)
                require(len(result.stdout) + len(result.stderr) <= 65536,
                        "The Bash syntax observation exceeded its bound.")
                report["shell_checks"].append({
                    "step": name, "name": step.get("name"), "bytes": len(body.encode("utf-8")),
                    "sha256": hashlib.sha256(body.encode("utf-8")).hexdigest(),
                    "argv_mode": "--noprofile --norc -n", "exit_code": result.returncode,
                    "stdout": result.stdout.decode("utf-8", "strict"),
                    "stderr": result.stderr.decode("utf-8", "strict")})
                require(result.returncode == 0, "Bash syntax failed at " + name)
                for ordinal, source in enumerate(python_bodies(body), 1):
                    compile(source, name + f"-python-{ordinal}.py", "exec", dont_inherit=True)
                    report["python_checks"].append({
                        "step": name, "ordinal": ordinal, "lines": len(source.splitlines()),
                        "bytes": len(source.encode("utf-8")),
                        "sha256": hashlib.sha256(source.encode("utf-8")).hexdigest(),
                        "compiled": True, "executed": False})
    require(token_steps == [("stage", "stage"), ("publish", "publish")],
            "Only the two original helper steps may receive an API token.")
    require(len(report["shell_checks"]) == 14 and len(report["python_checks"]) == 10,
            "Every expanded run body and every Python heredoc must be checked.")
    require(path.read_bytes() == raw, "The original template changed during inspection.")
    report.update(status="PASS", yaml_version=yaml.__version__, aliases=9, jobs=2,
                  source_pins=17, unbound_declarations=3, unbound_pins_refused=True,
                  assets=19, expanded_bash_bodies=14, compiled_python_heredocs=10,
                  publisher_imported=False, template_bodies_executed=0,
                  remote_api_calls=0, model_or_native_product_execution="NOT_RUN")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--template", required=True, type=Path)
    parser.add_argument("--report", required=True, type=Path)
    args = parser.parse_args()
    report = {"schema": "resonance.final-distribution-template-syntax/1",
              "status": "FAIL", "scope": "SYNTAX_AND_DECLARED_STRUCTURE_ONLY"}
    primary = None
    try:
        inspect_template(args.template.resolve(strict=True), report)
    except BaseException as error:
        primary = error
        report["error"] = repr(error)
        raise
    finally:
        try:
            data = (json.dumps(report, sort_keys=True, ensure_ascii=True, indent=2) + "\n").encode("utf-8")
            require(len(data) <= 256 * 1024, "The fixed syntax receipt is bounded.")
            with args.report.open("xb") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            print(data.decode("utf-8"), end="")
        except BaseException as secondary:
            if primary is None:
                raise
            primary.add_note("Syntax receipt: " + repr(secondary)[:1024])


if __name__ == "__main__":
    main()
