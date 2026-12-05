def execution_metadata(authority, *, opener, token, deadline, output):
    actual, artifact, producer = (authority[key] for key in ("actual", "artifact", "producer"))
    paths = {
        "run": "/actions/runs/" + str(actual["run_id"]),
        "jobs": "/actions/runs/" + str(actual["run_id"]) + "/jobs?per_page=100",
        "artifact": "/actions/runs/" + str(actual["run_id"]) + "/artifacts?per_page=100",
        "commit": "/commits/" + actual["qualifier"] + "?per_page=1",
        "workflow": "/contents/" + WORKFLOW + "?ref=" + actual["qualifier"],
    }
    values, observed = {}, {}
    for name, path in paths.items():
        value, raw = api_json(path, opener=opener, token=token, deadline=deadline)
        write_new(output / (name + ".json"), raw)
        values[name], observed[name] = value, identity(raw)
    run, jobs, artifact_collection, commit, workflow = (values[key] for key in paths)
    require(type(artifact_collection) is dict
            and integer(artifact_collection.get("total_count"), 1, 100)
            and type(artifact_collection.get("artifacts")) is list
            and len(artifact_collection["artifacts"]) == artifact_collection["total_count"]
            and all(type(item) is dict and integer(item.get("id"), 1, 2**53 - 1)
                    for item in artifact_collection["artifacts"])
            and len({item["id"] for item in artifact_collection["artifacts"]}) ==
                artifact_collection["total_count"],
            "The complete run-artifacts collection is missing, partial or ambiguous.")
    matching = [item for item in artifact_collection["artifacts"] if item["id"] == artifact["id"]]
    require(len(matching) == 1, "The admitted artifact is not unique in the complete run collection.")
    found = matching[0]
    require(run["id"] == actual["run_id"] and run["head_sha"] == actual["qualifier"]
            and run["run_attempt"] == actual["attempt"] and run["status"] == "completed"
            and run["conclusion"] == "success" and run["path"] == WORKFLOW
            and run["repository"]["full_name"] == REPOSITORY,
            "The complete successful installed-owner run identity differs.")
    require(jobs["total_count"] == len(jobs["jobs"]) == 1,
            "The original installed-owner job is ambiguous.")
    job = jobs["jobs"][0]
    require(job["id"] == actual["job_id"] and job["run_id"] == actual["run_id"]
            and job["run_attempt"] == actual["attempt"] and job["head_sha"] == actual["qualifier"]
            and job["name"] == "installed-owner" and job["status"] == "completed"
            and job["conclusion"] == "success",
            "The exact installed-owner job is not completely successful.")
    steps = job["steps"]
    require(type(steps) is list and 0 < len(steps) <= 100
            and all(type(item) is dict and integer(item.get("number"), 1, 100)
                    and item.get("status") == "completed" and item.get("conclusion") == "success"
                    and type(item.get("name")) is str for item in steps)
            and len({item["number"] for item in steps}) == len(steps),
            "The original complete job steps are ambiguous or unsuccessful.")
    names = [item["name"] for item in steps]
    require(all(names.count(name) == 1 for name in REQUIRED_STEPS),
            "An installed source, model, after-audit or cleanup step is missing.")
    require(found["id"] == artifact["id"] and found["name"] == artifact["name"]
            and found["size_in_bytes"] == artifact["bytes"]
            and found["digest"] == "sha256:" + artifact["sha256"] and found["expired"] is False
            and found["workflow_run"]["id"] == actual["run_id"]
            and found["workflow_run"]["head_sha"] == actual["qualifier"],
            "The exact original installed artifact metadata differs.")
    require(commit["sha"] == actual["qualifier"] and commit["commit"]["tree"]["sha"] == actual["tree"],
            "The installed qualifier commit/tree pair differs.")
    require(type(workflow) is dict and set(workflow) ==
                {"content", "encoding", "sha", "display_url", "display_title"}
            and workflow["display_url"] == "https://github.com/" + REPOSITORY
                + "/blob/" + actual["qualifier"] + "/" + WORKFLOW
            and workflow["display_title"] == WORKFLOW.rsplit("/", 1)[-1]
            and workflow["sha"] == producer["workflow_blob"]
            and workflow["encoding"] == "base64" and type(workflow["content"]) is str,
            "The complete actual fetch_file response does not bind the immutable workflow.")
    source = base64.b64decode("".join(workflow["content"].split()), validate=True)
    require(0 < len(source) <= 256*1024 and blob(source) == producer["workflow_blob"],
            "The complete producer workflow bytes differ.")
    return {"metadata_originals": observed,
            "artifact_metadata_selection": {
                "representation": "UNCHANGED_FULL_RUN_ARTIFACTS_COLLECTION",
                "path": paths["artifact"], "total_count": artifact_collection["total_count"],
                "selected_artifact_id": found["id"], "matching_count": len(matching)},
            "steps": [{"number": item["number"], "name": item["name"],
                       "conclusion": item["conclusion"]} for item in steps],
            "workflow": {"blob": blob(source), **identity(source)}}
