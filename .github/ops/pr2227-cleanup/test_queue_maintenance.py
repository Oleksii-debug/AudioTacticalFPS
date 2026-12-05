"""Finite safety checks against a stateful fake API; no GitHub requests."""

import copy
import json
import unittest
import urllib.parse

import queue_maintenance as q


OLD = "a" * 40
NEW = "b" * 40
CURRENT = "c" * 40
BLOB = "d" * 40
WORKFLOW = 431790676


def plan_for(count=1):
    targets = []
    for i in range(count):
        old = OLD if i == 0 else format(i, "040x")
        targets.append({
            "run_id": 1001 + i, "head_sha": old, "workflow_id": WORKFLOW,
            "workflow_path": q.WORKFLOWS[WORKFLOW], "workflow_blob": BLOB,
            "run_attempt": 1,
            "replacement": {"run_id": 2001, "head_sha": NEW, "run_attempt": 1},
            "proof": {"merge_base_sha": old, "ahead_by": 2, "behind_by": 0,
                      "comparison_url": "https://api.github.com" + q.PREFIX + "/compare/" + old + "..." + NEW},
        })
    return {
        "schema_version": 1, "repository": q.REPOSITORY, "repository_id": q.REPOSITORY_ID,
        "pr_number": q.PR_NUMBER, "pr_id": q.PR_ID, "branch": q.BRANCH,
        "base_branch": q.BASE_BRANCH, "operations_branch": q.OPERATIONS_BRANCH,
        "created_utc": "2026-12-05 21:53:10 UTC", "targets": targets,
    }


def repository():
    return {"id": q.REPOSITORY_ID, "full_name": q.REPOSITORY}


def association():
    return {
        "id": q.PR_ID, "number": q.PR_NUMBER,
        "head": {"ref": q.BRANCH, "sha": CURRENT, "repo": {"id": q.REPOSITORY_ID}},
        "base": {"ref": q.BASE_BRANCH, "sha": "f" * 40, "repo": {"id": q.REPOSITORY_ID}},
    }


def run_record(run_id, head, *, replacement=False):
    return {
        "id": run_id, "head_sha": head, "run_attempt": 1, "workflow_id": WORKFLOW,
        "path": q.WORKFLOWS[WORKFLOW], "head_branch": q.BRANCH, "event": "pull_request",
        "repository": repository(), "head_repository": repository(),
        "pull_requests": [association()], "status": "queued", "conclusion": None,
        "created_at": "2026-12-05T21:00:00Z" if replacement else "2026-12-05T20:00:00Z",
    }


def queued_job(run_id, job_id=None):
    return {
        "id": job_id or run_id + 10000, "run_id": run_id, "run_attempt": 1,
        "status": "queued", "conclusion": None,
        # Actual observed GitHub shape: queue creation populates started_at.
        "started_at": "2026-12-05T20:54:54Z", "completed_at": None, "steps": [],
    }


class Clock:
    def __init__(self):
        self.now = 0.0
        self.sleeps = []

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds


