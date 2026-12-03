"""Request one full retry of the exact failed bilingual acceptance run.

No product source or acceptance assertion is changed. Both matrix jobs must
execute in the next attempt; the earlier failure remains original evidence.
REST contract: https://docs.github.com/en/rest/actions/workflow-runs#re-run-a-workflow
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import sys
import urllib.request

REPOSITORY = "Oleksii-debug/AudioTacticalFPS"
SOURCE = "816536c0bd69af53e38300d38fb120150e289d31"
TREE = "fb8accd0caf88d33b7f58ec0cd471ec609b3617b"
SOURCE_BRANCH = "resonance/res02-complete-integrated-20261203-0f16"
HELPER_BRANCH = "diagnostics/res02-nvda-full-rerun-20261203-0f16"
WORKFLOW = ".github/workflows/res02-actual-nvda.yml"
RUN = 47223651735
JOBS = {
    144672128267: ("Actual NVDA with uk application", "success"),
    144672128873: ("Actual NVDA with en application", "failure"),
}
API = "https://api.github.com/repos/" + REPOSITORY
MAX_RESPONSE = 2 * 1024 * 1024


def require(value, message):
    if not value:
        raise ValueError(message)


def original(path, raw):
    with path.open("xb") as stream:
        stream.write(raw)


def validate_run(run):
    require(run.get("id") == RUN and run.get("head_sha") == SOURCE
            and run.get("path") == WORKFLOW and run.get("event") == "push"
            and run.get("head_branch") == SOURCE_BRANCH
            and run.get("repository", {}).get("full_name") == REPOSITORY,
            "Refuse another workflow, source, repository or branch.")


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, newurl):
        return None


def main():
    require(os.environ.get("GITHUB_REPOSITORY") == REPOSITORY
            and os.environ.get("GITHUB_REF_NAME") == HELPER_BRANCH
            and os.environ.get("GITHUB_EVENT_NAME") == "push"
            and os.environ.get("GITHUB_RUN_ATTEMPT") == "1",
            "This single-use helper requires its exact first owned push attempt.")
    own_run = os.environ.get("GITHUB_RUN_ID", "")
    require(own_run.isdecimal() and int(own_run) > 0, "Missing actual helper run ID.")
    raw_source = Path(__file__).read_bytes()
    source_blob = hashlib.sha1(b"blob " + str(len(raw_source)).encode("ascii") + b"\0" + raw_source).hexdigest()
    require(source_blob == os.environ.get("RERUN_HELPER_BLOB"), "The rerun helper differs from reviewed source.")
    token = os.environ.get("RES02_RERUN_TOKEN")
    require(type(token) is str and bool(token), "Missing repository-scoped Actions token.")
    work = Path(os.environ["RUNNER_TEMP"]) / ("res02-nvda-rerun-" + own_run)
    work.mkdir(exist_ok=False)
    report = {"schema": "res02-owned-full-nvda-rerun/1", "status": "FAIL",
              "source_commit": SOURCE, "source_tree": TREE, "target_run": RUN,
              "prior_attempt": 1, "requested_attempt": 2, "post_attempted": False,
              "product_source_changed": False, "acceptance_changed": False,
              "new_native_result": "NOT_OBSERVED", "helper_source": source_blob}
    client = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())

    def request(path, name, *, post=False):
        headers = {"Accept": "application/vnd.github+json", "Authorization": "Bearer " + token,
                   "User-Agent": "Resonance-owned-NVDA-retry", "X-GitHub-Api-Version": "2026-03-10"}
        if post:
            headers["Content-Type"] = "application/json"
        value = urllib.request.Request(API + path, data=b"{}" if post else None,
            headers=headers, method="POST" if post else "GET")
        with client.open(value, timeout=20) as response:
            raw = response.read(MAX_RESPONSE + 1)
            require(len(raw) <= MAX_RESPONSE, "The API response exceeded its bound.")
            status = response.status
        original(work / (name + ".json"), raw)
        require(status == (201 if post else 200), "Unexpected GitHub response status.")
        return (status, raw) if post else json.loads(raw)

    try:
        run = request(f"/actions/runs/{RUN}", "run-before")
        validate_run(run)
        require(run.get("run_attempt") == 1 and run.get("status") == "completed"
                and run.get("conclusion") == "failure", "Refuse a second retry or an unsettled/other result.")
        jobs = request(f"/actions/runs/{RUN}/attempts/1/jobs?per_page=100&page=1", "jobs-before")
        require(jobs.get("total_count") == 2 and len(jobs.get("jobs", [])) == 2
                and {job.get("id") for job in jobs["jobs"]} == set(JOBS), "Unexpected bilingual job inventory.")
        for job in jobs["jobs"]:
            name, conclusion = JOBS[job["id"]]
            require(job.get("name") == name and job.get("conclusion") == conclusion
                    and job.get("status") == "completed" and job.get("run_id") == RUN
                    and job.get("head_sha") == SOURCE and job.get("run_attempt") == 1,
                    "The original completed bilingual failure changed.")
        commit = request("/git/commits/" + SOURCE, "source-commit")
        require(commit.get("sha") == SOURCE and commit.get("tree", {}).get("sha") == TREE,
                "The exact product source tree changed.")
        branch = request("/git/ref/heads/" + SOURCE_BRANCH, "source-branch")
        require(branch.get("object", {}).get("sha") == SOURCE, "The intended source was superseded.")
        latest = request(f"/actions/runs/{RUN}", "run-pre-post")
        validate_run(latest)
        require(latest.get("run_attempt") == 1 and latest.get("status") == "completed"
                and latest.get("conclusion") == "failure", "Another actor already changed this run.")
        # Never retry this POST, including after a connection failure: the server
        # may already have admitted the new attempt. Subsequent reads settle it.
        report["post_attempted"] = True
        status, _ = request(f"/actions/runs/{RUN}/rerun", "rerun-response", post=True)
        report["post_status"] = status
        report["status"] = "FULL_RERUN_REQUEST_ACCEPTED"
        after = request(f"/actions/runs/{RUN}", "run-after")
        validate_run(after)
        require(after.get("run_attempt") in (1, 2), "Unexpected retry inventory after one request.")
        report["observed_attempt"] = after["run_attempt"]
        report["observed_status"] = after.get("status")
    except Exception as error:
        report["error"] = type(error).__name__ + ": " + str(error)
        report["status"] = "FAIL"
    finally:
        original(work / "execution.json", (json.dumps(report, sort_keys=True, indent=2) + "\n").encode())
        print("RES02_NVDA_FULL_RERUN " + json.dumps(report, sort_keys=True), flush=True)
    return 0 if report["status"] == "FULL_RERUN_REQUEST_ACCEPTED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
