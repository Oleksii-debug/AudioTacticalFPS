#!/usr/bin/env python3
"""One reviewed, bounded queue-maintenance operation; standard library only.

Default invocation validates the plan without any network request. Execution
requires --execute and the exact reviewed GitHub Actions push context.
GitHub's cancel endpoint has no atomic queued-state precondition: a job may
start after the final GET. This implementation never knowingly cancels a
started attempt and records this unavoidable race explicitly.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any


REPOSITORY = "Oleksii-debug/AudioTacticalFPS"
REPOSITORY_ID = 1341777614
PR_NUMBER = 2227
PR_ID = 5658008126
BRANCH = "resonance/unified-product-final-20261205"
BASE_BRANCH = "carr-library"
OPERATIONS_BRANCH = "ops/resonance-queue-cleanup-a206-20261205"
PREFIX = "/repos/" + REPOSITORY
WORKFLOWS = {
    431790676: ".github/workflows/carr-windows.yml",
    432451164: ".github/workflows/carr-publication.yml",
    432147816: ".github/workflows/carr-bibliography.yml",
    432209783: ".github/workflows/carr-sync.yml",
    441403665: ".github/workflows/res12-recovery-source.yml",
    437675877: ".github/workflows/res02-source-reading.yml",
    436842486: ".github/workflows/res07-source-qualification.yml",
    437943682: ".github/workflows/res09-wire-literals-receiver.yml",
}
MAX_TARGETS = 100
MAX_REQUESTS = 750
RATE_RESERVE = 250
DEADLINE_SECONDS = 240
REQUEST_TIMEOUT = 10
MAX_RESPONSE_BYTES = 2 * 1024 * 1024
MAX_JOB_PAGES = 10
SHA = re.compile(r"[0-9a-f]{40}\Z")
RACE_NOTICE = (
    "The final queued GET and POST /cancel are not atomic. A job may start "
    "between them; the API exposes no queued-only cancellation precondition."
)


class InvalidPlan(ValueError):
    pass


class Ineligible(Exception):
    """The current target is not safe to cancel; no fallback is permitted."""


class StopOperation(Exception):
    def __init__(self, reason: str, *, partial: bool = False):
        super().__init__(reason)
        self.reason = reason
        self.partial = partial


def integer(value: Any) -> bool:
    return type(value) is int and value > 0


def sha40(value: Any) -> bool:
    return isinstance(value, str) and SHA.fullmatch(value) is not None


def timestamp(value: Any) -> dt.datetime:
    if not isinstance(value, str):
        raise ValueError("timestamp is not text")
    if value.endswith(" UTC"):
        value = value[:-4] + "+00:00"
    parsed = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None or parsed.utcoffset() != dt.timedelta(0):
        raise ValueError("timestamp must explicitly use UTC")
    return parsed


def unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key: " + key)
        result[key] = value
    return result


def json_bytes(data: bytes) -> Any:
    def reject_constant(value: str) -> None:
        raise ValueError("non-finite JSON value: " + value)
    return json.loads(data, object_pairs_hook=unique_object, parse_constant=reject_constant)


def canonical(data: Any) -> bytes:
    return json.dumps(data, ensure_ascii=True, sort_keys=True, separators=(",", ":")).encode("ascii")


def exact_keys(obj: Any, keys: set[str], label: str) -> None:
    if not isinstance(obj, dict) or set(obj) != keys:
        raise InvalidPlan(label + " has missing or unexpected fields")


def validate_plan(plan: Any) -> dict[str, Any]:
    exact_keys(plan, {
        "schema_version", "repository", "repository_id", "pr_number", "pr_id",
        "branch", "base_branch", "operations_branch", "created_utc", "targets",
    }, "plan")
    fixed = {
        "schema_version": 1, "repository": REPOSITORY, "repository_id": REPOSITORY_ID,
        "pr_number": PR_NUMBER, "pr_id": PR_ID, "branch": BRANCH,
        "base_branch": BASE_BRANCH, "operations_branch": OPERATIONS_BRANCH,
    }
    for key, value in fixed.items():
        if type(plan[key]) is not type(value) or plan[key] != value:
            raise InvalidPlan("unexpected " + key)
    try:
        timestamp(plan["created_utc"])
    except ValueError as exc:
        raise InvalidPlan("invalid created_utc") from exc
    if not isinstance(plan["targets"], list) or len(plan["targets"]) > MAX_TARGETS:
        raise InvalidPlan("targets must be a list of at most 100 records")
    target_ids: set[int] = set()
    protected_ids: set[int] = set()
    per_workflow: dict[int, tuple[Any, ...]] = {}
    protected_identity: dict[int, tuple[Any, ...]] = {}
    for item in plan["targets"]:
        exact_keys(item, {
            "run_id", "head_sha", "workflow_id", "workflow_path", "workflow_blob",
            "run_attempt", "replacement", "proof",
        }, "target")
        if not integer(item["run_id"]) or item["run_id"] in target_ids:
            raise InvalidPlan("invalid or duplicate target ID")
        if type(item["workflow_id"]) is not int or WORKFLOWS.get(item["workflow_id"]) != item["workflow_path"]:
            raise InvalidPlan("workflow is outside the eight exact allowed ID/path pairs")
        if not sha40(item["head_sha"]) or not sha40(item["workflow_blob"]):
            raise InvalidPlan("target head/blob must be a lowercase Git SHA")
        if type(item["run_attempt"]) is not int or item["run_attempt"] != 1:
            raise InvalidPlan("only first attempts are allowed")
        replacement = item["replacement"]
        exact_keys(replacement, {"run_id", "head_sha", "run_attempt"}, "replacement")
        if not integer(replacement["run_id"]) or not sha40(replacement["head_sha"]):
            raise InvalidPlan("invalid replacement identity")
        if type(replacement["run_attempt"]) is not int or replacement["run_attempt"] != 1:
            raise InvalidPlan("replacement must be a first attempt")
        if replacement["head_sha"] == item["head_sha"]:
            raise InvalidPlan("replacement must be a strictly newer ancestor descendant")
        proof = item["proof"]
        exact_keys(proof, {"merge_base_sha", "ahead_by", "behind_by", "comparison_url"}, "proof")
        if proof["merge_base_sha"] != item["head_sha"] or not integer(proof["ahead_by"]):
            raise InvalidPlan("plan lacks positive ancestry proof")
        if type(proof["behind_by"]) is not int or proof["behind_by"] != 0:
            raise InvalidPlan("plan is divergent")
        suffix = item["head_sha"] + "..." + replacement["head_sha"]
        allowed_urls = {
            "https://api.github.com" + PREFIX + "/compare/" + suffix,
            "https://github.com/" + REPOSITORY + "/compare/" + suffix,
        }
        if proof["comparison_url"] not in allowed_urls:
            raise InvalidPlan("unexpected comparison URL")
        group = (replacement["run_id"], replacement["head_sha"], item["workflow_path"], item["workflow_blob"])
        previous = per_workflow.setdefault(item["workflow_id"], group)
        if previous != group:
            raise InvalidPlan("one workflow has inconsistent protected replacements")
        identity = (item["workflow_id"], item["workflow_path"], replacement["head_sha"])
        if protected_identity.setdefault(replacement["run_id"], identity) != identity:
            raise InvalidPlan("replacement ID has inconsistent identities")
        target_ids.add(item["run_id"])
        protected_ids.add(replacement["run_id"])
    if target_ids & protected_ids:
        raise InvalidPlan("a protected replacement also appears as a cancellation target")
    # Detach execution data from mutable caller objects and retain a frozen plan digest.
    return json_bytes(canonical(plan))


def validate_context(env: dict[str, str], plan: dict[str, Any]) -> None:
    expected = {
        "GITHUB_REPOSITORY": REPOSITORY, "GITHUB_REPOSITORY_ID": str(REPOSITORY_ID),
        "GITHUB_REF": "refs/heads/" + OPERATIONS_BRANCH,
        "GITHUB_EVENT_NAME": "push", "GITHUB_RUN_ATTEMPT": "1",
    }
    for key, value in expected.items():
        if env.get(key) != value:
            raise InvalidPlan("execution context mismatch: " + key)
    if not sha40(env.get("GITHUB_SHA")):
        raise InvalidPlan("missing exact maintenance commit")
    run_id = env.get("GITHUB_RUN_ID", "")
    if not run_id.isascii() or not run_id.isdecimal() or int(run_id) <= 0:
        raise InvalidPlan("invalid maintenance run ID")
    all_ids = {t["run_id"] for t in plan["targets"]} | {t["replacement"]["run_id"] for t in plan["targets"]}
    if int(run_id) in all_ids:
        raise InvalidPlan("maintenance run appears in the plan")
    if not env.get("GITHUB_TOKEN"):
        raise InvalidPlan("missing built-in job token")


@dataclass
class Response:
    status: int
    headers: dict[str, str]
    body: bytes


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> None:
        return None


class GitHubTransport:
    def __init__(self, token: str):
        self.token = token
        self.opener = urllib.request.build_opener(NoRedirect())

    def request(self, method: str, path: str, timeout: float) -> Response:
        request = urllib.request.Request(
            "https://api.github.com" + path, method=method,
            data=b"" if method == "POST" else None,
            headers={
                "Accept": "application/vnd.github+json",
                "Authorization": "Bearer " + self.token,
                "X-GitHub-Api-Version": "2022-11-28",
                "User-Agent": "resonance-finite-queue-maintenance",
            },
        )
        try:
            response = self.opener.open(request, timeout=timeout)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            body = response.read(MAX_RESPONSE_BYTES + 1)
            if len(body) > MAX_RESPONSE_BYTES:
                raise OSError("response exceeds the fixed byte limit")
            return Response(response.code, {k.lower(): v for k, v in response.headers.items()}, body)


class RealClock:
    monotonic = staticmethod(time.monotonic)
    sleep = staticmethod(time.sleep)


class API:
    def __init__(self, transport: Any, target_ids: set[int], clock: Any):
        self.transport, self.target_ids, self.clock = transport, frozenset(target_ids), clock
        self.deadline = clock.monotonic() + DEADLINE_SECONDS
        self.requests = 0
        self.posts = 0
        self.remaining: int | None = None
        self.last_post_finished: float | None = None
        self.stop_after_response: str | None = None
        self.audit: list[dict[str, Any]] = []

    def checkpoint(self) -> None:
        if self.stop_after_response:
            raise StopOperation(self.stop_after_response)
        if self.clock.monotonic() >= self.deadline:
            raise StopOperation("internal_deadline", partial=True)
        if self.requests >= MAX_REQUESTS:
            raise StopOperation("request_budget", partial=True)
        if self.remaining is not None and self.remaining <= RATE_RESERVE:
            raise StopOperation("rate_reserve", partial=True)

    def wait_for_post_slot(self) -> None:
        self.checkpoint()
        if self.posts >= MAX_TARGETS:
            raise StopOperation("cancel_request_budget", partial=True)
        if self.last_post_finished is not None:
            delay = max(0.0, self.last_post_finished + 1.0 - self.clock.monotonic())
            if self.clock.monotonic() + delay >= self.deadline:
                raise StopOperation("internal_deadline", partial=True)
            if delay:
                self.clock.sleep(delay)
        self.checkpoint()

    def request(self, method: str, path: str) -> Response:
        self.checkpoint()
        if method not in {"GET", "POST"} or not path.startswith(PREFIX + "/") and path != PREFIX:
            raise StopOperation("forbidden_request")
        if method == "POST":
            match = re.fullmatch(re.escape(PREFIX) + r"/actions/runs/([0-9]+)/cancel", path)
            if not match or int(match.group(1)) not in self.target_ids:
                raise StopOperation("forbidden_mutation")
            if self.posts >= MAX_TARGETS:
                raise StopOperation("cancel_request_budget", partial=True)
            if self.last_post_finished is not None and self.clock.monotonic() < self.last_post_finished + 1.0:
                raise StopOperation("mutation_spacing_violation")
            self.posts += 1
        self.requests += 1
        audit = {"method": method, "path": path, "request": self.requests}
        self.audit.append(audit)
        try:
            response = self.transport.request(method, path, min(REQUEST_TIMEOUT, self.deadline - self.clock.monotonic()))
        except Exception as error:
            # Never include exception text: an implementation may expose request headers.
            audit["transport_error"] = type(error).__name__
            raise StopOperation("ambiguous_post_transport" if method == "POST" else "get_transport_failure") from error
        finally:
            if method == "POST":
                self.last_post_finished = self.clock.monotonic()
        audit["status"] = response.status
        value = response.headers.get("x-ratelimit-remaining")
        if not isinstance(value, str) or not value.isascii() or not value.isdecimal():
            self.stop_after_response = "missing_or_invalid_rate_header"
        else:
            self.remaining = int(value)
            audit["rate_remaining"] = self.remaining
        if response.status in {401, 403, 429}:
            raise StopOperation("authorization_or_throttling_" + str(response.status))
        if 300 <= response.status < 400:
            raise StopOperation("redirect_refused")
        if response.status >= 500:
            raise StopOperation("ambiguous_post_server_error" if method == "POST" else "get_server_error")
        return response

    def get(self, path: str) -> dict[str, Any]:
        response = self.request("GET", path)
        if response.status == 404:
            raise Ineligible("resource_not_found")
        if response.status != 200:
            raise StopOperation("unexpected_get_status_" + str(response.status))
        try:
            value = json_bytes(response.body)
        except (ValueError, UnicodeError) as error:
            raise StopOperation("invalid_api_json") from error
        if not isinstance(value, dict):
            raise StopOperation("invalid_api_object")
        self.checkpoint()
        return value


class Maintenance:
    def __init__(self, plan: dict[str, Any], transport: Any, clock: Any | None = None):
        self.plan = validate_plan(plan)
        self.clock = clock or RealClock()
        self.api = API(transport, {t["run_id"] for t in self.plan["targets"]}, self.clock)
        self.protected_ids = frozenset(t["replacement"]["run_id"] for t in self.plan["targets"])
        self.comparisons: dict[tuple[str, str], dict[str, Any]] = {}
        self.blobs: dict[tuple[str, str], str] = {}

    @staticmethod
    def repo_identity(repo: Any, *, full: bool = True) -> bool:
        return isinstance(repo, dict) and type(repo.get("id")) is int and repo["id"] == REPOSITORY_ID and (
            not full or repo.get("full_name") == REPOSITORY
        )

    def current_pr(self) -> str:
        pr = self.api.get(PREFIX + "/pulls/" + str(PR_NUMBER))
        if pr.get("id") != PR_ID or pr.get("number") != PR_NUMBER or pr.get("state") != "open" or pr.get("merged") is not False:
            raise Ineligible("current_pr_not_exact_open_unmerged")
        for side, ref in [("head", BRANCH), ("base", BASE_BRANCH)]:
            part = pr.get(side)
            if not isinstance(part, dict) or part.get("ref") != ref or not self.repo_identity(part.get("repo")):
                raise Ineligible("current_pr_repository_or_ref_mismatch")
        if not sha40(pr["head"].get("sha")):
            raise Ineligible("invalid_current_pr_head")
        return pr["head"]["sha"]

    def validate_run(self, run: dict[str, Any], item: dict[str, Any], *, replacement: bool = False) -> None:
        expected = item["replacement"] if replacement else item
        if not {"status", "conclusion", "created_at"} <= set(run):
            raise Ineligible("run_state_fields_missing")
        for key in ["run_id", "head_sha", "run_attempt"]:
            actual_key = "id" if key == "run_id" else key
            if type(run.get(actual_key)) is not type(expected[key]) or run.get(actual_key) != expected[key]:
                raise Ineligible("run_" + actual_key + "_mismatch")
        if run.get("workflow_id") != item["workflow_id"] or run.get("path") != item["workflow_path"]:
            raise Ineligible("run_workflow_mismatch")
        if run.get("event") != "pull_request" or run.get("head_branch") != BRANCH:
            raise Ineligible("run_event_or_branch_mismatch")
        if not self.repo_identity(run.get("repository")) or not self.repo_identity(run.get("head_repository")):
            raise Ineligible("run_repository_mismatch")
        prs = run.get("pull_requests")
        if not isinstance(prs, list) or len(prs) != 1 or not isinstance(prs[0], dict):
            raise Ineligible("run_pr_association_missing_or_ambiguous")
        pr = prs[0]
        if pr.get("id") != PR_ID or pr.get("number") != PR_NUMBER:
            raise Ineligible("run_pr_identity_mismatch")
        for side, ref in [("head", BRANCH), ("base", BASE_BRANCH)]:
            part = pr.get(side)
            if not isinstance(part, dict) or part.get("ref") != ref or not self.repo_identity(part.get("repo"), full=False):
                raise Ineligible("run_pr_repository_or_ref_mismatch")
        # Deliberately ignore nested PR head.sha: GitHub updates it on historical runs.

    def jobs(self, run_id: int) -> list[dict[str, Any]]:
        jobs: list[dict[str, Any]] = []
        ids: set[int] = set()
        total: int | None = None
        for page in range(1, MAX_JOB_PAGES + 1):
            value = self.api.get(PREFIX + f"/actions/runs/{run_id}/attempts/1/jobs?per_page=100&page={page}")
            count, batch = value.get("total_count"), value.get("jobs")
            if type(count) is not int or count < 0 or count > MAX_JOB_PAGES * 100 or not isinstance(batch, list) or len(batch) > 100:
                raise Ineligible("invalid_jobs_inventory")
            if total is None:
                total = count
            if count != total:
                raise Ineligible("jobs_inventory_changed")
            for job in batch:
                if not isinstance(job, dict) or not integer(job.get("id")) or job["id"] in ids or job.get("run_id") != run_id:
                    raise Ineligible("job_identity_mismatch_or_duplicate")
                if "run_attempt" in job and (type(job["run_attempt"]) is not int or job["run_attempt"] != 1):
                    raise Ineligible("job_attempt_mismatch")
                ids.add(job["id"])
                jobs.append(job)
            if len(jobs) > total:
                raise Ineligible("jobs_inventory_overflow")
            if len(jobs) == total:
                return jobs
            if not batch:
                raise Ineligible("jobs_inventory_incomplete")
        raise Ineligible("jobs_inventory_page_limit")

    @staticmethod
    def unstarted_jobs(jobs: list[dict[str, Any]]) -> None:
        if not jobs:
            raise Ineligible("target_job_inventory_empty")
        for job in jobs:
            if not {"status", "conclusion", "completed_at", "steps"} <= set(job):
                raise Ineligible("target_job_state_fields_missing")
            if job.get("status") != "queued" or job.get("conclusion") is not None or job.get("completed_at") is not None:
                raise Ineligible("target_has_started_or_completed_job")
            # GitHub populates job.started_at while the job is still queued.
            # The frozen raw sample proves this; executed steps/completion,
            # rather than that queue-creation timestamp, are disqualifying.
            steps = job.get("steps")
            if not isinstance(steps, list):
                raise Ineligible("target_step_inventory_missing")
            for step in steps:
                if not isinstance(step, dict) or not {"status", "conclusion", "started_at", "completed_at"} <= set(step) or step.get("status") != "queued" or any(step.get(key) is not None for key in ["conclusion", "started_at", "completed_at"]):
                    raise Ineligible("target_has_started_or_completed_step")

    @staticmethod
    def replacement_healthy(run: dict[str, Any], jobs: list[dict[str, Any]]) -> None:
        if not jobs:
            raise Ineligible("replacement_job_inventory_empty")
        if not (run.get("status") in {"queued", "in_progress"} and run.get("conclusion") is None or run.get("status") == "completed" and run.get("conclusion") == "success"):
            raise Ineligible("replacement_not_viable")
        for job in jobs:
            if not {"status", "conclusion"} <= set(job):
                raise Ineligible("replacement_job_state_fields_missing")
            if job.get("status") == "completed":
                if job.get("conclusion") not in {"success", "skipped", "neutral"}:
                    raise Ineligible("replacement_has_unsuccessful_job")
            elif job.get("status") not in {"queued", "in_progress"} or job.get("conclusion") is not None:
                raise Ineligible("replacement_job_state_unknown")

    def compare(self, older: str, newer: str) -> dict[str, Any]:
        pair = (older, newer)
        if pair not in self.comparisons:
            self.comparisons[pair] = self.api.get(PREFIX + "/compare/" + older + "..." + newer)
        value = self.comparisons[pair]
        if value.get("status") != "ahead" or type(value.get("ahead_by")) is not int or value["ahead_by"] <= 0 or type(value.get("behind_by")) is not int or value["behind_by"] != 0:
            raise Ineligible("not_strict_ancestor")
        if not isinstance(value.get("base_commit"), dict) or value["base_commit"].get("sha") != older or not isinstance(value.get("merge_base_commit"), dict) or value["merge_base_commit"].get("sha") != older:
            raise Ineligible("merge_base_mismatch")
        return value

    def workflow_blob(self, head: str, path: str) -> str:
        key = (head, path)
        if key not in self.blobs:
            value = self.api.get(PREFIX + "/contents/" + urllib.parse.quote(path, safe="/") + "?ref=" + head)
            if value.get("type") != "file" or value.get("path") != path or not sha40(value.get("sha")):
                raise Ineligible("workflow_blob_response_invalid")
            self.blobs[key] = value["sha"]
        return self.blobs[key]

    @staticmethod
    def path_absent_from_complete_diff(value: dict[str, Any], path: str) -> bool:
        files = value.get("files")
        if not isinstance(files, list) or len(files) >= 300:
            return False
        for file in files:
            if not isinstance(file, dict) or not isinstance(file.get("filename"), str):
                return False
            if file.get("status") == "renamed" and not isinstance(file.get("previous_filename"), str):
                return False
            if path in {file.get("filename"), file.get("previous_filename")}:
                return False
        return True

    def immutable_proof(self, item: dict[str, Any]) -> str:
        old, new, path = item["head_sha"], item["replacement"]["head_sha"], item["workflow_path"]
        comparison = self.compare(old, new)
        if comparison["ahead_by"] != item["proof"]["ahead_by"]:
            raise Ineligible("pinned_ancestry_count_mismatch")
        if self.workflow_blob(new, path) != item["workflow_blob"]:
            raise Ineligible("protected_workflow_blob_changed")
        if self.path_absent_from_complete_diff(comparison, path):
            return "complete_compare_diff_under_300_and_protected_blob"
        if self.workflow_blob(old, path) != item["workflow_blob"]:
            raise Ineligible("target_workflow_blob_changed")
        return "both_exact_git_blobs"

    @staticmethod
    def observed(run: dict[str, Any], jobs: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        value = {key: run.get(key) for key in ["id", "head_sha", "run_attempt", "workflow_id", "status", "conclusion", "created_at"]}
        if jobs is not None:
            value["jobs"] = [{key: job.get(key) for key in ["id", "status", "conclusion", "started_at", "completed_at"]} for job in jobs]
        return value

    def synchronize_post_record(self, record: dict[str, Any]) -> None:
        path = PREFIX + "/actions/runs/" + str(record["run_id"]) + "/cancel"
        actual = next((a for a in reversed(self.api.audit) if a["method"] == "POST" and a["path"] == path), None)
        record["post_attempted"] = actual is not None
        if actual is not None and "status" in actual:
            record["post_status"] = actual["status"]
            if actual["status"] == 202:
                record["post_accepted"] = True
            elif actual["status"] < 500:
                record["post_accepted"] = False

    def run(self) -> dict[str, Any]:
        receipt: dict[str, Any] = {
            "schema": "resonance.queue-maintenance-receipt/1",
            "repository": REPOSITORY,
            "plan_sha256": hashlib.sha256(canonical(self.plan)).hexdigest(),
            "protected_run_ids": sorted(self.protected_ids),
            "limits": {"cancel_requests": MAX_TARGETS, "requests": MAX_REQUESTS, "rate_reserve": RATE_RESERVE, "deadline_seconds": DEADLINE_SECONDS},
            "non_atomic_race": RACE_NOTICE,
            "status": "complete", "stop_reason": None, "records": [],
        }
        active: dict[str, Any] | None = None
        try:
            if self.plan["targets"]:
                repo = self.api.get(PREFIX)
                if not self.repo_identity(repo):
                    raise StopOperation("repository_identity_mismatch")
            for item in self.plan["targets"]:
                active = {"run_id": item["run_id"], "head_sha": item["head_sha"], "replacement_id": item["replacement"]["run_id"], "outcome": "not_attempted", "post_attempted": False, "post_accepted": None}
                receipt["records"].append(active)
                try:
                    active["workflow_proof"] = self.immutable_proof(item)
                    current_head = self.current_pr()
                    active["current_pr_head"] = current_head
                    if item["replacement"]["head_sha"] != current_head:
                        self.compare(item["replacement"]["head_sha"], current_head)
                    replacement = self.api.get(PREFIX + "/actions/runs/" + str(item["replacement"]["run_id"]))
                    self.validate_run(replacement, item, replacement=True)
                    replacement_jobs = self.jobs(replacement["id"])
                    active["replacement"] = self.observed(replacement, replacement_jobs)
                    self.replacement_healthy(replacement, replacement_jobs)
                    target_jobs = self.jobs(item["run_id"])
                    active["target_jobs"] = self.observed({}, target_jobs)["jobs"]
                    self.unstarted_jobs(target_jobs)
                    self.api.wait_for_post_slot()
                    # There is no network operation between this final GET and POST.
                    target = self.api.get(PREFIX + "/actions/runs/" + str(item["run_id"]))
                    self.validate_run(target, item)
                    active["final_target"] = self.observed(target)
                    if target.get("status") != "queued" or target.get("conclusion") is not None:
                        raise Ineligible("target_no_longer_queued")
                    try:
                        if timestamp(target.get("created_at")) >= timestamp(replacement.get("created_at")):
                            raise Ineligible("replacement_not_newer_run")
                    except ValueError as error:
                        raise Ineligible("invalid_run_creation_time") from error
                    active["post_attempted"] = True
                    active["outcome"] = "unconfirmed"
                    response = self.api.request("POST", PREFIX + "/actions/runs/" + str(item["run_id"]) + "/cancel")
                    active["post_status"] = response.status
                    active["post_accepted"] = response.status == 202
                    if response.status == 409:
                        active.update(outcome="excluded", reason="cancel_conflict_no_retry")
                        continue
                    if response.status != 202:
                        raise StopOperation("unexpected_cancel_status_" + str(response.status))
                    active["outcome"] = "requested"
                    confirmed = self.api.get(PREFIX + "/actions/runs/" + str(item["run_id"]))
                    self.validate_run(confirmed, item)
                    active["after"] = self.observed(confirmed)
                    if confirmed.get("status") == "completed" and confirmed.get("conclusion") == "cancelled":
                        active["outcome"] = "confirmed_cancelled"
                    else:
                        active["outcome"] = "unconfirmed"
                        if confirmed.get("status") == "in_progress":
                            raise StopOperation("post_cancel_started_state_observed")
                except Ineligible as error:
                    self.synchronize_post_record(active)
                    if active["post_attempted"]:
                        active.update(outcome="unconfirmed", reason=str(error))
                        raise StopOperation("post_cancel_identity_or_state_mismatch") from error
                    active.update(outcome="excluded", reason=str(error))
                active = None
        except StopOperation as error:
            receipt["status"] = "partial" if error.partial else "aborted"
            receipt["stop_reason"] = error.reason
            if active is not None:
                self.synchronize_post_record(active)
                active["reason"] = error.reason
                if active["post_attempted"]:
                    active["outcome"] = "excluded" if active["post_accepted"] is False else "unconfirmed"
                elif active["outcome"] == "unconfirmed":
                    active["outcome"] = "not_attempted"
        except Exception as error:
            receipt["status"] = "aborted"
            receipt["stop_reason"] = "unexpected_" + type(error).__name__
            if active is not None:
                self.synchronize_post_record(active)
                active["reason"] = receipt["stop_reason"]
                if active["post_attempted"]:
                    active["outcome"] = "unconfirmed"
        processed = {record["run_id"] for record in receipt["records"]}
        receipt["not_attempted_ids"] = [t["run_id"] for t in self.plan["targets"] if t["run_id"] not in processed]
        receipt["not_attempted_ids"] += [r["run_id"] for r in receipt["records"] if r["outcome"] == "not_attempted"]
        receipt["requested_ids"] = [r["run_id"] for r in receipt["records"] if r["post_accepted"] is True]
        for outcome in ["confirmed_cancelled", "excluded", "unconfirmed"]:
            receipt[outcome + "_ids"] = [r["run_id"] for r in receipt["records"] if r["outcome"] in ({"requested", "unconfirmed"} if outcome == "unconfirmed" else {outcome})]
        if receipt["status"] == "complete" and receipt["unconfirmed_ids"]:
            receipt["status"] = "partial"
        receipt["requests"] = self.api.requests
        receipt["cancel_requests_attempted"] = self.api.posts
        receipt["remaining"] = self.api.remaining
        receipt["request_audit"] = self.api.audit
        receipt["product_test_result"] = "NOT_RUN; maintenance is not product acceptance"
        return receipt


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", required=True, type=Path)
    parser.add_argument("--receipt", type=Path, default=Path("queue-maintenance-receipt.json"))
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--execute", action="store_true")
    mode.add_argument("--validate-only", action="store_true")
    args = parser.parse_args(argv)
    try:
        raw = args.plan.read_bytes()
        if len(raw) > MAX_RESPONSE_BYTES:
            raise InvalidPlan("plan exceeds byte bound")
        plan = validate_plan(json_bytes(raw))
        if not args.execute:
            print(json.dumps({"status": "validated_without_network", "targets": len(plan["targets"]), "plan_sha256": hashlib.sha256(canonical(plan)).hexdigest()}))
            return 0
        validate_context(dict(os.environ), plan)
        script_sha256 = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    except (OSError, ValueError) as error:
        print(json.dumps({"status": "rejected_before_network", "reason": str(error)}))
        return 2
    started_utc = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    maintenance = Maintenance(plan, GitHubTransport(os.environ["GITHUB_TOKEN"]))
    receipt = maintenance.run()
    receipt["started_utc"] = started_utc
    receipt["finished_utc"] = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    receipt["script_sha256"] = script_sha256
    receipt["raw_plan_sha256"] = hashlib.sha256(raw).hexdigest()
    receipt["maintenance_commit"] = os.environ["GITHUB_SHA"]
    receipt["maintenance_run_id"] = int(os.environ["GITHUB_RUN_ID"])
    data = json.dumps(receipt, ensure_ascii=True, indent=2) + "\n"
    args.receipt.write_text(data, encoding="utf-8")
    print("BEGIN_QUEUE_MAINTENANCE_RECEIPT")
    print(data, end="")
    print("END_QUEUE_MAINTENANCE_RECEIPT")
    return 0 if receipt["status"] == "complete" else 2 if receipt["status"] == "partial" else 1


if __name__ == "__main__":
    raise SystemExit(main())