class FakeAPI:
    def __init__(self, plan, clock):
        self.clock = clock
        self.calls = []
        self.hooks = {}
        self.remaining = 1000
        self.post_mode = "cancelled"
        self.files = [{"filename": "carr-library/src/example.py", "status": "modified"}]
        self.blob_values = {}
        self.comparison_values = {}
        self.pr = {
            "id": q.PR_ID, "number": q.PR_NUMBER, "state": "open", "merged": False,
            "head": {"ref": q.BRANCH, "sha": CURRENT, "repo": repository()},
            "base": {"ref": q.BASE_BRANCH, "sha": "f" * 40, "repo": repository()},
        }
        self.runs = {2001: run_record(2001, NEW, replacement=True)}
        self.jobs = {2001: [queued_job(2001)]}
        for item in plan["targets"]:
            self.runs[item["run_id"]] = run_record(item["run_id"], item["head_sha"])
            self.jobs[item["run_id"]] = [queued_job(item["run_id"])]

    def response(self, status, value=None, remaining=None):
        return q.Response(status, {"x-ratelimit-remaining": str(self.remaining if remaining is None else remaining)},
                          b"" if value is None else json.dumps(value).encode())

    def request(self, method, path, timeout):
        self.calls.append((method, path, self.clock.now))
        if (method, path) in self.hooks:
            return self.hooks[(method, path)]()
        parsed = urllib.parse.urlsplit(path)
        route = parsed.path
        if method == "POST":
            self.assert_cancel_path(route)
            run_id = int(route.split("/")[-2])
            if self.post_mode == "transport":
                raise TimeoutError("simulated ambiguous transport")
            if self.post_mode == "forbidden":
                return self.response(403, {"message": "denied"})
            if self.post_mode == "throttle":
                return self.response(429, {"message": "slow down"})
            if self.post_mode == "conflict":
                return self.response(409)
            if self.post_mode == "cancelled":
                self.runs[run_id].update(status="completed", conclusion="cancelled")
            elif self.post_mode == "started":
                self.runs[run_id]["status"] = "in_progress"
            return self.response(202)
        if method != "GET":
            raise AssertionError("unexpected mutation " + method)
        if route == q.PREFIX:
            return self.response(200, repository())
        if route == q.PREFIX + "/pulls/2227":
            return self.response(200, self.pr)
        if "/compare/" in route:
            old, new = route.split("/compare/")[1].split("...")
            value = self.comparison_values.get((old, new), {
                "status": "ahead", "ahead_by": 2, "behind_by": 0,
                "base_commit": {"sha": old}, "merge_base_commit": {"sha": old}, "files": self.files,
            })
            return self.response(200, value)
        if "/contents/" in route:
            filename = route.split("/contents/")[1]
            ref = urllib.parse.parse_qs(parsed.query)["ref"][0]
            return self.response(200, {"type": "file", "path": filename, "sha": self.blob_values.get(ref, BLOB)})
        if "/attempts/1/jobs" in route:
            run_id = int(route.split("/actions/runs/")[1].split("/")[0])
            page = int(urllib.parse.parse_qs(parsed.query)["page"][0])
            jobs = self.jobs[run_id]
            return self.response(200, {"total_count": len(jobs), "jobs": jobs[(page - 1) * 100:page * 100]})
        if "/actions/runs/" in route:
            return self.response(200, self.runs[int(route.rsplit("/", 1)[1])])
        raise AssertionError("unapproved API route " + path)

    @staticmethod
    def assert_cancel_path(path):
        if not path.startswith(q.PREFIX + "/actions/runs/") or not path.endswith("/cancel"):
            raise AssertionError("forbidden POST route " + path)

    def posts(self):
        return [call for call in self.calls if call[0] == "POST"]


