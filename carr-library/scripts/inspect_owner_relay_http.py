"""Read-only HTTP metadata for the failed private relay, without release bodies.

One authenticated GET of the known empty draft, one anonymous GET of the public
repository and one anonymous GET of that exact draft are made. No release,
asset, session or packet is changed. The draft must still return404 anonymously.
"""
import hashlib
import http.client
import json
import os
import re
import sys
import time
from email.utils import parsedate_to_datetime

REPOSITORY = "Oleksii-debug/AudioTacticalFPS"
RELEASE_ID = 467971468
MAX_REPLY = 128 * 1024
HEADERS = ("X-RateLimit-Remaining", "X-RateLimit-Reset", "Retry-After")
METADATA = ("id", "tag_name", "target_commitish", "name", "draft", "prerelease", "published_at")
MAX_WAIT = 300


def require(value, code):
    if not value:
        raise RuntimeError(code)


def text(value, token, maximum=300):
    if type(value) is not str:
        return None
    value = value.replace(token, "[REDACTED]") if token else value
    return "".join(character if character.isprintable() else " " for character in value)[:maximum]


def observe(path, token, *, authenticated, label):
    connection = http.client.HTTPSConnection("api.github.com", timeout=30)
    headers = {"User-Agent": "Resonance-private-relay-read-only-diagnostic",
               "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    if authenticated:
        headers["Authorization"] = "Bearer " + token
    try:
        connection.request("GET", path, headers=headers)
        response = connection.getresponse()
        status = response.status
        selected = {name: text(response.getheader(name), token, 80) for name in HEADERS}
        raw = response.read(MAX_REPLY + 1)
        require(len(raw) <= MAX_REPLY, "bounded_http_reply")
        try:
            body = json.loads(raw)
        except (ValueError, UnicodeError):
            body = None
        result = {"request": label, "authenticated": authenticated, "status": status,
                  "headers": selected, "observed_at_unix": int(time.time())}
        if type(body) is dict and status >= 400:
            result["message"] = text(body.get("message"), token)
        if authenticated and status == 200 and type(body) is dict:
            # Never return release body, URLs, author, asset links or credentials.
            metadata = {}
            for key in METADATA:
                value = body.get(key)
                metadata[key] = text(value, token) if type(value) is str else (
                    value if value is None or type(value) in (int, bool) else None)
            result["release_metadata"] = metadata
            result["asset_count"] = len(body["assets"]) if type(body.get("assets")) is list else None
            result["known_release_identity"] = metadata.get("id") == RELEASE_ID
        if label == "anonymous_public_repository" and status == 200 and type(body) is dict:
            result["public_repository_identity"] = body.get("full_name") == REPOSITORY
        return result
    finally:
        connection.close()


def quota_decision(observation):
    headers = observation["headers"]
    remaining, reset = headers["X-RateLimit-Remaining"], headers["X-RateLimit-Reset"]
    now = observation["observed_at_unix"]
    result = {"status": observation["status"], "remaining": remaining,
              "reset": reset, "scope": "current diagnostic runner only"}
    if observation["status"] == 403 and remaining == "0" and type(reset) is str and reset.isdigit():
        not_before = int(reset) + 5
        retry = headers["Retry-After"]
        if type(retry) is str:
            if retry.isdigit():
                not_before = max(not_before, now + int(retry))
            else:
                try:
                    not_before = max(not_before, int(parsedate_to_datetime(retry).timestamp()) + 5)
                except (ValueError, TypeError, OverflowError):
                    pass
        wait = max(5, not_before - now)
        result.update(classification="OBSERVED_PRIMARY_API_QUOTA_EXHAUSTED",
                      retry_not_before_unix=now + wait,
                      required_wait_seconds=wait, bounded_wait_limit_seconds=MAX_WAIT,
                      decision="WAIT_BEFORE_ANY_NEW_RELAY" if wait <= MAX_WAIT else "DEFER_NEW_RELAY_UNTIL_RESET",
                      actual_wait="NOT_RUN", automatic_retry=False)
    elif observation["status"] == 403:
        result.update(classification=("AUTHENTICATED_403_REASON_UNRESOLVED" if observation["authenticated"]
                                      else "ANONYMOUS_403_REASON_UNRESOLVED"),
                      automatic_retry=False)
    else:
        result.update(classification="HTTP_STATUS_OBSERVED", automatic_retry=False)
    return result


def main():
    require(os.environ.get("GITHUB_ACTIONS") == "true"
            and os.environ.get("GITHUB_REPOSITORY") == REPOSITORY
            and sys.version_info[:3] == (3, 12, 16) and sys.flags.isolated,
            "diagnostic_runtime_scope")
    token = os.environ.pop("GH_TOKEN", None) or os.environ.pop("GITHUB_TOKEN", None)
    os.environ.pop("GH_TOKEN", None)
    os.environ.pop("GITHUB_TOKEN", None)
    require(type(token) is str and len(token) >= 20, "diagnostic_token_missing")
    requests = (
        ("/repos/" + REPOSITORY + "/releases/" + str(RELEASE_ID), True, "authenticated_known_draft"),
        ("/repos/" + REPOSITORY, False, "anonymous_public_repository"),
        ("/repos/" + REPOSITORY + "/releases/" + str(RELEASE_ID), False, "anonymous_known_draft"),
    )
    observations = []
    for path, authenticated, label in requests:
        try:
            row = observe(path, token, authenticated=authenticated, label=label)
        except Exception:
            row = {"request": label, "authenticated": authenticated,
                   "transport": "BOUNDED_REQUEST_FAILED", "status": None,
                   "headers": {name: None for name in HEADERS}, "observed_at_unix": int(time.time())}
        observations.append(row)
    draft_hidden = observations[-1]["status"] == 404
    result = {"status": "READ_ONLY_DIAGNOSTIC_COMPLETE",
              "expected_anonymous_draft_status": 404,
              "anonymous_draft_visibility": "PASS_404" if draft_hidden else "FAIL_EXPECTED_404",
              "repository": REPOSITORY, "known_release_id": RELEASE_ID,
              "run_id": os.environ.get("GITHUB_RUN_ID"),
              "qualification_commit": os.environ.get("GITHUB_SHA"),
              "requests": observations, "quota_decisions": [quota_decision(row) for row in observations],
              "release_mutation": "NOT_RUN", "private_payload": "NOT_READ_OR_TRANSFERRED",
              "original_failed_runner_cause": "NOT_INFERRED_FROM_NEW_RUNNER"}
    print(json.dumps(result, ensure_ascii=True, sort_keys=True), flush=True)
    return 0 if draft_hidden else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception:
        print('{"status":"READ_ONLY_DIAGNOSTIC_FAILED","code":"bounded_preflight_failure"}', file=sys.stderr)
        raise SystemExit(1)