class SafetyTests(unittest.TestCase):
    def make(self, count=1):
        plan = plan_for(count)
        clock = Clock()
        fake = FakeAPI(plan, clock)
        worker = q.Maintenance(plan, fake, clock)
        return worker, fake, clock

    def assert_excluded(self, worker, fake):
        result = worker.run()
        self.assertEqual(fake.posts(), [], result)
        self.assertEqual(result["excluded_ids"], [1001], result)
        return result

    def test_actual_queued_job_shape_can_cancel_and_confirm(self):
        worker, fake, _ = self.make()
        result = worker.run()
        self.assertEqual(result["status"], "complete")
        self.assertEqual(result["requested_ids"], [1001])
        self.assertEqual(result["confirmed_cancelled_ids"], [1001])
        self.assertEqual(result["unconfirmed_ids"], [])
        post_index = next(i for i, call in enumerate(fake.calls) if call[0] == "POST")
        self.assertEqual(fake.calls[post_index - 1][:2], ("GET", q.PREFIX + "/actions/runs/1001"))

    def test_queued_run_with_failed_job_is_excluded(self):
        worker, fake, _ = self.make()
        fake.jobs[1001][0].update(status="completed", conclusion="failure", completed_at="2026-12-05T21:38:15Z")
        result = self.assert_excluded(worker, fake)
        self.assertEqual(result["records"][0]["reason"], "target_has_started_or_completed_job")

    def test_every_completed_or_running_target_job_is_excluded(self):
        for status, conclusion in [("completed", "skipped"), ("completed", "success"), ("in_progress", None), ("waiting", None)]:
            with self.subTest(status=status, conclusion=conclusion):
                worker, fake, _ = self.make()
                fake.jobs[1001][0].update(status=status, conclusion=conclusion)
                self.assert_excluded(worker, fake)

    def test_started_step_cannot_hide_behind_queued_job(self):
        worker, fake, _ = self.make()
        fake.jobs[1001][0]["steps"] = [{"status": "in_progress", "conclusion": None, "started_at": "2026-12-05T21:00:00Z", "completed_at": None}]
        self.assert_excluded(worker, fake)

    def test_empty_target_or_replacement_job_inventory_never_permits_post(self):
        for run_id in [1001, 2001]:
            with self.subTest(run_id=run_id):
                worker, fake, _ = self.make()
                fake.jobs[run_id] = []
                result = self.assert_excluded(worker, fake)
                expected = "target_job_inventory_empty" if run_id == 1001 else "replacement_job_inventory_empty"
                self.assertEqual(result["records"][0]["reason"], expected)

    def test_missing_step_or_completion_fields_fail_closed(self):
        for key in ["steps", "conclusion", "completed_at"]:
            with self.subTest(key=key):
                worker, fake, _ = self.make()
                del fake.jobs[1001][0][key]
                self.assert_excluded(worker, fake)

    def test_all_job_pages_are_checked(self):
        worker, fake, _ = self.make()
        fake.jobs[1001] = [queued_job(1001, 30000 + i) for i in range(101)]
        fake.jobs[1001][-1].update(status="completed", conclusion="skipped")
        self.assert_excluded(worker, fake)
        self.assertTrue(any("runs/1001/attempts/1/jobs?per_page=100&page=2" in c[1] for c in fake.calls))

    def test_incomplete_or_duplicate_inventory_is_excluded(self):
        for mode in ["incomplete", "duplicate", "changed_count"]:
            with self.subTest(mode=mode):
                worker, fake, _ = self.make()
                first = q.PREFIX + "/actions/runs/1001/attempts/1/jobs?per_page=100&page=1"
                second = first[:-1] + "2"
                fake.hooks[("GET", first)] = lambda: fake.response(200, {"total_count": 2, "jobs": [queued_job(1001)]})
                fake.hooks[("GET", second)] = lambda: fake.response(200, {
                    "total_count": 3 if mode == "changed_count" else 2,
                    "jobs": [queued_job(1001)] if mode == "duplicate" else [],
                })
                self.assert_excluded(worker, fake)

    def test_wrong_immutable_run_identities_are_excluded(self):
        mutations = [
            lambda r: r.update(head_sha="0" * 40),
            lambda r: r.update(run_attempt=2),
            lambda r: r.update(event="workflow_dispatch"),
            lambda r: r.update(head_branch="unrelated"),
            lambda r: r["repository"].update(id=7),
            lambda r: r["head_repository"].update(full_name="Someone/Else"),
            lambda r: r["pull_requests"][0].update(number=999),
            lambda r: r["pull_requests"][0]["base"].update(ref="main"),
            lambda r: r.update(pull_requests=[]),
        ]
        for index, mutate in enumerate(mutations):
            with self.subTest(index=index):
                worker, fake, _ = self.make()
                mutate(fake.runs[1001])
                self.assert_excluded(worker, fake)

    def test_mutated_nested_pr_head_does_not_replace_immutable_run_head(self):
        worker, fake, _ = self.make()
        misleading = "9" * 40
        fake.runs[1001]["pull_requests"][0]["head"]["sha"] = misleading
        result = worker.run()
        self.assertEqual(result["confirmed_cancelled_ids"], [1001])
        compare_calls = [c[1] for c in fake.calls if "/compare/" in c[1]]
        self.assertIn(q.PREFIX + "/compare/" + OLD + "..." + NEW, compare_calls)
        self.assertFalse(any(misleading in path for path in compare_calls))

    def test_changed_replacement_identity_or_bad_state_excludes_target(self):
        mutations = [lambda r: r.update(head_sha="0" * 40), lambda r: r.update(run_attempt=2),
                     lambda r: r.update(status="completed", conclusion="cancelled"),
                     lambda r: r.update(status="completed", conclusion="failure"),
                     lambda r: r.update(path=".github/workflows/other.yml")]
        for index, mutate in enumerate(mutations):
            with self.subTest(index=index):
                worker, fake, _ = self.make()
                mutate(fake.runs[2001])
                self.assert_excluded(worker, fake)

    def test_replacement_queued_with_failed_job_is_excluded(self):
        worker, fake, _ = self.make()
        fake.jobs[2001][0].update(status="completed", conclusion="failure")
        self.assert_excluded(worker, fake)

    def test_replacement_is_rechecked_before_each_target(self):
        worker, fake, _ = self.make(2)
        original = fake.request
        def changed_after_first(method, path, timeout):
            response = original(method, path, timeout)
            if method == "POST":
                fake.runs[2001].update(status="completed", conclusion="failure")
            return response
        fake.request = changed_after_first
        result = worker.run()
        self.assertEqual(result["requested_ids"], [1001])
        self.assertEqual(result["excluded_ids"], [1002])
        self.assertEqual(len(fake.posts()), 1)

    def test_closed_pr_or_divergent_current_head_stops_eligibility(self):
        worker, fake, _ = self.make()
        fake.pr["state"] = "closed"
        self.assert_excluded(worker, fake)
        worker, fake, _ = self.make()
        fake.comparison_values[(NEW, CURRENT)] = {"status": "diverged", "ahead_by": 1, "behind_by": 1}
        self.assert_excluded(worker, fake)

    def test_bad_ancestry_or_pinned_count_is_excluded(self):
        for update in [{"behind_by": 1}, {"ahead_by": 0}, {"ahead_by": 3}, {"merge_base_commit": {"sha": "e" * 40}}]:
            with self.subTest(update=update):
                worker, fake, _ = self.make()
                base = {"status": "ahead", "ahead_by": 2, "behind_by": 0, "base_commit": {"sha": OLD}, "merge_base_commit": {"sha": OLD}, "files": []}
                base.update(update)
                fake.comparison_values[(OLD, NEW)] = base
                self.assert_excluded(worker, fake)

    def test_changed_protected_workflow_blob_is_excluded(self):
        worker, fake, _ = self.make()
        fake.blob_values[NEW] = "e" * 40
        self.assert_excluded(worker, fake)

    def test_large_diff_or_rename_requires_exact_old_blob(self):
        for mode in ["300_files", "renamed_away"]:
            with self.subTest(mode=mode):
                worker, fake, _ = self.make()
                fake.files = ([{"filename": "file" + str(i), "status": "modified"} for i in range(300)] if mode == "300_files" else
                              [{"filename": ".github/workflows/new.yml", "status": "renamed", "previous_filename": q.WORKFLOWS[WORKFLOW]}])
                fake.blob_values[OLD] = "e" * 40
                self.assert_excluded(worker, fake)
                self.assertTrue(any("/contents/" in c[1] and OLD in c[1] for c in fake.calls))

    def test_small_complete_diff_reuses_exact_protected_blob(self):
        worker, fake, _ = self.make()
        result = worker.run()
        self.assertEqual(result["confirmed_cancelled_ids"], [1001])
        self.assertFalse(any("/contents/" in c[1] and OLD in c[1] for c in fake.calls))

    def test_final_get_state_change_prevents_post(self):
        worker, fake, _ = self.make()
        fake.runs[1001]["status"] = "in_progress"
        result = self.assert_excluded(worker, fake)
        self.assertEqual(result["records"][0]["reason"], "target_no_longer_queued")

    def test_api_cannot_hide_post_race_and_operation_stops(self):
        worker, fake, _ = self.make(2)
        fake.post_mode = "started"
        result = worker.run()
        self.assertEqual(result["status"], "aborted")
        self.assertEqual(result["requested_ids"], [1001])
        self.assertEqual(result["unconfirmed_ids"], [1001])
        self.assertEqual(result["confirmed_cancelled_ids"], [])
        self.assertEqual(len(fake.posts()), 1)

    def test_accepted_is_not_reported_as_confirmed(self):
        worker, fake, _ = self.make()
        fake.post_mode = "pending"
        result = worker.run()
        self.assertEqual(result["status"], "partial")
        self.assertEqual(result["requested_ids"], [1001])
        self.assertEqual(result["unconfirmed_ids"], [1001])
        self.assertEqual(result["confirmed_cancelled_ids"], [])

    def test_ambiguous_post_transport_has_no_retry_or_further_write(self):
        worker, fake, _ = self.make(2)
        fake.post_mode = "transport"
        result = worker.run()
        self.assertEqual(result["stop_reason"], "ambiguous_post_transport")
        self.assertEqual(result["requested_ids"], [])
        self.assertEqual(result["unconfirmed_ids"], [1001])
        self.assertEqual(len(fake.posts()), 1)
        self.assertIn(1002, result["not_attempted_ids"])

    def test_authorization_and_throttling_abort_all_further_writes(self):
        for mode in ["forbidden", "throttle"]:
            with self.subTest(mode=mode):
                worker, fake, _ = self.make(2)
                fake.post_mode = mode
                result = worker.run()
                self.assertEqual(result["status"], "aborted")
                self.assertEqual(len(fake.posts()), 1)
                self.assertEqual(result["requested_ids"], [])
                self.assertIs(result["records"][0]["post_accepted"], False)

    def test_rate_reserve_prevents_first_post(self):
        for remaining in [249, 250]:
            with self.subTest(remaining=remaining):
                worker, fake, _ = self.make()
                fake.remaining = remaining
                result = worker.run()
                self.assertEqual(result["stop_reason"], "rate_reserve")
                self.assertEqual(fake.posts(), [])

    def test_post_acceptance_is_retained_when_rate_reserve_stops_confirmation(self):
        worker, fake, _ = self.make(2)
        path = q.PREFIX + "/actions/runs/1001/cancel"
        fake.hooks[("POST", path)] = lambda: fake.response(202, remaining=249)
        result = worker.run()
        self.assertEqual(result["requested_ids"], [1001])
        self.assertEqual(result["unconfirmed_ids"], [1001])
        self.assertEqual(result["stop_reason"], "rate_reserve")
        self.assertEqual(len(fake.posts()), 1)

    def test_get_403_redirect_or_missing_rate_header_prevents_mutation(self):
        for status, headers in [(403, {"x-ratelimit-remaining": "999"}), (302, {"x-ratelimit-remaining": "999"}), (200, {})]:
            with self.subTest(status=status, headers=headers):
                worker, fake, _ = self.make()
                fake.hooks[("GET", q.PREFIX)] = lambda: q.Response(status, headers, json.dumps(repository()).encode())
                result = worker.run()
                self.assertEqual(result["status"], "aborted")
                self.assertEqual(fake.posts(), [])

    def test_request_deadline_and_cancel_caps_fail_closed(self):
        for limit in ["requests", "deadline", "posts"]:
            with self.subTest(limit=limit):
                worker, fake, clock = self.make()
                if limit == "requests":
                    worker.api.requests = q.MAX_REQUESTS
                elif limit == "deadline":
                    clock.now = q.DEADLINE_SECONDS
                else:
                    worker.api.posts = q.MAX_TARGETS
                result = worker.run()
                self.assertEqual(fake.posts(), [])
                self.assertEqual(result["status"], "partial")

    def test_every_post_is_serial_and_at_least_one_second_after_previous(self):
        worker, fake, clock = self.make(3)
        result = worker.run()
        self.assertEqual(len(result["confirmed_cancelled_ids"]), 3)
        times = [c[2] for c in fake.posts()]
        self.assertTrue(all(b - a >= 1.0 for a, b in zip(times, times[1:])))
        self.assertEqual(clock.sleeps, [1.0, 1.0])

    def test_conflict_never_force_cancels_or_retries(self):
        worker, fake, _ = self.make()
        fake.post_mode = "conflict"
        result = worker.run()
        self.assertEqual(len(fake.posts()), 1)
        self.assertEqual(result["excluded_ids"], [1001])
        self.assertEqual(result["requested_ids"], [])

    def test_api_layer_refuses_any_nonallowlisted_mutation(self):
        for method, suffix in [("DELETE", "/actions/runs/1001"), ("POST", "/actions/runs/1001/force-cancel"),
                               ("POST", "/actions/runs/1001/rerun"), ("POST", "/actions/runs/2001/cancel")]:
            with self.subTest(method=method, suffix=suffix):
                worker, fake, _ = self.make()
                with self.assertRaises(q.StopOperation):
                    worker.api.request(method, q.PREFIX + suffix)
                self.assertEqual(fake.calls, [])

    def test_duplicate_or_protected_targets_and_unknown_workflows_rejected_before_io(self):
        for mode in ["duplicate", "protected", "wrong_workflow", "too_many", "wrong_repository"]:
            with self.subTest(mode=mode):
                plan = plan_for(101 if mode == "too_many" else 1)
                if mode == "duplicate": plan["targets"].append(copy.deepcopy(plan["targets"][0]))
                if mode == "protected": plan["targets"][0]["run_id"] = 2001
                if mode == "wrong_workflow": plan["targets"][0]["workflow_id"] = 432135074
                if mode == "wrong_repository": plan["repository"] = "Someone/Else"
                with self.assertRaises(q.InvalidPlan): q.validate_plan(plan)

    def test_exact_push_context_and_first_attempt_are_required(self):
        env = {"GITHUB_REPOSITORY": q.REPOSITORY, "GITHUB_REPOSITORY_ID": str(q.REPOSITORY_ID),
               "GITHUB_REF": "refs/heads/" + q.OPERATIONS_BRANCH, "GITHUB_EVENT_NAME": "push",
               "GITHUB_RUN_ATTEMPT": "1", "GITHUB_SHA": "e" * 40, "GITHUB_RUN_ID": "999999", "GITHUB_TOKEN": "fake-only"}
        q.validate_context(env, plan_for())
        for key in ["GITHUB_REF", "GITHUB_EVENT_NAME", "GITHUB_RUN_ATTEMPT", "GITHUB_REPOSITORY"]:
            with self.subTest(key=key):
                changed = dict(env); changed[key] = "different"
                with self.assertRaises(q.InvalidPlan): q.validate_context(changed, plan_for())


if __name__ == "__main__":
    unittest.main(verbosity=2)
